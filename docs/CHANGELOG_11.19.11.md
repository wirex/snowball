# Version 11.19.11 — 1-hour higher-timeframe BOS context

## Changes

- Builds a true exchange-local 1-hour candle only when all twelve constituent 5-minute candles are complete.
- Classifies the latest four contiguous completed 1-hour candles:
  - BULLISH: three consecutive Higher High + Higher Low transitions.
  - BEARISH: three consecutive Lower High + Lower Low transitions.
  - MIXED/INSUFFICIENT: no consistent sequence or fewer than four full hourly candles.
- Adds the 1-hour context and its relationship to the confirmed 5-minute BOS to the existing five-point Telegram evidence.
- Keeps the 1-hour context informational only. It cannot veto a valid 5-minute close-confirmed BOS, change direction/ETF selection, or alter an order.

## Unchanged

- Existing 30 x 5-minute ordered BOS direction policy and 5-minute close confirmation.
- Existing pivot width, tolerance and breakout buffer.
- AUTO, order execution, position switching, stops, session limits and risk controls.

## Version

- `server.py`: `VERSION = "11.19.11"`
- README current source version: `11.19.11`
