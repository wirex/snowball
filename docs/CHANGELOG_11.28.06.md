# 11.28.06 — KOR overnight futures and pre-open context

## Purpose

Use the information available before the Korean cash market opens as additional context for the regular-session KODEX 200 / KODEX Inverse strategy. Pre-open data never creates a trade by itself.

## Pre-open data schedule (KST)

- **08:00:** read the latest completed KOSPI 200 futures night-session close (KRX CM session), compared with the previous regular settlement.
- **08:45–08:59:** collect the live KOSPI 200 futures F-session quote. Sample about every 45 seconds and calculate 5-minute / 10-minute movement only after sufficient samples exist.
- **08:59:** capture the KODEX 200 (069500) indicative auction price against its prior close.

The futures contract is selected dynamically from quarterly expiry months using the second-Thursday expiry rule. Failed night-contract lookups are throttled and retried rather than repeatedly calling KIS on every worker loop. Friday's 18:00–Saturday 06:00 night session remains valid because KRX applies night-session holidays based on the session start date.

## How the context affects entries

- The completed 1-minute source bars are still aggregated into completed 3-minute structure, BOS and VWAP during the regular session only.
- A bearish KODEX 200 pre-open gap or bearish K200F context blocks a countertrend KODEX 200 long until the first 10-minute opening high is reclaimed.
- A bullish KODEX 200 pre-open gap or bullish K200F context blocks a countertrend inverse entry until the first 10-minute opening low is broken.
- 5-minute futures momentum takes priority when it is material; otherwise 10-minute momentum, the current F-session percentage, or the prior night-session percentage is used in that order.
- Conflicting or missing context is retained as context/diagnostic data. No synthetic 1-minute/3-minute bars are generated before 09:00.

## Order safety

KOR new orders remain restricted to **09:00–15:30 KST** and still require the existing /auto on, order-safety, balance, and risk-management checks. Futures and indicative auction prices are confirmation inputs only; there are no futures-only entries and no futures-vs-ETF divergence alert path restored in this release.

## Files

- server.py: K200F contract discovery, night close / pre-open F quote polling, KODEX 200 auction snapshot, and dual/manual KOR pre-open worker integration.
- kor_session_vwap_strategy.py: futures + auction context classification and countertrend-entry confirmation gates.
- dual_market_routing.py: KOR observation eligibility starts at 08:00; new orders are still gated by the regular-session worker condition.
- Tests: KOR pre-open context classification, opening-range confirmation, routing boundaries, and explicit K200F-context-only source checks.
