# SnowBall 12.23.11 — EMA/ETF signals without box gating

## Official USA/SOXL signal
- Remove the 5-minute box breakout as a prerequisite for official BULLISH/BEARISH direction and entry events.
- Keep completed 5-minute EMA12/EMA26 direction, two-bar confirmation, EMA spread/slope thresholds, and the existing ETF confirmation rules unchanged.
- Preserve the valid ETF 0.00-point flat exception: when ETF data is READY and the latest score change rounds to 0.00, EMA alone determines direction.
- Missing, stale, or PARTIAL ETF confirmation continues to fail closed to WAIT.

## Box calculations
- Keep the existing 5-minute / up-to-10-prior-bar box and 1-minute / 20-bar comparison calculations.
- Retain their values in strategy diagnostics only.
- Box state, breakout direction, data gaps, and box readiness no longer affect official direction, status, entry events, event deduplication, or source keys.
- Mark the primary box explicitly as observation-only in diagnostics so it can be reintroduced later behind a separately validated gate.

## Unchanged protections
- Completed-bar, EMA history, stale-bar, and recent-data-gap protections remain active.
- ETF confirmation is not bypassed for missing or stale inputs.
- KOR strategy, market sessions, AUTO default OFF, broker execution, position exits, stop-loss, and risk controls are unchanged.

## Validation
- Regression tests prove that an in-box candle and an unavailable/gapped box cannot block an EMA+ETF signal.
- Direct box helper tests remain to preserve the box implementation for future reactivation.
- Version: `VERSION = "12.23.11"`.
