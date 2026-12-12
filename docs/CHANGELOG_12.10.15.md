# 12.10.15 — AUTO OFF is a KIS-order-only gate

## Behavior

- `/auto on` and `/auto off` control only automatic BUY/SELL submission to KIS.
- Market/session monitoring and market-data collection continue in both states.
- Direction analysis, SOXX HH/HL and LH/LL structure detection, BOS handling, and trade-signal confirmation continue in both states.
- Telegram notifications and confirmed BUY/SELL worksheet records continue in both states.
- KIS read-only quote/balance queries, account-position adoption, pending-order reconciliation, and position-state updates continue in both states.
- Stop-loss condition monitoring, strategy exits, and market-close supervision continue in both states.
- The shared order executor blocks automatic KIS submissions when AUTO is OFF, including a second check after acquiring the order lock.
- A blocked order is recorded as `BLOCKED/AUTO_OFF`; it does not become a fake pending broker order or an ordinary order failure.
- Existing manual Telegram order behavior remains unchanged.

## Implementation

- Removed AUTO-dependent early returns from the market-regime, order-decision, position-exit, session, stop-loss, account-adoption, and market-close monitoring paths.
- Kept AUTO checks at the final automatic KIS submission boundary.
- Updated Telegram help/status wording so AUTO OFF is no longer described as a system-wide observation or monitoring pause.
- Added regression tests for session eligibility, signal processing, balance/position reconciliation, stop monitoring, market-close supervision, and the final KIS order gate.

## Version

- `server.py`: `VERSION = "12.10.15"`
- Startup version comment: `# Version: 12.10.15`
