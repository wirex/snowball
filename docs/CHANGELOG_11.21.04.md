# SnowBall 11.21.04 — hybrid EMA20 trend and entry timing

## Changed

- Keep the final BULLISH/BEARISH/NEUTRAL direction exclusively on completed 5-minute EMA20 candles.
- Keep the existing 5-minute EMA20 period, five-bar angle lookback, +/-2.5-degree band, and two-distinct-completed-5-minute-bar direction confirmation.
- Add a separate EMA20 calculated from completed 1-minute candles from the same session-filtered KIS source.
- Use the 1-minute EMA20 angle (five-bar lookback, +/-2.5 degrees) only to grade entry timing; require the last six 1-minute timestamps to be consecutive before trusting that angle.
- Grade entry quality using EARLY / CONFIRMED / WHIPSAW_RISK / WAIT, the 1-minute angle and last two 1-minute EMA20 closes, and HL/LH or aligned breakout support from the 5-minute BOS observer.
- Permit a new entry only when the 1-minute EMA20 setup is CONFIRMED and aligned with the published 5-minute direction.
- Publish the canonical Google Sheets direction algorithm as `EMA20_5M_1M_HYBRID`.
- Disable the legacy KOR early-entry direction override while SESSION_EMA is active, so it cannot select a side different from the confirmed 5-minute trend.
- Keep the 5-minute direction state, pending confirmation, session warm-up, USA PREMARKET→REGULAR continuation, and display memory separate from 1-minute entry timing.

## Unchanged

- 1-minute EMA20 cannot change the final direction or select the opposite ETF.
- Existing-position switching, sell-fill and balance verification, manual-position protection, exit-only BOS risk handling, hard/soft stop-loss, daily limits, whipsaw cooldowns, AUTO/session gates, and order retry safeguards remain in place.
- The 5-minute direction confirmation remains based on two distinct completed 5-minute candles. Reprocessing the same candle cannot increase the confirmation count.

## Version

- `server.py`: `VERSION = "11.21.04"`
