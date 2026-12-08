import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import urllib.request

VERSION='v1.5'
REPOSITORY='CaptSilver/wallpaper-engine-kde-plugin'


def install():
    if platform.machine() not in ('x86_64','AMD64'):
        raise RuntimeError('Install Wallpaper Engine for KDE using your distribution’s package manager.')
    release=platform.freedesktop_os_release()
    distro=release.get('ID','');version=release.get('VERSION_ID','')
    if distro=='ubuntu' and version=='26.04':package='ubuntu-26.04'
    elif distro=='debian' and version=='13':package='debian-13'
    else:raise RuntimeError('Install Wallpaper Engine for KDE for your distribution, then reopen PlasmaPaper.')
    if not shutil.which('dpkg-deb'):raise RuntimeError('dpkg-deb is required to install playback support.')
    request=urllib.request.Request('https://api.github.com/repos/'+REPOSITORY+'/releases/tags/'+VERSION,headers={'User-Agent':'PlasmaPaper'})
    with urllib.request.urlopen(request,timeout=30) as response:metadata=json.load(response)
    asset=next(a for a in metadata['assets'] if a['name'].endswith('_'+package+'_amd64.deb'))
    home=Path.home();data=Path(os.environ.get('XDG_DATA_HOME',home/'.local/share'))
    config=Path(os.environ.get('XDG_CONFIG_HOME',home/'.config'))
    runtime=data/'plasmapaper-playback'
    with tempfile.TemporaryDirectory(prefix='plasmapaper-playback-') as directory:
        directory=Path(directory);archive=directory/'playback.deb'
        with urllib.request.urlopen(asset['browser_download_url'],timeout=60) as response,archive.open('wb') as output:
            shutil.copyfileobj(response,output)
        digest=asset.get('digest')
        if not digest or digest!='sha256:'+hashlib.sha256(archive.read_bytes()).hexdigest():
            raise RuntimeError('The playback download could not be verified.')
        subprocess.run(['dpkg-deb','-x',str(archive),str(directory/'root')],check=True,capture_output=True)
        root=directory/'root/usr'
        module=root/'lib/x86_64-linux-gnu/qt6/qml/com/github/captsilver/wallpaperEngineKde'
        dependencies=subprocess.run(['ldd',str(module/'libWallpaperEngineKde.so')],capture_output=True,text=True,check=True)
        missing=[line.strip() for line in dependencies.stdout.splitlines() if 'not found' in line]
        if missing:raise RuntimeError('Missing playback libraries: '+', '.join(missing))
        target=runtime/'qml/com/github/captsilver/wallpaperEngineKde'
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(module,target,dirs_exist_ok=True)
        plugin='com.github.captsilver.wallpaperEngineKde'
        shutil.copytree(root/'share/plasma/wallpapers'/plugin,data/'plasma/wallpapers'/plugin,dirs_exist_ok=True)
        shutil.copytree(root/'share/wek',runtime/'licenses',dirs_exist_ok=True)
    from .native_playback import install as native_install
    native_install()
    patch_framing(data/'plasma/wallpapers'/plugin)
    from .playback_patch import patch
    patch(data/'plasma/wallpapers'/plugin)
    from .native_playback import patch as native_patch
    native_patch(data/'plasma/wallpapers'/plugin)
    qml=str(runtime/'qml')
    previous=os.environ.get('QML_IMPORT_PATH','')
    paths=':'.join(dict.fromkeys([qml]+[p for p in previous.split(':') if p]))
    os.environ['QML_IMPORT_PATH']=paths
    unit=config/'systemd/user/plasma-plasmashell.service.d/plasmapaper-playback.conf'
    unit.parent.mkdir(parents=True,exist_ok=True)
    unit.write_text('[Service]\nEnvironment='+json.dumps('QML_IMPORT_PATH='+paths)+'\n')
    subprocess.run(['systemctl','--user','daemon-reload'],check=True,capture_output=True)
    subprocess.run(['systemctl','--user','restart','plasma-plasmashell.service'],check=True,capture_output=True)
    return 'Playback ready'


def patch_framing(root):
    root=Path(root)
    main=root/'contents/ui/main.qml';config=root/'contents/config/main.xml'
    source=main.read_text();schema=config.read_text()
    changed=False
    scene=root/'contents/ui/backend/Scene.qml'
    if scene.is_file():
        scene_source=scene.read_text()
        if 'readonly property bool plasmapaperFullScene:' not in scene_source:
            start=scene_source.find('        readonly property var  _box: Layout.letterboxSize(')
            end=scene_source.find('ASPECTCROP: SceneViewer.ASPECTCROP })',start)
            if start<0 or end<0:raise RuntimeError('This playback plugin version does not support full-scene positioning.')
            end+=len('ASPECTCROP: SceneViewer.ASPECTCROP })')
            scene_source=scene_source[:start]+'''        readonly property bool plasmapaperFullScene: true
        readonly property real sceneScale: nativeAspectRatio > 0
            ? (isCrop ? Math.max(parent.width/nativeAspectRatio,parent.height)
                      : Math.min(parent.width/nativeAspectRatio,parent.height)) : parent.height
        width: (isAspect || isCrop) && nativeAspectRatio > 0 ? sceneScale*nativeAspectRatio : parent.width
        height: (isAspect || isCrop) && nativeAspectRatio > 0 ? sceneScale : parent.height
        fillMode: SceneViewer.STRETCH'''+scene_source[end:]
            scene.write_text(scene_source);changed=True
    if 'property real plasmapaperZoom:' in source:return patch_flips(root) or changed
    anchor='        id: backendLoader\n        anchors.fill: parent'
    if source.count(anchor)!=1:raise RuntimeError('This playback plugin version does not support custom framing.')
    framing='''
        property real plasmapaperZoom: wallpaper.configuration.PlasmaPaperZoom
        property real plasmapaperX: wallpaper.configuration.PlasmaPaperOffsetX / Screen.devicePixelRatio
        property real plasmapaperY: wallpaper.configuration.PlasmaPaperOffsetY / Screen.devicePixelRatio
        transform: Matrix4x4 {
            matrix: Qt.matrix4x4(backendLoader.plasmapaperZoom, 0, 0,
                                backendLoader.plasmapaperX + (1-backendLoader.plasmapaperZoom)*backendLoader.width/2,
                                0, backendLoader.plasmapaperZoom, 0,
                                backendLoader.plasmapaperY + (1-backendLoader.plasmapaperZoom)*backendLoader.height/2,
                                0, 0, 1, 0, 0, 0, 0, 1)
        }'''
    source=source.replace(anchor,anchor+framing).replace('    id: background\n','    id: background\n    clip: true\n',1)
    fields='''    <entry name="PlasmaPaperZoom" type="Double"><default>1.0</default></entry>
    <entry name="PlasmaPaperOffsetX" type="Double"><default>0</default></entry>
    <entry name="PlasmaPaperOffsetY" type="Double"><default>0</default></entry>
'''
    if 'name="PlasmaPaperZoom"' not in schema:schema=schema.replace('  </group>',fields+'  </group>',1)
    main.write_text(source);config.write_text(schema)
    patch_flips(root)
    return True


def patch_flips(root):
    root=Path(root)
    main=root/'contents/ui/main.qml';config=root/'contents/config/main.xml'
    source=main.read_text();schema=config.read_text()
    changed=False
    if 'property real plasmapaperScaleX:' not in source:
        anchor='        transform: Matrix4x4 {'
        if source.count(anchor)!=1:raise RuntimeError('This playback plugin version does not support flipping.')
        source=source.replace(anchor,'''        property real plasmapaperScaleX: plasmapaperZoom * (wallpaper.configuration.PlasmaPaperFlipX ? -1 : 1)
        property real plasmapaperScaleY: plasmapaperZoom * (wallpaper.configuration.PlasmaPaperFlipY ? -1 : 1)
'''+anchor,1)
        source=source.replace('Qt.matrix4x4(backendLoader.plasmapaperZoom,','Qt.matrix4x4(backendLoader.plasmapaperScaleX,')
        source=source.replace('(1-backendLoader.plasmapaperZoom)*backendLoader.width','(1-backendLoader.plasmapaperScaleX)*backendLoader.width')
        source=source.replace('0, backendLoader.plasmapaperZoom, 0,','0, backendLoader.plasmapaperScaleY, 0,')
        source=source.replace('(1-backendLoader.plasmapaperZoom)*backendLoader.height','(1-backendLoader.plasmapaperScaleY)*backendLoader.height')
        changed=True
    for name in ('PlasmaPaperFlipX','PlasmaPaperFlipY'):
        if 'name="'+name+'"' not in schema:
            schema=schema.replace('  </group>','    <entry name="'+name+'" type="Bool"><default>false</default></entry>\n  </group>',1)
            changed=True
    if changed:main.write_text(source);config.write_text(schema)
    return changed


def ensure_framing():
    from PyQt6.QtCore import QStandardPaths
    from .engine import PLUGIN
    located=QStandardPaths.locate(QStandardPaths.StandardLocation.GenericDataLocation,'plasma/wallpapers/'+PLUGIN+'/metadata.json')
    if not located:raise RuntimeError('Enable Wallpaper Engine playback first.')
    source=Path(located).parent
    data=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))
    target=data/'plasma/wallpapers'/PLUGIN
    if source.resolve()!=target.resolve():shutil.copytree(source,target,dirs_exist_ok=True)
    from .native_playback import install as native_install
    changed=native_install()
    changed=patch_framing(target) or changed
    from .playback_patch import patch
    changed=patch(target) or changed
    from .native_playback import patch as native_patch
    changed=native_patch(target) or changed
    if changed:
        subprocess.run(['systemctl','--user','restart','plasma-plasmashell.service'],check=True,capture_output=True)
    return 'Playback ready'
