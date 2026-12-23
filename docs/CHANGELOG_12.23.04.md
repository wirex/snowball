# SnowBall 12.23.04 — Read-only 15m/30m SOXL trend context observer

## Changes
- Add 30M_15M_TREND_CONTEXT_V1 as a separate observation-only engine for USA/SOXL.
- Aggregate real completed 1-minute SQLite candles into 15-minute and 30-minute candles. A bucket is accepted only when every minute is present and belongs to the same exchange/session source; missing minutes are never synthesized.
- Report EMA5/EMA20 alignment, EMA20 slope, latest close position, and confirmed HH/HL or LH/LL swing structure for each timeframe.
- Compare the two horizons: aligned bullish/bearish, 30m up with 15m pullback/reversal watch, 30m down with 15m counter-trend bounce/reversal watch, mixed, or data wait.
- Write a file-log-only observation once per 15-minute wall-clock bucket. Missing, stale, or insufficient history is reported as WAIT.
- Add deterministic unit tests for completed-bar aggregation, missing-minute rejection, up/down trend context, data freshness, formatting, and runtime wiring.

## Safety / Unchanged
- The observer has no signal authority and orders_allowed=False.
- It does not modify the official completed-5-minute EMA12/EMA26 + six-ETF confirmation logic.
- No Telegram or Google Sheets publication is added.
- No entry, exit, position, broker, AUTO, session, order-sizing, stop-loss, or risk-control behavior is changed.
- KOR behavior is unchanged.

## Validation
- GitHub Actions is the acceptance gate for the full repository test suite and module compilation.
