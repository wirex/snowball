# 12.24.03 — Continuous USA BUY/SELL sessions and overnight holdings

## USA order windows

- Allow both BUY and SELL during every supported KIS session: DAY, PREMARKET, REGULAR, and AFTER.
- Retire the fixed 05:50~06:00 KST sell-only interval.
- Retire the 09:50~10:00 KST standard-time / 08:50~09:00 KST daylight-time AFTER sell-only interval.
- Ignore `REGULAR_TRADING_HOURS_CLOSE_USA` for order permission. `REGULAR_TRADING_HOURS_OPEN_USA` retains the 10:00 KST KIS DAY opening anchor.
- Keep actual unsupported session gaps, weekends, exchange holidays, and broker/API restrictions closed for both sides.

## Multi-day holding

- Disable USA worksheet-close and AFTER-end full-position liquidation.
- Remove the USA close-supervisor tick from the position-monitor loop; KOR worksheet CLOSE+10 liquidation remains unchanged.
- Reset USA daily risk/session counters after the KIS DAY segment ends, without requiring the USA account to be flat.
- Keep strategy direction/reversal, Hard Stop, stop-loss, take-profit/range protection, daily risk limits, pending-order reconciliation, and manual exits.

## Cross-market isolation

- Scope market-close priority and risk-monitor pauses to the market whose close window is active. A KOR CLOSE event no longer blocks USA orders or USA position protection.

## Session availability note

- In U.S. standard time, the KIS-supported sequence is continuous from 10:00 KST through the following 10:00 KST.
- During U.S. daylight time, KST 09:00~10:00 remains an unsupported KIS/NYSE GAP; both BUY and SELL stay blocked there. The source does not fabricate broker availability to claim literal 24/7 execution.

## Regression coverage

- Verify BUY and SELL both pass at 05:50~06:00 and 09:50~10:00 standard time / 08:50~09:00 daylight time.
- Verify USA has no time-based market-close window.
- Verify actual GAP, weekend, holiday, KOR close, and AUTO OFF guards remain active.
