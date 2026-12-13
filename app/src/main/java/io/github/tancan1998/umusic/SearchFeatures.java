package io.github.tancan1998.umusic;

import android.os.Bundle;
import android.text.SpannableString;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;

/** Search-only ads and AI entrance hooks, leaving history, queries and organic results intact. */
final class SearchFeatures {
    private static final String ONLINE="com.tencent.qqmusic.fragment.search.OnlineSearchFragment";
    private static final String HOT="com.tencent.qqmusic.fragment.search.q";
    private static final String BASE="com.tencent.qqmusic.fragment.SearchBaseListFragmentNew";
    private static final String BANNER="com.tencent.qqmusic.business.ad.search.banner.k";
    private static final String EASTER="com.tencent.qqmusic.business.ad.search.b";

    private static final String YUANBAO = "yuanbao";
    private static final String BLANK_HINT = "search_blank_hint";
    private static final String RECOMMEND_HINT = "home_search_hint";
    private static final java.util.Set<String> installedAi = new java.util.HashSet<>();

    static void installAi(Entry module, HostDb.Record record){
        installAiRole(module, record, "search.yuanbao", "C0", new String[]{"U4", "P4"});
        installAiRole(module, record, "search.ai_logo", "E0", new String[]{"E5"}, "boolean");
    }

    private static synchronized void installAiRole(Entry module, HostDb.Record record, String role,
            String field, String[] fallbacks, String... args){
        java.util.Set<String> names = new java.util.LinkedHashSet<>();
        if(record != null){
            HostDb.Target target = HostDb.Target.decode(record.hooks.get(role));
            if(target != null && ONLINE.equals(target.owner))names.add(target.method);
        }
        if(names.isEmpty() || !UiFeatures.hasMethod(ONLINE,names.iterator().next(),void.class,args)){
            names.addAll(java.util.Arrays.asList(fallbacks));
        }
        HostDb.Target view = record==null ? null : HostDb.Target.decode(record.hooks.get(role+"_view"));
        String viewField = view!=null && ONLINE.equals(view.owner) ? view.method : field;
        for(String name:names){
            String hook = role + '/' + name;
            Method method = UiFeatures.exactMethod(ONLINE,name,void.class,args);
            if(installedAi.contains(hook) || method == null)continue;
            // The same obfuscated name can initialize the search box on another build.
            // Let the original method finish and hide only the confirmed assistant view.
            if(UiFeatures.registerExact(YUANBAO,method,chain->{
                Object result = chain.proceed();
                try{UiFeatures.hide(UiFeatures.field(chain.getThisObject(),viewField),YUANBAO);}
                catch(NoSuchFieldException ignored){}
                return result;
            }))installedAi.add(hook);
        }
    }

    static void install(Entry m,ClassLoader cl){
        installAi(m,m.hostRecord);
        String direct = "com.tencent.qqmusic.fragment.search.view.SearchDirectSongNewView";
        String item = "com.tencent.qqmusic.business.online.response.gson.SearchResultBodyDirectItemGson";
        Method aiResponse = UiFeatures.exactMethod(direct,"setupAiResponseArea",void.class,item);
        if(aiResponse != null)UiFeatures.registerExact(YUANBAO,aiResponse,chain->{
            Object result = chain.proceed();
            Object holder = UiFeatures.field(chain.getThisObject(),"e");
            if(holder!=null)UiFeatures.hide(UiFeatures.invoke(holder,"a"),YUANBAO);
            return result;
        });
        installSearchOptions(m);
        m.expected(BLANK_HINT);
        installHintText(m,m.hostRecord,cl);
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

    private static void installSearchOptions(Entry module){
        UiFeatures.register("search_shortcuts", "com.tencent.qqmusic.fragment.search.view.SearchFunctionView",
                "setData", void.class, chain->{
                    Object result = chain.proceed();
                    UiFeatures.hide(chain.getThisObject(), "search_shortcuts");
                    return result;
                }, "java.util.List");
        UiFeatures.register("search_hot_words", "com.tencent.qqmusic.fragment.search.view.SearchHotWordView",
                "setData", void.class, chain->{
                    Object result = chain.proceed();
                    UiFeatures.hide(chain.getThisObject(), "search_hot_words");
                    return result;
                }, "java.util.List", "int", "boolean");
        UiFeatures.register(BLANK_HINT, ONLINE, "initData", void.class, chain->{
            if(!(chain.getArg(0) instanceof Bundle source))return chain.proceed();
            boolean blank = module.enabled(BLANK_HINT);
            if(!blank && !module.enabled(RECOMMEND_HINT))return chain.proceed();
            Bundle cleaned = new Bundle(source);
            cleaned.remove("BUNDLE_CURRENT_INPUT_HINTS");
            cleaned.remove("BUNDLE_AI_AGENT_SEARCH_HINT");
            if(blank){module.entered(BLANK_HINT);module.hit(BLANK_HINT);}
            return chain.proceed(new Object[]{cleaned});
        }, "android.os.Bundle");

    }

    static void installResolved(Entry module,HostDb.Record record,ClassLoader loader){
        installAi(module,record);
        installHintText(module,record,loader);
    }

    private static boolean hintInstalled;

    private static synchronized void installHintText(Entry module,HostDb.Record record,ClassLoader loader){
        if(hintInstalled)return;
        String hintItem = "com.tencent.qqmusic.business.online.response.gson.SearchResultHintItemGson";
        HostDb.Target target=record==null?null:HostDb.Target.decode(record.hooks.get("search.hint_text"));
        try{
            Class<?> page = Class.forName(ONLINE,false,loader);
            Class<?> parameter = Class.forName(hintItem,false,loader);
            Method hint = null;
            for(Method method:page.getDeclaredMethods()){
                if(Modifier.isStatic(method.getModifiers()) || method.getReturnType()!=SpannableString.class
                        || method.getParameterCount()!=1 || method.getParameterTypes()[0]!=parameter)continue;
                if(target!=null && ONLINE.equals(target.owner) && !method.getName().equals(target.method))continue;
                if(hint!=null)throw new NoSuchMethodException("ambiguous search hint");
                hint = method;
            }
            if(hint==null)throw new NoSuchMethodException("search hint");
            hintInstalled=UiFeatures.bind(BLANK_HINT, hint, chain->{
                module.entered(BLANK_HINT);
                if(!module.enabled(BLANK_HINT))return chain.proceed();
                module.hit(BLANK_HINT);
                return new SpannableString("");
            });
        }catch(ReflectiveOperationException | LinkageError error){
            if(record==null && target==null)return;
            module.warning(BLANK_HINT, ONLINE + " search hint", error);
        }
    }
}
