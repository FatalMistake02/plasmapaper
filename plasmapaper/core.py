from __future__ import annotations
import copy
import fcntl
import hashlib
import json
import math
from functools import lru_cache
import os
from pathlib import Path
import tempfile
from contextlib import contextmanager
from PIL import Image, ImageColor, ImageOps

MODES = {"fill": "Fill", "fit": "Fit", "center": "Center", "stretch": "Stretch", "crop": "Crop / zoom"}


def atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".plasmapaper-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


class Store:
    def __init__(self, root=None):
        self.root = Path(root) if root else Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "plasmapaper"
        self.path = self.root / "profiles.json"

    def load(self):
        if not self.path.exists():
            return {"version": 1, "revision": 0, "active": None, "login": True, "profiles": []}
        data = json.loads(self.path.read_text())
        if data.get("version") != 1 or not isinstance(data.get("profiles"), list):
            raise ValueError("Unsupported or damaged profiles file. Your file has been preserved.")
        for profile in data["profiles"]:
            for entry in profile.get("entries",[]):
                for key in ("flip_x","flip_y"):entry["spec"].setdefault(key,False)
        return data

    @contextmanager
    def locked(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / ".lock").open("a") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("Another PlasmaPaper operation is running. Try again shortly.") from exc
            yield

    def save(self, data):
        if self.load()["revision"] != data["revision"]:
            raise RuntimeError("Profiles changed in another window. Reopen PlasmaPaper to load those changes.")
        updated = copy.deepcopy(data)
        updated["revision"] += 1
        atomic_write(self.path, json.dumps(updated, indent=2, ensure_ascii=False).encode())
        data["revision"] = updated["revision"]

    def import_image(self, source):
        import io
        source = Path(source).expanduser().resolve()
        contents = source.read_bytes()
        with Image.open(io.BytesIO(contents)) as image:
            if getattr(image, "is_animated", False):
                raise ValueError("Choose a still image; animated images are not supported.")
            image.verify()
        digest = hashlib.sha256(contents).hexdigest()
        target = self.root / "originals" / (digest + source.suffix.lower())
        if not target.exists():
            atomic_write(target, contents)
        return str(target)


def monitor_match(saved, live):
    matches, missing, used = [], [], set()
    for item in saved:
        old = item["monitor"]
        candidates = [(i, m) for i, m in enumerate(live) if i not in used and old.get("fingerprint") and m.get("fingerprint") == old["fingerprint"]]
        exact = [(i, m) for i, m in candidates if m["connector"] == old["connector"]]
        if len(exact) == 1:
            candidates = exact
        if not candidates and not old.get("fingerprint"):
            candidates = [(i, m) for i, m in enumerate(live) if i not in used and m["connector"] == old["connector"] and m.get("model") == old.get("model")]
        if len(candidates) == 1:
            i, m = candidates[0]
            used.add(i)
            matches.append((item, m))
        else:
            missing.append(old["connector"])
    return matches, missing


def default_spec(path=""):
    return {"image": str(path), "label": Path(path).name if path else "", "mode": "fill", "zoom": 1.0, "x": 0, "y": 0, "color": "#10141c", "flip_x": False, "flip_y": False}


@lru_cache(maxsize=4)
def preview_source(path, modified):
    cache_dir = Path(os.environ["PLASMAPAPER_PREVIEW_CACHE"]) if "PLASMAPAPER_PREVIEW_CACHE" in os.environ else Path(os.environ.get("XDG_CACHE_HOME", Path.home()/".cache"))/"plasmapaper/previews"
    key = hashlib.sha256(json.dumps([str(path),modified,Path(path).stat().st_size,1]).encode()).hexdigest()
    target = cache_dir/(key+".png")
    try:
        with Image.open(target) as cached:
            original = tuple(json.loads(cached.info["source_size"]))
            return cached.convert("RGBA"), original
    except (OSError, ValueError, KeyError):
        pass
    with Image.open(path) as raw:
        original = raw.size
        if raw.getexif().get(274, 1) in (5, 6, 7, 8):
            original = original[::-1]
        raw.draft("RGB", (1800, 1800))
        image = ImageOps.exif_transpose(raw)
        image.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
        source = image.convert("RGBA")
    try:
        import io
        from PIL.PngImagePlugin import PngInfo
        info = PngInfo()
        info.add_text("source_size",json.dumps(original))
        stream = io.BytesIO()
        source.save(stream,"PNG",pnginfo=info,compress_level=1)
        atomic_write(target,stream.getvalue())
        files = sorted(cache_dir.glob("*.png"),key=lambda p:p.stat().st_mtime,reverse=True)
        total = 0
        for i,item in enumerate(files):
            total += item.stat().st_size
            if i >= 32 or total > 128*1024*1024:
                item.unlink(missing_ok=True)
    except OSError:
        pass
    return source, original


def compose(spec, size, preview=None):
    w, h = map(int, size)
    if min(w, h) < 1 or w * h > 80_000_000:
        raise ValueError("Unsupported display size.")
    mode = spec["mode"]
    if mode not in MODES:
        raise ValueError("Unknown positioning mode.")
    zoom, dx, dy = (float(spec[k]) for k in ("zoom", "x", "y"))
    if not all(math.isfinite(v) for v in (zoom, dx, dy)) or not 0.1 <= zoom <= 5:
        raise ValueError("Zoom must be between 10% and 500%, with finite offsets.")
    bg = ImageColor.getrgb(spec["color"])
    if preview:
        ratio = min(preview[0] / w, preview[1] / h, 1)
    else:
        ratio = 1
    out_size = (max(1, round(w * ratio)), max(1, round(h * ratio)))
    if preview:
        source, (iw, ih) = preview_source(str(spec["image"]), Path(spec["image"]).stat().st_mtime_ns)
    else:
        with Image.open(spec["image"]) as raw:
            source = ImageOps.exif_transpose(raw).convert("RGBA")
        iw, ih = source.size
    if spec.get("flip_x",False):source=ImageOps.mirror(source)
    if spec.get("flip_y",False):source=ImageOps.flip(source)
    if mode == "stretch":
        sx, sy = w / iw, h / ih
    else:
        scale = 1 if mode == "center" else (min(w / iw, h / ih) if mode == "fit" else max(w / iw, h / ih))
        sx = sy = scale
    sx *= zoom
    sy *= zoom
    left = (w - iw * sx) / 2 + dx
    top = (h - ih * sy) / 2 + dy
    sx *= iw / source.width
    sy *= ih / source.height
    layer = source.transform(out_size, Image.Transform.AFFINE,
                             (1 / (sx * ratio), 0, -left / sx, 0, 1 / (sy * ratio), -top / sy),
                             Image.Resampling.BICUBIC)
    result = Image.new("RGB", out_size, bg)
    result.paste(layer, (0, 0), layer)
    return result


def render(store, spec, monitor):
    source = Path(spec["image"])
    signature = {"spec": spec, "size": monitor["pixels"], "source": hashlib.sha256(source.read_bytes()).hexdigest(), "renderer": 1}
    digest = hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()
    target = getattr(store,"wallpaper_root",store.root / "rendered") / (digest + ".png")
    if not target.exists():
        import io
        stream = io.BytesIO()
        compose(spec, monitor["pixels"]).save(stream, "PNG")
        atomic_write(target, stream.getvalue())
    return target.resolve().as_uri()
