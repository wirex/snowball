# 12.09.25 — One-shot restart direction notification

## Problem
When no persisted confirmed direction was available during process startup, SnowBall successfully sent the immediate WAIT notice but left `_STARTUP_DIRECTION_NOTICE_PENDING` armed. The first later READY SOXX structure sample was therefore mislabeled and resent as a delayed `[STARTUP DIRECTION]` notice.

## Fix
- A successful startup WAIT Telegram delivery now consumes the market's one-shot startup-notice latch.
- Failed Telegram delivery keeps the pending latch available for retry.
- A later READY direction can no longer be sent as a delayed restart notice.
- Add a regression test that sends the startup WAIT notice, then submits a later READY/BEARISH SOXX result and verifies no second startup notice is sent.

## Scope
Notification lifecycle only. Direction scoring, SOXX HH/HL and LH/LL analysis, BOS/entry confirmation, trading signals, order execution, session windows, AUTO state, and risk controls are unchanged.

## Version
All runtime version constants are aligned at `12.09.25`.
