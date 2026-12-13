#!/usr/bin/env python3
"""Execute real SearchFeatures/UiFeatures against MT-reviewed contracts, without phone/network."""
import pathlib,subprocess,tempfile
ROOT=pathlib.Path(__file__).resolve().parent.parent
scope={}
source=(ROOT/'tools/test_ui_daily.py').read_text().split("with tempfile.TemporaryDirectory(",1)[0]
scope['__file__']=str(ROOT/'tools/test_ui_daily.py')
exec(compile(source,str(ROOT/'tools/test_ui_daily.py'),'exec'),scope)
files=scope['files'];src=scope['src']

# Two real host builds, modelled on the shapes read out of each APK with MT. The roles of
# U4 and P4 swapped between them: on 20.9.8.8 U4 wires the search box and P4 builds the AI
# entrance, on 21.0.5.8 it is the other way round. E5 is the logo animation on the newer
# build and unrelated feedback layout work on the older one.
src('com.tencent.qqmusic.fragment.search.OnlineSearchFragment','''package com.tencent.qqmusic.fragment.search;import android.view.*;public class OnlineSearchFragment{public View C0=new View(),E0=new View();public int binds,shows,pauses,box,aiButtons,feedback;public android.os.Bundle args;public void initData(android.os.Bundle value){args=value;}public android.text.SpannableString hint(com.tencent.qqmusic.business.online.response.gson.SearchResultHintItemGson item){return new android.text.SpannableString("host hint");}public void c5(){aiButtons++;C0.setVisibility(0);}public void M5(boolean anim){shows++;E0.setVisibility(0);}public boolean e5UsesBox,aiUsesLogo;public void P4(){binds++;C0.setVisibility(0);}public void U4(){box++;if(aiUsesLogo)E0.setVisibility(0);}public void E5(boolean anim){if(e5UsesBox){feedback++;box++;}else{shows++;E0.setVisibility(0);}}public void I4(){pauses++;C0.setVisibility(8);}}''')
src('com.tencent.qqmusic.fragment.search.view.SearchFunctionView','''package com.tencent.qqmusic.fragment.search.view;public class SearchFunctionView extends android.view.View{public int binds;public void setData(java.util.List<?> data){binds++;setVisibility(0);}}''')
src('com.tencent.qqmusic.fragment.search.view.SearchHotWordView','''package com.tencent.qqmusic.fragment.search.view;public class SearchHotWordView extends android.view.View{public int binds;public void setData(java.util.List<?> data,int kind,boolean expanded){binds++;setVisibility(0);}}''')
src('com.tencent.qqmusic.fragment.search.view.SearchDirectSongNewView','''package com.tencent.qqmusic.fragment.search.view;public class SearchDirectSongNewView extends android.view.View{private final Holder e=new Holder();public int binds;private void setupAiResponseArea(com.tencent.qqmusic.business.online.response.gson.SearchResultBodyDirectItemGson item){binds++;e.view.setVisibility(0);}public android.view.View agent(){return e.view;}private static class Holder{final android.view.View view=new android.view.View();public android.view.View a(){return view;}}}''')
src('com.tencent.qqmusic.business.ad.comment.CommentAdView','''package com.tencent.qqmusic.business.ad.comment;public class CommentAdView{public int count=-1;public void onAdLoaded(java.util.List<?> items){count=items.size();}}''')
src('com.tencent.qqmusic.business.playernew.view.PlayerShareGuide','''package com.tencent.qqmusic.business.playernew.view;public class PlayerShareGuide{public int shown;public void bind(int repeat){shown+=repeat;}}''')
src('com.tencent.qqmusic.business.playernew.view.playersong.MusicPet','''package com.tencent.qqmusic.business.playernew.view.playersong;public class MusicPet{public android.widget.FrameLayout t=new android.widget.FrameLayout();public int updates;public void bind(){updates++;t.setVisibility(0);}}''')
src('android.widget.ImageView','package android.widget;public class ImageView extends android.view.View{}')
src('androidx.recyclerview.widget.RecyclerView','package androidx.recyclerview.widget;public class RecyclerView{public static class ViewHolder{}}')
src('com.tencent.qqmusic.fragment.morefeatures.settings.view.SettingView','package com.tencent.qqmusic.fragment.morefeatures.settings.view;public class SettingView{public android.widget.ImageView m=new android.widget.ImageView();public android.view.View badge=new android.view.View();}')
src('com.tencent.qqmusic.fragment.morefeatures.TestAdapter','package com.tencent.qqmusic.fragment.morefeatures;import androidx.recyclerview.widget.RecyclerView;public class TestAdapter{public static class e extends RecyclerView.ViewHolder{public com.tencent.qqmusic.fragment.morefeatures.settings.view.SettingView M=new com.tencent.qqmusic.fragment.morefeatures.settings.view.SettingView();}public void onBindViewHolder(RecyclerView.ViewHolder holder,int position){if(holder instanceof e row)row.M.m.setVisibility(0);}}')
src('com.tencent.qqmusic.fragment.search.u4','''package com.tencent.qqmusic.fragment.search;public class u4{public static class e{public android.view.View d=new android.view.View(),g=new android.view.View(),h=new android.view.View(),i=new android.view.View();}}''')
src('com.tencent.qqmusic.fragment.search.q','''package com.tencent.qqmusic.fragment.search;public class q{public u4.e m=new u4.e();public int ads;private void i1(boolean cache){ads++;m.d.setVisibility(0);}}''')
for name in ['SearchResultMixBodyGson','SearchResultAdvertObjectGson','SearchResultAdvertGson','SearchResultHintItemGson','SearchResultBodyDirectItemGson']:
 src('com.tencent.qqmusic.business.online.response.gson.'+name,'package com.tencent.qqmusic.business.online.response.gson;public class '+name+'{}')
src('com.tencent.qqmusic.fragment.SearchBaseListFragmentNew','''package com.tencent.qqmusic.fragment;import android.view.*;import com.tencent.qqmusic.business.online.response.gson.*;public class SearchBaseListFragmentNew{public View p=new View(),ad=new View();public int inserts,removes;public void e3(SearchResultMixBodyGson b,SearchResultAdvertObjectGson a){inserts++;}public View J3(){return ad;}private void o3(){removes++;}}''')
src('com.tencent.qqmusic.fragment.search.view.SearchTopAdView','''package com.tencent.qqmusic.fragment.search.view;public class SearchTopAdView extends android.view.View{public int images;public void setData(com.tencent.qqmusic.business.online.response.gson.SearchResultAdvertGson a,String exp){images++;}}''')
src('com.tencent.qqmusic.business.ad.search.banner.k','''package com.tencent.qqmusic.business.ad.search.banner;public class k{public android.view.View h=new android.view.View();public Listener f=new Listener();public int loads,shows;public void E(){loads++;}public void h(com.tencent.qqmusic.fragment.search.u4.e layout){shows++;}public static class Listener{public int done;public void a(){done++;}}}''')
src('com.tencent.qqmusic.business.ad.search.b','''package com.tencent.qqmusic.business.ad.search;public class b{public int requests,shows;public void h(String keyword){requests++;}public void j(android.view.ViewGroup container,int pos){shows++;}}''')

# The test body. `run` drives the synthetic host without the framework, exactly as before;
# `host` picks which of the two real builds the page object imitates.
src('io.github.tancan1998.umusic.SearchTest','''package io.github.tancan1998.umusic;import android.view.*;import com.tencent.qqmusic.business.online.response.gson.*;public class SearchTest{static void check(boolean b,String m){if(!b)throw new AssertionError(m);}static Object run(Object self,String name,Class<?>[] sig,Object[] args)throws Exception{java.lang.reflect.Method m=self.getClass().getDeclaredMethod(name,sig);m.setAccessible(true);return Entry.call(self,self.getClass(),name,sig,args,a->m.invoke(self,a));}public static void main(String[] args)throws Throwable{Entry module=new Entry();UiFeatures.install(module,SearchTest.class.getClassLoader());SearchFeatures.install(module,SearchTest.class.getClassLoader());check(module.expected.get("search_ads")>=7,"search hooks attempted: "+module.expected.get("search_ads"));check(module.expected.get("yuanbao")>=3,"AI search hooks attempted: "+module.expected.get("yuanbao"));

// --- 21.0.5.8: U4 builds the entrance, P4 is also present, E5 paints the logo ---
com.tencent.qqmusic.fragment.search.OnlineSearchFragment page=new com.tencent.qqmusic.fragment.search.OnlineSearchFragment();page.aiUsesLogo=true;
run(page,"U4",new Class[0],new Object[0]);check(page.box==1,"21.0.5.8 U4 still runs");
run(page,"P4",new Class[0],new Object[0]);check(page.binds==1,"21.0.5.8 P4 ran");check(page.C0.getVisibility()==8,"21.0.5.8 AI entrance hidden");
run(page,"E5",new Class[]{boolean.class},new Object[]{false});check(page.shows==1,"21.0.5.8 logo animation still ran");check(page.E0.getVisibility()==8,"21.0.5.8 logo hidden after paint");

// --- 20.9.8.8 (issue #3): the same names mean different things ---
com.tencent.qqmusic.fragment.search.OnlineSearchFragment old=new com.tencent.qqmusic.fragment.search.OnlineSearchFragment();old.e5UsesBox=true;
run(old,"U4",new Class[0],new Object[0]);check(old.box==1,"20.9.8.8 U4 search-box init must run");check(old.E0.getVisibility()==0,"20.9.8.8 must not touch the logo view from a box method");
run(old,"P4",new Class[0],new Object[0]);check(old.binds==1,"20.9.8.8 AI entrance still built");check(old.C0.getVisibility()==8,"20.9.8.8 AI entrance hidden");
run(old,"E5",new Class[]{boolean.class},new Object[]{false});check(old.feedback==1,"20.9.8.8 E5 feedback layout must run");check(old.shows==0,"20.9.8.8 E5 must not paint a logo that does not exist");
check(old.box==2,"20.9.8.8 search box wired twice");check(old.pauses==0,"20.9.8.8 must not pause the AI entry");

// --- toggles ---
page.C0.setVisibility(0);check(page.C0.getVisibility()==8,"marked AI view stays hidden");module.toggles.put("yuanbao",false);UiFeatures.refresh();check(page.C0.getVisibility()==0,"AI switch off restores visibility");run(page,"U4",new Class[0],new Object[0]);check(page.C0.getVisibility()==0,"AI switch off leaves the entrance alone");

// The record can arrive after the initial fallback registration.
module.toggles.put("yuanbao",true);
HostDb.Record current=new HostDb.Record();String owner=page.getClass().getName();
current.hooks.put("search.yuanbao",owner+"#c5");current.hooks.put("search.ai_logo",owner+"#M5");
SearchFeatures.installAi(module,current);int hooks=Entry.hooks.size();SearchFeatures.installAi(module,current);check(Entry.hooks.size()==hooks,"late roles installed only once");
var refreshed=new com.tencent.qqmusic.fragment.search.OnlineSearchFragment();
run(refreshed,"c5",new Class[0],new Object[0]);run(refreshed,"M5",new Class[]{boolean.class},new Object[]{true});
check(refreshed.aiButtons==1&&refreshed.shows==1&&refreshed.C0.getVisibility()==8&&refreshed.E0.getVisibility()==8,"late new entrance and logo roles hide only their views");
android.os.Bundle incoming=new android.os.Bundle();incoming.put("BUNDLE_SEARCH_TEXT","晴天");incoming.put("BUNDLE_CURRENT_INPUT_HINTS","promo");incoming.put("BUNDLE_AI_AGENT_SEARCH_HINT","agent");
run(refreshed,"initData",new Class[]{android.os.Bundle.class},new Object[]{incoming});
check(refreshed.args!=incoming&&"晴天".equals(refreshed.args.get("BUNDLE_SEARCH_TEXT"))&&!refreshed.args.containsKey("BUNDLE_CURRENT_INPUT_HINTS")&&!refreshed.args.containsKey("BUNDLE_AI_AGENT_SEARCH_HINT")&&incoming.size()==3,"remove only suggestion extras from a copy");
check(run(refreshed,"hint",new Class[]{SearchResultHintItemGson.class},new Object[]{new SearchResultHintItemGson()}).toString().equals("host hint"),"blank hint default off");
module.toggles.put("search_blank_hint",true);check(run(refreshed,"hint",new Class[]{SearchResultHintItemGson.class},new Object[]{new SearchResultHintItemGson()}).toString().isEmpty(),"blank hint is display-only");
var shortcuts=new com.tencent.qqmusic.fragment.search.view.SearchFunctionView();
run(shortcuts,"setData",new Class[]{java.util.List.class},new Object[]{java.util.List.of("shortcut")});
var hotWords=new com.tencent.qqmusic.fragment.search.view.SearchHotWordView();
run(hotWords,"setData",new Class[]{java.util.List.class,int.class,boolean.class},new Object[]{java.util.List.of("hot"),1,false});
check(shortcuts.binds==1&&shortcuts.getVisibility()==8&&hotWords.binds==1&&hotWords.getVisibility()==8,"search options hide only their own views");
module.toggles.put("search_shortcuts",false);UiFeatures.refresh();check(shortcuts.getVisibility()==0&&hotWords.getVisibility()==8,"search options restore independently");
var direct=new com.tencent.qqmusic.fragment.search.view.SearchDirectSongNewView();
run(direct,"setupAiResponseArea",new Class[]{SearchResultBodyDirectItemGson.class},new Object[]{new SearchResultBodyDirectItemGson()});
check(direct.binds==1&&direct.getVisibility()==0&&direct.agent().getVisibility()==8,"agent interpretation hidden without hiding its song card");

OptionalFeatures.install(module);
var comment=new com.tencent.qqmusic.business.ad.comment.CommentAdView();
var ads=new java.util.ArrayList<>(java.util.List.of("ad"));
run(comment,"onAdLoaded",new Class[]{java.util.List.class},new Object[]{ads});
check(comment.count==0&&ads.size()==1,"comment ads complete with an empty result without mutating host data");
current.versionName="21.0.6.8";
var share=new com.tencent.qqmusic.business.playernew.view.PlayerShareGuide();
var pet=new com.tencent.qqmusic.business.playernew.view.playersong.MusicPet();
current.hooks.put("player.share_guide",share.getClass().getName()+"#bind");
current.hooks.put("player.music_pet",pet.getClass().getName()+"#bind");
var adapter=new com.tencent.qqmusic.fragment.morefeatures.TestAdapter();
var row=new com.tencent.qqmusic.fragment.morefeatures.TestAdapter.e();
current.hooks.put("more.red_dot_bind",adapter.getClass().getName()+"#onBindViewHolder");
current.hooks.put("more.red_dot_row",row.getClass().getName()+"#M");
current.hooks.put("more.red_dot_view",row.M.getClass().getName()+"#m");
OptionalFeatures.installResolved(module,current,SearchTest.class.getClassLoader());
run(adapter,"onBindViewHolder",new Class[]{androidx.recyclerview.widget.RecyclerView.ViewHolder.class,int.class},new Object[]{row,1});
check(row.M.m.getVisibility()==8&&row.M.badge.getVisibility()==0,"drawer hides only the small dot");
module.toggles.put("more_red_dot",false);UiFeatures.refresh();
check(row.M.m.getVisibility()==0,"switch off restores the drawer dot");
run(share,"bind",new Class[]{int.class},new Object[]{2});run(pet,"bind",new Class[0],new Object[0]);
check(share.shown==0&&pet.updates==1&&pet.t.getVisibility()==8,"share guide skipped and pet container hidden independently");
module.toggles.put("player_share_guide",false);module.toggles.put("player_music_pet",false);UiFeatures.refresh();
run(share,"bind",new Class[]{int.class},new Object[]{2});
check(share.shown==2&&pet.t.getVisibility()==0,"switch off restores host behavior");
// --- the untouched search-ad families ---
com.tencent.qqmusic.fragment.search.q hot=new com.tencent.qqmusic.fragment.search.q();run(hot,"i1",new Class[]{boolean.class},new Object[]{false});check(hot.ads==0&&hot.m.d.getVisibility()==8,"hot ad no request or exposure");com.tencent.qqmusic.fragment.SearchBaseListFragmentNew base=new com.tencent.qqmusic.fragment.SearchBaseListFragmentNew();run(base,"e3",new Class[]{SearchResultMixBodyGson.class,SearchResultAdvertObjectGson.class},new Object[]{new SearchResultMixBodyGson(),new SearchResultAdvertObjectGson()});check(base.inserts==0&&base.removes==1&&base.p.getVisibility()==8,"result ad and empty header removed, body untouched");com.tencent.qqmusic.business.ad.search.banner.k banner=new com.tencent.qqmusic.business.ad.search.banner.k();run(banner,"E",new Class[0],new Object[0]);check(banner.loads==0&&banner.f.done==1,"banner completes disabled-position callback");com.tencent.qqmusic.fragment.search.u4.e layout=new com.tencent.qqmusic.fragment.search.u4.e();run(banner,"h",new Class[]{layout.getClass()},new Object[]{layout});check(banner.shows==0&&layout.g.getVisibility()==8&&layout.h.getVisibility()==8&&layout.i.getVisibility()==8,"all banner-only layouts hidden");com.tencent.qqmusic.business.ad.search.b easter=new com.tencent.qqmusic.business.ad.search.b();run(easter,"h",new Class[]{String.class},new Object[]{"test"});ViewGroup group=new ViewGroup();run(easter,"j",new Class[]{ViewGroup.class,int.class},new Object[]{group,1});check(easter.requests==0&&easter.shows==0&&group.getVisibility()==8,"search easter ad request and display blocked");module.toggles.put("search_ads",false);UiFeatures.refresh();run(hot,"i1",new Class[]{boolean.class},new Object[]{true});run(banner,"E",new Class[0],new Object[0]);run(easter,"h",new Class[]{String.class},new Object[]{"test"});check(hot.ads==1&&hot.m.d.getVisibility()==0&&banner.loads==1&&easter.requests==1,"disabled restores original calls and visibility");module.toggles.put("search_ads",true);module.toggles.put("enabled",false);run(banner,"E",new Class[0],new Object[0]);check(banner.loads==2,"master off passes original");System.out.println("PASS: AI entrance hidden after the fact on both host shapes (U4/P4 swap, E5 feedback on 20.9.8.8), late mappings and isolated search, comments and player filters");}}''')

with tempfile.TemporaryDirectory(prefix='umusic-search-') as d:
 work=pathlib.Path(d)
 for n,text in files.items():
  p=work/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
 for n in ['UiFeatures','DailySign','SearchFeatures','OptionalFeatures']:
  (work/f'io/github/tancan1998/umusic/{n}.java').write_text((ROOT/f'app/src/main/java/io/github/tancan1998/umusic/{n}.java').read_text())
 out=work/'classes';out.mkdir()
 p=subprocess.run(['javac','-encoding','UTF-8','-d',str(out)]+[str(f) for f in work.rglob('*.java')],capture_output=True,text=True)
 if p.returncode:print(p.stderr[-5000:]);raise SystemExit(p.returncode)
 subprocess.run(['java','-cp',str(out),'io.github.tancan1998.umusic.SearchTest'],check=True)
