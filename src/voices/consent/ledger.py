from collections import Counter

from .contracts import LABELS, Level
from .rules import decision


def inventory_by_track(tracks, sheet, use):
    result = {}
    totals = Counter()
    accepted_speakers = set()
    for track in tracks:
        counts = Counter()
        visible_bytes = 0
        speakers = set()
        for cue in track.cues:
            permission = decision(sheet, cue.speaker, use)
            counts[permission.visibility] += 1
            if permission.level is Level.WINDOW:
                visible_bytes += cue.end - cue.start
                speakers.add(cue.speaker)
        totals.update(counts)
        accepted_speakers.update(speakers)
        result[track.ref.track] = {'levels': {name: counts[name] for name in LABELS},
                                   'eligible_window_bytes': visible_bytes, 'eligible_speakers': len(speakers)}
    return result, {name: totals[name] for name in LABELS}, len(accepted_speakers)


def reference_changes(tracks, sheet, use, companion):
    """Count places where a supplemental permission sheet narrows the intake."""
    result = {}
    for track in tracks:
        narrowed = Counter()
        bytes_lost = 0
        for cue in track.cues:
            before = decision(sheet, cue.speaker, use)
            after = decision(companion, cue.speaker, use)
            if after.level >= before.level:
                continue
            narrowed[f'{before.visibility}_to_{after.visibility}'] += 1
            if before.level == Level.WINDOW:
                bytes_lost += cue.end - cue.start
        result[track.ref.track] = {'transitions': dict(sorted(narrowed.items())),
                                  'window_bytes_removed': bytes_lost}
    return result
