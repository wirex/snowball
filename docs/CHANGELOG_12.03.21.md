# SnowBall 12.03.21 — Restart-safe daily risk state

## Daily risk state persistence
- Persist the active market's daily trade count, realized loss count, total loss count, realized return, cumulative Equity loss, daily shutdown latch, and consecutive-loss count.
- Persist the market's daily Equity baseline/current value/loss percentage and the baseline/session timestamps.
- Persist remaining stop-loss cooldowns, stop-loss cooldown-until, re-entry wait state, and EMA520 whipsaw protection state.
- Use an atomic JSON snapshot at `daily_risk_state.json`; restore only a snapshot whose session date matches the current KOR/USA session.
- Restore the state and run the initial session rollover before starting trading workers.
- When a same-session snapshot exists, a server restart advances the engine-session marker without clearing daily risk counters or recapturing the daily Equity baseline.
- When the snapshot is unreadable or malformed, fail closed: preserve the shutdown latch and block new automatic entries instead of silently starting with zeroed risk counters.

## What did not change
- KOR/USA Decision Engine scoring and direction thresholds are unchanged.
- NEUTRAL Telegram timing still derives BUY/SELL from two same-direction score changes of at least 3 points with at least 60% factor-direction agreement. This is a score-momentum notification while the market state remains NEUTRAL; it is not itself a confirmed BULLISH/BEARISH state transition or a broker order.
- The actual order/session/worksheet/risk gates remain separate and unchanged.

## Validation
- Added persistence tests for same-session recovery, stale-session rejection, expired cooldown filtering, damaged-file fail-closed handling, and per-market snapshot preservation.
- Added rollover tests proving same-day restart recovery is performed before worker startup.
