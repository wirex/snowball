# 12.13.02 — Always-on market and USA strategy observers; AUTO is order authorization only

## Restart and observation behavior
- Shared market-data collection and Decision Engine continue after every restart.
- USA RAPID and STR V1.1 are evaluated on every eligible USA cycle, regardless of AUTO1/AUTO2 state.
- RAPID continues completed SOXL 1m/2m/3m shock classification while AUTO1 is OFF.
- STR continues completed SOXL 1-minute and 5-minute trend/reversal analysis while AUTO2 is OFF.
- Confirmed observer signals are audited to Telegram/Worksheet even when AUTO is OFF.
- OFF-mode events are not retained in pending execution queues and cannot replay as delayed orders after a switch is enabled.

## Order authorization and priority
- AUTO1 (/auto and /auto1) only authorizes RAPID KIS orders.
- AUTO2 (/auto2) only authorizes STR KIS orders.
- Both switches initialize OFF after process restart; the shared automatic KIS order gate remains closed while both are OFF.
- RAPID has first priority over STR regardless of AUTO1. If AUTO1 is OFF, its confirmed shock is recorded but cannot submit an order; the same shock bar is suppressed in STR.
- AUTO2-only trading resumes after the RAPID shock clears. If AUTO1 is ON, RAPID can submit the priority order.
- Existing broker reconciliation, verified-flat-before-opposite-BUY, session, pending-order, and risk protections remain.
- KOR VERTEX V3 and shared market-data observation remain active.

## Version
- server.py: VERSION = "12.13.02"
- decision_engine.py: VERSION = "12.13.02"
- forecast_engine.py: VERSION = "12.13.02"
