# 11.24.13 — Restore USA entry-ready [매매] Telegram alert

## Cause
- The 11.23.06 hybrid EMA change added a separate 1-minute entry-alignment/persistence gate while preserving the 5-minute direction as the published primary trend.
- The Telegram `[매매]` path still required a new direction event/flip. Therefore, when the direction was already BULLISH/BEARISH and the entry filter later changed from WAIT to CONFIRMED, the USA path could authorize an entry without generating a new `[매매]` notice.
- Observation mode was correctly preventing live orders, but it was not the intended reason for omitting the signal notice.

## Changes
- Add a one-shot, per-USA-session actionable-entry latch.
- Send a USA `[매매]` notice when the same-direction entry filter first becomes ready, even with no additional 5-minute direction flip.
- Allow that release event to enter the existing order-decision path; observation mode still blocks actual orders.
- Show `진입 판정: CONFIRMED` in the `[매매]` message when persistence gating is enabled.
- Make observation-mode status explicit: `관망모드(자동매매 OFF) — 신호만 알림, 실제 주문 미실행`.
- Mark the one-shot latch only after Telegram delivery succeeds, allowing a retry after delivery failure.
- Existing direction authority, EMA thresholds, entry filter, observation-mode order blocking, and risk protections are unchanged.

## Version
- `server.py`: `VERSION = "11.24.13"`
- `README.md`: current version aligned to `11.24.13`
