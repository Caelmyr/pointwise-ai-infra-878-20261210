from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from voices.captions.cells import cue_wire, track_metadata
from voices.captions.service import intake_report
from voices.captions.service import import_track, pieces, read_raw_file
from voices.desk.rehearsal import packet
from voices.wire.service import encode


class TestCaptions(unittest.TestCase):
    def test_unicode_raw_offsets(self):
        broken = b'X\x1e'
        original = cue_wire('x4', 'li', 1, 4, '小船\x1f⛵')
        track = import_track(packet('capture', 'machine', 24, broken + original, 1))
        cue, = track.cues
        self.assertEqual(cue.text, '小船\x1f⛵')
        self.assertEqual((cue.start, cue.end), (len(broken), len(broken + original)))
        self.assertEqual(cue.sha256, sha256(original).hexdigest())
        self.assertEqual(track.windows[cue.ref], original)

    def test_negative_clock_origin_and_bool_rejection(self):
        raw = {'track': 'capture', 'role': 'machine', 'ticks_per_second': 24, 'origin_us': -3}
        self.assertEqual(track_metadata(raw).origin_us, -3)
        with self.assertRaisesRegex(ValueError, 'integer'):
            track_metadata(raw | {'ticks_per_second': True})

    def test_invalid_utf8_with_following_frame(self):
        bad = encode((b'a', b'li', b'1', b'2', b'A\xf0\x80'))
        good = cue_wire('b', 'li', 2, 3, '有效')
        track = import_track(packet('capture', 'machine', 24, bad + good, 2))
        error, = track.diagnostics
        self.assertEqual((error['code'], error['field'], error['end']), ('invalid_utf8', 'text', len(bad)))
        self.assertEqual(track.cues[0].cue, 'b')
        self.assertEqual(intake_report(track)['diagnosed_bytes'], len(bad))

    def test_duplicate_first_valid_occurrence_survives(self):
        first = cue_wire('x', 'li', 1, 4, '最早')
        other = cue_wire('x', 'li', 7, 9, '重传')
        track = import_track(packet('capture', 'listener', 24, first + other, 5))
        self.assertEqual(track.cues[0].text, '最早')
        self.assertEqual(track.diagnostics[0]['start'], len(first))
        self.assertEqual(track.diagnostics[0]['code'], 'duplicate_cue')

    def test_noncanonical_tick_diagnostic(self):
        bad = encode((b'a', b'li', b'01', b'12', b'noise'))
        good = cue_wire('b', 'li', 2, 3, 'valid')
        track = import_track(packet('capture', 'listener', 24, bad + good, 3))
        self.assertEqual(track.diagnostics[0]['code'], 'noncanonical_tick')
        self.assertEqual(track.diagnostics[0]['field'], 'lo')

    def test_raw_file_reader_and_invalid_transport(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'capture.bin'
            path.write_bytes(b'0123456789')
            self.assertEqual(list(read_raw_file(path, 4)), [b'0123', b'4567', b'89'])
        with self.assertRaisesRegex(ValueError, 'base64'):
            list(pieces([b64encode(b'ok').decode(), 'A===']))
