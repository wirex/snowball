# 11.23.06 — Require 1m EMA20 direction alignment for new entries

## Summary

- Keep completed 5-minute EMA20 as the sole BULLISH/BEARISH/NEUTRAL direction and target-ETF authority.
- Classify the completed 1-minute EMA20 entry direction independently with the strict neutral band: BULLISH above +2.5°, BEARISH below -2.5°, otherwise NEUTRAL.
- Permit new entries only when the 1-minute direction matches the 5-minute primary direction and the existing persistence checks are CONFIRMED (two price-aligned completed closes plus higher-low/lower-high or aligned BOS support).
- For 5m/1m disagreement or a neutral 1m reading, retain the 5m trend, mark the move as countertrend/neutral observation, and block new entries.
- Include both the 5m primary direction and 1m entry direction in QUANT diagnostics and Telegram trade notices.
- Enforce the same alignment gate in both the main signal path and execute_decision.

## Preserved behavior

- The 5-minute direction confirmation still requires two distinct completed 5-minute candles.
- Strong opposite 1-minute countertrend risk-only liquidation remains separate and does not flip the 5-minute direction or buy the opposite ETF.
- Existing sell verification, stop-loss monitoring, manual-protected ticker exclusion, observation mode, session time gates, and order safety rules remain unchanged.

## Validation

- Added tests for aligned, neutral, countertrend, and missing-data 5m/1m combinations.
- Added regression assertions for the main signal path, order execution gate, and Telegram evidence.
- Full GitHub Actions result is recorded after the branch validation completes.