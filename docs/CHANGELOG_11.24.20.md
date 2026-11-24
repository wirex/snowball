# 11.24.20 — Clarify Rapid Move Guard Telegram lifecycle messages

## Review findings
- Reviewed the shared Telegram direction-light formatter and its regression tests, Rapid Move Guard direction classifier, and the complete update_rapid_move_guard() implementation.
- The two start lights are intentional: first = current confirmed market trend; second = signed rapid-move direction. The recovery yellow light means the temporary guard is cleared, not that the market trend reversed.
- The old 11.16.10 changelog described a fixed blue recovery marker, but the current shared formatter and tests intentionally use current market direction + yellow recovery. This entry records the current behavior and resolves that stale documentation conflict.

## Changes
- Rename the start-message detail label from “가드 방향” to “급변동 방향” so it cannot be mistaken for the current market trend.
- Remove duplicated range wording and show the latest 1-minute high-low range alongside the actual trigger threshold.
- Make recovery explicitly state that both the minimum block period and the required number of stable completed bars have elapsed before automatic buys are unblocked.
- Add an idempotency regression test for recovery headers with three markers.
- No changes to Rapid Move Guard trigger thresholds, direction selection, minimum pause, stable-bar logic, position exits, stop monitoring, or order execution.

## Validation
- Verified source VERSION = "11.24.19" before the update.
- Regression coverage added for recovery header normalization. Full runtime test execution is not available through the connected repository interface in this session.

## Version
- server.py: VERSION = 11.24.20
