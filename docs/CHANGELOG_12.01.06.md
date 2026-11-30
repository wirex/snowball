# SnowBall 12.01.06

## Changes
- Treat `KIS OpenAPI (partial)` as a collected KIS source, separate from trend readiness. Partial IEF/VIXY history is no longer mislabeled as not collected.
- Preserve IEF/VIXY raw quote, provider, exchange, frequency, and completed 5-minute bar counts in an independent macro diagnostic payload.
- Display the actual IEF/VIXY price, selected source, exchange, bar progress (for example, 24/49), and whether the item was excluded from scoring or only used as a reference.
- Use source-health metadata as a display fallback when a scoring row omits optional quote fields. This does not make incomplete data eligible for scoring.
- Add regression assertions for partial KIS macro data and the runtime status report.

## Scoring safety
- The 49-completed-5-minute-bar readiness gate is unchanged.
- A partial IEF/VIXY quote remains diagnostic-only and cannot contribute a macro trend score.
- No order-entry, position, or trading-session rules are changed.
