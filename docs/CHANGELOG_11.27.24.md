# SnowBall 11.27.24 — Isolate BOS/CHoCH events to the active market date

## Fix

- Keep archived prior-session rows for EMA warm-up only.
- Restrict the 5-minute swing/BOS and price-action observer inputs to completed 1-minute rows from the active market-local trading date.
- Reset prior BOS / price-action latch state when the stored market date or last confirmed BOS bar is from a different date.
- Reject a BOS/CHoCH event in the final-direction manager when its source bar or confirmation bar belongs to another market date.
- Preserve the existing rule that a fresh, confirmed opposite 5-minute BOS/CHoCH event can flip the structural direction. The 1-minute EMA remains the entry-alignment and persistence gate.

## Regression coverage

- Add a unit test proving a previous-date bullish BOS cannot override the current-date bearish baseline.
- Add integration assertions that the 5-minute BOS observer filters by the active market date and that the code version is synchronized.

## Validation

- Source-level changes are committed; GitHub Actions results will be checked separately.
- No live KIS order or live broker fill test is claimed.

## Version

- server.py: VERSION = 11.27.24.
