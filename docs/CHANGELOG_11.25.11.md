# 11.25.11 — SOXL/SOXS whole-account LOOP trading

## Whole-account capital base
- Add an independent SOXL/SOXS swing loop.
- Calculate every tranche from whole-account equity: Korean account total evaluation plus U.S. account total evaluation converted to KRW. Cash-only balance is not the allocation denominator.
- Default allocation is 100% of whole-account equity, divided BUY1 25%, BUY2 35%, BUY3 40%.
- KIS orderable quantity/amount remains a hard execution cap. The loop does not liquidate unrelated account holdings just to create cash.

## Direction and daily setup
- BULLISH selects SOXL; BEARISH selects SOXS.
- Evaluate each ETF's own completed daily bars independently.
- Align SOXX and PHLX SOX confirmations to the selected side.
- Start a new cycle only on a fresh BUY1_READY state. After a cycle closes, wait for its directional watcher to reset below BUY1_READY before allowing another cycle.
- SOXS daily data is independently warmed up; lack of SOXS history does not disable SOXL monitoring.

## Loop entries and exits
- Sequential entries: 25% / 35% / 40% of the configured LOOP allocation.
- Partial exits: sell one-third at +8%, another one-third at +15%, and the remainder at +22%.
- Default cycle loss limit is 2% of whole-account equity captured at cycle start.
- Opposite confirmed direction or invalidated daily rebound structure triggers an exit.
- Freeze all additional staged buys as soon as any exit condition is triggered.
- Preserve LOOP swing holdings across legacy U.S. session-close liquidation; retain the existing emergency stop monitor.

## Settings and execution safety
- Read the vertical `SETTING_LOOP` worksheet (column A variable name, column B value); existing `SETTING` remains unchanged.
- Persist the independent cycle state in `soxl_loop_state.json`.
- When LIVE mode is enabled, LOOP exclusively owns SOXL/SOXS orders and the legacy U.S. direction switcher is blocked from conflicting orders.
- Reconcile uncertain order outcomes against fresh KIS holdings before allowing another order; unknown submissions must not be blindly resent.
- Default settings keep the feature OFF and in PAPER mode. Live orders require explicit worksheet opt-in and the existing `/auto on` state.

## Version
- `server.py`: `VERSION = "11.25.11"`
