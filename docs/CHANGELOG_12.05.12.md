# SnowBall 12.05.12 — Immediate emergency Hard Stop after AUTO ON

## Changes
- Remove the `STOP_ARM_TS` 180-second pause from the `/auto on` path.
- Remove the matching wait/log branch from `stop_loss_thread()`.
- The emergency Hard Stop is now evaluated on the normal risk-monitor cycle immediately after AUTO is enabled, as soon as existing session, engine, balance, manual-position, and fresh-quote checks permit.
- Keep `AUTO_SWITCH_ARM_TS` as a separate 180-second anti-whipsaw guard for normal automatic opposite-ETF switching. It does not pause the emergency Hard Stop.
- No market direction scoring, order-sizing, ordinary strategy exit, or KOR/USA market-selection behavior is changed.

## Validation
- Add regression coverage confirming that `/auto on` no longer sets `STOP_ARM_TS`, and the emergency stop thread no longer observes that timer.
- Preserve the independent `AUTO_SWITCH_ARM_TS` anti-whipsaw behavior.
- Version aligned to `12.05.12` in `server.py`, `decision_engine.py`, and `forecast_engine.py`.
