# Profile previews

Profile card thumbnails are PNG files at `$XDG_DATA_HOME/plasmapaper/previews/<profile-id>.png` (normally `~/.local/share/plasmapaper/previews/`). They are 256 × 144 pixels and match the cards in the manager. Profile IDs and names are already in `plasmapaper/profiles.json`.

PlasmaPaper loads these same files for its profile cards and regenerates them when their source or settings change. Renaming a profile keeps its image path; deleting a profile removes its image. The files remain available while PlasmaPaper is closed and are separate from disposable caches.

To refresh all saved profile previews without opening the manager:

```sh
plasmapaper --export-previews
```

The command prints the folder. It does not apply wallpapers or alter profiles. Updates replace files atomically, so consumers should watch the directory for changes.
