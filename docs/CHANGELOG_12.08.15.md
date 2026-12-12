# SnowBall 12.08.15 — Confirmed swing BOS/CHoCH alerts

## Behavior
- Keep the existing completed-5-minute confirmed swing-pivot HH/HL and LH/LL classification.
- On QQQ and SOXX, classify a completed close crossing the latest confirmed swing level in the structure direction as BOS.
- Classify a completed close crossing the opposing confirmed swing level as CHoCH.
- Ignore wick-only breaks, forming candles, unconfirmed/mixed structures, duplicate event keys, and events older than the freshness window.
- Send a separate Telegram structure-break notice, with ticker, prior structure, level, completed close, and KST bar time.
- Persist delivered event keys to prevent repeat alerts across refreshes and restarts.

## Scope and safety
- This is an observation-only alert. It does not change Decision Engine scores/direction, the official direction confirmation counter, ETF selection, AUTO state, orders, exits, session gates, or risk controls.
- USA structure-break alerts are anchored to QQQ and SOXX. Supporting ETFs remain context inputs.

## Version
- `server.py`, `decision_engine.py`, and `forecast_engine.py`: `VERSION = "12.08.15"`.
