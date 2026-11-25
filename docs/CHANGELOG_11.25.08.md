# 11.25.08 — SOXL downside scenarios and selling-pressure easing

## Downside stress scenarios
- Save the completed SOXL close on the first WATCH bar as the scenario reference price.
- Calculate dynamic boundaries from that reference: 90%, 75%, 34%, and 24%.
- Report the current scenario tier and next boundary in the daily Telegram report.
- For a $29.50 WATCH reference, the boundaries are approximately $26.55, $22.13, and an extreme-risk band of $7.08–$10.03.
- These are hypothetical stress-path boundaries, not forecasts, probabilities, support levels, or buy signals. The reference is cleared when the watcher returns to WAIT.

## Capitulation and selling-pressure easing
- Flag a capitulation candidate only when completed daily volume is at least 2.0× the preceding 20-session median, the daily return is -3% or worse, and the close is in the bottom 40% of the day's range.
- After a candidate, assess four easing observations: no lower low versus the capitulation low, volume at or below 80% of capitulation volume, positive close-to-close return, and rising RSI14.
- Require at least three of the four observations for two consecutive completed daily bars before calling selling-pressure easing confirmed.
- Missing/zero volume cannot generate a capitulation signal. The alert is a heuristic observation, not proof of institutional selling exhaustion.

## Isolation and safety
- Keep the SOXL observer separate from the intraday BOS/CHoCH/EMA direction engine.
- Do not submit, modify, or cancel any KIS order.
- Retain the existing WATCH → BUY1 → BUY2 → BUY3 confirmation logic, SOX/SOXX confirmation, daily Telegram reporting, and volatility shock entry block.

## Validation
- Added tests for dynamically scaled downside levels.
- Added tests for high-volume capitulation candidate detection and two-day pressure-easing confirmation.
- Source-level verification only in this change session; the Python test suite was not executed.

## Version
- `server.py`: `VERSION = "11.25.08"`
