# SnowBall 11.18.13 — Primary trend ETF selection

## Changed

- KOR and USA select one ETF side from a persistent primary trend measured on 240 completed KIS 1-minute bars.
- A short countertrend EMA5/EMA20 move is treated as a pullback. It does not switch from SOXS to SOXL in a bearish primary regime, or from SOXL to SOXS in a bullish primary regime.
- A primary-side reversal requires a break of the prior 240-bar high/low plus the configured buffer, EMA5/EMA20 alignment, short EMA20 slope alignment, and three distinct completed 1-minute closes.
- When EMA5/EMA20 realigns with the existing primary trend after a pullback, a same-side re-entry timing event may be emitted. It does not select the opposite ETF.
- If there is insufficient 240-bar history, the previous selected side is retained; with no previous selection, BULLISH/SOXL is the single default side.
- Raw EMA flips remain available to the existing 10-minute whipsaw guard. The order path uses the separate `EMA520_ACTIONABLE_DIRECTION_CHANGED` flag.
- The duplicate 30-minute raw EMA direction hold is disabled; the persistent primary trend gate now owns higher-level ETF-side selection.

## State and market isolation

- Primary trend regime and breakout candidate are saved separately for KOR and USA.
- The primary trend state carries across the existing two-calendar-day engine-state window and is cleared only when that market is manually or periodically reset.
- KOR and USA use independent primary trend state; a reset or switch in one market cannot alter the other.
- Daily risk controls, AUTO/session gates, stop protection, 5-minute CHoCH/BOS risk management, order routing, and fill verification are unchanged.

## Diagnostics

- `PRIMARY_TREND_DIRECTION`: selected ETF side.
- `PRIMARY_TREND_SLOPE_PCT`: long-lookback EMA20 slope.
- `EMA520_RAW_DIRECTION`: short-term EMA5/EMA20 state, including countertrend pullbacks.
- `EMA520_ACTIONABLE_DIRECTION_CHANGED`: primary-side switch or same-side re-entry event allowed to reach the order path.
- `PRIMARY_TREND_SWITCH_CANDIDATE` / `PRIMARY_TREND_SWITCH_COUNT`: breakout confirmation progress.

## Validation

- Added unit tests for bearish and bullish pullback holds, 240-bar initial trend selection, three-distinct-bar breakout confirmation, duplicate-bar protection, and insufficient-history fallback.
- Added source regression checks for independent primary-trend persistence and actionable/raw signal separation.
- Python compilation and the GitHub Actions test workflow are required before deployment.

## Version

- `server.py`: `VERSION = "11.18.13"`
- README current source version aligned to 11.18.13.
