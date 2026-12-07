import hashlib
import io
import json
from pathlib import Path
from PIL.PngImagePlugin import PngInfo
from PIL import ImageOps
from . import engine_preview
from .core import atomic_write, compose


def image_path(store, profile_id):
    name=profile_id if profile_id and all(c.isascii() and (c.isalnum() or c in '-_') for c in profile_id) else hashlib.sha256(profile_id.encode()).hexdigest()
    return store.root/'previews'/(name+'.png')


def source_key(entry, frame=None):
    if frame is None:frame=engine_preview.preview_spec(entry['spec'],entry['monitor']['pixels'],generate=False)
    path=Path(frame['image'])
    value=[entry['spec'],entry['monitor']['pixels'],str(path),path.stat().st_mtime_ns,1]
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def thumbnail(entry, generate=False):
    frame=engine_preview.preview_spec(entry['spec'],entry['monitor']['pixels'],generate=generate)
    image=compose(frame,entry['monitor']['pixels'],preview=(256,144))
    result=ImageOps.fit(image,(256,144))
    result.info['plasmapaper_source']=source_key(entry,frame)
    return result


def publish(store, state, images=None):
    if getattr(store,'once',False):return None
    root=store.root/'previews'
    keep=set()
    for profile in state['profiles']:
        key=profile['id']
        path=image_path(store,key)
        if images and key in images:
            info=PngInfo();info.add_text('plasmapaper_source',images[key].info.get('plasmapaper_source',''))
            stream=io.BytesIO();images[key].save(stream,'PNG',pnginfo=info)
            contents=stream.getvalue()
            if not path.exists() or path.read_bytes()!=contents:atomic_write(path,contents)
        keep.add(path.name)
    for old in root.glob('*.png'):
        if old.name not in keep:old.unlink(missing_ok=True)
    root.mkdir(parents=True,exist_ok=True)
    return root


def rebuild(store, state, generate=True):
    images={}
    for profile in state['profiles']:
        if not profile['entries']:continue
        entry=max(profile['entries'],key=lambda e:e['monitor']['pixels'][0]/e['monitor']['pixels'][1])
        try:images[profile['id']]=thumbnail(entry,generate)
        except Exception:
            try:images[profile['id']]=thumbnail(entry,False)
            except Exception:continue
    return publish(store,state,images)
