# Oral History Caption Evidence Desk

## Local Python

Run with Python 3.11 and its standard library from the project root.

```sh
export PYTHONPATH=src
python3 -m unittest discover -s tests -v
python3 -m voices --db var/reading-room.sqlite3 demo
python3 -m voices --db var/reading-room.sqlite3 index sample_data/index.json
python3 -m voices --db var/reading-room.sqlite3 window sample_data/window.json
python3 -m voices bench --size 120
python3 -m voices fuzz --seed 7 --rounds 40
```

The desk compares the machine transcript with the listening-room reference.
Use `permissions` to check the proposed use of the intake, `prepare` to store a
case, `index` to check availability, `window` to collect and decode a source
cue, and `withdraw` to erase the original windows for one speaker in the case.
The commands accept request files. The workstation also serves each operation
as an HTTP JSON endpoint at `/api/<command>`.

```sh
python3 -m voices --db var/reading-room.sqlite3 serve --port 8080
curl http://127.0.0.1:8080/routes
curl -H 'Content-Type: application/json' --data-binary @sample_data/index.json http://127.0.0.1:8080/api/index
```

## Streaming intake and quota handover

Tracks can arrive as successive byte pieces instead of one request. Open an
`intake_*` session, feed base64 pieces (cuts may fall inside a control escape
or a multi-byte UTF-8 character), finish each track and seal the case; the
sealed summary is identical to a whole-stream `prepare`, and a truncated tail
frame stays a locatable diagnostic rather than a witness. Sessions are stored
in SQLite and survive a service restart.

`handover_collect` builds a sealed handover under an integer `quota_bytes`
ceiling, listing per finding the review mode, each issued window's source and
byte range, quota usage and the retained summary. Windows are allocated whole
in sealed finding order; a window that does not fit is skipped (and exhausts
the quota) so the trade-off is explicit. `handover_pickup` hands over the
exact original slices and flags any window withdrawn after sealing, while
`handover_review` recomputes timing/text/speaker differences from the
delivered frames (`source`), gives ranges and digests for manual judgement
(`index`/`location`), or marks post-handover withdrawals (`absent`). Raw bytes
are only ever issued where the speaker's purpose grant is `window`.

The dual-track acceptance case (a 150 ms clock offset needing both original
frames, two text differences and an index-only missing cue) is exercised end
to end, including a restart and a withdrawal:

```sh
python3 -I scripts/acceptance/build_case.py
python3 -I scripts/acceptance/run_acceptance.py
```

## Optional Docker Compose

`docker compose up --build` exposes the same service on port 18632. See
[wire and request formats](docs/SPEC.md) and the [service design](docs/DESIGN.md).
