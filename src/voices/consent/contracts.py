from dataclasses import dataclass
from enum import IntEnum


class Level(IntEnum):
    NONE = 0
    INDEX = 1
    WINDOW = 2


PURPOSES = ('listening-room', 'research-desk', 'transcript-repair')
LABELS = {'none': Level.NONE, 'index': Level.INDEX, 'window': Level.WINDOW}


@dataclass(frozen=True, slots=True)
class Grant:
    speaker: str
    purposes: dict[str, Level]


@dataclass(frozen=True, slots=True)
class Agreement:
    serial: str
    grants: dict[str, Grant]


@dataclass(frozen=True, slots=True)
class Decision:
    level: Level
    reason: str

    @property
    def visibility(self):
        return self.level.name.lower()
