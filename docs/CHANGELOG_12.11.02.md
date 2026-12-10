# SnowBall 12.11.02 — Vertex Detection V2 startup/status alignment

## Changes
- Correct the startup `MAIN SIGNAL SOURCE` diagnostic: USA uses SOXL Vertex Detection V2, not the retired SOXX/V1 wording.
- Correct USA Decision Engine status and observer Telegram text to describe the actual V2 rule: compare the latest two confirmed pivot highs and lows in the rolling 15 completed SOXL 1-minute bars.
- Explicitly report HH+HL as BULLISH, LH+LL as BEARISH, and mixed/insufficient pivots as WAIT.
- Remove stale BOS / two-consecutive-close language from the V2 status output. Standard-pivot ATR early-exit logic remains independent.
- Update active-strategy regression tests and README architecture/version notes.

## Safety preserved
- Six-ETF score remains reference-only for official USA direction.
- No change to AUTO authorization, KIS order routing, broker reconciliation, pending-order protection, balance verification, session windows, or risk guards.
- No pending order or position state is cleared by this change.

## Validation
- Source and test updates reviewed through the repository connector.
- Automated test execution and GitHub Actions status are pending PR validation; no live broker orders were submitted.

## Version
- `server.py`: `VERSION = "12.11.02"`
- `decision_engine.py`: `VERSION = "12.11.02"`
- `forecast_engine.py`: `VERSION = "12.11.02"`
