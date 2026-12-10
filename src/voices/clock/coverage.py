from fractions import Fraction

from .contracts import rational_json
from .sweep import project


def coalesce(timed):
    """Merge covering intervals on one track without counting overlapping speech twice."""
    output = []
    for cue in sorted(timed, key=lambda part: (part.begin, part.finish)):
        if output and cue.begin <= output[-1][1]:
            begin, end = output[-1]
            output[-1] = (begin, max(end, cue.finish))
        else:
            output.append((cue.begin, cue.finish))
    return output


def subtract(left, right):
    """Return portions of the left schedule which have no right-hand coverage."""
    result = []
    j = 0
    for begin, end in left:
        while j < len(right) and right[j][1] <= begin:
            j += 1
        cursor = begin
        while j < len(right) and right[j][0] < end:
            low, high = right[j]
            if cursor < low:
                result.append((cursor, low))
            cursor = max(cursor, high)
            if cursor >= end:
                break
            j += 1
        if cursor < end:
            result.append((cursor, end))
    return result


def _measure(intervals):
    return sum((end - begin for begin, end in intervals), Fraction(0))


def coverage(machine, listener):
    source = coalesce(project(listener.ref, listener.cues))
    transcript = coalesce(project(machine.ref, machine.cues))
    absent = subtract(source, transcript)
    extra = subtract(transcript, source)
    total = _measure(source)
    matched = total - _measure(absent)
    return {'listener_us': rational_json(total), 'matched_us': rational_json(matched),
            'listener_uncovered_us': rational_json(_measure(absent)),
            'machine_extra_us': rational_json(_measure(extra)),
            'longest_listener_gap': longest(absent), 'listener_gap_count': len(absent), 'machine_extra_count': len(extra)}


def longest(intervals):
    if not intervals:
        return None
    begin, end = min(intervals, key=lambda interval: (interval[0] - interval[1], interval[0]))
    return [rational_json(begin), rational_json(end)]
