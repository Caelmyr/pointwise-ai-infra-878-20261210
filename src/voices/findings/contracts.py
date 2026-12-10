from dataclasses import dataclass

from ..clock.contracts import Match


@dataclass(frozen=True, slots=True)
class Difference:
    key: str
    match: Match
    kinds: tuple[str, ...]

    @property
    def witnesses(self):
        if self.match.machine is None:
            return (self.match.listener.cue,)
        return self.match.listener.cue, self.match.machine.cue


@dataclass(frozen=True, slots=True)
class CaseDraft:
    header: dict
    windows: tuple


@dataclass(frozen=True, slots=True)
class Witness:
    track: str
    cue: str
    speaker: str
    start: int
    end: int
    sha256: str
    raw: bytes

    def __post_init__(self):
        if self.start < 0 or self.end <= self.start or self.end - self.start != len(self.raw):
            raise ValueError('witness bytes do not cover the source interval')
