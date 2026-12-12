# SnowBall 12.09.14 — SOXS exit confirmation and direction labels

## SOXX LH reclaim / SOXS exit
- A live SOXX quote crossing the latest LH resistance is observation-only; it does not set the SOXS exit trigger.
- The first completed 1-minute close above the LH exit threshold is a yellow confirmation-progress notice (1/2).
- A SELL SOXS signal is confirmed only after two consecutive completed SOXX 1-minute closes above the same LH threshold, while the live SOXX quote remains above it.
- If SOXX returns below the LH threshold before exit confirmation, the yellow observation is cleared. A later completed close below the threshold resets the consecutive-close count.
- VIXY-unconfirmed status is not treated as a confirmation for the LH quote-cross trigger. Existing independently confirmed SOXX opposite-structure protection, paired VIXY exits, and SOXX/VIXY cache policy remain in place.

## Trade notification direction and colors
- BUY event titles use green; SELL event titles use red.
- USA event details separate the underlying market direction from the ETF's own direction. For example, with the underlying market BEARISH, SOXS is shown as BULLISH (inverse direction).
- Yellow observation/cancel notices are not trade events and do not submit orders.

## Preserved safeguards
- No changes to AUTO activation, trading sessions, pending-order handling, KIS balance reconciliation, stop-loss, daily risk limits, or broker order authorization.
