# 11.12.02 — Adaptive USA FAST reversal and KIS AFTER base close at 07:00 KST

## Adaptive FAST reversal
- USA opposite-direction EMA FAST candidates are scored from completed 1m bars using 1m/3m impulse normalized by ATR(14), relative volume versus the prior 20 completed bars, prior-five-bar high/low breakout, EMA20 short/long slopes, EMA5/EMA10 alignment, and recent confirmed flips.
- FAST is allowed only when statistics are ready, the score meets the configured threshold, directional impulse and EMA20 short slope agree, RVOL is at least 1.5x, the prior five-bar boundary is broken, and no confirmed flip occurred in the recent chop window.
- Moderate candidates require three completed 1m bars. Weak, missing-data, or recent-whipsaw cases are logged as FAST_BLOCKED and require three completed bars.
- Recent confirmed direction-flip bar keys are retained in the session state and used only as an anti-whipsaw statistic.
- KOR FAST behavior, BOS/CHoCH ordering, order sizing, strategy-position restrictions, stop-loss and liquidation retry logic are unchanged.

## USA aftermarket hours
- Base KIS AFTER now ends at KST 07:00 without an extension request: NY 18:00 in DST / NY 17:00 in standard time.
- The non-trading GAP is now KST 07:00~10:00.
- USA DAY hours remain unchanged at KST 10:00~17:00 DST / 10:00~18:00 standard time.
- The 07:00~09:00 extended AFTER request window is not enabled.

## Tests
- Added adaptive FAST scoring, recent-flip block, missing-data fail-closed, moderate/weak candidate, bullish symmetry tests.
- Added DST/standard-time tests proving the base AFTER close maps to 07:00 KST.
