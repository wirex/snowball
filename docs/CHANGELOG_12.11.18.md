# 12.11.18 — AUTO OFF account-check isolation

## Policy
- AUTO OFF no longer runs KOR/USA equity-baseline capture, equity-risk sampling, or retries missing account equity.
- AUTO OFF skips automatic startup-position adoption and legacy position migration.
- The background Decision Engine position poller skips pending-order reconciliation while AUTO OFF.
- AUTO ON retains the existing fresh KIS balance initialization, equity baseline, and position-adoption flow.
- Explicit Telegram manual-order commands retain their temporary KIS balance/order/fill permission while AUTO OFF.
- Market-data collection, direction analysis, and diagnostic signals remain active while AUTO OFF.

## Diagnostics
- The empty, never-refreshed balance cache is no longer reported as a decades-old KIS snapshot.
- The 30-second missing-equity baseline warning is no longer emitted while AUTO OFF.

## Version
server.py, decision_engine.py, and forecast_engine.py declare VERSION = "12.11.18".
