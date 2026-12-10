from dataclasses import replace
from fractions import Fraction
import unittest
from voices.captions.cells import cue_wire
from voices.captions.service import import_track
from voices.clock.service import align
from voices.consent.rules import agreement
from voices.desk.rehearsal import packet, sample
from voices.findings.compare import classify, compare_text
from voices.findings.handback import inspect_original
from voices.findings.service import prepare


def local_case():
    value = sample()
    machine = import_track(value['machine'])
    listener = import_track(value['listener'])
    return value, machine, listener, agreement(value['consent'])


class TestFindings(unittest.TestCase):
    def test_same_case_has_two_real_review_modes(self):
        body, machine, listener, sheet = local_case()
        draft = prepare('sample', machine, listener, sheet, body['purpose'], 80000)
        first, second, third = draft.header['findings']
        self.assertEqual(first['kinds'], ['timing', 'speaker'])
        self.assertEqual(first['timing']['delta_us'], [[150000, 1], [150000, 1]])
        self.assertEqual(second['kinds'], ['text'])
        self.assertEqual(third['review'], 'index')
        self.assertIsNone(third['timing'])
        self.assertEqual(len(draft.windows), 4)

    def test_text_normalization_preserves_word_boundaries(self):
        self.assertEqual(compare_text('Ａ  Café'), compare_text('a\tCAFE\u0301'))
        self.assertNotEqual(compare_text('ab cd'), compare_text('abc d'))

    def test_tolerance_equality_not_flagged(self):
        _, machine, listener, _ = local_case()
        first = align(machine, listener)[0]
        self.assertEqual(classify(first, Fraction(150000)), ('speaker',))

    def test_missing_reference_retains_only_existing_cue(self):
        body, machine, _, sheet = local_case()
        raw = cue_wire('far', 'ida', 100, 105, '晚班')
        listener = import_track(packet('extra', 'listener', 1, raw, 1))
        draft = prepare('sample', machine, listener, sheet, body['purpose'], 0)
        row, = draft.header['findings']
        self.assertEqual(row['kinds'], ['missing'])
        self.assertEqual([window.cue for window in draft.windows], ['far'])

    def test_shared_machine_window_is_counted_once(self):
        body = sample()
        left = cue_wire('solo', 'ida', 1, 9, '甲')
        right = cue_wire('a', 'ida', 2, 4, '乙') + cue_wire('b', 'ida', 4, 7, '丙')
        machine = import_track(packet('machine', 'machine', 1, left, 32))
        listener = import_track(packet('listener', 'listener', 1, right, 32))
        draft = prepare('shared', machine, listener, agreement(body['consent']), body['purpose'], 0)
        self.assertEqual(draft.header['window_bytes'], len(left + right))
        self.assertEqual(draft.header['evidence_inventory']['shared_window_demands'], 1)

    def test_collection_runs_decoder_and_validates_digest(self):
        body, machine, listener, sheet = local_case()
        draft = prepare('sample', machine, listener, sheet, body['purpose'], 80000)
        witness = next(item for item in draft.windows if item.cue == 'm1')
        report = inspect_original(witness, body['machine'])
        self.assertEqual(report['decoded']['begin_us'], [1150000, 1])
        self.assertIn('\x1e', report['decoded']['text'])
        changed = replace(witness, raw=b'q' + witness.raw[1:])
        with self.assertRaisesRegex(ValueError, 'digest'):
            inspect_original(changed, body['machine'])
