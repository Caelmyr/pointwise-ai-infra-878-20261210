from fractions import Fraction
from itertools import permutations
import unittest
from voices.captions.cells import cue_wire
from voices.captions.service import import_track
from voices.clock.coverage import coverage, subtract
from voices.clock.service import align, explain_timing
from voices.desk.rehearsal import packet


def track(role, intervals, hz=1, origin=0):
    raw = b''.join(cue_wire(key, 'li', begin, end, '话') for key, begin, end in intervals)
    return import_track(packet(role[0], role, hz, raw, 7, origin=origin))


class TestClock(unittest.TestCase):
    def test_rational_alignment_from_different_track_clocks(self):
        transcript = track('machine', [('x', 1, 4)], 3, -10)
        calibration = track('listener', [('y', 2, 8)], 6, -10)
        match, = align(transcript, calibration)
        self.assertEqual(match.overlap, 1_000_000)
        self.assertEqual(explain_timing(match)['delta_us'], [[0, 1], [0, 1]])
        self.assertEqual(match.listener.begin, Fraction(999970, 3))

    def test_edge_touch_is_missing(self):
        machine = track('machine', [('x', 0, 2)])
        listener = track('listener', [('y', 2, 3)])
        match, = align(machine, listener)
        self.assertIsNone(match.machine)
        self.assertEqual(match.overlap, 0)

    def test_rank_ties_are_independent_of_record_order(self):
        records = [('k', 4, 8), ('a', 4, 8), ('b', 3, 7)]
        listener = track('listener', [('meet', 4, 7)])
        for ordering in permutations(records):
            result, = align(track('machine', ordering), listener)
            self.assertEqual(result.machine.cue.cue, 'a')
            self.assertEqual(result.overlap, 3_000_000)

    def test_separate_listener_speech_can_share_machine_cue(self):
        machine = track('machine', [('x', 1, 9)])
        listener = track('listener', [('y', 1, 3), ('q', 3, 6), ('s', 6, 9)])
        matches = align(machine, listener)
        self.assertEqual([item.machine.cue.cue for item in matches], ['x'] * 3)
        self.assertEqual([item.ref[1] for item in matches], ['y', 'q', 's'])

    def test_coverage_counts_overlapping_reference_once(self):
        machine = track('machine', [('x', 4, 9)])
        listener = track('listener', [('y', 1, 5), ('q', 3, 8), ('s', 10, 12)])
        result = coverage(machine, listener)
        self.assertEqual(result['listener_us'], [9_000_000, 1])
        self.assertEqual(result['matched_us'], [4_000_000, 1])
        self.assertEqual(result['machine_extra_us'], [1_000_000, 1])
        self.assertEqual(result['longest_listener_gap'], [[1_000_000, 1], [4_000_000, 1]])

    def test_subtraction_preserves_right_interval_across_left_gap(self):
        self.assertEqual(subtract([(1, 3), (4, 7), (15, 19)], [(2, 5), (16, 17)]),
                         [(1, 2), (5, 7), (15, 16), (17, 19)])
