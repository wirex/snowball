# SnowBall 12.03.06 — Separate 24-hour analysis from automatic order execution

## Behavior
- Run both KOR and USA Decision Engine analysis continuously, 00:00~24:00 KST.
- Remove the incorrect KOR 08:00~16:00 analysis pause. The 08:00~16:00 boundary was not an order permission and must not stop market analysis.
- Remove the 10:30 KOR / 12:00 USA order-window start direction alerts. Order-window boundaries control orders only; they do not define when market analysis or session direction reporting starts.
- Send the first valid BULLISH / BEARISH / NEUTRAL baseline to Telegram only after two distinct, scoreable completed samples. Keep the existing two-sample confirmation for every subsequent direction change.
- Confirmed direction notifications are independent of /auto, order windows, and order submission. DATA_WAIT, invalid, or unconfirmed samples remain silent as market signals.
- Keep the shared order permission policy and all existing exchange-session, holiday, observation-mode, /auto, risk, and broker execution gates unchanged.

## Execution windows
- KOR: KST 10:30~15:20.
- USA: KST 12:00~05:50 the following day.
- These windows remain order-only controls; they do not pause either Decision Engine.

## Version
- server.py, decision_engine.py, and forecast_engine.py: VERSION = "12.03.06".

## Tests
- Update schedule tests to assert 24-hour KOR and USA analysis.
- Verify initial Telegram direction reporting and later reversals require two distinct completed samples.
- Verify DATA_WAIT remains unreported and direction notifications contain no order-window gate.
