Native scene playback fixes for frame publication and buffer reuse. Based on wallpaper-scene-renderer 1c03474e9ec9766a72a29d7ceb67115ea25ec10d, licensed under GPLv2.

With the renderer’s build dependencies installed:

```sh
python3 native/prepare-renderer.py /tmp/plasmapaper-renderer
cmake -S native -B build/playback -DPLASMAPAPER_RENDERER_SOURCE=/tmp/plasmapaper-renderer -DCMAKE_BUILD_TYPE=Release
cmake --build build/playback --parallel 2
ctest --test-dir build/playback --output-on-failure
cmake --install build/playback --prefix "$HOME/.local"
```

Restart PlasmaPaper, choose **Update playback**, then reapply a wallpaper. The cached frame is refreshed at each display’s full resolution after playback starts.
