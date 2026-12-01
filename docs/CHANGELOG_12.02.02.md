# 12.02.02 — Prune retired VWAP/Gainz code and Telegram command sheet rows

## Changes

- Remove the uncalled GainzAlgo signal implementation and its session-aware 5-minute/VWAP context module and tests.
- Remove retired KOR VWAP investor-flow/program-flow and Yahoo USD/KRW polling, VWAP tuning settings, and unused worker-routing helper.
- Replace the misleading KOR VWAP worker/runner names with direct KOR Decision Engine names. The KOR worker retains its 08:00–16:00 KST schedule and pre-open KOSPI200 futures warm-up.
- Keep the former `kor_vwap_strategy_state.json` file as a read-only migration source. Existing tracked KOR positions and pending legacy orders continue to block duplicate entries or be adopted after KIS verification.
- Rename the active KOR KIS holdings adapters so they no longer carry obsolete VWAP names.
- Stop writing Telegram control commands into the Google Sheets `DECISION` column as `TELEGRAM_COMMAND` pseudo-trade rows. Telegram command handling, Telegram replies, state changes, order execution, and verified trade/fill sheet rows remain unchanged.
- Align the source `VERSION` in `server.py` and `decision_engine.py` at `12.02.02`.

## Validation

- Add regression coverage for the KOR Decision Engine worker and its schedule.
- Add regression coverage that Telegram command handling no longer writes DECISION-column command rows.
- Preserve tests for legacy KOR position migration, KIS account holdings, and shared KOR/USA routing.
