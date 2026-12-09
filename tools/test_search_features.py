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
src('com.tencent.qqmusic.fragment.search.OnlineSearchFragment','''package com.tencent.qqmusic.fragment.search;import android.view.*;public class OnlineSearchFragment{public View C0=new View(),E0=new View();public int binds,shows,pauses,box,aiButtons,feedback;public boolean e5UsesBox,aiUsesLogo;public void P4(){binds++;C0.setVisibility(0);}public void U4(){box++;if(aiUsesLogo)E0.setVisibility(0);}public void E5(boolean anim){if(e5UsesBox){feedback++;box++;}else{shows++;E0.setVisibility(0);}}public void I4(){pauses++;C0.setVisibility(8);}}''')
src('com.tencent.qqmusic.fragment.search.u4','''package com.tencent.qqmusic.fragment.search;public class u4{public static class e{public android.view.View d=new android.view.View(),g=new android.view.View(),h=new android.view.View(),i=new android.view.View();}}''')
src('com.tencent.qqmusic.fragment.search.q','''package com.tencent.qqmusic.fragment.search;public class q{public u4.e m=new u4.e();public int ads;private void i1(boolean cache){ads++;m.d.setVisibility(0);}}''')
for name in ['SearchResultMixBodyGson','SearchResultAdvertObjectGson','SearchResultAdvertGson']:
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

// --- the untouched search-ad families ---
com.tencent.qqmusic.fragment.search.q hot=new com.tencent.qqmusic.fragment.search.q();run(hot,"i1",new Class[]{boolean.class},new Object[]{false});check(hot.ads==0&&hot.m.d.getVisibility()==8,"hot ad no request or exposure");com.tencent.qqmusic.fragment.SearchBaseListFragmentNew base=new com.tencent.qqmusic.fragment.SearchBaseListFragmentNew();run(base,"e3",new Class[]{SearchResultMixBodyGson.class,SearchResultAdvertObjectGson.class},new Object[]{new SearchResultMixBodyGson(),new SearchResultAdvertObjectGson()});check(base.inserts==0&&base.removes==1&&base.p.getVisibility()==8,"result ad and empty header removed, body untouched");com.tencent.qqmusic.business.ad.search.banner.k banner=new com.tencent.qqmusic.business.ad.search.banner.k();run(banner,"E",new Class[0],new Object[0]);check(banner.loads==0&&banner.f.done==1,"banner completes disabled-position callback");com.tencent.qqmusic.fragment.search.u4.e layout=new com.tencent.qqmusic.fragment.search.u4.e();run(banner,"h",new Class[]{layout.getClass()},new Object[]{layout});check(banner.shows==0&&layout.g.getVisibility()==8&&layout.h.getVisibility()==8&&layout.i.getVisibility()==8,"all banner-only layouts hidden");com.tencent.qqmusic.business.ad.search.b easter=new com.tencent.qqmusic.business.ad.search.b();run(easter,"h",new Class[]{String.class},new Object[]{"test"});ViewGroup group=new ViewGroup();run(easter,"j",new Class[]{ViewGroup.class,int.class},new Object[]{group,1});check(easter.requests==0&&easter.shows==0&&group.getVisibility()==8,"search easter ad request and display blocked");module.toggles.put("search_ads",false);UiFeatures.refresh();run(hot,"i1",new Class[]{boolean.class},new Object[]{true});run(banner,"E",new Class[0],new Object[0]);run(easter,"h",new Class[]{String.class},new Object[]{"test"});check(hot.ads==1&&hot.m.d.getVisibility()==0&&banner.loads==1&&easter.requests==1,"disabled restores original calls and visibility");module.toggles.put("search_ads",true);module.toggles.put("enabled",false);run(banner,"E",new Class[0],new Object[0]);check(banner.loads==2,"master off passes original");System.out.println("PASS: AI entrance hidden after the fact on both host shapes (U4/P4 swap, E5 feedback on 20.9.8.8), 7 search-ad hooks, switches and master fallback intact");}}''')

with tempfile.TemporaryDirectory(prefix='umusic-search-') as d:
 work=pathlib.Path(d)
 for n,text in files.items():
  p=work/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
 for n in ['UiFeatures','DailySign','SearchFeatures']:
  (work/f'io/github/tancan1998/umusic/{n}.java').write_text((ROOT/f'app/src/main/java/io/github/tancan1998/umusic/{n}.java').read_text())
 out=work/'classes';out.mkdir()
 p=subprocess.run(['javac','-encoding','UTF-8','-d',str(out)]+[str(f) for f in work.rglob('*.java')],capture_output=True,text=True)
 if p.returncode:print(p.stderr[-5000:]);raise SystemExit(p.returncode)
 subprocess.run(['java','-cp',str(out),'io.github.tancan1998.umusic.SearchTest'],check=True)
