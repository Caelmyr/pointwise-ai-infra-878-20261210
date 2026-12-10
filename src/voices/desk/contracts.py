from ..captions.contracts import key
from ..consent.service import purpose


ACTIONS = {
    'permissions': 'Preview cue visibility before building a case',
    'prepare': 'Compare the two tracks and deposit a discrepancy case',
    'index': 'Read the sealed discrepancy index and current availability',
    'window': 'Collect one original wire window under its purpose',
    'withdraw': 'Erase original windows for a withdrawn speaker',
    'intake_open': 'Open a streaming intake session fed by byte pieces',
    'intake_feed': 'Append one received byte piece to an intake track',
    'intake_finish': 'Finish an intake track or seal the session into a case',
    'intake_status': 'Inspect the received bytes and state of an intake session',
    'handover_collect': 'Create a quota-limited handover manifest for a case',
    'handover_pickup': 'Pick up the issued handover bytes and current gaps',
    'handover_review': 'Recompute findings from delivered bytes or show manual ranges',
}


def identify(body):
    if not isinstance(body, dict):
        raise ValueError('request must be a JSON object')
    return key(body.get('case'), 'case')


def window_request(body):
    return (identify(body), key(body.get('track'), 'track'), key(body.get('cue'), 'cue'),
            purpose(body.get('purpose')))
