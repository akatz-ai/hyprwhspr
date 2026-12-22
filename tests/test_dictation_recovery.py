"""Disconnects and process restarts must not strand the dictation toggle."""
import ast
import importlib.util
from datetime import datetime
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from typing import Optional
import unittest
from unittest.mock import Mock, patch
import wave
import numpy as np

SOURCE=Path(__file__).resolve().parents[1]/'lib/main.py'
sys.path.insert(0,str(SOURCE.parent/'src'))
import audio_capture as audio_module

def methods(source, names, namespace):
    tree=ast.parse(source.read_text())
    original=next(node for node in tree.body if isinstance(node,ast.ClassDef))
    cls=ast.ClassDef(name='Controller',bases=[],keywords=[],decorator_list=[],
                    body=[node for node in original.body if isinstance(node,ast.FunctionDef) and node.name in names])
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])),str(source),'exec'),namespace)
    return namespace['Controller']()

def controller(directory):
    # Isolate controller methods from model/API/desktop initialization.
    names={'run','_write_recording_status','_on_audio_device_removed',
           '_cancel_recording_muted','_recording_control_listener',
           '_pause_recording_for_device_change','_resume_interrupted_recording',
           '_checkpoint_recording_audio','_stop_recording'}
    names.add('_maintain_recording')
    names.update({'_start_recording','_wait_for_microphone'})
    namespace={'time':time,'os':os,'threading':threading,'subprocess':subprocess,
               'normalize_backend':lambda value:value,
               'RECORDING_STATUS_FILE':directory/'status',
               'RECORDING_CONTROL_FILE':directory/'control'}
    obj=methods(SOURCE,names,namespace)
    obj.config=SimpleNamespace(get_setting=lambda *args:None)
    obj.audio_capture=Mock()
    obj.whisper_manager=methods(SOURCE.parent/'src/whisper_manager.py',
        {'_atomic_write_bytes','_atomic_write_text','_write_latest_symlink','_save_recording_history',
         '_numpy_to_wav_bytes','_history_enabled','_history_iso_timestamp'},
        {'np':np,'wave':wave,'BytesIO':BytesIO,'datetime':datetime,'Path':Path,
         'os':os,'json':json,'Optional':Optional,'RECORDINGS_DIR':directory/'recordings',
         'normalize_backend':lambda value:value})
    obj.whisper_manager.config=SimpleNamespace(get_setting=lambda key,default=None:default)
    obj.audio_manager=Mock()
    obj.is_recording=False
    obj._hotplug_lock=threading.Lock()
    obj._mic_state_lock=threading.Lock()
    obj._last_hotplug_remove_time=-100
    obj._recording_control_stop=threading.Event()
    obj._recording_lock=threading.Lock();obj._checkpoint_lock=threading.Lock()
    obj._preview_lock=threading.Lock();obj._preview_chunks=[]
    obj._recording_paused=False;obj._recording_source='yeti'
    obj._recording_starting=False
    obj._last_audio_checkpoint=0;obj._last_recording_retry=0
    obj._current_recording_id='test-dictation'
    obj._new_recording_id=Mock(return_value='test-dictation')
    obj._make_live_preview_callback=Mock(return_value=None)
    obj.recovery_attempted=threading.Event()
    obj._background_recovery_needed=threading.Event()
    obj._clear_zero_volume_signal=Mock()
    obj.whisper_manager.get_realtime_streaming_callback=Mock(return_value=None)
    obj._current_input_source=Mock(return_value='yeti')
    obj._is_zero_volume=Mock(return_value=False)
    obj._read_mic_osd_text=Mock(return_value='')
    for name in ('_stop_live_preview','_hide_mic_osd','_stop_audio_level_monitoring',
                 '_start_audio_level_monitoring','_clear_zero_volume_signal',
                 '_show_mic_osd','_notify_user','_notify_zero_volume','_write_mic_osd_state','_process_audio'):
        setattr(obj,name,Mock())
    return obj

class FakeStream:
    streams=[]
    def __init__(self,callback,**kwargs):
        self.callback=callback
        self.value=0.25 if not self.streams else -0.25
        self.streams.append(self)
    def start(self):
        for _ in range(2):
            self.callback(np.full((512,1),self.value,dtype=np.float32),512,None,None)
    def stop(self):pass
    def close(self):pass

def fake_audio():
    FakeStream.streams=[]
    device={'name':'pulse','max_input_channels':2}
    sound=SimpleNamespace(default=SimpleNamespace(device=[0,0]),
        query_devices=lambda device=None,kind=None: [{'name':'pulse','max_input_channels':2}] if device is None else {'name':'pulse','max_input_channels':2},
        InputStream=FakeStream)
    config=SimpleNamespace(get_setting=lambda key,default=None:True if key=='follow_system_default_input' else default)
    return patch.object(audio_module,'sd',sound),config

def start(capture,preserve=False):
    assert capture.start_recording(preserve_audio=preserve)
    deadline=time.monotonic()+2
    while capture.frames_since_start==0 and time.monotonic()<deadline:time.sleep(0.01)
    assert capture.frames_since_start>0

class RecoveryTests(unittest.TestCase):
    def test_real_samples_restore_stationary_bars_and_original_gain(self):
        sys.path.insert(0,str(SOURCE.parent))
        from mic_osd.visualizations.waveform import WaveformVisualization
        viz=WaveformVisualization()
        samples=np.zeros(384,dtype=np.float32)
        samples[12*10:12*11]=.1
        viz.update(1.0,samples)
        self.assertAlmostEqual(.2,viz.bar_heights[10],places=6)
        self.assertEqual(10,np.argmax(viz.bar_heights))
        self.assertEqual(1,np.count_nonzero(viz.bar_heights))
        for _ in range(10):viz.update(0,None)
        self.assertEqual(10,np.argmax(viz.bar_heights))
        self.assertLess(viz.bar_heights.max(),.04)

    def test_overlay_receives_unscaled_capture_and_rejects_stale_samples(self):
        sys.path.insert(0,str(SOURCE.parent))
        from mic_osd.audio import RecorderLevelMonitor
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);sound,config=fake_audio()
            with sound:
                capture=audio_module.AudioCapture(config_manager=config)
                start(capture)
                samples=capture.get_visualization_samples()
                self.assertEqual(384,len(samples))
                np.testing.assert_array_equal(samples,np.full(384,.25))
                (root/'status').write_text('true');(root/'samples').write_bytes(samples.astype('<f4').tobytes())
                monitor=RecorderLevelMonitor(root/'level',root/'status',root/'samples')
                monitor.start()
                np.testing.assert_array_equal(samples,monitor.get_samples())
                os.utime(root/'samples',(time.time()-1,time.time()-1))
                self.assertIsNone(monitor.get_samples())
                capture.stop_recording()
                self.assertEqual(0,len(capture.get_visualization_samples()))

    def test_visible_overlay_restarts_monitoring_after_previous_transcript(self):
        obj=methods(SOURCE.parent/'mic_osd/main.py',{'_update'}, {})
        obj.audio_monitor=Mock(running=False)
        obj.audio_monitor.get_level.return_value=.2
        obj.audio_monitor.get_samples.return_value=None
        obj.window=Mock();obj.visible=True
        obj._read_transcript_state=Mock(return_value=('recording',''))
        obj._update()
        obj.audio_monitor.start.assert_called_once()
        obj.window.update.assert_called_once_with(.2,None,'','recording')

    def test_muted_audio_does_not_restart_capture(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            ticks=[]
            def tick(_):
                ticks.append(1)
                self.assertTrue((root/'samples').exists())
                if len(ticks)==15:obj.is_recording=False
            obj=methods(SOURCE,{'_start_audio_level_monitoring'},
                        {'threading':threading,'time':SimpleNamespace(sleep=tick),'os':os,
                         'AUDIO_LEVEL_FILE':root/'level','AUDIO_SAMPLES_FILE':root/'samples'})
            obj.audio_level_thread=None;obj.is_recording=True;obj._recording_paused=False
            obj.config=SimpleNamespace(get_setting=lambda key,default=None:True)
            obj.audio_capture=SimpleNamespace(current_level=0.,get_audio_level=lambda:0.,
                                              get_visualization_samples=lambda:np.zeros(384,dtype=np.float32))
            obj._cancel_recording_muted=Mock()
            obj._start_audio_level_monitoring()
            obj.audio_level_thread.join(timeout=2)
            self.assertEqual(15,len(ticks))
            obj._cancel_recording_muted.assert_not_called()

    def test_replug_switches_from_fallback_to_current_default_and_keeps_audio(self):
        with tempfile.TemporaryDirectory() as temp:
            obj=controller(Path(temp));sound,config=fake_audio()
            obj.config=config
            with sound:
                obj.audio_capture=audio_module.AudioCapture(config_manager=config)
                start(obj.audio_capture);obj.is_recording=True
                obj._recording_source='headset'
                obj._pause_recording_for_device_change()
                self.assertTrue(obj._resume_interrupted_recording())
                self.assertEqual('yeti',obj._recording_source)
                self.assertEqual('yeti',obj.audio_capture.input_source)
                obj._stop_recording()
                self.assertEqual(2048,len(obj._process_audio.call_args.args[0]))

    def test_native_capture_reaps_dead_client_and_preserves_both_segments(self):
        config=SimpleNamespace(get_setting=lambda key,default=None:
                               'parec' if key=='audio_capture_backend' else default)
        real_popen=subprocess.Popen
        children=[]
        def child(command,**kwargs):
            self.assertIn('--device=yeti',command)
            process=real_popen([sys.executable,'-c',
                'import os,struct,time; os.write(1,struct.pack("<1024f",*([0.25]*1024))); time.sleep(30)'],**kwargs)
            children.append(process)
            return process
        with patch.object(audio_module.subprocess,'Popen',side_effect=child), \
             patch.object(audio_module.sd,'InputStream') as portaudio:
            capture=audio_module.AudioCapture(config_manager=config)
            capture.input_source='yeti'
            try:
                start(capture)
                children[0].terminate()
                deadline=time.monotonic()+2
                while capture.is_recording and time.monotonic()<deadline:time.sleep(0.01)
                self.assertFalse(capture.is_recording)
                self.assertEqual(1024,len(capture.snapshot_audio()))
                self.assertTrue(capture.recover_audio_capture('test_disconnect'))
                start(capture,preserve=True)
                data=capture.stop_recording()
                self.assertEqual(2048,len(data))
                np.testing.assert_array_equal(data,np.full(2048,0.25))
                self.assertTrue(all(p.poll() is not None for p in children))
                portaudio.assert_not_called()
            finally:
                capture.stop_recording()

    def test_overlay_uses_recorder_level_and_rejects_stale_levels(self):
        source=SOURCE.parent/'mic_osd/audio.py'
        spec=importlib.util.spec_from_file_location('recorder_overlay_audio',source)
        overlay=importlib.util.module_from_spec(spec);spec.loader.exec_module(overlay)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);level=root/'level';status=root/'status'
            status.write_text('true');level.write_text('0.7')
            monitor=overlay.RecorderLevelMonitor(level,status)
            with patch.object(overlay.sd,'InputStream') as unrelated_mic:
                monitor.start()
                self.assertEqual(0.7,monitor.get_level())
                unrelated_mic.assert_not_called()
            level.write_text('0')
            self.assertEqual(0,monitor.get_level())
            level.write_text('0.7');os.utime(level,(time.time()-3,time.time()-3))
            self.assertEqual(0,monitor.get_level())
            level.write_text('0.7');status.unlink()
            self.assertEqual(0,monitor.get_level())

    def test_no_samples_at_start_waits_without_closing_recording(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);obj=controller(root);sound,config=fake_audio()
            class SilentStream(FakeStream):
                def start(self):pass
            with sound:
                with patch.object(audio_module.sd,'InputStream',SilentStream):
                    obj.audio_capture=audio_module.AudioCapture(config_manager=config)
                    obj._start_recording()
                    self.assertTrue(obj.is_recording)
                    self.assertTrue(obj._recording_paused)
                    self.assertEqual('true',(root/'status').read_text())
                    obj._show_mic_osd.assert_called_once()
                    obj._stop_recording()
                    self.assertFalse(obj.is_recording)
                    obj._process_audio.assert_not_called()

    def test_unstable_start_waits_and_keeps_partial_audio(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);obj=controller(root);sound,config=fake_audio()
            class OneCallbackStream(FakeStream):
                def start(self):
                    self.callback(np.full((1024,1),self.value,dtype=np.float32),1024,None,None)
            with sound, patch.object(audio_module.sd,'InputStream',OneCallbackStream):
                obj.audio_capture=audio_module.AudioCapture(config_manager=config)
                obj._start_recording()
                self.assertTrue(obj.is_recording)
                self.assertTrue(obj._recording_paused)
                self.assertFalse(obj._recording_starting)
                self.assertEqual('true',(root/'status').read_text())
                obj._hide_mic_osd.assert_not_called()
                self.assertTrue((root/'recordings/test-dictation.wav').exists())
                obj._stop_recording()
                self.assertEqual(1024,len(obj._process_audio.call_args.args[0]))

    def test_periodic_backup_and_silence_preserve_dictation(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);obj=controller(root);sound,config=fake_audio()
            with sound:
                obj.audio_capture=audio_module.AudioCapture(config_manager=config)
                start(obj.audio_capture);obj.is_recording=True;obj._write_recording_status(True)
                obj._maintain_recording()
                self.assertTrue(obj.audio_capture.is_recording)
                self.assertTrue((root/'recordings/test-dictation.wav').exists())
                obj._cancel_recording_muted()
                self.assertTrue(obj.is_recording)
                self.assertEqual('true',(root/'status').read_text())
                obj._stop_recording()
                self.assertEqual(1024,len(obj._process_audio.call_args.args[0]))

    def test_disconnect_backups_resume_and_transcribe_both_segments(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);obj=controller(root)
            sound,config=fake_audio()
            with sound:
                obj.audio_capture=audio_module.AudioCapture(config_manager=config)
                start(obj.audio_capture)
                obj.is_recording=True;obj._write_recording_status(True)
                obj._on_audio_device_removed({'ID_MODEL':'Blue_Microphones'})
                self.assertTrue(obj.is_recording)
                self.assertTrue(obj._recording_paused)
                self.assertEqual('true',(root/'status').read_text())
                backup=root/'recordings/test-dictation.wav'
                with wave.open(str(backup),'rb') as saved:self.assertEqual(1024,saved.getnframes())
                self.assertEqual(0o600,backup.stat().st_mode & 0o777)
                self.assertTrue((root/'recordings/test-dictation.json').exists())
                obj._stop_live_preview.assert_not_called()
                obj._hide_mic_osd.assert_not_called()
                self.assertTrue(obj.audio_capture.recover_audio_capture('hotplug_test'))
                self.assertTrue(obj._resume_interrupted_recording())
                self.assertIn('Listening',obj._write_mic_osd_state.call_args.args[1])
                # A delayed callback from a dead USB stream must not corrupt resumed audio.
                FakeStream.streams[0].callback(np.ones((1024,1),dtype=np.float32),1024,None,None)
                obj._stop_recording()
                obj._process_audio.assert_called_once()
                received=obj._process_audio.call_args.args[0]
                np.testing.assert_array_equal(received,np.r_[np.full(1024,0.25),np.full(1024,-0.25)])
                with wave.open(str(backup),'rb') as saved:self.assertEqual(2048,saved.getnframes())
            self.assertFalse(obj.is_recording)
            self.assertFalse((root/'status').exists())

    def test_stop_while_disconnected_transcribes_captured_audio(self):
        with tempfile.TemporaryDirectory() as temp:
            obj=controller(Path(temp));sound,config=fake_audio()
            with sound:
                obj.audio_capture=audio_module.AudioCapture(config_manager=config)
                start(obj.audio_capture);obj.is_recording=True
                obj._pause_recording_for_device_change()
                obj._current_input_source.return_value='headset'
                self.assertFalse(obj._resume_interrupted_recording())
                obj._stop_recording()
                self.assertEqual(1024,len(obj._process_audio.call_args.args[0]))
                self.assertFalse(obj._resume_interrupted_recording())

    def test_backup_failure_does_not_block_transcription(self):
        with tempfile.TemporaryDirectory() as temp:
            obj=controller(Path(temp));sound,config=fake_audio()
            with sound:
                obj.audio_capture=audio_module.AudioCapture(config_manager=config)
                start(obj.audio_capture);obj.is_recording=True
                obj._checkpoint_recording_audio=Mock(side_effect=OSError('disk unavailable'))
                obj._pause_recording_for_device_change()
                obj._stop_recording()
                self.assertEqual(1024,len(obj._process_audio.call_args.args[0]))

    def test_startup_removes_previous_process_recording_flag(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);obj=controller(root)
            (root/'status').write_text('true')
            obj.audio_capture.is_available.return_value=False
            self.assertFalse(obj.run())
            self.assertFalse((root/'status').exists())

    def test_idle_fifo_stop_repairs_stale_flag(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);obj=controller(root)
            (root/'status').write_text('true');os.mkfifo(root/'control')
            worker=threading.Thread(target=obj._recording_control_listener,daemon=True)
            worker.start()
            try:
                with (root/'control').open('w') as output:output.write('stop\n')
                deadline=time.monotonic()+2
                while (root/'status').exists() and time.monotonic()<deadline:time.sleep(0.01)
                self.assertFalse((root/'status').exists())
            finally:
                obj._recording_control_stop.set()
                # Release a listener that already blocked on its next FIFO open.
                fd=os.open(root/'control',os.O_RDWR|os.O_NONBLOCK)
                try:os.write(fd,b'\n')
                finally:os.close(fd)
                worker.join(timeout=2)
            self.assertFalse(worker.is_alive())

if __name__=='__main__':unittest.main()
