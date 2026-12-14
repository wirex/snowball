# 12.15.03 — USA ETF weight rebalance

- Rebalance the sole official USA six-ETF score to SOXX 40%, VIXY 25%, QQQ 20%, USO 5%, IEF 5%, and UUP 5% (100% total).
- Preserve each ETF's completed-bar trend 60% + confirmed 1m/5m/15m momentum 40% calculation, inverse adjustment for VIXY/USO/UUP, direction thresholds, and SOXL/SOXS trade routing.
- Align adaptive shadow baseline, validation bounds, startup notice, runtime score metadata, README, and regression tests with the new weights.
- No KOR direction, execution, risk, or AUTO setting changes.
