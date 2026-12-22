"""Exercise scheduling and request limits without recording, pasting or using Groq."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import main
import preview_settings as prefs


class PreviewLimits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.multiple(prefs, CONFIG_DIR=self.root,
                          PREFERENCES=self.root/'prefs.json', USAGE=self.root/'usage.sqlite'))
        self.post = self.enterContext(patch('requests.post', side_effect=AssertionError('No network')))
        self.app = app = main.hyprwhsprApp.__new__(main.hyprwhsprApp)
        app.config = Mock()
        app.config.get_setting = {'rest_api_provider':'groq', 'transcription_backend':'rest-api'}.get
        app.audio_capture = Mock(sample_rate=16000)
        app._preview_stop = threading.Event()
        app._preview_lock = threading.Lock()
        app._preview_dir = lambda: self.root
        app._write_mic_osd_state = Mock()
        manager = app.whisper_manager = main.WhisperManager.__new__(main.WhisperManager)
        manager.config = app.config
        manager._build_rest_request_config = Mock(return_value=('mock', 5, {}, {}, {}))
        manager._post_rest_transcription = Mock(return_value=([{'word':'ok'}], 200, None))

    def test_defaults_and_saved_override(self):
        self.assertEqual(prefs.load(), prefs.Preferences(True, 2, 0))
        legacy = self.root/'config.json'
        legacy.write_text('{"live_preview_enabled":false,"live_preview_refresh_seconds":10}')
        self.assertEqual(prefs.load(), prefs.Preferences(False, 10, 0))
        saved = prefs.Preferences(True, 30, 45)
        prefs.save(saved)
        self.assertEqual(prefs.load(), saved)
        self.assertIn('false', legacy.read_text())

    def test_off_or_bad_settings_keep_upstream(self):
        upstream = Mock()
        prefs.save(prefs.Preferences(False))
        self.assertIs(self.app._make_live_preview_callback(upstream), upstream)
        prefs.PREFERENCES.write_text('{"seconds":0}')
        self.assertIs(self.app._make_live_preview_callback(upstream), upstream)

    def test_parallel_reservations_and_midnight(self):
        with patch.object(prefs, 'date') as clock:
            clock.today.return_value = date(2026, 1, 1)
            with ThreadPoolExecutor(4) as pool:
                self.assertEqual(sum(pool.map(prefs.reserve, [3]*10)), 3)
            self.assertEqual(prefs.used_today(), 3)
            self.assertTrue(prefs.reserve(0))
            self.assertFalse(prefs.reserve(4))
            clock.today.return_value = date(2026, 1, 2)
            self.assertEqual(prefs.used_today(), 0)
            self.assertTrue(prefs.reserve(1))

    def start(self, seconds, limit):
        prefs.save(prefs.Preferences(True, seconds, limit))
        with patch.object(main.threading, 'Thread') as thread:
            capture = self.app._make_live_preview_callback()
        pending, stop, rate, interval, send, publish = thread.call_args.kwargs['args']
        return capture, pending, stop, send

    def test_slow_cadence_preserves_overlap(self):
        capture, pending, _, _ = self.start(60, 0)
        for second in range(120):
            capture(np.ones(16000, np.float32))
            if second == 58:
                self.assertTrue(pending.empty())
            if second == 59:
                self.assertEqual(pending.get_nowait()[0], 0)
        self.assertEqual(pending.get_nowait()[0], 55)

    def test_only_actual_preview_attempts_count(self):
        _, _, stop, send = self.start(10, 1)
        send(np.zeros(16000), 16000, timed=True)
        self.assertEqual(prefs.used_today(), 0)
        send(np.ones(16000), 16000, timed=True)
        send(np.ones(16000), 16000, timed=True)
        self.assertTrue(stop.is_set())
        self.app.whisper_manager._post_rest_transcription.assert_called_once()
        self.assertIsNone(self.app._make_live_preview_callback())
        self.assertEqual(prefs.used_today(), 1)
        with patch.object(self.app, '_start_rolling_preview') as start:
            prefs.save(prefs.Preferences(True, 15, 2))
            self.app._make_live_preview_callback()
            self.assertEqual(start.call_args.args[-1].seconds, 15)

    def test_exhausted_cap_leaves_final_request_intact(self):
        prefs.save(prefs.Preferences(True, 2, 1))
        self.assertTrue(prefs.reserve(1))
        self.assertIsNone(self.app._make_live_preview_callback())
        manager = self.app.whisper_manager
        manager._log_rest_backend = Mock()
        manager._post_rest_transcription.return_value = ('final words', 200, None)
        self.assertEqual(manager._transcribe_rest(np.ones(16000)), 'final words')
        manager._post_rest_transcription.assert_called_once()
        self.assertEqual(prefs.used_today(), 1)

    def test_429_stops_retries_for_current_recording(self):
        _, _, stop, send = self.start(2, 0)
        post = self.app.whisper_manager._post_rest_transcription
        post.return_value = ('', 429, 'limited')
        send(np.ones(16000), 16000, timed=True)
        self.assertTrue(stop.is_set())
        send(np.ones(16000), 16000, timed=True)
        post.assert_called_once()
        self.assertEqual(prefs.used_today(), 1)
