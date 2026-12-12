# 12.02.21 — Time-Based Trend Scoring for Sparse Completed ETF Bars

## Problem

KIS can return many completed native 5-minute candles for a lower-liquidity ETF, while the candles contain gaps between prints. The previous trend analyzer reset its history at each missing 5-minute bucket and scored only the final uninterrupted run. A symbol could therefore show 78 parsed candles but only 5 candles available to the trend calculation.

## Change

- Keep the existing scoring path unchanged when at least 10 consecutive completed 5-minute bars are available.
- When the uninterrupted tail is shorter, evaluate the full set of real completed 5-minute bars by elapsed timestamps.
- Use the same multi-horizon scales and weights, selecting only horizons for which an actual candle exists near the target time.
- Use three equal elapsed-time OHLC structure windows over at most the last four hours; each window must contain at least two real candles.
- Require at least 10 real completed bars, at least 45 minutes of timestamp coverage, and both short- and wider-horizon returns.
- Never synthesize or forward-fill missing candles. If the time coverage, horizon references, or structure windows are insufficient, retain WAIT / DATA_WAIT.
- Dense KOR and USA trend scoring remains on the established consecutive-bar path.

## Regression Tests

- Sparse native 5-minute history with repeated gaps is scored using elapsed-time horizons without fabricating bars.
- Fewer than 10 real completed bars remains WAIT.
- Dense native 5-minute history continues to use the existing scoring path.

## Version

- server.py: VERSION = 12.02.21
- decision_engine.py: VERSION = 12.02.21
- forecast_engine.py: VERSION = 12.02.21

Full local test execution and live KIS verification are required before merge.
