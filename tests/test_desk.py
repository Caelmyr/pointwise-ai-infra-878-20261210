from base64 import b64decode
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from voices.desk.inputs import load_local_pair, parse_request
from voices.desk.rehearsal import benchmark, packet, sample
from voices.desk.service import Workbench


def restore(track):
    return b''.join(b64decode(chunk) for chunk in track['chunks'])


class TestDesk(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.body = sample()

    def test_ingest_single_bytes_matches_whole_track_and_restarts(self):
        stream = self.body['machine']
        whole = packet(stream['track'], stream['role'], stream['ticks_per_second'], restore(stream), 4096)
        tiny = packet(stream['track'], stream['role'], stream['ticks_per_second'], restore(stream), 1)
        state = self.folder / 'work.sqlite3'
        first = Workbench(state).prepare(self.body | {'machine': whole})
        second = Workbench(state).prepare(self.body | {'machine': tiny})
        self.assertEqual(first, second)
        error, = second['summary']['intake']['desk-tape']['diagnostics']
        self.assertEqual(error['code'], 'dangling_quote')
        self.assertEqual(second['available_count'], 4)

    def test_prepare_and_permissions_require_distinct_track_roles(self):
        app = Workbench(self.folder / 'x.sqlite3')
        for action in (app.permissions, app.prepare):
            with self.assertRaisesRegex(ValueError, 'roles'):
                action(self.body | {'listener': self.body['listener'] | {'role': 'machine'}})

    def test_local_case_sheet_reads_binary_track(self):
        track = self.body['machine']
        (self.folder / 'station.bin').write_bytes(restore(track))
        path = self.folder / 'form.json'
        file_reference = {k: v for k, v in track.items() if k != 'chunks'}
        path.write_text(json.dumps(self.body | {'machine': file_reference | {
            'source_file': 'station.bin', 'chunk_size': 32}}))
        loaded = load_local_pair(path)
        self.assertEqual(restore(loaded['machine']), restore(track))
        self.assertGreater(len(loaded['machine']['chunks']), 1)

    def test_unsafe_json_format_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'object'):
            parse_request(b'[]')
        with self.assertRaisesRegex(ValueError, 'unreadable'):
            parse_request(b'{"unfinished"')

    def test_benchmark_executes_domain_job(self):
        proof = benchmark(12, 2)
        self.assertEqual(proof['items_per_run'], 24)
        self.assertEqual(proof['findings'], 12)
        self.assertGreater(proof['peak_bytes'], 200)
        self.assertGreater(proof['p95_ms'], 0)

    def test_cli_opens_real_vault_after_prior_invocation(self):
        state = self.folder / 'cli.sqlite3'
        main = [sys.executable, '-m', 'voices', '--db', str(state)]
        snapshot = subprocess.run([*main, 'demo'], capture_output=True, text=True, check=True)
        case = json.loads(snapshot.stdout)['casefile']
        request = self.folder / 'index.json'
        request.write_text(json.dumps({'case': case['summary']['case']}))
        stored = subprocess.run([*main, 'index', str(request)], capture_output=True, text=True, check=True)
        self.assertEqual(case, json.loads(stored.stdout))

    def test_supplemental_consent_changes_actual_case_stock(self):
        path = self.folder / 'supplement.sqlite3'
        desk = Workbench(path)
        body = self.body | {'supplemental_consent': {'serial': 'research-amendment', 'grants': {
            'li': {'research-desk': 'index'}, 'ida': {'research-desk': 'window'},
            'anon': {'research-desk': 'index'}}}}
        report = desk.permissions(body)
        prepared = desk.prepare(body)
        self.assertEqual(report['levels'], {'none': 0, 'index': 5, 'window': 1})
        self.assertEqual(prepared['available_count'], 1)
        self.assertEqual(prepared['summary']['consent_serial'], 'station-2026-07&research-amendment')
        self.assertEqual(prepared['availability']['inventory']['source_ready'], 0)
        self.assertEqual(prepared['availability']['inventory']['raw_referenced_bytes'], 38)
