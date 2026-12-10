from fractions import Fraction

from .contracts import rational_json
from .coverage import coverage
from .sweep import best_matches, project
from ..captions.contracts import bounded_int


def verify_pair(machine, listener):
    if machine.role != 'machine' or listener.role != 'listener':
        raise ValueError('comparison needs machine and listener roles')
    if machine.track == listener.track:
        raise ValueError('comparison tracks must use distinct keys')


def align(machine, listener):
    verify_pair(machine.ref, listener.ref)
    left = tuple(project(listener.ref, listener.cues))
    right = tuple(project(machine.ref, machine.cues))
    return best_matches(left, right)


def threshold(value):
    return Fraction(bounded_int(value, 'tolerance_us', 0, 3_600_000_000))


def offsets(match):
    if match.machine is None:
        return None
    return (match.machine.begin - match.listener.begin, match.machine.finish - match.listener.finish)


def explain_timing(match):
    delta = offsets(match)
    return {'listener': [rational_json(match.listener.begin), rational_json(match.listener.finish)],
            'machine': ([rational_json(match.machine.begin), rational_json(match.machine.finish)]
                        if match.machine else None),
            'overlap_us': rational_json(match.overlap),
            'delta_us': [rational_json(item) for item in delta] if delta else None}
