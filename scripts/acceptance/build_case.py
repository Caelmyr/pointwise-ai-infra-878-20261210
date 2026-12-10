"""Build the deterministic dual-track acceptance case.

Run: python3 -I scripts/acceptance/build_case.py

Outputs raw wire streams and a case sheet under sample_data/handover_case/.
The case deliberately contains:
  * finding t1  - a timing offset that needs BOTH original frames to recompute,
  * finding t2  - a text difference still worth human eyes,
  * finding t3  - a second text difference used to demonstrate the quota cut and
                  a single-speaker withdrawal,
  * finding t4  - a missing cue whose speaker only holds an index grant, so its
                  bytes are never issuable under the purpose licence.
"""
import json
import sys
from base64 import b64encode
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))

from voices.captions.cells import cue_wire

HERE = Path(__file__).resolve().parent
TARGET = HERE.parents[1] / 'sample_data' / 'handover_case'


def main():
    TARGET.mkdir(parents=True, exist_ok=True)
    # Listening-room reference clock: 48 ticks/second (20833.3... us per tick).
    listener = b''.join((
        cue_wire('l1', 'zhao', 48, 96, '江堤渡口的晨雾'),
        cue_wire('l2', 'zhao', 144, 192, '渡船靠岸卸下木料'),
        cue_wire('l3', 'wang', 240, 288, '老街邮局还在营业'),
        cue_wire('l4', 'anon', 336, 384, '远处传来汽笛声'),
    ))
    # Transcriber clock: 1000 ticks/second (milliseconds). Each cue overlaps its
    # reference but starts/finishes ~150 ms late, beyond the 80 ms tolerance;
    # t2/t3 also change wording; there is no m4 counterpart.
    machine = b''.join((
        cue_wire('m1', 'zhao', 1150, 2150, '江堤渡口的晨雾'),
        cue_wire('m2', 'zhao', 3150, 4150, '渡船靠岸卸下砖瓦'),
        cue_wire('m3', 'wang', 5150, 6150, '老街邮局早已停业'),
    ))
    # In microseconds at 1000 Hz: 1150..2150, 3150..4150, 5150..6150 - each
    # overlapping the listener cue but shifted 150 us later than its 20833 us
    # tick grid.
    (TARGET / 'listener.bin').write_bytes(listener)
    (TARGET / 'machine.bin').write_bytes(machine)

    def entry(track, role, hz, raw):
        return {'track': track, 'role': role, 'ticks_per_second': hz, 'origin_us': 0,
                'chunks': [b64encode(raw).decode('ascii')]}

    sheet = {
        'case': 'riverside-1964', 'purpose': 'research-desk', 'tolerance_us': 80000,
        'machine': entry('transcriber-tape', 'machine', 1000, machine),
        'listener': entry('monitor-tape', 'listener', 48, listener),
        'consent': {'serial': 'riverside-2026-12', 'grants': {
            'zhao': {'research-desk': 'window'},
            'wang': {'research-desk': 'window'},
            'anon': {'research-desk': 'index'},
        }},
    }
    (TARGET / 'case.json').write_text(json.dumps(sheet, ensure_ascii=False, indent=2))
    print(f'wrote {TARGET}')
    print('listener bytes', len(listener), 'machine bytes', len(machine))


if __name__ == '__main__':
    main()
