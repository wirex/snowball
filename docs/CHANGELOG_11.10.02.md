# 11.10.02 — USA BOS/CHoCH uses PHLX SOX

## Changes
- Switched the USA 5-minute Swing BOS/CHoCH input from the leveraged execution ETF (SOXL) to completed 1-minute OHLC bars for the PHLX Semiconductor Index (`^SOX`).
- The USA 1-minute price-shock CHoCH overlay now evaluates the same SOX source. Missing index volume does not discard valid price-structure bars; the ordinary next-completed-minute hold confirmation remains available.
- During NY regular hours, missing or stale SOX data blocks new BOS/CHoCH events rather than falling back to SOXL.
- During KIS USA DAY (KST 10:00–17:00 DST / 10:00–18:00 standard time), carry forward the last completed PHLX cash-session structure as the direction bias. Live SOXL DAY-market candles remain the pullback/entry-timing data only.
- Reset legacy USA BOS/price-shock state once when migrating from the prior SOXL-based BOS input to `^SOX`, preventing cross-symbol swing levels from being mixed.
- Kept KOR BOS input, KOR entry filters, SOXL/SOXS execution prices, stops, exits, and order-risk controls unchanged.

## Validation
- Added unit tests for UTC-to-New-York timestamp conversion, current-minute exclusion, missing index volume, and invalid source handling.
- GitHub Actions compile and unit-test workflow includes the new adapter and tests.
