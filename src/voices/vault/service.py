from hashlib import sha256
import json

from .availability import source_index, stock
from .contracts import ArchiveError, Conflict, Erasure, Missing
from .schema import Shelf
from ..findings.service import inspect_original
from ..findings.contracts import Witness


def sealed(document_obj):
    document = json.dumps(document_obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return document, sha256(document.encode()).hexdigest()


class Vault:
    def __init__(self, path):
        self.shelf = Shelf(path)

    def deposit(self, draft):
        case = draft.header['case']
        document, digest = sealed(draft.header)
        with self.shelf.connect(write=True) as db:
            saved = db.execute('SELECT summary_hash FROM case_index WHERE case_id = ?', (case,)).fetchone()
            if saved:
                if digest != saved[0]:
                    raise Conflict('case key already names a different sealed summary')
                return digest
            db.execute('INSERT INTO case_index VALUES (?, ?, ?)', (case, document, digest))
            db.executemany('INSERT INTO source_window VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                           ((case, w.track, w.cue, w.speaker, w.start, w.end, w.sha256, w.raw)
                            for w in draft.windows))
        return digest

    @staticmethod
    def _read_summary(db, case):
        record = db.execute('SELECT sealed_summary, summary_hash FROM case_index WHERE case_id = ?',
                            (case,)).fetchone()
        if record is None:
            raise Missing('case does not exist')
        document, digest = record
        if sha256(document.encode()).hexdigest() != digest:
            raise ArchiveError('case summary digest mismatch')
        return json.loads(document), digest

    def index(self, case):
        with self.shelf.connect() as db:
            header, digest = self._read_summary(db, case)
            windows = source_index(db, case)
        return {'summary': header, 'summary_sha256': digest, 'available_count': len(windows),
                'available_bytes': sum(size for size, _ in windows.values()),
                'availability': stock(header, windows)}

    def case_summary(self, case):
        with self.shelf.connect() as db:
            header, _ = self._read_summary(db, case)
        return header

    def witness(self, case, track, cue, use):
        with self.shelf.connect() as db:
            header, _ = self._read_summary(db, case)
            if use != header['purpose']:
                raise Missing('case is unavailable for this purpose')
            row = db.execute('SELECT track, cue, speaker, byte_start, byte_end, digest, raw '
                             'FROM source_window WHERE case_id = ? AND track = ? AND cue = ?',
                             (case, track, cue)).fetchone()
            if row is None:
                raise Missing('source window unavailable')
            metadata = next(item for item in header['tracks'] if item['track'] == track)
            return inspect_original(Witness(*row), metadata)

    def erase(self, case, speaker):
        with self.shelf.connect(write=True) as db:
            self._read_summary(db, case)
            changed = db.execute('INSERT OR IGNORE INTO withdrawal VALUES (?, ?)',
                                 (case, speaker)).rowcount
            args = (case, speaker)
            count, size = db.execute('SELECT count(*), coalesce(sum(length(raw)), 0) '
                                     'FROM source_window WHERE case_id = ? AND speaker = ?', args).fetchone()
            db.execute('DELETE FROM source_window WHERE case_id = ? AND speaker = ?', args)
        return Erasure(case, speaker, count, size, not changed)

    # ----- streaming intake sessions -----

    def create_intake(self, row, tracks):
        with self.shelf.connect(write=True) as db:
            if db.execute('SELECT 1 FROM intake_session WHERE session_id = ?', (row['session'],)).fetchone():
                raise Conflict('intake session already exists')
            db.execute('INSERT INTO intake_session VALUES (?, ?, ?, ?, ?, ?, ?)',
                       (row['session'], row['case'], row['purpose'], row['tolerance_us'],
                        row['consent_json'], row['supplemental_json'], 'open'))
            db.executemany('INSERT INTO intake_track VALUES (?, ?, ?, ?, ?, 0, ?)',
                           ((row['session'], item['role'], item['track'],
                             item['ticks_per_second'], item['origin_us'], 'open') for item in tracks))

    def get_intake(self, session_id):
        with self.shelf.connect() as db:
            record = db.execute('SELECT case_id, purpose, tolerance_us, consent_json, '
                                'supplemental_json, state FROM intake_session WHERE session_id = ?',
                                (session_id,)).fetchone()
            if record is None:
                raise Missing('intake session does not exist')
            tracks = db.execute('SELECT role, track, ticks_per_second, origin_us, received, state '
                                'FROM intake_track WHERE session_id = ? ORDER BY role',
                                (session_id,)).fetchall()
        return record, tracks

    def add_intake_piece(self, session_id, role, raw):
        with self.shelf.connect(write=True) as db:
            state = db.execute('SELECT state FROM intake_session WHERE session_id = ?',
                               (session_id,)).fetchone()
            if state is None:
                raise Missing('intake session does not exist')
            if state[0] != 'open':
                raise Conflict('intake session is sealed')
            track = db.execute('SELECT received, state FROM intake_track '
                               'WHERE session_id = ? AND role = ?', (session_id, role)).fetchone()
            if track is None:
                raise Missing('intake track does not exist')
            if track[1] != 'open':
                raise Conflict('intake track is finished')
            seq = db.execute('SELECT coalesce(max(seq) + 1, 0) FROM intake_piece '
                             'WHERE session_id = ? AND role = ?', (session_id, role)).fetchone()[0]
            db.execute('INSERT INTO intake_piece VALUES (?, ?, ?, ?)', (session_id, role, seq, raw))
            db.execute('UPDATE intake_track SET received = received + ? '
                       'WHERE session_id = ? AND role = ?', (len(raw), session_id, role))
            return track[0] + len(raw), seq

    def finish_intake_track(self, session_id, role):
        with self.shelf.connect(write=True) as db:
            track = db.execute('SELECT state FROM intake_track WHERE session_id = ? AND role = ?',
                               (session_id, role)).fetchone()
            if track is None:
                raise Missing('intake track does not exist')
            db.execute('UPDATE intake_track SET state = ? WHERE session_id = ? AND role = ?',
                       ('finished', session_id, role))

    def seal_intake(self, session_id):
        with self.shelf.connect(write=True) as db:
            db.execute("UPDATE intake_session SET state = 'sealed' WHERE session_id = ?", (session_id,))

    def intake_pieces(self, session_id, role):
        with self.shelf.connect() as db:
            return [row[0] for row in db.execute(
                'SELECT raw FROM intake_piece WHERE session_id = ? AND role = ? ORDER BY seq',
                (session_id, role))]

    # ----- quota handovers -----

    def store_handover(self, case, handover_id, purpose, quota, manifest, windows):
        document, digest = sealed(manifest)
        with self.shelf.connect(write=True) as db:
            saved = db.execute('SELECT manifest_hash FROM handover_manifest '
                               'WHERE case_id = ? AND handover_id = ?', (case, handover_id)).fetchone()
            if saved:
                if digest != saved[0]:
                    raise Conflict('handover id already names a different manifest')
                return digest
            db.execute('INSERT INTO handover_manifest VALUES (?, ?, ?, ?, ?, ?)',
                       (case, handover_id, purpose, quota, document, digest))
            db.executemany('INSERT INTO handover_window VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                           ((case, handover_id, w['track'], w['cue'], w['speaker'],
                             w['start'], w['end'], w['sha256']) for w in windows))
        return digest

    def get_handover(self, case, handover_id):
        with self.shelf.connect() as db:
            record = db.execute('SELECT purpose, quota_bytes, sealed_manifest, manifest_hash '
                                'FROM handover_manifest WHERE case_id = ? AND handover_id = ?',
                                (case, handover_id)).fetchone()
            if record is None:
                raise Missing('handover does not exist')
            windows = db.execute('SELECT track, cue, speaker, byte_start, byte_end, digest '
                                 'FROM handover_window WHERE case_id = ? AND handover_id = ?',
                                 (case, handover_id)).fetchall()
        purpose, quota, document, digest = record
        if sha256(document.encode()).hexdigest() != digest:
            raise ArchiveError('handover manifest digest mismatch')
        return json.loads(document), digest, purpose, quota, windows

    def collect_case_windows(self, case, identities):
        """Return currently stored raw windows for the requested identities."""
        found = {}
        with self.shelf.connect() as db:
            for track, cue in identities:
                row = db.execute('SELECT track, cue, speaker, byte_start, byte_end, digest, raw '
                                 'FROM source_window WHERE case_id = ? AND track = ? AND cue = ?',
                                 (case, track, cue)).fetchone()
                if row is not None:
                    found[(track, cue)] = row
            withdrawn = {row[0] for row in db.execute(
                'SELECT speaker FROM withdrawal WHERE case_id = ?', (case,))}
        return found, withdrawn
