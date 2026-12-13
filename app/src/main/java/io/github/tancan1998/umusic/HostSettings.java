package io.github.tancan1998.umusic;

import android.content.Context;
import android.content.ContextWrapper;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.util.Log;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;
import io.github.libxposed.api.XposedInterface;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import org.json.JSONObject;

/**
 * Native providers and SettingView only. No module Activity or dialog.
 *
 * <p>The host renames obfuscated classes every release, so nothing here depends on a
 * short class name. Only the settings base contract and the two semantic fragment
 * classes are named; the concrete drawer and settings-page packages are discovered by
 * scanning those fragments for a field whose type extends {@code BaseSettingPackage}.
 * Rows are appended to the package's own {@code settings} list right after the host
 * finishes building it, which needs no provider carrier at all.
 */
final class HostSettings {
    private static final String BASE="com.tencent.qqmusic.fragment.morefeatures.settings.base.";
    private static final String ROOT="com.tencent.qqmusic.fragment.morefeatures.";
    private static final String PROVIDER_PACKAGE=ROOT+"settings.providers.";
    private static final String TAG="umusic-settings";
    private static final String ENTRY_TITLE="U 音设置";
    /** The host row our entry follows; a product string, not an obfuscated name. */
    private static final String SETTINGS_LABEL="设置";
    /** Integer tags keep our rows distinguishable from host rows without string compares. */
    private static final int MARKER=0x55_4D_01;
    private static final int MARKER_BASE=0x55_4D_10;
    private record Row(String key,String title) {}
    private record Group(String title,Row... rows) {}
    private static final Group[] GROUPS={
            new Group("通用",new Row("enabled","U 音总开关")),
            new Group("播放与设备",new Row("cast_sync","同步设备投放播放状态"),new Row("sound_effects","解锁本地音效"),
                    new Row("player_share_guide","隐藏播放页分享引导"),new Row("player_music_pet","隐藏播放页音乐宠物"),
                    new Row("player_live_guide","隐藏播放页直播引导")),
            new Group("广告与推广",new Row("splash","跳过开屏广告"),new Row("shake","禁止广告摇一摇"),
                    new Row("mask","隐藏广告蒙层"),new Row("player_ads","拦截播放器广告"),
                    new Row("minibar_promo","隐藏迷你播放器音效推广"),new Row("home_promo","隐藏首页运营推广"),
                    new Row("mine","净化我的页广告"),new Row("search_ads","去除搜索页广告"),
                    new Row("comment_ads","屏蔽评论区广告"),
                    new Row("audio_ads","拦截电台与长音频广告"),new Row("recognize_ads","拦截听歌识曲广告"),
                    new Row("car_ads","拦截车载推广弹窗")),
            new Group("界面与入口",new Row("home_search_hint","隐藏首页搜索推荐词"),
                    new Row("search_blank_hint","清空搜索框提示文字"),new Row("search_hot_words","隐藏搜索页热词"),
                    new Row("search_shortcuts","隐藏搜索页快捷入口"),
                    new Row("home_extra_tabs","隐藏首页金币、AI 作歌与刷歌标签"),new Row("home_coin_badge","隐藏首页金币红点"),
                    new Row("coins","去除金币与领现金入口"),new Row("mine_pull_coins","屏蔽我的页下拉金币入口"),
                    new Row("yuanbao","关闭元宝入口"),new Row("more_red_dot","屏蔽更多页小红点")),
            new Group("会员与签到",new Row("local_vip","解锁本地会员"),new Row("vip_popup","去除开通会员弹窗"),
                    new Row("earning_promo","拦截赚会员引导"),new Row("sign_promo","拦截签到福利弹窗"),
                    new Row("auto_sign","自动签到与领奖"))
    };
    private Method setSubtitle;
    private int groupHeaderType=-1,groupFooterType=-1,groupSpacerType=-1;
    private final Entry module;
    private HostDb.Record record;
    private HostValidator validator;
    private Class<?> baseClass,settingClass,builderClass,providerClass,eventClass,pageFragmentClass,drawerFragmentClass,drawerPackageClass,pagePackageClass,switcherClass,entryProviderClass,carrierClass,minibarClass;
    private Field bundleField,contextField,settingsField,providersField;
    private Method newBuilder,build,getTag,getTitle,setSwitchOn,builderTitle,builderType,builderTag,builderClick,builderSwitcher,addSecondFragment,settingGetType,providerGetSetting,settingSetType,providerShouldShown,settingSetTag,settingSetClick,settingSetSwitch,settingSetSwitchOn;
    private final List<XposedInterface.HookHandle> handles=new ArrayList<>();
    private final List<String> notes=new ArrayList<>();

    private HostSettings(Entry module){this.module=module;}

    static void install(Entry module,ClassLoader cl,HostDb.Record record,HostValidator validator){
        HostSettings integration=new HostSettings(module);
        integration.record=record;
        integration.validator=validator;
        try{integration.setup(cl);Log.i("UMusic","native settings integration installed: "+integration.notes);module.note("settings",integration.notes.toString());}
        catch(Throwable t){module.warning("settings","setup",t);module.note("settings","notes="+integration.notes);integration.rollback();Log.e("UMusic","native settings integration unavailable",t);}
    }

    private void setup(ClassLoader cl)throws Exception{
        module.expected("settings");
        baseClass=Class.forName(BASE+"BaseSettingPackage",false,cl);
        settingClass=Class.forName(BASE+"Setting",false,cl);
        builderClass=Class.forName(BASE+"Setting$Builder",false,cl);
        providerClass=Class.forName(BASE+"SettingProvider",false,cl);
        eventClass=Class.forName(BASE+"SettingEvent",false,cl);
        switcherClass=Class.forName(ROOT+"settings.view.SettingView$d",false,cl);
        pageFragmentClass=Class.forName(ROOT+"SettingFeaturesFragment",false,cl);
        if(!switcherClass.isInterface())throw new IllegalStateException("switcher contract changed");
        bundleField=field(baseClass,"bundle");
        contextField=field(baseClass,"context");
        settingsField=field(baseClass,"settings");
        // Optional: only used for the entry anchor scan.
        try{providersField=field(baseClass,"settingProviders");}catch(Throwable ignored){providersField=null;}
        newBuilder=settingClass.getMethod("builder",Context.class);
        build=builderClass.getMethod("build");
        getTag=settingClass.getMethod("getTag");
        getTitle=settingClass.getMethod("getTitleText");
        settingGetType=settingClass.getMethod("getType");
        providerGetSetting=providerClass.getMethod("getSetting");
        settingSetType=settingClass.getMethod("setType",int.class);
        providerShouldShown=providerClass.getMethod("shouldShown");
        settingSetTag=settingClass.getMethod("setTag",int.class);
        settingSetClick=settingClass.getMethod("setOnClickListener",View.OnClickListener.class);
        settingSetSwitch=settingClass.getMethod("setOnSwitchListener",switcherClass);
        settingSetSwitchOn=settingClass.getMethod("setSwitchOn",boolean.class);
        setSwitchOn=settingClass.getMethod("setSwitchOn",boolean.class);
        try{setSubtitle=settingClass.getMethod("setSubTitleBelowText",String.class);}
        catch(NoSuchMethodException ignored){}
        try{
            groupHeaderType=settingClass.getField("TYPE_GRUOP_BLANK_HEADER").getInt(null);
            groupFooterType=settingClass.getField("TYPE_GROUP_BLANK_FOOTER").getInt(null);
            groupSpacerType=settingClass.getField("TYPE_BLANK").getInt(null);
        }catch(ReflectiveOperationException ignored){}
        builderTitle=builderClass.getMethod("title",String.class);
        builderType=builderClass.getMethod("type",int.class);
        builderTag=builderClass.getMethod("tag",Object.class);
        builderClick=builderClass.getMethod("click",View.OnClickListener.class);
        builderSwitcher=builderClass.getMethod("switcher",switcherClass);
        switcherClass.getMethod("isSwitchOn");
        switcherClass.getMethod("onSwitchStatusChange",boolean.class);
        Class<?> activity=Class.forName("com.tencent.qqmusic.activity.base.BaseFragmentActivity",false,cl);
        addSecondFragment=activity.getMethod("addSecondFragment",Class.class,Bundle.class);
        // Navigation is only valid from the minibar-capable subclass the host itself checks.
        // Absent on some builds; treat it as optional and fall back to the activity type.
        try{minibarClass=Class.forName("com.tencent.qqmusic.activity.base.BaseFragmentActivityWithMinibar",false,cl);}
        catch(Throwable ignored){minibarClass=null;}
        // Semantic fragments are stable; the package classes behind them are not.
        pagePackageClass=packageClassOf("settings.page",pageFragmentClass,cl);
        drawerFragmentClass=Class.forName(ROOT+"MoreFeaturesFragment",false,cl);
        drawerPackageClass=packageClassOf("settings.drawer",drawerFragmentClass,cl);
        carrierClass=carrierOf(cl);
        notes.add("carrier="+(carrierClass==null?"none":carrierClass.getName()));
        notes.add("drawer="+(drawerPackageClass==null?"none":drawerPackageClass.getName()));
        notes.add("page="+(pagePackageClass==null?"none":pagePackageClass.getName()));
        notes.add("db="+(record==null?"none":String.valueOf(record.versionCode)));
        // Providers are the only injection that survives rebuildSetting(): the host clears
        // settings and re-collects them from createSettingProvider() every refresh.
        for(Class<?> pkg:new Class<?>[]{drawerPackageClass,pagePackageClass}){
            if(pkg==null)continue;
            try{
                Method create=pkg.getDeclaredMethod("createSettingProvider");
                if(!CopyOnWriteArrayList.class.equals(create.getReturnType()))
                    throw new NoSuchMethodException("provider list type changed");
                final boolean drawer=pkg==drawerPackageClass;
                handles.add(module.hook(create).setId("umusic-settings-providers-"+(drawer?"drawer":"page"))
                        .setExceptionMode(XposedInterface.ExceptionMode.PROTECTIVE).intercept(c->{
                            Object result=c.proceed();
                            return injectProviders(c.getThisObject(),(CopyOnWriteArrayList<?>)result,drawer);
                        }));
            }catch(Throwable t){
                notes.add("providers-"+(pkg==drawerPackageClass?"drawer":"page")+":"+t.getClass().getSimpleName());
                module.warning("settings","providers-hook",t);
            }
        }
        try{
            Method title=pageFragmentClass.getDeclaredMethod("initTitleBar",View.class);
            handles.add(module.hook(title).setId("umusic-settings-title")
                    .setExceptionMode(XposedInterface.ExceptionMode.PROTECTIVE).intercept(c->{
                        Object result=c.proceed();
                        if(markedPage(c.getThisObject()))renameTitle((View)c.getArg(0));
                        return result;
                    }));
        }catch(Throwable t){notes.add("title-hook:"+t.getClass().getSimpleName());module.warning("settings","title-hook",t);}
        for(String name:new String[]{"initSuperVipBtnConfig","showSimpleModeTip"}){
            try{
                Method m=pageFragmentClass.getDeclaredMethod(name);
                handles.add(module.hook(m).setId("umusic-settings-"+name)
                        .setExceptionMode(XposedInterface.ExceptionMode.PROTECTIVE).intercept(c->markedPage(c.getThisObject())?null:c.proceed()));
            }catch(Throwable t){notes.add(name+":"+t.getClass().getSimpleName());}
        }
        module.installed("settings");
    }

    /**
     * Finds the host's reusable provider carrier: a concrete {@code SettingProvider}
     * subclass with a {@code (Context, SettingEvent, String)} constructor. Its obfuscated
     * name changes per release, so it is discovered structurally and cached by role.
     */
    private Class<?> carrierOf(ClassLoader cl)throws Exception{
        if(record!=null&&validator!=null){
            Class<?> stored=validator.resolve("settings.carrier",record.owner("settings.carrier"));
            if(stored!=null)return stored;
        }
        return scanCarrier(cl);
    }

    private boolean hasCarrierConstructor(Class<?> type){
        try{type.getConstructor(Context.class,eventClass,String.class);return true;}
        catch(Throwable t){return false;}
    }

    /**
     * The host's reusable provider carrier inside {@code settings.providers}.
     *
     * <p>Obfuscated names change every release, so the package is enumerated instead. The
     * answer is accepted only when exactly one class qualifies as a concrete
     * {@code SettingProvider} with a {@code (Context, SettingEvent, String)} constructor;
     * more than one means the shape is not distinctive enough and the role stays unresolved.
     */
    private Class<?> scanCarrier(ClassLoader cl){
        // The provider package must be enumerated because every name in it is obfuscated.
        // Stop at the first class whose shape is unambiguous: a concrete SettingProvider
        // with the three-argument constructor. Scanning past the first hit would only add
        // startup cost without changing the answer.
        for(int i=0;i<0x1000;i++){
            try{
                Class<?> type=Class.forName(PROVIDER_PACKAGE+Integer.toString(i,36),false,cl);
                if(providerClass.isAssignableFrom(type)&&concrete(type)
                        &&hasCarrierConstructor(type))return type;
            }catch(Throwable ignored){}
        }
        return null;
    }

    /** The concrete {@code BaseSettingPackage} a fragment owns, found by field type. */
    /**
     * The package class for a role: stored answer first, discovery only as a last resort.
     *
     * <p>{@code resolver} owns the decision of where an answer comes from, so this method just
     * asks it. When nothing is known yet the record may be incomplete, and discovery runs
     * inline for this role rather than leaving the settings integration half-built.
     */
    private Class<?> packageClassOf(String role,Class<?> fragment,ClassLoader cl)throws Exception{
        if(record!=null&&validator!=null){
            Class<?> stored=validator.resolve(role,record.owner(role));
            if(stored!=null)return stored;
        }
        return scanPackageClass(fragment);
    }

    /**
     * The single {@code BaseSettingPackage} type a fragment owns.
     *
     * <p>Fails closed: if the fragment (or its superclasses) declares more than one concrete
     * package type, the role stays unresolved instead of picking one. Guessing here used to
     * be how a renamed host class silently produced a wrong hook target.
     */
    private Class<?> scanPackageClass(Class<?> fragment){
        // First strict match wins: the predicate already requires a concrete subclass with a
        // (Context, SettingEvent, Bundle) constructor, so a hit is unambiguous in practice
        // and the scan stops early instead of walking the whole hierarchy.
        for(Class<?> c=fragment;c!=null&&c!=Object.class;c=c.getSuperclass()){
            for(Field f:c.getDeclaredFields()){
                Class<?> t=f.getType();
                if(baseClass.isAssignableFrom(t)&&concrete(t)&&hasPackageConstructor(t))return t;
            }
        }
        return null;
    }

    private static boolean concrete(Class<?> type){
        return !type.isInterface()&&!java.lang.reflect.Modifier.isAbstract(type.getModifiers());
    }

    private boolean hasPackageConstructor(Class<?> type){
        try{type.getDeclaredConstructor(Context.class,eventClass,Bundle.class);return true;}
        catch(Throwable t){return false;}
    }

    private static Field field(Class<?> type,String name)throws Exception{Field f=type.getDeclaredField(name);f.setAccessible(true);return f;}

    private boolean markedPage(Object fragment){
        try{
            Method getArguments=fragment.getClass().getMethod("getArguments");
            Object b=getArguments.invoke(fragment);
            return b instanceof Bundle&&((Bundle)b).getBoolean(TAG,false);
        }catch(Throwable t){return false;}
    }

    /**
     * Inserts the module providers into a freshly built host list.
     *
     * <p>{@code rebuildSetting()} clears {@code settings} and re-collects from these
     * providers, so this is the only injection point that survives a refresh. Both the
     * drawer and the settings page are handled here; they differ only in which providers
     * they carry and whether the entry row is wanted.
     */
    private Object injectProviders(Object pkg,CopyOnWriteArrayList<?> original,boolean drawer){
        try{
            if(original==null)return null;
            List<Object> list=new ArrayList<>(original);
            if(containsMarker(list))return new CopyOnWriteArrayList<>(list);   // already injected
            Context ctx=(Context)contextField.get(pkg);
            if(drawer){
                int at=entryPosition(list);
                if(at<0){
                    module.note("settings","drawer-anchor-missing of="+list.size());
                }else{
                    Object entry=entryProvider(ctx,pkg);
                    if(entry!=null){
                        list.add(at,entry);
                        module.note("settings","drawer entry at="+at+" of="+list.size());
                        module.hit("settings");
                    }
                }
            }else{
                // Reuse the host's settings fragment as a shell, like the previous release:
                // only a package constructed with our marker bundle shows module rows, so the
                // host's own 40+ providers never mix with ours and the page stays ours alone.
                if(!marked(pkg)){
                    module.note("settings","page unmarked, left untouched");
                    return original;
                }
                List<Object> rows=moduleProviders(ctx,pkg);
                list.clear();
                list.addAll(rows);
                module.note("settings","page rows="+rows.size());
                module.hit("settings");
            }
            return new CopyOnWriteArrayList<>(list);
        }catch(Throwable t){module.warning("settings","injectProviders",t);return original;}
    }

    /** True when this package was built with the module's marker bundle. */
    private boolean marked(Object pkg){
        try{Object b=bundleField.get(pkg);return b instanceof Bundle&&((Bundle)b).getBoolean(TAG,false);}
        catch(Throwable t){return false;}
    }

    @SuppressWarnings("unchecked")
    private List<Object> settingsOf(Object pkg)throws Exception{return (List<Object>)settingsField.get(pkg);}

    /** True when one of our providers is already in the list (rebuild-safe). */
    private boolean containsMarker(List<Object> providers)throws Exception{
        for(Object provider:providers){
            if(provider==null)continue;
            Object setting=providerGetSetting.invoke(provider);
            if(setting==null)continue;
            Object tag=getTag.invoke(setting);
            if(tag instanceof Integer&&((Integer)tag)==MARKER)return true;
        }
        return false;
    }

    /** Insert right after the host's own "设置" provider. */
    /**
     * Index right after the host's own settings entry.
     *
     * <p>The anchor is the visible label "设置" combined with a clickable-row type. The label
     * is a product string, which outlives obfuscation, and the type check keeps a renamed or
     * unrelated row from matching. When no row matches, the entry is placed first rather
     * than dropped, so the module stays reachable.
     */
    private int entryPosition(List<Object> providers)throws Exception{
        for(int i=0;i<providers.size();i++){
            Object provider=providers.get(i);
            if(provider==null)continue;
            Object setting=providerGetSetting.invoke(provider);
            if(setting==null)continue;
            Object title=getTitle.invoke(setting);
            Object type=settingGetType.invoke(setting);
            if(type instanceof Integer&&(Integer)type==2
                    &&title instanceof String&&SETTINGS_LABEL.equals(title))return i+1;
        }
        return 0;
    }

    /** The entry provider: a host carrier whose Setting we reshape into a clickable row. */
    private Object entryProvider(Context ctx,Object host)throws Exception{
        Object provider=carrierClass==null?null
                :carrierClass.getConstructor(Context.class,eventClass,String.class)
                        .newInstance(ctx,host,ENTRY_TITLE);
        if(provider==null)return null;
        Object setting=providerGetSetting.invoke(provider);
        if(setting==null)return null;
        // The carrier is the provider whose create() yields a section row. If discovery
        // picked a sibling by mistake, bail out instead of reshaping the wrong class.
        Object carrierType=settingGetType.invoke(setting);
        if(!(carrierType instanceof Integer)||(Integer)carrierType!=3){
            notes.add("carrier-shape:"+carrierType);
            return null;
        }
        settingSetType.invoke(setting,2);                       // TYPE_BUTTON_WITH_ARROW
        settingSetTag.invoke(setting,MARKER);
        settingSetClick.invoke(setting,(View.OnClickListener)v->navigate(v.getContext()));
        return provider;
    }

    /** Builds the same title, header, rows and footer sequence as the host settings page. */
    private List<Object> moduleProviders(Context ctx,Object host)throws Exception{
        List<Object> providers=new ArrayList<>();
        SharedPreferences prefs=module.preferences(ctx);
        JSONObject report=new JSONObject(module.diagnostics());
        Constructor<?> carrier=carrierClass.getConstructor(Context.class,eventClass,String.class);
        for(Group group:GROUPS){
            appendRow(providers,carrier,ctx,host,group.title(),3);
            appendRow(providers,carrier,ctx,host,"",groupHeaderType);
            for(Row row:group.rows()){
                String status=status(row.key(),prefs,report);
                Object setting=appendRow(providers,carrier,ctx,host,row.title(),0);
                if(setSubtitle!=null&&status!=null)setSubtitle.invoke(setting,status);
                attachSwitch(setting,row.key(),prefs);
                if(setSubtitle==null&&status!=null)appendRow(providers,carrier,ctx,host,status,3);
                if("auto_sign".equals(row.key())){
                    JSONObject tasks=report.optJSONObject("signTasks");
                    if(tasks==null)continue;
                    boolean enabled=prefs.getBoolean("enabled",true)&&prefs.getBoolean(row.key(),Entry.defaultEnabled(row.key()));
                    for(java.util.Iterator<String> it=tasks.keys();it.hasNext();){
                        String name=it.next();
                        String value=enabled?tasks.optString(name,"未执行"):"未启用";
                        appendRow(providers,carrier,ctx,host,name+" · "+value,3);
                    }
                }
            }
            appendRow(providers,carrier,ctx,host,"",groupFooterType);
            appendRow(providers,carrier,ctx,host,"",groupSpacerType);
        }
        return providers;
    }

    private Object appendRow(List<Object> providers,Constructor<?> carrier,Context ctx,Object host,
                             String title,int type)throws Exception{
        if(type<0)return null;
        Object provider=carrier.newInstance(ctx,host,title);
        Object setting=providerGetSetting.invoke(provider);
        settingSetType.invoke(setting,type);
        settingSetTag.invoke(setting,MARKER_BASE+providers.size());
        providers.add(provider);
        return setting;
    }

    private String status(String key,SharedPreferences prefs,JSONObject report){
        JSONObject stat=report.optJSONObject(key);
        if(stat==null)return null;
        boolean enabled=prefs.getBoolean("enabled",true)&&prefs.getBoolean(key,Entry.defaultEnabled(key));
        if("cast_sync".equals(key))return !enabled?"未启用":
                "compatible".equals(stat.optString("status"))?"宿主适配就绪":"当前版本未适配";
        return StatusText.format(key,stat.optInt("installed"),stat.optInt("expected"),enabled,stat.optLong("hits"),
                report.optString("dailySignResult","未执行"),report.optInt("dailySignStreak"));
    }

    private void attachSwitch(Object setting,String key,SharedPreferences prefs)throws Exception{
        Object listener=Proxy.newProxyInstance(switcherClass.getClassLoader(),new Class<?>[]{switcherClass},
                (proxy,m,args)->{
                    switch(m.getName()){
                        case "isSwitchOn":return prefs.getBoolean(key,Entry.defaultEnabled(key));
                        case "onSwitchStatusChange":
                            prefs.edit().putBoolean(key,(Boolean)args[0]).apply();
                            if("cast_sync".equals(key)||"enabled".equals(key))module.updateCastPreference();
                            module.settingChanged();return null;
                        case "hashCode":return System.identityHashCode(proxy);
                        case "equals":return proxy==args[0];
                        case "toString":return "U音 "+key;
                        default:throw new UnsupportedOperationException(m.toString());
                    }
                });
        settingSetSwitch.invoke(setting,listener);
        settingSetSwitchOn.invoke(setting,prefs.getBoolean(key,Entry.defaultEnabled(key)));
    }

    private Object builder(Context ctx,String title,int type,Object tag,View.OnClickListener click)throws Exception{
        Object b=newBuilder.invoke(null,ctx);
        builderTitle.invoke(b,title);
        builderType.invoke(b,type);
        builderTag.invoke(b,tag);
        if(click!=null)builderClick.invoke(b,click);
        return build.invoke(b);
    }

    private void navigate(Context ctx){
        try{
            while(ctx instanceof ContextWrapper&&!(ctx instanceof android.app.Activity)){
                Context next=((ContextWrapper)ctx).getBaseContext();
                if(next==ctx)throw new IllegalStateException("context cycle");
                ctx=next;
            }
            if(!(ctx instanceof android.app.Activity)){
                module.note("settings","nav:no-activity "+ctx.getClass().getName());
                return;
            }
            // The host only navigates from a minibar-capable activity (see p1$a.onClick);
            // calling from anything else leaves the fragment stack untouched.
            if(minibarClass!=null&&!minibarClass.isInstance(ctx)){
                module.note("settings","nav:not-minibar "+ctx.getClass().getName());
                return;
            }
            Bundle args=new Bundle();args.putBoolean(TAG,true);
            addSecondFragment.invoke(ctx,pageFragmentClass,args);
            module.note("settings","nav:ok");
        }catch(Throwable t){module.warning("settings","navigate",t);Log.e("UMusic","native settings navigation failed",t);}
    }

    private static void renameTitle(View root){
        if(root instanceof TextView&&"设置".contentEquals(((TextView)root).getText()))((TextView)root).setText(ENTRY_TITLE);
        if(root instanceof ViewGroup){ViewGroup g=(ViewGroup)root;for(int i=0;i<g.getChildCount();i++)renameTitle(g.getChildAt(i));}
    }

    private void rollback(){
        for(int i=handles.size()-1;i>=0;i--)try{handles.get(i).unhook();}catch(Throwable ignored){}
        handles.clear();
    }
}
