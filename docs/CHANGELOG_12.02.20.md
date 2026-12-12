# 12.02.20 — Restore KOR/USA Partial Forecast Scoring

## Scoring behavior

- Keep the single shared KOR/USA completed-bar forecast engine and fixed factor weights.
- Restore scored PARTIAL results. Missing supporting factors contribute zero; remaining factors are not reweighted or scaled up.
- KOR requires a valid KOSPI200 futures trend as its primary anchor. Samsung, SK hynix, and the six U.S. ETF context inputs are supporting factors.
- USA requires both QQQ and SOXX plus at least one valid supporting input among VIXY, USO, IEF, and UUP.
- If all momentum horizons are unavailable but a valid completed trend exists, use the trend score only. If some momentum horizons are available, normalize across those available horizons. No synthetic data is generated.
- PARTIAL scores remain visible. A directional classification requires at least 60% weighted same-direction consensus; automatic actions still require two distinct completed samples and pass the existing session, order, and risk gates.

## Session freshness

- USA non-REGULAR sessions restore the previous freshness profile: QQQ up to 2 hours, SOXX 180 seconds (plus 120 seconds for a native 5-minute source), and VIXY/USO/IEF/UUP up to 24 hours.
- During NY REGULAR, the six ETF inputs retain the 180-second live freshness gate (plus the SOXX native 5-minute completion grace).
- KOR U.S. context chooses the newest quality-complete DAY or REGULAR cycle from each per-symbol SQLite database. A DAY cycle is eligible only with at least 10 completed 5-minute trend bars; otherwise the previous REGULAR cycle is used.

## Tests

- KOR missing supporting factors retain a fixed-weight PARTIAL score while missing KOSPI200 remains DATA_WAIT.
- USA requires QQQ/SOXX and at least one supporting ETF; missing additional supporting ETFs yield PARTIAL.
- USA DAY freshness, 24-hour macro ETF context, SOXX live freshness, trend-only fallback, and partial consensus gates are covered.
- KOR can use quality-complete DAY bars when REGULAR history is missing, while thin DAY bars still fall back to REGULAR.

## Version

- server.py: VERSION = 12.02.20
- decision_engine.py: VERSION = 12.02.20
- forecast_engine.py: VERSION = 12.02.20

Live KIS collection and the full local test suite still require runtime verification.
