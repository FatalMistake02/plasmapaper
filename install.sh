#!/bin/sh
set -eu
SOURCE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ ! -f "$SOURCE_DIR/plasmapaper/__main__.py" ]; then
    command -v curl >/dev/null 2>&1 || { echo 'curl is required.'; exit 1; }
    command -v tar >/dev/null 2>&1 || { echo 'tar is required.'; exit 1; }
    PLASMAPAPER_TEMP=$(mktemp -d)
    trap 'rm -rf "$PLASMAPAPER_TEMP"' 0
    trap 'exit 1' 1 2 15
    echo 'Downloading PlasmaPaper…'
    curl -fsSL 'https://github.com/FatalMistake02/plasmapaper/archive/refs/tags/v1.14.0.tar.gz' -o "$PLASMAPAPER_TEMP/source.tar.gz"
    tar -xzf "$PLASMAPAPER_TEMP/source.tar.gz" --strip-components=1 -C "$PLASMAPAPER_TEMP"
    sh "$PLASMAPAPER_TEMP/install.sh"
    exit 0
fi
PLASMAPAPER_PYTHON=$(command -v python3 || true)
if [ -z "$PLASMAPAPER_PYTHON" ]; then
    echo 'Python 3 is required. Install it using your distribution’s package manager.'
    exit 1
fi
"$PLASMAPAPER_PYTHON" -c 'from PyQt6 import QtWidgets; from PIL import Image' 2>/dev/null || {
    echo 'PyQt6 and Pillow are required. Install them using your distribution’s package manager.'
    exit 1
}
PYTHONPATH="$SOURCE_DIR${PYTHONPATH:+:$PYTHONPATH}" "$PLASMAPAPER_PYTHON" -c 'from plasmapaper.plasma import find_qdbus; import sys; sys.exit(0 if find_qdbus() else "Qt D-Bus tools are required. Install them using your distribution’s package manager.")'
PLASMAPAPER_APP_DIR="$HOME/.local/lib/plasmapaper"
mkdir -p "$PLASMAPAPER_APP_DIR" "$HOME/.local/bin"
cp -R "$SOURCE_DIR/plasmapaper" "$PLASMAPAPER_APP_DIR/"
cp "$SOURCE_DIR/uninstall.sh" "$HOME/.local/bin/plasmapaper-uninstall"
chmod +x "$HOME/.local/bin/plasmapaper-uninstall"
PLASMAPAPER_ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
mkdir -p "$PLASMAPAPER_ICON_DIR"
cp "$SOURCE_DIR/plasmapaper/assets/plasmapaper.svg" "$PLASMAPAPER_ICON_DIR/plasmapaper.svg"
"$PLASMAPAPER_PYTHON" - "$PLASMAPAPER_APP_DIR" <<'PY'
from pathlib import Path
import sys
appdir = sys.argv[1]
launcher = Path.home() / '.local/bin/plasmapaper'
wrapper = '#!' + sys.executable + '\nimport sys\nsys.path.insert(0, ' + repr(appdir) + ')\nfrom plasmapaper.__main__ import main\nraise SystemExit(main())\n'
launcher.write_text(wrapper)
launcher.chmod(0o755)
sys.path.insert(0,appdir)
from plasmapaper.core import Store
from plasmapaper.desktop import sync_desktop
store=Store()
with store.locked():
    sync_desktop(store,store.load())
from plasmapaper.engine import installed
if installed():
    from plasmapaper.engine_setup import ensure_framing
    ensure_framing()
print('Installed PlasmaPaper: ' + str(launcher))
PY
