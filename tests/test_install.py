"""Offline tests for a fresh user install. Never contact systemd or Groq."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Installation(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.home = Path(sandbox.name)
        self.env = dict(HOME=str(self.home), PATH='/usr/bin:/bin',
                        XDG_RUNTIME_DIR=str(self.home), PYTHONDONTWRITEBYTECODE='1')
        self.commands = self.home / '.local/bin'

    def install(self, *args):
        subprocess.run([sys.executable, ROOT/'install.py', '--files-only', *args],
                       env=self.env, check=True, capture_output=True)

    def test_install_update_remove(self):
        self.install()
        command = self.commands/'hyprwhspr-history-menu'
        result = subprocess.check_output([command,'status'], env=self.env)
        self.assertIn('0 saved',json.loads(result)['tooltip'])
        self.assertTrue((self.home/'.config/systemd/user/hyprwhspr.service').is_file())
        setup = self.commands/'hyprwhspr-groq-setup'
        check = """
import runpy, sys
from unittest.mock import patch
with patch('getpass.getpass',return_value='offline-placeholder'), patch('requests.get') as request:
    request.return_value.status_code = 200
    runpy.run_path(sys.argv[1],run_name='__main__')
    assert request.call_count == 1
"""
        subprocess.run([sys.executable,'-c',check,setup],env=self.env,check=True,capture_output=True)
        key = self.home/'.local/share/hyprwhspr/credentials'
        self.assertEqual(key.stat().st_mode & 0o777, 0o600)
        settings = self.home/'.config/hyprwhspr/config.json'
        self.assertNotIn('offline-placeholder',settings.read_text())
        self.assertEqual(json.loads(settings.read_text())['live_preview_refresh_seconds'],2)
        self.install()
        self.install('--uninstall')
        self.assertFalse(command.is_symlink())
        self.assertTrue(key.is_file() and settings.is_file())

    def test_unmanaged_launcher_is_preserved(self):
        self.commands.mkdir(parents=True)
        existing = self.commands/'hyprwhspr'
        existing.write_text('existing')
        with self.assertRaises(subprocess.CalledProcessError):
            self.install()
        self.assertEqual(existing.read_text(),'existing')
