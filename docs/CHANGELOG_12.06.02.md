# SnowBall 12.06.02 — Dual-market flash-crash protection

## Scope
- Extend the independent one-minute flash-crash protection from KOR to USA.
- Preserve the existing KOR/USA Decision Engine scores, factor weights, and two-sample direction confirmation.

## KOR
- Monitor completed KODEX 200 (069500) 1-minute OHLCV bars during KOR regular hours.
- Detect short-horizon downside shocks, lower-low breaks, EMA5/EMA12 weakness, 15-minute drawdown, and volume-backed selling.
- A confirmed event blocks new KOR automatic BUY entries and requests liquidation of a held KODEX 200 long.
- Submit the KRX ETF limit SELL five won below the live best bid; use latest KIS price minus five won only when the bid is unavailable.
- Retain the KOR crash latch across KST date rollover until three completed closes reclaim EMA5 with positive 3m momentum, KIS verifies the KODEX 200 balance is flat, and the three-minute cooldown expires.

## USA
- Read actual completed KIS SOXX and QQQ 1-minute candles from the existing per-symbol SQLite database during DAY, PREMARKET, REGULAR, and AFTER sessions.
- Use SOXX as the primary semiconductor-risk benchmark and QQQ as a secondary cross-check. QQQ emergency confirmation is accepted only when SOXX is already in its warning state.
- Use USA-specific faster thresholds: warning at 3m -0.20%, 5m -0.35%, or 15m drawdown -0.55% below EMA5; confirmed structure break at 3m -0.45% with a lower low and EMA5 break; extended drop at 5m -0.70%, 15m drawdown -0.90%, and EMA5 break; volume-backed 1m low break at -0.30% with at least 1.7x relative volume; emergency shock at 3m -0.90%, 5m -1.30%, or 1m -0.55% with a lower low.
- A confirmed event blocks new USA Decision Engine BUY entries and requests a protective exit only for an existing SOXL long. SOXS is not automatically liquidated by a downside-market alert.
- Submit the SOXL limit SELL one U.S. ETF tick ($0.01 for SOXL-class prices at/above $1) below the live best bid. If the bid is unavailable, use the latest KIS price minus one tick; if both are unavailable, do not submit an unpriced order. Because the KIS order bridge serializes U.S. limit prices to two decimals, prices below USD 1 fail closed.
- Retain the USA crash latch across the New York trading-date rollover until three completed SOXX closes reclaim EMA5 with positive 3m momentum, KIS verifies SOXL balance is flat, and the three-minute cooldown expires.
- Existing AUTO/session gates, manual-position protection, pending-order reconciliation, and post-order balance verification remain in force.

## Tests
- KOR and USA market-specific detector profiles, completed-bar gap handling, and recovery criteria.
- KOR five-won and USA one-cent aggressive exit-price calculation.
- SOXL-only USA risk exit; SOXS remains held on a downside-market alert.
- Crash-lock persistence across market-date rollover.
- Runtime installer tests updated for the USA risk and execution helpers.

## Version
- `server.py`: `VERSION = "12.06.02"`
- `decision_engine.py`: `VERSION = "12.06.02"`
- `forecast_engine.py`: `VERSION = "12.06.02"`
