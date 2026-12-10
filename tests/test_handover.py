from base64 import b64decode
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from voices.desk.rehearsal import sample
from voices.desk.service import Workbench
from voices.handover.service import allocate
from voices.vault.contracts import Conflict, Missing


class TestHandover(unittest.TestCase):
    def setUp(self):
        self.room = TemporaryDirectory()
        self.addCleanup(self.room.cleanup)
        self.db = Path(self.room.name) / 'handover.sqlite3'
        self.desk = Workbench(self.db)
        self.body = sample()
        self.case = self.body['case']
        self.index = self.desk.prepare(self.body)
        self.header = self.index['summary']

    def _collect(self, quota, handover='parcel-1', purpose=None):
        return self.desk.handover_collect(
            {'case': self.case, 'handover': handover,
             'purpose': purpose or self.body['purpose'], 'quota_bytes': quota})

    def test_allocation_is_whole_window_and_deterministic(self):
        demand = sum(ref['end'] - ref['start']
                     for finding in self.header['findings']
                     for ref in finding['references'] if ref['visibility'] == 'window')
        full = self._collect(demand)['manifest']
        self.assertEqual(full['quota_used_bytes'], demand)
        self.assertEqual(full['quota_remaining_bytes'], 0)
        self.assertEqual(full['skipped_count'], 0)
        self.assertTrue(all(row['achieved_review'] == row['intended_review']
                            for row in full['findings']))
        # Re-issuing with the same id and terms is idempotent; changing terms conflicts.
        again = self._collect(demand)
        self.assertEqual(again['manifest_sha256'], self._collect(demand)['manifest_sha256'])
        with self.assertRaises(Conflict):
            self._collect(demand - 1, handover='parcel-1')

    def test_quota_shortfall_skips_whole_windows_and_records_consequences(self):
        # One frame fits, the next does not: it is skipped whole and exhausts the quota.
        first_size = 33
        result = self._collect(first_size)['manifest']
        self.assertEqual(result['quota_used_bytes'], first_size)
        self.assertEqual(result['issued_count'], 1)
        self.assertGreater(result['skipped_count'], 0)
        self.assertTrue(all(item['reason'] == 'quota_exhausted' for item in result['skipped_windows']))
        affected = [row for row in result['findings'] if row['skipped_windows']]
        self.assertTrue(affected)
        self.assertTrue(any(row['intended_review'] == 'source' and row['achieved_review'] == 'index'
                            for row in affected))

    def test_pickup_returns_exact_original_slices(self):
        manifest = self._collect(100)['manifest']
        pickup = self.desk.handover_pickup(
            {'case': self.case, 'handover': 'parcel-1', 'purpose': self.body['purpose']})
        originals = {self.body[role]['track']:
                     b''.join(b64decode(p) for p in self.body[role]['chunks'])
                     for role in ('machine', 'listener')}
        self.assertEqual(pickup['received_bytes'], manifest['quota_used_bytes'])
        for window in pickup['windows']:
            exact = originals[window['track']][window['start']:window['end']]
            self.assertEqual(b64decode(window['base64']), exact)
            self.assertEqual(window['bytes'], window['end'] - window['start'])

    def test_full_handover_recomputes_timing_and_text_from_delivered_bytes(self):
        demand = self.header['window_bytes']
        self._collect(demand, handover='full')
        review = self.desk.handover_review(
            {'case': self.case, 'handover': 'full', 'purpose': self.body['purpose']})
        statuses = set(review['review_counts'])
        self.assertIn('source', statuses)
        self.assertNotIn('absent', statuses)
        timing = next(item for item in review['findings'] if 'timing' in item['kinds'])
        self.assertEqual(timing['detail']['timing']['delta_us'], [[150000, 1], [150000, 1]])
        text = next(item for item in review['findings'] if 'text' in item['kinds'])
        self.assertFalse(text['detail']['text']['normalized_equals'])
        self.assertIn('码头', text['detail']['text']['decoded']['monitor-tape:l2'])
        self.assertIn('渡口', text['detail']['text']['decoded']['desk-tape:m2'])

    def test_partial_handover_gives_manual_ranges_not_pretended_recomputation(self):
        self._collect(33, handover='partial')
        review = self.desk.handover_review(
            {'case': self.case, 'handover': 'partial', 'purpose': self.body['purpose']})
        limited = next(item for item in review['findings'] if item['review_status'] == 'index')
        ranges = limited['detail']['ranges_for_manual_judgement']
        self.assertTrue(ranges)
        self.assertTrue(all('sha256' in item and item['range'][1] > item['range'][0] for item in ranges))
        self.assertNotIn('timing', limited['detail'])

    def test_withdrawal_is_visible_at_pickup_and_review_but_summary_stays_sealed(self):
        demand = self.header['window_bytes']
        self._collect(demand, handover='full')
        before = self.desk.index({'case': self.case})
        erasure = self.desk.withdraw({'case': self.case, 'speaker': 'li'})
        self.assertGreater(erasure['bytes_deleted'], 0)
        pickup = self.desk.handover_pickup(
            {'case': self.case, 'handover': 'full', 'purpose': self.body['purpose']})
        self.assertEqual(pickup['missing_count'], erasure['windows_deleted'])
        self.assertTrue(all(item['status'] == 'withdrawn' for item in pickup['missing_windows']))
        self.assertEqual(pickup['missing_bytes'], erasure['bytes_deleted'])
        review = self.desk.handover_review(
            {'case': self.case, 'handover': 'full', 'purpose': self.body['purpose']})
        self.assertIn('absent', review['review_counts'])
        absent = next(item for item in review['findings'] if item['review_status'] == 'absent')
        self.assertTrue(absent['detail']['missing'])
        after = self.desk.index({'case': self.case})
        self.assertEqual(after['summary_sha256'], before['summary_sha256'])
        # Other licensed data remains collectible through the ordinary window route.
        surviving = self.desk.window(
            {'case': self.case, 'track': 'desk-tape', 'cue': 'm1', 'purpose': self.body['purpose']})
        self.assertTrue(surviving['base64'])

    def test_purpose_controls_every_handover_route(self):
        self._collect(50)
        request = {'case': self.case, 'handover': 'parcel-1', 'purpose': 'listening-room'}
        with self.assertRaises(Missing):
            self.desk.handover_pickup(request)
        with self.assertRaises(Missing):
            self.desk.handover_review(request)
        with self.assertRaises(Missing):
            self.desk.handover_collect(request | {'quota_bytes': 50})

    def test_missing_handover_and_bad_quota_are_rejected(self):
        with self.assertRaises(Missing):
            self.desk.handover_pickup(
                {'case': self.case, 'handover': 'ghost', 'purpose': self.body['purpose']})
        with self.assertRaises(ValueError):
            self._collect(0)

    def test_recollection_after_withdrawal_keeps_manifest_but_fresh_one_is_blocked(self):
        first = self._collect(100, handover='fixed')
        self.desk.withdraw({'case': self.case, 'speaker': 'li'})
        again = self._collect(100, handover='fixed')
        self.assertEqual(again['manifest_sha256'], first['manifest_sha256'])
        with self.assertRaises(Missing):
            self._collect(100, handover='fresh-after-erasure')
        with self.assertRaises(Conflict):
            self._collect(99, handover='fixed')

    def test_index_only_witness_is_never_issued(self):
        # anon is index-only in the sample, so its cue never enters a handover.
        result = self._collect(self.header['window_bytes'])['manifest']
        issued = {(w['track'], w['cue']) for row in result['findings'] for w in row['issued_windows']}
        self.assertNotIn(('monitor-tape', 'l3'), issued)
        index_only = next(row for row in result['findings'] if row['finding'] == 'l3')
        self.assertEqual(index_only['achieved_review'], 'index')
        self.assertFalse(index_only['issued_windows'])

    def test_allocate_helper_directly(self):
        issued, skipped, used, rows = allocate(self.header, 33)
        self.assertEqual(used, 33)
        self.assertEqual(len(issued), 1)
        self.assertTrue(skipped)
        self.assertEqual([row['finding'] for row in rows],
                         [finding['finding'] for finding in self.header['findings']])
