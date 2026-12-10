# SnowBall 12.10.40 — TRADING worksheet AUTO command audit

## Changes

- Include explicit Telegram trading commands in the TRADING worksheet history.
- Record /auto on, /auto off, and their /at aliases with the market, timestamp, and a clear AUTO ON/OFF action label in SUMMARY.
- Do not record /auto or /at status-only queries as trading actions.
- Keep confirmed BUY/SELL strategy events and the startup version banner unchanged.
- Keep direction snapshots, startup-restored direction notices, and structure-only observations excluded.
- AUTO authorization, order routing, broker execution, session windows, and risk controls are unchanged.

## Validation

- Added regression coverage for command-row recognition, AUTO toggle auditing, status-query exclusion, and worksheet allow-list behavior.
- GitHub Actions status must be checked separately; no live Telegram, Google Sheets, or KIS transaction was performed in this change.

## Version

- server.py, decision_engine.py, and forecast_engine.py: VERSION = 12.10.40.
