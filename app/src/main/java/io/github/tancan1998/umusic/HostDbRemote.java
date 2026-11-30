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
    private static final String[] MIRRORS={
        "https://cdn.jsdelivr.net/gh/TanCan1998/umusic@main/hostdb/%d.json",
        "https://raw.githubusercontent.com/TanCan1998/umusic/main/hostdb/%d.json"
    };
    private static final int CONNECT_TIMEOUT_MS=3000;
    private static final int READ_TIMEOUT_MS=3000;

    /** Debug-only: last failure across mirrors, exposed through the resolver. */
    static volatile String lastError="";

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
    HostDb.Record fetch(int versionCode,long[] timingOut){
        List<Future<HostDb.Record>> futures=new ArrayList<>();
        for(String mirror:MIRRORS){
            final String url=String.format(java.util.Locale.US,mirror,versionCode);
            futures.add(pool.submit(new Callable<HostDb.Record>(){
                @Override public HostDb.Record call(){
                    long start=System.currentTimeMillis();
                    try{
                        HostDb.Record record=download(url);
                        if(record==null&&BuildConfig.DEBUG&&lastError.isEmpty())lastError="null-response";
                        if(BuildConfig.DEBUG&&timingOut!=null&&timingOut[0]==0)
                            timingOut[0]=System.currentTimeMillis()-start;
                        return record;
                    }catch(Throwable t){if(BuildConfig.DEBUG)lastError=t.getClass().getSimpleName()+":"+t.getMessage();return null;}
                }
            }));
        }
        long deadline=System.currentTimeMillis()+CONNECT_TIMEOUT_MS+READ_TIMEOUT_MS;
        try{
            while(System.currentTimeMillis()<deadline){
                for(Future<HostDb.Record> future:futures){
                    if(!future.isDone())continue;
                    HostDb.Record record=future.get();
                    if(record!=null){
                        cancelOthers(futures,future);
                        return record;
                    }
                }
                Thread.sleep(20);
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
            connection.setRequestProperty("User-Agent","umusic");
            connection.setInstanceFollowRedirects(true);
            int status=connection.getResponseCode();
            if(status!=200)return null;
            String body=read(connection.getInputStream());
            HostDb.Record record=HostDb.Record.fromJson(new JSONObject(body));
            if(record==null)return null;
            if(!record.source.isEmpty()&&"scan".equals(record.source))record.source="remote";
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
    static List<HostDb.Record> readBundled(android.content.Context context,String moduleApkPath){
        List<HostDb.Record> out=new ArrayList<>();
        android.content.res.AssetManager assets=null;
        try{
            assets=android.content.res.AssetManager.class.getConstructor().newInstance();
            java.lang.reflect.Method addAssetPath=android.content.res.AssetManager.class
                    .getMethod("addAssetPath",String.class);
            Object cookie=addAssetPath.invoke(assets,moduleApkPath);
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
