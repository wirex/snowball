# -*- coding: utf-8 -*-
"""SnowBall unified KOR/USA runtime entry point.

The Decision Engine is the single automatic market-direction authority.
Market data, broker execution, position exits, and Telegram command handlers
are installed from focused runtime modules.
"""
# Version: 12.11.20
# 12.11.20: Use only configured 1m/2m/3m USA rapid-move thresholds before rebuilding V2 pivots.
# 12.11.19: Give USA rapid-move direction priority and restart V2 pivot history strictly after each shock.
# 12.11.15: Throttle shared KIS balance refreshes and reduce stale pending-order wait noise without auto-clearing broker state.
# 12.11.14: Keep AUTO OFF close supervision read-only for strategy holdings; throttle close-loop balance refreshes.
# 12.11.13: Separate stale SOXL feed DATA_WAIT from the last confirmed Vertex direction; clarify V2 and KIS route clocks.
# 12.11.11: Diagnose SOXL KIS raw/parsed/stored candles and Vertex 1m/15m read counts.
# 12.11.09: Use completed SOXL 15m pivots for direction and aligned 1m pivots for entry timing.
# 12.11.08: Send one Telegram startup notice restoring the saved SOXL Vertex V2 direction.
# 12.11.07: Deduplicate Vertex BUY/SELL notifications by direction across new same-direction pivot pairs.
# 12.11.06: Hide internal signal IDs from trade notifications while retaining internal deduplication keys.
# 12.11.05: Publish only confirmed Vertex trade events to Telegram and TRADING; keep pivot/status notices in file logs.
# 12.11.04: Record confirmed Vertex BUY/SELL decisions before broker reconciliation and order gates.
# 12.11.03: Accumulate confirmed SOXL V2 pivots across the USA trading cycle and restore history after restart.
# 12.11.02: Align startup diagnostics with active SOXL Vertex Detection V2 and correct source version labels.
# 12.10.42: Audit reversal SELL actions in TRADING independently of AUTO and retry failed sheet delivery.
# 12.10.41: Add standard-pivot ATR-buffer early exits without changing Vertex direction authority.
# 12.10.40: Record explicit Telegram trading commands, including AUTO ON/OFF, in TRADING worksheet.
# 12.10.39: Fix Vertex reversal Telegram alerts failing on uninitialized entry_direction.
# 12.10.38: Always show the daily pivot-low sequence status in Vertex Telegram notices.
# 12.10.37: Append compact daily P1..Pn labels for confirmed SOXL pivot lows to Vertex Telegram notices.
# 12.10.36: Read the SOXL Vertex ZigZag reversal percentage from the Google SETTING worksheet.
# 12.10.33: Fix unterminated analyze_vertex_detection docstring; restore startup import.
# 12.10.31: Prevent restored/same-direction Vertex states from liquidating opposite holdings; require a fresh confirmed direction reversal.
# 12.10.28: Send Vertex bootstrap/restart notices from the data path and log Telegram false returns.
# 12.10.26: Notify Telegram once on startup direction restore/bootstrap; preserve per-pivot notices.
# 12.10.25: Collect SOXL completed 1m candles independently for Vertex Detection; keep six-factor scoring unchanged.
# 12.10.24: Send Telegram immediately for each newly confirmed SOXL inverse pivot, independent of trade adapter gates.
# 12.10.23: Log each newly confirmed SOXL inverse pivot independently of Telegram delivery.
# 12.10.22: Use SOXL Vertex Detection V1 inverse-pivot highs as the USA direction authority.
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
# 12.10.44: Scan the latest 15 completed SOXL 1m bars; accept confirmed V2 pivot pairs before 15 bars are available.
# 12.11.01: Allow VERTEX_DETECTION_V2 confirmed pivot notices through Telegram.
# 12.11.02: Correct the startup signal-source label to the active SOXL two-pivot V2 algorithm.
# 12.11.18: Suppress AUTO OFF equity-baseline and startup-position KIS checks; resume after AUTO ON.
# Other ETF rows remain diagnostics; existing order and risk gates stay intact.
VERSION = "12.11.20"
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
DECISION_ENGINE_TREND = "DECISION_ENGINE"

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
    format_usa_ny_kst_time_label,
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


from decision_engine import DECISION_ENGINE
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
SYS_DIR = "/Users/wirex/src/trading"
GLOBAL_NEWS_STATE_PATH = os.path.join(SYS_DIR, "global_news_market_state.json")
GLOBAL_NEWS_LOCAL_STATE_PATH = os.path.join(SYS_DIR, "global_news_local_state.json")
GLOBAL_NEWS_MONITOR_POLL_SECONDS = 180
GLOBAL_NEWS_DIRECTION_ALERT_MIN_CONFIDENCE = 70.0
CONFIG_PATH = os.path.join(SYS_DIR, "config.json")
STATE_PATH = os.path.join(SYS_DIR, "trading_state.json")
DAILY_RISK_STATE_PATH = os.path.join(SYS_DIR, "daily_risk_state.json")
DAILY_RISK_STATE_LOCK = threading.RLock()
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
USA_OBSERVATION_TRADE_JOURNAL_PATH = os.path.join(SYS_DIR, "usa_observation_trade_journal.json")
TRADE_JOURNAL_MAX_TRADES = 200
BUFFER_FILE = "usa_buffer.json"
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
    "VERTEX_REVERSAL_PERCENT": 0.3,   # USA SOXL 역피봇 ZigZag 반전 기준 (%)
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
    "CURRENT_RESOLVED_MARKET_TYPE": "DECISION_ENGINE",
    # 10.07.01: 동일 방향 [매매 타이밍] 중복 Telegram 방지.
    "_LAST_TIMING_ALERT_DIRECTION": {},
    # 10.20.10: 시장별 마지막 성공 매매 알림 원문/시각을 저장해 재시작 시 복원한다.
    "_LAST_TIMING_ALERT_RECORD": {},
    # 10.08.08: 일일 횟수 제한 없음. 동일 방향 중복 + 10분 재전환 쿨다운만 유지.
    "_TIMING_ALERT_LAST_TS": 0.0,
    "RESOLVED_ENGINE": "DECISION_ENGINE",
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
    # USA Vertex priority: only signed completed 1m/2m/3m moves participate.
    "RAPID_MOVE_GUARD_1M_PCT_USA": 1.00,
    "RAPID_MOVE_GUARD_2M_PCT_USA": 1.25,
    "RAPID_MOVE_GUARD_3M_PCT_USA": 1.50,
    # Retained only for compatibility with existing SETTING rows; ignored by USA Vertex.
    "RAPID_MOVE_GUARD_5M_PCT_USA": 3.50,
    "RAPID_MOVE_GUARD_RANGE_PCT_USA": 2.00,
    "_RAPID_MOVE_GUARD_STATE": {
        "KOR": {"active": False, "until": 0.0, "bar": "", "stable": 0, "reason": "", "alert": 0.0,
                "direction": "NEUTRAL", "direction_icon": "🟡", "direction_label": "방향 판정 보류", "direction_basis": "",
                "event_bar": "", "event_timestamp": 0.0, "event_direction": ""},
        "USA": {"active": False, "until": 0.0, "bar": "", "stable": 0, "reason": "", "alert": 0.0,
                "direction": "NEUTRAL", "direction_icon": "🟡", "direction_label": "방향 판정 보류", "direction_basis": "",
                "event_bar": "", "event_timestamp": 0.0, "event_direction": ""},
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
    "OBSERVATION_MODE": OBSERVATION_MODE, # 저장된 명시 AUTO 상태 또는 기본 관망 모드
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


def _usa_regular_session_bounds_kst(now_kst=None):
    """Return the NY regular-session boundaries as KST instants."""
    return usa_regular_session_bounds_kst(_as_kst_datetime(now_kst))



def is_trading_day(mode="KOR", now_kst=None):
    """KST instant 기준으로 거래일을 판단하되 USA의 거래일 키만 NY 달력으로 해석한다."""
    try:
        now_kst = _as_kst_datetime(now_kst)
        mode = str(mode or "KOR").upper().strip()
        if mode == "USA":
            session = get_usa_session(now_kst)
            today_str = _usa_trade_date_for_session(now_kst, session)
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


def is_regular_auto_trade_session(mode, side="BUY", now_kst=None):
    """Check automatic-order calendar/session plus the SETTING worksheet time window.

    This is separate from the unconditional worksheet-time allow-list in the
    broker order executor: manual orders still obey worksheet hours, while
    this helper applies the additional automatic-order session/calendar gate.
    """
    market = str(mode or "").upper().strip()
    order_side = str(side or "").upper().strip()
    if market not in ("KOR", "USA") or order_side not in ("BUY", "SELL"):
        return False
    current_kst = _as_kst_datetime(now_kst)
    is_open, _reason = is_trading_day(market, now_kst=current_kst)
    if not is_open:
        return False

    if not is_trade_time_allowed(market, current_kst, LIVE_CONFIG, side=order_side):
        return False

    if market == "KOR":
        current_clock = current_kst.time().replace(tzinfo=None)
        return dtime(9, 0) <= current_clock < dtime(15, 30)

    # USA GAP/CLOSED is monitoring-only. Orders are possible only in a
    # supported KIS/NYSE session and within the configured worksheet window.
    session = get_usa_session(current_kst)
    return session in {"DAY", "PREMARKET", "REGULAR", "AFTER"}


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
        "DAY": "NY 21:00~04:00 / KST 10:00~17:00 (서머타임) / 11:00~18:00 (표준시)",
        "GAP": "NY 20:00~21:00 / KST 09:00~10:00 (서머타임) / 10:00~11:00 (표준시) — 신규 주문 중단",
        "PREMARKET": (
            "NY 04:00~09:30 / KST 17:00~22:30 (서머타임) / "
            "18:00~23:30 (표준시)"
        ),
        "REGULAR": (
            "NY 09:30~16:00 / KST 22:30~05:00 익일 (서머타임) / "
            "23:30~06:00 익일 (표준시)"
        ),
        "AFTER": (
            "NY 16:00~20:00 / KST 05:00~09:00 익일 (서머타임) / "
            "06:00~10:00 익일 (표준시)"
        ),
    }
    return labels.get(session, "")


def notify_market_session_boundaries():
    """Log each session END/START notice separately; never write it to TRADING."""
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
            "range": _usa_session_time_range_label(usa_session) or "정규 거래시간 외",
            "date": usa_date,
        }

        snapshots = {"KOR": kor_snapshot, "USA": usa_snapshot}

        # Session status is operational information, not an order route.
        # Always publish both exchanges so AUTO DUAL restarts are unambiguous.
        suppress_kor_session_notice = False
        suppress_usa_session_notice = False

        notice_state = LIVE_CONFIG.get("_MARKET_SESSION_NOTICE_STATE")
        if not isinstance(notice_state, dict):
            notice_state = {}
        # Retire legacy per-channel worksheet retry state from older versions.
        # Session lifecycle notices are file-log-only.
        attempts = {}
        partial_transitions = {}

        clock_line = (
            f"• 감지 시각: {now_kst.strftime('%Y-%m-%d %H:%M:%S')} KST"
        )
        # Display the same worksheet-backed order windows used by the final
        # order gate. Exchange session labels above remain independent.
        trade_windows = get_trade_allowed_windows(LIVE_CONFIG)

        for market in ("KOR", "USA"):
            current = snapshots[market]
            trade_window = trade_windows.get(market, {})
            trade_window_label = str(
                trade_window.get("label") or "워크시트 시간표 확인 불가"
            )
            buy_window_active = is_trade_time_allowed(
                market, now_kst, LIVE_CONFIG, side="BUY"
            )
            sell_window_active = is_trade_time_allowed(
                market, now_kst, LIVE_CONFIG, side="SELL"
            )
            if buy_window_active:
                order_phase_label = "매수·매도 허용"
            elif sell_window_active:
                order_phase_label = "청산 전용 (신규 매수 차단)"
            else:
                order_phase_label = "허용 시간 외"
            liquidation_label = str(
                trade_window.get("liquidation_label") or "CLOSE+10분"
            )
            order_window_lines = [
                f"• 주문 허용 시간(SETTING): {trade_window_label}",
                f"• 청산 전용 시간(SETTING): {liquidation_label}",
                f"• 현재 시각의 주문 시간창 구분: {order_phase_label}",
            ]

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
                message_parts = [
                    (
                        "ACTIVE",
                        "\n".join([
                            f"🔵 [{market}] [SESSION] ACTIVE — "
                            f"{current.get('label')} 진행 중 (서버 시작 시 감지)",
                            f"• 세션 시간: {current.get('range')}",
                            *order_window_lines,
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

                message_parts = []

                # END and START are intentionally separate Telegram messages.
                if previous_session != "CLOSED":
                    message_parts.append((
                        "END",
                        "\n".join([
                            f"🔵 [{market}] [SESSION] END — "
                            f"{previous.get('label') or previous_session} 종료",
                            f"• 세션 시간: {previous.get('range') or '시간 정보 없음'}",
                            *order_window_lines,
                            clock_line,
                        ]),
                    ))

                if current_session != "CLOSED":
                    start_lines = [
                        f"🔵 [{market}] [SESSION] START — "
                        f"{current.get('label') or current_session} 시작",
                        f"• 세션 시간: {current.get('range') or '시간 정보 없음'}",
                    ]
                    start_lines.extend(order_window_lines)
                    if market == "USA" and current_session == "PREMARKET":
                        start_lines.append(f"• Snowball 버전: {VERSION}")
                    start_lines.append(clock_line)
                    message_parts.append(("START", "\n".join(start_lines)))

                if not message_parts:
                    notice_state[market] = current
                    continue

            # ACTIVE/START/END are operational lifecycle notices, not trade events.
            # Record them once in the dated runtime file log only. TRADING is reserved
            # for confirmed trade rows and the single process-start version banner.
            for part_id, message in message_parts:
                log_to_file(message)
                log_to_file(
                    f"✅ [SESSION NOTICE] {market} {part_id} FILE 기록 완료 "
                    f"| session={current_session} key={current_key}"
                )

            # File logging completes this transition. Clear legacy retry markers so
            # old SHEET failures cannot keep producing 30-second retry warnings.
            notice_state[market] = current
            partial_transitions.clear()
            attempts.clear()
            if market == "KOR" and current_session == "REGULAR":
                LIVE_CONFIG["_KOR_SESSION_NOTICE_KEY"] = current.get("date", "")
            log_to_file(
                f"✅ [SESSION NOTICE] {market} 세션 알림 완료 "
                f"| channels=FILE "
                f"| parts={','.join(sorted(part_id for part_id, _ in message_parts))} "
                f"| session={current_session} key={current_key}"
            )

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
    msg = str(format_direction_labels(msg)).rstrip("\r\n")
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
    """Suppress inverse trade alerts but preserve confirmed timing quote lines."""
    raw = str(message or "")
    inverse_pattern = re.compile(
        r"(?<![A-Z0-9])SOXS(?![A-Z0-9])|KODEX\s*인버스|(?<!\d)114800(?!\d)|(?<![가-힣A-Za-z])인버스(?![가-힣A-Za-z])",
        flags=re.IGNORECASE,
    )
    if not inverse_pattern.search(raw):
        return raw, False

    # A confirmed timing alert may quote the inverse ETF as its directional target.
    # Preserve only that reference-price line; inverse trade-alert suppression remains active.
    is_confirmed_timing_alert = (
        "[DIRECTION]" in raw and "[매매 타이밍]" in raw
    )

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
            if is_confirmed_timing_alert and re.match(r"^\s*•\s*현재가\s*:", line):
                filtered_lines.append(line)
                continue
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


def send_telegram_message(
    msg,
    manual_command=False,
    apply_direction_light=True,
    execution_fill=False,
):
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
    # The broker execution layer sets execution_fill=True only after KIS fill
    # confirmation. Text parsing remains as backward compatibility for older callers.
    _verified_trade_fill = bool(execution_fill) or bool(
        re.search(r"(?:매수|매도)\s+(?:전량체결|부분체결)", str(msg))
        and ("체결시각" in str(msg) or "이번 체결" in str(msg) or "• 체결:" in str(msg))
    )
    _telegram_session_boundary = bool(
        "[SESSION]" in str(msg)
        and any(_session_word in str(msg) for _session_word in ("→", " 시작", " 종료", " 진행 중"))
    )
    _telegram_startup_notice = (
        "[BOOT]" in str(msg)
        or ("[SYSTEM]" in str(msg) and "SnowBall Engine 시작" in str(msg))
    )
    _telegram_decision_status = (
        "[DECISION ENGINE]" in str(msg)
        and "[DIRECTION]" in str(msg)
    )
    _telegram_market_timing = (
        "[매매 타이밍]" in str(msg)
        and "[DIRECTION]" in str(msg)
        and "[DECISION ENGINE]" in str(msg)
    )
    _telegram_startup_direction = (
        "[STARTUP DIRECTION]" in str(msg)
        and _telegram_decision_status
    )
    _telegram_kor_crash_warning = (
        "[KOR] [CRASH EARLY WARNING]" in str(msg)
    )
    # Standard confirmed strategy events are the one platform-owned trade message
    # format shared by every algorithm and are distinct from generic market chatter.
    _telegram_strategy_trade_signal = _is_telegram_strategy_trade_signal(msg)
    _telegram_usa_startup_restore = bool(
        "[USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 이전 Vertex Detection 최종 상태 복원" in str(msg)
        and "과거 상태 복원 전용이며 신규 매수·매도 주문 지시가 아닙니다." in str(msg)
        and "VERTEX DETECTION" in str(msg)
    )
    # Market-state chatter remains silent except for confirmed timing, execution,
    # startup, risk, or a standard strategy event delivered by the platform adapter.
    if not (
        _manual_command_output
        or _verified_trade_fill
        or _telegram_market_timing
        or _telegram_startup_direction
        or _telegram_kor_crash_warning
        or _telegram_strategy_trade_signal
    ):
        return False

    # 11.30.02: Automatic Telegram alerts exclude SOXS and KODEX Inverse.
    # Manual command responses remain untouched; trade execution and data logic are unchanged.
    if (
        not _manual_command_output
        and not _verified_trade_fill
        and not _telegram_strategy_trade_signal
        and not _telegram_usa_startup_restore
    ):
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

    # USA NY 20:00~21:00 GAP (KST 09:00~10:00 DST / 10:00~11:00 ST)
    # is a maintenance/notification gap, not a synthetic-candle interval.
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
        and not _telegram_session_boundary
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
        and not _telegram_session_boundary
        and not _telegram_startup_notice
        and not _telegram_decision_status
        and not _telegram_market_timing
        and not _telegram_kor_crash_warning
    ):
        log_to_file(
            f"⏭️ [TELEGRAM GAP QUIET] USA NY20:00~21:00 (KST 09:00~10:00 DST / 10:00~11:00 ST) 일반 알림 억제 "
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
            "[CRASH EARLY WARNING]",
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
        and not _telegram_startup_notice
        and not _telegram_decision_status
    ):
        log_to_file(
            f"⏭️ [TELEGRAM TRADE-ONLY] 비매매 백그라운드 메시지 억제 "
            f"| prefix={str(msg).splitlines()[0][:100]}"
        )
        return False

    if (
        is_market_opening_warmup_active(_opening_warmup_mode)
        and not _telegram_market_timing
        and not _telegram_startup_direction
        and not _telegram_kor_crash_warning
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
    _telegram_direction = "UNKNOWN"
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
    # Fill history body is restored verbatim. The Telegram-only title formatter
    # runs afterwards so verified execution alerts follow the same heading contract.
    if _verified_trade_fill:
        telegram_msg = str(msg)
        if apply_direction_light:
            telegram_msg = prepend_telegram_direction_light(
                telegram_msg,
                _telegram_direction,
            )
    telegram_msg = normalize_telegram_market_title(telegram_msg)
    telegram_msg = move_telegram_title_lights_to_front(telegram_msg)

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
        auto = "OFF(KIS 자동주문 차단)" if is_observation_mode() else "ON"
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


def is_observation_mode() -> bool:
    """
    Return whether default/background KIS account and trading access is disabled.
    AUTO OFF blocks all background /trading/ calls. Only an explicit Telegram
    manual-order command may temporarily authorize its own balance/order/fill calls.
    Market-data quotations continue.
    """
    return bool(OBSERVATION_MODE)


def _manual_kis_access_active() -> bool:
    """True only inside the serialized, explicit Telegram manual-order scope."""
    return bool(getattr(ORDER_RESULT_LOCAL, "manual_kis_access", False))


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
        for _mode in reset_modes:
            whipsaw_states = remove_market_state_bucket(whipsaw_states, _mode)
        LIVE_CONFIG["_EMA520_WHIPSAW_GUARD_STATE"] = whipsaw_states

        pending_map = LIVE_CONFIG.get("EMA520_WHIPSAW_LIQUIDATION_PENDING") or {}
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
    save_daily_risk_state(mode=target_mode or None, reason="DAILY_RESET")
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
    save_daily_risk_state(mode=mode, reason="REENTRY_WAIT")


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
    save_daily_risk_state(mode=mode, reason="REENTRY_RELEASE")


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
    save_daily_risk_state(mode=mode, reason="FULL_SELL_PNL")
    equity=update_daily_equity_risk(mode=mode,force=True,reason="TRADE")
    return bool(equity.get("shutdown",TRADING_SHUTDOWN_TODAY))

def _reset_engine_session_for_mode(mode: str, reason: str):
    """해당 시장만 주기적으로 NEUTRAL 리셋하고 다른 시장 저장상태는 유지한다."""
    mode = str(mode or "KOR").upper().strip()
    if mode not in ("KOR", "USA"):
        return

    LIVE_CONFIG["_ENGINE_RESET_DATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_ENGINE_RESET_DATE"), mode, _session_date(mode)
    )
    _clear_directional_display_memory(mode)

    LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
    LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = "NEUTRAL"
    LIVE_CONFIG["_PRIMARY_TREND_STATE"] = remove_market_state_bucket(
        LIVE_CONFIG.get("_PRIMARY_TREND_STATE"), mode
    )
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

    LIVE_CONFIG["_FINAL_DIRECTION_EVENT_STATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE"), mode, {}
    )
    LIVE_CONFIG["_CLOSE_CHANGE_ANCHOR_STATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_CLOSE_CHANGE_ANCHOR_STATE"),
        mode,
        {
            "price": None, "bar_key": "", "direction": "NEUTRAL",
            "session_date": _session_date(mode),
        },
    )
    LIVE_CONFIG["_PRICE_PATTERN_STATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_PRICE_PATTERN_STATE"),
        mode,
        {
            "candidate": None, "extreme_price": None, "candidate_bar": None,
            "watch_bars": 0, "last_bar_key": None, "direction": "NEUTRAL",
            "bias_direction": None, "bias_count": 0,
            "rapid_direction": None, "rapid_count": 0, "rapid_candidate": None,
        },
    )
    LIVE_CONFIG["_MAJOR_SWING_3M_STATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_MAJOR_SWING_3M_STATE"),
        mode,
        {
            "direction": "NEUTRAL", "last_bar_key": None, "last_confirmed_key": None,
            "session_date": "", "bars": {}, "structure_high_label": None,
            "structure_low_label": None, "structure_pending_direction": "",
            "structure_pending_break_level": None,
            "structure_pending_extreme_price": None,
            "structure_pending_confirm_i": -1, "structure_pending_key": "",
            "structure_break_key": None,
        },
    )
    LIVE_CONFIG["_MA10_DIRECTION_STATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_EMA520_CROSS_STATE"),
        mode,
        {
            "session_date": _session_date(mode), "direction": "NEUTRAL",
            "pending_direction": "", "pending_count": 0, "last_bar_key": "",
            "last_signal_bar_key": "", "last_trigger": "EMA520_SESSION_RESET",
        },
    )

    if mode == "USA":
        LIVE_CONFIG["_USA_FIXED_TREND_STATE"] = {}
        LIVE_CONFIG["_USA_ST_CANDIDATE"] = None
        LIVE_CONFIG["_USA_ST_CANDIDATE_BAR"] = None
        LIVE_CONFIG["_USA_ST_CANDIDATE_COUNT"] = 0
    if mode == "KOR":
        LIVE_CONFIG["_KOR_ST_CANDIDATE"] = None
        LIVE_CONFIG["_KOR_ST_CANDIDATE_BAR"] = None
        LIVE_CONFIG["_KOR_ST_CANDIDATE_COUNT"] = 0

    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
    LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
    LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
    LIVE_CONFIG["_ENGINE_SESSION"] = f"{mode}:{_session_date(mode)}"
    REENTRY_WAIT_STATE[mode] = {
        "active": False, "blocked_direction": "", "ticker": "", "reason": ""
    }

    try:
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
        "PENDING_SIGNAL", "PENDING_COUNT", "PENDING_BAR_KEY", "ST_FLIP_TS",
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



def maybe_rollover_engine_session(mode: str):
    """Reset daily risk once per market session; preserve the same-day snapshot on restart."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return False

    if mode == "KOR":
        now = _as_kst_datetime()
        if now.hour < 8 or (now.hour == 8 and now.minute < 30):
            return False
    else:
        now_kst = _as_kst_datetime()
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        day_end_hm = "1700" if bool(now_ny.dst()) else "1800"
        if now_kst.strftime("%H%M") < day_end_hm:
            return False

    today = _session_date(mode)
    key = f"{mode}:{today}"
    active_mode = str(
        LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE
    ).upper().strip()
    risk_state_error = bool(LIVE_CONFIG.get("DAILY_RISK_STATE_RESTORE_ERROR"))
    risk_snapshot_current = (
        False if risk_state_error else has_current_daily_risk_state(mode)
    )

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

    reset_dates = LIVE_CONFIG.get("_ENGINE_RESET_DATE") or {}
    LIVE_CONFIG["_ENGINE_RESET_DATE"] = set_market_state_bucket(
        reset_dates, mode, saved_reset_date
    )

    def _sync_current_market_session_key():
        LIVE_CONFIG["_ENGINE_SESSION"] = key

    def _mark_current_market_session():
        LIVE_CONFIG["_ENGINE_SESSION"] = key
        LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
        LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
        LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False

    def _save_engine_marker():
        save_engine_state()

    reset_age_days = _engine_reset_age_days(mode, saved_reset_date, today)
    reset_due = _engine_reset_interval_due(mode, saved_reset_date, today)

    # A damaged risk snapshot must never be followed by an automatic daily reset
    # that would clear the in-memory fail-closed shutdown latch.
    if risk_state_error:
        _run_in_market_runtime_mode(mode, _mark_current_market_session)
        _run_in_market_runtime_mode(mode, _save_engine_marker)
        log_to_file(
            f"🛑 [DAILY RISK KEEP] {mode} 저장상태 오류 — 당일 위험상태 초기화 보류 "
            "| 신규 자동진입 차단 유지"
        )
        return False

    # Normal same-session path. The daily risk state is not reset a second time
    # merely because the process was restarted and its local loop flags restarted.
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
            if active_mode == mode and risk_snapshot_current:
                restore_daily_risk_state(mode)
        else:
            _run_in_market_runtime_mode(mode, _sync_current_market_session_key)

        if active_mode == mode:
            save_daily_risk_state(
                mode=mode,
                reason="SAME_SESSION_RESUME" if risk_snapshot_current else "SAME_SESSION_MIGRATION",
            )
        _run_in_market_runtime_mode(mode, _save_engine_marker)
        return False

    # The dedicated daily-risk file may have been written just before a process
    # stopped, while trading_state.json still carries yesterday's engine marker.
    # In that case trust the same-day risk snapshot and only advance the marker.
    if risk_snapshot_current:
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
            if active_mode == mode:
                restore_daily_risk_state(mode)
        else:
            log_to_file(
                f"🛡️ [DAILY RISK KEEP] {mode} {today} 동일 세션 저장상태 확인 "
                "→ 재시작 중복 초기화 생략"
            )
        if active_mode == mode:
            save_daily_risk_state(mode=mode, reason="RESTART_RECOVERY")
        _run_in_market_runtime_mode(mode, _save_engine_marker)
        return False

    equity_maps = (
        "DAILY_EQUITY_BASELINE", "DAILY_EQUITY_CURRENT",
        "DAILY_EQUITY_LOSS_PCT", "DAILY_EQUITY_SESSION",
        "DAILY_EQUITY_LAST_SAMPLE_TS",
        "DAILY_EQUITY_BASELINE_REASON", "DAILY_EQUITY_BASELINE_TS",
        "_LAST_EQUITY_LOG_PCT",
    )
    for config_key in equity_maps:
        LIVE_CONFIG[config_key] = remove_market_state_bucket(
            LIVE_CONFIG.get(config_key), mode
        )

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

    reset_done = reset_daily_variables(mode=mode)
    if reset_done and active_mode == mode:
        save_daily_risk_state(mode=mode, reason="SESSION_ROLLOVER")
    _run_in_market_runtime_mode(mode, _save_engine_marker)
    return bool(reset_done)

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
    # AUTO OFF keeps account/equity monitoring disconnected from KIS.
    if is_observation_mode():
        return False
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

        # 12.10.36: USA SOXL inverse-pivot ZigZag reversal threshold from SETTING.
        # Accept 0.05~5.0%; blank/missing/invalid values preserve the last valid value.
        if "VERTEX_REVERSAL_PERCENT" in row:
            _raw_vertex_reversal_pct = row.get("VERTEX_REVERSAL_PERCENT")
            if _raw_vertex_reversal_pct is not None and str(_raw_vertex_reversal_pct).strip():
                _vertex_reversal_pct = parse_num(_raw_vertex_reversal_pct, float("nan"))
                if math.isfinite(_vertex_reversal_pct) and 0.05 <= _vertex_reversal_pct <= 5.0:
                    if float(LIVE_CONFIG.get("VERTEX_REVERSAL_PERCENT", 0.3) or 0.0) != _vertex_reversal_pct:
                        LIVE_CONFIG["VERTEX_REVERSAL_PERCENT"] = float(_vertex_reversal_pct)
                        updated_keys.append(f"VertexReversal={_vertex_reversal_pct:g}%")
                else:
                    log_event_keepalive(
                        "SETTING_INVALID_VERTEX_REVERSAL_PERCENT",
                        f"⚠️ [SETTING] VERTEX_REVERSAL_PERCENT 값 오류({_raw_vertex_reversal_pct!r}) "
                        "— 0.05~5.0 범위 필요, 마지막 정상값 유지",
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




def _is_telegram_usa_vertex_notice(message):
    """Allow only strict observer-only Vertex Detection V2 notices."""
    text = str(message or "")
    title_is_vertex_notice = bool(
        re.search(
            r"(?m)^\s*(?:🟢|🔴)\s+\[USA\]\s+"
            r"\[VERTEX DETECTION\]\s+(?:BULLISH|BEARISH)\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    has_strategy_id = bool(
        re.search(
            r"(?m)^\s*•\s*알고리즘\s*:\s*VERTEX_DETECTION_V2\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    return title_is_vertex_notice and has_strategy_id

def _is_telegram_strategy_trade_signal(message):
    """Accept only confirmed platform trade events, including USA SOXL-labeled signals."""
    text = str(message or "")
    title_is_standard = bool(
        re.search(
            r"(?m)^\s*(?:🟢|🔴|🟠|🟡)?\s*\[(?:KOR|USA)\]\s+"
            r"\[매매\]\s+(?:BUY|SELL)\b",
            text,
            flags=re.IGNORECASE,
        )
    )
    title_is_usa_vertex = bool(
        re.search(
            r"(?m)^\s*(?:🟢|🔴|🟠|🟡)?\s*\[USA\]\s+"
            r"\[VERTEX DETECTION SIGNAL\]\s+(?:BULLISH|BEARISH)\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    title_is_usa_soxl = bool(
        re.search(
            r"(?m)^\s*(?:🟢|🔴|🟠|🟡)?\s*\[USA\]\s+"
            r"\[SOXL SIGNAL\]\s+(?:BULLISH|BEARISH)\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    has_strategy_id = bool(
        re.search(
            r"(?m)^\s*•\s*알고리즘\s*:\s*[A-Z0-9_.-]{3,80}\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    return (title_is_standard or title_is_usa_vertex or title_is_usa_soxl) and has_strategy_id


def _is_trade_signal_sheet_row(message):
    """Accept only confirmed KOR legacy or USA SOXL-labeled strategy trade-event titles."""
    text = str(message or "")
    title_line = next((line for line in text.splitlines() if line.strip()), "")
    title_line = re.sub(r"</?(?:b|strong)>|\*\*", "", title_line, flags=re.IGNORECASE).strip()
    is_standard_trade_event = bool(
        re.search(
            r"\[(?:KOR|USA)\]\s+\[매매\]\s+(?:BUY|SELL)\s+[A-Z0-9][A-Z0-9._-]*\s*$",
            title_line,
            flags=re.IGNORECASE,
        )
    )
    is_usa_vertex_trade_event = bool(
        re.search(
            r"\[USA\]\s+\[VERTEX DETECTION SIGNAL\]\s+(?:BULLISH|BEARISH)\s*$",
            title_line,
            flags=re.IGNORECASE,
        )
    )
    is_usa_soxl_trade_event = bool(
        re.search(
            r"\[USA\]\s+\[SOXL SIGNAL\]\s+(?:BULLISH|BEARISH)\s*$",
            title_line,
            flags=re.IGNORECASE,
        )
    )
    has_strategy_id = bool(
        re.search(
            r"(?m)^\s*•\s*알고리즘\s*:\s*[A-Z0-9_.-]{3,80}\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    # Preserve the established KOR/legacy BUY-SELL rule. The new USA SOXL
    # title must also carry a strategy ID so generic direction chatter cannot pass.
    return is_standard_trade_event or ((is_usa_vertex_trade_event or is_usa_soxl_trade_event) and has_strategy_id)


def _is_telegram_trade_command_sheet_row(message):
    """Accept explicit Telegram trading commands for the TRADING audit history."""
    text = str(message or "")
    title_line = next((line for line in text.splitlines() if line.strip()), "")
    title_line = re.sub(r"</?(?:b|strong)>|\*\*", "", title_line, flags=re.IGNORECASE).strip()
    return bool(
        re.fullmatch(
            r"🕹️ \[(?:KOR|USA)\] \[TRADE COMMAND\] /[a-z][a-z0-9_-]*(?:\s+\S+)*",
            title_line,
            flags=re.IGNORECASE,
        )
    )


def _is_system_version_sheet_row(message):
    """Accept only the existing startup banner carrying the running source version."""
    text = str(message or "")
    title_line = next((line for line in text.splitlines() if line.strip()), "").strip()
    return bool(
        re.fullmatch(
            r"🚀 \[SYSTEM\] Starting SnowBall Engine Control System \(\d{1,2}\.\d{2}\.\d{2}\)\.\.\.",
            title_line,
            flags=re.IGNORECASE,
        )
    )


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
    _sheet_title_line = next(
        (line for line in log_msg.splitlines() if line.strip()), ""
    )
    is_market_timing_row = bool(
        re.search(
            r"\[DIRECTION\].*(?:\[매매 타이밍\]|\[FAST TIMING\])",
            _sheet_title_line,
            flags=re.IGNORECASE,
        )
    )
    is_confirmed_fill_row = bool(
        re.search(r"(?:매수|매도)\s+(?:전량체결|부분체결)", log_msg)
        and ("체결시각" in log_msg or "이번 체결" in log_msg or "• 체결:" in log_msg)
    )
    # TRADING keeps confirmed strategy BUY/SELL decisions and the one process-start version row.
    # AUTO ON/OFF does not change decision auditing; restart/status-only notices stay out.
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
    is_system_version_row = _is_system_version_sheet_row(log_msg)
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
    is_telegram_trade_command_row = _is_telegram_trade_command_sheet_row(log_msg)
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
        re.search(
            r"(?m)^\s*(?:(?:🟢|🔴|🟡|⚪|🧭)\s+)?\[(?:KOR|USA)\]\s+\[DIRECTION\]\s+\[DECISION ENGINE\](?:\s|$)",
            log_msg,
            flags=re.IGNORECASE,
        )
        or re.search(
            r"(?m)^\s*🧭\s*\[DIRECTION\]\s",
            log_msg,
            flags=re.IGNORECASE,
        )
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
    # 12.10.02: Keep restart direction snapshots out of TRADING; only confirmed
    # strategy trade decisions and the exact process-start version banner pass the row gate.
    if not (is_trade_signal_row or is_system_version_row or is_telegram_trade_command_row):
        return False

    # Resolve the event market before choosing B열. For trade lifecycle rows,
    # the traded ticker, not CURRENT_MODE, outranks the active global mode;
    # never borrow the other market's shared LIVE_CONFIG direction.
    _sheet_event_market_match = re.search(
        r"\[\s*(KOR|USA)\b[^\]]*\]",
        log_msg,
        flags=re.IGNORECASE,
    )
    _sheet_event_ticker_market = ""
    if (
        is_confirmed_fill_row or is_order_request_row
        or is_order_status_row or is_buy_attempt_row
    ):
        _sheet_event_text_upper = log_msg.upper()
        for _market_tickers, _ticker_market in (
            ((USA_LEV, USA_INV), "USA"),
            ((KOR_LEV, KOR_INV), "KOR"),
        ):
            if any(
                re.search(
                    rf"(?<![A-Z0-9]){re.escape(str(_ticker).upper())}(?![A-Z0-9])",
                    _sheet_event_text_upper,
                )
                for _ticker in _market_tickers
            ):
                _sheet_event_ticker_market = _ticker_market
                break
    _sheet_event_market_code = (
        _sheet_event_market_match.group(1).upper()
        if _sheet_event_market_match
        else _sheet_event_ticker_market
        or str(LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "").upper().strip()
    )
    if _sheet_event_market_code not in ("USA", "KOR"):
        _sheet_event_market_code = ""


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

    elif (
        _sheet_event_market_code in ("KOR", "USA")
        and (
            is_confirmed_fill_row or is_order_request_row
            or is_order_status_row or is_buy_attempt_row
        )
    ):
        # Order/fill history must use the latest cached Decision Engine result
        # for the traded market, not LIVE_CONFIG's currently selected market.
        _market_direction_result = DECISION_ENGINE.last_result(_sheet_event_market_code)
        _market_direction = str(
            (_market_direction_result or {}).get("direction") or ""
        ).upper().strip()
        if _market_direction in ("BULLISH", "BEARISH", "NEUTRAL"):
            if sheet_trend_direction != _market_direction:
                log_to_file(
                    f"🧭 [TRADING_SHEET_DIRECTION] {_sheet_event_market_code} "
                    f"market snapshot {sheet_trend_direction} → {_market_direction}"
                )
            sheet_trend_direction = _market_direction
        else:
            # No confirmed market-specific sample: do not write the other
            # market's potentially stale global direction into this trade row.
            sheet_trend_direction = "NEUTRAL"
            log_to_file(
                f"⚠️ [TRADING_SHEET_DIRECTION] {_sheet_event_market_code} "
                "market result unavailable; recorded NEUTRAL"
            )

    # 12.02.22: Store the shared KOR/USA Decision Engine under DIRECTION_ALGORITHM.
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

        # Verified broker requests, fills, and lifecycle rows always retain
        # their execution classification, even if their message contains a trade label.
        if is_order_request_row or is_buy_attempt_row or is_confirmed_fill_row or is_order_status_row:
            return "ORDER_EXECUTION"
        if is_buy_signal_row:
            return "DECISION_ENGINE"

        # Confirmed strategy trade signals carry the active strategy identifier.
        if is_trade_signal_row:
            strategy_match = re.search(
                r"(?m)^\s*•\s*알고리즘\s*:\s*([A-Z0-9_.-]{3,80})\s*$",
                text,
                flags=re.IGNORECASE,
            )
            if strategy_match:
                return strategy_match.group(1).upper()
            return "DECISION_ENGINE"

        # KOR/USA 방향·시작·최종 방향 및 매매 신호는 단일 Decision Engine으로 기록한다.
        # 서버 시작 시 세션 전환보다 방향 이벤트가 먼저 기록되더라도 구형 SESSION_EMA가 남지 않는다.
        if (
            is_direction_row
            or is_start_direction_row
            or is_final_direction_row
            or is_market_timing_row
        ):
            return "DECISION_ENGINE"

        # 비방향 관찰 알림에 명시된 전용 관찰 라벨만 별도로 보존한다.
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
                        return "DECISION_ENGINE"
                    return "BOS_CHOCH_WATCH_5M"
                if entry_label in ("EMA20_1M", "EMA20_3M", "EMA20_5M", "EMA30_3M", "SESSION_EMA") and (
                    is_trade_signal_row or is_direction_row
                    or is_start_direction_row or is_final_direction_row
                    or is_buy_signal_row
                ):
                    return entry_label
                if re.fullmatch(r"[A-Z0-9_+-]+", entry_label):
                    return entry_label

        # Legacy fallback: all confirmed market-direction events belong to DECISION_ENGINE.
        if (
            is_direction_row
            or is_start_direction_row
            or is_final_direction_row
            or is_buy_signal_row
            or is_trade_signal_row
            or re.search(r"(?:최종\s*방향\s*엔진|확정\s*엔진)\s*:\s*[^\n]*BOS", text, re.IGNORECASE)
            or re.search(r"\bBOS\s*(?:FINAL|5M|5분)", upper)
        ):
            return "DECISION_ENGINE"

        if "SOX TREND PULLBACK" in upper or "SOX 추세" in text:
            return "SOX_TREND_PULLBACK"
        if "EMA520" in upper or "EMA5/EMA20" in upper or "EMA5/EMA10" in upper:
            return "DECISION_ENGINE"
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
    if is_market_timing_row and _sheet_event_market_code in ("KOR", "USA"):
        sheet_price_market_mode = _sheet_event_market_code

    is_usa_vertex_trade_row = bool(
        is_trade_signal_row
        and _sheet_event_market_code == "USA"
        and "[VERTEX DETECTION SIGNAL]" in log_msg.upper()
    )
    if is_usa_vertex_trade_row:
        # Direction is decided by SOXX Vertex Detection, but the displayed worksheet quote is SOXL
        # for both BULLISH and BEARISH structure events.
        sheet_price_market_mode = "USA"
        sheet_price_ticker = USA_LEV
    elif (
        (_is_direction_price_row or is_market_timing_row)
        and sheet_price_market_mode in ("KOR", "USA")
    ):
        if is_market_timing_row:
            sheet_price_ticker = (
                USA_LEV if sheet_price_market_mode == "USA" else KOR_LEV
            )
        elif sheet_trend_direction in ("BULLISH", "BEARISH"):
            if sheet_price_market_mode == "USA":
                # SOXX is structure-only. All USA direction/price reference rows
                # use SOXL regardless of BULLISH or BEARISH classification.
                sheet_price_ticker = USA_LEV
            else:
                sheet_price_ticker = KOR_LEV if sheet_trend_direction == "BULLISH" else KOR_INV

    # Preserve a price embedded in the event message as the event-time PRICE.
    sheet_event_price_snapshot = None
    if is_market_timing_row and sheet_price_ticker:
        timing_quote_match = re.search(
            r"(?m)^\s*•\s*현재가:\s*[^()\n]*\((?P<ticker>[^)]+)\)\s*(?P<currency>₩|\$)\s*(?P<price>[\d,]+(?:\.[\d]+)?)",
            log_msg,
        )
        if timing_quote_match:
            quoted_ticker = str(timing_quote_match.group("ticker") or "").upper().strip()
            if quoted_ticker == str(sheet_price_ticker).upper().strip():
                try:
                    quoted_price = float(
                        timing_quote_match.group("price").replace(",", "")
                    )
                    if quoted_price > 0:
                        sheet_event_price_snapshot = quoted_price
                except (TypeError, ValueError, OverflowError):
                    sheet_event_price_snapshot = None
    elif is_usa_vertex_trade_row:
        soxl_quote_match = re.search(
            r"(?m)^\s*•\s*SOXL 현재가:\s*\$(?P<price>[\d,]+(?:\.[\d]+)?)",
            log_msg,
        )
        if soxl_quote_match:
            try:
                quoted_price = float(soxl_quote_match.group("price").replace(",", ""))
                if quoted_price > 0:
                    sheet_event_price_snapshot = quoted_price
            except (TypeError, ValueError, OverflowError):
                sheet_event_price_snapshot = None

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
        event_market_mode, event_price_ticker, event_price_snapshot,
    ):
        inserted = False
        try:
            if _sheet_quota_is_blocked():
                return

            client = get_gspread_client()
            if not client:
                return

            sheet = client.open_by_key(CONFIG.get("SPREADSHEET_ID")).worksheet("TRADING")

            # Prefer the quote embedded in the timing alert; it is the event-time reference.
            try:
                event_price = float(event_price_snapshot or 0.0)
            except (TypeError, ValueError, OverflowError):
                event_price = 0.0
            if not (event_price > 0.0 and event_price < float("inf")):
                event_price = 0.0
            if event_price <= 0.0 and event_price_ticker and event_market_mode in ("KOR", "USA"):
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
                # F열은 손절률이 아니라 해당 이벤트가 발생한 시장을 표시한다.
                _market_header = (
                    str(header_values[5] or "").strip().upper()
                    if len(header_values) >= 6 else ""
                )
                if _market_header in (
                    "", "HARD_STOP_PERCENT", "HARD STOP PERCENT",
                    "STOP_LOSS_PERCENT", "STOP LOSS PERCENT",
                ):
                    try:
                        sheet.update_cell(1, 6, "MARKET")
                        while len(header_values) < 6:
                            header_values.append("")
                        header_values[5] = "MARKET"
                    except Exception as market_header_error:
                        log_to_file(
                            "⚠️ [TRADING_SHEET] F열 MARKET 제목 변경 실패: "
                            f"{market_header_error}"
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

                # Use the event-time market resolved before the async worker starts.
                event_market_code = _sheet_event_market_code
                new_row_data[5] = event_market_code

                # 9.22.14: B/E 컬럼 제거에 따라 설정/로그 컬럼을 2칸 왼쪽으로 이동
                new_row_data[8] = LIVE_CONFIG.get("MAX_DAILY_TRADES", 6)
                new_row_data[9] = ""
                new_row_data[10] = LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 180)
                new_row_data[11] = LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5)
                timing_decision = (
                    "BUY" if event_trend_direction == "BULLISH"
                    else "SELL" if event_trend_direction == "BEARISH"
                    else ""
                ) if is_market_timing_row else ""
                new_row_data[12] = timing_decision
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
            sheet_price_market_mode, sheet_price_ticker, sheet_event_price_snapshot,
        ),
        daemon=True,
    ).start()
    return True


def kis_request(method, url, **kwargs):
    """한국투자증권 REST API 공통 호출 (유량 제어 + 연결 장애 회로차단기)"""
    global KIS_LAST_REQUEST_TIME, KIS_REQUEST_COUNT, KIS_LAST_REQUEST_TS
    global KIS_CONNECT_TIMEOUT_COUNT, KIS_CIRCUIT_OPEN_UNTIL
    global KIS_CIRCUIT_HALF_OPEN, KIS_CIRCUIT_LAST_LOG_TS

    method = method.upper()
    if "timeout" not in kwargs:
        kwargs["timeout"] = 5

    request_target = str(url).split("?", 1)[0]

    def _safe_error_detail(error):
        # requests 예외의 URL query에서 계좌번호/인증 파라미터를 숨긴다.
        detail = str(error)
        detail = re.sub(
            r"(\burl:\s*[^?\s]+)\?[^\s)]*",
            r"\1?<query-redacted>",
            detail,
            flags=re.IGNORECASE,
        )
        detail = re.sub(
            r"\b(CANO|APP_KEY|APP_SECRET|ACCESS_TOKEN|AUTH|KEYB)=([^&\s)]+)",
            r"\1=<redacted>",
            detail,
            flags=re.IGNORECASE,
        )
        return detail[:240]

    def _sanitize_exception_for_caller(error):
        # Keep the original Requests exception class (ConnectTimeout/ReadTimeout
        # detection remains intact), but replace its string args before re-raising.
        safe_detail = _safe_error_detail(error)
        try:
            error.args = (safe_detail,)
        except Exception:
            pass
        return safe_detail

    with KIS_API_LOCK:
        # AUTO OFF blocks background account/trading requests. The only exception
        # is a thread-local scope opened by an explicit Telegram manual-order command.
        if (
            "/trading/" in request_target.lower()
            and is_observation_mode()
            and not _manual_kis_access_active()
        ):
            log_event_keepalive(
                "AUTO_OFF_KIS_TRADING_API_BLOCK",
                f"⛔ [AUTO OFF] KIS 거래 API 차단 — 요청 미전송 | {method} {request_target}",
                interval_sec=60,
            )
            raise RuntimeError("AUTO_OFF: KIS trading/account endpoint is disabled")

        now = time.monotonic()

        # OPEN 상태에서는 네트워크 호출을 보내지 않고 즉시 실패시킨다.
        # 락이 전체 요청을 직렬화하므로 cooldown 만료 후 첫 호출 하나만
        # HALF-OPEN 복구 확인 요청(probe)을 수행한다.
        if KIS_CIRCUIT_OPEN_UNTIL > 0:
            remaining = KIS_CIRCUIT_OPEN_UNTIL - now
            if remaining > 0:
                if now - KIS_CIRCUIT_LAST_LOG_TS >= KIS_CIRCUIT_LOG_INTERVAL_SEC:
                    log_to_file(
                        f"🛡️ [KIS CIRCUIT] OPEN | 남은 차단시간={remaining:.1f}s"
                        f" | 요청 생략: {method} {request_target}"
                    )
                    KIS_CIRCUIT_LAST_LOG_TS = now
                raise KISCircuitOpenError(
                    f"KIS API connection circuit is open; retry in {remaining:.1f}s"
                )

            if not KIS_CIRCUIT_HALF_OPEN:
                KIS_CIRCUIT_HALF_OPEN = True
                KIS_CIRCUIT_LAST_LOG_TS = now
                log_to_file(
                    f"🔄 [KIS CIRCUIT] HALF-OPEN | 연결 복구 확인 요청: "
                    f"{method} {request_target}"
                )

        elapsed = now - KIS_LAST_REQUEST_TIME
        if elapsed < KIS_MIN_REQUEST_INTERVAL:
            time.sleep(KIS_MIN_REQUEST_INTERVAL - elapsed)

        request_started = time.monotonic()
        try:
            response = requests.request(method, url, **kwargs)
            request_finished = time.monotonic()
            KIS_LAST_REQUEST_TIME = request_finished
            KIS_LAST_REQUEST_TS = time.time()
            KIS_REQUEST_COUNT += 1

            had_connection_failures = KIS_CONNECT_TIMEOUT_COUNT > 0
            was_half_open = KIS_CIRCUIT_HALF_OPEN
            was_circuit_open = KIS_CIRCUIT_OPEN_UNTIL > 0
            KIS_CONNECT_TIMEOUT_COUNT = 0
            KIS_CIRCUIT_OPEN_UNTIL = 0.0
            KIS_CIRCUIT_HALF_OPEN = False
            KIS_CIRCUIT_LAST_LOG_TS = 0.0
            if had_connection_failures or was_half_open or was_circuit_open:
                log_to_file(
                    f"✅ [KIS CIRCUIT] 연결 복구 확인 | HTTP {response.status_code}"
                    f" | elapsed={request_finished - request_started:.2f}s"
                )

            if response.status_code == 403:
                content_type = str(
                    (getattr(response, "headers", {}) or {}).get("Content-Type") or ""
                ).split(";", 1)[0]
                request_id = str(
                    (getattr(response, "headers", {}) or {}).get("X-Request-Id")
                    or (getattr(response, "headers", {}) or {}).get("X-Correlation-Id")
                    or ""
                )
                log_to_file(
                    "🚨 [KIS API] HTTP 403"
                    f" | method={method} path={request_target}"
                    f" | content_type={content_type or '-'}"
                    f" | request_id={request_id[:100] or '-'}"
                )

            return response

        except requests.exceptions.ConnectTimeout as exc:
            safe_detail = _sanitize_exception_for_caller(exc)
            request_finished = time.monotonic()
            KIS_LAST_REQUEST_TIME = request_finished
            elapsed_sec = request_finished - request_started

            if KIS_CIRCUIT_HALF_OPEN:
                # 복구 probe에서도 연결이 되지 않으면 즉시 cooldown을 다시 시작한다.
                KIS_CIRCUIT_OPEN_UNTIL = request_finished + KIS_CIRCUIT_COOLDOWN_SEC
                KIS_CIRCUIT_HALF_OPEN = False
                KIS_CONNECT_TIMEOUT_COUNT = 0
                KIS_CIRCUIT_LAST_LOG_TS = request_finished
                log_to_file(
                    f"🛑 [KIS CIRCUIT] 복구 확인 실패 | "
                    f"{KIS_CIRCUIT_COOLDOWN_SEC:.0f}s 추가 차단"
                )
                failure_count = "HALF-OPEN"
            else:
                KIS_CONNECT_TIMEOUT_COUNT += 1
                failure_count = (
                    f"{KIS_CONNECT_TIMEOUT_COUNT}/{KIS_CONNECT_TIMEOUT_THRESHOLD}"
                )
                if KIS_CONNECT_TIMEOUT_COUNT >= KIS_CONNECT_TIMEOUT_THRESHOLD:
                    KIS_CIRCUIT_OPEN_UNTIL = (
                        request_finished + KIS_CIRCUIT_COOLDOWN_SEC
                    )
                    KIS_CONNECT_TIMEOUT_COUNT = 0
                    KIS_CIRCUIT_HALF_OPEN = False
                    KIS_CIRCUIT_LAST_LOG_TS = request_finished
                    log_to_file(
                        f"🛑 [KIS CIRCUIT] ConnectTimeout "
                        f"{KIS_CONNECT_TIMEOUT_THRESHOLD}회 연속 발생"
                        f" | {KIS_CIRCUIT_COOLDOWN_SEC:.0f}s 요청 차단"
                    )

            log_to_file(
                f"⏰ [KIS API] {method} {request_target} ConnectTimeout"
                f" | elapsed={elapsed_sec:.2f}s"
                f" | consecutive={failure_count}"
                f" | detail={safe_detail}"
            )
            raise

        except requests.exceptions.ReadTimeout as exc:
            safe_detail = _sanitize_exception_for_caller(exc)
            request_finished = time.monotonic()
            KIS_LAST_REQUEST_TIME = request_finished
            elapsed_sec = request_finished - request_started

            # ReadTimeout은 TCP 연결이 성립된 뒤 응답을 기다리다 난 오류이므로
            # 연결 실패 누적 횟수에는 포함하지 않고 HALF-OPEN도 해제한다.
            was_half_open = KIS_CIRCUIT_HALF_OPEN
            KIS_CONNECT_TIMEOUT_COUNT = 0
            KIS_CIRCUIT_OPEN_UNTIL = 0.0
            KIS_CIRCUIT_HALF_OPEN = False
            KIS_CIRCUIT_LAST_LOG_TS = 0.0
            log_to_file(
                f"⏰ [KIS API] {method} {request_target} ReadTimeout"
                f" | elapsed={elapsed_sec:.2f}s"
                f" | TCP 연결 후 응답 대기 시간 초과"
                f" | detail={safe_detail}"
            )
            if was_half_open:
                log_to_file("✅ [KIS CIRCUIT] TCP 연결 복구 확인(ReadTimeout); 회로차단 해제")
            raise

        except requests.exceptions.Timeout as exc:
            safe_detail = _sanitize_exception_for_caller(exc)
            request_finished = time.monotonic()
            KIS_LAST_REQUEST_TIME = request_finished
            elapsed_sec = request_finished - request_started
            KIS_CONNECT_TIMEOUT_COUNT = 0

            if KIS_CIRCUIT_HALF_OPEN:
                KIS_CIRCUIT_OPEN_UNTIL = (
                    request_finished + KIS_CIRCUIT_COOLDOWN_SEC
                )
                KIS_CIRCUIT_HALF_OPEN = False
                KIS_CIRCUIT_LAST_LOG_TS = request_finished
                log_to_file(
                    f"🛑 [KIS CIRCUIT] HALF-OPEN 확인 요청 시간 초과"
                    f" | {KIS_CIRCUIT_COOLDOWN_SEC:.0f}s 추가 차단"
                )

            log_to_file(
                f"⏰ [KIS API] {method} {request_target} {type(exc).__name__}"
                f" | elapsed={elapsed_sec:.2f}s"
                f" | detail={safe_detail}"
            )
            raise

        except Exception as exc:
            safe_detail = _sanitize_exception_for_caller(exc)
            request_finished = time.monotonic()
            KIS_LAST_REQUEST_TIME = request_finished
            KIS_CONNECT_TIMEOUT_COUNT = 0

            if KIS_CIRCUIT_HALF_OPEN:
                KIS_CIRCUIT_OPEN_UNTIL = (
                    request_finished + KIS_CIRCUIT_COOLDOWN_SEC
                )
                KIS_CIRCUIT_HALF_OPEN = False
                KIS_CIRCUIT_LAST_LOG_TS = request_finished
                log_to_file(
                    f"🛑 [KIS CIRCUIT] HALF-OPEN 확인 요청 실패"
                    f" | {KIS_CIRCUIT_COOLDOWN_SEC:.0f}s 추가 차단"
                    f" | {type(exc).__name__}: {safe_detail[:160]}"
                )

            log_to_file(
                f"❌ [KIS API] {method} 요청 실패: {request_target}"
                f" | {type(exc).__name__}: {safe_detail}"
            )
            raise


def _restore_kis_access_token_from_disk(now_ts=None):
    """Restore a still-valid token for this KIS URL/app-key pair after restart."""
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME, KIS_TOKEN_RETRY_AFTER

    current_ts = float(now_ts if now_ts is not None else time.time())
    base_url = str(CONFIG.get("URL_BASE") or "").strip().rstrip("/")
    app_key = str(CONFIG.get("APP_KEY") or "").strip()
    app_secret = str(CONFIG.get("APP_SECRET") or "").strip()
    if not base_url or not app_key or not app_secret:
        return False
    try:
        cache_path = kis_access_token_cache_path(SYS_DIR, base_url, app_key, app_secret)
        cached = load_kis_cached_access_token(
            cache_path,
            base_url,
            app_key,
            app_secret,
            now_ts=current_ts,
            min_remaining_sec=600.0,
        )
    except Exception:
        return False
    if not isinstance(cached, dict):
        return False
    ACCESS_TOKEN = str(cached.get("access_token") or "").strip()
    TOKEN_EXPIRE_TIME = float(cached.get("expires_at") or 0.0)
    if not ACCESS_TOKEN or TOKEN_EXPIRE_TIME <= current_ts + 600.0:
        ACCESS_TOKEN = ""
        TOKEN_EXPIRE_TIME = 0.0
        return False
    KIS_TOKEN_RETRY_AFTER = 0.0
    remaining_minutes = int(max(0.0, TOKEN_EXPIRE_TIME - current_ts) // 60.0)
    log_to_file(
        "🔐 [AUTH] 저장된 KIS AccessToken 복원 완료"
        f" | 남은 유효시간={remaining_minutes}분"
        " | 신규 발급 요청 생략"
    )
    return True


def get_access_token(force=False, rejected_token=None):
    """Return a cached KIS token, or force-refresh one explicitly rejected as expired."""
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME
    global KIS_TOKEN_RETRY_AFTER, KIS_TOKEN_LAST_FAIL_LOG_TS, KIS_TOKEN_LAST_ERROR

    force_refresh = bool(force)
    rejected_token = str(rejected_token or "").strip()
    now = time.time()
    if force_refresh:
        # Another worker may already have refreshed the exact token that this
        # request used. Reuse that replacement instead of issuing another token.
        if (
            rejected_token
            and ACCESS_TOKEN
            and ACCESS_TOKEN != rejected_token
            and now < TOKEN_EXPIRE_TIME - 600
        ):
            return ACCESS_TOKEN
    else:
        if ACCESS_TOKEN and now < TOKEN_EXPIRE_TIME - 600:
            return ACCESS_TOKEN
        if _restore_kis_access_token_from_disk(now_ts=now):
            return ACCESS_TOKEN

    # Fail early and explain missing local config without sending an invalid token request.
    missing = [
        key for key in ("URL_BASE", "APP_KEY", "APP_SECRET")
        if not str(CONFIG.get(key) or "").strip()
    ]
    if missing:
        KIS_TOKEN_LAST_ERROR = "CONFIG_MISSING:" + ",".join(missing)
        if now - KIS_TOKEN_LAST_FAIL_LOG_TS >= 10:
            log_to_file(
                "❌ [AUTH] KIS 인증 설정 누락: "
                + ", ".join(missing)
            )
            KIS_TOKEN_LAST_FAIL_LOG_TS = now
        return None

    if now < KIS_TOKEN_RETRY_AFTER:
        return None

    with KIS_TOKEN_LOCK:
        now = time.time()
        if force_refresh:
            if (
                rejected_token
                and ACCESS_TOKEN
                and ACCESS_TOKEN != rejected_token
                and now < TOKEN_EXPIRE_TIME - 600
            ):
                return ACCESS_TOKEN
        else:
            if ACCESS_TOKEN and now < TOKEN_EXPIRE_TIME - 600:
                return ACCESS_TOKEN
            if _restore_kis_access_token_from_disk(now_ts=now):
                return ACCESS_TOKEN
        if now < KIS_TOKEN_RETRY_AFTER:
            return None

        base_url = str(CONFIG.get("URL_BASE") or "").strip().rstrip("/")
        app_key = str(CONFIG.get("APP_KEY") or "").strip()
        app_secret = str(CONFIG.get("APP_SECRET") or "").strip()

        if force_refresh:
            # Check whether another SnowBall process has already written a
            # replacement token. The cache identity is scoped to URL/app keys.
            cache_path = kis_access_token_cache_path(
                SYS_DIR, base_url, app_key, app_secret
            )
            cached = load_kis_cached_access_token(
                cache_path,
                base_url,
                app_key,
                app_secret,
                now_ts=now,
                min_remaining_sec=0.0,
            )
            if (
                rejected_token
                and isinstance(cached, dict)
                and str(cached.get("access_token") or "").strip() != rejected_token
                and float(cached.get("expires_at") or 0.0) > now + 60.0
            ):
                ACCESS_TOKEN = str(cached.get("access_token") or "").strip()
                TOKEN_EXPIRE_TIME = float(cached.get("expires_at") or 0.0)
                log_to_file(
                    "🔐 [AUTH] 다른 작업에서 갱신된 KIS AccessToken 재사용"
                    " | 중복 재발급 생략"
                )
                return ACCESS_TOKEN

            # Do not let the ordinary disk-restore path put the rejected token
            # straight back into memory after a failed refresh.
            try:
                if os.path.exists(cache_path):
                    os.remove(cache_path)
            except OSError as cache_exc:
                log_to_file(
                    "⚠️ [AUTH] 만료 AccessToken 캐시 삭제 실패"
                    f" | {type(cache_exc).__name__}"
                )
            ACCESS_TOKEN = ""
            TOKEN_EXPIRE_TIME = 0.0
            log_to_file(
                "♻️ [AUTH] KIS EGW00123 확인 — 기존 AccessToken 폐기 후 강제 재발급"
            )

        url = f"{base_url}/oauth2/tokenP"
        body = {
            "grant_type": "client_credentials",
            "appkey": app_key,
            "appsecret": app_secret,
        }

        try:
            res = kis_request("POST", url, json=body, timeout=5)
            if res.status_code == 200 and res.text.strip():
                res_json = res.json()
                token_value = str(res_json.get("access_token") or "").strip()
                try:
                    expires_in = float(res_json.get("expires_in", 86400) or 86400)
                except (TypeError, ValueError, OverflowError):
                    expires_in = 86400.0
                if not token_value:
                    raise ValueError("KIS token response did not include access_token")
                if not math.isfinite(expires_in) or expires_in <= 0:
                    expires_in = 86400.0
                expires_at = time.time() + expires_in
                ACCESS_TOKEN = token_value
                TOKEN_EXPIRE_TIME = expires_at
                KIS_TOKEN_RETRY_AFTER = 0.0
                KIS_TOKEN_LAST_ERROR = ""
                try:
                    cache_path = kis_access_token_cache_path(
                        SYS_DIR, base_url, app_key, app_secret
                    )
                    save_kis_cached_access_token(
                        cache_path,
                        base_url,
                        app_key,
                        app_secret,
                        ACCESS_TOKEN,
                        TOKEN_EXPIRE_TIME,
                    )
                    log_to_file(
                        "💾 [AUTH] KIS AccessToken 안전 저장 완료"
                        " | 저장 위치=.kis_auth/ (파일 권한 0600)"
                    )
                except Exception as cache_exc:
                    # Token use remains available in this process; a failed disk
                    # write is visible because restart persistence would be lost.
                    log_to_file(
                        "⚠️ [AUTH] KIS AccessToken 파일 저장 실패"
                        f" | {type(cache_exc).__name__}"
                    )
                log_to_file("🔑 [AUTH] 한국투자증권 API AccessToken 발급 완료")
                return ACCESS_TOKEN

            diagnostic, retry_after_seconds = describe_kis_http_error(
                res,
                secrets=(app_key, app_secret, ACCESS_TOKEN),
            )
            KIS_TOKEN_LAST_ERROR = diagnostic or f"HTTP {res.status_code}"
            cooldown_seconds = max(
                float(KIS_TOKEN_COOLDOWN_SEC),
                float(retry_after_seconds or 0.0),
            )
            KIS_TOKEN_RETRY_AFTER = time.time() + cooldown_seconds
            if time.time() - KIS_TOKEN_LAST_FAIL_LOG_TS >= 10:
                log_to_file(
                    f"⚠️ [AUTH] AccessToken 발급 실패: {KIS_TOKEN_LAST_ERROR} "
                    f"→ {int(cooldown_seconds)}초 후 재시도"
                )
                KIS_TOKEN_LAST_FAIL_LOG_TS = time.time()
        except Exception as e:
            error_text = f"{type(e).__name__}: {str(e)[:180]}"
            for secret in (app_key, app_secret, ACCESS_TOKEN):
                if secret:
                    error_text = error_text.replace(secret, "[REDACTED]")
            KIS_TOKEN_LAST_ERROR = error_text
            KIS_TOKEN_RETRY_AFTER = time.time() + KIS_TOKEN_COOLDOWN_SEC
            if time.time() - KIS_TOKEN_LAST_FAIL_LOG_TS >= 10:
                log_to_file(
                    f"❌ [AUTH] AccessToken 발급 예외: {KIS_TOKEN_LAST_ERROR} "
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


def _usa_kis_quote_exchange_code(ticker, session):
    """Resolve the quote API EXCD from the same ETF/session route map as candles."""
    routes = _usa_kis_exchange_routes_for_symbol(ticker, session)
    if routes:
        return routes[0]
    listing = _usa_exchange_for_ticker(ticker)
    if str(session or "").upper().strip() == "DAY":
        return {"NASD": "BAQ", "NYSE": "BAY", "AMEX": "BAA"}.get(listing, "")
    return {"NASD": "NAS", "NYSE": "NYS", "AMEX": "AMS"}.get(listing, "")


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

        # Current-price quotes use the same per-ETF exchange/session routing
        # as the completed-candle collectors: BAQ/BAY/BAA during DAY and
        # NAS/NYS/AMS during PREMARKET/REGULAR/AFTER.
        excd = _usa_kis_quote_exchange_code(ticker_clean, usa_session)
        if not excd:
            log_event_keepalive(
                "USA_QUOTE_ROUTE_UNCONFIGURED_" + ticker_clean,
                "⚠️ [USA QUOTE] " + ticker_clean
                + " | " + usa_session + " 거래소 시세 경로 미설정 — 이전 경로 미사용",
                interval_sec=300,
            )
            return 0.0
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
    """Return the shared KST/NY cycle key for the 23-hour USA session schedule."""
    try:
        now_kst = _as_kst_datetime(now_ny)
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        session = str(session or get_usa_session(now_kst)).upper().strip()
        if session == "DAY":
            # NY 21:00 starts the next U.S. trade date; this is the current KST date.
            return now_kst.date().isoformat()
        if session == "GAP":
            # Sunday NY 20:00 is the pre-open gap for Monday; weekday 20:00
            # is the post-AFTER gap for the current New York trade date.
            if now_ny.weekday() == 6:
                return now_kst.date().isoformat()
            return now_ny.date().isoformat()
        if session in {"REGULAR", "AFTER"} and now_kst.hour < 10:
            # After KST midnight, regular/after bars belong to the prior KST cycle.
            return (now_kst.date() - timedelta(days=1)).isoformat()
        return now_ny.date().isoformat()
    except Exception:
        return _as_kst_datetime().strftime("%Y-%m-%d")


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
    """Keep the visible strategy identifier aligned with the only active signal engine."""
    mode = str(market_mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "NONE").upper().strip()
    engine = "DECISION_ENGINE" if mode in ("KOR", "USA") else "NONE"
    LIVE_CONFIG["RESOLVED_ENGINE"] = engine
    LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = engine
    return engine



# ==============================================================================
# AUTO SUPPORT / RESISTANCE ENGINE
# KAIROS AUTO와 유사한 방식으로 1분봉의 Swing High/Low를 이용해
# 수평 지지/저항 + 대각 추세선 후보를 자동 탐색한다.
# ※ KAIROS 내부 알고리즘을 복제한 것이 아니라, 실시간 자동매매용으로 단순화한 구현.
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
    # AUTO state is irrelevant here; confirmed strategy decisions remain observable.
    if not bool(entry_allowed):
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


def update_rapid_move_guard(mode, source_df=None, state_scope=None, restore_state=None):
    """Guard entries after completed-bar shocks; USA direction is based only on 1m/2m/3m."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return {"active": False}
    scope = str(state_scope or "").strip().upper()
    state_key = f"{mode}:{scope}" if scope else mode
    states = LIVE_CONFIG.setdefault("_RAPID_MOVE_GUARD_STATE", {})
    st = states.setdefault(state_key, {
        "active": False, "until": 0.0, "bar": "", "stable": 0, "reason": "", "alert": 0.0,
        "direction": "NEUTRAL", "direction_icon": "🟡", "direction_label": "방향 판정 보류", "direction_basis": "",
        "event_bar": "", "event_timestamp": 0.0, "event_direction": "",
        "trigger_period": "", "trigger_move_pct": None, "trigger_threshold_pct": None,
    })
    now = time.time()
    restore = restore_state if isinstance(restore_state, dict) else {}
    if bool(restore.get("active")) and not bool(st.get("active")):
        restore_until = _safe_float(restore.get("until"), 0.0)
        restore_direction = str(restore.get("direction") or "NEUTRAL").upper().strip()
        if restore_direction not in {"BULLISH", "BEARISH"}:
            restore_direction = "NEUTRAL"
        # A process restart must not silently clear an unfinished shock cooldown.
        # If an older snapshot lacks an expiry, conservatively restart the pause.
        if restore_until <= 0.0:
            restore_until = now + max(
                30.0,
                float(LIVE_CONFIG.get("RAPID_MOVE_GUARD_PAUSE_SEC", 180.0) or 180.0),
            )
        st.update({
            "active": True,
            "until": restore_until,
            "stable": max(0, int(restore.get("stable", 0) or 0)),
            "direction": restore_direction,
            "reason": str(restore.get("reason") or "재시작 후 급변동 안정화 상태 복원"),
            "event_bar": str(restore.get("event_bar") or st.get("event_bar") or ""),
            "event_timestamp": _safe_float(restore.get("event_timestamp"), st.get("event_timestamp", 0.0)),
            "event_direction": restore_direction,
        })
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
                    values = pd.to_numeric(
                        raw[name].astype(str).str.replace(",", "", regex=False),
                        errors="coerce",
                    )
                    if values.notna().any():
                        return values.reset_index(drop=True)
            return pd.Series([float("nan")] * len(raw))

        closes = nums(["stck_prpr", "close", "Close", "last"])
        highs = nums(["stck_hgpr", "high", "High"])
        lows = nums(["stck_lwpr", "low", "Low"])
        highs = highs.fillna(closes)
        lows = lows.fillna(closes)
        source_tz = ZoneInfo("America/New_York" if mode == "USA" else "Asia/Seoul")
        now_min = _as_kst_datetime().replace(second=0, microsecond=0, tzinfo=None)
        stamps = []
        for i in range(len(raw)):
            row = raw.iloc[i]
            stamp = pd.NaT
            digits = re.sub(r"\D", "", str(row.get("minute_key", "") or ""))
            if len(digits) >= 12:
                stamp = pd.to_datetime(digits[:12], format="%Y%m%d%H%M", errors="coerce")
            if pd.isna(stamp):
                date_text = re.sub(r"\D", "", str(row.get("stck_bsop_date", "") or ""))[:8]
                time_text = re.sub(r"\D", "", str(row.get("stck_cntg_hour", "") or ""))
                if len(date_text) == 8 and time_text:
                    if len(time_text) <= 4:
                        stamp = pd.to_datetime(
                            date_text + time_text.zfill(4),
                            format="%Y%m%d%H%M",
                            errors="coerce",
                        )
                    else:
                        stamp = pd.to_datetime(
                            date_text + time_text.zfill(6)[-6:],
                            format="%Y%m%d%H%M%S",
                            errors="coerce",
                        )
            if pd.isna(stamp):
                for column in ("datetime", "timestamp", "time"):
                    value = row.get(column)
                    if value is not None and not isinstance(value, (int, float)):
                        stamp = pd.to_datetime(value, errors="coerce")
                        if pd.notna(stamp):
                            break
            if pd.isna(stamp) and isinstance(source_df.index[i], (datetime, pd.Timestamp)):
                stamp = pd.to_datetime(source_df.index[i], errors="coerce")
            if pd.notna(stamp):
                stamp = pd.Timestamp(stamp)
                if stamp.tzinfo is None:
                    stamp = stamp.tz_localize(
                        source_tz, ambiguous="NaT", nonexistent="shift_forward"
                    )
                if pd.notna(stamp) and stamp.tzinfo is not None:
                    stamp = stamp.tz_convert(ZoneInfo("Asia/Seoul")).tz_localize(None)
            stamps.append(stamp)

        frame = pd.DataFrame({
            "ts": pd.to_datetime(stamps, errors="coerce"),
            "c": closes,
            "h": highs,
            "l": lows,
        })
        frame = frame.dropna(subset=["ts", "c", "h", "l"])
        if not frame.empty:
            frame["ts"] = frame["ts"].dt.floor("min")
            frame = (
                frame[frame["ts"] < now_min]
                .sort_values("ts")
                .drop_duplicates("ts", keep="last")
                .reset_index(drop=True)
            )

        minimum_rows = 2 if mode == "USA" else 6
        if len(frame) < minimum_rows:
            return dict(st)

        key = frame["ts"].iloc[-1].strftime("%Y%m%d%H%M")
        values = frame["c"].astype(float).reset_index(drop=True)
        current = float(values.iloc[-1])
        previous = float(values.iloc[-2])
        if min(current, previous) <= 0:
            return dict(st)

        candle_range = max(
            0.0,
            (float(frame["h"].iloc[-1]) - float(frame["l"].iloc[-1])) / previous * 100.0,
        )
        move_1m = None
        move_2m = None
        move_3m = None
        thresholds_for_detector = {}
        if mode == "USA":
            thresholds_for_detector = {
                "1분 변화": max(0.01, float(LIVE_CONFIG.get("RAPID_MOVE_GUARD_1M_PCT_USA", 1.00) or 1.00)),
                "2분 변화": max(0.01, float(LIVE_CONFIG.get("RAPID_MOVE_GUARD_2M_PCT_USA", 1.25) or 1.25)),
                "3분 변화": max(0.01, float(LIVE_CONFIG.get("RAPID_MOVE_GUARD_3M_PCT_USA", 1.50) or 1.50)),
            }
            rapid_rows = []
            for stamp_value, close_value in zip(frame["ts"], values):
                stamp = pd.Timestamp(stamp_value)
                if stamp.tzinfo is None:
                    stamp = stamp.tz_localize(ZoneInfo("Asia/Seoul"))
                else:
                    stamp = stamp.tz_convert(ZoneInfo("Asia/Seoul"))
                rapid_rows.append({
                    "timestamp": float(stamp.timestamp()),
                    "close": float(close_value),
                })
            from vertex_detection import detect_rapid_move
            rapid_detection = detect_rapid_move(
                rapid_rows,
                threshold_1m_pct=thresholds_for_detector["1분 변화"],
                threshold_2m_pct=thresholds_for_detector["2분 변화"],
                threshold_3m_pct=thresholds_for_detector["3분 변화"],
            )
            detected_moves = rapid_detection.get("moves") or {}
            move_1m = detected_moves.get(1)
            move_2m = detected_moves.get(2)
            move_3m = detected_moves.get(3)
        else:
            move_1m = (current / previous - 1.0) * 100.0
            move_2m = (
                (current / float(values.iloc[-3]) - 1.0) * 100.0
                if len(values) >= 3 and float(values.iloc[-3]) > 0 else None
            )
            move_3m = (
                (current / float(values.iloc[-4]) - 1.0) * 100.0
                if len(values) >= 4 and float(values.iloc[-4]) > 0 else None
            )

        trigger_name = ""
        trigger_move = None
        trigger_threshold = None
        shock = False
        reason = ""
        direction_info = None

        if mode == "USA":
            thresholds = thresholds_for_detector
            window_moves = (
                ("1분 변화", move_1m),
                ("2분 변화", move_2m),
                ("3분 변화", move_3m),
            )
            # Shortest qualifying window wins so the latest impulse controls the
            # sign when a down/up/down/up sequence finishes with a sharp up bar.
            selected = next(
                (
                    (label, value, thresholds[label])
                    for label, value in window_moves
                    if value is not None and abs(value) >= thresholds[label]
                ),
                None,
            )
            if selected is not None:
                trigger_name, trigger_move, trigger_threshold = selected
                shock = True
                reason = (
                    f"{trigger_name} {abs(trigger_move):.2f}% "
                    f"(기준 {trigger_threshold:.2f}%)"
                )
                direction_info = classify_rapid_move_direction(
                    trigger_name,
                    move_1m,
                    move_3m if move_3m is not None else 0.0,
                    0.0,
                    move_2m_pct=move_2m,
                )
        else:
            value_3m = float(values.iloc[-4])
            value_4m = float(values.iloc[-5])
            value_5m = float(values.iloc[-6])
            if min(value_3m, value_4m, value_5m) <= 0:
                return dict(st)
            move_4m = (current / value_4m - 1.0) * 100.0
            move_5m = (current / value_5m - 1.0) * 100.0
            suffix = "KOR"
            defaults = (0.60, 1.00, 1.50, 0.90)
            t1, t3, t5, t_range = [
                max(0.01, float(LIVE_CONFIG.get(f"RAPID_MOVE_GUARD_{name}_PCT_{suffix}", default) or default))
                for name, default in zip(("1M", "3M", "5M", "RANGE"), defaults)
            ]
            ratios = [
                ("1분 변화", abs(move_1m) / t1, abs(move_1m), t1),
                ("3분 변화", abs(move_3m or 0.0) / t3, abs(move_3m or 0.0), t3),
                ("4분 변화", abs(move_4m) / t1, abs(move_4m), t1),
                ("5분 변화", abs(move_5m) / t5, abs(move_5m), t5),
                ("1분 고저폭", candle_range / t_range, candle_range, t_range),
            ]
            worst = max(ratios, key=lambda item: item[1])
            shock = worst[1] >= 1.0
            if shock:
                trigger_name = worst[0]
                trigger_move = (
                    move_1m if trigger_name == "1분 변화"
                    else move_3m if trigger_name == "3분 변화"
                    else move_4m if trigger_name == "4분 변화"
                    else move_5m if trigger_name == "5분 변화"
                    else None
                )
                trigger_threshold = worst[3]
                reason = f"{worst[0]} {worst[2]:.2f}% (기준 {worst[3]:.2f}%)"
                direction_info = classify_rapid_move_direction(
                    worst[0], move_1m, move_3m or 0.0, move_5m,
                    move_4m_pct=move_4m,
                )

        prior_active = bool(st.get("active"))
        if key != st.get("bar", ""):
            st["bar"] = key
            if shock and direction_info:
                pause = max(
                    30.0,
                    float(LIVE_CONFIG.get("RAPID_MOVE_GUARD_PAUSE_SEC", 180.0) or 180.0),
                )
                prior_direction = str(st.get("direction") or "NEUTRAL").upper()
                direction_changed = prior_direction != direction_info["direction"]
                new_episode = bool(not prior_active or direction_changed)
                event_timestamp = (
                    float(pd.Timestamp(frame["ts"].iloc[-1]).tz_localize(
                        ZoneInfo("Asia/Seoul")
                    ).timestamp())
                    if new_episode else float(st.get("event_timestamp", 0.0) or 0.0)
                )
                st.update({
                    "active": True,
                    "until": max(float(st.get("until", 0.0) or 0.0), now + pause),
                    "stable": 0,
                    "reason": reason,
                    "direction": direction_info["direction"],
                    "direction_icon": direction_info["icon"],
                    "direction_label": direction_info["label"],
                    "direction_basis": direction_info["basis"],
                    "direction_move_pct": direction_info["move_pct"],
                    "event_bar": key if new_episode else str(st.get("event_bar") or key),
                    "event_timestamp": event_timestamp,
                    "event_direction": (
                        direction_info["direction"]
                        if new_episode else str(st.get("event_direction") or direction_info["direction"])
                    ),
                    "trigger_period": trigger_name,
                    "trigger_move_pct": trigger_move,
                    "trigger_threshold_pct": trigger_threshold,
                })
                if mode == "USA":
                    metrics_text = (
                        f"1m={move_1m:+.2f}% "
                        f"2m={move_2m:+.2f}%" if move_2m is not None else f"1m={move_1m:+.2f}% 2m=N/A"
                    )
                    metrics_text += (
                        f" 3m={move_3m:+.2f}%" if move_3m is not None else " 3m=N/A"
                    )
                else:
                    metrics_text = (
                        f"1m={move_1m:+.2f}% 3m={move_3m:+.2f}% "
                        f"5m={move_5m:+.2f}% range={candle_range:.2f}%"
                    )
                direction_value = direction_info.get("move_pct")
                direction_detail = (
                    f"{direction_value:+.2f}% / {direction_info['basis']}"
                    if direction_value is not None else direction_info["basis"]
                )
                if (
                    not prior_active
                    or direction_changed
                    or now - float(st.get("alert", 0.0) or 0.0) >= pause
                ):
                    st["alert"] = now
                    log_to_file(
                        f"🚨 [RAPID MOVE GUARD] {mode} ON | "
                        f"{direction_info['icon']} {direction_info['label']} ({direction_detail}) | "
                        f"{reason} | {metrics_text}"
                    )
                    try:
                        if mode == "USA":
                            move_1m_text = f"{move_1m:+.2f}%" if move_1m is not None else "N/A"
                            move_2m_text = f"{move_2m:+.2f}%" if move_2m is not None else "N/A"
                            move_3m_text = f"{move_3m:+.2f}%" if move_3m is not None else "N/A"
                            rapid_message = (
                                f"{direction_info['icon']} [RAPID MOVE GUARD] USA\n"
                                f"• 급변동 방향: {direction_info['icon']} {direction_info['label']} ({direction_detail})\n"
                                f"• 1분 {move_1m_text} / 2분 {move_2m_text} / 3분 {move_3m_text}\n"
                                f"• 감지 기준: {reason}\n"
                                f"• 신규 자동매수 최소 {pause:.0f}초 차단, 이후 안정 완료봉 확인\n"
                                "• 기존 보유·청산·하드/소프트스탑 감시는 계속합니다.\n"
                                "• 급변동 해제 후에는 충격 이전 피봇을 버리고 이후 데이터로 V2를 다시 계산합니다."
                            )
                            send_telegram_message(rapid_message)
                        else:
                            send_telegram_message(
                                f"{direction_info['icon']} [RAPID MOVE GUARD] {mode}\n"
                                f"• 급변동 방향: {direction_info['icon']} {direction_info['label']} ({direction_detail})\n"
                                f"• 1분 {move_1m:+.2f}% / 3분 {move_3m:+.2f}% / 5분 {move_5m:+.2f}%\n"
                                f"• 최근 1분 고저폭: {candle_range:.2f}% | 감지 기준: {reason}\n"
                                f"• 신규 자동매수 최소 {pause:.0f}초 차단, 이후 완료봉 안정 확인\n"
                                "• 기존 보유·청산·하드/소프트스탑 감시는 계속합니다."
                            )
                    except Exception as exc:
                        log_to_file(f"⚠️ [RAPID MOVE GUARD] Telegram 실패: {exc}")
            elif st.get("active"):
                if mode == "USA":
                    calm = (
                        move_2m is not None
                        and move_3m is not None
                        and abs(move_1m) < thresholds["1분 변화"] * 0.5
                        and abs(move_2m) < thresholds["2분 변화"]
                        and abs(move_3m) < thresholds["3분 변화"]
                    )
                else:
                    calm = (
                        abs(move_1m) < t1 * 0.5
                        and abs(move_4m) < t1
                        and candle_range < t_range * 0.6
                        and abs(move_3m or 0.0) < t3
                        and abs(move_5m) < t5
                    )
                st["stable"] = int(st.get("stable", 0) or 0) + 1 if calm else 0

        required = max(1, int(LIVE_CONFIG.get("RAPID_MOVE_GUARD_STABLE_BARS", 2) or 2))
        if (
            st.get("active")
            and now >= float(st.get("until", 0.0) or 0.0)
            and int(st.get("stable", 0) or 0) >= required
        ):
            st.update({"active": False, "until": 0.0, "stable": 0, "reason": ""})
            try:
                send_telegram_message(
                    f"✅ [RAPID MOVE GUARD] {mode} 정상화\n"
                    f"• 최소 차단시간 경과 + 완료봉 {required}개 안정 확인 → 신규 자동매수 차단 해제\n"
                    "• 기존 추세·주문 필터는 그대로 적용됩니다."
                )
            except Exception as exc:
                log_to_file(f"⚠️ [RAPID MOVE GUARD] 복구 알림 실패: {exc}")
            log_to_file(f"✅ [RAPID MOVE GUARD] {mode} OFF | stable_bars={required}")

        states[state_key] = st
        return {
            **st,
            "move_1m_pct": move_1m,
            "move_2m_pct": move_2m,
            "move_3m_pct": move_3m,
            "move_4m_pct": move_4m if mode == "KOR" else None,
            "move_5m_pct": move_5m if mode == "KOR" else None,
            "candle_range_pct": candle_range,
            "trigger_period": str(st.get("trigger_period") or ""),
            "trigger_move_pct": st.get("trigger_move_pct"),
            "trigger_threshold_pct": st.get("trigger_threshold_pct"),
        }
    except Exception as exc:
        log_event_keepalive(
            f"RAPID_MOVE_GUARD_ERROR_{mode}",
            f"⚠️ [RAPID MOVE GUARD] {mode} 계산 실패: {type(exc).__name__}: {exc}",
            interval_sec=120,
        )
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


def cancel_working_order(ticker, mode, order_no, order_orgno=""):
    """Cancel only the unfilled remainder of a forced market-close SELL order."""
    ticker = str(ticker or "").upper().strip()
    mode = str(mode or "").upper().strip()
    order_no = str(order_no or "").strip()
    order_orgno = str(order_orgno or "").strip()
    if not ticker or not order_no:
        return False

    if mode == "USA":
        return _cancel_passive_entry_order(ticker, mode, order_no, order_orgno)

    if mode != "KOR" or not order_orgno:
        return False

    try:
        is_mock = "openapivts" in str(CONFIG.get("URL_BASE", "")).lower()
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-rvsecncl"
        tr_id = "VTTC0803U" if is_mock else "TTTC0803U"
        data = {
            "CANO": CONFIG.get("CANO"),
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "KRX_FWDG_ORD_ORGNO": order_orgno,
            "ORGN_ODNO": order_no,
            "ORD_DVSN": "01",
            "RVSE_CNCL_DVSN_CD": "02",
            "ORD_QTY": "0",
            "ORD_UNPR": "0",
            "QTY_ALL_ORD_YN": "Y",
        }
        response = kis_request(
            "POST", url, headers=build_headers(tr_id), json=data, timeout=8
        ).json()
        if str(response.get("rt_cd")) == "0":
            log_to_file(
                f"🧹 [MARKET CLOSE CANCEL] KOR {ticker} 미체결 잔량 취소 접수 "
                f"| ODNO={order_no}"
            )
            return True
        log_to_file(
            f"⚠️ [MARKET CLOSE CANCEL] KOR {ticker} 취소 실패 "
            f"| ODNO={order_no} | {response.get('msg1') or response.get('msg_cd')}"
        )
        return False
    except Exception as exc:
        log_to_file(
            f"⚠️ [MARKET CLOSE CANCEL] KOR {ticker} 취소 예외 "
            f"| ODNO={order_no} | {type(exc).__name__}: {exc}"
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




def _range_guard_blocks_non_guard_sell(side, ticker, is_range_guard=False):
    side = str(side or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    if side == "SELL" and ticker in RANGE_GUARD_PENDING_TICKERS and not is_range_guard:
        return True
    return False


def _manual_position_default_state():
    return {"version": 1, "updated_at": "", "positions": {}}


def _manual_position_load_state():
    with MANUAL_POSITION_STATE_LOCK:
        try:
            if not os.path.exists(MANUAL_POSITION_STATE_PATH):
                return _manual_position_default_state()
            state = read_json_state_file(MANUAL_POSITION_STATE_PATH)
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
            state["version"] = 1
            state["updated_at"] = datetime.now(
                ZoneInfo("Asia/Seoul")
            ).isoformat(timespec="seconds")
            write_json_state_file_atomic(
                MANUAL_POSITION_STATE_PATH,
                state,
                ensure_ascii=False,
                indent=2,
                fsync=True,
            )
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
        return bool(is_open and session in ("DAY", "PREMARKET", "REGULAR", "AFTER", "GAP")), session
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
            state = read_json_state_file(RANGE_GUARD_STATE_PATH)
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
            state["version"] = 1
            state["updated_at"] = datetime.now(
                ZoneInfo("Asia/Seoul")
            ).isoformat(timespec="seconds")
            write_json_state_file_atomic(
                RANGE_GUARD_STATE_PATH,
                state,
                ensure_ascii=False,
                indent=2,
                fsync=True,
            )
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
    """Persistent USA price-range monitor; KIS access is available only while AUTO ON.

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
            if is_observation_mode():
                time.sleep(5.0)
                continue

            state = _range_guard_get_state()
            with RANGE_GUARD_STATE_LOCK:
                active = bool(state.get("active", False))
                low = float(state.get("low") or 0)
                high = float(state.get("high") or 0)
                tickers = list(state.get("tickers") or [])
                pending_orders = dict(state.get("pending_orders") or {})
                retry_after = dict(state.get("retry_after") or {})

            if not active and not pending_orders:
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

                if not active:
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
                    f"🚨 [USA RANGE GUARD] {ticker} {trigger_side_text} — 전량 매도 실행\\n"
                    f"• 현재가: ${trigger_price:,.2f} | 범위: ${low:,.2f} 미만 / ${high:,.2f} 초과\\n"
                    f"• KIS 보유수량: {sell_qty:g}주 | AUTO ON에서만 계좌/매도 감시"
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
                        f"🟡 [USA RANGE GUARD] {ticker} 매도 주문 접수/상태 확인 대기\\n"
                        f"• 상태: {order_status} | 주문번호: {order_no or '확인 대기'}\\n"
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
                        f"❌ [USA RANGE GUARD] {ticker} 매도 주문 전송 실패\\n"
                        f"• 상태: {order_status} | 20초 후 조건을 다시 확인합니다."
                    )
                    log_to_file(
                        f"❌ [USA RANGE GUARD] order failed | {ticker} status={order_status}"
                    )

            time.sleep(5.0)

        except Exception as exc:
            log_to_file(
                f"❌ [USA RANGE GUARD] monitor error: "
                f"{type(exc).__name__}: {exc}\\n{traceback.format_exc()}"
            )
            time.sleep(5.0)


def manual_position_guard_thread():
    """Monitor /b-tracked positions only while AUTO ON authorizes KIS account access."""
    state = _manual_position_load_state()
    LIVE_CONFIG["_MANUAL_POSITION_STATE"] = state
    for tracked_ticker in (state.get("positions") or {}):
        MANUAL_PROTECTED_TICKERS.add(str(tracked_ticker).upper().strip())

    log_to_file(
        "🛡️ [MANUAL POSITION GUARD] 시작 "
        "| /b 전용 | AUTO ON에서만 KIS 잔고조회·손절/익절 주문 허용"
    )

    while True:
        try:
            if is_observation_mode():
                time.sleep(5.0)
                continue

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

            if not is_running:
                time.sleep(5)
                continue

            # AUTO OFF has no KIS account, position, quote-risk, or order interaction.
            # The market-direction/data workers remain active independently.
            if is_observation_mode():
                time.sleep(5)
                continue

            # 9.29.1: 당일 Equity 손실한도는 실제 자동매매 BUY 직전의
            # Risk Gate에서만 확인한다. 보유 평가액 변동을 15초마다 감시하지 않는다.
            # ★ 장마감 강제 청산이 진행 중이면 손절/잔고 조회를 완전히 멈춘다.
            if bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)):
                time.sleep(5)
                continue

            # No post-/auto on arming delay: emergency Hard Stop is checked immediately
            # on this normal risk-monitor cycle, subject to session/account/quote guards below.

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
                    if _auto_usa_session in ("DAY", "PREMARKET", "REGULAR", "AFTER", "GAP"):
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
                if usa_session not in ("DAY", "PREMARKET", "REGULAR", "AFTER", "GAP"):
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
                            save_daily_risk_state(reason="STOP_COOLDOWN")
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



def check_market_time():
    """Gate the legacy KOR session loop; scheduled close never liquidates holdings."""
    mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    now_kst = _as_kst_datetime()
    kst_str = now_kst.strftime("%H%M")

    if mode == "KOR":
        # Regular-session state only. KOR positions may carry overnight; actual
        # exits must come from confirmed strategy signals or independent risk guards.
        return "0900" <= kst_str < "1530"

    if mode == "USA":
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        usa_session = get_usa_session(now_kst)

        if usa_session == "REGULAR":
            # 정규장 종료 전환 구간에도 기존 포지션을 유지하며 BUY/SELL을 계속 허용한다.
            LIVE_CONFIG["USA_SESSION"] = usa_session
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
            return True

        if usa_session == "DAY":
            # DAY is a valid USA execution session. Do not flatten at its clock boundary;
            # positions may continue through PREMARKET/REGULAR/AFTER and into another NY date.
            LIVE_CONFIG["USA_SESSION"] = usa_session
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
            LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
            LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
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
                    auto_off_status_msg = (
                        "🟡 [AUTO OFF] KIS 계좌/거래 API 차단 상태\n"
                        "• 시장 시세·분봉 수집, 방향 분석, Telegram 알림과 워크시트 진단은 계속 수행합니다.\n"
                        "• 자동 잔고·체결/미체결 조회·자동주문·자동주문 취소는 /auto on 이후에만 수행합니다. 수동 주문 명령은 예외적으로 해당 주문 확인만 수행합니다."
                    )
                    log_to_all(COL_SUMM, auto_off_status_msg)
                    send_telegram_message(auto_off_status_msg)
                LIVE_CONFIG["_USA_REGULAR_CLOSE_STATS_DATE"] = regular_close_date

            # AFTER boundary itself does not liquidate; the fixed 05:50~06:00 KST
            # USA worksheet CLOSE supervisor handles tracked positions separately.

            # AFTER session supervision stays active in both AUTO states.
            # The following NY 20:00~21:00 gap is handled as maintenance-only.
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
            return True

        if usa_session == "GAP":
            # NY 20:00~21:00 handoff: retain the last real completed bars for monitoring only.
            LIVE_CONFIG["USA_SESSION"] = usa_session
            log_event_keepalive(
                "USA_AFTER_TO_DAY_GAP",
                f"👀 [USA SESSION GAP MONITOR] {_usa_session_time_range_label('GAP')} "
                "| 시장 감시 유지 / 신규 주문 중단 | "
                + _format_usa_gap_data_context()
            )
            return True

        # CLOSED는 분석/자동주문 모두 중지한다.
        LIVE_CONFIG["USA_SESSION"] = usa_session
        return False

    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
    return True

def resolve_session_mode():
    """Explicit KOR/USA selects one market; AUTO may run the dual-market workers."""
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

    # 11.26.14: DUAL AUTO routing applies only when CURRENT_MODE=AUTO.
    # Explicit KOR/USA selections return above and never fall through to AUTO.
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
    if last_ts > 0 and now_ts - last_ts < interval_sec:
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
                    "DAY": "USA 주간거래 (KST 10:00~17:00 DST / 11:00~18:00 ST)",
                    "GAP": "USA 세션 공백 (KST 09:00~10:00 DST / 10:00~11:00 ST, 주문 중단)",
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
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY
    global BALANCE_REFRESH_REQUESTED, STOP_LOSS_IN_PROGRESS, TODAY_CUMULATIVE_LOSS_PCT

    with STATE_LOCK:
        STOP_LOSS_IN_PROGRESS = True

    try:
        sell_qty = int(qty) if bal_mode == "KOR" else qty
        # execute_order is the single final AUTO gate for automatic KIS orders.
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
            order_result = get_current_order_result() or {}
            if (
                str(order_result.get("status") or "").upper() == "BLOCKED"
                and "AUTO_OFF" in str(order_result.get("reason") or "").upper()
            ):
                log_event_keepalive(
                    f"STOP_LOSS_AUTO_OFF_{bal_mode}_{ticker}",
                    f"🟡 [손절 신호 유지] [{bal_mode}] {ticker} | "
                    "손절 조건·호가·잔고 감시는 계속, AUTO OFF로 KIS 주문만 미전송",
                    interval_sec=60,
                )
                return False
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

# AUTO OFF blocks background KIS access, but explicit Telegram manual-order
# commands get a narrowly scoped, serialized exception for their own pre/post
# balance reads, order submit, and fill verification. The scope is thread-local
# and is always removed when the command handler returns or raises.
_HANDLE_TELEGRAM_COMMAND_WITHOUT_MANUAL_KIS_SCOPE = handle_telegram_command
_MANUAL_KIS_ORDER_COMMANDS = frozenset({
    "/b", "/bu", "/buy", "/sell", "/se", "/sw", "/switch", "/swich",
})


def handle_telegram_command(text, chat_id):
    command = str(text or "").strip().split(maxsplit=1)
    command = command[0].split("@", 1)[0].lower() if command else ""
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
    """Run KOR Decision Engine analysis continuously, 24 hours a day."""
    log_to_file(
        "🇰🇷 [KOR DECISION ENGINE] 실행 예약 시작 "
        "| 분석시간=24시간 (00:00~24:00 KST) "
        "| 데이터 이용 가능 시 매분 KOSPI200 선물·삼성전자·SK하이닉스·미국 ETF 분석 "
        "| 실제 주문은 /auto ON + KOR 10:30~15:20 KST + 거래소·리스크 게이트 통과 시에만 허용"
    )
    last_minute_key = ""
    while True:
        try:
            if not IS_ENGINE_RUNNING:
                time.sleep(5.0)
                continue

            now_kst = _as_kst_datetime()
            if not _market_regime_mode_selected("KOR"):
                last_minute_key = ""
                time.sleep(1.0)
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
                "KOR_DECISION_DATA_THREAD_ERROR",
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
    manual_state = _manual_position_get_state() or {}
    manual_tickers = {
        str(item).upper().strip()
        for item in ((manual_state.get("positions") or {}).keys())
    }
    protected_tickers = {
        str(item).upper().strip()
        for item in (MANUAL_PROTECTED_TICKERS or [])
    }
    if ticker in manual_tickers or ticker in protected_tickers:
        return False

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
    # Account adoption is read-only reconciliation and must continue in AUTO OFF.
    if not isinstance(state, dict) or bool(state.get("state_load_error")):
        return False

    positions = state.setdefault("positions", {"KOR": None, "USA": None})
    pending_orders = state.setdefault("pending_orders", {"KOR": None, "USA": None})
    if isinstance(positions.get("USA"), dict) or isinstance(pending_orders.get("USA"), dict):
        return False

    target_ticker = USA_LEV if direction == "BULLISH" else USA_INV
    opposite_ticker = USA_INV if direction == "BULLISH" else USA_LEV
    opposite_direction = "BEARISH" if opposite_ticker == USA_INV else "BULLISH"

    manual_state = _manual_position_get_state() or {}
    manual_tickers = {
        str(item).upper().strip()
        for item in ((manual_state.get("positions") or {}).keys())
    }
    protected_tickers = {
        str(item).upper().strip()
        for item in (MANUAL_PROTECTED_TICKERS or [])
    }
    if opposite_ticker in manual_tickers or opposite_ticker in protected_tickers:
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_OPPOSITE_MANUAL_BLOCK_{opposite_ticker}",
            f"🔐 [DECISION ENGINE] AUTO 반전 청산 보류 | {opposite_ticker}는 수동 보호 대상",
            interval_sec=120,
        )
        return False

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
        log_event_keepalive(
            f"MARKET_CLOSE_AUTO_OFF_{mode}",
            f"⏸️ [{mode} MARKET CLOSE] AUTO OFF — KIS 잔고·주문·취소 API 호출 생략",
            interval_sec=300,
        )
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
        if (
            mode == "USA"
            and outcome == "SOLD"
            and str(session.get("window_id") or "") == "USA_AFTER_CLOSE_2"
        ):
            usa_trade_date = now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d")
            session["usa_trade_date"] = usa_trade_date
            LIVE_CONFIG["_USA_AFTER_LIQUIDATION_DONE_DATE"] = usa_trade_date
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
        close_title = (
            "USA AFTER CLOSE 2"
            if close_window.get("window_id") == "USA_AFTER_CLOSE_2"
            else f"{mode} MARKET CLOSE"
        )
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
        start_label = (
            "AFTER 종료 전 청산 전용2 시작"
            if close_window.get("window_id") == "USA_AFTER_CLOSE_2"
            else "워크시트 CLOSE 도달"
        )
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
            log_event_keepalive(
                f"MARKET_CLOSE_AUTO_OFF_MONITOR_{mode}_{ticker}",
                f"⏸️ [{mode} MARKET CLOSE] AUTO OFF — KIS 주문·취소·대조 중단",
                interval_sec=300,
            )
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
            log_event_keepalive(
                f"MARKET_CLOSE_AUTO_OFF_{mode}_{ticker}",
                f"🟡 [{mode} MARKET CLOSE] {ticker} 청산 조건·잔고 확인 완료 — "
                "AUTO OFF로 KIS 주문만 차단, 세션/보유 감시는 계속",
                interval_sec=60,
            )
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
    """Monitor strategy exits plus KOR/USA worksheet CLOSE+10 liquidation."""
    log_to_file(
        "📊 [DECISION ENGINE] 보유 포지션 추세·위험 청산 감시 시작 "
        "| USA 05:50~06:00 KST + AFTER 청산2 09:50~10:00(ST)/08:50~09:00(DST) "
        "| KOR 워크시트 CLOSE+10분 청산"
    )
    while True:
        try:
            if IS_ENGINE_RUNNING:
                now_kst = _as_kst_datetime()
                # CLOSE liquidation gets priority over independent strategy/risk SELLs.
                _market_close_liquidation_tick("KOR", now_kst)
                _market_close_liquidation_tick("USA", now_kst)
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
    mode = str(mode or "").upper().strip()
    pending = (state.get("pending_orders") or {}).get(mode)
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
    before_qty = int(pending.get("before_qty", 0) or 0)
    after_qty = _decision_engine_holding_qty(mode, holdings, ticker)
    side = str(pending.get("side") or "").upper()
    changed = (
        (side == "BUY" and after_qty > before_qty)
        or (side == "SELL" and after_qty < before_qty)
    )
    if not changed:
        age = max(0.0, time.time() - float(pending.get("created_at", time.time()) or time.time()))
        stale_note = (
            " | 장기 미확인 — KIS 주문내역 수동 대조 필요; 상태 자동삭제·재주문 안 함"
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
    elif side == "SELL":
        if after_qty <= 0:
            state["positions"][mode] = None
        elif isinstance(position, dict):
            position["qty"] = after_qty
            position["exit_requested"] = True
            state["positions"][mode] = position
            log_event_keepalive(
                f"DECISION_ENGINE_PARTIAL_EXIT_{mode}_{ticker}",
                f"🟠 [추세 청산 부분체결] [{mode}] {ticker} 잔여 {after_qty:,}주 — "
                "다음 Decision Engine 주기에서 잔여수량 재확인",
                interval_sec=20,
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
from adaptive_weight_runtime import install_adaptive_weight_runtime as _install_adaptive_weight_runtime
globals().update(_install_adaptive_weight_runtime(globals()))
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
    except Exception as _startup_setting_error:
        log_to_file(
            f"⚠️ [STARTUP SETTING] Google Sheet 동기화 실패 — 코드 기본값/기존값 유지: "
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
    # single-market. USA restores the SOXX HH/HL or LH/LL structure before
    # fresh candles arrive; the notice is informational and never submits an order.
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
        f"🧭 [MAIN SIGNAL SOURCE] {DECISION_ENGINE_TREND} (READ-ONLY DIAGNOSTIC) | "
        "AUTO DIRECTION/ENTRY: KOR KOSPI200 futures+Samsung+SK hynix+US ETF context / "
        "USA SOXL Vertex Detection V2 (USA-cycle accumulated confirmed pivots; compare the latest two highs and lows); six ETF score is reference-only. "
        "KOR and USA analysis run concurrently; USA analysis runs 24 hours. "
        "Both evaluated on fresh minute data; 2 opposite samples confirm reversal. "
        "Decision Engine trend reversal is the strategy exit; KOR 15:15 KST EOD only; USA positions may carry overnight."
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
    t_manual_guard = threading.Thread(target=manual_position_guard_thread, name="ManualPositionGuard", daemon=True)
    t_range_guard = threading.Thread(target=range_guard_thread, name="USARangeGuard", daemon=True)
    t_tele.start()
    for _startup_mode in sorted(_startup_direction_markets):
        _market_regime_startup_direction_notice(
            _startup_mode, None, now_kst=_as_kst_datetime()
        )
    t_kor_decision.start()
    t_stop.start()
    t_decision_exit.start()
    t_usa_regime.start()
    if USA_ADAPTIVE_WEIGHTS_ENABLED:
        t_adaptive_weights = threading.Thread(
            target=usa_adaptive_weight_thread,
            name="USAAdaptiveWeightAI",
            daemon=True,
        )
        t_adaptive_weights.start()
    else:
        log_to_file(
            "⏸️ [USA ADAPTIVE WEIGHTS] Gemini 자동 문의 중단 "
            "| 분석 모듈과 API 코드는 보존"
        )
    t_manual_guard.start()
    t_range_guard.start()

    _system_start_msg = (
        f"🚀 [SYSTEM] SnowBall Engine 시작 | VERSION={VERSION} "
        "| USA 23시간 세션: DAY 11:00~18:00(ST)/10:00~17:00(DST), PRE/REG/AFTER "
        "| USA 청산1 05:50~06:00 / 청산2 09:50~10:00(ST)·08:50~09:00(DST) "
        "| AFTER 06:00~09:50(ST)/05:00~08:50(DST) / GAP 10:00~11:00(ST)·09:00~10:00(DST) "
        "| KOR 10:30~15:20 | 시장 분석·모니터링은 24시간 유지"
    )
    log_to_file(_system_start_msg)
    _system_start_sheet_row = f"🚀 [SYSTEM] Starting SnowBall Engine Control System ({VERSION})..."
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

            # Reset USA daily counters only after AFTER has ended (NY 20:00)
            # and the second close-only interval immediately before GAP was
            # verified flat. The first 05:50~06:00 liquidation alone is not enough.
            now_kst_us = now_kr
            kst_hm = now_kst_us.strftime("%H%M")
            _usa_after_end_hm = "0900" if bool(now_ny.dst()) else "1000"
            after_liquidation_done_date = str(
                LIVE_CONFIG.get("_USA_AFTER_LIQUIDATION_DONE_DATE") or ""
            )
            _restore_liquidation_checked_date = str(
                LIVE_CONFIG.get("_USA_AFTER_LIQUIDATION_RESTORE_CHECKED_DATE") or ""
            )
            if (
                not after_liquidation_done_date
                and kst_hm >= _usa_after_end_hm
                and _restore_liquidation_checked_date != now_ny.strftime("%Y%m%d")
            ):
                LIVE_CONFIG["_USA_AFTER_LIQUIDATION_RESTORE_CHECKED_DATE"] = now_ny.strftime("%Y%m%d")
                try:
                    _close_state = _decision_engine_trade_state_load() or {}
                    _usa_close_state = (
                        (_close_state.get("market_close") or {}).get("USA") or {}
                    )
                    if (
                        bool(_usa_close_state.get("completed"))
                        and str(_usa_close_state.get("outcome") or "").upper() == "SOLD"
                        and str(_usa_close_state.get("window_id") or "") == "USA_AFTER_CLOSE_2"
                    ):
                        after_liquidation_done_date = str(
                            _usa_close_state.get("usa_trade_date") or ""
                        )
                        if not after_liquidation_done_date:
                            _close_key = str(_usa_close_state.get("session_key") or "")
                            after_liquidation_done_date = _close_key.rsplit(":", 1)[-1][:8]
                        LIVE_CONFIG["_USA_AFTER_LIQUIDATION_DONE_DATE"] = after_liquidation_done_date
                except Exception:
                    after_liquidation_done_date = ""
            usa_is_open_day, _usa_open_reason = is_trading_day(mode="USA")
            if (
                kst_hm >= _usa_after_end_hm
                and after_liquidation_done_date == now_ny.strftime("%Y%m%d")
                and usa_is_open_day
                and not us_reset_done_today
            ):
                log_to_all(
                    COL_SUMM,
                    f"🇺🇸 [SYSTEM] 미국 AFTER 종료({_usa_after_end_hm[:2]}:{_usa_after_end_hm[2:]} KST) "
                    "및 AFTER 청산전용2 전량 청산 확인 후 일일 변수 초기화 "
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
  