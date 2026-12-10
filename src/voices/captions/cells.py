from hashlib import sha256
from string import ascii_letters, digits

from .contracts import Cue, ROLES, TrackRef, bounded_int, key
from ..wire.service import encode


class InvalidCue(ValueError):
    def __init__(self, code, field):
        self.code = code
        self.field = field
        super().__init__(f'{code} in {field}')


def track_metadata(body):
    if not isinstance(body, dict):
        raise ValueError('track must be an object')
    role = body.get('role')
    if role not in ROLES:
        raise ValueError('track role must be machine or listener')
    rate = bounded_int(body.get('ticks_per_second'), 'ticks_per_second', 1, 100_000_000)
    origin = bounded_int(body.get('origin_us', 0), 'origin_us', -10**15, 10**15)
    return TrackRef(key(body.get('track'), 'track'), role, rate, origin)


def _tick(cell, label):
    if not cell or len(cell) > 15 or not cell.isdigit():
        raise InvalidCue('invalid_tick', label)
    if len(cell) > 1 and cell.startswith(b'0'):
        raise InvalidCue('noncanonical_tick', label)
    return int(cell)


def _id(cell, label):
    alphabet = ascii_letters + digits + '_.-'
    if not 1 <= len(cell) <= 48 or any(chr(byte) not in alphabet for byte in cell):
        raise InvalidCue('bad_identifier', label)
    value = cell.decode('ascii')
    if value[0] not in ascii_letters + digits:
        raise InvalidCue('bad_identifier', label)
    return value


def read_cue(ref, frame):
    if len(frame.cells) != 5:
        raise InvalidCue('cell_count', 'frame')
    cue, speaker, lo, hi, text = frame.cells
    low = _tick(lo, 'lo')
    high = _tick(hi, 'hi')
    if low >= high:
        raise InvalidCue('empty_interval', 'hi')
    try:
        rendered = text.decode('utf-8')
    except UnicodeDecodeError as error:
        raise InvalidCue('invalid_utf8', 'text') from error
    if '\x00' in rendered or not rendered.strip():
        raise InvalidCue('empty_or_nul_text', 'text')
    return Cue(ref.track, _id(cue, 'cue'), _id(speaker, 'speaker'), low, high,
               rendered, frame.start, frame.end, sha256(frame.wire).hexdigest())


def cue_wire(cue, speaker, lo, hi, text):
    return encode((cue.encode('ascii'), speaker.encode('ascii'), str(lo).encode('ascii'),
                   str(hi).encode('ascii'), text.encode('utf-8')))
