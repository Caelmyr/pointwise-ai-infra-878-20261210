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

## Optional Docker Compose

`docker compose up --build` exposes the same service on port 18632. See
[wire and request formats](docs/SPEC.md) and the [service design](docs/DESIGN.md).
