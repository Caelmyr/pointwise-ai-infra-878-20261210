from contextlib import contextmanager
from pathlib import Path
import sqlite3


TABLES = '''
CREATE TABLE IF NOT EXISTS case_index (
    case_id TEXT PRIMARY KEY,
    sealed_summary TEXT NOT NULL,
    summary_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_window (
    case_id TEXT NOT NULL REFERENCES case_index(case_id) ON DELETE CASCADE,
    track TEXT NOT NULL,
    cue TEXT NOT NULL,
    speaker TEXT NOT NULL,
    byte_start INTEGER NOT NULL,
    byte_end INTEGER NOT NULL,
    digest TEXT NOT NULL,
    raw BLOB NOT NULL,
    PRIMARY KEY(case_id, track, cue),
    CHECK(length(raw) = byte_end - byte_start)
);
CREATE INDEX IF NOT EXISTS window_by_speaker ON source_window(case_id, speaker);
CREATE TABLE IF NOT EXISTS withdrawal (
    case_id TEXT NOT NULL REFERENCES case_index(case_id),
    speaker TEXT NOT NULL,
    PRIMARY KEY(case_id, speaker)
);
'''


class Shelf:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.executescript(TABLES)

    @contextmanager
    def connect(self, *, write=False):
        connection = sqlite3.connect(self.path, isolation_level=None, timeout=4)
        try:
            connection.execute('PRAGMA foreign_keys = ON')
            connection.execute('PRAGMA secure_delete = ON')
            connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()
