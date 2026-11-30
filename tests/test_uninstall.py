import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from plasmapaper.uninstall import remove_data


class UninstallTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.home=Path(self.temp.name)
        self.data=self.home/'data/plasmapaper'
        self.config=self.home/'config'
        self.cache=self.home/'cache/plasmapaper'
        self.logs=self.home/'state/plasmapaper'
        for root in (self.data,self.config,self.cache,self.logs):root.mkdir(parents=True)
        self.image=self.data/'rendered/current wallpaper.png'
        self.image.parent.mkdir()
        self.image.write_bytes(b'wallpaper')
        (self.data/'profiles.json').write_text('{"version":1,"revision":0,"profiles":[],"active":null,"login":false}')
        (self.data/'rendered/unused.png').write_bytes(b'unused')
        (self.data/'originals').mkdir()
        (self.data/'originals/unused.png').write_bytes(b'source')
        (self.cache/'cached.png').write_bytes(b'cache')
        (self.logs/'login.log').write_text('log')
        self.config_file=self.config/'plasma-org.kde.plasma.desktop-appletsrc'
        self.config_file.write_text('[Containments][1][Wallpaper][org.kde.image][General]\nImage='+self.image.as_uri()+'\n')

    def tearDown(self):self.temp.cleanup()

    def remove(self,**kwargs):
        return remove_data(self.data,self.config,self.cache,self.logs,**kwargs)

    def test_removes_data_but_keeps_current_native_image_at_same_path(self):
        retained=self.remove(live_images=[self.image.as_uri()])
        self.assertEqual(retained,[self.image])
        self.assertEqual(self.image.read_bytes(),b'wallpaper')
        self.assertFalse((self.data/'profiles.json').exists())
        self.assertFalse((self.data/'originals').exists())
        self.assertFalse((self.data/'rendered/unused.png').exists())
        self.assertFalse(self.cache.exists())
        self.assertFalse(self.logs.exists())

    def test_offline_config_preserves_wallpaper_without_live_kde(self):
        with patch('plasmapaper.plasma.evaluate',side_effect=RuntimeError('offline')):
            self.remove()
        self.assertTrue(self.image.exists())
        self.assertFalse((self.data/'profiles.json').exists())

    def test_unknown_desktop_keeps_images_conservatively(self):
        self.config_file.unlink()
        with patch('plasmapaper.plasma.evaluate',side_effect=RuntimeError('offline')):
            self.remove()
        self.assertTrue(self.image.exists())
        self.assertTrue((self.data/'originals/unused.png').exists())
        self.assertFalse((self.data/'profiles.json').exists())

    def test_installer_prompt_choices_do_not_require_flags(self):
        script=Path(__file__).resolve().parents[1]/'uninstall.sh'
        runtime=self.home/'.local/lib/plasmapaper'
        runtime.mkdir(parents=True)
        (runtime/'app').touch()
        env={**os.environ,'HOME':str(self.home),'XDG_DATA_HOME':str(self.home/'data'),
             'XDG_CONFIG_HOME':str(self.config),'XDG_CACHE_HOME':str(self.home/'cache'),
             'XDG_STATE_HOME':str(self.home/'state'),'DBUS_SESSION_BUS_ADDRESS':'unix:path=/nonexistent'}
        cancelled=subprocess.run([str(script)],input='3\n',env=env,capture_output=True,text=True)
        self.assertEqual(cancelled.returncode,0)
        self.assertTrue(runtime.exists())
        self.assertTrue((self.data/'profiles.json').exists())
        removed=subprocess.run([str(script)],input='2\n',env=env,capture_output=True,text=True)
        self.assertEqual(removed.returncode,0,removed.stderr)
        self.assertIn('Choose [1]',removed.stdout)
        self.assertTrue(self.image.exists())
        self.assertFalse((self.data/'profiles.json').exists())
        self.assertFalse(runtime.exists())

    def test_default_choice_keeps_data(self):
        script=Path(__file__).resolve().parents[1]/'uninstall.sh'
        env={**os.environ,'HOME':str(self.home),'XDG_DATA_HOME':str(self.home/'data'),
             'XDG_CONFIG_HOME':str(self.config)}
        result=subprocess.run([str(script)],input='\n',env=env,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue((self.data/'profiles.json').exists())
        self.assertTrue(self.image.exists())
