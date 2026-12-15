# 12.15.06 — Official direction decision fields in TRADING

## Changes
- Classify USA direction and timing rows as `USA_ETF_SCORE_V1` from the resolved market, even when their human-readable title uses the shared `DECISION ENGINE` label.
- Classify KOR direction and timing rows as `VERTEX_DETECTION_V3` from the resolved market.
- Populate TRADING column M (`DECISION`) for official direction rows:
  - `BULLISH` → `BUY`
  - `BEARISH` → `SELL`
  - `WAIT` / `NEUTRAL` → `WAIT`
- Keep broker order requests, fills, and lifecycle records on their existing independent paths. The worksheet decision is a direction signal, not proof of an executed order.

## Scope
- No change to USA_ETF_SCORE_V1 weights, completed-bar trend/momentum blend, thresholds, confirmation samples, AUTO, session controls, broker routing, or risk rules.
- Source version declarations updated to `12.15.06`.
