# 11.27.18 — Restore KOR/USA dual monitoring and expose 3-minute entry gates

## Fixed

- In dual-monitor mode, normalize a sheet `CURRENT_MODE=KOR` or `USA` to runtime `AUTO`. The original sheet value is retained separately for display/audit. This prevents `/sync` from changing the USA main loop to KOR-only and stopping USA QUANT.
- Keep Telegram `/mode kor|usa|none` as the explicit single-market override. Setting `DUAL_MARKET_MONITOR_ENABLED=FALSE` also retains the explicit single-market sheet behavior.
- Remove an orphan legacy guard cleanup from KOR saved-state restoration; the deleted runtime mapping is no longer referenced and state recovery no longer raises NameError.

## Diagnostics

- Add one file-log `[KOR 3M ENTRY CHECK]` record per distinct completed 3-minute KOR candle.
- Report completed 1-minute/3-minute sample counts, HH/HL structure, 3-minute BOS readiness/event/level, signal close, VWAP, 5-day average range, status and the first blocking reason.
- Preserve all existing KOR entry/exit conditions. The new diagnostic does not authorize orders.
- Include KIS API error details for KOR futures/spot/program flow failures without changing flow confirmation rules.

## USA confirmation

- Keep the existing USA 5-minute BOS break-quality rule: normal breaks still wait for the next completed 5-minute close to hold the broken level. The dual-mode fix keeps the USA QUANT loop alive after sheet sync so this confirmation can be evaluated.
- USA DAY remains observation-only; live automatic orders still require `/auto on` inside the permitted regular session.

## Validation

- Added unit coverage for dual-mode sheet normalization and KOR completed-3-minute diagnostic reasons.
- Updated current source-version assertions to `11.27.18`.
- Live KIS orders and fills are not simulated by these source-level changes.

Source version: `VERSION = "11.27.18"` in `server.py`.
