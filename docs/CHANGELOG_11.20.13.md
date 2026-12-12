# SnowBall 11.20.13 — session-specific EMA direction

## Direction settings

The active session selects exactly one EMA period and one candle interval:

| Market | Session | EMA | Candle interval |
|---|---|---:|---:|
| KOR | Regular | EMA20 | 1 minute |
| USA | Regular | EMA20 | 1 minute |
| USA | After-market | EMA20 | 3 minutes |
| USA | DAY market | EMA20 | 5 minutes |
| USA | Premarket | EMA30 | 3 minutes |

There is no cross-timeframe confirmation. In particular, the DAY market's 5-minute EMA20 is the primary indicator for that session only; it does not confirm another timeframe.

## Direction rule

- BULLISH: completed active-session EMA angle > +3°.
- BEARISH: completed active-session EMA angle < -3°.
- NEUTRAL: -3° through +3°, or insufficient completed candles.

The normalized slope angle uses the configured completed-candle lookback (default 3 bars). A forming candle is excluded.

## Session data isolation and warm-up

- Resample only exact consecutive completed 1-minute observations into the session's configured 1/3/5-minute candles.
- Filter USA history to the active session type. PRE, REGULAR, DAY, and AFTER candles are never mixed.
- Prior completed dates of the same session type may seed EMA warm-up. KOR regular-session history remains restricted to the current KOR session date.
- DAY history is converted from the New York source clock to KST, then filtered by the DAY KST time window, including prior DAY dates for warm-up.

## Output and protection

- Normal direction messages contain only BULLISH, BEARISH, or NEUTRAL.
- The Google Sheets direction algorithm name reflects the active EMA configuration: EMA20_1M, EMA20_3M, EMA20_5M, or EMA30_3M.
- BOS/CHoCH do not select or confirm direction and are excluded from normal direction output. Any independent risk-only exit path remains one-way and cannot buy the opposite ETF.
- Verified sell-before-buy switching, order/fill/balance verification, AUTO and session gates, whipsaw cooldowns, manual-position protection, stop-loss, retries, and market-close safeguards remain independent.

## Version

- `server.py`: `VERSION = "11.20.13"`
