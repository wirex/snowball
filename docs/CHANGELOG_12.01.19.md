# 12.01.19 — Shared state persistence and session-state isolation

## Changes
- Add `state_persistence_runtime.py` for common JSON reads and atomic temporary-file replacement.
- Keep file-specific schemas, defaults, error handling, safety flags, save throttles, formatting, and locks in their owning runtime functions.
- Reuse shared JSON helpers for the trade journal, manual-position state, USA range-guard state, KOR VWAP input state, Decision Engine trade ledger, legacy USA ORB migration state, market-regime state, and USA market-bar history.
- Add KOR/USA market-bucket set/remove helpers and use them when clearing session-scoped engine, daily-equity, and whipsaw state so the other market's bucket is preserved.
- Ensure explicit KOR/USA signal resets do not roll back market-keyed pattern/signal-notice maps after the target market is cleared.
- Route `trading_state.json` low-level JSON reads and atomic writes through the helper while retaining its version-2 schema, legacy single-market migration, last-direction restoration, outer `STATE_SAVE_LOCK`, and no-fsync write behavior.
- Leave broker position adoption, pending-order reconciliation, and position-exit handling unchanged.
- Synchronize `server.py` and `decision_engine.py` to `VERSION = "12.01.19"`.

## Validation
- Compile the new state runtime and run helper, session-isolation, order/position recovery, and full unit tests.
- No KIS account or order endpoint is called by the refactor.
