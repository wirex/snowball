# SnowBall 12.05.07 — status display consistency

## Changes
- Align the USA Decision Engine status explanation with the actual shared forecast blend: completed-bar trend 60% and confirmed 1m/5m/15m momentum 40%.
- Keep the USA ETF completed-price context in the compact per-factor row, displaying the latest completed price and its change against the previous NY regular-session close when that close is available.
- Keep market scoring, directional thresholds, confirmation rules, order routing, and risk controls unchanged.

## Regression coverage
- Verify USA status output uses the same 60/40 blend as the forecast scorer.
- Verify previous-close price context uses the current inline per-ETF presentation.
- Verify a missing previous close leaves the latest completed price visible without claiming an unavailable percentage comparison.
- Retain KOR six-factor and USA sparse-regression tests introduced in the same validation PR.

## Version
- `server.py`: `VERSION = "12.05.07"`
- `decision_engine.py`: `VERSION = "12.05.07"`
- `forecast_engine.py`: `VERSION = "12.05.07"`
