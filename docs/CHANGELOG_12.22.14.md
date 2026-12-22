# SnowBall 12.22.14 — Micro Structure Reversal V1

## Scope

USA / SOXL official direction only. KOR direction logic, broker execution, position reconciliation, order sizing, session limits, and risk controls are unchanged.

## Micro structure

- Analyse only completed 3-minute candles.
- Bullish micro structure: the latest three completed 3-minute bars have consecutively higher highs and higher lows, and the newest close exceeds the middle bar's high by at least 0.10%.
- Bearish micro structure: the latest three completed 3-minute bars have consecutively lower highs and lower lows, and the newest close breaks below the middle bar's low by at least 0.10%.
- A valid fresh micro structure outranks the slower confirmed-pivot label. The diagnostics retain both pivot and micro directions.
- The latest completed 1-minute momentum must align. The next completed 1-minute close must then continue by at least 0.10% and remain aligned before the official direction changes.
- During an opposing micro candidate, publish WAIT (not a stale-side BUY/SELL) while retaining the last confirmed direction internally.
- If the micro pattern breaks, continuation fails, data are stale/discontinuous, or confirmed rapid direction conflicts with the micro structure, do not flip direction.
- Existing normal BOS + aligned 5-minute rule remains the non-micro path. Pending confirmation is discarded on restart.

## Diagnostics

The USA summary now displays the confirmed-pivot sequence, 3-bar micro pattern/direction, micro trigger, breakout level/distance, 1-minute momentum and 5-minute trend.

## Safety

Strategy remains analysis-only. Confirmed direction events still pass through AUTO, session, account, order, and risk gates. No broker or order-management logic was changed.
