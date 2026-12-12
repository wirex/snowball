# Version 11.20.15 — Unify every session on EMA20 1-minute

## Direction engine

- KOR REGULAR: EMA20 on completed 1-minute candles.
- USA REGULAR: EMA20 on completed 1-minute candles.
- USA AFTER: EMA20 on completed 1-minute candles.
- USA DAY: EMA20 on completed 1-minute candles.
- USA PREMARKET: EMA20 on completed 1-minute candles.
- Every session now publishes the same canonical direction engine name: EMA20_1M.
- The active session's own completed 1-minute candles remain isolated from other session types.
- Forming candles are excluded. The existing EMA angle threshold remains BULLISH above +3°, BEARISH below -3°, and NEUTRAL from -3° through +3°.
- No 3-minute or 5-minute EMA is used for direction, and no cross-timeframe confirmation is applied.
- The 5-minute BOS observer remains separate risk-only handling; it does not select or confirm the direction.

## Duplicate direction notification

- A fresh same-direction GainzAlgo setup can still reach the existing execution path.
- It no longer bypasses the last-notified-direction check for the [매매] Telegram.
- Repeated BULLISH notifications are suppressed while the last delivered direction is BULLISH; the same applies to BEARISH.
- A genuine opposite-direction transition remains eligible for a new notification.
- A neutral-zone reading no longer resets the session EMA's last confirmed directional baseline.

## Validation

- Updated the session mapping, version assertions, README, and regression tests.
- Verified the live source version: VERSION = "11.20.15".
