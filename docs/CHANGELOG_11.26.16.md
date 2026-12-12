# 11.26.16 — SOXX opening-range USA regular-session strategy

## Strategy
- During NY regular hours only (09:30–16:00 ET), SOXX is the sole direction and structure reference. SOXL/SOXS remain the only execution ETFs.
- The first 30 minutes (09:30–10:00 ET) build an opening range from exactly 30 completed SOXX one-minute candles. No entries are allowed during this window.
- Direction requires at least 53 completed 15-minute SOXX bars and aligned EMA20/EMA50 plus EMA20 slope. Missing, stale, or incomplete data blocks new entries.
- Entry requires a 5-minute close beyond the opening range with RVOL >= 1.20x, a boundary retest that holds, and a subsequent completed 5-minute continuation close with RVOL >= 1.10x.
- Adds require fresh completed 5-minute structure breaks with RVOL >= 1.20x while the 15-minute SOXX regime remains aligned.
- Initial risk is 1.5 x SOXX 5-minute ATR(14), with a 0.20% minimum. At +1.5R, sell 50% of the current held quantity; trail the remainder by 1.5 x ATR. A regime reversal requests a full exit. NY 15:50 is the forced flatten time.

## Execution and safety
- Live orders require /auto on. Startup remains OBSERVATION_MODE=True.
- The planned position is 30% / 40% / 30% of the configured allocation. The default allocation is 50% of KIS's current orderable whole-share quantity; it is not 50% of total account equity.
- Unresolved KIS orders are persisted, and no duplicate order is sent before balance reconciliation.
- The strategy does not adopt existing/untracked SOXL/SOXS holdings and does not manage /b-protected manual holdings.
- The new SOXX KIS minute bars are added to the existing USA session archive to warm the 15-minute regime across sessions.
- KOR VWAP and USA DAY/PREMARKET/AFTER QUANT paths remain unchanged. The previous SOXL LOOP remains removed.

## Settings
- USA_SOXX_ORB_ENABLED=TRUE
- USA_SOXX_ORB_MAX_ALLOC_PCT=50 (valid range 1–100)

## Warm-up and validation
- 53 completed 15-minute bars are required (about 2.1 regular sessions). Since the new SOXX archive starts with this release, the first valid entry may be delayed until the third trading session after deployment.
- Synthetic-data unit tests cover range completeness, breakout/retest/continuation, stale data, duplicate-event suppression, partial-profit signals, and hard stops.
- This release has not been validated with live KIS fills or a historical performance backtest.

## Version
- `server.py`: `VERSION = "11.26.16"`
