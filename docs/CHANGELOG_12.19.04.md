# SnowBall 12.19.04 — Calibrated KOR rapid confirmation and session wiring

## Changes
- Keep KOR's COMMON_PATTERN_ENGINE_V1 and its weighted structural consensus unchanged.
- Calibrate KODEX 200 (069500) rapid thresholds from 42 training sessions (2026-09-14 through 2026-11-16): 1m 0.46%, 2m 0.63%, 3m 0.80% (rounded up from the training P99.5 quantiles).
- Require the next completed 1-minute bar to continue at least 0.10% in the same direction before KOR RAPID_MOVE can override structural consensus.
- Set KOR rapid extra-cycle minimum spacing to 180 seconds; USA RAPID_MOVE thresholds and confirmation remain unchanged.
- Forward the real KOR regular-session flag and configured KOR order-window start/end. The scheduled 14:30 cycle ends at the configured order close (15:20 KST in production), not 15:30 liquidation-only time.
- No broker/order sequencing, risk limits, sheet schema, or AUTO authorization behavior changed.

## Local historical calibration
- Source: Minion-2 calibration.sqlite3, KOR / 069500 / KIS_HISTORICAL; 23,452 completed 1-minute bars over 62 trading sessions (2026-09-14–2026-12-14).
- Chronological split: first 42 sessions train (2026-09-14–2026-11-16), next 20 sessions holdout (2026-11-17–2026-12-14).
- Training absolute-return P99.5: 1m 0.4513%, 2m 0.6269%, 3m 0.7903%; thresholds rounded upward to 0.46%, 0.63%, 0.80%.
- Holdout replay with the rounded thresholds, a 0.10% one-minute follow-through, and 180-second spacing: 8 confirmed rapid candidates across 20 sessions (0.40/session). At 10 minutes after confirmation, 6/8 (75%) had positive direction-adjusted returns; at 3 minutes 5/8 (62.5%); at 5 minutes 4/8 (50%).
- This is a small-sample signal-quality check, not a full portfolio/P&L backtest. No return, slippage, fees, or position-sizing claims are made.

## Validation
- Added unit coverage for the 069500 thresholds/follow-through, both-direction rapid priority, warmup behavior, 180-second rapid spacing, configured 15:20 cutoff, and runtime wiring of the regular-session flag and trading-window times.
- AUTO remains OFF by default.