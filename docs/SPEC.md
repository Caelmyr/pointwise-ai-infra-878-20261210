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

Times and time differences are `[numerator, denominator]` in microseconds.
`index` deliberately preserves the summary audit digest after a withdrawal.
The service returns 404 when a window cannot be collected from the vault.
