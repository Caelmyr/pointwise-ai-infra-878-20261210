from base64 import b64encode
from pathlib import Path
from statistics import median
from time import perf_counter_ns
import tracemalloc

from .inputs import load_path
from ..captions.service import cue_wire
from ..captions.contracts import bounded_int
from ..captions.service import import_track
from ..consent.service import agreement
from ..findings.service import prepare


SAMPLE = Path(__file__).resolve().parents[3] / 'sample_data' / 'interview.json'


def packet(track, role, hz, raw, width, *, origin=0):
    chunks = [b64encode(raw[pos:pos + width]).decode('ascii') for pos in range(0, len(raw), width)]
    return {'track': track, 'role': role, 'ticks_per_second': hz, 'origin_us': origin, 'chunks': chunks}


def sample():
    transcript = b''.join((cue_wire('m1', 'ida', 1150, 2150, '旧站\x1e站台留影'),
                           cue_wire('m2', 'li', 3100, 3800, '修理旧的渡口'),
                           cue_wire('m3', 'anon', 5000, 5700, '只有脚步'), b'tail\x10'))
    monitor = b''.join((cue_wire('l1', 'li', 48, 96, '旧站\x1e站台留影'),
                        cue_wire('l2', 'li', 149, 182, '修理旧的码头'),
                        cue_wire('l3', 'anon', 240, 274, '还有脚步')))
    return {'case': 'station-1964', 'purpose': 'research-desk', 'tolerance_us': 80000,
            'machine': packet('desk-tape', 'machine', 1000, transcript, 9),
            'listener': packet('monitor-tape', 'listener', 48, monitor, 5),
            'consent': {'serial': 'station-2026-07', 'grants': {
                'ida': {'research-desk': 'window'}, 'li': {'research-desk': 'window'},
                'anon': {'research-desk': 'index'}}}}


def demo(desk):
    body = load_path(SAMPLE)
    case = body['case']
    stored = desk.prepare(body)
    query = {'case': case, 'track': 'desk-tape', 'cue': 'm1', 'purpose': body['purpose']}
    result = {'permission_preview': desk.permissions(body), 'casefile': stored}
    if stored['available_count']:
        try:
            result['original_window'] = desk.window(query)
        except ValueError as error:
            result['original_window'] = {'unavailable': str(error)}
    return result


def benchmark(size, repeats):
    bounded_int(size, 'size', 2, 3500)
    bounded_int(repeats, 'repeats', 1, 20)
    base = sample()
    sheet = agreement(base['consent'])
    machine = bytearray()
    listener = bytearray()
    for pos in range(size):
        tick = pos * 144
        machine.extend(cue_wire(f'm{pos}', 'ida', tick + 15, tick + 96, '列车门\x1e转录'))
        listener.extend(cue_wire(f'l{pos}', 'ida', tick, tick + 94, '列车门\x1e复核'))
    left = packet('reel-m', 'machine', 48, bytes(machine), 97)
    right = packet('reel-l', 'listener', 48, bytes(listener), 103)
    spans = []
    count = 0
    tracemalloc.start()
    try:
        for _ in range(repeats):
            start = perf_counter_ns()
            draft = prepare('perf-reel', import_track(left), import_track(right), sheet,
                            base['purpose'], base['tolerance_us'])
            spans.append((perf_counter_ns() - start) / 1_000_000)
            count = len(draft.header['findings'])
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    if count != size:
        raise RuntimeError('rehearsal omitted discrepancies')
    ordered = sorted(spans)
    percentile = (95 * len(ordered) + 99) // 100 - 1
    typical = median(spans)
    return {'items_per_run': 2 * size, 'findings': count, 'runs': repeats,
            'source_bytes': len(machine) + len(listener), 'p95_ms': round(ordered[percentile], 3),
            'cues_per_second': round(2000 * size / typical, 2), 'peak_bytes': peak}
