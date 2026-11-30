import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from plasmapaper.core import Store
from plasmapaper.desktop import sync_desktop


class DesktopTests(unittest.TestCase):
    def test_desktop_integration_preserves_profiles(self):
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp)
            (home/'.local/bin').mkdir(parents=True)
            (home/'.local/bin/plasmapaper').touch()
            config=home/'config'
            data=home/'data'
            (config/'autostart').mkdir(parents=True)
            (data/'applications').mkdir(parents=True)
            store=Store(data/'plasmapaper')
            state=store.load()
            state['profiles']=[{'id':'example','name':'My profile','entries':[]}]
            store.save(state)
            before=store.path.read_bytes()
            with patch('pathlib.Path.home',return_value=home),patch.dict(os.environ,{'XDG_CONFIG_HOME':str(config),'XDG_DATA_HOME':str(data)}):
                sync_desktop(store,state)
                self.assertTrue((config/'autostart/plasmapaper.desktop').exists())
                launcher=(data/'applications/plasmapaper.desktop').read_text()
                self.assertIn('Name=PlasmaPaper\n',launcher)
                self.assertIn('plasmapaper" --apply "example"',launcher)
                self.assertEqual(before,store.path.read_bytes())
                state['login']=False
                sync_desktop(store,state)
                self.assertFalse((config/'autostart/plasmapaper.desktop').exists())
