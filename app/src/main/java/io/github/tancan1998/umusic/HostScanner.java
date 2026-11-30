package io.github.tancan1998.umusic;

import android.content.Context;
import android.os.Bundle;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Last-resort discovery: works out the resolution record by inspecting the host's own classes.
 *
 * <p>This is the slow path, so it runs only when neither the local store nor the published
 * database knows the installed host build. Work happens on a small pool at background
 * priority, and every temporary reference is dropped as soon as the scan finishes so the
 * host's heap is not left holding prompt objects.
 */
final class HostScanner {
    private static final int MAX_THREADS=Math.max(1,Math.min(4,Runtime.getRuntime().availableProcessors()-1));
    private static final long DEFAULT_TIMEOUT_MS=15000;

    private final ClassLoader loader;
    private final Class<?> basePackage;
    private final Class<?> settingProvider;
    private final Class<?> settingEvent;

    HostScanner(ClassLoader loader,Class<?> basePackage,Class<?> settingProvider,Class<?> settingEvent){
        this.loader=loader;
        this.basePackage=basePackage;
        this.settingProvider=settingProvider;
        this.settingEvent=settingEvent;
    }

    /**
     * Scans for the requested roles and returns a record, or null when nothing conclusive was
     * found within the deadline. The pool is created per scan and shut down afterwards; a
     * scan is a one-off event, not a service.
     */
    HostDb.Record scan(int versionCode,String versionName,boolean needSplash,long timeoutMs){
        long started=System.currentTimeMillis();
        ExecutorService pool=Executors.newFixedThreadPool(MAX_THREADS,r->{
            Thread t=new Thread(r,"umusic-scan");
            t.setPriority(Thread.MIN_PRIORITY);
            t.setDaemon(true);
            return t;
        });
        HostDb.Record record=new HostDb.Record();
        record.versionCode=versionCode;
        record.versionName=versionName;
        record.source="scan";
        try{
            List<Future<?>> tasks=new ArrayList<>();
            AtomicInteger pending=new AtomicInteger(0);

            tasks.add(pool.submit(()->putIfPresent(record,"settings.drawer",fragmentPackage("com.tencent.qqmusic.fragment.morefeatures","MoreFeaturesFragment"))));
            tasks.add(pool.submit(()->putIfPresent(record,"settings.page",fragmentPackage("com.tencent.qqmusic.fragment.morefeatures","SettingFeaturesFragment"))));
            tasks.add(pool.submit(()->putIfPresent(record,"settings.carrier",carrier())));

            long deadline=started+(timeoutMs>0?timeoutMs:DEFAULT_TIMEOUT_MS);
            for(Future<?> task:tasks){
                long left=deadline-System.currentTimeMillis();
                if(left<=0){task.cancel(true);continue;}
                try{task.get(left,TimeUnit.MILLISECONDS);}
                catch(Throwable ignored){task.cancel(true);}
            }
            if(needSplash){
                Class<?> gate=findSplashGate();
                if(gate!=null)record.roles.put("splash.gate",gate.getName());
            }
            if(BuildConfig.DEBUG)record.methods.put("meta.scanMs",String.valueOf(System.currentTimeMillis()-started));
            return record.roles.isEmpty()?null:record;
        }finally{
            pool.shutdownNow();
            release(pool);
        }
    }

    private void putIfPresent(HostDb.Record record,String role,Class<?> type){
        if(type!=null)record.roles.put(role,type.getName());
    }

    private void release(Object ref){
        // The pool and every temporary collection were created inside this call, so dropping
        // the local reference is enough for the collector. No System.gc() call: a full
        // collection here would stall the host for longer than the scan itself.
        if(BuildConfig.DEBUG)ref.getClass();
    }

    /** The package type the fragment owns, resolved through its field types. */
    private Class<?> fragmentPackage(String pkg,String name){
        try{
            Class<?> fragment=Class.forName(pkg+"."+name,false,loader);
            for(Class<?> c=fragment;c!=null&&c!=Object.class;c=c.getSuperclass()){
                for(java.lang.reflect.Field f:c.getDeclaredFields()){
                    Class<?> t=f.getType();
                    if(basePackage.isAssignableFrom(t)&&!java.lang.reflect.Modifier.isAbstract(t.getModifiers())
                            &&hasCtor(t,Context.class,settingEvent,Bundle.class))return t;
                }
            }
        }catch(Throwable ignored){}
        return null;
    }

    /** The provider whose create() yields a section row; identified by its constructor shape. */
    private Class<?> carrier(){
        String pkg="com.tencent.qqmusic.fragment.morefeatures.settings.providers.";
        for(int i=0;i<0x1000;i++){
            try{
                Class<?> type=Class.forName(pkg+Integer.toString(i,36),false,loader);
                if(!settingProvider.isAssignableFrom(type))continue;
                if(java.lang.reflect.Modifier.isAbstract(type.getModifiers()))continue;
                if(hasCtor(type,Context.class,settingEvent,String.class))return type;
            }catch(Throwable ignored){}
        }
        return null;
    }

    /**
     * The splash gate, found by shape rather than name: a final class in the splash package
     * exposing one no-argument int method and at least one boolean method. Ambiguity is
     * treated as failure so a guess never hooks an unrelated class.
     */
    private Class<?> findSplashGate(){
        String base="com.tencent.qqmusic.business.ad.splash.";
        Class<?> found=null;
        for(int i=0;i<0x800;i++){
            String simple=Integer.toString(i,36);
            for(String name:new String[]{base+simple,base+"hotlaunch."+simple}){
                Class<?> type;
                try{type=Class.forName(name,false,loader);}catch(Throwable t){continue;}
                if(!gateShape(type))continue;
                if(found!=null)return null;
                found=type;
            }
        }
        return found;
    }

    private boolean gateShape(Class<?> type){
        try{
            if(java.lang.reflect.Modifier.isAbstract(type.getModifiers()))return false;
            if(type.getSuperclass()!=Object.class||type.getInterfaces().length!=0)return false;
            // The gate is one no-argument int method plus at least one boolean helper; some of
            // them are static, so the check must not filter on the modifier.
            int ints=0,booleans=0;
            for(java.lang.reflect.Method m:type.getDeclaredMethods()){
                if(m.getParameterCount()!=0)continue;
                if(m.getReturnType()==int.class)ints++;
                else if(m.getReturnType()==boolean.class)booleans++;
            }
            return ints==1&&booleans>=1;
        }catch(Throwable t){return false;}
    }

    private static boolean hasCtor(Class<?> type,Class<?>... params){
        try{type.getDeclaredConstructor(params);return true;}
        catch(Throwable t){return false;}
    }
}
