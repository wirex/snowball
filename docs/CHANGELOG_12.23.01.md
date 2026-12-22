# SnowBall 12.23.01 — USA 5m EMA Trend-Only Strategy

## Scope

Official USA / SOXL direction only. The previous USA PIVOT_BREAKOUT_V2, confirmed-pivot, micro-structure, BOS, 1m momentum confirmation, and rapid-move reversal branches have been removed from the official strategy module.

KOR strategy and KOR rapid-extra trading behavior are not changed. Broker execution, position reconciliation, order sizing, session limits, AUTO, exits, and risk controls remain in their existing modules.

## Official trend rule

- Source: completed native 5-minute OHLC candles only. 1-minute candles are not used for official direction.
- Indicators: EMA12 and EMA26.
- Trend slope: EMA26 change over the previous 3 completed 5-minute bars.
- Confirmation: the last 2 completed 5-minute bars must both close above EMA12 while EMA12 is above EMA26 for BULLISH; the inverse is required for BEARISH.
- Minimum EMA spread: 0.03%.
- Minimum EMA26 slope: 0.02% over 3 bars.
- Require at least 30 completed 5-minute bars. Forming, stale, and large-gap data are rejected.
- If trend is not fully aligned, data are insufficient, or the feed is stale, official direction and trade decision are WAIT. The last confirmed direction remains only in internal state and is never reused as a displayed BUY/SELL.
- A new direction event is emitted only when the confirmed trend differs from the last confirmed direction.

## Diagnostics

USA direction summaries show completed 5m bar count, EMA12, EMA26, EMA spread, EMA26 slope, and confirmation count. Pivot, BOS, micro-structure, and rapid-reversal details are no longer part of the official USA strategy output.

## Validation

Trend-only tests cover rising/falling trends, flat/sideways conditions, insufficient bars, forming/stale candles, consecutive-bar confirmation, and direction state transitions.