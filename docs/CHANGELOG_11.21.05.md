# SnowBall 11.21.05 — Accumulation / absorption watch

## Added

- Added `accumulation_engine.py` as a separate observation-only engine for USA strategy symbols SOXL and SOXS.
- Reuses the existing KIS live quote snapshots and cumulative volume (`tvol`) from `fetch_current_price`; no additional REST polling or market-data request is introduced.
- Observes DAY, PREMARKET, REGULAR, and AFTER sessions. GAP/CLOSED and KOR are excluded.
- Compares the latest 3-minute volume with the preceding available baseline (up to 12 minutes), with a 6-minute warm-up.
- A candidate requires at least 1.8x relative volume and USD 150,000 recent notional. It evaluates tick-rule directional volume, directional coverage, price change, range compression, and position within the observed price range.
- Emits three distinct observations:
  - `ACCUMULATION_CANDIDATE`: estimated buy-side pressure while price remains contained / downside is limited.
  - `ABSORPTION_CANDIDATE`: high activity and a tight price range, but direction cannot be reliably inferred from quote ticks.
  - `DISTRIBUTION_CANDIDATE`: estimated sell-side pressure while price remains contained / upside is limited.
- Requires three consecutive qualifying checks and applies a 300-second same-event alert cooldown.
- Telegram alerts are sent separately as `[ACCUMULATION WATCH]`, with a heuristic 0–100 score and supporting measurements.

## Safety and limitations

- The engine is observation-only. It does not change EMA20/QUANT direction, the entry gate, target ETF, position state, or buy/sell orders.
- It does not make its own KIS request; it consumes the same quote snapshot as the existing live-price path.
- Buyer/seller pressure is estimated from price upticks/downticks between REST snapshots. Unchanged-price volume remains unclassified.
- The detector cannot prove institutional accumulation, hidden orders, aggressor-side executions, or Level-2 order-book imbalance. Its score is a heuristic ranking, not a probability.
- Session changes and cumulative-volume resets clear the rolling baseline to prevent mixing unrelated data.

## Validation

- Added unit tests for accumulation candidates, direction-unknown absorption, unsupported sessions/symbols, session resets, cumulative-volume resets, and stale/throttled snapshots.
- Added source-level integration tests for KIS snapshot reuse, Telegram alert routing, and separation from order execution.
- Locally executed `python -m unittest -v tests/test_accumulation_engine.py`: all 6 unit tests passed.
- Updated README and existing source-version regression assertions.

## Version

- `server.py`: `VERSION = "11.21.05"`
