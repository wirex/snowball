# SnowBall 11.18.04 — Remove external futures filters and manual /ai

## Removed external futures and macro filters

- Removed NQ futures (`NQ=F`) lookup and the USA SOXL bullish-entry risk block that depended on NQ.
- Removed the Treasury-note futures / WTI crude macro-stall filter (`ZN=F` / `CL=F`) and its new-entry blocks.
- Removed the periodic NQ and macro risk monitors, their cached states, and the NQ/macro-only fields from EMA candidate diagnostics.
- Removed the old NQ-plus-semiconductor breadth observer.
- Removed auxiliary Yahoo market-data quote/history helpers and KOR premarket snapshot collection.
- KOSPI200 futures were already removed in 11.18.03; this release also removes the remaining optional KOSPI spot and USD/KRW data lookups from switch auditing.

## Removed manual Local AI

- Removed the Telegram `/ai` command and help entries.
- Removed manual Local AI assessment, Naver briefing processing, AI-only Yahoo indicator builders, AI trade-review persistence, and the display-only USA macro-context monitor.
- Removed obsolete KOR timing / Local AI quota / premarket-AI configuration and state.
- Removed the unused premarket signal / strength / hold fields and non-consumed Local-AI retry snapshots; the session-time helper now only manages holiday notices and once-per-session notification resets.
- Renamed the premarket cleanup marker to session-notice reset state and retained only its deduplication role.

## Preserved

- KOR and USA direction / entry engine based on completed KIS ETF bars and EMA5/EMA20.
- 5-minute BOS/CHoCH structure observation and strategy-position management.
- Quant entry filters, direction-switch sell-first behavior, KIS order verification and refreshed-balance checks.
- AUTO/session controls, manual-protected positions, hard / soft stops, loss limits, failed-exit handling, and market-close liquidation.
- KOR switch post-observation tracking and Samsung Electronics pre-open gap reference.

## Validation

- Added regression tests that assert futures symbols / gates and the manual `/ai` path are absent.
- Added checks that the primary EMA, BOS, order-execution, and stop-loss paths remain present.
- Source version verified directly in `server.py`: `VERSION = "11.18.04"`.
- Static source review completed. Python runtime tests / GitHub Actions success are not claimed.

## Version

- `server.py`: `VERSION = "11.18.04"`
- README current source version aligned to 11.18.04.
