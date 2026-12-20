# SnowBall 12.20.01 — USA reversal confirmation and direction-quality controls

## Changes
- Keep one canonical USA direction for status, Telegram, TRADING worksheet, position reconciliation, and order routing.
- Preserve confirmed SOXL RAPID_MOVE as the fast reversal exception.
- Require two consecutive completed SOXL 1-minute bars (maximum 90-second gap) for an opposite ETF-consensus direction before changing the official direction. Repeated polls of the same bar do not count.
- Clear unfinished ETF reversal confirmation when the candidate returns to the accepted direction, becomes unqualified, or data becomes unavailable.
- Persist pending direction, sample count, and last completed-bar timestamp in the existing market-state payload.
- Preserve the existing KOR thresholds, trade slots, order safeguards, and USA rapid thresholds; do not lower thresholds merely to increase signal count.

## Validation
- Add regression tests for one-bar pending, two-consecutive-bar confirmation, duplicate-bar suppression, candidate reset, data-gap reset, and rapid reversal priority.
- Full local suite: 934 tests passed, 26 skipped; compileall and `git diff --check` passed.
- Replayed the existing KOR 069500 engine on 62 historical sessions; results are recorded in `BACKTEST_12.20.01.md`. KOR thresholds and trade-cycle caps were intentionally left unchanged because the replay does not establish a net-P&L improvement from increasing frequency. The available USA archive lacks the complete six-ETF inputs, so a faithful USA official-engine replay remains outstanding.

## Safety
- AUTO remains OFF by default.
- No order routing, position sizing, stop-loss, liquidation, or broker execution gates are removed or weakened.