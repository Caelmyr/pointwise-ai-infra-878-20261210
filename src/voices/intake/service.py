from base64 import b64decode
from binascii import Error
import json

from ..captions.cells import track_metadata
from ..captions.contracts import MAX_TRACK_BYTES, bounded_int, key
from ..captions.service import import_stream
from ..consent.rules import agreement, purpose, restrict
from ..findings.service import prepare
from ..vault.contracts import Conflict


MAX_PIECE_BYTES = 65_536


def _track_entry(body, role):
    entry = body.get(role)
    if not isinstance(entry, dict):
        raise ValueError(f'{role} track must be an object')
    ref = track_metadata(entry)
    if ref.role != role:
        raise ValueError(f'{role} track must declare role {role}')
    return ref


def _consent(body):
    sheet = agreement(body['consent'])
    if 'supplemental_consent' in body:
        sheet = restrict(sheet, intersection=agreement(body['supplemental_consent']))
    return sheet


def intake_open(body):
    """Open a persistent, restart-safe streaming intake session."""
    session = key(body.get('session'), 'session')
    case = key(body.get('case'), 'case')
    use = purpose(body.get('purpose'))
    tolerance = bounded_int(body.get('tolerance_us', 80_000), 'tolerance_us', 0, 3_600_000_000)
    # Validate both consent sheets before persisting anything.
    sheet = _consent(body)
    machine = _track_entry(body, 'machine')
    listener = _track_entry(body, 'listener')
    if machine.track == listener.track:
        raise ValueError('comparison tracks must use distinct keys')
    supplemental = body.get('supplemental_consent')
    return {
        'session': session,
        'case': case,
        'purpose': use,
        'tolerance_us': tolerance,
        'consent_json': json.dumps(body['consent'], sort_keys=True, ensure_ascii=False),
        'supplemental_json': (json.dumps(supplemental, sort_keys=True, ensure_ascii=False)
                              if supplemental is not None else None),
        'tracks': [
            {'role': 'machine', 'track': machine.track,
             'ticks_per_second': machine.ticks_per_second, 'origin_us': machine.origin_us},
            {'role': 'listener', 'track': listener.track,
             'ticks_per_second': listener.ticks_per_second, 'origin_us': listener.origin_us},
        ],
        'sheet': sheet,
    }


def decode_piece(body):
    encoded = body.get('piece')
    if not isinstance(encoded, str) or not encoded:
        raise ValueError('feed requires a base64 piece')
    if len(encoded) > 4 * ((MAX_PIECE_BYTES + 2) // 3):
        raise ValueError('piece exceeds the 65536 byte ceiling')
    try:
        raw = b64decode(encoded, validate=True)
    except (ValueError, Error) as error:
        raise ValueError('invalid base64 intake piece') from error
    if not raw:
        raise ValueError('intake piece is empty')
    return raw


def intake_feed(vault, body):
    session = key(body.get('session'), 'session')
    role = body.get('role')
    if role not in ('machine', 'listener'):
        raise ValueError('feed role must be machine or listener')
    raw = decode_piece(body)
    received, seq = vault.add_intake_piece(session, role, raw)
    if received > MAX_TRACK_BYTES:
        raise ValueError('track exceeds byte ceiling')
    return {'session': session, 'role': role, 'seq': seq,
            'piece_bytes': len(raw), 'track_bytes': received}


def _build_track(vault, session_id, role, row):
    _, track, ticks_per_second, origin_us, received, state = row
    if state != 'finished':
        raise Conflict(f'{role} track is not finished')
    ref = track_metadata({'track': track, 'role': role,
                          'ticks_per_second': ticks_per_second, 'origin_us': origin_us})
    return import_stream(ref, vault.intake_pieces(session_id, role), received)


def intake_finish(vault, body):
    """Mark a track complete, or seal the session and run the full case pipeline."""
    session = key(body.get('session'), 'session')
    record, tracks = vault.get_intake(session)
    case, use, tolerance_us, consent_json, supplemental_json, state = record
    role = body.get('role')
    if role is not None:
        if role not in ('machine', 'listener'):
            raise ValueError('finish role must be machine or listener')
        vault.finish_intake_track(session, role)
        return intake_status(vault, body)
    if state == 'sealed':
        return vault.index(case)
    open_track = next((item[0] for item in tracks if item[5] != 'finished'), None)
    if open_track is not None:
        raise Conflict(f'{open_track} track still receives pieces')
    machine = _build_track(vault, session, 'machine', next(row for row in tracks if row[0] == 'machine'))
    listener = _build_track(vault, session, 'listener', next(row for row in tracks if row[0] == 'listener'))
    sheet = agreement(json.loads(consent_json))
    if supplemental_json is not None:
        sheet = restrict(sheet, intersection=agreement(json.loads(supplemental_json)))
    draft = prepare(case, machine, listener, sheet, use, tolerance_us)
    vault.deposit(draft)
    vault.seal_intake(session)
    return vault.index(case)


def intake_status(vault, body):
    session = key(body.get('session'), 'session')
    record, tracks = vault.get_intake(session)
    case, use, tolerance_us, consent_json, supplemental_json, state = record
    return {'session': session, 'case': case, 'purpose': use, 'tolerance_us': tolerance_us,
            'state': state,
            'tracks': [{'role': role, 'track': track, 'ticks_per_second': hz,
                        'origin_us': origin, 'received_bytes': received, 'state': track_state}
                       for role, track, hz, origin, received, track_state in tracks]}
