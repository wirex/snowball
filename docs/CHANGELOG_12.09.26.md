# 12.09.26 — SOXX pivot-order diagnostics

## Problem
The USA decision log could show an LH/LL shape while the official direction remained WAIT, without exposing the pivot chronology that prevented the setup from being confirmed.

## Fix
- Include the last two confirmed high and low pivots in the SOXX strategy diagnostic, with candle index, KST time, and price.
- Print the required sequence check explicitly: `PH < LL < LH` for bearish structure and `PL < HH < HL` for bullish structure.
- Print whether the corresponding BOS is triggered, waiting, or blocked because the pivot order is not confirmed.
- Include this diagnostic in the existing `[TRADE STRATEGY]` runtime log.
- Add regression coverage for an LH/LL shape whose latest LL occurs after its latest LH, and for a confirmed bearish sequence.

## Scope
Diagnostics only. Direction, entry, exit, BOS, confirmation-count, ETF mapping, and order-execution rules are unchanged. VIXY remains optional diagnostic context and does not gate SOXX direction or trading.

## Version
Runtime version constants are aligned at `12.09.26`.
