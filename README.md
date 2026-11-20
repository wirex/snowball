# SnowBall

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Current production direction engine — 11.20.12

The sole direction-selection engine is **EMA20_1M**. Every active session uses the same completed 1-minute EMA20:

| Market | Session | Direction indicator |
|---|---|---|
| KOR | Regular | EMA20, 1-minute |
| USA | Regular | EMA20, 1-minute |
| USA | Aftermarket | EMA20, 1-minute |
| USA | Day market | EMA20, 1-minute |
| USA | Premarket | EMA20, 1-minute |

There is no session-specific EMA period, no 3-minute or 5-minute EMA confirmation, and no cross-timeframe direction vote.

## Direction rule

- **BULLISH:** the completed 1-minute EMA20 angle is strictly greater than +3°.
- **BEARISH:** the completed 1-minute EMA20 angle is strictly less than -3°.
- **NEUTRAL:** the angle is between -3° and +3°, including both boundaries, or the completed-bar data is not ready.

Each new completed 1-minute candle updates the direction. A forming candle is excluded.

## EMA20 angle calculation

The angle is a normalized EMA slope angle, not a pixel angle from the chart screen:

\`\`\`text
EMA20 = EMA of completed 1-minute closes
slope_pct = (latest_EMA20 / EMA20_N_completed_minutes_ago - 1) * 100
per_minute_slope_pct = slope_pct / N
angle_degrees = atan(per_minute_slope_pct) * 180 / pi
\`\`\`

The default slope lookback is three completed 1-minute candles. The same calculation and ±3° direction thresholds apply to every session.

## Direction and execution

A NEUTRAL result is not BEARISH. It does not select the inverse ETF and does not force-close an existing position. It blocks a new directional entry until the 1-minute EMA20 angle is again outside the neutral band.

The existing verified single-position executor remains in place. On an ordinary confirmed direction change, it sells the previous strategy-managed ETF first, verifies the KIS fill and a refreshed zero balance, and only then buys the new target ETF. Manual-position protection, AUTO/session controls, daily risk limits, whipsaw cooldowns, stop-loss handling, order retries, and market-close liquidation remain independent protections.

BOS/CHoCH are not used to choose BULLISH, BEARISH, or NEUTRAL, and are not included in the normal direction message. Any separately retained risk-only exit protection cannot select or buy the opposite ETF.

## Google Sheets and Telegram

- Direction algorithm name: \`EMA20_1M\`
- Normal direction details: session, EMA20 1-minute angle, final direction
- Verified order requests, fills, and order lifecycle rows: \`ORDER_EXECUTION\`
- The TRADING column C header remains \`DIRECTION_ALGORITHM\`; \`SETTING.MARKET_TYPE\` remains the market selector.

Historical rows are not silently rewritten.

## Supported markets

| Market | BULLISH | BEARISH |
|---|---|---|
| KOR | KODEX 200 (\`069500\`) | KODEX Inverse 2X (\`114800\`) |
| USA | SOXL | SOXS |

## Current version

**11.20.12** — confirmed in \`VERSION = "11.20.12"\` in \`server.py\`.
