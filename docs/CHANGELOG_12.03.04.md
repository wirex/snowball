# 12.03.04 — One KST allowed-hours table for all orders

## Trading windows
- KOR: 10:30 inclusive to 15:20 exclusive (KST).
- USA: 12:00 inclusive to 05:50 exclusive on the following day (KST).
- Both windows are defined only in `trading_time_policy.py`; change that table to adjust the hours.

## Enforcement
- Apply the same non-bypassable order gate to automatic/manual BUY and SELL, stop-loss, range-guard, and exit orders.
- Keep market analysis, data collection, and position monitoring running outside the order windows.
- Remove the old USA blackout schedule and its START/END notifications, the KOR 15:20~15:30 cutoff, and opening-warmup order/decision time gates.
- Retain exchange-session, weekend/holiday, observation-mode, event, and existing order-safety checks.

## Verification
- Added boundary and midnight-crossing tests for both markets.
- Updated AUTO session tests and added regression tests for removal of the retired blackout schedule.
- Source versions in `server.py`, `decision_engine.py`, and `forecast_engine.py` are set to `12.03.04`.
