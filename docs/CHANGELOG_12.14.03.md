# 12.14.03 — Guard USA STR diagnostics when no pending event exists

## Root cause and fix
- During normal USA STR V1.1 WAIT/INITIALIZING cycles, there may be no pending trade event (pending_event is None).
- The status metadata builder previously dereferenced pending_event.get('reason') unconditionally, raising AttributeError: 'NoneType' object has no attribute 'get' and aborting that Decision Engine tick.
- A null-safe diagnostic helper now uses the event reason when an event exists and otherwise falls back to the STR observation reason.
- The helper is installed into the shared server namespace used by rebound runtime functions.

## Market-data observations
- On the 2026-12-14 Mac Mini logs, the AMS route returned and stored SOXL 1m/5m candles while the secondary BAA route returned normal response codes but no candle rows.
- The BAA empty response was not the cause of the Python exception. The existing AMS/BAA routing and fallback behavior is unchanged.

## Scope and safety
- No STR signal thresholds, completed-bar rules, PROB gates, direction mapping, position adoption, AUTO behavior, KIS orders, or risk settings changed.
- AUTO remains OFF by default.

## Validation
- Added regression coverage for a missing pending event, an empty event, and a populated event.
- GitHub Actions validates the complete PR before merge.
