# 12.01.20 — Versioned engine-state runtime extraction

## Changes
- Move `_load_engine_state_document()`, `save_engine_state()`, and `apply_saved_engine_state()` from `server.py` to `engine_state_runtime.py`.
- Install the moved functions into the original shared server namespace using `bind_server_function`; callers continue to resolve the same global settings, locks, helper functions, and loggers.
- Keep `state_persistence_runtime.py` as the lower-level JSON read / atomic-write utility.

## Preserved behavior
- `trading_state.json` remains schema version 2.
- Legacy single-market documents still migrate to the correct KOR or USA session bucket.
- Last confirmed direction preservation, per-market reset-date logic, session EMA confirmation/angle state, and timing-notice recovery remain unchanged.
- `STATE_SAVE_LOCK`, `.tmp` + `os.replace`, JSON formatting, and the original `fsync=False` save behavior remain unchanged.
- No startup call was added for `apply_saved_engine_state()`; this extraction does not alter the current startup sequence.
- Broker holdings checks, position adoption, pending-order reconciliation, order submission, and exits are untouched.

## Validation
- New tests cover installer namespace binding, missing-file defaults, version-2 reads, and legacy single-market migration.
- Existing session-reset and directional-target retention tests now inspect the owning runtime module.
