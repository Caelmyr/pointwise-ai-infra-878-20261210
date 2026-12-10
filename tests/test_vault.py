from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from voices.desk.rehearsal import sample
from voices.desk.service import Workbench
from voices.vault.contracts import ArchiveError, Conflict, Missing


class TestVault(unittest.TestCase):
    def setUp(self):
        room = TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.store = Path(room.name) / 'station.sqlite3'
        self.app = Workbench(self.store)
        self.body = sample()
        self.case = {'case': self.body['case']}
        self.ask = self.case | {'track': 'desk-tape', 'cue': 'm1', 'purpose': self.body['purpose']}

    def test_restart_reads_exact_source_and_summary(self):
        first = self.app.prepare(self.body)
        other = Workbench(self.store)
        self.assertEqual(other.index(self.case), first)
        window = other.window(self.ask)
        self.assertEqual(window['decoded']['lo_tick'], 1150)
        self.assertEqual(window['bytes'], window['end'] - window['start'])

    def test_withdrawal_prunes_only_requested_speaker(self):
        before = self.app.prepare(self.body)
        removed = self.app.withdraw(self.case | {'speaker': 'ida'})
        after = Workbench(self.store).index(self.case)
        self.assertEqual(removed['windows_deleted'], 1)
        self.assertEqual(after['available_bytes'], before['available_bytes'] - removed['bytes_deleted'])
        self.assertEqual(after['summary_sha256'], before['summary_sha256'])
        self.assertEqual(after['availability']['findings'][0]['available_review'], 'index')
        surviving = self.app.window(self.ask | {'track': 'monitor-tape', 'cue': 'l1'})
        self.assertEqual(surviving['decoded']['speaker'], 'li')
        with self.assertRaises(Missing):
            self.app.window(self.ask)

    def test_redeposit_cannot_resurrect_erased_window(self):
        self.app.prepare(self.body)
        original = self.app.withdraw(self.case | {'speaker': 'ida'})
        repeated = self.app.prepare(self.body)
        self.assertEqual(repeated['available_count'], 3)
        self.assertGreater(original['bytes_deleted'], 0)
        with self.assertRaises(Missing):
            self.app.window(self.ask)

    def test_case_setting_conflict_leaves_original_usable(self):
        first = self.app.prepare(self.body)
        with self.assertRaises(Conflict):
            self.app.prepare(self.body | {'tolerance_us': 160000})
        self.assertEqual(self.app.index(self.case), first)
        self.assertTrue(self.app.window(self.ask)['base64'])

    def test_get_window_requires_sealed_purpose(self):
        self.app.prepare(self.body)
        with self.assertRaises(Missing):
            self.app.window(self.ask | {'purpose': 'listening-room'})
        with self.assertRaises(Missing):
            self.app.window(self.ask | {'track': 'monitor-tape', 'cue': 'l3'})

    def test_concurrent_erasure_reports_bytes_once(self):
        self.app.prepare(self.body)
        with ThreadPoolExecutor(max_workers=2) as workers:
            outcomes = list(workers.map(self.app.withdraw, [self.case | {'speaker': 'ida'}] * 2))
        self.assertEqual(sorted(result['windows_deleted'] for result in outcomes), [0, 1])
        self.assertEqual(sum(result['previously_withdrawn'] for result in outcomes), 1)

    def test_corrupted_summary_is_detected_on_read(self):
        self.app.prepare(self.body)
        with self.app.vault.shelf.connect(write=True) as db:
            db.execute("UPDATE case_index SET sealed_summary = '{}'")
        with self.assertRaisesRegex(ArchiveError, 'summary digest'):
            self.app.index(self.case)
