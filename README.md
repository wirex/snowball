# SnowBall

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Current production direction engine — 11.20.16

The direction engine uses exactly one EMA and one candle interval for the active session. It does not combine timeframes or wait for another timeframe to confirm.

| Market | Session | EMA | Candle interval |
|---|---|---:|---:|
| KOR | Regular | EMA20 | 1 minute |
| USA | Regular | EMA20 | 1 minute |
| USA | After-market | EMA20 | 1 minute |
| USA | DAY market | EMA20 | 1 minute |
| USA | Premarket | EMA20 | 1 minute |

Every session uses EMA20 on its own completed 1-minute candles. No 3-minute or 5-minute EMA is used for direction, and no other timeframe confirms or delays the signal. The selected session's own completed candles are used. Previous completed candles from the same session type may seed the EMA; candles from other session types are excluded. A forming candle is never included. For the USA DAY market, the KST window is used for filtering, then candle timestamps are restored to New York exchange time for consistent event and whipsaw time comparisons.

## Direction rule

- **BULLISH:** session EMA angle is strictly greater than +3°.
- **BEARISH:** session EMA angle is strictly less than -3°.
- **NEUTRAL:** angle is between -3° and +3°, including both boundaries, or the required same-session completed-candle history is not ready.

The angle is calculated from the EMA percentage slope between the latest EMA20 and the EMA20 five completed 1-minute candles earlier:

`slope_pct = (latest_EMA / EMA_5_completed_candles_ago - 1) × 100`

`angle_degrees = atan(slope_pct / 5) × 180 / pi`

This is a normalized indicator angle, not the pixel angle seen on a chart. Screen zoom, chart height, and price-axis scaling therefore do not change the calculated value. The slope lookback is fixed at five completed 1-minute candles in every session. The engine needs at least 25 completed candles (20 EMA periods + 5 slope-lookback candles) before it can classify direction.

## Direction and execution

The only published direction states are **BULLISH**, **BEARISH**, and **NEUTRAL**.

A NEUTRAL result is not BEARISH. It does not select the inverse ETF and does not force-close an existing position. It blocks a new directional entry until the active session EMA leaves the neutral band.

The verified single-position executor remains in place. On a confirmed direction change, it sells the previous strategy-managed ETF first, verifies the KIS fill and refreshed zero balance, and only then buys the new target ETF. Manual-position protection, AUTO/session controls, daily risk limits, whipsaw cooldowns, stop-loss handling, order retries, and market-close liquidation remain independent protections.

BOS/CHoCH do not select or confirm the direction. The separate risk-only exit path remains independent and cannot buy the opposite ETF.

## Google Sheets and Telegram

- New direction rows use the single canonical setting `EMA20_1M` in every session. Historical rows are not silently rewritten.
- Normal direction messages publish only the final direction state.
- Verified order requests, fills, and order lifecycle rows remain `ORDER_EXECUTION`.
- The TRADING column C header remains `DIRECTION_ALGORITHM`; `SETTING.MARKET_TYPE` remains the market selector.
- Historical rows are not silently rewritten.

## Supported markets

| Market | BULLISH | BEARISH |
|---|---|---|
| KOR | KODEX 200 (`069500`) | KODEX Inverse 2X (`114800`) |
| USA | SOXL | SOXS |

## Current version

**11.20.16** — confirmed in `VERSION = "11.20.16"` in `server.py`.
