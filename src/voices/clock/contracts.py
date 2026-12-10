from dataclasses import dataclass
from fractions import Fraction

from ..captions.contracts import Cue


MICROSECONDS = 1_000_000
MAX_OVERLAPS = 400_000


@dataclass(frozen=True, slots=True)
class TimedCue:
    cue: Cue
    begin: Fraction
    finish: Fraction

    @property
    def duration(self):
        return self.finish - self.begin


@dataclass(frozen=True, slots=True)
class Match:
    listener: TimedCue
    machine: TimedCue | None
    overlap: Fraction

    @property
    def ref(self):
        return self.listener.cue.ref


def rational_json(value):
    return [value.numerator, value.denominator]
