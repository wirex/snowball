# SnowBall

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Overview

Current source version is **11.18.18** (the `VERSION` variable in `server.py`). KOR and USA run as a single-position strategy: the 180-completed-1-minute-bar primary trend selects LEV for BULLISH or INV for BEARISH. A separate 60-bar fast-reversal path can change the primary side earlier, but only after strong 1-minute impulse/volume, a 60-bar range break, EMA5/EMA20 alignment, and a fresh confirmed 5-minute BOS; CHoCH alone cannot switch ETFs. On a confirmed primary-trend reversal, the engine first sells the strategy-managed opposite ETF, verifies KIS fills and a fresh zero balance, and only then buys the new target. It never intentionally holds both strategy sides or duplicates an already-held target. A NEUTRAL/unknown direction neither defaults to BEARISH nor triggers a switch; an existing position is held and new entries are blocked. Short countertrend EMA moves remain pullback observations. A 5-minute CHoCH is warning-only; a fresh, latest, confirmed countertrend BOS remains a risk-only exit that may flatten a strategy position but does not buy the opposite ETF. Manual-protected positions, daily risk limits, stop protection, session controls, and the independent two-calendar-day engine-state reset remain in place. Yahoo-based market-context polling, futures inputs, Local AI analysis, and `/ai` have been removed.

The current production entry point is `server.py`.

### Market-state retention policy
KOR and USA maintain separate engine-reset dates. The confirmed direction, EMA5/EMA20 crossover latch, and saved 5-minute structure context carry across the intermediate market date; the full signal/EMA/structure engine reset occurs only after **two calendar dates** have elapsed for that market. Daily risk counters, daily equity baselines, market-close flags and scheduled liquidation remain on their existing daily cadence. Telegram `/reset kor` and `/reset usa` remain immediate manual resets.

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

## Current Trading Engine — Version 11.18.18

### EMA5/EMA20 Primary Direction + 5-minute BOS/CHoCH Management

The production ETF-selection authority is a persistent primary trend calculated from 180 completed KIS 1-minute bars for both KOR and USA. The primary trend chooses the sole strategy ETF side. A confirmed primary-side reversal enters the shared single-position switch path: strategy-managed holdings on the old side are sold first; the engine verifies the sell order and refreshed account balance is zero; only then may it buy the new side. If the target side is already held, it does not add another position. A neutral or unknown direction keeps any current position and blocks new entry or switching. EMA5/EMA20 supplies pullback/re-entry timing, not a short-countertrend side change. The 5-minute three-vote swing result remains observation-only. CHoCH is an early warning; a fresh, latest, confirmed countertrend BOS can request risk-only liquidation, but it does not select or buy the opposite ETF.

- **Primary ETF selection:** the 180-bar primary trend owns `TREND_DIRECTION`, `FINAL_SIGNAL_DIRECTION`, and the selected SOXL/SOXS side shown in Telegram and Google Sheets. The initial side uses the 180-bar EMA20 slope; if the slope is flat, the previous selected side is retained, or SOXL/BULLISH is used when no prior side exists.
- **Countertrend pullbacks:** while the primary trend is BEARISH, a short-term bullish EMA move does not select SOXL; SOXS remains the selected side until the primary trend is reversed. The bullish-trend / bearish-pullback rule is symmetric.
- **Confirmed trend switch:** a bearish-to-bullish switch requires a close above the prior 180-bar high plus the configured buffer, EMA5/EMA20 alignment, positive short EMA20 slope, and 3 distinct completed 1-minute closes. A bullish-to-bearish switch requires the symmetric 180-bar low breakdown. After this primary trend confirms, the switch executor sells the old strategy ETF, verifies fills and fresh zero balance, then buys the target ETF; simultaneous strategy holdings are blocked. A short-term FAST signal cannot bypass this primary-trend gate.
- **60-bar fast reversal exception:** the 180-bar primary trend may be replaced sooner only after a completed 1-minute EMA candidate is strongly qualified by the adaptive impulse/ATR and relative-volume FAST score (default threshold 8/10), a close breaks the prior 60-bar high/low by 0.05%, EMA5/EMA20 and EMA5/EMA10 align with the candidate, and a fresh, confirmed 5-minute structural BOS occurs in the same direction. A CHoCH, 1-minute price-action override, missing OHLCV statistics, recent 10-minute flip, or stale BOS is not sufficient. The 1-minute candidate is held for at most 15 further completed 1-minute bars while waiting for the BOS; it is discarded earlier if the 60-bar break or EMA alignment fails. On confirmation, the existing single-position executor sells and verifies the old ETF before buying the new one.
- **Same-side re-entry:** after a pullback, the first completed EMA5/EMA20 return to the existing primary direction may create one entry-timing event for the same ETF. Further same-direction realignments are suppressed for that primary-trend phase; the latch resets only when the confirmed 180-bar primary side changes.
- **Direction diagnostics:** `EMA520_RAW_DIRECTION` records the short-term EMA state; `PRIMARY_TREND_DIRECTION` records the selected side; `EMA520_ACTIONABLE_DIRECTION_CHANGED` identifies events permitted to reach the order path. Raw EMA flips remain available to the 10-minute whipsaw guard.
- **5-minute context:** a 5-minute 3-vote disagreement is logged as observation-only and cannot independently switch the selected ETF.
- **Whipsaw control:** the persistent 180-bar primary trend prevents short countertrend EMA moves from changing the ETF side. Raw EMA flips continue to feed the existing 10-minute whipsaw protection; repeated flips remain a separate entry-protection event.
- **Common KIS data source:** the main loop passes the same KIS 1-minute instrument bars into EMA calculation and the 5-minute BOS/CHoCH structure observer. The 5-minute structure is built only from completed bars.
- **CHoCH warning:** a fresh countertrend 5-minute CHoCH is reported as an early warning. It does not sell, change the EMA final direction, or block an independent confirmed EMA transition.
- **Opposite BOS exit-only:** a fresh, latest, completed 5-minute BOS confirmed opposite to the active primary direction triggers full liquidation of unprotected strategy-managed holdings as a risk action. It deliberately does not buy the other ETF; only the confirmed 180-bar primary-trend regime selects the side for a new switch.
- **Manual-position protection:** symbols in `MANUAL_PROTECTED_TICKERS` are excluded from automatic BOS exits and automatic direction-switch sells. Since KIS reports a combined symbol balance rather than separate strategy/manual lots, the whole protected symbol is skipped rather than risking a manual holding.
- **Order reliability:** the exit uses the existing KIS sell-order, delayed fill lookup, and fresh-balance verification path. Unresolved pending sell orders are not re-submitted; failed/remaining exits stay queued for a later permitted sell session. AUTO OFF and session-time gates still prevent real orders.
- **No premature switch:** short countertrend EMA moves do not create opposite ETF buys. A same-side re-entry is allowed only when EMA5/EMA20 realigns with the selected primary trend; an opposite-side switch requires the 180-bar range-break confirmation. NEUTRAL/unknown direction keeps an existing holding rather than implicitly selecting INV. A BOS risk exit can flatten the position but remains exit-only.
- **Readable QUANT diagnostics:** direction, reason, EMA520 direction, 5-minute BOS direction, their relationship, and structure details are logged on separate labeled lines. This formatting is confined to the QUANT diagnostic log; the shared trade-alert `REASON` remains compact.
- **Observation-only whipsaw label:** when a whipsaw candidate is blocked by the EMA reversal guard, the runtime may label the Google Sheets `MARKET_TYPE` as `EMA520_WHIPSAW_OBS` to distinguish it from the active execution engine without creating an order path.
- **Market-state isolation and two-day retention:** KOR and USA maintain independent two-calendar-day engine-reset clocks. Intermediate market dates restore the prior confirmed direction and EMA/structure state without resetting the other market. Daily risk counters, equity baselines, close flags and liquidation remain daily; explicit market `/reset` commands remain immediate.
- **USA GAP handling:** KST 07:00–10:00 remains a no-signal/no-auto-order interval. KIS quote requests are not treated as live in GAP; notices show the timestamp and age of the last available KIS bar/quote and explicitly label it as stale.
- **Signal vs execution:** an `[매매]` / EMA direction notice describes a confirmed strategy direction, not proof of an order or fill. Actual order requests and verified fills remain separately logged.
- **Execution safety:** `/auto`, session cutoffs, observation mode, preflight, position checks, rapid-move protection, stop-loss/cooldown, order-fill verification, and market-close liquidation remain enforced.

### Google Sheets TRADING history

The TRADING tab records two distinct kinds of history: verified BUY/SELL fills and confirmed EMA direction decisions. EMA decisions are written from `[BUY SIGNAL]` and `[매매]` messages and use `EMA520_CROSS_1M` as the `MARKET_TYPE` label. A decision signal is not proof of an order or fill; execution rows remain separate. BOS/CHoCH observation notices, raw order requests, pending/failure notices, and general system messages remain excluded.

## Current Version

**11.18.18**

### 60-bar fast reversal with 5-minute BOS confirmation — Version 11.18.17

A strong reversal can pre-empt the 180-bar trend, but the 60-bar signal is not an independent one-minute cross. A qualified impulse/volume FAST candidate and a 0.05% break of the previous 60-bar range must first be present together with aligned EMA5/EMA20 and EMA5/EMA10. The candidate is remembered for up to 15 completed one-minute bars. Only a fresh, confirmed structural 5-minute BOS in the same direction completes the fast reversal. CHoCH and the 1-minute price-action override remain non-entry observations. Once confirmed, the primary direction state is updated and the existing verified single-position sell-then-buy executor performs the switch. Recent 10-minute EMA flips, missing OHLCV/ATR data, loss of the 60-bar breakout, or loss of EMA alignment prevent the fast path.


### Rolling 180-bar primary trend — Version 11.18.16

The primary ETF-selection lookback is reduced from 240 to 180 completed KIS 1-minute bars for both KOR and USA (approximately three hours of accumulated 1-minute bars, not a fixed wall-clock timer). The 180-bar EMA20 slope still establishes the initial primary side. A confirmed switch still requires a break of the prior 180-bar high/low with the existing 0.10% buffer, EMA5/EMA20 alignment, aligned short EMA20 slope, and **3 distinct completed 1-minute closes**. The minimum slope threshold remains 0.30%. Existing confirmed direction and the one-same-direction re-entry latch are preserved. Any in-progress breakout count based on the old 240-bar range is cleared during migration so it cannot be completed against a stale price level.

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

The 5-minute symmetric 3-vote swing result is now observation-only. It can report a disagreement with EMA520 but cannot cancel, delay, or roll back the final EMA direction. Ordinary opposite EMA transitions have a 30-minute minimum hold from the previous confirmed direction; a qualified adaptive FAST reversal bypasses this hold. The actionable whipsaw circuit-breaker observation window was extended to 60 minutes.

During the USA KST 07:00–10:00 GAP, current-price requests no longer present an old KIS AMS quote as if it were live. The runtime labels the latest known KIS 1-minute bar and cached quote timestamp/age as stale context and returns no live quote for that interval. Telegram trade-direction notices now explicitly distinguish an EMA direction signal from an actual order or fill.


### Target-market candidate reset preservation — Version 11.18.11

The market-runtime isolation wrapper now snapshots only genuinely shared scalar state. USA-only legacy candidate latches are excluded from the shared snapshot and from the generic active-market restore list, so an USA session rollover or `/reset usa` performed while KOR is selected cannot accidentally restore the pre-reset USA candidate latch. KOR-only candidate state remains target-market-owned as well.


### Same-direction signal deduplication — Version 11.18.15

A persistent per-market latch allows at most one same-direction EMA pullback/re-entry signal during each 240-bar primary-trend phase. The first eligible EMA5/EMA20 recovery may be reported and passed to the existing entry path; later recoveries to that same primary side remain observation-only and do not create another Telegram `[매매]` alert, Google Sheets decision row, or duplicate re-entry action. A newly initialized primary regime or a confirmed 240-bar switch to the opposite side resets the latch and permits one signal for the new regime. Existing saved regimes without the latch are treated as already notified during migration, preventing an upgrade from replaying the same direction.

### Telegram structure-role wording — Version 11.18.18

Direction evidence now states the role split explicitly: countertrend 5-minute CHoCH is a warning only; an opposite confirmed 5-minute BOS normally requests liquidation of strategy-managed holdings without buying the opposite ETF. The exception is the qualified 60-bar fast-reversal path, which also requires a strong completed-1-minute impulse/volume FAST score, 60-bar range break, aligned EMAs, and a fresh same-direction 5-minute BOS.
