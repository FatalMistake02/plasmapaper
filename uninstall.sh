#!/bin/sh
set -eu
SOURCE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "$#" -ne 0 ]; then
    echo 'Usage: ./uninstall.sh'
    exit 2
fi
printf 'Uninstall PlasmaPaper\n\n1) Keep profiles and images\n2) Remove app data, keeping current wallpapers\n3) Cancel\n\nChoose [1]: '
if ! read -r CHOICE; then
    echo 'Cancelled.'
    exit 1
fi
case "$CHOICE" in
    ''|1) REMOVE_DATA=false ;;
    2) REMOVE_DATA=true ;;
    3) echo 'Cancelled.'; exit 0 ;;
    *) echo 'Invalid choice. Nothing was removed.'; exit 2 ;;
esac
if [ "$REMOVE_DATA" = true ]; then
    PLASMAPAPER_PYTHON=$(command -v python3 || true)
    if [ -z "$PLASMAPAPER_PYTHON" ]; then
        echo 'Python 3 is required to remove app data safely.'
        exit 1
    fi
    PYTHONPATH="$SOURCE_DIR:$HOME/.local/lib/plasmapaper${PYTHONPATH:+:$PYTHONPATH}" "$PLASMAPAPER_PYTHON" -c 'from plasmapaper.uninstall import remove_data; images=remove_data(); print("Kept " + str(len(images)) + " wallpaper image(s) in place.")'
fi
rm -f "$HOME/.local/bin/plasmapaper" "$HOME/.local/bin/plasmapaper-uninstall"
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/plasmapaper.desktop"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/plasmapaper.desktop"
rm -rf "$HOME/.local/lib/plasmapaper"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/plasmapaper.svg"
if [ "$REMOVE_DATA" = true ]; then
    echo 'PlasmaPaper removed. Current wallpapers were kept.'
else
    echo 'PlasmaPaper removed. Profiles and images were kept.'
fi
