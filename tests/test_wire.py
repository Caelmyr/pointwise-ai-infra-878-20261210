import unittest
from voices.wire.contracts import Phase
from voices.wire.reader import Decoder
from voices.wire.service import encode, fuzz, parse


class TestWire(unittest.TestCase):
    def test_split_at_every_byte(self):
        fields = (b'A', '哈'.encode() + b'\x10\x1e\x1f', b'')
        frame = encode(fields)
        complete = frame + encode((b'B', b'C'))
        baseline = parse((complete,))
        for offset in range(len(complete) + 1):
            with self.subTest(offset=offset):
                self.assertEqual(parse((complete[:offset], b'', complete[offset:])), baseline)
        self.assertEqual(baseline.frames[0].cells, fields)
        self.assertEqual(baseline.frames[0].wire, frame)
        self.assertEqual(baseline.frames[1].start, len(frame))

    def test_invalid_quote_recovers_at_unquoted_boundary(self):
        first = b'abc\x10?discard\x10\x1e\x1e'
        second = encode((b'keep',))
        result = parse((first[:-2], first[-2:-1], first[-1:] + second))
        self.assertEqual([item.code for item in result.diagnostics], ['bad_quote'])
        failure, = result.diagnostics
        self.assertEqual((failure.start, failure.end, failure.at), (0, len(first), 4))
        self.assertEqual([frame.wire for frame in result.frames], [second])

    def test_unfinished_wire_never_emits(self):
        reader = Decoder()
        self.assertEqual(reader.feed(b'abc\x10'), [])
        self.assertIs(reader.phase, Phase.QUOTED)
        diagnostic, = reader.finish()
        self.assertEqual(diagnostic.code, 'dangling_quote')
        self.assertEqual(diagnostic.at, 4)
        self.assertEqual(reader.finish(), (diagnostic,))
        with self.assertRaises(ValueError):
            reader.feed(b'\x1e')

    def test_limit_hit_by_quoted_record_separator(self):
        bad = b'A\x10\x1eX\x1e'
        good = b'B\x1e'
        result = parse((bad[:-1], bad[-1:] + good), max_frame=2)
        self.assertEqual(result.diagnostics[0].end, len(bad))
        self.assertEqual(result.diagnostics[0].at, 2)
        self.assertEqual(result.frames[0].wire, good)

    def test_cell_overflow_discards_one_frame_only(self):
        first = encode((b'z', b'x', b'y'))
        result = parse((first, b'Y\x1e'), max_cells=2)
        self.assertEqual(result.diagnostics[0].code, 'too_many_cells')
        self.assertEqual(result.frames[0].cells, (b'Y',))
        self.assertEqual(result.frames[0].end, len(first) + 2)

    def test_fuzz_witness_counts(self):
        output = fuzz(39, 17)
        self.assertEqual(output['frames'], 17)
        self.assertEqual(output['diagnostics'], 34)

    def test_boundary_byte_at_limit_is_recognized(self):
        result = parse((b'ab\x1e', b'c\x1e'), max_frame=2)
        self.assertEqual([frame.cells for frame in result.frames], [(b'c',)])
        self.assertEqual(result.diagnostics[0].end, 3)
        self.assertEqual(result.diagnostics[0].at, 2)
        self.assertEqual(result.received, 5)

    def test_dangling_unquoted_record_has_distinct_code(self):
        outcome = parse((b'a\x1eb',))
        self.assertEqual(len(outcome.frames), 1)
        self.assertEqual(outcome.frames[0].end, 2)
        record = outcome.diagnostics[0]
        self.assertEqual((record.code, record.start, record.end), ('unfinished_frame', 2, 3))
