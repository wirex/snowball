# SnowBall

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Overview

Current source version is **11.20.07** (the VERSION variable in server.py). The completed KIS 1-minute EMA5/EMA20 signal is the primary KOR/USA direction and ETF-selection authority. A completed 5-minute BOS is a backup confirmation for an opposite 1-minute reversal: it temporarily holds the previous side while the 5-minute BOS still confirms that side, then releases the 1-minute reversal after the 5-minute BOS confirms the new direction. A separate 30 x 5-minute ordered BOS calculation provides long-horizon structure context only. Stop-loss and urgent risk liquidation remain independent and retain priority. The verified single-position executor still verifies sells and refreshed zero balances before buying the opposite ETF.

The current production entry point is `server.py`.

### Market-state retention policy
KOR and USA maintain separate engine-reset dates. The 1-minute EMA520 primary/selected direction, 20-bar observation state, and saved 5-minute BOS plus 30-bar long-horizon context carry across the intermediate market date; the full signal/EMA/structure engine reset occurs only after **two calendar dates** have elapsed for that market. Daily risk counters, daily equity baselines, market-close flags and scheduled liquidation remain on their existing daily cadence. Telegram `/reset kor` and `/reset usa` remain immediate manual resets.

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

## Current Trading Engine — Version 11.20.06

### 1-minute EMA520 Primary Direction + 5-minute BOS Backup + 5-minute Risk Management

The final KOR/USA direction and ETF selection are owned by the **completed KIS 1-minute EMA5/EMA20 signal** (EMA520_CROSS_1M). The existing 1-minute completed-bar crossover verification, slope checks, reversal confirmation, and whipsaw protection remain in place. A confirmed 1-minute change is the primary direction candidate.

The completed **5-minute BOS direction is a backup confirmation**, not a second independent trading engine. When a confirmed 1-minute reversal points opposite to the currently selected direction while a valid, completed 5-minute BOS still confirms the existing direction, the engine holds the existing side and records the 1-minute reversal as pending backup confirmation. Once the 5-minute BOS confirms the same new direction, the 1-minute signal is released and the normal verified single-position executor can switch ETFs. If 5-minute context is neutral, still building, unavailable, or based on a 1-minute price-shock override rather than a completed 5-minute BOS, it does not veto the 1-minute primary signal.

This backup affects ordinary direction changes only. Stop-losses, urgent risk liquidation, manual orders, and the existing order/session safety controls remain independent and retain priority. A 5-minute CHoCH remains an early warning; a fresh, latest, confirmed countertrend BOS can request risk-only liquidation but never independently buys the opposite ETF.

- **Primary direction:** completed 1-minute EMA5/EMA20, reported as EMA520_CROSS_1M; it owns TREND_DIRECTION, FINAL_SIGNAL_DIRECTION, Telegram direction, and ETF selection.
- **5-minute backup:** a valid completed 5-minute BOS that still agrees with the prior selected side can temporarily hold an opposite 1-minute reversal. The backup releases the hold when the 5-minute BOS confirms the new side. Missing/neutral/incomplete 5-minute data never blocks the primary 1-minute signal.
- **Long-horizon 30 x 5-minute structure:** the ordered Higher Low/Lower High BOS calculation remains available as longer-term context, including its pivot, range, ATR, and close-position evidence. It no longer owns final direction, ETF selection, or order authorization.
- **20-bar early watch:** short-window swing pivots remain observation-only and cannot change the final direction, selected ETF, or orders.
- **180-bar trend context:** the 180-bar EMA20 slope and prior high/low remain diagnostic context only.
- **Entry-quality observations:** FVG, relative volume, liquidity sweep, ATR, and the one-hour higher-timeframe summary remain contextual observations. They do not independently authorize an order or change the primary direction.
- **Execution:** the verified single-position executor sells the old strategy-managed holding first, verifies KIS fills and a fresh zero balance, then buys the target ETF. Manual-position protection, AUTO/session controls, daily risk limits, stop-loss protection, and market-close liquidation remain enforced.

## EMA20 rule angles and signal lights — Version 11.20.06

The angle shown in logs is a **rule-normalized display angle**, not a geometric line angle measured from chart pixels. This prevents chart zoom and price-axis scaling from changing the displayed value.

The existing market-specific percentage rule is retained and mapped to a common degree scale:

- The active slope threshold maps exactly to **+3.00° / -3.00°**.
- Above +3° the angle lamp is 🟢; below -3° it is 🔴; between them it is 🟡.
- The same conversion is applied separately to the existing short 3-completed-bar EMA20 slope and the market's longer EMA20 trend slope.
- KOR trend threshold remains ±0.02% over 15 completed 1-minute bars.
- USA trend threshold remains ±0.05% over 20 completed 1-minute bars.
- The short 3-bar EMA slope uses the existing `EMA520_SLOPE_MIN_PCT` threshold (default 0.01%).

This is a display normalization only. It does **not** add a new trading threshold or change EMA5/EMA20 direction, confirmation, BOS backup, or order behavior. The log prints both the normalized angle and the original percentage threshold/window so the relationship is transparent.


### Google Sheets TRADING history

The TRADING tab records verified BUY/SELL fills, order lifecycle events, operational state, and confirmed final-direction decisions. Column C is named `DIRECTION_ALGORITHM`; confirmed direction, startup direction, BUY SIGNAL, and direction-based `[매매]` rows use `EMA520_CROSS_1M`, the completed 1-minute EMA5/EMA20 final-direction source. Legacy `SWING30_STRUCTURE_30`/`SWING30_BOS_5M` labels are normalized to `EMA520_CROSS_1M` on these direction rows because 5-minute BOS is only backup confirmation, not the final direction authority. On the next successful TRADING write, the server automatically renames the legacy C1 header `MARKET_TYPE` to `DIRECTION_ALGORITHM`. This is separate from `SETTING.MARKET_TYPE` (`AUTO/TREND/SIDEWAYS`), which remains unchanged. Verified order requests, fills, and order-status rows remain `ORDER_EXECUTION`; 5-minute CHoCH observation rows remain `BOS_CHOCH_WATCH_5M`. EMA5/EMA20 1-minute signals are the final direction engine. Observation-only FVG, relative-volume, liquidity-sweep, and ATR records remain in the server log and do not create TRADING rows. Historical values are not rewritten; new direction rows use `EMA520_CROSS_1M`.

## Whipsaw cooldown policy — Version 11.20.06

A whipsaw is counted only after a completed direction round-trip (A→B→A). The first and second consecutive round-trips each apply the base 10-minute BUY cooldown. Starting with the third consecutive round-trip, the cooldown doubles (20, 40, 80 minutes, and so on). Every completed 1-minute bar ages and prunes the rolling flip/whipsaw history, even when direction does not change: after a stable interval longer than the 10-minute recovery window, the consecutive sequence, rolling counts, and recovery flag clear, and the next whipsaw starts again at stage one. A market-session reset has the same effect. The exponential stage is capped by the live Google Sheets `MAX_DAILY_TRADES` setting; it is not capped at three. Automatic BUY orders are held during the cooldown; manual orders, SELL orders, and stop-loss protection are not blocked. The per-market sequence and expiry time are persisted across process restarts.

## Current Version

**11.20.06**

### 30-bar ordered swing BOS final direction — Version 11.19.09 (historical; superseded in 11.20.06)

The 30 x 5-minute final direction changes only when the ordered structure is complete and a completed 5-minute close breaks the intervening swing resistance/support: Higher Low then resistance break for BULLISH; Lower High then support break for BEARISH. Each 5-minute pivot needs two completed 5-minute candles to its right. A wick alone does not trigger direction. The 20-bar watcher remains observation-only; EMA5/EMA20 and 180-bar trend remain context; 5-minute CHoCH/BOS remains warning and risk-exit-only management.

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
