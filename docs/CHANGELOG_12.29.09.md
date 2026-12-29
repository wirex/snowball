# 12.29.09 — Remove ETF summary row from USA DIRECTION

## Telegram / TRADING summary
- Remove the compact `ETF = ...` status/score row from the USA official DIRECTION message.
- Keep the official direction heading, EMA status, BOS status, trade/WAIT status, SOXL quote, timestamp, and reason.
- Update the reason text to describe EMA+BOS confirmation; ETF reference status no longer affects the reason or official direction.

## ETF Universe details
- Keep the `📊 [ETF UNIVERSE 상세]` section and all six rows (SOXX, VIXY, QQQ, USO, IEF, UUP), including price, previous-close change, and score.
- Clarify that ETF Universe is reference-only and does not block or delay an otherwise valid EMA+BOS direction.
- Label SOXX rapid movement as risk observation only, not an official-direction override.

## Unchanged behavior
- No change to EMA12/EMA26 thresholds or two-completed-3-minute-bar confirmation.
- No change to completed 3-minute BOS same-direction confirmation, 10-bar lookback, or 10-bar validity.
- No change to ETF data collection/scoring, KOR behavior, SOXX risk alerts, broker execution, AUTO, sessions, positions, or risk controls.

## Version
- `server.py`: `VERSION = "12.29.09"`
- Core USA strategy/runtime version declarations aligned to `12.29.09`.
