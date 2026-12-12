# 12.10.19 — Restore the full previous USA Decision Engine message on restart

## Behavior
- Save the exact full USA `[DIRECTION] [DECISION ENGINE] [SOXX STRUCTURE]` status message on each newly published SOXX status, together with its KST timestamp, direction, status, and SOXX source key.
- On process restart, restore and send that complete saved message before new market-worker evaluations, preserving the original ETF scores, structure assessment, data quality diagnostics, and trade-basis lines.
- Wrap the original message in a `[STARTUP DIRECTION]` historical-restoration header and explicitly state that it is not a new direction signal or order instruction.
- Use the previous compact pivot snapshot only for older state files that do not contain the full status message.
- Keep the one-shot startup latch pending when Telegram delivery fails; consume it only after a successful send.
- Permit only this explicitly marked saved-status restoration message to bypass the generic SOXS/inverse-ETF message filter. No trade-event worksheet row or broker order is created.

## Version
- `server.py`: `VERSION = "12.10.19"`
- `decision_engine.py`: `VERSION = "12.10.19"`
- `forecast_engine.py`: `VERSION = "12.10.19"`

## Regression coverage
- Verify the previous full USA final message is restored ahead of a conflicting compact pivot snapshot.
- Verify the restoration message can pass the Telegram inverse-ETF filter.
- Verify full USA status messages are persisted with their evaluation timestamp.
