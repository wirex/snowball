# Version 11.19.10 — Valid BOS checklist evidence

## Changes

- Confirmed 30 x 5-minute ordered BOS alerts now display the five TMGM validation items:
  1. Dominant directional structure (Higher Low then resistance break, or Lower High then support break).
  2. Confirmed meaningful swing pivot, prior pivot, two completed candles on each side, and the configured 0.10% relationship tolerance.
  3. The exact resistance/support level and the configured 0.03% close-break buffer.
  4. The previous and confirming completed 5-minute closes; wick-only breaks are explicitly excluded.
  5. Market context from the 180-bar trend, EMA20 trend, the 30-bar 5-minute range, ATR14-normalized range, and close position in the range.
- Range/ATR and context readings are explanatory only. They do not veto a completed-close BOS or change ETF selection.
- The Telegram alert states that a retest has not yet been confirmed and that a retest is not required for the initial BOS.
- The BOS helper docstring now correctly describes the 5-minute candles passed by the live engine.

## Unchanged

- The 30 completed 5-minute-bar ordered BOS remains the sole final-direction and ETF-selection authority.
- Pivot width remains 2; structure relationship tolerance remains 0.10%; close-break buffer remains 0.03%.
- No order execution, risk, AUTO, session, stop, or position-switch policy was changed.

## Version

- `server.py`: `VERSION = "11.19.10"`
- README current source version: `11.19.10`
