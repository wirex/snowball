# 12.09.37 — Restore USA SOXX trade-event delivery

## Cause
- Confirmed USA trade events are formatted as `[USA] [SOXX SIGNAL] BULLISH/BEARISH`.
- Telegram and TRADING worksheet filters only accepted the legacy `[KOR|USA] [매매] BUY/SELL` title, so valid USA SOXX events were rejected by both channels.
- The concise SOXX title also omitted the event action and held-position direction, making an exit during a market-direction reversal harder to interpret.

## Fix
- Accept the validated USA SOXX SIGNAL title in the Telegram strategy-event gate and TRADING worksheet trade-row filter.
- Continue requiring a valid strategy ID; WAIT, NEUTRAL, generic direction notices, and malformed SOXX messages remain rejected.
- Include event action semantics: new entry BUY versus held-direction position exit SELL, including the next direction when present.
- Preserve the underlying SOXX direction label and hide inverse ETF tickers from event text.
- Keep the same event direction for Telegram and the worksheet.
- Align runtime module versions at `12.09.37`.

## Tests
- USA BULLISH and BEARISH SOXX messages pass Telegram and worksheet filters.
- Missing strategy IDs and WAIT/NEUTRAL/malformed messages are rejected.
- A SELL that closes a BEARISH holding while the next SOXX direction is BULLISH is displayed explicitly.
- Existing KOR legacy trade-event filter behavior remains unchanged.
