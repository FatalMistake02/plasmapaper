import ast
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
from PyQt6.QtCore import QStandardPaths

PLUGIN = 'com.github.captsilver.wallpaperEngineKde'
FIELDS = ('SteamLibraryPath','WallpaperWorkShopId','WallpaperSource','DisplayMode','BackgroundColor',
          'MuteAudio','Volume','Speed','Fps','PauseMode','UserPaused','MouseInput','PerOptChanged','PlasmaPaperZoom','PlasmaPaperOffsetX','PlasmaPaperOffsetY','PlasmaPaperFlipX','PlasmaPaperFlipY','PlasmaPaperPreview')


def libraries(home=None):
    home=Path(home or Path.home())
    roots=[home/'.steam/debian-installation',home/'.steam/steam',home/'.local/share/Steam',
           home/'.var/app/com.valvesoftware.Steam/.local/share/Steam',home/'snap/steam/common/.local/share/Steam']
    for root in list(roots):
        manifest=root/'steamapps/libraryfolders.vdf'
        if manifest.is_file():
            for value in re.findall(r'"path"\s+"((?:\\.|[^"\\])*)"',manifest.read_text(errors='replace')):
                roots.append(Path(value.replace('\\\\','\\').replace('\\"','"')))
    return list(dict.fromkeys(root.resolve() for root in roots if (root/'steamapps').is_dir()))


def project(folder,library=''):
    folder=Path(folder).expanduser().resolve()
    data=json.loads((folder/'project.json').read_text())
    kind=str(data.get('type','')).lower()
    if kind not in ('scene','web','video'):
        raise ValueError('This wallpaper type is not supported.')
    source=(folder/str(data.get('file',''))).resolve()
    archive=(folder/'scene.pkg').resolve()
    packed=kind=='scene' and source.suffix.lower()=='.json' and archive.is_relative_to(folder) and archive.is_file()
    if not source.is_relative_to(folder) or not (source.is_file() or packed):
        raise ValueError('The wallpaper files are missing or outside its folder.')
    preview=(folder/str(data.get('preview','preview.jpg'))).resolve()
    if not preview.is_relative_to(folder) or not preview.is_file():preview=None
    props=data.get('general',{}).get('properties',{})
    if not isinstance(props,dict):props={}
    return {'folder':str(folder),'library':str(library),'file':str(source),'type':kind,
            'title':str(data.get('title') or folder.name),'preview':str(preview or ''),'properties':props}


def wallpapers(roots=None):
    roots=libraries() if roots is None else roots
    result=[]
    assets=next((r for r in roots if (Path(r)/'steamapps/common/wallpaper_engine/assets').is_dir()),None)
    for root in roots:
        for pattern in ('steamapps/workshop/content/431960/*/project.json','steamapps/common/wallpaper_engine/projects/myprojects/*/project.json','steamapps/common/wallpaper_engine/projects/defaultprojects/*/project.json'):
            for path in Path(root).glob(pattern):
                try:result.append(project(path.parent,assets or root))
                except (OSError,ValueError,TypeError):continue
    return sorted(result,key=lambda item:item['title'].casefold())


def spec(item):
    from .core import default_spec
    result=default_spec(item['preview'])
    result['label']=item['title']
    result['engine']={'folder':item['folder'],'library':item['library'],'properties':{},
                      'volume':100,'mute':True,'speed':1.,'fps':30,'pause':5,'mouse':True}
    return result


def installed():
    return bool(QStandardPaths.locate(QStandardPaths.StandardLocation.GenericDataLocation,
                                      'plasma/wallpapers/'+PLUGIN+'/metadata.json'))


def framing_installed():
    path=QStandardPaths.locate(QStandardPaths.StandardLocation.GenericDataLocation,
                              'plasma/wallpapers/'+PLUGIN+'/contents/ui/main.qml')
    if not path or 'property real plasmapaperScaleX:' not in Path(path).read_text():return False
    scene=Path(path).parent/'backend/Scene.qml'
    return scene.is_file() and 'readonly property bool plasmapaperFullScene:' in scene.read_text()


def playback_updated():
    from .native_playback import needs_update
    if needs_update():return False
    path=QStandardPaths.locate(QStandardPaths.StandardLocation.GenericDataLocation,
                              'plasma/wallpapers/'+PLUGIN+'/contents/ui/main.qml')
    if not path:return False
    text=Path(path).read_text()
    if 'property real plasmapaperScaleX:' not in text:return False
    if 'readonly property int plasmapaperPlaybackRevision: 5' not in text:return False
    from .native_playback import available
    if available():
        scene=Path(path).parent/'backend/Scene.qml'
        return 'id: plasmapaperCaptureDelay' in text and scene.is_file() and 'PlasmaPaperScene.SceneViewer {' in scene.read_text()
    return True


def config_root():
    return Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'wekde/wallpaper'


def config_id(spec,monitor):
    value=spec['engine']['folder']+'\0'+monitor['connector']+'\0'+monitor.get('fingerprint','')
    return 'plasmapaper-'+hashlib.sha256(value.encode()).hexdigest()[:32]


def native_entry(spec,monitor):
    from PyQt6.QtCore import QUrl
    e=spec['engine']; item=project(e['folder'],e.get('library',''))
    if item['type'] in ('scene','web') and not (Path(item['library'])/'steamapps/common/wallpaper_engine/assets').is_dir():
        raise ValueError('Install Wallpaper Engine in Steam before applying this wallpaper.')
    props=validated_properties(item,e.get('properties',{}))
    mode={'fit':0,'fill':1,'stretch':2}.get(spec['mode'],1)
    if spec['mode'] not in ('fit','fill','stretch','crop'):
        raise ValueError('Choose Fill, Fit, Stretch, or Crop for animated wallpapers.')
    if not all(math.isfinite(float(spec[k])) for k in ('zoom','x','y')) or not .1<=float(spec['zoom'])<=5:
        raise ValueError('Invalid wallpaper framing.')
    cfg={'SteamLibraryPath':QUrl.fromLocalFile(item['library']).toString(),
         'WallpaperWorkShopId':config_id(spec,monitor),
         'WallpaperSource':QUrl.fromLocalFile(item['file']).toString()+'+'+item['type'],
         'DisplayMode':mode,'BackgroundColor':spec['color'],'MuteAudio':bool(e.get('mute',True)),
         'Volume':max(0,min(100,int(e.get('volume',100)))), 'Speed':max(.1,min(4.,float(e.get('speed',1)))),
         'Fps':max(1,min(144,int(e.get('fps',30)))), 'PauseMode':int(e.get('pause',5)),
         'MouseInput':bool(e.get('mouse',True)),'UserPaused':False,
         'PlasmaPaperZoom':float(spec['zoom']),'PlasmaPaperOffsetX':float(spec['x']),'PlasmaPaperOffsetY':float(spec['y']),'PlasmaPaperFlipX':bool(spec.get('flip_x',False)),
         'PlasmaPaperFlipY':bool(spec.get('flip_y',False))}
    options={'user_props':props,'display_mode':mode,'background_color':spec['color'],
             'mute_audio':cfg['MuteAudio'],'volume':cfg['Volume'],'speed':cfg['Speed'],'fps':cfg['Fps']}
    return {'connector':monitor['connector'],'plugin':PLUGIN,'config':cfg,'options':options,
            'geometry':monitor.get('geometry')}


def validated_properties(item,values):
    result={}
    for key,value in values.items():
        definition=item['properties'].get(key)
        if not isinstance(definition,dict):continue
        kind=str(definition.get('type','')).lower()
        if kind=='bool':value=bool(value)
        elif kind=='slider':
            value=float(value)
            if not math.isfinite(value):raise ValueError('Invalid wallpaper slider value.')
            value=max(float(definition.get('min',0)),min(float(definition.get('max',1)),value))
        elif kind=='combo':
            options=definition.get('options',[])
            if not any(o.get('value')==value for o in options if isinstance(o,dict)):
                raise ValueError('Invalid wallpaper choice.')
        elif kind in ('textinput','file','directory','color'):value=str(value)
        else:continue
        result[key]=value
    return result


def from_native(config):
    from PyQt6.QtCore import QUrl
    raw=config.get('WallpaperSource','')
    source,_,kind=raw.rpartition('+')
    path=Path(QUrl(source).toLocalFile() or source)
    folder=next((p for p in list(path.parents)[:6] if (p/'project.json').is_file()),path.parent)
    item=project(folder,QUrl(config.get('SteamLibraryPath','')).toLocalFile())
    result=spec(item); e=result['engine']
    identity=config.get('WallpaperWorkShopId','')
    if re.fullmatch(r'[A-Za-z0-9_-]+',identity):
        try:e['properties']=json.loads((config_root()/(identity+'.json')).read_text()).get('user_props',{})
        except (OSError,ValueError):pass
    for key,native in (('volume','Volume'),('mute','MuteAudio'),('speed','Speed'),('fps','Fps'),('pause','PauseMode'),('mouse','MouseInput')):
        if config.get(native) is not None:e[key]=config[native]
    result['mode']={0:'fit',1:'fill',2:'stretch'}.get(config.get('DisplayMode'), 'fill')
    result['color']=config.get('BackgroundColor') or '#10141c'
    for key,native,default in (('zoom','PlasmaPaperZoom',1),('x','PlasmaPaperOffsetX',0),('y','PlasmaPaperOffsetY',0)):
        value=float(config.get(native) or default)
        result[key]=value if key=='zoom' else round(value)
    for key,native in (('flip_x','PlasmaPaperFlipX'),('flip_y','PlasmaPaperFlipY')):
        result[key]=config.get(native,False) is True
    return result


def condition_visible(expression,definitions,values):
    if not expression:return True
    text=re.sub(r'\b([A-Za-z_]\w*)\.value\b',r'\1',str(expression))
    text=text.replace('===','==').replace('!==','!=').replace('&&',' and ').replace('||',' or ')
    text=re.sub(r'!(?!=)',' not ',text).strip()
    try:
        def resolve(n):
            if isinstance(n,ast.Constant):return n.value
            if isinstance(n,ast.Name):
                if n.id in ('true','false'):return n.id=='true'
                if n.id not in definitions:raise ValueError()
                return values.get(n.id,definitions[n.id].get('value'))
            if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.Not):return not resolve(n.operand)
            if isinstance(n,ast.BoolOp):
                args=[bool(resolve(v)) for v in n.values]
                return all(args) if isinstance(n.op,ast.And) else any(args)
            if isinstance(n,ast.Compare):
                left=resolve(n.left)
                for op,right in zip(n.ops,n.comparators):
                    right=resolve(right)
                    if isinstance(op,ast.Eq):ok=left==right
                    elif isinstance(op,ast.NotEq):ok=left!=right
                    elif isinstance(op,ast.Gt):ok=left>right
                    elif isinstance(op,ast.Lt):ok=left<right
                    elif isinstance(op,ast.GtE):ok=left>=right
                    elif isinstance(op,ast.LtE):ok=left<=right
                    else:raise ValueError()
                    if not ok:return False
                    left=right
                return True
            raise ValueError()
        return bool(resolve(ast.parse(text,mode='eval').body))
    except (ValueError,SyntaxError,TypeError,KeyError):return True
