import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
from plasmapaper.core import Store,default_spec
from plasmapaper.gui import Window
from plasmapaper.plasma import apply_wallpapers
from plasmapaper.desktop import sync_desktop


class OnceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_once_has_no_profiles_save_or_startup_and_closes_after_apply(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            image=root/'wallpaper.png'
            Image.new('RGB',(80,60),'blue').save(image)
            monitor={'connector':'DP-1','model':'Test','fingerprint':'','pixels':[800,600],'geometry':[0,0,800,600]}
            entries=[{'monitor':monitor,'spec':default_spec(image)}]
            store=Store(root/'session')
            store.once=True
            with patch('plasmapaper.gui.plasma.monitors',return_value=[monitor]),patch('plasmapaper.gui.plasma.snapshot',return_value={'activity':'test','entries':[]}),patch('plasmapaper.gui.plasma.current_profile',return_value=entries),patch.dict(os.environ,{'PLASMAPAPER_PREVIEW_CACHE':str(root/'preview')}):
                window=Window(store,once=True)
                window.show()
                QTest.qWait(100)
                self.assertFalse(window.sidebar.isVisible())
                self.assertFalse(window.profiles.isVisible())
                self.assertFalse(window.save_button.isVisible())
                self.assertFalse(window.more_button.isVisible())
                self.assertFalse(window.login.isVisible())
                self.assertNotIn('Ctrl+S',[a.shortcut().toString() for a in window.actions()])
                self.assertNotIn('Ctrl+N',[a.shortcut().toString() for a in window.actions()])
                window.offset_x.setValue(20)
                QTest.qWait(100)
                self.assertFalse(window.save_button.isVisible())
                self.assertFalse(window.state_badge.isVisible())
                with patch('plasmapaper.gui.plasma.apply_wallpapers',return_value=([],[])),patch.object(store,'save') as save,patch('plasmapaper.gui.sync_desktop') as desktop:
                    window.apply_current()
                    for _ in range(220):
                        self.app.processEvents()
                        QTest.qWait(10)
                        if not window.isVisible():break
                    self.assertFalse(window.isVisible())
                    save.assert_not_called()
                    desktop.assert_not_called()
                self.assertFalse((root/'session/profiles.json').exists())

    def test_long_filename_keeps_inspector_controls_inside_viewport(self):
        from PyQt6.QtWidgets import QScrollArea, QWidget
        from PyQt6.QtCore import QPoint
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            image=root/('a'*64+'.png')
            Image.new('RGB',(80,60),'blue').save(image)
            monitor={'connector':'HDMI-A-2','model':'LF27T35','fingerprint':'','pixels':[1080,1920],'geometry':[0,0,1080,1920]}
            entries=[{'monitor':monitor,'spec':default_spec(image)}]
            with patch('plasmapaper.gui.plasma.monitors',return_value=[monitor]),patch('plasmapaper.gui.plasma.snapshot',return_value={'activity':'test','entries':[]}),patch('plasmapaper.gui.plasma.current_profile',return_value=entries),patch.dict(os.environ,{'PLASMAPAPER_PREVIEW_CACHE':str(root/'preview')}):
                for once in (True,False):
                    with self.subTest(once=once):
                        window=Window(Store(root/str(once)),once=once)
                        window.show()
                        try:
                            for width,height in ((1000,660),(1180,760),(1920,1080)):
                                window.resize(width,height)
                                QTest.qWait(100)
                                scroll=window.findChild(QScrollArea)
                                self.assertEqual(window.inspector_content.width(),scroll.viewport().width())
                                self.assertEqual(window.filename.text(),image.name)
                                for control in window.inspector_content.findChildren(QWidget):
                                    if not control.isVisible():continue
                                    left=control.mapTo(window.inspector_content,QPoint(0,0)).x()
                                    self.assertGreaterEqual(left,0,control.objectName())
                                    self.assertLessEqual(left+control.width(),scroll.viewport().width(),control.objectName())
                        finally:
                            window.close()
                            QTest.qWait(100)

    def test_only_final_image_survives_session_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            persistent=root/'wallpapers/PlasmaPaper'
            with tempfile.TemporaryDirectory(dir=root) as session:
                image=Path(session)/'chosen.png'
                Image.new('RGB',(20,20),'red').save(image)
                store=Store(Path(session)/'work')
                store.once=True
                store.wallpaper_root=persistent
                monitor={'connector':'TEST','fingerprint':'','pixels':[100,100],'geometry':[0,0,100,100]}
                profile={'id':'draft','activity':'test','entries':[{'monitor':monitor,'spec':default_spec(image)}]}
                with patch('plasmapaper.plasma.snapshot',return_value={'activity':'test','entries':[]}),patch('plasmapaper.plasma.write_native',side_effect=lambda activity,entries:copy.deepcopy(entries)):
                    applied,missing=apply_wallpapers(store,profile,[monitor])
                    from PyQt6.QtCore import QUrl
                    wallpaper=Path(QUrl(applied[0]['image']).toLocalFile())
                    self.assertTrue(wallpaper.is_relative_to(persistent))
            self.assertFalse(image.exists())
            self.assertTrue(wallpaper.is_file())
            self.assertEqual(Image.open(wallpaper).getpixel((50,50)),(255,0,0))
            self.assertEqual(list(root.iterdir()),[root/'wallpapers'])

    def test_once_never_updates_existing_installation(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'session')
            store.once=True
            with patch('plasmapaper.desktop.atomic_write') as write:
                sync_desktop(store,store.load())
                write.assert_not_called()

    def test_command_downloads_temporarily_and_cleans_up_without_installing(self):
        import subprocess,tarfile,sys
        source=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            archive=root/'source.tar.gz'
            with tarfile.open(archive,'w:gz') as tar:
                tar.add(source/'plasmapaper',arcname='plasmapaper-1.8.0/plasmapaper',filter=lambda info:None if '__pycache__' in info.name else info)
            tools=root/'bin'
            tools.mkdir()
            curl=tools/'curl'
            curl.write_text('#!/bin/sh\nwhile [ "$#" -gt 0 ]; do if [ "$1" = -o ]; then cp "$PLASMAPAPER_ARCHIVE" "$2"; exit 0; fi; shift; done; exit 1\n')
            curl.chmod(0o755)
            python=tools/'python3'
            python.write_text('#!/bin/sh\nif [ "$1" = -m ]; then printf "%s\\n" "$PWD" > "$PLASMAPAPER_RECORD"; printf "%s\\n" "$@" > "$PLASMAPAPER_RECORD.args"; exit 0; fi\nexec '+sys.executable+' "$@"\n')
            python.chmod(0o755)
            home=root/'home'
            home.mkdir()
            record=root/'launched'
            env={**os.environ,'HOME':str(home),'PATH':str(tools)+':'+os.environ['PATH'],
                 'PLASMAPAPER_ARCHIVE':str(archive),'PLASMAPAPER_RECORD':str(record)}
            result=subprocess.run(['sh'],input=(source/'run-once.sh').read_text(),cwd=home,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(Path(str(record)+'.args').read_text(),'-m\nplasmapaper\n--once\n')
            self.assertFalse(Path(record.read_text().strip()).exists())
            self.assertFalse((home/'.local').exists())

    def test_main_cleans_session_and_preview_cache_when_window_closes(self):
        from plasmapaper.__main__ import main
        paths=[]
        def opened(store,once=False):
            from unittest.mock import MagicMock
            self.assertTrue(once)
            self.assertTrue(store.once)
            paths.append(store.root.parent)
            self.assertTrue(paths[-1].exists())
            self.assertTrue(Path(os.environ['PLASMAPAPER_PREVIEW_CACHE']).is_relative_to(paths[-1]))
            return MagicMock()
        with patch('PyQt6.QtWidgets.QApplication'),patch('plasmapaper.gui.Window',side_effect=opened):
            from PyQt6.QtWidgets import QApplication
            QApplication.return_value.exec.return_value=0
            self.assertEqual(main(['--once']),0)
        self.assertFalse(paths[0].exists())
        self.assertNotIn('PLASMAPAPER_PREVIEW_CACHE',os.environ)
