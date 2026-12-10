# SnowBall 12.10.41 — standard-pivot ATR early exits

## Changes

- Add confirmed standard swing-high detection alongside the existing confirmed swing-low detection.
- Use the latest confirmed standard pivot low to request an early SELL of a held SOXL position when a completed 1-minute close falls below the pivot by more than 0.1 × ATR14.
- Symmetrically use the latest confirmed standard pivot high to request an early SELL of a held SOXS position when a completed 1-minute close rises above the pivot by more than 0.1 × ATR14.
- Keep the official BULLISH/BEARISH direction exclusively under inverse-pivot Vertex Detection V1. A standard-pivot exit does not flip direction or trigger the opposite ETF BUY.
- Latch a confirmed early exit until broker reconciliation verifies the position is flat; a temporary price recovery does not cancel an already-requested liquidation.
- Preserve AUTO, session, balance, pending-order, broker execution, and risk gates.

## Validation

- Added unit tests for standard pivot-high detection, bullish SOXL early exit, bearish SOXS early exit, and wick-only non-trigger behavior.
- No live KIS order, Telegram delivery, or Google Sheets write was performed by this change.
- GitHub Actions results are checked separately on the pull request.

## Version

- server.py, decision_engine.py, and forecast_engine.py: VERSION = 12.10.41.
