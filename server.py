# -*- coding: utf-8 -*-
"""SnowBall unified KOR/USA runtime entry point.

The strategy plug-in is the single automatic market-direction authority.
Market data, broker execution, position exits, and Telegram command handlers
are installed from focused runtime modules.
"""
# Version: 12.22.14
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
VERSION = "12.22.14"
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
# Keep the adaptive-weight Gemini code installed, but do not schedule or query it.
USA_ADAPTIVE_WEIGHTS_ENABLED = False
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
    "REGULAR_TRADING_HOURS_OPEN_USA": "1100",
    "REGULAR_TRADING_HOURS_CLOSE_USA": "550",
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