from base64 import b64encode
from fractions import Fraction

from ..captions.cells import read_cue, track_metadata
from ..captions.contracts import bounded_int, key
from ..clock.contracts import Match, TimedCue
from ..clock.service import explain_timing
from ..clock.sweep import overlap, project
from ..consent.rules import purpose
from ..findings.compare import compare_text
from ..vault.contracts import Conflict, Missing
from ..wire.service import parse


# What a reviewer can do with each finding after a (possibly partial) handover.
SOURCE = 'source'    # every permitted window was issued and the bytes are in hand
INDEX = 'index'      # provenance/ranges only; human judgement against the sealed summary
LOCATION = 'location'  # no indexed provenance; only the finding location remains
ABSENT = 'absent'    # bytes were issued at handover but have since been withdrawn


def _window_refs(finding):
    return [ref for ref in finding['references'] if ref['visibility'] == 'window']


def allocate(header, quota_bytes):
    """Allocate complete windows in sealed finding order.

    Windows are atomic evidence: a partial frame can neither be decoded nor
    digested, so each window is issued whole or skipped. Once the next window
    fails to fit, every later window is marked skipped so the archivist can see
    precisely which reviews the quota sacrificed.
    """
    remaining = quota_bytes
    issued, skipped = [], []
    rows = []
    exhausted = False
    for finding in header['findings']:
        refs = _window_refs(finding)
        row_issued, row_skipped = [], []
        for ref in refs:
            size = ref['end'] - ref['start']
            if not exhausted and size <= remaining:
                remaining -= size
                row_issued.append(ref)
                issued.append(ref)
            else:
                exhausted = True
                row_skipped.append({'track': ref['track'], 'cue': ref['cue'],
                                    'start': ref['start'], 'end': ref['end'], 'bytes': size,
                                    'reason': 'quota_exhausted'})
        skipped.extend(row_skipped)
        achieved = (finding['review'] if refs and not row_skipped
                    else INDEX if refs else finding['review'])
        rows.append({'finding': finding['finding'], 'kinds': finding['kinds'],
                     'intended_review': finding['review'], 'achieved_review': achieved,
                     'issued_windows': row_issued, 'skipped_windows': row_skipped})
    unique = {(r['track'], r['cue']): r for r in issued}
    quota_used = quota_bytes - remaining
    return tuple(unique.values()), tuple(skipped), quota_used, rows


def handover_collect(vault, body):
    case = key(body.get('case'), 'case')
    handover_id = key(body.get('handover'), 'handover')
    use = purpose(body.get('purpose'))
    quota = bounded_int(body.get('quota_bytes'), 'quota_bytes', 1, 2_000_000)
    index = vault.index(case)
    header = index['summary']
    if use != header['purpose']:
        raise Missing('case is unavailable for this purpose')
    # An existing, identical manifest is returned as sealed; later withdrawals
    # never rewrite history. Different terms under the same id conflict.
    try:
        existing, existing_digest, existing_purpose, existing_quota, _ = vault.get_handover(
            case, handover_id)
    except Missing:
        existing = None
    if existing is not None:
        if (existing_purpose, existing_quota) != (use, quota):
            raise Conflict('handover id already names a different manifest')
        return {'manifest': existing, 'manifest_sha256': existing_digest}
    issued, skipped, quota_used, rows = allocate(header, quota)
    identities = [(r['track'], r['cue']) for r in issued]
    present, _ = vault.collect_case_windows(case, identities)
    unavailable = [identity for identity in identities if identity not in present]
    if unavailable:
        raise Missing(f'eligible window no longer in vault: {unavailable[0]}')
    demand_bytes = sum(ref['end'] - ref['start']
                       for finding in header['findings'] for ref in _window_refs(finding))
    windows = [{'track': track, 'cue': cue, 'speaker': present[(track, cue)][2],
                'start': ref['start'], 'end': ref['end'], 'sha256': ref['sha256']}
               for ref, (track, cue) in zip(issued, identities)]
    manifest = {
        'case': case, 'handover': handover_id, 'purpose': use, 'quota_bytes': quota,
        'summary_sha256': index['summary_sha256'],
        'allocation_policy': 'whole-window allocation in sealed finding order; '
                             'the first window that does not fit is skipped and exhausts the quota',
        'quota_used_bytes': quota_used,
        'quota_remaining_bytes': quota - quota_used,
        'eligible_window_bytes': header['window_bytes'],
        'demanded_window_bytes': demand_bytes,
        'issued_count': len(windows), 'skipped_count': len(skipped),
        'findings': rows, 'skipped_windows': list(skipped),
        'retained_summary': {
            'kind_counts': header['kind_counts'], 'coverage': header['coverage'],
            'evidence_inventory': header['evidence_inventory'], 'intake': header['intake'],
        },
    }
    digest = vault.store_handover(case, handover_id, use, quota, manifest, windows)
    return {'manifest': manifest, 'manifest_sha256': digest}


def _decode_window(header, row):
    track, cue, speaker, start, end, digest, raw = row
    metadata = next(item for item in header['tracks'] if item['track'] == track)
    ref = track_metadata(metadata)
    decoded = parse((raw,), max_cells=5)
    if decoded.diagnostics or len(decoded.frames) != 1:
        raise ValueError('issued window does not contain one complete cue')
    parsed = read_cue(ref, decoded.frames[0])
    if (parsed.cue, parsed.speaker, parsed.sha256) != (cue, speaker, digest):
        raise ValueError('issued window identity differs from the sealed record')
    return parsed, ref


def _recompute(header, sealed, decoded):
    """Re-run the desk's own comparison logic on the delivered original frames."""
    timed = {}
    refs = {}
    for identity, (parsed, track_ref) in decoded.items():
        refs[identity] = track_ref
        timed[identity], = project(track_ref, (parsed,))
    listener_role = next(item['track'] for item in header['tracks'] if item['role'] == 'listener')
    listener_id = next(identity for identity in decoded if identity[0] == listener_role)
    listener = TimedCue(decoded[listener_id][0], timed[listener_id].begin, timed[listener_id].finish)
    machine_id = next((identity for identity in decoded if identity != listener_id), None)
    if machine_id is None:
        match = Match(listener, None, Fraction(0))
    else:
        machine = TimedCue(decoded[machine_id][0], timed[machine_id].begin, timed[machine_id].finish)
        match = Match(listener, machine, overlap(listener, machine))
    result = {}
    if 'timing' in sealed['kinds']:
        result['timing'] = explain_timing(match)
    if 'text' in sealed['kinds']:
        ordered = [(f'{parsed.track}:{parsed.cue}', parsed.text)
                   for parsed, _ in decoded.values()]
        words = {name: compare_text(text) for name, text in ordered}
        result['text'] = {'decoded': dict(ordered),
                          'normalized_equals': len({tuple(value) for value in words.values()}) == 1}
    if 'speaker' in sealed['kinds']:
        result['speaker'] = {f'{parsed.track}:{parsed.cue}': parsed.speaker
                             for parsed, _ in decoded.values()}
    return result


def handover_pickup(vault, body):
    """Hand over the issued bytes and flag windows lost after the handover was sealed."""
    case = key(body.get('case'), 'case')
    handover_id = key(body.get('handover'), 'handover')
    use = purpose(body.get('purpose'))
    manifest, digest, sealed_purpose, quota, windows = vault.get_handover(case, handover_id)
    if use != sealed_purpose:
        raise Missing('handover is unavailable for this purpose')
    present, withdrawn = vault.collect_case_windows(
        case, [(track, cue) for track, cue, *_ in windows])
    receipts, missing = [], []
    received_bytes = 0
    for track, cue, speaker, start, end, window_digest in windows:
        identity = (track, cue)
        if identity in present:
            raw = present[identity][6]
            received_bytes += len(raw)
            receipts.append({'track': track, 'cue': cue, 'speaker': speaker,
                             'start': start, 'end': end, 'sha256': window_digest,
                             'bytes': len(raw), 'status': 'issued',
                             'base64': b64encode(raw).decode('ascii')})
        else:
            missing.append({'track': track, 'cue': cue, 'speaker': speaker,
                            'start': start, 'end': end, 'sha256': window_digest,
                            'bytes': end - start,
                            'status': 'withdrawn' if speaker in withdrawn else 'erased'})
    return {'case': case, 'handover': handover_id, 'purpose': use,
            'manifest_sha256': digest, 'summary_sha256': manifest['summary_sha256'],
            'quota_bytes': quota, 'issued_total': len(windows),
            'received_count': len(receipts), 'missing_count': len(missing),
            'received_bytes': received_bytes,
            'missing_bytes': sum(item['bytes'] for item in missing),
            'windows': receipts, 'missing_windows': missing}


def handover_review(vault, body):
    """Show, per finding, what the delivered bytes actually let the desk verify."""
    case = key(body.get('case'), 'case')
    handover_id = key(body.get('handover'), 'handover')
    use = purpose(body.get('purpose'))
    manifest, digest, sealed_purpose, _, windows = vault.get_handover(case, handover_id)
    if use != sealed_purpose:
        raise Missing('handover is unavailable for this purpose')
    header = vault.case_summary(case)
    present, withdrawn = vault.collect_case_windows(
        case, [(track, cue) for track, cue, *_ in windows])
    issued_identities = {(track, cue) for track, cue, *_ in windows}
    speaker_of = {(track, cue): speaker for track, cue, speaker, *_ in windows}
    reviews = []
    for row, sealed in zip(manifest['findings'], header['findings']):
        refs = _window_refs(sealed)
        decoded, absent, held_back = {}, [], []
        for ref in refs:
            identity = (ref['track'], ref['cue'])
            if identity in present and identity in issued_identities:
                decoded[identity] = _decode_window(header, present[identity])
            elif identity in issued_identities:
                absent.append({'track': ref['track'], 'cue': ref['cue'],
                               'range': [ref['start'], ref['end']],
                               'reason': 'withdrawn' if speaker_of[identity] in withdrawn else 'erased'})
            else:
                held_back.append({'track': ref['track'], 'cue': ref['cue'],
                                  'range': [ref['start'], ref['end']],
                                  'sha256': ref['sha256'], 'reason': 'not_issued'})
        if refs and not absent and not held_back:
            status, detail = SOURCE, _recompute(header, sealed, decoded)
        elif absent:
            status = ABSENT
            detail = {'missing': absent,
                      'available_ranges': [{'track': identity[0], 'cue': identity[1],
                                            'range': [parsed.start, parsed.end]}
                                           for identity, (parsed, _) in decoded.items()]}
        elif refs:
            status = INDEX
            detail = {'ranges_for_manual_judgement': [
                {'track': item['track'], 'cue': item['cue'], 'range': item['range'],
                 'sha256': item['sha256']} for item in held_back],
                'sealed_timing': sealed.get('timing')}
        else:
            status, detail = LOCATION, {'sealed_timing': sealed.get('timing')}
        reviews.append({'finding': sealed['finding'], 'kinds': sealed['kinds'],
                        'review_status': status,
                        'decoded_cues': [{'track': parsed.track, 'cue': parsed.cue,
                                          'speaker': parsed.speaker, 'lo_tick': parsed.lo,
                                          'hi_tick': parsed.hi, 'text': parsed.text}
                                         for parsed, _ in decoded.values()],
                        'detail': detail})
    counts = {}
    for item in reviews:
        counts[item['review_status']] = counts.get(item['review_status'], 0) + 1
    return {'case': case, 'handover': handover_id, 'purpose': use,
            'manifest_sha256': digest, 'summary_sha256': manifest['summary_sha256'],
            'quota_used_bytes': manifest['quota_used_bytes'],
            'review_counts': dict(sorted(counts.items())), 'findings': reviews}
