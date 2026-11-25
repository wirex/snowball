# 11.25.05 — Independent SOXL daily staged-accumulation alerts

## Separation from trading engine
- Add `soxl_accumulation_watcher.py` as a dedicated daily swing/seasonality observer.
- The module does not receive an order executor and does not alter BOS/CHoCH final direction, EMA entry filters, AUTO, positions, or order state.

## KIS market data
- Fetch split-adjusted SOXL and SOXX daily bars from the KIS overseas daily-price endpoint (`HHDFS76240000`, `GUBN=0`, `MODP=1`).
- Fetch SOXL monthly bars weekly (`GUBN=2`) for dynamically calculated monthly seasonality.
- Run once per New York trading date after KST 10:30, after the US regular and extended sessions.
- Require at least 220 SOXL daily bars and 25 SOXX daily bars for the core technical evaluation.

## Daily state machine
- `WATCH`: 252-session high drawdown of at least 25%, or deeply oversold RSI14 with at least 15% drawdown. No buy is suggested at this stage.
- `BUY1_READY`: 25% of the planned accumulation budget after 25%+ drawdown, two-session RSI recovery, low stabilization, two higher closes, previous-three-session high breakout, and normal volatility.
- `BUY2_READY`: 35% after three completed closes above EMA20 and a rising EMA20 slope.
- `BUY3_READY`: 40% after a close above a rising SMA50 and SOXX trend confirmation.
- Volatility shock guard blocks stage confirmations when ATR% is 1.85x or more of its recent median, or when SOXL falls 15% or more in a session.
- A failed recovery that closes below the recorded pivot by 1.25 ATR invalidates the prior staged cycle and returns the observer to WATCH/WAIT.

## Price and seasonal context
- The alert shows a dynamic support watch band around the 20-session low and confirmation levels at the previous three-session high, EMA20, and SMA50.
- Monthly seasonality is computed from the actual adjusted SOXL monthly bars. Months are ranked by median monthly return and positive-month frequency using only months with at least five samples.
- Seasonality is display-only context and never creates an independent buy signal.

## Notification and persistence
- Sends `[SOXL 분할매수 감시]` Telegram alerts on state transitions and at most one WATCH refresh per new daily bar.
- Persists only the small stage, pivot, and alert-date latch in `trading_state.json`; daily/monthly market history stays out of the core trading state.
- All alerts explicitly state that no automatic order is being submitted.

## Validation
- Adds unit tests for daily-bar normalization, WATCH-only drawdown, reversal requirements, volatility shock blocking, staged progression, monthly seasonality sample counts, and alert-only wording.
- Existing intraday trading and order-safety tests remain in the repository suite.