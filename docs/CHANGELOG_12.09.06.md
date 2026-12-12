# 12.09.06 — SOXX/VIXY swing-structure trading

## USA entry timing

- The automatic USA trade-timing path reads only the actual completed 1-minute KIS candles and current quote context for SOXX and VIXY.
- SOXL/BULLISH entry requires SOXX to confirm a higher high (HH), then a higher low (HL), and for the current price to break above that HH with a 0.03% buffer. VIXY must independently confirm a lower-high/lower-low (LH/LL) structure as the inverse volatility confirmation.
- SOXS/BEARISH entry requires SOXX to confirm a lower low (LL), then a lower high (LH), and for the current price to break below that LL with a 0.03% buffer. VIXY must independently confirm a higher-high/higher-low (HH/HL) structure.
- Entry still requires two distinct 1-minute observations through the existing Decision Engine confirmation path.

## Early exits

- A bullish SOXL holding requests an early exit when SOXX breaks below its confirmed HL support (0.03% buffer) or VIXY breaks above its confirmed HH; it does not wait for a new completed 5-minute LL.
- A bearish SOXS holding requests an early exit when SOXX reclaims its confirmed LH resistance or VIXY breaks below its confirmed LL.
- A simultaneous opposite SOXX/VIXY swing setup also requests exit. If the opposite entry setup is confirmed, the existing sell-flat-buy reconciliation path is used.

## Inputs and preserved controls

- QQQ, USO, IEF, and UUP remain in their existing data collection and six-ETF score/log rows. The score model and weights are unchanged, but the six-ETF score no longer selects USA BUY/SELL direction.
- Existing 5-minute BOS/CHoCH observations remain in file logs only; they do not publish independent Telegram alerts or create orders.
- KOR strategy behavior is unchanged.
- Existing AUTO, order-window, session, daily-trade, risk, manual-position, pending-order, KIS balance verification, broker execution, and stop-loss protections remain in force.
- Missing, stale, or time-misaligned SOXX/VIXY candle inputs fail closed and reset consecutive entry confirmation.

## Regression coverage

- SOXX HH→HL breakout with VIXY LH/LL confirmation.
- SOXX LL→LH breakdown with VIXY HH/HL confirmation.
- Waiting before the SOXX breakout level is crossed.
- Early exits on HL/LH structure-line breaks before a new opposite 5-minute pivot confirms.
- File-log-only BOS/CHoCH diagnostics.

Source versions: `server.py`, `decision_engine.py`, and `forecast_engine.py` declare `VERSION = "12.09.06"`.
