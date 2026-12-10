# Caption evidence contracts

Each case has a key and a processing purpose (`listening-room`, `research-desk`
or `transcript-repair`). A case intake includes `machine`, `listener`, `consent`
and an optional integer `tolerance_us` (default 80000). The two tracks describe
`track`, `role`, `ticks_per_second`, optional signed `origin_us` and `chunks`.
The `chunks` array contains independently base64-encoded pieces of the same
track. Piece boundaries have no wire meaning. At the local CLI a track can
instead specify a raw `source_file` relative to the case sheet and an optional
`chunk_size` between 32 and 65536. Each track has a 2 MB byte ceiling.

The wire has five cells per frame: `cue`, `speaker`, `lo`, `hi`, and a UTF-8 text
cell. `1f` separates cells and `1e` ends a frame (hexadecimal). Byte `10`
quotes the next byte, which must be `10`, `1e`, or `1f`. A quoted control byte
is part of the cell. Maximum raw frame size is 32768 bytes. The first valid
occurrence of a cue key is the source cue. Each diagnostic has an original
byte interval, and malformed transport data rejects the request. A valid frame
contains canonical decimal ticks with `lo < hi`. All raw byte spans are half-open.

`consent` contains `serial` and `grants`. Under each speaker in `grants`, a
purpose maps to `none`, `index`, or `window`. An optional `supplemental_consent`
sheet with the same structure narrows both sheets to their common permission.
An index grant exposes provenance. A window grant additionally allows
collection for the selected purpose. The HTTP desk is intended for the trusted
archive workstation. Purpose is a case rule supplied by the operator.

| Command | JSON body | Output |
|---|---|---|
| `permissions` | Intake fields | Per-track visibility and eligible bytes |
| `prepare` | Intake fields and `case` | Sealed summary, diagnostics and original availability |
| `index` | `case` | Same summary with current availability |
| `window` | `case`, `track`, `cue`, `purpose` | Base64 source, byte span, digest, decoded cue at track time |
| `withdraw` | `case`, `speaker` | Number of erased windows and bytes |
| `intake_open` | `session`, intake metadata without `chunks` | Persisted streaming session |
| `intake_feed` | `session`, `role`, base64 `piece` | Piece sequence and running track byte count |
| `intake_finish` | `session`, optional `role` | Track progress, or the sealed case when both tracks finish |
| `intake_status` | `session` | Per-track received bytes and open/finished/sealed state |
| `handover_collect` | `case`, `handover`, `purpose`, `quota_bytes` | Sealed quota manifest and its digest |
| `handover_pickup` | `case`, `handover`, `purpose` | Issued base64 windows plus any post-seal gaps |
| `handover_review` | `case`, `handover`, `purpose` | Per-finding recomputation or locatable manual ranges |

Times and time differences are `[numerator, denominator]` in microseconds.
`index` deliberately preserves the summary audit digest after a withdrawal.
The service returns 404 when a window cannot be collected from the vault.

## Streaming intake

`intake_open` stores the case key, purpose, tolerance, consent sheets and both
track references (track key, role, ticks per second and origin). Each
`intake_feed` appends one base64 byte piece to one role in arrival order;
pieces may end at any byte, including inside a `10` control escape or a
multi-byte UTF-8 character, and each piece is at most 65536 decoded bytes. The
session and every piece live in SQLite, so feeding can continue after a
workstation restart. Feeding the same bytes whole or split produces the same
decoded frames, absolute wire offsets, diagnostics and sealed summary digest:
the wire decoder is the single incremental parser used by both paths. A
truncated final frame is reported through an `unfinished_frame` (or
`dangling_quote`) diagnostic with its exact byte interval and never becomes a
witness. `intake_finish` with a `role` marks that track complete; without a
`role` it requires both tracks finished and runs the normal comparison and
deposit pipeline under the given case key. Repeating a sealed intake returns
the existing sealed case rather than overwriting it.

## Quota handover and pickup review

`handover_collect` creates a sealed manifest against an existing case for its
declared purpose. The manifest lists, per finding, the intended and achieved
review mode (`source`, `index` or `location`), every issued window with its
source track, cue, speaker, half-open byte range and digest, every skipped
window with the reason, the quota used/remaining, and the retained sealed
summary (kind counts, coverage, evidence inventory and intake diagnostics).

Allocation is whole-window in sealed finding order. A window is atomic
evidence: a partial frame cannot be decoded or digest-checked, so the first
window that does not fit the remaining quota is skipped and the quota is
treated as exhausted for every later window; only windows physically held in
the vault and permitted at `window` level are ever issued, so purpose licences
always bound the raw bytes. `handover_pickup` returns the exact original byte
slices (base64) for windows still in the vault; windows erased after sealing
are returned separately as `withdrawn`/`erased` gaps with their original
ranges, never silently omitted. `handover_review` reports one of:

* `source` - all windows for the finding were delivered and are present; the
  desk re-parses them and recomputes the timing offset, text comparison or
  speaker difference from the delivered bytes alone;
* `index` - some permitted windows were not issued; the response gives their
  track, cue, half-open byte range and digest for manual judgement;
* `location` - no window-level evidence exists for the finding (for example an
  index-only speaker), only the sealed finding location remains;
* `absent` - a window that was issued at handover time has since been
  withdrawn; the missing range and the ranges still in hand are listed.

A withdrawal never changes the sealed case digest or the handover manifest:
the retained summary stays auditable, subsequent pickup and review reflect the
missing bytes, and windows belonging to other still-licensed speakers remain
collectible through both the handover and the ordinary `window` route.
