# Version 11.19.08 — Ordered 30-bar BOS final direction

## Direction rules

- The final KOR/USA direction no longer changes merely because the last two pivot highs and lows are labelled HH/HL or LH/LL.
- BULLISH requires an ordered sequence inside the 30 completed 1-minute-bar window: prior swing low, intervening swing-high resistance, later confirmed Higher Low, then a completed 1-minute close above that resistance.
- BEARISH requires the inverse: prior swing high, intervening swing-low support, later confirmed Lower High, then a completed 1-minute close below that support.
- Every pivot requires two completed bars to its right. A wick touch without a completed close beyond the level is not BOS.
- The latest ordered setup is active. Only the completed bar that crosses from the unbroken side to beyond the BOS level confirms the event; a previously missed break is not retroactively applied. Until a fresh BOS close occurs, the saved direction is held; with no saved direction the engine remains NEUTRAL.
- The 20-bar watcher remains observation-only; 180-bar EMA context, EMA5/EMA20 diagnostics, and 5-minute CHoCH/BOS risk management remain separate.

## Implementation

- The 1-minute final-direction function now receives completed closes as well as highs/lows.
- Swing relationship tolerance is 0.10%; the close-break buffer is 0.03%.
- Telegram and log evidence show the setup pivot, prior pivot, BOS line, previous close, and confirming close.
- Opposite direction changes occur on the confirming BOS close rather than waiting for two additional reversal-count bars.
- Added regression tests for bullish BOS, bearish BOS, wick-only rejection, opposite-direction switching, and the 30-bar warmup threshold.

## Version

- `server.py`: `VERSION = "11.19.08"`
- README current source version: `11.19.08`
