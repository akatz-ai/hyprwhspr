"""Groq preview preferences and local request accounting. No audio or text here."""
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import date
import json
import os
from pathlib import Path
import sqlite3
import tempfile

if __package__:
    from .paths import CONFIG_DIR, DATA_DIR
else:
    from paths import CONFIG_DIR, DATA_DIR

PREFERENCES = CONFIG_DIR / 'groq-previews.json'
USAGE = DATA_DIR / 'preview-usage.sqlite'
STORAGE_ERRORS = (OSError, ValueError, TypeError, OverflowError, sqlite3.Error)


@dataclass(frozen=True)
class Preferences:
    enabled: bool = True
    seconds: int = 2
    limit: int = 0  # zero means uncapped

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ValueError('Expected an on/off setting')
        if type(self.seconds) is not int or not 2 <= self.seconds <= 60:
            raise ValueError('Expected an interval from 2 to 60 seconds')
        if type(self.limit) is not int or not 0 <= self.limit <= 100000:
            raise ValueError('Expected a daily preview cap from 0 to 100000')


def load():
    # The daemon saves config.json on shutdown. Keep live UI changes separate.
    try:
        data = json.loads(PREFERENCES.read_text(encoding='utf-8'))
    except FileNotFoundError:
        try:
            data = json.loads((CONFIG_DIR / 'config.json').read_text(encoding='utf-8'))
        except FileNotFoundError:
            return Preferences()
        if not isinstance(data, dict):
            raise ValueError('Invalid configuration')
        return Preferences(data.get('live_preview_enabled', True),
                           max(2, min(60, round(float(data.get('live_preview_refresh_seconds', 2))))))
    return Preferences(**data)


def save(prefs):
    PREFERENCES.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=PREFERENCES.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            json.dump(asdict(prefs), stream)
            stream.flush()
            os.fsync(stream.fileno())
            tmp.replace(PREFERENCES)
        finally:
            tmp.unlink(missing_ok=True)


def used_today():
    if not USAGE.exists():
        return 0
    with closing(sqlite3.connect(USAGE, timeout=0.25)) as db:
        row = db.execute('SELECT count FROM usage WHERE day=?', (date.today().isoformat(),)).fetchone()
        return row[0] if row else 0


def reserve(limit):
    """Charge one attempted preview before sending, including failed requests."""
    USAGE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(USAGE, timeout=1)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS usage(day TEXT PRIMARY KEY, count INTEGER NOT NULL)')
        day = date.today().isoformat()
        db.execute('DELETE FROM usage WHERE day < ?', (day,))
        db.execute('INSERT OR IGNORE INTO usage VALUES (?, 0)', (day,))
        return db.execute('UPDATE usage SET count=count+1 WHERE day=? AND (?=0 OR count<?)',
                          (day, limit, limit)).rowcount == 1
