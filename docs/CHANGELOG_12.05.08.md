# SnowBall 12.05.08 — regression and reporting alignment

## Changes
- Correct USA momentum-only fallback descriptions to show the actual fixed 40% momentum share.
- Keep the user-visible completed-trend / momentum explanation aligned with the shared scorer's 60/40 blend.
- Preserve the KOR six-factor weights, USA ETF weights, score calculation, direction confirmation, order routing, and risk controls.

## Regression coverage
- Align legacy KOR and USA weight assertions with the active KOR profiles and USA ETF factor weights.
- Verify all six KOR factor rows and their weighted contributions in the status display.
- Exercise the KOR runtime through its installed server namespace when testing foreign-flow and USD/KRW snapshot pass-through.
- Fix the startup-notice test's missing datetime.time import.
- Assert the compact USA per-ETF price / previous-close presentation and the current market-contribution traffic lights.
- Verify TRADING-sheet market selection follows the explicit event market, then traded ticker, then active-mode fallback.

## Version
- `server.py`: `VERSION = "12.05.08"`
- `decision_engine.py`: `VERSION = "12.05.08"`
- `forecast_engine.py`: `VERSION = "12.05.08"`
