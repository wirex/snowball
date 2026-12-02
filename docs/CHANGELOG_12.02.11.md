# SnowBall 12.02.11 — USA KIS ETF route selection and freshness

## Fixed
- Query every configured exchange route for each USA ETF instead of stopping after the first route with a ready 5-minute trend.
- Select the candidate with the freshest completed source bar first; trend readiness and history length are tie-breakers only. Older BAQ/BAA/BAY data can no longer win simply because it has more bars.
- Retain per-exchange diagnostics on the selected snapshot: exchange code, latest completed timestamp, data age, completed-bar count, trend readiness, and route errors.
- Treat DAY, PREMARKET, REGULAR, and AFTER as active KIS feed sessions. All six ETFs use a strict 180-second freshness gate; a 5-minute-only snapshot receives a 120-second completion allowance but still cannot substitute for the required 1m/5m/15m momentum.
- Treat only GAP and CLOSED as off-session. In those periods, the latest completed ETF data may be used for up to 24 hours.

## Regression coverage
- Verify both BAQ and NAS are queried even when BAQ already has a ready trend.
- Verify the freshest NAS 1-minute snapshot is selected over older BAQ bars.
- Verify active-session SOXX freshness is based on the actual 1-minute momentum snapshot frequency.
- Verify 5-minute-only fallback remains ineligible for momentum scoring.

## Version alignment
- `server.py`: `VERSION = "12.02.11"`
- `decision_engine.py`: `VERSION = "12.02.11"`
- `forecast_engine.py`: `VERSION = "12.02.11"`

## Validation
- GitHub Actions pending.
- Automated tests do not call live KIS quote endpoints; live exchange-route availability still requires confirmation from runtime diagnostics.
