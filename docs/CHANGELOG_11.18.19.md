# Changelog — 11.18.19

## Restore completed EMA5/EMA20 as the final direction authority

- Fixed the direction handoff in `_calculate_ema520_cross_1m()`: the 180-bar primary-trend state no longer overwrites the already-confirmed EMA5/EMA20 direction.
- `TREND_DIRECTION`, `FINAL_SIGNAL_DIRECTION`, `SIGNAL`, the Telegram direction, and the ETF-selection path now follow the confirmed completed KIS 1-minute EMA5/EMA20 result.
- `EMA520_ACTIONABLE_DIRECTION_CHANGED` now follows the confirmed EMA direction change rather than the old 180-bar primary-trend signal latch.
- Kept the rolling 180-bar EMA20 slope, prior high/low, and breakout counter as diagnostic context. Context divergence is logged explicitly and cannot delay or veto an EMA transition.
- Clarified Telegram reporting: the 180-bar trend is shown as reference information; the final direction/ETF selection is EMA5/EMA20.
- On restart, if KIS still returns the same last completed bar saved before shutdown and EMA alignment is already opposite to the restored direction, seed one pending confirmation for that bar. Repeated polling of the same bar never increments the confirmation count.
- Telegram direction evidence now explicitly shows the opposite EMA candidate and completed-bar progress (for example, `BEARISH 1/3`) while the previously confirmed direction is retained pending completion.
- Clarified that a 1-minute price-shock override is BOS management context / chase-entry protection, not a separate final ETF-selection signal.

## Safety and behavior retained

- Completed 1-minute EMA confirmation and the existing adaptive FAST qualification remain in place.
- Fixed EMA direction hold remains disabled (`EMA520_MIN_DIRECTION_HOLD_MINUTES = 0)); no new 30-minute direction hold is introduced.
- Existing 10-minute whipsaw protection, AUTO/session gates, order sizing, stop-loss, and verified sell-before-buy single-position execution remain in place.
- 5-minute CHoCH remains warning-only.
- A fresh, latest, confirmed countertrend 5-minute BOS may liquidate unprotected strategy-managed holdings as exit-only risk management; it does not buy the opposite ETF.
- Manual-protected holdings and unresolved/pending sell-order protections remain unchanged.

## Regression coverage

- Assert that the 180-bar primary trend is context-only and cannot overwrite EMA final direction.
- Assert that actionable direction changes follow the confirmed EMA direction change.
- Update README current version and strategy-role descriptions.

## Version

- `server.py`: `VERSION = "11.18.19"`
- README current source version: 11.18.19
