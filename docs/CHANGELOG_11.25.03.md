# 11.25.03 — BOS quality and EMA entry/risk hardening

## Direction authority
- Keep the confirmed 5-minute BOS/CHoCH latch as the only direction-changing authority once established.
- EMA angle and EMA reversal candidates cannot flip the latched BOS direction.

## BOS break quality
- Require at least 0.15 ATR break distance and 1.20x relative volume for normal 5-minute BOS/CHoCH candidates.
- Require the next completed 5-minute close to hold the broken level before confirming a normal candidate.
- Allow immediate confirmation only for strong breaks of at least 0.40 ATR with at least 2.00x relative volume.
- If volume data is unavailable, require at least 0.35 ATR and the next completed 5-minute close to hold.
- Suppress repeated missed-cross candidates for the same swing structure after rejection or failed hold.

## EMA entry and risk
- Keep 1-minute EMA20 direction, adaptive angle threshold, two completed-close alignment, and structure-persistence checks active while BOS owns the direction.
- Do not require the 5-minute EMA direction to agree with BOS for entry; the 1-minute EMA must align with BOS.
- Evaluate 1-minute reversal watch and confirmed countertrend risk relative to the latched BOS direction.
- Countertrend EMA risk may request an exit-only sell but cannot authorize an opposite-side buy or change final direction.

## Adaptive EMA threshold
- Calculate ATR% from completed OHLC candles for both 5-minute trend and 1-minute entry contexts.
- Scale the base 2.5° threshold by the square root of current ATR% divided by its trailing median baseline.
- Bound the threshold between 1.5° and 4.5°; use 2.5° until ATR context is ready.

## Defaults
- \`BOS_CHOCH_5M_QUALITY_FILTER_ENABLED = True\`
- \`BOS_CHOCH_5M_ATR_PERIOD = 10\`
- \`BOS_CHOCH_5M_VOLUME_LOOKBACK = 10\`
- \`BOS_CHOCH_5M_MIN_BREAK_ATR = 0.15\`
- \`BOS_CHOCH_5M_MIN_RELATIVE_VOLUME = 1.20\`
- \`BOS_CHOCH_5M_STRONG_BREAK_ATR = 0.40\`
- \`BOS_CHOCH_5M_STRONG_RELATIVE_VOLUME = 2.00\`
- \`BOS_CHOCH_5M_MISSING_VOLUME_MIN_BREAK_ATR = 0.35\`
- \`EMA_ANGLE_BASE_THRESHOLD_DEG = 2.5\`
- \`EMA_ANGLE_MIN_THRESHOLD_DEG = 1.5\`
- \`EMA_ANGLE_MAX_THRESHOLD_DEG = 4.5\`
- \`EMA_ANGLE_ATR_PERIOD = 14\`
- \`EMA_ANGLE_ATR_BASELINE_BARS = 60\`

## Validation
- Added unit tests for normal/strong BOS quality, weak volume, missing-volume fallback, ATR context, and dynamic threshold bounds.
- Source version: \`VERSION = "11.25.03"\`.
- Runtime broker and Telegram execution are not included in source-level validation.
