# -*- coding: utf-8 -*-
"""SnowBall unified KOR/USA runtime entry point.

The Decision Engine is the single automatic market-direction authority.
Market data, broker execution, position exits, and Telegram command handlers
are installed from focused runtime modules.
"""
# Version: 12.12.12
# 12.12.12: Add STR V1 steady-trend entry and failed-rebound reversal as a shadow-only USA observer.
# 12.12.11: Apply the shared Vertex Detection V3 split engines to KOR KODEX 200 1m bars as well as USA SOXL.
# 12.12.08: Remove retired Vertex V1/V2 analyzers; keep the V3 split-engine route as the only active USA Vertex strategy.
# 12.12.02: Align USA startup direction notices with V3 inverse-high/standard-low rules.
# 12.12.01: Replace V3 five-close bearish logic with confirmed lower standard-pivot-low comparison.
# 12.11.29: Keep AUTO OFF market-close supervision silent while preserving all KIS API and order guards.
# 12.11.28: Show green/red/white traffic lights for each completed SOXL 1m close-to-close move.
# 12.11.27: Discard pre-restart SOXL 1m candles and rebuild Vertex direction only from fresh completed bars.
# 12.11.26: Fix Vertex V3 trigger_type initialization, enforce five-close bearish confirmation only, and log the latest seven completed SOXL 1m bars.
# 12.11.24: Fix USA Vertex runtime startup indentation error; preserve existing trade-adoption flow.
# 12.11.23: Add standard-pivot five-decline BEARISH confirmation and restart-time five-decline bearish bootstrap; keep rapid-move signals first.
# 12.11.21: Restore the agreed SOXL rapid-move thresholds to 1m ±1.00%, 2m ±1.25%, and 3m ±1.50%.
# 12.12.09: Keep only SOXL 1m Vertex Detection V3 pivots as the automatic market-direction strategy.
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
# 12.12.10: Only USA SOXL Vertex Detection V3 publishes automatic market direction.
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
VERSION = "12.12.12"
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

# Only automatic direction/trade algorithm: shared Vertex Detection V3.
# KOR reference: KODEX 200 (069500); USA reference: SOXL. Common order and risk gates remain.
ACTIVE_DIRECTION_ALGORITHM = "VERTEX_DETECTION_V3"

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
OBSERVATION_TRADE_JOURNAL_PATH = os.path.join(SYS_DIR, "observation_trade_journal.json")
# Legacy path retained only to migrate a pre-existing verified holding once.
USA_SOXX_ORB_STATE_PATH = os.path.join(SYS_DIR, "usa_soxx_orb_state.json")
# Historical filename retained so existing Decision Engine positions/pending orders are restored safely.
DECISION_ENGINE_TRADE_STATE_PATH = os.path.join(SYS_DIR, "fast_stochastic_trade_state.json")
MARKET_REGIME_STATE_PATH = os.path.join(SYS_DIR, "market_regime_state.json")
MARKET_REGIME_STATE = None
MARKET_REGIME_STATE_LOCK = threading.RLock()
SYMBOL_MARKET_DB_DIR = os.path.join(SYS_DIR, "symbol_market_db")
USA_SOXX_ORB_STATE_LOCK = threading.RLock()
# Keep the historical filename so existing KOR strategy-owned positions can still be migrated safely.
KOR_DECISION_CONTEXT_STATE_PATH = os.path.join(SYS_DIR, "kor_vwap_strategy_state.json")
KOR_DECISION_CONTEXT_STATE = None
KOR_DECISION_CONTEXT_STATE_LOCK = threading.RLock()
# Prevent the AUTO KOR worker and explicit /mode kor path from processing the same KOR state concurrently.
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

# 손절 후 기본 쿨다운 (초)
STOP_LOSS_COOLDOWN_SEC = 30


# ==============================================================================
# 3. Global State
# ==============================================================================
CURRENT_MODE = "KOR"          # "KOR" | "USA" | "NONE"
CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV

# 10.01.14: 런타임 상태값은 위 전역 설정 블록에서 초기화한다.

# Manual/position quote cache: SOXS quote requests are throttled for order display and account reconciliation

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
    "EXIT_CONTROL_ACTIVE": False,
    "VERTEX_REVERSAL_PERCENT": 0.3,
    "USA_VERTEX_BULLISH_ENABLED": True,
    "USA_VERTEX_BEARISH_ENABLED": True,
    "HARD_STOP_PERCENT": 1.5,
    "HARD_STOP_PERCENT_USA": 3.00,
    "MAX_DAILY_TRADES": 6,
    "MAX_CONSECUTIVE_LOSS": 5,
    "RESERVE_CASH": 0.0,
    "RESERVE_CASH_USD": 10.0,
    "PROFIT_PCT": 0.0,
    "MANUAL_TRADING_ENABLED": False,
    "DUAL_MARKET_MONITOR_ENABLED": True,
    "DECISION_ENGINE_KOR_ALLOC_PCT": 95.0,
    "DECISION_ENGINE_USA_ALLOC_PCT": 50.0,
    "STOP_LOSS_COOLDOWN_SEC": 180,
    "REGULAR_TRADING_HOURS_OPEN_KOR": '1030',
    "REGULAR_TRADING_HOURS_CLOSE_KOR": '1520',
    "REGULAR_TRADING_HOURS_OPEN_USA": '1100',
    "REGULAR_TRADING_HOURS_CLOSE_USA": '550',
    "MAX_DAILY_LOSS_PERCENT": 1.5,
    "DAILY_EQUITY_BASELINE": {},
    "DAILY_EQUITY_CURRENT": {},
    "DAILY_EQUITY_LOSS_PCT": {},
    "DAILY_EQUITY_SESSION": {},
    "DAILY_EQUITY_BASELINE_TS": {},
    "DAILY_EQUITY_SAMPLE_INTERVAL_SEC": 30,
    "ORDER_FILL_VERIFY_TIMEOUT_SEC": 2.5,
    "ORDER_SELL_VERIFY_TIMEOUT_SEC": 6.0,
    "ORDER_FILL_VERIFY_INTERVAL_SEC": 0.8,
    "ORDER_SWITCH_SELL_WAIT_SEC": 30.0,
    "ORDER_VERIFY_PREFETCH_MAX_AGE_SEC": 15,
    "LAST_ORDER_RESULT": None,
    "CURRENT_POSITION": 'NEUTRAL',
    "CURRENT_MODE": 'KOR',
    "MANUAL_MODE_OVERRIDE": '',
    "SESSION_OPEN_RESET_KEY": '',
    "SESSION_CLOSE_RESET_KEY": '',
    "_ENGINE_RESET_DATE": {},
    "CURRENT_RESOLVED_MARKET_TYPE": 'VERTEX_DETECTION_V3',
    "RESOLVED_ENGINE": 'VERTEX_DETECTION_V3',
    "INTEGRATED_MARGIN": True,
    "EXCHANGE_RATE": 1450.0,
    "EVENT_KEEPALIVE_LOG_INTERVAL_SEC": 300,
    "OBSERVATION_MODE": OBSERVATION_MODE,
    "PREFLIGHT_ENABLED": True,
    "RISK_GATE_ENABLED": True,
    "TRADE_INTENT_TRACE": True,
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
        "[VERTEX DETECTION V3]" in str(msg)
        and "[DIRECTION]" in str(msg)
    )
    _telegram_market_timing = (
        "[매매 타이밍]" in str(msg)
        and "[DIRECTION]" in str(msg)
        and "[VERTEX DETECTION V3]" in str(msg)
    )
    _telegram_startup_direction = (
        "[STARTUP DIRECTION]" in str(msg)
        and _telegram_decision_status
    )
    # Standard confirmed strategy events are the one platform-owned trade message
    # format shared by every algorithm and are distinct from generic market chatter.
    _telegram_strategy_trade_signal = _is_telegram_strategy_trade_signal(msg)
    _telegram_usa_startup_restore = bool(
        "[USA] [VERTEX DETECTION V3] [STARTUP DIRECTION] 마지막 공식 방향 복원" in str(msg)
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
                final_direction=_confirmed_v3_direction(_telegram_market),
                usa_last_direction="",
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
    """Return an automatic target only for the single active USA Vertex V3 engine."""
    mode = str(mode or "").upper().strip()
    direction = str(direction or "").upper().strip()
    if mode != "USA":
        return ""
    return USA_LEV if direction == "BULLISH" else USA_INV if direction == "BEARISH" else ""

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


def update_trading_status(state=None, ticker=None, side=None, attempt=None, filled_qty=None, force=False, mode=None):
    """상태 변경은 즉시 기록하고, 동일 상태의 반복 로그는 30초 간격으로 제한."""
    global LAST_TRADING_STATUS_LOG_TS, LAST_TRADING_STATUS_LOG_SIGNATURE
    try:
        def _v3_direction_for_display(target_mode):
            reader = globals().get("_confirmed_v3_direction")
            if not callable(reader):
                return "WAIT"
            try:
                return str(reader(target_mode) or "WAIT").upper().strip()
            except Exception:
                return "WAIT"

        mode = str(mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "NONE").upper()
        ticker_text = str(ticker or "").upper().strip()
        # During dual-market execution, the main global direction belongs to USA.
        # For the four traded ETFs, derive the displayed target direction from the
        # actual market-specific instrument so a KOR order cannot display USA's state.
        direction = _v3_direction_for_display(mode)
        if direction not in ("BULLISH", "BEARISH"):
            direction = "WAIT"

        # Keep the confirmed structural direction visible even while entry is
        # WAIT. The trade permission and ETF target are separate fields.
        direction_wait = False
        direction_status = ""
        if ticker is None:
            direction = _v3_direction_for_display(mode)
            direction_wait = direction not in {"BULLISH", "BEARISH"}
            direction_status = "V3_CONFIRMED" if not direction_wait else ("DISABLED" if mode == "KOR" else "WAIT")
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
    mode = str(LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "").upper().strip()
    direction = _confirmed_v3_direction(mode)
    return {
        "direction": direction,
        "direction_source": "VERTEX_DETECTION_V3" if mode in {"KOR", "USA"} and direction in {"BULLISH", "BEARISH"} else "NONE",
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



    suffix = " | market=" + (target_mode or "ALL")
    log_to_all(
        COL_SUMM,
        "🔄 [SYSTEM] 일일 매매 누적 데이터·위험관리 상태 초기화"
        + suffix
    )
    save_daily_risk_state(mode=target_mode or None, reason="DAILY_RESET")
    return True

def arm_reentry_wait(mode: str, blocked_direction: str, ticker: str = "", reason: str = "SELL"):
    """전량 매도 후 동일 방향 자동 재진입을 잠근다."""
    mode = str(mode or "").upper().strip()
    direction = _normalize_direction_value(blocked_direction)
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
    """Reset common market/session bookkeeping without resetting V3 pivot history."""
    mode = str(mode or "KOR").upper().strip()
    if mode not in ("KOR", "USA"):
        return
    session_date = _session_date(mode)
    LIVE_CONFIG["_ENGINE_RESET_DATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_ENGINE_RESET_DATE"), mode, session_date
    )
    _clear_directional_display_memory(mode)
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
    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
    LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
    LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
    LIVE_CONFIG["_ENGINE_SESSION"] = f"{mode}:{session_date}"
    REENTRY_WAIT_STATE[mode] = {
        "active": False, "blocked_direction": "", "ticker": "", "reason": ""
    }
    try:
        save_engine_state(preserve_last_direction=False)
    except Exception:
        pass
    log_to_all(COL_SUMM, f"🔄 [SESSION] {mode} 세션/위험관리 상태 초기화 ({reason}) | {session_date}")


_MARKET_RUNTIME_SHARED_KEYS = (
    "CURRENT_MODE",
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
    """Reset shared session/re-entry state; leave V3's confirmed pivot history intact."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return
    current_mode = str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper()
    snapshot = LIVE_CONFIG.get("CURRENT_MODE")
    try:
        LIVE_CONFIG["CURRENT_MODE"] = mode
        reset_engine_session(mode, reason)
        REENTRY_WAIT_STATE[mode] = {
            "active": False, "blocked_direction": "", "ticker": "", "reason": ""
        }
        notices = LIVE_CONFIG.get("_LAST_BUY_SIGNAL_NOTICE") or {}
        notices = dict(notices) if isinstance(notices, dict) else {}
        for key in list(notices):
            if str(key).startswith(f"{mode}:"):
                notices.pop(key, None)
        LIVE_CONFIG["_LAST_BUY_SIGNAL_NOTICE"] = notices
        if mode == "USA":
            state = _market_regime_state_load()
            if isinstance(state, dict):
                notifications = state.setdefault("notifications", {})
                notifications.pop("USA", None)
                _market_regime_state_save()
    finally:
        if current_mode != mode:
            LIVE_CONFIG["CURRENT_MODE"] = snapshot
    log_to_file(f"🔄 [RESET {mode}] {reason} → 공통 세션/위험관리 상태 초기화")
    if notify:
        send_telegram_message(
            f"🔄 /reset {mode.lower()} 완료\n\n"
            f"• {mode} 공통 세션/재진입 상태: 초기화\n"
            "• Vertex Detection V3 마지막 확정 피봇 상태: 유지\n"
            "• 계좌·미체결·손절·일일 위험관리: 유지"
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

        # 12.12.04: Independently enable/disable the USA BULLISH and BEARISH engines.
        for _vertex_engine_key in (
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




def _is_telegram_usa_vertex_notice(message):
    """Allow only strict observer-only Vertex Detection V3 notices."""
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
            r"(?m)^\s*•\s*알고리즘\s*:\s*VERTEX_DETECTION_V3\s*$",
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
            r"🕹️ \[(?:KOR|USA)\] \[TRADE COMMAND\] /(?:(?:auto|at)\s+(?:on|off)|(?:buy|b|bu|sell|se|switch|sw)\s+\S+(?:\s+\S+)*)",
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
    sheet_trend_direction = _confirmed_v3_direction(_sheet_event_market_code)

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
        # Both markets use their own persisted Vertex V3 direction.
        _state_loader = globals().get("_market_regime_state_load")
        _saved_state = _state_loader() if callable(_state_loader) else {}
        _markets = _saved_state.get("markets") if isinstance(_saved_state, dict) else {}
        _market_state = (
            _markets.get(_sheet_event_market_code)
            if isinstance(_markets, dict) else {}
        )
        _market_direction = str(
            (_market_state or {}).get("last_confirmed_direction") or ""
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

    # DIRECTION_ALGORITHM classifies platform events or the single active algorithm.
    def _sheet_direction_algorithm_for_message(message):
        text = str(message or "")
        upper = text.upper()
        operational_match = re.search(r"\[(BOOT|SYSTEM|SESSION|MODE)\]", text, flags=re.IGNORECASE)
        if operational_match:
            tag = operational_match.group(1).upper()
            return {"BOOT": "SYSTEM", "SYSTEM": "SYSTEM", "SESSION": "SESSION", "MODE": "MODE_CONTROL"}.get(tag, "SYSTEM")
        if is_ai_api_error_row:
            return "AI_API"
        if is_telegram_trade_command_row:
            return "TELEGRAM_COMMAND"
        if is_order_request_row or is_buy_attempt_row or is_confirmed_fill_row or is_order_status_row:
            return "ORDER_EXECUTION"
        if "VERTEX DETECTION V3" in upper or "VERTEX_DETECTION_V3" in upper:
            return "VERTEX_DETECTION_V3"
        if is_buy_signal_row or is_trade_signal_row or is_direction_row or is_start_direction_row or is_final_direction_row or is_market_timing_row:
            return "VERTEX_DETECTION_V3" if _sheet_event_market_code in ("KOR", "USA") else "MANUAL_OR_SYSTEM"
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
    state_map = {} or {}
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
    engine = "VERTEX_DETECTION_V3" if mode in {"KOR", "USA"} else "NONE"
    LIVE_CONFIG["RESOLVED_ENGINE"] = engine
    LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = engine
    return engine



# ==============================================================================
# Trade intent is execution metadata only; it does not generate market direction.
# KAIROS AUTO와 유사한 방식으로 1분봉의 Swing High/Low를 이용해
# 수평 지지/저항 + 대각 추세선 후보를 자동 탐색한다.
# ※ KAIROS 내부 알고리즘을 복제한 것이 아니라, 실시간 자동매매용으로 단순화한 구현.
# ==============================================================================
def build_trade_intent(mode, ticker, side, qty, price, signal="WAIT", confidence=0,
                       source="MANUAL", reason="", is_manual=False,
                       is_market_close=False, risk_gate=None):
    """Build execution metadata; direction is read-only Vertex V3 context, never calculated here."""
    mode = str(mode or "").upper().strip()
    source_direction = _confirmed_v3_direction(mode)
    requested_signal = _normalize_direction_value(signal)
    return {
        "mode": mode,
        "ticker": str(ticker or "").upper().strip(),
        "side": str(side or "").upper().strip(),
        "qty": float(qty or 0),
        "price": float(price or 0),
        "signal": requested_signal,
        "confidence": float(confidence or 0),
        "source": str(source or "MANUAL").upper().strip(),
        "reason": str(reason or "")[:240],
        "is_manual": bool(is_manual),
        "is_market_close": bool(is_market_close),
        "direction_source": "VERTEX_DETECTION_V3" if mode in {"KOR", "USA"} and source_direction in {"BULLISH", "BEARISH"} else "NONE",
        "market_direction": source_direction,
        "risk_gate": dict(risk_gate or {}),
        "created_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
    }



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
                    return ok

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
def _normalize_direction_value(value):
    """Normalize a caller-provided direction label; it does not calculate signals."""
    value = str(value or "").strip().upper()
    if value in ("BULLISH", "BULL", "상승", "매수"):
        return "BULLISH"
    if value in ("BEARISH", "BEAR", "하락", "매도"):
        return "BEARISH"
    return "WAIT"





def _confirmed_v3_direction(mode):
    """Return the persisted V3 direction for either KOR or USA."""
    mode = str(mode or "").upper().strip()
    if mode not in {"KOR", "USA"}:
        return "WAIT"
    loader = globals().get("_market_regime_state_load")
    if not callable(loader):
        return "WAIT"
    try:
        state = loader()
    except Exception:
        return "WAIT"
    markets = state.get("markets") if isinstance(state, dict) else None
    market = markets.get(mode) if isinstance(markets, dict) else None
    if not isinstance(market, dict):
        return "WAIT"
    if str(market.get("last_confirmed_direction_source") or "").upper() != "VERTEX_DETECTION_V3":
        return "WAIT"
    direction = str(market.get("last_confirmed_direction") or "").upper().strip()
    return direction if direction in {"BULLISH", "BEARISH"} else "WAIT"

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
        # CURRENT_RESOLVED_MARKET_TYPE identifies the active automatic engine,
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
                LIVE_CONFIG["PENDING_SIGNAL"] = None
                LIVE_CONFIG["PENDING_COUNT"] = 0
                LIVE_CONFIG["PENDING_BAR_KEY"] = None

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
                LIVE_CONFIG["PENDING_SIGNAL"] = None
                LIVE_CONFIG["PENDING_COUNT"] = 0
                LIVE_CONFIG["PENDING_BAR_KEY"] = None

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

                # Preserve session transition state for status notices only.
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

                    # Preserve the session key for premarket-to-regular V3 status reporting.
                    LIVE_CONFIG["LAST_USA_SESSION"] = usa_session

                    # 10.09.01: PREMARKET→REGULAR 전환 시 현재 Quant 방향/매매 모드를 한 번 보고한다.
                    # 상태 보고 전용이며, 중복 주문이나 신규 신호를 만들지 않는다.
                    if usa_session == "REGULAR" and prev_usa_session == "PREMARKET":
                        current_direction = _confirmed_v3_direction("USA")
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
# Legacy KOR position-state reader retained only for safe migration/reconciliation.
# No KOR market-direction or strategy collector is active.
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

def position_exit_monitor_thread():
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
                                95.0),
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
# Automatic direction/entry algorithm: shared Vertex Detection V3 for KOR and USA.
# KOR uses KODEX 200 (069500); USA uses SOXL. Legacy score/indicator direction paths
# are retired. Common KIS execution, account reconciliation, AUTO/session and risk controls remain.
# ==============================================================================
from market_regime_runtime import install_market_regime_runtime as _install_market_regime_runtime
globals().update(_install_market_regime_runtime(globals()))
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
    # single-market. USA restores the last SOXL Vertex Detection V3 direction
    # for status display; fresh direction is confirmed from completed 1m pivots.
    # The notice is informational and never submits an order.
    _startup_direction_markets = {
        mode for mode in ("KOR", "USA") if _market_regime_mode_selected(mode)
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
        f"🧭 [MAIN SIGNAL SOURCE] {ACTIVE_DIRECTION_ALGORITHM} | "
        "KOR KODEX 200 (069500) / USA SOXL completed 1m bars only "
        "| BULLISH=confirmed rising inverse-pivot highs / BEARISH=confirmed falling standard-pivot lows "
        "| independent V3 side engines + strict alternation coordinator in both markets "
        "| KOR orders=069500/114800; USA orders=SOXL/SOXS "
        "| AUTO/session/order/account/stop-loss/daily-risk safeguards remain enabled"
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
    t_stop = threading.Thread(target=stop_loss_thread, name="StopLossThread", daemon=True)
    t_tele = threading.Thread(target=telegram_command_thread, name="TelegramThread", daemon=True)
    t_decision_exit = threading.Thread(target=position_exit_monitor_thread, name="PositionExitMonitor", daemon=True)
    t_kor_regime = threading.Thread(target=kor_market_regime_thread, name="KORVertexV3", daemon=True)
    t_usa_regime = threading.Thread(target=usa_market_regime_thread, name="USAMarketRegime", daemon=True)
    t_manual_guard = threading.Thread(target=manual_position_guard_thread, name="ManualPositionGuard", daemon=True)
    t_tele.start()
    for _startup_mode in sorted(_startup_direction_markets):
        _market_regime_startup_direction_notice(
            _startup_mode, None, now_kst=_as_kst_datetime()
        )
    t_stop.start()
    t_decision_exit.start()
    t_kor_regime.start()
    t_usa_regime.start()
    log_to_file("🧹 [LEGACY ALGORITHMS] KOR/USA 공통 Vertex Detection V3 단일 방향 알고리즘 | 과거 KOR 점수·6ETF·EMA/BOS·별도 급변 방향 알고리즘 비활성/제거")
    t_manual_guard.start()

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
  