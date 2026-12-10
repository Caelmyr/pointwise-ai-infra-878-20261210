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
CREATE TABLE IF NOT EXISTS intake_session (
    session_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    purpose TEXT NOT NULL,
    tolerance_us INTEGER NOT NULL,
    consent_json TEXT NOT NULL,
    supplemental_json TEXT,
    state TEXT NOT NULL CHECK(state IN ('open', 'sealed'))
);
CREATE TABLE IF NOT EXISTS intake_track (
    session_id TEXT NOT NULL REFERENCES intake_session(session_id),
    role TEXT NOT NULL CHECK(role IN ('machine', 'listener')),
    track TEXT NOT NULL,
    ticks_per_second INTEGER NOT NULL,
    origin_us INTEGER NOT NULL,
    received INTEGER NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('open', 'finished')),
    PRIMARY KEY(session_id, role)
);
CREATE TABLE IF NOT EXISTS intake_piece (
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    seq INTEGER NOT NULL,
    raw BLOB NOT NULL,
    PRIMARY KEY(session_id, role, seq)
);
CREATE TABLE IF NOT EXISTS handover_manifest (
    case_id TEXT NOT NULL REFERENCES case_index(case_id),
    handover_id TEXT NOT NULL,
    purpose TEXT NOT NULL,
    quota_bytes INTEGER NOT NULL,
    sealed_manifest TEXT NOT NULL,
    manifest_hash TEXT NOT NULL,
    PRIMARY KEY(case_id, handover_id)
);
CREATE TABLE IF NOT EXISTS handover_window (
    case_id TEXT NOT NULL,
    handover_id TEXT NOT NULL,
    track TEXT NOT NULL,
    cue TEXT NOT NULL,
    speaker TEXT NOT NULL,
    byte_start INTEGER NOT NULL,
    byte_end INTEGER NOT NULL,
    digest TEXT NOT NULL,
    PRIMARY KEY(case_id, handover_id, track, cue)
);
CREATE INDEX IF NOT EXISTS handover_case ON handover_window(case_id, handover_id);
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
