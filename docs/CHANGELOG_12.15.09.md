# 12.15.09 — Restore last official direction on restart

## Restored startup display
- Restore the last confirmed KOR direction from VERTEX_DETECTION_V3 and USA direction from USA_ETF_SCORE_V1 after a process restart.
- Publish one identical startup restoration message to Telegram and TRADING.
- TRADING column B shows the restored direction; column M stays WAIT until a fresh live evaluation confirms a current trade decision.

## State and execution safety
- KOR 1-minute pivot working sets are still cleared and rebuilt only from post-restart completed bars.
- Persist a separate display-only snapshot so repeated restarts do not lose the last official direction.
- USA session rollover preserves the official six-ETF score direction; legacy USA Vertex/STR directions are never promoted.
- Restored display state cannot trigger entry, reversal, BUY, SELL, or change AUTO.

## Regression coverage
- USA official score survives market-date rollover while live trade direction starts at WAIT.
- KOR restart restores the last direction for display while clearing old pivot working sets.
- Startup sends the same message to Telegram and TRADING, with the worksheet decision field held at WAIT.

## Version
- All six source VERSION declarations: 12.15.09.