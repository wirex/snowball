# Changelog — 11.18.16

## Primary trend lookback: 240 → 180 completed 1-minute bars

- Reduced `PRIMARY_TREND_LOOKBACK_BARS` from 240 to 180 for both KOR and USA.
- Updated the primary trend manager's default/fallback lookback to 180 so the runtime and helper cannot silently fall back to 240.
- The initial direction continues to use the long-window EMA20 slope.
- A primary-side switch still requires the prior 180-bar high/low break, the existing 0.10% buffer, EMA5/EMA20 alignment, aligned short EMA20 slope, and 3 distinct completed 1-minute closes.
- Preserved the existing confirmed direction and one-same-direction re-entry signal latch.
- On migration from a saved 240-bar state, an in-progress breakout candidate (count and frozen price level) is cleared because it was measured against the old range. The confirmed direction is not reset.
- Updated Telegram evidence, runtime diagnostics, and README to report 180 completed bars.

## Tests added

- Verify the default lookback becomes ready with 181 completed-bar samples and remains in warmup with only 180 samples.
- Verify an in-progress breakout candidate from the prior 240-bar configuration is discarded after the lookback changes.

Actual local test execution and live KIS/Telegram/Google Sheets behavior have not been verified as part of this source update.
