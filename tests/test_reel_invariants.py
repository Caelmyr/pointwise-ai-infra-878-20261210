from base64 import b64decode
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from voices.captions.cells import cue_wire
from voices.captions.service import import_track
from voices.clock.coverage import coverage
from voices.clock.service import align
from voices.consent.rules import agreement
from voices.desk.rehearsal import packet, sample
from voices.desk.service import Workbench
from voices.findings.service import prepare
from voices.vault.contracts import Missing
from voices.wire.service import encode, parse


def track(role, key, intervals, hz, origin):
    raw = b''.join(cue_wire(cue, 'li', lo, hi, text) for cue, lo, hi, text in intervals)
    return import_track(packet(key, role, hz, raw, 11, origin=origin))


def synthetic_records(count, rng):
    for pos in range(count):
        begin = rng.randrange(30)
        end = begin + rng.randrange(1, 10)
        yield f'a{pos:02}', begin, end, '字'


def raw_interval(ref, cue):
    return (Fraction(cue.lo * 1000000, ref.ticks_per_second) + ref.origin_us,
            Fraction(cue.hi * 1000000, ref.ticks_per_second) + ref.origin_us)


def direct_matches(machine, listener):
    results = {}
    for left in listener.cues:
        start, stop = raw_interval(listener.ref, left)
        candidates = []
        for right in machine.cues:
            low, high = raw_interval(machine.ref, right)
            distance = min(high, stop) - max(low, start)
            if distance > 0:
                candidates.append((-distance, abs(start - low), right.cue))
        if candidates:
            winner = min(candidates)
            results[left.cue] = (winner[2], -winner[0])
        else:
            results[left.cue] = (None, 0)
    return results


def runtime_matches(result):
    return {m.listener.cue.cue: (m.machine.cue.cue if m.machine else None, m.overlap)
            for m in result}


class TestReelInvariants(unittest.TestCase):
    def test_sweep_matches_independent_exhaustive_oracle(self):
        rng = Random(4003)
        for iteration in range(18):
            with self.subTest(iteration=iteration):
                first_clock = rng.randrange(1, 25)
                second_clock = rng.randrange(1, 25)
                machine = track('machine', 'a', synthetic_records(14, rng), first_clock, -19)
                listener = track('listener', 'b', synthetic_records(9, rng), second_clock, 73)
                self.assertEqual(runtime_matches(align(machine, listener)), direct_matches(machine, listener))

    def test_coverage_agrees_with_discrete_cell_oracle(self):
        rng = Random(223)
        for iteration in range(20):
            first = tuple(synthetic_records(5, rng))
            second = tuple(synthetic_records(6, rng))
            timeline_m = {tick for _, lo, hi, _ in first for tick in range(lo, hi)}
            timeline_l = {tick for _, lo, hi, _ in second for tick in range(lo, hi)}
            machine = track('machine', 'a', first, 1_000_000, 0)
            listener = track('listener', 'b', second, 1_000_000, 0)
            report = coverage(machine, listener)
            with self.subTest(iteration=iteration):
                self.assertEqual(report['matched_us'], [len(timeline_l & timeline_m), 1])
                self.assertEqual(report['listener_uncovered_us'], [len(timeline_l - timeline_m), 1])
                self.assertEqual(report['machine_extra_us'], [len(timeline_m - timeline_l), 1])

    def test_encoded_frame_slices_reproduce_original_cells(self):
        rng = Random(109)
        inputs = [(rng.randbytes(9), rng.randbytes(5), b'\x10\x1f\x1e') for _ in range(31)]
        raw_witnesses = [encode(cells) for cells in inputs]
        raw = b''.join(raw_witnesses)
        chunks = [raw[pos:pos + 7] for pos in range(0, len(raw), 7)]
        outcome = parse(chunks)
        self.assertEqual(outcome.received, len(raw))
        self.assertFalse(outcome.diagnostics)
        start = 0
        for index, (frame, wire) in enumerate(zip(outcome.frames, raw_witnesses)):
            self.assertEqual(frame.start, start)
            self.assertEqual(frame.wire, wire)
            self.assertEqual(frame.cells, inputs[index])
            self.assertEqual(frame.end, start + len(wire))
            start = frame.end
        self.assertEqual(len(outcome.frames), len(inputs))
        self.assertEqual(start, len(raw))

    def test_permission_lessening_never_adds_raw_witnesses(self):
        base = sample()
        machine = import_track(base['machine'])
        listener = import_track(base['listener'])
        initial = prepare('station', machine, listener, agreement(base['consent']), base['purpose'], 80000)
        for cut in ('ida', 'li', 'anon'):
            data = deepcopy(base['consent'])
            data['grants'][cut]['research-desk'] = 'none'
            scoped = prepare('station', machine, listener, agreement(data), base['purpose'], 80000)
            original_keys = {(w.track, w.cue) for w in initial.windows if w.speaker != cut}
            current_keys = {(w.track, w.cue) for w in scoped.windows}
            with self.subTest(cut=cut):
                self.assertEqual(current_keys, original_keys)
                self.assertLessEqual(scoped.header['window_bytes'], initial.header['window_bytes'])
                self.assertEqual(scoped.header['kind_counts'], initial.header['kind_counts'])

    def test_observed_windows_are_exact_slices_not_reencoded_text(self):
        body = sample()
        originals = {body[role]['track']: b''.join(b64decode(piece) for piece in body[role]['chunks'])
                     for role in ('machine', 'listener')}
        with TemporaryDirectory() as directory:
            store = Workbench(Path(directory) / 'case.sqlite3')
            index = store.prepare(body)
            collected = Counter()
            for line in index['summary']['findings']:
                for reference in line['references']:
                    if reference['visibility'] != 'window':
                        continue
                    key = {'case': body['case'], 'purpose': body['purpose'],
                           'track': reference['track'], 'cue': reference['cue']}
                    window = store.window(key)
                    decoded = b64decode(window['base64'])
                    self.assertEqual(decoded, originals[key['track']][window['start']:window['end']])
                    self.assertEqual(reference['sha256'], sha256(decoded).hexdigest())
                    collected[(key['track'], key['cue'])] = len(decoded)
            self.assertEqual(sum(collected.values()), index['available_bytes'])

    def test_summary_hash_is_stable_across_restart_and_separate_withdrawals(self):
        with TemporaryDirectory() as directory:
            body = sample()
            path = Path(directory) / 'case.sqlite3'
            case = {'case': body['case']}
            baseline = Workbench(path).prepare(body)
            body_json = json.dumps(baseline['summary'], sort_keys=True, ensure_ascii=False, separators=(',', ':'))
            self.assertEqual(baseline['summary_sha256'], sha256(body_json.encode()).hexdigest())
            size_left = baseline['available_bytes']
            for person in ('ida', 'li', 'anon'):
                report = Workbench(path).withdraw(case | {'speaker': person})
                size_left -= report['bytes_deleted']
                refreshed = Workbench(path).index(case)
                self.assertEqual(refreshed['available_bytes'], size_left)
                self.assertEqual(refreshed['summary'], baseline['summary'])
                self.assertEqual(refreshed['summary_sha256'], baseline['summary_sha256'])
            self.assertEqual(size_left, 0)
            with self.assertRaises(Missing):
                Workbench(path).window(case | {'track': 'monitor-tape', 'cue': 'l1', 'purpose': body['purpose']})

    def test_roles_are_scoped_even_when_both_use_the_same_cue_key(self):
        fixture = sample()
        m = cue_wire('s1', 'li', 10, 20, '改稿')
        l = cue_wire('s1', 'li', 10, 20, '校听')
        data = fixture | {'machine': packet('transcriber', 'machine', 10, m, 1),
                          'listener': packet('reference', 'listener', 10, l, 3)}
        with TemporaryDirectory() as directory:
            app = Workbench(Path(directory) / 'scoped.sqlite3')
            case = app.prepare(data)
            self.assertEqual(case['available_count'], 2)
            expectation = {'transcriber': m, 'reference': l}
            for source, raw in expectation.items():
                request = {'case': data['case'], 'purpose': data['purpose'], 'track': source, 'cue': 's1'}
                result = app.window(request)
                self.assertEqual(b64decode(result['base64']), raw)
                self.assertEqual(result['track'], source)
                self.assertEqual(result['start'], 0)

    def test_truncating_following_frame_cannot_replace_previous_evidence(self):
        first = cue_wire('x', 'li', 4, 10, '有效\x1e尾')
        next_frame = cue_wire('y', 'li', 11, 18, '未完\x10稿')
        for size in range(1, len(next_frame)):
            with self.subTest(prefix=size):
                track_body = packet('m', 'machine', 10, first + next_frame[:size], 1)
                loaded = import_track(track_body)
                self.assertEqual(len(loaded.cues), 1)
                self.assertEqual(loaded.windows[('m', 'x')], first)
                self.assertEqual(loaded.diagnostics[0]['start'], len(first))
                self.assertEqual(loaded.diagnostics[0]['end'], len(first) + size)

    def test_intersected_agreement_never_retains_index_bytes(self):
        body = sample()
        body['supplemental_consent'] = {'serial': 'limited', 'grants': {
            'ida': {'research-desk': 'window'}, 'li': {'research-desk': 'index'},
            'anon': {'research-desk': 'index'}}}
        with TemporaryDirectory() as directory:
            app = Workbench(Path(directory) / 'limited.sqlite3')
            case = app.prepare(body)
            self.assertEqual(case['available_count'], 1)
            self.assertEqual(case['summary']['window_bytes'], 38)
            result = app.window({'case': body['case'], 'track': 'desk-tape', 'cue': 'm1',
                                 'purpose': body['purpose']})
            self.assertEqual(len(b64decode(result['base64'])), 38)
            for track_id, cue_key in [('monitor-tape', 'l1'), ('desk-tape', 'm2'), ('monitor-tape', 'l2')]:
                query = {'case': body['case'], 'track': track_id, 'cue': cue_key, 'purpose': body['purpose']}
                with self.assertRaises(Missing):
                    app.window(query)

    def test_diagnostics_partition_all_unaccepted_bytes(self):
        wire1 = cue_wire('x1', 'li', 5, 8, '保留')
        wire2 = cue_wire('x2', 'li', 9, 12, '保留二')
        rejected = ((b'\x10Xskip\x1e', 'bad_quote'), (b'abc\x1e', 'cell_count'),
                    (b'unfinished', 'unfinished_frame'))
        source = rejected[0][0] + wire1 + rejected[1][0] + wire2 + rejected[2][0]
        output = import_track(packet('transcribed', 'machine', 10, source, 3))
        for diag, (raw, code) in zip(output.diagnostics, rejected):
            self.assertEqual(diag['code'], code)
            self.assertEqual(source[diag['start']:diag['end']], raw)
        accepted = sum(len(window) for window in output.windows.values())
        excluded = sum(item['end'] - item['start'] for item in output.diagnostics)
        self.assertEqual(accepted + excluded, len(source))
