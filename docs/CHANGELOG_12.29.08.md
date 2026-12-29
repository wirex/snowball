# 12.29.08 — Remove ETF Universe from official USA direction

## Direction rule
- USA BULLISH/BEARISH is now determined by the same two existing mandatory conditions:
  1. Completed SOXL 3-minute EMA12/EMA26 direction, including its existing two-consecutive-bar confirmation and unchanged spread/slope thresholds.
  2. Completed 3-minute BOS in the same direction, with the existing 10-bar lookback and 10-bar validity window.
- EMA BULLISH + BOS BULLISH => official BULLISH.
- EMA BEARISH + BOS BEARISH => official BEARISH.
- EMA or BOS unavailable/unclear/opposite => WAIT or DATA_WAIT as before.

## ETF Universe role
- ETF Universe is removed from the official direction decision path.
- ETF weighted score, consensus, status, and direction are still calculated and retained as reference-only diagnostics.
- Opposite ETF direction, WAIT, stale data, or DATA_WAIT no longer blocks or delays an otherwise valid EMA+BOS direction.
- Diagnostics explicitly identify ETF as `REFERENCE_ONLY`, `etf_can_block_official_direction=False`, and `etf_confirmation_filter_enabled=False`.

## Unchanged behavior
- KOR direction logic.
- EMA12/EMA26 parameters, 0.10% spread threshold, 0.05% EMA26 slope threshold, two completed 3-minute confirmation bars.
- BOS 10-bar lookback and 10-bar maximum age.
- SOXX rapid movement remains risk-only and cannot create or override an official direction.
- Broker execution, SWITCH reconciliation, AUTO, session windows, position handling, stop-loss, take-profit, and daily risk limits.

## Version
- `server.py`: `VERSION = "12.29.08"`
- Strategy and runtime version declarations aligned to `12.29.08`.
