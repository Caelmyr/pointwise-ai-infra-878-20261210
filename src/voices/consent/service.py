from .contracts import Level
from .ledger import inventory_by_track, reference_changes
from .rules import agreement, decision, purpose, restrict


def public_reference(cue, permission):
    reference = {'track': cue.track, 'cue': cue.cue, 'visibility': permission.visibility}
    if permission.level >= Level.INDEX:
        reference.update(start=cue.start, end=cue.end, sha256=cue.sha256)
    return reference


def eligible(reference, cue, sheet, use):
    permission = decision(sheet, cue.speaker, use)
    if permission.level != Level.WINDOW:
        return False
    return (reference.get('track'), reference.get('cue'), reference.get('sha256')) == (
        cue.track, cue.cue, cue.sha256)


def preview(tracks, sheet, use):
    purpose(use)
    rollup, totals, speaker_count = inventory_by_track(tracks, sheet, use)
    return {'consent_serial': sheet.serial, 'purpose': use, 'tracks': rollup,
            'levels': totals, 'eligible_speakers': speaker_count}


def initial_review(references):
    levels = [item['visibility'] for item in references]
    if all(level == 'window' for level in levels):
        return 'source'
    if any(level != 'none' for level in levels):
        return 'index'
    return 'location'


def compare_sheets(tracks, base, active, use):
    result = preview(tracks, active, use)
    if base is not active:
        result['supplemental_effect'] = reference_changes(tracks, base, use, active)
    return result


def explain_reference_set(cues, sheet, use):
    decisions = tuple(decision(sheet, cue.speaker, use) for cue in cues)
    return [public_reference(cue, permission) for cue, permission in zip(cues, decisions)]
