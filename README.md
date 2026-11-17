# SnowBall

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Overview

Current source version is **11.17.03** (`VERSION` in `server.py`). EMA5/EMA20 on completed KIS 1-minute candles remains the signal source. Before a new EMA direction is established or reversed, a symmetric 3-vote structure check uses the latest three confirmed 5-minute swing highs (two adjacent HH/LH comparisons) plus the completed close relative to the most recent confirmed swing high or low. A 2-of-3 majority must agree with the EMA candidate when sufficient swing history exists; otherwise the previous direction is retained. KOR and USA use the same rule. The separate 5-minute BOS/CHoCH event observer remains observation-only for trade execution. Automatic pre-open Local AI scheduling is disabled; KOR premarket market-data snapshots continue, while `/ai` remains a manual action. State restoration now independently restores the saved AI status direction without blocking market-direction state recovery. Google Sheets TRADING history follows the 11.14.19 event policy: BOOT/SYSTEM/SESSION/MODE events, confirmed startup and EMA direction notices, structure observations, order requests/status and verified fills are recorded with their actual MARKET_TYPE. Observation-only whipsaw candidates remain separately labeled `EMA520_WHIPSAW_OBS`.

The current production entry point is `server.py`.

### Time-zone policy
All live clock comparisons use aware **KST timestamps**: market sessions, regular-session start, order windows, opening/closing guards, daily resets, scheduled monitors, forming-bar cutoffs, archive timestamps, and all Google Sheets decision timestamps are normalized to KST before any comparison. This keeps the same local-market logic for the KRX and U.S. trading-day boundaries while preserving the NY exchange-date metadata used for source-bar conversion.

Manual `/sw` sell routing uses the existing centralized USA Bid1/Last fallback (without forcing a stale Last trade as a limit price). A direction switch proceeds to the opposite BUY only after KIS order verification and a refreshed balance check have passed.

## Supported Markets

| Market | Bullish / Leveraged | Bearish / Inverse |
|---|---|---|
| KOR | KODEX 200 (`069500`) | KODEX Inverse 2X (`114800`) |
| USA | SOXL | SOXS |

## News sentiment policy — Version 11.10.02

SNOWBALL SLM has been removed from runtime, startup threads, Telegram reporting, `/ai` scoring, and Naver cross-direction gating. Naver publication metadata and raw briefing text may remain for research or reintroduction, but the live production path is no longer coupled to the old SLM direction engine.

## Current Trading Engine — Version 11.10.13

### EMA5/EMA20 Primary Direction + 5-minute BOS/CHoCH Management

The production direction authority is EMA5/EMA20 calculated from completed KIS 1-minute candles for both KOR and USA. A confirmed EMA direction controls the final BULLISH/BEARISH direction and the live entry path. The 5-minute BOS/CHoCH structure is retained as a separate structural observer and never becomes the execution authority. Telegram status text now explicitly distinguishes an unconfirmed 5-minute structure from the final 1-minute EMA direction.

- **Direction authority:** `EMA520_CROSS_1M` owns `TREND_DIRECTION`, `FINAL_SIGNAL_DIRECTION`, and the direction shown in Telegram and Google Sheets.
- **Common KIS data source:** the main loop passes the same KIS 1-minute instrument bars into both EMA calculation and the 5-minute BOS/CHoCH management observer. The 5-minute structure is built from completed bars and logged as context, not as the final entry decision.
- **BOS/CHoCH management only:** `SWING_BOS_5M` remains an internal structural observer. It cannot override EMA direction, set final direction, become the Google Sheets `MARKET_TYPE` engine label, or submit its own order.
- **BOS/CHoCH observation only:** each fresh completed 5-minute event stores the EMA520 direction at event time and is labeled aligned or countertrend. Opposite-direction structure events are reported for observation; they cannot veto/reverse EMA direction, independently create BUY/SELL orders, or liquidate positions.
- **Readable QUANT diagnostics:** direction, reason, EMA520 direction, 5-minute BOS direction, their relationship, and structure details are logged on separate labeled lines. This formatting is confined to the QUANT diagnostic log; the shared trade-alert `REASON` remains compact. The 5-minute direction is not mislabeled as a second EMA candidate.
- **Observation-only whipsaw label:** when a whipsaw candidate is blocked by the EMA reversal guard, the runtime may label the Google Sheets `MARKET_TYPE` as `EMA520_WHIPSAW_OBS` to distinguish it from the active execution engine without creating an order path.
- **No duplicate entry:** repeated EMA direction or a carried BOS state does not create another initial entry. Existing re-entry lock, EMA whipsaw guard, and completed-bar confirmation remain in force.
- **Execution safety:** `/auto`, session cutoffs, observation mode, preflight, position checks, macro/NQ guards, rapid-move protection, stop-loss/cooldown, order-fill verification, and market-close liquidation remain enforced regardless of a structural observer output.

### Google Sheets TRADING history

The TRADING tab records two distinct kinds of history: verified BUY/SELL fills and confirmed EMA direction decisions. EMA decisions are written from `[BUY SIGNAL]` and `[매매]` messages and use `EMA520_CROSS_1M` as the `MARKET_TYPE` label. A decision signal is not proof of an order or fill; execution rows remain separate. BOS/CHoCH observation notices, raw order requests, pending/failure notices, and general system messages remain excluded.

## Current Version

**11.17.02**
