import os
from pathlib import Path
from urllib.parse import unquote,urlsplit
from .core import Store


def wallpaper_paths(config_root,live_images=None):
    known=live_images is not None
    images=list(live_images or [])
    if live_images is None:
        try:
            from .plasma import evaluate
            images=evaluate('''var images=[];for(var d of desktops()){d.currentConfigGroup=["Wallpaper",d.wallpaperPlugin,"General"];images.push(d.readConfig("Image",""));}print(JSON.stringify(images));''')
            known=True
        except Exception:
            pass  # An offline uninstall can read Plasma's persisted configuration.
    config=config_root/'plasma-org.kde.plasma.desktop-appletsrc'
    if config.is_file():
        for line in config.read_text().splitlines():
            if line.startswith('Image='):
                images.append(line[len('Image='):])
        known=True
    paths=set()
    for image in images:
        if image.startswith('file:'):
            path=Path(unquote(urlsplit(image).path))
        elif image.startswith('/'):
            path=Path(image)
        else:
            continue
        paths.add(path.absolute())
    return paths,known


def remove_data(data_root=None,config_root=None,cache_root=None,state_root=None,live_images=None):
    home=Path.home()
    data=Path(data_root) if data_root is not None else Path(os.environ.get('XDG_DATA_HOME',home/'.local/share'))/'plasmapaper'
    config=Path(config_root) if config_root is not None else Path(os.environ.get('XDG_CONFIG_HOME',home/'.config'))
    cache=Path(cache_root) if cache_root is not None else Path(os.environ.get('XDG_CACHE_HOME',home/'.cache'))/'plasmapaper'
    logs=Path(state_root) if state_root is not None else Path(os.environ.get('XDG_STATE_HOME',home/'.local/state'))/'plasmapaper'
    roots=[p.absolute() for p in (data,cache,logs)]
    if any(p.name!='plasmapaper' for p in roots):
        raise ValueError('Refusing to remove a directory outside PlasmaPaper data.')
    candidates,known=wallpaper_paths(config,live_images)
    if not known:
        candidates.update(p.absolute() for directory in ('rendered','originals') for p in (data/directory).rglob('*') if p.is_file())
    keep=set()
    for path in candidates:
        if not any(path.is_relative_to(root) for root in roots):
            continue
        if path.is_file():
            keep.add(path)
        elif path.is_dir():
            keep.update(p.absolute() for p in path.rglob('*') if p.is_file())
    def prune(root):
        if not root.exists():
            return
        for path in sorted(root.rglob('*'),key=lambda p:len(p.parts),reverse=True):
            if path in keep:
                continue
            if path.is_symlink() or path.is_file():
                path.unlink()
            elif path.is_dir() and not any(path.iterdir()):
                path.rmdir()
        if not any(root.iterdir()):
            root.rmdir()
    if data.exists():
        with Store(data).locked():
            prune(roots[0])
    for root in roots[1:]:
        prune(root)
    return sorted(keep)
