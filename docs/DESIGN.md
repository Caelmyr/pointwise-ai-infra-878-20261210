# Caption desk internals

| Area | Responsibility |
|---|---|
| `wire` | Incremental unquoting, record recovery and raw offset tracking |
| `captions` | UTF-8 and canonical cue validation, input diagnostics |
| `clock` | Exact time-base conversion, overlap sweep and interval coverage |
| `consent` | Purpose visibility and published inventory of permitted windows |
| `findings` | Differences, coverage summaries, sealed witness identities and source decoding |
| `vault` | Store sealed summaries, capture source snapshots, erase windows transactionally |
| `intake` | Restart-safe streaming sessions that feed byte pieces into the wire pipeline |
| `handover` | Quota allocation, sealed handover manifests, pickup and evidence-level review |
| `desk` | Load and dispatch intake, demonstrate and measure the working case path |

Malformed frames are discarded through the next unquoted record separator.
Recovery keeps the absolute byte offset even when a frame exceeds its memory
limit. Conversion into text happens only after a complete wire frame exists.

The listener track is the comparison reference. A half-open overlap with a
machine cue ranks by longest duration, smallest start difference and then
machine cue key. Shared machine windows are stored once. Text comparison
normalizes Unicode compatibility and case while preserving word boundaries.

The sealed summary and raw windows live in separate SQLite tables. A read
uses one SQLite snapshot; erasure updates the permission ledger and deletes
the windows in the same immediate transaction. Repeating the original intake
under the same case key preserves existing erasure. Withdrawal applies to
the windows stored by the archive, including future collection requests.

Streaming sessions (`intake_session`, `intake_track`, `intake_piece`) persist
each received piece in arrival order, so a process restart never loses partial
tracks. Sealing a session calls the same `wire -> captions -> findings`
pipeline as `prepare`; whole-stream and piece-by-piece imports therefore share
one parser and one sealed-digest definition. Handover rows
(`handover_manifest`, `handover_window`) reference the case summary by digest
but never duplicate raw bytes: pickup always reads the live `source_window`
table, which is why a withdrawal appears as a tracked gap rather than a stale
copy. Allocation grants whole windows only, in sealed finding order, and the
manifest records both the issued ranges and the windows the quota sacrificed,
keeping the archivist's choice consequences explicit while the sealed summary
digest remains stable for the life of the case.
