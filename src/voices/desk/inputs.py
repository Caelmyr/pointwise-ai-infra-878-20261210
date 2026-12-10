from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from ..captions.service import import_track, read_raw_file
from ..captions.contracts import bounded_int
from ..consent.service import agreement, purpose, restrict


MAX_JSON = 8_000_000


def parse_request(document):
    try:
        body = json.loads(document)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError('unreadable JSON request') from error
    if not isinstance(body, dict):
        raise ValueError('request must be a JSON object')
    return body


def track_pair(body):
    return import_track(body.get('machine')), import_track(body.get('listener'))


def review_input(body):
    use = purpose(body.get('purpose'))
    sheet = agreement(body.get('consent'))
    effective = (restrict(sheet, intersection=agreement(body['supplemental_consent']))
                 if 'supplemental_consent' in body else sheet)
    machine, listener = track_pair(body)
    return machine, listener, sheet, effective, use


def load_path(path):
    with Path(path).open('rb') as request:
        document = request.read(MAX_JSON + 1)
    if len(document) > MAX_JSON:
        raise ValueError('request exceeds size ceiling')
    return parse_request(document)


def load_local_pair(path):
    """Resolve optional source files relative to an operator's local case sheet."""
    path = Path(path)
    body = load_path(path)

    def resolve(role):
        entry = body.get(role)
        if not isinstance(entry, dict) or 'source_file' not in entry:
            return entry
        if 'chunks' in entry or not isinstance(entry['source_file'], str):
            raise ValueError('choose source_file or chunks for a track')
        size = bounded_int(entry.get('chunk_size', 4096), 'chunk_size', 32, 65536)
        chunks = [b64encode(data).decode('ascii')
                  for data in read_raw_file(path.parent / entry['source_file'], size)]
        return {k: v for k, v in entry.items() if k not in ('source_file', 'chunk_size')} | {'chunks': chunks}

    with ThreadPoolExecutor(max_workers=2) as workers:
        body['machine'], body['listener'] = workers.map(resolve, ('machine', 'listener'))
    return body
