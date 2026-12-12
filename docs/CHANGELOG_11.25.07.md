# 11.25.07 — Add PHLX SOX to SOXL accumulation score

## Index source
- Fetch two years of daily OHLC history for the actual PHLX Semiconductor Index (`^SOX`) from Yahoo Finance chart data.
- Normalize timestamps to New York trading dates and keep completed daily observations only.
- Continue to send the daily SOXL report if SOX history is unavailable, but label the index points as unavailable and prevent BUY3 confirmation until SOX data is valid.

## Score revision — 100-point scale
- 52-week drawdown: 0–20 points.
- RSI14 oversold: 0–15 points.
- RSI recovery + low stabilization: 0–10 points.
- Two higher closes + prior-three-session high breakout: 0–10 points.
- EMA20 slope: 0–8 points.
- Three closes above EMA20: 0–8 points.
- SMA50 reclaim + rising slope: 0–8 points.
- PHLX SOX actual index: -6 to +12 points. +4 each for close above EMA20, rising EMA20 versus five sessions earlier, and positive three-session momentum; each opposite condition contributes -2.
- SOXX ETF cross-check: 0–6 points, +2 each for above EMA20, rising EMA20, and positive three-session momentum.
- Monthly seasonality: -3 to +3 points.
- Final score is clipped to 0–100. It is an accumulation-attractiveness reference score, not a probability.

## Staged accumulation
- BUY1 remains based on SOXL drawdown, reversal, low stabilization, and breakout; index confirmation does not delay the initial recovery signal.
- BUY2 remains based on the completed daily EMA20 reclaim.
- BUY3 now requires a rising SMA50 plus bullish confirmation from both PHLX SOX and SOXX.
- The alert displays PHLX SOX direction, EMA20 trend, three-session return, SOX points, SOXX points, and a transparent score breakdown.

## Isolation and safety
- The SOXL watcher remains observation-only and does not modify the main BOS/CHoCH or EMA direction engine.
- No automatic buy or sell order is submitted.
- Existing once-per-completed-daily-bar notification and Telegram retry behavior are preserved.

## Validation
- Added unit tests for bullish, bearish, and unavailable SOX histories.
- Updated BUY3 progression fixtures to require both SOX and SOXX confirmation.
- Updated current source-version regression assertions.

## Version
- `server.py`: `VERSION = "11.25.07"`
