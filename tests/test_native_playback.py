import tempfile
import io
import tarfile
import hashlib
import unittest
from pathlib import Path
from unittest.mock import patch
from plasmapaper.native_playback import patch as native_patch


class NativePlaybackTests(unittest.TestCase):
    def test_missing_module_leaves_the_plugin_unchanged(self):
        with patch('plasmapaper.native_playback.available',return_value=False):
            self.assertFalse(native_patch('/missing/plugin'))

    def test_patch_selects_fixed_renderer_and_captures_each_display(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'contents/ui/backend').mkdir(parents=True)
            main=root/'contents/ui/main.qml';scene=root/'contents/ui/backend/Scene.qml'
            main.write_text('import QtQuick\nItem {\n    property bool plasmapaperFirstFrame: false\n}')
            scene.write_text('import QtQuick\nItem {\n    SceneViewer { fillMode: SceneViewer.STRETCH }\n}')
            with patch('plasmapaper.native_playback.available',return_value=True):
                self.assertTrue(native_patch(root));self.assertFalse(native_patch(root))
            self.assertIn('PlasmaPaperScene.SceneViewer {',scene.read_text())
            self.assertIn('fillMode: PlasmaPaperScene.SceneViewer.STRETCH',scene.read_text())
            self.assertIn('background.width * Screen.devicePixelRatio',main.read_text())
            self.assertIn('generation === backendLoader.plasmapaperGeneration',main.read_text())
            self.assertIn('PlasmaPaperScene.FrameCache.save(result, target)',main.read_text())

    def test_verified_module_replaces_the_file_without_changing_open_readers(self):
        from plasmapaper import native_playback
        content=b'verified scene module'
        payload=io.BytesIO()
        with tarfile.open(fileobj=payload,mode='w:gz') as archive:
            for name,data in {'libplasmapaperscene.so':content,'qmldir':b'module PlasmaPaper.Scene\n',
                              'runtime.json':b'{}','LICENSE':b'GPLv2'}.items():
                info=tarfile.TarInfo(name);info.size=len(data);archive.addfile(info,io.BytesIO(data))
        data=payload.getvalue()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);library=root/'libplasmapaperscene.so';library.write_bytes(b'previous module')
            with library.open('rb') as previous,patch.object(native_playback,'supported',return_value=True), \
                 patch.object(native_playback,'module_path',return_value=root), \
                 patch.object(native_playback,'MODULE_SHA256',hashlib.sha256(content).hexdigest()), \
                 patch.object(native_playback,'ARCHIVE_SHA256',hashlib.sha256(data).hexdigest()), \
                 patch.object(native_playback.urllib.request,'urlopen',return_value=io.BytesIO(data)) as request:
                self.assertTrue(native_playback.install())
                self.assertEqual(previous.read(),b'previous module')
                self.assertEqual(library.read_bytes(),content)
                self.assertFalse(native_playback.install())
                request.assert_called_once()

    def test_unverified_download_is_rejected_before_writing(self):
        from plasmapaper import native_playback
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with patch.object(native_playback,'needs_update',return_value=True), \
                 patch.object(native_playback,'module_path',return_value=root), \
                 patch.object(native_playback.urllib.request,'urlopen',return_value=io.BytesIO(b'corrupted')):
                with self.assertRaisesRegex(RuntimeError,'could not be verified'):native_playback.install()
            self.assertEqual(list(root.iterdir()),[])
