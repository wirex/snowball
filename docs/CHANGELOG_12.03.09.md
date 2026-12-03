# SnowBall 12.03.09 — Show worksheet order windows in session notices

## Session notice display
- Add the current worksheet-backed SnowBall order window to KOR and USA ACTIVE, START, and END session notices.
- Show the parsed KST range from the same LIVE_CONFIG values used by the final order gate.
- Show whether the current KST clock is inside or outside that worksheet time window.
- Keep the exchange session label/range separate from the configured SnowBall order window.

## Example
- KOR: 주문 허용 시간(SETTING): KST 10:30~15:20
- USA: 주문 허용 시간(SETTING): KST 00:00~05:50

## Trading behavior unchanged
- This is display-only. It does not change the order window, /auto state, exchange-session/holiday eligibility, risk controls, or broker guards.
- The displayed "허용 시간 내" status means only that the worksheet time window is open; it is not a guarantee that an order can be submitted.

## Version
- server.py, decision_engine.py, forecast_engine.py: VERSION = "12.03.09".
