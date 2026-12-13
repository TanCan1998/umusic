#!/usr/bin/env python3
"""Execute real HostSettings.java against narrow contracts modelled on QQ Music 21.0.5.5.

Fixtures mirror the 21.0.5.5 shape that broke the previous release: the drawer package
and the settings-page package are *different* obfuscated classes, the drawer no longer
lives in ``settings.packages.b`` (that name now holds an unrelated lambda class), and no
entry provider exists in the drawer list. HostSettings must therefore discover both
package classes from the semantic fragments and append rows itself.

This is not an Android/Vector integration test and never touches the phone.
"""
import os,pathlib,subprocess,tempfile
_jar=pathlib.Path(os.environ.get('ANDROID_JAR','.tools/android-all.jar'))
if not _jar.is_file():
    for _candidate in (pathlib.Path('/tmp/dl/android-all.jar'),pathlib.Path('.tools/android-all.jar')):
        if _candidate.is_file():_jar=_candidate;break
ANDROID_JAR=_jar
ROOT=pathlib.Path(__file__).resolve().parent.parent
BASE='com.tencent.qqmusic.fragment.morefeatures.settings.base'
MORE='com.tencent.qqmusic.fragment.morefeatures'
PROV=MORE+'.settings.providers'
files={}
def source(name,text):files[name.replace('.','/')+'.java']=text

source('android.content.pm.PackageInfo','''package android.content.pm; public class PackageInfo { public int versionCode; public String versionName; }''')
source('android.content.pm.PackageManager','''package android.content.pm; public class PackageManager { public PackageInfo getPackageInfo(String p,int f){PackageInfo i=new PackageInfo();i.versionCode=7755;i.versionName="21.0.5.5";return i;} }''')
source('android.content.Context','''package android.content; public class Context { public static final int MODE_PRIVATE=0; public ClassLoader getClassLoader(){return getClass().getClassLoader();} public android.content.pm.PackageManager getPackageManager(){return new android.content.pm.PackageManager();} public String getPackageCodePath(){return "/tmp/qqmusic.apk";} public android.content.SharedPreferences getSharedPreferences(String n,int m){return io.github.tancan1998.umusic.Entry.shared;} }''')
source('android.content.ContextWrapper','''package android.content; public class ContextWrapper extends Context { public Context getBaseContext(){return this;} }''')
source('android.app.Activity','''package android.app; public class Activity extends android.content.Context {}''')
source('android.content.SharedPreferences','''package android.content; public interface SharedPreferences { boolean getBoolean(String k,boolean v); String getString(String k,String d); Editor edit(); interface Editor { Editor putBoolean(String k,boolean v); Editor putString(String k,String v); Editor remove(String k); void apply(); }}''')
source('android.os.Bundle','''package android.os; public class Bundle { private final java.util.Map<String,Boolean> m=new java.util.HashMap<>();public void putBoolean(String k,boolean v){m.put(k,v);}public boolean getBoolean(String k,boolean v){return m.getOrDefault(k,v);} }''')
source('android.util.Log','''package android.util; public class Log {public static int i(String t,String m){return 0;}public static int w(String t,String m){return 0;}public static int w(String t,String m,Throwable e){return 0;}public static int e(String t,String m,Throwable e){return 0;}}''')
source('android.view.View','''package android.view; public class View {public interface OnClickListener {void onClick(View v);}public android.content.Context getContext(){return null;}}''')
source('android.view.ViewGroup','''package android.view; public class ViewGroup extends View {public int getChildCount(){return 0;}public View getChildAt(int i){return null;}}''')
source('android.widget.TextView','''package android.widget; public class TextView extends android.view.View {private CharSequence t="设置";public CharSequence getText(){return t;}public void setText(String s){t=s;}}''')
source('io.github.libxposed.api.XposedInterface','''package io.github.libxposed.api; import java.lang.reflect.Executable; public interface XposedInterface {enum ExceptionMode{PROTECTIVE}interface Hooker{Object intercept(Chain c)throws Throwable;}interface Chain{Object getThisObject();Object getArg(int i);Object proceed()throws Throwable;}interface HookHandle{void unhook();}interface HookBuilder{HookBuilder setId(String s);HookBuilder setExceptionMode(ExceptionMode m);HookHandle intercept(Hooker h);}HookBuilder hook(Executable e);}''')
source('io.github.tancan1998.umusic.Entry','''package io.github.tancan1998.umusic;
import java.lang.reflect.*;import java.util.*;import io.github.libxposed.api.XposedInterface;import io.github.libxposed.api.XposedInterface.*;
public class Entry implements XposedInterface {
 public static final Map<Executable,Hooker> hooks=new HashMap<>();public static String failId;public static int available=1;
 public HookBuilder hook(Executable m){return new HookBuilder(){String id;public HookBuilder setId(String s){id=s;return this;}public HookBuilder setExceptionMode(ExceptionMode mode){return this;}public HookHandle intercept(Hooker h){if(id.equals(failId))throw new IllegalStateException("registration failure");if(hooks.put(m,h)!=null)throw new AssertionError("duplicate hook");return ()->hooks.remove(m);}};}
 public interface Original{Object run()throws Throwable;}
 public static Object invoke(Object obj,Executable type,Object[] args,Original original){try{Hooker h=hooks.get(type);return h==null?original.run():h.intercept(new Chain(){public Object getThisObject(){return obj;}public Object getArg(int n){return args[n];}public Object proceed()throws Throwable{return original.run();}});}catch(Throwable e){if(e instanceof RuntimeException)throw (RuntimeException)e;throw new RuntimeException(e);}}
 public static final Prefs shared=new Prefs();
 public final Prefs prefs=shared;
 public android.content.SharedPreferences preferences(android.content.Context c){return prefs;}
 public String diagnostics(){return new org.json.JSONObject(Map.of("cast_sync",Map.of("status","compatible"),"signTasks",Map.of("普通日签","今日已签到"))).toString();}
 public void settingChanged(){}
 public static boolean defaultEnabled(String key){return !"search_blank_hint".equals(key);}
 public int castPreferenceUpdates=0;
 public void updateCastPreference(){castPreferenceUpdates++;}
 public final Set<String> expected=new LinkedHashSet<>(),installed=new LinkedHashSet<>(),hits=new LinkedHashSet<>(),warnings=new LinkedHashSet<>(),notes=new LinkedHashSet<>();
 public void expected(String f){expected.add(f);}public void installed(String f){installed.add(f);}public void hit(String f){hits.add(f);}
 public void warning(String f,String t,Throwable e){warnings.add(t+":"+e.getClass().getSimpleName());}
 public void note(String f,String d){notes.add(d);}
 public static class Prefs implements android.content.SharedPreferences {public final Map<String,Boolean> data=new HashMap<>();public final Map<String,String> strings=new HashMap<>();public boolean getBoolean(String k,boolean v){return data.getOrDefault(k,v);}public String getString(String k,String d){return strings.getOrDefault(k,d);}public Editor edit(){return new Editor(){public Editor putBoolean(String k,boolean v){data.put(k,v);return this;}public Editor putString(String k,String v){strings.put(k,v);return this;}public Editor remove(String k){strings.remove(k);data.remove(k);return this;}public void apply(){}};}}
}''')
source(BASE+'.SettingEvent',f'''package {BASE};public interface SettingEvent {{void onEvent(int n);}}''')
source(MORE+'.settings.view.SettingView',f'''package {MORE}.settings.view; public class SettingView {{public interface d{{boolean isSwitchOn();void onSwitchStatusChange(boolean b);}}}}''')
source(BASE+'.Setting',f'''package {BASE};
import android.content.Context;import android.view.View;import {MORE}.settings.view.SettingView;
public class Setting {{
 public static final int TYPE_GRUOP_BLANK_HEADER=8,TYPE_GROUP_BLANK_FOOTER=9,TYPE_BLANK=6;
 public int type;public String title,subtitle;public Object tag;public boolean on;public View.OnClickListener click;public SettingView.d listener;
 public void setSubTitleBelowText(String s){{subtitle=s;}}
 public static Builder builder(Context c){{return new Builder();}}
 public Object getTag(){{return tag;}}public String getTitleText(){{return title;}}public int getType(){{return type;}}public void setTitleText(String s){{title=s;}}public void setSwitchOn(boolean b){{on=b;}}
 public void setType(int v){{type=v;}}public void setTag(int v){{tag=Integer.valueOf(v);}}public void setOnClickListener(android.view.View.OnClickListener l){{click=l;}}public void setOnSwitchListener(SettingView.d l){{listener=l;}}public SettingView.d getOnSwitchListener(){{return listener;}}
 public static class Builder {{Setting s=new Setting();public Builder title(String v){{s.title=v;return this;}}public Builder type(int v){{s.type=v;return this;}}public Builder tag(Object v){{s.tag=v;return this;}}public Builder click(View.OnClickListener v){{s.click=v;return this;}}public Builder switcher(SettingView.d v){{s.listener=v;return this;}}
 public Setting build(){{if(s.type==0&&s.listener==null)throw new IllegalArgumentException("switch listener required");if((s.type==1||s.type==2)&&s.click==null)throw new IllegalArgumentException("click listener required");return s;}}
 }}
}}''')
source(BASE+'.SettingProvider',f'''package {BASE}; public abstract class SettingProvider {{protected final android.content.Context context;protected final SettingEvent host;protected final Setting setting;public SettingProvider(android.content.Context c,SettingEvent h){{context=c;host=h;setting=create();if(setting==null)throw new NullPointerException("setting is null");}}public abstract Setting create();public Setting getSetting(){{return setting;}}public boolean shouldShown(){{return true;}}public void onCreate(){{}}public void onResume(){{}}public void onPause(){{}}public void onDestroy(){{}}}}''')
# 21.0.5.5 shape: the base class both builds and REBUILDS through createSettingProvider().
source(BASE+'.BaseSettingPackage',f'''package {BASE}; import java.util.*; import java.util.concurrent.CopyOnWriteArrayList;
public abstract class BaseSettingPackage implements SettingEvent {{protected android.os.Bundle bundle;protected android.content.Context context;protected SettingEvent host;protected List<SettingProvider> settingProviders;protected final List<Setting> settings=new ArrayList<>();
 public BaseSettingPackage(android.content.Context c,SettingEvent h,android.os.Bundle b){{context=c;host=h;bundle=b;
  io.github.tancan1998.umusic.Entry.invoke(this,ctor(),new Object[]{{c,h,b}},()->{{build();return null;}});}}
 private static java.lang.reflect.Executable ctor(){{try{{return BaseSettingPackage.class.getDeclaredConstructor(android.content.Context.class,SettingEvent.class,android.os.Bundle.class);}}catch(Exception e){{throw new RuntimeException(e);}}}}
 private static java.lang.reflect.Executable rebuild(){{try{{return BaseSettingPackage.class.getDeclaredMethod("rebuildSetting");}}catch(Exception e){{throw new RuntimeException(e);}}}}
 private void build(){{settingProviders=createSettingProvider();if(settingProviders==null||settingProviders.size()<1)throw new IllegalArgumentException("settingProviders == null");fill();if(settings.size()<1)throw new IllegalArgumentException("settings == null");}}
 public abstract CopyOnWriteArrayList<SettingProvider> createSettingProvider();private void fill(){{for(SettingProvider p:settingProviders)if(p!=null&&p.shouldShown())settings.add(p.getSetting());}}
 public List<Setting> getSettings(){{return settings;}}public List<SettingProvider> getProviders(){{return settingProviders;}}
 public void rebuildSetting(){{io.github.tancan1998.umusic.Entry.invoke(this,rebuild(),new Object[0],()->{{CopyOnWriteArrayList<SettingProvider> fresh=createSettingProvider();settingProviders.clear();settingProviders.addAll(fresh);settings.clear();fill();return null;}});}}
 public void onCreate(){{}}public void onResume(){{}}public void onPause(){{}}public void onDestroy(){{}}public void onEvent(int n){{host.onEvent(n);}}
}}''')
source(PROV+'.z',f'''package {PROV};import {BASE}.*;
public class z extends SettingProvider {{public z(android.content.Context c,SettingEvent h,String s){{super(c,h);setting.setTitleText(s);}}public Setting create(){{return Setting.builder(context).type(3).build();}}}}''')
source(PROV+'.p1',f'''package {PROV};import {BASE}.*;
public class p1 extends SettingProvider {{public p1(android.content.Context c,SettingEvent h){{super(c,h);}}public Setting create(){{return Setting.builder(context).title("设置").type(2).tag("host-entry").click(v->{{}}).build();}}}}''')
# The real drawer in 21.0.5.5: obfuscated name "d", holds the 设置 row via p1.
source(MORE+'.settings.packages.d',f'''package {MORE}.settings.packages;import {BASE}.*;import java.util.concurrent.CopyOnWriteArrayList;
public class d extends BaseSettingPackage {{public static int originals=0,events=0;public d(android.content.Context c,SettingEvent h,android.os.Bundle b){{super(c,h,b);}}
 @SuppressWarnings("unchecked") public CopyOnWriteArrayList<SettingProvider> createSettingProvider(){{return (CopyOnWriteArrayList<SettingProvider>)io.github.tancan1998.umusic.Entry.invoke(this,createMethod(),new Object[0],()->{{originals++;CopyOnWriteArrayList<SettingProvider> l=new CopyOnWriteArrayList<>();l.add(new {PROV}.p1(context,this));l.add(new {PROV}.z(context,this,"定时关闭"));return l;}});}}
 private static java.lang.reflect.Executable createMethod(){{try{{return d.class.getDeclaredMethod("createSettingProvider");}}catch(Exception e){{throw new RuntimeException(e);}}}}
 public void onEvent(int n){{events++;host.onEvent(n);}}
}}''')
# The real settings page package in 21.0.5.5: obfuscated name "f", plain switches.
source(MORE+'.settings.packages.f',f'''package {MORE}.settings.packages;import {BASE}.*;import java.util.concurrent.CopyOnWriteArrayList;
public class f extends BaseSettingPackage {{public static int originals=0;
 public f(android.content.Context c,SettingEvent h,android.os.Bundle b){{super(c,h,b);}}
 @SuppressWarnings("unchecked") public CopyOnWriteArrayList<SettingProvider> createSettingProvider(){{return (CopyOnWriteArrayList<SettingProvider>)io.github.tancan1998.umusic.Entry.invoke(this,createMethod(),new Object[0],()->{{originals++;CopyOnWriteArrayList<SettingProvider> l=new CopyOnWriteArrayList<>();l.add(new {PROV}.z(context,this,"原设置"));return l;}});}}
 private static java.lang.reflect.Executable createMethod(){{try{{return f.class.getDeclaredMethod("createSettingProvider");}}catch(Exception e){{throw new RuntimeException(e);}}}}
}}''')
# The 21.0.5.5 regression itself: this name used to be the drawer package.
source(MORE+'.settings.packages.b',f'''package {MORE}.settings.packages;import {MORE}.settings.view.SettingView;
public final class b implements SettingView.d {{public boolean isSwitchOn(){{return true;}}public void onSwitchStatusChange(boolean v){{}}}}''')
source('com.tencent.qqmusic.activity.base.BaseFragmentActivity',f'''package com.tencent.qqmusic.activity.base;public class BaseFragmentActivity extends android.app.Activity{{public void addSecondFragment(Class<?> c,android.os.Bundle b){{}}}}''')
# Semantic fragments are the dynamic anchors: each owns a BaseSettingPackage field.
source(MORE+'.MoreFeaturesFragment',f'''package {MORE};public class MoreFeaturesFragment {{private Object adapter;private {MORE}.settings.packages.d l;public android.os.Bundle getArguments(){{return new android.os.Bundle();}}}}''')
source(MORE+'.SettingFeaturesFragment',f'''package {MORE}; public class SettingFeaturesFragment {{private {MORE}.settings.packages.f settingFeaturesPackage;public android.os.Bundle getArguments(){{return new android.os.Bundle();}}private void initTitleBar(android.view.View v){{}}private void initSuperVipBtnConfig(){{}}private void showSimpleModeTip(){{}}}}''')
source('io.github.tancan1998.umusic.NativeSettingsContractTest',f'''package io.github.tancan1998.umusic;
import {BASE}.*;import {MORE}.settings.packages.*;import java.util.*;
public class NativeSettingsContractTest {{
 static void check(boolean ok,String m){{if(!ok)throw new AssertionError(m);}}
 public static void main(String[] args)throws Exception {{
  Entry module=new Entry();HostSettings.install(module,NativeSettingsContractTest.class.getClassLoader(),null,null);
  if(!module.installed.contains("settings"))throw new AssertionError("install failed: hooks="+Entry.hooks.size()+" notes="+module.notes+" warnings="+module.warnings);
  check(module.warnings.isEmpty(),"no warnings during install: "+module.warnings);
  android.content.Context ctx=new android.content.Context();SettingEvent event=n->{{}};
  // --- drawer: our provider is injected through createSettingProvider, not by editing settings
  d drawer=new d(ctx,event,new android.os.Bundle());List<Setting> rows=drawer.getSettings();
  check(rows.size()==3,"drawer rows = host anchor + entry + host tail: "+rows.size());
  check("设置".equals(rows.get(0).title),"host 设置 row first");
  check("U 音设置".equals(rows.get(1).title),"U 音 entry directly after 设置");
  check(rows.get(1).type==2,"entry is a clickable button row");
  check(rows.get(1).click!=null,"entry satisfies the Builder click contract");
  check("定时关闭".equals(rows.get(2).title),"following host row preserved");
  // The whole point of provider injection: a refresh must not drop the entry.
  for(int i=0;i<4;i++){{
    drawer.rebuildSetting();
    List<Setting> after=drawer.getSettings();
    check(after.size()==3,"rebuild keeps exactly one entry: "+after.size());
    check("U 音设置".equals(after.get(1).title),"entry survives rebuild #"+i);
  }}
  rows.get(1).click.onClick(new android.view.View());
  // --- settings page: switches plus diagnostics, also provider-backed
  android.os.Bundle mark=new android.os.Bundle();mark.putBoolean("umusic-settings",true);
  f page=new f(ctx,event,mark);List<Setting> pageRows=page.getSettings();
  var headers=pageRows.stream().filter(s->s.type==3&&!s.title.contains(" · ")).map(s->s.title).toList();
  check(headers.equals(List.of("通用","播放与设备","广告与推广","界面与入口","会员与签到")),"native group headers: "+headers);
  check(pageRows.stream().filter(s->s.type==8).count()==5,"native card headers");
  check(pageRows.stream().filter(s->s.type==9).count()==5,"native card footers");
  check(pageRows.stream().filter(s->s.type==6).count()==5,"native space between groups");
  var switches=pageRows.stream().filter(s->s.type==0).toList();
  check(switches.size()==33,"all options remain visible: "+switches.size());
  check(switches.stream().noneMatch(s->"显示启动提示".equals(s.title)),"startup toast row removed");
  check(switches.stream().anyMatch(s->"清空搜索框提示文字".equals(s.title)&&!s.on),"blank search hint defaults off");
  check(pageRows.stream().map(s->s.tag).distinct().count()==pageRows.size(),"distinct host row tags");
  for(Setting s:switches)check(s.listener!=null&&s.tag instanceof Integer,"switch contract: "+s.title);
  Setting cast=switches.get(1);
  check("同步设备投放播放状态".equals(cast.title)&&"宿主适配就绪".equals(cast.subtitle),"cast switch and inline status");
  check(pageRows.stream().anyMatch(s->"普通日签 · 今日已签到".equals(s.title)),"sign task details remain visible");
  f plain=new f(ctx,event,new android.os.Bundle());
  check(plain.getSettings().size()==1,"unmarked host page stays untouched: "+plain.getSettings().size());
  Setting master=switches.get(0);
  master.listener.onSwitchStatusChange(false);
  cast.listener.onSwitchStatusChange(false);
  check(!master.listener.isSwitchOn(),"master toggled off");
  check(Boolean.FALSE.equals(module.prefs.data.get("enabled")),"preference stored under the real key");
  check(Boolean.FALSE.equals(module.prefs.data.get("cast_sync"))&&module.castPreferenceUpdates==2,"playback process notified for both switches");
  page.rebuildSetting();
  check(!page.getSettings().stream().filter(s->s.type==0).findFirst().get().listener.isSwitchOn(),"preference survives a rebuild");
  check(page.getSettings().size()==pageRows.size()&&page.getSettings().size()==54,"rebuild does not duplicate rows");
  // --- per-hook isolation: one failing hook must not discard the integration
  Entry.failId="umusic-settings-title";Entry.hooks.clear();
  module.warnings.clear();module.installed.clear();
  HostSettings.install(module,NativeSettingsContractTest.class.getClassLoader(),null,null);
  check(!Entry.hooks.isEmpty(),"a single failing hook keeps the rest");
  check(module.installed.contains("settings"),"integration still installs");
  System.out.println("PASS: provider injection, entry survives rebuilds, switch persistence, no duplicate rows, per-hook isolation");
 }}
}}''')
source_dir=ROOT/'app/src/main/java/io/github/tancan1998/umusic'
source('io.github.tancan1998.umusic.HostDbTest', '''package io.github.tancan1998.umusic;
import java.util.*;
public class HostDbTest {
 static void check(boolean ok,String m){if(!ok)throw new AssertionError(m);}
 static HostDb.Record rec(int code,String source,boolean verified,long at){
   HostDb.Record r=new HostDb.Record();
   r.versionCode=code;r.versionName="v"+code;r.source=source;r.verified=verified;r.createdAt=at;
   r.put("settings.page",new HostDb.Target("com.tencent.qqmusic.fragment.morefeatures.settings.packages.f","",""));
   return r;
 }
 public static void main(String[] args)throws Exception {
  android.content.Context ctx=new android.content.Context();
  HostDb db=new HostDb(ctx);
  db.put(rec(7755,"scan",false,100));
  HostDb.Record got=db.find(7755);
  check(got!=null&&got.source.equals("scan"),"round trip keeps the scan record");
  check("com.tencent.qqmusic.fragment.morefeatures.settings.packages.f".equals(got.owner("settings.page")),"role survives JSON");
  HostDb.Target generated=HostDb.Target.decode("com/tencent/Queue#insert(com/tencent/Event)");
  check("com.tencent.Queue".equals(generated.owner)&&"com.tencent.Event".equals(generated.params[0]),
        "generated slash-separated class names work as runtime types");
  db.put(rec(7755,"bundled",true,50));
  check(db.find(7755).verified,"verified record wins even when older");
  db.put(rec(7755,"scan",false,999));
  check(db.find(7755).verified,"unverified scan cannot downgrade a verified record");
  HostDb.Record remote=rec(7755,"remote",false,1000);
  remote.extractionRevision=1;
  remote.hooks.put("more.red_dot_view","fixture.SettingView#dot");
  db.put(remote);
  check(db.find(7755).verified && db.find(7755).extractionRevision==1
        && db.find(7755).hooks.containsKey("more.red_dot_view")
        && db.findByName(remote.versionName).hooks.containsKey("more.red_dot_view"),"remote backfill keeps verified roles and refreshes both keys");
  for(int i=1;i<=12;i++)db.put(rec(7755+i,"bundled",true,i));
  for(int i=1;i<=8;i++)db.put(rec(7755-i,"bundled",true,i));
  db.prune(7755);
  Set<Integer> left=new HashSet<>(db.index());
  check(left.contains(7755),"current build kept");
  int older=0,newer=0;
  for(Integer v:left){if(v<7755)older++;else if(v>7755)newer++;}
  check(older==5,"five older builds kept: "+older);
  check(newer==10,"ten newer builds kept: "+newer);
  System.out.println("PASS: record round trip, verified-wins merge, no downgrade, prune 5 older + 10 newer");
 }
}
''')
source('io.github.tancan1998.umusic.OverloadTest', '''package io.github.tancan1998.umusic;
import java.lang.reflect.Method;
public class OverloadTest {
 static void check(boolean ok,String m){if(!ok)throw new AssertionError(m);}
 // Mirrors UiFeatures.findUnique: adopt a same-named method only when it is unambiguous.
 static Method find(Class<?> owner,String name,Class<?> ret){
  Method match=null;
  for(Method c:owner.getDeclaredMethods()){
   if(!c.getName().equals(name))continue;
   if(c.getReturnType()!=ret)continue;
   if(match!=null)return null;
   match=c;
  }
  return match;
 }
 public static void main(String[] a)throws Exception{
  check(find(One.class,"run",void.class)!=null,"single same-named method is adopted");
  check(find(Two.class,"run",void.class)==null,"two overloads are ambiguous");
  check(find(None.class,"run",void.class)==null,"missing method stays unresolved");
  check(find(WrongReturn.class,"run",void.class)==null,"return type must match");
  check(stable(String.class)&&stable(int.class)&&stable(java.util.List.class),"platform types are stable");
  check(stable(Obf.class),"a three-letter class name is treated as a word");
  check(shape(ShapeOk.class,void.class,new Class<?>[]{int.class,String.class}).flag==1,"shape match when types are stable");
  check(shape(ShapeObf.class,void.class,new Class<?>[]{Obf.class}).flag==1,"three-letter parameter still matches");
  System.out.println("PASS: unique overload adopted, ambiguous rejected, missing rejected, wrong return rejected");
 }
 public static class One{public void run(int x){}}
 public static class Two{public void run(int x){}public void run(String s){}}
 public static class None{public void other(int x){}}
 public static class WrongReturn{public int run(int x){return 0;}}
 public static class Obf{}
 public static class ShapeOk{public void renamed(int a,String b){int[] hit={1};}}
 public static class ShapeObf{public void renamed(Obf a){int[] hit={1};}}
 static boolean stable(Class<?> t){
  if(t.isPrimitive()||t.isArray())return true;
  String n=t.getName();
  if(n.startsWith("android.")||n.startsWith("java.")||n.startsWith("kotlin."))return true;
  int d=n.lastIndexOf('.');String s2=d<0?n:n.substring(d+1);
  int i=s2.indexOf('$');if(i>0)s2=s2.substring(0,i);
  return s2.length()>2&&(Character.isUpperCase(s2.charAt(0))||s2.matches(".*[A-Z].*"));
 }
 static class R{int flag;}
 static R shape(Class<?> owner,Class<?> ret,Class<?>[] args){
  R r=new R();
  if(!(ret.isPrimitive()||stable(ret)))return r;
  for(java.lang.reflect.Method m:owner.getDeclaredMethods()){
   if(m.getReturnType()!=ret)continue;
   Class<?>[] p=m.getParameterTypes();
   if(p.length!=args.length)continue;
   boolean ok=true;
   for(int i=0;i<p.length;i++){if(!p[i].equals(args[i])||!stable(p[i])){ok=false;break;}}
   if(ok){r.flag++;if(r.flag>1)return r;}
  }
  return r;
 }
}
''')
with tempfile.TemporaryDirectory(prefix='umusic-native-contract-') as directory:
    work=pathlib.Path(directory)
    for name,text in files.items():
        path=work/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text)
    real=work/'io/github/tancan1998/umusic/HostSettings.java'
    real.write_text((ROOT/'app/src/main/java/io/github/tancan1998/umusic/HostSettings.java').read_text())
    (work/'io/github/tancan1998/umusic/StatusText.java').write_text((source_dir/'StatusText.java').read_text())
    # BuildConfig is generated by the build script; mirror that here.
    (work/'io/github/tancan1998/umusic/BuildConfig.java').write_text(
        'package io.github.tancan1998.umusic;\nfinal class BuildConfig {\n'
        '    static final boolean DEBUG = true;\n}\n')
    output=work/'classes';output.mkdir()
    java=[str(work/name) for name in files]+[str(real),str(source_dir/'StatusText.java'),str(source_dir/'HostDb.java'),str(source_dir/'HostValidator.java')]
    r=subprocess.run(['javac','-encoding','UTF-8','-cp',str(ANDROID_JAR),'-d',str(output)]+java,check=True,capture_output=True,text=True)
    r.check_returncode()
    subprocess.run(['java','-cp',str(output)+':'+str(ANDROID_JAR),'io.github.tancan1998.umusic.NativeSettingsContractTest'],check=True)
    subprocess.run(['java','-cp',str(output)+':'+str(ANDROID_JAR),'io.github.tancan1998.umusic.HostDbTest'],check=True)
    subprocess.run(['java','-cp',str(output)+':'+str(ANDROID_JAR),'io.github.tancan1998.umusic.OverloadTest'],check=True)
