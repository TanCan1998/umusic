package io.github.tancan1998.umusic;

import android.app.Application;
import android.content.Context;
import android.content.SharedPreferences;
import android.util.Log;
import android.webkit.ValueCallback;
import io.github.libxposed.api.XposedModule;
import io.github.libxposed.api.XposedModuleInterface;
import io.github.libxposed.api.XposedInterface;
import java.lang.reflect.Method;
import java.util.LinkedHashMap;
import java.util.Map;
import java.io.File;
import java.io.FileOutputStream;
import org.json.JSONObject;

/** Exact signatures verified with MT against QQ Music 20.9.8.8/7608. */
public final class Entry extends XposedModule {
    private static final String TAG="UMusic";
    private ClassLoader loader;
    private Context context;
    private volatile SharedPreferences prefs;
    private final Map<String,Stat> stats=new LinkedHashMap<>();
    private long lastWrite;
    private final java.util.concurrent.atomic.AtomicBoolean startupNoticeHandled = new java.util.concurrent.atomic.AtomicBoolean();
    private volatile boolean toastShown;
    private volatile boolean startupComplete;
    private final android.os.Handler main=new android.os.Handler(android.os.Looper.getMainLooper());
    private android.os.Handler writer;
    private synchronized boolean hasBusinessHooks() {
        for (Map.Entry<String, Stat> feature : stats.entrySet()) {
            if (!UiFeatures.VISIBILITY_LISTENER.equals(feature.getKey()) && feature.getValue().installed > 0) {
                return true;
            }
        }
        return false;
    }
    private static final class Stat {
        int installed,expected; long entered,hits; String error="";
    }
    @Override public void onPackageLoaded(XposedModuleInterface.PackageLoadedParam p) {
        if (!"com.tencent.qqmusic".equals(p.getPackageName())) return;
        loader=p.getDefaultClassLoader();
        String process=Application.getProcessName();
        if(CastSync.PROCESS.equals(process)){
            startCastProcess();
            return;
        }
        if(!"com.tencent.qqmusic".equals(process))return;
        android.os.HandlerThread diagnostics=new android.os.HandlerThread("umusic-diagnostics");diagnostics.start();writer=new android.os.Handler(diagnostics.getLooper());
        try {
            try{
                Method resume=android.app.Instrumentation.class.getDeclaredMethod("callActivityOnResume",android.app.Activity.class);
                hook(resume).setId("umusic-toast-resume").intercept(new XposedInterface.Hooker(){
                    public Object intercept(XposedInterface.Chain c)throws Throwable{Object result=c.proceed();showToast((android.app.Activity)c.getArg(0));return result;}
                });deoptimize(resume);
            }catch(Throwable t){Log.w(TAG,"toast fallback unavailable",t);}
            Method attach=Application.class.getDeclaredMethod("attach",Context.class);
            hook(attach).setId("umusic-context").intercept(new XposedInterface.Hooker(){
                @Override public Object intercept(XposedInterface.Chain c) throws Throwable {
                    Object result=c.proceed();
                    // A module defect here must never abort host startup.
                    try{
                        context=(Context)c.getArg(0);
                        prefs=context.getSharedPreferences("umusic-purify",Context.MODE_PRIVATE);
                        registerToast((Application)c.getThisObject());
                        flush(true);
                    }catch(Throwable t){Log.w(TAG,"context capture failed",t);}
                    return result;
                }
            });
            try {
                Object app=Class.forName("android.app.ActivityThread").getDeclaredMethod("currentApplication").invoke(null);
                if(app instanceof Application){context=(Context)app;registerToast((Application)app);}
            } catch(Throwable ignored) {}
            if(context!=null)prefs=context.getSharedPreferences("umusic-purify",Context.MODE_PRIVATE);
            // Hooks capture their feature state immediately; only the storage-backed parts
            // wait for the host to be queryable. PackageManager is usually unusable during
            // attach, so the record is prepared again from the retry loop.
            boolean ready=context!=null&&prepareResolver(context);
            installAll(loader);
            installDiagnostics();
            if(ready)startHostResolution();
            else scheduleResolverInit(context);
        }catch(Throwable t){Log.e(TAG,"module initialization failed",t);}
        finally { startupComplete = true; }
    }
    private void startCastProcess(){
        Thread worker=new Thread(()->{
            try{
                Context app=null;
                int code=-1;
                for(int attempt=0;attempt<60&&code<=0;attempt++){
                    app=currentContext();
                    if(app!=null)code=HostResolver.installedVersionCode(app);
                    if(code<=0)Thread.sleep(100);
                }
                if(code<=0)return;
                String name=HostResolver.installedVersionName(app);
                for(HostDb.Record bundled:HostDbRemote.readBundled(app,moduleApkPath())){
                    if(name.equals(bundled.versionName)&&(bundled.versionCode<=0||bundled.versionCode==code)
                            &&CastSync.install(this,app,loader,bundled))return;
                }
                HostDb db=new HostDb(app);
                HostDb.Record cached=db.find(code);
                if(cached!=null&&name.equals(cached.versionName)&&(cached.versionCode<=0||cached.versionCode==code)
                        &&CastSync.install(this,app,loader,cached))return;
                final int installedCode=code;
                HostDb.Record fetched=new HostDbRemote(null).fetch(code,name,null,
                        candidate->name.equals(candidate.versionName)
                                &&(candidate.versionCode<=0||candidate.versionCode==installedCode)
                                &&CastSync.supports(loader,candidate));
                if(fetched!=null)CastSync.install(this,app,loader,fetched);
            }catch(InterruptedException interrupted){Thread.currentThread().interrupt();}
            catch(Exception|LinkageError error){Log.w(TAG,"cast process setup",error);}
        },"umusic-cast-resolve");
        worker.setDaemon(true);
        worker.start();
    }

    /** Records hooks that registered before the store existed. */
    private synchronized void replayPendingHooks(){
        if(hostRecord==null||pendingHooks.isEmpty())return;
        for(Object[] entry:pendingHooks)rememberHook((String)entry[0],(Method)entry[1]);
        pendingHooks.clear();
        flushHooks();
    }

    /**
     * Path of the module's own APK.
     *
     * <p>{@code getModuleApplicationInfo()} is the documented source, but it can still be null
     * early in startup, so the framework's own module path is used as a fallback.
     */
    private String moduleApkPath(){
        try{
            android.content.pm.ApplicationInfo info=getModuleApplicationInfo();
            if(info!=null&&info.sourceDir!=null)return info.sourceDir;
        }catch(Throwable ignored){}
        try{
            Class<?> helper=Class.forName("io.github.libxposed.api.XposedModuleInterface$ModuleLoadedParam",false,loader);
            Object path=helper.getMethod("getModulePath").invoke(null);
            if(path instanceof String)return (String)path;
        }catch(Throwable ignored){}
        return null;
    }

    /** Registers every feature, then persists whatever the hooks resolved. */
    private void installAll(ClassLoader cl){
        install(cl);
        MembershipFeatures.install(this,cl);
        UiFeatures.install(this,cl);
        SearchFeatures.install(this,cl);
        AdFeatures.install(this,cl);
        DailySign.install(this,cl);
        flushHooks();
    }

    /** Resolution plumbing for the installed host build; survives for the process lifetime. */
    private HostResolver resolver;
    HostDb hostDb;
    volatile HostDb.Record hostRecord;
    private volatile boolean dirtyHooks;
    /** Hooks registered before the store was ready; replayed once it is. */
    private final java.util.List<Object[]> pendingHooks=new java.util.ArrayList<>();
    private HostValidator validator;

    /**
     * Builds the resolution stack once the host context is available.
     *
     * <p>The bundled snapshot is merged first so a known build never touches the network, and
     * the store is trimmed to the versions worth keeping. Actual resolution stays lazy: it
     * runs the first time a feature asks for a class name.
     */
    private boolean prepareResolver(Context app)throws Exception{
        int code=HostResolver.installedVersionCode(app);
        if(code<=0){resolveFailure="version";return false;}   // PackageManager not ready yet; caller retries later
        String name=HostResolver.installedVersionName(app);
        HostDb db=new HostDb(app);
        // Always merge: a known build must never need the network or a scan.
        String moduleApk=moduleApkPath();
        java.util.List<HostDb.Record> bundled=new java.util.ArrayList<>();
        String readNote="none";
        try{
            bundled=HostDbRemote.readBundled(app,moduleApk);
            readNote="ok";
        }catch(Throwable t){readNote=t.getClass().getSimpleName();}
        if(BuildConfig.DEBUG)Log.i(TAG,"bundled records "+bundled.size()+" from "+moduleApk);
        db.merge(bundled);
        db.prune(code);
        hostDb=db;
        // Hooks record into this record as they register; it starts from whatever the store
        // already knows so earlier resolutions are reused rather than rediscovered.
        HostDb.Record known=db.find(code);
        if(known==null){known=new HostDb.Record();known.versionCode=code;known.versionName=name;known.source="runtime";}
        hostRecord=known;
        replayPendingHooks();
        Class<?> base=Class.forName("com.tencent.qqmusic.fragment.morefeatures.settings.base.BaseSettingPackage",false,loader);
        Class<?> provider=Class.forName("com.tencent.qqmusic.fragment.morefeatures.settings.base.SettingProvider",false,loader);
        Class<?> event=Class.forName("com.tencent.qqmusic.fragment.morefeatures.settings.base.SettingEvent",false,loader);
        validator=new HostValidator(loader,base,provider,event);
        resolver=new HostResolver(app,db,code,name,validator,new HostScanner(loader,base,provider,event));
        resolveFailure="";
        return true;
    }

    private final java.util.concurrent.atomic.AtomicBoolean resolverReady=new java.util.concurrent.atomic.AtomicBoolean();
    private volatile Thread resolverThread;
    private volatile String resolveFailure="not-started";
    private volatile String bundleNote="";
    private final java.util.concurrent.atomic.AtomicBoolean settingsInstalled=new java.util.concurrent.atomic.AtomicBoolean();

    /**
     * Retries {@link #ensureResolver} on the main thread until it sticks.
     *
     * <p>Lifecycle callbacks are not a dependable trigger: the module can finish loading
     * after the first activity has already resumed, in which case no further resume ever
     * arrives for that activity. A short retry loop closes that gap without blocking startup.
     */
    /**
     * Initialises the resolver from a plain background thread.
     *
     * <p>Neither a lifecycle callback nor a main-looper task is dependable here: the module
     * can finish loading after the first activity has resumed, and at package-load time the
     * main looper may not be pumping yet. A short self-terminating thread retries until the
     * version becomes readable, then exits.
     */
    private void scheduleResolverInit(Context app){
        if(resolver!=null||resolverThread!=null)return;
        Thread thread=new Thread(()->{
            try{
                for(int attempt=0;attempt<60&&resolver==null;attempt++){
                    ensureResolver(currentContext());
                    if(resolver!=null)break;
                    Thread.sleep(500);
                }
            }catch(InterruptedException ignored){
            }finally{
                resolverThread=null;
            }
        },"umusic-resolver-init");
        thread.setPriority(Thread.MIN_PRIORITY);
        thread.setDaemon(true);
        resolverThread=thread;
        thread.start();
    }

    /** The host application context, however late the module finished loading. */
    private Context currentContext(){
        if(context!=null)return context;
        try{
            Object app=Class.forName("android.app.ActivityThread").getDeclaredMethod("currentApplication").invoke(null);
            if(app instanceof Context)context=(Context)app;
        }catch(Throwable ignored){}
        return context;
    }

    private void ensureResolver(Context app){
        if(app==null||resolver!=null)return;
        if(!resolverReady.compareAndSet(false,true))return;
        try{
            if(!prepareResolver(app)){
                resolverReady.set(false);   // not ready yet: retry on the next resume
                return;
            }
            startHostResolution();
        }catch(Throwable t){
            resolverReady.set(false);
            Log.w(TAG,"resolver init failed",t);
        }
    }

    private void startHostResolution() {
        resolver.onResolved = this::installResolvedHooks;
        HostDb.Record record = resolver.peek();
        if (settingsInstalled.compareAndSet(false, true)) {
            HostSettings.install(this, loader, record, validator);
        }
        installResolvedHooks();
        updateCastPreference();
        resolver.ensure(true,!playerBottomInstalled.get()||!castSupported);
    }

    private final java.util.concurrent.atomic.AtomicBoolean playerBottomInstalled = new java.util.concurrent.atomic.AtomicBoolean();
    private volatile boolean castSupported;

    private void installResolvedHooks() {
        HostDb.Record record = resolver.peek();
        if (record == null) return;
        castSupported=CastSync.supports(loader,record);
        if (playerBottomInstalled.compareAndSet(false, true)
                && !AdFeatures.installPlayerBottomPromotions(this, loader, record)) {
            playerBottomInstalled.set(false);
        }
        installSplash(loader);
    }

    private final java.util.concurrent.atomic.AtomicBoolean lifecycleRegistered=new java.util.concurrent.atomic.AtomicBoolean();
    private void registerToast(Application app){
        if(!lifecycleRegistered.compareAndSet(false,true))return;
        app.registerActivityLifecycleCallbacks(new Application.ActivityLifecycleCallbacks(){
            public void onActivityResumed(android.app.Activity a){
                ensureResolver(a.getApplicationContext());
                showToast(a);
            }
            public void onActivityCreated(android.app.Activity a,android.os.Bundle b){}
            public void onActivityStarted(android.app.Activity a){}
            public void onActivityPaused(android.app.Activity a){}
            public void onActivityStopped(android.app.Activity a){}
            public void onActivitySaveInstanceState(android.app.Activity a,android.os.Bundle b){}
            public void onActivityDestroyed(android.app.Activity a){}
        });
    }
    private void showToast(android.app.Activity a){
        DailySign.maybe(a.getApplicationContext());
        if (!startupComplete || !startupNoticeHandled.compareAndSet(false, true)) return;
        try {
            boolean available = hasBusinessHooks();
            String notice = StatusText.startupNotice(preferences(a).getBoolean("startup_toast", true), available);
            if (notice != null) {
                android.widget.Toast.makeText(a.getApplicationContext(), notice, android.widget.Toast.LENGTH_LONG).show();
                toastShown = true;
                Log.i(TAG, available ? "startup toast shown" : "startup failure toast shown");
            }
        } catch (Throwable error) {
            startupNoticeHandled.set(false);
            Log.w(TAG, "startup toast failed", error);
        }
        flush(true);
    }
    boolean enabled(String feature){
        try {SharedPreferences p=prefs;return p==null || (p.getBoolean("enabled",true)&&p.getBoolean(feature,true));}
        catch(Throwable t){return false;}
    }
    private synchronized Stat state(String f){Stat s=stats.get(f);if(s==null){s=new Stat();stats.put(f,s);}return s;}
    synchronized void expected(String feature){state(feature).expected++;}
    synchronized void installed(String feature){state(feature).installed++;}
    synchronized void entered(String feature){state(feature).entered++;flush(false);}
    synchronized void hit(String feature){state(feature).hits++;flush(false);}
    synchronized void warning(String feature,String target,Throwable error){state(feature).error+=target+": "+error.getClass().getSimpleName()+"; ";Log.w(TAG,target,error);}
    synchronized void note(String feature,String detail){state(feature).error+=detail+"; ";}
    /**
     * The method hostdb recorded for one role, or null when nothing is known.
     *
     * <p>Feature hooks share the record with the settings path, so the role name is the
     * feature and the record's entry names both class and method.
     */
    String recordedMethod(String feature,String owner){
        if(hostRecord==null)return null;
        String value=hostRecord.hooks.get(feature);
        if(value==null)return null;
        HostDb.Target target=HostDb.Target.decode(value);
        if(target==null||target.classOnly())return null;
        // Only trust the record when it points at the class this hook is written against.
        if(owner!=null&&!owner.equals(target.owner))return null;
        return target.method;
    }

    /** Debug-only tracing: logged, never folded into the diagnostics counters. */
    void debug(String feature,String detail){if(BuildConfig.DEBUG)Log.i(TAG,feature+" "+detail);}
    void replace(final String feature,String owner,String name,final Class<?> ret,final Object value,String...types){
        state(feature).expected++;
        String role=roleKey(feature,name,types.length);
        try{
            Class<?> cls=Class.forName(owner,false,loader);Class<?>[] args=new Class<?>[types.length];
            for(int i=0;i<types.length;i++)args[i]=type(types[i]);
            Method m=resolveHookFor(role,cls,name,ret,args);
            if(m==null)throw new NoSuchMethodException("no matching method");
            rememberHook(role,m);
            hook(m).setId("umusic-"+owner+"-"+name).setExceptionMode(XposedInterface.ExceptionMode.PROTECTIVE).intercept(new XposedInterface.Hooker(){
                @Override public Object intercept(XposedInterface.Chain c) throws Throwable {
                    Stat s=state(feature);s.entered++;
                    if(!enabled(feature)){flush(false);return c.proceed();}
                    s.hits++; if(s.hits<=3)Log.i(TAG,"blocked "+feature+" "+c.getExecutable());
                    flush(false);return value;
                }
            });state(feature).installed++;
        }catch(Throwable t){state(feature).error+=owner+"#"+name+": "+t.getClass().getSimpleName()+"; ";Log.w(TAG,"hook unavailable "+owner+"#"+name,t);}
    }
    /**
     * Finds the method a hook should attach to, preferring what a previous run learned.
     *
     * <p>Order: the stored target when it still resolves, then the caller's declared
     * signature, then a same-named method with the expected return type. The stored answer is
     * re-validated every time, so a host update degrades to a search rather than a bad hook.
     */
    Method resolveHookFor(String role,Class<?> declared,String name,Class<?> ret,Class<?>[] args){
        HostDb.Target stored=cachedHook(role);
        if(stored!=null){
            try{
                Class<?> owner=Class.forName(stored.owner,false,loader);
                Class<?>[] params=new Class<?>[stored.params.length];
                for(int i=0;i<params.length;i++)params[i]=type(stored.params[i]);
                Method m=owner.getDeclaredMethod(stored.method,params);
                if(m.getReturnType()==ret)return m;
            }catch(Throwable ignored){}
        }
        try{
            Method m=declared.getDeclaredMethod(name,args);
            if(m.getReturnType()==ret)return m;
        }catch(Throwable ignored){}
        return uniqueMethod(declared,name,ret);
    }

    /** The single method of that name with the expected return type, or null when ambiguous. */
    private static Method uniqueMethod(Class<?> owner,String name,Class<?> ret){
        Method match=null;
        for(Method candidate:owner.getDeclaredMethods()){
            if(!candidate.getName().equals(name))continue;
            if(candidate.getReturnType()!=ret)continue;
            if(match!=null)return null;
            match=candidate;
        }
        return match;
    }

    /** Stable identifier for one hook, independent of the class name it currently lives in. */
    static String roleKey(String feature,String name,int arity){
        return feature+"/"+name+"/"+arity;
    }

    /** Cached target for a role, already validated against the current classes. */
    HostDb.Target cachedHook(String role){
        HostDb.Record record=hostRecord;
        if(record==null)return null;
        return record.target(role);
    }

    /** Persists a resolved target so the next launch does not have to search again. */
    void rememberHook(String role,Method method){
        if(hostRecord==null){pendingHooks.add(new Object[]{role,method});return;}
        String[] params=new String[method.getParameterCount()];
        Class<?>[] types=method.getParameterTypes();
        for(int i=0;i<params.length;i++)params[i]=types[i].getName();
        hostRecord.put(role,new HostDb.Target(method.getDeclaringClass().getName(),method.getName(),params));
        dirtyHooks=true;
    }

    /**
     * Writes the learned targets back once, after all hooks are registered.
     *
     * <p>These targets only say what this launch's own code already knew; they are stored as
     * {@code runtime} so they can never pass for a resolution. A record of that rank is used
     * for the hooks that need a target but never stops the search for the published one.
     */
    synchronized void flushHooks(){
        if(!dirtyHooks||hostRecord==null||hostDb==null)return;
        dirtyHooks=false;
        hostDb.put(hostRecord);
    }

    private Class<?> type(String n)throws Exception{
        if(n.equals("boolean"))return boolean.class;if(n.equals("int"))return int.class;return Class.forName(n,false,loader);
    }
    private void install(ClassLoader cl){
        // The splash gate needs the host record, so it is installed once the resolver is
        // ready rather than here; see ensureResolver.
        replace("shake","com.tencentmusic.ad.tmead.core.widget.interactive.ShakeSensor","register",boolean.class,false);
        String mask="com.tencent.qqmusic.business.ad.recommend.TMEMaskAdManager";
        replace("mask",mask,"L",boolean.class,false);
        replace("mask",mask,"y",boolean.class,false);
        replace("mask",mask,"v",boolean.class,false,"android.content.Context","int");
        replace("mask",mask,"l0",void.class,null,"int","android.content.Context");
        replace("mask",mask,"b0",void.class,null);
        String mine="com.tencent.qqmusic.fragment.mymusic.recommend.MergeMyMusicAdManager";
        replace("mine",mine,"B",boolean.class,false);
        replace("mine",mine,"h",boolean.class,false,"boolean","java.lang.String");
        replace("mine",mine,"M",void.class,null,"java.util.ArrayList","int");
        state("mine").expected++;
        try{
            Method m=Class.forName(mine,false,cl).getDeclaredMethod("Q",boolean.class,ValueCallback.class);
            if(m.getReturnType()!=void.class)throw new NoSuchMethodException("return type mismatch");
            hook(m).setId("umusic-my-request").setExceptionMode(XposedInterface.ExceptionMode.PROTECTIVE).intercept(new XposedInterface.Hooker(){
                @Override public Object intercept(XposedInterface.Chain c)throws Throwable{
                    Stat s=state("mine");s.entered++;
                    if(!enabled("mine"))return c.proceed();
                    // The original disabled-position branch completes with Boolean.FALSE.
                    @SuppressWarnings("unchecked") ValueCallback<Boolean> callback=(ValueCallback<Boolean>)c.getArg(1);
                    if(callback!=null)callback.onReceiveValue(Boolean.FALSE);
                    s.hits++;flush(false);return null;
                }
            });state("mine").installed++;
        }catch(Throwable t){state("mine").error+="Q: "+t.getClass().getSimpleName();}
        Log.i(TAG,"installed "+report());flush(true);
    }
    /**
     * Hooks the splash decision method, discovered without relying on its class name.
     *
     * <p>Discovery is fail-closed: if the tag is not found, or the class does not expose
     * exactly one no-argument int method, nothing is hooked and the host keeps its default
     * behaviour. A wrong guess here would either break the splash or leak it, so silence is
     * preferred over a plausible match.
     */
    /**
     * Hooks the splash gate using only what is already stored.
     *
     * <p>This runs on the cold-start path, so it never scans: a class scan here would delay
     * the very screen it is meant to remove. When the installed build has no record yet the
     * gate is left alone, the user is told once that adaptation is happening in the
     * background, and the next launch picks up the result.
     */
    private final java.util.concurrent.atomic.AtomicBoolean splashInstalled=new java.util.concurrent.atomic.AtomicBoolean();
    private void installSplash(ClassLoader cl){
        // One gate hook per process. The retry after the record arrives is the normal way in
        // on a cold start, so the counters are only touched once the gate is really hooked.
        if(!splashInstalled.compareAndSet(false,true))return;
        if(resolver==null){warning("splash","resolver",new IllegalStateException("no resolver"));splashInstalled.set(false);return;}
        HostDb.Record record=resolver.peek();
        if(record==null){
            splashInstalled.set(false);   // retried once the record arrives
            resolver.ensure(false);       // network only, never a scan
            return;
        }
        Class<?> gate=validator.resolve("splash.gate",record.owner("splash.gate"));
        if(gate==null){splashInstalled.set(false);return;}
        // The stored record names the method; the shape fallback keeps working for hosts
        // recorded before that field existed.
        Method decision=validator.method(gate,record.methodOf("splash.gate"));
        if(decision==null)decision=singleIntMethod(gate);
        if(decision==null){splashInstalled.set(false);return;}
        expected("splash");
        try{
            hook(decision).setId("umusic-splash").setExceptionMode(XposedInterface.ExceptionMode.PROTECTIVE)
                    .intercept(new XposedInterface.Hooker(){
                        @Override public Object intercept(XposedInterface.Chain c)throws Throwable{
                            Stat st=state("splash");st.entered++;
                            if(!enabled("splash")){flush(false);return c.proceed();}
                            st.hits++;flush(false);return 7;   // any non-zero skips the splash
                        }
                    });
            state("splash").installed++;
        }catch(Throwable t){splashInstalled.set(false);warning("splash","hook",t);}
    }

    /** The one no-argument instance method returning int, or null when that is ambiguous. */
    private static Method singleIntMethod(Class<?> type){
        Method found=null;
        for(Method m:type.getDeclaredMethods()){
            if(m.getParameterCount()!=0)continue;
            if(java.lang.reflect.Modifier.isStatic(m.getModifiers()))continue;
            if(m.getReturnType()!=int.class)continue;
            if(found!=null)return null;
            found=m;
        }
        return found;
    }

    private void installDiagnostics(){
        try{
            Class<?> provider=Class.forName("com.tme.push.matrix.interprocess.contentprovider.MatrixContentProvider",false,loader);
            Method query=provider.getDeclaredMethod("query",android.net.Uri.class,String[].class,String.class,String[].class,String.class);
            hook(query).setId("umusic-status-query").intercept(new XposedInterface.Hooker(){
                @Override public Object intercept(XposedInterface.Chain c)throws Throwable{
                    android.net.Uri uri=(android.net.Uri)c.getArg(0);
                    if(uri==null || !"/umusic-status".equals(uri.getPath()))return c.proceed();
                    int uid=android.os.Binder.getCallingUid();
                    boolean allowed=uid==0 || uid==2000 || uid==android.os.Process.myUid() || uid==getModuleApplicationInfo().uid;
                    if(!allowed && context!=null){String[] pkgs=context.getPackageManager().getPackagesForUid(uid);if(pkgs!=null)for(String pkg:pkgs)if(pkg.equals("io.github.tancan1998.umusic"))allowed=true;}
                    if(!allowed)throw new SecurityException("private diagnostics");
                    android.database.MatrixCursor result=new android.database.MatrixCursor(new String[]{"key","value"});
                    result.addRow(new Object[]{"status",report()});return result;
                }
            });
        }catch(Throwable t){Log.w(TAG,"diagnostics endpoint unavailable",t);}
    }
    SharedPreferences preferences(Context c){if(prefs==null)prefs=c.getApplicationContext().getSharedPreferences("umusic-purify",Context.MODE_PRIVATE);return prefs;}
    String diagnostics(){return report();}
    void diagnosticChanged(){flush(true);}
    void settingChanged(){main.post(()->{UiFeatures.refresh();DailySign.maybe(context);});flush(true);}
    void updateCastPreference(){
        Context app=context;
        if(app!=null)CastSync.saveEnabled(app,enabled(CastSync.KEY));
    }
    private synchronized String report(){
        JSONObject root=new JSONObject();try{
            root.put("module","U音 1.10");root.put("pid",android.os.Process.myPid());root.put("signTasks",SignTasks.diagnostics());root.put("dailySignResult",DailySign.status());root.put("dailySignStreak",DailySign.streak());root.put("accountEventsReady",DailySign.accountEventsReady());
            root.put("adaptation","actual_hook_registration");root.put("time",System.currentTimeMillis());root.put("toastShown",toastShown);root.put("lifecycleRegistered",lifecycleRegistered.get());
            root.put("hostVersion",HostResolver.installedVersionCode(context));root.put("hostAdapted",resolver!=null&&resolver.peek()!=null);root.put("hostResolve",resolver==null?("none/"+resolveFailure):resolver.state());
            root.put("hostAdaptMs",resolver==null?-1:resolver.lastElapsedMs());root.put("hostAdaptFrom",resolver==null?"":resolver.lastSource());
            root.put("hostPeek",resolver==null?"":resolver.peekTrace());root.put("hostRemoteErr",resolver==null?"":resolver.remoteError());root.put("hostScanMs",resolver==null?-1:resolver.lastScanMs());root.put("hostRemoteMs",resolver==null?-1:resolver.lastRemoteMs());
            root.put("hostRemoteNote",resolver==null?"":resolver.firstOutcome);
            root.put("hostPut",hostDb==null?"":hostDb.putTrace);
            JSONObject cast=new JSONObject();
            cast.put("status",castSupported?"compatible":"unavailable");
            cast.put("enabled",enabled(CastSync.KEY));
            root.put(CastSync.KEY,cast);
            for(Map.Entry<String,Stat> e:stats.entrySet()){
                Stat s=e.getValue();JSONObject j=new JSONObject();j.put("expected",s.expected);j.put("installed",s.installed);j.put("status",s.installed==0?"unavailable":s.installed==s.expected?"installed":"partial");j.put("entered",s.entered);j.put("hits",s.hits);j.put("enabled",enabled(e.getKey()));j.put("error",s.error);root.put(e.getKey(),j);
            }
        }catch(Throwable ignored){}return root.toString();
    }
    private synchronized void flush(boolean force){
        // Release builds keep the on-demand diagnostics endpoint but stop writing status
        // files: the write is the only part that costs the host anything while it runs.
        if(!BuildConfig.DEBUG)return;
        if(context==null || writer==null)return;long now=android.os.SystemClock.elapsedRealtime();if(!force && now-lastWrite<1500)return;lastWrite=now;
        final String json=report();final Context app=context;
        writer.post(new Runnable(){public void run(){
            try{
                File dir=new File(app.getFilesDir(),"umusic");dir.mkdirs();
                File tmp=new File(dir,"status-"+android.os.Process.myPid()+".tmp");
                try(FileOutputStream stream=new FileOutputStream(tmp)){stream.write(json.getBytes(java.nio.charset.StandardCharsets.UTF_8));}
                if(!tmp.renameTo(new File(dir,"status-"+android.os.Process.myPid()+".json")))tmp.delete();
            }catch(Throwable t){Log.w(TAG,"status write failed",t);}
        }});
    }
}
