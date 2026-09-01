# -*- coding: utf-8 -*-
# server.py - KOR / USA Unified Trading System with Full Telegram Bot, Emoji Logs & Google Sheets (SETTING/TRADING)
#
VERSION = "v27.0.11 - V11 — 간단 버전."

# 휴장일에도 Gemini 분석 테스트 가능
# True  = 장이 닫혀 있어도 Gemini 분석 실행
# False = 정상적인 장 운영시간에서만 실행
# GEMINI_TEST_MODE = True
GEMINI_TEST_MODE = False

import os
import sys
import time
import json
import re
import sqlite3
import requests
import threading
import traceback
import numpy as np
import pandas as pd
import math

import asyncio
import json
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import websockets
import requests

import datetime as dt_module
from datetime import datetime, time as dtime, timedelta, timezone

import zoneinfo  # Python 3.9+ 표준 라이브러리 (서머타임 자동 반영)

import gspread
from google.oauth2.service_account import Credentials
from collections import deque

from google import genai
from google.genai import types

# 표준 출력 라인 버퍼링 설정
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

print("\n\n\n\n\n")
print(f"🚀 [SYSTEM] Starting Snowball Engine Control System ({VERSION})...\n")


# ==============================================================================
# 1. 시스템 환경설정 및 전역 변수
# ==============================================================================
SYS_DIR = '/Users/wirex/src/trading'
CONFIG_PATH = os.path.join(SYS_DIR, 'config.json')
STATE_PATH = os.path.join(SYS_DIR, 'trading_state.json')
LOG_FILE = os.path.join(SYS_DIR, 'server.log')
SERVICE_ACCOUNT = os.path.join(SYS_DIR, 'service_account.json')
DB_PATH = os.path.join(SYS_DIR, 'trading_history.db')

# =========================================================
# 👀 최초 실행 안전모드
#
# 프로그램이 재시작될 때마다 무조건 관망 모드로 시작한다.
# 사용자가 /ob off 를 입력해야 자동 신규매매가 허용된다.
#
# True  = 관망
# False = 정상 자동매매
# =========================================================
# OBSERVATION_MODE = False # 관망 모드
OBSERVATION_MODE = True # 관망 모드 로 시작 하고, 텔레그램으로 OFF 해야 함.

MANUAL_PROTECTED_TICKERS = set()  # 💡 수동 매수 보호 종목 집합 추가

# 매매 타겟 종목
KOR_LEV, KOR_INV = "069500", "114800"
USA_LEV, USA_INV = "SOXL", "SOXS"

CURRENT_MODE = "KOR"  # "KOR" | "USA" | "WAIT"
CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV

USA_PRICE_BUFFER = {USA_LEV: [], USA_INV: []}
MAX_BUFFER_LEN = 60

COL_DECI, COL_SUMM = 15, 16
COL_AI_CONFIRM = 20
COL_AI_SUMM = 21

ACCESS_TOKEN, TOKEN_EXPIRE_TIME = "", 0

# 글로벌 제어 상태
TODAY_TRADE_COUNT = 0
TODAY_LOSS_COUNT = 0
TODAY_TOTAL_LOSS_COUNT = 0
TODAY_NET_RETURN = 0.0
TRADING_SHUTDOWN_TODAY = False
trading_shutdown_flag = True
IS_ENGINE_RUNNING = True
LAST_SHEET_LOAD_TIME = 0.0
LAST_ORDER_TIMESTAMP = 0.0

# ==============================================================================
# Google Sheets TRADING 로그 전용 캐시 / Lock
# ==============================================================================

TRADING_SHEET_CACHE = None
TRADING_SHEET_LOCK = threading.Lock()
TRADING_SHEET_INIT_LOCK = threading.Lock()

# ============================================================
spreadsheet = None

LIVE_CONFIG = {
    "HARD_STOP_PERCENT": 1.0,
    "MAX_DAILY_TRADES": 100,
    "RESERVE_CASH": 0.0,
    "MAX_CONSECUTIVE_LOSS": 5,
    # "MAX_TOTAL_LOSS": 5,
    # "MAX_NET_RETURN_PCT": -5.0,
    "DECISION": "",
    "SUMMARY": "",
    "CURRENT_POSITION": "NEUTRAL",
    "CURRENT_MODE": "KOR"
}

# ============================================================
# Google Sheet 표시용 마지막 유효 TREND_DIRECTION
# 현재 계산값이 NEUTRAL일 때 임의의 방향을 만들지 않고,
# 해당 모드에서 마지막으로 실제 계산된 BULLISH/BEARISH를 유지한다.
# ============================================================
LAST_VALID_SHEET_TREND = {
    "KOR": None,
    "USA": None,
}

BALANCE_CACHE = {
    "USA": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}},
    "KOR": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}}
}
# ==============================================================================
# KIS REST API 공통 호출 제어
# ==============================================================================
KIS_API_LOCK = threading.Lock()

# 주문 실행 직렬화 (data_thread / stop_loss_thread / telegram 수동주문 경쟁 방지)
ORDER_LOCK = threading.Lock()

# 손절 스레드가 청산 진행 중이면 신규 진입 금지
STOP_LOSS_IN_PROGRESS = False
STOP_LOSS_COOLDOWN_UNTIL = 0.0   # time.time() 기준, 이 시각 이전에는 신규 매수 금지
STOP_LOSS_COOLDOWN_SEC = 30      # 손절 후 30초 쿨다운 (원하면 조절)
STOP_LOSS_COOLDOWN_DICT = {}

CONSECUTIVE_LOSS_COUNT = 0  # 연속 손절 카운터 전역 변수

# KIS 실전 REST API 권장 최소 간격
# 0.05초 = 이론상 초당 20건
# 안전 여유를 두어 0.06초 = 이론상 초당 약 16.6건
# KIS_MIN_REQUEST_INTERVAL = 0.06
KIS_MIN_REQUEST_INTERVAL = 0.5

# 마지막 KIS REST API 호출 시각
KIS_LAST_REQUEST_TIME = 0.0

# 호출 통계
KIS_REQUEST_COUNT = 0
KIS_LAST_REQUEST_TS = 0.0

# 손절 스레드 잔고 즉시 갱신 요청 플래그
BALANCE_REFRESH_REQUESTED = True

BUY_DISABLED = False

# 스레드 동기화를 위한 Lock 객체 생성
STATE_LOCK = threading.Lock()

from datetime import datetime
import pytz

# ==========================================================
# 🗓️ 국가별 증시 휴장일 직접 지정 배열 (YYYY-MM-DD)
# ==========================================================
# 한국 증시 휴장일 (주말 제외 지정 공휴일 및 연말 휴장일)
KOR_HOLIDAYS = [
    # 1월
    "2026-01-01",  # 신정
    # 2월 (설날 연휴)
    "2026-02-16",  # 설날 전날
    "2026-02-17",  # 설날 당일
    "2026-02-18",  # 설날 다음날
    # 3월
    "2026-03-02",  # 삼일절(3/1 일) 대체공휴일
    # 5월
    "2026-05-05",  # 어린이날
    "2026-05-25",  # 부처님오신날(5/24 일) 대체공휴일
    # 6월
    # (6/6 현충일은 토요일이나 현충일은 대체공휴일 미적용 대상)
    # 8월
    "2026-08-17",  # 광복절(8/15 토) 대체공휴일
    # 9월 (추석 연휴)
    "2026-09-24",  # 추석 전날
    "2026-09-25",  # 추석 당일
    "2026-09-28",  # 추석 연휴(9/26 토) 대체공휴일
    # 10월
    "2026-10-05",  # 개천절(10/3 토) 대체공휴일
    "2026-10-09",  # 한글날
    # 12월
    "2026-12-25",  # 성탄절
    "2026-12-31",  # 연말 증시 휴장일 (KRX 지정)
]

# ==========================================================
# 🗓️ 2026년 미국 증시(NYSE/NASDAQ) 실제 휴장일 리스트 (Observed 반영)
# ==========================================================
USA_HOLIDAYS = [
    # 1월
    "2026-01-01",  # New Year's Day (신정)
    "2026-01-19",  # Martin Luther King Jr. Day (마틴 루터 킹 주니어 데이 - 1월 3번째 월요일)
    # 2월
    "2026-02-16",  # Presidents' Day (대통령의 날 - 2월 3번째 월요일)
    # 4월
    "2026-04-03",  # Good Friday (성금요일)
    # 5월
    "2026-05-25",  # Memorial Day (메모리얼 데이 - 5월 마지막 월요일)
    # 6월
    "2026-06-19",  # Juneteenth (노예해방일)
    # 7월
    "2026-07-03",  # Independence Day Observed (독립기념일 7/4 토요일 → 7/3 금요일 대체휴장)
    # 9월
    "2026-09-07",  # Labor Day (노동절 - 9월 1번째 월요일)
    # 11월
    "2026-11-26",  # Thanksgiving Day (추수감사절 - 11월 4번째 목요일)
    # 12월
    "2026-12-25",  # Christmas Day (성탄절)
]
# ⚠️ [참고] 미국 증시 조기 종료일 (오후 1:00 EST 조기 마감 - 일반 휴장일과 별도 관리 필요시)
# "2026-11-27" (추수감사절 다음 날 - 블랙프라이데이)
# "2026-12-24" (크리스마스 이브)
# ==============================================================
# USA WebSocket / 1분봉 BUFFER
# ==============================================================

USA_WS_TICKERS = ("SOXL", "SOXS")

USA_WS_EXCD = {
    "SOXL": "AMS",
    "SOXS": "AMS",
}

USA_WS_TR_ID = "HDFSCNT0"

USA_TICK_BUFFER = {
    "SOXL": [],
    "SOXS": [],
}

USA_PRICE_BUFFER = {
    "SOXL": pd.DataFrame(),
    "SOXS": pd.DataFrame(),
}

USA_LAST_TRADE_PRICE = {
    "SOXL": 0.0,
    "SOXS": 0.0,
}

USA_LAST_TRADE_TIME = {
    "SOXL": None,
    "SOXS": None,
}

USA_WS_LAST_LOG_MINUTE = {
    "SOXL": None,
    "SOXS": None,
}

USA_PRICE_BUFFER_LOCK = threading.Lock()
USA_TICK_LOCK = threading.Lock()

USA_WS_STOP_EVENT = threading.Event()

USA_WS_THREAD = None
USA_WS_CONNECTED = False
USA_WS_LAST_RECEIVE_TIME = 0

# ★ 핵심
# WebSocket subscription key → ticker
USA_WS_KEY_TO_TICKER = {}

# ★ 마지막으로 정상 수신한 ticker
# payload 자체에 ticker가 없을 때 사용
USA_WS_LAST_TICKER = None

# ==========================================================
# 🛑 휴장일 여부 확인 함수
# ==========================================================
def is_trading_day(mode="KOR"):
    """
    현재 모드(KOR/USA)의 타임존에 맞춰 주말 및 지정 공휴일 여부를 체크합니다.
    
    :param mode: "KOR" 또는 "USA"
    :return: (is_open: bool, reason: str)
    """
    # 1. 타겟 국가별 타임존 적용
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
    weekday = now.weekday()  # 0:월 ~ 4:금, 5:토, 6:일

    # 2. 주말 체크 (토, 일)
    if weekday >= 5:
        return False, f"주말 ({now.strftime('%A')})"

    # 3. 지정 공휴일 체크
    if today_str in holidays:
        return False, f"지정 공휴일 ({today_str})"

    return True, "정상 개장일"
# ==============================================================================
# 2. 유틸리티 및 구글 시트 (SETTING / TRADING) & 텔레그램 연동
# ==============================================================================
def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    print("❌ [CONFIG] config.json 파일이 존재하지 않습니다.")
    raise FileNotFoundError("❌ config.json을 찾을 수 없습니다.")
# ==============================================================================

def log_to_file(msg):
    """파일 및 콘솔 통합 로그 기록"""
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {msg}\n")
    print(f"[{threading.current_thread().name}] [{ts}] {msg}")
# ==============================================================================

# ============================================================================
# Gemini 설정
# ============================================================================
# Gemini AI 사용 여부 
# # True = Gemini AI 분석 사용 
# # False = Gemini AI 완전 비활성 
GEMINI_ENABLED = False
# ============================================================================
CONFIG = load_config()

GEMINI_API_KEY = str(
    CONFIG.get(
        "GEMINI_API_KEY",
        ""
    )
).strip()


GEMINI_MODEL = str(
    CONFIG.get(
        "GEMINI_MODEL",
        "gemini-3.7-flash"
    )
).strip()

if GEMINI_API_KEY:

    log_to_file(
        f"🧠 [GEMINI] API KEY 로드 완료 "
        f"| MODEL={GEMINI_MODEL}"
    )

else:

    log_to_file(
        "⚠️ [GEMINI] GEMINI_API_KEY 없음 "
        "→ AI 분석 비활성"
    )


# ==============================================================================

# ==============================================================================
# ==============================================================================
# [GOOGLE SHEETS TRADING LOG QUEUE]
# ==============================================================================
#
# ★ 목적
#   Google Sheets 429 Read / Write quota 방지
#
# ★ 기존 문제
#   log_to_sheet_col() 호출마다
#       1) worksheet 연결
#       2) row_values(2) READ
#       3) insert_row WRITE
#   를 수행하고,
#   호출마다 별도 Thread까지 생성함.
#
# ★ 변경
#   1) row_values(2) 완전 제거
#   2) 로그를 메모리 Queue에 저장
#   3) 단 하나의 Worker만 Google Sheets에 기록
#   4) 여러 로그를 모아서 한 번에 insert_rows()
#   5) 429 발생 시 잠시 기다렸다가 재시도
#
# ==============================================================================
TRADING_SHEET_LOG_QUEUE = deque()
TRADING_SHEET_LOG_LOCK = threading.Lock()
TRADING_SHEET_LOG_WORKER_STARTED = False

def _normalize_sheet_col(col):
    """
    Excel 형식 컬럼 문자 또는 숫자를
    1-based column index로 변환
    """

    try:

        if isinstance(col, str) and col.strip().isalpha():

            col = col.strip().upper()

            c_idx = 0

            for char in col:

                c_idx = (
                    c_idx * 26
                    + ord(char) - ord("A") + 1
                )

        else:

            c_idx = int(col)

        return max(1, c_idx)

    except Exception:

        return 1


def _get_trading_log_row(
    time_stamp,
    target_col_idx,
    log_msg
):
    """
    ============================================================
    [TRADING SHEET LOG ROW - FINAL]
    ============================================================

    Google Sheet 출력 규칙
    ------------------------------------------------------------
    A = 시간
    B = 실제 TREND_DIRECTION
    C = 실제 MARKET_TYPE
    D = SIGNAL_CONFIRM_COUNT
    E~G = 빈칸
    H = HARD_STOP_PERCENT
    I = MIN_TREND_PERCENT
    J = MIN_TREND_PERCENT_USA
    K = MAX_DAILY_TRADES
    L = MAX_CONSECUTIVE_LOSS
    M = STOP_LOSS_COOLDOWN_SEC
    N = MAX_DAILY_LOSS_PERCENT
    O~P = 빈칸
    Q = AI_MARKET_STATE
    R = AI_TREND_DIRECTION
    S = AI_CONFIDENCE
    T~U = 빈칸

    ★ 핵심 수정

    1. USA에서는 USA_TREND_DIRECTION만 우선 사용
    2. KOR에서는 KOR_TREND_DIRECTION만 우선 사용
    3. TREND_DIRECTION이 NEUTRAL이어도 공란으로 만들지 않음
    4. QUANT_DIRECTION / FINAL_DIRECTION / HOLDING_DIRECTION 순으로
       실제 방향을 찾아 표시
    5. 마지막으로 확인된 BULLISH/BEARISH도 보존
    6. 방향을 정말 알 수 없으면 UNKNOWN
    7. MARKET_TYPE은 절대로 AUTO를 출력하지 않음
    8. 설정값 AUTO가 아니라 실제 계산값만 표시
    ============================================================
    """

    # ==========================================================
    # 1. 현재 MODE
    # ==========================================================

    try:

        current_mode = str(
            LIVE_CONFIG.get(
                "CURRENT_MODE",
                CURRENT_MODE
            )
            or ""
        ).strip().upper()

    except Exception:

        current_mode = "KOR"

    if current_mode not in (
        "KOR",
        "USA"
    ):

        current_mode = "KOR"

    # ==========================================================
    # 2. 방향 정규화 함수
    # ==========================================================

    def _normalize_direction(value):

        value = str(
            value or ""
        ).strip().upper()

        if value in (
            "BULLISH",
            "BULL",
            "LONG",
            "UP"
        ):

            return "BULLISH"

        if value in (
            "BEARISH",
            "BEAR",
            "SHORT",
            "DOWN"
        ):

            return "BEARISH"

        return ""

    # ==========================================================
    # 3. 현재 모드별 방향 후보
    # ==========================================================

    if current_mode == "USA":

        direction_keys = [

            # ① 가장 중요
            "USA_TREND_DIRECTION",

            # ② 현재 퀀트 방향
            "USA_QUANT_DIRECTION",

            # ③ 최종 방향
            "USA_FINAL_DIRECTION",

            # ④ 공통 방향
            "TREND_DIRECTION",

            # ⑤ 실제 보유 방향
            "USA_HOLDING_DIRECTION",

        ]

    else:

        direction_keys = [

            # ① 가장 중요
            "KOR_TREND_DIRECTION",

            # ② 현재 퀀트 방향
            "KOR_QUANT_DIRECTION",

            # ③ 최종 방향
            "KOR_FINAL_DIRECTION",

            # ④ 공통 방향
            "TREND_DIRECTION",

            # ⑤ 실제 보유 방향
            "KOR_HOLDING_DIRECTION",

        ]

    # ==========================================================
    # 4. 실제 BULLISH / BEARISH 찾기
    #
    # ★ NEUTRAL은 여기서 탈락시킨다.
    # ★ 임의로 방향을 만들지 않는다.
    # ==========================================================

    trend_direction = ""

    for key in direction_keys:

        candidate = _normalize_direction(
            LIVE_CONFIG.get(key)
        )

        if candidate in (
            "BULLISH",
            "BEARISH"
        ):

            trend_direction = candidate

            # ----------------------------------------------
            # 마지막 유효 방향 저장
            # ----------------------------------------------

            try:

                LAST_VALID_SHEET_TREND[
                    current_mode
                ] = candidate

            except Exception:

                pass

            break

    # ==========================================================
    # 5. 마지막 유효 방향
    #
    # 현재 봉이 NEUTRAL이어도
    # 직전에 실제로 계산된 방향을 표시
    # ==========================================================

    if trend_direction not in (
        "BULLISH",
        "BEARISH"
    ):

        try:

            last_direction = _normalize_direction(
                LAST_VALID_SHEET_TREND.get(
                    current_mode,
                    ""
                )
            )

        except Exception:

            last_direction = ""

        if last_direction in (
            "BULLISH",
            "BEARISH"
        ):

            trend_direction = last_direction

    # ==========================================================
    # 6. 그래도 없으면 UNKNOWN
    #
    # ★ 절대로 빈칸("")을 반환하지 않는다.
    # ★ BULLISH / BEARISH를 임의 생성하지 않는다.
    # ==========================================================

    # ==========================================================
    # ★ 최종 TREND_DIRECTION
    #
    # BULLISH / BEARISH가 있으면 그대로 사용
    # NEUTRAL이면 마지막 유효 방향 사용
    # 최초 실행에서만 실제 보유 방향 사용
    # 그래도 없으면 NEUTRAL
    #
    # ★ UNKNOWN / 공란 / AUTO 금지
    # ==========================================================

    if trend_direction not in (
        "BULLISH",
        "BEARISH"
    ):

        if current_mode == "USA":

            fallback_keys = [
                "USA_LAST_VALID_TREND_DIRECTION",
                "USA_TREND_DIRECTION",
                "USA_QUANT_DIRECTION",
                "USA_FINAL_DIRECTION",
                "USA_HOLDING_DIRECTION",
            ]

        else:

            fallback_keys = [
                "KOR_LAST_VALID_TREND_DIRECTION",
                "KOR_TREND_DIRECTION",
                "KOR_QUANT_DIRECTION",
                "KOR_FINAL_DIRECTION",
                "KOR_HOLDING_DIRECTION",
            ]

        trend_direction = ""

        for key in fallback_keys:

            candidate = _normalize_direction(
                LIVE_CONFIG.get(key)
            )

            if candidate in (
                "BULLISH",
                "BEARISH"
            ):

                trend_direction = candidate
                break

        # ------------------------------------------------------
        # ★ 방향을 아직 한 번도 계산하지 못한 경우
        # ------------------------------------------------------

        if trend_direction not in (
            "BULLISH",
            "BEARISH"
        ):

            trend_direction = "NEUTRAL"
    # ==========================================================
    # 7. MARKET TYPE
    #
    # ★ AUTO 절대 출력 금지
    # ==========================================================

    if current_mode == "USA":

        actual_market_type = str(
            LIVE_CONFIG.get(
                "USA_MARKET_TYPE",
                ""
            )
            or ""
        ).strip().upper()

    else:

        actual_market_type = str(
            LIVE_CONFIG.get(
                "KOR_MARKET_TYPE",
                ""
            )
            or ""
        ).strip().upper()

    # ----------------------------------------------------------
    # CURRENT_RESOLVED_MARKET_TYPE 보완
    # ----------------------------------------------------------

    if actual_market_type not in (
        "TREND",
        "SIDEWAYS"
    ):

        actual_market_type = str(
            LIVE_CONFIG.get(
                "CURRENT_RESOLVED_MARKET_TYPE",
                ""
            )
            or ""
        ).strip().upper()

    # ----------------------------------------------------------
    # ★ AUTO / UNKNOWN / 빈칸 모두 제거
    # ----------------------------------------------------------

    if actual_market_type not in (
        "TREND",
        "SIDEWAYS"
    ):

        actual_market_type = "SIDEWAYS"

    market_type = actual_market_type

    # ==========================================================
    # 8. 로그
    # ==========================================================

    log_to_file(
        f"📋 [TRADING SHEET ROW] "
        f"MODE={current_mode} "
        f"| TREND_DIRECTION={trend_direction} "
        f"| MARKET_TYPE={market_type}"
    )

    # ==========================================================
    # 9. 행 길이
    # ==========================================================

    max_len = max(
        21,
        int(target_col_idx or 1)
    )

    row_data = [""] * max_len

    # ==========================================================
    # A - 시간
    # ==========================================================

    row_data[0] = str(
        time_stamp
    )

    # ==========================================================
    # B - TREND_DIRECTION
    #
    # ★ 절대 공란이 나오지 않는다.
    # ==========================================================

    row_data[1] = trend_direction

    # ==========================================================
    # C - 실제 MARKET_TYPE
    #
    # ★ AUTO 출력 절대 금지
    # ==========================================================

    row_data[2] = market_type

    # ==========================================================
    # D - SIGNAL_CONFIRM_COUNT
    # ==========================================================

    row_data[3] = LIVE_CONFIG.get(
        "SIGNAL_CONFIRM_COUNT",
        2
    )

    # ==========================================================
    # E / F / G
    # ==========================================================

    row_data[4] = ""
    row_data[5] = ""
    row_data[6] = ""

    # ==========================================================
    # H - HARD STOP
    # ==========================================================

    row_data[7] = LIVE_CONFIG.get(
        "HARD_STOP_PERCENT",
        1.0
    )

    # ==========================================================
    # I - KOR MIN TREND
    # ==========================================================

    row_data[8] = LIVE_CONFIG.get(
        "MIN_TREND_PERCENT",
        1.0
    )

    # ==========================================================
    # J - USA MIN TREND
    # ==========================================================

    row_data[9] = LIVE_CONFIG.get(
        "MIN_TREND_PERCENT_USA",
        2.0
    )

    # ==========================================================
    # K - MAX DAILY TRADES
    # ==========================================================

    row_data[10] = LIVE_CONFIG.get(
        "MAX_DAILY_TRADES",
        100
    )

    # ==========================================================
    # L - MAX CONSECUTIVE LOSS
    # ==========================================================

    row_data[11] = LIVE_CONFIG.get(
        "MAX_CONSECUTIVE_LOSS",
        5
    )

    # ==========================================================
    # M - STOP LOSS COOLDOWN
    # ==========================================================

    row_data[12] = LIVE_CONFIG.get(
        "STOP_LOSS_COOLDOWN_SEC",
        180
    )

    # ==========================================================
    # N - MAX DAILY LOSS
    # ==========================================================

    row_data[13] = LIVE_CONFIG.get(
        "MAX_DAILY_LOSS_PERCENT",
        1.5
    )

    # ==========================================================
    # O / P
    # ==========================================================

    row_data[14] = ""
    row_data[15] = ""

    # ==========================================================
    # Q - AI MARKET STATE
    # ==========================================================

    row_data[16] = LIVE_CONFIG.get(
        "AI_MARKET_STATE",
        "N/A"
    )

    # ==========================================================
    # R - AI TREND
    # ==========================================================

    row_data[17] = LIVE_CONFIG.get(
        "AI_TREND_DIRECTION",
        "N/A"
    )

    # ==========================================================
    # S - AI CONFIDENCE
    # ==========================================================

    row_data[18] = LIVE_CONFIG.get(
        "AI_CONFIDENCE",
        0
    )

    # ==========================================================
    # T / U
    # ==========================================================

    row_data[19] = ""
    row_data[20] = ""

    # ==========================================================
    # ★ 실제 로그 컬럼
    # ==========================================================

    try:

        target_idx = int(
            target_col_idx
        ) - 1

        if target_idx >= len(row_data):

            row_data.extend(
                [""] * (
                    target_idx
                    - len(row_data)
                    + 1
                )
            )

        row_data[target_idx] = str(
            log_msg
        )

    except Exception as e:

        log_to_file(
            f"⚠️ [TRADING SHEET ROW] "
            f"log column 처리 실패: {e}"
        )

    return row_data


def _trading_sheet_log_worker():
    """
    Google Sheets TRADING 로그 전용 단일 Worker

    ★ 여러 Thread가 동시에 Sheets를 호출하지 않는다.
    ★ Queue에 모인 로그를 일정 시간 동안 모아서 한 번에 기록한다.
    """

    global TRADING_SHEET_LOG_WORKER_STARTED

    while True:

        try:

            time.sleep(2.0)

            # ------------------------------------------------------
            # Queue에서 최대 30개까지 꺼낸다.
            # ------------------------------------------------------

            batch = []

            with TRADING_SHEET_LOG_LOCK:

                while (
                    TRADING_SHEET_LOG_QUEUE
                    and len(batch) < 30
                ):

                    batch.append(
                        TRADING_SHEET_LOG_QUEUE.popleft()
                    )

            if not batch:

                continue

            # ------------------------------------------------------
            # Google Sheet 연결
            # ------------------------------------------------------

            client = get_gspread_client()

            if not client:

                # 연결 실패 시 다시 Queue에 넣는다.
                with TRADING_SHEET_LOG_LOCK:

                    for item in reversed(batch):

                        TRADING_SHEET_LOG_QUEUE.appendleft(
                            item
                        )

                time.sleep(5)

                continue

            spreadsheet_id = CONFIG.get(
                "SPREADSHEET_ID"
            )

            if not spreadsheet_id:

                log_to_file(
                    "❌ [TRADING_SHEET] "
                    "SPREADSHEET_ID 없음"
                )

                continue

            sheet = client.open_by_key(
                spreadsheet_id
            ).worksheet(
                "TRADING"
            )

            # ------------------------------------------------------
            # 실제 행 생성
            # ------------------------------------------------------

            rows = []

            for item in batch:

                try:

                    (
                        time_stamp,
                        target_col_idx,
                        log_msg
                    ) = item

                    row_data = _get_trading_log_row(
                        time_stamp,
                        target_col_idx,
                        log_msg
                    )

                    rows.append(
                        row_data
                    )

                except Exception as row_e:

                    log_to_file(
                        f"⚠️ [TRADING_SHEET] "
                        f"로그 행 생성 실패 "
                        f"| {row_e}"
                    )

            if not rows:

                continue

            # ------------------------------------------------------
            # ★ 핵심
            #
            # 기존:
            #   row_values() READ
            #   insert_row() WRITE
            #
            # 변경:
            #   READ 없음
            #   insert_rows() 1회
            #
            # ------------------------------------------------------

            success = False

            for retry in range(3):

                try:

                    sheet.insert_rows(
                        rows,
                        row=2,
                        value_input_option="USER_ENTERED"
                    )

                    success = True

                    break

                except Exception as sheet_e:

                    error_text = str(
                        sheet_e
                    )

                    if (
                        "429" in error_text
                        or "Quota exceeded"
                        in error_text
                    ):

                        wait_sec = (
                            5
                            * (retry + 1)
                        )

                        log_to_file(
                            f"⚠️ [TRADING_SHEET] "
                            f"429 발생 "
                            f"→ {wait_sec}초 후 재시도 "
                            f"| retry={retry + 1}/3"
                        )

                        time.sleep(
                            wait_sec
                        )

                        continue

                    raise

            # ------------------------------------------------------
            # 최종 실패
            # ------------------------------------------------------

            if not success:

                log_to_file(
                    f"❌ [TRADING_SHEET] "
                    f"로그 저장 최종 실패 "
                    f"| batch={len(rows)}"
                )

                # 실패한 로그는 다시 Queue에 넣는다.
                with TRADING_SHEET_LOG_LOCK:

                    for item in reversed(batch):

                        TRADING_SHEET_LOG_QUEUE.appendleft(
                            item
                        )

        except Exception as e:

            log_to_file(
                f"❌ [TRADING_SHEET] "
                f"로그 Worker 오류 "
                f"| {e}"
            )

            time.sleep(5)


def _start_trading_sheet_log_worker():
    """
    Worker 중복 실행 방지
    """

    global TRADING_SHEET_LOG_WORKER_STARTED

    with TRADING_SHEET_LOG_LOCK:

        if TRADING_SHEET_LOG_WORKER_STARTED:

            return

        TRADING_SHEET_LOG_WORKER_STARTED = True

    threading.Thread(
        target=_trading_sheet_log_worker,
        daemon=True,
        name="TRADING-SHEET-LOG-WORKER"
    ).start()

    log_to_file(
        "✅ [TRADING_SHEET] "
        "단일 로그 Worker 시작"
    )


def log_to_sheet_col(
    col,
    trade_log_text
):
    """
    ============================================================
    [TRADING 탭 비동기 로그 기록 - 최종본]
    ============================================================

    ★ Google Sheets READ 없음
    ★ 로그마다 Thread 생성 없음
    ★ Queue 방식
    ★ 단일 Worker
    ★ 2초 단위 Batch 저장
    ★ 429 자동 재시도
    """

    now_str = datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    target_col_idx = _normalize_sheet_col(
        col
    )

    try:

        log_msg = str(
            trade_log_text
        )

    except Exception:

        log_msg = ""

    # --------------------------------------------------------------
    # Worker 시작
    # --------------------------------------------------------------

    _start_trading_sheet_log_worker()

    # --------------------------------------------------------------
    # Queue 등록
    # --------------------------------------------------------------

    with TRADING_SHEET_LOG_LOCK:

        TRADING_SHEET_LOG_QUEUE.append(
            (
                now_str,
                target_col_idx,
                log_msg
            )
        )

    return True

# ==============================================================================
def log_to_all(column, log_msgs):
    """텔레그램, 로컬파일, 구글시트 TRADING 탭 통합 출력"""
    combined_msg = "\n".join(str(m) for m in log_msgs if m) if isinstance(log_msgs, (list, tuple)) else str(log_msgs)
    if not combined_msg:
        return
    log_to_file(combined_msg)
    log_to_sheet_col(column, combined_msg)
    # send_telegram_message(combined_msg)
# ==============================================================================
def send_telegram_message(msg):
    """텔레그램 메시지 발송 (타임아웃 및 블로킹 완전 방지)"""
    token = CONFIG.get('TELEGRAM_TOKEN')
    chat_id = CONFIG.get('CHAT_ID')

    if not token or not chat_id:
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": msg,
        "parse_mode": "HTML"
    }

    try:
        # 💡 timeout=3~5초 지정으로 무한 대기(Hang) 방지
        response = requests.post(url, json=payload, timeout=4)
        
        # 💡 HTTP 에러 발생 시 예외(HTTPError)를 강제로 발생시켜 except 블록으로 보냄
        response.raise_for_status()

    except requests.exceptions.Timeout:
        log_to_file("⏰ [TELEGRAM] 발송 시간 초과 (Timeout 4s) - 메시지 스킵")

    except requests.exceptions.RequestException as e:
        log_to_file(f"❌ [TELEGRAM] 발송 실패: {e}")

    except Exception as e:
        log_to_file(f"❌ [TELEGRAM] 알 수 없는 예외: {e}")

# ==============================================================================
def get_gspread_client():
    """구글 시트 클라이언트 객체 생성"""
    try:
        creds = Credentials.from_service_account_file(
            SERVICE_ACCOUNT, 
            scopes=["https://www.googleapis.com/auth/spreadsheets"]
        )
        return gspread.authorize(creds)
    except Exception as e:
        log_to_file(f"❌ [GSPREAD] 서비스 계정 인증 실패: {e}")
        return None

# ============================================================
# [USA KIS WEBSOCKET ENGINE]
#
# KIS 해외주식 WebSocket
# HDFSCNT0
#
# SOXL / SOXS
#
# 기능
# ------------------------------------------------------------
# 1. KIS WebSocket approval key 발급
# 2. SOXL / SOXS 실시간 체결 수신
# 3. PRE / REGULAR / AFTER 구분
# 4. 체결가 → 로컬 1분봉 생성
# 5. USA_PRICE_BUFFER 연결
# 6. fetch_market_dataframe()가 이 BUFFER 사용
#
# 기존 fetch_current_price()는 변경하지 않는다.
# ============================================================


# ============================================================
# 기본 설정
# ============================================================

USA_WS_URL = (
    "ws://ops.koreainvestment.com:21000"
)

USA_WS_APPROVAL_URL = (
    f"{CONFIG['URL_BASE']}/oauth2/Approval"
)

USA_WS_TR_ID = "HDFSCNT0"

USA_WS_TICKERS = (
    "SOXL",
    "SOXS",
)

USA_WS_EXCD = {
    "SOXL": "AMS",
    "SOXS": "AMS",
}


# ============================================================
# KST / NEW YORK
# ============================================================

NY_TZ = ZoneInfo("America/New_York")
KST_TZ = ZoneInfo("Asia/Seoul")


# ============================================================
# WebSocket 상태
# ============================================================

USA_WS_THREAD = None
USA_WS_STOP_EVENT = threading.Event()

USA_WS_CONNECTED = False
USA_WS_LAST_RECEIVE_TIME = 0.0


# ============================================================
# 체결 BUFFER
#
# ticker
#   -> 체결 tick
#
# 예:
# USA_TICK_BUFFER["SOXL"]
# ============================================================

USA_TICK_BUFFER = defaultdict(list)

USA_TICK_LOCK = threading.RLock()


# ============================================================
# 1분봉 BUFFER
#
# USA_PRICE_BUFFER["SOXL"]
#
# DataFrame
#
# minute_key
# open
# high
# low
# close
# volume
# ============================================================

USA_PRICE_BUFFER = {}

USA_PRICE_BUFFER_LOCK = threading.RLock()


# ============================================================
# 마지막 체결가격
# ============================================================

USA_LAST_TRADE_PRICE = {
    "SOXL": 0.0,
    "SOXS": 0.0,
}


# ============================================================
# 마지막 체결시각
# ============================================================

USA_LAST_TRADE_TIME = {
    "SOXL": None,
    "SOXS": None,
}


# ============================================================
# WebSocket 로그 중복 방지
# ============================================================

USA_WS_LAST_LOG_MINUTE = {}


# ============================================================
# 안전 숫자 변환
# ============================================================

def _usa_float(value, default=0.0):

    try:

        if value is None:
            return default

        value = (
            str(value)
            .replace(",", "")
            .strip()
        )

        if not value:
            return default

        return float(value)

    except Exception:

        return default


# ============================================================
# KIS WebSocket Approval Key
# ============================================================

def get_kis_websocket_approval_key():

    """
    KIS WebSocket 접속용 approval_key 발급.

    REST access token과 별개로
    WebSocket 접속용 승인키를 발급한다.
    """

    try:

        payload = {
            "grant_type": "client_credentials",
            "appkey": CONFIG["APP_KEY"],
            "secretkey": CONFIG["APP_SECRET"],
        }

        response = requests.post(
            USA_WS_APPROVAL_URL,
            json=payload,
            timeout=5,
        )

        response.raise_for_status()

        res = response.json()

        approval_key = (
            res.get("approval_key")
            or res.get("output", {}).get(
                "approval_key"
            )
        )

        if not approval_key:

            log_to_file(
                f"❌ [USA WS] approval_key 발급 실패 "
                f"| response={res}"
            )

            return None

        log_to_file(
            "✅ [USA WS] approval_key 발급 성공"
        )

        return approval_key

    except Exception as e:

        log_to_file(
            f"❌ [USA WS] approval_key 발급 오류 | {e}"
        )

        return None


# ============================================================
# WebSocket 구독 메시지
# ============================================================

def _build_usa_ws_subscribe(
    approval_key,
    ticker,
):
    """
    KIS 해외주식 실시간 체결 WebSocket 구독.

    SOXL / SOXS
        거래소 = AMS

    subscription key
        DAMSSOXL
        DAMSSOXS

    ★ 중요
    subscription key와 ticker를
    USA_WS_KEY_TO_TICKER에 등록한다.
    """

    ticker = str(
        ticker or ""
    ).upper().strip()

    if ticker not in USA_WS_TICKERS:
        return None

    excd = USA_WS_EXCD.get(
        ticker,
        "NAS",
    )

    tr_key = (
        f"D{excd}{ticker}"
    )

    # ----------------------------------------------------------
    # ★ subscription key → ticker
    # ----------------------------------------------------------

    USA_WS_KEY_TO_TICKER[
        tr_key
    ] = ticker

    return json.dumps(
        {
            "header": {
                "approval_key": approval_key,
                "custtype": "P",
                "tr_type": "1",
                "content-type": "utf-8",
            },
            "body": {
                "input": {
                    "tr_id": USA_WS_TR_ID,
                    "tr_key": tr_key,
                }
            },
        }
    )

# ============================================================
# WebSocket 해지 메시지
# ============================================================

def _build_usa_ws_unsubscribe(
    approval_key,
    ticker,
):

    ticker = str(
        ticker or ""
    ).upper().strip()

    excd = USA_WS_EXCD.get(
        ticker,
        "NAS"
    )

    tr_key = (
        f"D{excd}{ticker}"
    )

    return json.dumps(
        {
            "header": {
                "approval_key": approval_key,
                "custtype": "P",
                "tr_type": "2",
                "content-type": "utf-8",
            },

            "body": {
                "input": {
                    "tr_id": USA_WS_TR_ID,
                    "tr_key": tr_key,
                }
            },
        }
    )


# ============================================================
# 미국 세션 판정
# ============================================================

def get_usa_session(
    dt_ny=None
):

    if dt_ny is None:

        dt_ny = datetime.now(
            NY_TZ
        )

    if dt_ny.tzinfo is None:

        dt_ny = dt_ny.replace(
            tzinfo=NY_TZ
        )

    hhmm = (
        dt_ny.hour * 60
        +
        dt_ny.minute
    )

    # --------------------------------------------------------
    # 정규장
    # 09:30 ~ 16:00
    # --------------------------------------------------------

    if (
        9 * 60 + 30
        <= hhmm
        <
        16 * 60
    ):

        return "REGULAR"

    # --------------------------------------------------------
    # PRE
    # 04:00 ~ 09:30
    # --------------------------------------------------------

    if (
        4 * 60
        <= hhmm
        <
        9 * 60 + 30
    ):

        return "PRE"

    # --------------------------------------------------------
    # AFTER
    # 16:00 ~ 20:00
    # --------------------------------------------------------

    if (
        16 * 60
        <= hhmm
        <
        20 * 60
    ):

        return "AFTER"

    # --------------------------------------------------------
    # CLOSED
    # --------------------------------------------------------

    return "CLOSED"


# ============================================================
# 체결 시간 파싱
# ============================================================

def _parse_usa_trade_datetime(
    trade_date,
    trade_time,
):

    """
    KIS 데이터의 날짜 / 시간 문자열을
    New York timezone datetime으로 변환.
    """

    try:

        date_text = str(
            trade_date or ""
        ).strip()

        time_text = str(
            trade_time or ""
        ).strip()

        date_text = (
            date_text
            .replace("-", "")
            .replace("/", "")
        )

        time_text = (
            time_text
            .replace(":", "")
            .replace(".", "")
        )

        if len(date_text) != 8:
            return None

        if len(time_text) < 6:

            time_text = time_text.zfill(
                6
            )

        time_text = time_text[:6]

        dt = datetime.strptime(
            date_text + time_text,
            "%Y%m%d%H%M%S"
        )

        return dt.replace(
            tzinfo=NY_TZ
        )

    except Exception:

        return None


# ============================================================
# KIS 해외주식 체결 데이터 파싱
# ============================================================

def _parse_hdfs_cnt_data(
    raw_data
):
    """
    KIS 해외주식 실시간 체결 HDFSCNT0 파싱.

    반환:
        trade_time
        trade_price
        volume
        trade_date
        raw

    ★ ticker는 여기서 판정하지 않는다.
    ticker는 WebSocket subscription mapping으로 결정한다.
    """

    try:

        fields = str(
            raw_data or ""
        ).strip().split("^")

        if len(fields) < 3:
            return None

        # ------------------------------------------------------
        # 체결시간
        # ------------------------------------------------------

        trade_time = str(
            fields[1]
            if len(fields) > 1
            else ""
        ).strip()

        # ------------------------------------------------------
        # 현재가
        # ------------------------------------------------------

        trade_price = _usa_float(
            fields[2]
            if len(fields) > 2
            else 0
        )

        if trade_price <= 0:
            return None

        # ------------------------------------------------------
        # 체결량
        #
        # 기존 코드의 14번 필드를 우선 사용
        # ------------------------------------------------------

        volume = 0.0

        if len(fields) > 14:

            volume = _usa_float(
                fields[14]
            )

        # ------------------------------------------------------
        # 날짜
        # ------------------------------------------------------

        trade_date = datetime.now(
            NY_TZ
        ).strftime(
            "%Y%m%d"
        )

        return {
            "trade_time": trade_time,
            "trade_price": trade_price,
            "volume": volume,
            "trade_date": trade_date,
            "raw": fields,
        }

    except Exception as e:

        log_to_file(
            f"⚠️ [USA WS] HDFSCNT0 파싱 오류 | {e}"
        )

        return None
      
# ============================================================
# 1분봉 생성
# ============================================================

def _update_usa_minute_bar(
    ticker,
    trade_dt,
    price,
    volume=0.0,
):
    """
    실제 WebSocket 체결 tick을
    1분 OHLCV로 누적한다.

    PRE
    REGULAR
    AFTER

    모두 동일하게 처리한다.

    REST CURRENT_PRICE는 사용하지 않는다.
    """

    ticker = str(
        ticker or ""
    ).upper().strip()

    if ticker not in USA_WS_TICKERS:
        return

    price = _usa_float(
        price
    )

    volume = _usa_float(
        volume
    )

    if price <= 0:
        return

    # ==========================================================
    # timezone 보정
    # ==========================================================

    if trade_dt is None:

        trade_dt = datetime.now(
            NY_TZ
        )

    if trade_dt.tzinfo is None:

        trade_dt = trade_dt.replace(
            tzinfo=NY_TZ
        )

    else:

        trade_dt = trade_dt.astimezone(
            NY_TZ
        )

    # ==========================================================
    # session
    # ==========================================================

    session = get_usa_session(
        trade_dt
    )

    # CLOSED 체결은 받지 않는다.
    #
    # 단, 이 부분은 데이터 제공자의 timestamp가
    # 정확한 NY 시간이라는 전제.
    # ==========================================================

    if session == "CLOSED":

        log_to_file(
            f"⚠️ [USA WS] CLOSED 체결 무시 "
            f"| {ticker} "
            f"| {trade_dt}"
        )

        return

    # ==========================================================
    # 1분 key
    # ==========================================================

    minute_dt = trade_dt.replace(
        second=0,
        microsecond=0,
    )

    minute_key = minute_dt.strftime(
        "%Y%m%d%H%M"
    )

    # ==========================================================
    # ★ Tick 저장
    # ==========================================================

    tick = {
        "timestamp": trade_dt,
        "price": price,
        "volume": volume,
        "session": session,
    }

    with USA_TICK_LOCK:

        USA_TICK_BUFFER.setdefault(
            ticker,
            []
        )

        USA_TICK_BUFFER[
            ticker
        ].append(
            tick
        )

        # 최근 3시간
        cutoff = (
            trade_dt.timestamp()
            - 3 * 60 * 60
        )

        USA_TICK_BUFFER[
            ticker
        ] = [
            x
            for x in USA_TICK_BUFFER[ticker]
            if x["timestamp"].timestamp()
            >= cutoff
        ]

    # ==========================================================
    # ★ 1분봉 BUFFER
    # ==========================================================

    with USA_PRICE_BUFFER_LOCK:

        df = USA_PRICE_BUFFER.get(
            ticker
        )

        if (
            df is None
            or not isinstance(
                df,
                pd.DataFrame
            )
        ):

            df = pd.DataFrame(
                columns=[
                    "minute_key",
                    "datetime",
                    "session",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                ]
            )

        # ------------------------------------------------------
        # 숫자형 강제
        # ------------------------------------------------------

        if not df.empty:

            for col in (
                "open",
                "high",
                "low",
                "close",
                "volume",
            ):

                if col in df.columns:

                    df[col] = pd.to_numeric(
                        df[col],
                        errors="coerce",
                    ).fillna(0.0)

        # ------------------------------------------------------
        # 현재 minute 찾기
        # ------------------------------------------------------

        idx = df.index[
            df["minute_key"].astype(str)
            == minute_key
        ]

        # ======================================================
        # 새 1분봉
        # ======================================================

        if len(idx) == 0:

            new_row = {
                "minute_key": minute_key,

                "datetime": minute_dt,

                "session": session,

                "open": price,

                "high": price,

                "low": price,

                "close": price,

                "volume": volume,
            }

            df = pd.concat(
                [
                    df,
                    pd.DataFrame(
                        [new_row]
                    ),
                ],
                ignore_index=True,
            )

        # ======================================================
        # 기존 1분봉 업데이트
        # ======================================================

        else:

            row_idx = idx[-1]

            old_high = _usa_float(
                df.at[
                    row_idx,
                    "high"
                ]
            )

            old_low = _usa_float(
                df.at[
                    row_idx,
                    "low"
                ]
            )

            old_volume = _usa_float(
                df.at[
                    row_idx,
                    "volume"
                ]
            )

            df.at[
                row_idx,
                "high"
            ] = max(
                old_high,
                price
            )

            df.at[
                row_idx,
                "low"
            ] = min(
                old_low,
                price
            )

            df.at[
                row_idx,
                "close"
            ] = price

            df.at[
                row_idx,
                "volume"
            ] = (
                old_volume
                + volume
            )

            # session도 현재 tick 기준 유지
            df.at[
                row_idx,
                "session"
            ] = session

        # ======================================================
        # 시간순 정렬
        # ======================================================

        df = (
            df
            .sort_values(
                "minute_key"
            )
            .drop_duplicates(
                subset=[
                    "minute_key"
                ],
                keep="last",
            )
            .reset_index(
                drop=True
            )
        )

        # ======================================================
        # 최근 180분
        # ======================================================

        if len(df) > 180:

            df = df.iloc[
                -180:
            ].reset_index(
                drop=True
            )

        # ======================================================
        # BUFFER 저장
        # ======================================================

        USA_PRICE_BUFFER[
            ticker
        ] = df

        USA_LAST_TRADE_PRICE[
            ticker
        ] = price

        USA_LAST_TRADE_TIME[
            ticker
        ] = trade_dt

    # ==========================================================
    # LIVE_CONFIG
    # ==========================================================

    with STATE_LOCK:

        LIVE_CONFIG[
            f"USA_WS_PRICE_{ticker}"
        ] = price

        LIVE_CONFIG[
            f"USA_WS_SESSION_{ticker}"
        ] = session

        LIVE_CONFIG[
            f"USA_WS_LAST_TRADE_{ticker}"
        ] = trade_dt.strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        LIVE_CONFIG[
            f"USA_WS_MINUTE_{ticker}"
        ] = minute_key

    # ==========================================================
    # 로그
    # ==========================================================

    log_key = (
        f"{ticker}_{minute_key}"
    )

    if USA_WS_LAST_LOG_MINUTE.get(
        ticker
    ) != log_key:

        USA_WS_LAST_LOG_MINUTE[
            ticker
        ] = log_key

        log_to_file(
            f"📈 [USA WS 1M] "
            f"TICKER={ticker} "
            f"| SESSION={session} "
            f"| MINUTE={minute_key} "
            f"| PRICE={price:.4f} "
            f"| BARS={len(df)}"
        )


# ============================================================
# WebSocket 메시지 처리
# ============================================================
def _handle_usa_ws_message(
    message
):
    """
    KIS 해외주식 WebSocket 수신 처리.

    흐름:

        HDFSCNT0
            ↓
        subscription key 확인
            ↓
        SOXL / SOXS 결정
            ↓
        체결가격
            ↓
        _update_usa_minute_bar()
            ↓
        USA_PRICE_BUFFER
    """

    global USA_WS_LAST_RECEIVE_TIME
    global USA_WS_LAST_TICKER

    try:

        USA_WS_LAST_RECEIVE_TIME = time.time()

        # ======================================================
        # bytes → str
        # ======================================================

        if isinstance(
            message,
            bytes
        ):

            message = message.decode(
                "utf-8",
                errors="ignore",
            )

        message = str(
            message or ""
        ).strip()

        if not message:
            return

        # ======================================================
        # PINGPONG
        # ======================================================

        if message.upper() == "PINGPONG":
            return

        # ======================================================
        # JSON
        #
        # 구독 ACK / 시스템 메시지
        # ======================================================

        if message.startswith("{"):

            try:

                obj = json.loads(
                    message
                )

            except Exception:
                return

            header = obj.get(
                "header",
                {}
            ) or {}

            body = obj.get(
                "body",
                {}
            ) or {}

            tr_id = str(
                header.get(
                    "tr_id",
                    ""
                )
                or ""
            ).strip()

            msg1 = body.get(
                "msg1"
            )

            rt_cd = body.get(
                "rt_cd"
            )

            if tr_id == "PINGPONG":
                return

            log_to_file(
                f"📡 [USA WS ACK] "
                f"TR_ID={tr_id} "
                f"RT_CD={rt_cd} "
                f"MSG={msg1}"
            )

            return

        # ======================================================
        # 실시간 데이터
        #
        # 0|HDFSCNT0|001|...
        # ======================================================

        if not message.startswith("0|"):
            return

        parts = message.split(
            "|",
            3
        )

        if len(parts) < 4:
            return

        encrypted_flag = parts[0]
        tr_id = parts[1]
        data_count = parts[2]
        payload = parts[3]

        if tr_id != USA_WS_TR_ID:
            return

        # ======================================================
        # count
        # ======================================================

        try:

            count = int(
                data_count
            )

        except Exception:

            count = 1

        # ======================================================
        # ★ 중요
        #
        # HDFSCNT0 payload에는 subscription ticker를
        # 안정적으로 앞쪽 필드에서 찾을 수 있다고 가정하면 안 된다.
        #
        # 현재 KIS 구독 구조에서는 subscription key mapping을
        # 이용해야 한다.
        # ======================================================

        ticker = None

        # ------------------------------------------------------
        # 1차: payload에서 ticker 직접 탐색
        #
        # 발견되면 가장 우선
        # ------------------------------------------------------

        payload_fields = str(
            payload or ""
        ).split("^")

        for value in payload_fields:

            value = str(
                value or ""
            ).upper().strip()

            if value in USA_WS_TICKERS:

                ticker = value
                break

        # ------------------------------------------------------
        # 2차: payload에서 못 찾은 경우
        #
        # 마지막 정상 ticker 사용
        #
        # ★ 단, 구독이 두 종목이고 데이터가 동시에 섞여
        # 들어오는 구조라면 이것만으로는 충분하지 않다.
        # 따라서 아래 WebSocket 수신부에서
        # subscription별 처리도 함께 고려해야 한다.
        # ------------------------------------------------------

        if ticker is None:

            ticker = USA_WS_LAST_TICKER

        if ticker not in USA_WS_TICKERS:

            log_to_file(
                f"⚠️ [USA WS] ticker 식별 실패 "
                f"| TR={tr_id} "
                f"| COUNT={count} "
                f"| PAYLOAD={payload[:200]}"
            )

            return

        USA_WS_LAST_TICKER = ticker

        # ======================================================
        # 체결 데이터 파싱
        # ======================================================

        parsed = _parse_hdfs_cnt_data(
            payload
        )

        if not parsed:
            return

        # ======================================================
        # 체결시간
        # ======================================================

        trade_time = str(
            parsed.get(
                "trade_time",
                ""
            )
            or ""
        ).strip()

        trade_date = str(
            parsed.get(
                "trade_date",
                ""
            )
            or ""
        ).strip()

        trade_dt = _parse_usa_trade_datetime(
            trade_date,
            trade_time,
        )

        if trade_dt is None:

            trade_dt = datetime.now(
                NY_TZ
            )

        # ======================================================
        # 가격
        # ======================================================

        trade_price = _usa_float(
            parsed.get(
                "trade_price",
                0
            )
        )

        if trade_price <= 0:
            return

        # ======================================================
        # 거래량
        # ======================================================

        volume = _usa_float(
            parsed.get(
                "volume",
                0
            )
        )

        # ======================================================
        # ★ 실제 체결 → 1분봉
        # ======================================================

        _update_usa_minute_bar(
            ticker=ticker,
            trade_dt=trade_dt,
            price=trade_price,
            volume=volume,
        )

    except Exception as e:

        log_to_file(
            f"❌ [USA WS] 메시지 처리 오류 | {e}"
        )

# ============================================================
# WebSocket worker
# ============================================================

async def _usa_websocket_worker():

    global USA_WS_CONNECTED

    while not USA_WS_STOP_EVENT.is_set():

        approval_key = (
            get_kis_websocket_approval_key()
        )

        if not approval_key:

            await asyncio.sleep(
                10
            )

            continue

        try:

            log_to_file(
                "🔌 [USA WS] WebSocket 연결 시도"
            )

            async with websockets.connect(
                USA_WS_URL,
                ping_interval=20,
                ping_timeout=20,
                close_timeout=5,
                max_size=4 * 1024 * 1024,
            ) as ws:

                USA_WS_CONNECTED = True

                log_to_file(
                    "✅ [USA WS] WebSocket 연결 성공"
                )

                # --------------------------------------------
                # SOXL / SOXS 구독
                # --------------------------------------------

                for ticker in USA_WS_TICKERS:

                    subscribe_message = (
                        _build_usa_ws_subscribe(
                            approval_key,
                            ticker,
                        )
                    )

                    await ws.send(
                        subscribe_message
                    )

                    log_to_file(
                        f"📡 [USA WS] "
                        f"구독 요청 "
                        f"| TR={USA_WS_TR_ID} "
                        f"| TICKER={ticker} "
                        f"| KEY=D"
                        f"{USA_WS_EXCD.get(ticker)}"
                        f"{ticker}"
                    )

                    await asyncio.sleep(
                        0.3
                    )

                # --------------------------------------------
                # 수신 루프
                # --------------------------------------------

                while not USA_WS_STOP_EVENT.is_set():

                    try:

                        message = await asyncio.wait_for(
                            ws.recv(),
                            timeout=30,
                        )

                        _handle_usa_ws_message(
                            message
                        )

                    except asyncio.TimeoutError:

                        # 연결이 살아있는지 확인
                        try:

                            pong = await ws.ping()

                            await asyncio.wait_for(
                                pong,
                                timeout=5
                            )

                        except Exception:

                            log_to_file(
                                "⚠️ [USA WS] "
                                "PING 실패 → 재연결"
                            )

                            break

                    except Exception as e:

                        log_to_file(
                            f"⚠️ [USA WS] "
                            f"수신 오류 → 재연결 | {e}"
                        )

                        break

        except Exception as e:

            log_to_file(
                f"❌ [USA WS] 연결 오류 | {e}"
            )

        finally:

            USA_WS_CONNECTED = False

            log_to_file(
                "🔌 [USA WS] 연결 종료"
            )

        if not USA_WS_STOP_EVENT.is_set():

            await asyncio.sleep(
                5
            )


# ============================================================
# WebSocket Thread
# ============================================================

def usa_websocket_thread():

    log_to_file(
        "🚀 [USA WS] WebSocket thread 시작"
    )

    try:

        asyncio.run(
            _usa_websocket_worker()
        )

    except Exception as e:

        log_to_file(
            f"❌ [USA WS] Thread 종료 오류 | {e}"
        )

    finally:

        log_to_file(
            "🛑 [USA WS] WebSocket thread 종료"
        )


# ============================================================
# WebSocket 시작
# ============================================================

def start_usa_websocket():

    global USA_WS_THREAD

    if (
        USA_WS_THREAD is not None
        and USA_WS_THREAD.is_alive()
    ):

        log_to_file(
            "ℹ️ [USA WS] 이미 실행 중"
        )

        return

    USA_WS_STOP_EVENT.clear()

    USA_WS_THREAD = threading.Thread(
        target=usa_websocket_thread,
        name="USA-WebSocket",
        daemon=True,
    )

    USA_WS_THREAD.start()

    log_to_file(
        "🚀 [USA WS] START"
    )


# ============================================================
# WebSocket 종료
# ============================================================

def stop_usa_websocket():

    USA_WS_STOP_EVENT.set()

    log_to_file(
        "🛑 [USA WS] STOP 요청"
    )


# ============================================================
# 현재 WebSocket 가격
# ============================================================

def get_usa_ws_price(
    ticker
):

    ticker = str(
        ticker or ""
    ).upper().strip()

    return _usa_float(
        USA_LAST_TRADE_PRICE.get(
            ticker,
            0.0
        )
    )


# ============================================================
# 현재 1분봉 BUFFER
# ============================================================

def get_usa_price_buffer(
    ticker,
    bars=120,
):
    """
    WebSocket 실제 체결로 생성된
    USA 1분봉 BUFFER 반환.
    """

    ticker = str(
        ticker or ""
    ).upper().strip()

    if ticker not in USA_WS_TICKERS:

        return pd.DataFrame()

    with USA_PRICE_BUFFER_LOCK:

        df = USA_PRICE_BUFFER.get(
            ticker
        )

        if (
            df is None
            or not isinstance(
                df,
                pd.DataFrame
            )
            or df.empty
        ):

            return pd.DataFrame()

        result = df.copy()

    # ----------------------------------------------------------
    # 시간순 정렬
    # ----------------------------------------------------------

    if "minute_key" in result.columns:

        result = (
            result
            .sort_values(
                "minute_key"
            )
            .reset_index(
                drop=True
            )
        )

    # ----------------------------------------------------------
    # bars
    # ----------------------------------------------------------

    if bars is not None:

        try:

            bars = int(
                bars
            )

            if bars > 0:

                result = result.iloc[
                    -bars:
                ].copy()

        except Exception:
            pass

    return result.reset_index(
        drop=True
    )

# ==============================================================================

def reset_daily_variables():
    global TODAY_TRADE_COUNT, TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT
    global TODAY_NET_RETURN, TRADING_SHUTDOWN_TODAY, CONSECUTIVE_LOSS_COUNT
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_DICT  # 👈 딕셔너리 전역 선언 추가
    global TODAY_CUMULATIVE_LOSS_PCT

    with STATE_LOCK:
        TODAY_TRADE_COUNT = 0
        TODAY_LOSS_COUNT = 0
        TODAY_TOTAL_LOSS_COUNT = 0
        TODAY_NET_RETURN = 0.0
        TRADING_SHUTDOWN_TODAY = False
        CONSECUTIVE_LOSS_COUNT = 0
        STOP_LOSS_IN_PROGRESS = False
        STOP_LOSS_COOLDOWN_DICT = {}  # 👈 초기화 시 딕셔너리 비우기
        TODAY_CUMULATIVE_LOSS_PCT = 0.0

    log_to_all(COL_SUMM, "🔄 [SYSTEM] 일일 매매 누적 데이터 및 리스크 제어 변수가 초기화되었습니다.")

# ==============================================================================
import socket  # 👈 파일 최상단 또는 함수 내부에 추가

def sync_sheet_settings():
    """구글 시트 'SETTING' 탭 (가로 헤더 형태)에서 실시간 파라미터 동기화 (초단타 최적화 버전)"""
    global LAST_SHEET_LOAD_TIME, LIVE_CONFIG, OBSERVATION_MODE

    now = time.time()

    # # 60초 주기 체크
    # if now - LAST_SHEET_LOAD_TIME < 60:
    #     return

    # 💡 구글 시트 통신 시 최대 3초 이상 걸리면 강제로 Timeout 에러를 내도록 설정
    default_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(3.0)

    try:
        client = get_gspread_client()
        if not client:
            return

        sheet_id = CONFIG.get("SPREADSHEET_ID")
        doc = client.open_by_key(sheet_id)
        
        # 'SETTING' 워크시트 선택
        setting_ws = doc.worksheet("SETTING")
        
        # 가로 열(Column Header) 기반 데이터 읽기
        records = setting_ws.get_all_records(value_render_option='UNFORMATTED_VALUE')
        if not records:
            return

        # 2행(첫 번째 데이터 행) 추출
        row = records[0]

        # 숫자 파싱 보조 함수
        def parse_num(v, default=0.0):
            if v is None or str(v).strip() == "":
                return default
            try:
                clean_v = str(v).replace("%", "").replace("₩", "").replace("$", "").replace(",", "").strip()
                return float(clean_v)
            except ValueError:
                return default

        # 불리언(True/False) 파싱 보조 함수
        def parse_bool(v, default=False):
            if v is None:
                return default
            val_str = str(v).strip().upper()
            return val_str in ["TRUE", "1", "Y", "YES"]

        updated_keys = []

        # 1. HARD_STOP_PERCENT (진입가 대비 비상 손절)
        if "HARD_STOP_PERCENT" in row:
            val = abs(parse_num(row["HARD_STOP_PERCENT"], 0.4))
            if LIVE_CONFIG.get("HARD_STOP_PERCENT") != val:
                LIVE_CONFIG["HARD_STOP_PERCENT"] = val
                updated_keys.append(f"HardStop={val}%")

        # 3. TAKE_PROFIT_PERCENT (목표가 익절 %)
        if "TAKE_PROFIT_PERCENT" in row:
            val = abs(parse_num(row["TAKE_PROFIT_PERCENT"], 0.6))
            if LIVE_CONFIG.get("TAKE_PROFIT_PERCENT") != val:
                LIVE_CONFIG["TAKE_PROFIT_PERCENT"] = val
                updated_keys.append(f"TakeProfit={val}%")

        # 3-0. TAKE_PROFIT_COOLDOWN_SEC (시간 초)
        # if "TAKE_PROFIT_COOLDOWN_SEC" in row:
        #     val = abs(parse_num(row["TAKE_PROFIT_COOLDOWN_SEC"], 60))
        #     if LIVE_CONFIG.get("TAKE_PROFIT_COOLDOWN_SEC") != val:
        #         LIVE_CONFIG["TAKE_PROFIT_COOLDOWN_SEC"] = val
        #         updated_keys.append(f"TakeProfitCooldown={val}%")

        # 4. TRAILING_START_PERCENT & TRAILING_STOP_PERCENT (트레일링스탑)\
        # if "TRAILING_START_PERCENT" in row:
        #     val = abs(parse_num(row["TRAILING_START_PERCENT"], 0.25))
        #     if LIVE_CONFIG.get("TRAILING_START_PERCENT") != val:
        #         LIVE_CONFIG["TRAILING_START_PERCENT"] = val
        #         updated_keys.append(f"TrailingStart={val}%")

        # if "TRAILING_STOP_PERCENT" in row :
        #     col_name = "TRAILING_STOP_PERCENT" in row
        #     val = abs(parse_num(row[col_name], 0.1))
        #     if LIVE_CONFIG.get("TRAILING_STOP_PERCENT") != val:
        #         LIVE_CONFIG["TRAILING_STOP_PERCENT"] = val
        #         updated_keys.append(f"TrailingDrop={val}%")

        # 5. MIN_TREND_PERCENT & MIN_TREND_PERCENT_USA (최소 변동폭 필터)
        if "MIN_TREND_PERCENT" in row:
            val = abs(parse_num(row["MIN_TREND_PERCENT"], 0.15))
            if LIVE_CONFIG.get("MIN_TREND_PERCENT") != val:
                LIVE_CONFIG["MIN_TREND_PERCENT"] = val
                updated_keys.append(f"MinTrend={val}%")

        if "MIN_TREND_PERCENT_USA" in row:
            val = abs(parse_num(row["MIN_TREND_PERCENT_USA"], 0.2))
            if LIVE_CONFIG.get("MIN_TREND_PERCENT_USA") != val:
                LIVE_CONFIG["MIN_TREND_PERCENT_USA"] = val
                updated_keys.append(f"MinTrendUSA={val}%")

        # 6. MAX_DAILY_TRADES (일일 최대 매매 횟수)
        if "MAX_DAILY_TRADES" in row:
            val = int(parse_num(row["MAX_DAILY_TRADES"], 20))
            if LIVE_CONFIG.get("MAX_DAILY_TRADES") != val:
                LIVE_CONFIG["MAX_DAILY_TRADES"] = val
                updated_keys.append(f"MaxTrades={val}")

        # 7. RESERVE_CASH & RESERVE_CASH_USD (예수금 유치금액)
        if "RESERVE_CASH" in row:
            val = parse_num(row["RESERVE_CASH"], 200000.0)
            if LIVE_CONFIG.get("RESERVE_CASH") != val:
                LIVE_CONFIG["RESERVE_CASH"] = val

        if "RESERVE_CASH_USD" in row:
            val = parse_num(row["RESERVE_CASH_USD"], 10.0)
            if LIVE_CONFIG.get("RESERVE_CASH_USD") != val:
                LIVE_CONFIG["RESERVE_CASH_USD"] = val
                updated_keys.append(f"ReserveUSD=${val}")

        # 7-3. INTEGRATED_MARGIN (통합증거금)
        if "INTEGRATED_MARGIN" in row:
            val = parse_bool(row["INTEGRATED_MARGIN"], default=True)
            if LIVE_CONFIG.get("INTEGRATED_MARGIN") != val:
                LIVE_CONFIG["INTEGRATED_MARGIN"] = val
                updated_keys.append(f"IntegratedMargin={val}")

        # 7-4. EXCHANGE_RATE (환전))
        if "EXCHANGE_RATE" in row:
            val = parse_num(row["EXCHANGE_RATE"], 1450.0)
            if LIVE_CONFIG.get("EXCHANGE_RATE") != val:
                LIVE_CONFIG["EXCHANGE_RATE"] = val
                updated_keys.append(f"ExchangeRate={val}")

        # 8. 손절 및 리스크 제어 관련 신규 추가 변수
        # 8-1. MAX_CONSECUTIVE_LOSS (연속 손절 셧다운 한도, 기본값 5회)
        if "MAX_CONSECUTIVE_LOSS" in row:
            val = int(parse_num(row["MAX_CONSECUTIVE_LOSS"], 5))
            if LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS") != val:
                LIVE_CONFIG["MAX_CONSECUTIVE_LOSS"] = val
                updated_keys.append(f"MaxConsLoss={val}")

        # 8-2. STOP_LOSS_COOLDOWN_SEC (단발 손절 쿨다운 초, 기본값 180초 = 3분)
        if "STOP_LOSS_COOLDOWN_SEC" in row:
            val = float(parse_num(row["STOP_LOSS_COOLDOWN_SEC"], 180))
            if LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC") != val:
                LIVE_CONFIG["STOP_LOSS_COOLDOWN_SEC"] = val
                updated_keys.append(f"SL_Cooldown={val}s")

        # 8-3. LONG_COOLDOWN_SEC (3연속 손절 장기 쿨다운 초, 기본값 1800초 = 30분)
        # if "LONG_COOLDOWN_SEC" in row:
        #     val = float(parse_num(row["LONG_COOLDOWN_SEC"], 1800))
        #     if LIVE_CONFIG.get("LONG_COOLDOWN_SEC") != val:
        #         LIVE_CONFIG["LONG_COOLDOWN_SEC"] = val
        #         updated_keys.append(f"LongCooldown={val}s")

        # 8-4. MAX_DAILY_LOSS_PERCENT (당일 총 누적 손실 한도 %, 기본값 1.5%)
        if "MAX_DAILY_LOSS_PERCENT" in row:
            val = abs(parse_num(row["MAX_DAILY_LOSS_PERCENT"], 1.5))
            if LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT") != val:
                LIVE_CONFIG["MAX_DAILY_LOSS_PERCENT"] = val
                updated_keys.append(f"MaxDailyLoss={val}%")

        # 9. CURRENT_MODE (시장 모드 및 대상 종목)
        # if "CURRENT_MODE" in row:
        #     m = str(row["CURRENT_MODE"]).strip().upper()
            
        #     if m in ["KOR", "USA", "WAIT"]:
        #         LIVE_CONFIG["CURRENT_MODE"] = m
        #     else:
        #         now_kst = datetime.now(zoneinfo.ZoneInfo("Asia/Seoul"))
        #         now_ny = datetime.now(zoneinfo.ZoneInfo("America/New_York"))
        #         kst_wd = now_kst.weekday()
        #         kst_t = now_kst.strftime("%H%M")
        #         ny_wd = now_ny.weekday()
        #         ny_t = now_ny.strftime("%H%M")

        #         if kst_wd < 5 and "0850" <= kst_t <= "1530":
        #             LIVE_CONFIG["CURRENT_MODE"] = "KOR"
        #         elif ny_wd < 5 and "0915" <= ny_t < "1600":
        #             LIVE_CONFIG["CURRENT_MODE"] = "USA"
        #         else:
        #             LIVE_CONFIG["CURRENT_MODE"] = "WAIT"

        #     active_mode = LIVE_CONFIG.get("CURRENT_MODE")
        #     if active_mode == "USA":
        #         LIVE_CONFIG["CURRENT_LEV"] = "SOXL"
        #         LIVE_CONFIG["CURRENT_INV"] = "SOXS"
        #     elif active_mode == "KOR":
        #         LIVE_CONFIG["CURRENT_LEV"] = "069500"
        #         LIVE_CONFIG["CURRENT_INV"] = "114800"
        
        # =========================================================
        # 9. CURRENT_MODE
        # =========================================================
        # Google Sheet의 CURRENT_MODE를 최우선으로 반영
        # KOR / USA / WAIT만 허용
        # =========================================================

        if "CURRENT_MODE" in row:

            sheet_mode = str(
                row["CURRENT_MODE"]
            ).strip().upper()

            old_mode = str(
                LIVE_CONFIG.get(
                    "CURRENT_MODE",
                    "WAIT"
                )
            ).strip().upper()

            # -----------------------------------------------------
            # 명시적인 KOR / USA / WAIT
            # -----------------------------------------------------

            if sheet_mode in (
                "KOR",
                "USA",
                "WAIT"
            ):

                LIVE_CONFIG["CURRENT_MODE"] = sheet_mode

                # 모드 변경 시에만 로그
                if old_mode != sheet_mode:

                    updated_keys.append(
                        f"CURRENT_MODE={old_mode}→{sheet_mode}"
                    )

                    log_to_file(
                        f"🚨 [MODE SHEET] "
                        f"Google Sheet CURRENT_MODE 변경 "
                        f"| {old_mode} → {sheet_mode}"
                    )

            # -----------------------------------------------------
            # 잘못된 값
            # -----------------------------------------------------

            else:

                log_to_file(
                    f"⚠️ [MODE SHEET] "
                    f"잘못된 CURRENT_MODE 값 "
                    f"| VALUE={sheet_mode} "
                    f"| 기존={old_mode}"
                )

            # -----------------------------------------------------
            # 현재 모드에 따른 종목 설정
            # -----------------------------------------------------

            active_mode = str(
                LIVE_CONFIG.get(
                    "CURRENT_MODE",
                    "WAIT"
                )
            ).strip().upper()

            if active_mode == "USA":

                LIVE_CONFIG["CURRENT_LEV"] = "SOXL"
                LIVE_CONFIG["CURRENT_INV"] = "SOXS"

            elif active_mode == "KOR":

                LIVE_CONFIG["CURRENT_LEV"] = "069500"
                LIVE_CONFIG["CURRENT_INV"] = "114800"

            else:

                LIVE_CONFIG["CURRENT_LEV"] = None
                LIVE_CONFIG["CURRENT_INV"] = None

            # -----------------------------------------------------
            # ★ 최종 확인 로그
            # -----------------------------------------------------

            log_to_file(
                f"🔎 [MODE SHEET READ] "
                f"SHEET={sheet_mode} "
                f"| LIVE_CONFIG={LIVE_CONFIG.get('CURRENT_MODE')} "
                f"| LEV={LIVE_CONFIG.get('CURRENT_LEV')} "
                f"| INV={LIVE_CONFIG.get('CURRENT_INV')}"
            )
            
        # 11. OBSERVATION_MODE (관망 모드)
        # if "OBSERVATION_MODE" in row:
        #     val = parse_bool(row["OBSERVATION_MODE"], default=False)
        #     OBSERVATION_MODE = val
            
        #     # 대소문자 이슈 방지를 위해 두 키 모두 업데이트
        #     if LIVE_CONFIG.get("OBSERVATION_MODE") != val:
        #         LIVE_CONFIG["OBSERVATION_MODE"] = val
        #         LIVE_CONFIG["ObservationMode"] = val  # 호환성 유지
        #         updated_keys.append(f"OBSERVATION_MODE={val}")

        # 12. MARKET_TYPE (장세 타입: "AUTO", "SIDEWAYS", "TREND")
        if "MARKET_TYPE" in row:
            # 공백 제거 및 대문자 변환
            val = str(row["MARKET_TYPE"]).strip().upper()
            
            # AUTO, TREND, SIDEWAYS 이외의 값이 들어오면 기본값 AUTO 적용
            if val not in ["AUTO", "TREND", "SIDEWAYS"]:
                val = "AUTO"

            MARKET_TYPE = val
            if LIVE_CONFIG.get("MARKET_TYPE") != val:
                LIVE_CONFIG["MARKET_TYPE"] = val
                updated_keys.append(f"MarketType={val}")

        # 5-1. SIGNAL_CONFIRM_COUNT
        # 신호 전환 확인 횟수
        if "SIGNAL_CONFIRM_COUNT" in row:
            val = max(
                1,
                int(parse_num(row["SIGNAL_CONFIRM_COUNT"], 2))
            )

            if LIVE_CONFIG.get("SIGNAL_CONFIRM_COUNT") != val:
                LIVE_CONFIG["SIGNAL_CONFIRM_COUNT"] = val
                updated_keys.append(
                    f"SignalConfirm={val}"
                )


        # 5-2. SWITCH_UP_PERCENT
        # 급격한 방향 전환 기준
        # if "SWITCH_UP_PERCENT" in row:
        #     val = abs(
        #         parse_num(
        #             row["SWITCH_UP_PERCENT"],
        #             0.30
        #         )
        #     )

        #     if LIVE_CONFIG.get("SWITCH_UP_PERCENT") != val:
        #         LIVE_CONFIG["SWITCH_UP_PERCENT"] = val
        #         updated_keys.append(
        #             f"SwitchUp={val}%"
        #         )

        # 5-3. RAPID_RISE_PERCENT
        # 단기 급등 감지
        # if "RAPID_RISE_PERCENT" in row:
        #     val = abs(
        #         parse_num(
        #             row["RAPID_RISE_PERCENT"],
        #             0.30
        #         )
        #     )

        #     if LIVE_CONFIG.get("RAPID_RISE_PERCENT") != val:
        #         LIVE_CONFIG["RAPID_RISE_PERCENT"] = val
        #         updated_keys.append(
        #             f"RapidRise={val}%"
        #         )

        # 2. RAPID_DROP_PERCENT (단기 급락 감지)
        # if "RAPID_DROP_PERCENT" in row:
        #     val = abs(parse_num(row["RAPID_DROP_PERCENT"], 0.15))
        #     if LIVE_CONFIG.get("RAPID_DROP_PERCENT") != val:
        #         LIVE_CONFIG["RAPID_DROP_PERCENT"] = val
        #         updated_keys.append(f"RapidDrop={val}%")

        # 7-3. GEMINI_TEST_MODE ()
        # if "GEMINI_TEST_MODE" in row:
        #     val = parse_bool(row["GEMINI_TEST_MODE"], default=True)
        #     if LIVE_CONFIG.get("GEMINI_TEST_MODE") != val:
        #         LIVE_CONFIG["GEMINI_TEST_MODE"] = val
        #         updated_keys.append(f"GeminiTestMode={val}")

        # 로그 출력
        if updated_keys:
            log_to_file(f"🔄 [SETTING] 시트 설정 변경 반영됨: {', '.join(updated_keys)}")

    finally:
        # 소켓 타임아웃 원복
        socket.setdefaulttimeout(default_timeout)

    # except Exception as err:
    #     log_to_all(
    #         COL_SUMM,
    #         f"⚠️ [SETTING] 'SETTING' 탭 불러오기 실패 (기존 설정 유지): {err}")

# ==============================================================================
    
# ==============================================================================
# 4-0. 
# ==============================================================================

def kis_request(method, url, **kwargs):
    """
    한국투자증권 REST API 공통 호출 함수 (타임아웃 및 안전장치 강화)
    """
    global KIS_LAST_REQUEST_TIME
    global KIS_REQUEST_COUNT
    global KIS_LAST_REQUEST_TS

    method = method.upper()

    # 💡 [핵심 해결책 1] timeout이 호출부에서 넘어오지 않았다면 기본 5초 강제 지정
    if 'timeout' not in kwargs:
        kwargs['timeout'] = 5

    # KIS API 호출 전체를 하나의 Lock으로 직렬화
    with KIS_API_LOCK:
        now = time.monotonic()
        elapsed = now - KIS_LAST_REQUEST_TIME

        if elapsed < KIS_MIN_REQUEST_INTERVAL:
            sleep_time = KIS_MIN_REQUEST_INTERVAL - elapsed
            time.sleep(sleep_time)

        request_start = time.monotonic()

        try:
            response = requests.request(
                method,
                url,
                **kwargs
            )

            KIS_LAST_REQUEST_TIME = time.monotonic()
            KIS_LAST_REQUEST_TS = time.time()
            KIS_REQUEST_COUNT += 1

            if response.status_code == 403:
                log_to_file(
                    "🚨 [KIS API] HTTP 403 발생 - "
                    "유량 제한 또는 접근 거부 여부를 확인하세요."
                )

            return response

        except requests.exceptions.Timeout:
            # 💡 [핵심 해결책 2] 타임아웃 발생 시 락을 해제하며 예외 로그 기록
            KIS_LAST_REQUEST_TIME = time.monotonic()
            log_to_all(
                COL_SUMM,
                f"⏰ [KIS API] {method} {url} 요청 시간 초과 (Timeout)"
            )
            raise

        except Exception as e:
            KIS_LAST_REQUEST_TIME = time.monotonic()
            log_to_all(
                COL_SUMM,
                f"❌ [KIS API] {method} 요청 실패: {url} / {e}"
            )
            raise

# ==============================================================================
# 4. 통합 증권 API 레이어
# ==============================================================================
def get_access_token():
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME
    if ACCESS_TOKEN and time.time() < TOKEN_EXPIRE_TIME - 600:
        return ACCESS_TOKEN
    
    url = f"{CONFIG.get('URL_BASE')}/oauth2/tokenP"
    body = {"grant_type": "client_credentials", "appkey": CONFIG.get("APP_KEY"), "appsecret": CONFIG.get("APP_SECRET")}
    try:
        # res = requests.post(url, json=body, timeout=5)
        res = kis_request(
            "POST",
            url,
            json=body,
            timeout=5
        )
        if res.status_code == 200 and res.text.strip():
            res_json = res.json()
            ACCESS_TOKEN = res_json["access_token"]
            TOKEN_EXPIRE_TIME = time.time() + int(res_json.get("expires_in", 86400))
            log_to_file("🔑 [AUTH] 한국투자증권 API AccessToken 발급 완료")
            return ACCESS_TOKEN
    except Exception as e:
        log_to_file(f"❌ [AUTH] 토큰 발급 예외 발생: {e}")
    return None

# ==============================================================================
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
        "custtype": "P"
    }

# ==============================================================================

def fetch_usa_ask_price(ticker):
    """
    =========================================================
    🇺🇸 KIS 미국주식 매수용 Ask 1호가 조회 - 실전용
    =========================================================

    목적
    ---------------------------------------------------------
    미국주식 BUY 주문 전에 실제 매도 1호가(ASK1)를 조회한다.

    KIS API
    ---------------------------------------------------------
    URL:
        /uapi/overseas-price/v1/quotations/inquire-asking-price

    TR_ID:
        HHDFS00000300

    주요 대응
    ---------------------------------------------------------
    1. SOXL / SOXS → AMS
    2. 일반 NASDAQ 종목 → NAS
    3. API 실패 시 최대 3회 재시도
    4. output1 / output2 모두 대응
    5. askp1 / askp2 / askp3 보조 확인
    6. 문자열 / 콤마 / None 안전 처리
    7. 비정상 가격 차단
    8. 상세 로그 기록
    9. 예외 발생 시 0.0 반환
    =========================================================
    """

    # =========================================================
    # 0. 기본값
    # =========================================================

    ticker = str(ticker or "").strip().upper()

    if not ticker:

        log_to_file(
            "❌ [US ASK] ticker가 비어 있음"
        )

        return 0.0

    # =========================================================
    # 1. 거래소 코드
    # =========================================================

    # SOXL / SOXS
    # KIS 해외주식 API에서는 AMS 사용
    if ticker in (
        "SOXL",
        "SOXS",
    ):

        excd = "AMS"

    else:

        # 기본 NASDAQ
        excd = "NAS"

    log_to_file(
        f"🔎 [US ASK ENTER] "
        f"ticker={ticker} "
        f"EXCD={excd}"
    )

    # =========================================================
    # 2. API URL
    # =========================================================

    url = (
        f"{CONFIG['URL_BASE']}"
        "/uapi/overseas-price/v1/quotations/"
        "inquire-asking-price"
    )

    tr_id = "HHDFS00000300"
    # tr_id = "HHDFS76200100"

    # =========================================================
    # 3. Header
    # =========================================================

    try:

        headers = build_headers(tr_id)

    except Exception as e:

        log_to_file(
            f"❌ [US ASK] Header 생성 실패 "
            f"{ticker}: {repr(e)}"
        )

        return 0.0

    # =========================================================
    # 4. Query Parameters
    # =========================================================

    params = {
        "AUTH": "",
        "EXCD": excd,
        "SYMB": ticker,
    }

    log_to_file(
        f"📡 [US ASK REQUEST] "
        f"ticker={ticker} "
        f"TR_ID={tr_id} "
        f"EXCD={excd} "
        f"SYMB={ticker}"
    )

    # =========================================================
    # 5. 숫자 변환 함수
    # =========================================================

    def _to_float(value):

        try:

            if value is None:
                return 0.0

            value = str(value).strip()

            if not value:
                return 0.0

            # 콤마 제거
            value = value.replace(",", "")

            return float(value)

        except Exception:

            return 0.0

    # =========================================================
    # 6. 최대 재시도
    # =========================================================

    max_retries = 3

    for attempt in range(
        1,
        max_retries + 1
    ):

        try:

            log_to_file(
                f"📡 [US ASK API] "
                f"{ticker} "
                f"시도={attempt}/{max_retries}"
            )

            # =================================================
            # 7. API 호출
            # =================================================

            response_obj = kis_request(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=5
            )

            # =================================================
            # 8. HTTP 상태 확인
            # =================================================

            status_code = getattr(
                response_obj,
                "status_code",
                None
            )

            log_to_file(
                f"📡 [US ASK HTTP] "
                f"{ticker} "
                f"HTTP={status_code}"
            )

            # -------------------------------------------------
            # HTTP 오류
            # -------------------------------------------------

            if (
                status_code is not None
                and status_code != 200
            ):

                log_to_file(
                    f"⚠️ [US ASK HTTP ERROR] "
                    f"{ticker} "
                    f"HTTP={status_code}"
                )

                if attempt < max_retries:

                    time.sleep(
                        0.3 * attempt
                    )

                    continue

                return 0.0

            # =================================================
            # 9. JSON 변환
            # =================================================

            try:

                res = response_obj.json()

            except Exception as e:

                log_to_file(
                    f"❌ [US ASK JSON ERROR] "
                    f"{ticker}: {repr(e)}"
                )

                if attempt < max_retries:

                    time.sleep(
                        0.3 * attempt
                    )

                    continue

                return 0.0

            # =================================================
            # 10. API 응답 로그
            # =================================================

            log_to_file(
                f"📥 [US ASK RESPONSE] "
                f"{ticker}\n"
                f"{res}"
            )

            # =================================================
            # 11. KIS API 성공 여부
            # =================================================

            rt_cd = str(
                res.get(
                    "rt_cd",
                    ""
                )
            ).strip()

            if rt_cd != "0":

                msg_cd = res.get(
                    "msg_cd",
                    ""
                )

                msg1 = res.get(
                    "msg1",
                    ""
                )

                log_to_file(
                    f"🚨 [US ASK API FAIL] "
                    f"{ticker}\n"
                    f"• rt_cd={rt_cd}\n"
                    f"• msg_cd={msg_cd}\n"
                    f"• msg1={msg1}\n"
                    f"• EXCD={excd}"
                )

                # -------------------------------------------------
                # 거래소 오류 가능성
                #
                # SOXL/SOXS AMS가 실패하면
                # NAS 재조회도 한 번 허용
                # -------------------------------------------------

                if (
                    ticker in (
                        "SOXL",
                        "SOXS",
                    )
                    and excd == "AMS"
                    and attempt == 1
                ):

                    log_to_file(
                        f"🔄 [US ASK FALLBACK] "
                        f"{ticker} "
                        f"AMS 실패 → NAS 재조회"
                    )

                    excd = "NAS"

                    params["EXCD"] = excd

                    continue

                if attempt < max_retries:

                    time.sleep(
                        0.3 * attempt
                    )

                    continue

                return 0.0

            # =================================================
            # 12. output 확인
            # =================================================

            output1 = res.get(
                "output1"
            )

            output2 = res.get(
                "output2"
            )

            # -------------------------------------------------
            # KIS 응답에 따라 output1 / output2가
            # 다르게 오는 경우 대응
            # -------------------------------------------------

            candidates = []

            if isinstance(
                output1,
                dict
            ):

                candidates.append(
                    output1
                )

            if isinstance(
                output2,
                dict
            ):

                candidates.append(
                    output2
                )

            if not candidates:

                log_to_file(
                    f"⚠️ [US ASK EMPTY OUTPUT] "
                    f"{ticker}\n"
                    f"• output1={output1}\n"
                    f"• output2={output2}"
                )

                if attempt < max_retries:

                    time.sleep(
                        0.3 * attempt
                    )

                    continue

                return 0.0

            # =================================================
            # 13. Ask 가격 추출
            # =================================================

            ask_price = 0.0
            ask_source = None

            # -------------------------------------------------
            # 우선순위
            #
            # askp1 → askp2 → askp3
            # -------------------------------------------------

            ask_keys = (
                "askp1",
                "askp2",
                "askp3",
            )

            for output in candidates:

                for key in ask_keys:

                    value = _to_float(
                        output.get(
                            key,
                            0
                        )
                    )

                    if value > 0:

                        ask_price = value

                        ask_source = key

                        break

                if ask_price > 0:
                    break

            # =================================================
            # 14. Ask 가격 없음
            # =================================================

            if ask_price <= 0:

                log_to_file(
                    f"⚠️ [US ASK NO PRICE] "
                    f"{ticker}\n"
                    f"• output1={output1}\n"
                    f"• output2={output2}"
                )

                if attempt < max_retries:

                    time.sleep(
                        0.3 * attempt
                    )

                    continue

                return 0.0

            # =================================================
            # 15. 비정상 가격 방어
            # =================================================

            if ask_price < 0.01:

                log_to_file(
                    f"⚠️ [US ASK INVALID] "
                    f"{ticker} "
                    f"ask={ask_price}"
                )

                return 0.0

            # -------------------------------------------------
            # 너무 큰 값 방어
            #
            # ETF 기준 현실적으로 수천 달러 이상이면
            # 잘못된 응답 가능성이 있으므로 차단
            # -------------------------------------------------

            if ask_price > 10000:

                log_to_file(
                    f"⚠️ [US ASK ABNORMAL] "
                    f"{ticker} "
                    f"비정상 가격={ask_price}"
                )

                return 0.0

            # =================================================
            # 16. 성공 로그
            # =================================================

            log_to_file(
                f"✅ [US ASK SUCCESS] "
                f"{ticker} "
                f"ASK1=${ask_price:.2f} "
                f"source={ask_source} "
                f"EXCD={excd} "
                f"attempt={attempt}/{max_retries}"
            )

            return float(
                ask_price
            )

        # =====================================================
        # 17. API 호출 예외
        # =====================================================

        except Exception as e:

            log_to_file(
                f"❌ [US ASK EXCEPTION] "
                f"{ticker} "
                f"attempt={attempt}/{max_retries}\n"
                f"예외={repr(e)}"
            )

            if attempt < max_retries:

                time.sleep(
                    0.3 * attempt
                )

                continue

            # =================================================
            # 18. 최종 실패
            # =================================================

            log_to_file(
                f"❌ [US ASK FINAL FAIL] "
                f"{ticker} "
                f"→ {max_retries}회 조회 실패"
            )

            return 0.0

    # =========================================================
    # 19. 안전장치
    # =========================================================

    log_to_file(
        f"❌ [US ASK] "
        f"{ticker} "
        f"가격 조회 최종 실패"
    )

    return 0.0

# ==============================================================================

def _safe_float(v, default=0.0):
    """None/빈 문자열/콤마 포함 문자열 등을 안전하게 float으로 변환"""
    if v is None:
        return default

    try:
        s = str(v).replace(",", "").strip()
        if not s:
            return default
        return float(s)
    except (ValueError, TypeError):
        return default

# ==============================================================================
def _safe_int(v, default=0):
    """수량 등의 값을 안전하게 int로 변환"""
    try:
        return int(_safe_float(v, default))
    except (ValueError, TypeError):
        return default

# ==============================================================================

def account_balance(
    mode=None,
    force=False,
    buy_ticker=None,
    buy_price=None,
):
    """
    국내(KOR) / 미국(USA) 계좌 조회.

    기본 반환:
        KOR -> (total_eval, buyable_cash, holdings)
        USA -> (total_eval, buyable_cash, holdings)

    ALL / INTEGRATED ->
        (
            k_tot,
            k_buyable_cash,
            k_hold,
            u_tot,
            u_buyable_cash,
            u_hold
        )

    ============================================================
    핵심 원칙
    ============================================================

    1. buy_ticker 없음
       -> 계좌/보유종목 조회
       -> buyable_cash = 0
       -> 종목별 매수가능금액 조회 안 함

    2. buy_ticker 있음
       -> 실제 해당 종목의 매수가능금액 조회
       -> 반환값 cash = 실제 매수가능금액

    3. 중요
       -> 종목별 매수가능금액은 일반 BALANCE_CACHE에 저장하지 않음
       -> 특정 종목의 매수가능금액이 일반 잔고조회에 섞이는 문제 방지

    4. 실제 매수가능금액은 execute_buy()에서
       buy_ticker / buy_price를 넣어서 조회하는 것을 권장.
    """

    global BALANCE_CACHE


    # =========================================================
    # 0. mode 결정
    # =========================================================

    if not mode:
        mode = LIVE_CONFIG.get(
            "CURRENT_MODE",
            "KOR"
        )

    mode = str(
        mode
    ).upper().strip()

    # =========================================================
    # 1. 통합증거금 여부
    # =========================================================

    integrated_margin = bool(
        LIVE_CONFIG.get(
            "INTEGRATED_MARGIN",
            True
        )
    )

    # =========================================================
    # 2. 국내 + 해외 통합 조회
    # =========================================================

    if mode in (
        "ALL",
        "INTEGRATED"
    ):

        k_tot, k_cash, k_hold = account_balance(
            mode="KOR",
            force=force,
            buy_ticker=buy_ticker,
            buy_price=buy_price
        )

        u_tot, u_cash, u_hold = account_balance(
            mode="USA",
            force=force,
            buy_ticker=buy_ticker,
            buy_price=buy_price
        )

        return (
            k_tot,
            k_cash,
            k_hold,
            u_tot,
            u_cash,
            u_hold
        )

    # =========================================================
    # 3. mode 검사
    # =========================================================

    if mode not in (
        "KOR",
        "USA"
    ):

        log_to_file(
            f"⚠️ [BALANCE] "
            f"지원하지 않는 mode: {mode}"
        )

        return (
            0.0,
            0.0,
            {}
        )

    # =========================================================
    # 4. 캐시
    # =========================================================

    now = time.time()

    cache = BALANCE_CACHE.get(
        mode,
        {
            "timestamp": 0,
            "total_eval": 0.0,
            "cash": 0.0,
            "holdings": {},
        }
    )

    def _get_cached_tuple():

        return (
            cache.get(
                "total_eval",
                0.0
            ),

            cache.get(
                "cash",
                0.0
            ),

            cache.get(
                "holdings",
                {}
            )
        )

    # =========================================================
    # 5. 캐시 시간
    # =========================================================

    BALANCE_CACHE_SECONDS = 10.0
    BALANCE_FORCE_MIN_SECONDS = 3.0

    cache_age = (
        now
        - cache.get(
            "timestamp",
            0
        )
    )

    # =========================================================
    # ★ 중요
    #
    # buy_ticker가 없는 일반 계좌조회만 캐시 사용
    #
    # buy_ticker가 있는 경우에는
    # 해당 종목의 실제 매수가능금액을 조회해야 하므로
    # 일반 캐시를 사용하지 않음.
    # =========================================================

    has_buy_query = bool(
        buy_ticker
    )

    if not has_buy_query:

        if force:

            if cache_age < BALANCE_FORCE_MIN_SECONDS:
                return _get_cached_tuple()

        else:

            if cache_age < BALANCE_CACHE_SECONDS:
                return _get_cached_tuple()

    # =========================================================
    # 6. Access Token
    # =========================================================

    tok = get_access_token()

    if not tok:

        log_to_file(
            f"⚠️ [{mode}] "
            f"접근토큰을 확보하지 못했습니다."
        )

        return _get_cached_tuple()

    # =========================================================
    # 7. 모의투자 여부
    # =========================================================

    is_mock = (
        "openapivts"
        in CONFIG.get(
            "URL_BASE",
            ""
        )
    )

    # =========================================================
    # 8. API
    # =========================================================

    try:

        # =====================================================
        #
        #                       KOR
        #
        # =====================================================

        if mode == "KOR":

            # -------------------------------------------------
            # 8-1. 국내주식 잔고조회
            # -------------------------------------------------

            balance_url = (
                f"{CONFIG['URL_BASE']}"
                f"/uapi/domestic-stock/v1/trading/"
                f"inquire-balance"
            )

            balance_tr_id = (
                "VTTC8434R"
                if is_mock
                else "TTTC8434R"
            )

            balance_headers = build_headers(
                balance_tr_id
            )

            balance_params = {
                "CANO": CONFIG["CANO"],

                "ACNT_PRDT_CD":
                    CONFIG.get(
                        "ACNT_CD",
                        "01"
                    ),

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

            balance_response = kis_request(
                "GET",
                balance_url,
                headers=balance_headers,
                params=balance_params,
                timeout=10
            )

            balance_res = balance_response.json()

            if balance_res.get("rt_cd") != "0":

                log_to_file(
                    f"⚠️ [KOR] "
                    f"잔고조회 실패: "
                    f"{balance_res.get('msg_cd')} / "
                    f"{balance_res.get('msg1')}"
                )

                return _get_cached_tuple()

            # -------------------------------------------------
            # output2
            # -------------------------------------------------

            output2 = balance_res.get(
                "output2",
                {}
            )

            if isinstance(output2, list):

                out2 = (
                    output2[0]
                    if output2
                    else {}
                )

            elif isinstance(output2, dict):

                out2 = output2

            else:

                out2 = {}

            # -------------------------------------------------
            # 국내 총 평가금액
            # -------------------------------------------------

            total_eval = _safe_float(
                out2.get(
                    "tot_evlu_amt"
                )
            )

            # -------------------------------------------------
            # 국내 보유종목
            # -------------------------------------------------

            output1 = balance_res.get(
                "output1",
                []
            )

            if not isinstance(
                output1,
                list
            ):

                output1 = []

            holdings = {}

            for item in output1:

                if not isinstance(
                    item,
                    dict
                ):
                    continue

                qty = _safe_int(
                    item.get(
                        "hldg_qty"
                    )
                )

                if qty <= 0:
                    continue

                ticker = str(
                    item.get(
                        "pdno"
                    )
                    or ""
                ).strip()

                if not ticker:
                    continue

                avg_price = _safe_float(
                    item.get(
                        "pchs_avg_pric"
                    )
                    or item.get(
                        "pprc"
                    )
                )

                current_price = _safe_float(
                    item.get(
                        "prpr"
                    )
                )

                holdings[ticker] = {
                    "ticker": ticker,
                    "qty": qty,
                    "avg_price": avg_price,
                    "current_price": current_price,
                }

            # -------------------------------------------------
            # 8-2. 국내 실제 매수가능금액
            #
            # buy_ticker가 있을 때만 조회
            # -------------------------------------------------

            buyable_cash = 0.0
            buyable_qty = 0

            if buy_ticker:

                ps_url = (
                    f"{CONFIG['URL_BASE']}"
                    f"/uapi/domestic-stock/v1/trading/"
                    f"inquire-psbl-order"
                )

                ps_tr_id = (
                    "VTTC8908R"
                    if is_mock
                    else "TTTC8908R"
                )

                ps_headers = build_headers(
                    ps_tr_id
                )

                ps_params = {
                    "CANO": CONFIG["CANO"],

                    "ACNT_PRDT_CD":
                        CONFIG.get(
                            "ACNT_CD",
                            "01"
                        ),

                    "PDNO": str(
                        buy_ticker
                    ).strip(),

                    "ORD_UNPR": "0",

                    "ORD_DVSN": "01",

                    "CMA_EVLU_AMT_ICLD_YN": "Y",

                    "OVRS_ICLD_YN": (
                        "Y"
                        if integrated_margin
                        else "N"
                    ),
                }

                ps_response = kis_request(
                    "GET",
                    ps_url,
                    headers=ps_headers,
                    params=ps_params,
                    timeout=10
                )

                ps_res = ps_response.json()

                if ps_res.get("rt_cd") == "0":

                    ps_output = (
                        ps_res.get(
                            "output",
                            {}
                        )
                        or {}
                    )

                #victor#########################
                    log_to_file(
                        f"🔎 [*KOR 비교] "
                        f"잔고API tot_evlu_amt={total_eval:,.0f}원 / "
                        f"매수가능 nrcvb_buy_amt={buyable_cash:,.0f}원 / "
                        f"nrcvb_buy_qty={buyable_qty:,}주 / "
                        f"ticker={buy_ticker}"
                    )

                    log_to_file(
                        f"🔎 [KOR 매수가능 raw] {ps_output}"
                    )
                ##########################

                    if not isinstance(
                        ps_output,
                        dict
                    ):
                        ps_output = {}

                    buyable_cash = _safe_float(
                        ps_output.get(
                            "nrcvb_buy_amt"
                        )
                        or 0
                    )

                    buyable_qty = _safe_int(
                        ps_output.get(
                            "nrcvb_buy_qty"
                        )
                        or 0
                    )

                    if buyable_cash < 0:
                        buyable_cash = 0.0

                    if buyable_qty < 0:
                        buyable_qty = 0

                    log_to_file(
                        f"💰 [KOR] "
                        f"매수가능금액 조회: "
                        f"ticker={buy_ticker}, "
                        f"통합증거금="
                        f"{'Y' if integrated_margin else 'N'}, "
                        f"nrcvb_buy_amt="
                        f"{buyable_cash:,.0f}원, "
                        f"nrcvb_buy_qty="
                        f"{buyable_qty:,}주"
                    )

                else:

                    log_to_file(
                        f"⚠️ [KOR] "
                        f"매수가능조회 실패: "
                        f"{ps_res.get('msg_cd')} / "
                        f"{ps_res.get('msg1')}"
                    )

                    buyable_cash = 0.0
                    buyable_qty = 0

            else:

                # 일반 계좌조회에서는
                # 실제 매수가능금액을 의미하지 않음.

                buyable_cash = 0.0

                log_to_file(
                    f"ℹ️ [KOR] "
                    f"buy_ticker 미지정: "
                    f"계좌/보유종목만 조회 "
                    f"(실제 매수가능금액 조회 안 함)"
                )

            # -------------------------------------------------
            # KOR 로그
            # -------------------------------------------------

            log_to_file(
                f"📊 [KOR] 잔고 조회 완료: "
                f"total_eval={total_eval:,.0f}원, "
                f"buyable_cash="
                f"{buyable_cash:,.0f}원, "
                f"integrated_margin="
                f"{integrated_margin}, "
                f"holdings="
                f"{list(holdings.keys())}"
            )

            cash = buyable_cash

        # =====================================================
        #
        #                       USA
        #
        # =====================================================

        else:

            # -------------------------------------------------
            # 8-3. 해외주식 잔고조회
            # -------------------------------------------------

            balance_url = (
                f"{CONFIG['URL_BASE']}"
                f"/uapi/overseas-stock/v1/trading/"
                f"inquire-balance"
            )

            balance_tr_id = (
                "VTTS3012R"
                if is_mock
                else "TTTS3012R"
            )

            balance_headers = build_headers(
                balance_tr_id
            )

            balance_params = {
                "CANO": CONFIG["CANO"],

                "ACNT_PRDT_CD":
                    CONFIG.get(
                        "ACNT_CD",
                        "01"
                    ),

                "OVRS_EXCG_CD": "NASD",

                "TR_CRCY_CD": "USD",

                "CTX_AREA_FK200": "",

                "CTX_AREA_NK200": "",
            }

            balance_response = kis_request(
                "GET",
                balance_url,
                headers=balance_headers,
                params=balance_params,
                timeout=10
            )

            balance_res = balance_response.json()

            if balance_res.get("rt_cd") != "0":

                log_to_file(
                    f"⚠️ [USA] "
                    f"잔고조회 실패: "
                    f"{balance_res.get('msg_cd')} / "
                    f"{balance_res.get('msg1')}"
                )

                return _get_cached_tuple()

            # -------------------------------------------------
            # output2
            # -------------------------------------------------

            output2 = balance_res.get(
                "output2",
                {}
            )

            if isinstance(output2, list):

                out2 = (
                    output2[0]
                    if output2
                    else {}
                )

            elif isinstance(output2, dict):

                out2 = output2

            else:

                out2 = {}

            # -------------------------------------------------
            # 해외 총 평가금액
            # -------------------------------------------------

            total_eval = _safe_float(
                out2.get(
                    "frcr_evlu_amt_smtl"
                )
                or out2.get(
                    "tot_evlu_amt"
                )
                or out2.get(
                    "evlu_amt_smtl_amt"
                )
            )

            # -------------------------------------------------
            # 해외 보유종목
            # -------------------------------------------------

            output1 = balance_res.get(
                "output1",
                []
            )

            if not isinstance(
                output1,
                list
            ):

                output1 = []

            holdings = {}

            for item in output1:

                if not isinstance(
                    item,
                    dict
                ):
                    continue

                qty = _safe_int(
                    item.get(
                        "ovrs_cblc_qty"
                    )
                    or item.get(
                        "ovrs_ccls_qty"
                    )
                    or item.get(
                        "hldg_qty"
                    )
                )

                if qty <= 0:
                    continue

                ticker = str(
                    item.get(
                        "ovrs_pdno"
                    )
                    or item.get(
                        "pdno"
                    )
                    or ""
                ).strip().upper()

                if not ticker:
                    continue

                avg_price = _safe_float(
                    item.get(
                        "pchs_avg_pric"
                    )
                    or item.get(
                        "pprc"
                    )
                )

                current_price = _safe_float(
                    item.get(
                        "now_pric2"
                    )
                    or item.get(
                        "ovrs_now_pric1"
                    )
                )

                holdings[ticker] = {
                    "ticker": ticker,
                    "qty": qty,
                    "avg_price": avg_price,
                    "current_price": current_price,
                }

            # -------------------------------------------------
            # 8-4. 해외 실제 매수가능금액
            # -------------------------------------------------

            buyable_cash = 0.0
            buyable_qty = 0

            if buy_ticker:

                ps_url = (
                    f"{CONFIG['URL_BASE']}"
                    f"/uapi/overseas-stock/v1/trading/"
                    f"inquire-psamount"
                )

                ps_tr_id = (
                    "VTTS3007R"
                    if is_mock
                    else "TTTS3007R"
                )

                ps_headers = build_headers(
                    ps_tr_id
                )

                ps_params = {
                    "CANO": CONFIG["CANO"],

                    "ACNT_PRDT_CD":
                        CONFIG.get(
                            "ACNT_CD",
                            "01"
                        ),

                    "OVRS_EXCG_CD": "NASD",

                    "OVRS_ORD_UNPR": str(
                        buy_price
                        if buy_price is not None
                        else 0
                    ),

                    "ITEM_CD": str(
                        buy_ticker
                    ).strip().upper(),
                }

                ps_response = kis_request(
                    "GET",
                    ps_url,
                    headers=ps_headers,
                    params=ps_params,
                    timeout=10
                )

                ps_res = ps_response.json()

                if ps_res.get("rt_cd") == "0":

                    ps_output = (
                        ps_res.get(
                            "output",
                            {}
                        )
                        or {}
                    )

                    if not isinstance(
                        ps_output,
                        dict
                    ):
                        ps_output = {}

                    if integrated_margin:

                        buyable_cash = _safe_float(
                            ps_output.get(
                                "frcr_ord_psbl_amt1"
                            )
                            or 0
                        )

                        buyable_qty = _safe_int(
                            ps_output.get(
                                "ovrs_max_ord_psbl_qty"
                            )
                            or 0
                        )

                    else:

                        buyable_cash = _safe_float(
                            ps_output.get(
                                "ovrs_ord_psbl_amt"
                            )
                            or 0
                        )

                        buyable_qty = _safe_int(
                            ps_output.get(
                                "max_ord_psbl_qty"
                            )
                            or 0
                        )

                    if buyable_cash < 0:
                        buyable_cash = 0.0

                    if buyable_qty < 0:
                        buyable_qty = 0

                    log_to_file(
                        f"💵 [USA] "
                        f"매수가능금액 조회: "
                        f"ticker={buy_ticker}, "
                        f"price={buy_price}, "
                        f"통합증거금="
                        f"{integrated_margin}, "
                        f"buyable_cash="
                        f"${buyable_cash:,.2f}, "
                        f"buyable_qty="
                        f"{buyable_qty:,}"
                    )

                else:

                    log_to_file(
                        f"⚠️ [USA] "
                        f"매수가능금액조회 실패: "
                        f"{ps_res.get('msg_cd')} / "
                        f"{ps_res.get('msg1')}"
                    )

                    buyable_cash = 0.0
                    buyable_qty = 0

            else:

                buyable_cash = 0.0

                log_to_file(
                    f"ℹ️ [USA] "
                    f"buy_ticker 미지정: "
                    f"계좌/보유종목만 조회 "
                    f"(실제 매수가능금액 조회 안 함)"
                )

            # -------------------------------------------------
            # USA 로그
            # -------------------------------------------------

            log_to_file(
                f"📊 [USA] 잔고 조회 완료: "
                f"total_eval=${total_eval:,.2f}, "
                f"buyable_cash="
                f"${buyable_cash:,.2f}, "
                f"integrated_margin="
                f"{integrated_margin}, "
                f"holdings="
                f"{list(holdings.keys())}"
            )

            cash = buyable_cash

        # =========================================================
        # ★ 9. 캐시 저장
        #
        # 매우 중요:
        #
        # buy_ticker가 없는 일반 잔고조회만 캐시에 저장한다.
        #
        # buy_ticker가 있는 경우의 cash는 특정 종목 전용
        # 매수가능금액이므로 일반 캐시에 저장하면 안 된다.
        # =========================================================

        if not has_buy_query:

            BALANCE_CACHE[mode] = {
                "timestamp": time.time(),
                "total_eval": total_eval,

                # 일반 잔고조회에서는
                # 실제 매수가능금액을 의미하지 않으므로 0
                "cash": 0.0,

                "holdings": holdings,
            }

        # =========================================================
        # 10. 반환
        # =========================================================

        return (
            total_eval,
            cash,
            holdings
        )

    # =========================================================
    # 11. 예외
    # =========================================================

    except Exception as e:

        log_to_file(
            f"❌ [{mode}] "
            f"계좌 잔고 조회 예외: "
            f"{e}\n"
            f"{traceback.format_exc()}"
        )

        return _get_cached_tuple()

# ==============================================================================

def fetch_current_price(ticker, mode="KOR"):
    """
    국내/해외 현재가 조회.

    KOR:
        FHKST01010100
        stck_prpr 사용

    USA:
        HHDFS00000300
        last 사용

    중요:
        국내 종목(예: 114800)을 USA API로 보내지 않는다.
        국내 응답에서 last를 참조하지 않는다.
    """

    mode = str(mode).upper().strip()
    ticker_clean = str(ticker).upper().strip()

    # ==========================================================
    # 1. API Header
    # ==========================================================
    tr_id = (
        "FHKST01010100"
        if mode == "KOR"
        else "HHDFS00000300"
    )

    headers = build_headers(tr_id)

    if not headers:
        log_to_file(
            f"⚠️ [PRICE] API Header 생성 실패: "
            f"{ticker_clean} / mode={mode}"
        )
        return 0.0

    # ==========================================================
    # 2. 국내
    # ==========================================================
    if mode == "KOR":

        # 숫자 종목코드만 허용
        if not ticker_clean.isdigit():
            log_to_file(
                f"⚠️ [KOR_PRICE] 잘못된 국내 종목코드: "
                f"{ticker_clean}"
            )
            return 0.0

        url = (
            f"{CONFIG['URL_BASE']}"
            "/uapi/domestic-stock/v1/quotations/inquire-price"
        )

        params = {
            "FID_COND_MRKT_DIV_CODE": "J",
            "FID_INPUT_ISCD": ticker_clean,
        }

    # ==========================================================
    # 3. 해외
    # ==========================================================
    elif mode == "USA":

        # 방어: 국내 종목코드가 USA로 들어오면 차단
        if ticker_clean.isdigit():
            log_to_file(
                f"🛑 [USA_PRICE] 국내 종목코드가 "
                f"USA 모드로 전달됨 → 차단: {ticker_clean}"
            )
            return 0.0

        url = (
            f"{CONFIG['URL_BASE']}"
            "/uapi/overseas-price/v1/quotations/price"
        )

        # SOXL / SOXS → AMEX
        excd = (
            "AMS"
            if ticker_clean in ("SOXL", "SOXS")
            else "NAS"
        )

        params = {
            "AUTH": "",
            "EXCD": excd,
            "SYMB": ticker_clean,
        }

    else:

        log_to_file(
            f"⚠️ [PRICE] 지원하지 않는 mode: {mode}"
        )
        return 0.0

    # ==========================================================
    # 4. API 호출
    # ==========================================================
    try:

        response = kis_request(
            "GET",
            url,
            headers=headers,
            params=params,
            timeout=5
        )

        res = response.json()

    except Exception as e:

        log_to_all(
            COL_SUMM,
            f"❌ [PRICE] 현재가 API 오류 "
            f"({ticker_clean}/{mode}): {e}"
        )

        return 0.0

    # ==========================================================
    # 5. API 응답 확인
    # ==========================================================
    if res.get("rt_cd") != "0":

        log_to_all(
            COL_SUMM,
            f"⚠️ [PRICE] 현재가 조회 실패 "
            f"{ticker_clean}/{mode}: "
            f"{res.get('msg_cd')} / "
            f"{res.get('msg1')}"
        )

        return 0.0

    # ==========================================================
    # 6. output 반드시 여기서 생성
    # ==========================================================
    out = res.get("output") or {}

    if not isinstance(out, dict):

        log_to_file(
            f"⚠️ [PRICE] 잘못된 output 형식: "
            f"{ticker_clean}/{mode} "
            f"type={type(out).__name__}"
        )

        return 0.0

    # ==========================================================
    # 7. 국내 현재가
    # ==========================================================
    if mode == "KOR":

        raw_val = out.get("stck_prpr")

        log_to_file(
            f"🔎 [KOR_PRICE] "
            f"ticker={ticker_clean} "
            f"stck_prpr={raw_val} "
            f"rt_cd={res.get('rt_cd')} "
            f"msg={res.get('msg1')}"
        )

    # ==========================================================
    # 8. 해외 현재가
    # ==========================================================
    else:

        raw_val = out.get("last")

        log_to_file(
            f"🔎 [USA_PRICE] "
            f"ticker={ticker_clean} "
            f"EXCD={params.get('EXCD')} "
            f"last={raw_val} "
            f"rt_cd={res.get('rt_cd')} "
            f"msg={res.get('msg1')}"
        )

    # ==========================================================
    # 9. 숫자 변환
    # ==========================================================
    if raw_val is None:

        log_to_file(
            f"⚠️ [PRICE] 현재가 필드 없음: "
            f"{ticker_clean}/{mode} "
            f"output={out}"
        )

        return 0.0

    try:

        clean_val = (
            str(raw_val)
            .replace(",", "")
            .strip()
        )

        if not clean_val:
            return 0.0

        price = float(clean_val)

        if price <= 0:
            return 0.0

        return price

    except (ValueError, TypeError) as e:

        log_to_file(
            f"⚠️ [PRICE] 현재가 숫자변환 실패 "
            f"{ticker_clean}/{mode}: "
            f"raw={raw_val}, error={e}"
        )

        return 0.0

# ==============================================================================
# ==============================================================================

BUFFER_FILE = "usa_buffer.json"

# 1. 파일에서 기존 버퍼 불러오기 (재시작되어도 유지)
def load_usa_buffer():
    if os.path.exists(BUFFER_FILE):
        try:
            with open(BUFFER_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

# 2. 버퍼를 파일에 저장하기
def save_usa_buffer():
    try:
        with open(BUFFER_FILE, "w", encoding="utf-8") as f:
            json.dump(USA_PRICE_BUFFER, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log_to_file(f"⚠️ [USA_BUFFER] 저장 실패: {e}")

# 전역 변수 로드
USA_PRICE_BUFFER = load_usa_buffer()

# ==============================================================================

def check_market_trend_reversal(ticker: str, mode: str = "KOR") -> bool:
    """
    대장주/지수의 '완성된 직전 1분봉' 추세를 확인하여
    소프트스탑 매도 유예 여부 판정

    Return True  : 대장주/지수가 보유 방향에 유리하게 움직임 → 손절 유예
    Return False : 대장주/지수가 보유 방향에 불리하게 움직임 → 손절 매도

    ★ 중요
    df.iloc[-1]은 현재 진행 중인 1분봉일 수 있으므로 사용하지 않는다.
    반드시 완성된 직전 봉인 df.iloc[-2]를 사용한다.
    """

    try:
        # ---------------------------------------------------------
        # 대장주
        # ---------------------------------------------------------
        # 국장 : 삼성전자
        # 미장 : SOXL
        # ---------------------------------------------------------
        ref_ticker = "005930" if mode == "KOR" else "SOXL"

        df = fetch_market_dataframe(
            ref_ticker,
            mode=mode
        )

        if df is None or df.empty or len(df) < 2:
            log_to_file(
                f"⚠️ [TREND_CHECK] 데이터 부족 "
                f"| ticker={ref_ticker} "
                f"| len={0 if df is None else len(df)}"
            )
            return False

        # =========================================================
        # ★ 핵심 수정
        #
        # [-1] = 현재 진행 중인 봉일 가능성
        # [-2] = 완성된 직전 봉
        #
        # 손절 유예 판단에는 [-2] 사용
        # =========================================================

        if mode == "KOR":

            # 한국 API의 실제 컬럼
            close_col = "stck_prpr"

            # 국내 분봉 API에서는 stck_oprc가 존재할 수 있음
            open_col = "stck_oprc"

        else:

            # USA 버퍼에는 현재 close만 존재
            close_col = "stck_prpr"
            open_col = "stck_oprc"

        # ---------------------------------------------------------
        # 종가 컬럼 확인
        # ---------------------------------------------------------
        if close_col not in df.columns:
            # 혹시 일반 close 컬럼으로 들어오는 경우
            if "close" in df.columns:
                close_col = "close"
            else:
                log_to_file(
                    f"⚠️ [TREND_CHECK] 종가 컬럼 없음 "
                    f"| columns={list(df.columns)}"
                )
                return False

        # ---------------------------------------------------------
        # 완성된 직전 봉
        # ---------------------------------------------------------
        completed_idx = -2

        c_completed = pd.to_numeric(
            df[close_col],
            errors="coerce"
        ).iloc[completed_idx]

        # =========================================================
        # ★ 한국
        # 실제 OHLC가 있으면 완성봉의 시가/종가로 판단
        # =========================================================

        if mode == "KOR" and open_col in df.columns:

            o_completed = pd.to_numeric(
                df[open_col],
                errors="coerce"
            ).iloc[completed_idx]

            if pd.notna(c_completed) and pd.notna(o_completed):

                c_completed = float(c_completed)
                o_completed = float(o_completed)

                is_bullish = c_completed > o_completed
                is_bearish = c_completed < o_completed
                is_doji = c_completed == o_completed

            else:
                log_to_file(
                    "⚠️ [TREND_CHECK] 완성봉 OHLC 데이터 없음"
                )
                return False

        # =========================================================
        # ★ 미국
        #
        # USA_PRICE_BUFFER는 현재 종가만 저장하므로
        # 완성된 직전 봉의 종가와 그 이전 봉의 종가를 비교
        #
        # [-1] 현재 진행봉
        # [-2] 완성봉
        # [-3] 완성봉 직전
        # =========================================================

        else:

            if len(df) < 3:
                log_to_file(
                    f"⚠️ [TREND_CHECK] 미국 완성봉 비교 데이터 부족 "
                    f"| len={len(df)}"
                )
                return False

            completed_close = pd.to_numeric(
                df[close_col],
                errors="coerce"
            ).iloc[-2]

            previous_close = pd.to_numeric(
                df[close_col],
                errors="coerce"
            ).iloc[-3]

            if (
                pd.isna(completed_close)
                or pd.isna(previous_close)
            ):
                return False

            completed_close = float(completed_close)
            previous_close = float(previous_close)

            is_bullish = completed_close > previous_close
            is_bearish = completed_close < previous_close
            is_doji = completed_close == previous_close

        # =========================================================
        # 로그
        # =========================================================

        candle_direction = (
            "🟢 양봉"
            if is_bullish
            else "🔴 음봉"
            if is_bearish
            else "⚪ 보합"
        )

        current_close = pd.to_numeric(
            df[close_col],
            errors="coerce"
        ).iloc[-1]

        log_to_file(
            f"🔎 [TREND_CHECK] "
            f"{ref_ticker} "
            f"| 완성봉[-2]={float(c_completed):.2f} "
            f"| 현재봉[-1]={float(current_close):.2f} "
            f"| 방향={candle_direction}"
        )

        # =========================================================
        # 1. 레버리지 보유
        #
        # 대장주가 완성봉 기준 양봉이면 손절 유예
        # 음봉이면 즉시 손절
        # =========================================================

        if ticker in (KOR_LEV, USA_LEV):

            if is_bullish:

                log_to_file(
                    f"🟢 [TREND_CHECK] 레버리지 보유 "
                    f"→ 대장주 완성봉 양봉 "
                    f"→ 손절 유예"
                )

                return True

            else:

                log_to_file(
                    f"🔴 [TREND_CHECK] 레버리지 보유 "
                    f"→ 대장주 완성봉 "
                    f"{candle_direction} "
                    f"→ 손절"
                )

                return False

        # =========================================================
        # 2. 인버스 보유
        #
        # 대장주가 완성봉 기준 음봉이면 손절 유예
        # 양봉이면 즉시 손절
        # =========================================================

        elif ticker in (KOR_INV, USA_INV):

            if is_bearish:

                log_to_file(
                    f"🟢 [TREND_CHECK] 인버스 보유 "
                    f"→ 대장주 완성봉 음봉 "
                    f"→ 손절 유예"
                )

                return True

            else:

                log_to_file(
                    f"🔴 [TREND_CHECK] 인버스 보유 "
                    f"→ 대장주 완성봉 "
                    f"{candle_direction} "
                    f"→ 손절"
                )

                return False

    except Exception as e:

        log_to_file(
            f"⚠️ [TREND_CHECK] 추세 확인 실패: {e}"
        )

    # =========================================================
    # ★ 예외 발생 시 안전하게 손절
    # =========================================================

    return False

# ==============================================================================   

def fetch_market_dataframe(
    ticker,
    mode="USA",
    bars=120,
):
    """
    KOR / USA 시장 데이터 조회.

    USA:
        WebSocket 실제 체결
            ↓
        USA_PRICE_BUFFER
            ↓
        1분봉 반환

    fetch_current_price()
        → 현재가/주문용
        → 1분봉 생성에는 사용하지 않음
    """

    mode = str(
        mode or "KOR"
    ).strip().upper()

    ticker = str(
        ticker or ""
    ).upper().strip()

    # ==========================================================
    # USA
    # ==========================================================

    if mode == "USA":

        # ------------------------------------------------------
        # WebSocket은 main에서 이미 시작
        #
        # 혹시 종료됐으면 재시작
        # ------------------------------------------------------

        if (
            ticker in USA_WS_TICKERS
            and (
                USA_WS_THREAD is None
                or not USA_WS_THREAD.is_alive()
            )
        ):

            start_usa_websocket()

        # ------------------------------------------------------
        # 실제 체결 1분봉
        # ------------------------------------------------------

        df = get_usa_price_buffer(
            ticker,
            bars=bars,
        )

        if (
            df is not None
            and not df.empty
        ):

            last_row = df.iloc[-1]

            last_key = str(
                last_row.get(
                    "minute_key",
                    ""
                )
            )

            session = str(
                last_row.get(
                    "session",
                    "UNKNOWN"
                )
            )

            last_price = _usa_float(
                last_row.get(
                    "close",
                    0
                )
            )

            log_to_file(
                f"📡 [USA 1M DATA] "
                f"TICKER={ticker} "
                f"| SESSION={session} "
                f"| BARS={len(df)} "
                f"| LAST={last_key} "
                f"| PRICE={last_price:.4f} "
                f"| SOURCE=WEBSOCKET"
            )

            return df

        # ------------------------------------------------------
        # ★ 중요
        #
        # WebSocket 체결이 아직 없으면 빈 DataFrame
        #
        # fetch_current_price()로 가짜 봉 생성 금지
        # ------------------------------------------------------

        log_to_file(
            f"⏳ [USA 1M DATA] "
            f"TICKER={ticker} "
            f"| WebSocket 실제 체결 BUFFER 없음"
        )

        return pd.DataFrame()

    # ==========================================================
    # KOR
    # ==========================================================

    # ★ 여기에 기존 KOR fetch_market_dataframe()
    #    코드를 그대로 유지하세요.

    return pd.DataFrame()

# ==============================================================================

def get_buy_possible_qty(
    ticker,
    current_price,
    mode="KOR",
    reserve_cash=0
):
    """
    실제 주문 전 종목별 매수가능수량 조회.

    핵심 원칙
    ---------------------------------------------------------
    1. KIS가 반환하는 공식 매수가능수량을 기준으로 한다.
    2. KIS의 매수가능금액도 함께 확인한다.
    3. reserve_cash를 제외한 금액으로 살 수 있는 수량을 계산한다.
    4. KIS 공식 가능수량과 실제 가격 기준 가능수량 중
       작은 값을 최종 주문수량으로 사용한다.
    5. 국내주식은 해외주식/외화 포함 여부를 Y로 요청한다.
    6. 실제 주문 가능한 수량보다 많이 주문하지 않는다.

    KOR
    ---------------------------------------------------------
    TTTC8908R / VTTC8908R

    nrcvb_buy_qty
        미수없는 매수가능수량

    nrcvb_buy_amt
        미수없는 매수가능금액

    OVRS_ICLD_YN
        Y = 해외주식/외화 포함 요청

    USA
    ---------------------------------------------------------
    TTTS3007R / VTTS3007R

    통합증거금:
        ovrs_max_ord_psbl_qty
        frcr_ord_psbl_amt1

    일반계좌:
        max_ord_psbl_qty
        ovrs_ord_psbl_amt
    """

    # =========================================================
    # 0. 기본값 / 입력값 정리
    # =========================================================

    ticker = str(
        ticker or ""
    ).strip().upper()

    mode = str(
        mode or "KOR"
    ).strip().upper()

    try:
        current_price = float(
            current_price or 0
        )
    except (ValueError, TypeError):
        current_price = 0.0

    try:
        reserve_cash = float(
            reserve_cash or 0
        )
    except (ValueError, TypeError):
        reserve_cash = 0.0

    reserve_cash = max(
        0.0,
        reserve_cash
    )

    # =========================================================
    # 1. 기본값 검증
    # =========================================================

    if not ticker:

        log_to_file(
            "⚠️ [ORDER_QTY] ticker가 없습니다."
        )

        return 0

    if current_price <= 0:

        log_to_file(
            f"⚠️ [ORDER_QTY] {ticker} "
            f"현재가 오류: {current_price}"
        )

        return 0

    if mode not in (
        "KOR",
        "USA"
    ):

        log_to_file(
            f"⚠️ [ORDER_QTY] "
            f"지원하지 않는 mode={mode}"
        )

        return 0

    # =========================================================
    # 2. 국내주식
    # =========================================================

    if mode == "KOR":

        # -----------------------------------------------------
        # 실전 / 모의투자 TR_ID
        # -----------------------------------------------------

        tr_id = (
            "VTTC8908R"
            if "openapivts" in CONFIG.get(
                "URL_BASE",
                ""
            )
            else "TTTC8908R"
        )

        # -----------------------------------------------------
        # 국내주식 매수가능조회 API
        # -----------------------------------------------------

        url = (
            f"{CONFIG['URL_BASE']}"
            "/uapi/domestic-stock/v1/trading/"
            "inquire-psbl-order"
        )

        # -----------------------------------------------------
        # 국내주식 주문가능금액 조회
        #
        # 중요:
        #
        # OVRS_ICLD_YN = "Y"
        #
        # MTS의 '외화 포함'에 맞추기 위해
        # 해외주식/외화 포함을 요청한다.
        # -----------------------------------------------------

        params = {
            "CANO": CONFIG.get(
                "CANO"
            ),

            "ACNT_PRDT_CD": CONFIG.get(
                "ACNT_CD",
                "01"
            ),

            "PDNO": ticker,

            # 실제 매수 예정가격
            "ORD_UNPR": str(
                int(current_price)
            ),

            # 지정가
            "ORD_DVSN": "01",

            # CMA 평가금액은 포함하지 않음
            "CMA_EVLU_AMT_ICLD_YN": "N",

            # ★ 핵심
            # 해외주식/외화 포함
            "OVRS_ICLD_YN": "Y",
        }

        # =====================================================
        # 3. API Header
        # =====================================================

        headers = build_headers(
            tr_id
        )

        if not headers:

            log_to_file(
                f"⚠️ [ORDER_QTY][KOR] "
                f"{ticker} "
                "API Header 생성 실패"
            )

            return 0

        # =====================================================
        # 4. KIS API 호출
        # =====================================================

        try:

            response = kis_request(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=5
            )

            res = response.json()

        except Exception as e:

            log_to_file(
                f"❌ [ORDER_QTY][KOR] "
                f"{ticker} "
                f"API 호출 예외: {e}"
            )

            return 0

        # =====================================================
        # 5. API 결과 확인
        # =====================================================

        if res.get("rt_cd") != "0":

            log_to_all(
                COL_SUMM,
                f"⚠️ [ORDER_QTY][KOR] "
                f"{ticker} "
                f"매수가능조회 실패\n"
                f"• msg_cd={res.get('msg_cd')}\n"
                f"• msg={res.get('msg1')}\n"
                f"• OVRS_ICLD_YN=Y"
            )

            return 0

        # =====================================================
        # 6. Output
        # =====================================================

        out = res.get(
            "output",
            {}
        ) or {}

        if not isinstance(
            out,
            dict
        ):

            log_to_file(
                f"⚠️ [ORDER_QTY][KOR] "
                f"{ticker} "
                "API output 형식 오류"
            )

            return 0

        # =====================================================
        # 7. KIS 공식 매수가능수량
        # =====================================================

        try:

            kis_qty = int(
                float(
                    out.get(
                        "nrcvb_buy_qty",
                        0
                    ) or 0
                )
            )

        except (
            ValueError,
            TypeError
        ):

            kis_qty = 0

        # =====================================================
        # 8. KIS 공식 매수가능금액
        # =====================================================

        try:

            kis_amt = float(
                out.get(
                    "nrcvb_buy_amt",
                    0
                ) or 0
            )

        except (
            ValueError,
            TypeError
        ):

            kis_amt = 0.0

        # =====================================================
        # 9. 원본 응답 로그
        #
        # 실제로 외화 포함 금액이 반영되는지 확인하기 위해
        # API가 반환한 값을 기록한다.
        # =====================================================

        log_to_file(
            f"🔎 [ORDER_QTY][KOR][RAW] "
            f"{ticker} | "
            f"OVRS_ICLD_YN=Y | "
            f"nrcvb_buy_qty="
            f"{out.get('nrcvb_buy_qty')} | "
            f"nrcvb_buy_amt="
            f"{out.get('nrcvb_buy_amt')}"
        )

        # =====================================================
        # 10. 예약금 제외
        # =====================================================

        usable_amt = max(
            0.0,
            kis_amt - reserve_cash
        )

        # =====================================================
        # 11. 예약금 제외 후 매수가능수량
        # =====================================================

        if usable_amt > 0:

            reserve_based_qty = int(
                usable_amt //
                current_price
            )

        else:

            reserve_based_qty = 0

        # =====================================================
        # 12. 최종 주문수량
        # =====================================================

        final_qty = min(
            kis_qty,
            reserve_based_qty
        )

        final_qty = max(
            0,
            int(final_qty)
        )

        # =====================================================
        # 13. 예상 주문금액
        # =====================================================

        order_amount = (
            final_qty *
            current_price
        )

        # =====================================================
        # 14. 국내 최종 로그
        # =====================================================

        log_to_file(
            f"📊 [ORDER_QTY][KOR] "
            f"{ticker} | "
            f"price={current_price:,.0f}원 | "
            f"외화포함=Y | "
            f"KIS수량={kis_qty}주 | "
            f"KIS금액={kis_amt:,.0f}원 | "
            f"reserve={reserve_cash:,.0f}원 | "
            f"사용가능={usable_amt:,.0f}원 | "
            f"예비금반영수량={reserve_based_qty}주 | "
            f"최종={final_qty}주 | "
            f"주문금액={order_amount:,.0f}원"
        )

        # =====================================================
        # 15. 예약금 때문에 매수가 불가능한 경우
        # =====================================================

        if (
            kis_qty > 0
            and reserve_based_qty <= 0
        ):

            log_to_file(
                f"🛡️ [ORDER_QTY][KOR] "
                f"{ticker} | "
                f"예비금 "
                f"{reserve_cash:,.0f}원 "
                f"확보 후 매수 불가"
            )

        return final_qty

    # =========================================================
    # 16. 미국주식
    # =========================================================

    tr_id = (
        "VTTS3007R"
        if "openapivts" in CONFIG.get(
            "URL_BASE",
            ""
        )
        else "TTTS3007R"
    )

    # ---------------------------------------------------------
    # 해외주식 매수가능조회 API
    # ---------------------------------------------------------

    url = (
        f"{CONFIG['URL_BASE']}"
        "/uapi/overseas-stock/v1/trading/"
        "inquire-psamount"
    )

    # ---------------------------------------------------------
    # 거래소
    # ---------------------------------------------------------

    exchange = (
        "AMEX"
        if ticker in (
            "SOXL",
            "SOXS"
        )
        else "NASD"
    )

    params = {
        "CANO": CONFIG.get(
            "CANO"
        ),

        "ACNT_PRDT_CD": CONFIG.get(
            "ACNT_CD",
            "01"
        ),

        "OVRS_EXCG_CD": exchange,

        "OVRS_ORD_UNPR": (
            f"{current_price:.4f}"
        ),

        "ITEM_CD": ticker,
    }

    # =========================================================
    # 17. API Header
    # =========================================================

    headers = build_headers(
        tr_id
    )

    if not headers:

        log_to_file(
            f"⚠️ [ORDER_QTY][USA] "
            f"{ticker} "
            "API Header 생성 실패"
        )

        return 0

    # =========================================================
    # 18. API 호출
    # =========================================================

    try:

        response = kis_request(
            "GET",
            url,
            headers=headers,
            params=params,
            timeout=5
        )

        res = response.json()

    except Exception as e:

        log_to_file(
            f"❌ [ORDER_QTY][USA] "
            f"{ticker} "
            f"API 호출 예외: {e}"
        )

        return 0

    # =========================================================
    # 19. API 결과 확인
    # =========================================================

    if res.get("rt_cd") != "0":

        log_to_all(
            COL_SUMM,
            f"⚠️ [ORDER_QTY][USA] "
            f"{ticker} "
            f"매수가능조회 실패: "
            f"{res.get('msg_cd')} / "
            f"{res.get('msg1')}"
        )

        return 0

    # =========================================================
    # 20. Output
    # =========================================================

    out = res.get(
        "output",
        {}
    ) or {}

    if not isinstance(
        out,
        dict
    ):

        log_to_file(
            f"⚠️ [ORDER_QTY][USA] "
            f"{ticker} "
            "API output 형식 오류"
        )

        return 0

    # =========================================================
    # 21. 통합증거금 여부
    # =========================================================

    integrated_margin = bool(
        LIVE_CONFIG.get(
            "INTEGRATED_MARGIN",
            True
        )
    )

    # =========================================================
    # 22. 통합증거금
    # =========================================================

    if integrated_margin:

        try:

            kis_qty = int(
                float(
                    out.get(
                        "ovrs_max_ord_psbl_qty",
                        0
                    ) or 0
                )
            )

        except (
            ValueError,
            TypeError
        ):

            kis_qty = 0

        try:

            kis_amt = float(
                out.get(
                    "frcr_ord_psbl_amt1",
                    0
                ) or 0
            )

        except (
            ValueError,
            TypeError
        ):

            kis_amt = 0.0

        qty_field = (
            "ovrs_max_ord_psbl_qty"
        )

        amt_field = (
            "frcr_ord_psbl_amt1"
        )

    # =========================================================
    # 23. 일반 해외주식 계좌
    # =========================================================

    else:

        try:

            kis_qty = int(
                float(
                    out.get(
                        "max_ord_psbl_qty",
                        0
                    ) or 0
                )
            )

        except (
            ValueError,
            TypeError
        ):

            kis_qty = 0

        try:

            kis_amt = float(
                out.get(
                    "ovrs_ord_psbl_amt",
                    0
                ) or 0
            )

        except (
            ValueError,
            TypeError
        ):

            kis_amt = 0.0

        qty_field = (
            "max_ord_psbl_qty"
        )

        amt_field = (
            "ovrs_ord_psbl_amt"
        )

    # =========================================================
    # 24. 미국 예약금
    # =========================================================

    try:

        reserve_usd = float(
            LIVE_CONFIG.get(
                "RESERVE_CASH_USD",
                0
            ) or 0
        )

    except (
        ValueError,
        TypeError
    ):

        reserve_usd = 0.0

    if reserve_cash > 0:

        reserve_usd = reserve_cash

    reserve_usd = max(
        0.0,
        reserve_usd
    )

    # =========================================================
    # 25. 예약금 제외 후 사용가능금액
    # =========================================================

    usable_amt = max(
        0.0,
        kis_amt - reserve_usd
    )

    # =========================================================
    # 26. 예약금 제외 후 수량
    # =========================================================

    if usable_amt > 0:

        reserve_based_qty = int(
            usable_amt //
            current_price
        )

    else:

        reserve_based_qty = 0

    # =========================================================
    # 27. 최종 주문 가능수량
    # =========================================================

    final_qty = min(
        kis_qty,
        reserve_based_qty
    )

    final_qty = max(
        0,
        int(final_qty)
    )

    # =========================================================
    # 28. 예상 주문금액
    # =========================================================

    order_amount = (
        final_qty *
        current_price
    )

    # =========================================================
    # 29. 미국 로그
    # =========================================================

    log_to_file(
        f"📊 [ORDER_QTY][USA] "
        f"{ticker} | "
        f"exchange={exchange} | "
        f"price=${current_price:.4f} | "
        f"margin="
        f"{'INTEGRATED' if integrated_margin else 'NORMAL'} | "
        f"{qty_field}={kis_qty}주 | "
        f"{amt_field}=${kis_amt:,.2f} | "
        f"reserve=${reserve_usd:,.2f} | "
        f"사용가능=${usable_amt:,.2f} | "
        f"예비금반영수량={reserve_based_qty}주 | "
        f"최종={final_qty}주 | "
        f"주문금액=${order_amount:,.2f}"
    )

    # =========================================================
    # 30. 최종 반환
    # =========================================================

    return final_qty

# ==============================================================================  

def get_buy_qty_with_retry(
    ticker,
    price,
    mode,
    reserve_cash,
    retries=2,
    gap=0.7
):
    """
    매수가능수량 조회.

    목적:
        주문 직후 KIS 반영 지연으로
        일시적으로 0이 나오는 경우에만 재조회.

    API 호출 최소화를 위해 retries 기본 2회.
    """

    try:
        retries = max(
            1,
            int(retries)
        )
    except (ValueError, TypeError):
        retries = 2

    for attempt in range(
        1,
        retries + 1
    ):

        qty = get_buy_possible_qty(
            ticker,
            price,
            mode=mode,
            reserve_cash=reserve_cash
        )

        qty = int(
            qty or 0
        )

        if qty > 0:

            return qty

        if attempt < retries:

            time.sleep(
                gap
            )

    return 0

# ==============================================================================
def execute_buy(
    target_symbol,
    mode=None,
    reserve_cash=None,
    is_manual=False
):
    """
    스위칭 매매용 최대 매수 함수.

    핵심
    ---------------------------------------------------------
    1. reserve_cash는 execute_buy에서 한 번 결정.
    2. get_buy_possible_qty()가 현재 KIS 가능수량을 계산.
    3. 이전 매수수량을 다시 차감하지 않는다.
    4. 주문 성공 후 KIS 반영을 기다린 뒤 필요하면 재조회.
    5. 불필요한 account_balance() 호출을 하지 않는다.
    """

    global BALANCE_REFRESH_REQUESTED

    # =========================================================
    # 1. MODE
    # =========================================================

    if mode is None:

        mode = LIVE_CONFIG.get(
            "CURRENT_MODE",
            CURRENT_MODE
        )

    mode = str(
        mode
    ).upper().strip()

    if mode not in (
        "KOR",
        "USA"
    ):

        mode = (
            CURRENT_MODE
            if CURRENT_MODE in (
                "KOR",
                "USA"
            )
            else "KOR"
        )

    # =========================================================
    # 2. RESERVE CASH
    # =========================================================

    if reserve_cash is None:

        if mode == "USA":

            reserve_cash = LIVE_CONFIG.get(
                "RESERVE_CASH_USD",
                0
            )

        else:

            reserve_cash = LIVE_CONFIG.get(
                "RESERVE_CASH",
                0
            )

    try:

        reserve_cash = float(
            reserve_cash or 0
        )

    except (ValueError, TypeError):

        reserve_cash = 0.0

    reserve_cash = max(
        0.0,
        reserve_cash
    )

    target_symbol = str(
        target_symbol
    ).strip().upper()

    if not target_symbol:

        return False

    bought_any = False

    MAX_ATTEMPTS = 5

    # =========================================================
    # 3. 최대 5회
    # =========================================================

    for attempt in range(
        1,
        MAX_ATTEMPTS + 1
    ):

        # =====================================================
        # 현재가
        # =====================================================

        try:

            price = float(
                fetch_current_price(
                    target_symbol,
                    mode=mode
                )
                or 0
            )

        except Exception as e:

            log_to_file(
                f"❌ [BUY] {target_symbol} "
                f"현재가 조회 예외: {e}"
            )

            price = 0.0

        if price <= 0:

            log_to_all(
                COL_SUMM,
                f"❌ [BUY] {target_symbol} "
                "현재가 조회 실패 "
                f"({attempt}차)"
            )

            break

        # =====================================================
        # KIS 매수가능수량
        # =====================================================

        calculated_qty = get_buy_qty_with_retry(
            target_symbol,
            price,
            mode=mode,
            reserve_cash=reserve_cash,
            retries=2,
            gap=0.7
        )

        calculated_qty = int(
            calculated_qty or 0
        )

        # =====================================================
        # 매수 불가
        # =====================================================

        if calculated_qty <= 0:

            if not bought_any:

                log_to_all(
                    COL_DECI,
                    f"⚠️ [BUY] "
                    f"{target_symbol} "
                    f"매수 가능수량=0 "
                    f"→ 매수 중단 "
                    f"(reserve="
                    f"{reserve_cash:,.0f})"
                )

            else:

                log_to_all(
                    COL_DECI,
                    f"ℹ️ [BUY] "
                    f"{target_symbol} "
                    "추가 매수 가능수량=0 "
                    f"→ {attempt - 1}차까지 완료"
                )

            break

        # =====================================================
        # ★ 중요
        #
        # accumulated_bought_qty를 빼지 않는다.
        #
        # get_buy_possible_qty()가 매번 현재 KIS 상태를
        # 다시 조회하기 때문이다.
        # =====================================================

        buy_qty = calculated_qty

        log_to_all(
            COL_DECI,
            f"📈 [BUY {attempt}/{MAX_ATTEMPTS}] "
            f"{target_symbol} "
            f"{buy_qty}주 매수 실행 "
            f"| price={price:,.2f} "
            f"| reserve={reserve_cash:,.0f}"
        )

        # =====================================================
        # USA 주문가격
        # =====================================================

        order_price = (
            price
            if mode == "USA"
            else None
        )

        # =====================================================
        # 주문
        # =====================================================

        order_ok = execute_order(
            target_symbol,
            "BUY",
            buy_qty,
            order_price=order_price,
            is_manual=is_manual
        )

        # =====================================================
        # 주문 성공
        # =====================================================

        if order_ok:

            bought_any = True

            BALANCE_REFRESH_REQUESTED = True

            log_to_file(
                f"✅ [BUY] "
                f"{target_symbol} "
                f"{buy_qty}주 주문 성공 "
                f"({attempt}/{MAX_ATTEMPTS})"
            )

            # -------------------------------------------------
            # 다음 조회에서 KIS가 주문 반영하도록 대기
            # -------------------------------------------------

            if attempt < MAX_ATTEMPTS:

                time.sleep(
                    1.5
                )

                continue

            break

        # =====================================================
        # 주문 실패
        # =====================================================

        else:

            log_to_all(
                COL_DECI,
                f"❌ [BUY {attempt}차] "
                f"{target_symbol} "
                "매수 주문 실패 "
                "→ 추가 매수 중단"
            )

            break

    return bool(
        bought_any
    )


# ==============================================================================
# ==============================================================================
# ==============================================================================
# ==============================================================================
# 5. 퀀트 분석 및 매매 결정 엔진
# - 가격 지표만 보고 빠르게 대응하는 로직
# 국장 - 0.1% 오르면 bullish
# 미장 - 0.2% 오르면 bullish
#
# * 코드의 구조적 특징 및 한계점
#
# 장점 (극단적 빠른 속도)
# - 복잡한 이평선이나 보조지표 계산이 없어 지연(Lagging)이 발생하지 않으며, 가격 변화에 즉각적으로 반응합니다.
#
# 주의점 (횡보장 핑퐁 및 수수료 위험)
# - 직전 1개 봉(iloc[-1]과 iloc[-2])만 비교하므로, 주가가 0.1% 위아래로 흔들리는 횡보장에서는 BULLISH - BEARISH - NEUTRAL 신호가 연속으로 터지며 잦은 매매로 인한 수수료/슬리피지 누적 손실이 발생하기 쉽습니다.
# - 최소한의 노이즈를 필터링하기 위해서는 min_pct 비율을 적절히 조절하거나, 연속 2~3개 봉의 방향성을 체크하는 최소한의 상위 조건이 추가될 때 안정성이 높아집니다.
# ==============================================================================

# =============================================================================
# 🛠️ [보조 함수] 추세선 지지 및 지지선 이탈 판정 함수
# =============================================================================
def check_trendline_and_break(df: pd.DataFrame, price_col: str) -> str:
    """
    최근 N개 봉의 저점/고점 흐름을 분석하여 추세선 지지 여부를 판정합니다.
    - ABOVE_TREND: 저점이 상승 중이거나 지지선 위에 있음 (매수 적합)
    - BREAK_BELOW: 최근 지지선(저점)을 하향 이탈함 (스위칭/매도 적합)
    - NEUTRAL: 특이 추세 없음
    """
    try:
        closes = pd.to_numeric(df[price_col], errors="coerce").dropna()
        if len(closes) < 10:
            return "UNKNOWN"

        c_now = float(closes.iloc[-1])
        
        # 최근 10봉 기준 이전 5봉 저점과 최근 5봉 저점 비교
        prev_low = float(closes.iloc[-10:-5].min())
        recent_low = float(closes.iloc[-5:-1].min())

        # 1. 지지선 하향 이탈 체크 (최근 저점보다 현재가가 빠진 경우)
        if c_now < prev_low:
            return "BREAK_BELOW"

        # 2. 상승 추세선 유지 체크 (저점이 점점 높아지는 형태)
        if recent_low >= prev_low:
            return "ABOVE_TREND"

        return "NEUTRAL"
    except Exception:
        return "UNKNOWN"


# =============================================================================
# 🧠 [메인 엔진] 마스터 퀀트 엔진 (1분 변동률 + 추세선 패턴 필터)
# =============================================================================f

def detect_market_type(df: pd.DataFrame, price_col: str) -> str:
    """[장세 자동 감지 헬퍼 함수]
    최근 데이터의 변동폭과 이평선 간격을 계산하여 SIDEWAYS(보합) / TREND(추세) 판별
    """
    closes = pd.to_numeric(df[price_col], errors="coerce").dropna()
    if len(closes) < 10:
        return "SIDEWAYS"  # 데이터 부족 시 안전하게 보합장 적용

    c_now = float(closes.iloc[-1])

    # 1. 최근 10봉(최대 10분) 간 최고가-최저가 변동폭 비율(%)
    recent_10 = closes.tail(10)
    price_range_pct = ((recent_10.max() - recent_10.min()) / c_now) * 100.0

    # 2. MA5와 MA20 이동평균선 이격도(%)
    ma5 = closes.tail(5).mean()
    ma20 = closes.tail(20).mean() if len(closes) >= 20 else ma5
    ma_gap_pct = abs((ma5 - ma20) / ma20) * 100.0

    # 변동폭이 0.3% 미만이거나 이평선이 바짝 붙어있으면 보합장(SIDEWAYS)으로 진단
    if price_range_pct < 0.30 or ma_gap_pct < 0.10:
        return "SIDEWAYS"
    else:
        return "TREND"




# ==============================================================================
# 6. 
# ==============================================================================
def wait_until_sold(ticker, mode, timeout=5.0, interval=0.4):
    """
    해당 종목 보유수량이 0이 될 때까지 잔고를 폴링.
    성공(True) / 타임아웃(False) 반환.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, _, holdings = account_balance(mode=mode, force=True, buy_ticker=ticker)
        qty = float(holdings.get(ticker, {}).get("qty", 0) or 0)
        if qty <= 0:
            return True
        time.sleep(interval)
    return False

# ==============================================================================
def close_all_positions_at_market_close():
    """
    [장마감 강제 청산] 보유 중인 모든 레버리지/인버스(LEV/INV) 포지션만 전량 매도
    체결 및 잔고 반영 시차를 고려하여 최대 5회 재시도합니다.
    (OBSERVATION_MODE 가동 시 가상 청산 처리)
    """
    global BALANCE_REFRESH_REQUESTED

    # 🛑 [/stop 명령 감지 안전장치] 엔진이 정지 상태이면 청산 프로세스 진입 금지
    with STATE_LOCK:
        if not IS_ENGINE_RUNNING:
            log_to_file("🛑 [MARKET_CLOSE_CANCEL] 엔진이 중지 상태(/stop)이므로 장마감 강제 청산을 취소합니다.")
            return False

    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    # 💡 [핵심 추가] 관망 모드(OBSERVATION_MODE)일 경우 실제 주문/잔고 확인 없이 가상 청산 완료 처리
    if LIVE_CONFIG.get("OBSERVATION_MODE", False):
        log_to_all(
            COL_SUMM, 
            f"👁️ [OBSERVATION_MODE] 관망 모드 가동 중 — 장마감 강제 청산({mode})을 가상 완료 처리합니다."
        )
        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
        LIVE_CONFIG["KOR_TREND_DIRECTION"] = "NEUTRAL"
        return True

    target_lev = str(USA_LEV if mode == "USA" else KOR_LEV).strip().upper()
    target_inv = str(USA_INV if mode == "USA" else KOR_INV).strip().upper()

    log_to_all(COL_SUMM, f"🚨 [MARKET_CLOSE] 장마감 강제 청산 프로세스 개시 ({mode})")

    max_attempts = 5
    for attempt in range(1, max_attempts + 1):
        # 1. 실시간 계좌 잔고 조회 (강제 갱신)
        _, _, holdings = account_balance(mode=mode, force=True)

        norm_holdings = {
            str(k).strip().upper(): v 
            for k, v in (holdings or {}).items()
        }

        lev_info = norm_holdings.get(target_lev, {})
        inv_info = norm_holdings.get(target_inv, {})

        lev_qty = float(lev_info.get("qty", 0) or 0)
        inv_qty = float(inv_info.get("qty", 0) or 0)

        if mode == "KOR":
            lev_qty = int(lev_qty)
            inv_qty = int(inv_qty)

        # 2. 모든 포지션 청산 확인 시 즉시 종료
        if lev_qty <= 0 and inv_qty <= 0:
            log_to_all(COL_SUMM, f"✅ [MARKET_CLOSE] 모든 포지션 청산 완료! (잔고: 0주)")
            LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
            return True

        log_to_file(
            f"⏳ [MARKET_CLOSE {attempt}/{max_attempts}차] 보유 잔고 청산 시도... "
            f"(LEV: {lev_qty}주, INV: {inv_qty}주)"
        )

        # 3. 레버리지 전량 매도
        if lev_qty > 0:
            order_price = (
                float(lev_info.get("current_price", 0) or 0) 
                if mode == "USA" else None
            )
            execute_order(target_lev, "SELL", lev_qty, order_price=order_price)

        # 4. 인버스 전량 매도
        if inv_qty > 0:
            order_price = (
                float(inv_info.get("current_price", 0) or 0) 
                if mode == "USA" else None
            )
            execute_order(target_inv, "SELL", inv_qty, order_price=order_price)

        # 5. 주문 체결 및 증권사 잔고 반영 대기 (충분히 3초 대기)
        BALANCE_REFRESH_REQUESTED = True
        time.sleep(3.0)

    log_to_all(
        COL_SUMM, 
        f"❌ [MARKET_CLOSE_FAIL] 장마감 청산 실패! (5회 시도 초과) 잔고를 수동 확인하세요."
    )
    return False

# ==============================================================================

def is_market_opening_guard(mode=None):
    """
    장초반 5분 매매 가드.

    KOR:
        09:00 ~ 09:05
        → 실제 매매 금지

    USA:
        22:30 ~ 22:35
        → 실제 매매 금지

    WAIT:
        가드 없음

    반환:
        True  = 장초반 5분이므로 매매 금지
        False = 정상 매매
    """

    try:
        if mode is None:
            mode = LIVE_CONFIG.get(
                "CURRENT_MODE",
                CURRENT_MODE
            )

        mode = str(mode).upper().strip()

        now = datetime.now()
        # =====================================================
        # KOR 장초반
        # 09:00:00 ~ 09:04:59
        # =====================================================
        if mode == "KOR":
            if (
                now.hour == 9
                # and now.minute < 5
                and now.minute < 2
            ):
                return True

        # =====================================================
        # USA 장초반
        # 한국시간 22:30 ~ 22:34:59
        #
        # ※ 서머타임 기준
        # =====================================================
        elif mode == "USA":
            if (
                now.hour == 22
                and now.minute >= 30
                and now.minute < 35
            ):
                return True

        return False

    except Exception as e:

        log_to_file(
            f"⚠️ [OPENING_GUARD] "
            f"판단 오류: {e}"
        )

        # 오류 발생 시 매매를 막지 않고
        # 기존 시스템이 정상 동작하도록 한다.
        return False

# ==============================================================================

# 전역 변수 구역에 당일 알림 발송 플래그 추가
KOR_NOTIFY_DONE = False
USA_NOTIFY_DONE = False

def check_pre_market_time():
    """장 시작 전 알림 전송 체크 함수 (평일 전용)"""
    global KOR_NOTIFY_DONE, USA_NOTIFY_DONE

    # 한국 시각(KST) 기준 체크
    now_kst = datetime.now(zoneinfo.ZoneInfo("Asia/Seoul"))
    kst_time = now_kst.strftime("%H%M")

    # 자정에 발송 플래그 리셋
    if kst_time == "0000":
        KOR_NOTIFY_DONE = False
        USA_NOTIFY_DONE = False

    # 1. 국장 개장 10분 전 알림 (평일 08:50 ~ 08:59)
    if now_kst.weekday() < 5:  # 0(월)~4(금)일 때만 작동
        if "0850" <= kst_time < "0900" and not KOR_NOTIFY_DONE:
            log_to_all(
                COL_SUMM,
                "🔔 [장 시작 알림] 10분 후 한국 증시(KOR)가 개장합니다."
                " 시스템이 자동 매매를 준비합니다.",
            )
            KOR_NOTIFY_DONE = True

    # 2. 미장 정규장 개장 알림 (뉴욕 현지 평일 시각 기준)
    now_ny = datetime.now(zoneinfo.ZoneInfo("America/New_York"))
    ny_time = now_ny.strftime("%H%M")

    if now_ny.weekday() < 5:  # 뉴욕 현지 평일 기준
        # 💡 [수정] 프리마켓 제외하고 정규장(09:30) 개장 15분 전 (09:15 ~ 09:29)으로 변경
        if "0915" <= ny_time < "0930" and not USA_NOTIFY_DONE:
            log_to_all(
                COL_SUMM,
                f"🔔 [장 시작 알림] 15분 후 미국 정규장(USA)이 개장합니다."
                f" (현지시각 {now_ny.strftime('%H:%M')})",
            )
            USA_NOTIFY_DONE = True

# ==============================================================================

def update_hybrid_market_mode():
    """
    ============================================================
    [MARKET MODE 결정 및 동기화 - FINAL]
    ============================================================

    CURRENT_MODE_SETTING
    ------------------------------------------------------------
    사용자가 선택한 시장 모드

        AUTO → 시간에 따라 KOR / USA / WAIT
        KOR  → 한국시장 강제
        USA  → 미국시장 강제
        WAIT → 거래 중지

    CURRENT_MODE
    ------------------------------------------------------------
    실제 현재 동작 시장

        KOR
        USA
        WAIT

    ★ 핵심
    ------------------------------------------------------------
    CURRENT_MODE_SETTING과 CURRENT_MODE를 분리한다.

    AUTO:
        CURRENT_MODE_SETTING = AUTO
        CURRENT_MODE = KOR / USA / WAIT

    KOR:
        CURRENT_MODE_SETTING = KOR
        CURRENT_MODE = KOR

    USA:
        CURRENT_MODE_SETTING = USA
        CURRENT_MODE = USA

    WAIT:
        CURRENT_MODE_SETTING = WAIT
        CURRENT_MODE = WAIT

    MARKET_TYPE
    ------------------------------------------------------------
    AUTO / TREND / SIDEWAYS
    → 시장 선택과 관계없음
    ============================================================
    """

    global CURRENT_MODE
    global CURRENT_LEV
    global CURRENT_INV

    try:

        # ========================================================
        # 1. 사용자 설정 모드
        # ========================================================
        #
        # ★ 이제 CURRENT_MODE를 읽지 않는다.
        #
        # CURRENT_MODE는 아래에서 KOR/USA로 변경되기 때문이다.
        # ========================================================

        current_mode_setting = LIVE_CONFIG.get(
            "CURRENT_MODE_SETTING",
            LIVE_CONFIG.get(
                "CURRENT_MODE",
                "AUTO"
            )
        )

        current_mode_setting = str(
            current_mode_setting or "AUTO"
        ).upper().strip()

        if current_mode_setting not in (
            "AUTO",
            "KOR",
            "USA",
            "WAIT"
        ):

            current_mode_setting = "AUTO"

        # ========================================================
        # 2. MARKET_TYPE
        # ========================================================

        market_type = LIVE_CONFIG.get(
            "MARKET_TYPE",
            "AUTO"
        )

        market_type = str(
            market_type or "AUTO"
        ).upper().strip()

        if market_type not in (
            "AUTO",
            "TREND",
            "SIDEWAYS"
        ):

            market_type = "AUTO"

        # ========================================================
        # 3. KST
        # ========================================================

        try:

            from zoneinfo import ZoneInfo

            now_kst = datetime.now(
                ZoneInfo("Asia/Seoul")
            )

        except Exception:

            now_kst = datetime.now()

        kst_hm = (
            now_kst.hour * 100
            + now_kst.minute
        )

        # ========================================================
        # 4. NY
        # ========================================================

        try:

            now_ny = datetime.now(
                ZoneInfo("America/New_York")
            )

            ny_text = now_ny.strftime("%H%M")

        except Exception:

            ny_text = "N/A"

        # ========================================================
        # 5. TARGET_MODE
        # ========================================================

        # --------------------------------------------------------
        # 강제 KOR
        # --------------------------------------------------------

        if current_mode_setting == "KOR":

            target_mode = "KOR"

        # --------------------------------------------------------
        # 강제 USA
        # --------------------------------------------------------

        elif current_mode_setting == "USA":

            target_mode = "USA"

        # --------------------------------------------------------
        # 강제 WAIT
        # --------------------------------------------------------

        elif current_mode_setting == "WAIT":

            target_mode = "WAIT"

        # --------------------------------------------------------
        # AUTO
        # --------------------------------------------------------

        else:

            if 900 <= kst_hm < 1530:

                target_mode = "KOR"

            elif (
                kst_hm >= 1700
                or kst_hm < 500
            ):

                target_mode = "USA"

            else:

                target_mode = "WAIT"

        # ========================================================
        # 6. 기존 실제 모드
        # ========================================================

        old_live_mode = str(
            LIVE_CONFIG.get(
                "CURRENT_MODE",
                ""
            ) or ""
        ).upper().strip()

        old_global_mode = str(
            CURRENT_MODE or ""
        ).upper().strip()

        # ========================================================
        # 7. MODE CHECK
        # ========================================================

        # log_to_all(
        #     COL_SUMM,
        log_to_file(
            f"🕐 [MODE_CHECK] "
            f"SETTING={current_mode_setting} "
            f"| MarketType={market_type} "
            f"| KST={kst_hm:04d} "
            f"| NY={ny_text} "
            f"| CURRENT={old_live_mode} "
            f"| TARGET={target_mode}"
        )

        # ========================================================
        # 8. 상태 동기화
        # ========================================================

        with STATE_LOCK:

            # ★ 사용자 선택값 보존
            LIVE_CONFIG[
                "CURRENT_MODE_SETTING"
            ] = current_mode_setting

            # ★ 실제 동작 모드
            LIVE_CONFIG[
                "CURRENT_MODE"
            ] = target_mode

            CURRENT_MODE = target_mode

            # ----------------------------------------------------
            # 종목 동기화
            # ----------------------------------------------------

            if target_mode == "USA":

                LIVE_CONFIG[
                    "CURRENT_LEV"
                ] = "SOXL"

                LIVE_CONFIG[
                    "CURRENT_INV"
                ] = "SOXS"

                CURRENT_LEV = "SOXL"
                CURRENT_INV = "SOXS"

            elif target_mode == "KOR":

                LIVE_CONFIG[
                    "CURRENT_LEV"
                ] = "069500"

                LIVE_CONFIG[
                    "CURRENT_INV"
                ] = "114800"

                CURRENT_LEV = "069500"
                CURRENT_INV = "114800"

            else:

                LIVE_CONFIG[
                    "CURRENT_LEV"
                ] = None

                LIVE_CONFIG[
                    "CURRENT_INV"
                ] = None

                CURRENT_LEV = None
                CURRENT_INV = None

        # ========================================================
        # 9. 변경 로그
        # ========================================================

        if old_live_mode != target_mode:

            log_to_all(
                COL_SUMM,
                f"🔄 [MODE] "
                f"{old_live_mode} → {target_mode} "
                f"| SETTING={current_mode_setting} "
                f"| KST={kst_hm:04d} "
                f"| MarketType={market_type}"
            )

        else:

            # log_to_all(
            #     COL_SUMM,
            log_to_file(
                f"🔒 [MODE_KEEP] "
                f"{target_mode} 유지 "
                f"| SETTING={current_mode_setting} "
                f"| MarketType={market_type}"
            )

        # ========================================================
        # 10. 최종 확인
        # ========================================================

        # log_to_all(
        #     COL_SUMM,
        log_to_file(
            f"🔄 [MODE_SYNC] "
            f"SETTING={LIVE_CONFIG.get('CURRENT_MODE_SETTING')} "
            f"| LIVE_MODE={LIVE_CONFIG.get('CURRENT_MODE')} "
            f"| GLOBAL_MODE={CURRENT_MODE} "
            f"| LEV={LIVE_CONFIG.get('CURRENT_LEV')} "
            f"| INV={LIVE_CONFIG.get('CURRENT_INV')} "
            f"| MarketType={market_type}"
        )

        return target_mode

    except Exception as e:

        log_to_all(
            COL_SUMM,
            f"⚠️ [MODE] "
            f"시장 모드 결정 오류 "
            f"| {e}"
        )

        try:

            with STATE_LOCK:

                LIVE_CONFIG[
                    "CURRENT_MODE"
                ] = "WAIT"

                CURRENT_MODE = "WAIT"

                LIVE_CONFIG[
                    "CURRENT_LEV"
                ] = None

                LIVE_CONFIG[
                    "CURRENT_INV"
                ] = None

        except Exception:

            pass

        return "WAIT"


def get_observation_mode():
    """
    관망 모드의 단일 원본값을 반환한다.

    TRUE / 1 / YES / ON / Y
        → True

    FALSE / 0 / NO / OFF / N / ""
        → False

    값이 없거나 이상한 값
        → False
    """

    raw = LIVE_CONFIG.get(
        "OBSERVATION_MODE",
        False
    )

    if isinstance(raw, str):

        value = raw.strip().upper()

        if value in (
            "TRUE",
            "1",
            "YES",
            "ON",
            "Y"
        ):
            return True

        if value in (
            "FALSE",
            "0",
            "NO",
            "OFF",
            "N",
            ""
        ):
            return False

        return False

    return bool(raw)

# ==============================================================================
def verify_order_filled(
    ticker,
    side,
    expected_qty,
    mode,
    timeout_sec=None,
    poll_interval=None
):
    """
    ============================================================
    [실제 체결 확인 엔진]
    ============================================================

    execute_order()의 True는
        "주문 접수 성공"
    을 의미한다.

    이 함수는 실제 계좌 잔고를 반복 조회하여
    주문이 실제로 체결되었는지를 확인한다.

    ------------------------------------------------------------
    BUY
        실제 보유수량 >= expected_qty
        → 체결 확인

    SELL
        실제 보유수량 <= 0
        → 전량 매도 체결 확인

    ------------------------------------------------------------
    부분체결
        BUY  → 실제 보유수량이 일부라도 증가하면
                부분체결 상태로 로그 기록

        SELL → 보유수량이 감소했지만 0이 아니면
                부분체결 상태로 로그 기록

    ------------------------------------------------------------
    timeout
        실제 체결을 확인하지 못하면 False

    ============================================================
    """

    ticker = str(
        ticker or ""
    ).strip().upper()

    side = str(
        side or ""
    ).strip().upper()

    mode = str(
        mode or ""
    ).strip().upper()

    try:
        expected_qty = float(
            expected_qty or 0
        )
    except Exception:
        expected_qty = 0.0

    if expected_qty <= 0:

        log_to_file(
            f"❌ [FILL_VERIFY] "
            f"잘못된 expected_qty={expected_qty} "
            f"| ticker={ticker} "
            f"| side={side}"
        )

        return False

    if mode not in (
        "KOR",
        "USA"
    ):

        log_to_file(
            f"❌ [FILL_VERIFY] "
            f"잘못된 mode={mode} "
            f"| ticker={ticker}"
        )

        return False

    # =========================================================
    # 설정값
    # =========================================================

    if timeout_sec is None:

        try:
            timeout_sec = float(
                LIVE_CONFIG.get(
                    "ORDER_FILL_TIMEOUT_SEC",
                    8.0
                )
            )

        except Exception:

            timeout_sec = 8.0

    if poll_interval is None:

        try:
            poll_interval = float(
                LIVE_CONFIG.get(
                    "ORDER_FILL_POLL_SEC",
                    0.7
                )
            )

        except Exception:

            poll_interval = 0.7

    timeout_sec = max(
        1.0,
        min(timeout_sec, 30.0)
    )

    poll_interval = max(
        0.3,
        min(poll_interval, 3.0)
    )

    # =========================================================
    # 주문 전 보유수량 확인
    # =========================================================

    before_qty = 0.0

    try:

        _, _, before_holdings = account_balance(
            mode=mode,
            force=True
        )

        if not isinstance(
            before_holdings,
            dict
        ):
            before_holdings = {}

        normalized = {}

        for key, value in before_holdings.items():

            try:

                normalized[
                    str(key).strip().upper()
                ] = value

            except Exception:

                continue

        info = normalized.get(
            ticker,
            {}
        )

        if isinstance(
            info,
            dict
        ):

            before_qty = float(
                info.get(
                    "qty",
                    0
                )
                or 0
            )

    except Exception as e:

        log_to_file(
            f"⚠️ [FILL_VERIFY] "
            f"주문 전 잔고 확인 실패 "
            f"| {ticker} "
            f"| {e}"
        )

    log_to_file(
        f"🔎 [FILL_VERIFY_START] "
        f"{ticker} {side} "
        f"| expected={expected_qty:g} "
        f"| before={before_qty:g} "
        f"| timeout={timeout_sec:.1f}s"
    )

    # =========================================================
    # 목표 수량 계산
    # =========================================================

    if side == "BUY":

        target_qty = (
            before_qty
            + expected_qty
        )

    elif side == "SELL":

        target_qty = max(
            0.0,
            before_qty - expected_qty
        )

    else:

        log_to_file(
            f"❌ [FILL_VERIFY] "
            f"지원하지 않는 side={side}"
        )

        return False

    # =========================================================
    # 반복 확인
    # =========================================================

    start_ts = time.time()

    last_qty = before_qty

    while (
        time.time() - start_ts
        < timeout_sec
    ):

        try:

            _, _, holdings = account_balance(
                mode=mode,
                force=True
            )

            if not isinstance(
                holdings,
                dict
            ):
                holdings = {}

            normalized = {}

            for key, value in holdings.items():

                try:

                    normalized[
                        str(key).strip().upper()
                    ] = value

                except Exception:

                    continue

            info = normalized.get(
                ticker,
                {}
            )

            if not isinstance(
                info,
                dict
            ):
                info = {}

            current_qty = float(
                info.get(
                    "qty",
                    0
                )
                or 0
            )

            last_qty = current_qty

            # =================================================
            # BUY
            # =================================================

            if side == "BUY":

                if current_qty >= target_qty:

                    log_to_all(
                        COL_DECI,
                        f"✅ [FILL_CONFIRMED] "
                        f"{ticker} BUY 실제 체결 확인 "
                        f"| before={before_qty:g} "
                        f"| after={current_qty:g} "
                        f"| target={target_qty:g}"
                    )

                    return True

                # 부분 체결
                if current_qty > before_qty:

                    log_to_file(
                        f"⏳ [FILL_PARTIAL] "
                        f"{ticker} BUY "
                        f"| before={before_qty:g} "
                        f"| current={current_qty:g} "
                        f"| target={target_qty:g}"
                    )

            # =================================================
            # SELL
            # =================================================

            elif side == "SELL":

                # 전량 매도 확인
                if current_qty <= 0:

                    log_to_all(
                        COL_DECI,
                        f"✅ [FILL_CONFIRMED] "
                        f"{ticker} SELL 실제 체결 확인 "
                        f"| before={before_qty:g} "
                        f"| after={current_qty:g}"
                    )

                    return True

                # 주문 수량만큼 감소했는지
                if current_qty <= target_qty:

                    log_to_all(
                        COL_DECI,
                        f"⚠️ [FILL_PARTIAL] "
                        f"{ticker} SELL "
                        f"부분 체결 확인 "
                        f"| before={before_qty:g} "
                        f"| after={current_qty:g} "
                        f"| target={target_qty:g}"
                    )

                    # SWITCH 안전화를 위해
                    # 전량 매도가 아닌 경우 성공으로 취급하지 않는다.

            time.sleep(
                poll_interval
            )

        except Exception as e:

            log_to_file(
                f"⚠️ [FILL_VERIFY_POLL_ERROR] "
                f"{ticker} {side} "
                f"| {e}"
            )

            time.sleep(
                poll_interval
            )

    # =========================================================
    # timeout
    # =========================================================

    elapsed = (
        time.time()
        - start_ts
    )

    log_to_all(
        COL_DECI,
        f"❌ [FILL_VERIFY_TIMEOUT] "
        f"{ticker} {side} "
        f"| 기대수량={expected_qty:g} "
        f"| 마지막수량={last_qty:g} "
        f"| 경과={elapsed:.1f}s "
        f"→ 실제 체결 확인 실패"
    )

    return False

# ==============================================================================


def execute_decision(signal):
    """
    ============================================================
    [통합 스위칭 매매 실행 엔진 - SAFE VERSION]
    ============================================================

    BULLISH
        → LEV

    BEARISH
        → INV

    NEUTRAL
        → 현재 포지션 유지

    ============================================================
    [핵심 안전장치]
    ============================================================

    1. 양방향 동시보유 차단
    2. 기존 포지션 실제 체결 확인 후 반대편 진입
    3. 주문 접수 성공 ≠ 실제 체결
    4. BUY/SELL 모두 실제 계좌 잔고 확인
    5. SWITCH 중 새 신호 무시
    6. OBSERVATION_MODE 완전 분리
    7. OPENING_CONFIRM 분리
    8. 실제 체결 전 HOLDING_DIRECTION 변경 금지

    ============================================================
    """

    global STOP_LOSS_IN_PROGRESS
    global STOP_LOSS_COOLDOWN_UNTIL

    # =========================================================
    # 내부 bool
    # =========================================================

    def _safe_bool(
        value,
        default=False
    ):

        if isinstance(
            value,
            bool
        ):
            return value

        if value is None:
            return default

        if isinstance(
            value,
            (int, float)
        ):
            return bool(value)

        text = str(
            value
        ).strip().upper()

        if text in (
            "TRUE",
            "1",
            "YES",
            "Y",
            "ON"
        ):
            return True

        if text in (
            "FALSE",
            "0",
            "NO",
            "N",
            "OFF",
            "",
            "NONE",
            "NULL"
        ):
            return False

        return default

    # =========================================================
    # 결과
    # =========================================================

    def _result(
        success,
        executed,
        observation=False
    ):

        return {
            "success": bool(success),
            "executed": bool(executed),
            "observation": bool(observation),
            "signal": signal,
        }

    # =========================================================
    # 신호 정규화
    # =========================================================

    signal = str(
        signal or "NEUTRAL"
    ).upper().strip()

    if signal not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        signal = "NEUTRAL"

    # =========================================================
    # 시장 모드
    # =========================================================

    mode = LIVE_CONFIG.get(
        "CURRENT_MODE",
        CURRENT_MODE
    )

    mode = str(
        mode or ""
    ).upper().strip()

    if mode not in (
        "KOR",
        "USA"
    ):

        log_to_all(
            COL_DECI,
            f"⏸️ [DECISION] "
            f"잘못된 mode={mode} "
            f"| signal={signal}"
        )

        return _result(
            True,
            False
        )

    # =========================================================
    # 대상 종목
    # =========================================================

    target_lev = (
        USA_LEV
        if mode == "USA"
        else KOR_LEV
    )

    target_inv = (
        USA_INV
        if mode == "USA"
        else KOR_INV
    )

    target_lev = str(
        target_lev
    ).strip().upper()

    target_inv = str(
        target_inv
    ).strip().upper()

    # =========================================================
    # OBSERVATION
    # =========================================================

    observation_mode = _safe_bool(
        OBSERVATION_MODE,
        default=True
    )

    log_to_all(
        COL_DECI,
        f"👀 [OBSERVATION_CHECK] "
        f"GLOBAL={OBSERVATION_MODE} "
        f"| EFFECTIVE={observation_mode}"
    )

    # =========================================================
    # STOP LOSS
    # =========================================================

    if (
        not observation_mode
        and signal in (
            "BULLISH",
            "BEARISH"
        )
    ):

        if STOP_LOSS_IN_PROGRESS:

            log_to_all(
                COL_DECI,
                f"🛑 [DECISION] "
                f"손절 진행 중 "
                f"→ {signal} 무시"
            )

            return _result(
                False,
                False
            )

        now_ts = time.time()

        if now_ts < STOP_LOSS_COOLDOWN_UNTIL:

            remaining = max(
                0,
                STOP_LOSS_COOLDOWN_UNTIL
                - now_ts
            )

            log_to_all(
                COL_DECI,
                f"🛑 [DECISION] "
                f"손절 쿨다운 "
                f"→ {signal} 무시 "
                f"| {remaining:.1f}s"
            )

            return _result(
                False,
                False
            )

    # =========================================================
    # 계좌 조회
    # =========================================================

    try:

        _, cash, holdings = account_balance(
            mode=mode,
            force=True
        )

    except Exception as e:

        log_to_all(
            COL_DECI,
            f"❌ [DECISION] "
            f"계좌 조회 실패 "
            f"| mode={mode} "
            f"| {e}"
        )

        if observation_mode:

            return _result(
                True,
                False,
                True
            )

        return _result(
            False,
            False
        )

    if not isinstance(
        holdings,
        dict
    ):

        holdings = {}

    # =========================================================
    # holdings 정규화
    # =========================================================

    normalized_holdings = {}

    for key, value in holdings.items():

        try:

            normalized_holdings[
                str(key).strip().upper()
            ] = value

        except Exception:

            continue

    # =========================================================
    # 수량
    # =========================================================

    def _get_qty(ticker):

        try:

            info = normalized_holdings.get(
                ticker,
                {}
            )

            if not isinstance(
                info,
                dict
            ):
                return 0.0

            return float(
                info.get(
                    "qty",
                    0
                )
                or 0
            )

        except Exception:

            return 0.0

    lev_qty = _get_qty(
        target_lev
    )

    inv_qty = _get_qty(
        target_inv
    )

    # =========================================================
    # 상태 로그
    # =========================================================

    log_to_all(
        COL_DECI,
        f"📊 [DECISION] "
        f"signal={signal} "
        f"| mode={mode} "
        f"| OBSERVATION={observation_mode} "
        f"| LEV={target_lev}:{lev_qty:g} "
        f"| INV={target_inv}:{inv_qty:g}"
    )

    # =========================================================
    # ★ 양방향 동시보유 차단
    # =========================================================

    if (
        lev_qty > 0
        and inv_qty > 0
    ):

        log_to_all(
            COL_DECI,
            f"🚨 [DUAL_POSITION_BLOCK] "
            f"양방향 동시보유 감지\n"
            f"• LEV={target_lev}:{lev_qty:g}\n"
            f"• INV={target_inv}:{inv_qty:g}\n"
            f"• signal={signal}\n"
            f"→ 자동 스위칭 중단\n"
            f"→ 추가 매수 금지"
        )

        # -----------------------------------------------------
        # 관망모드
        # -----------------------------------------------------

        if observation_mode:

            return _result(
                True,
                False,
                True
            )

        # -----------------------------------------------------
        # 실전에서는 어느 쪽도 자동 추가매수하지 않는다.
        # 비정상 상태를 먼저 해결해야 한다.
        # -----------------------------------------------------

        return _result(
            False,
            False
        )

    # =========================================================
    # NEUTRAL
    # =========================================================

    if signal == "NEUTRAL":

        if observation_mode:

            log_to_all(
                COL_DECI,
                f"👁️ [OBSERVATION] "
                f"NEUTRAL "
                f"→ 현재 포지션 유지 "
                f"| LEV={lev_qty:g} "
                f"| INV={inv_qty:g}"
            )

            return _result(
                True,
                False,
                True
            )

        log_to_all(
            COL_DECI,
            f"➡️ [DECISION] "
            f"NEUTRAL "
            f"→ 현재 포지션 유지"
        )

        return _result(
            True,
            False
        )

    # =========================================================
    # OBSERVATION MODE
    # =========================================================

    if observation_mode:

        if signal == "BULLISH":

            if lev_qty > 0:

                action = (
                    f"{target_lev} "
                    f"{lev_qty:g}주 보유 → 유지"
                )

            elif inv_qty > 0:

                action = (
                    f"{target_inv} "
                    f"{inv_qty:g}주 보유 "
                    f"→ 매도 후 "
                    f"{target_lev} 매수 예정"
                )

            else:

                action = (
                    f"{target_lev} "
                    f"신규 매수 예정"
                )

        else:

            if inv_qty > 0:

                action = (
                    f"{target_inv} "
                    f"{inv_qty:g}주 보유 → 유지"
                )

            elif lev_qty > 0:

                action = (
                    f"{target_lev} "
                    f"{lev_qty:g}주 보유 "
                    f"→ 매도 후 "
                    f"{target_inv} 매수 예정"
                )

            else:

                action = (
                    f"{target_inv} "
                    f"신규 매수 예정"
                )

        log_to_all(
            COL_DECI,
            f"👁️ [OBSERVATION] "
            f"signal={signal} "
            f"| mode={mode} "
            f"| LEV={target_lev}:{lev_qty:g} "
            f"| INV={target_inv}:{inv_qty:g} "
            f"| 예정={action} "
            f"| 실제 주문 없음"
        )

        log_to_all(
            COL_DECI,
            f"👁️ [OBSERVATION_COMPLETE] "
            f"{signal} 처리 완료 "
            f"→ 계좌조회 완료 "
            f"| 가격조회/수량계산/execute_order 생략 "
            f"| HOLDING_DIRECTION 변경 없음"
        )

        return _result(
            True,
            False,
            True
        )

    # =========================================================
    # ★ OPENING_CONFIRM
    # =========================================================

    opening_confirm = _safe_bool(
        LIVE_CONFIG.get(
            "OPENING_CONFIRM",
            False
        ),
        default=False
    )

    if opening_confirm:

        log_to_all(
            COL_DECI,
            f"🔒 [OPENING_CONFIRM] "
            f"장초반 확인모드 "
            f"| signal={signal} "
            f"| mode={mode}"
        )

        return _result(
            True,
            False
        )

    # =========================================================
    # BULLISH → LEV
    # =========================================================

    if signal == "BULLISH":

        # -----------------------------------------------------
        # 이미 LEV
        # -----------------------------------------------------

        if lev_qty > 0:

            log_to_all(
                COL_DECI,
                f"➡️ [SIGNAL_HOLD] "
                f"{mode} "
                f"| HOLDING=BULLISH "
                f"| QUANT=BULLISH "
                f"| LEV={lev_qty:g} "
                f"| 추가매수 없음"
            )

            return _result(
                True,
                False
            )

        # -----------------------------------------------------
        # INV → LEV
        # -----------------------------------------------------

        if inv_qty > 0:

            log_to_all(
                COL_DECI,
                f"🔄 [SAFE_SWITCH] "
                f"BEARISH → BULLISH "
                f"| SELL={target_inv} "
                f"| qty={inv_qty:g}"
            )

            # -------------------------------------------------
            # 매도 주문
            # -------------------------------------------------

            sell_result = execute_order(
                target_inv,
                "SELL",
                int(inv_qty)
            )

            if not sell_result:

                log_to_all(
                    COL_DECI,
                    f"❌ [SAFE_SWITCH] "
                    f"{target_inv} 매도 주문 접수 실패 "
                    f"→ LEV 매수 금지"
                )

                return _result(
                    False,
                    False
                )

            # -------------------------------------------------
            # ★ 실제 매도 체결 확인
            # -------------------------------------------------

            sell_filled = verify_order_filled(
                target_inv,
                "SELL",
                inv_qty,
                mode
            )

            if not sell_filled:

                log_to_all(
                    COL_DECI,
                    f"🚨 [SAFE_SWITCH_ABORT] "
                    f"{target_inv} 실제 매도 체결 확인 실패 "
                    f"→ {target_lev} 매수 절대 금지"
                )

                return _result(
                    False,
                    False
                )

            log_to_all(
                COL_DECI,
                f"✅ [SAFE_SWITCH] "
                f"{target_inv} 실제 매도 완료 "
                f"→ 이제 {target_lev} 매수 가능"
            )

        # -----------------------------------------------------
        # 현재가
        # -----------------------------------------------------

        price = fetch_current_price(
            target_lev,
            mode=mode
        )

        if not price or price <= 0:

            log_to_all(
                COL_DECI,
                f"❌ [DECISION] "
                f"{target_lev} 현재가 조회 실패 "
                f"→ 매수 중단"
            )

            return _result(
                False,
                False
            )

        # -----------------------------------------------------
        # 매수 가능수량
        # -----------------------------------------------------

        buy_qty = get_buy_possible_qty(
            target_lev,
            price,
            mode=mode,
            reserve_cash=LIVE_CONFIG.get(
                "RESERVE_CASH",
                0
            )
        )

        if buy_qty <= 0:

            log_to_all(
                COL_DECI,
                f"⚠️ [DECISION] "
                f"{target_lev} 매수 가능수량=0"
            )

            return _result(
                False,
                False
            )

        order_qty = int(
            buy_qty
        )

        # -----------------------------------------------------
        # 매수 주문
        # -----------------------------------------------------

        log_to_all(
            COL_DECI,
            f"📈 [SAFE_SWITCH] "
            f"BULLISH 진입 "
            f"→ {target_lev} "
            f"{order_qty}주 매수"
        )

        buy_result = execute_order(
            target_lev,
            "BUY",
            order_qty
        )

        if not buy_result:

            log_to_all(
                COL_DECI,
                f"❌ [SAFE_SWITCH] "
                f"{target_lev} 매수 주문 접수 실패"
            )

            return _result(
                False,
                False
            )

        # -----------------------------------------------------
        # ★ 실제 BUY 체결 확인
        # -----------------------------------------------------

        buy_filled = verify_order_filled(
            target_lev,
            "BUY",
            order_qty,
            mode
        )

        if not buy_filled:

            log_to_all(
                COL_DECI,
                f"🚨 [BUY_FILL_FAIL] "
                f"{target_lev} "
                f"매수 주문은 접수됐지만 "
                f"실제 체결 확인 실패"
            )

            return _result(
                False,
                False
            )

        # -----------------------------------------------------
        # 실제 체결 후에만 성공
        # -----------------------------------------------------

        LIVE_CONFIG[
            "CURRENT_POSITION"
        ] = "BULLISH"

        log_to_all(
            COL_DECI,
            f"🟢 [POSITION_CONFIRMED] "
            f"BULLISH "
            f"| {target_lev} "
            f"{order_qty}주 "
            f"| 실제 체결 확인 완료"
        )

        return _result(
            True,
            True
        )

    # =========================================================
    # BEARISH → INV
    # =========================================================

    if signal == "BEARISH":

        # -----------------------------------------------------
        # 이미 INV
        # -----------------------------------------------------

        if inv_qty > 0:

            log_to_all(
                COL_DECI,
                f"➡️ [SIGNAL_HOLD] "
                f"{mode} "
                f"| HOLDING=BEARISH "
                f"| QUANT=BEARISH "
                f"| INV={inv_qty:g} "
                f"| 추가매수 없음"
            )

            return _result(
                True,
                False
            )

        # -----------------------------------------------------
        # LEV → INV
        # -----------------------------------------------------

        if lev_qty > 0:

            log_to_all(
                COL_DECI,
                f"🔄 [SAFE_SWITCH] "
                f"BULLISH → BEARISH "
                f"| SELL={target_lev} "
                f"| qty={lev_qty:g}"
            )

            # -------------------------------------------------
            # LEV 매도
            # -------------------------------------------------

            sell_result = execute_order(
                target_lev,
                "SELL",
                int(lev_qty)
            )

            if not sell_result:

                log_to_all(
                    COL_DECI,
                    f"❌ [SAFE_SWITCH] "
                    f"{target_lev} 매도 주문 접수 실패 "
                    f"→ INV 매수 금지"
                )

                return _result(
                    False,
                    False
                )

            # -------------------------------------------------
            # ★ 실제 매도 체결 확인
            # -------------------------------------------------

            sell_filled = verify_order_filled(
                target_lev,
                "SELL",
                lev_qty,
                mode
            )

            if not sell_filled:

                log_to_all(
                    COL_DECI,
                    f"🚨 [SAFE_SWITCH_ABORT] "
                    f"{target_lev} 실제 매도 체결 확인 실패 "
                    f"→ {target_inv} 매수 절대 금지"
                )

                return _result(
                    False,
                    False
                )

            log_to_all(
                COL_DECI,
                f"✅ [SAFE_SWITCH] "
                f"{target_lev} 실제 매도 완료 "
                f"→ 이제 {target_inv} 매수 가능"
            )

        # -----------------------------------------------------
        # INV 현재가
        # -----------------------------------------------------

        price = fetch_current_price(
            target_inv,
            mode=mode
        )

        if not price or price <= 0:

            log_to_all(
                COL_DECI,
                f"❌ [DECISION] "
                f"{target_inv} 현재가 조회 실패 "
                f"→ 매수 중단"
            )

            return _result(
                False,
                False
            )

        # -----------------------------------------------------
        # 매수 가능수량
        # -----------------------------------------------------

        buy_qty = get_buy_possible_qty(
            target_inv,
            price,
            mode=mode,
            reserve_cash=LIVE_CONFIG.get(
                "RESERVE_CASH",
                0
            )
        )

        if buy_qty <= 0:

            log_to_all(
                COL_DECI,
                f"⚠️ [DECISION] "
                f"{target_inv} 매수 가능수량=0"
            )

            return _result(
                False,
                False
            )

        order_qty = int(
            buy_qty
        )

        # -----------------------------------------------------
        # INV 매수
        # -----------------------------------------------------

        log_to_all(
            COL_DECI,
            f"📉 [SAFE_SWITCH] "
            f"BEARISH 진입 "
            f"→ {target_inv} "
            f"{order_qty}주 매수"
        )

        buy_result = execute_order(
            target_inv,
            "BUY",
            order_qty
        )

        if not buy_result:

            log_to_all(
                COL_DECI,
                f"❌ [SAFE_SWITCH] "
                f"{target_inv} 매수 주문 접수 실패"
            )

            return _result(
                False,
                False
            )

        # -----------------------------------------------------
        # ★ 실제 매수 체결 확인
        # -----------------------------------------------------

        buy_filled = verify_order_filled(
            target_inv,
            "BUY",
            order_qty,
            mode
        )

        if not buy_filled:

            log_to_all(
                COL_DECI,
                f"🚨 [BUY_FILL_FAIL] "
                f"{target_inv} "
                f"매수 주문은 접수됐지만 "
                f"실제 체결 확인 실패"
            )

            return _result(
                False,
                False
            )

        # -----------------------------------------------------
        # 실제 체결 확인 후 상태 변경
        # -----------------------------------------------------

        LIVE_CONFIG[
            "CURRENT_POSITION"
        ] = "BEARISH"

        log_to_all(
            COL_DECI,
            f"🔴 [POSITION_CONFIRMED] "
            f"BEARISH "
            f"| {target_inv} "
            f"{order_qty}주 "
            f"| 실제 체결 확인 완료"
        )

        return _result(
            True,
            True
        )

    return _result(
        True,
        False
    )

# ==============================================================================

def confirm_actual_position(
    ticker,
    expected_qty,
    mode=None,
    timeout_sec=None,
    poll_sec=None
):
    """
    ============================================================
    실제 계좌 보유수량 확인
    ============================================================

    주문 접수 성공 여부가 아니라
    account_balance(force=True)의 실제 보유수량을 기준으로
    체결 여부를 확인한다.

    SELL:
        expected_qty <= 0
        → 실제 보유수량이 0에 가까워지면 성공

    BUY:
        expected_qty > 0
        → 실제 보유수량이 expected_qty 이상이면 성공

    반환:
        True  = 실제 체결 확인
        False = timeout / 조회 실패
    """

    ticker = str(ticker or "").strip().upper()

    if mode is None:
        mode = (
            LIVE_CONFIG.get(
                "CURRENT_MODE",
                CURRENT_MODE
            )
        )

    mode = str(mode or "").strip().upper()

    try:
        timeout_sec = float(
            timeout_sec
            if timeout_sec is not None
            else LIVE_CONFIG.get(
                "ORDER_FILL_TIMEOUT_SEC",
                8.0
            )
        )
    except Exception:
        timeout_sec = 8.0

    try:
        poll_sec = float(
            poll_sec
            if poll_sec is not None
            else LIVE_CONFIG.get(
                "ORDER_FILL_POLL_SEC",
                0.5
            )
        )
    except Exception:
        poll_sec = 0.5

    timeout_sec = max(1.0, timeout_sec)
    poll_sec = max(0.2, poll_sec)

    expected_qty = float(expected_qty or 0)

    started = time.time()

    log_to_file(
        f"🔍 [FILL_CONFIRM_START] "
        f"{ticker} "
        f"mode={mode} "
        f"expected_qty={expected_qty:g} "
        f"timeout={timeout_sec:.1f}s"
    )

    last_qty = None

    while True:

        elapsed = time.time() - started

        try:

            _, _, holdings = account_balance(
                mode=mode,
                force=True
            )

            if not isinstance(holdings, dict):
                holdings = {}

            actual_qty = 0.0

            for key, value in holdings.items():

                try:
                    normalized_key = (
                        str(key)
                        .strip()
                        .upper()
                    )
                except Exception:
                    continue

                if normalized_key != ticker:
                    continue

                if not isinstance(value, dict):
                    value = {}

                try:
                    actual_qty = float(
                        value.get("qty", 0) or 0
                    )
                except Exception:
                    actual_qty = 0.0

                break

            if (
                last_qty is None
                or abs(actual_qty - last_qty) > 0.000001
            ):

                log_to_file(
                    f"🔍 [FILL_CONFIRM] "
                    f"{ticker} "
                    f"실제보유={actual_qty:g} "
                    f"| 기대={expected_qty:g} "
                    f"| elapsed={elapsed:.1f}s"
                )

                last_qty = actual_qty

            # ====================================================
            # SELL
            # ====================================================

            if expected_qty <= 0:

                if actual_qty <= 0:

                    log_to_file(
                        f"✅ [FILL_CONFIRMED] "
                        f"{ticker} 매도 실제 체결 확인 "
                        f"| 실제보유={actual_qty:g}"
                    )

                    return True

            # ====================================================
            # BUY
            # ====================================================

            else:

                if actual_qty >= expected_qty:

                    log_to_file(
                        f"✅ [FILL_CONFIRMED] "
                        f"{ticker} 매수 실제 체결 확인 "
                        f"| 실제보유={actual_qty:g} "
                        f"| 기대={expected_qty:g}"
                    )

                    return True

        except Exception as e:

            log_to_file(
                f"⚠️ [FILL_CONFIRM_QUERY_ERROR] "
                f"{ticker} "
                f"elapsed={elapsed:.1f}s "
                f"| {repr(e)}"
            )

        if elapsed >= timeout_sec:

            log_to_all(
                COL_SUMM,
                f"⏰ [FILL_CONFIRM_TIMEOUT] "
                f"{ticker} "
                f"| 기대수량={expected_qty:g} "
                f"| 마지막 실제수량="
                f"{last_qty if last_qty is not None else '조회실패'} "
                f"| timeout={timeout_sec:.1f}s\n"
                f"⚠️ 실제 체결 확인 실패 → 다음 주문 차단"
            )

            return False

        time.sleep(poll_sec)

# =====================================================================


def execute_order(
    ticker,
    side,
    qty,
    order_price=None,
    is_manual=False
):
    """
    ============================================================
    [국내/미국 통합 주문 실행 엔진 - SAFE VERSION]
    ============================================================

    중요:

        return True
            =
        KIS 주문 접수 성공

    return True
    는 실제 체결 완료를 의미하지 않는다.

    실제 체결 확인은
        verify_order_filled()
    에서 수행한다.

    따라서 이 함수에서는
        CURRENT_POSITION
    을 변경하지 않는다.

    실제 포지션 변경은
        execute_decision()
    에서 실제 체결 확인 후 수행한다.

    ============================================================
    """

    global TODAY_TRADE_COUNT
    global LAST_ORDER_TIMESTAMP
    global STOP_LOSS_IN_PROGRESS
    global STOP_LOSS_COOLDOWN_DICT
    global BALANCE_REFRESH_REQUESTED
    global BUY_DISABLED

    # =========================================================
    # 0. 기본 정리
    # =========================================================

    ticker = str(
        ticker or ""
    ).strip().upper()

    side = str(
        side or ""
    ).strip().upper()

    log_to_file(
        f"🔎 [EXECUTE_ENTER] "
        f"ticker={ticker} "
        f"side={side} "
        f"qty={qty} "
        f"order_price={order_price} "
        f"is_manual={is_manual}"
    )

    # =========================================================
    # 1. 수량
    # =========================================================

    try:

        qty = int(
            float(qty)
        )

    except (
        ValueError,
        TypeError
    ):

        log_to_file(
            f"❌ [EXECUTE_QTY_ERROR] "
            f"{ticker} {side} "
            f"원본 qty={qty}"
        )

        return False

    if qty <= 0:

        log_to_file(
            f"⚠️ [EXECUTE] "
            f"수량 미달 "
            f"{ticker} "
            f"qty={qty}"
        )

        return False

    # =========================================================
    # 2. 자동 BUY 사전 차단
    # =========================================================

    if (
        side == "BUY"
        and not is_manual
    ):

        if STOP_LOSS_IN_PROGRESS:

            log_to_file(
                f"🛑 [EXECUTE_BLOCK] "
                f"손절 진행 중 "
                f"→ 자동 BUY 차단 "
                f"{ticker}"
            )

            return False

        if (
            "STOP_LOSS_COOLDOWN_DICT"
            in globals()
            and ticker
            in STOP_LOSS_COOLDOWN_DICT
        ):

            cooldown_until = (
                STOP_LOSS_COOLDOWN_DICT[
                    ticker
                ]
            )

            now_ts = time.time()

            if now_ts < cooldown_until:

                remain = max(
                    0,
                    int(
                        cooldown_until
                        - now_ts
                    )
                )

                log_to_file(
                    f"🛑 [EXECUTE_BLOCK] "
                    f"{ticker} "
                    f"자동 BUY 차단 "
                    f"| cooldown={remain}s"
                )

                return False

            try:

                del STOP_LOSS_COOLDOWN_DICT[
                    ticker
                ]

            except KeyError:

                pass

    # =========================================================
    # 3. 시장 판별
    # =========================================================

    is_usa = ticker in (
        USA_LEV,
        USA_INV
    )

    max_day_tr = int(
        LIVE_CONFIG.get(
            "MAX_DAILY_TRADES",
            100
        )
    )

    # =========================================================
    # 4. BUY 조건
    # =========================================================

    if side == "BUY":

        if (
            BUY_DISABLED
            and not is_manual
        ):

            log_to_file(
                f"🛑 [EXECUTE_BLOCK] "
                f"BUY_DISABLED "
                f"→ {ticker}"
            )

            return False

        if TRADING_SHUTDOWN_TODAY:

            log_to_file(
                f"🛑 [EXECUTE_BLOCK] "
                f"TRADING_SHUTDOWN_TODAY "
                f"→ {ticker}"
            )

            return False

        if (
            not is_usa
            and datetime.now().time()
            >= dtime(15, 20)
            and not is_manual
        ):

            log_to_file(
                f"⏳ [EXECUTE_BLOCK] "
                f"국내 장마감 직전 "
                f"자동 BUY 차단 "
                f"{ticker}"
            )

            return False

        if TODAY_TRADE_COUNT >= max_day_tr:

            log_to_file(
                f"🛑 [EXECUTE_BLOCK] "
                f"당일 최대 거래횟수 초과 "
                f"{TODAY_TRADE_COUNT}/"
                f"{max_day_tr}"
            )

            return False

    # =========================================================
    # 5. 주문 Lock
    # =========================================================

    log_to_file(
        f"🔐 [EXECUTE_LOCK] "
        f"획득 시도 "
        f"{ticker} {side}"
    )

    if not ORDER_LOCK.acquire(
        timeout=10
    ):

        log_to_all(
            COL_SUMM,
            f"⚠️ [EXECUTE] "
            f"주문 Lock 획득 실패 "
            f"{ticker} {side}"
        )

        return False

    try:

        log_to_file(
            f"🔐 [EXECUTE_LOCK] "
            f"획득 성공 "
            f"{ticker} {side}"
        )

        # =====================================================
        # 6. Lock 후 BUY 재검사
        # =====================================================

        if (
            side == "BUY"
            and not is_manual
        ):

            if STOP_LOSS_IN_PROGRESS:

                log_to_file(
                    f"🛑 [EXECUTE_RECHECK] "
                    f"손절 진행 중 "
                    f"→ BUY 차단"
                )

                return False

            if (
                "STOP_LOSS_COOLDOWN_DICT"
                in globals()
                and ticker
                in STOP_LOSS_COOLDOWN_DICT
            ):

                cooldown_until = (
                    STOP_LOSS_COOLDOWN_DICT[
                        ticker
                    ]
                )

                if time.time() < cooldown_until:

                    remain = max(
                        0,
                        int(
                            cooldown_until
                            - time.time()
                        )
                    )

                    log_to_file(
                        f"🛑 [EXECUTE_RECHECK] "
                        f"{ticker} "
                        f"cooldown={remain}s"
                    )

                    return False

        # =====================================================
        # 7. Asset type
        # =====================================================

        if ticker in (
            KOR_LEV,
            USA_LEV
        ):

            asset_type = "레버리지"

        elif ticker in (
            KOR_INV,
            USA_INV
        ):

            asset_type = "인버스"

        else:

            asset_type = "일반"

        # =====================================================
        # 8. OBSERVATION
        # =====================================================

        if (
            OBSERVATION_MODE
            and not is_manual
        ):

            log_to_all(
                COL_SUMM,
                f"👁️ [관망 모드]\n"
                f"• 종목={ticker}\n"
                f"• 구분={side}\n"
                f"• 수량={qty}\n"
                f"※ 실제 주문 없음"
            )

            log_to_file(
                f"👁️ [EXECUTE_OBSERVATION] "
                f"{ticker} {side} "
                f"실제 주문 미실행"
            )

            return False

        # =====================================================
        # 9. 국내 주문
        # =====================================================

        if not is_usa:

            url = (
                f"{CONFIG['URL_BASE']}"
                f"/uapi/domestic-stock/"
                f"v1/trading/order-cash"
            )

            tr_id = (
                "TTTC0802U"
                if side == "BUY"
                else "TTTC0801U"
            )

            data = {

                "CANO":
                    CONFIG.get(
                        "CANO"
                    ),

                "ACNT_PRDT_CD":
                    CONFIG.get(
                        "ACNT_CD",
                        "01"
                    ),

                "PDNO":
                    ticker,

                "ORD_DVSN":
                    "01",

                "ORD_QTY":
                    str(qty),

                "ORD_UNPR":
                    "0",
            }

            log_to_file(
                f"🇰🇷 [KOR_ORDER_PREP] "
                f"{ticker} {side} "
                f"qty={qty} "
                f"TR={tr_id}"
            )

        # =====================================================
        # 10. 미국 주문
        # =====================================================

        else:

            url = (
                f"{CONFIG['URL_BASE']}"
                f"/uapi/overseas-stock/"
                f"v1/trading/order"
            )

            tr_id = (
                "TTTT1002U"
                if side == "BUY"
                else "TTTT1006U"
            )

            exchange = (
                "AMEX"
                if ticker in (
                    "SOXL",
                    "SOXS"
                )
                else "NASD"
            )

            # -------------------------------------------------
            # KST
            # -------------------------------------------------

            try:

                from zoneinfo import ZoneInfo

                now_kst = datetime.now(
                    ZoneInfo(
                        "Asia/Seoul"
                    )
                )

            except Exception:

                now_kst = datetime.now()

            current_minutes = (
                now_kst.hour * 60
                + now_kst.minute
            )

            PRE_START = (
                17 * 60
            )

            REGULAR_START = (
                22 * 60 + 30
            )

            REGULAR_END = (
                5 * 60
            )

            AFTER_START = (
                5 * 60
            )

            # -------------------------------------------------
            # session
            # -------------------------------------------------

            if (
                current_minutes
                >= REGULAR_START
                or current_minutes
                < REGULAR_END
            ):

                us_session = "REGULAR"

            elif (
                current_minutes
                >= AFTER_START
                and current_minutes
                < 9 * 60
            ):

                us_session = "AFTER"

            elif (
                current_minutes
                >= 10 * 60
                and current_minutes
                < PRE_START
            ):

                us_session = "DAYTIME"

            elif (
                current_minutes
                >= PRE_START
                and current_minutes
                < REGULAR_START
            ):

                us_session = "PRE"

            else:

                us_session = "CLOSED"

            log_to_file(
                f"🇺🇸 [US_SESSION] "
                f"{ticker} "
                f"KST="
                f"{now_kst.strftime('%Y-%m-%d %H:%M:%S')} "
                f"session={us_session}"
            )

            # =================================================
            # CLOSED
            # =================================================

            if us_session == "CLOSED":

                log_to_all(
                    COL_SUMM,
                    f"⏸️ [US ORDER] "
                    f"거래 가능시간 외 "
                    f"→ 주문 차단 "
                    f"{ticker}"
                )

                return False

            # =================================================
            # BUY
            # =================================================

            if side == "BUY":

                if (
                    order_price is not None
                    and float(
                        order_price
                    ) > 0
                ):

                    price = float(
                        order_price
                    )

                else:

                    price = (
                        fetch_usa_ask_price(
                            ticker
                        )
                    )

                if price <= 0:

                    log_to_all(
                        COL_SUMM,
                        f"❌ [US BUY] "
                        f"가격 조회 실패 "
                        f"{ticker}"
                    )

                    return False

                # 미국 BUY 지정가
                ord_dvsn = "00"

                log_to_all(
                    COL_SUMM,
                    f"🇺🇸 [US BUY] "
                    f"{ticker} "
                    f"session={us_session} "
                    f"price=${price:.2f} "
                    f"qty={qty}"
                )

            # =================================================
            # SELL
            # =================================================

            else:

                if (
                    order_price is not None
                    and float(
                        order_price
                    ) > 0
                ):

                    current_price = float(
                        order_price
                    )

                else:

                    current_price = (
                        fetch_current_price(
                            ticker,
                            mode="USA"
                        )
                    )

                if current_price <= 0:

                    log_to_all(
                        COL_SUMM,
                        f"❌ [US SELL] "
                        f"현재가 조회 실패 "
                        f"{ticker}"
                    )

                    return False

                try:

                    sell_buffer_percent = float(
                        LIVE_CONFIG.get(
                            "SELL_PRICE_BUFFER_PERCENT",
                            3.0
                        )
                    )

                except Exception:

                    sell_buffer_percent = 3.0

                sell_buffer_percent = max(
                    0.1,
                    min(
                        sell_buffer_percent,
                        20.0
                    )
                )

                price = (
                    current_price
                    * (
                        1.0
                        - sell_buffer_percent
                        / 100.0
                    )
                )

                price = round(
                    price,
                    2
                )

                if price <= 0:

                    return False

                # 미국 SELL 지정가
                ord_dvsn = "00"

                log_to_all(
                    COL_SUMM,
                    f"🚨 [US SELL][LIMIT] "
                    f"{ticker}\n"
                    f"• session={us_session}\n"
                    f"• current=${current_price:.2f}\n"
                    f"• order=${price:.2f}\n"
                    f"• buffer="
                    f"-{sell_buffer_percent:.2f}%\n"
                    f"• qty={qty}\n"
                    f"• type=LIMIT(00)"
                )

            # =================================================
            # 미국 DATA
            # =================================================

            data = {

                "CANO":
                    CONFIG.get(
                        "CANO"
                    ),

                "ACNT_PRDT_CD":
                    CONFIG.get(
                        "ACNT_CD",
                        "01"
                    ),

                "OVRS_EXCG_CD":
                    exchange,

                "PDNO":
                    ticker,

                "ORD_QTY":
                    str(qty),

                "OVRS_ORD_UNPR":
                    f"{price:.2f}",

                "ORD_SVR_DVSN_CD":
                    "0",

                "ORD_DVSN":
                    ord_dvsn,
            }

        # =====================================================
        # 11. Header
        # =====================================================

        headers = build_headers(
            tr_id
        )

        log_to_file(
            f"📡 [ORDER_REQUEST] "
            f"{ticker} {side} "
            f"| TR={tr_id} "
            f"| DATA={data}"
        )

        # =====================================================
        # 12. API 호출
        # =====================================================

        max_retries = 3

        for attempt in range(
            1,
            max_retries + 1
        ):

            try:

                response_obj = kis_request(
                    "POST",
                    url,
                    headers=headers,
                    json=data,
                    timeout=10
                )

                status_code = getattr(
                    response_obj,
                    "status_code",
                    "UNKNOWN"
                )

                log_to_file(
                    f"📡 [ORDER_HTTP] "
                    f"{ticker} {side} "
                    f"HTTP={status_code}"
                )

                res = response_obj.json()

                log_to_file(
                    f"📥 [ORDER_RESPONSE] "
                    f"{ticker} {side}\n"
                    f"{res}"
                )

                # =================================================
                # ★ 주문 접수 성공
                # =================================================

                if res.get(
                    "rt_cd"
                ) == "0":

                    TODAY_TRADE_COUNT += 1

                    LAST_ORDER_TIMESTAMP = (
                        time.time()
                    )

                    LIVE_CONFIG[
                        "LAST_ORDER_TIME"
                    ] = (
                        LAST_ORDER_TIMESTAMP
                    )

                    output = res.get(
                        "output",
                        {}
                    )

                    if not isinstance(
                        output,
                        dict
                    ):

                        output = {}

                    order_no = (
                        output.get(
                            "ODNO"
                        )
                        or output.get(
                            "odno"
                        )
                        or ""
                    )

                    # =================================================
                    # 중요
                    #
                    # 여기서는 CURRENT_POSITION 변경 금지
                    # =================================================

                    BALANCE_REFRESH_REQUESTED = True

                    log_to_all(
                        COL_SUMM,
                        f"✅ [ORDER_ACCEPTED] "
                        f"{ticker} {side}\n"
                        f"• qty={qty}\n"
                        f"• order_no="
                        f"{order_no or '-'}\n"
                        f"• rt_cd=0\n"
                        f"⚠️ 주문 접수 성공 "
                        f"≠ 실제 체결 완료"
                    )

                    # -------------------------------------------------
                    # 수동 매도 cooldown
                    # -------------------------------------------------

                    if (
                        side == "SELL"
                        and is_manual
                    ):

                        try:

                            manual_sell_cooldown = float(
                                LIVE_CONFIG.get(
                                    "MANUAL_SELL_COOLDOWN_SEC",
                                    60.0
                                )
                            )

                        except Exception:

                            manual_sell_cooldown = 60.0

                        with STATE_LOCK:

                            if (
                                "STOP_LOSS_COOLDOWN_DICT"
                                not in globals()
                            ):

                                STOP_LOSS_COOLDOWN_DICT = {}

                            STOP_LOSS_COOLDOWN_DICT[
                                ticker
                            ] = (
                                time.time()
                                + manual_sell_cooldown
                            )

                        log_to_all(
                            COL_SUMM,
                            f"🖐️ [MANUAL_SELL] "
                            f"{ticker} "
                            f"{qty}주 "
                            f"주문 접수 성공 "
                            f"→ "
                            f"{manual_sell_cooldown:.0f}s "
                            f"자동 재매수 금지"
                        )

                    # -------------------------------------------------
                    # 로그
                    # -------------------------------------------------

                    side_kor = (
                        "🟢▶️ 매수"
                        if side == "BUY"
                        else "🔴◀️ 매도"
                    )

                    manual_text = (
                        " [수동]"
                        if is_manual
                        else ""
                    )

                    log_to_all(
                        COL_DECI,
                        f"{side_kor}"
                        f"{manual_text} "
                        f"주문 접수 성공: "
                        f"{ticker} "
                        f"[{asset_type}] "
                        f"({qty}주)\n"
                        f"• 주문번호="
                        f"{order_no or '-'}\n"
                        f"※ 실제 체결은 "
                        f"별도 확인"
                    )

                    log_to_file(
                        f"✅ [EXECUTE_ACCEPTED] "
                        f"{ticker} {side} "
                        f"qty={qty} "
                        f"order_no="
                        f"{order_no or '-'}"
                    )

                    # ★ 주문 접수 성공
                    return True

                # =================================================
                # 주문 실패
                # =================================================

                msg = res.get(
                    "msg1",
                    ""
                )

                msg_cd = res.get(
                    "msg_cd",
                    ""
                )

                output = res.get(
                    "output",
                    {}
                )

                log_to_file(
                    f"🚨 [ORDER_API_FAIL]\n"
                    f"• ticker={ticker}\n"
                    f"• side={side}\n"
                    f"• qty={qty}\n"
                    f"• attempt="
                    f"{attempt}/{max_retries}\n"
                    f"• rt_cd="
                    f"{res.get('rt_cd')}\n"
                    f"• msg_cd={msg_cd}\n"
                    f"• msg={msg}\n"
                    f"• output={output}"
                )

                log_to_all(
                    COL_SUMM,
                    f"❌ [ORDER_FAIL] "
                    f"{ticker} {side}\n"
                    f"• attempt="
                    f"{attempt}/{max_retries}\n"
                    f"• msg_cd={msg_cd}\n"
                    f"• msg={msg}"
                )

                # -------------------------------------------------
                # 유량초과
                # -------------------------------------------------

                if (
                    any(
                        keyword in str(msg)
                        for keyword in (
                            "초당",
                            "유량",
                            "건수"
                        )
                    )
                    and attempt < max_retries
                ):

                    time.sleep(
                        0.5
                    )

                    continue

                break

            except Exception as e:

                log_to_file(
                    f"❌ [ORDER_EXCEPT] "
                    f"{ticker} {side} "
                    f"attempt="
                    f"{attempt}/{max_retries}\n"
                    f"{repr(e)}"
                )

                if attempt < max_retries:

                    time.sleep(
                        0.5
                    )

                    continue

                break

        # =====================================================
        # 최종 실패
        # =====================================================

        log_to_file(
            f"❌ [EXECUTE_FINAL_FAIL] "
            f"{ticker} {side} "
            f"qty={qty}"
        )

        return False

    finally:

        try:

            ORDER_LOCK.release()

            log_to_file(
                f"🔓 [EXECUTE_LOCK_RELEASE] "
                f"{ticker} {side}"
            )

        except Exception as e:

            log_to_file(
                f"⚠️ [EXECUTE_LOCK_RELEASE_ERROR] "
                f"{ticker} {side} "
                f"| {e}"
            )

# ==============================================================================

def reanalyze_after_take_profit(
    mode,
    analysis_ticker,
    confirm_delay_sec=3.0
):
    """
    ============================================================
    [TP 후 재진입 분석 - V11.2]
    ============================================================

    TP 발생 후 기존 포지션은 이미 청산된 상태.

    TP 직후에는 일반 신규진입 조건을 사용하지 않는다.

    오직 master_quant_engine()에서 계산한
    강한 반전 후보만 사용한다.

    ============================================================
    TP 재진입 조건
    ============================================================

    BULLISH:

        최근 5봉 양봉 >= 4
        AND 최근 3봉 종가 연속 상승
        AND 최근 3봉 실제 양봉 연속
        AND 5분 방향 상승
        AND BULL_SCORE >= 3
        AND 방향 충돌 없음

    BEARISH:

        최근 5봉 음봉 >= 4
        AND 최근 3봉 종가 연속 하락
        AND 최근 3봉 실제 음봉 연속
        AND 5분 방향 하락
        AND BEAR_SCORE >= 3
        AND 방향 충돌 없음

    ============================================================
    TP 확인 횟수
    ============================================================

        1차 강한 반전 후보
             ↓
        3초 대기
             ↓
        2차 강한 반전 후보
             ↓
        같은 방향
             ↓
        재진입 확정

    ============================================================
    중요
    ============================================================

    ★ TP 재진입 확인 = 2회
    ★ 일반 SIGNAL_CONFIRM_COUNT와 독립
    ★ BULL_SCORE >= 3만으로 재진입 금지
    ★ BEAR_SCORE >= 3만으로 재진입 금지
    ★ 일반 신규진입 조건 사용 안 함
    ★ 강한 반전 후보만 사용
    ★ 방향이 달라지면 즉시 폐기
    ★ TP 재진입 완료 후 TP_REENTRY_MODE=False
    """

    result = {
        "confirmed": False,
        "direction": "NEUTRAL",
        "first_direction": "NEUTRAL",
        "second_direction": "NEUTRAL",
        "first_result": {},
        "second_result": {}
    }

    TP_REENTRY_REQUIRED_COUNT = 2

    try:

        # ========================================================
        # 1. TP 재진입 모드 시작
        # ========================================================

        with STATE_LOCK:

            LIVE_CONFIG[
                "TP_REENTRY_MODE"
            ] = True

            LIVE_CONFIG[
                "TP_REENTRY_KOR_PENDING_SIGNAL"
            ] = None

            LIVE_CONFIG[
                "TP_REENTRY_KOR_PENDING_COUNT"
            ] = 0

            LIVE_CONFIG[
                "TP_REENTRY_CONFIRMED"
            ] = None

            LIVE_CONFIG[
                "CURRENT_REQUIRED_COUNT"
            ] = TP_REENTRY_REQUIRED_COUNT

            LIVE_CONFIG[
                "KOR_TREND_DIRECTION"
            ] = "NEUTRAL"

            LIVE_CONFIG[
                "CURRENT_POSITION"
            ] = "NEUTRAL"

            LIVE_CONFIG[
                "KOR_PENDING_SIGNAL"
            ] = None

            LIVE_CONFIG[
                "KOR_PENDING_COUNT"
            ] = 0

        log_to_all(
            COL_SUMM,
            f"🔄 [TP→REANALYZE] "
            f"TP 재진입 분석 시작 "
            f"| ticker={analysis_ticker} "
            f"| 확인횟수={TP_REENTRY_REQUIRED_COUNT}"
        )

        # ========================================================
        # 2. 1차 데이터
        # ========================================================

        df1 = fetch_market_dataframe(
            analysis_ticker,
            mode=mode
        )

        if (
            df1 is None
            or df1.empty
            or len(df1) < 2
        ):

            log_to_all(
                COL_SUMM,
                f"⏸️ [TP→REANALYZE] "
                f"1차 데이터 부족 "
                f"| {analysis_ticker}"
            )

            return result

        # ========================================================
        # 3. 1차 엔진
        # ========================================================

        first = master_quant_engine(
            df1
        )

        if not isinstance(
            first,
            dict
        ):
            first = {}

        result[
            "first_result"
        ] = first

        first_direction = str(
            first.get(
                "KOR_TREND_DIRECTION",
                "NEUTRAL"
            )
        ).strip().upper()

        result[
            "first_direction"
        ] = first_direction

        # ========================================================
        # 4. 1차 강한 반전 후보
        # ========================================================

        first_bull_reversal = bool(
            LIVE_CONFIG.get(
                "QUANT_5CANDLE_BULLISH_REVERSAL",
                False
            )
        )

        first_bear_reversal = bool(
            LIVE_CONFIG.get(
                "QUANT_5CANDLE_BEARISH_REVERSAL",
                False
            )
        )

        first_candidate = None

        # --------------------------------------------------------
        # 둘 다 TRUE면 충돌 → 재진입 금지
        # --------------------------------------------------------

        if (
            first_bull_reversal
            and first_bear_reversal
        ):

            log_to_all(
                COL_SUMM,
                f"⚠️ [TP→REANALYZE-1] "
                f"BULL/BEAR 강한 반전 동시 발생 "
                f"→ 방향 충돌 "
                f"→ 재진입 금지"
            )

            return result

        if first_bull_reversal:

            first_candidate = "BULLISH"

        elif first_bear_reversal:

            first_candidate = "BEARISH"

        log_to_all(
            COL_SUMM,
            f"🔎 [TP→REANALYZE-1] "
            f"{analysis_ticker} "
            f"| engine={first_direction} "
            f"| candidate={first_candidate or 'NONE'} "
            f"| {first.get('REASON', '')}"
        )

        # ========================================================
        # 5. 1차 후보 없음
        # ========================================================

        if first_candidate is None:

            log_to_all(
                COL_SUMM,
                f"⏸️ [TP→REANALYZE] "
                f"1차 강한 반전 후보 없음 "
                f"→ 재진입하지 않음"
            )

            return result

        # ========================================================
        # 6. 1차 후보 저장
        # ========================================================

        with STATE_LOCK:

            LIVE_CONFIG[
                "TP_REENTRY_KOR_PENDING_SIGNAL"
            ] = first_candidate

            LIVE_CONFIG[
                "TP_REENTRY_KOR_PENDING_COUNT"
            ] = 1

            LIVE_CONFIG[
                "TP_REENTRY_CONFIRMED"
            ] = None

            LIVE_CONFIG[
                "CURRENT_REQUIRED_COUNT"
            ] = TP_REENTRY_REQUIRED_COUNT

        log_to_all(
            COL_SUMM,
            f"⏳ [TP→REANALYZE-1] "
            f"강한 반전 후보={first_candidate} "
            f"| 1/{TP_REENTRY_REQUIRED_COUNT} "
            f"| {confirm_delay_sec:.1f}초 후 2차 확인"
        )

        # ========================================================
        # 7. 확인 대기
        # ========================================================

        time.sleep(
            max(
                0.1,
                float(confirm_delay_sec)
            )
        )

        # ========================================================
        # 8. 2차 데이터
        # ========================================================

        df2 = fetch_market_dataframe(
            analysis_ticker,
            mode=mode
        )

        if (
            df2 is None
            or df2.empty
            or len(df2) < 2
        ):

            with STATE_LOCK:

                LIVE_CONFIG[
                    "TP_REENTRY_KOR_PENDING_SIGNAL"
                ] = None

                LIVE_CONFIG[
                    "TP_REENTRY_KOR_PENDING_COUNT"
                ] = 0

                LIVE_CONFIG[
                    "TP_REENTRY_CONFIRMED"
                ] = None

                LIVE_CONFIG[
                    "TP_REENTRY_MODE"
                ] = False

                LIVE_CONFIG[
                    "KOR_TREND_DIRECTION"
                ] = "NEUTRAL"

            log_to_all(
                COL_SUMM,
                f"⏸️ [TP→REANALYZE] "
                f"2차 데이터 부족 "
                f"→ 재진입하지 않음"
            )

            return result

        # ========================================================
        # 9. 2차 엔진
        # ========================================================

        second = master_quant_engine(
            df2
        )

        
        if not isinstance(
            second,
            dict
        ):
            second = {}

        result[
            "second_result"
        ] = second

        second_direction = str(
            second.get(
                "KOR_TREND_DIRECTION",
                "NEUTRAL"
            )
        ).strip().upper()

        result[
            "second_direction"
        ] = second_direction

        # ========================================================
        # 10. 2차 강한 반전 후보
        # ========================================================

        second_bull_reversal = bool(
            LIVE_CONFIG.get(
                "QUANT_5CANDLE_BULLISH_REVERSAL",
                False
            )
        )

        second_bear_reversal = bool(
            LIVE_CONFIG.get(
                "QUANT_5CANDLE_BEARISH_REVERSAL",
                False
            )
        )

        second_candidate = None

        # --------------------------------------------------------
        # 방향 충돌
        # --------------------------------------------------------

        if (
            second_bull_reversal
            and second_bear_reversal
        ):

            log_to_all(
                COL_SUMM,
                f"⚠️ [TP→REANALYZE-2] "
                f"BULL/BEAR 강한 반전 동시 발생 "
                f"→ 방향 충돌"
            )

        elif second_bull_reversal:

            second_candidate = "BULLISH"

        elif second_bear_reversal:

            second_candidate = "BEARISH"

        log_to_all(
            COL_SUMM,
            f"🔎 [TP→REANALYZE-2] "
            f"{analysis_ticker} "
            f"| engine={second_direction} "
            f"| candidate={second_candidate or 'NONE'} "
            f"| {second.get('REASON', '')}"
        )

        # ========================================================
        # 11. 2차 방향 일치
        # ========================================================

        confirmed = (
            first_candidate is not None
            and second_candidate is not None
            and first_candidate == second_candidate
        )

        # ========================================================
        # 12. 재진입 확정
        # ========================================================

        if confirmed:

            confirmed_direction = first_candidate

            with STATE_LOCK:

                LIVE_CONFIG[
                    "TP_REENTRY_KOR_PENDING_SIGNAL"
                ] = confirmed_direction

                LIVE_CONFIG[
                    "TP_REENTRY_KOR_PENDING_COUNT"
                ] = TP_REENTRY_REQUIRED_COUNT

                LIVE_CONFIG[
                    "TP_REENTRY_CONFIRMED"
                ] = confirmed_direction

                LIVE_CONFIG[
                    "CURRENT_REQUIRED_COUNT"
                ] = TP_REENTRY_REQUIRED_COUNT

                LIVE_CONFIG[
                    "KOR_TREND_DIRECTION"
                ] = confirmed_direction

                # ★ 중요
                # TP 재분석 완료
                # data_thread가 정상 매매를 다시 할 수 있게 한다.
                LIVE_CONFIG[
                    "TP_REENTRY_MODE"
                ] = False

            result[
                "confirmed"
            ] = True

            result[
                "direction"
            ] = confirmed_direction

            log_to_all(
                COL_SUMM,
                f"✅ [TP→REANALYZE-CONFIRMED] "
                f"{confirmed_direction} "
                f"| 2/{TP_REENTRY_REQUIRED_COUNT} "
                f"| 1차={first_candidate} "
                f"| 2차={second_candidate} "
                f"→ TP 재진입 확정"
            )

            return result

        # ========================================================
        # 13. 재진입 실패
        # ========================================================

        if second_candidate is None:

            failure_reason = (
                "2차 강한 반전 후보 소멸"
            )

        elif second_candidate != first_candidate:

            failure_reason = (
                f"방향 불일치 "
                f"({first_candidate} → "
                f"{second_candidate})"
            )

        else:

            failure_reason = (
                "재진입 조건 미충족"
            )

        with STATE_LOCK:

            LIVE_CONFIG[
                "TP_REENTRY_KOR_PENDING_SIGNAL"
            ] = None

            LIVE_CONFIG[
                "TP_REENTRY_KOR_PENDING_COUNT"
            ] = 0

            LIVE_CONFIG[
                "TP_REENTRY_CONFIRMED"
            ] = None

            LIVE_CONFIG[
                "CURRENT_REQUIRED_COUNT"
            ] = TP_REENTRY_REQUIRED_COUNT

            LIVE_CONFIG[
                "TP_REENTRY_MODE"
            ] = False

            LIVE_CONFIG[
                "KOR_TREND_DIRECTION"
            ] = "NEUTRAL"

            LIVE_CONFIG[
                "CURRENT_POSITION"
            ] = "NEUTRAL"

        log_to_all(
            COL_SUMM,
            f"⏸️ [TP→REANALYZE] "
            f"{failure_reason} "
            f"| 1차={first_candidate} "
            f"| 2차={second_candidate} "
            f"→ 재진입하지 않음"
        )

        return result

    except Exception as e:

        # ========================================================
        # 예외 시 안전 초기화
        # ========================================================

        try:

            with STATE_LOCK:

                LIVE_CONFIG[
                    "TP_REENTRY_MODE"
                ] = False

                LIVE_CONFIG[
                    "TP_REENTRY_KOR_PENDING_SIGNAL"
                ] = None

                LIVE_CONFIG[
                    "TP_REENTRY_KOR_PENDING_COUNT"
                ] = 0

                LIVE_CONFIG[
                    "TP_REENTRY_CONFIRMED"
                ] = None

                LIVE_CONFIG[
                    "CURRENT_REQUIRED_COUNT"
                ] = TP_REENTRY_REQUIRED_COUNT

                LIVE_CONFIG[
                    "KOR_TREND_DIRECTION"
                ] = "NEUTRAL"

                LIVE_CONFIG[
                    "CURRENT_POSITION"
                ] = "NEUTRAL"

        except Exception:
            pass

        log_to_all(
            COL_SUMM,
            f"⚠️ [TP→REANALYZE] "
            f"오류 → 재진입하지 않음: {e}\n"
            f"{traceback.format_exc()}"
        )

        return result


# ==============================================================================

def stop_loss_thread():
    """
    [통합 리스크 관리 스레드 - 단순화 버전]

    =========================================================
    역할
    =========================================================
    1. HARD STOP 감시
    2. HARD STOP 도달 시 전량 매도
    3. 손절 후 재매수 쿨다운
    4. 잔고 API 10초 캐시
    5. 리스크 감시 5초 주기
    6. USA SOXL 1분봉 버퍼 사전 축적

    =========================================================
    중요
    =========================================================
    ※ TAKE PROFIT 없음
    ※ SOFT STOP 없음
    ※ TP 재진입 없음
    ※ TP_REENTRY_* 사용하지 않음
    ※ check_market_trend_reversal() 사용하지 않음
    ※ 스위칭 매도는 이 함수에서 하지 않음

    스위칭은 별도의 매매 엔진에서 담당한다.

        BULLISH → BEARISH
            ↓
        기존 종목 매도
            ↓
        인버스 매수

        BEARISH → BULLISH
            ↓
        기존 종목 매도
            ↓
        KODEX 200 매수

    stop_loss_thread()는 오직
    "감당할 수 없는 손실을 방어하는 안전장치" 역할만 한다.
    """

    global TODAY_LOSS_COUNT
    global TRADING_SHUTDOWN_TODAY
    global BALANCE_REFRESH_REQUESTED
    global STOP_LOSS_COOLDOWN_DICT

    # =========================================================
    # 1. 기본 설정
    # =========================================================

    BALANCE_CACHE_SECONDS = 10.0
    MONITOR_INTERVAL = 5.0

    # =========================================================
    # 2. USA 추세 버퍼 사전 축적
    # =========================================================

    USA_TREND_BUFFER_INTERVAL = 60.0

    last_usa_trend_buffer_sync = 0.0

    # =========================================================
    # 3. 잔고 캐시
    # =========================================================

    balance_cache = {
        "KOR": {
            "time": 0.0,
            "holdings": {}
        },
        "USA": {
            "time": 0.0,
            "holdings": {}
        }
    }

    log_to_file(
        "🛡️ [MONITOR] 리스크 감시 시작 "
        f"(감시={MONITOR_INTERVAL:.0f}초 / "
        f"잔고캐시={BALANCE_CACHE_SECONDS:.0f}초 / "
        f"HARD STOP 전용 / "
        f"USA 추세버퍼={USA_TREND_BUFFER_INTERVAL:.0f}초)"
    )

    # =========================================================
    # 메인 루프
    # =========================================================

    while True:

        try:

            # =====================================================
            # 4. 엔진 상태 확인
            # =====================================================

            with STATE_LOCK:

                is_running = IS_ENGINE_RUNNING
                is_shutdown = TRADING_SHUTDOWN_TODAY

            if not is_running or is_shutdown:

                log_to_file(
                    f"⏸️ [DATA_THREAD] "
                    f"IS_ENGINE_RUNNING=False "
                    f"→ 분석/매매 일시정지 "
                    f"| mode={mode}"
                )

                time.sleep(MONITOR_INTERVAL)
                continue

            # =====================================================
            # 5. 관망 모드
            # =====================================================
            is_obs_mode = (
                LIVE_CONFIG.get(
                    "OBSERVATION_MODE",
                    True
                )
                or
                LIVE_CONFIG.get(
                    "ObservationMode",
                    True
                )
            )

            log_to_file(
                f"👁️ [OBSERVATION_STATE] "
                f"MODE={is_obs_mode} "
                f"| 분석 계속 "
                f"| 실제 주문={'차단' if is_obs_mode else '허용'}"
            )

            # =====================================================
            # 6. 현재 모드
            # =====================================================

            mode = str(
                LIVE_CONFIG.get(
                    "CURRENT_MODE",
                    CURRENT_MODE
                )
            ).strip().upper()

            now = datetime.now()

            # =====================================================
            # 7. AUTO 모드
            # =====================================================

            if mode == "AUTO":

                if (
                    8 <= now.hour < 16
                    or (
                        now.hour == 16
                        and now.minute <= 30
                    )
                ):

                    bal_mode = "KOR"

                elif (
                    now.hour >= 17
                    or now.hour < 6
                ):

                    bal_mode = "USA"

                else:

                    time.sleep(10)
                    continue

            elif mode in ("KOR", "USA"):

                bal_mode = mode

            else:

                time.sleep(10)
                continue

            # =====================================================
            # 8. USA 정규장 감시 시간
            # =====================================================

            if bal_mode == "USA":

                now_hour_min = (
                    now.hour * 100
                    + now.minute
                )

                # -------------------------------------------------
                # 한국시간 22:30 ~ 05:00
                # -------------------------------------------------

                if not (
                    now_hour_min >= 2230
                    or now_hour_min < 500
                ):

                    time.sleep(10)
                    continue

            # =====================================================
            # 9. USA SOXL 추세 버퍼 사전 축적
            # =====================================================

            if bal_mode == "USA":

                now_ts = time.time()

                if (
                    last_usa_trend_buffer_sync <= 0
                    or (
                        now_ts
                        - last_usa_trend_buffer_sync
                    ) >= USA_TREND_BUFFER_INTERVAL
                ):

                    try:

                        trend_df = fetch_market_dataframe(
                            "SOXL",
                            mode="USA"
                        )

                        if (
                            trend_df is not None
                            and not trend_df.empty
                        ):

                            last_usa_trend_buffer_sync = now_ts

                            log_to_file(
                                f"📊 [USA_TREND_BUFFER] "
                                f"SOXL 1분봉 갱신 "
                                f"| len={len(trend_df)}"
                            )

                        else:

                            log_to_file(
                                "⚠️ [USA_TREND_BUFFER] "
                                "SOXL 데이터 갱신 실패"
                            )

                    except Exception as e:

                        log_to_file(
                            f"⚠️ [USA_TREND_BUFFER] "
                            f"SOXL 갱신 오류: {e}"
                        )

            # =====================================================
            # 10. 잔고 캐시
            # =====================================================

            current_time = time.time()

            cache = balance_cache[bal_mode]

            cache_age = (
                current_time
                - cache["time"]
            )

            if (
                cache["time"] > 0
                and cache_age < BALANCE_CACHE_SECONDS
            ):

                holdings = cache["holdings"]

            else:

                try:

                    _, _, fresh_holdings = account_balance(
                        mode=bal_mode,
                        force=False
                    )

                    if not isinstance(
                        fresh_holdings,
                        dict
                    ):

                        fresh_holdings = {}

                    cache["holdings"] = fresh_holdings
                    cache["time"] = time.time()

                    holdings = fresh_holdings

                    log_to_file(
                        f"🔄 [MONITOR] "
                        f"{bal_mode} "
                        f"잔고 API 조회 완료"
                    )

                except Exception as e:

                    holdings = cache["holdings"]

                    log_to_file(
                        f"⚠️ [MONITOR] "
                        f"{bal_mode} "
                        f"잔고 조회 실패 "
                        f"→ 캐시 사용: {e}"
                    )

            # =====================================================
            # 11. 보유종목 정규화
            # =====================================================

            norm_holdings = {
                str(k).strip().upper(): v
                for k, v in holdings.items()
            }

            # =====================================================
            # 12. 감시 대상
            # =====================================================

            if bal_mode == "KOR":

                target_tickers = [
                    str(KOR_LEV).strip().upper(),
                    str(KOR_INV).strip().upper()
                ]

            else:

                target_tickers = [
                    str(USA_LEV).strip().upper(),
                    str(USA_INV).strip().upper()
                ]

            # =====================================================
            # 13. HARD STOP 설정
            # =====================================================

            hard_stop_pct = float(
                LIVE_CONFIG.get(
                    "HARD_STOP_LOSS_PERCENT",
                    -2.0
                )
            )

            max_daily_loss = int(
                LIVE_CONFIG.get(
                    "MAX_DAILY_LOSS_COUNT",
                    3
                )
            )

            cooldown_sec = float(
                LIVE_CONFIG.get(
                    "STOP_LOSS_COOLDOWN_SEC",
                    150.0
                )
            )

            # =====================================================
            # 14. 보유 종목 검사
            # =====================================================

            for ticker in target_tickers:

                ticker = str(
                    ticker
                ).strip().upper()

                # -------------------------------------------------
                # 보유하지 않으면 다음 종목
                # -------------------------------------------------

                if ticker not in norm_holdings:

                    continue

                # -------------------------------------------------
                # 수동 보호 종목
                # -------------------------------------------------

                if (
                    "MANUAL_PROTECTED_TICKERS"
                    in globals()
                    and ticker in MANUAL_PROTECTED_TICKERS
                ):

                    continue

                info = norm_holdings[ticker]

                # =================================================
                # 15. 수량
                # =================================================

                try:

                    qty = float(
                        info.get(
                            "qty",
                            0
                        )
                    )

                except (
                    ValueError,
                    TypeError
                ):

                    qty = 0.0

                # =================================================
                # 16. 평균매수가
                # =================================================

                try:

                    pprice = float(
                        info.get(
                            "avg_price",
                            0
                        )
                    )

                except (
                    ValueError,
                    TypeError
                ):

                    pprice = 0.0

                if qty <= 0 or pprice <= 0:

                    continue

                # =================================================
                # 17. 현재가
                # =================================================

                try:

                    cprice = float(
                        info.get(
                            "current_price",
                            0
                        )
                    )

                except (
                    ValueError,
                    TypeError
                ):

                    cprice = 0.0

                if cprice <= 0:

                    try:

                        cprice = float(
                            fetch_current_price(
                                ticker,
                                mode=bal_mode
                            )
                        )

                    except Exception:

                        continue

                # =================================================
                # 18. 비정상 가격 방어
                # =================================================

                if (
                    cprice <= 0
                    or cprice < pprice * 0.1
                    or cprice > pprice * 3.0
                ):

                    log_to_file(
                        f"⚠️ [MONITOR] "
                        f"{ticker} "
                        f"비정상 시세 "
                        f"{cprice} "
                        f"→ 스킵"
                    )

                    continue

                # =================================================
                # 19. 현재 수익률
                # =================================================

                current_ret = (
                    (
                        cprice
                        - pprice
                    )
                    / pprice
                ) * 100.0

                # =====================================================
                # 20. HARD STOP
                # =====================================================

                if current_ret <= hard_stop_pct:

                    log_to_all(
                        COL_SUMM,
                        f"🚨 [HARD_STOP] "
                        f"{ticker} "
                        f"{current_ret:.2f}% "
                        f"<= {hard_stop_pct:.2f}% "
                        f"→ 긴급 전량 매도"
                    )

                    try:

                        # -------------------------------------------------
                        # 매도 직전 현재가 재확인
                        # -------------------------------------------------

                        fresh_price = fetch_current_price(
                            ticker,
                            mode=bal_mode
                        )

                        if (
                            fresh_price is not None
                            and float(fresh_price) > 0
                        ):

                            cprice = float(
                                fresh_price
                            )

                            current_ret = (
                                (
                                    cprice
                                    - pprice
                                )
                                / pprice
                            ) * 100.0

                        # -------------------------------------------------
                        # 재확인 후에도 HARD STOP이면 매도
                        # -------------------------------------------------

                        if current_ret <= hard_stop_pct:

                            _execute_stop_loss_order(
                                ticker,
                                qty,
                                bal_mode,
                                max_daily_loss,
                                current_ret=current_ret
                            )

                            # -------------------------------------------------
                            # 손절 쿨다운
                            # -------------------------------------------------

                            with STATE_LOCK:

                                if (
                                    "STOP_LOSS_COOLDOWN_DICT"
                                    not in globals()
                                ):

                                    STOP_LOSS_COOLDOWN_DICT = {}

                                STOP_LOSS_COOLDOWN_DICT[
                                    ticker
                                ] = (
                                    time.time()
                                    + cooldown_sec
                                )

                            log_to_all(
                                COL_SUMM,
                                f"⏱️ [STOP_COOLDOWN] "
                                f"{ticker} "
                                f"손절 후 "
                                f"{cooldown_sec:.0f}초 "
                                f"재매수 금지"
                            )

                            # -------------------------------------------------
                            # 잔고 캐시 즉시 폐기
                            # -------------------------------------------------

                            balance_cache[
                                bal_mode
                            ]["time"] = 0.0

                            balance_cache[
                                bal_mode
                            ]["holdings"] = {}

                            # -------------------------------------------------
                            # 손절 발생 상태 초기화
                            # -------------------------------------------------

                            with STATE_LOCK:

                                LIVE_CONFIG[
                                    "CURRENT_POSITION"
                                ] = "NEUTRAL"

                            log_to_all(
                                COL_SUMM,
                                f"🛑 [HARD_STOP] "
                                f"{ticker} "
                                f"손절 처리 완료 "
                                f"| {current_ret:+.2f}%"
                            )

                        else:

                            log_to_file(
                                f"↩️ [HARD_STOP] "
                                f"{ticker} "
                                f"재확인 결과 "
                                f"{current_ret:+.2f}% "
                                f"→ HARD STOP 미도달 "
                                f"→ 매도 취소"
                            )

                    except Exception as e:

                        log_to_all(
                            COL_SUMM,
                            f"❌ [HARD_STOP] "
                            f"{ticker} "
                            f"처리 오류: {e}\n"
                            f"{traceback.format_exc()}"
                        )

                    continue

        # =========================================================
        # 21. 예외 처리
        # =========================================================

        except Exception as e:

            log_to_file(
                f"❌ [MONITOR] "
                f"리스크 감시 스레드 예외: {e}\n"
                f"{traceback.format_exc()}"
            )

        # =========================================================
        # 22. 5초 감시
        # =========================================================

        time.sleep(MONITOR_INTERVAL)


# ==============================================================================

def _execute_stop_loss_order(ticker, qty, bal_mode, max_daily_loss, current_ret=0.0):
    """손절 주문 실행 및 전역 상태(원자적 변경) 헬퍼 함수 (당일 누적 손실률 % 방어 포함)"""
    global TODAY_LOSS_COUNT, CONSECUTIVE_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, BALANCE_REFRESH_REQUESTED, STOP_LOSS_IN_PROGRESS, TODAY_CUMULATIVE_LOSS_PCT

    # ------------------------------------------------------------- 
    # 💡 [핵심 차단] 관망 모드일 경우 손절 처리(카운트/셧다운) 전면 차단
    # -------------------------------------------------------------
    raw_obs = LIVE_CONFIG.get("OBSERVATION_MODE", LIVE_CONFIG.get("ObservationMode", True))
    is_obs_mode = raw_obs.strip().upper() == "TRUE" if isinstance(raw_obs, str) else bool(raw_obs)

    if is_obs_mode:
        log_to_all(COL_SUMM, f"👁️ [관망 모드] {ticker} 하드/소프트스탑 조건 도달했으나 실주문 및 손절 카운트 차단됨")
        return False
    # -------------------------------------------------------------

    # 1. 다른 스레드(익절/데이터)에 손절 진행 중임을 알림
    with STATE_LOCK:
        STOP_LOSS_IN_PROGRESS = True

    try:
        sell_qty = int(qty) if bal_mode == "KOR" else qty
        
        # 💡 is_manual=True 를 전달하여 execute_order 내부의 STOP_LOSS_IN_PROGRESS 매도 차단을 우회
        success = execute_order(ticker, "SELL", sell_qty, is_manual=True)

        if success:
            with STATE_LOCK:
                TODAY_LOSS_COUNT += 1
                
                # 🚨 [연속 손절 카운트 증가]
                if 'CONSECUTIVE_LOSS_COUNT' not in globals():
                    CONSECUTIVE_LOSS_COUNT = 0
                CONSECUTIVE_LOSS_COUNT += 1

                # 💡 [당일 누적 손실 퍼센트(%) 집계 업데이트]
                if 'TODAY_CUMULATIVE_LOSS_PCT' not in globals():
                    TODAY_CUMULATIVE_LOSS_PCT = 0.0
                # 손실률(음수)을 절댓값으로 더해주거나 그대로 누적 (손실이므로 -current_ret 형태로 더함)
                loss_added = abs(current_ret) if current_ret < 0 else 1.0 # 기본 손실률 정보가 없을 시 기본 1% 방어 반영
                TODAY_CUMULATIVE_LOSS_PCT += loss_added

                BALANCE_REFRESH_REQUESTED = True

                max_consecutive = int(LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 4))
                max_daily_loss_pct = float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5))

                log_to_file(
                    f"🛑 [STOP_LOSS] {ticker} 매도 성공 "
                    f"(오늘 누적 손절: {TODAY_LOSS_COUNT}/{max_daily_loss}, 연속 손절: {CONSECUTIVE_LOSS_COUNT}/{max_consecutive}, 누적 손실률: {TODAY_CUMULATIVE_LOSS_PCT:.2f}%)"
                )

                # 1) 일일 최대 손절 횟수 초과 셧다운
                if TODAY_LOSS_COUNT >= max_daily_loss:
                    TRADING_SHUTDOWN_TODAY = True
                    log_to_all(
                        COL_SUMM,
                        f"🚫 [SHUTDOWN] 오늘 손절 횟수({TODAY_LOSS_COUNT}회)가 허용치({max_daily_loss}회)에 도달하여 금일 신규 매매를 전면 중단합니다."
                    )
                # 2) 연속 손절 횟수 초과 셧다운
                elif CONSECUTIVE_LOSS_COUNT >= max_consecutive:
                    TRADING_SHUTDOWN_TODAY = True
                    log_to_all(
                        COL_SUMM,
                        f"🚫 [SHUTDOWN] 연속 손절 횟수({CONSECUTIVE_LOSS_COUNT}회)가 허용치({max_consecutive}회)에 도달하여 금일 신규 매매를 전면 중단합니다."
                    )
                # 3) 💡 [추가] 당일 누적 손실 퍼센트(%) 한도 초과 셧다운
                elif TODAY_CUMULATIVE_LOSS_PCT >= max_daily_loss_pct:
                    TRADING_SHUTDOWN_TODAY = True
                    log_to_all(
                        COL_SUMM,
                        f"🚫 [SHUTDOWN] 당일 누적 손실률({TODAY_CUMULATIVE_LOSS_PCT:.2f}%)이 한도({max_daily_loss_pct}%)를 초과하여 금일 신규 매매를 전면 중단합니다."
                    )
            return True
        else:
            log_to_all(COL_SUMM, f"❌ [STOP_LOSS_FAIL] {ticker} 손절 주문 실패")
            return False

    finally:
        # 2. 성공 여부와 관계없이 플래그 안전 해제
        with STATE_LOCK:
            STOP_LOSS_IN_PROGRESS = False

# ==============================================================================
# 3. 텔레그램 대화형 명령 핸들러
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
# ==============================================================================

# 전역 변수 선언부에 BUY_DISABLED가 없다면 코드 최상단에 BUY_DISABLED = False 추가 필요

def handle_telegram_command(text, chat_id):
    global IS_ENGINE_RUNNING
    global OBSERVATION_MODE
    global TRADING_SHUTDOWN_TODAY
    global TODAY_LOSS_COUNT
    global LIVE_CONFIG
    global CURRENT_MODE
    global CURRENT_LEV
    global CURRENT_INV
    global MANUAL_PROTECTED_TICKERS
    global STOP_LOSS_COOLDOWN_UNTIL
    global TODAY_TRADE_COUNT
    global hold_timers
    global BUY_DISABLED

    parts = text.strip().split()

    if not parts:
        return

    cmd = parts[0].lower()

    log_to_file(f"📥 [TELEGRAM] 명령 수신: {text}")

    # =========================================================
    # 🔄 텔레그램 명령 수신 시 구글 시트 자동 동기화
    # =========================================================

    try:
        sync_sheet_settings()

        log_to_file(
            "🔄 [TELEGRAM] 메시지 수신에 따른 "
            "구글 시트 자동 동기화 완료"
        )

    except Exception as e:

        log_to_file(
            f"⚠️ [TELEGRAM] 메시지 수신 자동 구글 싱크 중 오류 발생: {e}"
        )

    # =========================================================
    # 현재 적용 중인 시장 모드
    # =========================================================

    mode = LIVE_CONFIG.get(
        "CURRENT_MODE",
        CURRENT_MODE
    )

    if mode not in ("KOR", "USA"):
        mode = (
            CURRENT_MODE
            if CURRENT_MODE in ("KOR", "USA")
            else "KOR"
        )

    target_lev = (
        USA_LEV
        if mode == "USA"
        else KOR_LEV
    )

    target_inv = (
        USA_INV
        if mode == "USA"
        else KOR_INV
    )

    # =========================================================
    # /help
    # =========================================================

    if cmd in ["/help", "/도움말"]:

        msg = (
            "<b>🤖 Snowball Engine 텔레그램 명령어 안내</b>\n\n"

            "• <b>/help</b> 또는 <b>/도움말</b> : 명령어 안내\n"

            "• <b>/status</b> 또는 <b>/상태</b> : "
            "시스템 현황 및 잔고 조회\n"

            "• <b>/reset</b> 또는 <b>/리셋</b> : "
            "당일 셧다운/손절횟수/보호종목 등 상태 변수 초기화\n"

            "• <b>/sync</b> 또는 <b>/싱크</b> : "
            "구글 시트 설정값 즉시 동기화\n"

            "• <b>/mode kor</b> / "
            "<b>/mode usa</b> / "
            "<b>/mode wait</b> / "
            "<b>/mode auto</b> : "
            "매매 시장 모드 변경\n"

            "• <b>/ob on</b> / <b>/ob off</b> : "
            "관망 모드 ON/OFF\n"

            "• <b>/stop</b> : "
            "자동 매매 전체 즉시 중지 "
            "(자동 매수/매도 전체 정지)\n"

            "• <b>/stop2</b> : "
            "<b>자동 신규 매수만 중지</b> "
            "(기존 포지션 관리는 계속)\n"

            "• <b>/start</b> : "
            "자동 매매 엔진 재개\n"

            "• <b>/buy lev</b> / <b>/buy inv</b> : "
            "<b>수동 대표 종목 최대(MAX) 매수</b>\n"

            "• <b>/buy [종목] [수량/max]</b> : "
            "<b>수동 지정 종목 매수</b>\n"

            "• <b>/sell</b> : "
            "<b>수동 현재 모드 보유 종목 전량 매도</b>\n"

            "• <b>/sell lev</b> / <b>/sell inv</b> : "
            "<b>수동 대표 종목 전량 매도</b>\n"

            "• <b>/sell [종목] [수량/max]</b> : "
            "<b>수동 지정 종목 매도</b>\n\n"

            "ℹ️ <b>수동 /buy /sell은 관망 모드(/ob)와 무관하게 실행됩니다.</b>"
        )

        send_telegram_message(msg)

        return

    # =========================================================
    # /reset
    # =========================================================

    elif cmd in ["/reset", "/리셋"]:

        TRADING_SHUTDOWN_TODAY = False
        BUY_DISABLED = False

        TODAY_LOSS_COUNT = 0
        TODAY_TRADE_COUNT = 0

        STOP_LOSS_COOLDOWN_UNTIL = 0

        if (
            "MANUAL_PROTECTED_TICKERS" in globals()
            and isinstance(
                MANUAL_PROTECTED_TICKERS,
                set
            )
        ):
            MANUAL_PROTECTED_TICKERS.clear()

        if (
            "hold_timers" in globals()
            and isinstance(
                hold_timers,
                dict
            )
        ):
            hold_timers.clear()

        try:

            account_balance(
                mode="ALL",
                force=True
            )

        except Exception:
            pass

        log_to_file(
            "🔄 [RESET] 텔레그램 명령으로 "
            "당일 매매/손절/매수금지 상태 및 시스템 변수 초기화 완료"
        )

        send_telegram_message(
            "🔄 <b>시스템 상태 및 내부 변수가 초기화되었습니다.</b>\n\n"

            "• 당일 셧다운: 🟢 정상 (해제)\n"
            "• 자동 신규매수 차단: 🟢 해제\n"
            "• 당일 손절 횟수: <b>0 회</b>\n"
            "• 당일 매매 횟수: <b>0 회</b>\n"
            "• 손절 유예/쿨다운: <b>초기화 완료</b>\n"
            "• 수동 매수 보호 종목: <b>초기화 완료</b>\n\n"

            "ℹ️ 관망 모드 상태는 변경하지 않습니다."
        )

        return

    # =========================================================
    # /sync
    # =========================================================

    elif cmd in ["/sync", "/싱크", "/sheet"]:

        send_telegram_message(
            "🔄 <b>구글 시트 설정 동기화를 시작합니다...</b>"
        )

        try:

            res = sync_sheet_settings()

            if isinstance(res, (dict, list)):

                sync_msg = (
                    "✅ <b>구글 시트 동기화 완료!</b>\n\n"
                )

                if isinstance(res, dict):

                    for k, v in res.items():

                        sync_msg += (
                            f"• {k}: {v}\n"
                        )

                else:

                    for item in res:

                        sync_msg += (
                            f"• {item}\n"
                        )

            elif res:

                sync_msg = (
                    f"✅ <b>구글 시트 동기화 완료!</b>\n"
                    f"{res}"
                )

            else:

                sync_msg = (
                    "✅ 구글 시트 설정값 동기화가 완료되었습니다."
                )

            send_telegram_message(sync_msg)

        except Exception as e:

            send_telegram_message(
                f"❌ <b>구글 시트 동기화 실패:</b>\n"
                f"<code>{e}</code>"
            )

        return

    # =========================================================
    # /status
    # =========================================================

    elif cmd in ["/status", "/상태"]:

        current_mode = CURRENT_MODE

        k_tot, k_cash, k_hold, u_tot, u_cash, u_hold = (
            account_balance(
                mode="ALL",
                force=True
            )
        )

        def _fmt_holdings(
            holdings,
            currency_prefix=""
        ):

            lines = []

            for tk, data in holdings.items():

                lines.append(
                    f"   └ <b>{tk}</b>: "
                    f"{data['qty']}주 "
                    f"(평단: "
                    f"{currency_prefix}"
                    f"{data['avg_price']:,.2f})"
                )

            return (
                "\n".join(lines)
                if lines
                else "   └ 보유 종목 없음"
            )

        k_h = _fmt_holdings(
            k_hold,
            "₩"
        )

        u_h = _fmt_holdings(
            u_hold,
            "$"
        )

        # -----------------------------------------------------
        # 자동 매수 상태
        # -----------------------------------------------------

        if not IS_ENGINE_RUNNING:

            buy_status_str = (
                "🔴 전체 정지 (/stop)"
            )

        elif BUY_DISABLED:

            buy_status_str = (
                "🟠 금지 (/stop2)"
            )

        elif OBSERVATION_MODE:

            buy_status_str = (
                "🟡 관망 (/ob on)"
            )

        else:

            buy_status_str = (
                "🟢 정상 작동"
            )

        market_type = LIVE_CONFIG.get(
            "CURRENT_RESOLVED_MARKET_TYPE"
        )

        if market_type == "SIDEWAYS":

            market_type_str = "🔄 SIDEWAYS"

        else:

            market_type_str = "🚀 TREND"

        msg = (

            "<b>📊 Snowball Engine 시스템 상태 보고</b>\n\n"

            f"• 매매 모드: <b>{current_mode}</b>\n"

            f"• 엔진 상태: "
            f"{'🟢 가동 중' if IS_ENGINE_RUNNING else '🔴 일시 정지'}\n"

            f"• 자동 신규매수 상태: "
            f"<b>{buy_status_str}</b>\n"

            f"• 관망 모드: "
            f"<b>{'🟢 ON' if OBSERVATION_MODE else '🔴 OFF'}</b>\n"

            f"• 장세 타입: "
            f"<b>{market_type_str}</b>\n"

            f"• 당일 셧다운: "
            f"{'🔴 발동됨 (매매불가)' if TRADING_SHUTDOWN_TODAY else '🟢 정상'}\n\n"

            "<b>🇰🇷 국내 (KOR)</b>\n"

            f"• 총 평가금: <b>₩{k_tot:,.0f}</b>\n"

            f"• 예수금: <b>₩{k_cash:,.0f}</b>\n"

            f"• 보유:\n{k_h}\n\n"

            "<b>🇺🇸 해외 (USA)</b>\n"

            f"• 총 평가금: <b>${u_tot:,.2f}</b>\n"

            f"• 외화 예수금: <b>${u_cash:,.2f}</b>\n"

            f"• 보유:\n{u_h}\n\n"

            f"• 당일 매매 횟수: "
            f"{TODAY_TRADE_COUNT} 회\n"

            f"• 당일 손절 횟수: "
            f"{TODAY_LOSS_COUNT} 회"
        )

        if (
            "hold_timers" in globals()
            and hold_timers
        ):

            msg += (
                "\n\n"
                "<b>⏳ 손절 유예 감시 중</b>\n"
            )

            now_ts = time.time()

            for tk, start_ts in hold_timers.items():

                elapsed = int(
                    now_ts - start_ts
                )

                remains = max(
                    0,
                    60 - elapsed
                )

                msg += (
                    f"• <b>{tk}</b>: "
                    f"{elapsed}초 경과 "
                    f"(남은 유예: "
                    f"{remains}초)\n"
                )

        send_telegram_message(msg)

        return

    # =========================================================
    # /mode
    # =========================================================

    elif cmd == "/mode":

        if len(parts) > 1:

            target_mode = parts[1].upper()

            if target_mode in [
                "KOR",
                "USA",
                "WAIT"
            ]:

                LIVE_CONFIG[
                    "RAW_CURRENT_MODE"
                ] = target_mode

                LIVE_CONFIG[
                    "CURRENT_MODE"
                ] = target_mode

                update_hybrid_market_mode()

                log_to_file(
                    f"🔄 [MODE] 사용자 명령어에 의해 "
                    f"매매 모드가 {target_mode}로 변경되었습니다. "
                    f"(LEV: {CURRENT_LEV} / "
                    f"INV: {CURRENT_INV})"
                )

                send_telegram_message(
                    f"✅ 매매 모드가 수동 "
                    f"[<b>{target_mode}</b>] "
                    f"모드로 변경되었습니다.\n"

                    f"• Target LEV: "
                    f"<b>{CURRENT_LEV}</b>\n"

                    f"• Target INV: "
                    f"<b>{CURRENT_INV}</b>"
                )

            elif target_mode == "AUTO":

                LIVE_CONFIG[
                    "RAW_CURRENT_MODE"
                ] = "AUTO"

                update_hybrid_market_mode()

                log_to_file(
                    f"🔄 [MODE] 사용자 명령어에 의해 "
                    f"AUTO(자동)로 전환되었습니다. "
                    f"(현재: {CURRENT_MODE})"
                )

                send_telegram_message(
                    f"🔄 매매 모드가 "
                    f"[<b>AUTO</b>]로 전환되었습니다.\n"

                    f"• 현재 판정 모드: "
                    f"<b>{CURRENT_MODE}</b>\n"

                    f"• Target LEV: "
                    f"<b>{CURRENT_LEV}</b>\n"

                    f"• Target INV: "
                    f"<b>{CURRENT_INV}</b>"
                )

            else:

                send_telegram_message(
                    "❌ 올바른 모드를 입력하세요.\n\n"
                    "/mode kor\n"
                    "/mode usa\n"
                    "/mode wait\n"
                    "/mode auto"
                )

        else:

            raw_m = LIVE_CONFIG.get(
                "RAW_CURRENT_MODE",
                LIVE_CONFIG.get(
                    "CURRENT_MODE",
                    "AUTO"
                )
            )

            send_telegram_message(
                f"ℹ️ 현재 실행 모드: "
                f"<b>{CURRENT_MODE}</b>\n"
                f"• 원본 설정 모드: "
                f"<b>{raw_m}</b>"
            )

        return


    # =========================================================
    # /ob
    #
    # ★ 관망 모드는 자동매매에만 적용
    # ★ 수동 /buy /sell에는 영향을 주지 않음
    # =========================================================

    elif cmd in (
        "/ob",
        "/observe",
        "/관망"
    ):

        # -----------------------------------------------------
        # 관망모드의 단일 원본값
        # -----------------------------------------------------

        observation_mode = get_observation_mode()

        # -----------------------------------------------------
        # 상태 조회
        # -----------------------------------------------------

        if len(parts) == 1:

            send_telegram_message(
                "👀 <b>현재 관망 모드 상태</b>\n\n"

                f"• OBSERVATION_MODE: "
                f"<b>"
                f"{'TRUE 🟢' if observation_mode else 'FALSE 🔴'}"
                f"</b>\n\n"

                f"{'⏸️ 현재 신규 자동매매를 관망합니다.'
                if observation_mode
                else '▶️ 현재 정상적으로 자동매매합니다.'}\n\n"

                "ℹ️ 수동 <b>/buy</b> / <b>/sell</b>은 "
                "관망 모드와 무관하게 실행됩니다."
            )

            return

        # -----------------------------------------------------
        # 명령어 처리
        # -----------------------------------------------------

        action = parts[1].lower().strip()

        # =====================================================
        # ON
        # =====================================================

        if action in (
            "on",
            "true",
            "1",
            "켜기",
            "켜",
            "관망"
        ):

            LIVE_CONFIG[
                "OBSERVATION_MODE"
            ] = True

            # 기존 전역 변수도 호환을 위해 동기화
            OBSERVATION_MODE = True

            log_to_file(
                "👀 [OBSERVATION] "
                "텔레그램 명령으로 관망 모드 ON "
                "(자동 신규매매만 관망)"
            )

            send_telegram_message(
                "👀 <b>관망 모드 ON</b>\n\n"

                "• OBSERVATION_MODE: "
                "<b>TRUE 🟢</b>\n"

                "• 신규 자동매매: ⏸️ 대기\n"
                "• 시장 분석: 계속 수행\n"
                "• 기존 보유 종목 관리: 계속 수행\n\n"

                "🛒 수동 <b>/buy</b>: 🟢 가능\n"
                "💰 수동 <b>/sell</b>: 🟢 가능"
            )

        # =====================================================
        # OFF
        # =====================================================

        elif action in (
            "off",
            "false",
            "0",
            "끄기",
            "꺼",
            "정상"
        ):

            LIVE_CONFIG[
                "OBSERVATION_MODE"
            ] = False

            # 기존 전역 변수도 동기화
            OBSERVATION_MODE = False

            log_to_file(
                "▶️ [OBSERVATION] "
                "텔레그램 명령으로 관망 모드 OFF "
                "(자동 신규매매 허용)"
            )

            send_telegram_message(
                "▶️ <b>관망 모드 OFF</b>\n\n"

                "• OBSERVATION_MODE: "
                "<b>FALSE 🔴</b>\n"

                "• 신규 자동매매: 🟢 허용\n"
                "• 수동 <b>/buy</b>: 🟢 가능\n"
                "• 수동 <b>/sell</b>: 🟢 가능"
            )

        # =====================================================
        # 잘못된 명령
        # =====================================================

        else:

            send_telegram_message(
                "❌ 사용법이 올바르지 않습니다.\n\n"

                "<b>/ob on</b> → 관망 모드 ON\n"
                "<b>/ob off</b> → 관망 모드 OFF\n"
                "<b>/ob</b> → 현재 상태 확인\n\n"

                "※ /ob는 수동 /buy /sell을 차단하지 않습니다."
            )

        return

    # =========================================================
    # /switch
    #
    # ★ 수동 포지션 전환
    #
    # /switch lev
    #   → 현재 보유 포지션 전량 매도
    #   → LEV 전량(MAX) 매수
    #
    # /switch inv
    #   → 현재 보유 포지션 전량 매도
    #   → INV 전량(MAX) 매수
    #
    # ★ OBSERVATION_MODE와 무관
    # ★ BUY_DISABLED와 무관
    # ★ 수동 전환이므로 자동매매 상태는 변경하지 않음
    # =========================================================
    # elif cmd == "/switch":
    elif cmd in ["/switch", "/sw"]:
        # -----------------------------------------------------
        # 인자 확인
        # -----------------------------------------------------
        if len(parts) < 2:
            send_telegram_message(
                "❌ <b>/switch 사용법</b>\n\n"
                "/switch lev → LEV로 전환\n"
                "/switch inv → INV로 전환\n\n"
                "예:\n"
                "• /switch lev\n"
                "• /switch inv"
            )
            return

        switch_arg = parts[1].lower()

        # -----------------------------------------------------
        # 현재 모드의 대표 종목 결정
        # -----------------------------------------------------
        mode = LIVE_CONFIG.get(
            "CURRENT_MODE",
            CURRENT_MODE
        )

        if mode not in ("KOR", "USA"):
            mode = (
                CURRENT_MODE
                if CURRENT_MODE in ("KOR", "USA")
                else "KOR"
            )

        target_lev = (
            USA_LEV
            if mode == "USA"
            else KOR_LEV
        )

        target_inv = (
            USA_INV
            if mode == "USA"
            else KOR_INV
        )

        # -----------------------------------------------------
        # 전환 대상 결정
        # -----------------------------------------------------
        if switch_arg in (
            "lev",
            "leverage",
            "레버리지"
        ):
            target_ticker = target_lev
            target_name = "LEV"

        elif switch_arg in (
            "inv",
            "inverse",
            "인버스"
        ):
            target_ticker = target_inv
            target_name = "INV"

        else:
            send_telegram_message(
                "❌ 전환 대상이 올바르지 않습니다.\n\n"
                "<b>/switch lev</b> → LEV\n"
                "<b>/switch inv</b> → INV"
            )
            return

        # -----------------------------------------------------
        # 수동 전환 중 손절 스레드 60초 유예
        # -----------------------------------------------------
        STOP_LOSS_COOLDOWN_UNTIL = (
            time.time() + 60
        )

        log_to_file(
            f"🔄 [TELEGRAM SWITCH] "
            f"수동 포지션 전환 시작 | "
            f"MODE={mode} | "
            f"TARGET={target_name} | "
            f"TICKER={target_ticker}"
        )

        send_telegram_message(
            f"🔄 <b>수동 포지션 전환을 시작합니다.</b>\n\n"
            f"• 시장: <b>{mode}</b>\n"
            f"• 전환 대상: <b>{target_name}</b>\n"
            f"• 매수 종목: <b>{target_ticker}</b>\n\n"
            "1️⃣ 현재 보유 포지션 전량 매도\n"
            f"2️⃣ <b>{target_ticker}</b> MAX 매수\n\n"
            "⏳ 전환 중 손절 감시: 60초 유예"
        )

        # =====================================================
        # STEP 1. 현재 보유 잔고 조회
        # =====================================================
        try:
            _, _, holdings = account_balance(
                mode=mode,
                force=True
            )

        except Exception as e:

            log_to_file(
                f"❌ [SWITCH] 잔고 조회 실패: {e}"
            )

            send_telegram_message(
                "❌ <b>포지션 전환 실패</b>\n\n"
                "잔고 조회에 실패했습니다.\n"
                f"<code>{e}</code>"
            )

            return

        # =====================================================
        # STEP 2. 현재 보유 포지션 전량 매도
        # =====================================================

        sell_results = []

        if holdings:

            send_telegram_message(
                "💰 <b>STEP 1/2</b>\n"
                "현재 보유 포지션 전량 매도를 시작합니다."
            )

            for ticker, data in list(
                holdings.items()
            ):

                try:
                    raw_qty = float(
                        data.get(
                            "qty",
                            0
                        ) or 0
                    )
                except Exception:
                    raw_qty = 0

                sell_qty = (
                    int(raw_qty)
                    if mode == "KOR"
                    else raw_qty
                )

                if sell_qty <= 0:
                    continue

                try:

                    price = fetch_current_price(
                        ticker,
                        mode=mode
                    )

                    order_price = (
                        price
                        if mode == "USA"
                        else None
                    )

                    res = execute_order(
                        ticker,
                        "SELL",
                        sell_qty,
                        order_price=order_price,
                        is_manual=True
                    )

                    sell_results.append(
                        (
                            ticker,
                            sell_qty,
                            bool(res)
                        )
                    )

                    log_to_file(
                        f"🔄 [SWITCH SELL] "
                        f"[{ticker}] "
                        f"{sell_qty}주 "
                        f"→ "
                        f"{'성공' if res else '실패'}"
                    )

                    send_telegram_message(
                        f"💰 <b>[{ticker}]</b> "
                        f"{sell_qty}주 매도 "
                        f"{'✅ 성공' if res else '❌ 실패'}"
                    )

                except Exception as e:

                    sell_results.append(
                        (
                            ticker,
                            sell_qty,
                            False
                        )
                    )

                    log_to_file(
                        f"❌ [SWITCH SELL] "
                        f"[{ticker}] "
                        f"{sell_qty}주 매도 오류: {e}"
                    )

                    send_telegram_message(
                        f"❌ <b>[{ticker}]</b> "
                        f"매도 오류\n"
                        f"<code>{e}</code>"
                    )

        else:

            send_telegram_message(
                "ℹ️ 현재 보유 포지션이 없습니다.\n"
                "바로 전환 대상 종목을 매수합니다."
            )

        # =====================================================
        # ★ 매우 중요
        #
        # 매도 실패가 하나라도 있으면
        # 반대 포지션을 바로 매수하지 않는다.
        #
        # 예:
        # LEV 48주 보유
        # → LEV 매도 실패
        # → INV 매수
        #
        # 이런 상황을 방지.
        # =====================================================

        sell_failed = any(
            not success
            for _, _, success in sell_results
        )

        if sell_failed:

            log_to_file(
                "🛑 [SWITCH] 기존 포지션 매도 실패 "
                "→ 신규 매수 중단"
            )

            send_telegram_message(
                "🛑 <b>포지션 전환을 중단했습니다.</b>\n\n"
                "기존 보유 종목 중 매도 실패가 발생했습니다.\n\n"
                "⚠️ 안전을 위해 신규 매수를 실행하지 않습니다.\n"
                f"• 목표: <b>{target_name}</b>\n"
                f"• 목표 종목: <b>{target_ticker}</b>"
            )

            return

        # =====================================================
        # STEP 1.5
        #
        # 실제 계좌 상태를 다시 확인
        # =====================================================

        try:

            time.sleep(0.5)

            _, _, holdings_after_sell = account_balance(
                mode=mode,
                force=True
            )

        except Exception as e:

            log_to_file(
                f"❌ [SWITCH] 매도 후 잔고 재조회 실패: {e}"
            )

            send_telegram_message(
                "🛑 <b>포지션 전환을 중단했습니다.</b>\n\n"
                "매도 후 계좌 상태 확인에 실패했습니다.\n"
                "안전을 위해 신규 매수를 실행하지 않습니다.\n\n"
                f"<code>{e}</code>"
            )

            return

        # -----------------------------------------------------
        # 목표 LEV / INV가 아직 남아있는지 확인
        # -----------------------------------------------------
        remaining_target_qty = 0

        try:
            remaining_target_qty = float(
                holdings_after_sell.get(
                    target_ticker,
                    {}
                ).get(
                    "qty",
                    0
                ) or 0
            )
        except Exception:
            remaining_target_qty = 0

        if remaining_target_qty > 0:

            log_to_file(
                f"🛑 [SWITCH] 기존 목표 종목 "
                f"{target_ticker} 잔량 존재 "
                f"({remaining_target_qty}) "
                f"→ 신규 MAX 매수 중단"
            )

            send_telegram_message(
                f"🛑 <b>포지션 전환을 중단했습니다.</b>\n\n"
                f"<b>[{target_ticker}]</b> 기존 잔량이 "
                f"<b>{remaining_target_qty}</b>주 남아 있습니다.\n\n"
                "⚠️ 매도 체결이 완전히 확인되지 않아 "
                "신규 MAX 매수를 실행하지 않습니다."
            )

            return

        # =====================================================
        # STEP 2. 목표 종목 MAX 매수
        # =====================================================

        send_telegram_message(
            f"🛒 <b>STEP 2/2</b>\n\n"
            f"<b>[{target_ticker}]</b> "
            f"{target_name} MAX 매수를 시작합니다."
        )

        try:

            res = execute_buy(
                target_ticker,
                is_manual=True
            )

        except Exception as e:

            log_to_file(
                f"❌ [SWITCH BUY] "
                f"[{target_ticker}] "
                f"MAX 매수 오류: {e}"
            )

            send_telegram_message(
                f"❌ <b>포지션 전환 실패</b>\n\n"
                f"기존 포지션 매도는 완료되었지만\n"
                f"<b>[{target_ticker}]</b> "
                f"MAX 매수 중 오류가 발생했습니다.\n\n"
                f"<code>{e}</code>"
            )

            return

        # =====================================================
        # 매수 성공
        # =====================================================

        if res:

            MANUAL_PROTECTED_TICKERS.add(
                target_ticker
            )

            STOP_LOSS_COOLDOWN_UNTIL = (
                time.time() + 60
            )

            log_to_file(
                f"✅ [SWITCH] 포지션 전환 완료 | "
                f"TARGET={target_name} | "
                f"TICKER={target_ticker}"
            )

            send_telegram_message(
                f"✅ <b>포지션 전환 완료</b>\n\n"
                f"🔄 전환 대상: <b>{target_name}</b>\n"
                f"🛒 매수 종목: <b>{target_ticker}</b>\n"
                f"🛒 매수 방식: <b>MAX</b>\n\n"
                "🛡️ 수동 매수 보호 적용\n"
                "• 자동 손절 제외\n"
                "• 자동 신규매수 차단과 무관\n"
                "• 관망 모드와 무관\n\n"
                "⏳ 손절 감시 유예: <b>60초</b>"
            )

        # =====================================================
        # 매수 실패
        # =====================================================

        else:

            log_to_file(
                f"❌ [SWITCH] "
                f"[{target_ticker}] MAX 매수 실패"
            )

            send_telegram_message(
                f"⚠️ <b>포지션 전환이 부분 완료되었습니다.</b>\n\n"
                "• 기존 포지션 매도: ✅ 완료\n"
                f"• <b>[{target_ticker}]</b> 매수: ❌ 실패\n\n"
                "⚠️ 현재 포지션이 없을 수 있으므로 "
                "계좌 상태를 확인하세요."
            )

        return

    # =========================================================
    # /stop
    #
    # ★ 자동매매 엔진 전체 정지
    # =========================================================

    elif cmd in [
        "/stop",
        "/중지"
    ]:

        IS_ENGINE_RUNNING = False

        log_to_file(
            "⛔ [ENGINE] 텔레그램 명령으로 "
            "자동 매매 엔진 일시 정지"
        )

        send_telegram_message(
            "⛔ <b>자동 매매 엔진이 일시 정지되었습니다.</b>\n\n"

            "• 자동 신규매수: 🔴 정지\n"
            "• 자동 포지션 관리: 🔴 정지\n\n"

            "▶️ 재개하려면 <b>/start</b>"
        )

        return

    # =========================================================
    # /stop2
    #
    # ★ 자동 신규매수만 차단
    # ★ 기존 포지션 관리는 계속
    # ★ 수동 /buy는 가능
    # =========================================================

    elif cmd in [
        "/stop2",
        "/매수중지"
    ]:

        BUY_DISABLED = True

        log_to_file(
            "🟠 [ENGINE] 텔레그램 명령으로 "
            "자동 신규 매수만 중지"
        )

        send_telegram_message(

            "🟠 <b>자동 신규 매수가 중지되었습니다.</b>\n\n"

            "• 자동 신규매수: 🔴 차단\n"
            "• 기존 포지션 관리: 🟢 계속\n\n"

            "🛒 수동 <b>/buy</b>: 🟢 가능\n"
            "💰 수동 <b>/sell</b>: 🟢 가능\n\n"

            "▶️ 자동 신규매수를 다시 허용하려면 "
            "<b>/start</b>"
        )

        return

    # =========================================================
    # /start
    #
    # ★ 자동매매 재개
    # ★ BUY_DISABLED 해제
    # ★ 기존 퀀트 방향 초기화
    # =========================================================

    elif cmd in [
        "/start",
        "/시작"
    ]:

        IS_ENGINE_RUNNING = True
        BUY_DISABLED = False
        # TRADING_SHUTDOWN_TODAY = False
        # TODAY_LOSS_COUNT = 0

        # -----------------------------------------------------
        # 퀀트 방향 초기화
        # -----------------------------------------------------

        LIVE_CONFIG[
            "KOR_TREND_DIRECTION"
        ] = "NEUTRAL"

        LIVE_CONFIG[
            "KOR_PENDING_SIGNAL"
        ] = None

        LIVE_CONFIG[
            "KOR_PENDING_COUNT"
        ] = 0

        LIVE_CONFIG[
            "LAST_CONFIRMED_SIGNAL"
        ] = None

        LIVE_CONFIG[
            "CURRENT_REQUIRED_COUNT"
        ] = 1

        # -----------------------------------------------------
        # 퀀트 분석 결과 초기화
        # -----------------------------------------------------

        LIVE_CONFIG[
            "QUANT_BULL_SCORE"
        ] = 0

        LIVE_CONFIG[
            "QUANT_BEAR_SCORE"
        ] = 0

        LIVE_CONFIG[
            "QUANT_BULL_CONFIRM"
        ] = False

        LIVE_CONFIG[
            "QUANT_BEAR_CONFIRM"
        ] = False

        LIVE_CONFIG[
            "QUANT_BB_CONFLICT_BULL"
        ] = False

        LIVE_CONFIG[
            "QUANT_BB_CONFLICT_BEAR"
        ] = False

        LIVE_CONFIG[
            "QUANT_3CANDLE_BULLISH"
        ] = False

        LIVE_CONFIG[
            "QUANT_3CANDLE_BEARISH"
        ] = False

        # -----------------------------------------------------
        # 장세 타입 초기화
        # -----------------------------------------------------

        LIVE_CONFIG[
            "CURRENT_RESOLVED_MARKET_TYPE"
        ] = None

        # -----------------------------------------------------
        # 손절 유예 초기화
        # -----------------------------------------------------

        STOP_LOSS_COOLDOWN_UNTIL = 0

        log_to_file(
            "▶️ [ENGINE/START] "
            "텔레그램 /start 수신 — "
            "자동매매 엔진 재개 및 기존 퀀트 방향 초기화"
        )

        send_telegram_message(

            "▶️ <b>자동 매매 엔진을 새로 시작합니다.</b>\n\n"

            "• 엔진: 🟢 가동\n"
            "• 자동 신규매수: 🟢 허용\n"
            "• 당일 셧다운: 🟢 해제\n"
            "• 이전 장세: 🔄 폐기\n"
            "• 이전 BULLISH/BEARISH: 🔄 초기화\n"
            "• 이전 스위칭 대기: 🔄 초기화\n\n"

            "📊 <b>현재 시장 데이터를 다시 분석하여 "
            "새로운 방향을 결정합니다.</b>\n\n"

            f"👀 관망 모드: "
            f"<b>"
            f"{'ON' if OBSERVATION_MODE else 'OFF'}"
            f"</b>"
        )

        return

    # =========================================================
    # /buy
    #
    # ★ 매우 중요
    #
    # /buy는 OBSERVATION_MODE와 무관
    # /buy는 BUY_DISABLED와도 무관
    #
    # 즉:
    #
    # /ob on  → 그래도 수동 매수 가능
    # /stop2  → 그래도 수동 매수 가능
    #
    # 단, /stop은 엔진 전체 정지 상태이므로
    # 수동 주문까지 막고 싶다면 아래 별도 조건을 추가해야 함.
    #
    # 현재 설계에서는 수동 주문을 독립적으로 허용.
    # =========================================================

    elif cmd == "/buy":

        # -----------------------------------------------------
        # 수동 매수 시 손절 스레드 60초 유예
        # -----------------------------------------------------

        STOP_LOSS_COOLDOWN_UNTIL = (
            time.time() + 60
        )

        log_to_file(
            "🛒 [TELEGRAM] 수동 매수 명령 수신 — "
            "OBSERVATION_MODE/BUY_DISABLED와 무관하게 실행"
        )

        # -----------------------------------------------------
        # 현재 모드
        # -----------------------------------------------------

        mode = LIVE_CONFIG.get(
            "CURRENT_MODE",
            CURRENT_MODE
        )

        target_lev = (
            USA_LEV
            if mode == "USA"
            else KOR_LEV
        )

        target_inv = (
            USA_INV
            if mode == "USA"
            else KOR_INV
        )

        # -----------------------------------------------------
        # 인자 확인
        # -----------------------------------------------------

        if len(parts) < 2:

            send_telegram_message(
                "❌ 사용법:\n\n"
                "/buy lev\n"
                "/buy inv\n"
                "/buy [종목코드] [수량]\n"
                "/buy [종목코드] max\n\n"
                "※ 수동 /buy는 관망 모드와 무관하게 실행됩니다."
            )

            return

        symbol_arg = parts[1].lower()

        # -----------------------------------------------------
        # 대표 종목
        # -----------------------------------------------------

        if symbol_arg in (
            "lev",
            "leverage",
            "레버리지"
        ):

            ticker = target_lev

        elif symbol_arg in (
            "inv",
            "inverse",
            "인버스"
        ):

            ticker = target_inv

        else:

            ticker = parts[1].upper()

        # -----------------------------------------------------
        # 수량
        # -----------------------------------------------------

        qty_arg = (
            parts[2].lower()
            if len(parts) >= 3
            else "max"
        )

        # =====================================================
        # MAX 매수
        # =====================================================

        if qty_arg in (
            "max",
            "최대"
        ):

            send_telegram_message(

                f"🛒 <b>[{ticker}]</b> "
                f"{mode} 모드 잔여 예수금 전량(MAX) "
                f"수동 매수 실행 중...\n\n"

                f"👀 관망 모드: "
                f"{'ON' if OBSERVATION_MODE else 'OFF'} "
                f"(수동 주문에는 영향 없음)"
            )

            try:

                res = execute_buy(
                    ticker,
                    is_manual=True
                )

            except Exception as e:

                log_to_file(
                    f"❌ [TELEGRAM BUY] "
                    f"{ticker} MAX 매수 오류: {e}"
                )

                send_telegram_message(
                    f"❌ <b>[{ticker}]</b> "
                    f"수동 MAX 매수 중 오류 발생\n"
                    f"<code>{e}</code>"
                )

                return

            if res:

                MANUAL_PROTECTED_TICKERS.add(
                    ticker
                )

                send_telegram_message(

                    f"🛒 <b>[{ticker}]</b> "
                    f"전량 매수 완료 ✅\n\n"

                    "🛡️ 수동 매수 보호 적용\n"
                    "• 자동 손절 제외\n"
                    "• 관망 모드와 무관\n"
                    "• 자동매수 차단 상태와 무관"
                )

            else:

                send_telegram_message(

                    f"🛒 <b>[{ticker}]</b> "
                    f"전량 매수 결과: ❌ 실패\n\n"

                    "※ 실제 잔고 부족 외에도 "
                    "주문 API가 실패하면 False가 반환될 수 있습니다."
                )

            return

        # =====================================================
        # 지정 수량 매수
        # =====================================================

        try:

            qty = float(qty_arg)

            if mode == "KOR":

                qty = int(qty)

        except ValueError:

            send_telegram_message(
                f"❌ 수량이 올바르지 않습니다: "
                f"{qty_arg}"
            )

            return

        if qty <= 0:

            send_telegram_message(
                f"❌ <b>[{ticker}]</b> "
                f"매수 수량은 0보다 커야 합니다."
            )

            return

        try:

            price = fetch_current_price(
                ticker,
                mode=mode
            )

            order_price = (
                price
                if mode == "USA"
                else None
            )

            res = execute_order(
                ticker,
                "BUY",
                qty,
                order_price=order_price,
                is_manual=True
            )

        except Exception as e:

            log_to_file(
                f"❌ [TELEGRAM BUY] "
                f"{ticker} {qty}주 매수 오류: {e}"
            )

            send_telegram_message(
                f"❌ <b>[{ticker}]</b> "
                f"{qty}주 수동 매수 중 오류 발생\n"
                f"<code>{e}</code>"
            )

            return

        if res:

            MANUAL_PROTECTED_TICKERS.add(
                ticker
            )

            send_telegram_message(

                f"🛒 <b>[{ticker}]</b> "
                f"{qty}주 수동 매수 성공 ✅\n\n"

                "🛡️ 자동 손절 제외/보호 적용"
            )

        else:

            send_telegram_message(

                f"🛒 <b>[{ticker}]</b> "
                f"{qty}주 수동 매수 요청: ❌ 실패"
            )

        return

    # =========================================================
    # /sell
    #
    # ★ 매우 중요
    #
    # /sell은 포지션만 매도한다.
    #
    # 절대로:
    # BUY_DISABLED = True
    #
    # 하지 않는다.
    #
    # 또한 OBSERVATION_MODE와 무관하다.
    # =========================================================

    elif cmd == "/sell":

        log_to_file(
            "💰 [TELEGRAM] 수동 매도 명령 수신 — "
            "OBSERVATION_MODE/BUY_DISABLED와 무관하게 실행"
        )

        # -----------------------------------------------------
        # 현재 모드 보유 잔고
        # -----------------------------------------------------

        try:

            _, _, holdings = account_balance(
                mode=mode,
                force=True
            )

        except Exception as e:

            log_to_file(
                f"❌ [TELEGRAM SELL] "
                f"잔고 조회 오류: {e}"
            )

            send_telegram_message(
                f"❌ 잔고 조회 실패\n"
                f"<code>{e}</code>"
            )

            return

        # =====================================================
        # /sell
        # → 현재 모드 보유 종목 전체 매도
        # =====================================================

        if len(parts) == 1:

            if not holdings:

                send_telegram_message(

                    f"⚠️ [{mode}] "
                    f"보유 중인 종목이 없습니다.\n\n"

                    "ℹ️ 자동매매 상태는 변경하지 않았습니다.\n"

                    f"• BUY_DISABLED: "
                    f"{'ON' if BUY_DISABLED else 'OFF'}\n"

                    f"• OBSERVATION_MODE: "
                    f"{'ON' if OBSERVATION_MODE else 'OFF'}"
                )

                return

            send_telegram_message(

                f"🚨 <b>[{mode}] "
                f"보유 종목 전체 수동 매도</b>\n\n"

                "포지션 전량 청산을 시작합니다.\n\n"

                "ℹ️ 자동매매 설정은 변경하지 않습니다."
            )

            for ticker, data in list(
                holdings.items()
            ):

                try:

                    raw_qty = float(
                        data.get(
                            "qty",
                            0
                        ) or 0
                    )

                except Exception:

                    raw_qty = 0

                sell_qty = (
                    int(raw_qty)
                    if mode == "KOR"
                    else raw_qty
                )

                if sell_qty <= 0:

                    continue

                try:

                    price = fetch_current_price(
                        ticker,
                        mode=mode
                    )

                    order_price = (
                        price
                        if mode == "USA"
                        else None
                    )

                    res = execute_order(
                        ticker,
                        "SELL",
                        sell_qty,
                        order_price=order_price,
                        is_manual=True
                    )

                    send_telegram_message(

                        f"💰 <b>[{ticker}]</b> "
                        f"{sell_qty}주 수동 매도: "
                        f"{'✅ 성공' if res else '❌ 실패'}"
                    )

                except Exception as e:

                    log_to_file(
                        f"❌ [TELEGRAM SELL] "
                        f"{ticker} 매도 오류: {e}"
                    )

                    send_telegram_message(

                        f"💰 <b>[{ticker}]</b> "
                        f"{sell_qty}주 매도: ❌ 오류\n"
                        f"<code>{e}</code>"
                    )

            send_telegram_message(

                "💰 <b>수동 전량 매도 처리가 끝났습니다.</b>\n\n"

                "ℹ️ 자동매매 상태는 변경하지 않았습니다.\n"

                f"• 자동 신규매수 차단: "
                f"{'🔴 ON' if BUY_DISABLED else '🟢 OFF'}\n"

                f"• 관망 모드: "
                f"{'🟡 ON' if OBSERVATION_MODE else '🟢 OFF'}\n\n"

                "※ 필요하면 자동매매는 기존 상태 그대로 계속됩니다."
            )

            return

        # =====================================================
        # /sell lev
        # /sell inv
        # /sell 종목
        # =====================================================

        symbol_arg = parts[1].lower()

        if symbol_arg in (
            "lev",
            "leverage",
            "레버리지"
        ):

            ticker = target_lev

        elif symbol_arg in (
            "inv",
            "inverse",
            "인버스"
        ):

            ticker = target_inv

        else:

            ticker = parts[1].upper()

        # =====================================================
        # 수량
        # =====================================================

        qty_arg = (
            parts[2].lower()
            if len(parts) >= 3
            else "max"
        )

        try:

            holding_qty = float(
                holdings.get(
                    ticker,
                    {}
                ).get(
                    "qty",
                    0
                ) or 0
            )

        except Exception:

            holding_qty = 0

        if holding_qty <= 0:

            send_telegram_message(

                f"⚠️ <b>[{ticker}]</b> "
                f"보유 중인 잔고가 없습니다.\n\n"

                "ℹ️ 자동매매 상태는 변경하지 않았습니다."
            )

            return

        # =====================================================
        # 전량
        # =====================================================

        if qty_arg in (
            "max",
            "전량",
            "최대"
        ):

            sell_qty = (
                int(holding_qty)
                if mode == "KOR"
                else holding_qty
            )

        # =====================================================
        # 지정 수량
        # =====================================================

        else:

            try:

                sell_qty = float(
                    qty_arg
                )

                if mode == "KOR":

                    sell_qty = int(
                        sell_qty
                    )

            except ValueError:

                send_telegram_message(
                    f"❌ 수량이 올바르지 않습니다: "
                    f"{qty_arg}"
                )

                return

        # =====================================================
        # 매도 실행
        # =====================================================

        if sell_qty <= 0:

            send_telegram_message(
                f"❌ <b>[{ticker}]</b> "
                f"매도 수량이 올바르지 않습니다."
            )

            return

        try:

            price = fetch_current_price(
                ticker,
                mode=mode
            )

            order_price = (
                price
                if mode == "USA"
                else None
            )

            res = execute_order(
                ticker,
                "SELL",
                sell_qty,
                order_price=order_price,
                is_manual=True
            )

        except Exception as e:

            log_to_file(
                f"❌ [TELEGRAM SELL] "
                f"{ticker} {sell_qty}주 매도 오류: {e}"
            )

            send_telegram_message(
                f"❌ <b>[{ticker}]</b> "
                f"수동 매도 중 오류 발생\n"
                f"<code>{e}</code>"
            )

            return

        send_telegram_message(

            f"💰 <b>[{ticker}]</b> "
            f"{sell_qty}주 수동 매도: "
            f"{'✅ 성공' if res else '❌ 실패'}\n\n"

            "ℹ️ 자동매매 상태는 변경하지 않았습니다."
        )

        return

    # =========================================================
    # 알 수 없는 명령어
    # =========================================================

    else:

        if cmd.startswith("/"):

            send_telegram_message(

                f"❌ <b>알 수 없는 명령어입니다:</b> "
                f"<code>{cmd}</code>\n\n"

                "💡 사용 가능한 명령어를 확인하려면 "
                "<b>/help</b>를 입력하세요."
            )

        return


# ==============================================================================
def telegram_command_thread():
    log_to_file("📱 [TELEGRAM] 대화형 폴링 멀티스레드 가동 시작")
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

# ==============================================================================

# =============================================================
# [V11.1] Adaptive 5 Pattern Learning Engine
# =============================================================
#
# 핵심
# -------------------------------------------------------------
# 1. 장 시작부터 즉시 학습
# 2. 20분 대기 없음
# 3. 종목별 독립 학습
#    - KODEX200
#    - SOXL
# 4. V / 역V 후보 발생
# 5. 후보 이후 최대 5개 봉을 관찰
# 6. "2봉 상승 후 다시 무너짐" 같은 실패 패턴 저장
# 7. 과거 유사 패턴의 성공/실패율 계산
# 8. 실패율이 높은 패턴은 SWITCH 억제
# 9. 장기적으로 유사 패턴을 약 5개 대표 패턴으로 압축
# 10. 당일 학습 + 최근 1개월 학습 병행
#
# =============================================================


# =============================================================
# 0. 패턴 DB 파일
# =============================================================

PATTERN_DB_FILE = os.path.join(
    os.path.dirname(
        os.path.abspath(__file__)
    ),
    "quant_v11_pattern_db.json"
)


# =============================================================
# 1. 기본 설정
# =============================================================

V11_PATTERN_CONFIG = {

    # 최근 분석 봉
    "WINDOW": 10,

    # 극점 이후 확인
    "CONFIRM_BARS": 2,

    # 후보 발생 후 결과 관찰
    "OUTCOME_BARS": 5,

    # 성공으로 판단할 최소 추가 움직임
    "SUCCESS_MOVE_PERCENT": 0.15,

    # 실패로 판단할 역방향 움직임
    "FAILURE_MOVE_PERCENT": 0.10,

    # 유사 패턴 거리
    "PATTERN_DISTANCE": 0.35,

    # 최소 과거样本 수
    "MIN_PATTERN_SAMPLES": 3,

    # 실패율이 이 이상이면 SWITCH 억제
    "FAILURE_BLOCK_RATE": 0.65,

    # 최대代表 패턴
    "MAX_REPRESENTATIVE_PATTERNS": 5,

    # 기본 반전
    "BASE_REVERSAL": 0.15,

    # 기본 파동
    "BASE_WAVE": 0.30,

    # 최대 학습 영향
    "MAX_LEARNING_WEIGHT": 0.80,
}


# =============================================================
# 2. 패턴 DB 로드
# =============================================================

def _v11_load_pattern_db():

    try:

        if not os.path.exists(PATTERN_DB_FILE):

            return {
                "version": "V11.1",
                "patterns": {}
            }

        with open(
            PATTERN_DB_FILE,
            "r",
            encoding="utf-8"
        ) as f:

            data = json.load(f)

        if not isinstance(data, dict):

            raise ValueError(
                "패턴 DB 형식 오류"
            )

        if "patterns" not in data:

            data["patterns"] = {}

        return data

    except Exception as e:

        log_to_file(
            f"⚠️ [V11.1] 패턴 DB 로드 실패: {e}"
        )

        return {
            "version": "V11.1",
            "patterns": {}
        }


# =============================================================
# 3. 패턴 DB 저장
# =============================================================

def _v11_save_pattern_db(db):

    try:

        tmp_file = (
            PATTERN_DB_FILE
            + ".tmp"
        )

        with open(
            tmp_file,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                db,
                f,
                ensure_ascii=False,
                indent=2
            )

        os.replace(
            tmp_file,
            PATTERN_DB_FILE
        )

    except Exception as e:

        log_to_file(
            f"⚠️ [V11.1] 패턴 DB 저장 실패: {e}"
        )


# =============================================================
# 4. 안전한 숫자
# =============================================================

def _v11_safe_float(
    value,
    default=0.0
):

    try:

        value = float(value)

        if math.isfinite(value):

            return value

    except Exception:

        pass

    return default


# =============================================================
# 5. 종목명
# =============================================================

def _v11_get_symbol():

    candidates = [

        LIVE_CONFIG.get(
            "CURRENT_TICKER"
        ),

        LIVE_CONFIG.get(
            "CURRENT_SYMBOL"
        ),

        LIVE_CONFIG.get(
            "TICKER"
        ),

        LIVE_CONFIG.get(
            "SYMBOL"
        ),

        LIVE_CONFIG.get(
            "CURRENT_CODE"
        ),

        LIVE_CONFIG.get(
            "STOCK_CODE"
        ),

        LIVE_CONFIG.get(
            "TRADING_TICKER"
        ),

        LIVE_CONFIG.get(
            "TARGET_TICKER"
        ),
    ]

    for item in candidates:

        if item is not None:

            text = str(
                item
            ).strip().upper()

            if text:

                return text

    return ""


# =============================================================
# 6. 시장별 기본 변동성
# =============================================================

def _v11_get_volatility(symbol):

    if symbol == "SOXL":

        return (
            1.50,
            "SOXL"
        )

    if symbol in (
        "069500",
        "KODEX200",
        "KODEX 200",
        "KODEX200 ETF"
    ):

        return (
            1.00,
            "KODEX200"
        )

    current_mode = str(
        LIVE_CONFIG.get(
            "MODE",
            LIVE_CONFIG.get(
                "CURRENT_MODE",
                ""
            )
        )
    ).strip().upper()

    if current_mode == "USA":

        return (
            1.50,
            "USA/UNKNOWN"
        )

    return (
        1.00,
        "KOR/UNKNOWN"
    )


# =============================================================
# 7. 현재 방향
# =============================================================

def _v11_get_direction():

    signal = str(
        LIVE_CONFIG.get(
            "KOR_TREND_DIRECTION",
            "NEUTRAL"
        )
    ).strip().upper()

    if signal not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        signal = "NEUTRAL"

    return signal


# =============================================================
# 8. 패턴 특징 벡터
# =============================================================

def _v11_make_feature(
    direction,
    left_move,
    reversal_move,
    wave_move,
    confirm1_move,
    confirm2_move
):

    return [

        round(
            _v11_safe_float(
                left_move
            ),
            4
        ),

        round(
            _v11_safe_float(
                reversal_move
            ),
            4
        ),

        round(
            _v11_safe_float(
                wave_move
            ),
            4
        ),

        round(
            _v11_safe_float(
                confirm1_move
            ),
            4
        ),

        round(
            _v11_safe_float(
                confirm2_move
            ),
            4
        ),

    ]


# =============================================================
# 9. 패턴 거리
# =============================================================

def _v11_pattern_distance(
    a,
    b
):

    if not a or not b:

        return 999.0

    length = min(
        len(a),
        len(b)
    )

    if length == 0:

        return 999.0

    total = 0.0

    for i in range(length):

        x = _v11_safe_float(
            a[i]
        )

        y = _v11_safe_float(
            b[i]
        )

        # 지나치게 큰 차이 방지
        denominator = max(
            abs(x),
            abs(y),
            0.05
        )

        total += (
            abs(x - y)
            / denominator
        )

    return (
        total
        / length
    )


# =============================================================
# 10. 대표 패턴 찾기
# =============================================================

def _v11_find_similar_pattern(
    db,
    symbol,
    direction,
    feature
):

    key = str(
        symbol
    ).replace(
        " ",
        "_"
    ).replace(
        "/",
        "_"
    )

    pattern_list = (
        db
        .setdefault(
            "patterns",
            {}
        )
        .setdefault(
            key,
            []
        )
    )

    best = None
    best_distance = 999.0

    for pattern in pattern_list:

        if pattern.get(
            "direction"
        ) != direction:

            continue

        old_feature = pattern.get(
            "feature",
            []
        )

        distance = _v11_pattern_distance(
            feature,
            old_feature
        )

        if (
            distance
            < best_distance
        ):

            best_distance = distance
            best = pattern

    if (
        best is not None
        and best_distance
        <= V11_PATTERN_CONFIG[
            "PATTERN_DISTANCE"
        ]
    ):

        return (
            best,
            best_distance
        )

    return (
        None,
        best_distance
    )


# =============================================================
# 11. 후보 등록
# =============================================================

def _v11_register_candidate(
    symbol,
    direction,
    feature,
    candidate_price,
    low_price,
    high_price
):

    pending = LIVE_CONFIG.get(
        "QUANT_V11_PENDING"
    )

    # 이미 관찰 중이면 새 후보 등록 금지
    if isinstance(
        pending,
        dict
    ):

        if pending.get(
            "active",
            False
        ):

            return False

    pending = {

        "active": True,

        "symbol": symbol,

        "direction": direction,

        "feature": feature,

        "candidate_price":
            candidate_price,

        "extreme_price":
            (
                low_price
                if direction == "BULLISH"
                else high_price
            ),

        "bars_seen": 0,

        "prices": [
            candidate_price
        ],

        "created_at":
            datetime.now().isoformat(),

    }

    LIVE_CONFIG[
        "QUANT_V11_PENDING"
    ] = pending

    log_to_file(
        f"🧠 [V11.1 후보 등록] "
        f"{symbol} "
        f"| 방향={direction} "
        f"| 가격={candidate_price:.4f} "
        f"| 이후 5봉 결과 관찰 시작"
    )

    return True


# =============================================================
# 12. 후보 결과 판정
# =============================================================

def _v11_observe_pending(
    current_price
):

    pending = LIVE_CONFIG.get(
        "QUANT_V11_PENDING"
    )

    if not isinstance(
        pending,
        dict
    ):

        return None

    if not pending.get(
        "active",
        False
    ):

        return None

    current_price = _v11_safe_float(
        current_price
    )

    if current_price <= 0:

        return None

    pending[
        "bars_seen"
    ] = int(
        pending.get(
            "bars_seen",
            0
        )
    ) + 1

    prices = pending.setdefault(
        "prices",
        []
    )

    prices.append(
        current_price
    )

    direction = pending.get(
        "direction"
    )

    candidate_price = _v11_safe_float(
        pending.get(
            "candidate_price"
        )
    )

    if candidate_price <= 0:

        pending["active"] = False

        return None

    move_pct = 0.0

    if direction == "BULLISH":

        move_pct = (
            (
                current_price
                - candidate_price
            )
            / candidate_price
            * 100.0
        )

    elif direction == "BEARISH":

        move_pct = (
            (
                candidate_price
                - current_price
            )
            / candidate_price
            * 100.0
        )

    # ---------------------------------------------------------
    # 성공
    # ---------------------------------------------------------

    if (
        move_pct
        >= V11_PATTERN_CONFIG[
            "SUCCESS_MOVE_PERCENT"
        ]
    ):

        return _v11_finish_pending(
            "SUCCESS",
            move_pct
        )

    # ---------------------------------------------------------
    # 실패
    # ---------------------------------------------------------

    if (
        move_pct
        <= -V11_PATTERN_CONFIG[
            "FAILURE_MOVE_PERCENT"
        ]
    ):

        return _v11_finish_pending(
            "FAILURE",
            move_pct
        )

    # ---------------------------------------------------------
    # 5봉까지 애매하면 NEUTRAL
    # ---------------------------------------------------------

    if (
        pending[
            "bars_seen"
        ]
        >= V11_PATTERN_CONFIG[
            "OUTCOME_BARS"
        ]
    ):

        return _v11_finish_pending(
            "NEUTRAL",
            move_pct
        )

    LIVE_CONFIG[
        "QUANT_V11_PENDING"
    ] = pending

    return None


# =============================================================
# 13. 후보 결과 저장
# =============================================================

def _v11_finish_pending(
    outcome,
    move_pct
):

    pending = LIVE_CONFIG.get(
        "QUANT_V11_PENDING"
    )

    if not isinstance(
        pending,
        dict
    ):

        return None

    symbol = pending.get(
        "symbol",
        "UNKNOWN"
    )

    direction = pending.get(
        "direction",
        "NEUTRAL"
    )

    feature = pending.get(
        "feature",
        []
    )

    db = _v11_load_pattern_db()

    pattern, distance = (
        _v11_find_similar_pattern(
            db,
            symbol,
            direction,
            feature
        )
    )

    if pattern is None:

        key = str(
            symbol
        ).replace(
            " ",
            "_"
        ).replace(
            "/",
            "_"
        )

        pattern_list = (
            db
            .setdefault(
                "patterns",
                {}
            )
            .setdefault(
                key,
                []
            )
        )

        pattern = {

            "pattern_id":
                f"P{len(pattern_list)+1:03d}",

            "direction":
                direction,

            "feature":
                feature,

            "samples":
                0,

            "success":
                0,

            "failure":
                0,

            "neutral":
                0,

            "total":
                0,

            "created_at":
                datetime.now().isoformat(),

            "updated_at":
                datetime.now().isoformat(),

        }

        pattern_list.append(
            pattern
        )

    # ---------------------------------------------------------
    # 결과 누적
    # ---------------------------------------------------------

    pattern[
        "total"
    ] = int(
        pattern.get(
            "total",
            0
        )
    ) + 1

    if outcome == "SUCCESS":

        pattern[
            "success"
        ] = int(
            pattern.get(
                "success",
                0
            )
        ) + 1

    elif outcome == "FAILURE":

        pattern[
            "failure"
        ] = int(
            pattern.get(
                "failure",
                0
            )
        ) + 1

    else:

        pattern[
            "neutral"
        ] = int(
            pattern.get(
                "neutral",
                0
            )
        ) + 1

    pattern[
        "updated_at"
    ] = datetime.now().isoformat()

    _v11_save_pattern_db(
        db
    )

    total = int(
        pattern.get(
            "total",
            0
        )
    )

    failure = int(
        pattern.get(
            "failure",
            0
        )
    )

    failure_rate = (
        failure / total
        if total > 0
        else 0.0
    )

    # ---------------------------------------------------------
    # 로그
    # ---------------------------------------------------------

    log_to_file(
        f"📚 [V11.1 PATTERN LEARN] "
        f"{symbol} "
        f"| {direction} "
        f"| 결과={outcome} "
        f"| 변화={move_pct:.3f}% "
        f"| 패턴={pattern.get('pattern_id')} "
        f"| 샘플={total} "
        f"| 성공={pattern.get('success', 0)} "
        f"| 실패={failure} "
        f"| 실패율={failure_rate:.1%}"
    )

    # ---------------------------------------------------------
    # 현재 관찰 종료
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "QUANT_V11_PENDING"
    ] = None

    LIVE_CONFIG[
        "QUANT_V11_LAST_OUTCOME"
    ] = outcome

    LIVE_CONFIG[
        "QUANT_V11_LAST_PATTERN_ID"
    ] = pattern.get(
        "pattern_id"
    )

    LIVE_CONFIG[
        "QUANT_V11_LAST_FAILURE_RATE"
    ] = failure_rate

    return outcome


# =============================================================
# 14. 현재 패턴 과거 실패율 조회
# =============================================================

def _v11_get_pattern_risk(
    symbol,
    direction,
    feature
):

    db = _v11_load_pattern_db()

    pattern, distance = (
        _v11_find_similar_pattern(
            db,
            symbol,
            direction,
            feature
        )
    )

    if pattern is None:

        return {

            "found": False,

            "failure_rate": 0.0,

            "success_rate": 0.0,

            "samples": 0,

            "pattern_id": None,

            "distance":
                distance,

            "blocked": False,

        }

    total = int(
        pattern.get(
            "total",
            0
        )
    )

    success = int(
        pattern.get(
            "success",
            0
        )
    )

    failure = int(
        pattern.get(
            "failure",
            0
        )
    )

    if total > 0:

        failure_rate = (
            failure
            / total
        )

        success_rate = (
            success
            / total
        )

    else:

        failure_rate = 0.0
        success_rate = 0.0

    blocked = (
        total
        >= V11_PATTERN_CONFIG[
            "MIN_PATTERN_SAMPLES"
        ]
        and failure_rate
        >= V11_PATTERN_CONFIG[
            "FAILURE_BLOCK_RATE"
        ]
    )

    return {

        "found": True,

        "failure_rate":
            failure_rate,

        "success_rate":
            success_rate,

        "samples":
            total,

        "pattern_id":
            pattern.get(
                "pattern_id"
            ),

        "distance":
            distance,

        "blocked":
            blocked,

    }


# =============================================================
# 15. 대표 5개 패턴 압축
# =============================================================

def _v11_build_representative_patterns():

    db = _v11_load_pattern_db()

    representative = {}

    for symbol, patterns in (
        db.get(
            "patterns",
            {}
        ).items()
    ):

        # 샘플이 많은 패턴 우선
        valid = sorted(
            patterns,
            key=lambda x:
                int(
                    x.get(
                        "total",
                        0
                    )
                ),
            reverse=True
        )

        selected = []

        for pattern in valid:

            if len(selected) >= (
                V11_PATTERN_CONFIG[
                    "MAX_REPRESENTATIVE_PATTERNS"
                ]
            ):

                break

            feature = pattern.get(
                "feature",
                []
            )

            too_similar = False

            for existing in selected:

                distance = (
                    _v11_pattern_distance(
                        feature,
                        existing.get(
                            "feature",
                            []
                        )
                    )
                )

                if distance <= (
                    V11_PATTERN_CONFIG[
                        "PATTERN_DISTANCE"
                    ]
                    * 0.65
                ):

                    too_similar = True

                    break

            if not too_similar:

                selected.append(
                    pattern
                )

        representative[
            symbol
        ] = selected

    db[
        "representative_patterns"
    ] = representative

    db[
        "representative_updated_at"
    ] = datetime.now().isoformat()

    _v11_save_pattern_db(
        db
    )

    return representative


# =============================================================
# 16. 대표 패턴 정보
# =============================================================

def _v11_representative_count(
    symbol
):

    db = _v11_load_pattern_db()

    representative = db.get(
        "representative_patterns",
        {}
    )

    return len(
        representative.get(
            symbol,
            []
        )
    )


# =============================================================
# 17. MASTER QUANT ENGINE
# =============================================================
# ==============================================================================
# [V11.1] Adaptive 5 Pattern Learning Database
# ==============================================================================

QUANT_V11_DB_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "quant_v11_pattern.db"
)

QUANT_V11_DB_LOCK = None

try:
    import threading
    QUANT_V11_DB_LOCK = threading.Lock()
except Exception:
    QUANT_V11_DB_LOCK = None


def _quant_v11_db_execute(
    sql,
    params=(),
    fetch=False,
    many=False
):
    """
    V11.1 SQLite 공통 처리
    """

    if QUANT_V11_DB_LOCK is not None:
        QUANT_V11_DB_LOCK.acquire()

    conn = None

    try:

        conn = sqlite3.connect(
            QUANT_V11_DB_PATH,
            timeout=10,
            check_same_thread=False
        )

        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")

        cur = conn.cursor()

        if many:
            cur.executemany(sql, params)
        else:
            cur.execute(sql, params)

        result = None

        if fetch:
            result = cur.fetchall()

        conn.commit()

        return result

    except Exception as e:

        try:
            log_to_file(
                f"⚠️ [V11.1 DB] 오류: {e}"
            )
        except Exception:
            pass

        return None

    finally:

        try:
            if conn is not None:
                conn.close()
        except Exception:
            pass

        if QUANT_V11_DB_LOCK is not None:
            try:
                QUANT_V11_DB_LOCK.release()
            except Exception:
                pass


def init_quant_v11_database():

    """
    =========================================================
    V11.1 학습 DB 초기화
    =========================================================

    저장 내용
    ---------------------------------------------------------
    pattern_centers
        종목별 5개 패턴 중심점

    pattern_events
        실제 발생한 반전 후보

    pending_events
        아직 결과를 확인하지 못한 후보

    daily_profiles
        당일 변동성 PROFILE

    =========================================================
    """

    _quant_v11_db_execute(
        """
        CREATE TABLE IF NOT EXISTS pattern_centers (

            symbol TEXT NOT NULL,
            pattern_id INTEGER NOT NULL,

            centroid TEXT NOT NULL,

            sample_count INTEGER DEFAULT 0,

            success_count INTEGER DEFAULT 0,
            failure_count INTEGER DEFAULT 0,

            score REAL DEFAULT 0.50,

            last_seen TEXT,

            PRIMARY KEY (
                symbol,
                pattern_id
            )
        )
        """
    )

    _quant_v11_db_execute(
        """
        CREATE TABLE IF NOT EXISTS pattern_events (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            symbol TEXT NOT NULL,

            event_key TEXT UNIQUE,

            event_time TEXT,

            pattern_id INTEGER,

            direction TEXT,

            rebound_pct REAL DEFAULT 0,

            wave_pct REAL DEFAULT 0,

            volatility REAL DEFAULT 0,

            confidence REAL DEFAULT 0.0,

            outcome TEXT DEFAULT 'PENDING',

            future_return_pct REAL DEFAULT 0,

            created_at TEXT
        )
        """
    )

    _quant_v11_db_execute(
        """
        CREATE TABLE IF NOT EXISTS pending_events (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            symbol TEXT NOT NULL,

            event_key TEXT UNIQUE,

            event_time TEXT,

            pattern_id INTEGER,

            direction TEXT,

            reference_price REAL,

            rebound_pct REAL,

            wave_pct REAL,

            confirmation_price REAL,

            future_bars INTEGER DEFAULT 5,

            created_at TEXT
        )
        """
    )

    _quant_v11_db_execute(
        """
        CREATE TABLE IF NOT EXISTS daily_profiles (

            symbol TEXT NOT NULL,

            trade_date TEXT NOT NULL,

            avg_1m_move REAL DEFAULT 0,

            median_1m_move REAL DEFAULT 0,

            max_1m_move REAL DEFAULT 0,

            sample_count INTEGER DEFAULT 0,

            updated_at TEXT,

            PRIMARY KEY (
                symbol,
                trade_date
            )
        )
        """
    )


def cleanup_quant_v11_database():

    """
    35일보다 오래된 학습 데이터 제거.
    """

    cutoff = (
        datetime.now()
        - timedelta(days=35)
    ).isoformat()

    _quant_v11_db_execute(
        """
        DELETE FROM pattern_events
        WHERE created_at < ?
        """,
        (cutoff,)
    )

    _quant_v11_db_execute(
        """
        DELETE FROM pending_events
        WHERE created_at < ?
        """,
        (cutoff,)
    )

    _quant_v11_db_execute(
        """
        DELETE FROM daily_profiles
        WHERE updated_at < ?
        """,
        (cutoff,)
    )


def _quant_v11_normalize_shape(values):

    """
    가격 배열을 첫 가격 기준 변화율로 정규화.

    예:
        100, 99.5, 99, 99.5, 100
    ->
        0, -0.5, -1.0, -0.5, 0
    """

    if not values:
        return []

    try:

        base = float(values[0])

        if base <= 0:
            return []

        return [
            round(
                (
                    float(v)
                    / base
                    - 1.0
                )
                * 100.0,
                4
            )
            for v in values
        ]

    except Exception:

        return []


def _quant_v11_make_feature_vector(closes):

    """
    =========================================================
    10봉을 5개 구간으로 압축
    =========================================================

    10개 가격
       ↓
    5개 구간 평균
       ↓
    첫 가격 기준 % 변화

    패턴 비교가 너무 세밀해지지 않도록
    5개의 숫자로 단순화.
    """

    try:

        values = [
            float(x)
            for x in closes
        ]

    except Exception:

        return []

    if len(values) < 10:
        return []

    normalized = _quant_v11_normalize_shape(
        values[-10:]
    )

    if len(normalized) != 10:
        return []

    feature = []

    groups = [
        normalized[0:2],
        normalized[2:4],
        normalized[4:6],
        normalized[6:8],
        normalized[8:10]
    ]

    for group in groups:

        if group:
            feature.append(
                round(
                    sum(group) / len(group),
                    4
                )
            )
        else:
            feature.append(0.0)

    return feature


def _quant_v11_distance(a, b):

    if not a or not b:
        return 999999.0

    if len(a) != len(b):
        return 999999.0

    try:

        return math.sqrt(
            sum(
                (
                    float(x) - float(y)
                ) ** 2
                for x, y in zip(a, b)
            )
        )

    except Exception:

        return 999999.0


def _quant_v11_get_pattern_centers(symbol):

    rows = _quant_v11_db_execute(
        """
        SELECT
            pattern_id,
            centroid,
            sample_count,
            success_count,
            failure_count,
            score
        FROM pattern_centers
        WHERE symbol = ?
        ORDER BY pattern_id
        """,
        (symbol,),
        fetch=True
    )

    centers = {}

    if rows:

        for row in rows:

            try:

                centers[int(row[0])] = {
                    "centroid": json.loads(row[1]),
                    "sample_count": int(row[2] or 0),
                    "success_count": int(row[3] or 0),
                    "failure_count": int(row[4] or 0),
                    "score": float(row[5] or 0.50)
                }

            except Exception:
                continue

    return centers


def _quant_v11_find_pattern(
    symbol,
    feature
):

    """
    =========================================================
    Adaptive 5 Pattern

    아직 5개가 만들어지지 않았으면
    새로운 패턴 생성.

    5개가 모두 존재하면
    가장 가까운 패턴에 배정.
    =========================================================
    """

    centers = _quant_v11_get_pattern_centers(
        symbol
    )

    # ------------------------------------------------------
    # 첫 5개까지는 새로운 패턴 생성
    # ------------------------------------------------------

    for pattern_id in range(1, 6):

        if pattern_id not in centers:

            now = datetime.now().isoformat()

            _quant_v11_db_execute(
                """
                INSERT OR IGNORE INTO pattern_centers
                (
                    symbol,
                    pattern_id,
                    centroid,
                    sample_count,
                    success_count,
                    failure_count,
                    score,
                    last_seen
                )
                VALUES (?, ?, ?, 0, 0, 0, 0.50, ?)
                """,
                (
                    symbol,
                    pattern_id,
                    json.dumps(
                        feature,
                        ensure_ascii=False
                    ),
                    now
                )
            )

            return pattern_id, 0.0, 0.50

    # ------------------------------------------------------
    # 기존 5개 중 가장 가까운 패턴
    # ------------------------------------------------------

    best_id = None
    best_distance = 999999.0
    best_score = 0.50

    for pattern_id, data in centers.items():

        distance = _quant_v11_distance(
            feature,
            data["centroid"]
        )

        if distance < best_distance:

            best_distance = distance
            best_id = pattern_id
            best_score = data["score"]

    return (
        best_id,
        best_distance,
        best_score
    )


def _quant_v11_update_centroid(
    symbol,
    pattern_id,
    feature
):

    """
    온라인 학습.

    기존 중심점과 새로운 패턴을
    조금씩 섞어서 업데이트.
    """

    centers = _quant_v11_get_pattern_centers(
        symbol
    )

    data = centers.get(pattern_id)

    if data is None:
        return

    old_centroid = data["centroid"]

    sample_count = int(
        data["sample_count"]
    )

    if not old_centroid:

        new_centroid = feature

    else:

        # 학습이 진행될수록 천천히 변화
        alpha = 1.0 / max(
            2,
            sample_count + 1
        )

        new_centroid = []

        for old, new in zip(
            old_centroid,
            feature
        ):

            new_centroid.append(
                round(
                    old
                    + alpha * (
                        new - old
                    ),
                    4
                )
            )

    now = datetime.now().isoformat()

    _quant_v11_db_execute(
        """
        UPDATE pattern_centers
        SET
            centroid = ?,
            sample_count = sample_count + 1,
            last_seen = ?
        WHERE
            symbol = ?
            AND pattern_id = ?
        """,
        (
            json.dumps(
                new_centroid,
                ensure_ascii=False
            ),
            now,
            symbol,
            pattern_id
        )
    )


def _quant_v11_update_pattern_result(
    symbol,
    pattern_id,
    outcome
):

    """
    성공 / 실패 결과를 패턴에 반영.
    """

    centers = _quant_v11_get_pattern_centers(
        symbol
    )

    data = centers.get(pattern_id)

    if data is None:
        return

    success = int(
        data["success_count"]
    )

    failure = int(
        data["failure_count"]
    )

    if outcome == "SUCCESS":
        success += 1

    elif outcome == "FAILURE":
        failure += 1

    total = success + failure

    if total > 0:

        raw_score = (
            success
            / total
        )

        # 샘플이 너무 적을 때는 50% 쪽으로 보정
        reliability = min(
            1.0,
            total / 10.0
        )

        score = (
            0.50 * (1.0 - reliability)
            +
            raw_score * reliability
        )

    else:

        score = 0.50

    _quant_v11_db_execute(
        """
        UPDATE pattern_centers
        SET
            success_count = ?,
            failure_count = ?,
            score = ?
        WHERE
            symbol = ?
            AND pattern_id = ?
        """,
        (
            success,
            failure,
            score,
            symbol,
            pattern_id
        )
    )


def _quant_v11_make_event_key(
    symbol,
    event_time,
    direction
):

    return (
        f"{symbol}|"
        f"{event_time}|"
        f"{direction}"
    )


def _quant_v11_register_pending(
    symbol,
    event_key,
    event_time,
    pattern_id,
    direction,
    reference_price,
    rebound_pct,
    wave_pct,
    confirmation_price
):

    """
    반전 후보 발생.

    아직 성공/실패를 판단하지 않는다.
    이후 5개 봉을 기다린다.
    """

    now = datetime.now().isoformat()

    _quant_v11_db_execute(
        """
        INSERT OR IGNORE INTO pending_events
        (
            symbol,
            event_key,
            event_time,
            pattern_id,
            direction,
            reference_price,
            rebound_pct,
            wave_pct,
            confirmation_price,
            future_bars,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 5, ?)
        """,
        (
            symbol,
            event_key,
            event_time,
            pattern_id,
            direction,
            reference_price,
            rebound_pct,
            wave_pct,
            confirmation_price,
            now
        )
    )


def _quant_v11_finalize_pending(
    symbol,
    closes
):

    """
    =========================================================
    pending 후보의 결과 확인

    +5봉 후 방향이 어떻게 되었는지 판단.
    =========================================================
    """

    if len(closes) < 6:
        return

    rows = _quant_v11_db_execute(
        """
        SELECT
            id,
            event_key,
            event_time,
            pattern_id,
            direction,
            reference_price,
            confirmation_price
        FROM pending_events
        WHERE symbol = ?
        ORDER BY id ASC
        LIMIT 30
        """,
        (symbol,),
        fetch=True
    )

    if not rows:
        return

    # ------------------------------------------------------
    # 현재 가격
    # ------------------------------------------------------

    current_price = float(
        closes.iloc[-1]
    )

    for row in rows:

        try:

            pending_id = int(row[0])
            event_key = str(row[1])
            event_time = str(row[2])
            pattern_id = int(row[3])
            direction = str(row[4]).upper()
            reference_price = float(row[5])
            confirmation_price = float(row[6])

        except Exception:

            continue

        if reference_price <= 0:
            continue

        # --------------------------------------------------
        # 현재까지의 결과
        # --------------------------------------------------

        future_return_pct = (
            (
                current_price
                - confirmation_price
            )
            / confirmation_price
            * 100.0
        )

        outcome = None

        # ==================================================
        # BULLISH 후보
        # ==================================================

        if direction == "BULLISH":

            # ----------------------------------------------
            # 반등 이후 다시 크게 무너짐
            # ----------------------------------------------

            if future_return_pct <= -0.12:

                outcome = "FAILURE"

            elif future_return_pct >= 0.12:

                outcome = "SUCCESS"

        # ==================================================
        # BEARISH 후보
        # ==================================================

        elif direction == "BEARISH":

            # ----------------------------------------------
            # 하락 이후 다시 크게 상승
            # ----------------------------------------------

            if future_return_pct >= 0.12:

                outcome = "FAILURE"

            elif future_return_pct <= -0.12:

                outcome = "SUCCESS"

        # --------------------------------------------------
        # 아직 결과가 애매하면 보류
        # --------------------------------------------------

        if outcome is None:
            continue

        # --------------------------------------------------
        # event 기록
        # --------------------------------------------------

        now = datetime.now().isoformat()

        _quant_v11_db_execute(
            """
            INSERT OR IGNORE INTO pattern_events
            (
                symbol,
                event_key,
                event_time,
                pattern_id,
                direction,
                rebound_pct,
                wave_pct,
                volatility,
                confidence,
                outcome,
                future_return_pct,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, 0, 0, 0, 0, ?, ?, ?)
            """,
            (
                symbol,
                event_key,
                event_time,
                pattern_id,
                direction,
                outcome,
                future_return_pct,
                now
            )
        )

        # --------------------------------------------------
        # 패턴 성공/실패 학습
        # --------------------------------------------------

        _quant_v11_update_pattern_result(
            symbol,
            pattern_id,
            outcome
        )

        # --------------------------------------------------
        # pending 제거
        # --------------------------------------------------

        _quant_v11_db_execute(
            """
            DELETE FROM pending_events
            WHERE id = ?
            """,
            (pending_id,)
        )

        try:

            log_to_file(
                f"🧠 [V11.1 LEARNING] "
                f"{symbol} "
                f"| Pattern={pattern_id} "
                f"| {direction} "
                f"| 결과={outcome} "
                f"| 미래수익={future_return_pct:.3f}%"
            )

        except Exception:
            pass


def _quant_v11_get_pattern_score(
    symbol,
    pattern_id
):

    rows = _quant_v11_db_execute(
        """
        SELECT
            score,
            sample_count,
            success_count,
            failure_count
        FROM pattern_centers
        WHERE
            symbol = ?
            AND pattern_id = ?
        """,
        (
            symbol,
            pattern_id
        ),
        fetch=True
    )

    if not rows:
        return {
            "score": 0.50,
            "samples": 0,
            "success": 0,
            "failure": 0
        }

    row = rows[0]

    return {
        "score": float(row[0] or 0.50),
        "samples": int(row[1] or 0),
        "success": int(row[2] or 0),
        "failure": int(row[3] or 0)
    }


# DB는 프로그램 시작 시 한 번 초기화
try:
    init_quant_v11_database()
except Exception as e:
    try:
        log_to_file(
            f"⚠️ [V11.1 DB INIT] {e}"
        )
    except Exception:
        pass
# ==============================================================================  
def check_market_time():
    """
    =========================================================
    [시장 시간 검사 - FINAL]
    =========================================================

    핵심 원칙
    ---------------------------------------------------------
    1. CURRENT_MODE는 update_hybrid_market_mode()가 결정
    2. KOR / USA 모드 자체가 정상적으로 결정되었다면
       일반적인 시장시간 검사를 다시 하지 않는다.
    3. 단, 장마감 임박 청산은 반드시 검사한다.
    4. WAIT만 매매 차단한다.

    ★ 중요
    ---------------------------------------------------------
    CURRENT_MODE=USA이면
    KST가 몇 시인지와 관계없이 USA 매매를 허용한다.

    따라서 예:
        KST 14:44
        NY 01:44
        CURRENT_MODE=USA

    → USA 매매 허용

    =========================================================
    """

    try:

        # =====================================================
        # 1. 현재 모드
        # =====================================================

        mode = LIVE_CONFIG.get(
            "CURRENT_MODE",
            CURRENT_MODE
        )

        mode = str(
            mode or ""
        ).upper().strip()

        # =====================================================
        # 2. 현재 시간
        # =====================================================

        now_kst = datetime.now(
            zoneinfo.ZoneInfo("Asia/Seoul")
        )

        now_ny = datetime.now(
            zoneinfo.ZoneInfo("America/New_York")
        )

        kst_str = now_kst.strftime("%H%M")
        ny_str = now_ny.strftime("%H%M")

        # =====================================================
        # 3. 디버그 로그
        # =====================================================

        log_to_file(
            f"🕒 [MARKET_TIME] "
            f"mode={mode} "
            f"| KST={now_kst.strftime('%H:%M:%S')} "
            f"| NY={now_ny.strftime('%H:%M:%S')} "
            f"| LIVE_MODE={LIVE_CONFIG.get('CURRENT_MODE')} "
            f"| GLOBAL_MODE={CURRENT_MODE}"
        )

        # =====================================================
        # 4. WAIT
        #
        # ★ WAIT일 때만 매매 차단
        # =====================================================

        if mode == "WAIT":

            log_to_file(
                f"⏸️ [MARKET_TIME] "
                f"mode=WAIT "
                f"| KST={kst_str} "
                f"| NY={ny_str} "
                f"→ 매매 차단"
            )

            return False

        # =====================================================
        # 5. KOR
        #
        # ★ KOR 모드가 결정되었다면
        #    정상 매매시간 검사는 생략
        #
        # 단, 장마감 청산은 유지
        # =====================================================

        if mode == "KOR":

            # -------------------------------------------------
            # 국내장 마감 임박
            # -------------------------------------------------

            if "1520" <= kst_str <= "1530":

                if not LIVE_CONFIG.get(
                    "MARKET_CLOSE_DONE",
                    False
                ):

                    log_to_all(
                        COL_SUMM,
                        "⏰ [장마감 청산] "
                        "국내장 마감 임박 "
                        "(15:20~15:30) "
                        "→ 보유 포지션 전량 청산 개시"
                    )

                    success = (
                        close_all_positions_at_market_close()
                    )

                    if success:

                        LIVE_CONFIG[
                            "MARKET_CLOSE_DONE"
                        ] = True

                return False

            # -------------------------------------------------
            # ★ 정상 KOR 매매
            #
            # 시간 외 여부를 여기서 다시 검사하지 않는다.
            # -------------------------------------------------

            LIVE_CONFIG[
                "MARKET_CLOSE_DONE"
            ] = False

            log_to_file(
                f"✅ [KOR_MARKET_TIME] "
                f"KST={now_kst.strftime('%H:%M:%S')} "
                f"→ KOR 매매 허용 "
                f"| MODE={mode}"
            )

            return True

        # =====================================================
        # 6. USA
        #
        # ★ 핵심
        #
        # USA 모드가 결정되었다면
        # KST/NY 시간 때문에 매매를 막지 않는다.
        #
        # 단, 미국장 마감 청산은 유지
        # =====================================================

        if mode == "USA":

            # -------------------------------------------------
            # 미국장 마감 임박
            #
            # 15:45 ~ 16:00 ET
            # -------------------------------------------------

            if "1545" <= ny_str <= "1600":

                if not LIVE_CONFIG.get(
                    "MARKET_CLOSE_DONE",
                    False
                ):

                    log_to_all(
                        COL_SUMM,
                        f"⏰ [장마감 청산] "
                        f"미국장 마감 임박 "
                        f"(뉴욕 {now_ny.strftime('%H:%M')}) "
                        f"→ 보유 포지션 전량 청산 개시"
                    )

                    success = (
                        close_all_positions_at_market_close()
                    )

                    if success:

                        LIVE_CONFIG[
                            "MARKET_CLOSE_DONE"
                        ] = True

                return False

            # -------------------------------------------------
            # ★★★★★ 핵심 ★★★★★
            #
            # USA 정상 매매
            #
            # NY 01:44 같은 시간이어도
            # CURRENT_MODE=USA이면 통과시킨다.
            # -------------------------------------------------

            LIVE_CONFIG[
                "MARKET_CLOSE_DONE"
            ] = False

            log_to_file(
                f"✅ [USA_MARKET_TIME] "
                f"KST={now_kst.strftime('%H:%M:%S')} "
                f"| NY={now_ny.strftime('%H:%M:%S')} "
                f"→ USA 매매 허용 "
                f"| CURRENT_MODE=USA "
                f"| 시간검사 생략"
            )

            return True

        # =====================================================
        # 7. 알 수 없는 모드
        # =====================================================

        log_to_file(
            f"⚠️ [MARKET_TIME] "
            f"알 수 없는 MODE={mode} "
            f"→ 매매 차단"
        )

        return False

    except Exception as e:

        log_to_file(
            f"❌ [MARKET_TIME] "
            f"시장시간 검사 오류 "
            f"| {e}"
        )

        return False

# ==============================================================================

def master_quant_engine(
    df: pd.DataFrame,
    mode: str = "KOR"
) -> dict:
    """
    =========================================================
    [MASTER QUANT ENGINE]
    =========================================================

    역할
    ---------------------------------------------------------
    KOR
        → kor_quant_engine()
        → KODEX 200 ↔ KODEX 인버스 FAST DIRECT SWITCH

    USA
        → usa_quant_engine()
        → 기존 USA 퀀트 엔진

    핵심 원칙
    ---------------------------------------------------------
    1. master_quant_engine()은 시장별 엔진을 호출만 한다.
    2. 실제 FAST DIRECT SWITCH 판단은
       kor_quant_engine()에서 수행한다.
    3. KOR 엔진이 반환하는 모든 상태값은 그대로 유지한다.
    4. 공통 상위 키인 TREND_DIRECTION만 추가한다.
    5. KOR의 실제 주문 신호
       KOR_ACTUAL_SWITCH
       KOR_NEW_ENTRY
       KOR_ORDER_SIGNAL
       KOR_SWITCH_FROM
       KOR_SWITCH_TO
       등을 변경하지 않는다.
    =========================================================
    """

    # =========================================================
    # 1. MODE 정리
    # =========================================================

    mode = str(
        mode or "KOR"
    ).strip().upper()

    # =========================================================
    # 2. KOR
    # =========================================================

    if mode in (
        "KOR",
        "KR",
        "KOREA"
    ):

        try:

            result = kor_quant_engine(df)

        except Exception as e:

            error_reason = (
                f"❌ [MASTER/KOR] "
                f"kor_quant_engine 오류 | {e}"
            )

            log_to_file(error_reason)

            return {
                "MARKET_STATE": "FAST_SCALPER_KOR",
                "KOR_HOLDING_DIRECTION": LIVE_CONFIG.get(
                    "KOR_HOLDING_DIRECTION",
                    "NEUTRAL"
                ),
                "KOR_TREND_DIRECTION": "NEUTRAL",
                "KOR_FINAL_DIRECTION": "NEUTRAL",
                "KOR_QUANT_DIRECTION": "NEUTRAL",

                "TREND_DIRECTION": "NEUTRAL",

                "BULL_SCORE": 0,
                "BEAR_SCORE": 0,

                "KOR_BULL_SCORE": 0,
                "KOR_BEAR_SCORE": 0,
                "KOR_BULL_TOTAL": 0,
                "KOR_BEAR_TOTAL": 0,

                "KOR_BULL_CONFIRM": False,
                "KOR_BEAR_CONFIRM": False,
                "KOR_DIRECTION_CONFLICT": False,

                "KOR_ACTUAL_SWITCH": False,
                "KOR_NEW_ENTRY": False,
                "KOR_ORDER_SIGNAL": False,

                "KOR_SWITCH_FROM": None,
                "KOR_SWITCH_TO": None,

                "KOR_QUANT_REASON": error_reason,
                "REASON": error_reason,
            }

        # =====================================================
        # 2-1. 반환값 안전성
        # =====================================================

        if not isinstance(result, dict):
            result = {}

        # =====================================================
        # 2-2. KOR 방향
        #
        # kor_quant_engine()에서 이미
        #
        # KOR_QUANT_DIRECTION
        # KOR_TREND_DIRECTION
        # KOR_FINAL_DIRECTION
        #
        # 을 계산한다.
        #
        # 우선순위:
        # KOR_FINAL_DIRECTION
        # → KOR_TREND_DIRECTION
        # → KOR_QUANT_DIRECTION
        # → TREND_DIRECTION
        # =====================================================

        signal = result.get(
            "KOR_FINAL_DIRECTION",
            result.get(
                "KOR_TREND_DIRECTION",
                result.get(
                    "KOR_QUANT_DIRECTION",
                    result.get(
                        "TREND_DIRECTION",
                        "NEUTRAL"
                    )
                )
            )
        )

        signal = str(
            signal or "NEUTRAL"
        ).strip().upper()

        if signal not in (
            "BULLISH",
            "BEARISH",
            "NEUTRAL"
        ):
            signal = "NEUTRAL"

        # =====================================================
        # 2-3. 공통 방향 키
        # =====================================================

        result["TREND_DIRECTION"] = signal

        # =====================================================
        # 2-4. FAST DIRECT SWITCH 상태 보존
        #
        # 절대로 여기서 새로 판단하지 않는다.
        #
        # 실제 판단은 kor_quant_engine()에서 끝난 상태다.
        # =====================================================

        result["KOR_ACTUAL_SWITCH"] = bool(
            result.get(
                "KOR_ACTUAL_SWITCH",
                False
            )
        )

        result["KOR_NEW_ENTRY"] = bool(
            result.get(
                "KOR_NEW_ENTRY",
                False
            )
        )

        result["KOR_ORDER_SIGNAL"] = bool(
            result.get(
                "KOR_ORDER_SIGNAL",
                False
            )
        )

        result["KOR_SWITCH_FROM"] = result.get(
            "KOR_SWITCH_FROM",
            None
        )

        result["KOR_SWITCH_TO"] = result.get(
            "KOR_SWITCH_TO",
            None
        )

        # =====================================================
        # 2-5. LIVE_CONFIG와 결과 불일치 방지
        #
        # kor_quant_engine()에서 계산한 값을 그대로 유지한다.
        # =====================================================

        result["KOR_ACTUAL_SWITCH"] = bool(
            result["KOR_ACTUAL_SWITCH"]
        )

        result["KOR_NEW_ENTRY"] = bool(
            result["KOR_NEW_ENTRY"]
        )

        result["KOR_ORDER_SIGNAL"] = bool(
            result["KOR_ORDER_SIGNAL"]
        )

        # =====================================================
        # 2-6. FAST DIRECT SWITCH 로그
        #
        # 실제 스위칭이 발생한 경우에만 표시
        # =====================================================

        if result["KOR_ACTUAL_SWITCH"]:

            log_to_file(
                f"🚨 [MASTER] "
                f"KOR FAST DIRECT SWITCH "
                f"| {result.get('KOR_SWITCH_FROM')} "
                f"→ {result.get('KOR_SWITCH_TO')} "
                f"| BULL={result.get('KOR_BULL_SCORE', 0)} "
                f"| BEAR={result.get('KOR_BEAR_SCORE', 0)} "
                f"| ORDER_SIGNAL=True"
            )

        elif result["KOR_NEW_ENTRY"]:

            log_to_file(
                f"🚀 [MASTER] "
                f"KOR FAST NEW ENTRY "
                f"| NEUTRAL "
                f"→ {result.get('KOR_SWITCH_TO', signal)} "
                f"| ORDER_SIGNAL=True"
            )

        return result

    # =========================================================
    # 3. USA
    # =========================================================

    elif mode in (
        "USA",
        "US",
        "USA_PREMARKET",
        "USA_MARKET"
    ):

        try:

            result = usa_quant_engine(df)

        except Exception as e:

            error_reason = (
                f"❌ [MASTER/USA] "
                f"usa_quant_engine 오류 | {e}"
            )

            log_to_file(error_reason)

            return {
                "MARKET_STATE": "USA",
                "USA_TREND_DIRECTION": "NEUTRAL",
                "TREND_DIRECTION": "NEUTRAL",
                "REASON": error_reason,
            }

        # =====================================================
        # 3-1. 반환값 안전성
        # =====================================================

        if not isinstance(result, dict):
            result = {}

        # =====================================================
        # 3-2. USA 방향
        # =====================================================

        signal = result.get(
            "USA_TREND_DIRECTION",
            result.get(
                "TREND_DIRECTION",
                "NEUTRAL"
            )
        )

        signal = str(
            signal or "NEUTRAL"
        ).strip().upper()

        if signal not in (
            "BULLISH",
            "BEARISH",
            "NEUTRAL"
        ):
            signal = "NEUTRAL"

        # =====================================================
        # 3-3. 공통 방향
        # =====================================================

        result["TREND_DIRECTION"] = signal

        return result

    # =========================================================
    # 4. 알 수 없는 MODE
    # =========================================================

    else:

        reason = (
            f"⚠️ [MASTER] "
            f"알 수 없는 시장 모드: {mode}"
        )

        log_to_file(reason)

        return {
            "MARKET_STATE": "UNKNOWN",

            "TREND_DIRECTION": "NEUTRAL",

            "KOR_TREND_DIRECTION": "NEUTRAL",
            "KOR_FINAL_DIRECTION": "NEUTRAL",
            "KOR_QUANT_DIRECTION": "NEUTRAL",

            "KOR_ACTUAL_SWITCH": False,
            "KOR_NEW_ENTRY": False,
            "KOR_ORDER_SIGNAL": False,

            "KOR_SWITCH_FROM": None,
            "KOR_SWITCH_TO": None,

            "REASON": reason,
        }
    
# ==============================================================================    


def kor_quant_engine(df: pd.DataFrame) -> dict:
    """
    =========================================================
    [KOR STABLE FAST SCALPER QUANT ENGINE - V2]
    KODEX 200 ↔ KODEX 인버스 전용

    ★ 핵심 구조
    ---------------------------------------------------------
    1. KOR_TREND_DIRECTION
       → 현재 시장의 실제 방향
       → 보유 방향과 독립
       → 시장 변화에 즉시 반응

    2. KOR_QUANT_DIRECTION
       → 실제 매매 판단 방향
       → 반대 방향 연속 확인 필요
       → 핑퐁 스위칭 방지

    3. KOR_HOLDING_DIRECTION
       → 실제 계좌 보유 방향
       → 이 함수에서는 절대 변경하지 않음
       → 주문 성공 후 data_thread / 주문 로직에서 변경

    4. KOR_FINAL_DIRECTION
       → 최종 매매 방향
       → 실제 SWITCH / NEW ENTRY 발생시에만 변경

    ★ 안정화
    ---------------------------------------------------------
    - 실제 1분봉 기준 상태 관리
    - 같은 1분봉 반복 호출 시 count 증가 금지
    - stck_cntg_hour는 분 단위로 정규화
    - 최소 보유 봉수
    - 반대 방향 3개 완성봉 확인
    - 신규 진입 2개 완성봉 확인
    - BREAK 하나만으로 스위칭 금지
    - 약한 반대 신호는 pending을 바로 제거하지 않음

    ★ 중요
    ---------------------------------------------------------
    TREND_DIRECTION ≠ HOLDING_DIRECTION

    시장이 BULLISH → BEARISH로 바뀌면
        KOR_TREND_DIRECTION = BEARISH

    하지만 3봉 확인 전에는
        KOR_HOLDING_DIRECTION = BULLISH
        KOR_QUANT_DIRECTION   = BULLISH

    따라서 시장 방향은 빠르게 감지하고
    실제 매매는 천천히 변경한다.
    =========================================================
    """

    # =========================================================
    # 0. 설정
    # =========================================================

    try:
        min_1m_pct = abs(float(
            LIVE_CONFIG.get(
                "KOR_MIN_1M_PERCENT",
                0.12
            )
        ))
    except Exception:
        min_1m_pct = 0.12

    try:
        min_5m_pct = abs(float(
            LIVE_CONFIG.get(
                "KOR_MIN_5M_PERCENT",
                0.15
            )
        ))
    except Exception:
        min_5m_pct = 0.15

    min_1m_pct = max(0.01, min_1m_pct)
    min_5m_pct = max(0.01, min_5m_pct)

    # ---------------------------------------------------------
    # 최소 보유 봉
    # ---------------------------------------------------------

    try:
        min_hold_bars = int(
            LIVE_CONFIG.get(
                "KOR_MIN_HOLD_BARS",
                5
            )
        )
    except Exception:
        min_hold_bars = 5

    min_hold_bars = max(1, min_hold_bars)

    # ---------------------------------------------------------
    # 스위칭 확인 봉
    # ---------------------------------------------------------

    try:
        switch_confirm_bars = int(
            LIVE_CONFIG.get(
                "KOR_SWITCH_CONFIRM_BARS",
                3
            )
        )
    except Exception:
        switch_confirm_bars = 3

    switch_confirm_bars = max(
        2,
        switch_confirm_bars
    )

    # ---------------------------------------------------------
    # 신규 진입 확인 봉
    # ---------------------------------------------------------

    try:
        entry_confirm_bars = int(
            LIVE_CONFIG.get(
                "KOR_ENTRY_CONFIRM_BARS",
                2
            )
        )
    except Exception:
        entry_confirm_bars = 2

    entry_confirm_bars = max(
        1,
        entry_confirm_bars
    )

    # ---------------------------------------------------------
    # NEUTRAL 최소 유지
    # ---------------------------------------------------------

    try:
        min_neutral_bars = int(
            LIVE_CONFIG.get(
                "KOR_MIN_NEUTRAL_BARS",
                3
            )
        )
    except Exception:
        min_neutral_bars = 3

    min_neutral_bars = max(
        1,
        min_neutral_bars
    )

    # =========================================================
    # 1. 빈 결과
    # =========================================================

    def _empty_result(reason):

        # ★ 중요
        # HOLDING_DIRECTION은 여기서 변경하지 않는다.

        LIVE_CONFIG["KOR_ACTUAL_SWITCH"] = False
        LIVE_CONFIG["KOR_NEW_ENTRY"] = False
        LIVE_CONFIG["KOR_ORDER_SIGNAL"] = False

        LIVE_CONFIG["KOR_SWITCH_FROM"] = None
        LIVE_CONFIG["KOR_SWITCH_TO"] = None

        LIVE_CONFIG["KOR_QUANT_DIRECTION"] = (
            LIVE_CONFIG.get(
                "KOR_HOLDING_DIRECTION",
                "NEUTRAL"
            )
        )

        LIVE_CONFIG["KOR_TREND_DIRECTION"] = "NEUTRAL"

        LIVE_CONFIG["KOR_FINAL_DIRECTION"] = (
            LIVE_CONFIG.get(
                "KOR_HOLDING_DIRECTION",
                "NEUTRAL"
            )
        )

        LIVE_CONFIG["KOR_QUANT_REASON"] = reason

        LIVE_CONFIG["KOR_PENDING_SIGNAL"] = None
        LIVE_CONFIG["KOR_PENDING_COUNT"] = 0
        LIVE_CONFIG["KOR_CURRENT_REQUIRED_COUNT"] = 1

        return {
            "MARKET_STATE": "FAST_SCALPER_KOR",

            "KOR_HOLDING_DIRECTION":
                LIVE_CONFIG.get(
                    "KOR_HOLDING_DIRECTION",
                    "NEUTRAL"
                ),

            "KOR_TREND_DIRECTION":
                "NEUTRAL",

            "KOR_FINAL_DIRECTION":
                LIVE_CONFIG.get(
                    "KOR_HOLDING_DIRECTION",
                    "NEUTRAL"
                ),

            "KOR_QUANT_DIRECTION":
                LIVE_CONFIG.get(
                    "KOR_HOLDING_DIRECTION",
                    "NEUTRAL"
                ),

            "TREND_DIRECTION":
                "NEUTRAL",

            "BULL_SCORE": 0,
            "BEAR_SCORE": 0,

            "KOR_BULL_SCORE": 0,
            "KOR_BEAR_SCORE": 0,

            "KOR_BULL_TOTAL": 0,
            "KOR_BEAR_TOTAL": 0,

            "KOR_BULL_CONFIRM": False,
            "KOR_BEAR_CONFIRM": False,

            "KOR_DIRECTION_CONFLICT": False,

            "KOR_PENDING_SIGNAL": None,
            "KOR_PENDING_COUNT": 0,
            "KOR_CURRENT_REQUIRED_COUNT": 1,

            "KOR_ACTUAL_SWITCH": False,
            "KOR_NEW_ENTRY": False,
            "KOR_ORDER_SIGNAL": False,

            "KOR_SWITCH_FROM": None,
            "KOR_SWITCH_TO": None,

            "KOR_QUANT_REASON": reason,
            "REASON": reason,
        }

    # =========================================================
    # 2. 데이터 검사
    # =========================================================

    if df is None or not isinstance(df, pd.DataFrame):

        return _empty_result(
            "⚠️ [KOR STABLE] 시장 데이터 없음"
        )

    if len(df) < 10:

        return _empty_result(
            f"⚠️ [KOR STABLE] 데이터 부족 | bars={len(df)}"
        )

    # =========================================================
    # 3. 가격 컬럼
    # =========================================================

    price_col = next(
        (
            c for c in [
                "stck_prpr",
                "close",
                "Close",
                "종가"
            ]
            if c in df.columns
        ),
        None
    )

    if price_col is None:

        return _empty_result(
            "⚠️ [KOR STABLE] 종가 컬럼 없음"
        )

    # =========================================================
    # 4. 데이터 정리
    # =========================================================

    work_df = df.copy()

    work_df[price_col] = pd.to_numeric(
        work_df[price_col],
        errors="coerce"
    )

    work_df = work_df.dropna(
        subset=[price_col]
    ).reset_index(drop=True)

    closes = work_df[price_col]

    if len(closes) < 10:

        return _empty_result(
            f"⚠️ [KOR STABLE] 유효 데이터 부족 | bars={len(closes)}"
        )

    # =========================================================
    # 5. 실제 보유 방향
    # =========================================================

    holding_direction = str(
        LIVE_CONFIG.get(
            "KOR_HOLDING_DIRECTION",
            "NEUTRAL"
        )
    ).strip().upper()

    if holding_direction not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        holding_direction = "NEUTRAL"

    # ★ 절대 여기서 반대 방향으로 변경하지 않는다.

    LIVE_CONFIG[
        "KOR_HOLDING_DIRECTION"
    ] = holding_direction

    # =========================================================
    # 6. ★ 실제 1분봉 ID 생성
    #
    # stck_cntg_hour가
    #
    # 093101
    # 093115
    # 093132
    #
    # 처럼 초 단위까지 들어오면
    # 같은 09:31 봉으로 취급한다.
    # =========================================================

    time_col = next(
        (
            c for c in [
                "timestamp",
                "datetime",
                "date",
                "time",
                "stck_cntg_hour"
            ]
            if c in work_df.columns
        ),
        None
    )

    current_bar_id = None

    if time_col is not None:

        raw_time = work_df[
            time_col
        ].iloc[-1]

        try:

            # -------------------------------------------------
            # Timestamp / datetime 타입
            # -------------------------------------------------

            if isinstance(
                raw_time,
                (pd.Timestamp, datetime)
            ):

                ts = pd.Timestamp(raw_time)

                current_bar_id = (
                    ts.strftime("%Y%m%d%H%M")
                )

            else:

                raw = str(
                    raw_time
                ).strip()

                # -------------------------------------------------
                # YYYYMMDDHHMMSS
                # -------------------------------------------------

                digits = "".join(
                    ch for ch in raw
                    if ch.isdigit()
                )

                if len(digits) >= 14:

                    current_bar_id = (
                        digits[:12]
                    )

                # -------------------------------------------------
                # HHMMSS / HHMM
                # -------------------------------------------------

                elif len(digits) >= 6:

                    current_bar_id = (
                        digits[:4]
                    )

                elif len(digits) >= 4:

                    current_bar_id = (
                        digits[:4]
                    )

                else:

                    current_bar_id = raw

        except Exception:

            current_bar_id = str(
                raw_time
            )

    # ---------------------------------------------------------
    # timestamp가 없으면 index
    # ---------------------------------------------------------

    if not current_bar_id:

        current_bar_id = str(
            work_df.index[-1]
        )

    previous_bar_id = LIVE_CONFIG.get(
        "KOR_LAST_BAR_ID"
    )

    is_new_bar = (
        previous_bar_id != current_bar_id
    )

    # =========================================================
    # 7. 봉 카운터
    # =========================================================

    if is_new_bar:

        LIVE_CONFIG[
            "KOR_LAST_BAR_ID"
        ] = current_bar_id

        old_bars = int(
            LIVE_CONFIG.get(
                "KOR_BARS_SINCE_SWITCH",
                999
            )
        )

        # 최초 실행에서 999가 계속 유지되는 것을 방지
        if old_bars >= 999:

            old_bars = min_hold_bars

        LIVE_CONFIG[
            "KOR_BARS_SINCE_SWITCH"
        ] = old_bars + 1

    bars_since_last_switch = int(
        LIVE_CONFIG.get(
            "KOR_BARS_SINCE_SWITCH",
            999
        )
    )

    # =========================================================
    # 8. NEUTRAL 봉 카운터
    # =========================================================

    if holding_direction == "NEUTRAL":

        if is_new_bar:

            old_neutral = int(
                LIVE_CONFIG.get(
                    "KOR_BARS_SINCE_NEUTRAL",
                    999
                )
            )

            if old_neutral >= 999:

                old_neutral = min_neutral_bars

            LIVE_CONFIG[
                "KOR_BARS_SINCE_NEUTRAL"
            ] = old_neutral + 1

    else:

        LIVE_CONFIG[
            "KOR_BARS_SINCE_NEUTRAL"
        ] = 0

    bars_since_neutral = int(
        LIVE_CONFIG.get(
            "KOR_BARS_SINCE_NEUTRAL",
            999
        )
    )

    # =========================================================
    # 9. 현재가
    # =========================================================

    c_now = float(
        closes.iloc[-1]
    )

    # =========================================================
    # 10. 변화율
    # =========================================================

    def _pct_change(n):

        if len(closes) <= n:

            return 0.0

        old = float(
            closes.iloc[-(n + 1)]
        )

        if old == 0:

            return 0.0

        return (
            (c_now - old) / old
        ) * 100.0

    change_1m = _pct_change(1)
    change_5m = _pct_change(5)

    # =========================================================
    # 11. MA5
    # =========================================================

    ma5 = float(
        closes.iloc[-5:].mean()
    )

    if len(closes) >= 10:

        ma5_prev = float(
            closes.iloc[-10:-5].mean()
        )

    else:

        ma5_prev = ma5

    ma5_rising = (
        ma5 > ma5_prev
    )

    ma5_falling = (
        ma5 < ma5_prev
    )

    bullish_ma = (
        c_now > ma5
        and ma5_rising
    )

    bearish_ma = (
        c_now < ma5
        and ma5_falling
    )

    # =========================================================
    # 12. BB 중심선
    # =========================================================

    try:

        bb_period = int(
            LIVE_CONFIG.get(
                "BB_PERIOD",
                20
            )
        )

    except Exception:

        bb_period = 20

    bb_period = max(
        5,
        bb_period
    )

    if len(closes) >= bb_period + 1:

        bb_series = closes.rolling(
            bb_period
        ).mean()

        bb_mid = float(
            bb_series.iloc[-1]
        )

        bb_mid_prev = float(
            bb_series.iloc[-2]
        )

        bb_mid_rising = (
            bb_mid > bb_mid_prev
        )

        bb_mid_falling = (
            bb_mid < bb_mid_prev
        )

        bullish_bb = (
            c_now > bb_mid
            and bb_mid_rising
        )

        bearish_bb = (
            c_now < bb_mid
            and bb_mid_falling
        )

    else:

        bb_mid = c_now
        bb_mid_prev = c_now

        bb_mid_rising = False
        bb_mid_falling = False

        bullish_bb = False
        bearish_bb = False

    # =========================================================
    # 13. Trendline BREAK
    # =========================================================

    try:

        trend_state = check_trendline_and_break(
            work_df,
            price_col
        )

    except Exception as e:

        trend_state = "NONE"

        log_to_file(
            f"⚠️ [KOR STABLE] BREAK 분석 실패: {e}"
        )

    trend_state = str(
        trend_state or "NONE"
    ).strip().upper()

    break_up = (
        trend_state == "BREAK_ABOVE"
    )

    break_down = (
        trend_state == "BREAK_BELOW"
    )

    # =========================================================
    # 14. 방향 신호
    # =========================================================

    bullish_1m = (
        change_1m >= min_1m_pct
    )

    bearish_1m = (
        change_1m <= -min_1m_pct
    )

    bullish_5m = (
        change_5m >= min_5m_pct
    )

    bearish_5m = (
        change_5m <= -min_5m_pct
    )

    # =========================================================
    # 15. 점수
    # =========================================================

    bull_score = (
        int(bullish_1m)
        + int(bullish_5m)
        + int(bullish_ma)
        + int(bullish_bb)
    )

    bear_score = (
        int(bearish_1m)
        + int(bearish_5m)
        + int(bearish_ma)
        + int(bearish_bb)
    )

    bull_total = (
        bull_score
        + int(break_up)
    )

    bear_total = (
        bear_score
        + int(break_down)
    )

    # =========================================================
    # 16. 방향 충돌
    # =========================================================

    direction_conflict = (
        bull_score >= 2
        and bear_score >= 2
        and not break_up
        and not break_down
    )

    # =========================================================
    # 17. 기본 확인
    # =========================================================

    bull_confirm = (
        bull_score >= 3
        and bull_score > bear_score
        and not direction_conflict
    ) or (
        break_up
        and bull_score >= 2
        and bull_score > bear_score
    )

    bear_confirm = (
        bear_score >= 3
        and bear_score > bull_score
        and not direction_conflict
    ) or (
        break_down
        and bear_score >= 2
        and bear_score > bull_score
    )

    # =========================================================
    # 18. 빠른 반전
    # =========================================================

    fast_bull_reversal = (
        bullish_1m
        and (
            bullish_5m
            or bullish_ma
        )
        and bull_score >= 2
    )

    fast_bear_reversal = (
        bearish_1m
        and (
            bearish_5m
            or bearish_ma
        )
        and bear_score >= 2
    )

    # =========================================================
    # 19. 강한 반전
    # =========================================================

    strong_bull_reversal = (
        bull_score >= 3
        and bull_score >= bear_score + 1
    ) or (
        break_up
        and bull_score >= 3
    )

    strong_bear_reversal = (
        bear_score >= 3
        and bear_score >= bull_score + 1
    ) or (
        break_down
        and bear_score >= 3
    )

    # =========================================================
    # 20. ★ RAW TREND DIRECTION
    #
    # 여기서부터 HOLDING_DIRECTION과 완전히 분리
    #
    # 이 값은 "현재 시장이 어디로 움직이는가"만 판단한다.
    #
    # 따라서 실제 보유가 BULLISH여도
    # 시장이 BEARISH로 돌아서면
    #
    # KOR_TREND_DIRECTION = BEARISH
    #
    # 가 된다.
    # =========================================================

    trend_direction = "NEUTRAL"

    # 강한 방향
    if (
        strong_bull_reversal
        and not direction_conflict
    ):

        trend_direction = "BULLISH"

    elif (
        strong_bear_reversal
        and not direction_conflict
    ):

        trend_direction = "BEARISH"

    # 일반 방향
    elif (
        bull_score >= 3
        and bull_score > bear_score
        and not direction_conflict
    ):

        trend_direction = "BULLISH"

    elif (
        bear_score >= 3
        and bear_score > bull_score
        and not direction_conflict
    ):

        trend_direction = "BEARISH"

    # BREAK + 최소 방향 확인
    elif (
        break_up
        and bull_score >= 2
        and bull_score >= bear_score
        and not direction_conflict
    ):

        trend_direction = "BULLISH"

    elif (
        break_down
        and bear_score >= 2
        and bear_score >= bull_score
        and not direction_conflict
    ):

        trend_direction = "BEARISH"

    # ---------------------------------------------------------
    # ★ TREND_DIRECTION은 여기서 즉시 저장
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_TREND_DIRECTION"
    ] = trend_direction

    # =========================================================
    # 21. 후보 방향
    #
    # 실제 스위칭 후보
    # =========================================================

    candidate_direction = trend_direction

    # =========================================================
    # 22. Pending 확인 관리
    #
    # ★ 같은 1분봉에서는 증가하지 않는다.
    # =========================================================

    pending_signal = LIVE_CONFIG.get(
        "KOR_PENDING_SIGNAL"
    )

    pending_count = int(
        LIVE_CONFIG.get(
            "KOR_PENDING_COUNT",
            0
        )
    )

    if is_new_bar:

        if candidate_direction in (
            "BULLISH",
            "BEARISH"
        ):

            if pending_signal == candidate_direction:

                pending_count += 1

            else:

                pending_signal = (
                    candidate_direction
                )

                pending_count = 1

        else:

            # 약한 중립은 1단계만 감소
            if pending_count > 0:

                pending_count -= 1

            if pending_count <= 0:

                pending_signal = None
                pending_count = 0

    LIVE_CONFIG[
        "KOR_PENDING_SIGNAL"
    ] = pending_signal

    LIVE_CONFIG[
        "KOR_PENDING_COUNT"
    ] = pending_count

    # =========================================================
    # 23. 스위칭 허용
    # =========================================================

    allow_switch = (
        bars_since_last_switch
        >= min_hold_bars
    )

    allow_neutral_entry = (
        bars_since_neutral
        >= min_neutral_bars
    )

    switch_to_bullish = False
    switch_to_bearish = False

    # =========================================================
    # 24. 보유 BULLISH
    # =========================================================

    if holding_direction == "BULLISH":

        if (
            allow_switch
            and pending_signal == "BEARISH"
            and pending_count >= switch_confirm_bars
            and (
                bear_score >= 3
                or (
                    bear_score >= 2
                    and break_down
                    and fast_bear_reversal
                )
            )
        ):

            switch_to_bearish = True

    # =========================================================
    # 25. 보유 BEARISH
    # =========================================================

    elif holding_direction == "BEARISH":

        if (
            allow_switch
            and pending_signal == "BULLISH"
            and pending_count >= switch_confirm_bars
            and (
                bull_score >= 3
                or (
                    bull_score >= 2
                    and break_up
                    and fast_bull_reversal
                )
            )
        ):

            switch_to_bullish = True

    # =========================================================
    # 26. NEUTRAL 신규 진입
    # =========================================================

    elif holding_direction == "NEUTRAL":

        if (
            allow_neutral_entry
            and pending_signal == "BULLISH"
            and pending_count >= entry_confirm_bars
            and bull_score >= 3
            and not direction_conflict
        ):

            switch_to_bullish = True

        elif (
            allow_neutral_entry
            and pending_signal == "BEARISH"
            and pending_count >= entry_confirm_bars
            and bear_score >= 3
            and not direction_conflict
        ):

            switch_to_bearish = True

    # =========================================================
    # 27. ★ QUANT DIRECTION
    #
    # 실제 매매 판단 방향
    #
    # TREND_DIRECTION과 다르다.
    # =========================================================

    quant_direction = holding_direction

    reason = ""

    # ---------------------------------------------------------
    # BULLISH 보유
    # ---------------------------------------------------------

    if holding_direction == "BULLISH":

        if switch_to_bearish:

            quant_direction = "BEARISH"

            reason = (
                "⚡ [KOR STABLE SWITCH] "
                "BULLISH → BEARISH "
                f"| TREND={trend_direction} "
                f"| 1M={change_1m:+.3f}% "
                f"| 5M={change_5m:+.3f}% "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| CONFIRM={pending_count}/"
                f"{switch_confirm_bars} "
                f"| HOLD={bars_since_last_switch}"
            )

        else:

            quant_direction = "BULLISH"

            reason = (
                "🟢 [KOR STABLE HOLD] "
                f"| TREND={trend_direction} "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| PENDING={pending_signal}:"
                f"{pending_count} "
                f"| HOLD={bars_since_last_switch}"
            )

    # ---------------------------------------------------------
    # BEARISH 보유
    # ---------------------------------------------------------

    elif holding_direction == "BEARISH":

        if switch_to_bullish:

            quant_direction = "BULLISH"

            reason = (
                "⚡ [KOR STABLE SWITCH] "
                "BEARISH → BULLISH "
                f"| TREND={trend_direction} "
                f"| 1M={change_1m:+.3f}% "
                f"| 5M={change_5m:+.3f}% "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| CONFIRM={pending_count}/"
                f"{switch_confirm_bars} "
                f"| HOLD={bars_since_last_switch}"
            )

        else:

            quant_direction = "BEARISH"

            reason = (
                "🔴 [KOR STABLE HOLD] "
                f"| TREND={trend_direction} "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| PENDING={pending_signal}:"
                f"{pending_count} "
                f"| HOLD={bars_since_last_switch}"
            )

    # ---------------------------------------------------------
    # NEUTRAL
    # ---------------------------------------------------------

    else:

        if switch_to_bullish:

            quant_direction = "BULLISH"

            reason = (
                "🚀 [KOR STABLE NEW BULLISH] "
                f"| TREND={trend_direction} "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| CONFIRM={pending_count}/"
                f"{entry_confirm_bars}"
            )

        elif switch_to_bearish:

            quant_direction = "BEARISH"

            reason = (
                "🔻 [KOR STABLE NEW BEARISH] "
                f"| TREND={trend_direction} "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| CONFIRM={pending_count}/"
                f"{entry_confirm_bars}"
            )

        else:

            quant_direction = "NEUTRAL"

            reason = (
                "➡️ [KOR STABLE NEUTRAL] "
                f"| TREND={trend_direction} "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| PENDING={pending_signal}:"
                f"{pending_count}"
            )

    # =========================================================
    # 28. 실제 SWITCH / 신규진입
    # =========================================================

    actual_switch = (
        holding_direction
        in ("BULLISH", "BEARISH")
        and quant_direction
        in ("BULLISH", "BEARISH")
        and holding_direction
        != quant_direction
    )

    new_entry = (
        holding_direction == "NEUTRAL"
        and quant_direction
        in ("BULLISH", "BEARISH")
    )

    order_signal = (
        actual_switch
        or new_entry
    )

    # =========================================================
    # 29. SWITCH 발생 후 내부 확인 상태 초기화
    # =========================================================

    if actual_switch:

        LIVE_CONFIG[
            "KOR_BARS_SINCE_SWITCH"
        ] = 0

        LIVE_CONFIG[
            "KOR_PENDING_SIGNAL"
        ] = None

        LIVE_CONFIG[
            "KOR_PENDING_COUNT"
        ] = 0

    if new_entry:

        LIVE_CONFIG[
            "KOR_BARS_SINCE_NEUTRAL"
        ] = 0

        LIVE_CONFIG[
            "KOR_PENDING_SIGNAL"
        ] = None

        LIVE_CONFIG[
            "KOR_PENDING_COUNT"
        ] = 0

    # =========================================================
    # 30. SWITCH FROM / TO
    # =========================================================

    switch_from = (
        holding_direction
        if actual_switch
        else None
    )

    switch_to = (
        quant_direction
        if actual_switch
        else None
    )

    # =========================================================
    # 31. MARKET TYPE
    # =========================================================

    if (
        bull_total >= 3
        or bear_total >= 3
        or (
            bull_score >= 3
            and bull_score > bear_score
        )
        or (
            bear_score >= 3
            and bear_score > bull_score
        )
        or (
            break_up
            and bull_score >= 2
        )
        or (
            break_down
            and bear_score >= 2
        )
    ):

        market_type = "TREND"

    else:

        market_type = "SIDEWAYS"

    LIVE_CONFIG[
        "KOR_MARKET_TYPE"
    ] = market_type

    LIVE_CONFIG[
        "CURRENT_RESOLVED_MARKET_TYPE"
    ] = market_type

    # =========================================================
    # 32. ★ 상태 저장
    # =========================================================

    # ---------------------------------------------------------
    # 시장 방향
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_TREND_DIRECTION"
    ] = trend_direction

    # ★ Google Sheet B열에서 사용하는 공통 TREND_DIRECTION도 최신화
    LIVE_CONFIG[
        "TREND_DIRECTION"
    ] = trend_direction

    # ---------------------------------------------------------
    # 매매 판단 방향
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_QUANT_DIRECTION"
    ] = quant_direction

    # ---------------------------------------------------------
    # 최종 방향
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_FINAL_DIRECTION"
    ] = quant_direction

    # ---------------------------------------------------------
    # 점수
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_BULL_SCORE"
    ] = bull_score

    LIVE_CONFIG[
        "KOR_BEAR_SCORE"
    ] = bear_score

    LIVE_CONFIG[
        "KOR_BULL_TOTAL"
    ] = bull_total

    LIVE_CONFIG[
        "KOR_BEAR_TOTAL"
    ] = bear_total

    LIVE_CONFIG[
        "KOR_BULL_CONFIRM"
    ] = bull_confirm

    LIVE_CONFIG[
        "KOR_BEAR_CONFIRM"
    ] = bear_confirm

    LIVE_CONFIG[
        "KOR_DIRECTION_CONFLICT"
    ] = direction_conflict

    # ---------------------------------------------------------
    # 확인 필요 봉
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_CURRENT_REQUIRED_COUNT"
    ] = (
        switch_confirm_bars
        if holding_direction
        in ("BULLISH", "BEARISH")
        else entry_confirm_bars
    )

    # ---------------------------------------------------------
    # 주문 상태
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_ACTUAL_SWITCH"
    ] = actual_switch

    LIVE_CONFIG[
        "KOR_NEW_ENTRY"
    ] = new_entry

    LIVE_CONFIG[
        "KOR_ORDER_SIGNAL"
    ] = order_signal

    LIVE_CONFIG[
        "KOR_SWITCH_FROM"
    ] = switch_from

    LIVE_CONFIG[
        "KOR_SWITCH_TO"
    ] = switch_to

    # ---------------------------------------------------------
    # 변화율
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_1M_CHANGE"
    ] = change_1m

    LIVE_CONFIG[
        "KOR_5M_CHANGE"
    ] = change_5m

    LIVE_CONFIG[
        "KOR_1M_THRESHOLD"
    ] = min_1m_pct

    LIVE_CONFIG[
        "KOR_5M_THRESHOLD"
    ] = min_5m_pct

    # ---------------------------------------------------------
    # MA5
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_MA5"
    ] = ma5

    LIVE_CONFIG[
        "KOR_MA5_RISING"
    ] = ma5_rising

    LIVE_CONFIG[
        "KOR_MA5_FALLING"
    ] = ma5_falling

    # ---------------------------------------------------------
    # BB
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_BB_MID"
    ] = bb_mid

    LIVE_CONFIG[
        "KOR_BB_MID_RISING"
    ] = bb_mid_rising

    LIVE_CONFIG[
        "KOR_BB_MID_FALLING"
    ] = bb_mid_falling

    # ---------------------------------------------------------
    # BREAK
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_TREND_STATE"
    ] = trend_state

    LIVE_CONFIG[
        "KOR_BREAK_UP"
    ] = break_up

    LIVE_CONFIG[
        "KOR_BREAK_DOWN"
    ] = break_down

    # ---------------------------------------------------------
    # 반전 강도
    # ---------------------------------------------------------

    LIVE_CONFIG[
        "KOR_BULL_REVERSAL_STRENGTH"
    ] = min(
        5,
        bull_total
    )

    LIVE_CONFIG[
        "KOR_BEAR_REVERSAL_STRENGTH"
    ] = min(
        5,
        bear_total
    )

    LIVE_CONFIG[
        "KOR_STRONG_BULL_REVERSAL"
    ] = strong_bull_reversal

    LIVE_CONFIG[
        "KOR_STRONG_BEAR_REVERSAL"
    ] = strong_bear_reversal

    LIVE_CONFIG[
        "KOR_FAST_BULL_REVERSAL"
    ] = fast_bull_reversal

    LIVE_CONFIG[
        "KOR_FAST_BEAR_REVERSAL"
    ] = fast_bear_reversal

    LIVE_CONFIG[
        "KOR_SWITCH_TO_BULLISH"
    ] = switch_to_bullish

    LIVE_CONFIG[
        "KOR_SWITCH_TO_BEARISH"
    ] = switch_to_bearish

    LIVE_CONFIG[
        "KOR_QUANT_REASON"
    ] = reason

    # =========================================================
    # 33. ★ 공통 TREND_DIRECTION
    #
    # master_quant_engine에서 다시 사용할 수 있도록
    # 결과에도 명확하게 넣는다.
    # =========================================================

    result = {

        "MARKET_STATE":
            "FAST_SCALPER_KOR",

        "KOR_HOLDING_DIRECTION":
            holding_direction,

        # ★ 시장 방향
        "KOR_TREND_DIRECTION":
            trend_direction,

        # ★ 최종 매매 방향
        "KOR_FINAL_DIRECTION":
            quant_direction,

        # ★ 퀀트 매매 방향
        "KOR_QUANT_DIRECTION":
            quant_direction,

        # ★ master_quant_engine 공통 키
        "TREND_DIRECTION":
            trend_direction,

        "BULL_SCORE":
            bull_score,

        "BEAR_SCORE":
            bear_score,

        "KOR_BULL_SCORE":
            bull_score,

        "KOR_BEAR_SCORE":
            bear_score,

        "KOR_BULL_TOTAL":
            bull_total,

        "KOR_BEAR_TOTAL":
            bear_total,

        "KOR_BULL_CONFIRM":
            bull_confirm,

        "KOR_BEAR_CONFIRM":
            bear_confirm,

        "KOR_DIRECTION_CONFLICT":
            direction_conflict,

        "KOR_PENDING_SIGNAL":
            pending_signal,

        "KOR_PENDING_COUNT":
            pending_count,

        "KOR_CURRENT_REQUIRED_COUNT":
            (
                switch_confirm_bars
                if holding_direction
                in ("BULLISH", "BEARISH")
                else entry_confirm_bars
            ),

        "KOR_1M_CHANGE":
            change_1m,

        "KOR_5M_CHANGE":
            change_5m,

        "KOR_1M_THRESHOLD":
            min_1m_pct,

        "KOR_5M_THRESHOLD":
            min_5m_pct,

        "KOR_MA5":
            ma5,

        "KOR_MA5_RISING":
            ma5_rising,

        "KOR_MA5_FALLING":
            ma5_falling,

        "KOR_BB_MID":
            bb_mid,

        "KOR_BB_MID_RISING":
            bb_mid_rising,

        "KOR_BB_MID_FALLING":
            bb_mid_falling,

        "KOR_TREND_STATE":
            trend_state,

        "KOR_BREAK_UP":
            break_up,

        "KOR_BREAK_DOWN":
            break_down,

        "KOR_BULL_REVERSAL_STRENGTH":
            min(5, bull_total),

        "KOR_BEAR_REVERSAL_STRENGTH":
            min(5, bear_total),

        "KOR_STRONG_BULL_REVERSAL":
            strong_bull_reversal,

        "KOR_STRONG_BEAR_REVERSAL":
            strong_bear_reversal,

        "KOR_FAST_BULL_REVERSAL":
            fast_bull_reversal,

        "KOR_FAST_BEAR_REVERSAL":
            fast_bear_reversal,

        "KOR_SWITCH_TO_BULLISH":
            switch_to_bullish,

        "KOR_SWITCH_TO_BEARISH":
            switch_to_bearish,

        "KOR_ACTUAL_SWITCH":
            actual_switch,

        "KOR_NEW_ENTRY":
            new_entry,

        "KOR_ORDER_SIGNAL":
            order_signal,

        "KOR_SWITCH_FROM":
            switch_from,

        "KOR_SWITCH_TO":
            switch_to,

        "KOR_QUANT_REASON":
            reason,

        "REASON":
            reason,
    }

    # =========================================================
    # 34. 로그
    # =========================================================

    if actual_switch:

        log_to_file(
            f"🚨 [KOR STABLE SWITCH] "
            f"{holding_direction} → "
            f"{quant_direction} "
            f"| TREND={trend_direction} "
            f"| 1M={change_1m:+.3f}% "
            f"| 5M={change_5m:+.3f}% "
            f"| BULL={bull_score} "
            f"| BEAR={bear_score} "
            f"| CONFIRM={pending_count}/"
            f"{switch_confirm_bars} "
            f"| HOLD={bars_since_last_switch} "
            f"| BAR={current_bar_id}"
        )

    elif new_entry:

        log_to_file(
            f"🚀 [KOR STABLE NEW ENTRY] "
            f"NEUTRAL → {quant_direction} "
            f"| TREND={trend_direction} "
            f"| BULL={bull_score} "
            f"| BEAR={bear_score} "
            f"| CONFIRM={pending_count}"
        )

    else:

        log_to_file(
            f"🎯 [KOR STABLE QUANT] "
            f"HOLDING={holding_direction} "
            f"| TREND={trend_direction} "
            f"| QUANT={quant_direction} "
            f"| 1M={change_1m:+.3f}% "
            f"| 5M={change_5m:+.3f}% "
            f"| BULL={bull_score} "
            f"| BEAR={bear_score} "
            f"| PENDING={pending_signal}:"
            f"{pending_count} "
            f"| HOLD={bars_since_last_switch} "
            f"| NEW_BAR={is_new_bar}"
        )

    return result

# ==============================================================================

def usa_quant_engine(df: pd.DataFrame) -> dict:
    """
    =========================================================
    [FINAL USA QUANT ENGINE]
    USA LEVERAGE ↔ INVERSE 전용
    =========================================================

    ★ 핵심
    1. 현재 진행 중인 [-1] 봉을 판단에 사용하지 않음
    2. [-2] = 최신 완성 1분봉
    3. 모든 변화율/MA 판단은 완성봉 기준
    4. BARS_SINCE_SWITCH는 실제 새 1분봉에서만 증가
    5. TREND_DIRECTION과 HOLDING_DIRECTION 분리
    6. 스위칭 핑퐁 방지
    7. NEW_ENTRY는 data_thread()의 2회 확인과 연동
    8. ★ USA_TREND_DIRECTION과 공통 TREND_DIRECTION 동시 갱신
    """

    prefix = "USA"

    # =========================================================
    # 내부 기본 반환
    # =========================================================

    def _empty_result(reason):

        with STATE_LOCK:

            LIVE_CONFIG["USA_ACTUAL_SWITCH"] = False
            LIVE_CONFIG["USA_NEW_ENTRY"] = False
            LIVE_CONFIG["USA_ORDER_SIGNAL"] = False
            LIVE_CONFIG["USA_SWITCH_FROM"] = None
            LIVE_CONFIG["USA_SWITCH_TO"] = None

            current_trend = LIVE_CONFIG.get(
                "USA_TREND_DIRECTION",
                "NEUTRAL"
            )

            if current_trend not in (
                "BULLISH",
                "BEARISH",
                "NEUTRAL"
            ):
                current_trend = "NEUTRAL"

            LIVE_CONFIG["USA_QUANT_DIRECTION"] = "NEUTRAL"

            LIVE_CONFIG["USA_FINAL_DIRECTION"] = (
                LIVE_CONFIG.get(
                    "USA_HOLDING_DIRECTION",
                    "NEUTRAL"
                )
            )

            LIVE_CONFIG["USA_QUANT_REASON"] = reason

            LIVE_CONFIG["USA_PENDING_SIGNAL"] = None
            LIVE_CONFIG["USA_PENDING_COUNT"] = 0
            LIVE_CONFIG["USA_CURRENT_REQUIRED_COUNT"] = 1

        return {
            "MARKET_STATE": "SIMPLE_USA",

            "USA_HOLDING_DIRECTION":
                LIVE_CONFIG.get(
                    "USA_HOLDING_DIRECTION",
                    "NEUTRAL"
                ),

            "USA_TREND_DIRECTION":
                current_trend,

            "USA_FINAL_DIRECTION":
                LIVE_CONFIG.get(
                    "USA_HOLDING_DIRECTION",
                    "NEUTRAL"
                ),

            "USA_QUANT_DIRECTION":
                "NEUTRAL",

            "BULL_SCORE": 0,
            "BEAR_SCORE": 0,

            "USA_BULL_SCORE": 0,
            "USA_BEAR_SCORE": 0,

            "USA_BULL_TOTAL": 0,
            "USA_BEAR_TOTAL": 0,

            "USA_BULL_CONFIRM": False,
            "USA_BEAR_CONFIRM": False,

            "USA_DIRECTION_CONFLICT": False,

            "USA_PENDING_SIGNAL": None,
            "USA_PENDING_COUNT": 0,
            "USA_CURRENT_REQUIRED_COUNT": 1,

            "USA_ACTUAL_SWITCH": False,
            "USA_NEW_ENTRY": False,
            "USA_ORDER_SIGNAL": False,

            "USA_SWITCH_FROM": None,
            "USA_SWITCH_TO": None,

            "USA_1M_CHANGE": 0.0,
            "USA_5M_CHANGE": 0.0,

            "USA_1M_THRESHOLD": 0.0,
            "USA_5M_THRESHOLD": 0.0,

            "USA_QUANT_REASON": reason,
            "REASON": reason,
        }

    # =========================================================
    # 1. 데이터 확인
    # =========================================================

    if df is None or not isinstance(df, pd.DataFrame):

        return _empty_result(
            "⚠️ [USA QUANT] 시장 데이터 없음"
        )

    if len(df) < 8:

        return _empty_result(
            f"⚠️ [USA QUANT] 완성봉 데이터 부족 "
            f"| bars={len(df)} | 필요=8"
        )

    # =========================================================
    # 2. 가격 컬럼
    # =========================================================

    price_col = next(
        (
            c
            for c in [
                "stck_prpr",
                "close",
                "Close",
                "종가"
            ]
            if c in df.columns
        ),
        None
    )

    if price_col is None:

        return _empty_result(
            "⚠️ [USA QUANT] 종가 컬럼 없음"
        )

    # =========================================================
    # 3. 데이터 정리
    # =========================================================

    work_df = df.copy()

    work_df[price_col] = pd.to_numeric(
        work_df[price_col],
        errors="coerce"
    )

    work_df = (
        work_df
        .dropna(subset=[price_col])
        .reset_index(drop=True)
    )

    closes = work_df[price_col]

    if len(closes) < 8:

        return _empty_result(
            f"⚠️ [USA QUANT] 유효 완성봉 부족 "
            f"| bars={len(closes)}"
        )

    # =========================================================
    # 4. 완성된 최신 1분봉 기준
    # =========================================================

    completed_idx = len(closes) - 2
    previous_1m_idx = len(closes) - 3
    previous_5m_idx = len(closes) - 7

    c_completed = float(
        closes.iloc[completed_idx]
    )

    c_1m_old = float(
        closes.iloc[previous_1m_idx]
    )

    c_5m_old = float(
        closes.iloc[previous_5m_idx]
    )

    # =========================================================
    # 5. 완성봉 KEY
    # =========================================================

    completed_bar_key = None

    if "minute_key" in work_df.columns:

        try:

            completed_bar_key = str(
                work_df.iloc[completed_idx][
                    "minute_key"
                ]
            ).strip()

        except Exception:

            completed_bar_key = None

    elif (
        "stck_bsop_date" in work_df.columns
        and "stck_cntg_hour" in work_df.columns
    ):

        try:

            completed_bar_key = (
                str(
                    work_df.iloc[completed_idx][
                        "stck_bsop_date"
                    ]
                ).strip()
                +
                str(
                    work_df.iloc[completed_idx][
                        "stck_cntg_hour"
                    ]
                ).strip()[:4]
            )

        except Exception:

            completed_bar_key = None

    # =========================================================
    # 6. 실제 보유 방향
    # =========================================================

    with STATE_LOCK:

        holding_direction = str(
            LIVE_CONFIG.get(
                "USA_HOLDING_DIRECTION",
                "NEUTRAL"
            )
        ).strip().upper()

    if holding_direction not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        holding_direction = "NEUTRAL"

    # =========================================================
    # 7. 새 완성봉 확인
    # =========================================================

    previous_processed_bar = str(
        LIVE_CONFIG.get(
            "USA_LAST_PROCESSED_COMPLETED_BAR",
            ""
        )
    ).strip()

    is_new_completed_bar = (
        completed_bar_key is not None
        and completed_bar_key != ""
        and completed_bar_key != previous_processed_bar
    )

    # =========================================================
    # 8. 새 완성봉에서만 BAR 카운터 증가
    # =========================================================

    bars_since_last_switch = int(
        LIVE_CONFIG.get(
            "USA_BARS_SINCE_SWITCH",
            999
        )
        or 999
    )

    if is_new_completed_bar:

        bars_since_last_switch += 1

        LIVE_CONFIG[
            "USA_LAST_PROCESSED_COMPLETED_BAR"
        ] = completed_bar_key

        LIVE_CONFIG[
            "USA_BARS_SINCE_SWITCH"
        ] = bars_since_last_switch

    # =========================================================
    # 9. NEUTRAL BAR 카운터
    # =========================================================

    bars_since_neutral = int(
        LIVE_CONFIG.get(
            "USA_BARS_SINCE_NEUTRAL",
            999
        )
        or 999
    )

    if holding_direction == "NEUTRAL":

        if is_new_completed_bar:

            bars_since_neutral += 1

            LIVE_CONFIG[
                "USA_BARS_SINCE_NEUTRAL"
            ] = bars_since_neutral

    else:

        bars_since_neutral = 0

        LIVE_CONFIG[
            "USA_BARS_SINCE_NEUTRAL"
        ] = 0

    # =========================================================
    # 10. 변화율
    # =========================================================

    change_1m = 0.0
    change_5m = 0.0

    if c_1m_old != 0:

        change_1m = (
            (c_completed - c_1m_old)
            / c_1m_old
        ) * 100.0

    if c_5m_old != 0:

        change_5m = (
            (c_completed - c_5m_old)
            / c_5m_old
        ) * 100.0

    # =========================================================
    # 11. 임계값
    # =========================================================

    min_1m_pct = max(
        0.01,
        abs(
            float(
                LIVE_CONFIG.get(
                    "USA_MIN_1M_PERCENT",
                    0.15
                )
            )
        )
    )

    min_5m_pct = max(
        0.01,
        abs(
            float(
                LIVE_CONFIG.get(
                    "USA_MIN_5M_PERCENT",
                    0.20
                )
            )
        )
    )

    # =========================================================
    # 12. MA5
    # =========================================================

    ma_start = len(closes) - 6
    ma_end = len(closes) - 1

    ma5_values = closes.iloc[
        ma_start:ma_end
    ]

    ma5 = float(
        ma5_values.mean()
    )

    if len(closes) >= 11:

        ma5_prev_values = closes.iloc[
            len(closes) - 11:
            len(closes) - 6
        ]

        ma5_prev = float(
            ma5_prev_values.mean()
        )

    else:

        ma5_prev = ma5

    ma5_rising = ma5 > ma5_prev
    ma5_falling = ma5 < ma5_prev

    bullish_ma = (
        c_completed > ma5
        and ma5_rising
    )

    bearish_ma = (
        c_completed < ma5
        and ma5_falling
    )

    # =========================================================
    # 13. 점수
    # =========================================================

    bullish_1m = (
        change_1m >= min_1m_pct
    )

    bearish_1m = (
        change_1m <= -min_1m_pct
    )

    bullish_5m = (
        change_5m >= min_5m_pct
    )

    bearish_5m = (
        change_5m <= -min_5m_pct
    )

    bull_score = (
        int(bullish_1m)
        +
        int(bullish_5m)
        +
        int(bullish_ma)
    )

    bear_score = (
        int(bearish_1m)
        +
        int(bearish_5m)
        +
        int(bearish_ma)
    )

    bull_total = bull_score
    bear_total = bear_score

    direction_conflict = (
        bull_score >= 2
        and bear_score >= 2
    )

    bull_confirm = (
        bull_score >= 2
        and bull_score > bear_score
    )

    bear_confirm = (
        bear_score >= 2
        and bear_score > bull_score
    )


    # =========================================================
    # 14. 시장 TREND_DIRECTION
    #
    # ★ NEUTRAL을 외부 표시값으로 사용하지 않는다.
    # ★ 실제 BULLISH / BEARISH가 확인되면 즉시 갱신
    # ★ 신호가 없는 순간에는 마지막 유효 방향 유지
    # =========================================================

    if bull_confirm:

        trend_direction = "BULLISH"

        LIVE_CONFIG[
            "USA_LAST_VALID_TREND_DIRECTION"
        ] = "BULLISH"


    elif bear_confirm:

        trend_direction = "BEARISH"

        LIVE_CONFIG[
            "USA_LAST_VALID_TREND_DIRECTION"
        ] = "BEARISH"


    else:

        last_valid_trend = str(
            LIVE_CONFIG.get(
                "USA_LAST_VALID_TREND_DIRECTION",
                ""
            ) or ""
        ).strip().upper()

        if last_valid_trend in (
            "BULLISH",
            "BEARISH"
        ):

            trend_direction = last_valid_trend

        else:

            # 최초 시작 시에는 현재 보유 방향 사용
            if holding_direction in (
                "BULLISH",
                "BEARISH"
            ):

                trend_direction = holding_direction

                LIVE_CONFIG[
                    "USA_LAST_VALID_TREND_DIRECTION"
                ] = holding_direction

            else:

                # 아직 방향을 한 번도 계산하지 못한 최초 상태
                # 임의 방향을 만들지 않는다.
                trend_direction = "NEUTRAL"

    # =========================================================
    # 15. 스위칭 제한
    # =========================================================

    min_hold_bars = int(
        LIVE_CONFIG.get(
            "USA_MIN_HOLD_BARS",
            3
        )
        or 3
    )

    min_neutral_bars = int(
        LIVE_CONFIG.get(
            "USA_MIN_NEUTRAL_BARS",
            3
        )
        or 3
    )

    allow_switch = (
        bars_since_last_switch
        >= min_hold_bars
    )

    allow_neutral_entry = (
        bars_since_neutral
        >= min_neutral_bars
    )

    # =========================================================
    # 16. QUANT_DIRECTION
    # =========================================================

    quant_direction = holding_direction

    if holding_direction == "BULLISH":

        if (
            allow_switch
            and trend_direction == "BEARISH"
            and (
                bear_score >= 3
                or (
                    bear_score >= 2
                    and bull_score == 0
                )
            )
        ):

            quant_direction = "BEARISH"

        else:

            quant_direction = "BULLISH"

    elif holding_direction == "BEARISH":

        if (
            allow_switch
            and trend_direction == "BULLISH"
            and (
                bull_score >= 3
                or (
                    bull_score >= 2
                    and bear_score == 0
                )
            )
        ):

            quant_direction = "BULLISH"

        else:

            quant_direction = "BEARISH"

    elif holding_direction == "NEUTRAL":

        if (
            allow_neutral_entry
            and trend_direction == "BULLISH"
        ):

            quant_direction = "BULLISH"

        elif (
            allow_neutral_entry
            and trend_direction == "BEARISH"
        ):

            quant_direction = "BEARISH"

        else:

            quant_direction = "NEUTRAL"

    # =========================================================
    # 17. 실제 SWITCH
    # =========================================================

    actual_switch = (
        is_new_completed_bar
        and
        holding_direction in (
            "BULLISH",
            "BEARISH"
        )
        and
        quant_direction in (
            "BULLISH",
            "BEARISH"
        )
        and
        holding_direction != quant_direction
    )

    # =========================================================
    # 18. 신규 진입
    # =========================================================

    new_entry = (
        is_new_completed_bar
        and
        holding_direction == "NEUTRAL"
        and
        quant_direction in (
            "BULLISH",
            "BEARISH"
        )
    )

    order_signal = (
        actual_switch
        or new_entry
    )

    # =========================================================
    # 19. SWITCH FROM / TO
    # =========================================================

    if actual_switch:

        switch_from = holding_direction
        switch_to = quant_direction

    else:

        switch_from = None
        switch_to = None

    # =========================================================
    # 20. 이유
    # =========================================================

    reason = (
        f"🇺🇸 [USA QUANT] "
        f"HOLDING={holding_direction} "
        f"-> QUANT={quant_direction} "
        f"| TREND={trend_direction} "
        f"| BULL={bull_score} "
        f"| BEAR={bear_score} "
        f"| 1M={change_1m:+.3f}% "
        f"| 5M={change_5m:+.3f}% "
        f"| MA5={ma5:.4f} "
        f"| BAR={completed_bar_key} "
        f"| NEW_BAR={is_new_completed_bar}"
    )

    # =========================================================
    # 21. 상태 저장
    # =========================================================

    # # ★ 실제 적용 MARKET_TYPE을 별도 보관
    # # Google Sheet C열은 AUTO 설정값이 아니라 이 값을 사용한다.
    # if market_type in ("TREND", "SIDEWAYS"):
    #     LIVE_CONFIG["USA_MARKET_TYPE"] = market_type
    #     LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = market_type

    with STATE_LOCK:

        # ★ USA 전용 TREND
        LIVE_CONFIG[
            "USA_TREND_DIRECTION"
        ] = trend_direction

        # ★★★ 핵심 수정 ★★★
        # Google Sheet에서 사용하는 공통 TREND_DIRECTION
        LIVE_CONFIG[
            "TREND_DIRECTION"
        ] = trend_direction

        LIVE_CONFIG[
            "USA_QUANT_DIRECTION"
        ] = quant_direction

        LIVE_CONFIG[
            "USA_FINAL_DIRECTION"
        ] = quant_direction

        LIVE_CONFIG[
            "USA_BULL_SCORE"
        ] = bull_score

        LIVE_CONFIG[
            "USA_BEAR_SCORE"
        ] = bear_score

        LIVE_CONFIG[
            "USA_BULL_TOTAL"
        ] = bull_total

        LIVE_CONFIG[
            "USA_BEAR_TOTAL"
        ] = bear_total

        LIVE_CONFIG[
            "USA_ACTUAL_SWITCH"
        ] = actual_switch

        LIVE_CONFIG[
            "USA_NEW_ENTRY"
        ] = new_entry

        LIVE_CONFIG[
            "USA_ORDER_SIGNAL"
        ] = order_signal

        LIVE_CONFIG[
            "USA_SWITCH_FROM"
        ] = switch_from

        LIVE_CONFIG[
            "USA_SWITCH_TO"
        ] = switch_to

        LIVE_CONFIG[
            "USA_QUANT_REASON"
        ] = reason

        LIVE_CONFIG[
            "USA_CURRENT_REQUIRED_COUNT"
        ] = 1

        LIVE_CONFIG[
            "USA_COMPLETED_BAR_KEY"
        ] = completed_bar_key

        LIVE_CONFIG[
            "USA_IS_NEW_COMPLETED_BAR"
        ] = is_new_completed_bar

        LIVE_CONFIG[
            "USA_1M_CHANGE"
        ] = change_1m

        LIVE_CONFIG[
            "USA_5M_CHANGE"
        ] = change_5m

        LIVE_CONFIG[
            "USA_1M_THRESHOLD"
        ] = min_1m_pct

        LIVE_CONFIG[
            "USA_5M_THRESHOLD"
        ] = min_5m_pct

    # =========================================================
    # 22. 로그
    # =========================================================

    log_to_file(
        f"📊 [USA QUANT COMPLETE-BAR] "
        f"HOLDING={holding_direction} "
        f"| TREND={trend_direction} "
        f"| QUANT={quant_direction} "
        f"| BULL={bull_score} "
        f"| BEAR={bear_score} "
        f"| 1M={change_1m:+.3f}% "
        f"| 5M={change_5m:+.3f}% "
        f"| MA5={ma5:.4f} "
        f"| BAR={completed_bar_key} "
        f"| NEW_BAR={is_new_completed_bar} "
        f"| SWITCH={actual_switch} "
        f"| NEW_ENTRY={new_entry}"
    )

    # =========================================================
    # 23. 반환
    # =========================================================

    return {

        "MARKET_STATE":
            "SIMPLE_USA",

        "USA_HOLDING_DIRECTION":
            holding_direction,

        "USA_TREND_DIRECTION":
            trend_direction,

        "USA_FINAL_DIRECTION":
            quant_direction,

        "USA_QUANT_DIRECTION":
            quant_direction,

        "BULL_SCORE":
            bull_score,

        "BEAR_SCORE":
            bear_score,

        "USA_BULL_SCORE":
            bull_score,

        "USA_BEAR_SCORE":
            bear_score,

        "USA_BULL_TOTAL":
            bull_total,

        "USA_BEAR_TOTAL":
            bear_total,

        "USA_BULL_CONFIRM":
            bull_confirm,

        "USA_BEAR_CONFIRM":
            bear_confirm,

        "USA_DIRECTION_CONFLICT":
            direction_conflict,

        "USA_PENDING_SIGNAL":
            None,

        "USA_PENDING_COUNT":
            0,

        "USA_CURRENT_REQUIRED_COUNT":
            1,

        "USA_1M_CHANGE":
            change_1m,

        "USA_5M_CHANGE":
            change_5m,

        "USA_1M_THRESHOLD":
            min_1m_pct,

        "USA_5M_THRESHOLD":
            min_5m_pct,

        "USA_ACTUAL_SWITCH":
            actual_switch,

        "USA_NEW_ENTRY":
            new_entry,

        "USA_ORDER_SIGNAL":
            order_signal,

        "USA_SWITCH_FROM":
            switch_from,

        "USA_SWITCH_TO":
            switch_to,

        "USA_COMPLETED_BAR_KEY":
            completed_bar_key,

        "USA_IS_NEW_COMPLETED_BAR":
            is_new_completed_bar,

        "USA_QUANT_REASON":
            reason,

        "REASON":
            reason,
    }

# ==============================================================================

# ==============================================================================


def data_thread():
    """
    =========================================================
    [FINAL DATA THREAD - KOR / USA DIRECT QUANT SAFE]
    =========================================================

    ★ KOR / USA 상태 완전 분리
    ★ Gemini 사용 안 함
    ★ 실제 계좌 = Source of Truth
    ★ OBSERVATION_MODE 완전 보호
    ★ 양방향 동시보유 절대 차단
    ★ USA SWITCH 안전화
    ★ 주문 성공 응답만으로 HOLDING_DIRECTION 변경 금지
    ★ 주문 후 실제 계좌 체결 확인
    ★ NEW_ENTRY_CONFIRM / OPENING_CONFIRM 완전 분리
    ★ SIGNAL / ORDER / FILLED / CONFIRMED 로그 완전 분리

    [핵심 원칙]

    1. 실제 계좌가 최종 진실이다.
    2. QUANT_DIRECTION은 "신호"이지 실제 보유 방향이 아니다.
    3. HOLDING_DIRECTION은 실제 계좌 확인 결과로만 확정한다.
    4. OBSERVATION_MODE에서는 주문을 절대 실행하지 않는다.
    5. OBSERVATION_MODE에서는 HOLDING_DIRECTION도 변경하지 않는다.
    6. LEV / INV 동시보유 상태에서는 자동매매를 중지한다.
    7. SWITCH는 실제 체결 확인 후에만 방향을 변경한다.
    8. USA SWITCH는 기존 보유 포지션이 확실한 경우에만 허용한다.
    9. 주문 응답 성공 != 실제 체결 완료이다.
    10. 실제 계좌에서 목표 방향이 확인되어야 최종 확정한다.
    =========================================================
    """

    global CURRENT_MODE
    global CURRENT_LEV
    global CURRENT_INV
    global OBSERVATION_MODE

    # =========================================================
    # ★ 프로그램 시작 시 무조건 관망모드 ON
    # =========================================================

    with STATE_LOCK:

        OBSERVATION_MODE = True

        LIVE_CONFIG["OBSERVATION_MODE"] = True

        LIVE_CONFIG["OBSERVATION_STARTUP_LOCK"] = True

    log_to_all(
        COL_SUMM,
        "👁️ [STARTUP] OBSERVATION_MODE 강제 ON "
        "| 프로그램 시작 안전모드 "
        "| 실제 주문 차단 "
        "| /ob off 후 실제 매매 가능"
    )

    log_to_file(
        "👁️ [DATA_THREAD] "
        "프로그램 시작 → OBSERVATION_MODE=True 강제 "
        "| 최초 실행 안전모드"
    )

    # =========================================================
    # 설정
    # =========================================================

    NEW_ENTRY_CONFIRM_REQUIRED = 1

    # ★ 장초반 확인은 신규진입 확인과 완전히 별도
    OPENING_CONFIRM_REQUIRED = 3

    POSITION_RECONCILE_INTERVAL = 30

    # ★ 주문 후 실제 체결 확인
    ORDER_FILL_CHECK_INTERVAL = 2
    ORDER_FILL_TIMEOUT = 30

    # =========================================================
    # 시작 로그
    # =========================================================

    log_to_file(
        "🚀 [DATA_THREAD] "
        "KOR / USA DIRECT QUANT SAFE ENGINE 시작 "
        "| GEMINI=OFF "
        "| SWITCH=ON "
        "| DUAL_HOLDING_BLOCK=ON "
        "| USA_SWITCH_SAFETY=ON "
        "| ORDER_FILL_CONFIRM=ON "
        "| OPENING_CONFIRM=SEPARATE "
        "| OBSERVATION_SAFE=ON "
        "| POSITION_RECONCILE=30s"
    )

    # =========================================================
    # 로컬 상태
    # =========================================================

    last_sheet_sync_time = 0

    last_position_reconcile_time = {
        "KOR": 0,
        "USA": 0
    }

    startup_position_synced = {
        "KOR": False,
        "USA": False
    }

    opening_guard_logged = {
        "KOR": False,
        "USA": False
    }

    # =========================================================
    # ★ OPENING_CONFIRM 별도 상태
    # =========================================================

    opening_confirm_state = {
        "KOR": {
            "direction": None,
            "count": 0
        },
        "USA": {
            "direction": None,
            "count": 0
        }
    }

    # =========================================================
    # ★ NEW_ENTRY_CONFIRM 별도 상태
    # =========================================================

    new_entry_confirm_state = {
        "KOR": {
            "direction": None,
            "count": 0
        },
        "USA": {
            "direction": None,
            "count": 0
        }
    }

    last_mode = None

    # =========================================================
    # 안전한 bool
    # =========================================================

    def _safe_bool(value, default=False):

        if isinstance(value, bool):
            return value

        if value is None:
            return default

        if isinstance(value, (int, float)):
            return bool(value)

        text = str(value).strip().upper()

        if text in (
            "TRUE",
            "1",
            "YES",
            "Y",
            "ON"
        ):
            return True

        if text in (
            "FALSE",
            "0",
            "NO",
            "N",
            "OFF",
            "",
            "NONE",
            "NULL"
        ):
            return False

        return default

    # =========================================================
    # 주문 성공 여부
    # =========================================================

    def _check_order_success(result):

        if isinstance(result, dict):

            executed = _safe_bool(
                result.get(
                    "executed",
                    False
                ),
                default=False
            )

            if not executed:
                return False

            if "success" in result:

                return _safe_bool(
                    result.get("success"),
                    default=False
                )

            if "SUCCESS" in result:

                return _safe_bool(
                    result.get("SUCCESS"),
                    default=False
                )

            return True

        if result is True:
            return True

        return False

    # =========================================================
    # 주문 실행 여부
    # =========================================================

    def _was_order_executed(result):

        if not isinstance(
            result,
            dict
        ):
            return False

        return _safe_bool(
            result.get(
                "executed",
                False
            ),
            default=False
        )

    # =========================================================
    # 관망모드
    # =========================================================

    def _is_observation_mode():

        with STATE_LOCK:

            global_observation = _safe_bool(
                OBSERVATION_MODE,
                default=True
            )

            config_observation = _safe_bool(
                LIVE_CONFIG.get(
                    "OBSERVATION_MODE",
                    global_observation
                ),
                default=global_observation
            )

        return (
            global_observation
            or config_observation
        )

    # =========================================================
    # NEW ENTRY CONFIRM 리셋
    # =========================================================

    def _reset_new_entry_confirmation(
        prefix,
        reason=""
    ):

        state = new_entry_confirm_state[prefix]

        state["direction"] = None
        state["count"] = 0

        with STATE_LOCK:

            LIVE_CONFIG[
                f"{prefix}_NEW_ENTRY_CONFIRM_COUNT"
            ] = 0

            LIVE_CONFIG[
                f"{prefix}_NEW_ENTRY_CONFIRM_DIRECTION"
            ] = None

            LIVE_CONFIG[
                f"{prefix}_NEW_ENTRY_CONFIRM_REQUIRED"
            ] = NEW_ENTRY_CONFIRM_REQUIRED

        if reason:

            log_to_file(
                f"🔄 [{prefix}] "
                f"NEW_ENTRY_CONFIRM 리셋 "
                f"| {reason}"
            )

    # =========================================================
    # ★ OPENING CONFIRM 리셋
    # =========================================================

    def _reset_opening_confirmation(
        prefix,
        reason=""
    ):

        state = opening_confirm_state[prefix]

        state["direction"] = None
        state["count"] = 0

        with STATE_LOCK:

            LIVE_CONFIG[
                f"{prefix}_OPENING_CONFIRM_COUNT"
            ] = 0

            LIVE_CONFIG[
                f"{prefix}_OPENING_CONFIRM_DIRECTION"
            ] = None

            LIVE_CONFIG[
                f"{prefix}_OPENING_CONFIRM_REQUIRED"
            ] = OPENING_CONFIRM_REQUIRED

        if reason:

            log_to_file(
                f"🔄 [{prefix}] "
                f"OPENING_CONFIRM 리셋 "
                f"| {reason}"
            )

    # =========================================================
    # ★ OPENING CONFIRM 업데이트
    #
    # NEW_ENTRY_CONFIRM과 완전히 별개
    # =========================================================

    def _update_opening_confirmation(
        prefix,
        quant_direction
    ):

        direction = str(
            quant_direction
        ).strip().upper()

        if direction not in (
            "BULLISH",
            "BEARISH"
        ):

            _reset_opening_confirmation(
                prefix,
                f"QUANT={direction}"
            )

            return False

        state = opening_confirm_state[prefix]

        if state["direction"] == direction:

            state["count"] += 1

        else:

            state["direction"] = direction
            state["count"] = 1

        with STATE_LOCK:

            LIVE_CONFIG[
                f"{prefix}_OPENING_CONFIRM_COUNT"
            ] = state["count"]

            LIVE_CONFIG[
                f"{prefix}_OPENING_CONFIRM_DIRECTION"
            ] = state["direction"]

            LIVE_CONFIG[
                f"{prefix}_OPENING_CONFIRM_REQUIRED"
            ] = OPENING_CONFIRM_REQUIRED

        log_to_file(
            f"☕ [{prefix}] "
            f"OPENING_CONFIRM "
            f"| {direction} "
            f"| {state['count']}/"
            f"{OPENING_CONFIRM_REQUIRED}"
        )

        return (
            state["count"]
            >= OPENING_CONFIRM_REQUIRED
        )

    # =========================================================
    # ★ 실제 계좌 정보 읽기
    #
    # return:
    # {
    #   "ok": True,
    #   "lev_qty": ...,
    #   "inv_qty": ...,
    #   "direction": ...,
    #   "dual_holding": ...
    # }
    # =========================================================

    def _get_actual_position(
        mode,
        target_lev,
        target_inv
    ):

        try:

            (
                total_eval,
                cash,
                holdings
            ) = account_balance(
                mode=mode,
                force=True
            )

            if not isinstance(
                holdings,
                dict
            ):

                return {
                    "ok": False,
                    "reason": "holdings 형식 오류"
                }

            normalized_holdings = {}

            for k, v in holdings.items():

                key = str(
                    k
                ).strip().upper()

                normalized_holdings[key] = v

            lev_key = str(
                target_lev
            ).strip().upper()

            inv_key = str(
                target_inv
            ).strip().upper()

            lev_info = normalized_holdings.get(
                lev_key,
                {}
            )

            inv_info = normalized_holdings.get(
                inv_key,
                {}
            )

            if not isinstance(
                lev_info,
                dict
            ):
                lev_info = {}

            if not isinstance(
                inv_info,
                dict
            ):
                inv_info = {}

            try:

                lev_qty = float(
                    lev_info.get(
                        "qty",
                        0
                    )
                    or 0
                )

            except Exception:

                lev_qty = 0.0

            try:

                inv_qty = float(
                    inv_info.get(
                        "qty",
                        0
                    )
                    or 0
                )

            except Exception:

                inv_qty = 0.0

            dual_holding = (
                lev_qty > 0
                and inv_qty > 0
            )

            if dual_holding:

                actual_direction = "NEUTRAL"

            elif lev_qty > 0:

                actual_direction = "BULLISH"

            elif inv_qty > 0:

                actual_direction = "BEARISH"

            else:

                actual_direction = "NEUTRAL"

            return {
                "ok": True,
                "total_eval": total_eval,
                "cash": cash,
                "holdings": normalized_holdings,
                "lev_qty": lev_qty,
                "inv_qty": inv_qty,
                "direction": actual_direction,
                "dual_holding": dual_holding
            }

        except Exception as e:

            return {
                "ok": False,
                "reason": str(e)
            }

    # =========================================================
    # ★ 실제 계좌 → HOLDING_DIRECTION 교정
    #
    # 양방향 동시보유는 NEUTRAL 처리 + 자동주문 차단
    # =========================================================

    def _reconcile_actual_position(
        mode,
        target_lev,
        target_inv,
        reason="PERIODIC"
    ):

        prefix = (
            "KOR"
            if mode == "KOR"
            else "USA"
        )

        log_to_file(
            f"🔄 [{prefix}] "
            f"실제 계좌 포지션 확인 "
            f"| REASON={reason}"
        )

        position = _get_actual_position(
            mode,
            target_lev,
            target_inv
        )

        if not position.get(
            "ok",
            False
        ):

            log_to_file(
                f"⚠️ [{prefix}] "
                f"실제 계좌 조회 실패 "
                f"| {position.get('reason')}"
            )

            return False

        lev_qty = position["lev_qty"]
        inv_qty = position["inv_qty"]
        actual_direction = position["direction"]
        dual_holding = position["dual_holding"]

        # =====================================================
        # ★ 양방향 동시보유
        # =====================================================

        if dual_holding:

            log_to_all(
                COL_DECI,
                f"🚨 [{prefix}] "
                f"DUAL HOLDING 감지 "
                f"| LEV={lev_qty} "
                f"| INV={inv_qty} "
                f"| 자동 SWITCH/ENTRY 차단 "
                f"| HOLDING_DIRECTION=NEUTRAL"
            )

            with STATE_LOCK:

                LIVE_CONFIG[
                    f"{prefix}_HOLDING_DIRECTION"
                ] = "NEUTRAL"

                LIVE_CONFIG[
                    f"{prefix}_CURRENT_POSITION"
                ] = "NEUTRAL"

                LIVE_CONFIG[
                    f"{prefix}_TREND_DIRECTION"
                ] = "NEUTRAL"

                LIVE_CONFIG[
                    f"{prefix}_FINAL_DIRECTION"
                ] = "NEUTRAL"

                LIVE_CONFIG[
                    f"{prefix}_ACTUAL_SWITCH"
                ] = False

                LIVE_CONFIG[
                    f"{prefix}_NEW_ENTRY"
                ] = False

                LIVE_CONFIG[
                    f"{prefix}_ORDER_SIGNAL"
                ] = False

            _reset_new_entry_confirmation(
                prefix,
                "DUAL_HOLDING"
            )

            return True

        current_direction = str(
            LIVE_CONFIG.get(
                f"{prefix}_HOLDING_DIRECTION",
                "NEUTRAL"
            )
            or "NEUTRAL"
        ).upper().strip()

        if current_direction not in (
            "BULLISH",
            "BEARISH",
            "NEUTRAL"
        ):

            current_direction = "NEUTRAL"

        if current_direction != actual_direction:

            log_to_all(
                COL_DECI,
                f"🔧 [{prefix}] "
                f"실제 계좌 ↔ HOLDING_DIRECTION 불일치 "
                f"| CONFIG={current_direction} "
                f"→ ACTUAL={actual_direction} "
                f"| LEV={lev_qty} "
                f"| INV={inv_qty} "
                f"| REASON={reason}"
            )

            with STATE_LOCK:

                LIVE_CONFIG[
                    f"{prefix}_HOLDING_DIRECTION"
                ] = actual_direction

                LIVE_CONFIG[
                    f"{prefix}_CURRENT_POSITION"
                ] = actual_direction

                LIVE_CONFIG[
                    f"{prefix}_TREND_DIRECTION"
                ] = actual_direction

                LIVE_CONFIG[
                    f"{prefix}_FINAL_DIRECTION"
                ] = actual_direction

                LIVE_CONFIG[
                    f"{prefix}_LAST_CONFIRMED_SIGNAL"
                ] = actual_direction

                LIVE_CONFIG[
                    f"{prefix}_ACTUAL_SWITCH"
                ] = False

                LIVE_CONFIG[
                    f"{prefix}_NEW_ENTRY"
                ] = False

                LIVE_CONFIG[
                    f"{prefix}_ORDER_SIGNAL"
                ] = False

                LIVE_CONFIG[
                    f"{prefix}_SWITCH_FROM"
                ] = None

                LIVE_CONFIG[
                    f"{prefix}_SWITCH_TO"
                ] = None

                LIVE_CONFIG[
                    f"{prefix}_PENDING_SIGNAL"
                ] = None

                LIVE_CONFIG[
                    f"{prefix}_PENDING_COUNT"
                ] = 0

            _reset_new_entry_confirmation(
                prefix,
                "ACCOUNT_RECONCILE"
            )

        return True

    # =========================================================
    # ★ 주문 후 실제 체결 확인
    #
    # 중요:
    # execute_decision() 성공 여부를 믿고
    # HOLDING_DIRECTION을 바꾸지 않는다.
    #
    # 실제 계좌를 polling하여 목표 방향이 확인되어야
    # True를 반환한다.
    # =========================================================

    def _wait_for_actual_fill(
        mode,
        target_lev,
        target_inv,
        expected_direction,
        timeout=ORDER_FILL_TIMEOUT
    ):

        prefix = (
            "KOR"
            if mode == "KOR"
            else "USA"
        )

        expected_direction = str(
            expected_direction
        ).strip().upper()

        start = time.time()

        log_to_all(
            COL_DECI,
            f"🔎 [{prefix}] "
            f"실제 체결 확인 시작 "
            f"| EXPECTED={expected_direction} "
            f"| TIMEOUT={timeout}s"
        )

        while (
            time.time() - start
            < timeout
        ):

            try:

                position = _get_actual_position(
                    mode,
                    target_lev,
                    target_inv
                )

                if not position.get(
                    "ok",
                    False
                ):

                    log_to_file(
                        f"⚠️ [{prefix}] "
                        f"체결확인 계좌조회 실패 "
                        f"| {position.get('reason')}"
                    )

                    time.sleep(
                        ORDER_FILL_CHECK_INTERVAL
                    )

                    continue

                lev_qty = position["lev_qty"]
                inv_qty = position["inv_qty"]
                actual_direction = position["direction"]
                dual_holding = position["dual_holding"]

                log_to_file(
                    f"🔎 [{prefix}] "
                    f"FILL CHECK "
                    f"| ACTUAL={actual_direction} "
                    f"| LEV={lev_qty} "
                    f"| INV={inv_qty}"
                )

                # 양방향 동시보유는 절대 성공으로 처리하지 않는다.
                if dual_holding:

                    log_to_all(
                        COL_DECI,
                        f"🚨 [{prefix}] "
                        f"체결확인 중 양방향 동시보유 "
                        f"| LEV={lev_qty} "
                        f"| INV={inv_qty} "
                        f"| 자동매매 확정 금지"
                    )

                    return False

                # ★ 목표 방향 실제 확인
                if actual_direction == expected_direction:

                    log_to_all(
                        COL_DECI,
                        f"✅ [{prefix}] "
                        f"실제 체결 확인 완료 "
                        f"| ACTUAL={actual_direction} "
                        f"| LEV={lev_qty} "
                        f"| INV={inv_qty}"
                    )

                    return True

            except Exception as fill_e:

                log_to_file(
                    f"⚠️ [{prefix}] "
                    f"체결 확인 오류 "
                    f"| {fill_e}"
                )

            time.sleep(
                ORDER_FILL_CHECK_INTERVAL
            )

        log_to_all(
            COL_DECI,
            f"❌ [{prefix}] "
            f"실제 체결 확인 TIMEOUT "
            f"| EXPECTED={expected_direction}"
        )

        return False

    # =========================================================
    # ★ 주문 성공 후 최종 상태 확정
    # =========================================================

    def _update_confirmed_position(
        prefix,
        direction
    ):

        direction = str(
            direction
        ).strip().upper()

        if direction not in (
            "BULLISH",
            "BEARISH",
            "NEUTRAL"
        ):
            return

        with STATE_LOCK:

            LIVE_CONFIG[
                f"{prefix}_HOLDING_DIRECTION"
            ] = direction

            LIVE_CONFIG[
                f"{prefix}_TREND_DIRECTION"
            ] = direction

            LIVE_CONFIG[
                f"{prefix}_FINAL_DIRECTION"
            ] = direction

            LIVE_CONFIG[
                f"{prefix}_CURRENT_POSITION"
            ] = direction

            LIVE_CONFIG[
                f"{prefix}_LAST_CONFIRMED_SIGNAL"
            ] = direction

            LIVE_CONFIG[
                f"{prefix}_ACTUAL_SWITCH"
            ] = False

            LIVE_CONFIG[
                f"{prefix}_NEW_ENTRY"
            ] = False

            LIVE_CONFIG[
                f"{prefix}_ORDER_SIGNAL"
            ] = False

            LIVE_CONFIG[
                f"{prefix}_SWITCH_FROM"
            ] = None

            LIVE_CONFIG[
                f"{prefix}_SWITCH_TO"
            ] = None

            LIVE_CONFIG[
                f"{prefix}_PENDING_SIGNAL"
            ] = None

            LIVE_CONFIG[
                f"{prefix}_PENDING_COUNT"
            ] = 0

            LIVE_CONFIG[
                f"{prefix}_NEW_ENTRY_CONFIRM_COUNT"
            ] = 0

            LIVE_CONFIG[
                f"{prefix}_NEW_ENTRY_CONFIRM_DIRECTION"
            ] = None

    # =========================================================
    # 신규진입 확인
    # =========================================================

    def _update_new_entry_confirmation(
        prefix,
        quant_direction
    ):

        direction = str(
            quant_direction
        ).strip().upper()

        if direction not in (
            "BULLISH",
            "BEARISH"
        ):

            _reset_new_entry_confirmation(
                prefix,
                f"QUANT={direction}"
            )

            return False

        state = new_entry_confirm_state[prefix]

        if state["direction"] == direction:

            state["count"] += 1

        else:

            state["direction"] = direction
            state["count"] = 1

        with STATE_LOCK:

            LIVE_CONFIG[
                f"{prefix}_NEW_ENTRY_CONFIRM_COUNT"
            ] = state["count"]

            LIVE_CONFIG[
                f"{prefix}_NEW_ENTRY_CONFIRM_DIRECTION"
            ] = state["direction"]

            LIVE_CONFIG[
                f"{prefix}_NEW_ENTRY_CONFIRM_REQUIRED"
            ] = NEW_ENTRY_CONFIRM_REQUIRED

        if (
            state["count"]
            < NEW_ENTRY_CONFIRM_REQUIRED
        ):

            log_to_file(
                f"⏳ [{prefix}] "
                f"NEW_ENTRY_CONFIRM "
                f"| {direction} "
                f"| {state['count']}/"
                f"{NEW_ENTRY_CONFIRM_REQUIRED}"
            )

            return False

        return True

    # =========================================================
    # 메인 루프
    # =========================================================

    while True:

        try:

            now_ts = time.time()

            # =================================================
            # 1. Google Sheet
            # =================================================

            if (
                now_ts
                - last_sheet_sync_time
                >= 10
            ):

                try:

                    sync_sheet_settings()

                    update_hybrid_market_mode()

                    last_sheet_sync_time = now_ts

                except Exception as sheet_e:

                    log_to_file(
                        "⚠️ [DATA_THREAD] "
                        f"Google Sheet 동기화 실패 "
                        f"→ 계속 진행: {sheet_e}"
                    )

            # =================================================
            # 2. MODE
            # =================================================

            mode = LIVE_CONFIG.get(
                "CURRENT_MODE",
                CURRENT_MODE
            )

            mode = str(
                mode
            ).upper().strip()

            if mode not in (
                "KOR",
                "USA",
                "WAIT"
            ):

                mode = "WAIT"

            # =================================================
            # 3. WAIT
            # =================================================

            if mode == "WAIT":

                time.sleep(30)
                continue

            CURRENT_MODE = mode

            # =================================================
            # 4. MODE CHANGE
            # =================================================

            if (
                last_mode is not None
                and last_mode != mode
            ):

                log_to_file(
                    f"🔄 [MODE_CHANGE] "
                    f"{last_mode} → {mode}"
                )

                startup_position_synced[
                    mode
                ] = False

                opening_guard_logged[
                    mode
                ] = False

                _reset_new_entry_confirmation(
                    mode,
                    "MODE_CHANGE"
                )

                _reset_opening_confirmation(
                    mode,
                    "MODE_CHANGE"
                )

            last_mode = mode

            # =================================================
            # 5. ENGINE 상태
            # =================================================

            with STATE_LOCK:

                is_running = IS_ENGINE_RUNNING
                is_shutdown = TRADING_SHUTDOWN_TODAY

            if (
                not is_running
                or is_shutdown
            ):

                time.sleep(10)
                continue

            # =================================================
            # 6. 휴장일
            # =================================================

            try:

                is_open, market_reason = (
                    is_trading_day(
                        mode=mode
                    )
                )

                if not is_open:

                    log_to_file(
                        f"🛑 [{mode}] "
                        f"장 휴장 "
                        f"| {market_reason}"
                    )

                    _reset_new_entry_confirmation(
                        mode,
                        "MARKET_CLOSED"
                    )

                    _reset_opening_confirmation(
                        mode,
                        "MARKET_CLOSED"
                    )

                    time.sleep(60)
                    continue

            except Exception as market_e:

                log_to_file(
                    f"⚠️ [{mode}] "
                    f"장시간 확인 실패 "
                    f"→ 계속 진행: {market_e}"
                )

            # =================================================
            # 7. 종목 결정
            # =================================================

            if mode == "KOR":

                analysis_ticker = KOR_LEV

                target_lev = KOR_LEV
                target_inv = KOR_INV

                prefix = "KOR"

            else:

                analysis_ticker = USA_LEV

                target_lev = USA_LEV
                target_inv = USA_INV

                prefix = "USA"

            CURRENT_LEV = target_lev
            CURRENT_INV = target_inv

            # =================================================
            # 8. STARTUP 실제 계좌 동기화
            # =================================================

            if not startup_position_synced[mode]:

                log_to_file(
                    f"🔄 [STARTUP_SYNC] "
                    f"{mode} 실제 계좌 확인"
                )

                sync_ok = _reconcile_actual_position(
                    mode=mode,
                    target_lev=target_lev,
                    target_inv=target_inv,
                    reason="STARTUP"
                )

                if not sync_ok:

                    log_to_file(
                        f"⚠️ [STARTUP_SYNC] "
                        f"{mode} 실패 "
                        f"→ 매매 보류"
                    )

                    time.sleep(5)
                    continue

                startup_position_synced[
                    mode
                ] = True

                log_to_file(
                    f"✅ [STARTUP_SYNC] "
                    f"{mode} 완료 "
                    f"| HOLDING="
                    f"{LIVE_CONFIG.get(
                        f'{prefix}_HOLDING_DIRECTION',
                        'NEUTRAL'
                    )}"
                )

            # =================================================
            # 9. PERIODIC 실제 계좌 재동기화
            # =================================================

            if (
                now_ts
                - last_position_reconcile_time.get(
                    mode,
                    0
                )
                >= POSITION_RECONCILE_INTERVAL
            ):

                _reconcile_actual_position(
                    mode=mode,
                    target_lev=target_lev,
                    target_inv=target_inv,
                    reason="PERIODIC"
                )

                last_position_reconcile_time[
                    mode
                ] = now_ts

            # =================================================
            # 10. 시장시간 확인
            # =================================================

            try:

                check_pre_market_time()

            except Exception:

                pass

            try:

                market_time_open = (
                    check_market_time()
                )

                if not market_time_open:

                    time.sleep(10)
                    continue

            except Exception as market_time_e:

                log_to_file(
                    f"⚠️ [MARKET_TIME] "
                    f"확인 실패: {market_time_e}"
                )

            # =================================================
            # 11. 시장 데이터
            # =================================================

            try:

                df_market = (
                    fetch_market_dataframe(
                        analysis_ticker,
                        mode=mode
                    )
                )

            except Exception as data_e:

                log_to_file(
                    f"❌ [{mode}] "
                    f"시장 데이터 조회 실패 "
                    f"| {data_e}"
                )

                time.sleep(5)
                continue

            if (
                df_market is None
                or df_market.empty
                or len(df_market) < 6
            ):

                log_to_file(
                    f"⚠️ [{mode}] "
                    f"시장 데이터 부족 "
                    f"| BARS="
                    f"{0 if df_market is None else len(df_market)}"
                )

                time.sleep(5)
                continue

            # =================================================
            # 12. QUANT ENGINE
            # =================================================

            try:

                if mode == "KOR":

                    quant_result = (
                        kor_quant_engine(
                            df_market
                        )
                    )

                else:

                    quant_result = (
                        usa_quant_engine(
                            df_market
                        )
                    )

            except Exception as quant_e:

                log_to_file(
                    f"❌ [{mode}] "
                    f"QUANT ENGINE 오류 "
                    f"→ 기존 방향 유지 "
                    f"| {quant_e}\n"
                    f"{traceback.format_exc()}"
                )

                time.sleep(5)
                continue

            if not isinstance(
                quant_result,
                dict
            ):

                time.sleep(5)
                continue

            # =================================================
            # 13. QUANT DIRECTION
            # =================================================

            quant_direction = str(
                quant_result.get(
                    f"{prefix}_QUANT_DIRECTION",
                    quant_result.get(
                        "TREND_DIRECTION",
                        "NEUTRAL"
                    )
                )
                or "NEUTRAL"
            ).upper().strip()

            if quant_direction not in (
                "BULLISH",
                "BEARISH",
                "NEUTRAL"
            ):

                quant_direction = "NEUTRAL"

            # =================================================
            # 14. MARKET TYPE
            # =================================================

            market_type = quant_result.get(
                f"{prefix}_MARKET_TYPE"
            )

            if market_type is None:

                market_type = quant_result.get(
                    "MARKET_TYPE"
                )

            if market_type is None:

                market_type = quant_result.get(
                    "CURRENT_RESOLVED_MARKET_TYPE"
                )

            if market_type is None:

                market_type = LIVE_CONFIG.get(
                    f"{prefix}_MARKET_TYPE"
                )

            if market_type is None:

                market_type = LIVE_CONFIG.get(
                    "CURRENT_RESOLVED_MARKET_TYPE",
                    "SIDEWAYS"
                )

            market_type = str(
                market_type or "SIDEWAYS"
            ).upper().strip()

            if market_type in (
                "TREND",
                "TRENDING",
                "TREND_MARKET",
                "TRENDING_MARKET"
            ):

                market_type = "TREND"

            elif market_type in (
                "SIDEWAYS",
                "RANGE",
                "RANGING",
                "SIDEWAY"
            ):

                market_type = "SIDEWAYS"

            else:

                market_type = "SIDEWAYS"

            # =================================================
            # 15. SCORE
            # =================================================

            try:

                bull_score = float(
                    quant_result.get(
                        f"{prefix}_BULL_SCORE",
                        quant_result.get(
                            "BULL_SCORE",
                            0
                        )
                    )
                    or 0
                )

            except Exception:

                bull_score = 0.0

            try:

                bear_score = float(
                    quant_result.get(
                        f"{prefix}_BEAR_SCORE",
                        quant_result.get(
                            "BEAR_SCORE",
                            0
                        )
                    )
                    or 0
                )

            except Exception:

                bear_score = 0.0

            # =================================================
            # 16. REASON
            # =================================================

            reason = str(
                quant_result.get(
                    f"{prefix}_QUANT_REASON",
                    quant_result.get(
                        "REASON",
                        "사유 없음"
                    )
                )
            )

            # =================================================
            # 17. 상태 저장
            # =================================================

            with STATE_LOCK:

                LIVE_CONFIG[
                    f"{prefix}_MARKET_TYPE"
                ] = market_type

                LIVE_CONFIG[
                    "CURRENT_RESOLVED_MARKET_TYPE"
                ] = market_type

                LIVE_CONFIG[
                    f"{prefix}_QUANT_DIRECTION"
                ] = quant_direction

                # ★ 여기서는 HOLDING_DIRECTION을
                # 절대로 QUANT_DIRECTION으로 덮어쓰지 않는다.

            # =================================================
            # 18. 현재 실제 보유 방향
            # =================================================

            holding_direction = str(
                LIVE_CONFIG.get(
                    f"{prefix}_HOLDING_DIRECTION",
                    "NEUTRAL"
                )
                or "NEUTRAL"
            ).upper().strip()

            if holding_direction not in (
                "BULLISH",
                "BEARISH",
                "NEUTRAL"
            ):

                holding_direction = "NEUTRAL"

            # =================================================
            # 19. ★ 현재 계좌 다시 확인
            #
            # 동시보유 여부까지 여기서 확인
            # =================================================

            actual_position = _get_actual_position(
                mode,
                target_lev,
                target_inv
            )

            if not actual_position.get(
                "ok",
                False
            ):

                log_to_file(
                    f"⚠️ [{mode}] "
                    f"주문 전 실제 계좌 확인 실패 "
                    f"→ 주문 차단"
                )

                time.sleep(5)
                continue

            actual_direction = (
                actual_position["direction"]
            )

            lev_qty = (
                actual_position["lev_qty"]
            )

            inv_qty = (
                actual_position["inv_qty"]
            )

            dual_holding = (
                actual_position["dual_holding"]
            )

            # =================================================
            # ★ 양방향 동시보유 절대 차단
            # =================================================

            if dual_holding:

                log_to_all(
                    COL_DECI,
                    f"🚨 [{mode}] "
                    f"DUAL HOLDING → 자동주문 차단 "
                    f"| LEV={lev_qty} "
                    f"| INV={inv_qty} "
                    f"| QUANT={quant_direction}"
                )

                _reconcile_actual_position(
                    mode,
                    target_lev,
                    target_inv,
                    reason="DUAL_HOLDING_BLOCK"
                )

                time.sleep(10)
                continue

            # =================================================
            # ★ 실제 계좌와 CONFIG 불일치 시
            # 주문 전에 반드시 교정
            # =================================================

            if (
                holding_direction
                != actual_direction
            ):

                log_to_file(
                    f"🔧 [{mode}] "
                    f"주문 전 실제계좌 기준 교정 "
                    f"| CONFIG={holding_direction} "
                    f"→ ACTUAL={actual_direction}"
                )

                _reconcile_actual_position(
                    mode,
                    target_lev,
                    target_inv,
                    reason="PRE_ORDER_RECONCILE"
                )

                holding_direction = str(
                    LIVE_CONFIG.get(
                        f"{prefix}_HOLDING_DIRECTION",
                        "NEUTRAL"
                    )
                    or "NEUTRAL"
                ).upper().strip()

            # =================================================
            # 20. ENGINE SWITCH / NEW ENTRY
            # =================================================

            engine_actual_switch = _safe_bool(
                quant_result.get(
                    f"{prefix}_ACTUAL_SWITCH",
                    False
                ),
                default=False
            )

            engine_new_entry = _safe_bool(
                quant_result.get(
                    f"{prefix}_NEW_ENTRY",
                    False
                ),
                default=False
            )

            switch_from = quant_result.get(
                f"{prefix}_SWITCH_FROM"
            )

            switch_to = quant_result.get(
                f"{prefix}_SWITCH_TO"
            )

            if switch_from is not None:

                switch_from = str(
                    switch_from
                ).upper().strip()

            if switch_to is not None:

                switch_to = str(
                    switch_to
                ).upper().strip()

            # =================================================
            # 21. USA SWITCH 안전장치
            #
            # 실제 계좌 방향을 기준으로만 판단
            # =================================================

            actual_switch = False

            if (
                holding_direction
                in ("BULLISH", "BEARISH")
                and quant_direction
                in ("BULLISH", "BEARISH")
                and holding_direction
                != quant_direction
            ):

                if mode == "USA":

                    # ★ 엔진 switch가 없더라도
                    # 실제 보유와 QUANT가 반대면 후보.
                    actual_switch = True

                    switch_from = holding_direction
                    switch_to = quant_direction

                    log_to_file(
                        f"🛡️ [USA_SWITCH_SAFETY] "
                        f"실제 보유/QUANT 반대 확인 "
                        f"| HOLDING={holding_direction} "
                        f"| QUANT={quant_direction}"
                    )

                else:

                    actual_switch = engine_actual_switch

                    if actual_switch:

                        switch_from = holding_direction
                        switch_to = quant_direction

            # =================================================
            # KOR도 SWITCH 안전 검증
            # =================================================

            if mode == "KOR":

                if (
                    holding_direction
                    in ("BULLISH", "BEARISH")
                    and quant_direction
                    in ("BULLISH", "BEARISH")
                    and holding_direction
                    != quant_direction
                    and engine_actual_switch
                ):

                    actual_switch = True

                    switch_from = holding_direction
                    switch_to = quant_direction

            # =================================================
            # SWITCH 검증
            # =================================================

            if actual_switch:

                if holding_direction not in (
                    "BULLISH",
                    "BEARISH"
                ):

                    actual_switch = False

                elif switch_from != holding_direction:

                    actual_switch = False

                elif switch_to != quant_direction:

                    actual_switch = False

                elif holding_direction == quant_direction:

                    actual_switch = False

                elif quant_direction not in (
                    "BULLISH",
                    "BEARISH"
                ):

                    actual_switch = False

            # =================================================
            # 22. NEW ENTRY CONFIRM
            # =================================================

            new_entry = False

            if holding_direction == "NEUTRAL":

                new_entry = (
                    _update_new_entry_confirmation(
                        prefix,
                        quant_direction
                    )
                )

            else:

                _reset_new_entry_confirmation(
                    prefix,
                    f"현재 보유={holding_direction}"
                )

            # =================================================
            # 23. NEW ENTRY 검증
            # =================================================

            if new_entry:

                if holding_direction != "NEUTRAL":

                    new_entry = False

                elif quant_direction not in (
                    "BULLISH",
                    "BEARISH"
                ):

                    new_entry = False

            # =================================================
            # 24. ★ OPENING_CONFIRM
            #
            # 장초반에도 QUANT 분석은 계속한다.
            # 그러나 실제 주문은 차단한다.
            # =================================================

            try:

                opening_guard = (
                    is_market_opening_guard(
                        mode
                    )
                )

            except Exception as opening_e:

                log_to_file(
                    f"⚠️ [{mode}] "
                    f"OPENING_GUARD 오류 "
                    f"| {opening_e}"
                )

                opening_guard = False

            # ★ OPENING_CONFIRM은 실제 장초반 가드 시간에만 수행한다.
            # 장중에는 OPENING_CONFIRM이 주문을 차단하면 안 된다.
            if opening_guard:

                opening_confirmed = (
                    _update_opening_confirmation(
                        prefix,
                        quant_direction
                    )
                )

            else:

                # 장초반 시간이 지나면 OPENING_CONFIRM은 더 이상
                # 주문 승인 조건으로 사용하지 않는다.
                opening_confirmed = True

                opening_guard_logged[
                    mode
                ] = False

            # =================================================
            # 25. 주문 신호
            # =================================================

            order_signal = (
                actual_switch
                or new_entry
            )

            confirm_count = (
                new_entry_confirm_state[
                    prefix
                ]["count"]
            )

            confirm_direction = (
                new_entry_confirm_state[
                    prefix
                ]["direction"]
            )

            opening_count = (
                opening_confirm_state[
                    prefix
                ]["count"]
            )

            opening_direction = (
                opening_confirm_state[
                    prefix
                ]["direction"]
            )

            # =================================================
            # ★ 핵심 분석 로그
            # =================================================

            log_to_file(
                f"🔍 [{mode} QUANT ANALYSIS] "
                f"HOLDING={holding_direction} "
                f"| ACTUAL={actual_direction} "
                f"| QUANT={quant_direction} "
                f"| ENGINE_SWITCH={engine_actual_switch} "
                f"| SWITCH_SIGNAL={actual_switch} "
                f"| ENGINE_NEW={engine_new_entry} "
                f"| NEW_ENTRY={new_entry} "
                f"| NEW_CONFIRM="
                f"{confirm_count}/"
                f"{NEW_ENTRY_CONFIRM_REQUIRED} "
                f"| OPENING_CONFIRM="
                f"{opening_count}/"
                f"{OPENING_CONFIRM_REQUIRED} "
                f"| OPENING_OK={opening_confirmed} "
                f"| DUAL={dual_holding} "
                f"| OBSERVATION="
                f"{_is_observation_mode()} "
                f"| BULL="
                f"{bull_score:.0f} "
                f"| BEAR="
                f"{bear_score:.0f} "
                f"| {reason}"
            )

            # =================================================
            # 26. ★ OPENING GUARD
            #
            # 신호는 분석하지만 주문은 차단
            # =================================================

            if opening_guard:

                log_to_all(
                    COL_SUMM,
                    f"☕ [OPENING_CONFIRM] "
                    f"{mode} "
                    f"| HOLDING={holding_direction} "
                    f"| QUANT={quant_direction} "
                    f"| CONFIRM="
                    f"{opening_count}/"
                    f"{OPENING_CONFIRM_REQUIRED} "
                    f"| 주문 차단"
                )

                if not opening_guard_logged.get(
                    mode,
                    False
                ):

                    log_to_all(
                        COL_DECI,
                        f"☕ [OPENING_GUARD] "
                        f"{mode} "
                        f"| QUANT 분석 계속 "
                        f"| OPENING_CONFIRM="
                        f"{opening_count}/"
                        f"{OPENING_CONFIRM_REQUIRED} "
                        f"| 실제 주문 차단"
                    )

                    opening_guard_logged[
                        mode
                    ] = True

                time.sleep(10)
                continue

            # =================================================
            # 27. OPENING_CONFIRM 미충족
            #
            # 장초반 guard가 끝났더라도
            # 독립된 OPENING_CONFIRM이 부족하면 차단
            # =================================================

            if not opening_confirmed:

                log_to_all(
                    COL_SUMM,
                    f"☕ [OPENING_CONFIRM_WAIT] "
                    f"{mode} "
                    f"| HOLDING={holding_direction} "
                    f"| QUANT={quant_direction} "
                    f"| CONFIRM="
                    f"{opening_count}/"
                    f"{OPENING_CONFIRM_REQUIRED} "
                    f"| 주문 차단"
                )

                time.sleep(10)
                continue

            # =================================================
            # 28. ★ OBSERVATION MODE
            #
            # 여기서는 절대로 실제 주문 상태를 변경하지 않는다.
            #
            # 특히 기존 코드의 문제:
            #
            # 🚨 DIRECT QUANT SWITCH
            # ↓
            # Telegram
            # ↓
            # execute_decision()
            #
            # 를 제거했다.
            # =================================================

            if _is_observation_mode():

                if actual_switch:

                    log_to_all(
                        COL_DECI,
                        f"👀 [{mode} SWITCH SIGNAL] "
                        f"{holding_direction} → "
                        f"{quant_direction} "
                        f"| 실제 주문 없음 "
                        f"| HOLDING 유지 "
                        f"| LEV={lev_qty} "
                        f"| INV={inv_qty}"
                    )

                    send_telegram_message(
                        f"👀 [{mode} OBSERVATION SWITCH SIGNAL]\n"
                        f"{holding_direction} → "
                        f"{quant_direction}\n"
                        f"실제 주문 없음\n"
                        f"실제 보유 = {holding_direction}\n"
                        f"LEV={lev_qty}\n"
                        f"INV={inv_qty}\n"
                        f"BULL={bull_score:.0f}\n"
                        f"BEAR={bear_score:.0f}\n"
                        f"CONFIRM={confirm_count}/"
                        f"{NEW_ENTRY_CONFIRM_REQUIRED}\n"
                        f"OPENING={opening_count}/"
                        f"{OPENING_CONFIRM_REQUIRED}\n"
                        f"{reason}"
                    )

                    log_to_all(
                        COL_DECI,
                        f"👁️ [OBSERVATION_COMPLETE] "
                        f"{mode} "
                        f"| SIGNAL={quant_direction} "
                        f"| HOLDING={holding_direction} "
                        f"| HOLDING_DIRECTION 변경 없음 "
                        f"| 실제 주문 없음"
                    )

                elif new_entry:

                    log_to_all(
                        COL_DECI,
                        f"👀 [{mode} NEW ENTRY SIGNAL] "
                        f"NEUTRAL → "
                        f"{quant_direction} "
                        f"| 실제 주문 없음"
                    )

                # ★ 관망모드에서는 여기서 종료
                # 실제 execute_decision() 절대 호출하지 않는다.

                time.sleep(10)
                continue

            # =================================================
            # 29. ★ 실제 매매 모드
            # =================================================

            # =================================================
            # SWITCH
            # =================================================

            if actual_switch:

                # ---------------------------------------------
                # 주문 직전 최종 계좌 확인
                # ---------------------------------------------

                pre_order_position = _get_actual_position(
                    mode,
                    target_lev,
                    target_inv
                )

                if not pre_order_position.get(
                    "ok",
                    False
                ):

                    log_to_all(
                        COL_DECI,
                        f"🛑 [{mode}] "
                        f"SWITCH 주문 직전 계좌확인 실패 "
                        f"→ 주문 차단"
                    )

                    time.sleep(5)
                    continue

                # ---------------------------------------------
                # 양방향이면 절대 실행하지 않음
                # ---------------------------------------------

                if pre_order_position[
                    "dual_holding"
                ]:

                    log_to_all(
                        COL_DECI,
                        f"🚨 [{mode}] "
                        f"SWITCH 직전 DUAL HOLDING "
                        f"→ 주문 차단"
                    )

                    time.sleep(10)
                    continue

                # ---------------------------------------------
                # 실제 계좌 방향 재검증
                # ---------------------------------------------

                if (
                    pre_order_position["direction"]
                    != holding_direction
                ):

                    log_to_all(
                        COL_DECI,
                        f"🛑 [{mode}] "
                        f"SWITCH 직전 HOLDING 불일치 "
                        f"| CONFIG={holding_direction} "
                        f"| ACTUAL="
                        f"{pre_order_position['direction']} "
                        f"→ 주문 차단"
                    )

                    _reconcile_actual_position(
                        mode,
                        target_lev,
                        target_inv,
                        reason="SWITCH_PRE_ORDER_MISMATCH"
                    )

                    time.sleep(5)
                    continue

                # ---------------------------------------------
                # ★ 실제 주문 SIGNAL
                # ---------------------------------------------

                log_to_all(
                    COL_DECI,
                    f"🚨 [{mode} SWITCH SIGNAL] "
                    f"{holding_direction} → "
                    f"{quant_direction} "
                    f"| 실제 주문 시작"
                )

                send_telegram_message(
                    f"🚨 [{mode} SWITCH ORDER START]\n"
                    f"{holding_direction} → "
                    f"{quant_direction}\n"
                    f"BULL={bull_score:.0f}\n"
                    f"BEAR={bear_score:.0f}\n"
                    f"{reason}"
                )

                _reset_new_entry_confirmation(
                    prefix,
                    "ACTUAL_SWITCH"
                )

                try:

                    decision_result = (
                        execute_decision(
                            quant_direction
                        )
                    )

                    executed_result = (
                        _was_order_executed(
                            decision_result
                        )
                    )

                    order_success = (
                        _check_order_success(
                            decision_result
                        )
                    )

                    if not (
                        executed_result
                        and order_success
                    ):

                        log_to_all(
                            COL_DECI,
                            f"❌ [{mode}] "
                            f"SWITCH ORDER FAILED "
                            f"| EXECUTED="
                            f"{executed_result} "
                            f"| SUCCESS="
                            f"{order_success} "
                            f"| HOLDING 유지="
                            f"{holding_direction}"
                        )

                        time.sleep(5)
                        continue

                    # -----------------------------------------
                    # ★ 주문 접수 성공
                    # -----------------------------------------

                    log_to_all(
                        COL_DECI,
                        f"📤 [{mode}] "
                        f"SWITCH ORDER ACCEPTED "
                        f"| 실제 체결 확인 대기 "
                        f"| HOLDING_DIRECTION 변경 안 함"
                    )

                    # -----------------------------------------
                    # ★ 실제 체결 확인
                    # -----------------------------------------

                    fill_confirmed = (
                        _wait_for_actual_fill(
                            mode=mode,
                            target_lev=target_lev,
                            target_inv=target_inv,
                            expected_direction=quant_direction
                        )
                    )

                    if not fill_confirmed:

                        log_to_all(
                            COL_DECI,
                            f"🛑 [{mode}] "
                            f"SWITCH 실제 체결 미확인 "
                            f"| HOLDING_DIRECTION 변경 안 함 "
                            f"| 기존={holding_direction}"
                        )

                        _reconcile_actual_position(
                            mode,
                            target_lev,
                            target_inv,
                            reason="SWITCH_FILL_NOT_CONFIRMED"
                        )

                        time.sleep(10)
                        continue

                    # -----------------------------------------
                    # ★ 최종 계좌 재확인
                    # -----------------------------------------

                    final_sync = (
                        _reconcile_actual_position(
                            mode,
                            target_lev,
                            target_inv,
                            reason="AFTER_SWITCH_FILL_CONFIRMED"
                        )
                    )

                    if not final_sync:

                        log_to_all(
                            COL_DECI,
                            f"⚠️ [{mode}] "
                            f"SWITCH 체결은 확인됐지만 "
                            f"최종 계좌 동기화 실패"
                        )

                        time.sleep(10)
                        continue

                    final_direction = str(
                        LIVE_CONFIG.get(
                            f"{prefix}_HOLDING_DIRECTION",
                            "NEUTRAL"
                        )
                        or "NEUTRAL"
                    ).upper().strip()

                    if (
                        final_direction
                        != quant_direction
                    ):

                        log_to_all(
                            COL_DECI,
                            f"🚨 [{mode}] "
                            f"SWITCH 최종 방향 불일치 "
                            f"| EXPECTED={quant_direction} "
                            f"| ACTUAL={final_direction}"
                        )

                        time.sleep(10)
                        continue

                    with STATE_LOCK:

                        LIVE_CONFIG[
                            f"{prefix}_BARS_SINCE_SWITCH"
                        ] = 0

                        LIVE_CONFIG[
                            f"{prefix}_BARS_SINCE_NEUTRAL"
                        ] = 0

                    last_position_reconcile_time[
                        mode
                    ] = time.time()

                    # -----------------------------------------
                    # ★★★ 실제 SWITCH 완료
                    # -----------------------------------------

                    log_to_all(
                        COL_DECI,
                        f"✅ [{mode} SWITCH EXECUTED + CONFIRMED] "
                        f"{holding_direction} → "
                        f"{final_direction} "
                        f"| 실제 계좌 확인 완료"
                    )

                    send_telegram_message(
                        f"✅ [{mode} SWITCH CONFIRMED]\n"
                        f"{holding_direction} → "
                        f"{final_direction}\n"
                        f"실제 체결 확인 완료\n"
                        f"LEV={pre_order_position['lev_qty']}\n"
                        f"→ 최종 LEV/INV 계좌 재확인 완료"
                    )

                except Exception as decision_e:

                    log_to_all(
                        COL_DECI,
                        f"❌ [{mode}] "
                        f"SWITCH 주문 예외 "
                        f"| {decision_e}\n"
                        f"{traceback.format_exc()}"
                    )

                    log_to_file(
                        f"🛡️ [{mode}] "
                        f"SWITCH 예외 "
                        f"→ HOLDING_DIRECTION 유지 "
                        f"| {holding_direction}"
                    )

            # =================================================
            # 30. ★ NEW ENTRY
            # =================================================

            elif new_entry:

                # ---------------------------------------------
                # 주문 직전 실제 계좌 확인
                # ---------------------------------------------

                pre_order_position = _get_actual_position(
                    mode,
                    target_lev,
                    target_inv
                )

                if not pre_order_position.get(
                    "ok",
                    False
                ):

                    log_to_all(
                        COL_DECI,
                        f"🛑 [{mode}] "
                        f"NEW ENTRY 직전 계좌확인 실패 "
                        f"→ 주문 차단"
                    )

                    time.sleep(5)
                    continue

                # ---------------------------------------------
                # NEUTRAL이어야만 신규진입 가능
                # ---------------------------------------------

                if (
                    pre_order_position["direction"]
                    != "NEUTRAL"
                ):

                    log_to_all(
                        COL_DECI,
                        f"🛑 [{mode}] "
                        f"NEW ENTRY 차단 "
                        f"| 실제 계좌="
                        f"{pre_order_position['direction']} "
                        f"| 예상=NEUTRAL"
                    )

                    _reconcile_actual_position(
                        mode,
                        target_lev,
                        target_inv,
                        reason="NEW_ENTRY_PRE_ORDER_MISMATCH"
                    )

                    _reset_new_entry_confirmation(
                        prefix,
                        "PRE_ORDER_POSITION_MISMATCH"
                    )

                    time.sleep(5)
                    continue

                if pre_order_position[
                    "dual_holding"
                ]:

                    log_to_all(
                        COL_DECI,
                        f"🚨 [{mode}] "
                        f"NEW ENTRY DUAL HOLDING "
                        f"→ 주문 차단"
                    )

                    time.sleep(10)
                    continue

                # ---------------------------------------------
                # 실제 주문 시작
                # ---------------------------------------------

                log_to_all(
                    COL_SUMM,
                    f"🚀 [{mode} NEW ENTRY ORDER START] "
                    f"NEUTRAL → "
                    f"{quant_direction} "
                    f"| CONFIRM="
                    f"{confirm_count}/"
                    f"{NEW_ENTRY_CONFIRM_REQUIRED}"
                )

                send_telegram_message(
                    f"🚀 [{mode} NEW ENTRY ORDER START]\n"
                    f"NEUTRAL → "
                    f"{quant_direction}\n"
                    f"CONFIRM={confirm_count}/"
                    f"{NEW_ENTRY_CONFIRM_REQUIRED}\n"
                    f"BULL={bull_score:.0f}\n"
                    f"BEAR={bear_score:.0f}\n"
                    f"{reason}"
                )

                try:

                    decision_result = (
                        execute_decision(
                            quant_direction
                        )
                    )

                    executed_result = (
                        _was_order_executed(
                            decision_result
                        )
                    )

                    order_success = (
                        _check_order_success(
                            decision_result
                        )
                    )

                    if not (
                        executed_result
                        and order_success
                    ):

                        log_to_all(
                            COL_DECI,
                            f"❌ [{mode}] "
                            f"NEW ENTRY ORDER FAILED "
                            f"| EXECUTED="
                            f"{executed_result} "
                            f"| SUCCESS="
                            f"{order_success}"
                        )

                        _reset_new_entry_confirmation(
                            prefix,
                            "NEW_ENTRY_ORDER_FAILED"
                        )

                        time.sleep(5)
                        continue

                    # -----------------------------------------
                    # 주문 접수 성공
                    # -----------------------------------------

                    log_to_all(
                        COL_DECI,
                        f"📤 [{mode}] "
                        f"NEW ENTRY ORDER ACCEPTED "
                        f"| 실제 체결 확인 대기"
                    )

                    # -----------------------------------------
                    # 실제 체결 확인
                    # -----------------------------------------

                    fill_confirmed = (
                        _wait_for_actual_fill(
                            mode=mode,
                            target_lev=target_lev,
                            target_inv=target_inv,
                            expected_direction=quant_direction
                        )
                    )

                    if not fill_confirmed:

                        log_to_all(
                            COL_DECI,
                            f"🛑 [{mode}] "
                            f"NEW ENTRY 실제 체결 미확인 "
                            f"| HOLDING_DIRECTION 변경 안 함"
                        )

                        _reconcile_actual_position(
                            mode,
                            target_lev,
                            target_inv,
                            reason="NEW_ENTRY_FILL_NOT_CONFIRMED"
                        )

                        _reset_new_entry_confirmation(
                            prefix,
                            "FILL_NOT_CONFIRMED"
                        )

                        time.sleep(10)
                        continue

                    # -----------------------------------------
                    # 최종 계좌 확인
                    # -----------------------------------------

                    final_sync = (
                        _reconcile_actual_position(
                            mode,
                            target_lev,
                            target_inv,
                            reason="AFTER_NEW_ENTRY_FILL_CONFIRMED"
                        )
                    )

                    if not final_sync:

                        log_to_all(
                            COL_DECI,
                            f"⚠️ [{mode}] "
                            f"NEW ENTRY 체결 확인 후 "
                            f"최종 계좌 동기화 실패"
                        )

                        time.sleep(10)
                        continue

                    final_direction = str(
                        LIVE_CONFIG.get(
                            f"{prefix}_HOLDING_DIRECTION",
                            "NEUTRAL"
                        )
                        or "NEUTRAL"
                    ).upper().strip()

                    if (
                        final_direction
                        != quant_direction
                    ):

                        log_to_all(
                            COL_DECI,
                            f"🚨 [{mode}] "
                            f"NEW ENTRY 최종 방향 불일치 "
                            f"| EXPECTED={quant_direction} "
                            f"| ACTUAL={final_direction}"
                        )

                        time.sleep(10)
                        continue

                    with STATE_LOCK:

                        LIVE_CONFIG[
                            f"{prefix}_BARS_SINCE_SWITCH"
                        ] = 0

                        LIVE_CONFIG[
                            f"{prefix}_BARS_SINCE_NEUTRAL"
                        ] = 0

                    _reset_new_entry_confirmation(
                        prefix,
                        "NEW_ENTRY_CONFIRMED"
                    )

                    last_position_reconcile_time[
                        mode
                    ] = time.time()

                    # -----------------------------------------
                    # ★ 실제 신규진입 완료
                    # -----------------------------------------

                    log_to_all(
                        COL_DECI,
                        f"✅ [{mode} NEW ENTRY "
                        f"EXECUTED + CONFIRMED] "
                        f"NEUTRAL → "
                        f"{final_direction} "
                        f"| 실제 계좌 확인 완료"
                    )

                    send_telegram_message(
                        f"✅ [{mode} NEW ENTRY CONFIRMED]\n"
                        f"NEUTRAL → "
                        f"{final_direction}\n"
                        f"실제 체결 확인 완료\n"
                        f"실제 계좌 동기화 완료"
                    )

                except Exception as decision_e:

                    log_to_all(
                        COL_DECI,
                        f"❌ [{mode}] "
                        f"NEW ENTRY 주문 예외 "
                        f"| {decision_e}\n"
                        f"{traceback.format_exc()}"
                    )

                    log_to_file(
                        f"🛡️ [{mode}] "
                        f"NEW ENTRY 예외 "
                        f"→ HOLDING_DIRECTION 유지"
                    )

                    _reset_new_entry_confirmation(
                        prefix,
                        "NEW_ENTRY_ORDER_EXCEPTION"
                    )

            # =================================================
            # 31. 매매 없음
            # =================================================

            else:

                if holding_direction == "NEUTRAL":

                    if quant_direction in (
                        "BULLISH",
                        "BEARISH"
                    ):

                        log_to_all(
                            COL_SUMM,
                            f"⏳ [SIGNAL_HOLD] "
                            f"{mode} "
                            f"| HOLDING=NEUTRAL "
                            f"| QUANT="
                            f"{quant_direction} "
                            f"| CONFIRM="
                            f"{confirm_count}/"
                            f"{NEW_ENTRY_CONFIRM_REQUIRED}"
                        )

                    else:

                        log_to_all(
                            COL_SUMM,
                            f"➡️ [SIGNAL_HOLD] "
                            f"{mode} "
                            f"| HOLDING=NEUTRAL "
                            f"| QUANT=NEUTRAL "
                            f"| BULL="
                            f"{bull_score:.0f} "
                            f"| BEAR="
                            f"{bear_score:.0f}"
                        )

                else:

                    log_to_all(
                        COL_SUMM,
                        f"➡️ [SIGNAL_HOLD] "
                        f"{mode} "
                        f"| HOLDING="
                        f"{holding_direction} "
                        f"| QUANT="
                        f"{quant_direction} "
                        f"| BULL="
                        f"{bull_score:.0f} "
                        f"| BEAR="
                        f"{bear_score:.0f} "
                        f"| SWITCH="
                        f"{actual_switch} "
                        f"| NEW_ENTRY=False "
                        f"| GEMINI=OFF"
                    )

            # =================================================
            # 32. 루프
            # =================================================

            time.sleep(10)

        # =====================================================
        # 전체 예외
        # =====================================================

        except Exception as e:

            log_to_file(
                f"❌ [DATA_THREAD] "
                f"메인 루프 예외: "
                f"{e}\n"
                f"{traceback.format_exc()}"
            )

            time.sleep(10)

# ==============================================================================
# 🧠 KOR / USA 분리형 Gemini AI 분석
# ==============================================================================
# ==============================================================================
# 🧠 AI 결과 저장
# ==============================================================================

def apply_gemini_mode_result(
    response,
    mode="KOR"
):
    """
    =========================================================
    [FINAL - KOR / USA Gemini 결과 처리]
    =========================================================

    목적
    ---------------------------------------------------------
    1. Gemini JSON 응답 안전 파싱
    2. Markdown 코드블록 제거
    3. JSON 앞뒤 불필요한 텍스트 제거
    4. JSON 파싱 실패 시 자동 복구
    5. AI_MARKET_STATE 검증
    6. AI_TREND_DIRECTION 검증
    7. AI_CONFIRM 검증
    8. AI_CONFIDENCE 검증
    9. AI_SUMMARY 길이 제한
    10. KOR / USA 상태 완전 분리
    11. Gemini가 Quant 방향을 변경하지 않음
    12. 잘못된 AI 결과는 안전한 기본값으로 처리
    13. 최종 매매 방향은 data_thread()가 결정

    ★ 매우 중요
    ---------------------------------------------------------
    이 함수는 절대로 주문하지 않는다.

    이 함수는 단순히 Gemini의 분석 결과를
    LIVE_CONFIG에 저장한다.

    실제 스위칭 승인 여부는 data_thread()에서

        Quant 스위칭 후보
        +
        AI 방향 == Quant 방향
        +
        AI_CONFIDENCE >= 0.70
        +
        AI 결과가 STALE 아님

    을 모두 만족할 때만 결정한다.

    Gemini 오류
        → False 반환
        → data_thread()에서 기존 방향 유지

    =========================================================
    """

    # =========================================================
    # 0. MODE 정규화
    # =========================================================

    mode = str(
        mode or ""
    ).upper().strip()

    if mode not in (
        "KOR",
        "USA"
    ):

        log_to_file(
            f"⚠️ [AI] 잘못된 MODE={mode}"
        )

        return False

    prefix = (
        "KOR"
        if mode == "KOR"
        else "USA"
    )

    # =========================================================
    # 1. RESPONSE 검사
    # =========================================================

    if response is None:

        log_to_file(
            f"⚠️ [{mode} AI] "
            f"Gemini response=None"
        )

        return False

    # =========================================================
    # 2. response.text 추출
    # =========================================================

    try:

        text = getattr(
            response,
            "text",
            None
        )

    except Exception as e:

        log_to_file(
            f"❌ [{mode} AI] "
            f"response.text 접근 실패 "
            f"| {e}"
        )

        return False

    if text is None:

        log_to_file(
            f"⚠️ [{mode} AI] "
            f"Gemini text 없음"
        )

        return False

    text = str(
        text
    ).strip()

    if not text:

        log_to_file(
            f"⚠️ [{mode} AI] "
            f"Gemini 빈 응답"
        )

        return False

    # =========================================================
    # 3. RAW RESPONSE 로그
    # =========================================================

    log_to_file(
        f"🧾 [{mode} AI] "
        f"Gemini RAW RESPONSE:\n"
        f"{text}"
    )

    # =========================================================
    # 4. Markdown 코드블록 제거
    # =========================================================

    try:

        text = re.sub(
            r"```json",
            "",
            text,
            flags=re.IGNORECASE
        )

        text = re.sub(
            r"```",
            "",
            text
        )

        text = text.strip()

    except Exception as e:

        log_to_file(
            f"⚠️ [{mode} AI] "
            f"Markdown 제거 실패 "
            f"| {e}"
        )

        return False

    # =========================================================
    # 5. JSON 객체 추출
    #
    # Gemini가 혹시
    #
    # 설명...
    # {
    #   ...
    # }
    #
    # 형태로 보내더라도 JSON 부분만 사용
    # =========================================================

    first_brace = text.find(
        "{"
    )

    last_brace = text.rfind(
        "}"
    )

    if (
        first_brace < 0
        or last_brace <= first_brace
    ):

        log_to_file(
            f"❌ [{mode} AI] "
            f"JSON 객체를 찾을 수 없음 "
            f"| TEXT={text[:2000]}"
        )

        return False

    text = text[
        first_brace:
        last_brace + 1
    ].strip()

    # =========================================================
    # 6. JSON 파싱
    # =========================================================

    parsed = None

    try:

        parsed = json.loads(
            text
        )

    except json.JSONDecodeError as json_e:

        log_to_file(
            f"⚠️ [{mode} AI] "
            f"1차 JSON 파싱 실패 "
            f"| {json_e}"
        )

        # =====================================================
        # 6-1. 자동 복구
        # =====================================================

        try:

            repaired_text = (
                _repair_gemini_json(
                    text
                )
            )

        except Exception as repair_e:

            log_to_file(
                f"⚠️ [{mode} AI] "
                f"JSON 자동 복구 함수 오류 "
                f"| {repair_e}"
            )

            repaired_text = None

        # =====================================================
        # 6-2. 복구된 JSON 재파싱
        # =====================================================

        if repaired_text:

            try:

                parsed = json.loads(
                    repaired_text
                )

                log_to_file(
                    f"🔧 [{mode} AI] "
                    f"JSON 자동 복구 성공"
                )

            except json.JSONDecodeError as repair_json_e:

                log_to_file(
                    f"❌ [{mode} AI] "
                    f"JSON 자동 복구 실패 "
                    f"| {repair_json_e}"
                )

    # =========================================================
    # 7. 최종 JSON 실패
    # =========================================================

    if parsed is None:

        log_to_file(
            f"❌ [{mode} AI] "
            f"Gemini JSON 처리 실패 "
            f"→ Quant 유지\n"
            f"JSON={text[:2000]}"
        )

        return False

    # =========================================================
    # 8. JSON 객체 타입 확인
    # =========================================================

    if not isinstance(
        parsed,
        dict
    ):

        log_to_file(
            f"❌ [{mode} AI] "
            f"JSON 객체가 dict가 아님 "
            f"| TYPE={type(parsed)} "
            f"→ Quant 유지"
        )

        return False

    # =========================================================
    # 9. AI MARKET STATE
    # =========================================================

    ai_state = str(
        parsed.get(
            "AI_MARKET_STATE",
            "RANGE"
        )
        or "RANGE"
    ).upper().strip()

    allowed_states = (
        "STRONG_UP",
        "STRONG_DOWN",
        "WEAK_UP",
        "WEAK_DOWN",
        "TREND_UP",
        "TREND_DOWN",
        "RANGE"
    )

    if ai_state not in allowed_states:

        log_to_file(
            f"⚠️ [{mode} AI] "
            f"잘못된 AI_MARKET_STATE="
            f"{ai_state} "
            f"→ RANGE"
        )

        ai_state = "RANGE"

    # =========================================================
    # 10. AI TREND DIRECTION
    # =========================================================

    ai_direction = str(
        parsed.get(
            "AI_TREND_DIRECTION",
            "NEUTRAL"
        )
        or "NEUTRAL"
    ).upper().strip()

    if ai_direction not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        log_to_file(
            f"⚠️ [{mode} AI] "
            f"잘못된 AI_TREND_DIRECTION="
            f"{ai_direction} "
            f"→ NEUTRAL"
        )

        ai_direction = "NEUTRAL"

    # =========================================================
    # 11. AI CONFIRM
    #
    # Gemini가 true를 보내더라도
    # 여기서는 단순 결과로만 저장한다.
    #
    # 실제 승인 여부는 data_thread()가 결정한다.
    # =========================================================

    raw_confirm = parsed.get(
        "AI_CONFIRM",
        False
    )

    if isinstance(
        raw_confirm,
        str
    ):

        ai_confirm = (
            raw_confirm
            .strip()
            .upper()
            in (
                "TRUE",
                "1",
                "YES",
                "ON",
                "Y"
            )
        )

    elif isinstance(
        raw_confirm,
        bool
    ):

        ai_confirm = raw_confirm

    else:

        ai_confirm = bool(
            raw_confirm
        )

    # =========================================================
    # 12. AI CONFIDENCE
    # =========================================================

    try:

        ai_confidence = float(
            parsed.get(
                "AI_CONFIDENCE",
                0.0
            )
            or 0.0
        )

    except (
        ValueError,
        TypeError
    ):

        ai_confidence = 0.0

    # NaN / Infinity 방지
    try:

        if not math.isfinite(
            ai_confidence
        ):

            ai_confidence = 0.0

    except Exception:

        ai_confidence = 0.0

    # 0.0 ~ 1.0 제한
    ai_confidence = max(
        0.0,
        min(
            1.0,
            ai_confidence
        )
    )

    # =========================================================
    # 13. AI SUMMARY
    # =========================================================

    summary = str(
        parsed.get(
            "AI_SUMMARY",
            ""
        )
        or ""
    ).strip()

    # 줄바꿈 정리
    summary = (
        summary
        .replace("\r", " ")
        .replace("\n", " ")
    )

    # 공백 정리
    summary = re.sub(
        r"\s+",
        " ",
        summary
    ).strip()

    # 120자 제한
    if len(summary) > 120:

        summary = (
            summary[:120]
            + "..."
        )

    # =========================================================
    # 14. 현재 Quant 방향 읽기
    #
    # ★ 중요
    #
    # 여기서는 Quant 방향을 변경하지 않는다.
    # 단지 현재 Quant 방향을 기록한다.
    # =========================================================

    try:

        if mode == "KOR":

            quant_direction = str(
                LIVE_CONFIG.get(
                    "KOR_QUANT_DIRECTION",
                    LIVE_CONFIG.get(
                        "KOR_TREND_DIRECTION",
                        "NEUTRAL"
                    )
                )
                or "NEUTRAL"
            ).upper().strip()

        else:

            quant_direction = str(
                LIVE_CONFIG.get(
                    "USA_QUANT_DIRECTION",
                    LIVE_CONFIG.get(
                        "USA_TREND_DIRECTION",
                        "NEUTRAL"
                    )
                )
                or "NEUTRAL"
            ).upper().strip()

    except Exception:

        quant_direction = "NEUTRAL"

    if quant_direction not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        quant_direction = "NEUTRAL"

    # =========================================================
    # 15. 분석 시각
    #
    # ★ data_thread()에서 사용하는
    #    AI_TIMESTAMP와 일관되게 time.time() 사용
    # =========================================================

    ai_timestamp = time.time()

    # =========================================================
    # 16. AI와 Quant 관계
    # =========================================================

    if ai_direction == "NEUTRAL":

        ai_relation = "AI_NEUTRAL"

    elif ai_direction == quant_direction:

        ai_relation = "AI_CONFIRM"

    else:

        ai_relation = "AI_CONFLICT"

    # =========================================================
    # 17. KOR / USA 상태 저장
    # =========================================================

    with STATE_LOCK:

        # -----------------------------------------------------
        # 시장 상태
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_MARKET_STATE"
        ] = ai_state

        # -----------------------------------------------------
        # AI 방향
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_TREND_DIRECTION"
        ] = ai_direction

        # -----------------------------------------------------
        # AI CONFIRM
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_CONFIRM"
        ] = ai_confirm

        # -----------------------------------------------------
        # Confidence
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_CONFIDENCE"
        ] = ai_confidence

        # -----------------------------------------------------
        # Summary
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_SUMMARY"
        ] = summary

        # -----------------------------------------------------
        # Quant 당시 방향
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_QUANT_DIRECTION"
        ] = quant_direction

        # -----------------------------------------------------
        # AI 분석 timestamp
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_TIMESTAMP"
        ] = ai_timestamp

        # -----------------------------------------------------
        # 호환용 LAST_UPDATE
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_LAST_UPDATE"
        ] = ai_timestamp

        # -----------------------------------------------------
        # AI 상태
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_STATUS"
        ] = "SUCCESS"

        # -----------------------------------------------------
        # AI 관계
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_RELATION"
        ] = ai_relation

        # -----------------------------------------------------
        # AI AGE
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_AGE_SECONDS"
        ] = 0

        # -----------------------------------------------------
        # 방금 받은 결과이므로 STALE=False
        # -----------------------------------------------------

        LIVE_CONFIG[
            f"{prefix}_AI_STALE"
        ] = False

    # =========================================================
    # 18. 통합 AI 상태
    #
    # 주의:
    # 실제 매매 판단은 KOR/USA 개별 값을 사용한다.
    # =========================================================

    with STATE_LOCK:

        LIVE_CONFIG[
            "AI_MARKET_STATE"
        ] = ai_state

        LIVE_CONFIG[
            "AI_TREND_DIRECTION"
        ] = ai_direction

        LIVE_CONFIG[
            "AI_CONFIRM"
        ] = ai_confirm

        LIVE_CONFIG[
            "AI_CONFIDENCE"
        ] = ai_confidence

        LIVE_CONFIG[
            "AI_SUMMARY"
        ] = summary

        LIVE_CONFIG[
            "AI_TIMESTAMP"
        ] = ai_timestamp

    # =========================================================
    # 19. Google Sheet 기록
    # =========================================================

    try:

        log_to_sheet_col(
            COL_AI_SUMM,
            summary
        )

    except Exception as sheet_summary_e:

        log_to_file(
            f"⚠️ [{mode} AI] "
            f"AI SUMMARY Sheet 기록 실패 "
            f"| {sheet_summary_e}"
        )

    try:

        log_to_sheet_col(
            COL_AI_CONFIRM,
            ai_confirm
        )

    except Exception as sheet_confirm_e:

        log_to_file(
            f"⚠️ [{mode} AI] "
            f"AI CONFIRM Sheet 기록 실패 "
            f"| {sheet_confirm_e}"
        )

    # =========================================================
    # 20. 최종 로그
    # =========================================================

    log_to_file(
        f"✅ [{mode} AI] "
        f"Gemini 결과 적용 완료 "
        f"| AI={ai_direction} "
        f"| STATE={ai_state} "
        f"| CONFIRM={ai_confirm} "
        f"| CONF={ai_confidence:.2f} "
        f"| QUANT={quant_direction} "
        f"| RELATION={ai_relation} "
        f"| SUMMARY={summary}"
    )

    # =========================================================
    # 21. 안전성 확인
    #
    # ★ 이 함수에서는 절대로
    #
    # LIVE_CONFIG[
    #     f"{prefix}_TREND_DIRECTION"
    # ]
    #
    # 을 변경하지 않는다.
    #
    # 즉 Gemini가 BULLISH를 반환했다고 해서
    # Quant가 BEARISH인 상태를 BULLISH로 바꾸지 않는다.
    # =========================================================

    return True

# ==============================================================================
# 🔧 V11.1 Gemini JSON 자동 복구
# ==============================================================================

def _repair_gemini_json(text):
    """
    =========================================================
    [V11.1 Gemini JSON Repair]
    =========================================================

    목적
    ---------------------------------------------------------
    Gemini 응답이 중간에서 잘렸을 경우
    가능한 범위에서 JSON을 복구한다.

    예:

    {
        "AI_TREND_DIRECTION": "BULLISH",
        "AI_CONFIRM": true,
        "AI_SUMMARY": "상승 추세 유지

    ↓

    {
        "AI_TREND_DIRECTION": "BULLISH",
        "AI_CONFIRM": true,
        "AI_SUMMARY": "상승 추세 유지"
    }

    ※ 완전히 깨진 JSON을 억지로 복구하지 않는다.
    ※ 복구 불가능하면 None 반환.
    """

    if not text:
        return None

    text = str(
        text
    ).strip()

    # =====================================================
    # 1. 최대한 JSON 객체 시작점 확보
    # =====================================================

    first_brace = text.find("{")

    if first_brace < 0:
        return None

    text = text[
        first_brace:
    ]

    # =====================================================
    # 2. 문자열 상태 추적
    # =====================================================

    result = []
    in_string = False
    escaped = False

    for char in text:

        if escaped:

            result.append(char)
            escaped = False
            continue

        if char == "\\":

            result.append(char)

            if in_string:
                escaped = True

            continue

        if char == '"':

            in_string = not in_string

            result.append(char)

            continue

        result.append(char)

    repaired = "".join(
        result
    ).rstrip()

    # =====================================================
    # 3. 문자열이 열려 있으면 닫기
    # =====================================================

    if in_string:

        repaired += '"'

    # =====================================================
    # 4. 닫히지 않은 배열 / 객체 확인
    # =====================================================

    stack = []

    in_string = False
    escaped = False

    for char in repaired:

        if escaped:

            escaped = False
            continue

        if char == "\\":

            if in_string:
                escaped = True

            continue

        if char == '"':

            in_string = not in_string
            continue

        if in_string:
            continue

        if char == "{":

            stack.append("}")

        elif char == "[":

            stack.append("]")

        elif char in (
            "}",
            "]"
        ):

            if stack and stack[-1] == char:

                stack.pop()

    # =====================================================
    # 5. 불완전한 마지막 필드 제거
    # =====================================================
    #
    # 문자열을 닫았더라도
    #
    # "AI_SUMMARY": "상승 추세 유지",
    #
    # 처럼 마지막 comma가 남을 수 있다.
    #
    # =====================================================

    repaired = re.sub(
        r",\s*$",
        "",
        repaired
    )

    # =====================================================
    # 6. 객체 닫기
    # =====================================================

    while stack:

        repaired += stack.pop()

    repaired = repaired.strip()

    # =====================================================
    # 7. 최종 검증
    # =====================================================

    try:

        json.loads(
            repaired
        )

        return repaired

    except Exception:

        # =================================================
        # 마지막 fallback
        # =================================================

        try:

            # 마지막 완전한 comma 이전까지 잘라냄
            last_comma = repaired.rfind(",")

            if last_comma > 0:

                fallback = (
                    repaired[
                        :last_comma
                    ]
                    + "}"
                )

                json.loads(
                    fallback
                )

                return fallback

        except Exception:

            pass

    return None

# ==============================================================================

def request_gemini_mode_analysis(
    df,
    quant_result,
    mode="KOR",
    switch_event=False,
    switch_from=None,
    switch_to=None,
    switch_reason=""
):
    """
    =========================================================
    [Gemini 스위칭 최종 승인 엔진]
    =========================================================

    핵심 원칙
    ---------------------------------------------------------
    1. Quant가 1차 스위칭 후보를 만든다.
    2. 실제 BULLISH ↔ BEARISH 전환 후보일 때만 Gemini 호출.
    3. Gemini는 해당 스위칭을 최종 승인/거부한다.
    4. AI_CONFIRM=True
       + AI 방향 == switch_to
       + AI_CONFIDENCE >= 0.70
       → 스위칭 승인
    5. 위 조건 중 하나라도 실패
       → 스위칭 거부
       → 기존 방향 유지
    6. Gemini 오류/응답 실패
       → 스위칭 거부
       → 기존 방향 유지
    7. Gemini가 Quant와 반대 방향을 임의로 결정하지 않는다.
    8. JSON 객체 하나만 반환하도록 요청한다.

    반환
    ---------------------------------------------------------
    성공 → Gemini response 객체
    실패 → None
    """

    # =========================================================
    # 0. 기본 설정
    # =========================================================

    mode = str(
        mode or ""
    ).upper().strip()

    if mode not in (
        "KOR",
        "USA"
    ):
        return None

    # =========================================================
    # 1. 스위칭 정보 정규화
    # =========================================================

    switch_from = str(
        switch_from or ""
    ).upper().strip()

    switch_to = str(
        switch_to or ""
    ).upper().strip()

    switch_event = bool(
        switch_event
    )

    if switch_from not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):
        switch_from = None

    if switch_to not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):
        switch_to = None

    # =========================================================
    # ★ 실제 스위칭인지 확인
    # =========================================================

    real_switch_event = (
        switch_event
        and switch_from in (
            "BULLISH",
            "BEARISH"
        )
        and switch_to in (
            "BULLISH",
            "BEARISH"
        )
        and switch_from != switch_to
    )

    # =========================================================
    # ★ 중요
    #
    # 이 함수는 "스위칭 승인" 용도로만 호출하는 것을
    # 기본 전제로 한다.
    #
    # 실제 스위칭 이벤트가 아니면 Gemini를 호출하지 않는다.
    # =========================================================

    if not real_switch_event:

        log_to_file(
            f"ℹ️ [{mode} AI] "
            f"실제 스위칭 이벤트 아님 "
            f"→ Gemini 호출하지 않음"
        )

        return None

    # =========================================================
    # 2. API KEY
    # =========================================================

    try:

        api_key = (
            GEMINI_API_KEY
            if "GEMINI_API_KEY" in globals()
            else LIVE_CONFIG.get(
                "GEMINI_API_KEY"
            )
        )

    except Exception:

        api_key = None

    if not api_key:

        log_to_file(
            f"❌ [{mode} AI] "
            f"GEMINI API KEY 없음 "
            f"→ 스위칭 승인 불가"
        )

        return None

    # =========================================================
    # 3. DataFrame 검사
    # =========================================================

    if (
        df is None
        or not isinstance(
            df,
            pd.DataFrame
        )
        or df.empty
    ):

        log_to_file(
            f"❌ [{mode} AI] "
            f"시장 데이터 없음 "
            f"→ 스위칭 승인 불가"
        )

        return None

    # =========================================================
    # 4. 최근 30봉
    # =========================================================

    try:

        recent_df = (
            df.tail(30)
            .copy()
        )

    except Exception:

        recent_df = df.copy()

    # =========================================================
    # 5. DataFrame → JSON
    # =========================================================

    try:

        recent_records = []

        for _, row in recent_df.iterrows():

            record = {}

            for column, value in row.items():

                try:

                    if pd.isna(value):

                        record[
                            str(column)
                        ] = None

                    elif isinstance(
                        value,
                        (
                            np.integer,
                            np.floating
                        )
                    ):

                        record[
                            str(column)
                        ] = float(value)

                    elif isinstance(
                        value,
                        (
                            pd.Timestamp,
                            datetime.datetime
                        )
                    ):

                        record[
                            str(column)
                        ] = str(value)

                    else:

                        record[
                            str(column)
                        ] = str(value)

                except Exception:

                    record[
                        str(column)
                    ] = str(value)

            recent_records.append(
                record
            )

    except Exception as dataframe_e:

        log_to_file(
            f"❌ [{mode} AI] "
            f"시장 데이터 변환 실패 "
            f"| {dataframe_e}"
        )

        return None

    # =========================================================
    # 6. Quant 결과
    # =========================================================

    if not isinstance(
        quant_result,
        dict
    ):

        quant_result = {}

    try:

        quant_json = json.dumps(
            quant_result,
            ensure_ascii=False,
            default=str
        )

    except Exception:

        quant_json = str(
            quant_result
        )

    # =========================================================
    # 7. Quant 방향
    # =========================================================

    if mode == "KOR":

        quant_direction = str(
            quant_result.get(
                "KOR_TREND_DIRECTION",
                quant_result.get(
                    "TREND_DIRECTION",
                    LIVE_CONFIG.get(
                        "KOR_QUANT_DIRECTION",
                        LIVE_CONFIG.get(
                            "KOR_TREND_DIRECTION",
                            "NEUTRAL"
                        )
                    )
                )
            )
            or "NEUTRAL"
        ).upper().strip()

    else:

        quant_direction = str(
            quant_result.get(
                "USA_TREND_DIRECTION",
                quant_result.get(
                    "TREND_DIRECTION",
                    LIVE_CONFIG.get(
                        "USA_QUANT_DIRECTION",
                        LIVE_CONFIG.get(
                            "USA_TREND_DIRECTION",
                            "NEUTRAL"
                        )
                    )
                )
            )
            or "NEUTRAL"
        ).upper().strip()

    if quant_direction not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        quant_direction = "NEUTRAL"

    # =========================================================
    # 8. 현재 종목
    # =========================================================

    ticker_candidates = [

        LIVE_CONFIG.get(
            "CURRENT_TICKER"
        ),

        LIVE_CONFIG.get(
            "CURRENT_SYMBOL"
        ),

        LIVE_CONFIG.get(
            "TICKER"
        ),

        LIVE_CONFIG.get(
            "SYMBOL"
        ),

        LIVE_CONFIG.get(
            "TRADING_TICKER"
        ),

    ]

    ticker = "UNKNOWN"

    for item in ticker_candidates:

        if item is not None:

            value = str(
                item
            ).strip().upper()

            if value:

                ticker = value

                break

    # =========================================================
    # 9. SYSTEM INSTRUCTION
    # =========================================================

    system_instruction = """
당신은 단기 자동매매 시스템의
스위칭 최종 승인 검증 AI입니다.

이번 요청은 일반적인 시장 전망을 묻는 것이 아닙니다.

Quant 엔진이 이미 다음과 같은
실제 방향 전환 후보를 만들었습니다.

BULLISH → BEARISH
또는
BEARISH → BULLISH

당신의 역할은
"지금 이 스위칭을 실행해도 되는가?"
를 검증하는 것입니다.

반드시 독립적으로 판단하십시오.

그러나 Quant의 방향을 임의로 수정하거나
새로운 매매 방향을 만들어내지 마십시오.

---------------------------------------------------------
최종 승인 규칙
---------------------------------------------------------

AI_CONFIRM=true가 되려면 다음 조건을 모두 만족해야 합니다.

1. 제시된 switch_to 방향이
   최근 단기 시장 데이터와 일치한다.

2. 단순한 일시적 반등/하락이 아니라
   실제 방향 전환 가능성이 충분하다.

3. 최근 1분 모멘텀과 5분 모멘텀이
   스위칭 방향을 지지한다.

4. 가격과 이동평균 관계가
   스위칭 방향을 지지한다.

5. 가짜 돌파 또는 단순 노이즈 가능성이
   상대적으로 낮다.

6. 스위칭 방향이 가까운 시간 동안
   지속될 가능성이 있다고 판단한다.

7. AI_CONFIDENCE가 0.70 이상이어야 한다.

---------------------------------------------------------
AI_CONFIRM 의미
---------------------------------------------------------

true
→ 지금 제시된 스위칭 방향을
  최종 승인할 수 있다고 판단

false
→ 지금 스위칭하기에는 충분한 확인이 되지 않음

중요:

AI_CONFIRM=false이면
스위칭을 승인하지 마십시오.

---------------------------------------------------------
AI_TREND_DIRECTION
---------------------------------------------------------

반드시 다음 중 하나:

BULLISH
BEARISH
NEUTRAL

스위칭 승인 요청에서는
가능하면 switch_to와 일치해야 합니다.

---------------------------------------------------------
AI_CONFIDENCE
---------------------------------------------------------

0.0 ~ 1.0

스위칭 방향에 대한 확신도입니다.

특히 스위칭 승인에서는
0.70 미만이면 AI_CONFIRM=true를
주지 마십시오.

---------------------------------------------------------
AI_MARKET_STATE
---------------------------------------------------------

다음 중 하나만 사용:

STRONG_UP
STRONG_DOWN
WEAK_UP
WEAK_DOWN
TREND_UP
TREND_DOWN
RANGE

---------------------------------------------------------
스위칭 검증
---------------------------------------------------------

다음을 종합적으로 판단하십시오.

1. 최근 1분 모멘텀
2. 최근 5분 모멘텀
3. 가격과 이동평균 관계
4. 단기 추세
5. 추세 전환 강도
6. 반전 지속 가능성
7. 급격한 되돌림 가능성
8. 가짜 돌파 가능성
9. 단순 노이즈 여부
10. 현재 시점이 너무 늦은 전환인지 여부

특히 다음 질문에 답하는 것처럼 판단하십시오.

"지금 이 순간 실제로 스위칭해도 되는가?"

---------------------------------------------------------
중요
---------------------------------------------------------

AI는 보수적으로 판단하십시오.

확신이 부족하면
AI_CONFIRM=false를 반환하십시오.

반드시 JSON 객체 하나만 반환하십시오.

Markdown을 사용하지 마십시오.

JSON 밖에 설명하지 마십시오.

반드시 다음 5개 필드를 사용하십시오.

{
  "AI_MARKET_STATE": "RANGE",
  "AI_TREND_DIRECTION": "NEUTRAL",
  "AI_CONFIRM": false,
  "AI_CONFIDENCE": 0.50,
  "AI_SUMMARY": "짧은 한 줄"
}

AI_SUMMARY는 120자 이내의
한국어 한 줄로 작성하십시오.
"""

    # =========================================================
    # 10. USER PROMPT
    # =========================================================

    user_prompt = f"""
=========================================================
🚨 스위칭 최종 승인 요청
=========================================================

시장:
{mode}

종목:
{ticker}

현재 방향:
{switch_from}

Quant가 제시한 새로운 방향:
{switch_to}

Quant 현재 방향:
{quant_direction}

스위칭 사유:
{switch_reason}

=========================================================
핵심 질문
=========================================================

지금

{switch_from} → {switch_to}

로 실제 스위칭해도 되는지 판단하십시오.

이것은 단순한 시장 전망 질문이 아닙니다.

"지금 이 순간 스위칭을 승인해도 되는가?"

를 판단하십시오.

다음 사항을 집중적으로 확인하십시오.

- 실제 추세 전환인가?
- 단순 반등/하락인가?
- 가짜 돌파인가?
- 최근 1분 모멘텀이 새 방향을 지지하는가?
- 최근 5분 모멘텀이 새 방향을 지지하는가?
- 가격과 이동평균 관계가 새 방향을 지지하는가?
- 전환 후 지속 가능성이 있는가?
- 현재 전환이 너무 늦지는 않았는가?

Quant 결과:

{quant_json}

최근 1분봉 데이터:

{json.dumps(
    recent_records,
    ensure_ascii=False,
    default=str
)}

=========================================================
최종 판단
=========================================================

AI_CONFIRM=true
→ 현재 {switch_from} → {switch_to} 스위칭 승인 가능

AI_CONFIRM=false
→ 현재 스위칭 승인하지 않음
→ 기존 {switch_from} 방향 유지

반드시 JSON 하나만 반환하십시오.
"""

    # =========================================================
    # 11. TEST MODE
    # =========================================================

    try:

        test_mode = LIVE_CONFIG.get(
            "GEMINI_TEST_MODE",
            GEMINI_TEST_MODE
            if "GEMINI_TEST_MODE" in globals()
            else False
        )

    except Exception:

        test_mode = False

    if isinstance(
        test_mode,
        str
    ):

        test_mode = (
            test_mode
            .strip()
            .upper()
            in (
                "TRUE",
                "1",
                "YES",
                "ON",
                "Y"
            )
        )

    else:

        test_mode = bool(
            test_mode
        )

    log_to_file(
        f"🧠 [{mode} AI SWITCH] "
        f"Gemini 최종 승인 요청 "
        f"| {switch_from} → {switch_to} "
        f"| QUANT={quant_direction} "
        f"| TEST={test_mode}"
    )

    # =========================================================
    # 12. Gemini API 호출
    # =========================================================

    max_attempts = 3

    retry_delays = [
        3,
        8,
        15
    ]

    response = None

    for attempt in range(
        1,
        max_attempts + 1
    ):

        try:

            client = genai.Client(
                api_key=api_key
            )

            response = (
                client.models.generate_content(
                    model=GEMINI_MODEL,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(

                        system_instruction=(
                            system_instruction
                        ),

                        max_output_tokens=800,

                        response_mime_type=(
                            "application/json"
                        )
                    )
                )
            )

            if response is not None:

                response_text = getattr(
                    response,
                    "text",
                    None
                )

                if response_text:

                    log_to_file(
                        f"🧾 [{mode} AI SWITCH] "
                        f"Gemini RAW RESPONSE:\n"
                        f"{response_text}"
                    )

                    # =================================================
                    # JSON 파싱
                    # =================================================

                    try:

                        ai_data = json.loads(
                            response_text
                        )

                        # ---------------------------------------------
                        # 방향
                        # ---------------------------------------------

                        ai_direction = str(
                            ai_data.get(
                                "AI_TREND_DIRECTION",
                                "NEUTRAL"
                            )
                            or "NEUTRAL"
                        ).upper().strip()

                        if ai_direction not in (
                            "BULLISH",
                            "BEARISH",
                            "NEUTRAL"
                        ):

                            ai_direction = "NEUTRAL"

                        # ---------------------------------------------
                        # STATE
                        # ---------------------------------------------

                        ai_state = str(
                            ai_data.get(
                                "AI_MARKET_STATE",
                                "RANGE"
                            )
                            or "RANGE"
                        ).upper().strip()

                        if ai_state not in (
                            "STRONG_UP",
                            "STRONG_DOWN",
                            "WEAK_UP",
                            "WEAK_DOWN",
                            "TREND_UP",
                            "TREND_DOWN",
                            "RANGE"
                        ):

                            ai_state = "RANGE"

                        # ---------------------------------------------
                        # CONFIRM
                        # ---------------------------------------------

                        ai_confirm = ai_data.get(
                            "AI_CONFIRM",
                            False
                        )

                        if isinstance(
                            ai_confirm,
                            str
                        ):

                            ai_confirm = (
                                ai_confirm
                                .strip()
                                .upper()
                                in (
                                    "TRUE",
                                    "1",
                                    "YES",
                                    "ON",
                                    "Y"
                                )
                            )

                        else:

                            ai_confirm = bool(
                                ai_confirm
                            )

                        # ---------------------------------------------
                        # CONFIDENCE
                        # ---------------------------------------------

                        try:

                            ai_confidence = float(
                                ai_data.get(
                                    "AI_CONFIDENCE",
                                    0.0
                                )
                            )

                        except (
                            ValueError,
                            TypeError
                        ):

                            ai_confidence = 0.0

                        ai_confidence = max(
                            0.0,
                            min(
                                1.0,
                                ai_confidence
                            )
                        )

                        # ---------------------------------------------
                        # SUMMARY
                        # ---------------------------------------------

                        ai_summary = str(
                            ai_data.get(
                                "AI_SUMMARY",
                                ""
                            )
                            or ""
                        ).strip()

                        # =================================================
                        # ★ 서버 측 최종 안전 검증
                        #
                        # Gemini가 AI_CONFIRM=true라고 하더라도
                        # 다음 조건이 모두 맞아야 실제 승인.
                        # =================================================

                        server_confirm = (

                            ai_confirm

                            and ai_direction
                            == switch_to

                            and ai_confidence
                            >= 0.70

                        )

                        # =================================================
                        # LIVE_CONFIG 저장
                        # =================================================

                        LIVE_CONFIG[
                            "CONFIDENCE_SCORE"
                        ] = ai_confidence

                        LIVE_CONFIG[
                            "AI_CONFIDENCE"
                        ] = ai_confidence

                        LIVE_CONFIG[
                            f"{mode}_AI_CONFIDENCE"
                        ] = ai_confidence

                        LIVE_CONFIG[
                            "AI_TREND_DIRECTION"
                        ] = ai_direction

                        LIVE_CONFIG[
                            f"{mode}_AI_TREND_DIRECTION"
                        ] = ai_direction

                        LIVE_CONFIG[
                            "AI_MARKET_STATE"
                        ] = ai_state

                        LIVE_CONFIG[
                            f"{mode}_AI_MARKET_STATE"
                        ] = ai_state

                        LIVE_CONFIG[
                            "AI_CONFIRM"
                        ] = ai_confirm

                        LIVE_CONFIG[
                            f"{mode}_AI_CONFIRM"
                        ] = ai_confirm

                        LIVE_CONFIG[
                            "AI_SUMMARY"
                        ] = ai_summary

                        LIVE_CONFIG[
                            f"{mode}_AI_SUMMARY"
                        ] = ai_summary

                        # =================================================
                        # ★ 스위칭 승인 결과
                        # =================================================

                        LIVE_CONFIG[
                            "AI_SWITCH_EVENT"
                        ] = True

                        LIVE_CONFIG[
                            "AI_SWITCH_FROM"
                        ] = switch_from

                        LIVE_CONFIG[
                            "AI_SWITCH_TO"
                        ] = switch_to

                        LIVE_CONFIG[
                            "AI_SWITCH_CONFIRM"
                        ] = server_confirm

                        LIVE_CONFIG[
                            f"{mode}_AI_SWITCH_CONFIRM"
                        ] = server_confirm

                        LIVE_CONFIG[
                            "AI_SWITCH_CONFIDENCE"
                        ] = ai_confidence

                        LIVE_CONFIG[
                            f"{mode}_AI_SWITCH_CONFIDENCE"
                        ] = ai_confidence

                        # =================================================
                        # ★ 최종 로그
                        # =================================================

                        if server_confirm:

                            log_to_file(
                                f"✅ [{mode} AI SWITCH APPROVED] "
                                f"{switch_from} → {switch_to} "
                                f"| AI={ai_direction} "
                                f"| CONFIRM={ai_confirm} "
                                f"| SERVER_APPROVED=True "
                                f"| CONF={ai_confidence:.2f} "
                                f"| STATE={ai_state} "
                                f"| SUMMARY={ai_summary}"
                            )

                        else:

                            log_to_file(
                                f"🛑 [{mode} AI SWITCH REJECTED] "
                                f"{switch_from} → {switch_to} "
                                f"| AI={ai_direction} "
                                f"| CONFIRM={ai_confirm} "
                                f"| SERVER_APPROVED=False "
                                f"| CONF={ai_confidence:.2f} "
                                f"| STATE={ai_state} "
                                f"| SUMMARY={ai_summary}"
                            )

                        return response

                    except Exception as parse_e:

                        log_to_file(
                            f"❌ [{mode} AI SWITCH] "
                            f"JSON 파싱 실패 "
                            f"| {parse_e}"
                        )

                        return None

                else:

                    log_to_file(
                        f"⚠️ [{mode} AI SWITCH] "
                        f"Gemini text 응답 없음 "
                        f"| ATTEMPT="
                        f"{attempt}/{max_attempts}"
                    )

            else:

                log_to_file(
                    f"⚠️ [{mode} AI SWITCH] "
                    f"response=None "
                    f"| ATTEMPT="
                    f"{attempt}/{max_attempts}"
                )

        except Exception as gemini_e:

            error_text = str(
                gemini_e
            )

            is_503 = (
                "503" in error_text
                or "UNAVAILABLE"
                in error_text.upper()
                or "high demand"
                in error_text.lower()
            )

            if is_503:

                log_to_file(
                    f"⚠️ [{mode} AI SWITCH] "
                    f"Gemini 503 UNAVAILABLE "
                    f"| ATTEMPT="
                    f"{attempt}/{max_attempts}"
                )

                if attempt < max_attempts:

                    wait_seconds = (
                        retry_delays[
                            attempt - 1
                        ]
                    )

                    log_to_file(
                        f"⏳ [{mode} AI SWITCH] "
                        f"503 재시도 "
                        f"| {wait_seconds}초"
                    )

                    time.sleep(
                        wait_seconds
                    )

                    continue

            log_to_file(
                f"❌ [{mode} AI SWITCH] "
                f"Gemini API 호출 실패 "
                f"| ATTEMPT="
                f"{attempt}/{max_attempts} "
                f"| {gemini_e}\n"
                f"{traceback.format_exc()}"
            )

            break

    # =========================================================
    # 13. 최종 실패
    # =========================================================

    LIVE_CONFIG[
        "AI_SWITCH_CONFIRM"
    ] = False

    LIVE_CONFIG[
        f"{mode}_AI_SWITCH_CONFIRM"
    ] = False

    log_to_file(
        f"🛑 [{mode} AI SWITCH] "
        f"Gemini 최종 승인 실패 "
        f"| {switch_from} → {switch_to} "
        f"→ 스위칭 거부 "
        f"→ 기존 방향 유지"
    )

    return None

# ==============================================================================
# 🧠 AI 실행
# ==============================================================================

def run_mode_ai_analysis(
    df,
    mode,
    quant_result,
    switch_event=False,
    switch_from=None,
    switch_to=None,
    switch_reason=""
):
    """
    =========================================================
    [KOR / USA Gemini 스위칭 최종 승인 실행]
    =========================================================

    핵심 구조
    ---------------------------------------------------------
    Quant 스위칭 후보
            ↓
    Gemini 즉시 호출
            ↓
    AI_CONFIRM
            ↓
    AI 방향 == switch_to
            ↓
    AI_CONFIDENCE >= 0.70
            ↓
    최종 스위칭 승인
            ↓
    data_thread()가 실제 주문
    ---------------------------------------------------------

    Gemini는 평상시 정기 호출하지 않는다.

    실제 BULLISH ↔ BEARISH 스위칭 후보가
    발생했을 때만 호출한다.

    Gemini 실패
        → 스위칭 거부
        → 기존 방향 유지
    """

    # =========================================================
    # 1. MODE
    # =========================================================

    mode = str(
        mode or ""
    ).upper().strip()

    if mode not in (
        "KOR",
        "USA"
    ):

        log_to_file(
            f"⚠️ [AI] 잘못된 MODE={mode}"
        )

        return False

    # =========================================================
    # 2. Gemini 활성화 확인
    # =========================================================

    if not GEMINI_ENABLED:

        log_to_file(
            f"🛑 [{mode} AI] "
            f"Gemini 비활성화 "
            f"→ 스위칭 승인 불가"
        )

        if mode == "KOR":

            LIVE_CONFIG[
                "KOR_AI_SWITCH_CONFIRM"
            ] = False

        else:

            LIVE_CONFIG[
                "USA_AI_SWITCH_CONFIRM"
            ] = False

        return False

    # =========================================================
    # 3. Quant 결과
    # =========================================================

    if not isinstance(
        quant_result,
        dict
    ):

        quant_result = {}

    # =========================================================
    # 4. Quant 방향
    # =========================================================

    try:

        quant_direction = str(
            quant_result.get(
                "USA_TREND_DIRECTION"
                if mode == "USA"
                else "KOR_TREND_DIRECTION",
                quant_result.get(
                    "TREND_DIRECTION",
                    "NEUTRAL"
                )
            )
            or "NEUTRAL"
        ).upper().strip()

    except Exception:

        quant_direction = "NEUTRAL"

    if quant_direction not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        quant_direction = "NEUTRAL"

    # =========================================================
    # 5. 스위칭 정보 정규화
    # =========================================================

    switch_from = str(
        switch_from or ""
    ).upper().strip()

    switch_to = str(
        switch_to or ""
    ).upper().strip()

    switch_event = bool(
        switch_event
    )

    if switch_from not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        switch_from = None

    if switch_to not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        switch_to = None

    # =========================================================
    # ★ 실제 스위칭 이벤트
    # =========================================================

    real_switch_event = (
        switch_event
        and switch_from in (
            "BULLISH",
            "BEARISH"
        )
        and switch_to in (
            "BULLISH",
            "BEARISH"
        )
        and switch_from != switch_to
    )

    # =========================================================
    # ★ 이 함수는 스위칭 승인 전용
    #
    # 실제 스위칭이 아니면 Gemini 호출하지 않는다.
    # =========================================================

    if not real_switch_event:

        log_to_file(
            f"ℹ️ [{mode} AI] "
            f"스위칭 이벤트 없음 "
            f"→ Gemini 호출하지 않음"
        )

        return False

    # =========================================================
    # 6. Quant 방향과 switch_to 일치 확인
    # =========================================================

    if quant_direction != switch_to:

        log_to_file(
            f"🛑 [{mode} AI SWITCH] "
            f"Quant 방향과 switch_to 불일치 "
            f"| QUANT={quant_direction} "
            f"| SWITCH_TO={switch_to} "
            f"→ 승인 요청 취소"
        )

        LIVE_CONFIG[
            f"{mode}_AI_SWITCH_CONFIRM"
        ] = False

        return False

    # =========================================================
    # 7. 분석 시작
    # =========================================================

    log_to_file(
        f"🧠 [{mode} AI SWITCH] "
        f"스위칭 순간 Gemini 호출 "
        f"| {switch_from} → {switch_to} "
        f"| QUANT={quant_direction}"
    )

    # =========================================================
    # 8. Gemini 호출
    # =========================================================

    try:

        response = request_gemini_mode_analysis(
            df=df,
            mode=mode,
            quant_result=quant_result,
            switch_event=True,
            switch_from=switch_from,
            switch_to=switch_to,
            switch_reason=switch_reason
        )

        # =====================================================
        # 9. 응답 없음
        # =====================================================

        if response is None:

            log_to_file(
                f"🛑 [{mode} AI SWITCH] "
                f"Gemini 응답 없음 "
                f"→ 스위칭 거부 "
                f"→ 기존 방향 유지"
            )

            LIVE_CONFIG[
                f"{mode}_AI_SWITCH_CONFIRM"
            ] = False

            return False

        # =====================================================
        # 10. Gemini 결과 적용
        # =====================================================

        success = apply_gemini_mode_result(
            response,
            mode=mode
        )

        if not success:

            log_to_file(
                f"🛑 [{mode} AI SWITCH] "
                f"Gemini 결과 적용 실패 "
                f"→ 스위칭 거부"
            )

            LIVE_CONFIG[
                f"{mode}_AI_SWITCH_CONFIRM"
            ] = False

            return False

        # =====================================================
        # 11. AI 결과 읽기
        # =====================================================

        ai_direction = str(
            LIVE_CONFIG.get(
                f"{mode}_AI_TREND_DIRECTION",
                "NEUTRAL"
            )
            or "NEUTRAL"
        ).upper().strip()

        ai_state = str(
            LIVE_CONFIG.get(
                f"{mode}_AI_MARKET_STATE",
                "UNKNOWN"
            )
            or "UNKNOWN"
        ).upper().strip()

        ai_confirm = LIVE_CONFIG.get(
            f"{mode}_AI_CONFIRM",
            False
        )

        if isinstance(
            ai_confirm,
            str
        ):

            ai_confirm = (
                ai_confirm
                .strip()
                .upper()
                in (
                    "TRUE",
                    "1",
                    "YES",
                    "ON",
                    "Y"
                )
            )

        else:

            ai_confirm = bool(
                ai_confirm
            )

        try:

            ai_confidence = float(
                LIVE_CONFIG.get(
                    f"{mode}_AI_CONFIDENCE",
                    0
                )
                or 0
            )

        except Exception:

            ai_confidence = 0.0

        ai_confidence = max(
            0.0,
            min(
                1.0,
                ai_confidence
            )
        )

        # =====================================================
        # 12. 방향 안전성
        # =====================================================

        if ai_direction not in (
            "BULLISH",
            "BEARISH",
            "NEUTRAL"
        ):

            ai_direction = "NEUTRAL"

        # =====================================================
        # ★★★ 최종 승인 조건 ★★★
        #
        # ① Gemini가 승인
        # ② Gemini 방향이 switch_to와 동일
        # ③ confidence >= 0.70
        # =====================================================

        final_ai_approval = (

            ai_confirm

            and ai_direction
            == switch_to

            and ai_confidence
            >= 0.70

        )

        # =====================================================
        # 13. 결과 저장
        # =====================================================

        LIVE_CONFIG[
            f"{mode}_AI_SWITCH_CONFIRM"
        ] = final_ai_approval

        LIVE_CONFIG[
            f"{mode}_AI_SWITCH_FROM"
        ] = switch_from

        LIVE_CONFIG[
            f"{mode}_AI_SWITCH_TO"
        ] = switch_to

        LIVE_CONFIG[
            f"{mode}_AI_SWITCH_CONFIDENCE"
        ] = ai_confidence

        LIVE_CONFIG[
            f"{mode}_AI_STATUS"
        ] = (
            "SWITCH_APPROVED"
            if final_ai_approval
            else "SWITCH_REJECTED"
        )

        # =====================================================
        # 14. 승인
        # =====================================================

        if final_ai_approval:

            log_to_file(
                f"🚀 [{mode} AI SWITCH APPROVED] "
                f"{switch_from} → {switch_to} "
                f"| AI={ai_direction} "
                f"| CONFIRM=True "
                f"| CONF={ai_confidence:.2f} "
                f"| STATE={ai_state} "
                f"→ 최종 스위칭 가능"
            )

            return True

        # =====================================================
        # 15. 거부
        # =====================================================

        log_to_file(
            f"🛑 [{mode} AI SWITCH REJECTED] "
            f"{switch_from} → {switch_to} "
            f"| AI={ai_direction} "
            f"| CONFIRM={ai_confirm} "
            f"| CONF={ai_confidence:.2f} "
            f"| STATE={ai_state} "
            f"→ 기존 방향 유지"
        )

        return False

    # =========================================================
    # 16. 전체 오류
    # =========================================================

    except Exception as e:

        LIVE_CONFIG[
            f"{mode}_AI_SWITCH_CONFIRM"
        ] = False

        LIVE_CONFIG[
            f"{mode}_AI_STATUS"
        ] = "ERROR"

        log_to_file(
            f"❌ [{mode} AI SWITCH] "
            f"전체 분석 실패 "
            f"→ 스위칭 거부 "
            f"| {e}\n"
            f"{traceback.format_exc()}"
        )

        return False

# ==============================================================================

from zoneinfo import ZoneInfo  # <--- 이 구문이 반드시 필요합니다!
# ==============================================================================
# 7. 메인 진입점
# ==============================================================================
# ==============================================================================
# 7. 메인 진입점
# ==============================================================================
if __name__ == "__main__":

    # ==========================================================
    # 1. USA WebSocket 먼저 시작
    # ==========================================================
    try:

        start_usa_websocket()

        log_to_file(
            "📡 [SYSTEM] USA WebSocket 시작 완료 "
            "| SOXL/SOXS 실시간 체결 수신 대기"
        )

    except Exception as e:

        log_to_file(
            f"❌ [SYSTEM] USA WebSocket 시작 실패: {e}"
        )

    # ==========================================================
    # 2. 백그라운드 스레드 시작
    # ==========================================================
    t_data = threading.Thread(
        target=data_thread,
        name="DataThread",
        daemon=True
    )

    t_stop = threading.Thread(
        target=stop_loss_thread,
        name="StopLossThread",
        daemon=True
    )

    t_tele = threading.Thread(
        target=telegram_command_thread,
        name="TelegramThread",
        daemon=True
    )

    t_data.start()
    t_stop.start()
    t_tele.start()

    log_to_file(
        "🚀 [SYSTEM] SnowBall Engine의 "
        "모든 백그라운드 멀티스레드가 정상 가동되었습니다."
    )

    # ==========================================================
    # 3. 시간대
    # ==========================================================
    ny_tz = ZoneInfo("America/New_York")

    kr_reset_done_today = False
    us_reset_done_today = False

    last_check_day_kr = datetime.now().day
    last_check_day_us = datetime.now(ny_tz).day

    # ==========================================================
    # 4. 메인 루프
    # ==========================================================
    while True:

        try:

            now_kr = datetime.now()
            now_ny = datetime.now(ny_tz)

            # ==================================================
            # 한국 날짜 변경
            # ==================================================
            if now_kr.day != last_check_day_kr:

                kr_reset_done_today = False
                last_check_day_kr = now_kr.day

            # ==================================================
            # 미국 날짜 변경
            # ==================================================
            if now_ny.day != last_check_day_us:

                us_reset_done_today = False
                last_check_day_us = now_ny.day

            # ==================================================
            # 한국장 일일 리셋
            # ==================================================
            if now_kr.weekday() < 5:

                if (
                    now_kr.hour == 8
                    and now_kr.minute == 30
                    and not kr_reset_done_today
                ):

                    log_to_all(
                        COL_SUMM,
                        "🇰🇷 [SYSTEM] "
                        "한국장 개시 전 일일 변수 초기화를 진행합니다."
                    )

                    reset_daily_variables()

                    sync_sheet_settings()

                    kr_reset_done_today = True

            # ==================================================
            # 미국장 일일 리셋
            # ==================================================
            if now_ny.weekday() < 5:

                if (
                    now_ny.hour == 9
                    and now_ny.minute == 30
                    and not us_reset_done_today
                ):

                    log_to_all(
                        COL_SUMM,
                        f"🇺🇸 [SYSTEM] "
                        f"미국 정규장 개장 시각 "
                        f"(KST {now_kr.strftime('%H:%M')}) "
                        f"맞춤 일일 변수 초기화를 진행합니다."
                    )

                    reset_daily_variables()

                    sync_sheet_settings()

                    us_reset_done_today = True

        except Exception as e:

            log_to_file(
                f"❌ [MAIN LOOP ERROR] {e}"
            )

        time.sleep(1)