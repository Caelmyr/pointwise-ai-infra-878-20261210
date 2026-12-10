# Caption desk internals

| Area | Responsibility |
|---|---|
| `wire` | Incremental unquoting, record recovery and raw offset tracking |
| `captions` | UTF-8 and canonical cue validation, input diagnostics |
| `clock` | Exact time-base conversion, overlap sweep and interval coverage |
| `consent` | Purpose visibility and published inventory of permitted windows |
| `findings` | Differences, coverage summaries, sealed witness identities and source decoding |
| `vault` | Store sealed summaries, capture source snapshots, erase windows transactionally |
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
