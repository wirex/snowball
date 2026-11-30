# -*- coding: utf-8 -*-
"""
server.py - KOR / USA Unified Trading System
# Version: 11.30.17
# 11.30.17: Decision Engine trend-only strategy; retire BOS/Stochastic/VWAP strategy routes and non-trade alerts.
# 11.30.16: Score USA with 80% SOXX constituents and 20% macro context; add US SOX/SOXX/NQ context to KOR and fix dynamic holdings classification.
# 11.30.15: Split runtime loop, Telegram commands, market-regime runtime and held-position exit manager; retire SOXX ORB execution code.
# 11.30.14: Clarify regime-only automated direction/order authority and update startup/exit monitor diagnostics.
# 11.30.13: Add Samsung Electronics and SK hynix as mandatory 50% of the KOR market-regime score; evaluate both with completed 1m prices and volume.
# 11.30.12: Replace fixed daily entries with 1m KOR flow/FX and USA SOXX-constituent/macro regime scoring; confirmed reversals switch positions.
# 11.30.11: Always run KOR 10:30 flow/futures/FX direction report; decouple it from legacy VWAP enable setting.
# 11.30.10: Disable the residual USA SOXX ORB execution/exit loop; migrate verified legacy holdings to the daily 3m BOS manager.
# 11.30.09: Remove residual 1m EMA/5m BOS exit queue; only held-ETF 3m Bearish BOS and forced EOD exits remain.
# 11.30.08: One entry per market/date; KOR 10:30 KST, USA NY 10:00; held-ETF 3m BOS exit and EOD close.
# 11.30.07: Use completed 5m Stochastic for KOR/USA BUY alerts; retain completed 3m Bearish BOS exit alerts.
# 11.30.01: Standardize Fast Stochastic/BOS Telegram market tags to [KOR] and [USA]; no strategy or order-rule changes.
# 11.29.09: Show first staged-accumulation target, remaining USD distance, and required rise percentage in SOXL/SOXS daily split radar.
# 11.29.08: Make Fast Stochastic K/D and overbought/oversold periods configurable from SETTING; sync on startup and /sync.
# 11.29.07: Label legacy USA SOXX ORB entry events as observation-only while Fast Stochastic owns live entries.
# 11.29.06: Persist BOS/EOD/overnight exit requests before AUTO/session waits so restart cannot drop the sell instruction.
# 11.29.05: Fix escaped newline in live Stochastic order notification; no strategy change.
# 11.29.04: Connect live orders to completed-10m Stochastic BUY and completed-3m Bearish BOS SELL; preserve AUTO/session/risk protections.
# 11.29.01: Add completed-10m Fast Stochastic (14,3) BUY/SELL monitoring for KOR 069500/114800 and USA SOXL/SOXS; observation-only.
# 11.28.12: Add final SPLIT DECISION; require complete daily-stage confirmation plus a completed regular-session 5m retest/reclaim above VWAP. Display-only, no order placement.
# 11.28.07: Publish KOR pre-open direction from multi-horizon K200F + KODEX200 auction context; regular 3m structure/BOS supersedes it, orders remain regular-only.
# 11.28.06: Restore KOSPI200 night-futures contract discovery and 08:00/08:45 pre-open context.
# 11.28.05: Start KOR monitoring pre-open; use KODEX200 indicative auction gap as context while keeping orders regular-session-only.
# 11.28.04: Separate KOR VWAP and USA SOXX ORB signal notifications from AUTO/order execution; preserve technical candidates through order-safety blocks.
# 11.28.03: Remove the 53-bar USA SOXX ORB warmup gate; use EMA20 after 20 bars and EMA50 only as confirmation after 50 bars.
# 11.27.24: Isolate BOS/CHoCH to the active market date; archived prior-session bars remain EMA warm-up only.
# 11.27.23: Compare 1m EMA entry alignment with the latched 5m BOS/CHoCH final direction in QUANT diagnostics.
# 11.27.21: Remove redundant repeated traffic-light banners from Telegram headers.
# 11.27.20: Standardize Telegram headers under TRADE, INVEST and MONITOR purpose/category tags.
# 11.27.19: Record market-first [매매] decision headers in TRADING regardless of observation mode.
# 11.27.18: Preserve dual monitoring on sheet sync, remove orphan restore state, and log KOR completed-3m entry gates.
# 11.27.17: Allow repeated KOR 3m and USA SOXX ORB trade cycles after each prior position is closed.
# 11.27.16: Use completed KOR 3-minute candles for HH/HL, BOS, and afternoon VWAP retests; retain 1-minute source VWAP.
# 11.27.15: Put [USA]/[KOR] at the absolute start of Telegram titles; strip suffix and standalone market labels.
# 11.27.14: Make /rg an independent persistent USA account-wide price-range sell guard, separate from /auto and /exit.
# 11.27.13: Prefix USA EMA trade alerts with [USA] before [매매]; preserve existing KOR title format.
# 11.27.12: Send the KOR 11:30 position review every trading day regardless of AUTO ON/OFF or position; track successful delivery separately from legacy state.
# 11.27.09: Normalize every Telegram title to put [USA]/[KOR] first, split alert labels into a second bracket, and bold the title.
# 11.27.05: Keep KOR VWAP entry-signal evaluation active in AUTO OFF observation mode even with existing/manual KODEX holdings; retain live-order holding guard.
# 11.26.25: Split USA SOXX ORB into 50% morning + 50% NY 11:30 afternoon entry phases; size each phase from USA account equity and keep all exit sells full-quantity.
# 11.27.01: Review KOR morning position at 11:30 KST; exit only on existing stop/profit/VWAP conditions, otherwise keep holding; retain full EOD exit at 15:15.
# 11.26.24: Temporarily restrict all KOR/USA automatic orders to regular exchange sessions only.
# 11.26.21: Correct the built-in FOMC schedule using the Fed's November 12, 2026 revised 2027 calendar.
# 11.26.20: Apply FOMC/CPI/NVDA blackout at the final KIS gate for all USA automatic BUY paths.
# 11.26.19: Harden SOXX ORB stop/event guards, validate deferred adds and report active risk locks.
# 11.26.18: Add USA SOXX ORB two-stop daily lock, 10-minute stop cooldown and FOMC/CPI/NVDA event blackout configuration.
# 11.26.17: Harden USA SOXX ORB risk monitoring on neutral regime and enforce entry cutoff while preserving active-position exits.
# 11.26.16: Route USA REGULAR entries from SOXX ORB instead of the SOXL/SOXS QUANT source.
# 11.26.14: Run independent KOR VWAP and USA QUANT workers concurrently in AUTO mode.
# 11.26.13: Add a dedicated KOR opening-range/VWAP strategy for KODEX 200 and KODEX Inverse; keep USA logic separate.
# 11.26.12: Correct startup trading-policy notice to match AUTO-off default and general-auto availability.
# 11.26.11: Let bare /b select the manual BUY side from the current confirmed market direction.
# 11.26.10: Fetch SOXL DCA FRED series in parallel and use a freshness-limited persistent cache on timeouts.
# 11.26.09: Restore general KOR/USA automatic strategy execution; keep /auto OFF at startup.
# 11.26.07: Add /manual (/man) and /b position guard; pause new SOXL LOOP entries; USA hard stop default 3%.
# 11.26.06: Show per-gate pass/fail lights in SOXL LOOP wait notifications; display-only.
# 11.26.01: Deduplicate unchanged TRADING STATUS logs; throttle repeated RAPID MOVE ENTRY BLOCK logs to 180 seconds.
# 11.25.14: Deduplicate USA PREMARKET first-direction release using successful startup Direction notice.
# Version: 11.25.13
# Version: 11.25.12
# Version: 11.25.11
# Version: 11.25.10
# 11.25.10: Keep the independent SOXL accumulation Telegram report free of market-direction traffic lights.
# 11.25.01: Drive USA observation paper trades from the confirmed direction even when live entry filters/AUTO are blocked; separate regular-close stats, observation notice, and final virtual P&L.
# 11.24.21: Name the exact strategy ETF ticker in countertrend risk-exit Telegram alerts; no order-rule changes.
# 11.24.20: Clarify Rapid Move Guard start/recovery Telegram explanations; no trigger, pause, stability, or order-rule changes.
# 11.24.19: Keep the confirmed 5m EMA as the published trend; use 1m alignment/reversal watch only to gate entries and clarify angle-candidate wording.
# 11.24.18: Restore one startup trend-light notice from the current 5m trend or a fresh same-session saved direction while EMA warm-up is pending.
# 11.24.17: Warm up USA PREMARKET 5m EMA from prior PREMARKET archives; report progress and ETA without counting archived bars as today's confirmations.
# 11.24.16: Retry transient Telegram delivery failures and redact bot tokens from transport exception logs.
# 11.24.15: Replace user-facing 5-minute primary trend wording with the clearer '5분 기준 추세'.
# 11.24.14: Remove only the redundant ACCUMULATION WATCH icon explanation row; retain both title direction lights.
# 11.24.13: Send USA [매매] alerts when same-direction entry readiness changes from WAIT to CONFIRMED, including an explicit observation-mode status.
# 11.24.12: Remove the redundant FLOW WATCH icon explanation line.
# 11.24.11: Show current QUANT direction and each observer event direction as two explicit Telegram title lights.
# 11.24.10: Match the Accumulation absorption-candidate explanation exactly to its two alternative direction tests.
# 11.24.09: Show event-specific price-change and price-position ranges in Accumulation Watch Telegram explanations.
# 11.24.08: Expand Smart Money Flow and Accumulation Watch Telegram alerts with plain-language interpretation, trigger criteria, and score breakdown.
# 11.24.07: Fix QUANT log argument concatenation and show the +/-2.5 degree threshold beside each EMA angle.
# 11.24.06: Clarify QUANT angle lookback periods and completed-bar data counts; display-only.
# 11.24.05: Explain EMA20 angle threshold judgments and the reason for a NEUTRAL QUANT result; display-only.
# 11.24.04: Print 1m and 5m EMA20 angles as separate, explicit lines in the QUANT log; display-only.
# 11.24.03: Publish NEUTRAL when completed 1m EMA conflicts with or cannot confirm the completed 5m primary; retain raw 5m direction for risk logic.
# 11.24.02: FLOW WATCH titles show current USA trend light first and detected flow-direction light second.
# 11.24.01: Emphasize [매매] Telegram titles with aligned 5m EMA20 angle strength tiers; display only.
# 11.23.08: Suppress cached one-shot reversal-watch and countertrend-exit pulses; keep the latched watch and entry block active.
# 11.23.07: Add latched 1m countertrend REVERSAL_WATCH; block new entries until 5m confirmation or 1m realignment.
# Version: 11.23.06
# 11.23.06: Require 1m EMA20 direction to align with 5m primary trend before new entries; report trend and entry direction separately.
# 11.23.05: Add confirmed 1m EMA20 countertrend risk-only exits; retain 5m direction and prohibit reverse-side buys.
# 11.23.03: Add exact 5m EMA aggregation diagnostics; no trend/entry decision changes.
# 11.23.02: Seed USA DAY 5m EMA warm-up with archived prior DAY completed minutes; archive live KIS completed minutes.
# 11.23.01: Fix undefined EMA persistence previous-angle result fields by returning the initialized 1m EMA angle history.
# 11.21.08: Remove legacy USA re-flip delay and long-loss/momentum switch blocker; retain whipsaw and emergency protections.
# Version: 11.21.07
# 11.21.07: Widen USA emergency Hard Stop from 1.00% to 5.00%.
# Version: 11.20.25
# 11.20.25: Seed USA REGULAR EMA20 with same-date PREMARKET completed 1m candles, then continue with REGULAR bars.
# 11.20.24: Widen the EMA20 neutral band to +/-2.5 degrees in every market session; preserve all other direction and trading rules.
# Version: 11.20.23
# 11.20.23: Add observation-only USA DAY Smart Money Flow alerts with one 5-second SOXL quote sample; no order authority.
# Version: 11.20.22
# 11.20.22: Retain the last directional ETF target and display-only last valid EMA angle across session changes and warm-up.
# 11.20.20: Add direction target symbol and event-time KIS quote to TRADING sheet columns D/E.
# 11.20.19: Use a shared +/-2-degree EMA20 direction band across all sessions and matching signal lights.
# 11.20.18: Cache SESSION_EMA Quant results until a new completed 1-minute bar; preserve 2s live monitoring and suppress duplicate QUANT logs.
# 11.20.17: Stop for the day after six completed whipsaws; notify each event and use unified /reset to unlock.
# 11.20.16: Measure EMA20 slope over five completed 1-minute candles in every session.
# 11.20.15: Keep DAY EMA bar keys in NY exchange time after KST session filtering; simplify direction notices and remove obsolete EMA candidate-story processing.
# 11.20.06: Normalize displayed EMA20 rule angles so each existing slope threshold maps to +/-3 degrees.
# 11.20.05: Log EMA20 slope angles and lights using existing KOR/USA trend thresholds.
# 11.20.04: Expire rolling whipsaw counts and reset consecutive escalation during stable completed-bar periods.
# 11.20.03: Persist separate 1m EMA and selected-direction latches while the 5m BOS backup holds reversals.
# 11.20.02: Restore completed 1m EMA5/EMA20 as primary direction; use completed 5m BOS as reversal backup.
# 11.20.01: Add consecutive whipsaw exponential BUY cooldown; stage cap follows MAX_DAILY_TRADES.
# 11.19.11: Add completed 1h HH/HL-LH/LL context to valid-BOS alerts; reference-only.
# 11.19.06: Remove the last legacy 20-bar final-authority references; the 20-bar observer stays read-only.
# 11.19.05: Align all swing-authority labels and use the same two-bar pivot confirmation in the 20-bar observer.
# 11.19.04: Use 30 completed 1m bars for final direction; retain 20-bar observation-only early watch.
# 11.19.02: Verify raw EMA5/EMA20 crosses against 3-5 completed 1m close trends; observation-only under 20-bar swing authority.
# 11.19.01: Select final direction from confirmed HH/HL or LH/LL swing pivots in the last 20 completed 1m bars.
# 11.18.16: Shorten the rolling primary trend from 240 to 180 completed 1m bars; keep 3-bar breakout confirmation and signal deduplication.
# 11.18.15: Allow one same-direction EMA re-entry signal per 240-bar primary-trend phase; suppress repeats until a confirmed primary-side change.
# 11.18.14: Neutral/unknown direction keeps the current position; confirmed primary reversals use verified single-ETF switching; 5m BOS remains exit-only risk management.
# 11.18.13: Select one ETF from a persistent 240-bar primary trend; countertrend EMA moves become pullback observation, not switches.
# 11.18.12: Carry KOR/USA direction, EMA, and structure state across sessions; full engine reset every two market dates.
# 11.18.11: Keep target-market-only legacy candidate latches out of shared runtime snapshots during market reset.
# 11.18.04: Remove NQ/ZN/CL futures filters, external KOSPI/FX snapshots, macro polling, and manual /ai.
# 11.18.03: Remove K200F collection/API and futures-versus-ETF divergence alerts.
# 11.18.02: Use current market direction on SESSION/statistics first lights when known; blue is only the unknown-direction fallback.
# 11.18.01: Normalize Telegram market/candidate lights and terminal candidate yellow.
# 11.17.05: Fix pending sell Telegram string concatenation warning; keep CHoCH warning-only and opposite BOS exit-only.
# Version: 11.16.16
# 11.16.16: Keep multiline field formatting confined to the QUANT diagnostic log; preserve compact REASON for trade alerts.
# 11.14.18: Restore CHoCH sheet-row predicate and guard row-classifier references.
# Version: 11.14.16
# 11.14.16: Remove dormant external-AI schedulers and CHoCH exit-only paths; keep 5m CHoCH observation-only.
# Version: 11.14.06
# 11.14.06: Centralize USA session, regular-start, DAY-close and AFTER-close boundaries as KST instants; keep NY only for exchange dates/source bars.
# Version: 11.14.05
# 11.14.05: Normalize market/session wall-clock comparisons to KST; retain NY only for exchange-date and source-time conversion.
# Version: 11.14.04
# 11.14.04: Fix USA REGULAR auto-order start-time comparison after KST midnight by anchoring to the NY session date.
# Version: 11.14.03
# 11.14.03: Count one BUY and one SELL per position transaction; ignore split fills/retries; set MAX_DAILY_TRADES default to 10.
# 11.13.09: Fix manual /sw USA sell routing to use the shared Bid1/Last policy; verify pending sells by KIS order number and refreshed balance before buying; reset stuck SELLING status.
# Version: 11.13.06
# 11.13.06: Suppress USA session boundary Telegram notices in explicit KOR-only mode; keep KOR notifications and all market calculations unchanged.
# Version: 11.13.05
# 11.13.05: Suppress KOR session boundary Telegram notices in explicit USA-only mode; keep USA notifications and all market calculations unchanged.
# Version: 11.13.04
# 11.13.04: Record confirmed [시작 방향] startup direction notices in Google Sheets TRADING with their message direction; no trading behavior changes.
# Version: 11.13.03
# 11.13.03: Observe bearish EMA5/EMA20 crosses for five completed bars only when EMA20 and confirmed 5m structure remain bullish; diagnostics only.
# Version: 11.13.02
# 11.13.02: Record order pending/rejection/failure/cancellation and stop-loss failures in Google Sheets; retain the same single TRADING audit tab.
# Version: 11.13.01
# 11.13.01: Record EMA-primary 5m CHoCH exit events as separate Google Sheets TRADING rows; keep order and liquidation logic unchanged.
# Version: 11.12.24
# 11.12.24: Send one confirmed current EMA direction to Telegram after process restart; retry failed delivery without duplicate notices or order actions.
# Version: 11.12.23
# 11.12.23: Remove unused USA premarket snapshot polling/history and duplicate Yahoo quote batch; retain KOR premarket snapshots and live USA NQ/SOXX/macro entry-risk filters.
# Version: 11.12.20
# 11.12.20: Use order payload price for sheet audit to safely handle KOR market SELL orders.
# Version: 11.12.13
# 11.12.13: Replace direction-only Telegram alerts with KOR/USA EMA candidate lifecycle stories; keep execution/fill alerts independent.
# Version: 11.12.12
# 11.12.12: Apply the same opposing 60-bar trend gate to KOR and USA; allow with-trend reversals while retaining qualified adaptive FAST exception.
# Version: 11.12.11
# 11.12.11: Enforce opposing 60-bar structure gates on EMA reversals; allow bypass only for a completed, evidence-qualified adaptive FAST reversal.
# Version: 11.12.10
# 11.12.10: Show only the matching GOLDEN CROSS or DEAD CROSS label in the USA EMA early-candidate Telegram title; display-only.
# Version: 11.12.08
# 11.12.08: Use the same evidence-scored EMA FAST-vs-3-completed-bar reversal policy for KOR and USA; remove KOR-only one/two-bar shortcuts.
# Version: 11.12.07
# 11.12.07: Suppress the USA DAY boundary notice while the GAP recovery snapshot is pending, so the resumed latest-direction message is the single user-facing update.
# Version: 11.12.06
# 11.12.06: Preserve all Telegram command replies during the quiet window and send the USA GAP recovery snapshot after the current USA bar/direction calculation.
# Version: 11.12.05
# 11.12.05: After USA KST 07:00~10:00 GAP, send one latest confirmed USA direction status; never replay suppressed messages.
# Version: 11.12.04
# 11.12.04: Recognize the runtime's real 전량체결/부분체결 text plus pending and failed sell-fill verification messages as critical GAP exceptions.
# Version: 11.12.03
# 11.12.03: Keep KIS minute-bar/EMA/BOS/CHoCH processing active during USA GAP; mute routine Telegram notices from KST 07:00~10:00 while preserving manual replies, fills, stops, and failed-order/liquidation alerts.
# Version: 11.11.15
# 11.11.15: Restore EMA5/EMA20 as final direction authority; keep 5m BOS/CHoCH for management only and allow EMA flips independent of BOS bias.
# Version: 11.11.01
# 11.11.01: Color direction labels consistently in logs/Telegram and use EMA520 final direction for Telegram status lights.
# Version: 11.10.27
# 11.10.27: Add traffic-light markers to the previous direction in startup/final direction notices.
# Version: 11.10.26
# 11.10.26: Pass the confirmed EMA event direction directly to Google Sheets TREND_DIRECTION.
# Version: 11.10.25
# 11.10.25: Parse the colored direction transition on trade alerts before snapshotting Google Sheets TREND_DIRECTION.
# Version: 11.10.24
# 11.10.24: Disable the legacy USA resistance-breakout direction override under EMA520 authority; preserve BOS/CHoCH position management and all order-risk protections.
# Version: 11.10.23
# 11.10.23: Remove all 60-bar structure suppression from EMA direction/initial recovery paths.
# Version: 11.10.20
# 11.10.20: Show EMA_PRIMARY_ENTRY events with their actual label and send a non-trading restored-direction startup status.
# Version: 11.10.13
# 11.10.13: Correct startup telemetry wording for EMA-primary direction and KIS-only BOS/CHoCH management.
# 11.10.12: Remove unreachable legacy engines and helpers; retain EMA520 + BOS position-risk path.
# 11.10.11: Fix USA heartbeat log string formatting after EMA-primary display cleanup.
# Version: 11.10.10
# 11.10.10: Publish EMA5/EMA20 as the only final direction engine; keep 5m BOS/CHoCH for management-only exits.
# Version: 11.10.09
# 11.10.09: Suppress only the USA NQ DATA_UNAVAILABLE Telegram notice; preserve NQ checks and all risk/entry logic.
# Version: 11.10.08
# 11.10.08: Harden whipsaw liquidation retries, restrict liquidation to strategy ETFs, and preserve sell/stop protection while blocking new buys.
# 11.09.12: Fix escaped newline and duplicate cross label in USA EMA candidate Telegram alert.
# 11.10.02: Use PHLX ^SOX completed 1m data as USA 5m BOS/CHoCH authority; keep SOXL for KIS DAY entry timing.
# 11.10.01: Remove SNOWBALL SLM news scoring, alerts, cache and background thread; preserve BOS/CHoCH and price-based macro monitoring.
# Version: 11.09.09
# 11.09.09: Require meaningful EMA gaps for two completed bars after a fresh USA EMA cross before sending observation-only candidate alerts.
# Version: 11.09.08
# 11.09.08: Separate 1m price-action overrides from 5m BOS state; block older 5m candles from reversing a newer confirmed 1m direction.
# Version: 11.09.07
# 11.09.07: Stop sending the EMA5/EMA20 Naver cross-briefing composite to Telegram; keep its internal confirmation/gate processing.
# Version: 11.09.06
# 11.09.06: Prefix every outgoing Telegram message with the current market's confirmed BOS direction light; display-only.
# Version: 11.09.05
# 11.09.05: Fix direction-message f-string compilation and allow strong 1m shock evaluation with six completed bars at session open.
# Version: 11.09.04
# 11.09.04: Add completed-1m price-shock CHoCH direction override ahead of slower 5m swing pivots; require range breakout plus next-bar hold or exceptional high-volume impulse while keeping fresh entries gated.
# Version: 11.09.03
# 11.09.03: Confirm bullish CHoCH when a completed 5m close reclaims the active Lower High, including fast V-reversals without an intermediate pivot high.
# Version: 11.09.02
# 11.09.02: Calculate real_flip before the backtest signal audit references it; prevent data_thread UnboundLocalError without changing direction or order gates.
# Version: 11.09.01
# 11.09.01: Add a direction light to rapid-move guard alerts; display-only, all trading gates unchanged.
# Version: 11.08.06
# 11.08.06: Return BOS as the master Quant direction/engine from the start of each cycle; EMA520 remains diagnostics only.
# Version: 11.08.05
# 11.08.05: Preserve completed USA session history for the SOX 15m trend filter when BOS is the live entry authority.
# Version: 11.08.04
# 11.08.04: Always compute KOR EMA50/RSI2 diagnostics for BOS-aligned 2-of-3 entry confirmation; alert only fresh BOS entries.
# Version: 11.08.03
# 11.08.03: Promote completed 5m BOS/CHoCH to sole direction and entry authority; keep SOX DAY confirmation and all order-risk controls.
# Version: 11.08.02
# 11.08.02: Label Google Sheets MARKET_TYPE per message source; stop applying the global GainzAlgo label to every row.
# Version: 11.08.01
# 11.08.01: Add SOX-first USA DAY 15m trend + 5m pullback/BOS entry; preserve existing exits and order-risk gates.
# Version: 11.07.06
# 11.07.06: Classify 5m structure breaks as BOS/CHoCH and recover missed opposite close breaks once.
# Version: 11.07.05
# 11.07.05: Restore local AI score/result initialization after USA Quant-only routing; keep USA direction Quant/BOS-only.
# 11.07.04: Promote ordered completed 5-minute BOS to the final KOR/USA direction; require GainzAlgo entry alignment and persist BOS state.
# 11.07.03: Rename PHLX SOX reports to observation-only market context; remove SOX final/trade-stance wording from /ai and Telegram.
# Version: 11.06.18
# 11.06.18: When PHLX SOX is unavailable/out-of-cycle, live USA Quant direction outranks stale direct-news bias; preserve current-cycle PHLX priority.
# 11.06.16: Allow USA FINAL DIRECTION binary alerts in Google Sheets TRADING and store their exact direction.
# 11.06.15: Consolidate USA direction context internally and send one BULLISH/BEARISH-only final signal to Telegram and Sheets.
# 11.06.14: Include the resolved SOX rationale and SLM SOX news direction/evidence in the heartbeat; normalize release-note line breaks.
# 11.06.13: Refresh cached PHLX SOX direction and SLM SOX news context inside each heartbeat even when GainzAlgo is waiting for a fresh signal.
# 11.06.12: Add 5-minute SOX-first USA direction heartbeat to Telegram and Google Sheets, including current entry-block reasons; keep trade/order signals unchanged.
# 11.06.08: Put GOLDEN CROSS / DEAD CROSS explicitly in USA early EMA alert title.
# 11.06.07: Enforce completed 1-minute CLOSE-only confirmation for legacy swing direction reversals; intrabar high/low touches cannot trigger a cross.
# 11.06.06: Send immediate observation-only USA EMA5/10 and raw EMA5/20 crossover alerts before lagging trend filters; keep final direction and orders unchanged.
# 11.06.05: Unify USA trade-date keys across PREMARKET/REGULAR/AFTER/DAY and apply SOX daily direction only when its trade date matches the active cycle; make SOX direction gate symmetric.
# 11.06.04: Separate prior-session SOX daily context from live intraday direction during USA DAY/AFTER.
# 11.06.03: Add SOX-primary gate to USA BULLISH transitions and countertrend recovery/Gainz entries.
# 11.06.02: Resolve USA forecast with SOX direct-index/news priority; neutral SOX can use only strong semiconductor direct news.
# 11.06.01: SOX-only objective — no SOXX proxy fallback; SOX-first /ai evidence and targeted semiconductor news feeds.
# 11.05.28: Cross-check PHLX SOX direction against SOXL/SOXS ICESEMIT benchmark via SOXX; warn on divergence.
# 11.05.27: Route USA local AI final direction through fresh PHLX SOX index data; macro signals remain secondary.
# 11.05.26: Make live USA direction SOX-first using Yahoo ^SOX PHLX index; NQ/VIX/TNX/oil are secondary context only.
# 11.05.25: Make USA news summaries and Gainz integrated-news direction SOX-first; retain KOR-specific path for KOR mode.
# 11.05.24: Separate SOX semiconductor scoring from broad US-equity sentiment; explicit index/sector weakness outranks generic market tone.
# 11.05.23: Align server release version with the updated SNOWBALL SLM 11.05.23 module.
# 11.05.22: Record session-scoped confirmed Direction changes in Google Sheets even without a trade alert; send a direction-only Telegram when the trade-alert path is not active.
# 11.05.21: Release the first confirmed USA PREMARKET direction once per new session, even when it matches the prior session direction.
# 11.05.17: Let one SNOWBALL SLM thread own hourly Naver collection, scoring, dedupe and combined Telegram reports; signal observer only reads its cache.
# 11.05.16: Use yellow circles for NEUTRAL in SLM reports; preserve scoring and trading behavior.
# 11.05.15: Separate SLM news impact by USA equities, SOX, KOR, GOLD, USD, Treasuries and OIL; keep unrelated asset moves out of stock-market direction.
# 11.05.13: Add dedicated bilingual SNOWBALL SLM news-scoring thread; observation-only, no QUANT/order coupling.
# 11.05.12: Prevent USA DAY GainzAlgo BUY signals from bypassing the 60-bar bearish-structure lock; permit only the existing confirmed 20-bar recovery breakout exception. Preserve SELL and execution risk gates.
# 11.05.11: Add USA DAY-only early BULLISH entry after 2/3 completed-bar reversal confirmation; keep KOR and non-DAY sessions unchanged and retain every execution risk gate.
# 11.05.10: Migrate legacy DAY buffer dates to the prior USA trade date without discarding existing bars.
# 11.05.09: Treat USA PREMARKET as the new trading-day boundary; retain prior data through DAY and remove midnight resets.
# 11.05.08: Retry daily log rotation after an archive/rename failure instead of marking the old file current.
# 11.05.07: Correct date detection and newline handling in server.log rotation.
# 11.05.06: Rotate the active server.log file to dated archives at midnight and retain three days of archives.
# 11.05.05: Use blue for all SESSION notices and yellow for neutral/unknown white-circle status markers.
# 11.05.03: Persist same-day USA early-warning deduplication across server restarts.
# 11.05.02: Deduplicate USA early-reversal and same-direction GainzAlgo Telegram alerts; preserve signal and order behavior.
# 11.05.01: Send explicit, independently tracked KOR/USA session START and END Telegram notices for DAY, PREMARKET, REGULAR, AFTER, and the 08:00~10:00 GAP.
# 11.04.16: Cap USA buys by KIS orderable amount and quantity; refresh buying power and retry once with a smaller size after an insufficient-funds rejection; do not report unknown fill prices as $0.00.
# 11.04.01: Poll USA market loop at 2s, cache duplicate fresh REST quotes, and add observation-only live reversal warnings; confirmed-bar trading/risk gates unchanged.
# 10.31.04: Add full-size USA early BULLISH entry after 2 aligned EMA520 pending bars; preserve final confirmation and risk gates.
# 10.30.09: Route every Local AI request through the paid API key only; remove free-key routing and session limits.
# 10.30.06: Improve AFTER-to-DAY historical pairing audit; expose sample dates and session coverage diagnostics without changing live trading.
# 10.30.05: Exclude incomplete DAY sessions and incomplete REGULAR/AFTER closing bars from the AFTER-to-DAY backtest.
# 10.30.04: Persist USA DAY/REGULAR/AFTER 1-minute SOXL/SOXS bars and add AFTER-to-DAY outcome backtest command; observation only.
# 11.02.01: Add separate per-indicator green/red/neutral dots for daily and fresh intraday USA macro directions.
# 11.01.01: Send the existing Naver AI briefing hourly at HH:01 KST; preserve manual /ai and keep output observation-only.
# 11.03.01: Give any explicitly bearish SOX/Philadelphia Semiconductor Index mention priority over broad-market bullish evidence in Naver briefing classification; observation only.
# 11.03.02: Interpret KOSPI downside/upside drag phrases as KOSPI 200/KODEX 200 direction in Naver briefing; observation only.
# 11.03.07: Remove archived server backups containing live Local AI API code; keep all production AI analysis local-only.
# 11.03.04: Add Reuters/CNBC global market briefing; current runtime analyzes RSS stories locally without any Google AI call.
# 11.03.03: Historical note: Local AI paid API disabled before the complete Google AI removal in 11.03.06.
# 10.30.02: Add completed-bar rapid-move guard to pause automatic entries during sharp moves while retaining independent exits and stops.
# 10.30.01: Reduce GainzAlgo signal delay with a fresh 3-bar breakout and OR volume gate; allow same-direction setups to signal again while retaining cooldown and order/risk gates.
# 10.29.21: Validate AI reason text against fresh SOXL VWAP, SOXL/SOXX momentum, and normalized semiconductor breadth; flag contradictions.
# 10.29.20: Append the running Snowball VERSION to USA PREMARKET session-entry Telegram/summary alerts.
# 10.29.19: Require a successful fresh Naver fetch for confirmation; fix summary extraction and clarify startup observer log.
# 10.29.18: Re-fetch Naver AI market briefing on each fresh GainzAlgo BUY/SELL signal and report directional agreement without changing orders.
# 10.29.17: Keep TRADING sheet MARKET_TYPE as signal-engine identifier; show GAINZALGO_PYTHON for the active default engine.
# 10.29.15: Run GainzAlgo's core BUY/SELL rules locally in server.py; remove webhook dependency and retain Snowball order/risk/stop handling.
# 10.29.12: Add directional colored-circle icons before BULLISH/BEARISH/NEUTRAL tags in Telegram trade-alert titles.
# 10.29.11: Fix forming-bar removal to compare USA bars with New York time and KOR bars with Seoul time; pass market context to all consumers.
# 10.29.10: Show the actual indicator ticker and completed-close basis in EMA5/EMA20 crossover briefings.
# 10.29.09: Distinguish raw EMA5/EMA20 crosses blocked by the EMA20 trend filter from valid Quant cross signals in Naver alerts.
# 10.29.08: Add colored circle indicators to MA5/MA20 crossover direction labels; display-only change.
# 10.29.07: Classify fresh Naver briefing without Google APIs and use it as a cautious confirmation gate on MA5/MA20 reversals; preserve manual /ai API routing.
# 10.29.03: Resolve USA NEUTRAL starts from confirmed completed-bar direction after session data reset.
# 10.29.02: Respect balance-query backoff even when forced, throttle repeated balance requests, retry empty balance responses slowly, and add Samsung prior-close daily-price fallback.
# 10.29.01: Include completed EMA5/EMA20 crossover values and explanatory AI reasons in /ai and observation reports; keep observer results separate from Quant/orders.
# 10.28.10: Restrict automatic Google AI observation to EMA5/EMA20 cross events; enforce a persistent 5-minute cooldown and color-code QUANT reference labels.
# 10.28.09: Scope NQ risk-transition observer triggers to USA sessions while keeping all periodic AI output observation-only.
# 10.28.08: Add Google Local AI observation-only periodic market reports to Telegram; never apply them to Quant or orders.
# 10.28.07: Make manual /ai session-aware; include fresh VIX/VXN/WTI/NVDA data and explicit SOXL/KODEX 200 targets.
# 10.28.04: Send USA session boundary alerts (especially DAY→PREMARKET) through Telegram despite trade-only background suppression.
# 10.27.20: Extend USA automatic trading through NY 20:00 and align extended-hours cutoff/liquidation rules.
# 10.27.18: Keep confirmed USA resistance-breakout direction active until price confirms breakout failure.
# 10.27.17: Add /be and /bu short aliases for manual direction baseline commands.
# 10.27.16: Add /bullish and /bearish baseline commands and synchronize persistent EMA/final signal state.
# 10.27.15: Finalize KOR stale-direction reconciliation and make its completed-bar audit key safe.
# 10.27.14: Prevent stale KOR EMA internal state from changing FINAL direction unless a fresh completed-bar reversal is confirmed.
# 10.27.13: Remove the residual KOR neutral-retry scheduler call and clarify the one-shot pre-open schedule.
# 10.27.12: Limit Local AI requests to manual /ai plus one KOR/USA pre-open call 5 minutes before regular open; disable all other automatic AI rechecks.
# 10.27.10: Remove Local AI approval gates from KOR direction changes; Quant is final, Local AI remains observation-only.
# 10.27.09: Add guarded one-bar KOR EMA5/EMA10 reversal candidates; final direction still requires Local AI approval.
# 10.27.08: Clarify stop-loss monitoring remains active after daily shutdown only while AUTO is ON.
# 10.27.07: Keep hard/soft stop monitoring active after daily trading shutdown; new entries remain blocked.
# 10.27.06: Correct KOR preopen/09:00 status text so AUTO OFF is explicitly included and no obsolete 09:10 fallback is advertised.
# 10.27.05: Remove KOR 09:00-09:10 opening guard; use Samsung 08:59 expected-auction gap sign to choose BULLISH/BEARISH at 09:00 and allow regular trading from 09:00.
# 10.27.04: Evaluate USA observation-mode paper trades on each decision cycle, avoiding missed first entries after restarts and adding NQ/macro entry gates.
# 10.27.03: Add a persistent USA observation-mode virtual trading ledger and show its close-of-regular-session P&L even when AUTO is OFF.
# 10.27.02: Correct Telegram line breaks in the USA regular-close statistics message.
# 10.27.01: Send a USA regular-session close statistics message at NY 16:00 / KST 05:00, including explicit zero-trade status when AUTO is OFF.
# 10.26.04: Fix literal \\n sequences in USA macro stall/recovery Telegram alerts so each bullet renders on its own line.
# 10.26.03: Track KOR observation-mode virtual ETF positions; show one aggregated daily P&L/return only in the market-close observation message.
# 10.26.02: KOR early BEARISH reversal after 2 completed bars meet EMA5/EMA20, close-gap (-0.20%) and 3-bar EMA20-slope (-0.03%) conditions; retain AI approval and long-term structure guard.
# 10.26.01: Use live KOSPI200 futures quote history for KOR 5/15/30/60-minute momentum; frozen premarket snapshots must not reject intraday reversals.
# 10.24.05: Clarify untracked sale reporting and exclude unmatchable excess fills from daily realized-return totals.
# 10.24.04: Correct partial-sell cost basis, persist every fill and calculate daily realized returns from actual sale fills.
# 10.24.03: Report actual buy/liquidation amounts and weighted daily realized return for KOR/USA, including manual trades while /auto is off.
# 10.24.02: Separate market identity (KOR/USA) from engine name; report SESSION_EMA_ANGLE consistently and remove obsolete KOR MAJOR_SWING_3M switch-gate dependency.
# 10.24.01: Add 10Y note-futures/crude high-stall risk filter and a persistent same-trading-day chop circuit breaker; block new entries only, never exits/stops.
# 10.23.09: Allow paid Local AI fallback on USA PREMARKET after a free-key error; keep free-first, USA DAY free-only, and KOR paid fallback restricted to regular hours.
# 10.23.08: Fix the KOR EMA recovery confirmation counter NameError that interrupted the data loop when recovery conditions were met; retain 2-bar recovery and mandatory Local AI approval.
# 10.23.07: Add a KOR two-completed-bar EMA recovery priority review; allow the neutral Major Swing gate only for a strong candidate, while keeping Local AI approval mandatory.
# 10.23.06: Scope the FINAL-direction baseline safeguard to KOR while preserving existing USA startup-baseline behavior; retain KOR same-direction actionable-alert deduplication.
# 10.23.05: Keep the FINAL KOR direction as the reversal baseline while EMA520 internal state contains an unapproved Local AI candidate; prevent duplicate KOR ENTRY-FILTER-ALLOW alerts after an actionable signal was already sent.
# 10.23.04: Release the KOR 60-bar bullish lock after completed-bar short recovery is confirmed, so rebounds do not remain BEARISH until the previous 60-bar high is retaken.
# 10.23.03: Add KOR-only /auto-on Samsung expected-open-gap entry at 09:00; retain the existing 09:10 strategy for gaps inside ±1% or unavailable data.
# 10.23.02: Require a sustained USA 60-bar high breakout before BEARISH→BULLISH; allow three-bar strong downside to bypass the long-uptrend BEARISH lock.
# 10.23.01: End USA after-hours session at NY 18:00 (KST 07:00 DST / 08:00 standard) with liquidation 10 minutes early; protect pending Local AI rechecks during manual /ai.
# 10.22.26: Finalize shared KOR/USA Local AI confidence controls: general 70%, immediate 80%; equality at threshold passes.
# 10.22.24: Share the configurable 70% Local AI state-change threshold across KOR/USA; equality at threshold passes.
# 10.22.23: Make USA Local AI state-change confidence threshold configurable from Google Sheets SETTING; default 70%.
# 10.22.22: Append the free Naver AI briefing to each user-visible AI API result/error message, without extra paid-model calls.
# 10.22.21: Apply symmetric 60-bar trend-structure whipsaw locks to both KOR and USA with market-specific settings.
# 10.22.20: Add symmetric USA uptrend lock so shallow MA20 dips cannot trigger false BEARISH reversals.
# 10.22.19: Lock USA BULLISH reversals during a 60-bar downtrend until a completed-close breakout of the prior 60-bar peak.
# 10.22.18: Remove Google Sheets blank spacer-row insertion and prefix the BOOT sheet message with one space.
# 10.22.17: USA entry gate accepts matching Quant/Local AI directions regardless of confidence; 75% threshold applies only when directions conflict.
# 10.22.16: Enforce >=75% AI approval for KOR reversals and persist AI rejection across restarts.
# 10.22.15: Reduce KOR whipsaws with a 15-bar EMA20 trend filter and guarded opposite-direction confirmation.
# 10.22.12: Bound Local AI requests to 30 seconds, disable SDK retries, and log request start/elapsed time so /ai cannot silently wait for minutes.
# 10.22.11: Reload LOCAL_AI_MODEL from config.json automatically when the file changes, before AI requests.
# 10.22.10: Log config path, raw configured models, selected model, and Snowball version at Local AI startup.
# 10.22.09: Append the Naver AI briefing to manual /ai error notices when Local AI API fails.
# 10.22.08: Show Snowball code version and configured Local AI model in AI summary and error messages.
# 10.22.06: Add a guarded fast USA BEARISH path and allow early EMA20 alignment to bypass the lagging 20-bar trend lock.
# 10.22.05: Display actual free/paid Local AI API provider in AI summaries, USA confirmation notices, and failure messages.
# 10.22.04: Allow USA aftermarket paid Local AI API fallback while keeping USA premarket and other off-hours free-only.
# 10.22.03: Use only the single configured Local AI model across Local AI API and Local AI paths; remove automatic model-version fallback.
# 10.22.02: Preserve the last final USA direction while Local AI confirmation is pending; do not replace it with the EMA engine's internal previous direction.
# 10.22.01: Revalidate delayed USA Local AI retries against fresh completed-bar EMA5/EMA20; cancel weakened or stale candidates.
# 10.21.35: Remove blank rows before trade signals; add a single blank row only before restart [SESSION] records.
# 10.21.33: Ensure the USA early-BULLISH path uses two completed bars even when EMA5/EMA10 candidate confirmation is absent.
# 10.21.32: Allow earlier USA BULLISH reversal when short EMA20 slope turns up; keep BEARISH filter and completed-bar confirmation.
# 10.21.31: Insert one blank TRADING sheet row immediately before each [매매] signal row.
# 10.21.30: Apply a unified completed-bar EMA20 trend gate to KOR and USA; supersede the USA 35-bar bullish breakout gate.
# 10.21.29: Add a KOR-only EMA20 trend gate to reduce opposite EMA5/EMA20 whipsaw reversals.
# 10.21.28: Record AI API failures and USA Quant fallbacks in Google Sheets TRADING as operational exceptions.
# 10.21.27: Align the configured fallback for the USA reversal trend-lookback with the 20-bar default.
# 10.21.26: Measure prior USA downtrend over 20 completed bars so short rebound rallies cannot bypass the 35-bar closing-peak breakout guard.
# 10.21.25: Guard USA bullish reversals during recent downtrends until a 35-bar closing-peak breakout; keep existing Quant fallback on AI errors.
# 10.21.24: NQ futures data unavailable now falls back to Quant for entry gating; independently detected risk-off still blocks SOXL buys.
# 10.21.23: On USA AI request failure, explicitly approve the Quant direction as the configured fallback.
# 10.21.22: Fetch six months of Yahoo daily history before feature generation; fix undefined df in AI confirmation.
# 10.21.21: Apply free-first/paid-on-error to JSON repair calls and expose true Local AI API errors.
# 10.21.20: Use market free Local AI keys first; use paid key only after failure during KOR/USA regular sessions.
# 10.21.19: Fix AI-gate failure notification formatting; retry AI failures once and block unconfirmed USA entries.
# 10.21.17: Guard short EMA520 buffers as warm-up, block new entries while warming, and collect USA DAY bars during KOR mode.
# 10.21.16: Make AI decide KOR/USA direction reversals; use free Local AI outside USA regular hours and fall back to Quant on AI errors.
# 10.21.15: Run stop-loss monitoring during USA AFTER; resolve AUTO monitoring across every tradable USA session and refresh live quotes before AFTER stop decisions.
# 10.21.13: Reject stale/overshot USA resistance breakouts, make each resistance level one-shot per session, and release its one-shot guard only after confirmed failure.
# 10.21.11: Expose freshness for VIX/breadth components, clarify nested QUANT/NQ prompt paths, and remove duplicate snapshot helpers.
# 10.21.05: Use Local AI only during a valid USA regular session; outside it use market-specific free Local AI API only.
# 10.21.02: Use LOCAL_AI_API_KEY_PAYED when Local AI quota is exhausted; suppress noisy background Telegrams and repeated same-direction Local AI releases.
# 10.21.01: Fix stale USA resistance-breakout override; require fresh close crossing, allow EMA-confirmed BEARISH to release the one-shot bullish override.
# 10.20.21: Add completed-1m USA SOXL resistance-breakout candidate; confirm two closes above the prior swing high before early bullish direction.
# 10.20.20: Add cached NQ completed-5m risk monitor; block only USA SOXL new entries on risk-off or stale futures data.
# 10.20.19: Remove EMA60 context; keep EMA5/EMA10 as early candidate and EMA5/EMA20 as final direction confirmation.
# 10.20.17: Prevent NEUTRAL from becoming directional based on EMA alignment alone; recover only a confirmed crossover from completed-bar history.
# 10.20.16: Reconcile missed EMA5/EMA20 crosses after restart/data gaps using opposite completed-bar alignment and guarded confirmation.
# 10.20.15: USA final Local AI entry confirmation; retry disagreement after 60s and block unresolved entries; accept 24-bar EMA warmup.
# 10.20.14: Guard rapid opposite EMA5/EMA20 crosses after a confirmed flip; require 3 aligned completed bars.
# 10.20.13: Replace MA10 direction with EMA5/EMA20 crossover, EMA20 slope filter and completed-bar confirmation.
# 10.20.12: Replace KOR Major Swing and USA Local AI direction engines with one completed-bar MA10 direction engine.
# 10.20.11: Ensure startup replay alerts cannot authorize new entries; retain last trade message/time restoration from 10.20.10.
# 10.20.10: Persist the last successful trade-alert message/time and replay it once after restart only when the live Quant direction still matches.
# 10.20.09: Tune KOR 3-minute Major Swing entry to 0.50% amplitude and 10-bar gap (~30 minutes); synchronize displayed runtime versions.
# 10.20.08: Allow KOR [SESSION] open alerts during warmup; persist successful delivery and recheck 09:10 guard with live time.
# 10.20.07: Re-evaluate KOR entry status after 09:10; resend actionable signals when filters become ALLOW and retry failed Telegram delivery.
# 10.20.06: Send one KOR opening direction alert after 09:10 even if it matches the persisted direction; preserve order/filter gates.
# 10.20.05: Fix KOR Local AI candidate validation NameError by using parsed confidence variable
# 10.20.04: Classify existing Naver briefing as secondary USA Local AI-loop direction signal; preserve 75%/85% reversal safeguards
# 10.20.03: Let KOR QUANT surface switch candidates early; require Local AI approval before final direction/order path
# 10.20.02: Observe KOR QUANT with Local AI after 09:10 and on spaced signal changes; Naver briefing is secondary context
# 10.20.01: Reverse immediately at 85% confidence; confirm 75–84.9% opposite signals after 60 seconds
# 10.19.06: Require at least 75% Local AI confidence before changing USA fixed-trend direction
# 10.19.05: Local AI structure rechecks only on weakening LH, HL breakdown, or failed HH breakout
# 10.19.04: Ask Local AI on confirmed HH/LL structure events as well as the existing ±1.20% move
# 10.19.03: After a live bearish trade alert, track SOXS reference and show SOXS-relative change
# 10.19.02: USA fixed-trend QUANT log labels unused entry filter as DISABLED
# 10.19.01: USA fixed-trend log adds current reference-relative price change percentage
# 10.18.14: KOR 10.18.1 MAJOR_SWING_3M 복원, 국장 개장 가드 09:00~09:09:59 재적용; USA Local AI 추세 유지
# Current engine baseline: KOR/USA EMA510_CANDIDATE + EMA520_CONFIRM 10.21.01
# 10.18.7: USA GREEN_POINT_BREAK_1M 완료 1분봉 기준점 추적 로그 추가
# 10.18.5: KOR도 GREEN 기준 저점 하향 이탈 시 완료 1분봉에서 즉시 BEARISH 전환
# 10.18.4: GREEN pivot 가격 하향 이탈 시 USA 즉시 RED 전환; 기존 BEARISH→GREEN 저점 반등 확인 유지
# 10.18.3: USA 독립 1분 Power Color Regime — 활성 극값 대비 1.20% 역행 + 완료봉 2회 확인으로 RED/GREEN 전환
# 10.18.2: 15분 색상 구간 실험을 완료봉 기준 1분 Power Color Regime으로 대체
# 10.18.1: USA 자동 신규매수 슬리피지 가드 — 넓은 스프레드 진입 차단, 중간호가 지정가 시도, 미체결 취소
# 10.17.01: USA 정규장 반전은 최신 확정 피벗선 돌파/이탈을 각 완료봉에서 재검증; 불합격 시 내부 방향을 FINAL 방향으로 복구
# 10.16.14: USA 이중바닥/FLAT 저점도 중간 저항 재돌파와 0.70% 반등 시 BULL 후보 허용; 2봉 확인 유지
# 10.16.13: USA 일반 BULL에도 저항 +0.05% 돌파 적용 — 추가 +0.30% 제거; HL 및 2봉 확인 유지
# 10.16.11: USA 반대 신호 휩소 수정 — 상승은 HL 구조 + 저항선 0.30% 돌파, 하락은 지지선 0.30% 이탈로 확인; KOR 라인 조건은 유지
# 10.16.10: USA 추세 구조 필터 — 상승 저점 중에는 지지선 이탈 전 하락 전환 차단, 하락 고점 중에는 저항 돌파 전 상승 전환 차단; USA 고정 기준가 필터 제거
# 10.16.09: KOR 고정 기준가 대비 ±0.30% 전환 필터 (USA는 10.16.10에서 구조 기반 필터로 대체)
# 10.16.08: 직전 완료 1분봉 종가 변화율 ±0.30% 사전 필터(10.16.09에서 교체)
# 10.15.06: USA 저점 반등을 관찰 알림으로 분리; 10.15.07에서 실제 방향 전환 조건으로 통합
# 10.15.05: 수동 /ai에 기준가 조회 시각(KST)과 해당 시각 기준 Local AI 방향을 명시하고 가격 시각/게시 시각 혼동 방지
# 10.15.04: 수동 /ai 결과를 핵심 요약으로 정리하고 최신 네이버 AI 브리핑을 같은 결과에 추가; 별도 시작 알림/자동 호출 없음
# 10.15.03: 작은 피벗 필터 강화 — KOR 0.30%, USA 0.40%; 1분 구조의 같은 유형 변화 임계값도 상향
# 10.15.02: USA DAY는 반대 방향 전환 조건을 연속 2개 완료 1분봉으로 재확인해 휩소 완화
# 10.15.01: 개장 10분 유예 종료 기준 알림 제거, USA 1분 구조 반대전환 임계값 0.30% 분리 적용
# 10.14.23: 개장 첫 10분 매매방향 알림 억제, 유예 종료 시 최신 확정 방향을 1회 기준 알림
# 10.14.22: 복원 방향을 KOR 하드게이트에서 별도 인식하고 일반 구조 로그 분기 유지
# 10.14.21: 과거봉 재생에 의한 방향 복원과 실시간 완료봉 전환을 로그/시각에서 분리
# 10.14.20: 핵심 Major Swing 방향이 저장 FINAL 방향과 다르면 CONTINUE라도 방향 상태 즉시 동기화
# 10.14.19: 재시작 후 구조 재계산이 저장 방향과 다르면 HARD GATE가 막지 않고 즉시 동기화
# 10.14.18: 돌파는 완료봉 종가로 확인하고 BULLISH 중 고점대비 종가 하락 시 BEARISH 즉시 재평가
# 10.14.17: BEARISH 상태에서는 최근 LH 돌파로 조기 BULLISH 전환, 완료봉 배치 처리 시 전환 누락 방지
# 10.14.16: 같은 유형 연속 피봇에서 더 극단적인 고점/저점을 갱신해 KOR 낮은 고점 하락전환 지연 개선
# 10.14.16: 개장 워밍업 해제는 1회만 처리하고 거래일 상태 파일에 저장
# 10.14.15: 미국 정규장 시작 10분 전 Local AI AI를 거래일당 1회 자동 호출
# 10.14.14: 동일한 [MODE] 유지 로그를 Google Sheets에서 제외하고 실제 전환만 기록
# 10.14.13: 파일 전용 [SESSION] 재시작/장외 상태 안내도 Google Sheets에 기록
# 10.14.12: Google Sheets TRADING 탭에 [MODE]/[BOOT]/[SYSTEM]/[SESSION] 상태 로그도 기록
# 10.14.11: KOR 구조엔진 교체 시 기존 방향/마지막 완료봉 키를 승계해 전환 하드게이트 고착 방지
# 10.14.10: KOR도 HH/LH 스윙 구조 전환 적용, 미세 스위칭 억제; 기존 3분 진입 필터 유지
# 10.14.09: X 지점 추가 요청 취소 — 10.14.07 USA 스윙 구조 판정 유지
# 10.14.08: USA 구조 판정은 필터에서 탈락한 연속 고점도 별도 추적해 X 위치의 LH 스윙을 포착
# 10.14.07: USA 상승 전환은 직전 유효 봉우리 돌파로 제한하고 날짜 전환 시 구조 상태 초기화 보완
# 10.14.06: USA는 완료 1분봉 스윙 고점 구조로 전환 판단 — HH 돌파 / LH 형성 후 하락 확인, 미세 스위칭 억제
# 10.14.05: 동일 방향 [매매] 중복 알림 차단, 실제 방향 변경은 10분 쿨다운 없이 즉시 알림
# 10.14.15: 일반 AI 자동 호출은 계속 차단하되, USA 정규장 시작 전 Local AI는 거래일당 1회 예외 허용
# 10.14.04: 자동 AI API 호출/장전 분석/불일치 재분석/장마감 복기 중단, /ai 수동 요청만 허용
# 10.14.03: 가드 중 방향 전환 신호는 계속 알리고, 판정 대기 사유가 있을 때 실행 경로만 차단
# 10.14.02: TRADING 시트 신호행을 표준 📌 [매매] 메시지로만 한정해 설명 로그의 오기록 방지
# 10.14.01: 가드 시간에도 [매매] 방향 신호는 전송하고 실제 주문만 차단, TRADING 시트에는 신호/체결만 기록
# 10.13.19: 방향 전환은 완료봉 고가 값으로 즉시 비교하고, 새 고점/저점 갱신 봉은 현재 방향 우선
# 10.13.18: 새 극값 갱신을 우선하고, 완료봉의 반대 방향 움직임이 0.10% 초과일 때 즉시 전환
# 10.13.17: 스윙 반전은 완료봉의 고가/저가로 비교해 종가 기준 지연 없이 즉시 판단
# 10.13.16: 완료 1분봉에서 활성 극값 추적, 0.10% 초과 반대 움직임이면 다음 봉 확인 없이 즉시 방향 전환
# 10.13.15: KOR/USA 공통 빠른 스윙 전환으로 변경, 확정 피벗 변화가 0.10% 초과일 때만 방향 판단
# 10.13.14: NY 시간이 표시되는 세션/워밍업/장마감 안내에 KST를 함께 표시
# 10.13.13: 국장·미장 모두 같은 유형 고점/저점 변화율이 0.10% 미만이면 구조 방향 신호에서 제외
# 10.13.12: 방향성 텔레그램을 [매매]로 통일하고 PREMARKET/BASELINE/START STATUS 중복 알림 제거
# 10.13.11: USA PREMARKET 반대 후보는 구조 확인 후 전환, 저장된 방향만으로 현재 상태 알림하지 않음
# 10.13.10: Entry Filter WAIT 상태에서 비전역 PRE-FLIGHT 차단이 보유 포지션 청산까지 막지 않도록 수정
# 10.13.09: KOR/USA Entry Filter WAIT를 신규진입 차단에 공통 적용하되 반대 포지션 청산은 허용
# 10.13.08: 개장 워밍업 첫 [매매 타이밍] 이후 같은 날 [SERVER START STATUS] 중복 알림 차단
# 10.13.07: TRADING 시트 새 로그 행에 직전 행 메시지를 복사하지 않아 서로 다른 방향/시각의 이벤트가 한 행에 섞이는 문제 수정
# 10.13.06: KOR 정규장 09:00~09:09도 USA와 동일하게 10분 계산 전용, Telegram/AI 재분석/주문 억제 후 첫 방향 1회 알림
# 10.13.05: 개장 워밍업 10분 중 수동/자동 주문 경로도 차단해 무음 구간의 주문 실행 방지
# 10.13.04: 워밍업 종료 시 첫 방향 신호와 서버 시작 상태 알림이 중복되지 않도록 정리
# 10.13.03: USA 정규장 첫 10분은 Quant 내부 계산만 수행, Telegram/자동주문 억제 후 NY 09:40 현재 방향 1회 신호
# 10.13.02: USA 정규장 개장 직후 5분 워밍업 적용 — 신호/분석/자동주문은 NY 09:35부터 시작
# 10.13.01: USA 정규장 반대방향 확인봉 키를 행 인덱스에서 실제 minute_key로 변경해 FLIP_CONFIRM 0/2 고착 수정
# 10.10.06: NY 20:00 이후 CLOSED 판정 통일, 장외의 잘못된 DAY/PREMARKET 기준 알림 방지 및 주말 세션 안내 수정
# 10.10.05: BOOT 행도 스레드 시작 시점의 방향/시간을 캡처해 부팅 뒤 첫 신호가 부팅 상태처럼 기록되는 문제 수정
# 10.10.04: Google Sheets TRADING 행은 비동기 저장 시점이 아닌 이벤트 발생 시점의 Quant 방향/시장 타입을 기록
# 10.10.03: 최신 Local AI 중립 결과만 비교 기준으로 허용하고 장전/KOR의 기존 유효 방향 검사는 유지
# 10.10.02: AI↔Quant 비교는 최신 Local AI 재분석 결과를 우선 사용하고 같은 비교 조합의 중복 재분석을 억제
# 10.10.01: USA 정규장 반대방향 전환은 완료 1분봉 2회 확인 후 확정, 4/5 Deep Reversal은 빠른 전환 예외
# 10.09.19: USA DAY/PREMARKET 세션 전환 시 버퍼/추세상태 리셋 제거, 직전 방향 기준 알림 및 반대 방향 전환만 알림
# 10.09.18: USA DAY/PREMARKET 세션 시작 때 직전 방향을 1회 재알림, 같은 방향 반복 억제, 반대 방향만 전환 알림
# 10.09.17: 서버 시작 후 현재 확정 방향을 Telegram으로 1회 전송하고 세션 시작 알림과 중복 방지
# 10.09.16: USA DAY/PREMARKET 세션 리셋 후 첫 확정 BULLISH/BEARISH 신호를 세션당 1회 Telegram 전송
# 10.09.15: 세션 리셋 시 저장 버퍼 행 형식 방어
# 10.09.14: USA DAY(10:00 KST)·PREMARKET(세션 시작)마다 신호/구조/가격버퍼 초기화 후 새 세션만 재판정
# 10.09.13: USA DAY/AFTER 세션도 구조 분석에 포함 — 장외 구간 데이터 필터 오류 수정
# 10.09.12: 3분봉 진입 필터 이력 분리 저장 + 구조 로그의 완료 확인시각 추가
# 10.09.11: KOR/USA 시장구조 HH/LH/HL/LL은 완료 1분봉으로 판단, 진입 확인층은 기존 3분봉 유지
# 10.09.10: USA Lower High 신호 추가 조기화 — 3분봉 pivot 오른쪽 확인봉 2개→1개로 단축
# 10.09.09: USA Lower High 조기 감지 — 3분봉 pivot 오른쪽 확인봉 4개→2개로 단축
# 10.09.08: AUTO에서 국장 휴장 시 미장으로 전환 + 휴장 반복 로그 제한
# 10.09.07: USA 5분·10분 누적 급락을 조기 반전 감지에 추가
# 10.09.06: Local AI AI 분석 기준가에서 SOXL/SOXS 가격을 각각 별도 줄로 표시
# 10.09.05: AI 재분석 중 방향전환 대기열 + Local AI 결과 직렬화 + 장전 AI 비교 생략 사유 로그
# 10.09.04: Quant와 장전 Local AI AI 방향 불일치 시 주문은 유지하고 Local AI 재분석+Telegram 보고
# 10.09.03: USA AI 분석에 SOXL·SOXS 기준가와 목표가/예상 변동률을 동시에 표시
# 10.09.02: 미국 10년물 국채금리(^TNX) 실측값/변화폭을 KOR·USA AI 분석에 추가
# 10.09.01: 실시간 방향/주문에서 AI 게이트 제거 + USA 정규장 시작 상태 1회 알림
# 10.08.12: USA 방향전환 Telegram에도 10분 재전환 쿨다운 적용
# 10.08.11: 실제 KOR 방향전환 Telegram 중복방지 오류 수정 — 당일 재전환도 알림
# 10.08.10: 일시적 NEUTRAL의 상태저장 덮어쓰기 방지 + 마지막 방향 우선 복원
# 10.08.09: 프로그램 재시작 시 복원된 이전 시장 방향을 Telegram으로 1회 알림
# 10.08.08: Telegram [매매 타이밍] 일일 횟수 제한 제거 + KOR 일시적 NEUTRAL 상태 안정화
# 10.08.07: Telegram은 [매매 타이밍]만 전송. SERVER START STATUS / BUY SIGNAL은 로그에만 기록
# 10.08.05: 사용하지 않는 구형 장전 엔진 로그/표시 문구 제거. 현재 MAJOR_SWING_3M 기준으로 통일
# 10.08.04: Local AI AI 전체 분석 메시지를 날짜별 server 로그에 원문 그대로 보존
# 10.08.03: USA 장전 AI 1회 저장 + 정규장 신규 Quant 전환 시 AI 70% 이상 일치 검증. 불일치 시 자동매매만 차단
# 10.08.01: USA PREMARKET→REGULAR 신호 연속 유지. 정규장 OPEN RESET 제거 + 동일 신호 재매매 방지
# 10.07.04: [매매 타이밍] 중복/재전환 방지 + 상태 영속화
# 10.07.03: KOR EARLY STRUCTURE 감지 함수의 누락된 except 보완 — SyntaxError 수정
# 10.07.02: KOR EARLY STRUCTURE REVERSAL 추가 — 1분 완료봉의 HL/LH + 단기 BOS로 초기 반전 선행 감지
# 10.06.16: 동일 방향/주문실패 반복으로 인한 중복 매매 타이밍 Telegram 알림 차단
# 10.06.12: MARKET STRUCTURE 로그를 고점/저점 이모지 형식으로 가독성 개선 (매매 로직 변경 없음)
# 10.06.11: MARKET STRUCTURE NEUTRAL 사유를 구조 데이터 부족/미확정으로 구분 표시
# 10.06.10: USA PREMARKET에서도 QUANT 방향판단을 수행하고 자동매매만 REGULAR에서 허용
# 10.06.04: USA 자동매매 시작시각을 정규장 개장 후 기준으로 조정
# 10.06.07: USA 자동매매 시작시각 22:30 KST로 조정
# 10.05.04: KOR SWITCH는 Major Swing 3M 구조 BREAK 확정시에만 허용하는 이중 안전장치
# 10.05.03: KOR 실제 SWITCH 이후 1/3/5/10/15/30분 성과 수집 강화
Full Telegram Bot + Emoji Logs + Google Sheets (SETTING / TRADING)
중복 log print 문 수정
1분봉 HH/HL/LH/LL 구조 판단 + 3분봉 진입 확인
"""

# 10.28.06: Clarify restored direction and label the old judgment as historical; keep direction in the trade title.
# 10.28.05: Add the current direction to standard Telegram trade titles, including restart-restored alerts.
# 11.03.10: Fix provider-name and URL-line sanitization in Telegram output.
# 11.03.09: Show only final BULLISH/BEARISH conclusion in global shift alerts; strip Local AI wording and standalone URLs from Telegram.
# 11.03.08: Display Naver briefing publication date and time separately from briefingDate/briefingHour; show hour-only values without inventing minutes.
# 11.04.03: Add a guarded 20-completed-bar USA bullish recovery path to reduce late reversals; preserve all downstream order/risk gates.
# 11.04.04: Notify Telegram once when local-news direction is first established; keep same-direction repeats quiet.
# 11.04.05: On monitor startup, send one catch-up direction alert when a persisted local baseline has never been notified.
# 11.04.06: Deliver important Reuters/CNBC headlines independently of direction changes, omit article URLs, and remove Local AI names from Telegram text.
# 11.04.07: Combine fresh Naver, Reuters, and CNBC sentiment in GainzAlgo alerts; observation-only, orders unchanged.
# 11.04.08: Show SOXL/SOXS live 60-second move alongside KIS daily change vs prior close in early-reversal alerts.
# 11.04.09: Put green/red direction markers on short-term, daily, and completed-bar directions; clarify countertrend rebound wording.
# 11.04.10: Suppress repeated early-warning alerts until the 60-second move has reset and stayed calm for 30 seconds.
# 11.04.11: Keep a fixed server_current.log symlink following the daily server_YYYYMMDD.log archive for uninterrupted tailing.
# 11.04.12: Rename the stable log symlink to server.log and safely remove the legacy server_current.log symlink.
# 11.04.13: Retain only today and yesterday dated log files; clean older archives once per date.
# 11.04.14: Enable automatic trading in every USA session except the KST 08:00~10:00 gap; liquidate before DAY close.
# 11.04.15: Use Naver briefings only when their verified publication date/time is within 60 minutes; suppress missing/stale briefing alerts and analysis.
# 11.10.28: USA early EMA alerts are re-armed only by a fresh primary EMA5/EMA20 cross.
# 11.10.29: Reorganize non-runtime utilities; preserve production imports and trading behavior.
# 11.11.01: Add correct traffic lights to all logged/Telegram direction labels; keep trade and order logic unchanged.
# 11.11.02: Add persistent /exit on/off control and /range-/rg absolute-price liquidation for USA strategy holdings.
# 11.11.03: Remove pre-/exit buy-state snapshot restoration; /exit off now directly disables the control and allows buys.
# 11.11.04: Align the Telegram /help header with the current code version.
# 11.11.05: Make /range and /exit strictly runtime-only; remove all file persistence/restoration and clear the range on /exit off.
# 11.11.06: Make bare /exit a status-only query; require explicit /exit on or /exit off to change state.
# 11.11.07: Remove EMA5/EMA20 minimum separation margins from golden/dead cross detection; retain completed-bar confirmation.
# 11.11.08: Fix the EMA gap helper docstring after the zero-margin update.
# 11.11.14: Reset final direction on market-mode switch and compare alerts against prior final, not stale EMA memory.
# 11.11.16: Resolve final direction by the newest confirmed EMA cross or BOS/CHoCH event.
# 11.11.17: Require a valid EMA baseline before structural events can create trade actions.
# 11.12.01: Require 3 completed 1m bars for opposite-direction USA FAST EMA reversals; prevent FAST from bypassing whipsaw confirmation.
# 11.12.02: Score USA FAST reversals from completed-bar impulse, ATR, RVOL, 5-bar breakout, EMA slopes and recent flips; end KIS AFTER at KST 07:00 without extension.
# 11.14.13: explain the real trade-entry hold reason and use the EMA pre-cross direction in transition alerts.
# 11.14.19: Added 5m swing countertrend veto; superseded and removed in 11.16.14 so confirmed EMA520 direction cannot be rolled back.
# 11.14.20: TRADING sheet stores only verified BUY/SELL fill history; exclude signals, requests, status and system rows.
# 11.14.23: Fix duplicated session-order conditions causing IndentationError in execute_time_allowed.
# 11.16.01: Restore EMA [BUY SIGNAL] and [매매] decision rows to Google Sheets TRADING.
# 11.23.03: Add exact 5m EMA aggregation diagnostics; do not change trend or entry decisions.
VERSION = "11.30.17"
# ============================================================
# 🧪 강제 테스트 시장
# OFF = 정상 운영
# KOR = 한국장 강제 테스트
# USA = 미국장 강제 테스트
# ============================================================
FORCE_TEST_MARKET = "OFF"
# ==============================================================================
# 1. Imports
# ==============================================================================
import os
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
import math
import sys
import time
import json
import re
import socket
import threading
import traceback
import hashlib
from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo
from rapid_move_direction import classify_rapid_move_direction
from telegram_direction_light import (
    format_direction_labels,
    infer_telegram_market,
    normalize_telegram_direction,
    prepend_telegram_direction_light,
    normalize_telegram_market_title,
    normalize_telegram_category_title,
    resolve_telegram_final_direction,
)
from telegram_html import escape_telegram_html
from smart_money_flow import SmartMoneyFlowDetector, format_flow_watch_header
from accumulation_engine import AccumulationEngine

# 11.30.14: Legacy Quant/EMA stays read-only for diagnostics. The independent
# KOR/USA market-regime score is the only automatic entry/reversal direction authority.
# The 3-minute Bearish BOS observer is exit-only; end-of-day liquidation remains mandatory.
MAIN_SIGNAL_SOURCE = "SESSION_EMA"
# 11.30.03: One shared live-entry authority for KOR and USA.
BOS_PRIMARY_ENTRY_ENABLED = False
STOCHASTIC_MONITOR_ONLY = True
# 11.30.08: One fixed-time daily direction decision is the only automatic entry authority.
FAST_STOCHASTIC_PRIMARY_TRADE_ALERT_ENABLED = True
# 11.30.12: All automatic direction and entry decisions are owned by the
# independent one-minute market-regime scorer. EMA/Stochastic/BOS do not open
# or reverse positions; completed 3-minute Bearish BOS remains exit-only.
MARKET_REGIME_TRADING_ENABLED = True
MARKET_REGIME_REVERSAL_CONFIRM_MINUTES = 2
MARKET_REGIME_EVALUATION_INTERVAL_SEC = 60.0
_GAINZALGO_LOCAL_STATE = {}
_GAINZALGO_LOCAL_STATE_LOCK = threading.RLock()

# Telegram command replies are isolated to the polling thread so background alerts
# cannot accidentally inherit the manual-command bypass during USA GAP.
_TELEGRAM_THREAD_CONTEXT = threading.local()

# 10.01.14: keepalive / Google Sheets 보호 상태.
MODE_KEEPALIVE_LOG_INTERVAL_SEC = 300
EVENT_KEEPALIVE_LOG_INTERVAL_SEC = 300
_LAST_MODE_KEEPALIVE_LOG = {}
_LAST_EVENT_KEEPALIVE_LOG = {}

# Google Sheets API 429 보호 상태.
SHEET_QUOTA_COOLDOWN_SEC = 90.0
SHEET_QUOTA_BLOCK_UNTIL = 0.0
SHEET_QUOTA_LAST_LOG_TS = 0.0
SHEET_QUOTA_LOCK = threading.Lock()

# 10.01.15: 아래 런타임 상태가 없으면 log_to_all / 장전 / 괴리 / EARLY REVERSAL이
# NameError로 죽어서, 신호 루프가 주문 전에 반복 중단된다.
SHEET_LOG_DEDUP_TTL_SEC = 60.0
SHEET_LOG_DEDUP = {}
SHEET_LOG_DEDUP_LOCK = threading.Lock()
SHEET_LOG_INSERT_LOCK = threading.Lock()

TRADING_STATUS = {
    "state": "WAIT",
    "ticker": "",
    "side": "",
    "attempt": 0,
    "filled_qty": 0.0,
    "last_update": 0.0,
}
LAST_TRADING_STATUS_LOG_TS = 0.0
LAST_TRADING_STATUS_LOG_SIGNATURE = None
TRADING_STATUS_LOG_INTERVAL_SEC = 30.0

# 10.05.03: 실제 KOR SWITCH 이후 사후 성과 관측 상태.
# 매매/주문에는 전혀 관여하지 않으며, 실제 SWITCH마다
# 목표 종목의 1/3/5/10/15/30분 수익률과 MAE/MFE를 수집한다.
KOR_SWITCH_POST_OBSERVATIONS = []
KOR_SWITCH_POST_OBSERVATION_MAX = 20
KOR_SWITCH_POST_MILESTONES_MIN = (1, 3, 5, 10, 15, 30)

import numpy as np
import pandas as pd

from snowball_gainz_context import (
    build_completed_5m_context,
    should_release_first_session_direction,
)
from usa_direction_state import resolve_usa_quant_direction
from sell_balance_verification import observe_sell_balance_snapshot
from bos_direction_state import (
    apply_bos_final_direction,
    evaluate_bos_break_quality,
    evaluate_bos_structure,
    evaluate_three_vote_swing_direction,
    evaluate_price_action_shock,
    evaluate_bos_secondary_entry_filter,
    is_bos_entry_allowed,
    is_bos_entry_trigger,
    normalize_bos_direction,
    completed_5m_bar_close_key,
    is_5m_bar_close_after_minute,
    is_minute_key_after,
    minute_key_to_kst,
    minute_key_elapsed_minutes,
    resolve_effective_bos_direction,
)
from ema_primary_bos_manager import calculate_atr_percentage_context, calculate_adaptive_ema_angle_threshold, classify_ema20_angle_direction, classify_ema_direction_alignment, classify_ema_trend_persistence, update_ema_direction_confirmation, ema_pct_slope_angle_degrees, ema_slope_rule_angle_degrees, ema_angle_signal_light, resolve_ema_primary_bos_actions, update_ema_whipsaw_state, is_ema520_gap_actionable, update_final_direction_event_state, evaluate_adaptive_fast_reversal, evaluate_countertrend_structure_gate, build_ema_telegram_evidence, build_ema_angle_strength_title, update_bullish_dead_cross_watch, update_ema520_cross_verification, resolve_trade_alert_previous_direction, classify_bos_ema_relation, apply_5m_direction_backup, update_primary_trend_state, update_primary_direction_signal_latch, update_20bar_swing_structure_state, update_30bar_swing_structure_state, evaluate_one_hour_structure_context, evaluate_swing_entry_observation, update_ema_reversal_watch, update_ema_countertrend_risk_exit, resolve_ema_published_direction, build_bos_authority_quant_reason, resolve_bos_trade_decision
from usa_market_time import (
    format_usa_ny_kst_time_label,
    format_usa_kis_bar_time,
    usa_kis_bar_timezone,
    usa_exchange_clock_to_kst,
    usa_kst_window_for_exchange_clock,
    usa_session_from_kst,
    usa_regular_session_bounds_kst,
    usa_regular_auto_trade_start_kst,
    is_usa_daymarket_close_window_kst,
    usa_daymarket_close_window_label_kst,
    is_usa_after_market_close_window_kst,
    usa_after_market_close_window_label_kst,
)
from strategy_liquidation import strategy_sell_retry_prices
from soxl_accumulation_watcher import SOXLAccumulationWatcher, format_soxl_accumulation_alert
from dual_market_routing import (
    resolve_dual_market_auto_mode,
    should_run_kor_vwap_worker,
    normalize_sheet_current_mode,
)
from market_regime_strategy import (
    SOXX_CONSTITUENTS as MARKET_REGIME_SOXX_CONSTITUENTS,
    SOXX_WEIGHTS_AS_OF as MARKET_REGIME_SOXX_WEIGHTS_AS_OF,
    fetch_kor_bluechip_snapshots,
    fetch_usa_market_snapshot as fetch_usa_market_regime_snapshot,
)
from market_regime_strategy import analyze_trend as analyze_market_trend


def kor_vwap_default_state(session_date=""):
    """Minimal KOR flow/FX history state retained for the Decision Engine input collector."""
    return {
        "version": 1,
        "session_date": str(session_date or ""),
        "minute_bars": [],
        "history_gap": False,
        "preopen_context": None,
        "position": None,
        "overnight_position": False,
        "flow_history": [],
        "flow_last_poll_ts": 0.0,
        "flow_status": "NOT_COLLECTED",
        "fx_points": [],
        "fx_last_poll_ts": 0.0,
        "state_load_error": False,
    }


def kor_vwap_reset_for_session(state, session_date):
    """Reset KOR market-input history for a new session while preserving old holdings."""
    current = dict(state or kor_vwap_default_state())
    new_date = str(session_date or "")
    if current.get("session_date") == new_date:
        current.setdefault("minute_bars", [])
        current.setdefault("flow_history", [])
        current.setdefault("fx_points", [])
        return current
    next_state = kor_vwap_default_state(new_date)
    old_position = current.get("position")
    if isinstance(old_position, dict) and _safe_float(old_position.get("qty"), 0.0) > 0:
        next_state["position"] = dict(old_position)
        next_state["overnight_position"] = True
    next_state["state_load_error"] = bool(current.get("state_load_error", False))
    return next_state


def kor_vwap_analyze_usdkrw_series(points, now_ts, max_age_sec=300.0):
    """Return a fresh USD/KRW completed-minute trend snapshot for KOR scoring."""
    clean = []
    for item in points or []:
        if not isinstance(item, dict):
            continue
        timestamp = _safe_float(item.get("timestamp"), None)
        close = _safe_float(item.get("close"), None)
        if timestamp is not None and close is not None and close > 0:
            clean.append((float(timestamp), float(close)))
    clean.sort(key=lambda item: item[0])
    if not clean:
        return {"status": "DATA_WAIT", "down_stable": False, "up_stable": False,
                "last": None, "points": []}
    latest_ts, latest = clean[-1]
    age = max(0.0, float(now_ts) - latest_ts)
    recent_15 = [item for item in clean if latest_ts - item[0] <= 15 * 60]
    recent_5 = [item for item in clean if latest_ts - item[0] <= 5 * 60]
    trend = analyze_market_trend([value for _, value in clean[-240:]])
    if age > float(max_age_sec) or len(recent_15) < 8 or len(recent_5) < 3 or not trend.get("ready"):
        return {
            "status": "STALE_OR_INSUFFICIENT", "down_stable": False, "up_stable": False,
            "last": latest, "age_sec": age, "sample_count_15m": len(recent_15),
            "trend": trend, "trend_score": trend.get("trend_score"), "points": [
                {"timestamp": ts, "close": value} for ts, value in clean[-180:]
            ],
        }
    first_15 = recent_15[0][1]
    change_15 = (latest / first_15 - 1.0) * 100.0
    five_min_values = [value for _, value in recent_5]
    five_min_range = (max(five_min_values) / min(five_min_values) - 1.0) * 100.0
    stable = five_min_range <= 0.08
    return {
        "status": "READY",
        "down_stable": bool(change_15 <= -0.02 and stable),
        "up_stable": bool(change_15 >= 0.02 and stable),
        "last": latest, "age_sec": age,
        "change_15m_pct": change_15, "range_5m_pct": five_min_range,
        "stable_5m": stable, "sample_count_15m": len(recent_15),
        "trend": trend, "trend_score": trend.get("trend_score"),
        "points": [{"timestamp": ts, "close": value} for ts, value in clean[-180:]],
    }


from decision_engine import DECISION_ENGINE
from usa_sox_trend_strategy import evaluate_usa_sox_trend_pullback
from fast_stochastic import (
    build_completed_10m_bars, build_completed_3m_bars,
    calculate_fast_stochastic_10m, detect_bearish_bos_3m,
    summarize_nxt_premarket_quotes,
)
import requests
import gspread
from google.oauth2.service_account import Credentials

# 11.10.02: Runtime-only cache; DataFrames are deliberately kept outside LIVE_CONFIG persistence.

# 표준 출력 라인 버퍼링
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)

print("\n\n\n\n\n")
print(f"🚀 [SYSTEM] Starting WaveEngine Control System ({VERSION})...\n")
print(f"🧪 [TEST] FORCE_TEST_MARKET={FORCE_TEST_MARKET} (기본 OFF)")


# ==============================================================================
# 2. Paths & Constants
# ==============================================================================
SYS_DIR = "/Users/wirex/src/trading"
GLOBAL_NEWS_STATE_PATH = os.path.join(SYS_DIR, "global_news_market_state.json")
GLOBAL_NEWS_LOCAL_STATE_PATH = os.path.join(SYS_DIR, "global_news_local_state.json")
GLOBAL_NEWS_MONITOR_POLL_SECONDS = 180
GLOBAL_NEWS_DIRECTION_ALERT_MIN_CONFIDENCE = 70.0
CONFIG_PATH = os.path.join(SYS_DIR, "config.json")
STATE_PATH = os.path.join(SYS_DIR, "trading_state.json")
# 로그는 데이터 폴더와 분리해 ~/src/trading/logs 에 날짜별로 보관
LOG_DIR = os.path.join(SYS_DIR, "logs")
# server.log is the active file; completed days are archived as server_YYYYMMDD.log.
LOG_ACTIVE_FILE = os.path.join(LOG_DIR, "server.log")
LOG_RETENTION_DAYS = 3
_LOG_ACTIVE_DATE = None
_LOG_LAST_RETENTION_CLEANUP_DATE = None
_LOG_FILE_LOCK = threading.Lock()
SERVICE_ACCOUNT = os.path.join(SYS_DIR, "service_account.json")
TRADE_JOURNAL_PATH = os.path.join(SYS_DIR, "trade_journal.json")
MANUAL_POSITION_STATE_PATH = os.path.join(SYS_DIR, "manual_position_state.json")
MANUAL_POSITION_STATE_LOCK = threading.RLock()
RANGE_GUARD_STATE_PATH = os.path.join(SYS_DIR, "range_guard_state.json")
RANGE_GUARD_STATE_LOCK = threading.RLock()
RANGE_GUARD_PENDING_TICKERS = set()
OBSERVATION_TRADE_JOURNAL_PATH = os.path.join(SYS_DIR, "observation_trade_journal.json")
SOXL_ACCUMULATION_STATE_PATH = os.path.join(SYS_DIR, "soxl_accumulation_state.json")
SOXL_ACCUMULATION_STATE_LOCK = threading.RLock()
# Legacy path retained only to migrate a pre-existing verified holding once.
USA_SOXX_ORB_STATE_PATH = os.path.join(SYS_DIR, "usa_soxx_orb_state.json")
FAST_STOCHASTIC_TRADE_STATE_PATH = os.path.join(SYS_DIR, "fast_stochastic_trade_state.json")
MARKET_REGIME_STATE_PATH = os.path.join(SYS_DIR, "market_regime_state.json")
MARKET_REGIME_STATE = None
MARKET_REGIME_STATE_LOCK = threading.RLock()
USA_MARKET_REGIME_RUNTIME = {"snapshot": None, "fetched_at": 0.0}
USA_MARKET_REGIME_FETCH_LOCK = threading.Lock()
KOR_MARKET_REGIME_RUNTIME = {"snapshot": None, "fetched_at": 0.0}
KOR_MARKET_REGIME_FETCH_LOCK = threading.Lock()
USA_SOXX_ORB_STATE_LOCK = threading.RLock()
SOXL_DCA_FRED_CACHE_PATH = os.path.join(SYS_DIR, "soxl_dca_fred_cache.json")
KOR_VWAP_STATE_PATH = os.path.join(SYS_DIR, "kor_vwap_strategy_state.json")
KOR_VWAP_STATE = None
KOR_VWAP_STATE_LOCK = threading.RLock()
# Prevent the AUTO KOR worker and explicit /mode kor path from processing the same KOR state concurrently.
KOR_VWAP_ENGINE_LOCK = threading.RLock()
KOR_VWAP_DAILY_RANGE_CACHE = {}
SOXL_DCA_FRED_CACHE_MAX_AGE_DAYS = 10
USA_OBSERVATION_TRADE_JOURNAL_PATH = os.path.join(SYS_DIR, "usa_observation_trade_journal.json")
TRADE_JOURNAL_MAX_TRADES = 200
BUFFER_FILE = "usa_buffer.json"

# 관망 모드 (실제 주문 차단, 신호만 텔레그램 알림)
OBSERVATION_MODE = True
# 임시 정책: /auto on 이어도 양 시장 정규장에서만 자동 주문을 허용한다.
# False로 바꾸면 기존의 비정규장 자동매매 제한 없는 정책으로 복귀한다.
AUTO_TRADE_REGULAR_SESSION_ONLY = True
# 서버 시작 기본값: 엔진은 가동하지만 자동매매는 OFF(관망)로 시작한다.
# /auto on 으로 신규 자동매매를 명시적으로 활성화한다.

# 휴장일/장외 테스트용 강제 실행 모드
# OFF = 실거래 시간 규칙 그대로
# KOR = 휴장일에도 KOR 엔진을 강제 실행(데이터가 제공되는 경우)
# USA = 휴장일에도 USA 엔진을 강제 실행(데이터가 제공되는 경우)
# ※ 평소에는 OFF. KOR/USA 지정 시 휴장/장외 테스트를 강제합니다.
# 실제 주문 차단 여부는 기존 매매 제어 로직을 따르며, 관망모드는 사용하지 않습니다.
# FORCE_TEST_MARKET = "USA"
# FORCE_TEST_MARKET = "KOR"

# 매매 타겟 종목
KOR_LEV, KOR_INV = "069500", "114800"
USA_LEV, USA_INV = "SOXL", "SOXS"

# 컬럼 인덱스 (구글 시트)
COL_DECI, COL_SUMM = 13, 14

# KIS API 호출 간격 (초)
KIS_MIN_REQUEST_INTERVAL = 0.5

# 11.04.01: USA data loop target cadence (quotes are separately throttled/cached).
USA_DATA_LOOP_INTERVAL_SEC = 2.0
# 11.20.23: One extra current-price sample for flow observation during USA DAY only.
SMART_MONEY_FLOW_POLL_INTERVAL_SEC = 5.0
USA_EARLY_WARNING_MIN_MOVE_PCT = 0.20
USA_EARLY_WARNING_LOOKBACK_SEC = 60.0
USA_EARLY_WARNING_PRICE_STALE_SEC = 8.0
USA_EARLY_WARNING_STATE = {}

# 손절 후 기본 쿨다운 (초)
STOP_LOSS_COOLDOWN_SEC = 30


# ==============================================================================
# 3. Global State
# ==============================================================================
CURRENT_MODE = "KOR"          # "KOR" | "USA" | "NONE"
CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV

# 10.01.14: 런타임 상태값은 위 전역 설정 블록에서 초기화한다.

# USA RSI2 pair-data cache: SOXS API 조회를 매 루프마다 하지 않도록 30초 캐시

ACCESS_TOKEN = ""
TOKEN_EXPIRE_TIME = 0

# 일일 통계
TODAY_TRADE_COUNT = 0
TODAY_LOSS_COUNT = 0
TODAY_TOTAL_LOSS_COUNT = 0
TODAY_NET_RETURN = 0.0
TODAY_CUMULATIVE_LOSS_PCT = 0.0
TRADING_SHUTDOWN_TODAY = False
CONSECUTIVE_LOSS_COUNT = 0

# 엔진 제어
IS_ENGINE_RUNNING = True
BUY_DISABLED = False

# 손절 / 쿨다운
STOP_LOSS_IN_PROGRESS = False
STOP_LOSS_COOLDOWN_UNTIL = 0.0
STOP_LOSS_COOLDOWN_DICT = {}

# 수동 매수 보호 종목
MANUAL_PROTECTED_TICKERS = set()

# 수동 지정가 매도 정정용 미체결 주문
MANUAL_PENDING_SELL_ORDERS = {}

# 10.03.23: 매도 후 동일 방향 자동 재진입 방지 상태.
REENTRY_WAIT_STATE = {
    "KOR": {"active": False, "blocked_direction": "", "ticker": "", "reason": ""},
    "USA": {"active": False, "blocked_direction": "", "ticker": "", "reason": ""},
}

# 기타
LAST_ORDER_TIMESTAMP = 0.0
BALANCE_REFRESH_REQUESTED = True

# 9.22.51: 동일 방향 자동매매 의사결정 반복 호출 방지
# 10초 루프마다 execute_decision()을 호출하면 KIS 잔고/주문가능수량 조회가 반복되어
# EGW00215(초당 거래건수 초과) 위험이 커진다. 신호 전환은 즉시 허용하고,
# 동일 신호는 최소 60초 간격으로만 자동 의사결정을 재평가한다.
KIS_LAST_REQUEST_TIME = 0.0
KIS_REQUEST_COUNT = 0
KIS_LAST_REQUEST_TS = 0.0

# 락
KIS_API_LOCK = threading.Lock()
# 11.28.06: Serialize K200F pre-open sampling and cache the prior night session summary.
K200F_PREOPEN_LOCK = threading.Lock()
KOR_NXT_PREMARKET_LOCK = threading.Lock()
KIS_TOKEN_LOCK = threading.Lock()
KIS_TOKEN_RETRY_AFTER = 0.0
KIS_TOKEN_LAST_FAIL_LOG_TS = 0.0
KIS_TOKEN_COOLDOWN_SEC = 60.0
ORDER_LOCK = threading.Lock()
# Serialize complete broker calls and isolate the result for each calling market thread.
ORDER_TRANSACTION_LOCK = threading.RLock()
ORDER_RESULT_LOCAL = threading.local()
STATE_LOCK = threading.Lock()
# 상태 파일 저장은 여러 스레드(data/stop/main)가 동시에 호출할 수 있으므로
# 공용 .tmp 파일 충돌을 막기 위한 전용 저장 락을 사용한다.
STATE_SAVE_LOCK = threading.Lock()

# 미국 분봉 버퍼
USA_PRICE_BUFFER = {}
# 9.24.07: KIS 해외주식 현재가의 누적 거래량(tvol)으로 1분 거래량을 복원하기 위한 상태.
USA_LIVE_QUOTE = {}
USA_VOLUME_STATE = {}
# 11.20.23: Observation-only Smart Money Flow monitor; consumes existing KIS quote snapshots.
SMART_MONEY_FLOW_DETECTOR = SmartMoneyFlowDetector()
ACCUMULATION_ENGINE = AccumulationEngine()
# 11.25.05: Independent daily SOXL swing/seasonality observer; no order access.
SOXL_ACCUMULATION_WATCHER = SOXLAccumulationWatcher()
MAX_BUFFER_LEN = 180

# The server still starts with /auto OFF; /auto on explicitly enables orders under existing safety gates.

# 라이브 설정 (구글 시트에서 동기화)
LIVE_CONFIG = {
    # /exit toggles the additional absolute-price exit monitor and blocks new automatic buys.
    "EXIT_CONTROL_ACTIVE": False,
    "EXIT_RANGE_HISTORY": False,
    "EXIT_RANGE_MIN": None,
    "EXIT_RANGE_MAX": None,
    "HARD_STOP_PERCENT": 1.50,          # 국장 하드스탑 (%)
    "HARD_STOP_PERCENT_USA": 3.00,      # 미장 비상 하드스탑 (%)
    "MAX_DAILY_TRADES": 6,
    "RESERVE_CASH": 0.0,
    "RESERVE_CASH_USD": 10.0,
    "PROFIT_PCT": 0.0,
    "MANUAL_TRADING_ENABLED": False,
    # 11.26.13: Dedicated KOR-only ORB/VWAP strategy. AUTO remains OFF at startup.
    "KOR_SESSION_VWAP_ENABLED": False,
    # 11.26.14: Independently monitor KOR VWAP while the USA QUANT loop runs in overlapping sessions.
    "DUAL_MARKET_MONITOR_ENABLED": True,
    "KOR_VWAP_ALLOCATION_PCT": 95.0,
    "KOR_VWAP_MIN_AVG_DAILY_RANGE_PCT": 0.60,
    "KOR_VWAP_STOP_LOSS_PCT": 0.40,
    "KOR_VWAP_TAKE_PROFIT_PCT": 0.65,
    "KOR_VWAP_RETEST_TOLERANCE_PCT": 0.08,
    "KOR_VWAP_FLOW_POLL_SEC": 60.0,
    "KOR_VWAP_FLOW_MAX_AGE_SEC": 420.0,
    "KOR_VWAP_FX_POLL_SEC": 60.0,
    "KOR_VWAP_FX_MAX_AGE_SEC": 300.0,
    "FAST_STOCHASTIC_LIVE_TRADING_ENABLED": False,
    "FAST_STOCH_K_PERIOD": 14,
    "FAST_STOCH_D_PERIOD": 3,
    "FAST_STOCH_OVERSOLD": 20.0,
    "FAST_STOCH_OVERBOUGHT": 80.0,
    "FAST_STOCH_KOR_ALLOC_PCT": 95.0,
    "FAST_STOCH_USA_ALLOC_PCT": 50.0,
    "MAX_CONSECUTIVE_LOSS": 3,
    "STOP_LOSS_COOLDOWN_SEC": 180,
    "MAX_DAILY_LOSS_PERCENT": 1.5,
    # 실제 계좌 Equity 기준 일일 손실 감시
    "DAILY_EQUITY_BASELINE": {},
    "DAILY_EQUITY_CURRENT": {},
    "DAILY_EQUITY_LOSS_PCT": {},
    "DAILY_EQUITY_SESSION": {},
    "DAILY_EQUITY_BASELINE_TS": {},
    "DAILY_EQUITY_SAMPLE_INTERVAL_SEC": 30,
    "ORDER_FILL_VERIFY_TIMEOUT_SEC": 2.5,
    # 전환 매도는 KIS 주문 접수 직후 체결 반영 지연을 감안해 더 오래 확인한다.
    # 동일 주문번호의 체결 상태만 재확인하고 중복 주문은 전송하지 않는다.
    "ORDER_SELL_VERIFY_TIMEOUT_SEC": 6.0,
    "ORDER_FILL_VERIFY_INTERVAL_SEC": 0.8,
    # 전환 매도 주문이 접수됐으나 체결조회가 늦게 반영될 경우,
    # 동일 주문번호를 최대 30초 추가 확인한다. 기존 주문은 재전송하지 않는다.
    "ORDER_SWITCH_SELL_WAIT_SEC": 30.0,
    "ORDER_VERIFY_PREFETCH_MAX_AGE_SEC": 15,
    "LAST_ORDER_RESULT": None,
    "CURRENT_POSITION": "NEUTRAL",
    "CURRENT_MODE": "KOR",
    # Telegram /mode로 지정한 수동 시장. AUTO로 해제한다.
    "MANUAL_MODE_OVERRIDE": "",
    # 9.30.20: /fast on이면 ST 근접 반대움직임 경고를 자동 /sw 전환으로 연결
    "FAST_SWITCH_ENABLED": False,
    # 10.01.02: 실제 정규장 시작/종료를 신호 상태 경계로 사용한다.
    "SESSION_OPEN_RESET_KEY": "",
    "SESSION_CLOSE_RESET_KEY": "",
    # Per-market last full direction/EMA/structure reset date (not the daily session date).
    "_ENGINE_RESET_DATE": {},
    # MARKET_TYPE는 시장상태 정책(AUTO/TREND/SIDEWAYS) 설정값이며 KOR/USA나 엔진명이 아니다.
    "MARKET_TYPE": "AUTO",
    # 실제 시장 모드는 CURRENT_MODE=KOR/USA, 실제 시그널 엔진은 RESOLVED_ENGINE으로 관리한다.
    # TRADING 표시용 CURRENT_RESOLVED_MARKET_TYPE는 엔진명과 일치시킨다.
    "CURRENT_RESOLVED_MARKET_TYPE": "SESSION_EMA",
    # 10.07.01: 동일 방향 [매매 타이밍] 중복 Telegram 방지.
    "_LAST_TIMING_ALERT_DIRECTION": {},
    # 10.20.10: 시장별 마지막 성공 매매 알림 원문/시각을 저장해 재시작 시 복원한다.
    "_LAST_TIMING_ALERT_RECORD": {},
    # 10.08.08: 일일 횟수 제한 없음. 동일 방향 중복 + 10분 재전환 쿨다운만 유지.
    "_TIMING_ALERT_LAST_TS": 0.0,
    "RESOLVED_ENGINE": "SESSION_EMA",
    # 10.03.07: 가격패턴 CORE. 장중 방향판정에는 레거시 추세엔진/보조필터를 사용하지 않는다.
    "PRICE_PATTERN_ENABLED": True,
    # 10.03.12: 장중 CORE를 3분 Major Swing으로 전환.
    "MAJOR_SWING_3M_ENABLED": True,
    # 11.06.09: 5-minute Lower-High/Lower-Low and Higher-Low/Higher-High BOS observer.
    "SWING_BOS_5M_ENABLED": True,
    # 11.25.02: Confirmed 5m BOS/CHoCH owns direction over every EMA signal until the next structural event.
    "BOS_CHOCH_5M_ALGORITHM_ENABLED": True,
    "BOS_CHOCH_5M_QUALITY_FILTER_ENABLED": True,
    "BOS_CHOCH_5M_ATR_PERIOD": 10,
    "BOS_CHOCH_5M_VOLUME_LOOKBACK": 10,
    "BOS_CHOCH_5M_MIN_BREAK_ATR": 0.15,
    "BOS_CHOCH_5M_MIN_RELATIVE_VOLUME": 1.20,
    "BOS_CHOCH_5M_STRONG_BREAK_ATR": 0.40,
    "BOS_CHOCH_5M_STRONG_RELATIVE_VOLUME": 2.00,
    "BOS_CHOCH_5M_MISSING_VOLUME_MIN_BREAK_ATR": 0.35,
    "EMA_ANGLE_ADAPTIVE_ENABLED": True,
    "EMA_ANGLE_BASE_THRESHOLD_DEG": 2.5,
    "EMA_ANGLE_MIN_THRESHOLD_DEG": 1.5,
    "EMA_ANGLE_MAX_THRESHOLD_DEG": 4.5,
    "EMA_ANGLE_ATR_PERIOD": 14,
    "EMA_ANGLE_ATR_BASELINE_BARS": 60,
    "EMA520_SWING_3VOTE_ENABLED": True,  # Observation only; never vetoes 30-bar swing final direction.
    # 11.19.08: Final direction changes only after the ordered 30-bar BOS level is crossed on close.
    "EMA520_MIN_DIRECTION_HOLD_MINUTES": 0,
    # Legacy SWING_BOS_5M mode is disabled; BOS_CHOCH_5M uses its dedicated priority direction latch.
    "SWING_BOS_5M_FILTER_ENABLED": False,
    "SWING_BOS_5M_FINAL_DIRECTION_ENABLED": False,
    "SWING_BOS_5M_LEFT_BARS": 2,
    "SWING_BOS_5M_RIGHT_BARS": 2,
    "SWING_BOS_5M_BREAK_BUFFER_PCT": 0.0,
    # 11.10.02: USA BOS is sourced from PHLX ^SOX 1m completed candles.
    # 11.09.04: Price-first 1m shock CHoCH. Direction may react before 5m pivots catch up.
    # Regular impulse: aligned 1m/3m return + prior 5-bar breakout + relative volume + next-bar hold.
    # Exceptional impulse: stronger 1m/3m move and volume can confirm on the completed shock bar.
    # This price-action overlay is risk context only; it cannot replace a latched BOS/CHoCH direction or create an independent entry.
    "SWING_BOS_PRICE_ACTION_SHOCK_ENABLED": True,
    "SWING_BOS_PRICE_ACTION_SHOCK_LOOKBACK_BARS": 5,
    "SWING_BOS_PRICE_ACTION_SHOCK_BREAK_BUFFER_PCT": 0.03,
    "SWING_BOS_PRICE_ACTION_SHOCK_1M_PCT_USA": 0.80,
    "SWING_BOS_PRICE_ACTION_SHOCK_3M_PCT_USA": 1.00,
    "SWING_BOS_PRICE_ACTION_SHOCK_RVOL_USA": 1.20,
    "SWING_BOS_PRICE_ACTION_SHOCK_STRONG_1M_PCT_USA": 1.50,
    "SWING_BOS_PRICE_ACTION_SHOCK_STRONG_3M_PCT_USA": 1.50,
    "SWING_BOS_PRICE_ACTION_SHOCK_STRONG_RVOL_USA": 2.00,
    "SWING_BOS_PRICE_ACTION_SHOCK_1M_PCT_KOR": 0.30,
    "SWING_BOS_PRICE_ACTION_SHOCK_3M_PCT_KOR": 0.50,
    "SWING_BOS_PRICE_ACTION_SHOCK_RVOL_KOR": 1.20,
    "SWING_BOS_PRICE_ACTION_SHOCK_STRONG_1M_PCT_KOR": 0.60,
    "SWING_BOS_PRICE_ACTION_SHOCK_STRONG_3M_PCT_KOR": 0.90,
    "SWING_BOS_PRICE_ACTION_SHOCK_STRONG_RVOL_KOR": 2.00,
    # 11.08.01: USA DAY uses SOX direction + completed 15m trend + 5m pullback/BOS.
    "USA_DAY_SOX_TREND_PULLBACK_ENABLED": False,
    "USA_DAY_SOX_INTRADAY_MAX_AGE_MIN": 10.0,
    "USA_DAY_SOX_MAX_LAST_BAR_AGE_MIN": 3.0,
    "USA_DAY_SOX_INTRADAY_MIN_5M_PCT": 0.08,
    "USA_DAY_SOX_INTRADAY_MIN_15M_PCT": 0.20,
    "USA_DAY_SOX_DAILY_MIN_CHANGE_PCT": 0.50,
    "USA_DAY_SOX_EMA15_MIN_SLOPE_PCT": 0.03,
    "USA_DAY_SOX_PULLBACK_TOLERANCE_PCT": 0.20,
    "USA_DAY_SOX_BREAK_BUFFER_PCT": 0.02,
    "USA_DAY_SOX_RVOL_MIN": 1.10,
    "_USA_DAY_SOX_PULLBACK_LAST_EVENT_KEY": "",
    "_USA_DAY_SOX_PULLBACK_LAST_RESULT": {},
    # 10.03.14: 시장별 Major Swing 파라미터 분리.
    "MAJOR_SWING_3M_LEFT_BARS": 4,
    "MAJOR_SWING_3M_RIGHT_BARS": 3,
    "MAJOR_SWING_3M_MIN_AMPLITUDE_PCT_KOR": 0.50,
    "MAJOR_SWING_3M_MIN_GAP_BARS": 10,
    "MAJOR_SWING_3M_LEFT_BARS_USA": 3,
    "MAJOR_SWING_3M_RIGHT_BARS_USA": 4,
    "MAJOR_SWING_3M_MIN_AMPLITUDE_PCT_USA": 0.60,
    "MAJOR_SWING_3M_MIN_GAP_BARS_USA": 8,
    # 10.09.11: 양 시장의 구조 판정은 1분 완료봉 기준. 3분봉 진입 확인 설정과 분리한다.
    "MAJOR_SWING_STRUCTURE_1M_LEFT_BARS": 2,
    "MAJOR_SWING_STRUCTURE_1M_RIGHT_BARS": 1,
    "MAJOR_SWING_STRUCTURE_1M_MIN_AMPLITUDE_PCT_KOR": 0.15,
    "MAJOR_SWING_STRUCTURE_1M_MIN_AMPLITUDE_PCT_USA": 0.20,
    # 10.15.12: USA 방향 후보는 표시용 메이저 피벗보다 조금 민감하게 검출하되,
    # 완료 1분봉 2개 연속 확인을 통과한 뒤에만 PREMARKET/DAY 방향을 확정한다.
    "MAJOR_SWING_STRUCTURE_1M_DIRECTION_MIN_AMPLITUDE_PCT_USA": 0.15,
    "MAJOR_SWING_STRUCTURE_1M_DIRECTION_MIN_GAP_BARS_USA": 2,
    # 10.16.04: 공통 골짜기 구조 알고리즘. 100거래일 1분봉 비교에서 국장 0.20%를 적용하고, 미장 0.30%는 휩소 억제 기준으로 유지한다.
    "MAJOR_SWING_STRUCTURE_1M_MIN_VALLEY_CHANGE_PCT_KOR": 0.20,
    "MAJOR_SWING_STRUCTURE_1M_MIN_VALLEY_CHANGE_PCT_USA": 0.30,
    # 10.16.06: 기본 구조 라인 완충값.
    "MAJOR_SWING_STRUCTURE_1M_LINE_BREAK_BUFFER_PCT": 0.30,
    # 10.16.13: USA BULL의 저항 돌파 추가 여유는 0.05%만 사용한다. 0.30% 추가 요구 제거.
    "USA_TREND_STRUCTURE_BULLISH_LINE_BUFFER_PCT": 0.05,
    # 10.16.14: FLAT/이중바닥 후 저항 재돌파도 BULL 후보로 인정하기 위한 최소 반등률.
    "USA_TREND_STRUCTURE_BULLISH_RECLAIM_MIN_REBOUND_PCT": 0.70,
    # 강한 V자 반등은 같은 0.05% 돌파와 저점 대비 반등률을 만족하면 1봉 확인을 허용한다.
    "USA_TREND_STRUCTURE_FAST_BULLISH_ENABLED": True,
    "USA_TREND_STRUCTURE_FAST_BULLISH_REBOUND_PCT": 1.00,
    # 10.16.09: 마지막으로 허용된 방향 전환의 완료봉 종가를 기준으로 반대 방향 0.30% 이동 시에만 전환 허용.
    # 10.20.12: Unified completed-bar MA10 direction engine.
    "EMA520_SLOPE_LOOKBACK": 3,
    "EMA520_SLOPE_MIN_PCT": 0.01,
    # 10.21.30: KOR/USA 모두 완료봉 EMA20 추세로 반대 방향 EMA5/EMA20 휩소를 억제한다.
    "KOR_EMA20_TREND_FILTER_ENABLED": True,
    "KOR_EMA20_TREND_LOOKBACK_BARS": 15,
    "KOR_EMA20_TREND_MIN_SLOPE_PCT": 0.02,
    # 10.26.02: Strong KOR bearish reversal may bypass a lagging 15-bar EMA20 trend after 2 completed bars.
    "KOR_EMA20_BEARISH_EARLY_ENABLED": True,
    "KOR_EMA20_BEARISH_EARLY_CONFIRM_BARS": 2,
    "KOR_EMA20_BEARISH_EARLY_MIN_CLOSE_GAP_PCT": 0.20,
    "KOR_EMA20_BEARISH_EARLY_MIN_SLOPE_PCT": 0.03,
    "USA_EMA20_TREND_FILTER_ENABLED": True,
    "USA_EMA20_TREND_LOOKBACK_BARS": 20,
    "USA_EMA20_TREND_MIN_SLOPE_PCT": 0.05,
    # 10.21.32: USA BULLISH early path; 10.22.06 adds a guarded BEARISH early path.
    # Early paths still require completed-bar alignment and directional confirmation.
    "USA_EMA20_BULLISH_EARLY_ENABLED": True,
    "USA_EMA20_BULLISH_EARLY_LOOKBACK_BARS": 5,
    "USA_EMA20_BULLISH_EARLY_MIN_SLOPE_PCT": 0.01,
    "USA_EMA20_BULLISH_EARLY_CONFIRM_BARS": 2,
    # 11.04.03: Alternative early recovery confirmation can release the 60-bar bullish lock only after a fresh shorter-structure breakout.
    "USA_EARLY_BULLISH_RECOVERY_ENABLED": True,
    "USA_EARLY_BULLISH_RECOVERY_LOOKBACK_BARS": 20,
    "USA_EARLY_BULLISH_RECOVERY_BREAKOUT_BUFFER_PCT": 0.05,
    "USA_EARLY_BULLISH_RECOVERY_MIN_EMA20_TREND_SLOPE_PCT": 0.05,
    "USA_EMA20_BEARISH_EARLY_ENABLED": True,
    "USA_EMA20_BEARISH_EARLY_LOOKBACK_BARS": 5,
    "USA_EMA20_BEARISH_EARLY_MIN_SLOPE_PCT": 0.05,
    "USA_EMA20_BEARISH_EARLY_MIN_CLOSE_GAP_PCT": 0.15,
    "USA_EMA20_BEARISH_EARLY_CONFIRM_BARS": 3,
    "EMA520_CONFIRM_BARS": 2,
    # 11.18.19: Rolling 180-bar EMA20 trend is retained as diagnostic context only.
    "PRIMARY_TREND_LOOKBACK_BARS": 180,
    "PRIMARY_TREND_MIN_SLOPE_PCT": 0.30,
    "PRIMARY_TREND_BREAK_BUFFER_PCT": 0.10,
    "PRIMARY_TREND_BREAK_CONFIRM_BARS": 3,
    # Direction is controlled only by the completed 5m EMA20 angle; 5m BOS remains a separate risk observer.
    # 11.11.07: No minimum EMA5/EMA20 separation margin for golden/dead cross detection.
    "EMA520_MIN_GAP_PCT": 0.0,
    "EMA520_FAST_MIN_GAP_PCT": 0.0,
    "EMA520_WHIPSAW_RECOVERY_WINDOW_MINUTES": 10,
    # EMA5/EMA10 is an early candidate only; EMA5/EMA20 remains the final direction engine.
    "EMA510_CANDIDATE_LOOKBACK_BARS": 10,
    # 11.11.07: USA EMA golden/dead cross alerts have no minimum percentage separation.
    "USA_EMA_CROSS_EARLY_ALERT_MIN_GAP_510_PCT": 0.0,
    "USA_EMA_CROSS_EARLY_ALERT_MIN_GAP_520_PCT": 0.0,
    "USA_EMA_CROSS_EARLY_ALERT_CONFIRM_BARS": 2,
    # 10.20.14: rapid opposite crosses after a flip need stronger persistence.
    "EMA520_REVERSAL_GUARD_BARS": 15,
    "EMA520_REVERSAL_CONFIRM_BARS": 3,
    # 11.12.02: Adaptive USA FAST reversal scoring; missing stats/recent flips fail closed.
    "USA_EMA520_ADAPTIVE_FAST_ENABLED": True,
    "USA_EMA520_ADAPTIVE_FAST_SCORE_THRESHOLD": 8,
    "USA_EMA520_ADAPTIVE_FAST_CHOP_WINDOW_MINUTES": 10,
    # 11.12.08: Shared KOR/USA adaptive FAST scoring and chop-window settings.
    "EMA520_ADAPTIVE_FAST_ENABLED": True,
    "EMA520_ADAPTIVE_FAST_SCORE_THRESHOLD": 8,
    "EMA520_ADAPTIVE_FAST_CHOP_WINDOW_MINUTES": 10,
    # 11.13.03: Observation-only five-completed-bar watch for bearish crosses against a bullish regime.
    "EMA520_BULLISH_DEAD_CROSS_WATCH_ENABLED": True,
    "EMA520_BULLISH_DEAD_CROSS_WATCH_BARS": 5,
    # KOR opposite reversals require EMA20 displacement unless strong momentum is present.
    "KOR_EMA520_REVERSAL_MIN_CLOSE_GAP_PCT": 0.15,
    "KOR_EMA520_REVERSAL_FAST_SLOPE_PCT": 0.08,
    "KOR_EMA520_REVERSAL_FAST_GAP_PCT": 0.30,
    # 10.27.09: Fast KOR reversal candidate after fresh EMA5/EMA10 crosses.
    # This raises the candidate sooner but never bypasses the outer Local AI approval gate.
    "KOR_EMA520_FAST_REVERSAL_ENABLED": True,
    "KOR_EMA520_FAST_REVERSAL_MAX_CANDIDATE_AGE_BARS": 3,
    "KOR_EMA520_FAST_BEARISH_MIN_CLOSE_GAP_PCT": 0.08,
    "KOR_EMA520_FAST_BEARISH_MIN_SLOPE_PCT": 0.005,
    "KOR_EMA520_FAST_BULLISH_MIN_CLOSE_GAP_PCT": 0.10,
    "KOR_EMA520_FAST_BULLISH_MIN_SLOPE_PCT": 0.02,
    "EMA520_FAST_DISTANCE_PCT": 0.30,
    "EMA520_FAST_SLOPE_PCT": 0.08,
    # 10.22.21: 국장/미장 모두 60개 완료봉의 장기 추세와 가격 구조로 양방향 휩소를 억제한다.
    "KOR_EMA520_BULLISH_STRUCTURE_FILTER_ENABLED": True,
    "KOR_EMA520_BULLISH_STRUCTURE_LOOKBACK_BARS": 60,
    "KOR_EMA520_BULLISH_STRUCTURE_TREND_LOOKBACK_BARS": 60,
    "KOR_EMA520_BULLISH_STRUCTURE_DOWNTREND_SLOPE_PCT": -0.15,
    "KOR_EMA520_BULLISH_STRUCTURE_BREAKOUT_BUFFER_PCT": 0.10,
    "KOR_EMA520_BEARISH_STRUCTURE_FILTER_ENABLED": True,
    "KOR_EMA520_BEARISH_STRUCTURE_LOOKBACK_BARS": 60,
    "KOR_EMA520_BEARISH_STRUCTURE_TREND_LOOKBACK_BARS": 60,
    "KOR_EMA520_BEARISH_STRUCTURE_UPTREND_SLOPE_PCT": 0.15,
    "KOR_EMA520_BEARISH_STRUCTURE_BREAKDOWN_BUFFER_PCT": 0.10,
    # USA structure defaults
    "USA_EMA520_BULLISH_STRUCTURE_FILTER_ENABLED": True,
    "USA_EMA520_BULLISH_STRUCTURE_LOOKBACK_BARS": 60,
    "USA_EMA520_BULLISH_STRUCTURE_TREND_LOOKBACK_BARS": 60,
    "USA_EMA520_BULLISH_STRUCTURE_DOWNTREND_SLOPE_PCT": -0.15,
    "USA_EMA520_BULLISH_STRUCTURE_BREAKOUT_BUFFER_PCT": 0.10,
    # 10.23.02: A USA reversal from BEARISH must reclaim the rolling 60-bar closing peak with buffer.
    "USA_EMA520_BULLISH_REVERSAL_REQUIRE_60BAR_BREAKOUT": True,
    # 10.23.02: Strong downside confirmed on three completed bars may release the long-uptrend BEARISH lock.
    "USA_EMA520_BEARISH_FAST_REVERSAL_ENABLED": True,
    "USA_EMA520_BEARISH_FAST_CONFIRM_BARS": 3,
    "USA_EMA520_BEARISH_FAST_SLOPE_LOOKBACK_BARS": 3,
    "USA_EMA520_BEARISH_FAST_MIN_SLOPE_PCT": 0.15,
    "USA_EMA520_BEARISH_FAST_MIN_CLOSE_GAP_PCT": 0.50,
    # 10.22.20: 대칭 우상향 잠금. 상승 추세에서 얕은 MA20 이탈만으로 BEARISH 전환하지 않는다.
    "USA_EMA520_BEARISH_STRUCTURE_FILTER_ENABLED": True,
    "USA_EMA520_BEARISH_STRUCTURE_LOOKBACK_BARS": 60,
    "USA_EMA520_BEARISH_STRUCTURE_TREND_LOOKBACK_BARS": 60,
    "USA_EMA520_BEARISH_STRUCTURE_UPTREND_SLOPE_PCT": 0.15,
    "USA_EMA520_BEARISH_STRUCTURE_BREAKDOWN_BUFFER_PCT": 0.10,
    # 10.30.07: USA DAY buy filter; based on completed NY REGULAR close -> AFTER close.
    # Only strong AFTER declines permit a DAY SOXS entry when Quant is also BEARISH.
    # This blocks new DAY buys only; exits, stop-loss, and other USA sessions are unaffected.
    "USA_DAYMARKET_AFTER_FILTER_ENABLED": True,
    "USA_DAYMARKET_AFTER_DROP_THRESHOLD_PCT": 1.50,
    "USA_DAYMARKET_AFTER_FILTER_MAX_GAP_HOURS": 72.0,
    "USA_DAYMARKET_AFTER_FILTER_CACHE_TTL_SEC": 5.0,
    "_USA_DAYMARKET_AFTER_FILTER_CACHE": {},
    # 11.18.09: Two confirmed actionable direction flips inside 60 minutes pause new entries for the rest of that market day.
    "CHOP_BREAKER_ENABLED": True,
    "CHOP_BREAKER_SWITCH_LIMIT": 2,
    "CHOP_BREAKER_WINDOW_MINUTES": 60,
    "_CHOP_BREAKER_STATE": {},
    # Legacy key retained for configuration compatibility; EMA520 bypasses this filter.
    "MAJOR_SWING_CLOSE_CHANGE_PREFILTER_PCT": 0.30,
    "_CLOSE_CHANGE_ANCHOR_STATE": {
        "KOR": {"price": None, "bar_key": "", "direction": "NEUTRAL", "session_date": ""},
        "USA": {"price": None, "bar_key": "", "direction": "NEUTRAL", "session_date": ""},
    },
    # 10.14.10: both markets use meaningful same-type swing changes; KOR remains a little faster than USA.
    "MAJOR_SWING_STRUCTURE_1M_MIN_SAME_TYPE_CHANGE_PCT": 0.15,
    "MAJOR_SWING_STRUCTURE_1M_MIN_SAME_TYPE_CHANGE_PCT_USA": 0.20,
    # 10.15.01: USA 구조 피벗 변화 기준과 반대 방향 전환 기준을 분리해 미세 휩소를 줄인다.
    "MAJOR_SWING_STRUCTURE_1M_MIN_REVERSAL_PCT_USA": 0.30,
    # 10.15.02: DAY 세션은 반대 방향 후보가 연속된 완료봉 2개에서 유지되어야 전환한다.
    "MAJOR_SWING_STRUCTURE_1M_DAY_REVERSAL_CONFIRM_BARS_USA": 2,
    "MAJOR_SWING_STRUCTURE_1M_MIN_GAP_BARS_KOR": 2,
    "MAJOR_SWING_STRUCTURE_1M_MIN_GAP_BARS_USA": 3,
    # 10.14.10: KOR/USA both use completed 1m HH/LH structure; KOR thresholds are slightly faster.
    "MAJOR_SWING_3M_MARKET_STRUCTURE_ENABLED": True,
    # 10.13.15: KOR/USA/프리마켓 모두 같은 확정 스윙 방향 규칙을 사용한다.
    # 별도의 시장/세션별 후보전환 지연 설정은 사용하지 않는다.
    # 10.03.22: KOR Major Swing 3M 진입 확인층.
    # 반대 Swing 확정 시 기존 포지션 청산은 필터와 무관하게 수행하고,
    # 신규 방향 진입만 Entry Filter로 확인한다.
    "MAJOR_SWING_ENTRY_FILTER_ENABLED": True,
    "MAJOR_SWING_ENTRY_FILTER_KOR_ONLY": False,
    # KOR: 기존 2/3(BOS/EMA/RSI2)
    "MAJOR_SWING_BOS_FILTER_ENABLED": True,
    "MAJOR_SWING_EMA_FILTER_ENABLED": True,
    "MAJOR_SWING_RSI2_FILTER_ENABLED": True,
    "MAJOR_SWING_ENTRY_MIN_SCORE_KOR": 2,
    "MAJOR_SWING_EMA_FAST": 20,
    "MAJOR_SWING_EMA_SLOW": 50,
    "MAJOR_SWING_EMA_SLOPE_LOOKBACK": 3,
    "MAJOR_SWING_RSI2_MIDLINE": 50.0,
    # 10.03.24: USA 전용 진입 전략.
    # Major Swing 방향은 그대로 사용하되, 신규 BUY만 EMA20/50 + EMA20 slope + RSI2를 모두 확인한다.
    # 반대 포지션 청산에는 영향을 주지 않는다.
    "USA_ENTRY_FILTER_ENABLED": True,
    "USA_ENTRY_FILTER_REQUIRE_EMA": True,
    "USA_ENTRY_FILTER_REQUIRE_RSI2": True,
    "USA_ENTRY_FILTER_REQUIRE_SLOPE": True,
    "USA_ENTRY_EMA_FAST": 20,
    "USA_ENTRY_EMA_SLOW": 50,
    "USA_ENTRY_EMA_SLOPE_LOOKBACK": 3,
    "USA_ENTRY_RSI2_MIDLINE": 50.0,
    "MAJOR_SWING_BOS_BUFFER_PCT": 0.05,
    "MAJOR_SWING_3M_STATE": {
        "KOR": {"direction":"NEUTRAL","last_bar_key":None,"last_confirmed_key":None,"session_date":"","bars":{}},
        "USA": {"direction":"NEUTRAL","last_bar_key":None,"last_confirmed_key":None,"session_date":"","bars":{}},
    },
    "PRICE_PATTERN_BASE_BARS": 10,
    "PRICE_PATTERN_BASE_MIN_SAME_DIRECTION_RATIO": 0.75,
    "PRICE_PATTERN_BASE_MIN_SAME_DIRECTION": 7,
    "PRICE_PATTERN_RAPID_MOVE_PCT_KOR": 0.30,
    "PRICE_PATTERN_RAPID_MOVE_PCT_USA": 0.60,
    # 10.30.02: completed-bar shock thresholds for entry protection.
    "RAPID_MOVE_GUARD_ENABLED": True,
    "RAPID_MOVE_GUARD_PAUSE_SEC": 180.0,
    "RAPID_MOVE_GUARD_STABLE_BARS": 2,
    "RAPID_MOVE_GUARD_1M_PCT_KOR": 0.60,
    "RAPID_MOVE_GUARD_3M_PCT_KOR": 1.00,
    "RAPID_MOVE_GUARD_5M_PCT_KOR": 1.50,
    "RAPID_MOVE_GUARD_RANGE_PCT_KOR": 0.90,
    "RAPID_MOVE_GUARD_1M_PCT_USA": 1.50,
    "RAPID_MOVE_GUARD_3M_PCT_USA": 2.50,
    "RAPID_MOVE_GUARD_5M_PCT_USA": 3.50,
    "RAPID_MOVE_GUARD_RANGE_PCT_USA": 2.00,
    "_RAPID_MOVE_GUARD_STATE": {
        "KOR": {"active": False, "until": 0.0, "bar": "", "stable": 0, "reason": "", "alert": 0.0,
                "direction": "NEUTRAL", "direction_icon": "🟡", "direction_label": "방향 판정 보류", "direction_basis": ""},
        "USA": {"active": False, "until": 0.0, "bar": "", "stable": 0, "reason": "", "alert": 0.0,
                "direction": "NEUTRAL", "direction_icon": "🟡", "direction_label": "방향 판정 보류", "direction_basis": ""},
    },
    "PRICE_PATTERN_EXTREME_LOOKBACK_BARS": 10,
    "PRICE_PATTERN_CONFIRM_STEP_BARS": 5,
    "PRICE_PATTERN_REVERSAL_MIN_MOVE_PCT_KOR": 0.05,
    "PRICE_PATTERN_REVERSAL_MIN_MOVE_PCT_USA": 0.10,
    "PRICE_PATTERN_CONFIRM_RISE_BARS": 3,
    "PRICE_PATTERN_CONFIRM_DRAIN_BARS": 3,
    # 10.03.10: 4봉은 연속 확인 시 최초 방향만 확정하고, 반대 4봉은 즉시 전환하지 않는다.
    "PRICE_PATTERN_BIAS_CONFIRM_BARS": 2,
    "PRICE_PATTERN_STATE": {
        "KOR": {"candidate": None, "extreme_price": None, "candidate_bar": None, "watch_bars": 0, "last_bar_key": None},
        "USA": {"candidate": None, "extreme_price": None, "candidate_bar": None, "watch_bars": 0, "last_bar_key": None},
    },
    # 9.29.22: KOR 하락보호 해제 / 상승복귀 강도 기준
    # 10.03.06: KOR 강한 레거시 추세엔진 전환은 3개 강도조건을 모두 만족할 때만 1봉 즉시 확정.
    # 어느 하나라도 부족하면 기존처럼 서로 다른 완료봉 2회 확인으로 전환한다.
    # 일반 전환은 기존대로 서로 다른 완료봉 2회 확인을 유지한다.
    "KOR_STRONG_FLIP_ENABLED": True,
    "KOR_STRONG_FLIP_MIN_1M_PCT": 0.20,
    "KOR_STRONG_FLIP_MIN_3M_PCT": 0.35,
    "KOR_STRONG_FLIP_MIN_ST_GAP_PCT": 0.20,
    "KOR_STRONG_FLIP_MIN_SCORE": 3,
    "SIGNAL_CONFIRM_COUNT": 2,         # 정규장 기본: 서로 다른 1분 완료봉 2회 확인
    # USA 프리마켓은 정규장보다 보수적으로 확인한다.
    "USA_PREMARKET_SIGNAL_CONFIRM_COUNT": 3,
    "USA_REGULAR_SIGNAL_CONFIRM_COUNT": 2,
    # 10.06.08: 급격한 Deep을 Major Swing 3M 확정 전 완료 1분봉으로 조기 감지.
    "USA_DEEP_REVERSAL_ENABLED": True,
    "USA_DEEP_REVERSAL_1M_PCT": 0.15,
    "USA_DEEP_REVERSAL_3M_PCT": 0.25,
    # 10.09.07: 5/10분 누적 하락도 조기 반전 조건으로 확인.
    "USA_DEEP_REVERSAL_5M_PCT": 0.60,
    "USA_DEEP_REVERSAL_10M_PCT": 1.20,
    "USA_DEEP_REVERSAL_LOOKBACK_BARS": 10,
    "USA_DEEP_REVERSAL_BREAK_BUFFER_PCT": 0.05,
    # 10.06.09: KOR도 급락/급등 및 개장 후 지속추세를 조기 감지한다.
    "KOR_DEEP_REVERSAL_ENABLED": False,  # 10.14.10: 방향은 통합 HH/LH 구조 엔진에서 결정
    "KOR_DEEP_REVERSAL_1M_PCT": 0.15,
    "KOR_DEEP_REVERSAL_3M_PCT": 0.25,
    "KOR_DEEP_REVERSAL_LOOKBACK_BARS": 10,
    "KOR_DEEP_REVERSAL_BREAK_BUFFER_PCT": 0.00,
    "KOR_DEEP_REVERSAL_SUSTAINED_5M_PCT": 0.30,
    "KOR_DEEP_REVERSAL_SUSTAINED_15M_PCT": 0.50,
    # 10.07.02: KOR 초기 반전 선행 감지. 기존 Deep/Major Swing보다 앞서 구조 변화를 포착한다.
    # 최근 완료 1분봉에서 확인된 swing low/high 이후 단기 구조 돌파(BOS)와 3/5분 모멘텀을 결합한다.
    "KOR_EARLY_STRUCTURE_ENABLED": False,  # 10.14.10: 방향은 통합 HH/LH 구조 엔진에서 결정
    "KOR_EARLY_STRUCTURE_PIVOT_LEFT": 2,
    "KOR_EARLY_STRUCTURE_PIVOT_RIGHT": 2,
    "KOR_EARLY_STRUCTURE_LOOKBACK_BARS": 12,
    "KOR_EARLY_STRUCTURE_BREAK_BUFFER_PCT": 0.02,
    "KOR_EARLY_STRUCTURE_MIN_3M_PCT": 0.10,
    "KOR_EARLY_STRUCTURE_MIN_5M_PCT": 0.15,
    "KOR_EARLY_STRUCTURE_MIN_1M_PCT": 0.05,
    "KOR_EARLY_STRUCTURE_EMA_SLOPE_MIN_PCT": -0.03,
    "USA_PREMARKET_EARLY_REVERSAL_CONFIRM_COUNT": 3,
    # 9.24.23: 프리마켓 EARLY REVERSAL은 선행 경보만 허용하고 최종 방향 전환은 ST 확인 후 허용.
    "USA_PREMARKET_EARLY_REVERSAL_REQUIRE_ST": True,
    "USA_REGULAR_EARLY_REVERSAL_CONFIRM_COUNT": 2,
    # 9.30.1: USA 방향판정은 원래대로 완료 1분봉 기준으로 복원한다.
    # PREMARKET=3 / REGULAR=2의 세션별 확인봉 규칙을 다시 사용한다.
    "OPEN_QUIET_MINUTES": 0,           # USA 장초반 관망 없음: 프리마켓→정규장 연속 자동매매
    # 9.24.07: USA 세션별 거래량 필터. 정규장만 신규 매수의 거래량 게이트로 사용.
    # DAY/PREMARKET/AFTER는 낮은 거래량이 정상인 세션이므로 거래량 부족만으로 매수를 막지 않는다.
    "USA_VOLUME_FILTER_ENABLED": True,
    "USA_VOLUME_REGULAR_MIN_RVOL": 0.80,
    "USA_VOLUME_REGULAR_STRONG_RVOL": 1.50,
    "USA_VOLUME_LOOKBACK_BARS": 20,
    "EARLY_REVERSAL_MIN_MOVE_PCT": 0.30,  # 초기 반등/반락 최소 폭 (%)
    # ★ 조기 하락전환: 레거시 추세엔진가 아직 BULLISH여도 단기 고점 이탈을 감지
    # 9.30.1: 5분봉 EARLY BEARISH 보조엔진 제거.
    # 방향 전환은 완료 1분봉 레거시 추세엔진 + 세션별 확인봉으로 판단한다.
    # KAIROS식 AUTO 지지/저항 보조
    # ★ KOR CLEAR 전환 필터: 약한 4봉 반전을 줄이기 위해 KAMA 이격을 0.18%로 상향
    # STRONG(3봉)은 기존 조건을 그대로 유지한다.
    "INTEGRATED_MARGIN": True,
    "EXCHANGE_RATE": 1450.0,
    # 10.01.12: 이벤트 keepalive 기본 간격.
    "EVENT_KEEPALIVE_LOG_INTERVAL_SEC": 300,
    "OBSERVATION_MODE": True,          # 서버 시작 기본값: 자동매매 OFF(관망)
    "OBSERVATION_VIRTUAL_INITIAL_CAPITAL_KRW": 1000000.0,  # 관망 모드 가상매매 기준자본(실계좌와 분리)
    "USA_OBSERVATION_VIRTUAL_INITIAL_CAPITAL_USD": 10000.0,  # 미장 관망모드 가상매매 시작 자본(USD)
    "USA_OBSERVATION_VIRTUAL_SLIPPAGE_PCT": 0.05,  # 가상매매 체결 시 매수/매도 각각 적용하는 슬리피지(%)
    # ==============================================================
    # 구버전 저장 상태 및 현재 방향 메타데이터와의 호환을 위한 필드.
    # 현재 방향 및 주문 결정은 TREND_DIRECTION / FINAL_SIGNAL_DIRECTION이 담당한다.
    # AI_TREND_DIRECTION / AI_FINAL_DIRECTION은 레거시 이름의 호환성 메타데이터다.
    # entry_allowed / 재진입 cooldown으로 실행 decision이 NEUTRAL로 바뀌어도
    # 최종 방향 메타데이터를 별도로 보존한다.
    "AI_TREND_DIRECTION": "NEUTRAL",
    "AI_FINAL_DIRECTION": "NEUTRAL",
    "LAST_EXECUTED_SIGNAL": "NEUTRAL",
    "LAST_AI_SWITCH_TS": 0.0,
    # 10.04.05: 실제 USA 포지션 전환(FLIP) 시각/방향. 최초 신규진입과 분리한다.
    "USA_LAST_EXECUTED_FLIP_TS": 0.0,
    "USA_LAST_EXECUTED_FLIP_DIRECTION": "NEUTRAL",
    "PREFLIGHT_ENABLED": True,
    "RISK_GATE_ENABLED": True,
    "TRADE_INTENT_TRACE": True,
    "USA_FIXED_TREND_REVERSAL_PCT": 1.20,
    # 10.19.05: confirm a structural breakdown/failure only after close clears the pivot line slightly.
    # 10.23.07: strong KOR EMA recovery gets one priority candidate review after 2 aligned completed bars.
    "KOR_EMA_RECOVERY_REVIEW_ENABLED": True,
    "KOR_EMA_RECOVERY_CONFIRM_BARS": 2,
    "_KOR_EMA_RECOVERY_OVERRIDE_STATE": {},
    "_KOR_EMA_RECOVERY_OVERRIDE_LOGGED_KEY": "",


}

# 잔고 캐시
BALANCE_CACHE = {
    "USA": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}},
    "KOR": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}},
}
# 10.29.02: Account-ledger calls are serialized and rate-limited independently of force=True.
BALANCE_QUERY_LOCK = threading.RLock()
BALANCE_LAST_REQUEST_TS = {"KOR": 0.0, "USA": 0.0}
BALANCE_MIN_REQUEST_INTERVAL_SEC = 5.0

# 장전 알림 플래그
KOR_NOTIFY_DONE = False
USA_EARLY_NOTIFY_DONE = False
USA_OPEN_NOTIFY_DONE = False

# 9.23.01: EARLY REVERSAL 후보 상태
# 4봉 강제전환/후보 로직은 제거하고, 초기 반전 구조 자체를 확인한다.
EARLY_REVERSAL_CANDIDATE = {
    "KOR": {"signal": None, "bar_key": None, "count": 0},
    "USA": {"signal": None, "bar_key": None, "count": 0},
}
EARLY_REVERSAL_CONFIRM_COUNT = 2
EARLY_REVERSAL_MIN_MOVE_PCT = 0.30


def _sheet_quota_is_blocked():
    return time.time() < float(SHEET_QUOTA_BLOCK_UNTIL or 0.0)

def _sheet_quota_mark_blocked(reason="429"):
    global SHEET_QUOTA_BLOCK_UNTIL, SHEET_QUOTA_LAST_LOG_TS
    now = time.time()
    with SHEET_QUOTA_LOCK:
        SHEET_QUOTA_BLOCK_UNTIL = now + SHEET_QUOTA_COOLDOWN_SEC
        if now - SHEET_QUOTA_LAST_LOG_TS >= 10:
            log_to_file(f"⏸️ [SHEETS QUOTA] {reason} → Google Sheets 요청 {int(SHEET_QUOTA_COOLDOWN_SEC)}초 보호대기")
            SHEET_QUOTA_LAST_LOG_TS = now


# ==============================================================================
# 4. Holidays & Trading Day Check
# ==============================================================================
KOR_HOLIDAYS = [
    "2026-01-01",  # 신정
    "2026-02-16", "2026-02-17", "2026-02-18",  # 설날
    "2026-03-02",  # 삼일절 대체
    "2026-05-05",  # 어린이날
    "2026-05-25",  # 부처님오신날 대체
    "2026-08-17",  # 광복절 대체
    "2026-09-24", "2026-09-25",  # 추석
    "2026-10-05",  # 개천절 대체
    "2026-10-09",  # 한글날
    "2026-12-25",  # 성탄절
    "2026-12-31",  # 연말 휴장
]

USA_HOLIDAYS = [
    "2026-01-01",  # New Year's Day
    "2026-01-19",  # MLK Day
    "2026-02-16",  # Presidents' Day
    "2026-04-03",  # Good Friday
    "2026-05-25",  # Memorial Day
    "2026-06-19",  # Juneteenth
    "2026-07-03",  # Independence Day Observed
    "2026-09-07",  # Labor Day
    "2026-11-26",  # Thanksgiving
    "2026-12-25",  # Christmas
]


def _as_kst_datetime(value=None):
    """Return an aware Asia/Seoul datetime; naive inputs are interpreted as KST."""
    kst_tz = ZoneInfo("Asia/Seoul")
    if value is None:
        return datetime.now(kst_tz)
    if not isinstance(value, datetime):
        raise TypeError(f"expected datetime, got {type(value).__name__}")
    if value.tzinfo is None:
        return value.replace(tzinfo=kst_tz)
    return value.astimezone(kst_tz)


def _usa_kst_window(now_kst, start_ny_hhmm, end_ny_hhmm):
    """Compare exchange-clock boundaries against an aware KST instant."""
    current_kst = _as_kst_datetime(now_kst)
    return usa_kst_window_for_exchange_clock(
        current_kst, start_ny_hhmm, end_ny_hhmm
    )


def _usa_regular_session_bounds_kst(now_kst=None):
    """Return the NY regular-session boundaries as KST instants."""
    return usa_regular_session_bounds_kst(_as_kst_datetime(now_kst))



def is_trading_day(mode="KOR"):
    """KST instant 기준으로 거래일을 판단하되 USA의 거래일 키만 NY 달력으로 해석한다."""
    try:
        now_kst = _as_kst_datetime()
        mode = str(mode or "KOR").upper().strip()
        if mode == "USA":
            session = get_usa_session(now_kst)
            if session in ("DAY", "GAP"):
                trade_date = _previous_usa_trading_date_for_kis_day(now_kst.date())
                today_str = trade_date.isoformat()
            else:
                now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
                today_str = now_ny.strftime("%Y-%m-%d")
            holidays = USA_HOLIDAYS
        else:
            today_str = now_kst.strftime("%Y-%m-%d")
            holidays = KOR_HOLIDAYS

        market_date = datetime.strptime(today_str, "%Y-%m-%d").date()
        if market_date.weekday() >= 5:
            return False, f"주말 ({market_date.strftime('%A')})"
        if today_str in holidays:
            return False, f"지정 공휴일 ({today_str})"
        return True, "정상 개장일"
    except Exception as exc:
        log_to_file(
            f"⚠️ [TRADING DAY] KST 기준 거래일 확인 실패: {type(exc).__name__}: {exc}"
        )
        return False, "거래일 확인 실패"


def get_usa_session(now_kst=None) -> str:
    """KST 현재시각으로 USA 세션을 판정한다. NY는 거래일/DST 식별에만 사용한다."""
    try:
        return usa_session_from_kst(_as_kst_datetime(now_kst))
    except Exception as exc:
        log_event_keepalive(
            "USA_SESSION_TIME_ERROR",
            f"⚠️ [USA SESSION] KST 세션 판정 실패: {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
        return "CLOSED"


def _usa_ny_kst_time_label(now_ny=None, include_seconds=False) -> str:
    """입력 시간대를 먼저 KST로 정규화한 뒤 동일 순간의 NY/KST를 표시한다."""
    try:
        return format_usa_ny_kst_time_label(now_ny, include_seconds)
    except Exception:
        current_kst = _as_kst_datetime()
        current_ny = current_kst.astimezone(ZoneInfo("America/New_York"))
        time_fmt = "%H:%M:%S" if include_seconds else "%H:%M"
        return (
            f"NY {current_ny.strftime(time_fmt)} / "
            f"KST {current_kst.strftime(time_fmt)}"
        )


def _usa_session_time_range_label(session) -> str:
    """미국 세션의 NY 시간과 KST 환산(서머타임/표준시)을 함께 표시한다."""
    session = str(session or "").upper().strip()
    labels = {
        "DAY": "KST 10:00~17:00 (서머타임) / 10:00~18:00 (표준시)",
        "GAP": "KST 07:00~10:00 (기본 AFTER 종료 후 DAY 시작 전, 거래 중단)",
        "PREMARKET": (
            "NY 04:00~09:30 / KST 17:00~22:30 (서머타임) / "
            "18:00~23:30 (표준시)"
        ),
        "REGULAR": (
            "NY 09:30~16:00 / KST 22:30~05:00 익일 (서머타임) / "
            "23:30~06:00 익일 (표준시)"
        ),
        "AFTER": (
            "NY 16:00~18:00 / KST 05:00~07:00 익일 (서머타임) / "
            "NY 16:00~17:00 / KST 06:00~07:00 익일 (표준시)"
        ),
    }
    return labels.get(session, "")


def notify_market_session_boundaries():
    """Send each session END/START notice as its own Telegram message."""
    try:
        LIVE_CONFIG["_SESSION_BOUNDARY_TELEGRAM_V2"] = True
        now_kst = _as_kst_datetime()
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        now_kst_hm = now_kst.strftime("%H%M")

        # KOR regular session: 09:00~15:30 KST on Korean trading days.
        kor_open, _kor_reason = is_trading_day(mode="KOR")
        kor_session = (
            "REGULAR"
            if kor_open and "0900" <= now_kst_hm < "1530"
            else "CLOSED"
        )
        kor_date = now_kst.strftime("%Y-%m-%d")
        kor_snapshot = {
            "session": kor_session,
            "session_key": f"KOR:{kor_date}:{kor_session}",
            "label": "KOR 정규장",
            "range": "KST 09:00~15:30",
            "date": kor_date,
        }

        # USA sessions use the shared KIS DAY / New York session classifier.
        usa_session = get_usa_session(now_kst)
        if usa_session != "CLOSED":
            usa_open, _usa_reason = is_trading_day(mode="USA")
            if not usa_open:
                usa_session = "CLOSED"

        usa_labels = {
            "DAY": "USA DAY 주간거래",
            "PREMARKET": "USA PREMARKET 프리마켓",
            "REGULAR": "USA REGULAR 정규장",
            "AFTER": "USA AFTER 애프터마켓",
            "GAP": "USA GAP 거래 공백",
            "CLOSED": "USA 장외/휴장",
        }
        usa_date = _usa_trade_date_for_session(now_ny, usa_session)
        usa_snapshot = {
            "session": usa_session,
            "session_key": f"USA:{usa_date}:{usa_session}",
            "label": usa_labels.get(usa_session, f"USA {usa_session}"),
            "range": _usa_session_time_range_label(usa_session) or (
                "KST 07:00~10:00 (기본 AFTER 종료 후 DAY 시작 전, 거래 중단)"
                if usa_session == "GAP" else "정규 거래시간 외"
            ),
            "date": usa_date,
        }

        snapshots = {"KOR": kor_snapshot, "USA": usa_snapshot}

        # Explicit single-market modes suppress notices from the other market.
        manual_mode = str(LIVE_CONFIG.get("MANUAL_MODE_OVERRIDE") or "").upper().strip()
        configured_mode = str(
            LIVE_CONFIG.get("RAW_CURRENT_MODE")
            or LIVE_CONFIG.get("MarketType")
            or ""
        ).upper().strip()
        selected_mode = (
            manual_mode if manual_mode in ("KOR", "USA", "NONE")
            else configured_mode
        )
        suppress_kor_session_notice = selected_mode == "USA"
        suppress_usa_session_notice = selected_mode == "KOR"

        notice_state = LIVE_CONFIG.get("_MARKET_SESSION_NOTICE_STATE")
        if not isinstance(notice_state, dict):
            notice_state = {}
        attempts = LIVE_CONFIG.get("_MARKET_SESSION_NOTICE_ATTEMPTS")
        if not isinstance(attempts, dict):
            attempts = {}
        partial_transitions = LIVE_CONFIG.get("_MARKET_SESSION_NOTICE_PARTIALS")
        if not isinstance(partial_transitions, dict):
            partial_transitions = {}

        clock_line = (
            f"• 감지 시각: {now_kst.strftime('%Y-%m-%d %H:%M:%S')} KST"
        )

        for market in ("KOR", "USA"):
            current = snapshots[market]

            # Advance the hidden observer state for the non-selected market.
            if (
                (market == "KOR" and suppress_kor_session_notice)
                or (market == "USA" and suppress_usa_session_notice)
            ):
                notice_state[market] = current
                continue

            previous = notice_state.get(market)
            current_session = str(current.get("session") or "CLOSED").upper()
            current_key = str(current.get("session_key") or "")

            # Migrate a running legacy DAY notice key without false END/START messages.
            if (
                market == "USA"
                and current_session == "DAY"
                and isinstance(previous, dict)
                and str(previous.get("session") or "").upper() == "DAY"
            ):
                _expected_day_date = _usa_trade_date_for_session(now_ny, "DAY")
                _legacy_day_date = str(previous.get("date") or "").strip()
                if _legacy_day_date == now_kst.strftime("%Y-%m-%d"):
                    previous = dict(previous)
                    previous["date"] = _expected_day_date
                    previous["session_key"] = f"USA:{_expected_day_date}:DAY"
                    notice_state[market] = previous

            # If the server starts inside a session, send one ACTIVE message.
            if previous is None:
                if current_session == "CLOSED":
                    notice_state[market] = current
                    continue
                transition_key = f"{market}:BOOT:{current_key}"
                message_parts = [
                    (
                        "ACTIVE",
                        "\n".join([
                            f"🔵 [{market}] [SESSION] ACTIVE — "
                            f"{current.get('label')} 진행 중 (서버 시작 시 감지)",
                            f"• 세션 시간: {current.get('range')}",
                            clock_line,
                        ]),
                    )
                ]
            else:
                previous_session = str(previous.get("session") or "CLOSED").upper()
                previous_key = str(previous.get("session_key") or "")
                if previous_session == current_session and previous_key == current_key:
                    continue
                if previous_session == "CLOSED" and current_session == "CLOSED":
                    notice_state[market] = current
                    continue

                transition_key = f"{market}:{previous_key}->{current_key}"
                message_parts = []

                # END and START are intentionally separate Telegram messages.
                if previous_session != "CLOSED":
                    message_parts.append((
                        "END",
                        "\n".join([
                            f"🔵 [{market}] [SESSION] END — "
                            f"{previous.get('label') or previous_session} 종료",
                            f"• 세션 시간: {previous.get('range') or '시간 정보 없음'}",
                            clock_line,
                        ]),
                    ))

                if current_session != "CLOSED":
                    start_lines = [
                        f"🔵 [{market}] [SESSION] START — "
                        f"{current.get('label') or current_session} 시작",
                        f"• 세션 시간: {current.get('range') or '시간 정보 없음'}",
                    ]
                    if market == "USA" and current_session == "PREMARKET":
                        start_lines.append(f"• Snowball 버전: {VERSION}")
                    start_lines.append(clock_line)
                    message_parts.append(("START", "\n".join(start_lines)))

                if not message_parts:
                    notice_state[market] = current
                    continue

            expected_parts = {part_id for part_id, _message in message_parts}
            sent_parts = set(partial_transitions.get(transition_key) or [])

            # Track delivery per message. When one side succeeds and the other
            # fails, retry only the failed side after 30 seconds.
            for part_id, message in message_parts:
                if part_id in sent_parts:
                    continue

                part_attempt_key = f"{transition_key}:{part_id}"
                last_attempt = float(attempts.get(part_attempt_key, 0) or 0)
                now_ts = time.time()
                if now_ts - last_attempt < 30.0:
                    continue
                attempts[part_attempt_key] = now_ts

                try:
                    sent = bool(send_telegram_message(message))
                except Exception as _telegram_session_error:
                    sent = False
                    log_to_file(
                        f"⚠️ [SESSION NOTICE] {market} {part_id} Telegram 예외: "
                        f"{type(_telegram_session_error).__name__}: {_telegram_session_error}"
                    )

                if sent:
                    sent_parts.add(part_id)
                    partial_transitions[transition_key] = sorted(sent_parts)
                    LIVE_CONFIG["_MARKET_SESSION_NOTICE_PARTIALS"] = partial_transitions
                    attempts.pop(part_attempt_key, None)
                    try:
                        # Log each lifecycle message independently as well.
                        log_to_all(COL_SUMM, message)
                    except Exception as _session_sheet_error:
                        log_to_file(
                            f"⚠️ [SESSION NOTICE] {market} {part_id} 시트 기록 실패: "
                            f"{type(_session_sheet_error).__name__}: {_session_sheet_error}"
                        )
                    log_to_file(
                        f"✅ [SESSION NOTICE] {market} {part_id} Telegram 전송 성공 "
                        f"| session={current_session} key={current_key}"
                    )
                else:
                    log_event_keepalive(
                        f"SESSION_NOTICE_RETRY_{market}_{part_id}",
                        f"⚠️ [SESSION NOTICE] {market} {part_id} 전송 실패 — 30초 후 해당 메시지만 재시도",
                        interval_sec=30,
                    )

            if expected_parts.issubset(sent_parts):
                notice_state[market] = current
                partial_transitions.pop(transition_key, None)
                for part_id in expected_parts:
                    attempts.pop(f"{transition_key}:{part_id}", None)
                if market == "KOR" and current_session == "REGULAR":
                    LIVE_CONFIG["_KOR_SESSION_NOTICE_KEY"] = current.get("date", "")
                log_to_file(
                    f"✅ [SESSION NOTICE] {market} 세션 경계 알림 완료 "
                    f"| parts={','.join(sorted(expected_parts))} "
                    f"| session={current_session} key={current_key}"
                )
            else:
                partial_transitions[transition_key] = sorted(sent_parts)

        LIVE_CONFIG["_MARKET_SESSION_NOTICE_STATE"] = notice_state
        LIVE_CONFIG["_MARKET_SESSION_NOTICE_ATTEMPTS"] = attempts
        LIVE_CONFIG["_MARKET_SESSION_NOTICE_PARTIALS"] = partial_transitions

    except Exception as e:
        log_event_keepalive(
            "MARKET_SESSION_NOTICE_ERROR",
            f"⚠️ [SESSION NOTICE] 경계 감지 실패: {type(e).__name__}: {e}",
            interval_sec=60,
        )



def is_usa_open_warmup_active(now_ny=None) -> bool:
    """USA 개장 가드타임은 10.18.13에서 제거된 상태를 유지한다."""
    return False


def is_kor_open_warmup_active(now_kst=None) -> bool:
    """10.27.05: KOR opening guard removed; normal signal/order processing starts at 09:00."""
    return False


def is_market_opening_warmup_active(mode=None) -> bool:
    """지정 시장의 개장 10분 가드타임 여부를 반환한다."""
    try:
        resolved_mode = str(
            mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""
        ).upper().strip()
        if resolved_mode == "USA":
            return is_usa_open_warmup_active()
        if resolved_mode == "KOR":
            return is_kor_open_warmup_active()
    except Exception:
        pass
    return False


def is_session_open_quiet(mode=None) -> bool:
    """장 시작 후 N분(기본 10분)은 자동 매매·신호 확정 없음. 수동 /sw 는 허용."""
    mode = str(mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "KOR").upper()
    minutes = int(LIVE_CONFIG.get("OPEN_QUIET_MINUTES", 10) or 10)
    minutes = max(0, min(minutes, 30))
    if minutes <= 0:
        return False
    # KOR: 시초 시간 가드를 사용하지 않는다.
    #       KOR 레거시 추세엔진는 시간 가드 없이 완료봉 확인만 사용한다.
    if mode == "KOR":
        return False
    # USA도 장초반 관망을 사용하지 않는다.
    # 프리마켓에서 이미 자동매매가 가능하므로 정규장 09:30 ET 전환 시에도
    # 동일한 MAJOR_SWING_3M Quant 실행 흐름을 그대로 이어간다.
    if mode == "USA":
        return False
    return False


# ==============================================================================
# 5. Config & Logging Utilities
# ==============================================================================
def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    print("❌ [CONFIG] config.json 파일이 존재하지 않습니다.")
    raise FileNotFoundError("❌ config.json을 찾을 수 없습니다.")


CONFIG = load_config()



def _should_print_terminal_log(msg):
    """터미널에는 전환/주문/리스크/오류 중심 로그만 출력한다.

    파일 로그(server_YYYYMMDD.log)는 기존처럼 전체 로그를 보존한다.
    터미널은 장시간 실행 시 반복적인 데이터/하트비트 로그를 줄여
    KOR↔USA, BULLISH↔BEARISH, 진입/청산, 손절 등의 변화가 잘 보이도록 한다.
    """
    text = str(msg or "")
    if not text:
        return False

    return (
        any(k in text for k in TERMINAL_ALWAYS_KEYWORDS)
        or any(k in text for k in TERMINAL_TRANSITION_KEYWORDS)
    )




def append_backtest_event(event_type: str, **fields):
    """Append machine-readable signal/trade audit events for reproducible backtests."""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        path = os.path.join(LOG_DIR, f"backtest_events_{_as_kst_datetime().strftime('%Y%m%d')}.jsonl")
        record = {
            "ts_kst": _as_kst_datetime().isoformat(timespec="seconds"),
            "event": str(event_type),
            "version": VERSION,
            **fields,
        }
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    except Exception as e:
        try:
            log_to_file(f"⚠️ [BACKTEST AUDIT] 기록 실패: {e}")
        except Exception:
            pass

def _start_kor_switch_post_observation(old_dir, target_dir, switch_ts=None):
    """실제 KOR SWITCH 직후 성과를 관측하기 위한 비거래 상태를 생성한다."""
    try:
        old_dir = str(old_dir or "").upper().strip()
        target_dir = str(target_dir or "").upper().strip()
        if old_dir not in ("BULLISH", "BEARISH") or target_dir not in ("BULLISH", "BEARISH"):
            return
        if old_dir == target_dir:
            return

        now_ts = float(switch_ts or time.time())
        target_ticker = KOR_LEV if target_dir == "BULLISH" else KOR_INV
        entry_price = None
        try:
            px = fetch_current_price(target_ticker, mode="KOR")
            entry_price = float(px or 0.0) or None
        except Exception as e:
            log_to_file(
                f"⚠️ [SWITCH POST] 시작가격 조회 실패 {target_ticker}: "
                f"{type(e).__name__}: {e}"
            )

        obs = {
            "market": "KOR",
            "switch_ts": now_ts,
            "switch_kst": datetime.fromtimestamp(
                now_ts, ZoneInfo("Asia/Seoul")
            ).isoformat(timespec="seconds"),
            "old_dir": old_dir,
            "target_dir": target_dir,
            "target_ticker": target_ticker,
            "target_price_at_switch": entry_price,
            "milestones_done": [],
            "returns": {},
            "mae_pct": 0.0,
            "mfe_pct": 0.0,
            "last_observed_price": entry_price,
        }
        KOR_SWITCH_POST_OBSERVATIONS.append(obs)
        if len(KOR_SWITCH_POST_OBSERVATIONS) > KOR_SWITCH_POST_OBSERVATION_MAX:
            del KOR_SWITCH_POST_OBSERVATIONS[:-KOR_SWITCH_POST_OBSERVATION_MAX]

        append_backtest_event(
            "SWITCH_POST_START",
            market="KOR",
            switch_kst=obs["switch_kst"],
            old_dir=old_dir,
            target_dir=target_dir,
            target_ticker=target_ticker,
            target_price_at_switch=entry_price,
        )
    except Exception as e:
        log_to_file(
            f"⚠️ [SWITCH POST] 시작 기록 실패: {type(e).__name__}: {e}"
        )


def _update_kor_switch_post_observations():
    """실제 SWITCH 후 1/3/5/10/15/30분 성과를 순차적으로 관측한다.

    관측 전용이며 주문/방향 결정에는 사용하지 않는다.
    """
    try:
        if not KOR_SWITCH_POST_OBSERVATIONS:
            return

        now_ts = time.time()
        for obs in list(KOR_SWITCH_POST_OBSERVATIONS):
            milestones = tuple(obs.get("milestones_done") or ())
            next_m = next(
                (
                    int(m)
                    for m in KOR_SWITCH_POST_MILESTONES_MIN
                    if int(m) not in milestones
                    and now_ts >= float(obs.get("switch_ts", 0.0) or 0.0) + int(m) * 60.0
                ),
                None,
            )
            if next_m is None:
                continue

            target_ticker = str(obs.get("target_ticker") or "").strip()
            try:
                px = fetch_current_price(target_ticker, mode="KOR")
                current_price = float(px or 0.0) or None
            except Exception as e:
                log_to_file(
                    f"⚠️ [SWITCH POST] 가격 조회 실패 {target_ticker}: "
                    f"{type(e).__name__}: {e}"
                )
                continue

            entry_price = float(obs.get("target_price_at_switch") or 0.0)
            if current_price is None or entry_price <= 0:
                # 시작 가격이 없으면 성과 계산은 하지 않고 다음 루프에서 재시도한다.
                continue

            ret_pct = (current_price / entry_price - 1.0) * 100.0
            obs.setdefault("returns", {})[str(next_m)] = ret_pct
            obs["mae_pct"] = min(
                float(obs.get("mae_pct", 0.0) or 0.0),
                ret_pct,
            )
            obs["mfe_pct"] = max(
                float(obs.get("mfe_pct", 0.0) or 0.0),
                ret_pct,
            )
            obs["last_observed_price"] = current_price
            done = set(int(x) for x in (obs.get("milestones_done") or ()))
            done.add(next_m)
            obs["milestones_done"] = sorted(done)

            append_backtest_event(
                "SWITCH_POST_RESULT",
                market="KOR",
                switch_kst=obs.get("switch_kst"),
                observed_kst=datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
                old_dir=obs.get("old_dir"),
                target_dir=obs.get("target_dir"),
                target_ticker=target_ticker,
                target_price_at_switch=entry_price,
                milestone_min=next_m,
                target_price=current_price,
                target_return_pct=ret_pct,
                mae_pct=float(obs.get("mae_pct", 0.0) or 0.0),
                mfe_pct=float(obs.get("mfe_pct", 0.0) or 0.0),
            )

            log_to_file(
                f"📊 [SWITCH POST] {obs.get('old_dir')}→{obs.get('target_dir')} "
                f"{next_m}m | {target_ticker}={current_price:.2f} "
                f"RET={ret_pct:+.3f}% MAE={float(obs.get('mae_pct', 0.0) or 0.0):+.3f}% "
                f"MFE={float(obs.get('mfe_pct', 0.0) or 0.0):+.3f}%"
            )
    except Exception as e:
        log_to_file(
            f"⚠️ [SWITCH POST] 갱신 예외: {type(e).__name__}: {e}"
        )


def _record_switch_context_audit(mode, prev_signal, new_signal, df, quant_result=None, reason=""):
    """SWITCH 순간의 시장환경 원자료를 JSONL로 기록한다.

    주의:
    - 매매 방향/주문 로직에는 전혀 관여하지 않는다.
    - KODEX 완료봉 흐름, KOSPI200 현물, USDKRW의 전환 시점 참고값만 기록한다.
    - 가능한 값만 기록하고, 데이터가 없으면 None으로 남긴다.
    """
    try:
        mode = str(mode or CURRENT_MODE or "").upper().strip()
        old_dir = str(prev_signal or "").upper().strip()
        target_dir = str(new_signal or "").upper().strip()
        now_kst = datetime.now(ZoneInfo("Asia/Seoul"))

        completed = None
        close_series = pd.Series(dtype=float)
        high_series = pd.Series(dtype=float)
        low_series = pd.Series(dtype=float)
        if df is not None and len(df) > 1:
            try:
                completed = drop_forming_bar(df, mode=mode)
            except Exception:
                completed = df.iloc[:-1].copy() if len(df) > 1 else df.copy()
            if completed is not None and not completed.empty:
                close_col = next((x for x in ("stck_prpr", "close") if x in completed.columns), None)
                high_col = next((x for x in ("stck_hgpr", "high") if x in completed.columns), None)
                low_col = next((x for x in ("stck_lwpr", "low") if x in completed.columns), None)
                if close_col:
                    close_series = pd.to_numeric(completed[close_col], errors="coerce").dropna()
                if high_col:
                    high_series = pd.to_numeric(completed[high_col], errors="coerce").dropna()
                if low_col:
                    low_series = pd.to_numeric(completed[low_col], errors="coerce").dropna()

        def _series_change(s, n):
            try:
                if s is None or len(s) <= n:
                    return None
                base = float(s.iloc[-(n + 1)])
                last = float(s.iloc[-1])
                if base <= 0 or last <= 0:
                    return None
                return (last / base - 1.0) * 100.0
            except Exception:
                return None

        kodex_5m = _series_change(close_series, 5)
        kodex_15m = _series_change(close_series, 15)
        last5 = kodex_5m
        prev5 = None
        try:
            if len(close_series) > 10:
                base = float(close_series.iloc[-11])
                mid = float(close_series.iloc[-6])
                if base > 0 and mid > 0:
                    prev5 = (mid / base - 1.0) * 100.0
        except Exception:
            prev5 = None

        range_15m_pct = None
        try:
            if len(high_series) >= 15 and len(low_series) >= 15:
                h = float(high_series.tail(15).max())
                l = float(low_series.tail(15).min())
                if l > 0:
                    range_15m_pct = (h / l - 1.0) * 100.0
        except Exception:
            range_15m_pct = None

        trend_efficiency_15m = None
        try:
            if len(close_series) >= 16:
                s15 = close_series.tail(16)
                net = abs(float(s15.iloc[-1]) - float(s15.iloc[0]))
                path = float(s15.diff().abs().sum())
                if path > 0:
                    trend_efficiency_15m = net / path
        except Exception:
            trend_efficiency_15m = None

        session = (
            str(LIVE_CONFIG.get("USA_SESSION") or get_usa_session()).upper().strip()
            if mode == "USA" else "REGULAR"
        )
        session_date = _session_date(mode)
        count_key = f"{mode}:{session_date}:{session}"
        counts = LIVE_CONFIG.setdefault("_SWITCH_AUDIT_COUNT", {})
        same_day_switch_count = int(counts.get(count_key, 0) or 0) + 1
        counts[count_key] = same_day_switch_count
        time_bucket = f"{now_kst.hour:02d}:00-{now_kst.hour:02d}:59"

        append_backtest_event(
            "SWITCH_CONTEXT",
            market=mode,
            session=session,
            switch_signal_ts=now_kst.isoformat(timespec="seconds"),
            signal_bar_ts=str(
                df.index[-2] if df is not None and len(df) >= 2 else (df.index[-1] if df is not None and len(df) else "")
            ),
            old_dir=old_dir,
            target_dir=target_dir,
            signal_close=(float(close_series.iloc[-1]) if len(close_series) else None),
            kodex200_change_5m_pct=kodex_5m,
            kodex200_change_15m_pct=kodex_15m,
            prior_5m_change_pct=prev5,
            reversal_5m_pair_gap_pp=(last5 - prev5 if last5 is not None and prev5 is not None else None),
            range_15m_pct=range_15m_pct,
            trend_efficiency_15m=trend_efficiency_15m,
            same_day_switch_count=same_day_switch_count,
            time_bucket=time_bucket,
            entry_filter_allowed=bool((quant_result or {}).get("MAJOR_SWING_ENTRY_FILTER_ALLOWED", True)),
            entry_filter_score=(quant_result or {}).get("MAJOR_SWING_ENTRY_FILTER_SCORE"),
            entry_filter_min_score=(quant_result or {}).get("MAJOR_SWING_ENTRY_FILTER_MIN_SCORE"),
            reason=str(reason),
        )

        log_to_file(
            f"🧭 [SWITCH AUDIT] {mode} {old_dir}→{target_dir} | "
            f"KODEX5={kodex_5m if kodex_5m is not None else 'NA'}% "
            f"15m={kodex_15m if kodex_15m is not None else 'NA'}% "
            f"range15={range_15m_pct if range_15m_pct is not None else 'NA'}% "
            f"eff15={trend_efficiency_15m if trend_efficiency_15m is not None else 'NA'} | "
            f"count={same_day_switch_count}"
        )
    except Exception as e:
        try:
            log_to_file(f"⚠️ [SWITCH AUDIT] 기록 예외: {type(e).__name__}: {e}")
        except Exception:
            pass


def log_to_file(msg):
    """Write to the active server.log and rotate it to a dated archive at midnight.

    - server.log is always the current day's live log file.
    - At the first log event on a new date, yesterday's server.log becomes
      server_YYYYMMDD.log and a fresh server.log is created.
    - Keep the current date and the previous two dated archives (three days total).
    - Use: tail -F logs/server.log (capital F follows the new file after rotation).
    - Existing log_to_file() call sites and terminal output remain unchanged.
    """
    global _LOG_ACTIVE_DATE, _LOG_LAST_RETENTION_CLEANUP_DATE
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    today_key = now.strftime("%Y%m%d")
    ts = now.strftime("%Y-%m-%d %H:%M:%S")
    # 11.11.01: Every direction token in server.log gets its own correct light.
    msg = format_direction_labels(msg)
    formatted_msg = f"[{ts}] {msg}"

    def _discover_active_date(path):
        """Infer the date of the last written record, including after a restart."""
        try:
            file_size = os.path.getsize(path)
            with open(path, "rb") as source:
                source.seek(max(0, file_size - 16384), os.SEEK_SET)
                tail_text = source.read().decode("utf-8", errors="replace")
            for line in reversed(tail_text.splitlines()):
                match = re.match(r"^\[(\d{4}-\d{2}-\d{2}) ", line)
                if match:
                    parsed_date = datetime.strptime(match.group(1), "%Y-%m-%d")
                    return parsed_date.strftime("%Y%m%d")
            return datetime.fromtimestamp(
                os.path.getmtime(path), ZoneInfo("Asia/Seoul")
            ).strftime("%Y%m%d")
        except Exception:
            return ""

    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with _LOG_FILE_LOCK:
            # Migrate away from the old symlink design without touching its target archive.
            if os.path.islink(LOG_ACTIVE_FILE):
                try:
                    os.remove(LOG_ACTIVE_FILE)
                except OSError:
                    pass

            # Remove the prior legacy alias only when it is actually a symlink.
            legacy_link = os.path.join(LOG_DIR, "server_current.log")
            if os.path.islink(legacy_link):
                try:
                    os.remove(legacy_link)
                except OSError:
                    pass

            rotation_retry_date = ""
            if os.path.isfile(LOG_ACTIVE_FILE):
                active_date = str(_LOG_ACTIVE_DATE or "").strip()
                if not active_date:
                    active_date = _discover_active_date(LOG_ACTIVE_FILE)

                if active_date and active_date != today_key:
                    archive_path = os.path.join(LOG_DIR, f"server_{active_date}.log")
                    try:
                        if os.path.exists(archive_path):
                            # Preserve both logs if a dated archive already exists.
                            # Append the active file to that archive before removing it.
                            with open(LOG_ACTIVE_FILE, "rb") as source, open(archive_path, "ab") as target:
                                if os.path.getsize(archive_path) > 0:
                                    target.write(b"\n")
                                while True:
                                    chunk = source.read(1024 * 1024)
                                    if not chunk:
                                        break
                                    target.write(chunk)
                            os.remove(LOG_ACTIVE_FILE)
                        else:
                            os.replace(LOG_ACTIVE_FILE, archive_path)
                    except OSError as rotate_error:
                        # Keep the old date marker so the next log event retries rotation.
                        rotation_retry_date = active_date
                        # Never discard the active log if archival fails.
                        try:
                            print(
                                f"⚠️ [LOG ROTATION] {LOG_ACTIVE_FILE} → {archive_path} 실패: {rotate_error}",
                                file=sys.stderr,
                                flush=True,
                            )
                        except Exception:
                            pass

            # A fresh active file is created automatically on the first append after rotation.
            with open(LOG_ACTIVE_FILE, "a", encoding="utf-8") as target:
                target.write(f"{formatted_msg}\n")
            _LOG_ACTIVE_DATE = rotation_retry_date or today_key

            # Keep three calendar dates: today and the previous two days.
            # The retention scan runs once per local date, not on every log message.
            if _LOG_LAST_RETENTION_CLEANUP_DATE != today_key:
                try:
                    keep_date_keys = {
                        (now.date() - timedelta(days=day_offset)).strftime("%Y%m%d")
                        for day_offset in range(LOG_RETENTION_DAYS)
                    }
                    for filename in os.listdir(LOG_DIR):
                        if not filename.startswith("server_") or not filename.endswith(".log"):
                            continue
                        archive_date_key = filename[len("server_"):-len(".log")]
                        if len(archive_date_key) != 8 or not archive_date_key.isdigit():
                            continue
                        if archive_date_key in keep_date_keys:
                            continue
                        archive_path = os.path.join(LOG_DIR, filename)
                        if os.path.isfile(archive_path) and not os.path.islink(archive_path):
                            try:
                                os.remove(archive_path)
                            except OSError:
                                pass
                    _LOG_LAST_RETENTION_CLEANUP_DATE = today_key
                except Exception:
                    # Retention cleanup must never interrupt the trading/data loop.
                    pass
    except Exception:
        pass

    try:
        if sys.stdout.isatty() and _should_print_terminal_log(msg):
            print(formatted_msg, flush=True)
    except Exception:
        pass

def _telegram_post_with_retry(url, payload, label="HTML", attempts=3, timeout=4):
    """Retry transient Telegram transport/server errors; return the final response or None.

    A connection failure can happen after Telegram accepted the message but before the
    response reached us. Retrying is preferable to silently losing critical alerts, but
    callers should understand that an ambiguous connection reset can rarely duplicate
    an alert. Telegram sendMessage does not expose an idempotency key.
    """
    try:
        total_attempts = max(1, int(attempts))
    except (TypeError, ValueError, OverflowError):
        total_attempts = 3
    retry_delays = (1.0, 2.0)

    for attempt in range(1, total_attempts + 1):
        try:
            response = requests.post(url, json=payload, timeout=timeout)
            status_code = int(getattr(response, "status_code", 0) or 0)
            retryable_status = status_code == 429 or 500 <= status_code <= 599

            if retryable_status and attempt < total_attempts:
                delay = retry_delays[min(attempt - 1, len(retry_delays) - 1)]
                if status_code == 429:
                    try:
                        retry_after = float(
                            (response.json() or {}).get("parameters", {}).get("retry_after", 0) or 0
                        )
                        if retry_after > 0:
                            delay = min(10.0, max(1.0, retry_after))
                    except (TypeError, ValueError, AttributeError):
                        pass
                log_to_file(
                    f"⚠️ [TELEGRAM RETRY] {label} 일시 오류 "
                    f"| status={status_code} | attempt={attempt}/{total_attempts} "
                    f"| {delay:.1f}초 후 재시도"
                )
                time.sleep(delay)
                continue

            return response

        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            error_type = type(exc).__name__
            if attempt < total_attempts:
                delay = retry_delays[min(attempt - 1, len(retry_delays) - 1)]
                log_to_file(
                    f"⚠️ [TELEGRAM RETRY] {label} 연결 오류 "
                    f"| {error_type} | attempt={attempt}/{total_attempts} "
                    f"| 전달 여부 불명확 | {delay:.1f}초 후 재시도"
                )
                time.sleep(delay)
                continue

            log_to_file(
                f"❌ [TELEGRAM] {label} 전송 실패 "
                f"| attempts={attempt}/{total_attempts} | {error_type} "
                f"| 전달 여부 불명확"
            )
            return None

        except requests.exceptions.RequestException as exc:
            # Do not log str(exc): requests may include the full bot-token URL.
            log_to_file(
                f"❌ [TELEGRAM] {label} 요청 실패 "
                f"| {type(exc).__name__} | 재시도 불가"
            )
            return None

        except Exception as exc:
            log_to_file(
                f"❌ [TELEGRAM] {label} 예기치 않은 전송 예외 "
                f"| {type(exc).__name__}"
            )
            return None

    return None


def _filter_inverse_etf_telegram_message(message):
    """Hide inverse-ETF alerts from Telegram while retaining bullish ETF messages."""
    raw = str(message or "")
    inverse_pattern = re.compile(
        r"(?<![A-Z0-9])SOXS(?![A-Z0-9])|KODEX\s*인버스|(?<!\d)114800(?!\d)|(?<![가-힣A-Za-z])인버스(?![가-힣A-Za-z])",
        flags=re.IGNORECASE,
    )
    if not inverse_pattern.search(raw):
        return raw, False

    action_pattern = re.compile(
        r"매수|매도|청산|체결|주문|타이밍|신호|진입|DCA|WATCH|BUY|SELL|ENTRY|EXIT",
        flags=re.IGNORECASE,
    )
    selector_pattern = re.compile(
        r"선택\s*대상|주문\s*종목|대상\s*종목|매매\s*대상|실행\s*종목|"
        r"selected\s*ticker|target\s*ticker|ticker|symbol",
        flags=re.IGNORECASE,
    )

    lines = raw.splitlines()
    inverse_trade_alert = False
    for index, line in enumerate(lines):
        if not inverse_pattern.search(line):
            continue
        has_bullish_instrument = bool(
            re.search(r"SOXL|KODEX\s*200|069500", line, flags=re.IGNORECASE)
        )
        if (
            (selector_pattern.search(line) or action_pattern.search(line))
            and not has_bullish_instrument
        ):
            inverse_trade_alert = True
            break
        if index == 0 and action_pattern.search(raw) and not has_bullish_instrument:
            inverse_trade_alert = True
            break
    if inverse_trade_alert:
        return None, True

    # Keep the bullish instrument while removing inverse symbols from paired labels.
    cleaned = re.sub(
        r"\bSOXL\s*[/·,]\s*SOXS\b", "SOXL", raw, flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r"\bSOXL\s+(?:및|과|와)\s+SOXS\b", "SOXL", cleaned, flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r"\bKODEX\s*200\s*[/·,]\s*KODEX\s*인버스\b",
        "KODEX 200", cleaned, flags=re.IGNORECASE
    )

    filtered_lines = []
    for line in cleaned.splitlines():
        if inverse_pattern.search(line):
            # Common paired-price formats: keep SOXL/KODEX 200, drop only the inverse quote.
            line = re.sub(
                r"\s*[|/,·]\s*SOXS\b\s*(?:[:=]\s*)?(?:\$\s*)?[\d,.]*",
                "", line, flags=re.IGNORECASE
            )
            line = re.sub(
                r"\s*[|/,·]\s*(?:KODEX\s*)?인버스\b"
                r"(?:\s*\([^)]*\))?\s*(?:[:=]\s*)?[\d,.]*\s*원?",
                "", line, flags=re.IGNORECASE
            )
            if inverse_pattern.search(line):
                continue
        filtered_lines.append(line)

    filtered = re.sub(r"\n{3,}", "\n\n", "\n".join(filtered_lines)).strip()
    return (filtered or None), True


def send_telegram_message(msg, manual_command=False, apply_direction_light=True):
    """3) 텔레그램: 실제 체결/청산/명령 응답 + 유효한 AI 판단만 전송."""
    # 10.27.05: KOR opening guard removed; valid KOR trade signals may be sent from 09:00.
    # Other non-trading/background message policy remains unchanged.
    _opening_warmup_mode = str(
        LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""
    ).upper().strip()
    _msg_lower = str(msg or "").lower()

    # Preserve explicit Quant fallback diagnostics in the operational sheet.
    _sheet_operational_exception = "[usa quant fallback]" in _msg_lower
    if _sheet_operational_exception:
        try:
            log_to_sheet_col(COL_SUMM, str(msg), dedup_sec=10)
        except Exception as _sheet_log_error:
            log_to_file(
                f"⚠️ [TRADING_SHEET] Quant fallback 로그 저장 실패: "
                f"{type(_sheet_log_error).__name__}: {_sheet_log_error}"
            )

    _manual_command_output = bool(manual_command) or bool(
        getattr(_TELEGRAM_THREAD_CONTEXT, "manual_command", False)
    )
    _verified_trade_fill = bool(
        re.search(r"(?:매수|매도)\s+(?:전량체결|부분체결)", str(msg))
        and ("체결시각" in str(msg) or "이번 체결" in str(msg) or "• 체결:" in str(msg))
    )
    # Automatic Telegram notifications mirror verified transaction rows in TRADING.
    # Direct command replies remain available to the command sender.
    if not _manual_command_output and not _verified_trade_fill:
        return False

    # 11.30.02: Automatic Telegram alerts exclude SOXS and KODEX Inverse.
    # Manual command responses remain untouched; trade execution and data logic are unchanged.
    if not _manual_command_output and not _verified_trade_fill:
        _filtered_telegram_msg, _inverse_telegram_message = (
            _filter_inverse_etf_telegram_message(msg)
        )
        if _inverse_telegram_message and _filtered_telegram_msg is None:
            log_to_file(
                f"⏭️ [TELEGRAM INVERSE ETF EXCLUDED] 자동 역방향 ETF 알림 억제 "
                f"| prefix={str(msg).splitlines()[0][:120]}"
            )
            return True
        if _filtered_telegram_msg is not None:
            msg = _filtered_telegram_msg
            _msg_lower = str(msg or "").lower()

    # 11.12.03: USA KST 07:00~10:00 GAP은 계산 공백이 아니라 사용자 알림 공백이다.
    # KIS 분봉/EMA/BOS/CHoCH 상태 계산은 data_thread에서 계속 진행하며,
    # 여기서는 일반 방향·관찰·세션 메시지만 차단한다. 실제 체결/주문 및 위험 알림,
    # 사용자가 직접 입력한 명령 응답은 예외로 보존한다.
    try:
        _telegram_gap_market = str(
            infer_telegram_market(str(msg), current_mode=_opening_warmup_mode) or ""
        ).upper().strip()
        if _telegram_gap_market not in ("USA", "KOR"):
            _telegram_gap_market = _opening_warmup_mode
        _telegram_usa_gap = (
            _telegram_gap_market == "USA"
            and get_usa_session() == "GAP"
        )
        if _telegram_usa_gap:
            LIVE_CONFIG["_USA_GAP_TELEGRAM_QUIET_ACTIVE"] = True
    except Exception as _telegram_gap_check_error:
        _telegram_usa_gap = False
        log_to_file(
            f"⚠️ [TELEGRAM GAP QUIET] 세션 확인 실패: "
            f"{type(_telegram_gap_check_error).__name__}: {_telegram_gap_check_error}"
        )

    _telegram_gap_execution = any(
        marker in str(msg)
        for marker in (
            "[체결]", "[주문 완료]", "[매수 완료]", "[매도 완료]",
            "[청산 완료]", "[손절 체결]", "[실제 체결]",
            "전량체결", "부분체결", "체결시각:",
        )
    )
    _telegram_gap_critical_markers = (
        "손절", "STOP LOSS", "STOP-LOSS", "STOP_LOSS", "[HARD STOP]", "[SOFT STOP]",
        "청산 실패", "청산 확인 실패", "청산 주문 실패", "청산 재시도",
        "강제 청산", "긴급 청산", "주문 실패", "주문 거부", "주문 오류",
        "주문 취소 실패", "체결 실패", "체결 확인 실패", "매도 체결 확인 실패",
        "매도 실패", "매수 실패", "주문 접수됨", "미체결", "체결 확인 중",
        "MARKET_CLOSE_FAIL", "ORDER_PENDING", "ORDER_FAIL", "ORDER_REJECT",
        "LIQUIDATION_FAIL", "[EXIT FAIL]",
        "[KIS API ERROR]", "계좌 조회 실패", "잔고 조회 실패", "예수금 조회 실패",
        "[RISK ALERT]", "[AUTO PROTECTION]",
    )
    _telegram_gap_critical = any(
        marker.lower() in _msg_lower for marker in _telegram_gap_critical_markers
    )

    _telegram_gap_recovery_boundary = bool(
        LIVE_CONFIG.get("_USA_GAP_TELEGRAM_QUIET_ACTIVE", False)
        and _telegram_gap_market == "USA"
        and "[SESSION]" in str(msg)
        and "USA DAY 주간거래" in str(msg)
        and "START" in str(msg)
    )
    if _telegram_gap_recovery_boundary and not _manual_command_output:
        log_to_file(
            "⏭️ [TELEGRAM GAP RECOVERY] USA DAY 경계 알림 억제 "
            "| 최신 방향 요약 1회로 통합"
        )
        # notify_market_session_boundaries treats this as handled, preventing a later replay.
        return True

    if (
        _telegram_usa_gap
        and not _manual_command_output
        and not _telegram_gap_execution
        and not _telegram_gap_critical
    ):
        log_to_file(
            f"⏭️ [TELEGRAM GAP QUIET] USA KST 07:00~10:00 일반 알림 억제 "
            f"| prefix={str(msg).splitlines()[0][:120]}"
        )
        # Treat intentional suppression as handled: do not retry or replay it at 10:00.
        return True

    # 10.21.02: Telegram은 매매·실제 실행 결과·수동 요청/명령 응답만 유지한다.
    _telegram_trade_or_execution = any(
        marker in str(msg)
        for marker in (
            "[매매]", "[매매 타이밍]", "[DIRECTION]", "[체결]", "[주문 완료]", "[매수 완료]",
            "[매도 완료]", "[청산 완료]", "[손절 체결]", "[실제 체결]",
        )
    )
    _telegram_background_only_markers = (
        "[SESSION]", "[BOOT]", "[SYSTEM]", "[MODE]", "[TRADING STATUS]",
        "[KOR DATA]", "[MARKET CLOSE]", "[SERVER START]", "[STARTUP STATUS]",
    )
    _background_only = any(
        marker.lower() in _msg_lower for marker in _telegram_background_only_markers
    )
    # 10.28.04: Send explicit session start/transition/end alerts even in trade-only mode.
    # In particular, the USA DAY -> PREMARKET transition marks the point when new
    # extended-hours price discovery begins; suppressing it leaves users seeing only DAY state.
    _telegram_session_boundary = bool(
        "[SESSION]" in str(msg)
        and any(_session_word in str(msg) for _session_word in ("→", " 시작", " 종료", " 진행 중"))
    )
    if (
        _background_only
        and not _telegram_trade_or_execution
        and not _manual_command_output
        and not _telegram_session_boundary
    ):
        log_to_file(
            f"⏭️ [TELEGRAM TRADE-ONLY] 비매매 백그라운드 메시지 억제 "
            f"| prefix={str(msg).splitlines()[0][:100]}"
        )
        return False

    if (
        is_market_opening_warmup_active(_opening_warmup_mode)
        and "[매매]" not in str(msg)
        and "[SESSION]" not in str(msg)
        and "시작 방향]" not in str(msg)
        and "시작 상태 복원]" not in str(msg)
        and "[USA MACRO MONITOR]" not in str(msg)
        and "[GLOBAL AI MARKET SHIFT]" not in str(msg)
        and "[GLOBAL LOCAL MARKET SHIFT]" not in str(msg)
        and "[GLOBAL NEWS ALERT]" not in str(msg)
    ):
        _opening_warmup_label = (
            "USA NY 09:30~09:39 / KST 22:30~22:39 (서머타임) · 23:30~23:39 (표준시)" if _opening_warmup_mode == "USA"
            else "KOR KST 09:00~09:09"
        )
        log_event_keepalive(
            f"{_opening_warmup_mode}_OPEN_WARMUP_TELEGRAM_SUPPRESSED",
            f"⏭️ [{_opening_warmup_mode} OPEN WARMUP] {_opening_warmup_label} — 비매매 Telegram 전송 생략",
            interval_sec=60,
        )
        return False

    token = CONFIG.get("TELEGRAM_TOKEN")
    chat_id = CONFIG.get("CHAT_ID")
    if not token or not chat_id:
        log_to_file("⚠️ [TELEGRAM] BOT TOKEN 또는 CHAT ID 미설정 — 발송 생략")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    # 9.28.18: Telegram 전송 시에만 구분자 "|"를 줄바꿈으로 표시한다.
    # 파일/콘솔 로그의 "|"는 그대로 유지하고, Telegram 가독성만 개선한다.
    # 11.11.01: Correct each BULLISH/BEARISH/NEUTRAL label before adding the
    # current market's authoritative EMA direction light to the message header.
    telegram_msg = format_direction_labels(str(msg).replace("|", "\n"))

    telegram_msg = re.sub(r"(?m)^[ \t]*https?://\S+[ \t]*$", "", telegram_msg)
    telegram_msg = re.sub(r"[ \t]{2,}", " ", telegram_msg)
    telegram_msg = re.sub(r"(?m)^[ \t]*[-•·:]?[ \t]*$", "", telegram_msg)
    telegram_msg = re.sub(r"\n{3,}", "\n\n", telegram_msg).strip()

    # 10.28.05: Make the current direction immediately visible in standard trade-alert titles.
    # Prefer the current Quant direction on restart recovery; otherwise use the final
    # direction shown on the trade alert's "방향" line (e.g. BEARISH → BULLISH).
    try:
        _telegram_title_lines = telegram_msg.splitlines()
        if (
            _telegram_title_lines
            and _telegram_title_lines[0].lstrip().startswith("📌 [매매]")
        ):
            _title_direction = ""
            _current_quant_match = re.search(
                r"현재\s*Quant\s+(BULLISH|BEARISH|NEUTRAL)\b",
                telegram_msg,
                flags=re.IGNORECASE,
            )
            if _current_quant_match:
                _title_direction = _current_quant_match.group(1).upper()
            else:
                _direction_line = next(
                    (
                        _line for _line in _telegram_title_lines
                        if re.search(r"방향\s*:", _line)
                    ),
                    "",
                )
                _direction_tokens = re.findall(
                    r"\b(BULLISH|BEARISH|NEUTRAL)\b",
                    _direction_line,
                    flags=re.IGNORECASE,
                )
                if _direction_tokens:
                    _title_direction = _direction_tokens[-1].upper()

            if _title_direction:
                _title = _telegram_title_lines[0].strip()
                # Avoid duplicating the tag if the alert already carries it.
                _title = re.sub(
                    r"\s*[—–-]\s*(?:🟢|🔴|🟡|⚪|⚫|❔)?\s*\[(?:BULLISH|BEARISH|NEUTRAL)\]\s*$",
                    "",
                    _title,
                    flags=re.IGNORECASE,
                )
                _title = re.sub(
                    r"\s*(?:🟢|🔴|🟡|⚪|⚫|❔)?\s*\[(?:BULLISH|BEARISH|NEUTRAL)\]\s*$",
                    "",
                    _title,
                    flags=re.IGNORECASE,
                )
                _title_direction_icon = {
                    "BULLISH": "🟢",
                    "BEARISH": "🔴",
                    "NEUTRAL": "🟡",
                }.get(_title_direction, "❔")
                _market_title_match = re.match(
                    r"^(📌\s*\[매매\]\s*(?:USA|KOR))\b(.*)$",
                    _title,
                    flags=re.IGNORECASE,
                )
                if _market_title_match:
                    _title_prefix = _market_title_match.group(1).strip()
                    # Second traffic light: direction reached by this trade transition.
                    _title_prefix = re.sub(
                        r"^📌",
                        _title_direction_icon,
                        _title_prefix,
                        count=1,
                    )
                    _title_suffix = _market_title_match.group(2).strip()
                    _telegram_title_lines[0] = (
                        f"{_title_prefix} — {_title_direction_icon} [{_title_direction}]"
                    )
                    # Keep any session suffix visible after the standardized title.
                    if _title_suffix:
                        _telegram_title_lines.insert(1, _title_suffix)
                else:
                    _telegram_title_lines[0] = (
                        f"{_title.rstrip()} — {_title_direction_icon} [{_title_direction}]"
                    )
                telegram_msg = "\n".join(_telegram_title_lines)
    except Exception as _telegram_title_error:
        log_to_file(
            f"⚠️ [TELEGRAM TITLE] 방향 제목 보정 실패: "
            f"{type(_telegram_title_error).__name__}: {_telegram_title_error}"
        )

    # Direction lights are for market-direction messages. Independent observers
    # such as the SOXL accumulation watcher may explicitly opt out.
    if apply_direction_light:
        try:
            _telegram_current_mode = str(
                LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""
            ).upper().strip()
            _telegram_market = infer_telegram_market(
                telegram_msg,
                current_mode=_telegram_current_mode,
            )
            _telegram_direction = resolve_telegram_final_direction(
                market=_telegram_market,
                current_mode=_telegram_current_mode,
                final_direction=(
                    LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")
                    or LIVE_CONFIG.get("TREND_DIRECTION")
                ),
                usa_last_direction=LIVE_CONFIG.get("_USA_LAST_DIRECTIONAL_SIGNAL"),
            )
            telegram_msg = prepend_telegram_direction_light(
                telegram_msg,
                _telegram_direction,
            )
        except Exception as _telegram_direction_light_error:
            log_to_file(
                f"⚠️ [TELEGRAM DIRECTION LIGHT] 적용 실패: "
                f"{type(_telegram_direction_light_error).__name__}: "
                f"{_telegram_direction_light_error}"
            )

    # 11.27.09: Standardize the market-first title on every outgoing Telegram message.
    telegram_msg = normalize_telegram_market_title(telegram_msg)
    # Purpose/category overlays removed; automatic trade output mirrors worksheet fill history.

    # Fill history must remain byte-for-byte identical to the worksheet's SUMMARY text.
    if _verified_trade_fill:
        telegram_msg = str(msg)

    # 11.12.18: Escape literal <, > and & in message text before HTML parsing.
    # Intentional Telegram <b>/<i>/<code> tags remain intact; EMA5 < EMA10 comparisons
    # and other plain-text symbols no longer get interpreted as malformed HTML tags.
    telegram_msg = escape_telegram_html(telegram_msg)
    payload = {"chat_id": chat_id, "text": telegram_msg, "parse_mode": "HTML"}

    try:
        response = _telegram_post_with_retry(
            url, payload, label="HTML", attempts=3, timeout=4
        )
        if response is None:
            return False
        if response.ok:
            return True

        # Telegram 400은 대개 HTML parse 오류이므로 원문 오류를 먼저 기록한다.
        if response.status_code == 400:
            detail = str(getattr(response, "text", "") or "")[:500]
            log_to_file(f"⚠️ [TELEGRAM] HTML 발송 실패 400 | {detail}")

            # parse_mode 제거 후 재전송: 메시지 자체는 그대로 전달
            fallback_payload = {"chat_id": chat_id, "text": telegram_msg}
            fallback = _telegram_post_with_retry(
                url, fallback_payload, label="일반 텍스트", attempts=3, timeout=4
            )
            if fallback is not None and fallback.ok:
                log_to_file("✅ [TELEGRAM] HTML 실패 → 일반 텍스트 재전송 성공")
                return True

            if fallback is None:
                log_to_file("❌ [TELEGRAM] 일반 텍스트 재전송 실패 | 네트워크 오류")
            else:
                log_to_file(
                    f"❌ [TELEGRAM] 일반 텍스트 재전송도 실패 "
                    f"status={fallback.status_code} | {str(getattr(fallback, 'text', '') or '')[:500]}"
                )
            return False

        log_to_file(
            f"❌ [TELEGRAM] HTTP 발송 실패 "
            f"| status={response.status_code} "
            f"| {str(getattr(response, 'text', '') or '')[:500]}"
        )
        return False

    except Exception as e:
        # requests 예외 문자열에는 Telegram bot-token URL이 포함될 수 있으므로 제거한다.
        safe_error = str(e)
        safe_error = re.sub(
            r"https?://api\.telegram\.org/bot[^/\s]+/sendMessage",
            "https://api.telegram.org/bot<REDACTED>/sendMessage",
            safe_error,
        )
        if token:
            safe_error = safe_error.replace(str(token), "<REDACTED>")
        log_to_file(
            f"❌ [TELEGRAM] 알 수 없는 발송 예외 "
            f"| {type(e).__name__}: {safe_error[:300]}"
        )
        return False


def _notify_usa_gap_recovery_direction():
    """Clear USA GAP mute without sending a direction-only Telegram; candidate stories then resume."""
    try:
        if not bool(LIVE_CONFIG.get("_USA_GAP_TELEGRAM_QUIET_ACTIVE", False)):
            return False
        if get_usa_session() != "DAY":
            return False

        now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
        session_key = str(_session_date("USA") or now_kst.strftime("%Y-%m-%d"))
        LIVE_CONFIG["_USA_GAP_RECOVERY_LAST_ATTEMPT_TS"] = time.time()
        LIVE_CONFIG["_USA_GAP_RECOVERY_NOTICE_KEY"] = session_key
        LIVE_CONFIG["_USA_GAP_TELEGRAM_QUIET_ACTIVE"] = False
        log_to_file(
            f"📵 [USA GAP RECOVERY] 방향 단독 Telegram 억제 | session={session_key} "
            "| 최신 EMA 후보 스토리만 재개"
        )
        return True
    except Exception as exc:
        log_to_file(
            f"⚠️ [USA GAP RECOVERY] 최신 방향 알림 실패: "
            f"{type(exc).__name__}: {exc}"
        )
        return False


def log_to_all(column, log_msgs, trend_direction=None):
    """중요 로그를 파일과 Google Sheets에 기록한다.

    trend_direction이 주어지면 메시지 문자열 재해석이나 전역 상태값보다
    해당 이벤트를 만든 확정 방향을 B열 TREND_DIRECTION에 우선 기록한다.
    """
    combined_msg = (
        "\n".join(str(m) for m in log_msgs if m)
        if isinstance(log_msgs, (list, tuple))
        else str(log_msgs)
    )
    if not combined_msg:
        return
    log_to_file(combined_msg)
    log_to_sheet_col(
        column,
        combined_msg,
        trend_direction=trend_direction,
    )


def _get_trading_session_label(mode):
    """현재 시장의 세션을 사람이 읽기 쉬운 문자열로 반환."""
    try:
        mode = str(mode or CURRENT_MODE or "KOR").upper()
        if mode == "USA":
            return get_usa_session()
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        hm = now.strftime("%H%M")
        if "0900" <= hm < "1520":
            return "REGULAR"
        if "0830" <= hm < "0900":
            return "PREOPEN"
        if "1520" <= hm < "1530":
            return "CLOSE_AUCTION"
        return "CLOSED"
    except Exception:
        return "UNKNOWN"


def _directional_target_ticker(mode, direction):
    """Return the ETF selected by a confirmed direction, never by a NEUTRAL state."""
    mode = str(mode or "").upper().strip()
    direction = str(direction or "").upper().strip()
    if mode == "USA":
        return USA_LEV if direction == "BULLISH" else USA_INV if direction == "BEARISH" else ""
    if mode == "KOR":
        return KOR_LEV if direction == "BULLISH" else KOR_INV if direction == "BEARISH" else ""
    return ""


def _remember_last_directional_target(mode, direction):
    """Remember the last directional ETF independently from the live direction."""
    mode = str(mode or "").upper().strip()
    target = _directional_target_ticker(mode, direction)
    if not target:
        return ""
    targets = LIVE_CONFIG.get("_LAST_DIRECTIONAL_TARGET_BY_MODE")
    if not isinstance(targets, dict):
        targets = {}
        LIVE_CONFIG["_LAST_DIRECTIONAL_TARGET_BY_MODE"] = targets
    targets[mode] = str(target).upper().strip()
    return targets[mode]


def _clear_directional_display_memory(mode):
    """Clear display-only target/angle memory on /reset or a full engine reset."""
    mode = str(mode or "").upper().strip()
    targets = LIVE_CONFIG.get("_LAST_DIRECTIONAL_TARGET_BY_MODE")
    if isinstance(targets, dict):
        targets.pop(mode, None)
    angles = LIVE_CONFIG.get("_SESSION_EMA_LAST_VALID_ANGLE")
    if isinstance(angles, dict):
        angles.pop(mode, None)
    confirmations = LIVE_CONFIG.get("_SESSION_EMA_DIRECTION_CONFIRMATION_STATE")
    if isinstance(confirmations, dict):
        confirmations.pop(mode, None)


def update_trading_status(state=None, ticker=None, side=None, attempt=None, filled_qty=None, force=False, mode=None):
    """상태 변경은 즉시 기록하고, 동일 상태의 반복 로그는 30초 간격으로 제한."""
    global LAST_TRADING_STATUS_LOG_TS, LAST_TRADING_STATUS_LOG_SIGNATURE
    try:
        mode = str(mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "NONE").upper()
        ticker_text = str(ticker or "").upper().strip()
        # During dual-market execution, the main global direction belongs to USA.
        # For the four traded ETFs, derive the displayed target direction from the
        # actual market-specific instrument so a KOR order cannot display USA's state.
        if ticker_text in (KOR_LEV, USA_LEV):
            direction = "BULLISH"
        elif ticker_text in (KOR_INV, USA_INV):
            direction = "BEARISH"
        else:
            direction = str(
                LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")
                or LIVE_CONFIG.get("TREND_DIRECTION")
                or "NEUTRAL"
            ).upper()
        if direction not in ("BULLISH","BEARISH","NEUTRAL"):
            direction = "NEUTRAL"

        # Keep the confirmed structural direction visible even while entry is
        # WAIT. The trade permission and ETF target are separate fields.
        direction_wait = False
        direction_status = ""
        if ticker is None:
            decisions = LIVE_CONFIG.get("_DIRECTION_DECISION_BY_MODE") or {}
            decision = decisions.get(mode) if isinstance(decisions, dict) else None
            if isinstance(decision, dict):
                decision_status = str(decision.get("status") or "WAIT").upper().strip()
                structure_direction = str(
                    decision.get("structure_direction") or "NEUTRAL"
                ).upper().strip()
                if structure_direction in ("BULLISH", "BEARISH"):
                    direction = structure_direction
                direction_wait = decision_status != "ALLOW"
                direction_status = decision_status
        if ticker is not None:
            TRADING_STATUS["ticker"] = ticker_text
        if side is not None:
            TRADING_STATUS["side"] = str(side).upper()
        if state is not None:
            TRADING_STATUS["state"] = str(state).upper()
        if attempt is not None:
            TRADING_STATUS["attempt"] = int(attempt)
        if filled_qty is not None:
            TRADING_STATUS["filled_qty"] = float(filled_qty or 0)

        now = time.time()
        TRADING_STATUS["last_update"] = now
        auto = "OFF(관망)" if is_observation_mode() else "ON"
        session = _get_trading_session_label(mode)
        directional_target = _remember_last_directional_target(mode, direction)
        target_map = LIVE_CONFIG.get("_LAST_DIRECTIONAL_TARGET_BY_MODE") or {}
        remembered_target = (
            str(target_map.get(mode) or "").upper().strip()
            if isinstance(target_map, dict) else ""
        )
        target = "WAIT" if direction_wait else (directional_target or remembered_target or "-")
        stage = TRADING_STATUS.get("state") or "WAIT"
        attempt_text = f" | 보충 {int(TRADING_STATUS.get('attempt') or 0)}/6회" if stage=="BUYING" else ""
        filled = float(TRADING_STATUS.get("filled_qty") or 0)
        status_signature = (
            mode, session, direction, target, stage, attempt_text, filled, auto
        )
        same_status = status_signature == LAST_TRADING_STATUS_LOG_SIGNATURE
        if (
            not force
            and same_status
            and now - float(LAST_TRADING_STATUS_LOG_TS or 0) < TRADING_STATUS_LOG_INTERVAL_SEC
        ):
            return

        if direction_status:
            log_to_file(
                f"📌 [TRADING STATUS] {mode} | {session} | 주구조={direction} | "
                f"매매판정={direction_status} | 목표={target} | 단계={stage}{attempt_text} | "
                f"체결누적={filled:g}주 | 자동매매={auto}"
            )
        else:
            log_to_file(
                f"📌 [TRADING STATUS] {mode} | {session} | {direction} | "
                f"목표={target} | 단계={stage}{attempt_text} | "
                f"체결누적={filled:g}주 | 자동매매={auto}"
            )
        LAST_TRADING_STATUS_LOG_TS = now
        LAST_TRADING_STATUS_LOG_SIGNATURE = status_signature
    except Exception as e:
        log_to_file(f"⚠️ [TRADING STATUS] 기록 실패: {e}")


def is_regular_auto_trade_session(mode=None, side=None, now_kst=None) -> bool:
    """Allow automatic orders only during the selected market's regular session."""
    if is_observation_mode():
        return False
    side = str(side or "").upper().strip()
    if side not in ("", "BUY", "SELL"):
        return False

    # Temporary policy switch. False restores the previous /auto ON time policy.
    if not bool(AUTO_TRADE_REGULAR_SESSION_ONLY):
        return True

    market = str(
        mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""
    ).upper().strip()
    try:
        current_kst = _as_kst_datetime(now_kst)
    except Exception as exc:
        log_event_keepalive(
            f"AUTO_SESSION_TIME_ERROR_{market}",
            f"⚠️ [AUTO SESSION] {market} 현재시각 확인 실패 — 자동주문 차단: {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
        return False

    if market == "KOR":
        if (
            current_kst.weekday() >= 5
            or current_kst.strftime("%Y-%m-%d") in KOR_HOLIDAYS
        ):
            return False
        current_time = current_kst.time().replace(tzinfo=None)
        return dtime(9, 0) <= current_time < dtime(15, 30)

    if market == "USA":
        try:
            current_ny = current_kst.astimezone(ZoneInfo("America/New_York"))
            if (
                current_ny.weekday() >= 5
                or current_ny.strftime("%Y-%m-%d") in USA_HOLIDAYS
            ):
                return False
            return get_usa_session(current_kst) == "REGULAR"
        except Exception as exc:
            log_event_keepalive(
                "USA_AUTO_SESSION_TIME_ERROR",
                f"⚠️ [USA AUTO SESSION] 정규장 판정 실패 — 자동주문 차단: {type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            return False

    return False

def is_observation_mode() -> bool:
    """
    현재 자동매매 관망 상태를 반환한다.
    서버 시작 시에는 True(자동매매 OFF)이며 /auto on|off 로 전환한다.
    """
    return bool(OBSERVATION_MODE)


# ==============================================================================
# 3-1. AI Trade Journal — 실제 체결 기반 거래 기억
# ==============================================================================
def _trade_journal_default():
    return {
        "version": 1,
        "updated_at": "",
        "trades": [],
        "open_positions": {},
        "fill_events": [],
        "realized_events": [],
    }


def _trade_journal_load():
    """거래 저널을 읽는다. 파일이 없거나 깨졌으면 빈 구조로 시작한다."""
    try:
        if not os.path.exists(TRADE_JOURNAL_PATH):
            return _trade_journal_default()
        with open(TRADE_JOURNAL_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return _trade_journal_default()
        data.setdefault("version", 1)
        data.setdefault("updated_at", "")
        data.setdefault("trades", [])
        data.setdefault("open_positions", {})
        data.setdefault("fill_events", [])
        data.setdefault("realized_events", [])
        if not isinstance(data["trades"], list):
            data["trades"] = []
        if not isinstance(data["open_positions"], dict):
            data["open_positions"] = {}
        if not isinstance(data["fill_events"], list):
            data["fill_events"] = []
        if not isinstance(data["realized_events"], list):
            data["realized_events"] = []
        return data
    except Exception as e:
        log_to_file(f"⚠️ [TRADE JOURNAL] 읽기 실패 → 빈 저널 사용: {e}")
        return _trade_journal_default()


def _trade_journal_save(data):
    """저널을 임시 파일에 저장한 뒤 원자적으로 교체한다."""
    try:
        os.makedirs(os.path.dirname(TRADE_JOURNAL_PATH), exist_ok=True)
        data["updated_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat()
        temp_path = TRADE_JOURNAL_PATH + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(temp_path, TRADE_JOURNAL_PATH)
        return True
    except Exception as e:
        log_to_file(f"⚠️ [TRADE JOURNAL] 저장 실패: {e}")
        return False


def _trade_journal_context_from_live():
    """진입 당시의 Quant 방향 및 상태를 보존한다. 수동 주문이면 참고 정보로만 저장한다."""
    return {
        "quant_direction": _ai_norm_direction(
            LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
        ),
        "quant_state": str(
            LIVE_CONFIG.get("MARKET_STATE", "")
        )[:80],
        "final_direction": _ai_norm_direction(
            LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL")
        ),
    }


def _append_journal(items, item, limit=4000):
    items = items if isinstance(items, list) else []
    items.append(item)
    if len(items) > limit:
        del items[:-limit]
    return items


def _normalize_journal_position(p, mode, ticker):
    """Upgrade old open positions and reject conflicting legacy cost bases."""
    qty = max(0.0, float(p.get("open_qty", 0) or 0))
    if qty <= 1e-8 or (int(p.get("accounting_version", 0) or 0) >= 2 and "exit_cost_basis_accum" in p):
        return p
    avg = float(p.get("entry_avg_price", 0) or 0)
    cost = float(p.get("entry_cost", 0) or 0)
    bought = float(p.get("entry_qty", 0) or 0)
    known = avg > 0
    if known and cost > 0 and bought > qty and bought > 0:
        if abs(cost / bought - avg) / max(avg, 1e-9) > 0.001:
            known = False
    p.update({
        "open_qty": qty, "entry_qty": qty,
        "entry_cost": qty * avg if known else 0.0,
        "entry_avg_price": avg if known else 0.0,
        "cost_basis_known": known, "exit_qty_accum": 0.0,
        "exit_proceeds_accum": 0.0, "exit_cost_basis_accum": 0.0,
        "accounting_version": 2,
        "position_cycle_id": f"{mode}:{ticker}:MIGRATED:{int(time.time()*1000)}",
    })
    log_to_file(f"🧾 [TRADE JOURNAL MIGRATION] {mode}/{ticker} basis_known={known}; old partial exits are not reconstructed")
    return p


def record_trade_journal_fill(
    mode,
    ticker,
    side,
    filled_qty,
    fill_price,
    is_manual=False,
    order_no="",
    order_price=0.0,
    pre_position_qty=0.0,
):
    """
    실제 체결된 BUY/SELL만 저널에 반영한다.

    BUY:
      - 같은 종목의 분할체결을 가중평균으로 하나의 open position으로 합친다.

    SELL:
      - 부분매도는 open position의 누적 청산수량/대금에 반영한다.
      - 전량 청산되면 하나의 completed trade로 확정한다.
      - 손익은 실제 체결 평균가와 실제 진입 평균가로만 계산한다.
    """
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()
    try:
        qty = float(filled_qty or 0)
        price = float(fill_price or 0)
    except Exception:
        return False

    if mode not in ("KOR", "USA") or not ticker or side not in ("BUY", "SELL"):
        return False
    if qty <= 0 or price <= 0:
        return False

    data = _trade_journal_load()
    key = f"{mode}:{ticker}"
    positions = data.setdefault("open_positions", {})
    trades = data.setdefault("trades", [])
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    now_iso = now.isoformat()
    fills = data.setdefault("fill_events", [])
    exits = data.setdefault("realized_events", [])
    event_id = f"{mode}:{ticker}:{side}:{now.strftime('%Y%m%d')}:{str(order_no or '')}" if order_no else f"{mode}:{ticker}:{side}:{time.time_ns()}"
    if any(isinstance(e, dict) and e.get("event_id") == event_id for e in fills):
        log_to_file(f"ℹ️ [TRADE JOURNAL] duplicate fill ignored: {event_id}")
        return False
    fill_event = {"event_id": event_id, "mode": mode, "ticker": ticker, "side": side, "fill_time": now_iso, "filled_qty": qty, "avg_fill_price": price, "gross_amount": qty * price, "currency": "USD" if mode == "USA" else "KRW", "order_no": str(order_no or ""), "is_manual": bool(is_manual), "accounting_version": 2}
    data["fill_events"] = _append_journal(fills, fill_event)

    if side == "BUY":
        p = positions.get(key)
        new_position_transaction = (
            not isinstance(p, dict) or float(p.get("open_qty", 0) or 0) <= 0
        )
        if new_position_transaction:
            ctx = _trade_journal_context_from_live()
            positions[key] = {
                "mode": mode,
                "ticker": ticker,
                "entry_ts": time.time(),
                "entry_time": now_iso,
                "entry_qty": qty,
                "open_qty": qty,
                "entry_cost": qty * price,
                "entry_avg_price": price,
                "entry_source": "MANUAL" if is_manual else "AUTO",
                "entry_order_no": str(order_no or ""),
                "entry_order_price": float(order_price or 0),
                "entry_context": ctx,
                "exit_qty_accum": 0.0,
                "exit_proceeds_accum": 0.0,
                "exit_cost_basis_accum": 0.0,
                "cost_basis_known": True,
                "accounting_version": 2,
                "position_cycle_id": f"{mode}:{ticker}:{int(time.time()*1000)}",
                "daily_buy_counted": True,
                "daily_sell_counted": False,
                "last_update_time": now_iso,
            }
        else:
            p = _normalize_journal_position(p, mode, ticker)
            # Existing open position means this BUY belongs to the same position transaction.
            p.setdefault("daily_buy_counted", True)
            p.setdefault("daily_sell_counted", False)
            old_qty = float(p.get("open_qty", 0) or 0)
            old_cost = float(p.get("entry_cost", 0) or 0)
            new_qty = old_qty + qty
            if not bool(p.get("cost_basis_known", True)):
                old_cost = 0.0
            new_cost = old_cost + qty * price
            p["entry_qty"] = float(p.get("entry_qty", old_qty) or old_qty) + qty
            p["open_qty"] = new_qty
            p["entry_cost"] = new_cost
            p["entry_avg_price"] = new_cost / new_qty if new_qty > 0 and bool(p.get("cost_basis_known", True)) else 0.0
            p["entry_source"] = "MIXED" if str(p.get("entry_source", "")) != ("MANUAL" if is_manual else "AUTO") else p.get("entry_source")
            p["last_update_time"] = now_iso

        _trade_journal_save(data)
        log_to_file(
            f"🧠 [TRADE JOURNAL] BUY 반영 {mode}/{ticker} "
            f"{qty:g}주 @ {price:.4f} | open={float(positions[key].get('open_qty', 0) or 0):g} "
            f"| transaction_count={'1' if new_position_transaction else '0'}"
        )
        return bool(new_position_transaction)

    p = positions.get(key)
    if not isinstance(p, dict) or float(p.get("open_qty", 0) or 0) <= 0:
        # Existing broker holdings may predate the journal. Seed a cost-unknown
        # position so multiple partial SELL fills/retries are still one transaction.
        try:
            _pre_qty = max(0.0, float(pre_position_qty or 0))
        except (TypeError, ValueError, OverflowError):
            _pre_qty = 0.0
        _seed_qty = max(qty, _pre_qty)
        p = {
            "mode": mode,
            "ticker": ticker,
            "entry_ts": time.time(),
            "entry_time": "",
            "entry_qty": _seed_qty,
            "open_qty": _seed_qty,
            "entry_cost": 0.0,
            "entry_avg_price": 0.0,
            "entry_source": "UNTRACKED",
            "entry_order_no": "",
            "entry_order_price": 0.0,
            "entry_context": {},
            "exit_qty_accum": 0.0,
            "exit_proceeds_accum": 0.0,
            "exit_cost_basis_accum": 0.0,
            "cost_basis_known": False,
            "accounting_version": 2,
            "position_cycle_id": f"{mode}:{ticker}:UNTRACKED:{int(time.time()*1000)}",
            "daily_buy_counted": True,
            "daily_sell_counted": False,
            "last_update_time": now_iso,
        }
        positions[key] = p
        log_to_file(
            f"⚠️ [TRADE JOURNAL] {mode}/{ticker} 진입 저널 없는 보유분 "
            f"{_seed_qty:g}주를 원가 미확인 포지션으로 추적 시작"
        )

    p = _normalize_journal_position(p, mode, ticker)
    p.setdefault("daily_buy_counted", True)
    p.setdefault("daily_sell_counted", False)
    new_sell_transaction = not bool(p.get("daily_sell_counted", False))
    p["daily_sell_counted"] = True
    open_qty = float(p.get("open_qty", 0) or 0)
    sell_qty = min(qty, open_qty)
    if sell_qty <= 0:
        return False
    known = bool(p.get("cost_basis_known", True))
    old_cost = max(0.0, float(p.get("entry_cost", 0) or 0))
    avg_cost = old_cost / open_qty if known and old_cost > 0 and open_qty > 0 else 0.0
    if avg_cost <= 0:
        known = False
    basis = sell_qty * avg_cost if known else None
    proceeds = sell_qty * price
    p["exit_cost_basis_accum"] = float(p.get("exit_cost_basis_accum", 0) or 0) + (basis or 0.0)
    data["realized_events"] = _append_journal(exits, {"event_id": event_id + ":SELL", "mode": mode, "ticker": ticker, "exit_time": now_iso, "exit_qty": sell_qty, "exit_avg_price": price, "exit_proceeds": proceeds, "entry_cost_basis": basis, "realized_pnl_amount": proceeds-basis if basis is not None else None, "realized_return_pct": ((proceeds-basis)/basis*100.0) if basis is not None and basis > 0 else None, "basis_known": known, "order_no": str(order_no or ""), "accounting_version": 2})
    if qty > sell_qty + 1e-8:
        data["realized_events"] = _append_journal(data["realized_events"], {
            "event_id": event_id + ":EXCESS", "mode": mode, "ticker": ticker,
            "exit_time": now_iso, "exit_qty": qty - sell_qty, "exit_avg_price": price,
            "exit_proceeds": (qty - sell_qty) * price, "entry_cost_basis": None,
            "realized_pnl_amount": None, "realized_return_pct": None,
            "basis_known": False, "order_no": str(order_no or ""),
            "note": "SELL_QTY_EXCEEDS_JOURNALED_POSITION", "accounting_version": 2,
        })
    p["exit_qty_accum"] = float(p.get("exit_qty_accum", 0) or 0) + sell_qty
    p["exit_proceeds_accum"] = (
        float(p.get("exit_proceeds_accum", 0) or 0) + sell_qty * price
    )
    p["open_qty"] = max(0.0, open_qty - sell_qty)
    if known and basis is not None:
        p["entry_cost"] = max(0.0, old_cost - basis)
        p["cost_basis_known"] = True
    else:
        p["entry_cost"] = 0.0
        p["entry_avg_price"] = 0.0
        p["cost_basis_known"] = False
    p["entry_avg_price"] = float(p.get("entry_cost", 0) or 0) / p["open_qty"] if p["open_qty"] > 1e-8 and p.get("cost_basis_known") else 0.0
    p["last_exit_time"] = now_iso
    p["last_exit_source"] = "MANUAL" if is_manual else "AUTO"
    p["last_exit_order_no"] = str(order_no or "")
    p["last_update_time"] = now_iso

    if p["open_qty"] > 1e-8:
        positions[key] = p
        _trade_journal_save(data)
        log_to_file(
            f"🧠 [TRADE JOURNAL] SELL 부분청산 반영 {mode}/{ticker} "
            f"{sell_qty:g}주 @ {price:.4f} | 잔여={p['open_qty']:g} "
            f"| transaction_count={'1' if new_sell_transaction else '0'}"
        )
        return bool(new_sell_transaction)

    exit_qty = float(p.get("exit_qty_accum", 0) or 0)
    exit_proceeds = float(p.get("exit_proceeds_accum", 0) or 0)
    total_basis = float(p.get("exit_cost_basis_accum", 0) or 0)
    entry_avg = total_basis / exit_qty if p.get("cost_basis_known") and total_basis > 0 and exit_qty > 0 else 0.0
    exit_avg = exit_proceeds / exit_qty if exit_qty > 0 else 0.0
    realized_pnl_pct = ((exit_proceeds - total_basis) / total_basis * 100.0) if p.get("cost_basis_known") and total_basis > 0 else None

    trade = {
        "id": f"{mode}-{ticker}-{int(float(p.get('entry_ts', time.time())))}",
        "mode": mode,
        "ticker": ticker,
        "entry_time": p.get("entry_time", ""),
        "entry_qty": float(p.get("entry_qty", 0) or 0),
        "entry_avg_price": entry_avg,
        "entry_cost": total_basis if realized_pnl_pct is not None else None,
        "exit_proceeds": float(exit_proceeds),
        "realized_pnl_amount": float(exit_proceeds - total_basis) if realized_pnl_pct is not None else None,
        "accounting_version": 2,
        "entry_source": p.get("entry_source", ""),
        "entry_order_no": p.get("entry_order_no", ""),
        "entry_context": p.get("entry_context", {}),
        "exit_time": now_iso,
        "exit_qty": exit_qty,
        "exit_avg_price": exit_avg,
        "exit_source": p.get("last_exit_source", ""),
        "exit_order_no": p.get("last_exit_order_no", ""),
        "realized_pnl_pct": realized_pnl_pct,
        "result": (
            "WIN" if realized_pnl_pct is not None and realized_pnl_pct > 0
            else "LOSS" if realized_pnl_pct is not None and realized_pnl_pct < 0
            else "FLAT" if realized_pnl_pct is not None
            else "PNL_UNAVAILABLE"
        ),
    }

    trades.append(trade)
    if len(trades) > TRADE_JOURNAL_MAX_TRADES:
        del trades[:-TRADE_JOURNAL_MAX_TRADES]
    positions.pop(key, None)
    _trade_journal_save(data)

    pnl_text = (
        f"{realized_pnl_pct:+.2f}%"
        if realized_pnl_pct is not None
        else "N/A"
    )
    log_to_file(
        f"✅ [TRADE JOURNAL] {mode}/{ticker} 거래완료 "
        f"진입={entry_avg:.4f} → 청산={exit_avg:.4f} | PNL={pnl_text} "
        f"| transaction_count={'1' if new_sell_transaction else '0'}"
    )
    return bool(new_sell_transaction)



def _trade_currency_amount(mode, amount):
    """실제 체결 금액 표시: USA는 USD, KOR는 KRW."""
    try:
        value = float(amount or 0)
    except (TypeError, ValueError):
        value = 0.0
    if str(mode or "").upper().strip() == "USA":
        return "$" + f"{value:,.2f}"
    return "₩" + f"{value:,.0f}"


def _trade_exit_session_date(trade, mode):
    """체결 시각(KST 저장)을 각 시장의 거래일로 변환한다."""
    try:
        raw = str((trade or {}).get("exit_time") or "").strip()
        if not raw:
            return ""
        exit_dt = datetime.fromisoformat(raw)
        if exit_dt.tzinfo is None:
            exit_dt = exit_dt.replace(tzinfo=ZoneInfo("Asia/Seoul"))
        market_tz = ZoneInfo(
            "America/New_York"
            if str(mode or "").upper().strip() == "USA"
            else "Asia/Seoul"
        )
        return exit_dt.astimezone(market_tz).date().isoformat()
    except Exception:
        return ""


def get_daily_realized_return_summary(mode):
    """Aggregate actual sell fills and allocated buy cost for the market trading day."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return None
    tz = ZoneInfo("America/New_York") if mode == "USA" else ZoneInfo("Asia/Seoul")
    today = datetime.now(ZoneInfo("Asia/Seoul")).astimezone(tz).date().isoformat()
    data = _trade_journal_load()
    cost = proceeds = pnl = 0.0
    known_count = unknown_count = 0
    for ev in data.get("realized_events", []):
        if not isinstance(ev, dict) or str(ev.get("mode") or "").upper() != mode or _trade_exit_session_date(ev, mode) != today:
            continue
        if not ev.get("basis_known"):
            unknown_count += 1
            continue
        try:
            b, x = float(ev.get("entry_cost_basis") or 0), float(ev.get("exit_proceeds") or 0)
        except (TypeError, ValueError):
            unknown_count += 1
            continue
        if b <= 0 or x <= 0:
            unknown_count += 1
            continue
        cost += b
        proceeds += x
        pnl += x - b
        known_count += 1
    if not known_count and not unknown_count:
        return None
    return {"mode": mode, "trading_date": today, "known_exits": known_count, "unknown_exits": unknown_count,
            "buy_cost": cost, "liquidation_amount": proceeds, "realized_pnl": pnl,
            "realized_return_pct": pnl / cost * 100.0 if cost > 0 else None}


def format_daily_realized_return_summary(mode):
    summary = get_daily_realized_return_summary(mode)
    if not summary:
        return ""
    pct = summary["realized_return_pct"]
    pct_text = f"{pct:+.2f}%" if pct is not None else "계산 불가 (매수 원가 확인 불가)"
    lines = [
        f"📊 [당일 누적 실현수익률] {summary['mode']} | 거래일 {summary['trading_date']}",
        f"• 원가 확인 청산 체결: {summary['known_exits']}건",
        f"• 청산분 매수원가 합계: {_trade_currency_amount(mode, summary['buy_cost'])}",
        f"• 원가 확인된 청산대금 합계: {_trade_currency_amount(mode, summary['liquidation_amount'])}",
        f"• 실현손익: {_trade_currency_amount(mode, summary['realized_pnl']) if summary['known_exits'] else '계산 불가'}",
        f"• 당일 누적 실현수익률: {pct_text}",
    ]
    if summary["unknown_exits"]:
        lines.append(f"⚠️ 원가 확인이 안 되는 청산 {summary['unknown_exits']}건은 수익률 합계에서 제외했습니다.")
    lines.append("※ 실제 체결가 기준(슬리피지 포함), 수수료·세금 제외. 미청산 수량 평가손익과 보완 전 과거 청산은 제외합니다.")
    return "\n".join(lines)




def _kor_observation_virtual_initial_capital():
    """Configured starting amount for virtual-only KOR observation results."""
    try:
        return max(1.0, float(LIVE_CONFIG.get("OBSERVATION_VIRTUAL_INITIAL_CAPITAL_KRW", 1000000.0) or 1000000.0))
    except (TypeError, ValueError):
        return 1000000.0


def _kor_observation_virtual_new_day(trade_date=None):
    trade_date = str(trade_date or datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat())
    capital = _kor_observation_virtual_initial_capital()
    return {
        "version": 1,
        "trade_date": trade_date,
        "initial_capital": capital,
        "equity": capital,
        "open_position": None,
        "trades": [],
        "updated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
        "pricing_method": "KIS_KOR_ETF_REFERENCE_PRICE",
    }


def _kor_observation_virtual_load(create=False):
    """Load today's virtual KOR portfolio; never read/write the actual trade journal."""
    today = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
    try:
        if not os.path.exists(OBSERVATION_TRADE_JOURNAL_PATH):
            return _kor_observation_virtual_new_day(today) if create else None
        with open(OBSERVATION_TRADE_JOURNAL_PATH, "r", encoding="utf-8") as f:
            state = json.load(f)
        if not isinstance(state, dict) or str(state.get("trade_date") or "") != today:
            return _kor_observation_virtual_new_day(today) if create else None
        state.setdefault("initial_capital", _kor_observation_virtual_initial_capital())
        state.setdefault("equity", state["initial_capital"])
        state.setdefault("open_position", None)
        state.setdefault("trades", [])
        if not isinstance(state.get("trades"), list):
            state["trades"] = []
        return state
    except Exception as e:
        log_to_file(f"⚠️ [KOR OBS VIRTUAL] 장부 읽기 실패: {type(e).__name__}: {e}")
        return _kor_observation_virtual_new_day(today) if create else None


def _kor_observation_virtual_save(state):
    try:
        os.makedirs(os.path.dirname(OBSERVATION_TRADE_JOURNAL_PATH), exist_ok=True)
        state["updated_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat()
        temp_path = OBSERVATION_TRADE_JOURNAL_PATH + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(temp_path, OBSERVATION_TRADE_JOURNAL_PATH)
        return True
    except Exception as e:
        log_to_file(f"⚠️ [KOR OBS VIRTUAL] 장부 저장 실패: {type(e).__name__}: {e}")
        return False


def _kor_observation_virtual_close_position(state, exit_price, exit_time=None, reason="SIGNAL_SWITCH"):
    """Close the current paper position at a quoted price and compound its proceeds."""
    if not isinstance(state, dict):
        return False
    position = state.get("open_position")
    if not isinstance(position, dict):
        return True
    try:
        price = float(exit_price or 0.0)
        qty = float(position.get("quantity", 0.0) or 0.0)
        basis = float(position.get("entry_cost", 0.0) or 0.0)
    except (TypeError, ValueError):
        return False
    if price <= 0 or qty <= 0 or basis <= 0:
        return False
    proceeds = qty * price
    pnl = proceeds - basis
    trade = {
        "trade_date": str(state.get("trade_date") or ""),
        "ticker": str(position.get("ticker") or ""),
        "direction": str(position.get("direction") or ""),
        "entry_time": str(position.get("entry_time") or ""),
        "entry_price": float(position.get("entry_price") or 0.0),
        "quantity": qty,
        "buy_cost": basis,
        "exit_time": str(exit_time or datetime.now(ZoneInfo("Asia/Seoul")).isoformat()),
        "exit_price": price,
        "sale_proceeds": proceeds,
        "realized_pnl": pnl,
        "realized_return_pct": pnl / basis * 100.0,
        "exit_reason": str(reason or "SIGNAL_SWITCH"),
    }
    trades = state.setdefault("trades", [])
    trades.append(trade)
    if len(trades) > 500:
        del trades[:-500]
    state["equity"] = proceeds
    state["open_position"] = None
    log_to_file(
        f"🧪 [KOR OBS VIRTUAL CLOSE] {trade['ticker']} "
        f"{trade['entry_price']:.2f}→{price:.2f} "
        f"| buy={basis:.2f} sell={proceeds:.2f} pnl={pnl:+.2f} "
        f"| reason={reason}"
    )
    return True


def record_kor_observation_virtual_signal(
    direction, prices, entry_allowed=True, signal_time=None
):
    """
    Virtual trading for KOR observation mode only.
    Switch: close the previous selected ETF at its current quoted price; then,
    when Entry Filter allows, re-invest the entire virtual equity in the new ETF.
    Fractional units are used only for normalized paper calculations.
    """
    direction = str(direction or "").upper().strip()
    if direction not in ("BULLISH", "BEARISH") or not isinstance(prices, dict):
        return False
    now = _as_kst_datetime()
    if not ("0900" <= now.strftime("%H%M") < "1530"):
        return False
    ticker = str(KOR_LEV if direction == "BULLISH" else KOR_INV).upper().strip()
    try:
        target_price = float(prices.get(ticker) or 0.0)
    except (TypeError, ValueError):
        target_price = 0.0
    state = _kor_observation_virtual_load(create=False)
    position = state.get("open_position") if isinstance(state, dict) else None

    # A repeated same-direction alert is informational, not a new paper purchase.
    if isinstance(position, dict) and str(position.get("ticker") or "").upper() == ticker:
        return True

    # A reverse signal closes the old ETF even when Entry Filter blocks the new entry.
    if isinstance(position, dict):
        try:
            old_ticker = str(position.get("ticker") or "").upper().strip()
            old_price = float(prices.get(old_ticker) or 0.0)
        except (TypeError, ValueError):
            old_price = 0.0
        if old_price <= 0:
            log_to_file(
                f"⚠️ [KOR OBS VIRTUAL] 반대신호 가상청산 보류 "
                f"| old={position.get('ticker')} price_unavailable | new={ticker}"
            )
            return False
        if not _kor_observation_virtual_close_position(
            state, old_price, signal_time or now.isoformat(), "SIGNAL_SWITCH"
        ):
            return False
        _kor_observation_virtual_save(state)
        position = None

    if not bool(entry_allowed):
        log_to_file(
            f"⏸️ [KOR OBS VIRTUAL] 신규 가상진입 대기 "
            f"| direction={direction} | ENTRY_FILTER=WAIT"
        )
        if isinstance(state, dict):
            _kor_observation_virtual_save(state)
        return True

    if target_price <= 0:
        log_to_file(
            f"⚠️ [KOR OBS VIRTUAL] 가상진입 기준가 없음 "
            f"| direction={direction} ticker={ticker}"
        )
        return False

    if not isinstance(state, dict):
        state = _kor_observation_virtual_new_day(now.date().isoformat())
    equity = float(state.get("equity", state.get("initial_capital", 1000000.0)) or 0.0)
    if equity <= 0:
        log_to_file(f"⚠️ [KOR OBS VIRTUAL] 가상자본이 0 이하라 진입하지 않음 | equity={equity}")
        return False
    qty = equity / target_price
    state["open_position"] = {
        "ticker": ticker,
        "direction": direction,
        "entry_time": str(signal_time or now.isoformat()),
        "entry_price": target_price,
        "quantity": qty,
        "entry_cost": equity,
    }
    _kor_observation_virtual_save(state)
    log_to_file(
        f"🧪 [KOR OBS VIRTUAL BUY] {ticker} direction={direction} "
        f"price={target_price:.2f} qty={qty:.6f} amount={equity:.2f} "
        f"| entry_filter=ALLOW"
    )
    return True


def format_kor_observation_virtual_daily_summary(close_open_position=True):
    """Close today's virtual position at a live ETF quote and aggregate the day's paper trades."""
    state = _kor_observation_virtual_load(create=False)
    today = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
    if not isinstance(state, dict):
        return (
            f"📊 [당일 가상매매 집계] KOR | 거래일 {today}\n"
            "• 가상 매매 내역: 없음\n"
            "• 당일 누적 수익률: 계산할 가상 매매가 없습니다."
        )

    pending_close = False
    position = state.get("open_position")
    if close_open_position and isinstance(position, dict):
        ticker = str(position.get("ticker") or "").upper().strip()
        close_price = 0.0
        try:
            close_price = float(fetch_current_price(ticker, mode="KOR") or 0.0)
        except Exception as e:
            log_to_file(f"⚠️ [KOR OBS VIRTUAL] 장마감 기준가 조회 실패 {ticker}: {e}")
        if close_price > 0 and _kor_observation_virtual_close_position(
            state, close_price, datetime.now(ZoneInfo("Asia/Seoul")).isoformat(), "MARKET_CLOSE"
        ):
            _kor_observation_virtual_save(state)
        else:
            pending_close = True
            log_to_file(
                f"⚠️ [KOR OBS VIRTUAL] 장마감 가상청산 기준가를 못 가져옴 "
                f"| ticker={ticker} price={close_price}"
            )

    trades = [t for t in (state.get("trades") or []) if isinstance(t, dict)]
    buy_cost = sum(max(0.0, float(t.get("buy_cost", 0) or 0)) for t in trades)
    sale_proceeds = sum(max(0.0, float(t.get("sale_proceeds", 0) or 0)) for t in trades)
    pnl = sum(float(t.get("realized_pnl", 0) or 0) for t in trades)
    trade_count = len(trades)
    pct = pnl / buy_cost * 100.0 if buy_cost > 0 else None
    pct_text = f"{pct:+.2f}%" if pct is not None else "계산 불가 (가상 청산 기록 없음)"
    lines = [
        f"📊 [당일 가상매매 집계] KOR | 거래일 {today}",
        f"• 가상 청산 거래 수: {trade_count}건",
        f"• 총 가상 매수원가: {_trade_currency_amount('KOR', buy_cost)}",
        f"• 총 가상 청산대금: {_trade_currency_amount('KOR', sale_proceeds)}",
        f"• 당일 누적 가상손익: {_trade_currency_amount('KOR', pnl)}",
        f"• 당일 누적 수익률: {pct_text}",
    ]
    if pending_close:
        lines.append(
            "⚠️ 장마감 기준가를 조회하지 못해 마지막 가상 포지션은 손익 집계에서 제외했습니다."
        )
    lines.append(
        f"※ 관망모드 가상계산 · 시작 가상자본 {_trade_currency_amount('KOR', state.get('initial_capital', 0))} "
        "· ETF 기준가 기준(실제 체결 아님) · 분할주수 허용 · 수수료/세금 미반영"
    )
    return "\n".join(lines)





def _usa_observation_virtual_initial_capital():
    """Configured starting capital for the USA observation-mode paper portfolio."""
    try:
        return max(
            1.0,
            float(LIVE_CONFIG.get("USA_OBSERVATION_VIRTUAL_INITIAL_CAPITAL_USD", 10000.0) or 10000.0),
        )
    except (TypeError, ValueError):
        return 10000.0


def _usa_observation_virtual_slippage_pct():
    """Per-side assumed slippage percentage applied to virtual buy/sell reference prices."""
    raw = LIVE_CONFIG.get("USA_OBSERVATION_VIRTUAL_SLIPPAGE_PCT", 0.05)
    try:
        return max(0.0, float(0.05 if raw is None else raw))
    except (TypeError, ValueError):
        return 0.05


def _usa_observation_virtual_new_day(trade_date=None):
    now_kst = _as_kst_datetime()
    now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
    trade_date = str(trade_date or now_ny.date().isoformat())
    capital = _usa_observation_virtual_initial_capital()
    return {
        "version": 1,
        "trade_date": trade_date,
        "initial_capital": capital,
        "equity": capital,
        "open_position": None,
        "trades": [],
        "updated_at": now_kst.isoformat(),
        "pricing_method": "KIS_USA_ETF_REFERENCE_PRICE_WITH_ASSUMED_SLIPPAGE",
        "slippage_pct_per_side": _usa_observation_virtual_slippage_pct(),
    }


def _usa_observation_virtual_load(create=False):
    """Load the persistent USA paper portfolio for the current New York trading date."""
    now_kst = _as_kst_datetime()
    today = now_kst.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    try:
        if not os.path.exists(USA_OBSERVATION_TRADE_JOURNAL_PATH):
            return _usa_observation_virtual_new_day(today) if create else None
        with open(USA_OBSERVATION_TRADE_JOURNAL_PATH, "r", encoding="utf-8") as f:
            state = json.load(f)
        if not isinstance(state, dict) or str(state.get("trade_date") or "") != today:
            return _usa_observation_virtual_new_day(today) if create else None
        state.setdefault("initial_capital", _usa_observation_virtual_initial_capital())
        state.setdefault("equity", state["initial_capital"])
        state.setdefault("open_position", None)
        state.setdefault("trades", [])
        state.setdefault("slippage_pct_per_side", _usa_observation_virtual_slippage_pct())
        if not isinstance(state.get("trades"), list):
            state["trades"] = []
        return state
    except Exception as e:
        log_to_file(f"⚠️ [USA OBS VIRTUAL] 장부 읽기 실패: {type(e).__name__}: {e}")
        return _usa_observation_virtual_new_day(today) if create else None


def _usa_observation_virtual_save(state):
    try:
        os.makedirs(os.path.dirname(USA_OBSERVATION_TRADE_JOURNAL_PATH), exist_ok=True)
        state["updated_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat()
        temp_path = USA_OBSERVATION_TRADE_JOURNAL_PATH + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(temp_path, USA_OBSERVATION_TRADE_JOURNAL_PATH)
        return True
    except Exception as e:
        log_to_file(f"⚠️ [USA OBS VIRTUAL] 장부 저장 실패: {type(e).__name__}: {e}")
        return False


def _usa_observation_virtual_close_position(
    state, reference_exit_price, exit_time=None, reason="SIGNAL_SWITCH"
):
    """Close the virtual ETF position using reference price less assumed sell-side slippage."""
    if not isinstance(state, dict):
        return False
    position = state.get("open_position")
    if not isinstance(position, dict):
        return True
    try:
        ref_price = float(reference_exit_price or 0.0)
        qty = float(position.get("quantity", 0.0) or 0.0)
        basis = float(position.get("entry_cost", 0.0) or 0.0)
        slip_pct = max(0.0, float(state.get("slippage_pct_per_side", 0.05) or 0.0))
    except (TypeError, ValueError):
        return False
    if ref_price <= 0 or qty <= 0 or basis <= 0:
        return False
    exit_price = ref_price * (1.0 - slip_pct / 100.0)
    proceeds = qty * exit_price
    pnl = proceeds - basis
    trade = {
        "trade_date": str(state.get("trade_date") or ""),
        "ticker": str(position.get("ticker") or ""),
        "direction": str(position.get("direction") or ""),
        "entry_time": str(position.get("entry_time") or ""),
        "reference_entry_price": float(position.get("reference_entry_price") or position.get("entry_price") or 0.0),
        "entry_price": float(position.get("entry_price") or 0.0),
        "quantity": qty,
        "buy_cost": basis,
        "exit_time": str(exit_time or datetime.now(ZoneInfo("Asia/Seoul")).isoformat()),
        "reference_exit_price": ref_price,
        "exit_price": exit_price,
        "sale_proceeds": proceeds,
        "realized_pnl": pnl,
        "realized_return_pct": pnl / basis * 100.0,
        "exit_reason": str(reason or "SIGNAL_SWITCH"),
        "slippage_pct_per_side": slip_pct,
    }
    trades = state.setdefault("trades", [])
    trades.append(trade)
    if len(trades) > 1000:
        del trades[:-1000]
    state["equity"] = proceeds
    state["open_position"] = None
    log_to_file(
        f"🧪 [USA OBS VIRTUAL CLOSE] {trade['ticker']} "
        f"{trade['reference_entry_price']:.4f}→{ref_price:.4f} "
        f"| simulated_sell={exit_price:.4f} buy={basis:.2f} sell={proceeds:.2f} "
        f"pnl={pnl:+.2f} | reason={reason} slippage={slip_pct:.3f}%/side"
    )
    return True


def record_usa_observation_virtual_signal(
    direction, prices=None, entry_allowed=True, signal_time=None
):
    """
    Simulate USA signal switches while AUTO is OFF.
    One directional signal opens one virtual ETF position; repeated same-direction
    decisions do not add to it. Reversals close the old ETF first, then open the
    opposite ETF only if entry filters and USA risk gates permit it.
    """
    direction = str(direction or "").upper().strip()
    if direction not in ("BULLISH", "BEARISH"):
        return False
    prices = prices if isinstance(prices, dict) else {}
    now_kst = _as_kst_datetime()
    now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
    if get_usa_session(now_kst) != "REGULAR":
        return False

    ticker = str(USA_LEV if direction == "BULLISH" else USA_INV).upper().strip()
    state = _usa_observation_virtual_load(create=True)
    position = state.get("open_position") if isinstance(state, dict) else None

    # Same position: no duplicate virtual buy and no repeated quote/API request.
    if isinstance(position, dict) and str(position.get("ticker") or "").upper() == ticker:
        return True

    # Reversal: close the old ETF at its own price, even if the new entry is blocked.
    if isinstance(position, dict):
        old_ticker = str(position.get("ticker") or "").upper().strip()
        try:
            old_reference_price = float(prices.get(old_ticker) or 0.0)
        except (TypeError, ValueError):
            old_reference_price = 0.0
        if old_reference_price <= 0:
            try:
                old_reference_price = float(fetch_current_price(old_ticker, mode="USA") or 0.0)
            except Exception as e:
                log_to_file(
                    f"⚠️ [USA OBS VIRTUAL] 반대신호 가상청산 가격 조회 실패 "
                    f"| ticker={old_ticker} | {type(e).__name__}: {e}"
                )
                old_reference_price = 0.0
        if old_reference_price <= 0:
            log_to_file(
                f"⚠️ [USA OBS VIRTUAL] 반대신호 가상청산 보류 "
                f"| old={old_ticker} price_unavailable | new={ticker}"
            )
            return False
        if not _usa_observation_virtual_close_position(
            state,
            old_reference_price,
            signal_time or now_ny.isoformat(),
            "SIGNAL_SWITCH",
        ):
            return False
        _usa_observation_virtual_save(state)
        position = None

    # Apply the same strategy entry gates used for live entries. Exits above remain allowed.
    if not bool(entry_allowed):
        return True

    if now_kst >= _usa_regular_session_bounds_kst(now_kst)[1] - timedelta(minutes=10):
        log_event_keepalive(
            "USA_OBS_VIRTUAL_CLOSE_GUARD",
            f"⏸️ [USA OBS VIRTUAL] 마감 가드로 신규 가상진입 금지 | direction={direction} "
            f"| NY={now_ny.strftime('%H:%M')}",
            interval_sec=60,
        )
        return True

    try:
        target_reference_price = float(prices.get(ticker) or 0.0)
    except (TypeError, ValueError):
        target_reference_price = 0.0
    if target_reference_price <= 0:
        try:
            target_reference_price = float(fetch_current_price(ticker, mode="USA") or 0.0)
        except Exception as e:
            log_to_file(
                f"⚠️ [USA OBS VIRTUAL] 가상진입 가격 조회 실패 "
                f"| ticker={ticker} | {type(e).__name__}: {e}"
            )
            target_reference_price = 0.0
    if target_reference_price <= 0:
        log_to_file(
            f"⚠️ [USA OBS VIRTUAL] 가상진입 기준가 없음 "
            f"| direction={direction} ticker={ticker}"
        )
        return False

    equity = float(state.get("equity", state.get("initial_capital", 10000.0)) or 0.0)
    if equity <= 0:
        log_to_file(f"⚠️ [USA OBS VIRTUAL] 가상자본이 0 이하라 진입하지 않음 | equity={equity}")
        return False

    slip_pct = max(0.0, float(state.get("slippage_pct_per_side", 0.05) or 0.0))
    entry_price = target_reference_price * (1.0 + slip_pct / 100.0)
    qty = equity / entry_price
    state["open_position"] = {
        "ticker": ticker,
        "direction": direction,
        "entry_time": str(signal_time or datetime.now(ZoneInfo("Asia/Seoul")).isoformat()),
        "reference_entry_price": target_reference_price,
        "entry_price": entry_price,
        "quantity": qty,
        "entry_cost": equity,
        "slippage_pct_per_side": slip_pct,
    }
    _usa_observation_virtual_save(state)
    log_to_file(
        f"🧪 [USA OBS VIRTUAL BUY] {ticker} direction={direction} "
        f"reference={target_reference_price:.4f} simulated_buy={entry_price:.4f} "
        f"qty={qty:.6f} amount={equity:.2f} | entry_filter=ALLOW "
        f"slippage={slip_pct:.3f}%/side"
    )
    return True


def format_usa_observation_virtual_daily_summary(close_open_position=True):
    """Close any open USA paper position at the regular-session close and report the day's simulated P&L."""
    now_kst = _as_kst_datetime()
    today = now_kst.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    state = _usa_observation_virtual_load(create=False)
    if not isinstance(state, dict):
        state = _usa_observation_virtual_new_day(today)

    pending_close = False
    position = state.get("open_position")
    if close_open_position and isinstance(position, dict):
        ticker = str(position.get("ticker") or "").upper().strip()
        close_reference_price = 0.0
        try:
            close_reference_price = float(fetch_current_price(ticker, mode="USA") or 0.0)
        except Exception as e:
            log_to_file(f"⚠️ [USA OBS VIRTUAL] 장마감 기준가 조회 실패 {ticker}: {e}")
        if close_reference_price > 0 and _usa_observation_virtual_close_position(
            state,
            close_reference_price,
            datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
            "REGULAR_MARKET_CLOSE",
        ):
            _usa_observation_virtual_save(state)
        else:
            pending_close = True
            log_to_file(
                f"⚠️ [USA OBS VIRTUAL] 장마감 가상청산 기준가를 못 가져옴 "
                f"| ticker={ticker} price={close_reference_price}"
            )

    trades = [t for t in (state.get("trades") or []) if isinstance(t, dict)]
    buy_cost = sum(max(0.0, float(t.get("buy_cost", 0) or 0)) for t in trades)
    sale_proceeds = sum(max(0.0, float(t.get("sale_proceeds", 0) or 0)) for t in trades)
    pnl = sum(float(t.get("realized_pnl", 0) or 0) for t in trades)
    trade_count = len(trades)
    initial_capital = float(state.get("initial_capital", _usa_observation_virtual_initial_capital()) or 0.0)
    pct = pnl / initial_capital * 100.0 if initial_capital > 0 else None
    pct_text = f"{pct:+.2f}%" if pct is not None else "계산 불가"
    final_equity_text = (
        "평가 불가 (장마감 가상청산 기준가 조회 실패)"
        if pending_close
        else _trade_currency_amount("USA", initial_capital + pnl)
    )
    lines = [
        f"📊 [당일 가상매매 집계] USA | 거래일 {today}",
        f"• 가상 청산 거래 수: {trade_count}건",
        f"• 시작 가상자본: {_trade_currency_amount('USA', initial_capital)}",
        f"• 총 가상 매수원가: {_trade_currency_amount('USA', buy_cost)}",
        f"• 총 가상 청산대금: {_trade_currency_amount('USA', sale_proceeds)}",
        f"• 당일 누적 가상손익: {_trade_currency_amount('USA', pnl)}",
        f"• 당일 누적 가상수익률: {pct_text}",
        f"• 종료 가상자본(실현 기준): {final_equity_text}",
    ]
    if pending_close:
        lines.append("⚠️ 열린 가상 포지션은 기준가 조회 실패로 최종 수익률에 반영되지 않았습니다.")
    if trade_count == 0 and not isinstance(state.get("open_position"), dict):
        lines.append("• 기록된 가상 진입/청산 없음 — 이번 거래일은 통계가 0건입니다.")
    lines.append(
        f"※ AUTO OFF 관망모드 가상매매 · 매수/매도 각각 슬리피지 {float(state.get('slippage_pct_per_side', 0.05) or 0.0):.3f}% 가정 "
        "· 분할주수 허용 · 수수료/세금 미반영 · 실제 체결/계좌손익과 별도"
    )
    return "\n".join(lines)


def reset_daily_variables(mode=None):
    """Reset daily risk and whipsaw state for one market or both markets."""
    global TODAY_TRADE_COUNT, TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT
    global TODAY_NET_RETURN, TRADING_SHUTDOWN_TODAY, CONSECUTIVE_LOSS_COUNT
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_DICT, TODAY_CUMULATIVE_LOSS_PCT

    target_mode = str(mode or "").upper().strip()
    active_mode = str(
        LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE
    ).upper().strip()
    if target_mode and target_mode not in ("KOR", "USA"):
        log_to_file("⚠️ [DAILY RESET] 잘못된 시장 무시 | mode=" + target_mode)
        return False
    if target_mode and target_mode != active_mode:
        log_to_file(
            "🛡️ [DAILY RESET ISOLATION] " + target_mode
            + " 초기화 요청을 건너뜀 | 활성시장=" + active_mode
            + " | 활성시장 위험 상태 보존"
        )
        return False

    reset_modes = (target_mode,) if target_mode else ("KOR", "USA")
    with STATE_LOCK:
        TODAY_TRADE_COUNT = 0
        TODAY_LOSS_COUNT = 0
        TODAY_TOTAL_LOSS_COUNT = 0
        TODAY_NET_RETURN = 0.0
        TRADING_SHUTDOWN_TODAY = False
        CONSECUTIVE_LOSS_COUNT = 0
        STOP_LOSS_IN_PROGRESS = False
        STOP_LOSS_COOLDOWN_DICT = {}
        TODAY_CUMULATIVE_LOSS_PCT = 0.0
        for _mode in reset_modes:
            REENTRY_WAIT_STATE[_mode] = {
                "active": False, "blocked_direction": "", "ticker": "", "reason": ""
            }

        whipsaw_states = LIVE_CONFIG.get("_EMA520_WHIPSAW_GUARD_STATE") or {}
        if not isinstance(whipsaw_states, dict):
            whipsaw_states = {}
        else:
            whipsaw_states = dict(whipsaw_states)
        for _mode in reset_modes:
            whipsaw_states.pop(_mode, None)
        LIVE_CONFIG["_EMA520_WHIPSAW_GUARD_STATE"] = whipsaw_states

        pending_map = LIVE_CONFIG.get("EMA520_WHIPSAW_LIQUIDATION_PENDING") or {}
        if not isinstance(pending_map, dict):
            pending_map = {}
        pending_remains = bool(pending_map)
        LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK"] = pending_remains
        if pending_remains:
            LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK_REASON"] = "EMA520_WHIPSAW_LIQUIDATION_PENDING"
        else:
            LIVE_CONFIG.pop("EMA520_WHIPSAW_BUY_BLOCK_REASON", None)

    suffix = " | market=" + (target_mode or "ALL")
    log_to_all(
        COL_SUMM,
        "🔄 [SYSTEM] 일일 매매 누적 데이터·리스크·EMA 휩소 카운터/중단 상태 초기화"
        + suffix
    )
    return True


def arm_reentry_wait(mode: str, blocked_direction: str, ticker: str = "", reason: str = "SELL"):
    """전량 매도 후 동일 방향 자동 재진입을 잠근다."""
    mode = str(mode or "").upper().strip()
    direction = _ai_norm_direction(blocked_direction)
    if mode not in ("KOR", "USA") or direction not in ("BULLISH", "BEARISH"):
        return
    REENTRY_WAIT_STATE[mode] = {
        "active": True,
        "blocked_direction": direction,
        "ticker": str(ticker or "").upper().strip(),
        "reason": str(reason or "SELL"),
    }
    log_to_file(
        f"🛡️ [REENTRY WAIT] {mode} 매도 후 동일 방향 재진입 잠금 "
        f"| blocked={direction} | ticker={ticker or '-'} | reason={reason}"
    )


def clear_reentry_wait(mode: str, reason: str = "NEW_SIGNAL"):
    """새로운 반대방향 확정 신호가 나오면 재진입 잠금을 해제한다."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return
    if not (REENTRY_WAIT_STATE.get(mode) or {}).get("active"):
        return
    REENTRY_WAIT_STATE[mode] = {
        "active": False, "blocked_direction": "", "ticker": "", "reason": ""
    }
    log_to_file(
        f"🔓 [REENTRY ARM] {mode} 새로운 방향 확정 → 재진입 잠금 해제 | reason={reason}"
    )


def record_full_sell_pnl(ticker, avg_p=0.0, cur_p=0.0, ret_pct=None, source="SELL") -> bool:
    """실제 체결가격/평균매입가만으로 전량 매도 손익을 기록하고 Equity 손실한도를 갱신한다."""
    global CONSECUTIVE_LOSS_COUNT, TRADING_SHUTDOWN_TODAY
    global TODAY_CUMULATIVE_LOSS_PCT, TODAY_NET_RETURN, TODAY_LOSS_COUNT
    ticker=str(ticker or "").upper().strip()
    avg_p=float(avg_p or 0)
    r=get_current_order_result()
    actual_ticker=str(r.get("ticker") or "").upper().strip()
    actual_side=str(r.get("side") or "").upper().strip()
    fill=float(r.get("avg_fill_price",0) or 0) if actual_ticker==ticker and actual_side=="SELL" else 0.0
    full=bool(r.get("fully_filled",False)) if actual_ticker==ticker and actual_side=="SELL" else False
    if fill<=0 or avg_p<=0:
        log_to_file(f"⚠️ [PNL_UNAVAILABLE] {ticker} {source} 실제 체결가격/평균매입가 확인 불가 → 추정손익 계산 안 함")
        try: update_daily_equity_risk(mode=("USA" if ticker in (USA_LEV,USA_INV) else "KOR"),force=True,reason="TRADE")
        except Exception: pass
        return TRADING_SHUTDOWN_TODAY
    ret=((fill-avg_p)/avg_p)*100.0
    if full:
        with STATE_LOCK:
            TODAY_NET_RETURN += ret
            if ret>=0: CONSECUTIVE_LOSS_COUNT=0
            else: CONSECUTIVE_LOSS_COUNT+=1; TODAY_LOSS_COUNT+=1
            log_to_file(f"📊 [{source}] {ticker} 실제 체결손익 {ret:+.2f}% | 체결가={fill:.4f} 평단={avg_p:.4f} | 연속손실={CONSECUTIVE_LOSS_COUNT}")
    mode="USA" if ticker in (USA_LEV,USA_INV) else "KOR"
    equity=update_daily_equity_risk(mode=mode,force=True,reason="TRADE")
    return bool(equity.get("shutdown",TRADING_SHUTDOWN_TODAY))

def _reset_engine_session_for_mode(mode: str, reason: str):
    """해당 시장만 주기적으로 NEUTRAL 리셋하고 다른 시장 저장상태는 유지한다."""
    mode = str(mode or "KOR").upper().strip()
    if mode not in ("KOR", "USA"):
        return

    _engine_reset_dates = LIVE_CONFIG.get("_ENGINE_RESET_DATE") or {}
    if not isinstance(_engine_reset_dates, dict):
        _engine_reset_dates = {}
    else:
        _engine_reset_dates = dict(_engine_reset_dates)
    _engine_reset_dates[mode] = _session_date(mode)
    LIVE_CONFIG["_ENGINE_RESET_DATE"] = _engine_reset_dates
    _clear_directional_display_memory(mode)

    LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
    LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = "NEUTRAL"
    _primary_trend_states = LIVE_CONFIG.get("_PRIMARY_TREND_STATE") or {}
    if not isinstance(_primary_trend_states, dict):
        _primary_trend_states = {}
    _primary_trend_states.pop(mode, None)
    LIVE_CONFIG["_PRIMARY_TREND_STATE"] = _primary_trend_states
    LIVE_CONFIG["AI_TREND_DIRECTION"] = "NEUTRAL"
    _set_ai_final_direction("NEUTRAL")
    LIVE_CONFIG["PENDING_SIGNAL"] = None
    LIVE_CONFIG["PENDING_COUNT"] = 0
    LIVE_CONFIG["PENDING_BAR_KEY"] = None
    LIVE_CONFIG["ST_FLIP_TS"] = 0.0
    LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = None
    LIVE_CONFIG["_LAST_FLAT_FILL"] = None
    LIVE_CONFIG["_STATE_RESTORED"] = False
    LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
    LIVE_CONFIG["_STATE_RESTORED_SESSION_DATE"] = ""
    LIVE_CONFIG["_STATE_RESTORED_TS"] = 0.0

    _final_direction_event_states = LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE") or {}
    if not isinstance(_final_direction_event_states, dict):
        _final_direction_event_states = {}
    _final_direction_event_states[mode] = {}
    LIVE_CONFIG["_FINAL_DIRECTION_EVENT_STATE"] = _final_direction_event_states

    _bos_states = LIVE_CONFIG.get("_SWING_BOS_5M_ALERT_STATE") or {}
    if not isinstance(_bos_states, dict):
        _bos_states = {}
    _bos_states[mode] = {
        "direction": "NEUTRAL",
        "event_key": "",
        "bos_direction": "NEUTRAL",
        "bos_event_key": "",
        "bos_last_confirmed_bar_key": "",
        "bos_last_confirmed_bar_close_key": "",
        "price_action_active": False,
        "price_action_event_key": "",
        "price_action_direction": "NEUTRAL",
        "price_action_bar_key": "",
        "price_action_confirm_bar_key": "",
    }
    LIVE_CONFIG["_SWING_BOS_5M_ALERT_STATE"] = _bos_states

    # 10.16.09: 새 세션에서는 이전 거래일의 종가 기준을 폐기한다.
    _close_anchor_states = LIVE_CONFIG.get("_CLOSE_CHANGE_ANCHOR_STATE") or {}
    _close_anchor_states[mode] = {
        "price": None, "bar_key": "", "direction": "NEUTRAL",
        "session_date": _session_date(mode),
    }
    LIVE_CONFIG["_CLOSE_CHANGE_ANCHOR_STATE"] = _close_anchor_states

    # 10.03.07: 가격패턴 후보도 새 세션에서 초기화
    pattern_state=LIVE_CONFIG.get("_PRICE_PATTERN_STATE") or {}
    pattern_state[mode]={"candidate":None,"extreme_price":None,"candidate_bar":None,"watch_bars":0,"last_bar_key":None,"direction":"NEUTRAL","bias_direction":None,"bias_count":0,"rapid_direction":None,"rapid_count":0,"rapid_candidate":None}
    swing_state=LIVE_CONFIG.get("_MAJOR_SWING_3M_STATE") or {}
    swing_state[mode]={
        "direction":"NEUTRAL",
        "last_bar_key":None,
        "last_confirmed_key":None,
        "session_date":"",
        "bars":{},
        "structure_high_label":None,
        "structure_low_label":None,
        "structure_pending_direction":"",
        "structure_pending_break_level":None,
        "structure_pending_extreme_price":None,
        "structure_pending_confirm_i":-1,
        "structure_pending_key":"",
        "structure_break_key":None,
    }
    LIVE_CONFIG["_MAJOR_SWING_3M_STATE"]=swing_state
    LIVE_CONFIG["_PRICE_PATTERN_STATE"]=pattern_state
    ma10_states = LIVE_CONFIG.get("_EMA520_CROSS_STATE") or {}
    if not isinstance(ma10_states, dict):
        ma10_states = {}
    ma10_states[mode] = {
        "session_date": _session_date(mode),
        "direction": "NEUTRAL",
        "pending_direction": "",
        "pending_count": 0,
        "last_bar_key": "",
        "last_signal_bar_key": "",
        "last_trigger": "EMA520_SESSION_RESET",
    }
    LIVE_CONFIG["_MA10_DIRECTION_STATE"] = ma10_states

    # USA 레거시 추세엔진 후보도 새 세션에서 초기화
    if mode == "USA":
        LIVE_CONFIG["_USA_FIXED_TREND_STATE"] = {}
        LIVE_CONFIG["_USA_ST_CANDIDATE"] = None
        LIVE_CONFIG["_USA_ST_CANDIDATE_BAR"] = None
        LIVE_CONFIG["_USA_ST_CANDIDATE_COUNT"] = 0
    # 9.30.19: KOR 후보 상태도 USA와 분리해 초기화한다.
    if mode == "KOR":
        LIVE_CONFIG["_KOR_ST_CANDIDATE"] = None
        LIVE_CONFIG["_KOR_ST_CANDIDATE_BAR"] = None
        LIVE_CONFIG["_KOR_ST_CANDIDATE_COUNT"] = 0

    # 장마감 상태는 시장별 세션마다 새로 시작
    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
    LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
    LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
    LIVE_CONFIG["_ENGINE_SESSION"] = f"{mode}:{_session_date(mode)}"
    REENTRY_WAIT_STATE[mode] = {
        "active": False, "blocked_direction": "", "ticker": "", "reason": ""
    }

    try:
        # 새 거래일 세션의 의도적인 NEUTRAL 초기화는 그대로 저장한다.
        save_engine_state(preserve_last_direction=False)
    except Exception:
        pass

    log_to_all(
        COL_SUMM,
        f"🔄 [SESSION] {mode} 장 초기화 ({reason}) → NEUTRAL | {_session_date(mode)}",
    )

_MARKET_RUNTIME_SHARED_KEYS = (
    "CURRENT_MODE",
    "TREND_DIRECTION",
    "FINAL_SIGNAL_DIRECTION",
    "AI_TREND_DIRECTION",
    "AI_FINAL_DIRECTION",
    "PENDING_SIGNAL",
    "PENDING_COUNT",
    "PENDING_BAR_KEY",
    "ST_FLIP_TS",
    "LAST_CONFIRMED_SIGNAL",
    "_LAST_FLAT_FILL",
    "_STATE_RESTORED",
    "_STATE_RESTORED_DIRECTION",
    "_STATE_RESTORED_SESSION_DATE",
    "_STATE_RESTORED_TS",
    "MARKET_CLOSE_DONE",
    "MARKET_CLOSE_NOTIFIED",
    "MARKET_CLOSE_IN_PROGRESS",
    "_ENGINE_SESSION",
    "_LAST_OBS_DECISION",
)


def _run_in_market_runtime_mode(mode: str, callback):
    """Run a market reset/save without leaking shared scalar state to the other market."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return None
    active_mode = str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper().strip()
    if active_mode == mode:
        return callback()
    missing = object()
    snapshot = {key: LIVE_CONFIG.get(key, missing) for key in _MARKET_RUNTIME_SHARED_KEYS}
    LIVE_CONFIG["CURRENT_MODE"] = mode
    try:
        return callback()
    finally:
        for key, value in snapshot.items():
            if value is missing:
                LIVE_CONFIG.pop(key, None)
            else:
                LIVE_CONFIG[key] = value


def reset_engine_session(mode: str, reason: str):
    """Reset only the requested market and restore the currently active market runtime."""
    mode = str(mode or "KOR").upper().strip()
    if mode not in ("KOR", "USA"):
        return
    return _run_in_market_runtime_mode(
        mode,
        lambda: _reset_engine_session_for_mode(mode, reason),
    )

def reset_market_signal_state(mode: str, reason: str = "manual", notify: bool = True):
    """시장별 신호/보호 상태를 초기화한다. 다른 시장의 현재 상태는 복원한다."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return

    current_mode = str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper()
    snapshot = {}
    keys = (
        "CURRENT_MODE", "TREND_DIRECTION", "FINAL_SIGNAL_DIRECTION", "AI_TREND_DIRECTION", "AI_FINAL_DIRECTION",
        "_LAST_BUY_SIGNAL_NOTICE",
        "PENDING_SIGNAL", "PENDING_COUNT", "PENDING_BAR_KEY", "ST_FLIP_TS", "_PRICE_PATTERN_STATE",
        "LAST_CONFIRMED_SIGNAL", "_STATE_RESTORED", "_STATE_RESTORED_DIRECTION",
        "_STATE_RESTORED_SESSION_DATE", "_STATE_RESTORED_TS",
        "_LAST_FLAT_FILL", "_LAST_OBS_DECISION", "MARKET_CLOSE_DONE",
        "MARKET_CLOSE_NOTIFIED", "MARKET_CLOSE_IN_PROGRESS", "_ENGINE_SESSION",
    )
    for key in keys:
        if key in LIVE_CONFIG:
            snapshot[key] = LIVE_CONFIG[key]

    try:
        # reset_engine_session()은 저장할 시장을 CURRENT_MODE 기준으로 결정하므로
        # 대상 시장을 잠시 지정한 뒤 저장하고, 현재 시장 메모리는 즉시 복원한다.
        LIVE_CONFIG["CURRENT_MODE"] = mode
        reset_engine_session(mode, reason)

        # 10.01.01: /reset KOR|USA도 세션별 BUY SIGNAL 기준을 초기화한다.
        # 이미 전송된 BUY SIGNAL의 세션별 기록은 모두 제거하여
        # 다음 Quant 판정에서 현재 방향을 첫 신호로 다시 알릴 수 있게 한다.
        signal_notices = LIVE_CONFIG.get("_LAST_BUY_SIGNAL_NOTICE") or {}
        signal_notices = dict(signal_notices)
        prefix = f"{mode}:"
        for _key in list(signal_notices.keys()):
            if str(_key).startswith(prefix):
                signal_notices.pop(_key, None)
        LIVE_CONFIG["_LAST_BUY_SIGNAL_NOTICE"] = signal_notices

        if mode == "KOR":
            REENTRY_WAIT_STATE["KOR"] = {
                "active": False, "blocked_direction": "", "ticker": "", "reason": ""
            }
            LIVE_CONFIG["KOR_BEARISH_PROTECT_BROKEN"] = False
            save_engine_state()
        elif mode == "USA":
            REENTRY_WAIT_STATE["USA"] = {
                "active": False, "blocked_direction": "", "ticker": "", "reason": ""
            }
            LIVE_CONFIG["_USA_ST_CANDIDATE"] = None
            LIVE_CONFIG["_USA_ST_CANDIDATE_BAR"] = None
            LIVE_CONFIG["_USA_ST_CANDIDATE_COUNT"] = 0
            save_engine_state()
    finally:
        if current_mode != mode:
            for key, value in snapshot.items():
                LIVE_CONFIG[key] = value

    log_to_file(f"🔄 [RESET {mode}] {reason} → 신호/보호/타이밍 상태 초기화")
    if notify:
        send_telegram_message(
            f"🔄 /reset {mode.lower()} 완료\n\n"
            f"• {mode} 신호 방향: NEUTRAL\n"
            f"• {mode} 대기 신호: 초기화\n"
            f"• {mode} 가격패턴 후보: 초기화\n"
            f"• {mode} 보호/타이밍 상태: 초기화\n"
            "• 현재 시장의 메모리 상태: 유지\n"
            "• 당일 리스크 상태: 기존 값 유지"
        )



def _process_market_session_boundaries_for_mode(mode: str):
    """
    KOR open/close notices only mark daily boundaries; direction/EMA/structure
    memory carries until the market-specific two-calendar-day full reset.
    USA starts its next daily cycle after KIS DAY close (KST 17:00 DST / 18:00 standard),
    while carrying the same rolling direction/structure memory between full resets.
    """
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return

    try:
        if mode == "KOR":
            now = _as_kst_datetime()
            hm = now.strftime("%H%M")
            session_date = now.strftime("%Y-%m-%d")
            open_key = f"KOR:{session_date}:OPEN"
            close_key = f"KOR:{session_date}:CLOSE"
            open_due = hm >= "0900" and hm < "1530"
            close_due = hm >= "1530"

            # 11.05.01: KOR START/END Telegram notices are sent by the independent
            # notify_market_session_boundaries() observer, including when AUTO selects USA.

            if open_due and str(
                LIVE_CONFIG.get("SESSION_OPEN_RESET_KEY", "") or ""
            ) != open_key:
                # Daily open is a session marker, not a full signal/EMA reset.
                LIVE_CONFIG["SESSION_OPEN_RESET_KEY"] = open_key
                LIVE_CONFIG["SESSION_CLOSE_RESET_KEY"] = ""
                save_engine_state()
                log_to_all(
                    COL_SUMM,
                    f"🟢 [SESSION OPEN] {mode} 정규장 시작 → 방향/EMA/구조 데이터 유지 "
                    f"(2일 주기 초기화) | {open_key}"
                )
                return

            if close_due and str(
                LIVE_CONFIG.get("SESSION_CLOSE_RESET_KEY", "") or ""
            ) != close_key:
                # Keep the rolling market context through the next market date.
                LIVE_CONFIG["SESSION_CLOSE_RESET_KEY"] = close_key
                save_engine_state()
                log_to_all(
                    COL_SUMM,
                    f"🔴 [SESSION CLOSE] {mode} 정규장 종료 → 엔진 데이터 유지 "
                    f"(2일 주기 초기화) | {close_key}"
                )

        else:
            # USA는 09:30 ET 정규장 시작/16:00 ET 정규장 종료에서
            # QUANT 신호를 NEUTRAL로 되돌리지 않는다.
            # 거래일 리셋은 main loop → maybe_rollover_engine_session()
            # 을 통해 KST 17:00(DST) / 18:00(표준시) DAY 마켓 종료 후 한 번만 수행한다.
            return

    except Exception as e:
        log_to_file(
            f"⚠️ [SESSION BOUNDARY] {mode} 처리 실패: {type(e).__name__}: {e}"
        )

def process_market_session_boundaries(mode: str):
    """Run session boundary resets within the target market's isolated runtime."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return
    return _run_in_market_runtime_mode(
        mode,
        lambda: _process_market_session_boundaries_for_mode(mode),
    )


def maybe_rollover_engine_session(mode: str):
    """매일 위험관리 세션은 갱신하고, 방향/EMA/구조 엔진 상태는 2일마다 초기화한다."""
    mode = str(mode or "").upper().strip()

    if mode not in ("KOR", "USA"):
        return False

    if mode == "KOR":
        now = _as_kst_datetime()
        if now.hour < 8 or (now.hour == 8 and now.minute < 30):
            return False
    else:
        # USA는 KIS DAY 종료 KST 17:00(DST) / 18:00(표준시) 이후 새 거래일로 전환한다.
        now_kst = _as_kst_datetime()
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        day_end_hm = "1700" if bool(now_ny.dst()) else "1800"
        if now_kst.strftime("%H%M") < day_end_hm:
            return False

    today = _session_date(mode)
    key = f"{mode}:{today}"

    if LIVE_CONFIG.get("_ENGINE_SESSION") == key:
        return False

    try:
        state = _load_engine_state_document()
        saved = (state.get("sessions") or {}).get(mode) or {}
    except Exception:
        saved = {}

    saved_date = str(saved.get("session_date") or "").strip()
    saved_sess = str(saved.get("ENGINE_SESSION") or "").strip()
    saved_reset_date = str(
        saved.get("ENGINE_RESET_DATE") or saved_date or today
    ).strip() or today

    # Keep the two markets' reset clocks independent.
    _reset_dates = LIVE_CONFIG.get("_ENGINE_RESET_DATE") or {}
    if not isinstance(_reset_dates, dict):
        _reset_dates = {}
    else:
        _reset_dates = dict(_reset_dates)
    _reset_dates[mode] = saved_reset_date
    LIVE_CONFIG["_ENGINE_RESET_DATE"] = _reset_dates

    def _sync_current_market_session_key():
        # Same-date restart: reconnect the session key without reopening close state.
        LIVE_CONFIG["_ENGINE_SESSION"] = key

    def _mark_current_market_session():
        # A new market date starts a new daily close/notification cycle.
        LIVE_CONFIG["_ENGINE_SESSION"] = key
        LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
        LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
        LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False

    reset_age_days = _engine_reset_age_days(mode, saved_reset_date, today)
    reset_due = _engine_reset_interval_due(mode, saved_reset_date, today)

    # A restart within the same market date is not a daily rollover.
    # Still enforce the two-calendar-day full reset if that date is now due.
    if saved_date == today or saved_sess == key:
        if reset_due:
            reset_engine_session(
                mode,
                f"2일 경과 주기 초기화 | 마지막 초기화={saved_reset_date} | 현재={today}",
            )
            log_to_all(
                COL_SUMM,
                f"🔄 [ENGINE RESET] {mode} 방향/EMA/구조 상태 2일 주기 초기화 "
                f"| 마지막 초기화={saved_reset_date} | 현재={today}",
            )
            return True
        _run_in_market_runtime_mode(mode, _sync_current_market_session_key)
        return False

    # Daily account-equity baselines are still refreshed for each market date.
    baseline_map = LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}
    current_map = LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}
    loss_map = LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}
    session_map = LIVE_CONFIG.get("DAILY_EQUITY_SESSION") or {}
    last_sample_map = LIVE_CONFIG.get("DAILY_EQUITY_LAST_SAMPLE_TS") or {}

    baseline_map.pop(mode, None)
    current_map.pop(mode, None)
    loss_map.pop(mode, None)
    session_map.pop(mode, None)
    last_sample_map.pop(mode, None)

    LIVE_CONFIG["DAILY_EQUITY_BASELINE"] = baseline_map
    LIVE_CONFIG["DAILY_EQUITY_CURRENT"] = current_map
    LIVE_CONFIG["DAILY_EQUITY_LOSS_PCT"] = loss_map
    LIVE_CONFIG["DAILY_EQUITY_SESSION"] = session_map
    LIVE_CONFIG["DAILY_EQUITY_LAST_SAMPLE_TS"] = last_sample_map

    _run_in_market_runtime_mode(mode, _mark_current_market_session)

    if reset_due:
        reset_engine_session(
            mode,
            f"2일 경과 주기 초기화 | 마지막 초기화={saved_reset_date} | 현재={today}",
        )
        log_to_all(
            COL_SUMM,
            f"🔄 [ENGINE RESET] {mode} 방향/EMA/구조 상태 2일 주기 초기화 "
            f"| 마지막 초기화={saved_reset_date} | 현재={today}",
        )
    else:
        age_text = (
            f"{reset_age_days}일 경과"
            if reset_age_days is not None else "초기화 기준일 확인 불가"
        )
        log_to_all(
            COL_SUMM,
            f"🧩 [ENGINE STATE KEEP] {mode} 이전 거래일 방향/EMA/구조 데이터 유지 "
            f"| {age_text} | 2일 경과 시 초기화",
        )

    # Keep the existing daily trade/loss/equity risk cadence; only engine memory is two-day.
    reset_daily_variables(mode=mode)
    return True


def ensure_session_equity_baseline():
    """
    정규장 시작 기준 Equity를 시장별로 1회만 캡처한다.

    KOR:
      - 정규장 09:00 직전/직후 캡처
      - 서버가 늦게 시작한 경우 09:02 이후 첫 실행 시 현재 Equity를
        늦은 시작 기준으로 1회 캡처한다.
    USA:
      - 뉴욕시간 09:30 정규장 직전/직후 캡처
      - 서버가 늦게 시작한 경우 09:32 이후 첫 실행 시 현재 Equity를
        늦은 시작 기준으로 1회 캡처한다.

    ★ 절대 장중 재시작 때 기존 기준값을 다시 캡처하지 않는다.
    """
    try:
        kor_now = _as_kst_datetime()
        kor_session = f"KOR:{_session_date('KOR')}"
        kor_baseline = float(
            (LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get("KOR", 0) or 0
        )
        kor_saved_session = str(
            (LIVE_CONFIG.get("DAILY_EQUITY_SESSION") or {}).get("KOR", "") or ""
        )

        if (str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper() == "KOR"
                and kor_baseline <= 0 and kor_saved_session != kor_session):
            kor_sec = (
                kor_now.hour * 3600
                + kor_now.minute * 60
                + kor_now.second
            )
            open_sec = 9 * 3600
            capture_start = 8 * 3600 + 59 * 60 + 30
            kor_close_sec = 15 * 3600 + 30 * 60

            # If the open-time query was throttled, continue trying (with retry cooldown)
            # during regular hours and label a delayed successful capture honestly.
            if capture_start <= kor_sec <= kor_close_sec:
                reason = (
                    "KOR_OPEN_SESSION"
                    if kor_sec <= open_sec + 120
                    else "KOR_LATE_START"
                )
                capture_daily_equity_baseline(
                    "KOR",
                    force=True,
                    reason=reason,
                )

        usa_now_kst = _as_kst_datetime()
        usa_now_ny = usa_now_kst.astimezone(ZoneInfo("America/New_York"))
        usa_session = f"USA:{_session_date('USA')}"
        usa_baseline = float(
            (LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get("USA", 0) or 0
        )
        usa_saved_session = str(
            (LIVE_CONFIG.get("DAILY_EQUITY_SESSION") or {}).get("USA", "") or ""
        )

        if (str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper() == "USA"
                and usa_baseline <= 0 and usa_saved_session != usa_session):
            usa_open_kst, usa_close_kst = _usa_regular_session_bounds_kst(usa_now_kst)
            capture_start_kst = usa_open_kst - timedelta(seconds=30)

            # The regular-session baseline window is compared in KST.
            if capture_start_kst <= usa_now_kst <= usa_close_kst:
                reason = (
                    "USA_OPEN_SESSION"
                    if usa_now_kst <= usa_open_kst + timedelta(seconds=120)
                    else "USA_LATE_START"
                )
                capture_daily_equity_baseline(
                    "USA",
                    force=True,
                    reason=reason,
                )

    except Exception as e:
        log_to_file(f"⚠️ [EQUITY BASELINE] 세션 시작 기준 캡처 예외: {e}")


# ==============================================================================
# 6. Google Sheets
# ==============================================================================
def get_gspread_client():
    try:
        creds = Credentials.from_service_account_file(
            SERVICE_ACCOUNT,
            scopes=["https://www.googleapis.com/auth/spreadsheets"],
        )
        return gspread.authorize(creds)
    except Exception as e:
        log_to_file(f"❌ [GSPREAD] 서비스 계정 인증 실패: {e}")
        return None


def sheet_get_records(ws):
    """헤더 빈칸/중복이 있어도 get_all_records 예외 없이 읽는다."""
    if _sheet_quota_is_blocked():
        return []
    try:
        values = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
    except TypeError:
        values = ws.get_all_values()
    except Exception as e:
        if "429" in str(e) or "Quota exceeded" in str(e):
            _sheet_quota_mark_blocked("READ 429")
        else:
            log_to_file(f"⚠️ [SHEET] 시트 읽기 실패: {e}")
        return []
    if not values:
        return []
    seen = {}
    headers = []
    blank_dup = 0
    for i, h in enumerate(values[0]):
        name = str(h or "").strip()
        if not name:
            blank_dup += 1
            name = f"_col{i}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1
        headers.append(name)
    if blank_dup and not LIVE_CONFIG.get("_SHEET_DUP_HEADER_LOGGED"):
        LIVE_CONFIG["_SHEET_DUP_HEADER_LOGGED"] = True
        log_to_file(
            f"⚠️ [SHEET] SETTING 헤더에 빈 열 {blank_dup}개 중복. "
            "동작은 계속. 시트 맨 오른쪽 빈 컬럼 제목을 지우거나 이름을 넣으면 됨"
        )
    records = []
    for row in values[1:]:
        rec = {headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))}
        records.append(rec)
    return records


def read_setting_sheet_mapping(setting_ws):
    """Read unified vertical SETTING rows or fall back to the legacy horizontal layout."""
    values = setting_ws.get_all_values() or []
    if not values:
        return {}, "EMPTY"

    key_labels = {
        "KEY", "VARIABLE", "VARIABLE_NAME", "PARAMETER",
        "변수", "변수명", "항목", "설정명",
    }
    value_labels = {
        "VALUE", "SETTING", "CURRENT_VALUE", "설정값", "현재값", "값",
    }
    key_col, value_col, data_start = 0, 1, 0
    header_found = False

    for row_idx, raw_row in enumerate(values[:5]):
        labels = [str(item or "").strip().upper() for item in raw_row]
        found_key = next((i for i, item in enumerate(labels) if item in key_labels), None)
        found_value = next((i for i, item in enumerate(labels) if item in value_labels), None)
        if found_key is not None and found_value is not None:
            key_col, value_col = found_key, found_value
            data_start = row_idx + 1
            header_found = True
            break

    vertical_layout = header_found
    if not header_found:
        nonempty_rows = [r for r in values if any(str(x or "").strip() for x in r)]
        first_width = max((len(r) for r in nonempty_rows), default=0)
        first_cells = [str(r[0] or "").strip() for r in nonempty_rows if r]
        key_like_count = sum(
            1 for key in first_cells
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,80}", key)
        )
        vertical_layout = bool(
            len(nonempty_rows) >= 2 and first_width <= 3 and key_like_count >= 2
        )

    if vertical_layout:
        mapping = {}
        for raw_row in values[data_start:]:
            if len(raw_row) <= max(key_col, value_col):
                continue
            key = str(raw_row[key_col] or "").strip().upper()
            value = str(raw_row[value_col] or "").strip()
            if key:
                mapping[key] = value
        return mapping, "VERTICAL"

    records = sheet_get_records(setting_ws)
    if not records:
        return {}, "EMPTY"
    mapping = {
        str(key or "").strip().upper(): value
        for key, value in (records[0] or {}).items()
    }
    return mapping, "HORIZONTAL"



def sync_sheet_settings():
    """구글 시트 SETTING 탭에서 실시간 파라미터 동기화"""
    global LIVE_CONFIG

    default_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(3.0)

    try:
        if _sheet_quota_is_blocked():
            return

        client = get_gspread_client()
        if not client:
            return

        sheet_id = CONFIG.get("SPREADSHEET_ID")
        doc = client.open_by_key(sheet_id)
        setting_ws = doc.worksheet("SETTING")
        row, setting_layout = read_setting_sheet_mapping(setting_ws)
        if not row:
            log_event_keepalive(
                "SETTING_EMPTY_OR_UNRECOGNIZED",
                "⚠️ [SETTING] 시트에서 설정값을 읽지 못함 — 기존 런타임 설정 유지",
                interval_sec=600,
            )
            return
        log_event_keepalive(
            f"SETTING_LAYOUT_{setting_layout}",
            f"✅ [SETTING] {setting_layout} 형식으로 설정값 읽기 완료",
            interval_sec=1800,
        )

        def parse_num(v, default=0.0):
            if v is None or str(v).strip() == "":
                return default
            try:
                clean_v = str(v).replace("%", "").replace("₩", "").replace("$", "").replace(",", "").strip()
                return float(clean_v)
            except ValueError:
                return default

        def parse_bool(v, default=False):
            if v is None:
                return default
            return str(v).strip().upper() in ["TRUE", "1", "Y", "YES", "ON"]

        updated_keys = []

        # 11.29.08: Configurable Fast Stochastic parameters (SETTING A=KEY, B=VALUE).
        # K and D periods are validated independently; OB/OS thresholds are validated as a pair.
        for _key, _default, _minimum, _maximum in (
            ("FAST_STOCH_K_PERIOD", 14, 2, 50),
            ("FAST_STOCH_D_PERIOD", 3, 1, 20),
        ):
            _raw = str(row.get(_key) or "").strip()
            if not _raw:
                continue
            _value = parse_num(_raw, float("nan"))
            if (
                math.isfinite(_value)
                and float(_value).is_integer()
                and _minimum <= int(_value) <= _maximum
            ):
                _value = int(_value)
                if LIVE_CONFIG.get(_key, _default) != _value:
                    LIVE_CONFIG[_key] = _value
                    updated_keys.append(f"{_key}={_value}")
            else:
                log_event_keepalive(
                    f"SETTING_INVALID_{_key}",
                    f"⚠️ [SETTING] {_key}={_raw!r} 오류 — "
                    f"{_minimum}~{_maximum} 정수 필요, 기존값 유지",
                    interval_sec=300,
                )

        _stoch_os_raw = str(row.get("FAST_STOCH_OVERSOLD") or "").strip()
        _stoch_ob_raw = str(row.get("FAST_STOCH_OVERBOUGHT") or "").strip()
        if _stoch_os_raw or _stoch_ob_raw:
            _stoch_os = parse_num(
                _stoch_os_raw,
                _safe_float(LIVE_CONFIG.get("FAST_STOCH_OVERSOLD"), 20.0),
            )
            _stoch_ob = parse_num(
                _stoch_ob_raw,
                _safe_float(LIVE_CONFIG.get("FAST_STOCH_OVERBOUGHT"), 80.0),
            )
            if (
                math.isfinite(_stoch_os)
                and math.isfinite(_stoch_ob)
                and 0.0 <= _stoch_os < _stoch_ob <= 100.0
            ):
                if float(LIVE_CONFIG.get("FAST_STOCH_OVERSOLD", 20.0)) != float(_stoch_os):
                    LIVE_CONFIG["FAST_STOCH_OVERSOLD"] = float(_stoch_os)
                    updated_keys.append(f"FAST_STOCH_OVERSOLD={_stoch_os:g}")
                if float(LIVE_CONFIG.get("FAST_STOCH_OVERBOUGHT", 80.0)) != float(_stoch_ob):
                    LIVE_CONFIG["FAST_STOCH_OVERBOUGHT"] = float(_stoch_ob)
                    updated_keys.append(f"FAST_STOCH_OVERBOUGHT={_stoch_ob:g}")
            else:
                log_event_keepalive(
                    "SETTING_INVALID_FAST_STOCH_THRESHOLDS",
                    "⚠️ [SETTING] FAST_STOCH_OVERSOLD / FAST_STOCH_OVERBOUGHT 오류 "
                    f"| OS={_stoch_os_raw or LIVE_CONFIG.get('FAST_STOCH_OVERSOLD')} "
                    f"| OB={_stoch_ob_raw or LIVE_CONFIG.get('FAST_STOCH_OVERBOUGHT')} "
                    "| 0 ≤ OS < OB ≤ 100 필요 — 기존값 유지",
                    interval_sec=300,
                )

        # 11.26.14: Dual-market monitoring is enabled by default; SETTING can explicitly disable it.
        if "DUAL_MARKET_MONITOR_ENABLED" in row and str(row.get("DUAL_MARKET_MONITOR_ENABLED") or "").strip():
            dual_value = parse_bool(row.get("DUAL_MARKET_MONITOR_ENABLED"), default=True)
            if bool(LIVE_CONFIG.get("DUAL_MARKET_MONITOR_ENABLED", True)) != dual_value:
                LIVE_CONFIG["DUAL_MARKET_MONITOR_ENABLED"] = dual_value
                updated_keys.append(f"DUAL_MARKET_MONITOR_ENABLED={dual_value}")

        # 11.26.07: Manual /b take-profit target, captured at entry.
        if "PROFIT_PCT" in row and str(row.get("PROFIT_PCT") or "").strip():
            _profit_pct_value = parse_num(row.get("PROFIT_PCT"), float("nan"))
            if math.isfinite(_profit_pct_value) and 0.1 <= _profit_pct_value <= 100.0:
                if float(LIVE_CONFIG.get("PROFIT_PCT", 0.0) or 0.0) != float(_profit_pct_value):
                    LIVE_CONFIG["PROFIT_PCT"] = float(_profit_pct_value)
                    updated_keys.append(f"PROFIT_PCT={_profit_pct_value:g}%")
            else:
                log_event_keepalive(
                    "MANUAL_PROFIT_PCT_INVALID",
                    f"⚠️ [SETTING] PROFIT_PCT 값 오류({row.get('PROFIT_PCT')!r}) — 0.1~100 범위의 양수가 필요",
                    interval_sec=300,
                )

        # HARD_STOP_PERCENT (국장)
        if "HARD_STOP_PERCENT" in row:
            val = abs(parse_num(row["HARD_STOP_PERCENT"], 1.50))
            if LIVE_CONFIG.get("HARD_STOP_PERCENT") != val:
                LIVE_CONFIG["HARD_STOP_PERCENT"] = val
                updated_keys.append(f"HardStopKOR={val}%")

        # HARD_STOP_PERCENT_USA (미장)
        if "HARD_STOP_PERCENT_USA" in row:
            val = abs(parse_num(row["HARD_STOP_PERCENT_USA"], 3.00))
            if LIVE_CONFIG.get("HARD_STOP_PERCENT_USA") != val:
                LIVE_CONFIG["HARD_STOP_PERCENT_USA"] = val
                updated_keys.append(f"HardStopUSA={val}%")

        # MAX_DAILY_TRADES
        if "MAX_DAILY_TRADES" in row:
            val = int(parse_num(row["MAX_DAILY_TRADES"], 6))
            if LIVE_CONFIG.get("MAX_DAILY_TRADES") != val:
                LIVE_CONFIG["MAX_DAILY_TRADES"] = val
                updated_keys.append(f"MaxTrades={val}")

        # RESERVE_CASH
        if "RESERVE_CASH" in row:
            val = parse_num(row["RESERVE_CASH"], 200000.0)
            if LIVE_CONFIG.get("RESERVE_CASH") != val:
                LIVE_CONFIG["RESERVE_CASH"] = val
                updated_keys.append(f"ReserveKRW=₩{val:,.0f}")

        # RESERVE_CASH_USD
        if "RESERVE_CASH_USD" in row:
            val = parse_num(row["RESERVE_CASH_USD"], 10.0)
            if LIVE_CONFIG.get("RESERVE_CASH_USD") != val:
                LIVE_CONFIG["RESERVE_CASH_USD"] = val
                updated_keys.append(f"ReserveUSD=${val}")

        # INTEGRATED_MARGIN
        if "INTEGRATED_MARGIN" in row:
            val = parse_bool(row["INTEGRATED_MARGIN"], default=True)
            if LIVE_CONFIG.get("INTEGRATED_MARGIN") != val:
                LIVE_CONFIG["INTEGRATED_MARGIN"] = val
                updated_keys.append(f"IntegratedMargin={val}")

        # EXCHANGE_RATE
        if "EXCHANGE_RATE" in row:
            val = parse_num(row["EXCHANGE_RATE"], 1450.0)
            if LIVE_CONFIG.get("EXCHANGE_RATE") != val:
                LIVE_CONFIG["EXCHANGE_RATE"] = val
                updated_keys.append(f"ExchangeRate={val}")

        # MAX_CONSECUTIVE_LOSS
        if "MAX_CONSECUTIVE_LOSS" in row:
            val = int(parse_num(row["MAX_CONSECUTIVE_LOSS"], 3))
            if LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS") != val:
                LIVE_CONFIG["MAX_CONSECUTIVE_LOSS"] = val
                updated_keys.append(f"MaxConsLoss={val}")

        # STOP_LOSS_COOLDOWN_SEC
        if "STOP_LOSS_COOLDOWN_SEC" in row:
            val = float(parse_num(row["STOP_LOSS_COOLDOWN_SEC"], 180))
            if LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC") != val:
                LIVE_CONFIG["STOP_LOSS_COOLDOWN_SEC"] = val
                updated_keys.append(f"SL_Cooldown={val}s")

        # MAX_DAILY_LOSS_PERCENT
        if "MAX_DAILY_LOSS_PERCENT" in row:
            val = abs(parse_num(row["MAX_DAILY_LOSS_PERCENT"], 1.5))
            if LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT") != val:
                LIVE_CONFIG["MAX_DAILY_LOSS_PERCENT"] = val
                updated_keys.append(f"MaxDailyLoss={val}%")

        # CURRENT_MODE: manual Telegram /mode always wins. With dual monitoring,
        # a sheet KOR/USA label must not collapse AUTO to one market's engine.
        if "CURRENT_MODE" in row:
            sheet_mode = str(row.get("CURRENT_MODE") or "").strip().upper()
            manual_override = str(LIVE_CONFIG.get("MANUAL_MODE_OVERRIDE") or "").strip().upper()
            if manual_override in ("KOR", "USA", "NONE"):
                LIVE_CONFIG["SHEET_CURRENT_MODE"] = sheet_mode
            else:
                dual_enabled = bool(LIVE_CONFIG.get("DUAL_MARKET_MONITOR_ENABLED", True))
                runtime_mode = normalize_sheet_current_mode(
                    sheet_mode, dual_monitor_enabled=dual_enabled
                )
                LIVE_CONFIG["SHEET_CURRENT_MODE"] = sheet_mode
                LIVE_CONFIG["RAW_CURRENT_MODE"] = runtime_mode
                LIVE_CONFIG["MarketType"] = runtime_mode
                if runtime_mode != sheet_mode:
                    updated_keys.append(
                        f"CURRENT_MODE={sheet_mode or 'AUTO'} → {runtime_mode} (듀얼 감시 유지)"
                    )

                active_mode = LIVE_CONFIG.get("CURRENT_MODE")
                if active_mode == "USA":
                    LIVE_CONFIG["CURRENT_LEV"] = "SOXL"
                    LIVE_CONFIG["CURRENT_INV"] = "SOXS"
                elif active_mode == "KOR":
                    LIVE_CONFIG["CURRENT_LEV"] = "069500"
                    LIVE_CONFIG["CURRENT_INV"] = "114800"

        # MARKET_TYPE
        if "MARKET_TYPE" in row:
            val = str(row["MARKET_TYPE"]).strip().upper()
            if val not in ["AUTO", "TREND", "SIDEWAYS"]:
                val = "AUTO"
            if LIVE_CONFIG.get("MARKET_TYPE") != val:
                LIVE_CONFIG["MARKET_TYPE"] = val
                updated_keys.append(f"MarketType={val}")

        # SIGNAL_CONFIRM_COUNT
        if "SIGNAL_CONFIRM_COUNT" in row:
            val = max(1, int(parse_num(row["SIGNAL_CONFIRM_COUNT"], 2)))
            if LIVE_CONFIG.get("SIGNAL_CONFIRM_COUNT") != val:
                LIVE_CONFIG["SIGNAL_CONFIRM_COUNT"] = val
                updated_keys.append(f"SignalConfirm={val}")

                updated_keys.append(f"STMultHigh={val}")
                updated_keys.append(f"STMultLow={val}")

        if updated_keys:
            log_to_file(f"🔄 [SETTING] 시트 설정 변경 반영됨: {', '.join(updated_keys)}")

    except Exception as e:
        if "429" in str(e) or "Quota exceeded" in str(e):
            _sheet_quota_mark_blocked("SETTING 429")
        else:
            log_to_file(f"⚠️ [SETTING] 시트 설정 동기화 실패: {e}")
    finally:
        socket.setdefaulttimeout(default_timeout)


def _is_trade_signal_sheet_row(message):
    """Recognize every [매매] decision heading regardless of market-first title formatting.

    The first non-empty line is the event title. A body-only mention of [매매]
    must not turn an unrelated message into a TRADING history row.
    """
    text = str(message or "")
    title_line = next((line for line in text.splitlines() if line.strip()), "")
    title_line = re.sub(r"</?(?:b|strong)>|\*\*", "", title_line, flags=re.IGNORECASE).strip()
    return bool(re.search(r"\[매매\]", title_line, flags=re.IGNORECASE))


def log_to_sheet_col(col, trade_log_text, dedup_sec=None, trend_direction=None):
    """
    구글 시트 TRADING 탭 비동기 로그 기록.

    [중요]
    동일한 SUMMARY(P열) 내용이 짧은 시간 안에 여러 번 호출되어도
    실제 시트에는 최초 1건만 기록합니다.

    - 중복 기준: 같은 대상 컬럼 + 완전히 동일한 메시지
    - 기본 중복 억제 시간: 60초
    - 파일 로그/텔레그램/주문 로직에는 영향을 주지 않음
    - Google Sheet 쓰기는 직렬화하여 동시 insert 충돌도 방지
    """
    now_ts = time.time()
    now_str = _as_kst_datetime().strftime("%Y-%m-%d %H:%M:%S")

    try:
        if isinstance(col, str) and col.strip().isalpha():
            c_idx = sum(
                (ord(char.upper()) - ord("A") + 1) * (26 ** i)
                for i, char in enumerate(reversed(col.strip()))
            )
        else:
            c_idx = int(col)
        c_idx = max(1, c_idx)
    except Exception:
        c_idx = 1

    log_msg = str(trade_log_text or "")
    if not log_msg.strip():
        return False
    is_confirmed_fill_row = bool(
        re.search(r"(?:매수|매도)\s+(?:전량체결|부분체결)", log_msg)
        and ("체결시각" in log_msg or "이번 체결" in log_msg or "• 체결:" in log_msg)
    )
    if not is_confirmed_fill_row:
        return False

    # 10.14.12: TRADING 탭은 매매 판단/체결 + 요청된 운영 상태 태그를 기록한다.
    # [매매]는 WAIT/BLOCKED 및 관망모드도 판단 이력으로 기록하고, 일반 관망/리스크 진단은 제외한다.
    # 11.14.18: Keep 5m CHoCH structure notices in Sheets as WATCH rows only.
    # This observer must never be interpreted as an actual SELL/BUY order event.
    is_choch_observation_row = bool(
        re.search(
            r"(?m)^\s*📌\s*\[CHoCH 구조 관찰\]\s+(?:KOR|USA)\b",
            log_msg,
            flags=re.IGNORECASE,
        )
    )
    is_trade_signal_row = _is_trade_signal_sheet_row(log_msg)
    is_confirmed_fill_row = (
        bool(re.search(r"(?:매수|매도)\s+(?:전량체결|부분체결)", log_msg))
        and ("체결시각" in log_msg or "이번 체결" in log_msg or "• 체결:" in log_msg)
    )
    # 11.13.02: Keep order lifecycle outcomes beside the request and fill rows.
    is_order_status_row = bool(
        re.search(
            r"(?m)^\s*(?:❌|⚠️|🛑|🟡|🔁|🔄|ℹ️)?\s*"
            r"\[(?:ORDER_FAIL|ORDER_PENDING|ORDER_EXCEPT|ORDER_CANCELLED|"
            r"STOP_LOSS_FAIL|SWITCH SELL FAIL|SWITCH BLOCK|SLIPPAGE GUARD|"
            r"MANUAL SELL REPLACE)\]",
            log_msg,
            flags=re.IGNORECASE,
        )
        or re.search(
            r"(?m)^\s*(?:❌|⚠️|🛑)\s*\[BUY(?:\s+\d+차)?\]",
            log_msg,
            flags=re.IGNORECASE,
        )
    )
    # 11.12.19: DECISION rows that were already sent here were silently filtered out.
    # Keep distinct audit events for direction decisions, buy attempts, broker order
    # requests, manual Telegram trading commands, and verified fills.
    is_buy_signal_row = bool(
        re.search(r"(?m)^\s*🎯\s*\[BUY SIGNAL\]\s+(?:KOR|USA)\s+(?:BULLISH|BEARISH)\b", log_msg)
    )
    is_buy_attempt_row = bool(
        re.search(r"(?m)^\s*📈\s*\[BUY\s+\d+\s*/\s*\d+차\]", log_msg)
    )
    is_order_request_row = bool(
        re.search(r"(?m)^\s*📤\s*\[ORDER REQUEST\]\s+(?:KOR|USA)\s+(?:MANUAL|AUTO)\s+(?:BUY|SELL)\s+\S+\s+[\d,.]+주\b", log_msg)
    )
    is_telegram_trade_command_row = bool(
        re.search(r"(?m)^\s*🕹️\s*\[TRADE COMMAND\]\s+(?:KOR|USA)\s+/", log_msg)
    )
    is_operational_state_row = bool(
        re.search(r"\[(?:MODE|BOOT|SYSTEM|SESSION)\]", log_msg, flags=re.IGNORECASE)
    )
    # 10.21.28: Explicitly allow only these two AI operational exceptions in addition
    # to the existing trade/fill/session state rows; general AI analysis stays excluded.
    is_ai_api_error_row = bool(re.search(r"\[AI API 오류\]", log_msg, flags=re.IGNORECASE))
    is_quant_fallback_row = bool(re.search(r"\[USA QUANT FALLBACK\]", log_msg, flags=re.IGNORECASE))
    # 11.05.22: Confirmed direction state updates are first-class TRADING rows,
    # independent from whether a BUY/SELL timing alert or order was generated.
    is_direction_row = bool(
        re.search(r"(?m)^\s*🧭\s*\[DIRECTION\]\s", log_msg, flags=re.IGNORECASE)
    )
    # 11.13.04: A confirmed startup direction is a first-class direction audit row.
    is_start_direction_row = bool(
        re.search(
            r"(?m)^\s*(?:🟢|🔴|🟡|⚪)?\s*🚀\s*\[(?:(?:KOR 국장|USA 미장) )?시작 방향\]\s*$",
            log_msg,
        )
    )
    # 11.06.16: The consolidated binary USA direction is also a first-class TRADING row.
    is_final_direction_row = bool(
        re.search(
            r"(?m)^\s*🧭\s*\[USA FINAL DIRECTION\]\s*(?:🟢|🔴)\s*(?:BULLISH|BEARISH)\s*$",
            log_msg,
            flags=re.IGNORECASE,
        )
    )
    # 11.16.03: Restore the full 11.14.19 TRADING history policy.
    # Operational events, confirmed direction decisions, order lifecycle events,
    # structure observations and verified fills are all audit history, not trade fills.
    if not (
        is_trade_signal_row
        or is_choch_observation_row
        or is_confirmed_fill_row
        or is_order_status_row
        or is_buy_signal_row
        or is_buy_attempt_row
        or is_order_request_row
        or is_telegram_trade_command_row
        or is_operational_state_row
        or is_ai_api_error_row
        or is_quant_fallback_row
        or is_direction_row
        or is_start_direction_row
        or is_final_direction_row
    ):
        return False

    # 10.10.04: TRADING 탭 행은 이벤트 발생 시점의 방향/시장 타입을 스냅샷으로 기록한다.
    # 기존 구현은 비동기 worker 안에서 LIVE_CONFIG를 읽어, worker 실행 전에 방향이 바뀌면
    # 요약 메시지와 B열 TREND_DIRECTION이 서로 다른 값으로 저장될 수 있었다.
    sheet_trend_direction = str(
        LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL") or "NEUTRAL"
    ).upper().strip()
    if sheet_trend_direction not in ("BULLISH", "BEARISH", "NEUTRAL"):
        sheet_trend_direction = "NEUTRAL"

    # 관망모드/매매타이밍은 메시지 자체에 이벤트 방향이 명시되어 있으므로 이를 우선한다.
    _obs_direction_match = re.search(
        r"\[관망 모드\]\s*(BULLISH|BEARISH)\s*진입 후보",
        log_msg,
        flags=re.IGNORECASE,
    )
    _direction_row_match = re.search(
        r"(?m)^\s*•\s*최종 방향\s*:\s*(?:🔴|🟢|🟡|⚪)?\s*(BULLISH|BEARISH|NEUTRAL)\b",
        log_msg,
        flags=re.IGNORECASE,
    )
    # Colored direction transitions (e.g. 🔴 BEARISH → 🟢 BULLISH) must
    # use the destination direction, not the stale LIVE_CONFIG snapshot.
    _trade_direction_transition_match = re.search(
        r"•\s*방향\s*:\s*(?:🔴|🟢|🟡|⚪)?\s*"
        r"(?:BULLISH|BEARISH|NEUTRAL)\s*(?:→|->)\s*"
        r"(?:🔴|🟢|🟡|⚪)?\s*(BULLISH|BEARISH|NEUTRAL)\b",
        log_msg,
        flags=re.IGNORECASE,
    )
    _final_direction_match = re.search(
        r"(?m)^\s*🧭\s*\[USA FINAL DIRECTION\]\s*(?:🟢|🔴)\s*(BULLISH|BEARISH)\s*$",
        log_msg,
        flags=re.IGNORECASE,
    )
    if _trade_direction_transition_match:
        sheet_trend_direction = _trade_direction_transition_match.group(1).upper()
    elif is_final_direction_row and _final_direction_match:
        sheet_trend_direction = _final_direction_match.group(1).upper()
    elif is_direction_row and _direction_row_match:
        sheet_trend_direction = _direction_row_match.group(1).upper()
    elif _obs_direction_match:
        sheet_trend_direction = _obs_direction_match.group(1).upper()
    elif "[BUY SIGNAL]" in log_msg:
        # BUY SIGNAL은 메시지에 적힌 Quant 방향을 사용한다.
        _buy_signal_match = re.search(
            r"\[BUY SIGNAL\]\s*(?:KOR|USA)\s+(BULLISH|BEARISH)",
            log_msg,
            flags=re.IGNORECASE,
        )
        if _buy_signal_match:
            sheet_trend_direction = _buy_signal_match.group(1).upper()
    elif "[매매]" in log_msg or "[매매 타이밍]" in log_msg or "[PREMARKET SIGNAL]" in log_msg:
        # NEUTRAL에서 처음 방향이 확정되는 경우도 포함해 전환 메시지의 목적 방향을 기록한다.
        _transition_match = re.search(
            r"(BULLISH|BEARISH|NEUTRAL)\s*(?:→|->)\s*(BULLISH|BEARISH|NEUTRAL)",
            log_msg,
            flags=re.IGNORECASE,
        )
        if _transition_match:
            sheet_trend_direction = _transition_match.group(2).upper()
    else:
        _status_direction_match = re.search(
            r"(?:현재 방향|현재 Quant|최종 방향)\s*:?\s*(BULLISH|BEARISH|NEUTRAL)",
            log_msg,
            flags=re.IGNORECASE,
        )
        if _status_direction_match:
            sheet_trend_direction = _status_direction_match.group(1).upper()

    # 11.10.26: The trade event passes its confirmed direction directly.
    # This is authoritative for B열 and avoids any stale LIVE_CONFIG snapshot,
    # including when alert formatting or emoji changes in the SUMMARY text.
    _explicit_event_direction = str(trend_direction or "").upper().strip()
    if _explicit_event_direction in ("BULLISH", "BEARISH", "NEUTRAL"):
        if sheet_trend_direction != _explicit_event_direction:
            log_to_file(
                f"🧭 [TRADING_SHEET_DIRECTION] event override "
                f"{sheet_trend_direction} → {_explicit_event_direction}"
            )
        sheet_trend_direction = _explicit_event_direction

    # 11.19.14: Store the final direction algorithm under an explicit Google Sheets column name.
    # Keep the sheet label aligned with the single completed 5-minute EMA20 direction authority.
    def _sheet_direction_algorithm_for_message(message):
        text = str(message or "")
        upper = text.upper()

        # 운영 이벤트는 알고리즘명이 아니라 실제 이벤트 종류로 구분한다.
        operational_match = re.search(
            r"\[(BOOT|SYSTEM|SESSION|MODE)\]",
            text,
            flags=re.IGNORECASE,
        )
        if operational_match:
            operational_tag = operational_match.group(1).upper()
            return {
                "BOOT": "SYSTEM",
                "SYSTEM": "SYSTEM",
                "SESSION": "SESSION",
                "MODE": "MODE_CONTROL",
            }.get(operational_tag, "SYSTEM")

        # New CHoCH notices are classified as observation-only WATCH rows.
        if is_choch_observation_row:
            return "BOS_CHOCH_WATCH_5M"

        if is_ai_api_error_row:
            return "AI_API"
        if is_quant_fallback_row:
            return "QUANT_FALLBACK"
        if is_telegram_trade_command_row:
            return "TELEGRAM_COMMAND"
        if is_order_request_row or is_buy_attempt_row or is_confirmed_fill_row or is_order_status_row:
            return "ORDER_EXECUTION"
        if is_buy_signal_row:
            return str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA")

        # 매매 알림에 명시된 전용 진입 전략은 우선 보존한다.
        # BOS 표기는 현재 최종 방향 권한 엔진인 30 x 5분봉 구조로 분류한다.
        entry_match = re.search(
            r"진입\s*신호\s*엔진\s*:\s*([^\n|]+)",
            text,
            flags=re.IGNORECASE,
        )
        if entry_match:
            entry_label = entry_match.group(1).strip().upper()
            entry_label = re.sub(r"\s*\([^)]*\)\s*$", "", entry_label).strip()
            if "GAINZ" not in entry_label:
                if "SOX" in entry_label and "PULLBACK" in entry_label:
                    return "SOX_TREND_PULLBACK"
                if "EMA520_EARLY_BULLISH" in entry_label:
                    return "EMA520_EARLY_BULLISH"
                # Legacy structure labels are aliases only; the actual final
                # direction authority is the completed 5-minute EMA20 angle.
                if entry_label in ("SWING30_STRUCTURE_30", "SWING30_BOS_5M", "SWING20_STRUCTURE_20", "EMA520_CROSS_1M") or "BOS" in entry_label:
                    if (
                        is_trade_signal_row or is_direction_row
                        or is_start_direction_row or is_final_direction_row
                        or is_buy_signal_row
                    ):
                        return str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA")
                    return "BOS_CHOCH_WATCH_5M"
                if entry_label in ("EMA20_1M", "EMA20_3M", "EMA20_5M", "EMA30_3M", "SESSION_EMA") and (
                    is_trade_signal_row or is_direction_row
                    or is_start_direction_row or is_final_direction_row
                    or is_buy_signal_row
                ):
                    return entry_label
                if re.fullmatch(r"[A-Z0-9_+-]+", entry_label):
                    return entry_label

        # 확정 방향/시작 방향/매매 신호는 활성 세션의 EMA 주기/분봉 엔진으로 기록한다.
        if (
            is_direction_row
            or is_start_direction_row
            or is_final_direction_row
            or is_buy_signal_row
            or is_trade_signal_row
            or re.search(r"(?:최종\s*방향\s*엔진|확정\s*엔진)\s*:\s*[^\n]*BOS", text, re.IGNORECASE)
            or re.search(r"\bBOS\s*(?:FINAL|5M|5분)", upper)
        ):
            return str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA")

        if "SOX TREND PULLBACK" in upper or "SOX 추세" in text:
            return "SOX_TREND_PULLBACK"
        if "EMA520" in upper or "EMA5/EMA20" in upper or "EMA5/EMA10" in upper:
            return str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA")
        if "MAJOR SWING" in upper or "MAJOR_SWING" in upper:
            return "MAJOR_SWING_3M"
        if is_confirmed_fill_row:
            return "ORDER_EXECUTION"

        # 분류 근거가 없는 행도 전역 기본 엔진값을 복사하지 않는다.
        return "SYSTEM_EVENT"

    sheet_direction_algorithm = _sheet_direction_algorithm_for_message(log_msg)

    # 11.20.20: Resolve target ticker before starting the asynchronous sheet worker.
    sheet_price_market_mode = str(
        LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "NONE"
    ).upper().strip()
    try:
        _inferred_sheet_market = str(
            infer_telegram_market(log_msg, current_mode=sheet_price_market_mode) or ""
        ).upper().strip()
        if _inferred_sheet_market in ("KOR", "USA"):
            sheet_price_market_mode = _inferred_sheet_market
    except Exception:
        pass

    sheet_price_ticker = ""
    _is_direction_price_row = bool(
        is_direction_row or is_start_direction_row or is_final_direction_row
        or is_trade_signal_row or is_buy_signal_row
    )
    if (
        _is_direction_price_row
        and sheet_trend_direction in ("BULLISH", "BEARISH")
        and sheet_price_market_mode in ("KOR", "USA")
    ):
        if sheet_price_market_mode == "USA":
            sheet_price_ticker = USA_LEV if sheet_trend_direction == "BULLISH" else USA_INV
        else:
            sheet_price_ticker = KOR_LEV if sheet_trend_direction == "BULLISH" else KOR_INV

    try:
        ttl = float(
            SHEET_LOG_DEDUP_TTL_SEC if dedup_sec is None else dedup_sec
        )
    except (TypeError, ValueError):
        ttl = 60.0
    ttl = max(0.0, ttl)

    # --------------------------------------------------------------
    # 중복 제거는 스레드를 만들기 전에 예약해야 합니다.
    # 그래야 거의 동시에 2~3회 호출되어도 모두 insert되지 않습니다.
    # --------------------------------------------------------------
    dedup_key = (c_idx, log_msg)
    if ttl > 0:
        with SHEET_LOG_DEDUP_LOCK:
            # 오래된 키 정리
            stale_keys = [
                key for key, ts in SHEET_LOG_DEDUP.items()
                if (now_ts - ts) >= ttl
            ]
            for key in stale_keys:
                SHEET_LOG_DEDUP.pop(key, None)

            last_ts = SHEET_LOG_DEDUP.get(dedup_key)
            if last_ts is not None and (now_ts - last_ts) < ttl:
                log_to_file(
                    f"ℹ️ [TRADING_SHEET] 동일 로그 중복 스킵 "
                    f"({c_idx}열, {now_ts - last_ts:.1f}s)"
                )
                return False

            # 실제 worker가 실행되기 전에 먼저 점유
            SHEET_LOG_DEDUP[dedup_key] = now_ts

    def _worker(
        time_stamp, target_col_idx, log_msg, reserved_key, dedup_ttl,
        event_trend_direction, event_direction_algorithm,
        event_market_mode, event_price_ticker,
    ):
        inserted = False
        try:
            if _sheet_quota_is_blocked():
                return

            client = get_gspread_client()
            if not client:
                return

            sheet = client.open_by_key(CONFIG.get("SPREADSHEET_ID")).worksheet("TRADING")

            # Quote lookup runs in this background worker, not the Quant thread.
            event_price = 0.0
            if event_price_ticker and event_market_mode in ("KOR", "USA"):
                try:
                    event_price = float(
                        fetch_current_price(event_price_ticker, mode=event_market_mode) or 0.0
                    )
                except Exception as quote_error:
                    log_to_file(
                        f"⚠️ [TRADING_SHEET_PRICE] {event_price_ticker} 현재가 조회 실패: "
                        f"{type(quote_error).__name__}: {quote_error}"
                    )
                    event_price = 0.0

            # 여러 비동기 로그가 동시에 들어와도 insert 순서를 보호
            with SHEET_LOG_INSERT_LOCK:
                # 10.13.07: 행 2의 기존 메시지를 복사하지 않는다.
                # 서로 다른 이벤트의 DECISION/SUMMARY를 한 행에 합치면,
                # BULLISH와 BEARISH가 동시에 발생한 것처럼 보일 수 있다.
                # 헤더의 폭만 참고하고, 각 이벤트는 독립된 새 행으로 기록한다.
                header_values = sheet.row_values(1) or []
                # D/E are reserved for the target symbol and event-time price.
                # Fill only empty header cells; preserve any custom existing labels.
                for _quote_col, _quote_header in ((4, "SYMBOL"), (5, "PRICE")):
                    _existing_header = (
                        str(header_values[_quote_col - 1] or "").strip()
                        if len(header_values) >= _quote_col else ""
                    )
                    if not _existing_header:
                        try:
                            sheet.update_cell(1, _quote_col, _quote_header)
                            while len(header_values) < _quote_col:
                                header_values.append("")
                            header_values[_quote_col - 1] = _quote_header
                        except Exception as quote_header_error:
                            log_to_file(
                                f"⚠️ [TRADING_SHEET] {_quote_header} 헤더 생성 실패: "
                                f"{quote_header_error}"
                            )
                # TRADING C열은 시장 종류가 아니라 방향 결정 알고리즘/이벤트 분류다.
                # 기존 시트의 MARKET_TYPE 제목만 최초 기록 시 자동으로 새 이름으로 바꾼다.
                if (
                    len(header_values) >= 3
                    and str(header_values[2] or "").strip().upper() == "MARKET_TYPE"
                ):
                    try:
                        sheet.update_cell(1, 3, "DIRECTION_ALGORITHM")
                        header_values[2] = "DIRECTION_ALGORITHM"
                        log_to_file(
                            "✅ [TRADING_SHEET] C열 제목 변경: "
                            "MARKET_TYPE → DIRECTION_ALGORITHM"
                        )
                    except Exception as header_rename_error:
                        log_to_file(
                            "⚠️ [TRADING_SHEET] C열 제목 변경 실패: "
                            f"{header_rename_error}"
                        )
                max_len = max(target_col_idx, len(header_values), 14)
                new_row_data = [""] * max_len

                new_row_data[0] = str(time_stamp)
                # B열 = 이벤트 발생 시점의 Quant 추세 방향 (비동기 실행 중 값 변경 방지)
                new_row_data[1] = event_trend_direction
                # C열 = 이벤트 발생 시점의 방향 알고리즘/이벤트 분류
                new_row_data[2] = event_direction_algorithm
                # D/E = target symbol and event-time price for directional rows.
                new_row_data[3] = event_price_ticker or ""
                new_row_data[4] = event_price if event_price > 0 else ""
                # 9.22.14: 기존 B(AI_FINAL_DIRECTION) / E(AI DECISION) 컬럼 제거

                # SETTING의 CURRENT_MODE는 Auto일 수 있으므로
                # 실제 현재 거래시장(CURRENT_MODE)을 기준으로 표시한다.
                actual_market_mode = str(
                    CURRENT_MODE or LIVE_CONFIG.get("CURRENT_MODE") or "NONE"
                ).upper().strip()
                if actual_market_mode == "USA":
                    actual_hard_stop = LIVE_CONFIG.get("HARD_STOP_PERCENT_USA", 3.00)
                else:
                    actual_hard_stop = LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.50)

                # 9.22.14: B/E 컬럼 제거에 따라 설정/로그 컬럼을 2칸 왼쪽으로 이동
                new_row_data[5] = actual_hard_stop
                new_row_data[8] = LIVE_CONFIG.get("MAX_DAILY_TRADES", 6)
                new_row_data[9] = LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 3)
                new_row_data[10] = LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 180)
                new_row_data[11] = LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5)
                new_row_data[12] = ""
                new_row_data[target_col_idx - 1] = str(log_msg)

                sheet.insert_row(
                    new_row_data,
                    2,
                    value_input_option="USER_ENTERED",
                )
                inserted = True


        except Exception as err:
            if "429" in str(err) or "Quota exceeded" in str(err):
                _sheet_quota_mark_blocked("WRITE 429")
            else:
                log_to_file(f"❌ [TRADING_SHEET] TRADING 탭 저장 에러: {err}")
        finally:
            # Google Sheet 기록 자체가 실패했다면 dedup 예약을 해제하여
            # 다음 호출에서 정상적으로 재시도할 수 있게 합니다.
            if (not inserted) and dedup_ttl > 0:
                with SHEET_LOG_DEDUP_LOCK:
                    if SHEET_LOG_DEDUP.get(reserved_key) == now_ts:
                        SHEET_LOG_DEDUP.pop(reserved_key, None)

    threading.Thread(
        target=_worker,
        args=(
            now_str, c_idx, log_msg, dedup_key, ttl,
            sheet_trend_direction, sheet_direction_algorithm,
            sheet_price_market_mode, sheet_price_ticker,
        ),
        daemon=True,
    ).start()
    return True


def kis_request(method, url, **kwargs):
    """한국투자증권 REST API 공통 호출 (타임아웃 + 유량 제어)"""
    global KIS_LAST_REQUEST_TIME, KIS_REQUEST_COUNT, KIS_LAST_REQUEST_TS

    method = method.upper()
    if "timeout" not in kwargs:
        kwargs["timeout"] = 5

    with KIS_API_LOCK:
        now = time.monotonic()
        elapsed = now - KIS_LAST_REQUEST_TIME
        if elapsed < KIS_MIN_REQUEST_INTERVAL:
            time.sleep(KIS_MIN_REQUEST_INTERVAL - elapsed)

        try:
            response = requests.request(method, url, **kwargs)
            KIS_LAST_REQUEST_TIME = time.monotonic()
            KIS_LAST_REQUEST_TS = time.time()
            KIS_REQUEST_COUNT += 1

            if response.status_code == 403:
                log_to_file("🚨 [KIS API] HTTP 403 발생 - 유량 제한 또는 접근 거부 확인 필요")

            return response

        except requests.exceptions.Timeout:
            KIS_LAST_REQUEST_TIME = time.monotonic()
            log_to_file(f"⏰ [KIS API] {method} {url} 요청 시간 초과 (Timeout)")
            raise
        except Exception as e:
            KIS_LAST_REQUEST_TIME = time.monotonic()
            log_to_file(f"❌ [KIS API] {method} 요청 실패: {url} / {e}")
            raise


def get_access_token():
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME
    global KIS_TOKEN_RETRY_AFTER, KIS_TOKEN_LAST_FAIL_LOG_TS

    now = time.time()
    if ACCESS_TOKEN and now < TOKEN_EXPIRE_TIME - 600:
        return ACCESS_TOKEN
    if now < KIS_TOKEN_RETRY_AFTER:
        return None

    with KIS_TOKEN_LOCK:
        now = time.time()
        if ACCESS_TOKEN and now < TOKEN_EXPIRE_TIME - 600:
            return ACCESS_TOKEN
        if now < KIS_TOKEN_RETRY_AFTER:
            return None

        url = f"{CONFIG.get('URL_BASE')}/oauth2/tokenP"
        body = {
            "grant_type": "client_credentials",
            "appkey": CONFIG.get("APP_KEY"),
            "appsecret": CONFIG.get("APP_SECRET"),
        }

        try:
            res = kis_request("POST", url, json=body, timeout=5)
            if res.status_code == 200 and res.text.strip():
                res_json = res.json()
                ACCESS_TOKEN = res_json["access_token"]
                TOKEN_EXPIRE_TIME = time.time() + int(res_json.get("expires_in", 86400))
                KIS_TOKEN_RETRY_AFTER = 0.0
                log_to_file("🔑 [AUTH] 한국투자증권 API AccessToken 발급 완료")
                return ACCESS_TOKEN

            KIS_TOKEN_RETRY_AFTER = time.time() + KIS_TOKEN_COOLDOWN_SEC
            if time.time() - KIS_TOKEN_LAST_FAIL_LOG_TS >= 10:
                log_to_file(
                    f"⚠️ [AUTH] 토큰 발급 실패 status={res.status_code} "
                    f"→ {int(KIS_TOKEN_COOLDOWN_SEC)}초 후 재시도"
                )
                KIS_TOKEN_LAST_FAIL_LOG_TS = time.time()
        except Exception as e:
            KIS_TOKEN_RETRY_AFTER = time.time() + KIS_TOKEN_COOLDOWN_SEC
            if time.time() - KIS_TOKEN_LAST_FAIL_LOG_TS >= 10:
                log_to_file(
                    f"❌ [AUTH] 토큰 발급 예외: {type(e).__name__}: {e} "
                    f"→ {int(KIS_TOKEN_COOLDOWN_SEC)}초 후 재시도"
                )
                KIS_TOKEN_LAST_FAIL_LOG_TS = time.time()
        return None

def build_headers(tr_id):
    tok = get_access_token()
    if not tok:
        return None
    return {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appkey": CONFIG["APP_KEY"],
        "appsecret": CONFIG["APP_SECRET"],
        "tr_id": tr_id,
        "custtype": "P",
    }


# ==============================================================================
# 8. Price & Balance
# ==============================================================================
def _safe_float(v, default=0.0):
    if v is None:
        return default
    try:
        s = str(v).replace(",", "").strip()
        return float(s) if s else default
    except (ValueError, TypeError):
        return default


def _safe_int(v, default=0):
    try:
        return int(_safe_float(v, default))
    except (ValueError, TypeError):
        return default


def fetch_kor_bid_ask(ticker):
    """국내주식 매수1·매도1 호가. (bid, ask). 실패 시 (0, 0)."""
    ticker = str(ticker or "").strip()
    if not ticker:
        return 0.0, 0.0
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-asking-price-exp-ccn"
    headers = build_headers("FHKST01010200")
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": ticker,
    }
    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") != "0":
            log_to_file(f"❌ [BIDASK][KOR] 호가 조회 실패 {ticker}: {res.get('msg1')}")
            return 0.0, 0.0
        o = res.get("output1") or res.get("output") or {}
        bid = float(o.get("bidp1", 0) or 0)
        ask = float(o.get("askp1", 0) or 0)
        return bid, ask
    except Exception as e:
        log_to_file(f"❌ [BIDASK][KOR] {ticker} 호가 조회 예외: {e}")
        return 0.0, 0.0


def fetch_usa_bid_ask(ticker):
    """미국주식 매수1·매도1 호가. (bid, ask). 실패 시 (0, 0)."""
    ticker = str(ticker).upper().strip()
    if not ticker:
        return 0.0, 0.0

    usa_session = get_usa_session()
    _ticker_exchange = _usa_exchange_for_ticker(ticker)
    if _ticker_exchange == "AMEX":
        excd = "BAA" if usa_session == "DAY" else "AMS"
    else:
        excd = {"NYSE": "NYS", "NASD": "NAS"}.get(_ticker_exchange, "NAS")
    url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/inquire-asking-price"
    headers = build_headers("HHDFS00000300")
    params = {"AUTH": "", "EXCD": excd, "SYMB": ticker}

    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") != "0":
            log_to_file(f"❌ [BIDASK] 호가 조회 실패 {ticker}: {res.get('msg1')}")
            return 0.0, 0.0
        o = res.get("output1") or {}
        bid = float(o.get("bidp1", 0) or 0)
        ask = float(o.get("askp1", 0) or 0)
        return bid, ask
    except Exception as e:
        log_to_file(f"❌ [BIDASK] {ticker} 호가 조회 예외: {e}")
        return 0.0, 0.0


def _account_balance_impl(mode=None, force=False):
    """
    국내/미국 잔고 조회
    반환: (total_eval, cash, holdings) 또는 ALL일 때 6개 값
    """
    global BALANCE_CACHE, BALANCE_LAST_REQUEST_TS

    if not mode:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    mode = str(mode).upper().strip()

    if mode in ("ALL", "INTEGRATED"):
        k_tot, k_cash, k_hold = account_balance(mode="KOR", force=force)
        u_tot, u_cash, u_hold = account_balance(mode="USA", force=force)
        return k_tot, k_cash, k_hold, u_tot, u_cash, u_hold

    if mode not in ("KOR", "USA"):
        log_to_file(f"⚠️ [BALANCE] 지원하지 않는 mode: {mode}")
        return 0.0, 0.0, {}

    now = time.time()
    # 정상 조회 결과는 45초 캐시한다. force=True도 최소 호출 간격과 오류 backoff는 우회하지 않는다.
    BALANCE_CACHE_TTL = 45.0
    cache = BALANCE_CACHE.get(mode, {"timestamp": 0, "total_eval": 0.0, "cash": 0.0, "holdings": {}})

    def _get_cached():
        return cache.get("total_eval", 0.0), cache.get("cash", 0.0), cache.get("holdings", {})

    backoff_until = float(LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL", 0) or 0)
    empty_backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
    try:
        empty_backoff_until = float(empty_backoffs.get(mode, 0) or 0)
    except (TypeError, ValueError):
        empty_backoff_until = 0.0
    if now < max(backoff_until, empty_backoff_until):
        return _get_cached()
    if not force and (now - cache.get("timestamp", 0) < BALANCE_CACHE_TTL):
        return _get_cached()

    # Repeated force=True calls from the data, risk, and order-monitor threads
    # must not flood the KIS account ledger. The RLock serializes the full query;
    # this per-market interval also limits sequential forced refreshes.
    last_request_ts = float(BALANCE_LAST_REQUEST_TS.get(mode, 0.0) or 0.0)
    if last_request_ts > 0 and now - last_request_ts < BALANCE_MIN_REQUEST_INTERVAL_SEC:
        return _get_cached()
    BALANCE_LAST_REQUEST_TS[mode] = now

    tok = get_access_token()
    if not tok:
        log_to_file(f"⚠️ [{mode}] 접근토큰을 확보하지 못했습니다.")
        return _get_cached()

    is_mock = "openapivts" in CONFIG.get("URL_BASE", "")

    try:
        if mode == "USA":
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-balance"
            tr_id = "VTTS3012R" if is_mock else "TTTS3012R"
            headers = build_headers(tr_id)
            holdings = {}
            total_eval = 0.0
            cash = 0.0
            ok_any = False
            last_error = None

            for exchange in ("NASD", "AMEX"):
                params = {
                    "CANO": CONFIG["CANO"],
                    "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                    "OVRS_EXCG_CD": exchange,
                    "TR_CRCY_CD": "USD",
                    "CTX_AREA_FK200": "",
                    "CTX_AREA_NK200": "",
                }

                res = kis_request("GET", url, headers=headers, params=params, timeout=10).json()
                if res.get("rt_cd") != "0":
                    msg_cd = str(res.get("msg_cd") or "")
                    last_error = f"{msg_cd} / {res.get('msg1')}"
                    if "EGW00215" in msg_cd or "초당" in str(res.get("msg1") or ""):
                        # This is an account-ledger rate limit; even force=True stays blocked.
                        LIVE_CONFIG["_BALANCE_BACKOFF_UNTIL"] = max(
                            float(LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL", 0) or 0),
                            time.time() + 60.0,
                        )
                        return _get_cached()
                    continue

                ok_any = True
                output2 = res.get("output2", {})
                out2 = output2[0] if isinstance(output2, list) and output2 else (output2 if isinstance(output2, dict) else {})

                total_eval = max(
                    total_eval,
                    _safe_float(out2.get("frcr_evlu_amt_smtl") or out2.get("tot_evlu_amt") or out2.get("evlu_amt_smtl_amt")),
                )
                cash = max(cash, _safe_float(out2.get("frcr_dnca_amt_smtl") or out2.get("ovrs_dncl_amt")))

                for item in (res.get("output1") or []):
                    if not isinstance(item, dict):
                        continue
                    qty = _safe_int(item.get("ovrs_cblc_qty") or item.get("ovrs_ccls_qty") or item.get("hldg_qty"))
                    if qty <= 0:
                        continue
                    ticker = str(item.get("ovrs_pdno") or item.get("pdno") or "").strip().upper()
                    if not ticker:
                        continue
                    holdings[ticker] = {
                        "ticker": ticker,
                        "exchange": exchange,
                        "qty": qty,
                        "avg_price": _safe_float(item.get("pchs_avg_pric") or item.get("pprc")),
                        "current_price": _safe_float(item.get("now_pric2") or item.get("ovrs_now_pric1")),
                    }
                    LIVE_CONFIG.setdefault("_USA_TICKER_EXCHANGE_MAP", {})[ticker] = exchange

            if not ok_any:
                log_to_file(f"⚠️ [USA] 잔고조회 실패: {last_error}")
                return _get_cached()

            # ★ 9.21.09: 해외잔고 output2의 평가금액 필드가 0/누락되는 경우가 있다.
            # 보유종목이 없으면 USD 현금 자체가 계좌 총 평가금액이다.
            # 보유종목이 있으면 현금 + 보유종목 현재가×수량으로 최소 평가금액을 복원한다.
            if total_eval <= 0:
                holdings_market_value = 0.0
                for _ticker, _item in holdings.items():
                    try:
                        _qty = float(_item.get("qty", 0) or 0)
                        _px = float(_item.get("current_price", 0) or 0)
                        if _qty > 0 and _px > 0:
                            holdings_market_value += _qty * _px
                    except Exception:
                        continue

                if cash > 0 or holdings_market_value > 0:
                    total_eval = round(float(cash) + holdings_market_value, 2)
                    log_to_file(
                        f"🔧 [EQUITY] USA KIS 평가금액 필드 보정: "
                        f"cash={cash:,.2f} + holdings={holdings_market_value:,.2f}"
                        f" → total={total_eval:,.2f}"
                    )

            # 통합증거금: 달러 예수금 부족 시 원화 환산
            if cash <= 0 and LIVE_CONFIG.get("INTEGRATED_MARGIN", True):
                try:
                    kor_cache = BALANCE_CACHE.get("KOR", {})
                    kor_cash = kor_cache.get("cash", 0.0)
                    # KOR 캐시가 유효하면 재조회하지 않음
                    if kor_cash <= 0 or (now - kor_cache.get("timestamp", 0) >= BALANCE_CACHE_TTL):
                        _, kor_cash, _ = account_balance(mode="KOR", force=False)

                    exchange_rate = float(LIVE_CONFIG.get("EXCHANGE_RATE", 1350.0) or 1350.0)
                    if exchange_rate <= 0:
                        exchange_rate = 1350.0

                    if kor_cash > 0:
                        reserve_krw = max(0.0, float(LIVE_CONFIG.get("RESERVE_CASH", 0) or 0))
                        usable_krw = max(0.0, float(kor_cash) - reserve_krw)
                        cash = round(usable_krw / exchange_rate, 2)
                        last_key = f"{kor_cash:.0f}_{reserve_krw:.0f}_{cash:.2f}_{exchange_rate}"
                        if LIVE_CONFIG.get("_LAST_INTEGRATED_MARGIN_LOG") != last_key:
                            LIVE_CONFIG["_LAST_INTEGRATED_MARGIN_LOG"] = last_key
                            log_to_file(
                                f"💡 [USA] 통합증거금: ₩{kor_cash:,.0f} - 예비 ₩{reserve_krw:,.0f}"
                                f" → ${cash:,.2f} (환율 {exchange_rate})"
                            )
                except Exception as ex:
                    log_to_file(f"⚠️ [USA] 통합증거금 환산 예외: {ex}")

            hold_keys = list(holdings.keys())
            log_key = f"USA_{total_eval:.2f}_{cash:.2f}_{hold_keys}"
            if force or LIVE_CONFIG.get("_LAST_BAL_LOG_USA") != log_key:
                LIVE_CONFIG["_LAST_BAL_LOG_USA"] = log_key
                log_to_file(f"📊 [USA] 잔고 조회 완료: total=${total_eval:,.2f}, cash=${cash:,.2f}, holdings={hold_keys}")

        else:  # KOR
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-balance"
            tr_id = "VTTC8434R" if is_mock else "TTTC8434R"
            headers = build_headers(tr_id)
            params = {
                "CANO": CONFIG["CANO"],
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "AFHR_FLPR_YN": "N",
                "OFL_YN": "",
                "INQR_DVSN": "02",
                "UNPR_DVSN": "01",
                "FUND_STTL_ICLD_YN": "N",
                "FNCG_AMT_AUTO_RDPT_YN": "N",
                "PRCS_DVSN": "00",
                "CTX_AREA_FK100": "",
                "CTX_AREA_NK100": "",
            }

            res = kis_request("GET", url, headers=headers, params=params, timeout=10).json()
            if res.get("rt_cd") != "0":
                msg_cd = str(res.get("msg_cd") or "")
                log_to_file(f"⚠️ [KOR] 잔고조회 실패: {msg_cd} / {res.get('msg1')}")
                if "EGW00215" in msg_cd or "초당" in str(res.get("msg1") or ""):
                    # Do not allow force=True to bypass this 60-second server backoff.
                    LIVE_CONFIG["_BALANCE_BACKOFF_UNTIL"] = max(
                        float(LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL", 0) or 0),
                        time.time() + 60.0,
                    )
                return _get_cached()

            output2 = res.get("output2", {})
            out2 = output2[0] if isinstance(output2, list) and output2 else (output2 if isinstance(output2, dict) else {})

            total_eval = _safe_float(out2.get("tot_evlu_amt"))
            cash = _safe_float(out2.get("dnca_tot_amt") or out2.get("prvs_rcdl_exn_amt") or out2.get("nxdy_excc_amt"))

            holdings = {}
            for item in (res.get("output1") or []):
                if not isinstance(item, dict):
                    continue
                qty = _safe_int(item.get("hldg_qty"))
                if qty <= 0:
                    continue
                ticker = str(item.get("pdno") or "").strip()
                if not ticker:
                    continue
                holdings[ticker] = {
                    "ticker": ticker,
                    "qty": qty,
                    "avg_price": _safe_float(item.get("pchs_avg_pric") or item.get("pprc")),
                    "current_price": _safe_float(item.get("prpr")),
                }

            # Recover total evaluation when KIS omits tot_evlu_amt but usable cash/holdings exist.
            if total_eval <= 0:
                holdings_market_value = 0.0
                for _item in holdings.values():
                    try:
                        _qty = float(_item.get("qty", 0) or 0)
                        _price = float(_item.get("current_price", 0) or 0)
                        if _qty > 0 and _price > 0:
                            holdings_market_value += _qty * _price
                    except (TypeError, ValueError):
                        continue
                if cash > 0 or holdings_market_value > 0:
                    total_eval = round(float(cash) + holdings_market_value, 2)
                    log_to_file(
                        f"🔧 [EQUITY] KOR 평가금액 필드 보정: "
                        f"cash={cash:,.0f} + holdings={holdings_market_value:,.0f} "
                        f"→ total={total_eval:,.0f}원"
                    )

            # An all-zero successful-looking payload is not a usable equity baseline.
            # Keep the value explicit, but negative-cache it so every loop cannot force another ledger call.
            if total_eval <= 0 and cash <= 0 and not holdings:
                empty_backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
                empty_backoffs = dict(empty_backoffs)
                empty_backoffs[mode] = time.time() + 30.0
                LIVE_CONFIG["_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL"] = empty_backoffs
                key_text = ",".join(sorted(str(key) for key in out2.keys())) if isinstance(out2, dict) else "none"
                log_to_file(
                    f"⚠️ [KOR] 잔고 응답이 모두 0이고 보유종목도 없음 "
                    f"| output2_fields={key_text or 'none'} | 30초 후 재확인 "
                    "| 기준 평가금액은 유효한 양수 값이 확인될 때까지 설정하지 않음"
                )
                return _get_cached()

            empty_backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
            if isinstance(empty_backoffs, dict):
                empty_backoffs = dict(empty_backoffs)
                empty_backoffs.pop(mode, None)
                LIVE_CONFIG["_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL"] = empty_backoffs

            hold_keys = list(holdings.keys())
            log_key = f"KOR_{total_eval:.0f}_{cash:.0f}_{hold_keys}"
            if force or LIVE_CONFIG.get("_LAST_BAL_LOG_KOR") != log_key:
                LIVE_CONFIG["_LAST_BAL_LOG_KOR"] = log_key
                log_to_file(f"📊 [KOR] 잔고 조회 완료: total={total_eval:,.0f}원, cash={cash:,.0f}원, holdings={hold_keys}")

        BALANCE_CACHE[mode] = {
            "timestamp": time.time(),
            "total_eval": total_eval,
            "cash": cash,
            "holdings": holdings,
        }
        return total_eval, cash, holdings

    except Exception as e:
        log_to_file(f"❌ [{mode}] 계좌 잔고 조회 예외: {e}")
        return _get_cached()


def account_balance(mode=None, force=False):
    """Serialized public wrapper for the rate-limited account-ledger query."""
    with BALANCE_QUERY_LOCK:
        return _account_balance_impl(mode=mode, force=force)


def _get_position_snapshot(mode, ticker):
    """주문 전 캐시된 KIS 잔고에서 보유수량/평단/예수금을 읽는다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    cache = BALANCE_CACHE.get(mode, {}) or {}
    holdings = cache.get("holdings", {}) or {}
    info = holdings.get(ticker) or holdings.get(str(ticker).upper()) or {}
    return {
        "qty": float(info.get("qty", 0) or 0),
        "avg_price": float(info.get("avg_price", 0) or 0),
        "current_price": float(info.get("current_price", 0) or 0),
        "cash": float(cache.get("cash", 0) or 0),
        "total_eval": float(cache.get("total_eval", 0) or 0),
        "timestamp": float(cache.get("timestamp", 0) or 0),
    }


def capture_daily_equity_baseline(mode, force=True, reason="SESSION"):
    """시장별 거래일 시작시 KIS 실제 계좌 평가금액을 손실한도 기준값으로 고정한다."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return 0.0
    session = f"{mode}:{_session_date(mode)}"
    baseline_map = LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}
    session_map = LIVE_CONFIG.get("DAILY_EQUITY_SESSION") or {}
    existing = float(baseline_map.get(mode, 0) or 0)
    if existing > 0 and session_map.get(mode) == session:
        return existing
    try:
        retry_map = LIVE_CONFIG.get("_EQUITY_BASELINE_RETRY_AFTER") or {}
        retry_until = float(retry_map.get(mode, 0) or 0) if isinstance(retry_map, dict) else 0.0
        if time.time() < retry_until:
            return 0.0
    except (TypeError, ValueError):
        pass
    try:
        total_eval, _, _ = account_balance(mode=mode, force=force)
        total_eval = float(total_eval or 0)
        if total_eval <= 0:
            # Repeatedly asking the account ledger for the same unavailable value
            # is what previously caused one error/log per main-loop iteration.
            retry_map = LIVE_CONFIG.get("_EQUITY_BASELINE_RETRY_AFTER") or {}
            retry_map = dict(retry_map)
            retry_map[mode] = time.time() + 30.0
            LIVE_CONFIG["_EQUITY_BASELINE_RETRY_AFTER"] = retry_map
            log_to_file(
                f"⚠️ [EQUITY] {mode} 기준 평가금액을 가져오지 못함 → 기준값 미설정 "
                "| 30초 대기 후 다시 확인"
            )
            return 0.0
        retry_map = LIVE_CONFIG.get("_EQUITY_BASELINE_RETRY_AFTER") or {}
        if isinstance(retry_map, dict):
            retry_map = dict(retry_map)
            retry_map.pop(mode, None)
            LIVE_CONFIG["_EQUITY_BASELINE_RETRY_AFTER"] = retry_map
        baseline_map[mode] = total_eval
        session_map[mode] = session
        reason_map = LIVE_CONFIG.get("DAILY_EQUITY_BASELINE_REASON") or {}
        reason_map[mode] = str(reason or "SESSION")
        baseline_ts_map = LIVE_CONFIG.get("DAILY_EQUITY_BASELINE_TS") or {}
        baseline_ts_map[mode] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat()
        LIVE_CONFIG["DAILY_EQUITY_BASELINE"] = baseline_map
        LIVE_CONFIG["DAILY_EQUITY_BASELINE_REASON"] = reason_map
        LIVE_CONFIG["DAILY_EQUITY_BASELINE_TS"] = baseline_ts_map
        LIVE_CONFIG["DAILY_EQUITY_SESSION"] = session_map
        current_map = LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}
        loss_map = LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}
        current_map[mode] = total_eval
        loss_map[mode] = 0.0
        LIVE_CONFIG["DAILY_EQUITY_CURRENT"] = current_map
        LIVE_CONFIG["DAILY_EQUITY_LOSS_PCT"] = loss_map
        money = ("₩" + format(total_eval, ",.0f")) if mode == "KOR" else ("$" + format(total_eval, ",.2f"))
        log_to_all(COL_SUMM, f"📌 [EQUITY BASELINE] {mode} 거래일 기준 평가금액 = {money} | {reason}")
        return total_eval
    except Exception as e:
        log_to_file(f"⚠️ [EQUITY] {mode} 기준값 설정 실패: {e}")
        return 0.0


def update_daily_equity_risk(mode=None, force=False, reason="MONITOR"):
    """KIS 실제 계좌 평가금액 기준 일일 손실률을 계산하고 한도 초과시 당일 셧다운한다."""
    global TRADING_SHUTDOWN_TODAY, TODAY_CUMULATIVE_LOSS_PCT
    mode = str(mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return {"mode":mode,"baseline":0.0,"current":0.0,"loss_pct":0.0,"limit_pct":abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT",1.5) or 1.5)),"shutdown":TRADING_SHUTDOWN_TODAY}
    # ★ 9.20.10: Equity risk는 각 시장의 정규장 시간에만 감시한다.
    # USA는 KST 오전(뉴욕 전일 저녁/장마감 후)에 계좌 조회를 반복하지 않는다.
    # 정규장 시작 전에는 baseline도 만들지 않고, monitor 로그도 남기지 않는다.
    if not force:
        if mode == "KOR":
            now_kor = _as_kst_datetime()
            kor_sec = (
                now_kor.hour * 3600
                + now_kor.minute * 60
                + now_kor.second
            )
            if not (9 * 3600 <= kor_sec <= 15 * 3600 + 30 * 60):
                return {
                    "mode": mode,
                    "baseline": float((LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get(mode, 0) or 0),
                    "current": float((LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}).get(mode, 0) or 0),
                    "loss_pct": float((LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}).get(mode, 0) or 0),
                    "limit_pct": abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5) or 1.5)),
                    "shutdown": TRADING_SHUTDOWN_TODAY,
                    "monitor_closed": True,
                }
        elif mode == "USA":
            now_kst = _as_kst_datetime()
            usa_open_kst, usa_close_kst = _usa_regular_session_bounds_kst(now_kst)
            if not (usa_open_kst <= now_kst <= usa_close_kst):
                return {
                    "mode": mode,
                    "baseline": float((LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get(mode, 0) or 0),
                    "current": float((LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}).get(mode, 0) or 0),
                    "loss_pct": float((LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}).get(mode, 0) or 0),
                    "limit_pct": abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5) or 1.5)),
                    "shutdown": TRADING_SHUTDOWN_TODAY,
                    "monitor_closed": True,
                }

    now_ts = time.time()
    last_map = LIVE_CONFIG.get("DAILY_EQUITY_LAST_SAMPLE_TS") or {}
    interval = max(10.0, float(LIVE_CONFIG.get("DAILY_EQUITY_SAMPLE_INTERVAL_SEC",30) or 30))
    if not force and now_ts - float(last_map.get(mode,0) or 0) < interval:
        baseline=float((LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get(mode,0) or 0)
        current=float((LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}).get(mode,baseline) or baseline)
        loss=float((LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}).get(mode,0) or 0)
        return {"mode":mode,"baseline":baseline,"current":current,"loss_pct":loss,"limit_pct":abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT",1.5) or 1.5)),"shutdown":TRADING_SHUTDOWN_TODAY}
    baseline=float((LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get(mode,0) or 0)
    # ★ 9.20.9: 거래일/정규장 시작 전에는 AUTO_INIT으로 기준값을 만들지 않는다.
    # 이전에는 00:31 또는 장중 재시작 직후의 현재 Equity가 기준값으로 잡혀
    # 실제 장 시작 Equity보다 낮은 기준값으로 손실률을 계산하는 문제가 있었다.
    # 기준값은 main loop의 세션 시작 캡처에서 1회만 생성한다.
    if baseline <= 0:
        return {
            "mode": mode,
            "baseline": 0.0,
            "current": 0.0,
            "loss_pct": 0.0,
            "limit_pct": abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT",1.5) or 1.5)),
            "shutdown": TRADING_SHUTDOWN_TODAY,
            "baseline_pending": True,
        }
    try:
        total_eval, _, _ = account_balance(mode=mode, force=force)
        current=float(total_eval or 0)
    except Exception:
        current=0.0
    if current <= 0:
        return {"mode":mode,"baseline":baseline,"current":0.0,"loss_pct":0.0,"limit_pct":abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT",1.5) or 1.5)),"shutdown":TRADING_SHUTDOWN_TODAY}
    loss=max(0.0,(baseline-current)/baseline*100.0)
    current_map=LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}
    loss_map=LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}
    current_map[mode]=current
    loss_map[mode]=loss
    last_map[mode]=now_ts
    LIVE_CONFIG["DAILY_EQUITY_CURRENT"]=current_map
    LIVE_CONFIG["DAILY_EQUITY_LOSS_PCT"]=loss_map
    LIVE_CONFIG["DAILY_EQUITY_LAST_SAMPLE_TS"]=last_map
    TODAY_CUMULATIVE_LOSS_PCT=loss
    limit_pct=abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT",1.5) or 1.5))
    was_shutdown=bool(TRADING_SHUTDOWN_TODAY)
    if loss >= limit_pct:
        TRADING_SHUTDOWN_TODAY=True
        if not was_shutdown:
            base_text=("₩" + format(baseline,",.0f")) if mode=="KOR" else ("$" + format(baseline,",.2f"))
            cur_text=("₩" + format(current,",.0f")) if mode=="KOR" else ("$" + format(current,",.2f"))
            baseline_reason = str(
                (LIVE_CONFIG.get("DAILY_EQUITY_BASELINE_REASON") or {}).get(mode, "")
                or ""
            )
            baseline_label = (
                "장 시작 기준 Equity"
                if baseline_reason in ("KOR_OPEN_SESSION", "USA_OPEN_SESSION")
                else "자동매매 시작 기준 Equity"
            )
            try:
                _, cash_now, holdings_now = account_balance(mode=mode, force=False)
            except Exception:
                cash_now, holdings_now = 0.0, {}
            holdings_market_value = 0.0
            holdings_unrealized_pnl = 0.0
            holding_lines = []
            for _ticker, _item in (holdings_now or {}).items():
                try:
                    _qty = float(_item.get("qty", 0) or 0)
                    _avg = float(_item.get("avg_price", 0) or 0)
                    _px = float(_item.get("current_price", 0) or 0)
                    _mv = _qty * _px if _qty > 0 and _px > 0 else 0.0
                    _pnl = (_px - _avg) * _qty if _qty > 0 and _avg > 0 and _px > 0 else 0.0
                    holdings_market_value += _mv
                    holdings_unrealized_pnl += _pnl
                    if _qty > 0:
                        _sign = "+" if _pnl >= 0 else ""
                        _unit = "$" if mode == "USA" else "₩"
                        holding_lines.append(f"  - {_ticker}: {_qty:g}주 | 현재 {_unit}{_px:,.2f} | 평가손익 {_sign}{_unit}{_pnl:,.2f}")
                except Exception:
                    continue
            diff = current - baseline
            unit = "$" if mode == "USA" else "₩"
            fmt = ",.2f" if mode == "USA" else ",.0f"
            diff_text = unit + format(diff, fmt)
            cash_text = unit + format(float(cash_now or 0), fmt)
            mv_text = unit + format(holdings_market_value, fmt)
            pnl_text = unit + format(holdings_unrealized_pnl, fmt)
            baseline_ts = str((LIVE_CONFIG.get("DAILY_EQUITY_BASELINE_TS") or {}).get(mode, "") or "")
            trade_count = int(TODAY_TRADE_COUNT or 0)
            reason_detail = "보유종목 평가금액 변동 가능성" if holdings_now else "현금/계좌 평가금액 변동 확인 필요"
            msg = (
                "🚫 [EQUITY SHUTDOWN] 당일 자동매매 중단\n"
                f"• 시장: {mode}\n"
                f"• {baseline_label}: {base_text}\n"
                f"• 현재 Equity: {cur_text}\n"
                f"• Equity 변화: {diff_text}\n"
                f"• 계좌 평가손실률: {loss:.2f}% ≥ {limit_pct:.2f}%\n"
                f"• 현금: {cash_text} | 보유 평가액: {mv_text}\n"
                f"• 보유종목 평가손익: {pnl_text}\n"
                f"• 당일 매매 횟수: {trade_count}회\n"
                f"• 기준 시각: {baseline_ts or '미기록'}\n"
                f"• 진단: {reason_detail}\n"
                + ("• 보유내역:\n" + "\n".join(holding_lines) + "\n" if holding_lines else "")
                + "• 기준: KIS 실제 계좌 평가금액\n"
                + "• 해제: /reset"
            )
            log_to_all(COL_SUMM, msg)
            try:
                send_telegram_message(msg)
            except Exception:
                pass
    if loss > 0:
        last_log=LIVE_CONFIG.get("_LAST_EQUITY_LOG_PCT") or {}
        if force or last_log.get(mode) is None or abs(loss-float(last_log.get(mode,0) or 0)) >= 0.10:
            last_log[mode]=loss
            LIVE_CONFIG["_LAST_EQUITY_LOG_PCT"]=last_log
            cur_text=("₩" + format(current,",.0f")) if mode=="KOR" else ("$" + format(current,",.2f"))
            base_log_text = ("₩" + format(baseline,",.0f")) if mode == "KOR" else ("$" + format(baseline,",.2f"))
            log_to_file(f"📉 [EQUITY] {mode} 기준={base_log_text} 현재={cur_text} 손실률={loss:.2f}%/{limit_pct:.2f}% | {reason}")
    return {"mode":mode,"baseline":baseline,"current":current,"loss_pct":loss,"limit_pct":limit_pct,"shutdown":TRADING_SHUTDOWN_TODAY}


def _format_usa_gap_data_context():
    """Show the last KIS sample as stale context, never as a live GAP quote."""
    now_kst = _as_kst_datetime()
    state_map = LIVE_CONFIG.get("_EMA520_CROSS_STATE") or {}
    usa_state = state_map.get("USA") if isinstance(state_map, dict) else {}
    usa_state = usa_state if isinstance(usa_state, dict) else {}
    bar_key = str(usa_state.get("last_bar_key") or "").strip()
    if bar_key:
        try:
            digits = re.sub(r"\D", "", bar_key)[:12]
            bar_ny = datetime.strptime(digits, "%Y%m%d%H%M").replace(tzinfo=ZoneInfo("America/New_York"))
            bar_kst = bar_ny.astimezone(ZoneInfo("Asia/Seoul"))
            bar_text = "마지막 완료 KIS 1분봉=NY " + bar_ny.strftime("%Y-%m-%d %H:%M") + " / KST " + bar_kst.strftime("%Y-%m-%d %H:%M")
        except (TypeError, ValueError, OverflowError):
            bar_text = "마지막 완료 KIS 1분봉=" + bar_key + " (NY 기준 키)"
    else:
        bar_text = "마지막 완료 KIS 1분봉=확인 가능한 기록 없음"
    quote = USA_LIVE_QUOTE.get(USA_LEV) or {}
    try:
        quote_price = float(quote.get("price") or 0.0)
        quote_ts = float(quote.get("ts") or 0.0)
    except (TypeError, ValueError):
        quote_price, quote_ts = 0.0, 0.0
    if quote_price > 0 and quote_ts > 0:
        quote_kst = datetime.fromtimestamp(quote_ts, tz=ZoneInfo("Asia/Seoul"))
        age_minutes = max(0.0, (now_kst.timestamp() - quote_ts) / 60.0)
        quote_text = (
            "마지막 KIS 조회가=$" + format(quote_price, ",.4f")
            + " | 조회=" + quote_kst.strftime("%H:%M:%S") + " KST"
            + " | 경과=" + format(age_minutes, ".1f") + "분 (실시간 아님)"
        )
    else:
        quote_text = "마지막 KIS 조회가=미확인"
    return bar_text + " | " + quote_text

def _usa_exchange_for_ticker(ticker):
    """Return the KIS overseas exchange code saved from the account ledger."""
    ticker = str(ticker or "").upper().strip()
    exchange_map = LIVE_CONFIG.get("_USA_TICKER_EXCHANGE_MAP") or {}
    exchange = str(exchange_map.get(ticker) or "").upper().strip()
    if exchange in ("NASD", "NYSE", "AMEX"):
        return exchange
    return "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"


def fetch_current_price(ticker, mode="KOR"):
    headers = build_headers("FHKST01010100" if mode == "KOR" else "HHDFS00000300")
    if not headers:
        return 0.0

    ticker_clean = str(ticker).upper().strip()
    if mode == "USA" and ticker_clean.isdigit():
        return 0.0

    usa_session = get_usa_session() if mode == "USA" else ""
    if mode == "USA" and usa_session == "GAP":
        log_event_keepalive(
            "USA_GAP_QUOTE_UNAVAILABLE_" + ticker_clean,
            "🕒 [USA GAP QUOTE] " + ticker_clean
            + " | GAP 구간에는 새 KIS 실시간가를 조회하지 않음"
            + " | " + _format_usa_gap_data_context(),
            interval_sec=300,
        )
        return 0.0

    if mode == "KOR":
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-price"
        params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker_clean}
    else:
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/price"

        # 9.28.14: KIS 미국주식 주간거래(DAY)는 정규 AMEX 코드(AMS)가 아니라
        # 주간거래용 AMEX 코드(BAA)를 사용해야 한다.
        # 기존에는 10:00~17:00 KST에도 AMS를 조회하여 전 미국 정규장 종가
        # (예: SOXL 151.45)가 현재가처럼 잘못 표시될 수 있었다.
        # DAY 세션에서는 BAA, 그 외 미국 세션에서는 기존 AMS/NAS를 사용한다.
        _ticker_exchange = _usa_exchange_for_ticker(ticker_clean)
        if _ticker_exchange == "AMEX":
            excd = "BAA" if usa_session == "DAY" else "AMS"
        else:
            excd = {"NYSE": "NYS", "NASD": "NAS"}.get(_ticker_exchange, "NAS")
        params = {"AUTH": "", "EXCD": excd, "SYMB": ticker_clean}

        # Data-thread polls every 2s, but multiple consumers may ask the same
        # ticker within one cycle. Reuse a very fresh quote to avoid duplicate REST calls.
        cache_key = (ticker_clean, excd)
        cached_quote = USA_LIVE_QUOTE.get(f"_QUOTE_CACHE_{cache_key}")
        cache_ttl = 0.8 if ticker_clean in (USA_LEV, USA_INV) else 1.0
        if isinstance(cached_quote, dict):
            cache_age = time.time() - float(cached_quote.get("ts", 0.0) or 0.0)
            if 0.0 <= cache_age <= cache_ttl and float(cached_quote.get("price", 0.0) or 0.0) > 0:
                # Keep the latest quote timestamp fresh for the observation-only early-warning loop.
                USA_LIVE_QUOTE[ticker_clean] = {
                    "price": float(cached_quote["price"]),
                    "tvol": cached_quote.get("tvol"),
                    "prior_close": cached_quote.get("prior_close"),
                    "day_change_pct": cached_quote.get("day_change_pct"),
                    "day_change_source": cached_quote.get("day_change_source"),
                    "ts": time.time(),
                }
                return float(cached_quote["price"])

    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") == "0":
            out = res.get("output", {})
            raw_val = out.get("stck_prpr") if mode == "KOR" else out.get("last")
            if raw_val is not None:
                clean_val = str(raw_val).replace(",", "").strip()
                if clean_val:
                    price_value = float(clean_val)

                    # KIS 해외주식 현재가(HHDFS00000300)는 tvol=당일 누적거래량을 제공한다.
                    # 매 분 조회한 누적값의 차이로 1분 거래량을 복원한다.
                    if mode == "USA":
                        raw_tvol = out.get("tvol")
                        try:
                            tvol = float(str(raw_tvol).replace(",", "").strip()) if raw_tvol is not None else None
                        except Exception:
                            tvol = None
                        # KIS overseas quote: base=prior close, rate=daily change percentage.
                        # Prefer the API's daily rate; calculate from last/base only as fallback.
                        prior_close = 0.0
                        try:
                            prior_close = float(
                                str(out.get("base") or "").replace(",", "").strip() or 0.0
                            )
                        except (TypeError, ValueError):
                            prior_close = 0.0
                        day_change_pct = None
                        day_change_source = ""
                        raw_day_rate = out.get("rate")
                        if raw_day_rate not in (None, ""):
                            try:
                                day_change_pct = float(
                                    str(raw_day_rate).replace(",", "").replace("%", "").strip()
                                )
                                day_change_source = "KIS rate"
                            except (TypeError, ValueError):
                                day_change_pct = None
                        if day_change_pct is None and prior_close > 0:
                            day_change_pct = ((price_value / prior_close) - 1.0) * 100.0
                            day_change_source = "last/base 계산"
                        quote_ts = time.time()
                        USA_LIVE_QUOTE[ticker_clean] = {
                            "price": price_value,
                            "tvol": tvol,
                            "prior_close": prior_close if prior_close > 0 else None,
                            "day_change_pct": day_change_pct,
                            "day_change_source": day_change_source,
                            "ts": quote_ts,
                        }
                        USA_LIVE_QUOTE[f"_QUOTE_CACHE_{(ticker_clean, excd)}"] = {
                            "price": price_value,
                            "tvol": tvol,
                            "prior_close": prior_close if prior_close > 0 else None,
                            "day_change_pct": day_change_pct,
                            "day_change_source": day_change_source,
                            "ts": quote_ts,
                            "excd": excd,
                        }

                        # 11.20.23: Observe existing fresh KIS snapshots only. No extra REST request,
                        # EMA/QUANT mutation, or automatic order is permitted from FLOW alerts.
                        if ticker_clean in ("SOXL", "SOXS") and tvol is not None and usa_session == "REGULAR":
                            try:
                                _flow_event = SMART_MONEY_FLOW_DETECTOR.update(
                                    ticker=ticker_clean,
                                    price=price_value,
                                    cumulative_volume=tvol,
                                    timestamp=quote_ts,
                                    session=usa_session,
                                )
                                if _flow_event:
                                    _flow_current_direction = resolve_telegram_final_direction(
                                        market="USA",
                                        current_mode=(
                                            LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""
                                        ),
                                        final_direction=(
                                            LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")
                                            or LIVE_CONFIG.get("TREND_DIRECTION")
                                        ),
                                        usa_last_direction=LIVE_CONFIG.get(
                                            "_USA_LAST_DIRECTIONAL_SIGNAL"
                                        ),
                                    )
                                    _flow_header = format_flow_watch_header(
                                        _flow_current_direction,
                                        _flow_event.get("direction"),
                                        _flow_event.get("ticker"),
                                    )
                                    _flow_type = str(_flow_event.get("event_type") or "").upper().strip()
                                    _flow_interpretations = {
                                        "BUY_PRESSURE": "매수 방향 틱이 우세하고 가격도 상승 기준을 넘어섰습니다. 단기 매수 압력이 가격에 반영되는 모습입니다.",
                                        "BUY_ABSORPTION": "매수 방향 틱은 우세하지만 가격 상승 반응은 기준에 못 미칩니다. 매수 물량이 관측되지만 가격이 따라오지 않는 흡수 가능성으로 봅니다.",
                                        "SELL_PRESSURE": "매도 방향 틱이 우세하고 가격도 하락 기준을 넘어섰습니다. 단기 매도 압력이 가격에 반영되는 모습입니다.",
                                        "SELL_ABSORPTION": "매도 방향 틱은 우세하지만 가격 하락 반응은 기준에 못 미칩니다. 매도 물량에도 가격 하락이 제한되는 흡수 가능성으로 봅니다.",
                                        "VOLUME_SURGE_UNCONFIRMED": "거래량은 급증했지만 한쪽 방향 비중 또는 방향 분류 가능 물량이 충분하지 않아 매수·매도 방향은 판단하지 않습니다.",
                                    }
                                    _flow_interpretation = _flow_interpretations.get(
                                        _flow_type, "거래량과 가격 틱에서 단기 수급 변화를 감지했습니다."
                                    )
                                    _flow_message = (
                                        f"{_flow_header}\n"
                                        f"• 탐지: {_flow_event['label']}\n"
                                        f"• 해석: {_flow_interpretation}\n"
                                        f"• 최근 30초 거래량: {_flow_event['volume_30s']:,.0f}주 "
                                        f"(평소 대비 {_flow_event['relative_volume']:.1f}배)\n"
                                        f"• 가격 변화: {_flow_event['price_change_pct']:+.3f}% "
                                        f"(가격 반응 기준 ±{SmartMoneyFlowDetector.MIN_PRICE_RESPONSE_PCT:.3f}%)\n"
                                        f"• 틱 기준 매수/매도 비중: {_flow_event['buy_ratio'] * 100:.1f}% / "
                                        f"{_flow_event['sell_ratio'] * 100:.1f}% "
                                        f"(방향 분류 가능 {_flow_event['directional_coverage'] * 100:.1f}%)\n"
                                        f"• 현재가: USD {_flow_event['price']:.4f} | 세션: REGULAR (뉴욕 정규장)\n"
                                        f"• 감지 기준: 최근 {SmartMoneyFlowDetector.SHORT_WINDOW_SEC:.0f}초 거래량 ≥{SmartMoneyFlowDetector.MIN_WINDOW_VOLUME:,.0f}주 "
                                        f"& 평소 대비 ≥{SmartMoneyFlowDetector.MIN_RELATIVE_VOLUME:.1f}배\n"
                                        f"  └ 방향 분류 가능 ≥{SmartMoneyFlowDetector.MIN_DIRECTIONAL_COVERAGE * 100:.0f}% | 한쪽 틱 비중 ≥{SmartMoneyFlowDetector.MIN_DIRECTIONAL_RATIO * 100:.0f}%\n"
                                        f"  └ 동일 이벤트 {_flow_event.get('confirmation_count', 2)}/{_flow_event.get('required_confirmation_count', 2)}회 연속 확인 | 기준 거래량은 직전 {SmartMoneyFlowDetector.BASELINE_WINDOW_SEC:.0f}초 평균\n"
                                        "• 틱 분류 방법: 가격 상승 틱은 매수, 하락 틱은 매도로 추정하며 가격 변화 없는 거래량은 방향 비중에서 제외\n"
                                        "• 관찰 전용: EMA20/QUANT 방향, 진입 필터 및 자동주문에 영향 없음\n"
                                        "• 주의: 실제 공격적 매수·매도 체결량이나 기관 수급, L2 호가를 직접 확인한 데이터가 아닙니다."
                                    )
                                    log_to_file(_flow_message.replace("\n", " | "))
                                    send_telegram_message(_flow_message)
                            except Exception as _flow_error:
                                log_event_keepalive(
                                    f"SMART_MONEY_FLOW_ERROR_{ticker_clean}",
                                    f"⚠️ [SMART MONEY FLOW] {ticker_clean} 감지 실패: "
                                    f"{type(_flow_error).__name__}: {_flow_error}",
                                    interval_sec=120,
                                )

                        # 11.21.05: Independent multi-minute accumulation observer.
                        # Reuses this KIS quote snapshot; it never changes QUANT or orders.
                        if ticker_clean in ("SOXL", "SOXS") and tvol is not None:
                            try:
                                _accumulation_event = ACCUMULATION_ENGINE.update(
                                    ticker=ticker_clean,
                                    price=price_value,
                                    cumulative_volume=tvol,
                                    timestamp=quote_ts,
                                    session=usa_session,
                                )
                                if _accumulation_event:
                                    _accumulation_current_direction = resolve_telegram_final_direction(
                                        market="USA",
                                        current_mode=(LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""),
                                        final_direction=(
                                            LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")
                                            or LIVE_CONFIG.get("TREND_DIRECTION")
                                        ),
                                        usa_last_direction=LIVE_CONFIG.get("_USA_LAST_DIRECTIONAL_SIGNAL"),
                                    )
                                    _accumulation_current_icon = {
                                        "BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "🟡"
                                    }.get(str(_accumulation_current_direction or "NEUTRAL").upper().strip(), "⚪")
                                    _accumulation_icon = (
                                        "🟢" if _accumulation_event["direction"] == "BULLISH"
                                        else "🔴" if _accumulation_event["direction"] == "BEARISH"
                                        else "🟡"
                                    )
                                    _accumulation_type = str(_accumulation_event.get("event_type") or "").upper().strip()
                                    _accumulation_score_parts = _accumulation_event.get("score_breakdown") or {}
                                    _accumulation_imbalance_label = (
                                        "매수 우위" if _accumulation_type == "ACCUMULATION_CANDIDATE"
                                        else "매도 우위" if _accumulation_type == "DISTRIBUTION_CANDIDATE"
                                        else "방향 편중 미확인"
                                    )
                                    _accumulation_position = float(_accumulation_event.get("price_position", 0.5) or 0.0) * 100.0
                                    _accumulation_interpretations = {
                                        "ACCUMULATION_CANDIDATE": "최근 3분 거래량이 평소보다 늘고 매수 방향 틱이 우세합니다. 가격 하락이 제한되고 있어 매집 후보로 관찰합니다.",
                                        "DISTRIBUTION_CANDIDATE": "최근 3분 거래량이 평소보다 늘고 매도 방향 틱이 우세합니다. 가격이 관찰 구간의 하단 쪽에 머물러 상승이 제한되는 분산 후보로 관찰합니다.",
                                        "ABSORPTION_CANDIDATE": "거래량과 가격 안정 조건은 충족했지만 매수·매도 한쪽의 우위가 뚜렷하지 않습니다. 수급 방향을 특정하지 않는 흡수 가능성 후보입니다.",
                                    }
                                    _accumulation_interpretation = _accumulation_interpretations.get(
                                        _accumulation_type, "거래량과 가격 안정 조건에서 매집·분산 후보를 감지했습니다."
                                    )
                                    _accumulation_directional_text = (
                                        f"매수 {_accumulation_event['buy_ratio'] * 100:.1f}% (기준 ≥{AccumulationEngine.MIN_DIRECTIONAL_RATIO * 100:.0f}%)"
                                        if _accumulation_type == "ACCUMULATION_CANDIDATE" else
                                        f"매도 {_accumulation_event['sell_ratio'] * 100:.1f}% (기준 ≥{AccumulationEngine.MIN_DIRECTIONAL_RATIO * 100:.0f}%)"
                                        if _accumulation_type == "DISTRIBUTION_CANDIDATE" else
                                        f"매수·매도 어느 쪽도 {AccumulationEngine.MIN_DIRECTIONAL_RATIO * 100:.0f}% 우위가 아니거나 방향 분류 가능 <{AccumulationEngine.MIN_DIRECTIONAL_COVERAGE * 100:.0f}%"
                                    )
                                    _accumulation_position_rule = (
                                        f"가격 위치 {_accumulation_position:.1f}% (기준 ≥{AccumulationEngine.MIN_ACCUMULATION_PRICE_POSITION * 100:.0f}%)"
                                        if _accumulation_type == "ACCUMULATION_CANDIDATE" else
                                        f"가격 위치 {_accumulation_position:.1f}% (분산 기준 ≤{(1.0 - AccumulationEngine.MIN_ACCUMULATION_PRICE_POSITION) * 100:.0f}%)"
                                        if _accumulation_type == "DISTRIBUTION_CANDIDATE" else
                                        f"가격 위치 {_accumulation_position:.1f}% (흡수 기준 ≥{AccumulationEngine.MIN_ABSORPTION_PRICE_POSITION * 100:.0f}%)"
                                    )
                                    _accumulation_price_change_rule = (
                                        f"가격변화 허용 {AccumulationEngine.MIN_ACCUMULATION_PRICE_CHANGE_PCT:+.2f}%~{AccumulationEngine.MAX_ACCUMULATION_PRICE_CHANGE_PCT:+.2f}%"
                                        if _accumulation_type == "ACCUMULATION_CANDIDATE" else
                                        f"가격변화 허용 {-AccumulationEngine.MAX_ACCUMULATION_PRICE_CHANGE_PCT:+.2f}%~{abs(AccumulationEngine.MIN_ACCUMULATION_PRICE_CHANGE_PCT):+.2f}%"
                                        if _accumulation_type == "DISTRIBUTION_CANDIDATE" else
                                        f"흡수 가격변화 {AccumulationEngine.MIN_ABSORPTION_PRICE_CHANGE_PCT:+.2f}%~{AccumulationEngine.MAX_ABSORPTION_PRICE_CHANGE_PCT:+.2f}% | 범위 ≤{AccumulationEngine.MAX_ABSORPTION_PRICE_RANGE_PCT:.2f}%"
                                    )
                                    _accumulation_score_label = (
                                        "매수 압력" if _accumulation_type == "ACCUMULATION_CANDIDATE"
                                        else "매도 압력" if _accumulation_type == "DISTRIBUTION_CANDIDATE"
                                        else "방향 불명"
                                    )
                                    _accumulation_message = (
                                        f"{_accumulation_current_icon} {_accumulation_icon} [ACCUMULATION WATCH] USA — {_accumulation_event['ticker']}\n"
                                        f"• 탐지: {_accumulation_event['label']}\n"
                                        f"• 해석: {_accumulation_interpretation}\n"
                                        f"• 매집/분산 평가점수: {_accumulation_event['score']}/100 (확률이 아닌 조건별 가중 점수)\n"
                                        f"  └ 점수 구성: 거래량 {_accumulation_score_parts.get('volume', 0):.1f}/25 | {_accumulation_score_label} {_accumulation_score_parts.get('imbalance', 0):.1f}/25\n"
                                        f"  └ 방향 분류 {_accumulation_score_parts.get('coverage', 0):.1f}/15 | 가격 안정 {_accumulation_score_parts.get('stability', 0):.1f}/20 | 가격 범위 압축 {_accumulation_score_parts.get('compression', 0):.1f}/15\n"
                                        f"• 최근 3분 거래량: {_accumulation_event['volume_3m']:,.0f}주 (직전 12분 기준 대비 {_accumulation_event['relative_volume']:.1f}배, 기준 ≥{AccumulationEngine.MIN_RELATIVE_VOLUME:.1f}배)\n"
                                        f"  └ 최근 3분 거래대금: ${_accumulation_event['recent_notional_usd']:,.0f} (기준 ≥${AccumulationEngine.MIN_WINDOW_NOTIONAL_USD:,.0f})\n"
                                        f"• 가격 변화/범위: {_accumulation_event['price_change_pct']:+.3f}% / {_accumulation_event['price_range_pct']:.3f}%\n"
                                        f"• 틱 기준 매수/매도: {_accumulation_event['buy_ratio'] * 100:.1f}% / {_accumulation_event['sell_ratio'] * 100:.1f}% "
                                        f"(방향 분류 가능 {_accumulation_event['directional_coverage'] * 100:.1f}%, 기준 ≥{AccumulationEngine.MIN_DIRECTIONAL_COVERAGE * 100:.0f}%)\n"
                                        f"  └ 판정 기준: {_accumulation_directional_text} | {_accumulation_price_change_rule} | 가격 범위 ≤{AccumulationEngine.MAX_PRICE_RANGE_PCT:.2f}% | {_accumulation_position_rule} (최근 3분 저가=0%, 고가=100%)\\n"
                                        f"  └ 동일 후보 {_accumulation_event.get('confirmation_count', AccumulationEngine.CONFIRMATION_COUNT)}/{AccumulationEngine.CONFIRMATION_COUNT}회 연속 확인\n"
                                        f"• 현재가: USD {_accumulation_event['price']:.4f} | 세션: {_accumulation_event['session']}\n"
                                        "• 관찰 전용: EMA20/QUANT 방향, 진입 필터, 보유수량 및 자동주문에 영향 없음\n"
                                        "• 주의: KIS 누적 거래량과 가격 틱으로 추정한 후보입니다. 실제 기관 매집·분산이나 공격적 체결/L2 호가를 증명하지 않습니다."
                                    )
                                    log_to_file(_accumulation_message.replace("\n", " | "))
                                    send_telegram_message(_accumulation_message)
                            except Exception as _accumulation_error:
                                log_event_keepalive(
                                    f"ACCUMULATION_ENGINE_ERROR_{ticker_clean}",
                                    f"⚠️ [ACCUMULATION ENGINE] {ticker_clean} 감지 실패: "
                                    f"{type(_accumulation_error).__name__}: {_accumulation_error}",
                                    interval_sec=120,
                                )

                    return price_value
    except Exception as e:
        log_to_file(f"❌ [PRICE] 현재가 조회 실패 ({ticker}): {e}")
    return 0.0


def _second_thursday(year, month):
    first_day = datetime(int(year), int(month), 1)
    offset = (3 - first_day.weekday()) % 7
    return first_day + timedelta(days=offset + 7)


def kospi200_front_fut_codes(now_kst=None):
    """Return dynamically calculated KOSPI200 front-quarter contract codes."""
    now = _as_kst_datetime(now_kst)
    codes = []
    for add_months in range(0, 25):
        total_month = now.month + add_months
        year = now.year + (total_month - 1) // 12
        month = (total_month - 1) % 12 + 1
        if month not in (3, 6, 9, 12):
            continue
        expiry = _second_thursday(year, month)
        if expiry.date() < now.date():
            continue
        if year <= 2025:
            legacy_letters = {2024: "V", 2025: "W"}
            letter = legacy_letters.get(year)
            if not letter:
                continue
            code = f"101{letter}{month:02d}"
        else:
            # KIS current contract format: A01 + last year digit + quarter month.
            code = f"A01{year % 10}{month:02d}"
        if code not in codes:
            codes.append(code)
        if len(codes) >= 3:
            break
    if codes:
        log_event_keepalive(
            "K200F_FRONT_CODES",
            f"✅ [K200F CODE] 자동 만기 탐색: {codes}",
            interval_sec=3600,
        )
    else:
        log_event_keepalive(
            "K200F_FRONT_CODES_UNAVAILABLE",
            "⚠️ [K200F CODE] 유효한 분기월물 계산 실패 — 고정 종목코드 사용 안 함",
            interval_sec=1800,
        )
    return codes


def _is_kor_business_date(date_value):
    if date_value.weekday() >= 5:
        return False
    return date_value.strftime("%Y-%m-%d") not in KOR_HOLIDAYS


def _previous_k200_night_session_date(ref_date):
    """Find the last KOSPI200 night session that had a valid cash-market date on both sides."""
    # KRX applies night-session holidays based on the session START date.
    # Therefore Friday 18:00 -> Saturday 06:00 is valid; Saturday itself
    # being a non-business day must not make us skip Friday night's data.
    candidate = ref_date - timedelta(days=1)
    for _ in range(15):
        if _is_kor_business_date(candidate):
            return candidate
        candidate -= timedelta(days=1)
    return None


def _fetch_k200_night_summary(code, ref_dt):
    """Get the last completed CM night-futures minute and its prior regular settlement."""
    try:
        base = CONFIG.get("URL_BASE")
        headers = build_headers("FHKIF03020200")
        if not base or not headers:
            return None

        query_date = _previous_k200_night_session_date(ref_dt.date())
        if query_date is None:
            return None
        time_url = f"{base}/uapi/domestic-futureoption/v1/quotations/inquire-time-fuopchartprice"
        time_params = {
            "FID_COND_MRKT_DIV_CODE": "CM",
            "FID_INPUT_ISCD": str(code),
            "FID_HOUR_CLS_CODE": "60",
            "FID_PW_DATA_INCU_YN": "Y",
            "FID_FAKE_TICK_INCU_YN": "N",
            "FID_INPUT_DATE_1": query_date.strftime("%Y%m%d"),
            "FID_INPUT_HOUR_1": "300000",
        }
        response = kis_request(
            "GET", time_url, headers=headers, params=time_params, timeout=6
        )
        data = response.json()
        rows = data.get("output2") or [] if str(data.get("rt_cd") or "") == "0" else []
        valid = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            price = _safe_float(row.get("futs_prpr"))
            if price <= 0:
                continue
            row_date = str(row.get("stck_bsop_date") or query_date.strftime("%Y%m%d"))
            row_time = str(row.get("stck_cntg_hour") or "")
            time_key = int(row_time) if len(row_time) == 6 and row_time.isdigit() else -1
            prev_close = _safe_float(row.get("futs_prdy_clpr"))
            valid.append((row_date, time_key, row_time, price, prev_close))
        if not valid:
            return None
        valid.sort(key=lambda item: (item[0], item[1]))
        _, _, last_time, night_close, row_prev_close = valid[-1]
        prev_close = row_prev_close if row_prev_close > 0 else 0.0

        # The F-session daily chart gives the prior regular settlement where available.
        daily_url = f"{base}/uapi/domestic-futureoption/v1/quotations/inquire-daily-fuopchartprice"
        daily_params = {
            "FID_COND_MRKT_DIV_CODE": "F",
            "FID_INPUT_ISCD": str(code),
            "FID_INPUT_DATE_1": query_date.strftime("%Y%m%d"),
            "FID_INPUT_DATE_2": query_date.strftime("%Y%m%d"),
            "FID_PERIOD_DIV_CODE": "D",
        }
        try:
            daily_response = kis_request(
                "GET", daily_url,
                headers=build_headers("FHKIF03020100"),
                params=daily_params, timeout=6,
            )
            daily_data = daily_response.json()
            daily_rows = (
                daily_data.get("output2") or []
                if str(daily_data.get("rt_cd") or "") == "0" else []
            )
            daily_valid = []
            for row in daily_rows if isinstance(daily_rows, list) else []:
                if not isinstance(row, dict):
                    continue
                daily_price = _safe_float(row.get("futs_prpr"))
                if daily_price > 0:
                    daily_valid.append((
                        str(row.get("stck_bsop_date") or ""), daily_price
                    ))
            if daily_valid:
                daily_valid.sort(key=lambda item: item[0])
                daily_date, prev_close = daily_valid[-1]
                log_event_keepalive(
                    "K200F_PREV_DAILY",
                    f"🔎 [K200F PREV] {code} 기준일={daily_date} 정규장 종가={prev_close:.2f}",
                    interval_sec=3600,
                )
        except Exception as daily_error:
            log_event_keepalive(
                "K200F_PREV_DAILY_ERROR",
                f"⚠️ [K200F PREV] 일봉 기준가 보정 실패: {type(daily_error).__name__}: {daily_error}",
                interval_sec=1800,
            )

        if prev_close <= 0:
            quote_url = f"{base}/uapi/domestic-futureoption/v1/quotations/inquire-price"
            quote_response = kis_request(
                "GET", quote_url,
                headers=build_headers("FHMIF10000000"),
                params={
                    "FID_COND_MRKT_DIV_CODE": "F",
                    "FID_INPUT_ISCD": str(code),
                },
                timeout=6,
            )
            quote_data = quote_response.json()
            quote_out = quote_data.get("output1")
            quote_out = quote_out if isinstance(quote_out, dict) else {}
            prev_close = _safe_float(quote_out.get("futs_prdy_clpr"))

        pt = night_close - prev_close if prev_close > 0 else 0.0
        pct = (pt / prev_close * 100.0) if prev_close > 0 else None
        result = {
            "price": night_close,
            "prev": prev_close,
            "pt": pt,
            "pct": pct,
            "time": last_time,
            "date": query_date.strftime("%Y%m%d"),
            "code": str(code),
        }
        log_event_keepalive(
            "K200F_NIGHT_CLOSE",
            f"🌙 [K200F NIGHT] {code} 야간마감={night_close:.2f} "
            f"기준가={prev_close:.2f} 변화={pt:+.2f}pt "
            f"({pct:+.2f}%)" if pct is not None else
            f"🌙 [K200F NIGHT] {code} 야간마감={night_close:.2f} 기준가 확인 대기",
            interval_sec=300,
        )
        return result
    except Exception as exc:
        log_event_keepalive(
            "K200F_NIGHT_QUERY_ERROR",
            f"⚠️ [K200F NIGHT] 조회 실패: {type(exc).__name__}: {exc}",
            interval_sec=900,
        )
        return None


def fetch_k200_futures_quote(now_kst=None):
    """Fetch context-only KOSPI200 futures: last night close, then 08:45 pre-open F quote."""
    now = _as_kst_datetime(now_kst)
    hhmm = now.hour * 100 + now.minute
    if now.weekday() >= 5 or now.strftime("%Y-%m-%d") in KOR_HOLIDAYS:
        return None
    if not (800 <= hhmm < 900):
        return None

    with K200F_PREOPEN_LOCK:
        codes = kospi200_front_fut_codes(now)
        if not codes:
            return None

        cache = LIVE_CONFIG.get("_KOR_K200F_NIGHT_SUMMARY_CACHE")
        if not isinstance(cache, dict) or cache.get("session_date") != now.strftime("%Y-%m-%d"):
            cache = {"session_date": now.strftime("%Y-%m-%d"), "by_code": {}}
        by_code = cache.get("by_code") or {}
        attempted_at = cache.get("attempted_at") or {}
        night_summary = None
        selected_code = ""
        for code in codes:
            candidate = by_code.get(code)
            if not isinstance(candidate, dict):
                last_attempt = _safe_float(attempted_at.get(code))
                if time.time() - last_attempt >= 60.0:
                    attempted_at[code] = time.time()
                    candidate = _fetch_k200_night_summary(code, now)
                    if candidate:
                        by_code[code] = dict(candidate)
            if isinstance(candidate, dict) and _safe_float(candidate.get("price")) > 0:
                night_summary = dict(candidate)
                selected_code = code
                break
        cache["by_code"] = by_code
        cache["attempted_at"] = attempted_at
        LIVE_CONFIG["_KOR_K200F_NIGHT_SUMMARY_CACHE"] = cache

        # Before 08:45 the cash-index futures day session has not opened.
        if hhmm < 845:
            if not night_summary:
                return None
            return {
                "price": _safe_float(night_summary.get("price")),
                "prev": _safe_float(night_summary.get("prev")),
                "pt": _safe_float(night_summary.get("pt")),
                "pct": night_summary.get("pct"),
                "night_close": _safe_float(night_summary.get("price")),
                "night_pct": night_summary.get("pct"),
                "code": selected_code,
                "session": "NIGHT_CLOSE",
                "market_div": "CM",
                "quote_time": night_summary.get("time"),
                "quote_date": night_summary.get("date"),
            }

        # From 08:45 to 09:00, read the live F-session futures quote.
        base = CONFIG.get("URL_BASE")
        url = f"{base}/uapi/domestic-futureoption/v1/quotations/inquire-price"
        headers = build_headers("FHMIF10000000")
        if not headers:
            return None
        for code in codes:
            try:
                response = kis_request(
                    "GET", url,
                    headers=headers,
                    params={
                        "FID_COND_MRKT_DIV_CODE": "F",
                        "FID_INPUT_ISCD": code,
                    },
                    timeout=6,
                )
                data = response.json()
                if str(data.get("rt_cd") or "") != "0":
                    continue
                out = data.get("output1")
                if not isinstance(out, dict):
                    continue
                price = _safe_float(out.get("futs_prpr") or out.get("prpr"))
                prev = _safe_float(out.get("futs_prdy_clpr") or out.get("prdy_clpr"))
                pt = _safe_float(out.get("futs_prdy_vrss"))
                pct = _safe_float(out.get("futs_prdy_ctrt"))
                if price <= 0:
                    continue
                if prev > 0:
                    if abs(pt) < 1e-12:
                        pt = price - prev
                    if abs(pct) < 1e-12:
                        pct = (price / prev - 1.0) * 100.0
                return {
                    "price": price,
                    "prev": prev,
                    "pt": pt,
                    "pct": pct if prev > 0 else None,
                    "night_close": _safe_float(night_summary.get("price")) if night_summary else None,
                    "night_pct": night_summary.get("pct") if night_summary else None,
                    "code": code,
                    "session": "PREOPEN_F",
                    "market_div": "F",
                }
            except Exception as exc:
                log_event_keepalive(
                    "K200F_PREOPEN_F_QUOTE_ERROR",
                    f"⚠️ [K200F PREOPEN] {code} 주간선물 조회 실패: {type(exc).__name__}: {exc}",
                    interval_sec=900,
                )
        if night_summary:
            return {
                "price": _safe_float(night_summary.get("price")),
                "prev": _safe_float(night_summary.get("prev")),
                "pt": _safe_float(night_summary.get("pt")),
                "pct": night_summary.get("pct"),
                "night_close": _safe_float(night_summary.get("price")),
                "night_pct": night_summary.get("pct"),
                "code": selected_code,
                "session": "NIGHT_CLOSE_FALLBACK",
                "market_div": "CM",
            }
        return None


def _kor_preopen_futures_window_change(history, minutes, latest_ts):
    samples = [
        item for item in (history or [])
        if isinstance(item, dict) and item.get("market_div") == "F"
    ]
    if len(samples) < 2:
        return None
    latest = samples[-1]
    latest_price = _safe_float(latest.get("price"))
    target_ts = float(latest_ts) - float(minutes) * 60.0
    base = None
    for item in reversed(samples[:-1]):
        stamp = _safe_float(item.get("ts"))
        if stamp <= target_ts:
            base = item
            break
    if not base:
        return None
    base_ts = _safe_float(base.get("ts"))
    base_price = _safe_float(base.get("price"))
    if (
        latest_price <= 0 or base_price <= 0
        or target_ts - base_ts > max(120.0, float(minutes) * 60.0 * 0.25)
        or latest_ts - base_ts < float(minutes) * 60.0 * 0.75
    ):
        return None
    return round((latest_price / base_price - 1.0) * 100.0, 4)


def collect_kor_premarket_futures_snapshot(now_kst=None):
    """Sample the overnight K200F close once, then the 08:45-08:59 F quote every 45s."""
    now = _as_kst_datetime(now_kst)
    if now.weekday() >= 5 or now.strftime("%Y-%m-%d") in KOR_HOLIDAYS:
        return None
    hhmm = now.hour * 100 + now.minute
    if not (800 <= hhmm < 900):
        return None

    session_date = now.strftime("%Y-%m-%d")
    now_ts = time.time()
    last_date = str(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_DATE") or "")
    last_ts = _safe_float(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_LAST_POLL_TS"))
    history = LIVE_CONFIG.get("_KOR_K200F_PREOPEN_HISTORY")
    history = history if isinstance(history, list) else []
    if last_date != session_date:
        history = []
        LIVE_CONFIG["_KOR_K200F_PREOPEN_HISTORY"] = history
        LIVE_CONFIG["_KOR_K200F_PREOPEN_DATE"] = session_date
        LIVE_CONFIG["_KOR_K200F_PREOPEN_LAST_POLL_TS"] = 0.0
        last_ts = 0.0

    latest_night = next(
        (
            item for item in reversed(history)
            if isinstance(item, dict) and item.get("session") == "NIGHT_CLOSE"
        ),
        None,
    )
    if hhmm < 845 and latest_night:
        return dict(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_SNAPSHOT") or latest_night)
    if hhmm >= 845 and now_ts - last_ts < 45.0:
        return dict(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_SNAPSHOT") or {}) or None

    LIVE_CONFIG["_KOR_K200F_PREOPEN_LAST_POLL_TS"] = now_ts
    quote = fetch_k200_futures_quote(now)
    if not isinstance(quote, dict) or _safe_float(quote.get("price")) <= 0:
        return None

    sample = {
        "ts": now_ts,
        "kst": now.strftime("%Y-%m-%d %H:%M:%S"),
        "session_date": session_date,
        "code": str(quote.get("code") or ""),
        "session": str(quote.get("session") or ""),
        "market_div": str(quote.get("market_div") or ""),
        "price": _safe_float(quote.get("price")),
        "prev": _safe_float(quote.get("prev")),
        "pct": quote.get("pct"),
        "night_close": quote.get("night_close"),
        "night_pct": quote.get("night_pct"),
        "quote_time": quote.get("quote_time"),
        "quote_date": quote.get("quote_date"),
    }
    if sample["session"] == "NIGHT_CLOSE" and latest_night:
        return dict(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_SNAPSHOT") or latest_night)

    if history:
        last = history[-1]
        if (
            isinstance(last, dict)
            and last.get("session") == sample["session"]
            and abs(_safe_float(last.get("price")) - sample["price"]) < 1e-12
            and now_ts - _safe_float(last.get("ts")) < 45.0
        ):
            return dict(LIVE_CONFIG.get("_KOR_K200F_PREOPEN_SNAPSHOT") or last)

    history.append(sample)
    LIVE_CONFIG["_KOR_K200F_PREOPEN_HISTORY"] = history[-50:]
    f_samples = [item for item in history if item.get("market_div") == "F"]
    latest_f = f_samples[-1] if f_samples else None
    overnight = latest_night or (
        sample if sample.get("session") == "NIGHT_CLOSE" else None
    )
    context = {
        "session_date": session_date,
        "futures_code": str((latest_f or sample).get("code") or ""),
        "futures_session": str((latest_f or sample).get("session") or ""),
        "futures_price": _safe_float((latest_f or sample).get("price")),
        "futures_pct": (
            _safe_float(latest_f.get("pct"))
            if latest_f and latest_f.get("pct") is not None else None
        ),
        "futures_overnight_pct": (
            _safe_float(overnight.get("night_pct", overnight.get("pct")))
            if overnight and overnight.get("night_pct", overnight.get("pct")) is not None else None
        ),
        "futures_preopen_change_5m_pct": _kor_preopen_futures_window_change(history, 5, now_ts),
        "futures_preopen_change_10m_pct": _kor_preopen_futures_window_change(history, 10, now_ts),
        "futures_as_of_kst": str((latest_f or sample).get("kst") or ""),
        "futures_history_count": len(history),
        "futures_contract": str((latest_f or sample).get("code") or ""),
        "futures_market_div": str((latest_f or sample).get("market_div") or ""),
        "futures_quote_date": str((latest_f or sample).get("quote_date") or ""),
    }
    LIVE_CONFIG["_KOR_K200F_PREOPEN_SNAPSHOT"] = context
    log_event_keepalive(
        "KOR_K200F_PREOPEN_SNAPSHOT",
        f"📡 [K200F PREOPEN] {context['futures_contract']} "
        f"| 세션={context['futures_session']} 현재={context['futures_price']:.2f} "
        f"| 주간선물대비={context['futures_pct'] if context['futures_pct'] is not None else 'N/A'}% "
        f"| 야간변화={context['futures_overnight_pct'] if context['futures_overnight_pct'] is not None else 'N/A'}% "
        f"| 5분={context['futures_preopen_change_5m_pct'] if context['futures_preopen_change_5m_pct'] is not None else 'N/A'}% "
        f"| 10분={context['futures_preopen_change_10m_pct'] if context['futures_preopen_change_10m_pct'] is not None else 'N/A'}%",
        interval_sec=45,
    )
    return context


def collect_kor_nxt_premarket_snapshot(now_kst=None):
    """Collect NXT 08:00-08:50 representative-stock quotes as KOR entry context only."""
    now = _as_kst_datetime(now_kst)
    if now.weekday() >= 5 or now.strftime("%Y-%m-%d") in KOR_HOLIDAYS:
        return None
    if not (dtime(8, 0) <= now.time().replace(tzinfo=None) < dtime(8, 50)):
        return None
    session_date = now.strftime("%Y-%m-%d")
    cache = LIVE_CONFIG.get("_KOR_NXT_PREMARKET_SNAPSHOT")
    cache_age = (
        time.time() - _safe_float(cache.get("captured_at_epoch"), 0.0)
        if isinstance(cache, dict) and str(cache.get("session_date") or "") == session_date
        else float("inf")
    )
    symbols = (
        ("005930", "삼성전자"), ("000660", "SK하이닉스"),
        ("005380", "현대차"), ("035420", "NAVER"),
    )
    with KOR_NXT_PREMARKET_LOCK:
        last_poll = _safe_float(LIVE_CONFIG.get("_KOR_NXT_PREMARKET_LAST_POLL_TS"), 0.0)
        now_epoch = time.time()
        if now_epoch - last_poll < 60.0 and cache_age < 180.0:
            return dict(cache)
        LIVE_CONFIG["_KOR_NXT_PREMARKET_LAST_POLL_TS"] = now_epoch
        quote_url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-price"
        headers = build_headers("FHKST01010100")
        quotes = []
        for ticker, label in symbols:
            try:
                response = kis_request(
                    "GET", quote_url, headers=headers,
                    params={"FID_COND_MRKT_DIV_CODE": "NX", "FID_INPUT_ISCD": ticker},
                    timeout=5,
                ).json()
                if str(response.get("rt_cd") or "") != "0":
                    continue
                output = response.get("output") or {}
                if not isinstance(output, dict):
                    continue
                price = _safe_float(output.get("stck_prpr"))
                prior_close = _safe_float(
                    output.get("stck_prdy_clpr")
                    or output.get("stck_sdpr")
                    or output.get("prdy_clpr")
                )
                change_pct = _safe_float(
                    output.get("stck_prdy_ctrt") or output.get("prdy_ctrt")
                )
                if change_pct is None and price > 0 and prior_close > 0:
                    change_pct = (price / prior_close - 1.0) * 100.0
                volume = _safe_float(
                    output.get("acml_vol") or output.get("cntg_vol"), 0.0
                )
                if price <= 0 or change_pct is None or volume <= 0:
                    continue
                quotes.append({
                    "ticker": ticker, "label": label, "price": price,
                    "prior_close": prior_close, "change_pct": float(change_pct),
                    "volume": volume,
                    "quote_time": str(output.get("stck_cntg_hour") or ""),
                })
            except Exception as exc:
                log_event_keepalive(
                    f"KOR_NXT_PREMARKET_QUOTE_{ticker}",
                    f"⚠️ [KOR NXT PREMARKET] {label} 조회 실패 "
                    f"| {type(exc).__name__}: {exc}",
                    interval_sec=300,
                )
        summary = summarize_nxt_premarket_quotes(quotes, min_symbols=3)
        snapshot = {
            "session_date": session_date, "captured_at_epoch": now_epoch,
            "captured_at_kst": now.strftime("%Y-%m-%d %H:%M:%S"),
            "nxt_ready": bool(summary.get("ready")),
            "nxt_direction": str(summary.get("direction") or "UNKNOWN"),
            "nxt_symbol_count": int(summary.get("symbol_count") or 0),
            "nxt_average_change_pct": summary.get("average_change_pct"),
            "nxt_advancing_ratio": summary.get("advancing_ratio"),
            "nxt_declining_ratio": summary.get("declining_ratio"),
            "nxt_quotes": quotes,
            "nxt_reason": str(summary.get("reason") or ""),
            "nxt_market_code": "NX",
        }
        LIVE_CONFIG["_KOR_NXT_PREMARKET_SNAPSHOT"] = snapshot
    log_event_keepalive(
        "KOR_NXT_PREMARKET_SNAPSHOT",
        f"📡 [KOR NXT PREMARKET] {snapshot['nxt_direction']} "
        f"| 유효 {snapshot['nxt_symbol_count']}/4 종목 "
        f"| 평균={snapshot['nxt_average_change_pct'] if snapshot['nxt_average_change_pct'] is not None else 'N/A'}% "
        f"| {snapshot['nxt_reason']}",
        interval_sec=60,
    )
    return snapshot


def _build_kor_preopen_context(session_date=None):
    """Merge only same-session KODEX200 auction and K200F futures context."""
    context = {}
    date_value = str(session_date or "").strip()
    gap = LIVE_CONFIG.get("_KOR_PREOPEN_GAP_SNAPSHOT")
    futures = LIVE_CONFIG.get("_KOR_K200F_PREOPEN_SNAPSHOT")
    nxt = LIVE_CONFIG.get("_KOR_NXT_PREMARKET_SNAPSHOT")
    if isinstance(gap, dict):
        gap_date = str(gap.get("session_date") or "")
        if not date_value or gap_date == date_value:
            context.update(gap)
    if isinstance(futures, dict):
        futures_date = str(futures.get("session_date") or "")
        if not date_value or futures_date == date_value:
            context.update(futures)
    if isinstance(nxt, dict):
        nxt_date = str(nxt.get("session_date") or "")
        if not date_value or nxt_date == date_value:
            context.update(nxt)
    if date_value and context:
        context["session_date"] = date_value
    return context


def _publish_kor_preopen_direction_context(preopen_context, now_kst=None):
    """Publish the pre-open KOR directional prior without enabling any order path."""
    if not isinstance(preopen_context, dict) or not preopen_context:
        return None
    now = _as_kst_datetime(now_kst)
    session_date = now.strftime("%Y-%m-%d")
    if str(preopen_context.get("session_date") or "") != session_date:
        return None

    classified = kor_vwap_classify_preopen_context(preopen_context)
    direction = str(classified.get("preopen_bias_direction") or "UNKNOWN").upper()
    strength = str(classified.get("preopen_bias_strength") or "UNKNOWN").upper()
    bias_status = str(classified.get("preopen_bias_status") or "UNAVAILABLE").upper()
    futures_direction = str(classified.get("preopen_futures_direction") or "UNKNOWN").upper()
    futures_score = _safe_float(classified.get("preopen_futures_vote_score"), 0.0)
    if direction in ("BULLISH", "BEARISH"):
        market_status = "PREOPEN_BIAS_WAIT_REGULAR_CONFIRMATION"
        reason = (
            f"장전 방향 후보 {direction} ({strength}) "
            f"| 근거={','.join(classified.get('preopen_bias_sources') or []) or '장전자료'} "
            "| 정규장 완료 3분봉 구조/BOS/VWAP 확인 대기 "
            "| 정규장 전 신규 주문 불가"
        )
    elif bias_status == "CONFLICT":
        market_status = "PREOPEN_CONTEXT_CONFLICT"
        reason = (
            "K200F 선물과 KODEX200 예상체결가 방향 상충 "
            "| 정규장 3분봉 구조/BOS 확인 후 방향 확정 "
            "| 정규장 전 신규 주문 불가"
        )
    else:
        market_status = "PREOPEN_CONTEXT_INCOMPLETE"
        reason = (
            "장전 데이터 방향 미확정 "
            "| K200F 야간/주간선물 및 KODEX200 예상체결가 추가 수집 "
            "| 정규장 전 신규 주문 불가"
        )

    by_mode = LIVE_CONFIG.setdefault("_DIRECTION_DECISION_BY_MODE", {})
    if not isinstance(by_mode, dict):
        by_mode = {}
        LIVE_CONFIG["_DIRECTION_DECISION_BY_MODE"] = by_mode
    record = dict(by_mode.get("KOR") or {})
    record.update({
        "market_direction": direction if direction in ("BULLISH", "BEARISH") else "NEUTRAL",
        "market_direction_source": "KOR_PREOPEN_FUTURES_AUCTION_CONTEXT",
        "market_direction_status": market_status,
        "market_direction_actionable": False,
        "context_direction": direction if direction in ("BULLISH", "BEARISH") else "NEUTRAL",
        "structure_direction": "NEUTRAL",
        "bos_direction": "NEUTRAL",
        "entry_direction": "NEUTRAL",
        "trade_direction": "NEUTRAL",
        "status": "WAIT",
        "source": "KOR_PREOPEN_FUTURES_AUCTION_CONTEXT",
        "reason": reason,
        "preopen_bias_direction": direction,
        "preopen_bias_strength": strength,
        "preopen_bias_status": bias_status,
        "preopen_gap_direction": classified.get("preopen_gap_direction"),
        "preopen_futures_direction": futures_direction,
        "preopen_futures_vote_score": futures_score,
        "preopen_futures_source": classified.get("preopen_futures_source"),
        "session_date": session_date,
        "updated_at": now.isoformat(),
    })
    by_mode["KOR"] = record

    log_event_keepalive(
        f"KOR_PREOPEN_DIRECTION_{direction}_{bias_status}_{futures_direction}",
        f"🧭 [KOR PREOPEN DIRECTION] 후보={direction}({strength}) "
        f"| 상태={bias_status} | K200F={futures_direction} score={futures_score:+.2f} "
        f"| KODEX200={classified.get('preopen_gap_direction')} "
        "| 3분봉/BOS 정규장 확인 전 주문 불가",
        interval_sec=60,
    )
    return record


def _capture_kor_preopen_gap_snapshot(now_kst=None):
    """Sample Samsung expected-auction price vs prior close during KST 08:59, even when AUTO is OFF."""
    try:
        now_kst = now_kst or datetime.now(ZoneInfo("Asia/Seoul"))
        if now_kst.weekday() >= 5:
            return None
        session_date = now_kst.strftime("%Y-%m-%d")
        if session_date in KOR_HOLIDAYS or now_kst.strftime("%H%M") != "0859":
            return None
        last_poll = float(LIVE_CONFIG.get("_KOR_PREOPEN_GAP_LAST_POLL_TS", 0.0) or 0.0)
        request_epoch = time.time()
        if request_epoch - last_poll < 15.0:
            return None
        LIVE_CONFIG["_KOR_PREOPEN_GAP_LAST_POLL_TS"] = request_epoch
        quote_url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-price"
        params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "005930"}
        quote_headers = build_headers("FHKST01010100")
        quote_res = kis_request("GET", quote_url, headers=quote_headers, params=params, timeout=5).json()
        if str(quote_res.get("rt_cd") or "") != "0":
            raise ValueError(f"Samsung prior-close quote failed: {quote_res.get('msg1') or quote_res.get('msg_cd')}")
        quote_out = quote_res.get("output") or {}
        prior_close = float(str(
            quote_out.get("stck_prdy_clpr")
            or quote_out.get("stck_sdpr")
            or quote_out.get("prdy_clpr")
            or "0"
        ).replace(",", "").strip() or 0)
        prior_close_source = "inquire-price.stck_prdy_clpr"

        # If the quote endpoint omits stck_prdy_clpr, use the documented daily-price
        # endpoint and select the most recent trading date strictly before today.
        if prior_close <= 0:
            daily_url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-daily-price"
            daily_headers = build_headers("FHKST01010400")
            daily_params = {
                "FID_COND_MRKT_DIV_CODE": "J",
                "FID_INPUT_ISCD": "005930",
                "FID_PERIOD_DIV_CODE": "D",
                "FID_ORG_ADJ_PRC": "0",
            }
            daily_res = kis_request(
                "GET", daily_url, headers=daily_headers, params=daily_params, timeout=5
            ).json()
            if str(daily_res.get("rt_cd") or "") != "0":
                raise ValueError(
                    "Samsung prior close unavailable from quote endpoint and daily-price fallback failed: "
                    f"{daily_res.get('msg1') or daily_res.get('msg_cd')}"
                )
            rows = daily_res.get("output") or []
            if isinstance(rows, dict):
                rows = [rows]
            today_key = session_date.replace("-", "")
            for daily_row in rows if isinstance(rows, list) else []:
                if not isinstance(daily_row, dict):
                    continue
                row_date = str(daily_row.get("stck_bsop_date") or "").strip()
                if not row_date or row_date >= today_key:
                    continue
                candidate_close = float(str(
                    daily_row.get("stck_clpr")
                    or daily_row.get("stck_prpr")
                    or "0"
                ).replace(",", "").strip() or 0)
                if candidate_close > 0:
                    prior_close = candidate_close
                    prior_close_source = f"inquire-daily-price[{row_date}]"
                    break
            if prior_close <= 0:
                output_keys = ",".join(sorted(str(key) for key in quote_out.keys())) if isinstance(quote_out, dict) else "none"
                raise ValueError(
                    "Samsung prior close unavailable in quote/daily-price endpoints "
                    f"(quote output fields={output_keys or 'none'})"
                )
            log_to_file(
                f"🔧 [KOR PREOPEN GAP] 삼성전자 전일종가 일자별 시세 API로 보정 "
                f"| source={prior_close_source} close={prior_close:,.0f}"
            )

        expected_url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-asking-price-exp-ccn"
        expected_headers = build_headers("FHKST01010200")
        expected_res = kis_request("GET", expected_url, headers=expected_headers, params=params, timeout=5).json()
        if str(expected_res.get("rt_cd") or "") != "0":
            raise ValueError(f"Samsung expected-auction quote failed: {expected_res.get('msg1') or expected_res.get('msg_cd')}")
        expected_out = expected_res.get("output2") or {}
        if isinstance(expected_out, list):
            expected_out = expected_out[0] if expected_out else {}
        expected_price = float(str(expected_out.get("antc_cnpr") or "0").replace(",", "").strip() or 0)
        if expected_price <= 0:
            raise ValueError("Samsung expected opening price (output2.antc_cnpr) unavailable")
        gap_pct = ((expected_price / prior_close) - 1.0) * 100.0

        # KODEX 200 indicative auction gap is a direct ETF proxy for the
        # index's pre-open direction. Keep Samsung fields for legacy compatibility.
        index_expected_price = None
        index_prior_close = None
        index_gap_pct = None
        try:
            index_params = {
                "FID_COND_MRKT_DIV_CODE": "J",
                "FID_INPUT_ISCD": "069500",
            }
            index_quote_res = kis_request(
                "GET", quote_url,
                headers=build_headers("FHKST01010100"),
                params=index_params, timeout=5,
            ).json()
            if str(index_quote_res.get("rt_cd") or "") == "0":
                index_quote_out = index_quote_res.get("output") or {}
                index_prior_close = float(str(
                    index_quote_out.get("stck_prdy_clpr")
                    or index_quote_out.get("stck_sdpr")
                    or index_quote_out.get("prdy_clpr")
                    or "0"
                ).replace(",", "").strip() or 0)

            index_expected_res = kis_request(
                "GET", expected_url,
                headers=build_headers("FHKST01010200"),
                params=index_params, timeout=5,
            ).json()
            if str(index_expected_res.get("rt_cd") or "") == "0":
                index_expected_out = index_expected_res.get("output2") or {}
                if isinstance(index_expected_out, list):
                    index_expected_out = index_expected_out[0] if index_expected_out else {}
                index_expected_price = float(str(
                    index_expected_out.get("antc_cnpr") or "0"
                ).replace(",", "").strip() or 0)

            if (
                index_expected_price and index_expected_price > 0
                and index_prior_close and index_prior_close > 0
            ):
                index_gap_pct = (index_expected_price / index_prior_close - 1.0) * 100.0
            else:
                index_expected_price = None
                index_prior_close = None
        except Exception as index_exc:
            log_event_keepalive(
                "KOR_PREOPEN_KODEX200_GAP_UNAVAILABLE",
                f"⚠️ [KOR PREOPEN GAP] KODEX200 예상체결가 미확인 "
                f"| {type(index_exc).__name__}: {index_exc}",
                interval_sec=300,
            )

        snapshot = {
            "session_date": session_date,
            "captured_at_epoch": request_epoch,
            "captured_at_kst": now_kst.strftime("%Y-%m-%d %H:%M:%S"),
            "expected_price": expected_price,
            "prior_close": prior_close,
            "prior_close_source": prior_close_source,
            "gap_pct": gap_pct,
            "index_ticker": "069500",
            "index_expected_price": index_expected_price,
            "index_prior_close": index_prior_close,
            "index_gap_pct": index_gap_pct,
        }
        LIVE_CONFIG["_KOR_PREOPEN_GAP_SNAPSHOT"] = snapshot
        log_to_file(
            f"📊 [KOR PREOPEN GAP] Samsung=005930 expected={expected_price:,.0f} "
            f"prior_close={prior_close:,.0f} source={prior_close_source} Samsung_gap={gap_pct:+.3f}% "
            + (
                f"| KODEX200=069500 expected={index_expected_price:,.2f} "
                f"prior_close={index_prior_close:,.2f} gap={index_gap_pct:+.3f}% "
                if index_gap_pct is not None else "| KODEX200 예상갭=미확인 "
            )
            + f"| sample={snapshot['captured_at_kst']} KST "
            f"| AUTO={'ON' if not is_observation_mode() else 'OFF(관망)'}"
        )
        return snapshot
    except Exception as e:
        log_event_keepalive(
            "KOR_PREOPEN_GAP_QUOTE_ERROR",
            f"⚠️ [KOR PREOPEN GAP] 삼성전자 예상체결가 확인 실패: {type(e).__name__}: {e} "
            "| 09:00 삼성전자 기준 방향 산출 실패 → 09:00 Quant 방향으로 판단",
            interval_sec=30,
        )
        return None


def load_usa_buffer():
    if os.path.exists(BUFFER_FILE):
        try:
            with open(BUFFER_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_usa_buffer():
    try:
        with open(BUFFER_FILE, "w", encoding="utf-8") as f:
            json.dump(USA_PRICE_BUFFER, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log_to_file(f"⚠️ [USA_BUFFER] 저장 실패: {e}")


# ==============================================================================
# 10.30.04: Persistent USA session history for AFTER -> DAY research
# ==============================================================================
USA_SESSION_ARCHIVE_INDEX = {}
USA_SESSION_ARCHIVE_INDEX_LOADED = set()


def _usa_archive_number(value):
    try:
        number = float(value)
        if number != number or number in (float("inf"), float("-inf")):
            return None
        return number
    except (TypeError, ValueError):
        return None


def _usa_archive_timestamp_kst(bar):
    """Return KST timestamp; convert NY-labelled minute keys and preserve DAY KST dates."""
    kst_tz = ZoneInfo("Asia/Seoul")
    ny_tz = ZoneInfo("America/New_York")
    raw = str((bar or {}).get("ts_kst") or "").strip()
    if raw:
        try:
            parsed = datetime.fromisoformat(raw)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=kst_tz)
            return parsed.astimezone(kst_tz)
        except Exception:
            pass
    minute_key = str((bar or {}).get("minute_key") or "").strip()
    session = str((bar or {}).get("session") or "").upper().strip()
    session_date = str((bar or {}).get("session_date") or "").strip()
    try:
        if session == "DAY" and len(session_date) == 8 and session_date.isdigit():
            parsed_time = datetime.strptime(minute_key[-4:], "%H%M").time()
            return datetime.strptime(session_date, "%Y%m%d").replace(
                hour=parsed_time.hour, minute=parsed_time.minute, tzinfo=kst_tz
            )
        parsed = datetime.strptime(minute_key, "%Y%m%d%H%M").replace(tzinfo=ny_tz)
        return parsed.astimezone(kst_tz)
    except Exception:
        return None


def _usa_archive_record_key(record):
    return "|".join(
        str(record.get(key) or "")
        for key in ("ticker", "session_date", "session", "minute_key")
    )


def _archive_usa_session_bar(ticker, bar):
    """Append one completed DAY/PRE/REG/AFTER minute bar; duplicate-safe across restarts."""
    try:
        ticker = str(ticker or "").upper().strip()
        if ticker not in (USA_LEV, USA_INV, "SOXX") or not isinstance(bar, dict):
            return False
        session = str(bar.get("session") or "").upper().strip()
        if session not in ("DAY", "PRE", "REG", "AFTER"):
            return False

        minute_key = str(bar.get("minute_key") or "").strip()
        session_date = str(bar.get("session_date") or "").strip()
        if not minute_key or not session_date:
            return False

        timestamp_kst = _usa_archive_timestamp_kst(bar)
        if timestamp_kst is None:
            return False
        collection_date = timestamp_kst.strftime("%Y%m%d")
        os.makedirs(LOG_DIR, exist_ok=True)
        path = os.path.join(LOG_DIR, f"usa_session_bars_{collection_date}.jsonl")

        if collection_date not in USA_SESSION_ARCHIVE_INDEX_LOADED:
            known = set()
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as existing:
                        for line in existing:
                            try:
                                old_record = json.loads(line)
                                known.add(_usa_archive_record_key(old_record))
                            except Exception:
                                continue
                except Exception:
                    pass
            USA_SESSION_ARCHIVE_INDEX[collection_date] = known
            USA_SESSION_ARCHIVE_INDEX_LOADED.add(collection_date)

        record = {
            "archive_version": 1,
            "ticker": ticker,
            "session": session,
            "session_date": session_date,
            "minute_key": minute_key,
            "ts_kst": timestamp_kst.isoformat(timespec="seconds"),
            "ts_ny": str(bar.get("ts_ny") or ""),
            "open": _usa_archive_number(bar.get("stck_oprc")),
            "high": _usa_archive_number(bar.get("stck_hgpr")),
            "low": _usa_archive_number(bar.get("stck_lwpr")),
            "close": _usa_archive_number(bar.get("stck_prpr")),
            "volume": _usa_archive_number(bar.get("volume")),
        }
        record_key = _usa_archive_record_key(record)
        known = USA_SESSION_ARCHIVE_INDEX.setdefault(collection_date, set())
        if record_key in known:
            return False

        with open(path, "a", encoding="utf-8") as archive:
            archive.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            archive.flush()
        known.add(record_key)
        return True
    except Exception as e:
        try:
            log_to_file(
                f"⚠️ [USA SESSION ARCHIVE] 저장 실패 | {ticker}: "
                f"{type(e).__name__}: {e}"
            )
        except Exception:
            pass
        return False



def _load_usa_recent_context_bars_from_archive(ticker, before_minute_key=None, max_rows=1000):
    """Restore recent completed USA candles after a legacy session rollover cleared the live buffer."""
    try:
        ticker = str(ticker or "").upper().strip()
        if ticker not in (USA_LEV, USA_INV, "SOXX"):
            return []
        now_kst = _as_kst_datetime().replace(second=0, microsecond=0)
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        before_minute_key = str(before_minute_key or now_ny.strftime("%Y%m%d%H%M"))
        try:
            max_rows = max(60, min(1500, int(max_rows or 1000)))
        except (TypeError, ValueError):
            max_rows = 1000

        if not os.path.isdir(LOG_DIR):
            return []
        archive_names = sorted(
            name for name in os.listdir(LOG_DIR)
            if name.startswith("usa_session_bars_")
            and name.endswith(".jsonl")
        )[-7:]
        recovered = {}
        ny_tz = ZoneInfo("America/New_York")
        kst_tz = ZoneInfo("Asia/Seoul")

        for name in archive_names:
            path = os.path.join(LOG_DIR, name)
            try:
                with open(path, "r", encoding="utf-8") as archive:
                    for line in archive:
                        try:
                            row = json.loads(line)
                            if not isinstance(row, dict):
                                continue
                            if str(row.get("ticker") or "").upper().strip() != ticker:
                                continue
                            session = str(row.get("session") or "").upper().strip()
                            if session not in ("DAY", "PRE", "REG", "AFTER"):
                                continue
                            minute_key = str(row.get("minute_key") or "").strip()
                            if not re.fullmatch(r"\d{12}", minute_key):
                                continue
                            stamp_kst = minute_key_to_kst(
                                minute_key, "America/New_York"
                            )
                            before_key_kst = minute_key_to_kst(
                                before_minute_key, "America/New_York"
                            )
                            if (
                                stamp_kst is None
                                or before_key_kst is None
                                or stamp_kst >= before_key_kst
                                or minute_key in recovered
                            ):
                                continue
                            if stamp_kst >= now_kst:
                                continue
                            stamp = stamp_kst.astimezone(ny_tz)

                            close = _usa_archive_number(row.get("close"))
                            if close is None or close <= 0:
                                continue
                            open_price = _usa_archive_number(row.get("open"))
                            high = _usa_archive_number(row.get("high"))
                            low = _usa_archive_number(row.get("low"))
                            volume = _usa_archive_number(row.get("volume"))
                            session_date = str(row.get("session_date") or stamp.strftime("%Y%m%d"))
                            recovered[minute_key] = {
                                "minute_key": minute_key,
                                "ts_ny": str(row.get("ts_ny") or stamp.isoformat(timespec="seconds")),
                                "ts_kst": str(row.get("ts_kst") or stamp.astimezone(kst_tz).isoformat(timespec="seconds")),
                                "session_date": session_date,
                                "session": session,
                                "stck_bsop_date": session_date,
                                "stck_cntg_hour": stamp.strftime("%H%M00"),
                                "stck_oprc": open_price if open_price is not None else close,
                                "stck_hgpr": high if high is not None else close,
                                "stck_lwpr": low if low is not None else close,
                                "stck_prpr": close,
                                "volume": volume if volume is not None else 0.0,
                            }
                        except Exception:
                            continue
            except Exception as exc:
                log_to_file(
                    f"⚠️ [USA GAINZ CONTEXT] archive read failed {name}: "
                    f"{type(exc).__name__}: {exc}"
                )

        return [recovered[key] for key in sorted(recovered)[-max_rows:]]
    except Exception as exc:
        log_event_keepalive(
            "USA_GAINZ_CONTEXT_ARCHIVE_ERROR",
            f"⚠️ [USA GAINZ CONTEXT] 과거 완료봉 복구 실패: {type(exc).__name__}: {exc}",
            interval_sec=120,
        )
        return []


def _load_usa_prior_session_ema_bars_from_archive(
    ticker, session="DAY", current_session_date=None, max_rows=500
):
    """Load only prior completed minutes from the same USA session for EMA warm-up."""
    try:
        ticker = str(ticker or "").upper().strip()
        session = str(session or "").upper().strip()
        session_alias = {
            "PREMARKET": "PRE",
            "REGULAR": "REG",
        }.get(session, session)
        if ticker not in (USA_LEV, USA_INV):
            return []
        if session_alias not in ("DAY", "PRE", "REG", "AFTER"):
            return []

        current_session_date = re.sub(
            r"[^0-9]", "", str(current_session_date or "")
        )[:8]
        try:
            max_rows = max(125, min(1000, int(max_rows or 500)))
        except (TypeError, ValueError, OverflowError):
            max_rows = 500

        if not os.path.isdir(LOG_DIR):
            return []

        archive_names = sorted(
            name for name in os.listdir(LOG_DIR)
            if name.startswith("usa_session_bars_")
            and name.endswith(".jsonl")
        )[-14:]
        now_kst = _as_kst_datetime().replace(second=0, microsecond=0)
        kst_tz = ZoneInfo("Asia/Seoul")
        ny_tz = ZoneInfo("America/New_York")
        recovered = {}

        for name in archive_names:
            path = os.path.join(LOG_DIR, name)
            try:
                with open(path, "r", encoding="utf-8") as archive:
                    for line in archive:
                        try:
                            record = json.loads(line)
                            if not isinstance(record, dict):
                                continue
                            if str(record.get("ticker") or "").upper().strip() != ticker:
                                continue

                            record_session = str(
                                record.get("session") or ""
                            ).upper().strip()
                            record_session = {
                                "PREMARKET": "PRE",
                                "REGULAR": "REG",
                            }.get(record_session, record_session)
                            if record_session != session_alias:
                                continue

                            minute_key = str(record.get("minute_key") or "").strip()
                            if not re.fullmatch(r"\d{12}", minute_key):
                                continue

                            stamp_kst = None
                            raw_stamp = str(record.get("ts_kst") or "").strip()
                            if raw_stamp:
                                try:
                                    parsed_stamp = datetime.fromisoformat(raw_stamp)
                                    if parsed_stamp.tzinfo is None:
                                        parsed_stamp = parsed_stamp.replace(tzinfo=kst_tz)
                                    stamp_kst = parsed_stamp.astimezone(kst_tz)
                                except (TypeError, ValueError, OverflowError):
                                    stamp_kst = None
                            if stamp_kst is None:
                                stamp_kst = minute_key_to_kst(
                                    minute_key, "America/New_York"
                                )
                                if stamp_kst is not None:
                                    stamp_kst = _as_kst_datetime(stamp_kst)

                            if stamp_kst is None or stamp_kst >= now_kst:
                                continue

                            record_session_date = re.sub(
                                r"[^0-9]",
                                "",
                                str(record.get("session_date") or ""),
                            )[:8]
                            if not record_session_date:
                                record_session_date = str(
                                    _usa_trade_date_for_session(
                                        stamp_kst, session_alias
                                    ) or ""
                                ).replace("-", "")
                            # Never feed current-session rows from the archive back
                            # into the warm-up set; current KIS rows are supplied live.
                            if (
                                current_session_date
                                and record_session_date >= current_session_date
                            ):
                                continue

                            close = _usa_archive_number(record.get("close"))
                            if close is None or close <= 0:
                                continue

                            timestamp_key = stamp_kst.isoformat()
                            stamp_ny = stamp_kst.astimezone(ny_tz).replace(tzinfo=None)
                            recovered[timestamp_key] = {
                                "_ts": stamp_ny,
                                "close": float(close),
                                "_session": session_alias,
                                "_session_date": record_session_date,
                            }
                        except Exception:
                            continue
            except Exception as archive_exc:
                log_event_keepalive(
                    "USA_DAY_EMA_ARCHIVE_READ_ERROR",
                    f"⚠️ [USA EMA CONTEXT] 아카이브 읽기 실패 {name}: "
                    f"{type(archive_exc).__name__}: {archive_exc}",
                    interval_sec=300,
                )

        rows = [recovered[key] for key in sorted(recovered)]
        return rows[-max_rows:]
    except Exception as exc:
        log_event_keepalive(
            "USA_DAY_EMA_ARCHIVE_LOAD_ERROR",
            f"⚠️ [USA EMA CONTEXT] 과거 세션 EMA 데이터 복구 실패: "
            f"{type(exc).__name__}: {exc}",
            interval_sec=300,
        )
        return []


def collect_usa_session_history(force=False):
    """Sample both leveraged ETFs at least once per minute in DAY/PREMARKET/REGULAR/AFTER sessions."""
    try:
        session = get_usa_session()
        if session not in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
            return False

        now_ts = time.time()
        last_ts = float(LIVE_CONFIG.get("_USA_SESSION_HISTORY_COLLECT_TS", 0.0) or 0.0)
        if not force and now_ts - last_ts < 55.0:
            return False
        LIVE_CONFIG["_USA_SESSION_HISTORY_COLLECT_TS"] = now_ts

        now_kst = _as_kst_datetime()
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        current_minute_key = now_ny.strftime("%Y%m%d%H%M")
        current_mode = str(
            LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""
        ).upper().strip()
        active_ticker = str(CURRENT_LEV or "").upper().strip() if current_mode == "USA" else ""

        collected = []
        for ticker in (USA_LEV, USA_INV):
            # In USA mode the primary engine fetches CURRENT_LEV immediately after this
            # collector; collect only the opposite ETF here to avoid a duplicate quote call.
            if ticker == active_ticker:
                continue
            ticker_buffer = USA_PRICE_BUFFER.get(ticker) or []
            if ticker_buffer and str(ticker_buffer[-1].get("minute_key") or "") == current_minute_key:
                continue
            frame = fetch_market_dataframe(ticker, mode="USA")
            bars = 0 if frame is None else len(frame)
            collected.append(f"{ticker}:{bars}")

        log_event_keepalive(
            "USA_SESSION_HISTORY_COLLECT",
            f"🗃️ [USA SESSION HISTORY] session={session} | "
            f"sampled={','.join(collected) if collected else 'primary ticker supplied by engine'}",
            interval_sec=300,
        )
        return True
    except Exception as e:
        log_event_keepalive(
            "USA_SESSION_HISTORY_COLLECT_ERROR",
            f"⚠️ [USA SESSION HISTORY] 수집 예외: {type(e).__name__}: {e}",
            interval_sec=120,
        )
        return False


USA_PRICE_BUFFER = load_usa_buffer()

# On restart, import already-buffered completed rows into the permanent archive.
# The final row is still forming and is archived when the next minute/session begins.
for _archive_ticker, _archive_rows in list(USA_PRICE_BUFFER.items()):
    if isinstance(_archive_rows, list):
        for _archive_row in _archive_rows[:-1]:
            _archive_usa_session_bar(_archive_ticker, _archive_row)


def _previous_usa_trading_date_for_kis_day(kst_day):
    """KIS DAY 구간은 직전 미국 거래일 데이터에 속한다.

    예: 월요일 KST DAY는 직전 금요일 미국 거래일을 이어받고,
    월요일 NY PREMARKET(한국 저녁)부터 월요일 새 거래일을 시작한다.
    주말과 USA_HOLIDAYS는 직전 거래일 탐색에서 건너뛴다.
    """
    try:
        if isinstance(kst_day, datetime):
            candidate = kst_day.date()
        elif hasattr(kst_day, "weekday") and hasattr(kst_day, "isoformat"):
            candidate = kst_day
        else:
            candidate = datetime.strptime(str(kst_day)[:10], "%Y-%m-%d").date()
        candidate = candidate - timedelta(days=1)
        holidays = {str(item).strip() for item in USA_HOLIDAYS}
        for _ in range(370):
            if candidate.weekday() < 5 and candidate.isoformat() not in holidays:
                return candidate
            candidate -= timedelta(days=1)
    except Exception:
        pass
    try:
        if isinstance(kst_day, datetime):
            fallback_day = kst_day.date()
        elif hasattr(kst_day, "weekday") and hasattr(kst_day, "isoformat"):
            fallback_day = kst_day
        else:
            fallback_day = datetime.strptime(str(kst_day)[:10], "%Y-%m-%d").date()
        return fallback_day - timedelta(days=1)
    except Exception:
        return datetime.now(ZoneInfo("Asia/Seoul")).date() - timedelta(days=1)



def _usa_trade_date_for_session(now_ny=None, session=None) -> str:
    """Return the USA cycle date from a KST instant; NY date is only the exchange-date key."""
    try:
        now_kst = _as_kst_datetime(now_ny)
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        session = str(session or get_usa_session(now_kst)).upper().strip()
        if session in ("DAY", "GAP"):
            return _previous_usa_trading_date_for_kis_day(now_kst.date()).isoformat()
        return now_ny.strftime("%Y-%m-%d")
    except Exception:
        return _as_kst_datetime().astimezone(
            ZoneInfo("America/New_York")
        ).strftime("%Y-%m-%d")


def _session_date(mode: str) -> str:
    """Return the market-cycle date; USA uses NY exchange date derived from KST."""
    mode = str(mode or "").upper()
    now_kst = _as_kst_datetime()
    if mode == "USA":
        return _usa_trade_date_for_session(now_kst, get_usa_session(now_kst))
    return now_kst.strftime("%Y-%m-%d")


ENGINE_SESSION_RESET_INTERVAL_DAYS = 2


def _engine_reset_age_days(mode: str, reset_date: str, today: str = None):
    """Return calendar dates since a market's last full engine reset, or None if unknown."""
    try:
        reset_date = str(reset_date or "").strip()[:10]
        today = str(today or _session_date(mode) or "").strip()[:10]
        if not reset_date or not today:
            return None
        reset_day = datetime.strptime(reset_date, "%Y-%m-%d").date()
        current_day = datetime.strptime(today, "%Y-%m-%d").date()
        return max(0, (current_day - reset_day).days)
    except (TypeError, ValueError, OverflowError):
        return None


def _engine_reset_interval_due(mode: str, reset_date: str, today: str = None) -> bool:
    """A market's signal/EMA/structure state is fully reset every two calendar dates."""
    age_days = _engine_reset_age_days(mode, reset_date, today)
    return bool(
        age_days is not None
        and age_days >= ENGINE_SESSION_RESET_INTERVAL_DAYS
    )


def _session_date_for_timestamp(mode: str, when_kst: datetime) -> str:
    """Calculate the KOR/USA trading-cycle key for a supplied KST timestamp."""
    try:
        kst = ZoneInfo("Asia/Seoul")
        ny = ZoneInfo("America/New_York")
        if when_kst.tzinfo is None:
            when_kst = when_kst.replace(tzinfo=kst)
        else:
            when_kst = when_kst.astimezone(kst)
        if str(mode or "").upper().strip() == "USA":
            when_ny = when_kst.astimezone(ny)
            return _usa_trade_date_for_session(
                when_ny, get_usa_session(when_kst)
            )
        return when_kst.strftime("%Y-%m-%d")
    except Exception:
        return when_kst.strftime("%Y-%m-%d")


def _last_timing_direction_for_mode(direction_map, mode: str) -> str:
    """새 형식/레거시 키의 마지막 Telegram 매매 방향을 시장별로 찾는다."""
    if not isinstance(direction_map, dict):
        return ""
    mode = str(mode or "").upper().strip()
    direct = str(direction_map.get(mode) or "").upper().strip()
    if direct in ("BULLISH", "BEARISH"):
        return direct
    for key in reversed(list(direction_map.keys())):
        if not str(key).upper().startswith(mode + ":"):
            continue
        candidate = str(direction_map.get(key) or "").upper().strip()
        if candidate in ("BULLISH", "BEARISH"):
            return candidate
    return ""


def _recover_legacy_timing_alert_from_logs(mode: str, session_date: str, expected_direction: str):
    """구버전 상태 파일용: 성공적으로 전송된 마지막 매매 알림을 당일 서버 로그에서 복구한다."""
    mode = str(mode or "").upper().strip()
    expected_direction = str(expected_direction or "").upper().strip()
    if mode not in ("KOR", "USA") or expected_direction not in ("BULLISH", "BEARISH"):
        return None

    kst = ZoneInfo("Asia/Seoul")
    now_kst = datetime.now(kst)
    success_re = re.compile(
        r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]\s*"
        r"✅ \[매매\]\s+(KOR|USA)\s+단일 매매 Telegram 전송\s+\|\s+"
        r"direction=(BULLISH|BEARISH)\s+\|\s+선택기준가=(.*?)\s+\|\s+"
        r"가격조회시각=(.*?)\s+KST"
    )
    # USA 정규/프리/애프터는 KST 자정 너머까지 이어지므로 최근 3개 KST 로그를 확인한다.
    for days_back in range(0, 3):
        day = now_kst - timedelta(days=days_back)
        path = os.path.join(LOG_DIR, f"server_{day.strftime('%Y%m%d')}.log")
        if not os.path.exists(path):
            continue
        try:
            # 시작 로그의 대용량 파일 전체를 읽지 않고 끝부분만 조사한다.
            with open(path, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - 4 * 1024 * 1024), os.SEEK_SET)
                raw = f.read().decode("utf-8", errors="ignore")
            if "\n" not in raw and size > len(raw):
                continue
            for line in reversed(raw.splitlines()):
                match = success_re.search(line)
                if not match:
                    continue
                timestamp_text, found_mode, found_direction, selected_price, lookup_time = match.groups()
                if found_mode != mode or found_direction != expected_direction:
                    continue
                try:
                    event_time = datetime.strptime(
                        timestamp_text, "%Y-%m-%d %H:%M:%S"
                    ).replace(tzinfo=kst)
                except Exception:
                    continue
                if _session_date_for_timestamp(mode, event_time) != str(session_date):
                    continue
                if max(0.0, now_kst.timestamp() - event_time.timestamp()) > 24 * 3600:
                    continue
                session_name = (
                    "REGULAR"
                    if mode == "KOR"
                    else get_usa_session(event_time)
                )
                direction_label = (
                    "BULLISH (상승)" if found_direction == "BULLISH" else "BEARISH (하락)"
                )
                message = (
                    f"📌 [매매] {mode} | {session_name} (구버전 로그 복원)\n"
                    f"• 방향: 이전 알림 → {direction_label}\n"
                    f"• 이전 선택 기준가: {selected_price}\n"
                    f"• 이전 가격 조회 시각: {lookup_time} KST\n"
                    "• 구버전 로그에는 전체 알림 원문이 없어 요약 정보를 복원했습니다."
                )
                return {
                    "direction": found_direction,
                    "execution_direction": found_direction,
                    "signal_ts": event_time.timestamp(),
                    "signal_time_kst": event_time.strftime("%Y-%m-%d %H:%M:%S"),
                    "session_date": str(session_date),
                    "session": session_name,
                    "message": message,
                    "recovered_from": "LEGACY_SERVER_LOG",
                }
        except Exception as e:
            try:
                log_to_file(
                    f"⚠️ [STARTUP SIGNAL RESTORE] 로그 조회 실패: {type(e).__name__}: {e}"
                )
            except Exception:
                pass
    return None


def _build_startup_restored_timing_message(record, mode: str, current_session: str, now_kst: datetime, current_direction: str, fallback_message: str = "") -> str:
    """과거 매매 알림을 신규 신호/주문과 혼동하지 않도록 원래 발생시각과 함께 재표시한다."""
    record = record if isinstance(record, dict) else {}
    raw_message = str(record.get("message") or fallback_message or "").strip()
    original_time = str(record.get("signal_time_kst") or "").strip()
    try:
        signal_ts = float(record.get("signal_ts") or 0)
        if not original_time and signal_ts > 0:
            original_time = datetime.fromtimestamp(
                signal_ts, ZoneInfo("Asia/Seoul")
            ).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        pass
    if not original_time:
        original_time = "이전 상태 파일에서 확인 불가"
    current_direction = str(current_direction or "NEUTRAL").upper().strip()
    current_direction_label = {
        "BULLISH": "BULLISH (상승)",
        "BEARISH": "BEARISH (하락)",
        "NEUTRAL": "NEUTRAL (중립)",
    }.get(current_direction, current_direction)
    direction = str(record.get("direction") or current_direction or "NEUTRAL").upper().strip()
    direction_label = (
        "BULLISH (상승)" if direction == "BULLISH"
        else "BEARISH (하락)" if direction == "BEARISH"
        else "NEUTRAL (중립)"
    )
    lines = raw_message.splitlines() if raw_message else []
    header = lines[0].strip() if lines and lines[0].lstrip().startswith("📌 [매매]") else (
        f"📌 [매매] {mode} | {current_session}"
    )
    if "재시작 복원" not in header:
        header += " 🔁 재시작 복원"
    body = []
    for line in lines[1:]:
        trimmed = line.strip()
        if (
            trimmed.startswith("• 신호 발생 시각:")
            or trimmed.startswith("• 이전 신호 발생 시각:")
            or trimmed.startswith("• 재시작 후 방향 확인 시각:")
            or trimmed.startswith("• 알림 구분:")
            or trimmed.startswith("• 방향:")
        ):
            continue
        if trimmed.startswith("• 판단:"):
            body.append("• 이전 알림 당시 판단:" + trimmed[len("• 판단:"):])
        else:
            body.append(line)
    if str(record.get("recovered_from") or "") == "LEGACY_STATE":
        original_time_label = "이전 알림 시각(상태 파일에서 추정)"
    else:
        original_time_label = "이전 신호 발생 시각"
    metadata = [
        f"• {original_time_label}: {original_time} KST",
        f"• 재시작 후 방향 확인 시각: {now_kst.strftime('%Y-%m-%d %H:%M:%S')} KST",
        f"• 복원된 방향: {current_direction_label}",
        f"• 복원 방향 확인: 현재 Quant {current_direction} / 이전 알림 {direction_label}",
        "• 알림 구분: 이전 매매 알림을 다시 표시한 것입니다. 새로운 방향전환이나 신규 주문 지시가 아닙니다.",
        "• 가격/필터 정보는 이전 알림 당시 기록이며, 실제 체결 여부는 별도 체결 로그를 확인하세요.",
    ]
    return "\n".join([header] + metadata + body)




def _load_engine_state_document():
    """trading_state.json을 읽어 시장별 상태 구조로 정규화한다."""
    default_state = {
        "version": 2,
        "updated_at": "",
        "sessions": {},
    }

    if not os.path.exists(STATE_PATH):
        return default_state

    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            return default_state

        sessions = data.get("sessions")
        if isinstance(sessions, dict):
            data.setdefault("version", 2)
            data.setdefault("updated_at", "")
            return data

        # 구버전(단일 시장 저장) 상태를 해당 시장 bucket으로 마이그레이션한다.
        legacy_mode = str(data.get("CURRENT_MODE") or "").upper().strip()
        if legacy_mode in ("KOR", "USA"):
            data = {
                "version": 2,
                "updated_at": data.get("updated_at", ""),
                "sessions": {
                    legacy_mode: {
                        "ts": data.get("ts", 0),
                        "session_date": data.get("session_date", ""),
                        "TREND_DIRECTION": data.get("TREND_DIRECTION", "NEUTRAL"),
                        "AI_TREND_DIRECTION": data.get("AI_TREND_DIRECTION", data.get("AI_FINAL_DIRECTION", "NEUTRAL")),
                        "AI_FINAL_DIRECTION": data.get("AI_FINAL_DIRECTION", data.get("AI_TREND_DIRECTION", "NEUTRAL")),
                        "PENDING_SIGNAL": data.get("PENDING_SIGNAL"),                        "PENDING_COUNT": data.get("PENDING_COUNT", 0),
                        "PENDING_BAR_KEY": data.get("PENDING_BAR_KEY"),
                        "ST_FLIP_TS": data.get("ST_FLIP_TS", 0),
                        "LAST_CONFIRMED_SIGNAL": data.get("LAST_CONFIRMED_SIGNAL"),
                        "CURRENT_MODE": legacy_mode,
                        "ENGINE_SESSION": data.get("ENGINE_SESSION"),
                    }
                },
            }
            return data

        return default_state

    except Exception as e:
        log_to_file(f"⚠️ [STATE] 읽기 실패 → 빈 상태 사용: {e}")
        return default_state



def save_engine_state(preserve_last_direction=True):
    """KOR/USA 확정 신호를 저장한다.

    같은 거래일에 현재 런타임 값이 일시적으로 NEUTRAL로 흔들려도
    이미 확정된 BULLISH/BEARISH 방향을 저장 파일에서 잃지 않는다.
    단, 새 거래일 세션 초기화에서는 preserve_last_direction=False로
    의도적인 NEUTRAL 상태를 저장한다.
    """
    # data_thread / main loop / 기타 스레드가 동시에 상태를 저장할 수 있다.
    # 하나의 고정된 .tmp 파일을 공유하면 한 스레드가 os.replace()한 직후
    # 다른 스레드의 os.replace()가 FileNotFoundError가 될 수 있으므로
    # 저장 구간 전체를 직렬화한다.
    with STATE_SAVE_LOCK:
        try:
            mode = str(
                LIVE_CONFIG.get("CURRENT_MODE", "KOR") or "KOR"
            ).upper().strip()

            if mode not in ("KOR", "USA"):
                return

            state = _load_engine_state_document()
            sessions = state.get("sessions")
            if not isinstance(sessions, dict):
                sessions = {}
    
            now = time.time()
            session_date = _session_date(mode)
            _target_memory = LIVE_CONFIG.get("_LAST_DIRECTIONAL_TARGET_BY_MODE") or {}
            _saved_directional_target = (
                str(_target_memory.get(mode) or "").upper().strip()
                if isinstance(_target_memory, dict) else ""
            )
            _angle_memory = LIVE_CONFIG.get("_SESSION_EMA_LAST_VALID_ANGLE") or {}
            _saved_last_valid_angle = (
                dict(_angle_memory.get(mode) or {})
                if isinstance(_angle_memory, dict) and isinstance(_angle_memory.get(mode), dict)
                else {}
            )

            _confirmation_memory = LIVE_CONFIG.get("_SESSION_EMA_DIRECTION_CONFIRMATION_STATE") or {}
            _saved_ema_confirmation = (
                dict(_confirmation_memory.get(mode) or {})
                if isinstance(_confirmation_memory, dict)
                and isinstance(_confirmation_memory.get(mode), dict)
                else {}
            )

            current_trend = _ai_norm_direction(
                LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
            )
            current_final = _ai_norm_direction(
                LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION", "NEUTRAL")
            )
            current_last_confirmed = _ai_norm_direction(
                LIVE_CONFIG.get("LAST_CONFIRMED_SIGNAL", "NEUTRAL")
            )

            previous = sessions.get(mode) if isinstance(sessions.get(mode), dict) else {}
            previous_date = str(previous.get("session_date") or "").strip()
            _reset_date_map = LIVE_CONFIG.get("_ENGINE_RESET_DATE") or {}
            if not isinstance(_reset_date_map, dict):
                _reset_date_map = {}
            engine_reset_date = str(
                _reset_date_map.get(mode)
                or previous.get("ENGINE_RESET_DATE")
                or previous_date
                or session_date
            ).strip() or session_date
            previous_reset_date = str(
                previous.get("ENGINE_RESET_DATE") or previous_date or ""
            ).strip()
            previous_reset_age = _engine_reset_age_days(
                mode, previous_reset_date, session_date
            )
            previous_state_within_reset_window = bool(
                previous_reset_age is not None
                and previous_reset_age < ENGINE_SESSION_RESET_INTERVAL_DAYS
            )

            previous_direction = "NEUTRAL"
            for _key in (
                "LAST_DIRECTIONAL_SIGNAL",
                "FINAL_SIGNAL_DIRECTION",
                "TREND_DIRECTION",
                "LAST_CONFIRMED_SIGNAL",
            ):
                _candidate = _ai_norm_direction(previous.get(_key, "NEUTRAL"))
                if _candidate in ("BULLISH", "BEARISH"):
                    previous_direction = _candidate
                    break

            effective_direction = "NEUTRAL"
            for _candidate in (
                current_final,
                current_trend,
                current_last_confirmed,
            ):
                if _candidate in ("BULLISH", "BEARISH"):
                    effective_direction = _candidate
                    break

            # Under BOS authority, never persist an old EMA/Quant direction when
            # the BOS state is still neutral; EMA520 mode always persists its own direction.
            if (
                MAIN_SIGNAL_SOURCE != "SESSION_EMA"
                and bool(LIVE_CONFIG.get("SWING_BOS_5M_FINAL_DIRECTION_ENABLED", True))
            ):
                _bos_state_map = LIVE_CONFIG.get("_SWING_BOS_5M_ALERT_STATE") or {}
                _bos_state = _bos_state_map.get(mode) if isinstance(_bos_state_map, dict) else {}
                effective_direction = normalize_bos_direction(
                    _bos_state.get("direction") if isinstance(_bos_state, dict) else "NEUTRAL"
                )

            if (
                effective_direction == "NEUTRAL"
                and preserve_last_direction
                and MAIN_SIGNAL_SOURCE != "SESSION_EMA"
                and not bool(LIVE_CONFIG.get("SWING_BOS_5M_FINAL_DIRECTION_ENABLED", True))
                and previous_state_within_reset_window
                and previous_direction in ("BULLISH", "BEARISH")
            ):
                effective_direction = previous_direction
                log_to_file(
                    f"🛡️ [STATE SAVE] {mode} 일시적 NEUTRAL 저장 방지 → "
                    f"기존 {previous_direction} 유지"
                )

            sessions[mode] = {
                "ts": now,
                "session_date": session_date,
                "ENGINE_RESET_DATE": engine_reset_date,
                "TREND_DIRECTION": effective_direction,
                "FINAL_SIGNAL_DIRECTION": effective_direction,
                "LAST_DIRECTIONAL_SIGNAL": effective_direction,
                "LAST_DIRECTIONAL_TARGET": _saved_directional_target,
                "SESSION_EMA_LAST_VALID_ANGLE": _saved_last_valid_angle,
                "SESSION_EMA_DIRECTION_CONFIRMATION_STATE": _saved_ema_confirmation,
                "LAST_TIMING_ALERT_DIRECTION": dict(
                    LIVE_CONFIG.get("_LAST_TIMING_ALERT_DIRECTION", {}) or {}
                ),
                "LAST_TIMING_ALERT_RECORD": dict(
                    ((LIVE_CONFIG.get("_LAST_TIMING_ALERT_RECORD") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_LAST_TIMING_ALERT_RECORD"), dict) else {}
                ),
                # 11.05.22: Persist the last Direction notice per market/session to prevent restart duplicates.
                "LAST_DIRECTION_STATUS_NOTICE": (
                    dict((LIVE_CONFIG.get("_LAST_DIRECTION_STATUS_NOTICE") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_LAST_DIRECTION_STATUS_NOTICE"), dict) else {}
                ),
                "TIMING_ALERT_LAST_TS": float(
                    LIVE_CONFIG.get("_TIMING_ALERT_LAST_TS", 0) or 0
                ),
                "AI_TREND_DIRECTION": _ai_norm_direction(
                    LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL")
                ),
                "AI_FINAL_DIRECTION": _ai_norm_direction(
                    LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL")
                ),
                "PENDING_SIGNAL": LIVE_CONFIG.get("PENDING_SIGNAL"),
                "PENDING_COUNT": int(
                    LIVE_CONFIG.get("PENDING_COUNT", 0) or 0
                ),
                "PENDING_BAR_KEY": LIVE_CONFIG.get("PENDING_BAR_KEY"),
                "ST_FLIP_TS": float(
                    LIVE_CONFIG.get("ST_FLIP_TS", 0) or 0
                ),
                "LAST_CONFIRMED_SIGNAL": (
                    LIVE_CONFIG.get("LAST_CONFIRMED_SIGNAL")
                    if mode == "KOR" else {}
                ),
                # 10.16.09: 재시작 후에도 마지막 허용 전환 종가를 유지한다.
                "CLOSE_CHANGE_ANCHOR": dict(
                    ((LIVE_CONFIG.get("_CLOSE_CHANGE_ANCHOR_STATE") or {}).get(mode) or {})
                ),
                "USA_FIXED_TREND_STATE": (
                    dict(LIVE_CONFIG.get("_USA_FIXED_TREND_STATE") or {})
                    if mode == "USA" else {}
                ),
                "EMA520_CROSS_STATE": dict(
                    ((LIVE_CONFIG.get("_EMA520_CROSS_STATE") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_EMA520_CROSS_STATE"), dict) else {}
                ),
                "PRIMARY_TREND_STATE": dict(
                    ((LIVE_CONFIG.get("_PRIMARY_TREND_STATE") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_PRIMARY_TREND_STATE"), dict) else {}
                ),
                "SWING_BOS_5M_STATE": dict(
                    ((LIVE_CONFIG.get("_SWING_BOS_5M_ALERT_STATE") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_SWING_BOS_5M_ALERT_STATE"), dict) else {}
                ),
                "EMA_PRIMARY_BOS_ACTION_STATE": dict(
                    ((LIVE_CONFIG.get("_EMA_PRIMARY_BOS_ACTION_STATE") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_EMA_PRIMARY_BOS_ACTION_STATE"), dict) else {}
                ),
                "FINAL_DIRECTION_EVENT_STATE": dict(
                    ((LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE"), dict) else {}
                ),
                "EMA520_WHIPSAW_GUARD_STATE": dict(
                    ((LIVE_CONFIG.get("_EMA520_WHIPSAW_GUARD_STATE") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_EMA520_WHIPSAW_GUARD_STATE"), dict) else {}
                ),
                "CURRENT_MODE": mode,
                "ENGINE_SESSION": LIVE_CONFIG.get(
                    "_ENGINE_SESSION",
                    f"{mode}:{session_date}",
                ),
                "SESSION_OPEN_RESET_KEY": str(
                    LIVE_CONFIG.get("SESSION_OPEN_RESET_KEY", "") or ""
                ),
                "SESSION_CLOSE_RESET_KEY": str(
                    LIVE_CONFIG.get("SESSION_CLOSE_RESET_KEY", "") or ""
                ),
                # 10.20.08: 국장 세션 시작 알림은 재시작 후에도 거래일당 1회만 전송한다.
                "KOR_SESSION_NOTICE_KEY": (
                    str(LIVE_CONFIG.get("_KOR_SESSION_NOTICE_KEY", "") or "")
                    if mode == "KOR" else ""
                ),
                # 10.14.16: 개장 워밍업 해제 이벤트는 프로세스 재시작 후에도 1회만 방출한다.
                "OPEN_WARMUP_SESSION_KEY": str(
                    LIVE_CONFIG.get(
                        "_KOR_OPEN_WARMUP_SESSION_KEY" if mode == "KOR"
                        else "_USA_OPEN_WARMUP_SESSION_KEY", ""
                    ) or ""
                ),
                "OPEN_WARMUP_RELEASED_KEY": str(
                    LIVE_CONFIG.get(
                        "_KOR_OPEN_WARMUP_RELEASED_KEY" if mode == "KOR"
                        else "_USA_OPEN_WARMUP_RELEASED_KEY", ""
                    ) or ""
                ),
                "_ST_CANDIDATE": LIVE_CONFIG.get(f"_{mode}_ST_CANDIDATE"),
                "_ST_CANDIDATE_BAR": LIVE_CONFIG.get(f"_{mode}_ST_CANDIDATE_BAR"),
                "_ST_CANDIDATE_COUNT": int(
                    LIVE_CONFIG.get(f"_{mode}_ST_CANDIDATE_COUNT", 0) or 0
                ),
                "_USA_ST_CANDIDATE": LIVE_CONFIG.get("_USA_ST_CANDIDATE"),
                "_USA_ST_CANDIDATE_BAR": LIVE_CONFIG.get("_USA_ST_CANDIDATE_BAR"),
                "_USA_ST_CANDIDATE_COUNT": int(
                    LIVE_CONFIG.get("_USA_ST_CANDIDATE_COUNT", 0) or 0
                ),
                "CHOP_BREAKER_STATE": dict(
                    ((LIVE_CONFIG.get("_CHOP_BREAKER_STATE") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_CHOP_BREAKER_STATE"), dict) else {}
                ),
                # Persist only the small alert latch, not the rolling quote samples.
                "USA_EARLY_WARNING_ALERT_STATE": (
                    {
                        str(ticker): {
                            "last_direction": str(record.get("last_direction") or "").upper().strip(),
                            "last_session_date": str(record.get("last_session_date") or "").strip(),
                            "last_confirmed_direction": str(record.get("last_confirmed_direction") or "").upper().strip(),
                        }
                        for ticker, record in USA_EARLY_WARNING_STATE.items()
                        if isinstance(record, dict)
                        and str(record.get("last_session_date") or "").strip() == session_date
                    }
                    if mode == "USA" else {}
                ),
            }
    
            state["version"] = 2
            state["updated_at"] = datetime.now(
                ZoneInfo("Asia/Seoul")
            ).isoformat()
            state["sessions"] = sessions
            _soxl_watch_state = LIVE_CONFIG.get("_SOXL_ACCUMULATION_WATCH_STATE") or {}
            if isinstance(_soxl_watch_state, dict):
                # Persist only the tiny stage/pivot/alert latch, never the price history.
                state["SOXL_ACCUMULATION_WATCH_STATE"] = {
                    key: _soxl_watch_state.get(key)
                    for key in ("stage", "pivot_low", "last_bar_date", "last_alert_date")
                    if key in _soxl_watch_state
                }
    
            tmp = STATE_PATH + ".tmp"
            os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(
                    state,
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
            os.replace(tmp, STATE_PATH)
        except Exception as e:
            log_to_file(f"⚠️ [STATE] 저장 실패: {e}")


def apply_saved_engine_state(current_mode: str) -> str:
    """같은 거래일의 해당 시장 상태만 복원하고, 다른 시장 상태는 절대 건드리지 않는다."""
    mode = str(current_mode or "").upper().strip()

    if mode not in ("KOR", "USA"):
        return "invalid_mode"

    LIVE_CONFIG["_STATE_RESTORED_SESSION_DATE"] = ""
    LIVE_CONFIG["_STATE_RESTORED_TS"] = 0.0

    if not os.path.exists(STATE_PATH):
        log_to_file(
            f"ℹ️ [STATE] 저장 파일 없음 → {mode} NEUTRAL에서 시작"
        )
        LIVE_CONFIG["_STATE_RESTORED"] = False
        LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
        return "none"

    try:
        state = _load_engine_state_document()
        _saved_soxl_watch_state = state.get("SOXL_ACCUMULATION_WATCH_STATE")
        if isinstance(_saved_soxl_watch_state, dict):
            LIVE_CONFIG["_SOXL_ACCUMULATION_WATCH_STATE"] = dict(_saved_soxl_watch_state)
        sessions = state.get("sessions") or {}
        saved = sessions.get(mode)

        if not isinstance(saved, dict):
            log_to_file(
                f"ℹ️ [STATE] {mode} 저장 상태 없음 → 기존 방향 유지/초기값 사용"
            )
            LIVE_CONFIG["_STATE_RESTORED"] = False
            LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
            return "none"

        saved_date = str(saved.get("session_date") or "").strip()
        today = _session_date(mode)
        saved_reset_date = str(
            saved.get("ENGINE_RESET_DATE") or saved_date or today
        ).strip() or today
        reset_age_days = _engine_reset_age_days(
            mode, saved_reset_date, today
        )
        _reset_dates = LIVE_CONFIG.get("_ENGINE_RESET_DATE") or {}
        if not isinstance(_reset_dates, dict):
            _reset_dates = {}
        else:
            _reset_dates = dict(_reset_dates)
        _reset_dates[mode] = saved_reset_date
        LIVE_CONFIG["_ENGINE_RESET_DATE"] = _reset_dates

        saved_trend = _ai_norm_direction(
            saved.get("TREND_DIRECTION", "NEUTRAL")
        )
        saved_final = _ai_norm_direction(
            saved.get("FINAL_SIGNAL_DIRECTION", "NEUTRAL")
        )
        saved_last_directional = _ai_norm_direction(
            saved.get("LAST_DIRECTIONAL_SIGNAL", "NEUTRAL")
        )
        last_confirmed = _ai_norm_direction(
            saved.get("LAST_CONFIRMED_SIGNAL", "NEUTRAL")
        )
        # Preserve the saved Local AI status fields independently of the Quant direction.
        # Older state files may contain only AI_TREND_DIRECTION.
        saved_ai_direction = _ai_norm_direction(
            saved.get("AI_FINAL_DIRECTION", saved.get("AI_TREND_DIRECTION", "NEUTRAL"))
        )

        # 10.08.10: 같은 거래일에 저장된 실제 방향을 우선 복원한다.
        # 일시적인 NEUTRAL이 저장되어 있어도 마지막 BULLISH/BEARISH를 되살린다.
        saved_trend = "NEUTRAL"
        recovered_from = "NONE"
        for _candidate, _source in (
            (saved_final, "FINAL_SIGNAL_DIRECTION"),
            (saved_last_directional, "LAST_DIRECTIONAL_SIGNAL"),
            (last_confirmed, "LAST_CONFIRMED_SIGNAL"),
            (saved.get("TREND_DIRECTION", "NEUTRAL"), "TREND_DIRECTION"),
        ):
            _candidate = _ai_norm_direction(_candidate)
            if _candidate in ("BULLISH", "BEARISH"):
                saved_trend = _candidate
                recovered_from = _source
                break

        if reset_age_days is None or reset_age_days >= ENGINE_SESSION_RESET_INTERVAL_DAYS:
            log_to_file(
                f"ℹ️ [STATE] {mode} 엔진 상태 만료 "
                f"| 마지막 초기화={saved_reset_date} | 현재={today} "
                f"| 경과={reset_age_days}일 | saved={saved_trend}"
            )
            LIVE_CONFIG["_STATE_RESTORED"] = False
            LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
            _clear_directional_display_memory(mode)
            return "stale"
        # Restore display memory independently from the current live direction.
        _target_map = LIVE_CONFIG.get("_LAST_DIRECTIONAL_TARGET_BY_MODE")
        if not isinstance(_target_map, dict):
            _target_map = {}
            LIVE_CONFIG["_LAST_DIRECTIONAL_TARGET_BY_MODE"] = _target_map
        _saved_target = str(saved.get("LAST_DIRECTIONAL_TARGET") or "").upper().strip()
        _valid_targets = {
            str(_directional_target_ticker(mode, "BULLISH")).upper().strip(),
            str(_directional_target_ticker(mode, "BEARISH")).upper().strip(),
        }
        if _saved_target not in _valid_targets:
            _saved_target = _directional_target_ticker(mode, saved_trend)
        if _saved_target in _valid_targets:
            _target_map[mode] = _saved_target
        else:
            _target_map.pop(mode, None)

        _angle_map = LIVE_CONFIG.get("_SESSION_EMA_LAST_VALID_ANGLE")
        if not isinstance(_angle_map, dict):
            _angle_map = {}
            LIVE_CONFIG["_SESSION_EMA_LAST_VALID_ANGLE"] = _angle_map
        # 11.21.01: Restore the two-completed-bar EMA direction confirmation latch.
        _confirmation_map = LIVE_CONFIG.get("_SESSION_EMA_DIRECTION_CONFIRMATION_STATE")
        if not isinstance(_confirmation_map, dict):
            _confirmation_map = {}
        _saved_confirmation = saved.get("SESSION_EMA_DIRECTION_CONFIRMATION_STATE")
        if isinstance(_saved_confirmation, dict):
            _restored_confirmation = dict(_saved_confirmation)
            _restored_direction = _ai_norm_direction(
                _restored_confirmation.get("direction") or saved_trend
            )
            _restored_last_confirmed = _ai_norm_direction(
                _restored_confirmation.get("last_confirmed_direction")
                or _restored_direction
            )
            _restored_pending = _ai_norm_direction(
                _restored_confirmation.get("pending_direction")
            )
            try:
                _restored_pending_count = max(
                    0, int(_restored_confirmation.get("pending_count", 0) or 0)
                )
            except (TypeError, ValueError, OverflowError):
                _restored_pending_count = 0
            if _restored_pending not in ("BULLISH", "BEARISH") or _restored_pending_count > 1:
                _restored_pending = "NEUTRAL"
                _restored_pending_count = 0
            _confirmation_date = str(
                _restored_confirmation.get("session_date") or saved_date or ""
            ).strip()
            if _confirmation_date != today:
                _restored_pending = "NEUTRAL"
                _restored_pending_count = 0
                _restored_confirmation["last_bar_key"] = ""
            _restored_confirmation.update({
                "direction": _restored_direction,
                "last_confirmed_direction": _restored_last_confirmed,
                "pending_direction": (
                    _restored_pending if _restored_pending_count > 0 else ""
                ),
                "pending_count": _restored_pending_count,
                "session_date": today,
            })
            _confirmation_map[mode] = _restored_confirmation
        else:
            # Migrate existing state files without the two-bar latch.
            _confirmation_map[mode] = {
                "direction": saved_trend,
                "last_confirmed_direction": (
                    saved_trend if saved_trend in ("BULLISH", "BEARISH") else "NEUTRAL"
                ),
                "pending_direction": "",
                "pending_count": 0,
                "last_bar_key": "",
                "session_date": today,
            }
        LIVE_CONFIG["_SESSION_EMA_DIRECTION_CONFIRMATION_STATE"] = _confirmation_map

        _saved_angle = saved.get("SESSION_EMA_LAST_VALID_ANGLE")
        _angle_restored = False
        if isinstance(_saved_angle, dict):
            try:
                _angle_value = float(_saved_angle.get("angle_degrees"))
                _angle_session = str(_saved_angle.get("session") or "").upper().strip()
                _angle_date = str(_saved_angle.get("session_date") or saved_date or "").strip()
                _angle_age = _engine_reset_age_days(mode, _angle_date, today)
                if (
                    np.isfinite(_angle_value)
                    and _angle_session in ("DAY", "PREMARKET", "REGULAR", "AFTER")
                    and _angle_age is not None
                    and _angle_age < ENGINE_SESSION_RESET_INTERVAL_DAYS
                ):
                    _angle_map[mode] = {
                        "angle_degrees": _angle_value,
                        "session": _angle_session,
                        "session_date": _angle_date,
                        "bar_key": str(_saved_angle.get("bar_key") or ""),
                    }
                    _angle_restored = True
            except (TypeError, ValueError, OverflowError):
                _angle_restored = False
        if not _angle_restored:
            _angle_map.pop(mode, None)

        if saved_date and saved_date != today:
            log_to_file(
                f"🔄 [STATE] {mode} 이전 거래일 상태 이어받기 "
                f"{saved_date}→{today} | 마지막 엔진 초기화={saved_reset_date} "
                f"| 경과={reset_age_days}일 | saved={saved_trend}"
            )

        # Restore the same-day early-warning latch so a restart cannot repeat
        # an already delivered USA reversal observation.
        if mode == "USA":
            _saved_early_warning = saved.get("USA_EARLY_WARNING_ALERT_STATE") or {}
            if isinstance(_saved_early_warning, dict):
                for _ticker, _record in _saved_early_warning.items():
                    if not isinstance(_record, dict):
                        continue
                    _warning_direction = str(
                        _record.get("last_direction") or ""
                    ).upper().strip()
                    _warning_date = str(
                        _record.get("last_session_date") or ""
                    ).strip()
                    _warning_trend = str(
                        _record.get("last_confirmed_direction") or ""
                    ).upper().strip()
                    if (
                        _warning_direction in ("BULLISH", "BEARISH")
                        and _warning_date == today
                        and _warning_trend in ("BULLISH", "BEARISH", "NEUTRAL")
                    ):
                        _warning_history = USA_EARLY_WARNING_STATE.setdefault(
                            str(_ticker).upper().strip(), {"samples": []}
                        )
                        _warning_history["last_direction"] = _warning_direction
                        _warning_history["last_session_date"] = _warning_date
                        _warning_history["last_confirmed_direction"] = _warning_trend

        # 11.18.13: Restore the selected primary ETF trend for up to the two-day engine window.
        _saved_primary_trend = saved.get("PRIMARY_TREND_STATE")
        _primary_trend_map = LIVE_CONFIG.get("_PRIMARY_TREND_STATE") or {}
        if not isinstance(_primary_trend_map, dict):
            _primary_trend_map = {}
        if isinstance(_saved_primary_trend, dict) and str(_saved_primary_trend.get("direction") or "").upper().strip() in ("BULLISH", "BEARISH"):
            _primary_trend_map[mode] = dict(_saved_primary_trend)
        else:
            _primary_trend_map.pop(mode, None)
        LIVE_CONFIG["_PRIMARY_TREND_STATE"] = _primary_trend_map

        # 11.20.01: Restore the current-session whipsaw wait/sequence state after restart.
        _saved_whipsaw_state = saved.get("EMA520_WHIPSAW_GUARD_STATE")
        _whipsaw_state_map = LIVE_CONFIG.get("_EMA520_WHIPSAW_GUARD_STATE") or {}
        if not isinstance(_whipsaw_state_map, dict):
            _whipsaw_state_map = {}
        if (
            isinstance(_saved_whipsaw_state, dict)
            and str(_saved_whipsaw_state.get("session_date") or "").strip() == today
        ):
            _whipsaw_state_map[mode] = dict(_saved_whipsaw_state)
        else:
            _whipsaw_state_map.pop(mode, None)
        LIVE_CONFIG["_EMA520_WHIPSAW_GUARD_STATE"] = _whipsaw_state_map

        # 10.24.01: Restore same-trading-day chop lock and recent transition timestamps after restart.
        _saved_chop_state = saved.get("CHOP_BREAKER_STATE")
        _chop_state_map = LIVE_CONFIG.get("_CHOP_BREAKER_STATE") or {}
        if not isinstance(_chop_state_map, dict):
            _chop_state_map = {}
        if (
            isinstance(_saved_chop_state, dict)
            and str(_saved_chop_state.get("session_date") or "") == today
        ):
            _restored_chop = dict(_saved_chop_state)
            _window_sec = max(
                5 * 60.0,
                float(LIVE_CONFIG.get("CHOP_BREAKER_WINDOW_MINUTES", 45) or 45) * 60.0,
            )
            _chop_transitions = _restored_chop.get("transitions") or []
            if isinstance(_chop_transitions, list):
                _restored_chop["transitions"] = [
                    item for item in _chop_transitions
                    if isinstance(item, dict)
                    and 0 <= time.time() - float(item.get("ts", 0) or 0) <= _window_sec
                ][-20:]
            else:
                _restored_chop["transitions"] = []
            _chop_state_map[mode] = _restored_chop
            if bool(_restored_chop.get("paused", False)):
                log_to_file(
                    f"🛑 [CHOP CIRCUIT BREAKER RESTORE] {mode} "
                    f"당일 신규진입 중단 복원 | {_restored_chop.get('pause_reason') or '방향전환 반복'}"
                )
        else:
            _chop_state_map.pop(mode, None)
        LIVE_CONFIG["_CHOP_BREAKER_STATE"] = _chop_state_map

        # 10.18.9: restore USA's fixed reference price and one-flip latch across process restarts.
        if mode == "USA":
            _saved_fixed_state = saved.get("USA_FIXED_TREND_STATE")
            _fixed_state_ok = False
            if isinstance(_saved_fixed_state, dict):
                try:
                    _fixed_reference = float(_saved_fixed_state.get("reference_price"))
                except (TypeError, ValueError):
                    _fixed_reference = 0.0
                _fixed_direction = str(_saved_fixed_state.get("direction") or "").upper().strip()
                _fixed_initial_direction = str(_saved_fixed_state.get("initial_direction") or "").upper().strip()
                _fixed_state_ok = (
                    str(_saved_fixed_state.get("session_date") or "") == today
                    and _fixed_direction in ("NEUTRAL", "BULLISH", "BEARISH")
                    and _fixed_initial_direction in ("NEUTRAL", "BULLISH", "BEARISH")
                    and _fixed_reference > 0
                )
            LIVE_CONFIG["_USA_FIXED_TREND_STATE"] = (
                dict(_saved_fixed_state) if _fixed_state_ok else {}
            )

        # 10.16.09: 같은 거래일의 방향 전환 기준가를 복원한다. 구버전 상태에는 없으므로 안전하게 미설정한다.
        _close_anchor_states = LIVE_CONFIG.get("_CLOSE_CHANGE_ANCHOR_STATE") or {}
        _saved_close_anchor = saved.get("CLOSE_CHANGE_ANCHOR")
        _restored_close_anchor = {
            "price": None, "bar_key": "", "direction": "NEUTRAL", "session_date": today,
        }
        if isinstance(_saved_close_anchor, dict):
            try:
                _saved_anchor_price = float(_saved_close_anchor.get("price"))
            except (TypeError, ValueError):
                _saved_anchor_price = None
            _saved_anchor_direction = str(
                _saved_close_anchor.get("direction") or "NEUTRAL"
            ).upper().strip()
            _saved_anchor_date = str(
                _saved_close_anchor.get("session_date") or saved_date
            ).strip()
            _saved_anchor_age_days = _engine_reset_age_days(
                mode, _saved_anchor_date, today
            )
            if (
                _saved_anchor_price is not None
                and _saved_anchor_price > 0
                and _saved_anchor_direction in ("BULLISH", "BEARISH")
                and _saved_anchor_age_days is not None
                and _saved_anchor_age_days < ENGINE_SESSION_RESET_INTERVAL_DAYS
                and reset_age_days is not None
                and reset_age_days < ENGINE_SESSION_RESET_INTERVAL_DAYS
            ):
                _restored_close_anchor = {
                    "price": _saved_anchor_price,
                    "bar_key": str(_saved_close_anchor.get("bar_key") or ""),
                    "direction": _saved_anchor_direction,
                    "session_date": today,
                }
        _close_anchor_states[mode] = _restored_close_anchor
        LIVE_CONFIG["_CLOSE_CHANGE_ANCHOR_STATE"] = _close_anchor_states

        # 10.14.16: 같은 거래일의 개장 워밍업 상태도 복구해 반복 방출을 막는다.
        _open_warmup_session_key = str(
            saved.get("OPEN_WARMUP_SESSION_KEY") or ""
        ).strip()
        _open_warmup_released_key = str(
            saved.get("OPEN_WARMUP_RELEASED_KEY") or ""
        ).strip()
        if mode == "KOR":
            LIVE_CONFIG["_KOR_OPEN_WARMUP_SESSION_KEY"] = _open_warmup_session_key
            LIVE_CONFIG["_KOR_OPEN_WARMUP_RELEASED_KEY"] = _open_warmup_released_key
        else:
            LIVE_CONFIG["_USA_OPEN_WARMUP_SESSION_KEY"] = _open_warmup_session_key
            LIVE_CONFIG["_USA_OPEN_WARMUP_RELEASED_KEY"] = _open_warmup_released_key

        age = max(
            0,
            int(
                time.time()
                - float(saved.get("ts", 0) or 0)
            ),
        )

        # 11.27.18: Remove obsolete KOR restore guard cleanup; saved-state recovery
        # must not reference a deleted runtime guard mapping.
        LIVE_CONFIG["TREND_DIRECTION"] = saved_trend
        LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = saved_trend
        LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = (
            saved_trend
            if saved_trend in ("BULLISH", "BEARISH")
            else None
        )
        LIVE_CONFIG["_LAST_TIMING_ALERT_DIRECTION"] = dict(
            saved.get("LAST_TIMING_ALERT_DIRECTION", {}) or {}
        )
        # 11.05.22: Restore the per-session Direction notice dedupe record.
        _saved_direction_notice = saved.get("LAST_DIRECTION_STATUS_NOTICE")
        if isinstance(_saved_direction_notice, dict):
            _direction_notice_state = LIVE_CONFIG.setdefault("_LAST_DIRECTION_STATUS_NOTICE", {})
            _direction_notice_state[mode] = dict(_saved_direction_notice)

        # 10.20.10: 성공한 마지막 매매 알림/발생시각을 같은 세션에서 복원한다.
        # 이전 버전 상태에는 원문이 없으므로 성공 전송 로그를 먼저 찾고,
        # 그마저 없을 때만 기존 저장 timestamp를 보조값으로 사용한다.
        _timing_records = LIVE_CONFIG.setdefault("_LAST_TIMING_ALERT_RECORD", {})
        _saved_timing_direction = _last_timing_direction_for_mode(
            saved.get("LAST_TIMING_ALERT_DIRECTION", {}) or {}, mode
        )
        _saved_timing_ts = 0.0
        try:
            _saved_timing_ts = float(saved.get("TIMING_ALERT_LAST_TS", 0) or 0)
        except (TypeError, ValueError):
            _saved_timing_ts = 0.0
        _saved_timing_record = saved.get("LAST_TIMING_ALERT_RECORD")
        _timing_record_ok = False
        if (
            saved_trend in ("BULLISH", "BEARISH")
            and _saved_timing_direction == saved_trend
            and isinstance(_saved_timing_record, dict)
            and str(_saved_timing_record.get("direction") or "").upper().strip() == saved_trend
            and str(_saved_timing_record.get("session_date") or "").strip() == today
        ):
            try:
                _saved_record_ts = float(_saved_timing_record.get("signal_ts") or 0)
                _saved_record_dt = datetime.fromtimestamp(
                    _saved_record_ts, ZoneInfo("Asia/Seoul")
                )
                _timing_record_ok = (
                    _saved_record_ts > 0
                    and _saved_record_ts <= time.time() + 5
                    and time.time() - _saved_record_ts <= 24 * 3600
                    and _session_date_for_timestamp(mode, _saved_record_dt) == today
                )
            except Exception:
                _timing_record_ok = False
        if _timing_record_ok:
            _timing_records[mode] = dict(_saved_timing_record)
        else:
            _timing_records.pop(mode, None)
            if (
                saved_trend in ("BULLISH", "BEARISH")
                and _saved_timing_direction == saved_trend
            ):
                _legacy_record = _recover_legacy_timing_alert_from_logs(
                    mode, today, _saved_timing_direction
                )
                if not _legacy_record and _saved_timing_ts > 0:
                    try:
                        _legacy_dt = datetime.fromtimestamp(
                            _saved_timing_ts, ZoneInfo("Asia/Seoul")
                        )
                        if (
                            _session_date_for_timestamp(mode, _legacy_dt) == today
                            and time.time() - _saved_timing_ts <= 24 * 3600
                            and _saved_timing_ts <= time.time() + 5
                        ):
                            _legacy_session = (
                                "REGULAR" if mode == "KOR"
                                else get_usa_session(_legacy_dt)
                            )
                            _legacy_time = _legacy_dt.strftime("%Y-%m-%d %H:%M:%S")
                            _legacy_label = (
                                "BULLISH (상승)" if _saved_timing_direction == "BULLISH"
                                else "BEARISH (하락)"
                            )
                            _legacy_record = {
                                "direction": _saved_timing_direction,
                                "execution_direction": _saved_timing_direction,
                                "signal_ts": _saved_timing_ts,
                                "signal_time_kst": _legacy_time,
                                "session_date": today,
                                "session": _legacy_session,
                                "message": (
                                    f"📌 [매매] {mode} | {_legacy_session} (이전 상태 복원)\n"
                                    f"• 방향: 이전 알림 → {_legacy_label}\n"
                                    "• 구버전 상태 파일에서 복원한 신호입니다."
                                ),
                                "recovered_from": "LEGACY_STATE",
                            }
                    except Exception:
                        _legacy_record = None
                if isinstance(_legacy_record, dict):
                    _timing_records[mode] = dict(_legacy_record)
                    log_to_file(
                        f"🔄 [STARTUP SIGNAL RESTORE] {mode} 이전 매매 알림 복구 "
                        f"| direction={_legacy_record.get('direction')} "
                        f"| time={_legacy_record.get('signal_time_kst')}"
                    )

        # 10.08.08: 횟수 제한 상태는 복원하지 않는다.
        # 10분 재전환 쿨다운에 필요한 마지막 Telegram 시각만 복원한다.
        LIVE_CONFIG["_TIMING_ALERT_LAST_TS"] = float(
            saved.get("TIMING_ALERT_LAST_TS", 0) or 0
        )

        LIVE_CONFIG["AI_TREND_DIRECTION"] = saved_ai_direction
        LIVE_CONFIG["AI_FINAL_DIRECTION"] = saved_ai_direction

        LIVE_CONFIG["PENDING_SIGNAL"] = saved.get("PENDING_SIGNAL")
        LIVE_CONFIG["PENDING_COUNT"] = int(
            saved.get("PENDING_COUNT", 0) or 0
        )
        LIVE_CONFIG["PENDING_BAR_KEY"] = saved.get(
            "PENDING_BAR_KEY"
        )
        LIVE_CONFIG["ST_FLIP_TS"] = float(
            saved.get("ST_FLIP_TS", 0) or 0
        )
        # LAST_CONFIRMED_SIGNAL은 위에서 방향성 값으로 정규화해 복원했다.
        LIVE_CONFIG["SESSION_OPEN_RESET_KEY"] = str(
            saved.get("SESSION_OPEN_RESET_KEY", "") or ""
        )
        LIVE_CONFIG["SESSION_CLOSE_RESET_KEY"] = str(
            saved.get("SESSION_CLOSE_RESET_KEY", "") or ""
        )
        if mode == "KOR":
            LIVE_CONFIG["_KOR_SESSION_NOTICE_KEY"] = str(
                saved.get("KOR_SESSION_NOTICE_KEY", "") or ""
            )
        LIVE_CONFIG["_ENGINE_SESSION"] = f"{mode}:{today}"

        # KOR/USA 레거시 추세엔진 후보를 같은 세션에서 복원한다.
        # 구버전 파일은 USA 전용 키만 갖고 있다.
        candidate = saved.get("_ST_CANDIDATE")
        candidate_bar = saved.get("_ST_CANDIDATE_BAR")
        candidate_count = saved.get("_ST_CANDIDATE_COUNT")
        if mode == "USA":
            if candidate is None:
                candidate = saved.get("_USA_ST_CANDIDATE")
            if candidate_bar is None:
                candidate_bar = saved.get("_USA_ST_CANDIDATE_BAR")
            if candidate_count is None:
                candidate_count = saved.get("_USA_ST_CANDIDATE_COUNT", 0)
        LIVE_CONFIG[f"_{mode}_ST_CANDIDATE"] = candidate
        LIVE_CONFIG[f"_{mode}_ST_CANDIDATE_BAR"] = candidate_bar
        LIVE_CONFIG[f"_{mode}_ST_CANDIDATE_COUNT"] = int(candidate_count or 0)

        LIVE_CONFIG["_STATE_RESTORED"] = (
            saved_trend in ("BULLISH", "BEARISH")
        )
        LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = saved_trend
        LIVE_CONFIG["_STATE_RESTORED_SESSION_DATE"] = (
            saved_date if saved_trend in ("BULLISH", "BEARISH") else ""
        )
        try:
            LIVE_CONFIG["_STATE_RESTORED_TS"] = (
                float(saved.get("ts", 0) or 0)
                if saved_trend in ("BULLISH", "BEARISH") else 0.0
            )
        except (TypeError, ValueError, OverflowError):
            LIVE_CONFIG["_STATE_RESTORED_TS"] = 0.0

        _saved_ema_action_state = saved.get("EMA_PRIMARY_BOS_ACTION_STATE")
        if isinstance(_saved_ema_action_state, dict):
            _ema_action_states = LIVE_CONFIG.get("_EMA_PRIMARY_BOS_ACTION_STATE") or {}
            if not isinstance(_ema_action_states, dict):
                _ema_action_states = {}
            _ema_action_states[mode] = dict(_saved_ema_action_state)
            LIVE_CONFIG["_EMA_PRIMARY_BOS_ACTION_STATE"] = _ema_action_states

        _saved_direction_event_state = saved.get("FINAL_DIRECTION_EVENT_STATE")
        if isinstance(_saved_direction_event_state, dict):
            _direction_event_states = LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE") or {}
            if not isinstance(_direction_event_states, dict):
                _direction_event_states = {}
            _direction_event_states[mode] = dict(_saved_direction_event_state)
            LIVE_CONFIG["_FINAL_DIRECTION_EVENT_STATE"] = _direction_event_states

        _bos_states = LIVE_CONFIG.get("_SWING_BOS_5M_ALERT_STATE") or {}
        if not isinstance(_bos_states, dict):
            _bos_states = {}
        _saved_bos_state = saved.get("SWING_BOS_5M_STATE")
        if isinstance(_saved_bos_state, dict):
            _restored_bos_state = dict(_saved_bos_state)
            _restored_direction = normalize_bos_direction(
                _restored_bos_state.get("direction")
            )
            _restored_bos_state.setdefault("bos_direction", _restored_direction)
            _legacy_event_key = str(_restored_bos_state.get("event_key") or "")
            if "bos_event_key" not in _restored_bos_state:
                _restored_bos_state["bos_event_key"] = (
                    "" if _legacy_event_key.startswith("PRICE_ACTION_SHOCK:")
                    else _legacy_event_key
                )
            if "bos_last_confirmed_bar_key" not in _restored_bos_state:
                _restored_bos_state["bos_last_confirmed_bar_key"] = (
                    "" if _legacy_event_key.startswith("PRICE_ACTION_SHOCK:")
                    else str(_restored_bos_state.get("last_confirmed_bar_key") or "")
                )
            _restored_bos_state.setdefault(
                "bos_last_confirmed_bar_close_key",
                completed_5m_bar_close_key(
                    _restored_bos_state.get("bos_last_confirmed_bar_key")
                ),
            )
            _pa_direction = normalize_bos_direction(
                _restored_bos_state.get("price_action_direction")
            )
            _pa_confirm_key = str(
                _restored_bos_state.get("price_action_confirm_bar_key") or ""
            )
            _restored_bos_state.setdefault(
                "price_action_active",
                bool(_pa_direction in ("BULLISH", "BEARISH") and _pa_confirm_key),
            )
            _bos_states[mode] = _restored_bos_state
        else:
            _bos_states[mode] = {
                "direction": "NEUTRAL",
                "event_key": "",
                "bos_direction": "NEUTRAL",
                "bos_event_key": "",
                "bos_last_confirmed_bar_key": "",
                "bos_last_confirmed_bar_close_key": "",
                "price_action_active": False,
                "price_action_event_key": "",
                "price_action_direction": "NEUTRAL",
                "price_action_bar_key": "",
                "price_action_confirm_bar_key": "",
            }
        LIVE_CONFIG["_SWING_BOS_5M_ALERT_STATE"] = _bos_states

        if (
            MAIN_SIGNAL_SOURCE != "SESSION_EMA"
            and bool(LIVE_CONFIG.get("SWING_BOS_5M_FINAL_DIRECTION_ENABLED", True))
        ):
            _restored_bos_state = _bos_states[mode]
            _pa_active = bool(_restored_bos_state.get("price_action_active"))
            saved_trend = resolve_effective_bos_direction(
                _restored_bos_state.get("bos_direction"),
                _restored_bos_state.get("bos_last_confirmed_bar_key"),
                _restored_bos_state.get("price_action_direction") if _pa_active else "NEUTRAL",
                _restored_bos_state.get("price_action_confirm_bar_key"),
            )
            _restored_bos_state["direction"] = saved_trend
            LIVE_CONFIG["TREND_DIRECTION"] = saved_trend
            LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = saved_trend
            LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = (
                saved_trend if saved_trend in ("BULLISH", "BEARISH") else None
            )
            LIVE_CONFIG["_STATE_RESTORED"] = saved_trend in ("BULLISH", "BEARISH")
            LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = saved_trend

        restore_msg = (
            f"✅ [STATE] {age}초 전 상태 복원 | "
            f"{mode} {saved_trend} | {today} | from={recovered_from}"
        )
        log_to_all(COL_SUMM, restore_msg)

        # 10.13.11: 복원 방향은 직전 저장값일 뿐 현재 방향이 아니다.
        # 서버 재시작 직후 저장된 BULLISH/BEARISH를 Telegram 현재 상태처럼 보내지 않고,
        # 최신 Quant 계산으로 방향이 확인된 경우에만 별도 상태/전환 알림을 보낸다.
        log_to_file(
            f"ℹ️ [STATE] 저장 방향 Telegram 알림 생략 | "
            f"{mode} {saved_trend} | 최신 Quant 확인 후 현재 방향 알림"
        )

        return "restored"

    except Exception as e:
        log_to_file(
            f"⚠️ [STATE] {mode} 상태 복원 실패: {e}"
        )
        LIVE_CONFIG["_STATE_RESTORED"] = False
        LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
        return "error"




# def fetch_market_dataframe(ticker, mode="KOR"):
#     """분봉 데이터프레임 반환 (KOR: API, USA: 버퍼 기반)"""
#     global USA_PRICE_BUFFER

#     if mode == "KOR":
#         headers = build_headers("FHKST03010230")
#         if not headers:
#             return pd.DataFrame()

#         now = datetime.now()
#         params = {
#             "FID_COND_MRKT_DIV_CODE": "J",
#             "FID_INPUT_ISCD": ticker,
#             "FID_INPUT_DATE_1": now.strftime("%Y%m%d"),
#             "FID_INPUT_HOUR_1": now.strftime("%H%M%S"),
#             "FID_PW_DATA_INCU_YN": "Y",
#             "FID_FAKE_TICK_INCU_YN": "N",
#         }

#         try:
#             url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice"
#             res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
#             if res.get("rt_cd") == "0" and res.get("output2"):
#                 df = pd.DataFrame(res["output2"])
#                 for col in ["stck_prpr", "stck_oprc", "stck_hgpr", "stck_lwpr", "cntg_vol"]:
#                     if col in df.columns:
#                         df[col] = pd.to_numeric(df[col], errors="coerce")
#                 return df.iloc[::-1].reset_index(drop=True)
#         except Exception as e:
#             log_to_file(f"⚠️ [KOR] 분봉 데이터 수집 에러 ({ticker}): {e}")
#         return pd.DataFrame()

#     elif mode == "USA":
#         ticker = str(ticker).strip().upper()
#         if not ticker or ticker.isdigit():
#             return pd.DataFrame()

#         price = fetch_current_price(ticker, mode="USA")
#         if price <= 0:
#             return pd.DataFrame()

#         if ticker not in USA_PRICE_BUFFER:
#             USA_PRICE_BUFFER[ticker] = []

#         now = datetime.now()
#         current_min_key = now.strftime("%Y%m%d%H%M")
#         buf = USA_PRICE_BUFFER[ticker]

#         if buf:
#             last = buf[-1]
#             last_min_key = last.get("minute_key", "")
#             if last_min_key == current_min_key:
#                 last["stck_prpr"] = price
#                 prev_h = float(last.get("stck_hgpr", price) or price)
#                 prev_l = float(last.get("stck_lwpr", price) or price)
#                 last["stck_hgpr"] = max(prev_h, price)
#                 last["stck_lwpr"] = min(prev_l, price)
#                 if not last.get("stck_oprc"):
#                     last["stck_oprc"] = price
#             else:
#                 buf.append({
#                     "minute_key": current_min_key,
#                     "stck_bsop_date": now.strftime("%Y%m%d"),
#                     "stck_cntg_hour": now.strftime("%H%M00"),
#                     "stck_oprc": price,
#                     "stck_hgpr": price,
#                     "stck_lwpr": price,
#                     "stck_prpr": price,
#                 })
#                 save_usa_buffer()
#         else:
#             buf.append({
#                 "minute_key": current_min_key,
#                 "stck_bsop_date": now.strftime("%Y%m%d"),
#                 "stck_cntg_hour": now.strftime("%H%M00"),
#                 "stck_oprc": price,
#                 "stck_hgpr": price,
#                 "stck_lwpr": price,
#                 "stck_prpr": price,
#             })
#             save_usa_buffer()

#         max_len = LIVE_CONFIG.get("MAX_BUFFER_LEN", 60)
#         if len(buf) > max_len:
#             buf = buf[-max_len:]
#             USA_PRICE_BUFFER[ticker] = buf

#         df = pd.DataFrame(buf)
#         for col in ["stck_prpr", "stck_oprc", "stck_hgpr", "stck_lwpr"]:
#             if col in df.columns:
#                 df[col] = pd.to_numeric(df[col], errors="coerce")
#             elif col != "stck_prpr" and "stck_prpr" in df.columns:
#                 df[col] = df["stck_prpr"]
#         if "stck_oprc" in df.columns:
#             df["stck_oprc"] = df["stck_oprc"].fillna(df["stck_prpr"])
#         if "stck_hgpr" in df.columns:
#             df["stck_hgpr"] = df["stck_hgpr"].fillna(df["stck_prpr"])
#         if "stck_lwpr" in df.columns:
#             df["stck_lwpr"] = df["stck_lwpr"].fillna(df["stck_prpr"])

#         # 데이터가 1개일 때만 더미 추가 (bars 증가 유지)
#         if len(df) == 1:
#             dummy_row = df.iloc[0].copy()
#             dummy_row["minute_key"] = "000000000000"
#             dummy_row["stck_cntg_hour"] = "000000"
#             df = pd.concat([pd.DataFrame([dummy_row]), df], ignore_index=True)

#         return df

#     log_to_file("⚠️ [DATAFRAME] 지원하지 않는 mode")
#     return pd.DataFrame()


def fetch_usa_kis_minute_dataframe(ticker, force_refresh=False):
    """Fetch KIS overseas 1-minute candles; never synthesize EMA/BOS bars from quotes."""
    ticker = str(ticker or "").upper().strip()
    if not ticker or ticker.isdigit():
        return pd.DataFrame()

    session = str(LIVE_CONFIG.get("USA_SESSION") or get_usa_session()).upper().strip()
    exchange = (
        "BAA" if session == "DAY" and ticker in ("SOXL", "SOXS")
        else "AMS" if ticker in ("SOXL", "SOXS")
        else "NAS"
    )
    # KIS overseas-stock xhms/minute_key is New York exchange time for BAA DAY as well.
    bar_timezone = usa_kis_bar_timezone(session)
    cache = LIVE_CONFIG.setdefault("_USA_KIS_MINUTE_DATA_CACHE", {})
    cache_key = f"{ticker}:{exchange}:{bar_timezone}"
    cached = cache.get(cache_key) if isinstance(cache, dict) else None
    now_ts = time.time()
    cache_ttl = max(5.0, float(LIVE_CONFIG.get("USA_KIS_MINUTE_CACHE_TTL_SEC", 15.0) or 15.0))

    if (
        not force_refresh
        and isinstance(cached, dict)
        and isinstance(cached.get("frame"), pd.DataFrame)
        and not cached["frame"].empty
        and 0 <= now_ts - float(cached.get("fetched_at") or 0.0) < cache_ttl
    ):
        out = cached["frame"].copy()
        out.attrs["bar_timezone"] = bar_timezone
        out.attrs["kis_source"] = True
        out.attrs["ticker"] = ticker
        return out

    headers = build_headers("HHDFS76950200")
    if not headers:
        return pd.DataFrame()
    url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice"
    params = {
        "AUTH": "",
        "EXCD": exchange,
        "SYMB": ticker,
        "NMIN": "1",
        "PINC": "1",
        "NEXT": "",
        "NREC": "120",
        "FILL": "",
        "KEYB": "",
    }

    try:
        response = kis_request("GET", url, headers=headers, params=params, timeout=5)
        payload = response.json() if response is not None else {}
        if str(payload.get("rt_cd") or "") != "0":
            log_event_keepalive(
                f"USA_KIS_MINUTE_FETCH_{ticker}",
                f"⚠️ [USA KIS MINUTE] {ticker} 조회 실패 "
                f"| {payload.get('msg_cd') or '-'} {payload.get('msg1') or ''}",
                interval_sec=60,
            )
            return (
                cached["frame"].copy()
                if isinstance(cached, dict) and isinstance(cached.get("frame"), pd.DataFrame)
                else pd.DataFrame()
            )

        raw_rows = payload.get("output2") or payload.get("output") or []
        if isinstance(raw_rows, dict):
            raw_rows = [raw_rows]
        if not isinstance(raw_rows, list) or not raw_rows:
            return (
                cached["frame"].copy()
                if isinstance(cached, dict) and isinstance(cached.get("frame"), pd.DataFrame)
                else pd.DataFrame()
            )

        rows = []
        for raw in raw_rows:
            if not isinstance(raw, dict):
                continue
            row = {str(k).lower(): v for k, v in raw.items()}

            def _pick(keys, default=""):
                for key in keys:
                    value = row.get(key.lower())
                    if value not in (None, ""):
                        return value
                return default

            def _num(keys, default=0.0):
                value = _pick(keys, None)
                try:
                    return float(str(value).replace(",", "").strip()) if value not in (None, "") else float(default)
                except (TypeError, ValueError, OverflowError):
                    return float(default)

            date_key = "".join(ch for ch in str(_pick(
                ("xymd", "stck_bsop_date", "date", "trade_date")
            )) if ch.isdigit())[:8]
            time_key = "".join(ch for ch in str(_pick(
                ("xhms", "stck_cntg_hour", "time", "trade_time")
            )) if ch.isdigit())[:6]
            if len(date_key) != 8 or len(time_key) < 4:
                continue
            minute_key = date_key + time_key[:4]
            close = _num(("last", "stck_prpr", "close", "clos"), 0.0)
            if close <= 0:
                continue
            open_price = _num(("open", "stck_oprc", "oprc"), close)
            high_price = _num(("high", "stck_hgpr", "hgpr"), max(open_price, close))
            low_price = _num(("low", "stck_lwpr", "lwpr"), min(open_price, close))
            volume = _num(("evol", "cntg_vol", "volume", "tvol"), 0.0)
            rows.append({
                "minute_key": minute_key,
                "stck_bsop_date": date_key,
                "stck_cntg_hour": time_key[:4] + "00",
                "stck_oprc": open_price,
                "stck_hgpr": max(high_price, open_price, close),
                "stck_lwpr": min(low_price, open_price, close),
                "stck_prpr": close,
                "open": open_price,
                "high": max(high_price, open_price, close),
                "low": min(low_price, open_price, close),
                "close": close,
                "volume": max(0.0, volume),
                "session": session,
            })

        if not rows:
            return pd.DataFrame()

        fresh = pd.DataFrame(rows).drop_duplicates(subset=["minute_key"], keep="last")
        fresh = fresh.sort_values("minute_key").reset_index(drop=True)

        # Keep KIS timestamps in New York exchange time for every USA session; do not reinterpret DAY as KST.
        previous = cached.get("frame") if isinstance(cached, dict) else None
        if isinstance(previous, pd.DataFrame) and not previous.empty:
            merged = pd.concat([previous, fresh], ignore_index=True)
            merged = merged.drop_duplicates(subset=["minute_key"], keep="last")
            fresh = merged.sort_values("minute_key").tail(1000).reset_index(drop=True)

        for column in ("stck_oprc", "stck_hgpr", "stck_lwpr", "stck_prpr", "open", "high", "low", "close", "volume"):
            fresh[column] = pd.to_numeric(fresh[column], errors="coerce")

        # Attach the USA market-cycle date to each exchange-timestamped KIS minute.
        # Completed rows are archived once so the next DAY session can seed EMA20.
        archive_session = {
            "PREMARKET": "PRE",
            "REGULAR": "REG",
        }.get(session, session)
        fresh["session_date"] = ""
        now_kst_floor = _as_kst_datetime().replace(second=0, microsecond=0)
        for row_index, row in fresh.iterrows():
            try:
                minute_key = str(row.get("minute_key") or "").strip()
                if not re.fullmatch(r"\d{12}", minute_key):
                    continue
                bar_kst = minute_key_to_kst(minute_key, bar_timezone)
                if bar_kst is None:
                    continue
                bar_kst = _as_kst_datetime(bar_kst)
                bar_session_date = str(
                    _usa_trade_date_for_session(bar_kst, archive_session) or ""
                ).replace("-", "")
                fresh.at[row_index, "session_date"] = bar_session_date

                # Exclude the current forming minute; only finalized KIS bars
                # are eligible for persistent EMA context.
                if (
                    archive_session not in ("DAY", "PRE", "REG", "AFTER")
                    or bar_kst >= now_kst_floor
                ):
                    continue

                bar_ny = datetime.strptime(
                    minute_key, "%Y%m%d%H%M"
                ).replace(tzinfo=ZoneInfo(bar_timezone))
                _archive_usa_session_bar(
                    ticker,
                    {
                        "minute_key": minute_key,
                        "session": archive_session,
                        "session_date": bar_session_date,
                        "ts_kst": bar_kst.isoformat(timespec="seconds"),
                        "ts_ny": bar_ny.isoformat(timespec="seconds"),
                        "stck_oprc": row.get("stck_oprc"),
                        "stck_hgpr": row.get("stck_hgpr"),
                        "stck_lwpr": row.get("stck_lwpr"),
                        "stck_prpr": row.get("stck_prpr"),
                        "volume": row.get("volume"),
                    },
                )
            except Exception as archive_exc:
                log_event_keepalive(
                    f"USA_KIS_MINUTE_ARCHIVE_{ticker}",
                    f"⚠️ [USA KIS ARCHIVE] {ticker} 분봉 저장 실패: "
                    f"{type(archive_exc).__name__}: {archive_exc}",
                    interval_sec=300,
                )

        fresh.attrs["bar_timezone"] = bar_timezone
        fresh.attrs["kis_source"] = True
        fresh.attrs["ticker"] = ticker
        cache[cache_key] = {"fetched_at": now_ts, "frame": fresh.copy()}
        log_event_keepalive(
            f"USA_KIS_MINUTE_SOURCE_{ticker}",
            f"📊 [USA KIS MINUTE SOURCE] {ticker} {exchange} 완료 1분봉 "
            f"| rows={len(fresh)} | source_timezone={bar_timezone} | session={session}",
            interval_sec=300,
        )
        return fresh.copy()
    except Exception as exc:
        log_event_keepalive(
            f"USA_KIS_MINUTE_EXCEPTION_{ticker}",
            f"⚠️ [USA KIS MINUTE] {ticker} 오류: {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
        if isinstance(cached, dict) and isinstance(cached.get("frame"), pd.DataFrame):
            return cached["frame"].copy()
        return pd.DataFrame()


def fetch_market_dataframe(ticker, mode="KOR"):
    """분봉 데이터프레임 반환
    KOR : KIS API 기반
    USA : 현재가 기반 1분봉 버퍼

    USA 버퍼는 GainzAlgo의 EMA 문맥을 위해 완료봉 이력을 보존한다.
    세션별 VWAP/거래량/돌파 조건은 각 봉의 session/session_date로 분리한다.
    """
    global USA_PRICE_BUFFER

    mode = str(mode or "KOR").upper().strip()
    if mode == "USA":
        return fetch_usa_kis_minute_dataframe(ticker)

    # =========================================================
    # KOR
    # =========================================================
    if mode == "KOR":
        headers = build_headers("FHKST03010230")

        if not headers:
            return pd.DataFrame()

        # 한국 시간 명시
        now = datetime.now(ZoneInfo("Asia/Seoul"))

        params = {
            "FID_COND_MRKT_DIV_CODE": "J",
            "FID_INPUT_ISCD": ticker,
            "FID_INPUT_DATE_1": now.strftime("%Y%m%d"),
            "FID_INPUT_HOUR_1": now.strftime("%H%M%S"),
            "FID_PW_DATA_INCU_YN": "Y",
            "FID_FAKE_TICK_INCU_YN": "N",
        }

        try:
            url = (
                f"{CONFIG['URL_BASE']}"
                "/uapi/domestic-stock/v1/quotations/"
                "inquire-time-dailychartprice"
            )

            res = kis_request(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=5,
            ).json()

            if res.get("rt_cd") == "0" and res.get("output2"):
                df = pd.DataFrame(res["output2"])

                for col in [
                    "stck_prpr",
                    "stck_oprc",
                    "stck_hgpr",
                    "stck_lwpr",
                    "cntg_vol",
                ]:
                    if col in df.columns:
                        df[col] = pd.to_numeric(
                            df[col],
                            errors="coerce",
                        )

                return df.iloc[::-1].reset_index(drop=True)

        except Exception as e:
            log_to_file(
                f"⚠️ [KOR] 분봉 데이터 수집 에러 "
                f"({ticker}): {e}"
            )

        return pd.DataFrame()

    # =========================================================
    # USA
    # =========================================================
    elif mode == "USA":
        ticker = str(ticker).strip().upper()

        if not ticker or ticker.isdigit():
            return pd.DataFrame()

        price = fetch_current_price(
            ticker,
            mode="USA",
        )

        if price <= 0:
            return pd.DataFrame()

        if ticker not in USA_PRICE_BUFFER:
            USA_PRICE_BUFFER[ticker] = []
        # -----------------------------------------------------
        # Use KST as the live clock; convert only to encode the KIS source bar key.
        # KIS overseas minute_key is New York exchange wall time, not a KST value.
        now_kst = _as_kst_datetime()
        now = now_kst.astimezone(ZoneInfo("America/New_York"))
        current_min_key = now.strftime("%Y%m%d%H%M")

        # -----------------------------------------------------
        # 세션 구분
        #
        # PRE   : 04:00 ~ 09:30 NY
        # REG   : 09:30 ~ 16:00 NY
        # AFTER : NY 16:00~18:00(DST) / 16:00~17:00(standard), KST 07:00 종료
        # GAP   : KST 07:00~10:00 주문 중단
        # DAY   : KST 10:00~17:00(DST) / 18:00(standard)
        #
        # ★ 11.05.09:
        # KST DAY 구간은 직전 미국 거래일의 마지막 구간으로 취급한다.
        # DAY 종료 직후 NY 04:00 PREMARKET이 시작되면 새 거래일 키로 전환한다.
        # 따라서 DAY 중 NY 자정이 지나도 버퍼/추세가 초기화되지 않는다.
        # -----------------------------------------------------
        # 10.10.06: 모든 USA 데이터 경로에서 get_usa_session()을 단일 기준으로 쓴다.
        # 기존 else -> DAY 분류는 NY 20:00~04:00 및 주말에도 DAY를 만들어,
        # 휴장 시간에 잘못된 DAY/PREMARKET baseline 대기 상태를 만들 수 있었다.
        public_session = get_usa_session(now_kst)
        current_session = {
            "DAY": "DAY",
            "PREMARKET": "PRE",
            "REGULAR": "REG",
            "AFTER": "AFTER",
            "CLOSED": "CLOSED",
        }.get(public_session, "CLOSED")

        if current_session == "CLOSED":
            return pd.DataFrame()

        # PREMARKET 시작 전 DAY는 직전 미국 거래일 데이터에 이어 붙인다.
        # 새 PREMARKET부터 현재 NY 거래일 키를 사용해 새 버퍼를 시작한다.
        # 11.06.05: Bar dates follow the same USA trade cycle used by
        # session notices, engine state, direction history and backtest records.
        current_date = _usa_trade_date_for_session(
            now, public_session
        ).replace("-", "")

        # 10.09.19: DAY/PREMARKET 세션이 바뀌어도 가격버퍼·구조상태·추세방향을 리셋하지 않는다.
        # 기존 흐름을 그대로 이어가며, 직전 확정 방향을 세션 시작에 1회 재알림 기준으로 사용한다.
        current_analysis_key = f"{current_date}:{current_session}"
        previous_analysis_key = str(
            LIVE_CONFIG.get("_USA_ANALYSIS_SESSION_KEY") or ""
        ).strip()
        if previous_analysis_key != current_analysis_key:
            is_session_notice_boundary = current_session in ("DAY", "PRE")
            if is_session_notice_boundary:
                previous_session_direction = str(
                    LIVE_CONFIG.get("_USA_LAST_DIRECTIONAL_SIGNAL") or ""
                ).upper().strip()
                if previous_session_direction not in ("BULLISH", "BEARISH"):
                    previous_session_direction = "NEUTRAL"
                    for _direction_key in (
                        "FINAL_SIGNAL_DIRECTION",
                        "LAST_CONFIRMED_SIGNAL",
                        "TREND_DIRECTION",
                    ):
                        _previous_candidate = str(
                            LIVE_CONFIG.get(_direction_key) or ""
                        ).upper().strip()
                        if _previous_candidate in ("BULLISH", "BEARISH"):
                            previous_session_direction = _previous_candidate
                            break

                new_session_label = (
                    "DAY 주간거래 (KST 10:00)"
                    if current_session == "DAY"
                    else (
                        f"PREMARKET (미장 프리마켓 시작 | "
                        f"{_usa_session_time_range_label('PREMARKET')})"
                    )
                )

                if previous_session_direction in ("BULLISH", "BEARISH"):
                    # 기존 방향을 건드리지 않고 세션 시작에 한 번 재알림한다.
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_DIRECTION"] = previous_session_direction
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_PENDING"] = current_analysis_key
                    # 직전 방향이 있으므로 첫 확정방향용 알림은 비활성화한다.
                    LIVE_CONFIG["_USA_SESSION_SIGNAL_PENDING"] = ""
                else:
                    # 기존 확정 방향이 없는 경우에만, 이후 처음 확정된 방향을 1회 알린다.
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_DIRECTION"] = ""
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_PENDING"] = ""
                    LIVE_CONFIG["_USA_SESSION_SIGNAL_PENDING"] = current_analysis_key

                log_to_file(
                    f"🔁 [USA SESSION CONTINUITY] {previous_analysis_key or '시작 상태 미기록'} → "
                    f"{new_session_label} | no buffer/state reset | "
                    f"baseline={previous_session_direction}"
                )

            LIVE_CONFIG["_USA_ANALYSIS_SESSION_KEY"] = current_analysis_key

        buf = USA_PRICE_BUFFER[ticker]

        # 11.08.05: Recover completed prior-session candles for the USA DAY SOX 15m EMA trend filter.
        # Session/date keys remain explicit, so prior bars seed EMA context but do not contaminate
        # current-session VWAP, pullback, or BOS entry triggers.
        if mode == "USA" and MAIN_SIGNAL_SOURCE in ("GAINZALGO", "SWING_BOS_5M", "EMA520", "SESSION_EMA"):
            _current_session_alias = {
                "PREMARKET": "PRE",
                "REGULAR": "REG",
            }.get(current_session, current_session)
            _prior_gainz_context_rows = sum(
                1 for _row in buf
                if isinstance(_row, dict)
                and str(_row.get("session_date") or "").strip() != current_date
                and {
                    "PREMARKET": "PRE",
                    "REGULAR": "REG",
                }.get(
                    str(_row.get("session") or "").upper().strip(),
                    str(_row.get("session") or "").upper().strip(),
                ) == _current_session_alias
            )
            # Need enough prior bars from this same session type for the longest
            # configured warm-up: 23 complete 5-minute bars = 115 one-minute bars.
            # Bars from PRE/REG/DAY/AFTER are never interchangeable.
            _has_prior_gainz_context = _prior_gainz_context_rows >= 125
            _recovery_state = LIVE_CONFIG.setdefault("_USA_GAINZ_CONTEXT_RECOVERY_TS", {})
            _recovery_key = f"{ticker}:{current_date}"
            _last_recovery_ts = float(_recovery_state.get(_recovery_key, 0.0) or 0.0)
            if not _has_prior_gainz_context and time.time() - _last_recovery_ts >= 60.0:
                _recovery_state[_recovery_key] = time.time()
                _archived_context = _load_usa_recent_context_bars_from_archive(
                    ticker,
                    before_minute_key=current_min_key,
                    max_rows=1000,
                )
                if _archived_context:
                    _merged_by_minute = {
                        str(_row.get("minute_key") or ""): _row
                        for _row in _archived_context
                        if isinstance(_row, dict) and _row.get("minute_key")
                    }
                    _merged_by_minute.update({
                        str(_row.get("minute_key") or ""): _row
                        for _row in buf
                        if isinstance(_row, dict) and _row.get("minute_key")
                    })
                    buf = [
                        _merged_by_minute[_key]
                        for _key in sorted(_merged_by_minute)
                    ][-1000:]
                    USA_PRICE_BUFFER[ticker] = buf
                    log_event_keepalive(
                        "USA_GAINZ_CONTEXT_RECOVERED",
                        f"🧩 [USA GAINZ CONTEXT] {ticker} 이전 세션 완료봉 복구 "
                        f"| restored={len(_archived_context)} | buffer={len(buf)} "
                        f"| EMA 과거 문맥만 사용 / 현재 세션 VWAP·돌파는 새 데이터",
                        interval_sec=300,
                    )
                    save_usa_buffer()

        # -----------------------------------------------------
        # 9.24.07: KIS 누적거래량(tvol) → 현재 1분 거래량 복원
        # -----------------------------------------------------
        live_quote = USA_LIVE_QUOTE.get(ticker, {})
        cumulative_volume = live_quote.get("tvol")
        volume_state = USA_VOLUME_STATE.get(ticker, {})
        if (
            volume_state.get("session_date") != current_date
            or volume_state.get("session") != current_session
        ):
            volume_state = {
                "session_date": current_date,
                "session": current_session,
                "last_cum_volume": None,
                "minute_start_cum_volume": None,
                "last_minute_key": None,
            }
        minute_volume = 0.0
        if cumulative_volume is not None:
            try:
                cumulative_volume = float(cumulative_volume)
                prev_cum = volume_state.get("last_cum_volume")
                prev_minute = volume_state.get("last_minute_key")

                if prev_minute != current_min_key or volume_state.get("minute_start_cum_volume") is None:
                    # 새 1분 시작: 이 시점의 누적거래량을 기준점으로 잡는다.
                    volume_state["minute_start_cum_volume"] = cumulative_volume
                    minute_volume = 0.0
                else:
                    start_cum = float(volume_state.get("minute_start_cum_volume") or cumulative_volume)
                    minute_volume = max(0.0, cumulative_volume - start_cum)

                volume_state["last_cum_volume"] = cumulative_volume
                volume_state["last_minute_key"] = current_min_key
            except Exception:
                minute_volume = 0.0
        USA_VOLUME_STATE[ticker] = volume_state

        # -----------------------------------------------------
        # ★ 핵심 수정
        #
        # 이전 버퍼의 session_date / session과
        # 현재 세션이 다르면 기존 버퍼 제거.
        #
        # 이렇게 하면:
        #
        # 전일 AFTER
        #       ↓
        # 다음날 PRE
        #
        # 데이터가 하나의 연속 분봉으로 계산되지 않는다.
        # -----------------------------------------------------
        if buf:
            last = buf[-1]

            last_date = str(
                last.get("session_date", "")
            ).strip()

            last_session = str(
                last.get("session", "")
            ).strip().upper()

            # One-time compatibility migration:
            # older builds stamped KST DAY rows with the current KST date.
            # Re-key those rows to the immediately preceding USA trading date
            # instead of throwing away the existing live-day buffer on upgrade.
            if (
                current_session == "DAY"
                and last_session == "DAY"
                and last_date == now_kst.strftime("%Y%m%d")
                and last_date != current_date
            ):
                _migrated_day_rows = 0
                for _day_row in buf:
                    if not isinstance(_day_row, dict):
                        continue
                    if (
                        str(_day_row.get("session") or "").upper().strip() == "DAY"
                        and str(_day_row.get("session_date") or "").strip() == last_date
                    ):
                        _day_row["session_date"] = current_date
                        if str(_day_row.get("stck_bsop_date") or "").strip() == last_date:
                            _day_row["stck_bsop_date"] = current_date
                        _migrated_day_rows += 1
                if _migrated_day_rows:
                    last_date = current_date
                    log_to_file(
                        f"🔄 [USA BUFFER MIGRATION] {ticker} 구버전 DAY 봉 {_migrated_day_rows}개 "
                        f"| {now_kst.strftime('%Y%m%d')} → 직전 거래일 {current_date} "
                        f"| 기존 버퍼 유지"
                    )
                    save_usa_buffer()

            # 새 미국 거래일 경계에서는 신호 기준일을 바꾸되, USA DAY SOX 15분 EMA와
            # BOS 구조 계산에 필요한 완료봉 문맥을 보존한다. 세션별 지표는 별도 session key를 사용한다.
            if last_date != current_date:
                _archive_usa_session_bar(ticker, last)
                _preserve_gainz_context = bool(
                    mode == "USA"
                    and MAIN_SIGNAL_SOURCE in ("GAINZALGO", "SWING_BOS_5M", "EMA520", "SESSION_EMA")
                    and last_session in ("DAY", "PRE", "REG", "AFTER")
                    and current_session in ("DAY", "PRE", "REG", "AFTER")
                )
                if _preserve_gainz_context:
                    log_to_file(
                        f"🧩 [USA GAINZ CONTEXT] 거래일 전환 "
                        f"| {ticker} 이전={last_date}/{last_session} "
                        f"현재={current_date}/{current_session} "
                        "| 완료 과거봉 유지 / 세션 지표는 새 세션 기준"
                    )
                else:
                    log_to_file(
                        f"🔄 [USA BUFFER] 새 거래일 시작 → "
                        f"{ticker} 기존 버퍼 초기화 | "
                        f"이전={last_date}/{last_session} "
                        f"현재={current_date}/{current_session}"
                    )
                    buf = []
                    USA_PRICE_BUFFER[ticker] = buf

        # -----------------------------------------------------
        # 현재 분봉 업데이트 / 신규 분봉 생성
        # -----------------------------------------------------
        if buf:
            last = buf[-1]

            last_min_key = str(
                last.get("minute_key", "")
            )

            # 같은 1분봉이면 OHLC 갱신
            if last_min_key == current_min_key:

                last.setdefault("ts_ny", now.isoformat(timespec="seconds"))
                last.setdefault("ts_kst", now_kst.isoformat(timespec="seconds"))
                last["stck_prpr"] = price

                try:
                    prev_h = float(
                        last.get(
                            "stck_hgpr",
                            price,
                        )
                        or price
                    )
                except Exception:
                    prev_h = price

                try:
                    prev_l = float(
                        last.get(
                            "stck_lwpr",
                            price,
                        )
                        or price
                    )
                except Exception:
                    prev_l = price

                last["stck_hgpr"] = max(
                    prev_h,
                    price,
                )

                last["stck_lwpr"] = min(
                    prev_l,
                    price,
                )

                # 같은 1분봉에서는 누적 거래량 차이로 현재 분의 누적량을 갱신한다.
                if "volume" not in last:
                    last["volume"] = minute_volume
                else:
                    last["volume"] = max(
                        float(last.get("volume", 0) or 0),
                        minute_volume,
                    )

                if not last.get("stck_oprc"):
                    last["stck_oprc"] = price

            # 새로운 1분봉
            else:
                # Archive the just-completed minute before opening the next one.
                _archive_usa_session_bar(ticker, last)
                buf.append(
                    {
                        "minute_key": current_min_key,
                        "ts_ny": now.isoformat(timespec="seconds"),
                        "ts_kst": now_kst.isoformat(timespec="seconds"),
                        "session_date": current_date,
                        "session": current_session,
                        "stck_bsop_date": current_date,
                        "stck_cntg_hour": now.strftime(
                            "%H%M00"
                        ),
                        "stck_oprc": price,
                        "stck_hgpr": price,
                        "stck_lwpr": price,
                        "stck_prpr": price,
                        "volume": minute_volume,
                    }
                )

                save_usa_buffer()

        # -----------------------------------------------------
        # 최초 데이터
        # -----------------------------------------------------
        else:
            buf.append(
                {
                    "minute_key": current_min_key,
                    "ts_ny": now.isoformat(timespec="seconds"),
                    "ts_kst": now_kst.isoformat(timespec="seconds"),
                    "session_date": current_date,
                    "session": current_session,
                    "stck_bsop_date": current_date,
                    "stck_cntg_hour": now.strftime(
                        "%H%M00"
                    ),
                    "stck_oprc": price,
                    "stck_hgpr": price,
                    "stck_lwpr": price,
                    "stck_prpr": price,
                    "volume": minute_volume,
                }
            )

            save_usa_buffer()

        # -----------------------------------------------------
        # 최대 버퍼 길이
        # -----------------------------------------------------
        configured_max_len = int(
            LIVE_CONFIG.get(
                "MAX_BUFFER_LEN",
                180,
            )
            or 180
        )
        # USA Major Swing 3분 구조는 최소 3시간의 1분봉 문맥을 확보한다.
        # 설정값이 더 크면 그대로 사용하고, 180보다 작으면 180으로 보정한다.
        if mode == "USA" and MAIN_SIGNAL_SOURCE in ("GAINZALGO", "SWING_BOS_5M", "EMA520", "SESSION_EMA") and ticker == USA_LEV:
            # GainzAlgo's 5-minute VWAP should use as much of the current session as the
            # locally sampled KIS buffer can retain, rather than only the legacy 180 minutes.
            max_len = max(1000, configured_max_len)
        elif mode == "USA":
            max_len = max(180, configured_max_len)
        else:
            max_len = configured_max_len

        if len(buf) > max_len:
            buf = buf[-max_len:]
            USA_PRICE_BUFFER[ticker] = buf

        # -----------------------------------------------------
        # DataFrame 생성
        # -----------------------------------------------------
        df = pd.DataFrame(buf)

        # -----------------------------------------------------
        # 숫자형 변환
        # -----------------------------------------------------
        for col in [
            "stck_prpr",
            "stck_oprc",
            "stck_hgpr",
            "stck_lwpr",
            "volume",
        ]:
            if col in df.columns:
                df[col] = pd.to_numeric(
                    df[col],
                    errors="coerce",
                )

            elif (
                col != "stck_prpr"
                and "stck_prpr" in df.columns
            ):
                df[col] = df["stck_prpr"]

        # -----------------------------------------------------
        # 결측 OHLC 보정
        # -----------------------------------------------------
        if "stck_prpr" in df.columns:

            if "stck_oprc" in df.columns:
                df["stck_oprc"] = (
                    df["stck_oprc"]
                    .fillna(df["stck_prpr"])
                )

            if "stck_hgpr" in df.columns:
                df["stck_hgpr"] = (
                    df["stck_hgpr"]
                    .fillna(df["stck_prpr"])
                )

            if "stck_lwpr" in df.columns:
                df["stck_lwpr"] = (
                    df["stck_lwpr"]
                    .fillna(df["stck_prpr"])
                )

        # -----------------------------------------------------
        # 데이터가 1개뿐이면 더미 1개 추가
        # -----------------------------------------------------
        if len(df) == 1:
            dummy_row = df.iloc[0].copy()

            dummy_row["minute_key"] = (
                "000000000000"
            )

            dummy_row["session_date"] = (
                "00000000"
            )

            dummy_row["session"] = "DUMMY"

            dummy_row["stck_bsop_date"] = (
                "00000000"
            )

            dummy_row["stck_cntg_hour"] = (
                "000000"
            )

            df = pd.concat(
                [
                    pd.DataFrame([dummy_row]),
                    df,
                ],
                ignore_index=True,
            )

        return df

    # =========================================================
    # 지원하지 않는 mode
    # =========================================================
    log_to_file(
        f"⚠️ [DATAFRAME] 지원하지 않는 mode: {mode}"
    )

    return pd.DataFrame()

# ==============================================================================
# 9. Order Execution
# ==============================================================================
def get_buy_possible_qty(ticker, current_price, mode="KOR", reserve_cash=0):
    """종목별 매수가능수량 조회"""
    if current_price is None or current_price <= 0:
        return 0

    ticker = str(ticker).upper().strip()
    mode = str(mode).upper().strip()

    if mode == "KOR":
        tr_id = "VTTC8908R" if "openapivts" in CONFIG.get("URL_BASE", "") else "TTTC8908R"
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-psbl-order"
        params = {
            "CANO": CONFIG["CANO"],
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "PDNO": ticker,
            "ORD_UNPR": "0",
            "ORD_DVSN": "01",
            "CMA_EVLU_AMT_ICLD_YN": "Y",
            "OVRS_ICLD_YN": "Y",
        }
    elif mode == "USA":
        tr_id = "VTTS3007R" if "openapivts" in CONFIG.get("URL_BASE", "") else "TTTS3007R"
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-psamount"
        exchange = "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"
        params = {
            "CANO": CONFIG["CANO"],
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "OVRS_EXCG_CD": exchange,
            "OVRS_ORD_UNPR": f"{current_price:.4f}",
            "ITEM_CD": ticker,
        }
    else:
        log_to_file(f"⚠️ [ORDER_QTY] 지원하지 않는 mode: {mode}")
        return 0

    headers = build_headers(tr_id)
    if not headers:
        return 0

    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") != "0":
            log_to_file(f"⚠️ [ORDER_QTY] {ticker} 매수가능조회 실패: {res.get('msg_cd')} / {res.get('msg1')}")
            return 0

        out = res.get("output", {}) or {}

        if mode == "KOR":
            nrcvb = int(float(out.get("nrcvb_buy_qty") or 0))
            max_buy = int(float(out.get("max_buy_qty") or 0))
            original_qty = max(nrcvb, 0)
            if original_qty <= 0 and max_buy > 0:
                original_qty = max_buy
            reserve_amt = max(0.0, float(reserve_cash or 0))
            usable = max(0.0, original_qty * float(current_price) - reserve_amt)
            final_qty = int(usable // current_price) if current_price > 0 else 0
            log_to_file(
                f"📊 [ORDER_QTY][KOR] {ticker} nrcvb={nrcvb} max_buy={max_buy} "
                f"reserve=₩{reserve_amt:,.0f} final={final_qty}"
            )
            return max(0, final_qty)

        # USA: max order quantity alone does not guarantee that the orderable cash amount is sufficient.
        integrated_margin = bool(LIVE_CONFIG.get("INTEGRATED_MARGIN", True))
        if integrated_margin:
            original_qty = _safe_int(out.get("ovrs_max_ord_psbl_qty"))
            qty_field = "ovrs_max_ord_psbl_qty"
            amount_field = "frcr_ord_psbl_amt1"  # App's integrated-currency orderable amount
            amount_raw = out.get(amount_field)
        else:
            original_qty = _safe_int(out.get("max_ord_psbl_qty"))
            qty_field = "max_ord_psbl_qty"
            amount_field = "ovrs_ord_psbl_amt"
            amount_raw = out.get(amount_field)
            if amount_raw in (None, ""):
                amount_field = "ord_psbl_frcr_amt"
                amount_raw = out.get(amount_field)

        # Unknown buying power must not be treated as unlimited buying power.
        if amount_raw in (None, ""):
            log_to_file(
                f"🛑 [ORDER_QTY][USA] {ticker} 주문가능금액 필드 누락 "
                f"| qty_field={qty_field} qty={original_qty} → 안전을 위해 매수 차단"
            )
            return 0

        orderable_amount = max(0.0, _safe_float(amount_raw))
        reserve_base = (
            LIVE_CONFIG.get("RESERVE_CASH_USD", 0)
            if reserve_cash is None else reserve_cash
        )
        reserve_usd = max(0.0, float(reserve_base or 0))
        fx = float(LIVE_CONFIG.get("EXCHANGE_RATE", 1420) or 1420)
        if fx <= 0:
            fx = 1420.0
        reserve_krw = max(0.0, float(LIVE_CONFIG.get("RESERVE_CASH", 0) or 0))
        reserve_usd += reserve_krw / fx

        # Leave a small cushion for fees/rounding so an order at the exact API
        # limit is not rejected by KIS as exceeding the orderable amount.
        try:
            buffer_pct = float(LIVE_CONFIG.get("USA_BUY_AMOUNT_BUFFER_PCT", 0.5))
        except (TypeError, ValueError):
            buffer_pct = 0.5
        buffer_pct = min(5.0, max(0.0, buffer_pct))
        try:
            buffer_usd = max(0.0, float(LIVE_CONFIG.get("USA_BUY_AMOUNT_BUFFER_USD", 1.0)))
        except (TypeError, ValueError):
            buffer_usd = 1.0
        amount_buffer = max(buffer_usd, orderable_amount * buffer_pct / 100.0)

        usable_amount = max(0.0, orderable_amount - reserve_usd - amount_buffer)
        amount_qty = int((usable_amount / float(current_price)) + 1e-8)
        qty_cap = max(0, int(original_qty))
        final_qty = min(qty_cap, max(0, amount_qty))

        log_to_file(
            f"🔎 [ORDER_QTY][USA] {ticker} | {qty_field}={qty_cap} | "
            f"{amount_field}=${orderable_amount:,.2f} | amount_qty={amount_qty} | "
            f"reserve_usd=${reserve_usd:,.2f} | buffer=${amount_buffer:,.2f} | "
            f"final={final_qty}"
        )
        return max(0, final_qty)

    except Exception as e:
        log_to_file(f"❌ [ORDER_QTY] 매수가능수량 계산 예외 ({ticker}): {e}")
        return 0


def get_buy_qty_with_retry(ticker, price, mode, reserve_cash, retries=3, gap=0.4):
    """매수가능수량이 0이면 짧게 재시도"""
    for _ in range(retries):
        qty = get_buy_possible_qty(ticker, price, mode=mode, reserve_cash=reserve_cash)
        if qty and qty > 0:
            return int(qty)
        time.sleep(gap)
    return 0



# KIS order execution is isolated in its own module; all functions share server globals.
from order_execution_runtime import install_order_execution_runtime as _install_order_execution_runtime
globals().update(_install_order_execution_runtime(globals()))

def wait_until_sold(
    ticker, mode, timeout=25.0, interval=0.4, after_ts=None
):
    """매도 체결 이후 실제로 새로 조회된 잔고만으로 청산/부분잔여를 판정한다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    if mode not in ("KOR", "USA") or not ticker:
        return {"status": "UNVERIFIED", "remaining_qty": None, "samples": 0}

    filled_at = float(after_ts or time.time())
    min_interval = max(1.0, float(BALANCE_MIN_REQUEST_INTERVAL_SEC or 5.0))
    try:
        timeout = max(float(timeout or 25.0), min_interval * 2.0 + 2.0)
    except (TypeError, ValueError):
        timeout = max(25.0, min_interval * 2.0 + 2.0)
    deadline = time.time() + timeout
    verification_state = {}
    last_result = {"status": "UNVERIFIED", "remaining_qty": None, "samples": 0}

    while time.time() < deadline:
        try:
            account_balance(mode=mode, force=True)
        except Exception as exc:
            log_to_file(
                f"⚠️ [SWITCH VERIFY] {ticker} 잔고 새로고침 예외: "
                f"{type(exc).__name__}: {exc}"
            )

        # force=True bypasses the 45s cache TTL, but not the minimum ledger
        # request interval. A skipped refresh returns old cached holdings.
        request_ts = float(BALANCE_LAST_REQUEST_TS.get(mode, 0.0) or 0.0)
        balance_cache = BALANCE_CACHE.get(mode, {}) or {}
        cache_ts = float(balance_cache.get("timestamp", 0.0) or 0.0)
        holdings = balance_cache.get("holdings") or {}
        ticker_info = holdings.get(ticker) or holdings.get(ticker.upper()) or {}
        try:
            remaining_qty = max(0.0, float(ticker_info.get("qty", 0) or 0))
        except (TypeError, ValueError):
            remaining_qty = 0.0

        status, verification_state = observe_sell_balance_snapshot(
            verification_state,
            request_ts=request_ts,
            cache_timestamp=cache_ts,
            filled_at=filled_at,
            remaining_qty=remaining_qty,
            min_interval=min_interval,
        )
        last_result = {
            "status": status,
            "remaining_qty": verification_state.get("remaining_qty"),
            "samples": int(verification_state.get("samples", 0) or 0),
        }
        if status in ("SOLD", "PARTIAL"):
            return last_result

        now_ts = time.time()
        if now_ts >= deadline:
            break
        next_allowed = request_ts + min_interval if request_ts > 0 else now_ts
        wait_for_slot = max(0.0, next_allowed - now_ts)
        sleep_for = max(float(interval or 0.4), min(wait_for_slot, 1.0))
        time.sleep(min(sleep_for, max(0.0, deadline - now_ts)))

    # One positive/stale/failed snapshot is not enough to call a sell partial.
    last_result["status"] = "UNVERIFIED"
    return last_result


# ==============================================================================
# 10. Quant Engine
# ==============================================================================

def drop_forming_bar(df: pd.DataFrame, mode: str = None) -> pd.DataFrame:
    """Drop the forming minute bar by converting its source timestamp to KST first."""
    if df is None or len(df) < 3:
        return df
    market = str(mode or "").upper().strip()
    if market not in ("KOR", "USA"):
        try:
            session_values = (
                set(df["session"].dropna().astype(str).str.upper().str.strip().tail(20))
                if "session" in df.columns else set()
            )
            market = "USA" if session_values.intersection(
                {"DAY", "PRE", "PREMARKET", "REG", "REGULAR", "AFTER"}
            ) else "KOR"
        except Exception:
            market = "KOR"
    try:
        now_kst = _as_kst_datetime().replace(second=0, microsecond=0)
        last = df.iloc[-1]
        bar_kst = None
        bar_tz_name = str((getattr(df, "attrs", {}) or {}).get("bar_timezone") or "").strip()
        if not bar_tz_name:
            bar_tz_name = "America/New_York" if market == "USA" else "Asia/Seoul"
        bar_tz = ZoneInfo(bar_tz_name)

        if "minute_key" in df.columns:
            digits = re.sub(r"\D", "", str(last.get("minute_key", "") or ""))[:12]
            if len(digits) == 12:
                bar_naive = datetime.strptime(digits, "%Y%m%d%H%M")
                bar_kst = bar_naive.replace(tzinfo=bar_tz).astimezone(ZoneInfo("Asia/Seoul"))

        if bar_kst is None and "stck_bsop_date" in df.columns and "stck_cntg_hour" in df.columns:
            date_digits = re.sub(r"\D", "", str(last.get("stck_bsop_date", "") or ""))[:8]
            time_digits = re.sub(r"\D", "", str(last.get("stck_cntg_hour", "") or ""))
            if len(date_digits) == 8 and time_digits:
                time_digits = time_digits[:6].zfill(6)
                bar_naive = datetime.strptime(date_digits + time_digits, "%Y%m%d%H%M%S")
                bar_kst = bar_naive.replace(tzinfo=bar_tz).astimezone(ZoneInfo("Asia/Seoul"))

        if bar_kst is None:
            return df.iloc[:-1].copy()
        if bar_kst.strftime("%Y%m%d%H%M") == now_kst.strftime("%Y%m%d%H%M"):
            return df.iloc[:-1].copy()
        return df
    except Exception as exc:
        log_event_keepalive(
            f"FORMING_BAR_TIME_CHECK_{market or 'KOR'}",
            f"⚠️ [FORMING BAR] KST 시각 비교 실패: {type(exc).__name__}: {exc}",
            interval_sec=120,
        )
        return df

def sync_resolved_engine_display(market_mode: str = None) -> str:
    """현재 시장의 EMA 방향 엔진을 TRADING 시트 표시값과 동기화한다."""
    mode = str(market_mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "NONE").upper().strip()
    if mode in ("KOR", "USA"):
        signal_source = str(globals().get("MAIN_SIGNAL_SOURCE", "SESSION_EMA") or "SESSION_EMA").upper().strip()
        if signal_source == "GAINZALGO":
            engine = "GAINZALGO_PYTHON"
        elif signal_source in ("EMA520", "SWING_BOS_5M"):
            engine = "SESSION_EMA"
        else:
            engine = str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA").upper().strip()
            if engine in ("SWING_BOS_5M", "EMA520"):
                engine = "SESSION_EMA"
    else:
        engine = "NONE"
    LIVE_CONFIG["RESOLVED_ENGINE"] = engine
    LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = engine
    return engine




# ==============================================================================
# AUTO SUPPORT / RESISTANCE ENGINE
# KAIROS AUTO와 유사한 방식으로 1분봉의 Swing High/Low를 이용해
# 수평 지지/저항 + 대각 추세선 후보를 자동 탐색한다.
# ※ KAIROS 내부 알고리즘을 복제한 것이 아니라, 실시간 자동매매용으로 단순화한 구현.
# ==============================================================================
def _session_ema_warmup_metrics(
    completed_bars,
    required_bars,
    interval_minutes=5,
    current_partial_minutes=None,
):
    """Return warm-up progress and an ETA based only on completed bars/current partial bar."""
    try:
        required = max(1, int(required_bars))
    except (TypeError, ValueError, OverflowError):
        required = 25
    try:
        completed = max(0, int(completed_bars))
    except (TypeError, ValueError, OverflowError):
        completed = 0
    try:
        interval = max(1, int(interval_minutes))
    except (TypeError, ValueError, OverflowError):
        interval = 5

    remaining = max(0, required - completed)
    progress = min(100, int(round(completed * 100.0 / required)))
    if remaining == 0:
        eta_minutes = 0
    elif current_partial_minutes is None:
        eta_minutes = None
    else:
        try:
            partial = max(0, min(interval - 1, int(current_partial_minutes)))
            eta_minutes = max(0, remaining * interval - partial)
        except (TypeError, ValueError, OverflowError):
            eta_minutes = None

    return {
        "progress_percent": progress,
        "completed_bars": completed,
        "required_bars": required,
        "remaining_bars": remaining,
        "eta_minutes": eta_minutes,
    }


def _format_ema_warmup_eta(eta_minutes):
    """Format a warm-up ETA without implying precision when minute data is discontinuous."""
    if eta_minutes is None:
        return "산정 대기(1분봉 연속 데이터 확인)"
    try:
        minutes = max(0, int(eta_minutes))
    except (TypeError, ValueError, OverflowError):
        return "산정 대기"
    if minutes <= 0:
        return "0분"
    if minutes < 60:
        return f"약 {minutes}분"
    hours, remainder = divmod(minutes, 60)
    return f"약 {hours}시간 {remainder}분" if remainder else f"약 {hours}시간"


def _calculate_session_ema_direction(
    df: pd.DataFrame,
    mode: str,
    bos_df: pd.DataFrame = None,
    bos_source_symbol: str = None,
) -> dict:
    """Provide the 5m EMA20 fallback direction and the independent 1m EMA20 entry context.

    Once a completed BOS/CHoCH direction is latched by the outer direction engine,
    that structural direction overrides this EMA fallback. The 1m EMA remains the
    entry-alignment and persistence check; it cannot flip the structural latch.
    """
    mode = str(mode or "KOR").upper().strip()
    if mode not in ("KOR", "USA"):
        mode = "KOR"
    now_kst = _as_kst_datetime()
    now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
    session = (
        str(LIVE_CONFIG.get("USA_SESSION") or get_usa_session(now_kst)).upper().strip()
        if mode == "USA" else "REGULAR"
    )
    if session == "PRE":
        session = "PREMARKET"

    # 5m EMA20 is the fallback direction until the completed 5m BOS/CHoCH latch is established.
    # After the latch, BOS/CHoCH owns final direction; 1m EMA20 only confirms new entries.
    session_specs = {
        ("KOR", "REGULAR"): (20, 5),
        ("USA", "REGULAR"): (20, 5),
        ("USA", "AFTER"): (20, 5),
        ("USA", "DAY"): (20, 5),
        ("USA", "PREMARKET"): (20, 5),
    }
    spec = session_specs.get((mode, session))
    ema_period, interval_minutes = spec if spec else (20, 5)
    session_date = str(_session_date(mode) or "").strip()
    engine_name = f"EMA{ema_period}_{interval_minutes}M"
    algorithm_name = "EMA20_5M_1M_HYBRID"
    lookback_bars = 5  # 5m trend slope: current EMA20 versus EMA20 five completed 5m candles earlier.
    entry_lookback_bars = 5  # 1m entry slope: current EMA20 versus five completed 1m candles earlier.

    state_map = LIVE_CONFIG.setdefault("_SESSION_EMA_DIRECTION_STATE", {})
    if not isinstance(state_map, dict):
        state_map = {}
        LIVE_CONFIG["_SESSION_EMA_DIRECTION_STATE"] = state_map
    state_key = f"{mode}:{session}"
    engine_id = f"{engine_name}:{mode}:{session}"

    def _direction(value):
        value = str(value or "").upper().strip()
        return value if value in ("BULLISH", "BEARISH") else "NEUTRAL"

    def _fresh_state():
        return {
            "engine_id": engine_id,
            "session": session,
            "session_date": session_date,
            "direction": "NEUTRAL",
            "last_confirmed_direction": "NEUTRAL",
            "last_bar_key": "",
            "last_signal_bar_key": "",
            "last_logged_bar_key": "",
        }

    state = state_map.get(state_key)
    if not isinstance(state, dict) or str(state.get("engine_id") or "") != engine_id:
        state = _fresh_state()
        state_map[state_key] = state
    elif str(state.get("session_date") or "") != session_date:
        reset_dates = LIVE_CONFIG.get("_ENGINE_RESET_DATE") or {}
        reset_date = (
            str(reset_dates.get(mode) or "").strip()
            if isinstance(reset_dates, dict) else ""
        ) or str(state.get("session_date") or "").strip()
        reset_age = _engine_reset_age_days(mode, reset_date, session_date)
        if reset_age is not None and reset_age < ENGINE_SESSION_RESET_INTERVAL_DAYS:
            state = dict(state)
            state["session_date"] = session_date
            state_map[state_key] = state
        else:
            state = _fresh_state()
            state_map[state_key] = state
            _clear_directional_display_memory(mode)

    confirmation_map = LIVE_CONFIG.get("_SESSION_EMA_DIRECTION_CONFIRMATION_STATE")
    if not isinstance(confirmation_map, dict):
        confirmation_map = {}
        LIVE_CONFIG["_SESSION_EMA_DIRECTION_CONFIRMATION_STATE"] = confirmation_map
    confirmation_state = confirmation_map.get(mode)
    if not isinstance(confirmation_state, dict):
        seed_direction = _direction(LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION"))
        if seed_direction == "NEUTRAL":
            seed_direction = _direction(LIVE_CONFIG.get("TREND_DIRECTION"))
        if seed_direction == "NEUTRAL":
            seed_direction = _direction(state.get("last_confirmed_direction"))
        confirmation_state = {
            "engine_name": engine_name,
            "direction": seed_direction,
            "last_confirmed_direction": (
                seed_direction if seed_direction in ("BULLISH", "BEARISH") else "NEUTRAL"
            ),
            "pending_direction": "",
            "pending_count": 0,
            "last_bar_key": str(state.get("last_bar_key") or ""),
            "session_date": session_date,
        }
        confirmation_map[mode] = confirmation_state
    elif str(confirmation_state.get("session_date") or "") != session_date:
        # Preserve the published direction across sessions/dates, but never let
        # one confirmation from a previous market date complete today's change.
        confirmation_state = dict(confirmation_state)
        confirmation_state["pending_direction"] = ""
        confirmation_state["pending_count"] = 0
        confirmation_state["last_bar_key"] = ""
        confirmation_state["session_date"] = session_date
        confirmation_state["engine_name"] = engine_name
        confirmation_map[mode] = confirmation_state
    elif str(confirmation_state.get("engine_name") or "") != engine_name:
        # Discard pending 1m confirmation and wait for two fresh completed 5m bars.
        # Preserve the last published direction across this engine-timeframe migration.
        confirmation_state = dict(confirmation_state)
        confirmation_state["engine_name"] = engine_name
        confirmation_state["pending_direction"] = ""
        confirmation_state["pending_count"] = 0
        confirmation_state["last_bar_key"] = ""
        confirmation_map[mode] = confirmation_state

    previous_direction = _direction(confirmation_state.get("direction"))
    previous_confirmed_direction = _direction(
        confirmation_state.get("last_confirmed_direction") or previous_direction
    )

    completed_closes = []
    bar_key = ""
    current_ema = None
    slope_pct = None
    angle_degrees = None
    trend_atr_pct = None
    trend_atr_baseline_pct = None
    trend_angle_threshold_degrees = float(LIVE_CONFIG.get("EMA_ANGLE_BASE_THRESHOLD_DEG", 2.5) or 2.5)
    ema_series = None
    close_series = None
    raw_direction = "NEUTRAL"
    direction = previous_direction
    data_ready = False
    warmup_reason = ""
    raw_minute_count = 0
    required_bars = int(ema_period + lookback_bars)
    archive_minute_count = 0
    current_minute_count = 0
    total_5m_bucket_count = 0
    complete_5m_bucket_count = 0
    incomplete_5m_bucket_count = 0
    current_complete_5m_bucket_count = 0
    incomplete_5m_bucket_examples = []
    current_partial_5m_minutes = None
    warmup_metrics = _session_ema_warmup_metrics(
        0, required_bars, interval_minutes, current_partial_5m_minutes
    )
    first_input_minute = ""
    last_input_minute = ""
    work = None
    trend_work = None
    current_completed_bar_keys = set()
    entry_close_series = None
    entry_ema_series = None
    entry_angle_degrees = None
    entry_atr_pct = None
    entry_atr_baseline_pct = None
    entry_angle_threshold_degrees = float(LIVE_CONFIG.get("EMA_ANGLE_BASE_THRESHOLD_DEG", 2.5) or 2.5)
    entry_slope_pct = None
    entry_raw_direction = "NEUTRAL"
    entry_bar_key = ""
    entry_data_ready = False
    entry_warmup_reason = "1분 EMA20 완료봉 워밍업 대기"
    entry_previous_angle_degrees = None
    entry_previous_2_angle_degrees = None
    entry_price_aligned_bars = 0
    entry_price_opposite_bars = 0

    try:
        if spec is None:
            raise ValueError(f"방향 판단 세션이 아님: {session}")
        if df is None or df.empty:
            raise ValueError("분봉 데이터 없음")

        frame = drop_forming_bar(df.copy(), mode=mode)
        if frame is None or frame.empty:
            raise ValueError("완료 1분봉 데이터 없음")

        close_col = next(
            (column for column in ("stck_prpr", "close", "Close") if column in frame.columns),
            None,
        )
        if close_col is None:
            raise ValueError("종가 컬럼 없음")
        close_values = pd.to_numeric(frame[close_col], errors="coerce")
        high_col = next(
            (column for column in ("stck_hgpr", "high", "High") if column in frame.columns),
            None,
        )
        low_col = next(
            (column for column in ("stck_lwpr", "low", "Low") if column in frame.columns),
            None,
        )
        high_values = pd.to_numeric(frame[high_col], errors="coerce") if high_col else close_values.copy()
        low_values = pd.to_numeric(frame[low_col], errors="coerce") if low_col else close_values.copy()

        if "minute_key" in frame.columns:
            time_keys = (
                frame["minute_key"].astype(str)
                .str.replace(r"[^0-9]", "", regex=True).str[:12]
            )
            stamps = pd.to_datetime(
                time_keys, format="%Y%m%d%H%M", errors="coerce"
            )
        elif "stck_bsop_date" in frame.columns and "stck_cntg_hour" in frame.columns:
            date_keys = (
                frame["stck_bsop_date"].astype(str)
                .str.replace(r"[^0-9]", "", regex=True).str[:8]
            )
            time_keys = (
                frame["stck_cntg_hour"].astype(str)
                .str.replace(r"[^0-9]", "", regex=True).str[:4].str.zfill(4)
            )
            stamps = pd.to_datetime(
                date_keys + time_keys, format="%Y%m%d%H%M", errors="coerce"
            )
        elif "datetime" in frame.columns:
            stamps = pd.to_datetime(frame["datetime"], errors="coerce")
            if getattr(stamps.dt, "tz", None) is not None:
                stamps = stamps.dt.tz_localize(None)
        elif isinstance(frame.index, pd.DatetimeIndex):
            stamps = pd.Series(pd.to_datetime(frame.index), index=frame.index)
            if stamps.dt.tz is not None:
                stamps = stamps.dt.tz_localize(None)
        else:
            raise ValueError("분봉 시각 컬럼 없음")

        work = pd.DataFrame({
            "_ts": list(stamps),
            "close": close_values.to_numpy(),
            "high": high_values.to_numpy(),
            "low": low_values.to_numpy(),
        })
        work["high"] = pd.to_numeric(work["high"], errors="coerce").fillna(work["close"])
        work["low"] = pd.to_numeric(work["low"], errors="coerce").fillna(work["close"])
        if "session" in frame.columns:
            work["_session"] = (
                frame["session"].astype(str).str.upper().str.strip().to_numpy()
            )
        else:
            work["_session"] = ""
        if "session_date" in frame.columns:
            work["_session_date"] = (
                frame["session_date"].astype(str)
                .str.replace(r"[^0-9]", "", regex=True).str[:8].to_numpy()
            )
        else:
            work["_session_date"] = ""
        work = work.dropna(subset=["_ts", "close"])
        work = work.loc[work["close"].gt(0)].copy()
        if mode == "USA" and session == "DAY":
            _current_day_session_date = re.sub(
                r"[^0-9]", "", str(session_date or "")
            )[:8]
            if _current_day_session_date:
                # These rows came from the live BAA DAY request. Keep them separate
                # from prior-day archive rows when confirming a fresh 5m candle.
                work["_session_date"] = _current_day_session_date

        # Isolate the active session and trading date before resampling.
        if mode == "USA":
            if session == "REGULAR":
                # The REGULAR EMA is continuous from the same NY date's PREMARKET.
                # Use the actual completed PREMARKET candles as EMA history instead
                # of waiting for 25 new REGULAR candles or reusing a stale angle.
                # Timestamp filtering is authoritative because KIS can label a
                # returned batch with the currently requested session.
                expected_ny_date = now_ny.strftime("%Y%m%d")
                work = work.loc[
                    work["_ts"].dt.strftime("%Y%m%d") == expected_ny_date
                ].copy()
                minute_of_day = work["_ts"].dt.hour * 60 + work["_ts"].dt.minute
                work = work.loc[
                    (minute_of_day >= 4 * 60)
                    & (minute_of_day < 16 * 60)
                ].copy()
            else:
                session_aliases = {
                    "DAY": {"DAY"},
                    "PREMARKET": {"PRE", "PREMARKET"},
                    "AFTER": {"AFTER"},
                }.get(session, set())
                if session_aliases and work["_session"].ne("").any():
                    normalized_sessions = work["_session"].replace({
                        "PRE": "PREMARKET",
                        "REG": "REGULAR",
                    })
                    normalized_aliases = {
                        "PREMARKET" if item == "PRE" else
                        "REGULAR" if item == "REG" else item
                        for item in session_aliases
                    }
                    work = work.loc[normalized_sessions.isin(normalized_aliases)].copy()

                # Keep archived prior dates of this same session as EMA warm-up data.
                if session == "DAY":
                    # KIS DAY minute_key is NY-local. Convert to KST only for filtering
                    # the Korean DAY-market window, then restore NY wall time for bar keys.
                    day_end_hour = 17 if bool(now_ny.dst()) else 18
                    ts_kst = (
                        pd.DatetimeIndex(work["_ts"])
                        .tz_localize(
                            "America/New_York",
                            ambiguous="NaT",
                            nonexistent="NaT",
                        )
                        .tz_convert("Asia/Seoul")
                        .tz_localize(None)
                    )
                    work["_ts"] = ts_kst
                    day_minute_of_day = work["_ts"].dt.hour * 60 + work["_ts"].dt.minute
                    day_start_minute = 10 * 60
                    day_end_minute = day_end_hour * 60
                    work = work.loc[
                        (day_minute_of_day >= day_start_minute)
                        & (day_minute_of_day < day_end_minute)
                    ].copy()
                    work["_ts"] = (
                        pd.DatetimeIndex(work["_ts"])
                        .tz_localize("Asia/Seoul")
                        .tz_convert("America/New_York")
                        .tz_localize(None)
                    )
                else:
                    # PREMARKET / AFTER remain isolated from REGULAR and DAY.
                    minute_of_day = work["_ts"].dt.hour * 60 + work["_ts"].dt.minute
                    if session == "PREMARKET":
                        # The live frame may contain extra historical rows. Only
                        # today's NY premarket is current-session data; prior dates
                        # enter the EMA context separately through the PRE archive.
                        expected_ny_date = now_ny.strftime("%Y%m%d")
                        work = work.loc[
                            work["_ts"].dt.strftime("%Y%m%d") == expected_ny_date
                        ].copy()
                        minute_of_day = work["_ts"].dt.hour * 60 + work["_ts"].dt.minute
                        start_minute, end_minute = 4 * 60, 9 * 60 + 30
                    else:  # AFTER
                        start_minute = 16 * 60
                        end_minute = (18 if bool(now_ny.dst()) else 17) * 60
                    work = work.loc[
                        (minute_of_day >= start_minute)
                        & (minute_of_day < end_minute)
                    ].copy()
        else:
            # KOR uses today's regular-session completed minutes only.
            expected_kor_date = now_kst.strftime("%Y%m%d")
            minute_of_day = work["_ts"].dt.hour * 60 + work["_ts"].dt.minute
            work = work.loc[
                (work["_ts"].dt.strftime("%Y%m%d") == expected_kor_date)
                & (minute_of_day >= 9 * 60)
                & (minute_of_day < 15 * 60 + 30)
            ].copy()

        work = (
            work.sort_values("_ts")
            .drop_duplicates(subset=["_ts"], keep="last")
            .reset_index(drop=True)
        )

        # EMA trend context may include completed minutes from the prior matching USA
        # session. PREMARKET uses only PRE archives; DAY uses only DAY archives.
        # Archived bars seed the EMA calculation only. The direction confirmation
        # counter below still advances exclusively on today's current-session 5m bars.
        trend_work = work.copy()
        trend_work["_is_current_session"] = True
        if mode == "USA" and session in ("DAY", "PREMARKET"):
            _ema_history_ticker = str(
                (getattr(df, "attrs", {}) or {}).get("ticker")
                or globals().get("CURRENT_LEV")
                or USA_LEV
            ).upper().strip()
            _ema_archive_session = "PRE" if session == "PREMARKET" else "DAY"
            _ema_session_label = "PREMARKET" if session == "PREMARKET" else "DAY"
            _prior_session_ema_rows = _load_usa_prior_session_ema_bars_from_archive(
                _ema_history_ticker,
                session=_ema_archive_session,
                current_session_date=session_date,
                max_rows=500,
            )
            if _prior_session_ema_rows:
                _prior_session_ema_frame = pd.DataFrame(_prior_session_ema_rows)
                _prior_session_ema_frame["_is_current_session"] = False
                trend_work = pd.concat(
                    [_prior_session_ema_frame, trend_work],
                    ignore_index=True,
                )
                log_event_keepalive(
                    f"USA_{_ema_archive_session}_EMA_CONTEXT_{_ema_history_ticker}",
                    f"🧩 [USA {_ema_session_label} EMA CONTEXT] {_ema_history_ticker} "
                    f"| 이전 {_ema_session_label} 완료 1분봉={len(_prior_session_ema_rows)} "
                    f"| 오늘 {_ema_session_label} 1분봉={len(work)} "
                    f"| EMA 입력 합계={len(trend_work)} "
                    f"| 과거 봉은 EMA 워밍업 전용",
                    interval_sec=300,
                )
            else:
                log_event_keepalive(
                    f"USA_{_ema_archive_session}_EMA_CONTEXT_WAIT_{_ema_history_ticker}",
                    f"⏳ [USA {_ema_session_label} EMA CONTEXT] {_ema_history_ticker} "
                    f"| 이전 {_ema_session_label} 아카이브 없음/부족 "
                    f"| 오늘 데이터로 워밍업 진행 "
                    f"| 과거 봉 부족분은 오늘 완료봉이 채움",
                    interval_sec=300,
                )

        for _price_column in ("high", "low"):
            if _price_column not in trend_work.columns:
                trend_work[_price_column] = trend_work["close"]
            else:
                trend_work[_price_column] = pd.to_numeric(
                    trend_work[_price_column], errors="coerce"
                ).fillna(trend_work["close"])
        trend_work = (
            trend_work.sort_values("_ts")
            .drop_duplicates(subset=["_ts"], keep="last")
            .reset_index(drop=True)
        )
        raw_minute_count = int(len(trend_work))
        if "_is_current_session" in trend_work.columns:
            _current_session_mask = trend_work["_is_current_session"].fillna(False).astype(bool)
            current_minute_count = int(_current_session_mask.sum())
            archive_minute_count = int((~_current_session_mask).sum())
        if not trend_work.empty:
            first_input_minute = pd.Timestamp(trend_work["_ts"].iloc[0]).strftime("%Y-%m-%d %H:%M")
            last_input_minute = pd.Timestamp(trend_work["_ts"].iloc[-1]).strftime("%Y-%m-%d %H:%M")
        if trend_work.empty:
            raise ValueError(f"{session} 세션의 EMA 입력 1분봉 없음")

        # Aggregate exact consecutive 1-minute observations into the configured session interval.
        trend_work["_bucket"] = trend_work["_ts"].dt.floor(f"{interval_minutes}min")
        grouped = trend_work.groupby("_bucket", sort=True).agg(
            close=("close", "last"),
            high=("high", "max"),
            low=("low", "min"),
            count=("close", "count"),
            first_ts=("_ts", "min"),
            last_ts=("_ts", "max"),
            current_count=("_is_current_session", "sum"),
        )
        expected_last = grouped.index + pd.to_timedelta(interval_minutes - 1, unit="min")
        complete_mask = (
            grouped["count"].eq(interval_minutes)
            & grouped["first_ts"].eq(grouped.index)
            & grouped["last_ts"].eq(expected_last)
        )
        current_complete_mask = (
            complete_mask & grouped["current_count"].eq(interval_minutes)
        )
        total_5m_bucket_count = int(len(grouped))
        complete_5m_bucket_count = int(complete_mask.sum())
        incomplete_5m_bucket_count = max(
            0, total_5m_bucket_count - complete_5m_bucket_count
        )
        current_complete_5m_bucket_count = int(current_complete_mask.sum())
        current_completed_bar_keys = {
            pd.Timestamp(bucket).strftime("%Y%m%d%H%M")
            for bucket in grouped.index[current_complete_mask]
        }
        # ETA may subtract only a contiguous partial 5m bucket from the remaining
        # time. A gap or stale minute feed makes the ETA unknown rather than false.
        _current_partial_rows = grouped.loc[
            (~complete_mask) & grouped["current_count"].gt(0)
        ]
        if not _current_partial_rows.empty:
            _partial_bucket = _current_partial_rows.index[-1]
            _partial_row = _current_partial_rows.iloc[-1]
            _partial_first = pd.Timestamp(_partial_row["first_ts"])
            _partial_last = pd.Timestamp(_partial_row["last_ts"])
            _partial_count = int(_partial_row["current_count"])
            _partial_elapsed = int(
                (_partial_last - pd.Timestamp(_partial_bucket)).total_seconds() // 60
            ) + 1
            _partial_span_count = int(
                (_partial_last - _partial_first).total_seconds() // 60
            ) + 1
            if (
                _partial_first == pd.Timestamp(_partial_bucket)
                and _partial_elapsed == _partial_span_count
                and _partial_count == _partial_span_count
                and 0 < _partial_elapsed < interval_minutes
            ):
                current_partial_5m_minutes = _partial_elapsed

        # At an exact 5m boundary there may not be a row in the new bucket yet.
        # Use a zero-minute partial only when the latest completed 1m source is fresh.
        if current_partial_5m_minutes is None and work is not None and not work.empty:
            _warmup_clock = now_ny if mode == "USA" else now_kst
            _warmup_clock_naive = _warmup_clock.replace(tzinfo=None)
            _latest_current_minute = pd.Timestamp(work["_ts"].max())
            _latest_current_age = (
                _warmup_clock_naive - _latest_current_minute
            ).total_seconds() / 60.0
            if (
                0.0 <= _latest_current_age <= 2.0
                and int(_warmup_clock.minute) % interval_minutes == 0
            ):
                current_partial_5m_minutes = 0

        if incomplete_5m_bucket_count:
            _incomplete_indices = list(grouped.index[~complete_mask])
            _sample_indices = _incomplete_indices[:2]
            if len(_incomplete_indices) > 2:
                _sample_indices.extend(_incomplete_indices[-2:])
            for _bucket in dict.fromkeys(_sample_indices):
                _bucket_row = grouped.loc[_bucket]
                _first = pd.Timestamp(_bucket_row["first_ts"]).strftime("%H:%M")
                _last = pd.Timestamp(_bucket_row["last_ts"]).strftime("%H:%M")
                incomplete_5m_bucket_examples.append(
                    f"{pd.Timestamp(_bucket).strftime('%m-%d %H:%M')} "
                    f"{int(_bucket_row['count'])}/{interval_minutes}분 "
                    f"({_first}~{_last})"
                )
        grouped = grouped.loc[complete_mask]
        _trend_atr_context = calculate_atr_percentage_context(
            grouped[["high", "low", "close"]].to_dict("records"),
            period=int(LIVE_CONFIG.get("EMA_ANGLE_ATR_PERIOD", 14) or 14),
            baseline_bars=int(LIVE_CONFIG.get("EMA_ANGLE_ATR_BASELINE_BARS", 60) or 60),
        ) if not grouped.empty else {}
        trend_atr_pct = _trend_atr_context.get("atr_pct")
        trend_atr_baseline_pct = _trend_atr_context.get("baseline_atr_pct")
        trend_angle_threshold_degrees = calculate_adaptive_ema_angle_threshold(
            trend_atr_pct, trend_atr_baseline_pct,
            base_threshold_degrees=LIVE_CONFIG.get("EMA_ANGLE_BASE_THRESHOLD_DEG", 2.5),
            minimum_threshold_degrees=LIVE_CONFIG.get("EMA_ANGLE_MIN_THRESHOLD_DEG", 1.5),
            maximum_threshold_degrees=LIVE_CONFIG.get("EMA_ANGLE_MAX_THRESHOLD_DEG", 4.5),
            adaptive_enabled=bool(LIVE_CONFIG.get("EMA_ANGLE_ADAPTIVE_ENABLED", True)),
        )
        if grouped.empty:
            raise ValueError(
                f"완료 {interval_minutes}분봉 구성 대기 "
                f"(원본 1분봉 {raw_minute_count}개)"
            )

        completed_closes = [
            float(value) for value in grouped["close"].tolist()
            if pd.notna(value) and float(value) > 0
        ]
        warmup_metrics = _session_ema_warmup_metrics(
            len(completed_closes),
            required_bars,
            interval_minutes,
            current_partial_5m_minutes,
        )
        if completed_closes:
            bar_key = pd.Timestamp(grouped.index[-1]).strftime("%Y%m%d%H%M")

        if len(completed_closes) < required_bars:
            warmup_reason = (
                f"EMA{ema_period} 워밍업({len(completed_closes)}/{required_bars} "
                f"완료 {interval_minutes}분봉)"
            )
        else:
            close_series = pd.Series(completed_closes, dtype="float64")
            ema_series = close_series.ewm(
                span=ema_period, adjust=False, min_periods=ema_period
            ).mean()
            current_ema = float(ema_series.iloc[-1])
            base_ema = float(ema_series.iloc[-1 - lookback_bars])
            if base_ema <= 0:
                raise ValueError("EMA 기울기 기준값이 0 이하")
            slope_pct = (current_ema / base_ema - 1.0) * 100.0
            angle_degrees = ema_pct_slope_angle_degrees(
                slope_pct, lookback_bars=lookback_bars
            )
            raw_direction = classify_ema20_angle_direction(
                angle_degrees, threshold_degrees=trend_angle_threshold_degrees
            )
            data_ready = angle_degrees is not None
            if not data_ready:
                warmup_reason = "5분봉 EMA 각도 계산 결과 없음"
    except Exception as exc:
        warmup_reason = f"{type(exc).__name__}: {exc}"
        raw_direction = "NEUTRAL"

    # Independent 1m EMA20 entry-timing series. It uses only completed 1m
    # observations already parsed and session-filtered above; it never selects
    # the published direction or changes the 5m trend confirmation state.
    try:
        if work is None or work.empty:
            raise ValueError("완료 1분봉 데이터 없음")
        entry_work = (
            work.sort_values("_ts")
            .drop_duplicates(subset=["_ts"], keep="last")
            .reset_index(drop=True)
        )
        entry_close_series = pd.to_numeric(
            entry_work["close"], errors="coerce"
        ).dropna().reset_index(drop=True)
        if len(entry_close_series) < 20 + entry_lookback_bars:
            raise ValueError(
                f"1분 EMA20 워밍업({len(entry_close_series)}/{20 + entry_lookback_bars})"
            )
        # A five-bar slope requires six consecutive completed 1m timestamps.
        # A gap invalidates the entry angle until a fresh contiguous window exists.
        entry_last_six_ts = pd.to_datetime(entry_work["_ts"].iloc[-6:])
        if any(
            (entry_last_six_ts.iloc[i] - entry_last_six_ts.iloc[i - 1])
            != pd.Timedelta(minutes=1)
            for i in range(1, len(entry_last_six_ts))
        ):
            raise ValueError("최근 6개 1분봉의 연속 시각 데이터 대기")
        entry_ema_series = entry_close_series.ewm(
            span=20, adjust=False, min_periods=20
        ).mean()
        _entry_atr_context = calculate_atr_percentage_context(
            entry_work[["high", "low", "close"]].to_dict("records"),
            period=int(LIVE_CONFIG.get("EMA_ANGLE_ATR_PERIOD", 14) or 14),
            baseline_bars=int(LIVE_CONFIG.get("EMA_ANGLE_ATR_BASELINE_BARS", 60) or 60),
        )
        entry_atr_pct = _entry_atr_context.get("atr_pct")
        entry_atr_baseline_pct = _entry_atr_context.get("baseline_atr_pct")
        entry_angle_threshold_degrees = calculate_adaptive_ema_angle_threshold(
            entry_atr_pct, entry_atr_baseline_pct,
            base_threshold_degrees=LIVE_CONFIG.get("EMA_ANGLE_BASE_THRESHOLD_DEG", 2.5),
            minimum_threshold_degrees=LIVE_CONFIG.get("EMA_ANGLE_MIN_THRESHOLD_DEG", 1.5),
            maximum_threshold_degrees=LIVE_CONFIG.get("EMA_ANGLE_MAX_THRESHOLD_DEG", 4.5),
            adaptive_enabled=bool(LIVE_CONFIG.get("EMA_ANGLE_ADAPTIVE_ENABLED", True)),
        )
        entry_current_ema = float(entry_ema_series.iloc[-1])
        entry_base_ema = float(
            entry_ema_series.iloc[-1 - entry_lookback_bars]
        )
        if entry_base_ema <= 0:
            raise ValueError("1분 EMA20 기울기 기준값이 0 이하")
        entry_slope_pct = (
            entry_current_ema / entry_base_ema - 1.0
        ) * 100.0
        entry_angle_degrees = ema_pct_slope_angle_degrees(
            entry_slope_pct, lookback_bars=entry_lookback_bars
        )
        if entry_angle_degrees is None:
            raise ValueError("1분 EMA20 기울기 각도 계산 불가")
        entry_raw_direction = classify_ema20_angle_direction(
            entry_angle_degrees, threshold_degrees=entry_angle_threshold_degrees
        )
        entry_bar_key = pd.Timestamp(entry_work["_ts"].iloc[-1]).strftime(
            "%Y%m%d%H%M"
        )
        entry_data_ready = True
        entry_warmup_reason = ""

        def _entry_angle_at_offset(offset):
            if len(entry_ema_series) < entry_lookback_bars + int(offset) + 1:
                return None
            end_index = len(entry_ema_series) - 1 - int(offset)
            base_index = end_index - entry_lookback_bars
            end_value = float(entry_ema_series.iloc[end_index])
            base_value = float(entry_ema_series.iloc[base_index])
            if not (
                np.isfinite(end_value)
                and np.isfinite(base_value)
                and base_value > 0
            ):
                return None
            pct = (end_value / base_value - 1.0) * 100.0
            return ema_pct_slope_angle_degrees(
                pct, lookback_bars=entry_lookback_bars
            )

        entry_previous_angle_degrees = _entry_angle_at_offset(1)
        entry_previous_2_angle_degrees = _entry_angle_at_offset(2)
        for _offset in range(2):
            _close_value = float(entry_close_series.iloc[-1 - _offset])
            _ema_value = float(entry_ema_series.iloc[-1 - _offset])
            # EARLY candidates also need price alignment before crossing +/-2.5°.
            if entry_angle_degrees > 0:
                _same_side = _close_value > _ema_value
                _opposite_side = _close_value < _ema_value
            elif entry_angle_degrees < 0:
                _same_side = _close_value < _ema_value
                _opposite_side = _close_value > _ema_value
            else:
                _same_side = _opposite_side = False
            if _same_side and entry_price_opposite_bars == 0:
                entry_price_aligned_bars += 1
            elif _opposite_side and entry_price_aligned_bars == 0:
                entry_price_opposite_bars += 1
            else:
                break
    except Exception as entry_exc:
        entry_data_ready = False
        entry_angle_degrees = None
        entry_slope_pct = None
        entry_raw_direction = "NEUTRAL"
        entry_previous_angle_degrees = None
        entry_previous_2_angle_degrees = None
        entry_price_aligned_bars = 0
        entry_price_opposite_bars = 0
        entry_warmup_reason = f"{type(entry_exc).__name__}: {entry_exc}"

    # A distinct completed 5-minute bar must pass the same +/-2.5-degree
    # directional condition twice consecutively before the published direction
    # changes. Neutral readings immediately clear a pending candidate.
    new_bar = bool(
        data_ready
        and bar_key
        and bar_key in current_completed_bar_keys
        and bar_key != str(confirmation_state.get("last_bar_key") or "")
    )
    confirmation_result = {
        "state": confirmation_state,
        "direction": previous_direction,
        "last_confirmed_direction": previous_confirmed_direction,
        "pending_direction": str(confirmation_state.get("pending_direction") or "NEUTRAL"),
        "pending_count": int(confirmation_state.get("pending_count", 0) or 0),
        "processed": False,
        "changed": False,
        "required_confirmations": 2,
    }
    if data_ready and new_bar:
        confirmation_result = update_ema_direction_confirmation(
            confirmation_state,
            raw_direction,
            bar_key,
            required_confirmations=2,
        )
        confirmation_state = dict(confirmation_result.get("state") or {})
        confirmation_state["engine_name"] = engine_name
        confirmation_state["session_date"] = session_date
        confirmation_state["session"] = session
        confirmation_map[mode] = confirmation_state

    direction = _direction(confirmation_result.get("direction") or previous_direction)
    pending_direction = str(
        confirmation_result.get("pending_direction") or "NEUTRAL"
    ).upper().strip()
    pending_count = max(0, int(confirmation_result.get("pending_count", 0) or 0))
    changed = bool(
        confirmation_result.get("changed", False)
        and direction in ("BULLISH", "BEARISH")
    )

    state["engine_id"] = engine_id
    state["session"] = session
    state["session_date"] = session_date
    state["direction"] = direction
    if direction in ("BULLISH", "BEARISH"):
        state["last_confirmed_direction"] = direction
    if changed:
        state["last_signal_bar_key"] = bar_key
    state["last_bar_key"] = bar_key or str(state.get("last_bar_key") or "")
    state_map[state_key] = state

    # A neutral reading must not erase the last ETF selected by a confirmed direction.
    if direction in ("BULLISH", "BEARISH"):
        _remember_last_directional_target(mode, direction)

    # Keep the latest completed-session angle for display only. It never feeds
    # the current-session direction classifier above.
    angle_memory = LIVE_CONFIG.get("_SESSION_EMA_LAST_VALID_ANGLE")
    if not isinstance(angle_memory, dict):
        angle_memory = {}
        LIVE_CONFIG["_SESSION_EMA_LAST_VALID_ANGLE"] = angle_memory
    previous_angle_record = angle_memory.get(mode)
    if data_ready and angle_degrees is not None:
        display_angle_degrees = float(angle_degrees)
        display_angle_session = session
        display_angle_cached = False
        angle_memory[mode] = {
            "angle_degrees": display_angle_degrees,
            "engine_name": engine_name,
            "session": session,
            "session_date": session_date,
            "bar_key": bar_key,
        }
    else:
        display_angle_degrees = None
        display_angle_session = ""
        display_angle_cached = False
        if isinstance(previous_angle_record, dict):
            try:
                _cached_angle = float(previous_angle_record.get("angle_degrees"))
                _cached_session = str(previous_angle_record.get("session") or "").upper().strip()
                _cached_date = str(previous_angle_record.get("session_date") or "").strip()
                _cached_age = _engine_reset_age_days(mode, _cached_date, session_date)
                if (
                    np.isfinite(_cached_angle)
                    and str(previous_angle_record.get("engine_name") or "") == engine_name
                    and _cached_session in ("DAY", "PREMARKET", "REGULAR", "AFTER")
                    and _cached_age is not None
                    and _cached_age < ENGINE_SESSION_RESET_INTERVAL_DAYS
                ):
                    display_angle_degrees = _cached_angle
                    display_angle_session = _cached_session
                    display_angle_cached = True
            except (TypeError, ValueError, OverflowError):
                display_angle_degrees = None

    if changed or (new_bar and (not state.get("last_logged_bar_key") or data_ready)):
        try:
            save_engine_state()
        except Exception as exc:
            log_to_file(
                f"⚠️ [SESSION EMA STATE SAVE] {mode}/{session} "
                f"{type(exc).__name__}: {exc}"
            )
    if new_bar:
        state["last_logged_bar_key"] = bar_key

    score = 1 if direction == "BULLISH" else -1 if direction == "BEARISH" else 0
    angle_text = "미확인" if angle_degrees is None else f"{float(angle_degrees):+.2f}°"
    display_angle_text = (
        "미확인" if display_angle_degrees is None
        else f"{float(display_angle_degrees):+.2f}°"
    )
    reason = (
        f"{session} EMA{ema_period} {interval_minutes}분봉 현재 각도={angle_text} "
        f"→ {direction}"
    )
    if not data_ready and display_angle_degrees is not None:
        reason += (
            f" | 표시 참고={display_angle_text} "
            f"(직전 {display_angle_session} 세션 마지막 각도, 매매판단 미사용)"
        )
    if pending_count > 0:
        reason += (
            f" | 방향전환 확인 대기={pending_direction} "
            f"{pending_count}/2 (서로 다른 완료 5분봉)"
        )
    if warmup_reason:
        reason += f" | {warmup_reason}"

    # The 5m BOS observer is separate exit-only risk management, never direction confirmation.
    source_symbol = str(
        bos_source_symbol or ("^SOX" if mode == "USA" else "KOR_CURRENT_LEV")
    ).upper().strip()
    bos_frame = bos_df if isinstance(bos_df, pd.DataFrame) else df
    bos_5m = _evaluate_5m_swing_bos(
        bos_frame,
        mode,
        source_symbol=source_symbol,
        ema_direction=direction,
    )

    # 1m EMA20 is the entry-timing observer; the 5m EMA direction remains
    # the sole target/side authority. 5m BOS contributes only structure support.
    _persistence_candidate = (
        "BULLISH" if entry_angle_degrees is not None and entry_angle_degrees > 0
        else "BEARISH" if entry_angle_degrees is not None and entry_angle_degrees < 0
        else "NEUTRAL"
    )
    _persistence_latest_5m_close = float(completed_closes[-1]) if completed_closes else None
    _bos_direction_for_persistence = normalize_bos_direction(bos_5m.get("direction"))
    _bos_status_for_persistence = str(bos_5m.get("status") or "WAIT").upper().strip()
    _aligned_bos = False
    try:
        if _persistence_candidate == "BULLISH" and _bos_direction_for_persistence == "BULLISH" and _bos_status_for_persistence == "CONFIRMED":
            _bullish_break_level = float(bos_5m.get("bullish_break_level"))
            _aligned_bos = bool(
                np.isfinite(_bullish_break_level)
                and _persistence_latest_5m_close is not None
                and _persistence_latest_5m_close > _bullish_break_level
            )
        elif _persistence_candidate == "BEARISH" and _bos_direction_for_persistence == "BEARISH" and _bos_status_for_persistence == "CONFIRMED":
            _bearish_break_level = float(bos_5m.get("bearish_break_level"))
            _aligned_bos = bool(
                np.isfinite(_bearish_break_level)
                and _persistence_latest_5m_close is not None
                and _persistence_latest_5m_close < _bearish_break_level
            )
    except (TypeError, ValueError, OverflowError):
        _aligned_bos = False

    persistence = classify_ema_trend_persistence(
        published_direction=direction,
        angle_degrees=entry_angle_degrees,
        previous_angle_degrees=entry_previous_angle_degrees,
        previous_angle_2_degrees=entry_previous_2_angle_degrees,
        price_aligned_bars=entry_price_aligned_bars,
        price_opposite_bars=entry_price_opposite_bars,
        higher_low=bool(bos_5m.get("higher_low", False)),
        lower_high=bool(bos_5m.get("lower_high", False)),
        aligned_bos=_aligned_bos,
        minimum_confirmed_angle_degrees=entry_angle_threshold_degrees,
    )
    # 11.25.03: Once a structural direction is latched, EMA risk observers
    # compare against BOS rather than the fallback 5m EMA direction.
    _risk_primary_direction = direction
    if bool(LIVE_CONFIG.get("BOS_CHOCH_5M_ALGORITHM_ENABLED", True)):
        _final_event_states_for_risk = LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE") or {}
        _final_event_state_for_risk = (
            _final_event_states_for_risk.get(mode)
            if isinstance(_final_event_states_for_risk, dict) else {}
        )
        if isinstance(_final_event_state_for_risk, dict):
            _saved_structural_direction = normalize_bos_direction(
                _final_event_state_for_risk.get("direction")
            )
            if (
                str(_final_event_state_for_risk.get("direction_source") or "").upper().strip() == "BOS_CHOCH"
                and _saved_structural_direction in ("BULLISH", "BEARISH")
            ):
                _risk_primary_direction = _saved_structural_direction

    # 11.23.07: Observe a strong opposite 1m reversal separately from the
    # active primary trend. This is a watch state, never a direction/ETF selector.
    _reversal_watch_state_map = LIVE_CONFIG.setdefault(
        "_EMA_REVERSAL_WATCH_STATE", {}
    )
    if not isinstance(_reversal_watch_state_map, dict):
        _reversal_watch_state_map = {}
        LIVE_CONFIG["_EMA_REVERSAL_WATCH_STATE"] = _reversal_watch_state_map
    _reversal_watch = update_ema_reversal_watch(
        _reversal_watch_state_map.get(mode, {}),
        primary_direction=_risk_primary_direction,
        candidate_direction=entry_raw_direction,
        angle_degrees=entry_angle_degrees,
        angle_improving=bool(persistence.get("angle_improving", False)),
        price_aligned_bars=entry_price_aligned_bars,
        structure_confirmed=bool(persistence.get("structure_confirmed", False)),
        bar_key=entry_bar_key if entry_data_ready else "",
        context_key=f"{mode}:{session}:{session_date}:{_risk_primary_direction}",
        threshold_degrees=entry_angle_threshold_degrees,
    )
    _reversal_watch_state_map[mode] = dict(_reversal_watch.get("state") or {})
    _reversal_watch_active = bool(_reversal_watch.get("active", False))
    _reversal_watch_direction = str(
        _reversal_watch.get("watch_direction") or "NEUTRAL"
    ).upper().strip()
    _reversal_watch_reason = str(_reversal_watch.get("reason") or "")
    # The confirmed 5m EMA is the published primary trend. Completed 1m EMA
    # alignment and reversal-watch state gate new entries only; they never
    # neutralize the primary trend or authorize an opposite-side entry.
    _published_direction_result = resolve_ema_published_direction(
        direction,
        entry_raw_direction,
        primary_ready=bool(data_ready and direction in ("BULLISH", "BEARISH")),
        entry_ready=entry_data_ready,
        reversal_watch_active=_reversal_watch_active,
    )
    _ema_direction_alignment = str(
        _published_direction_result.get("alignment") or "DATA_WAIT"
    ).upper().strip()
    published_direction = str(
        _published_direction_result.get("direction") or "NEUTRAL"
    ).upper().strip()
    _published_direction_reason = str(
        _published_direction_result.get("reason") or "방향 근거 부족"
    )
    if published_direction != direction:
        reason = (
            f"{reason} | 5분 기준 추세 대기: {_published_direction_reason}"
        )
    score = (
        1 if published_direction == "BULLISH"
        else -1 if published_direction == "BEARISH"
        else 0
    )
    _ema_1m_direction_aligned = bool(
        _ema_direction_alignment == "ALIGNED"
        and entry_raw_direction == direction
    )
    if not data_ready or direction not in ("BULLISH", "BEARISH"):
        _ema_direction_alignment_reason = (
            f"5분 주추세 미확정 ({direction}) — 신규진입 대기"
        )
    elif not entry_data_ready:
        _ema_direction_alignment_reason = (
            f"1분 EMA20 데이터 대기 — {entry_warmup_reason or '완료봉 확인 필요'}"
        )
    elif _ema_direction_alignment == "NEUTRAL":
        _ema_direction_alignment_reason = (
            f"5분 주추세 {direction}, 1분 EMA20 중립 "
            f"({float(entry_angle_degrees):+.2f}°) — 반등/조정 관찰, 신규진입 대기"
        )
    elif _ema_direction_alignment == "COUNTERTREND":
        _ema_direction_alignment_reason = (
            f"5분 주추세 {direction}와 1분 진입방향 {entry_raw_direction} 반대 "
            f"({float(entry_angle_degrees):+.2f}°) — 추세 전환 경계, 신규진입 차단"
        )
    elif not persistence.get("entry_allowed", False):
        _ema_direction_alignment_reason = (
            f"5분·1분 방향은 {direction} 일치 — "
            f"{persistence.get('reason') or '완료봉 가격·구조 지속성 확인 대기'}"
        )
    else:
        _ema_direction_alignment_reason = (
            f"5분 주추세와 1분 진입방향 {direction} 일치 및 진입 지속성 확인"
        )
    _persistence_entry_allowed = bool(
        data_ready
        and direction in ("BULLISH", "BEARISH")
        and entry_data_ready
        and _ema_1m_direction_aligned
        and persistence.get("entry_allowed", False)
        and not _reversal_watch_active
    )
    _entry_filter_reason = (
        f"{algorithm_name}_CONFIRMED"
        if _persistence_entry_allowed
        else (
            str(warmup_reason or "5분 주추세 데이터 준비 중")
            if not data_ready else
            str(entry_warmup_reason or "1분 진입 데이터 준비 중")
            if not entry_data_ready else
            _ema_direction_alignment_reason
        )
    )
    if _reversal_watch_active:
        _entry_filter_reason = (
            f"REVERSAL_WATCH({_reversal_watch_direction}) — {_reversal_watch_reason}"
        )

    # Strong opposite 1m EMA is a risk-only exit signal. It does not own the
    # published direction and cannot authorize an opposite-side BUY.
    _ema_1m_countertrend_state_map = LIVE_CONFIG.setdefault(
        "_EMA_1M_COUNTERTREND_RISK_EXIT_STATE", {}
    )
    if not isinstance(_ema_1m_countertrend_state_map, dict):
        _ema_1m_countertrend_state_map = {}
        LIVE_CONFIG["_EMA_1M_COUNTERTREND_RISK_EXIT_STATE"] = _ema_1m_countertrend_state_map
    _ema_1m_countertrend_risk = update_ema_countertrend_risk_exit(
        _ema_1m_countertrend_state_map.get(mode, {}),
        primary_direction=_risk_primary_direction,
        candidate_direction=entry_raw_direction,
        angle_degrees=entry_angle_degrees,
        price_aligned_bars=entry_price_aligned_bars,
        bar_key=entry_bar_key if entry_data_ready else "",
        context_key=f"{mode}:{session}:{session_date}:{_risk_primary_direction}",
        threshold_degrees=entry_angle_threshold_degrees,
        required_confirmations=2,
    )
    _ema_1m_countertrend_state_map[mode] = dict(
        _ema_1m_countertrend_risk.get("state") or {}
    )
    if new_bar and persistence.get("status") == "WHIPSAW_RISK":
        log_event_keepalive(
            f"EMA_TREND_PERSISTENCE_RISK_{mode}_{session}",
            f"⚠️ [EMA TREND WHIPSAW RISK] {mode}/{session} 후보={persistence.get('candidate_direction')} "
            f"| 확정방향={direction} | 각도={angle_text} "
            f"| EMA20 반대편 1분봉={entry_price_opposite_bars}/2 | {persistence.get('reason')}",
            interval_sec=300,
        )

    result = {
        "MARKET_STATE": algorithm_name,
        "TREND_DIRECTION": published_direction,
        "FINAL_SIGNAL_DIRECTION": published_direction,
        "SIGNAL": published_direction,
        "SCORE": score,
        "SIGNAL_ENGINE": algorithm_name,
        "RESOLVED_ENGINE": algorithm_name,
        "CURRENT_RESOLVED_MARKET_TYPE": algorithm_name,
        "ENGINE": algorithm_name,
        "DIRECTION_EVENT_SOURCE": "SESSION_EMA",
        "DIRECTION_AUTHORITY": algorithm_name,
        "BOS_DIRECTION_AUTHORITY": algorithm_name,
        "SESSION_EMA_ENGINE_ENABLED": True,
        "SESSION_EMA_READY": data_ready,
        "SESSION_EMA_SESSION": session,
        "SESSION_EMA_PERIOD": ema_period,
        "SESSION_EMA_INTERVAL_MINUTES": interval_minutes,
        "SESSION_EMA_LOOKBACK_BARS": lookback_bars,
        "SESSION_EMA_ANGLE_DEG": angle_degrees,
        "SESSION_EMA_DISPLAY_ANGLE_DEG": display_angle_degrees,
        "SESSION_EMA_DISPLAY_ANGLE_SESSION": display_angle_session,
        "SESSION_EMA_ANGLE_DISPLAY_CACHED": display_angle_cached,
        "SESSION_EMA_ANGLE_CURRENT_READY": data_ready,
        "SESSION_EMA_SLOPE_PCT": slope_pct,
        "SESSION_EMA_VALUE": current_ema,
        "SESSION_EMA_DIRECTION": published_direction,
        "SESSION_EMA_FINAL_DIRECTION": published_direction,
        "SESSION_EMA_PRIMARY_DIRECTION": direction,
        "SESSION_EMA_DIRECTION_STATUS": _ema_direction_alignment,
        "SESSION_EMA_NEUTRAL_REASON": _published_direction_reason if published_direction == "NEUTRAL" else "",
        "SESSION_EMA_PREVIOUS_CONFIRMED_DIRECTION": previous_confirmed_direction,
        "SESSION_EMA_ENGINE_NAME": engine_name,
        "SESSION_EMA_BAR_KEY": bar_key,
        "SESSION_EMA_COMPLETED_BARS": int(len(completed_closes)),
        "SESSION_EMA_RAW_MINUTE_BARS": raw_minute_count,
        "SESSION_EMA_WARMUP_REASON": str(warmup_reason or ""),
        "SESSION_EMA_DIAG_ARCHIVE_MINUTES": int(archive_minute_count),
        "SESSION_EMA_DIAG_CURRENT_MINUTES": int(current_minute_count),
        "SESSION_EMA_DIAG_TOTAL_5M_BUCKETS": int(total_5m_bucket_count),
        "SESSION_EMA_DIAG_COMPLETE_5M_BUCKETS": int(complete_5m_bucket_count),
        "SESSION_EMA_DIAG_INCOMPLETE_5M_BUCKETS": int(incomplete_5m_bucket_count),
        "SESSION_EMA_DIAG_CURRENT_COMPLETE_5M_BUCKETS": int(current_complete_5m_bucket_count),
        "SESSION_EMA_DIAG_REQUIRED_5M_BARS": int(required_bars),
        "SESSION_EMA_WARMUP_PROGRESS_PERCENT": int(warmup_metrics["progress_percent"]),
        "SESSION_EMA_WARMUP_REMAINING_BARS": int(warmup_metrics["remaining_bars"]),
        "SESSION_EMA_WARMUP_ETA_MINUTES": warmup_metrics["eta_minutes"],
        "SESSION_EMA_WARMUP_CURRENT_PARTIAL_MINUTES": current_partial_5m_minutes,
        "SESSION_EMA_DIAG_INCOMPLETE_EXAMPLES": list(incomplete_5m_bucket_examples),
        "SESSION_EMA_DIAG_FIRST_INPUT_MINUTE": first_input_minute,
        "SESSION_EMA_DIAG_LAST_INPUT_MINUTE": last_input_minute,
        "EMA20_FINAL_DIRECTION": published_direction,
        "EMA20_5M_ANGLE_DEG": angle_degrees if interval_minutes == 5 and ema_period == 20 else None,
        "EMA20_5M_ANGLE_THRESHOLD_DEG": trend_angle_threshold_degrees,
        "EMA20_5M_ATR_PCT": trend_atr_pct,
        "EMA20_5M_ATR_BASELINE_PCT": trend_atr_baseline_pct,
        "EMA20_5M_DIRECTION": direction if interval_minutes == 5 and ema_period == 20 else "NEUTRAL",
        "EMA20_1M_READY": entry_data_ready,
        "EMA20_1M_ANGLE_DEG": entry_angle_degrees,
        "EMA20_1M_ANGLE_THRESHOLD_DEG": entry_angle_threshold_degrees,
        "EMA20_1M_ATR_PCT": entry_atr_pct,
        "EMA20_1M_ATR_BASELINE_PCT": entry_atr_baseline_pct,
        "EMA20_1M_SLOPE_PCT": entry_slope_pct,
        "EMA20_1M_DIRECTION": entry_raw_direction,
        "EMA20_1M_BAR_KEY": entry_bar_key,
        "EMA_TREND_DIRECTION_ALIGNMENT": _ema_direction_alignment,
        "EMA_TREND_DIRECTION_ALIGNMENT_REASON": _ema_direction_alignment_reason,
        "EMA_TREND_1M_DIRECTION_ALIGNED": _ema_1m_direction_aligned,
        "EMA_TREND_1M_ENTRY_ALLOWED": _persistence_entry_allowed,
        "EMA20_1M_COMPLETED_BARS": int(len(entry_close_series)) if entry_close_series is not None else 0,
        "EMA20_1M_LOOKBACK_BARS": entry_lookback_bars,
        "EMA20_1M_WARMUP_REASON": entry_warmup_reason,
        "EMA_TREND_PERSISTENCE_ENABLED": True,
        "EMA_TREND_PERSISTENCE_ANGLE_TIMEFRAME": "1M",
        "EMA_TREND_PERSISTENCE_ANGLE_DEG": entry_angle_degrees,
        "EMA_TREND_PERSISTENCE_STATUS": str(persistence.get("status") or "WAIT"),
        "EMA_TREND_PERSISTENCE_CANDIDATE_DIRECTION": str(persistence.get("candidate_direction") or "NEUTRAL"),
        "EMA_TREND_PERSISTENCE_ENTRY_ALLOWED": _persistence_entry_allowed,
        "EMA_TREND_PERSISTENCE_REASON": str(persistence.get("reason") or ""),
        "EMA_REVERSAL_WATCH_ACTIVE": _reversal_watch_active,
        "EMA_REVERSAL_WATCH_STATUS": "REVERSAL_WATCH" if _reversal_watch_active else "NONE",
        "EMA_REVERSAL_WATCH_DIRECTION": _reversal_watch_direction,
        "EMA_REVERSAL_WATCH_REASON": _reversal_watch_reason,
        "EMA_REVERSAL_WATCH_TRIGGERED_NOW": bool(_reversal_watch.get("triggered_now", False)),
        "EMA_REVERSAL_WATCH_CLEARED_NOW": bool(_reversal_watch.get("cleared_now", False)),
        "EMA_REVERSAL_WATCH_CLEARED_BY_PRIMARY": bool(_reversal_watch.get("cleared_by_primary", False)),
        "EMA_TREND_PERSISTENCE_ANGLE_IMPROVING": bool(persistence.get("angle_improving", False)),
        "EMA_TREND_PERSISTENCE_PRICE_ALIGNED_BARS": int(persistence.get("price_aligned_bars", 0) or 0),
        "EMA_TREND_PERSISTENCE_PRICE_OPPOSITE_BARS": int(persistence.get("price_opposite_bars", 0) or 0),
        "EMA_TREND_PERSISTENCE_STRUCTURE_CONFIRMED": bool(persistence.get("structure_confirmed", False)),
        "EMA_TREND_PERSISTENCE_PREVIOUS_ANGLE_DEG": entry_previous_angle_degrees,
        "EMA_TREND_PERSISTENCE_PREVIOUS_2_ANGLE_DEG": entry_previous_2_angle_degrees,
        "EMA_1M_COUNTERTREND_RISK_EXIT_ENABLED": True,
        "EMA_1M_COUNTERTREND_RISK_STATUS": str(_ema_1m_countertrend_risk.get("status") or "WAIT"),
        "EMA_1M_COUNTERTREND_RISK_DIRECTION": str(_ema_1m_countertrend_risk.get("candidate_direction") or "NEUTRAL"),
        "EMA_1M_COUNTERTREND_RISK_CONFIRM_COUNT": int(_ema_1m_countertrend_risk.get("confirmation_count", 0) or 0),
        "EMA_1M_COUNTERTREND_RISK_REQUIRED_COUNT": int(_ema_1m_countertrend_risk.get("required_confirmations", 2) or 2),
        "EMA_1M_COUNTERTREND_RISK_QUALIFYING": bool(_ema_1m_countertrend_risk.get("qualifying", False)),
        "EMA_1M_COUNTERTREND_EXIT_TRIGGERED": bool(_ema_1m_countertrend_risk.get("triggered_now", False)),
        "EMA_1M_COUNTERTREND_EXIT_EVENT_KEY": str(_ema_1m_countertrend_risk.get("event_key") or ""),
        "EMA_1M_COUNTERTREND_RISK_REASON": str(_ema_1m_countertrend_risk.get("reason") or ""),
        "EMA520_WARMUP_ACTIVE": not data_ready,
        "EMA520_SESSION_DATE": session_date,
        "EMA520_BAR_KEY": bar_key,
        "EMA520_SIGNAL_BAR_KEY": str(state.get("last_signal_bar_key") or ""),
        "EMA520_CLOSE": completed_closes[-1] if completed_closes else None,
        "EMA520_CANDIDATE_DIRECTION": direction,
        "EMA520_RAW_DIRECTION": raw_direction,
        "EMA520_RAW_PREVIOUS_DIRECTION": previous_direction,
        "EMA520_RAW_DIRECTION_CHANGED": bool(
            data_ready and raw_direction in ("BULLISH", "BEARISH")
            and raw_direction != previous_direction
        ),
        "EMA520_DIRECTION_CHANGED": bool(changed),
        "EMA520_ACTIONABLE_DIRECTION_CHANGED": bool(changed),
        "EMA520_ACTIONABLE_PREVIOUS_DIRECTION": previous_direction,
        "EMA520_PREVIOUS_DIRECTION": previous_direction,
        "EMA520_TRIGGER": f"{session}_EMA{ema_period}_{interval_minutes}M_{direction}",
        "EMA520_COMPLETED_BARS": int(len(completed_closes)),
        "EMA520_REQUIRED_BARS": int(ema_period + lookback_bars),
        "EMA520_PENDING_DIRECTION": pending_direction,
        "EMA520_PENDING_COUNT": pending_count,
        "EMA520_CONFIRM_BARS": pending_count,
        "EMA520_REQUIRED_CONFIRM_BARS": 2,
        "EMA520_FAST_REVERSAL": False,
        "EMA520_5M_BACKUP_ENABLED": False,
        "EMA520_5M_BACKUP_READY": False,
        "EMA520_5M_BACKUP_BLOCKED": False,
        "EMA520_5M_BACKUP_DIRECTION": "NEUTRAL",
        "EMA520_5M_BACKUP_STATUS": "NOT_USED",
        "SWING_BOS_5M_ENABLED": bool(LIVE_CONFIG.get("SWING_BOS_5M_ENABLED", True)),
        "SWING_BOS_5M_FILTER_ENABLED": False,
        "SWING_BOS_5M_STATUS": bos_5m.get("status", "WAIT"),
        "SWING_BOS_5M_DIRECTION": bos_5m.get("direction", "NEUTRAL"),
        "SWING_BOS_5M_EVENT": bos_5m.get("event", "NONE"),
        "SWING_BOS_5M_EVENT_TYPE": bos_5m.get("event_type", "NONE"),
        "SWING_BOS_5M_PRIOR_DIRECTION": bos_5m.get("prior_direction", "NEUTRAL"),
        "SWING_BOS_5M_STRUCTURE_BIAS": bos_5m.get("structure_bias", "MIXED"),
        "SWING_BOS_5M_BREAK_LEVEL": bos_5m.get("break_level"),
        "SWING_BOS_5M_REASON": bos_5m.get("reason", ""),
        "SWING_BOS_5M_QUALITY_STATUS": bos_5m.get("quality_status", "NOT_CHECKED"),
        "SWING_BOS_5M_QUALITY_REASON": bos_5m.get("quality_reason", ""),
        "SWING_BOS_5M_QUALITY_ATR": bos_5m.get("quality_atr"),
        "SWING_BOS_5M_QUALITY_BREAK_ATR": bos_5m.get("quality_break_atr"),
        "SWING_BOS_5M_QUALITY_RELATIVE_VOLUME": bos_5m.get("quality_relative_volume"),
        "SWING_BOS_5M_QUALITY_CONFIRM_BAR_KEY": bos_5m.get("quality_confirm_bar_key", ""),
        "SWING_BOS_5M_BAR_KEY": bos_5m.get("bar_key", ""),
        "SWING_BOS_5M_NEW_EVENT": bool(
            bos_5m.get("new_event", False) and not bos_5m.get("price_action_override", False)
        ),
        "SWING_BOS_5M_DIRECTION_EVENT": bool(bos_5m.get("new_event", False)),
        "SWING_BOS_5M_PRICE_ACTION_OVERRIDE": bool(bos_5m.get("price_action_override", False)),
        "SWING_BOS_5M_PRICE_ACTION_BAR_KEY": str(bos_5m.get("price_action_bar_key") or ""),
        "SWING_BOS_5M_PRICE_ACTION_CONFIRM_BAR_KEY": str(bos_5m.get("price_action_confirm_bar_key") or ""),
        "SWING_BOS_5M_PRICE_ACTION_1M_PCT": bos_5m.get("price_action_1m_pct"),
        "SWING_BOS_5M_PRICE_ACTION_3M_PCT": bos_5m.get("price_action_3m_pct"),
        "SWING_BOS_5M_PRICE_ACTION_RVOL": bos_5m.get("price_action_relative_volume"),
        "SWING_BOS_5M_PRICE_ACTION_CONFIRMATION": str(bos_5m.get("price_action_confirmation") or ""),
        "SWING_BOS_5M_EVENT_KEY": str(bos_5m.get("event_key") or ""),
        "SWING_BOS_5M_CLOSE": bos_5m.get("close"),
        "SWING_BOS_5M_SOURCE_SYMBOL": source_symbol,
        "SWING_BOS_5M_EMA520_DIRECTION_AT_EVENT": bos_5m.get("ema520_direction_at_event", ""),
        "SWING_BOS_5M_EMA520_RELATION_AT_EVENT": bos_5m.get("ema520_relation_at_event", "NO_BASELINE"),
        "SWING_BOS_5M_EMA520_CONTEXT_EVENT_TYPE": bos_5m.get("ema520_context_event_type", "UNCLASSIFIED"),
        "MAJOR_SWING_3M_TRIGGER": f"{session}_{algorithm_name}_{direction}",
        "MAJOR_SWING_3M_FLIP_CONFIRMED": bool(changed and direction in ("BULLISH", "BEARISH")),
        "MAJOR_SWING_3M_FLIP_BLOCKED": published_direction == "NEUTRAL",
        "MAJOR_SWING_ENTRY_FILTER_ENABLED": False,
        "MAJOR_SWING_ENTRY_FILTER_ALLOWED": bool(
            data_ready and direction in ("BULLISH", "BEARISH") and _persistence_entry_allowed
        ),
        "MAJOR_SWING_ENTRY_FILTER_SCORE": 0,
        "MAJOR_SWING_ENTRY_FILTER_MIN_SCORE": 0,
        "MAJOR_SWING_ENTRY_FILTER_REASON": _entry_filter_reason,
        "REASON": reason,
    }

    LIVE_CONFIG["RESOLVED_ENGINE"] = algorithm_name
    LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = algorithm_name
    LIVE_CONFIG["BOS_DIRECTION_AUTHORITY"] = algorithm_name
    if mode == "USA":
        LIVE_CONFIG["USA_DIRECTION_AUTHORITY"] = engine_name

    if new_bar:
        if data_ready:
            _session_angle_log = f"각도={angle_text}"
        elif display_angle_degrees is not None:
            _session_angle_log = (
                f"현재 각도=미확인 | 표시 각도={display_angle_text} "
                f"(직전 {display_angle_session} 세션 마지막 값, 표시 전용)"
            )
        else:
            _session_angle_log = "각도=미확인 (현재 세션 EMA 워밍업)"
        log_to_file(
            f"🧭 [SESSION EMA] {mode}/{session} "
            f"EMA{ema_period} {interval_minutes}분 {_session_angle_log} "
            f"| 5분 주추세={direction} | 최종 표시={published_direction} ({_ema_direction_alignment})"
        )
    return result


def _evaluate_5m_swing_bos(
    df: pd.DataFrame,
    mode: str,
    source_symbol: str = None,
    ema_direction: str = None,
) -> dict:
    """Evaluate completed 5-minute swing events and snapshot their EMA520 context."""
    mode = str(mode or "KOR").upper().strip()
    source_symbol = str(source_symbol or ("^SOX" if mode == "USA" else "KOR_CURRENT_LEV")).upper().strip()
    ema_direction_snapshot = normalize_bos_direction(ema_direction)

    def _bos_day_key(value):
        digits = "".join(ch for ch in str(value or "") if ch.isdigit())
        return digits[:8] if len(digits) >= 8 else ""

    _bos_session_date = _bos_day_key(_session_date(mode))
    if not _bos_session_date:
        try:
            _bos_timezone = ZoneInfo("America/New_York" if mode == "USA" else "Asia/Seoul")
            _bos_session_date = _as_kst_datetime().astimezone(_bos_timezone).strftime("%Y%m%d")
        except Exception:
            _bos_session_date = ""
    empty = {
        "status": "WAIT", "direction": "NEUTRAL", "event": "NONE",
        "source_symbol": source_symbol,
        "session_date": _bos_session_date,
        "session_1m_rows": 0, "session_5m_bars": 0,
        "swing_high": None, "swing_low": None, "prior_swing_high": None,
        "prior_swing_low": None, "bar_key": "", "reason": "5분봉 데이터 대기",
        "break_level": None, "lower_high": False, "higher_low": False,
        "new_event": False, "event_key": "", "close": None,
        "prior_direction": "NEUTRAL",
        "ema520_direction_at_event": "",
        "ema520_relation_at_event": "NO_BASELINE",
        "ema520_context_event_type": "UNCLASSIFIED",
        "SWING_3VOTE_READY": False,
        "SWING_3VOTE_DIRECTION": "NEUTRAL",
        "SWING_3VOTE_BULLISH": 0,
        "SWING_3VOTE_BEARISH": 0,
        "SWING_3VOTE_HIGHS": [],
        "SWING_3VOTE_ANCHOR_TYPE": "",
        "SWING_3VOTE_ANCHOR_PRICE": None,
    }

    state_map = LIVE_CONFIG.setdefault("_SWING_BOS_5M_ALERT_STATE", {})
    if not isinstance(state_map, dict):
        state_map = {}
        LIVE_CONFIG["_SWING_BOS_5M_ALERT_STATE"] = state_map
    saved_state = state_map.get(mode)
    if not isinstance(saved_state, dict):
        saved_state = {"direction": "NEUTRAL", "event_key": ""}
    previous_source_symbol = str(saved_state.get("source_symbol") or "").upper().strip()
    if mode == "USA" and previous_source_symbol != source_symbol:
        had_old_direction = normalize_bos_direction(
            saved_state.get("bos_direction") or saved_state.get("direction")
        ) in ("BULLISH", "BEARISH")
        if previous_source_symbol or had_old_direction:
            log_to_file(
                f"🔄 [BOS SOURCE MIGRATION] USA {previous_source_symbol or 'LEGACY_SOXL'} "
                f"→ {source_symbol} | 구 데이터 방향/가격충격 상태 초기화"
            )
        saved_state = {"direction": "NEUTRAL", "event_key": "", "source_symbol": source_symbol}
    else:
        saved_state["source_symbol"] = source_symbol

    if _bos_session_date:
        _saved_bos_session_date = _bos_day_key(saved_state.get("session_date"))
        _saved_bos_bar_date = _bos_day_key(
            saved_state.get("bos_last_confirmed_bar_key")
            or saved_state.get("last_confirmed_bar_key")
            or saved_state.get("price_action_confirm_bar_key")
        )
        _bos_state_date_matches = bool(
            (
                _saved_bos_session_date == _bos_session_date
                if _saved_bos_session_date
                else _saved_bos_bar_date == _bos_session_date
            )
            and (
                not _saved_bos_bar_date
                or _saved_bos_bar_date == _bos_session_date
            )
        )
        if not _bos_state_date_matches:
            saved_state = {
                "direction": "NEUTRAL",
                "bos_direction": "NEUTRAL",
                "event_key": "",
                "bos_event_key": "",
                "bos_last_confirmed_bar_key": "",
                "bos_last_confirmed_bar_close_key": "",
                "last_confirmed_bar_key": "",
                "price_action_active": False,
                "price_action_direction": "NEUTRAL",
                "price_action_event_key": "",
                "price_action_bar_key": "",
                "price_action_confirm_bar_key": "",
                "source_symbol": source_symbol,
                "session_date": _bos_session_date,
            }
            state_map[mode] = saved_state
            log_to_file(
                f"🔄 [BOS SESSION RESET] {mode} | 이전 구조 이벤트를 현재 거래일에서 재사용하지 않음 "
                f"| 이전 세션={_saved_bos_session_date or _saved_bos_bar_date or 'UNKNOWN'} "
                f"| 현재 세션={_bos_session_date}"
            )
            try:
                save_engine_state()
            except Exception as _bos_reset_save_exc:
                log_to_file(
                    f"⚠️ [BOS SESSION RESET SAVE] {mode} "
                    f"{type(_bos_reset_save_exc).__name__}: {_bos_reset_save_exc}"
                )
        else:
            saved_state["session_date"] = _bos_session_date

    state_map[mode] = saved_state

    # 11.09.08: keep 5m structure and 1m price-shock state independently.
    # Migrate 11.09.07 snapshots without mistaking a PA event key for a BOS event.
    _legacy_event_key = str(saved_state.get("event_key") or "")
    _legacy_last_bar_key = str(saved_state.get("last_confirmed_bar_key") or "")
    if "bos_direction" not in saved_state:
        saved_state["bos_direction"] = normalize_bos_direction(
            saved_state.get("direction")
        )
    if "bos_event_key" not in saved_state:
        saved_state["bos_event_key"] = (
            "" if _legacy_event_key.startswith("PRICE_ACTION_SHOCK:")
            else _legacy_event_key
        )
    if "bos_last_confirmed_bar_key" not in saved_state:
        saved_state["bos_last_confirmed_bar_key"] = (
            "" if _legacy_event_key.startswith("PRICE_ACTION_SHOCK:")
            else _legacy_last_bar_key
        )
    if "bos_last_confirmed_bar_close_key" not in saved_state:
        saved_state["bos_last_confirmed_bar_close_key"] = completed_5m_bar_close_key(
            saved_state.get("bos_last_confirmed_bar_key")
        )
    _saved_pa_direction = normalize_bos_direction(
        saved_state.get("price_action_direction")
    )
    _saved_pa_confirm_key = str(saved_state.get("price_action_confirm_bar_key") or "")
    if "price_action_active" not in saved_state:
        saved_state["price_action_active"] = bool(
            _saved_pa_direction in ("BULLISH", "BEARISH") and _saved_pa_confirm_key
        )

    price_action_active = bool(saved_state.get("price_action_active"))
    price_action_direction = (
        _saved_pa_direction if price_action_active else "NEUTRAL"
    )
    active_direction = resolve_effective_bos_direction(
        saved_state.get("bos_direction"),
        saved_state.get("bos_last_confirmed_bar_key"),
        price_action_direction,
        _saved_pa_confirm_key,
    )
    saved_state["direction"] = active_direction
    state_map[mode] = saved_state

    def _wait_result(reason, status="WAIT"):
        # Keep the last confirmed BOS direction through temporary data gaps,
        # but don't permit a new entry until a fresh, complete 5-minute structure is available.
        result_status = "DATA_WAIT" if active_direction in ("BULLISH", "BEARISH") else status
        return {
            **empty,
            "status": result_status,
            "direction": active_direction,
            "prior_direction": active_direction,
            "source_symbol": source_symbol,
            "reason": str(reason),
        }

    def _apply_price_action_shock(base_result, minute_bars):
        if not bool(LIVE_CONFIG.get("SWING_BOS_PRICE_ACTION_SHOCK_ENABLED", True)):
            return base_result
        suffix = "USA" if mode == "USA" else "KOR"
        base_direction = normalize_bos_direction(
            base_result.get("direction") or active_direction
        )
        shock = evaluate_price_action_shock(
            minute_bars,
            prior_direction=base_direction,
            source_timezone=("America/New_York" if mode == "USA" else "Asia/Seoul"),
            last_event_key=str(saved_state.get("price_action_event_key") or ""),
            min_1m_pct=LIVE_CONFIG.get(f"SWING_BOS_PRICE_ACTION_SHOCK_1M_PCT_{suffix}", 0.80 if mode == "USA" else 0.30),
            min_3m_pct=LIVE_CONFIG.get(f"SWING_BOS_PRICE_ACTION_SHOCK_3M_PCT_{suffix}", 1.00 if mode == "USA" else 0.50),
            min_relative_volume=LIVE_CONFIG.get(f"SWING_BOS_PRICE_ACTION_SHOCK_RVOL_{suffix}", 1.20),
            strong_1m_pct=LIVE_CONFIG.get(f"SWING_BOS_PRICE_ACTION_SHOCK_STRONG_1M_PCT_{suffix}", 1.50 if mode == "USA" else 0.60),
            strong_3m_pct=LIVE_CONFIG.get(f"SWING_BOS_PRICE_ACTION_SHOCK_STRONG_3M_PCT_{suffix}", 1.50 if mode == "USA" else 0.90),
            strong_relative_volume=LIVE_CONFIG.get(f"SWING_BOS_PRICE_ACTION_SHOCK_STRONG_RVOL_{suffix}", 2.00),
            lookback_bars=LIVE_CONFIG.get("SWING_BOS_PRICE_ACTION_SHOCK_LOOKBACK_BARS", 5),
            breakout_buffer_pct=LIVE_CONFIG.get("SWING_BOS_PRICE_ACTION_SHOCK_BREAK_BUFFER_PCT", 0.03),
        )
        if shock.get("confirmed"):
            shock_direction = normalize_bos_direction(shock.get("direction"))
            event_key = str(shock.get("event_key") or "")
            if (
                shock_direction in ("BULLISH", "BEARISH")
                and shock_direction != base_direction
                and event_key
                and event_key != str(saved_state.get("price_action_event_key") or "")
            ):
                event_type = "CHOCH" if base_direction in ("BULLISH", "BEARISH") else "IMPULSE"
                confirm_bar_key = str(
                    shock.get("confirm_bar_key") or shock.get("trigger_bar_key") or ""
                )
                saved_state.update({
                    "direction": shock_direction,
                    "event_key": event_key,
                    "last_confirmed_bar_key": confirm_bar_key,
                    "price_action_active": True,
                    "price_action_event_key": event_key,
                    "price_action_direction": shock_direction,
                    "price_action_bar_key": str(shock.get("trigger_bar_key") or ""),
                    "price_action_confirm_bar_key": confirm_bar_key,
                })
                state_map[mode] = saved_state

                result = dict(base_result)
                result.update({
                    "status": "CONFIRMED",
                    "direction": shock_direction,
                    "event": f"{shock_direction}_{event_type}",
                    "event_type": event_type,
                    "prior_direction": base_direction,
                    "break_level": shock.get("break_level"),
                    "reason": str(shock.get("reason") or "완료 1분봉 가격충격 방향 전환"),
                    "new_event": True,
                    "event_key": event_key,
                    "price_action_override": True,
                    "price_action_entry_trigger_allowed": False,
                    "price_action_bar_key": str(shock.get("trigger_bar_key") or ""),
                    "price_action_confirm_bar_key": confirm_bar_key,
                    "price_action_1m_pct": shock.get("move_1m_pct"),
                    "price_action_3m_pct": shock.get("move_3m_pct"),
                    "price_action_relative_volume": shock.get("relative_volume"),
                    "price_action_confirmation": str(shock.get("confirmation") or ""),
                })
                return result

        # Carry a confirmed 1m direction across repeated calls. It is released only
        # by a later completed 5m BOS event, never by replaying an older 5m candle.
        _pa_active = bool(saved_state.get("price_action_active"))
        _pa_direction = (
            normalize_bos_direction(saved_state.get("price_action_direction"))
            if _pa_active else "NEUTRAL"
        )
        _effective_direction = resolve_effective_bos_direction(
            saved_state.get("bos_direction"),
            saved_state.get("bos_last_confirmed_bar_key"),
            _pa_direction,
            saved_state.get("price_action_confirm_bar_key"),
        )
        saved_state["direction"] = _effective_direction
        state_map[mode] = saved_state

        result = dict(base_result)
        result["direction"] = _effective_direction
        if _pa_active and _pa_direction in ("BULLISH", "BEARISH"):
            result.update({
                "status": "CONFIRMED",
                "event": "NONE",
                "event_type": "NONE",
                "new_event": False,
                "price_action_override": True,
                "price_action_entry_trigger_allowed": False,
                "price_action_bar_key": str(saved_state.get("price_action_bar_key") or ""),
                "price_action_confirm_bar_key": str(saved_state.get("price_action_confirm_bar_key") or ""),
                "reason": (
                    f"1분 가격충격 {_pa_direction} 관리방향 관찰 유지(EMA 최종방향 미변경) | "
                    f"확인봉={saved_state.get('price_action_confirm_bar_key') or 'N/A'} | "
                    "이후 완료 5분 BOS 확정 대기"
                ),
            })
        else:
            result["price_action_override"] = False
            result["price_action_entry_trigger_allowed"] = False
        return result

    try:
        if not bool(LIVE_CONFIG.get("SWING_BOS_5M_ENABLED", True)):
            return {**empty, "status": "DISABLED", "reason": "설정에서 비활성화"}
        if df is None or len(df) < 30:
            return _wait_result("1분봉 데이터 부족 — 마지막 BOS 방향 유지")

        raw = drop_forming_bar(df.copy(), mode=mode)
        if raw is None or len(raw) < 25:
            return _wait_result("완료 1분봉 부족 — 마지막 BOS 방향 유지")

        def _col(names):
            return next((name for name in names if name in raw.columns), None)

        close_col = _col(("stck_prpr", "close", "Close"))
        high_col = _col(("stck_hgpr", "high", "High"))
        low_col = _col(("stck_lwpr", "low", "Low"))
        if not close_col:
            return _wait_result("종가 컬럼 없음 — 마지막 BOS 방향 유지")
        if not high_col:
            high_col = close_col
        if not low_col:
            low_col = close_col

        if "minute_key" in raw.columns:
            stamp = pd.to_datetime(
                raw["minute_key"].astype(str).str.replace(r"[^0-9]", "", regex=True).str[:12],
                format="%Y%m%d%H%M", errors="coerce"
            )
        elif "stck_bsop_date" in raw.columns and "stck_cntg_hour" in raw.columns:
            stamp = pd.to_datetime(
                raw["stck_bsop_date"].astype(str).str.replace(r"[^0-9]", "", regex=True).str[:8]
                + raw["stck_cntg_hour"].astype(str).str.replace(r"[^0-9]", "", regex=True).str[:4],
                format="%Y%m%d%H%M", errors="coerce"
            )
        elif "datetime" in raw.columns:
            stamp = pd.to_datetime(raw["datetime"], errors="coerce")
        elif isinstance(raw.index, pd.DatetimeIndex):
            stamp = pd.Series(pd.to_datetime(raw.index), index=raw.index)
        else:
            return _wait_result("5분 집계를 위한 시간 컬럼 없음 — 마지막 BOS 방향 유지")

        open_col = _col(("stck_oprc", "open", "Open")) or close_col
        volume_col = _col(("cntg_vol", "volume", "Volume", "vol"))
        volume_values = (
            pd.to_numeric(raw[volume_col], errors="coerce").to_numpy()
            if volume_col else [float("nan")] * len(raw)
        )
        work = pd.DataFrame({
            "_ts": stamp.to_numpy(),
            "open": pd.to_numeric(raw[open_col], errors="coerce").to_numpy(),
            "high": pd.to_numeric(raw[high_col], errors="coerce").to_numpy(),
            "low": pd.to_numeric(raw[low_col], errors="coerce").to_numpy(),
            "close": pd.to_numeric(raw[close_col], errors="coerce").to_numpy(),
            "volume": volume_values,
        }).dropna(subset=["_ts", "high", "low", "close"])

        # Historical rows are retained by _calculate_session_ema_direction for EMA warm-up,
        # but the BOS/CHoCH observer must only see bars from this market's active trading date.
        if _bos_session_date:
            work = work.loc[
                work["_ts"].dt.strftime("%Y%m%d").eq(_bos_session_date)
            ].copy()
        if work.empty:
            return _wait_result(
                f"현재 거래일 완료 1분봉 없음({_bos_session_date or '날짜 확인 대기'}) "
                "| 이전 날짜 분봉은 EMA 워밍업 전용"
            )
        if len(work) < 25:
            _wait = _wait_result(
                f"현재 거래일 완료 1분봉 부족({len(work)}/25) "
                "| 이전 날짜 분봉은 EMA 워밍업 전용"
            )
            _wait["session_1m_rows"] = int(len(work))
            return _wait

        one_minute = (
            work.assign(_minute=work["_ts"].dt.floor("min"))
            .groupby("_minute", sort=True)
            .agg(
                high=("high", "max"),
                low=("low", "min"),
                close=("close", "last"),
                volume=("volume", lambda values: values.sum(min_count=1)),
            )
        )
        price_action_bars = []
        for minute_stamp, minute_row in one_minute.iterrows():
            _vol = minute_row.get("volume")
            try:
                _vol = float(_vol)
                if not (_vol > 0 and abs(_vol) != float("inf")):
                    _vol = None
            except (TypeError, ValueError):
                _vol = None
            price_action_bars.append({
                "minute_key": pd.Timestamp(minute_stamp).strftime("%Y%m%d%H%M"),
                "high": float(minute_row["high"]),
                "low": float(minute_row["low"]),
                "close": float(minute_row["close"]),
                "volume": _vol,
            })

        work["_bucket"] = work["_ts"].dt.floor("5min")
        bars = work.groupby("_bucket", sort=True).agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            count=("close", "count"),
            last_ts=("_ts", "max"),
            volume=("volume", lambda values: values.sum(min_count=1)),
        )
        # A 5-minute candle is usable only after its fifth minute is present
        # and all five one-minute observations have arrived.
        bars = bars[
            bars["last_ts"].dt.minute.mod(5).eq(4)
            & bars["count"].ge(5)
        ]
        # Share only completed 5m OHLC candles with the final 30-bar BOS engine.
        _completed_5m_bars = [
            {
                "bar_key": pd.Timestamp(bucket).strftime("%Y%m%d%H%M"),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": (
                    float(row["volume"])
                    if pd.notna(row.get("volume")) and float(row["volume"]) > 0
                    else None
                ),
            }
            for bucket, row in bars.tail(60).iterrows()
        ]
        if len(bars) < 12:
            _wait = _wait_result(
                f"완료 5분봉 부족({len(bars)}/12) — 1분 가격충격 확인 중"
            )
            _wait["completed_bars"] = _completed_5m_bars
            return _apply_price_action_shock(_wait, price_action_bars)

        left = max(2, int(LIVE_CONFIG.get("SWING_BOS_5M_LEFT_BARS", 2) or 2))
        right = max(2, int(LIVE_CONFIG.get("SWING_BOS_5M_RIGHT_BARS", 2) or 2))
        highs = bars["high"].astype(float).tolist()
        lows = bars["low"].astype(float).tolist()
        keys = [pd.Timestamp(x).strftime("%Y%m%d%H%M") for x in bars.index]
        pivots_high, pivots_low = [], []
        for i in range(left, len(bars) - right):
            high_value, low_value = highs[i], lows[i]
            if high_value > max(highs[i-left:i]) and high_value >= max(highs[i+1:i+right+1]):
                pivots_high.append((i, high_value))
            if low_value < min(lows[i-left:i]) and low_value <= min(lows[i+1:i+right+1]):
                pivots_low.append((i, low_value))

        if len(pivots_high) < 2 or len(pivots_low) < 2:
            _wait = _wait_result(
                "확정 5분 스윙 고점/저점 형성 대기 — 1분 가격충격 확인 중",
                status="BUILDING",
            )
            _wait["completed_bars"] = _completed_5m_bars
            return _apply_price_action_shock(_wait, price_action_bars)

        latest_close = float(bars["close"].iloc[-1])
        previous_close = float(bars["close"].iloc[-2])
        latest_key = keys[-1]
        latest_close_key = completed_5m_bar_close_key(latest_key)
        buffer_pct = max(
            0.0,
            min(2.0, float(LIVE_CONFIG.get("SWING_BOS_5M_BREAK_BUFFER_PCT", 0.0) or 0.0))
        )

        _pa_active_before_bos = bool(saved_state.get("price_action_active"))
        _pa_confirm_before_bos = str(saved_state.get("price_action_confirm_bar_key") or "")
        _pa_is_newer_than_bos = (
            not _pa_active_before_bos
            or is_5m_bar_close_after_minute(
                latest_key,
                _pa_confirm_before_bos,
                source_timezone=("America/New_York" if mode == "USA" else "Asia/Seoul"),
            )
        )
        _candidate_structure_key = (
            f"{keys[pivots_high[-1][0]]}:{keys[pivots_low[-1][0]]}"
        )
        _rejected_structure_key = str(
            saved_state.get("bos_quality_rejected_structure_key") or ""
        )
        _allow_missed_cross = bool(
            not _pa_active_before_bos
            and _rejected_structure_key != _candidate_structure_key
        )
        swing_3vote = evaluate_three_vote_swing_direction(
            pivots_high=pivots_high,
            pivots_low=pivots_low,
            latest_close=latest_close,
        )
        structure = evaluate_bos_structure(
            pivots_high=pivots_high,
            pivots_low=pivots_low,
            previous_close=previous_close,
            latest_close=latest_close,
            buffer_pct=buffer_pct,
            prior_direction=active_direction,
            # During a 1m override, a later 5m reversal must cross its level on
            # this new completed 5m candle; an already-broken old level is not enough.
            allow_missed_cross=_allow_missed_cross,
        )
        event_direction = normalize_bos_direction(structure.get("direction"))
        event = str(structure.get("event") or "NONE")
        event_type = str(structure.get("event_type") or "NONE").upper().strip()
        reason = str(structure.get("reason") or "스윙 구조 돌파 대기")
        ph_last = pivots_high[-1]
        pl_last = pivots_low[-1]
        # Do not put event_type in the key: a change in the saved prior direction
        # must not turn the same historical 5m candle into a second, fresh event.
        event_key = (
            f"{mode}:{keys[ph_last[0]]}:{keys[pl_last[0]]}:{latest_key}"
        )
        _last_bos_bar_key = str(saved_state.get("bos_last_confirmed_bar_key") or "")
        _last_bos_bar_close_key = str(
            saved_state.get("bos_last_confirmed_bar_close_key")
            or completed_5m_bar_close_key(_last_bos_bar_key)
        )
        _new_5m_close = bool(
            latest_close_key
            and (
                not _last_bos_bar_close_key
                or is_minute_key_after(
                    latest_close_key,
                    _last_bos_bar_close_key,
                    source_timezone=("America/New_York" if mode == "USA" else "Asia/Seoul"),
                )
            )
        )

        _candidate_new_event = bool(
            event_direction in ("BULLISH", "BEARISH")
            and _pa_is_newer_than_bos
            and _new_5m_close
            and str(saved_state.get("bos_event_key") or "") != event_key
        )
        _quality_filter_enabled = bool(
            LIVE_CONFIG.get("BOS_CHOCH_5M_QUALITY_FILTER_ENABLED", True)
        )
        _quality_result = dict(saved_state.get("last_bos_quality") or {})
        _quality_status = str(_quality_result.get("status") or "NOT_CHECKED")
        _quality_reason = str(_quality_result.get("reason") or "")
        _quality_confirm_bar_key = str(_quality_result.get("confirm_bar_key") or "")
        _quality_blocked_or_pending = False
        new_event = _candidate_new_event
        _pending_quality_event = saved_state.get("pending_bos_quality_event")

        if _quality_filter_enabled and isinstance(_pending_quality_event, dict):
            _pending_close_key = str(_pending_quality_event.get("bar_close_key") or "")
            _pending_direction = normalize_bos_direction(_pending_quality_event.get("direction"))
            _pending_level = _pending_quality_event.get("break_level")
            _pending_confirm_ready = bool(
                _new_5m_close and _pending_close_key
                and is_minute_key_after(
                    latest_close_key, _pending_close_key,
                    source_timezone=("America/New_York" if mode == "USA" else "Asia/Seoul"),
                )
            )
            if not _pending_confirm_ready:
                new_event = False
                event_direction = "NEUTRAL"
                event = "NONE"
                event_type = "NONE"
                _quality_status = "WAIT_HOLD"
                _quality_reason = "돌파 품질 통과 — 다음 완료 5분봉 종가 유지 확인 대기"
                reason = _quality_reason
                _quality_blocked_or_pending = True
            else:
                try:
                    _pending_buffer = max(
                        0.0,
                        min(2.0, float(LIVE_CONFIG.get("SWING_BOS_5M_BREAK_BUFFER_PCT", 0.0) or 0.0)),
                    )
                    _pending_holds = bool(
                        _pending_direction == "BULLISH"
                        and _pending_level is not None
                        and latest_close > float(_pending_level) * (1.0 + _pending_buffer / 100.0)
                    ) or bool(
                        _pending_direction == "BEARISH"
                        and _pending_level is not None
                        and latest_close < float(_pending_level) * (1.0 - _pending_buffer / 100.0)
                    )
                except (TypeError, ValueError, OverflowError):
                    _pending_holds = False
                if _pending_holds and _pending_direction in ("BULLISH", "BEARISH"):
                    event_direction = _pending_direction
                    event_type = str(_pending_quality_event.get("event_type") or "BOS").upper().strip()
                    event = f"{event_direction}_{event_type}"
                    event_key = str(_pending_quality_event.get("event_key") or event_key)
                    new_event = True
                    _quality_result = dict(_pending_quality_event.get("quality") or {})
                    _quality_status = "HOLD_CONFIRMED"
                    _quality_reason = (
                        f"다음 완료 5분봉 종가가 돌파선 유지 — "
                        f"{_quality_result.get('reason') or '돌파 품질 확인'}"
                    )
                    _quality_confirm_bar_key = latest_close_key
                    _quality_result.update({
                        "status": _quality_status, "reason": _quality_reason,
                        "confirm_bar_key": _quality_confirm_bar_key,
                    })
                    saved_state.pop("pending_bos_quality_event", None)
                    saved_state.pop("bos_quality_rejected_structure_key", None)
                else:
                    new_event = False
                    event_direction = "NEUTRAL"
                    event = "NONE"
                    event_type = "NONE"
                    saved_state.pop("pending_bos_quality_event", None)
                    saved_state["bos_quality_rejected_structure_key"] = str(
                        _pending_quality_event.get("structure_key") or _candidate_structure_key
                    )
                    _quality_result = dict(_pending_quality_event.get("quality") or {})
                    _quality_status = "REJECTED_HOLD"
                    _quality_reason = "다음 완료 5분봉 종가가 돌파선을 유지하지 못함 — 기존 방향 유지"
                    _quality_result.update({"status": _quality_status, "reason": _quality_reason})
                    _quality_blocked_or_pending = True
                    reason = _quality_reason

        elif _quality_filter_enabled and _candidate_new_event:
            _quality_result = evaluate_bos_break_quality(
                bars=bars.tail(max(
                    int(LIVE_CONFIG.get("BOS_CHOCH_5M_ATR_PERIOD", 10) or 10) + 2,
                    int(LIVE_CONFIG.get("BOS_CHOCH_5M_VOLUME_LOOKBACK", 10) or 10) + 2,
                )).to_dict("records"),
                direction=event_direction,
                break_level=structure.get("break_level"),
                atr_period=int(LIVE_CONFIG.get("BOS_CHOCH_5M_ATR_PERIOD", 10) or 10),
                volume_lookback=int(LIVE_CONFIG.get("BOS_CHOCH_5M_VOLUME_LOOKBACK", 10) or 10),
                minimum_break_atr=float(LIVE_CONFIG.get("BOS_CHOCH_5M_MIN_BREAK_ATR", 0.15) or 0.15),
                minimum_relative_volume=float(LIVE_CONFIG.get("BOS_CHOCH_5M_MIN_RELATIVE_VOLUME", 1.20) or 1.20),
                strong_break_atr=float(LIVE_CONFIG.get("BOS_CHOCH_5M_STRONG_BREAK_ATR", 0.40) or 0.40),
                strong_relative_volume=float(LIVE_CONFIG.get("BOS_CHOCH_5M_STRONG_RELATIVE_VOLUME", 2.00) or 2.00),
                missing_volume_minimum_break_atr=float(
                    LIVE_CONFIG.get("BOS_CHOCH_5M_MISSING_VOLUME_MIN_BREAK_ATR", 0.35) or 0.35
                ),
            )
            _quality_status = str(_quality_result.get("status") or "WAIT")
            _quality_reason = str(_quality_result.get("reason") or "")
            if not bool(_quality_result.get("qualified", False)):
                new_event = False
                event_direction = "NEUTRAL"
                event = "NONE"
                event_type = "NONE"
                saved_state["bos_quality_rejected_structure_key"] = _candidate_structure_key
                _quality_blocked_or_pending = True
                reason = f"BOS 품질 필터 보류 — {_quality_reason}"
            elif bool(_quality_result.get("immediate", False)):
                new_event = True
                _quality_status = "STRONG_CONFIRMED"
                _quality_confirm_bar_key = latest_close_key
                _quality_result.update({
                    "status": _quality_status, "confirm_bar_key": _quality_confirm_bar_key,
                })
            else:
                new_event = False
                saved_state["pending_bos_quality_event"] = {
                    "direction": event_direction,
                    "event_type": event_type,
                    "event_key": event_key,
                    "bar_key": latest_key,
                    "bar_close_key": latest_close_key,
                    "break_level": structure.get("break_level"),
                    "structure_key": _candidate_structure_key,
                    "quality": dict(_quality_result),
                }
                event_direction = "NEUTRAL"
                event = "NONE"
                event_type = "NONE"
                _quality_status = "WAIT_HOLD"
                _quality_reason = str(_quality_result.get("reason") or "다음 완료 5분봉 유지 확인 대기")
                reason = _quality_reason
                _quality_blocked_or_pending = True
        elif not _quality_filter_enabled:
            _quality_status = "DISABLED"
            _quality_reason = "BOS 품질 필터 비활성화"
        else:
            _quality_status = str(_quality_result.get("status") or "NOT_CHECKED")
            _quality_reason = str(_quality_result.get("reason") or "")

        if new_event:
            _quality_result["status"] = _quality_status
            _quality_result["reason"] = _quality_reason or str(_quality_result.get("reason") or "")
            _quality_result["confirm_bar_key"] = _quality_confirm_bar_key or latest_close_key
            saved_state["last_bos_quality"] = dict(_quality_result)
            saved_state.pop("pending_bos_quality_event", None)
            saved_state.pop("bos_quality_rejected_structure_key", None)
            _ema_bos_relation = classify_bos_ema_relation(
                ema_direction_snapshot, event_direction
            )
            saved_state.update({
                "bos_direction": event_direction,
                "bos_event_key": event_key,
                "bos_last_confirmed_bar_key": latest_key,
                "bos_last_confirmed_bar_close_key": latest_close_key,
                "ema520_direction_at_event": _ema_bos_relation["ema_direction"],
                "ema520_relation_at_event": _ema_bos_relation["relation"],
                "ema520_context_event_type": _ema_bos_relation["context_event_type"],
                "direction": event_direction,
                "event_key": event_key,
                "last_confirmed_bar_key": latest_key,
                "price_action_active": False,
            })
            state_map[mode] = saved_state
            active_direction = event_direction
        elif event_direction in ("BULLISH", "BEARISH"):
            if _pa_active_before_bos and not _pa_is_newer_than_bos:
                reason = (
                    f"과거 5분봉 신호 무시 | 5분봉 종료={latest_close_key or latest_key} "
                    f"≤ 1분 충격 확인={_pa_confirm_before_bos} | {reason}"
                )
                _stale_guard_key = f"{latest_key}:{_pa_confirm_before_bos}"
                if str(saved_state.get("_last_stale_bos_guard_log_key") or "") != _stale_guard_key:
                    log_to_file(
                        f"🛡️ [BOS STALE GUARD] {mode} ignored={event_direction} "
                        f"| 5m_open={latest_key} 5m_close={latest_close_key} "
                        f"| price_action_confirm={_pa_confirm_before_bos} "
                        f"| effective={active_direction}"
                    )
                    saved_state["_last_stale_bos_guard_log_key"] = _stale_guard_key
            elif not _new_5m_close:
                reason = f"중복/과거 5분봉 이벤트 무시 | bar={latest_key} | {reason}"
            else:
                reason = (
                    f"새 5분봉의 실제 종가 교차 미확인 — 기존 방향 유지 | {reason}"
                )
            event_direction = "NEUTRAL"
            event = "NONE"
            event_type = "NONE"
        elif active_direction not in ("BULLISH", "BEARISH"):
            if _quality_filter_enabled:
                if not _quality_blocked_or_pending:
                    reason = f"완료 5분봉 구조/돌파 품질 확인 대기 | {reason}"
            else:
                # Recovery without quality checks is available only when explicitly disabled.
                bearish_level = structure.get("bearish_break_level")
                bullish_level = structure.get("bullish_break_level")
                if (
                    bool(structure.get("lower_high"))
                    and bearish_level is not None
                    and latest_close < float(bearish_level) * (1.0 - buffer_pct / 100.0)
                ):
                    active_direction = "BEARISH"
                elif (
                    bool(structure.get("higher_low"))
                    and bullish_level is not None
                    and latest_close > float(bullish_level) * (1.0 + buffer_pct / 100.0)
                ):
                    active_direction = "BULLISH"
                if active_direction in ("BULLISH", "BEARISH"):
                    saved_state.update({
                        "bos_direction": active_direction,
                        "bos_event_key": f"RECOVERED:{mode}:{latest_key}:{active_direction}",
                        "bos_last_confirmed_bar_key": latest_key,
                        "bos_last_confirmed_bar_close_key": latest_close_key,
                        "direction": active_direction,
                        "event_key": f"RECOVERED:{mode}:{latest_key}:{active_direction}",
                        "last_confirmed_bar_key": latest_key,
                    })
                    state_map[mode] = saved_state
                    reason = f"완료봉 구조 돌파 상태 복원 | {reason}"
        else:
            if _quality_blocked_or_pending:
                reason = _quality_reason or reason
            elif active_direction == "BEARISH":
                reason = f"최근 확정 BOS 하락 방향 유지 | {reason}"
            else:
                reason = f"최근 확정 BOS 상승 방향 유지 | {reason}"

        _pa_active_after_bos = bool(saved_state.get("price_action_active"))
        if _pa_active_after_bos:
            active_direction = resolve_effective_bos_direction(
                saved_state.get("bos_direction"),
                saved_state.get("bos_last_confirmed_bar_key"),
                saved_state.get("price_action_direction"),
                saved_state.get("price_action_confirm_bar_key"),
            )
        else:
            active_direction = normalize_bos_direction(
                saved_state.get("bos_direction") or saved_state.get("direction")
            )
        saved_state["direction"] = active_direction
        state_map[mode] = saved_state

        break_level = (
            structure.get("break_level")
            or (
                structure.get("bearish_break_level")
                if active_direction == "BEARISH"
                else structure.get("bullish_break_level")
                if active_direction == "BULLISH"
                else None
            )
        )
        result = {
            "status": "CONFIRMED" if active_direction in ("BULLISH", "BEARISH") else "WATCH",
            "direction": active_direction,
            "event": event if new_event else "NONE",
            "event_type": event_type if new_event else "NONE",
            "prior_direction": structure.get("prior_direction", active_direction),
            "structure_bias": structure.get("structure_bias", "MIXED"),
            "swing_high": structure.get("swing_high"),
            "swing_low": structure.get("swing_low"),
            "prior_swing_high": structure.get("prior_swing_high"),
            "prior_swing_low": structure.get("prior_swing_low"),
            "bar_key": latest_key,
            "reason": reason,
            "quality_status": _quality_status,
            "quality_reason": _quality_reason,
            "quality_atr": _quality_result.get("atr"),
            "quality_break_atr": _quality_result.get("break_atr"),
            "quality_relative_volume": _quality_result.get("relative_volume"),
            "quality_confirm_bar_key": _quality_confirm_bar_key,
            "lower_high": bool(structure.get("lower_high")),
            "higher_low": bool(structure.get("higher_low")),
            "break_level": break_level,
            "bearish_break_level": structure.get("bearish_break_level"),
            "bullish_break_level": structure.get("bullish_break_level"),
            "new_event": bool(new_event),
            "event_key": event_key,
            "close": latest_close,
            "ema520_direction_at_event": str(saved_state.get("ema520_direction_at_event") or ""),
            "ema520_relation_at_event": str(saved_state.get("ema520_relation_at_event") or "NO_BASELINE"),
            "ema520_context_event_type": str(saved_state.get("ema520_context_event_type") or "UNCLASSIFIED"),
            "SWING_3VOTE_READY": bool(swing_3vote.get("ready", False)),
            "SWING_3VOTE_DIRECTION": str(swing_3vote.get("direction") or "NEUTRAL"),
            "SWING_3VOTE_BULLISH": int(swing_3vote.get("bullish_votes", 0) or 0),
            "SWING_3VOTE_BEARISH": int(swing_3vote.get("bearish_votes", 0) or 0),
            "SWING_3VOTE_HIGHS": list(swing_3vote.get("highs") or []),
            "SWING_3VOTE_ANCHOR_TYPE": str(swing_3vote.get("latest_pivot_type") or ""),
            "SWING_3VOTE_ANCHOR_PRICE": swing_3vote.get("latest_pivot_price"),
            "price_action_override": bool(_pa_active_after_bos),
            "price_action_entry_trigger_allowed": False,
            "price_action_bar_key": str(saved_state.get("price_action_bar_key") or "") if _pa_active_after_bos else "",
            "price_action_confirm_bar_key": str(saved_state.get("price_action_confirm_bar_key") or "") if _pa_active_after_bos else "",
            "price_action_1m_pct": None,
            "price_action_3m_pct": None,
            "price_action_relative_volume": None,
            "price_action_confirmation": "",
            "completed_bars": _completed_5m_bars,
            "session_date": _bos_session_date,
            "session_1m_rows": int(len(work)),
            "session_5m_bars": int(len(bars)),
        }

        return _apply_price_action_shock(result, price_action_bars)
    except Exception as exc:
        log_to_file(
            f"⚠️ [5M SWING BOS] 계산 오류: {type(exc).__name__}: {exc}"
        )
        return _wait_result(f"{type(exc).__name__}: {exc}", status="ERROR")


def master_quant_engine(
    df: pd.DataFrame,
    bos_df: pd.DataFrame = None,
    bos_source_symbol: str = None,
    bos_source_meta: dict = None,
) -> dict:
    """Build EMA diagnostics and attach the market-specific 5-minute BOS source."""
    mode = str(LIVE_CONFIG.get("CURRENT_MODE", "KOR") or CURRENT_MODE or "KOR").upper().strip()
    if mode not in ("KOR", "USA"):
        mode = "KOR"

    bos_source_symbol = str(
        bos_source_symbol or (CURRENT_LEV if mode == "USA" else "KOR_CURRENT_LEV")
    ).upper().strip()
    if bos_df is None:
        bos_df = df
    bos_source_meta = dict(bos_source_meta) if isinstance(bos_source_meta, dict) else {}

    result = _calculate_session_ema_direction(
        df, mode, bos_df=bos_df, bos_source_symbol=bos_source_symbol
    )
    if not isinstance(result, dict):
        result = {}

    # Keep the separate risk-only structure observer available even when the EMA20
    # 5-minute calculation returns a warmup/error result.
    if "SWING_BOS_5M_STATUS" not in result:
        bos_5m = _evaluate_5m_swing_bos(
            bos_df,
            mode,
            source_symbol=bos_source_symbol,
            ema_direction=normalize_bos_direction(
                result.get("EMA520_CANDIDATE_DIRECTION") or result.get("TREND_DIRECTION")
            ),
        )
        result.update({
            "SWING_BOS_5M_ENABLED": bool(LIVE_CONFIG.get("SWING_BOS_5M_ENABLED", True)),
            "SWING_BOS_5M_FILTER_ENABLED": bool(MAIN_SIGNAL_SOURCE != "SESSION_EMA" and LIVE_CONFIG.get("SWING_BOS_5M_FILTER_ENABLED", False)),
            "SWING_BOS_5M_STATUS": bos_5m.get("status", "WAIT"),
            "SWING_BOS_5M_DIRECTION": bos_5m.get("direction", "NEUTRAL"),
            "SWING_BOS_5M_EVENT": bos_5m.get("event", "NONE"),
            "SWING_BOS_5M_EVENT_TYPE": bos_5m.get("event_type", "NONE"),
            "SWING_BOS_5M_PRIOR_DIRECTION": bos_5m.get("prior_direction", "NEUTRAL"),
            "SWING_BOS_5M_STRUCTURE_BIAS": bos_5m.get("structure_bias", "MIXED"),
            "SWING_BOS_5M_BREAK_LEVEL": bos_5m.get("break_level"),
            "SWING_BOS_5M_REASON": bos_5m.get("reason", ""),
            "SWING_BOS_5M_BAR_KEY": bos_5m.get("bar_key", ""),
            "SWING_BOS_5M_NEW_EVENT": bool(bos_5m.get("new_event", False) and not bos_5m.get("price_action_override", False)),
            "SWING_BOS_5M_DIRECTION_EVENT": bool(bos_5m.get("new_event", False)),
            "SWING_BOS_5M_PRICE_ACTION_OVERRIDE": bool(bos_5m.get("price_action_override", False)),
            "SWING_BOS_5M_PRICE_ACTION_BAR_KEY": str(bos_5m.get("price_action_bar_key") or ""),
            "SWING_BOS_5M_PRICE_ACTION_CONFIRM_BAR_KEY": str(bos_5m.get("price_action_confirm_bar_key") or ""),
            "SWING_BOS_5M_PRICE_ACTION_1M_PCT": bos_5m.get("price_action_1m_pct"),
            "SWING_BOS_5M_PRICE_ACTION_3M_PCT": bos_5m.get("price_action_3m_pct"),
            "SWING_BOS_5M_PRICE_ACTION_RVOL": bos_5m.get("price_action_relative_volume"),
            "SWING_BOS_5M_PRICE_ACTION_CONFIRMATION": str(bos_5m.get("price_action_confirmation") or ""),
            "SWING_BOS_5M_EVENT_KEY": str(bos_5m.get("event_key") or ""),
            "SWING_BOS_5M_CLOSE": bos_5m.get("close"),
            "SWING_BOS_5M_EMA520_DIRECTION_AT_EVENT": bos_5m.get("ema520_direction_at_event", ""),
            "SWING_BOS_5M_EMA520_RELATION_AT_EVENT": bos_5m.get("ema520_relation_at_event", "NO_BASELINE"),
            "SWING_BOS_5M_EMA520_CONTEXT_EVENT_TYPE": bos_5m.get("ema520_context_event_type", "UNCLASSIFIED"),
        })

    result["SWING_BOS_5M_SOURCE_SYMBOL"] = bos_source_symbol
    result["SWING_BOS_5M_SOURCE_DATA_AGE_MIN"] = bos_source_meta.get("data_age_minutes")
    result["SWING_BOS_5M_SOURCE_DATA_FRESH"] = bool(
        bos_source_meta.get("is_live", mode == "KOR")
    )
    result["SWING_BOS_5M_SOURCE_CONTEXT"] = str(
        bos_source_meta.get("context") or ("KOR_LIVE_INSTRUMENT" if mode == "KOR" else "SOX_SOURCE_UNAVAILABLE")
    )
    result["SWING_BOS_5M_SOURCE_AVAILABLE"] = bool(
        bos_source_meta.get("available", mode == "KOR")
    )

    result.setdefault(
        "EMA520_CANDIDATE_DIRECTION",
        normalize_bos_direction(
            result.get("TREND_DIRECTION")
            or result.get("FINAL_SIGNAL_DIRECTION")
            or result.get("SIGNAL")
        ),
    )

    # 11.20.15: Session-specific EMA is the sole direction source; structure remains risk-only.
    _ema_primary_direction = normalize_bos_direction(
        result.get("EMA520_CANDIDATE_DIRECTION") or result.get("TREND_DIRECTION")
    )
    result["TREND_DIRECTION"] = _ema_primary_direction
    result["FINAL_SIGNAL_DIRECTION"] = _ema_primary_direction
    result["SIGNAL"] = _ema_primary_direction
    result["BOS_FINAL_DIRECTION"] = normalize_bos_direction(result.get("SWING_BOS_5M_DIRECTION"))
    result["BOS_FINAL_DIRECTION_ENABLED"] = False
    result["BOS_ENTRY_ALLOWED"] = False
    engine_name = str(result.get("SIGNAL_ENGINE") or "SESSION_EMA")
    result["DIRECTION_AUTHORITY"] = engine_name
    result["BOS_DIRECTION_AUTHORITY"] = engine_name
    result["SIGNAL_ENGINE"] = engine_name
    result["ENGINE"] = engine_name
    result["RESOLVED_ENGINE"] = engine_name
    result["CURRENT_RESOLVED_MARKET_TYPE"] = engine_name
    LIVE_CONFIG["BOS_DIRECTION_AUTHORITY"] = engine_name
    LIVE_CONFIG["RESOLVED_ENGINE"] = engine_name
    LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = engine_name
    return result


def _evaluate_usa_resistance_breakout_1m(df):
    """Detect a confirmed USA 1m close breakout above recent rolling swing-high resistance.

    Uses completed bars only. The breakout becomes an early BULLISH direction after two
    consecutive completed closes above the level. It remains active during a normal retest
    and is released only after two completed closes 0.10% below the line.
    Entry still passes through the independent EMA/Quant, session and order-safety checks.
    """
    if not bool(LIVE_CONFIG.get("USA_RESISTANCE_BREAKOUT_ENABLED", True)):
        return {"status": "DISABLED", "confirmed": False, "resistance": None, "close": None}

    try:
        lookback = max(15, int(LIVE_CONFIG.get("USA_RESISTANCE_LOOKBACK_BARS", 45) or 45))
        confirm_bars = max(2, int(LIVE_CONFIG.get("USA_RESISTANCE_CONFIRM_BARS", 2) or 2))
        buffer_pct = max(0.0, float(LIVE_CONFIG.get("USA_RESISTANCE_BREAK_BUFFER_PCT", 0.03) or 0.03))
        invalidation_pct = max(0.0, float(LIVE_CONFIG.get("USA_RESISTANCE_INVALIDATION_PCT", 0.10) or 0.10))
        try:
            max_overshoot_pct = float(
                LIVE_CONFIG.get("USA_RESISTANCE_BREAKOUT_MAX_OVERSHOOT_PCT", 0.75) or 0.75
            )
        except (TypeError, ValueError):
            max_overshoot_pct = 0.75
        max_overshoot_pct = max(0.10, min(2.00, max_overshoot_pct))
        session_date = str(_session_date("USA") or _as_kst_datetime().astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d"))

        state_map = LIVE_CONFIG.setdefault("_USA_RESISTANCE_BREAKOUT_STATE", {})
        if not isinstance(state_map, dict):
            state_map = {}
            LIVE_CONFIG["_USA_RESISTANCE_BREAKOUT_STATE"] = state_map
        state = state_map.get("USA") or {}
        if not isinstance(state, dict) or str(state.get("session_date") or "") != session_date:
            state = {
                "session_date": session_date,
                "status": "WAIT",
                "active": False,
                "resistance": None,
                "candidate_count": 0,
                "candidate_bar_key": "",
                "last_bar_key": "",
                "failure_count": 0,
            }

        if df is None or len(df) < 20:
            state_map["USA"] = state
            return {
                "status": "WAIT", "confirmed": bool(state.get("active", False)),
                "resistance": state.get("resistance"), "close": None,
                "reason": "분봉 자료 부족",
            }

        # KIS buffer convention is [-1] forming / [-2] latest completed.
        work = df.iloc[:-1].copy()
        close_col = next((col for col in ("stck_prpr", "close", "Close") if col in work.columns), None)
        high_col = next((col for col in ("stck_hgpr", "high", "High") if col in work.columns), close_col)
        if close_col is None or high_col is None or work.empty:
            state_map["USA"] = state
            return {
                "status": "WAIT", "confirmed": bool(state.get("active", False)),
                "resistance": state.get("resistance"), "close": None,
                "reason": "종가/고가 컬럼 부족",
            }

        work["_rb_close"] = pd.to_numeric(work[close_col], errors="coerce")
        work["_rb_high"] = pd.to_numeric(work[high_col], errors="coerce")
        work = work.dropna(subset=["_rb_close", "_rb_high"]).reset_index(drop=True)
        if len(work) < 20:
            state_map["USA"] = state
            return {
                "status": "WAIT", "confirmed": bool(state.get("active", False)),
                "resistance": state.get("resistance"), "close": None,
                "reason": "유효 분봉 자료 부족",
            }

        row = work.iloc[-1]
        bar_key = ""
        for key_col in ("minute_key", "datetime", "timestamp", "time"):
            if key_col in work.columns:
                raw_key = row.get(key_col)
                if raw_key is not None and not pd.isna(raw_key):
                    bar_key = str(raw_key).strip()
                    if bar_key:
                        break
        if not bar_key and "stck_bsop_date" in work.columns and "stck_cntg_hour" in work.columns:
            bar_key = str(row.get("stck_bsop_date") or "") + str(row.get("stck_cntg_hour") or "")[:4]
        if not bar_key and isinstance(work.index, pd.DatetimeIndex):
            bar_key = pd.Timestamp(work.index[-1]).strftime("%Y-%m-%d %H:%M:%S")
        if not bar_key:
            state_map["USA"] = state
            return {
                "status": str(state.get("status") or "WAIT"),
                "confirmed": bool(state.get("active", False)),
                "resistance": state.get("resistance"), "close": float(row["_rb_close"]),
                "reason": "완료봉 시각 키 부족",
            }

        current_close = float(work["_rb_close"].iloc[-1])
        previous_close = float(work["_rb_close"].iloc[-2])
        if current_close <= 0 or previous_close <= 0:
            state_map["USA"] = state
            return {
                "status": str(state.get("status") or "WAIT"),
                "confirmed": bool(state.get("active", False)),
                "resistance": state.get("resistance"), "close": current_close,
                "reason": "비정상 가격",
            }

        # Resistance is the highest high from the preceding completed bars.
        # Exclude only the current bar; require a fresh crossing from below rather than
        # treating an old price already far above a stale line as a new breakout.
        history_end = len(work) - 1
        effective_lookback = min(lookback, history_end)
        if effective_lookback < 12:
            state_map["USA"] = state
            return {
                "status": "WAIT", "confirmed": bool(state.get("active", False)),
                "resistance": state.get("resistance"), "close": current_close,
                "reason": f"저항 계산 이력 부족({effective_lookback}봉)",
            }

        resistance_history = work["_rb_high"].iloc[history_end-effective_lookback:history_end]
        resistance = float(resistance_history.max()) if not resistance_history.empty else 0.0
        if resistance <= 0:
            state_map["USA"] = state
            return {
                "status": "WAIT", "confirmed": bool(state.get("active", False)),
                "resistance": None, "close": current_close,
                "reason": "유효 저항선 없음",
            }

        threshold = resistance * (1.0 + buffer_pct / 100.0)
        previous_bar_key = str(state.get("last_bar_key") or "")
        is_new_bar = bar_key != previous_bar_key
        was_active = bool(state.get("active", False))
        old_status = str(state.get("status") or "WAIT")
        newly_confirmed = False
        failed_breakout = False
        failed_resistance = None
        failed_invalidation_line = None

        if is_new_bar:
            if was_active:
                active_resistance = float(state.get("resistance") or resistance)
                invalidate_line = active_resistance * (1.0 - invalidation_pct / 100.0)
                if current_close < invalidate_line:
                    state["failure_count"] = int(state.get("failure_count", 0) or 0) + 1
                else:
                    state["failure_count"] = 0

                if int(state.get("failure_count", 0) or 0) >= confirm_bars:
                    failed_resistance = active_resistance
                    failed_invalidation_line = invalidate_line
                    # A confirmed failed breakout may be attempted again after a genuinely
                    # fresh cross from below; ordinary EMA bearish reversals do not clear this.
                    failed_level_key = f"{active_resistance:.2f}"
                    applied_levels = LIVE_CONFIG.get("_USA_RESISTANCE_BREAKOUT_APPLIED_LEVELS") or {}
                    session_applied = applied_levels.get(session_date) if isinstance(applied_levels, dict) else None
                    if isinstance(session_applied, dict):
                        session_applied.pop(failed_level_key, None)
                    state.update({
                        "active": False,
                        "status": "FAILED",
                        "candidate_count": 0,
                        "candidate_bar_key": "",
                        "failure_count": 0,
                        "resistance": None,
                    })
                    failed_breakout = True
                else:
                    state["status"] = "ACTIVE"
                    state["resistance"] = active_resistance
            else:
                candidate_count = max(0, int(state.get("candidate_count", 0) or 0))
                candidate_level = state.get("resistance")
                candidate_level = float(candidate_level) if candidate_level else None

                # Confirm only if the same stored resistance is held on the next completed bar.
                if candidate_count > 0 and candidate_level is not None:
                    candidate_threshold = candidate_level * (1.0 + buffer_pct / 100.0)
                    if current_close > candidate_threshold:
                        state["candidate_count"] = candidate_count + 1
                        state["candidate_bar_key"] = bar_key
                        if int(state["candidate_count"]) >= confirm_bars:
                            state.update({
                                "active": True,
                                "status": "ACTIVE",
                                "resistance": candidate_level,
                                "candidate_count": 0,
                                "candidate_bar_key": "",
                                "failure_count": 0,
                            })
                            newly_confirmed = True
                        else:
                            state["status"] = "CANDIDATE"
                    else:
                        state.update({
                            "status": "WAIT",
                            "active": False,
                            "resistance": None,
                            "candidate_count": 0,
                            "candidate_bar_key": "",
                            "failure_count": 0,
                        })

                if not bool(state.get("active", False)) and int(state.get("candidate_count", 0) or 0) <= 0:
                    # Start a candidate only on a fresh completed-bar cross from below.
                    # Do not reactivate from a run of old closes that are already above
                    # the resistance; that made stale resistance lines force BULLISH all day.
                    if previous_close <= threshold and current_close > threshold:
                        state.update({
                            "active": False,
                            "status": "CANDIDATE",
                            "resistance": resistance,
                            "candidate_count": 1,
                            "candidate_bar_key": bar_key,
                            "failure_count": 0,
                        })

            state["last_bar_key"] = bar_key

        status = str(state.get("status") or "WAIT")
        confirmed = bool(state.get("active", False))
        line = float(state.get("resistance") or resistance)
        breakout_pct = ((current_close / line) - 1.0) * 100.0 if line > 0 else None
        stale_rejected = False
        duplicate_suppressed = False
        if newly_confirmed:
            if breakout_pct is None or breakout_pct > max_overshoot_pct:
                stale_rejected = True
                state.update({
                    "active": False,
                    "status": "STALE_REJECTED",
                    "candidate_count": 0,
                    "candidate_bar_key": "",
                    "failure_count": 0,
                    "resistance": None,
                })
                newly_confirmed = False
                confirmed = False
            else:
                applied_levels = LIVE_CONFIG.setdefault("_USA_RESISTANCE_BREAKOUT_APPLIED_LEVELS", {})
                if not isinstance(applied_levels, dict):
                    applied_levels = {}
                    LIVE_CONFIG["_USA_RESISTANCE_BREAKOUT_APPLIED_LEVELS"] = applied_levels
                session_applied = applied_levels.setdefault(session_date, {})
                if not isinstance(session_applied, dict):
                    session_applied = {}
                    applied_levels[session_date] = session_applied
                event_level_key = f"{line:.2f}"
                if event_level_key in session_applied:
                    duplicate_suppressed = True
                    state.update({
                        "active": False,
                        "status": "DUPLICATE_SUPPRESSED",
                        "candidate_count": 0,
                        "candidate_bar_key": "",
                        "failure_count": 0,
                        "resistance": None,
                    })
                    newly_confirmed = False
                    confirmed = False
                else:
                    session_applied[event_level_key] = {
                        "bar_key": bar_key,
                        "breakout_pct": round(float(breakout_pct), 4),
                    }
                    # Keep the cache bounded in long-running sessions.
                    if len(session_applied) > 200:
                        for _old_key in list(session_applied.keys())[:-200]:
                            session_applied.pop(_old_key, None)
        if stale_rejected:
            status = "STALE_REJECTED"
            log_to_file(
                f"🛑 [USA RESISTANCE BREAKOUT REJECTED STALE] bar={bar_key} "
                f"close={current_close:.4f} resistance={line:.4f} "
                f"overshoot={breakout_pct:+.3f}% > max={max_overshoot_pct:.2f}% "
                "| stale/overshot resistance cannot force BULLISH"
            )
        elif duplicate_suppressed:
            status = "DUPLICATE_SUPPRESSED"
            log_to_file(
                f"🧱 [USA RESISTANCE BREAKOUT DUPLICATE SUPPRESSED] "
                f"session={session_date} bar={bar_key} level={line:.4f} "
                "| same resistance level already applied this session"
            )
        status = str(state.get("status") or status or "WAIT")
        confirmed = bool(state.get("active", False))
        result = {
            "status": status,
            "confirmed": confirmed,
            "newly_confirmed": newly_confirmed,
            "failed": failed_breakout,
            "resistance": line,
            "close": current_close,
            "breakout_pct": breakout_pct,
            "bar_key": bar_key,
            "confirm_bars": confirm_bars,
            "buffer_pct": buffer_pct,
            "max_overshoot_pct": max_overshoot_pct,
            "one_shot_level_key": f"{line:.2f}" if confirmed else None,
            "failed_resistance": failed_resistance,
            "failed_invalidation_line": failed_invalidation_line,
            "reason": (
                f"완료 1분봉 {confirm_bars}회 저항 돌파 확인"
                if confirmed else
                "저항선 상향 돌파 후보" if status == "CANDIDATE" else
                "저항 돌파 실패 확인" if failed_breakout else
                "저항 돌파 조건 미충족"
            ),
        }

        if status != old_status or newly_confirmed or failed_breakout:
            line_text = f"{line:.4f}"
            close_text = f"{current_close:.4f}"
            if status == "CANDIDATE":
                log_to_file(
                    f"👀 [USA RESISTANCE BREAKOUT CANDIDATE] "
                    f"bar={bar_key} close={close_text} resistance={line_text} "
                    f"| buffer={buffer_pct:.3f}% | 다음 완료봉 확인 대기"
                )
            elif confirmed and (newly_confirmed or not was_active):
                log_to_file(
                    f"✅ [USA RESISTANCE BREAKOUT CONFIRMED] "
                    f"bar={bar_key} close={close_text} resistance={line_text} "
                    f"| break={breakout_pct:+.3f}% | completed bars={confirm_bars}"
                )
            elif failed_breakout:
                _failed_line_text = f"{float(failed_resistance):.4f}" if failed_resistance else line_text
                _failed_invalidation_text = (
                    f"{float(failed_invalidation_line):.4f}" if failed_invalidation_line else "NA"
                )
                log_to_file(
                    f"🧯 [USA RESISTANCE BREAKOUT FAILED] bar={bar_key} close={close_text} "
                    f"active_resistance={_failed_line_text} invalidation_line={_failed_invalidation_text} "
                    f"| {confirm_bars}개 완료봉에서 무효화 가격 이탈 확인"
                )

        state_map["USA"] = state
        return result

    except Exception as e:
        log_to_file(
            f"⚠️ [USA RESISTANCE BREAKOUT] 계산 실패: {type(e).__name__}: {e}"
        )
        state_map = LIVE_CONFIG.get("_USA_RESISTANCE_BREAKOUT_STATE") or {}
        state = state_map.get("USA") or {}
        return {
            "status": str(state.get("status") or "ERROR"),
            "confirmed": bool(state.get("active", False)),
            "resistance": state.get("resistance"),
            "close": None,
            "reason": f"{type(e).__name__}: {e}",
        }


def signal_action_text(signal: str, mode: str = "KOR") -> str:
    """
    BULLISH/BEARISH 신호를 사람이 바로 이해할 수 있는 '신규 진입 후보' 의미로 변환한다.
    자동매매는 반전 시 기존 포지션을 먼저 청산한 뒤, 별도의 재평가를 거쳐
    같은 방향 / 반대 방향 / WAIT 중 하나를 다시 결정한다.
    """
    signal = str(signal or "").strip().upper()
    mode = str(mode or "KOR").strip().upper()

    if signal == "BULLISH":
        if mode == "USA":
            return "상승 후보 → 레버리지(SOXL) 재진입 검토"
        return "상승 후보 → 레버리지 재진입 검토"

    if signal == "BEARISH":
        if mode == "USA":
            return "하락 후보 → 인버스(SOXS) 재진입 검토"
        return "하락 후보 → 인버스 재진입 검토"

    return "신규 매매 보류 → WAIT"

# ==============================================================================
def build_trade_intent(
    mode, ticker, side, qty=0, signal="NEUTRAL",
    confidence=0, source="AUTO", reason="", is_manual=False
):
    """실제 주문 전에 기록할 표준 Trade Intent를 생성한다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()
    signal = _ai_norm_direction(signal)

    try:
        qty_value = float(qty or 0)
    except Exception:
        qty_value = 0.0
    try:
        confidence_value = float(confidence or 0)
    except Exception:
        confidence_value = 0.0

    intent = {
        "intent_id": f"{mode}-{ticker}-{side}-{int(time.time() * 1000)}",
        "created_ts": time.time(),
        "created_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
        "mode": mode,
        "ticker": ticker,
        "side": side,
        "qty": qty_value,
        "signal": signal,
        "confidence": confidence_value,
        "source": str(source or "AUTO")[:40],
        "reason": str(reason or "")[:240],
        "is_manual": bool(is_manual),
        "ai_final_direction": _ai_norm_direction(
            LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL")
        ),
        "trend_direction": _ai_norm_direction(
            LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
        ),
        "engine": str(
            LIVE_CONFIG.get("RESOLVED_ENGINE")
            or LIVE_CONFIG.get("CURRENT_RESOLVED_MARKET_TYPE")
            or ""
        ),
    }

    if bool(LIVE_CONFIG.get("TRADE_INTENT_TRACE", True)):
        LIVE_CONFIG["LAST_TRADE_INTENT"] = intent
        log_to_file(
            f"🧾 [TRADE INTENT] {mode} {ticker} {side} "
            f"qty={qty_value:g} signal={signal} conf={confidence_value:.0f} "
            f"source={intent['source']}"
        )
    return intent


def risk_gate(mode, ticker, side, qty=0, is_manual=False, intent=None, is_market_close=False, check_equity=False, existing_position=False):
    """주문 직전 중앙 Risk Gate. 상세 차단 사유를 반환한다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()
    try:
        qty_value = float(qty or 0)
    except Exception:
        qty_value = 0.0

    checks = []
    blocks = []

    def check(name, passed, detail=""):
        item = {
            "name": name,
            "passed": bool(passed),
            "detail": str(detail or "")[:180],
        }
        checks.append(item)
        if not passed:
            blocks.append(item)

    check("MODE", mode in ("KOR", "USA"), f"mode={mode}")
    check("TICKER", bool(ticker), f"ticker={ticker}")
    check("SIDE", side in ("BUY", "SELL"), f"side={side}")
    check("QTY", qty_value > 0, f"qty={qty_value:g}")
    if side == "BUY" and mode == "USA" and not is_manual:
        _usa_event_blackout = _usa_soxx_orb_current_event_blackout()
        check(
            "USA_EVENT_BLACKOUT",
            not bool(_usa_event_blackout),
            (
                f"{_usa_event_blackout.get('name')} "
                f"{_usa_event_blackout.get('start')}~{_usa_event_blackout.get('end')} ET"
                if _usa_event_blackout else "clear"
            ),
        )
    check(
        "ENGINE_RUNNING",
        bool(IS_ENGINE_RUNNING) or bool(is_manual),
        f"running={IS_ENGINE_RUNNING}",
    )

    if side == "BUY":
        check(
            "BUY_DISABLED",
            not bool(BUY_DISABLED) or bool(is_manual),
            f"BUY_DISABLED={BUY_DISABLED}",
        )

        # 9.29.2: 당일 Equity 손실한도는 실제 자동매매 직전에만 확인한다.
        # stop_loss_thread의 주기적 계좌 감시는 제거하고, BUY 주문 시점의
        # KIS 실제 계좌 평가금액으로 한도를 판단한다.
        # SELL/청산은 Equity 손실한도 때문에 막지 않는다.
        if check_equity and not is_manual and mode in ("KOR", "USA"):
            try:
                equity_risk = update_daily_equity_risk(
                    mode=mode,
                    force=True,
                    reason="PRE_TRADE",
                )
                equity_shutdown = bool(equity_risk.get("shutdown", False))
                equity_loss = float(equity_risk.get("loss_pct", 0) or 0)
                equity_limit = float(equity_risk.get("limit_pct", 0) or 0)
                check(
                    "DAILY_EQUITY_LOSS_LIMIT",
                    not equity_shutdown,
                    f"loss={equity_loss:.2f}%/{equity_limit:.2f}%",
                )
            except Exception as equity_e:
                check(
                    "DAILY_EQUITY_LOSS_LIMIT",
                    False,
                    f"계좌 Equity 확인 실패: {type(equity_e).__name__}",
                )

        check(
            "TRADING_SHUTDOWN",
            not bool(TRADING_SHUTDOWN_TODAY) or bool(is_manual),
            f"shutdown={TRADING_SHUTDOWN_TODAY}",
        )
        if not is_manual:
            now = time.time()
            check(
                "STOP_LOSS_IN_PROGRESS",
                not bool(STOP_LOSS_IN_PROGRESS),
                "손절 진행 중" if STOP_LOSS_IN_PROGRESS else "clear",
            )
            global_cd = float(STOP_LOSS_COOLDOWN_UNTIL or 0.0)
            check(
                "STOP_LOSS_GLOBAL_COOLDOWN",
                now >= global_cd,
                f"remaining={max(0, int(global_cd - now))}s"
                if now < global_cd else "clear",
            )
            ticker_cd = float(STOP_LOSS_COOLDOWN_DICT.get(ticker, 0.0) or 0.0)
            check(
                "STOP_LOSS_TICKER_COOLDOWN",
                now >= ticker_cd,
                f"remaining={max(0, int(ticker_cd - now))}s"
                if now < ticker_cd else "clear",
            )
            max_day_trades = int(
                LIVE_CONFIG.get("MAX_DAILY_TRADES", 6) or 6
            )
            check(
                "MAX_DAILY_TRADES",
                bool(existing_position) or TODAY_TRADE_COUNT < max_day_trades,
                (
                    f"{TODAY_TRADE_COUNT}/{max_day_trades} | existing position transaction"
                    if existing_position
                    else f"{TODAY_TRADE_COUNT}/{max_day_trades}"
                ),
            )

    if not is_manual and not is_market_close:
        check(
            "MARKET_CLOSE_IN_PROGRESS",
            not bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)),
            "장마감 청산 진행 중"
            if LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)
            else "clear",
        )

    # execute_order()가 이미 ORDER_LOCK을 보유한 경우에는 재검사하지 않는다.
    if not is_manual and not bool(LIVE_CONFIG.get("_EXECUTE_ORDER_LOCK_HELD", False)):
        acquired = ORDER_LOCK.acquire(timeout=0.05)
        if acquired:
            ORDER_LOCK.release()
        check(
            "ORDER_LOCK_AVAILABLE",
            acquired,
            "다른 주문 실행 중" if not acquired else "clear",
        )

    # Legacy AI_FINAL_DIRECTION is saved-state metadata only; it is not an AI or order gate.
    allowed = not blocks
    result = {
        "allowed": allowed,
        "mode": mode,
        "ticker": ticker,
        "side": side,
        "qty": qty_value,
        "checks": checks,
        "blocks": blocks,
        "intent_id": (intent or {}).get("intent_id", ""),
        "timestamp": time.time(),
    }
    LIVE_CONFIG["LAST_RISK_GATE"] = result

    if allowed:
        log_to_file(
            f"🛡️ [RISK GATE] ALLOW {mode} {ticker} {side} qty={qty_value:g}"
        )
    else:
        reasons = " | ".join(
            f"{x['name']}={x['detail']}" for x in blocks
        )
        log_to_file(
            f"🛑 [RISK GATE] BLOCK {mode} {ticker} {side} "
            f"qty={qty_value:g} | {reasons}"
        )
    return result


def preflight_trade(
    mode, ticker, side, qty=0, signal="NEUTRAL",
    confidence=0, source="AUTO", reason="", is_manual=False, df=None,
    is_market_close=False, check_equity=False, existing_position=False
):
    """주문 전 기본검사 + Risk Gate. 주문 API는 호출하지 않는다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()

    if ticker in (USA_LEV, USA_INV):
        mode = "USA"
    elif ticker in (KOR_LEV, KOR_INV):
        mode = "KOR"

    checks = []
    blocks = []

    def check(name, passed, detail=""):
        item = {
            "name": name,
            "passed": bool(passed),
            "detail": str(detail or "")[:180],
        }
        checks.append(item)
        if not passed:
            blocks.append(item)

    check("MODE", mode in ("KOR", "USA"), f"mode={mode}")
    check("TICKER", bool(ticker), f"ticker={ticker}")
    check("SIDE", side in ("BUY", "SELL"), f"side={side}")

    try:
        qty_value = float(qty or 0)
    except Exception:
        qty_value = 0.0
    check("QTY", qty_value > 0, f"qty={qty_value:g}")
    check(
        "ENGINE_RUNNING",
        bool(IS_ENGINE_RUNNING) or bool(is_manual),
        f"running={IS_ENGINE_RUNNING}",
    )

    if not is_manual and not is_market_close:
        check(
            "MARKET_CLOSE_IN_PROGRESS",
            not bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)),
            "장마감 청산 진행 중"
            if LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)
            else "clear",
        )

    if not is_manual and df is not None:
        try:
            rows = len(df)
        except Exception:
            rows = 0
        check("MARKET_DATA", rows >= 3, f"bars={rows}")

    intent = build_trade_intent(
        mode=mode,
        ticker=ticker,
        side=side,
        qty=qty_value,
        signal=signal,
        confidence=confidence,
        source=source,
        reason=reason,
        is_manual=is_manual,
    )

    if blocks:
        result = {
            "allowed": False,
            "stage": "PREFLIGHT",
            "mode": mode,
            "ticker": ticker,
            "side": side,
            "qty": qty_value,
            "checks": checks,
            "blocks": blocks,
            "intent": intent,
            "timestamp": time.time(),
        }
        LIVE_CONFIG["LAST_PREFLIGHT"] = result
        reasons = " | ".join(
            f"{x['name']}={x['detail']}" for x in blocks
        )
        log_to_file(
            f"🛑 [PRE-FLIGHT] BLOCK {mode} {ticker} {side} "
            f"qty={qty_value:g} | {reasons}"
        )
        return result

    if bool(LIVE_CONFIG.get("RISK_GATE_ENABLED", True)):
        gate = risk_gate(
            mode=mode,
            ticker=ticker,
            side=side,
            qty=qty_value,
            is_manual=is_manual,
            intent=intent,
            is_market_close=is_market_close,
            check_equity=check_equity,
            existing_position=existing_position,
        )
    else:
        gate = {
            "allowed": True,
            "checks": [
                {
                    "name": "RISK_GATE_ENABLED",
                    "passed": True,
                    "detail": "disabled",
                }
            ],
            "blocks": [],
            "intent_id": intent.get("intent_id", ""),
        }
    result = {
        "allowed": bool(gate.get("allowed")),
        "stage": "RISK_GATE",
        "mode": mode,
        "ticker": ticker,
        "side": side,
        "qty": qty_value,
        "checks": checks + (gate.get("checks") or []),
        "blocks": gate.get("blocks") or [],
        "intent": intent,
        "risk_gate": gate,
        "timestamp": time.time(),
    }
    LIVE_CONFIG["LAST_PREFLIGHT"] = result

    if result["allowed"]:
        log_to_file(
            f"✅ [PRE-FLIGHT] ALLOW {mode} {ticker} {side} qty={qty_value:g}"
        )
    else:
        reasons = " | ".join(
            f"{x['name']}={x['detail']}" for x in result["blocks"]
        )
        log_to_file(
            f"🛑 [PRE-FLIGHT] BLOCK {mode} {ticker} {side} "
            f"qty={qty_value:g} | {reasons}"
        )
    return result


def _apply_trade_chop_breaker(mode, signal, quant_result=None, entry_allowed=True):
    """Pause new entries for the rest of the market trade date after two actionable flips inside 45 minutes."""
    mode = str(mode or "").upper().strip()
    direction = _ai_norm_direction(signal)
    if (
        mode not in ("KOR", "USA")
        or direction not in ("BULLISH", "BEARISH")
        or not bool(LIVE_CONFIG.get("CHOP_BREAKER_ENABLED", True))
    ):
        return bool(entry_allowed)

    state_map = LIVE_CONFIG.get("_CHOP_BREAKER_STATE") or {}
    if not isinstance(state_map, dict):
        state_map = {}
    date_key = _session_date(mode)
    now_ts = time.time()
    state = state_map.get(mode) or {}
    if not isinstance(state, dict) or str(state.get("session_date") or "") != date_key:
        baseline = _ai_norm_direction(LIVE_CONFIG.get("LAST_EXECUTED_SIGNAL") or "")
        state = {
            "session_date": date_key,
            "last_direction": baseline if baseline in ("BULLISH", "BEARISH") else "",
            "last_transition_bar_key": "",
            "transitions": [],
            "paused": False,
            "pause_reason": "",
            "paused_at": 0.0,
        }

    window_sec = max(
        5 * 60.0,
        float(LIVE_CONFIG.get("CHOP_BREAKER_WINDOW_MINUTES", 45) or 45) * 60.0,
    )
    transitions = state.get("transitions") or []
    if not isinstance(transitions, list):
        transitions = []
    transitions = [
        item for item in transitions
        if isinstance(item, dict)
        and 0 <= now_ts - float(item.get("ts", 0) or 0) <= window_sec
    ]
    state["transitions"] = transitions
    state_map[mode] = state
    LIVE_CONFIG["_CHOP_BREAKER_STATE"] = state_map

    if bool(state.get("paused", False)):
        log_event_keepalive(
            f"{mode}_CHOP_BREAKER_PAUSED",
            f"🛑 [CHOP CIRCUIT BREAKER] {mode} 당일 신규진입 중단 유지 "
            f"| {state.get('pause_reason') or '45분 내 방향전환 반복'} "
            "| 기존 포지션 청산·손절은 허용",
            interval_sec=300,
        )
        return False

    # A blocked/WAIT candidate is not an attempted trade and does not count toward the breaker.
    if not bool(entry_allowed) or is_observation_mode():
        return bool(entry_allowed)

    bar_key = ""
    if isinstance(quant_result, dict):
        bar_key = str(
            quant_result.get("EMA520_BAR_KEY")
            or quant_result.get("MAJOR_SWING_3M_BAR_KEY")
            or quant_result.get("MAJOR_SWING_3M_TRIGGER_BAR_KEY")
            or ""
        ).strip()
    if not bar_key:
        _bar_now_kst = _as_kst_datetime()
        bar_key = (
            _bar_now_kst.strftime("%Y%m%d%H%M")
            if mode == "KOR"
            else _bar_now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d%H%M")
        )

    last_direction = str(state.get("last_direction") or "").upper().strip()
    if last_direction not in ("BULLISH", "BEARISH"):
        state["last_direction"] = direction
        state["last_seen_bar_key"] = bar_key
        state_map[mode] = state
        LIVE_CONFIG["_CHOP_BREAKER_STATE"] = state_map
        return bool(entry_allowed)

    if direction != last_direction:
        last_transition_bar_key = str(state.get("last_transition_bar_key") or "")
        state["last_direction"] = direction
        if bar_key != last_transition_bar_key:
            transitions.append({
                "ts": now_ts,
                "from": last_direction,
                "to": direction,
                "bar_key": bar_key,
            })
            transitions = transitions[-20:]
            state["transitions"] = transitions
            state["last_transition_bar_key"] = bar_key
            limit = max(2, int(LIVE_CONFIG.get("CHOP_BREAKER_SWITCH_LIMIT", 2) or 2))
            if len(transitions) >= limit:
                state["paused"] = True
                state["paused_at"] = now_ts
                state["pause_reason"] = (
                    f"{len(transitions)}회 방향전환/{window_sec / 60:.0f}분"
                )
                log_to_file(
                    f"🛑 [CHOP CIRCUIT BREAKER] {mode} 당일 신규진입 중단 "
                    f"| {state['pause_reason']} | 마지막 {last_direction}→{direction} "
                    f"| bar={bar_key} | 청산·손절은 계속 허용"
                )
                try:
                    send_telegram_message(
                        f"🛑 [CHOP CIRCUIT BREAKER] {mode}\\n"
                        f"• {state['pause_reason']} 감지\\n"
                        "• 오늘 남은 시간 신규 자동진입을 중단합니다.\\n"
                        "• 기존 포지션 청산·하드/소프트스탑은 계속 허용합니다.\\n"
                        "• 다음 거래일에 자동 초기화됩니다."
                    )
                except Exception as send_error:
                    log_to_file(
                        f"⚠️ [CHOP CIRCUIT BREAKER] Telegram 실패: "
                        f"{type(send_error).__name__}: {send_error}"
                    )
                try:
                    save_engine_state()
                except Exception as save_error:
                    log_to_file(
                        f"⚠️ [CHOP CIRCUIT BREAKER] 상태 저장 실패: "
                        f"{type(save_error).__name__}: {save_error}"
                    )
        state_map[mode] = state
        LIVE_CONFIG["_CHOP_BREAKER_STATE"] = state_map

    return not bool(state.get("paused", False))


def update_usa_early_reversal_warning(ticker, current_price=None):
    """Observe intraminute reversal risk from live price; never changes direction or orders."""
    try:
        ticker = str(ticker or USA_LEV).upper().strip()
        if current_price is None:
            current_price = USA_LIVE_QUOTE.get(ticker, {}).get("price")
        price = float(current_price or 0.0)
        if price <= 0:
            return None

        now = time.time()
        quote = USA_LIVE_QUOTE.get(ticker, {}) or {}
        quote_ts = float(quote.get("ts", 0.0) or 0.0)
        if quote_ts <= 0 or now - quote_ts > USA_EARLY_WARNING_PRICE_STALE_SEC:
            return None

        history = USA_EARLY_WARNING_STATE.setdefault(
            ticker,
            {"samples": [], "last_alert_ts": 0.0, "last_direction": "", "last_session_date": "", "last_confirmed_direction": ""},
        )
        samples = history.setdefault("samples", [])
        samples.append((now, price))
        cutoff = now - USA_EARLY_WARNING_LOOKBACK_SEC
        samples[:] = [(ts, px) for ts, px in samples if ts >= cutoff and px > 0]
        if len(samples) < 2:
            return None

        reference_ts, reference_price = samples[0]
        if reference_price <= 0:
            return None
        change_pct = (price / reference_price - 1.0) * 100.0
        threshold = max(0.05, float(LIVE_CONFIG.get(
            "USA_EARLY_WARNING_MIN_MOVE_PCT", USA_EARLY_WARNING_MIN_MOVE_PCT
        ) or USA_EARLY_WARNING_MIN_MOVE_PCT))

        # A neutral 60-second window does not re-arm the same warning.
        # The same ticker/direction is notified once per NY trading date and
        # confirmed-bar regime; a changed regime or a new trading date can alert.

        # Warning direction: a sharp live downtick warns of bearish risk;
        # a sharp uptick warns of bullish risk.
        if change_pct <= -threshold:
            warning_direction = "BEARISH"
            icon = "🔴"
            label = "단기 하락 감지"
        elif change_pct >= threshold:
            warning_direction = "BULLISH"
            icon = "🟢"
            label = "단기 상승 감지"
        else:
            return None

        current_confirmed = str(
            LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION") or LIVE_CONFIG.get("TREND_DIRECTION") or "NEUTRAL"
        ).upper().strip()
        if current_confirmed not in ("BULLISH", "BEARISH"):
            current_confirmed = "NEUTRAL"

        # Alert only when warning opposes the current confirmed trend. This is a risk heads-up,
        # not an early signal and never a substitute for completed-bar confirmation.
        if current_confirmed in ("BULLISH", "BEARISH") and warning_direction == current_confirmed:
            return None

        last_direction = str(history.get("last_direction") or "").upper().strip()
        warning_session_date = _as_kst_datetime().astimezone(
            ZoneInfo("America/New_York")
        ).strftime("%Y-%m-%d")
        last_session_date = str(history.get("last_session_date") or "").strip()
        last_confirmed_direction = str(
            history.get("last_confirmed_direction") or ""
        ).upper().strip()
        if (
            warning_direction == last_direction
            and warning_session_date == last_session_date
            and current_confirmed == last_confirmed_direction
        ):
            return None

        history["last_alert_ts"] = now
        history["last_direction"] = warning_direction
        history["last_session_date"] = warning_session_date
        history["last_confirmed_direction"] = current_confirmed
        history["last_change_pct"] = change_pct
        history["last_reference_ts"] = reference_ts
        day_change_pct = None
        prior_close = None
        try:
            raw_day_change = quote.get("day_change_pct")
            if raw_day_change not in (None, ""):
                day_change_pct = float(raw_day_change)
        except (TypeError, ValueError):
            day_change_pct = None
        try:
            raw_prior_close = quote.get("prior_close")
            if raw_prior_close not in (None, "") and float(raw_prior_close) > 0:
                prior_close = float(raw_prior_close)
        except (TypeError, ValueError):
            prior_close = None
        if day_change_pct is None and prior_close and prior_close > 0:
            day_change_pct = ((price / prior_close) - 1.0) * 100.0

        day_change_text = (
            f"{day_change_pct:+.2f}%"
            if day_change_pct is not None else "확인 불가"
        )
        prior_close_text = (
            f"{prior_close:,.4f}" if prior_close is not None else "확인 불가"
        )

        # Keep the three time horizons visually distinct:
        # live 60-second movement, day move vs prior close, and completed-bar trend.
        direction_icons = {"BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "🟡"}
        short_icon = direction_icons.get(warning_direction, "🟡")
        short_korean = "단기 상승" if warning_direction == "BULLISH" else "단기 하락"
        if day_change_pct is None:
            day_direction = "UNAVAILABLE"
            day_display = "🟡 확인 불가"
        elif day_change_pct > 0.05:
            day_direction = "BULLISH"
            day_display = f"🟢 BULLISH (당일 상승) {day_change_text}"
        elif day_change_pct < -0.05:
            day_direction = "BEARISH"
            day_display = f"🔴 BEARISH (당일 하락) {day_change_text}"
        else:
            day_direction = "NEUTRAL"
            day_display = f"🟡 NEUTRAL (당일 보합) {day_change_text}"

        current_icon = direction_icons.get(current_confirmed, "🟡")
        current_korean = {
            "BULLISH": "상승 추세",
            "BEARISH": "하락 추세",
            "NEUTRAL": "중립/미확정",
        }.get(current_confirmed, "중립/미확정")
        current_display = f"{current_icon} {current_confirmed} ({current_korean})"
        short_display = f"{short_icon} {warning_direction} ({short_korean})"

        # The completed-bar trend is the primary context; the 60-second move is
        # only an opposing short-term warning and must never imply a confirmed flip.
        if current_confirmed == "BULLISH" and warning_direction == "BEARISH":
            alert_title = "상승 추세 유지 — 단기 하락 발생 — 추세 전환 여부 관찰"
            interpretation = (
                f"{current_icon} 상승 추세 유지 — {short_icon} 단기 하락 발생 — "
                "추세 전환 여부 관찰"
            )
        elif current_confirmed == "BEARISH" and warning_direction == "BULLISH":
            alert_title = "하락 추세 유지 — 단기 반등 발생 — 추세 전환 여부 관찰"
            interpretation = (
                f"{current_icon} 하락 추세 유지 — {short_icon} 단기 반등 발생 — "
                "추세 전환 여부 관찰"
            )
        elif warning_direction == "BEARISH":
            alert_title = "확정 추세 미정 — 단기 하락 발생 — 방향 확정 대기"
            interpretation = (
                f"🟡 확정 추세 미정 — {short_icon} 단기 하락 발생 — 방향 확정 대기"
            )
        else:
            alert_title = "확정 추세 미정 — 단기 상승 발생 — 방향 확정 대기"
            interpretation = (
                f"🟡 확정 추세 미정 — {short_icon} 단기 상승 발생 — 방향 확정 대기"
            )

        detected_at = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S")

        LIVE_CONFIG["USA_EARLY_WARNING_LAST"] = {
            "direction": warning_direction,
            "change_pct": change_pct,
            "day_change_pct": day_change_pct,
            "prior_close": prior_close,
            "reference_price": reference_price,
            "price": price,
            "ts": now,
            "confirmed_direction": current_confirmed,
            "observation_only": True,
        }
        message = (
            f"{icon} [USA {alert_title}]\n"
            f"• {ticker} 현재가: {price:,.4f}\n"
            f"• 60초 방향: {short_display} / 변화율: {change_pct:+.3f}%\n"
            f"• 당일 방향: {day_display}\n"
            f"• 전일 종가: {prior_close_text}\n"
            f"• 완료봉 확정 추세: {current_display}\n"
            f"• 해석: {interpretation}\n"
            "• 추세 전환 판단: 60초 움직임만으로 방향을 바꾸지 않으며, 완료봉 확정 추세의 반대 방향 확인 필요\n"
            f"• 감지 시각: {detected_at} KST\n"
            "• 관찰 전용: 이 알림만으로 자동매수·매도하지 않음"
        )
        log_to_file(message.replace("\\n", " | "))
        try:
            send_telegram_message(message)
        except Exception as notify_error:
            log_to_file(f"⚠️ [USA EARLY WARNING] Telegram 실패: {notify_error}")
        return dict(LIVE_CONFIG["USA_EARLY_WARNING_LAST"])
    except Exception as exc:
        log_event_keepalive(
            "USA_EARLY_WARNING_ERROR",
            f"⚠️ [USA EARLY WARNING] {type(exc).__name__}: {exc}",
            interval_sec=120,
        )
        return None


def update_rapid_move_guard(mode, source_df=None):
    """Pause new automatic BUYs after a sharp completed-bar move; never block exits/stops."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return {"active": False}
    states = LIVE_CONFIG.setdefault("_RAPID_MOVE_GUARD_STATE", {})
    st = states.setdefault(mode, {
        "active": False, "until": 0.0, "bar": "", "stable": 0, "reason": "", "alert": 0.0,
        "direction": "NEUTRAL", "direction_icon": "🟡", "direction_label": "방향 판정 보류", "direction_basis": "",
    })
    now = time.time()
    if not LIVE_CONFIG.get("RAPID_MOVE_GUARD_ENABLED", True):
        st.update({"active": False, "until": 0.0, "stable": 0, "reason": ""})
        return dict(st)
    if source_df is None or getattr(source_df, "empty", True):
        return dict(st)
    try:
        raw = source_df.copy()
        def nums(names):
            for name in names:
                if name in raw.columns:
                    v = pd.to_numeric(raw[name].astype(str).str.replace(",", "", regex=False), errors="coerce")
                    if v.notna().any():
                        return v.reset_index(drop=True)
            return pd.Series([float("nan")] * len(raw))
        c = nums(["stck_prpr", "close", "Close", "last"])
        h = nums(["stck_hgpr", "high", "High"])
        l = nums(["stck_lwpr", "low", "Low"])
        h = h.fillna(c); l = l.fillna(c)
        source_tz = ZoneInfo("America/New_York" if mode == "USA" else "Asia/Seoul")
        now_min = _as_kst_datetime().replace(second=0, microsecond=0, tzinfo=None)
        stamps = []
        for i in range(len(raw)):
            row = raw.iloc[i]; stamp = pd.NaT
            digits = re.sub(r"\D", "", str(row.get("minute_key", "") or ""))
            if len(digits) >= 12:
                stamp = pd.to_datetime(digits[:12], format="%Y%m%d%H%M", errors="coerce")
            if pd.isna(stamp):
                d = re.sub(r"\D", "", str(row.get("stck_bsop_date", "") or ""))[:8]
                t = re.sub(r"\D", "", str(row.get("stck_cntg_hour", "") or ""))
                if len(d) == 8 and t:
                    if len(t) <= 4:
                        stamp = pd.to_datetime(d + t.zfill(4), format="%Y%m%d%H%M", errors="coerce")
                    else:
                        stamp = pd.to_datetime(d + t.zfill(6)[-6:], format="%Y%m%d%H%M%S", errors="coerce")
            if pd.isna(stamp):
                for col in ("datetime", "timestamp", "time"):
                    v = row.get(col)
                    if v is not None and not isinstance(v, (int, float)):
                        stamp = pd.to_datetime(v, errors="coerce")
                        if pd.notna(stamp):
                            # Normalize the source timestamp to KST after parsing.
                            break
            if pd.isna(stamp) and isinstance(source_df.index[i], (datetime, pd.Timestamp)):
                stamp = pd.to_datetime(source_df.index[i], errors="coerce")
                # Normalize the source timestamp to KST after parsing.
            if pd.notna(stamp):
                stamp = pd.Timestamp(stamp)
                if stamp.tzinfo is None:
                    stamp = stamp.tz_localize(
                        source_tz, ambiguous="NaT", nonexistent="shift_forward"
                    )
                if pd.notna(stamp) and stamp.tzinfo is not None:
                    stamp = stamp.tz_convert(ZoneInfo("Asia/Seoul")).tz_localize(None)
            stamps.append(stamp)
        w = pd.DataFrame({"ts": pd.to_datetime(stamps, errors="coerce"), "c": c, "h": h, "l": l})
        w = w.dropna(subset=["ts", "c", "h", "l"])
        if not w.empty:
            w["ts"] = w["ts"].dt.floor("min")
            w = w[w["ts"] < now_min].sort_values("ts").drop_duplicates("ts", keep="last").reset_index(drop=True)
        if len(w) < 6:
            return dict(st)
        key = w["ts"].iloc[-1].strftime("%Y%m%d%H%M")
        closes = w["c"].astype(float).reset_index(drop=True)
        prev, cur, c3, c5 = map(float, (closes.iloc[-2], closes.iloc[-1], closes.iloc[-4], closes.iloc[-6]))
        if min(prev, cur, c3, c5) <= 0:
            return dict(st)
        m1 = (cur / prev - 1) * 100
        m3 = (cur / c3 - 1) * 100
        m5 = (cur / c5 - 1) * 100
        rng = max(0.0, (float(w["h"].iloc[-1]) - float(w["l"].iloc[-1])) / prev * 100)
        suf = "USA" if mode == "USA" else "KOR"
        dflt = (1.50, 2.50, 3.50, 2.00) if mode == "USA" else (0.60, 1.00, 1.50, 0.90)
        t1, t3, t5, tr = [
            max(0.01, float(LIVE_CONFIG.get(f"RAPID_MOVE_GUARD_{k}_PCT_{suf}", d) or d))
            for k, d in zip(("1M", "3M", "5M", "RANGE"), dflt)
        ]
        ratios = [("1분 변화", abs(m1) / t1, abs(m1), t1), ("3분 변화", abs(m3) / t3, abs(m3), t3),
                  ("5분 변화", abs(m5) / t5, abs(m5), t5), ("1분 고저폭", rng / tr, rng, tr)]
        worst = max(ratios, key=lambda x: x[1])
        shock = worst[1] >= 1
        reason = f"{worst[0]} {worst[2]:.2f}% (기준 {worst[3]:.2f}%)" if shock else ""
        direction_info = classify_rapid_move_direction(worst[0], m1, m3, m5) if shock else None
        prior_active = bool(st.get("active"))
        if key != st.get("bar", ""):
            st["bar"] = key
            if shock:
                pause = max(30.0, float(LIVE_CONFIG.get("RAPID_MOVE_GUARD_PAUSE_SEC", 180.0) or 180.0))
                prior_direction = str(st.get("direction") or "NEUTRAL").upper()
                direction_changed = prior_direction != direction_info["direction"]
                st.update({
                    "active": True,
                    "until": max(float(st.get("until", 0) or 0), now + pause),
                    "stable": 0,
                    "reason": reason,
                    "direction": direction_info["direction"],
                    "direction_icon": direction_info["icon"],
                    "direction_label": direction_info["label"],
                    "direction_basis": direction_info["basis"],
                    "direction_move_pct": direction_info["move_pct"],
                })
                _direction_value = direction_info.get("move_pct")
                _direction_detail = (
                    f"{_direction_value:+.2f}% / {direction_info['basis']}"
                    if _direction_value is not None else direction_info["basis"]
                )
                if not prior_active or direction_changed or now - float(st.get("alert", 0) or 0) >= pause:
                    st["alert"] = now
                    log_to_file(
                        f"🚨 [RAPID MOVE GUARD] {mode} ON | "
                        f"{direction_info['icon']} {direction_info['label']} ({_direction_detail}) | "
                        f"{reason} | 1m={m1:+.2f}% 3m={m3:+.2f}% 5m={m5:+.2f}% range={rng:.2f}%"
                    )
                    try:
                        send_telegram_message(
                            f"{direction_info['icon']} [RAPID MOVE GUARD] {mode}\n"
                            f"• 급변동 방향: {direction_info['icon']} {direction_info['label']} ({_direction_detail})\n"
                            f"• 1분 {m1:+.2f}% / 3분 {m3:+.2f}% / 5분 {m5:+.2f}%\n"
                            f"• 최근 1분 고저폭: {rng:.2f}% | 감지 기준: {reason}\n"
                            f"• 신규 자동매수 최소 {pause:.0f}초 차단, 이후 완료봉 안정 확인\n"
                            "• 기존 보유·청산·하드/소프트스탑 감시는 계속합니다.\n"
                            "• 방향 표시는 급변동 방향이며 BOS 최종 방향 신호와는 별개입니다."
                        )
                    except Exception as e:
                        log_to_file(f"⚠️ [RAPID MOVE GUARD] Telegram 실패: {e}")
            elif st.get("active"):
                calm = abs(m1) < t1 * 0.5 and rng < tr * 0.6 and abs(m3) < t3 and abs(m5) < t5
                st["stable"] = int(st.get("stable", 0) or 0) + 1 if calm else 0
        required = max(1, int(LIVE_CONFIG.get("RAPID_MOVE_GUARD_STABLE_BARS", 2) or 2))
        if st.get("active") and now >= float(st.get("until", 0) or 0) and int(st.get("stable", 0) or 0) >= required:
            st.update({"active": False, "until": 0.0, "stable": 0, "reason": ""})
            try:
                send_telegram_message(
                    f"✅ [RAPID MOVE GUARD] {mode} 정상화\n"
                    f"• 최소 차단시간 경과 + 완료봉 {required}개 안정 확인 → 신규 자동매수 차단 해제\n"
                    "• 기존 추세·주문 필터는 그대로 적용됩니다."
                )
            except Exception as e:
                log_to_file(f"⚠️ [RAPID MOVE GUARD] 복구 알림 실패: {e}")
            log_to_file(f"✅ [RAPID MOVE GUARD] {mode} OFF | stable_bars={required}")
        states[mode] = st
        return {**st, "move_1m_pct": m1, "move_3m_pct": m3, "move_5m_pct": m5, "candle_range_pct": rng}
    except Exception as exc:
        log_event_keepalive(f"RAPID_MOVE_GUARD_ERROR_{mode}", f"⚠️ [RAPID MOVE GUARD] {mode} 계산 실패: {type(exc).__name__}: {exc}", interval_sec=120)
        return dict(st)




def _extract_order_number(response_json):
    output=response_json.get("output") or response_json.get("output1") or {}
    if isinstance(output,list): output=output[0] if output else {}
    if not isinstance(output,dict): return "", ""
    order_no=str(output.get("ODNO") or output.get("odno") or output.get("order_no") or output.get("ORD_NO") or "").strip()
    order_org=str(output.get("KRX_FWDG_ORD_ORGNO") or output.get("ord_orgno") or output.get("ORD_ORGNO") or "").strip()
    return order_no, order_org


def _num_from_row(row, exact=(), tokens=()):
    if not isinstance(row,dict): return None
    data={str(k).lower():v for k,v in row.items()}
    for k in exact:
        if k.lower() in data:
            try:
                v=float(str(data[k.lower()]).replace(",","").strip())
                if np.isfinite(v): return v
            except Exception: pass
    for k,v0 in data.items():
        if all(t.lower() in k for t in tokens):
            try:
                v=float(str(v0).replace(",","").strip())
                if np.isfinite(v): return v
            except Exception: pass
    return None


def _query_order_fill(ticker, side, mode, order_no, requested_qty):
    """KIS 주문체결조회에서 실제 체결수량/가격을 조회한다."""
    ticker=str(ticker or "").upper().strip(); side=str(side or "").upper().strip(); mode=str(mode or "").upper().strip()
    order_no=str(order_no or "").strip(); requested_qty=float(requested_qty or 0)
    if not order_no or mode not in ("KOR","USA"): return {"status":"UNKNOWN","filled_qty":0.0,"avg_fill_price":0.0}
    if mode=="KOR":
        url=f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-daily-ccld"
        is_mock="openapivts" in CONFIG.get("URL_BASE","")
        tr_ids=["VTTC0081R","VTTC8001R"] if is_mock else ["TTTC0081R","TTTC8001R"]
        today=datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d")
    else:
        url=f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-ccnl"
        is_mock="openapivts" in CONFIG.get("URL_BASE","")
        tr_ids=["VTTS3035R"] if is_mock else ["TTTS3035R"]
        today=_as_kst_datetime().astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d")
    for tr_id in tr_ids:
        try:
            if mode=="KOR":
                params={"CANO":CONFIG.get("CANO"),"ACNT_PRDT_CD":CONFIG.get("ACNT_CD","01"),"INQR_STRT_DT":today,"INQR_END_DT":today,"SLL_BUY_DVSN_CD":"01" if side=="SELL" else "02","INQR_DVSN":"00","PDNO":ticker,"CCLD_DVSN":"00","ORD_GNO_BRNO":"","ODNO":order_no,"INQR_DVSN_3":"00","INQR_DVSN_1":"","INQR_DVSN_2":"","CTX_AREA_FK100":"","CTX_AREA_NK100":""}
            else:
                exchange=_usa_exchange_for_ticker(ticker)
                params={"CANO":CONFIG.get("CANO"),"ACNT_PRDT_CD":CONFIG.get("ACNT_CD","01"),"PDNO":ticker,"ORD_STRT_DT":today,"ORD_END_DT":today,"SLL_BUY_DVSN":"01" if side=="SELL" else "02","CCLD_NCCS_DVSN":"00","OVRS_EXCG_CD":exchange,"SORT_SQN":"DS","ORD_DT":"","ORD_GNO_BRNO":"","ODNO":order_no,"CTX_AREA_NK200":"","CTX_AREA_FK200":""}
            res=kis_request("GET",url,headers=build_headers(tr_id),params=params,timeout=7).json()
            if res.get("rt_cd")!="0": continue
            output=res.get("output1") if res.get("output1") is not None else res.get("output")
            rows=output if isinstance(output,list) else ([output] if isinstance(output,dict) else [])
            matched=[]
            for row in rows:
                if not isinstance(row,dict): continue
                ro=str(row.get("odno") or row.get("ODNO") or row.get("order_no") or "").strip()
                rt=str(row.get("pdno") or row.get("PDNO") or row.get("ovrs_pdno") or "").strip().upper()
                if ro and ro!=order_no: continue
                if rt and rt!=ticker: continue
                matched.append(row)
            if not matched: continue
            filled=0.0; value=0.0; price_found=False
            for row in matched:
                if mode=="KOR":
                    fq=_num_from_row(row,("tot_ccld_qty","tot_ccld_qty1","ccld_qty","cntg_qty","exec_qty"),("ccld","qty"))
                    fp=_num_from_row(row,("avg_prvs","avg_ccld_unpr","ccld_unpr","exec_price","fill_price"),("ccld","unpr"))
                else:
                    fq=_num_from_row(row,("ft_ccld_qty","ovrs_ccld_qty","ccld_qty","exec_qty","filled_qty"),("ccld","qty"))
                    fp=_num_from_row(row,("ft_ccld_unpr3","ft_ccld_unpr","ovrs_ccld_unpr","ccld_unpr","exec_price","fill_price"),("ccld","unpr"))
                if fq is None: continue
                fq=max(0.0,float(fq)); filled+=fq
                if fp is not None and fp>0: value+=fq*float(fp); price_found=True
            avg=(value/filled) if price_found and filled>0 else 0.0
            status="FILLED" if filled>=requested_qty and requested_qty>0 else ("PARTIAL" if filled>0 else "NO_FILL")
            return {"status":status,"filled_qty":filled,"avg_fill_price":avg,"order_no":order_no,"source":f"KIS_CCLD:{tr_id}"}
        except Exception as e:
            log_to_file(f"⚠️ [ORDER_VERIFY] {mode} {ticker} 체결조회 실패 ({tr_id}): {e}")
    return {"status":"UNKNOWN","filled_qty":0.0,"avg_fill_price":0.0,"order_no":order_no,"source":"UNVERIFIED"}


def verify_order_fill(ticker, side, mode, requested_qty, order_no="", pre_snapshot=None):
    """주문 후 실제 체결 확인. 주문체결조회 실패 시 잔고 변화로 재확인한다."""
    ticker=str(ticker or "").upper().strip(); side=str(side or "").upper().strip(); mode=str(mode or "").upper().strip()
    requested_qty=float(requested_qty or 0); pre_snapshot=pre_snapshot or _get_position_snapshot(mode,ticker)
    # SELL은 전환 매매에서 특히 중요하다. KIS 주문 접수 후 체결조회 반영이
    # 2~3초 늦어지는 경우를 고려해 동일 주문번호를 최대 6초까지 재확인한다.
    if side == "SELL":
        timeout=max(3.0,float(LIVE_CONFIG.get("ORDER_SELL_VERIFY_TIMEOUT_SEC",6.0) or 6.0))
    else:
        timeout=max(1.0,float(LIVE_CONFIG.get("ORDER_FILL_VERIFY_TIMEOUT_SEC",2.5) or 2.5))
    interval=max(0.3,float(LIVE_CONFIG.get("ORDER_FILL_VERIFY_INTERVAL_SEC",0.8) or 0.8))
    deadline=time.time()+timeout; last={"status":"UNKNOWN","filled_qty":0.0,"avg_fill_price":0.0,"order_no":order_no}
    while True:
        if order_no:
            q=_query_order_fill(ticker,side,mode,order_no,requested_qty)
            if q.get("status") in ("FILLED","PARTIAL"): return q
            if q.get("status")=="NO_FILL": last=q
        try:
            _,post_cash,post_holdings=account_balance(mode=mode,force=True)
            post_info=(post_holdings or {}).get(ticker) or {}
            post_qty=float(post_info.get("qty",0) or 0); post_avg=float(post_info.get("avg_price",0) or 0)
            pre_qty=float(pre_snapshot.get("qty",0) or 0); pre_avg=float(pre_snapshot.get("avg_price",0) or 0); pre_cash=float(pre_snapshot.get("cash",0) or 0)
            if side=="BUY":
                filled=max(0.0,post_qty-pre_qty); avg=0.0
                if filled>0 and post_avg>0: avg=((post_avg*post_qty-pre_avg*pre_qty)/filled) if pre_qty>0 and pre_avg>0 else post_avg
            else:
                filled=max(0.0,pre_qty-post_qty); avg=0.0
                cash_delta=float(post_cash or 0)-pre_cash
                if filled>0 and cash_delta>0: avg=cash_delta/filled
            if filled>=requested_qty and requested_qty>0: return {"status":"FILLED","filled_qty":filled,"avg_fill_price":avg,"order_no":order_no,"source":"BALANCE_DELTA"}
            if filled>0: last={"status":"PARTIAL","filled_qty":filled,"avg_fill_price":avg,"order_no":order_no,"source":"BALANCE_DELTA"}
        except Exception as e: log_to_file(f"⚠️ [ORDER_VERIFY] {mode} {ticker} 잔고 변화 확인 실패: {e}")
        if time.time()>=deadline: break
        time.sleep(interval)
    if last.get("status")=="PARTIAL": return last
    return {"status":"PENDING","filled_qty":0.0,"avg_fill_price":0.0,"order_no":order_no,"source":last.get("source","UNVERIFIED")}


def _cancel_passive_entry_order(ticker, mode, order_no, order_orgno=""):
    """USA 자동 신규매수의 미체결/잔량 지정가를 취소한다."""
    ticker = str(ticker or "").upper().strip()
    mode = str(mode or "").upper().strip()
    order_no = str(order_no or "").strip()
    if mode != "USA" or not ticker or not order_no:
        return False
    try:
        _cancel_session = get_usa_session()
        _cancel_daytime = _cancel_session == "DAY"
        _cancel_mock = "openapivts" in str(CONFIG.get("URL_BASE", "")).lower()
        if _cancel_daytime and _cancel_mock:
            log_to_file(
                f"🛑 [USA DAY CANCEL] 모의 URL에서는 주간정정취소 TR ID가 확인되지 않아 취소 요청 차단 "
                f"| ticker={ticker} | ODNO={order_no}"
            )
            return False
        if _cancel_daytime:
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/daytime-order-rvsecncl"
            tr_id = "TTTS6038U"
        else:
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/order-rvsecncl"
            tr_id = "TTTT1004U"
        exchange = "AMEX" if ticker in (USA_LEV, USA_INV) else "NASD"
        data = {
            "CANO": CONFIG.get("CANO"),
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "OVRS_EXCG_CD": exchange,
            "PDNO": ticker,
            "ORGN_ODNO": order_no,
            "RVSE_CNCL_DVSN_CD": "02",
            "ORD_QTY": "0",
            "OVRS_ORD_UNPR": "0",
            "ORD_SVR_DVSN_CD": "0",
        }
        res = kis_request("POST", url, headers=build_headers(tr_id), json=data, timeout=10).json()
        if str(res.get("rt_cd")) == "0":
            log_to_file(
                f"🧹 [SLIPPAGE GUARD] USA {ticker} 지정가 잔량 취소 접수 "
                f"| ODNO={order_no}"
            )
            return True
        log_to_file(
            f"⚠️ [SLIPPAGE GUARD] USA {ticker} 지정가 취소 실패 "
            f"| ODNO={order_no} | {res.get('msg1') or res.get('msg_cd') or 'unknown'}"
        )
        return False
    except Exception as e:
        log_to_file(
            f"⚠️ [SLIPPAGE GUARD] USA {ticker} 지정가 취소 예외 "
            f"| ODNO={order_no} | {type(e).__name__}: {e}"
        )
        return False




def get_current_order_result():
    """Return only this thread's order result; never borrow another market's last order."""
    local_result = getattr(ORDER_RESULT_LOCAL, "last_result", None)
    if isinstance(local_result, dict):
        return dict(local_result)
    # Some accounting helpers run inside _execute_order_impl before the wrapper
    # has captured its thread-local result. Shared state is safe only in that
    # serialized transaction window.
    if bool(getattr(ORDER_RESULT_LOCAL, "transaction_active", False)):
        current = LIVE_CONFIG.get("LAST_ORDER_RESULT") or {}
        return dict(current) if isinstance(current, dict) else {}
    return {}




def _close_manual_positions_at_market_close(mode, close_reason=""):
    """Close /b-managed positions at final close, independently of /auto.

    KOR: 15:20~15:30 KST close window.
    USA: final AFTER close only (KST 06:50~07:00); DAY is an intermediate boundary.
    """
    mode = str(mode or "").upper().strip()
    close_reason = str(close_reason or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return True
    if mode == "USA" and close_reason != "USA_AFTER":
        return True

    state = _manual_position_get_state()
    positions = state.setdefault("positions", {})
    tracked = [
        (str(ticker).upper().strip(), position)
        for ticker, position in list(positions.items())
        if isinstance(position, dict)
        and str(position.get("mode") or "").upper().strip() == mode
    ]
    if not tracked:
        return True

    try:
        account_balance(mode=mode, force=True)
    except Exception as exc:
        log_event_keepalive(
            f"MANUAL_EOD_BALANCE_ERROR_{mode}",
            f"⚠️ [MANUAL EOD] {mode} 잔고 조회 실패: {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
        return False

    cache = BALANCE_CACHE.get(mode, {}) or {}
    cache_ts = float(cache.get("timestamp", 0) or 0)
    cache_age = time.time() - cache_ts if cache_ts > 0 else float("inf")
    if cache_ts <= 0 or cache_age > 45.0:
        log_event_keepalive(
            f"MANUAL_EOD_BALANCE_STALE_{mode}",
            f"🟡 [MANUAL EOD] {mode} 최신 잔고 미확인 — 매도 보류 (age={cache_age:.1f}s)",
            interval_sec=60,
        )
        return False

    holdings = {
        str(key).upper().strip(): value
        for key, value in (cache.get("holdings") or {}).items()
        if isinstance(value, dict)
    }
    failed = []

    for ticker, position in tracked:
        info = holdings.get(ticker) or {}
        try:
            actual_qty = max(0.0, float(info.get("qty", 0) or 0))
        except (TypeError, ValueError, OverflowError):
            failed.append(ticker)
            continue

        if actual_qty <= 0:
            _manual_position_remove(state, ticker)
            continue

        pending_side = str(position.get("pending_side") or "").upper().strip()
        if pending_side in ("SELL", "SELL_SUBMITTING", "SELL_UNCERTAIN"):
            order_no = str(position.get("pending_order_no") or "").strip()
            if order_no:
                fill = _query_order_fill(
                    ticker, "SELL", mode, order_no,
                    float(position.get("pending_requested_qty", actual_qty) or actual_qty),
                )
                position["last_order_status"] = str(fill.get("status") or "UNKNOWN")
                position["last_order_filled_qty"] = float(fill.get("filled_qty", 0) or 0)
                position["last_order_fill_price"] = float(fill.get("avg_fill_price", 0) or 0)
                _manual_position_save_state(state)
            log_event_keepalive(
                f"MANUAL_EOD_SELL_PENDING_{ticker}",
                f"🟡 [MANUAL EOD] {ticker} 기존 매도 주문 확인 중 — 중복 매도 방지",
                interval_sec=60,
            )
            continue

        if pending_side == "BUY":
            failed.append(ticker)
            log_event_keepalive(
                f"MANUAL_EOD_BUY_PENDING_{ticker}",
                f"⚠️ [MANUAL EOD] {ticker} 매수 체결 확인 중 — 매도 보류",
                interval_sec=60,
            )
            continue

        now_ts = time.time()
        if now_ts - float(position.get("last_attempt_ts", 0) or 0) < 30.0:
            failed.append(ticker)
            continue

        sell_qty = int(actual_qty)
        if sell_qty <= 0:
            failed.append(ticker)
            continue

        if mode == "USA":
            bid, ask = fetch_usa_bid_ask(ticker)
            fallback_price = float(info.get("current_price", 0) or 0)
            order_price = float(bid or fallback_price or 0)
            if order_price <= 0 or (ask > 0 and bid > ask):
                failed.append(ticker)
                log_event_keepalive(
                    f"MANUAL_EOD_QUOTE_WAIT_{ticker}",
                    f"⚠️ [MANUAL EOD] {ticker} 매도호가 미확인 — 재시도",
                    interval_sec=30,
                )
                continue
            order_price = round(order_price, 2)
        else:
            order_price = None

        position.update({
            "pending_side": "SELL_SUBMITTING",
            "pending_reason": "MARKET_CLOSE",
            "pending_since_ts": now_ts,
            "pending_before_qty": actual_qty,
            "pending_requested_qty": sell_qty,
            "last_attempt_ts": now_ts,
        })
        _manual_position_save_state(state)

        try:
            order_ok = execute_order(
                ticker, "SELL", sell_qty,
                order_price=order_price,
                is_manual=True,
                mode=mode,
                is_market_close=True,
                single_attempt=True,
            )
            order_result = dict(get_current_order_result())
            order_no = str(order_result.get("order_no") or "").strip()
            order_status = str(order_result.get("status") or "UNKNOWN").upper()
            rejected = order_status in (
                "REJECTED", "FAILED", "NOT_SENT", "BLOCKED", "CANCELLED", "CANCELED"
            )
            accepted = bool(order_ok) or bool(order_no) or (
                not rejected and order_status in (
                    "PENDING", "PARTIAL", "FILLED", "SUBMITTED",
                    "SUBMISSION_UNKNOWN", "UNKNOWN",
                )
            )
            if accepted:
                position.update({
                    "pending_side": "SELL" if order_no else "SELL_UNCERTAIN",
                    "pending_order_no": order_no,
                    "pending_reason": "MARKET_CLOSE",
                    "last_order_status": order_status,
                    "last_order_ok": bool(order_ok),
                    "last_order_filled_qty": float(order_result.get("filled_qty", 0) or 0),
                    "last_order_fill_price": float(order_result.get("avg_fill_price", 0) or 0),
                })
                _manual_position_save_state(state)
                send_telegram_message(
                    f"🌙 [MANUAL MARKET CLOSE] {ticker} 장마감 전량 매도 제출\n"
                    f"• 시장: {mode} | 요청: {sell_qty}주\n"
                    f"• 상태: {order_status} | 주문번호: {order_no or '확인 대기'}\n"
                    "• /auto OFF와 무관하게 처리하며 중복 매도하지 않습니다.",
                    apply_direction_light=False,
                )
            else:
                position.update({
                    "pending_side": "",
                    "pending_reason": "",
                    "pending_order_no": "",
                    "last_order_status": order_status,
                    "last_attempt_ts": now_ts,
                })
                _manual_position_save_state(state)
                failed.append(ticker)
        except Exception as exc:
            position.update({
                "pending_side": "SELL_UNCERTAIN",
                "pending_reason": "MARKET_CLOSE",
                "last_order_status": "EXCEPTION",
                "last_error": f"{type(exc).__name__}: {exc}",
            })
            _manual_position_save_state(state)
            failed.append(ticker)
            log_to_file(
                f"🛑 [MANUAL EOD] {ticker} 매도 결과 불확실 — 중복 주문 차단: "
                f"{type(exc).__name__}: {exc}"
            )

    return not failed


def close_all_positions_at_market_close(close_reason=""):
    """장마감 강제 청산

    핵심 보호:
    1) 국내/미국 모두 실제 주문 전송 성공을 1차 성공으로 인정한다.
    2) 주문 직후 잔고가 아직 반영되지 않았다고 같은 수량을 재매도하지 않는다.
    3) 잔고 확인은 주문 후 충분히 기다린 뒤, 제한된 횟수로만 수행한다.
    4) 이미 매도 성공한 종목은 당일 장마감 청산 완료 후보로 기록한다.
    """
    global BALANCE_REFRESH_REQUESTED

    with STATE_LOCK:
        if not IS_ENGINE_RUNNING:
            log_to_file(
                "🛑 [MARKET_CLOSE_CANCEL] 엔진이 중지 상태이므로 장마감 강제 청산을 취소합니다."
            )
            return False

    # ★ 동일 장마감 루틴의 중복 실행 방지
    # check_market_time()은 짧은 주기로 반복 호출되므로, 장마감 함수 자체가
    # 완료 상태를 기억하지 않으면 /auto off(관망) 모드에서 동일 메시지/처리가 반복된다.
    if bool(LIVE_CONFIG.get("MARKET_CLOSE_DONE", False)):
        return True

    # 다른 스레드가 이미 장마감 처리를 수행 중이면 재진입하지 않는다.
    if bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)):
        log_to_file("ℹ️ [MARKET_CLOSE] 장마감 처리 이미 진행 중 → 중복 호출 무시")
        return True

    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    # 장마감 처리 중임을 다른 스레드에 명시한다.
    LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = True
    LIVE_CONFIG["MARKET_CLOSE_TS"] = time.time()

    _manual_eod_ok = _close_manual_positions_at_market_close(mode, close_reason)
    if not _manual_eod_ok:
        LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
        LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
        log_event_keepalive(
            f"MANUAL_EOD_RETRY_{mode}",
            f"⚠️ [MANUAL EOD] {mode} 수동 포지션 장마감 매도 미완료 — 잔고/주문상태 확인 후 재시도",
            interval_sec=30,
        )
        return False

    if is_observation_mode():
        obs_close_msg = (
            f"👁️ [OBSERVATION_MODE] 관망 모드 — 장마감 강제 청산({mode}) 가상 완료 처리"
        )
        # Keep the observation-mode lifecycle notice separate from the virtual P&L report.
        _obs_virtual_daily_summary = ""
        if mode == "KOR":
            try:
                _obs_virtual_daily_summary = format_kor_observation_virtual_daily_summary(
                    close_open_position=True
                ) or ""
            except Exception as _kor_virtual_close_error:
                log_to_file(
                    f"⚠️ [KOR OBS VIRTUAL] 장마감 집계 실패: "
                    f"{type(_kor_virtual_close_error).__name__}: {_kor_virtual_close_error}"
                )
                _obs_virtual_daily_summary = (
                    "📊 [당일 가상매매 집계] KOR\n⚠️ 집계 실패 — 로그를 확인해 주세요."
                )
        elif mode == "USA" and str(close_reason or "").upper() == "USA_AFTER":
            try:
                _obs_virtual_daily_summary = format_usa_observation_virtual_daily_summary(
                    close_open_position=True
                ) or ""
            except Exception as _usa_virtual_close_error:
                log_to_file(
                    f"⚠️ [USA OBS VIRTUAL] AFTER 장마감 집계 실패: "
                    f"{type(_usa_virtual_close_error).__name__}: {_usa_virtual_close_error}"
                )
                _obs_virtual_daily_summary = (
                    "📊 [당일 가상매매 집계] USA\n⚠️ 집계 실패 — 로그를 확인해 주세요."
                )
        log_to_all(COL_SUMM, obs_close_msg)
        # /auto off(관망) 상태와 관계없이 장마감 알림은 반드시 Telegram으로 전송
        send_telegram_message(obs_close_msg)
        if _obs_virtual_daily_summary:
            log_to_all(COL_SUMM, _obs_virtual_daily_summary)
            send_telegram_message(_obs_virtual_daily_summary)
        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
        LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
        # ★ 핵심: /auto off(관망)에서도 장마감 처리를 1회만 수행
        LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
        LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = True
        LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
        if mode == "USA" and str(close_reason or "").upper() == "USA_AFTER":
            LIVE_CONFIG["_USA_AFTER_LIQUIDATION_DONE_DATE"] = _as_kst_datetime().astimezone(
                ZoneInfo("America/New_York")
            ).strftime("%Y%m%d")
            log_to_file("🇺🇸 [USA AFTER LIQUIDATION] 관망 모드 청산 처리 완료 — 07:00 일일 초기화 가능")
        return True

    target_lev = str(USA_LEV if mode == "USA" else KOR_LEV).strip().upper()
    target_inv = str(USA_INV if mode == "USA" else KOR_INV).strip().upper()

    log_to_all(
        COL_SUMM,
        f"🚨 [MARKET_CLOSE] 장마감 강제 청산 프로세스 개시 ({mode})",
    )

    targets = (target_lev, target_inv)
    _manual_state_close = _manual_position_get_state()
    _manual_tickers_close = {
        str(key).upper().strip()
        for key in (_manual_state_close.get("positions") or {})
    }
    _managed_close_tickers = _manual_tickers_close
    if _managed_close_tickers:
        targets = tuple(t for t in targets if t not in _managed_close_tickers)
        log_to_file(
            "🛡️ [MARKET_CLOSE] /b 수동 등록 포지션은 별도 감시 중이므로 일괄청산에서 제외 "
            f"| manual={sorted(_manual_tickers_close)}"
        )
    order_success = set()

    try:
        # -------------------------------------------------------------
        # 1. 최초 잔고를 한 번만 읽는다.
        #    잔고 응답이 오래된 캐시이면 "보유 없음"으로 오판하지 않는다.
        # -------------------------------------------------------------
        _, _, holdings = account_balance(mode=mode, force=True)
        balance_snapshot = BALANCE_CACHE.get(mode, {}) or {}
        balance_ts = float(balance_snapshot.get("timestamp", 0) or 0)
        balance_age = time.time() - balance_ts if balance_ts > 0 else float("inf")
        if balance_age > 45.0:
            log_event_keepalive(
                f"MARKET_CLOSE_BALANCE_STALE_{mode}",
                f"⚠️ [MARKET_CLOSE] {mode} 잔고 최신 확인 실패(age={balance_age:.1f}s) "
                "| 보유 여부를 확인할 수 없어 청산 완료로 처리하지 않음",
                interval_sec=30,
            )
            return False

        norm_holdings = {
            str(k).strip().upper(): v
            for k, v in (holdings or {}).items()
        }
        initial_target_positions = {}
        for ticker in targets:
            info = norm_holdings.get(ticker, {}) or {}
            qty = float(info.get("qty", 0) or 0)
            if mode == "KOR":
                qty = int(qty)
            if qty > 0:
                initial_target_positions[ticker] = qty

        if not initial_target_positions:
            no_position_msg = (
                f"✅ [MARKET_CLOSE] {mode} 청산 대상 없음 — "
                f"{target_lev}/{target_inv} 미보유, 당일 청산 처리 완료"
            )
            log_to_all(COL_SUMM, no_position_msg)
            send_telegram_message(no_position_msg)
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
            LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = True
            return True

        for ticker in targets:
            info = norm_holdings.get(ticker, {}) or {}
            qty = float(info.get("qty", 0) or 0)
            if mode == "KOR":
                qty = int(qty)
            if qty <= 0:
                continue

            log_to_file(
                f"⏳ [MARKET_CLOSE] {ticker} {qty}주 청산 주문 전송"
            )

            order_price = (
                float(info.get("current_price", 0) or 0)
                if mode == "USA"
                else None
            )

            # ★ 주문 자체의 성공 여부를 우선 기록한다.
            ok = execute_order(
                ticker,
                "SELL",
                qty,
                order_price=order_price,
                is_manual=False,
                mode=mode,
                is_market_close=True,
            )

            if ok:
                order_success.add(ticker)
                log_to_file(
                    f"✅ [MARKET_CLOSE_ORDER_OK] {ticker} {qty}주 매도 주문 성공"
                    " → 잔고 반영 대기, 중복 매도 금지"
                )
            else:
                log_to_file(
                    f"❌ [MARKET_CLOSE_ORDER_FAIL] {ticker} {qty}주 매도 주문 자체 실패"
                )

        BALANCE_REFRESH_REQUESTED = True

        # -------------------------------------------------------------
        # 2. 국내장은 15:20~15:30 동시호가 구간이다.
        #    이 구간에는 체결/잔고가 즉시 확정되지 않을 수 있으므로
        #    ★ 잔고 재조회도 하지 않고 ★ 재매도도 하지 않는다.
        # -------------------------------------------------------------
        if mode == "KOR":
            from datetime import datetime
            from zoneinfo import ZoneInfo

            close_deadline = datetime.now(ZoneInfo("Asia/Seoul")).replace(
                hour=15, minute=30, second=0, microsecond=0
            )

            while True:
                now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
                remain = (close_deadline - now_kst).total_seconds()
                if remain <= 0:
                    break

                wait_sec = min(10.0, max(1.0, remain))
                log_to_file(
                    f"⏳ [MARKET_CLOSE_WAIT] 국내 동시호가 대기 "
                    f"→ 15:30까지 {remain:.0f}초 | 재매도 금지"
                )
                time.sleep(wait_sec)

            # 15:30 이후에 실제 체결 결과/잔고를 처음 확인한다.
            time.sleep(2.0)

        # -------------------------------------------------------------
        # 3. 15:30 이후 잔고 확인.
        #    확인만 하고 자동 재매도하지 않는다.
        # -------------------------------------------------------------
        _, _, verify_holdings = account_balance(mode=mode, force=True)
        verify_norm = {
            str(k).strip().upper(): v
            for k, v in (verify_holdings or {}).items()
        }

        remaining = {}
        for ticker in targets:
            info = verify_norm.get(ticker, {}) or {}
            qty = float(info.get("qty", 0) or 0)
            if mode == "KOR":
                qty = int(qty)
            if qty > 0:
                remaining[ticker] = qty

        # 주문 성공 종목이 잔고에 남아 있으면 '미체결/잔고 반영 확인 필요'로 기록.
        # ★ 절대로 여기서 같은 수량을 재매도하지 않는다.
        pending_after_close = {
            t: q for t, q in remaining.items() if t in order_success
        }
        order_failed_remaining = {
            t: q for t, q in remaining.items() if t not in order_success
        }

        # -------------------------------------------------------------
        # 4. 최종 판정
        # -------------------------------------------------------------
        if order_success and not order_failed_remaining:
            if pending_after_close:
                log_to_all(
                    COL_SUMM,
                    "⚠️ [MARKET_CLOSE_PENDING] 15:30 이후에도 잔고가 남아 있습니다: "
                    f"{list(pending_after_close.items())} → 자동 재매도하지 않음",
                )
            else:
                result_msg = "✅ [MARKET_CLOSE] 장마감 전량 청산 결과 확인 완료!"
                log_to_all(COL_SUMM, result_msg)
                send_telegram_message(result_msg)

            if not pending_after_close:
                LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
                LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
                return True

            LIVE_CONFIG["CURRENT_POSITION"] = (
                "BULLISH"
                if any((t in (USA_LEV,KOR_LEV)) and q>0 for t,q in pending_after_close.items())
                else "BEARISH"
            )
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
            return False

        if order_failed_remaining:
            result_msg = (
                "❌ [MARKET_CLOSE_FAIL] 주문 자체가 실패한 종목이 남아 있습니다: "
                f"{list(order_failed_remaining.items())}"
            )
            log_to_all(COL_SUMM, result_msg)
            send_telegram_message(result_msg)
        else:
            result_msg = "❌ [MARKET_CLOSE_FAIL] 장마감 청산 주문 자체가 실패했습니다."
            log_to_all(COL_SUMM, result_msg)
            send_telegram_message(result_msg)
        # ★ 이번 장마감 사이클은 종료. 같은 세션에서 자동 재호출하지 않는다.
        LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
        return False

    finally:
        LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
        if mode == "USA" and str(close_reason or "").upper() == "USA_AFTER":
            LIVE_CONFIG["_USA_AFTER_LIQUIDATION_DONE_DATE"] = _as_kst_datetime().astimezone(
                ZoneInfo("America/New_York")
            ).strftime("%Y%m%d")
            log_to_file("🇺🇸 [USA AFTER LIQUIDATION] 전량 청산 처리 시도 완료 — 07:00 일일 초기화 가능")
        BALANCE_REFRESH_REQUESTED = True
def stop_loss_thread():
    """고정 비율 Hard Stop을 최후의 비상 안전장치로 감시하는 전담 스레드.

    세션 정책:
      - KOR 15:20 이후에는 국내 비상 손절 감시/잔고 조회를 중단한다.
      - USA DAY/PREMARKET/REGULAR/AFTER에서 비상 Hard Stop만 감시한다.
      - USA AFTER에서는 매 감시 주기마다 현재가를 새로 조회하고, 오래된 가격으로 손절 판단하지 않는다.
      - 장마감 청산 중(MARKET_CLOSE_IN_PROGRESS)에는 즉시 대기한다.
      - 고정 비율 보조 손절과 유예 타이머는 사용하지 않는다.
    """
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, BALANCE_REFRESH_REQUESTED, STOP_LOSS_COOLDOWN_DICT

    log_to_file("🛡️ [RISK GUARD] 비상 Hard Stop 보호장치 가동 시작 (15초 주기)")

    while True:
        try:
            with STATE_LOCK:
                is_running = IS_ENGINE_RUNNING

            # Daily shutdown blocks new entries, but emergency Hard Stop monitoring must
            # continue for existing holdings while the engine is running and AUTO is ON.
            # /auto off intentionally disables automatic stop orders as before.
            if not is_running:
                time.sleep(5)
                continue

            # 9.29.1: 당일 Equity 손실한도는 실제 자동매매 BUY 직전의
            # Risk Gate에서만 확인한다. 보유 평가액 변동을 15초마다 감시하지 않는다.
            if is_observation_mode():
                time.sleep(5)
                continue
            # ★ 장마감 강제 청산이 진행 중이면 손절/잔고 조회를 완전히 멈춘다.
            if bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)):
                time.sleep(5)
                continue

            arm_ts = float(LIVE_CONFIG.get("STOP_ARM_TS", 0) or 0)
            if arm_ts and time.time() < arm_ts:
                remain = int(arm_ts - time.time())
                last_arm_log = float(LIVE_CONFIG.get("_STOP_ARM_LOG_TS", 0) or 0)
                if time.time() - last_arm_log > 30:
                    LIVE_CONFIG["_STOP_ARM_LOG_TS"] = time.time()
                    log_to_file(f"🛡️ [STOP_ARM] 관망 해제 후 비상 Hard Stop 감시 유예 {remain}s")
                time.sleep(5)
                continue

            mode = str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper().strip()
            now = datetime.now(ZoneInfo("Asia/Seoul"))

            # ★ 한국장 15:20 이후에는 손절 스레드 자체를 정지.
            # 장마감 청산 함수가 담당한다. stale balance 재조회도 금지.
            if mode == "KOR":
                kst_hm = now.hour * 100 + now.minute
                if 1520 <= kst_hm < 1530:
                    time.sleep(10)
                    continue

            if mode == "AUTO":
                ny = now.astimezone(ZoneInfo("America/New_York"))
                kst_hm = now.strftime("%H%M")
                if "0900" <= kst_hm < "1520":
                    bal_mode = "KOR"
                else:
                    _auto_usa_session = get_usa_session(now)
                    if _auto_usa_session in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
                        bal_mode = "USA"
                    else:
                        time.sleep(10)
                        continue
            else:
                bal_mode = mode if mode in ("KOR", "USA") else CURRENT_MODE

            if bal_mode not in ("KOR", "USA"):
                time.sleep(10)
                continue

            # 10.21.15: 보유 포지션 손절 감시는 모든 자동거래 가능 USA 세션에서 수행한다.
            # CLOSED에서는 감시하지 않으며, AFTER에서는 매 회 현재가를 강제로 갱신한다.
            usa_session = ""
            if bal_mode == "USA":
                usa_session = get_usa_session()
                if usa_session not in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
                    time.sleep(10)
                    continue
            _stop_monitor_session = f"{bal_mode}:{usa_session or 'REGULAR'}"
            if LIVE_CONFIG.get("_STOP_LOSS_MONITOR_SESSION") != _stop_monitor_session:
                LIVE_CONFIG["_STOP_LOSS_MONITOR_SESSION"] = _stop_monitor_session
                log_to_file(
                    f"🛡️ [STOP_MONITOR_SESSION] 활성 | {_stop_monitor_session} | "
                    "비상 Hard Stop 감시 가능"
                )

            _, _, holdings = account_balance(mode=bal_mode, force=False)
            if not holdings:
                time.sleep(5)
                continue

            target_tickers = [str(t).strip().upper() for t in [CURRENT_LEV, CURRENT_INV] if t]
            _manual_guard_positions = _manual_position_get_state().get("positions") or {}
            _manual_guard_tickers = {str(k).upper().strip() for k in _manual_guard_positions}
            norm_holdings = {str(k).strip().upper(): v for k, v in holdings.items()}

            if bal_mode == "USA":
                hard_stop_pct = -abs(float(LIVE_CONFIG.get("HARD_STOP_PERCENT_USA", 3.00) or 3.00))
            else:
                hard_stop_pct = -abs(float(LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.50) or 1.50))
            # _execute_stop_loss_order의 기존 인자 호환을 위해 유지한다.
            max_daily_loss = 0
            cooldown_sec = float(LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 150.0))

            for ticker in target_tickers:
                if ticker in _manual_guard_tickers:
                    continue
                if ticker in RANGE_GUARD_PENDING_TICKERS:
                    continue
                if ticker not in norm_holdings:
                    continue

                # ★ 장마감 청산이 다른 스레드에서 시작된 순간 즉시 탈출.
                if bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)):
                    break

                fail_until = float(
                    (LIVE_CONFIG.get("_STOP_FAIL_UNTIL") or {}).get(ticker, 0) or 0
                )
                if fail_until and time.time() < fail_until:
                    continue

                info = norm_holdings[ticker]
                qty = float(info.get("qty", 0) or 0)
                kis_avg_price = float(info.get("avg_price", 0) or 0)
                pprice = kis_avg_price
                balance_cprice = float(info.get("current_price", 0) or 0)
                cprice = balance_cprice
                basis_source = "KIS_BALANCE"
                price_source = "KIS_BALANCE"
                quote_age_sec = None

                if qty <= 0:
                    continue

                # Use recorded real fills only when the journal's open quantity matches
                # KIS holdings. Otherwise keep the account's average purchase price.
                if bal_mode == "USA":
                    try:
                        _stop_journal = _trade_journal_load()
                        _stop_positions = _stop_journal.get("open_positions") or {}
                        _stop_pos = _stop_positions.get(f"USA:{ticker}")
                        if isinstance(_stop_pos, dict):
                            _journal_qty = float(_stop_pos.get("open_qty", 0) or 0)
                            _journal_avg = float(_stop_pos.get("entry_avg_price", 0) or 0)
                            _journal_known = bool(_stop_pos.get("cost_basis_known", False))
                            _qty_match = abs(_journal_qty - qty) <= max(0.01, qty * 0.001)
                            if _journal_known and _journal_avg > 0 and _qty_match:
                                pprice = _journal_avg
                                basis_source = "TRADE_JOURNAL_FILL"
                                if kis_avg_price > 0 and abs(_journal_avg - kis_avg_price) / kis_avg_price > 0.005:
                                    log_event_keepalive(
                                        f"STOP_BASIS_DIFF_{ticker}",
                                        f"⚠️ [STOP BASIS] {ticker} 실제체결 저널 평균가와 KIS 잔고 평균가 차이 "
                                        f"| journal={_journal_avg:.4f} KIS={kis_avg_price:.4f} "
                                        f"| 수량 일치({qty:g}주)로 실제체결 저널 기준 사용",
                                        interval_sec=60,
                                    )
                            elif _journal_avg > 0 and _journal_qty > 0 and not _qty_match:
                                log_event_keepalive(
                                    f"STOP_BASIS_QTY_MISMATCH_{ticker}",
                                    f"⚠️ [STOP BASIS] {ticker} 저널수량({_journal_qty:g})과 "
                                    f"KIS 보유수량({qty:g}) 불일치 — KIS 평균가 기준",
                                    interval_sec=60,
                                )
                    except Exception as _journal_basis_error:
                        log_event_keepalive(
                            f"STOP_BASIS_READ_{ticker}",
                            f"⚠️ [STOP BASIS] {ticker} 실제체결 저널 확인 실패: "
                            f"{type(_journal_basis_error).__name__}: {_journal_basis_error}",
                            interval_sec=60,
                        )

                if pprice <= 0:
                    log_event_keepalive(
                        f"STOP_BASIS_MISSING_{ticker}",
                        f"⏳ [STOP BASIS WAIT] {ticker} 유효한 매수 평균가 없음 — 손절 계산/주문 보류",
                        interval_sec=60,
                    )
                    continue

                if bal_mode == "USA":
                    # The balance API can return a stale or nighttime current price in DAY.
                    # Always use a live session-correct price; never fall back to cached balance.
                    try:
                        _live_stop_price = float(fetch_current_price(ticker, mode="USA") or 0.0)
                    except Exception as _live_price_error:
                        _live_stop_price = 0.0
                        log_event_keepalive(
                            f"STOP_LIVE_PRICE_ERROR_{ticker}",
                            f"⚠️ [STOP PRICE] {ticker} 실시간 시세 조회 예외: "
                            f"{type(_live_price_error).__name__}: {_live_price_error}",
                            interval_sec=30,
                        )
                    if _live_stop_price <= 0:
                        log_event_keepalive(
                            f"STOP_LIVE_PRICE_WAIT_{ticker}",
                            f"⏳ [STOP PRICE WAIT] {ticker} 실시간 현재가 조회 실패 — "
                            f"잔고 캐시 가격으로 손절하지 않고 다음 주기에 재시도",
                            interval_sec=30,
                        )
                        continue

                    _quote_snapshot = USA_LIVE_QUOTE.get(ticker, {}) or {}
                    _quote_ts = float(_quote_snapshot.get("ts", 0) or 0)
                    quote_age_sec = max(0.0, time.time() - _quote_ts) if _quote_ts > 0 else 99999.0
                    if _quote_ts <= 0 or quote_age_sec > 30:
                        log_event_keepalive(
                            f"STOP_LIVE_PRICE_STALE_{ticker}",
                            f"⏳ [STOP PRICE WAIT] {ticker} 실시간 시세가 없거나 오래됨 "
                            f"(age={quote_age_sec:.1f}s) — 손절 판정/주문 보류",
                            interval_sec=30,
                        )
                        continue

                    cprice = _live_stop_price
                    price_source = (
                        "KIS_DAYTIME_BAA"
                        if usa_session == "DAY" and ticker in ("SOXL", "SOXS")
                        else "KIS_LIVE_QUOTE"
                    )
                else:
                    if cprice <= 0:
                        try:
                            cprice = float(fetch_current_price(ticker, mode=bal_mode) or 0.0)
                            price_source = "KIS_PRICE_API"
                        except Exception:
                            cprice = 0.0

                if cprice <= 0 or cprice < (pprice * 0.1) or cprice > (pprice * 3.0):
                    log_to_file(
                        f"⚠️ [STOP PRICE INVALID] {bal_mode}/{usa_session or '-'} {ticker} "
                        f"avg={pprice:.4f} current={cprice:.4f} balance_current={balance_cprice:.4f} → 스킵"
                    )
                    continue

                current_ret = ((cprice - pprice) / pprice) * 100.0
                _quote_age_text = f"{quote_age_sec:.1f}s" if quote_age_sec is not None else "n/a"
                log_event_keepalive(
                    f"STOP_CALC_{bal_mode}_{ticker}",
                    f"🧮 [STOP_CALC] {bal_mode}/{usa_session or '-'} {ticker} qty={qty:g} "
                    f"| KIS_avg={kis_avg_price:.4f} basis={pprice:.4f}({basis_source}) "
                    f"| current={cprice:.4f}({price_source}) balance_current={balance_cprice:.4f} "
                    f"| return={current_ret:+.2f}% hard={hard_stop_pct:.2f}% "
                    f"| quote_age={_quote_age_text}",
                    interval_sec=60,
                )

                def _stop_and_cool(why: str):
                    _execution_ret = current_ret
                    _execution_price = cprice
                    if bal_mode == "USA":
                        try:
                            _execution_price = float(fetch_current_price(ticker, mode="USA") or 0.0)
                        except Exception as _recheck_error:
                            _execution_price = 0.0
                            log_to_file(
                                f"⚠️ [STOP ORDER RECHECK] {ticker} 시세 재조회 예외: "
                                f"{type(_recheck_error).__name__}: {_recheck_error}"
                            )
                        _execution_quote = USA_LIVE_QUOTE.get(ticker, {}) or {}
                        _execution_quote_ts = float(_execution_quote.get("ts", 0) or 0)
                        _execution_quote_age = (
                            max(0.0, time.time() - _execution_quote_ts)
                            if _execution_quote_ts > 0 else 99999.0
                        )
                        if _execution_price <= 0 or _execution_quote_ts <= 0 or _execution_quote_age > 30:
                            log_event_keepalive(
                                f"STOP_ORDER_RECHECK_WAIT_{ticker}",
                                f"⏳ [STOP ORDER RECHECK] {ticker} 주문 직전 유효한 실시간 가격 없음 "
                                f"(age={_execution_quote_age:.1f}s) — 매도 주문 보류",
                                interval_sec=30,
                            )
                            return False

                        _execution_ret = ((_execution_price - pprice) / pprice) * 100.0
                        log_to_file(
                            f"🔎 [STOP ORDER RECHECK] {bal_mode}/{usa_session} {ticker} "
                            f"basis={pprice:.4f} current={_execution_price:.4f} "
                            f"return={_execution_ret:+.2f}% hard={hard_stop_pct:.2f}%"
                        )
                        if why == "range":
                            _range_min_recheck = LIVE_CONFIG.get("EXIT_RANGE_MIN")
                            _range_max_recheck = LIVE_CONFIG.get("EXIT_RANGE_MAX")
                            try:
                                _range_min_recheck = float(_range_min_recheck)
                                _range_max_recheck = float(_range_max_recheck)
                            except (TypeError, ValueError, OverflowError):
                                _range_min_recheck = None
                                _range_max_recheck = None
                            if (
                                _range_min_recheck is not None
                                and _range_max_recheck is not None
                                and _range_min_recheck < _execution_price < _range_max_recheck
                            ):
                                log_event_keepalive(
                                    f"STOP_RANGE_RECHECK_CANCEL_{ticker}",
                                    f"🛡️ [RANGE RECHECK CANCEL] {ticker} 최신 가격 "
                                    f"{_execution_price:.4f}가 {_range_min_recheck:.4f}~"
                                    f"{_range_max_recheck:.4f} 안으로 복귀해 매도 취소",
                                    interval_sec=30,
                                )
                                return False

                        if why == "hard" and _execution_ret > hard_stop_pct:
                            log_event_keepalive(
                                f"STOP_HARD_RECHECK_CANCEL_{ticker}",
                                f"🛡️ [STOP RECHECK CANCEL] {ticker} 최신 수익률 "
                                f"{_execution_ret:+.2f}%가 하드스탑 {hard_stop_pct:.2f}%보다 양호해 "
                                "오주문 방지를 위해 긴급매도 취소",
                                interval_sec=30,
                            )
                            return False

                    ok = _execute_stop_loss_order(
                        ticker,
                        qty,
                        bal_mode,
                        max_daily_loss,
                        current_ret=_execution_ret,
                    )
                    if ok:
                        order_result = get_current_order_result()
                        fully_filled = bool(order_result.get("fully_filled", False))
                        # 소프트스탑은 추세 악화에 따른 포지션 정리다.
                        # 청산 직후 동일 방향 신호가 재확인되면 정상 Risk Gate를 거쳐 재진입할 수 있도록
                        # 180초 티커 쿨다운을 적용하지 않는다. Hard Stop / Trend Exit 보호는 유지한다.
                        if why in ("hard", "trend_exit") and fully_filled:
                            with STATE_LOCK:
                                STOP_LOSS_COOLDOWN_DICT[ticker] = time.time() + cooldown_sec
                            log_to_all(
                                COL_SUMM,
                                f"⏱️ [COOLDOWN] {ticker} {why} 전량체결 후 "
                                f"{cooldown_sec:.0f}초간 재매수 금지",
                            )
                        elif not fully_filled:
                            log_to_file(
                                f"⏳ [COOLDOWN_SKIP] {ticker} 주문 접수/부분체결 상태 "
                                "→ 전량 청산 확인 전 쿨다운 시작 안 함"
                            )
                        elif why == "range":
                            log_to_file(
                                f"🔄 [RANGE_EXIT_REENTRY] {ticker} 가격 범위 청산 완료 "
                                "— 다음 신호는 기존 EMA/Risk Gate로 재평가"
                            )
                    return ok

                # /range 또는 /rg로 등록한 절대 가격 범위는 USA 전략 보유 종목에만 적용한다.
                # 가격이 하단 이하 또는 상단 이상이면 기존 STOP 주문 경로로 전량 청산한다.
                _range_exit_active = (
                    bal_mode == "USA"
                    and bool(LIVE_CONFIG.get("EXIT_CONTROL_ACTIVE", False))
                    and bool(LIVE_CONFIG.get("EXIT_RANGE_HISTORY", False))
                )
                if _range_exit_active:
                    try:
                        _range_min = float(LIVE_CONFIG.get("EXIT_RANGE_MIN"))
                        _range_max = float(LIVE_CONFIG.get("EXIT_RANGE_MAX"))
                    except (TypeError, ValueError, OverflowError):
                        _range_min = 0.0
                        _range_max = 0.0

                    if (
                        _range_min > 0
                        and _range_max > _range_min
                        and _range_min != float("inf")
                        and _range_max != float("inf")
                        and (cprice <= _range_min or cprice >= _range_max)
                    ):
                        _range_side = "하단 이탈" if cprice <= _range_min else "상단 돌파"
                        log_to_all(
                            COL_SUMM,
                            f"🚨 [RANGE_EXIT] {ticker} {_range_side} — "
                            f"현재가 ${cprice:.4f} | 허용범위 ${_range_min:.4f}~${_range_max:.4f} "
                            f"| 수량 {qty:g}주 → 전량 청산",
                        )
                        _stop_and_cool("range")
                        continue

                # Hard Stop은 EMA 방향/일반적인 가격 흔들림과 무관한 최후의 비상 안전장치다.
                if current_ret <= hard_stop_pct:
                    log_to_all(
                        COL_SUMM,
                        f"🚨 [HARD_STOP] {ticker} 하드스탑 도달 ({current_ret:.2f}% <= {hard_stop_pct}%) → 즉시 긴급 매도!",
                    )
                    _stop_and_cool("hard")
                    continue


        except Exception as e:
            log_to_file(
                f"❌ [RISK GUARD] 보호장치 예외: {e}\n{traceback.format_exc()}"
            )

        time.sleep(15)


# ==============================================================================
# 12. Market Time & Mode Control
# ==============================================================================
def _ai_norm_direction(value):
    """Normalize direction labels stored in legacy AI-named compatibility fields."""
    value = str(value or "").strip().upper()
    if value in ("BULLISH", "BULL", "상승", "매수"):
        return "BULLISH"
    if value in ("BEARISH", "BEAR", "하락", "매도"):
        return "BEARISH"
    return "NEUTRAL"

def _set_ai_final_direction(direction):
    """Update legacy AI-named direction metadata fields for saved-state compatibility."""
    d = _ai_norm_direction(direction)
    LIVE_CONFIG["AI_TREND_DIRECTION"] = d
    LIVE_CONFIG["AI_FINAL_DIRECTION"] = d
    return d



def check_pre_market_time():
    """Handle KOR/USA market-holiday notices and once-per-session notice resets.

    No premarket data snapshots or trade signals are generated here.
    """
    global KOR_NOTIFY_DONE, USA_EARLY_NOTIFY_DONE, USA_OPEN_NOTIFY_DONE

    now_kst = _as_kst_datetime()
    now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
    kst_time = now_kst.strftime("%H%M")

    # ★ 시장별 휴장일을 완전히 독립 처리한다.
    #    각 시장의 휴장일과 알림 상태만 독립적으로 처리한다.
    #    FORCE_TEST_MARKET=KOR/USA이면 기존 강제 테스트 동작을 유지한다.
    force_test_market = str(FORCE_TEST_MARKET or "OFF").strip().upper()
    kor_trade_day, kor_trade_reason = is_trading_day(mode="KOR")
    usa_trade_day, usa_trade_reason = is_trading_day(mode="USA")
    if force_test_market == "KOR":
        kor_trade_day = True
    elif force_test_market == "USA":
        usa_trade_day = True

    # 9.24.14: 현재 실제 적용 시장에 해당하는 장전 휴장 메시지만 출력한다.
    # 예: KOR 휴장일 + 현재 USA 모드이면 KOR 휴장 메시지는 숨긴다.
    current_market = str(
        LIVE_CONFIG.get("CURRENT_MODE")
        or CURRENT_MODE
        or ""
    ).upper().strip()
    if current_market not in ("KOR", "USA"):
        try:
            current_market, _ = resolve_session_mode()
            current_market = str(current_market or "").upper().strip()
        except Exception:
            current_market = ""

    if current_market == "KOR" and not kor_trade_day:
        log_event_keepalive(
            "KOR_PREMARKET_HOLIDAY",
            f"🛑 [KOR 장전] 오늘 장전 알림 실행 안 함 | {kor_trade_reason}"
        )
    if current_market == "USA" and not usa_trade_day:
        log_event_keepalive(
            "USA_PREMARKET_HOLIDAY",
            f"🛑 [USA 장전] 오늘 장전 알림 실행 안 함 | {usa_trade_reason}"
        )

    # Reset each market's session-notification flags at that market's premarket boundary.
    premarket_session_reset_keys = LIVE_CONFIG.get("_PREMARKET_SESSION_RESET_KEYS")
    if not isinstance(premarket_session_reset_keys, dict):
        premarket_session_reset_keys = {}

    # Reset the KOR opening notification once at the start of the Korean trading day.
    if kor_trade_day and "0800" <= kst_time < "0900":
        kor_cleanup_key = now_kst.strftime("%Y-%m-%d")
        if str(premarket_session_reset_keys.get("KOR") or "") != kor_cleanup_key:
            KOR_NOTIFY_DONE = False
            premarket_session_reset_keys["KOR"] = kor_cleanup_key
            log_to_file(
                f"🧹 [KOR SESSION RESET] 개장 알림 상태 초기화 "
                f"| new_session={kor_cleanup_key}"
            )

    # Reset USA early/open notification flags once at NY 04:00 for each new exchange date.
    if usa_trade_day and get_usa_session(now_kst) == "PREMARKET":
        usa_cleanup_key = _session_date("USA")
        if str(premarket_session_reset_keys.get("USA") or "") != usa_cleanup_key:
            USA_EARLY_NOTIFY_DONE = False
            USA_OPEN_NOTIFY_DONE = False
            premarket_session_reset_keys["USA"] = usa_cleanup_key
            log_to_file(
                f"🧹 [USA SESSION RESET] 개장 알림 상태 초기화 "
                f"| 새 거래일={usa_cleanup_key} | NY 04:00"
            )

    LIVE_CONFIG["_PREMARKET_SESSION_RESET_KEYS"] = premarket_session_reset_keys




def check_market_time():
    """장 시간 검사 및 장마감 임박 시 강제 청산."""
    mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    now_kst = _as_kst_datetime()
    kst_str = now_kst.strftime("%H%M")

    if mode == "KOR":
        if "1520" <= kst_str <= "1530":
            # 장마감 강제청산은 기존대로 한 번 수행하되, 이 가드 시간에도
            # Quant 분석/매매 신호 처리는 계속한다. 일반 매매는 주문 시간 게이트가 막는다.
            if not LIVE_CONFIG.get("MARKET_CLOSE_DONE"):
                if not LIVE_CONFIG.get("MARKET_CLOSE_NOTIFIED"):
                    close_msg = "⏰ [장마감 청산] 국내장 마감 임박 (15:20) → 보유 포지션 전량 청산 개시"
                    log_to_all(COL_SUMM, close_msg)
                    send_telegram_message(close_msg)
                    LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = True
                close_all_positions_at_market_close()
            return True
        elif kst_str < "0900":
            return False
        elif kst_str > "1530":
            return False
        LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
        return True

    if mode == "USA":
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        usa_session = get_usa_session(now_kst)

        if usa_session == "REGULAR":
            # 정규장 종료 전환 구간에도 기존 포지션을 유지하며 BUY/SELL을 계속 허용한다.
            LIVE_CONFIG["USA_SESSION"] = usa_session
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
            return True

        if usa_session == "DAY":
            LIVE_CONFIG["USA_SESSION"] = usa_session
            if is_usa_daymarket_close_window_kst(now_kst):
                if not LIVE_CONFIG.get("MARKET_CLOSE_DONE", False):
                    close_label = usa_daymarket_close_window_label_kst(now_kst)
                    close_msg = (
                        f"⏰ [USA DAY 일일 청산] 주간거래 종료 전 전량 청산 개시\n"
                        f"• 청산 구간: {close_label}\n"
                        "• 신규 자동매수/매도는 중단하고 보유 SOXL/SOXS를 정리합니다."
                    )
                    if not LIVE_CONFIG.get("MARKET_CLOSE_NOTIFIED", False):
                        log_to_all(COL_SUMM, close_msg)
                        send_telegram_message(close_msg)
                        LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = True
                    close_all_positions_at_market_close(close_reason="USA_DAY")
                return True
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
            LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
            return True

        if usa_session == "PREMARKET":
            LIVE_CONFIG["USA_SESSION"] = usa_session
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
            return True

        if usa_session == "AFTER":
            LIVE_CONFIG["USA_SESSION"] = usa_session

            # 10.27.01: Emit a regular-session result snapshot once at the actual NY 16:00 close.
            # AUTO OFF can have many direction signals but zero fills, so say that explicitly instead
            # of silently omitting the statistics message.
            regular_close_date = now_ny.strftime("%Y-%m-%d")
            if str(LIVE_CONFIG.get("_USA_REGULAR_CLOSE_STATS_DATE") or "") != regular_close_date:
                stats_msg = (
                    f"📊 [USA 정규장 통계] 거래일 {regular_close_date} "
                    f"| 정규장 종료 NY 16:00 / KST {_usa_ny_kst_time_label(now_ny).split(' / ')[1]}\n"
                )
                if is_observation_mode():
                    stats_msg += "• 실제 정규장 체결: 0건 (AUTO OFF)\n"
                else:
                    realized_summary = format_daily_realized_return_summary("USA")
                    if realized_summary:
                        stats_msg += "\n" + realized_summary
                    else:
                        stats_msg += (
                            "• 실제 청산 체결: 0건 (현재까지 집계 가능한 체결 내역 없음)\n"
                            "• 실현손익/실현수익률: 집계 대상 없음\n"
                            "• 상태: 정규장 내 집계 가능한 청산 체결이 없습니다."
                        )
                log_to_all(COL_SUMM, stats_msg)
                send_telegram_message(stats_msg)
                if is_observation_mode():
                    observation_status_msg = (
                        "👁️ [OBSERVATION_MODE] AUTO OFF 관망 모드\n"
                        "• 실제 주문/체결 없이 확정 방향 신호로 가상매매를 기록합니다.\n"
                        "• 최종 가상손익은 AFTER 장마감 가상청산 후 별도 메시지로 보고합니다."
                    )
                    log_to_all(COL_SUMM, observation_status_msg)
                    send_telegram_message(observation_status_msg)
                LIVE_CONFIG["_USA_REGULAR_CLOSE_STATS_DATE"] = regular_close_date

            # USA AFTER 종료 10분 전(KST 06:50~07:00): 자동 주문을 막고 전략 ETF를 전량 청산한다.
            if is_usa_after_market_close_window_kst(now_kst):
                if not LIVE_CONFIG.get("MARKET_CLOSE_DONE", False):
                    close_label = usa_after_market_close_window_label_kst(now_kst)
                    close_msg = (
                        f"⏰ [USA AFTER 장마감 청산] 애프터마켓 종료 전 전량 청산 개시\n"
                        f"• 청산 구간: {close_label}\n"
                        "• 신규 자동매수/매도 중단 — 보유 SOXL/SOXS 전략 포지션을 정리합니다."
                    )
                    after_notice_date = now_ny.strftime("%Y-%m-%d")
                    if str(LIVE_CONFIG.get("_USA_AFTER_MARKET_CLOSE_NOTICE_DATE") or "") != after_notice_date:
                        log_to_all(COL_SUMM, close_msg)
                        send_telegram_message(close_msg)
                        LIVE_CONFIG["_USA_AFTER_MARKET_CLOSE_NOTICE_DATE"] = after_notice_date
                    close_all_positions_at_market_close(close_reason="USA_AFTER")
                return True

            if is_observation_mode():
                # 관망 모드에서도 가상 포지션은 AFTER 종료 직전까지 유지한다.
                LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
                log_event_keepalive(
                    "USA_AFTER_OBSERVE",
                    f"👁️ [USA AFTER] 관망 모드 — 분석만 수행 | {_usa_ny_kst_time_label(now_ny)}"
                )
                return True

            # AUTO ON: 기본 AFTER 거래는 종료 10분 전까지 허용한다.
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
            return True

        if usa_session == "GAP":
            # 기본 AFTER 종료 KST 07:00 ~ DAY 시작 10:00: 방향/상태는 유지하되 주문은 중단.
            LIVE_CONFIG["USA_SESSION"] = usa_session
            log_event_keepalive(
                "USA_AFTER_TO_DAY_GAP",
                "⏸️ [USA SESSION GAP] KST 07:00~10:00 | EMA/자동주문 중단 | "
                + _format_usa_gap_data_context()
            )
            return False

        # CLOSED는 분석/자동주문 모두 중지한다.
        LIVE_CONFIG["USA_SESSION"] = usa_session
        return False

    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
    return True

def resolve_session_mode():
    """AUTO selects the USA primary loop; the independent KOR VWAP worker runs its own KOR session."""
    # /mode kor|usa로 지정한 수동 모드를 최우선으로 사용한다.
    # Google Sheet 동기화가 CURRENT_MODE를 덮어써도 수동 명령이 유지되도록 한다.
    manual_override = str(LIVE_CONFIG.get("MANUAL_MODE_OVERRIDE") or "").strip().upper()
    if manual_override in ("KOR", "USA", "NONE"):
        return manual_override, manual_override

    raw = str(
        LIVE_CONFIG.get("RAW_CURRENT_MODE")
        or LIVE_CONFIG.get("MarketType")
        or "AUTO"
    ).strip().upper()
    if raw == "WAIT":
        raw = "NONE"
    if raw in ("TREND", "SIDEWAYS", "", "AUTO"):
        raw = "AUTO"
    if raw in ("KOR", "USA", "NONE"):
        return raw, raw

    now_kst = _as_kst_datetime()

    # 11.26.14: DUAL AUTO routing. KOR VWAP is processed by its own worker;
    # the legacy data_thread remains dedicated to USA QUANT whenever a USA
    # tradable session is active. DAY intentionally overlaps KOR 09:00~15:30.
    if bool(LIVE_CONFIG.get("DUAL_MARKET_MONITOR_ENABLED", True)):
        usa_session = get_usa_session(now_kst)
        primary_mode = resolve_dual_market_auto_mode(usa_session)
        LIVE_CONFIG["_DUAL_MARKET_ACTIVE_USA"] = primary_mode == "USA"
        return "AUTO", primary_mode

    now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
    kst_wd = now_kst.weekday()
    kst_t = now_kst.strftime("%H%M")
    # 9.30.12: KOR AUTO 전환 시간은 KST 07:00~15:30.
    # 10.09.08: KOR 휴장일에는 USA가 거래일인 경우 USA 표시/엔진으로 전환한다.
    # 두 시장 모두 휴장이면 기존 적용 상태를 유지하며 임의로 다른 시장을 선택하지 않는다.
    if kst_wd < 5 and "0700" <= kst_t < "1530":
        kor_open, kor_reason = is_trading_day(mode="KOR")
        if kor_open:
            return "AUTO", "KOR"

        usa_open, usa_reason = is_trading_day(mode="USA")
        if usa_open:
            log_event_keepalive(
                "AUTO_KOR_HOLIDAY_TO_USA",
                f"🇺🇸 [AUTO] 국장 휴장({kor_reason}) → 미장 표시로 전환"
            )
            return "AUTO", "USA"

        # 미장도 휴장인 날은 현재 적용 중인 시장을 강제로 바꾸지 않는다.
        # CURRENT_RESOLVED_MARKET_TYPE is the engine identifier (EMA20_5M),
        # not the active market. Preserve the currently resolved KOR/USA market on holidays.
        current_resolved = str(
            LIVE_CONFIG.get("CURRENT_MODE")
            or CURRENT_MODE
            or "NONE"
        ).upper().strip()
        if current_resolved in ("KOR", "USA", "NONE"):
            return "AUTO", current_resolved
        return "AUTO", "NONE"

    if get_usa_session(now_kst) in ("DAY", "PREMARKET", "REGULAR", "AFTER", "GAP"):
        return "AUTO", "USA"
    return "AUTO", "NONE"


def log_mode_keepalive(mode, raw_mode=None):
    """같은 모드 유지 로그는 일정 간격으로만 남긴다."""
    key = f"{mode}:{raw_mode}"
    now_ts = time.time()
    last_ts = _LAST_MODE_KEEPALIVE_LOG.get(key, 0.0)
    if now_ts - last_ts < MODE_KEEPALIVE_LOG_INTERVAL_SEC:
        return
    _LAST_MODE_KEEPALIVE_LOG[key] = now_ts
    # AUTO는 시트의 원시 설정값일 뿐, 실제 적용 시장을 표시할 때는
    # 절대로 AUTO를 노출하지 않는다.
    display_mode = str(mode or "NONE").upper()
    if display_mode == "AUTO":
        resolved = str(
            LIVE_CONFIG.get("CURRENT_MODE")
            or CURRENT_MODE
            or "NONE"
        ).upper()
        if resolved not in ("KOR", "USA", "NONE"):
            try:
                _raw_mode, _resolved_mode = resolve_session_mode()
                resolved = str(_resolved_mode or "NONE").upper()
            except Exception:
                resolved = "NONE"
        display_mode = resolved if resolved in ("KOR", "USA", "NONE") else "NONE"
    # 9.24.10: 유지 로그에도 실제 USA 세션(DAY/PREMARKET/REGULAR/AFTER)을 표시.
    if display_mode == "USA":
        current_usa_session = get_usa_session(_as_kst_datetime())
        msg = f"ℹ️ [MODE] 유지: USA | SESSION={current_usa_session} (MarketType=USA)"
    else:
        msg = f"ℹ️ [MODE] 유지: {display_mode} (MarketType={display_mode})"
    log_to_file(msg)
    # 10.14.14: 같은 모드 유지(keepalive)는 파일 로그에만 남기고 Google Sheets에는 기록하지 않는다.


def log_event_keepalive(key, msg, interval_sec=EVENT_KEEPALIVE_LOG_INTERVAL_SEC):
    """반복 상태 이벤트는 일정 간격으로만 남긴다."""
    now_ts = time.time()
    last_ts = _LAST_EVENT_KEEPALIVE_LOG.get(key, 0.0)
    if now_ts - last_ts < interval_sec:
        return
    _LAST_EVENT_KEEPALIVE_LOG[key] = now_ts
    log_to_file(msg)

def update_hybrid_market_mode():
    """시장 모드 자동 전환 (AUTO / KOR / USA / NONE)"""
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV

    try:
        raw_mode, target_mode = resolve_session_mode()

        LIVE_CONFIG["CURRENT_MODE"] = target_mode
        LIVE_CONFIG["RAW_CURRENT_MODE"] = raw_mode

        if target_mode == "USA":
            CURRENT_LEV, CURRENT_INV = USA_LEV, USA_INV
            sync_resolved_engine_display("USA")
        elif target_mode == "KOR":
            CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV
            sync_resolved_engine_display("KOR")

        if target_mode != CURRENT_MODE:
            old_mode = CURRENT_MODE
            CURRENT_MODE = target_mode

            # Keep each market's processed event keys, but require a fresh baseline
            # after switching modes so yesterday/other-market direction cannot leak.
            _final_direction_event_states = LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE") or {}
            if not isinstance(_final_direction_event_states, dict):
                _final_direction_event_states = {}
            _mode_direction_event_state = _final_direction_event_states.get(target_mode)
            _mode_direction_event_state = (
                dict(_mode_direction_event_state)
                if isinstance(_mode_direction_event_state, dict) else {}
            )
            _mode_direction_event_state.update({
                "session_date": str(_session_date(target_mode) or ""),
                "direction": "NEUTRAL",
                "direction_source": "MODE_SWITCH_RESET",
            })
            _final_direction_event_states[target_mode] = _mode_direction_event_state
            LIVE_CONFIG["_FINAL_DIRECTION_EVENT_STATE"] = _final_direction_event_states

            # =====================================================
            # KOR
            # =====================================================
            if target_mode == "KOR":
                LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["PENDING_SIGNAL"] = None
                LIVE_CONFIG["PENDING_COUNT"] = 0
                LIVE_CONFIG["PENDING_BAR_KEY"] = None
                _set_ai_final_direction("NEUTRAL")
                LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = "NEUTRAL"
                LIVE_CONFIG["LAST_AI_SWITCH_TS"] = 0.0

                msg = (
                    f"🇰🇷 [MODE] {old_mode} → "
                    f"KOR 정규장 (KST 09:00~15:30)"
                )

                log_to_all(COL_SUMM, msg)
                send_telegram_message(msg)

            # =====================================================
            # USA
            # =====================================================
            elif target_mode == "USA":
                LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["PENDING_SIGNAL"] = None
                LIVE_CONFIG["PENDING_COUNT"] = 0
                LIVE_CONFIG["PENDING_BAR_KEY"] = None
                _set_ai_final_direction("NEUTRAL")
                LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = "NEUTRAL"
                LIVE_CONFIG["LAST_AI_SWITCH_TS"] = 0.0

                usa_session = get_usa_session()
                LIVE_CONFIG["USA_SESSION"] = usa_session
                session_label = {
                    "DAY": "USA 주간거래 (KST 10:00~17:00/18:00)",
                    "GAP": "USA 세션 공백 (KST 07:00~10:00, 주문 중단)",
                    "PREMARKET": f"USA 프리마켓 ({_usa_session_time_range_label('PREMARKET')})",
                    "REGULAR": f"USA 정규장 ({_usa_session_time_range_label('REGULAR')})",
                    "AFTER": f"USA 애프터마켓 ({_usa_session_time_range_label('AFTER')})",
                    "CLOSED": "USA 장외",
                }.get(usa_session, "USA 장외")

                # 9.22.54: USA 전환 로그에서 이전 CURRENT_MODE(KOR)를 붙이지 않는다.
                # 실제로 어떤 미국 세션이 시작/전환되었는지만 표시한다.
                session_label_short = {
                    "DAY": "USA 주간거래",
                    "GAP": "USA 세션 공백",
                    "PREMARKET": "USA 프리마켓",
                    "REGULAR": "USA 정규장",
                    "AFTER": "USA 애프터마켓",
                    "CLOSED": "USA 장외/휴장",
                }.get(usa_session, "USA 장외/휴장")

                session_time_label = _usa_session_time_range_label(usa_session)

                if usa_session == "CLOSED":
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_PENDING"] = ""
                    LIVE_CONFIG["_USA_SESSION_SIGNAL_PENDING"] = ""
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_DIRECTION"] = ""

                # 11.05.01: Explicit session notices are sent by the independent
                # observer; retain LAST_USA_SESSION for existing signal-continuity logic.
                LIVE_CONFIG["LAST_USA_SESSION"] = usa_session

            # =====================================================
            # NONE
            # =====================================================
            elif target_mode == "NONE":
                sync_resolved_engine_display("NONE")
                msg = (
                    f"☕ [MODE] {old_mode} → "
                    f"NONE (거래시장 없음 | MarketType=NONE)"
                )

                log_to_file(msg)
                log_to_sheet_col(COL_SUMM, msg)

        else:
            # 9.24.06: CURRENT_MODE가 USA로 유지되는 동안에도
            # DAY → PREMARKET → REGULAR → AFTER 세션 전환을 추적한다.
            if target_mode == "USA":
                usa_session = get_usa_session()
                prev_usa_session = str(LIVE_CONFIG.get("LAST_USA_SESSION") or "").upper()
                if usa_session != prev_usa_session:
                    if usa_session == "CLOSED":
                        LIVE_CONFIG["_USA_SESSION_START_REPLAY_PENDING"] = ""
                        LIVE_CONFIG["_USA_SESSION_SIGNAL_PENDING"] = ""
                        LIVE_CONFIG["_USA_SESSION_START_REPLAY_DIRECTION"] = ""

                    # 11.05.01: The independent session observer sends distinct END/START
                    # messages. This state remains for premarket-to-regular status reporting.
                    LIVE_CONFIG["LAST_USA_SESSION"] = usa_session

                    # 10.09.01: PREMARKET→REGULAR 전환 시 현재 Quant 방향/매매 모드를 한 번 보고한다.
                    # 상태 보고 전용이며, 중복 주문이나 신규 신호를 만들지 않는다.
                    if usa_session == "REGULAR" and prev_usa_session == "PREMARKET":
                        current_direction = str(
                            LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")
                            or LIVE_CONFIG.get("TREND_DIRECTION")
                            or "NEUTRAL"
                        ).upper().strip()
                        if current_direction not in ("BULLISH", "BEARISH"):
                            current_direction = "NEUTRAL"
                        current_target = (
                            USA_LEV if current_direction == "BULLISH"
                            else USA_INV if current_direction == "BEARISH"
                            else "대기"
                        )
                        try:
                            _soxl = fetch_current_price("SOXL", mode="USA")
                            _soxs = fetch_current_price("SOXS", mode="USA")
                            _price_line = (
                                f"💵 SOXL={float(_soxl):.2f} | SOXS={float(_soxs):.2f}"
                                if _soxl and _soxs and float(_soxl) > 0 and float(_soxs) > 0
                                else "💵 SOXL/SOXS 현재가 조회 실패"
                            )
                        except Exception:
                            _price_line = "💵 SOXL/SOXS 현재가 조회 실패"
                        _auto_status = (
                            "👁️ 관망 모드 — 실제 주문 없음"
                            if is_observation_mode()
                            else "🤖 자동매매 ON — Quant 신호와 기존 시간/리스크 게이트에 따라 처리"
                        )
                        _direction_label = {
                            "BULLISH": "BULLISH (상승)",
                            "BEARISH": "BEARISH (하락)",
                            "NEUTRAL": "NEUTRAL (대기)",
                        }[current_direction]
                        _open_status_msg = (
                            "📊 [REGULAR OPEN STATUS] USA 정규장 진입 상태\n"
                            f"• 현재 Quant 방향: {_direction_label}\n"
                            f"• 대상: {current_target}\n"
                            f"{_price_line}\n"
                            f"• 매매 모드: {_auto_status}\n"
                            "• 상태 보고이며, 이 메시지로 주문하지 않습니다."
                        )
                        log_to_all(COL_SUMM, _open_status_msg)
                        send_telegram_message(_open_status_msg)
                        log_to_file(
                            f"📨 [REGULAR OPEN STATUS] direction={current_direction} "
                            f"target={current_target} observation={is_observation_mode()}"
                        )
                LIVE_CONFIG["USA_SESSION"] = usa_session
            log_mode_keepalive(CURRENT_MODE, raw_mode)

    except Exception as e:
        _mode_error_msg = f"❌ [MODE] update_hybrid_market_mode 오류: {e}"
        log_to_file(_mode_error_msg)
        log_to_sheet_col(COL_SUMM, _mode_error_msg)



# ==============================================================================
# 13. Risk / Stop-Loss Thread
# ==============================================================================
def _execute_stop_loss_order(ticker, qty, bal_mode, max_daily_loss, current_ret=0.0):
    """손절 주문 실행 및 전역 상태 업데이트"""
    global TODAY_LOSS_COUNT, CONSECUTIVE_LOSS_COUNT, TRADING_SHUTDOWN_TODAY
    global BALANCE_REFRESH_REQUESTED, STOP_LOSS_IN_PROGRESS, TODAY_CUMULATIVE_LOSS_PCT

    if is_observation_mode():
        log_to_all(COL_SUMM, f"👁️ [관망 모드] {ticker} 하드/소프트스탑 조건 도달했으나 실주문 및 손절 카운트 차단됨")
        return False

    with STATE_LOCK:
        STOP_LOSS_IN_PROGRESS = True

    try:
        sell_qty = int(qty) if bal_mode == "KOR" else qty
        # is_manual=False: 관망 모드에서 손절 실주문 금지 (텔레그램 수동만 통과)
        success = execute_order(ticker, "SELL", sell_qty, is_manual=False, mode=bal_mode)

        if success:
            fails = LIVE_CONFIG.get("_STOP_FAIL_UNTIL") or {}
            fails.pop(str(ticker).upper(), None)
            LIVE_CONFIG["_STOP_FAIL_UNTIL"] = fails
            BALANCE_REFRESH_REQUESTED = True
            order_result=get_current_order_result()
            if bool(order_result.get("fully_filled",False)):
                record_full_sell_pnl(ticker, source="STOP")
            else:
                log_to_file(f"⚠️ [STOP] {ticker} 부분체결 → 전량 청산 전 손익 확정하지 않음")
            return True
        else:
            fails = LIVE_CONFIG.get("_STOP_FAIL_UNTIL") or {}
            fails[str(ticker).upper()] = time.time() + 30
            LIVE_CONFIG["_STOP_FAIL_UNTIL"] = fails
            log_to_all(COL_SUMM, f"❌ [STOP_LOSS_FAIL] {ticker} 손절 주문 실패 — 30초 후 재시도")
            return False
    finally:
        with STATE_LOCK:
            STOP_LOSS_IN_PROGRESS = False



# ==============================================================================
# 14. Telegram Command Handler
# ==============================================================================
def get_telegram_updates(offset=None):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/getUpdates"
    params = {"timeout": 5, "offset": offset}
    try:
        res = requests.get(url, params=params, timeout=10).json()
        if res.get("ok"):
            return res.get("result", [])
    except Exception:
        pass
    return []


def _wait_switch_sell_fully_closed(
    ticker,
    mode,
    requested_qty,
    order_result=None,
    timeout=30.0,
    interval=1.0,
):
    """기존 SELL 주문번호와 실제 잔고를 함께 확인해 전량 청산을 검증한다.

    주문이 PENDING이어도 새 SELL 주문을 재전송하지 않는다.
    KIS 체결조회가 FILLED여도 잔고가 남아 있으면 신규 BUY로 진행하지 않는다.
    """
    ticker = str(ticker or "").upper().strip()
    mode = str(mode or "").upper().strip()
    requested_qty = max(0.0, float(requested_qty or 0))
    order_result = dict(order_result or {})
    order_no = str(order_result.get("order_no") or "").strip()
    deadline = time.time() + max(1.0, float(timeout or 1.0))
    interval = max(0.4, float(interval or 1.0))
    next_fill_query = 0.0
    last_fill = {
        "status": str(order_result.get("status") or "UNKNOWN").upper(),
        "filled_qty": float(order_result.get("filled_qty", 0) or 0),
        "avg_fill_price": float(order_result.get("avg_fill_price", 0) or 0),
        "source": "",
    }
    last_remaining = None

    while True:
        now = time.time()
        if order_no and now >= next_fill_query:
            try:
                fill = _query_order_fill(
                    ticker, "SELL", mode, order_no, requested_qty
                ) or {}
                fill_status = str(fill.get("status") or "UNKNOWN").upper()
                if fill_status in ("FILLED", "PARTIAL", "NO_FILL", "UNKNOWN"):
                    last_fill = {
                        "status": fill_status,
                        "filled_qty": float(fill.get("filled_qty", 0) or 0),
                        "avg_fill_price": float(fill.get("avg_fill_price", 0) or 0),
                        "source": str(fill.get("source") or ""),
                    }
                    _verified_order_fields = {
                        "status": fill_status,
                        "filled_qty": last_fill["filled_qty"],
                        "avg_fill_price": last_fill["avg_fill_price"],
                        "verify_source": last_fill["source"],
                        "fully_filled": fill_status == "FILLED",
                    }
                    current_order = LIVE_CONFIG.get("LAST_ORDER_RESULT") or {}
                    if (
                        isinstance(current_order, dict)
                        and str(current_order.get("order_no") or "").strip() == order_no
                    ):
                        current_order.update(_verified_order_fields)
                    # Keep the calling thread's snapshot current even if another
                    # market has since replaced the shared LAST_ORDER_RESULT.
                    local_order = getattr(ORDER_RESULT_LOCAL, "last_result", None)
                    if (
                        isinstance(local_order, dict)
                        and str(local_order.get("order_no") or "").strip() == order_no
                    ):
                        local_order.update(_verified_order_fields)
                log_to_file(
                    f"🔎 [SWITCH SELL VERIFY] {ticker} ODNO={order_no} "
                    f"| KIS={last_fill['status']} "
                    f"| filled={last_fill['filled_qty']:g}/{requested_qty:g}"
                )
            except Exception as fill_error:
                log_to_file(
                    f"⚠️ [SWITCH SELL VERIFY] {ticker} ODNO={order_no} "
                    f"체결조회 예외: {type(fill_error).__name__}: {fill_error}"
                )
            # KIS 조회 API를 과도하게 두드리지 않도록 동일 주문을 2.5초 간격으로 확인한다.
            next_fill_query = time.time() + 2.5

        try:
            _, _, holdings = account_balance(mode=mode, force=True)
            holdings = holdings or {}
            info = holdings.get(ticker) or {}
            if not info:
                info = next(
                    (
                        value for key, value in holdings.items()
                        if str(key).upper().strip() == ticker
                    ),
                    {},
                )
            remaining = max(0.0, float((info or {}).get("qty", 0) or 0))
            if last_remaining is None or abs(remaining - last_remaining) > 1e-9:
                log_to_file(
                    f"📊 [SWITCH SELL VERIFY] {ticker} 잔여수량={remaining:g}주 "
                    f"| ODNO={order_no or '-'}"
                )
                last_remaining = remaining
            if remaining <= 0:
                log_to_file(
                    f"✅ [SWITCH SELL VERIFY] {ticker} 전량 청산 확인 "
                    f"| KIS={last_fill['status']} filled={last_fill['filled_qty']:g} "
                    f"| balance=0 | ODNO={order_no or '-'}"
                )
                return {
                    "ok": True,
                    "remaining_qty": 0.0,
                    "filled_qty": last_fill["filled_qty"],
                    "fill_status": last_fill["status"],
                    "order_no": order_no,
                    "source": "BALANCE_ZERO",
                }
        except Exception as balance_error:
            log_to_file(
                f"⚠️ [SWITCH SELL VERIFY] {ticker} 잔고 재확인 실패: "
                f"{type(balance_error).__name__}: {balance_error}"
            )

        if time.time() >= deadline:
            break
        time.sleep(interval)

    return {
        "ok": False,
        "remaining_qty": last_remaining,
        "filled_qty": last_fill["filled_qty"],
        "fill_status": last_fill["status"],
        "order_no": order_no,
        "source": last_fill.get("source") or "UNVERIFIED",
    }


def run_switch(mode, buy_ticker, label, source="SWITCH"):
    """전략 LEV/INV 포지션을 전량 청산 확인한 뒤 반대 종목을 수동 매수한다."""
    global STOP_LOSS_COOLDOWN_UNTIL, MANUAL_PROTECTED_TICKERS

    mode = mode if mode in ("KOR", "USA") else (
        CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"
    )

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV
    managed_tickers = {str(target_lev).upper(), str(target_inv).upper()}

    def _switch_wait_status(reason, ticker_for_status=None):
        try:
            update_trading_status(
                state="WAIT",
                ticker=ticker_for_status or buy_ticker,
                side="SWITCH",
                attempt=0,
                filled_qty=0,
                force=True,
            )
        except Exception as status_error:
            log_to_file(
                f"⚠️ [{source}] SWITCH 상태 복구 실패: "
                f"{type(status_error).__name__}: {status_error}"
            )
        log_to_file(f"⏸️ [{source}] SWITCH 대기 상태 복구 | {reason}")

    # 호출자가 다른 종목을 지정해도 현재 시장의 LEV/INV 외 종목은 차단한다.
    requested_ticker = str(buy_ticker or "").strip().upper()
    if requested_ticker not in managed_tickers:
        log_to_file(
            f"🛑 [{source}] 허용되지 않은 전환 대상 차단 | "
            f"mode={mode} requested={requested_ticker} "
            f"allowed={sorted(managed_tickers)}"
        )
        send_telegram_message(
            f"🛑 [{source}] 전환 차단\n"
            f"• 시장: {mode}\n"
            f"• 허용 대상: {target_lev} / {target_inv}\n"
            f"• 요청 종목: {requested_ticker or '-'}"
        )
        return False

    # /sw 전환은 현재 시장에서 운용하는 LEV/INV 쌍만 청산한다.
    _, _, holdings = account_balance(mode=mode, force=True)
    holdings = holdings or {}
    STOP_LOSS_COOLDOWN_UNTIL = time.time() + 60
    send_telegram_message(f"🔄 [{source}] {mode} {label} 전환 중...")

    sold_any = False
    for ticker in (target_lev, target_inv):
        data = holdings.get(ticker) or holdings.get(str(ticker).upper()) or {}
        raw_qty = float(data.get("qty", 0) or 0)
        sell_qty = int(raw_qty) if mode == "KOR" else raw_qty
        if sell_qty <= 0:
            continue

        # 중요: USA 수동 SWITCH에서 Last 가격을 명시적으로 전달하지 않는다.
        # 기존 execute_order의 공통 정책(Bid1 우선, 유효 호가 없으면 Last fallback)을
        # 그대로 사용해 Last가 Bid1보다 높아 SELL 지정가가 미체결로 남는 문제를 피한다.
        # fetch_usa_bid_ask() 및 기존 Bid1/Ask1 조회 구현 자체는 변경하지 않는다.
        res = execute_order(
            ticker,
            "SELL",
            sell_qty,
            is_manual=True,
            mode=mode,
        )
        order_result = dict(get_current_order_result())
        order_status = str(order_result.get("status") or "").upper()
        order_no = str(order_result.get("order_no") or "").strip()
        pending_manual_sell = (
            not res
            and order_status == "PENDING"
            and str(order_result.get("side") or "SELL").upper() == "SELL"
            and bool(order_no)
        )

        log_to_file(
            f"💰 [{source}][{ticker}] 매도 {sell_qty:g}주 "
            f"{'OK' if res else ('PENDING' if pending_manual_sell else 'FAIL')} "
            f"| status={order_status or '-'} | ODNO={order_no or '-'}"
        )

        if not res and not pending_manual_sell:
            error_text = str(
                order_result.get("error")
                or order_result.get("reason")
                or order_status
                or "ORDER_NOT_ACCEPTED"
            )
            _switch_wait_status(f"{ticker} 매도 주문 실패: {error_text}", ticker)
            send_telegram_message(
                f"❌ [{source}] {ticker} 매도 주문 실패\n"
                f"• 주문상태: {order_status or 'NOT_SENT'}\n"
                f"• 사유: {error_text}\n"
                f"• 반대 종목 매수는 진행하지 않았습니다."
            )
            return False

        # 접수 응답 또는 부분체결 응답만으로 다음 BUY 단계로 넘어가지 않는다.
        # 기존 주문번호의 체결정보와 실제 계좌 잔고 0을 최대 30초간 함께 검증한다.
        wait_timeout = (
            max(
                5.0,
                float(LIVE_CONFIG.get("ORDER_SWITCH_SELL_WAIT_SEC", 30.0) or 30.0),
            )
            if pending_manual_sell
            else 8.0
        )
        if pending_manual_sell:
            log_to_file(
                f"⏳ [{source}] {ticker} SELL 기존 주문 체결 대기 "
                f"| ODNO={order_no} | 최대 {wait_timeout:.0f}초"
            )
            send_telegram_message(
                f"⏳ [{source}] {ticker} 매도 주문 접수됨\n"
                f"• 주문번호: {order_no}\n"
                f"• KIS 주문번호 체결조회와 실제 잔고 0을 최대 {wait_timeout:.0f}초 확인\n"
                f"• 확인 전에는 {buy_ticker} 매수를 하지 않습니다."
            )

        verify = _wait_switch_sell_fully_closed(
            ticker=ticker,
            mode=mode,
            requested_qty=sell_qty,
            order_result=order_result,
            timeout=wait_timeout,
            interval=1.0,
        )
        if not verify.get("ok"):
            remaining = verify.get("remaining_qty")
            remaining_text = (
                f"{float(remaining):g}주" if remaining is not None else "조회 불가"
            )
            _switch_wait_status(
                f"{ticker} 매도 체결 미확인; remaining={remaining_text}",
                ticker,
            )
            send_telegram_message(
                f"🛑 [{source}] {ticker} 매도 체결 확인 실패\n"
                f"• 주문번호: {order_no or '-'}\n"
                f"• KIS 체결조회: {verify.get('fill_status', 'UNKNOWN')}\n"
                f"• 잔여 보유: {remaining_text}\n"
                f"• 기존 주문은 중복 전송하지 않았습니다.\n"
                f"• 전량 청산 확인 전 {buy_ticker} 매수는 보류합니다."
            )
            return False

        sold_any = True
        log_to_file(
            f"✅ [{source}] {ticker} 전량 매도 확인 "
            f"| ODNO={order_no or '-'} | source={verify.get('source', '-')}"
        )

    if sold_any:
        time.sleep(0.35)

    # 매도 체결 후 같은 LEV/INV 계열만 다시 확인한다.
    try:
        _, _, post_holdings = account_balance(mode=mode, force=True)
        post_holdings = post_holdings or {}
    except Exception as verify_error:
        _switch_wait_status(
            f"매도 후 잔고 확인 실패: {type(verify_error).__name__}: {verify_error}"
        )
        send_telegram_message(
            f"🛑 [{source}] 매도 후 잔고 확인 실패\n"
            "• 안전을 위해 신규 매수는 진행하지 않았습니다."
        )
        return False

    residuals = []
    for ticker in (target_lev, target_inv):
        info = post_holdings.get(ticker) or post_holdings.get(str(ticker).upper()) or {}
        q = float(info.get("qty", 0) or 0)
        if q > 0:
            residuals.append(f"{ticker}:{q:g}")

    if residuals:
        _switch_wait_status(
            f"전략 종목 잔량 확인: {', '.join(residuals)}"
        )
        send_telegram_message(
            f"🛑 [{source}] 전환 중단\n"
            f"• LEV/INV 잔량 확인: {', '.join(residuals)}\n"
            f"• 목표 {buy_ticker} 신규 매수 금지"
        )
        return False

    # 매도 전량 체결과 양쪽 잔고 0을 확인한 후에만 반대 종목 매수를 실행한다.
    res = execute_buy(buy_ticker, mode=mode, is_manual=True, fast=True)
    LIVE_CONFIG["HUMAN_ASK_AGAIN"] = True
    if res:
        protect_sec = float(LIVE_CONFIG.get("MANUAL_PROTECT_SEC", 180) or 180)
        protected = LIVE_CONFIG.get("MANUAL_PROTECTED_UNTIL") or {}
        protected[buy_ticker] = time.time() + max(0.0, protect_sec)
        LIVE_CONFIG["MANUAL_PROTECTED_UNTIL"] = protected
        MANUAL_PROTECTED_TICKERS.add(buy_ticker)
        send_telegram_message(
            f"✅ [{source} 완료] {buy_ticker} ({label}) 매수 완료\n"
            f"🛡️ 자동 손절 {protect_sec:.0f}초 보호 적용"
        )
        return True

    buy_result = dict(get_current_order_result())
    buy_reason = str(
        buy_result.get("error")
        or buy_result.get("reason")
        or buy_result.get("status")
        or "KIS_BUY_NOT_FILLED"
    )
    _switch_wait_status(
        f"{buy_ticker} 매수 미완료: {buy_reason}",
        buy_ticker,
    )
    send_telegram_message(
        f"⚠️ [{source}] {buy_ticker} 매수 실패\n"
        f"• 주문상태: {buy_result.get('status', 'UNKNOWN')}\n"
        f"• 사유: {buy_reason}\n"
        f"• KIS 주문가능수량/예수금 및 주문 결과를 확인하세요."
    )
    return False


def _capture_quant_snapshot(quant_result, mode=None):
    """Save the latest master_quant_engine result for diagnostics and manual direction baselines."""
    if not isinstance(quant_result, dict):
        return {}
    market = str(mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "KOR").upper().strip()
    if market not in ("KOR", "USA"):
        return {}
    fields = (
        "TREND_DIRECTION", "FINAL_SIGNAL_DIRECTION", "SIGNAL", "SCORE",
        "SIGNAL_ENGINE", "RESOLVED_ENGINE", "ENGINE", "REASON",
        "EMA520_SESSION_DATE", "EMA520_BAR_KEY", "EMA520_SIGNAL_BAR_KEY", "EMA520_CLOSE",
        "EMA5_VALUE", "EMA10_VALUE", "EMA20_VALUE", "EMA20_SLOPE_PCT",
        "EMA5_EMA20_GAP_PCT", "EMA520_CLOSE_VS_EMA20_PCT",
        "EMA520_MIN_GAP_PCT", "EMA520_GAP_ALLOWED",
        "EMA520_FAST_MIN_GAP_PCT", "EMA520_FAST_GAP_ALLOWED",
        "EMA510_GOLDEN_CROSS", "EMA510_DEAD_CROSS", "EMA510_CROSS_DIRECTION",
        "EMA510_CANDIDATE_DIRECTION", "EMA510_CANDIDATE_AGE_BARS",
        "EMA510_CANDIDATE_LOOKBACK_BARS", "EMA520_GOLDEN_CROSS", "EMA520_DEAD_CROSS",
        "EMA520_CROSS_DIRECTION", "EMA520_ALIGNED_DIRECTION",
        "EMA520_PENDING_DIRECTION", "EMA520_PENDING_COUNT", "EMA520_CONFIRM_BARS",
        "EMA520_REQUIRED_CONFIRM_BARS", "EMA520_FAST_REVERSAL", "EMA520_DIRECTION_CHANGED",
        "EMA520_PREVIOUS_DIRECTION", "MAJOR_SWING_3M_TRIGGER",
        "KOR_FINAL_DIRECTION_RECONCILIATION_BLOCKED",
        "KOR_FINAL_DIRECTION_RECONCILIATION_CANDIDATE",
        "KOR_FINAL_DIRECTION_RECONCILIATION_REASON",
        "MAJOR_SWING_3M_FLIP_CONFIRMED", "MAJOR_SWING_3M_FLIP_BLOCKED",
        "MAJOR_SWING_ENTRY_FILTER_ENABLED", "MAJOR_SWING_ENTRY_FILTER_ALLOWED",
        "MAJOR_SWING_ENTRY_FILTER_SCORE", "MAJOR_SWING_ENTRY_FILTER_MIN_SCORE",
        "MAJOR_SWING_ENTRY_FILTER_REASON", "MAJOR_SWING_ENTRY_BOS_OK",
        "MAJOR_SWING_ENTRY_EMA_OK", "MAJOR_SWING_ENTRY_RSI2_OK",
        "MAJOR_SWING_ENTRY_EMA20", "MAJOR_SWING_ENTRY_EMA50",
        "MAJOR_SWING_ENTRY_RSI2", "MAJOR_SWING_ENTRY_RSI2_PREV",
        "POWER_COLOR_REGIME_BAR_KEY", "POWER_COLOR_REGIME_CLOSE",
        "POWER_COLOR_REGIME_DIRECTION", "POWER_COLOR_REGIME_TRIGGER",
    )
    snapshot = {key: quant_result.get(key) for key in fields if key in quant_result}
    snapshot.update({
        "market": market, "source": "master_quant_engine",
        "captured_at_epoch": time.time(),
        "captured_at_kst": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
    })
    by_mode = LIVE_CONFIG.get("_QUANT_SNAPSHOT_BY_MODE")
    if not isinstance(by_mode, dict):
        by_mode = {}
        LIVE_CONFIG["_QUANT_SNAPSHOT_BY_MODE"] = by_mode
    by_mode[market] = snapshot
    LIVE_CONFIG["_QUANT_LAST_SNAPSHOT"] = snapshot
    return snapshot


def _cancel_pending_manual_sell(ticker: str, mode: str) -> bool:
    """수동 지정가 매도 미체결 주문을 취소한다. 정정 주문 전에 기존 주문을 제거한다."""
    ticker = str(ticker or "").upper().strip()
    mode = str(mode or "").upper().strip()
    pending = MANUAL_PENDING_SELL_ORDERS.get(ticker)
    if not pending:
        return True
    order_no = str(pending.get("order_no") or "").strip()
    order_orgno = str(pending.get("order_orgno") or "").strip()
    if not order_no:
        MANUAL_PENDING_SELL_ORDERS.pop(ticker, None)
        return True
    try:
        if mode == "USA":
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/order-rvsecncl"
            tr_id = "TTTT1004U"
            exchange = "AMEX" if ticker in (USA_LEV, USA_INV) else "NASD"
            data = {"CANO": CONFIG.get("CANO"), "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"), "OVRS_EXCG_CD": exchange, "PDNO": ticker, "ORGN_ODNO": order_no, "RVSE_CNCL_DVSN_CD": "02", "ORD_QTY": "0", "OVRS_ORD_UNPR": "0", "ORD_SVR_DVSN_CD": "0"}
        else:
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-rvsecncl"
            tr_id = "TTTC0803U"
            data = {"CANO": CONFIG.get("CANO"), "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"), "KRX_FWDG_ORD_ORGNO": order_orgno or "", "ORGN_ODNO": order_no, "ORD_DVSN": "00", "RVSE_CNCL_DVSN_CD": "02", "ORD_QTY": "0", "ORD_UNPR": "0", "QTY_ALL_ORD_YN": "Y"}
        res = kis_request("POST", url, headers=build_headers(tr_id), json=data, timeout=10).json()
        if str(res.get("rt_cd")) == "0":
            log_to_all(COL_SUMM, f"🔄 [MANUAL SELL REPLACE] 기존 주문 취소 성공 | {mode} {ticker} ODNO={order_no}")
            MANUAL_PENDING_SELL_ORDERS.pop(ticker, None)
            state = REENTRY_WAIT_STATE.get(mode) or {}
            if str(state.get("ticker") or "").upper() == ticker:
                clear_reentry_wait(mode, reason="MANUAL_SELL_CANCELLED")
            return True
        msg = str(res.get("msg1") or res.get("msg_cd") or "취소 실패")
        log_to_all(COL_SUMM, f"⚠️ [MANUAL SELL REPLACE] 기존 주문 취소 실패 | {mode} {ticker} ODNO={order_no} | {msg}")
        send_telegram_message(f"⚠️ [{ticker}] 기존 지정가 매도 주문 취소 실패\n• 기존 주문번호: {order_no}\n• 사유: {msg}")
        return False
    except Exception as e:
        log_to_all(COL_SUMM, f"⚠️ [MANUAL SELL REPLACE] 기존 주문 취소 예외 | {mode} {ticker}: {type(e).__name__}: {e}")
        send_telegram_message(f"⚠️ [{ticker}] 기존 지정가 매도 주문 취소 중 오류: {e}")
        return False


# ==============================================================================
# 10.30.04: AFTER close direction -> next DAY session paper-backtest
# ==============================================================================
def _usa_session_archive_timestamp(row):
    return _usa_archive_timestamp_kst(row)


def _usa_session_group_summary(rows):
    rows = sorted(
        rows,
        key=lambda row: (
            _usa_session_archive_timestamp(row)
            or datetime.min.replace(tzinfo=ZoneInfo("Asia/Seoul"))
        ),
    )
    if not rows:
        return None
    first = rows[0]
    last = rows[-1]
    timestamps = [
        value for value in (_usa_session_archive_timestamp(row) for row in rows)
        if value is not None
    ]
    if not timestamps:
        return None
    highs = [
        value for value in (_usa_archive_number(row.get("high")) for row in rows)
        if value is not None
    ]
    lows = [
        value for value in (_usa_archive_number(row.get("low")) for row in rows)
        if value is not None
    ]
    return {
        "rows": rows,
        "start": min(timestamps),
        "end": max(timestamps),
        "open": _usa_archive_number(first.get("open")),
        "close": _usa_archive_number(last.get("close")),
        "high": max(highs) if highs else None,
        "low": min(lows) if lows else None,
    }



def _usa_market_session_close_is_complete(summary, session):
    """Require the last observed close near NY boundary, compared on KST instants."""
    try:
        end_ny = summary["end"].astimezone(ZoneInfo("America/New_York"))
        end_kst = summary["end"].astimezone(ZoneInfo("Asia/Seoul"))
        expected_hhmm = "1600" if session == "REG" else "2000"
        expected_close_kst = usa_exchange_clock_to_kst(end_kst, expected_hhmm)
        gap_seconds = (expected_close_kst - end_kst).total_seconds()
        return 0.0 <= gap_seconds <= 180.0
    except Exception:
        return False

def _usa_day_session_is_complete(summary, day_date):
    """Require DAY data to begin at 10:00 KST and reach the scheduled 17/18 close."""
    try:
        kst_tz = ZoneInfo("Asia/Seoul")
        ny_tz = ZoneInfo("America/New_York")
        date_base = datetime.strptime(str(day_date), "%Y%m%d")
        expected_open = date_base.replace(
            hour=10, minute=0, second=0, microsecond=0, tzinfo=kst_tz
        )
        start = summary["start"].astimezone(kst_tz)
        end = summary["end"].astimezone(kst_tz)
        ny_start = start.astimezone(ny_tz)
        expected_close_hour = 17 if bool(ny_start.dst()) else 18
        expected_close = date_base.replace(
            hour=expected_close_hour, minute=0, second=0, microsecond=0, tzinfo=kst_tz
        )
        open_delay = (start - expected_open).total_seconds()
        close_gap = (expected_close - end).total_seconds()
        return 0.0 <= open_delay <= 150.0 and 0.0 <= close_gap <= 180.0
    except Exception:
        return False



def _get_usa_daymarket_after_filter_status(force=False):
    """
    Return the latest complete SOXL REGULAR-close -> AFTER-close direction
    for the current KIS DAY session. Read only the existing live JSONL archive;
    do not issue additional market-data API requests.
    """
    try:
        now_kst = _as_kst_datetime()
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        threshold = max(
            0.0,
            float(LIVE_CONFIG.get("USA_DAYMARKET_AFTER_DROP_THRESHOLD_PCT", 1.50) or 1.50),
        )

        if get_usa_session(now_kst) != "DAY":
            return {
                "ready": False,
                "reason": "NOT_DAY_SESSION",
                "threshold_pct": threshold,
            }

        # NY 20:00 equals KST 09:00 in US DST and KST 10:00 in standard time.
        # In standard time this is exactly the KIS DAY open, so wait until 10:01
        # to use the completed AFTER close without same-minute look-ahead.
        earliest_kst_hm = "1000" if bool(now_ny.dst()) else "1001"
        if now_kst.strftime("%H%M") < earliest_kst_hm:
            return {
                "ready": False,
                "reason": "AFTER_CLOSE_FINALIZATION_WAIT",
                "threshold_pct": threshold,
                "earliest_entry_kst": earliest_kst_hm,
            }

        cache_ttl = max(
            0.0,
            float(LIVE_CONFIG.get("USA_DAYMARKET_AFTER_FILTER_CACHE_TTL_SEC", 5.0) or 0.0),
        )
        cache = LIVE_CONFIG.get("_USA_DAYMARKET_AFTER_FILTER_CACHE") or {}
        cache_date = str(cache.get("kst_date") or "")
        cache_ts = float(cache.get("cached_at") or 0.0)
        cached_result = cache.get("result")
        if (
            not force
            and cache_date == now_kst.strftime("%Y%m%d")
            and isinstance(cached_result, dict)
            and cache_ttl > 0
            and time.time() - cache_ts < cache_ttl
        ):
            return dict(cached_result)

        day_open_kst = now_kst.replace(
            hour=10, minute=0, second=0, microsecond=0
        )
        max_gap_hours = max(
            1.0,
            float(LIVE_CONFIG.get("USA_DAYMARKET_AFTER_FILTER_MAX_GAP_HOURS", 72.0) or 72.0),
        )
        archive_floor = (now_kst.date() - timedelta(days=4)).strftime("%Y%m%d")
        archive_ceiling = now_kst.strftime("%Y%m%d")

        try:
            names = sorted(
                name for name in os.listdir(LOG_DIR)
                if name.startswith("usa_session_bars_")
                and name.endswith(".jsonl")
                and archive_floor <= name[len("usa_session_bars_"):-len(".jsonl")] <= archive_ceiling
            )
        except Exception as exc:
            names = []
            log_to_file(
                f"⚠️ [USA DAY AFTER FILTER] 아카이브 목록 조회 실패: "
                f"{type(exc).__name__}: {exc}"
            )

        raw_rows = []
        seen = set()
        for name in names:
            path = os.path.join(LOG_DIR, name)
            try:
                with open(path, "r", encoding="utf-8") as archive:
                    for line in archive:
                        try:
                            row = json.loads(line)
                            if not isinstance(row, dict):
                                continue
                            if str(row.get("ticker") or "").upper().strip() != USA_LEV:
                                continue
                            session = str(row.get("session") or "").upper().strip()
                            if session not in ("REG", "AFTER"):
                                continue
                            if _usa_session_archive_timestamp(row) is None:
                                continue
                            key = _usa_archive_record_key(row)
                            if key in seen:
                                continue
                            seen.add(key)
                            raw_rows.append(row)
                        except Exception:
                            continue
            except Exception as exc:
                log_to_file(
                    f"⚠️ [USA DAY AFTER FILTER] 파일 읽기 실패 {name}: "
                    f"{type(exc).__name__}: {exc}"
                )

        grouped = {}
        for row in raw_rows:
            session_date = str(row.get("session_date") or "").strip()
            session = str(row.get("session") or "").upper().strip()
            if not session_date:
                continue
            grouped.setdefault((session_date, session), []).append(row)

        candidates = []
        for (session_date, session), rows in grouped.items():
            if session != "AFTER":
                continue
            reg_rows = grouped.get((session_date, "REG")) or []
            if not reg_rows:
                continue
            reg_summary = _usa_session_group_summary(reg_rows)
            after_summary = _usa_session_group_summary(rows)
            if not reg_summary or not after_summary:
                continue
            if (
                reg_summary.get("close") is None
                or after_summary.get("close") is None
                or float(reg_summary["close"]) <= 0
            ):
                continue
            if not _usa_market_session_close_is_complete(reg_summary, "REG"):
                continue
            if not _usa_market_session_close_is_complete(after_summary, "AFTER"):
                continue

            after_end = after_summary["end"]
            if after_end > now_kst:
                continue
            gap_seconds = (day_open_kst - after_end).total_seconds()
            if gap_seconds < 0 or gap_seconds > max_gap_hours * 3600.0:
                continue

            after_pct = (
                float(after_summary["close"]) / float(reg_summary["close"]) - 1.0
            ) * 100.0
            candidates.append({
                "session_date": session_date,
                "after_end_kst": after_end.isoformat(timespec="seconds"),
                "regular_close": float(reg_summary["close"]),
                "after_close": float(after_summary["close"]),
                "after_move_pct": after_pct,
                "gap_hours": gap_seconds / 3600.0,
            })

        if not candidates:
            result = {
                "ready": False,
                "reason": "NO_COMPLETE_REG_AFTER_PAIR",
                "threshold_pct": threshold,
                "archive_rows": len(raw_rows),
                "archive_files": len(names),
            }
        else:
            latest = max(candidates, key=lambda item: item["after_end_kst"])
            move = float(latest["after_move_pct"])
            result = {
                "ready": True,
                "reason": "AFTER_SIGNAL_READY",
                "threshold_pct": threshold,
                "drop_confirmed": move <= -threshold,
                **latest,
            }

        LIVE_CONFIG["_USA_DAYMARKET_AFTER_FILTER_CACHE"] = {
            "kst_date": now_kst.strftime("%Y%m%d"),
            "cached_at": time.time(),
            "result": dict(result),
        }
        return result
    except Exception as exc:
        return {
            "ready": False,
            "reason": f"FILTER_ERROR:{type(exc).__name__}",
            "detail": str(exc)[:180],
            "threshold_pct": max(
                0.0,
                float(LIVE_CONFIG.get("USA_DAYMARKET_AFTER_DROP_THRESHOLD_PCT", 1.50) or 1.50),
            ),
        }


def _send_usa_daymarket_after_filter_entry_alert(ticker, status, entry_path="DAY ENTRY"):
    """Send a high-visibility Telegram alert for a SOXS entry approved by the DAY AFTER filter."""
    try:
        ticker = str(ticker or "").upper().strip()
        if ticker != USA_INV or not isinstance(status, dict) or not status.get("ready"):
            return False

        after_pct = float(status.get("after_move_pct"))
        threshold = float(status.get("threshold_pct", 1.50))
        now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
        message = (
            "🚨🚨🚨 🇺🇸 [DAY MARKET 특별 진입] 🚨🚨🚨\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🌙 애프터마켓 강한 하락 확인 → SOXS 매수\n"
            f"• AFTER 변동률: {after_pct:+.2f}%\n"
            f"• 매수 기준: {threshold:.2f}% 이상 하락\n"
            "• QUANT 최종 방향: 🔴 BEARISH\n"
            f"• 매수 종목: {ticker}\n"
            f"• 실행 경로: {entry_path}\n"
            "• 자동매매: /auto ON\n"
            f"• 진입 시각: {now_kst.strftime('%Y-%m-%d %H:%M:%S')} KST\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "⚡ 일반 QUANT 매수와 구분되는 AFTER 하락 확인 매수입니다."
        )
        send_telegram_message(message)
        log_to_file(
            f"🚨 [USA DAY AFTER SPECIAL ENTRY] {ticker} "
            f"| AFTER={after_pct:+.2f}% threshold=-{threshold:.2f}% "
            f"| path={entry_path}"
        )
        return True
    except Exception as exc:
        log_to_file(
            f"⚠️ [USA DAY AFTER SPECIAL ENTRY] 텔레그램 알림 실패: "
            f"{type(exc).__name__}: {exc}"
        )
        return False


def build_usa_after_to_day_backtest(thresholds=None):
    """Use SOXL REG close -> AFTER close for signal, then actual SOXL/SOXS DAY prices."""
    if thresholds is None:
        thresholds = (0.0, 0.2, 0.5, 1.0)

    try:
        names = sorted(
            name for name in os.listdir(LOG_DIR)
            if name.startswith("usa_session_bars_") and name.endswith(".jsonl")
        )
    except Exception:
        names = []

    if not names:
        return (
            "📊 [AFTER → DAY 백테스트]\n"
            "• 아직 영구 저장된 세션 데이터가 없습니다.\n"
            "• 10.30.04 실행 후 DAY / REGULAR / AFTER 세션의 1분봉이 자동 축적됩니다.\n"
            "• 과거 버퍼에 남아 있는 일부 분봉은 시작 시 가져오지만, 이미 사라진 과거 데이터는 복원할 수 없습니다."
        )

    raw_rows = []
    seen = set()
    for name in names:
        path = os.path.join(LOG_DIR, name)
        try:
            with open(path, "r", encoding="utf-8") as archive:
                for line in archive:
                    try:
                        row = json.loads(line)
                        ticker = str(row.get("ticker") or "").upper().strip()
                        session = str(row.get("session") or "").upper().strip()
                        if ticker not in (USA_LEV, USA_INV) or session not in ("DAY", "REG", "AFTER"):
                            continue
                        key = _usa_archive_record_key(row)
                        if key in seen:
                            continue
                        if _usa_session_archive_timestamp(row) is None:
                            continue
                        seen.add(key)
                        raw_rows.append(row)
                    except Exception:
                        continue
        except Exception as e:
            log_to_file(f"⚠️ [USA AFTER-DAY BT] 파일 읽기 실패 {name}: {e}")

    if not raw_rows:
        return (
            "📊 [AFTER → DAY 백테스트]\n"
            "• 아카이브 파일은 있지만 유효한 1분봉이 없습니다.\n"
            "• DAY / REGULAR / AFTER 각 세션에서 SOXL·SOXS 시세가 수집되는지 로그를 확인해 주세요."
        )

    grouped = {}
    for row in raw_rows:
        key = (
            str(row.get("ticker") or "").upper(),
            str(row.get("session") or "").upper(),
            str(row.get("session_date") or ""),
        )
        grouped.setdefault(key, []).append(row)

    sessions = {}
    for key, rows in grouped.items():
        summary = _usa_session_group_summary(rows)
        if summary:
            sessions[key] = summary

    day_dates = sorted({
        key[2] for key in sessions
        if key[1] == "DAY" and key[0] in (USA_LEV, USA_INV)
    })
    after_candidates = []
    for key, after_summary in sessions.items():
        ticker, session, session_date = key
        if ticker != USA_LEV or session != "AFTER":
            continue
        reg_summary = sessions.get((USA_LEV, "REG", session_date))
        if not reg_summary or reg_summary["close"] is None or after_summary["close"] is None:
            continue
        if not _usa_market_session_close_is_complete(reg_summary, "REG"):
            continue
        if not _usa_market_session_close_is_complete(after_summary, "AFTER"):
            continue
        if reg_summary["close"] <= 0:
            continue
        after_pct = (after_summary["close"] / reg_summary["close"] - 1.0) * 100.0
        after_candidates.append({
            "session_date": session_date,
            "start": after_summary["start"],
            "end": after_summary["end"],
            "after_close": after_summary["close"],
            "regular_close": reg_summary["close"],
            "after_pct": after_pct,
        })
    after_candidates.sort(key=lambda item: item["end"])

    day_samples = []
    for day_date in day_dates:
        day_lev = sessions.get((USA_LEV, "DAY", day_date))
        day_inv = sessions.get((USA_INV, "DAY", day_date))
        if not day_lev or not day_inv:
            continue
        # Do not treat a late server start or an early data stop as a full-session trade.
        if not _usa_day_session_is_complete(day_lev, day_date):
            continue
        if not _usa_day_session_is_complete(day_inv, day_date):
            continue
        day_start = min(day_lev["start"], day_inv["start"])
        day_end = max(day_lev["end"], day_inv["end"])
        eligible_after = [
            item for item in after_candidates
            if item["end"] <= day_start
            and 0.0 <= (day_start - item["end"]).total_seconds() <= 72.0 * 3600.0
        ]
        if not eligible_after:
            continue
        after = max(eligible_after, key=lambda item: item["end"])
        if day_lev["open"] is None or day_lev["open"] <= 0 or day_lev["close"] is None:
            continue
        if day_inv["open"] is None or day_inv["open"] <= 0 or day_inv["close"] is None:
            continue
        soxl_day_pct = (day_lev["close"] / day_lev["open"] - 1.0) * 100.0
        soxs_day_pct = (day_inv["close"] / day_inv["open"] - 1.0) * 100.0
        day_samples.append({
            "date": day_date,
            "day_start": day_start,
            "day_end": day_end,
            "after_date": after["session_date"],
            "after_pct": after["after_pct"],
            "after_gap_hours": (day_start - after["end"]).total_seconds() / 3600.0,
            "soxl_day_pct": soxl_day_pct,
            "soxs_day_pct": soxs_day_pct,
            "soxl": day_lev,
            "soxs": day_inv,
        })

    if not day_samples:
        return (
            "📊 [AFTER → DAY 백테스트]\n"
            f"• 저장된 1분봉: {len(raw_rows):,}개\n"
            "• 아직 AFTER 종료 → 다음 DAY 종료까지 연결되는 완전한 표본이 없습니다.\n"
            "• 정규장 종가, AFTER 종료가, 다음 DAY의 SOXL·SOXS 시작/종료 가격이 모두 있어야 한 표본으로 계산합니다."
        )

    day_samples.sort(key=lambda item: item["day_start"])
    first_date = day_samples[0]["date"]
    last_date = day_samples[-1]["date"]
    lines = [
        "📊 [AFTER 방향 → 다음 DAY 성과 백테스트]",
        f"• 표본 기간: {first_date} ~ {last_date} | 연결 완료: {len(day_samples)}일",
        "• 신호: SOXL AFTER 종가 ÷ 같은 NY 거래일 REGULAR 종가 - 1",
        "• 진입/청산: 다음 DAY 첫 1분봉 시가 → 마지막 1분봉 종가",
        "• 날짜 연결: DAY는 KST session_date, REG/AFTER는 NY 거래일 종료 이후 KST 타임스탬프로 연결",
        "• 대상: 상승이면 SOXL, 하락이면 SOXS | 수수료·슬리피지 제외",
        "",
        "기준 | 거래일 | 승률 | 평균손익 | 누적복리 | SOXL 방향일치",
    ]

    for threshold in thresholds:
        trades = []
        alignment = []
        for sample in day_samples:
            after_pct = sample["after_pct"]
            if after_pct > threshold:
                ticker = USA_LEV
                trade_pct = sample["soxl_day_pct"]
            elif after_pct < -threshold:
                ticker = USA_INV
                trade_pct = sample["soxs_day_pct"]
            else:
                continue

            if trade_pct is None:
                continue
            is_aligned = (
                (after_pct > 0 and sample["soxl_day_pct"] > 0)
                or (after_pct < 0 and sample["soxl_day_pct"] < 0)
            )
            trades.append({
                "date": sample["date"],
                "ticker": ticker,
                "return_pct": trade_pct,
                "after_pct": after_pct,
            })
            alignment.append(bool(is_aligned))

        count = len(trades)
        if count:
            wins = sum(1 for trade in trades if trade["return_pct"] > 0)
            win_rate = wins / count * 100.0
            avg_return = sum(trade["return_pct"] for trade in trades) / count
            equity = 1.0
            peak = 1.0
            max_drawdown = 0.0
            for trade in trades:
                equity *= 1.0 + trade["return_pct"] / 100.0
                peak = max(peak, equity)
                if peak > 0:
                    max_drawdown = min(max_drawdown, (equity / peak - 1.0) * 100.0)
            aligned_pct = sum(1 for value in alignment if value) / count * 100.0
            best = max(trade["return_pct"] for trade in trades)
            worst = min(trade["return_pct"] for trade in trades)
            lines.append(
                f"±{threshold:.1f}% | {count:>3} | {win_rate:>5.1f}% | "
                f"{avg_return:>+6.2f}% | {(equity - 1.0) * 100.0:>+7.2f}% | "
                f"{aligned_pct:>5.1f}%"
            )
            lines.append(
                f"  └ 최고 {best:+.2f}% / 최저 {worst:+.2f}% / "
                f"전략 MDD {max_drawdown:.2f}%"
            )
        else:
            lines.append(f"±{threshold:.1f}% | 거래 없음")

    lines.extend([
        "",
        "※ 방향일치율은 SOXL DAY 등락 방향 기준이며, 승률·손익은 실제 매수 대상(SOXL 또는 SOXS)의 자체 가격으로 계산합니다.",
        "※ DAY 첫/마지막 관측 1분봉 기준의 모의 결과입니다. 실제 체결가·수수료·환전비용과 다를 수 있습니다.",
    ])
    return "\n".join(lines)



def _ema_whipsaw_strategy_tickers(mode):
    mode = str(mode or "").upper().strip()
    if mode == "USA":
        return (USA_LEV, USA_INV)
    return (KOR_LEV, KOR_INV)


def _ema_whipsaw_refresh_holdings(mode, after_ts=None, timeout_sec=12.0):
    """Return holdings only after a fresh KIS balance snapshot is available."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return {}, False, 0.0

    cache = BALANCE_CACHE.get(mode, {}) or {}
    cache_ts = float(cache.get("timestamp", 0.0) or 0.0)

    if after_ts is None:
        baseline_ts = cache_ts
        try:
            account_balance(mode=mode, force=True)
        except Exception as exc:
            log_to_file(
                f"⚠️ [EMA WHIPSAW BALANCE] {mode} 최초 잔고조회 실패: "
                f"{type(exc).__name__}: {exc}"
            )
        cache = BALANCE_CACHE.get(mode, {}) or {}
        cache_ts = float(cache.get("timestamp", 0.0) or 0.0)
        if cache_ts > baseline_ts or (cache_ts > 0 and time.time() - cache_ts <= 12.0):
            return dict(cache.get("holdings") or {}), True, cache_ts
        after_ts = baseline_ts

    deadline = time.time() + max(2.0, float(timeout_sec or 12.0))
    while time.time() < deadline:
        cache = BALANCE_CACHE.get(mode, {}) or {}
        cache_ts = float(cache.get("timestamp", 0.0) or 0.0)
        if cache_ts > float(after_ts or 0.0):
            return dict(cache.get("holdings") or {}), True, cache_ts

        last_request = float(BALANCE_LAST_REQUEST_TS.get(mode, 0.0) or 0.0)
        wait_until = last_request + float(BALANCE_MIN_REQUEST_INTERVAL_SEC or 5.0)
        if time.time() >= wait_until:
            try:
                account_balance(mode=mode, force=True)
            except Exception as exc:
                log_to_file(
                    f"⚠️ [EMA WHIPSAW BALANCE] {mode} 재조회 실패: "
                    f"{type(exc).__name__}: {exc}"
                )
        time.sleep(0.20)

    cache = BALANCE_CACHE.get(mode, {}) or {}
    cache_ts = float(cache.get("timestamp", 0.0) or 0.0)
    return dict(cache.get("holdings") or {}), False, cache_ts


def _cancel_ema_whipsaw_sell_order(ticker, mode, order_no, order_orgno=""):
    """Cancel only the unfilled remainder before any replacement SELL is submitted."""
    ticker = str(ticker or "").upper().strip()
    mode = str(mode or "").upper().strip()
    order_no = str(order_no or "").strip()
    order_orgno = str(order_orgno or "").strip()
    if not ticker or not order_no or mode not in ("KOR", "USA"):
        return False

    try:
        if mode == "KOR":
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-rvsecncl"
            tr_id = "TTTC0803U"
            data = {
                "CANO": CONFIG.get("CANO"),
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "KRX_FWDG_ORD_ORGNO": order_orgno or "",
                "ORGN_ODNO": order_no,
                "ORD_DVSN": "00",
                "RVSE_CNCL_DVSN_CD": "02",
                "ORD_QTY": "0",
                "ORD_UNPR": "0",
                "QTY_ALL_ORD_YN": "Y",
            }
        else:
            is_day = str(get_usa_session() or "").upper().strip() == "DAY"
            is_mock = "openapivts" in str(CONFIG.get("URL_BASE", "")).lower()
            if is_day and is_mock:
                log_to_file(
                    f"🛑 [EMA WHIPSAW CANCEL] USA DAY 모의 URL은 잔량 취소 TR 확인 불가 "
                    f"| {ticker} ODNO={order_no} → 중복 매도 방지를 위해 재주문 중단"
                )
                return False
            if is_day:
                url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/daytime-order-rvsecncl"
                tr_id = "TTTS6038U"
            else:
                url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/order-rvsecncl"
                tr_id = "TTTT1004U"
            exchange = "AMEX" if ticker in (USA_LEV, USA_INV) else "NASD"
            data = {
                "CANO": CONFIG.get("CANO"),
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "OVRS_EXCG_CD": exchange,
                "PDNO": ticker,
                "ORGN_ODNO": order_no,
                "RVSE_CNCL_DVSN_CD": "02",
                "ORD_QTY": "0",
                "OVRS_ORD_UNPR": "0",
                "ORD_SVR_DVSN_CD": "0",
            }

        response = kis_request(
            "POST", url, headers=build_headers(tr_id), json=data, timeout=10
        ).json()
        if str(response.get("rt_cd")) == "0":
            log_to_file(
                f"🧹 [EMA WHIPSAW CANCEL] {mode} {ticker} 미체결 잔량 취소 접수 "
                f"| ODNO={order_no}"
            )
            return True

        log_to_file(
            f"❌ [EMA WHIPSAW CANCEL] {mode} {ticker} 취소 실패 "
            f"| ODNO={order_no} | {response.get('msg1') or response.get('msg_cd') or 'unknown'}"
        )
        return False
    except Exception as exc:
        log_to_file(
            f"❌ [EMA WHIPSAW CANCEL] {mode} {ticker} 취소 예외 "
            f"| ODNO={order_no} | {type(exc).__name__}: {exc}"
        )
        return False


def _force_ema_whipsaw_auto_off_and_liquidate(mode, bar_key="", flip_count=0, whipsaw_count=0):
    """Latch the whipsaw BUY block; liquidate only when AUTO is ON and session gates allow it."""
    mode = str(mode or LIVE_CONFIG.get("CURRENT_MODE", "KOR")).upper().strip()
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    # Preserve the BUY lock, but AUTO OFF must still forbid every automatic real order.
    LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK"] = True
    LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK_REASON"] = "EMA520_WHIPSAW"
    LIVE_CONFIG["AUTO_SWITCH_ARM_TS"] = 0
    LIVE_CONFIG["EMA520_WHIPSAW_AUTO_OFF_MODE"] = mode  # legacy status key
    LIVE_CONFIG["EMA520_WHIPSAW_AUTO_OFF_BAR_KEY"] = str(bar_key or "")
    LIVE_CONFIG["EMA520_WHIPSAW_AUTO_OFF_TS"] = time.time()
    log_to_file(
        f"🛑 [EMA WHIPSAW SELL-ONLY] {mode} | 신규 자동 BUY 차단, "
        f"자동매매 상태에 따른 SELL 보호 적용 "
        f"| flips_10m={flip_count} | whipsaws_10m={whipsaw_count} | bar={bar_key or '-'}"
    )

    # AUTO OFF means all automatic real orders are forbidden.
    # Never bypass this with is_manual/is_market_close inside the emergency path.
    if is_observation_mode():
        log_event_keepalive(
            f"EMA_WHIPSAW_AUTO_OFF_SELL_SKIP_{mode}",
            f"👁️ [EMA WHIPSAW] {mode} AUTO OFF — 관망모드이므로 강제매도/자동손절 실주문 생략 "
            "| 신규 자동매수 잠금 상태만 기록",
            interval_sec=60,
        )
        return {
            "mode": mode,
            "attempted": 0,
            "success": 0,
            "failed": 0,
            "no_positions": False,
            "skipped_auto_off": True,
            "remaining": {},
        }

    attempted = 0
    success_count = 0
    fail_count = 0
    no_positions = False
    remaining_by_ticker = {}

    try:
        holdings, fresh, _balance_ts = _ema_whipsaw_refresh_holdings(mode)
        if not fresh:
            fail_count += 1
            log_to_file(
                f"❌ [EMA WHIPSAW LIQUIDATION] {mode} 최신 계좌 잔고 확인 실패 "
                "→ 수량 불명 상태에서 중복 주문 방지를 위해 매도 재주문 중단"
            )
            for ticker in _ema_whipsaw_strategy_tickers(mode):
                remaining_by_ticker[ticker] = {"qty": None, "verified": False}
        else:
            strategy_tickers = _ema_whipsaw_strategy_tickers(mode)
            strategy_positions = {}
            for ticker in strategy_tickers:
                try:
                    qty = int(float(((holdings.get(ticker) or {}).get("qty", 0)) or 0))
                except (TypeError, ValueError, OverflowError):
                    qty = 0
                if qty > 0:
                    strategy_positions[ticker] = qty

            no_positions = not bool(strategy_positions)

            for ticker, initial_qty in strategy_positions.items():
                attempted += 1
                is_flat = False
                remaining_qty = int(initial_qty)
                balance_fresh = False

                # 1차: 기존 실행 경로 유지(KOR 시장가 / USA 현재 Bid1 지정가).
                # 2차: 재조회한 현재 Bid1. 3차: 현재 Bid1에서 정확히 1틱 낮춘 지정가.
                for stage in range(3):
                    if remaining_qty <= 0:
                        is_flat = True
                        break

                    if stage == 0:
                        retry_price = None
                        stage_label = "1차 기본 청산"
                    else:
                        try:
                            bid, _ask = (
                                fetch_usa_bid_ask(ticker)
                                if mode == "USA"
                                else fetch_kor_bid_ask(ticker)
                            )
                            last = fetch_current_price(ticker, mode=mode)
                            retry_prices = strategy_sell_retry_prices(mode, bid, last)
                        except Exception as quote_error:
                            retry_prices = ()
                            log_to_file(
                                f"⚠️ [EMA WHIPSAW QUOTE] {mode} {ticker} "
                                f"{type(quote_error).__name__}: {quote_error}"
                            )
                        price_index = stage - 1
                        if len(retry_prices) <= price_index:
                            log_to_file(
                                f"❌ [EMA WHIPSAW LIQUIDATION] {mode} {ticker} "
                                f"{stage + 1}차 현재가/호가 확인 실패 → 추가 매도 중단"
                            )
                            break
                        retry_price = float(retry_prices[price_index])
                        stage_label = (
                            "2차 현재 Bid1" if stage == 1 else "3차 Bid1-1틱"
                        )

                    log_to_file(
                        f"🚨 [EMA WHIPSAW SELL] {mode} {ticker} {remaining_qty}주 "
                        f"| {stage_label} | limit={retry_price if retry_price else 'MARKET/BID1'}"
                    )
                    # Until a newer post-order balance confirms the remainder, quantity is unverified.
                    balance_fresh = False
                    execute_order(
                        ticker,
                        "SELL",
                        remaining_qty,
                        order_price=retry_price,
                        is_manual=False,
                        mode=mode,
                        is_market_close=False,
                        single_attempt=True,
                    )
                    order_result = dict(get_current_order_result())
                    order_status = str(order_result.get("status") or "NOT_SENT").upper()
                    order_no = str(order_result.get("order_no") or "").strip()
                    order_orgno = str(order_result.get("order_orgno") or "").strip()

                    if order_status in ("PENDING", "PARTIAL"):
                        if not order_no:
                            log_to_file(
                                f"🛑 [EMA WHIPSAW SELL] {ticker} {order_status}인데 주문번호 없음 "
                                "→ 주문 상태 불명, 중복 매도 방지"
                            )
                            break
                        if not _cancel_ema_whipsaw_sell_order(
                            ticker, mode, order_no, order_orgno
                        ):
                            log_to_file(
                                f"🛑 [EMA WHIPSAW SELL] {ticker} 기존 주문 잔량 취소 미확인 "
                                "→ 새 주문을 내지 않고 자동 SELL 보호 상태 유지"
                            )
                            break
                    elif order_status in ("SUBMISSION_UNKNOWN", "BLOCKED"):
                        log_to_file(
                            f"🛑 [EMA WHIPSAW SELL] {ticker} 주문상태={order_status} "
                            "→ 중복 주문 방지를 위해 가격 재시도 중단"
                        )
                        break
                    elif order_status not in ("FILLED", "REJECTED", "NOT_SENT", "CANCELLED"):
                        log_to_file(
                            f"🛑 [EMA WHIPSAW SELL] {ticker} 미확인 주문상태={order_status} "
                            "→ 가격 재시도 중단"
                        )
                        break

                    # The post-submit snapshot must be newer than the completed submit/cancel action.
                    # The account API is rate-limited to one call per market every 5 seconds.
                    holdings_after, balance_fresh, _after_ts = _ema_whipsaw_refresh_holdings(
                        mode, after_ts=time.time(), timeout_sec=12.0
                    )
                    if not balance_fresh:
                        log_to_file(
                            f"🛑 [EMA WHIPSAW SELL] {mode} {ticker} 잔고 재확인 실패 "
                            "→ 잔여 수량 불명, 추가 주문 중단"
                        )
                        break

                    try:
                        remaining_qty = int(
                            float(((holdings_after.get(ticker) or {}).get("qty", 0)) or 0)
                        )
                    except (TypeError, ValueError, OverflowError):
                        remaining_qty = 0

                    if remaining_qty <= 0:
                        is_flat = True
                        break

                    log_to_file(
                        f"🟡 [EMA WHIPSAW PARTIAL] {mode} {ticker} "
                        f"실제 잔여={remaining_qty}주 확인 | 다음 가격 단계 진행"
                    )

                if is_flat:
                    success_count += 1
                    MANUAL_PROTECTED_TICKERS.discard(ticker)
                    try:
                        arm_reentry_wait(
                            mode,
                            blocked_direction=_ai_norm_direction(
                                LIVE_CONFIG.get("TREND_DIRECTION", LIVE_CONFIG.get("AI_FINAL_DIRECTION", ""))
                            ),
                            ticker=ticker,
                            reason="EMA_WHIPSAW_LIQUIDATION",
                        )
                    except Exception as reentry_error:
                        log_to_file(
                            f"⚠️ [EMA WHIPSAW REENTRY WAIT] {ticker} "
                            f"{type(reentry_error).__name__}: {reentry_error}"
                        )
                else:
                    fail_count += 1
                    remaining_by_ticker[ticker] = {
                        "qty": remaining_qty,
                        "verified": bool(balance_fresh),
                    }
                    log_to_file(
                        f"❌ [EMA WHIPSAW LIQUIDATION] {mode} {ticker} "
                        f"잔여 {remaining_qty}주 청산 미완료"
                    )

    except Exception as balance_error:
        fail_count += 1
        log_to_file(
            f"❌ [EMA WHIPSAW LIQUIDATION] {mode} 잔고/청산 처리 예외 "
            f"{type(balance_error).__name__}: {balance_error}"
        )
        if not remaining_by_ticker:
            remaining_by_ticker = {
                ticker: {"qty": None, "verified": False}
                for ticker in _ema_whipsaw_strategy_tickers(mode)
            }

    pending_map = LIVE_CONFIG.get("EMA520_WHIPSAW_LIQUIDATION_PENDING") or {}
    if not isinstance(pending_map, dict):
        pending_map = {}
    if remaining_by_ticker:
        pending_map[mode] = {
            "mode": mode,
            "tickers": remaining_by_ticker,
            "updated_at": time.time(),
            "bar_key": str(bar_key or ""),
        }
        LIVE_CONFIG["EMA520_WHIPSAW_LIQUIDATION_PENDING"] = pending_map
        LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK"] = True
    else:
        pending_map.pop(mode, None)
        LIVE_CONFIG["EMA520_WHIPSAW_LIQUIDATION_PENDING"] = pending_map
        LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK"] = True  # Keep lock until manual /auto on.

    try:
        save_engine_state()
    except Exception as state_error:
        log_to_file(
            f"⚠️ [EMA WHIPSAW STATE SAVE] {type(state_error).__name__}: {state_error}"
        )

    return {
        "mode": mode,
        "attempted": attempted,
        "success": success_count,
        "failed": fail_count,
        "no_positions": no_positions,
        "remaining": remaining_by_ticker,
    }

from telegram_commands_runtime import install_telegram_commands as _install_telegram_commands
globals().update(_install_telegram_commands(globals()))def telegram_command_thread():
    log_to_file("📱 [TELEGRAM] 대화형 폴링 멀티스레드 가동 시작\n")
    offset = None
    while True:
        try:
            updates = get_telegram_updates(offset)
            for update in updates:
                offset = update["update_id"] + 1
                message = update.get("message", {})
                text = message.get("text", "")
                chat_id = str(message.get("chat", {}).get("id", ""))
                if str(chat_id) == str(CONFIG.get("CHAT_ID")):
                    _previous_manual_command = bool(
                        getattr(_TELEGRAM_THREAD_CONTEXT, "manual_command", False)
                    )
                    _TELEGRAM_THREAD_CONTEXT.manual_command = True
                    try:
                        handle_telegram_command(text, chat_id)
                    finally:
                        _TELEGRAM_THREAD_CONTEXT.manual_command = _previous_manual_command
        except Exception as e:
            log_to_file(f"❌ [TELEGRAM] 폴링 스레드 루프 예외: {e}")
        time.sleep(2)


def _detect_usa_deep_reversal(df: pd.DataFrame, current_signal: str):
    """
    10.06.08: USA 급격한 Deep(급락/급등)을 Major Swing 3M 확정 전 조기 감지.
    정상 추세 판단은 기존 Major Swing 3M이 담당하고,
    아래 5개 조건 중 2개 이상이 완료 1분봉에서 충족되면 반대 방향의 긴급 신호를 반환한다.
    순간 낙폭뿐 아니라 5분/10분 누적 낙폭도 확인해 완만하게 이어지는 급락을 조기에 감지한다.

      1) 최근 1분 변화율: ±0.15%
      2) 최근 3분 변화율: ±0.25%
      3) 직전 10개 완료봉 고점/저점 돌파: ±0.05% buffer

    4) 최근 5분 변화율: USA_DEEP_REVERSAL_5M_PCT (기본 0.60%)
    5) 최근 10분 변화율: USA_DEEP_REVERSAL_10M_PCT (기본 1.20%)

    forming bar는 사용하지 않는다.
    반환값: (signal, reason) 또는 (None, "")
    """
    try:
        if not bool(LIVE_CONFIG.get("USA_DEEP_REVERSAL_ENABLED", True)):
            return None, ""

        direction = str(current_signal or "NEUTRAL").upper().strip()
        if direction not in ("BULLISH", "BEARISH", "NEUTRAL"):
            direction = "NEUTRAL"

        raw = drop_forming_bar(df.copy(), mode="USA") if df is not None else None
        if raw is None or raw.empty or "close" not in raw.columns:
            return None, ""

        cols = ["close"]
        if "high" in raw.columns and "low" in raw.columns:
            cols = ["close", "high", "low"]
        work = raw[cols].copy()
        for col in cols:
            work[col] = pd.to_numeric(work[col], errors="coerce")
        work = work.dropna(subset=["close"])
        if len(work) < 11:
            return None, ""

        latest = float(work["close"].iloc[-1])
        prev1 = float(work["close"].iloc[-2])
        prev3 = float(work["close"].iloc[-4])
        prev5 = float(work["close"].iloc[-6])
        prev10 = float(work["close"].iloc[-11])
        if min(latest, prev1, prev3, prev5, prev10) <= 0:
            return None, ""

        move_1m = (latest / prev1 - 1.0) * 100.0
        move_3m = (latest / prev3 - 1.0) * 100.0
        move_5m = (latest / prev5 - 1.0) * 100.0
        move_10m = (latest / prev10 - 1.0) * 100.0

        lookback = max(
            5,
            int(LIVE_CONFIG.get("USA_DEEP_REVERSAL_LOOKBACK_BARS", 10) or 10),
        )
        prior = work.iloc[-(lookback + 1):-1]
        if len(prior) < 5:
            return None, ""

        buffer_pct = abs(float(
            LIVE_CONFIG.get("USA_DEEP_REVERSAL_BREAK_BUFFER_PCT", 0.05) or 0.05
        ))
        if "high" in prior.columns and "low" in prior.columns:
            prior_high = float(prior["high"].max())
            prior_low = float(prior["low"].min())
        else:
            prior_high = float(prior["close"].max())
            prior_low = float(prior["close"].min())
        bullish_break = latest >= prior_high * (1.0 + buffer_pct / 100.0)
        bearish_break = latest <= prior_low * (1.0 - buffer_pct / 100.0)

        min_1m = abs(float(
            LIVE_CONFIG.get("USA_DEEP_REVERSAL_1M_PCT", 0.15) or 0.15
        ))
        min_3m = abs(float(
            LIVE_CONFIG.get("USA_DEEP_REVERSAL_3M_PCT", 0.25) or 0.25
        ))
        min_5m = abs(float(
            LIVE_CONFIG.get("USA_DEEP_REVERSAL_5M_PCT", 0.60) or 0.60
        ))
        min_10m = abs(float(
            LIVE_CONFIG.get("USA_DEEP_REVERSAL_10M_PCT", 1.20) or 1.20
        ))

        bullish_score = (
            int(move_1m >= min_1m)
            + int(move_3m >= min_3m)
            + int(move_5m >= min_5m)
            + int(move_10m >= min_10m)
            + int(bullish_break)
        )
        bearish_score = (
            int(move_1m <= -min_1m)
            + int(move_3m <= -min_3m)
            + int(move_5m <= -min_5m)
            + int(move_10m <= -min_10m)
            + int(bearish_break)
        )

        signal = None
        score = 0
        if bearish_score >= 2 and direction != "BEARISH":
            signal = "BEARISH"
            score = bearish_score
        elif bullish_score >= 2 and direction != "BULLISH":
            signal = "BULLISH"
            score = bullish_score

        if signal is None:
            # 10.09.07: trigger가 발생하지 않을 때 가격창/점수를 1분마다 파일 로그에 남겨
            # 데이터 지연인지, 변동률 조건 미충족인지 다음 장중 로그로 구분한다.
            diag_now = time.time()
            diag_key = f"_USA_DEEP_REVERSAL_LAST_DIAG_{direction}"
            diag_last = float(LIVE_CONFIG.get(diag_key, 0.0) or 0.0)
            if direction in ("BULLISH", "BEARISH") and diag_now - diag_last >= 60.0:
                LIVE_CONFIG[diag_key] = diag_now
                log_to_file(
                    f"ℹ️ [USA DEEP REVERSAL WATCH] direction={direction} "
                    f"last_bar={work.index[-1]} price={latest:.2f} "
                    f"1m={move_1m:+.2f}% 3m={move_3m:+.2f}% "
                    f"5m={move_5m:+.2f}% 10m={move_10m:+.2f}% "
                    f"break={'Y' if (bearish_break if direction == 'BULLISH' else bullish_break) else 'N'} "
                    f"bearish_score={bearish_score}/5 bullish_score={bullish_score}/5"
                )
            return None, ""

        break_hit = bearish_break if signal == "BEARISH" else bullish_break
        reason = (
            f"🚨 [USA DEEP REVERSAL] {direction} → {signal} | "
            f"1m={move_1m:+.2f}% / 기준={min_1m:.2f}% | "
            f"3m={move_3m:+.2f}%/{min_3m:.2f}% | "
            f"5m={move_5m:+.2f}%/{min_5m:.2f}% | "
            f"10m={move_10m:+.2f}%/{min_10m:.2f}% | "
            f"Break={'Y' if break_hit else 'N'} | "
            f"조건={score}/5 | 완료 1분봉 조기감지"
        )
        return signal, reason
    except Exception as e:
        log_to_file(
            f"⚠️ [USA DEEP REVERSAL] 감지 오류: {type(e).__name__}: {e}"
        )
        return None, ""





def _detect_kor_early_structure_reversal(
    df: pd.DataFrame,
    current_signal: str,
    previous_signal: str = "NEUTRAL",
):
    """
    10.07.02: KOR EARLY STRUCTURE REVERSAL.

    목적:
      - 기존 Major Swing 3M이 충분히 큰 swing을 기다리는 동안 발생하는
        V자/단기 추세 전환을 1분 완료봉 구조로 먼저 포착한다.
      - 단순 1~3분 급등/급락만으로 방향을 뒤집지 않는다.

    BULLISH:
      1) 최근 확정 pivot low가 형성되고,
      2) pivot 이후 higher-low 성격을 유지하며,
      3) pivot 이후 단기 고점/BOS를 종가가 돌파하고,
      4) 최근 3분 또는 5분 모멘텀이 최소 기준을 충족하며,
      5) EMA20 slope가 급격한 하락이 아니면
         BEARISH/NEUTRAL → BULLISH 후보를 반환한다.

    BEARISH:
      위 조건의 완전 대칭.

    forming bar는 사용하지 않는다.
    반환값: (signal, reason) 또는 (None, "").
    """
    try:
        if not bool(LIVE_CONFIG.get("KOR_EARLY_STRUCTURE_ENABLED", True)):
            return None, ""

        current = str(current_signal or "NEUTRAL").upper().strip()
        previous = str(previous_signal or "NEUTRAL").upper().strip()
        if current not in ("BULLISH", "BEARISH", "NEUTRAL"):
            current = "NEUTRAL"
        if previous not in ("BULLISH", "BEARISH", "NEUTRAL"):
            previous = "NEUTRAL"

        # 이미 같은 방향이면 재신호하지 않는다.
        if current == previous and current in ("BULLISH", "BEARISH"):
            return None, ""

        raw = drop_forming_bar(df.copy(), mode="KOR") if df is not None else None
        if raw is None or raw.empty:
            return None, ""

        c_col = next((x for x in ("stck_prpr", "close") if x in raw.columns), None)
        h_col = next((x for x in ("stck_hgpr", "high") if x in raw.columns), None)
        l_col = next((x for x in ("stck_lwpr", "low") if x in raw.columns), None)
        if c_col is None:
            return None, ""

        work = pd.DataFrame({
            "close": pd.to_numeric(raw[c_col], errors="coerce"),
            "high": (
                pd.to_numeric(raw[h_col], errors="coerce")
                if h_col else pd.to_numeric(raw[c_col], errors="coerce")
            ),
            "low": (
                pd.to_numeric(raw[l_col], errors="coerce")
                if l_col else pd.to_numeric(raw[c_col], errors="coerce")
            ),
        }).dropna(subset=["close", "high", "low"])

        if len(work) < 10:
            return None, ""

        left = max(1, int(LIVE_CONFIG.get("KOR_EARLY_STRUCTURE_PIVOT_LEFT", 2) or 2))
        right = max(1, int(LIVE_CONFIG.get("KOR_EARLY_STRUCTURE_PIVOT_RIGHT", 2) or 2))
        lookback = max(
            left + right + 3,
            int(LIVE_CONFIG.get("KOR_EARLY_STRUCTURE_LOOKBACK_BARS", 12) or 12),
        )

        # 최근 완료봉을 기준으로 pivot 후보를 찾는다.
        # 마지막 right개는 pivot이 아직 확정되지 않은 구간이므로 제외한다.
        pivot_end = len(work) - right
        pivot_start = max(left, pivot_end - lookback)
        if pivot_end <= pivot_start:
            return None, ""

        highs = []
        lows = []
        for i in range(pivot_start, pivot_end):
            lo = float(work["low"].iloc[i])
            hi = float(work["high"].iloc[i])
            left_lows = work["low"].iloc[i-left:i]
            right_lows = work["low"].iloc[i+1:i+1+right]
            left_highs = work["high"].iloc[i-left:i]
            right_highs = work["high"].iloc[i+1:i+1+right]

            if len(left_lows) == left and len(right_lows) == right:
                if lo <= float(left_lows.min()) and lo <= float(right_lows.min()):
                    lows.append((i, lo))
            if len(left_highs) == left and len(right_highs) == right:
                if hi >= float(left_highs.max()) and hi >= float(right_highs.max()):
                    highs.append((i, hi))

        if not lows or not highs:
            return None, ""

        latest_idx = len(work) - 1
        latest_close = float(work["close"].iloc[latest_idx])
        if latest_close <= 0:
            return None, ""

        latest_low_i, latest_low = lows[-1]
        latest_high_i, latest_high = highs[-1]

        # 현재 반대 추세의 초기 반전은 가장 최근 pivot을 기준으로 판단한다.
        bull_pivot = latest_low_i
        bear_pivot = latest_high_i

        # pivot 이후 실제로 반대 방향 구조가 만들어졌는지 확인.
        bull_after = work.iloc[bull_pivot + 1:latest_idx + 1]
        bear_after = work.iloc[bear_pivot + 1:latest_idx + 1]
        if bull_after.empty or bear_after.empty:
            return None, ""

        bull_break_level = float(bull_after["high"].iloc[:-1].max()) if len(bull_after) > 1 else latest_low
        bear_break_level = float(bear_after["low"].iloc[:-1].min()) if len(bear_after) > 1 else latest_high

        # 최근 pivot이 너무 오래된 경우에는 'early' 신호가 아니다.
        bull_age = latest_idx - bull_pivot
        bear_age = latest_idx - bear_pivot
        max_age = lookback
        if bull_age > max_age:
            bull_pivot = None
        if bear_age > max_age:
            bear_pivot = None

        buffer_pct = abs(float(
            LIVE_CONFIG.get("KOR_EARLY_STRUCTURE_BREAK_BUFFER_PCT", 0.02) or 0.02
        ))
        min_1m = abs(float(
            LIVE_CONFIG.get("KOR_EARLY_STRUCTURE_MIN_1M_PCT", 0.05) or 0.05
        ))
        min_3m = abs(float(
            LIVE_CONFIG.get("KOR_EARLY_STRUCTURE_MIN_3M_PCT", 0.10) or 0.10
        ))
        min_5m = abs(float(
            LIVE_CONFIG.get("KOR_EARLY_STRUCTURE_MIN_5M_PCT", 0.15) or 0.15
        ))

        move_1m = (
            (latest_close / float(work["close"].iloc[-2]) - 1.0) * 100.0
            if len(work) >= 2 and float(work["close"].iloc[-2]) > 0
            else None
        )
        move_3m = (
            (latest_close / float(work["close"].iloc[-4]) - 1.0) * 100.0
            if len(work) >= 4 and float(work["close"].iloc[-4]) > 0
            else None
        )
        move_5m = (
            (latest_close / float(work["close"].iloc[-6]) - 1.0) * 100.0
            if len(work) >= 6 and float(work["close"].iloc[-6]) > 0
            else None
        )

        ema_slope = None
        if len(work) >= 23:
            ema20 = work["close"].ewm(span=20, adjust=False).mean()
            lb = 3
            prev_ema = float(ema20.iloc[-1-lb])
            now_ema = float(ema20.iloc[-1])
            if prev_ema > 0:
                ema_slope = (now_ema / prev_ema - 1.0) * 100.0

        ema_min = float(
            LIVE_CONFIG.get("KOR_EARLY_STRUCTURE_EMA_SLOPE_MIN_PCT", -0.03) or -0.03
        )

        bullish_bos = (
            bull_pivot is not None
            and len(bull_after) >= 2
            and latest_close >= bull_break_level * (1.0 + buffer_pct / 100.0)
        )
        bearish_bos = (
            bear_pivot is not None
            and len(bear_after) >= 2
            and latest_close <= bear_break_level * (1.0 - buffer_pct / 100.0)
        )

        bull_momentum = (
            int(move_1m is not None and move_1m >= min_1m)
            + int(move_3m is not None and move_3m >= min_3m)
            + int(move_5m is not None and move_5m >= min_5m)
        )
        bear_momentum = (
            int(move_1m is not None and move_1m <= -min_1m)
            + int(move_3m is not None and move_3m <= -min_3m)
            + int(move_5m is not None and move_5m <= -min_5m)
        )

        bull_ema_ok = ema_slope is None or ema_slope >= ema_min
        bear_ema_ok = ema_slope is None or ema_slope <= -ema_min

        # 현재/직전 방향이 반대일 때만 EARLY가 실제 방향을 바꾼다.
        allow_bull = previous != "BULLISH" and current != "BULLISH"
        allow_bear = previous != "BEARISH" and current != "BEARISH"

        signal = None
        score = 0
        if allow_bull and bullish_bos and bull_momentum >= 1 and bull_ema_ok:
            signal = "BULLISH"
            score = 2 + bull_momentum + int(ema_slope is not None and ema_slope >= 0)
        elif allow_bear and bearish_bos and bear_momentum >= 1 and bear_ema_ok:
            signal = "BEARISH"
            score = 2 + bear_momentum + int(ema_slope is not None and ema_slope <= 0)

        if signal is None:
            return None, ""

        pivot_price = latest_low if signal == "BULLISH" else latest_high
        break_level = bull_break_level if signal == "BULLISH" else bear_break_level
        age = bull_age if signal == "BULLISH" else bear_age
        momentum_text = (
            f"1m={move_1m:+.2f}% 3m={move_3m:+.2f}% 5m={move_5m:+.2f}%"
            if move_1m is not None and move_3m is not None and move_5m is not None
            else "모멘텀=NA"
        )
        reason = (
            f"⚡ [KOR EARLY STRUCTURE] {previous}/{current} → {signal} | "
            f"Pivot={'L' if signal == 'BULLISH' else 'H'} {pivot_price:.2f} | "
            f"BOS={break_level:.2f} → {latest_close:.2f} | "
            f"{momentum_text} | EMA20 slope="
            f"{(f'{ema_slope:+.3f}%' if ema_slope is not None else 'NA')} | "
            f"조건={score} | 완료 1분봉"
        )
        return signal, reason

    except Exception as e:
        log_to_file(
            f"⚠️ [KOR EARLY STRUCTURE] 감지 오류: {type(e).__name__}: {e}"
        )
        return None, ""


def _detect_kor_deep_reversal(df: pd.DataFrame, current_signal: str):
    """
    10.06.09: KOR 급격한 Deep + 개장 후 지속 하락/상승 추세 조기 감지.

    급변:
      1) 최근 1분 변화율 ±0.15%
      2) 최근 3분 변화율 ±0.25%
      3) 직전 10개 완료봉 고점/저점 돌파
    위 3개 중 2개 이상이면 긴급 방향신호.

    초기 NEUTRAL:
      - 최근 5분/15분 수익률
      - EMA20 기울기
    가 동시에 같은 방향이면 Major Swing 구조가 완성되기 전에도
    초기 방향을 잡는다.

    forming bar는 사용하지 않는다.
    반환값: (signal, reason) 또는 (None, "")
    """
    try:
        if not bool(LIVE_CONFIG.get("KOR_DEEP_REVERSAL_ENABLED", True)):
            return None, ""

        direction = str(current_signal or "NEUTRAL").upper().strip()
        if direction not in ("BULLISH", "BEARISH", "NEUTRAL"):
            direction = "NEUTRAL"

        raw = drop_forming_bar(df.copy(), mode="KOR") if df is not None else None
        if raw is None or len(raw) < 6:
            return None, ""

        c_col = next((x for x in ("stck_prpr", "close") if x in raw.columns), None)
        h_col = next((x for x in ("stck_hgpr", "high") if x in raw.columns), None)
        l_col = next((x for x in ("stck_lwpr", "low") if x in raw.columns), None)
        if c_col is None:
            return None, ""

        work = pd.DataFrame({
            "close": pd.to_numeric(raw[c_col], errors="coerce"),
            "high": pd.to_numeric(raw[h_col], errors="coerce") if h_col else pd.to_numeric(raw[c_col], errors="coerce"),
            "low": pd.to_numeric(raw[l_col], errors="coerce") if l_col else pd.to_numeric(raw[c_col], errors="coerce"),
        }).dropna(subset=["close"])

        if len(work) < 6:
            return None, ""

        latest = float(work["close"].iloc[-1])
        prev1 = float(work["close"].iloc[-2])
        prev3 = float(work["close"].iloc[-4])
        if min(latest, prev1, prev3) <= 0:
            return None, ""

        move_1m = (latest / prev1 - 1.0) * 100.0
        move_3m = (latest / prev3 - 1.0) * 100.0

        five_pct = None
        fifteen_pct = None
        if len(work) >= 7:
            base5 = float(work["close"].iloc[-6])
            if base5 > 0:
                five_pct = (latest / base5 - 1.0) * 100.0
        if len(work) >= 17:
            base15 = float(work["close"].iloc[-16])
            if base15 > 0:
                fifteen_pct = (latest / base15 - 1.0) * 100.0

        ema_slope = None
        if len(work) >= 23:
            lb = max(1, int(LIVE_CONFIG.get("KOR_DEEP_REVERSAL_EMA_SLOPE_LOOKBACK", 3) or 3))
            ema20 = work["close"].ewm(span=20, adjust=False).mean()
            now_ema = float(ema20.iloc[-1])
            prev_ema = float(ema20.iloc[-1 - lb])
            if prev_ema > 0:
                ema_slope = (now_ema / prev_ema - 1.0) * 100.0

        lookback = max(
            5,
            int(LIVE_CONFIG.get("KOR_DEEP_REVERSAL_LOOKBACK_BARS", 10) or 10),
        )
        prior = work.iloc[-(lookback + 1):-1]
        if len(prior) < 5:
            return None, ""

        buffer_pct = abs(float(
            LIVE_CONFIG.get("KOR_DEEP_REVERSAL_BREAK_BUFFER_PCT", 0.0) or 0.0
        ))
        prior_high = float(prior["high"].max())
        prior_low = float(prior["low"].min())
        bullish_break = latest >= prior_high * (1.0 + buffer_pct / 100.0)
        bearish_break = latest <= prior_low * (1.0 - buffer_pct / 100.0)

        min_1m = abs(float(LIVE_CONFIG.get("KOR_DEEP_REVERSAL_1M_PCT", 0.15) or 0.15))
        min_3m = abs(float(LIVE_CONFIG.get("KOR_DEEP_REVERSAL_3M_PCT", 0.25) or 0.25))
        bear_score = int(move_1m <= -min_1m) + int(move_3m <= -min_3m) + int(bearish_break)
        bull_score = int(move_1m >= min_1m) + int(move_3m >= min_3m) + int(bullish_break)

        signal = None
        score = 0
        source = ""
        if bear_score >= 2 and direction != "BEARISH":
            signal = "BEARISH"
            score = bear_score
            source = "KOR_DEEP_REVERSAL_1M3M"
        elif bull_score >= 2 and direction != "BULLISH":
            signal = "BULLISH"
            score = bull_score
            source = "KOR_DEEP_REVERSAL_1M3M"

        # 급변이 아니어도 개장 후 명확한 지속추세가 있으면 NEUTRAL을 끝낸다.
        if signal is None and direction == "NEUTRAL":
            sustained5 = abs(float(LIVE_CONFIG.get("KOR_DEEP_REVERSAL_SUSTAINED_5M_PCT", 0.30) or 0.30))
            sustained15 = abs(float(LIVE_CONFIG.get("KOR_DEEP_REVERSAL_SUSTAINED_15M_PCT", 0.50) or 0.50))
            if (
                five_pct is not None
                and fifteen_pct is not None
                and ema_slope is not None
                and five_pct <= -sustained5
                and fifteen_pct <= -sustained15
                and ema_slope < 0
            ):
                signal = "BEARISH"
                score = 3
                source = "KOR_DEEP_REVERSAL_SUSTAINED"
            elif (
                five_pct is not None
                and fifteen_pct is not None
                and ema_slope is not None
                and five_pct >= sustained5
                and fifteen_pct >= sustained15
                and ema_slope > 0
            ):
                signal = "BULLISH"
                score = 3
                source = "KOR_DEEP_REVERSAL_SUSTAINED"

        if signal is None:
            return None, ""

        reason = (
            f"🚨 [KOR DEEP REVERSAL] {direction} → {signal} | "
            f"1m={move_1m:+.2f}% / 3m={move_3m:+.2f}% | "
            f"5m={(f'{five_pct:+.2f}%' if five_pct is not None else 'NA')} / "
            f"15m={(f'{fifteen_pct:+.2f}%' if fifteen_pct is not None else 'NA')} | "
            f"EMA20 slope={(f'{ema_slope:+.3f}%' if ema_slope is not None else 'NA')} | "
            f"조건={score}/3 | source={source} | 완료 1분봉"
        )
        return signal, reason
    except Exception as e:
        log_to_file(f"⚠️ [KOR DEEP REVERSAL] 감지 오류: {type(e).__name__}: {e}")
        return None, ""



def _latest_completed_1m_bar_cache_key(df: pd.DataFrame, mode: str) -> str:
    """Return the timestamp key of the newest completed source 1-minute candle."""
    if df is None or getattr(df, "empty", True):
        return ""
    try:
        completed = drop_forming_bar(df.copy(), mode=mode)
        if completed is None or completed.empty:
            return ""
        last = completed.iloc[-1]

        if "minute_key" in completed.columns:
            digits = "".join(ch for ch in str(last.get("minute_key") or "") if ch.isdigit())[:12]
            if len(digits) == 12:
                return digits

        if "stck_bsop_date" in completed.columns and "stck_cntg_hour" in completed.columns:
            date_digits = "".join(ch for ch in str(last.get("stck_bsop_date") or "") if ch.isdigit())[:8]
            time_digits = "".join(ch for ch in str(last.get("stck_cntg_hour") or "") if ch.isdigit())[:4]
            if len(date_digits) == 8 and len(time_digits) == 4:
                return date_digits + time_digits

        if "datetime" in completed.columns:
            stamp = pd.to_datetime(last.get("datetime"), errors="coerce")
            if not pd.isna(stamp):
                return pd.Timestamp(stamp).strftime("%Y%m%d%H%M")

        if isinstance(completed.index, pd.DatetimeIndex):
            stamp = pd.Timestamp(completed.index[-1])
            if not pd.isna(stamp):
                return stamp.strftime("%Y%m%d%H%M")
    except Exception as exc:
        log_event_keepalive(
            "QUANT_COMPLETED_BAR_KEY_ERROR",
            f"⚠️ [QUANT BAR KEY] 완료봉 식별 실패: {type(exc).__name__}: {exc}",
            interval_sec=300,
        )
    return ""



# ==============================================================================
# 11.26.13: KOR-only opening-range / VWAP strategy
# ==============================================================================
def _kor_vwap_state_load():
    global KOR_VWAP_STATE
    with KOR_VWAP_STATE_LOCK:
        if isinstance(KOR_VWAP_STATE, dict):
            return KOR_VWAP_STATE
        try:
            if os.path.exists(KOR_VWAP_STATE_PATH):
                with open(KOR_VWAP_STATE_PATH, "r", encoding="utf-8") as handle:
                    loaded = json.load(handle)
                if not isinstance(loaded, dict):
                    raise ValueError("state root is not an object")
                state = kor_vwap_default_state()
                state.update(loaded)
                for key in ("minute_bars", "flow_history", "fx_points"):
                    if not isinstance(state.get(key), list):
                        state[key] = []
                KOR_VWAP_STATE = state
            else:
                KOR_VWAP_STATE = kor_vwap_default_state()
        except Exception as exc:
            KOR_VWAP_STATE = kor_vwap_default_state()
            KOR_VWAP_STATE["state_load_error"] = True
            log_to_file(
                f"⚠️ [KOR VWAP STATE] 상태 파일 읽기 실패 — 신규 진입 차단 "
                f"| {type(exc).__name__}: {exc}"
            )
        return KOR_VWAP_STATE


def _kor_vwap_state_save(force=False):
    state = _kor_vwap_state_load()
    now_ts = time.time()
    if not force and now_ts - float(state.get("last_save_ts", 0) or 0) < 20.0:
        return True
    try:
        os.makedirs(os.path.dirname(KOR_VWAP_STATE_PATH), exist_ok=True)
        state["last_save_ts"] = now_ts
        temp_path = KOR_VWAP_STATE_PATH + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2, default=str)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, KOR_VWAP_STATE_PATH)
        return True
    except Exception as exc:
        log_to_file(
            f"⚠️ [KOR VWAP STATE] 상태 저장 실패 "
            f"| {type(exc).__name__}: {exc}"
        )
        return False


def _kor_vwap_fetch_investor_row(market_code, sector_code):
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-investor-time-by-market"
    headers = build_headers("FHPTJ04030000")
    if not headers:
        return None
    params = {
        "FID_INPUT_ISCD": str(market_code),
        "FID_INPUT_ISCD_2": str(sector_code),
    }
    response = kis_request(
        "GET", url, headers=headers, params=params, timeout=6
    ).json()
    if str(response.get("rt_cd") or "") != "0":
        raise ValueError(
            f"investor time API {market_code}/{sector_code}: "
            f"{response.get('msg_cd')} {response.get('msg1')}"
        )
    output = response.get("output") or []
    if isinstance(output, dict):
        return output if output else None
    if isinstance(output, list):
        for row in output:
            if isinstance(row, dict) and row:
                return row
    return None


def _kor_vwap_fetch_program_flow():
    """Return only an explicit total row; do not sum investor rows or infer a total."""
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/investor-program-trade-today"
    headers = build_headers("HHPPG046600C1")
    if not headers:
        return None
    response = kis_request(
        "GET", url, headers=headers,
        params={"MRKT_DIV_CLS_CODE": "1"}, timeout=6
    ).json()
    if str(response.get("rt_cd") or "") != "0":
        raise ValueError(
            f"program flow API: {response.get('msg_cd')} {response.get('msg1')}"
        )
    rows = response.get("output1") or []
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list) or not rows:
        return None
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("invr_cls_code") or "").strip().upper()
        name = str(row.get("invr_cls_name") or "").strip()
        if "전체" in name or code in ("0", "00", "0000", "ALL", "TOTAL"):
            value = _safe_float(row.get("all_ntby_amt"), None)
            if value is not None:
                return float(value)
    if len(rows) == 1 and isinstance(rows[0], dict):
        value = _safe_float(rows[0].get("all_ntby_amt"), None)
        return float(value) if value is not None else None
    return None


def _kor_vwap_collect_flow(force=False):
    state = _kor_vwap_state_load()
    now_ts = time.time()
    interval = max(
        60.0,
        _safe_float(LIVE_CONFIG.get("KOR_VWAP_FLOW_POLL_SEC"), 180.0),
    )
    last_poll = float(state.get("flow_last_poll_ts", 0.0) or 0.0)
    history = state.get("flow_history") or []
    if not force and now_ts - last_poll < interval:
        return history[-1] if history else None

    state["flow_last_poll_ts"] = now_ts
    if "openapivts" in str(CONFIG.get("URL_BASE") or "").lower():
        state["flow_status"] = "MOCK_UNSUPPORTED"
        log_event_keepalive(
            "KOR_VWAP_FLOW_MOCK_UNSUPPORTED",
            "⚠️ [KOR VWAP FLOW] KIS 모의투자 환경은 투자자별 선물/현물 수급 표본을 지원하지 않음 "
            "| 실전 API 수급 확인 전까지 신규 진입 근거로 사용하지 않음",
            interval_sec=600,
        )
        return None

    futures_row = None
    spot_row = None
    program_amount = None
    errors = []
    try:
        # K2I/F001 = KOSPI200 futures; KSP/0001 = KOSPI composite spot market.
        futures_row = _kor_vwap_fetch_investor_row("K2I", "F001")
    except Exception as exc:
        errors.append(f"선물:{type(exc).__name__}:{str(exc)[:100]}")
    try:
        spot_row = _kor_vwap_fetch_investor_row("KSP", "0001")
    except Exception as exc:
        errors.append(f"현물:{type(exc).__name__}:{str(exc)[:100]}")
    try:
        program_amount = _kor_vwap_fetch_program_flow()
    except Exception as exc:
        errors.append(f"프로그램:{type(exc).__name__}:{str(exc)[:100]}")

    def _field(row, key):
        if not isinstance(row, dict):
            return None
        return _safe_float(row.get(key), None)

    futures_foreign = _field(futures_row, "frgn_ntby_qty")
    spot_foreign = _field(spot_row, "frgn_ntby_qty")
    sample = {
        "timestamp": now_ts,
        "futures_foreign_net_qty": futures_foreign,
        "futures_foreign_net_amount": _field(futures_row, "frgn_ntby_tr_pbmn"),
        "futures_institution_net_qty": _field(futures_row, "orgn_ntby_qty"),
        "futures_individual_net_qty": _field(futures_row, "prsn_ntby_qty"),
        "spot_foreign_net_qty": spot_foreign,
        "spot_institution_net_qty": _field(spot_row, "orgn_ntby_qty"),
        "spot_individual_net_qty": _field(spot_row, "prsn_ntby_qty"),
        "program_net_buy_amt": program_amount,
        "futures_ok": futures_foreign is not None,
        "spot_ok": spot_foreign is not None,
        "program_ok": program_amount is not None,
        "errors": errors,
    }
    if sample["futures_ok"] or sample["spot_ok"] or sample["program_ok"]:
        history = state.get("flow_history")
        if not isinstance(history, list):
            history = []
        history.append(sample)
        state["flow_history"] = history[-120:]
        state["flow_status"] = (
            "READY" if sample["futures_ok"] and sample["spot_ok"] else "PARTIAL"
        )
        log_to_file(
            "📡 [KOR VWAP FLOW] 수급 표본 저장 "
            f"| futures_foreign={sample['futures_foreign_net_qty']} "
            f"| futures_institution={sample['futures_institution_net_qty']} "
            f"| spot_foreign={sample['spot_foreign_net_qty']} "
            f"| spot_institution={sample['spot_institution_net_qty']} "
            f"| program={sample['program_net_buy_amt']} "
            f"| errors={','.join(errors) or '-'}"
        )
        _kor_vwap_state_save(force=True)
        return sample

    state["flow_status"] = "DATA_UNAVAILABLE"
    log_event_keepalive(
        "KOR_VWAP_FLOW_UNAVAILABLE",
        "⚠️ [KOR VWAP FLOW] 외국인 선물/현물·프로그램 수급 표본을 받지 못함 "
        f"| errors={','.join(errors) or '빈 응답'} | 수급 기반 신규진입 보류",
        interval_sec=180,
    )
    return None


def _kor_vwap_fetch_usdkrw_state(force=False):
    """Yahoo KRW=X intraday points are context only; stale/missing quotes fail closed."""
    state = _kor_vwap_state_load()
    now_ts = time.time()
    interval = max(
        30.0,
        _safe_float(LIVE_CONFIG.get("KOR_VWAP_FX_POLL_SEC"), 60.0),
    )
    last_poll = float(state.get("fx_last_poll_ts", 0.0) or 0.0)
    points = state.get("fx_points") or []
    if not force and points and now_ts - last_poll < interval:
        return kor_vwap_analyze_usdkrw_series(
            points,
            now_ts=now_ts,
            max_age_sec=_safe_float(LIVE_CONFIG.get("KOR_VWAP_FX_MAX_AGE_SEC"), 300.0),
        )
    state["fx_last_poll_ts"] = now_ts
    try:
        response = requests.get(
            "https://query1.finance.yahoo.com/v8/finance/chart/KRW=X",
            params={"range": "1d", "interval": "1m"},
            headers={"User-Agent": "Mozilla/5.0 Snowball/11.26.13"},
            timeout=(4, 8),
        )
        response.raise_for_status()
        payload = response.json()
        result = ((payload.get("chart") or {}).get("result") or [None])[0]
        if not isinstance(result, dict):
            raise ValueError("Yahoo FX chart result missing")
        timestamps = result.get("timestamp") or []
        quote_rows = (((result.get("indicators") or {}).get("quote") or [{}])[0] or {})
        closes = quote_rows.get("close") or []
        new_points = []
        for timestamp, close in zip(timestamps, closes):
            value = _safe_float(close, None)
            if value is not None and value > 0:
                new_points.append({"timestamp": float(timestamp), "close": float(value)})
        if not new_points:
            raise ValueError("Yahoo FX chart returned no valid close points")
        state["fx_points"] = new_points[-180:]
        fx = kor_vwap_analyze_usdkrw_series(
            state["fx_points"],
            now_ts=now_ts,
            max_age_sec=_safe_float(LIVE_CONFIG.get("KOR_VWAP_FX_MAX_AGE_SEC"), 300.0),
        )
        _kor_vwap_state_save(force=True)
        return fx
    except Exception as exc:
        log_event_keepalive(
            "KOR_VWAP_FX_ERROR",
            f"⚠️ [KOR VWAP FX] USD/KRW 1분 데이터 조회 실패 "
            f"| {type(exc).__name__}: {exc} | 환율 점수 미반영",
            interval_sec=300,
        )
        return {
            "status": "DATA_WAIT", "down_stable": False, "up_stable": False,
            "last": None, "reason": type(exc).__name__,
        }


def _kor_vwap_fetch_daily_range_avg(session_date):
    cache = KOR_VWAP_DAILY_RANGE_CACHE.get(str(session_date))
    if isinstance(cache, dict) and cache.get("value") is not None:
        return float(cache["value"])
    try:
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-daily-price"
        headers = build_headers("FHKST01010400")
        if not headers:
            return None
        params = {
            "FID_COND_MRKT_DIV_CODE": "J",
            "FID_INPUT_ISCD": KOR_LEV,
            "FID_PERIOD_DIV_CODE": "D",
            "FID_ORG_ADJ_PRC": "0",
        }
        response = kis_request(
            "GET", url, headers=headers, params=params, timeout=6
        ).json()
        if str(response.get("rt_cd") or "") != "0":
            raise ValueError(f"{response.get('msg_cd')} {response.get('msg1')}")
        rows = response.get("output") or []
        if isinstance(rows, dict):
            rows = [rows]
        today_key = str(session_date).replace("-", "")
        valid = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            date_key = str(row.get("stck_bsop_date") or "").strip()
            if not date_key or date_key >= today_key:
                continue
            high = _safe_float(row.get("stck_hgpr"), 0.0)
            low = _safe_float(row.get("stck_lwpr"), 0.0)
            close = _safe_float(row.get("stck_clpr") or row.get("stck_prpr"), 0.0)
            if high > low > 0 and close > 0:
                valid.append((date_key, (high - low) / close * 100.0))
        valid.sort(key=lambda item: item[0], reverse=True)
        selected = [value for _, value in valid[:5]]
        if len(selected) < 5:
            raise ValueError(f"최근 완료 일봉 부족 ({len(selected)}/5)")
        average = sum(selected) / len(selected)
        KOR_VWAP_DAILY_RANGE_CACHE[str(session_date)] = {
            "value": average, "timestamp": time.time()
        }
        return average
    except Exception as exc:
        log_event_keepalive(
            "KOR_VWAP_DAILY_RANGE_UNAVAILABLE",
            f"⚠️ [KOR VWAP ATR] 최근 5일 평균 일중범위 조회 실패 "
            f"| {type(exc).__name__}: {exc} | 신규진입 보류",
            interval_sec=300,
        )
        return None


def _kor_vwap_send(message):
    text = str(message or "").strip()
    if not text:
        return False
    log_to_file(text.replace("\n", " | "))
    try:
        return bool(send_telegram_message(text, apply_direction_light=False))
    except Exception as exc:
        log_to_file(
            f"⚠️ [KOR VWAP TELEGRAM] 전송 실패 "
            f"| {type(exc).__name__}: {exc}"
        )
        return False


def _kor_vwap_10_30_report(now, market):
    state = _kor_vwap_state_load()
    session_date = now.strftime("%Y-%m-%d")
    previous_flow = None
    history_before = list(state.get("flow_history") or [])
    cutoff_ts = now.replace(hour=10, minute=30, second=0, microsecond=0).timestamp()
    before_samples = [
        item for item in history_before
        if isinstance(item, dict)
        and _safe_float(item.get("timestamp"), cutoff_ts) < cutoff_ts
    ]
    if before_samples:
        previous_flow = before_samples[-1]

    _kor_vwap_collect_flow(force=True)
    history = list(state.get("flow_history") or [])
    current_flow = history[-1] if history else None
    if previous_flow is None and len(history) >= 2:
        previous_flow = history[-2]

    fx = _kor_vwap_fetch_usdkrw_state(force=True)
    result = kor_vwap_score_1030_recommendation(
        market, current_flow, previous_flow, fx
    )
    try:
        sample_age = (
            time.time() - float(current_flow.get("timestamp") or 0.0)
            if isinstance(current_flow, dict) else 1e12
        )
        previous_ts = (
            float(previous_flow.get("timestamp") or 0.0)
            if isinstance(previous_flow, dict) else 0.0
        )
    except (TypeError, ValueError):
        sample_age, previous_ts = 1e12, 0.0
    current_ts = (
        _safe_float(current_flow.get("timestamp"), 0.0)
        if isinstance(current_flow, dict) else 0.0
    )
    flow_fresh = bool(
        isinstance(current_flow, dict)
        and current_ts >= cutoff_ts
        and sample_age <= 240.0
        and current_flow.get("futures_ok")
        and current_flow.get("spot_ok")
    )
    previous_ready = bool(previous_ts > 0 and previous_ts < cutoff_ts)
    if (
        not market.get("ready")
        or not flow_fresh
        or not previous_ready
        or fx.get("status") != "READY"
    ):
        result["direction"] = "WAIT"
        result["conclusion"] = (
            "관망 — 10:30 이전 비교 수급 또는 최신 현물·선물·환율·가격 데이터 미확인"
        )
        result["confidence"] = 0
        result["reasons"] = list(result.get("reasons") or []) + [
            "핵심 데이터 신선도 또는 10:30 이전 비교 표본 부족"
        ]

    direction = result.get("direction")
    target = (
        "KODEX 200 (069500)" if direction == "KODEX200"
        else "KODEX 인버스 (114800)" if direction == "KODEX_INVERSE"
        else "관망"
    )

    def _net_text(flow, field, unit=""):
        if not isinstance(flow, dict):
            return "확인 불가"
        value = _safe_float(flow.get(field), None)
        if value is None:
            return "확인 불가"
        return f"{value:+,.0f}{unit}"

    futures_foreign_text = _net_text(current_flow, "futures_foreign_net_qty", " 계약")
    futures_inst_text = _net_text(current_flow, "futures_institution_net_qty", " 계약")
    futures_individual_text = _net_text(current_flow, "futures_individual_net_qty", " 계약")
    spot_foreign_text = _net_text(current_flow, "spot_foreign_net_qty", "주")
    spot_inst_text = _net_text(current_flow, "spot_institution_net_qty", "주")
    spot_individual_text = _net_text(current_flow, "spot_individual_net_qty", "주")
    program_text = (
        f"{_safe_float(current_flow.get('program_net_buy_amt'), 0):+,.0f} (API 원본 단위)"
        if isinstance(current_flow, dict) and current_flow.get("program_ok")
        else "전체 순매수 행 확인 불가"
    )
    fx_rate = _safe_float(fx.get("last"), None)
    fx_text = (
        f"₩{fx_rate:,.2f} | 15분 {fx.get('change_15m_pct', 0):+.3f}% "
        f"| 최근 5분 범위 {fx.get('range_5m_pct', 0):.3f}%"
        if fx_rate is not None and fx.get("status") == "READY"
        else "데이터 미확인/지연"
    )
    market_text = (
        f"종가 ₩{market.get('last_close'):,.0f} | VWAP ₩{market.get('vwap'):,.1f} "
        f"| OR_High ₩{market.get('opening_range_high'):,.0f}"
        if market.get("ready") else "개장 이후 VWAP/OR 데이터 부족 또는 지연"
    )
    actors = ", ".join(result.get("actors") or []) or "주도 주체 판별 불가"
    reasons_text = "\n".join(f"  • {item}" for item in (result.get("reasons") or []))
    message = (
        f"🧭 [KOR 10:30 수급·환율 판단] {now.strftime('%Y-%m-%d %H:%M:%S')} KST\n"
        f"• 추천: {target}\n"
        f"• 판단: {result.get('conclusion')}\n"
        f"• KOSPI200 선물 외국인 순매수: {futures_foreign_text}\n"
        f"• KOSPI200 선물 기관 순매수: {futures_inst_text}\n"
        f"• KOSPI200 선물 개인 순매수: {futures_individual_text}\n"
        f"• KOSPI 현물 외국인 순매수: {spot_foreign_text}\n"
        f"• KOSPI 현물 기관 순매수: {spot_inst_text}\n"
        f"• KOSPI 현물 개인 순매수: {spot_individual_text}\n"
        f"• 프로그램 전체 순매수: {program_text}\n"
        f"• 원·달러: {fx_text}\n"
        f"• KODEX200 가격/VWAP/OR: {market_text}\n"
        f"• 관측된 매매 주체: {actors}\n"
        f"• 환율 해석: {result.get('fx_actor_note')}\n"
        f"• 근거:\n{reasons_text}\n"
        f"• 상승 점수 {result.get('bull_score', 0)} / 하락 점수 {result.get('bear_score', 0)}\n"
        "• 10:30 국장 당일 유일 방향 판단입니다. /auto ON 및 주문 안전조건 통과 시 선택 ETF 1회 진입합니다."
    )
    sent = _kor_vwap_send(message)
    state["report_1030_date"] = session_date
    state["report_1030_direction"] = direction
    state["report_1030_message"] = message
    state["report_1030_sent"] = bool(sent)
    _kor_vwap_state_save(force=True)
    return result


def _kor_vwap_holdings(force=False):
    try:
        _, _, holdings = account_balance(mode="KOR", force=force)
        return holdings if isinstance(holdings, dict) else {}
    except Exception as exc:
        log_event_keepalive(
            "KOR_VWAP_BALANCE_ERROR",
            f"⚠️ [KOR VWAP] 잔고 확인 실패 | {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
        return None


def _kor_vwap_holding_qty(holdings, ticker):
    info = (holdings or {}).get(str(ticker)) or {}
    return max(0.0, _safe_float(info.get("qty"), 0.0))


def _kor_vwap_register_filled_position(state, entry, holdings=None):
    ticker = str(entry.get("ticker") or "")
    order_result = get_current_order_result()
    info = (holdings or {}).get(ticker) or {}
    filled_qty = _safe_float(info.get("qty"), 0.0)
    if filled_qty <= 0:
        filled_qty = _safe_float(order_result.get("filled_qty"), 0.0)
    avg_price = (
        _safe_float(info.get("avg_price"), 0.0)
        or _safe_float(order_result.get("avg_fill_price"), 0.0)
    )
    if filled_qty <= 0 or avg_price <= 0:
        return False
    phase = str(entry.get("phase") or "")
    state["position"] = {
        "ticker": ticker,
        "qty": filled_qty,
        "entry_price": avg_price,
        "entry_time": _as_kst_datetime().isoformat(),
        "phase": phase,
        "bar_key": str(entry.get("bar_key") or ""),
        "reason": str(entry.get("reason") or ""),
    }
    # One-entry-per-phase flags are legacy only. A filled position is still
    # the sole active trade, but a new signal is allowed after it is closed.
    state["last_signal_key"] = str(entry.get("bar_key") or "")
    state["last_exit_signal_key"] = ""
    state["overnight_position"] = False
    _kor_vwap_state_save(force=True)
    return True


def _kor_vwap_ticker_label(ticker):
    """Return a human-readable KOR ETF label while preserving the broker symbol."""
    code = str(ticker or "").strip()
    name = {
        "069500": "KODEX 200",
        "114800": "KODEX 인버스",
    }.get(code)
    return f"{name}({code})" if name else code


def _kor_vwap_submit_entry(state, entry):
    ticker = str(entry.get("ticker") or "")
    ticker_label = _kor_vwap_ticker_label(ticker)
    phase = str(entry.get("phase") or "")
    now_kst = _as_kst_datetime()
    now_text = now_kst.strftime("%H:%M:%S")
    notify_key = (
        "morning_signal_last_notified_key"
        if phase == "MORNING_LONG" else "afternoon_signal_last_notified_key"
    )
    signal_key = str(entry.get("bar_key") or "").strip() or (
        f"{now_kst:%Y%m%d}:{phase}"
    )

    def _notify_entry_block(reason):
        reason_text = str(reason or "주문 안전조건 미충족").strip()
        block_key = f"{phase}:{signal_key}:{reason_text}"
        if str(state.get("last_entry_block_notice_key") or "") == block_key:
            return
        block_sent = _kor_vwap_send(
            f"🛡️ [KOR 주문 차단] <b>{ticker_label}</b> {phase}\n"
            f"• 신호 봉: {signal_key}\n"
            f"• 차단 사유: {reason_text}\n"
            "• 기술적 매매 신호는 발생했으며, 실제 주문은 실행하지 않았습니다."
        )
        if block_sent:
            state["last_entry_block_notice_key"] = block_key
            _kor_vwap_state_save(force=True)

    # Signal lifecycle is independent from /auto. Notify once per completed
    # 3-minute signal candle before any order, balance, or risk checks.
    if signal_key and str(state.get(notify_key) or "") != signal_key:
        auto_text = (
            "/auto ON — 주문 안전조건 확인 후 실행 결과 별도 통지"
            if not is_observation_mode()
            else "/auto OFF — 신호만 통지, 실제 주문 없음"
        )
        signal_sent = _kor_vwap_send(
            f"🎯 [KOR 매매 신호 발생] <b>{ticker_label}</b> {phase}\n"
            f"• 시각: {now_text} KST\n"
            f"• 신호 봉: {signal_key}\n"
            f"• 근거: {entry.get('reason')}\n"
            f"• 주문 상태: {auto_text}"
        )
        if signal_sent:
            state[notify_key] = signal_key
            _kor_vwap_state_save(force=True)
        else:
            log_event_keepalive(
                f"KOR_VWAP_SIGNAL_TELEGRAM_RETRY_{phase}",
                f"⚠️ [KOR VWAP] {ticker_label} 신호 알림 전송 실패 — 다음 주기에 재시도",
                interval_sec=10,
            )

    if is_observation_mode():
        return False

    if BUY_DISABLED or TRADING_SHUTDOWN_TODAY:
        _notify_entry_block("전역 BUY_DISABLED 또는 당일 거래 셧다운")
        log_event_keepalive(
            "KOR_VWAP_ENTRY_BLOCKED_BY_RISK",
            "🛡️ [KOR VWAP] 위험관리 차단 상태 — 신규 진입 보류",
            interval_sec=60,
        )
        return False
    if state.get("pending_entry"):
        _notify_entry_block("기존 매수 주문 체결 확인 대기 — 중복 주문 금지")
        return False

    last_attempt = float(state.get("entry_last_attempt_ts", 0.0) or 0.0)
    if time.time() - last_attempt < 45.0:
        log_event_keepalive(
            "KOR_VWAP_ENTRY_RETRY_COOLDOWN",
            f"⏳ [KOR VWAP] {ticker_label} 직전 주문 시도 후 45초 재시도 대기",
            interval_sec=45,
        )
        return False
    state["entry_last_attempt_ts"] = time.time()

    holdings = _kor_vwap_holdings(force=True)
    if holdings is None:
        _notify_entry_block("KIS 계좌 잔고 조회 실패")
        return False
    protected = {str(item).upper().strip() for item in MANUAL_PROTECTED_TICKERS}
    if KOR_LEV in protected or KOR_INV in protected:
        _notify_entry_block("KODEX 종목이 수동 보호(/b) 상태")
        log_event_keepalive(
            "KOR_VWAP_MANUAL_POSITION_BLOCK",
            "🔐 [KOR VWAP] KODEX 종목이 수동 보호 상태 — 자동 신규 진입 차단",
            interval_sec=120,
        )
        return False
    # Never adopt or overwrite a pre-existing/manual ETF position.
    if (
        _kor_vwap_holding_qty(holdings, KOR_LEV) > 0
        or _kor_vwap_holding_qty(holdings, KOR_INV) > 0
    ):
        _notify_entry_block("기존/미추적 KODEX 보유분 존재 — 전략 포지션으로 자동 인수하지 않음")
        log_event_keepalive(
            "KOR_VWAP_UNTRACKED_POSITION_BLOCK",
            "🔐 [KOR VWAP] 기존/미추적 KODEX 보유분 발견 — 자동 진입 차단",
            interval_sec=120,
        )
        return False

    price = float(fetch_current_price(ticker, mode="KOR") or 0.0)
    if price <= 0:
        _notify_entry_block("매수 종목 현재가 조회 실패")
        log_event_keepalive(
            "KOR_VWAP_ENTRY_PRICE_MISSING",
            f"⚠️ [KOR VWAP] {ticker} 현재가 조회 실패 — 진입 보류",
            interval_sec=60,
        )
        return False
    max_qty = int(get_buy_possible_qty(
        ticker, price, mode="KOR", reserve_cash=0
    ) or 0)
    allocation_pct = min(
        100.0,
        max(1.0, _safe_float(LIVE_CONFIG.get("KOR_VWAP_ALLOCATION_PCT"), 95.0)),
    )
    qty = int(max_qty * allocation_pct / 100.0)
    if qty <= 0:
        _notify_entry_block(
            f"주문가능수량 부족 (최대 {max_qty:,}주, 배정 {allocation_pct:.1f}%)"
        )
        log_event_keepalive(
            "KOR_VWAP_ORDERABLE_QTY_ZERO",
            f"⚠️ [KOR VWAP] {ticker} 주문가능수량 부족 "
            f"| max={max_qty} | allocation={allocation_pct:.1f}%",
            interval_sec=60,
        )
        return False

    _kor_vwap_send(
        f"🟢 [KOR VWAP 매수 주문 실행] <b>{ticker_label}</b> {phase}\n"
        f"• 주문가능수량: {max_qty:,}주 × {allocation_pct:.1f}% = {qty:,}주\n"
        f"• 기준가: ₩{price:,.0f}\n"
        f"• 근거: {entry.get('reason')}"
    )
    order_ok = execute_order(
        ticker, "BUY", qty, mode="KOR", is_manual=False
    )
    order_result = get_current_order_result()
    order_status = str(order_result.get("status") or "").upper()
    if order_status == "PENDING":
        state["pending_entry"] = dict(entry)
        state["pending_entry_ts"] = time.time()
        state["pending_entry_order_no"] = str(order_result.get("order_no") or "")
        _kor_vwap_state_save(force=True)
        _kor_vwap_send(
            f"🟡 [KOR 매수 주문 접수] <b>{ticker_label}</b>\n"
            f"• 주문번호: {state['pending_entry_order_no'] or '-'}\n"
            "• KIS 체결 및 잔고 확인 대기 — 중복 주문은 보내지 않습니다."
        )
        return False

    if order_ok:
        refreshed = _kor_vwap_holdings(force=True)
        if refreshed is not None and _kor_vwap_register_filled_position(
            state, entry, refreshed
        ):
            position = state.get("position") or {}
            _kor_vwap_send(
                f"✅ [KOR 실제 매수 체결 확인] <b>{ticker_label}</b> {phase}\n"
                f"• 체결 수량: {int(position.get('qty') or 0):,}주\n"
                f"• 평균 체결가: ₩{float(position.get('entry_price') or 0):,.0f}\n"
                f"• 신호 봉: {signal_key}"
            )
            return True

    failure_reason = (
        order_result.get("reason")
        or order_result.get("msg1")
        or order_result.get("message")
        or order_result.get("error")
        or order_status
        or "체결/잔고 미확인"
    )
    if order_status not in ("PENDING", "FILLED", "PARTIAL"):
        log_event_keepalive(
            "KOR_VWAP_BUY_FAILED",
            f"⚠️ [KOR VWAP] {ticker} 매수 체결 미확인 "
            f"| status={order_status or 'UNKNOWN'}",
            interval_sec=60,
        )
    _kor_vwap_send(
        f"⚠️ [KOR 매수 주문 결과 미확인] <b>{ticker_label}</b>\n"
        f"• 상태: {order_status or 'UNKNOWN'}\n"
        f"• 사유: {str(failure_reason)[:180]}\n"
        "• 계좌 잔고를 확인하기 전까지 전략 포지션으로 등록하지 않습니다."
    )
    return False

def _kor_vwap_try_pending_entry(state):
    pending = state.get("pending_entry")
    if not isinstance(pending, dict):
        return False
    ticker = str(pending.get("ticker") or "")
    holdings = _kor_vwap_holdings(force=True)
    if holdings is None:
        return False
    if _kor_vwap_holding_qty(holdings, ticker) > 0:
        if _kor_vwap_register_filled_position(state, pending, holdings):
            state.pop("pending_entry", None)
            state.pop("pending_entry_ts", None)
            state.pop("pending_entry_order_no", None)
            return True
    pending_age = time.time() - float(
        state.get("pending_entry_ts", time.time()) or time.time()
    )
    if pending_age > 120.0:
        state.pop("pending_entry", None)
        state.pop("pending_entry_ts", None)
        state.pop("pending_entry_order_no", None)
        log_event_keepalive(
            "KOR_VWAP_PENDING_ENTRY_EXPIRED",
            f"⚠️ [KOR VWAP] {ticker} 체결 미확인 120초 경과 — "
            "미체결 주문 상태 종료, 다음 새 3분봉 신호부터 재평가",
            interval_sec=120,
        )
    _kor_vwap_state_save(force=True)
    return False


def _kor_vwap_submit_exit(state, position, exit_plan, holdings=None):
    ticker = str(position.get("ticker") or "")
    ticker_label = _kor_vwap_ticker_label(ticker)
    reason = str(exit_plan.get("reason") or "STRATEGY_EXIT")
    return_pct = _safe_float(exit_plan.get("return_pct"), 0.0)

    # Never resend a SELL while its previous KIS order is still unverified.
    pending_exit = state.get("pending_exit")
    if isinstance(pending_exit, dict):
        checked = holdings if isinstance(holdings, dict) else _kor_vwap_holdings(force=True)
        if checked is None:
            return False
        remaining = int(_kor_vwap_holding_qty(checked, ticker))
        if remaining <= 0:
            state["position"] = None
            state["pending_exit"] = None
            state["last_exit_signal_key"] = ""
            state["exit_notice_key"] = ""
            state["overnight_position"] = False
            _kor_vwap_state_save(force=True)
            return True
        position["qty"] = remaining
        state["position"] = position
        log_event_keepalive(
            "KOR_VWAP_PENDING_EXIT_WAIT",
            f"⏳ [KOR VWAP] {ticker} 기존 매도 주문 체결 확인 대기 "
            f"| 잔여={remaining:,}주 | 중복 매도 주문 전송 금지",
            interval_sec=60,
        )
        _kor_vwap_state_save(force=False)
        return False

    now_kst = _as_kst_datetime()
    signal_key = (
        f"{now_kst.strftime('%Y%m%d')}:{ticker}:"
        f"{reason}:{state.get('last_signal_key') or ''}"
    )
    if str(state.get("last_exit_signal_notice_key") or "") != signal_key:
        auto_text = (
            "/auto ON — 매도 주문 안전조건 확인 후 실행 결과 별도 통지"
            if not is_observation_mode()
            else "/auto OFF — 청산 신호만 통지, 실제 주문 없음"
        )
        exit_signal_sent = _kor_vwap_send(
            f"🎯 [KOR VWAP 청산 신호 발생] <b>{ticker_label}</b>\n"
            f"• 조건: {reason}\n"
            f"• 현재 수익률: {return_pct:+.3f}%\n"
            f"• 신호 시각: {now_kst:%H:%M:%S} KST\n"
            f"• 주문 상태: {auto_text}"
        )
        if exit_signal_sent:
            state["last_exit_signal_notice_key"] = signal_key
            _kor_vwap_state_save(force=True)

    if is_observation_mode():
        state["last_exit_signal_key"] = signal_key
        _kor_vwap_state_save(force=True)
        return False

    last_attempt = float(state.get("exit_last_attempt_ts", 0.0) or 0.0)
    if time.time() - last_attempt < 20.0:
        log_event_keepalive(
            "KOR_VWAP_EXIT_RETRY_COOLDOWN",
            f"⏳ [KOR VWAP] {ticker} 직전 매도 시도 후 20초 재시도 대기",
            interval_sec=20,
        )
        return False
    state["exit_last_attempt_ts"] = time.time()

    if not isinstance(holdings, dict):
        holdings = _kor_vwap_holdings(force=True)
    if holdings is None:
        _kor_vwap_send(
            f"🛡️ [KOR 매도 주문 차단] <b>{ticker_label}</b>\n"
            "• KIS 잔고 조회 실패 — 확인되지 않은 수량은 매도하지 않습니다."
        )
        return False
    qty = int(_kor_vwap_holding_qty(holdings, ticker))
    if qty <= 0:
        state["position"] = None
        state["last_exit_signal_key"] = ""
        state["overnight_position"] = False
        _kor_vwap_state_save(force=True)
        _kor_vwap_send(
            f"ℹ️ [KOR VWAP] <b>{ticker_label}</b> 잔고 0주 확인 — 이미 청산된 포지션으로 처리"
        )
        return True

    exit_key = signal_key
    if state.get("exit_notice_key") != exit_key:
        _kor_vwap_send(
            f"🔴 [KOR VWAP 매도 주문 실행] <b>{ticker_label}</b>\n"
            f"• 조건: {reason}\n"
            f"• 현재 수익률: {return_pct:+.3f}%\n"
            f"• 주문 수량: {qty:,}주"
        )
        state["exit_notice_key"] = exit_key

    order_ok = execute_order(
        ticker,
        "SELL",
        qty,
        mode="KOR",
        is_manual=False,
        is_market_close=reason in ("EOD_15_15", "OVERNIGHT_SAFETY_EXIT"),
    )
    if not order_ok:
        order_result = get_current_order_result()
        if str(order_result.get("status") or "").upper() == "PENDING":
            state["pending_exit"] = {
                "ticker": ticker,
                "reason": reason,
                "order_no": str(order_result.get("order_no") or ""),
                "started_at": time.time(),
                "requested_qty": qty,
            }
            log_event_keepalive(
                "KOR_VWAP_EXIT_ORDER_PENDING",
                f"⚠️ [KOR VWAP] {ticker} 매도 주문 접수 후 체결 미확인 "
                f"| ODNO={state['pending_exit'].get('order_no') or '-'} "
                "| 동일 매도 주문 재전송 금지",
                interval_sec=60,
            )
            _kor_vwap_send(
                f"🟡 [KOR 매도 주문 접수] <b>{ticker_label}</b>\n"
                f"• 주문번호: {state['pending_exit'].get('order_no') or '-'}\n"
                "• 체결 및 잔고 확인 대기"
            )
        else:
            failure = (
                order_result.get("reason")
                or order_result.get("msg1")
                or order_result.get("message")
                or order_result.get("error")
                or order_result.get("status")
                or "주문 실패"
            )
            _kor_vwap_send(
                f"⚠️ [KOR 매도 주문 실패] <b>{ticker_label}</b>\n"
                f"• 사유: {str(failure)[:180]}\n"
                "• 보유 잔고 및 주문 상태를 재확인합니다."
            )
        _kor_vwap_state_save(force=True)
        return False
    refreshed = _kor_vwap_holdings(force=True)
    if refreshed is None:
        _kor_vwap_send(
            f"🟡 [KOR 매도 주문 결과 확인 대기] <b>{ticker_label}</b>\n"
            "• 매도 주문 응답은 완료됐지만 최신 잔고 조회가 실패했습니다."
        )
        return False
    remaining = int(_kor_vwap_holding_qty(refreshed, ticker))
    if remaining <= 0:
        sold_qty = int(position.get("qty") or qty)
        state["position"] = None
        state["last_exit_signal_key"] = ""
        state["exit_notice_key"] = ""
        state["last_exit_signal_notice_key"] = ""
        state["overnight_position"] = False
        _kor_vwap_state_save(force=True)
        _kor_vwap_send(
            f"✅ [KOR 실제 매도 체결 확인] <b>{ticker_label}</b>\n"
            f"• 청산 확인 수량: {sold_qty:,}주\n"
            f"• 조건: {reason}\n"
            f"• 수익률: {return_pct:+.3f}%"
        )
        return True
    position["qty"] = remaining
    state["position"] = position
    log_event_keepalive(
        "KOR_VWAP_PARTIAL_EXIT_REMAINS",
        f"⚠️ [KOR VWAP] {ticker} 매도 후 잔여수량 {remaining:,}주 — "
        "다음 주기에서 잔여 청산을 다시 확인",
        interval_sec=20,
    )
    _kor_vwap_send(
        f"🟠 [KOR 부분 매도 확인] <b>{ticker_label}</b>\n"
        f"• 잔여 수량: {remaining:,}주 — 다음 주기에서 추가 청산 확인"
    )
    _kor_vwap_state_save(force=True)
    return False

def _kor_vwap_log_3m_entry_diagnostic(diagnostic):
    """Log one explicit KOR entry-gate decision for each distinct completed 3m candle."""
    if not isinstance(diagnostic, dict):
        return
    bar_key = str(diagnostic.get("bar_key") or "").strip()
    if not bar_key:
        log_event_keepalive(
            "KOR_3M_ENTRY_DIAGNOSTIC_WAIT",
            "🔎 [KOR 3M ENTRY CHECK] 완료 3분봉 없음 — 원본 1분봉 3개가 모두 수집될 때까지 진입 평가 대기",
            interval_sec=180,
        )
        return
    if bar_key == str(LIVE_CONFIG.get("_KOR_VWAP_LAST_3M_DIAGNOSTIC_BAR") or ""):
        return
    LIVE_CONFIG["_KOR_VWAP_LAST_3M_DIAGNOSTIC_BAR"] = bar_key
    def _fmt(value):
        return "미확인" if value is None else f"{float(value):,.2f}"
    log_to_file(
        "🔎 [KOR 3M ENTRY CHECK] "
        f"완료봉={bar_key} | 원본1분봉={diagnostic.get('bars_1m', 0)} | "
        f"완료3분봉={diagnostic.get('bars_3m', 0)} (최근 30봉 구조) | "
        f"구조={diagnostic.get('trend', 'NEUTRAL')} | "
        f"BOS={'READY' if diagnostic.get('bos_ready') else 'WAIT'}:"
        f"{diagnostic.get('bos_direction', 'NEUTRAL')}"
        f"{'/EVENT' if diagnostic.get('bos_event') else ''} | "
        f"돌파가격={_fmt(diagnostic.get('bos_level'))} | "
        f"종가={_fmt(diagnostic.get('close'))} | VWAP={_fmt(diagnostic.get('vwap'))} | "
        f"5일평균범위={_fmt(diagnostic.get('average_range_pct'))}% | "
        f"판정={diagnostic.get('status', 'WAIT')} | 사유={diagnostic.get('reason', '-')}"
    )


def run_kor_session_vwap_strategy(df_lev=None, now_kst=None, allow_new_entries=False):
    """Collect KOR flow/FX context and evaluate the trend Decision Engine only."""
    global KOR_VWAP_STATE
    now = _as_kst_datetime(now_kst)
    if now.weekday() >= 5 or now.strftime("%Y-%m-%d") in KOR_HOLIDAYS:
        return False

    session_date = now.strftime("%Y-%m-%d")
    state = _kor_vwap_state_load()
    if state.get("session_date") != session_date:
        state = kor_vwap_reset_for_session(state, session_date)
        with KOR_VWAP_STATE_LOCK:
            KOR_VWAP_STATE = state
        _kor_vwap_state_save(force=True)

    # Investor futures/spot flow and USD/KRW trend are Decision Engine inputs only.
    if dtime(9, 10) <= now.time().replace(tzinfo=None) <= dtime(15, 14):
        _kor_vwap_collect_flow(force=False)
    _kor_vwap_fetch_usdkrw_state(force=False)

    state = _kor_vwap_state_load()
    history = state.get("flow_history") or []
    current_flow = history[-1] if history else None
    market = {
        "ready": bool(
            isinstance(current_flow, dict)
            and current_flow.get("futures_ok")
            and current_flow.get("spot_ok")
        ),
        "last_bar_key": (
            str(int(float(current_flow.get("timestamp") or 0)))
            if isinstance(current_flow, dict) else ""
        ),
    }

    clock = now.time().replace(tzinfo=None)
    if dtime(10, 30) <= clock < dtime(15, 15):
        return _market_regime_kor_tick(now_kst=now, market=market)
    return True


def run_kor_session_vwap_strategy_serialized(df_lev, now_kst=None, allow_new_entries=True):
    """Serialize the KOR VWAP state machine across AUTO and manual-KOR routes."""
    with KOR_VWAP_ENGINE_LOCK:
        return run_kor_session_vwap_strategy(
            df_lev, now_kst=now_kst, allow_new_entries=allow_new_entries
        )


def kor_session_vwap_thread():
    """Collect KOR pre-open context, then run the regular-session VWAP strategy."""
    global KOR_VWAP_STATE
    log_to_file(
        "🇰🇷 [DUAL KOR ENGINE] KOR VWAP 독립 감시 시작 "
        "| 08:00 야간선물/장전선물 + 08:59 예상체결가 + 09:00~15:30 정규장 전략"
    )
    was_active = False
    was_entry_enabled = None

    while True:
        try:
            now_kst = _as_kst_datetime()
            now_time = now_kst.time().replace(tzinfo=None)
            in_kor_monitor_window = (
                now_kst.weekday() < 5
                and dtime(8, 0) <= now_time < dtime(15, 30)
            )
            in_kor_regular = (
                now_kst.weekday() < 5
                and dtime(9, 0) <= now_time < dtime(15, 30)
            )
            if not in_kor_monitor_window or not IS_ENGINE_RUNNING:
                LIVE_CONFIG["_DUAL_MARKET_ACTIVE_KOR"] = False
                if was_active:
                    log_to_file("🇰🇷 [DUAL KOR ENGINE] KOR VWAP 감시 종료")
                    was_active = False
                    was_entry_enabled = None
                time.sleep(5.0)
                continue

            raw_mode = str(
                LIVE_CONFIG.get("RAW_CURRENT_MODE")
                or LIVE_CONFIG.get("MarketType")
                or "AUTO"
            ).upper().strip()
            manual_override = str(
                LIVE_CONFIG.get("MANUAL_MODE_OVERRIDE") or ""
            ).upper().strip()
            dual_enabled = bool(
                LIVE_CONFIG.get("DUAL_MARKET_MONITOR_ENABLED", True)
            )
            strategy_enabled = bool(
                LIVE_CONFIG.get("KOR_SESSION_VWAP_ENABLED", True)
            )
            primary_mode = (
                manual_override
                if manual_override in ("KOR", "USA", "NONE")
                else (
                    raw_mode
                    if raw_mode in ("KOR", "USA", "NONE")
                    else str(
                        LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "NONE"
                    ).upper().strip()
                )
            )

            # Existing strategy-owned KOR state stays protected even if the operator
            # changes /mode to USA/NONE or disables new entries in SETTING.
            kor_state = _kor_vwap_state_load()
            tracked_position = kor_state.get("position")
            has_managed_position = bool(
                isinstance(tracked_position, dict)
                and _safe_float(tracked_position.get("qty"), 0.0) > 0
            )
            has_managed_order = bool(
                isinstance(kor_state.get("pending_entry"), dict)
                or isinstance(kor_state.get("pending_exit"), dict)
                or kor_state.get("overnight_position")
            )
            has_managed_kor_state = has_managed_position or has_managed_order

            kor_open, kor_reason = is_trading_day(mode="KOR")
            allow_new_entries = bool(
                in_kor_regular
                and should_run_kor_vwap_worker(
                    now_kst,
                    is_kor_trading_day=kor_open,
                    strategy_enabled=strategy_enabled,
                    dual_monitor_enabled=dual_enabled,
                    raw_mode=raw_mode,
                    manual_override=manual_override,
                    has_managed_position=False,
                    primary_market_mode=primary_mode,
                )
            )
            should_run = should_run_kor_vwap_worker(
                now_kst,
                is_kor_trading_day=kor_open,
                strategy_enabled=(strategy_enabled or MARKET_REGIME_TRADING_ENABLED),
                dual_monitor_enabled=dual_enabled,
                raw_mode=raw_mode,
                manual_override=manual_override,
                has_managed_position=has_managed_kor_state,
                primary_market_mode=primary_mode,
            )
            if not kor_open:
                should_run = False
                if allow_new_entries or has_managed_kor_state:
                    log_event_keepalive(
                        "DUAL_KOR_CALENDAR_CLOSED",
                        f"🇰🇷 [DUAL KOR ENGINE] 국장 휴장 — {kor_reason}",
                        interval_sec=1800,
                    )

            if not should_run:
                LIVE_CONFIG["_DUAL_MARKET_ACTIVE_KOR"] = False
                if was_active:
                    log_to_file("🇰🇷 [DUAL KOR ENGINE] KOR VWAP 감시 종료")
                    was_active = False
                    was_entry_enabled = None
                time.sleep(5.0)
                continue

            LIVE_CONFIG["_DUAL_MARKET_ACTIVE_KOR"] = True
            if not was_active or was_entry_enabled != allow_new_entries:
                mode_label = (
                    "장전 컨텍스트 분석 전용 — 실제 주문 불가"
                    if not in_kor_regular
                    else ("신규진입 + 보유관리" if allow_new_entries else "기존 KOR 보유분 청산감시 전용")
                )
                msg = (
                    "🟢 🇰🇷 [DUAL MARKET] KOR VWAP 독립 감시 시작/전환\n"
                    f"• 감시 모드: {mode_label}\n"
                    f"• KST 분석 구간: {now_kst:%Y-%m-%d 08:00~15:30}\n"
                    "• 실제 신규 주문: 09:00~15:30 정규장에만 허용\n"
                    "• USA QUANT는 별도 메인 엔진에서 감시합니다.\n"
                    "• 정규장 주문은 /auto on 및 기존 위험관리 조건을 통과해야 합니다."
                )
                log_to_file(msg.replace("\n", " | "))
                send_telegram_message(msg)
                was_active = True
                was_entry_enabled = allow_new_entries

            if not in_kor_regular:
                # Keep pre-open KOSPI200 futures context; no VWAP/auction strategy runs.
                collect_kor_premarket_futures_snapshot(now_kst)
                time.sleep(5.0)
                continue

            run_kor_session_vwap_strategy_serialized(
                None,
                now_kst=now_kst,
                allow_new_entries=False,
            )
            time.sleep(10.0)
        except Exception as exc:
            log_event_keepalive(
                "KOR_DECISION_DATA_THREAD_ERROR",
                f"⚠️ [KOR DECISION DATA] 입력 수집 오류 | {type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            time.sleep(10.0)


DECISION_EXIT_POLL_LOCK = threading.RLock()
DECISION_EXIT_LAST_POLL = {"KOR": "", "USA": ""}


def _decision_engine_poll_positions(mode, now_kst):
    """Decision-only position maintenance: pending-order reconciliation and EOD exits."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return
    now_kst = _as_kst_datetime(now_kst)
    state = _fast_stochastic_trade_state_load()
    if bool(state.get("state_load_error")):
        return
    if _fast_stochastic_reconcile_pending(mode, state) == "WAIT":
        return
    _daily_single_trade_adopt_legacy_position(mode, state, now_kst)
    position = (state.get("positions") or {}).get(mode)
    if not isinstance(position, dict):
        return
    ticker = str(position.get("ticker") or "").upper().strip()
    if not ticker:
        return

    current_date = (
        now_kst.strftime("%Y%m%d") if mode == "KOR"
        else now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d")
    )
    entry_date = str(position.get("session_date") or "")
    reason = str(position.get("exit_reason") or "") if position.get("exit_requested") else ""
    if entry_date and entry_date != current_date:
        reason = "OVERNIGHT_SAFETY_EXIT"

    if mode == "KOR":
        local_now = now_kst
        local_clock = local_now.time().replace(tzinfo=None)
        if local_clock >= dtime(15, 15):
            reason = "EOD_15_15"
    else:
        local_now = now_kst.astimezone(ZoneInfo("America/New_York"))
        local_clock = local_now.timetz().replace(tzinfo=None)
        if local_clock >= dtime(15, 50):
            reason = "EOD_15_50"

    if not reason:
        return
    market_open, _market_reason = is_trading_day(mode=mode)
    if not market_open:
        return

    poll_key = local_now.strftime("%Y%m%d%H%M")
    poll_name = f"{mode}_DECISION_EXIT"
    with DECISION_EXIT_POLL_LOCK:
        if DECISION_EXIT_LAST_POLL.get(mode) == poll_key:
            return
        DECISION_EXIT_LAST_POLL[mode] = poll_key
    _decision_engine_process_exit(mode, ticker, reason, now_kst)


def decision_engine_exit_monitor_thread():
    """Maintain Decision Engine positions and end-of-day liquidation only."""
    log_to_file(
        "📊 [DECISION ENGINE] 보유 포지션 추세반전·장마감 청산 관리 시작 "
        "| KOR 15:15 KST / USA 15:50 NY 전량청산"
    )
    while True:
        try:
            if IS_ENGINE_RUNNING:
                now_kst = _as_kst_datetime()
                _decision_engine_poll_positions("KOR", now_kst)
                _decision_engine_poll_positions("USA", now_kst)
        except Exception as exc:
            log_event_keepalive(
                "DECISION_EXIT_THREAD_ERROR",
                f"⚠️ [DECISION ENGINE] 청산 관리 오류 "
                f"| {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
        time.sleep(2.0)



# ==============================================================================
# 11.30.17: Decision Engine order/position ledger and verified broker execution bridge.
# Direction and reversal come only from market_regime_runtime; order checks remain here.
# ==============================================================================
FAST_STOCHASTIC_TRADE_STATE = None
FAST_STOCHASTIC_TRADE_STATE_LOCK = threading.RLock()


def _fast_stochastic_trade_state_default():
    return {
        "positions": {"KOR": None, "USA": None},
        "pending_orders": {"KOR": None, "USA": None},
        "last_entry_keys": {"KOR": "", "USA": ""},
        "last_exit_keys": {"KOR": "", "USA": ""},
        "daily_decision_dates": {"KOR": "", "USA": ""},
        "daily_decisions": {"KOR": None, "USA": None},
    }


def _fast_stochastic_trade_state_load():
    global FAST_STOCHASTIC_TRADE_STATE
    with FAST_STOCHASTIC_TRADE_STATE_LOCK:
        if isinstance(FAST_STOCHASTIC_TRADE_STATE, dict):
            return FAST_STOCHASTIC_TRADE_STATE
        state = _fast_stochastic_trade_state_default()
        try:
            if os.path.exists(FAST_STOCHASTIC_TRADE_STATE_PATH):
                with open(FAST_STOCHASTIC_TRADE_STATE_PATH, "r", encoding="utf-8") as handle:
                    loaded = json.load(handle)
                if isinstance(loaded, dict):
                    state.update(loaded)
        except Exception as exc:
            log_event_keepalive(
                "FAST_STOCH_TRADE_STATE_LOAD_ERROR",
                f"⚠️ [STOCH/BOS] 주문 상태 파일 읽기 실패 — 신규 주문 안전 차단: "
                f"{type(exc).__name__}: {exc}",
                interval_sec=300,
            )
            state["state_load_error"] = True
        for key, default in (
            ("positions", {"KOR": None, "USA": None}),
            ("pending_orders", {"KOR": None, "USA": None}),
            ("last_entry_keys", {"KOR": "", "USA": ""}),
            ("last_exit_keys", {"KOR": "", "USA": ""}),
            ("daily_decision_dates", {"KOR": "", "USA": ""}),
            ("daily_decisions", {"KOR": None, "USA": None}),
        ):
            value = state.get(key)
            if not isinstance(value, dict):
                state[key] = dict(default)
            else:
                for market, fallback in default.items():
                    value.setdefault(market, fallback)
        FAST_STOCHASTIC_TRADE_STATE = state
        return state


def _fast_stochastic_trade_state_save():
    state = FAST_STOCHASTIC_TRADE_STATE
    if not isinstance(state, dict):
        return False
    with FAST_STOCHASTIC_TRADE_STATE_LOCK:
        try:
            os.makedirs(os.path.dirname(FAST_STOCHASTIC_TRADE_STATE_PATH), exist_ok=True)
            temp_path = FAST_STOCHASTIC_TRADE_STATE_PATH + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(state, handle, ensure_ascii=False, indent=2)
            os.replace(temp_path, FAST_STOCHASTIC_TRADE_STATE_PATH)
            return True
        except Exception as exc:
            log_event_keepalive(
                "FAST_STOCH_TRADE_STATE_SAVE_ERROR",
                f"⚠️ [STOCH/BOS] 주문 상태 저장 실패: {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
            return False


def _fast_stochastic_market_holdings(mode):
    mode = str(mode or "").upper().strip()
    if mode == "KOR":
        return _kor_vwap_holdings(force=True)
    if mode == "USA":
        return _usa_soxx_orb_holdings(force=True)
    return None


def _fast_stochastic_holding_qty(mode, holdings, ticker):
    if not isinstance(holdings, dict):
        return 0
    if str(mode or "").upper().strip() == "KOR":
        return int(_kor_vwap_holding_qty(holdings, ticker) or 0)
    return int(_usa_soxx_orb_qty(holdings, ticker) or 0)


def _fast_stochastic_reconcile_pending(mode, state, holdings=None):
    mode = str(mode or "").upper().strip()
    pending = (state.get("pending_orders") or {}).get(mode)
    if not isinstance(pending, dict):
        return "NONE"
    if not isinstance(holdings, dict):
        holdings = _fast_stochastic_market_holdings(mode)
    if holdings is None:
        log_event_keepalive(
            f"FAST_STOCH_PENDING_BALANCE_WAIT_{mode}",
            f"⏳ [STOCH/BOS] {mode} 미체결 주문 — KIS 잔고 재조회 대기, 중복주문 금지",
            interval_sec=60,
        )
        return "WAIT"
    ticker = str(pending.get("ticker") or "").upper()
    before_qty = int(pending.get("before_qty", 0) or 0)
    after_qty = _fast_stochastic_holding_qty(mode, holdings, ticker)
    side = str(pending.get("side") or "").upper()
    changed = (
        (side == "BUY" and after_qty > before_qty)
        or (side == "SELL" and after_qty < before_qty)
    )
    if not changed:
        age = max(0.0, time.time() - float(pending.get("created_at", time.time()) or time.time()))
        log_event_keepalive(
            f"FAST_STOCH_PENDING_ORDER_WAIT_{mode}_{side}",
            f"⏳ [STOCH/BOS] {mode} {ticker} {side} 주문 체결 미확인 "
            f"| 경과={age:.0f}s | 잔고 확인 전 재주문 금지",
            interval_sec=60,
        )
        return "WAIT"

    state["pending_orders"][mode] = None
    position = state["positions"].get(mode)
    if side == "BUY":
        position = dict(pending.get("position") or {})
        position["qty"] = max(0, after_qty - before_qty)
        position["paper"] = False
        state["positions"][mode] = position if position["qty"] > 0 else None
        log_to_all(
            COL_SUMM,
            f"✅ [STOCH 실제 매수 체결 확인] [{mode}] {ticker} "
            f"| 확인수량={position.get('qty', 0):,}주",
        )
    elif side == "SELL":
        if after_qty <= 0:
            state["positions"][mode] = None
            log_to_all(
                COL_SUMM,
                f"✅ [BOS 실제 매도 체결 확인] [{mode}] {ticker} "
                f"| 전량 청산 확인",
            )
        elif isinstance(position, dict):
            position["qty"] = after_qty
            position["exit_requested"] = True
            state["positions"][mode] = position
            log_event_keepalive(
                f"FAST_STOCH_PARTIAL_EXIT_{mode}_{ticker}",
                f"🟠 [BOS 부분체결] [{mode}] {ticker} 잔여 {after_qty:,}주 — "
                "다음 3분봉 주기에서 잔여수량 재확인",
                interval_sec=20,
            )
    _fast_stochastic_trade_state_save()
    return "RECONCILED"


def _daily_single_trade_submit_buy(mode, ticker, signal_key, direction, reason, now_kst, regime_entry=False):
    """Submit the only authorized automatic BUY for a market/date."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    direction = str(direction or "").upper().strip()
    if mode not in ("KOR", "USA") or direction not in ("BULLISH", "BEARISH") or not signal_key:
        return False
    if is_observation_mode():
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_AUTO_OFF_{mode}",
            f"👁️ [DAILY SINGLE TRADE] {mode} {ticker} 신호만 기록 — /auto OFF, 실제 주문 없음",
            interval_sec=300,
        )
        return False
    if BUY_DISABLED or TRADING_SHUTDOWN_TODAY or STOP_LOSS_IN_PROGRESS:
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_RISK_BLOCK_{mode}",
            f"🛡️ [DAILY SINGLE TRADE] {mode} BUY_DISABLED/당일중단/손절진행 보호 상태",
            interval_sec=60,
        )
        return False
    if not is_regular_auto_trade_session(mode, "BUY", now_kst):
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_SESSION_BLOCK_{mode}",
            f"⏱️ [DAILY SINGLE TRADE] {mode} 정규장 자동매수 시간이 아님",
            interval_sec=300,
        )
        return False

    state = _fast_stochastic_trade_state_load()
    if bool(state.get("state_load_error")):
        return False
    if _fast_stochastic_reconcile_pending(mode, state) == "WAIT":
        return False
    if isinstance(state["positions"].get(mode), dict) or isinstance(state["pending_orders"].get(mode), dict):
        return False

    if mode == "KOR":
        if ticker not in (KOR_LEV, KOR_INV):
            return False
        legacy = _kor_vwap_state_load()
        if (
            isinstance(legacy.get("position"), dict)
            or isinstance(legacy.get("pending_entry"), dict)
            or isinstance(legacy.get("pending_exit"), dict)
            or bool(legacy.get("overnight_position"))
        ):
            log_event_keepalive(
                "DAILY_SINGLE_TRADE_KOR_LEGACY_POSITION_BLOCK",
                "🛡️ [DAILY SINGLE TRADE] 기존 KOR VWAP 보유/미체결 상태 존재 — 중복진입 차단",
                interval_sec=120,
            )
            return False
        pair = (KOR_LEV, KOR_INV)
        allocation_pct = min(
            100.0,
            max(1.0, _safe_float(
                LIVE_CONFIG.get("FAST_STOCH_KOR_ALLOC_PCT",
                                LIVE_CONFIG.get("KOR_VWAP_ALLOCATION_PCT", 95.0)),
                95.0,
            )),
        )
        reserve_cash = 0.0
    else:
        if ticker not in (USA_LEV, USA_INV):
            return False
        ny_clock = now_kst.astimezone(ZoneInfo("America/New_York")).timetz().replace(tzinfo=None)
        if not regime_entry and not (dtime(10, 0) <= ny_clock < dtime(10, 5)):
            return False
        legacy = _usa_soxx_orb_load_state()
        if isinstance(legacy.get("active_trade"), dict) or isinstance(legacy.get("pending_order"), dict):
            log_event_keepalive(
                "DAILY_SINGLE_TRADE_USA_LEGACY_POSITION_BLOCK",
                "🛡️ [DAILY SINGLE TRADE] 기존 USA SOXX ORB 상태/주문 존재 — 중복진입 차단",
                interval_sec=120,
            )
            return False
        pair = (USA_LEV, USA_INV)
        allocation_pct = min(
            100.0,
            max(1.0, _safe_float(LIVE_CONFIG.get("FAST_STOCH_USA_ALLOC_PCT", 50.0), 50.0)),
        )
        reserve_cash = max(0.0, _safe_float(LIVE_CONFIG.get("RESERVE_CASH_USD", 0.0), 0.0))

    manual_state = _manual_position_get_state() or {}
    manual_tickers = {str(key).upper().strip() for key in ((manual_state.get("positions") or {}))}
    protected_tickers = {str(item).upper().strip() for item in (MANUAL_PROTECTED_TICKERS or [])}
    if any(item in manual_tickers or item in protected_tickers for item in pair):
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_MANUAL_BLOCK_{mode}",
            f"🔐 [DAILY SINGLE TRADE] {mode} 종목이 수동 보호 대상 — 자동매수 차단",
            interval_sec=300,
        )
        return False

    holdings = _fast_stochastic_market_holdings(mode)
    if holdings is None:
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_BALANCE_BLOCK_{mode}",
            f"🛡️ [DAILY SINGLE TRADE] {mode} KIS 잔고 조회 실패 — 신규매수 차단",
            interval_sec=60,
        )
        return False
    held = {item: _fast_stochastic_holding_qty(mode, holdings, item) for item in pair}
    if any(quantity > 0 for quantity in held.values()):
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_EXISTING_HOLDING_BLOCK_{mode}",
            f"🛡️ [DAILY SINGLE TRADE] {mode} 기존/미등록 보유종목 존재 — 자동 인수·추가매수 금지 "
            + " | ".join(f"{item}={qty}" for item, qty in held.items()),
            interval_sec=120,
        )
        return False

    price = float(fetch_current_price(ticker, mode=mode) or 0.0)
    if price <= 0:
        return False
    if mode == "KOR":
        max_qty = int(get_buy_possible_qty(ticker, price, mode="KOR", reserve_cash=0) or 0)
        qty = int(max_qty * allocation_pct / 100.0)
    else:
        total_equity_usd, _, _ = account_balance(mode="USA", force=True)
        total_equity_usd = max(0.0, float(total_equity_usd or 0.0))
        if total_equity_usd <= 0:
            return False
        target_qty = int(total_equity_usd * allocation_pct / 100.0 / price)
        max_qty = int(get_buy_qty_with_retry(
            ticker, price, mode="USA", reserve_cash=reserve_cash, retries=1, gap=0.0
        ) or 0)
        qty = min(target_qty, max_qty)
    if qty <= 0:
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_QTY_ZERO_{mode}_{ticker}",
            f"⚠️ [DAILY SINGLE TRADE] {ticker} 주문가능수량 0주 — 당일 재진입 없음",
            interval_sec=120,
        )
        return False

    position = {
        "mode": mode, "ticker": ticker, "direction": direction, "qty": 0,
        "entry_price": price, "signal_key": str(signal_key),
        "entry_at": now_kst.isoformat(timespec="seconds"),
        "session_date": (
            now_kst.strftime("%Y%m%d") if mode == "KOR"
            else now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d")
        ),
        "allocation_pct": allocation_pct, "paper": False,
        "exit_requested": False, "last_order_attempt_ts": 0.0,
    }
    state["pending_orders"][mode] = {
        "side": "BUY", "ticker": ticker, "before_qty": 0,
        "position": position, "created_at": time.time(),
    }
    state["last_entry_keys"][mode] = str(signal_key)
    _fast_stochastic_trade_state_save()
    send_telegram_message(
        f"🟢 [{mode} 실제 매수 주문] {ticker}\n"
        f"• 진입 기준: {'매분 시장 종합점수' if regime_entry else ('KST 10:30' if mode == 'KOR' else 'NY 10:00')} / {direction}\n"
        f"• 목표수량: {qty:,}주 | 배정: {allocation_pct:.1f}%\n"
        f"• 기준가: {price:,.4f}\n"
        f"• 근거: {str(reason or '')[:240]}"
    )
    try:
        execute_buy(
            ticker, mode=mode, reserve_cash=reserve_cash,
            is_manual=False, fast=True, max_total_qty=qty,
            is_daily_strategy=True, single_attempt=True,
        )
        order = get_current_order_result() or {}
    except Exception as exc:
        order = {"status": "SUBMISSION_UNKNOWN", "reason": f"{type(exc).__name__}: {exc}"}

    refreshed = _fast_stochastic_market_holdings(mode)
    if refreshed is not None:
        after_qty = _fast_stochastic_holding_qty(mode, refreshed, ticker)
        if after_qty > 0:
            position["qty"] = after_qty
            info = refreshed.get(ticker) if isinstance(refreshed.get(ticker), dict) else {}
            average = _safe_float(
                info.get("avg_price") or info.get("pchs_avg_pric") or info.get("avg_buy_price"),
                price,
            )
            position["entry_price"] = average if average > 0 else price
            state["positions"][mode] = position
            state["pending_orders"][mode] = None
            _fast_stochastic_trade_state_save()
            send_telegram_message(
                f"✅ [{mode} 실제 매수 체결 확인] {ticker}\n"
                f"• 잔고 확인 수량: {after_qty:,}주\n"
                f"• 평균단가: {position['entry_price']:,.4f}\n"
                "• 매도: 보유 ETF 완료 3분봉 Bearish BOS 또는 장마감 강제청산"
            )
            return True

    status = str(order.get("status") or "").upper()
    if (
        refreshed is None
        or status in ("PENDING", "PARTIAL", "FILLED", "SUBMISSION_UNKNOWN", "PENDING_CANCEL_UNCERTAIN")
        or str(order.get("order_no") or "").strip()
    ):
        state["pending_orders"][mode]["order_no"] = str(order.get("order_no") or "")
        _fast_stochastic_trade_state_save()
        send_telegram_message(
            f"🟡 [{mode} 매수 체결 확인 대기] {ticker}\n"
            f"• 주문상태: {status or 'UNKNOWN'} | 잔고 확인 전 중복주문 금지"
        )
        return False

    state["pending_orders"][mode] = None
    _fast_stochastic_trade_state_save()
    send_telegram_message(
        f"⚠️ [{mode} 실제 매수 미체결] {ticker}\n"
        f"• 주문상태: {status or 'FAILED'}\n"
        f"• 사유: {str(order.get('reason') or order.get('msg1') or order.get('message') or '-')[:180]}\n"
        "• 당일 1회 결정은 소진되어 재진입하지 않습니다."
    )
    return False




# ==============================================================================
# 11.30.12: One-minute market-regime execution.
# KOR = KOSPI200 investor flow + VWAP/OR + USDKRW.
# USA = weighted SOXX constituents + US10Y/WTI/DXY/VIX/Nasdaq futures.
# EMA/Stochastic/5m BOS do not create or reverse positions; completed 3m
# Bearish BOS remains an independent exit-only trigger.
# ==============================================================================
from market_regime_runtime import install_market_regime_runtime as _install_market_regime_runtime
globals().update(_install_market_regime_runtime(globals()))from position_exit_runtime import install_position_exit_runtime as _install_position_exit_runtime
globals().update(_install_position_exit_runtime(globals()))def _usa_soxx_orb_default_state():
    """Minimal legacy state shape used only for verified position migration."""
    return {"active_trade": None, "pending_action": "", "pending_order": None}def _usa_soxx_orb_load_state():
    with USA_SOXX_ORB_STATE_LOCK:
        try:
            if not os.path.exists(USA_SOXX_ORB_STATE_PATH):
                return _usa_soxx_orb_default_state()
            with open(USA_SOXX_ORB_STATE_PATH, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
            if not isinstance(raw, dict):
                raise ValueError("SOXX ORB state root is not an object")
            state = _usa_soxx_orb_default_state()
            state.update(raw)
            if not isinstance(state.get("active_trade"), dict):
                state["active_trade"] = None
            return state
        except Exception as exc:
            log_event_keepalive(
                "USA_SOXX_ORB_STATE_LOAD_ERROR",
                f"⚠️ [USA SOXX ORB] 상태 읽기 실패 — 안전 관망 시작 | {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
            return _usa_soxx_orb_default_state()


def _usa_soxx_orb_save_state(state):
    with USA_SOXX_ORB_STATE_LOCK:
        try:
            if not isinstance(state, dict):
                return False
            os.makedirs(os.path.dirname(USA_SOXX_ORB_STATE_PATH), exist_ok=True)
            temp_path = USA_SOXX_ORB_STATE_PATH + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(state, handle, ensure_ascii=False, indent=2, default=str)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, USA_SOXX_ORB_STATE_PATH)
            LIVE_CONFIG["_USA_SOXX_ORB_STATE"] = state
            return True
        except Exception as exc:
            log_event_keepalive(
                "USA_SOXX_ORB_STATE_SAVE_ERROR",
                f"⚠️ [USA SOXX ORB] 상태 저장 실패 | {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
            return False


def _usa_soxx_orb_holdings(force=False):
    try:
        _, _, holdings = account_balance(mode="USA", force=force)
        return {
            str(key).upper().strip(): value
            for key, value in (holdings or {}).items()
            if isinstance(value, dict)
        }
    except Exception as exc:
        log_event_keepalive(
            "USA_SOXX_ORB_BALANCE_ERROR",
            f"⚠️ [USA SOXX ORB] KIS 잔고 확인 실패 — 신규 주문 보류 | {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
        return None


def _usa_soxx_orb_qty(holdings, ticker):
    try:
        info = (holdings or {}).get(str(ticker).upper(), {}) or {}
        return max(0, int(float(info.get("qty", 0) or 0)))
    except (TypeError, ValueError, OverflowError):
        return 0


def _usa_soxx_orb_reconcile_pending(state):
    pending = state.get("pending_order")
    if not isinstance(pending, dict):
        return "NONE"
    ticker = str(pending.get("ticker") or "").upper()
    holdings = _usa_soxx_orb_holdings(force=True)
    if holdings is None:
        return "WAIT"
    before_qty = int(pending.get("before_qty", 0) or 0)
    after_qty = _usa_soxx_orb_qty(holdings, ticker)
    side = str(pending.get("side") or "").upper()
    changed = (
        (side == "BUY" and after_qty > before_qty)
        or (side == "SELL" and after_qty < before_qty)
    )
    if changed:
        action = str(pending.get("action") or "")
        active_trade = state.get("active_trade")
        if side == "BUY" and isinstance(active_trade, dict):
            active_trade["qty"] = after_qty
            active_trade["stage_filled"] = int(
                pending.get("stage", active_trade.get("stage_filled", 1)) or 1
            )
            state["active_trade"] = active_trade
        elif side == "SELL" and isinstance(active_trade, dict):
            if action == "TP1_PARTIAL" and after_qty > 0:
                filled_this_order = max(0, before_qty - after_qty)
                active_trade["tp1_sold_qty"] = int(
                    active_trade.get("tp1_sold_qty", 0) or 0
                ) + filled_this_order
                target_sold_qty = int(active_trade.get("tp1_target_sold_qty", 0) or 0)
                active_trade["qty"] = after_qty
                if target_sold_qty > 0 and active_trade["tp1_sold_qty"] >= target_sold_qty:
                    active_trade["tp1_done"] = True
                    active_trade["tp1_triggered"] = False
                    state["pending_action"] = ""
                else:
                    active_trade["tp1_done"] = False
                    active_trade["tp1_triggered"] = False
                    state["pending_action"] = "TP1_PARTIAL"
                state["active_trade"] = active_trade
            elif after_qty <= 0:
                state["active_trade"] = None
                state["pending_action"] = ""
            else:
                active_trade["qty"] = after_qty
                active_trade["exit_triggered"] = False
                state["active_trade"] = active_trade
                state["pending_action"] = action
        state["pending_order"] = None
        _usa_soxx_orb_save_state(state)
        return "RECONCILED"
    age = time.time() - float(pending.get("created_at", time.time()) or time.time())
    log_event_keepalive(
        f"USA_SOXX_ORB_ORDER_PENDING_{ticker}_{side}",
        f"⏳ [USA SOXX ORB] KIS {side} 상태 미확정 — 중복주문 금지 | {ticker} | 경과={age:.0f}s",
        interval_sec=30,
    )
    return "WAIT"


# 11.30.17: Legacy EMA/QUANT/BOS data_thread retired; market_regime_runtime owns automatic decisions.def calculate_gainzalgo_python_signal(source_df, market="USA"):
    """Return one new, confirmed 1-minute GainzAlgo-style BUY/SELL event.

    Uses completed 1-minute bars and:
      - base momentum threshold 0.01%, ATR(14)-adjusted
      - completed 5-minute EMA20 + session VWAP direction filter
      - volume > SMA(volume, 50) OR rising SMA(volume, 5)
      - fresh close crossover above/below the previous 3-bar high/low
      - minimum 5-bar signal distance; fresh same-direction setups may signal again
      - execution and stop/re-entry safety gates remain in the order-management layer

    Uses Snowball/KIS candles directly. No webhook, tunnel, or separate server
    is required. Small differences from TradingView candles/volume can change
    exact signal timestamps and should be expected.
    """
    market = str(market or "").upper().strip()
    if market not in ("KOR", "USA") or source_df is None or getattr(source_df, "empty", True):
        return None

    tz_name = "America/New_York" if market == "USA" else "Asia/Seoul"
    try:
        raw = source_df.copy().reset_index(drop=False)
        if raw.empty:
            return None

        def _pick_numeric(candidates, fallback=None):
            for name in candidates:
                if name in raw.columns:
                    return pd.to_numeric(
                        raw[name].astype(str).str.replace(",", "", regex=False),
                        errors="coerce",
                    )
            if fallback is not None:
                return pd.Series(fallback, index=raw.index, dtype="float64")
            return pd.Series(float("nan"), index=raw.index, dtype="float64")

        close = _pick_numeric(["close", "stck_prpr", "last", "Close"])
        open_ = _pick_numeric(["open", "stck_oprc", "Open"], fallback=close)
        high = _pick_numeric(["high", "stck_hgpr", "High"], fallback=close)
        low = _pick_numeric(["low", "stck_lwpr", "Low"], fallback=close)
        volume = _pick_numeric(["volume", "cntg_vol", "acml_vol", "tvol", "Volume"], fallback=0.0)

        def _parse_timestamp(row, fallback_index):
            minute_key = str(row.get("minute_key", "") or "").strip()
            if minute_key and minute_key.lower() not in ("nan", "none", "nat"):
                digits = re.sub(r"\D", "", minute_key)
                if len(digits) >= 12:
                    parsed = pd.to_datetime(digits[:12], format="%Y%m%d%H%M", errors="coerce")
                    if not pd.isna(parsed):
                        return parsed

            date_text = re.sub(r"\D", "", str(row.get("stck_bsop_date", "") or ""))
            time_text = re.sub(r"\D", "", str(row.get("stck_cntg_hour", "") or ""))
            if date_text and date_text.lower() not in ("nan", "none") and time_text and time_text.lower() not in ("nan", "none"):
                date_text = date_text[:8].zfill(8)
                if len(time_text) <= 4:
                    parsed = pd.to_datetime(
                        date_text + time_text.zfill(4),
                        format="%Y%m%d%H%M",
                        errors="coerce",
                    )
                else:
                    parsed = pd.to_datetime(
                        date_text + time_text[:6].zfill(6),
                        format="%Y%m%d%H%M%S",
                        errors="coerce",
                    )
                if not pd.isna(parsed):
                    return parsed

            for name in ("datetime", "timestamp", "time", "index"):
                value = row.get(name, None)
                if value is not None and str(value).lower() not in ("nan", "none", "nat", ""):
                    parsed = pd.to_datetime(value, errors="coerce")
                    if not pd.isna(parsed):
                        if getattr(parsed, "tzinfo", None) is not None:
                            parsed = parsed.tz_convert(ZoneInfo(tz_name)).tz_localize(None)
                        return parsed

            try:
                parsed = pd.to_datetime(fallback_index, errors="coerce")
                if not pd.isna(parsed):
                    if getattr(parsed, "tzinfo", None) is not None:
                        parsed = parsed.tz_convert(ZoneInfo(tz_name)).tz_localize(None)
                    return parsed
            except Exception:
                pass
            return pd.NaT

        timestamps = [
            _parse_timestamp(row, raw.iloc[i, 0] if len(raw.columns) else None)
            for i, (_, row) in enumerate(raw.iterrows())
        ]
        session_values = (
            raw["session"].astype(str).values
            if "session" in raw.columns else [""] * len(raw)
        )
        session_date_values = (
            raw["session_date"].astype(str).values
            if "session_date" in raw.columns else [""] * len(raw)
        )
        bars = pd.DataFrame({
            "ts": pd.to_datetime(timestamps, errors="coerce"),
            "open": open_.values,
            "high": high.values,
            "low": low.values,
            "close": close.values,
            "volume": volume.values,
            "session": session_values,
            "session_date": session_date_values,
        })
        bars = bars.dropna(subset=["ts", "close", "high", "low"]).copy()
        if bars.empty:
            return None
        bars["ts"] = bars["ts"].dt.floor("min")
        bars["volume"] = pd.to_numeric(bars["volume"], errors="coerce").fillna(0.0).clip(lower=0.0)
        bars = bars.sort_values("ts").drop_duplicates(subset=["ts"], keep="last").reset_index(drop=True)

        def _session_key_for_row(row):
            _session = str(row.get("session") or "").upper().strip()
            _session_date = str(row.get("session_date") or "").strip()
            if _session.lower() in ("nan", "none", "nat"):
                _session = ""
            if _session_date.lower() in ("nan", "none", "nat"):
                _session_date = ""
            if _session in ("DAY", "PRE", "REG", "AFTER") and _session_date:
                return f"{_session_date}|{_session}"
            return f"LEGACY|{row['ts'].strftime('%Y%m%d')}"

        bars["session_key"] = bars.apply(_session_key_for_row, axis=1)

        # Convert source-zone bar timestamps to KST for the forming-bar comparison.
        # Keep bars["ts"] in its original exchange timezone for source/session keys.
        source_bar_times = pd.to_datetime(bars["ts"], errors="coerce")
        if source_bar_times.dt.tz is None:
            source_bar_times_kst = (
                source_bar_times.dt.tz_localize(
                    ZoneInfo(tz_name),
                    ambiguous="NaT",
                    nonexistent="shift_forward",
                )
                .dt.tz_convert(ZoneInfo("Asia/Seoul"))
            )
        else:
            source_bar_times_kst = source_bar_times.dt.tz_convert(
                ZoneInfo("Asia/Seoul")
            )
        comparison_times_kst = source_bar_times_kst.dt.tz_localize(None)
        now_kst_naive = (
            _as_kst_datetime()
            .replace(second=0, microsecond=0, tzinfo=None)
        )
        bars = bars[comparison_times_kst < now_kst_naive].reset_index(drop=True)
        # Pine barstate.isconfirmed equivalent: never evaluate a forming 1-minute bar.
        # Prior sessions remain in bars only for ATR/EMA history; current-session
        # volume and breakout comparisons are isolated below.
        if len(bars) < 55:
            return None

        signal_row = bars.iloc[-1]
        current_session_key = str(signal_row.get("session_key") or "")
        session_bars = bars[bars["session_key"] == current_session_key].reset_index(drop=True)
        # Require enough new-session 1-minute bars to build a genuine 3-bar crossover
        # and a rising 5-bar volume average; this is minutes, not a fresh 100-minute EMA warmup.
        if len(session_bars) < 5:
            return None
        signal_ts = signal_row["ts"]
        signal_key = signal_ts.strftime("%Y%m%d%H%M")
        state = _GAINZALGO_LOCAL_STATE.setdefault(
            market,
            {
                "last_processed_bar_key": "",
                "processed_bar_count": 0,
                "last_signal": "Neutral",
                "last_signal_bar_count": -6,
                "last_trend": 0,
            },
        )

        # Do not replay an old candle signal when Snowball starts/restarts.
        if not state.get("last_processed_bar_key"):
            state["last_processed_bar_key"] = signal_key
            state["processed_bar_count"] = 0
            state["last_signal"] = "Neutral"
            state["last_signal_bar_count"] = -6
            state["last_trend"] = 0
            return None
        if str(state.get("last_processed_bar_key")) == signal_key:
            return None

        previous_key = str(state.get("last_processed_bar_key") or "")
        previous_positions = bars.index[
            bars["ts"].dt.strftime("%Y%m%d%H%M") == previous_key
        ].tolist()
        steps = max(1, (len(bars) - 1) - previous_positions[-1]) if previous_positions else 1
        state["processed_bar_count"] = int(state.get("processed_bar_count", 0) or 0) + steps
        current_bar_count = int(state["processed_bar_count"])
        state["last_processed_bar_key"] = signal_key

        # ATR uses prior completed history for a stable volatility estimate.
        close_s = bars["close"].astype("float64")
        high_s = bars["high"].astype("float64")
        low_s = bars["low"].astype("float64")
        true_range = pd.concat(
            [
                high_s - low_s,
                (high_s - close_s.shift(1)).abs(),
                (low_s - close_s.shift(1)).abs(),
            ],
            axis=1,
        ).max(axis=1)
        atr = true_range.ewm(alpha=1.0 / 14.0, adjust=False, min_periods=14).mean().iloc[-1]

        # Momentum comparisons must be made against the prior bar in this session,
        # not against the DAY/AFTER close that preceded the PREMARKET open.
        session_close_s = session_bars["close"].astype("float64")
        session_high_s = session_bars["high"].astype("float64")
        session_low_s = session_bars["low"].astype("float64")
        volume_s = session_bars["volume"].astype("float64")
        prev_close = session_close_s.shift(1).iloc[-1]
        if pd.isna(prev_close) or float(prev_close) <= 0:
            return None
        current_close = float(session_close_s.iloc[-1])
        price_change_pct = (current_close / float(prev_close) - 1.0) * 100.0
        if pd.isna(atr) or current_close <= 0:
            return None
        volatility_factor = float(atr) / current_close
        momentum_threshold_pct = 0.01 * (1.0 + volatility_factor * 2.0)
        early_buy = price_change_pct > momentum_threshold_pct
        early_sell = price_change_pct < -momentum_threshold_pct

        vol_sma50 = volume_s.rolling(50, min_periods=50).mean()
        vol_sma5 = volume_s.rolling(5, min_periods=5).mean()
        volume_above_sma50 = (
            not pd.isna(vol_sma50.iloc[-1])
            and float(volume_s.iloc[-1]) > float(vol_sma50.iloc[-1])
        )
        volume_sma5_rising = (
            not pd.isna(vol_sma5.iloc[-1])
            and not pd.isna(vol_sma5.iloc[-2])
            and float(vol_sma5.iloc[-1]) > float(vol_sma5.iloc[-2])
        )
        # Ease the AND gate: relative volume OR a rising short-term volume average.
        volume_condition = volume_above_sma50 or volume_sma5_rising

        previous_3bar_high = session_high_s.rolling(3, min_periods=3).max().shift(1).iloc[-1]
        previous_3bar_low = session_low_s.rolling(3, min_periods=3).min().shift(1).iloc[-1]
        prior_3bar_high = session_high_s.rolling(3, min_periods=3).max().shift(2).iloc[-1]
        prior_3bar_low = session_low_s.rolling(3, min_periods=3).min().shift(2).iloc[-1]
        # Signal only on a fresh crossover, not on every candle that stays beyond the level.
        breakout_buy = (
            not pd.isna(previous_3bar_high)
            and not pd.isna(prior_3bar_high)
            and current_close > float(previous_3bar_high)
            and float(prev_close) <= float(prior_3bar_high)
        )
        breakout_sell = (
            not pd.isna(previous_3bar_low)
            and not pd.isna(prior_3bar_low)
            and current_close < float(previous_3bar_low)
            and float(prev_close) >= float(prior_3bar_low)
        )

        # 5-minute EMA20 is continuous across the DAY→PREMARKET boundary, but VWAP
        # resets by the explicit trading session (DAY/PRE/REG/AFTER), not midnight.
        completed_five = build_completed_5m_context(
            bars,
            signal_ts=signal_ts,
            current_session_key=current_session_key,
        )
        if len(completed_five) < 20 or completed_five.empty:
            return None
        htf = completed_five.iloc[-1]
        if pd.isna(htf["ema20"]) or pd.isna(htf["vwap"]):
            return None

        if current_close > float(htf["ema20"]) and current_close > float(htf["vwap"]):
            trend_5m = 1
        elif current_close < float(htf["ema20"]) and current_close < float(htf["vwap"]):
            trend_5m = -1
        else:
            trend_5m = 0

        min_signal_distance = 5
        distance_ok = (
            current_bar_count - int(state.get("last_signal_bar_count", -6) or -6)
        ) >= min_signal_distance

        # No permanent same-direction lock: the setup must freshly cross its 3-bar
        # level, and the common 5-bar cooldown still limits duplicate signals.
        buy_condition = bool(
            early_buy and distance_ok and trend_5m == 1
            and volume_condition and breakout_buy
        )
        sell_condition = bool(
            early_sell and distance_ok and trend_5m == -1
            and volume_condition and breakout_sell
        )
        if not buy_condition and not sell_condition:
            return None

        signal = "BUY" if buy_condition else "SELL"
        direction = "BULLISH" if signal == "BUY" else "BEARISH"
        state["last_signal"] = "Buy" if signal == "BUY" else "Sell"
        state["last_signal_bar_count"] = current_bar_count
        state["last_trend"] = trend_5m

        try:
            signal_bar_dt = signal_ts.to_pydatetime()
            if signal_bar_dt.tzinfo is None:
                signal_bar_dt = signal_bar_dt.replace(tzinfo=ZoneInfo(tz_name))
            signal_bar_kst = signal_bar_dt.astimezone(ZoneInfo("Asia/Seoul"))
            bar_close_dt_kst = signal_bar_kst + timedelta(minutes=1)
            bar_close_time_ms = int(bar_close_dt_kst.timestamp() * 1000)
        except Exception:
            bar_close_time_ms = int(time.time() * 1000)

        symbol = "SOXL" if market == "USA" else "069500"
        event_key_raw = f"GAINZALGO_PYTHON|{market}|{symbol}|{signal}|1|{signal_key}"
        event_key = hashlib.sha256(event_key_raw.encode("utf-8")).hexdigest()
        return {
            "market": market,
            "symbol": symbol,
            "signal": signal,
            "direction": direction,
            "interval": "1",
            "price": current_close,
            "bar_close_time_ms": bar_close_time_ms,
            "event_key": event_key,
            "source": "GAINZALGO_PYTHON",
            "price_change_pct": price_change_pct,
            "momentum_threshold_pct": momentum_threshold_pct,
            "trend_5m": trend_5m,
        }
    except Exception as exc:
        try:
            log_event_keepalive(
                f"GAINZALGO_PYTHON_ERROR_{market}",
                f"⚠️ [GAINZALGO PYTHON] {market} 계산 실패: {type(exc).__name__}: {exc}",
                interval_sec=120,
            )
        except Exception:
            pass
        return None



def _fetch_usa_dailyprice_rows(ticker, gubn="0", max_pages=4):
    """Fetch split-adjusted USA daily/monthly bars via KIS HHDFS76240000."""
    symbol = str(ticker or "").upper().strip()
    period = str(gubn or "0").strip()
    if not symbol or period not in ("0", "1", "2"):
        return []

    headers = build_headers("HHDFS76240000")
    if not headers:
        return []
    exchange = "AMS" if symbol in ("SOXL", "SOXS") else "NAS"
    url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/dailyprice"
    current_bymd = _as_kst_datetime().astimezone(
        ZoneInfo("America/New_York")
    ).strftime("%Y%m%d")
    collected = []
    seen_oldest = set()

    for page in range(max(1, int(max_pages))):
        request_headers = dict(headers)
        if page > 0:
            request_headers["tr_cont"] = "N"
        params = {
            "AUTH": "",
            "EXCD": exchange,
            "SYMB": symbol,
            "GUBN": period,
            "BYMD": current_bymd,
            "MODP": "1",
        }
        try:
            response = kis_request(
                "GET", url, headers=request_headers, params=params, timeout=8
            )
            payload = response.json() if response is not None else {}
        except Exception as exc:
            log_event_keepalive(
                f"SOXL_DAILYPRICE_EXCEPTION_{symbol}_{period}",
                f"⚠️ [SOXL DCA DATA] {symbol} 일/월봉 조회 예외 "
                f"| {type(exc).__name__}: {exc}",
                interval_sec=1800,
            )
            break

        if (
            response is None
            or getattr(response, "status_code", 0) != 200
            or str(payload.get("rt_cd") or "") != "0"
        ):
            log_event_keepalive(
                f"SOXL_DAILYPRICE_ERROR_{symbol}_{period}",
                f"⚠️ [SOXL DCA DATA] {symbol} 조회 실패 "
                f"| {payload.get('msg_cd') or '-'} {payload.get('msg1') or ''}",
                interval_sec=1800,
            )
            break

        rows = payload.get("output2") or payload.get("output") or []
        if isinstance(rows, dict):
            rows = [rows]
        if not isinstance(rows, list) or not rows:
            break
        collected.extend(row for row in rows if isinstance(row, dict))

        date_keys = [
            "".join(ch for ch in str(row.get("xymd") or row.get("date") or "") if ch.isdigit())[:8]
            for row in rows if isinstance(row, dict)
        ]
        date_keys = [key for key in date_keys if len(key) == 8]
        if not date_keys:
            break
        oldest_date = min(date_keys)
        if oldest_date in seen_oldest:
            break
        seen_oldest.add(oldest_date)

        tr_cont = ""
        try:
            tr_cont = str(response.headers.get("tr_cont") or response.headers.get("TR_CONT") or "").upper().strip()
        except Exception:
            tr_cont = ""
        if tr_cont not in ("M", "F"):
            break
        current_bymd = oldest_date

    by_date = {}
    for row in collected:
        key = "".join(ch for ch in str(row.get("xymd") or row.get("date") or "") if ch.isdigit())[:8]
        if len(key) == 8:
            by_date[key] = row
    return [by_date[key] for key in sorted(by_date)]


def _fetch_phlx_sox_daily_rows():
    """Fetch 2y of completed PHLX Semiconductor Index (^SOX) daily OHLC from Yahoo chart."""
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%5ESOX"
    params = {
        "range": "2y",
        "interval": "1d",
        "events": "history",
        "includeAdjustedClose": "true",
    }
    headers = {"User-Agent": "Mozilla/5.0 SnowBall/11.25.10"}
    try:
        response = requests.get(url, params=params, headers=headers, timeout=15)
        response.raise_for_status()
        payload = response.json() if response is not None else {}
        chart = payload.get("chart") if isinstance(payload, dict) else {}
        results = chart.get("result") if isinstance(chart, dict) else None
        if not results or not isinstance(results[0], dict):
            error = chart.get("error") if isinstance(chart, dict) else None
            raise ValueError(f"Yahoo ^SOX 응답 데이터 없음: {error or 'empty result'}")

        result = results[0]
        timestamps = result.get("timestamp") or []
        indicators = result.get("indicators") or {}
        quotes = indicators.get("quote") or []
        quote = quotes[0] if quotes and isinstance(quotes[0], dict) else {}
        fields = ("open", "high", "low", "close", "volume")
        rows = []
        for index, timestamp in enumerate(timestamps):
            try:
                stamp = datetime.fromtimestamp(float(timestamp), timezone.utc).astimezone(
                    ZoneInfo("America/New_York")
                )
                row = {"date": stamp.strftime("%Y%m%d")}
                for field in fields:
                    values = quote.get(field) or []
                    value = values[index] if index < len(values) else None
                    if value is None and field != "volume":
                        raise ValueError(f"SOX {field} 값 없음")
                    row[field] = float(value) if value is not None else 0.0
                if min(row["open"], row["high"], row["low"], row["close"]) <= 0:
                    continue
                if row["high"] < max(row["open"], row["close"], row["low"]):
                    continue
                rows.append(row)
            except (TypeError, ValueError, OverflowError, OSError):
                continue

        by_date = {row["date"]: row for row in rows}
        completed = [by_date[key] for key in sorted(by_date)]
        if len(completed) < 25:
            raise ValueError(f"Yahoo ^SOX 일봉 부족: {len(completed)}/25")
        return completed
    except Exception as exc:
        log_event_keepalive(
            "SOXL_DCA_SOX_INDEX_FETCH_ERROR",
            f"⚠️ [SOXL DCA DATA] PHLX ^SOX 일봉 조회 실패 "
            f"| {type(exc).__name__}: {exc}",
            interval_sec=1800,
        )
        return []



def _fetch_soxl_macro_daily_rows():
    """Fetch FRED daily series in parallel and fall back only to recent persisted observations."""
    series_map = {
        "DGS10": "nominal_10y",
        "DFII10": "real_10y",
        "BAMLH0A0HYM2": "hy_oas",
    }
    url = "https://fred.stlouisfed.org/graph/fredgraph.csv"
    headers = {"User-Agent": "Mozilla/5.0 SnowBall/11.26.10"}
    merged = {}
    fresh_series = {}
    cache_payload = {"version": 1, "series": {}}

    # Cache load is intentionally independent from network availability.
    try:
        with open(SOXL_DCA_FRED_CACHE_PATH, "r", encoding="utf-8") as handle:
            loaded_cache = json.load(handle)
        if isinstance(loaded_cache, dict) and isinstance(loaded_cache.get("series"), dict):
            cache_payload = loaded_cache
    except FileNotFoundError:
        pass
    except Exception as exc:
        log_event_keepalive(
            "SOXL_DCA_FRED_CACHE_READ_ERROR",
            f"⚠️ [SOXL DCA MACRO] FRED 캐시 읽기 실패 | {type(exc).__name__}: {exc}",
            interval_sec=1800,
        )

    def fetch_one_series(series_id):
        field = series_map[series_id]
        response = requests.get(
            url,
            params={"id": series_id, "cosd": "2024-01-01"},
            headers=headers,
            timeout=(4, 18),
        )
        response.raise_for_status()
        body = str(getattr(response, "text", "") or "")
        reader = csv.reader(body.splitlines())
        header = next(reader, [])
        if (
            len(header) < 2
            or str(header[1]).strip().upper() != series_id
            or "date" not in str(header[0]).strip().lower()
        ):
            raise ValueError(f"FRED {series_id} CSV 헤더 오류: {header!r}")

        values = {}
        for row in reader:
            if len(row) < 2:
                continue
            date_key = "".join(ch for ch in str(row[0]) if ch.isdigit())[:8]
            raw_value = str(row[1] or "").strip()
            if len(date_key) != 8 or raw_value in ("", ".", "nan", "NaN"):
                continue
            try:
                value = float(raw_value)
            except (TypeError, ValueError, OverflowError):
                continue
            if math.isfinite(value):
                values[date_key] = value

        if len(values) < 25:
            raise ValueError(f"FRED {series_id} 관측치 부족: {len(values)}/25")
        return series_id, field, values

    # Three independent FRED series are fetched concurrently: one slow series
    # no longer adds its timeout on top of the other two.
    with ThreadPoolExecutor(max_workers=len(series_map)) as executor:
        futures = {
            executor.submit(fetch_one_series, series_id): series_id
            for series_id in series_map
        }
        for future in as_completed(futures):
            series_id = futures[future]
            try:
                _, field, values = future.result()
                fresh_series[field] = values
            except Exception as exc:
                log_event_keepalive(
                    f"SOXL_DCA_FRED_FETCH_ERROR_{series_id}",
                    f"⚠️ [SOXL DCA MACRO] FRED {series_id} 조회 실패 "
                    f"| {type(exc).__name__}: {exc}",
                    interval_sec=1800,
                )

    cached_series = cache_payload.get("series")
    if not isinstance(cached_series, dict):
        cached_series = {}
        cache_payload["series"] = cached_series

    # Persist successful refreshes without discarding another series that may
    # have failed during this run.
    if fresh_series:
        for field, values in fresh_series.items():
            cached_series[field] = values
        cache_payload["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
        try:
            os.makedirs(os.path.dirname(SOXL_DCA_FRED_CACHE_PATH) or SYS_DIR, exist_ok=True)
            temp_path = SOXL_DCA_FRED_CACHE_PATH + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(cache_payload, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, SOXL_DCA_FRED_CACHE_PATH)
        except Exception as exc:
            log_event_keepalive(
                "SOXL_DCA_FRED_CACHE_WRITE_ERROR",
                f"⚠️ [SOXL DCA MACRO] FRED 캐시 저장 실패 | {type(exc).__name__}: {exc}",
                interval_sec=1800,
            )

    today_utc = datetime.now(timezone.utc).date()
    for series_id, field in series_map.items():
        values = fresh_series.get(field)
        if not values:
            raw_cached = cached_series.get(field)
            if isinstance(raw_cached, dict):
                parsed_cache = {}
                for raw_date, raw_value in raw_cached.items():
                    date_key = "".join(ch for ch in str(raw_date) if ch.isdigit())[:8]
                    try:
                        number = float(raw_value)
                    except (TypeError, ValueError, OverflowError):
                        continue
                    if len(date_key) == 8 and math.isfinite(number):
                        parsed_cache[date_key] = number
                if len(parsed_cache) >= 25:
                    latest_date = max(parsed_cache)
                    try:
                        latest_day = datetime.strptime(latest_date, "%Y%m%d").date()
                        age_days = max(0, (today_utc - latest_day).days)
                    except ValueError:
                        age_days = SOXL_DCA_FRED_CACHE_MAX_AGE_DAYS + 1
                    if age_days <= SOXL_DCA_FRED_CACHE_MAX_AGE_DAYS:
                        values = parsed_cache
                        log_event_keepalive(
                            f"SOXL_DCA_FRED_CACHE_FALLBACK_{series_id}",
                            f"🟡 [SOXL DCA MACRO] FRED {series_id} 최근 정상 캐시 사용 "
                            f"| 최신 관측일={latest_date} | 경과={age_days}일",
                            interval_sec=1800,
                        )
            if not values:
                continue

        for date_key, value in values.items():
            merged.setdefault(date_key, {"date": date_key})[field] = float(value)

    rows = [merged[key] for key in sorted(merged)]
    ready_series = [
        key for key in ("nominal_10y", "real_10y", "hy_oas")
        if sum(1 for row in rows if row.get(key) is not None) >= 21
    ]
    if len(ready_series) < 3:
        log_event_keepalive(
            "SOXL_DCA_FRED_MACRO_NOT_READY",
            "⚠️ [SOXL DCA MACRO] FRED 거시 데이터 준비 부족 "
            f"| 준비={','.join(ready_series) or '-'} "
            "| 21개 유효 관측치 미확보, 거시 점수는 미반영",
            interval_sec=1800,
        )
    return rows



def _soxl_split_buy_decision(watch):
    """Return a human-readable staged-buy review state; never place an order."""
    if not isinstance(watch, dict) or not watch.get("ready"):
        return "DATA_WAIT"
    if bool(watch.get("entry_risk_block")) or bool(watch.get("invalidated")):
        return "BLOCKED"
    try:
        stage = int(float(watch.get("stage") or 0))
    except (TypeError, ValueError, OverflowError):
        stage = 0
    if stage >= 4:
        return "BUY3 검토"
    if stage >= 3:
        return "BUY2 검토"
    if stage >= 2:
        return "BUY1 검토"
    if stage == 1:
        return "WATCH"
    return "WAIT"


def _soxl_split_entry_gate(watch):
    """Check completed-daily-bar readiness before looking for an intraday entry."""
    if not isinstance(watch, dict) or not watch.get("ready"):
        return {
            "decision": "WAIT", "eligible": False,
            "reason": "완료 일봉 데이터 대기",
        }
    if bool(watch.get("entry_risk_block")) or bool(watch.get("invalidated")):
        return {
            "decision": "BLOCK", "eligible": False,
            "reason": "변동성/신용 위험 또는 매수 구조 무효화",
        }
    if not bool(watch.get("score_complete")):
        return {
            "decision": "WAIT", "eligible": False,
            "reason": "SOXX·SOX·거시 데이터 완성 대기",
        }
    try:
        stage = int(float(watch.get("stage") or 0))
    except (TypeError, ValueError, OverflowError):
        stage = 0
    stage_rules = {
        2: ("buy1_confirmation", "buy1_trigger_price", (
            "drawdown_ok", "rsi_recovery", "no_new_low", "higher_closes",
            "structure_break", "volatility_ok", "macro_credit_ok", "entry_risk_ok",
        )),
        3: ("buy2_confirmation", "buy2_trigger_price", (
            "above_ema20", "ema20_slope_up",
        )),
        4: ("buy3_confirmation", "buy3_trigger_price", (
            "above_sma50", "sma50_slope_up", "soxx_confirmed", "sox_confirmed",
        )),
    }
    if stage not in stage_rules:
        return {
            "decision": "WAIT", "eligible": False,
            "reason": "일봉 매수 단계 미충족",
        }
    confirmation_key, price_key, required_flags = stage_rules[stage]
    confirmation = watch.get(confirmation_key)
    if not isinstance(confirmation, dict) or not all(
        bool(confirmation.get(flag)) for flag in required_flags
    ):
        return {
            "decision": "WAIT", "eligible": False,
            "reason": f"BUY{stage - 1} 일봉 확인 조건 미충족",
        }
    try:
        trigger_price = float(watch.get(price_key) or 0.0)
    except (TypeError, ValueError, OverflowError):
        trigger_price = 0.0
    if trigger_price <= 0:
        return {
            "decision": "WAIT", "eligible": False,
            "reason": "단계별 매수 기준가격 없음",
        }
    return {
        "decision": "WAIT", "eligible": True, "stage": stage,
        "trigger_price": trigger_price,
        "reason": "일봉 조건 충족 — 정규장 5분봉 되돌림/회복 확인 대기",
    }


def _soxl_split_live_entry_decision(watch, minute_frame, now_ny):
    """Return BUY only after a completed regular-session 5m retest and VWAP reclaim."""
    gate = _soxl_split_entry_gate(watch)
    if not gate.get("eligible"):
        return gate
    if now_ny is None or not hasattr(now_ny, "strftime"):
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "뉴욕 현지 시각 확인 대기",
        }
    if now_ny.weekday() >= 5:
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "미국 거래일 아님",
        }
    now_minutes = int(now_ny.hour) * 60 + int(now_ny.minute)
    if now_minutes < (9 * 60 + 45) or now_minutes >= (16 * 60):
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "정규장 09:45 이후 진입 확인 시간 대기",
        }
    if not isinstance(minute_frame, pd.DataFrame) or minute_frame.empty:
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "KIS 정규장 1분봉 데이터 대기",
        }
    required_columns = {"minute_key", "open", "high", "low", "close", "volume"}
    if not required_columns.issubset(set(minute_frame.columns)):
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "KIS 1분봉 필수 필드 부족",
        }

    frame = minute_frame.copy()
    frame["minute_key"] = frame["minute_key"].astype(str).str.strip()
    frame = frame[frame["minute_key"].str.fullmatch(r"\d{12}", na=False)].copy()
    if frame.empty:
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "분봉 시각 데이터 대기",
        }
    frame["_minute_dt"] = pd.to_datetime(
        frame["minute_key"], format="%Y%m%d%H%M", errors="coerce"
    )
    frame = frame.dropna(subset=["_minute_dt"])
    today_key = now_ny.strftime("%Y%m%d")
    frame = frame[frame["minute_key"].str.startswith(today_key)].copy()
    if frame.empty:
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "오늘 뉴욕 정규장 분봉 대기",
        }

    for column in ("open", "high", "low", "close", "volume"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["open", "high", "low", "close", "volume"])
    minute_of_day = frame["_minute_dt"].dt.hour * 60 + frame["_minute_dt"].dt.minute
    frame = frame[
        (minute_of_day >= 9 * 60 + 30)
        & (minute_of_day < 16 * 60)
    ].copy()
    now_floor = pd.Timestamp(
        now_ny.replace(tzinfo=None, second=0, microsecond=0)
    )
    # 1-minute candles are timestamped at their start; require the whole minute
    # to have elapsed before using it in a completed 5-minute candle.
    frame = frame[
        frame["_minute_dt"] + pd.Timedelta(minutes=1) <= now_floor
    ].copy()
    frame = frame.sort_values("_minute_dt").drop_duplicates(
        subset=["minute_key"], keep="last"
    )
    if frame.empty:
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "완료 1분봉 데이터 대기",
        }

    session_open = pd.Timestamp(f"{today_key} 09:30")
    # VWAP is valid only when the feed contains the session open; a restarted
    # process must not calculate a misleading partial-session VWAP from 120 bars.
    if not bool((frame["_minute_dt"] == session_open).any()):
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "정규장 시가부터 누적 VWAP 데이터 부족",
        }
    last_complete_minute = frame["_minute_dt"].max()
    expected_minutes = pd.date_range(
        start=session_open, end=last_complete_minute, freq="min"
    )
    observed_minutes = pd.DatetimeIndex(frame["_minute_dt"].drop_duplicates())
    if len(observed_minutes) != len(expected_minutes) or not expected_minutes.isin(observed_minutes).all():
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "정규장 1분봉 누락 — VWAP 계산 보류",
        }

    frame["_bucket"] = frame["_minute_dt"].dt.floor("5min")
    typical_price = (frame["high"] + frame["low"] + frame["close"]) / 3.0
    frame["_price_volume"] = typical_price * frame["volume"]
    grouped = frame.groupby("_bucket", sort=True).agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        price_volume=("_price_volume", "sum"),
        minute_count=("_minute_dt", "nunique"),
    )
    # Reject incomplete buckets or gaps: every eligible 5m candle must contain
    # all five distinct 1m bars and must have fully closed.
    grouped = grouped[grouped["minute_count"] == 5].copy()
    grouped = grouped[
        grouped.index + pd.Timedelta(minutes=5) <= now_floor
    ].copy()
    if grouped.empty:
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "완료 5분봉 데이터 대기",
        }
    cumulative_volume = grouped["volume"].cumsum()
    grouped["vwap"] = (
        grouped["price_volume"].cumsum()
        / cumulative_volume.where(cumulative_volume > 0)
    )
    grouped = grouped[
        grouped.index + pd.Timedelta(minutes=5)
        >= pd.Timestamp(f"{today_key} 09:45")
    ]
    if grouped.empty:
        return {
            "decision": "WAIT", "eligible": True,
            "reason": "개장 후 15분 경과 대기",
        }

    latest = grouped.iloc[-1]
    bar_start = grouped.index[-1]
    bar_end = bar_start + pd.Timedelta(minutes=5)
    trigger = float(gate.get("trigger_price") or 0.0)
    low = float(latest.get("low") or 0.0)
    close = float(latest.get("close") or 0.0)
    vwap = float(latest.get("vwap") or 0.0)
    if (
        trigger > 0 and low <= trigger
        and close > trigger and vwap > 0 and close > vwap
    ):
        return {
            "decision": "BUY", "eligible": True,
            "stage": gate.get("stage"), "trigger_price": trigger,
            "entry_price": close, "vwap": vwap,
            "bar_start": bar_start.strftime("%Y-%m-%d %H:%M"),
            "entry_time": bar_end.strftime("%Y-%m-%d %H:%M"),
            "reason": (
                f"완료 5분봉 되돌림 회복 확인 | 기준가 {trigger:.2f} "
                f"| 저가 {low:.2f} | 종가 {close:.2f} | VWAP {vwap:.2f}"
            ),
        }
    return {
        "decision": "WAIT", "eligible": True,
        "stage": gate.get("stage"), "trigger_price": trigger,
        "last_close": close, "last_low": low, "vwap": vwap,
        "reason": (
            f"5분봉 진입 대기 | 기준가 {trigger:.2f} "
            f"| 최근 저가 {low:.2f} / 종가 {close:.2f} / VWAP {vwap:.2f}"
        ),
    }


def _soxl_split_live_entry_monitor(runtime, now_ny):
    """Observe staged-buy entry timing and write DECISION=BUY; never place orders."""
    if now_ny is None or now_ny.weekday() >= 5:
        return
    now_minutes = int(now_ny.hour) * 60 + int(now_ny.minute)
    if now_minutes < (9 * 60 + 45) or now_minutes >= (16 * 60):
        return
    # Poll once per completed 5-minute boundary, not on every quote refresh.
    if int(now_ny.minute) % 5 != 0:
        return
    if not isinstance(runtime, dict):
        return
    observer_state = LIVE_CONFIG.get("_SOXL_ACCUMULATION_PERSISTED_STATE")
    if not isinstance(observer_state, dict):
        observer_state = _soxl_accumulation_state_load()
        LIVE_CONFIG["_SOXL_ACCUMULATION_PERSISTED_STATE"] = observer_state
    latest_results = runtime.get("latest_watch_results")
    if not isinstance(latest_results, dict) or not latest_results:
        latest_results = observer_state.get("latest_results")
    if not isinstance(latest_results, dict):
        return
    entry_decisions = observer_state.setdefault("entry_decisions", {})
    if not isinstance(entry_decisions, dict):
        entry_decisions = {}
        observer_state["entry_decisions"] = entry_decisions
    ny_date = now_ny.strftime("%Y%m%d")
    for ticker, direction in (("SOXL", "BULLISH"), ("SOXS", "BEARISH")):
        if str(entry_decisions.get(ticker) or "") == ny_date:
            continue
        watch = latest_results.get(ticker)
        gate = _soxl_split_entry_gate(watch)
        if not gate.get("eligible"):
            continue
        try:
            minute_frame = fetch_usa_kis_minute_dataframe(ticker, force_refresh=True)
            live = _soxl_split_live_entry_decision(watch, minute_frame, now_ny)
        except Exception as exc:
            log_event_keepalive(
                f"SOXL_SPLIT_DECISION_ERROR_{ticker}",
                f"⚠️ [SPLIT DECISION] {ticker} 장중 판단 실패 "
                f"| {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
            continue
        if str(live.get("decision") or "") != "BUY":
            continue

        decision_record = dict(watch)
        decision_record["decision"] = "BUY"
        reason = (
            f"DECISION=BUY | {ticker} {live.get('reason') or '5분봉 진입 조건 충족'} "
            f"| 실제 주문은 실행하지 않음"
        )
        _soxl_split_sheet_log(
            decision_record,
            event="ENTRY_DECISION_BUY",
            ticker=ticker,
            direction=direction,
            reason=reason,
            extra={"entry_decision": live, "order_placed": False},
        )
        entry_decisions[ticker] = ny_date
        observer_state["entry_decisions"] = entry_decisions
        _soxl_accumulation_state_save(observer_state)
        log_event_keepalive(
            f"SOXL_SPLIT_DECISION_BUY_{ticker}_{ny_date}",
            f"🟢 [SPLIT DECISION] {ticker} BUY 판정 "
            f"| {live.get('reason')} | 주문 미실행",
            interval_sec=60,
        )


# A열은 항목 이름, B열은 최신 분석값이다. 새 기록은 매번 B열에 삽입해
# 기존 B열과 과거 기록을 오른쪽으로 이동시킨다.
SOXL_SPLIT_SHEET_HEADERS = [
    "EVENT", "TICKER", "DIRECTION", "BAR_DATE", "STATUS", "BUY_DECISION", "DECISION",
    "STAGE", "SCORE", "SCORE_COMPLETE", "CLOSE_USD", "HIGH_252_USD",
    "LOW_252_USD", "DRAWDOWN_52W_PCT", "DISTANCE_FROM_52W_LOW_PCT",
    "ATR14_USD", "ATR_PCT", "ATR_RATIO", "RSI14", "EMA20_USD",
    "SMA50_USD", "SMA200_USD", "WATCH_ZONE_LOW_USD", "WATCH_ZONE_HIGH_USD",
    "BUY1_TRIGGER_PRICE_USD", "BUY2_EMA20_PRICE_USD", "BUY3_SMA50_PRICE_USD",
    "RISK_SHOCK", "ENTRY_RISK_BLOCK", "INVALIDATED", "SELL_PRESSURE_STATUS",
    "SELL_PRESSURE_VOLUME_RATIO", "PRESSURE_EASING_SCORE",
    "PRESSURE_EASING_STREAK", "SOXX_DIRECTION", "SOXX_OK", "SOXX_SCORE",
    "SOX_DIRECTION", "SOX_CHANGE_3D_PCT", "SOX_SCORE", "MACRO_STATUS",
    "MACRO_SCORE", "NOMINAL_10Y_PCT", "REAL_10Y_PCT", "HY_OAS_PCT",
    "CREDIT_STRESS", "SEASONALITY_MONTH", "SEASONALITY_BIAS",
    "BEST_FUTURE_MONTHS", "REASON", "SCORE_COMPONENTS_JSON", "DETAIL_JSON",
]


def _soxl_split_update_range(worksheet, values, range_name):
    """Write a matrix with gspread 5.x/6.x-compatible argument ordering."""
    updater = getattr(worksheet, "update", None)
    if not callable(updater):
        raise RuntimeError("SPLIT 시트 update API 사용 불가")
    try:
        return updater(
            values, range_name=range_name, value_input_option="RAW"
        )
    except TypeError:
        return updater(
            range_name, values, value_input_option="RAW"
        )


def _soxl_split_append_rows(worksheet, rows):
    """Append a backup matrix in bounded batches."""
    rows = [list(row) for row in (rows or [])]
    if not rows:
        return
    append_rows = getattr(worksheet, "append_rows", None)
    if callable(append_rows):
        for offset in range(0, len(rows), 400):
            append_rows(rows[offset:offset + 400], value_input_option="RAW")
        return
    append_row = getattr(worksheet, "append_row", None)
    if not callable(append_row):
        raise RuntimeError("SPLIT 백업 append_rows API 사용 불가")
    for row in rows:
        append_row(row, value_input_option="RAW")


def _soxl_split_horizontal_snapshots(existing_values):
    """Convert the former one-row-per-ticker format to newest-first snapshots."""
    if not existing_values:
        return []
    legacy_headers = list(existing_values[0] or [])
    snapshots = []
    for legacy_row in existing_values[1:]:
        if not any(str(value or "").strip() for value in (legacy_row or [])):
            continue
        snapshot = {}
        for index, raw_header in enumerate(legacy_headers):
            field = str(raw_header or "").strip().upper()
            if not field:
                field = f"COLUMN_{index + 1}"
            snapshot[field] = (
                legacy_row[index] if index < len(legacy_row) else ""
            )
        for index in range(len(legacy_headers), len(legacy_row or [])):
            snapshot[f"COLUMN_{index + 1}"] = legacy_row[index]
        snapshots.append(snapshot)
    snapshots.sort(
        key=lambda item: str(item.get("TIMESTAMP_KST") or ""),
        reverse=True,
    )
    return snapshots


def _soxl_split_long_snapshots(existing_values):
    """Convert the previous FIELD/VALUE row format into one snapshot per ticker/date."""
    if not existing_values:
        return []
    raw_headers = list(existing_values[0] or [])
    header_map = {
        str(name or "").strip().upper(): index
        for index, name in enumerate(raw_headers)
        if str(name or "").strip()
    }
    required = (
        "TIMESTAMP_KST", "EVENT", "TICKER", "DIRECTION",
        "BAR_DATE", "FIELD", "VALUE",
    )
    if any(name not in header_map for name in required):
        raise RuntimeError("기존 SPLIT 세로형 헤더를 해석할 수 없습니다.")

    groups = {}
    for row in existing_values[1:]:
        if not any(str(value or "").strip() for value in (row or [])):
            continue
        metadata = tuple(
            str(row[header_map[name]] if header_map[name] < len(row) else "")
            for name in required[:5]
        )
        snapshot = groups.setdefault(
            metadata,
            dict(zip(required[:5], metadata)),
        )
        field = str(
            row[header_map["FIELD"]]
            if header_map["FIELD"] < len(row) else ""
        ).strip().upper()
        if field:
            snapshot[field] = (
                row[header_map["VALUE"]]
                if header_map["VALUE"] < len(row) else ""
            )
    return sorted(
        groups.values(),
        key=lambda item: str(item.get("TIMESTAMP_KST") or ""),
        reverse=True,
    )


def _soxl_split_snapshot_matrix(snapshots, field_order):
    """Build A=field labels, B=latest snapshot, C+=older snapshots."""
    snapshots = [item for item in (snapshots or []) if isinstance(item, dict)]
    fields = []
    seen = set()
    for raw_field in list(field_order or []) + [
        key for snapshot in snapshots for key in snapshot.keys()
    ]:
        field = str(raw_field or "").strip().upper()
        if not field or field == "TIMESTAMP_KST" or field in seen:
            continue
        seen.add(field)
        fields.append(field)

    matrix = [
        ["항목"] + [
            "" if snapshot.get("TIMESTAMP_KST") is None
            else snapshot.get("TIMESTAMP_KST", "")
            for snapshot in snapshots
        ]
    ]
    for field in fields:
        matrix.append(
            [field] + [
                "" if snapshot.get(field) is None else snapshot.get(field, "")
                for snapshot in snapshots
            ]
        )
    return matrix


def _soxl_split_backup_legacy_sheet(doc, existing_values, timestamp):
    """Back up the complete former SPLIT tab before changing its layout."""
    stamp = "".join(ch for ch in str(timestamp or "") if ch.isdigit())[:14]
    base = f"SPLIT_LEGACY_{stamp or 'MIGRATION'}"
    titles = {
        str(getattr(item, "title", "") or "")
        for item in (doc.worksheets() or [])
    }
    title = base
    suffix = 2
    while title in titles:
        title = f"{base}_{suffix}"
        suffix += 1

    max_columns = max((len(row) for row in existing_values or []), default=1)
    backup = doc.add_worksheet(
        title=title,
        rows=max(1000, len(existing_values or [])),
        cols=max(1, max_columns),
    )
    _soxl_split_update_range(backup, existing_values, "A1")
    copied_values = list(backup.get_all_values() or [])

    def normalize(rows):
        result = []
        for row in rows or []:
            cells = list(row or [])
            while cells and str(cells[-1] or "") == "":
                cells.pop()
            result.append(cells)
        return result

    if normalize(copied_values) != normalize(existing_values):
        raise RuntimeError(
            f"기존 SPLIT 백업 검증 실패 — {title} 보존 후 원본은 변경하지 않음"
        )
    return title


def _soxl_split_write_worker(worksheet, doc, existing_values, headers, record):
    """Create/append a snapshot while keeping metric names fixed in column A."""
    headers = list(headers or SOXL_SPLIT_SHEET_HEADERS)
    record = dict(record or {})
    now_value = str(record.get("TIMESTAMP_KST") or "")

    if not existing_values:
        field_order = [
            name for name in headers if str(name).strip().upper() != "TIMESTAMP_KST"
        ]
        field_order.extend(
            name for name in record
            if name not in field_order and name != "TIMESTAMP_KST"
        )
        first_column = [["항목"]] + [[name] for name in field_order]
        _soxl_split_update_range(worksheet, first_column, "A1")
        field_names = list(field_order)
    else:
        first_row = list(existing_values[0] or [])
        first_cell = str(first_row[0] if first_row else "").strip().upper()
        if first_cell in ("항목", "FIELD", "TITLE", "항목명"):
            if first_cell != "항목":
                worksheet.update_cell(1, 1, "항목")
            field_names = [
                str(row[0]).strip().upper()
                for row in existing_values[1:]
                if row and str(row[0] or "").strip()
            ]
        else:
            header_map = {
                str(name or "").strip().upper(): index
                for index, name in enumerate(first_row)
                if str(name or "").strip()
            }
            is_horizontal = (
                "TIMESTAMP_KST" in header_map
                and "TICKER" in header_map
                and "STATUS" in header_map
                and "FIELD" not in header_map
            )
            is_previous_long = (
                "TIMESTAMP_KST" in header_map
                and "FIELD" in header_map
                and "VALUE" in header_map
            )
            if not (is_horizontal or is_previous_long):
                raise RuntimeError(
                    "SPLIT 시트 형식을 확인할 수 없습니다. "
                    "기존 가로형 또는 최신 항목/값형 구조가 필요합니다."
                )

            backup_title = _soxl_split_backup_legacy_sheet(
                doc, existing_values, now_value
            )
            old_snapshots = (
                _soxl_split_horizontal_snapshots(existing_values)
                if is_horizontal
                else _soxl_split_long_snapshots(existing_values)
            )
            snapshots = [record] + old_snapshots
            field_order = [
                name for name in headers
                if str(name).strip().upper() != "TIMESTAMP_KST"
            ]
            matrix = _soxl_split_snapshot_matrix(snapshots, field_order)

            needed_rows = len(matrix)
            needed_columns = max((len(row) for row in matrix), default=1)
            current_rows = int(getattr(worksheet, "row_count", 0) or 0)
            current_columns = int(getattr(worksheet, "col_count", 0) or 0)
            if current_rows < needed_rows:
                worksheet.add_rows(needed_rows - current_rows)
            if current_columns < needed_columns:
                worksheet.add_cols(needed_columns - current_columns)

            worksheet.clear()
            _soxl_split_update_range(worksheet, matrix, "A1")
            log_to_file(
                f"✅ [SPLIT SHEET] 가로/구형 세로형을 항목-값형으로 변환 완료 "
                f"| backup={backup_title} | history={len(old_snapshots)}"
            )
            return True

    # Preserve existing/custom field labels in A and add any new metrics at the bottom.
    existing_values = list(worksheet.get_all_values() or [])
    # Keep the exact A-column row positions, including user-inserted blank rows.
    field_rows = [
        str(row[0] or "").strip().upper() if row else ""
        for row in existing_values[1:]
    ]
    seen_fields = {field for field in field_rows if field}
    desired_fields = [
        str(name or "").strip().upper()
        for name in headers
        if str(name or "").strip().upper() not in ("", "TIMESTAMP_KST")
    ]
    desired_fields.extend(
        str(name or "").strip().upper()
        for name in record
        if str(name or "").strip().upper() not in ("", "TIMESTAMP_KST")
    )
    missing_fields = []
    for field in desired_fields:
        if field not in seen_fields:
            seen_fields.add(field)
            missing_fields.append(field)

    if missing_fields:
        start_row = len(field_rows) + 2
        current_rows = int(getattr(worksheet, "row_count", 0) or 0)
        required_rows = start_row + len(missing_fields) - 1
        if current_rows < required_rows:
            worksheet.add_rows(required_rows - current_rows)
        _soxl_split_update_range(
            worksheet,
            [[field] for field in missing_fields],
            f"A{start_row}",
        )
        field_rows.extend(missing_fields)

    # insert_cols accepts one list per column; this creates a new B column.
    values_by_field = {
        str(key or "").strip().upper(): value
        for key, value in record.items()
        if str(key or "").strip().upper() != "TIMESTAMP_KST"
    }
    new_column = [now_value] + [
        (
            "" if not field or values_by_field.get(field) is None
            else values_by_field.get(field, "")
        )
        for field in field_rows
    ]
    worksheet.insert_cols(
        [new_column], col=2, value_input_option="RAW"
    )
    return True


def _soxl_audit_sheet_write_worker(worksheet_name, headers, record):
    """Write a new SPLIT snapshot into column B and shift previous snapshots right."""
    try:
        if str(worksheet_name or "").strip().upper() != "SPLIT":
            return False
        if _sheet_quota_is_blocked():
            log_event_keepalive(
                f"SOXL_AUDIT_SHEET_QUOTA_{worksheet_name}",
                f"⚠️ [{worksheet_name} SHEET] Google Sheets quota 보호 중 — 기록을 건너뜀",
                interval_sec=300,
            )
            return False
        client = get_gspread_client()
        if not client:
            return False
        spreadsheet_id = str(CONFIG.get("SPREADSHEET_ID") or "").strip()
        if not spreadsheet_id:
            log_event_keepalive(
                f"SOXL_AUDIT_SHEET_NO_ID_{worksheet_name}",
                f"⚠️ [{worksheet_name} SHEET] SPREADSHEET_ID 미설정 — 기록 불가",
                interval_sec=600,
            )
            return False

        with SHEET_LOG_INSERT_LOCK:
            doc = client.open_by_key(spreadsheet_id)
            worksheet = doc.worksheet(str(worksheet_name))
            existing_values = list(worksheet.get_all_values() or [])
            _soxl_split_write_worker(
                worksheet, doc, existing_values, headers, record
            )

        log_to_file(
            f"✅ [{worksheet_name} SHEET] 기록 완료 "
            f"| event={record.get('EVENT')} | ticker={record.get('TICKER') or '-'} "
            f"| latest=B / history=shifted-right"
        )
        return True
    except Exception as exc:
        log_event_keepalive(
            f"SOXL_AUDIT_SHEET_WRITE_ERROR_{worksheet_name}",
            f"⚠️ [{worksheet_name} SHEET] 기록 실패 | {type(exc).__name__}: {exc}",
            interval_sec=300,
        )
        return False

def _soxl_audit_sheet_queue(worksheet_name, headers, record):
    """Queue Google Sheets I/O away from the trading/order thread."""
    try:
        thread = threading.Thread(
            target=_soxl_audit_sheet_write_worker,
            args=(worksheet_name, headers, dict(record or {})),
            name=f"Snowball{worksheet_name.title()}SheetWriter",
            daemon=True,
        )
        thread.start()
        return True
    except Exception as exc:
        log_event_keepalive(
            f"SOXL_AUDIT_SHEET_QUEUE_ERROR_{worksheet_name}",
            f"⚠️ [{worksheet_name} SHEET] 기록 큐 생성 실패 | {type(exc).__name__}: {exc}",
            interval_sec=300,
        )
        return False


def _soxl_split_sheet_log(result, event="WATCH_UPDATE", ticker=None, direction=None, reason=None, extra=None):
    """Write daily SOXL/SOXS accumulation/DCA watcher results into SPLIT."""
    try:
        watch = result if isinstance(result, dict) else {}
        macro = watch.get("macro") if isinstance(watch.get("macro"), dict) else {}
        nominal = macro.get("nominal_10y") if isinstance(macro.get("nominal_10y"), dict) else {}
        real = macro.get("real_10y") if isinstance(macro.get("real_10y"), dict) else {}
        credit = macro.get("hy_oas") if isinstance(macro.get("hy_oas"), dict) else {}
        pressure = watch.get("selling_pressure") if isinstance(watch.get("selling_pressure"), dict) else {}
        sector = watch.get("sector") if isinstance(watch.get("sector"), dict) else {}
        sox = watch.get("sox") if isinstance(watch.get("sox"), dict) else {}
        season = watch.get("seasonality_current") if isinstance(watch.get("seasonality_current"), dict) else {}
        now_text = _as_kst_datetime().strftime("%Y-%m-%d %H:%M:%S")
        components = watch.get("score_components") if isinstance(watch.get("score_components"), dict) else {}
        details = {
            "buy1_confirmation": watch.get("buy1_confirmation"),
            "buy2_confirmation": watch.get("buy2_confirmation"),
            "buy3_confirmation": watch.get("buy3_confirmation"),
            "selling_pressure": pressure, "downside_scenario": watch.get("downside_scenario"),
            "macro": macro, "sector": sector, "sox": sox, "seasonality": season,
            "best_future_months": watch.get("best_future_months"),
            "extra": extra if isinstance(extra, dict) else {},
        }
        detail_json = json.dumps(details, ensure_ascii=False, default=str)
        if len(detail_json) > 6000:
            detail_json = detail_json[:5990] + "...[truncated]"
        best_months = watch.get("best_future_months") or []
        best_text = ", ".join(
            f"{int(item.get('month') or 0)}월({float(item.get('median_return_pct') or 0):+.1f}%)"
            for item in best_months if isinstance(item, dict)
        )
        record = {
            "TIMESTAMP_KST": now_text, "EVENT": str(event or "WATCH_UPDATE").upper(),
            "TICKER": str(ticker or watch.get("ticker") or "").upper(),
            "DIRECTION": str(direction or watch.get("target_direction") or "NEUTRAL").upper(),
            "BAR_DATE": str(watch.get("bar_date") or ""),
            "STATUS": str(watch.get("status") or ("DATA_WAIT" if not watch.get("ready") else "")),
            "BUY_DECISION": _soxl_split_buy_decision(watch),
            "DECISION": str(watch.get("decision") or _soxl_split_entry_gate(watch).get("decision") or "WAIT"),
            "STAGE": watch.get("stage"), "SCORE": watch.get("score"),
            "SCORE_COMPLETE": watch.get("score_complete"), "CLOSE_USD": watch.get("close"),
            "HIGH_252_USD": watch.get("high_252"), "LOW_252_USD": watch.get("low_252"),
            "DRAWDOWN_52W_PCT": watch.get("drawdown_pct"),
            "DISTANCE_FROM_52W_LOW_PCT": watch.get("distance_from_52w_low_pct"),
            "ATR14_USD": watch.get("atr14"), "ATR_PCT": watch.get("atr_pct"),
            "ATR_RATIO": watch.get("atr_ratio"), "RSI14": watch.get("rsi14"),
            "EMA20_USD": watch.get("ema20"), "SMA50_USD": watch.get("sma50"),
            "SMA200_USD": watch.get("sma200"), "WATCH_ZONE_LOW_USD": watch.get("watch_zone_low"),
            "WATCH_ZONE_HIGH_USD": watch.get("watch_zone_high"),
            "BUY1_TRIGGER_PRICE_USD": watch.get("buy1_trigger_price"),
            "BUY2_EMA20_PRICE_USD": watch.get("buy2_trigger_price"),
            "BUY3_SMA50_PRICE_USD": watch.get("buy3_trigger_price"),
            "RISK_SHOCK": watch.get("risk_shock"), "ENTRY_RISK_BLOCK": watch.get("entry_risk_block"),
            "INVALIDATED": watch.get("invalidated"),
            "SELL_PRESSURE_STATUS": pressure.get("status"),
            "SELL_PRESSURE_VOLUME_RATIO": pressure.get("volume_ratio"),
            "PRESSURE_EASING_SCORE": pressure.get("pressure_easing_score"),
            "PRESSURE_EASING_STREAK": pressure.get("pressure_easing_streak"),
            "SOXX_DIRECTION": sector.get("direction"), "SOXX_OK": sector.get("ok"),
            "SOXX_SCORE": sector.get("score"), "SOX_DIRECTION": sox.get("direction"),
            "SOX_CHANGE_3D_PCT": sox.get("change_3d_pct"), "SOX_SCORE": sox.get("score"),
            "MACRO_STATUS": macro.get("status"), "MACRO_SCORE": macro.get("score"),
            "NOMINAL_10Y_PCT": nominal.get("latest"), "REAL_10Y_PCT": real.get("latest"),
            "HY_OAS_PCT": credit.get("latest"), "CREDIT_STRESS": macro.get("credit_stress"),
            "SEASONALITY_MONTH": season.get("month"), "SEASONALITY_BIAS": watch.get("seasonality_bias"),
            "BEST_FUTURE_MONTHS": best_text, "REASON": str(reason or watch.get("reason") or ""),
            "SCORE_COMPONENTS_JSON": json.dumps(components, ensure_ascii=False, default=str),
            "DETAIL_JSON": detail_json,
        }
        return _soxl_audit_sheet_queue("SPLIT", SOXL_SPLIT_SHEET_HEADERS, record)
    except Exception as exc:
        log_event_keepalive(
            "SOXL_SPLIT_SHEET_BUILD_ERROR",
            f"⚠️ [SPLIT SHEET] 기록 데이터 생성 실패 | {type(exc).__name__}: {exc}",
            interval_sec=300,
        )
        return False


def _soxl_accumulation_state_default():
    return {"version": 2, "watch_states": {}, "latest_results": {}, "entry_decisions": {}}


def _soxl_accumulation_state_load():
    """Load only daily observer state; this file has no trade/order lifecycle data."""
    with SOXL_ACCUMULATION_STATE_LOCK:
        try:
            if not os.path.exists(SOXL_ACCUMULATION_STATE_PATH):
                # One-time migration: copy only DCA watch_states from the legacy
                # combined state file. Any active trade cycle/order state is ignored.
                legacy_path = os.path.join(SYS_DIR, "soxl_loop_state.json")
                if not os.path.exists(legacy_path):
                    return _soxl_accumulation_state_default()
                with open(legacy_path, "r", encoding="utf-8") as handle:
                    legacy = json.load(handle)
                legacy_watch_states = (
                    legacy.get("watch_states")
                    if isinstance(legacy, dict) else {}
                )
                migrated = {
                    "version": 1,
                    "watch_states": {
                        str(key).upper(): dict(value)
                        for key, value in (legacy_watch_states or {}).items()
                        if isinstance(value, dict)
                    },
                }
                if migrated["watch_states"]:
                    _soxl_accumulation_state_save(migrated)
                    log_event_keepalive(
                        "SOXL_ACCUMULATION_STATE_MIGRATED",
                        "✅ [SOXL DCA STATE] 기존 combined state에서 watch_states만 새 파일로 이전 "
                        "| active_cycle/주문 상태는 이전하지 않음",
                        interval_sec=600,
                    )
                return migrated
            with open(SOXL_ACCUMULATION_STATE_PATH, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
            if not isinstance(raw, dict):
                raise ValueError("observer state root is not an object")
            watch_states = raw.get("watch_states")
            if not isinstance(watch_states, dict):
                watch_states = {}
            latest_results = raw.get("latest_results")
            if not isinstance(latest_results, dict):
                latest_results = {}
            entry_decisions = raw.get("entry_decisions")
            if not isinstance(entry_decisions, dict):
                entry_decisions = {}
            return {
                "version": 2,
                "watch_states": {
                    str(key).upper(): dict(value)
                    for key, value in watch_states.items()
                    if isinstance(value, dict)
                },
                "latest_results": {
                    str(key).upper(): dict(value)
                    for key, value in latest_results.items()
                    if isinstance(value, dict)
                },
                "entry_decisions": {
                    str(key).upper(): str(value)
                    for key, value in entry_decisions.items()
                    if value not in (None, "")
                },
            }
        except Exception as exc:
            log_event_keepalive(
                "SOXL_ACCUMULATION_STATE_LOAD_ERROR",
                f"⚠️ [SOXL DCA STATE] 저장 상태 읽기 실패 — 새 감시 상태로 시작 "
                f"| {type(exc).__name__}: {exc}",
                interval_sec=600,
            )
            return _soxl_accumulation_state_default()


def _soxl_accumulation_state_save(state=None):
    """Atomically persist DCA watcher state independently of the removed trade LOOP."""
    with SOXL_ACCUMULATION_STATE_LOCK:
        try:
            current = state if isinstance(state, dict) else LIVE_CONFIG.get(
                "_SOXL_ACCUMULATION_PERSISTED_STATE"
            )
            if not isinstance(current, dict):
                return False
            watch_states = current.get("watch_states")
            if not isinstance(watch_states, dict):
                watch_states = {}
            latest_results = current.get("latest_results")
            if not isinstance(latest_results, dict):
                latest_results = {}
            entry_decisions = current.get("entry_decisions")
            if not isinstance(entry_decisions, dict):
                entry_decisions = {}
            payload = {
                "version": 2,
                "watch_states": {
                    str(key).upper(): dict(value)
                    for key, value in watch_states.items()
                    if isinstance(value, dict)
                },
                "latest_results": {
                    str(key).upper(): {
                        str(field): value for field, value in item.items()
                        if str(field) != "state"
                    }
                    for key, item in latest_results.items()
                    if isinstance(item, dict)
                },
                "entry_decisions": {
                    str(key).upper(): str(value)
                    for key, value in entry_decisions.items()
                    if value not in (None, "")
                },
            }
            os.makedirs(os.path.dirname(SOXL_ACCUMULATION_STATE_PATH), exist_ok=True)
            temp_path = SOXL_ACCUMULATION_STATE_PATH + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2, default=str)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, SOXL_ACCUMULATION_STATE_PATH)
            LIVE_CONFIG["_SOXL_ACCUMULATION_PERSISTED_STATE"] = payload
            return True
        except Exception as exc:
            log_event_keepalive(
                "SOXL_ACCUMULATION_STATE_SAVE_ERROR",
                f"⚠️ [SOXL DCA STATE] 저장 실패 | {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
            return False


def _manual_position_default_state():
    return {"version": 1, "updated_at": "", "positions": {}}


def _manual_position_load_state():
    with MANUAL_POSITION_STATE_LOCK:
        try:
            if not os.path.exists(MANUAL_POSITION_STATE_PATH):
                return _manual_position_default_state()
            with open(MANUAL_POSITION_STATE_PATH, "r", encoding="utf-8") as handle:
                state = json.load(handle)
            if not isinstance(state, dict):
                return _manual_position_default_state()
            if not isinstance(state.get("positions"), dict):
                state["positions"] = {}
            state.setdefault("version", 1)
            state.setdefault("updated_at", "")
            return state
        except Exception as exc:
            log_to_file(
                f"⚠️ [MANUAL POSITION] 상태 파일 읽기 실패: "
                f"{type(exc).__name__}: {exc}"
            )
            return _manual_position_default_state()


def _manual_position_save_state(state):
    if not isinstance(state, dict):
        return False
    with MANUAL_POSITION_STATE_LOCK:
        try:
            os.makedirs(os.path.dirname(MANUAL_POSITION_STATE_PATH), exist_ok=True)
            state["version"] = 1
            state["updated_at"] = datetime.now(
                ZoneInfo("Asia/Seoul")
            ).isoformat(timespec="seconds")
            temp_path = MANUAL_POSITION_STATE_PATH + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(state, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, MANUAL_POSITION_STATE_PATH)
            LIVE_CONFIG["_MANUAL_POSITION_STATE"] = state
            return True
        except Exception as exc:
            log_to_file(
                f"⚠️ [MANUAL POSITION] 상태 파일 저장 실패: "
                f"{type(exc).__name__}: {exc}"
            )
            return False


def _manual_position_get_state():
    state = LIVE_CONFIG.get("_MANUAL_POSITION_STATE")
    if not isinstance(state, dict) or not isinstance(state.get("positions"), dict):
        state = _manual_position_load_state()
        LIVE_CONFIG["_MANUAL_POSITION_STATE"] = state
    return state


def _manual_position_session(mode):
    mode = str(mode or "").upper().strip()
    now_kst = _as_kst_datetime()
    if mode == "USA":
        is_open, _reason = is_trading_day(mode="USA")
        session = get_usa_session(now_kst)
        return bool(is_open and session in ("DAY", "PREMARKET", "REGULAR", "AFTER")), session
    if mode == "KOR":
        is_open, _reason = is_trading_day(mode="KOR")
        hm = now_kst.hour * 100 + now_kst.minute
        active = bool(is_open and 900 <= hm < 1520)
        return active, "REGULAR" if active else "CLOSED"
    return False, "CLOSED"


def _manual_position_remove(state, ticker):
    ticker = str(ticker or "").upper().strip()
    positions = state.setdefault("positions", {})
    existed = positions.pop(ticker, None) is not None
    if existed:
        MANUAL_PROTECTED_TICKERS.discard(ticker)
        _manual_position_save_state(state)
        send_telegram_message(
            f"✅ [MANUAL POSITION] {ticker} 보유수량 0주 확인 — 자동 손절/익절 감시 종료",
            apply_direction_light=False,
        )
    return existed


def _range_guard_default_state():
    return {
        "version": 1,
        "active": False,
        "mode": "USA",
        "low": None,
        "high": None,
        "tickers": [],
        "exchanges": {},
        "pending_orders": {},
        "retry_after": {},
        "activated_at": "",
        "updated_at": "",
    }


def _range_guard_load_state():
    with RANGE_GUARD_STATE_LOCK:
        try:
            if not os.path.exists(RANGE_GUARD_STATE_PATH):
                return _range_guard_default_state()
            with open(RANGE_GUARD_STATE_PATH, "r", encoding="utf-8") as handle:
                state = json.load(handle)
            if not isinstance(state, dict):
                return _range_guard_default_state()
            state.setdefault("version", 1)
            state.setdefault("mode", "USA")
            state.setdefault("low", None)
            state.setdefault("high", None)
            state.setdefault("tickers", [])
            state.setdefault("exchanges", {})
            state.setdefault("pending_orders", {})
            state.setdefault("retry_after", {})
            state.setdefault("activated_at", "")
            state.setdefault("updated_at", "")
            if not isinstance(state.get("tickers"), list):
                state["tickers"] = []
            if not isinstance(state.get("exchanges"), dict):
                state["exchanges"] = {}
            if not isinstance(state.get("pending_orders"), dict):
                state["pending_orders"] = {}
            if not isinstance(state.get("retry_after"), dict):
                state["retry_after"] = {}
            state["tickers"] = sorted({
                str(ticker).upper().strip()
                for ticker in state["tickers"]
                if str(ticker or "").strip()
            })
            return state
        except Exception as exc:
            log_to_file(
                f"⚠️ [USA RANGE GUARD] 상태 파일 읽기 실패: "
                f"{type(exc).__name__}: {exc}"
            )
            return _range_guard_default_state()


def _range_guard_save_state(state):
    if not isinstance(state, dict):
        return False
    with RANGE_GUARD_STATE_LOCK:
        try:
            os.makedirs(os.path.dirname(RANGE_GUARD_STATE_PATH), exist_ok=True)
            state["version"] = 1
            state["updated_at"] = datetime.now(
                ZoneInfo("Asia/Seoul")
            ).isoformat(timespec="seconds")
            temp_path = RANGE_GUARD_STATE_PATH + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(state, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, RANGE_GUARD_STATE_PATH)
            LIVE_CONFIG["_RANGE_GUARD_STATE"] = state
            return True
        except Exception as exc:
            log_to_file(
                f"⚠️ [USA RANGE GUARD] 상태 파일 저장 실패: "
                f"{type(exc).__name__}: {exc}"
            )
            return False


def _range_guard_get_state():
    state = LIVE_CONFIG.get("_RANGE_GUARD_STATE")
    if not isinstance(state, dict) or not isinstance(state.get("tickers"), list):
        state = _range_guard_load_state()
        LIVE_CONFIG["_RANGE_GUARD_STATE"] = state
    return state


def _range_guard_remove_ticker(ticker, reason=""):
    ticker = str(ticker or "").upper().strip()
    if not ticker:
        return
    state = _range_guard_get_state()
    with RANGE_GUARD_STATE_LOCK:
        state["tickers"] = [
            item for item in (state.get("tickers") or [])
            if str(item).upper().strip() != ticker
        ]
        (state.get("pending_orders") or {}).pop(ticker, None)
        (state.get("retry_after") or {}).pop(ticker, None)
        if not state["tickers"]:
            state["active"] = False
        _range_guard_save_state(state)
    RANGE_GUARD_PENDING_TICKERS.discard(ticker)
    if ticker in MANUAL_PROTECTED_TICKERS:
        try:
            _manual_position_remove(_manual_position_get_state(), ticker)
        except Exception as exc:
            log_to_file(
                f"⚠️ [USA RANGE GUARD] {ticker} 수동보호 상태 정리 실패: {exc}"
            )
    if reason:
        log_to_file(f"✅ [USA RANGE GUARD] {ticker} 감시 해제 | {reason}")


def range_guard_thread():
    """Independent, persistent USA account-wide price-range SELL monitor.

    It is deliberately independent of /auto, /exit, /manual and IS_ENGINE_RUNNING.
    Only holdings captured when /rg <low> <high> is entered are monitored.
    """
    state = _range_guard_load_state()
    LIVE_CONFIG["_RANGE_GUARD_STATE"] = state
    LIVE_CONFIG["_USA_TICKER_EXCHANGE_MAP"] = dict(state.get("exchanges") or {})
    RANGE_GUARD_PENDING_TICKERS.clear()
    RANGE_GUARD_PENDING_TICKERS.update(
        str(ticker).upper().strip()
        for ticker in (state.get("pending_orders") or {})
    )
    log_to_file(
        f"🛡️ [USA RANGE GUARD] thread started | active={bool(state.get('active', False))} "
        f"| tickers={','.join(state.get('tickers') or [])}"
    )
    last_balance_refresh = 0.0

    while True:
        try:
            state = _range_guard_get_state()
            with RANGE_GUARD_STATE_LOCK:
                active = bool(state.get("active", False))
                low = float(state.get("low") or 0)
                high = float(state.get("high") or 0)
                tickers = list(state.get("tickers") or [])
                pending_orders = dict(state.get("pending_orders") or {})
                retry_after = dict(state.get("retry_after") or {})

            if not active:
                time.sleep(3.0)
                continue
            if not (low > 0 and high > low and low != float("inf") and high != float("inf")):
                log_to_file("❌ [USA RANGE GUARD] 저장된 가격 범위가 유효하지 않아 감시를 중단합니다.")
                with RANGE_GUARD_STATE_LOCK:
                    state["active"] = False
                    _range_guard_save_state(state)
                time.sleep(3.0)
                continue
            if not tickers:
                with RANGE_GUARD_STATE_LOCK:
                    state["active"] = False
                    _range_guard_save_state(state)
                time.sleep(3.0)
                continue

            # Do not act on stale/closed-session prices during the overnight gap.
            usa_session = get_usa_session()
            if usa_session not in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
                log_event_keepalive(
                    "USA_RANGE_GUARD_SESSION_WAIT",
                    f"🕒 [USA RANGE GUARD] 현재 세션={usa_session} — 새 실시간 가격이 제공되는 세션까지 감시 대기",
                    interval_sec=180,
                )
                time.sleep(5.0)
                continue

            now_ts = time.time()
            if now_ts - last_balance_refresh >= 15.0:
                account_balance(mode="USA", force=True)
                last_balance_refresh = now_ts

            cache = BALANCE_CACHE.get("USA", {}) or {}
            cache_ts = float(cache.get("timestamp", 0) or 0)
            cache_age = max(0.0, now_ts - cache_ts) if cache_ts > 0 else float("inf")
            if cache_age > 45.0:
                log_event_keepalive(
                    "USA_RANGE_GUARD_BALANCE_WAIT",
                    f"⏳ [USA RANGE GUARD] 계좌 잔고 확인이 오래됨(age={cache_age:.1f}s) — 매도 판단 보류",
                    interval_sec=30,
                )
                time.sleep(5.0)
                continue

            raw_holdings = cache.get("holdings") or {}
            holdings = {
                str(key).upper().strip(): value
                for key, value in raw_holdings.items()
                if isinstance(value, dict)
            }

            for ticker in tickers:
                info = holdings.get(ticker) or {}
                try:
                    qty = max(0.0, float(info.get("qty", 0) or 0))
                except (TypeError, ValueError, OverflowError):
                    continue
                if qty <= 0:
                    _range_guard_remove_ticker(ticker, "계좌 잔고에서 보유수량 0주 확인")
                    continue

                pending = pending_orders.get(ticker) or {}
                if pending:
                    order_no = str(pending.get("order_no") or "").strip()
                    last_query_ts = float(pending.get("last_query_ts", 0) or 0)
                    if order_no and now_ts - last_query_ts >= 15.0:
                        fill = _query_order_fill(
                            ticker, "SELL", "USA", order_no,
                            float(pending.get("requested_qty", qty) or qty),
                        )
                        status = str(fill.get("status") or "UNKNOWN").upper()
                        with RANGE_GUARD_STATE_LOCK:
                            current_state = _range_guard_get_state()
                            current_pending = (current_state.get("pending_orders") or {}).get(ticker) or {}
                            current_pending["last_query_ts"] = now_ts
                            current_pending["last_checked_status"] = status
                            current_pending["filled_qty"] = float(fill.get("filled_qty", 0) or 0)
                            current_pending["avg_fill_price"] = float(fill.get("avg_fill_price", 0) or 0)
                            current_state.setdefault("pending_orders", {})[ticker] = current_pending
                            _range_guard_save_state(current_state)

                        if status == "FILLED":
                            account_balance(mode="USA", force=True)
                            latest_cache = BALANCE_CACHE.get("USA", {}) or {}
                            latest_cache_ts = float(latest_cache.get("timestamp", 0) or 0)
                            if latest_cache_ts <= float(pending.get("submitted_at", 0) or 0):
                                log_event_keepalive(
                                    f"USA_RANGE_GUARD_FILLED_BALANCE_WAIT_{ticker}",
                                    f"⏳ [USA RANGE GUARD] {ticker} 체결은 확인됐으나 주문 후 잔고 갱신 대기",
                                    interval_sec=30,
                                )
                                continue
                            latest_holdings = latest_cache.get("holdings") or {}
                            latest_info = latest_holdings.get(ticker) or {}
                            latest_qty = max(0.0, float(latest_info.get("qty", 0) or 0))
                            if latest_qty <= 0:
                                _range_guard_remove_ticker(ticker, "KIS 주문체결조회 FILLED 및 잔고 0주 확인")
                            else:
                                with RANGE_GUARD_STATE_LOCK:
                                    current_state = _range_guard_get_state()
                                    current_state.setdefault("pending_orders", {}).pop(ticker, None)
                                    current_state.setdefault("retry_after", {})[ticker] = time.time() + 15.0
                                    _range_guard_save_state(current_state)
                                RANGE_GUARD_PENDING_TICKERS.discard(ticker)
                                log_to_file(
                                    f"⚠️ [USA RANGE GUARD] {ticker} 주문 FILLED 확인 후에도 "
                                    f"잔고 {latest_qty:g}주 남음 — 최신 잔고 기준으로 재감시"
                                )
                        else:
                            log_event_keepalive(
                                f"USA_RANGE_GUARD_ORDER_WAIT_{ticker}",
                                f"⏳ [USA RANGE GUARD] {ticker} 매도 주문 상태={status} "
                                f"| 체결={float(fill.get('filled_qty', 0) or 0):g}주 — 중복주문 방지 대기",
                                interval_sec=60,
                            )
                    continue

                if now_ts < float(retry_after.get(ticker, 0) or 0):
                    continue

                bid, ask = fetch_usa_bid_ask(ticker)
                current_price = float(bid or 0)
                if current_price <= 0:
                    current_price = float(fetch_current_price(ticker, mode="USA") or 0)
                if current_price <= 0 or current_price != current_price:
                    log_event_keepalive(
                        f"USA_RANGE_GUARD_QUOTE_WAIT_{ticker}",
                        f"⏳ [USA RANGE GUARD] {ticker} 유효한 현재가/매수호가 미확인 — 청산 판정 대기",
                        interval_sec=30,
                    )
                    continue

                side_text = "하한 미만" if current_price < low else ("상한 초과" if current_price > high else "")
                if not side_text:
                    continue

                # Refresh balance and quote again at the trigger; only sell the latest KIS-held quantity.
                account_balance(mode="USA", force=True)
                trigger_cache = BALANCE_CACHE.get("USA", {}) or {}
                trigger_cache_ts = float(trigger_cache.get("timestamp", 0) or 0)
                trigger_cache_age = max(0.0, time.time() - trigger_cache_ts) if trigger_cache_ts > 0 else float("inf")
                if trigger_cache_age > 45.0:
                    log_event_keepalive(
                        f"USA_RANGE_GUARD_TRIGGER_BALANCE_WAIT_{ticker}",
                        f"⏳ [USA RANGE GUARD] {ticker} 조건 도달했으나 잔고 갱신이 오래됨 — 주문 보류",
                        interval_sec=30,
                    )
                    continue
                trigger_holdings = trigger_cache.get("holdings") or {}
                trigger_info = trigger_holdings.get(ticker) or {}
                try:
                    sell_qty = max(0.0, float(trigger_info.get("qty", 0) or 0))
                except (TypeError, ValueError, OverflowError):
                    sell_qty = 0.0
                if sell_qty <= 0:
                    _range_guard_remove_ticker(ticker, "매도 직전 잔고 재확인 결과 이미 미보유")
                    continue

                trigger_bid, trigger_ask = fetch_usa_bid_ask(ticker)
                trigger_price = float(trigger_bid or 0)
                if trigger_price <= 0:
                    trigger_price = float(fetch_current_price(ticker, mode="USA") or 0)
                if trigger_price <= 0:
                    continue
                trigger_side_text = (
                    "하한 미만" if trigger_price < low
                    else ("상한 초과" if trigger_price > high else "")
                )
                if not trigger_side_text:
                    continue

                # Mark the ticker pending before sending the order so the other stop thread
                # cannot submit a duplicate SELL while the broker response is in flight.
                now_attempt = time.time()
                with RANGE_GUARD_STATE_LOCK:
                    current_state = _range_guard_get_state()
                    current_state.setdefault("pending_orders", {})[ticker] = {
                        "status": "SUBMITTING",
                        "order_no": "",
                        "requested_qty": sell_qty,
                        "submitted_at": now_attempt,
                        "last_query_ts": 0.0,
                        "last_checked_status": "SUBMITTING",
                    }
                    current_state.setdefault("retry_after", {}).pop(ticker, None)
                    _range_guard_save_state(current_state)
                RANGE_GUARD_PENDING_TICKERS.add(ticker)

                # If the holding was registered by /b, hand its own guard to the same pending SELL.
                manual_state = _manual_position_get_state()
                manual_position = (manual_state.get("positions") or {}).get(ticker)
                if isinstance(manual_position, dict):
                    manual_position.update({
                        "pending_side": "SELL_SUBMITTING",
                        "pending_reason": "RANGE_GUARD",
                        "pending_since_ts": now_attempt,
                        "pending_before_qty": sell_qty,
                        "pending_requested_qty": sell_qty,
                        "pending_order_no": "",
                        "last_attempt_ts": now_attempt,
                    })
                    _manual_position_save_state(manual_state)

                send_telegram_message(
                    f"🚨 [USA RANGE GUARD] {ticker} {trigger_side_text} — 전량 매도 실행\n"
                    f"• 현재가: ${trigger_price:,.2f} | 범위: ${low:,.2f} 미만 / ${high:,.2f} 초과\n"
                    f"• KIS 보유수량: {sell_qty:g}주 | /auto 및 /exit와 독립"
                )
                log_to_file(
                    f"🚨 [USA RANGE GUARD] trigger | {ticker} price={trigger_price:.4f} "
                    f"low={low:.4f} high={high:.4f} qty={sell_qty:g}"
                )

                order_ok = execute_order(
                    ticker,
                    "SELL",
                    sell_qty,
                    is_manual=True,
                    mode="USA",
                    single_attempt=True,
                    is_range_guard=True,
                )
                order_result = dict(get_current_order_result())
                order_no = str(order_result.get("order_no") or "").strip()
                order_status = str(order_result.get("status") or "UNKNOWN").upper()
                rejected = order_status in (
                    "REJECTED", "FAILED", "NOT_SENT", "BLOCKED",
                    "CANCELLED", "CANCELED",
                )
                accepted = bool(order_ok) or bool(order_no) or (
                    not rejected and order_status in (
                        "PENDING", "PARTIAL", "FILLED", "SUBMITTED",
                        "SUBMISSION_UNKNOWN", "UNKNOWN",
                    )
                )

                if accepted:
                    with RANGE_GUARD_STATE_LOCK:
                        current_state = _range_guard_get_state()
                        current_state.setdefault("pending_orders", {})[ticker] = {
                            "status": order_status,
                            "order_no": order_no,
                            "requested_qty": sell_qty,
                            "submitted_at": now_attempt,
                            "last_query_ts": 0.0,
                            "last_checked_status": order_status,
                        }
                        _range_guard_save_state(current_state)
                    if isinstance(manual_position, dict):
                        manual_position.update({
                            "pending_side": "SELL" if order_no else "SELL_UNCERTAIN",
                            "pending_reason": "RANGE_GUARD",
                            "pending_order_no": order_no,
                            "last_order_status": order_status,
                            "last_order_ok": bool(order_ok),
                        })
                        _manual_position_save_state(manual_state)
                    send_telegram_message(
                        f"🟡 [USA RANGE GUARD] {ticker} 매도 주문 접수/상태 확인 대기\n"
                        f"• 상태: {order_status} | 주문번호: {order_no or '확인 대기'}\n"
                        "• 잔고 0주 확인 전까지 중복 매도 주문을 보내지 않습니다."
                    )
                    log_to_file(
                        f"📤 [USA RANGE GUARD] submitted | {ticker} status={order_status} "
                        f"order_no={order_no or '-'} qty={sell_qty:g}"
                    )
                else:
                    with RANGE_GUARD_STATE_LOCK:
                        current_state = _range_guard_get_state()
                        current_state.setdefault("pending_orders", {}).pop(ticker, None)
                        current_state.setdefault("retry_after", {})[ticker] = time.time() + 20.0
                        _range_guard_save_state(current_state)
                    RANGE_GUARD_PENDING_TICKERS.discard(ticker)
                    if isinstance(manual_position, dict):
                        manual_position.update({
                            "pending_side": "",
                            "pending_reason": "",
                            "pending_order_no": "",
                            "pending_requested_qty": 0,
                            "last_order_status": order_status,
                            "last_attempt_ts": now_attempt,
                        })
                        _manual_position_save_state(manual_state)
                    send_telegram_message(
                        f"❌ [USA RANGE GUARD] {ticker} 매도 주문 전송 실패\n"
                        f"• 상태: {order_status} | 20초 후 조건을 다시 확인합니다."
                    )
                    log_to_file(
                        f"❌ [USA RANGE GUARD] order failed | {ticker} status={order_status}"
                    )

            time.sleep(5.0)

        except Exception as exc:
            log_to_file(
                f"❌ [USA RANGE GUARD] monitor error: "
                f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"
            )
            time.sleep(5.0)


def manual_position_guard_thread():
    """Monitor only /b-tracked positions, independently of /manual and /auto switches."""
    state = _manual_position_load_state()
    LIVE_CONFIG["_MANUAL_POSITION_STATE"] = state
    for tracked_ticker in (state.get("positions") or {}):
        MANUAL_PROTECTED_TICKERS.add(str(tracked_ticker).upper().strip())

    log_to_file(
        "🛡️ [MANUAL POSITION GUARD] 시작 "
        "| /b 전용 | /manual OFF 및 /auto OFF와 독립 "
        "| HARD_STOP_PERCENT_USA/KOR 손절 + PROFIT_PCT 익절"
    )

    while True:
        try:
            state = _manual_position_get_state()
            positions = state.setdefault("positions", {})
            if not positions:
                time.sleep(5.0)
                continue

            for ticker, position in list(positions.items()):
                ticker = str(ticker or "").upper().strip()
                if not isinstance(position, dict):
                    positions.pop(ticker, None)
                    _manual_position_save_state(state)
                    continue

                mode = str(position.get("mode") or "").upper().strip()
                if mode not in ("USA", "KOR"):
                    continue
                if bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)):
                    continue

                session_allowed, session = _manual_position_session(mode)
                if not session_allowed:
                    continue

                cache = BALANCE_CACHE.get(mode, {}) or {}
                cache_ts = float(cache.get("timestamp", 0) or 0)
                cache_age = time.time() - cache_ts if cache_ts > 0 else float("inf")
                if cache_age > 8.0:
                    try:
                        account_balance(mode=mode, force=True)
                    except Exception as balance_error:
                        log_event_keepalive(
                            f"MANUAL_POSITION_BALANCE_ERROR_{mode}",
                            f"⚠️ [MANUAL POSITION] {mode} 잔고 갱신 실패: {balance_error}",
                            interval_sec=60,
                        )

                cache = BALANCE_CACHE.get(mode, {}) or {}
                cache_ts = float(cache.get("timestamp", 0) or 0)
                cache_age = time.time() - cache_ts if cache_ts > 0 else float("inf")
                if cache_age > 45.0:
                    log_event_keepalive(
                        f"MANUAL_POSITION_BALANCE_STALE_{mode}",
                        f"🟡 [MANUAL POSITION] {mode} 잔고 스냅샷 오래됨(age={cache_age:.1f}s) — 매도 판단 보류",
                        interval_sec=60,
                    )
                    continue

                raw_holdings = cache.get("holdings") or {}
                holdings = {
                    str(key).upper().strip(): value
                    for key, value in raw_holdings.items()
                    if isinstance(value, dict)
                }
                holding = holdings.get(ticker) or {}
                try:
                    actual_qty = max(0.0, float(holding.get("qty", 0) or 0))
                    avg_price = max(0.0, float(holding.get("avg_price", 0) or 0))
                except (TypeError, ValueError, OverflowError):
                    continue

                if actual_qty <= 0:
                    _manual_position_remove(state, ticker)
                    continue

                pending_side = str(position.get("pending_side") or "").upper().strip()
                if pending_side == "BUY":
                    before_qty = max(0.0, float(position.get("pre_buy_qty", 0) or 0))
                    if actual_qty > before_qty and avg_price > 0:
                        profit_pct = float(position.get("profit_pct", 0) or 0)
                        stop_loss_pct = float(position.get("stop_loss_pct", 0) or 0)
                        position.update({
                            "status": "ACTIVE",
                            "qty": actual_qty,
                            "avg_price": avg_price,
                            "target_price": avg_price * (1.0 + profit_pct / 100.0),
                            "stop_price": avg_price * (1.0 - stop_loss_pct / 100.0),
                            "pending_side": "",
                            "pending_order_no": "",
                        })
                        _manual_position_save_state(state)
                        MANUAL_PROTECTED_TICKERS.add(ticker)
                        send_telegram_message(
                            f"✅ [MANUAL POSITION] {ticker} 지연 체결 확인\n"
                            f"• 보유: {actual_qty:g}주 | 평균단가: {avg_price:.2f}\n"
                            f"• 손절: -{stop_loss_pct:g}% | 익절: +{profit_pct:g}%",
                            apply_direction_light=False,
                        )
                    else:
                        order_no = str(position.get("pending_order_no") or "").strip()
                        if order_no:
                            fill = _query_order_fill(
                                ticker, "BUY", mode, order_no,
                                float(position.get("requested_qty", 0) or 0),
                            )
                            position["last_order_status"] = str(fill.get("status") or "UNKNOWN")
                            _manual_position_save_state(state)
                    continue

                if pending_side in ("SELL", "SELL_SUBMITTING", "SELL_UNCERTAIN"):
                    order_no = str(position.get("pending_order_no") or "").strip()
                    if order_no:
                        fill = _query_order_fill(
                            ticker, "SELL", mode, order_no,
                            float(position.get("pending_requested_qty", actual_qty) or actual_qty),
                        )
                        position["last_order_status"] = str(fill.get("status") or "UNKNOWN")
                        position["last_order_filled_qty"] = float(fill.get("filled_qty", 0) or 0)
                        position["last_order_fill_price"] = float(fill.get("avg_fill_price", 0) or 0)
                        _manual_position_save_state(state)
                    # Accepted/uncertain SELL is not blindly duplicated; wait for zero balance.
                    continue

                if avg_price <= 0:
                    log_event_keepalive(
                        f"MANUAL_POSITION_AVG_WAIT_{ticker}",
                        f"⏳ [MANUAL POSITION] {ticker} 평균매입단가 확인 대기 — 매도 판단 보류",
                        interval_sec=60,
                    )
                    continue

                position["qty"] = actual_qty
                position["avg_price"] = avg_price
                try:
                    profit_pct = float(position.get("profit_pct", 0) or 0)
                    stop_loss_pct = float(position.get("stop_loss_pct", 0) or 0)
                except (TypeError, ValueError, OverflowError):
                    continue
                if not (0.1 <= profit_pct <= 100.0 and 0.1 <= stop_loss_pct <= 50.0):
                    continue

                if mode == "USA":
                    bid, ask = fetch_usa_bid_ask(ticker)
                    price_digits = 2
                else:
                    bid, ask = fetch_kor_bid_ask(ticker)
                    price_digits = 0
                if bid <= 0 or (ask > 0 and ask < bid):
                    log_event_keepalive(
                        f"MANUAL_POSITION_QUOTE_WAIT_{ticker}",
                        f"⏳ [MANUAL POSITION] {ticker} 유효한 매수호가 미확인 — 손절/익절 판단 보류",
                        interval_sec=30,
                    )
                    continue

                current_bid = float(bid)
                if current_bid <= 0 or current_bid < avg_price * 0.1 or current_bid > avg_price * 3.0:
                    continue
                current_return = ((current_bid - avg_price) / avg_price) * 100.0

                exit_reason = ""
                if current_return <= -stop_loss_pct:
                    exit_reason = "STOP_LOSS"
                elif current_return >= profit_pct:
                    exit_reason = "TAKE_PROFIT"
                if not exit_reason:
                    continue

                now_ts = time.time()
                last_attempt = float(position.get("last_attempt_ts", 0) or 0)
                if now_ts - last_attempt < 30.0:
                    continue

                sell_qty = int(actual_qty)
                if sell_qty <= 0:
                    continue

                position.update({
                    "pending_side": "SELL_SUBMITTING",
                    "pending_reason": exit_reason,
                    "pending_since_ts": now_ts,
                    "pending_before_qty": actual_qty,
                    "pending_requested_qty": sell_qty,
                    "last_attempt_ts": now_ts,
                })
                _manual_position_save_state(state)

                try:
                    order_ok = execute_order(
                        ticker,
                        "SELL",
                        sell_qty,
                        order_price=round(current_bid, price_digits),
                        is_manual=True,
                        mode=mode,
                        single_attempt=True,
                    )
                    order_result = dict(get_current_order_result())
                    order_no = str(order_result.get("order_no") or "").strip()
                    order_status = str(order_result.get("status") or "UNKNOWN").upper()
                    accepted = bool(order_ok) or bool(order_no) or order_status in (
                        "PENDING", "PARTIAL", "FILLED", "SUBMITTED",
                        "SUBMISSION_UNKNOWN", "UNKNOWN",
                    )
                    if accepted:
                        position.update({
                            "pending_side": "SELL",
                            "pending_order_no": order_no,
                            "last_order_status": order_status,
                            "last_order_ok": bool(order_ok),
                            "last_order_filled_qty": float(order_result.get("filled_qty", 0) or 0),
                            "last_order_fill_price": float(order_result.get("avg_fill_price", 0) or 0),
                        })
                    else:
                        position.update({
                            "pending_side": "",
                            "pending_reason": "",
                            "pending_order_no": "",
                            "last_order_status": order_status,
                            "last_attempt_ts": now_ts,
                        })
                    _manual_position_save_state(state)

                    status_line = (
                        f"• 수익률: {current_return:+.2f}% | 주문상태: {order_status}"
                    )
                    send_telegram_message(
                        f"{'🛑' if exit_reason == 'STOP_LOSS' else '🎯'} [MANUAL {exit_reason}] {ticker}\n"
                        f"• 평균단가: {avg_price:.2f} | 현재 매도호가: {current_bid:.2f}\n"
                        f"• 손절선: -{stop_loss_pct:g}% | 익절선: +{profit_pct:g}%\n"
                        f"{status_line}\n"
                        f"• 전량 매도 요청: {sell_qty}주 | 주문번호: {order_no or '확인 대기'}\n"
                        "• 잔고 0주 확인 전에는 중복 매도하지 않습니다.",
                        apply_direction_light=False,
                    )
                except Exception as order_error:
                    position["pending_side"] = "SELL_UNCERTAIN"
                    position["pending_reason"] = exit_reason
                    position["last_order_status"] = "EXCEPTION"
                    position["last_error"] = f"{type(order_error).__name__}: {order_error}"
                    _manual_position_save_state(state)
                    log_to_file(
                        f"🛑 [MANUAL POSITION] {ticker} 매도 결과 불확실 — 재주문 중단: "
                        f"{type(order_error).__name__}: {order_error}"
                    )

        except Exception as exc:
            log_event_keepalive(
                "MANUAL_POSITION_GUARD_ERROR",
                f"⚠️ [MANUAL POSITION GUARD] 예외: {type(exc).__name__}: {exc}",
                interval_sec=60,
            )
        time.sleep(5.0)


# 11.30.17: Independent SOXL/SOXS INVEST watcher removed.

if __name__ == "__main__":
    try:
        sync_sheet_settings()
    except Exception as _startup_setting_error:
        log_to_file(
            f"⚠️ [STARTUP SETTING] Google Sheet 동기화 실패 — 코드 기본값/기존값 유지: "
            f"{type(_startup_setting_error).__name__}: {_startup_setting_error}"
        )
    log_to_file(
        f"🧭 [MAIN SIGNAL SOURCE] {MAIN_SIGNAL_SOURCE} (READ-ONLY DIAGNOSTIC) | "
        "AUTO DIRECTION/ENTRY: KOR flow+FX+Samsung+SK hynix score / USA SOXX constituents+macro score. "
        "Both evaluated on fresh minute data; 2 opposite samples confirm reversal. "
        "3m Bearish BOS is exit-only; KOR 15:15 KST and USA 15:50 NY forced liquidation."
    )
    log_to_file(
        "🔐 [TRADING POLICY] 일반 자동매매=OFF (서버 시작 관망) — /auto on 시 일반 자동 BUY/SELL 및 자동 손절 활성 "
        "| /manual 기본 OFF — /man on 시 수동 /b 신규 진입 허용 "
        "| /b 등록 포지션 손절/익절 감시는 /auto 및 /manual과 독립 "

    )
    t_kor_decision = threading.Thread(target=kor_session_vwap_thread, name="KorDecisionDataThread", daemon=True)
    t_stop = threading.Thread(target=stop_loss_thread, name="StopLossThread", daemon=True)
    t_tele = threading.Thread(target=telegram_command_thread, name="TelegramThread", daemon=True)
    t_decision_exit = threading.Thread(target=decision_engine_exit_monitor_thread, name="DecisionEngineExitMonitor", daemon=True)
    t_usa_regime = threading.Thread(target=usa_market_regime_thread, name="USAMarketRegime", daemon=True)
    t_manual_guard = threading.Thread(target=manual_position_guard_thread, name="ManualPositionGuard", daemon=True)
    t_range_guard = threading.Thread(target=range_guard_thread, name="USARangeGuard", daemon=True)
    t_kor_decision.start()
    t_stop.start()
    t_tele.start()
    t_decision_exit.start()
    t_usa_regime.start()
    t_manual_guard.start()
    t_range_guard.start()

    _system_start_msg = "🚀 [SYSTEM] SnowBall Engine 시작 | KOR/USA 매분 시장 종합점수 | 국장 삼성전자·SK하이닉스 필수 | 반대방향 2회 확인 | 장마감 전 전량청산"
    log_to_file(_system_start_msg)
    log_to_sheet_col(COL_SUMM, _system_start_msg)

    ny_tz = ZoneInfo("America/New_York")
    kr_reset_done_today = False
    us_reset_done_today = False
    _reset_now_kst = _as_kst_datetime()
    _reset_now_ny = _reset_now_kst.astimezone(ny_tz)
    last_check_day_kr = _reset_now_kst.day
    last_check_day_us = _reset_now_ny.day

    while True:
        try:
            now_kr = _as_kst_datetime()
            now_ny = now_kr.astimezone(ny_tz)

            if now_kr.day != last_check_day_kr:
                kr_reset_done_today = False
                last_check_day_kr = now_kr.day

            if now_ny.day != last_check_day_us:
                us_reset_done_today = False
                last_check_day_us = now_ny.day

            # 한국장 세션 점검: 08:30 이후 1회 (엔진 상태는 시장별 2일 주기 초기화)
            if (now_kr.hour > 8 or (now_kr.hour == 8 and now_kr.minute >= 30)) and not kr_reset_done_today:
                log_to_all(COL_SUMM, "🇰🇷 [SYSTEM] 한국장 거래일 세션 점검")
                _active_mode_for_kor_reset = str(
                    LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE
                ).upper().strip()
                maybe_rollover_engine_session("KOR")
                if _active_mode_for_kor_reset == "KOR":
                    LIVE_CONFIG["_TIMING_ALERT_LAST_TS"] = 0.0
                else:
                    log_to_file(
                        "🛡️ [KOR DAILY RESET] 활성시장은 " + _active_mode_for_kor_reset
                        + " | 한국장 초기화가 활성시장 타이밍/위험 상태를 변경하지 않음"
                    )
                sync_sheet_settings()
                kr_reset_done_today = True

            # USA daily counters reset only after the AFTER-market liquidation window
            # has ended at KST 07:00 (06:50~07:00 liquidation is unchanged).
            now_kst_us = now_kr
            kst_hm = now_kst_us.strftime("%H%M")
            after_liquidation_done_date = str(
                LIVE_CONFIG.get("_USA_AFTER_LIQUIDATION_DONE_DATE") or ""
            )
            usa_is_open_day, _usa_open_reason = is_trading_day(mode="USA")
            if (
                kst_hm >= "0700"
                and after_liquidation_done_date == now_ny.strftime("%Y%m%d")
                and usa_is_open_day
                and not us_reset_done_today
            ):
                log_to_all(
                    COL_SUMM,
                    f"🇺🇸 [SYSTEM] 미국 AFTER 종료(07:00 KST) 및 전량 청산 처리 후 일일 변수 초기화 "
                    f"(처리 완료 {now_kst_us.strftime('%H:%M')})"
                )
                _active_mode_for_usa_reset = str(
                    LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE
                ).upper().strip()
                maybe_rollover_engine_session("USA")
                if _active_mode_for_usa_reset == "USA":
                    LIVE_CONFIG["_TIMING_ALERT_LAST_TS"] = 0.0
                else:
                    log_to_file(
                        "🛡️ [USA DAILY RESET] 활성시장은 " + _active_mode_for_usa_reset
                        + " | 미국장 초기화가 활성시장 타이밍/위험 상태를 변경하지 않음"
                    )
                                    # Clear all premarket-only observers before the first new PRE snapshot.
                global_premarket_session_reset = LIVE_CONFIG.get("_PREMARKET_SESSION_RESET_KEYS")
                if not isinstance(global_premarket_session_reset, dict):
                    global_premarket_session_reset = {}
                usa_new_session_date = _session_date("USA")
                global_premarket_session_reset["USA"] = usa_new_session_date
                LIVE_CONFIG["_PREMARKET_SESSION_RESET_KEYS"] = global_premarket_session_reset
                USA_EARLY_NOTIFY_DONE = False
                USA_OPEN_NOTIFY_DONE = False
                sync_sheet_settings()
                save_engine_state()
                us_reset_done_today = True

            # ★ 9.20.9: Equity 기준값은 거래일 시작/재시작 시점이 아니라
            # 각 시장의 정규장 시작 시점에 1회만 캡처한다.
            ensure_session_equity_baseline()

        except Exception as e:
            log_to_file(f"❌ [MAIN LOOP ERROR] {e}")

        time.sleep(1)
  