import os
import hashlib
import io
import platform
import tarfile
import urllib.request
from functools import lru_cache
from pathlib import Path

ARCHIVE_SHA256='83653f997d3fac51c8f530c77209c5857d415bdb0c0d7aecc6ef0fcc47f8aa37'
MODULE_SHA256='231f058bb16aec84a3b1ef45fd9c410bbcd71cbcffdc384a33c0d4591c9886e0'
PACKAGE_URL='https://github.com/FatalMistake02/plasmapaper/releases/download/v1.13.4/plasmapaper-scene-ubuntu-26.04-x86_64.tar.gz'

CAPTURE='''    onPlasmapaperFirstFrameChanged: {
        if (plasmapaperFirstFrame) plasmapaperCaptureDelay.restart();
        else plasmapaperCaptureDelay.stop();
    }
    Timer {
        id: plasmapaperCaptureDelay
        interval: 400
        onTriggered: {
            const target = wallpaper.configuration.PlasmaPaperPreview;
            const generation = backendLoader.plasmapaperGeneration;
            if (!target || !background.plasmapaperFirstFrame) return;
            if (plasmapaperLoadingFrame.opacity > 0) { plasmapaperCaptureDelay.restart(); return; }
            background.grabToImage(function(result) {
                if (background.plasmapaperFirstFrame && generation === backendLoader.plasmapaperGeneration
                    && target === wallpaper.configuration.PlasmaPaperPreview)
                    PlasmaPaperScene.FrameCache.save(result, target);
            }, Qt.size(Math.round(background.width * Screen.devicePixelRatio),
                       Math.round(background.height * Screen.devicePixelRatio)));
        }
    }
'''


def module_path():
    return Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))/'plasmapaper-playback/qml/PlasmaPaper/Scene'


def available():
    return (module_path()/'libplasmapaperscene.so').is_file()


def supported():
    from PyQt6.QtCore import qVersion
    version=tuple(int(p) for p in qVersion().split('.')[:2])
    release=platform.freedesktop_os_release()
    return (platform.machine() in ('x86_64','AMD64') and release.get('ID')=='ubuntu'
            and release.get('VERSION_ID')=='26.04' and version>=(6,10) and version<(7,0))


@lru_cache(maxsize=4)
def _digest(path,size,mtime):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def needs_update():
    if not supported():return False
    path=module_path()/'libplasmapaperscene.so'
    if not path.is_file():return True
    stat=path.stat()
    return _digest(str(path),stat.st_size,stat.st_mtime_ns)!=MODULE_SHA256


def install():
    if not needs_update():return False
    from .core import atomic_write
    with urllib.request.urlopen(PACKAGE_URL,timeout=60) as response:
        data=response.read(32*1024*1024+1)
    if len(data)>32*1024*1024 or hashlib.sha256(data).hexdigest()!=ARCHIVE_SHA256:
        raise RuntimeError('The scene playback download could not be verified.')
    with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as archive:
        files={name:archive.extractfile(name).read() for name in
               ('qmldir','LICENSE','runtime.json','libplasmapaperscene.so')}
    if hashlib.sha256(files['libplasmapaperscene.so']).hexdigest()!=MODULE_SHA256:
        raise RuntimeError('The scene playback module could not be verified.')
    for name,contents in files.items():atomic_write(module_path()/name,contents)
    return True


def _block_end(text,start):
    depth=0
    for end in range(text.index('{',start),len(text)):
        if text[end]=='{':depth+=1
        elif text[end]=='}':
            depth-=1
            if depth==0:return end+1
    raise RuntimeError('The frame capture block is incomplete.')


def patch(root):
    if not available():return False
    root=Path(root);main=root/'contents/ui/main.qml';scene=root/'contents/ui/backend/Scene.qml'
    changed=False
    for path in (main,scene):
        text=path.read_text();before=text
        if 'import PlasmaPaper.Scene 1.0 as PlasmaPaperScene' not in text:
            text='import PlasmaPaper.Scene 1.0 as PlasmaPaperScene\n'+text
        if path==scene:
            text=text.replace('    SceneViewer {','    PlasmaPaperScene.SceneViewer {')
            text=text.replace('fillMode: SceneViewer.', 'fillMode: PlasmaPaperScene.SceneViewer.')
        elif 'id: plasmapaperCaptureDelay' in text:
            start=text.index('    onPlasmapaperFirstFrameChanged:')
            timer=text.index('    Timer {\n        id: plasmapaperCaptureDelay',start)
            text=text[:start]+CAPTURE.rstrip('\n')+text[_block_end(text,timer):]
        else:
            text=text.replace('    property bool plasmapaperFirstFrame: false',
                              '    property bool plasmapaperFirstFrame: false\n'+CAPTURE,1)
        if text!=before:path.write_text(text);changed=True
    return changed
