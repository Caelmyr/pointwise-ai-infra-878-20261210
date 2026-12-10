from .contracts import LABELS, PURPOSES, Agreement, Decision, Grant, Level
from ..captions.contracts import key


def purpose(value):
    if value not in PURPOSES:
        raise ValueError('invalid access purpose')
    return value


def agreement(body):
    if not isinstance(body, dict) or set(body) != {'serial', 'grants'}:
        raise ValueError('consent sheet needs serial and grants')
    if not isinstance(body['grants'], dict) or len(body['grants']) > 1000:
        raise ValueError('grants must be an object with at most 1000 speakers')
    grants = {}
    for speaker, declarations in body['grants'].items():
        key(speaker, 'speaker')
        if not isinstance(declarations, dict):
            raise ValueError('speaker grant must map purposes to levels')
        purposes = {}
        for use, label in declarations.items():
            purpose(use)
            if not isinstance(label, str) or label not in LABELS:
                raise ValueError('consent level must be none, index, or window')
            purposes[use] = LABELS[label]
        grants[speaker] = Grant(speaker, purposes)
    return Agreement(key(body['serial'], 'consent serial'), grants)


def decision(sheet, speaker, use, withdrawn=frozenset()):
    purpose(use)
    if speaker in withdrawn:
        return Decision(Level.NONE, 'withdrawn')
    grant = sheet.grants.get(speaker)
    if grant is None or use not in grant.purposes:
        return Decision(Level.NONE, 'unlisted')
    tier = grant.purposes[use]
    return Decision(tier, 'denied' if tier == Level.NONE else 'granted')


def restrict(sheet, *, intersection):
    """Narrow a use grant using the same speaker's companion agreement."""
    grants = {}
    for speaker, grant in sheet.grants.items():
        peer = intersection.grants.get(speaker)
        if peer is None:
            continue
        levels = {}
        for use, tier in grant.purposes.items():
            peer_tier = peer.purposes.get(use, Level.NONE)
            levels[use] = min(tier, peer_tier)
        grants[speaker] = Grant(speaker, levels)
    return Agreement(f'{sheet.serial}&{intersection.serial}', grants)
