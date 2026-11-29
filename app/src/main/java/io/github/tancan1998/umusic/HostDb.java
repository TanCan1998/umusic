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
 * <p>Every QQ Music build is identified by its {@code versionCode}. A record stores the class
 * names and method signatures that build needs, so a later launch can skip discovery
 * entirely. Records come from three sources, in increasing order of trust:
 * {@code scan} (this module worked it out at runtime), {@code remote} (the published
 * database) and {@code bundled} (shipped inside the APK).
 *
 * <p>Newer never deletes older: upgrading the module merges the bundled snapshot in and
 * leaves anything already learned on the device in place, so a user who rolls back to an
 * older host build still has a usable record.
 */
final class HostDb {
    private static final String STORE="umusic-host-db";
    private static final String INDEX="index";
    private static final String PREFIX="v";
    private static final int KEEP_OLDER=5;
    private static final int KEEP_NEWER=10;

    private final SharedPreferences prefs;

    HostDb(Context context){
        prefs=context.getSharedPreferences(STORE,Context.MODE_PRIVATE);
    }

    static final class Record {
        int versionCode;
        String versionName="";
        String source="scan";
        boolean verified;
        long createdAt;
        final java.util.Map<String,String> roles=new java.util.LinkedHashMap<>();
        final java.util.Map<String,String> methods=new java.util.LinkedHashMap<>();

        JSONObject toJson(){
            try{
                JSONObject root=new JSONObject();
                root.put("schema",1);
                root.put("versionCode",versionCode);
                root.put("versionName",versionName);
                root.put("source",source);
                root.put("verified",verified);
                root.put("createdAt",createdAt);
                JSONObject r=new JSONObject();
                for(java.util.Map.Entry<String,String> e:roles.entrySet())r.put(e.getKey(),e.getValue());
                root.put("roles",r);
                JSONObject m=new JSONObject();
                for(java.util.Map.Entry<String,String> e:methods.entrySet())m.put(e.getKey(),e.getValue());
                root.put("methods",m);
                return root;
            }catch(Throwable t){return null;}
        }

        static Record fromJson(JSONObject root){
            if(root==null)return null;
            Record record=new Record();
            record.versionCode=root.optInt("versionCode",-1);
            if(record.versionCode<=0)return null;
            record.versionName=root.optString("versionName","");
            record.source=root.optString("source","scan");
            record.verified=root.optBoolean("verified",false);
            record.createdAt=root.optLong("createdAt",0);
            readMap(root.optJSONObject("roles"),record.roles);
            readMap(root.optJSONObject("methods"),record.methods);
            return record;
        }

        private static void readMap(JSONObject from,java.util.Map<String,String> into){
            if(from==null)return;
            for(java.util.Iterator<String> it=from.keys();it.hasNext();){
                String key=it.next();
                String value=from.optString(key,"");
                if(!value.isEmpty())into.put(key,value);
            }
        }

        String role(String name){return roles.get(name);}
        String method(String name){return methods.get(name);}
    }

    /** The stored record for a host build, or null when this build was never seen. */
    Record find(int versionCode){
        String raw=prefs.getString(PREFIX+versionCode,null);
        if(raw==null)return null;
        try{return Record.fromJson(new JSONObject(raw));}
        catch(Throwable t){return null;}
    }

    /**
     * Stores a record, keeping whichever side has the better evidence.
     *
     * <p>A verified bundled record wins over an unverified scan record; two records from the
     * same tier keep the newer timestamp, because a fresh scan of the same build can only be
     * as good as the previous answer and class names do not drift within one version.
     */
    void put(Record record){
        if(record==null||record.versionCode<=0)return;
        Record existing=find(record.versionCode);
        if(existing!=null&&!shouldReplace(existing,record))return;
        JSONObject json=record.toJson();
        if(json==null)return;
        prefs.edit().putString(PREFIX+record.versionCode,json.toString()).apply();
        addToIndex(record.versionCode);
    }

    private boolean shouldReplace(Record existing,Record incoming){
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
     * exist because the module can be ahead of the host, and ten covers a long run of
     * releases without letting the file grow without bound.
     */
    void prune(int currentVersionCode){
        List<Integer> kept=new ArrayList<>(index());
        Collections.sort(kept);
        Collections.reverse(kept);   // newest first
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
