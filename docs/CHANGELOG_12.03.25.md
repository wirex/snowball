# SnowBall 12.03.25 — Verify fresh balance at liquidation deadline

## Changes
- Keep the worksheet-driven CLOSE sell-only liquidation policy for KOR and USA.
- At CLOSE, automatic and manual BUY remain blocked; the close supervisor may SELL through CLOSE+10 minutes.
- At the deadline, require a KIS balance snapshot no older than 20 seconds before declaring a position flat.
- Treat missing or stale balance data as UNVERIFIED and report it rather than falsely declaring full liquidation.
- Do not treat a completed SELL order awaiting a fresh balance as a still-working order when a fresh balance confirms zero remaining quantity.
- Keep normal strategy exits, risk exits, /auto, exchange-session, holiday, and broker safeguards unchanged.
- Synchronize VERSION = "12.03.25" in server.py, decision_engine.py, and forecast_engine.py.

## Validation
- Existing side-aware order-window and market-close supervisor tests cover CLOSE/CLOSE+10 boundaries, midnight wrap, order cancellation, and restart priority.
- GitHub Actions must complete successfully before merge; previous workflow runs did not expose usable job-step logs.
