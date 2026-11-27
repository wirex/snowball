# 11.27.20 — Standardize Telegram purpose and category headers

## Changes
- Group market-aware Telegram notifications under three purpose groups: `TRADE`, `INVEST`, and `MONITOR`.
- Add six detailed category labels: `당일매매`, `장기 분할매수 감시`, `단기 수급 감시`, `추세·급변동 경고`, `계좌·보유종목 보호`, and `시장 브리핑`.
- Apply the category tags after the existing market-first title and direction-light normalization.
- Classify long-term SOXL/SOXS daily accumulation reports separately from the short-window intraday ACCUMULATION WATCH event.
- Keep existing alert labels and body contents. Unrelated generic command replies and unclassified system messages remain unchanged.
- Keep this change presentation-only: no signal, entry, risk, /auto, order, position, or fill behavior changes.

## Validation
- Add tests for the six category routes, long-term daily split reports, market inference from SOXL/SOXS tickers, idempotence, and generic command-reply exclusion.
- Update source-version assertions and README to match `VERSION = "11.27.20"` in `server.py`.
- Live Telegram delivery is not simulated by the source-level tests.
