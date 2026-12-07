import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageChops
from plasmapaper.core import Store, default_spec
from plasmapaper import profile_previews


class ProfilePreviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.store=Store(self.root/'data')
        image=self.root/'image.png';Image.new('RGB',(800,600),'red').save(image)
        self.entry={'monitor':{'pixels':[800,600]},'spec':default_spec(image)}
        self.state=self.store.load();self.state['profiles']=[{'id':'profile-1','name':'Desktop','entries':[self.entry]}]

    def test_export_matches_card_and_stays_available_without_cache(self):
        card=profile_previews.thumbnail(self.entry)
        folder=profile_previews.rebuild(self.store,self.state)
        path=folder/'profile-1.png'
        self.assertFalse((folder/'index.json').exists())
        with Image.open(path) as actual:
            self.assertEqual(actual.size,(256,144))
            self.assertIsNone(ImageChops.difference(card,actual.convert('RGB')).getbbox())
        modified=path.stat().st_mtime_ns
        profile_previews.rebuild(self.store,self.state)
        self.assertEqual(path.stat().st_mtime_ns,modified)
        Image.new('RGB',(256,144),'blue').save(self.root/'new.png')
        with Image.open(self.root/'new.png') as image:
            profile_previews.publish(self.store,self.state,{'profile-1':image})
        self.assertTrue(path.is_file())
        self.state['profiles'][0]['name']='Renamed'
        profile_previews.publish(self.store,self.state)
        self.assertTrue(path.is_file())
        self.state['profiles']=[];profile_previews.publish(self.store,self.state)
        self.assertFalse(path.exists())

    def test_engine_frame_and_safe_names(self):
        self.state['profiles'][0]['id']='../../outside'
        frame=self.root/'frame.png';Image.new('RGB',(800,600),'green').save(frame)
        self.entry['spec']['engine']={'folder':'wallpaper'}
        with patch('plasmapaper.profile_previews.engine_preview.preview_spec',return_value={**self.entry['spec'],'image':str(frame)}) as preview:
            folder=profile_previews.rebuild(self.store,self.state)
            self.assertTrue(preview.call_args.kwargs['generate'])
        path=next(folder.glob('*.png'))
        self.assertEqual(path.parent,self.store.root/'previews')
        with Image.open(path) as image:self.assertEqual(image.getpixel((0,0)),(0,128,0))

    def test_one_time_mode_does_not_export(self):
        self.store.once=True
        self.assertIsNone(profile_previews.publish(self.store,self.state))
        self.assertFalse((self.store.root/'previews').exists())
