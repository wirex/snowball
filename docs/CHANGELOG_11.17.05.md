# SnowBall 11.17.05 — Fix pending BOS sell notification string concatenation

## Fix
- Add explicit string concatenation to the pending SELL Telegram notification in `execute_decision()`.
- Remove the Python `SyntaxWarning: 'str' object is not callable` at the pending-order notification path.
- Preserve the strategy split: CHoCH is warning-only; only a fresh, latest completed 5-minute BOS opposite to the currently active EMA direction can request exit-only liquidation.
- No change to KOR/USA session windows, AUTO controls, manual-position protection, KIS fill verification, or reverse-entry prevention.

## Validation
- Add a source-level regression assertion requiring explicit concatenation in the pending-order notification.
- Verify server compilation and the complete unit-test suite in GitHub Actions.

## Version
- `server.py`: `VERSION = "11.17.05"`
- README current source version: 11.17.05
