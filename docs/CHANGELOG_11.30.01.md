# SnowBall 11.30.01 — KOR/USA Telegram market tags

## Change
- Replace the Korean-market label `[국장]` with `[KOR]` in the Fast Stochastic/BOS alert family.
- Use `[USA]` instead of the legacy `[미장]` label for the corresponding U.S.-market alerts.
- This covers completed 3-minute Bearish BOS sell timing and completed 10-minute Fast Stochastic buy timing. The shared monitor label is also standardized.

## Preserved behavior
- No indicator periods, completed-bar rules, BOS logic, trigger conditions, trade sizing, AUTO/session gates, order routing, or execution behavior changed.

## Verification
- Verified the source before editing: `server.py` had `VERSION = "11.29.10"`.
- Updated source version: `VERSION = "11.30.01"`.
- Source-level check: one market-label mapping changed from Korean display names to canonical market codes; the two Telegram signal templates continue to interpolate the same `market_label`.
- No live broker order or runtime deployment was performed.
