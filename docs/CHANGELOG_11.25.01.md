# 11.25.01 — Restore USA observation-mode virtual trade accounting

## Changes
- In AUTO OFF / observation mode, record a virtual USA position from the confirmed directional signal, including the retained primary direction when the immediate trigger is neutral.
- The paper portfolio no longer requires live-order permission or the real-entry filter to be ALLOW. This lets observation mode measure the signal strategy rather than showing no virtual trades simply because AUTO/live execution is blocked.
- Risk-only / exit-only decisions may close an existing virtual position but cannot open a new one.
- Preserve virtual position switching, reference-price lookup, assumed 0.050% slippage per side, and virtual end-of-session liquidation. No actual orders are sent by the paper-trading path.
- Send USA regular-session statistics as a standalone Telegram message; do not append a premature virtual P&L report that omits an open position.
- Send the AUTO OFF / observation-mode status as its own message, separate from the regular-session statistics.
- Send the observation-mode market-close notice separately from the final virtual daily summary. The final summary is sent after AFTER close and virtual liquidation.

## Validation
- Confirmed source assignment before editing: `VERSION = "11.24.21"` in `server.py`.
- After editing, re-fetched `server.py` and verified the actual assignment: `VERSION = "11.25.01"` (line 528).
- Source-level checks confirm the regular-close stats no longer call the virtual summary and the observation notice / virtual summary are sent independently.
- Runtime execution and live Telegram verification were not available through the connected repository interface.

## Version
- `server.py`: `VERSION = "11.25.01"`
