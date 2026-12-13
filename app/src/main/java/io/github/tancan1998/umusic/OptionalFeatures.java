package io.github.tancan1998.umusic;

import android.widget.FrameLayout;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Collections;
import java.util.HashSet;
import java.util.Set;

/** Optional UI filters tied to specific QQ Music surfaces. */
final class OptionalFeatures {
    private static final String COMMENT_ADS = "comment_ads";
    private static final String SHARE_GUIDE = "player_share_guide";
    private static final String MUSIC_PET = "player_music_pet";
    private static final String LIVE_GUIDE = "player_live_guide";
    private static final String MORE_DOT = "more_red_dot";
    private static final Set<Method> installed = new HashSet<>();

    static void install(Entry module) {
        Method view = UiFeatures.exactMethod("com.tencent.qqmusic.business.ad.comment.CommentAdView",
                "onAdLoaded", void.class, "java.util.List");
        module.expected(COMMENT_ADS);
        module.expected(COMMENT_ADS);
        bind(COMMENT_ADS, view, commentAds(module));
        module.expected(SHARE_GUIDE);
        module.expected(MUSIC_PET);
        module.expected(LIVE_GUIDE);
        module.expected(LIVE_GUIDE);
        module.expected(MORE_DOT);
    }

    static void installResolved(Entry module, HostDb.Record record, ClassLoader loader) {
        installMoreDot(module, record, loader);
        Method comments = target(record, loader, "comment.ad_manager", java.util.List.class);
        bind(COMMENT_ADS, comments, commentAds(module));

        Method share = target(record, loader, "player.share_guide", int.class);
        bind(SHARE_GUIDE, share, chain -> {
            if (!module.enabled(SHARE_GUIDE)) return chain.proceed();
            module.entered(SHARE_GUIDE);
            module.hit(SHARE_GUIDE);
            return null;
        });

        Method live = target(record, loader, "player.live_guide", int.class, String.class, int.class);
        bind(LIVE_GUIDE, live, skipLiveGuide(module));
        try {
            HostDb.Target legacy = HostDb.Target.decode(record.hooks.get("player.live_guide_legacy"));
            if (legacy != null) {
                Class<?> trigger = Class.forName(legacy.params.length == 1 ? legacy.params[0]
                        : "com.tencent.qqmusic.business.playercommon.normalplayer.controller.b$b", false, loader);
                bind(LIVE_GUIDE, target(record, loader, "player.live_guide_legacy", trigger), skipLiveGuide(module));
            }
        } catch (ClassNotFoundException | LinkageError ignored) {
            // This build does not have the older guide payload.
        }

        Method pet = target(record, loader, "player.music_pet");
        HostDb.Target petView = HostDb.Target.decode(record.hooks.get("player.music_pet_view"));
        String petField = petView == null ? ("21.0.6.8".equals(record.versionName) ? "t" : null)
                : pet != null && pet.getDeclaringClass().getName().equals(petView.owner) ? petView.method : null;
        if (pet != null && petField != null) {
            try {
                Field container = pet.getDeclaringClass().getDeclaredField(petField);
                if (container.getType() != FrameLayout.class) throw new NoSuchFieldException("music pet container");
                container.setAccessible(true);
                bind(MUSIC_PET, pet, chain -> {
                    Object result = chain.proceed();
                    UiFeatures.hide(container.get(chain.getThisObject()), MUSIC_PET);
                    return result;
                });
            } catch (ReflectiveOperationException | LinkageError ignored) {
                // The field shape must be known before changing any view.
            }
        }
    }

    private static void installMoreDot(Entry module, HostDb.Record record, ClassLoader loader) {
        String owner = "com.tencent.qqmusic.fragment.morefeatures.";
        try {
            Class<?> holder = Class.forName("androidx.recyclerview.widget.RecyclerView$ViewHolder", false, loader);
            Method bindRow = target(record, loader, "more.red_dot_bind", holder, int.class);
            if (bindRow == null) return;
            HostDb.Target rowTarget = HostDb.Target.decode(record.hooks.get("more.red_dot_row"));
            HostDb.Target dotTarget = HostDb.Target.decode(record.hooks.get("more.red_dot_view"));
            if (rowTarget == null || dotTarget == null) return;
            if (!rowTarget.owner.startsWith(bindRow.getDeclaringClass().getName() + "$")) return;
            Class<?> rowHolder = Class.forName(rowTarget.owner, false, loader);
            if (!holder.isAssignableFrom(rowHolder)) return;
            Field row = rowHolder.getDeclaredField(rowTarget.method);
            Class<?> settingView = Class.forName(owner + "settings.view.SettingView", false, loader);
            if (row.getType() != settingView || !settingView.getName().equals(dotTarget.owner)) return;
            Field dot = settingView.getDeclaredField(dotTarget.method);
            if (!android.widget.ImageView.class.isAssignableFrom(dot.getType())) throw new NoSuchFieldException("more row dot");
            row.setAccessible(true);
            dot.setAccessible(true);
            bind(MORE_DOT, bindRow, chain -> {
                Object result = chain.proceed();
                Object item = chain.getArg(0);
                if (rowHolder.isInstance(item)) {
                    Object view = row.get(item);
                    if (view != null) UiFeatures.hide(dot.get(view), MORE_DOT);
                }
                return result;
            });
        } catch (ReflectiveOperationException | LinkageError error) {
            module.warning(MORE_DOT, "more row dot", error);
        }
    }

    private static UiFeatures.Work skipLiveGuide(Entry module) {
        return chain -> {
            if (!module.enabled(LIVE_GUIDE)) return chain.proceed();
            module.entered(LIVE_GUIDE);
            module.hit(LIVE_GUIDE);
            return null;
        };
    }

    private static UiFeatures.Work commentAds(Entry module) {
        return chain -> {
            if (!module.enabled(COMMENT_ADS) || !(chain.getArg(0) instanceof java.util.List<?> ads)
                    || ads.isEmpty()) return chain.proceed();
            module.entered(COMMENT_ADS);
            module.hit(COMMENT_ADS);
            return chain.proceed(new Object[]{Collections.emptyList()});
        };
    }

    private static Method target(HostDb.Record record, ClassLoader loader, String role, Class<?>... args) {
        HostDb.Target target = HostDb.Target.decode(record.hooks.get(role));
        if (target == null || target.classOnly()) return null;
        try {
            Method method = Class.forName(target.owner, false, loader).getDeclaredMethod(target.method, args);
            return method.getReturnType() == void.class ? method : null;
        } catch (ReflectiveOperationException | LinkageError ignored) {
            return null;
        }
    }

    private static synchronized void bind(String feature, Method method, UiFeatures.Work work) {
        if (method == null || installed.contains(method)) return;
        if (UiFeatures.bind(feature, method, work)) installed.add(method);
    }
}
