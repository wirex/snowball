# 11.26.14 — Independent KOR and USA AUTO workers

## Main changes

- Added `DUAL_MARKET_MONITOR_ENABLED` (default `True`) to run KOR VWAP and USA QUANT independently while `CURRENT_MODE=AUTO`.
- AUTO now routes the existing main `data_thread` to USA whenever the USA session is `DAY`, `PREMARKET`, `REGULAR`, or `AFTER`; it resolves to `NONE` during USA GAP/CLOSED.
- Added `kor_session_vwap_thread`, which fetches KODEX 200 bars explicitly with `mode="KOR"` and executes the existing KOR ORB/VWAP strategy during KOR business-day regular hours (KST 09:00–15:30).
- During KIS USA DAY and KOR regular-session overlap (KST 10:00–15:30), both engines can run concurrently. Between KST 09:00–10:00, the KOR worker runs while the USA main loop waits through GAP.
- KOR and USA maintain their respective market symbols, data feeds, order mode arguments, and strategy-owned state. The KOR worker does not overwrite the USA main loop's `CURRENT_MODE`, `CURRENT_LEV`, or USA direction.
- Added a KOR VWAP engine lock so explicit `/mode kor` processing cannot race the AUTO worker during a mode switch.
- Wrapped complete `execute_order` calls in a transaction lock and captured order results per calling thread. Synchronous readers now use the calling market thread's result rather than a shared, overwrite-prone global result; asynchronous fill reconciliation still checks the shared active broker order by order number.
- Passed explicit market context into order-status logging and derives the displayed direction from the actual traded ETF, so a KOR order does not inherit the USA main-loop's global direction.
- Explicit `/mode kor` keeps all KOR engine ownership in the main KOR loop, avoiding concurrent management even if the dedicated KOR VWAP entry toggle is disabled. `/mode usa` and `/mode none` disable new KOR entries but preserve an exit-only KOR worker while an owned KOR position or pending order exists.
- Added support for overriding `DUAL_MARKET_MONITOR_ENABLED` from the `SETTING` worksheet. Setting it to `FALSE` restores the prior single-market AUTO routing.
- Existing `/auto on`, observation mode, KIS order lock, balance checks, risk gates, and pending-order verification remain in force. This change does not enable live orders by itself.

## Session routing

| KST session | KOR VWAP worker | USA QUANT main loop |
|---|---:|---:|
| 09:00–10:00 | Active on KOR trading days | Wait (USA GAP) |
| 10:00–15:30 | Active on KOR trading days | Active during USA DAY |
| 15:30–USA DAY close | Inactive | Active during USA DAY |
| USA PREMARKET / REGULAR / AFTER | Inactive | Active |
| USA GAP / CLOSED | Active only during KOR regular session | Wait |

USA DAY closes at KST 17:00 during U.S. daylight saving time and 18:00 during standard time; the KOR/USA overlap is 10:00–15:30 in either case.

## Validation

- Added 14 pure routing tests for USA session priority, USA GAP/CLOSED behavior, KOR worker session boundaries, weekends/holidays, manual mode overrides, monitor-only protection for already-owned KOR positions, disabled switches, naive KST timestamps, and legacy AUTO aliases.
- Source-level checks confirmed `server.py` declares `VERSION = "11.26.14"`, registers and starts `KorVwapThread`, routes AUTO USA sessions to the USA main loop, and serializes calls to the KOR VWAP state machine.
- The 14 routing unit tests were executed locally from the committed test/helper source and passed. Live KIS calls and real-account simultaneous execution have not been run in this editing session. GitHub Actions results were not available through the connected status endpoint; keep observation mode on for initial validation before enabling `/auto on`.

## Version

- `server.py`: `VERSION = "11.26.14"`
