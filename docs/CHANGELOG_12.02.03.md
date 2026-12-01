# 12.02.03 — Decision Engine scorer restoration

## Fixed

- Restored `score_kor_decision` and `score_usa_decision`, which are imported when `DECISION_ENGINE` is initialized.
- Restored the compact KOR/USA factor freshness, weighting, component-row, and data-key helpers required by those scorers.
- Preserved the current KIS-only USA ETF snapshot contract and the six ETF weights: QQQ 30, SOXX 30, VIXY 12, USO 8, IEF 12, UUP 8.
- Updated stale startup assertions to verify the current scorer freshness gates and result schema rather than retired legacy fields.

## Version

- `server.py`: `VERSION = "12.02.03"`
- `decision_engine.py`: `VERSION = "12.02.03"`

## Validation

- GitHub Actions PR validation is required before merging.
- Runtime import and order execution must remain separate; this patch restores only the scoring API.
