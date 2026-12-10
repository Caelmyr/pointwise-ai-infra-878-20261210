from base64 import b64decode, b64encode
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from voices.captions.cells import cue_wire
from voices.desk.rehearsal import packet, sample
from voices.desk.service import Workbench
from voices.vault.contracts import Conflict, Missing


def restore(track):
    return b''.join(b64decode(piece) for piece in track['chunks'])


def feed(desk, session, case_id, body, width):
    desk.intake_open({'session': session, 'case': case_id, 'purpose': body['purpose'],
                      'tolerance_us': body['tolerance_us'], 'consent': body['consent'],
                      'machine': {k: v for k, v in body['machine'].items() if k != 'chunks'},
                      'listener': {k: v for k, v in body['listener'].items() if k != 'chunks'}})
    for role in ('machine', 'listener'):
        raw = restore(body[role])
        for pos in range(0, len(raw), width):
            desk.intake_feed({'session': session, 'role': role,
                              'piece': b64encode(raw[pos:pos + width]).decode('ascii')})
        desk.intake_finish({'session': session, 'role': role})
    return desk.intake_finish({'session': session})


class TestIntakeSessions(unittest.TestCase):
    def setUp(self):
        self.room = TemporaryDirectory()
        self.addCleanup(self.room.cleanup)
        self.db = Path(self.room.name) / 'intake.sqlite3'
        self.body = sample()

    def test_whole_and_single_byte_pieces_seal_identical_case(self):
        whole = Workbench(self.db).prepare(dict(self.body))
        streamed_wide = feed(Workbench(self.db), 'wide', self.body['case'], self.body, 4096)
        streamed_byte = feed(Workbench(self.db), 'byte', self.body['case'], self.body, 1)
        self.assertEqual(streamed_wide['summary_sha256'], whole['summary_sha256'])
        self.assertEqual(streamed_byte['summary_sha256'], whole['summary_sha256'])
        # Frames keep their absolute wire offsets regardless of piece boundaries.
        monitor = streamed_byte['summary']['intake']['monitor-tape']
        self.assertEqual(monitor['retained_span'], [0, monitor['bytes']])

    def test_pieces_split_inside_hanzi_and_at_escape_match_whole_stream(self):
        raw = restore(self.body['machine'])
        hanzi_cuts, dle_cuts = [], []
        for index, byte in enumerate(raw):
            if byte >= 0x80:
                hanzi_cuts.append(index)
            if byte == 0x10:
                dle_cuts.extend((index, index + 1))

        def run(session, cuts):
            desk = Workbench(self.db)
            desk.intake_open({'session': session, 'case': self.body['case'],
                              'purpose': self.body['purpose'],
                              'tolerance_us': self.body['tolerance_us'],
                              'consent': self.body['consent'],
                              'machine': {k: v for k, v in self.body['machine'].items() if k != 'chunks'},
                              'listener': {k: v for k, v in self.body['listener'].items() if k != 'chunks'}})
            bounds = (0, *sorted(set(cuts)), len(raw))
            for a, b in zip(bounds, bounds[1:]):
                if b > a:
                    desk.intake_feed({'session': session, 'role': 'machine',
                                      'piece': b64encode(raw[a:b]).decode('ascii')})
            desk.intake_finish({'session': session, 'role': 'machine'})
            listener_raw = restore(self.body['listener'])
            desk.intake_feed({'session': session, 'role': 'listener',
                              'piece': b64encode(listener_raw).decode('ascii')})
            desk.intake_finish({'session': session, 'role': 'listener'})
            return desk.intake_finish({'session': session})

        baseline = Workbench(self.db).prepare(dict(self.body))
        self.assertTrue(hanzi_cuts and dle_cuts)
        self.assertEqual(run('hanzi', hanzi_cuts)['summary_sha256'], baseline['summary_sha256'])
        self.assertEqual(run('escape', dle_cuts)['summary_sha256'], baseline['summary_sha256'])
    def test_truncated_tail_is_diagnosed_not_witnessed(self):
        desk = Workbench(self.db)
        clean_machine = b''.join((
            cue_wire('m1', 'li', 10, 20, '完整一帧'),
            cue_wire('m2', 'li', 30, 40, '另一帧内容')))
        partial = cue_wire('m9', 'li', 9000, 9100, '残缺尾帧')[:6]
        desk.intake_open({'session': 'broken', 'case': 'broken-case',
                          'purpose': self.body['purpose'],
                          'tolerance_us': self.body['tolerance_us'],
                          'consent': self.body['consent'],
                          'machine': {k: v for k, v in self.body['machine'].items() if k != 'chunks'},
                          'listener': {k: v for k, v in self.body['listener'].items() if k != 'chunks'}})
        for data in (clean_machine, partial):
            desk.intake_feed({'session': 'broken', 'role': 'machine',
                              'piece': b64encode(data).decode('ascii')})
        desk.intake_finish({'session': 'broken', 'role': 'machine'})
        desk.intake_feed({'session': 'broken', 'role': 'listener',
                          'piece': b64encode(restore(self.body['listener'])).decode('ascii')})
        desk.intake_finish({'session': 'broken', 'role': 'listener'})
        sealed = desk.intake_finish({'session': 'broken'})
        diags = sealed['summary']['intake']['desk-tape']['diagnostics']
        tail = next(item for item in diags if item['code'] == 'unfinished_frame')
        self.assertEqual((tail['start'], tail['end']),
                         (len(clean_machine), len(clean_machine) + len(partial)))
        self.assertNotIn(('desk-tape', 'm9'),
                         {(ref['track'], ref['cue'])
                          for finding in sealed['summary']['findings'] for ref in finding['references']})

    def test_session_lifecycle_and_restart_visibility(self):
        desk = Workbench(self.db)
        opened = desk.intake_open({'session': 'life', 'case': 'life-case',
                                   'purpose': self.body['purpose'],
                                   'tolerance_us': self.body['tolerance_us'],
                                   'consent': self.body['consent'],
                                   'machine': {k: v for k, v in self.body['machine'].items() if k != 'chunks'},
                                   'listener': {k: v for k, v in self.body['listener'].items() if k != 'chunks'}})
        self.assertEqual(opened['state'], 'open')
        with self.assertRaises(Conflict):
            desk.intake_open({'session': 'life', 'case': 'life-case',
                              'purpose': self.body['purpose'],
                              'tolerance_us': self.body['tolerance_us'],
                              'consent': self.body['consent'],
                              'machine': {k: v for k, v in self.body['machine'].items() if k != 'chunks'},
                              'listener': {k: v for k, v in self.body['listener'].items() if k != 'chunks'}})
        raw = restore(self.body['machine'])
        ack = desk.intake_feed({'session': 'life', 'role': 'machine',
                                'piece': b64encode(raw[:5]).decode('ascii')})
        self.assertEqual((ack['seq'], ack['track_bytes']), (0, 5))
        status = desk.intake_status({'session': 'life'})
        machine_row = next(row for row in status['tracks'] if row['role'] == 'machine')
        self.assertEqual(machine_row['received_bytes'], 5)
        # A fresh workbench (simulated restart) sees the persisted partial session.
        restarted = Workbench(self.db)
        restarted_status = restarted.intake_status({'session': 'life'})
        restarted_machine = next(row for row in restarted_status['tracks'] if row['role'] == 'machine')
        self.assertEqual(restarted_machine['received_bytes'], 5)
        with self.assertRaises(Missing):
            restarted.intake_status({'session': 'ghost'})

    def test_finish_before_both_tracks_rejects_seal(self):
        desk = Workbench(self.db)
        desk.intake_open({'session': 'half', 'case': 'half-case',
                          'purpose': self.body['purpose'],
                          'tolerance_us': self.body['tolerance_us'],
                          'consent': self.body['consent'],
                          'machine': {k: v for k, v in self.body['machine'].items() if k != 'chunks'},
                          'listener': {k: v for k, v in self.body['listener'].items() if k != 'chunks'}})
        desk.intake_feed({'session': 'half', 'role': 'machine',
                          'piece': b64encode(restore(self.body['machine'])).decode('ascii')})
        desk.intake_finish({'session': 'half', 'role': 'machine'})
        with self.assertRaises(Conflict):
            desk.intake_finish({'session': 'half'})

    def test_invalid_piece_and_role_are_rejected(self):
        desk = Workbench(self.db)
        desk.intake_open({'session': 'guard', 'case': 'guard-case',
                          'purpose': self.body['purpose'],
                          'tolerance_us': self.body['tolerance_us'],
                          'consent': self.body['consent'],
                          'machine': {k: v for k, v in self.body['machine'].items() if k != 'chunks'},
                          'listener': {k: v for k, v in self.body['listener'].items() if k != 'chunks'}})
        with self.assertRaisesRegex(ValueError, 'base64'):
            desk.intake_feed({'session': 'guard', 'role': 'machine', 'piece': 'A==='})
        with self.assertRaisesRegex(ValueError, 'role'):
            desk.intake_feed({'session': 'guard', 'role': 'projector', 'piece': 'YQ=='})

    def test_import_stream_rejects_byte_count_mismatch(self):
        from voices.captions.cells import track_metadata
        from voices.captions.service import import_stream
        ref = track_metadata(self.body['machine'])
        with self.assertRaisesRegex(ValueError, 'byte count'):
            import_stream(ref, [b'a\x1e'], 5)
