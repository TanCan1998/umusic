package io.github.tancan1998.umusic;

import android.content.SharedPreferences;
import android.content.Context;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.json.JSONObject;

/**
 * Remembers which obfuscated host class plays which role, one resolution plan per host build.
 *
 * <p>Roles are semantic names such as {@code settings.drawer} or {@code settings.page}.
 * Everything is keyed by {@code <role>@<fingerprint>}, where the fingerprint combines the
 * host's versionCode with the identity hash of the class loader, so a host update
 * invalidates the plan while a plain restart reuses it.
 *
 * <p>A remembered name is never trusted blindly: {@link #resolve} re-loads it and runs the
 * role's own {@link Check} before use, so a stale or corrupted entry degrades into a fresh
 * discovery pass instead of a broken screen.
 */
final class HostCache {
    private static final String STORE="umusic-host-cache";
    private static final String KEY_FINGERPRINT="fingerprint";
    private static final String KEY_ROLES="roles";
    private static final Map<String,Class<?>> RESOLVED=new ConcurrentHashMap<>();
    private static String plan="";
    private static SharedPreferences store;
    private static volatile boolean loaded;
    private static volatile int hits,misses,rescans;
    private static volatile FingerprintSource source;
    private static volatile boolean bound;

    private HostCache(){}

    /**
     * Supplies the host build identity. Evaluated lazily because Application.attach runs
     * before PackageManager is usable; the first caller that actually needs a role
     * triggers binding, so persistence gets a real fingerprint instead of an empty one.
     */
    interface FingerprintSource{String get();}

    static void attach(SharedPreferences preferences,FingerprintSource fingerprintSource){
        store=preferences;
        source=fingerprintSource;
        bound=false;
        tryBind();
    }

    private static synchronized boolean tryBind(){
        if(bound||source==null||store==null)return bound;
        String value;
        try{value=source.get();}catch(Throwable t){return false;}
        if(value==null||value.isEmpty()||value.startsWith("unknown#"))return false;
        bind(store,value);
        bound=!plan.isEmpty();
        return bound;
    }

    /** versionCode + class loader identity: an OTA or a repack invalidates every role. */
    static String fingerprint(Context context,ClassLoader loader){
        String code=hostVersion(context);
        return code+"#"+Integer.toHexString(System.identityHashCode(loader));
    }

    /**
     * Host build identity. {@code PackageManager} is not usable during {@code Application.attach},
     * so fall back to the APK's own mtime and length, which still changes on every update and
     * stays constant across restarts of the same build.
     */
    private static String hostVersion(Context context){
        try{
            if(context!=null){
                android.content.pm.PackageInfo info=context.getPackageManager()
                        .getPackageInfo("com.tencent.qqmusic",0);
                if(info!=null&&info.versionCode>0)return info.versionCode+"@"+info.versionName;
            }
        }catch(Throwable ignored){}
        try{
            java.lang.reflect.Method current=Class.forName("android.app.ActivityThread")
                    .getDeclaredMethod("currentApplication");
            current.setAccessible(true);
            Object app=current.invoke(null);
            if(app instanceof android.content.Context){
                java.io.File apk=new java.io.File(((android.content.Context)app).getPackageCodePath());
                if(apk.isFile())return "file:"+apk.length()+'@'+apk.lastModified();
            }
        }catch(Throwable ignored){}
        return "unknown";
    }

    /**
     * Binds the plan to one host build. Safe to call before the host is fully attached:
     * when the fingerprint cannot be computed yet the later calls simply retry.
     */
    static synchronized void bind(SharedPreferences preferences,String hostFingerprint){
        if(preferences!=null)store=preferences;
        if(hostFingerprint==null||hostFingerprint.isEmpty()||"unknown#0".equals(hostFingerprint))return;
        if(hostFingerprint.equals(plan))return;
        plan=hostFingerprint;
        RESOLVED.clear();
        loaded=false;
        hits=0;misses=0;rescans=0;
    }

    static String fingerprint(){return plan;}

    /**
     * Returns the class for {@code role}: from memory, from the persisted plan, or freshly
     * discovered through {@code discover}. Every remembered answer is re-verified.
     */
    static Class<?> resolve(String role,ClassLoader cl,Check check,Discover discover)throws Exception{
        if(!bound)tryBind();   // attach may have been too early; retry on first real use
        // In-memory reuse works even before a fingerprint exists; only persistence needs one.
        if(plan.isEmpty()){
            String memo=role;
            Class<?> cached=RESOLVED.get(memo);
            if(cached!=null){hits++;return cached;}
            misses++;
            Class<?> found=discoverAndCheck(check,discover);
            if(found!=null)RESOLVED.put(memo,found);
            return found;
        }
        String key=key(role);
        Class<?> known=RESOLVED.get(key);
        if(known!=null){hits++;return known;}
        if(!loaded)load();
        String remembered=roles().optString(role,"");
        if(!remembered.isEmpty()){
            Class<?> verified=verify(remembered,cl,check);
            if(verified!=null){RESOLVED.put(key,verified);hits++;return verified;}
            rescans++;   // stale entry: forget it and discover again
            forget(role);
        }
        misses++;
        Class<?> found=discoverAndCheck(check,discover);
        if(found!=null){RESOLVED.put(key,found);remember(role,found.getName());}
        return found;
    }

    private static Class<?> discoverAndCheck(Check check,Discover discover)throws Exception{
        Class<?> found=discover.find();
        return found!=null&&check.test(found)?found:null;
    }

    interface Discover{Class<?> find()throws Exception;}
    interface Check{boolean test(Class<?> type)throws Exception;}

    private static Class<?> verify(String name,ClassLoader cl,Check check){
        try{
            Class<?> type=Class.forName(name,false,cl);
            return check.test(type)?type:null;
        }catch(Throwable t){return null;}
    }

    private static String key(String role){return role+'@'+plan;}

    private static synchronized void load(){
        loaded=true;
        if(store==null)return;
        try{
            if(!plan.equals(store.getString(KEY_FINGERPRINT,"")))return;
            JSONObject map=roles();
            for(java.util.Iterator<String> it=map.keys();it.hasNext();){
                String role=it.next();
                String name=map.optString(role,"");
                if(name.isEmpty())continue;
                try{RESOLVED.put(key(role),Class.forName(name,false,HostCache.class.getClassLoader()));}
                catch(Throwable ignored){}
            }
        }catch(Throwable ignored){}
    }

    private static JSONObject roles(){
        if(store==null||plan.isEmpty())return new JSONObject();
        try{
            // Never read a plan written for a different host build.
            if(!plan.equals(store.getString(KEY_FINGERPRINT,"")))return new JSONObject();
            return new JSONObject(store.getString(KEY_FINGERPRINT+"."+KEY_ROLES,"{}"));
        }
        catch(Throwable t){return new JSONObject();}
    }

    private static synchronized void remember(String role,String className){
        if(store==null||plan.isEmpty())return;
        try{
            JSONObject map=roles();
            if(className.equals(map.optString(role,"")))return;
            map.put(role,className);
            store.edit().putString(KEY_FINGERPRINT,plan)
                    .putString(KEY_FINGERPRINT+"."+KEY_ROLES,map.toString()).apply();
        }catch(Throwable ignored){}
    }

    private static synchronized void forget(String role){
        if(store==null||plan.isEmpty())return;
        try{
            JSONObject map=roles();
            if(!map.has(role))return;
            map.remove(role);
            store.edit().putString(KEY_FINGERPRINT+"."+KEY_ROLES,map.toString()).apply();
        }catch(Throwable ignored){}
    }

    /** "3 hit / 1 miss / 0 rescanned" for the diagnostics rows. */
    static String report(){return hits+" hit / "+misses+" miss / "+rescans+" rescanned";}

    /** Drops every in-memory role. The persisted plan survives until the host build changes. */
    static synchronized void reset(){
        RESOLVED.clear();
        loaded=false;
        hits=0;misses=0;rescans=0;
    }

    /** Structural helpers shared by role checks. */
    static boolean concrete(Class<?> type){return type!=null&&!type.isInterface()&&!Modifier.isAbstract(type.getModifiers());}

    static Field anyField(Class<?> owner,Class<?> fieldType){
        for(Class<?> c=owner;c!=null&&c!=Object.class;c=c.getSuperclass()){
            for(Field f:c.getDeclaredFields())if(fieldType.equals(f.getType()))return f;
        }
        return null;
    }

    static boolean hasMethod(Class<?> owner,String name,Class<?>... params){
        try{owner.getMethod(name,params);return true;}catch(Throwable t){return false;}
    }
}
