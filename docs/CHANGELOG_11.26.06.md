# 11.26.06 — SOXL LOOP entry-gate traffic lights

## Changes
- Replaced the one-line SOXL LOOP entry-condition summary with individual pass/fail status lights.
- Reports USA REGULAR session, QUANT direction, watcher-direction match, watcher data readiness, BUY1_READY stage, entry-risk block, structure validity, watcher-reset requirement, cooldown, and account/equity/allocation checks.
- Uses 🟢 for passed gates, 🔴 for failed gates, and 🟡 when a check has not yet run because an earlier gate is blocking entry.
- Account/equity and allocation failures are identified explicitly; cycle-start messages confirm the gates in green.
- Adds the evaluated gate snapshot to the existing LOOP worksheet status record.

## Safety
- Display and audit visibility only. No entry/exit decision, tranche percentage, order submission, session restriction, or account-sizing rule is changed.
- The account/equity gate remains pending until the existing account checks are reached; no new broker polling is introduced.

## Validation
- Static source checks confirm the 11.26.06 VERSION constant, all ten displayed gate categories, three account-failure paths, and the all-green cycle-start summary.
- Added regression coverage in tests/test_soxl_loop_server_integration.py.
- Runtime Python tests were not executed in the connected GitHub session.

## Version
- server.py: VERSION = "11.26.06"
