from collections.abc import Iterable
import random

from .contracts import DLE, QUOTABLE, RS, US, Decoded
from .reader import Decoder


def encode(cells):
    out = bytearray()
    for index, cell in enumerate(cells):
        if not isinstance(cell, bytes):
            raise TypeError('frame cells must be bytes')
        if index:
            out.append(US)
        for byte in cell:
            if byte in QUOTABLE:
                out.append(DLE)
            out.append(byte)
    out.append(RS)
    return bytes(out)


def parse(chunks: Iterable[bytes], **limits):
    reader = Decoder(**limits)
    frames = []
    for chunk in chunks:
        frames.extend(reader.feed(chunk))
    return Decoded(tuple(frames), reader.finish(), reader.offset)


def fuzz(seed, rounds):
    if not 1 <= rounds <= 4000:
        raise ValueError('rounds must be between 1 and 4000')
    randomizer = random.Random(seed)
    wanted = 0
    errors = 0
    for _ in range(rounds):
        cells = [randomizer.randbytes(randomizer.randint(1, 30)) for _ in range(5)]
        good = encode(cells)
        damaged = b'\x10Xgone\x10\x1einside\x1e'
        stream = damaged + good + b'unterminated\x10'
        expected = parse((stream,))
        at = 0
        pieces = []
        while at < len(stream):
            width = randomizer.randint(1, 12)
            pieces.append(stream[at:at + width])
            at += width
        actual = parse(pieces)
        if actual != expected or actual.frames[0].cells != tuple(cells):
            raise AssertionError('wire split changed decoded evidence')
        if [issue.code for issue in actual.diagnostics] != ['bad_quote', 'dangling_quote']:
            raise AssertionError('malformed input escaped recovery')
        wanted += len(actual.frames)
        errors += len(actual.diagnostics)
    return {'seed': seed, 'rounds': rounds, 'frames': wanted, 'diagnostics': errors}
