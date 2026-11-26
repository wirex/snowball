# 11.26.09 — Restore general KOR/USA automatic execution

## Changes
- Set `SOXL_LOOP_ONLY_MODE = False` so the normal KOR/USA strategy can again submit automatic BUY/SELL orders.
- Restore the normal automatic stop-loss and market-close order path.
- Re-enable KOR/USA observation-mode virtual trade recording.

## Safety retained
- `OBSERVATION_MODE = True` remains the startup default. Real automatic trading still requires an explicit `/auto on`; `/auto off` returns to observation mode.
- Existing market-session filters, entry filters, order verification, whipsaw controls, daily trade/loss limits, cooldowns, manual-position protection, and stop logic are unchanged.
- SOXL LOOP remains separate: code defaults are `SOXL_LOOP_ENABLED = False` and `SOXL_LOOP_PAPER_MODE = True`; `SOXL_LOOP_TEMP_DISABLED = True` still pauses new LOOP cycles and staged buys.
- If SOXL LOOP is later activated in LIVE mode, its existing USA ticker-ownership guard continues to block conflicting legacy USA strategy orders.

## Validation
- Updated the integration test to assert that general automatic execution is permitted by default policy while startup remains in observation mode.
- Source-level consistency checks performed; the Python test suite and live KIS order path were not executed in this GitHub editing session.

## Version
- `server.py`: `VERSION = "11.26.09"`
