# SnowBall 12.04.03 — Market-direction factor traffic lights

## Changes
- Define USA factor traffic lights consistently from the final market-contribution score: green is supportive, red is adverse, yellow is neutral or unavailable.
- Make explicit that VIXY, USO, and UUP are inverse risk/context factors before the displayed contribution is calculated.
- Label previous-close price movement as a raw quote reference so it cannot be mistaken for the market-contribution sign.
- Keep scoring weights, the 70/30 trend-momentum blend, and trade/order behavior unchanged.

## Regression coverage
- Verify a rising raw VIXY trend/momentum input becomes a negative market-contribution score.
- Verify a falling raw VIXY trend/momentum input becomes a positive market-contribution score.
- Verify an adverse VIXY contribution is displayed red even when its raw quote is up versus the previous close.

## Version
- server.py: VERSION = "12.04.03"
- decision_engine.py: VERSION = "12.04.03"
- forecast_engine.py: VERSION = "12.04.03"
