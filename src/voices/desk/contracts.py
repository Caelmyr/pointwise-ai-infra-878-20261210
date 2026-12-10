from ..captions.contracts import key
from ..consent.service import purpose


ACTIONS = {
    'permissions': 'Preview cue visibility before building a case',
    'prepare': 'Compare the two tracks and deposit a discrepancy case',
    'index': 'Read the sealed discrepancy index and current availability',
    'window': 'Collect one original wire window under its purpose',
    'withdraw': 'Erase original windows for a withdrawn speaker',
}


def identify(body):
    if not isinstance(body, dict):
        raise ValueError('request must be a JSON object')
    return key(body.get('case'), 'case')


def window_request(body):
    return (identify(body), key(body.get('track'), 'track'), key(body.get('cue'), 'cue'),
            purpose(body.get('purpose')))
