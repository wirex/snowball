# 12.02.22 — Sparse Trend Diagnostics and Decision Engine Labels

## Sparse ETF WAIT diagnostics

- Preserve the trend analyzer's exact reason in each factor row, including sparse timestamp-span, short/wide horizon-reference, and three-window OHLC-structure failures.
- Display the full reason beside the ETF freshness/bar diagnostics rather than reducing every not-ready trend to a generic bar-count shortage.
- Keep actual observed bar count separate from the last consecutive tail count. Insufficient inputs remain WAIT / DATA_WAIT.

## Direction algorithm label

- Set the runtime defaults for `RESOLVED_ENGINE` and `CURRENT_RESOLVED_MARKET_TYPE` to `DECISION_ENGINE`.
- Attribute all direction, startup direction, final direction, and trade-signal worksheet rows to `DECISION_ENGINE`, even if a startup event is recorded before market-session synchronization.
- Keep operational SYSTEM/SESSION/MODE rows and observation-only watcher labels separate.
- Do not change trend scores, market direction, order permission, position handling, or risk gates.

## Regression tests

- Verify a sparse trend WAIT reason (including the actual structure condition) survives through the forecast factor row.
- Verify direction rows are classified as `DECISION_ENGINE` even if a stale `SESSION_EMA` value exists in runtime configuration.
- Verify KOR and USA resolved-engine display synchronization both select `DECISION_ENGINE`.

## Version

- server.py: `VERSION = "12.02.22"`
- decision_engine.py: `VERSION = "12.02.22"`
- forecast_engine.py: `VERSION = "12.02.22"`

The sparse trend calculation and its no-synthetic-bar safeguards are unchanged.
