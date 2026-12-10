from collections import Counter
from dataclasses import asdict

from .compare import discover
from .contracts import CaseDraft, Witness
from .handback import inspect_original, summarize_witnesses
from ..captions.service import intake_report
from ..clock.service import align, coverage, explain_timing, threshold
from ..consent.service import eligible, explain_reference_set, initial_review


def _build_row(difference, sheet, use):
    references = explain_reference_set(difference.witnesses, sheet, use)
    level = initial_review(references)
    return {'finding': difference.key, 'kinds': list(difference.kinds),
            'timing': explain_timing(difference.match) if level == 'source' else None,
            'review': level, 'references': references}


def _allowed_windows(difference, row, sheet, use, tracks):
    for reference, cue in zip(row['references'], difference.witnesses):
        if eligible(reference, cue, sheet, use):
            yield cue.ref, Witness(cue.track, cue.cue, cue.speaker, cue.start,
                                   cue.end, cue.sha256, tracks[cue.track].windows[cue.ref])


def prepare(case, machine, listener, sheet, use, tolerance_us):
    tolerance = threshold(tolerance_us)
    matches = align(machine, listener)
    tracks = {track.ref.track: track for track in (machine, listener)}
    retained = {}
    rows = []
    kinds = Counter()
    for difference in discover(matches, tolerance):
        row = _build_row(difference, sheet, use)
        retained.update(_allowed_windows(difference, row, sheet, use, tracks))
        rows.append(row)
        kinds.update(difference.kinds)
    summary = {'case': case, 'consent_serial': sheet.serial, 'purpose': use,
               'tracks': [asdict(machine.ref), asdict(listener.ref)], 'tolerance_us': tolerance_us,
               'coverage': coverage(machine, listener),
               'listener_count': len(listener.cues), 'kind_counts': dict(sorted(kinds.items())),
               'evidence_inventory': summarize_witnesses(rows),
               'findings': rows, 'window_count': len(retained),
               'window_bytes': sum(len(witness.raw) for witness in retained.values()),
               'intake': {name: intake_report(track) for name, track in tracks.items()}}
    return CaseDraft(summary, tuple(retained.values()))
