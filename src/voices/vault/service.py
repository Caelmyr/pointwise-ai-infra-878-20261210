from hashlib import sha256
import json

from .availability import source_index, stock
from .contracts import ArchiveError, Conflict, Erasure, Missing
from .schema import Shelf
from ..findings.service import inspect_original
from ..findings.contracts import Witness


def sealed(header):
    document = json.dumps(header, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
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
