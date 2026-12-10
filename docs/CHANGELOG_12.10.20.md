# 12.10.20 — Vertex Detection V1

## USA direction algorithm

Replace SOXX Structure Edge V1 with **VERTEX_DETECTION_V1**.

- Use completed SOXX 1-minute candles only.
- Detect a confirmed inverse-pivot high (local high confirmed by the configured right-side completed candle).
- Compare the newly confirmed high with the immediately prior confirmed inverse-pivot high.
- Higher new high: BULLISH. Lower new high: BEARISH. Equal high: keep the previous direction.
- Between confirmed vertices, retain the previous direction.
- Pivot lows, HH/HL and LH/LL paired structures, BOS/CHoCH, and VIXY are excluded from the Vertex direction calculation.

## Startup and state

- On the first run after installing Vertex Detection V1, seed the direction from the latest two historical confirmed inverse-pivot highs; this bootstrap does not replay a trade.
- Persist the last confirmed inverse-pivot high and current direction, including across New York session-date rollover.
- Do not migrate old SOXX Structure Edge V1 HH/HL/LH/LL snapshots into Vertex state.
- On restart, restore the last full Vertex status message when available. Otherwise report WAIT until new completed SOXX data initializes the Vertex baseline.

## Trade events

- On initial bootstrap, restore the direction from recent vertex highs without replaying a historical trade.
- The first newly confirmed vertex can create the first entry for that direction when no accepted/adopted entry exists in the current direction cycle.
- BULLISH: buy SOXL; when reversing from BEARISH, sell held SOXS first and verify flat.
- BEARISH: buy SOXS; when reversing from BULLISH, sell held SOXL first and verify flat.
- Once a direction has entered, later same-direction vertices update the baseline and send observation notices without another BUY.
- Each newly confirmed inverse-pivot high can create one observer-only Telegram notice. Observation notices do not create worksheet trade rows or submit orders.
- Actual trade events continue through the shared BUY/SELL Telegram and TRADING worksheet contract.

## Preserved execution controls

Existing /auto authorization, allowed trading windows and sessions, one-entry-per-directional-cycle guard, pending-order reconciliation, account-position adoption, verified KIS balances, sell-flat-buy sequencing, order verification, flash-crash protection, stop-loss, daily risk limits, and broker execution remain in force. KOR trading is unchanged.

## Source versions

- server.py: VERSION = "12.10.20"
- decision_engine.py: VERSION = "12.10.20"
- forecast_engine.py: VERSION = "12.10.20"
