# 11.24.17 — USA PREMARKET 5-minute EMA warm-up and progress ETA

## Changes
- Seed USA PREMARKET 5-minute EMA20 trend context with archived completed 1-minute bars from earlier PREMARKET sessions for the same ETF.
- Keep PREMARKET archive history isolated from REGULAR, DAY, and AFTER sessions; restrict the live PREMARKET input to the current New York calendar date.
- Mark archived rows as non-current-session rows. They contribute to EMA20 initialization and slope calculation, but not to the current-session 5-minute direction-confirmation counter.
- Preserve the requirement for two distinct, fully completed current-session 5-minute candles before confirming a direction change.
- Add warm-up progress percentage, remaining completed-bar count, and an estimated remaining time to QUANT diagnostics.
- Estimate remaining time from a contiguous current partial 5-minute bar. At an exact 5-minute boundary, use a zero-minute partial only when the latest completed 1-minute source is fresh. If minute data is stale or discontinuous, report that ETA calculation is waiting rather than inventing a duration.
- Replace the `현재 세션 데이터 준비 중` display with progress and ETA wording.
- Add regression tests for 20/25 = 80%, two elapsed minutes = approximately 23 minutes remaining, completed warm-up, unknown ETA on missing continuity, premarket archive isolation, and current-session-only confirmation.

## Scope
- The 5-minute EMA20 remains the primary direction/ETF authority.
- The completed 1-minute EMA20 remains the entry-timing filter.
- No reversal-watch, entry persistence, order, stop-loss, risk limit, or position-management conditions changed.

## Version
- `server.py`: `VERSION = "11.24.17"`
- `README.md`: current version aligned to `11.24.17`
