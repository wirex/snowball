# 12.11.09 — SOXL Vertex 15m direction / 1m entry confirmation

## Changes

- Build 15-minute SOXL candles only from 15 complete, completed 1-minute candles. Incomplete buckets and missing-minute buckets are rejected; no synthetic candles are created.
- Use the latest two confirmed 15m pivot highs and lows (2-left/1-right) as the official USA direction structure:
  - HH + HL = BULLISH
  - LH + LL = BEARISH
  - Mixed or insufficient pivots = WAIT
- Use the independent completed 1m SOXL pivot structure only for entry timing and reversal corroboration.
- Accept a new direction or reversal only when 15m and 1m structures agree. When they disagree before acceptance, retain the previous direction and block new entries/reversals. After a reversal is accepted, persist a pending-direction latch through temporary 1m counter-signals; clear it only when both timeframes confirm a return.
- Persist 15m direction pivots and 1m entry pivots independently across restarts within the USA trading cycle.
- Preserve /auto, KIS order submission, session windows, account/balance verification, pending-order reconciliation, manual-position protections, and existing risk controls.
- Update source versions to `12.11.09`.

## Tests

- Add regression tests for complete 15m aggregation, incomplete/missing minute rejection, direction retention on timeframe disagreement, and reversal only when both timeframes agree.
- CI validation is required before merge; no live broker-order execution is part of these tests.
