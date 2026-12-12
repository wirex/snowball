# 12.09.10 — USA swing-structure trade basis in direction logs

## Purpose
Make the separate USA trade-timing evidence visible beside the six-ETF Decision Engine market-direction summary.

## Changes
- Add one USA-only `매매 판단 근거` line to the Decision Engine status log.
- Show SOXX confirmed HH/HL or LH/LL structure, HH/LL BOS confirmation or wait state, and the inverse VIXY structure confirmation.
- Show the resulting SOXL/SOXS structure direction and any active structure-based exit reason.
- Keep the six-ETF direction score, factor weights, two-distinct-completed-1m entry confirmation, AUTO setting, session gates, order flow, and risk protections unchanged.
- KOR status logs are unchanged.

## Validation
- Add regression tests for bearish SOXX/VIXY confirmation, BOS wait state, and a structure-based exit reason.
- Python tests were not executed in this GitHub editing session; run the focused test and full local unittest suite before enabling live trading.

## Version
- `server.py`: `VERSION = "12.09.10"`
- `decision_engine.py`: `VERSION = "12.09.10"`
- `forecast_engine.py`: `VERSION = "12.09.10"`
- `kor_crash_warning_runtime.py`: `VERSION = "12.09.10"`
