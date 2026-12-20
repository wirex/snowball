# SnowBall 12.21.01 — KOR/USA ETF universe file diagnostics

## Changes

- Add a file-log-only ETF universe snapshot for both KOR and USA.
- Emit at most once per market per five-minute KST bucket; repeated polling within the same bucket is suppressed.
- USA lists QQQ, SOXX, VIXY, USO, IEF and UUP with available quote, prior regular close change, score, base weight, freshness, quote age and KIS source/exchange.
- USA separately shows the SOXL/SOXS execution mapping; a quote not present in the diagnostic input is explicitly N/A rather than inferred.
- KOR lists KODEX 200 (069500) as the official direction input and KODEX inverse (114800) as the bearish execution target. It also lists the six U.S. ETFs embedded as KOR context, explicitly marked reference-only.
- Missing prices and unavailable fields are displayed as N/A; no synthetic or stale price is invented.
- ETF universe details are written only through the file logger. Telegram messages and Google Sheets payloads remain unchanged.
- Direction algorithms, scoring, order routing, risk gates, KOR trade-cycle limits, and AUTO state are unchanged.

## Validation

- Added tests for USA six-ETF rows, KOR domestic ETF mapping and reference-only U.S. context, and five-minute per-market log throttling.
- Existing production configuration and live state are not part of this source change.
