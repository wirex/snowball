# SnowBall 12.22.03

## USA SOXL LL rebound bullish trigger

- Keep the existing completed-3-minute-candle pivot breakout rules: BULLISH at +0.4% from the latest confirmed pivot high and BEARISH at -0.7% from that pivot high.
- Add a second BULLISH path when the latest confirmed pivot low is a lower low (LL) than the preceding confirmed pivot low.
- Confirm each pivot low with the existing five-candle structure (two candles left and two candles right), using completed 3-minute candles only.
- After the LL is confirmed, emit BULLISH when a completed 3-minute candle closes at least +0.7% above the LL price.
- Suppress duplicate LL-rebound events for the same pivot-low timestamp. Preserve all AUTO, order, account, position, session, and risk safeguards.
- KOR behavior remains unchanged (WAIT until a KOR strategy is explicitly implemented).
