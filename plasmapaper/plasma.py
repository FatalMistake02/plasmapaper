import hashlib
import json
import logging
import os
import signal
import shutil
import subprocess
import time
from pathlib import Path
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtCore import QLibraryInfo
from . import engine
from .core import default_spec, monitor_match, render, atomic_write


def find_qdbus():
    qt_bin=Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.BinariesPath))
    candidates=[str(qt_bin/'qdbus'),str(qt_bin/'qdbus6'),'qdbus6','qdbus-qt6','qdbus']
    return next((found for candidate in candidates if (found:=shutil.which(candidate))),None)


class PlasmaTimeoutError(RuntimeError):
    pass


def evaluate(script, timeout=15):
    binary = find_qdbus()
    if not binary:
        raise RuntimeError("Qt D-Bus tools are missing. Install them using your distribution's package manager.")
    try:
        proc = subprocess.run([binary, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", script], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise PlasmaTimeoutError(f"Plasma did not respond within {timeout} seconds.") from exc
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "Cannot reach Plasma. Run inside your KDE session.")
    try:
        return json.loads(proc.stdout)
    except ValueError as exc:
        raise RuntimeError("Plasma scripting failed: " + proc.stdout[:800]) from exc


def monitors():
    result = []
    for screen in QGuiApplication.screens():
        connector = screen.name()
        edids = []
        for path in Path("/sys/class/drm").glob("*-" + connector + "/edid"):
            try:
                data = path.read_bytes()
                if data:
                    edids.append(hashlib.sha256(data).hexdigest())
            except OSError:
                pass
        fingerprint = edids[0] if len(set(edids)) == 1 else ""
        if not fingerprint and screen.serialNumber():
            fingerprint = "serial:" + hashlib.sha256((screen.manufacturer() + screen.model() + screen.serialNumber()).encode()).hexdigest()
        geo = screen.geometry()
        result.append({"connector": connector, "fingerprint": fingerprint, "model": screen.model() or connector,
                       "manufacturer": screen.manufacturer(), "serial": screen.serialNumber(),
                       "geometry": [geo.x(), geo.y(), geo.width(), geo.height()],
                       "pixels": [round(geo.width() * screen.devicePixelRatio()), round(geo.height() * screen.devicePixelRatio())]})
    return sorted(result, key=lambda m: (m["geometry"][0], m["geometry"][1], m["connector"]))


def snapshot(live):
    connectors = [m["connector"] for m in live]
    return evaluate('''
var connectors = %s;
if (typeof screenForConnector !== "function") throw new Error("This Plasma version lacks screenForConnector");
function readFields(d,keys) {
    var result={};
    for(var k of keys) {
        var fallback=["MuteAudio","UserPaused","MouseInput","PlasmaPaperFlipX","PlasmaPaperFlipY"].indexOf(k)>=0 ? false : ["DisplayMode","Volume","Speed","Fps","PauseMode","PerOptChanged"].indexOf(k)>=0 ? 0.25 : "";
        var value=d.readConfig(k,fallback);
        if(k === "PlasmaPaperZoom") value=parseFloat(d.readConfig(k,"1"));
        if(k === "PlasmaPaperOffsetX" || k === "PlasmaPaperOffsetY") value=parseFloat(d.readConfig(k,"0"));
        result[k]=value;
    }
    return result;
}
var ds = desktopsForActivity(currentActivity());
var out = {activity:currentActivity(), entries:[]};
var fields = ["SteamLibraryPath", "WallpaperWorkShopId", "WallpaperSource", "DisplayMode", "BackgroundColor", "MuteAudio", "Volume", "Speed", "Fps", "PauseMode", "UserPaused", "MouseInput", "PerOptChanged", "PlasmaPaperZoom", "PlasmaPaperOffsetX", "PlasmaPaperOffsetY", "PlasmaPaperFlipX", "PlasmaPaperFlipY", "PlasmaPaperPreview"];
for (var c of connectors) {
    var screen = screenForConnector(c);
    if (screen < 0) continue;
    for (var d of ds) if (d.screen === screen) {
        d.currentConfigGroup = ["Wallpaper", d.wallpaperPlugin, "General"];
        out.entries.push({connector:c, id:d.id, screen:screen, plugin:d.wallpaperPlugin,
          image:d.readConfig("Image", ""), fill:d.readConfig("FillMode", 2),
          color:d.readConfig("Color", "#000000"), blur:d.readConfig("Blur", false),
          config:d.wallpaperPlugin === 'com.github.captsilver.wallpaperEngineKde' ? readFields(d,fields) : null});
    }
}
print(JSON.stringify(out));
''' % json.dumps(connectors))


def current_profile(live):
    snap = snapshot(live)
    entries = []
    from PyQt6.QtCore import QUrl
    for monitor in live:
        native = next((e for e in snap["entries"] if e["connector"] == monitor["connector"]), None)
        spec = default_spec()
        if native and native["plugin"] == "org.kde.image":
            path = Path(QUrl(native["image"]).toLocalFile() or native["image"])
            if path.is_dir():
                choices = list((path / "contents/images").glob("*"))
                from PIL import Image
                scored = []
                for p in choices:
                    try:
                        with Image.open(p) as img:
                            w, h = img.size
                        tw, th = monitor["pixels"]
                        scored.append((abs(w / h - tw / th) * 100 + abs(w - tw) / tw, str(p)))
                    except (OSError, ValueError):
                        pass
                path = Path(min(scored)[1]) if scored else path
            if path.is_file():
                spec["image"] = str(path)
                spec["label"] = path.name
            spec["mode"] = {0:"stretch", 1:"fit", 2:"fill", 6:"center"}.get(native["fill"], "fill")
            spec["color"] = native["color"]
        elif native and native["plugin"] == engine.PLUGIN:
            spec=engine.from_native(native.get("config",{}))
        entries.append({"monitor": monitor, "spec": spec})
    return entries


def write_native(activity, entries):
    payload = json.dumps({"activity": activity, "entries": entries, "fields":list(engine.FIELDS)})
    return evaluate('''
var plan = %s;
function readFields(d,keys) {
    var result={};
    for(var k of keys) {
        var fallback=["MuteAudio","UserPaused","MouseInput","PlasmaPaperFlipX","PlasmaPaperFlipY"].indexOf(k)>=0 ? false : ["DisplayMode","Volume","Speed","Fps","PauseMode","PerOptChanged"].indexOf(k)>=0 ? 0.25 : "";
        var value=d.readConfig(k,fallback);
        if(k === "PlasmaPaperZoom") value=parseFloat(d.readConfig(k,"1"));
        if(k === "PlasmaPaperOffsetX" || k === "PlasmaPaperOffsetY") value=parseFloat(d.readConfig(k,"0"));
        result[k]=value;
    }
    return result;
}
if (currentActivity() !== plan.activity) throw new Error("Activity changed; apply again");
var ds = desktopsForActivity(plan.activity), targets = [], ids = {};
for (var e of plan.entries) {
    var s = screenForConnector(e.connector);
    var found = ds.filter(d => s >= 0 && d.screen === s);
    if (found.length !== 1 || ids[found[0].id]) throw new Error("Display layout changed or is mirrored; refresh displays");
    if (e.geometry) {
        var g=screenGeometry(s), expected=e.geometry;
        if (g.x !== expected[0] || g.y !== expected[1] || g.width !== expected[2] || g.height !== expected[3]) throw new Error("Display geometry changed; refresh displays");
    }
    ids[found[0].id] = true; targets.push({d:found[0], e:e});
}
var previous = [];
for (var t of targets) {
    var d = t.d; d.currentConfigGroup = ["Wallpaper",d.wallpaperPlugin,"General"];
    previous.push({d:d, plugin:d.wallpaperPlugin, image:d.readConfig("Image",""), fill:d.readConfig("FillMode",2), color:d.readConfig("Color","#000000"), blur:d.readConfig("Blur",false), config:d.wallpaperPlugin === "com.github.captsilver.wallpaperEngineKde" ? readFields(d,plan.fields) : {}});
}
try {
    for (var t of targets) {
        var d=t.d, e=t.e;
        d.wallpaperPlugin=e.plugin;
        d.currentConfigGroup=["Wallpaper",e.plugin,"General"];
        if (e.config) {
            for (var key of Object.keys(e.config)) d.writeConfig(key,e.config[key]);
            d.writeConfig("PerOptChanged",Date.now() %% 2147483647);
        } else {
            d.writeConfig("Image",e.image); d.writeConfig("FillMode",e.fill);
            d.writeConfig("Color",e.color); d.writeConfig("Blur",e.blur);
        }
        d.reloadConfig();
        if (e.config) {
            for (var key of Object.keys(e.config)) if (key !== "PerOptChanged" && d.readConfig(key,typeof e.config[key] === "boolean" ? !e.config[key] : typeof e.config[key] === "number" ? -9876.25 : "__MISSING__") !== e.config[key]) throw new Error("Wallpaper setting did not verify: "+key+" ("+JSON.stringify(d.readConfig(key,typeof e.config[key] === "boolean" ? !e.config[key] : typeof e.config[key] === "number" ? -9876.25 : "__MISSING__"))+")");
        } else if (d.readConfig("Image","") !== e.image || d.readConfig("FillMode",-1) !== e.fill) throw new Error("Wallpaper settings did not verify");
    }
} catch(error) {
    for (var p of previous) {
        p.d.wallpaperPlugin=p.plugin; p.d.currentConfigGroup=["Wallpaper",p.plugin,"General"];
        p.d.writeConfig("Image",p.image);p.d.writeConfig("FillMode",p.fill);
        p.d.writeConfig("Color",p.color);p.d.writeConfig("Blur",p.blur);
        for (var key of Object.keys(p.config)) if (p.config[key] !== null) p.d.writeConfig(key,p.config[key]);
        p.d.reloadConfig();
    }
    throw error;
}
print(JSON.stringify(targets.map(t => ({connector:t.e.connector,id:t.d.id,image:t.e.image}))));
''' % payload)


def recover_playback():
    probe='print(JSON.stringify(true));'
    try:
        if evaluate(probe,timeout=2):return
    except RuntimeError:
        pass
    unit='plasma-plasmashell.service'
    def command(*args):
        return subprocess.run(['systemctl','--user',*args],check=True,capture_output=True,text=True,timeout=5)
    def pid():
        return int(command('show',unit,'--property=MainPID','--value').stdout.strip())
    old_pid=pid()
    if not old_pid:raise RuntimeError('The desktop wallpaper service is unavailable. Try again after Plasma starts.')
    logging.warning('Wallpaper service stopped responding; restarting Plasma before retrying apply.')
    command('restart','--no-block',unit)
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        current=pid()
        if current!=old_pid:break
        time.sleep(.25)
    if pid()==old_pid:
        try:os.kill(old_pid,signal.SIGKILL)
        except ProcessLookupError:pass
    deadline=time.monotonic()+15
    while time.monotonic()<deadline:
        current=pid()
        if current and current!=old_pid:
            try:
                if evaluate(probe,timeout=1):return
            except RuntimeError:
                pass
        time.sleep(.25)
    raise RuntimeError('The desktop wallpaper service could not recover. Your saved profiles are preserved.')


def apply_wallpapers(store, profile, live):
    try:
        return _apply_wallpapers(store,profile,live)
    except PlasmaTimeoutError:
        if not engine.installed():raise
        recover_playback()
        return _apply_wallpapers(store,profile,live)


def _apply_wallpapers(store, profile, live):
    matches, missing = monitor_match(profile["entries"], live)
    if not matches:
        raise RuntimeError("No unambiguous matching monitors. Refresh displays or create a profile for this setup.")
    snap = snapshot(live)
    if profile.get("activity") and profile["activity"] != snap["activity"]:
        raise RuntimeError("This profile belongs to another KDE Activity. Switch to that Activity first.")
    entries=[]
    for e,m in matches:
        if e['spec'].get('engine'):
            if not engine.installed():raise RuntimeError('Wallpaper Engine playback support is not installed.')
            if (e['spec']['zoom']!=1 or e['spec']['x'] or e['spec']['y'] or e['spec'].get('flip_x') or e['spec'].get('flip_y')) and not engine.framing_installed():
                raise RuntimeError('Enable custom framing from Change wallpaper first.')
            entry=engine.native_entry(e['spec'],m)
            if engine.playback_updated():
                import io
                from .engine_preview import preview_spec
                from .core import compose
                frame=preview_spec(e['spec'],m['pixels'],generate=False)
                key=hashlib.sha256(json.dumps(['full-frame-v1',e['spec'],m['pixels'],frame['image'],Path(frame['image']).stat().st_mtime_ns],sort_keys=True).encode()).hexdigest()
                path=store.root/'playback-previews'/(key+'.png')
                if not path.exists():
                    image=compose(frame,m['pixels'])
                    output=io.BytesIO();image.save(output,'PNG');atomic_write(path,output.getvalue())
                entry['config']['PlasmaPaperPreview']=path.resolve().as_uri()
            entries.append(entry)
        else:
            entries.append({"connector":m["connector"],"plugin":"org.kde.image","image":render(store,e['spec'],m),
                            "fill":0,"color":e['spec']['color'],"blur":False,"geometry":m.get('geometry')})
    for _, m in matches:
        known=m.get("fingerprint", "")
        if known and not known.startswith("serial:"):
            hashes=[]
            for path in Path("/sys/class/drm").glob("*-" + m["connector"] + "/edid"):
                try:
                    data=path.read_bytes()
                    if data:
                        hashes.append(hashlib.sha256(data).hexdigest())
                except OSError:
                    pass
            if hashes and known not in hashes:
                raise RuntimeError("Monitor hardware changed while rendering. Refresh displays.")
    backup = store.root / "original-desktop.json"
    if not backup.exists():
        atomic_write(backup, json.dumps({"snapshot":snap, "monitors":live}, indent=2).encode())
    options_backup={}
    try:
        for entry in entries:
            if 'options' not in entry:continue
            path=engine.config_root()/(entry['config']['WallpaperWorkShopId']+'.json')
            options_backup[path]=path.read_bytes() if path.exists() else None
            atomic_write(path,json.dumps(entry['options'],ensure_ascii=False).encode())
        applied = write_native(snap["activity"], entries)
    except Exception:
        for path,contents in options_backup.items():
            if contents is None:path.unlink(missing_ok=True)
            else:atomic_write(path,contents)
        raise
    return applied, missing


def apply_profile(store, state, profile, live):
    result = apply_wallpapers(store,profile,live)
    state["active"] = profile["id"]
    store.save(state)
    return result


def restore_original(store, state, live):
    path = store.root / "original-desktop.json"
    if not path.exists():
        raise RuntimeError("No original desktop backup yet.")
    backup = json.loads(path.read_text())
    saved = [{"monitor":m, "spec":{}} for m in backup["monitors"]]
    matches, missing = monitor_match(saved, live)
    entries = []
    for entry, monitor in matches:
        old = next((e for e in backup["snapshot"]["entries"] if e["connector"] == entry["monitor"]["connector"]), None)
        if old:
            entries.append({**old, "connector":monitor["connector"]})
    if not entries:
        raise RuntimeError("No matching original monitors.")
    result = write_native(backup["snapshot"]["activity"], entries)
    state["active"] = None
    store.save(state)
    return result, missing
