package io.github.tancan1998.umusic;

import android.content.Context;
import android.content.SharedPreferences;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import org.json.JSONObject;

/**
 * Per-host-build resolution records.
 *
 * <p>Every QQ Music build is identified by its {@code versionCode}. A record maps a role to
 * the concrete hook target that build needs — the class, the method and the argument types
 * together, because the host renames and reorders all three across releases. Resolving once
 * and storing the result means later launches never scan.
 *
 * <p>Records come from three sources, in increasing order of trust: {@code scan} (worked out
 * at runtime), {@code remote} (the published database) and {@code bundled} (shipped inside the
 * APK). Upgrading the module merges the bundled snapshot in and leaves anything already
 * learned on the device in place, so a host rollback still has a usable record.
 */
final class HostDb {
    private static final String STORE="umusic-host-db";
    private static final String INDEX="index";
    private static final String PREFIX="v";
    private static final String PREFIX_NAME="n";
    private static final int KEEP_OLDER=5;
    private static final int KEEP_NEWER=10;

    private final SharedPreferences prefs;

    private final Context context;
    volatile String putTrace="";

    /** The host's version string, or null when the package manager cannot be reached. */
    private String versionName(){
        try{
            return context.getPackageManager().getPackageInfo("com.tencent.qqmusic",0).versionName;
        }catch(Throwable t){return null;}
    }

    HostDb(Context context){
        this.context=context;
        prefs=context.getSharedPreferences(STORE,Context.MODE_PRIVATE);
    }

    /**
     * One hook target: the class that owns the method, the method name, and its argument
     * types. Stored as a single string so a record can never be half-applied — if any part no
     * longer resolves, the whole entry is discarded and the caller falls back to discovery.
     */
    static final class Target {
        String owner;
        String method;
        String[] params=new String[0];

        Target(){}

        Target(String owner,String method,String... params){
            this.owner=owner;
            this.method=method;
            this.params=params==null?new String[0]:params;
        }

        /** {@code com.example.Foo#bar(int,java.lang.String)} */
        String encode(){
            if(classOnly())return owner;
            StringBuilder sb=new StringBuilder(owner).append('#').append(method).append('(');
            for(int i=0;i<params.length;i++){
                if(i>0)sb.append(',');
                sb.append(params[i]);
            }
            return sb.append(')').toString();
        }

        /** A class-only role: no method or parameters are recorded. */
        boolean classOnly(){return method==null||method.isEmpty();}

        static Target decode(String value){
            if(value==null||value.isEmpty())return null;
            if(value.indexOf('#')<0)return new Target(value.replace('/','.'),"",new String[0]);   // class-only role
            int hash=value.indexOf('#');
            String owner=value.substring(0,hash).replace('/','.');
            String rest=value.substring(hash+1);
            // Generated records name the method without parameter types, e.g. "Class#a";
            // hand-written ones spell them out as "Class#a()I". Both must decode.
            int open=rest.indexOf('(');
            String method;
            String[] params;
            if(open<0){
                int close=rest.indexOf(')');
                method=close>=0?rest.substring(0,close):rest;
                params=new String[0];
            }else{
                int close=rest.lastIndexOf(')');
                if(close<open)return null;
                method=rest.substring(0,open);
                String inside=rest.substring(open+1,close).replace('/','.');
                params=inside.isEmpty()?new String[0]:inside.split(",");
            }
            if(owner.isEmpty()||method.isEmpty())return null;
            return new Target(owner,method,params);
        }
    }

    static final class Record {
        int versionCode;
        int extractionRevision;
        String versionName="";
        String source="scan";
        boolean verified;
        long createdAt;
        /** role to hook target; one entry per hook the module registers. */
        final java.util.Map<String,String> hooks=new java.util.LinkedHashMap<>();

        JSONObject toJson(){
            try{
                JSONObject root=new JSONObject();
                root.put("schema",2);
                root.put("extractionRevision",extractionRevision);
                root.put("versionCode",versionCode);
                root.put("versionName",versionName);
                root.put("source",source);
                root.put("verified",verified);
                root.put("createdAt",createdAt);
                JSONObject h=new JSONObject();
                for(java.util.Map.Entry<String,String> e:hooks.entrySet())h.put(e.getKey(),e.getValue());
                root.put("hooks",h);
                return root;
            }catch(Throwable t){return null;}
        }

        static Record fromJson(JSONObject root){
            if(root==null)return null;
            Record record=new Record();
            record.extractionRevision=root.optInt("extractionRevision",0);
            record.versionCode=root.optInt("versionCode",-1);
            record.versionName=root.optString("versionName","");
            // Generated records key on versionName alone, so a record is valid with either.
            if(record.versionCode<=0&&(record.versionName==null||record.versionName.isEmpty()))return null;
            if(record.versionCode<0)record.versionCode=0;
            record.source=root.optString("source","scan");
            record.verified=root.optBoolean("verified",false);
            record.createdAt=root.optLong("createdAt",0);
            readInto(root.optJSONObject("hooks"),record.hooks);
            // Schema 1 kept class names and method names in two maps joined by a naming
            // convention; older records are still readable so an upgrade does not lose them.
            readInto(root.optJSONObject("roles"),record.hooks);
            return record;
        }

        private static void readInto(JSONObject from,java.util.Map<String,String> into){
            if(from==null)return;
            for(java.util.Iterator<String> it=from.keys();it.hasNext();){
                String key=it.next();
                String value=from.optString(key,"");
                if(!value.isEmpty())into.put(key,value);
            }
        }

        /** The stored target for a role, or null when this build never recorded it. */
        Target target(String role){
            return Target.decode(hooks.get(role));
        }

        void put(String role,Target target){
            if(role!=null&&target!=null)hooks.put(role,target.encode());
        }

        /** The method recorded for a role, as {@code name(params)ret}, or empty when absent. */
    String methodOf(String role){
        Target target=target(role);
        if(target==null||target.classOnly())return "";
        StringBuilder sb=new StringBuilder(target.method).append('(');
        for(int i=0;i<target.params.length;i++){
            if(i>0)sb.append(',');
            sb.append(target.params[i]);
        }
        return sb.append(')').toString();
    }

    String owner(String role){
            Target t=target(role);
            return t==null?null:t.owner;
        }
    }

    /** The stored record for a host build, or null when this build was never seen. */
    /**
     * The record for one host build.
     *
     * <p>Lookup is by versionCode, with versionName as a fallback: the generated records key
     * on the store's version string because the host's manifest cannot always be read, so a
     * build recorded that way must still be found here.
     */
    /** Looks a record up by the store's version string. */
    Record findByName(String versionName){
        if(versionName==null||versionName.isEmpty())return null;
        String raw=prefs.getString(PREFIX_NAME+versionName,null);
        if(raw==null)return null;
        try{return Record.fromJson(new JSONObject(raw));}
        catch(Throwable t){return null;}
    }

    /** The preference key a record was stored under. */
    private static String keyOf(Record record){
        return record.versionCode>0?PREFIX+record.versionCode:PREFIX_NAME+record.versionName;
    }

    Record find(int versionCode){
        String raw=prefs.getString(PREFIX+versionCode,null);
        if(raw==null){
            String name=versionName();
            if(name!=null&&!name.isEmpty())raw=prefs.getString(PREFIX_NAME+name,null);
        }
        if(raw==null)return null;
        try{return Record.fromJson(new JSONObject(raw));}
        catch(Throwable t){return null;}
    }

    /**
     * Stores a record, keeping whichever side has the better evidence.
     *
     * <p>A verified bundled record wins over an unverified scan record; two records from the
     * same tier keep the newer timestamp, because class names do not drift within one version.
     * Learned targets are merged rather than replaced, so a partial scan never drops hooks an
     * earlier run had already resolved.
     */
    void put(Record record){
        if(record==null)return;
        // A record generated from the store carries only versionName, because this host's
        // manifest cannot always be read. Dropping those would leave the bundled snapshot
        // unusable, so either key is accepted.
        boolean byName=record.versionCode<=0&&record.versionName!=null&&!record.versionName.isEmpty();
        if(record.versionCode<=0&&!byName)return;
        Record existing=byName?findByName(record.versionName):find(record.versionCode);
        if(existing!=null&&!shouldReplace(existing,record)){
            boolean changed=false;
            for(java.util.Map.Entry<String,String> e:record.hooks.entrySet()){
                if(!existing.hooks.containsKey(e.getKey())){existing.hooks.put(e.getKey(),e.getValue());changed=true;}
            }
            if(record.extractionRevision>existing.extractionRevision){
                existing.extractionRevision=record.extractionRevision;
                changed=true;
            }
            if(!changed)return;
            JSONObject merged=existing.toJson();
            if(merged==null)return;
            android.content.SharedPreferences.Editor edit=prefs.edit().putString(keyOf(existing),merged.toString());
            if(existing.versionCode>0&&!existing.versionName.isEmpty())edit.putString(PREFIX_NAME+existing.versionName,merged.toString());
            edit.apply();
            return;
        }
        // Never lose a target that is already known: a scan can only add to what the bundle
        // or an earlier run established, so the incoming record is folded into the stored one.
        if(existing!=null){
            record.extractionRevision=Math.max(existing.extractionRevision,record.extractionRevision);
            for(java.util.Map.Entry<String,String> e:existing.hooks.entrySet()){
                if(!record.hooks.containsKey(e.getKey()))record.hooks.put(e.getKey(),e.getValue());
            }
        }
        JSONObject json=record.toJson();
        if(json==null)return;
        putTrace=putTrace+"; "+record.versionCode+"/"+record.versionName+"/"+record.source;
        android.content.SharedPreferences.Editor edit=prefs.edit();
        if(byName){
            edit.putString(PREFIX_NAME+record.versionName,json.toString());
        }else{
            edit.putString(PREFIX+record.versionCode,json.toString());
            if(record.versionName!=null&&!record.versionName.isEmpty()){
                // Index the same record by name too, so a later lookup by either key hits.
                edit.putString(PREFIX_NAME+record.versionName,json.toString());
            }
        }
        edit.apply();
        if(!byName)addToIndex(record.versionCode);
    }

    /**
     * How much a record is worth, highest first.
     *
     * <p>{@code bundled} ships inside the APK and {@code remote} is written by the project's
     * own analysis, so both carry roles a runtime scan cannot infer. {@code scan} is a real
     * discovery pass and beats {@code runtime}, which only collects whatever the feature
     * hooks happened to register on this launch — that record is a fallback, never evidence
     * that the build was properly resolved.
     */
    static boolean hasFeatureMappings(Record record){
        return record!=null && record.hooks.keySet().containsAll(java.util.Arrays.asList(
                "more.red_dot_bind","more.red_dot_row","more.red_dot_view","player.rotate_request",
                "sound.rights_async","sound.rights_sync","search.hint_text","search.yuanbao",
                "search.yuanbao_view","search.ai_logo","search.ai_logo_view","player.yuanbao_gate",
                "player.music_pet","player.music_pet_view","player.share_guide","player.live_guide",
                "player.live_guide_legacy","comment.ad_manager"));
    }

    static int rank(String source){
        if("bundled".equals(source))return 3;
        if("remote".equals(source))return 2;
        if("scan".equals(source))return 1;
        return 0;
    }

    private boolean shouldReplace(Record existing,Record incoming){
        int was=rank(existing.source),now=rank(incoming.source);
        if(now!=was)return now>was;
        if(incoming.verified&&!existing.verified)return true;
        if(!incoming.verified&&existing.verified)return false;
        return incoming.createdAt>=existing.createdAt;
    }

    private void addToIndex(int versionCode){
        List<Integer> index=index();
        if(index.contains(versionCode))return;
        index.add(versionCode);
        writeIndex(index);
    }

    List<Integer> index(){
        String raw=prefs.getString(INDEX,"");
        List<Integer> out=new ArrayList<>();
        if(raw.isEmpty())return out;
        for(String part:raw.split(",")){
            try{out.add(Integer.parseInt(part.trim()));}catch(Throwable ignored){}
        }
        return out;
    }

    private void writeIndex(List<Integer> index){
        StringBuilder sb=new StringBuilder();
        for(Integer v:index){
            if(sb.length()>0)sb.append(',');
            sb.append(v);
        }
        prefs.edit().putString(INDEX,sb.toString()).apply();
    }

    /**
     * Trims the store around the host build that is actually installed.
     *
     * <p>Older builds are kept only to survive a host rollback, so five is plenty; newer ones
     * exist because the module can be ahead of the host, and ten covers a long run of releases
     * without letting the file grow without bound.
     */
    void prune(int currentVersionCode){
        List<Integer> kept=new ArrayList<>(index());
        Collections.sort(kept);
        Collections.reverse(kept);
        List<Integer> older=new ArrayList<>(),newer=new ArrayList<>();
        for(Integer v:kept){
            if(v<currentVersionCode)older.add(v);
            else if(v>currentVersionCode)newer.add(v);
        }
        List<Integer> keep=new ArrayList<>();
        keep.add(currentVersionCode);
        keep.addAll(older.subList(0,Math.min(KEEP_OLDER,older.size())));
        keep.addAll(newer.subList(0,Math.min(KEEP_NEWER,newer.size())));
        List<Integer> drop=new ArrayList<>();
        for(Integer v:index())if(!keep.contains(v))drop.add(v);
        if(drop.isEmpty())return;
        SharedPreferences.Editor edit=prefs.edit();
        for(Integer v:drop)edit.remove(PREFIX+v);
        edit.apply();
        writeIndex(keep);
    }

    /** Writes a whole snapshot, used when the APK carries pre-analysed builds. */
    void merge(List<Record> bundled){
        if(bundled==null||bundled.isEmpty())return;
        for(Record record:bundled)put(record);
    }
}
