import copy,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from plasmapaper import engine,engine_preview
from plasmapaper.engine_setup import patch_framing
from plasmapaper.preview_renderer import qml_source


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.folder=self.root/'project';self.folder.mkdir()
        (self.folder/'scene.pkg').write_bytes(b'PKGV0001')
        Image.new('RGB',(64,64),'red').save(self.folder/'preview.jpg')
        self.data={'type':'scene','file':'scene.json','preview':'preview.jpg','title':'Scene','general':{'properties':{'color':{'type':'color','value':'1 0 0'}}}}
        (self.folder/'project.json').write_text(json.dumps(self.data))
        self.item=engine.project(self.folder,self.root)
        self.spec=engine.spec(self.item)
        self.env=patch.dict(os.environ,{'XDG_CACHE_HOME':str(self.root/'cache'),'DISPLAY':':test'});self.env.start();self.addCleanup(self.env.stop)

    def test_real_frame_is_cached_and_customization_invalidates_it(self):
        def render(args,**kwargs):
            request=json.loads(Path(args[-1]).read_text())
            Image.new('RGB',(128,80),'blue').save(request['output'])
        with patch('plasmapaper.engine_preview.subprocess.run',side_effect=render) as run:
            first=engine_preview.preview_spec(self.spec,[3440,1440])
            self.assertNotEqual(first['image'],self.spec['image'])
            self.assertEqual(first['mode'],self.spec['mode'])
            self.assertEqual(Image.open(first['image']).getpixel((0,0)),(0,0,255))
            again=engine_preview.preview_spec(self.spec,[3440,1440]);self.assertEqual(first,again)
            self.assertEqual(run.call_count,1)
            changed=copy.deepcopy(self.spec);changed.update(zoom=1.5,x=200,y=-50)
            self.assertEqual(engine_preview.preview_spec(changed,[3440,1440])['image'],first['image'])
            self.assertEqual(run.call_count,1)
            changed['engine']['properties']={'color':'0 1 0'}
            self.assertNotEqual(engine_preview.preview_spec(changed,[3440,1440])['image'],first['image'])
            self.assertEqual(run.call_count,2)
            (self.folder/'scene.pkg').write_bytes(b'PKGV0001 changed')
            self.assertNotEqual(engine_preview.preview_spec(changed,[3440,1440])['image'],first['image'])
            self.assertEqual(run.call_count,3)
        self.assertEqual(self.spec['image'],str(self.folder/'preview.jpg'))

    def test_failed_render_is_not_cached(self):
        import subprocess
        with patch('plasmapaper.engine_preview.subprocess.run',side_effect=subprocess.TimeoutExpired('preview',22)):
            with self.assertRaises(subprocess.TimeoutExpired):engine_preview.preview_spec(self.spec,[800,600])
        self.assertEqual(list((self.root/'cache').rglob('*.png')),[])
        self.assertEqual(engine_preview.preview_spec(self.spec,[800,600],generate=False),self.spec)

    def test_video_decodes_a_frame_instead_of_using_workshop_art(self):
        self.data.update(type='video',file='video.mp4');(self.folder/'video.mp4').write_bytes(b'video')
        (self.folder/'project.json').write_text(json.dumps(self.data))
        spec=engine.spec(engine.project(self.folder,self.root))
        def decode(args,**kwargs):Image.new('RGB',(64,32),'green').save(args[-1])
        with patch('plasmapaper.engine_preview.shutil.which',return_value='/usr/bin/ffmpeg'),patch('plasmapaper.engine_preview.subprocess.run',side_effect=decode) as run:
            frame=engine_preview.preview_spec(spec,[800,600])
            self.assertEqual(run.call_args.args[0][0],'/usr/bin/ffmpeg')
            with Image.open(frame['image']) as image:self.assertEqual(image.size,(64,32))
            self.assertEqual(frame['mode'],spec['mode'])

    def test_renderer_receives_actual_source_and_properties(self):
        self.spec['engine']['properties']={'color':'0 1 0'}
        source=qml_source({'item':self.item,'spec':self.spec,'size':[1920,1080]})
        self.assertIn('/scene.json',source)
        self.assertIn('onFirstFrame: root.ready()',source)
        self.assertIn('0 1 0',source)
        self.assertNotIn('/preview.jpg',source)

    def test_native_framing_extension_is_idempotent(self):
        root=self.root/'plugin';(root/'contents/ui').mkdir(parents=True);(root/'contents/config').mkdir()
        main=root/'contents/ui/main.qml'
        main.write_text('Rectangle {\n    id: background\n    Item {\n        id: backendLoader\n        anchors.fill: parent\n    }\n}')
        backend=root/'contents/ui/backend';backend.mkdir()
        scene=backend/'Scene.qml'
        scene.write_text('SceneViewer {\n        readonly property var  _box: Layout.letterboxSize(isAspect, nativeAspectRatio, parent.width, parent.height)\n        width: _box.width\n        height: _box.height\n        fillMode: Layout.fillModeFor(isAspect, isCrop, nativeAspectRatio,\n            { STRETCH: SceneViewer.STRETCH, ASPECTFIT: SceneViewer.ASPECTFIT, ASPECTCROP: SceneViewer.ASPECTCROP })\n}')
        config=root/'contents/config/main.xml';config.write_text('<kcfg>\n  <group name="General">\n  </group>\n</kcfg>')
        self.assertTrue(patch_framing(root))
        self.assertFalse(patch_framing(root))
        self.assertEqual(config.read_text().count('name="PlasmaPaperZoom"'),1)
        self.assertIn('/ Screen.devicePixelRatio',main.read_text())
        self.assertIn('Qt.matrix4x4',main.read_text())
        self.assertIn('wallpaper.configuration.PlasmaPaperFlipX ? -1 : 1',main.read_text())
        self.assertIn('(1-backendLoader.plasmapaperScaleX)*backendLoader.width/2',main.read_text())
        self.assertIn('(1-backendLoader.plasmapaperScaleY)*backendLoader.height/2',main.read_text())
        self.assertEqual(config.read_text().count('name="PlasmaPaperFlipX"'),1)
        self.assertEqual(config.read_text().count('name="PlasmaPaperFlipY"'),1)
        self.assertIn('clip: true',main.read_text())
        from PyQt6.QtQml import QJSEngine
        from PyQt6.QtWidgets import QApplication
        app=QApplication.instance() or QApplication([])
        js=QJSEngine()
        formula=scene.read_text().split('readonly property real sceneScale: ',1)[1].split('\n        width:',1)[0]
        scale=js.evaluate('var nativeAspectRatio=16/9; var isCrop=true; var parent={width:1080,height:1920}; '+formula).toNumber()
        self.assertAlmostEqual(scale*16/9,3413.3333333,places=4)
        self.assertEqual(scale,1920)
        self.assertIn('fillMode: SceneViewer.STRETCH',scene.read_text())

    def test_native_framing_values_roundtrip(self):
        (self.root/'steamapps/common/wallpaper_engine/assets').mkdir(parents=True)
        self.spec.update(mode='crop',zoom=1.5,x=120,y=-35,flip_x=True,flip_y=True)
        entry=engine.native_entry(self.spec,{'connector':'DP-1','pixels':[3440,1440]})
        self.assertEqual(entry['config']['PlasmaPaperZoom'],1.5)
        restored=engine.from_native(entry['config'])
        self.assertEqual([restored[k] for k in ('zoom','x','y')],[1.5,120,-35])
        self.assertTrue(restored['flip_x']);self.assertTrue(restored['flip_y'])
        entry['config'].pop('PlasmaPaperFlipX');entry['config'].pop('PlasmaPaperFlipY')
        restored=engine.from_native(entry['config'])
        self.assertFalse(restored['flip_x']);self.assertFalse(restored['flip_y'])
