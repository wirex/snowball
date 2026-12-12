# SnowBall 12.03.10 — Intermediate Telegram status-to-timing change (superseded)

This intermediate version was not the final market action mapping. It treated BULLISH as BUY and BEARISH as SELL based on direction alone.

That mapping is superseded by **12.03.11**:
- With no held position, either BULLISH or BEARISH is a BUY of the strategy-mapped instrument.
- A confirmed exit of a currently held position is SELL.
- See `docs/CHANGELOG_12.03.11.md` for the final behavior.

Do not use this intermediate policy as the current SnowBall Telegram behavior.
