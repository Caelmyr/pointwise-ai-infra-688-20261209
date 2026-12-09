# Operator protocol

Input and output are newline-delimited JSON. Each line receives one object. Success includes `ok: true` and the request `op`. A rejection has `ok: false`, a short `error` code, and a `detail`. Subsequent lines are still processed after a rejection. Malformed archives are rejected before reading commands with a nonzero exit status.

| Operation | Request fields in addition to `op` | Receipt |
| --- | --- | --- |
| `bench` | `bench`, `last`, `home` | State of the newly opened bench. It replaces the active bench. |
| `start` | `round`, `portion` | New exposure round and its counters. An already open round must finish before a new one starts. |
| `observe` | `rows` | Exposure counters after accepting the whole record. |
| `fit` | none | New installed calibration. It includes `round`, `revision`, `samples`, `weight`, `knots`, and `loss`. |
| `reserve` | `code`, `closed` | Registry change with the count of available codes. Sending the current value again leaves it unchanged. |
| `tune` | `ticket`, `lower`, `upper`, `target`, `travel` | An applied ticket with actual `previous`, `code`, `moved`, `brightness`, `error`, and calibration `round` and `revision`, and original ticket `limits`, or a `held` ticket with unchanged `code`. |
| `read` | none | Bench, installed `round`, `revision`, pending-round counters, actual code, brightness, occupancy, applied-ticket count and latest applied ticket. |
| `history` | `after`, `limit` | Page of applied tickets with sequence numbers, `next_after` for the next page, and `more`. |
| `save` | none | Checksum and revision of the archive written to the path set by `--save`. Save requires a completed round or a bench with no pending round. |

The `last` code is between 1 and 4095. `home`, registry codes, observation codes, and `travel` are integers between 0 and `last`. The `bench`, `round`, and `ticket` fields are tokens of 1 to 48 ASCII letters, digits, periods, hyphens, or underscores. Ticket labels can be reused in distinct actions. `closed` is a JSON boolean.

Each exposure is `[code, reading, weight]`. `reading` is a signed integer between -1000000 and 1000000. `weight` is an integer between 1 and 10000. A round can accept at most 24576 total weight. Portion capacity is an integer from 1 to 65536. Portion counters count observations regardless of their weight and include the short unfinished portion. `observe` can span more than one portion in a single request. Empty fitting is rejected and leaves the round open.

Ticket quantities are JSON integers or strings such as `"8/3"`. Endpoints are inclusive. The upper endpoint may equal the lower endpoint. The target may be inside or outside the interval. Readings, weighted squared loss, and ticket errors are reduced fraction strings. A bench without a fitted round has a `null` reading. During acquisition of a new round, tuning and reading use the last installed calibration until the fit succeeds.

A reserved code cannot be the destination of a new ticket. Reserving the current code leaves the physical shutter where it is. A held ticket leaves the shutter and latest applied ticket in place. There is room for at most 4096 applied tickets per bench.

`--archive` restores a saved bench, the current and previously applied position, the calibration as issued, and the registry. `--save` can point to the same file. `save` writes a complete replacement only after validating the bench. When no open-round state exists the record can be carried to another invocation; the next `read` reports the restored position and latest ticket.

History offsets begin at 0 before the first applied ticket. Pass `next_after` to the next request with a page size from 1 to 128. Reading historical entries has no effect on the bench.
