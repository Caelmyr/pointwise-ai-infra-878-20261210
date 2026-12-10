from base64 import b64encode
from hashlib import sha256
import unicodedata

from .contracts import Difference
from ..clock.service import offsets


def compare_text(value):
    return tuple(unicodedata.normalize('NFKC', value).casefold().split())


def classify(match, tolerance):
    if match.machine is None:
        return ('missing',)
    reasons = []
    if any(abs(delta) > tolerance for delta in offsets(match)):
        reasons.append('timing')
    left = compare_text(match.listener.cue.text)
    right = compare_text(match.machine.cue.text)
    if match.listener.cue.speaker != match.machine.cue.speaker:
        reasons.append('speaker')
    if left != right:
        reasons.append('text')
    return tuple(reasons)


def discover(matches, tolerance):
    for match in matches:
        kinds = classify(match, tolerance)
        if kinds:
            yield Difference(match.listener.cue.cue, match, kinds)


def check_window(witness):
    if sha256(witness.raw).hexdigest() != witness.sha256:
        raise ValueError('source window digest mismatch')
    return {'track': witness.track, 'cue': witness.cue,
            'start': witness.start, 'end': witness.end, 'sha256': witness.sha256,
            'bytes': len(witness.raw), 'base64': b64encode(witness.raw).decode('ascii')}
