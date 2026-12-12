# 11.23.04 — 1-minute EMA countertrend risk exit

## Summary

- Keep completed 5-minute EMA20 as the only authority for the published direction and target ETF.
- Add a risk-only exit observer for a strong opposite 1-minute EMA20 trend.
- Require two consecutive, distinct completed 1-minute bars with an opposite EMA angle beyond ±2.5° and both latest closes aligned on the same side of EMA20.
- Reprocessing the same completed minute cannot increase the confirmation count. A missing minute or a session change restarts the count.
- Once confirmed, use the existing exit-only execution path: sell strategy-managed holdings only, preserve manual-protected holdings, verify KIS sell/balance state, and never buy the opposite ETF.
- Preserve existing 5-minute direction confirmation, whipsaw controls, session gates, and stop-loss handling.

## Validation

- Added tests for two-bar confirmation, duplicate-bar suppression, missing-minute reset, neutral-angle rejection, realignment reset, session reset, and server integration.
- Live-order behavior must still be verified after deployment.
