# 11.30.07 — 5-minute Stochastic BUY alerts, 3-minute BOS exit alerts

## BUY / entry notifications

- Use completed 5-minute candles for Fast Stochastic on both KOR KODEX 200 and USA SOXL.
- BUY alert condition remains the configured Fast %K/%D bullish crossover with %K at or below the configured oversold threshold (defaults: K=14, D=3, oversold=20).
- Suppress the generic main BOS/EMA [매매] timing Telegram to avoid competing entry alerts; the Stochastic 5-minute alert becomes the user-facing BUY notification.

## SELL / exit notifications

- Keep completed 3-minute Bearish BOS as the exit/SELL notification for both markets.
- Do not use Stochastic overbought, cross-down, or any other Stochastic condition as an exit signal.

## Data readiness and restart recovery

- KOR warm-up fetches prior KIS 1-minute history and aggregates completed 5-minute bars.
- USA warm-up combines live KIS 1-minute candles with archived prior-session completed 1-minute candles before aggregating 5-minute bars.
- Persist the last processed Stochastic and BOS bar keys so a server restart does not reset notification deduplication.
- Poll Stochastic on each 5-minute boundary; KOR starts at 09:05 KST, and USA follows exchange-local 5-minute boundaries for supported sessions.

## Scope / safety

- STOCHASTIC_MONITOR_ONLY remains TRUE: a Stochastic BUY alert is not an order.
- Existing order execution, /auto behavior, account balance checks, regular-session limits, risk guards, and fill reconciliation are unchanged.
- BOS-based exit observation remains active.
- server.py: VERSION = 11.30.07.
- Added a USA 5-minute aggregation/readiness unit test; runtime tests were not executed in this repository session.
