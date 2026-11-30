import unittest
from unittest.mock import patch
from plasmapaper.plasma import find_qdbus,evaluate


class InstallTests(unittest.TestCase):
    def find(self,available):
        with patch('plasmapaper.plasma.QLibraryInfo.path',return_value='/opt/qt6/bin'),patch('plasmapaper.plasma.shutil.which',side_effect=lambda name:available.get(name)):
            return find_qdbus()

    def test_qt_binary_directory(self):
        self.assertEqual(self.find({'/opt/qt6/bin/qdbus':'/opt/qt6/bin/qdbus'}),'/opt/qt6/bin/qdbus')

    def test_distribution_names(self):
        for name in ('qdbus6','qdbus-qt6','qdbus'):
            self.assertEqual(self.find({name:'/usr/bin/'+name}),'/usr/bin/'+name)

    def test_missing_tool_has_distribution_neutral_message(self):
        with patch('plasmapaper.plasma.find_qdbus',return_value=None):
            with self.assertRaisesRegex(RuntimeError,"distribution's package manager"):
                evaluate('')

    def test_github_bootstrap_installs_without_a_checkout(self):
        import os,subprocess,tarfile,tempfile
        from pathlib import Path
        source=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            archive=root/'source.tar.gz'
            with tarfile.open(archive,'w:gz') as tar:
                for name in ('install.sh','uninstall.sh','plasmapaper'):
                    tar.add(source/name,arcname='plasmapaper-main/'+name,filter=lambda info:None if '__pycache__' in info.name else info)
            mock_bin=root/'bin'
            mock_bin.mkdir()
            curl=mock_bin/'curl'
            curl.write_text('#!/bin/sh\nwhile [ "$#" -gt 0 ]; do if [ "$1" = -o ]; then cp "$PLASMAPAPER_TEST_ARCHIVE" "$2"; exit 0; fi; shift; done; exit 1\n')
            curl.chmod(0o755)
            home=root/'home'
            home.mkdir()
            env={**os.environ,'HOME':str(home),'PATH':str(mock_bin)+':'+os.environ['PATH'],
                 'XDG_DATA_HOME':str(home/'data'),'XDG_CONFIG_HOME':str(home/'config'),
                 'PLASMAPAPER_TEST_ARCHIVE':str(archive)}
            result=subprocess.run(['sh'],input=(source/'install.sh').read_text(),cwd=home,env=env,text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertTrue((home/'.local/bin/plasmapaper').is_file())
            self.assertTrue((home/'.local/bin/plasmapaper-uninstall').is_file())
            self.assertTrue((home/'.local/lib/plasmapaper/plasmapaper/gui.py').is_file())
            listed=subprocess.run([str(home/'.local/bin/plasmapaper'),'--list'],env=env,text=True,capture_output=True)
            self.assertEqual(listed.returncode,0,listed.stderr)
            cancelled=subprocess.run([str(home/'.local/bin/plasmapaper-uninstall')],input='3\n',env=env,text=True,capture_output=True)
            self.assertEqual(cancelled.returncode,0,cancelled.stderr)
            self.assertTrue((home/'.local/bin/plasmapaper').exists())
