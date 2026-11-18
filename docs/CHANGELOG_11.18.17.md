# Changelog — 11.18.17

## 60-bar fast reversal path

The 180-completed-1-minute-bar primary trend remains the normal ETF selector. A separate fast-reversal path may update the primary direction earlier, but only when all required confirmations align:

1. A completed 1-minute close breaks the prior 60-bar high/low by at least 0.05%.
2. EMA5/EMA20, EMA5/EMA10, close versus EMA20, and short EMA20 slope align with the reversal direction.
3. The existing adaptive FAST evaluator approves the completed 1m impulse and relative volume (default score threshold: 8/10; it also checks ATR-normalized 1m/3m moves, 5-bar breakout, directional bars, and recent flips).
4. A fresh, completed, confirmed 5-minute BOS occurs in that same direction. CHoCH alone and a 1-minute price-action override cannot authorize the switch.

A qualified 1-minute candidate is retained for up to 15 subsequent completed 1-minute bars while waiting for the BOS. It is invalidated earlier if the 60-bar breakout or EMA alignment is lost. Missing OHLCV/ATR/volume inputs fail closed.

On confirmation, the primary trend state is updated and the existing verified single-position switch path is used: sell the old strategy ETF, verify the fill and refreshed zero balance, then buy the new target. The old BOS exit-only queue is cleared for that confirmed handoff so it cannot conflict with the verified switch executor.

## Diagnostics and tests

- Added primary fast-reversal state and gate diagnostics to the result payload.
- Added candidate-start, expiry, invalidation, and confirmed-switch logs.
- Telegram direction evidence now explains the 60-bar FAST + 5m BOS basis.
- Added unit tests for required gates, CHoCH/price-action rejection, candidate retention, expiry, and invalidation.

Actual test execution, syntax compilation, and live KIS/Telegram/Google Sheets behavior have not been verified in this source update.
