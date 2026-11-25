# 11.26.01 — Reduce repetitive trading-status and rapid-move logs

## Changes
- `update_trading_status()` now builds a signature from the values displayed in the status line.
- A changed market/session/direction/target/stage/order-progress/auto state is logged immediately.
- An unchanged status line is logged no more than once every 30 seconds.
- The observation-mode polling path no longer uses `force=True`; order lifecycle calls may still force distinct execution updates.
- Repeated `[RAPID MOVE ENTRY BLOCK]` logs are throttled to once every 180 seconds per market instead of every 30 seconds.

## Safety
- No market-direction, entry, exit, allocation, or KIS order logic was changed.
- Rapid Move Guard triggers remain unchanged: USA defaults are 1m 1.50%, 3m 2.50%, 5m 3.50%, and 1m range 2.00%.
- The minimum guard pause remains 180 seconds and recovery still requires the configured stable completed bars (default 2).
- Existing-position exits, stop monitoring, and forced order-lifecycle status logs remain available.

## Validation
- Added `tests/test_status_log_throttle.py` to cover duplicate suppression, immediate status-change logging, forced order-event logging, observation-mode behavior, and the 180-second rapid-block log interval.
- Source-level checks completed before commit. The test suite was not executed in the user's runtime environment.

## Version
- `server.py`: `VERSION = "11.26.01"`
