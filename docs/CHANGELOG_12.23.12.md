# SnowBall 12.23.12 — USA core ETF confirmation and optional support weighting

## Official USA direction

- Keep the completed 5-minute SOXL EMA12/EMA26 as the base direction.
- Require fresh QQQ and SOXX core ETF inputs, and require both computed core directions to agree.
- Core freshness: 180 seconds for 1-minute snapshots and 300 seconds for native 5-minute snapshots. Missing/stale core data or core disagreement remains WAIT.
- Treat VIXY, USO, IEF, and UUP as optional supporting inputs. Exclude a stale or unavailable support ETF individually and proportionally renormalize the remaining valid ETF weights to 100%.
- Supporting freshness: VIXY 600 seconds; USO, IEF, and UUP 900 seconds. For IEF/UUP, use the older of the current quote age and the persisted slow-trend age.
- Preserve the existing score thresholds, trend/momentum blend, and two-of-three five-minute score-change confirmation.

## Diagnostics and anti-false-change protection

- Record every excluded supporting ETF and its exclusion reason in the USA ETF universe log.
- Store the active ETF contributor signature with each five-minute score sample.
- Reset recent score-change history whenever the contributor set changes; do not count a weight-composition change as a market move.
- Keep support-factor quality discounts, while QQQ/SOXX retain their configured core authority.

## Unchanged

- KOR direction and trading path.
- AUTO state and manual enablement.
- Session windows, order execution, position reconciliation, exit handling, hard stops, loss limits, and broker safety gates.
- The five-minute EMA strategy and the separate box diagnostic-only behavior from 12.23.11.
