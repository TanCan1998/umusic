package io.github.tancan1998.umusic;

import android.content.Context;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.AtomicFile;
import android.util.Log;
import io.github.libxposed.api.XposedInterface;
import java.io.File;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.Map;
import java.util.concurrent.Executor;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONObject;

/** Reconciles the host playlist with the selected URL renderer in QQPlayerService. */
final class CastSync {
    static final String KEY="cast_sync";
    static final String PROCESS="com.tencent.qqmusic:QQPlayerService";
    private static final String TAG="UMusicCast";
    private static final String DLNA="com.tencent.qqmusicplayerprocess.qqmusicdlna.";
    private static final String PLAYLIST="com.tencent.qqmusicplayerprocess.audio.playlist.";
    private static final String SONG="com.tencent.qqmusicplayerprocess.songinfo.SongInfo";
    private static final String[] ROLES={"cast.progress","cast.event","cast.state","cast.song","cast.song_id"};
    private static final long INTERVAL_MS=1500;
    static final long FRESH_MS=4500;
    private static final Pattern TIME=Pattern.compile("([0-9]{1,3}):([0-5][0-9]):([0-5][0-9])(?:\\.([0-9]{1,3}))?");
    private static final Pattern XML_ID=Pattern.compile("<qq:songID>\\s*([0-9]{1,19})\\s*</qq:songID>");
    private static final String TRACK_EVENT="ACTION_FILTER_DLNA_CURRENTTRACKINFO_CHANGED";

    private final Context context;
    private final Targets targets;
    private final Field serviceField;
    private final Method active,currentDevice,deviceId,position,transport,beyondQueue,seek;
    private Method nativeDeviceId;
    private final ThreadLocal<Boolean> resuming=new ThreadLocal<>();
    private final java.util.concurrent.atomic.AtomicReference<Bookmark> bookmark=new java.util.concurrent.atomic.AtomicReference<>();
    private record Bookmark(Route route,long song,long position,long at) {}
    private final Handler main=new Handler(Looper.getMainLooper());
    private final Executor worker=Executors.newSingleThreadExecutor(task->{
        Thread thread=new Thread(task,"umusic-cast");
        thread.setDaemon(true);
        return thread;
    });
    private final AtomicBoolean inFlight=new AtomicBoolean();
    private final AtomicLong generation=new AtomicLong();
    private final ThreadLocal<Boolean> ownEvent=new ThreadLocal<>();
    private volatile long nextPoll;
    private volatile Snapshot snapshot;
    private long lastUnmatchedId,lastUnmatchedAt;
    private String lastTransport;
    private Route lastRoute;

    private record Targets(Method progress,Method event,Method state,Method song,Method songId) {}
    private record Route(Object service,String id) {}
    private record Snapshot(Object playlist,Route route,long position,long duration,long sampledAt,
                            long generation,long songId,boolean playing) {}

    private CastSync(Context context,ClassLoader loader,Targets targets)throws ReflectiveOperationException{
        this.context=context;
        this.targets=targets;
        Class<?> service=Class.forName(DLNA+"IQPlayService",false,loader);
        Class<?> callback=Class.forName(DLNA+"IQPlayActionCallback",false,loader);
        Class<?> device=Class.forName(DLNA+"QPlayDevice",false,loader);
        serviceField=Class.forName(DLNA+"QPlayServiceHelper",false,loader).getField("sService");
        if(!Modifier.isStatic(serviceField.getModifiers())||serviceField.getType()!=service){
            throw new NoSuchFieldException("sService");
        }
        active=service.getMethod("isCurRendererNotPCMMode");
        currentDevice=service.getMethod("getCurrentDevice");
        deviceId=device.getMethod("getUDN");
        position=service.getMethod("getPositionInfo",callback);
        transport=service.getMethod("getTransportInfo",callback);
        beyondQueue=service.getMethod("isBeyondQueueSize");
        seek=service.getMethod("seek",long.class,callback);
    }

    private boolean installResume(Entry module,ClassLoader loader,HostDb.Record record){
        var handles=new java.util.ArrayList<XposedInterface.HookHandle>();
        try{
            Class<?> device=Class.forName(DLNA+"LibUpnpDevice",false,loader);
            Class<?> upnp=Class.forName(DLNA+"LibUpnp",false,loader);
            HostDb.Target target=record.target("cast.resume");
            if(target==null||!target.owner.startsWith(targets.progress().getDeclaringClass().getName()+"$"))return false;
            Class<?> task=Class.forName(target.owner,false,loader);
            if(!Runnable.class.isAssignableFrom(task))return false;
            Method resume=method(record,"cast.resume",task,void.class);
            Method play=staticCommand(record,"cast.play",upnp,device);
            Method pause=staticCommand(record,"cast.pause",upnp,device);
            nativeDeviceId=device.getMethod("getUDN");
            handles.add(module.hook(resume).setId("umusic-cast-resume").setExceptionMode(XposedInterface.ExceptionMode.PROTECTIVE).intercept(chain->{
                resuming.set(Boolean.TRUE);
                try{return chain.proceed();}finally{resuming.remove();}
            }));
            handles.add(module.hook(pause).setId("umusic-cast-pause").setExceptionMode(XposedInterface.ExceptionMode.PROTECTIVE).intercept(this::pause));
            handles.add(module.hook(play).setId("umusic-cast-play").setExceptionMode(XposedInterface.ExceptionMode.PROTECTIVE).intercept(this::play));
            return true;
        }catch(ReflectiveOperationException|RuntimeException|LinkageError error){
            for(var handle:handles)handle.unhook();
            return false;
        }
    }

    private static Method staticCommand(HostDb.Record record,String key,Class<?> owner,Class<?> device)throws ReflectiveOperationException{
        HostDb.Target target=record.target(key);
        if(target==null||!owner.getName().equals(target.owner)||target.params.length!=1||!device.getName().equals(target.params[0]))throw new NoSuchMethodException(key);
        Method command=owner.getDeclaredMethod(target.method,device);
        if(!Modifier.isStatic(command.getModifiers())||command.getReturnType()!=boolean.class)throw new NoSuchMethodException(key);
        return command;
    }

    private Route commandRoute(Object device)throws ReflectiveOperationException{
        Route current=route();
        return current!=null&&device!=null&&current.id().equals(nativeDeviceId.invoke(device))?current:null;
    }

    private Map<?,?> readPosition(Route route)throws ReflectiveOperationException{
        Object data=position.invoke(route.service(),(Object)null);
        return data instanceof Map<?,?> values?values:java.util.Collections.emptyMap();
    }

    private Object pause(XposedInterface.Chain chain)throws Throwable{
        Object result=chain.proceed();
        bookmark.set(null);
        if(!Boolean.TRUE.equals(result))return result;
        try{
            if(!enabled())return result;
            Route current=commandRoute(chain.getArg(0));
            if(current==null)return result;
            Map<?,?> values=readPosition(current);
            long id=trackId(values), at=timeMs(values.get("RelTime"));
            if(id>0&&at>2000&&current.equals(route()))bookmark.set(new Bookmark(current,id,at,SystemClock.elapsedRealtime()));
        }catch(ReflectiveOperationException|RuntimeException error){debugFailure(error);}
        return result;
    }

    private Object play(XposedInterface.Chain chain)throws Throwable{
        Bookmark saved=bookmark.getAndSet(null);
        boolean restore=false;
        try{
            if(saved!=null&&resuming.get()!=null&&enabled()&&saved.route().equals(commandRoute(chain.getArg(0)))
                    &&SystemClock.elapsedRealtime()-saved.at()<12*60*60_000L){
                Route current=saved.route();
                Map<?,?> values=readPosition(current);
                String state=(String)transport.invoke(current.service(),(Object)null);
                // On the affected renderer Pause reports STOPPED but still retains the
                // same song and a nonzero position until the next Play resets the clock.
                long at=timeMs(values.get("RelTime"));
                restore="STOPPED".equals(state)&&trackId(values)==saved.song()&&Math.abs(at-saved.position())<=2000;
            }
        }catch(ReflectiveOperationException|RuntimeException error){debugFailure(error);}
        Object result=chain.proceed();
        if(!restore||!Boolean.TRUE.equals(result))return result;
        try{
            Route current=saved.route();
            for(int attempt=0;attempt<5;attempt++){
                if(!current.equals(route())||!enabled())break;
                Map<?,?> values=readPosition(current);
                long id=trackId(values), at=timeMs(values.get("RelTime"));
                if(id>0&&id!=saved.song())break;
                if(id==saved.song()&&at>=0&&at<saved.position()-2000
                        &&"PLAYING".equals(transport.invoke(current.service(),(Object)null))
                        &&current.equals(route())&&Boolean.TRUE.equals(seek.invoke(current.service(),saved.position(),null))){
                    snapshot=null;
                    if(BuildConfig.DEBUG)Log.i(TAG,"restored paused renderer position");
                    break;
                }
                if(at>=saved.position()-1500)break;
                if(attempt<4)Thread.sleep(160);
            }
        }catch(InterruptedException interrupted){Thread.currentThread().interrupt();}
        catch(ReflectiveOperationException|RuntimeException error){debugFailure(error);}
        return result;
    }

    static boolean supports(ClassLoader loader,HostDb.Record record){
        try{return resolve(loader,record)!=null;}
        catch(ReflectiveOperationException|RuntimeException|LinkageError error){return false;}
    }

    static boolean install(Entry module,Context context,ClassLoader loader,HostDb.Record record){
        XposedInterface.HookHandle events=null;
        try{
            Targets targets=resolve(loader,record);
            if(targets==null)return false;
            CastSync sync=new CastSync(context,loader,targets);
            events=module.hook(targets.event()).setId("umusic-cast-event")
                    .setExceptionMode(XposedInterface.ExceptionMode.PROTECTIVE).intercept(sync::event);
            module.hook(targets.progress()).setId("umusic-cast-progress")
                    .setExceptionMode(XposedInterface.ExceptionMode.PROTECTIVE).intercept(sync::progress);
            boolean resume=sync.installResume(module,loader,record);
            Log.i(TAG,"event and position hooks installed from "+record.source+"; resume="+resume);
            return true;
        }catch(ReflectiveOperationException|RuntimeException|LinkageError error){
            if(events!=null)events.unhook();
            Log.w(TAG,"host cast hooks unavailable",error);
            return false;
        }
    }

    private static Targets resolve(ClassLoader loader,HostDb.Record record)throws ReflectiveOperationException{
        if(record==null)return null;
        for(String role:ROLES)if(record.target(role)==null)return null;
        String owner=record.target(ROLES[0]).owner;
        if(!owner.startsWith(PLAYLIST))return null;
        Class<?> playlist=Class.forName(owner,false,loader);
        Class<?> song=Class.forName(SONG,false,loader);
        return new Targets(method(record,ROLES[0],playlist,long.class),
                method(record,ROLES[1],playlist,boolean.class,Intent.class),
                method(record,ROLES[2],playlist,void.class,int.class),
                method(record,ROLES[3],playlist,song),method(record,ROLES[4],song,long.class));
    }

    private static Method method(HostDb.Record record,String role,Class<?> owner,Class<?> result,
                                 Class<?>... arguments)throws ReflectiveOperationException{
        HostDb.Target target=record.target(role);
        if(target.classOnly()||!owner.getName().equals(target.owner)||arguments.length!=target.params.length){
            throw new NoSuchMethodException(role);
        }
        for(int i=0;i<arguments.length;i++){
            if(!arguments[i].getName().equals(target.params[i]))throw new NoSuchMethodException(role);
        }
        Method method=owner.getDeclaredMethod(target.method,arguments);
        if(method.getReturnType()!=result||Modifier.isStatic(method.getModifiers()))throw new NoSuchMethodException(role);
        method.setAccessible(true);
        return method;
    }

    static void saveEnabled(Context context,boolean enabled){
        AtomicFile file=preference(context);
        FileOutputStream output=null;
        try{
            output=file.startWrite();
            output.write(enabled?'1':'0');
            file.finishWrite(output);
        }catch(java.io.IOException error){
            if(output!=null)file.failWrite(output);
            Log.w(TAG,"unable to share cast preference",error);
        }
    }

    private static AtomicFile preference(Context context){
        return new AtomicFile(new File(context.getFilesDir(),"umusic-cast-enabled"));
    }

    private boolean enabled(){
        try{return preference(context).readFully()[0]=='1';}
        catch(FileNotFoundException absent){return true;}
        catch(java.io.IOException|IndexOutOfBoundsException error){return false;}
    }

    private Object event(XposedInterface.Chain chain)throws Throwable{
        Intent event=(Intent)chain.getArg(0);
        String action=event==null?null:event.getAction();
        if(action!=null&&ownEvent.get()==null&&(action.startsWith("ACTION_FILTER_DLNA_")
                ||"ACTION_FITLER_DLNA_LOST_CONTROL".equals(action))){
            generation.incrementAndGet();
            snapshot=null;
        }
        return chain.proceed();
    }

    private Object progress(XposedInterface.Chain chain)throws Throwable{
        Object playlist=chain.getThisObject();
        long now=SystemClock.elapsedRealtime();
        // No network calls or waits on this path. When polling stops, no timer keeps the
        // host awake; even while the UI polls, there are no device requests on a local route.
        if(now>=nextPoll&&inFlight.compareAndSet(false,true)){
            nextPoll=now+INTERVAL_MS;
            worker.execute(()->sample(playlist));
        }
        Snapshot current=snapshot;
        if(current!=null&&current.playlist()==playlist&&now-current.sampledAt()<=FRESH_MS
                &&current.generation()==generation.get()&&current.route().equals(route())){
            try{
                if(current.songId()==songId(playlist)){
                    return extrapolate(current.position(),current.duration(),now-current.sampledAt(),current.playing());
                }
            }catch(ReflectiveOperationException|RuntimeException ignored){}
        }
        return chain.proceed();
    }

    private Route route(){
        try{
            Object service=serviceField.get(null);
            // The service is in this same process. Never do cross-process Binder work
            // from the original progress getter if a future host relocates the service.
            if(!(service instanceof android.os.Binder)||!Boolean.TRUE.equals(active.invoke(service)))return null;
            Object device=currentDevice.invoke(service);
            String id=device==null?null:(String)deviceId.invoke(device);
            return id==null||id.isEmpty()?null:new Route(service,id);
        }catch(ReflectiveOperationException|RuntimeException ignored){return null;}
    }

    private void sample(Object playlist){
        boolean posted=false;
        try{
            long revision=generation.get();
            Route route=enabled()?route():null;
            if(route==null){snapshot=null;return;}
            long baseline=songId(playlist);
            String state=(String)transport.invoke(route.service(),(Object)null);
            if(!"PLAYING".equals(state)&&!"PAUSED_PLAYBACK".equals(state)){snapshot=null;return;}
            if(!route.equals(route())||revision!=generation.get())return;
            Object response=position.invoke(route.service(),(Object)null);
            if(!(response instanceof Map<?,?> values)){snapshot=null;return;}
            long sampledAt=SystemClock.elapsedRealtime();
            long positionMs=timeMs(values.get("RelTime"));
            long durationMs=timeMs(values.get("TrackDuration"));
            if(positionMs<0||(durationMs>0&&positionMs>durationMs+1000))return;
            long remoteId=trackId(values);
            // A clock without a track identity might actually belong to a track selected
            // directly on the speaker. Leave the host state untouched rather than mix them.
            if(remoteId<=0){snapshot=null;return;}
            posted=main.post(()->{
                try{apply(playlist,route,state,baseline,remoteId,positionMs,durationMs,sampledAt,revision);}
                catch(ReflectiveOperationException|RuntimeException error){debugFailure(error);}
                finally{inFlight.set(false);}
            });
        }catch(ReflectiveOperationException|RuntimeException error){debugFailure(error);}
        finally{if(!posted)inFlight.set(false);}
    }

    private void apply(Object playlist,Route route,String state,long baseline,long remoteId,
                       long positionMs,long durationMs,long sampledAt,long revision)throws ReflectiveOperationException{
        long age=SystemClock.elapsedRealtime()-sampledAt;
        if(age>FRESH_MS||revision!=generation.get()||!enabled()||!route.equals(route()))return;
        if(!route.equals(lastRoute)){lastRoute=route;lastUnmatchedId=0;lastTransport=null;}
        long localId=songId(playlist);
        if(localId!=baseline&&localId!=remoteId)return;
        if(remoteId>0&&remoteId!=localId){
            snapshot=null;
            // The native track callback may replenish the remote queue when it is exhausted.
            // Leave that to genuine device events, not our reconciliation pass.
            if(Boolean.TRUE.equals(beyondQueue.invoke(route.service())))return;
            if(remoteId==lastUnmatchedId&&sampledAt-lastUnmatchedAt<10_000)return;
            ownEvent.set(Boolean.TRUE);
            try{
                targets.event().invoke(playlist,new Intent(TRACK_EVENT)
                        .putExtra("QPLAY_LAST_PLAY_SONG_ID",Long.toString(remoteId)));
            }finally{ownEvent.remove();}
            localId=songId(playlist);
            if(localId!=remoteId){lastUnmatchedId=remoteId;lastUnmatchedAt=sampledAt;return;}
            if(BuildConfig.DEBUG)Log.i(TAG,"renderer track reconciled");
        }
        if(localId<=0||revision!=generation.get())return;
        lastUnmatchedId=0;
        boolean playing="PLAYING".equals(state);
        snapshot=new Snapshot(playlist,route,positionMs,durationMs,sampledAt,revision,localId,playing);
        targets.state().invoke(playlist,playing?4:5); // QQ Music's remote playing and paused states.
        if(BuildConfig.DEBUG&&!state.equals(lastTransport))Log.i(TAG,"renderer clock ready: "+state);
        lastTransport=state;
    }

    private long songId(Object playlist)throws ReflectiveOperationException{
        Object song=targets.song().invoke(playlist);
        return song==null?0:(Long)targets.songId().invoke(song);
    }

    private static void debugFailure(Exception error){
        if(BuildConfig.DEBUG)Log.w(TAG,"renderer sample skipped: "+error.getClass().getSimpleName());
    }

    static long extrapolate(long position,long duration,long elapsed,boolean playing){
        long value=position+(playing?Math.max(0,elapsed):0);
        return duration>0?Math.min(value,duration):value;
    }

    static long timeMs(Object value){
        if(!(value instanceof String text))return -1;
        Matcher time=TIME.matcher(text.trim());
        if(!time.matches())return -1;
        long seconds=Long.parseLong(time.group(1))*3600+Long.parseLong(time.group(2))*60+Long.parseLong(time.group(3));
        String fraction=time.group(4);
        return seconds*1000+(fraction==null?0:Integer.parseInt((fraction+"00").substring(0,3)));
    }

    static long trackId(Map<?,?> values){
        long id=positiveId(values.get("qq:songID"));
        if(id>0)return id;
        Object metadata=values.get("TrackMetaData");
        if(!(metadata instanceof String text)||text.length()>65_536)return 0;
        String trimmed=text.trim();
        if(trimmed.startsWith("{")){
            try{return positiveId(new JSONObject(trimmed).optString("songID"));}
            catch(org.json.JSONException ignored){return 0;}
        }
        Matcher match=XML_ID.matcher(trimmed);
        return match.find()?positiveId(match.group(1)):0;
    }

    private static long positiveId(Object value){
        if(!(value instanceof String text)||!text.matches("[0-9]{1,19}"))return 0;
        try{return Long.parseLong(text);}
        catch(NumberFormatException ignored){return 0;}
    }
}
