# SnowBall 12.05.06 — KOR all-factor evaluation

## Changes
- Evaluate the six KOR factor groups independently before enforcing the KOSPI200 futures direction-anchor requirement.
- When KOSPI200 futures are missing or stale, preserve final `DATA_WAIT` and do not generate a directional score, while retaining the available Samsung, SK hynix, U.S. market, foreign-flow, and USD/KRW component scores and diagnostics.
- Show all six KOR factor rows in the Decision Engine Telegram report, including each base weight and its weighted score contribution.
- Preserve the existing KOR weights, U.S. context scoring, foreign futures/spot mix, USD/KRW sign convention, and order/risk authorization logic.

## Regression coverage
- Verify supporting KOR inputs and the six U.S. ETF context inputs are still scored when the KOSPI200 futures anchor is unavailable.
- Verify the KOR status message displays foreign flow and USD/KRW alongside the other four factor groups and shows their weighted point contributions.

## Version
- `server.py`: `VERSION = "12.05.06"`
- `decision_engine.py`: `VERSION = "12.05.06"`
- `forecast_engine.py`: `VERSION = "12.05.06"`
