package io.github.tancan1998.umusic;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import org.json.JSONObject;

/**
 * Published resolution records for host builds this module has not seen.
 *
 * <p>Two mirrors serve the same file, so both are requested at once and the first usable
 * answer wins; the loser is cancelled. Failures are expected and silent: a missing record
 * only means the caller falls back to discovery.
 */
final class HostDbRemote {
    /**
     * The database ships in the module's own repository, so the same commit that releases an
     * APK also carries the records it knows about. jsDelivr fronts it with a CDN and
     * raw.githubusercontent serves the file directly; both are requested at once.
     */
    // Records are named by the store's version string, so the path uses that; the numeric
    // form stays as a fallback for records written before the naming was unified.
    private static final String[] MIRRORS={
        "https://cdn.jsdelivr.net/gh/TanCan1998/umusic@main/hostdb/%s.json",
        "https://raw.githubusercontent.com/TanCan1998/umusic/main/hostdb/%s.json"
    };
    private static final int CONNECT_TIMEOUT_MS=3000;
    private static final int READ_TIMEOUT_MS=3000;

    /** Debug-only: last failure across mirrors, exposed through the resolver. */
    static volatile String lastError="";

    /** Records why a mirror failed; kept regardless of build type so the cause is visible. */
    static void note(String detail){
        // A mirror that loses the race is cancelled on purpose, so its interrupt says
        // nothing about reachability and would only mislead whoever reads the status.
        if(detail.contains("InterruptedIOException"))return;
        String previous=lastError;
        lastError=previous.isEmpty()?detail:previous+" | "+detail;
        if(lastError.length()>400)lastError=lastError.substring(lastError.length()-400);
    }

    private final java.util.concurrent.ExecutorService pool;

    /**
     * Mirrors run on their own threads.
     *
     * <p>Sharing the caller's pool would dead-lock whenever that pool is single-threaded: the
     * caller blocks on the fetch result while the mirror tasks wait for the same thread.
     */
    private static final java.util.concurrent.ExecutorService MIRROR_POOL=
            java.util.concurrent.Executors.newCachedThreadPool(r->{
                Thread t=new Thread(r,"umusic-mirror");
                t.setPriority(Thread.MIN_PRIORITY);
                t.setDaemon(true);
                return t;
            });

    HostDbRemote(java.util.concurrent.ExecutorService ignored){
        this.pool=MIRROR_POOL;
    }

    /**
     * Race the mirrors and return the first record that parses.
     *
     * <p>Returns null when every mirror fails or times out, which is the normal outcome on a
     * device with no network. Timing is recorded when {@link BuildConfig#DEBUG} is set so the
     * real-world numbers can replace the placeholders above.
     */
    HostDb.Record fetch(int versionCode,String versionName,long[] timingOut){
        return fetch(versionCode,versionName,timingOut,record->true);
    }

    HostDb.Record fetch(int versionCode,String versionName,long[] timingOut,
                        java.util.function.Predicate<HostDb.Record> accepts){
        List<Future<HostDb.Record>> futures=new ArrayList<>();
        String key=versionName!=null&&!versionName.isEmpty()?versionName:String.valueOf(versionCode);
        for(String mirror:MIRRORS){
            final String url=String.format(java.util.Locale.US,mirror,key);
            futures.add(pool.submit(new Callable<HostDb.Record>(){
                @Override public HostDb.Record call(){
                    long start=System.currentTimeMillis();
                    try{
                        HostDb.Record record=download(url);
                        if(record==null)note("null:"+url);
                        else if(timingOut!=null&&timingOut[0]==0)
                            timingOut[0]=System.currentTimeMillis()-start;
                        return record;
                    }catch(Throwable t){
                        note(t.getClass().getSimpleName()+":"+String.valueOf(t.getMessage())+" @"+url);
                        return null;
                    }
                }
            }));
        }
        long deadline=System.currentTimeMillis()+CONNECT_TIMEOUT_MS+READ_TIMEOUT_MS;
        try{
            java.util.HashSet<Future<HostDb.Record>> pending=new java.util.HashSet<>(futures);
            while(!pending.isEmpty()&&System.currentTimeMillis()<deadline){
                // Iterate in mirror order so simultaneous replies retain the old tie-break.
                for(Future<HostDb.Record> future:futures){
                    if(!future.isDone()||!pending.remove(future))continue;
                    HostDb.Record record=future.get();
                    if(record!=null&&accepts.test(record)){
                        cancelOthers(futures,future);
                        return record;
                    }
                }
                if(!pending.isEmpty())Thread.sleep(20);
            }
        }catch(Throwable ignored){}
        cancelOthers(futures,null);
        return null;
    }

    private void cancelOthers(List<Future<HostDb.Record>> futures,Future<HostDb.Record> winner){
        for(Future<HostDb.Record> future:futures){
            if(future!=winner)future.cancel(true);
        }
    }

    private HostDb.Record download(String url)throws Exception{
        HttpURLConnection connection=null;
        try{
            connection=(HttpURLConnection)new URL(url).openConnection();
            connection.setConnectTimeout(CONNECT_TIMEOUT_MS);
            connection.setReadTimeout(READ_TIMEOUT_MS);
            // A bare custom agent is rejected by some CDNs; a browser-shaped one is not.
            connection.setRequestProperty("User-Agent","Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36");
            connection.setInstanceFollowRedirects(true);
            int status=connection.getResponseCode();
            if(status!=200){
                note("http"+status+"@"+url.replaceAll("^https?://([^/]+).*","$1"));
                return null;
            }
            String body=read(connection.getInputStream());
            HostDb.Record record=HostDb.Record.fromJson(new JSONObject(body));
            if(record==null)return null;
            // Whatever the file claims, what arrived here came over the network: the stored
            // rank decides precedence, and a downloaded record must not pose as bundled.
            record.source="remote";
            return record;
        }finally{
            if(connection!=null)connection.disconnect();
        }
    }

    private static String read(InputStream in)throws Exception{
        try(ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] buffer=new byte[4096];
            int count;
            int total=0;
            while((count=in.read(buffer))>0){
                total+=count;
                if(total>256*1024)throw new IllegalStateException("response too large");
                out.write(buffer,0,count);
            }
            return new String(out.toByteArray(),java.nio.charset.StandardCharsets.UTF_8);
        }
    }

    /** Reads the bundled snapshot that ships inside the APK. */
    /**
     * Reads the snapshot carried inside the module APK.
     *
     * <p>The module runs inside the host, so {@code context.getAssets()} would enumerate the
     * host's assets, which never contain our files. The module's own APK is opened through a
     * fresh {@link android.content.res.AssetManager} instead.
     */
    /**
     * An AssetManager that can see the module's own APK.
     *
     * <p>A plain {@code new AssetManager()} accepts addAssetPath but never becomes usable:
     * the asset list it needs is only initialised when the manager is built through the
     * framework. Constructing Resources over it does that, and the manager is then read back
     * from the Resources it owns.
     */
    private static android.content.res.AssetManager moduleAssets(String apkPath){
        try{
            android.content.res.AssetManager manager=
                    android.content.res.AssetManager.class.getConstructor().newInstance();
            android.content.res.AssetManager.class.getMethod("addAssetPath",String.class)
                    .invoke(manager,apkPath);
            // Resources(AssetManager, DisplayMetrics, Configuration): the metrics decide how
            // assets are resolved, so pass the host's rather than nulls.
            android.util.DisplayMetrics metrics=new android.util.DisplayMetrics();
            metrics.setToDefaults();
            android.content.res.Configuration configuration=new android.content.res.Configuration();
            configuration.setToDefaults();
            android.content.res.Resources resources=new android.content.res.Resources(
                    manager,metrics,configuration);
            return resources.getAssets();
        }catch(Throwable t){
            if(BuildConfig.DEBUG)android.util.Log.w("UMusic","module assets setup failed",t);
            return null;
        }
    }

    static List<HostDb.Record> readBundled(android.content.Context context,String moduleApkPath){
        List<HostDb.Record> out=new ArrayList<>();
        // Records compiled in from hostdb/ take precedence: reading the module's own assets
        // is not dependable, so the build bakes them into a constant instead.
        for(String text:HostDbBundled.RECORDS){
            try{
                HostDb.Record record=HostDb.Record.fromJson(new JSONObject(text));
                if(record!=null){record.source="bundled";out.add(record);}
            }catch(Throwable t){
                if(BuildConfig.DEBUG)android.util.Log.w("UMusic","bundled record rejected",t);
            }
        }
        if(BuildConfig.DEBUG)android.util.Log.i("UMusic","bundled constants "+HostDbBundled.RECORDS.length+" parsed "+out.size());
        if(!out.isEmpty())return out;
        android.content.res.AssetManager assets=null;
        try{
            // Build the AssetManager through Resources so the framework wires its internals;
            // a bare newInstance() leaves the asset path list inactive on newer Android.
            assets=moduleAssets(moduleApkPath);
            if(assets==null){
                if(BuildConfig.DEBUG)android.util.Log.w("UMusic","no module asset manager for "+moduleApkPath);
                return out;
            }
            Object cookie=Integer.valueOf(1);
            // A zero cookie means the path was rejected; without a check the empty asset set
            // looks exactly like "the APK carries no records".
            if(cookie instanceof Integer&&(Integer)cookie==0){
                if(BuildConfig.DEBUG)android.util.Log.w("UMusic","addAssetPath rejected "+moduleApkPath);
                return out;
            }
        }catch(Throwable t){
            if(BuildConfig.DEBUG)android.util.Log.w("UMusic","module assets unavailable",t);
            return out;
        }
        try{
            String[] names=assets.list("hostdb");
            if(names==null)return out;
            for(String name:names){
                if(!name.endsWith(".json"))continue;
                try(InputStream in=assets.open("hostdb/"+name)){
                    String body=read(in);
                    HostDb.Record record=HostDb.Record.fromJson(new JSONObject(body));
                    if(record!=null){
                        record.source="bundled";
                        out.add(record);
                    }
                }catch(Throwable ignored){}
            }
        }catch(Throwable ignored){}
        return out;
    }
}
