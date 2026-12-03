# 12.03.28 — Use each USA ETF's latest available input

## Changes
- Extend the latest-confirmed-1m-momentum fallback from VIXY to all directional USA ETFs: QQQ, SOXX, VIXY, and USO.
- When an ETF's completed trend is not ready but its latest 1m momentum is available, keep the ETF in the score using only its fixed 30% momentum share. Do not inflate or redistribute the missing 70% trend share.
- Preserve per-symbol SQLite snapshots, the no-age-exclusion scoring rule, and the fixed base weights: QQQ 30%, SOXX 30%, VIXY 12%, USO 8%, IEF 12%, UUP 8%.
- Keep IEF/UUP as slow-context factors: use their latest persisted completed 5m trend, without replaying cached 1m momentum.
- Add regression coverage for momentum-only fallback across QQQ/SOXX/VIXY/USO and verify the fixed effective weights.

## Validation
- Source and regression-test changes inspected on branch `fix/usa-latest-etf-values-12.03.28`.
- Python tests and GitHub Actions validation are not yet claimed; the PR validation status will be checked before merge.
