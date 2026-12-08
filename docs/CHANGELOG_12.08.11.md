# SnowBall 12.08.11 — Reliable startup direction notifications

## Problem
After a restart, the startup direction notification waited silently for a READY/PARTIAL BULLISH or BEARISH sample. A NEUTRAL/DATA_WAIT result, or a PARTIAL directional result with less than 60% consensus, left the startup notice pending without telling the user why no direction alert had appeared.

## Changes
- Send one immediate, market-specific Telegram notice that current direction is being checked for each selected market at restart.
- Keep the actual-direction notice pending after the wait message; the first fresh evaluated BULLISH/BEARISH sample sends a second, separate status message.
- Allow a directional PARTIAL result below 60% consensus to appear as an informational startup snapshot. The message clearly retains its PARTIAL status and consensus value.
- Never convert NEUTRAL or missing data into BULLISH/BEARISH. Until a directional result exists, report direction as waiting rather than showing a NEUTRAL alert.
- Preserve independent KOR/USA selection and per-market one-time delivery.

## Safety
- This is a Telegram status-only change.
- Decision scores, direction thresholds, two-sample reversal confirmation, five-minute timing confirmation, order routing, AUTO/MANUAL controls, and risk gates are unchanged.

## Validation
- Add regression coverage for immediate wait notices, no duplicate wait notices, no NEUTRAL label, first valid direction delivery, and low-consensus PARTIAL delivery.
- Source version declarations are synchronized at `12.08.11`.
