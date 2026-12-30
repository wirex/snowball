# 12.30.01 — Per-ETF three-minute price-change details

## USA ETF Universe Telegram / TRADING display
- Show each ETF's current price and percentage change versus its previous regular-session close.
- Add `직전대비` for the same ETF's price change versus its immediately preceding completed three-minute sample.
- Track SOXX, VIXY, QQQ, USO, IEF, and UUP independently; do not use the six-ETF weighted aggregate score as the price comparator.
- Use 🟢 for positive price movement, 🔴 for negative movement, 🟡 for no change, and ⚪ when a valid comparison is unavailable.
- Omit the score column from the compact USA DIRECTION Telegram detail. Keep score, weight, freshness, age, and exclusion reasons in file diagnostics.
- Refresh each symbol's current-bucket sample with its latest valid quote on repeated calls, while keeping the preceding bucket's comparison price fixed. Missing symbols can be filled later in the bucket without disturbing other symbols.
- Exclude stale quotes and reset the comparison baseline after a gap greater than four minutes.

## Trading safety
- Display-only diagnostic change. The official USA direction remains completed SOXL 3-minute EMA12/EMA26 plus same-direction completed 3-minute BOS.
- ETF Universe remains reference-only and does not gate, reverse, delay, or alter official direction, BUY/SELL decisions, order execution, AUTO, sessions, positions, or risk controls.
- KOR output and scoring are unchanged.

## Version
- Keep the runtime version declarations aligned to `12.30.01`.
