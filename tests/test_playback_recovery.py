import subprocess
import unittest
from unittest.mock import patch
from plasmapaper import plasma


class PlaybackRecoveryTests(unittest.TestCase):
    def test_timeout_has_its_own_type(self):
        with patch.object(plasma,'find_qdbus',return_value='qdbus'),patch.object(plasma.subprocess,'run',side_effect=subprocess.TimeoutExpired('qdbus',15)):
            with self.assertRaises(plasma.PlasmaTimeoutError):plasma.evaluate('')

    def test_apply_retries_once_after_recovery(self):
        with patch.object(plasma,'_apply_wallpapers',side_effect=[plasma.PlasmaTimeoutError(),(['display'],[])]) as apply,patch.object(plasma.engine,'installed',return_value=True),patch.object(plasma,'recover_playback') as recover:
            self.assertEqual(plasma.apply_wallpapers('store','profile','live'),(['display'],[]))
            self.assertEqual(apply.call_count,2);recover.assert_called_once()

    def test_second_timeout_does_not_restart_again(self):
        with patch.object(plasma,'_apply_wallpapers',side_effect=plasma.PlasmaTimeoutError()) as apply,patch.object(plasma.engine,'installed',return_value=True),patch.object(plasma,'recover_playback') as recover:
            with self.assertRaises(plasma.PlasmaTimeoutError):plasma.apply_wallpapers(None,None,None)
            self.assertEqual(apply.call_count,2);recover.assert_called_once()

    def test_validation_failure_does_not_restart_desktop(self):
        with patch.object(plasma,'_apply_wallpapers',side_effect=ValueError('Invalid image')),patch.object(plasma,'recover_playback') as recover:
            with self.assertRaises(ValueError):plasma.apply_wallpapers(None,None,None)
            recover.assert_not_called()

    def test_slow_request_that_recovers_does_not_restart(self):
        with patch.object(plasma,'evaluate',return_value=True),patch.object(plasma.subprocess,'run') as run:
            plasma.recover_playback();run.assert_not_called()

    def test_restart_that_finishes_normally_is_not_killed(self):
        pids=iter(['123','456','456','456'])
        def run(args,**kwargs):
            return subprocess.CompletedProcess(args,0,stdout=next(pids) if 'show' in args else '')
        with patch.object(plasma,'evaluate',side_effect=[plasma.PlasmaTimeoutError(),True]),patch.object(plasma.subprocess,'run',side_effect=run) as commands,patch.object(plasma.os,'kill') as kill:
            plasma.recover_playback();kill.assert_not_called()
            self.assertTrue(any('restart' in c.args[0] for c in commands.call_args_list))

    def test_stuck_shutdown_kills_only_original_process(self):
        pids=iter(['123','123','123','456'])
        def run(args,**kwargs):
            return subprocess.CompletedProcess(args,0,stdout=next(pids) if 'show' in args else '')
        with patch.object(plasma,'evaluate',side_effect=[plasma.PlasmaTimeoutError(),True]),patch.object(plasma.subprocess,'run',side_effect=run),patch.object(plasma.os,'kill') as kill,patch.object(plasma.time,'monotonic',side_effect=[0,0,6,7,7]),patch.object(plasma.time,'sleep'):
            plasma.recover_playback();kill.assert_called_once_with(123,plasma.signal.SIGKILL)

    def test_missing_service_is_not_started_or_killed(self):
        with patch.object(plasma,'evaluate',side_effect=plasma.PlasmaTimeoutError()),patch.object(plasma.subprocess,'run',return_value=subprocess.CompletedProcess([],0,stdout='0')) as run,patch.object(plasma.os,'kill') as kill:
            with self.assertRaises(RuntimeError):plasma.recover_playback()
            self.assertEqual(run.call_count,1);kill.assert_not_called()
