# 11.24.02 — Correct FLOW WATCH two-light heading

## Changes
- FLOW WATCH headers now always contain two lights.
- First light is the current confirmed USA trend: BULLISH green, BEARISH red, NEUTRAL yellow, unknown white.
- Second light is the detected FLOW event: BULLISH green, BEARISH red, NEUTRAL yellow, unknown white.
- Examples: bullish current trend + buy pressure = `🟢 🟢 [FLOW WATCH]`; bullish current trend + sell pressure = `🟢 🔴 [FLOW WATCH]`.
- Reuse the existing USA final-direction resolution and Telegram direction-light normalization; the normalizer refreshes the first light and preserves the second event light.
- FLOW WATCH stays observational and does not affect EMA20/QUANT or automated orders.

## Validation
- Added tests for bullish/bearish same-direction and counter-direction combinations, plus neutral/unknown states.
- Added tests to ensure the first and second lights retain separate meanings.

## Version
- `server.py`: `VERSION = "11.24.02"`
