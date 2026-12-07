#!/bin/sh
set -eu
PLASMAPAPER_PYTHON=$(command -v python3 || true)
if [ -z "$PLASMAPAPER_PYTHON" ]; then
    echo 'Python 3 is required.'
    exit 1
fi
"$PLASMAPAPER_PYTHON" -c 'from PyQt6 import QtWidgets; from PIL import Image' 2>/dev/null || {
    echo 'PyQt6 and Pillow are required. Install them using your distribution’s package manager.'
    exit 1
}
command -v curl >/dev/null 2>&1 || { echo 'curl is required.'; exit 1; }
command -v tar >/dev/null 2>&1 || { echo 'tar is required.'; exit 1; }
PLASMAPAPER_TEMP=$(mktemp -d)
trap 'rm -rf "$PLASMAPAPER_TEMP"' 0
trap 'exit 1' 1 2 15
curl -fsSL 'https://github.com/FatalMistake02/plasmapaper/archive/refs/tags/v1.12.0.tar.gz' -o "$PLASMAPAPER_TEMP/source.tar.gz"
tar -xzf "$PLASMAPAPER_TEMP/source.tar.gz" --strip-components=1 -C "$PLASMAPAPER_TEMP"
PYTHONPATH="$PLASMAPAPER_TEMP${PYTHONPATH:+:$PYTHONPATH}" "$PLASMAPAPER_PYTHON" -c 'from plasmapaper.plasma import find_qdbus; import sys; sys.exit(0 if find_qdbus() else "Qt D-Bus tools are required.")'
cd "$PLASMAPAPER_TEMP"
"$PLASMAPAPER_PYTHON" -m plasmapaper --once
