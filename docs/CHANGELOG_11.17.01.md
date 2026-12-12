# Changelog — 11.17.01

## Symmetric three-vote swing confirmation for EMA direction changes

- Keep EMA5/EMA20 on completed KIS 1-minute candles as the signal source and preserve the existing EMA reversal/anti-whipsaw confirmation logic.
- Add a shared KOR/USA vote check using completed 5-minute pivots:
  1. Compare the oldest and middle of the latest three confirmed swing highs: a higher high votes BULLISH; a lower high votes BEARISH.
  2. Compare the middle and newest confirmed swing highs using the same rule.
  3. Compare the latest completed 5-minute close with the most recently confirmed swing point (high or low): above it votes BULLISH; below it votes BEARISH.
- A 2-of-3 majority is the structure direction. When a confirmed EMA transition conflicts with an available 2-of-3 structure majority, retain the previous direction and wait for alignment. This is symmetric: bullish and bearish transitions are treated identically.
- The vote is unavailable until three confirmed swing highs and a confirmed swing low are available; during that warm-up, the existing EMA logic remains unchanged.
- Keep BOS/CHoCH events observation-only. No independent BOS order, trade sizing, stop-loss, AUTO, session, or order-execution behavior was added.

## Validation coverage

- Added pure-function cases for 3/3 bearish, 3/3 bullish, mixed 2/1 majority, and insufficient swing history.
- Added a source-level regression check that the KOR/USA EMA transition gate is connected symmetrically.

## Version

- `server.py`: `VERSION = "11.17.01"`
- README current source version aligned to 11.17.01.
