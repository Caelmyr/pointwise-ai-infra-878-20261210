from dataclasses import dataclass


class ArchiveError(ValueError):
    pass


class Missing(ArchiveError):
    pass


class Conflict(ArchiveError):
    pass


@dataclass(frozen=True, slots=True)
class Erasure:
    case: str
    speaker: str
    windows_deleted: int
    bytes_deleted: int
    previously_withdrawn: bool
