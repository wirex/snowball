# 12.14.02 — Pause USA KIS collection outside live sessions

## Session-aware market-data collection
- The shared USA market-data snapshot gate now permits KIS collection only during `DAY`, `PREMARKET`, `REGULAR`, and `AFTER`.
- `GAP`, `CLOSED`, and unknown session classifications disable KIS collection, including forced refresh requests.
- Existing per-symbol SQLite snapshots are still read on each observer tick, so STR/PROB diagnostics and KOR's compact U.S.-market context continue to run with appropriately aging data.
- KIS collection resumes automatically when the next supported USA session begins.
- The change affects market-data requests only. `/auto` authorization, order execution, strategy signals, positions, and risk controls are unchanged.

## Validation
- Added regression tests for all supported live sessions, `GAP`, `CLOSED`, and unknown session fail-closed behavior.
- Verified the read-only SQLite snapshot path remains active when live KIS collection is paused.
