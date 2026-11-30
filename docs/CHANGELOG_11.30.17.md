# SnowBall 11.30.17 — Decision Engine trend-only trading

## Trading authority
- Make the shared Decision Engine the only automatic market-direction and reversal authority.
- Score completed one-minute trend structure using EMA20/EMA50 alignment, EMA slopes, and fast-EMA bend/reversal behavior.
- Replace constituent and macro raw daily/intraday percentage scoring with trend scores.
- Remove KOR VWAP and opening-range price comparisons from the KOR direction score; keep investor-flow, USD/KRW trend, domestic semiconductor leaders, and U.S. market trend context.
- Preserve two distinct completed-source-sample confirmation before a direction reversal switches the held ETF.

## Retired paths
- Remove the active Stochastic/BOS observer and 3-minute BOS sell path.
- Stop the KOR VWAP strategy after its flow/FX collection and Decision Engine evaluation; no legacy VWAP/BOS entry or exit logic runs.
- Remove the SOXL/SOXS accumulation/INVEST watcher from startup and delete its watcher loop.
- Retire the legacy multi-strategy runtime loop: server.py no longer imports it or starts its data thread. KOR/USA market-regime workers are the only automatic strategy evaluators.
- Automatic Telegram notifications are limited to verified trade fills; the TRADING worksheet stores the same verified fill history.
- Remove Telegram purpose/category overlays that labeled messages MONITOR or INVEST.

## Retained execution safeguards
- Preserve broker order execution, pending-order reconciliation, balance verification, /auto and regular-session gates.
- Keep end-of-day liquidation at KOR 15:15 KST and USA 15:50 New York time.
- Keep the emergency hard-stop protection as a risk safeguard, not as a direction/entry signal.

## Validation
- Added trend-score regression cases for bullish, bearish, and fast reversal turns.
- Updated version assertions to 11.30.17.
- Source and commit changes were reviewed; automated CI test completion and live broker execution are not claimed in this change session.

## Version
- `server.py`: `VERSION = "11.30.17"`
- `decision_engine.py`: `VERSION = "11.30.17"`
