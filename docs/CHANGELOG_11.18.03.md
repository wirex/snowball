# SnowBall 11.18.03 — Remove K200F futures dependency

## Removed

- Removed KIS KOSPI200 futures contract discovery, day / overnight quote API, quote cache, and live futures-history collection.
- Removed K200F from the KOR premarket snapshot collector. The recurring `[K200F_CODE]`, `[K200F_PREV_DAILY]`, and `[K200F_CM_LAST]` API / log sequence will no longer run.
- Removed the KOR futures-versus-KODEX divergence monitor and its informational Telegram warnings.
- Removed K200F-only fields from SWITCH_CONTEXT audit and removed K200F from the manual `/ai` KOR context and scoring.
- Removed obsolete K200F timing thresholds and the divergence monitor's settings / state.

## Unchanged

- The main KOR / USA trading decision path, traded ETF price bars, direction calculations, entry / exit rules, order verification, and risk controls are unchanged.
- KOR continues to analyze its actual KODEX 200 / inverse trading instruments. K200F is no longer fetched or consulted.
- Independent KOR post-switch outcome observation remains enabled.
- KOSPI200 spot and USD/KRW may still appear as optional context in switch-audit records; neither is a K200F futures feed or an order input.

## Validation

- Added static regression tests to prevent the K200F quote API, cache, futures-divergence monitor, premarket payload, and manual-AI input from returning.
- Source version verified directly from `server.py`: `VERSION = "11.18.03"`.
- The source was statically inspected after edits. Local runtime tests / GitHub Actions success are not claimed.

## Version

- `server.py`: `VERSION = "11.18.03"`
- README current source version aligned to 11.18.03.
