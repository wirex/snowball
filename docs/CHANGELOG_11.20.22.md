# SnowBall 11.20.22 — Retain target and display angle across sessions

## Changed

- Remember the last ETF selected by a confirmed BULLISH/BEARISH direction separately for KOR and USA.
- Keep that target visible through NEUTRAL readings and USA DAY → PREMARKET transitions. A remembered target is display state only; NEUTRAL still blocks new directional entries.
- Retain the latest valid completed-session EMA angle. When the active session has insufficient completed candles, show the previous session's angle with its source session and mark it as display-only.
- Keep current-session EMA angle, readiness, and direction calculation independent. A previous-session angle is never used to classify current direction or authorize a trade.
- Persist both values in the existing market engine state. Restore them after process restart while the two-day engine-memory window remains valid.
- Clear both values on unified `/reset`, full two-day engine reset, or expired restored state. Daily risk/whipsaw counter reset does not clear them.

## Regression coverage

- Added tests for target retention across NEUTRAL, market-specific ticker mapping, display-only angle fallback, persistence/restore, and reset boundaries.
