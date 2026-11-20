# SnowBall 11.20.24 — EMA20 neutral band ±2.5°

## Changed

- Widen the EMA20 direction neutral band from ±2.0° to ±2.5°.
- Apply the same threshold to every supported market session.
- Angles strictly above +2.5° classify as BULLISH.
- Angles strictly below -2.5° classify as BEARISH.
- Angles from -2.5° through +2.5°, including both exact boundaries, classify as NEUTRAL.

## Unchanged

- EMA period, candle interval, slope lookback, angle calculation, and completed-candle rules remain unchanged.
- NEUTRAL still blocks new directional entries, does not select the inverse ETF, and does not force-close an existing position.
- Smart Money Flow remains observation-only and separate from EMA20/QUANT.

## Version

- `server.py`: `VERSION = "11.20.24"`
