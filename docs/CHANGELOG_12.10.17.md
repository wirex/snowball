# 12.10.17 — Restore the last SOXX structure after restart

## Startup status
- Persist the last successfully announced SOXX HH/HL or LH/LL structure, including direction, pattern, HH/LH and HL/LL pivot indices, timestamps, prices, source key, and confirmation time.
- On USA process restart, send this saved structure first, before live candles are available. Show the historical SOXX structure and current SOXL quote, and clearly mark the message as a prior-state restoration rather than a new trade signal or order instruction.
- If the current state file comes from a prior release that saved only the last structure direction/key, restore that direction with a note that pivot details were not persisted. If both are absent, use the separately saved last direction only when its source is explicitly SOXX_STRUCTURE and it passed the existing confidence and two-distinct-completed-5m-sample confirmation gate; never use generic ETF-score direction.
- If no prior SOXX structure is available, send one startup WAIT notice and consume the one-shot startup latch after successful delivery. Later new structures use the normal signal path, not a second startup notice.
- Preserve the structure snapshot and its deduplication key across market-date rollover so restarts after midnight still have the last known state.

## Preserved
- SOXX remains the only USA structure decision source; SOXL remains the reference quote/display symbol.
- A restored state never creates a trade event, worksheet row, broker order, or new BUY/SELL signal.
- New HH/HL and LH/LL alerts, actual SOXL/SOXS order mapping, confirmation filters, AUTO mode, session windows, broker checks, and risk controls remain unchanged.

## Version
- `server.py`: `VERSION = "12.10.17"`
- `decision_engine.py`: `VERSION = "12.10.17"`
- `forecast_engine.py`: `VERSION = "12.10.17"`

## Regression coverage
- Restore a saved HH/HL snapshot on restart with pivot levels and SOXL quote.
- Restore a previously persisted LH/LL direction from the legacy key when detailed pivots are unavailable.
- Ensure a saved ETF-score direction cannot override the saved SOXX structure direction.
- Ensure a startup WAIT notice consumes the startup latch and is not repeated later.
