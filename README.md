# SnowBall

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Overview

Current source version is **11.19.02** (the `VERSION` variable in `server.py`). KOR and USA select their final direction from the latest two confirmed swing highs and lows found within the last 20 completed KIS 1-minute bars. Higher highs plus higher lows (HH+HL) select BULLISH; lower highs plus lower lows (LH+LL) select BEARISH. Mixed structure keeps the saved direction, or stays NEUTRAL when no direction exists. A later reversal must persist across two distinct completed bars. EMA5/EMA20 is retained as short-term diagnostic context and cannot independently change the selected ETF. The verified single-position executor still sells the old strategy-managed holding first, verifies KIS fills and a fresh zero balance, then buys the target ETF. The 180-bar primary trend is diagnostic context only. A 5-minute CHoCH remains an early warning; a fresh, latest, confirmed countertrend BOS remains a risk-only exit and never buys the opposite ETF. Manual-position protection, daily risk limits, stop protection, session controls, and the independent two-calendar-day engine-state reset remain in place. Yahoo-based market-context polling, futures inputs, Local AI analysis, and `/ai` have been removed.

The current production entry point is `server.py`.

### Market-state retention policy
KOR and USA maintain separate engine-reset dates. The confirmed 20-bar swing-structure direction and saved 5-minute structure context carry across the intermediate market date; the full signal/EMA/structure engine reset occurs only after **two calendar dates** have elapsed for that market. Daily risk counters, daily equity baselines, market-close flags and scheduled liquidation remain on their existing daily cadence. Telegram `/reset kor` and `/reset usa` remain immediate manual resets.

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

## Current Trading Engine — Version 11.19.02

### 20-bar Swing High/Low Direction + 5-minute BOS/CHoCH Risk Management

The final KOR/USA direction is selected from the last 20 completed KIS 1-minute bars. The engine confirms local swing pivots only after two completed bars have closed to their right, then compares the latest two swing highs and the latest two swing lows. HH+HL selects BULLISH; LH+LL selects BEARISH. If the two relationships disagree or are equal, the structure is mixed: an existing direction is held, while a market with no established side stays NEUTRAL. At startup or first migration, the latest clear 20-bar structure establishes the initial side. After initialization, an opposite structure must remain present on two distinct completed 1-minute bars before the final direction changes. This prevents isolated EMA crosses and one-bar structure noise from repeatedly switching the ETF.

When a confirmed 20-bar direction changes, the shared single-position executor sells the old strategy-managed ETF first, verifies the KIS order/fills and a fresh zero balance, and only then buys the target ETF. The 180-bar primary trend and 60-bar price/EMA context remain diagnostic only. EMA5/EMA20 values, crosses, pending candidates, and adaptive FAST metrics remain available for short-term diagnostics but cannot independently change the selected ETF. The 5-minute three-vote result remains observation-only. CHoCH is an early warning; a fresh, latest, confirmed countertrend BOS can request risk-only liquidation, but it never selects or buys the opposite ETF.

- **Final direction and ETF selection:** confirmed 20-bar swing highs/lows own `TREND_DIRECTION`, `FINAL_SIGNAL_DIRECTION`, Telegram direction, and SOXL/SOXS (or KOR LEV/INV) selection. The completed-bar event is persisted with source `SWING20_STRUCTURE_20`.
- **Bullish structure:** the latest confirmed swing high is higher than the previous confirmed swing high (HH), and the latest confirmed swing low is higher than the previous confirmed swing low (HL). Both conditions are required.
- **Bearish structure:** the latest confirmed swing high is lower than the previous confirmed swing high (LH), and the latest confirmed swing low is lower than the previous confirmed swing low (LL). Both conditions are required.
- **Mixed or incomplete structure:** equal/mixed high-low relationships do not create a new side. The previous saved direction is retained; without a saved direction the result remains NEUTRAL and new entries are not inferred.
- **Pivot confirmation and reversal:** two bars to the right confirm a pivot. The first clear structure initializes the side; later reversals require two distinct completed bars with the opposite HH/HL or LH/LL structure. Repeated polling of the same bar cannot increase the confirmation count.
- **EMA diagnostics only:** EMA5/EMA20 crosses, EMA alignment, and adaptive FAST candidates are diagnostic only; they do not change the final direction, ETF switch, or order path. Raw cross candidates are separately checked against 3–5 distinct completed 1-minute closes and the EMA5 slope. A cross is marked confirmed only when price movement agrees with the cross and the EMA5 slope supports it; a clear countertrend is rejected, and a mixed result expires without confirmation. Repeated polling of the same completed bar never increments the count.
- **180-bar trend context:** the 180-bar EMA20 slope and prior high/low are shown as background context only. They cannot overwrite, delay, or veto the 20-bar direction.
- **5-minute context:** a 5-minute 3-vote disagreement is logged as observation-only and cannot independently switch the selected ETF.
- **CHoCH warning:** a fresh countertrend 5-minute CHoCH is reported as an early warning. It does not change the 20-bar final direction or buy the opposite ETF.
- **Opposite BOS exit-only:** a fresh, latest, completed 5-minute BOS confirmed opposite to the active 20-bar direction may liquidate unprotected strategy-managed holdings as a risk action. It deliberately does not buy the other ETF.
- **Manual-position protection:** symbols in `MANUAL_PROTECTED_TICKERS` are excluded from automatic BOS exits and automatic direction-switch sells. Since KIS reports a combined symbol balance rather than separate strategy/manual lots, the whole protected symbol is skipped rather than risking a manual holding.
- **Order reliability:** the exit uses the existing KIS sell-order, delayed fill lookup, and fresh-balance verification path. Unresolved pending sell orders are not re-submitted; failed/remaining exits stay queued for a later permitted sell session. AUTO OFF and session-time gates still prevent real orders.
- **No premature switch:** only the confirmed 20-bar HH+HL/LH+LL structure can change the selected ETF. Mixed/unknown structure does not default to the inverse side. A BOS risk exit can flatten the position but remains exit-only.
- **Manual-position protection:** symbols in `MANUAL_PROTECTED_TICKERS` are excluded from automatic BOS exits and automatic direction-switch sells. Since KIS reports a combined symbol balance rather than separate strategy/manual lots, the whole protected symbol is skipped rather than risking a manual holding.
- **Order reliability:** the exit uses the existing KIS sell-order, delayed fill lookup, and fresh-balance verification path. Unresolved pending sell orders are not re-submitted; failed/remaining exits stay queued for a later permitted sell session. AUTO OFF and session-time gates still prevent real orders.
- **No premature switch:** only a confirmed completed-bar EMA5/EMA20 transition can change the selected ETF. A 180-bar trend disagreement is diagnostic, not a veto. NEUTRAL/unknown direction keeps an existing holding rather than implicitly selecting INV. A BOS risk exit can flatten the position but remains exit-only.
- **Readable QUANT diagnostics:** direction, reason, EMA520 direction, 5-minute BOS direction, their relationship, and structure details are logged on separate labeled lines. This formatting is confined to the QUANT diagnostic log; the shared trade-alert `REASON` remains compact.
- **Observation-only whipsaw label:** when a whipsaw candidate is blocked by the EMA reversal guard, the runtime may label the Google Sheets `MARKET_TYPE` as `EMA520_WHIPSAW_OBS` to distinguish it from the active execution engine without creating an order path.
- **Market-state isolation and two-day retention:** KOR and USA maintain independent two-calendar-day engine-reset clocks. Intermediate market dates restore the prior confirmed direction and EMA/structure state without resetting the other market. Daily risk counters, equity baselines, close flags and liquidation remain daily; explicit market `/reset` commands remain immediate.
- **USA GAP handling:** KST 07:00–10:00 remains a no-signal/no-auto-order interval. KIS quote requests are not treated as live in GAP; notices show the timestamp and age of the last available KIS bar/quote and explicitly label it as stale.
- **Signal vs execution:** an `[매매]` / EMA direction notice describes a confirmed strategy direction, not proof of an order or fill. Actual order requests and verified fills remain separately logged.
- **Execution safety:** `/auto`, session cutoffs, observation mode, preflight, position checks, rapid-move protection, stop-loss/cooldown, order-fill verification, and market-close liquidation remain enforced.

### Google Sheets TRADING history

The TRADING tab records two distinct kinds of history: verified BUY/SELL fills and confirmed final-direction decisions. The legacy `EMA520_CROSS_1M` `MARKET_TYPE` label is retained for sheet compatibility even though current direction decisions are sourced from `SWING20_STRUCTURE_20`. A decision signal is not proof of an order or fill; execution rows remain separate. EMA-only candidate stories and BOS/CHoCH observation notices, raw order requests, pending/failure notices, and general system messages remain excluded. A decision signal is not proof of an order or fill; execution rows remain separate. BOS/CHoCH observation notices, raw order requests, pending/failure notices, and general system messages remain excluded.

## Current Version

**11.19.01**

### 20-bar swing high/low final direction — Version 11.19.01

Confirmed 20-bar HH+HL or LH+LL structure owns final direction and ETF selection. EMA5/EMA20 is diagnostic only. Mixed structure holds the saved direction, and each later reversal requires two distinct completed 1-minute bars. The 180-bar trend is context only, while 5-minute CHoCH/BOS remains warning and risk-exit-only management.

### EMA5/EMA20 final direction restored — Version 11.18.19 (superseded in 11.19.01)

Completed KIS 1-minute EMA5/EMA20 was the final direction and ETF-selection authority in 11.18.19. Version 11.19.01 replaces that policy with confirmed 20-bar swing highs/lows.

### Historical 180-bar primary trend — Version 11.18.16 (superseded in 11.18.19)

Version 11.18.16 introduced a 180-completed-KIS-1-minute-bar primary trend and a three-completed-bar range-break rule. In 11.18.19 this was retained only as diagnostic context; it no longer decides the final direction or blocks an EMA5/EMA20 reversal.

### Single-position verified switching and neutral hold — Version 11.18.15

On a confirmed 240-bar primary-trend reversal, the engine executes one transaction sequence: sell the old strategy-managed ETF, verify the KIS sell fill, verify the fresh account balance is zero, then buy the newly selected ETF. It does not buy the opposite side while the old side remains, and it does not add to a target ETF already held. Manual-protected symbols are not automatically sold; if their residual balance remains on the opposite side, the new BUY is blocked.

A NEUTRAL or unknown signal is not treated as BEARISH. It blocks new buys and switching sells while keeping an existing position. The 5-minute countertrend BOS remains a separate safety liquidation path: it can flatten strategy-managed holdings but does not itself choose or buy the opposite ETF.

### Primary trend ETF selection and same-side re-entry — Version 11.18.13

KOR and USA now maintain an independent primary ETF side from 240 completed 1-minute bars. The long lookback EMA20 slope determines the initial side; if the available history is insufficient, the previous selected side is retained, and SOXL/BULLISH is the single default when no prior side exists.

A countertrend 1-minute EMA5/EMA20 move is treated as a pullback, not an ETF switch. A bearish primary regime keeps SOXS selected through short rallies; a bullish primary regime keeps SOXL selected through short dips. The opposite side is released only after the prior 240-bar high/low is broken with the configured buffer, EMA5/EMA20 and short-slope alignment, and three distinct completed 1-minute closes.

When the short EMA returns to the existing primary direction after a pullback, it may create a same-side re-entry timing event. It does not select the opposite ETF. Raw EMA changes remain available to the 10-minute whipsaw guard, while only primary switches and same-side re-entry events reach the order decision path. The previous 30-minute raw EMA direction hold is disabled because the primary trend gate now provides the higher-level switch control.

The primary trend state is saved independently for KOR and USA and restored across the existing two-calendar-day engine-state window. Manual and scheduled full resets clear only the target market's primary trend state.

### Two-calendar-day engine-state retention — Version 11.18.12

KOR and USA now persist a per-market `ENGINE_RESET_DATE`. The engine carries the confirmed EMA direction, EMA crossover state and saved structure/event context across the next market date, and performs a full direction/EMA/structure reset only when two calendar dates have elapsed since that market's previous full reset. Daily trading-risk and equity controls, market-close flags and scheduled liquidation continue to update daily. KOR's regular open/close markers no longer erase the rolling signal state. Manual `/reset kor` and `/reset usa` still reset immediately.


### Telegram operational-header colors — Version 11.18.02

For [SESSION] lifecycle messages and regular-session / daily statistics reports, the first marker now reflects the relevant market's confirmed direction when available: 🟢 BULLISH, 🔴 BEARISH, or 🟡 NEUTRAL. 🔵 is used only when that market's direction is unknown. The second marker remains ⚪ for SESSION lifecycle notices, while report headings retain their 📊 / report decoration. These are presentation-only changes and do not alter trade decisions or order handling.


### K200F futures removal — Version 11.18.03

The KOR runtime no longer requests KOSPI200 futures (K200F). The KIS futures contract discovery / quote API, overnight futures quote lookup, KOR premarket futures snapshots, futures-versus-KODEX divergence warnings, and K200F-only switch-audit context were removed in 11.18.03. The existing KOR traded-instrument data and strategy decision path were unchanged.


### Futures and Local AI removal — Version 11.18.04

The production trading path no longer requests or uses NQ futures (`NQ=F`), Treasury-note futures (`ZN=F`), WTI futures (`CL=F`), or KOSPI200 futures. The corresponding NQ SOXL entry block, bond/oil macro-stall entry block, futures polling threads, Yahoo market-context snapshots, and KOSPI spot / FX context added only for switch auditing have been removed. These auxiliary filters were separate from the EMA direction engine and could independently hold new USA entries.

The manual `/ai` command, Local AI / Naver assessment pipeline, AI trade-review persistence, KOR premarket snapshot collector, and display-only USA macro monitor have also been removed. This does not remove the EMA5/EMA20 decision engine, 5-minute BOS/CHoCH management, KIS order handling, fill / balance verification, manual-position protection, AUTO/session controls, stop-loss, or market-close liquidation.


The 11.18.04 cleanup also removed unused premarket snapshot state, Local-AI-named retry snapshots that had no readers, and obsolete NQ / macro gate descriptions. The premarket time task now only manages holiday notices and once-per-session notice flags. AI-named direction fields remain solely as saved-state compatibility metadata; the analysis command and AI assessment pipeline are removed.


### Market-state isolation, EMA reversal hold, and GAP quote clarity — Version 11.18.10

KOR and USA session reset routines now execute inside the requested market's isolated runtime context. Shared active-market direction fields are restored after a non-active market is reset, and daily risk/re-entry reset requests are scoped to the named active market. This prevents the KOR 08:30 daily event from clearing an active USA direction or its risk/re-entry state.

The 5-minute symmetric 3-vote swing result is observation-only. It can report a disagreement with the final 20-bar swing direction but cannot cancel, delay, or roll it back. This historical 11.18.10 rule was later superseded by the 20-bar structure policy. The actionable whipsaw circuit-breaker observation window was extended to 60 minutes.

During the USA KST 07:00–10:00 GAP, current-price requests no longer present an old KIS AMS quote as if it were live. The runtime labels the latest known KIS 1-minute bar and cached quote timestamp/age as stale context and returns no live quote for that interval. Telegram trade-direction notices now explicitly distinguish an EMA direction signal from an actual order or fill.


### Target-market candidate reset preservation — Version 11.18.11

The market-runtime isolation wrapper now snapshots only genuinely shared scalar state. USA-only legacy candidate latches are excluded from the shared snapshot and from the generic active-market restore list, so an USA session rollover or `/reset usa` performed while KOR is selected cannot accidentally restore the pre-reset USA candidate latch. KOR-only candidate state remains target-market-owned as well.


### Same-direction signal deduplication — Version 11.18.15

A persistent per-market latch allows at most one same-direction EMA pullback/re-entry signal during each 240-bar primary-trend phase. The first eligible EMA5/EMA20 recovery may be reported and passed to the existing entry path; later recoveries to that same primary side remain observation-only and do not create another Telegram `[매매]` alert, Google Sheets decision row, or duplicate re-entry action. A newly initialized primary regime or a confirmed 240-bar switch to the opposite side resets the latch and permits one signal for the new regime. Existing saved regimes without the latch are treated as already notified during migration, preventing an upgrade from replaying the same direction.
