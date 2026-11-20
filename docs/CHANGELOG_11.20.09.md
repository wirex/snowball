# Version 11.20.09 — EMA20 angle calibration and direction isolation

## EMA20 angle

- Replace the old threshold-ratio angle display (which could inflate ordinary EMA changes to 50–80 degrees) with percentage change per candle:
  `angle = degrees(atan(slope_pct / lookback_bars))`.
- Use the same formula for completed 1-minute EMA20 and completed 5-minute EMA20.
- The decision band is strict: exactly -3° and +3° are NEUTRAL; only angles above +3° are BULLISH and below -3° are BEARISH.
- File and Telegram diagnostics format angles to two decimal places.
- Display the per-candle percentage slope alongside the angle for verification.

## Direction source and legacy paths

- Keep 1-minute EMA20 as the primary candidate and 5-minute EMA20 as mandatory confirmation.
- Disable USA Deep Reversal and KOR early/deep reversal overrides while the EMA20 confirmation engine is active.
- Prevent persisted SWING30 event labels from appearing as the current direction reason.
- Keep 5-minute BOS/CHoCH in the separate observation / risk-only liquidation path.

## USA DAY data

- Restrict EMA20 1m and 5m calculations to USA DAY-session candles.
- Recover archived DAY candles to warm up the 5-minute EMA20 history.
- Report the number of completed 5-minute candles when the EMA20 5m warmup is incomplete.

## Safety

- Preserve NEUTRAL as the current published direction; it blocks new directional entries but does not select the inverse side.
- Preserve verified sell-before-buy switching, order verification, AUTO/session controls, whipsaw cooldown, stop-loss and market-close liquidation.

## Version

- `server.py`: `VERSION = "11.20.09"`
