# -*- coding: utf-8 -*-
"""SnowBall unified KOR/USA runtime entry point.

Completed 3-minute BOS is the sole official direction authority for both markets.
Market data, broker execution, position exits, and Telegram command handlers
are installed from focused runtime modules.
"""
# Version: 1.01.03
VERSION = "1.01.03"
# 1.01.03: Remove disconnected legacy score and strategy modules; preserve BOS direction and execution safeguards.
# 1.01.02: Unify KOR and USA official direction on completed 3-minute BOS; EMA/ETF stay diagnostic-only.
# 1.01.01: Export the USA pending-flip helper and align BOS-only timing diagnostics.
# 12.31.05: Canonicalize USA BOS-only direction state across process restarts.
# 12.31.04: Make all USA direction/status fallbacks BOS-only and align runtime diagnostics.
# 12.31.01: Show KIS USA total holdings, orderable quantity, and restricted-share difference in /bal.
# 12.30.10: Apply a 30-second cancel/verify/retry lifecycle to every BUY/SELL order; preserve partial fills and block uncertain cancels.
# 12.30.09: Cancel stale USA reversal targets before SELL and initialize the runtime market from worksheet settings.
# 12.30.08: Allow operator-confirmed stale SELL cleanup under AUTO OFF using only the read-only KIS balance endpoint; no order APIs are authorized.
# 12.30.06: Reconcile successful manual USA /se liquidation into CASH_WAIT only after a fresh KIS snapshot verifies SOXL and SOXS are both flat.
# 12.30.05: Preserve confirmed USA reversals through SELL and verified-flat reconciliation, then BUY the target ETF after a fresh source/risk check.
# 12.30.03: Require complete KIS account snapshots before AUTO ON and reconcile shared cash/holdings after every confirmed order fill.
# 12.30.02: Isolate KIS balance throttles by market; pace and require complete USA exchange snapshots before SWITCH BUY.
# 12.30.01: Show each USA ETF previous-close and previous completed three-minute price change in DIRECTION messages.
# 12.29.09: Remove ETF direction from the compact USA DIRECTION summary; retain detailed reference rows.
# 12.29.07: Wait for post-fill KIS balance snapshots before SWITCH/manual BUY; safely reconcile confirmed residual shares.
# 12.29.08: Exclude ETF Universe from official USA BULLISH/BEARISH direction; retain it as reference-only diagnostics.
# 12.29.05: Include detailed six-ETF universe inputs in the official USA DIRECTION Telegram message.
# 12.29.04: Use KIS response-receipt time for USA EMA freshness and auto-resolve daytime-feed clock zones.
# 12.29.03: Query standard and KIS daytime routes for every USA ETF during AFTER and record per-route fetch diagnostics.
# 12.29.02: Restore USA official-direction delivery by including the strategy ID in the shared status heading.
# 12.28.01: Require same-direction completed 3m BOS in addition to EMA and ETF-universe confirmation.
# 12.26.01: Add yellow WAIT markers to USA ETF diagnostics and preserve startup checkmark-before-market layout.
# 12.25.02: Color every standalone WAIT status label yellow in shared Telegram and worksheet messages.
# 12.25.01: Treat HARD_STOP_PERCENT_USA=0 as disabled without changing other risk exits.
# 12.24.13: Telegram SOXX .FAIL alerts and green/red direction labels in official direction status messages.
# 12.24.12: Distinguish USA QQQ/SOXX core alignment, core-vs-universe conflict, and ETF score/consensus WAIT reasons.
# 12.24.11: Preserve raw EMA candidate and show 2-bar confirmation progress while official USA direction stays WAIT.
# 12.24.10: Tighten USA EMA direction changes with stronger spread/slope thresholds and two consecutive completed 3m confirmations.
# 12.24.09: Add a display-only blue WAIT light when prior direction and ETF agree against EMA.
# 12.24.08: Unify scheduled SOXX checks with the exact Gemini-only /ai analyzer; allow failed schedule slots to retry.
# 12.24.07: Reconcile stale Decision Engine SELL latches through KIS cancel/fill lookup and require a post-cancel balance before retry.
# 12.24.06: Register the retired-Vertex exit-latch helper in the shared runtime so USA AUTO SELL can proceed.
# 12.24.05: Enforce EMA and same-direction ETF confirmation; SOXX rapid moves are risk-only.
# 12.24.04: Cancel and verify unfilled AUTO SELL orders before repricing and retrying remaining shares.
# 12.24.03: Allow USA BUY/SELL across all supported KIS sessions and carry holdings across market dates.
# 12.24.02: Start USA automatic order eligibility at KST 10:00 using the supported KIS DAY session.
# 12.24.01: Set the manual /ai prompt to the exact three-line SOXX market-direction request.
# 12.23.23: Give completed SOXX 1m rapid shocks top priority; bypass EMA and ETF direction confirmation.
# 12.23.22: Require the USA ETF-universe direction to confirm the EMA12/EMA26 direction proposal.
# 12.23.21: Simplify /ai to a short Gemini-only SOXX prompt; remove KIS snapshot input.
# 12.23.18: Promote completed SOXL 3m EMA12/EMA26 to official USA direction; ETF universe is reference-only (superseded by 12.23.22).
# 12.23.19: Export /ai retry helpers into the rebound server namespace; fix NameError on Gemini 5xx retry path.
# 12.23.17: Restore /ai as an immediate no-search Gemini assessment of today's SOXX KIS price/trend snapshot; send one BULLISH/BEARISH/NEUTRAL label.
# 12.23.16: Run Gemini SOXX semiconductor-news sentiment checks every three hours from 05:00 KST, including 02:00.
# USA completed 3m SOXL EMA12/EMA26 proposes direction; matching ETF-universe direction confirms it.
# 12.23.15: Promote weighted USA ETF score/consensus and aligned QQQ/SOXX to primary direction; retain 3m EMA as non-blocking diagnostics.
# 12.23.12: Require fresh, aligned QQQ/SOXX core ETF inputs and reweight valid optional support ETFs.
# 12.23.11: Remove the 5m box from official USA direction/entry gating; keep box calculations diagnostic-only.
# 12.23.10: Use available completed 5m bars for partial EMA12/EMA26 warmup and shrink the primary box to the available prior candles.\n# 12.23.09: Require a completed 5m close outside the prior 10-bar SOXL box after EMA and ETF confirmation; retain 1m20 as observation only.
# 12.23.08: Export the USA direction-change KST window helper into the rebound Market Regime runtime namespace.
# 12.23.07: Export the KIS daytime WebSocket worker and active-session guard into the shared server runtime before starting the 10:00 KST quote thread.
# 12.23.06: Open KIS USA DAY at 10:00 KST on weekdays in standard time, align the 24-hour direction-change cycle, and fail closed on unverified early-handoff SOXL/SOXS quotes.
# 12.23.05: Exempt restart notices from USA GAP/trade-only filters; show selected market on SYSTEM sheet row and audit channels independently.
# 12.23.04: Add read-only SOXL 15m/30m trend context observer; file-log only, no trade or order impact.
# 12.23.01: Replace USA pivot/micro/BOS/rapid reversal rules with completed 5m EMA12/26 trend-only direction; require 2-bar confirmation and publish WAIT when trend is unaligned.
# 12.22.14: Add latest-completed-3m micro HH+HL/LH+LL breakout priority over stale confirmed pivots; require completed-1m alignment and next-bar follow-through.
# 12.22.13: Promote confirmed HH+HL/LH+LL as pre-BOS candidates; require aligned completed 1m momentum plus next-bar follow-through; publish WAIT while opposing structure remains unconfirmed.
# 12.22.12: Allow counter-trend USA 3m BOS only after aligned completed 1m momentum and next-1m follow-through; reject rapid/BOS conflicts.
# 12.22.11: Add observer-only weighted six-ETF aggregate score and previous five-minute change light to USA ETF UNIVERSE log.
# 12.22.08: Accept confirmed swing-low/high BOS with aligned 5m trend; prevent stale HH/HL pivots from suppressing bearish continuation.
# 12.22.10: Add observer-only SOXL reversal diagnostics to USA status and TRADING summary.
# 12.22.09: Hold the last confirmed USA direction through pullbacks until opposite BOS and aligned completed 5m trend confirm.
# 12.22.07: Show quote freshness from actual completed market bar timestamps.
# 12.22.06: Restore file-only USA ETF reference snapshots/scores, prices, prior-close changes and freshness without affecting official direction.
# 12.22.05: Require HH/HL or LH/LL structure plus aligned 5m trend; demote LL rebound to observation and add 50/30/20 diagnostics.
# 12.22.04: Remove retired USA Vertex reversal settings and legacy alias migration; keep official SOXL pivot strategy and session handling.
# 12.22.03: Add confirmed SOXL LL +0.7% rebound BULLISH trigger; preserve existing pivot breakout/drawdown rules.
# 12.22.02: Add USA SOXL 3-minute pivot breakout strategy.
# 12.22.01: Disable all legacy direction/entry strategies; use one optional strategy plug-in and preserve execution/risk infrastructure.
# 12.20.01: Confirm opposite USA ETF consensus on two consecutive SOXL completed minutes; retain rapid-first reversal exception.
# 12.21.01: Add file-only five-minute ETF universe snapshots for KOR and USA.
# 12.19.01: Refresh unchanged KOR DATA_WAIT official direction rows every 5 minutes during regular session.
# 12.17.01: Use 100m SOXL 10m structure, two-bar reversal confirmation, a KST 11:00–10:00 23h cap window, and one RTH rapid-rebound exception.
# 12.16.07: USA account positions, including /b holdings, use direction reconciliation; countertrend 1m shocks do not override confirmed structure.
# 12.16.06: Treat AUTO OFF balance-check skips as expected; do not run automatic KIS account checks or adoption.
# 12.16.05: Add observer-only SOXL diagnostics with delayed 1/3/5/10-minute outcome tracking.
# 12.16.04: Use rolling 120-minute bars across timezone midnight; prioritize latest confirmed pivot sequence over endpoint return.
# 12.16.03: Preserve full same-session pattern lookback across restarts; require 100 bars and pivot-sequence agreement for 100m structure.
# 12.16.02: Label KOR crash-warning score direction as reference-only, separate from official pattern direction.
# 12.16.01: Unify KOR/USA official market direction on COMMON_PATTERN_ENGINE_V1; preserve existing order and risk gates.
# 12.15.25: Promote SOXL PATTERN_DETECT_V1 to the official USA direction source; keep the six-ETF score as reference only.
# 12.15.11: Normalize emoji-decorated direction labels before writing exact WAIT reasons to file logs.
# 12.15.10: Keep score/gap/consensus/WAIT and ETF provenance in file logs only; remove provenance from Telegram/TRADING.
# 12.15.09: Restore last official KOR/USA direction to Telegram and TRADING after restart; keep display-only until fresh evaluation.
# 12.15.08: Export the worksheet BUY/SELL/WAIT formatter into the shared runtime namespace.
# 12.15.07: Publish one identical official BULLISH/BEARISH/WAIT event to Telegram and TRADING.
# 12.15.06: Record BUY/SELL/WAIT in TRADING DECISION for official direction rows; label USA/KOR rows with their canonical direction engine.
# 12.15.03: Adjust official USA six-ETF weights to SOXX 40%, VIXY 25%, QQQ 20%, USO/IEF/UUP 5% each.
# 12.15.01: Make shared KOR/USA VERTEX_DETECTION_V3 the sole official direction source; ignore ABCD/STR direction paths.
# 12.14.19: Seed a separate 60+ session calibration store; keep live KIS bars as the only A/B/C signal input.
# 12.14.18: Align the first ETF price light with the existing market-impact inversion map (VIXY/USO/UUP); IEF remains direct.
# 12.14.16: Apply shared green/red/yellow lights to every displayed BULLISH/BEARISH/WAIT label; keep canonical machine signals unchanged.
# 12.14.13: Make Market Regime ABCD the sole official KOR/USA direction and trade signal source.
# 12.14.09: Log ABCD detected regime direction separately from entry-qualified direction.
# 12.14.08: Require valid live KIS Bid1/Ask1 for USA BUY; block stale-price fallback.
# 12.14.07: Discard stale USA Vertex exit latches before AUTO can replay retired-strategy sells.
# 12.15.02: Restore USA official direction to the six-ETF weighted score; BEARISH routes to SOXS BUY after verified-flat and entry-risk gates.
# 12.14.06: Use SOXL for USA Market Regime ABCD; publish active trend direction separately from observe-only entry gates.
# 12.14.05: Split logging/Telegram/Sheets, KIS, risk, guard, and session runtimes into modules.
# 12.14.04: Remove unreachable legacy observers and the unused market-time gate.
# 12.14.03: Guard USA STR diagnostics when no pending event exists during WAIT/initialization.
# 12.14.02: Pause USA KIS market-data requests during GAP/CLOSED; keep SQLite-backed observers active.
# 12.14.01: Resolve all runtime files relative to the local project directory.
# 12.13.08: Initial ABCD TRADING worksheet publisher.
# 12.13.07: Add read-only Market Regime Detector V1 with A/B/C strategies and combined rapid/strict-sideways D gate.
# 12.13.05: Unify /auto and deploy SOXL-only STR+PROB USA direction/entry flow.
# 12.12.14 (RETIRED IN 12.14.13): STR V1.1 was the USA direction source; KOR used VERTEX V3.
# 12.12.09: Apply the shared V3 split-pivot engines and direction coordinator to KOR KODEX 200 as well as USA SOXL.
# 12.12.02: Align USA startup direction notices with V3 inverse-high/standard-low rules.
# 12.12.01: Replace V3 five-close bearish logic with confirmed lower standard-pivot-low comparison.
# 12.11.29: Keep AUTO OFF market-close supervision silent while preserving all KIS API and order guards.
# 12.11.28: Show green/red/white traffic lights for each completed SOXL 1m close-to-close move.
# 12.11.27: Discard pre-restart SOXL 1m candles and rebuild Vertex direction only from fresh completed bars.
# 12.11.26: Fix Vertex V3 trigger_type initialization, enforce five-close bearish confirmation only, and log the latest seven completed SOXL 1m bars.
# 12.11.24: Fix USA Vertex runtime startup indentation error; preserve existing trade-adoption flow.
# 12.11.23: Add standard-pivot five-decline BEARISH confirmation and restart-time five-decline bearish bootstrap; keep rapid-move signals first.
# 12.11.21: Restore the agreed SOXL rapid-move thresholds to 1m ±1.00%, 2m ±1.25%, and 3m ±1.50%.
# 12.11.20: Route SOXL 1m/2m/3m rapid moves into official Vertex reversal and trade events; clear old pivot history at the shock bar and apply the 180s /auto on opposite-holding grace.
# 12.11.15: Throttle shared KIS balance refreshes and reduce stale pending-order wait noise without auto-clearing broker state.
# 12.11.14: Keep AUTO OFF close supervision read-only for strategy holdings; throttle close-loop balance refreshes.
# 12.11.13: Separate stale SOXL feed DATA_WAIT from the last confirmed Vertex direction; clarify KIS route clocks.
# 12.11.11: Diagnose SOXL KIS raw/parsed/stored candles and Vertex 1m/15m read counts.
# 12.11.07: Deduplicate Vertex BUY/SELL notifications by direction across new same-direction pivot pairs.
# 12.11.06: Hide internal signal IDs from trade notifications while retaining internal deduplication keys.
# 12.11.05: Publish only confirmed Vertex trade events to Telegram and TRADING; keep pivot/status notices in file logs.
# 12.11.04: Record confirmed Vertex BUY/SELL decisions before broker reconciliation and order gates.
# 12.10.42: Audit reversal SELL actions in TRADING independently of AUTO and retry failed sheet delivery.
# 12.10.40: Record explicit Telegram trading commands, including AUTO ON/OFF, in TRADING worksheet.
# 12.10.39: Fix Vertex reversal Telegram alerts failing on uninitialized entry_direction.
# 12.10.36: Read the SOXL Vertex ZigZag reversal percentage from the Google SETTING worksheet.
# 12.10.31: Prevent restored/same-direction Vertex states from liquidating opposite holdings; require a fresh confirmed direction reversal.
# 12.10.28: Send Vertex bootstrap/restart notices from the data path and log Telegram false returns.
# 12.10.26: Notify Telegram once on startup direction restore/bootstrap; preserve per-pivot notices.
# 12.10.25: Collect SOXL completed 1m candles independently for Vertex Detection; keep six-factor scoring unchanged.
# 12.10.24: Send Telegram immediately for each newly confirmed SOXL inverse pivot, independent of trade adapter gates.
# 12.10.23: Log each newly confirmed SOXL inverse pivot independently of Telegram delivery.
# 12.10.22: Restore the last saved Vertex Detection direction on restart.
# 12.10.15: AUTO ON/OFF gates only automatic KIS order submission; all monitoring, signals, alerts, sheets and reconciliation continue.
# 12.10.22: Trade only when a new inverse-pivot high changes the Vertex direction.
# 12.10.22: Deliver observer-only Vertex Detection notices and Vertex trade-event titles.
# 12.10.11: Fix unterminated USA session schedule string in the startup banner.
# 12.10.10: Add USA AFTER pre-GAP sell-only liquidation window; retain verified close supervisor safeguards.

# 12.10.09: Log six-ETF USA reference and quality diagnostics to file every five minutes; never use them for orders.
# 12.10.04: Use nearby green/orange shades for non-trade direction status lights.
# 12.10.22: Display USA Vertex Detection trade events with SOXL reference pricing.
# 12.10.22: Publish confirmed USA inverse-pivot vertex changes to Telegram.
# 12.09.22: Keep KOR/USA session notices file-log-only; never route them to TRADING.
# 12.09.22: Write only the first confirmed restart direction snapshot per selected market.
# 12.09.21: Bump the application build after SnowBall branding and version-isolation fixes.
# 12.09.20: Record only the existing startup version banner as the worksheet SYSTEM row.
# 12.09.16: Retired USA SOXX swing-structure algorithm (superseded by 12.10.22).

# 12.09.14: Confirm SOXX LH reclaim with two completed 1m closes; clarify SOXS direction.
# 12.09.12: Historical VIXY cache policy; retired from the Vertex direction algorithm.
# 12.09.11: Retired SOXX/VIXY direction model (superseded by 12.10.22).

# 12.09.09: Standardize strategy signals and publish confirmed trade events to Telegram and TRADING sheet.
# 12.09.08: Add KOR crash-risk early warning; alert-only, isolated from orders.

# 12.09.05: Fix midnight/DST clock rollover and align regression coverage.
# 12.09.04: Keep operational session notices in file logs, not TRADING sheet.
# 12.09.03: Keep non-trade market status and timing alerts out of TRADING sheet.
# 12.09.02: Wire the USA two-sample FAST timing notifier into the publication path.
# 12.09.01: Recognize current colored Decision Engine headings in TRADING sheet rows.
# 12.08.14: Keep two 5m timing confirmations but tolerate one delayed VIXY bar and explain alignment waits.
# 12.08.13: Extend USA to 23-hour sessions, preserve 05:50~06:00 KST USA liquidation, and trade AFTER through 10:00 ST / 09:00 DST.
# 12.08.12: Restore 12.07.01 USA scoring; MIXED swing structure no longer zeros QQQ/SOXX direction scores.
# 12.08.11: Send an immediate per-market startup wait notice; report the first directional PARTIAL result without weakening order confirmation.
# 12.08.10: Restore all six USA ETFs to direction scoring, retain sparse-support contributions, and use confirmed swing pivots for QQQ/SOXX.
# 12.08.09: Classify USA structure from confirmed swing pivots and report pivot diagnostics.
# 12.08.08: Use QQQ/SOXX/VIXY with HH/HL or LH/LL for USA direction; pause automatic Gemini queries.
# 12.08.07: Send read-only KOR/USA startup direction after the first valid evaluation.
# 12.08.06: Publish USA timing constants to rebound runtime functions.
# 12.08.05: Show KOR previous-close price changes alongside domestic factor scores.
# 12.08.04: Align KOR momentum-only fallback, consensus weights, and factor display with USA.
# 12.08.03: Require two consecutive completed 5m bars, READY inputs, and ±15 score for USA timing alerts.
# 12.08.02: Separate USA Flash Crash warnings from official two-sample Decision Engine direction and orders.
# 12.07.10: Export confirmed timing worksheet writer through runtime installer.
# 12.07.07: Show SOXL/KODEX 200 reference quotes in market-timing alerts regardless of direction.
# 12.07.06: Read new 21:00-03:55 ET overnight-exchange bars alongside KIS daytime feeds.
# 12.06.03: Add bidirectional KOR/USA rapid-move exits for long and inverse ETFs.
# 12.06.02: Extend one-minute flash-crash protection to USA SOXX/QQQ and one-cent-below-bid SOXL exits.
# 12.06.01: Add independent KOR 1m KODEX 200 flash-crash protection and one-ETF-tick-below-bid exits.
# 12.05.14: Display persisted 2-sample Decision Engine entry/reversal progress in status and startup Telegram notices.
# 12.05.13: Read KOR/USA Decision Engine allocation percentages from the SETTING worksheet.
# 12.05.12: Remove the 180s emergency Hard Stop arming delay after /auto on.
# 12.05.11: Show selected KOR/USA automatic-order rules in the /auto on confirmation.
# 12.05.10: On explicit AUTO enable, immediately exit retained holdings opposite the first fresh qualified direction.
# 12.05.09: Add daily AI USA weight proposals with SQLite shadow-only evaluation.
# 12.05.08: Align regression tests and report the active 60/40 momentum fallback share.
# 12.05.07: Align USA status text with 60/40 scoring and completed-bar price context.
# 12.04.19: Set session-aware KOR weights and fade stale domestic inputs during active U.S. sessions.
# 12.04.18: Render KOR's embedded U.S. ETF detail rows in the same format/order as USA.
# 12.04.17: Match KOR market-contribution legend order to the USA traffic-light format.
# 12.04.16: Put the KOR market-contribution legend before its traffic-light key.
# 12.04.15: Use the same USA ETF data/scoring path in KOR and compact KOR context labels.
# 12.04.13: Retry same-bucket market-data fetches after KIS token recovery.
# 12.04.12: Redact KIS request parameters in exceptions propagated to caller logs.
# 12.04.11: Add KIS connect-timeout circuit breaker and distinguish connect/read timeouts.
# 12.04.10: Compact USA ETF factor rows and show weighted total-score impact.
# 12.04.09: Arm restart notices for every selected KOR/USA market.
# 12.04.06: Align final regression assertions with current status and timing boundaries.
# 12.04.05: Harden shared runtime binding and align session/status diagnostics and regression coverage.
# 12.04.04: Persist explicit AUTO state; accept complete cold-start holdings and require fresh USA account snapshots.
# 12.04.03: Clarify USA factor lights as market contribution after inverse-risk adjustment.
# 12.04.02: Export USA empty-balance guard into the shared server namespace.
# 12.04.01: AUTO adopts and exits opposite-direction USA ETF holdings before any reverse entry.
# 12.03.35: Display USA ETF factor rows in VIXY, SOXX, QQQ, USO, IEF, UUP order.
# 12.03.34: Color USA factor rows by the sign of each displayed component score.
# 12.03.33: Prefix USA ETF Decision Engine rows with native completed-trend traffic lights.
# 12.03.32: Allow explicit Telegram BUY commands independently of AUTO/MANUAL toggles.
# 12.03.31: Show the current direction light beside the AUTO robot icon only while AUTO is ON.
# 12.03.30: Show USA ETF prices against the previous NY regular-session close.
# 12.03.29: Shorten USA /auto on notice to current session, order-window, and holding rules.
# 12.03.28: Use latest KIS 1m momentum for QQQ/SOXX/VIXY/USO when their trend leg is not ready.
# 12.03.27: Force-refresh KIS AccessToken once on explicit EGW00123 expiry responses.
# 12.03.26: Respect explicit CURRENT_MODE selection and suppress the unselected Decision Engine.
# 12.03.25: Require a fresh verified balance before declaring CLOSE+10 liquidation complete.
# 12.03.24: Use worksheet CLOSE times for buy cutoff and ten-minute KOR/USA position liquidation.
# 12.03.23: Intermediate KOR overnight-hold policy; superseded by worksheet CLOSE+10 liquidation in 12.03.24.
# 12.03.22: Suppress NEUTRAL score-slope timing alerts; require confirmed BULLISH/BEARISH state.
# 12.03.21: Persist daily risk counters/equity baselines across restarts and skip duplicate same-session resets.
# 12.03.20: Preserve fixed 70/30 trend-momentum allocation and guarantee USA snapshot session metadata.
# 12.03.19: Apply identical confirmed Telegram timing rules to KOR and USA; remove USA-only NEUTRAL core-ETF gate.
# 12.03.18: Fall back to each USA ETF’s newest persisted completed-cycle data when its current session feed is sparse.
# 12.03.12: BULLISH=BUY, BEARISH=SELL; second NEUTRAL uses total-score change.
# 12.03.11: Tie Telegram BUY/SELL timing alerts to actual strategy actions, not BULLISH/BEARISH alone.
# 12.03.10: Telegram sends confirmed buy/sell timing only, regardless of session; SESSION notices stay in Sheets.
# 12.03.09: Show live SETTING worksheet order windows and time-window status on session notices.
# 12.03.08: Send every KOR/USA Decision Engine status to Telegram, including PARTIAL and duplicate-bar snapshots.
# 12.03.07: Read KOR/USA order windows from SETTING worksheet; preserve 24h analysis.
# 12.03.06: Keep KOR/USA analysis and confirmed Telegram direction updates 24h; isolate order permissions.
# 12.03.04: Replace legacy no-trade schedules with one KST KOR/USA allowed-hours table.
# 12.03.02: Remove Telegram and worksheet status throttles; log each distinct evaluated bar and move signal lights to the start of Telegram titles.
# 12.03.01: Enforce a 60-second minimum between confirmed Decision Engine Telegram direction alerts; add USA tick timing diagnostics.
# 12.02.56: Extend NY regular-open order blackout to 08:40~10:00 local time.
# 12.02.52: Change KOR GAP order blackout to 08:50~10:30 KST.
# 12.02.52: Change KOR GAP order blackout to 08:50~10:30 KST.
# 12.02.51: Clarify ETF names in USA data-source diagnostic message.
# 12.02.50: Move USA regular-open order blackout to 08:40~09:40 New York local time.
# 12.02.46: Align runtime installer contract tests with exported per-symbol slow-history helpers.
# 12.02.45: Route IEF through NASDAQ-only history; persist KIS OAuth tokens and diagnose HTTP 403 responses.
# 12.02.44: Close SQLite test fixture connection and align USA route diagnostic tests.
# 12.02.42: Bind slow trend DB helpers and align regression coverage with IEF/UUP KIS routes.
# 12.02.41: Merge complete SQLite 1m aggregates into IEF/UUP slow 5m trend history.
# 12.02.40: Remove USA ETF age-based freshness gates, score decay, and cache expiry.
# 12.02.39: Refresh trend receipt metadata on valid parsed KIS responses even when no new completed 5m bar is stored.
# 12.02.37: Calculate completed-trend freshness from successful 5m data receipt time.
# 12.02.27: Keep last-known IEF/UUP macro context for up to 72h; use trend only, never cached 1m momentum.
# 12.02.25: Require QQQ/SOXX/VIXY core and weight sparse-regression trend quality.
# 12.02.24: Age-decay stale USA supporting ETF context; keep QQQ/SOXX strict.
# 12.02.23: Require fresh USA ETF inputs in every session and de-duplicate confirmed neutral exit alerts.
# 12.02.22: Preserve sparse trend wait reasons and use DECISION_ENGINE for all direction rows.
# 12.02.21: Score sparse completed ETF candles with elapsed-time horizons; retain real gaps.
# 12.02.20: Restore fixed-weight KOR/USA PARTIAL scoring, trend-only fallback and quality-complete DAY context.
# 12.02.18: Send KIS tr_cont on history pages; cache KOR context only after complete regular-session bar runs.
# 12.02.17: Use prior U.S. REGULAR-session SQLite context for KOR; paginate KIS history by NEXT/PINC/KEYB.
# 12.02.16: Expose all ETF exchange/interval fetch diagnostics; preserve fallback-route errors.
# 12.02.15: Store each U.S. ETF in its own SQLite DB; KOR and USA read one shared snapshot.
# 12.02.12: Use session-aware KIS PINC and report only missing forecast inputs in DATA_WAIT.
# 12.02.11: Compare all KIS USA ETF exchange routes and apply session-correct freshness gates.
# 12.02.10: Explain KIS token failures/cooldowns and fix KOR program-flow query parameters.
# 12.02.07: USA Decision Engine 24h analysis; centralized order blackout timetable (KST/NY).

# 12.02.06: Unify KOR/USA forecast scoring; strict complete inputs and 60% directional consensus.
# 12.02.05: Restore timezone in shared server namespace for KIS USA ETF snapshot collection.
# 12.02.04: Update startup regression tests to match the KIS-only market-data runtime.
# 12.02.03: Restore the KOR/USA scorer functions required by DecisionEngine after dead-code pruning.
# 12.02.02: Remove unreachable GainzAlgo, dead guards and unused legacy helpers; preserve active KOR/USA Decision Engine and position recovery.
# 12.02.01: Set direction boundaries to ±10 and require two-sample initial entry confirmation.
# 12.01.34: Enforce KIS-only sourcing for every U.S. ETF input.
# 12.01.33: Prefer KIS NYSE routing and completed-minute aggregation for UUP.
# 12.01.32: Export USA ETF input keys into the shared runtime namespace.
# 12.01.31: USA scores each completed 1m candle; native 5m structure remains the trend filter.
# 12.01.30: USA AUTO orders across supported sessions; disable USA EOD/overnight forced liquidation.
# 12.01.29: USA ETF positions exit after two distinct consecutive NEUTRAL samples.
# 12.01.26: Restrict USA Decision Engine analysis to 18:00~17:00 KST.
# 12.01.25: Reject stale SOXX from live scoring and report factor data ages.
# 12.01.24: Legacy Nasdaq-futures feed; retired for ETF-only market inputs in 12.01.27.
# 12.01.23: Allow prior-session USO data off-session and decode KIS permission errors.
# 12.01.21: Extract versioned engine-state persistence and recovery runtime.

# 12.05.01: Always start AUTO OFF; disable USA market-close liquidation and hold USA positions overnight.
# 12.08.05: Show prior-close price changes beside KOR Decision Engine factors.
# 12.11.01: Allow VERTEX_DETECTION_V3 confirmed pivot notices through Telegram.
# 12.11.18: Suppress AUTO OFF equity-baseline and startup-position KIS checks; resume after AUTO ON.
# Other ETF rows remain diagnostics; existing order and risk gates stay intact.
# 12.12.03: Gate confirmed V3 pivot events on a 0.30% minimum same-type pivot change.
# 12.12.04: Split USA BULLISH and BEARISH engines; a separate coordinator enforces alternation.
# 12.12.05: Correct USA Vertex trade-event labels to identify SOXL as the pivot reference instrument.
# 12.12.07: Correct the BEARISH Vertex explanation to identify standard-pivot-low decline.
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
import math
import sys
import time
import json
import re
import socket
import threading
import traceback
from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo
from rapid_move_direction import classify_rapid_move_direction
from telegram_direction_light import (
    format_direction_labels,
    infer_telegram_market,
    prepend_telegram_direction_light,
    normalize_telegram_market_title,
    move_telegram_title_lights_to_front,
    resolve_telegram_final_direction,
)
from telegram_html import escape_telegram_html
from auto_mode_state_runtime import save_auto_mode_state

# 11.30.17: Automatic direction and reversal are owned exclusively by the shared Decision Engine.
# Trend scoring uses completed source bars; no BOS, Stochastic, or legacy EMA strategy is loaded.
MARKET_REGIME_TRADING_ENABLED = True
# USA adaptive-weight Gemini remains disabled; SOXX news sentiment is a separate read-only observer.
USA_ADAPTIVE_WEIGHTS_ENABLED = False
SEMICONDUCTOR_NEWS_GEMINI_ENABLED = True
MARKET_REGIME_REVERSAL_CONFIRM_MINUTES = 2
MARKET_REGIME_EVALUATION_INTERVAL_SEC = 60.0
DECISION_ENGINE_TREND = "STRATEGY_PLUGIN_V1"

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

from sell_balance_verification import observe_sell_balance_snapshot
from usa_market_time import (
    usa_kis_bar_timezone,
    usa_exchange_clock_to_kst,
    usa_session_from_kst,
    usa_regular_session_bounds_kst,
)
from trading_time_policy import (
    is_trade_time_allowed, TRADE_ALLOWED_WINDOWS,
    get_trade_allowed_windows, get_market_close_window, parse_trade_time_value,
)
from dual_market_routing import (
    resolve_dual_market_auto_mode,
    normalize_sheet_current_mode,
    is_market_selected,
)
from market_regime_strategy import analyze_completed_close_points as analyze_market_trend


def kor_decision_context_default_state(session_date=""):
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


def kor_decision_context_reset_for_session(state, session_date):
    """Reset KOR market-input history for a new session while preserving old holdings."""
    current = dict(state or kor_decision_context_default_state())
    new_date = str(session_date or "")
    if current.get("session_date") == new_date:
        current.setdefault("minute_bars", [])
        current.setdefault("flow_history", [])
        current.setdefault("fx_points", [])
        return current
    next_state = kor_decision_context_default_state(new_date)
    old_position = current.get("position")
    if isinstance(old_position, dict) and _safe_float(old_position.get("qty"), 0.0) > 0:
        next_state["position"] = dict(old_position)
        next_state["overnight_position"] = True

    # Session counters/positions reset at the calendar boundary, but the
    # Decision Engine still needs the last completed KOR flow and FX samples
    # during nights, weekends and holidays. Preserve a bounded 7-day window.
    cutoff_ts = time.time() - 7.0 * 86400.0
    old_flow = current.get("flow_history")
    if isinstance(old_flow, list):
        next_state["flow_history"] = [
            dict(item) for item in old_flow
            if isinstance(item, dict)
            and _safe_float(item.get("timestamp"), 0.0) >= cutoff_ts
        ][-120:]
    old_fx = current.get("fx_points")
    if isinstance(old_fx, list):
        next_state["fx_points"] = [
            dict(item) for item in old_fx
            if isinstance(item, dict)
            and _safe_float(item.get("timestamp"), 0.0) >= cutoff_ts
        ][-180:]
    next_state["flow_last_poll_ts"] = _safe_float(
        current.get("flow_last_poll_ts"), 0.0
    )
    next_state["fx_last_poll_ts"] = _safe_float(
        current.get("fx_last_poll_ts"), 0.0
    )
    next_state["flow_status"] = str(
        current.get("flow_status") or "NOT_COLLECTED"
    )
    next_state["state_load_error"] = bool(current.get("state_load_error", False))
    return next_state


def analyze_kor_usdkrw_trend(points, now_ts, max_age_sec=300.0):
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
    trend_points = [
        {"timestamp": timestamp, "close": value}
        for timestamp, value in clean[-240:]
    ]
    trend = analyze_market_trend(trend_points, now_ts=now_ts)
    if age > float(max_age_sec) or len(recent_15) < 8 or len(recent_5) < 3 or not trend.get("ready"):
        return {
            "status": "STALE_OR_INSUFFICIENT", "down_stable": False, "up_stable": False,
            "last": latest, "timestamp": latest_ts, "age_sec": age,
            "sample_count_15m": len(recent_15),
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
        "last": latest, "timestamp": latest_ts, "age_sec": age,
        "change_15m_pct": change_15, "range_5m_pct": five_min_range,
        "stable_5m": stable, "sample_count_15m": len(recent_15),
        "trend": trend, "trend_score": trend.get("trend_score"),
        "points": [{"timestamp": ts, "close": value} for ts, value in clean[-180:]],
    }


import requests
import gspread
from google.oauth2.service_account import Credentials
from kis_token_store import (
    describe_http_error as describe_kis_http_error,
    load_access_token as load_kis_cached_access_token,
    save_access_token as save_kis_cached_access_token,
    token_cache_path as kis_access_token_cache_path,
)

# 11.10.02: Runtime-only cache; DataFrames are deliberately kept outside LIVE_CONFIG persistence.

# 표준 출력 라인 버퍼링
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)

print("\n\n\n\n\n")
print(f"🚀 [SYSTEM] Starting SnowBall Engine Control System ({VERSION})...\n")
print(f"🧪 [TEST] FORCE_TEST_MARKET={FORCE_TEST_MARKET} (기본 OFF)")


# ==============================================================================
# 2. Paths & Constants
# ==============================================================================
SYS_DIR = os.path.dirname(os.path.abspath(__file__))
GLOBAL_NEWS_STATE_PATH = os.path.join(SYS_DIR, "global_news_market_state.json")
GLOBAL_NEWS_LOCAL_STATE_PATH = os.path.join(SYS_DIR, "global_news_local_state.json")
GLOBAL_NEWS_MONITOR_POLL_SECONDS = 180
GLOBAL_NEWS_DIRECTION_ALERT_MIN_CONFIDENCE = 70.0
CONFIG_PATH = os.path.join(SYS_DIR, "config.json")
STATE_PATH = os.path.join(SYS_DIR, "trading_state.json")
DAILY_RISK_STATE_PATH = os.path.join(SYS_DIR, "daily_risk_state.json")
DAILY_RISK_STATE_LOCK = threading.RLock()
# 로그는 현재 프로젝트 로컬 폴더 아래 logs 에 날짜별로 보관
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
AUTO_SELL_CANCEL_UNCERTAIN_STATE_PATH = os.path.join(SYS_DIR, "auto_sell_cancel_uncertain.json")
AUTO_SELL_CANCEL_UNCERTAIN_STATE_LOCK = threading.RLock()
# Legacy path retained only to migrate a pre-existing verified holding once.
USA_SOXX_ORB_STATE_PATH = os.path.join(SYS_DIR, "usa_soxx_orb_state.json")
# Historical filename retained so existing Decision Engine positions/pending orders are restored safely.
DECISION_ENGINE_TRADE_STATE_PATH = os.path.join(SYS_DIR, "fast_stochastic_trade_state.json")
MARKET_REGIME_STATE_PATH = os.path.join(SYS_DIR, "market_regime_state.json")
MARKET_REGIME_STATE = None
MARKET_REGIME_STATE_LOCK = threading.RLock()
USA_MARKET_REGIME_HISTORY_PATH = os.path.join(SYS_DIR, "usa_market_regime_intraday_history.json")
SYMBOL_MARKET_DB_DIR = os.path.join(SYS_DIR, "symbol_market_db")
USA_MARKET_REGIME_HISTORY = None
USA_MARKET_REGIME_HISTORY_LOCK = threading.RLock()
USA_SOXX_ORB_STATE_LOCK = threading.RLock()
# Keep the historical filename so existing KOR strategy-owned positions can still be migrated safely.
KOR_DECISION_CONTEXT_STATE_PATH = os.path.join(SYS_DIR, "kor_vwap_strategy_state.json")
KOR_DECISION_CONTEXT_STATE = None
KOR_DECISION_CONTEXT_STATE_LOCK = threading.RLock()
# Prevent the AUTO KOR worker and explicit /mode kor path from processing the same KOR state concurrently.
KOR_DECISION_ENGINE_LOCK = threading.RLock()
TRADE_JOURNAL_MAX_TRADES = 200
BUFFER_FILE = os.path.join(SYS_DIR, "usa_buffer.json")
AUTO_MODE_STATE_PATH = os.path.join(SYS_DIR, "auto_mode_state.json")
AUTO_MODE_RESTORED_ENABLED = False  # 안전 정책: 서버 재시작 시 저장된 ON 상태를 복원하지 않는다.

# AUTO는 서버 시작 때 항상 OFF. 실주문은 사용자가 텔레그램에서 /auto on을 명시해야만 허용한다.
OBSERVATION_MODE = True
# USA: Decision Engine 분석은 24시간 유지하고, 보유 포지션은 추세/위험 청산 조건에서만 매도한다.
# 미국장 CLOSE 시각에는 강제 전량 청산하지 않고 다음 세션까지 보유할 수 있다.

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

# 12.04.11: Stop request pileups when the shared KIS gateway cannot establish TCP connections.
KIS_CONNECT_TIMEOUT_THRESHOLD = 3
KIS_CIRCUIT_COOLDOWN_SEC = 60.0
KIS_CONNECT_TIMEOUT_COUNT = 0
KIS_CIRCUIT_OPEN_UNTIL = 0.0
KIS_CIRCUIT_HALF_OPEN = False
KIS_CIRCUIT_LAST_LOG_TS = 0.0
KIS_CIRCUIT_LOG_INTERVAL_SEC = 15.0

# 락
KIS_API_LOCK = threading.Lock()


class KISCircuitOpenError(requests.exceptions.ConnectionError):
    """KIS gateway circuit is cooling down; the network request was not sent."""
# 11.28.06: Serialize K200F pre-open sampling and cache the prior night session summary.
K200F_PREOPEN_LOCK = threading.Lock()
KOR_NXT_PREMARKET_LOCK = threading.Lock()
KIS_TOKEN_LOCK = threading.Lock()
KIS_TOKEN_RETRY_AFTER = 0.0
KIS_TOKEN_LAST_FAIL_LOG_TS = 0.0
KIS_TOKEN_LAST_ERROR = ""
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
USA_DAYTIME_WS_THREAD = None
USA_VOLUME_STATE = {}
# 11.20.23: Observation-only Smart Money Flow monitor; consumes existing KIS quote snapshots.
# 11.25.05: Independent daily SOXL swing/seasonality observer; no order access.
MAX_BUFFER_LEN = 180

# The server still starts with /auto OFF; /auto on explicitly enables orders under existing safety gates.

# 라이브 설정 (구글 시트에서 동기화)
LIVE_CONFIG = {
    # /exit toggles the additional absolute-price exit monitor and blocks new automatic buys.
    "EXIT_CONTROL_ACTIVE": False,
    "EXIT_RANGE_HISTORY": False,
    "EXIT_RANGE_MIN": None,
    "EXIT_RANGE_MAX": None,
    "KOR_VERTEX_REVERSAL_PERCENT": 0.18,
    "KOR_VERTEX_MIN_DIRECTION_CHANGE_PERCENT": 0.15,
    "KOR_VERTEX_BULLISH_ENABLED": True,
    "KOR_VERTEX_BEARISH_ENABLED": True,
    "USA_VERTEX_BULLISH_ENABLED": True,
    "USA_VERTEX_BEARISH_ENABLED": True,
    "HARD_STOP_PERCENT": 1.50,          # 국장 하드스탑 (%)
    "HARD_STOP_PERCENT_USA": 3.00,      # 미장 비상 하드스탑 (%)
    "MAX_DAILY_TRADES": 6,
    "RESERVE_CASH": 0.0,
    "RESERVE_CASH_USD": 10.0,
    "PROFIT_PCT": 0.0,
    "MANUAL_TRADING_ENABLED": False,
    # Legacy worksheet flag retained for compatibility only; the separate KOR VWAP strategy is retired.
    "KOR_SESSION_VWAP_ENABLED": False,
    # The KOR Decision Engine context worker runs independently while the USA engine is active.
    "DUAL_MARKET_MONITOR_ENABLED": True,
    # Legacy worksheet alias: retained only as a fallback for old KOR allocation settings.
    "KOR_VWAP_ALLOCATION_PCT": 95.0,
    # The following entry/exit parameters are inert legacy worksheet keys.
    "KOR_VWAP_MIN_AVG_DAILY_RANGE_PCT": 0.60,
    "KOR_VWAP_STOP_LOSS_PCT": 0.40,
    "KOR_VWAP_TAKE_PROFIT_PCT": 0.65,
    "KOR_VWAP_RETEST_TOLERANCE_PCT": 0.08,
    # Legacy worksheet polling keys still control KOR investor-flow / FX context freshness.
    "KOR_VWAP_FLOW_POLL_SEC": 60.0,
    "KOR_VWAP_FLOW_MAX_AGE_SEC": 420.0,
    "KOR_VWAP_FX_POLL_SEC": 60.0,
    "KOR_VWAP_FX_MAX_AGE_SEC": 300.0,
    "DECISION_ENGINE_KOR_ALLOC_PCT": 95.0,
    "DECISION_ENGINE_USA_ALLOC_PCT": 50.0,
    "STOP_LOSS_COOLDOWN_SEC": 180,
    # 12.03.07: Google SETTING worksheet controls actual KOR/USA order windows (KST).
    "REGULAR_TRADING_HOURS_OPEN_KOR": "1030",
    "REGULAR_TRADING_HOURS_CLOSE_KOR": "1520",
    "REGULAR_TRADING_HOURS_OPEN_USA": "1000",
    "REGULAR_TRADING_HOURS_CLOSE_USA": "550",
    "MAX_DAILY_LOSS_PERCENT": 1.5,
    # 실제 계좌 Equity 기준 일일 손실 감시
    "DAILY_EQUITY_BASELINE": {},
    "DAILY_EQUITY_CURRENT": {},
    "DAILY_EQUITY_LOSS_PCT": {},
    "DAILY_EQUITY_SESSION": {},
    "DAILY_EQUITY_BASELINE_TS": {},
    "DAILY_EQUITY_SAMPLE_INTERVAL_SEC": 30,
    # Every BUY/SELL order gets 30 seconds before cancel-and-retry.
    "ORDER_RETRY_TIMEOUT_SEC": 30.0,
    "ORDER_FILL_VERIFY_TIMEOUT_SEC": 30.0,
    "ORDER_SELL_VERIFY_TIMEOUT_SEC": 30.0,
    "ORDER_CANCEL_VERIFY_TIMEOUT_SEC": 8.0,
    "ORDER_SELL_CANCEL_VERIFY_TIMEOUT_SEC": 8.0,
    "ORDER_SELL_ENGINE_PENDING_RECONCILE_AFTER_SEC": 15.0,
    "ORDER_SELL_CANCEL_VERIFY_INTERVAL_SEC": 0.75,
    "ORDER_MAX_ATTEMPTS": 3,
    "ORDER_SELL_MAX_ATTEMPTS": 3,
    "ORDER_FILL_VERIFY_INTERVAL_SEC": 2.0,
    "ORDER_BALANCE_VERIFY_INTERVAL_SEC": 5.0,
    # 전환 매도 주문의 최종 체결과 매도 후 신규 잔고를 최대 150초 확인한다.
    # 확인이 끝나기 전 반대 ETF 주문은 제출하지 않는다.
    "ORDER_SWITCH_SELL_WAIT_SEC": 150.0,
    "MANUAL_BUY_BALANCE_WAIT_SEC": 90.0,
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
    # 실제 시장 모드는 CURRENT_MODE=KOR/USA, 실제 시그널 엔진은 RESOLVED_ENGINE으로 관리한다.
    # TRADING 표시용 CURRENT_RESOLVED_MARKET_TYPE는 엔진명과 일치시킨다.
    "CURRENT_RESOLVED_MARKET_TYPE": "STRATEGY_PLUGIN_V1",
    # 10.07.01: 동일 방향 [매매 타이밍] 중복 Telegram 방지.
    "_LAST_TIMING_ALERT_DIRECTION": {},
    # 10.20.10: 시장별 마지막 성공 매매 알림 원문/시각을 저장해 재시작 시 복원한다.
    "_LAST_TIMING_ALERT_RECORD": {},
    # 10.08.08: 일일 횟수 제한 없음. 동일 방향 중복 + 10분 재전환 쿨다운만 유지.
    "_TIMING_ALERT_LAST_TS": 0.0,
    "RESOLVED_ENGINE": "STRATEGY_PLUGIN_V1",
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
    # 12.01.27: Raw SOX index input retired; Decision Engine uses the SOXX ETF.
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
    # 10.03.14: 시장별 Major Swing 파라미터 분리.
    "MAJOR_SWING_3M_LEFT_BARS": 4,
    "MAJOR_SWING_3M_RIGHT_BARS": 3,
    "": 0.50,
    "MAJOR_SWING_3M_MIN_GAP_BARS": 10,
    "MAJOR_SWING_3M_LEFT_BARS_USA": 3,
    "MAJOR_SWING_3M_RIGHT_BARS_USA": 4,
    "": 0.60,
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
    "OBSERVATION_MODE": OBSERVATION_MODE, # Shared KIS gate: enabled only by /auto on
    "AUTO_ENABLED": False,  # /auto: shared KIS gate for KOR Vertex and USA six-ETF score orders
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
    "USA": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {},
            "verified": False, "source": "", "provisional": False, "reconcile_required": False},
    "KOR": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {},
            "verified": False, "source": "", "provisional": False, "reconcile_required": False},
}
# 10.29.02: Account-ledger calls are serialized and rate-limited independently of force=True.
BALANCE_QUERY_LOCK = threading.RLock()
BALANCE_LAST_REQUEST_TS = {"KOR": 0.0, "USA": 0.0}
BALANCE_MIN_REQUEST_INTERVAL_SEC = 10.0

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


def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    print("❌ [CONFIG] config.json 파일이 존재하지 않습니다.")
    raise FileNotFoundError("❌ config.json을 찾을 수 없습니다.")


# 12.14.05: Domain runtime modules; all functions share this server namespace.
from telegram_notification_runtime import install_telegram_notification_runtime as _install_telegram_notification_runtime
globals().update(_install_telegram_notification_runtime(globals()))
from market_session_runtime import install_market_session_runtime as _install_market_session_runtime
globals().update(_install_market_session_runtime(globals()))
from kis_transport_runtime import install_kis_transport_runtime as _install_kis_transport_runtime
globals().update(_install_kis_transport_runtime(globals()))
from trade_risk_runtime import install_trade_risk_runtime as _install_trade_risk_runtime
globals().update(_install_trade_risk_runtime(globals()))
from position_guard_runtime import install_position_guard_runtime as _install_position_guard_runtime
globals().update(_install_position_guard_runtime(globals()))

CONFIG = load_config()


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


def is_observation_mode() -> bool:
    """Return whether the single shared /auto KIS authorization gate is OFF.

    USA six-ETF score signals use this same explicit switch. KOR keeps its
    existing strategy, but no background broker request is authorized until /auto on.
    Explicit Telegram manual orders continue to use their separate scoped gate.
    """
    config = globals().get("LIVE_CONFIG")
    if isinstance(config, dict) and bool(config.get("AUTO_ENABLED", False)):
        return False
    return bool(OBSERVATION_MODE)


def _manual_kis_access_active() -> bool:
    """True only inside the serialized, explicit Telegram manual-order scope."""
    return bool(getattr(ORDER_RESULT_LOCAL, "manual_kis_access", False))


def _readonly_kis_balance_access_active() -> bool:
    """True only inside the Telegram read-only balance-query scope."""
    return bool(getattr(ORDER_RESULT_LOCAL, "readonly_kis_balance_access", False))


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
        data = read_json_state_file(TRADE_JOURNAL_PATH)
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
    """저널을 공통 원자적 JSON 저장기로 기록한다."""
    try:
        data["updated_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat()
        write_json_state_file_atomic(
            TRADE_JOURNAL_PATH,
            data,
            ensure_ascii=False,
            indent=2,
            fsync=False,
        )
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


# ==============================================================================
# 6. Google Sheets
# ==============================================================================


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


def parse_allocation_pct_setting(raw_value):
    """Parse a worksheet allocation percentage; return None for blank/invalid values."""
    if raw_value is None or not str(raw_value).strip():
        return None
    try:
        clean_value = str(raw_value).replace("%", "").replace(",", "").strip()
        value = float(clean_value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value) or not 0.0 <= value <= 100.0:
        return None
    return value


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

        # 12.03.07: Dynamic order windows from the existing SETTING worksheet.
        # Blank/missing values preserve the last valid runtime value; invalid values
        # are rejected rather than widening or disabling the order safety gate.
        for _trade_time_key in (
            "REGULAR_TRADING_HOURS_OPEN_KOR",
            "REGULAR_TRADING_HOURS_CLOSE_KOR",
            "REGULAR_TRADING_HOURS_OPEN_USA",
            "REGULAR_TRADING_HOURS_CLOSE_USA",
        ):
            if _trade_time_key not in row:
                continue
            _raw_trade_time = row.get(_trade_time_key)
            if _raw_trade_time is None or not str(_raw_trade_time).strip():
                continue
            _parsed_trade_time = parse_trade_time_value(_raw_trade_time)
            if _parsed_trade_time is None:
                log_event_keepalive(
                    f"SETTING_INVALID_{_trade_time_key}",
                    f"⚠️ [SETTING] {_trade_time_key} 값 오류({_raw_trade_time!r}) — 마지막 정상값 유지",
                    interval_sec=300,
                )
                continue
            _normalized_trade_time = _parsed_trade_time.strftime("%H%M")
            if str(LIVE_CONFIG.get(_trade_time_key) or "") != _normalized_trade_time:
                LIVE_CONFIG[_trade_time_key] = _normalized_trade_time
                updated_keys.append(
                    f"{_trade_time_key}={_parsed_trade_time:%H:%M} KST"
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

        # 12.15.01: USA VERTEX_DETECTION_V3 uses the same KOR reversal/direction thresholds.
        # Legacy USA worksheet keys remain accepted for backward compatibility.
        _vertex_numeric_settings = (
            ("KOR_VERTEX_REVERSAL_PERCENT", 0.18),
            ("KOR_VERTEX_MIN_DIRECTION_CHANGE_PERCENT", 0.15),
        )
        for _vertex_key, _vertex_default in _vertex_numeric_settings:
            _raw_vertex_value = row.get(_vertex_key)
            if _raw_vertex_value is None or not str(_raw_vertex_value).strip():
                continue
            _vertex_value = parse_num(_raw_vertex_value, float("nan"))
            if math.isfinite(_vertex_value) and 0.05 <= _vertex_value <= 5.0:
                if float(LIVE_CONFIG.get(_vertex_key, _vertex_default)) != float(_vertex_value):
                    LIVE_CONFIG[_vertex_key] = float(_vertex_value)
                    updated_keys.append(f"{_vertex_key}={_vertex_value:g}%")
            else:
                log_event_keepalive(
                    f"SETTING_INVALID_{_vertex_key}",
                    f"⚠️ [SETTING] {_vertex_key} 값 오류({_raw_vertex_value!r}) — 0.05~5.0 범위 필요, 마지막 정상값 유지",
                    interval_sec=300,
                )


        # Each market's two VERTEX V3.1 side engines can be independently disabled.
        for _vertex_engine_key in (
            "KOR_VERTEX_BULLISH_ENABLED",
            "KOR_VERTEX_BEARISH_ENABLED",
            "USA_VERTEX_BULLISH_ENABLED",
            "USA_VERTEX_BEARISH_ENABLED",
        ):
            if _vertex_engine_key in row:
                _raw_engine_enabled = row.get(_vertex_engine_key)
                if _raw_engine_enabled is not None and str(_raw_engine_enabled).strip():
                    _engine_enabled = parse_bool(
                        _raw_engine_enabled,
                        default=bool(LIVE_CONFIG.get(_vertex_engine_key, True)),
                    )
                    if bool(LIVE_CONFIG.get(_vertex_engine_key, True)) != _engine_enabled:
                        LIVE_CONFIG[_vertex_engine_key] = _engine_enabled
                        updated_keys.append(f"{_vertex_engine_key}={_engine_enabled}")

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

        # 12.05.13: AUTO BUY allocation is configurable in SETTING (0~100%).
        # Blank values preserve the current runtime value; invalid values are rejected.
        for _allocation_key in (
            "DECISION_ENGINE_KOR_ALLOC_PCT",
            "DECISION_ENGINE_USA_ALLOC_PCT",
        ):
            if _allocation_key not in row:
                continue
            _raw_allocation_pct = row.get(_allocation_key)
            if _raw_allocation_pct is None or not str(_raw_allocation_pct).strip():
                continue
            _allocation_pct = parse_allocation_pct_setting(_raw_allocation_pct)
            if _allocation_pct is None:
                log_event_keepalive(
                    f"SETTING_INVALID_{_allocation_key}",
                    f"⚠️ [SETTING] {_allocation_key} 값 오류({_raw_allocation_pct!r}) "
                    "— 0~100% 범위 필요, 마지막 정상값 유지",
                    interval_sec=300,
                )
                continue
            if float(LIVE_CONFIG.get(_allocation_key, 0.0) or 0.0) != _allocation_pct:
                LIVE_CONFIG[_allocation_key] = _allocation_pct
                updated_keys.append(f"{_allocation_key}={_allocation_pct:g}%")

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

        # CURRENT_MODE: explicit KOR/USA worksheet values select one market.
        # AUTO is the only worksheet value that enables optional dual monitoring.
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

                active_mode = (
                    runtime_mode
                    if runtime_mode in ("KOR", "USA")
                    else LIVE_CONFIG.get("CURRENT_MODE")
                    if runtime_mode == "AUTO"
                    else "NONE"
                )
                if active_mode == "USA":
                    LIVE_CONFIG["CURRENT_LEV"] = "SOXL"
                    LIVE_CONFIG["CURRENT_INV"] = "SOXS"
                elif active_mode == "KOR":
                    LIVE_CONFIG["CURRENT_LEV"] = "069500"
                    LIVE_CONFIG["CURRENT_INV"] = "114800"

        if updated_keys:
            log_to_file(f"🔄 [SETTING] 시트 설정 변경 반영됨: {', '.join(updated_keys)}")

    except Exception as e:
        if "429" in str(e) or "Quota exceeded" in str(e):
            _sheet_quota_mark_blocked("SETTING 429")
        else:
            log_to_file(f"⚠️ [SETTING] 시트 설정 동기화 실패: {e}")
    finally:
        socket.setdefaulttimeout(default_timeout)


# ==============================================================================
# 8. Price & Balance
# ==============================================================================


# KIS account balance and normalized holdings are isolated from the entry point.
from account_runtime import install_account_runtime as _install_account_runtime
globals().update(_install_account_runtime(globals()))

def capture_daily_equity_baseline(mode, force=True, reason="SESSION"):
    """시장별 거래일 시작시 KIS 실제 계좌 평가금액을 손실한도 기준값으로 고정한다."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return 0.0
    # Defense in depth: direct callers must not refresh KIS equity while AUTO is OFF.
    if is_observation_mode():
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
        save_daily_risk_state(mode=mode, reason="EQUITY_BASELINE")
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
    # AUTO OFF never samples KIS equity, including forced callers after a manual trade.
    if is_observation_mode():
        return {
            "mode": mode,
            "baseline": float((LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get(mode, 0) or 0),
            "current": float((LIVE_CONFIG.get("DAILY_EQUITY_CURRENT") or {}).get(mode, 0) or 0),
            "loss_pct": float((LIVE_CONFIG.get("DAILY_EQUITY_LOSS_PCT") or {}).get(mode, 0) or 0),
            "limit_pct": abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5) or 1.5)),
            "shutdown": TRADING_SHUTDOWN_TODAY,
            "monitor_disabled": True,
        }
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
    save_daily_risk_state(mode=mode, reason=f"EQUITY_{reason}")
    return {"mode":mode,"baseline":baseline,"current":current,"loss_pct":loss,"limit_pct":limit_pct,"shutdown":TRADING_SHUTDOWN_TODAY}


# 11.30.17: Removed inactive NXT quote/Stochastic observation helper.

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
                    f"⚠️ [USA TREND CONTEXT] archive read failed {name}: "
                    f"{type(exc).__name__}: {exc}"
                )

        return [recovered[key] for key in sorted(recovered)[-max_rows:]]
    except Exception as exc:
        log_event_keepalive(
            "USA_GAINZ_CONTEXT_ARCHIVE_ERROR",
            f"⚠️ [USA TREND CONTEXT] 과거 완료봉 복구 실패: {type(exc).__name__}: {exc}",
            interval_sec=120,
        )
        return []


USA_PRICE_BUFFER = load_usa_buffer()

# On restart, import already-buffered completed rows into the permanent archive.
# The final row is still forming and is archived when the next minute/session begins.
for _archive_ticker, _archive_rows in list(USA_PRICE_BUFFER.items()):
    if isinstance(_archive_rows, list):
        for _archive_row in _archive_rows[:-1]:
            _archive_usa_session_bar(_archive_ticker, _archive_row)


ENGINE_SESSION_RESET_INTERVAL_DAYS = 2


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


from engine_state_runtime import install_engine_state_runtime as _install_engine_state_runtime
globals().update(_install_engine_state_runtime(globals()))
# KIS market-data acquisition is isolated from the server entry point.
from state_persistence_runtime import install_state_persistence_runtime as _install_state_persistence_runtime
globals().update(_install_state_persistence_runtime(globals()))
from daily_risk_state_runtime import install_daily_risk_state_runtime as _install_daily_risk_state_runtime
globals().update(_install_daily_risk_state_runtime(globals()))
from market_data_runtime import install_market_data_runtime as _install_market_data_runtime
globals().update(_install_market_data_runtime(globals()))

# A failed authorization attempt must not suppress the symbol's 5m/1m fetch
# for the rest of its current bucket after KIS has since issued a valid token.
# Keep ordinary empty-candle responses de-duplicated until the next bucket.
def _symbol_market_db_should_fetch(
    symbol, interval_minutes, source_exchange, source_session,
    cycle_key, bucket_key, now_ts=None,
):
    state = _symbol_market_db_get_fetch_state(
        symbol, interval_minutes, source_exchange, source_session, cycle_key
    )
    if not state:
        return True
    if str(state.get("bucket_key") or "") != str(bucket_key or ""):
        return True
    if bool(state.get("success")):
        return False

    error_text = str(state.get("message") or "").lower()
    message_code = str(state.get("message_code") or "").upper()
    auth_failure = (
        message_code == "EGW00123"
        or any(marker in error_text for marker in (
            "accesstoken", "access token", "egw00123",
            "인증 헤더", "토큰 재발급",
        ))
    )
    if not auth_failure:
        return False

    try:
        current_ts = float(time.time() if now_ts is None else now_ts)
    except (TypeError, ValueError, OverflowError):
        current_ts = time.time()
    access_token = str(globals().get("ACCESS_TOKEN") or "").strip()
    try:
        token_expires_at = float(globals().get("TOKEN_EXPIRE_TIME") or 0.0)
        token_retry_after = float(globals().get("KIS_TOKEN_RETRY_AFTER") or 0.0)
    except (TypeError, ValueError, OverflowError):
        return False

    # Match get_access_token()'s 10-minute safety margin. Only retry when the
    # replacement token is actually usable and the issuance cooldown has ended.
    token_recovered = (
        bool(access_token)
        and token_expires_at > current_ts + 600.0
        and token_retry_after <= current_ts
    )
    if token_recovered:
        logger = globals().get("log_to_file")
        if callable(logger):
            logger(
                f"♻️ [KIS DATA RETRY] {str(symbol or '').upper()} "
                f"{int(interval_minutes)}m 인증 복구 확인 — 동일 버킷 재조회"
            )
        return True
    return False


# 9. Order Execution
# ==============================================================================


# KIS order execution is isolated in its own module; all functions share server globals.
from order_execution_runtime import install_order_execution_runtime as _install_order_execution_runtime
globals().update(_install_order_execution_runtime(globals()))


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
    """Keep the visible strategy identifier aligned with the only active signal engine."""
    mode = str(market_mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "NONE").upper().strip()
    engine = "STRATEGY_PLUGIN_V1" if mode in ("KOR", "USA") else "NONE"
    LIVE_CONFIG["RESOLVED_ENGINE"] = engine
    LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = engine
    return engine


# ==============================================================================
# AUTO SUPPORT / RESISTANCE ENGINE
# KAIROS AUTO와 유사한 방식으로 1분봉의 Swing High/Low를 이용해
# 수평 지지/저항 + 대각 추세선 후보를 자동 탐색한다.
# ※ KAIROS 내부 알고리즘을 복제한 것이 아니라, 실시간 자동매매용으로 단순화한 구현.
# ==============================================================================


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


    # 10.14.14: 같은 모드 유지(keepalive)는 파일 로그에만 남기고 Google Sheets에는 기록하지 않는다.


# ==============================================================================
# 13. Risk / Stop-Loss Thread
# ==============================================================================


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
    timeout=90.0,
    interval=0.5,
    pre_position_qty=None,
):
    """Require a terminal KIS SELL result and post-fill fresh account snapshots.

    A balance response returned from the 10-second rate-limit cache is not a
    verification sample. A positive remainder is accepted only after two
    independent post-fill account responses and cannot exceed the quantity
    expected from the pre-sell position minus confirmed fills.
    """
    ticker = str(ticker or "").upper().strip()
    mode = str(mode or "").upper().strip()
    requested_qty = max(0.0, float(requested_qty or 0))
    order_result = dict(order_result or {})
    order_no = str(order_result.get("order_no") or "").strip()
    cancel_confirmed = bool(order_result.get("cancel_confirmed"))
    deadline = time.monotonic() + max(1.0, float(timeout or 1.0))
    interval = max(0.4, float(interval or 0.5))
    next_fill_query = 0.0
    initial_status = str(order_result.get("status") or "UNKNOWN").upper()
    last_fill = {
        "status": initial_status,
        "filled_qty": max(0.0, float(order_result.get("filled_qty", 0) or 0)),
        "avg_fill_price": max(0.0, float(order_result.get("avg_fill_price", 0) or 0)),
        "source": str(order_result.get("verify_source") or ""),
    }

    while time.monotonic() < deadline:
        now = time.time()
        if order_no and now >= next_fill_query:
            try:
                fill = _query_order_fill(
                    ticker, "SELL", mode, order_no, requested_qty
                ) or {}
                fill_status = str(fill.get("status") or "UNKNOWN").upper()
                if fill_status in ("FILLED", "PARTIAL", "NO_FILL", "UNKNOWN"):
                    fill_qty = max(
                        0.0, float(fill.get("filled_qty", 0) or 0)
                    )
                    # A later stale/unknown order lookup must not downgrade an
                    # already-confirmed terminal fill or reduce cumulative qty.
                    if (
                        fill_status != "UNKNOWN"
                        or last_fill["status"] in ("UNKNOWN", "PENDING")
                    ):
                        if last_fill["status"] != "FILLED" or fill_status == "FILLED":
                            last_fill["status"] = fill_status
                    last_fill["filled_qty"] = max(last_fill["filled_qty"], fill_qty)
                    fill_price = max(
                        0.0, float(fill.get("avg_fill_price", 0) or 0)
                    )
                    if fill_price > 0:
                        last_fill["avg_fill_price"] = fill_price
                    last_fill["source"] = str(fill.get("source") or last_fill["source"])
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
            next_fill_query = time.time() + 2.5

        terminal_fill = (
            (
                last_fill["status"] == "FILLED"
                and last_fill["filled_qty"] > 0
            )
            or (
                last_fill["status"] == "PARTIAL"
                and cancel_confirmed
                and last_fill["filled_qty"] > 0
            )
        )
        if terminal_fill:
            confirmed_at = time.time()
            last_sell_times = LIVE_CONFIG.setdefault("_LAST_SELL_FILL_TS", {})
            if isinstance(last_sell_times, dict):
                try:
                    confirmed_at = max(
                        confirmed_at,
                        float(last_sell_times.get(mode, 0.0) or 0.0),
                    )
                    last_sell_times[mode] = confirmed_at
                    # A delayed PENDING order may fill after execute_order returned;
                    # invalidate the old ledger again when that terminal fill is seen.
                    BALANCE_CACHE[mode]["timestamp"] = 0
                except (TypeError, ValueError, OverflowError, KeyError):
                    pass

            expected_remaining = None
            if pre_position_qty is not None:
                expected_remaining = max(
                    0.0,
                    float(pre_position_qty or 0)
                    - float(last_fill["filled_qty"] or 0),
                )

            remaining_timeout = max(
                22.0, deadline - time.monotonic()
            )
            try:
                balance_result = wait_until_sold(
                    ticker,
                    mode,
                    timeout=remaining_timeout,
                    interval=interval,
                    after_ts=confirmed_at,
                    expected_remaining_qty=expected_remaining,
                ) or {}
            except Exception as balance_error:
                log_to_file(
                    f"⚠️ [SWITCH SELL VERIFY] {ticker} 신규 잔고 확인 예외: "
                    f"{type(balance_error).__name__}: {balance_error}"
                )
                balance_result = {}

            balance_status = str(
                balance_result.get("status") or "UNVERIFIED"
            ).upper()
            remaining = balance_result.get("remaining_qty")
            if balance_status == "SOLD":
                log_to_file(
                    f"✅ [SWITCH SELL VERIFY] {ticker} 전량 청산 확인 "
                    f"| KIS={last_fill['status']} filled={last_fill['filled_qty']:g} "
                    f"| balance=0 | post_fill_samples={balance_result.get('samples', 0)} "
                    f"| ODNO={order_no or '-'}"
                )
                return {
                    "ok": True,
                    "status": "SOLD",
                    "remaining_qty": 0.0,
                    "filled_qty": last_fill["filled_qty"],
                    "fill_status": last_fill["status"],
                    "order_no": order_no,
                    "source": "FRESH_POST_FILL_BALANCE",
                    "samples": int(balance_result.get("samples", 0) or 0),
                }
            if balance_status == "PARTIAL":
                log_to_file(
                    f"🟡 [SWITCH SELL VERIFY] {ticker} 잔여수량 확정 "
                    f"| remaining={float(remaining or 0):g} "
                    f"| post_fill_samples={balance_result.get('samples', 0)} "
                    f"| expected_max={expected_remaining if expected_remaining is not None else 'N/A'}"
                )
                return {
                    "ok": False,
                    "status": "PARTIAL",
                    "partial_confirmed": True,
                    "remaining_qty": remaining,
                    "filled_qty": last_fill["filled_qty"],
                    "fill_status": last_fill["status"],
                    "order_no": order_no,
                    "source": "FRESH_POST_FILL_BALANCE",
                    "samples": int(balance_result.get("samples", 0) or 0),
                }
            return {
                "ok": False,
                "status": "UNVERIFIED",
                "remaining_qty": remaining,
                "filled_qty": last_fill["filled_qty"],
                "fill_status": last_fill["status"],
                "order_no": order_no,
                "source": "POST_FILL_BALANCE_NOT_CONFIRMED",
                "samples": int(balance_result.get("samples", 0) or 0),
            }

        if time.monotonic() >= deadline:
            break
        time.sleep(min(interval, max(0.0, deadline - time.monotonic())))

    return {
        "ok": False,
        "status": "UNVERIFIED",
        "remaining_qty": None,
        "filled_qty": last_fill["filled_qty"],
        "fill_status": last_fill["status"],
        "order_no": order_no,
        "source": last_fill.get("source") or "ORDER_NOT_TERMINAL",
        "samples": 0,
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

    # /sw 전환 수량은 반드시 현재 매도 시각 이후의 신규 KIS 잔고에서 결정한다.
    balance_check = _wait_for_fresh_account_balance(
        mode, timeout_sec=90.0, max_age_sec=15.0, poll_interval_sec=0.5
    )
    if not balance_check.get("ok"):
        reason = balance_check.get("reason") or "FRESH_BALANCE_TIMEOUT"
        _switch_wait_status(f"매도 전 최신 잔고 확인 실패: {reason}")
        send_telegram_message(
            f"🛑 [{source}] 최신 잔고를 확인하지 못해 SWITCH를 시작하지 않았습니다.\n"
            f"• 사유: {reason}\n"
            "• 잔고 확인 전에는 매도·반대 매수 주문을 보내지 않았습니다."
        )
        return False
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

        # Use the larger broker/journal position as a conservative upper bound.
        # This handles a broker snapshot that understated the pre-sell position.
        pre_position_qty = max(0.0, float(raw_qty))
        try:
            journal = _trade_journal_load()
            journal_positions = (
                journal.get("open_positions")
                if isinstance(journal, dict) else {}
            )
            journal_position = (
                journal_positions.get(f"{mode}:{ticker}")
                if isinstance(journal_positions, dict) else {}
            )
            if isinstance(journal_position, dict):
                pre_position_qty = max(
                    pre_position_qty,
                    float(journal_position.get("open_qty", 0) or 0),
                )
        except Exception as journal_error:
            log_to_file(
                f"⚠️ [{source}] {ticker} 저널 잔여수량 참고 실패: "
                f"{type(journal_error).__name__}: {journal_error}"
            )

        ticker_sold = False
        qty_to_sell = sell_qty

        # One initial liquidation plus up to two separately-confirmed residual
        # sells. Never retry an order whose terminal state is uncertain.
        for sell_round in range(3):
            if qty_to_sell <= 0:
                ticker_sold = True
                break

            if sell_round > 0:
                log_to_file(
                    f"🔄 [{source}] {ticker} 신규 잔고에서 잔여수량 확인 "
                    f"| round={sell_round + 1}/3 | qty={qty_to_sell:g}"
                )
                send_telegram_message(
                    f"🔄 [{source}] {ticker} 매도 후 잔여 {qty_to_sell:g}주 확인\n"
                    "• 새 KIS 잔고 2회 확인 완료\n"
                    "• 확인된 잔여 수량만 별도 매도합니다."
                )

            res = execute_order(
                ticker,
                "SELL",
                qty_to_sell,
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
                f"💰 [{source}][{ticker}] 매도 {qty_to_sell:g}주 "
                f"{'OK' if res else ('PENDING' if pending_manual_sell else 'FAIL')} "
                f"| status={order_status or '-'} | ODNO={order_no or '-'} "
                f"| round={sell_round + 1}/3"
            )

            if not res and not pending_manual_sell:
                error_text = str(
                    order_result.get("error")
                    or order_result.get("reason")
                    or order_status
                    or "ORDER_NOT_ACCEPTED"
                )
                _switch_wait_status(
                    f"{ticker} 매도 주문 실패: {error_text}", ticker
                )
                send_telegram_message(
                    f"❌ [{source}] {ticker} 매도 주문 실패\n"
                    f"• 주문상태: {order_status or 'NOT_SENT'}\n"
                    f"• 사유: {error_text}\n"
                    "• 반대 종목 매수는 진행하지 않았습니다."
                )
                return False

            wait_timeout = max(
                60.0,
                float(
                    LIVE_CONFIG.get("ORDER_SWITCH_SELL_WAIT_SEC", 150.0) or 150.0
                ),
            )
            if pending_manual_sell:
                log_to_file(
                    f"⏳ [{source}] {ticker} SELL 기존 주문 체결 대기 "
                    f"| ODNO={order_no} | 최대 {wait_timeout:.0f}초"
                )
                send_telegram_message(
                    f"⏳ [{source}] {ticker} 매도 주문 접수됨\n"
                    f"• 주문번호: {order_no}\n"
                    f"• KIS 체결조회와 매도 이후 신규 잔고를 최대 {wait_timeout:.0f}초 확인\n"
                    f"• 확인 전에는 {buy_ticker} 매수를 진행하지 않습니다."
                )

            verify = _wait_switch_sell_fully_closed(
                ticker=ticker,
                mode=mode,
                requested_qty=qty_to_sell,
                order_result=order_result,
                timeout=wait_timeout,
                interval=0.5,
                pre_position_qty=pre_position_qty,
            )

            if verify.get("ok"):
                ticker_sold = True
                log_to_file(
                    f"✅ [{source}] {ticker} 전량 매도 확인 "
                    f"| ODNO={order_no or '-'} "
                    f"| post_fill_samples={verify.get('samples', 0)}"
                )
                break

            remaining = verify.get("remaining_qty")
            remaining_text = (
                f"{float(remaining):g}주" if remaining is not None else "확인 불가"
            )
            terminal_order = (
                verify.get("fill_status") == "FILLED"
                or (
                    verify.get("fill_status") == "PARTIAL"
                    and bool(order_result.get("cancel_confirmed"))
                )
            )

            if (
                verify.get("partial_confirmed")
                and terminal_order
                and remaining is not None
                and float(remaining) > 0
                and sell_round < 2
            ):
                qty_to_sell = float(remaining)
                pre_position_qty = float(remaining)
                continue

            _switch_wait_status(
                f"{ticker} 매도 후 최신 잔고 미확인/잔여={remaining_text}",
                ticker,
            )
            if verify.get("partial_confirmed"):
                send_telegram_message(
                    f"🛑 [{source}] {ticker} 잔여 매도 확인\n"
                    f"• 기존 주문: {verify.get('fill_status', 'UNKNOWN')}\n"
                    f"• 실제 잔여: {remaining_text}\n"
                    "• 추가 정리 시도 한도 또는 주문 종료 확인 조건에 도달했습니다.\n"
                    f"• {buy_ticker} 매수는 보류합니다."
                )
            else:
                send_telegram_message(
                    f"🛑 [{source}] {ticker} 매도 체결/잔고 확인 대기\n"
                    f"• 주문번호: {order_no or '-'}\n"
                    f"• KIS 체결조회: {verify.get('fill_status', 'UNKNOWN')}\n"
                    f"• 잔여 보유: {remaining_text}\n"
                    "• 신규 잔고 확인 전 기존 주문을 중복 전송하지 않습니다.\n"
                    f"• {buy_ticker} 매수는 보류합니다."
                )
            return False

        if not ticker_sold:
            _switch_wait_status(
                f"{ticker} 잔여 수량 정리 시도 종료", ticker
            )
            return False

        sold_any = True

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


from telegram_commands_runtime import install_telegram_commands as _install_telegram_commands
globals().update(_install_telegram_commands(globals()))

# AUTO OFF blocks background KIS access. Explicit manual orders get a narrow
# scoped exception for balance/order/fill checks. /balance and the operator-confirmed
# /clearpending command get read-only account-balance GET access only. The thread-local
# scope always ends when the command returns.
_HANDLE_TELEGRAM_COMMAND_WITHOUT_MANUAL_KIS_SCOPE = handle_telegram_command
_MANUAL_KIS_ORDER_COMMANDS = frozenset({
    "/b", "/bu", "/buy", "/sell", "/se", "/sw", "/switch", "/swich",
})
_READONLY_KIS_BALANCE_COMMANDS = frozenset({"/bal", "/balance", "/clearpending"})


def handle_telegram_command(text, chat_id):
    command = str(text or "").strip().split(maxsplit=1)
    command = command[0].split("@", 1)[0].lower() if command else ""

    if command in _READONLY_KIS_BALANCE_COMMANDS and is_observation_mode():
        # This thread-local permission allows only account-balance GET requests.
        with ORDER_TRANSACTION_LOCK:
            previous = bool(getattr(ORDER_RESULT_LOCAL, "readonly_kis_balance_access", False))
            ORDER_RESULT_LOCAL.readonly_kis_balance_access = True
            try:
                log_to_file(
                    f"🔎 [READ-ONLY KIS SCOPE] AUTO OFF 잔고 조회만 허용 — {command}"
                )
                return _HANDLE_TELEGRAM_COMMAND_WITHOUT_MANUAL_KIS_SCOPE(text, chat_id)
            finally:
                ORDER_RESULT_LOCAL.readonly_kis_balance_access = previous

    if command not in _MANUAL_KIS_ORDER_COMMANDS:
        return _HANDLE_TELEGRAM_COMMAND_WITHOUT_MANUAL_KIS_SCOPE(text, chat_id)

    # Serialize with /auto on/off so a manual order cannot outlive its explicit
    # authorization window or race an AUTO OFF transition.
    with ORDER_TRANSACTION_LOCK:
        if not is_observation_mode():
            return _HANDLE_TELEGRAM_COMMAND_WITHOUT_MANUAL_KIS_SCOPE(text, chat_id)

        previous = bool(getattr(ORDER_RESULT_LOCAL, "manual_kis_access", False))
        ORDER_RESULT_LOCAL.manual_kis_access = True
        try:
            log_to_file(
                f"👤 [MANUAL KIS SCOPE] AUTO OFF 예외 허용 — {command} "
                "| 이 명령의 잔고·주문·체결 확인만 허용"
            )
            return _HANDLE_TELEGRAM_COMMAND_WITHOUT_MANUAL_KIS_SCOPE(text, chat_id)
        finally:
            ORDER_RESULT_LOCAL.manual_kis_access = previous


def telegram_command_thread():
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


# ==============================================================================
# KOR Decision Engine context collector: investor flow and USD/KRW trend
# ==============================================================================
def _kor_decision_context_state_load():
    global KOR_DECISION_CONTEXT_STATE
    with KOR_DECISION_CONTEXT_STATE_LOCK:
        if isinstance(KOR_DECISION_CONTEXT_STATE, dict):
            return KOR_DECISION_CONTEXT_STATE
        try:
            if os.path.exists(KOR_DECISION_CONTEXT_STATE_PATH):
                loaded = read_json_state_file(KOR_DECISION_CONTEXT_STATE_PATH)
                if not isinstance(loaded, dict):
                    raise ValueError("state root is not an object")
                state = kor_decision_context_default_state()
                state.update(loaded)
                for key in ("minute_bars", "flow_history", "fx_points"):
                    if not isinstance(state.get(key), list):
                        state[key] = []
                KOR_DECISION_CONTEXT_STATE = state
            else:
                KOR_DECISION_CONTEXT_STATE = kor_decision_context_default_state()
        except Exception as exc:
            KOR_DECISION_CONTEXT_STATE = kor_decision_context_default_state()
            KOR_DECISION_CONTEXT_STATE["state_load_error"] = True
            log_to_file(
                f"⚠️ [KOR CONTEXT STATE] 상태 파일 읽기 실패 — 신규 진입 차단 "
                f"| {type(exc).__name__}: {exc}"
            )
        return KOR_DECISION_CONTEXT_STATE

def _kor_decision_context_state_save(force=False):
    state = _kor_decision_context_state_load()
    now_ts = time.time()
    if not force and now_ts - float(state.get("last_save_ts", 0) or 0) < 20.0:
        return True
    try:
        state["last_save_ts"] = now_ts
        write_json_state_file_atomic(
            KOR_DECISION_CONTEXT_STATE_PATH,
            state,
            ensure_ascii=False,
            indent=2,
            default=str,
            fsync=True,
        )
        return True
    except Exception as exc:
        log_to_file(
            f"⚠️ [KOR CONTEXT STATE] 상태 저장 실패 "
            f"| {type(exc).__name__}: {exc}"
        )
        return False

def _fetch_kor_investor_flow_row(market_code, sector_code):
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


def _fetch_kor_program_flow():
    """Return only an explicit total row; do not sum investor rows or infer a total."""
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/investor-program-trade-today"
    headers = build_headers("HHPPG046600C1")
    if not headers:
        return None
    response = kis_request(
        "GET", url, headers=headers,
        params={
            "EXCH_DIV_CLS_CODE": "J",  # KRX
            "MRKT_DIV_CLS_CODE": "1",  # KOSPI
        },
        timeout=6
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


def _collect_kor_market_flow(force=False):
    state = _kor_decision_context_state_load()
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
            "KOR_CONTEXT_FLOW_MOCK_UNSUPPORTED",
            "⚠️ [KOR CONTEXT FLOW] KIS 모의투자 환경은 투자자별 선물/현물 수급 표본을 지원하지 않음 "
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
        futures_row = _fetch_kor_investor_flow_row("K2I", "F001")
    except Exception as exc:
        errors.append(f"선물:{type(exc).__name__}:{str(exc)[:100]}")
    try:
        spot_row = _fetch_kor_investor_flow_row("KSP", "0001")
    except Exception as exc:
        errors.append(f"현물:{type(exc).__name__}:{str(exc)[:100]}")
    try:
        program_amount = _fetch_kor_program_flow()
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
            "📡 [KOR CONTEXT FLOW] 수급 표본 저장 "
            f"| futures_foreign={sample['futures_foreign_net_qty']} "
            f"| futures_institution={sample['futures_institution_net_qty']} "
            f"| spot_foreign={sample['spot_foreign_net_qty']} "
            f"| spot_institution={sample['spot_institution_net_qty']} "
            f"| program={sample['program_net_buy_amt']} "
            f"| errors={','.join(errors) or '-'}"
        )
        _kor_decision_context_state_save(force=True)
        return sample

    state["flow_status"] = "DATA_UNAVAILABLE"
    log_event_keepalive(
        "KOR_CONTEXT_FLOW_UNAVAILABLE",
        "⚠️ [KOR CONTEXT FLOW] 외국인 선물/현물·프로그램 수급 표본을 받지 못함 "
        f"| errors={','.join(errors) or '빈 응답'} | 수급 기반 신규진입 보류",
        interval_sec=180,
    )
    return None


def _fetch_kor_usdkrw_trend(force=False):
    """Yahoo KRW=X intraday points are context only; stale/missing quotes fail closed."""
    state = _kor_decision_context_state_load()
    now_ts = time.time()
    interval = max(
        30.0,
        _safe_float(LIVE_CONFIG.get("KOR_VWAP_FX_POLL_SEC"), 60.0),
    )
    last_poll = float(state.get("fx_last_poll_ts", 0.0) or 0.0)
    points = state.get("fx_points") or []
    if not force and points and now_ts - last_poll < interval:
        cached_fx = analyze_kor_usdkrw_trend(
            points,
            now_ts=now_ts,
            max_age_sec=_safe_float(LIVE_CONFIG.get("KOR_VWAP_FX_MAX_AGE_SEC"), 300.0),
        )
        cached_previous_close = _safe_float(state.get("fx_previous_close"), None)
        if cached_previous_close is not None and cached_previous_close > 0:
            cached_fx["previous_close"] = cached_previous_close
        return cached_fx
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
        metadata = result.get("meta") if isinstance(result.get("meta"), dict) else {}
        previous_close = next(
            (
                value for value in (
                    _safe_float(metadata.get("chartPreviousClose"), None),
                    _safe_float(metadata.get("previousClose"), None),
                    _safe_float(metadata.get("regularMarketPreviousClose"), None),
                )
                if value is not None and value > 0
            ),
            None,
        )
        if previous_close is not None:
            state["fx_previous_close"] = float(previous_close)
        closes = quote_rows.get("close") or []
        new_points = []
        for timestamp, close in zip(timestamps, closes):
            value = _safe_float(close, None)
            if value is not None and value > 0:
                new_points.append({"timestamp": float(timestamp), "close": float(value)})
        if not new_points:
            raise ValueError("Yahoo FX chart returned no valid close points")
        state["fx_points"] = new_points[-180:]
        fx = analyze_kor_usdkrw_trend(
            state["fx_points"],
            now_ts=now_ts,
            max_age_sec=_safe_float(LIVE_CONFIG.get("KOR_VWAP_FX_MAX_AGE_SEC"), 300.0),
        )
        cached_previous_close = _safe_float(state.get("fx_previous_close"), None)
        if cached_previous_close is not None and cached_previous_close > 0:
            fx["previous_close"] = cached_previous_close
        _kor_decision_context_state_save(force=True)
        return fx
    except Exception as exc:
        log_event_keepalive(
            "KOR_CONTEXT_FX_ERROR",
            f"⚠️ [KOR CONTEXT FX] USD/KRW 1분 데이터 조회 실패 "
            f"| {type(exc).__name__}: {exc} | 환율 점수 미반영",
            interval_sec=300,
        )
        return {
            "status": "DATA_WAIT", "down_stable": False, "up_stable": False,
            "last": None, "reason": type(exc).__name__,
        }


def _kor_decision_engine_holdings(force=False):
    try:
        _, _, holdings = account_balance(mode="KOR", force=force)
        return holdings if isinstance(holdings, dict) else {}
    except Exception as exc:
        log_event_keepalive(
            "KOR_CONTEXT_BALANCE_ERROR",
            f"⚠️ [KOR CONTEXT] 잔고 확인 실패 | {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
        return None


def _kor_decision_engine_holding_qty(holdings, ticker):
    info = (holdings or {}).get(str(ticker)) or {}
    return max(0.0, _safe_float(info.get("qty"), 0.0))


def run_kor_decision_engine_tick(df_lev=None, now_kst=None, allow_new_entries=False):
    """Collect KOR flow/FX context and evaluate the trend Decision Engine only."""
    global KOR_DECISION_CONTEXT_STATE
    now = _as_kst_datetime(now_kst)
    if not _market_regime_mode_selected("KOR"):
        return None
    if not _market_regime_engine_window_active("KOR", now):
        return _market_regime_engine_window_wait_result("KOR", now)
    is_kor_trading_calendar_day = (
        now.weekday() < 5 and now.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
    )

    session_date = now.strftime("%Y-%m-%d")
    state = _kor_decision_context_state_load()
    if state.get("session_date") != session_date:
        state = kor_decision_context_reset_for_session(state, session_date)
        with KOR_DECISION_CONTEXT_STATE_LOCK:
            KOR_DECISION_CONTEXT_STATE = state
        _kor_decision_context_state_save(force=True)

    # Investor futures/spot flow and USD/KRW trend are Decision Engine inputs only.
    if (
        is_kor_trading_calendar_day
        and dtime(9, 10) <= now.time().replace(tzinfo=None) <= dtime(15, 14)
    ):
        _collect_kor_market_flow(force=False)
    fx_context = _fetch_kor_usdkrw_trend(force=False)

    state = _kor_decision_context_state_load()
    history = state.get("flow_history") or []
    current_flow = history[-1] if history else None
    market = {
        "flow_history": [dict(item) for item in history[-12:] if isinstance(item, dict)],
        "ready": bool(
            isinstance(current_flow, dict)
            and current_flow.get("futures_ok")
            and current_flow.get("spot_ok")
        ),
        "last_bar_key": (
            str(int(float(current_flow.get("timestamp") or 0)))
            if isinstance(current_flow, dict) else ""
        ),
        "flow_context": dict(current_flow) if isinstance(current_flow, dict) else None,
        "fx_context": dict(fx_context) if isinstance(fx_context, dict) else None,
    }

    # Score every minute, including nights, weekends and holidays. The
    # market-regime router independently blocks orders outside KOR regular hours.
    return _market_regime_kor_tick(now_kst=now, market=market)


def run_kor_decision_engine_tick_serialized(df_lev, now_kst=None, allow_new_entries=True):
    """Serialize the KOR CONTEXT state machine across AUTO and manual-KOR routes."""
    with KOR_DECISION_ENGINE_LOCK:
        return run_kor_decision_engine_tick(
            df_lev, now_kst=now_kst, allow_new_entries=allow_new_entries
        )


def kor_decision_engine_thread():
    """Run KOR Decision Engine only during Korean trading days and analysis hours."""
    log_to_file(
        "🇰🇷 [KOR STRATEGY PLUGIN] 실행 예약 시작 "
        "| 분석시간=한국 거래일 08:00~15:30 KST (주말·공휴일·장외 중단) "
        "| 데이터 이용 가능 시 매분 KOSPI200 선물·삼성전자·SK하이닉스·미국 ETF 분석 "
        "| 실제 주문은 /auto ON + KOR 10:30~15:20 KST + 거래소·리스크 게이트 통과 시에만 허용"
    )
    last_minute_key = ""
    last_window_active = None
    while True:
        try:
            if not IS_ENGINE_RUNNING:
                time.sleep(5.0)
                continue

            now_kst = _as_kst_datetime()
            window_active = _market_regime_engine_window_active("KOR", now_kst)
            if window_active != last_window_active:
                status = "ACTIVE" if window_active else "SUSPENDED"
                log_to_file(
                    f"🇰🇷 [KOR STRATEGY PLUGIN] {status} "
                    f"| 거래일·분석시간 기준 | 현재={now_kst:%Y-%m-%d %H:%M:%S} KST"
                )
                last_window_active = window_active
            if not window_active or not _market_regime_mode_selected("KOR"):
                last_minute_key = ""
                time.sleep(5.0)
                continue
            minute_key = now_kst.strftime("%Y%m%d%H%M")
            if minute_key != last_minute_key:
                # Keep the pre-open KOSPI200 futures sample as an extra input.
                if (
                    now_kst.weekday() < 5
                    and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
                    and dtime(8, 0) <= now_kst.time().replace(tzinfo=None) < dtime(9, 0)
                ):
                    collect_kor_premarket_futures_snapshot(now_kst)

                result = run_kor_decision_engine_tick_serialized(
                    None,
                    now_kst=now_kst,
                    allow_new_entries=False,
                )
                if isinstance(result, dict):
                    log_event_keepalive(
                        f"KOR_MARKET_REGIME_{result.get('direction')}_{result.get('status')}",
                        f"🇰🇷 [KOR DECISION ENGINE] {result.get('direction')} "
                        f"| score={result.get('score')} "
                        f"| status={result.get('status')} "
                        f"| {result.get('reason') or '-'}",
                        interval_sec=60,
                    )
                last_minute_key = minute_key

            time.sleep(1.0)
        except Exception as exc:
            log_event_keepalive(
                "KOR_STRATEGY_PLUGIN_THREAD_ERROR",
                f"⚠️ [KOR DECISION ENGINE] 평가 오류 "
                f"| {type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            time.sleep(5.0)

DECISION_EXIT_POLL_LOCK = threading.RLock()
DECISION_EXIT_LAST_POLL = {"KOR": "", "USA": ""}


def _daily_single_trade_adopt_matching_account_holding(mode, state, direction, now_kst):
    """Adopt only the USA ETF already held in the same direction as the live regime.

    An opposite-direction ETF is intentionally left untouched and is not imported
    into the Decision Engine position ledger. The adopted quantity and average
    purchase price come from a fresh KIS balance response.
    """
    mode = str(mode or "").upper().strip()
    direction = str(direction or "").upper().strip()
    if mode != "USA" or direction not in ("BULLISH", "BEARISH"):
        return False
    if not isinstance(state, dict) or bool(state.get("state_load_error")):
        return False

    positions = state.setdefault("positions", {"KOR": None, "USA": None})
    pending_orders = state.setdefault("pending_orders", {"KOR": None, "USA": None})
    if isinstance(positions.get("USA"), dict) or isinstance(pending_orders.get("USA"), dict):
        return False

    ticker = USA_LEV if direction == "BULLISH" else USA_INV
    holdings = _decision_engine_market_holdings("USA")
    if holdings is None:
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_MATCHING_BALANCE_WAIT_{ticker}",
            f"⏳ [DECISION ENGINE] {ticker} 같은 방향 보유분 확인 실패 — 자동 인수 보류",
            interval_sec=60,
        )
        return False
    actual_qty = _decision_engine_holding_qty("USA", holdings, ticker)
    if actual_qty <= 0:
        return False

    info = holdings.get(ticker) if isinstance(holdings.get(ticker), dict) else {}
    entry_price = _safe_float(
        info.get("avg_price")
        or info.get("pchs_avg_pric")
        or info.get("avg_buy_price"),
        0.0,
    )
    if entry_price <= 0:
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_MATCHING_AVG_WAIT_{ticker}",
            f"⏳ [DECISION ENGINE] {ticker} 평균매입단가 미확인 — 실제 관리 포지션 인수 보류",
            interval_sec=120,
        )
        return False

    now_kst = _as_kst_datetime(now_kst)
    ny_now = now_kst.astimezone(ZoneInfo("America/New_York"))
    session_date = ny_now.strftime("%Y%m%d")
    position = {
        "mode": "USA",
        "ticker": ticker,
        "direction": direction,
        "qty": int(actual_qty),
        "entry_price": float(entry_price),
        "signal_key": f"ACCOUNT_MATCHED:{ticker}:{session_date}",
        "entry_at": now_kst.isoformat(timespec="seconds"),
        # Start the management session on adoption day; do not misclassify
        # an existing account lot as an unknown overnight strategy trade.
        "session_date": session_date,
        "allocation_pct": 100.0,
        "paper": False,
        "exit_requested": False,
        "exit_reason": "",
        "exit_source": "ACCOUNT_DIRECTION_MATCH",
        "account_adopted": True,
        "last_order_attempt_ts": 0.0,
    }

    if isinstance((state.get("positions") or {}).get("USA"), dict):
        return False
    if isinstance((state.get("pending_orders") or {}).get("USA"), dict):
        return False
    state["positions"]["USA"] = position
    if not _decision_engine_trade_state_save():
        state["positions"]["USA"] = None
        return False

    message = (
        f"🔄 [DECISION ENGINE] 같은 방향 기존 보유분 인수 [USA] {ticker}\n"
        f"• 실제 보유: {actual_qty:,}주 | 계좌 평균매입가: ${entry_price:,.4f}\n"
        f"• 알고리즘 방향: {direction}\n"
        "• 동일 종목 추가매수 없이 추세 청산 및 장마감 청산으로 관리합니다.\n"
        "• 반대 방향 ETF 보유분은 자동 관리 대상에서 제외합니다."
    )
    log_event_keepalive(
        f"DAILY_SINGLE_TRADE_MATCHING_ADOPTED_{ticker}",
        f"✅ [DECISION ENGINE] USA 같은 방향 계좌 보유분 인수 | "
        f"{ticker} {actual_qty:,}주 | 평단=${entry_price:,.4f}",
        interval_sec=86400,
    )
    send_telegram_message(message)
    return True


def _daily_single_trade_adopt_opposite_account_holding(mode, state, direction, now_kst):
    """In AUTO, import an opposite-direction USA ETF holding so reversal logic can sell it.

    The account snapshot must be usable, the opposite ETF must be the only held
    member of the SOXL/SOXS pair, and manual/protected positions are never adopted.
    """
    mode = str(mode or "").upper().strip()
    direction = str(direction or "").upper().strip()
    if mode != "USA" or direction not in ("BULLISH", "BEARISH"):
        return False
    if not isinstance(state, dict) or bool(state.get("state_load_error")):
        return False

    positions = state.setdefault("positions", {"KOR": None, "USA": None})
    pending_orders = state.setdefault("pending_orders", {"KOR": None, "USA": None})
    if isinstance(positions.get("USA"), dict) or isinstance(pending_orders.get("USA"), dict):
        return False

    target_ticker = USA_LEV if direction == "BULLISH" else USA_INV
    opposite_ticker = USA_INV if direction == "BULLISH" else USA_LEV
    opposite_direction = "BEARISH" if opposite_ticker == USA_INV else "BULLISH"

    holdings = _decision_engine_market_holdings("USA")
    if holdings is None:
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_OPPOSITE_BALANCE_WAIT_{opposite_ticker}",
            "⏳ [DECISION ENGINE] AUTO 반전 청산 보류 | USA KIS 잔고 확인 실패",
            interval_sec=60,
        )
        return False

    opposite_qty = _decision_engine_holding_qty("USA", holdings, opposite_ticker)
    if opposite_qty <= 0:
        return False
    target_qty = _decision_engine_holding_qty("USA", holdings, target_ticker)
    if target_qty > 0:
        long_qty = _decision_engine_holding_qty("USA", holdings, USA_LEV)
        inverse_qty = _decision_engine_holding_qty("USA", holdings, USA_INV)
        log_event_keepalive(
            "DAILY_SINGLE_TRADE_BOTH_DIRECTION_HOLDINGS_BLOCK",
            f"🛡️ [DECISION ENGINE] SOXL/SOXS 양방향 동시 보유 확인 "
            f"| {USA_LEV}={long_qty}주 | {USA_INV}={inverse_qty}주 "
            "| 자동 방향 전환·신규매수 보류",
            interval_sec=120,
        )
        return False

    info = holdings.get(opposite_ticker) if isinstance(holdings.get(opposite_ticker), dict) else {}
    entry_price = _safe_float(
        info.get("avg_price")
        or info.get("pchs_avg_pric")
        or info.get("avg_buy_price")
        or info.get("current_price")
        or info.get("now_pric2"),
        0.0,
    )

    now_kst = _as_kst_datetime(now_kst)
    session_date = now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d")
    position = {
        "mode": "USA",
        "ticker": opposite_ticker,
        "direction": opposite_direction,
        "qty": int(opposite_qty),
        "entry_price": float(entry_price),
        "signal_key": f"AUTO_OPPOSITE_ACCOUNT:{opposite_ticker}:{session_date}",
        "entry_at": now_kst.isoformat(timespec="seconds"),
        "session_date": session_date,
        "allocation_pct": 100.0,
        "paper": False,
        "exit_requested": False,
        "exit_reason": "",
        "exit_source": "AUTO_OPPOSITE_ACCOUNT_ADOPTION",
        "account_adopted": True,
        "account_adopted_opposite": True,
        "last_order_attempt_ts": 0.0,
    }

    if isinstance((state.get("positions") or {}).get("USA"), dict):
        return False
    if isinstance((state.get("pending_orders") or {}).get("USA"), dict):
        return False
    state["positions"]["USA"] = position
    if not _decision_engine_trade_state_save():
        state["positions"]["USA"] = None
        return False

    average_text = f"평단 {entry_price:,.4f} USD" if entry_price > 0 else "계좌 평단 미확인"
    log_event_keepalive(
        f"DAILY_SINGLE_TRADE_OPPOSITE_ADOPTED_{opposite_ticker}",
        f"🔄 [DECISION ENGINE] AUTO 반대방향 보유분 인수 "
        f"| 현재={direction} | 보유={opposite_ticker} {opposite_qty:,}주 "
        f"| {average_text} | 2개 연속 방향 표본 확인 후 청산",
        interval_sec=60,
    )
    send_telegram_message(
        f"🔄 [DECISION ENGINE] AUTO 반대방향 계좌 보유분 확인 [USA]\n"
        f"• 현재 시장 방향: {direction} → 목표 ETF {target_ticker}\n"
        f"• 현재 반대 보유: {opposite_ticker} {opposite_qty:,}주\n"
        f"• 계좌 평단: {average_text}\n"
        "• 반전 방향이 연속 확인되면 기존 보유분을 먼저 매도하고, "
        "잔고 청산 확인 전에는 반대 ETF를 매수하지 않습니다."
    )
    return True


def _daily_single_trade_adopt_legacy_position(mode, state, now_kst):
    """Adopt only a previously strategy-tracked position after live KIS verification.

    KOR positions may remain in the retired VWAP state file and USA positions may
    remain in the retired SOXX ORB state file. This migration never adopts an
    untracked/manual account holding and never replaces a pending Decision Engine
    order. The source state is intentionally left intact for audit/recovery.
    """
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA") or not isinstance(state, dict):
        return False
    if is_observation_mode():
        return False
    if bool(state.get("state_load_error")):
        return False

    positions = state.setdefault("positions", {"KOR": None, "USA": None})
    pending_orders = state.setdefault("pending_orders", {"KOR": None, "USA": None})
    if isinstance(positions.get(mode), dict) or isinstance(pending_orders.get(mode), dict):
        return False

    # Never adopt a /b-managed position: it has its own independent stop/profit guard.
    manual_state = _manual_position_get_state() or {}
    manual_tickers = {
        str(item).upper().strip()
        for item in ((manual_state.get("positions") or {}).keys())
    }
    protected_tickers = {
        str(item).upper().strip()
        for item in (MANUAL_PROTECTED_TICKERS or [])
    }

    legacy_position = None
    legacy_source = ""
    if mode == "KOR":
        legacy_state = _kor_decision_context_state_load()
        if bool(legacy_state.get("state_load_error")):
            log_event_keepalive(
                "DAILY_SINGLE_TRADE_KOR_LEGACY_STATE_WAIT",
                "⏳ [DECISION ENGINE] KOR 기존 포지션 상태 파일을 읽지 못해 마이그레이션 보류",
                interval_sec=300,
            )
            return False
        # A legacy order must be reconciled by its own order/holdings flow first.
        if isinstance(legacy_state.get("pending_entry"), dict) or isinstance(legacy_state.get("pending_exit"), dict):
            log_event_keepalive(
                "DAILY_SINGLE_TRADE_KOR_LEGACY_ORDER_WAIT",
                "⏳ [DECISION ENGINE] KOR 기존 VWAP 주문 체결 확인 중 — 중복 청산 방지",
                interval_sec=120,
            )
            return False
        legacy_position = legacy_state.get("position")
        legacy_source = "KOR_DECISION_CONTEXT"
        allowed_tickers = (KOR_LEV, KOR_INV)
    else:
        legacy_state = _usa_soxx_orb_load_state()
        if isinstance(legacy_state.get("pending_order"), dict):
            reconcile = _usa_soxx_orb_reconcile_pending(legacy_state)
            if reconcile == "WAIT":
                log_event_keepalive(
                    "DAILY_SINGLE_TRADE_USA_LEGACY_ORDER_WAIT",
                    "⏳ [DECISION ENGINE] USA 기존 SOXX ORB 주문 체결 확인 중 — 중복 청산 방지",
                    interval_sec=120,
                )
                return False
        legacy_position = legacy_state.get("active_trade")
        legacy_source = "USA_SOXX_ORB"
        allowed_tickers = (USA_LEV, USA_INV)

    if not isinstance(legacy_position, dict):
        return False

    ticker = str(legacy_position.get("ticker") or "").upper().strip()
    if ticker not in allowed_tickers:
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_LEGACY_TICKER_BLOCK_{mode}",
            f"🛡️ [DECISION ENGINE] {mode} 기존 포지션 종목({ticker or 'UNKNOWN'}) 확인 불가 — 자동 인수 금지",
            interval_sec=300,
        )
        return False
    if mode == "USA":
        regime_state = _market_regime_state_load() or {}
        usa_market_state = ((regime_state.get("markets") or {}).get("USA") or {})
        live_direction = str(usa_market_state.get("last_result_direction") or "").upper().strip()
        expected_ticker = USA_LEV if live_direction == "BULLISH" else USA_INV if live_direction == "BEARISH" else ""
        if not expected_ticker or ticker != expected_ticker:
            log_event_keepalive(
                f"DAILY_SINGLE_TRADE_LEGACY_DIRECTION_IGNORE_{ticker}",
                f"ℹ️ [DECISION ENGINE] 기존 {ticker} 보유분은 현재 알고리즘 방향({live_direction or '미확정'})과 달라 "
                "자동 인수·청산 대상에서 제외합니다.",
                interval_sec=300,
            )
            return False
    if ticker in manual_tickers or ticker in protected_tickers:
        return False

    # Adoption is permitted only when a fresh broker balance confirms real shares.
    holdings = _decision_engine_market_holdings(mode)
    if holdings is None:
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_LEGACY_BALANCE_WAIT_{mode}",
            f"⏳ [DECISION ENGINE] {mode} 기존 포지션의 KIS 잔고 확인 실패 — 마이그레이션 보류",
            interval_sec=60,
        )
        return False
    actual_qty = _decision_engine_holding_qty(mode, holdings, ticker)
    if actual_qty <= 0:
        return False

    info = holdings.get(ticker) if isinstance(holdings.get(ticker), dict) else {}
    entry_price = _safe_float(
        info.get("avg_price")
        or info.get("pchs_avg_pric")
        or info.get("avg_buy_price"),
        0.0,
    )
    if entry_price <= 0:
        entry_price = _safe_float(
            legacy_position.get("entry_price")
            or legacy_position.get("avg_price")
            or legacy_position.get("average_price"),
            0.0,
        )
    if entry_price <= 0:
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_LEGACY_AVG_WAIT_{mode}_{ticker}",
            f"⏳ [DECISION ENGINE] {ticker} 실제 평균매입단가 미확인 — 포지션 인수 보류",
            interval_sec=120,
        )
        return False

    now_kst = _as_kst_datetime(now_kst)
    entry_at = str(
        legacy_position.get("entry_time")
        or legacy_position.get("entry_at")
        or legacy_position.get("opened_at")
        or ""
    ).strip()
    current_session_date = (
        now_kst.strftime("%Y%m%d") if mode == "KOR"
        else now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d")
    )

    # Preserve the original session date when available so overnight safety exits
    # are not accidentally reset by the migration.
    session_date = ""
    for candidate in (
        legacy_position.get("session_date"),
        legacy_position.get("entry_session_date"),
        legacy_position.get("trade_date"),
    ):
        digits = re.sub(r"\D", "", str(candidate or ""))
        if len(digits) >= 8:
            session_date = digits[:8]
            break
    if not session_date and entry_at:
        try:
            parsed_entry = datetime.fromisoformat(entry_at.replace("Z", "+00:00"))
            if parsed_entry.tzinfo is None:
                parsed_entry = parsed_entry.replace(tzinfo=ZoneInfo("Asia/Seoul"))
            if mode == "USA":
                parsed_entry = parsed_entry.astimezone(ZoneInfo("America/New_York"))
            session_date = parsed_entry.strftime("%Y%m%d")
        except (TypeError, ValueError, OverflowError):
            session_date = ""
    if not session_date:
        session_date = current_session_date
    if not entry_at:
        entry_at = now_kst.isoformat(timespec="seconds")

    direction = "BULLISH" if ticker in (KOR_LEV, USA_LEV) else "BEARISH"
    position = {
        "mode": mode,
        "ticker": ticker,
        "direction": direction,
        "qty": int(actual_qty),
        "entry_price": float(entry_price),
        "signal_key": str(
            legacy_position.get("signal_key")
            or legacy_position.get("bar_key")
            or legacy_position.get("last_signal_key")
            or f"LEGACY:{legacy_source}:{ticker}:{session_date}"
        ),
        "entry_at": entry_at,
        "session_date": session_date,
        "allocation_pct": min(
            100.0,
            max(0.0, _safe_float(legacy_position.get("allocation_pct"), 100.0)),
        ),
        "paper": False,
        "exit_requested": bool(
            legacy_position.get("exit_requested")
            or legacy_position.get("exit_triggered")
        ),
        "exit_reason": str(
            legacy_position.get("exit_reason")
            or ("LEGACY_EXIT_REQUESTED" if legacy_position.get("exit_requested") or legacy_position.get("exit_triggered") else "")
        ),
        "exit_source": "LEGACY_MIGRATION",
        "legacy_source": legacy_source,
        "last_order_attempt_ts": 0.0,
    }

    # Re-check the ledger immediately before writing; this function may be called
    # every two seconds while the exit monitor is running.
    if isinstance((state.get("positions") or {}).get(mode), dict):
        return False
    if isinstance((state.get("pending_orders") or {}).get(mode), dict):
        return False
    state["positions"][mode] = position
    if not _decision_engine_trade_state_save():
        state["positions"][mode] = None
        return False

    log_event_keepalive(
        f"DAILY_SINGLE_TRADE_LEGACY_ADOPTED_{mode}_{ticker}",
        f"✅ [DECISION ENGINE] 기존 {legacy_source} 포지션 인수 완료 | "
        f"{ticker} {actual_qty:,}주 | 평단={entry_price:,.4f} | "
        f"진입일={session_date} | KIS 잔고 검증 완료",
        interval_sec=86400,
    )
    send_telegram_message(
        f"🔄 [DECISION ENGINE] 기존 포지션 안전 인수 [{mode}] {ticker}\n"
        f"• 실제 보유: {actual_qty:,}주 | 평균단가: {entry_price:,.4f}\n"
        f"• 원본: {legacy_source} | 진입일: {session_date}\n"
        "• 이후 추세반전 및 장마감 청산은 Decision Engine이 관리합니다."
    )
    return True


def _decision_engine_poll_positions(mode, now_kst):
    """Reconcile positions without scheduling exits at KOR session or date boundaries."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return
    # AUTO OFF does not reconcile broker orders or inspect account positions.
    if is_observation_mode():
        return
    now_kst = _as_kst_datetime(now_kst)
    state = _decision_engine_trade_state_load()
    if bool(state.get("state_load_error")):
        return
    if _decision_engine_reconcile_pending(mode, state) == "WAIT":
        return
    _daily_single_trade_adopt_legacy_position(mode, state, now_kst)
    _account_adopt_startup_strategy_holding(mode, state, now_kst)
    position = (state.get("positions") or {}).get(mode)
    if not isinstance(position, dict):
        return
    ticker = str(position.get("ticker") or "").upper().strip()
    if not ticker:
        return

    reason = str(position.get("exit_reason") or "") if position.get("exit_requested") else ""
    # Discard EOD/overnight exit requests persisted by older releases. These
    # were calendar/session liquidation policies, not strategy or risk exits.
    saved_reason = str(position.get("exit_reason") or "").upper().strip()
    if saved_reason.startswith(("EOD_", "OVERNIGHT_")):
        position["exit_requested"] = False
        position["exit_reason"] = ""
        position.pop("exit_source", None)
        state["positions"][mode] = position
        _decision_engine_trade_state_save()
        reason = ""
    elif reason.upper().startswith(("EOD_", "OVERNIGHT_")):
        reason = ""

    local_now = (
        now_kst
        if mode == "KOR"
        else now_kst.astimezone(ZoneInfo("America/New_York"))
    )
    if not reason:
        return
    market_open, _market_reason = is_trading_day(mode=mode)
    if not market_open:
        return

    poll_key = local_now.strftime("%Y%m%d%H%M")
    with DECISION_EXIT_POLL_LOCK:
        if DECISION_EXIT_LAST_POLL.get(mode) == poll_key:
            return
        DECISION_EXIT_LAST_POLL[mode] = poll_key
    _decision_engine_process_exit(mode, ticker, reason, now_kst)

def _market_close_liquidation_tick(mode, now_kst=None):
    """Liquidate tracked KOR/USA strategy and manual positions during worksheet CLOSE windows."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return False
    if is_observation_mode():
        return False
    # USA uses overnight holding. Time-based USA close/forced-sale supervision is retired.
    if mode == "USA":
        return False

    now_kst = _as_kst_datetime(now_kst)
    state = _decision_engine_trade_state_load()
    if bool(state.get("state_load_error")):
        return False

    market_states = state.setdefault("market_close", {})
    if not isinstance(market_states, dict):
        market_states = {}
        state["market_close"] = market_states
    session = market_states.get(mode) or {}
    if not isinstance(session, dict):
        session = {}
    close_window = get_market_close_window(mode, now_kst, LIVE_CONFIG)

    def _sync_active_flag():
        flags = LIVE_CONFIG.setdefault("MARKET_CLOSE_LIQUIDATION", {})
        flags[mode] = {
            "active": bool(session.get("active")),
            "session_key": str(session.get("session_key") or ""),
            "deadline_kst": str(session.get("deadline_kst") or ""),
        }
        any_active = any(
            bool(item.get("active"))
            for item in flags.values()
            if isinstance(item, dict)
        )
        LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = any_active

    # Restore the close-priority gate immediately after restart as well as
    # during normal in-process updates. The state is persisted per market.
    _sync_active_flag()

    def _save():
        market_states[mode] = session
        state["market_close"] = market_states
        _decision_engine_trade_state_save()
        _sync_active_flag()

    def _finish(outcome, remaining=None):
        remaining = remaining if isinstance(remaining, dict) else {}
        session["active"] = False
        session["completed"] = outcome == "SOLD"
        session["outcome"] = outcome
        session["finished_at_kst"] = now_kst.isoformat()
        session["remaining"] = dict(remaining)
        _save()
        close_title = str(session.get("close_title") or f"{mode} MARKET CLOSE")
        summary = (
            f"✅ [{close_title}] 전량 청산 확인 완료 "
            f"| 기준={session.get('close_at_kst')} | 기한={session.get('deadline_kst')}"
            if outcome == "SOLD"
            else
            f"🚨 [{close_title}] 10분 청산 시간 종료 — 잔여수량 확인 필요 "
            f"| 잔여={remaining or '잔고 확인 불가'} "
            f"| 기준={session.get('close_at_kst')} | 기한={session.get('deadline_kst')}"
        )
        log_to_all(COL_SUMM, summary)
        send_telegram_message(summary)
        return outcome == "SOLD"

    # If the ten-minute interval has ended, freeze orders and report any residue.
    if close_window is None:
        if session.get("active"):
            try:
                deadline = datetime.fromisoformat(str(session.get("deadline_kst") or ""))
            except Exception:
                deadline = None
            if deadline is not None and deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=ZoneInfo("Asia/Seoul"))
            if deadline is not None and now_kst >= deadline:
                remaining = {}
                try:
                    _, _, holdings = account_balance(mode=mode, force=True)
                    balance_cache = BALANCE_CACHE.get(mode, {}) or {}
                    balance_ts = float(balance_cache.get("timestamp", 0) or 0)
                    balance_age = (
                        max(0.0, time.time() - balance_ts)
                        if balance_ts > 0 else float("inf")
                    )
                    if balance_ts <= 0 or balance_age > 20.0:
                        remaining = {"BALANCE": "UNVERIFIED"}
                    else:
                        norm_holdings = {
                            str(key).upper().strip(): value
                            for key, value in (holdings or {}).items()
                            if isinstance(value, dict)
                        }
                        for ticker in (session.get("tickers") or []):
                            qty = max(0.0, float((norm_holdings.get(str(ticker).upper().strip()) or {}).get("qty", 0) or 0))
                            if qty > 0:
                                remaining[ticker] = qty
                except Exception:
                    remaining = {"BALANCE": "UNVERIFIED"}

                # Never leave an unverified working SELL silently running past
                # the configured window. Attempt cancellation where possible.
                # A fresh zero holding is definitive for the requested position
                # quantity; a filled order awaiting balance refresh is not itself
                # an outstanding order once the fresh balance is flat.
                pending_at_deadline = session.get("pending_orders") or {}
                if isinstance(pending_at_deadline, dict):
                    for ticker, pending in pending_at_deadline.items():
                        if not isinstance(pending, dict):
                            continue
                        ticker_key = str(ticker or "").upper().strip()
                        order_no = str(pending.get("order_no") or "").strip()
                        cancel_ok = bool(pending.get("cancel_requested_at"))
                        if order_no and not cancel_ok and not bool(pending.get("await_balance")):
                            try:
                                cancel_ok = bool(cancel_working_order(
                                    ticker_key, mode, order_no,
                                    str(pending.get("order_orgno") or ""),
                                ))
                            except Exception:
                                cancel_ok = False
                        if remaining.get(ticker_key, 0) > 0 or (
                            remaining.get("BALANCE") == "UNVERIFIED"
                        ):
                            remaining[f"{ticker_key}:ORDER"] = (
                                "CANCEL_REQUESTED_UNVERIFIED" if cancel_ok else "PENDING_UNVERIFIED"
                            )
                return _finish("SOLD" if not remaining else "DEADLINE", remaining)
        return False

    is_open, day_reason = is_trading_day(mode=mode, now_kst=now_kst)
    if not is_open:
        return False

    session_key = str(close_window.get("session_key") or "")
    if str(session.get("session_key") or "") != session_key:
        manual_state = _manual_position_get_state()
        manual_positions = (manual_state or {}).get("positions") or {}
        manual_tickers = {
            str(ticker).upper().strip()
            for ticker, item in manual_positions.items()
            if isinstance(item, dict)
            and str(item.get("mode") or "").upper().strip() == mode
        }
        strategy_tickers = (
            [KOR_LEV, KOR_INV] if mode == "KOR" else [USA_LEV, USA_INV]
        )
        ledger_position = (state.get("positions") or {}).get(mode)
        ledger_ticker = (
            str(ledger_position.get("ticker") or "").upper().strip()
            if isinstance(ledger_position, dict) else ""
        )
        targets = {
            str(ticker).upper().strip()
            for ticker in (strategy_tickers + list(manual_tickers) + [ledger_ticker])
            if str(ticker or "").strip()
        }
        close_title = f"{mode} MARKET CLOSE"
        session = {
            "session_key": session_key,
            "window_id": str(close_window.get("window_id") or ""),
            "close_title": close_title,
            "close_at_kst": close_window["close_at"].isoformat(),
            "deadline_kst": close_window["deadline"].isoformat(),
            "started_at_kst": now_kst.isoformat(),
            "active": True,
            "completed": False,
            "outcome": "IN_PROGRESS",
            "tickers": sorted(targets),
            "manual_tickers": sorted(manual_tickers),
            "pending_orders": {},
            "retry_after": {},
            "reported": False,
        }
        market_states[mode] = session
        state["market_close"] = market_states
        _decision_engine_trade_state_save()
        _sync_active_flag()
        start_label = "워크시트 CLOSE 도달"
        start_msg = (
            f"🔒 [{close_title}] {start_label} "
            f"| 신규 BUY 차단 | {close_window['close_at']:%H:%M}~"
            f"{close_window['deadline']:%H:%M} KST 전량 청산 시작"
        )
        log_to_all(COL_SUMM, start_msg)
        send_telegram_message(start_msg)

    if bool(session.get("completed")) or not bool(session.get("active")):
        return False

    # AUTO OFF remains a hard block for strategy-owned automatic orders. /b-managed
    # positions are handled as manual sells, consistent with their independent guard.
    manual_tickers = set(session.get("manual_tickers") or [])
    pending_orders = session.setdefault("pending_orders", {})
    retry_after = session.setdefault("retry_after", {})
    if not isinstance(pending_orders, dict):
        pending_orders = {}
        session["pending_orders"] = pending_orders
    if not isinstance(retry_after, dict):
        retry_after = {}
        session["retry_after"] = retry_after

    # The supervisor ticks every two seconds. Reuse the shared broker snapshot
    # and request a forced refresh at most once per ten seconds for this runner.
    # This keeps fill reconciliation active without flooding the KIS account ledger.
    balance_refresh_times = LIVE_CONFIG.setdefault(
        "_MARKET_CLOSE_BALANCE_REFRESH_TS", {}
    )
    try:
        last_close_refresh = float(balance_refresh_times.get(mode, 0.0) or 0.0)
    except (TypeError, ValueError, OverflowError):
        last_close_refresh = 0.0
    balance_cache = BALANCE_CACHE.get(mode, {}) or {}
    try:
        cached_balance_ts = float(balance_cache.get("timestamp", 0) or 0)
        cached_balance_age = (
            max(0.0, time.time() - cached_balance_ts)
            if cached_balance_ts > 0 else float("inf")
        )
    except (TypeError, ValueError, OverflowError):
        cached_balance_ts = 0.0
        cached_balance_age = float("inf")
    if (
        cached_balance_ts <= 0.0
        or cached_balance_age >= 10.0
    ) and time.time() - last_close_refresh >= 10.0:
        balance_refresh_times[mode] = time.time()
        try:
            account_balance(mode=mode, force=True)
        except Exception as exc:
            log_event_keepalive(
                f"MARKET_CLOSE_BALANCE_{mode}",
                f"⚠️ [{mode} MARKET CLOSE] 잔고 갱신 실패: {type(exc).__name__}: {exc}",
                interval_sec=10,
            )
            return False

    balance_cache = BALANCE_CACHE.get(mode, {}) or {}
    balance_ts = float(balance_cache.get("timestamp", 0) or 0)
    balance_age = max(0.0, time.time() - balance_ts) if balance_ts > 0 else float("inf")
    if balance_ts <= 0 or balance_age > 20.0:
        log_event_keepalive(
            f"MARKET_CLOSE_STALE_BALANCE_{mode}",
            f"⏳ [{mode} MARKET CLOSE] 최신 잔고 확인 대기 | age={balance_age:.1f}s",
            interval_sec=10,
        )
        return False
    raw_holdings = balance_cache.get("holdings") or {}
    holdings = {
        str(key).upper().strip(): value
        for key, value in raw_holdings.items()
        if isinstance(value, dict)
    }

    for ticker in list(session.get("tickers") or []):
        ticker = str(ticker or "").upper().strip()
        if not ticker:
            continue
        info = holdings.get(ticker) or holdings.get(ticker.upper()) or {}
        try:
            remaining_qty = max(0.0, float(info.get("qty", 0) or 0))
        except (TypeError, ValueError, OverflowError):
            remaining_qty = 0.0

        pending = pending_orders.get(ticker)
        if isinstance(pending, dict):
            submitted_at = float(pending.get("submitted_at", 0) or 0)
            cancel_requested_at = float(pending.get("cancel_requested_at", 0) or 0)
            order_no = str(pending.get("order_no") or "").strip()

            # After a full fill or a successful cancel, require a newer broker
            # balance snapshot before calculating and submitting any remainder.
            if bool(pending.get("await_balance")):
                required_after = max(submitted_at, cancel_requested_at)
                if balance_ts <= required_after:
                    continue
                pending_orders.pop(ticker, None)
                _save()
                pending = None
            else:
                query = {}
                if not order_no:
                    # An accepted order with no recoverable order number is
                    # ambiguous. Only a fresh zero balance can clear the lock;
                    # never submit a duplicate SELL against an unknown live order.
                    if remaining_qty <= 0:
                        pending_orders.pop(ticker, None)
                        _save()
                    else:
                        log_event_keepalive(
                            f"MARKET_CLOSE_ORDER_NO_ID_{mode}_{ticker}",
                            f"🛑 [{mode} MARKET CLOSE] {ticker} 원주문번호 확인 불가 "
                            "| 잔량 재매도 잠금 — 중복 SELL 방지",
                            interval_sec=15,
                        )
                    continue
                try:
                    query = _query_order_fill(
                        ticker, "SELL", mode, order_no,
                        float(pending.get("requested_qty", 0) or 0),
                    ) or {}
                except Exception as query_error:
                    log_event_keepalive(
                        f"MARKET_CLOSE_ORDER_QUERY_{mode}_{ticker}",
                        f"⚠️ [{mode} MARKET CLOSE] {ticker} 체결 조회 실패: {query_error}",
                        interval_sec=10,
                    )

                if str(query.get("status") or "").upper() == "FILLED":
                    pending["await_balance"] = True
                    pending["submitted_at"] = time.time()
                    _save()
                    continue

                last_cancel_attempt = float(pending.get("last_cancel_attempt", 0) or 0)
                cancel_due = (
                    time.time() - submitted_at >= 2.0
                    or str(query.get("status") or "").upper() in ("PARTIAL", "NO_FILL")
                )
                if (
                    cancel_due
                    and not bool(pending.get("cancel_requested_at"))
                    and time.time() - last_cancel_attempt >= 2.0
                ):
                    cancel_ok = cancel_working_order(
                        ticker, mode, order_no, str(pending.get("order_orgno") or "")
                    )
                    if cancel_ok:
                        pending["cancel_requested_at"] = time.time()
                        pending["await_balance"] = True
                        _save()
                    else:
                        pending["last_cancel_attempt"] = time.time()
                        _save()
                continue

        if remaining_qty <= 0:
            retry_after.pop(ticker, None)
            continue

        # Do not start or resubmit a liquidation order after the configured deadline.
        if now_kst >= close_window["deadline"]:
            continue
        if time.time() < float(retry_after.get(ticker, 0) or 0):
            continue

        is_manual = ticker in manual_tickers

        # If AUTO is turned off during this cycle, stop both strategy and
        # /b-managed liquidation paths; the central KIS gate rejects any race
        # that reaches an order/fill/cancel request after the switch.
        if is_observation_mode():
            continue

        order_qty = int(remaining_qty)
        if order_qty <= 0:
            log_event_keepalive(
                f"MARKET_CLOSE_FRACTIONAL_{mode}_{ticker}",
                f"⚠️ [{mode} MARKET CLOSE] {ticker} 잔량 {remaining_qty:g}주 "
                "| 정수 주문수량으로 변환 불가",
                interval_sec=30,
            )
            continue

        log_to_file(
            f"📤 [{mode} MARKET CLOSE] {ticker} 전량 매도 주문 "
            f"| qty={order_qty:g} | remaining={remaining_qty:g} "
            f"| deadline={close_window['deadline']:%H:%M:%S}"
        )
        try:
            execute_order(
                ticker, "SELL", order_qty,
                is_manual=is_manual,
                mode=mode,
                is_market_close=True,
                single_attempt=True,
            )
            result = get_current_order_result() or {}
        except Exception as order_error:
            try:
                result = get_current_order_result() or {}
            except Exception:
                result = {}
            # A transport exception may happen after KIS accepted the order.
            # Treat every raised exception as ambiguous even if the local
            # result still says NOT_SENT; never retry without an order ID or
            # a fresh zero-balance confirmation.
            result = dict(result) if isinstance(result, dict) else {}
            result.update({
                "status": "PENDING_UNVERIFIED",
                "fully_filled": False,
                "reason": f"{type(order_error).__name__}: {order_error}",
            })
            log_event_keepalive(
                f"MARKET_CLOSE_ORDER_EXCEPTION_{mode}_{ticker}",
                f"⚠️ [{mode} MARKET CLOSE] {ticker} 매도 상태 확인 필요: "
                f"{type(order_error).__name__}: {order_error}",
                interval_sec=10,
            )

        order_status = str(result.get("status") or "UNKNOWN").upper()
        order_no = str(result.get("order_no") or "").strip()
        order_orgno = str(result.get("order_orgno") or "").strip()
        fully_filled = bool(result.get("fully_filled")) or order_status == "FILLED"
        submitted_at = time.time()

        if (
            order_status == "BLOCKED"
            and "AUTO_OFF" in str(result.get("reason") or "").upper()
        ):
            pending_orders.pop(ticker, None)
            retry_after[ticker] = time.time() + 15.0
            _save()
            continue

        if fully_filled:
            pending_orders[ticker] = {
                "order_no": order_no,
                "order_orgno": order_orgno,
                "requested_qty": float(order_qty),
                "submitted_at": submitted_at,
                "await_balance": True,
                "cancel_requested_at": 0.0,
            }
            _save()
            continue

        if order_status in ("PENDING", "PARTIAL", "UNKNOWN", "PENDING_UNVERIFIED") or order_no:
            pending_orders[ticker] = {
                "order_no": order_no,
                "order_orgno": order_orgno,
                "requested_qty": float(order_qty),
                "submitted_at": submitted_at,
                "await_balance": False,
                "cancel_requested_at": 0.0,
                "unverified_order_number": not bool(order_no),
            }
            if not order_no:
                log_event_keepalive(
                    f"MARKET_CLOSE_ORDER_NUMBER_MISSING_{mode}_{ticker}",
                    f"🛑 [{mode} MARKET CLOSE] {ticker} 매도 접수/상태 불명이나 "
                    "주문번호가 없어 중복 매도 금지 — 잔고/주문 확인 필요",
                    interval_sec=10,
                )
            _save()
            continue

        retry_after[ticker] = time.time() + 2.0
        _save()

    # Evaluate current broker holdings and pending orders to determine completion.
    refreshed_cache = BALANCE_CACHE.get(mode, {}) or {}
    refreshed_holdings = refreshed_cache.get("holdings") or {}
    remaining = {}
    pending_any = False
    for ticker in list(session.get("tickers") or []):
        info = refreshed_holdings.get(ticker) or {}
        try:
            qty = max(0.0, float(info.get("qty", 0) or 0))
        except (TypeError, ValueError, OverflowError):
            qty = 0.0
        if qty > 0:
            remaining[ticker] = qty
        if isinstance(pending_orders.get(ticker), dict):
            pending_any = True

    if not remaining and not pending_any:
        return _finish("SOLD", {})
    _save()
    return False

def decision_engine_exit_monitor_thread():
    """Monitor strategy/risk exits; only KOR retains its worksheet CLOSE liquidation."""
    log_to_file(
        "📊 [DECISION ENGINE] 보유 포지션 추세·위험 청산 감시 시작 "
        "| USA 시간 기반 강제청산 없음 — 세션/날짜를 넘어 보유 가능 "
        "| KOR 워크시트 CLOSE+10분 청산"
    )
    while True:
        try:
            if IS_ENGINE_RUNNING:
                now_kst = _as_kst_datetime()
                # CLOSE liquidation gets priority over independent strategy/risk SELLs.
                _market_close_liquidation_tick("KOR", now_kst)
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
DECISION_ENGINE_TRADE_STATE = None
DECISION_ENGINE_TRADE_STATE_LOCK = threading.RLock()


def _decision_engine_trade_state_default():
    return {
        "positions": {"KOR": None, "USA": None},
        "pending_orders": {"KOR": None, "USA": None},
        "last_entry_keys": {"KOR": "", "USA": ""},
        "last_exit_keys": {"KOR": "", "USA": ""},
        "daily_decision_dates": {"KOR": "", "USA": ""},
        "daily_decisions": {"KOR": None, "USA": None},
    }


def _decision_engine_trade_state_load():
    global DECISION_ENGINE_TRADE_STATE
    with DECISION_ENGINE_TRADE_STATE_LOCK:
        if isinstance(DECISION_ENGINE_TRADE_STATE, dict):
            return DECISION_ENGINE_TRADE_STATE
        state = _decision_engine_trade_state_default()
        try:
            if os.path.exists(DECISION_ENGINE_TRADE_STATE_PATH):
                loaded = read_json_state_file(DECISION_ENGINE_TRADE_STATE_PATH)
                if isinstance(loaded, dict):
                    state.update(loaded)
        except Exception as exc:
            log_event_keepalive(
                "DECISION_ENGINE_TRADE_STATE_LOAD_ERROR",
                f"⚠️ [DECISION ENGINE] 주문 상태 파일 읽기 실패 — 신규 주문 안전 차단: "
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
        DECISION_ENGINE_TRADE_STATE = state
        return state

def _decision_engine_trade_state_save():
    state = DECISION_ENGINE_TRADE_STATE
    if not isinstance(state, dict):
        return False
    with DECISION_ENGINE_TRADE_STATE_LOCK:
        try:
            write_json_state_file_atomic(
                DECISION_ENGINE_TRADE_STATE_PATH,
                state,
                ensure_ascii=False,
                indent=2,
                fsync=False,
            )
            return True
        except Exception as exc:
            log_event_keepalive(
                "DECISION_ENGINE_TRADE_STATE_SAVE_ERROR",
                f"⚠️ [DECISION ENGINE] 주문 상태 저장 실패: {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
            return False

def _decision_engine_reconcile_pending(mode, state, holdings=None):
    """Reconcile broker orders before allowing another strategy order.

    An unchanged or partially changed balance does not prove that an old SELL
    order is closed. Reconcile the exact KIS order before retrying the remainder.
    """
    mode = str(mode or "").upper().strip()
    pending_orders = state.setdefault("pending_orders", {})
    pending = pending_orders.get(mode)
    if not isinstance(pending, dict):
        return "NONE"
    if not isinstance(holdings, dict):
        holdings = _decision_engine_market_holdings(mode)
    if holdings is None:
        log_event_keepalive(
            f"DECISION_ENGINE_PENDING_BALANCE_WAIT_{mode}",
            f"⏳ [DECISION ENGINE] {mode} 미체결 주문 — KIS 잔고 재조회 대기, 중복주문 금지",
            interval_sec=60,
        )
        return "WAIT"

    ticker = str(pending.get("ticker") or "").upper()
    before_qty = max(0, _safe_int(pending.get("before_qty", 0) or 0))
    after_qty = _decision_engine_holding_qty(mode, holdings, ticker)
    side = str(pending.get("side") or "").upper()
    age = max(
        0.0,
        time.time() - float(pending.get("created_at", time.time()) or time.time()),
    )

    if side == "SELL":
        # Wait briefly for the original order's normal fill verification. On
        # the next cycle, reconcile its exact KIS order before any retry.
        try:
            reconcile_after_sec = max(
                5.0,
                float(LIVE_CONFIG.get("ORDER_SELL_ENGINE_PENDING_RECONCILE_AFTER_SEC", 15.0) or 15.0),
            )
        except (TypeError, ValueError, OverflowError):
            reconcile_after_sec = 15.0
        if age < reconcile_after_sec and not bool(pending.get("broker_order_resolved")):
            log_event_keepalive(
                f"DECISION_ENGINE_PENDING_ORDER_WAIT_{mode}_{side}",
                f"⏳ [DECISION ENGINE] {mode} {ticker} SELL 체결 확인 중 "
                f"| 경과={age:.0f}s | 기존 주문 유지, 중복 매도 금지",
                interval_sec=30,
            )
            return "WAIT"

        # execute_order may already have completed its own cancel/fill checks
        # across multiple repricing attempts. In that case its aggregate fill
        # quantity is authoritative; still require a post-terminal balance.
        pending_status = str(pending.get("status") or "").upper()
        terminal_confirmed = (
            pending_status in ("CANCELLED", "PARTIAL", "FILLED")
            and bool(pending.get("cancel_confirmed"))
        ) or (
            pending_status == "FILLED" and bool(pending.get("fully_filled"))
        )
        if not bool(pending.get("broker_order_resolved")) and terminal_confirmed:
            pending["broker_order_resolved"] = True
            pending["broker_order_no"] = str(pending.get("order_no") or "")
            pending["broker_reconcile_status"] = pending_status or "TERMINAL_CONFIRMED"
            pending["broker_filled_qty"] = max(
                0.0, float(pending.get("filled_qty", 0) or 0)
            )
            pending["broker_reconciled_at"] = time.time()
            state["pending_orders"][mode] = pending
            _decision_engine_trade_state_save()

        # Older engine latches may not yet exist in the durable AUTO SELL
        # uncertainty registry. Transfer the exact order ID before reconciling.
        if not bool(pending.get("broker_order_resolved")):
            try:
                cancel_state = _auto_sell_cancel_pending_state()
            except Exception as exc:
                log_event_keepalive(
                    f"DECISION_ENGINE_SELL_STATE_READ_ERROR_{mode}_{ticker}",
                    f"🛑 [DECISION ENGINE] {mode} {ticker} 매도 주문상태 읽기 실패 "
                    f"| {type(exc).__name__}: {exc} | 중복 매도 금지",
                    interval_sec=60,
                )
                return "WAIT"
            if bool(cancel_state.get("state_file_unreadable", False)):
                log_event_keepalive(
                    f"DECISION_ENGINE_SELL_STATE_UNREADABLE_{mode}_{ticker}",
                    f"🛑 [DECISION ENGINE] {mode} {ticker} 미확인 매도 주문 파일 읽기 실패 "
                    "| 주문번호·체결상태 복구 전 신규 매도 금지",
                    interval_sec=60,
                )
                return "WAIT"

            cancel_key = f"{mode}:{ticker}"
            registry_record = (cancel_state.get("orders") or {}).get(cancel_key)
            registry_record = registry_record if isinstance(registry_record, dict) else {}
            registry_side = str(registry_record.get("side") or "SELL").upper().strip()
            if registry_record and registry_side != "SELL":
                log_event_keepalive(
                    f"DECISION_ENGINE_SELL_BLOCKED_BY_PENDING_BUY_{mode}_{ticker}",
                    f"🛑 [DECISION ENGINE] {mode} {ticker} 신규 SELL 보류 "
                    f"| 기존 미확인 {registry_side} 주문={registry_record.get('order_no') or '-'} "
                    "| 먼저 기존 BUY 주문의 취소·체결 상태를 확인합니다.",
                    interval_sec=30,
                )
                return "WAIT"
            pending_order_no = str(pending.get("order_no") or "").strip()
            registry_order_no = str(registry_record.get("order_no") or "").strip()
            if pending_order_no and registry_order_no and pending_order_no != registry_order_no:
                log_event_keepalive(
                    f"DECISION_ENGINE_SELL_ORDER_ID_CONFLICT_{mode}_{ticker}",
                    f"🛑 [DECISION ENGINE] {mode} {ticker} 매도 주문번호 불일치 "
                    f"| 엔진={pending_order_no} | 보호상태={registry_order_no} "
                    "| 임의 해제·재주문 없이 대조 대기",
                    interval_sec=60,
                )
                return "WAIT"

            order_no = registry_order_no or pending_order_no
            if not order_no:
                log_event_keepalive(
                    f"DECISION_ENGINE_SELL_ORDER_ID_MISSING_{mode}_{ticker}",
                    f"🛑 [DECISION ENGINE] {mode} {ticker} 장기 미확인 SELL 주문번호 누락 "
                    "| KIS 주문내역 수동 대조 필요 — 상태 자동삭제·재주문 안 함",
                    interval_sec=60,
                )
                return "WAIT"

            if not registry_order_no:
                requested_qty = max(
                    0.0,
                    float(pending.get("requested_qty", before_qty) or before_qty),
                )
                try:
                    _auto_sell_cancel_pending_record(
                        mode,
                        ticker,
                        order_no,
                        str(pending.get("order_orgno") or ""),
                        requested_qty,
                        max(0.0, float(pending.get("filled_qty", 0) or 0)),
                        "DECISION_ENGINE_STALE_PENDING_SELL",
                    )
                except Exception as exc:
                    log_event_keepalive(
                        f"DECISION_ENGINE_SELL_STATE_SAVE_ERROR_{mode}_{ticker}",
                        f"🛑 [DECISION ENGINE] {mode} {ticker} 미확인 SELL 상태 저장 실패 "
                        f"| {type(exc).__name__}: {exc} | 신규 매도 차단",
                        interval_sec=60,
                    )
                    return "WAIT"

            broker_result = _auto_sell_cancel_pending_reconcile(mode, ticker)
            if not bool((broker_result or {}).get("resolved", False)):
                log_event_keepalive(
                    f"DECISION_ENGINE_SELL_BROKER_WAIT_{mode}_{ticker}",
                    f"🛡️ [DECISION ENGINE] {mode} {ticker} 기존 SELL 취소·체결 확인 미완료 "
                    f"| ODNO={order_no} | status={(broker_result or {}).get('status', 'UNKNOWN')} "
                    "| 확인 전 새 매도 주문 금지",
                    interval_sec=60,
                )
                return "WAIT"

            pending["broker_order_resolved"] = True
            pending["broker_order_no"] = order_no
            pending["broker_reconcile_status"] = str(
                (broker_result or {}).get("status") or "UNKNOWN"
            ).upper()
            pending["broker_filled_qty"] = max(
                0.0, float((broker_result or {}).get("filled_qty", 0) or 0)
            )
            pending["broker_reconciled_at"] = time.time()
            state["pending_orders"][mode] = pending
            _decision_engine_trade_state_save()

        # A terminal order status must be followed by a new balance snapshot.
        # If the account ledger is stale or rate-limited, keep the exit latched.
        reconciled_at = float(pending.get("broker_reconciled_at", 0) or 0)
        try:
            fresh_holdings = _decision_engine_market_holdings(mode)
        except Exception as exc:
            fresh_holdings = None
            log_to_file(
                f"⚠️ [DECISION ENGINE] {mode} {ticker} 주문 종료 후 잔고 재조회 예외: "
                f"{type(exc).__name__}: {exc}"
            )
        balance_cache = (BALANCE_CACHE or {}).get(mode) or {}
        try:
            balance_timestamp = float(balance_cache.get("timestamp", 0) or 0)
        except (TypeError, ValueError, OverflowError):
            balance_timestamp = 0.0
        if fresh_holdings is None or reconciled_at <= 0 or balance_timestamp < reconciled_at:
            log_event_keepalive(
                f"DECISION_ENGINE_SELL_POST_CANCEL_BALANCE_WAIT_{mode}_{ticker}",
                f"⏳ [DECISION ENGINE] {mode} {ticker} KIS 주문 종료 확인 완료 "
                "| 주문 이후 최신 잔고 응답 대기 — 새 매도는 아직 보류",
                interval_sec=30,
            )
            return "WAIT"

        after_qty = _decision_engine_holding_qty(mode, fresh_holdings, ticker)
        expected_after_qty = max(
            0.0,
            float(before_qty) - float(pending.get("broker_filled_qty", 0) or 0),
        )
        # A broker fill can precede the account-ledger update. Do not resubmit
        # while the ledger still shows more shares than the confirmed fill allows.
        if float(after_qty) > expected_after_qty + 1e-6:
            log_event_keepalive(
                f"DECISION_ENGINE_SELL_BALANCE_FILL_MISMATCH_{mode}_{ticker}",
                f"⏳ [DECISION ENGINE] {mode} {ticker} 주문체결·잔고 수량 불일치 "
                f"| KIS 예상잔여≤{expected_after_qty:g}주 | 계좌잔고={after_qty:g}주 "
                "| 최신 잔고 재확인 전 재매도 금지",
                interval_sec=30,
            )
            return "WAIT"

        state["pending_orders"][mode] = None
        position = (state.get("positions") or {}).get(mode)
        if after_qty <= 0:
            state.setdefault("positions", {})[mode] = None
            _decision_engine_trade_state_save()
            log_to_all(
                COL_SUMM,
                f"✅ [DECISION ENGINE SELL RECONCILED] [{mode}] {ticker} "
                "| 기존 KIS 주문 종료 및 잔고 0주 확인",
            )
            return "RECONCILED"

        if isinstance(position, dict):
            position["qty"] = after_qty
            position["exit_requested"] = True
            position["last_order_attempt_ts"] = 0.0
            state.setdefault("positions", {})[mode] = position
        else:
            state.setdefault("positions", {})[mode] = None
        _decision_engine_trade_state_save()
        log_to_all(
            COL_SUMM,
            f"🔁 [DECISION ENGINE SELL RETRY READY] [{mode}] {ticker} "
            f"| 기존 주문 종료 확인 | 최신 잔여={after_qty:g}주 "
            "| 새 호가·잔여수량으로 재매도 가능",
        )
        return "RETRY"

    changed = (side == "BUY" and after_qty > before_qty)
    if not changed:
        stale_note = (
            " | 장기 미확인 — 주문번호/체결내역 대조 필요; 상태 자동삭제 안 함"
            if age >= 300.0 else
            " | 잔고 확인 전 재주문 금지"
        )
        log_event_keepalive(
            f"DECISION_ENGINE_PENDING_ORDER_WAIT_{mode}_{side}",
            f"⏳ [DECISION ENGINE] {mode} {ticker} {side} 주문 체결 미확인 "
            f"| 경과={age:.0f}s{stale_note}",
            interval_sec=300 if age >= 300.0 else 60,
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
            f"✅ [DECISION ENGINE 실제 매수 체결 확인] [{mode}] {ticker} "
            f"| 확인수량={position.get('qty', 0):,}주",
        )
    _decision_engine_trade_state_save()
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
            f"DAILY_SINGLE_TRADE_AUTO_OFF_SKIP_{mode}",
            f"ℹ️ [DAILY SINGLE TRADE] {mode} AUTO OFF — KIS 잔고조회·자동매수 사전검증 생략 (신호 관찰만)",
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

    state = _decision_engine_trade_state_load()
    if bool(state.get("state_load_error")):
        return False
    if _decision_engine_reconcile_pending(mode, state) == "WAIT":
        return False
    if isinstance(state["positions"].get(mode), dict) or isinstance(state["pending_orders"].get(mode), dict):
        return False

    if mode == "KOR":
        if ticker not in (KOR_LEV, KOR_INV):
            return False
        legacy = _kor_decision_context_state_load()
        if (
            isinstance(legacy.get("position"), dict)
            or isinstance(legacy.get("pending_entry"), dict)
            or isinstance(legacy.get("pending_exit"), dict)
            or bool(legacy.get("overnight_position"))
        ):
            log_event_keepalive(
                "DAILY_SINGLE_TRADE_KOR_LEGACY_POSITION_BLOCK",
                "🛡️ [DAILY SINGLE TRADE] 기존 KOR CONTEXT 보유/미체결 상태 존재 — 중복진입 차단",
                interval_sec=120,
            )
            return False
        pair = (KOR_LEV, KOR_INV)
        allocation_pct = min(
            100.0,
            max(0.0, _safe_float(
                LIVE_CONFIG.get("DECISION_ENGINE_KOR_ALLOC_PCT",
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
        legacy_trade = legacy.get("active_trade")
        legacy_ticker = str(legacy_trade.get("ticker") or "").upper().strip() if isinstance(legacy_trade, dict) else ""
        if isinstance(legacy.get("pending_order"), dict) or legacy_ticker == ticker:
            log_event_keepalive(
                "DAILY_SINGLE_TRADE_USA_LEGACY_POSITION_BLOCK",
                "🛡️ [DAILY SINGLE TRADE] 동일 종목의 기존 USA SOXX ORB 상태/미체결 주문 존재 — 중복진입 차단",
                interval_sec=120,
            )
            return False
        pair = (USA_LEV, USA_INV)
        allocation_pct = min(
            100.0,
            max(0.0, _safe_float(LIVE_CONFIG.get("DECISION_ENGINE_USA_ALLOC_PCT", 50.0), 50.0)),
        )
        reserve_cash = max(0.0, _safe_float(LIVE_CONFIG.get("RESERVE_CASH_USD", 0.0), 0.0))

    manual_state = _manual_position_get_state() or {}
    manual_tickers = {str(key).upper().strip() for key in ((manual_state.get("positions") or {}))}
    protected_tickers = {str(item).upper().strip() for item in (MANUAL_PROTECTED_TICKERS or [])}
    protected_check_tickers = (ticker,) if mode == "USA" else pair
    if any(item in manual_tickers or item in protected_tickers for item in protected_check_tickers):
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_MANUAL_BLOCK_{mode}",
            f"🔐 [DAILY SINGLE TRADE] {mode} 매수 대상({ticker})이 수동 보호 대상 — 자동매수 차단",
            interval_sec=300,
        )
        return False

    holdings = _decision_engine_market_holdings(mode)
    if holdings is None:
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_BALANCE_BLOCK_{mode}",
            f"🛡️ [DAILY SINGLE TRADE] {mode} KIS 잔고 조회 실패 — 신규매수 차단",
            interval_sec=60,
        )
        return False
    held = {item: _decision_engine_holding_qty(mode, holdings, item) for item in pair}
    blocking_holdings = (
        {ticker: held.get(ticker, 0)}
        if mode == "USA" else held
    )
    if any(quantity > 0 for quantity in blocking_holdings.values()):
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_EXISTING_HOLDING_BLOCK_{mode}",
            f"🛡️ [DAILY SINGLE TRADE] {mode} 매수 대상({ticker}) 보유분 존재 — 중복매수 차단 "
            + " | ".join(f"{item}={qty}" for item, qty in blocking_holdings.items()),
            interval_sec=120,
        )
        return False
    if mode == "USA":
        opposite_ticker = USA_INV if ticker == USA_LEV else USA_LEV
        if held.get(opposite_ticker, 0) > 0:
            log_event_keepalive(
                f"DAILY_SINGLE_TRADE_OPPOSITE_HOLDING_BLOCK_{opposite_ticker}",
                f"🛡️ [DAILY SINGLE TRADE] 반대 방향 ETF {opposite_ticker} "
                f"{held[opposite_ticker]:,}주 보유 확인 — 청산/잔고 확인 전 {ticker} 신규매수 차단",
                interval_sec=60,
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
    _decision_engine_trade_state_save()
    _buy_signal_heading = (
        f"🟡 [{mode} 매수 신호 확인 — AUTO OFF / KIS 주문 미전송] {ticker}"
        if is_observation_mode()
        else f"🟢 [{mode} 실제 매수 주문] {ticker}"
    )
    send_telegram_message(
        f"{_buy_signal_heading}\n"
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

    refreshed = _decision_engine_market_holdings(mode)
    status = str(order.get("status") or "").upper()
    if (
        status == "BLOCKED"
        and "AUTO_OFF" in str(order.get("reason") or "").upper()
    ):
        # AUTO OFF guarantees this strategy did not submit an order. Do not
        # interpret an independently changed account balance as this order's fill.
        state["pending_orders"][mode] = None
        state["positions"][mode] = None
        _decision_engine_trade_state_save()
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_AUTO_OFF_{mode}_{ticker}",
            f"🟡 [DAILY SINGLE TRADE] {mode} {ticker} 매수 신호·수량·잔고 검증 완료 — "
            "AUTO OFF로 KIS 주문만 미전송, 가짜 미체결 상태는 저장하지 않음",
            interval_sec=300,
        )
        return False

    if refreshed is not None:
        after_qty = _decision_engine_holding_qty(mode, refreshed, ticker)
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
            _decision_engine_trade_state_save()
            send_telegram_message(
                f"✅ [{mode} 실제 매수 체결 확인] {ticker}\n"
                f"• 잔고 확인 수량: {after_qty:,}주\n"
                f"• 평균단가: {position['entry_price']:,.4f}\n"
                "• 매도: Decision Engine 추세 반전 또는 장마감 강제청산"
            )
            return True

    if (
        refreshed is None
        or status in ("PENDING", "PARTIAL", "FILLED", "SUBMISSION_UNKNOWN", "PENDING_CANCEL_UNCERTAIN")
        or str(order.get("order_no") or "").strip()
    ):
        state["pending_orders"][mode]["order_no"] = str(order.get("order_no") or "")
        _decision_engine_trade_state_save()
        send_telegram_message(
            f"🟡 [{mode} 매수 체결 확인 대기] {ticker}\n"
            f"• 주문상태: {status or 'UNKNOWN'} | 잔고 확인 전 중복주문 금지"
        )
        return False

    state["pending_orders"][mode] = None
    _decision_engine_trade_state_save()
    send_telegram_message(
        f"⚠️ [{mode} 실제 매수 미체결] {ticker}\n"
        f"• 주문상태: {status or 'FAILED'}\n"
        f"• 사유: {str(order.get('reason') or order.get('msg1') or order.get('message') or '-')[:180]}\n"
        "• 당일 1회 결정은 소진되어 재진입하지 않습니다."
    )
    return False


# KOR KIS snapshot collection is installed from market_data_runtime.py.

# ==============================================================================
# 11.30.12: One-minute market-regime execution.
# KOR = KOSPI200 futures + Samsung + SK hynix + compact US context.
# USA direction = QQQ + SOXX + VIXY; KOR keeps its existing U.S. context.
# EMA/Stochastic/5m BOS do not create or reverse positions; completed 3m
# Bearish BOS remains an independent exit-only trigger.
# ==============================================================================
from kor_crash_warning_runtime import install_kor_crash_warning_runtime as _install_kor_crash_warning_runtime
globals().update(_install_kor_crash_warning_runtime(globals()))
from market_regime_runtime import install_market_regime_runtime as _install_market_regime_runtime
globals().update(_install_market_regime_runtime(globals()))
from market_regime_sheet_runtime import install_market_regime_sheet_runtime as _install_market_regime_sheet_runtime
globals().update(_install_market_regime_sheet_runtime(globals()))
from adaptive_weight_runtime import install_adaptive_weight_runtime as _install_adaptive_weight_runtime
globals().update(_install_adaptive_weight_runtime(globals()))
from semiconductor_news_runtime import install_semiconductor_news_runtime as _install_semiconductor_news_runtime
globals().update(_install_semiconductor_news_runtime(globals()))
from position_exit_runtime import install_position_exit_runtime as _install_position_exit_runtime
globals().update(_install_position_exit_runtime(globals()))


def _usa_soxx_orb_default_state():
    """Minimal legacy state shape used only for verified position migration."""
    return {"active_trade": None, "pending_action": "", "pending_order": None}


def _usa_soxx_orb_load_state():
    with USA_SOXX_ORB_STATE_LOCK:
        try:
            if not os.path.exists(USA_SOXX_ORB_STATE_PATH):
                return _usa_soxx_orb_default_state()
            raw = read_json_state_file(USA_SOXX_ORB_STATE_PATH)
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
            write_json_state_file_atomic(
                USA_SOXX_ORB_STATE_PATH,
                state,
                ensure_ascii=False,
                indent=2,
                default=str,
                fsync=True,
            )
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


# 11.30.17: Retired SOXL/SOXS INVEST and SPLIT observer subsystem removed.


if __name__ == "__main__":
    try:
        sync_sheet_settings()
        update_hybrid_market_mode()
    except Exception as _startup_setting_error:
        log_to_file(
            f"⚠️ [STARTUP SETTING] Google Sheet 동기화/시장 모드 초기화 실패 — 코드 기본값/기존값 유지: "
            f"{type(_startup_setting_error).__name__}: {_startup_setting_error}"
        )
    try:
        _, _daily_risk_start_mode = resolve_session_mode()
        _daily_risk_start_mode = str(
            _daily_risk_start_mode
            or LIVE_CONFIG.get("CURRENT_MODE")
            or CURRENT_MODE
            or "KOR"
        ).upper().strip()
        if _daily_risk_start_mode not in ("KOR", "USA"):
            _daily_risk_start_mode = str(
                LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "KOR"
            ).upper().strip()
        if _daily_risk_start_mode in ("KOR", "USA"):
            restore_daily_risk_state(_daily_risk_start_mode)
            # Mark the session before starting worker threads; the main loop's
            # local once-per-day flags are intentionally not used as persistence.
            maybe_rollover_engine_session(_daily_risk_start_mode)
    except Exception as _daily_risk_start_error:
        TRADING_SHUTDOWN_TODAY = True
        LIVE_CONFIG["DAILY_RISK_STATE_RESTORE_ERROR"] = True
        log_to_file(
            f"🛑 [DAILY RISK STARTUP] 복원/세션 확인 실패 — 신규 자동진입 차단 "
            f"| {type(_daily_risk_start_error).__name__}: {_daily_risk_start_error}"
        )
        _daily_risk_start_mode = str(
            LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""
        ).upper().strip()

    # After restart, independently restore the last saved direction/structure
    # for every market enabled by the current KOR/USA selection. In AUTO +
    # dual-monitor mode this includes both markets; explicit KOR/USA remains
    # single-market. Both markets publish only the registered strategy plug-in.
    # With no trading_strategy.py, the official direction is WAIT; previous
    # algorithm state is not restored as a current direction.
    _startup_direction_markets = {
        mode for mode in ("KOR", "USA")
        if _market_regime_mode_selected(mode)
    }
    LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] = set(
        _startup_direction_markets
    )
    LIVE_CONFIG["_STARTUP_DIRECTION_WAIT_NOTICE_SENT"] = set()
    log_to_file(
        "🧭 [STARTUP DIRECTION] 재시작 방향 알림 대기 "
        f"| selected={','.join(sorted(_startup_direction_markets)) or 'NONE'} "
        f"| pending={','.join(sorted(LIVE_CONFIG['_STARTUP_DIRECTION_NOTICE_PENDING'])) or '-'}"
    )
    log_to_file(
        f"🧭 [MAIN SIGNAL SOURCE] STRATEGY_PLUGIN_V1 | "
        "KOR/USA official direction is provided only by the optional trading_strategy.py module. "
        "When no strategy module is registered, both markets remain WAIT and automatic entries are disabled. "
        "Strategy modules return direction only; KIS collection, account/position reconciliation, AUTO, session, pending-order, SELL-to-verified-flat-before-BUY, exits, stops and risk gates remain owned by the execution runtime. "
        "Manual Telegram commands and existing close/stop protections remain available under their existing safeguards."
    )
    _auto_startup_label = "OFF (재시작 시 항상 안전 기본값)"
    log_to_file(
        f"🔐 [AUTO STATE] {_auto_startup_label} | "
        "저장 파일=auto_mode_state.json | 잔고·세션·위험·미체결 주문 확인 후에만 실주문"
    )
    log_to_file(
        "🔐 [TRADING POLICY] AUTO OFF (재시작 기본값) — 자동 KIS 잔고/주문/체결대조 차단 | "
        + "명시적 Telegram 수동주문(/b, /buy, /sell, /switch)은 해당 명령의 잔고·주문·체결확인만 임시 허용 | "
        + "시장 시세/분봉 분석과 Telegram/워크시트 진단은 AUTO OFF에서도 유지"
    )
    t_kor_decision = threading.Thread(target=kor_decision_engine_thread, name="KorDecisionEngineThread", daemon=True)
    t_stop = threading.Thread(target=stop_loss_thread, name="StopLossThread", daemon=True)
    t_tele = threading.Thread(target=telegram_command_thread, name="TelegramThread", daemon=True)
    t_decision_exit = threading.Thread(target=decision_engine_exit_monitor_thread, name="DecisionEngineExitMonitor", daemon=True)
    t_usa_regime = threading.Thread(target=usa_market_regime_thread, name="USAMarketRegime", daemon=True)
    t_semiconductor_news = threading.Thread(
        target=semiconductor_news_gemini_thread,
        name="SoxxAiScheduled",
        daemon=True,
    )
    # Legacy pattern-observer thread intentionally not started in plug-in-only mode.
    t_manual_guard = threading.Thread(target=manual_position_guard_thread, name="ManualPositionGuard", daemon=True)
    t_range_guard = threading.Thread(target=range_guard_thread, name="USARangeGuard", daemon=True)
    t_tele.start()
    t_kor_decision.start()
    t_stop.start()
    t_decision_exit.start()
    t_usa_regime.start()
    if SEMICONDUCTOR_NEWS_GEMINI_ENABLED:
        t_semiconductor_news.start()
    start_usa_daytime_quote_stream()
    log_to_file(
        "⏸️ [USA ADAPTIVE WEIGHTS] plug-in-only 모드 — 기존 가중치/점수 알고리즘 실행 중단"
    )
    t_manual_guard.start()
    t_range_guard.start()
    # Announce the restored previous state only after all selected engines started.
    for _startup_mode in sorted(_startup_direction_markets):
        _market_regime_startup_direction_notice(
            _startup_mode, None, now_kst=_as_kst_datetime()
        )

    _system_start_msg = (
        f"🚀 [SYSTEM] SnowBall Engine 시작 | VERSION={VERSION} "
        "| USA KIS DAY: 10:00~18:00(ST)/10:00~17:00(DST), PRE/REG/AFTER "
        "| USA DAY/PRE/REG/AFTER 지원 세션에서 BUY/SELL 허용; 시간 기반 매도전용·강제청산 없음 "
        "| ST는 KST 10:00~익일 10:00 연속 세션; DST는 09:00~10:00 KIS/NYSE GAP 제외 "
        "| 주말·미국 휴장일·지원되지 않는 GAP은 주문 차단 "
        "| USA 보유 포지션은 추세/반전·손절·위험관리 신호로만 청산; KOR CLOSE 정책 유지 "
        "| 서버·Telegram·보유포지션 보호/청산 감시는 계속 유지"
    )
    log_to_file(_system_start_msg)
    _startup_sheet_market_label = "+".join(sorted(_startup_direction_markets)) or "NONE"
    _system_start_sheet_row = f"🚀 [SYSTEM] [MARKET={_startup_sheet_market_label}] Starting SnowBall Engine Control System ({VERSION})..."
    log_to_sheet_col(COL_SUMM, _system_start_sheet_row, dedup_sec=5)
    send_telegram_message(_system_start_msg, apply_direction_light=False)
    # Send one ACTIVE notice per currently open exchange immediately at boot.
    notify_market_session_boundaries()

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

            # Keep the observer alive so session START/END messages are emitted
            # even when the server has been running across an exchange boundary.
            notify_market_session_boundaries()

            if now_kr.day != last_check_day_kr:
                kr_reset_done_today = False
                last_check_day_kr = now_kr.day

            if now_ny.day != last_check_day_us:
                us_reset_done_today = False
                last_check_day_us = now_ny.day

            # 한국장 세션 점검: 08:30 이후 1회 (엔진 상태는 시장별 2일 주기 초기화)
            if (now_kr.hour > 8 or (now_kr.hour == 8 and now_kr.minute >= 30)) and not kr_reset_done_today:
                log_to_file("🇰🇷 [SYSTEM] 한국장 거래일 세션 점검")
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

            # Reset USA daily risk/cycle counters after the KIS DAY segment ends.
            # This rollover never requires a flat account and never liquidates holdings.
            now_kst_us = now_kr
            kst_hm = now_kst_us.strftime("%H%M")
            _usa_day_end_hm = "1700" if bool(now_ny.dst()) else "1800"
            usa_is_open_day, _usa_open_reason = is_trading_day(mode="USA")
            if (
                kst_hm >= _usa_day_end_hm
                and usa_is_open_day
                and not us_reset_done_today
            ):
                log_to_all(
                    COL_SUMM,
                    f"🇺🇸 [SYSTEM] 미국 KIS DAY 종료({_usa_day_end_hm[:2]}:{_usa_day_end_hm[2:]} KST) "
                    "— 일일 위험/카운터 갱신 (보유 포지션 유지) "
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
                # Clear premarket-only observers before the first new PRE snapshot.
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