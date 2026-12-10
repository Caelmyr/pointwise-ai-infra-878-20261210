from base64 import b64decode
from binascii import Error
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from .cells import InvalidCue, cue_wire, read_cue, track_metadata
from .contracts import MAX_TRACK_BYTES, ImportedTrack
from ..wire.service import parse


def pieces(raw_chunks):
    if not isinstance(raw_chunks, list) or len(raw_chunks) > 160_000:
        raise ValueError('chunks must be an array of at most 160000 base64 pieces')
    total = 0
    for encoded in raw_chunks:
        if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_TRACK_BYTES + 2) // 3):
            raise ValueError('invalid base64 piece length')
        try:
            chunk = b64decode(encoded, validate=True)
        except (ValueError, Error) as error:
            raise ValueError('invalid base64 track piece') from error
        total += len(chunk)
        if total > MAX_TRACK_BYTES:
            raise ValueError('track exceeds byte ceiling')
        yield chunk


def import_track(body):
    ref = track_metadata(body)
    result = parse(pieces(body.get('chunks')), max_cells=5)
    return _assemble(ref, result)


def import_stream(ref, stream, size):
    """Assemble a track from raw byte pieces in arrival order.

    The wire decoder is incremental, so feeding the stream one received byte
    slice at a time yields exactly the same frames, offsets and diagnostics as
    presenting the whole track at once.
    """
    result = parse(stream, max_cells=5)
    if result.received != size:
        raise ValueError('intake byte count does not cover the received pieces')
    return _assemble(ref, result)


def _assemble(ref, result):
    cues = []
    windows = {}
    diagnostics = [asdict(item) for item in result.diagnostics]
    for frame in result.frames:
        try:
            cue = read_cue(ref, frame)
            if cue.ref in windows:
                raise InvalidCue('duplicate_cue', 'cue')
        except InvalidCue as error:
            diagnostics.append({'code': error.code, 'field': error.field,
                                'start': frame.start, 'end': frame.end})
            continue
        cues.append(cue)
        windows[cue.ref] = frame.wire
    diagnostics.sort(key=lambda item: item['start'])
    if not cues:
        raise ValueError('no valid cue frames')
    return ImportedTrack(ref, tuple(cues), windows, tuple(diagnostics), result.received)


def read_raw_file(path, chunk_size):
    bounded_chunk = max(1, min(65536, chunk_size))
    size = 0
    with Path(path).open('rb') as source:
        while chunk := source.read(bounded_chunk):
            size += len(chunk)
            if size > MAX_TRACK_BYTES:
                raise ValueError('track exceeds byte ceiling')
            yield chunk



def intake_report(track):
    bins = Counter(item['code'] for item in track.diagnostics)
    last = track.cues[-1].end
    first = track.cues[0].start
    evidence_bytes = sum(cue.end - cue.start for cue in track.cues)
    if evidence_bytes > track.size:
        raise ValueError('cue intervals exceed received bytes')
    return {'bytes': track.size, 'accepted': len(track.cues),
            'accepted_bytes': evidence_bytes, 'diagnosed_bytes': track.size - evidence_bytes,
            'retained_span': [first, last], 'diagnostic_counts': dict(sorted(bins.items())),
            'diagnostics': list(track.diagnostics)}
