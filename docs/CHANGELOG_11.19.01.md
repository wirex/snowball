# Version 11.19.01 — 20-bar swing high/low final direction

## Direction policy

- The final KOR/USA ETF direction is selected from the most recent 20 completed KIS 1-minute bars.
- Local swing pivots are considered confirmed only after two completed bars have closed to the right of the candidate pivot.
- The latest two confirmed swing highs and the latest two confirmed swing lows are compared:
  - HH + HL (higher high + higher low) selects BULLISH.
  - LH + LL (lower high + lower low) selects BEARISH.
  - Mixed/equal relationships do not create a direction change. The saved side is held; if no side exists, the result stays NEUTRAL.
- On first initialization, a clear 20-bar structure selects the initial side. After initialization, an opposite structure must remain present for two distinct completed 1-minute bars before the side changes. Duplicate polling of the same bar never increments confirmation.
- The direction state, confirmation candidate, last completed bar key, and initialization latch are stored per market in the existing EMA cross state document so they survive process restarts and market-date rollovers.

## Integration and safeguards

- `server.py` version is `11.19.01`; the startup direction label and Telegram evidence now identify the 20-bar structure as the final authority.
- EMA5/EMA20 crosses, EMA alignment, and adaptive FAST calculations remain short-term diagnostics. They cannot independently change the final side, create direction-change events, or generate EMA-only candidate-story Telegram alerts.
- The prior 180-bar trend and 60-bar price/EMA context remain diagnostic only.
- The 5-minute CHoCH remains an early warning. A fresh, latest, confirmed countertrend BOS is evaluated against the active 20-bar direction and remains a risk-only exit path; it never buys the opposite ETF.
- The former KOR opening-gap direction override is bypassed while the 20-bar structure authority is active, so it cannot independently replace the structure-selected side.
- KOR/USA direction changes still pass through the existing single-position verified switch: sell the old strategy-managed ETF, verify the KIS execution and fresh zero balance, then buy the selected ETF.
- Existing AUTO/session controls, manual-position protection, stop-loss handling, order verification, daily risk limits, and whipsaw circuit breaker remain in place. The whipsaw monitor now counts confirmed 20-bar structure-direction changes rather than raw EMA flips.
- The Google Sheets `EMA520_CROSS_1M` market-type label is retained for compatibility; the actual final direction event source is `SWING20_STRUCTURE_20`.

## Regression coverage added

- HH + HL selects BULLISH.
- LH + LL selects BEARISH.
- HH + LL mixed structure holds the saved side.
- Opposite structure requires two distinct completed bars; replaying the same bar does not increment confirmation.
- Fewer than 20 completed bars do not invent a direction.
- Custom `SWING20_STRUCTURE_20` final-direction events are persisted and surfaced in Telegram evidence.
- Static integration tests verify that the final direction no longer comes directly from raw EMA5/EMA20 crosses.

## Runtime verification

The repository changes and regression tests are committed together. Tests must still be run in the target Mac environment before enabling live automatic orders; this edit session does not restart the user's trading process.
