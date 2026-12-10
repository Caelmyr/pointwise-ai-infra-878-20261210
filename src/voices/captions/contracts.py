from dataclasses import dataclass
import re


KEY = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,47}\Z')
MAX_TRACK_BYTES = 2_000_000
ROLES = ('machine', 'listener')


def key(value, label):
    if not isinstance(value, str) or not KEY.fullmatch(value):
        raise ValueError(f'invalid {label}')
    return value


def bounded_int(value, label, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f'{label} must be an integer in {lower}..{upper}')
    return value


@dataclass(frozen=True, slots=True)
class TrackRef:
    track: str
    role: str
    ticks_per_second: int
    origin_us: int


@dataclass(frozen=True, slots=True)
class Cue:
    track: str
    cue: str
    speaker: str
    lo: int
    hi: int
    text: str
    start: int
    end: int
    sha256: str

    @property
    def ref(self):
        return (self.track, self.cue)


@dataclass(frozen=True, slots=True)
class ImportedTrack:
    ref: TrackRef
    cues: tuple[Cue, ...]
    windows: dict
    diagnostics: tuple[dict, ...]
    size: int
