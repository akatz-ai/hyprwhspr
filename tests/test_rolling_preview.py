"""Offline checks for rolling dictation and History recovery."""
import os
from pathlib import Path
import queue
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'lib/src'))
from rolling_preview import merge, windows


class RollingPreview(unittest.TestCase):
    def test_backlog_keeps_only_latest_twenty_seconds(self):
        pending = queue.Queue(maxsize=1)
        capture = windows(10, 20, 2, pending)
        for i in range(24):
            capture(np.arange(i * 10, i * 10 + 10))
            if i == 0:
                self.assertTrue(pending.empty())
            if i == 1:
                self.assertEqual(pending.get()[0], 0)
        offset, frames = pending.get_nowait()
        self.assertEqual(offset, 4)
        np.testing.assert_array_equal(np.concatenate(frames), np.arange(40, 240))

    def test_revision_and_overlap(self):
        old = [(0.3, 'Can'), (1.9, 'we'), (2.6, 'go.')]
        fresh = [dict(start=0, end=.1, word='e'), dict(start=.4, end=.8, word='go'),
                 dict(start=1, end=1.4, word='now?')]
        revised = merge(old, 2, 20, fresh)
        self.assertEqual([w for _, w in revised], ['Can', 'we', 'go', 'now?'])
        self.assertIs(merge(revised, 2, 20, []), revised)
        self.assertIs(merge(revised, 2, 20, fresh[:1]), revised)

    def test_draft_can_be_recovered_without_metadata(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_DATA_HOME=tmp):
            menu = runpy.run_path(str(ROOT / 'bin/hyprwhspr-history-menu'))
            rid = '20261214-211000-000'
            directory = menu['PREVIEW_CHUNKS_DIR'] / rid
            directory.mkdir(parents=True)
            draft = directory / 'draft.txt'
            draft.write_text('First draft')
            (directory / '.draft.txt.tmp').write_text('interrupted')
            record, = menu['transcript_records']()
            self.assertEqual(record['status'], 'draft')
            self.assertEqual(record['text'], 'First draft')
            draft.write_text('New draft')
            self.assertEqual(menu['current_text'](record), 'New draft')
            menu['FAILURES_DIR'].mkdir()
            (menu['FAILURES_DIR'] / (rid + '.json')).write_text('{"status":"failed"}')
            self.assertEqual(menu['transcript_records']()[0]['text'], 'New draft')
            menu['TRANSCRIPTS_DIR'].mkdir()
            (menu['TRANSCRIPTS_DIR'] / (rid + '.txt')).write_text('Final')
            row, = menu['transcript_records']()
            self.assertEqual(row['status'], 'success')
            self.assertEqual(menu['current_text'](record), 'Final')


if __name__ == '__main__':
    unittest.main()
