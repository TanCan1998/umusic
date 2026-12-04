#!/usr/bin/env python3
"""Run the real cast hooks against a fake host, then scan an intentionally renamed DEX."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from fetch_host import CAST_MARKERS, CAST_RESUME_MARKERS, Dex, add_cast_roles, add_cast_resume_roles, complete_record

ROOT = Path(__file__).resolve().parent.parent
DEPS = Path(os.environ.get('DL', ROOT / '.tools'))
MODULE = 'io.github.tancan1998.umusic'
CAST = 'com.tencent.qqmusicplayerprocess.qqmusicdlna'
PLAYLIST = 'com.tencent.qqmusicplayerprocess.audio.playlist'
SONG = 'com.tencent.qqmusicplayerprocess.songinfo'
SOURCES = {}


def src(name, body):
    SOURCES[name.replace('.', '/') + '.java'] = body


src('android.os.Binder', 'package android.os; public class Binder {}')
src('android.os.Looper', 'package android.os; public class Looper { public static Looper getMainLooper(){return new Looper();} }')
src('android.os.SystemClock', 'package android.os; public class SystemClock { public static long now=10_000; public static long elapsedRealtime(){return now;} }')
src('android.os.Handler', '''package android.os;
public class Handler { static java.util.concurrent.BlockingQueue<Runnable> queue=new java.util.concurrent.LinkedBlockingQueue<>();
 public Handler(Looper ignored){} public boolean post(Runnable r){return queue.add(r);}
 public static Runnable next()throws Exception{return queue.poll(2,java.util.concurrent.TimeUnit.SECONDS);}
}''')
src('android.content.Context', '''package android.content; public class Context {
 public static final int MODE_PRIVATE=0; private final java.io.File dir=new java.io.File(System.getProperty("java.io.tmpdir"));
 public java.io.File getFilesDir(){return dir;} public android.content.SharedPreferences getSharedPreferences(String n,int m){return null;}
 public android.content.pm.PackageManager getPackageManager(){return null;}
}''')
src('android.content.Intent', '''package android.content; public class Intent {
 private final String action; private final java.util.Map<String,String> extra=new java.util.HashMap<>();
 public Intent(String a){action=a;} public String getAction(){return action;}
 public Intent putExtra(String k,String v){extra.put(k,v);return this;} public String getStringExtra(String k){return extra.get(k);}
}''')
src('android.util.AtomicFile', '''package android.util; import java.io.*; public class AtomicFile {
 public final File file; public AtomicFile(File f){file=f;} public FileOutputStream startWrite()throws IOException{return new FileOutputStream(file);}
 public void finishWrite(FileOutputStream f)throws IOException{f.close();} public void failWrite(FileOutputStream f){try{f.close();}catch(IOException ignored){}}
 public byte[] readFully()throws IOException{try(FileInputStream stream=new FileInputStream(file)){return stream.readAllBytes();}}
}''')
src('android.util.Log', '''package android.util; public class Log {
 public static int i(String a,String b){return 0;} public static int w(String a,String b){return 0;}
 public static int w(String a,String b,Throwable t){t.printStackTrace();return 0;}
}''')
src('io.github.libxposed.api.XposedInterface', '''package io.github.libxposed.api; import java.lang.reflect.Executable;
public interface XposedInterface {enum ExceptionMode{PROTECTIVE} interface Hooker{Object intercept(Chain c)throws Throwable;}
 interface Chain{Object getThisObject();Object getArg(int i);Object proceed()throws Throwable;}
 interface HookHandle{void unhook();} interface HookBuilder{HookBuilder setId(String s);HookBuilder setExceptionMode(ExceptionMode m);HookHandle intercept(Hooker h);}
 HookBuilder hook(Executable e);
}''')
src(MODULE + '.Entry', '''package io.github.tancan1998.umusic;
import io.github.libxposed.api.XposedInterface; import java.lang.reflect.*; import java.util.*;
final class Entry implements XposedInterface {
 final Map<String,Hooker> hooks=new HashMap<>(); String reject;
 public HookBuilder hook(Executable e){return new HookBuilder(){String id; public HookBuilder setId(String s){id=s;return this;}
 public HookBuilder setExceptionMode(ExceptionMode mode){return this;}
 public HookHandle intercept(Hooker h){if(id.equals(reject))throw new IllegalStateException(); hooks.put(id,h);return ()->hooks.remove(id);}};}
 Object call(String id,Object owner,Object arg,java.util.function.Supplier<Object> original)throws Throwable{
  return hooks.get(id).intercept(new Chain(){public Object getThisObject(){return owner;}
   public Object getArg(int i){return arg;} public Object proceed(){return original.get();}});
 }
}''')
src(MODULE + '.BuildConfig', f'package {MODULE}; final class BuildConfig {{static final boolean DEBUG=false;}}')
src(CAST + '.IQPlayActionCallback', f'package {CAST}; public interface IQPlayActionCallback {{}}')
src(CAST + '.QPlayDevice', f'''package {CAST}; public class QPlayDevice {{
 private final String id; public QPlayDevice(String id){{this.id=id;}} public String getUDN(){{return id;}}
}}''')
src(CAST + '.LibUpnpDevice', f'''package {CAST}; public class LibUpnpDevice {{
 private final String id; public LibUpnpDevice(String id){{this.id=id;}} public String getUDN(){{return id;}}
}}''')
src(CAST + '.LibUpnp', f'''package {CAST}; public class LibUpnp {{
 public static boolean movedPlay(LibUpnpDevice device){{System.out.print("play() >>> SEND PLAY COMMAND!");return true;}}
 public static boolean movedPause(LibUpnpDevice device){{System.out.print("pause() >>> SEND PAUSE COMMAND!");return true;}}
}}''')
src(CAST + '.IQPlayService', f'''package {CAST}; import java.util.Map; public interface IQPlayService {{
 boolean play(IQPlayActionCallback callback);
 boolean isCurRendererNotPCMMode(); QPlayDevice getCurrentDevice(); boolean isBeyondQueueSize();
 Map<String,String> getPositionInfo(IQPlayActionCallback callback); String getTransportInfo(IQPlayActionCallback callback);
 boolean seek(long ms,IQPlayActionCallback callback);
 void sendMsgSetTrackNum(long id);
}}''')
src(CAST + '.QPlayServiceHelper', f'package {CAST}; public class QPlayServiceHelper {{public static IQPlayService sService;}}')
src(SONG + '.SongInfo', f'''package {SONG}; public class SongInfo {{
 private final long id; public SongInfo(long id){{this.id=id;}} public long movedId(){{return id;}} public long movedLength(){{return 180_000;}}
}}''')
src(PLAYLIST + '.Renamed', f'''package {PLAYLIST};
import android.content.Intent; import {CAST}.*; import {SONG}.SongInfo;
public class Renamed {{
 public volatile SongInfo current=new SongInfo(1); public int state=0, events=0;
 public static class ResumeTask implements Runnable {{public void movedResume(){{
  boolean ok=QPlayServiceHelper.sService.play(null);if(!ok)System.out.print("[resumeLogicForQplay] bRet = ");
 }} public void run(){{movedResume();}}}}
 public SongInfo movedSong(){{return current;}}
 private long movedProgress(){{
  if(QPlayServiceHelper.sService.isCurRendererNotPCMMode())System.out.print("TRANSPORTSTATE_FROM_DMR");
  return 800;
 }}
 private void movedState(int value){{state=value; if(value==90)System.out.print("DLNA TEST play state change,old:");}}
 public boolean movedEvent(Intent event){{
  if(event==null){{System.out.print("intentReceiverOnReceiveWithAudioManagerForQplay---1");return false;}}
  SongInfo cur=movedSong();
  if(cur.movedLength()==0)QPlayServiceHelper.sService.sendMsgSetTrackNum(cur.movedId());
  String id=event.getStringExtra("QPLAY_LAST_PLAY_SONG_ID");
  if(id!=null){{events++;if(!id.equals("99"))current=new SongInfo(Long.parseLong(id));}}
  return true;
 }}
}}''')

src(MODULE + '.CastContractTest', '''package io.github.tancan1998.umusic;
import android.content.*; import android.os.*; import java.util.*;
import com.tencent.qqmusicplayerprocess.audio.playlist.Renamed;
import com.tencent.qqmusicplayerprocess.qqmusicdlna.*;
import com.tencent.qqmusicplayerprocess.songinfo.SongInfo;

public final class CastContractTest {
 static void check(boolean ok,String detail){if(!ok)throw new AssertionError(detail);}
 static class Speaker extends Binder implements IQPlayService {
  volatile boolean active=true,beyond=false; volatile int reads;
  volatile String device="speaker-a",state="PLAYING",pos="00:00:30.500",id="2";
  public boolean isCurRendererNotPCMMode(){return active;}
  public QPlayDevice getCurrentDevice(){return new QPlayDevice(device);}
  public boolean isBeyondQueueSize(){return beyond;}
  public String getTransportInfo(IQPlayActionCallback ignored){return state;}
  public Map<String,String> getPositionInfo(IQPlayActionCallback ignored){reads++;return Map.of("RelTime",pos,"TrackDuration","00:03:00","TrackMetaData","{\\"songID\\":\\""+id+"\\"}");}
  long seeked=-1;
  public boolean play(IQPlayActionCallback ignored){return true;}
  public boolean seek(long ms,IQPlayActionCallback ignored){seeked=ms;return true;}
  public void sendMsgSetTrackNum(long id){throw new AssertionError("must not send playback commands");}
 }
 static long progress(Entry entry,Renamed playlist)throws Throwable{
  return (Long)entry.call("umusic-cast-progress",playlist,null,()->800L);
 }
 static void event(Entry entry,Renamed playlist,String action)throws Throwable{
  entry.call("umusic-cast-event",playlist,new Intent(action),()->true);
 }
 static Runnable pending()throws Exception{
  Runnable r=Handler.next();check(r!=null,"expected pending remote sample");return r;
 }
 public static void main(String[] args)throws Throwable{
  HostDb.Record record=HostDb.Record.fromJson(new org.json.JSONObject(java.nio.file.Files.readString(java.nio.file.Path.of(args[0]))));
  var context=new Context();var playlist=new Renamed();var entry=new Entry();
  ClassLoader cl=entry.getClass().getClassLoader();
  check(CastSync.supports(cl,record),"renamed target subjects resolve");
  var missing=HostDb.Record.fromJson(record.toJson());missing.hooks.remove("cast.song");
  check(!CastSync.install(entry,context,cl,missing)&&entry.hooks.isEmpty(),"missing roles fail open");
  var broken=new Entry();broken.reject="umusic-cast-progress";
  check(!CastSync.install(broken,context,cl,record)&&broken.hooks.isEmpty(),"partial install rolled back");
  check(CastSync.install(entry,context,cl,record)&&entry.hooks.size()==5,"sync and resume hooks installed");
  Speaker speaker=new Speaker();QPlayServiceHelper.sService=speaker;
  CastSync.saveEnabled(context,true);
  check(progress(entry,playlist)==800,"original progress until remote snapshot");pending().run();
  check(playlist.current.movedId()==2&&playlist.state==4,"native track and play state reconciled");
  SystemClock.now+=250;check(progress(entry,playlist)==30_750,"play advances from remote position");
  speaker.state="PAUSED_PLAYBACK";speaker.pos="00:00:39";SystemClock.now+=1600;progress(entry,playlist);pending().run();
  SystemClock.now+=500;check(progress(entry,playlist)==39_000&&playlist.state==5,"paused clock stays fixed");
  speaker.pos="00:01:05";speaker.id="3";SystemClock.now+=1600;progress(entry,playlist);Runnable old=pending();
  event(entry,playlist,"ACTION_FILTER_DLNA_START");speaker.device="speaker-b";old.run();
  check(progress(entry,playlist)==800&&playlist.current.movedId()==2,"old session ignored after switch");
  speaker.id="99";SystemClock.now+=1600;progress(entry,playlist);pending().run();
  check(progress(entry,playlist)==800&&playlist.current.movedId()==2,"unknown track never gets another track's progress");
  speaker.id="2";SystemClock.now+=1600;progress(entry,playlist);pending().run();
  check(progress(entry,playlist)==65_000,"paused seek re-anchors remote position");
  speaker.active=false;event(entry,playlist,"ACTION_FILTER_DLNA_CLOSE");
  check(progress(entry,playlist)==800,"disconnect reverts immediately");
  check(CastSync.timeMs("1:03:05.12")==3_785_120&&CastSync.timeMs("NOT_IMPLEMENTED")==-1,"strict UPnP time parsing");
  check(CastSync.trackId(Map.of("TrackMetaData","<item><qq:songID>123</qq:songID></item>"))==123,"DIDL song ID");
  check(CastSync.trackId(Map.of("qq:songID","9223372036854775808"))==0,"out of range ID ignored");
  check(CastSync.extrapolate(900,1000,350,true)==1000,"cap at track duration");
  speaker.active=true; speaker.id="2"; speaker.state="STOPPED"; speaker.pos="00:01:05";
  var device=new LibUpnpDevice(speaker.device);
  entry.call("umusic-cast-pause",null,device,()->true);
  var task=new Renamed.ResumeTask();
  class Resume implements java.util.function.Supplier<Object>{public Object get(){try{
   return entry.call("umusic-cast-play",null,device,()->{speaker.pos="00:00:00";speaker.state="PLAYING";return true;});
  }catch(Throwable t){throw new RuntimeException(t);}}}
  entry.call("umusic-cast-resume",task,null,new Resume());
  check(speaker.seeked==65_000,"explicit resume restores a reset renderer");
  speaker.seeked=-1; speaker.state="STOPPED"; speaker.pos="00:01:05";
  entry.call("umusic-cast-pause",null,device,()->true);
  new Resume().get();
  check(speaker.seeked==-1,"ordinary Play cannot reuse pause bookmark");
  speaker.state="STOPPED"; speaker.pos="00:01:05";
  entry.call("umusic-cast-pause",null,device,()->true);
  speaker.id="3";
  entry.call("umusic-cast-resume",task,null,new Resume());
  check(speaker.seeked==-1,"another track never inherits pause position");
  System.out.println("PASS: cast sync, resume after renderer reset, normal Play and track isolation");
 }
}''')

with tempfile.TemporaryDirectory(prefix='umusic-cast-test-') as temporary:
    directory = Path(temporary)
    real = ROOT / 'app/src/main/java' / MODULE.replace('.', '/')
    for source in ('CastSync', 'HostDb'):
        src(f'{MODULE}.{source}', (real / f'{source}.java').read_text())
    for name, text in SOURCES.items():
        file = directory / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    classes = directory / 'classes'
    jar = str(DEPS / 'android-all.jar')
    subprocess.run(['javac', '-encoding', 'UTF-8', '-cp', jar, '-d', str(classes),
                    *[str(directory / name) for name in SOURCES]], check=True)
    dex_out = directory / 'dex'
    dex_out.mkdir()
    subprocess.run(['java', '-cp', str(DEPS / 'r8.jar'), 'com.android.tools.r8.D8',
                    '--min-api', '28', '--output', str(dex_out),
                    str(classes / PLAYLIST.replace('.', '/') / 'Renamed.class'),
                    str(classes / PLAYLIST.replace('.', '/') / 'Renamed$ResumeTask.class'),
                    str(classes / CAST.replace('.', '/') / 'LibUpnp.class')], check=True)
    dex = Dex((dex_out / 'classes.dex').read_bytes())
    hits = {}
    for marker, owner, name, targets in dex.scan(dex.wanted_strings(set(CAST_MARKERS) | set(CAST_RESUME_MARKERS))):
        hits.setdefault(marker, []).append((owner, name, targets))
    record = {'versionName': '21.test', 'source': 'generated', 'hooks': {}}
    notes = []
    add_cast_roles(record, hits, notes)
    add_cast_resume_roles(record, hits, notes)
    assert not notes, notes
    assert record['hooks']['cast.resume'].endswith('#movedResume()'), record
    assert record['hooks']['cast.progress'].endswith('#movedProgress()'), record
    assert record['hooks']['cast.song_id'].endswith('#movedId()'), record
    cloned = {marker: values.copy() for marker, values in hits.items()}
    cloned['TRANSPORTSTATE_FROM_DMR'].append(('other', 'ambiguous', ('other#ambiguous()',)))
    rejected, notes = {'hooks': {}}, []
    add_cast_roles(rejected, cloned, notes)
    assert not rejected['hooks'] and notes, rejected
    for path in (ROOT / 'hostdb').glob('21.0.5.*.json'):
        assert complete_record(json.loads(path.read_text())), path
    file = directory / 'host.json'
    file.write_text(json.dumps(record))
    subprocess.run(['java', f'-Djava.io.tmpdir={directory}', '-cp', f'{classes}:{jar}',
                    MODULE + '.CastContractTest', str(file)], check=True)
    print('PASS: renamed DEX resolves all cast roles, ambiguous targets rejected, both records complete')
