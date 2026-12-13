# 12.13.09 — Use unused G:H columns for ABCD in TRADING

## Google Sheets layout
- Use only the existing TRADING worksheet. Do not create a new tab or append P:Y columns.
- Preserve A:F and I:O as they are. Rename the two empty header cells G1/H1 to MARKET_REGIME and REGIME_STRATEGY.
- G stores the selected regime label such as TRENDING, VOLATILITY_EXPANSION, VOLUME_CONFIRMED_BREAKOUT, RAPID_RISK, SIDEWAYS, NO_SETUP, or DATA_WAIT.
- H stores the strategy ID: A_TREND_FOLLOWING_V1, B_VOLATILITY_EXPANSION_V1, C_VOLUME_BREAKOUT_V1, or D_NO_TRADE_V1.
- C / DIRECTION_ALGORITHM identifies the row as MARKET_REGIME_DETECTOR_V1. M / DECISION is OBSERVE_ONLY. B / TREND_DIRECTION is the confirmed ABCD direction only when entry is allowed; otherwise WAIT.
- Keep signal state, block reason, calibration state, candidate direction, rapid/sideways flags, and rationale inside the existing N / SUMMARY column. I:L and O are left blank for ABCD observer rows.
- Write a new row only on a meaningful regime/strategy/direction/signal/risk/calibration state change. Price/source timestamps alone do not create repeated rows.

## Runtime and safety
- The KOR and USA ABCD observer paths call the asynchronous TRADING publisher. The publisher reuses the existing spreadsheet ID, service account, quota guard, and row-insert lock.
- ABCD rows are unmistakably marked OBSERVE_ONLY and are not BUY/SELL signals, fills, order requests, or order-status events.
- Official direction engines, order adapter, existing-position risk exits, Telegram, and AUTO defaults are unchanged.

## Validation
- Unit tests cover A:O row construction, G:H header setup, rapid-D blocking explanation, OBSERVE_ONLY markers, and duplicate-state suppression.
- ABCD observer integration tests cover both the runtime callback and read-only output contract.
- Full local suite and GitHub Actions validation are required before rollout.

## Version
- Source version: 12.13.09. The updated server, A/B/C/D runtime components, and market regime sheet publisher report this code version.
