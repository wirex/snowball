# 12.02.40 — Remove USA ETF age-based freshness

## USA score calculation
- Removed quote-age freshness gates for QQQ, SOXX, VIXY, USO, IEF, and UUP.
- Removed elapsed-time score decay, stale-input expiry, VIXY price/trend age multipliers, and consensus-weight decay.
- Removed USA route-level STALE classification and 72-hour expiry of persisted supporting-ETF trend context.
- Available KIS snapshots and persisted completed-bar trend context remain eligible regardless of age.
- Missing snapshots, incomplete trend/momentum inputs, the fixed ETF base weights, and sparse-regression R² quality adjustment are unchanged.
- IEF/UUP continue to use completed trend only; cached 1-minute momentum is not replayed.

## Preserved behavior
- KOR freshness checks are unchanged.
- USA core-input requirement (QQQ/SOXX/VIXY) is unchanged.
- Completed-bar trend calculation, minimum real-bar requirements, 70/30 trend/momentum blend, fixed 30/30/12/8/12/8 base weights, and directional-consensus quality checks remain.
- No order routing, session controls, /auto authorization, position management, or risk protections are changed.

## Validation
- Added regressions to prove that changing quote age from seconds to multiple days does not change USA score, confidence, or effective weights.
- Added regressions for old QQQ/SOXX/VIXY and supporting ETF snapshots, old VIXY trend history, duplicate completed-bar re-scoring, and removal of USA route/cache age gates.
- The connected Desktop Commander test host was offline during this change; local Python tests have not been executed in this session.
