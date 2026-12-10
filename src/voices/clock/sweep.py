from fractions import Fraction
from heapq import heappop, heappush
from itertools import groupby

from .contracts import MAX_OVERLAPS, MICROSECONDS, Match, TimedCue


def project(track, cues):
    scale = Fraction(MICROSECONDS, track.ticks_per_second)
    for cue in cues:
        yield TimedCue(cue, track.origin_us + scale * cue.lo, track.origin_us + scale * cue.hi)


def overlap(first, second):
    return max(Fraction(0), min(first.finish, second.finish) - max(first.begin, second.begin))


def _schedule(group, role):
    for cue in group:
        yield cue.begin, role, cue.cue.ref, cue


def best_matches(listener, machine):
    events = sorted((*_schedule(listener, 0), *_schedule(machine, 1)))
    active = ({}, {})
    expirations = []
    best = {}
    amount = 0
    for begin, group in groupby(events, key=lambda item: item[0]):
        while expirations and expirations[0][0] <= begin:
            _, role, ref = heappop(expirations)
            active[role].pop(ref)
        for _, role, ref, current in group:
            other = active[1 - role]
            amount += len(other)
            if amount > MAX_OVERLAPS:
                raise ValueError('too many overlapping cue pairs')
            for existing in other.values():
                left, right = (existing, current) if role else (current, existing)
                amount_shared = overlap(left, right)
                rank = (-amount_shared, abs(left.begin - right.begin), right.cue.ref)
                saved = best.get(left.cue.ref)
                if saved is None or rank < saved[0]:
                    best[left.cue.ref] = (rank, right, amount_shared)
            active[role][ref] = current
            heappush(expirations, (current.finish, role, ref))
    matches = []
    for cue in sorted(listener, key=lambda item: (item.begin, item.cue.ref)):
        _, candidate, shared = best.get(cue.cue.ref, (None, None, Fraction(0)))
        matches.append(Match(cue, candidate, shared))
    return matches
