
from ..captions.service import read_cue, track_metadata
from ..clock.service import project
from ..clock.contracts import rational_json
from ..wire.service import parse
from .compare import check_window


def inspect_original(witness, track_body):
    report = check_window(witness)
    track = track_metadata(track_body)
    validate_track_scope(track, witness)
    decoded = parse((witness.raw,), max_cells=5)
    if decoded.diagnostics or len(decoded.frames) != 1:
        raise ValueError('witness does not contain one complete cue')
    cue = read_cue(track, decoded.frames[0])
    if cue.start != 0 or cue.end != len(witness.raw):
        raise ValueError('cue does not cover the entire witness')
    if (cue.cue, cue.speaker) != (witness.cue, witness.speaker):
        raise ValueError('witness identity differs from sealed record')
    timed, = project(track, (cue,))
    report['decoded'] = {'cue': cue.cue, 'speaker': cue.speaker, 'lo_tick': cue.lo,
                         'hi_tick': cue.hi, 'text': cue.text,
                         'begin_us': rational_json(timed.begin), 'end_us': rational_json(timed.finish)}
    return report


def summarize_witnesses(rows):
    """Count distinct usable references as well as demands shared across findings."""
    references_by_level = {'none': set(), 'index': set(), 'window': set()}
    demands = 0
    covered = 0
    for row in rows:
        covered += row['review'] == 'source'
        for reference in row['references']:
            identity = scope_key(reference)
            references_by_level[reference['visibility']].add(identity)
            demands += reference['visibility'] == 'window'
    counts = {level: len(keys) for level, keys in references_by_level.items()}
    return {'unique_by_visibility': counts, 'full_source_findings': covered,
            'referenced_windows': demands,
            'shared_window_demands': demands - counts['window']}


def scope_key(reference):
    return (reference['track'], reference['cue'])


def validate_track_scope(track, witness):
    if track.track != witness.track:
        raise ValueError('witness belongs to a different track')
