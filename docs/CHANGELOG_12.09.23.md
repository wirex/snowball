# SnowBall 12.09.23 — Restore last confirmed direction on restart

## Problem
A restart sent a generic direction-wait notice even when a confirmed direction had already been persisted. The next notification could also be skipped when the USA structure status key matched the previous status, because duplicate suppression returned before the startup notifier ran. Market-date rollover also reset the only direction field used by the older runtime state.

## Changes
- Persist a restart-only snapshot of the latest confirmed KOR READY/PARTIAL direction and USA READY SOXX structure direction, including score/reference confidence and KST timestamp.
- Preserve the last confirmed snapshot when the market-local trading date rolls over, while continuing to reset the active trading candidate and intraday direction state.
- On restart, send the persisted direction once per selected market before waiting for new candles. Label it as the last saved direction, not as a live quote; if no snapshot exists, retain the existing wait notice and wait for the first valid direction.
- Attempt a pending startup direction notification before USA duplicate structure-status suppression.
- Keep the live-result path, Telegram delivery success gate, one-notice-per-market behavior, worksheet exception, and market selection unchanged.
- Do not change market scoring, SOXX authority, entry confirmations, order sequencing, session windows, AUTO/MANUAL, broker calls, or risk controls.

## Version
- \`server.py\`: \`VERSION = "12.09.23"\`
- \`decision_engine.py\`: \`VERSION = "12.09.23"\`
- \`forecast_engine.py\`: \`VERSION = "12.09.23"\`
- \`kor_crash_warning_runtime.py\`: \`VERSION = "12.09.23"\`

## Tests
- Add regression coverage for immediate saved-direction restoration in KOR and USA.
- Verify USA persistence uses only SOXX structure and survives market-date rollover.
- Verify the startup notifier runs even when the USA structure status key is a duplicate.
- Preserve the no-saved-state WAIT-then-first-direction tests.

