# SnowBall

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Current production direction engine — 11.21.03

The direction engine uses one EMA20 calculated from completed 5-minute candles in the active session. Every session uses the same interval; no other timeframe confirms or delays the signal.

| Market | Session | EMA | Candle interval |
|---|---|---:|---:|
| KOR | Regular | EMA20 | 5 minutes |
| USA | Regular | EMA20 | 5 minutes |
| USA | After-market | EMA20 | 5 minutes |
| USA | DAY market | EMA20 | 5 minutes |
| USA | Premarket | EMA20 | 5 minutes |

Every session uses EMA20 on completed 5-minute candles. The system groups the existing 1-minute source observations into exact 5-minute candles and accepts a bucket only when all five consecutive minute observations are present. A forming 5-minute candle is never included. USA REGULAR is continuous across the PREMARKET→REGULAR boundary: completed PREMARKET 5-minute candles from the same New York date seed the EMA. For USA REGULAR, same-date PREMARKET candles count toward this history and continue into the live REGULAR calculation. The latest five completed 5-minute candles determine the slope. This lets the engine calculate from eligible PREMARKET history at the REGULAR open without waiting for 25 new REGULAR candles. Other USA sessions retain their own session-history isolation. For the USA DAY market, the KST window is used for filtering, then candle timestamps are restored to New York exchange time for consistent event and whipsaw time comparisons.

## Runtime polling

- USA live price and risk monitoring continues on the existing 2-second loop.
- The SESSION_EMA engine reads the existing 1-minute source as it advances, but recalculates its direction only when a new exact completed 5-minute candle is available. One-shot direction/BOS event flags are cleared when the cached result is reused.
- The `[QUANT]` diagnostic is written once for each newly processed completed 1-minute candle.

## Smart Money Flow observation — 11.20.23

- USA DAY only: observes SOXL/SOXS when the existing KIS quote path receives a fresh snapshot.
- Samples SOXL once every 5 seconds during USA DAY using the existing KIS current-price endpoint, then reuses cumulative volume (`tvol`) and last price. No 2-second extra poll is added.
- Compares the latest 30-second volume increase with the preceding 180-second observed baseline. A two-check confirmation and 90-second same-event cooldown reduce repeated alerts.
- Estimates buy/sell pressure only from price upticks/downticks. Unchanged-price volume is kept unclassified.
- Alerts are observation-only. They do not modify EMA20, QUANT direction, entry filters, or orders.
- Important limitation: this first pass is based on REST quote snapshots, not every individual trade or Level-2 book updates. It is a rough early-warning signal, not proof of institutional buying or hidden orders. The initial baseline warms up for up to 2 minutes.

## Direction rule

- **BULLISH:** session EMA angle is strictly greater than +2.5°.
- **BEARISH:** session EMA angle is strictly less than -2.5°.
- **NEUTRAL:** angle is from -2.5° through +2.5°, including both boundaries, or the required completed-candle history is not ready.

The angle is calculated from the EMA percentage slope between the latest EMA20 and the EMA20 five completed 5-minute candles earlier:

`slope_pct = (latest_EMA / EMA_5_completed_5m_candles_ago - 1) × 100`

`angle_degrees = atan(slope_pct / 5) × 180 / pi`

This is a normalized indicator angle, not the pixel angle seen on a chart. Screen zoom, chart height, and price-axis scaling therefore do not change the calculated value. The angle formula, EMA20 period, five-bar lookback, and +/-2.5-degree thresholds are unchanged; only the candle interval has changed to 5 minutes. The slope lookback is fixed at five completed 5-minute candles in every session. The engine needs at least 25 completed 5-minute candles (20 EMA periods + 5 slope-lookback candles) before it can classify direction. For USA REGULAR, same-date PREMARKET candles count toward this history and continue into the live REGULAR calculation.

A directional state change requires **two consecutive, distinct completed 5-minute candles** whose calculated angles both satisfy the same directional threshold. The first qualifying candle creates a pending candidate and keeps the currently published direction; the second consecutive qualifying candle confirms the new direction. Repeated processing of the same candle does not increase the count. A NEUTRAL reading clears a pending candidate immediately; a qualifying candle in the other direction restarts the count at 1/2. Pending 1-minute confirmation state is discarded during the timeframe migration while the last published direction is preserved. The new pending candidate is saved and restored across process restarts, but is not carried across a new market date.

## Retained display state

- The ETF selected by the latest confirmed BULLISH/BEARISH direction is remembered separately from the live direction. A NEUTRAL reading keeps the previous target visible but does not authorize a new entry or change the trading direction.
- Current-session direction is calculated from the active session's completed EMA20 candles, with the explicit USA PREMARKET→REGULAR continuation described above. A separately restored prior-session angle may still be shown as display-only fallback when no eligible candle history exists; that cached angle is never used to classify or execute the current direction.
- The remembered target and display angle survive DAY/PREMARKET transitions, daily risk resets, and process restarts inside the two-day engine-memory window. `/reset` and the full two-day engine reset clear both values.

## Direction and execution

The only published direction states are **BULLISH**, **BEARISH**, and **NEUTRAL**.

A NEUTRAL result is not BEARISH. It does not select the inverse ETF and does not force-close an existing position. It blocks a new directional entry until the active session EMA leaves the neutral band.

The verified single-position executor remains in place. On a confirmed direction change, it sells the previous strategy-managed ETF first, verifies the KIS fill and refreshed zero balance, and only then buys the new target ETF. Manual-position protection, AUTO/session controls, daily risk limits, whipsaw cooldowns, stop-loss handling, order retries, and market-close liquidation remain independent protections.

BOS/CHoCH do not select or confirm the direction. The separate risk-only exit path remains independent and cannot buy the opposite ETF.

## EMA20 trend persistence gate

The final direction remains controlled only by the completed 5-minute EMA20 angle and its existing two-bar confirmation. A separate trend-persistence observer grades entry quality without changing BULLISH/BEARISH/NEUTRAL.

- **EARLY:** the EMA angle improves for two consecutive completed 5-minute bars and at least one completed close or a matching HL/LH structure supports the candidate. This is an early candidate only; new entries remain blocked.
- **CONFIRMED:** the published EMA direction matches the angle sign, two consecutive completed 5-minute closes remain on the matching side of EMA20, and a matching Higher Low / Lower High or an aligned 5-minute BOS breakout is present. New entries are allowed.
- **WHIPSAW_RISK:** the angle candidate conflicts with the published direction without early price/structure support, or two completed closes are on the opposite side of EMA20 without a supporting structure. New entries are blocked.
- **WAIT:** evidence is insufficient. New entries are blocked.

The check is symmetric for bullish and bearish directions. It only changes the new-entry filter; opposite-position sells, sell verification, stop-loss, BOS risk exits, and other risk-management paths remain available. The existing EMA angle formula, 5-bar lookback, +/-2.5-degree band, and two completed 5-minute direction confirmations are unchanged.

## Whipsaw protection and reset

A whipsaw is counted when the confirmed EMA direction completes a BULLISH → BEARISH → BULLISH or BEARISH → BULLISH → BEARISH round-trip within the 10-minute recovery window.

- Every completed whipsaw sends a Telegram alert with the daily count, remaining allowance, and current cooldown.
- Consecutive completed whipsaws retain the exponential BUY cooldown. A stable interval longer than the recovery window resets only the consecutive cooldown stage; it does not erase the day's accumulated whipsaw count.
- The daily whipsaw limit uses `MAX_DAILY_TRADES`, whose source default is **6**. A value explicitly set in Google Sheets overrides the source default.
- When the daily count reaches the configured limit, new automatic entries are stopped for the rest of that market trading date. Existing-position SELL, stop-loss, and risk exits remain available. `/auto on` alone does not clear this daily lock.
- Use only `/reset` to reset both KOR and USA daily risk, signal, and whipsaw states. Market-specific `/reset KOR` and `/reset USA` options are no longer supported. After resetting, use `/auto on` when ready to resume automatic trading.
- If emergency liquidation has an unverified remaining position, `/reset` preserves the protective BUY lock until that balance is verified.

## Google Sheets and Telegram

- New direction rows use the single canonical setting `EMA20_5M` in every session. Historical rows are not silently rewritten.
- TRADING columns D/E are `SYMBOL` and `PRICE`. Direction/startup/trade-signal rows record the target ETF and its KIS current quote at the event: BULLISH → SOXL (USA) / 069500 (KOR); BEARISH → SOXS (USA) / 114800 (KOR). NEUTRAL rows leave both cells blank. If a live quote is unavailable (for example, USA GAP), the symbol is kept and PRICE remains blank. D1/E1 are filled only when their headers are empty; existing headers and historical rows are preserved.
- Normal direction messages publish only the final direction state.
- USA/KOR session lifecycle changes deliver END and START as separate Telegram messages. Each message includes its own detection time; if one send fails, only that message is retried, without repeating the message already delivered.
- Verified order requests, fills, and order lifecycle rows remain `ORDER_EXECUTION`.
- The TRADING column C header remains `DIRECTION_ALGORITHM`; `SETTING.MARKET_TYPE` remains the market selector.
- Historical rows are not silently rewritten.

## Supported markets

| Market | BULLISH | BEARISH |
|---|---|---|
| KOR | KODEX 200 (`069500`) | KODEX Inverse 2X (`114800`) |
| USA | SOXL | SOXS |

## Current version

**11.21.03** — confirmed in `VERSION = "11.21.03"` in `server.py`.
