# 11.30.12 — Unified KOR / USA Decision Engine

- Added decision_engine.py as the shared scoring interface for KOR and USA.
- Kept separate KOR and USA parameter profiles while standardizing the result fields: direction, weight, score, decision, status, and reason.
- Weight represents directional score strength on a 0–100 scale; it is not a probability or an order quantity.
- Missing/stale data and scores inside the neutral band return NEUTRAL / WAIT with zero weight.
- Added completed-one-minute-bar de-duplication independently for KOR and USA.
- Refactored market_regime_strategy.py so component/macro and KOR flow/blue-chip weights, thresholds, coverage requirements, and source-age limits are supplied by each market profile.
- The Decision Engine has no broker/order/position-management dependency.
- Runtime call-site integration in server.py remains a separate step: the current 1.7 MB server source was not retrievable for a safe surgical edit in this session.
