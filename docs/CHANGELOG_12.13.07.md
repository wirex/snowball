# 12.13.07 — Market Regime Detector V1 and A/B/C/D observer

## Detector and strategy selection
- Add `market_regime_abcd.py` as a pure evaluator with no broker, Telegram, worksheet, or persistence side effects.
- Market Regime Detector V1 evaluates risk-first. D blocks new candidates when a 1m/3m rapid move crosses its prior-bar rolling P90 threshold, or when strict sideways conditions are jointly true: completed 5m ADX14 < 15 and the completed 5m EMA12/EMA26 gap is below its trailing calibration 10th percentile.
- Rapid D remains active for the trigger minute and next two completed 1m bars. Sideways D remains active while both strict conditions hold.
- A (`A_TREND_FOLLOWING_V1`) assigns a trend regime when completed 5m EMA12/EMA26 are aligned, EMA12 slope agrees, and ADX14 >= 8. Its entry trigger requires the latest completed close on the trend side of EMA12.
- B (`B_VOLATILITY_EXPANSION_V1`) assigns a volatility regime when ATR14 >= 1.20x its prior 20-bar mean; its entry trigger is a close beyond the prior five completed 5m-bar range.
- C (`C_VOLUME_BREAKOUT_V1`) requires a close beyond the prior three completed 5m-bar range and current completed 5m volume >= 1.20x the prior 20-bar mean.
- Priority is D risk gate, then C, B, A. If no strategy regime is qualified, D is NO TRADE. A/B/C entry signals require two distinct completed 5m source bars; regime assignment is shown while an entry trigger is pending. D risk blocks are immediate. These are initial observation parameters selected for further testing, not approved live-trading thresholds.
- Every D result blocks new entries but explicitly leaves existing-position risk/stop management enabled.
- The runtime uses a full calibration gate: at least 22,500 prior contiguous 1m and 3m return observations (approximately 60 KOR regular sessions) and at least 3,500 completed 5m EMA-gap observations. Until this is met, regime labels remain observable but `entry_allowed` stays false. The first 600 observations are only a warm-up for provisional D diagnostics, not trade authorization.

## Data and runtime integration
- Consume completed KIS 1m OHLCV candles and aggregate only exact five-candle, five-minute buckets. Missing minutes are not synthesized.
- KOR reads 069500 and maps long/short candidate directions to 069500/114800. The isolated 15:30 KRX auction print is excluded.
- USA reads SOXX and maps long/short candidate directions to SOXL/SOXS.
- Increase retained KOR 069500 and USA SOXX completed 1m history to 25,000 rows for rolling calibration.
- Run the detector in parallel with KOR and USA workers and include its summary in the file log only. It does not replace official direction, call an order adapter, publish trade events, or change existing-position risk management.
- Fail closed on stale or insufficient data. The returned contract reports `observation_only=true` and `order_authorized=false`.

## Validation status
- Add deterministic unit tests for A/B/C signals and priority, rapid D, strict sideways D, NO TRADE risk behavior, two-sample strategy transition, completed-bar aggregation, KRX auction exclusion, runtime data mapping, and observer-only wiring.
- Paired KOR CSV walk-forward replay: 91 common complete sessions (2026-04-22–2026-09-15); first 60 sessions train (2026-04-22–2026-07-30), next 31 hold out (2026-08-03–2026-09-15). Each symbol used 22,800 training and 11,780 holdout 1m bars.
- 069500 training-only thresholds: 1m P90 0.262061%, 3m P90 0.452664%, EMA-gap P10 0.058607%. Holdout rapid D covered 14.18%, strict sideways D 6.45%, overlap 0.60%, and combined risk-D union 20.03%.
- 114800 training-only thresholds: 1m P90 0.285987%, 3m P90 0.462963%, EMA-gap P10 0.057105%. Holdout rapid D covered 16.67%, strict sideways D 4.33%, overlap 0.37%, and combined risk-D union 20.63%.
- On 2,356 completed 5m holdout regime samples for 069500, classification was A 47.03%, B 8.32%, C 8.87%, and D 35.78% (risk D plus NO_SETUP). Entry signals were ready A 1,007, B 21, C 209 times; two-distinct-5m confirmation counts were A 843, B 3, C 55.
- On the same 2,356 samples for 114800, classification was A 49.36%, B 6.88%, C 7.89%, and D 35.87% (risk D plus NO_SETUP). Entry signals were ready A 1,044, B 10, C 186 times; two-distinct-5m confirmation counts were A 861, B 0, C 30. These are overlapping regime observations, not trade counts.
- This release is a detector/strategy implementation, not an order-level PnL backtest. No profitability, win-rate, MDD, fee, or slippage claim is made.

## Version
- `server.py`: `VERSION = "12.13.07"`
- `decision_engine.py`, `forecast_engine.py`, `str_probability_engine.py`: `VERSION = "12.13.07"`
- KOR runtime strategy components are aligned to `12.13.07`.
