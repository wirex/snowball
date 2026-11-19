# SnowBall

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Overview

Current source version is **11.20.01** (the `VERSION` variable in `server.py`). KOR and USA select their final direction from 30 completed 5-minute candles (a rolling 150-minute structure window) using an ordered Break of Structure (BOS) rule. BULLISH requires a prior swing low, an intervening swing-high resistance, a confirmed Higher Low, and a completed 5-minute close above that resistance. BEARISH requires a prior swing high, an intervening swing-low support, a confirmed Lower High, and a completed 5-minute close below that support. Wicks alone do not confirm a break. Each swing pivot requires two completed 5-minute candles to its right; the BOS direction changes on the completed 5-minute close through the level. If no ordered setup and close-break exist, the previously saved direction is held; without a prior direction the result remains NEUTRAL. A separate 20-bar watcher remains observation-only and cannot change the final direction, ETF selection, or orders. EMA5/EMA20 and the 180-bar primary trend remain diagnostic context only. The verified single-position executor still sells the old strategy-managed holding first, verifies KIS fills and a fresh zero balance, then buys the target ETF. A 5-minute CHoCH remains an early warning; a fresh, latest, confirmed countertrend BOS remains a risk-only exit and never buys the opposite ETF. Manual-position protection, daily risk limits, stop protection, session controls, and the independent two-calendar-day engine-state reset remain in place. Yahoo-based market-context polling, futures inputs, Local AI analysis, and `/ai` have been removed.

The current production entry point is `server.py`.

### Market-state retention policy
KOR and USA maintain separate engine-reset dates. The confirmed 30-bar ordered BOS direction, 20-bar observation state, and saved 5-minute structure context carry across the intermediate market date; the full signal/EMA/structure engine reset occurs only after **two calendar dates** have elapsed for that market. Daily risk counters, daily equity baselines, market-close flags and scheduled liquidation remain on their existing daily cadence. Telegram `/reset kor` and `/reset usa` remain immediate manual resets.

### Consecutive whipsaw cooldown — Version 11.20.01

The first confirmed rapid reversal starts a 180-second automatic-BUY wait. A further whipsaw that occurs while the prior wait is still active doubles the wait (180, 360, 720 seconds, and so on). The stage count is capped by the live `MAX_DAILY_TRADES` setting; reaching that configured cap activates the existing whipsaw BUY lock and risk-liquidation protection. If no new direction change occurs for one full base-wait interval, the sequence is considered normalized and the next whipsaw starts again at stage one. A non-consecutive whipsaw also starts at stage one. The cooldown blocks only new automatic BUY orders; SELL, stop-loss, and risk exits remain available. The per-market wait state is persisted and restored for the current session.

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

## Current Trading Engine — Version 11.20.01

### 30 x 5-minute Ordered Swing BOS Final Direction + 20 x 1-minute Early Watch + 5-minute Risk Management

The final KOR/USA direction is selected from the last 30 completed 5-minute candles (150 minutes of structure). Local 5-minute swing pivots are confirmed only after two completed 5-minute candles have closed to their right. A bullish setup requires a prior swing low, an intervening swing-high resistance, and a later Higher Low; direction changes to BULLISH only when a completed 5-minute close breaks above that resistance. A bearish setup requires a prior swing high, an intervening swing-low support, and a later Lower High; direction changes to BEARISH only when a completed 5-minute close breaks below that support. The most recent ordered setup is used. A wick through the line is not sufficient. Until a close-break occurs, the saved direction is held; without a saved direction, the result remains NEUTRAL.

A separate 20-bar watcher continues to report faster short-term swing structure as an observation-only early warning. It cannot write the final direction, change the selected ETF, or submit an order. When the 20-bar watcher disagrees with the 30-bar final direction, the message identifies it as an observation-only warning.

When the confirmed 30-bar direction changes, the shared single-position executor sells the old strategy-managed ETF first, verifies the KIS order/fills and a fresh zero balance, and only then buys the target ETF. The 180-bar primary trend is diagnostic context only. The 60-bar price/EMA context also remains diagnostic only. EMA5/EMA20 values, crosses, pending candidates, and adaptive FAST metrics remain available for short-term diagnostics but cannot independently change the selected ETF. The 5-minute three-vote result remains observation-only. CHoCH is an early warning; a fresh, latest, confirmed countertrend BOS can request risk-only liquidation, but it never selects or buys the opposite ETF.

- **Final direction and ETF selection:** confirmed 30 x 5-minute ordered BOS events own `TREND_DIRECTION`, `FINAL_SIGNAL_DIRECTION`, Telegram direction, and SOXL/SOXS (or KOR LEV/INV) selection. A direction event is persisted with source `SWING30_STRUCTURE_30` (30 completed 5-minute candles).
- **Bullish BOS:** a prior swing low is followed by an intervening swing-high resistance and a later Higher Low. BULLISH is confirmed only when a completed 5-minute close breaks above that resistance.
- **Bearish BOS:** a prior swing high is followed by an intervening swing-low support and a later Lower High. BEARISH is confirmed only when a completed 5-minute close breaks below that support.
- **Incomplete BOS setup:** HH/HL or LH/LL labels alone do not change direction. Until the ordered setup and completed close-break are present, the previous saved direction is retained; without a saved direction the result remains NEUTRAL and new entries are not inferred.
- **Pivot and BOS confirmation:** each 5-minute swing pivot is confirmed only after two completed 5-minute candles have closed on both sides of the candidate pivot. The first direction is initialized only by a confirmed close-break of the ordered BOS setup; later direction changes also occur only on the opposite ordered BOS close. Repeated polling of the same completed bar cannot create a new direction event.
- **Five-point valid-BOS checklist:** each confirmed final-direction BOS Telegram alert shows (1) the directional sequence, (2) the confirmed Higher Low/Lower High pivot and its prior pivot, (3) the resistance/support break level and buffer, (4) the previous-to-confirming completed 5-minute close, and (5) the broader market context.
- **Market context evidence:** the alert includes the 180-bar trend direction/slope, EMA20 trend direction, the 30x5m range width, range divided by ATR14, and the close's position within that range. These are explanatory context values only; they do not veto a valid close-confirmed BOS.
- **1-hour higher-timeframe context:** twelve complete 5-minute candles are grouped into each exchange-local 1-hour candle. The latest four contiguous completed 1-hour candles are compared: three consecutive Higher High + Higher Low transitions show BULLISH; three consecutive Lower High + Lower Low transitions show BEARISH; mixed structure or fewer than four complete hours show NEUTRAL/INSUFFICIENT. This appears as context in the BOS alert only. It never blocks a valid 5-minute close-confirmed BOS, changes the final direction or ETF selection, or modifies order execution.
- **Retest handling:** a successful retest can add confidence after the break, but it is not required for the first BOS confirmation. The initial alert explicitly says when the retest has not yet occurred.
- **Entry-quality observations (observation-only):** on each newly completed 5-minute candle, the engine measures the latest still-active direction-aligned 3-candle FVG within the last 30 completed bars. It reports WAIT_RETEST, IN_ZONE, or RETESTED_HOLD; a close beyond the far edge invalidates that zone. FVG detection uses a minimum 0.02% gap and a middle candle body aligned with the gap direction.
- **Relative volume:** the latest completed 5-minute volume is compared with the average of the preceding 20 contiguous completed 5-minute candles. ELEVATED begins at 1.5x and SURGE at 2.0x. Incomplete or non-contiguous samples are marked insufficient.
- **Liquidity sweep observation:** the latest 5-minute wick is compared with the preceding 20 contiguous completed candles. A low sweep requires a low below the prior range low followed by a close back above it; a high sweep is the inverse. Sweeps are descriptive only and are not mandatory for BOS.
- **ATR comparison:** ATR14 and the completed BOS close's distance beyond its break level in ATR units are recorded for later comparison. The existing fixed BOS close buffer is unchanged; ATR does not validate, delay, cancel, or authorize any BOS or order.
- **No execution coupling:** FVG, relative volume, liquidity sweep, and ATR observations are written once per unique completed 5-minute bar to the server log. They do not generate Telegram trade signals, Google Sheets decision rows, direction changes, ETF selection, entry permissions, or orders.
- **20-bar early watch:** the short-window watcher also waits for two right-side completed bars to confirm each pivot for earlier observation. It never changes the final direction or the reversal counter and never authorizes an order.
- **EMA diagnostics only:** EMA5/EMA20 crosses, EMA alignment, and adaptive FAST candidates are diagnostic only; they do not change the final direction, ETF switch, or order path. Raw cross candidates are separately checked against 3–5 distinct completed 1-minute closes and the EMA5 slope. Repeated polling of the same completed bar never increments the count.
- **180-bar trend context:** the 180-bar EMA20 slope and prior high/low are shown as background context only. They cannot overwrite, delay, or veto the 30-bar direction.
- **5-minute context:** a 5-minute 3-vote disagreement is logged as observation-only and cannot independently switch the selected ETF.
- **CHoCH warning:** a fresh countertrend 5-minute CHoCH is reported as an early warning. It does not change the 30-bar final direction or buy the opposite ETF.
- **Opposite BOS exit-only:** a fresh, latest, completed 5-minute BOS confirmed opposite to the active 30-bar direction may liquidate unprotected strategy-managed holdings as a risk action. It deliberately does not buy the other ETF.
- **Manual-position protection:** symbols in `MANUAL_PROTECTED_TICKERS` are excluded from automatic BOS exits and automatic direction-switch sells. Since KIS reports a combined symbol balance rather than separate strategy/manual lots, the whole protected symbol is skipped rather than risking a manual holding.
- **Order reliability:** the exit uses the existing KIS sell-order, delayed fill lookup, and fresh-balance verification path. Unresolved pending sell orders are not re-submitted; failed/remaining exits stay queued for a later permitted sell session. AUTO OFF and session-time gates still prevent real orders.
- **No premature switch:** HH/HL or LH/LL labels alone cannot change the selected ETF. Only a completed close beyond the ordered BOS level can change direction. A 5-minute BOS risk exit can flatten the position but remains exit-only.
- **Signal vs execution:** an `[매매]` / direction notice describes a confirmed strategy direction, not proof of an order or fill. Actual order requests and verified fills remain separately logged.
- **Execution safety:** `/auto`, session cutoffs, observation mode, preflight, position checks, rapid-move protection, stop-loss/cooldown, order-fill verification, and market-close liquidation remain enforced.

### Google Sheets TRADING history

The TRADING tab records verified BUY/SELL fills, order lifecycle events, operational state, and confirmed final-direction decisions. Column C is named `DIRECTION_ALGORITHM`; direction/startup/BUY SIGNAL rows and direction-based `[매매]` notices use `SWING30_STRUCTURE_30`, the actual final-direction source. On the next successful TRADING write, the server automatically renames the legacy C1 header `MARKET_TYPE` to `DIRECTION_ALGORITHM`. This is separate from `SETTING.MARKET_TYPE` (`AUTO/TREND/SIDEWAYS`), which remains unchanged. Verified order requests, fills, and order-status rows remain `ORDER_EXECUTION`; 5-minute CHoCH observation rows remain `BOS_CHOCH_WATCH_5M`. EMA5/EMA20 diagnostics are not mislabeled as the final direction engine. Observation-only FVG, relative-volume, liquidity-sweep, and ATR records remain in the server log and do not create TRADING rows. Historical values are not rewritten; new direction rows use `SWING30_STRUCTURE_30`.

## Whipsaw cooldown policy — Version 11.20.01

A whipsaw is counted only after a completed direction round-trip (A→B→A). The first and second consecutive round-trips each apply the base 10-minute BUY cooldown. Starting with the third consecutive round-trip, the cooldown doubles (20, 40, 80 minutes, and so on). A gap longer than the 10-minute recovery window, or a market-session reset, breaks the consecutive sequence and returns the next completed whipsaw to the first-stage wait. The escalation exponent is capped by the live Google Sheets `MAX_DAILY_TRADES` setting; no fixed three-event shutdown threshold is used for new whipsaw events. Automatic BUY orders are held during the cooldown; manual orders, SELL orders, and stop-loss protection are not blocked. The per-market sequence and expiry time are persisted across process restarts.

## Current Version

**11.20.01**

### 30-bar ordered swing BOS final direction — Version 11.19.09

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
