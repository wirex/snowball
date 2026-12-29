# 12.29.06 — Compact USA ETF Universe rows in Telegram

## Telegram display
- Keep each of the six USA ETF Universe rows in the official DIRECTION Telegram message through the score only: price, previous-close change, and score.
- Remove the trailing effective weight, freshness, bar age, exclusion flag, and exclusion reason from those Telegram rows.

## Preserved diagnostics and behavior
- The shared ETF Universe diagnostic formatter and file logs continue to include weight, freshness, age, and exclusion reasons.
- This is a Telegram presentation-only change. ETF inputs, scoring, direction confirmation, EMA, BOS, signal eligibility, order execution, AUTO, sessions, positions, and risk controls are unchanged.
- KOR messages are unchanged.

## Validation
- Regression tests verify the compact Telegram rows and separately verify that the file-log formatter retains its detailed diagnostics.

## Version
- `server.py`: `VERSION = "12.29.06"`
- All runtime and strategy version declarations aligned to `12.29.06`.
