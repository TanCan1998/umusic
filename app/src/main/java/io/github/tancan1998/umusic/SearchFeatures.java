package io.github.tancan1998.umusic;

import java.lang.reflect.Method;
import java.lang.reflect.Modifier;

/** Search-only ads and AI entrance hooks, leaving history, queries and organic results intact. */
final class SearchFeatures {
    private static final String ONLINE="com.tencent.qqmusic.fragment.search.OnlineSearchFragment";
    private static final String HOT="com.tencent.qqmusic.fragment.search.q";
    private static final String BASE="com.tencent.qqmusic.fragment.SearchBaseListFragmentNew";
    private static final String BANNER="com.tencent.qqmusic.business.ad.search.banner.k";
    private static final String EASTER="com.tencent.qqmusic.business.ad.search.b";

    /**
     * The AI entrance is hidden by turning its view off, never by skipping the method that
     * creates it.
     *
     * <p>The obfuscated name neither survives releases nor keeps its meaning. On 20.9.8.8
     * {@code U4()} wires the search box — IME options, text watchers, paste listener — and
     * the entrance is built in {@code P4()}; on 21.0.5.8 the two swapped roles. Returning
     * early at the older name therefore removed the entire search input on that build, which
     * is issue #3. Both names are hooked and both only proceed then hide, so a build where
     * the mapping moved still gets a working search box and, at worst, one visible button.
     */
    private static final String[] YUANBAO_NAMES={"U4","P4"};

    static void install(Entry m,ClassLoader cl){
        java.util.Set<String> names=new java.util.LinkedHashSet<>(java.util.Arrays.asList(YUANBAO_NAMES));
        String recorded=m.recordedMethod("search.yuanbao",ONLINE);
        if(recorded!=null&&!recorded.isEmpty())names.add(recorded);
        for(String name:names){
            UiFeatures.register("yuanbao",ONLINE,name,void.class,c->{
                Object page=c.getThisObject();
                Object result=c.proceed();
                if(m.enabled("yuanbao")){m.entered("yuanbao");hideEntrance(page);m.hit("yuanbao");}
                return result;
            });
        }
        // E5 paints the assistant logo above the search box. PAG animation only starts once
        // the original body has run, so the hook lets it through and hides the view after.
        // The older build declares E5()V for unrelated feedback layout work; the boolean in
        // the signature already keeps that method from matching.
        UiFeatures.registerRecorded("search.ai_logo","yuanbao",ONLINE,"E5",void.class,c->{
            Object page=c.getThisObject();
            Object result=c.proceed();
            if(m.enabled("yuanbao")){m.entered("yuanbao");hideLogo(page);m.hit("yuanbao");}
            return result;
        },"boolean");
        // The hot-word page shows its ad from i1(boolean); that is the call to skip. Older
        // builds routed the same decision through j1, so both shapes are attempted and the
        // first that exists wins.
        UiFeatures.registerRecorded("search.hot_ad","search_ads",HOT,"i1",void.class,c->{
            if(!m.enabled("search_ads"))return c.proceed();
            m.entered("search_ads");Object layout=UiFeatures.field(c.getThisObject(),"m");
            if(layout!=null)UiFeatures.hide(UiFeatures.field(layout,"d"),"search_ads");m.hit("search_ads");return null;
        },"boolean");
        // Skip the ad header's insertion and its associated empty placeholder as a unit.
        UiFeatures.register("search_ads",BASE,"e3",void.class,c->{
            if(!m.enabled("search_ads"))return c.proceed();
            m.entered("search_ads");Object self=c.getThisObject();UiFeatures.hide(UiFeatures.invoke(self,"J3"),"search_ads");
            UiFeatures.invoke(self,"o3");UiFeatures.hide(UiFeatures.field(self,"p"),"search_ads");m.hit("search_ads");return null;
        },"com.tencent.qqmusic.business.online.response.gson.SearchResultMixBodyGson","com.tencent.qqmusic.business.online.response.gson.SearchResultAdvertObjectGson");
        UiFeatures.register("search_ads","com.tencent.qqmusic.fragment.search.view.SearchTopAdView","setData",void.class,c->{
            if(!m.enabled("search_ads"))return c.proceed();
            m.entered("search_ads");UiFeatures.hide(c.getThisObject(),"search_ads");m.hit("search_ads");return null;
        },"com.tencent.qqmusic.business.online.response.gson.SearchResultAdvertGson","java.lang.String");
        // Match the host's disabled-position branch: finish the banner listener without requesting an ad.
        UiFeatures.register("search_ads",BANNER,"E",void.class,c->{
            if(!m.enabled("search_ads"))return c.proceed();
            m.entered("search_ads");UiFeatures.hide(UiFeatures.field(c.getThisObject(),"h"),"search_ads");
            Object listener=UiFeatures.field(c.getThisObject(),"f");if(listener!=null)UiFeatures.invoke(listener,"a");m.hit("search_ads");return null;
        });
        UiFeatures.register("search_ads",BANNER,"h",void.class,c->{
            if(!m.enabled("search_ads"))return c.proceed();
            m.entered("search_ads");Object layout=c.getArg(0);
            if(layout!=null)for(String field:new String[]{"g","h","i"})UiFeatures.hide(UiFeatures.field(layout,field),"search_ads");
            UiFeatures.hide(UiFeatures.field(c.getThisObject(),"h"),"search_ads");m.hit("search_ads");return null;
        },"com.tencent.qqmusic.fragment.search.u4$e");
        UiFeatures.register("search_ads",EASTER,"h",void.class,c->{
            m.entered("search_ads");if(!m.enabled("search_ads"))return c.proceed();m.hit("search_ads");return null;
        },"java.lang.String");
        UiFeatures.register("search_ads",EASTER,"j",void.class,c->{
            if(!m.enabled("search_ads"))return c.proceed();
            m.entered("search_ads");UiFeatures.hide(c.getArg(0),"search_ads");m.hit("search_ads");return null;
        },"android.view.ViewGroup","int");
        // All families below were read through MT including their inner classes.
        for(String owner:new String[]{ONLINE,HOT,BASE,BANNER,EASTER,"com.tencent.qqmusic.fragment.search.SearchMixFragmentNew","com.tencent.qqmusic.business.ad.search.f"})try{
            Class<?> type=Class.forName(owner,false,cl);
            for(Method method:type.getDeclaredMethods())if(!Modifier.isAbstract(method.getModifiers())&&!Modifier.isNative(method.getModifiers()))m.deoptimize(method);
            for(java.lang.reflect.Constructor<?> ctor:type.getDeclaredConstructors())m.deoptimize(ctor);
        }catch(Throwable t){m.warning("search_ads",owner+" caller deopt",t);}
    }

    /** Hides the assistant button both host builds build into {@code C0}. */
    private static void hideEntrance(Object page){
        try{Object view=UiFeatures.field(page,"C0");if(view!=null)UiFeatures.hide(view,"yuanbao");}catch(Throwable ignored){}
    }

    /** Hides the PAG logo both assistant builds paint into {@code E0}. */
    private static void hideLogo(Object page){
        try{Object view=UiFeatures.field(page,"E0");if(view!=null)UiFeatures.hide(view,"yuanbao");}catch(Throwable ignored){}
    }
}
