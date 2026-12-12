# SnowBall 12.03.08 — Send every Decision Engine status to Telegram

## Telegram delivery
- Send every KOR and USA Decision Engine status snapshot on each analysis tick.
- Include READY, PARTIAL regardless of consensus percentage, NEUTRAL, DATA_WAIT, ERROR, and other generated status results.
- Send repeated/duplicate completed-bar snapshots too; the same source key no longer suppresses status delivery.
- Remove the Telegram-only initial/two-sample direction confirmation and the PARTIAL confidence >= 60% notification gate.
- Exempt [DIRECTION] [DECISION ENGINE] messages from the opening-warmup quiet period.
- Keep the standardized title order and traffic light at the beginning of each message.

## Trading behavior unchanged
- The 2-distinct-completed-sample confirmation remains in direction/entry/flip order logic.
- The 60% directional-consensus gate remains part of scoring and automated trading decisions.
- Session, Google-Sheets order-hour, /auto, risk, account, and broker execution protections are unchanged.
- Duplicate samples are still excluded from duplicate worksheet rows; only Telegram status delivery is repeated.

## Version
- server.py, decision_engine.py, forecast_engine.py: VERSION = "12.03.08".

## Expected behavior
- When both engines evaluate once per minute, each produces a Telegram status message every minute.
- High message volume is intentional; individual message categories can be disabled later upon request.
