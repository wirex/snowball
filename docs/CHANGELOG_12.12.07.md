# SnowBall 12.12.07

## USA major-vertex filtering

- Keep inverse-pivot highs on completed SOXL 1-minute bars with a four-candle left window (candidate included), three completed right-side candles, and a close-based 0.30% reversal.
- Make bearish standard-pivot lows use the mirrored confirmation: the same four-candle left window, three completed right-side candles, and a close-based 0.30% rebound. A further low is not armed until price declines 0.30% from the intervening highest close.
- Require at least five minutes between consecutive confirmed pivot vertices, comparing the original pivot-candle timestamps rather than the later confirmation time.
- Pivots inside the five-minute spacing window are discarded and do not move the comparison baseline. Every time-eligible pivot advances the shared spacing clock even when it does not change direction. The coordinator enforces the interval as a final guard and migrates the newest persisted pivot timestamp from engine state after upgrade.
- Keep the separate rapid-move override (1-minute 1.00%, 2-minute 1.25%, 3-minute 1.50%) outside the pivot-spacing filter.
- Preserve strict BULLISH/BEARISH alternation, SOXL/SOXS mapping, AUTO/order gates, market-session controls, and risk limits.

## Validation

- Add regression coverage for 7-bar high/low confirmation, the symmetric 0.30% reversal rules, five-minute spacing (including the exact five-minute boundary), rapid-move exemption, and persisted-state migration.
- No live broker-order or live-trading validation is implied by unit tests or CI.
- Source version declarations in server.py, decision_engine.py, forecast_engine.py, and kor_crash_warning_runtime.py are aligned to 12.12.07.
