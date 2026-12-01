# 12.01.18 — KOR/USA market-data runtime consolidation

## Changes
- Move the KOR KIS KOSPI200 futures, Samsung Electronics, and SK hynix completed one-minute snapshot collector from `server.py` into `market_data_runtime.py`.
- Move KOR domestic, KOR U.S.-context, and USA Decision Engine snapshot caching into the market-data module.
- Use one TTL-cache helper with a shared KOR lock for the two KOR snapshot slots and an independent USA lock.
- Move provider credential resolution into the market-data module.
- Keep KOR/USA source selection, KIS exchange codes, completed-bar filtering, snapshot payloads, cache TTLs, Decision Engine state files, USA candle-history persistence, and order safeguards unchanged.
- Synchronize `server.py` and `decision_engine.py` to `VERSION = "12.01.18"`.

## Validation
- Automated compile and full unit-test results are reported by the PR's GitHub Actions checks.
- No live KIS account or order endpoint is used by this refactor.
