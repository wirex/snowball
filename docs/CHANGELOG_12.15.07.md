# 12.15.07 — One official direction message for Telegram and TRADING

## Changes
- Publish one canonical status message for each official KOR/USA direction or evaluation-state transition.
- Send the exact same message payload to Telegram and the existing TRADING worksheet SUMMARY column.
- Include an explicit direction action in the message: BULLISH → BUY, BEARISH → SELL, WAIT/NEUTRAL → WAIT.
- Preserve USA bearish status messages that mention SOXS; the inverse-ETF filter continues to apply to actual inverse trade alerts.
- Use a cached canonical message and independent per-destination delivery signatures so retries do not silently create different Telegram and worksheet content.
- Keep detailed USA exchange-route diagnostics in the file log; keep the shared Telegram/SUMMARY payload compact.

## Unchanged
- USA official direction remains `USA_ETF_SCORE_V1`; KOR remains `VERTEX_DETECTION_V3`.
- ETF weights, trend/momentum blend, score thresholds, direction calculation, entry confirmation, AUTO defaults, KIS order routing, session rules, and risk gates are unchanged.
- Worksheet A:O layout and broker order/fill audit paths are unchanged.

## Version
- Source version declarations: `12.15.07`.
