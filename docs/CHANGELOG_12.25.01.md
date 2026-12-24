# SnowBall 12.25.01

## USA Hard Stop zero-disable behavior

- An explicit `HARD_STOP_PERCENT_USA = 0` disables the percentage-based USA emergency Hard Stop in the global position risk guard.
- A missing or blank setting continues to use the existing 3.0% default; explicit zero is no longer replaced by that fallback.
- New manual `/b` USA positions may store a zero stop-loss percentage. The manual position guard skips only the stop-loss trigger while retaining `PROFIT_PCT` take-profit monitoring.
- Telegram status and order notices display the stop as `비활성화` instead of `-0%`.
- KOR `HARD_STOP_PERCENT` behavior is unchanged. Daily loss limits, trend/strategy exits, range exits, session controls, cooldown handling, broker quote validation, order reconciliation, and other execution safeguards remain active.

## Regression coverage

- Verify that a zero USA Hard Stop disables the emergency threshold check.
- Verify that a manual USA position with zero stop-loss remains eligible for take-profit monitoring.
- Align source and release-version assertions to 12.25.01.
