# SnowBall 12.05.14 — Decision Engine confirmation progress display

## Changes
- Show the active two-sample BULLISH/BEARISH confirmation progress in the detailed Decision Engine status.
- Include the saved/current confirmation stage in the post-restart Telegram direction notice.
- Include an explicit `BULLISH 2/2` or `BEARISH 2/2` line in the confirmed market-timing Telegram alert.
- Distinguish first entry confirmation, reversal confirmation, post-exit re-entry confirmation, an already-held matching position, and pending balance/order reconciliation.
- The progress display previews the new distinct completed sample because status publishing occurs immediately before order evaluation.
- This is display-only: no confirmation thresholds, signals, order sizing, session windows, AUTO state, or risk guards are changed.

## Validation
- Add tests for persisted 1/2 progress, the next distinct sample becoming 2/2, direction resets, low-confidence PARTIAL samples, existing holdings, and reversal labels.
- Align code version to `12.05.14` in `server.py`, `decision_engine.py`, and `forecast_engine.py`.
