# Version 11.19.09 — 30 completed 5-minute candles for final BOS

## Timeframe

- Final direction uses **30 completed 5-minute candles**, a rolling 150-minute structure window.
- This is not one 30-minute candle and not 30 one-minute candles.
- Candles are built from the existing KIS 1-minute cache only after all five minute observations are present and the fifth minute has closed.
- The 20-bar 1-minute watcher remains observation-only. EMA5/EMA20 diagnostics remain on 1-minute data.

## BOS rules

- BULLISH: prior swing low -> intervening swing-high resistance -> later confirmed Higher Low -> completed 5-minute close above resistance.
- BEARISH: prior swing high -> intervening swing-low support -> later confirmed Lower High -> completed 5-minute close below support.
- Each 5-minute pivot requires two completed 5-minute candles to its right.
- A wick-only crossing is rejected; the latest completed 5-minute close must cross the BOS threshold from the prior close.
- HH/HL or LH/LL labels alone cannot change direction.
- If fewer than 30 completed 5-minute candles are available, the previous confirmed side is held; without a saved side, the result remains NEUTRAL. Raw EMA direction does not initialize a new side.

## Integration

- The existing 5-minute BOS builder shares its completed OHLC candles with the final-direction evaluator; no separate 30-minute feed is requested.
- The final helper receives the most recent 30 completed 5-minute highs, lows, and closes, plus the final 5-minute bar key.
- Telegram and logs identify the timeframe and report the setup pivot, BOS level, previous close, and confirming close.
- 5-minute CHoCH/risk exit, single-position switching, manual-position protection, AUTO/session gates, stop management, and order/fill verification remain unchanged.

## Version

- `server.py`: `VERSION = "11.19.09"`
- README current source version: `11.19.09`
