# SnowBall 11.18.02 — Market-aware operational Telegram colors

## Telegram header color contract

- Directional alerts keep the existing rule: first circle = current confirmed market direction.
- [USA] / [KOR] [SESSION] lifecycle notices now use the market's current direction for the first circle when known:
  - 🟢 BULLISH
  - 🔴 BEARISH
  - 🟡 NEUTRAL
  - 🔵 only when the market direction is unknown
- SESSION lifecycle notices retain ⚪ as the second marker, e.g. `🔴 ⚪ [USA] [SESSION] START`.
- [USA 정규장 통계], [당일 누적 실현수익률], and [당일 가상매매 집계] use the same market-aware first marker and retain the report decoration, e.g. `🟢 📊 [USA 정규장 통계]`.
- Combined messages normalize every matching SESSION / report heading, not only the first line.

## Validation

- Regression tests cover BULLISH, BEARISH, NEUTRAL, and unknown-direction fallbacks for SESSION and statistics headers.
- No trading signals, thresholds, entry / exit logic, order handling, or risk controls were changed.

## Version

- `server.py`: `VERSION = "11.18.02"`
- README current source version aligned to 11.18.02.
