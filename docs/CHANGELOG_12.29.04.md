# 12.29.04 — Price-first KIS time handling

## USA market data and EMA freshness
- Preserve each KIS candle's successful response receipt time through the 1-minute and aggregated 3-minute strategy bars.
- Judge the latest USA EMA bar's freshness from the successful KIS response receipt time, not the exchange-local candle timestamp.
- Keep the source candle timestamp for bar ordering, completion, 3-minute aggregation, and real data-gap detection.
- When a DAY/AFTER KIS daytime ATS route has no explicit KST clock fields, infer its local clock zone against the actual response time. Explicit `kymd/khms` fields remain preferred during DAY.

## Preserved behavior
- EMA12/EMA26 spread and slope thresholds remain 0.10% and 0.05%.
- Two consecutive completed 3-minute EMA confirmations remain required.
- USA ETF-universe agreement and same-direction 3-minute BOS remain required.
- No change to KOR strategy, order submission, AUTO, sessions, positions, or risk controls.
- A genuinely old KIS response still produces WAIT; only a misleading market-clock age is prevented from blocking a freshly received price.

## Regression coverage
- Add a Chicago-vs-New-York one-hour daytime-route clock inference test.
- Add USA EMA tests proving a fresh KIS receipt is accepted despite an offset source clock, while an actually stale receipt still produces WAIT.

## Version
- `server.py`: `VERSION = "12.29.04"`
- Strategy and runtime module version declarations aligned to `12.29.04`.
- Live KIS runtime and full repository tests were not executed in this GitHub editing session.
