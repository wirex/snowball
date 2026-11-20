# SnowBall 11.20.25 — USA REGULAR EMA continues from PREMARKET

## Changed

- USA REGULAR EMA20 now uses completed PREMARKET 1-minute candles from the same New York trading date as its EMA warm-up history.
- As REGULAR completed 1-minute candles arrive, they continue the same EMA series without resetting at 09:30 ET.
- The five-candle EMA slope may span the PREMARKET-to-REGULAR boundary, so the live angle is calculated from actual completed candles instead of reusing the prior session's cached display angle.
- The REGULAR source window is restricted to the same New York date and 04:00–16:00 ET, preventing prior-day or AFTER-market candles from leaking into the calculation.
- Other USA session history filters and KOR direction calculations are unchanged.
- The ±2.5° direction thresholds remain unchanged.

## Safety

- Only completed 1-minute candles are used.
- A cached prior-session angle remains display-only and never determines direction.
- No entry, exit, position-switching, stop-loss, whipsaw, or risk-limit rules are changed.

## Version

- `server.py`: `VERSION = "11.20.25"`
