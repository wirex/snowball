# SnowBall 12.04.07 — Combined KOR/USA restart direction summary

## Change
- Replace separate per-market restart notices with one compact Telegram summary containing both KOR and USA.
- Use the first fresh READY or confidence-qualified PARTIAL result from a selected market for the current process.
- Show the other market's last persisted direction, score, and market-local evaluation time; show an explicit analysis-waiting state when no saved record exists.
- Clear the startup-notice pending set only after the combined Telegram message is successfully delivered.

## Preserved
- KOR/USA market selection and dual-monitor routing.
- Decision Engine scoring, inputs, direction confirmation, and status handling.
- AUTO/MANUAL authorization, session windows, order execution, position management, and risk controls.
- The startup notice remains informational and cannot submit orders.

## Version
- `server.py`: `VERSION = "12.04.07"`
- `decision_engine.py`: `VERSION = "12.04.07"`
- `forecast_engine.py`: `VERSION = "12.04.07"`

## Validation
- Added regression coverage for one combined KOR/USA startup notice, saved-state fallback for the second market, and one-shot delivery.
