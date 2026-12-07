import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from . import engine
from .core import atomic_write


def cache_key(spec,size):
    item=engine.project(spec['engine']['folder'],spec['engine'].get('library',''))
    source=Path(item['file'])
    if not source.exists():source=Path(item['folder'])/'scene.pkg'
    stat=source.stat();manifest=(Path(item['folder'])/'project.json').stat()
    visual={'folder':item['folder'],'source':[stat.st_mtime_ns,stat.st_size,manifest.st_mtime_ns],
            'properties':spec['engine'].get('properties',{}),'size':list(size),
            'mode':spec['mode'],'color':spec['color'],'speed':spec['engine'].get('speed',1),'renderer':3}
    runtime=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))/'plasmapaper-playback/qml/com/github/captsilver/wallpaperEngineKde/libWallpaperEngineKde.so'
    if runtime.is_file():visual['runtime']=[runtime.stat().st_size,runtime.stat().st_mtime_ns]
    from .native_playback import module_path
    native=module_path()/'libplasmapaperscene.so'
    if native.is_file():visual['native_runtime']=[native.stat().st_size,native.stat().st_mtime_ns]
    key=hashlib.sha256(json.dumps(visual,sort_keys=True).encode()).hexdigest()
    root=Path(os.environ.get('XDG_CACHE_HOME',Path.home()/'.cache'))/'plasmapaper/frames'
    return item,root/(key+'.png')


def preview_spec(spec,size,generate=True):
    if not spec.get('engine'):return spec
    item,target=cache_key(spec,size)
    if not target.is_file() and generate:
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='plasmapaper-frame-') as directory:
            directory=Path(directory);output=directory/'frame.png'
            if item['type']=='video':
                binary=shutil.which('ffmpeg')
                if not binary:raise RuntimeError('Install FFmpeg to preview video frames.')
                subprocess.run([binary,'-v','error','-ss','0.5','-i',item['file'],'-frames:v','1',
                                '-vf','scale=1280:1280:force_original_aspect_ratio=decrease','-an',str(output)],
                               capture_output=True,check=True,timeout=20)
            else:
                if not os.environ.get('DISPLAY'):raise RuntimeError('Rendered previews need an X11 or XWayland display.')
                scale=max(1,1080/min(size))
                dimensions=[round(value*scale) for value in size]
                request={'item':item,'spec':spec,'size':dimensions,'output':str(output)}
                config=directory/'request.json';config.write_text(json.dumps(request))
                env={**os.environ,'QT_QPA_PLATFORM':'xcb',
                     'PYTHONPATH':str(Path(__file__).resolve().parent.parent)+os.pathsep+os.environ.get('PYTHONPATH','')}
                subprocess.run([sys.executable,'-m','plasmapaper.preview_renderer',str(config)],
                               env=env,capture_output=True,check=True,timeout=22)
            if not output.is_file():raise RuntimeError('The wallpaper did not produce a preview frame.')
            atomic_write(target,output.read_bytes())
        files=sorted(target.parent.glob('*.png'),key=lambda p:p.stat().st_mtime,reverse=True)
        for old in files[64:]:old.unlink(missing_ok=True)
    if not target.is_file():return spec
    result=copy.deepcopy(spec);result['image']=str(target)
    if item['type']=='web':result['mode']='stretch'
    return result
