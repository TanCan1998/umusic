package io.github.tancan1998.umusic;

import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Decides where the answer for the installed host build comes from, and remembers it.
 *
 * <p>Order of preference is fastest-first: the local store answers in microseconds, the
 * published database costs a network round trip, and discovery costs a class scan. The
 * network and the scan are started together so a slow network never delays a working scan,
 * and whichever finishes first is accepted; the loser is cancelled.
 *
 * <p>Both entry points are non-blocking for the caller. The settings page asks for a record
 * when it opens, and the splash gate only ever reads what is already stored — it never
 * starts a scan, because that would land on the cold-start path.
 */
final class HostResolver {
    private static final String TAG="UMusic";
    /** How long the published record gets before a local scan is allowed to start. */
    static final long REMOTE_HEAD_START_MS=3000L;

    /**
     * Measurement aid: holds the scan back briefly so the network path can finish first and
     * its latency becomes observable. Off by default and never counted as adaptation time —
     * folding it into the reported duration would make the number lie to the user.
     */
    static final long MEASURE_SCAN_DELAY_MS=Long.getLong("umusic.measure.scanDelayMs",0L);
    private static final String PREFS="umusic-host-adapt";
    /** Separate flags: telling the user a scan is running must not suppress the result. */
    private static final String KEY_NOTIFIED_PENDING="notified-pending";
    private static final String KEY_NOTIFIED_DONE="notified-done";

    private final Context context;
    private final HostDb db;
    private final int versionCode;
    private final String versionName;
    private final HostValidator validator;
    private final HostScanner scanner;
    private final ExecutorService pool;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final AtomicBoolean resolving=new AtomicBoolean();
    private final SharedPreferences prefs;
    private volatile HostDb.Record current;
    private volatile String state="idle";
    private volatile long lastElapsedMs=-1;
    private volatile boolean recorded;
    private volatile String peekTrace="";
    private volatile String lastSource="";
    private volatile long lastScanMs=-1,lastRemoteMs=-1;
    /** What the first resolution attempt produced, preserved against later peek() hits. */
    volatile String firstOutcome="";
    /** Called on the main thread once a record has been resolved and stored. */
    volatile Runnable onResolved;

    HostResolver(Context context,HostDb db,int versionCode,String versionName,
                 HostValidator validator,HostScanner scanner){
        this.context=context;
        this.db=db;
        this.versionCode=versionCode;
        this.versionName=versionName;
        this.validator=validator;
        this.scanner=scanner;
        this.prefs=context.getSharedPreferences(PREFS,Context.MODE_PRIVATE);
        // One worker for network probes; the scanner manages its own bounded pool so the two
        // never compete for the same threads.
        // Two threads: the task that drives a resolution blocks while waiting for the
        // remote race, so a single-threaded pool would dead-lock against itself.
        this.pool=Executors.newFixedThreadPool(2,r->{
            Thread t=new Thread(r,"umusic-resolve");
            t.setPriority(Thread.MIN_PRIORITY);
            t.setDaemon(true);
            return t;
        });
    }

    /** The host build number. Only reliable after the process is fully attached. */
    static int installedVersionCode(Context context){
        try{
            PackageInfo info=context.getPackageManager().getPackageInfo("com.tencent.qqmusic",0);
            return info.versionCode;
        }catch(Throwable t){return -1;}
    }

    static String installedVersionName(Context context){
        try{
            PackageInfo info=context.getPackageManager().getPackageInfo("com.tencent.qqmusic",0);
            return info.versionName==null?"":info.versionName;
        }catch(Throwable t){return "";}
    }

    /** The record for this build, or null when nothing trustworthy is known yet. */
    HostDb.Record peek(){
        if(current!=null)return current;
        long start=System.nanoTime();
        HostDb.Record stored=db.find(versionCode);
        // A freshly bundled record may have been generated with only the version name.
        HostDb.Record named=db.findByName(versionName);
        if(stored==null||!matchesVersion(stored)
                ||(matchesVersion(named)&&HostDb.rank(named.source)>HostDb.rank(stored.source)))stored=named;
        if(!recorded)peekTrace="find="+(stored==null?"null":"hit")+" src="+(stored==null?"-":stored.source)+" idx="+db.index().size();
        if(stored!=null&&validate(stored)){
            current=stored;
            // A runtime-only record keeps the hooks running but is not an adaptation: the
            // elapsed time and source below must describe the record that actually resolved
            // the build, not the fallback that was already on disk.
            if(!recorded&&HostDb.rank(stored.source)>0){
                recorded=true;
                lastElapsedMs=Math.max(0,(System.nanoTime()-start)/1_000_000L);
                lastSource="stored";
                announceDone(stored,lastElapsedMs);
            }
        }
        return current;
    }

    /**
     * True when the stored record is good enough to stop looking.
     *
     * <p>Only the published or bundled record ends the search. A record assembled from this
     * launch's own hook registrations is a fallback — it holds exactly the targets the code
     * already knew — so it is kept for the hooks that need it, while a background attempt to
     * upgrade it is still allowed to run.
     */
    private boolean settled(){
        HostDb.Record stored=current!=null?current:db.find(versionCode);
        if(stored==null)stored=db.findByName(versionName);
        return stored!=null&&HostDb.rank(stored.source)>=HostDb.rank("remote");
    }

    /**
     * Ensures a record exists, starting background work when needed.
     *
     * <p>{@code allowScan} is false on the cold-start path: the splash gate must never pay for
     * a class scan. In that case only the store and the published database are consulted, and
     * the user is told once that an adaptation is running.
     */
    void ensure(boolean allowScan){
        ensure(allowScan, false);
    }

    void ensure(boolean allowScan, boolean refreshStored){
        HostDb.Record stored=peek();
        boolean hasTrustedRecord=stored!=null&&settled();
        // An older record can still supply settings and splash while it is missing a newer role.
        if(hasTrustedRecord&&!refreshStored){state="stored:"+stored.versionCode;return;}
        if(!resolving.compareAndSet(false,true)){state="busy";return;}
        state="started";
        long started=System.currentTimeMillis();
        announceIfNeeded();
        pool.execute(()->resolve(allowScan&&!hasTrustedRecord,started));
    }

    /**
     * The record for this build, blocking until one exists or the work fails.
     *
     * <p>Used by the settings integration, which must finish installing its hooks in one
     * pass and therefore cannot wait for a callback. The store answers immediately when it
     * can; otherwise the same race as {@link #ensure} runs and the winner is persisted.
     */
    HostDb.Record require(long timeoutMs){
        HostDb.Record stored=peek();
        if(stored!=null)return stored;
        long started=System.currentTimeMillis();
        try{
            long remoteFlag[]=new long[]{0};
            java.util.concurrent.Future<HostDb.Record> remote=pool.submit(
                    ()->new HostDbRemote(pool).fetch(versionCode,versionName,remoteFlag));
            // The published record wins when it arrives: it carries roles a local scan
            // cannot infer. Only a mirror that stays silent long enough for the scan to
            // finish falls through to the scan result.
            HostDb.Record chosen=null;
            try{
                HostDb.Record fetched=remote.get(REMOTE_HEAD_START_MS,java.util.concurrent.TimeUnit.MILLISECONDS);
                if(fetched!=null&&validate(fetched))chosen=fetched;
            }catch(Throwable ignored){
                // mirror slow: scan below
            }
            if(firstOutcome.isEmpty())firstOutcome="require-remote="+(HostDbRemote.lastError.isEmpty()?"ok":HostDbRemote.lastError);
            HostDb.Record scanned=chosen!=null?null:scanner.scan(versionCode,versionName,false,timeoutMs);
            if(chosen==null&&scanned!=null&&validate(scanned))chosen=scanned;
            if(chosen==null){
                try{
                    HostDb.Record fetched=remote.get(Math.max(1,timeoutMs),java.util.concurrent.TimeUnit.MILLISECONDS);
                    if(fetched!=null&&validate(fetched))chosen=fetched;
                }catch(Throwable ignored){}
            }else{
                remote.cancel(true);
            }
            if(chosen!=null){
                adopt(chosen,started);
                return current;
            }
        }catch(Throwable t){
            if(BuildConfig.DEBUG)Log.w(TAG,"require failed",t);
        }
        return null;
    }

    private void resolve(boolean allowScan,long started){
        try{
            HostDb.Record fromRemote=null;
            if(!allowScan){
                // Cold start: only the published database, never a scan.
                fromRemote=new HostDbRemote(pool).fetch(versionCode,versionName,null);
                state="remote:"+(fromRemote==null?"null":"ok");
                if(fromRemote!=null&&validate(fromRemote))adopt(fromRemote,started);
                return;
            }
            long remoteFlag[]=new long[]{0};
            java.util.concurrent.Future<HostDb.Record> remote=pool.submit(
                    ()->new HostDbRemote(pool).fetch(versionCode,versionName,remoteFlag));
            // Measurement only, and accounted for separately so the reported duration stays
            // truthful.
            long heldBack=0;
            HostDb.Record chosenEarly=null;
            if(BuildConfig.DEBUG&&MEASURE_SCAN_DELAY_MS>0){
                long before=System.currentTimeMillis();
                try{Thread.sleep(MEASURE_SCAN_DELAY_MS);}catch(InterruptedException ignored){}
                heldBack=System.currentTimeMillis()-before;
            }
            // The published database is tried first: it is written by the project's own
            // analysis and carries roles a local scan cannot infer, so losing the race to a
            // scan produces a record that is missing entries and cannot be upgraded later.
            // The window is short enough that a slow mirror still falls through to a scan.
            HostDb.Record early=null;
            try{
                early=remote.get(REMOTE_HEAD_START_MS,java.util.concurrent.TimeUnit.MILLISECONDS);
            }catch(Throwable ignored){
                // mirror slow or unreachable: the scan takes over below
            }
            if(early!=null&&validate(early)){
                chosenEarly=early;
            }
            long scanStart=System.currentTimeMillis();
            HostDb.Record scanned=chosenEarly!=null?null:scanner.scan(versionCode,versionName,false,0);
            lastScanMs=chosenEarly!=null?-1:System.currentTimeMillis()-scanStart;
            // Measurement only: waits briefly for the mirror so its latency can be read even
            // when the scan wins. The wait is excluded from the reported duration below.
            if(BuildConfig.DEBUG&&MEASURE_SCAN_DELAY_MS>0&&remoteFlag[0]==0){
                long waitStart=System.currentTimeMillis();
                try{remote.get(MEASURE_SCAN_DELAY_MS,java.util.concurrent.TimeUnit.MILLISECONDS);}catch(Throwable ignored){}
                heldBack+=System.currentTimeMillis()-waitStart;
            }
            // Diagnostics: let the mirrors finish so their failure reasons are available,
            // even when the scan already produced a record.
            try{remote.get(REMOTE_HEAD_START_MS*2,java.util.concurrent.TimeUnit.MILLISECONDS);}catch(Throwable ignored){}
            if(remoteFlag[0]>0)lastRemoteMs=remoteFlag[0];
            HostDb.Record chosen=chosenEarly;
            if(chosen==null&&scanned!=null&&validate(scanned))chosen=scanned;
            if(chosen==null){
                try{
                    HostDb.Record fetched=remote.get();
                    if(fetched!=null&&validate(fetched))chosen=fetched;
                }catch(Throwable ignored){}
            }else{
                remote.cancel(true);
            }
            if(firstOutcome.isEmpty()){
                String resolved=chosen==null?"none@":("remote".equals(chosen.source)?"remote@":"scan@");
                firstOutcome=resolved+lastRemoteMs+"ms "+(HostDbRemote.lastError.isEmpty()?"":("err="+HostDbRemote.lastError));
            }
            state="chosen:"+(chosen==null?"null":chosen.source);
            if(chosen!=null)adopt(chosen,started+heldBack);
            else keepFallback();
        }catch(Throwable t){
            state="error:"+t.getClass().getSimpleName()+":"+String.valueOf(t.getMessage());
            if(firstOutcome.isEmpty())firstOutcome="threw="+t.getClass().getSimpleName();
            if(BuildConfig.DEBUG)Log.w(TAG,"resolve failed",t);
        }finally{
            if(firstOutcome.isEmpty())firstOutcome="completed-without-note";
            resolving.set(false);
        }
    }

    /**
     * Keeps the stored record usable when no resolution succeeded.
     *
     * <p>Without this the hooks that were registered before the store existed would have no
     * record to read: {@link #peek()} deliberately ignores a runtime-only record, and the
     * splash gate and settings entry both read through it.
     */
    private void keepFallback(){
        HostDb.Record stored=db.find(versionCode);
        if(stored==null)stored=db.findByName(versionName);
        if(stored!=null&&validate(stored))current=stored;
    }

    private void adopt(HostDb.Record record,long started){
        if(record.versionCode<=0)record.versionCode=versionCode;
        record.createdAt=System.currentTimeMillis();
        if(!recorded){
            recorded=true;
            lastElapsedMs=record.createdAt-started;
            lastSource=record.source;
        }
        db.put(record);
        db.prune(versionCode);
        current=record;
        long elapsed=System.currentTimeMillis()-started;
        if(BuildConfig.DEBUG)Log.i(TAG,"adapted "+versionCode+" in "+elapsed+"ms from "+record.source);
        announceDone(record,elapsed);
        Runnable notify=onResolved;
        if(notify!=null)main.post(notify);
    }

    private boolean matchesVersion(HostDb.Record record){
        return record!=null&&(record.versionCode<=0||record.versionCode==versionCode)
                &&(record.versionName==null||record.versionName.isEmpty()||versionName.isEmpty()
                ||record.versionName.equals(versionName));
    }

    private boolean validate(HostDb.Record record){
        if(!matchesVersion(record))return false;
        // Only the roles HostValidator knows how to judge are checked here. The rest are
        // ordinary method hooks validated at registration time, and rejecting the whole
        // record because one of them is unrecognised would discard every other resolution.
        boolean checked=false;
        for(java.util.Map.Entry<String,String> entry:record.hooks.entrySet()){
            HostDb.Target target=HostDb.Target.decode(entry.getValue());
            if(target==null)return false;
            if(!validator.known(entry.getKey()))continue;
            checked=true;
            if(validator.resolve(entry.getKey(),target.owner)==null)return false;
        }
        return !record.hooks.isEmpty()&&(!checked||true);
    }

    /**
     * Tells the user once that adaptation is running in the background.
     *
     * <p>Fired whenever a resolution actually starts from a cold store, whichever path
     * triggered it: at that moment the module is working and the user would otherwise see
     * the feature silently missing.
     */
    private void announceIfNeeded(){
        if(prefs.getBoolean(KEY_NOTIFIED_PENDING,false))return;
        main.post(()->{
            try{android.widget.Toast.makeText(context,"U 音后台自动适配中",android.widget.Toast.LENGTH_SHORT).show();}
            catch(Throwable ignored){}
        });
        prefs.edit().putBoolean(KEY_NOTIFIED_PENDING,true).apply();
    }

    private void announceDone(HostDb.Record record,long elapsed){
        if(prefs.getBoolean(KEY_NOTIFIED_DONE,false))return;   // one result notice per device
        main.post(()->{
            try{android.widget.Toast.makeText(context,"U 音适配完成，耗时 "+elapsed+" ms",android.widget.Toast.LENGTH_SHORT).show();}
            catch(Throwable ignored){}
        });
        prefs.edit().putBoolean(KEY_NOTIFIED_DONE,true).apply();
    }

    /** Short status for the diagnostics panel; not used for control flow. */
    String state(){return state;}

    /** Milliseconds the last successful adaptation took, or -1 when none ran in this process. */
    long lastElapsedMs(){return lastElapsedMs;}

    /** Where that adaptation came from: stored, remote, or scan. */
    String lastSource(){return lastSource;}

    String peekTrace(){return peekTrace;}

    String remoteError(){return HostDbRemote.lastError;}

    long lastScanMs(){return lastScanMs;}

    long lastRemoteMs(){return lastRemoteMs;}

    void shutdown(){pool.shutdownNow();}
}
