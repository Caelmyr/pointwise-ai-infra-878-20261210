"""End-to-end acceptance run for quota handover and pickup review.

Usage: python3 -I scripts/acceptance/run_acceptance.py

The runner exercises the real HTTP workbench and restarts the service between
phases, exactly as the archive workstation would:

  1. three identical intakes of the same dual-track case - whole stream, pieces
     split at a DLE control escape, pieces split inside a UTF-8 hanzi - must
     seal byte-identical summaries; a truncated tail leaves a diagnostic and
     never becomes a witness;
  2. a quota handover (160 bytes) large enough for the complete timing witness
     (l1, both tracks) but too small for every permitted window;
  3. service restart, then pickup/review over HTTP showing exactly which bytes
     arrived and which findings can be recomputed;
  4. withdrawal of speaker wang, then pickup/review again: the retained summary
     still verifies, the issued wang window reports as withdrawn, and zhao's
     windows plus the index-only cue remain available.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from base64 import b64decode, b64encode
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))

from voices.captions.cells import cue_wire  # noqa: E402
from voices.wire.contracts import DLE  # noqa: E402

CASE_DIR = ROOT / 'sample_data' / 'handover_case'
PURPOSE = 'research-desk'
# 205 bytes covers l1 (36+40) and l2 (41+43) completely plus l3's listener
# frame (41), but not l3's 43-byte machine frame: the quota demonstrably cuts
# inside a finding, leaving one window for manual judgement.
QUOTA = 205
HANDOVER = 'parcel-1'


def post(url, payload):
    request = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode('utf-8'))


def wait_for_port(port):
    deadline = time.time() + 15
    while time.time() < deadline:
        with socket.socket() as probe:
            if probe.connect_ex(('127.0.0.1', port)) == 0:
                return
        time.sleep(0.1)
    raise RuntimeError('workbench did not start')


def start(db, port):
    env = os.environ | {'PYTHONPATH': str(ROOT / 'src')}
    process = subprocess.Popen(
        [sys.executable, '-m', 'voices', '--db', str(db), 'serve', '--port', str(port)],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    wait_for_port(port)
    return process


def stop(process):
    process.terminate()
    process.wait(timeout=10)


def cuts_at(raw, positions):
    return [raw[a:b] for a, b in zip((0, *positions), (*positions, len(raw))) if b > a]


def split_at_dle(raw):
    """Cut immediately before/after every DLE so a control escape straddles pieces."""
    positions = sorted({index for index, byte in enumerate(raw) if byte == DLE}
                       | {index + 1 for index, byte in enumerate(raw) if byte == DLE})
    return cuts_at(raw, positions)


def split_inside_hanzi(raw):
    """Cut in the middle of every multi-byte UTF-8 sequence."""
    positions, index = [], 0
    while index < len(raw):
        lead = raw[index]
        width = 2 if 0xC0 <= lead < 0xE0 else 3 if 0xE0 <= lead < 0xF0 else 1
        if width > 1:
            positions.append(index + 1)
        index += width
    return cuts_at(raw, positions)


def feed_session(base, session, case_id, body, splitter):
    post(f'{base}/api/intake_open', {
        'session': session, 'case': case_id, 'purpose': PURPOSE,
        'tolerance_us': body['tolerance_us'], 'consent': body['consent'],
        'machine': {k: v for k, v in body['machine'].items() if k != 'chunks'},
        'listener': {k: v for k, v in body['listener'].items() if k != 'chunks'}})
    for role in ('machine', 'listener'):
        raw = b''.join(b64decode(piece) for piece in body[role]['chunks'])
        for piece in splitter(raw):
            status, reply = post(f'{base}/api/intake_feed',
                                 {'session': session, 'role': role,
                                  'piece': b64encode(piece).decode('ascii')})
            assert status == 200, reply
        status, reply = post(f'{base}/api/intake_finish', {'session': session, 'role': role})
        assert status == 200, reply
    status, sealed = post(f'{base}/api/intake_finish', {'session': session})
    assert status == 200, sealed
    return sealed


def main():
    body = json.loads((CASE_DIR / 'case.json').read_text())
    raw_machine = b''.join(b64decode(p) for p in body['machine']['chunks'])
    raw_listener = b''.join(b64decode(p) for p in body['listener']['chunks'])
    work = Path(tempfile.mkdtemp(prefix='acceptance-'))
    db = work / 'desk.sqlite3'
    port = 18777
    base = f'http://127.0.0.1:{port}'
    report = []

    def log(title, value):
        report.append((title, value))
        print(f'\n=== {title} ===')
        print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))

    server = start(db, port)
    try:
        # Phase 1: three intake styles must be equivalent.
        whole = feed_session(base, 's-whole', 'riverside-1964', body,
                             lambda raw: [raw])
        escape = feed_session(base, 's-escape', 'riverside-1964', body, split_at_dle)
        hanzi = feed_session(base, 's-hanzi', 'riverside-1964', body, split_inside_hanzi)
        hashes = {name: reply['summary_sha256'] for name, reply in
                  (('whole', whole), ('escape', escape), ('hanzi', hanzi))}
        log('phase1_summary_hashes', hashes)
        assert len(set(hashes.values())) == 1

        # Phase 1b: truncated tail frame -> diagnostic, never a witness.
        truncated = raw_machine + cue_wire('m9', 'zhao', 9000, 9100, '残缺帧')[:7]
        post(f'{base}/api/intake_open', {
            'session': 's-broken', 'case': 'riverside-broken', 'purpose': PURPOSE,
            'tolerance_us': body['tolerance_us'], 'consent': body['consent'],
            'machine': {k: v for k, v in body['machine'].items() if k != 'chunks'},
            'listener': {k: v for k, v in body['listener'].items() if k != 'chunks'}})
        for piece in split_inside_hanzi(truncated):
            post(f'{base}/api/intake_feed', {'session': 's-broken', 'role': 'machine',
                                             'piece': b64encode(piece).decode('ascii')})
        post(f'{base}/api/intake_finish', {'session': 's-broken', 'role': 'machine'})
        for piece in split_inside_hanzi(raw_listener):
            post(f'{base}/api/intake_feed', {'session': 's-broken', 'role': 'listener',
                                             'piece': b64encode(piece).decode('ascii')})
        post(f'{base}/api/intake_finish', {'session': 's-broken', 'role': 'listener'})
        _, broken = post(f'{base}/api/intake_finish', {'session': 's-broken'})
        machine_diags = broken['summary']['intake']['transcriber-tape']['diagnostics']
        tail = next(item for item in machine_diags if item['code'] == 'unfinished_frame')
        log('phase1_truncated_tail_diagnostic', tail)
        assert tail['start'] == len(raw_machine)
        assert all(w['cue'] != 'm9' for f in broken['summary']['findings'] for w in f['references'])

        # Phase 2: quota handover.
        status, handover = post(f'{base}/api/handover_collect', {
            'case': 'riverside-1964', 'handover': HANDOVER,
            'purpose': PURPOSE, 'quota_bytes': QUOTA})
        assert status == 200, handover
        manifest = handover['manifest']
        log('phase2_handover_manifest', {
            'quota_bytes': manifest['quota_bytes'],
            'quota_used_bytes': manifest['quota_used_bytes'],
            'quota_remaining_bytes': manifest['quota_remaining_bytes'],
            'issued': [(w['track'], w['cue']) for row in manifest['findings']
                       for w in row['issued_windows']],
            'skipped': [(w['track'], w['cue'], w['reason']) for w in manifest['skipped_windows']],
            'findings': [{'finding': row['finding'], 'intended': row['intended_review'],
                          'achieved': row['achieved_review']} for row in manifest['findings']]})
    finally:
        stop(server)

    # Phase 3: restart the service, then pick up and review.
    server = start(db, port)
    try:
        _, pickup = post(f'{base}/api/handover_pickup',
                         {'case': 'riverside-1964', 'handover': HANDOVER, 'purpose': PURPOSE})
        log('phase3_pickup_after_restart', {
            'received_count': pickup['received_count'], 'received_bytes': pickup['received_bytes'],
            'missing_count': pickup['missing_count'],
            'windows': [{'track': w['track'], 'cue': w['cue'], 'range': [w['start'], w['end']],
                         'bytes': w['bytes']} for w in pickup['windows']]})
        # The delivered bytes must be exact slices of the original track streams.
        originals = {'transcriber-tape': raw_machine, 'monitor-tape': raw_listener}
        for window in pickup['windows']:
            exact = originals[window['track']][window['start']:window['end']]
            assert b64decode(window['base64']) == exact
        _, review = post(f'{base}/api/handover_review',
                         {'case': 'riverside-1964', 'handover': HANDOVER, 'purpose': PURPOSE})
        log('phase3_review_after_restart', {
            'review_counts': review['review_counts'],
            'findings': [{'finding': item['finding'], 'status': item['review_status'],
                          'kinds': item['kinds'],
                          'timing': item['detail'].get('timing'),
                          'manual_ranges': item['detail'].get('ranges_for_manual_judgement')}
                         for item in review['findings']]})
        timing = next(item for item in review['findings'] if item['finding'] == 'l1')
        assert timing['review_status'] == 'source'
        assert timing['detail']['timing']['delta_us'] == [[150000, 1], [150000, 1]]

        # Phase 4: withdraw wang and re-run pickup/review.
        _, erasure = post(f'{base}/api/withdraw',
                          {'case': 'riverside-1964', 'speaker': 'wang'})
        log('phase4_withdrawal', erasure)
        _, pickup2 = post(f'{base}/api/handover_pickup',
                          {'case': 'riverside-1964', 'handover': HANDOVER, 'purpose': PURPOSE})
        _, review2 = post(f'{base}/api/handover_review',
                          {'case': 'riverside-1964', 'handover': HANDOVER, 'purpose': PURPOSE})
        _, index_after = post(f'{base}/api/index', {'case': 'riverside-1964'})
        log('phase4_pickup_after_withdrawal', {
            'received_count': pickup2['received_count'], 'missing_count': pickup2['missing_count'],
            'missing': pickup2['missing_windows']})
        log('phase4_review_after_withdrawal', {
            'review_counts': review2['review_counts'],
            'findings': [{'finding': item['finding'], 'status': item['review_status'],
                          'missing': item['detail'].get('missing'),
                          'available_ranges': item['detail'].get('available_ranges')}
                         for item in review2['findings']],
            'summary_digest_unchanged': index_after['summary_sha256'] == hashes['whole']})
        assert pickup2['missing_windows'][0]['speaker'] == 'wang'
        assert any(item['review_status'] == 'absent' for item in review2['findings'])
        assert index_after['summary_sha256'] == hashes['whole']
    finally:
        stop(server)
    print('\nACCEPTANCE OK')


if __name__ == '__main__':
    main()
