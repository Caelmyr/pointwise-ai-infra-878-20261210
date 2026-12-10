from dataclasses import dataclass
from enum import Enum, auto


DLE = 0x10
US = 0x1F
RS = 0x1E
QUOTABLE = frozenset((DLE, US, RS))


class Phase(Enum):
    FIELD = auto()
    QUOTED = auto()
    DISCARD = auto()
    DISCARD_QUOTED = auto()
    CLOSED = auto()


@dataclass(frozen=True, slots=True)
class Frame:
    start: int
    end: int
    cells: tuple[bytes, ...]
    wire: bytes


@dataclass(frozen=True, slots=True)
class Diagnostic:
    code: str
    start: int
    end: int
    at: int


@dataclass(frozen=True, slots=True)
class Decoded:
    frames: tuple[Frame, ...]
    diagnostics: tuple[Diagnostic, ...]
    received: int
