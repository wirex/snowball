# -*- coding: utf-8 -*-
"""
server.py - KOR / USA Unified Trading System
Full Telegram Bot + Emoji Logs + Google Sheets (SETTING / TRADING)
중복 log print 문 수정
"""

VERSION = "09.17.08-MARKET_CLOSE_ONCE_GSHEET_PROTECT"

# ==============================================================================
# 1. Imports
# ==============================================================================
import os
import math
import sys
import time
import json
import re
import sqlite3
import socket
import threading
import traceback
from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import pytz
import gspread
from google.oauth2.service_account import Credentials

# 표준 출력 라인 버퍼링
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)

print("\n\n\n\n\n")
print(f"🚀 [SYSTEM] Starting WaveEngine Control System ({VERSION})...\n")


# ==============================================================================
# 2. Paths & Constants
# ==============================================================================
SYS_DIR = "/Users/wirex/src/trading"
CONFIG_PATH = os.path.join(SYS_DIR, "config.json")
STATE_PATH = os.path.join(SYS_DIR, "trading_state.json")
FAST_PATH = os.path.join(SYS_DIR, "fast_switch.json")
STATE_TTL_SEC = 600  # unused: 세션(같은 날·같은 시장) 기준으로 복원
LOG_FILE = os.path.join(SYS_DIR, "server.log")
SERVICE_ACCOUNT = os.path.join(SYS_DIR, "service_account.json")
DB_PATH = os.path.join(SYS_DIR, "trading_history.db")
BUFFER_FILE = "usa_buffer.json"

# 관망 모드 (실제 주문 차단, 신호만 텔레그램 알림)
OBSERVATION_MODE = True

# 매매 타겟 종목
KOR_LEV, KOR_INV = "069500", "114800"
USA_LEV, USA_INV = "SOXL", "SOXS"

# 컬럼 인덱스 (구글 시트)
COL_DECI, COL_SUMM = 15, 16

# KIS API 호출 간격 (초)
KIS_MIN_REQUEST_INTERVAL = 0.5

# 손절 후 기본 쿨다운 (초)
STOP_LOSS_COOLDOWN_SEC = 30


# ==============================================================================
# 3. Global State
# ==============================================================================
CURRENT_MODE = "KOR"          # "KOR" | "USA" | "WAIT"
CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV

# USA RSI2 pair-data cache: SOXS API 조회를 매 루프마다 하지 않도록 30초 캐시
USA_RSI2_PAIR_DF = None
USA_RSI2_PAIR_TS = 0.0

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
trading_shutdown_flag = True

# 손절 / 쿨다운
STOP_LOSS_IN_PROGRESS = False
STOP_LOSS_COOLDOWN_UNTIL = 0.0
STOP_LOSS_COOLDOWN_DICT = {}

# 수동 매수 보호 종목
MANUAL_PROTECTED_TICKERS = set()

# 기타
LAST_SHEET_LOAD_TIME = 0.0
LAST_ORDER_TIMESTAMP = 0.0
BALANCE_REFRESH_REQUESTED = True
KIS_LAST_REQUEST_TIME = 0.0
KIS_REQUEST_COUNT = 0
KIS_LAST_REQUEST_TS = 0.0

# 락
KIS_API_LOCK = threading.Lock()
ORDER_LOCK = threading.Lock()
STATE_LOCK = threading.Lock()
MARKET_CLOSE_LOCK = threading.Lock()

# 미국 분봉 버퍼
USA_PRICE_BUFFER = {}
MAX_BUFFER_LEN = 60

# 라이브 설정 (구글 시트에서 동기화)
LIVE_CONFIG = {
    "HARD_STOP_PERCENT": 0.40,          # 국장 하드스탑 (%)
    "HARD_STOP_PERCENT_USA": 1.00,      # 미장 하드스탑 (%)
    "SOFT_STOP_PERCENT": 0.20,          # 국장 소프트스탑 (%)
    "SOFT_STOP_PERCENT_USA": 0.50,      # 미장 소프트스탑 (%)
    "SOFT_STOP_HOLD_SEC": 180,          # 소프트 유예 초
    "MAX_DAILY_TRADES": 100,
    "RESERVE_CASH": 0.0,
    "RESERVE_CASH_USD": 10.0,
    "MAX_CONSECUTIVE_LOSS": 3,
    "STOP_LOSS_COOLDOWN_SEC": 180,
    "MAX_DAILY_LOSS_PERCENT": 1.5,
    "DECISION": "",
    "SUMMARY": "",
    "CURRENT_POSITION": "NEUTRAL",
    "CURRENT_MODE": "KOR",
    "MARKET_TYPE": "AUTO",
    "ENGINE_TYPE": "KAMA_ADX",          # KOR 기본 엔진
    "USA_ENGINE_TYPE": "RSI2",           # ★ USA 전용 엔진: RSI(2) 평균회귀
    "USA_RSI2_LENGTH": 2,
    "USA_RSI2_OVERSOLD": 20.0,
    "USA_RSI2_OVERBOUGHT": 80.0,
    "USA_RSI2_EXIT": 45.0,
    "USA_RSI2_ATR_LENGTH": 10,
    "USA_RSI2_STOP_ATR": 2.0,
    "USA_RSI2_MAX_HOLD_MIN": 30,
    "USA_RSI2_CONFIRM": 2,              # ★ USA RSI2: 반대방향 전환은 서로 다른 완료 5분봉 2개 확인
    "USA_RSI2_BLOCK_HELD_SIDE_BOUNCE": True,  # ★ 보유방향 반대쪽 단순 RSI 반등/하락은 즉시 뒤집지 않음
    "USA_RSI2_PAIR_REFRESH_SEC": 30,
    "SUPER_TREND_PERIOD": 10,
    # ★ KAMA + ADX 주 엔진
    # KOR 실데이터 검증값: KAMA15 + ADX14/20
    "KAMA_PERIOD": 15,
    "KAMA_FAST": 2,
    "KAMA_SLOW": 30,
    "ADX_PERIOD": 14,
    "ADX_THRESHOLD": 20.0,
    # USA 실데이터(2026-08-27~2026-09-15) 기반 현재 적용값
    # KAMA20 + ADX14 / threshold 22
    "KAMA_PERIOD_USA": 20,
    "ADX_PERIOD_USA": 14,
    "ADX_THRESHOLD_USA": 22.0,
    "SUPER_TREND_MULTIPLIER": 3.0,
    "SUPER_TREND_MULT_HIGH": 3.0,       # ATR 높을 때
    "SUPER_TREND_MULT_LOW": 2.5,        # ATR 낮을 때
    "SUPER_TREND_ATR_LOOKBACK": 20,
    "SIGNAL_CONFIRM_COUNT": 2,         # Supertrend: 서로 다른 1분봉 확인
    "SUPER_TREND_MIN_FLIP_USA": 0.40,  # USA: 전환 방향과 같은 쪽 움직임만
    "SUPER_TREND_MIN_FLIP_KOR": 0.00,  # 국장: 1봉 최소변화율 필터 OFF (확인봉으로 검증)
    "SUPER_TREND_MIN_FLIP_KOR_OPEN": 0.00,  # 국장 시초: 1봉 최소변화율 필터 OFF
    "ST_HUG_PCT": 0.35,                # 국장 ST 밀착
    "ST_HUG_PCT_USA": 0.50,            # 미장 ST 밀착(SOXL 변동 큼)
    "SIGNAL_CONFIRM_USA": 3,           # 미장 확인 봉수
    "HUMAN_ASK_COOLDOWN_USA_SEC": 900, # 미장 참고 재알림 간격
    "HUMAN_ASK_COOLDOWN_KOR_SEC": 600, # 국장 참고 재알림 간격
    "MA20_PRICE_MARGIN_PCT_USA": 0.80, # 미장 MA20 거리
    "MA20_SLOPE_MARGIN_PCT_USA": 0.25, # 미장 MA20 기울기
    "MA20_PEAK_DROP_PCT_USA": 1.20,    # 미장 고점 대비
    "MA20_EARLY_5M_USA": 0.50,         # 미장 MA20 선행에 필요한 5분 하락
    "SIGNAL_CONFIRM_KOR_OPEN": 3,      # 국장 시초 확인 봉수 (시간 가드와 별개)
    "OPEN_QUIET_MINUTES": 10,          # 미장 장초반 자동매매 금지(분) / 국장 미사용
    # ★ 조기 하락전환: Supertrend가 아직 BULLISH여도 단기 고점 이탈을 감지
    "EARLY_BEARISH_ENABLED": True,
    "EARLY_BEARISH_DROP_1M": 0.22,      # 1분 하락폭(%)
    "EARLY_BEARISH_DROP_5M": 0.45,      # 5분 하락폭(%) — MA5 잡음 차단
    "EARLY_BEARISH_PEAK_LOOKBACK": 20,  # 최근 고점 탐색 봉수
    "EARLY_BEARISH_PEAK_DROP": 0.60,    # 최근 고점 대비 하락폭(%)
    "EARLY_BEARISH_MA_CONFIRM": True,   # 가격<MA5 + MA5 하락
    "EARLY_BEARISH_CONFIRM_COUNT": 2,   # 서로 다른 1분 완성봉 확인
    "EARLY_BULL_HOLD_LOW_PCT": 1.20,    # 저점 대비 이 % 이상 반등 중이면 EARLY BEARISH 무시
    "MA20_FILTER_ENABLED": True,        # MA20+마진으로 ST보다 먼저 꺾기
    "MA20_PERIOD": 20,
    "MA20_PRICE_MARGIN_PCT": 0.20,      # 국장 가격이 MA20에서 이 % 이상 벌어져야
    "MA20_SLOPE_MARGIN_PCT": 0.12,      # 국장 5봉 MA20 기울기
    "MA20_PEAK_DROP_PCT": 0.80,         # 국장 당일 고점 대비 (오후 눌림 오인 방지)
    "SWITCH_UP_PERCENT": 0.30,
    "RAPID_RISE_PERCENT": 0.30,
    "RAPID_DROP_PERCENT": 0.30,
    "RAPID_DROP_PERCENT_KOR": 0.30,
    "RAPID_RISE_PERCENT_KOR": 0.30,
    "MIN_TREND_PERCENT": 0.10,         # 국장 스캘퍼
    "MIN_TREND_PERCENT_USA": 0.15,
    # KAIROS식 AUTO 지지/저항 보조
    "AUTO_SR_ENABLED": True,
    "AUTO_SR_LOOKBACK": 80,
    "AUTO_SR_SWING": 2,
    "AUTO_SR_MIN_TOUCHES": 2,
    "AUTO_SR_TOLERANCE_ATR": 0.45,
    "AUTO_SR_TOLERANCE_PCT": 0.0006,
    "AUTO_SR_BREAK_PCT": 0.08,
    "AUTO_SR_BLOCK_PCT": 0.12,
    # ★ KOR CLEAR 전환 필터: 약한 4봉 반전을 줄이기 위해 KAMA 이격을 0.18%로 상향
    # STRONG(3봉)은 기존 조건을 그대로 유지한다.
    "KOR_CLEAR_FLIP_GAP_PCT": 0.18,
    "KOR_CLEAR_FLIP_MA20_PCT": 0.05,
    "KOR_CLEAR_FLIP_5M_PCT": 0.05,
    "INTEGRATED_MARGIN": True,
    "EXCHANGE_RATE": 1450.0,
    "OBSERVATION_MODE": True,          # 전역 OBSERVATION_MODE 와 동기화
    "FAST_SWITCH": False,              # True면 🙋[참고] 대신 자동 /sw
    "FAST_SETTLE_SEC": 8,               # 같은 주문 중복만 막음. 재스위칭 대기는 없음
}

# 잔고 캐시
BALANCE_CACHE = {
    "USA": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}},
    "KOR": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}},
}

# 장전 알림 플래그
KOR_NOTIFY_DONE = False
USA_EARLY_NOTIFY_DONE = False
USA_OPEN_NOTIFY_DONE = False


spreadsheet = None
MODE_KEEPALIVE_LOG_INTERVAL_SEC = 300
EVENT_KEEPALIVE_LOG_INTERVAL_SEC = 300
_LAST_MODE_KEEPALIVE_LOG = {}
_LAST_EVENT_KEEPALIVE_LOG = {}

# TRADING SUMMARY(P열) 중복 기록 방지
# 같은 컬럼 + 완전히 동일한 메시지가 짧은 시간 안에 여러 스레드에서 들어오면
# 최초 1회만 시트에 기록합니다. (파일 로그/텔레그램/실제 매매 로직에는 영향 없음)
SHEET_LOG_DEDUP = {}
SHEET_LOG_DEDUP_TTL_SEC = 60.0
SHEET_LOG_DEDUP_LOCK = threading.Lock()
SHEET_LOG_INSERT_LOCK = threading.Lock()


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
    "2026-09-24", "2026-09-25", "2026-09-28",  # 추석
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


def is_trading_day(mode="KOR"):
    """현재 모드의 타임존 기준 주말/공휴일 여부 반환"""
    try:
        if mode == "USA":
            tz = pytz.timezone("America/New_York")
            holidays = USA_HOLIDAYS
        else:
            tz = pytz.timezone("Asia/Seoul")
            holidays = KOR_HOLIDAYS
        now = datetime.now(tz)
    except Exception:
        now = datetime.now()
        holidays = USA_HOLIDAYS if mode == "USA" else KOR_HOLIDAYS

    today_str = now.strftime("%Y-%m-%d")
    weekday = now.weekday()  # 0=월 ~ 6=일

    if weekday >= 5:
        return False, f"주말 ({now.strftime('%A')})"
    if today_str in holidays:
        return False, f"지정 공휴일 ({today_str})"
    return True, "정상 개장일"


def is_usa_regular_hours(now_ny=None) -> bool:
    """뉴욕 정규장 09:30~16:00 ET. DST면 KST 22:30~05:00, 표준시면 23:30~06:00."""
    now_ny = now_ny or datetime.now(ZoneInfo("America/New_York"))
    if now_ny.weekday() >= 5:
        return False
    hm = now_ny.strftime("%H%M")
    return "0930" <= hm < "1600"


def is_session_open_quiet(mode=None) -> bool:
    """장 시작 후 N분(기본 10분)은 자동 매매·신호 확정 없음. 수동 /sw 는 허용."""
    mode = str(mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "KOR").upper()
    minutes = int(LIVE_CONFIG.get("OPEN_QUIET_MINUTES", 10) or 10)
    minutes = max(0, min(minutes, 30))
    if minutes <= 0:
        return False
    # KOR: 시초 시간 가드를 사용하지 않는다.
    #       KAMA/ADX 엔진의 최소 데이터(22봉) 확보 조건이 실제 첫 판정을 제한한다.
    if mode == "KOR":
        return False
    if mode == "USA":
        now = datetime.now(ZoneInfo("America/New_York"))
        start = now.replace(hour=9, minute=30, second=0, microsecond=0)
        return start <= now < start + timedelta(minutes=minutes)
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

try:
    from google import genai
    from google.genai import types as genai_types
    _GENAI_OK = True
except Exception:
    genai = None
    genai_types = None
    _GENAI_OK = False

GEMINI_ENABLED = bool(CONFIG.get("GEMINI_ENABLED", True))
GEMINI_API_KEY = str(CONFIG.get("GEMINI_API_KEY") or "").strip()
GEMINI_API_KEY_PAYED = str(CONFIG.get("GEMINI_API_KEY_PAYED") or "").strip()
GEMINI_MODEL = str(CONFIG.get("GEMINI_MODEL") or "gemini-3.7-flash").strip()
GEMINI_MODEL = GEMINI_MODEL.replace("models/", "").strip()
if GEMINI_MODEL.lower() in {
    "gemini-2.0-flash", "gemini-2.0-flash-001",
    "gemini-2.5-flash", "gemini-2.5-flash-preview-05-20",
    "gemini-2.5-flash-preview-09-2025",
}:
    GEMINI_MODEL = "gemini-3.7-flash"

GEMINI_MODEL_FALLBACKS = [
    GEMINI_MODEL,
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
]
GEMINI_MODEL_FALLBACKS = list(dict.fromkeys(GEMINI_MODEL_FALLBACKS))
GEMINI_API_KEY_CANDIDATES = []
for _label, _key in (
    ("FREE", GEMINI_API_KEY),
    ("PAYED", GEMINI_API_KEY_PAYED),
):
    if _key and _key not in [k for _, k in GEMINI_API_KEY_CANDIDATES]:
        GEMINI_API_KEY_CANDIDATES.append((_label, _key))


def log_to_file(msg):
    """파일에 1회 기록. 터미널 실행일 때만 print.
    nohup >> server.log 와 print를 같이 쓰면 같은 줄이 두 번 쌓인다.
    """
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    formatted_msg = f"[{ts}] {msg}"
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{formatted_msg}\n")
    except Exception:
        pass
    try:
        if sys.stdout.isatty():
            print(formatted_msg)
    except Exception:
        pass


if GEMINI_ENABLED and GEMINI_API_KEY_CANDIDATES and _GENAI_OK:
    key_labels = ",".join(label for label, _ in GEMINI_API_KEY_CANDIDATES)
    log_to_file(f"🧠 [GEMINI] 로드 MODEL={GEMINI_MODEL} KEYS={key_labels}")
else:
    log_to_file("⚠️ [GEMINI] 키/모듈 없음 → 장전 AI 생략")


def send_telegram_message(msg):
    """3) 텔레그램: 실제 스위칭(체결)과 명령 응답만. 신호/하트비트 없음."""
    token = CONFIG.get("TELEGRAM_TOKEN")
    chat_id = CONFIG.get("CHAT_ID")
    if not token or not chat_id:
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": msg, "parse_mode": "HTML"}

    try:
        response = requests.post(url, json=payload, timeout=4)
        response.raise_for_status()
    except requests.exceptions.Timeout:
        log_to_file("⏰ [TELEGRAM] 발송 시간 초과 (Timeout 4s) - 메시지 스킵")
    except requests.exceptions.RequestException as e:
        log_to_file(f"❌ [TELEGRAM] 발송 실패: {e}")
    except Exception as e:
        log_to_file(f"❌ [TELEGRAM] 알 수 없는 예외: {e}")


def log_to_all(column, log_msgs):
    """2) 중요 로그 → 파일 + 구글시트 TRADING. 텔레그램 없음.
    신호전환, 체결, 손절, 셧다운, 장마감, 모드변경만.
    """
    combined_msg = (
        "\n".join(str(m) for m in log_msgs if m)
        if isinstance(log_msgs, (list, tuple))
        else str(log_msgs)
    )
    if not combined_msg:
        return
    log_to_file(combined_msg)
    log_to_sheet_col(column, combined_msg)

def is_observation_mode() -> bool:
    """Return the live observation-mode flag, keeping the legacy global in sync."""
    raw = LIVE_CONFIG.get("OBSERVATION_MODE", OBSERVATION_MODE)
    if isinstance(raw, str):
        return raw.strip().upper() in ("TRUE", "1", "Y", "YES", "ON")
    return bool(raw)


def _parse_fast_flag(raw) -> bool:
    if isinstance(raw, str):
        return raw.strip().upper() in ("TRUE", "1", "Y", "YES", "ON")
    return bool(raw)


def load_fast_switch() -> bool:
    """/fast on|off 는 재시작 후에도 유지."""
    try:
        if os.path.exists(FAST_PATH):
            with open(FAST_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            val = _parse_fast_flag(data.get("FAST_SWITCH", False))
            LIVE_CONFIG["FAST_SWITCH"] = val
            return val
    except Exception as e:
        log_to_file(f"⚠️ [FAST] 상태 파일 읽기 실패: {e}")
    LIVE_CONFIG["FAST_SWITCH"] = False
    return False


def save_fast_switch(enabled: bool):
    LIVE_CONFIG["FAST_SWITCH"] = bool(enabled)
    try:
        tmp = FAST_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"FAST_SWITCH": bool(enabled), "ts": time.time()}, f)
        os.replace(tmp, FAST_PATH)
    except Exception as e:
        log_to_file(f"⚠️ [FAST] 상태 파일 저장 실패: {e}")


def is_fast_switch() -> bool:
    return _parse_fast_flag(LIVE_CONFIG.get("FAST_SWITCH", False))


def reset_daily_variables():
    """일일 매매 누적 데이터 및 리스크 제어 변수 초기화"""
    global TODAY_TRADE_COUNT, TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT
    global TODAY_NET_RETURN, TRADING_SHUTDOWN_TODAY, CONSECUTIVE_LOSS_COUNT
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_DICT, TODAY_CUMULATIVE_LOSS_PCT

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

    log_to_all(COL_SUMM, "🔄 [SYSTEM] 일일 매매 누적 데이터 및 리스크 제어 변수가 초기화되었습니다.")


def record_full_sell_pnl(ticker, avg_p=0.0, cur_p=0.0, ret_pct=None, source="SELL") -> bool:
    """전량 매도 손익을 당일 누적/연속 손실에 반영. 한도 초과 시 셧다운."""
    global CONSECUTIVE_LOSS_COUNT, TRADING_SHUTDOWN_TODAY
    global TODAY_CUMULATIVE_LOSS_PCT, TODAY_NET_RETURN, TODAY_LOSS_COUNT

    avg_p = float(avg_p or 0)
    cur_p = float(cur_p or 0)
    if ret_pct is None:
        ret_pct = ((cur_p - avg_p) / avg_p) * 100.0 if avg_p > 0 and cur_p > 0 else 0.0
    else:
        ret_pct = float(ret_pct or 0)

    max_consecutive = max(1, int(LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 3) or 3))
    max_daily_loss_pct = abs(float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5) or 1.5))

    with STATE_LOCK:
        TODAY_NET_RETURN += ret_pct
        if ret_pct >= 0:
            CONSECUTIVE_LOSS_COUNT = 0
            log_to_file(
                f"🎉 [{source}] {ticker} 수익/보전 청산 {ret_pct:+.2f}% → 연속손실 0 "
                f"(누적손실 {TODAY_CUMULATIVE_LOSS_PCT:.2f}%)"
            )
        else:
            CONSECUTIVE_LOSS_COUNT += 1
            TODAY_LOSS_COUNT += 1
            TODAY_CUMULATIVE_LOSS_PCT += abs(ret_pct)
            log_to_file(
                f"📉 [{source}] {ticker} 손실 청산 {ret_pct:+.2f}% → "
                f"연속 {CONSECUTIVE_LOSS_COUNT}/{max_consecutive}, "
                f"누적손실 {TODAY_CUMULATIVE_LOSS_PCT:.2f}%/{max_daily_loss_pct:.2f}%"
            )

        reasons = []
        if TODAY_CUMULATIVE_LOSS_PCT >= max_daily_loss_pct:
            reasons.append(
                f"누적 손실 {TODAY_CUMULATIVE_LOSS_PCT:.2f}% ≥ "
                f"MAX_DAILY_LOSS_PERCENT {max_daily_loss_pct:.2f}%"
            )
        if CONSECUTIVE_LOSS_COUNT >= max_consecutive:
            reasons.append(
                f"연속 손실 {CONSECUTIVE_LOSS_COUNT}회 ≥ "
                f"MAX_CONSECUTIVE_LOSS {max_consecutive}회"
            )
        if reasons:
            TRADING_SHUTDOWN_TODAY = True
            msg = (
                "🚫 [SHUTDOWN] 당일 자동매매 중단\n"
                + "\n".join(f"• {r}" for r in reasons)
                + "\n• 해제: /reset"
            )
            log_to_all(COL_SUMM, msg)
            try:
                send_telegram_message(msg)
            except Exception:
                pass
        return TRADING_SHUTDOWN_TODAY


def reset_engine_session(mode: str, reason: str):
    """새 거래일: 신호·대기·쿨다운을 NEUTRAL로 리셋. 어제 BULLISH를 가져오지 않음."""
    mode = str(mode or "KOR").upper()
    LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
    LIVE_CONFIG["PENDING_SIGNAL"] = None
    LIVE_CONFIG["PENDING_COUNT"] = 0
    LIVE_CONFIG["PENDING_BAR_KEY"] = None
    LIVE_CONFIG["ST_FLIP_TS"] = 0.0
    LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = None
    LIVE_CONFIG["_LAST_FLAT_FILL"] = None
    # ★ 장마감 상태는 거래일마다 반드시 새로 시작
    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
    LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
    LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
    LIVE_CONFIG["_ENGINE_SESSION"] = f"{mode}:{_session_date(mode)}"
    try:
        save_engine_state()
    except Exception:
        pass
    log_to_all(
        COL_SUMM,
        f"🔄 [SESSION] {mode} 장 초기화 ({reason}) → NEUTRAL | {_session_date(mode)}",
    )


def maybe_rollover_engine_session(mode: str):
    """새 거래일에만 NEUTRAL. 장중 재시작은 trading_state.json 신호를 유지."""
    if mode not in ("KOR", "USA"):
        return
    if mode == "KOR":
        now = datetime.now()
        if now.hour < 8 or (now.hour == 8 and now.minute < 30):
            return
    if mode == "USA":
        now_ny = datetime.now(ZoneInfo("America/New_York"))
        if now_ny.hour < 9 or (now_ny.hour == 9 and now_ny.minute < 20):
            return
    today = _session_date(mode)
    key = f"{mode}:{today}"
    if LIVE_CONFIG.get("_ENGINE_SESSION") == key:
        return

    saved_date = ""
    saved_mode = ""
    saved_sess = ""
    try:
        if os.path.exists(STATE_PATH):
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            saved_date = str(data.get("session_date") or "")
            saved_mode = str(data.get("CURRENT_MODE") or "").upper()
            saved_sess = str(data.get("ENGINE_SESSION") or "")
    except Exception:
        pass

    same_day = (saved_date == today) and (not saved_mode or saved_mode == mode)
    if saved_sess == key:
        same_day = True

    if same_day:
        LIVE_CONFIG["_ENGINE_SESSION"] = key
        log_to_file(f"ℹ️ [SESSION] {mode} 장중 재시작 — 신호 유지 ({key})")
        return

    reset_engine_session(mode, "거래일 변경")
    reset_daily_variables()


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
    try:
        values = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
    except TypeError:
        values = ws.get_all_values()
    except Exception as e:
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


def sync_sheet_settings():
    """구글 시트 SETTING 탭에서 실시간 파라미터 동기화"""
    global LAST_SHEET_LOAD_TIME, LIVE_CONFIG, OBSERVATION_MODE

    default_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(3.0)

    try:
        client = get_gspread_client()
        if not client:
            return

        sheet_id = CONFIG.get("SPREADSHEET_ID")
        doc = client.open_by_key(sheet_id)
        setting_ws = doc.worksheet("SETTING")
        records = sheet_get_records(setting_ws)
        if not records:
            return

        row = records[0]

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
            return str(v).strip().upper() in ["TRUE", "1", "Y", "YES"]

        updated_keys = []

        # HARD_STOP_PERCENT (국장)
        if "HARD_STOP_PERCENT" in row:
            val = abs(parse_num(row["HARD_STOP_PERCENT"], 0.40))
            if LIVE_CONFIG.get("HARD_STOP_PERCENT") != val:
                LIVE_CONFIG["HARD_STOP_PERCENT"] = val
                updated_keys.append(f"HardStopKOR={val}%")

        # HARD_STOP_PERCENT_USA (미장)
        if "HARD_STOP_PERCENT_USA" in row:
            val = abs(parse_num(row["HARD_STOP_PERCENT_USA"], 1.00))
            if LIVE_CONFIG.get("HARD_STOP_PERCENT_USA") != val:
                LIVE_CONFIG["HARD_STOP_PERCENT_USA"] = val
                updated_keys.append(f"HardStopUSA={val}%")

        # SOFT_STOP_PERCENT (국장)
        if "SOFT_STOP_PERCENT" in row:
            val = abs(parse_num(row["SOFT_STOP_PERCENT"], 0.20))
            if LIVE_CONFIG.get("SOFT_STOP_PERCENT") != val:
                LIVE_CONFIG["SOFT_STOP_PERCENT"] = val
                updated_keys.append(f"SoftStopKOR={val}%")

        # SOFT_STOP_PERCENT_USA (미장)
        if "SOFT_STOP_PERCENT_USA" in row:
            val = abs(parse_num(row["SOFT_STOP_PERCENT_USA"], 0.50))
            if LIVE_CONFIG.get("SOFT_STOP_PERCENT_USA") != val:
                LIVE_CONFIG["SOFT_STOP_PERCENT_USA"] = val
                updated_keys.append(f"SoftStopUSA={val}%")

        # SOFT_STOP_HOLD_SEC (유예)
        if "SOFT_STOP_HOLD_SEC" in row:
            val = max(0.0, parse_num(row["SOFT_STOP_HOLD_SEC"], 180))
            if LIVE_CONFIG.get("SOFT_STOP_HOLD_SEC") != val:
                LIVE_CONFIG["SOFT_STOP_HOLD_SEC"] = val
                updated_keys.append(f"SoftHold={val}s")

        # RAPID_DROP_PERCENT
        if "RAPID_DROP_PERCENT" in row:
            val = abs(parse_num(row["RAPID_DROP_PERCENT"], 0.15))
            if LIVE_CONFIG.get("RAPID_DROP_PERCENT") != val:
                LIVE_CONFIG["RAPID_DROP_PERCENT"] = val
                updated_keys.append(f"RapidDrop={val}%")

        # MIN_TREND_PERCENT
        if "MIN_TREND_PERCENT" in row:
            val = abs(parse_num(row["MIN_TREND_PERCENT"], 0.15))
            if LIVE_CONFIG.get("MIN_TREND_PERCENT") != val:
                LIVE_CONFIG["MIN_TREND_PERCENT"] = val
                updated_keys.append(f"MinTrend={val}%")

        # MIN_TREND_PERCENT_USA
        if "MIN_TREND_PERCENT_USA" in row:
            val = abs(parse_num(row["MIN_TREND_PERCENT_USA"], 0.2))
            if LIVE_CONFIG.get("MIN_TREND_PERCENT_USA") != val:
                LIVE_CONFIG["MIN_TREND_PERCENT_USA"] = val
                updated_keys.append(f"MinTrendUSA={val}%")

        # MAX_DAILY_TRADES
        if "MAX_DAILY_TRADES" in row:
            val = int(parse_num(row["MAX_DAILY_TRADES"], 20))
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

        # CURRENT_MODE: AUTO면 국장→WAIT→미장정규. 시트 KOR/USA는 고정
        if "CURRENT_MODE" in row:
            m = str(row["CURRENT_MODE"]).strip().upper()
            if m in ("KOR", "USA"):
                LIVE_CONFIG["RAW_CURRENT_MODE"] = m
                LIVE_CONFIG["MarketType"] = m
            elif m == "WAIT":
                # 강제 WAIT만. AUTO 스케줄과 충돌하면 hybrid가 덮음
                LIVE_CONFIG["RAW_CURRENT_MODE"] = LIVE_CONFIG.get("RAW_CURRENT_MODE", "AUTO")
            else:
                LIVE_CONFIG["RAW_CURRENT_MODE"] = "AUTO"
                LIVE_CONFIG["MarketType"] = "AUTO"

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

        if "SUPER_TREND_MULT_HIGH" in row:
            val = abs(parse_num(row["SUPER_TREND_MULT_HIGH"], 3.0))
            if LIVE_CONFIG.get("SUPER_TREND_MULT_HIGH") != val:
                LIVE_CONFIG["SUPER_TREND_MULT_HIGH"] = val
                updated_keys.append(f"STMultHigh={val}")
        if "SUPER_TREND_MULT_LOW" in row:
            val = abs(parse_num(row["SUPER_TREND_MULT_LOW"], 2.5))
            if LIVE_CONFIG.get("SUPER_TREND_MULT_LOW") != val:
                LIVE_CONFIG["SUPER_TREND_MULT_LOW"] = val
                updated_keys.append(f"STMultLow={val}")

        # SWITCH_UP_PERCENT
        if "SWITCH_UP_PERCENT" in row:
            val = abs(parse_num(row["SWITCH_UP_PERCENT"], 0.30))
            if LIVE_CONFIG.get("SWITCH_UP_PERCENT") != val:
                LIVE_CONFIG["SWITCH_UP_PERCENT"] = val
                updated_keys.append(f"SwitchUp={val}%")

        # RAPID_RISE_PERCENT
        if "RAPID_RISE_PERCENT" in row:
            val = abs(parse_num(row["RAPID_RISE_PERCENT"], 0.30))
            if LIVE_CONFIG.get("RAPID_RISE_PERCENT") != val:
                LIVE_CONFIG["RAPID_RISE_PERCENT"] = val
                updated_keys.append(f"RapidRise={val}%")

        if updated_keys:
            log_to_file(f"🔄 [SETTING] 시트 설정 변경 반영됨: {', '.join(updated_keys)}")

    finally:
        socket.setdefaulttimeout(default_timeout)


def log_to_sheet_col(col, trade_log_text, dedup_sec=None):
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
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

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

    def _worker(time_stamp, target_col_idx, log_msg, reserved_key, dedup_ttl):
        inserted = False
        try:
            client = get_gspread_client()
            if not client:
                return

            sheet = client.open_by_key(CONFIG.get("SPREADSHEET_ID")).worksheet("TRADING")

            # 여러 비동기 로그가 동시에 들어와도 insert 순서를 보호
            with SHEET_LOG_INSERT_LOCK:
                existing_row_2 = sheet.row_values(2) or []
                max_len = max(target_col_idx, len(existing_row_2), 16)
                new_row_data = [""] * max_len

                for idx, val in enumerate(existing_row_2):
                    new_row_data[idx] = val

                new_row_data[0] = str(time_stamp)
                new_row_data[1] = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
                new_row_data[2] = LIVE_CONFIG.get("CURRENT_RESOLVED_MARKET_TYPE", "")
                new_row_data[3] = LIVE_CONFIG.get("SIGNAL_CONFIRM_COUNT", 2)
                new_row_data[7] = LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.0)
                new_row_data[8] = LIVE_CONFIG.get("MIN_TREND_PERCENT", 1.0)
                new_row_data[9] = LIVE_CONFIG.get("MIN_TREND_PERCENT_USA", 2.0)
                new_row_data[10] = LIVE_CONFIG.get("MAX_DAILY_TRADES", 100)
                new_row_data[11] = LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 3)
                new_row_data[12] = LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 180)
                new_row_data[13] = LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5)
                new_row_data[14] = ""
                new_row_data[target_col_idx - 1] = str(log_msg)

                sheet.insert_row(
                    new_row_data,
                    2,
                    value_input_option="USER_ENTERED",
                )
                inserted = True

        except Exception as err:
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
        args=(now_str, c_idx, log_msg, dedup_key, ttl),
        daemon=True,
    ).start()
    return True


def log_boot_to_sheet():
    """TRADING 2행에 빈 줄 넣은 뒤 BOOT를 그 위에 기록 (이전 세션과 한 칸 띄움)."""
    def _worker():
        try:
            client = get_gspread_client()
            if not client:
                return
            sheet = client.open_by_key(CONFIG.get("SPREADSHEET_ID")).worksheet("TRADING")
            width = max(len(sheet.row_values(2) or []), 16)
            sheet.insert_row([""] * width, 2, value_input_option="USER_ENTERED")
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            boot_row = [""] * width
            boot_row[0] = now_str
            boot_row[1] = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
            boot_row[2] = LIVE_CONFIG.get("CURRENT_RESOLVED_MARKET_TYPE", "")
            boot_row[15] = f"🚀 [BOOT] {VERSION}"
            sheet.insert_row(boot_row, 2, value_input_option="USER_ENTERED")
        except Exception as err:
            log_to_file(f"❌ [TRADING_SHEET] BOOT 저장 에러: {err}")

    log_to_file(f"🚀 [BOOT] {VERSION}")
    threading.Thread(target=_worker, daemon=True).start()


# ==============================================================================
# 7. KIS API Core
# ==============================================================================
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

    if ACCESS_TOKEN and time.time() < TOKEN_EXPIRE_TIME - 600:
        return ACCESS_TOKEN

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
            log_to_file("🔑 [AUTH] 한국투자증권 API AccessToken 발급 완료")
            return ACCESS_TOKEN
    except Exception as e:
        log_to_file(f"❌ [AUTH] 토큰 발급 예외 발생: {e}")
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

    excd = "AMS" if ticker in ("SOXL", "SOXS") else "NAS"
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


def fetch_usa_ask_price(ticker):
    """미국주식 매도 1호가 조회"""
    _, ask = fetch_usa_bid_ask(ticker)
    if ask <= 0:
        log_to_file(f"⚠️ [ASK] {ticker} 매도 1호가 없음")
    return ask


def account_balance(mode=None, force=False):
    """
    국내/미국 잔고 조회
    반환: (total_eval, cash, holdings) 또는 ALL일 때 6개 값
    """
    global BALANCE_CACHE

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
    # 잔고 캐시 TTL (초) — 원장 초당 한도(EGW00215) 방지
    BALANCE_CACHE_TTL = 45.0
    backoff_until = float(LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL", 0) or 0)

    cache = BALANCE_CACHE.get(mode, {"timestamp": 0, "total_eval": 0.0, "cash": 0.0, "holdings": {}})

    def _get_cached():
        return cache.get("total_eval", 0.0), cache.get("cash", 0.0), cache.get("holdings", {})

    if backoff_until and now < backoff_until and not force:
        return _get_cached()
    if not force and (now - cache.get("timestamp", 0) < BALANCE_CACHE_TTL):
        return _get_cached()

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
                        LIVE_CONFIG["_BALANCE_BACKOFF_UNTIL"] = time.time() + 30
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
                        "qty": qty,
                        "avg_price": _safe_float(item.get("pchs_avg_pric") or item.get("pprc")),
                        "current_price": _safe_float(item.get("now_pric2") or item.get("ovrs_now_pric1")),
                    }

            if not ok_any:
                log_to_file(f"⚠️ [USA] 잔고조회 실패: {last_error}")
                return _get_cached()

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
                    LIVE_CONFIG["_BALANCE_BACKOFF_UNTIL"] = time.time() + 30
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


def fetch_current_price(ticker, mode="KOR"):
    headers = build_headers("FHKST01010100" if mode == "KOR" else "HHDFS00000300")
    if not headers:
        return 0.0

    ticker_clean = str(ticker).upper().strip()
    if mode == "USA" and ticker_clean.isdigit():
        return 0.0

    if mode == "KOR":
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-price"
        params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker_clean}
    else:
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/price"
        excd = "AMS" if ticker_clean in ("SOXL", "SOXS") else "NAS"
        params = {"AUTH": "", "EXCD": excd, "SYMB": ticker_clean}

    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") == "0":
            out = res.get("output", {})
            raw_val = out.get("stck_prpr") if mode == "KOR" else out.get("last")
            if raw_val is not None:
                clean_val = str(raw_val).replace(",", "").strip()
                if clean_val:
                    return float(clean_val)
    except Exception as e:
        log_to_file(f"❌ [PRICE] 현재가 조회 실패 ({ticker}): {e}")
    return 0.0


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


USA_PRICE_BUFFER = load_usa_buffer()


def _session_date(mode: str) -> str:
    mode = str(mode or "").upper()
    if mode == "USA":
        return datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    return datetime.now().strftime("%Y-%m-%d")


def save_engine_state():
    """확정 신호·대기값을 로컬에 기록. 같은 장·같은 날이면 재시작 후 이어받음."""
    try:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
        payload = {
            "ts": time.time(),
            "session_date": _session_date(mode),
            "TREND_DIRECTION": LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL"),
            "PENDING_SIGNAL": LIVE_CONFIG.get("PENDING_SIGNAL"),
            "PENDING_COUNT": int(LIVE_CONFIG.get("PENDING_COUNT", 0) or 0),
            "PENDING_BAR_KEY": LIVE_CONFIG.get("PENDING_BAR_KEY"),
            "ST_FLIP_TS": float(LIVE_CONFIG.get("ST_FLIP_TS", 0) or 0),
            "LAST_CONFIRMED_SIGNAL": LIVE_CONFIG.get("LAST_CONFIRMED_SIGNAL"),
            "CURRENT_MODE": mode,
            "ENGINE_SESSION": LIVE_CONFIG.get("_ENGINE_SESSION"),
        }
        tmp = STATE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, STATE_PATH)
    except Exception as e:
        log_to_file(f"⚠️ [STATE] 저장 실패: {e}")


def apply_saved_engine_state(current_mode: str) -> str:
    """같은 장·같은 날이면 TREND를 이어서 사용. 아니면 NEUTRAL → ST 첫 잠금."""
    if not os.path.exists(STATE_PATH):
        log_to_file("ℹ️ [STATE] 저장 파일 없음 → NEUTRAL에서 ST 첫 잠금")
        return "none"
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        log_to_file(f"⚠️ [STATE] 읽기 실패: {e}")
        return "error"

    age = time.time() - float(data.get("ts", 0) or 0)
    saved_mode = str(data.get("CURRENT_MODE", "")).upper()
    saved_trend = str(data.get("TREND_DIRECTION", "NEUTRAL")).upper()
    if saved_trend not in ("BULLISH", "BEARISH", "NEUTRAL"):
        saved_trend = "NEUTRAL"
    today = _session_date(current_mode)
    saved_date = str(data.get("session_date") or "")

    if saved_mode and saved_mode != str(current_mode).upper():
        reset_engine_session(current_mode, f"시장 불일치 저장={saved_mode}")
        return "mode_mismatch"
    if saved_date and saved_date != today:
        reset_engine_session(current_mode, f"전일 폐기 {saved_date}→{today} was {saved_trend}")
        return "stale"

    LIVE_CONFIG["TREND_DIRECTION"] = saved_trend
    LIVE_CONFIG["PENDING_SIGNAL"] = data.get("PENDING_SIGNAL")
    LIVE_CONFIG["PENDING_COUNT"] = int(data.get("PENDING_COUNT", 0) or 0)
    LIVE_CONFIG["PENDING_BAR_KEY"] = data.get("PENDING_BAR_KEY")
    LIVE_CONFIG["ST_FLIP_TS"] = float(data.get("ST_FLIP_TS", 0) or 0)
    LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = data.get("LAST_CONFIRMED_SIGNAL")
    LIVE_CONFIG["_ENGINE_SESSION"] = f"{str(current_mode).upper()}:{today}"
    log_to_all(
        COL_SUMM,
        f"✅ [STATE] {int(age)}초 전 상태 복원 | {saved_mode} {saved_trend} | {today}",
    )
    return "restored"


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

def fetch_market_dataframe(ticker, mode="KOR"):
    """분봉 데이터프레임 반환
    KOR : KIS API 기반
    USA : 현재가 기반 1분봉 버퍼

    USA 버퍼는 세션/날짜가 바뀌면 이전 세션 데이터를 제거하여
    전일 애프터마켓 → 당일 프리마켓 데이터가 섞이지 않도록 한다.
    """
    global USA_PRICE_BUFFER

    mode = str(mode or "KOR").upper().strip()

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
        # 미국 현지시간 사용
        # -----------------------------------------------------
        now = datetime.now(
            ZoneInfo("America/New_York")
        )

        current_date = now.strftime("%Y%m%d")
        current_min_key = now.strftime("%Y%m%d%H%M")

        # -----------------------------------------------------
        # 세션 구분
        #
        # PRE   : 04:00 ~ 09:30 NY
        # REG   : 09:30 ~ 16:00 NY
        # AFTER : 16:00 ~ 20:00 NY
        # DAY   : 그 외 시간
        #
        # 핵심은 날짜가 바뀌거나 세션이 바뀌면
        # 이전 세션의 분봉을 새 세션에 이어 붙이지 않는 것.
        # -----------------------------------------------------
        current_minutes = (
            now.hour * 60
            + now.minute
        )

        if 4 * 60 <= current_minutes < 9 * 60 + 30:
            current_session = "PRE"

        elif 9 * 60 + 30 <= current_minutes < 16 * 60:
            current_session = "REG"

        elif 16 * 60 <= current_minutes < 20 * 60:
            current_session = "AFTER"

        else:
            current_session = "DAY"

        buf = USA_PRICE_BUFFER[ticker]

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

            # 기존에 저장된 버퍼가 예전 형식이라
            # session 정보가 없는 경우도 새 세션으로 취급
            if (
                last_date != current_date
                or last_session != current_session
            ):
                log_to_file(
                    f"🔄 [USA BUFFER] 새 세션 시작 → "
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

                if not last.get("stck_oprc"):
                    last["stck_oprc"] = price

            # 새로운 1분봉
            else:
                buf.append(
                    {
                        "minute_key": current_min_key,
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
                }
            )

            save_usa_buffer()

        # -----------------------------------------------------
        # 최대 버퍼 길이
        # -----------------------------------------------------
        max_len = int(
            LIVE_CONFIG.get(
                "MAX_BUFFER_LEN",
                60,
            )
            or 60
        )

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

        # USA
        if LIVE_CONFIG.get("INTEGRATED_MARGIN", True):
            original_qty = int(float(out.get("ovrs_max_ord_psbl_qty") or 0))
            qty_field = "ovrs_max_ord_psbl_qty"
        else:
            original_qty = int(float(out.get("max_ord_psbl_qty") or 0))
            qty_field = "max_ord_psbl_qty"

        reserve_usd = max(0.0, float(LIVE_CONFIG.get("RESERVE_CASH_USD", 0) or 0))
        fx = float(LIVE_CONFIG.get("EXCHANGE_RATE", 1420) or 1420)
        if fx <= 0:
            fx = 1420.0
        reserve_krw = max(0.0, float(LIVE_CONFIG.get("RESERVE_CASH", 0) or 0))
        reserve_usd += reserve_krw / fx
        usable = max(0.0, original_qty * float(current_price) - reserve_usd)
        final_qty = int(usable // current_price) if current_price > 0 else 0

        log_to_file(
            f"🔎 [ORDER_QTY][USA] {ticker} | {qty_field}={original_qty} | "
            f"reserve_usd=${reserve_usd:,.2f} | final={final_qty}"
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



def execute_buy(target_symbol, mode=None, reserve_cash=None, is_manual=False, fast=False):
    """잔여 예수금 분할 매수. fast=True 면 /sw 용으로 짧게."""
    global BALANCE_REFRESH_REQUESTED

    if mode is None:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    if reserve_cash is None:
        reserve_cash = (
            LIVE_CONFIG.get("RESERVE_CASH_USD", 0)
            if mode == "USA"
            else LIVE_CONFIG.get("RESERVE_CASH", 0)
        )

    target_symbol = str(target_symbol).strip().upper()
    if (not is_manual) and is_session_open_quiet(mode):
        qmin = int(LIVE_CONFIG.get("OPEN_QUIET_MINUTES", 10) or 10)
        log_to_file(f"⏳ [BUY] 시초 {qmin}분 관망 — 자동 매수 생략 {target_symbol}")
        return False
    bought_any = False
    accumulated_bought_qty = 0

    max_attempts = 4 if fast else 6
    qty_retries = 3 if fast else 4
    qty_gap = 0.35 if fast else 0.5
    pause = 0.8 if fast else 1.5

    for attempt in range(1, max_attempts + 1):
        try:
            price = float(fetch_current_price(target_symbol, mode=mode) or 0)
        except Exception:
            price = 0.0

        if price <= 0:
            log_to_all(COL_SUMM, f"❌ [BUY] {target_symbol} 현재가 조회 실패 ({attempt}차) → 매수 중단")
            break

        order_price = price
        try:
            if mode == "USA":
                _, ask = fetch_usa_bid_ask(target_symbol)
            else:
                _, ask = fetch_kor_bid_ask(target_symbol)
            if ask and ask > 0:
                order_price = float(ask)
        except Exception as e:
            log_to_file(f"⚠️ [BUY] {target_symbol} 호가 조회 실패, 현재가 기준 사용: {e}")

        try:
            # API가 돌려주는 값은 '지금 추가로 살 수 있는 수량'. 이미 산 수량을 빼면 2차가 음수가 됨.
            buy_qty = int(get_buy_qty_with_retry(
                target_symbol, order_price, mode=mode, reserve_cash=reserve_cash,
                retries=qty_retries, gap=qty_gap,
            ) or 0)
        except Exception as e:
            log_to_file(f"❌ [BUY] 수량 계산 중 오류: {e}")
            break

        if buy_qty <= 0:
            if attempt == 1:
                log_to_all(COL_DECI, f"⚠️ [BUY] {target_symbol} 매수 가능 수량이 0주 → 매수 불가")
            else:
                log_to_all(
                    COL_DECI,
                    f"ℹ️ [BUY] {target_symbol} 잔여 소진 ({attempt-1}차, 누적 {accumulated_bought_qty}주)",
                )
            break

        log_to_all(
            COL_DECI,
            f"📈 [BUY {attempt}/{max_attempts}차] {target_symbol} {buy_qty}주 매수 실행 ({mode}) "
            f"(누적 {accumulated_bought_qty}주)",
        )

        if execute_order(target_symbol, "BUY", buy_qty, order_price=order_price, is_manual=is_manual, mode=mode):
            bought_any = True
            accumulated_bought_qty += buy_qty
            BALANCE_REFRESH_REQUESTED = True
            try:
                account_balance(mode=mode, force=True)
            except Exception:
                pass
            time.sleep(pause)
        else:
            if not is_observation_mode():
                log_to_all(COL_SUMM, f"❌ [BUY {attempt}차] {target_symbol} 매수 주문 실패 → 추가 분할 매수 중단")
            break

    return bought_any


def wait_until_sold(ticker, mode, timeout=5.0, interval=0.4):
    """해당 종목 보유수량이 0이 될 때까지 잔고 폴링"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, _, holdings = account_balance(mode=mode, force=True)
        qty = float(holdings.get(ticker, {}).get("qty", 0) or 0)
        if qty <= 0:
            return True
        time.sleep(interval)
    return False


# ==============================================================================
# 10. Quant Engine
# ==============================================================================
def drop_forming_bar(df: pd.DataFrame) -> pd.DataFrame:
    """현재 진행 중인 1분봉(미완성) 제거 → 직전 완성봉 기준으로 계산"""
    if df is None or len(df) < 3:
        return df
    now_hm = datetime.now().strftime("%H%M")
    last = df.iloc[-1]
    last_hm = ""
    if "stck_cntg_hour" in df.columns:
        last_hm = str(last.get("stck_cntg_hour", "")).replace(":", "")[:4]
    elif "minute_key" in df.columns:
        last_hm = str(last.get("minute_key", ""))[-4:]
    if last_hm == now_hm or last_hm == "":
        return df.iloc[:-1].copy()
    return df


def resolve_engine_type(market_mode: str) -> str:
    """국장 주 엔진은 KAMA+ADX로 고정."""
    return "KAMA_ADX"




# ==============================================================================
# AUTO SUPPORT / RESISTANCE ENGINE
# KAIROS AUTO와 유사한 방식으로 1분봉의 Swing High/Low를 이용해
# 수평 지지/저항 + 대각 추세선 후보를 자동 탐색한다.
# ※ KAIROS 내부 알고리즘을 복제한 것이 아니라, 실시간 자동매매용으로 단순화한 구현.
# ==============================================================================
def detect_auto_support_resistance(df: pd.DataFrame, price_col: str = None) -> dict:
    """
    자동 지지/저항 탐색.

    반환값:
      support          : 현재가 아래 가장 가까운 유효 지지 가격
      resistance       : 현재가 위 가장 가까운 유효 저항 가격
      support_score    : 지지 강도 0~100
      resistance_score : 저항 강도 0~100
      support_type     : HORIZONTAL / TRENDLINE / NONE
      resistance_type  : HORIZONTAL / TRENDLINE / NONE
      support_break    : 현재 종가가 지지를 명확히 이탈했는지
      resistance_break : 현재 종가가 저항을 명확히 돌파했는지
      support_rebound  : 최근 지지선에서 반등했는지
      resistance_reject: 최근 저항선에서 눌렸는지
    """
    result = {
        "support": None,
        "resistance": None,
        "support_score": 0.0,
        "resistance_score": 0.0,
        "support_type": "NONE",
        "resistance_type": "NONE",
        "support_touches": 0,
        "resistance_touches": 0,
        "support_break": False,
        "resistance_break": False,
        "support_rebound": False,
        "resistance_reject": False,
        "support_distance_pct": None,
        "resistance_distance_pct": None,
        "auto_sr_state": "NONE",
    }

    try:
        if df is None or len(df) < 20:
            return result

        if price_col is None:
            price_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
        if not price_col:
            return result

        c = pd.to_numeric(df[price_col], errors="coerce")
        h_col = next((x for x in ["stck_hgpr", "high"] if x in df.columns), None)
        l_col = next((x for x in ["stck_lwpr", "low"] if x in df.columns), None)
        h = pd.to_numeric(df[h_col], errors="coerce") if h_col else c
        l = pd.to_numeric(df[l_col], errors="coerce") if l_col else c
        work = pd.DataFrame({"c": c, "h": h, "l": l}).dropna()
        lookback = max(30, int(LIVE_CONFIG.get("AUTO_SR_LOOKBACK", 80) or 80))
        work = work.tail(lookback).reset_index(drop=True)
        if len(work) < 20:
            return result

        cur = float(work["c"].iloc[-1])
        if cur <= 0:
            return result

        # ATR 기반 허용오차. ATR을 못 구하면 가격의 0.06%를 사용.
        prev_c = work["c"].shift(1)
        tr = pd.concat([
            (work["h"] - work["l"]).abs(),
            (work["h"] - prev_c).abs(),
            (work["l"] - prev_c).abs(),
        ], axis=1).max(axis=1)
        atr = float(tr.ewm(span=14, adjust=False).mean().iloc[-1])
        tolerance = max(atr * float(LIVE_CONFIG.get("AUTO_SR_TOLERANCE_ATR", 0.45) or 0.45),
                        cur * float(LIVE_CONFIG.get("AUTO_SR_TOLERANCE_PCT", 0.0006) or 0.0006))
        tolerance = max(tolerance, 5.0)

        swing_n = max(2, int(LIVE_CONFIG.get("AUTO_SR_SWING", 2) or 2))
        highs = []
        lows = []
        for i in range(swing_n, len(work) - swing_n):
            hi = float(work["h"].iloc[i])
            lo = float(work["l"].iloc[i])
            if hi >= float(work["h"].iloc[i-swing_n:i+swing_n+1].max()):
                highs.append((i, hi))
            if lo <= float(work["l"].iloc[i-swing_n:i+swing_n+1].min()):
                lows.append((i, lo))

        min_touches = max(2, int(LIVE_CONFIG.get("AUTO_SR_MIN_TOUCHES", 2) or 2))
        candidates = {"support": [], "resistance": []}

        # 수평선 후보: 최근 swing 가격을 중심으로 같은 가격대가 반복되는지 확인.
        for kind, pivots in (("support", lows), ("resistance", highs)):
            for idx, level in pivots:
                if kind == "support" and level > cur + tolerance:
                    continue
                if kind == "resistance" and level < cur - tolerance:
                    continue
                touches = 0
                violations = 0
                recency = 0.0
                for j, px in pivots:
                    if abs(px - level) <= tolerance * 1.25:
                        touches += 1
                        recency = max(recency, (j + 1) / len(work))
                if kind == "support":
                    for px in work["c"].iloc[idx+1:].tolist():
                        if px < level - tolerance:
                            violations += 1
                else:
                    for px in work["c"].iloc[idx+1:].tolist():
                        if px > level + tolerance:
                            violations += 1
                if touches >= min_touches:
                    score = touches * 18.0 + recency * 20.0 - min(violations * 5.0, 30.0)
                    candidates[kind].append({"level": level, "score": score, "touches": touches, "type": "HORIZONTAL"})

        # 대각 추세선 후보: 두 swing point를 연결하고 다른 swing들이 선 근처에 닿는지 평가.
        max_pairs = 120
        for kind, pivots in (("support", lows), ("resistance", highs)):
            pairs = []
            for a in range(len(pivots)):
                for b in range(a + 1, len(pivots)):
                    i1, p1 = pivots[a]
                    i2, p2 = pivots[b]
                    if i2 <= i1:
                        continue
                    slope = (p2 - p1) / (i2 - i1)
                    # 너무 수직에 가까운 비정상 선 제거
                    if abs(slope) > cur * 0.015:
                        continue
                    level_now = p2 + slope * (len(work) - 1 - i2)
                    if kind == "support" and level_now > cur + tolerance:
                        continue
                    if kind == "resistance" and level_now < cur - tolerance:
                        continue

                    touches = 0
                    violations = 0
                    for j, px in enumerate((work["l"] if kind == "support" else work["h"]).tolist()):
                        if j < i1:
                            continue
                        line = p1 + slope * (j - i1)
                        if abs(px - line) <= tolerance * 1.35:
                            touches += 1
                        if kind == "support" and px < line - tolerance * 1.5:
                            violations += 1
                        if kind == "resistance" and px > line + tolerance * 1.5:
                            violations += 1

                    if touches >= min_touches:
                        recency = i2 / len(work)
                        slope_pct = (slope / cur) * 100.0
                        score = touches * 20.0 + recency * 18.0 - min(violations * 6.0, 36.0)
                        score += min(abs(slope_pct) * 8.0, 12.0)
                        pairs.append({
                            "level": level_now,
                            "score": score,
                            "touches": touches,
                            "type": "TRENDLINE",
                        })
            if pairs:
                candidates[kind].extend(sorted(pairs, key=lambda x: x["score"], reverse=True)[:max_pairs])

        for kind in ("support", "resistance"):
            valid = []
            for x in candidates[kind]:
                level = float(x["level"])
                if kind == "support" and level <= cur + tolerance * 2.0:
                    valid.append(x)
                elif kind == "resistance" and level >= cur - tolerance * 2.0:
                    valid.append(x)
            if not valid:
                continue
            # 가까운 선을 우선하되, 강도 차이가 큰 경우 강한 선을 선택
            valid.sort(key=lambda x: (abs(x["level"] - cur), -x["score"]))
            nearest = valid[0]
            strong = max(valid, key=lambda x: x["score"])
            if strong["score"] >= nearest["score"] * 1.25 and abs(strong["level"] - cur) <= abs(nearest["level"] - cur) * 2.0 + tolerance:
                chosen = strong
            else:
                chosen = nearest
            result[kind] = float(chosen["level"])
            result[kind + "_score"] = min(100.0, float(chosen["score"]))
            result[kind + "_touches"] = int(chosen["touches"])
            result[kind + "_type"] = chosen["type"]

        if result["support"] is not None:
            result["support_distance_pct"] = ((cur - result["support"]) / cur) * 100.0
        if result["resistance"] is not None:
            result["resistance_distance_pct"] = ((result["resistance"] - cur) / cur) * 100.0

        break_pct = float(LIVE_CONFIG.get("AUTO_SR_BREAK_PCT", 0.08) or 0.08)
        if result["support"] is not None:
            result["support_break"] = cur < result["support"] * (1.0 - break_pct / 100.0)
        if result["resistance"] is not None:
            result["resistance_break"] = cur > result["resistance"] * (1.0 + break_pct / 100.0)

        # 최근 3봉이 지지/저항에 닿은 뒤 방향을 돌렸는지 확인
        recent = work.tail(3)
        if result["support"] is not None:
            touched = bool((recent["l"] <= result["support"] + tolerance).any())
            result["support_rebound"] = touched and float(recent["c"].iloc[-1]) > float(recent["c"].iloc[0])
        if result["resistance"] is not None:
            touched = bool((recent["h"] >= result["resistance"] - tolerance).any())
            result["resistance_reject"] = touched and float(recent["c"].iloc[-1]) < float(recent["c"].iloc[0])

        if result["resistance_break"]:
            result["auto_sr_state"] = "RESISTANCE_BREAK"
        elif result["support_break"]:
            result["auto_sr_state"] = "SUPPORT_BREAK"
        elif result["support_rebound"]:
            result["auto_sr_state"] = "SUPPORT_REBOUND"
        elif result["resistance_reject"]:
            result["auto_sr_state"] = "RESISTANCE_REJECT"
        elif result["support"] is not None or result["resistance"] is not None:
            result["auto_sr_state"] = "LEVEL_FOUND"

        return result
    except Exception:
        return result


def check_trendline_and_break(df: pd.DataFrame, price_col: str) -> str:
    """추세선 지지 / 돌파 판정"""
    try:
        closes = pd.to_numeric(df[price_col], errors="coerce").dropna()
        if len(closes) < 10:
            return "UNKNOWN"

        c_now = float(closes.iloc[-1])
        prev_low = float(closes.iloc[-10:-5].min())
        prev_high = float(closes.iloc[-10:-5].max())
        recent_low = float(closes.iloc[-5:-1].min())

        if c_now > prev_high:
            return "BREAK_ABOVE"
        if c_now < prev_low:
            return "BREAK_BELOW"
        if recent_low >= prev_low:
            return "ABOVE_TREND"
        return "NEUTRAL"
    except Exception:
        return "UNKNOWN"


def detect_market_type(df: pd.DataFrame, price_col: str) -> str:
    """장세 자동 감지 (SIDEWAYS / TREND)"""
    closes = pd.to_numeric(df[price_col], errors="coerce").dropna()
    if len(closes) < 10:
        return "SIDEWAYS"

    c_now = float(closes.iloc[-1])
    recent_10 = closes.tail(10)
    price_range_pct = ((recent_10.max() - recent_10.min()) / c_now) * 100.0

    ma5 = closes.tail(5).mean()
    ma20 = closes.tail(20).mean() if len(closes) >= 20 else ma5
    ma_gap_pct = abs((ma5 - ma20) / ma20) * 100.0

    if price_range_pct < 0.30 or ma_gap_pct < 0.10:
        return "SIDEWAYS"
    return "TREND"


def _true_range_atr(df: pd.DataFrame, period: int = 10):
    close_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
    if not close_col:
        return None
    c = pd.to_numeric(df[close_col], errors="coerce")
    high_col = next((x for x in ["stck_hgpr", "high"] if x in df.columns), None)
    low_col = next((x for x in ["stck_lwpr", "low"] if x in df.columns), None)
    h = pd.to_numeric(df[high_col], errors="coerce") if high_col else c
    l = pd.to_numeric(df[low_col], errors="coerce") if low_col else c
    aligned = pd.concat([c, h, l], axis=1).dropna()
    aligned.columns = ["c", "h", "l"]
    if len(aligned) < period + 2:
        return None
    prev_c = aligned["c"].shift(1)
    tr = pd.concat([
        (aligned["h"] - aligned["l"]).abs(),
        (aligned["h"] - prev_c).abs(),
        (aligned["l"] - prev_c).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()


def resolve_supertrend_multiplier(df: pd.DataFrame, period: int = 10) -> tuple:
    """ATR/평균ATR. 1.10 이상=3.0, 0.90 이하=2.5, 중간은 직전 배수 유지."""
    high = float(LIVE_CONFIG.get("SUPER_TREND_MULT_HIGH", 3.0) or 3.0)
    low = float(LIVE_CONFIG.get("SUPER_TREND_MULT_LOW", 2.5) or 2.5)
    lookback = max(10, int(LIVE_CONFIG.get("SUPER_TREND_ATR_LOOKBACK", 20) or 20))
    prev = float(LIVE_CONFIG.get("SUPER_TREND_MULT_NOW", high) or high)
    atr = _true_range_atr(df, period)
    if atr is None or len(atr.dropna()) < lookback:
        LIVE_CONFIG["SUPER_TREND_MULT_NOW"] = prev
        LIVE_CONFIG["SUPER_TREND_ATR_RATIO"] = 0.0
        return prev, 0.0
    atr_now = float(atr.iloc[-1])
    atr_avg = float(atr.dropna().iloc[-lookback:].mean())
    ratio = (atr_now / atr_avg) if atr_avg > 0 else 1.0
    if ratio >= 1.10:
        chosen = high
    elif ratio <= 0.90:
        chosen = low
    else:
        chosen = prev
    LIVE_CONFIG["SUPER_TREND_MULT_NOW"] = chosen
    LIVE_CONFIG["SUPER_TREND_ATR_RATIO"] = ratio
    return chosen, ratio


def calculate_supertrend(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0):
    """
    OHLC Supertrend
    True Range = max(H-L, |H-prevC|, |L-prevC|)
    hl2 = (H+L)/2
    반환: (supertrend_series, trend_series)
      trend: 1 = BULLISH, -1 = BEARISH
    """
    close_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
    if not close_col:
        return None, None

    c = pd.to_numeric(df[close_col], errors="coerce")
    high_col = next((x for x in ["stck_hgpr", "high"] if x in df.columns), None)
    low_col = next((x for x in ["stck_lwpr", "low"] if x in df.columns), None)
    h = pd.to_numeric(df[high_col], errors="coerce") if high_col else c
    l = pd.to_numeric(df[low_col], errors="coerce") if low_col else c

    aligned = pd.concat([c, h, l], axis=1)
    aligned.columns = ["c", "h", "l"]
    aligned = aligned.dropna()
    n = len(aligned)
    if n < period + 2:
        return None, None

    c = aligned["c"]
    h = aligned["h"]
    l = aligned["l"]
    prev_c = c.shift(1)

    tr = pd.concat([
        (h - l).abs(),
        (h - prev_c).abs(),
        (l - prev_c).abs(),
    ], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    hl2 = (h + l) / 2.0
    basic_ub = hl2 + multiplier * atr
    basic_lb = hl2 - multiplier * atr

    final_ub = basic_ub.copy()
    final_lb = basic_lb.copy()
    st = pd.Series(index=c.index, dtype=float)
    trend = pd.Series(index=c.index, dtype=float)

    start = period
    while start < n and (pd.isna(atr.iloc[start]) or pd.isna(basic_ub.iloc[start])):
        start += 1
    if start >= n:
        return None, None

    trend.iloc[start] = 1 if c.iloc[start] >= hl2.iloc[start] else -1
    st.iloc[start] = basic_lb.iloc[start] if trend.iloc[start] == 1 else basic_ub.iloc[start]
    final_ub.iloc[start] = basic_ub.iloc[start]
    final_lb.iloc[start] = basic_lb.iloc[start]

    for i in range(start + 1, n):
        if basic_ub.iloc[i] < final_ub.iloc[i - 1] or c.iloc[i - 1] > final_ub.iloc[i - 1]:
            final_ub.iloc[i] = basic_ub.iloc[i]
        else:
            final_ub.iloc[i] = final_ub.iloc[i - 1]

        if basic_lb.iloc[i] > final_lb.iloc[i - 1] or c.iloc[i - 1] < final_lb.iloc[i - 1]:
            final_lb.iloc[i] = basic_lb.iloc[i]
        else:
            final_lb.iloc[i] = final_lb.iloc[i - 1]

        if trend.iloc[i - 1] == 1:
            if c.iloc[i] < final_lb.iloc[i]:
                trend.iloc[i] = -1
                st.iloc[i] = final_ub.iloc[i]
            else:
                trend.iloc[i] = 1
                st.iloc[i] = final_lb.iloc[i]
        else:
            if c.iloc[i] > final_ub.iloc[i]:
                trend.iloc[i] = 1
                st.iloc[i] = final_lb.iloc[i]
            else:
                trend.iloc[i] = -1
                st.iloc[i] = final_ub.iloc[i]

    return st, trend



def calculate_kama_adx(df: pd.DataFrame, kama_period: int = 15,
                       fast: int = 2, slow: int = 30,
                       adx_period: int = 14, adx_threshold: float = 20.0):
    """
    KAMA + ADX/DI 방향 엔진.
    - KAMA 계산식은 실제 백테스트 비교 엔진과 동일
    - BULLISH: close > KAMA, +DI > -DI, ADX >= threshold
    - BEARISH: close < KAMA, -DI > +DI, ADX >= threshold
    - 조건 미충족 구간은 직전 방향을 유지해 횡보 잡음을 줄인다.

    반환: (kama, direction, adx, plus_di, minus_di)
    direction: 1 / -1 / 0
    """
    if df is None or len(df) < max(kama_period + 2, adx_period + 2):
        return None, None, None, None, None

    close_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
    high_col = next((c for c in ["stck_hgpr", "high"] if c in df.columns), None)
    low_col = next((c for c in ["stck_lwpr", "low"] if c in df.columns), None)
    if not close_col or not high_col or not low_col:
        return None, None, None, None, None

    close = pd.to_numeric(df[close_col], errors="coerce")
    high = pd.to_numeric(df[high_col], errors="coerce")
    low = pd.to_numeric(df[low_col], errors="coerce")

    change = close.diff(kama_period).abs()
    volatility = close.diff().abs().rolling(kama_period).sum()
    er = (change / volatility.replace(0, np.nan)).fillna(0.0)

    fast_sc = 2.0 / (fast + 1.0)
    slow_sc = 2.0 / (slow + 1.0)
    sc = (er * (fast_sc - slow_sc) + slow_sc) ** 2

    kama = pd.Series(np.nan, index=close.index, dtype=float)
    first = min(kama_period, len(close) - 1)
    kama.iloc[first] = close.iloc[first]
    for i in range(first + 1, len(close)):
        prev = kama.iloc[i - 1]
        if pd.isna(prev):
            prev = close.iloc[i - 1]
        coeff = sc.iloc[i]
        if pd.isna(coeff):
            coeff = slow_sc ** 2
        kama.iloc[i] = prev + float(coeff) * (close.iloc[i] - prev)

    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)

    prev_high = high.shift(1)
    prev_low = low.shift(1)
    up_move = high - prev_high
    down_move = prev_low - low
    plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)

    atr = tr.ewm(alpha=1.0 / adx_period, adjust=False,
                 min_periods=adx_period).mean()
    plus = plus_dm.ewm(alpha=1.0 / adx_period, adjust=False,
                       min_periods=adx_period).mean()
    minus = minus_dm.ewm(alpha=1.0 / adx_period, adjust=False,
                         min_periods=adx_period).mean()
    plus_di = 100.0 * plus / atr.replace(0, np.nan)
    minus_di = 100.0 * minus / atr.replace(0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx = dx.ewm(alpha=1.0 / adx_period, adjust=False,
                 min_periods=adx_period).mean()

    direction = pd.Series(0, index=close.index, dtype=int)
    state = 0
    for i in range(len(close)):
        if pd.isna(kama.iloc[i]) or pd.isna(adx.iloc[i]) or pd.isna(plus_di.iloc[i]) or pd.isna(minus_di.iloc[i]):
            direction.iloc[i] = state
            continue
        bull = (close.iloc[i] > kama.iloc[i]) and (plus_di.iloc[i] > minus_di.iloc[i]) and (adx.iloc[i] >= adx_threshold)
        bear = (close.iloc[i] < kama.iloc[i]) and (minus_di.iloc[i] > plus_di.iloc[i]) and (adx.iloc[i] >= adx_threshold)

        if bull:
            state = 1
        elif bear:
            state = -1
        else:
            # ★ 핵심 수정: 기존 방향을 무조건 고정하지 않는다.
            # 이전에는 한 번 BULLISH가 되면 현재 가격이 KAMA 아래로 내려가도
            # -DI가 +DI를 넘을 때까지 BULLISH가 계속 유지되는 문제가 있었다.
            # 그 결과 차트상 가격은 하락인데 엔진은 BULLISH로 남는 역방향 신호가 발생했다.
            #
            # 현재는 가격이 KAMA의 반대편으로 넘어간 경우 기존 방향을 해제한다.
            # 같은 쪽에 머무는 동안에는 기존 방향을 유지한다.
            if state == 1 and close.iloc[i] >= kama.iloc[i]:
                state = 1
            elif state == -1 and close.iloc[i] <= kama.iloc[i]:
                state = -1
            else:
                state = 0

        direction.iloc[i] = state

    return kama, direction, adx, plus_di, minus_di

def _rsi_wilder(series: pd.Series, period: int = 2) -> pd.Series:
    """Wilder-style RSI. Backtest와 동일하게 EWM(alpha=1/period) 사용."""
    delta = pd.to_numeric(series, errors="coerce").diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = rsi.where(avg_loss != 0.0, 100.0)
    rsi = rsi.where(~((avg_gain == 0.0) & (avg_loss == 0.0)), 50.0)
    return rsi


def calculate_usa_rsi2_signal(df_lev: pd.DataFrame,
                              df_inv: pd.DataFrame = None) -> dict:
    """
    USA 전용 RSI(2) 평균회귀 엔진.

    백테스트 구조:
      - 완료된 5분봉 RSI(2)
      - SOXL: RSI <= oversold 후 상승 전환 -> BULLISH
      - SOXS: RSI >= overbought 후 하락 전환 -> BEARISH
      - 이미 BEARISH일 때 SOXL 단순 과매도반등, 이미 BULLISH일 때 SOXS 단순 과매수하락은
        반대 포지션 스위칭에 사용하지 않음(왕복 스위칭 방지)
      - signal은 현재 완료봉에서 판단
      - 실제 주문은 기존 main loop의 신호 전환 처리로 다음 주문 사이클에서 수행
      - RSI가 exit 구간으로 복귀하면 NEUTRAL을 반환하여 포지션 방향 전환 후보를 해제
    """
    if df_lev is None or len(df_lev) < 20:
        return {
            "MARKET_STATE": "RSI2",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ RSI2 데이터 부족",
            "RSI2": None,
        }

    def get_col(df, names):
        for c in names:
            if c in df.columns:
                return c
        return None

    lev_close_col = get_col(df_lev, ["stck_prpr", "close"])
    lev_time_col = get_col(df_lev, ["stck_cntg_hour", "minute_key", "datetime", "timestamp"])
    if not lev_close_col:
        return {
            "MARKET_STATE": "RSI2",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ USA RSI2 종가 컬럼 없음",
            "RSI2": None,
        }

    inv_close_col = get_col(df_inv, ["stck_prpr", "close"]) if df_inv is not None else None

    length = int(LIVE_CONFIG.get("USA_RSI2_LENGTH", 2) or 2)
    oversold = float(LIVE_CONFIG.get("USA_RSI2_OVERSOLD", 20.0) or 20.0)
    overbought = float(LIVE_CONFIG.get("USA_RSI2_OVERBOUGHT", 80.0) or 80.0)
    exit_rsi = float(LIVE_CONFIG.get("USA_RSI2_EXIT", 45.0) or 45.0)
    atr_len = int(LIVE_CONFIG.get("USA_RSI2_ATR_LENGTH", 10) or 10)
    stop_atr = float(LIVE_CONFIG.get("USA_RSI2_STOP_ATR", 2.0) or 2.0)
    max_hold = int(LIVE_CONFIG.get("USA_RSI2_MAX_HOLD_MIN", 30) or 30)
    confirm = int(LIVE_CONFIG.get("USA_RSI2_CONFIRM", 1) or 1)

    work = df_lev.copy()
    work = drop_forming_bar(work)
    if work is None or len(work) < max(length + 3, atr_len + 3):
        return {
            "MARKET_STATE": "RSI2",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": f"⚠️ RSI2 완료봉 부족 ({len(work) if work is not None else 0})",
            "RSI2": None,
        }

    close = pd.to_numeric(work[lev_close_col], errors="coerce")
    rsi_series = _rsi_wilder(close, length)

    # 5분봉 집계용 시간축. 시간 컬럼이 있으면 사용하고, 없으면 인덱스로 진행.
    if lev_time_col:
        t = work[lev_time_col].astype(str).copy().str.strip()
        # KIS stck_cntg_hour는 HHMMSS 형태가 많고, timestamp/datetime은
        # 일반 datetime 문자열일 수 있으므로 형식을 먼저 판별한다.
        if t.str.fullmatch(r"\d{6}").mean() >= 0.8:
            parsed = pd.to_datetime(t, format="%H%M%S", errors="coerce")
            # 날짜가 없는 HHMMSS는 오늘 날짜를 붙인다.
            if parsed.notna().any():
                today = pd.Timestamp.now().normalize()
                parsed = pd.Series(
                    [
                        (today + pd.Timedelta(hours=x.hour, minutes=x.minute, seconds=x.second))
                        if pd.notna(x) else pd.NaT
                        for x in parsed
                    ],
                    index=t.index,
                )
        else:
            parsed = pd.to_datetime(t, format="mixed", errors="coerce")
        if parsed.notna().sum() >= len(work) * 0.8:
            work2 = pd.DataFrame({"close": close.values, "rsi": rsi_series.values}, index=parsed)
            work2 = work2[~work2.index.isna()].sort_index()
            close5 = work2["close"].resample("5min", origin="start_day", offset="30min", label="right", closed="right").last().dropna()
            rsi5 = _rsi_wilder(close5, length)
            # 완료 5분봉만 마지막 값 사용
        else:
            # 시간 파싱이 안 되는 KIS 분봉은 5개 단위로 묶음
            close5 = close.iloc[: len(close) // 5 * 5].groupby(np.arange(len(close) // 5 * 5) // 5).last()
            rsi5 = _rsi_wilder(close5, length)
    else:
        n = (len(close) // 5) * 5
        close5 = close.iloc[:n].groupby(np.arange(n) // 5).last()
        rsi5 = _rsi_wilder(close5, length)

    if len(rsi5) < max(length + 2, 3):
        return {
            "MARKET_STATE": "RSI2",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ RSI2 5분봉 부족",
            "RSI2": None,
        }

    curr = float(rsi5.iloc[-1]) if pd.notna(rsi5.iloc[-1]) else np.nan
    prev = float(rsi5.iloc[-2]) if pd.notna(rsi5.iloc[-2]) else np.nan
    state = str(LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")).upper()

    # 기본: SOXL RSI2로 방향 판단. SOXS가 있으면 SOXS RSI2도 확인하되
    # SOXS의 초기 데이터/시간축 문제로 신호가 막히지 않도록 fallback 허용.
    inv_curr = inv_prev = np.nan
    if df_inv is not None and inv_close_col:
        iw = drop_forming_bar(df_inv.copy())
        if iw is not None and len(iw) >= max(length + 3, 12):
            ic = pd.to_numeric(iw[inv_close_col], errors="coerce")
            if lev_time_col and lev_time_col in iw.columns:
                it = iw[lev_time_col].astype(str).str.strip()
                if it.str.fullmatch(r"\d{6}").mean() >= 0.8:
                    ip = pd.to_datetime(it, format="%H%M%S", errors="coerce")
                    if ip.notna().any():
                        today = pd.Timestamp.now().normalize()
                        ip = pd.Series(
                            [
                                (today + pd.Timedelta(hours=x.hour, minutes=x.minute, seconds=x.second))
                                if pd.notna(x) else pd.NaT
                                for x in ip
                            ],
                            index=it.index,
                        )
                else:
                    ip = pd.to_datetime(it, format="mixed", errors="coerce")
                if ip.notna().sum() >= len(iw) * 0.8:
                    ic5 = pd.DataFrame({"close": ic.values}, index=ip)
                    ic5 = ic5[~ic5.index.isna()].sort_index()["close"].resample("5min", origin="start_day", offset="30min", label="right", closed="right").last().dropna()
                else:
                    ic5 = ic.iloc[: len(ic) // 5 * 5].groupby(np.arange(len(ic) // 5 * 5) // 5).last()
            else:
                n = (len(ic) // 5) * 5
                ic5 = ic.iloc[:n].groupby(np.arange(n) // 5).last()
            ir = _rsi_wilder(ic5, length)
            if len(ir) >= 2 and pd.notna(ir.iloc[-1]) and pd.notna(ir.iloc[-2]):
                inv_curr, inv_prev = float(ir.iloc[-1]), float(ir.iloc[-2])

    reason = f"RSI2={curr:.1f}/{prev:.1f}" if np.isfinite(curr) and np.isfinite(prev) else "RSI2 미확정"

    # ------------------------------------------------------------------
    # RAW SIGNAL: 현재 완료 5분봉의 극단 + 반전
    # ------------------------------------------------------------------
    raw_direction = "NEUTRAL"
    raw_reason = reason
    raw_source = None

    if np.isfinite(curr) and np.isfinite(prev):
        if curr <= oversold and curr > prev:
            raw_direction = "BULLISH"
            raw_source = "SOXL_BOUNCE"
            raw_reason += f" | SOXL 과매도반등 <= {oversold:g}"
        elif curr >= overbought and curr < prev:
            raw_direction = "BEARISH"
            raw_source = "SOXL_DROP"
            raw_reason += f" | SOXL 과매수하락 >= {overbought:g}"
        elif np.isfinite(inv_curr) and np.isfinite(inv_prev):
            if inv_curr >= overbought and inv_curr < inv_prev:
                raw_direction = "BEARISH"
                raw_source = "SOXS_DROP"
                raw_reason += f" | SOXS RSI2 과매수하락 >= {overbought:g}"
            elif inv_curr <= oversold and inv_curr > inv_prev:
                raw_direction = "BULLISH"
                raw_source = "SOXS_BOUNCE"
                raw_reason += f" | SOXS RSI2 과매도반등 <= {oversold:g}"

    # ------------------------------------------------------------------
    # ★ USA RSI2 보유방향 반대쪽 '단순 반등'은 스위칭 후보에서 제외
    #   - BEARISH 보유 중 SOXL 과매도반등은 '하락 추세 반등'으로 취급
    #   - BULLISH 보유 중 SOXS 과매수하락은 '상승 추세 되돌림'으로 취급
    #   - 따라서 이런 신호만으로 BULLISH <-> BEARISH를 왕복하지 않음
    #   - 반대 방향을 실제로 뒤집을 때는 반대쪽 자산의 극단 신호
    #     (SOXS 과매도반등 / SOXL 과매수하락)에 대해서만 기존 2봉 확인 적용
    # ------------------------------------------------------------------
    block_held_side_bounce = bool(
        LIVE_CONFIG.get("USA_RSI2_BLOCK_HELD_SIDE_BOUNCE", True)
    )
    blocked_bounce = (
        block_held_side_bounce
        and ((state == "BEARISH" and raw_source == "SOXL_BOUNCE")
             or (state == "BULLISH" and raw_source == "SOXS_DROP"))
    )

    if blocked_bounce:
        hold_source = "SOXL 과매도반등" if raw_source == "SOXL_BOUNCE" else "SOXS 과매수하락"
        raw_direction = "NEUTRAL"
        raw_reason += f" | 보유방향 반대 단순신호 차단({hold_source})"
        raw_source = "BLOCKED_HELD_SIDE_BOUNCE"

    # ------------------------------------------------------------------
    # ★ USA RSI2 과민반응 방지
    #   - 같은 5분봉 반복 호출은 1회로만 인정
    #   - 서로 다른 완료 5분봉 2개에서 후보가 유지될 때 확정
    #   - 보유방향 반대 단순신호는 위에서 차단
    #   - 별도의 시간 쿨다운은 사용하지 않음
    # ------------------------------------------------------------------
    confirm_bars = max(2, int(LIVE_CONFIG.get("USA_RSI2_CONFIRM", 2) or 2))

    try:
        current_bar_key = str(rsi5.index[-1])
    except Exception:
        current_bar_key = str(len(rsi5))

    state = str(LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")).upper()
    candidate = LIVE_CONFIG.get("_USA_RSI2_CANDIDATE")
    candidate_bar = LIVE_CONFIG.get("_USA_RSI2_CANDIDATE_BAR")
    candidate_count = int(LIVE_CONFIG.get("_USA_RSI2_CANDIDATE_COUNT", 0) or 0)
    now_ts = time.time()

    direction = state if state in ("BULLISH", "BEARISH") else "NEUTRAL"

    if raw_direction in ("BULLISH", "BEARISH"):
        # ------------------------------------------------------------------
        # 같은 방향 신호는 즉시 유지/반영.
        # 실제 포지션을 뒤집는 "반대방향 전환"만 2개의 서로 다른
        # 완료 5분봉에서 연속 확인되어야 확정한다.
        # ------------------------------------------------------------------
        if state in ("BULLISH", "BEARISH") and raw_direction == state:
            direction = state
            candidate = None
            candidate_bar = None
            candidate_count = 0
            LIVE_CONFIG["_USA_RSI2_CANDIDATE"] = None
            LIVE_CONFIG["_USA_RSI2_CANDIDATE_BAR"] = None
            LIVE_CONFIG["_USA_RSI2_CANDIDATE_COUNT"] = 0
            reason = f"{raw_reason} | 현재방향 유지"

        else:
            # NEUTRAL에서 새 방향을 잡는 경우와 기존 방향의 반대 전환은
            # 모두 2개의 서로 다른 완료 5분봉으로 확인한다.
            if candidate != raw_direction:
                candidate = raw_direction
                candidate_bar = current_bar_key
                candidate_count = 1
            elif candidate_bar != current_bar_key:
                candidate_bar = current_bar_key
                candidate_count += 1

            LIVE_CONFIG["_USA_RSI2_CANDIDATE"] = candidate
            LIVE_CONFIG["_USA_RSI2_CANDIDATE_BAR"] = candidate_bar
            LIVE_CONFIG["_USA_RSI2_CANDIDATE_COUNT"] = candidate_count

            if candidate_count >= confirm_bars:
                direction = raw_direction
                if state in ("BULLISH", "BEARISH") and raw_direction != state:
                    reason = f"{raw_reason} | 반대전환 {confirm_bars}개 완료 5분봉 확인"
                else:
                    reason = f"{raw_reason} | RSI2 {confirm_bars}개 완료 5분봉 확인"
            else:
                direction = state if state in ("BULLISH", "BEARISH") else "NEUTRAL"
                reason = f"{raw_reason} | 반대전환 후보 {candidate_count}/{confirm_bars}봉" if state in ("BULLISH", "BEARISH") and raw_direction != state else f"{raw_reason} | RSI2 후보 {candidate_count}/{confirm_bars}봉"
    else:
        # RAW 신호가 없어도 기존 방향은 유지한다.
        # 단, 명확한 평균회귀 완료에서만 NEUTRAL.
        if state == "BULLISH" and np.isfinite(curr) and curr >= exit_rsi:
            direction = "NEUTRAL"
            reason += f" | 평균회귀 완료 RSI>={exit_rsi:g}"
            candidate = None
            candidate_bar = None
            candidate_count = 0
        elif state == "BEARISH" and np.isfinite(curr) and curr <= (100.0 - exit_rsi):
            direction = "NEUTRAL"
            reason += f" | 평균회귀 완료 RSI<={100.0-exit_rsi:g}"
            candidate = None
            candidate_bar = None
            candidate_count = 0

    # 확정 전환 시각 기록 + 후보 초기화
    if direction in ("BULLISH", "BEARISH") and direction != state:
        LIVE_CONFIG["_USA_RSI2_CANDIDATE"] = None
        LIVE_CONFIG["_USA_RSI2_CANDIDATE_BAR"] = None
        LIVE_CONFIG["_USA_RSI2_CANDIDATE_COUNT"] = 0

    LIVE_CONFIG["RSI2_VALUE_USA"] = curr if np.isfinite(curr) else None
    LIVE_CONFIG["RSI2_PREV_USA"] = prev if np.isfinite(prev) else None
    LIVE_CONFIG["RSI2_INV_VALUE_USA"] = inv_curr if np.isfinite(inv_curr) else None
    LIVE_CONFIG["RSI2_INV_PREV_USA"] = inv_prev if np.isfinite(inv_prev) else None
    LIVE_CONFIG["RSI2_EXIT_VALUE_USA"] = exit_rsi
    LIVE_CONFIG["RSI2_MAX_HOLD_USA"] = max_hold
    LIVE_CONFIG["RSI2_STOP_ATR_USA"] = stop_atr
    LIVE_CONFIG["RSI2_CONFIRM_USA"] = confirm

    return {
        "MARKET_STATE": "RSI2",
        "TREND_DIRECTION": direction,
        "RSI2": curr if np.isfinite(curr) else None,
        "RSI2_PREV": prev if np.isfinite(prev) else None,
        "RSI2_SOXS": inv_curr if np.isfinite(inv_curr) else None,
        "RSI2_SOXS_PREV": inv_prev if np.isfinite(inv_prev) else None,
        "REASON": reason,
    }


def master_quant_engine(df: pd.DataFrame) -> dict:
    """[MAIN] KAMA+ADX 기반 스위칭 엔진

    BULLISH = 레버리지 / BEARISH = 인버스 / NEUTRAL = 유지

    ENGINE_TYPE:
      - "KAMA_ADX" → 기본 엔진
    """
    engine_type = resolve_engine_type(
        LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    )

    LIVE_CONFIG["RESOLVED_ENGINE"] = engine_type

    if df is None or len(df) < 2:
        return {
            "MARKET_STATE": "KAMA_ADX",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ 데이터 부족",
        }

    df = drop_forming_bar(df)

    price_col = next(
        (
            c
            for c in [
                "stck_prpr",
                "close",
            ]
            if c in df.columns
        ),
        None,
    )

    if not price_col:
        return {
            "MARKET_STATE": "KAMA_ADX",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ 종가 컬럼 없음",
        }

    # =========================================================
    # ★ 시장 모드
    # =========================================================
    market_mode = str(
        LIVE_CONFIG.get(
            "CURRENT_MODE",
            "KOR",
        )
    ).upper().strip()

    # =========================================================
    # ★ USA 전용 RSI2 엔진은 KAMA+ADX 데이터 조건을 타지 않음
    #
    # 이전 구조에서는 여기보다 앞에서 KAMA20 + ADX14의 최소 22봉을
    # 먼저 검사했기 때문에, 미국장 시작 후 22개 1분봉이 쌓일 때까지
    # RSI2 엔진 자체가 실행되지 않았다.
    # USA는 RSI2 전용이므로 KAMA/ADX 준비 상태와 완전히 분리한다.
    # =========================================================
    if market_mode == "USA" and str(LIVE_CONFIG.get("USA_ENGINE_TYPE", "RSI2")).upper() == "RSI2":
        return calculate_usa_rsi2_signal(
            df,
            LIVE_CONFIG.get("USA_RSI2_DF_INV"),
        )

    # =========================================================
    # ★ KOR KAMA + ADX 엔진 준비
    # =========================================================
    closes = pd.to_numeric(
        df[price_col],
        errors="coerce",
    ).dropna()

    period = int(LIVE_CONFIG.get("KAMA_PERIOD", 15) or 15)
    adx_period = int(LIVE_CONFIG.get("ADX_PERIOD", 14) or 14)
    adx_threshold = float(LIVE_CONFIG.get("ADX_THRESHOLD", 20.0) or 20.0)

    # ★ KOR 첫 신호 준비봉을 22봉으로 고정
    # KAMA/ADX 계산에 필요한 최소봉보다 여유 있게 확보한 뒤 첫 자동매매를 시작한다.
    kor_min_bars = max(22, period + 2, adx_period + 2)

    if len(closes) < kor_min_bars:
        return {
            "MARKET_STATE": "KAMA_ADX",
            "TREND_DIRECTION": LIVE_CONFIG.get(
                "TREND_DIRECTION",
                "NEUTRAL",
            ),
            "REASON": (
                f"⚠️ KAMA+ADX 데이터 부족 "
                f"(필요: {kor_min_bars}봉, 현재: {len(closes)}봉)"
            ),
        }

    # =========================================================
    # ★ 시장별 실제 시간대 사용
    #
    # KOR → 한국시간
    # USA → 뉴욕시간
    # =========================================================
    if market_mode == "USA":
        now = datetime.now(
            ZoneInfo("America/New_York")
        )
    else:
        now = datetime.now(
            ZoneInfo("Asia/Seoul")
        )

    # =========================================================
    # 시초 관망
    # KOR: 시간 기반 가드 없음. 22봉 준비 조건 이후 바로 판정 가능.
    # USA: RSI2 전용이므로 여기까지 오지 않음.
    # =========================================================
    if is_session_open_quiet(market_mode):
        LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
        LIVE_CONFIG["PENDING_SIGNAL"] = None
        LIVE_CONFIG["PENDING_COUNT"] = 0
        LIVE_CONFIG["PENDING_BAR_KEY"] = None

        qmin = int(
            LIVE_CONFIG.get(
                "OPEN_QUIET_MINUTES",
                10,
            )
            or 10
        )

        log_to_file(
            f"🔍 [KAMA_ADX] 시초 {qmin}분 관망 "
            f"— 신호 NEUTRAL, 자동매매 없음"
        )

        return {
            "MARKET_STATE": (
                f"KAMA_ADX_{market_mode}"
            ),
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": (
                f"⏳ 시초 {qmin}분 관망 "
                f"(거래 없음)"
            ),
        }

    # =========================================================
    # 시초 판정
    # =========================================================
    is_market_opening = (
        market_mode == "KOR"
        and now.hour == 9
        and now.minute < 5
    )

    prev_signal = (
        "NEUTRAL"
        if is_market_opening
        else LIVE_CONFIG.get(
            "TREND_DIRECTION",
            "NEUTRAL",
        )
    )

    if prev_signal not in [
        "BULLISH",
        "BEARISH",
        "NEUTRAL",
    ]:
        prev_signal = "NEUTRAL"

    # =========================================================
    # KAMA + ADX
    # =========================================================
    kama_line, trend, adx_series, plus_di, minus_di = calculate_kama_adx(
        df,
        kama_period=period,
        fast=int(LIVE_CONFIG.get("KAMA_FAST", 2) or 2),
        slow=int(LIVE_CONFIG.get("KAMA_SLOW", 30) or 30),
        adx_period=adx_period,
        adx_threshold=adx_threshold,
    )

    if kama_line is None or trend is None:
        return {
            "MARKET_STATE": "KAMA_ADX",
            "TREND_DIRECTION": prev_signal,
            "REASON": "⚠️ KAMA+ADX 계산 실패",
        }

    # 기존 변수명은 하위 시트/로그 호환을 위해 유지하고 실제 값은 KAMA를 사용한다.
    st_line = kama_line

    # =========================================================
    # 현재 가격 / 변화율
    # =========================================================
    c_now = float(
        closes.iloc[-1]
    )

    c_prev = float(
        closes.iloc[-2]
    )

    change_1m = (
        ((c_now - c_prev) / c_prev) * 100.0
        if c_prev != 0
        else 0.0
    )

    c5 = (
        float(closes.iloc[-6])
        if len(closes) >= 6
        else c_prev
    )

    change_5m = (
        ((c_now - c5) / c5) * 100.0
        if c5
        else 0.0
    )

    c_open = float(
        closes.iloc[0]
    )

    change_from_open = (
        ((c_now - c_open) / c_open) * 100.0
        if c_open
        else 0.0
    )

    session_high = (
        float(closes.max())
        if len(closes)
        else c_now
    )

    session_low = (
        float(closes.min())
        if len(closes)
        else c_now
    )

    bounce_from_low = (
        ((c_now - session_low) / session_low)
        * 100.0
        if session_low
        else 0.0
    )

    # =========================================================
    # KAMA+ADX 상태
    # =========================================================
    curr_trend = (
        int(trend.iloc[-1])
        if pd.notna(trend.iloc[-1])
        else 0
    )

    prev_trend = (
        int(trend.iloc[-2])
        if len(trend) >= 2
        and pd.notna(trend.iloc[-2])
        else curr_trend
    )

    st_val = (
        float(st_line.iloc[-1])
        if pd.notna(st_line.iloc[-1])
        else c_now
    )

    st_gap = c_now - st_val

    adx_now = float(adx_series.iloc[-1]) if adx_series is not None and pd.notna(adx_series.iloc[-1]) else 0.0
    plus_di_now = float(plus_di.iloc[-1]) if plus_di is not None and pd.notna(plus_di.iloc[-1]) else 0.0
    minus_di_now = float(minus_di.iloc[-1]) if minus_di is not None and pd.notna(minus_di.iloc[-1]) else 0.0
    LIVE_CONFIG["KAMA_VALUE"] = st_val
    LIVE_CONFIG["ADX_VALUE"] = adx_now
    LIVE_CONFIG["PLUS_DI"] = plus_di_now
    LIVE_CONFIG["MINUS_DI"] = minus_di_now
    LIVE_CONFIG["KAMA_GAP_PCT"] = ((c_now - st_val) / c_now * 100.0) if c_now else 0.0

    # =========================================================
    # ★ EARLY BEARISH
    #
    # 반드시 KOR에서만 작동
    # =========================================================
    early_bearish = False
    early_bearish_reason = ""

    if (
        bool(
            LIVE_CONFIG.get(
                "EARLY_BEARISH_ENABLED",
                True,
            )
        )
        and market_mode == "KOR"
        and prev_signal == "BULLISH"
        and curr_trend == 1
        and len(closes) >= 6
    ):
        drop_1m_th = abs(
            float(
                LIVE_CONFIG.get(
                    "EARLY_BEARISH_DROP_1M",
                    0.18,
                )
                or 0.18
            )
        )

        drop_5m_th = abs(
            float(
                LIVE_CONFIG.get(
                    "EARLY_BEARISH_DROP_5M",
                    0.30,
                )
                or 0.30
            )
        )

        peak_lb = max(
            30,
            int(
                LIVE_CONFIG.get(
                    "EARLY_BEARISH_PEAK_LOOKBACK",
                    90,
                )
                or 90
            ),
        )

        peak_drop_th = abs(
            float(
                LIVE_CONFIG.get(
                    "EARLY_BEARISH_PEAK_DROP",
                    0.35,
                )
                or 0.35
            )
        )

        if "stck_hgpr" in df.columns:
            highs = pd.to_numeric(
                df["stck_hgpr"],
                errors="coerce",
            ).dropna()

        elif "high" in df.columns:
            highs = pd.to_numeric(
                df["high"],
                errors="coerce",
            ).dropna()

        else:
            highs = closes

        recent_peak = (
            float(
                highs.tail(
                    min(
                        len(highs),
                        peak_lb,
                    )
                ).max()
            )
            if len(highs)
            else c_now
        )

        peak_drop = (
            (
                (c_now - recent_peak)
                / recent_peak
            )
            * 100.0
            if recent_peak != 0
            else 0.0
        )

        ma5_now = float(
            closes.tail(5).mean()
        )

        ma5_prev = float(
            closes.iloc[-6:-1].mean()
        )

        ma5_down = (
            ma5_now < ma5_prev
        )

        below_ma5 = (
            c_now < ma5_now
        )

        cond_fast = (
            change_5m <= -drop_5m_th
            or (
                change_1m <= -drop_1m_th
                and change_5m
                <= -(drop_5m_th * 0.5)
            )
        )

        cond_peak = (
            peak_drop <= -peak_drop_th
            and (
                ma5_down
                or change_5m < 0
            )
        )

        cond_ma = (
            bool(
                LIVE_CONFIG.get(
                    "EARLY_BEARISH_MA_CONFIRM",
                    True,
                )
            )
            and below_ma5
            and ma5_down
            and change_5m <= -drop_5m_th
        )

        if (
            cond_fast
            or cond_peak
            or cond_ma
        ):
            early_bearish = True

            reasons = []

            if cond_fast:
                reasons.append(
                    f"1분 {change_1m:+.3f}%/"
                    f"5분 {change_5m:+.3f}%"
                )

            if cond_peak:
                reasons.append(
                    f"고점대비 {peak_drop:+.3f}%"
                )

            if cond_ma:
                reasons.append(
                    "MA5 하향/가격<MA5"
                )

            early_bearish_reason = (
                " | ".join(reasons)
            )

    # =========================================================
    # MA20 + 마진
    # =========================================================
    ma20_bear = False
    ma20_bull = False

    if (
        bool(
            LIVE_CONFIG.get(
                "MA20_FILTER_ENABLED",
                True,
            )
        )
        and len(closes) >= 26
    ):
        n = max(
            10,
            int(
                LIVE_CONFIG.get(
                    "MA20_PERIOD",
                    20,
                )
                or 20
            ),
        )

        ma20_now = float(
            closes.iloc[-n:].mean()
        )

        ma20_prev = float(
            closes.iloc[-n - 5:-5].mean()
        )

        slope_pct = (
            ((ma20_now / ma20_prev) - 1.0)
            * 100.0
            if ma20_prev
            else 0.0
        )

        dist_pct = (
            ((c_now / ma20_now) - 1.0)
            * 100.0
            if ma20_now
            else 0.0
        )

        if market_mode == "USA":
            px_m = abs(
                float(
                    LIVE_CONFIG.get(
                        "MA20_PRICE_MARGIN_PCT_USA",
                        0.80,
                    )
                    or 0.80
                )
            )

            sl_m = abs(
                float(
                    LIVE_CONFIG.get(
                        "MA20_SLOPE_MARGIN_PCT_USA",
                        0.25,
                    )
                    or 0.25
                )
            )

            peak_need = abs(
                float(
                    LIVE_CONFIG.get(
                        "MA20_PEAK_DROP_PCT_USA",
                        1.20,
                    )
                    or 1.20
                )
            )

            early_5m = abs(
                float(
                    LIVE_CONFIG.get(
                        "MA20_EARLY_5M_USA",
                        0.50,
                    )
                    or 0.50
                )
            )

        else:
            px_m = abs(
                float(
                    LIVE_CONFIG.get(
                        "MA20_PRICE_MARGIN_PCT",
                        0.13,
                    )
                    or 0.13
                )
            )

            sl_m = abs(
                float(
                    LIVE_CONFIG.get(
                        "MA20_SLOPE_MARGIN_PCT",
                        0.05,
                    )
                    or 0.05
                )
            )

            peak_need = abs(
                float(
                    LIVE_CONFIG.get(
                        "MA20_PEAK_DROP_PCT",
                        0.40,
                    )
                    or 0.40
                )
            )

            early_5m = 0.40

        sess_drop = (
            ((c_now / session_high) - 1.0)
            * 100.0
            if session_high
            else 0.0
        )

        if (
            dist_pct <= -px_m
            and slope_pct <= -sl_m
        ):
            ma20_bear = True

        if (
            sess_drop <= -peak_need
            and slope_pct <= -sl_m
            and dist_pct < 0
        ):
            ma20_bear = True

        if (
            dist_pct >= px_m
            and slope_pct >= sl_m
        ):
            ma20_bull = True

        LIVE_CONFIG["MA20_VALUE"] = ma20_now
        LIVE_CONFIG["MA20_DIST_PCT"] = dist_pct
        LIVE_CONFIG["MA20_SLOPE_PCT"] = slope_pct

        # =====================================================
        # ★ MA20 EARLY BEARISH도 KOR에서만 허용
        # =====================================================
        if (
            market_mode == "KOR"
            and ma20_bear
            and prev_signal == "BULLISH"
            and change_5m <= -early_5m
        ):
            early_bearish = True

            extra_r = (
                f"MA20 {ma20_now:.0f} "
                f"거리{dist_pct:+.2f}% "
                f"기울기{slope_pct:+.2f}%"
            )

            early_bearish_reason = (
                f"{early_bearish_reason} | {extra_r}"
                if early_bearish_reason
                else extra_r
            )

    # =========================================================
    # 반등 눌림 보호
    # =========================================================
    hold_low = abs(
        float(
            LIVE_CONFIG.get(
                "EARLY_BULL_HOLD_LOW_PCT",
                1.20,
            )
            or 1.20
        )
    )

    recovered = (
        bounce_from_low >= hold_low
        and change_5m > -0.40
    )

    if early_bearish and (
        (
            change_from_open >= 0.40
            and not (
                ma20_bear
                and change_5m <= -0.40
            )
        )
        or recovered
    ):
        log_to_file(
            f"ℹ️ [EARLY] 반등 눌림 무시 "
            f"시초대비={change_from_open:+.2f}% "
            f"저점대비={bounce_from_low:+.2f}% "
            f"5분={change_5m:+.2f}% "
            f"MA20d={LIVE_CONFIG.get('MA20_DIST_PCT')}"
        )

        early_bearish = False
        early_bearish_reason = ""

    # =========================================================
    # EARLY BULLISH
    # =========================================================
    early_bullish = False
    early_bullish_reason = ""

    dist_now = float(
        LIVE_CONFIG.get(
            "MA20_DIST_PCT",
            0,
        )
        or 0
    )

    slope_now = float(
        LIVE_CONFIG.get(
            "MA20_SLOPE_PCT",
            0,
        )
        or 0
    )

    if (
        prev_signal == "BEARISH"
        and market_mode == "KOR"
    ):
        if ma20_bull:
            early_bullish = True
            early_bullish_reason = (
                f"MA20 위 우상향 "
                f"거리{dist_now:+.2f}% "
                f"기울기{slope_now:+.2f}%"
            )

        elif (
            change_from_open >= 0.40
            and dist_now > 0
            and slope_now >= 0
        ):
            early_bullish = True
            early_bullish_reason = (
                f"시초대비 {change_from_open:+.2f}% "
                f"MA20위 거리{dist_now:+.2f}%"
            )

        elif (
            change_from_open >= 0.40
            and c_now >= session_high * 0.997
        ):
            early_bullish = True
            early_bullish_reason = (
                f"시초대비 {change_from_open:+.2f}% "
                f"당일고점권"
            )

        if early_bullish:
            LIVE_CONFIG["EARLY_BULL_LOCK"] = True

        elif (
            LIVE_CONFIG.get(
                "EARLY_BULL_LOCK"
            )
            and dist_now > 0
            and not ma20_bear
        ):
            early_bullish = True
            early_bullish_reason = (
                "MA20 위 상승복원 유지"
            )

        elif (
            LIVE_CONFIG.get(
                "EARLY_BULL_LOCK"
            )
            and bounce_from_low >= hold_low
            and change_5m > -0.40
            and not ma20_bear
        ):
            early_bullish = True
            early_bullish_reason = (
                f"저점대비 "
                f"{bounce_from_low:+.2f}% "
                f"반등 유지"
            )

        if (
            ma20_bear
            and change_5m <= -0.40
        ):
            LIVE_CONFIG[
                "EARLY_BULL_LOCK"
            ] = False

    # =========================================================
    # RAW SIGNAL
    # =========================================================
    if curr_trend == 1:
        raw_signal = "BULLISH"

    elif curr_trend == -1:
        raw_signal = "BEARISH"

    else:
        # ★ KAMA 반대편에 있는 경우 이전 방향을 그대로 재사용하지 않는다.
        # ADX/DI가 아직 확정 조건을 만들지 못한 구간은 NORMAL 6봉 확인으로 보낸다.
        # 방향 자체는 현재 가격이 KAMA 위/아래 어느 쪽인지에 맞춘다.
        if c_now > st_val:
            raw_signal = "BULLISH"
        elif c_now < st_val:
            raw_signal = "BEARISH"
        else:
            raw_signal = prev_signal

    if early_bearish:
        raw_signal = "BEARISH"

    elif early_bullish:
        raw_signal = "BULLISH"

    # 필터(AUTO-SR/MIN-FLIP/COOLDOWN)에서 raw_signal이 덮어써지기 전에
    # 확정 직후 실패 보호용 원시 방향을 보관한다.
    initial_raw_signal = str(raw_signal or prev_signal).upper().strip()

    # =========================================================
    # RAW REASON
    # =========================================================
    if curr_trend != prev_trend:

        if curr_trend == 1:
            raw_reason = (
                f"🚀 [KAMA 상승전환] "
                f"KAMA={st_val:.2f} "
                f"gap={st_gap:+.2f} "
                f"1봉={change_1m:+.3f}%"
            )

        else:
            raw_reason = (
                f"💧 [KAMA 하락전환] "
                f"KAMA={st_val:.2f} "
                f"gap={st_gap:+.2f} "
                f"1봉={change_1m:+.3f}%"
            )

    else:

        if curr_trend == 1:
            raw_reason = (
                f"🚀 [KAMA 상승유지] "
                f"KAMA={st_val:.2f} "
                f"gap={st_gap:+.2f} "
                f"1봉={change_1m:+.3f}%"
            )

        elif curr_trend == -1:
            raw_reason = (
                f"🛡️ [KAMA 하락유지] "
                f"KAMA={st_val:.2f} "
                f"gap={st_gap:+.2f} "
                f"1봉={change_1m:+.3f}%"
            )

        else:
            side_label = "위" if c_now > st_val else "아래" if c_now < st_val else "동일"
            raw_reason = (
                f"⏳ [KAMA 대기] 가격이 KAMA {side_label} "
                f"KAMA={st_val:.2f} "
                f"gap={st_gap:+.2f} "
                f"1봉={change_1m:+.3f}%"
            )

    if early_bearish:
        raw_reason = (
            f"⚠️ [EARLY BEARISH] "
            f"{early_bearish_reason} "
            f"→ KAMA+ADX보다 선행 "
            f"하락감지"
        )

    elif early_bullish:
        raw_reason = (
            f"🚀 [EARLY BULLISH] "
            f"{early_bullish_reason} "
            f"→ KAMA+ADX보다 선행 "
            f"상승감지"
        )

    # =========================================================
    # ★ AUTO-SR 계산
    # =========================================================
    auto_sr = {}

    if LIVE_CONFIG.get(
        "AUTO_SR_ENABLED",
        True,
    ):
        try:
            auto_sr = (
                detect_auto_support_resistance(
                    df,
                    price_col=price_col,
                )
                or {}
            )

            if not isinstance(
                auto_sr,
                dict,
            ):
                auto_sr = {}

        except Exception as e:
            auto_sr = {}

            log_to_file(
                f"⚠️ [AUTO-SR] 계산 실패 "
                f"→ 기본 추세 로직 유지: {e}"
            )

    # =========================================================
    # AUTO-SR 전환 필터
    # =========================================================
    auto_sr_block = float(
        LIVE_CONFIG.get(
            "AUTO_SR_BLOCK_PCT",
            0.12,
        )
        or 0.12
    )

    if LIVE_CONFIG.get(
        "AUTO_SR_ENABLED",
        True,
    ):

        # -----------------------------------------------------
        # BULLISH → 저항선 차단
        # -----------------------------------------------------
        if (
            raw_signal == "BULLISH"
            and prev_signal == "BEARISH"
            and auto_sr.get(
                "resistance"
            ) is not None
            and auto_sr.get(
                "resistance_distance_pct"
            ) is not None
            and 0.0 < float(
                auto_sr[
                    "resistance_distance_pct"
                ]
            ) <= auto_sr_block
            and not auto_sr.get(
                "resistance_break",
                False,
            )
            and not early_bullish
            and change_from_open < 0.30
            and change_5m < 0.15
            and c_now < session_high * 0.998
            # ★ 이미 진행 중인 BULLISH 확인 후보는 AUTO-SR로 취소하지 않는다.
            # 확인봉 수는 실제 KAMA 방향이 유지되는 동안 계속 누적한다.
            and not (
                market_mode == "KOR"
                and LIVE_CONFIG.get("PENDING_SIGNAL") == "BULLISH"
                and int(LIVE_CONFIG.get("PENDING_COUNT", 0) or 0) > 0
            )
        ):
            raw_signal = prev_signal

            raw_reason = (
                f"⛔ AUTO 저항선 "
                f"{float(auto_sr['resistance']):.2f} "
                f"(거리 "
                f"{float(auto_sr['resistance_distance_pct']):.3f}%) "
                f"앞 → 상승전환 대기 | "
                f"{raw_reason}"
            )

        # -----------------------------------------------------
        # BEARISH → 지지선 차단
        #
        # ★ EARLY BEARISH는 차단하지 않음
        # -----------------------------------------------------
        elif (
            raw_signal == "BEARISH"
            and prev_signal == "BULLISH"
            and curr_trend != -1
            and not early_bearish
            and auto_sr.get(
                "support"
            ) is not None
            and auto_sr.get(
                "support_distance_pct"
            ) is not None
            and 0.0 < float(
                auto_sr[
                    "support_distance_pct"
                ]
            ) <= auto_sr_block
            and not auto_sr.get(
                "support_break",
                False,
            )
            # ★ 이미 진행 중인 BEARISH 확인 후보는 AUTO-SR로 취소하지 않는다.
            and not (
                market_mode == "KOR"
                and LIVE_CONFIG.get("PENDING_SIGNAL") == "BEARISH"
                and int(LIVE_CONFIG.get("PENDING_COUNT", 0) or 0) > 0
            )
        ):
            raw_signal = prev_signal

            raw_reason = (
                f"⛔ AUTO 지지선 "
                f"{float(auto_sr['support']):.2f} "
                f"(거리 "
                f"{float(auto_sr['support_distance_pct']):.3f}%) "
                f"위 → 하락전환 대기 | "
                f"{raw_reason}"
            )

    # =========================================================
    # BAR KEY
    # =========================================================
    if "stck_cntg_hour" in df.columns:
        bar_key = str(
            df["stck_cntg_hour"].iloc[-1]
        )

    elif "minute_key" in df.columns:
        bar_key = str(
            df["minute_key"].iloc[-1]
        )

    else:
        bar_key = now.strftime(
            "%Y%m%d%H%M"
        )

    # =========================================================
    # KOR OPEN
    # =========================================================
    kor_open = (
        market_mode == "KOR"
        and now.hour == 9
        and now.minute < 20
    )

    # =========================================================
    # ★ KOR 장후반 보호
    # 14:30 이후에는 신규 전환을 좀 더 보수적으로 보고,
    # 15:10 이후에는 NEUTRAL 상태에서의 신규 진입을 막는다.
    # 기존 보유 방향의 반전/청산 후보는 허용한다.
    # =========================================================
    kor_minute_of_day = now.hour * 60 + now.minute
    kor_late_guard = (
        market_mode == "KOR"
        and kor_minute_of_day >= int(
            LIVE_CONFIG.get(
                "KOR_LATE_SESSION_GUARD_START_MIN",
                14 * 60 + 30,
            )
            or (14 * 60 + 30)
        )
    )
    kor_entry_cutoff = (
        market_mode == "KOR"
        and kor_minute_of_day >= int(
            LIVE_CONFIG.get(
                "KOR_LATE_SESSION_ENTRY_CUTOFF_MIN",
                15 * 60 + 10,
            )
            or (15 * 60 + 10)
        )
    )

    # =========================================================
    # MIN FLIP
    # =========================================================
    if market_mode == "USA":

        # USA는 1분 변화율보다
        # "가격이 KAMA+ADX에서 얼마나 떨어졌는가"를 우선한다.
        min_flip = float(
            LIVE_CONFIG.get(
                "SUPER_TREND_MIN_FLIP_USA",
                0.20,
            )
            or 0.20
        )

        # ★ USA 전용 KAMA+ADX 최소 이격률(%)
        # 예: 현재가 103.00, ST 102.64 → 약 +0.35%
        # 0.35% 미만은 사용하지 않음.
        # Google Sheet에 기존 0.20%가 남아 있어도 0.35%를 강제한다.
        kama_gap_pct_min = max(
            0.35,
            abs(
                float(
                    LIVE_CONFIG.get(
                        "KAMA_GAP_PCT_USA",
                        0.35,
                    )
                    or 0.35
                )
            ),
        )

        # ★ 강한 급락/급등은 확인 봉/쿨다운보다 우선
        strong_drop_5m = abs(
            float(
                LIVE_CONFIG.get(
                    "KAMA_STRONG_DROP_5M_USA",
                    0.70,
                )
                or 0.70
            )
        )
        strong_rise_5m = abs(
            float(
                LIVE_CONFIG.get(
                    "KAMA_STRONG_RISE_5M_USA",
                    0.70,
                )
                or 0.70
            )
        )

    elif kor_open:

        min_flip = float(
            LIVE_CONFIG.get(
                "SUPER_TREND_MIN_FLIP_KOR_OPEN",
                0.08,
            )
            or 0.25
        )

    else:

        min_flip = float(
            LIVE_CONFIG.get(
                "SUPER_TREND_MIN_FLIP_KOR",
                0.08,
            )
            or 0.20
        )

        kama_gap_pct_min = 0.0
        strong_drop_5m = 0.0
        strong_rise_5m = 0.0

    # =========================================================
    # COOLDOWN
    # =========================================================
    cooldown_sec = int(
        LIVE_CONFIG.get(
            "KAMA_COOLDOWN_SEC",
            1800,
        )
        or 1800
    )

    # ★ USA는 긴 40분 강제 쿨다운을 제거한다.
    # 현재 USA는 이미 6개 완료봉 확인을 적용하고 있으므로
    # 추가로 30~40분을 막으면 실제 스위칭이 지나치게 늦어진다.
    #
    # 기본값: 300초(5분)
    # 필요하면 LIVE_CONFIG의
    # KAMA_COOLDOWN_SEC_USA 값으로 조정한다.
    # 단, 너무 짧은 값은 피하기 위해 최소 180초(3분)만 허용한다.
    if market_mode == "USA":
        cooldown_sec = max(
            180,
            int(
                LIVE_CONFIG.get(
                    "KAMA_COOLDOWN_SEC_USA",
                    300,
                )
                or 300
            ),
        )

    # 현재 실제 적용되는 USA/KOR 쿨다운을 상태로 남긴다.
    LIVE_CONFIG["KAMA_COOLDOWN_ACTIVE_SEC"] = cooldown_sec

    last_flip_ts = float(
        LIVE_CONFIG.get(
            "ST_FLIP_TS",
            0,
        )
        or 0
    )

    in_cooldown = (
        cooldown_sec > 0
        and last_flip_ts > 0
        and (
            time.time()
            - last_flip_ts
        ) < cooldown_sec
    )

    # =========================================================
    # ★ USA FLIP FILTER
    #
    # 데이터 검증 기준(2026-08-26~2026-09-14 SOXL 1분봉):
    #   gap 0.35% + 6봉 확인 + 40분 cooldown 조합이
    #   반복 반전 억제와 누적수익/MDD의 균형이 가장 우수했음.
    #
    # 주의: SOXS 데이터가 같은 기간 충분하지 않아,
    # 실제 SOXL↔SOXS 주문손익이 아닌 SOXL 방향성 long/short proxy로 비교함.
    # =========================================================
    # ★ USA FLIP FILTER
    #
    # 기존에는 가격이 KAMA를 아주 조금만 넘고 5분 변화가 0 이상/이하이면
    # st_flip_confirmed=True가 되어 MIN_FLIP을 사실상 우회했다.
    # 이 때문에 횡보장에서 BULLISH/BEARISH가 너무 자주 뒤집혔다.
    #
    # USA에서는:
    #   1) 가격이 ST 반대편에 있어야 하고
    #   2) ST와 최소 0.20% 이상 이격되어야 하며
    #   3) MA20 반대 신호가 아니어야 한다.
    #
    # 단, 강한 급락/급등은 예외로 즉시 후보를 허용한다.
    # =========================================================
    gap_pct = (
        (c_now - st_val) / c_now * 100.0
        if c_now
        else 0.0
    )

    strong_bear_flip = (
        market_mode == "USA"
        and raw_signal == "BEARISH"
        and curr_trend == -1
        and gap_pct <= -max(kama_gap_pct_min * 0.75, 0.15)
        and change_5m <= -strong_drop_5m
    )

    strong_bull_flip = (
        market_mode == "USA"
        and raw_signal == "BULLISH"
        and curr_trend == 1
        and gap_pct >= max(kama_gap_pct_min * 0.75, 0.15)
        and change_5m >= strong_rise_5m
    )

    if market_mode == "USA":
        st_flip_confirmed = (
            strong_bear_flip
            or strong_bull_flip
            or (
                raw_signal == "BEARISH"
                and curr_trend == -1
                and gap_pct <= -kama_gap_pct_min
                and not ma20_bull
            )
            or (
                raw_signal == "BULLISH"
                and curr_trend == 1
                and gap_pct >= kama_gap_pct_min
                and not ma20_bear
            )
        )
    else:
        # KOR 기존 동작 유지
        st_flip_confirmed = (
            (
                raw_signal == "BEARISH"
                and curr_trend == -1
                and c_now < st_val
                and change_5m <= 0
            )
            or (
                raw_signal == "BULLISH"
                and curr_trend == 1
                and c_now > st_val
                and change_5m >= 0
            )
        )

    # =========================================================
    # MIN FLIP / COOLDOWN
    # =========================================================
    if prev_signal != "NEUTRAL":

        if market_mode == "USA":
            # -----------------------------------------------------
            # ★ USA는 1봉 변화율로 전환을 판단하지 않는다.
            # 횡보장에서 0.01~0.10%의 작은 봉 때문에 방향이 뒤집히는
            # 문제를 막기 위해 KAMA 이격률을 기준으로 한다.
            # -----------------------------------------------------
            insufficient_gap = (
                raw_signal != prev_signal
                and not strong_bear_flip
                and not strong_bull_flip
                and (
                    (raw_signal == "BEARISH" and gap_pct > -kama_gap_pct_min)
                    or
                    (raw_signal == "BULLISH" and gap_pct < kama_gap_pct_min)
                )
            )

            # MA20이 명확히 반대 방향이면 USA 전환 후보를 억제한다.
            ma20_opposes = (
                raw_signal == "BEARISH"
                and ma20_bull
                and not strong_bear_flip
            ) or (
                raw_signal == "BULLISH"
                and ma20_bear
                and not strong_bull_flip
            )

            if insufficient_gap or ma20_opposes:
                raw_signal = prev_signal

                why = (
                    f"KAMA gap={gap_pct:+.3f}% "
                    f"< {kama_gap_pct_min:.2f}%"
                    if insufficient_gap
                    else "MA20 반대방향"
                )

                raw_reason = (
                    f"⛔ USA 전환 약함: {why} "
                    f"| {raw_reason}"
                )

            elif (
                raw_signal != prev_signal
                and in_cooldown
                and not strong_bear_flip
                and not strong_bull_flip
            ):
                remain = int(
                    cooldown_sec
                    - (
                        time.time()
                        - last_flip_ts
                    )
                )

                raw_signal = prev_signal

                raw_reason = (
                    f"⛔ USA 전환 쿨다운 "
                    f"{remain}s | "
                    f"{raw_reason}"
                )

        else:
            # -----------------------------------------------------
            # KOR 전환 필터
            # -----------------------------------------------------
            # ★ 1봉 최소변화율(min_flip)로 후보를 취소하지 않는다.
            # KAMA 방향 + ADX는 이미 확보되어 있고, 실제 전환 여부는
            # 아래 3/4/6개 완료봉 확인으로 결정한다.
            #
            # 따라서 예:
            #   BEARISH → BULLISH 후보가 잡힌 뒤
            #   마지막 1분이 +0.03%라고 해서 후보를 삭제하지 않는다.
            # -----------------------------------------------------
            if (
                raw_signal != prev_signal
                and not early_bearish
                and in_cooldown
            ):
                remain = int(
                    cooldown_sec
                    - (
                        time.time()
                        - last_flip_ts
                    )
                )

                raw_signal = prev_signal

                raw_reason = (
                    f"⛔ 전환 쿨다운 "
                    f"{remain}s | "
                    f"{raw_reason}"
                )

    # =========================================================
    # ★ 15:10 이후 NEUTRAL → 신규 진입 차단
    # 기존 포지션(BULLISH/BEARISH)의 반전 후보는 계속 평가한다.
    # =========================================================
    if (
        kor_entry_cutoff
        and prev_signal == "NEUTRAL"
        and raw_signal in ("BULLISH", "BEARISH")
    ):
        raw_signal = "NEUTRAL"
        raw_reason = (
            "⏰ 15:10 이후 신규 진입 차단 | "
            + raw_reason
        )

    # =========================================================
    # ★ 동적 확인 봉 수
    #
    # KOR 일반장:
    #   - 강한 반전  → 3봉
    #   - 명확한 반전 → 4봉
    #   - 애매한 반전 → 6봉
    #   - 1봉 변화율은 후보 취소용으로 사용하지 않음
    #
    # KOR 시초(09:00~09:20): 기존 5봉 유지
    # USA: 기존 6봉 유지
    #
    # 빠른 전환은 단순히 확인봉 숫자를 낮추는 것이 아니라
    # KAMA 이격 + MA20 방향 + 5분 모멘텀이 함께 맞을 때만 허용한다.
    # 마지막 1봉의 작은 흔들림 때문에 강한 반전을 놓치지 않도록
    # 동적 확인 조건에서는 1봉 변화율을 필수조건으로 사용하지 않는다.
    # =========================================================
    if kor_open:

        base_required_count = max(
            5,
            int(
                LIVE_CONFIG.get(
                    "SIGNAL_CONFIRM_KOR_OPEN",
                    5,
                )
                or 5
            ),
        )
        LIVE_CONFIG["KOR_CONFIRM_LEVEL"] = "OPEN"
        LIVE_CONFIG["KOR_CONFIRM_REQUIRED"] = base_required_count

    elif market_mode == "USA":

        # USA 최적화값: 6개 완료봉 확인 유지
        base_required_count = max(
            6,
            int(
                LIVE_CONFIG.get(
                    "SIGNAL_CONFIRM_USA",
                    5,
                )
                or 5
            ),
        )
        LIVE_CONFIG["KOR_CONFIRM_LEVEL"] = "USA"
        LIVE_CONFIG["KOR_CONFIRM_REQUIRED"] = base_required_count

    else:
        # ---------------------------------------------------------
        # KOR 일반장 동적 확인
        # ---------------------------------------------------------
        # 강한 반전 → 3봉
        #   KAMA 이격 0.25% 이상
        #   MA20 거리 0.10% 이상 + MA20 방향 일치
        #   최근 5분 변화율 0.10% 이상
        strong_bull_confirm = (
            raw_signal == "BULLISH"
            and prev_signal == "BEARISH"
            and curr_trend == 1
            and gap_pct >= 0.25
            and dist_now >= 0.10
            and slope_now >= 0.0
            and change_5m >= 0.10
        )

        strong_bear_confirm = (
            raw_signal == "BEARISH"
            and prev_signal == "BULLISH"
            and curr_trend == -1
            and gap_pct <= -0.25
            and dist_now <= -0.10
            and slope_now <= 0.0
            and change_5m <= -0.10
        )

        # 명확한 반전 → 4봉
        # ★ 약한 4봉 반전의 오신호를 줄이기 위해 KAMA 이격을 0.18%로 상향
        #   MA20/5분 조건은 기존 0.05%를 유지한다.
        # STRONG(3봉) 조건은 별도로 더 강하게 유지한다.
        clear_gap = abs(
            float(
                LIVE_CONFIG.get(
                    "KOR_CLEAR_FLIP_GAP_PCT",
                    0.18,
                )
                or 0.18
            )
        )
        clear_ma20 = abs(
            float(
                LIVE_CONFIG.get(
                    "KOR_CLEAR_FLIP_MA20_PCT",
                    0.05,
                )
                or 0.05
            )
        )
        clear_5m = abs(
            float(
                LIVE_CONFIG.get(
                    "KOR_CLEAR_FLIP_5M_PCT",
                    0.05,
                )
                or 0.05
            )
        )

        clear_bull_confirm = (
            raw_signal == "BULLISH"
            and prev_signal == "BEARISH"
            and curr_trend == 1
            and gap_pct >= clear_gap
            and dist_now >= clear_ma20
            and slope_now >= 0.0
            and change_5m >= clear_5m
        )

        clear_bear_confirm = (
            raw_signal == "BEARISH"
            and prev_signal == "BULLISH"
            and curr_trend == -1
            and gap_pct <= -clear_gap
            and dist_now <= -clear_ma20
            and slope_now <= 0.0
            and change_5m <= -clear_5m
        )

        if strong_bull_confirm or strong_bear_confirm:
            base_required_count = 3
            confirm_level = "STRONG"
        elif clear_bull_confirm or clear_bear_confirm:
            base_required_count = 4
            confirm_level = "CLEAR"
        else:
            base_required_count = 6
            confirm_level = "NORMAL"

        # 14:30 이후 신규 반전 후보는 최소 6봉으로 확인한다.
        # 단, 이미 STRONG/CLEAR 조건을 만족한 후보는 기존 3/4봉을 유지한다.
        if kor_late_guard and base_required_count > 4:
            base_required_count = 6
            confirm_level = "LATE_NORMAL"

        LIVE_CONFIG["KOR_CONFIRM_LEVEL"] = confirm_level
        LIVE_CONFIG["KOR_CONFIRM_REQUIRED"] = base_required_count

        log_to_file(
            f"⚡ [KOR CONFIRM] level={confirm_level} "
            f"required={base_required_count}봉 "
            f"| gap={gap_pct:+.3f}% "
            f"| MA20d={dist_now:+.3f}% "
            f"| 1봉={change_1m:+.3f}% "
            f"| 5분={change_5m:+.3f}%"
        )

    # =========================================================
    # ★ KOR EARLY는 "후보"로 사용
    #
    # EARLY BEARISH / EARLY BULLISH가 감지되어도
    # 동적 확인 봉 조건(3/4/6)을 통과하기 전에는
    # 실제 매매 전환을 확정하지 않는다.
    # =========================================================


    # =========================================================
    # PENDING
    # =========================================================
    pending_signal = LIVE_CONFIG.get(
        "PENDING_SIGNAL",
        None,
    )

    pending_count = int(
        LIVE_CONFIG.get(
            "PENDING_COUNT",
            0,
        )
    )

    pending_bar = LIVE_CONFIG.get(
        "PENDING_BAR_KEY"
    )

    # =========================================================
    # 같은 신호
    # =========================================================
    if raw_signal == prev_signal:

        LIVE_CONFIG["PENDING_SIGNAL"] = None
        LIVE_CONFIG["PENDING_COUNT"] = 0
        LIVE_CONFIG["PENDING_BAR_KEY"] = None

        final_signal = prev_signal
        final_reason = raw_reason

    # =========================================================
    # 새로운 전환 후보
    # =========================================================
    elif raw_signal != pending_signal:

        LIVE_CONFIG["PENDING_SIGNAL"] = raw_signal
        LIVE_CONFIG["PENDING_COUNT"] = 1
        LIVE_CONFIG["PENDING_BAR_KEY"] = bar_key

        if base_required_count <= 1:

            LIVE_CONFIG["PENDING_SIGNAL"] = None
            LIVE_CONFIG["PENDING_COUNT"] = 0
            LIVE_CONFIG["PENDING_BAR_KEY"] = None
            LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = raw_signal
            LIVE_CONFIG["ST_FLIP_TS"] = time.time()

            final_signal = raw_signal

            final_reason = (
                f"{raw_reason} → 즉시 확정"
            )

        else:

            final_signal = prev_signal

            final_reason = (
                f"⏳ {prev_signal} → "
                f"{raw_signal} "
                f"(1/{base_required_count}봉) | "
                f"{raw_reason}"
            )

    # =========================================================
    # 같은 봉
    # =========================================================
    elif pending_bar == bar_key:

        final_signal = prev_signal

        final_reason = (
            f"⏳ {prev_signal} → "
            f"{raw_signal} "
            f"({pending_count}/"
            f"{base_required_count}봉, "
            f"같은 봉)"
        )

    # =========================================================
    # 다음 봉
    # =========================================================
    else:

        pending_count += 1

        LIVE_CONFIG["PENDING_COUNT"] = (
            pending_count
        )

        LIVE_CONFIG["PENDING_BAR_KEY"] = (
            bar_key
        )

        if (
            pending_count
            >= base_required_count
        ):
            LIVE_CONFIG["PENDING_SIGNAL"] = None
            LIVE_CONFIG["PENDING_COUNT"] = 0
            LIVE_CONFIG["PENDING_BAR_KEY"] = None
            LIVE_CONFIG[
                "LAST_CONFIRMED_SIGNAL"
            ] = raw_signal

            LIVE_CONFIG["ST_FLIP_TS"] = (
                time.time()
            )

            final_signal = raw_signal

            final_reason = (
                f"{raw_reason} → "
                f"{pending_count}봉 확정"
            )

        else:

            final_signal = prev_signal

            final_reason = (
                f"⏳ {prev_signal} → "
                f"{raw_signal} "
                f"({pending_count}/"
                f"{base_required_count}봉)"
            )

    # =========================================================
    # ★ KOR 확정 직후 FAIL-FAST 비활성화
    #
    # 기존 구현은 같은 호출 안에서 방금 확정한 반전 자체를
    # "직전 확정 후 0초"의 실패로 다시 잡는 문제가 있었다.
    # KOR은 동적 3/4/6봉 확인 자체로 반전을 검증하므로,
    # 별도 10분 FAIL-FAST는 제거한다.
    # =========================================================
    LIVE_CONFIG["POST_CONFIRM_FAILFAST"] = False

    # =========================================================
    # ★ 상태 변경 감사 로그
    #
    # 같은 엔진/다른 루프에서 TREND_DIRECTION이 언제 다시
    # BULLISH/BEARISH로 바뀌었는지 추적할 수 있도록 한다.
    # 특히 "10:44 BEARISH 확정 → 11:41 BULLISH 유지"처럼
    # 중간 전환이 Telegram 요약에서 보이지 않는 경우를 방지한다.
    # =========================================================
    state_before_save = str(
        LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
    ).upper().strip()

    if state_before_save != str(final_signal).upper().strip():
        log_to_file(
            f"🔄 [TREND_STATE_CHANGE] "
            f"{state_before_save} → {final_signal} "
            f"| mode={market_mode} "
            f"| raw={raw_signal} "
            f"| prev={prev_signal} "
            f"| pending={LIVE_CONFIG.get('PENDING_COUNT', 0)} "
            f"| need={base_required_count} "
            f"| bar={bar_key} "
            f"| KAMAgap={gap_pct:+.3f}% "
            f"| MA20d={LIVE_CONFIG.get('MA20_DIST_PCT')} "
            f"| earlyB={early_bearish} "
            f"| earlyBull={early_bullish} "
            f"| reason={final_reason}"
        )

    # =========================================================
    # ★ 상태 저장
    # =========================================================
    LIVE_CONFIG["TREND_DIRECTION"] = (
        final_signal
    )

    LIVE_CONFIG[
        "CURRENT_RESOLVED_MARKET_TYPE"
    ] = "KAMA_ADX"

    LIVE_CONFIG["SUPER_TREND_VALUE"] = st_val
    LIVE_CONFIG["SUPER_TREND_DIR"] = curr_trend
    LIVE_CONFIG["SUPER_TREND_GAP_PCT"] = gap_pct
    LIVE_CONFIG["KAMA_VALUE"] = st_val
    LIVE_CONFIG["KAMA_DIR"] = curr_trend
    LIVE_CONFIG["KAMA_GAP_PCT"] = gap_pct

    LIVE_CONFIG["SUPER_TREND_DIR"] = (
        curr_trend
    )

    LIVE_CONFIG["SUPER_TREND_GAP_PCT"] = gap_pct
    LIVE_CONFIG["SUPER_TREND_GAP_MIN_USA"] = (
        kama_gap_pct_min if market_mode == "USA" else 0.0
    )

    LIVE_CONFIG["LAST_PRICE"] = c_now

    LIVE_CONFIG["AUTO_SR_SUPPORT"] = (
        auto_sr.get("support")
    )

    LIVE_CONFIG["AUTO_SR_RESISTANCE"] = (
        auto_sr.get("resistance")
    )

    LIVE_CONFIG[
        "AUTO_SR_SUPPORT_SCORE"
    ] = auto_sr.get(
        "support_score",
        0.0,
    )

    LIVE_CONFIG[
        "AUTO_SR_RESISTANCE_SCORE"
    ] = auto_sr.get(
        "resistance_score",
        0.0,
    )

    LIVE_CONFIG["AUTO_SR_STATE"] = (
        auto_sr.get(
            "auto_sr_state",
            "NONE",
        )
    )

    # =========================================================
    # LOG
    # =========================================================
    log_to_file(
        f"🔍 [KAMA_ADX] "
        f"이전={prev_signal}→{final_signal} "
        f"| 현재={c_now:.2f} "
        f"| KAMA={st_val:.2f} "
        f"gap={st_gap:+.2f} "
        f"trend={curr_trend} | "
        f"1봉={change_1m:+.3f}% "
        f"| period={period} "
        f"mult=N/A "
        f"ADX={adx_now:.1f} "
        f"| EARLY={early_bearish} "
        f"| LateGuard={kor_late_guard} "
        f"KAMAgap%={gap_pct:+.3f} "
        f"MA20d="
        f"{LIVE_CONFIG.get('MA20_DIST_PCT')} "
        f"| AUTO-SR "
        f"S={auto_sr.get('support')}"
        f"({auto_sr.get('support_score', 0):.0f}) "
        f"R={auto_sr.get('resistance')}"
        f"({auto_sr.get('resistance_score', 0):.0f}) "
        f"state="
        f"{auto_sr.get('auto_sr_state', 'NONE')} "
        f"| {final_reason}"
    )

    # =========================================================
    # RETURN
    # =========================================================
    return {
        "MARKET_STATE": (
            f"KAMA_ADX_{market_mode}"
        ),
        "TREND_DIRECTION": final_signal,
        "REASON": final_reason,
        "SUPER_TREND_GAP_PCT": gap_pct,
        "SUPER_TREND_GAP_MIN_USA": (
            kama_gap_pct_min if market_mode == "USA" else 0.0
        ),

        "AUTO_SR_SUPPORT": auto_sr.get(
            "support"
        ),

        "AUTO_SR_RESISTANCE": auto_sr.get(
            "resistance"
        ),

        "AUTO_SR_SUPPORT_SCORE": auto_sr.get(
            "support_score",
            0.0,
        ),

        "AUTO_SR_RESISTANCE_SCORE": auto_sr.get(
            "resistance_score",
            0.0,
        ),

        "AUTO_SR_SUPPORT_TOUCHES": auto_sr.get(
            "support_touches",
            0,
        ),

        "AUTO_SR_RESISTANCE_TOUCHES": auto_sr.get(
            "resistance_touches",
            0,
        ),

        "AUTO_SR_STATE": auto_sr.get(
            "auto_sr_state",
            "NONE",
        ),
    }



# ==============================================================================
# 11. Decision & Switching
# ==============================================================================
def notify_switch(sold_ticker: str, buy_ticker: str, signal: str):
    """실제 스위칭 직전 텔레그램 알림"""
    try:
        message = (
            f"🔄 [SWITCH]\n"
            f"신호: {signal}\n"
            f"매도: {sold_ticker}\n"
            f"매수: {buy_ticker}"
        )
        send_telegram_message(message)
    except Exception as e:
        log_to_file(f"⚠️ [SWITCH TELEGRAM] 전송 실패: {e}")


def execute_decision(signal: str) -> bool:
    """
    퀀트 신호에 따른 안전한 스위칭 매매 실행
    - BULLISH : 인버스 → 레버리지
    - BEARISH : 레버리지 → 인버스
    - NEUTRAL : 기존 포지션 유지
    """
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_UNTIL, STOP_LOSS_COOLDOWN_DICT
    global CONSECUTIVE_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, TODAY_LOSS_COUNT

    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    if is_session_open_quiet(mode):
        qmin = int(LIVE_CONFIG.get("OPEN_QUIET_MINUTES", 10) or 10)
        log_to_file(f"⏳ [DECISION] 시초 {qmin}분 관망 — 자동 스위칭 생략 ({mode})")
        return False

    if TRADING_SHUTDOWN_TODAY:
        log_to_file("🚫 [DECISION] 당일 셧다운 — 자동 스위칭 생략 (/reset 으로 해제)")
        return False

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV
    target_ticker = target_lev if signal == "BULLISH" else target_inv

    # 손절 진행 / 쿨다운 검사
    if signal in ("BULLISH", "BEARISH"):
        if STOP_LOSS_IN_PROGRESS:
            log_to_file("🛑 [DECISION] 손절 진행 중 — 진입 신호 무시")
            return False

        now_time = time.time()
        if now_time < STOP_LOSS_COOLDOWN_UNTIL:
            log_to_file("🛑 [DECISION] 손절 쿨다운 진행 중 — 진입 신호 무시")
            return False

        ticker_cooldown = STOP_LOSS_COOLDOWN_DICT.get(target_ticker, 0)
        if now_time < ticker_cooldown:
            log_to_file(f"🛑 [DECISION] {target_ticker} 종목 쿨다운 진행 중 ({int(ticker_cooldown - now_time)}초 남음)")
            return False

    base_wait = 0.5 if mode == "KOR" else 1.0

    # 잔고 확인
    _, _, holdings = account_balance(mode=mode, force=True)
    lev_info = holdings.get(target_lev, {}) if isinstance(holdings, dict) else {}
    inv_info = holdings.get(target_inv, {}) if isinstance(holdings, dict) else {}

    raw_lev_qty = float(lev_info.get("qty", 0) or 0)
    raw_inv_qty = float(inv_info.get("qty", 0) or 0)
    lev_qty = int(raw_lev_qty) if mode == "KOR" else raw_lev_qty
    inv_qty = int(raw_inv_qty) if mode == "KOR" else raw_inv_qty

    # 관망 모드: 자동 스위칭은 실주문 없이 알림만 (같은 신호는 1회만)
    if signal in ("BULLISH", "BEARISH") and is_observation_mode():
        snap = f"{signal}|{target_lev}|{target_inv}|{lev_qty}|{inv_qty}"
        if LIVE_CONFIG.get("_LAST_OBS_DECISION") != snap:
            LIVE_CONFIG["_LAST_OBS_DECISION"] = snap
            log_to_all(
                COL_SUMM,
                f"👁️ [관망 모드] {signal} 스위칭 신호 감지\n"
                f"• 대상: LEV={target_lev} / INV={target_inv}\n"
                f"• 현재 보유: LEV {lev_qty}주, INV {inv_qty}주\n"
                f"※ 실제 매도/매수는 실행되지 않았습니다.\n"
                f"※ 수동 매매는 /buy /sell /sw 명령으로 가능합니다."
            )
        return True

    # NEUTRAL
    if signal == "NEUTRAL":
        if lev_qty > 0 or inv_qty > 0:
            log_to_file(f"➡️ [DECISION] 관망(NEUTRAL) 신호 — 기존 포지션 유지 (LEV: {lev_qty}주, INV: {inv_qty}주)")
        else:
            log_to_file("➡️ [DECISION] 관망(NEUTRAL) 신호 — 포지션 없음 (관망 유지)")
        return True

    # BULLISH: 인버스 → 레버리지
    if signal == "BULLISH":
        if lev_qty > 0:
            log_to_file(f"ℹ️ [DECISION] 상승(BULLISH) 신호 — 이미 {target_lev} {lev_qty}주 보유 중 (유지)")
            return True

        if inv_qty > 0:
            sell_qty = int(inv_qty) if mode == "KOR" else inv_qty
            log_to_file(f"🔄 [DECISION] 스위칭 매도: {target_inv} ({sell_qty}주)")

            avg_p = float(inv_info.get("avg_price", 0) or 0)
            cur_p = float(inv_info.get("current_price", 0) or 0)

            if not execute_order(target_inv, "SELL", sell_qty, mode=mode):
                if is_observation_mode():
                    log_to_all(COL_DECI, f"👁️ [관망 모드] {target_inv} 매도 스킵 → 레버리지 매수 중단 (실주문 차단)")
                else:
                    log_to_all(COL_DECI, f"❌ [DECISION] {target_inv} 매도 실패 → 레버리지 매수 중단")
                return False

            shutdown = record_full_sell_pnl(
                target_inv, avg_p=avg_p, cur_p=cur_p, source="SWITCH"
            )
            time.sleep(base_wait)

            if not wait_until_sold(target_inv, mode, timeout=5.0, interval=0.4):
                log_to_file(f"⚠️ [DECISION] {target_inv} 매도 잔고 미반영 → 레버리지 매수 중단")
                return False

            if shutdown:
                log_to_all(COL_DECI, "🚫 [DECISION] 손실 한도 — 반대 포지션 매수 생략")
                return False

        notify_switch(sold_ticker=target_inv, buy_ticker=target_lev, signal="BULLISH")
        buy_ok = execute_buy(target_lev)
        if not buy_ok:
            log_to_all(COL_SUMM, f"❌ [DECISION] {target_lev} 매수 실패 → BULLISH 진입 미완료")
        return buy_ok

    # BEARISH: 레버리지 → 인버스
    if signal == "BEARISH":
        if inv_qty > 0:
            log_to_file(f"ℹ️ [DECISION] 하락(BEARISH) 신호 — 이미 {target_inv} {inv_qty}주 보유 중 (유지)")
            return True

        if lev_qty > 0:
            sell_qty = int(lev_qty) if mode == "KOR" else lev_qty
            log_to_file(f"🔄 [DECISION] 스위칭 매도: {target_lev} ({sell_qty}주)")

            avg_p = float(lev_info.get("avg_price", 0) or 0)
            cur_p = float(lev_info.get("current_price", 0) or 0)

            if not execute_order(target_lev, "SELL", sell_qty, mode=mode):
                if is_observation_mode():
                    log_to_all(COL_DECI, f"👁️ [관망 모드] {target_lev} 매도 스킵 → 인버스 매수 중단 (실주문 차단)")
                else:
                    log_to_all(COL_DECI, f"❌ [DECISION] {target_lev} 매도 실패 → 인버스 매수 중단")
                return False

            shutdown = record_full_sell_pnl(
                target_lev, avg_p=avg_p, cur_p=cur_p, source="SWITCH"
            )
            time.sleep(base_wait)

            if not wait_until_sold(target_lev, mode, timeout=5.0, interval=0.4):
                log_to_file(f"⚠️ [DECISION] {target_lev} 매도 잔고 미반영 → 인버스 매수 중단")
                return False

            if shutdown:
                log_to_all(COL_DECI, "🚫 [DECISION] 손실 한도 — 반대 포지션 매수 생략")
                return False

        notify_switch(sold_ticker=target_lev, buy_ticker=target_inv, signal="BEARISH")
        buy_ok = execute_buy(target_inv)
        if not buy_ok:
            log_to_all(COL_SUMM, f"❌ [DECISION] {target_inv} 매수 실패 → BEARISH 진입 미완료")
        return buy_ok

    return False


def execute_order(ticker, side, qty, order_price=None, is_manual=False, mode=None, is_market_close=False):
    """국내/미국 매수/매도 통합 주문 실행"""
    global TODAY_TRADE_COUNT, LAST_ORDER_TIMESTAMP
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_DICT
    global BALANCE_REFRESH_REQUESTED, BUY_DISABLED

    ticker = str(ticker).upper().strip()
    side = str(side).upper().strip()
    if mode is None:
        mode = LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE)

    mode = str(mode or "").upper().strip()

    # ★ USA 핵심 보호
    # SOXL/SOXS는 CURRENT_MODE가 일시적으로 잘못되어도
    # 종목 자체로 USA 주문임을 확정한다.
    if ticker in (USA_LEV, USA_INV):
        mode = "USA"
    elif mode not in ("KOR", "USA"):
        mode = "KOR"

    try:
        qty = int(qty)
    except (ValueError, TypeError):
        qty = 0

    if qty <= 0:
        log_to_file(f"⚠️ [EXECUTE] 수량 미달로 주문 취소: {ticker} ({qty}주)")
        return False

    # ★ 장마감 강제청산 진행 중 일반 자동 주문 차단
    # 장마감 청산 주문(is_market_close=True)은 이 함수 자체가 강제청산 호출임을 명시하므로 예외 허용.
    # 수동 Telegram 주문(is_manual=True)도 기존대로 허용한다.
    if (
        bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False))
        and not is_manual
        and not is_market_close
    ):
        log_to_file(
            f"🛑 [EXECUTE] 장마감 청산 진행 중 — 자동 {side} 차단: {ticker}"
        )
        return False

    # 관망 모드 최우선 차단: 자동/손절/장마감은 절대 실주문 금지
    # 텔레그램 /buy /sell /sw 만 is_manual=True 로 통과
    if is_observation_mode() and not is_manual:
        if ticker in (KOR_LEV, USA_LEV):
            _atype = "레버리지"
        elif ticker in (KOR_INV, USA_INV):
            _atype = "인버스"
        else:
            _atype = "일반"
        log_to_file(f"👁️ [관망 모드] 자동 {side} 차단 ({ticker} [{_atype}])")
        return False

    # 손절 진행 중 / 쿨다운 중 신규 매수 차단 (수동 주문 제외)
    if side == "BUY" and not is_manual:
        if STOP_LOSS_IN_PROGRESS:
            log_to_file(f"🛑 [EXECUTE] 손절 진행 중 — 매수 차단: {ticker}")
            return False
        if ticker in STOP_LOSS_COOLDOWN_DICT and time.time() < STOP_LOSS_COOLDOWN_DICT[ticker]:
            remain = int(STOP_LOSS_COOLDOWN_DICT[ticker] - time.time())
            log_to_file(f"🛑 [EXECUTE] {ticker} 손절 쿨다운 {remain}s 남음 — 매수 차단")
            return False

    is_usa = mode == "USA"
    max_day_tr = int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 100))

    if side == "BUY":
        if BUY_DISABLED and not is_manual:
            log_to_file(f"🛑 [EXECUTE] /stop2 매수 차단 상태 — 자동 매수 취소: {ticker}")
            return False
        if TRADING_SHUTDOWN_TODAY:
            log_to_file(f"🛑 [EXECUTE] 당일 셧다운 상태로 매수 불가: {ticker}")
            return False
        if not is_usa and datetime.now().time() >= dtime(15, 20) and not is_manual:
            log_to_file("⏳ [EXECUTE] 장 마감 직전(15:20 이후) 매수 제한")
            return False
        if TODAY_TRADE_COUNT >= max_day_tr:
            log_to_file(f"🛑 [EXECUTE] 당일 최대 거래 횟수 초과 ({TODAY_TRADE_COUNT}/{max_day_tr})")
            return False

    if not ORDER_LOCK.acquire(timeout=10):
        log_to_file(f"⚠️ [EXECUTE] 주문 락 획득 실패(timeout): {ticker} {side}")
        return False

    try:
        # ★ Lock 획득 후 장마감 상태 재검사
        # 장마감 강제청산 주문(is_market_close=True)은 예외.
        if (
            bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False))
            and not is_manual
            and not is_market_close
        ):
            log_to_file(
                f"🛑 [EXECUTE] 락 획득 후 장마감 청산 중 자동 주문 차단: {ticker} {side}"
            )
            return False

        # 락 획득 후 재검사
        if side == "BUY" and not is_manual:
            if STOP_LOSS_IN_PROGRESS:
                log_to_file(f"🛑 [EXECUTE] 락 획득 후 재검사 — 손절 진행 중 매수 차단: {ticker}")
                return False
            if ticker in STOP_LOSS_COOLDOWN_DICT and time.time() < STOP_LOSS_COOLDOWN_DICT[ticker]:
                remain = int(STOP_LOSS_COOLDOWN_DICT[ticker] - time.time())
                log_to_file(f"🛑 [EXECUTE] 락 획득 후 재검사 — {ticker} 손절 쿨다운 {remain}s 남음")
                return False

        if ticker in (KOR_LEV, USA_LEV):
            asset_type = "레버리지"
        elif ticker in (KOR_INV, USA_INV):
            asset_type = "인버스"
        else:
            asset_type = "일반"

        # 관망 모드 + 텔레그램 수동만 여기까지 도달
        if is_observation_mode() and is_manual:
            log_to_file(f"👁️ [관망 모드] 텔레그램 수동 주문이므로 실주문 허용: {ticker} {side} {qty}주")

        # 실시간 주문 파라미터
        if not is_usa:
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
            tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"

            if side == "SELL":
                # 국내 매도: 시장가. 이후 매도1호가 지정 검토
                log_to_file(f"🎯 [EXECUTE] 국내 SELL {ticker} 시장가 {qty}주")
                data = {
                    "CANO": CONFIG.get("CANO"),
                    "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                    "PDNO": ticker,
                    "ORD_DVSN": "01",
                    "ORD_QTY": str(qty),
                    "ORD_UNPR": "0",
                }
            else:
                bid, ask = fetch_kor_bid_ask(ticker)
                last = 0.0
                if order_price is not None and float(order_price) > 0:
                    last = float(order_price)
                if last <= 0:
                    last = float(fetch_current_price(ticker, mode="KOR") or 0)
                price = ask if ask > 0 else last
                src = "Ask1" if ask > 0 else "last"
                if price <= 0:
                    log_to_file(f"❌ [EXECUTE] 시세/호가 조회 실패로 국내주식 매수 취소: {ticker}")
                    return False
                price = int(round(price))
                log_to_file(
                    f"🎯 [EXECUTE] 국내 BUY {ticker} 지정가 ₩{price:,} ({src}"
                    f"{'' if bid <= 0 and ask <= 0 else f' bid={bid:.0f} ask={ask:.0f}'})"
                )
                data = {
                    "CANO": CONFIG.get("CANO"),
                    "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                    "PDNO": ticker,
                    "ORD_DVSN": "00",
                    "ORD_QTY": str(qty),
                    "ORD_UNPR": str(price),
                }
        else:
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/order"
            tr_id = "TTTT1002U" if side == "BUY" else "TTTT1006U"
            exchange = "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"

            log_to_file(
                f"🇺🇸 [USA_ORDER_ROUTE] ticker={ticker} "
                f"| side={side} | exchange={exchange} | tr_id={tr_id}"
            )

            bid, ask = fetch_usa_bid_ask(ticker)
            last = 0.0
            if order_price is not None and float(order_price) > 0:
                last = float(order_price)

            if side == "BUY":
                # 매수는 Ask1 지정가 → 매도호가를 받아 체결 우선
                price = ask if ask > 0 else last
                src = "Ask1" if ask > 0 else "last"
            else:
                # 매도는 Bid1 지정가 → 매수호가를 받아 체결 우선
                price = bid if bid > 0 else last
                src = "Bid1" if bid > 0 else "last"

            if price <= 0:
                price = fetch_current_price(ticker, mode="USA")
                src = "last"

            if price <= 0:
                log_to_file(f"❌ [EXECUTE] 시세/호가 조회 실패로 미국주식 주문 취소: {ticker}")
                return False

            log_to_file(
                f"🎯 [EXECUTE] 미국 {side} {ticker} 지정가 ${price:.2f} ({src}"
                f"{'' if bid <= 0 and ask <= 0 else f' bid={bid:.2f} ask={ask:.2f}'})"
            )

            data = {
                "CANO": CONFIG.get("CANO"),
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "OVRS_EXCG_CD": exchange,
                "PDNO": ticker,
                "ORD_QTY": str(qty),
                "OVRS_ORD_UNPR": f"{price:.2f}",
                "ORD_SVR_DVSN_CD": "0",
                "ORD_DVSN": "00",
            }

        headers = build_headers(tr_id)
        max_retries = 3

        for attempt in range(1, max_retries + 1):
            try:
                res = kis_request("POST", url, headers=headers, json=data, timeout=10).json()
                if res.get("rt_cd") == "0":
                    TODAY_TRADE_COUNT += 1
                    LAST_ORDER_TIMESTAMP = time.time()
                    LIVE_CONFIG["LAST_ORDER_TIME"] = LAST_ORDER_TIMESTAMP
                    if side == "BUY":
                        LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH" if asset_type == "레버리지" else ("BEARISH" if asset_type == "인버스" else "LONG")
                    else:
                        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
                    BALANCE_REFRESH_REQUESTED = True
                    if is_manual:
                        side_kor = "🟢▶️ [수동] 매수" if side == "BUY" else "🔴◀️ [수동] 매도"
                    else:
                        side_kor = "🟢▶️ 매수" if side == "BUY" else "🔴◀️ 매도"
                    fill_msg = f"{side_kor} 성공: {ticker} [{asset_type}] ({qty}주)"
                    log_to_all(COL_DECI, fill_msg)
                    send_telegram_message(fill_msg)
                    if side == "SELL":
                        try:
                            mkey = "USA" if is_usa else "KOR"
                            h = (BALANCE_CACHE.get(mkey) or {}).get("holdings") or {}
                            h.pop(ticker, None)
                            h.pop(str(ticker).upper(), None)
                            BALANCE_CACHE[mkey]["timestamp"] = 0
                        except Exception:
                            pass
                    return True
                else:
                    msg = res.get("msg1", "")
                    qty_over = side == "SELL" and any(
                        k in str(msg) for k in ("가능수량", "수량을 초과", "주문수량")
                    )
                    if qty_over:
                        try:
                            bal_mode = "USA" if is_usa else "KOR"
                            BALANCE_CACHE[bal_mode]["timestamp"] = 0
                            _, _, hol = account_balance(mode=bal_mode, force=True)
                            left = float(
                                ((hol or {}).get(ticker) or (hol or {}).get(str(ticker).upper()) or {}).get("qty", 0)
                                or 0
                            )
                            if bal_mode == "KOR":
                                left = int(left)
                            if left <= 0:
                                log_to_file(
                                    f"ℹ️ [EXECUTE] {ticker} 매도 수량초과 → 잔고 0, 이미 청산된 것으로 처리"
                                )
                                return True
                            if left < qty and attempt < max_retries:
                                qty = left
                                data["ORD_QTY"] = str(int(left) if bal_mode == "KOR" else left)
                                log_to_file(
                                    f"ℹ️ [EXECUTE] {ticker} 매도수량 {left}주로 재시도"
                                )
                                time.sleep(0.3)
                                continue
                            # 잔고가 남아 있으면 실제 청산 성공이 아니므로 성공 처리하지 않는다.
                            log_to_file(
                                f"⚠️ [EXECUTE] {ticker} 매도 수량초과·잔고 {left}주 남음 → 성공 처리 보류"
                            )
                            return False
                        except Exception as qe:
                            log_to_file(f"⚠️ [EXECUTE] 수량초과 잔고재조회 실패: {qe}")
                            return False
                    log_to_all(COL_SUMM, f"❌ [ORDER_FAIL] 주문 전송 실패 ({ticker}) ({attempt}/{max_retries}차): {msg}")
                    if any(k in msg for k in ("초당", "유량", "건수")) and attempt < max_retries:
                        time.sleep(0.5)
                        continue
                    break
            except Exception as e:
                log_to_file(f"❌ [ORDER_EXCEPT] 주문 실행 예외 ({ticker}) ({attempt}/{max_retries}차): {e}")
                if attempt < max_retries:
                    time.sleep(0.5)
                    continue
                break
        return False

    finally:
        ORDER_LOCK.release()


def close_all_positions_at_market_close():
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
    # 완료 상태를 기억하지 않으면 /ob 모드에서 동일 메시지/처리가 반복된다.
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

    if is_observation_mode():
        obs_close_msg = (
            f"👁️ [OBSERVATION_MODE] 관망 모드 — 장마감 강제 청산({mode}) 가상 완료 처리"
        )
        log_to_all(COL_SUMM, obs_close_msg)
        # /ob 상태와 관계없이 장마감 알림은 반드시 Telegram으로 전송
        send_telegram_message(obs_close_msg)
        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
        LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
        # ★ 핵심: /ob에서도 장마감 처리를 1회만 수행
        LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
        LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = True
        LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
        return True

    target_lev = str(USA_LEV if mode == "USA" else KOR_LEV).strip().upper()
    target_inv = str(USA_INV if mode == "USA" else KOR_INV).strip().upper()

    log_to_all(
        COL_SUMM,
        f"🚨 [MARKET_CLOSE] 장마감 강제 청산 프로세스 개시 ({mode})",
    )

    targets = (target_lev, target_inv)
    order_success = set()

    try:
        # -------------------------------------------------------------
        # 1. 최초 잔고를 한 번만 읽는다.
        # -------------------------------------------------------------
        _, _, holdings = account_balance(mode=mode, force=True)
        norm_holdings = {
            str(k).strip().upper(): v
            for k, v in (holdings or {}).items()
        }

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

            LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
            LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
            return True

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
        BALANCE_REFRESH_REQUESTED = True

def stop_loss_thread():
    """손절(Hard/Soft Stop) 및 쿨다운 관리 전담 스레드

    ★ 장마감 보호:
      - KOR 15:20 이후에는 손절 감시/잔고 조회를 하지 않는다.
      - 장마감 청산 중(MARKET_CLOSE_IN_PROGRESS)에도 즉시 대기한다.
      - 장마감 청산 후에는 stale balance 때문에 STOP_SKIP가 반복되지 않는다.
    """
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, BALANCE_REFRESH_REQUESTED, STOP_LOSS_COOLDOWN_DICT

    log_to_file("🛡️ [MONITOR] 손절 전용 리스크 감시 스레드 가동 시작 (15초 주기)")
    hold_timers = {}

    while True:
        try:
            with STATE_LOCK:
                is_running = IS_ENGINE_RUNNING
                is_shutdown = TRADING_SHUTDOWN_TODAY

            if not is_running or is_shutdown:
                time.sleep(5)
                continue

            if is_observation_mode():
                time.sleep(5)
                continue

            # ★ 장마감 강제 청산이 진행 중이면 손절/잔고 조회를 완전히 멈춘다.
            if bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)):
                hold_timers.clear()
                time.sleep(5)
                continue

            arm_ts = float(LIVE_CONFIG.get("STOP_ARM_TS", 0) or 0)
            if arm_ts and time.time() < arm_ts:
                remain = int(arm_ts - time.time())
                last_arm_log = float(LIVE_CONFIG.get("_STOP_ARM_LOG_TS", 0) or 0)
                if time.time() - last_arm_log > 30:
                    LIVE_CONFIG["_STOP_ARM_LOG_TS"] = time.time()
                    log_to_file(f"🛡️ [STOP_ARM] 관망 해제 후 손절 유예 {remain}s")
                time.sleep(5)
                continue

            mode = str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper().strip()
            now = datetime.now(ZoneInfo("Asia/Seoul"))

            # ★ 한국장 15:20 이후에는 손절 스레드 자체를 정지.
            # 장마감 청산 함수가 담당한다. stale balance 재조회도 금지.
            if mode in ("KOR", "AUTO"):
                kst_hm = now.hour * 100 + now.minute
                if 1520 <= kst_hm < 1530:
                    hold_timers.clear()
                    time.sleep(10)
                    continue

            if mode == "AUTO":
                ny = datetime.now(ZoneInfo("America/New_York"))
                kst_hm = now.strftime("%H%M")
                if "0900" <= kst_hm < "1520":
                    bal_mode = "KOR"
                elif is_usa_regular_hours(ny):
                    bal_mode = "USA"
                else:
                    time.sleep(10)
                    continue
            else:
                bal_mode = mode if mode in ("KOR", "USA") else CURRENT_MODE

            if bal_mode not in ("KOR", "USA"):
                time.sleep(10)
                continue

            if bal_mode == "USA" and not is_usa_regular_hours():
                time.sleep(10)
                continue

            _, _, holdings = account_balance(mode=bal_mode, force=False)
            if not holdings:
                hold_timers.clear()
                time.sleep(5)
                continue

            target_tickers = [str(t).strip().upper() for t in [CURRENT_LEV, CURRENT_INV] if t]
            norm_holdings = {str(k).strip().upper(): v for k, v in holdings.items()}

            if bal_mode == "USA":
                hard_stop_pct = -abs(float(LIVE_CONFIG.get("HARD_STOP_PERCENT_USA", 1.00) or 1.00))
                soft_stop_pct = -abs(float(LIVE_CONFIG.get("SOFT_STOP_PERCENT_USA", 0.50) or 0.50))
            else:
                hard_stop_pct = -abs(float(LIVE_CONFIG.get("HARD_STOP_PERCENT", 0.40) or 0.40))
                soft_stop_pct = -abs(float(LIVE_CONFIG.get("SOFT_STOP_PERCENT", 0.20) or 0.20))
            max_daily_loss = int(LIVE_CONFIG.get("MAX_DAILY_LOSS_COUNT", 3))
            hold_time_limit = float(
                LIVE_CONFIG.get(
                    "SOFT_STOP_HOLD_SEC",
                    LIVE_CONFIG.get("HOLD_TIME_LIMIT_SEC", 180.0),
                ) or 180.0
            )
            cooldown_sec = float(LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 150.0))

            for ticker in target_tickers:
                if ticker not in norm_holdings:
                    hold_timers.pop(ticker, None)
                    continue

                # ★ 장마감 청산이 다른 스레드에서 시작된 순간 즉시 탈출.
                if bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)):
                    hold_timers.clear()
                    break

                fail_until = float(
                    (LIVE_CONFIG.get("_STOP_FAIL_UNTIL") or {}).get(ticker, 0) or 0
                )
                if fail_until and time.time() < fail_until:
                    continue

                info = norm_holdings[ticker]
                qty = float(info.get("qty", 0))
                pprice = float(info.get("avg_price", 0))
                cprice = float(info.get("current_price", 0))

                if qty <= 0 or pprice <= 0:
                    continue

                if cprice <= 0:
                    try:
                        cprice = float(fetch_current_price(ticker, mode=bal_mode))
                    except Exception:
                        continue

                if cprice <= 0 or cprice < (pprice * 0.1) or cprice > (pprice * 3.0):
                    log_to_file(f"⚠️ [MONITOR] {ticker} 비정상 시세 감지 ({cprice}) → 스킵")
                    continue

                current_ret = ((cprice - pprice) / pprice) * 100.0

                def _stop_and_cool(why: str):
                    ok = _execute_stop_loss_order(
                        ticker,
                        qty,
                        bal_mode,
                        max_daily_loss,
                        current_ret=current_ret,
                    )
                    if ok:
                        with STATE_LOCK:
                            STOP_LOSS_COOLDOWN_DICT[ticker] = time.time() + cooldown_sec
                        log_to_all(
                            COL_SUMM,
                            f"⏱️ [COOLDOWN] {ticker} 손절 후 {cooldown_sec:.0f}초간 재매수 금지",
                        )
                        hold_timers.pop(ticker, None)
                    return ok

                # Hard Stop은 추세/ST/수동보호보다 우선한다.
                if current_ret <= hard_stop_pct:
                    log_to_all(
                        COL_SUMM,
                        f"🚨 [HARD_STOP] {ticker} 하드스탑 도달 ({current_ret:.2f}% <= {hard_stop_pct}%) → 즉시 긴급 매도!",
                    )
                    _stop_and_cool("hard")
                    continue

                protected_until = float(
                    (LIVE_CONFIG.get("MANUAL_PROTECTED_UNTIL") or {}).get(ticker, 0) or 0
                )
                if ticker in MANUAL_PROTECTED_TICKERS and time.time() < protected_until:
                    continue
                if ticker in MANUAL_PROTECTED_TICKERS:
                    MANUAL_PROTECTED_TICKERS.discard(ticker)

                if position_aligned_with_trend(ticker) or position_on_correct_st_side(ticker):
                    last_skip = float(LIVE_CONFIG.get("_STOP_ALIGN_LOG_TS", 0) or 0)
                    if time.time() - last_skip > 60:
                        LIVE_CONFIG["_STOP_ALIGN_LOG_TS"] = time.time()
                        log_to_file(
                            f"🛡️ [STOP_SKIP] {ticker} 엔진={LIVE_CONFIG.get('TREND_DIRECTION')} "
                            f"ST={LIVE_CONFIG.get('SUPER_TREND_DIR')} → 소프트스탑 생략"
                        )
                    hold_timers.pop(ticker, None)
                    continue

                # Soft Stop
                if current_ret <= soft_stop_pct:
                    trend_ok = check_market_trend_reversal(ticker, mode=bal_mode)
                    if trend_ok:
                        if ticker not in hold_timers:
                            hold_timers[ticker] = time.time()
                            log_to_file(
                                f"⏳ [SOFT_STOP_HOLD] {ticker} 소프트스탑 범위({current_ret:.2f}%) 진입 → 매도 유예"
                            )
                        elapsed = time.time() - hold_timers[ticker]
                        if elapsed >= hold_time_limit:
                            log_to_all(
                                COL_SUMM,
                                f"⏰ [SOFT_STOP_TIMEOUT] {ticker} 유예시간 초과 → 소프트스탑 매도",
                            )
                            _stop_and_cool("soft_timeout")
                    else:
                        log_to_all(
                            COL_SUMM,
                            f"📉 [SOFT_STOP] {ticker} 소프트스탑 도달({current_ret:.2f}%) 및 추세 악화 → 매도",
                        )
                        _stop_and_cool("soft")
                    continue
                else:
                    hold_timers.pop(ticker, None)

        except Exception as e:
            log_to_file(
                f"❌ [MONITOR] 리스크 감시 스레드 예외: {e}\n{traceback.format_exc()}"
            )

        time.sleep(15)


# ==============================================================================
# 12. Market Time & Mode Control
# ==============================================================================
def fetch_daily_closes_yahoo(yahoo_symbol, count=30):
    """야후 일봉 종가 (최근 count개)."""
    try:
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            + str(yahoo_symbol).replace("^", "%5E")
            + "?interval=1d&range=3mo"
        )
        res = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        if res.status_code != 200:
            log_to_file(f"⚠️ [DAILY] {yahoo_symbol} HTTP {res.status_code}")
            return []
        result = (res.json().get("chart") or {}).get("result") or []
        if not result:
            return []
        closes = ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
        out = [float(x) for x in closes if x is not None]
        return out[-count:]
    except Exception as e:
        log_to_file(f"⚠️ [DAILY] {yahoo_symbol} {e}")
        return []


def fetch_yahoo_last_change(
    yahoo_symbol,
    interval="1m",
    range_="5d",
    include_prepost=True,
):
    """
    Yahoo 1분봉(프리/애프터 포함).
    최신가 = 가장 최근 프리·애프터·정규 체결.
    기준가 = 가장 최근 정규장(09:30~16:00 ET) 종가.
    regularMarketPreviousClose 가 비어 전일로 비교되던 SOXX 오류를 막는다.
    반환: (latest_price, reference_price, pct, timestamp)
    """
    try:
        symbol = str(yahoo_symbol or "").strip()
        if not symbol:
            return None, None, None, None

        prepost = "true" if include_prepost else "false"
        from urllib.parse import quote as _urlquote
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            + _urlquote(symbol, safe="")
        )
        params = {
            "interval": interval or "1m",
            "range": range_ or "5d",
            "includePrePost": prepost,
            "events": "div,splits",
        }
        res = requests.get(
            url, params=params, timeout=8, headers={"User-Agent": "Mozilla/5.0"}
        )
        if res.status_code != 200:
            log_to_file(f"⚠️ [INTRADAY] {symbol} HTTP {res.status_code}")
            return None, None, None, None

        result_list = (res.json().get("chart") or {}).get("result") or []
        if not result_list:
            return None, None, None, None
        data = result_list[0] or {}
        meta = data.get("meta") or {}
        timestamps = data.get("timestamp") or []
        quote_list = (data.get("indicators") or {}).get("quote") or []
        if not quote_list:
            return None, None, None, None
        closes = (quote_list[0] or {}).get("close") or []

        ny_tz = ZoneInfo("America/New_York")
        valid = []
        rth = []
        for ts, px in zip(timestamps, closes):
            if px is None:
                continue
            try:
                px = float(px)
            except Exception:
                continue
            if px <= 0:
                continue
            ts = int(ts)
            valid.append((ts, px))
            hhmm = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(ny_tz).strftime("%H%M")
            if "0930" <= hhmm <= "1600":
                rth.append((ts, px))

        if not valid:
            return None, None, None, None

        latest_ts, latest_price = valid[-1]
        rth_by_day = {}
        for ts, px in rth:
            day = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(ny_tz).strftime("%Y%m%d")
            rth_by_day[day] = px
        rth_days = sorted(rth_by_day)
        last_rth = float(rth_by_day[rth_days[-1]]) if rth_days else None
        prev_rth = float(rth_by_day[rth_days[-2]]) if len(rth_days) >= 2 else None
        if last_rth is None:
            for key in ("regularMarketPrice", "chartPreviousClose", "previousClose"):
                value = meta.get(key)
                try:
                    value = float(value)
                except Exception:
                    continue
                if value > 0:
                    last_rth = value
                    break
        if prev_rth is None:
            for key in ("chartPreviousClose", "previousClose"):
                value = meta.get(key)
                try:
                    value = float(value)
                except Exception:
                    continue
                if value > 0 and (last_rth is None or abs(value - last_rth) / last_rth > 0.0005):
                    prev_rth = value
                    break

        hhmm = datetime.fromtimestamp(latest_ts, tz=timezone.utc).astimezone(ny_tz).strftime("%H%M")
        if "0400" <= hhmm < "0930":
            sess = "장전"
        elif "0930" <= hhmm <= "1600":
            sess = "정규"
        else:
            sess = "애프터"

        pct_ah = None
        pct_rth = None
        pct_combo = None
        if last_rth and last_rth > 0:
            pct_ah = (latest_price / last_rth - 1.0) * 100.0
        if last_rth and prev_rth and prev_rth > 0:
            pct_rth = (last_rth / prev_rth - 1.0) * 100.0
            pct_combo = (latest_price / prev_rth - 1.0) * 100.0
        elif last_rth and last_rth > 0:
            pct_combo = pct_ah

        LIVE_CONFIG[f"_PREMARKET_SESS_{symbol}"] = sess
        LIVE_CONFIG[f"_PREMARKET_AH_{symbol}"] = pct_ah
        LIVE_CONFIG[f"_PREMARKET_RTH_{symbol}"] = pct_rth
        LIVE_CONFIG[f"_PREMARKET_COMBO_{symbol}"] = pct_combo

        reference_price = last_rth
        pct = pct_ah
        if str(LIVE_CONFIG.get("_PREMARKET_REF") or "combo") == "combo":
            reference_price = prev_rth or last_rth
            pct = pct_combo if pct_combo is not None else pct_ah

        if reference_price is None or reference_price <= 0 or pct is None:
            return latest_price, None, None, latest_ts

        try:
            dt_kst = datetime.fromtimestamp(latest_ts, tz=timezone.utc).astimezone(
                ZoneInfo("Asia/Seoul")
            )
            log_key = f"_PREMARKET_LAST_{symbol}"
            current_key = (
                f"{latest_price:.4f}_{last_rth or 0:.4f}_{pct_ah or 0:.4f}_"
                f"{pct_combo or 0:.4f}_{dt_kst.strftime('%Y%m%d%H%M')}_{sess}"
            )
            if LIVE_CONFIG.get(log_key) != current_key:
                LIVE_CONFIG[log_key] = current_key
                bits = [
                    f"📡 [USA DATA] {symbol} {sess} 현재={latest_price:.4f}",
                    f"정규종가={last_rth or 0:.4f}",
                ]
                if pct_rth is not None:
                    bits.append(f"정규={pct_rth:+.3f}%")
                if pct_ah is not None:
                    bits.append(f"애프터/장전={pct_ah:+.3f}%")
                if pct_combo is not None:
                    bits.append(f"합계={pct_combo:+.3f}%")
                bits.append(f"시각={dt_kst.strftime('%Y-%m-%d %H:%M:%S KST')}")
                log_to_file(" ".join(bits))
        except Exception:
            pass

        return latest_price, reference_price, pct, latest_ts

    except Exception as e:
        log_to_file(
            f"⚠️ [INTRADAY] {yahoo_symbol} 조회 예외: {type(e).__name__}: {e}"
        )
        return None, None, None, None

def fetch_yahoo_daily_change(yahoo_symbol):
    """최근 정규장 일봉의 전일 대비 등락률. 구멍 난 일봉은 쓰지 않는다."""
    try:
        from urllib.parse import quote as _urlquote
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            + _urlquote(str(yahoo_symbol), safe="")
            + "?interval=1d&range=1mo"
        )
        res = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        if res.status_code != 200:
            log_to_file(f"⚠️ [DAILY] {yahoo_symbol} HTTP {res.status_code}")
            return None
        result = (res.json().get("chart") or {}).get("result") or []
        if not result:
            return None
        timestamps = result[0].get("timestamp") or []
        closes = ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
        valid = []
        for ts, x in zip(timestamps, closes):
            if x is None:
                continue
            try:
                px = float(x)
            except Exception:
                continue
            if px > 0:
                valid.append((int(ts), px))
        if len(valid) < 2:
            return None
        t1, c1 = valid[-2]
        t2, c2 = valid[-1]
        gap_days = abs(t2 - t1) / 86400.0
        if gap_days > 5.5:
            log_to_file(
                f"⚠️ [DAILY] {yahoo_symbol} 일봉 간격 {gap_days:.1f}일 → 전일대비 생략"
            )
            return None
        pct = (c2 / c1 - 1.0) * 100.0
        if abs(pct) > 8.0:
            log_to_file(f"⚠️ [DAILY] {yahoo_symbol} 전일대비 {pct:+.2f}% 비정상 → 생략")
            return None
        return pct
    except Exception as e:
        log_to_file(f"⚠️ [DAILY] {yahoo_symbol} {e}")
        return None


def _second_thursday(year, month):
    d = datetime(year, month, 1)
    offset = (3 - d.weekday()) % 7
    return d + timedelta(days=offset + 7)

def kospi200_front_fut_codes():
    """
    KOSPI200 선물 근월/차근월/차차근월 코드.

    신형 코드 체계:
        A01 + 연도 끝자리 + 월 2자리

    예:
        2026년 09월물 -> A01609
        2026년 12월물 -> A01612
        2027년 03월물 -> A01603

    구형 코드:
        2024 -> 101Vxx
        2025 -> 101Wxx

    만기일: 해당 결제월의 두 번째 목요일
    """

    try:
        now = datetime.now(ZoneInfo("Asia/Seoul"))
    except Exception:
        now = datetime.now()

    codes = []

    for add in range(0, 25):

        total_month = now.month + add

        yy = now.year + (total_month - 1) // 12
        mo = (total_month - 1) % 12 + 1

        # KOSPI200 분기월물
        if mo not in (3, 6, 9, 12):
            continue

        exp = _second_thursday(yy, mo)

        # 이미 만기된 계약 제외
        if exp.date() < now.date():
            continue

        # ==========================================================
        # ★ 코드 체계
        #
        # 2025년 이하 -> 구형 101V09 / 101W09
        # 2026년 이후 -> 신형 A01609 / A01612
        #
        # 신형:
        # A01 + 연도끝자리 + 월2자리
        # ==========================================================
        if yy <= 2025:

            old_letters = {
                2024: "V",
                2025: "W",
            }

            letter = old_letters.get(yy)

            if not letter:
                continue

            code = f"101{letter}{mo:02d}"

        else:

            # ★ 정확한 신형 KOSPI200 코드
            code = f"A01{yy % 10}{mo:02d}"

        codes.append(code)

        if len(codes) >= 3:
            break

    if codes:
        log_to_file(
            f"✅ [K200F_CODE] 현재 유효 선물코드: {codes}"
        )
        return codes

    # 비상 fallback
    fallback = [
        "A01612",
        "A01603",
        "A01606",
    ]

    log_to_file(
        f"⚠️ [K200F_CODE] 자동 산출 실패 → fallback={fallback}"
    )

    return fallback

def fetch_k200_futures_quote():
    """
    KOSPI200 선물 현재가 조회.

    - 정규장: F  (지수선물)
    - 야간장: CM (야간선물)
    - 장 시작 전 08:45~09:00: 전일 야간선물 마지막 체결값이
      API에서 조회되면 그것을 사용.
    - 장 마감 후 15:45~18:00: 야간 개장 전 상태.

    KIS 국내선물옵션 현재가 API:
        TR_ID = FHMIF10000000
        GET /uapi/domestic-futureoption/v1/quotations/inquire-price

    반환:
        {
            "price": float,      # 현재/마지막 체결가
            "prev": float,       # 전일 선물 종가
            "pt": float,         # 전일 대비 포인트
            "pct": float,        # 전일 대비 %
            "code": str,         # 종목코드
            "session": str,      # 야간/주간/야간마감
            "market_div": str    # CM / F
        }

    실패 시 None
    """

    try:
        url = (
            f"{CONFIG.get('URL_BASE')}"
            f"/uapi/domestic-futureoption/v1/quotations/inquire-price"
        )

        headers = build_headers("FHMIF10000000")
        if not headers:
            log_to_file("⚠️ [K200F] API 헤더 생성 실패")
            return None

        # ----------------------------------------------------------
        # KST 기준 시간
        # ----------------------------------------------------------
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        hhmm = now.hour * 100 + now.minute

        # ----------------------------------------------------------
        # 세션 결정
        #
        # 18:00~06:00  → 야간선물 CM
        # 08:45~15:45  → 주간선물 F
        # 그 외         → 야간마감
        # ----------------------------------------------------------
        if hhmm >= 1800 or hhmm < 600:
            session = "야간"
            market_divs = ("CM", "F")
        elif 845 <= hhmm <= 1545:
            session = "주간"
            market_divs = ("F", "CM")
        else:
            session = "야간마감"
            # 장 시작 전에는 야간선물 마지막 시세를 우선
            # 장 마감 후 야간장 시작 전에는 주간 시세를 우선
            if hhmm < 845:
                market_divs = ("CM", "F")
            else:
                market_divs = ("F", "CM")

        # ----------------------------------------------------------
        # 최근월물 코드 탐색
        # ----------------------------------------------------------
        try:
            codes = kospi200_front_fut_codes()
        except Exception as e:
            log_to_file(f"⚠️ [K200F] 최근월물 코드 조회 실패: {e}")
            return None

        if not codes:
            log_to_file("⚠️ [K200F] 최근월물 코드가 없습니다.")
            return None

        # 문자열 정리 + 중복 제거
        clean_codes = []
        seen = set()

        for code in codes:
            code = str(code or "").strip().upper()
            if not code:
                continue
            if code in seen:
                continue
            seen.add(code)
            clean_codes.append(code)

        # ----------------------------------------------------------
        # 세션별 조회
        # ----------------------------------------------------------
        for div in market_divs:

            for code in clean_codes:

                try:
                    params = {
                        "FID_COND_MRKT_DIV_CODE": div,
                        "FID_INPUT_ISCD": code,
                    }

                    response = kis_request(
                        "GET",
                        url,
                        headers=headers,
                        params=params,
                        timeout=6,
                    )

                    data = response.json()

                    # ★ K200 선물 KIS 원본 응답 디버깅
                    log_to_file(
                        f"🔎 [K200F_RAW] code={code} div={div} "
                        f"rt_cd={data.get('rt_cd')} "
                        f"msg1={data.get('msg1')} "
                        f"msg_cd={data.get('msg_cd')} "
                        f"body={data}"
                    )

                    rt_cd = str(data.get("rt_cd", "")).strip()

                    if rt_cd != "0":
                        log_to_file(
                            f"⚠️ [K200F] 조회실패 "
                            f"code={code} div={div} "
                            f"rt_cd={rt_cd} "
                            f"msg={data.get('msg1', '')}"
                        )
                        continue

                    # ------------------------------------------------
                    # 중요:
                    # FHMIF10000000은 output1이 선물 상세정보
                    # output2/output3은 기초자산 정보
                    # ------------------------------------------------
                    out1 = data.get("output1")

                    if not isinstance(out1, dict):
                        log_to_file(
                            f"⚠️ [K200F] output1 형식 이상 "
                            f"code={code} div={div} "
                            f"type={type(out1).__name__}"
                        )
                        continue

                    # ------------------------------------------------
                    # 현재가
                    # ------------------------------------------------
                    price = _safe_float(
                        out1.get("futs_prpr")
                    )

                    # ------------------------------------------------
                    # 전일 대비 포인트
                    # ------------------------------------------------
                    pt = _safe_float(
                        out1.get("futs_prdy_vrss")
                    )

                    # ------------------------------------------------
                    # 전일 대비 %
                    # ------------------------------------------------
                    pct = _safe_float(
                        out1.get("futs_prdy_ctrt")
                    )

                    # ------------------------------------------------
                    # 전일 종가
                    # ------------------------------------------------
                    prev = _safe_float(
                        out1.get("futs_prdy_clpr")
                    )

                    # ------------------------------------------------
                    # 일부 API 응답에서는 다른 필드명만 오는 경우
                    # 방어적으로 보조값 사용
                    # ------------------------------------------------
                    if price <= 0:
                        price = _safe_float(
                            out1.get("prpr")
                            or out1.get("futs_prpr")
                        )

                    if prev <= 0:
                        prev = _safe_float(
                            out1.get("prdy_clpr")
                        )

                    # ------------------------------------------------
                    # API가 pt/pct를 비워주는 경우 직접 계산
                    # ------------------------------------------------
                    if price > 0 and prev > 0:

                        if abs(pt) < 1e-12:
                            pt = price - prev

                        if abs(pct) < 1e-12:
                            pct = ((price / prev) - 1.0) * 100.0

                    # ------------------------------------------------
                    # 현재가 없으면 잘못된 월물/세션일 가능성
                    # ------------------------------------------------
                    if price <= 0:
                        log_to_file(
                            f"⚠️ [K200F] 현재가 0 "
                            f"code={code} div={div} "
                            f"output1={str(out1)[:500]}"
                        )
                        continue

                    # ------------------------------------------------
                    # 로그
                    # ------------------------------------------------
                    log_to_file(
                        f"📡 [K200F] "
                        f"{code} "
                        f"div={div} "
                        f"{session} "
                        f"현재={price:.2f} "
                        f"전일종가={prev:.2f} "
                        f"대비={pt:+.2f}pt "
                        f"({pct:+.2f}%)"
                    )

                    return {
                        "price": price,
                        "prev": prev,
                        "pt": pt,
                        "pct": pct,
                        "code": code,
                        "session": session,
                        "market_div": div,
                    }

                except Exception as e:
                    log_to_file(
                        f"⚠️ [K200F] "
                        f"{code}/{div} 예외: {type(e).__name__}: {e}"
                    )
                    continue

        log_to_file(
            f"⚠️ [K200F] 근월물 시세 조회 실패 "
            f"| session={session} "
            f"| market_divs={market_divs} "
            f"| codes={clean_codes}"
        )

        return None

    except Exception as e:
        log_to_file(
            f"❌ [K200F] 전체 조회 예외: "
            f"{type(e).__name__}: {e}"
        )
        return None

def bias_from_daily_closes(closes):
    """5일·20일 수익률/이평 투표 → 상승/하락/중립."""
    if not closes or len(closes) < 6:
        return "중립", "일봉 부족", 0
    last = closes[-1]
    ret5 = (last / closes[-6] - 1.0) * 100.0
    ret20 = (last / closes[-21] - 1.0) * 100.0 if len(closes) >= 21 else None
    sma5 = sum(closes[-5:]) / 5.0
    sma20 = sum(closes[-20:]) / 20.0 if len(closes) >= 20 else None
    up5 = sum(1 for i in range(-5, 0) if closes[i] > closes[i - 1])

    votes = 0
    votes += 1 if ret5 > 0 else (-1 if ret5 < 0 else 0)
    if ret20 is not None:
        votes += 1 if ret20 > 0 else (-1 if ret20 < 0 else 0)
    votes += 1 if last > sma5 else (-1 if last < sma5 else 0)
    if sma20 is not None:
        votes += 1 if sma5 > sma20 else (-1 if sma5 < sma20 else 0)
    votes += 1 if up5 >= 3 else (-1 if up5 <= 2 else 0)

    if votes >= 2:
        bias = "상승"
    elif votes <= -2:
        bias = "하락"
    else:
        bias = "중립"

    parts = [f"5일 {ret5:+.2f}%", f"5일양봉 {up5}/5", f"종가/5이평 {last:.2f}/{sma5:.2f}"]
    if ret20 is not None:
        parts.insert(1, f"20일 {ret20:+.2f}%")
    if sma20 is not None:
        parts.append(f"5이평/20이평 {sma5:.2f}/{sma20:.2f}")
    return bias, " · ".join(parts), votes


def ret_nd(closes, n):
    if not closes or len(closes) < n + 1:
        return None
    return (closes[-1] / closes[-1 - n] - 1.0) * 100.0


def fetch_premarket_news(symbols, max_items=6):
    """Yahoo Finance 검색 API에서 장전 최신 뉴스/실적 관련 헤드라인을 수집한다."""
    import time as _time
    items = []
    seen = set()
    for symbol in symbols:
        try:
            url = "https://query1.finance.yahoo.com/v1/finance/search"
            params = {"q": symbol, "newsCount": 5, "quotesCount": 0, "enableFuzzyQuery": "false"}
            r = requests.get(url, params=params, timeout=5, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code != 200:
                continue
            data = r.json() or {}
            for n in data.get("news", []) or []:
                title = str(n.get("title") or "").strip()
                if not title:
                    continue
                key = title.lower()
                if key in seen:
                    continue
                seen.add(key)
                publisher = str(n.get("publisher") or "").strip()
                pub = n.get("providerPublishTime")
                if pub:
                    try:
                        ts = datetime.fromtimestamp(float(pub), tz=ZoneInfo("UTC")).astimezone(ZoneInfo("Asia/Seoul"))
                        age_h = (datetime.now(ZoneInfo("Asia/Seoul")) - ts).total_seconds() / 3600.0
                    except Exception:
                        age_h = 999.0
                else:
                    age_h = 999.0
                # 최신 기사와 실적/가이던스 관련 기사를 우선한다.
                low = title.lower()
                earn_kw = ("earnings", "guidance", "forecast", "revenue", "eps", "profit", "outlook",
                           "실적", "가이던스", "매출", "이익", "전망")
                is_earn = any(k in low for k in earn_kw)
                items.append((0 if age_h <= 24 else 1, 0 if is_earn else 1, age_h, symbol, publisher, title))
        except Exception as e:
            log_to_file(f"⚠️ [PREMARKET NEWS] {symbol} 조회 실패: {e}")
        _time.sleep(0.15)

    items.sort(key=lambda x: (x[0], x[1], x[2]))
    out = []
    for _, _, age_h, symbol, publisher, title in items[:max_items]:
        age_txt = f"{age_h:.1f}h" if age_h < 100 else "older"
        source = f"/{publisher}" if publisher else ""
        out.append(f"[{symbol}{source}, {age_txt}] {title[:150]}")
    return " · ".join(out) if out else "최신 뉴스 데이터 없음"

def ask_gemini_premarket(market, name, stat_bias, detail):
    """
    장 시작 직전 최신 세션 우선 가중치 기반 BULLISH/BEARISH 판단.

    핵심 원칙
    - USA: 전일 정규장 등락은 방향 판단에서 제외하고 장전/애프터 최신값 우선.
    - KOR: 전일 미국 정규장 등락은 배경으로만 취급하고,
           애프터/장전 최신값 + KOSPI200 선물을 우선.
    - KOR의 전일 KODEX200 일변화율은 오늘 09:00 방향 판단 근거에서 제외.
    """
    if not (GEMINI_ENABLED and GEMINI_API_KEY_CANDIDATES and _GENAI_OK and genai):
        return "중립", "Gemini 없음"

    system_instruction = (
        "당신은 한국 또는 미국 주식시장 장 시작 직전 방향성을 판단하는 "
        "엄격한 트레이딩 분석 AI다. "

        "목표는 당일 장초반 상승 또는 하락 방향을 판단하는 것이다. "

        "충분한 근거가 있으면 상승 또는 하락을 명확히 선택하고, "
        "상승과 하락 근거가 거의 같거나 데이터가 부족할 때만 중립을 선택한다. "

        "제공된 수치와 뉴스만 사용하며 없는 정보를 추측하지 않는다. "

        "가장 중요한 원칙은 '판단 시점에 가장 가까운 최신 세션의 가격 움직임'이다. "

        "USA 장전에서는 전일 정규장 등락률 자체를 방향 판단에 사용하지 말고, "
        "전일 정규 종가 대비 현재 장전/애프터 움직임과 NQ 선물을 우선한다. "

        "KOR 장전에서는 전일 미국 정규장 등락률과 전일 KODEX200 일등락률을 "
        "오늘 09:00 방향 판단의 직접 근거로 사용하지 않는다. "
        "대신 애프터/장전 최신 움직임과 KOSPI200 선물의 현재 방향을 우선한다. "

        "KOR 장전에서 '정규 -5%'와 '애프터 +1%'처럼 표시된 경우, "
        "정규 -5%는 과거 배경 정보이고 애프터 +1%가 최신 방향 신호다. "
        "두 값을 평균내거나 합계값으로 다시 판단하지 않는다. "

        "KOR에서 KOSPI200 전일 -3.74%와 같은 값은 이미 끝난 전일 국내장 결과이므로 "
        "오늘 시초 방향을 결정하는 직접 신호로 사용하지 않는다. "

        "USA 장전 핵심 가중치는 다음과 같다: "
        "NQ 20%, SOXL 12%, SOXX 8%, MU 8%, SKHY 5%, NVDA 7%, VIXY 7%(반대), "
        "SMH 6%, AVGO 6%, 원유 6%(반대), 금 5%(반대), "
        "미국채 TLT 5%(반대), TSM 3%, QQQ 2%. "

        "전쟁/지정학 국면에서는 원유·금·국채·VIXY가 같이 오르면 "
        "위험자산에 부정적으로 본다. "
        "10년 금리는 보조 지표다. "

        "MU는 메모리/반도체 대표 종목이므로 최신 장전/애프터 반응을 중요하게 본다. "
        "SOXL은 실제 매매 대상이고 SOXX/SMH는 반도체 섹터 방향 확인용이다. "

        "핵심 지표가 같은 방향이면 그 방향을 우선한다. "
        "지표가 충돌하면 최신 세션 데이터와 높은 가중치 지표를 우선한다. "

        "뉴스/실적은 현재 가격이 실제로 어떻게 반응했는지를 함께 판단한다. "
        "이미 가격에 충분히 반영된 과거 뉴스는 과대평가하지 않는다. "

        "JSON만 답한다. keys=bias,comment. "
        "bias는 반드시 상승|하락|중립 중 하나다. "
        "comment는 핵심 근거를 담은 한글 한 줄이다."
    )

    user_prompt = (
        f"시장={market}\n"
        f"분석대상={name}\n"
        f"판단시점={detail}\n"
        f"기존통계판단={stat_bias}\n\n"
        "아래 데이터는 판단 시점의 최신 시장 데이터다.\n\n"
        "공통 원칙:\n"
        "1) 최신 세션 가격 움직임을 가장 중요하게 본다.\n"
        "2) 과거 정규장 급등락은 배경 정보일 뿐 최신 방향 신호가 아니다.\n"
        "3) 뉴스는 현재 가격 반응과 함께 본다.\n\n"
        "KOR이면 추가 원칙:\n"
        "- 애프터/장전 최신 움직임을 최우선으로 본다.\n"
        "- KOSPI200 선물 현재 방향을 중요하게 본다.\n"
        "- 전일 미국 정규장 등락률은 방향 판단에서 제외한다.\n"
        "- 전일 KODEX200 등락률도 방향 판단에서 제외한다.\n"
        "- '합계' 수익률은 판단 근거로 재계산하지 않는다.\n\n"
        "USA이면 추가 원칙:\n"
        "- 장전/애프터 최신 움직임과 NQ 선물을 최우선으로 본다.\n"
        "- 전일 정규장 등락률은 방향 판단에서 제외한다.\n\n"
        "우선순위:\n"
        "① 최신 장전/애프터 가격 방향\n"
        "② NQ 선물(USA) / KOSPI200 선물(KOR)\n"
        "③ SOXL/SOXX/SMH 반도체 섹터\n"
        "④ MU/SKHY/AVGO/TSM/NVDA\n"
        "⑤ VIXY·원유·금·미국채\n"
        "⑥ QQQ\n"
        "⑦ 최신 뉴스/실적\n\n"
        "중립은 데이터가 부족하거나 최신 데이터 기준 상승·하락 근거가 "
        "실질적으로 비슷할 때만 사용한다.\n"
        "내부 계산과정은 출력하지 말고 최종 JSON만 출력한다."
    )

    last_error = None
    tried = []

    for model_name in GEMINI_MODEL_FALLBACKS:
        for key_label, api_key in GEMINI_API_KEY_CANDIDATES:
            tried.append(f"{key_label}/{model_name}")
            try:
                client = genai.Client(api_key=api_key)
                log_to_file(
                    f"🧠 [GEMINI 장전] {market} 호출 시도 "
                    f"KEY={key_label} MODEL={model_name}"
                )

                response = client.models.generate_content(
                    model=model_name,
                    contents=user_prompt,
                    config=genai_types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        max_output_tokens=2048,
                        response_mime_type="application/json",
                    ),
                )

                raw = getattr(response, "text", "") or ""
                log_to_file(
                    f"🧾 [GEMINI 장전] {market} KEY={key_label} "
                    f"MODEL={model_name} RAW={raw[:300]}"
                )

                try:
                    data = json.loads(raw)
                except json.JSONDecodeError as je:
                    m = re.search(r'"bias"\s*:\s*"(상승|하락|중립)"', raw)
                    if m:
                        bias = m.group(1)
                        log_to_file(
                            f"⚠️ [GEMINI 장전] {market} JSON 일부 손상 "
                            f"→ bias 복구={bias} | KEY={key_label} "
                            f"MODEL={model_name}: {je}"
                        )
                        return bias, "AI 응답 JSON 일부 손상(방향 복구)"
                    raise

                bias = str(data.get("bias") or "중립").strip()
                if bias not in ("상승", "하락", "중립"):
                    bias = "중립"

                comment = str(data.get("comment") or "").strip()[:120]
                if not comment:
                    comment = "코멘트 없음"

                return bias, comment

            except Exception as e:
                last_error = e
                log_to_file(
                    f"⚠️ [GEMINI 장전] {market} 실패 "
                    f"KEY={key_label} MODEL={model_name}: "
                    f"{type(e).__name__}: {e}"
                )
                continue

    log_to_file(
        f"❌ [GEMINI 장전] {market} 모든 모델 호출 실패 | "
        f"시도={','.join(tried)} | 마지막오류={last_error}"
    )
    return "중립", "호출 실패"


def send_premarket_bias(market, stage="OPEN"):
    """
    장 시작 직전 방향성 판단.

    KOR:
      - 전일 정규장 / 전일 KODEX200 일등락은 참고 표시만
      - 애프터/장전 최신 세션을 통계와 Gemini 판단에 우선 사용
      - KOSPI200 선물 현재 방향을 별도 핵심 데이터로 사용

    USA:
      - 전일 정규장은 참고 표시만
      - 현재 장전/애프터 + NQ 선물 중심
    """

    extra = []
    gemini_news = ""
    kor_gemini_lines = []

    # ==============================================================
    # KOREA
    # ==============================================================
    if market == "KOR":

        name = "KOSPI200"
        when = "국장 09:00 직전"
        LIVE_CONFIG["_PREMARKET_REF"] = "latest_session"

        peer_symbols = {
            "MU": "마이크론",
            "SKHY": "하이닉스ADR",
            "NVDA": "엔비디아",
            "AVGO": "브로드컴",
            "TSM": "TSMC",
            "SOXL": "SOXL",
            "SOXX": "SOXX",
            "SMH": "SMH",
            "VIXY": "VIXY",
            "CL=F": "원유",
            "GC=F": "금",
            "TLT": "미국채",
            "^TNX": "10년금리",
        }

        peer_changes = {}
        latest_session_label = {}

        for symbol, label in peer_symbols.items():
            price, ref, pct, ts = fetch_yahoo_last_change(symbol)

            if pct is None:
                pct = fetch_yahoo_daily_change(symbol)

            if pct is None:
                continue

            # 최신 판단값:
            # AH/장전 값이 별도로 있으면 그것을 우선.
            # 없으면 fetch_yahoo_last_change()의 최신값 사용.
            ah_p = LIVE_CONFIG.get(f"_PREMARKET_AH_{symbol}")
            rth_p = LIVE_CONFIG.get(f"_PREMARKET_RTH_{symbol}")
            combo_p = LIVE_CONFIG.get(f"_PREMARKET_COMBO_{symbol}")
            sess = str(
                LIVE_CONFIG.get(f"_PREMARKET_SESS_{symbol}") or ""
            ).strip()

            judge_pct = ah_p if ah_p is not None else pct
            peer_changes[symbol] = float(judge_pct)

            if ah_p is not None:
                session_text = (
                    "장전" if sess == "장전"
                    else "애프터" if sess == "애프터"
                    else "최신"
                )
            else:
                session_text = "최신"

            latest_session_label[symbol] = session_text

            # Telegram 표시용: 합계/정규/최신을 모두 표시
            parts = []

            if combo_p is not None:
                parts.append(f"합계{float(combo_p):+.2f}%")

            if rth_p is not None:
                parts.append(f"정규{float(rth_p):+.2f}%")

            if ah_p is not None:
                parts.append(f"{session_text}{float(ah_p):+.2f}%")
            else:
                parts.append(f"최신{float(judge_pct):+.2f}%")

            detail_s = "/".join(parts)

            if price:
                extra.append(f"{label} {price:.2f}({detail_s})")
            else:
                extra.append(f"{label} {detail_s}")

            # Gemini에는 과거 정규/합계 값을 보내지 않고
            # 최신 판단값만 보냄.
            kor_gemini_lines.append(
                f"{label}={float(judge_pct):+.2f}% [{session_text}]"
            )

        # ----------------------------------------------------------
        # KOSPI200 선물: 장전 방향 판단 핵심
        # ----------------------------------------------------------
        k200f = fetch_k200_futures_quote()

        if k200f:
            extra.append(
                f"K200{k200f['session']}선물 "
                f"{k200f['price']:.2f}"
                f"({k200f['pt']:+.2f}pt/{k200f['pct']:+.2f}%)"
            )

            kor_gemini_lines.append(
                f"KOSPI200선물={k200f['pct']:+.2f}% "
                f"(현재 {k200f['price']:.2f})"
            )

        # ----------------------------------------------------------
        # 통계: 최신 세션 방향만 사용
        # ----------------------------------------------------------
        weights = {
            "SOXL": 2.0,
            "SOXX": 2.0,
            "MU": 2.0,
            "SKHY": 2.5,
            "NVDA": 2.0,
            "AVGO": 1.5,
            "TSM": 1.5,
            "SMH": 1.0,
            "VIXY": 1.5,
            "CL=F": 1.5,
            "GC=F": 1.2,
            "TLT": 1.2,
        }

        weighted_sum = 0.0
        weighted_count = 0.0

        for symbol, weight in weights.items():
            pct = peer_changes.get(symbol)
            if pct is None:
                continue

            # 안전자산/리스크 지표는 반대 방향으로 해석
            if symbol in ("VIXY", "CL=F", "GC=F", "TLT"):
                pct = -pct

            if pct > 0:
                direction = 1.0
            elif pct < 0:
                direction = -1.0
            else:
                direction = 0.0

            weighted_sum += direction * weight
            weighted_count += weight

        # KODEX200 일변화율은 표시만 하고 통계/AI 방향 판단에서 제외.
        k200 = fetch_yahoo_daily_change("069500.KS")
        if k200 is None:
            k200 = fetch_yahoo_daily_change("^KS11")

        if k200 is not None:
            extra.append(f"KODEX200 전일참고{k200:+.2f}%")
            kor_gemini_lines.append(
                f"KODEX200 전일등락={k200:+.2f}% [참고만, 방향판단 제외]"
            )

        if weighted_count > 0:
            score = weighted_sum / weighted_count

            if score >= 0.35:
                stat_bias = "상승"
            elif score <= -0.35:
                stat_bias = "하락"
            else:
                stat_bias = "중립"
        else:
            stat_bias = "중립"

        news = fetch_premarket_news(
            [
                "MU", "SKHY", "NVDA", "AVGO", "TSM",
                "SOXL", "SOXX", "VIXY", "CL=F", "GC=F"
            ],
            max_items=6,
        )
        log_to_file(f"📰 [장전뉴스][KOR] {news}")
        gemini_news = news

        detail = "\n".join(extra) if extra else "미국 장전 데이터 없음"

        # Gemini 전용 데이터:
        # 정규/합계 숫자를 아예 전달하지 않고 최신값만 전달.
        kor_latest_detail = (
            "KOR 최신세션 판단데이터\n"
            + "\n".join(kor_gemini_lines)
        )

    # ==============================================================
    # USA
    # ==============================================================
    else:

        LIVE_CONFIG["_PREMARKET_REF"] = "last_rth"
        name = "SOXL"

        if str(stage).upper() == "MANUAL":
            when = "수동 /ai(/ge,/gem) · 미장 장전만"
        else:
            when = "뉴욕 09:30 직전 (섬머타임이면 한국 22:30)"

        usa_symbols = [
            ("NQ=F", "NQ선물"),
            ("SOXL", "SOXL"),
            ("SOXX", "SOXX"),
            ("SMH", "SMH"),
            ("MU", "마이크론"),
            ("SKHY", "하이닉스ADR"),
            ("NVDA", "엔비디아"),
            ("AVGO", "브로드컴"),
            ("TSM", "TSMC"),
            ("VIXY", "VIXY"),
            ("QQQ", "QQQ"),
            ("CL=F", "원유"),
            ("GC=F", "금"),
            ("TLT", "미국채"),
            ("^TNX", "10년금리"),
        ]

        usa_data = {}
        extra_lines = []

        for symbol, label in usa_symbols:
            price, ref, pct, ts = fetch_yahoo_last_change(symbol)
            if pct is None:
                continue

            ah_p = LIVE_CONFIG.get(f"_PREMARKET_AH_{symbol}")
            rth_p = LIVE_CONFIG.get(f"_PREMARKET_RTH_{symbol}")
            combo_p = LIVE_CONFIG.get(f"_PREMARKET_COMBO_{symbol}")
            sess = str(
                LIVE_CONFIG.get(f"_PREMARKET_SESS_{symbol}") or ""
            )

            judge_pct = ah_p if ah_p is not None else pct

            usa_data[symbol] = {
                "price": price,
                "pct": float(judge_pct),
            }

            bits = []

            if combo_p is not None:
                bits.append(f"합계{float(combo_p):+.2f}%")

            if rth_p is not None:
                bits.append(f"정규{float(rth_p):+.2f}%")

            if ah_p is not None:
                tag = (
                    "장전" if sess == "장전"
                    else "애프터" if sess == "애프터"
                    else "최신"
                )
                bits.append(f"{tag}{float(ah_p):+.2f}%")
            else:
                bits.append(f"장전{float(judge_pct):+.2f}%")

            detail_s = "/".join(bits)

            if price is not None:
                extra_lines.append(
                    f"{label} {price:.2f}({detail_s})"
                )
            else:
                extra_lines.append(f"{label} ({detail_s})")

        weights = {
            "NQ=F": 0.20,
            "SOXL": 0.12,
            "SOXX": 0.08,
            "MU": 0.08,
            "SKHY": 0.05,
            "NVDA": 0.07,
            "VIXY": 0.07,
            "SMH": 0.06,
            "AVGO": 0.06,
            "CL=F": 0.06,
            "GC=F": 0.05,
            "TLT": 0.05,
            "TSM": 0.03,
            "QQQ": 0.02,
        }

        weighted_score = 0.0
        available_weight = 0.0

        for symbol, weight in weights.items():
            item = usa_data.get(symbol)
            if not item:
                continue

            pct = item.get("pct")
            if pct is None:
                continue

            pct = float(pct)

            if symbol in ("VIXY", "CL=F", "GC=F", "TLT"):
                pct = -pct

            if pct >= 0.20:
                direction_score = min(pct / 0.50, 1.0)
            elif pct <= -0.20:
                direction_score = max(pct / 0.50, -1.0)
            else:
                direction_score = (pct / 0.20) * 0.25

            weighted_score += direction_score * weight
            available_weight += weight

        if available_weight >= 0.40:
            normalized_score = weighted_score / available_weight

            if normalized_score >= 0.20:
                stat_bias = "상승"
            elif normalized_score <= -0.20:
                stat_bias = "하락"
            else:
                stat_bias = "중립"
        else:
            stat_bias = "중립"
            normalized_score = 0.0

        extra_lines.append(f"장전통계점수={normalized_score:+.2f}")
        extra_lines.append(
            f"사용데이터={available_weight * 100:.0f}%"
        )

        news = fetch_premarket_news(
            [
                "NQ=F", "SOXL", "SOXX", "MU", "SKHY",
                "NVDA", "AVGO", "CL=F", "GC=F"
            ],
            max_items=6,
        )
        log_to_file(f"📰 [장전뉴스][USA] {news}")
        gemini_news = news

        detail = (
            "\n".join(extra_lines)
            if extra_lines
            else "미국 장전 데이터 없음"
        )

        kor_latest_detail = ""

    # ==============================================================
    # Gemini 입력 데이터
    # ==============================================================
    stage_line = f"판단시점={stage}"

    if str(market).upper() == "KOR":
        # KOR은 최신 세션만 Gemini에 전달.
        gemini_detail = f"{stage_line}\n{kor_latest_detail}"
    else:
        gemini_detail = f"{stage_line}\n{detail}"

    if gemini_news:
        gemini_detail = (
            f"{gemini_detail}\n최신뉴스: {gemini_news}"
        )

    ai_bias, ai_comment = ask_gemini_premarket(
        market,
        name,
        stat_bias,
        gemini_detail,
    )

    # ==============================================================
    # Gemini 실패 여부
    # ==============================================================
    gemini_failed = (
        not ai_comment
        or ai_comment in (
            "호출 실패",
            "Gemini 없음",
            "코멘트 없음",
        )
    )

    if gemini_failed:
        final = stat_bias
        agree = "AI실패→통계"
    else:
        final = (
            ai_bias
            if ai_bias in ("상승", "하락", "중립")
            else stat_bias
        )

        if final == stat_bias:
            agree = "AI·통계 일치"
        else:
            agree = "AI 가중판단 우선"

    # ==============================================================
    # 최종 표시
    # ==============================================================
    final_emoji = (
        "🟢" if final == "상승"
        else "🔴" if final == "하락"
        else "⚪"
    )

    stock_block = "\n".join(
        (ln if str(ln).startswith("•") else f"• {ln}")
        for ln in str(detail).split("\n")
        if str(ln).strip()
    ) or "• 데이터 없음"

    if str(market).upper() == "USA":
        msg = (
            f"📌 [장전 {market}] {name}\n"
            f"• 최종판단: {final_emoji} {final} ({agree})\n"
            f"• 대비: {when}\n"
            f"• 통계판단: {stat_bias} (정규 제외, 장전 최신값 우선)\n"
            f"• {stage_line}\n"
            f"{stock_block}\n"
            f"• AI판단: {ai_bias} | {ai_comment}\n"
            f"• 정규장 등락은 참고만 하고 최신 장전/애프터를 우선 반영. "
            f"엔진 신호 아님"
        )
    else:
        msg = (
            f"📌 [장전 {market}] {name}\n"
            f"• 최종판단: {final_emoji} {final} ({agree})\n"
            f"• 대비: {when}\n"
            f"• 통계판단: {stat_bias} "
            f"(애프터/장전 최신값 + K200선물 우선)\n"
            f"• {stage_line}\n"
            f"{stock_block}\n"
            f"• AI판단: {ai_bias} | {ai_comment}\n"
            f"• 전일 정규장/KODEX200은 참고만. "
            f"최신 장전·애프터 세션을 우선 반영. 엔진 신호 아님"
        )

    log_to_all(
        COL_SUMM,
        msg,
    )

    send_telegram_message(msg)



def check_pre_market_time():
    """장전 Gemini 브리핑. KOR 1회 + USA 정규장 시작 직전 1회."""
    global KOR_NOTIFY_DONE, USA_EARLY_NOTIFY_DONE, USA_OPEN_NOTIFY_DONE

    now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
    now_ny = datetime.now(ZoneInfo("America/New_York"))
    kst_time = now_kst.strftime("%H%M")
    ny_time = now_ny.strftime("%H%M")

    if kst_time == "0000":
        KOR_NOTIFY_DONE = False
        USA_EARLY_NOTIFY_DONE = False
        USA_OPEN_NOTIFY_DONE = False

    # 한국장: 09:00 시작 직전 1회
    if now_kst.weekday() < 5 and "0845" <= kst_time < "0900" and not KOR_NOTIFY_DONE:
        send_premarket_bias("KOR", stage="OPEN")
        KOR_NOTIFY_DONE = True

    # 미국 정규장: 뉴욕 09:20~09:30 (DST면 KST 22:20, 표준시면 23:20)
    if now_ny.weekday() < 5 and "0920" <= ny_time < "0930" and not USA_OPEN_NOTIFY_DONE:
        send_premarket_bias("USA", stage="OPEN")
        USA_OPEN_NOTIFY_DONE = True



def check_market_time():
    """장 시간 검사 및 장마감 임박 시 강제 청산"""
    mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
    kst_str = now_kst.strftime("%H%M")
    now_ny = datetime.now(ZoneInfo("America/New_York"))
    ny_str = now_ny.strftime("%H%M")

    if mode == "KOR":
        if "1520" <= kst_str <= "1530":
            if LIVE_CONFIG.get("MARKET_CLOSE_DONE"):
                return False
            if not LIVE_CONFIG.get("MARKET_CLOSE_NOTIFIED"):
                close_msg = "⏰ [장마감 청산] 국내장 마감 임박 (15:20) → 보유 포지션 전량 청산 개시"
                log_to_all(COL_SUMM, close_msg)
                send_telegram_message(close_msg)
                LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = True
            close_all_positions_at_market_close()
            return False
        elif kst_str > "1530" or kst_str < "0900":
            if now_kst.second < 10:
                log_to_file(f"🛑 [KOR 장마감] 현재 시각({now_kst.strftime('%H:%M')}) - 정규장 외 시간")
            return False
        LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False

    elif mode == "USA":
        # 정규장만: 뉴욕 09:30~16:00. 프리/애프터/한투 주간 데이타임 없음
        now_ny = datetime.now(ZoneInfo("America/New_York"))
        ny_str = now_ny.strftime("%H%M")
        if now_ny.weekday() >= 5:
            if now_ny.second < 10:
                log_to_file(f"🛑 [USA 주말] 뉴욕 {now_ny.strftime('%H:%M')}")
            return False
        if "0930" <= ny_str < "1545":
            LIVE_CONFIG["USA_SESSION"] = "REGULAR"
            LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
            return True
        if "1545" <= ny_str <= "1600":
            if not LIVE_CONFIG.get("MARKET_CLOSE_DONE", False):
                close_msg = (
                    f"⏰ [장마감 청산] 미국 정규장 마감 임박 (뉴욕 {now_ny.strftime('%H:%M')}) → 전량 청산"
                )
                log_to_all(COL_SUMM, close_msg)
                send_telegram_message(close_msg)
                close_all_positions_at_market_close()
            return False
        if now_ny.second < 10:
            kst = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%H:%M")
            log_to_file(
                f"🛑 [USA 장외] NY {now_ny.strftime('%H:%M')} / KST {kst} "
                f"— 정규장만 (NY 09:30~16:00, DST면 한국 22:30~05:00)"
            )
        return False

    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
    return True


def resolve_session_mode():
    """AUTO: 국장 08:50~15:30 KST → WAIT → USA 정규 09:30~16:00 ET. 시트 KOR/USA는 고정."""
    raw = str(
        LIVE_CONFIG.get("RAW_CURRENT_MODE")
        or LIVE_CONFIG.get("MarketType")
        or "AUTO"
    ).strip().upper()
    if raw in ("TREND", "SIDEWAYS", "", "NONE", "AUTO"):
        raw = "AUTO"
    if raw in ("KOR", "USA"):
        return raw, raw

    now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
    now_ny = datetime.now(ZoneInfo("America/New_York"))
    kst_wd = now_kst.weekday()
    kst_t = now_kst.strftime("%H%M")
    if kst_wd < 5 and "0850" <= kst_t < "1530":
        return "AUTO", "KOR"
    if is_usa_regular_hours(now_ny):
        return "AUTO", "USA"
    return "AUTO", "WAIT"


def log_mode_keepalive(mode, raw_mode=None):
    """같은 모드 유지 로그는 일정 간격으로만 남긴다."""
    key = f"{mode}:{raw_mode}"
    now_ts = time.time()
    last_ts = _LAST_MODE_KEEPALIVE_LOG.get(key, 0.0)
    if now_ts - last_ts < MODE_KEEPALIVE_LOG_INTERVAL_SEC:
        return
    _LAST_MODE_KEEPALIVE_LOG[key] = now_ts
    if raw_mode is None:
        log_to_file(f"ℹ️ [MODE] 유지: {mode}")
    else:
        log_to_file(f"ℹ️ [MODE] 유지: {mode} (MarketType={raw_mode})")


def log_event_keepalive(key, msg, interval_sec=EVENT_KEEPALIVE_LOG_INTERVAL_SEC):
    """반복 상태 이벤트는 일정 간격으로만 남긴다."""
    now_ts = time.time()
    last_ts = _LAST_EVENT_KEEPALIVE_LOG.get(key, 0.0)
    if now_ts - last_ts < interval_sec:
        return
    _LAST_EVENT_KEEPALIVE_LOG[key] = now_ts
    log_to_file(msg)

def update_hybrid_market_mode():
    """시장 모드 자동 전환 (AUTO / KOR / USA / WAIT)"""
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV

    try:
        raw_mode, target_mode = resolve_session_mode()

        LIVE_CONFIG["CURRENT_MODE"] = target_mode
        LIVE_CONFIG["RAW_CURRENT_MODE"] = raw_mode

        if target_mode == "USA":
            CURRENT_LEV, CURRENT_INV = USA_LEV, USA_INV
        elif target_mode == "KOR":
            CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV

        if target_mode != CURRENT_MODE:
            old_mode = CURRENT_MODE
            CURRENT_MODE = target_mode

            # =====================================================
            # KOR
            # =====================================================
            if target_mode == "KOR":
                LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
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
                LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["PENDING_SIGNAL"] = None
                LIVE_CONFIG["PENDING_COUNT"] = 0
                LIVE_CONFIG["PENDING_BAR_KEY"] = None

                msg = (
                    f"🇺🇸 [MODE] {old_mode} → "
                    f"USA 정규장 (NY 09:30~16:00)"
                )

                log_to_all(COL_SUMM, msg)
                send_telegram_message(msg)

            # =====================================================
            # WAIT
            # =====================================================
            elif target_mode == "WAIT":
                msg = (
                    f"☕ [MODE] {old_mode} → "
                    f"WAIT (MarketType={raw_mode})"
                )

                log_to_file(msg)

        else:
            log_mode_keepalive(CURRENT_MODE, raw_mode)

    except Exception as e:
        log_to_file(
            f"❌ [MODE] update_hybrid_market_mode 오류: {e}"
        )



# ==============================================================================
# 13. Risk / Stop-Loss Thread
# ==============================================================================
def _lev_inv_sets():
    lev = {str(KOR_LEV).upper(), str(USA_LEV).upper(), str(CURRENT_LEV or "").upper()}
    inv = {str(KOR_INV).upper(), str(USA_INV).upper(), str(CURRENT_INV or "").upper()}
    return lev, inv


def position_aligned_with_trend(ticker: str) -> bool:
    """엔진 방향과 보유 종목이 같으면 True (손절하지 않음)."""
    trend = str(LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")).upper()
    t = str(ticker or "").strip().upper()
    lev, inv = _lev_inv_sets()
    if trend == "BULLISH" and t in lev:
        return True
    if trend == "BEARISH" and t in inv:
        return True
    return False


def position_on_correct_st_side(ticker: str) -> bool:
    """가격이 ST 올바른 쪽에 있으면 소프트스탑 매도 금지."""
    t = str(ticker or "").strip().upper()
    lev, inv = _lev_inv_sets()
    st_val = float(LIVE_CONFIG.get("SUPER_TREND_VALUE") or 0)
    st_dir = LIVE_CONFIG.get("SUPER_TREND_DIR")
    px = float(LIVE_CONFIG.get("LAST_PRICE") or 0)
    if st_val <= 0:
        return False
    if t in lev and (st_dir == 1 or st_dir == 1.0 or str(st_dir) == "1"):
        if px <= 0 or px >= st_val:
            return True
    if t in inv and (st_dir == -1 or st_dir == -1.0 or str(st_dir) == "-1"):
        if px <= 0 or px <= st_val:
            return True
    return False


def check_market_trend_reversal(ticker: str, mode: str = "KOR") -> bool:
    """
    대장주/지수 추세 확인 → 소프트스탑 매도 유예 여부
    True = 유예(Hold), False = 즉시 매도
    """
    try:
        ref_ticker = "005930" if mode == "KOR" else "SOXL"
        df = fetch_market_dataframe(ref_ticker, mode=mode)

        if df is not None and not df.empty and len(df) >= 2:
            price_col = "stck_prpr" if "stck_prpr" in df.columns else "close"
            c_now = float(df[price_col].iloc[-1])
            # open 컬럼이 없을 수 있으므로 이전 종가로 대체
            o_now = float(df[price_col].iloc[-2]) if len(df) >= 2 else c_now

            is_bullish = c_now > o_now
            is_bearish = c_now < o_now

            if ticker in (KOR_LEV, USA_LEV):
                return is_bullish
            elif ticker in (KOR_INV, USA_INV):
                return is_bearish
    except Exception as e:
        log_to_file(f"⚠️ [TREND_CHECK] 추세 확인 실패: {e}")
    return False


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
            record_full_sell_pnl(ticker, ret_pct=current_ret, source="STOP")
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


def run_switch(mode, buy_ticker, label, source="SWITCH"):
    """전량 매도 후 buy_ticker 매수. /sw 와 FAST 참고 스위칭 공용."""
    global STOP_LOSS_COOLDOWN_UNTIL, MANUAL_PROTECTED_TICKERS

    mode = mode if mode in ("KOR", "USA") else (
        CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"
    )
    _, _, holdings = account_balance(mode=mode, force=True)
    holdings = holdings or {}
    STOP_LOSS_COOLDOWN_UNTIL = time.time() + 60
    send_telegram_message(f"🔄 [{source}] {mode} {label} 전환 중...")

    sold_any = False
    for ticker, data in list(holdings.items()):
        raw_qty = float(data.get("qty", 0) or 0)
        sell_qty = int(raw_qty) if mode == "KOR" else raw_qty
        if sell_qty <= 0:
            continue
        order_price = fetch_current_price(ticker, mode=mode) if mode == "USA" else None
        res = execute_order(ticker, "SELL", sell_qty, order_price=order_price, is_manual=True, mode=mode)
        log_to_file(f"💰 [{source}][{ticker}] 매도 {sell_qty}주 {'OK' if res else 'FAIL'}")
        if res:
            sold_any = True
            wait_until_sold(ticker, mode, timeout=2.0, interval=0.25)
    if sold_any:
        time.sleep(0.35)

    res = execute_buy(buy_ticker, mode=mode, is_manual=True, fast=True)
    LIVE_CONFIG["HUMAN_ASK_AGAINST"] = True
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
    send_telegram_message(
        f"⚠️ [{source}] {buy_ticker} 매수 결과: 실패 또는 잔고 부족"
    )
    return False


def handle_telegram_command(text, chat_id):
    global IS_ENGINE_RUNNING, OBSERVATION_MODE, TRADING_SHUTDOWN_TODAY, TODAY_LOSS_COUNT, LIVE_CONFIG
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV
    global MANUAL_PROTECTED_TICKERS, STOP_LOSS_COOLDOWN_UNTIL
    global TODAY_TRADE_COUNT, BUY_DISABLED, CONSECUTIVE_LOSS_COUNT, TODAY_CUMULATIVE_LOSS_PCT

    parts = text.strip().split()
    if not parts:
        return
    cmd = parts[0].lower()

    log_to_file(f"📥 [TELEGRAM] 명령 수신: {text}")

    try:
        sync_sheet_settings()
        log_to_file("🔄 [TELEGRAM] 메시지 수신에 따른 구글 시트 자동 동기화 완료")
    except Exception as e:
        log_to_file(f"⚠️ [TELEGRAM] 구글 싱크 중 오류: {e}")

    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV

    if cmd in ["/help", "/도움말"]:
        msg = (
            "🤖 WaveEngine 텔레그램 명령어 안내\n\n"
            "• /help 또는 /도움말 : 명령어 안내\n"
            "• /status 또는 /상태 : 시스템 현황 및 잔고 조회\n"
            "• /reset 또는 /리셋 : 당일 셧다운/손절횟수/보호종목 등 상태 변수 초기화\n"
            "• /sync 또는 /싱크 : 구글 시트 설정값 즉시 동기화\n"
            "• /ai : 15:30 후=미장, 미장 정규 종료(새벽)~국장=국장\n"
            "• /ai usa / /ai kor : 시장 지정\n"
            "• /mode kor / /mode usa / /mode auto : 매매 시장 모드 변경\n"
            "• /stop : 자동 매매 전체 즉시 중지 (매수/매도 모두 정지)\n"
            "• /stop2 : 신규 매수만 중지 (기존 포지션 매도는 정상 실행)\n"
            "• /start : 매매 엔진 재개, 매수 금지 해제 및 셧다운 해제\n"
            "• /buy lev / /buy inv : 대표 종목 최대(MAX) 매수\n"
            "• /buy [종목] [수량/max] : 지정 종목 수동 매수\n"
            "• /sell : 현재 모드 보유 종목 전량 매도\n"
            "• /sell lev / /sell inv : 대표 종목 전량 매도\n"
            "• /sell [종목] [수량/max] : 지정 종목 수동 매도\n"
            "• /sw : 보유 포지션 반대 전환 (인버스→레버리지 / 레버리지→인버스)\n"
            "• /sw lev 또는 /switch lev : 전량 매도 후 레버리지 매수\n"
            "• /sw inv 또는 /switch inv : 전량 매도 후 인버스 매수\n"
            "• /ob on : 관망(신호만, 실주문 차단)\n"
            "• /ob off : 자동매매 전환 (실주문 허용)\n"
            "• /fast on : ST 근접 참고 조건이면 /sw 자동 실행\n"
            "• /fast off : 참고 알림만 (기본)"
        )
        send_telegram_message(msg)

    elif cmd in ["/re","/reset", "/리셋"]:
        reset_daily_variables()
        BUY_DISABLED = False
        STOP_LOSS_COOLDOWN_UNTIL = 0
        MANUAL_PROTECTED_TICKERS.clear()
        LIVE_CONFIG["_LAST_FLAT_FILL"] = None
        LIVE_CONFIG["_LAST_OBS_DECISION"] = None

        try:
            account_balance(mode="ALL", force=True)
        except Exception:
            pass

        max_c = int(LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 3) or 3)
        max_p = float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5) or 1.5)
        log_to_file("🔄 [RESET] 텔레그램 /reset — 셧다운·연속손실·누적손실 초기화")
        send_telegram_message(
            "🔄 /reset 완료 — 당일 리스크 상태 초기화\n\n"
            "• 당일 셧다운: 🟢 해제\n"
            "• 매수: 🟢 허용\n"
            f"• 연속 손실: 0 / {max_c}\n"
            f"• 누적 손실률: 0.00% / {max_p:.2f}%\n"
            "• 당일 손절·매매 횟수: 0\n"
            "• 손절 쿨다운·보호종목: 초기화"
        )

    elif cmd in ["/sy","/sync", "/싱크", "/sheet"]:
        send_telegram_message("🔄 구글 시트 설정 동기화를 시작합니다...")
        try:
            sync_sheet_settings()
            send_telegram_message("✅ 구글 시트 설정값 동기화가 완료되었습니다.")
        except Exception as e:
            send_telegram_message(f"❌ 구글 시트 동기화 실패:\n<code>{e}</code>")

    elif cmd in ["/ai","/ge","/gem", "/gemini"]:
        # 국장 중=KOR, 15:30~미장정규=USA, 미장 종료(NY 16:00 / 한국 새벽)~국장 전=KOR
        arg = parts[1].lower() if len(parts) >= 2 else ""
        now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
        now_ny = datetime.now(ZoneInfo("America/New_York"))
        hhmm = now_kst.strftime("%H%M")
        if arg in ("usa", "us", "미장", "soxl"):
            market = "USA"
        elif arg in ("kor", "kr", "국장"):
            market = "KOR"
        elif "0850" <= hhmm < "1530":
            market = "KOR"
        elif is_usa_regular_hours(now_ny) or hhmm >= "1530":
            market = "USA"
        else:
            market = "KOR"

        try:
            send_telegram_message(
                f"🧠 Gemini 분석 중 | {market} | KST {now_kst.strftime('%H:%M')}"
            )
            send_premarket_bias(market, stage="MANUAL")
        except Exception as e:
            log_to_file(f"⚠️ [GEM/MANUAL] 호출 실패: {e}")
            send_telegram_message(f"⚠️ Gemini 수동 문의 실패: {e}")

    elif cmd in ["/ob", "/obs", "/observation", "/관망"]:
        arg = parts[1].lower() if len(parts) >= 2 else ""
        if arg in ("off", "false", "0", "live", "자동"):
            OBSERVATION_MODE = False
            LIVE_CONFIG["OBSERVATION_MODE"] = False
            LIVE_CONFIG["STOP_ARM_TS"] = time.time() + 180
            send_telegram_message(
                "🔴 관망 해제 → 자동매매 ON\n"
                "엔진 신호로 실제 매수/매도가 나갑니다.\n"
                "※ 3분간 기존 포지션 손절 유예. BULLISH+레버리지 / BEARISH+인버스는 손절하지 않습니다."
            )
        elif arg in ("on", "true", "1", "관망"):
            OBSERVATION_MODE = True
            LIVE_CONFIG["OBSERVATION_MODE"] = True
            send_telegram_message(
                "👁️ 관망 ON → 실주문 차단\n"
                "신호는 1회만 옵니다. 수동은 /sw /buy /sell"
            )
        else:
            send_telegram_message(
                f"현재 관망: {'ON' if is_observation_mode() else 'OFF'}\n"
                "/ob on  또는  /ob off"
            )

    elif cmd in ["/fa","/fast", "/패스트"]:
        arg = parts[1].lower() if len(parts) >= 2 else ""
        if arg in ("on", "true", "1"):
            save_fast_switch(True)
            send_telegram_message(
                "🟢 FAST ON\n"
                "ST 근접 [참고] 조건이면 묻지 않고 /sw 합니다.\n"
                "끄려면 /fast off"
            )
        elif arg in ("off", "false", "0"):
            save_fast_switch(False)
            send_telegram_message(
                "🔴 FAST OFF\n"
                "ST 근접 시 [참고] 알림만 보내고 스위칭하지 않습니다."
            )
        else:
            send_telegram_message(
                f"현재 FAST: {'🟢 On' if is_fast_switch() else '🔴 Off'}\n"
                "/fast on  또는  /fast off"
            )

    elif cmd in ["/st","/status", "/상태"]:
        k_tot, k_cash, k_hold, u_tot, u_cash, u_hold = account_balance(mode="ALL", force=True)

        def _fmt_holdings(holdings, currency_prefix=""):
            lines = []
            for tk, data in holdings.items():
                lines.append(f"   └ {tk}: {data['qty']}주 (평단: {currency_prefix}{data['avg_price']:,.2f})")
            return "\n".join(lines) if lines else "   └ 보유 종목 없음"

        if not IS_ENGINE_RUNNING:
            buy_status_str = "🔴 전체 정지 (/stop)"
        elif BUY_DISABLED:
            buy_status_str = "🟠 매수 금지 중 (/stop2)"
        else:
            buy_status_str = "🟢 정상 작동"

        msg = (
            f"📊 WaveEngine 시스템 상태 보고\n\n"
            f"• 매매 모드: {CURRENT_MODE}\n"
            f"• 엔진 상태: {'🟢 가동 중' if IS_ENGINE_RUNNING else '🔴 일시 정지'}\n"
            f"• 매수 상태: {buy_status_str}\n"
            f"• 장세 타입: {'🔄 SIDEWAYS' if LIVE_CONFIG.get('CURRENT_RESOLVED_MARKET_TYPE') == 'SIDEWAYS' else '🚀 TREND'}\n"
            f"• 당일 셧다운: {'🔴 발동됨 (매매불가, /reset 으로 해제)' if TRADING_SHUTDOWN_TODAY else '🟢 정상'}\n\n"
            f"🇰🇷 국내 (KOR)\n"
            f"• 관망 모드: {'🟢 On' if is_observation_mode() else '🔴 Off'}\n"
            f"• FAST 스위칭: {'🟢 On (/fast off 로 해제)' if is_fast_switch() else '🔴 Off (/fast on 이면 참고 대신 /sw)'}\n"
            f"• 총 평가금: ₩{k_tot:,.0f}\n"
            f"• 예수금: ₩{k_cash:,.0f} (예비금 ₩{float(LIVE_CONFIG.get('RESERVE_CASH', 0) or 0):,.0f} 제외하고 매수)\n"
            f"• 보유:\n{_fmt_holdings(k_hold, '₩')}\n\n"
            f"🇺🇸 해외 (USA)\n"
            f"• 총 평가금: ${u_tot:,.2f}\n"
            f"• 외화 예수금: ${u_cash:,.2f}\n"
            f"• 보유:\n{_fmt_holdings(u_hold, '$')}\n\n"
            f"💰 매매\n"
            f"• 당일 매매 횟수: {TODAY_TRADE_COUNT} 회\n"
            f"• 당일 손절 횟수: {TODAY_LOSS_COUNT} 회\n"
            f"• 연속 손실: {CONSECUTIVE_LOSS_COUNT} / {int(LIVE_CONFIG.get('MAX_CONSECUTIVE_LOSS', 3) or 3)}\n"
            f"• 누적 손실률: {TODAY_CUMULATIVE_LOSS_PCT:.2f}% / {float(LIVE_CONFIG.get('MAX_DAILY_LOSS_PERCENT', 1.5) or 1.5):.2f}%"
        )
        send_telegram_message(msg)

    elif cmd in ["/mo","/mode"]:
        if len(parts) > 1:
            target_mode = parts[1].upper()
            if target_mode in ["KOR", "USA", "WAIT"]:
                LIVE_CONFIG["RAW_CURRENT_MODE"] = target_mode
                LIVE_CONFIG["CURRENT_MODE"] = target_mode
                update_hybrid_market_mode()
                log_to_file(f"🔄 [MODE] 사용자 명령어에 의해 매매 모드가 {target_mode}로 변경됨")
                send_telegram_message(
                    f"✅ 매매 모드가 수동 [{target_mode}] 모드로 변경되었습니다.\n"
                    f"• Target LEV: {CURRENT_LEV}\n"
                    f"• Target INV: {CURRENT_INV}"
                )
            elif target_mode == "AUTO":
                LIVE_CONFIG["RAW_CURRENT_MODE"] = "AUTO"
                update_hybrid_market_mode()
                log_to_file(f"🔄 [MODE] 사용자 명령어에 의해 매매 모드가 AUTO로 전환됨")
                send_telegram_message(
                    f"🔄 매매 모드가 [AUTO]로 전환되었습니다.\n"
                    f"• 현재 판정 모드: {CURRENT_MODE}\n"
                    f"• Target LEV: {CURRENT_LEV}\n"
                    f"• Target INV: {CURRENT_INV}"
                )
            else:
                send_telegram_message("❌ 올바른 모드를 입력하세요 (예: /mode kor, /mode usa, /mode wait, /mode auto)")
        else:
            raw_m = LIVE_CONFIG.get("RAW_CURRENT_MODE", LIVE_CONFIG.get("CURRENT_MODE", "AUTO"))
            send_telegram_message(f"ℹ️ 현재 실행 모드: {CURRENT_MODE}\n• 원본 설정 모드: {raw_m}")

    elif cmd in ["/stop", "/중지"]:
        IS_ENGINE_RUNNING = False
        log_to_file("⛔ [ENGINE] 텔레그램 명령으로 자동 매매 엔진 일시 정지")
        send_telegram_message("⛔ 자동 매매 엔진이 일시 정지되었습니다. (매수/매도 전체 중지)")

    elif cmd in ["/stop2", "/매수중지"]:
        BUY_DISABLED = True
        log_to_file("🟠 [ENGINE] 텔레그램 명령으로 신규 자동 매수만 중지")
        send_telegram_message(
            "🟠 신규 자동 매수가 중지되었습니다.\n"
            "<i>※ 기존 보유 종목의 자동 익절/손절/스케줄 매도는 계획대로 계속 작동합니다.</i>"
        )

    elif cmd in ["/start", "/시작"]:
        IS_ENGINE_RUNNING = True
        BUY_DISABLED = False
        TRADING_SHUTDOWN_TODAY = False
        TODAY_LOSS_COUNT = 0
        log_to_file("▶️ [ENGINE] 텔레그램 명령으로 매매 엔진 재개 및 당일 셧다운 해제")
        send_telegram_message("▶️ 자동 매매 엔진 재개, 신규 매수 허용 및 당일 셧다운 상태가 해제되었습니다.")

    elif cmd in ["/bu", "/buy"]:
        STOP_LOSS_COOLDOWN_UNTIL = time.time() + 60
        log_to_file("🛡️ [TELEGRAM] 수동 매수 명령 수신 — 손절 스레드 60초간 유예")

        if len(parts) < 2:
            send_telegram_message("❌ 사용법: /buy [lev/inv/종목코드] [수량 또는 max]")
            return

        symbol_arg = parts[1].lower()
        if symbol_arg in ("lev", "leverage", "레버리지"):
            ticker = target_lev
        elif symbol_arg in ("inv", "inverse", "인버스"):
            ticker = target_inv
        else:
            ticker = parts[1].upper()

        qty_arg = parts[2].lower() if len(parts) >= 3 else "max"

        if qty_arg in ("max", "최대"):
            send_telegram_message(f"🛒 [{ticker}] {mode} 모드 잔여 예수금 전량(MAX) 매수 실행 중...")
            res = execute_buy(ticker, is_manual=True)
            if res:
                MANUAL_PROTECTED_TICKERS.add(ticker)
                send_telegram_message(f"🛒 [{ticker}] 전량 매수 완료 (🛡️ 자동 손절 제외/보호 적용)")
            else:
                send_telegram_message(f"🛒 [{ticker}] 전량 매수 결과: ❌ 실패/잔고부족")
        else:
            try:
                qty = float(qty_arg)
                qty = int(qty) if mode == "KOR" else qty
            except ValueError:
                send_telegram_message(f"❌ 수량이 올바르지 않습니다: {parts[2]}")
                return

            if qty > 0:
                price = fetch_current_price(ticker, mode=mode)
                order_price = price if mode == "USA" else None
                res = execute_order(ticker, "BUY", qty, order_price=order_price, is_manual=True, mode=mode)
                if res:
                    MANUAL_PROTECTED_TICKERS.add(ticker)
                    send_telegram_message(f"🛒 [{ticker}] {qty}주 매수 성공 (🛡️ 자동 손절 제외/보호 적용)")
                else:
                    send_telegram_message(f"🛒 [{ticker}] {qty}주 매수 요청: ❌ 실패")
            else:
                send_telegram_message(f"❌ [{ticker}] 매수 수량은 0보다 커야 합니다.")

    elif cmd in ["/se", "/sell"]:
        _, _, holdings = account_balance(mode=mode, force=True)

        if len(parts) == 1:
            if not holdings:
                send_telegram_message(f"⚠️ [{mode}] 보유 중인 종목이 없습니다.")
                return

            send_telegram_message(f"🚨 [{mode}] 보유 종목 전체 매도(전량 청산)를 시작합니다.")
            for ticker, data in list(holdings.items()):
                raw_qty = float(data.get("qty", 0) or 0)
                sell_qty = int(raw_qty) if mode == "KOR" else raw_qty
                if sell_qty > 0:
                    price = fetch_current_price(ticker, mode=mode)
                    order_price = price if mode == "USA" else None
                    res = execute_order(ticker, "SELL", sell_qty, order_price=order_price, is_manual=True, mode=mode)
                    send_telegram_message(f"💰 [{ticker}] {sell_qty}주 매도: {'✅ 성공' if res else '❌ 실패'}")
            return

        symbol_arg = parts[1].lower()
        if symbol_arg in ("lev", "leverage", "레버리지"):
            ticker = target_lev
        elif symbol_arg in ("inv", "inverse", "인버스"):
            ticker = target_inv
        else:
            ticker = parts[1].upper()

        qty_arg = parts[2].lower() if len(parts) >= 3 else "max"
        holding_qty = float(holdings.get(ticker, {}).get("qty", 0) or 0)

        if holding_qty <= 0:
            send_telegram_message(f"⚠️ [{ticker}] 보유 중인 잔고가 없습니다.")
            return

        if qty_arg in ("max", "전량", "최대"):
            sell_qty = int(holding_qty) if mode == "KOR" else holding_qty
        else:
            try:
                sell_qty = float(qty_arg)
                sell_qty = int(sell_qty) if mode == "KOR" else sell_qty
            except ValueError:
                send_telegram_message(f"❌ 수량이 올바르지 않습니다: {parts[2]}")
                return

        if sell_qty > 0:
            price = fetch_current_price(ticker, mode=mode)
            order_price = price if mode == "USA" else None
            res = execute_order(ticker, "SELL", sell_qty, order_price=order_price, is_manual=True, mode=mode)
            send_telegram_message(f"💰 [{ticker}] {sell_qty}주 수동 매도 요청: {'✅ 성공' if res else '❌ 실패'}")
        else:
            send_telegram_message(f"❌ [{ticker}] 매도 수량이 올바르지 않습니다.")

    # --------------------------------------------------------------------------
    # 🔄 스위칭: 전량 매도 후 lev/inv 매수 (/sw, /switch, /swich)
    # --------------------------------------------------------------------------
    elif cmd in ["/sw", "/switch", "/swich", "/스위칭"]:
        _, _, holdings = account_balance(mode=mode, force=True)
        holdings = holdings or {}
        lev_qty = float((holdings.get(target_lev) or {}).get("qty", 0) or 0)
        inv_qty = float((holdings.get(target_inv) or {}).get("qty", 0) or 0)

        if len(parts) < 2:
            # /sw 만 치면 보유 포지션의 반대로 스위칭
            if inv_qty > 0 and lev_qty <= 0:
                buy_ticker, label = target_lev, "레버리지"
            elif lev_qty > 0 and inv_qty <= 0:
                buy_ticker, label = target_inv, "인버스"
            elif lev_qty > 0 and inv_qty > 0:
                send_telegram_message(
                    f"⚠️ [{mode}] 레버리지/인버스 둘 다 보유 중입니다.\n"
                    f"• {target_lev} {lev_qty}주 / {target_inv} {inv_qty}주\n"
                    f"/sw lev 또는 /sw inv 로 지정해 주세요."
                )
                return
            else:
                send_telegram_message(
                    f"⚠️ [{mode}] 전환할 보유 포지션이 없습니다.\n"
                    f"/sw lev 또는 /sw inv 로 신규 진입하세요."
                )
                return
        else:
            symbol_arg = parts[1].lower()
            if symbol_arg in ("lev", "leverage", "레버리지"):
                buy_ticker = target_lev
                label = "레버리지"
            elif symbol_arg in ("inv", "inverse", "인버스"):
                buy_ticker = target_inv
                label = "인버스"
            else:
                return

        run_switch(mode, buy_ticker, label, source="SWITCH")

    else:
        if cmd.startswith("/"):
            send_telegram_message(
                f"❌ 알 수 없는 명령어입니다: <code>{cmd}</code>\n\n"
                f"💡 사용 가능한 명령어를 확인하려면 /help 또는 /도움말을 입력하세요."
            )



# ==============================================================================
# 15. Background Threads
# ==============================================================================
def maybe_ask_human_near_st(df, mode: str, signal: str, reason: str):
    """
    ST는 아직 반전되지 않았지만 가격이 ST 근처에서
    현재 엔진 방향과 반대로 움직일 때 사람에게 참고 알림을 보낸다.

    ※ 중요:
       이 함수는 엔진의 방향을 바꾸지 않는다.
       실제 BULLISH/BEARISH 전환은 master_quant_engine의 확정봉 조건이 판단한다.
    """
    if signal not in ("BULLISH", "BEARISH"):
        return

    if "⏳" in str(reason):
        return

    last_ts = float(
        LIVE_CONFIG.get("HUMAN_ASK_TS", 0) or 0
    )

    # 같은 참고 알림 반복 방지: 20분
    if last_ts and (time.time() - last_ts) < 1200:
        return

    price_col = next(
        (
            c
            for c in ["stck_prpr", "close"]
            if c in df.columns
        ),
        None,
    )

    if not price_col:
        return

    closes = pd.to_numeric(
        df[price_col],
        errors="coerce",
    ).dropna()

    if len(closes) < 6:
        return

    st_val = float(
        LIVE_CONFIG.get("SUPER_TREND_VALUE") or 0
    )

    curr = float(closes.iloc[-1])

    if st_val <= 0 or curr <= 0:
        return

    gap = curr - st_val
    gap_pct = (gap / curr) * 100.0

    near_lim = 0.60 if mode == "USA" else 0.40

    if abs(gap_pct) > near_lim:
        return

    move_n = (
        (
            float(closes.iloc[-1])
            - float(closes.iloc[-6])
        )
        / float(closes.iloc[-6])
    ) * 100.0

    move_need = 0.35 if mode == "USA" else 0.20

    against = False

    if signal == "BEARISH" and gap < 0 and move_n >= move_need:
        against = True
        hold_name = "인버스(하락)"
        other_name = "레버리지(상승)"
        situation = (
            "ST 아래에서 반등 중. "
            "아직 BEARISH 확정 상태이며, "
            "반대 전환은 확인봉 조건을 기다립니다."
        )

    elif signal == "BULLISH" and gap > 0 and move_n <= -move_need:
        against = True
        hold_name = "레버리지(상승)"
        other_name = "인버스(하락)"
        situation = (
            "ST 위에서 조정 중. "
            "아직 BULLISH 확정 상태이며, "
            "반대 전환은 확인봉 조건을 기다립니다."
        )

    if not against:
        return

    LIVE_CONFIG["HUMAN_ASK_TS"] = time.time()

    market = "국장" if mode == "KOR" else "미장"

    # 기존의 "바꿀지 선택" 표현을 제거하고,
    # 현재 엔진 상태와 실제 전환 확정 조건을 명확하게 표시한다.
    msg = (
        f"⚠️ [경고] {hold_name} 유지 중 — 단기 반대 움직임 감지\n"
        f"• {market} | 현재 {curr:,.2f} / ST {st_val:,.2f} | 간격 {gap_pct:+.2f}%\n"
        f"• 최근 5분 {move_n:+.2f}% | {situation}\n"
        f"• 현재 엔진 방향: {signal}\n"
        f"• 아직 반대 방향 확정 신호는 아닙니다.\n"
        f"• 수동으로 바꾸려면: /sw\n"
        f"• 그대로 유지: 무시"
    )

    log_to_all(COL_SUMM, msg)
    send_telegram_message(msg)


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
                    handle_telegram_command(text, chat_id)
        except Exception as e:
            log_to_file(f"❌ [TELEGRAM] 폴링 스레드 루프 예외: {e}")
        time.sleep(2)


def data_thread():
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV
    log_boot_to_sheet()
    load_fast_switch()
    log_to_file(f"ℹ️ [FAST] 시작 상태={'🟢 ON' if is_fast_switch() else '🔴 OFF'}")
    last_sheet_sync_time = 0
    state_applied = False

    while True:
        try:
            now_ts = time.time()

            # 구글 시트 동기화 (10초 주기)
            if now_ts - last_sheet_sync_time > 10:
                try:
                    sync_sheet_settings()
                    last_sheet_sync_time = now_ts
                except Exception as sheet_e:
                    log_to_file(f"⚠️ [DATA_THREAD] 구글 시트 동기화 실패: {sheet_e}")

            update_hybrid_market_mode()
            _, target_mode = resolve_session_mode()
            CURRENT_MODE = target_mode
            LIVE_CONFIG["CURRENT_MODE"] = target_mode
            mode = target_mode
            if mode == "USA":
                CURRENT_LEV, CURRENT_INV = USA_LEV, USA_INV
            elif mode == "KOR":
                CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV

            if not state_applied and mode in ("KOR", "USA"):
                apply_saved_engine_state(mode)
                state_applied = True
            if mode in ("KOR", "USA"):
                maybe_rollover_engine_session(mode)

            with STATE_LOCK:
                is_running = IS_ENGINE_RUNNING
                is_shutdown = TRADING_SHUTDOWN_TODAY

            try:
                check_pre_market_time()
            except NameError:
                pass

            if not is_running or is_shutdown:
                why = "셧다운" if is_shutdown else "엔진 정지"
                log_to_file(f"ℹ️ [LOOP] {why} | {datetime.now().strftime('%H:%M:%S')}")
                time.sleep(10)
                continue

            # 휴장일 / WAIT 체크
            if mode in ("KOR", "USA"):
                is_open, reason = is_trading_day(mode=mode)
                if not is_open:
                    log_to_file(f"🛑 [{mode} 장 휴장] {reason} — 60초 후 재확인")
                    time.sleep(60)
                    continue

            if mode == "WAIT":
                time.sleep(10)
                continue

            # 미국: 정규장(NY 09:30~16:00)만. 프리/애프터 없음
            if not check_market_time():
                now_s = datetime.now().strftime("%H:%M:%S")
                if mode == "KOR":
                    hm = datetime.now().strftime("%H%M")
                    if "1520" <= hm < "1530":
                        log_event_keepalive("KOR_CLOSE_SETTLE", f"🛑 [KOR 마감] now={now_s} | 15:20 청산 구간")
                    else:
                        log_event_keepalive("KOR_OUTSIDE", f"🛑 [KOR 장외] now={now_s} | 09:00부터 슈퍼트렌드")
                elif mode == "USA":
                    ny = datetime.now(ZoneInfo("America/New_York")).strftime("%H:%M")
                    log_event_keepalive(
                        "USA_OUTSIDE",
                        f"🛑 [USA 장외] now={now_s} NY={ny} | 정규장만 "
                        f"(NY 09:30~16:00 / DST면 한국 22:30~05:00)"
                    )
                else:
                    log_event_keepalive(f"{mode}_OUTSIDE", f"🛑 [{mode} 장외] now={now_s}")
                time.sleep(10)
                continue

            now = datetime.now()
            if mode == "KOR" and now.hour < 9:
                log_event_keepalive("KOR_BEFORE_OPEN", f"🛑 [KOR 장외] now={now.strftime('%H:%M:%S')} | 09:00부터 슈퍼트렌드")
                time.sleep(5)
                continue

            # 시세 수신 및 퀀트 분석
            fetch_mode = mode if mode in ("KOR", "USA") else "USA"
            df_lev = fetch_market_dataframe(CURRENT_LEV, mode=fetch_mode)

            # ★ USA RSI2는 SOXL/SOXS 양쪽의 5분 RSI2를 사용.
            # SOXS는 30초 캐시하여 KIS 호출량을 억제한다.
            if mode == "USA" and str(LIVE_CONFIG.get("USA_ENGINE_TYPE", "RSI2")).upper() == "RSI2":
                global USA_RSI2_PAIR_DF, USA_RSI2_PAIR_TS
                now_ts = time.time()
                refresh_sec = float(LIVE_CONFIG.get("USA_RSI2_PAIR_REFRESH_SEC", 30) or 30)
                if USA_RSI2_PAIR_DF is None or (now_ts - USA_RSI2_PAIR_TS) >= refresh_sec:
                    try:
                        USA_RSI2_PAIR_DF = fetch_market_dataframe(USA_INV, mode=fetch_mode)
                        USA_RSI2_PAIR_TS = now_ts
                    except Exception as e:
                        log_to_file(f"⚠️ [USA RSI2] {USA_INV} 보조시세 갱신 실패: {e}")
                LIVE_CONFIG["USA_RSI2_DF_INV"] = USA_RSI2_PAIR_DF

            if df_lev is None or df_lev.empty or len(df_lev) < 2:
                n = 0 if df_lev is None or df_lev.empty else len(df_lev)
                log_to_file(f"⚠️ [DATA] {mode} {CURRENT_LEV} 분봉 부족 (n={n})")
                time.sleep(5)
                continue

            # [핵심 수정 1] 이전 신호를 변수에 미리 백업
            prev_signal = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
            
            quant_result = master_quant_engine(df_lev)
            new_signal = quant_result.get("TREND_DIRECTION", "NEUTRAL")
            reason = quant_result.get("REASON", "사유 없음")

            # 시스템 로그: 매 루프 파일 기록
            log_to_file(
                f"🔍 [QUANT] {prev_signal} → {new_signal} | "
                f"bars={len(df_lev)} | mode={mode} | {reason}"
            )

            # KOR: 초기 시간 가드 없음. USA: 기존 시초 가드 유지.
            open_quiet = is_session_open_quiet(mode)
            if open_quiet:
                qmin = int(LIVE_CONFIG.get("OPEN_QUIET_MINUTES", 10) or 10)
                log_to_file(
                    f"⏳ [OPEN] {mode} 시초 {qmin}분 관망 | "
                    f"{datetime.now().strftime('%H:%M:%S')} 자동매매 없음"
                )
            if (
                not open_quiet
                and new_signal in ("BULLISH", "BEARISH")
                and "⏳" not in str(reason)
            ):
                maybe_ask_human_near_st(df_lev, mode, new_signal, reason)

            real_flip = (
                new_signal != prev_signal
                and new_signal in ("BULLISH", "BEARISH")
                and not open_quiet
                and "⏳" not in str(reason)
                and "시초" not in str(reason)
            )
            usa_after = mode == "USA" and (
                bool(LIVE_CONFIG.get("MARKET_CLOSE_DONE"))
                or str(LIVE_CONFIG.get("USA_SESSION", "")).upper() in ("AFTER", "EXT")
            )
            
            if real_flip:
                # [핵심 수정 2] 신호 전환이 정상 감지되었으므로 전역 설정값 즉시 갱신 (중복 발생 방지)
                LIVE_CONFIG["TREND_DIRECTION"] = new_signal
                
                if usa_after and not is_observation_mode():
                    log_to_file(
                        f"🌙 [AFTER] 정규장 마감 후 자동매매 차단 | {prev_signal} → {new_signal} | {reason}"
                    )
                elif is_observation_mode():
                    if new_signal == "BULLISH":
                        manual_hint = "/sw lev  (또는 /sw)"
                    elif new_signal == "BEARISH":
                        manual_hint = "/sw inv  (또는 /sw)"
                    else:
                        manual_hint = "/sell"
                    obs_msg = (
                        f"📌 [매매신호 1회] {prev_signal} → {new_signal}\n"
                        f"• 시장: {mode} | {reason}\n"
                        f"• 수동: {manual_hint}"
                    )
                    log_to_all(COL_SUMM, obs_msg)
                    send_telegram_message(obs_msg)
                else:
                    live_msg = (
                        f"🔄 [SIGNAL] {prev_signal} → {new_signal}\n"
                        f"📊 bars={len(df_lev)} | {reason}"
                    )
                    log_to_all(COL_SUMM, live_msg)
                    send_telegram_message(live_msg)
                    execute_decision(new_signal)
            else:
                # 관망: 같은 신호 반복 진입 없음
                # 실전: 무포지션이면 해당 신호당 1회만 보완 진입
                if (not is_observation_mode()) and (not usa_after) and (not open_quiet) and new_signal in ("BULLISH", "BEARISH"):
                    try:
                        target_mode = mode if mode in ("KOR", "USA") else "USA"
                        fill_key = f"{new_signal}|{target_mode}"
                        if LIVE_CONFIG.get("_LAST_FLAT_FILL") == fill_key:
                            pass
                        else:
                            cache = BALANCE_CACHE.get(target_mode) or {}
                            holdings = cache.get("holdings") or {}
                            cache_age = time.time() - float(cache.get("timestamp", 0) or 0)
                            if cache_age > 45 or not holdings:
                                _, _, holdings = account_balance(mode=target_mode, force=False)
                            lev = USA_LEV if target_mode == "USA" else KOR_LEV
                            inv = USA_INV if target_mode == "USA" else KOR_INV
                            lev_q = float((holdings.get(lev) or {}).get("qty", 0) or 0)
                            inv_q = float((holdings.get(inv) or {}).get("qty", 0) or 0)
                            if lev_q <= 0 and inv_q <= 0:
                                log_to_file(f"ℹ️ [SIGNAL_HOLD] {new_signal} 무포지션 → 1회 진입")
                                if execute_decision(new_signal):
                                    LIVE_CONFIG["_LAST_FLAT_FILL"] = fill_key
                    except Exception as hold_e:
                        log_to_file(f"⚠️ [SIGNAL_HOLD] 잔고 확인 실패: {hold_e}")

            # 상태 저장
            save_engine_state()
            time.sleep(10)

        except Exception as e:
            log_to_file(f"❌ [DATA_THREAD] 메인 루프 예외: {e}\n{traceback.format_exc()}")
            time.sleep(10)

# ==============================================================================
# 16. Main Entry Point
# ==============================================================================
if __name__ == "__main__":
    t_data = threading.Thread(target=data_thread, name="DataThread", daemon=True)
    t_stop = threading.Thread(target=stop_loss_thread, name="StopLossThread", daemon=True)
    t_tele = threading.Thread(target=telegram_command_thread, name="TelegramThread", daemon=True)

    t_data.start()
    t_stop.start()
    t_tele.start()

    log_to_file("🚀 [SYSTEM] SnowBall Engine의 모든 백그라운드 멀티스레드가 정상 가동되었습니다.")

    ny_tz = ZoneInfo("America/New_York")
    kr_reset_done_today = False
    us_reset_done_today = False
    last_check_day_kr = datetime.now().day
    last_check_day_us = datetime.now(ny_tz).day

    while True:
        try:
            now_kr = datetime.now()
            now_ny = datetime.now(ny_tz)

            if now_kr.day != last_check_day_kr:
                kr_reset_done_today = False
                last_check_day_kr = now_kr.day

            if now_ny.day != last_check_day_us:
                us_reset_done_today = False
                last_check_day_us = now_ny.day

            # 한국장 리셋: 08:30 이후면 정각을 놓쳐도 당일 1회 (이미 오늘 세션이면 신호는 유지)
            if (now_kr.hour > 8 or (now_kr.hour == 8 and now_kr.minute >= 30)) and not kr_reset_done_today:
                log_to_all(COL_SUMM, "🇰🇷 [SYSTEM] 한국장 당일 일일 변수 초기화")
                reset_daily_variables()
                maybe_rollover_engine_session("KOR")
                sync_sheet_settings()
                kr_reset_done_today = True

            # 미국장 리셋: KST 17:00 이후 1회만
            # ★ 중요: 오전/낮 KOR 장중에는 USA 일일 변수를 절대 초기화하지 않음
            # ★ 기존 NY 04:00 기준은 KST 오전 8시대에도 조건을 만족하여
            #   KOR 신호/리스크 누적값을 reset_daily_variables()로 덮어쓸 수 있었음.
            # ★ AUTO 세션 기준(17:00 KST → USA)과 동일하게 맞춤.
            kst_hm = now_kr.strftime("%H%M")
            if (kst_hm >= "1700"
                    and not us_reset_done_today):
                log_to_all(
                    COL_SUMM,
                    f"🇺🇸 [SYSTEM] 미국 프리마켓 일일 변수 초기화 (KST {now_kr.strftime('%H:%M')})"
                )
                reset_daily_variables()
                maybe_rollover_engine_session("USA")
                sync_sheet_settings()
                us_reset_done_today = True

        except Exception as e:
            log_to_file(f"❌ [MAIN LOOP ERROR] {e}")

        time.sleep(1)
  
