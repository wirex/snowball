# 12.02.14 — KIS candle routing and timeout recovery

## Changes
- Active USA sessions now request native 5-minute candles with the same session-aware PINC value as 1-minute candles. DAY, PREMARKET, REGULAR, and AFTER use PINC=0; only GAP/CLOSED use PINC=1.
- Existing ETF exchange-route mappings are preserved until actual KIS account responses confirm route support.
- Added one bounded retry for read-only KOR domestic minute-chart requests after network timeouts. The request timeout is 8 seconds; non-timeout errors are not retried and the final timeout remains a failed data fetch.
- Preserved KIS msg1 / msg_cd details when the API reports success but returns no minute candles.

## Tests
- Active-session 5-minute and 1-minute requests use the same PINC=0.
- Active-session PINC diagnostics reflect the actual requested parameter.
- Timeout retry occurs once; HTTP/permission errors do not retry.

## Validation boundary
Unit tests do not establish live KIS account availability. UUP and VIXY real-time minute support, along with all six USA ETF inputs, must still be verified against the user's KIS account and current session.
