# SnowBall

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Current production engine — 11.20.09

The only direction-selection engine is **EMA20_1M_5M_CONFIRM**:

- **1-minute EMA20 is the primary direction.** Calculate EMA20 from completed KIS 1-minute candles and derive its normalized slope angle.
- **5-minute EMA20 confirms the 1-minute direction.** Build a 5-minute candle only when all five 1-minute observations are complete, calculate EMA20 from completed 5-minute closes, and derive the same normalized angle.
- **BULLISH:** both angles are strictly greater than +3°.
- **BEARISH:** both angles are strictly less than -3°.
- **NEUTRAL / WAIT:** either angle is between -3° and +3°, either timeframe is not ready, or the two timeframes disagree. The exact +3° and -3° boundaries are neutral.

A directional result is therefore never produced by EMA5/EMA10 crossover, swing pivots, or a 5-minute BOS event. The final direction, Telegram reports, and Google Sheets direction rows use the same `EMA20_1M_5M_CONFIRM` engine identifier.

## EMA20 angle calculation

The displayed angle is a normalized per-candle EMA slope angle, not a screen-pixel angle. One candle is the horizontal unit and one percentage point is the vertical unit; the formula is independent of chart zoom and price-axis scaling. The decision band is strictly between -3° and +3° (including both boundary values).

```text
EMA = EMA20 of completed closes
slope_pct = (current_EMA20 / EMA20_N_completed_bars_ago - 1) * 100
per_bar_slope_pct = slope_pct / N
angle_degrees = atan(per_bar_slope_pct) * 180 / pi
```

Default settings are three completed candles for each timeframe's slope lookback. The angle is calculated from percentage points per candle, not multiplied by an arbitrary configured threshold. For example, a +0.39% EMA20 change across three candles is about +7.41°, not +50°. The strict decision boundary remains unchanged: angles greater than +3° are BULLISH, angles less than -3° are BEARISH, and the inclusive -3° to +3° band is NEUTRAL. This is a stable normalized slope angle, not a pixel angle that changes with chart zoom.

## Direction and order behavior

| 1-minute EMA20 | 5-minute EMA20 | Final direction | New directional order |
|---|---|---|---|
| Above +3° | Above +3° | BULLISH | Eligible for the bullish ETF |
| Below -3° | Below -3° | BEARISH | Eligible for the bearish ETF |
| -3° to +3° | Any | NEUTRAL | Blocked |
| Directional | Neutral / opposite | NEUTRAL | Blocked |
| Not ready | Any | NEUTRAL / WAIT | Blocked |

A neutral result does not mean BEARISH. It does not choose the inverse ETF and does not force-close an existing position. It prevents a new directional buy or ordinary direction switch until both EMA20 timeframes agree again. A return from NEUTRAL to a confirmed directional result is treated as a fresh direction event.

## Separate BOS / CHoCH risk management

The 5-minute BOS/CHoCH observer remains separate from the EMA20 direction engine:

- CHoCH is an early-warning / observation event.
- A fresh, completed, confirmed countertrend BOS may request risk-only liquidation of a strategy-managed holding.
- BOS/CHoCH cannot set the final direction, confirm the EMA20 direction, or buy the opposite ETF.
- A price-action shock may update the BOS risk-management observation, but it cannot replace the EMA20 final direction or create an entry.

This separation keeps structural risk information without allowing the old `SWING30_STRUCTURE_30` algorithm to select the market side.

## Execution safety retained

The existing verified single-position executor remains in place. On an ordinary confirmed direction change, it sells the previous strategy-managed ETF first, verifies the KIS fill and a refreshed zero balance, and only then buys the new target ETF. Manual-position protection, AUTO/session controls, daily risk limits, whipsaw cooldowns, stop-loss handling, order retries, and market-close liquidation remain independent protections.

A NEUTRAL direction holds the current position and cannot default to the inverse side. A 5-minute BOS exit-only request cannot create an opposite-side BUY.

## Google Sheets and Telegram

- Direction, startup-direction, BUY SIGNAL, and direction-based `[매매]` rows: `EMA20_1M_5M_CONFIRM`
- Verified order requests, fills, and order lifecycle rows: `ORDER_EXECUTION`
- 5-minute CHoCH/BOS observation rows: `BOS_CHOCH_WATCH_5M`
- The TRADING column C header remains `DIRECTION_ALGORITHM`; `SETTING.MARKET_TYPE` is separate.

Old `SWING30_STRUCTURE_30`, `SWING30_BOS_5M`, `SWING20_STRUCTURE_20`, and `EMA520_CROSS_1M` values are accepted only as legacy input aliases. New direction rows are written as `EMA20_1M_5M_CONFIRM`; historical rows are not silently rewritten.

Telegram direction diagnostics show the 1-minute EMA20 angle, 5-minute EMA20 angle, confirmation status, and final direction. A direction signal is not itself proof of an order or fill.

## Time and market controls

All live wall-clock comparisons use KST-aware timestamps. USA exchange-local bar timestamps are converted using the configured source timezone. The existing market-session, regular-session, order-window, opening/closing guard, and market-close rules remain in force.

## Supported markets

| Market | BULLISH | BEARISH |
|---|---|---|
| KOR | KODEX 200 (`069500`) | KODEX Inverse 2X (`114800`) |
| USA | SOXL | SOXS |

## Current version

**11.20.09** — confirmed in `VERSION = "11.20.09"` in `server.py`.
