# 11.24.18 — Restore startup trend-light notice after restart

## Cause
- Session-boundary notices are sent immediately when the process starts inside a market session.
- The initial direction notice runs separately after the first Quant calculation.
- During 5-minute EMA warm-up, the published direction can be NEUTRAL even though the same-session last confirmed direction was restored. The previous startup notice gate required the current published direction to be BULLISH/BEARISH, so the startup trend-light message could be omitted.

## Changes
- On startup, publish one notice for the current verified 5-minute primary direction when it is available, including the case where 1-minute entry alignment keeps the final published direction NEUTRAL.
- During 5-minute EMA warm-up, publish a display-only restoration notice when the saved directional state belongs to the current session date and is no older than 24 hours.
- Show the saved direction with its green/red light, saved timestamp, current 5-minute warm-up progress/ETA, and an explicit WAIT/no-new-entry explanation.
- Store the original saved session date and timestamp separately so stale or previous-session directions are not presented as today's restored trend.
- Do not copy the restored display direction into new_signal, current EMA direction, 5-minute confirmation counters, order execution, or position management.
- Do not save display-only startup notices back into the trading engine direction state.
- Continue to mark a startup notice as sent only after Telegram confirms delivery.

## Scope
- No EMA thresholds, 5-minute direction authority, 1-minute entry gate, reversal-watch criteria, risk controls, or order rules changed.

## Validation
- Added regression assertions for current 5-minute primary display, same-session/24-hour restored-state display, display-only behavior, and reset metadata clearing.
- Source version: `VERSION = "11.24.18"`.

## Version
- `server.py`: `VERSION = "11.24.18"`
- `README.md`: current version aligned to `11.24.18`
