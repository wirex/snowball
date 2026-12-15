# 12.15.08 — Fix TRADING decision formatter binding

## Fix
- Export `_sheet_direction_decision_value` from `install_telegram_notification_runtime`.
- The asynchronous TRADING sheet writer is rebound into the shared server namespace; its helper must be exported into the same namespace.
- This resolves `NameError: name '_sheet_direction_decision_value' is not defined` during official direction-row writes.

## Regression coverage
- Verify the helper is included in the runtime installer exports.
- Verify BULLISH → BUY, BEARISH → SELL, WAIT/NEUTRAL → WAIT and non-direction rows remain blank.

## Unchanged
- The 12.15.07 canonical Telegram/TRADING shared-message publication remains intact.
- No direction weights, scoring thresholds, AUTO, session, broker, order, or risk behavior changes.

## Version
- Source version declarations: `12.15.08`.
