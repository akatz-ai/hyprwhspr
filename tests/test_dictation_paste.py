"""A surviving dictation service must reconnect to the current Niri session."""
import importlib.util
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'lib/src/text_injector.py'
sys.path.insert(0, str(SOURCE.parent))
spec = importlib.util.spec_from_file_location('dictation_text_injector', SOURCE)
injector = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'pyperclip': SimpleNamespace()}):
    spec.loader.exec_module(injector)


class PasteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {
            'XDG_CONFIG_HOME': str(self.root / '.config'), 'XDG_DATA_HOME': str(self.root / '.local/share'),
            'XDG_RUNTIME_DIR': str(self.root), 'WAYLAND_DISPLAY': 'wayland-1',
            'NIRI_SOCKET': str(self.root / 'niri.wayland-1.100.sock'),
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.obj = injector.TextInjector.__new__(injector.TextInjector)
        self.obj.config_manager = SimpleNamespace(get_setting=lambda key, default=None:
            True if key == 'restore_niri_paste_target' else default)
        self.obj.ydotool_available = True
        self.target = self.root / 'hyprwhspr-paste-target.json'

    def ipc_socket(self, name='niri.wayland-1.200.sock'):
        path = self.root / name
        sock = socket.socket(socket.AF_UNIX)
        sock.bind(str(path))
        self.addCleanup(sock.close)
        return str(path)

    def test_auto_paste_in_waybar_terminal_and_other_targets(self):
        self.ipc_socket()
        self.obj.config_manager = SimpleNamespace(get_setting=lambda key, default=None:
            'auto' if key == 'paste_mode' else default)
        for window, focused, shift in [(None, True, True), (None, False, False),
                                        ({'app_id': 'chatgpt'}, False, False)]:
            with self.subTest(window=window, focused=focused):
                commands = []
                def run(command, **kwargs):
                    commands.append(command)
                    if command[0] == 'niri':
                        return subprocess.CompletedProcess(command, 0, json.dumps(window))
                    if command[0] == '/usr/bin/python3':
                        self.assertTrue(command[1].endswith('waybar_terminal_focus.py'))
                        return subprocess.CompletedProcess(command, 0 if focused else 1)
                    return subprocess.CompletedProcess(command, 0)
                with patch.object(injector.subprocess, 'run', side_effect=run), \
                     patch.object(injector.shutil, 'which', return_value='/usr/bin/wl-copy'), \
                     patch.object(injector.time, 'sleep'):
                    self.assertTrue(self.obj._inject_via_clipboard_and_hotkey('test'))
                keys = [cmd for cmd in commands if cmd[0] == 'ydotool']
                expected = ['42:1', '47:1', '47:0', '42:0'] if shift else ['47:1', '47:0']
                self.assertEqual(keys, [['ydotool', 'key', '29:1', *expected, '29:0']])

    def test_stale_inherited_socket_reconnects_for_focus_and_terminal_detection(self):
        live = self.ipc_socket()
        self.target.write_text(json.dumps({'id': 7, 'app_id': 'kitty'}))
        commands = []
        def run(command, **kwargs):
            self.assertEqual(live, kwargs['env']['NIRI_SOCKET'])
            commands.append(command)
            return subprocess.CompletedProcess(command, 0,
                json.dumps({'id': 7, 'app_id': 'kitty'}), b'')
        with patch.object(injector.subprocess, 'run', side_effect=run):
            self.assertTrue(self.obj._restore_paste_target())
            self.assertTrue(self.obj._is_kitty_protocol_terminal())
        self.assertEqual(['niri', 'msg', 'action', 'focus-window', '--id', '7'], commands[0])
        self.assertEqual(3, len(commands))
        self.assertFalse(self.target.exists())

    def test_saved_session_takes_precedence_over_live_inherited_session(self):
        old = self.ipc_socket('niri.wayland-1.100.sock')
        live = self.ipc_socket()
        self.assertEqual(old, self.obj._get_niri_environment()['NIRI_SOCKET'])
        self.assertEqual(live, self.obj._get_niri_environment(live)['NIRI_SOCKET'])

    def test_missing_socket_variable_and_absolute_display_are_supported(self):
        live = self.ipc_socket()
        os.environ.pop('NIRI_SOCKET')
        os.environ['WAYLAND_DISPLAY'] = str(self.root / 'wayland-1')
        self.assertEqual(live, self.obj._get_niri_environment()['NIRI_SOCKET'])

    def test_other_displays_and_regular_files_are_not_socket_candidates(self):
        self.ipc_socket('niri.wayland-2.300.sock')
        (self.root / 'niri.wayland-1.200.sock').touch()
        self.assertIsNone(self.obj._get_niri_environment())

    def test_ambiguous_session_does_not_focus_or_send_paste(self):
        self.ipc_socket()
        self.ipc_socket('niri.wayland-1.300.sock')
        self.target.write_text(json.dumps({'id': 7}))
        with patch.object(injector.subprocess, 'run') as run:
            self.assertFalse(self.obj._inject_via_clipboard_and_hotkey('saved transcript'))
        self.assertEqual(['wl-copy', 'notify-send'], [call.args[0][0] for call in run.call_args_list])
        self.assertEqual(b'saved transcript', run.call_args_list[0].kwargs['input'])
        self.assertTrue(self.target.exists())

    def test_target_from_ended_session_cannot_reuse_id_in_current_session(self):
        self.ipc_socket()
        self.target.write_text(json.dumps({'id': 7, 'niri_socket': os.environ['NIRI_SOCKET']}))
        with patch.object(injector.subprocess, 'run') as run:
            self.assertFalse(self.obj._restore_paste_target())
        run.assert_not_called()

    def test_closed_target_preserves_clipboard_and_does_not_inject_keys(self):
        live = self.ipc_socket()
        self.target.write_text(json.dumps({'id': 7, 'niri_socket': live}))
        def run(command, **kwargs):
            return subprocess.CompletedProcess(command, 1 if command[0] == 'niri' else 0,
                b'', b'Window not found')
        with patch.object(injector.subprocess, 'run', side_effect=run) as calls:
            self.assertFalse(self.obj._inject_via_clipboard_and_hotkey('saved transcript'))
        self.assertEqual(['niri', 'wl-copy', 'notify-send'],
                         [call.args[0][0] for call in calls.call_args_list])

    def test_invalid_target_is_rejected_without_desktop_commands(self):
        for data in ([], None, {'id': True}, {'id': '7'}):
            with self.subTest(data=data):
                self.target.write_text(json.dumps(data))
                with patch.object(injector.subprocess, 'run') as run:
                    self.assertFalse(self.obj._restore_paste_target())
                run.assert_not_called()

    def test_toggle_saves_session_on_start_and_preserves_target_on_stop(self):
        live = self.ipc_socket()
        os.environ['NIRI_SOCKET'] = live
        credentials = self.root / '.local/share/hyprwhspr/credentials'
        credentials.parent.mkdir(parents=True)
        credentials.write_text(json.dumps({'groq': 'test-placeholder'}))
        config = self.root / '.config/hyprwhspr'
        config.mkdir(parents=True)
        control = config / 'recording_control'
        os.mkfifo(control)
        fd = os.open(control, os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, fd)
        toggle = runpy.run_path(str(SOURCE.parents[2] /
            'bin/hyprwhspr-toggle'))
        def run(command, **kwargs):
            return subprocess.CompletedProcess(command, 0,
                json.dumps({'id': 7, 'app_id': 'kitty'}), '')
        original_open = os.open
        def sandbox_open(path, *args, **kwargs):
            self.assertIn(Path(path), (control, self.target))
            return original_open(path, *args, **kwargs)
        with patch.object(os, 'open', side_effect=sandbox_open), \
             patch.object(Path, 'home', return_value=self.root), \
             patch.object(os, 'access', return_value=True), \
             patch.object(subprocess, 'run', side_effect=run) as calls:
            toggle['main']()
            self.assertEqual(b'start\n', os.read(fd, 100))
            self.assertEqual({'id': 7, 'app_id': 'kitty', 'niri_socket': live},
                             json.loads(self.target.read_text()))
            self.assertEqual(0o600, self.target.stat().st_mode & 0o777)
            original = self.target.read_bytes()
            (config / 'recording_status').write_text('true')
            calls.reset_mock()
            toggle['main']()
            self.assertEqual(b'stop\n', os.read(fd, 100))
            self.assertEqual(original, self.target.read_bytes())
            self.assertEqual(['systemctl'], [call.args[0][0] for call in calls.call_args_list])


if __name__ == '__main__':
    unittest.main()
