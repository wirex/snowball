# SnowBall 12.04.08 — Separate KOR/USA restart direction notices

## Change
- Send KOR and USA restart direction summaries as separate Telegram messages.
- Each selected market waits for its own first fresh READY or confidence-qualified PARTIAL completed-bar result.
- Each message contains only its own market direction, score, confidence, session, and evaluation time.
- A successful notification clears only that market's pending startup flag; it cannot suppress the other market's notice.

## Preserved
- KOR/USA market selection and dual-monitor routing.
- Decision Engine scoring, inputs, direction confirmation, and status handling.
- AUTO/MANUAL authorization, session windows, order execution, position management, and risk controls.
- Startup notices remain informational and cannot submit orders.

## Version
- `server.py`: `VERSION = "12.04.08"`
- `decision_engine.py`: `VERSION = "12.04.08"`
- `forecast_engine.py`: `VERSION = "12.04.08"`

## Validation
- Added regression coverage proving separate KOR and USA messages, independent pending flags, DATA_WAIT suppression, and one-shot delivery.
