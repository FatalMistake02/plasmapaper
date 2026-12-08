import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from plasmapaper.core import Store, atomic_write, compose, default_spec, monitor_match, render
from plasmapaper.plasma import apply_profile, write_native


def monitor(connector="DP-1", fingerprint="abc", size=(100,60)):
    return {"connector":connector,"fingerprint":fingerprint,"model":"Display","pixels":list(size)}


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.image=self.root/'image.png'
        im=Image.new('RGB',(40,20),'red')
        for x in range(20,40):
            for y in range(20):
                im.putpixel((x,y),(0,0,255))
        im.save(self.image)

    def test_large_preview_preserves_center_geometry_and_caches_decode(self):
        import tempfile
        from plasmapaper.core import preview_source
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'large.png'
            image=Image.new('RGB',(4000,2400),'blue')
            from PIL import ImageDraw
            ImageDraw.Draw(image).rectangle((1800,1000,2200,1400),fill='red')
            image.save(path)
            spec=default_spec(path)
            spec['mode']='center'
            preview_source.cache_clear()
            full=compose(spec,(1000,600))
            small=compose(spec,(1000,600),(500,300))
            self.assertEqual(full.getpixel((500,300)),small.getpixel((250,150)))
            self.assertEqual(small.getpixel((100,150)),(0,0,255))
            self.assertEqual(small.getpixel((200,150)),(255,0,0))
            compose(spec,(1000,600),(500,300))
            self.assertEqual(preview_source.cache_info().misses,1)
            self.assertGreaterEqual(preview_source.cache_info().hits,1)

    def test_match_reorder_and_port_move(self):
        saved=[{"monitor":monitor("DP-1","a")},{"monitor":monitor("HDMI-1","b")}]
        live=[monitor("DP-9","b"),monitor("DP-4","a")]
        pairs,missing=monitor_match(saved,live)
        self.assertFalse(missing)
        self.assertEqual([m['connector'] for _,m in pairs],['DP-4','DP-9'])

    def test_reject_different_hardware_same_port_and_ambiguous_clones(self):
        self.assertFalse(monitor_match([{"monitor":monitor()}],[monitor(fingerprint="other")])[0])
        self.assertFalse(monitor_match([{"monitor":monitor("old")}],[monitor("a"),monitor("b")])[0])
        self.assertTrue(monitor_match([{"monitor":monitor("a")}],[monitor("a"),monitor("b")])[0])

    def test_connector_fallback_only_without_fingerprint(self):
        self.assertTrue(monitor_match([{"monitor":monitor(fingerprint="")}],[monitor(fingerprint="")])[0])
        self.assertFalse(monitor_match([{"monitor":monitor(fingerprint="")}],[monitor("DP-2","")])[0])

    def test_fit_fill_center_stretch_offsets(self):
        spec=default_spec(self.image)
        spec.update(mode='fit',color='#00ff00')
        out=compose(spec,(100,100))
        self.assertEqual(out.getpixel((50,0)),(0,255,0))
        self.assertEqual(out.getpixel((10,50)),(255,0,0))
        spec['mode']='fill'
        out=compose(spec,(100,100))
        self.assertEqual(out.getpixel((0,0)),(255,0,0))
        self.assertEqual(out.getpixel((99,99)),(0,0,255))
        spec['mode']='center'
        out=compose(spec,(100,100))
        self.assertEqual(out.getpixel((29,50)),(0,255,0))
        self.assertEqual(out.getpixel((31,50)),(255,0,0))
        spec.update(mode='stretch',x=10,y=20)
        out=compose(spec,(100,100))
        self.assertEqual(out.getpixel((5,50)),(0,255,0))
        self.assertEqual(out.getpixel((50,5)),(0,255,0))
        self.assertEqual(out.getpixel((20,30)),(255,0,0))

    def test_crop_zoom_and_preview_share_coordinates(self):
        spec=default_spec(self.image)
        spec.update(mode='crop',zoom=2,x=15,y=-7)
        full=compose(spec,(400,200))
        preview=compose(spec,(400,200),(200,100))
        for x,y in [(20,20),(60,30),(160,60)]:
            self.assertEqual(preview.getpixel((x,y)),full.getpixel((x*2,y*2)))

    def test_transparency_and_exif(self):
        im=Image.new('RGBA',(2,2),(255,0,0,0))
        im.save(self.image)
        spec=default_spec(self.image)
        spec['color']='#123456'
        self.assertEqual(compose(spec,(20,20)).getpixel((10,10)),(18,52,86))

    def test_flips_match_preview_and_keep_offset_direction(self):
        image=Image.new('RGB',(40,40),'red')
        from PIL import ImageDraw
        draw=ImageDraw.Draw(image)
        draw.rectangle((20,0,39,19),fill='blue')
        draw.rectangle((0,20,19,39),fill='green')
        draw.rectangle((20,20,39,39),fill='yellow')
        image.save(self.image)
        for flip_x,flip_y,color in ((False,False,(255,0,0)),(True,False,(0,0,255)),
                                    (False,True,(0,128,0)),(True,True,(255,255,0))):
            with self.subTest(horizontal=flip_x,vertical=flip_y):
                spec=default_spec(self.image)
                spec.update(mode='stretch',flip_x=flip_x,flip_y=flip_y,x=20,y=10,color='#000000')
                full=compose(spec,(80,80));preview=compose(spec,(80,80),(40,40))
                self.assertEqual(full.getpixel((30,20)),color)
                self.assertEqual(preview.getpixel((15,10)),color)
                self.assertEqual(full.getpixel((10,20)),(0,0,0))
                self.assertEqual(full.getpixel((30,5)),(0,0,0))

    def test_legacy_flip_defaults_do_not_rewrite_profiles(self):
        store=Store(self.root/'data')
        spec=default_spec(self.image);spec.pop('flip_x');spec.pop('flip_y')
        state=store.load();state['profiles']=[{'entries':[{'spec':spec}]}]
        store.save(state);before=store.path.read_bytes()
        loaded=store.load()['profiles'][0]['entries'][0]['spec']
        self.assertFalse(loaded['flip_x']);self.assertFalse(loaded['flip_y'])
        self.assertEqual(before,store.path.read_bytes())

    def test_managed_import_survives_deleted_original_and_cache_changes_size(self):
        store=Store(self.root/'data')
        managed=store.import_image(self.image)
        self.image.unlink()
        spec=default_spec(managed)
        first=render(store,spec,monitor())
        self.assertTrue(first.startswith('file:///'))
        self.assertEqual(first,render(store,spec,monitor()))
        self.assertNotEqual(first,render(store,spec,monitor(size=(60,100))))

    def test_atomic_revision_and_lock(self):
        store=Store(self.root/'data')
        a,b=store.load(),store.load()
        with store.locked():
            store.save(a)
            with self.assertRaises(RuntimeError):
                store.save(b)
            with self.assertRaises(RuntimeError):
                with store.locked():
                    pass
        self.assertEqual(store.load()['revision'],1)

    def test_corruption_is_preserved(self):
        store=Store(self.root/'data')
        atomic_write(store.path,b'no json')
        with self.assertRaises(ValueError):
            store.load()
        self.assertEqual(store.path.read_bytes(),b'no json')

    @patch('plasmapaper.plasma.write_native')
    @patch('plasmapaper.plasma.snapshot',return_value={'activity':'a','entries':[]})
    def test_invalid_second_image_never_writes_plasma(self,snapshot,write):
        store=Store(self.root/'data')
        live=[monitor('a','a'),monitor('b','b')]
        profile={'id':'p','activity':'a','entries':[{'monitor':live[0],'spec':default_spec(self.image)},{'monitor':live[1],'spec':default_spec('/missing/image.png')}]}
        with self.assertRaises(FileNotFoundError):
            apply_profile(store,store.load(),profile,live)
        write.assert_not_called()
        self.assertIsNone(store.load()['active'])

    @patch('plasmapaper.plasma.evaluate')
    def test_path_and_connector_are_json_encoded(self,evaluate):
        path='file:///tmp/quote%22%20test.png'
        write_native('a',[{'connector':'DP-1";throw "bad','image':path}])
        script=evaluate.call_args.args[0]
        self.assertIn('DP-1\\";throw \\"bad',script)
        self.assertIn('currentActivity() !== plan.activity',script)
        self.assertIn('Display layout changed or is mirrored',script)

    def test_bad_zoom_rejected(self):
        spec=default_spec(self.image)
        for value in [0,6,float('nan'),float('inf')]:
            spec['zoom']=value
            with self.assertRaises(ValueError):
                compose(spec,(100,100))


if __name__=='__main__':
    unittest.main()
