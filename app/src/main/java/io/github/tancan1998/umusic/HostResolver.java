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
    private static final String PREFS="umusic-host-adapt";
    private static final String KEY_NOTIFIED="notified";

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
        this.pool=Executors.newSingleThreadExecutor(r->{
            Thread t=new Thread(r,"umusic-resolve");
            t.setPriority(Thread.MIN_PRIORITY);
            t.setDaemon(true);
            return t;
        });
    }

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
        HostDb.Record stored=db.find(versionCode);
        if(stored!=null&&validate(stored))current=stored;
        return current;
    }

    /**
     * Ensures a record exists, starting background work when needed.
     *
     * <p>{@code allowScan} is false on the cold-start path: the splash gate must never pay for
     * a class scan. In that case only the store and the published database are consulted, and
     * the user is told once that an adaptation is running.
     */
    void ensure(boolean allowScan){
        HostDb.Record stored=peek();
        if(stored!=null||!resolving.compareAndSet(false,true))return;
        long started=System.currentTimeMillis();
        announceIfNeeded(allowScan,started);
        pool.execute(()->resolve(allowScan,started));
    }

    private void resolve(boolean allowScan,long started){
        try{
            HostDb.Record fromRemote=null;
            if(!allowScan){
                // Cold start: only the published database, never a scan.
                fromRemote=new HostDbRemote(pool).fetch(versionCode,null);
                if(fromRemote!=null&&validate(fromRemote))adopt(fromRemote,started);
                return;
            }
            java.util.concurrent.Future<HostDb.Record> remote=pool.submit(
                    ()->new HostDbRemote(pool).fetch(versionCode,null));
            HostDb.Record scanned=scanner.scan(versionCode,versionName,false,0);
            HostDb.Record chosen=null;
            if(scanned!=null&&validate(scanned))chosen=scanned;
            if(chosen==null){
                try{
                    HostDb.Record fetched=remote.get();
                    if(fetched!=null&&validate(fetched))chosen=fetched;
                }catch(Throwable ignored){}
            }else{
                remote.cancel(true);
            }
            if(chosen!=null)adopt(chosen,started);
        }catch(Throwable t){
            if(BuildConfig.DEBUG)Log.w(TAG,"resolve failed",t);
        }finally{
            resolving.set(false);
        }
    }

    private void adopt(HostDb.Record record,long started){
        record.createdAt=System.currentTimeMillis();
        db.put(record);
        db.prune(versionCode);
        current=record;
        long elapsed=System.currentTimeMillis()-started;
        if(BuildConfig.DEBUG)Log.i(TAG,"adapted "+versionCode+" in "+elapsed+"ms from "+record.source);
        announceDone(record,elapsed);
    }

    private boolean validate(HostDb.Record record){
        if(record==null)return false;
        for(java.util.Map.Entry<String,String> entry:record.roles.entrySet()){
            if(validator.resolve(entry.getKey(),entry.getValue())==null)return false;
        }
        return !record.roles.isEmpty();
    }

    private void announceIfNeeded(boolean allowScan,long started){
        if(allowScan)return;    // the settings path reports completion instead
        if(prefs.getBoolean(KEY_NOTIFIED,false))return;
        main.post(()->{
            try{android.widget.Toast.makeText(context,"U 音后台自动适配中",android.widget.Toast.LENGTH_SHORT).show();}
            catch(Throwable ignored){}
        });
        prefs.edit().putBoolean(KEY_NOTIFIED,true).apply();
    }

    private void announceDone(HostDb.Record record,long elapsed){
        if(prefs.getBoolean(KEY_NOTIFIED,false))return;   // already told once
        main.post(()->{
            try{android.widget.Toast.makeText(context,"U 音适配完成，耗时 "+elapsed+" ms",android.widget.Toast.LENGTH_SHORT).show();}
            catch(Throwable ignored){}
        });
        prefs.edit().putBoolean(KEY_NOTIFIED,true).apply();
    }

    void shutdown(){pool.shutdownNow();}
}
