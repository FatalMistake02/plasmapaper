import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from PyQt6.QtWidgets import QApplication,QCheckBox,QDoubleSpinBox,QComboBox,QLineEdit,QScrollArea
from PyQt6.QtTest import QTest
from plasmapaper import engine,plasma
from plasmapaper.core import Store,default_spec
from plasmapaper.gui import Window


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.library=self.root/'Steam'
        self.folder=self.library/'steamapps/workshop/content/431960/123'
        self.folder.mkdir(parents=True)
        (self.library/'steamapps/common/wallpaper_engine/assets').mkdir(parents=True)
        (self.folder/'index.html').write_text('<html></html>')
        Image.new('RGB',(120,80),'blue').save(self.folder/'preview.jpg')
        self.properties={
            'enabled':{'type':'bool','text':'Animate','value':True},
            'amount':{'type':'slider','text':'Amount','value':5,'min':0,'max':10,'condition':'enabled.value == true'},
            'color':{'type':'color','text':'Color','value':'1 0 0'},
            'choice':{'type':'combo','text':'Shape','value':'a','options':[{'label':'A','value':'a'},{'label':'B','value':'b'}]},
            'text':{'type':'textinput','text':'Text','value':'Hello'},
            'folder':{'type':'directory','text':'Folder','value':''}}
        (self.folder/'project.json').write_text(json.dumps({'title':'Test wallpaper','type':'web','file':'index.html','preview':'preview.jpg','general':{'properties':self.properties}}))
        self.item=engine.project(self.folder,self.library)
        self.monitor={'connector':'DP-1','fingerprint':'a','model':'Test','pixels':[800,600],'geometry':[0,0,800,600]}

    def test_discovers_workshop_and_rejects_escaped_sources(self):
        self.assertEqual(len(engine.wallpapers([self.library])),1)
        (self.root/'outside.html').write_text('outside')
        data=json.loads((self.folder/'project.json').read_text());data['file']=str(self.root/'outside.html')
        (self.folder/'project.json').write_text(json.dumps(data))
        with self.assertRaises(ValueError):engine.project(self.folder)

    def test_packed_workshop_scene_is_listed_and_keeps_logical_scene_path(self):
        data=json.loads((self.folder/'project.json').read_text())
        data.update(type='scene',file='scene.json')
        (self.folder/'project.json').write_text(json.dumps(data))
        (self.folder/'scene.pkg').write_bytes(b'PKGV0001')
        items=engine.wallpapers([self.library])
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]['type'],'scene')
        self.assertEqual(items[0]['file'],str(self.folder/'scene.json'))
        entry=engine.native_entry(engine.spec(items[0]),self.monitor)
        self.assertTrue(entry['config']['WallpaperSource'].endswith('/scene.json+scene'))
        (self.folder/'scene.pkg').unlink()
        self.assertEqual(engine.wallpapers([self.library]),[])

    def test_scene_archive_does_not_allow_escaped_source_or_archive(self):
        data=json.loads((self.folder/'project.json').read_text())
        data.update(type='scene',file='../../outside.json')
        (self.folder/'project.json').write_text(json.dumps(data))
        archive=self.folder/'scene.pkg';archive.write_bytes(b'PKGV0001')
        with self.assertRaises(ValueError):engine.project(self.folder)
        data['file']='scene.json'
        (self.folder/'project.json').write_text(json.dumps(data))
        archive.unlink();(self.root/'outside.pkg').write_bytes(b'PKGV0001')
        archive.symlink_to(self.root/'outside.pkg')
        with self.assertRaises(ValueError):engine.project(self.folder)

    def test_steam_libraryfolders_discovery(self):
        home=self.root/'home';steam=home/'.steam/debian-installation/steamapps';steam.mkdir(parents=True)
        (steam/'libraryfolders.vdf').write_text('"path" "'+str(self.library)+'"')
        self.assertIn(self.library,engine.libraries(home))

    def test_conditions_do_not_execute_code(self):
        self.assertFalse(engine.condition_visible('enabled.value == true && amount.value > 3',self.properties,{'enabled':False}))
        self.assertTrue(engine.condition_visible('!enabled.value || amount.value >= 5',self.properties,{}))
        self.assertTrue(engine.condition_visible('__import__("os").system("exit 1")',self.properties,{}))

    def test_properties_and_playback_are_separate_per_monitor(self):
        spec=engine.spec(self.item);spec['engine']['properties']={'amount':100,'choice':'b','enabled':False,'text':'Test'}
        entry=engine.native_entry(spec,self.monitor)
        self.assertEqual(entry['options']['user_props']['amount'],10)
        self.assertFalse(entry['options']['user_props']['enabled'])
        self.assertNotEqual(entry['config']['WallpaperWorkShopId'],engine.native_entry(spec,{**self.monitor,'connector':'HDMI-1'})['config']['WallpaperWorkShopId'])
        self.assertEqual(entry['config']['SteamLibraryPath'],self.library.as_uri())
        spec['engine']['properties']['choice']='missing'
        with self.assertRaises(ValueError):engine.native_entry(spec,self.monitor)

    def test_apply_stages_a_loading_frame_without_starting_another_renderer(self):
        from PyQt6.QtCore import QUrl
        spec=engine.spec(self.item);store=Store(self.root/'loading')
        profile={'activity':'test','entries':[{'monitor':self.monitor,'spec':spec}]}
        with patch('plasmapaper.engine.installed',return_value=True),patch('plasmapaper.engine.playback_updated',return_value=True),patch('plasmapaper.engine.config_root',return_value=self.root/'options'),patch('plasmapaper.plasma.snapshot',return_value={'activity':'test','entries':[]}),patch('plasmapaper.plasma.write_native',return_value=[]) as write,patch('plasmapaper.engine_preview.preview_spec',return_value=spec) as preview:
            plasma.apply_wallpapers(store,profile,[self.monitor])
        preview.assert_called_once_with(spec,self.monitor['pixels'],generate=False)
        path=Path(QUrl(write.call_args.args[1][0]['config']['PlasmaPaperPreview']).toLocalFile())
        self.assertTrue(path.is_file())
        with Image.open(path) as image:self.assertEqual(image.size,tuple(self.monitor['pixels']))

    def test_apply_failure_restores_existing_property_files(self):
        store=Store(self.root/'store');spec=engine.spec(self.item)
        spec['engine']['properties']={'text':'changed'}
        profile={'activity':'test','entries':[{'monitor':self.monitor,'spec':spec}]}
        path=self.root/'config'/(engine.config_id(spec,self.monitor)+'.json')
        path.parent.mkdir();path.write_bytes(b'{"user_props":{"text":"old"}}')
        before=path.read_bytes()
        with patch('plasmapaper.engine.installed',return_value=True),patch('plasmapaper.engine.config_root',return_value=path.parent),patch('plasmapaper.plasma.snapshot',return_value={'activity':'test','entries':[]}),patch('plasmapaper.plasma.write_native',side_effect=RuntimeError('fail')):
            with self.assertRaises(RuntimeError):plasma.apply_wallpapers(store,profile,[self.monitor])
        self.assertEqual(path.read_bytes(),before)

    def test_mixed_static_and_animated_profiles_validate_before_write(self):
        image=default_spec(self.folder/'preview.jpg');spec=engine.spec(self.item)
        spec['engine']['folder']=str(self.root/'missing')
        live=[self.monitor,{**self.monitor,'connector':'HDMI-1','fingerprint':'b'}]
        profile={'activity':'test','entries':[{'monitor':live[0],'spec':image},{'monitor':live[1],'spec':spec}]}
        with patch('plasmapaper.engine.installed',return_value=True),patch('plasmapaper.plasma.snapshot',return_value={'activity':'test','entries':[]}),patch('plasmapaper.plasma.write_native') as write:
            with self.assertRaises(OSError):plasma.apply_wallpapers(Store(self.root/'store'),profile,live)
            write.assert_not_called()

    def test_closing_to_tray_keeps_unsaved_customization(self):
        from unittest.mock import MagicMock
        from PyQt6.QtGui import QCloseEvent
        entries=[{'monitor':self.monitor,'spec':engine.spec(self.item)}]
        with patch('plasmapaper.engine_preview.preview_spec',side_effect=lambda spec,size,generate=True:spec),patch('plasmapaper.gui.plasma.monitors',return_value=[self.monitor]),patch('plasmapaper.gui.plasma.snapshot',return_value={'activity':'test','entries':[]}),patch('plasmapaper.gui.plasma.current_profile',return_value=entries):
            window=Window(Store(self.root/'store'));window.show();QTest.qWait(100)
            window.tray=MagicMock();window.dirty=True
            event=QCloseEvent();window.closeEvent(event)
            self.assertFalse(event.isAccepted())
            self.assertFalse(window.isVisible())
            self.assertTrue(window.dirty)
            window.show_from_tray();self.assertTrue(window.isVisible())
            window.dirty=False;window.quitting=True;window.close();QTest.qWait(100)

    def test_customization_undo_save_and_apply_roundtrip(self):
        spec=engine.spec(self.item);store=Store(self.root/'store')
        entries=[{'monitor':self.monitor,'spec':spec}]
        with patch('plasmapaper.gui.plasma.monitors',return_value=[self.monitor]),patch('plasmapaper.gui.plasma.snapshot',return_value={'activity':'test','entries':[]}),patch('plasmapaper.gui.plasma.current_profile',return_value=entries),patch('plasmapaper.gui.sync_desktop'),patch('plasmapaper.engine_preview.preview_spec',side_effect=lambda spec,size,generate=True:spec),patch.dict(os.environ,{'PLASMAPAPER_PREVIEW_CACHE':str(self.root/'cache')}):
            window=Window(store);window.show();QTest.qWait(150)
            try:
                controls=window.engine_controls
                enabled=next(w for w in controls.findChildren(QCheckBox) if w.accessibleName()=='Animate')
                enabled.setChecked(False)
                self.assertTrue(window.dirty)
                self.assertFalse(window.specs[0]['engine']['properties']['enabled'])
                self.assertTrue(any(not row.isVisible() for row,cond in controls.rows if cond))
                window.undo();QTest.qWait(50)
                self.assertEqual(window.specs[0]['engine']['properties'],{})
                window.redo();QTest.qWait(50)
                with patch.object(window,'ask_name',return_value='Animated'):
                    window.save_only()
                    for _ in range(200):
                        QTest.qWait(10)
                        if not window.busy:break
                saved=store.load()['profiles'][0]['entries'][0]['spec']
                self.assertFalse(saved['engine']['properties']['enabled'])
                self.assertEqual(saved['image'],str(self.folder/'preview.jpg'))
                self.assertFalse(window.dirty)
                scroll=window.findChild(QScrollArea)
                self.assertEqual(window.inspector_content.width(),scroll.viewport().width())
                self.assertTrue(window.zoom_row.isVisible())
                self.assertTrue(window.offsets_row.isVisible())
                with patch('plasmapaper.gui.plasma.apply_wallpapers',return_value=([],[])) as apply:
                    window.apply_current()
                    for _ in range(200):
                        QTest.qWait(10)
                        if not window.busy:break
                    self.assertFalse(apply.call_args.args[1]['entries'][0]['spec']['engine']['properties']['enabled'])
            finally:
                window.dirty=False;window.quitting=True
                if window.worker:window.worker.wait()
                window.close();QTest.qWait(100)
