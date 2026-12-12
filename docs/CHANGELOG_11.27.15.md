# 11.27.15 — Absolute market-first Telegram titles

## Changes
- Standardized every market-aware Telegram heading so the first visible token is `[USA]` or `[KOR]`, before direction lights, alert icons, and category labels.
- Normalize market suffixes such as `[REVERSAL WATCH — USA]` and `[FLOW WATCH] USA — SOXL` into a leading market tag with no repeated market suffix.
- Promote a standalone `USA` / `KOR` line immediately below a title into the title prefix and remove the redundant market-only line. Keep session labels such as `DAY` as separate metadata.
- Detect a standalone market line before applying the global direction light, preventing a dual-market notification from inheriting the other market's current direction.
- Keep bullet/body lines unchanged, including explanatory references to USA/KOR.
- Bump `server.py` source version to `VERSION = "11.27.15"`.

## Regression coverage
- Added checks for REVERSAL WATCH suffix normalization, standalone market-line promotion, title idempotence, market inference for legacy trade-alert messages, and the absolute-prefix layout for KOR/USA headings.
- Updated source-version assertions and README current-version text.

## Validation
- Verified directly in `server.py`: `VERSION = "11.27.15"`.
- Source and regression tests were committed to `main`.
- The Python test suite and live Telegram delivery were not executed in this editing session.
