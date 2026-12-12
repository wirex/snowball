# 12.10.10 — USA AFTER second close-only liquidation

## Policy
- Keep the existing USA close-only window: 05:50~06:00 KST.
- Add a second ten-minute sell-only liquidation immediately before the New York 20:00~21:00 maintenance GAP:
  - U.S. standard time: 09:50~10:00 KST.
  - U.S. daylight time: 08:50~09:00 KST.
- Normal AFTER BUY/SELL orders are allowed:
  - Standard time: 06:00~09:50 KST.
  - Daylight time: 05:00~08:50 KST.
- During either liquidation interval, new BUYs are blocked and the shared verified close supervisor handles tracked positions. The GAP remains blocked.
- Reuse the existing AUTO, exchange-session, holiday, fresh-balance, working-order reconciliation/cancel, duplicate-sell prevention, deadline, and residual-position safeguards. KOR timing is unchanged.

## Validation
- Add standard-time and DST boundary tests for BUY/SELL permissions and the second liquidation window.
- Update Telegram /auto on instructions, startup/session schedule descriptions, and README.
- server.py, decision_engine.py, and forecast_engine.py use VERSION = "12.10.10".
