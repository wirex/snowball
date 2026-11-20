# Version 11.20.05 — EMA20 slope angle and signal-light logging

## Behavior

- Log the EMA20 short slope angle over the existing 3-completed-bar window.
- Log the EMA20 trend angle over the existing market-specific trend window.
- Derive angle per completed bar from the existing cumulative percentage slope using atan; the angle is independent of chart zoom and price-axis scale.
- Do not introduce a fixed ±3° or ±5° signal threshold.
- Drive the traffic-light color from the existing `EMA20_TREND_DIRECTION` calculation:
  - KOR: 15 completed 1-minute bars and ±0.02% cumulative slope threshold.
  - USA: 20 completed 1-minute bars and ±0.05% cumulative slope threshold.
  - BULLISH=🟢, BEARISH=🔴, FLAT/WARMUP=🟡, OFF=⚪.
- Log the active angle threshold in degrees so it is clear why each color is shown.

## Validation

- Added unit tests for positive/negative angle conversion, invalid values, and the existing trend-state light mapping.
- The EMA5/EMA20 direction, confirmation, 5-minute BOS backup, and order logic are unchanged.

## Version

- `server.py`: `VERSION = "11.20.05"`
- `README.md`: 11.20.05
