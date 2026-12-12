# SnowBall 12.01.24 — Yahoo Finance NQ primary

## Changes
- Set Yahoo Finance `NQ=F` as the primary source for Nasdaq futures in the USA Decision Engine.
- Remove the active KIS CME futures request from the USA market snapshot collector to prevent repeated `EGW00550` account-permission failures.
- Do not substitute an EUREX futures contract for the CME NQ series.
- Keep KIS collection and provider fallbacks for SOXX, USO, VIXY, and IEF unchanged.
- Synchronize source versions in `server.py`, `decision_engine.py`, and README to `12.01.24`.

## Preserved
- USA Decision Engine factor weights, thresholds, and score calculation.
- USO off-session 24-hour freshness and regular-session 180-second gate from 12.01.23.
- Order submission, position tracking, pending-order reconciliation, exits, and risk controls.

## Regression coverage
- Confirm the USA KIS simple snapshot does not invoke the CME futures collector and leaves NQ for Yahoo Finance.
