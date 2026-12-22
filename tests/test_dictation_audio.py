"""Default-microphone routing must survive device enumeration changes."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[1]/'lib/src/audio_capture.py'
sys.path.insert(0,str(SOURCE.parent))
spec=importlib.util.spec_from_file_location('dictation_audio_capture',SOURCE)
audio=importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'sounddevice':SimpleNamespace(),
                              'numpy':SimpleNamespace(float32=float,ndarray=object)}):
    spec.loader.exec_module(audio)

class DefaultMicTests(unittest.TestCase):
    def test_each_recording_uses_pulse_even_when_device_indices_change(self):
        devices=[{'name':'built-in','max_input_channels':1},
                 {'name':'pulse','max_input_channels':32}]
        def query(device=None,kind=None):
            return devices if device is None else devices[device]
        fake=SimpleNamespace(default=SimpleNamespace(device=[0,0]),query_devices=query)
        config=SimpleNamespace(get_setting=lambda key,default=None:
                               True if key=='follow_system_default_input' else default)
        with patch.object(audio,'sd',fake), patch.object(audio.threading,'Thread'):
            capture=audio.AudioCapture(config_manager=config)
            self.assertEqual(1,capture.device_id)
            self.assertTrue(capture.start_recording())
            capture.is_recording=False
            capture._cleanup_complete.set()
            devices.insert(0,{'name':'headset','max_input_channels':1})
            self.assertTrue(capture.start_recording())
            self.assertEqual(2,capture.device_id)
            self.assertEqual('pulse',capture.device_info['name'])
            self.assertIsNone(capture.preferred_device_id)
            capture.is_recording=False
            capture.record_thread=None
            capture._cleanup_complete.set()

    def test_missing_pulse_does_not_silently_select_physical_microphone(self):
        fake=SimpleNamespace(default=SimpleNamespace(device=[0,0]),
                             query_devices=lambda: [{'name':'built-in','max_input_channels':1}])
        config=SimpleNamespace(get_setting=lambda key,default=None:
                               True if key=='follow_system_default_input' else default)
        with patch.object(audio,'sd',fake):
            capture=audio.AudioCapture(config_manager=config)
            self.assertIsNone(capture.device_id)
            self.assertFalse(capture.is_available())

if __name__=='__main__':
    unittest.main()
