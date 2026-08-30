# -*- coding: utf-8 -*-
# server.py - KOR / USA Unified Trading System with Full Telegram Bot, Emoji Logs & Google Sheets (SETTING/TRADING)
#
VERSION = "v27.0.0 - V11 — Adaptive 5 Pattern Learning Engine"

# 휴장일에도 Gemini 분석 테스트 가능
# True  = 장이 닫혀 있어도 Gemini 분석 실행
# False = 정상적인 장 운영시간에서만 실행
GEMINI_TEST_MODE = True
# GEMINI_TEST_MODE = False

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
GEMINI_ENABLED = True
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
    ★ Google Sheet READ 없이
    ★ 항상 고정된 행을 생성

    TRADING 탭 기본 구조

    
    A = 시간
    B = KOR_TREND_DIRECTION
    C = CURRENT_RESOLVED_MARKET_TYPE
    D = SIGNAL_CONFIRM_COUNT
    E = SWITCH_UP_PERCENT
    F = RAPID_RISE_PERCENT
    G = RAPID_DROP_PERCENT
    H = HARD_STOP_PERCENT
    I = MIN_TREND_PERCENT
    J = MIN_TREND_PERCENT_USA
    K = MAX_DAILY_TRADES
    L = MAX_CONSECUTIVE_LOSS
    M = STOP_LOSS_COOLDOWN_SEC
    N = MAX_DAILY_LOSS_PERCENT
    O = 빈칸
    P = 빈칸
    """

    max_len = max(
        21,
        target_col_idx
    )

    row_data = [""] * max_len

    # --------------------------------------------------------------
    # A
    # --------------------------------------------------------------

    row_data[0] = str(
        time_stamp
    )

    # --------------------------------------------------------------
    # B
    # --------------------------------------------------------------

    row_data[1] = str(
        LIVE_CONFIG.get(
            "KOR_TREND_DIRECTION",
            "NEUTRAL"
        )
    )

    # --------------------------------------------------------------
    # C
    # --------------------------------------------------------------

    row_data[2] = str(
        LIVE_CONFIG.get(
            "CURRENT_RESOLVED_MARKET_TYPE",
            "SIDEWAYS"
        )
    )

    # --------------------------------------------------------------
    # D
    # --------------------------------------------------------------

    row_data[3] = LIVE_CONFIG.get(
        "SIGNAL_CONFIRM_COUNT",
        2
    )

    # --------------------------------------------------------------
    # E
    # --------------------------------------------------------------

    row_data[4] = LIVE_CONFIG.get(
        "SWITCH_UP_PERCENT",
        0.3
    )

    # --------------------------------------------------------------
    # F
    # --------------------------------------------------------------

    row_data[5] = LIVE_CONFIG.get(
        "RAPID_RISE_PERCENT",
        0.3
    )

    # --------------------------------------------------------------
    # G
    # --------------------------------------------------------------

    row_data[6] = LIVE_CONFIG.get(
        "RAPID_DROP_PERCENT",
        0.3
    )

    # --------------------------------------------------------------
    # H
    # --------------------------------------------------------------

    row_data[7] = LIVE_CONFIG.get(
        "HARD_STOP_PERCENT",
        1.0
    )

    # --------------------------------------------------------------
    # I
    # --------------------------------------------------------------

    row_data[8] = LIVE_CONFIG.get(
        "MIN_TREND_PERCENT",
        1.0
    )

    # --------------------------------------------------------------
    # J
    # --------------------------------------------------------------

    row_data[9] = LIVE_CONFIG.get(
        "MIN_TREND_PERCENT_USA",
        2.0
    )

    # --------------------------------------------------------------
    # K
    # --------------------------------------------------------------

    row_data[10] = LIVE_CONFIG.get(
        "MAX_DAILY_TRADES",
        100
    )

    # --------------------------------------------------------------
    # L
    # --------------------------------------------------------------

    row_data[11] = LIVE_CONFIG.get(
        "MAX_CONSECUTIVE_LOSS",
        5
    )

    # --------------------------------------------------------------
    # M
    # --------------------------------------------------------------

    row_data[12] = LIVE_CONFIG.get(
        "STOP_LOSS_COOLDOWN_SEC",
        180
    )

    # --------------------------------------------------------------
    # N
    # --------------------------------------------------------------

    row_data[13] = LIVE_CONFIG.get(
        "MAX_DAILY_LOSS_PERCENT",
        1.5
    )

    # --------------------------------------------------------------
    # O / P
    # --------------------------------------------------------------

    row_data[14] = ""
    row_data[15] = ""

    # --------------------------------------------------------------
    # Q/R/S/T/U
    # --------------------------------------------------------------
    row_data[16] = LIVE_CONFIG.get(
            "AI_MARKET_STATE",
            "N/A"
        )
    row_data[17] = LIVE_CONFIG.get(
            "AI_TREND_DIRECTION",
            "N/A"
        )
    row_data[18] = LIVE_CONFIG.get(
            "AI_CONFIDENCE",
            0
        )
    row_data[19] = ""
    row_data[20] = ""

    
    # --------------------------------------------------------------
    # 실제 로그 컬럼
    # --------------------------------------------------------------

    row_data[
        target_col_idx - 1
    ] = str(log_msg)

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
        if "CURRENT_MODE" in row:
            m = str(row["CURRENT_MODE"]).strip().upper()
            
            if m in ["KOR", "USA", "WAIT"]:
                LIVE_CONFIG["CURRENT_MODE"] = m
            else:
                now_kst = datetime.now(zoneinfo.ZoneInfo("Asia/Seoul"))
                now_ny = datetime.now(zoneinfo.ZoneInfo("America/New_York"))
                kst_wd = now_kst.weekday()
                kst_t = now_kst.strftime("%H%M")
                ny_wd = now_ny.weekday()
                ny_t = now_ny.strftime("%H%M")

                if kst_wd < 5 and "0850" <= kst_t <= "1530":
                    LIVE_CONFIG["CURRENT_MODE"] = "KOR"
                elif ny_wd < 5 and "0915" <= ny_t < "1600":
                    LIVE_CONFIG["CURRENT_MODE"] = "USA"
                else:
                    LIVE_CONFIG["CURRENT_MODE"] = "WAIT"

            active_mode = LIVE_CONFIG.get("CURRENT_MODE")
            if active_mode == "USA":
                LIVE_CONFIG["CURRENT_LEV"] = "SOXL"
                LIVE_CONFIG["CURRENT_INV"] = "SOXS"
            elif active_mode == "KOR":
                LIVE_CONFIG["CURRENT_LEV"] = "069500"
                LIVE_CONFIG["CURRENT_INV"] = "114800"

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
        if "SWITCH_UP_PERCENT" in row:
            val = abs(
                parse_num(
                    row["SWITCH_UP_PERCENT"],
                    0.30
                )
            )

            if LIVE_CONFIG.get("SWITCH_UP_PERCENT") != val:
                LIVE_CONFIG["SWITCH_UP_PERCENT"] = val
                updated_keys.append(
                    f"SwitchUp={val}%"
                )

        # 5-3. RAPID_RISE_PERCENT
        # 단기 급등 감지
        if "RAPID_RISE_PERCENT" in row:
            val = abs(
                parse_num(
                    row["RAPID_RISE_PERCENT"],
                    0.30
                )
            )

            if LIVE_CONFIG.get("RAPID_RISE_PERCENT") != val:
                LIVE_CONFIG["RAPID_RISE_PERCENT"] = val
                updated_keys.append(
                    f"RapidRise={val}%"
                )

        # 2. RAPID_DROP_PERCENT (단기 급락 감지)
        if "RAPID_DROP_PERCENT" in row:
            val = abs(parse_num(row["RAPID_DROP_PERCENT"], 0.15))
            if LIVE_CONFIG.get("RAPID_DROP_PERCENT") != val:
                LIVE_CONFIG["RAPID_DROP_PERCENT"] = val
                updated_keys.append(f"RapidDrop={val}%")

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
    한국투자증권 해외주식 현재가 호가 API
    미국주식 매도 1호가(Ask 1) 조회

    TR_ID:
        HHDFS00000300

    미국:
        매수/매도 각 10호가 제공
        REST 방식 사용
    """

    ticker = str(ticker).upper().strip()

    if not ticker:
        return 0.0

    # -------------------------------------------------------------
    # 거래소 코드
    # -------------------------------------------------------------
    # SOXL / SOXS는 AMEX
    # 그 외 현재 사용 종목은 NASD
    # -------------------------------------------------------------
    if ticker in ("SOXL", "SOXS"):
        excd = "AMS"

    else:
        excd = "NAS"

    url = (
        f"{CONFIG['URL_BASE']}"
        "/uapi/overseas-price/v1/quotations/"
        "inquire-asking-price"
    )

    tr_id = "HHDFS00000300"

    headers = build_headers(tr_id)

    params = {
        "AUTH": "",
        "EXCD": excd,
        "SYMB": ticker,
    }

    try:
        res = kis_request(
            "GET",
            url,
            headers=headers,
            params=params,
            timeout=5
        ).json()

        if res.get("rt_cd") != "0":
            log_to_all(
                COL_SUMM,
                f"❌ [ASK] 호가 조회 실패 "
                f"{ticker}: {res.get('msg1')}"
            )
            return 0.0

        output = res.get("output1") or {}

        # ---------------------------------------------------------
        # 매도 1호가
        # ---------------------------------------------------------
        ask_price = float(
            output.get("askp1", 0) or 0
        )

        if ask_price <= 0:
            log_to_file(
                f"⚠️ [ASK] {ticker} "
                f"매도 1호가 없음"
            )
            return 0.0

        return ask_price

    except Exception as e:

        log_to_file(
            f"❌ [ASK] {ticker} "
            f"호가 조회 예외: {e}"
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


def fetch_market_dataframe(ticker, mode="KOR"):
    """
    분봉 데이터 조회

    ★ 중요
    - [-1] = 현재 진행 중인 1분봉
    - [-2] = 완성된 직전 1분봉
    - 데이터는 최소한 현재봉 + 직전 완성봉을 유지
    """

    global USA_PRICE_BUFFER

    # =========================================================
    # KOREA
    # =========================================================

    if mode == "KOR":

        headers = build_headers("FHKST03010230")

        if not headers:
            return pd.DataFrame()

        now = datetime.now()

        params = {
            "FID_COND_MRKT_DIV_CODE": "J",
            "FID_INPUT_ISCD": ticker,
            "FID_INPUT_DATE_1": now.strftime("%Y%m%d"),
            "FID_INPUT_HOUR_1": now.strftime("%H%M%S"),
            "FID_PW_DATA_INCU_YN": "Y",
            "FID_FAKE_TICK_INCU_YN": "N"
        }

        try:

            url = (
                f"{CONFIG['URL_BASE']}"
                f"/uapi/domestic-stock/v1/quotations/"
                f"inquire-time-dailychartprice"
            )

            res = kis_request(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=5
            ).json()

            if (
                res.get("rt_cd") == "0"
                and res.get("output2")
            ):

                df = pd.DataFrame(
                    res["output2"]
                )

                # -------------------------------------------------
                # 숫자 변환
                # -------------------------------------------------

                for col in [
                    "stck_prpr",
                    "stck_oprc",
                    "stck_hgpr",
                    "stck_lwpr",
                    "cntg_vol"
                ]:

                    if col in df.columns:

                        df[col] = pd.to_numeric(
                            df[col],
                            errors="coerce"
                        )

                # -------------------------------------------------
                # API 데이터는 최신 → 과거 순서일 가능성이 있으므로
                # 과거 → 최신 순서로 변경
                # -------------------------------------------------

                df = (
                    df.iloc[::-1]
                    .reset_index(drop=True)
                )

                return df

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

        # ---------------------------------------------------------
        # 현재가
        # ---------------------------------------------------------

        price = fetch_current_price(
            ticker,
            mode="USA"
        )

        if price <= 0:
            return pd.DataFrame()

        # ---------------------------------------------------------
        # 버퍼 생성
        # ---------------------------------------------------------

        if ticker not in USA_PRICE_BUFFER:

            USA_PRICE_BUFFER[ticker] = []

        now = datetime.now()

        current_min_key = now.strftime(
            "%Y%m%d%H%M"
        )

        buf = USA_PRICE_BUFFER[ticker]

        # =========================================================
        # 기존 데이터가 있는 경우
        # =========================================================

        if buf:

            last_min_key = (
                buf[-1].get(
                    "minute_key",
                    ""
                )
            )

            # -----------------------------------------------------
            # ★ 같은 분
            #
            # 현재 진행 중인 봉의 종가만 업데이트
            # -----------------------------------------------------

            if last_min_key == current_min_key:

                buf[-1]["stck_prpr"] = price

            # -----------------------------------------------------
            # ★ 새로운 분
            #
            # 기존 [-1] 봉은 이제 완성
            # 새로운 [-1]이 현재 진행봉
            # -----------------------------------------------------

            else:

                buf.append(
                    {
                        "minute_key":
                            current_min_key,

                        "stck_bsop_date":
                            now.strftime("%Y%m%d"),

                        "stck_cntg_hour":
                            now.strftime("%H%M00"),

                        "stck_prpr":
                            price,
                    }
                )

                save_usa_buffer()

        # =========================================================
        # 최초 데이터
        # =========================================================

        else:

            buf.append(
                {
                    "minute_key":
                        current_min_key,

                    "stck_bsop_date":
                        now.strftime("%Y%m%d"),

                    "stck_cntg_hour":
                        now.strftime("%H%M00"),

                    "stck_prpr":
                        price,
                }
            )

            save_usa_buffer()

        # =========================================================
        # 최대 버퍼
        # =========================================================

        max_len = int(
            LIVE_CONFIG.get(
                "MAX_BUFFER_LEN",
                60
            )
        )

        if len(buf) > max_len:

            buf = buf[-max_len:]

            USA_PRICE_BUFFER[ticker] = buf

        # =========================================================
        # DataFrame 생성
        # =========================================================

        df = pd.DataFrame(buf)

        # =========================================================
        # ★ 최초 1개일 때만 더미 데이터 추가
        #
        # 목적:
        # 최소 2봉 구조 유지
        #
        # 실제 데이터:
        # [-1] = 현재 진행봉
        # [-2] = 더미봉
        #
        # 따라서 이 상태에서는 실제 완성봉이 없으므로
        # check_market_trend_reversal()이 안전하게 판단하지 않음.
        # =========================================================

        if len(df) == 1:

            dummy_row = df.iloc[0].copy()

            dummy_row["minute_key"] = (
                "000000000000"
            )

            dummy_row["stck_cntg_hour"] = (
                "000000"
            )

            df = pd.concat(
                [
                    pd.DataFrame([dummy_row]),
                    df
                ],
                ignore_index=True
            )

        return df

    # =========================================================
    # 잘못된 모드
    # =========================================================

    else:

        log_to_file(
            f"⚠️ [MARKET_DATA] 잘못된 mode: {mode}"
        )

        return pd.DataFrame()

# ==============================================================================    

# ==============================================================================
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


def check_market_time():
    """
    장 시간 검사 및 장마감 임박 시 강제 청산.

    =========================================================
    KOR
    =========================================================
    09:00 ~ 15:20  정상 매매
    15:20 ~ 15:30  장마감 청산
    15:30 이후     매매 차단

    =========================================================
    USA
    =========================================================
    02:30 ET ~ 15:45 ET  정상 매매
    15:45 ~ 16:00 ET     장마감 청산
    16:00 이후           매매 차단

    ★ 중요
    ---------------------------------------------------------
    현재 모드는 LIVE_CONFIG["CURRENT_MODE"]를 최우선으로 사용한다.
    data_thread()와 동일한 모드 기준을 사용해야 한다.
    =========================================================
    """
    # for test by victor
    # return True

    # =========================================================
    # ★ 0. 현재 모드
    #
    # data_thread()와 동일하게 LIVE_CONFIG 우선
    # =========================================================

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
    # 현재 시각
    # =========================================================

    now_kst = datetime.now(
        zoneinfo.ZoneInfo("Asia/Seoul")
    )

    now_ny = datetime.now(
        zoneinfo.ZoneInfo("America/New_York")
    )

    kst_str = now_kst.strftime("%H%M")
    ny_str = now_ny.strftime("%H%M")

    # =========================================================
    # ★ 디버그 로그
    # =========================================================

    log_to_file(
        f"🕒 [MARKET_TIME] "
        f"mode={mode} "
        f"| KST={now_kst.strftime('%H:%M:%S')} "
        f"| NY={now_ny.strftime('%H:%M:%S')} "
        f"| LIVE_MODE={LIVE_CONFIG.get('CURRENT_MODE')} "
        f"| GLOBAL_MODE={CURRENT_MODE}"
    )

    # =========================================================
    # 1. 국내장
    # =========================================================

    if mode == "KOR":

        # -----------------------------------------------------
        # 장마감 임박
        # -----------------------------------------------------

        if "1520" < kst_str <= "1530":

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

        # -----------------------------------------------------
        # 국내장 외 시간
        # -----------------------------------------------------

        elif (
            kst_str > "1530"
            or kst_str < "0900"
        ):

            log_to_file(
                f"⏸️ [KOR_MARKET_TIME] "
                f"KST={kst_str} "
                f"→ 국내장 외 시간 "
                f"(09:00~15:30)"
            )

            return False

    # =========================================================
    # 2. 미국장
    # =========================================================

    elif mode == "USA":

        # -----------------------------------------------------
        # ★ 장마감 임박
        # -----------------------------------------------------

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

        # -----------------------------------------------------
        # ★ USA 매매 허용 시간
        #
        # 02:30 ~ 15:45 ET
        #
        # 02:30부터 프리마켓 포함
        # -----------------------------------------------------

        elif (
            ny_str < "0230"
            or ny_str > "1600"
        ):

            log_to_file(
                f"⏸️ [USA_MARKET_TIME] "
                f"NY={now_ny.strftime('%H:%M:%S')} "
                f"→ 매매시간 외 "
                f"(02:30~16:00 ET)"
            )

            return False

        # -----------------------------------------------------
        # 정상 USA 매매 시간
        # -----------------------------------------------------

        else:

            log_to_file(
                f"✅ [USA_MARKET_TIME] "
                f"NY={now_ny.strftime('%H:%M:%S')} "
                f"→ USA 매매 허용 "
                f"(프리마켓 포함)"
            )

    # =========================================================
    # 3. 정상 매매 허용
    # =========================================================

    LIVE_CONFIG[
        "MARKET_CLOSE_DONE"
    ] = False

    return True

# ==============================================================================

def update_hybrid_market_mode():
    """
    ============================================================
    [AUTO 시장 모드 결정 및 동기화]
    ============================================================

    반환값
    ------------------------------------------------------------
    "KOR"  : 한국시장 분석/매매
    "USA"  : 미국시장 분석/매매
    "WAIT" : 거래시간 외 대기

    핵심 원칙
    ------------------------------------------------------------
    1. MARKET_TYPE=AUTO
       → KST 시간 기준으로 KOR / USA / WAIT 결정

    2. MARKET_TYPE=KOR
       → 항상 KOR

    3. MARKET_TYPE=USA
       → 항상 USA

    4. WAIT는 실제 주문 모드가 아니다.

    5. KOR/USA가 결정되면
       LIVE_CONFIG["CURRENT_MODE"]
       CURRENT_MODE
       두 값을 반드시 동일하게 만든다.

    6. WAIT가 되면 두 값 모두 WAIT로 만든다.

    7. 다음 루프에서 시장시간이 되면
       WAIT → KOR/USA로 자동 복귀한다.
    """

    global CURRENT_MODE

    try:

        # ========================================================
        # 1. MARKET_TYPE 읽기
        # ========================================================

        market_type = LIVE_CONFIG.get(
            "MARKET_TYPE",
            LIVE_CONFIG.get(
                "MarketType",
                "AUTO"
            )
        )

        market_type = str(
            market_type or "AUTO"
        ).upper().strip()

        if market_type not in (
            "AUTO",
            "KOR",
            "USA"
        ):
            market_type = "AUTO"

        # ========================================================
        # 2. 현재 KST 시각
        # ========================================================

        now = datetime.now()

        kst_hm = (
            now.hour * 100
            + now.minute
        )

        # ========================================================
        # 3. TARGET_MODE 결정
        # ========================================================

        if market_type == "KOR":

            target_mode = "KOR"

        elif market_type == "USA":

            target_mode = "USA"

        else:

            # ----------------------------------------------------
            # AUTO
            #
            # KOR : 09:00 ~ 15:29
            # USA : 17:00 ~ 04:59
            # 기타 : WAIT
            # ----------------------------------------------------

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
        # 4. 기존 모드 확인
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

        if old_live_mode not in (
            "KOR",
            "USA",
            "WAIT"
        ):
            old_live_mode = "WAIT"

        if old_global_mode not in (
            "KOR",
            "USA",
            "WAIT"
        ):
            old_global_mode = "WAIT"

        # ========================================================
        # 5. MODE_CHECK 로그
        # ========================================================

        try:

            ny_text = "N/A"

            try:

                from zoneinfo import ZoneInfo

                ny_now = datetime.now(
                    ZoneInfo("America/New_York")
                )

                ny_text = ny_now.strftime(
                    "%H%M"
                )

            except Exception:

                pass

            ny_hour = (
                ny_text[:2]
                if ny_text != "N/A"
                else "N/A"
            )

            log_to_all(
                COL_SUMM,
                f"🕐 [MODE_CHECK] "
                f"MarketType={market_type} "
                f"| KST={kst_hm:04d}"
                f"({kst_hm // 100}) "
                f"| NY={ny_text}"
                f"({ny_hour}) "
                f"| CURRENT={old_live_mode} "
                f"| TARGET={target_mode}"
            )

        except Exception:

            pass

        # ========================================================
        # 6. ★★★ 핵심 상태 동기화 ★★★
        #
        # TARGET이 결정되면 두 모드를 한 번에 맞춘다.
        #
        # LIVE_CONFIG["CURRENT_MODE"]
        # CURRENT_MODE
        # ========================================================

        with STATE_LOCK:

            LIVE_CONFIG[
                "CURRENT_MODE"
            ] = target_mode

            CURRENT_MODE = target_mode

        # ========================================================
        # 7. KOR / USA
        # ========================================================

        if target_mode in (
            "KOR",
            "USA"
        ):

            # ----------------------------------------------------
            # 이미 동일한 상태
            # ----------------------------------------------------

            if (
                old_live_mode == target_mode
                and
                old_global_mode == target_mode
            ):

                if target_mode == "USA":

                    log_to_all(
                        COL_SUMM,
                        f"🔒 [MODE_KEEP] "
                        f"USA 유지 "
                        f"| KST={kst_hm:04d} "
                        f"| MarketType={market_type}"
                    )

                else:

                    log_to_all(
                        COL_SUMM,
                        f"🔒 [MODE_KEEP] "
                        f"KOR 유지 "
                        f"| KST={kst_hm:04d} "
                        f"| MarketType={market_type}"
                    )

            # ----------------------------------------------------
            # WAIT → KOR / USA
            # ----------------------------------------------------

            elif (
                old_live_mode == "WAIT"
                and
                target_mode in (
                    "KOR",
                    "USA"
                )
            ):

                if target_mode == "USA":

                    log_to_all(
                        COL_SUMM,
                        f"🇺🇸 [MODE] "
                        f"WAIT → USA "
                        f"| KST={kst_hm:04d} "
                        f"| MarketType={market_type}"
                    )

                else:

                    log_to_all(
                        COL_SUMM,
                        f"🇰🇷 [MODE] "
                        f"WAIT → KOR "
                        f"| KST={kst_hm:04d} "
                        f"| MarketType={market_type}"
                    )

            # ----------------------------------------------------
            # KOR ↔ USA
            # ----------------------------------------------------

            else:

                if target_mode == "USA":

                    log_to_all(
                        COL_SUMM,
                        f"🇺🇸 [MODE] "
                        f"{old_live_mode} → USA "
                        f"| KST={kst_hm:04d} "
                        f"| MarketType={market_type}"
                    )

                else:

                    log_to_all(
                        COL_SUMM,
                        f"🇰🇷 [MODE] "
                        f"{old_live_mode} → KOR "
                        f"| KST={kst_hm:04d} "
                        f"| MarketType={market_type}"
                    )

            # ----------------------------------------------------
            # ★ 최종 동기화 확인 로그
            # ----------------------------------------------------

            log_to_all(
                COL_SUMM,
                f"🔄 [MODE_SYNC] "
                f"LIVE_MODE={LIVE_CONFIG.get('CURRENT_MODE')} "
                f"| GLOBAL_MODE={CURRENT_MODE}"
            )

            return target_mode

        # ========================================================
        # 8. WAIT
        # ========================================================

        log_to_all(
            COL_SUMM,
            f"⏸️ [MODE_WAIT] "
            f"현재 자동매매 시장시간 아님 "
            f"| KST={kst_hm:04d} "
            f"| MarketType={market_type} "
            f"| 다음 시장시간까지 대기"
        )

        # ★ WAIT에서도 이미 두 값 모두 WAIT
        log_to_all(
            COL_SUMM,
            f"🔄 [MODE_SYNC] "
            f"LIVE_MODE=WAIT "
            f"| GLOBAL_MODE=WAIT"
        )

        return "WAIT"

    except Exception as e:

        log_to_all(
            COL_SUMM,
            f"⚠️ [MODE] "
            f"시장 모드 결정 오류 "
            f"| {e}"
        )

        # --------------------------------------------------------
        # 오류 시에도 두 상태를 WAIT로 맞춘다.
        # --------------------------------------------------------

        try:

            with STATE_LOCK:

                LIVE_CONFIG[
                    "CURRENT_MODE"
                ] = "WAIT"

                CURRENT_MODE = "WAIT"

        except Exception:

            pass

        return "WAIT"


def execute_decision(signal):
    """
    ============================================================
    [통합 스위칭 매매 실행 엔진]
    ============================================================

    BULLISH
        → LEV

    BEARISH
        → INV

    NEUTRAL
        → 현재 포지션 유지
        → 자동 청산 없음

    ============================================================
    [OBSERVATION_MODE = True]
    ============================================================

    ★ 관망모드에서는 "판단"만 한다.

    O 계좌 조회
    O 현재 포지션 확인
    O 스위칭 예정 판단
    O 로그 기록

    X 현재가 조회
    X 매수 가능수량 계산
    X 매도 주문
    X 매수 주문
    X execute_order() 호출

    ============================================================
    [OBSERVATION_MODE = False]
    ============================================================

    정상 자동매매

    BULLISH
        → INV 매도
        → LEV 매수

    BEARISH
        → LEV 매도
        → INV 매수

    NEUTRAL
        → 현재 포지션 유지
    """

    global STOP_LOSS_IN_PROGRESS
    global STOP_LOSS_COOLDOWN_UNTIL

    # ============================================================
    # 0. 신호 정규화
    # ============================================================

    signal = str(
        signal or "NEUTRAL"
    ).upper().strip()

    if signal not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):
        signal = "NEUTRAL"

    # ============================================================
    # 1. 현재 시장 모드
    # ============================================================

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
            f"현재 mode={mode} "
            f"→ 실제 주문 실행하지 않음 "
            f"| signal={signal}"
        )

        return True

    # ============================================================
    # 2. 현재 시장의 LEV / INV
    # ============================================================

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

    # ============================================================
    # 3. OBSERVATION_MODE
    #
    # ★ 문자열 / 숫자 / bool 모두 안전하게 처리
    #
    # 기본값 = True
    #
    # TRUE / 1 / YES / ON / Y
    #     → 관망모드
    #
    # FALSE / 0 / NO / OFF / N
    #     → 정상 자동매매
    # ============================================================

    raw_observation_mode = LIVE_CONFIG.get(
        "OBSERVATION_MODE",
        True
    )

    if isinstance(
        raw_observation_mode,
        str
    ):

        observation_value = (
            raw_observation_mode
            .strip()
            .upper()
        )

        if observation_value in (
            "TRUE",
            "1",
            "YES",
            "ON",
            "Y"
        ):

            observation_mode = True

        elif observation_value in (
            "FALSE",
            "0",
            "NO",
            "OFF",
            "N",
            ""
        ):

            observation_mode = False

        else:

            # 알 수 없는 문자열은 안전하게 관망
            observation_mode = True

    else:

        observation_mode = bool(
            raw_observation_mode
        )

    # ============================================================
    # 4. 손절 진행 / 쿨다운
    #
    # ★ 관망모드에서는 완전히 무시
    # ============================================================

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
                f"→ {signal} 진입 신호 무시"
            )

            return False

        now_ts = time.time()

        if now_ts < STOP_LOSS_COOLDOWN_UNTIL:

            remaining = max(
                0,
                STOP_LOSS_COOLDOWN_UNTIL - now_ts
            )

            log_to_all(
                COL_DECI,
                f"🛑 [DECISION] "
                f"손절 쿨다운 중 "
                f"→ {signal} 진입 신호 무시 "
                f"| 남은시간={remaining:.1f}s"
            )

            return False

    # ============================================================
    # 5. 계좌 조회
    #
    # ★ 관망모드에서도 현재 포지션 확인을 위해 실행
    # ============================================================

    try:

        _, cash, holdings = account_balance(
            mode=mode,
            force=True
        )

    except Exception as balance_e:

        log_to_all(
            COL_DECI,
            f"❌ [DECISION] "
            f"{mode} 잔고 조회 실패 "
            f"| signal={signal} "
            f"| OBSERVATION={observation_mode} "
            f"| {balance_e}"
        )

        # 관망모드는 주문하지 않으므로
        # 잔고 조회 실패를 매매 실패로 처리하지 않음
        if observation_mode:

            return True

        return False

    if not isinstance(
        holdings,
        dict
    ):
        holdings = {}

    # ============================================================
    # 6. holdings key 정규화
    # ============================================================

    normalized_holdings = {}

    for key, value in holdings.items():

        try:

            normalized_holdings[
                str(key).strip().upper()
            ] = value

        except Exception:

            continue

    # ============================================================
    # 7. 현재 보유수량
    # ============================================================

    try:

        lev_info = normalized_holdings.get(
            target_lev,
            {}
        )

        if not isinstance(
            lev_info,
            dict
        ):
            lev_info = {}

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

        inv_info = normalized_holdings.get(
            target_inv,
            {}
        )

        if not isinstance(
            inv_info,
            dict
        ):
            inv_info = {}

        inv_qty = float(
            inv_info.get(
                "qty",
                0
            )
            or 0
        )

    except Exception:

        inv_qty = 0.0

    # ============================================================
    # 8. 현재 상태 로그
    # ============================================================

    log_to_all(
        COL_DECI,
        f"📊 [DECISION] "
        f"signal={signal} "
        f"| mode={mode} "
        f"| OBSERVATION={observation_mode} "
        f"| LEV={target_lev}:{lev_qty:g} "
        f"| INV={target_inv}:{inv_qty:g}"
    )

    # ============================================================
    # 9. NEUTRAL
    # ============================================================

    if signal == "NEUTRAL":

        if observation_mode:

            log_to_all(
                COL_DECI,
                f"👁️ [OBSERVATION] "
                f"NEUTRAL → 현재 포지션 관찰 "
                f"| LEV={target_lev}:{lev_qty:g} "
                f"| INV={target_inv}:{inv_qty:g} "
                f"| 주문 없음"
            )

        else:

            log_to_all(
                COL_DECI,
                f"➡️ [DECISION] "
                f"NEUTRAL → 현재 포지션 유지 "
                f"| 자동 청산 없음"
            )

        return True

    # ============================================================
    # 10. OBSERVATION_MODE
    #
    # ★★★★★ 핵심
    #
    # 여기서는 실제 주문 로직으로 절대 내려가지 않는다.
    #
    # X fetch_current_price()
    # X get_buy_possible_qty()
    # X execute_order()
    #
    # 전부 실행하지 않는다.
    # ============================================================

    if observation_mode:

        # --------------------------------------------------------
        # BULLISH
        # --------------------------------------------------------

        if signal == "BULLISH":

            if lev_qty > 0:

                observation_action = (
                    f"{target_lev} "
                    f"{lev_qty:g}주 보유 "
                    f"→ 유지"
                )

            elif inv_qty > 0:

                observation_action = (
                    f"{target_inv} "
                    f"{inv_qty:g}주 보유 "
                    f"→ 매도 후 "
                    f"{target_lev} 매수 예정"
                )

            else:

                observation_action = (
                    f"{target_lev} 신규 매수 예정"
                )

        # --------------------------------------------------------
        # BEARISH
        # --------------------------------------------------------

        else:

            if inv_qty > 0:

                observation_action = (
                    f"{target_inv} "
                    f"{inv_qty:g}주 보유 "
                    f"→ 유지"
                )

            elif lev_qty > 0:

                observation_action = (
                    f"{target_lev} "
                    f"{lev_qty:g}주 보유 "
                    f"→ 매도 후 "
                    f"{target_inv} 매수 예정"
                )

            else:

                observation_action = (
                    f"{target_inv} 신규 매수 예정"
                )

        # --------------------------------------------------------
        # 관망모드 결과
        # --------------------------------------------------------

        log_to_all(
            COL_DECI,
            f"👁️ [OBSERVATION] "
            f"signal={signal} "
            f"| mode={mode} "
            f"| LEV={target_lev}:{lev_qty:g} "
            f"| INV={target_inv}:{inv_qty:g} "
            f"| 예정={observation_action} "
            f"| 실제 주문 없음"
        )

        log_to_all(
            COL_DECI,
            f"👁️ [OBSERVATION_COMPLETE] "
            f"{signal} 신호 처리 완료 "
            f"→ 계좌조회 완료 "
            f"| 가격조회/수량계산/execute_order 생략"
        )

        # ★ 관망모드에서는 항상 성공 처리
        return True

    # ============================================================
    # 11. BULLISH → LEV
    # ============================================================

    if signal == "BULLISH":

        # --------------------------------------------------------
        # 이미 LEV 보유
        # --------------------------------------------------------

        if lev_qty > 0:

            log_to_all(
                COL_DECI,
                f"ℹ️ [DECISION] "
                f"BULLISH → "
                f"{target_lev} "
                f"{lev_qty:g}주 이미 보유 "
                f"→ 추가 매수 없음"
            )

            return True

        # --------------------------------------------------------
        # INV → LEV 스위칭
        # --------------------------------------------------------

        if inv_qty > 0:

            log_to_all(
                COL_DECI,
                f"🔄 [DECISION] "
                f"BULLISH 스위칭 → "
                f"{target_inv} 매도 "
                f"{inv_qty:g}주"
            )

            sell_result = execute_order(
                target_inv,
                "SELL",
                inv_qty
            )

            if not sell_result:

                log_to_all(
                    COL_DECI,
                    f"❌ [DECISION] "
                    f"{target_inv} 매도 실패 "
                    f"→ 레버리지 매수 취소"
                )

                return False

            log_to_all(
                COL_DECI,
                f"✅ [DECISION] "
                f"{target_inv} 매도 요청 성공 "
                f"→ 레버리지 진입 준비"
            )

            time.sleep(0.3)

            try:

                _, cash, holdings = account_balance(
                    mode=mode,
                    force=True
                )

            except Exception as balance_e:

                log_to_all(
                    COL_DECI,
                    f"⚠️ [DECISION] "
                    f"매도 후 잔고 재조회 실패 "
                    f"| {balance_e}"
                )

                return False

        # --------------------------------------------------------
        # LEV 가격
        # --------------------------------------------------------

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

            return False

        # --------------------------------------------------------
        # 매수 가능 수량
        # --------------------------------------------------------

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
                f"BULLISH → "
                f"{target_lev} "
                f"매수 가능수량=0 "
                f"→ 매수 중단"
            )

            return False

        order_qty = int(
            buy_qty
        )

        log_to_all(
            COL_DECI,
            f"📈 [DECISION] "
            f"레버리지 진입 매수 → "
            f"{target_lev} "
            f"{order_qty}주"
        )

        buy_result = execute_order(
            target_lev,
            "BUY",
            order_qty
        )

        if buy_result:

            log_to_all(
                COL_DECI,
                f"✅ [DECISION] "
                f"{target_lev} 매수 요청 성공 "
                f"| qty={order_qty}"
            )

            return True

        log_to_all(
            COL_DECI,
            f"❌ [DECISION] "
            f"{target_lev} 매수 실패"
        )

        return False

    # ============================================================
    # 12. BEARISH → INV
    # ============================================================

    if signal == "BEARISH":

        # --------------------------------------------------------
        # 이미 INV 보유
        # --------------------------------------------------------

        if inv_qty > 0:

            log_to_all(
                COL_DECI,
                f"ℹ️ [DECISION] "
                f"BEARISH → "
                f"{target_inv} "
                f"{inv_qty:g}주 이미 보유 "
                f"→ 추가 매수 없음"
            )

            return True

        # --------------------------------------------------------
        # LEV → INV 스위칭
        # --------------------------------------------------------

        if lev_qty > 0:

            log_to_all(
                COL_DECI,
                f"🔄 [DECISION] "
                f"BEARISH 스위칭 → "
                f"{target_lev} 매도 "
                f"{lev_qty:g}주"
            )

            sell_result = execute_order(
                target_lev,
                "SELL",
                lev_qty
            )

            if not sell_result:

                log_to_all(
                    COL_DECI,
                    f"❌ [DECISION] "
                    f"{target_lev} 매도 실패 "
                    f"→ 인버스 매수 취소"
                )

                return False

            log_to_all(
                COL_DECI,
                f"✅ [DECISION] "
                f"{target_lev} 매도 요청 성공 "
                f"→ 인버스 진입 준비"
            )

            time.sleep(0.3)

            try:

                _, cash, holdings = account_balance(
                    mode=mode,
                    force=True
                )

            except Exception as balance_e:

                log_to_all(
                    COL_DECI,
                    f"⚠️ [DECISION] "
                    f"매도 후 잔고 재조회 실패 "
                    f"| {balance_e}"
                )

                return False

        # --------------------------------------------------------
        # INV 가격
        # --------------------------------------------------------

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

            return False

        # --------------------------------------------------------
        # 매수 가능 수량
        # --------------------------------------------------------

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
                f"BEARISH → "
                f"{target_inv} "
                f"매수 가능수량=0 "
                f"→ 매수 중단"
            )

            return False

        order_qty = int(
            buy_qty
        )

        log_to_all(
            COL_DECI,
            f"📉 [DECISION] "
            f"인버스 진입 매수 → "
            f"{target_inv} "
            f"{order_qty}주"
        )

        buy_result = execute_order(
            target_inv,
            "BUY",
            order_qty
        )

        if buy_result:

            log_to_all(
                COL_DECI,
                f"✅ [DECISION] "
                f"{target_inv} 매수 요청 성공 "
                f"| qty={order_qty}"
            )

            return True

        log_to_all(
            COL_DECI,
            f"❌ [DECISION] "
            f"{target_inv} 매수 실패"
        )

        return False

    return True

# ==============================================================================


# ==============================================================================
# 6. 실시간 백그라운드 멀티스레드 루프
# ==============================================================================


# =====================================================================


def execute_order(ticker, side, qty, order_price=None, is_manual=False):
    """
    국내/미국 매수/매도 통합 주문 실행

    =========================================================
    미국주식 주문 핵심 수정
    =========================================================

    [KIS 미국주식]
    BUY  : TTTT1002U
    SELL : TTTT1006U

    미국주식은 국내주식처럼
        ORD_DVSN = "01" (시장가)
    를 사용하지 않는다.

    미국 매도:
        ORD_DVSN = "00" (지정가)
        OVRS_ORD_UNPR = 실제 주문가격

    정규장 / 프리마켓 / 애프터마켓 모두
    미국 매도는 지정가 방식으로 처리한다.

    특히 기존 코드의

        정규장
        ORD_DVSN = "01"
        OVRS_ORD_UNPR = "0"

    방식은 APBK1269
    "주문구분 입력오류입니다."
    를 발생시킬 수 있으므로 사용하지 않는다.
    """

    global TODAY_TRADE_COUNT
    global LAST_ORDER_TIMESTAMP
    global STOP_LOSS_IN_PROGRESS
    global STOP_LOSS_COOLDOWN_DICT
    global BALANCE_REFRESH_REQUESTED
    global BUY_DISABLED

    # =========================================================
    # 0. 기본값 정리
    # =========================================================

    ticker = str(ticker).strip().upper()
    side = str(side).strip().upper()

    log_to_file(
        f"🔎 [EXECUTE_ENTER] "
        f"ticker={ticker}, "
        f"side={side}, "
        f"qty={qty}, "
        f"order_price={order_price}, "
        f"is_manual={is_manual}"
    )

    # =========================================================
    # 1. 수량 검증
    # =========================================================

    try:
        qty = int(float(qty))

    except (ValueError, TypeError):

        log_to_file(
            f"❌ [EXECUTE_QTY_ERROR] "
            f"{ticker} {side} "
            f"원본 qty={qty}"
        )

        qty = 0

    if qty <= 0:

        log_to_file(
            f"⚠️ [EXECUTE] 수량 미달로 주문 취소: "
            f"{ticker} ({qty}주)"
        )

        return False

    log_to_file(
        f"🔎 [EXECUTE_QTY_OK] "
        f"{ticker} {side} qty={qty}"
    )

    # =========================================================
    # 2. 매수 사전 차단
    # =========================================================

    if side == "BUY" and not is_manual:

        if STOP_LOSS_IN_PROGRESS:

            log_to_file(
                f"🛑 [EXECUTE_BLOCK] "
                f"손절 진행 중 — 자동 매수 차단: "
                f"{ticker}"
            )

            return False

        if (
            "STOP_LOSS_COOLDOWN_DICT" in globals()
            and ticker in STOP_LOSS_COOLDOWN_DICT
        ):

            cooldown_until = STOP_LOSS_COOLDOWN_DICT[ticker]

            now_ts = time.time()

            if now_ts < cooldown_until:

                remain = max(
                    0,
                    int(cooldown_until - now_ts)
                )

                log_to_file(
                    f"🛑 [EXECUTE_BLOCK] "
                    f"{ticker} 자동 매수 차단 "
                    f"— 쿨다운 {remain}s 남음"
                )

                return False

            else:

                try:
                    del STOP_LOSS_COOLDOWN_DICT[ticker]

                except KeyError:
                    pass

    # =========================================================
    # 3. 종목 시장 판별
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

    log_to_file(
        f"🔎 [EXECUTE_MARKET] "
        f"{ticker} → "
        f"{'USA' if is_usa else 'KOR'}"
    )

    # =========================================================
    # 4. BUY 사전 조건
    # =========================================================

    if side == "BUY":

        # -----------------------------------------------------
        # /stop2
        # -----------------------------------------------------

        if (
            BUY_DISABLED
            and not is_manual
        ):

            log_to_file(
                f"🛑 [EXECUTE_BLOCK] "
                f"/stop2 매수 차단 상태 "
                f"— 자동 매수 취소: {ticker}"
            )

            return False

        # -----------------------------------------------------
        # 당일 셧다운
        # -----------------------------------------------------

        if TRADING_SHUTDOWN_TODAY:

            log_to_file(
                f"🛑 [EXECUTE_BLOCK] "
                f"당일 셧다운 상태로 "
                f"매수 불가: {ticker}"
            )

            return False

        # -----------------------------------------------------
        # 국내 장 마감 직전
        # -----------------------------------------------------

        if (
            not is_usa
            and datetime.now().time() >= dtime(15, 20)
            and not is_manual
        ):

            log_to_file(
                f"⏳ [EXECUTE_BLOCK] "
                f"장 마감 직전 자동 매수 제한: "
                f"{ticker}"
            )

            return False

        # -----------------------------------------------------
        # 최대 거래 횟수
        # -----------------------------------------------------

        if TODAY_TRADE_COUNT >= max_day_tr:

            log_to_file(
                f"🛑 [EXECUTE_BLOCK] "
                f"당일 최대 거래 횟수 초과 "
                f"({TODAY_TRADE_COUNT}/{max_day_tr})"
            )

            return False

    # =========================================================
    # 5. 주문 Lock
    # =========================================================

    log_to_file(
        f"🔐 [EXECUTE_LOCK] "
        f"주문 Lock 획득 시도: "
        f"{ticker} {side}"
    )

    if not ORDER_LOCK.acquire(timeout=10):

        log_to_all(
            COL_SUMM,
            f"⚠️ [EXECUTE] "
            f"주문 락 획득 실패(timeout): "
            f"{ticker} {side}"
        )

        return False

    log_to_file(
        f"🔐 [EXECUTE_LOCK] "
        f"주문 Lock 획득 성공: "
        f"{ticker} {side}"
    )

    try:

        # =====================================================
        # 6. Lock 후 BUY 조건 재검사
        # =====================================================

        if (
            side == "BUY"
            and not is_manual
        ):

            if STOP_LOSS_IN_PROGRESS:

                log_to_file(
                    f"🛑 [EXECUTE_RECHECK] "
                    f"락 획득 후 손절 진행 확인 "
                    f"→ 자동 매수 차단: {ticker}"
                )

                return False

            if (
                "STOP_LOSS_COOLDOWN_DICT" in globals()
                and ticker in STOP_LOSS_COOLDOWN_DICT
            ):

                cooldown_until = (
                    STOP_LOSS_COOLDOWN_DICT[ticker]
                )

                now_ts = time.time()

                if now_ts < cooldown_until:

                    remain = max(
                        0,
                        int(cooldown_until - now_ts)
                    )

                    log_to_file(
                        f"🛑 [EXECUTE_RECHECK] "
                        f"{ticker} 자동 매수 차단 "
                        f"({remain}s 남음)"
                    )

                    return False

                else:

                    try:
                        del STOP_LOSS_COOLDOWN_DICT[ticker]

                    except KeyError:
                        pass

        # =====================================================
        # 7. 종목 타입 판별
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

        log_to_file(
            f"🔎 [EXECUTE_ASSET] "
            f"{ticker} → {asset_type}"
        )

        # =====================================================
        # 8. 관망 모드
        # =====================================================

        if OBSERVATION_MODE and not is_manual:

            log_to_all(
                COL_SUMM,
                f"👁️ [관망 모드][신호 감지]\n"
                f"• 종목: {ticker} ({asset_type})\n"
                f"• 구분: {side}\n"
                f"※ 실제 주문은 실행되지 않았습니다."
            )

            log_to_file(
                f"👁️ [EXECUTE_OBSERVATION] "
                f"관망모드로 자동 주문 미실행: "
                f"{ticker} {side}"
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
                "CANO": CONFIG.get("CANO"),
                "ACNT_PRDT_CD": CONFIG.get(
                    "ACNT_CD",
                    "01"
                ),
                "PDNO": ticker,
                "ORD_DVSN": "01",
                "ORD_QTY": str(qty),
                "ORD_UNPR": "0",
            }

            log_to_file(
                f"🇰🇷 [KOR_ORDER_PREP]\n"
                f"• ticker={ticker}\n"
                f"• side={side}\n"
                f"• qty={qty}\n"
                f"• tr_id={tr_id}\n"
                f"• ORD_DVSN=01 (시장가)\n"
                f"• ORD_UNPR=0\n"
                f"• CANO={CONFIG.get('CANO')}\n"
                f"• ACNT_PRDT_CD="
                f"{CONFIG.get('ACNT_CD', '01')}"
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

            # -------------------------------------------------
            # 미국 실전 주문 TR
            # -------------------------------------------------

            tr_id = (
                "TTTT1002U"
                if side == "BUY"
                else "TTTT1006U"
            )

            # -------------------------------------------------
            # 거래소
            # -------------------------------------------------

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
                    ZoneInfo("Asia/Seoul")
                )

            except Exception:

                now_kst = datetime.now()

            current_minutes = (
                now_kst.hour * 60
                + now_kst.minute
            )

            PRE_START = 17 * 60
            REGULAR_START = 22 * 60 + 30
            REGULAR_END = 5 * 60
            AFTER_START = 5 * 60

            # -------------------------------------------------
            # 세션 판정
            # -------------------------------------------------

            if (
                current_minutes >= REGULAR_START
                or current_minutes < REGULAR_END
            ):

                us_session = "REGULAR"

            elif (
                current_minutes >= AFTER_START
                and current_minutes < 9 * 60
            ):

                us_session = "AFTER"

            elif (
                current_minutes >= 10 * 60
                and current_minutes < PRE_START
            ):

                us_session = "DAYTIME"

            elif (
                current_minutes >= PRE_START
                and current_minutes < REGULAR_START
            ):

                us_session = "PRE"

            else:

                us_session = "CLOSED"

            log_to_file(
                f"🇺🇸 [US_SESSION] "
                f"{ticker} "
                f"KST={now_kst.strftime('%Y-%m-%d %H:%M:%S')} "
                f"session={us_session}"
            )

            # =================================================
            # 11. 미국 CLOSED
            # =================================================

            if us_session == "CLOSED":

                log_to_all(
                    COL_SUMM,
                    f"⏸️ [US ORDER] "
                    f"미국 거래 가능시간 외 주문 차단\n"
                    f"• 종목: {ticker}\n"
                    f"• 현재 KST: "
                    f"{now_kst.strftime('%H:%M:%S')}\n"
                    f"• 세션: CLOSED"
                )

                return False

            # =================================================
            # 12. 미국 BUY
            # =================================================

            if side == "BUY":

                if (
                    order_price is not None
                    and float(order_price) > 0
                ):

                    price = float(order_price)

                    log_to_file(
                        f"🎯 [US BUY] "
                        f"{ticker} "
                        f"지정가격=${price:.2f}"
                    )

                else:

                    price = fetch_usa_ask_price(
                        ticker
                    )

                    log_to_file(
                        f"🎯 [US BUY] "
                        f"{ticker} "
                        f"Ask 조회=${price:.2f}"
                    )

                if price <= 0:

                    log_to_all(
                        COL_SUMM,
                        f"❌ [US BUY] "
                        f"가격 조회 실패: "
                        f"{ticker}"
                    )

                    return False

                # 미국 매수도 지정가
                ord_dvsn = "00"

                log_to_all(
                    COL_SUMM,
                    f"🇺🇸 [US BUY] "
                    f"{ticker} "
                    f"세션={us_session} "
                    f"지정가=${price:.2f} "
                    f"수량={qty}"
                )

            # =================================================
            # 13. 미국 SELL
            #
            # ★ 핵심 수정
            #
            # 정규장에서도 ORD_DVSN=01 사용 금지
            # 미국 매도는 지정가 00 사용
            # =================================================

            else:

                # -------------------------------------------------
                # 주문가격이 직접 지정된 경우
                # -------------------------------------------------

                if (
                    order_price is not None
                    and float(order_price) > 0
                ):

                    current_price = float(order_price)

                    log_to_file(
                        f"🎯 [US SELL] "
                        f"{ticker} "
                        f"외부 지정가격 사용="
                        f"${current_price:.2f}"
                    )

                # -------------------------------------------------
                # 그렇지 않으면 현재가 조회
                # -------------------------------------------------

                else:

                    current_price = fetch_current_price(
                        ticker,
                        mode="USA"
                    )

                    log_to_file(
                        f"🔎 [US SELL PRICE] "
                        f"{ticker} "
                        f"현재가=${current_price}"
                    )

                if current_price <= 0:

                    log_to_all(
                        COL_SUMM,
                        f"❌ [US SELL] "
                        f"현재가 조회 실패: "
                        f"{ticker}"
                    )

                    return False

                # -------------------------------------------------
                # 공격적 지정가
                #
                # 기본값 3%
                #
                # 현재가보다 낮은 가격으로 지정하여
                # 매도 체결 가능성을 높인다.
                # -------------------------------------------------

                sell_buffer_percent = float(
                    LIVE_CONFIG.get(
                        "SELL_PRICE_BUFFER_PERCENT",
                        3.0
                    )
                )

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
                        - sell_buffer_percent / 100.0
                    )
                )

                price = round(
                    price,
                    2
                )

                if price <= 0:

                    log_to_all(
                        COL_SUMM,
                        f"❌ [US SELL] "
                        f"계산가격 오류: "
                        f"{ticker}"
                    )

                    return False

                # ★ 미국 매도는 항상 지정가
                ord_dvsn = "00"

                log_to_all(
                    COL_SUMM,
                    f"🚨 [US SELL][LIMIT] "
                    f"{ticker} "
                    f"[{asset_type}]\n"
                    f"• KST: "
                    f"{now_kst.strftime('%H:%M:%S')}\n"
                    f"• 세션: {us_session}\n"
                    f"• 현재가: "
                    f"${current_price:.2f}\n"
                    f"• 주문가: "
                    f"${price:.2f}\n"
                    f"• 여유폭: "
                    f"-{sell_buffer_percent:.2f}%\n"
                    f"• 수량: {qty}주\n"
                    f"• 주문유형: "
                    f"지정가(00)"
                )

            # =================================================
            # 14. 미국 주문 DATA
            # =================================================

            data = {
                "CANO": CONFIG.get("CANO"),

                "ACNT_PRDT_CD": CONFIG.get(
                    "ACNT_CD",
                    "01"
                ),

                "OVRS_EXCG_CD": exchange,

                "PDNO": ticker,

                "ORD_QTY": str(qty),

                "OVRS_ORD_UNPR": (
                    f"{price:.2f}"
                ),

                "ORD_SVR_DVSN_CD": "0",

                "ORD_DVSN": ord_dvsn,
            }

            log_to_file(
                f"🇺🇸 [US_ORDER_PREP] "
                f"{ticker} "
                f"side={side} "
                f"qty={qty} "
                f"exchange={exchange} "
                f"ord_dvsn={ord_dvsn} "
                f"price=${price:.2f}"
            )

        # =====================================================
        # 15. API Header
        # =====================================================

        headers = build_headers(
            tr_id
        )

        log_to_file(
            f"📡 [ORDER_REQUEST] "
            f"{ticker} {side}\n"
            f"• URL={url}\n"
            f"• TR_ID={tr_id}\n"
            f"• DATA={data}"
        )

        # =====================================================
        # 16. API 호출
        # =====================================================

        max_retries = 3

        for attempt in range(
            1,
            max_retries + 1
        ):

            log_to_file(
                f"📡 [ORDER_API_CALL] "
                f"{ticker} {side} "
                f"시도 {attempt}/{max_retries}"
            )

            try:

                response_obj = kis_request(
                    "POST",
                    url,
                    headers=headers,
                    json=data,
                    timeout=10
                )

                log_to_file(
                    f"📡 [ORDER_HTTP] "
                    f"{ticker} {side} "
                    f"HTTP="
                    f"{getattr(response_obj, 'status_code', 'UNKNOWN')}"
                )

                res = response_obj.json()

                log_to_file(
                    f"📥 [ORDER_RESPONSE] "
                    f"{ticker} {side}\n"
                    f"{res}"
                )

                # =================================================
                # 주문 접수 성공
                # =================================================

                if res.get("rt_cd") == "0":

                    TODAY_TRADE_COUNT += 1

                    LAST_ORDER_TIMESTAMP = time.time()

                    LIVE_CONFIG[
                        "LAST_ORDER_TIME"
                    ] = LAST_ORDER_TIMESTAMP

                    output = res.get(
                        "output",
                        {}
                    )

                    order_no = (
                        output.get("ODNO")
                        or output.get("odno")
                        or ""
                    )

                    log_to_all(
                        COL_SUMM,
                        f"✅ [ORDER_ACCEPTED] "
                        f"{ticker} {side}\n"
                        f"• 수량: {qty}주\n"
                        f"• 주문번호: "
                        f"{order_no or '-'}\n"
                        f"• rt_cd=0\n"
                        f"※ 주문 접수 성공 ≠ 체결 완료"
                    )

                    # =================================================
                    # BUY 성공
                    # =================================================

                    if side == "BUY":

                        LIVE_CONFIG[
                            "CURRENT_POSITION"
                        ] = (
                            "BULLISH"
                            if asset_type == "레버리지"
                            else (
                                "BEARISH"
                                if asset_type == "인버스"
                                else "LONG"
                            )
                        )

                    # =================================================
                    # SELL 성공
                    # =================================================

                    else:

                        if is_manual:

                            manual_sell_cooldown = float(
                                LIVE_CONFIG.get(
                                    "MANUAL_SELL_COOLDOWN_SEC",
                                    60.0
                                )
                            )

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
                                f"→ 자동 재매수 "
                                f"{manual_sell_cooldown:.0f}초 금지"
                            )

                    # =================================================
                    # 잔고 갱신
                    # =================================================

                    BALANCE_REFRESH_REQUESTED = True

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

                    # =================================================
                    # 미국 SELL 로그
                    # =================================================

                    if (
                        is_usa
                        and side == "SELL"
                    ):

                        log_to_all(
                            COL_DECI,
                            f"{side_kor}{manual_text} "
                            f"주문 접수 성공: "
                            f"{ticker} "
                            f"[{asset_type}]\n"
                            f"• 세션: {us_session}\n"
                            f"• 주문유형: "
                            f"지정가(00)\n"
                            f"• 주문가: "
                            f"${price:.2f}\n"
                            f"• 수량: {qty}주\n"
                            f"• 주문번호: "
                            f"{order_no or '-'}\n"
                            f"※ 주문 접수와 실제 체결은 별개"
                        )

                    else:

                        log_to_all(
                            COL_DECI,
                            f"{side_kor}{manual_text} 성공: "
                            f"{ticker} "
                            f"[{asset_type}] "
                            f"({qty}주)"
                        )

                    log_to_file(
                        f"✅ [EXECUTE_SUCCESS] "
                        f"{ticker} {side} "
                        f"qty={qty} "
                        f"order_no={order_no or '-'}"
                    )

                    return True

                # =================================================
                # 주문 실패
                # =================================================

                else:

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
                        f"• attempt={attempt}/{max_retries}\n"
                        f"• rt_cd={res.get('rt_cd')}\n"
                        f"• msg_cd={msg_cd}\n"
                        f"• msg1={msg}\n"
                        f"• output={output}\n"
                        f"• response={res}"
                    )

                    log_to_all(
                        COL_SUMM,
                        f"❌ [ORDER_FAIL] "
                        f"주문 전송 실패 "
                        f"({ticker} "
                        f"[{asset_type}]) "
                        f"({attempt}/"
                        f"{max_retries}차)\n"
                        f"• msg_cd={msg_cd}\n"
                        f"• msg={msg}"
                    )

                    # -------------------------------------------------
                    # 유량 초과
                    # -------------------------------------------------

                    if (
                        any(
                            k in msg
                            for k in (
                                "초당",
                                "유량",
                                "건수"
                            )
                        )
                        and attempt < max_retries
                    ):

                        log_to_file(
                            f"⏳ [ORDER_RETRY] "
                            f"유량 초과 감지 "
                            f"→ 0.5초 후 재시도"
                        )

                        time.sleep(0.5)

                        continue

                    else:

                        break

            except Exception as e:

                log_to_file(
                    f"❌ [ORDER_EXCEPT] "
                    f"주문 실행 예외 "
                    f"({ticker} "
                    f"[{asset_type}]) "
                    f"({attempt}/{max_retries}차)\n"
                    f"예외={repr(e)}"
                )

                if attempt < max_retries:

                    time.sleep(0.5)

                    continue

                else:

                    break

        # =====================================================
        # 17. 최종 실패
        # =====================================================

        log_to_file(
            f"❌ [EXECUTE_FINAL_FAIL] "
            f"{ticker} {side} "
            f"qty={qty} "
            f"→ 모든 주문 시도 실패"
        )

        return False

    finally:

        # =====================================================
        # 18. Lock 해제
        # =====================================================

        try:

            ORDER_LOCK.release()

            log_to_file(
                f"🔓 [EXECUTE_LOCK_RELEASE] "
                f"{ticker} {side}"
            )

        except Exception as e:

            log_to_file(
                f"⚠️ [EXECUTE_LOCK_RELEASE_ERROR] "
                f"{ticker} {side}: {e}"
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

            if is_obs_mode:

                time.sleep(MONITOR_INTERVAL)
                continue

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
                "🟠 자동 신규매수 금지 (/stop2)"
            )

        elif OBSERVATION_MODE:

            buy_status_str = (
                "🟡 자동 신규매수 관망 (/ob on)"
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

    elif cmd in [
        "/ob",
        "/observe",
        "/관망"
    ]:

        if len(parts) == 1:

            send_telegram_message(

                "👀 <b>현재 관망 모드 상태</b>\n\n"

                f"• OBSERVATION_MODE: "
                f"<b>"
                f"{'TRUE 🟢' if OBSERVATION_MODE else 'FALSE 🔴'}"
                f"</b>\n\n"

                f"{'⏸️ 현재 신규 자동매매를 관망합니다.'
                  if OBSERVATION_MODE
                  else '▶️ 현재 정상적으로 자동매매합니다.'}\n\n"

                "ℹ️ 수동 <b>/buy</b> / <b>/sell</b>은 "
                "관망 모드와 무관하게 실행됩니다."
            )

            return

        action = parts[1].lower()

        if action in (
            "on",
            "true",
            "1",
            "켜기",
            "켜",
            "관망"
        ):

            OBSERVATION_MODE = True

            LIVE_CONFIG[
                "OBSERVATION_MODE"
            ] = True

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

        elif action in (
            "off",
            "false",
            "0",
            "끄기",
            "꺼",
            "정상"
        ):

            OBSERVATION_MODE = False   # ✅ 수정

            LIVE_CONFIG[
                "OBSERVATION_MODE"
            ] = False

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

                "• 수동 /buy: 🟢 가능\n"

                "• 수동 /sell: 🟢 가능"
            )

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
# master_quant_engine
def master_quant_engine(
    df: pd.DataFrame,
    mode: str = "KOR"
) -> dict:

    mode = str(mode or "KOR").strip().upper()

    if mode in ("KOR", "KR", "KOREA"):

        result = kor_quant_engine(df)

        if not isinstance(result, dict):
            result = {}

        # KOR 엔진 결과를 공통 키로 정리
        signal = result.get(
            "KOR_TREND_DIRECTION",
            result.get("TREND_DIRECTION", "NEUTRAL")
        )

        result["TREND_DIRECTION"] = str(
            signal or "NEUTRAL"
        ).upper().strip()

        return result

    elif mode in (
        "USA",
        "US",
        "USA_PREMARKET",
        "USA_MARKET"
    ):

        result = usa_quant_engine(df)

        if not isinstance(result, dict):
            result = {}

        # USA 엔진 결과를 공통 키로 정리
        signal = result.get(
            "USA_TREND_DIRECTION",
            result.get("TREND_DIRECTION", "NEUTRAL")
        )

        result["TREND_DIRECTION"] = str(
            signal or "NEUTRAL"
        ).upper().strip()

        return result

    else:

        return {
            "MARKET_STATE": "UNKNOWN",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": f"⚠️ 알 수 없는 시장 모드: {mode}"
        }

# ==============================================================================  


def kor_quant_engine(df: pd.DataFrame) -> dict:
    """
    =========================================================
    [KOR KODEX 200 ↔ KODEX 인버스 전용 퀀트 엔진]
    =========================================================

    BULLISH = KODEX 200
    BEARISH = KODEX 인버스
    NEUTRAL = 신규 진입 대기

    =========================================================
    핵심 구조
    =========================================================

    1. KOR / USA 상태 완전 분리
    2. KOR에서는 KOR_* 상태만 사용
    3. 1분 모멘텀
    4. 5분 모멘텀
    5. MA5
    6. Bollinger 중심선
    7. 추세선 BREAK
    8. 4개 핵심 조건 중 3개 이상이면 반전 후보
    9. BREAK + 3조건 이상이면 즉시 전환
    10. 4/4 강한 반전이면 즉시 전환
    11. 일반 반전은 확인 횟수 적용
    12. NEUTRAL에서는 신규 방향만 판단
    13. 실제 스위칭은 최종 확정시에만 actual_switch=True
    14. 후보/PENDING에서는 actual_switch=False
    15. Gemini 호출은 여기서 하지 않음
    16. 텔레그램도 여기서 직접 보내지 않음
        → 상위 data_thread()에서 actual_switch=True일 때 1회 전송
    """

    # =========================================================
    # 내부 기본 반환
    # =========================================================

    def _empty_result(reason):
        return {
            "MARKET_STATE": "SIMPLE_KOR",
            "KOR_TREND_DIRECTION": "NEUTRAL",
            "BULL_SCORE": 0,
            "BEAR_SCORE": 0,
            "KOR_BULL_SCORE": 0,
            "KOR_BEAR_SCORE": 0,
            "KOR_BULL_CONFIRM": False,
            "KOR_BEAR_CONFIRM": False,
            "KOR_DIRECTION_CONFLICT": False,
            "KOR_PENDING_SIGNAL": None,
            "KOR_PENDING_COUNT": 0,
            "KOR_CURRENT_REQUIRED_COUNT": 0,
            "KOR_ACTUAL_SWITCH": False,
            "KOR_SWITCH_FROM": None,
            "KOR_SWITCH_TO": None,
            "KOR_QUANT_DIRECTION": "NEUTRAL",
            "KOR_QUANT_REASON": reason,
            "REASON": reason,
        }

    # =========================================================
    # 1. 기본 데이터 검사
    # =========================================================

    if df is None or not isinstance(df, pd.DataFrame):

        result = _empty_result(
            "⚠️ 국장 시장 데이터 없음"
        )

        LIVE_CONFIG["KOR_ACTUAL_SWITCH"] = False
        LIVE_CONFIG["KOR_SWITCH_FROM"] = None
        LIVE_CONFIG["KOR_SWITCH_TO"] = None

        return result

    if len(df) < 2:

        result = _empty_result(
            "⚠️ 국장 데이터 부족"
        )

        LIVE_CONFIG["KOR_ACTUAL_SWITCH"] = False
        LIVE_CONFIG["KOR_SWITCH_FROM"] = None
        LIVE_CONFIG["KOR_SWITCH_TO"] = None

        return result

    # =========================================================
    # 2. 가격 컬럼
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

        result = _empty_result(
            "⚠️ 국장 종가 컬럼 없음"
        )

        LIVE_CONFIG["KOR_ACTUAL_SWITCH"] = False
        LIVE_CONFIG["KOR_SWITCH_FROM"] = None
        LIVE_CONFIG["KOR_SWITCH_TO"] = None

        return result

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

    if len(closes) < 2:

        result = _empty_result(
            "⚠️ 국장 유효 종가 부족"
        )

        LIVE_CONFIG["KOR_ACTUAL_SWITCH"] = False
        LIVE_CONFIG["KOR_SWITCH_FROM"] = None
        LIVE_CONFIG["KOR_SWITCH_TO"] = None

        return result

    # =========================================================
    # 4. 시장 모드
    # =========================================================

    market_mode = "KOR"

    # =========================================================
    # 5. 시장 타입
    # =========================================================

    raw_market_type = str(
        LIVE_CONFIG.get(
            "MARKET_TYPE",
            "AUTO"
        )
    ).strip().upper()

    if raw_market_type == "AUTO":

        try:

            market_type = detect_market_type(
                work_df,
                price_col
            )

        except Exception as e:

            market_type = "SIDEWAYS"

            log_to_file(
                f"⚠️ [KOR QUANT] 시장 타입 감지 실패 "
                f"→ SIDEWAYS: {e}"
            )

    elif raw_market_type in (
        "TREND",
        "SIDEWAYS"
    ):

        market_type = raw_market_type

    else:

        market_type = "SIDEWAYS"

    market_type = str(
        market_type
    ).strip().upper()

    if market_type not in (
        "TREND",
        "SIDEWAYS"
    ):

        market_type = "SIDEWAYS"

    LIVE_CONFIG[
        "KOR_CURRENT_RESOLVED_MARKET_TYPE"
    ] = market_type

    # =========================================================
    # 6. 이전 KOR 방향
    # =========================================================

    prev_signal = str(
        LIVE_CONFIG.get(
            "KOR_TREND_DIRECTION",
            "NEUTRAL"
        )
    ).strip().upper()

    if prev_signal not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        prev_signal = "NEUTRAL"

    # =========================================================
    # 7. 최소 변동폭
    # =========================================================

    try:

        min_pct = float(
            LIVE_CONFIG.get(
                "MIN_TREND_PERCENT",
                0.15
            )
        )

    except (
        ValueError,
        TypeError
    ):

        min_pct = 0.15

    min_pct = max(
        0.01,
        abs(min_pct)
    )

    # =========================================================
    # 8. 현재 가격
    # =========================================================

    c_now = float(
        closes.iloc[-1]
    )

    c_prev = float(
        closes.iloc[-2]
    )

    # =========================================================
    # 9. 1분 변화율
    # =========================================================

    if c_prev != 0:

        change_1m = (
            (c_now - c_prev)
            / c_prev
        ) * 100.0

    else:

        change_1m = 0.0

    # =========================================================
    # 10. 5분 변화율
    # =========================================================

    if len(closes) >= 6:

        c_5m_ago = float(
            closes.iloc[-6]
        )

        if c_5m_ago != 0:

            change_5m = (
                (c_now - c_5m_ago)
                / c_5m_ago
            ) * 100.0

        else:

            change_5m = 0.0

        five_min_available = True

    else:

        change_5m = 0.0
        five_min_available = False

    # =========================================================
    # 11. MA5
    # =========================================================

    if len(closes) >= 5:

        ma5 = float(
            closes.iloc[-5:].mean()
        )

    else:

        ma5 = c_now

    if len(closes) >= 6:

        ma5_prev = float(
            closes.iloc[-6:-1].mean()
        )

    else:

        ma5_prev = ma5

    ma5_rising = (
        ma5 > ma5_prev
    )

    ma5_falling = (
        ma5 < ma5_prev
    )

    price_above_ma5 = (
        c_now > ma5
    )

    price_below_ma5 = (
        c_now < ma5
    )

    # =========================================================
    # 12. Bollinger Band
    # =========================================================

    try:

        bb_period = max(
            2,
            int(
                LIVE_CONFIG.get(
                    "BB_PERIOD",
                    20
                )
            )
        )

    except (
        ValueError,
        TypeError
    ):

        bb_period = 20

    try:

        bb_std_mult = float(
            LIVE_CONFIG.get(
                "BB_STD",
                2.0
            )
        )

    except (
        ValueError,
        TypeError
    ):

        bb_std_mult = 2.0

    bb_available = (
        len(closes) >= bb_period
    )

    bb_mid = c_now
    bb_mid_prev = c_now

    bb_mid_rising = False
    bb_mid_falling = False

    price_above_bb = False
    price_below_bb = False

    bb_upper = c_now
    bb_lower = c_now

    if bb_available:

        bb_mid_series = closes.rolling(
            bb_period
        ).mean()

        bb_std_series = closes.rolling(
            bb_period
        ).std(
            ddof=0
        )

        mid_now = (
            bb_mid_series.iloc[-1]
        )

        mid_prev = (
            bb_mid_series.iloc[-2]
        )

        std_now = (
            bb_std_series.iloc[-1]
        )

        if (
            pd.notna(mid_now)
            and pd.notna(std_now)
        ):

            bb_mid = float(
                mid_now
            )

            bb_mid_prev = (
                float(mid_prev)
                if pd.notna(mid_prev)
                else bb_mid
            )

            std_value = float(
                std_now
            )

            bb_mid_rising = (
                bb_mid > bb_mid_prev
            )

            bb_mid_falling = (
                bb_mid < bb_mid_prev
            )

            price_above_bb = (
                c_now > bb_mid
            )

            price_below_bb = (
                c_now < bb_mid
            )

            bb_upper = (
                bb_mid
                + bb_std_mult * std_value
            )

            bb_lower = (
                bb_mid
                - bb_std_mult * std_value
            )

    # =========================================================
    # 13. 추세선 BREAK
    # =========================================================

    try:

        trend_state = check_trendline_and_break(
            work_df,
            price_col
        )

    except Exception as e:

        trend_state = "NONE"

        log_to_file(
            f"⚠️ [KOR QUANT] 추세선 분석 실패: {e}"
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
    # 14. 4개 핵심 조건
    # =========================================================

    bullish_1m = (
        change_1m >= min_pct
    )

    bearish_1m = (
        change_1m <= -min_pct
    )

    bullish_5m = (
        five_min_available
        and change_5m >= min_pct
    )

    bearish_5m = (
        five_min_available
        and change_5m <= -min_pct
    )

    bullish_ma = (
        price_above_ma5
        and ma5_rising
    )

    bearish_ma = (
        price_below_ma5
        and ma5_falling
    )

    bullish_bb = (
        bb_available
        and price_above_bb
        and bb_mid_rising
    )

    bearish_bb = (
        bb_available
        and price_below_bb
        and bb_mid_falling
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

    # =========================================================
    # 16. 확인
    # =========================================================

    bull_confirm = (
        bull_score >= 3
    )

    bear_confirm = (
        bear_score >= 3
    )

    direction_conflict = (
        bull_confirm
        and bear_confirm
    )

    # =========================================================
    # 17. 반전 강도
    # =========================================================

    bearish_reversal_strength = bear_score

    if break_down:

        bearish_reversal_strength += 1

    bearish_reversal_strength = min(
        5,
        bearish_reversal_strength
    )

    bullish_reversal_strength = bull_score

    if break_up:

        bullish_reversal_strength += 1

    bullish_reversal_strength = min(
        5,
        bullish_reversal_strength
    )

    # =========================================================
    # 18. 확인 횟수
    # =========================================================

    try:

        base_required_count = int(
            LIVE_CONFIG.get(
                "KOR_SIGNAL_CONFIRM_COUNT",
                LIVE_CONFIG.get(
                    "SIGNAL_CONFIRM_COUNT",
                    2
                )
            )
        )

    except (
        ValueError,
        TypeError
    ):

        base_required_count = 2

    base_required_count = max(
        2,
        base_required_count
    )

    if market_type == "SIDEWAYS":

        required_count_default = max(
            3,
            base_required_count
        )

    else:

        required_count_default = (
            base_required_count
        )

    # =========================================================
    # 19. 강한 / 빠른 반전
    # =========================================================

    strong_bear_reversal = (
        bear_score >= 4
        and not direction_conflict
    )

    strong_bull_reversal = (
        bull_score >= 4
        and not direction_conflict
    )

    fast_bear_reversal = (
        bear_score >= 3
        and break_down
        and not direction_conflict
    )

    fast_bull_reversal = (
        bull_score >= 3
        and break_up
        and not direction_conflict
    )

    # =========================================================
    # 20. KOR PENDING 상태 읽기
    # =========================================================

    kor_pending_signal = str(
        LIVE_CONFIG.get(
            "KOR_PENDING_SIGNAL",
            ""
        )
    ).strip().upper()

    if kor_pending_signal not in (
        "BULLISH",
        "BEARISH"
    ):

        kor_pending_signal = None

    try:

        kor_pending_count = int(
            LIVE_CONFIG.get(
                "KOR_PENDING_COUNT",
                0
            )
        )

    except (
        ValueError,
        TypeError
    ):

        kor_pending_count = 0

    kor_pending_count = max(
        0,
        kor_pending_count
    )

    # =========================================================
    # 21. 원시 방향
    # =========================================================

    raw_signal = prev_signal
    raw_reason = ""

    # =========================================================
    # 22. 현재 BULLISH
    # =========================================================

    if prev_signal == "BULLISH":

        if strong_bear_reversal:

            raw_signal = "BEARISH"

            raw_reason = (
                "🔥 [KOR 강한 하락반전] "
                "BULLISH → BEARISH "
                f"| BULL={bull_score}/4 "
                f"| BEAR={bear_score}/4"
            )

        elif fast_bear_reversal:

            raw_signal = "BEARISH"

            raw_reason = (
                "⚡ [KOR BREAK 하락전환] "
                "BULLISH → BEARISH "
                f"| BULL={bull_score}/4 "
                f"| BEAR={bear_score}/4 "
                "| BREAK_DOWN=True"
            )

        elif (
            bear_confirm
            and not direction_conflict
        ):

            raw_signal = "BEARISH"

            raw_reason = (
                "🔻 [KOR 하락반전 후보] "
                f"| BULL={bull_score}/4 "
                f"| BEAR={bear_score}/4"
            )

        else:

            raw_signal = "BULLISH"

            raw_reason = (
                "🚀 [KOR KODEX 유지] "
                f"| BULL={bull_score}/4 "
                f"| BEAR={bear_score}/4"
            )

    # =========================================================
    # 23. 현재 BEARISH
    # =========================================================

    elif prev_signal == "BEARISH":

        if strong_bull_reversal:

            raw_signal = "BULLISH"

            raw_reason = (
                "🔥 [KOR 강한 상승반전] "
                "BEARISH → BULLISH "
                f"| BULL={bull_score}/4 "
                f"| BEAR={bear_score}/4"
            )

        elif fast_bull_reversal:

            raw_signal = "BULLISH"

            raw_reason = (
                "⚡ [KOR BREAK 상승전환] "
                "BEARISH → BULLISH "
                f"| BULL={bull_score}/4 "
                f"| BEAR={bear_score}/4 "
                "| BREAK_UP=True"
            )

        elif (
            bull_confirm
            and not direction_conflict
        ):

            raw_signal = "BULLISH"

            raw_reason = (
                "🔺 [KOR 상승반전 후보] "
                f"| BULL={bull_score}/4 "
                f"| BEAR={bear_score}/4"
            )

        else:

            raw_signal = "BEARISH"

            raw_reason = (
                "🛡️ [KOR 인버스 유지] "
                f"| BULL={bull_score}/4 "
                f"| BEAR={bear_score}/4"
            )

    # =========================================================
    # 24. 현재 NEUTRAL
    # =========================================================

    else:

        if direction_conflict:

            raw_signal = "NEUTRAL"

            raw_reason = (
                "⚪ [KOR 신규진입 관망] "
                f"BULL={bull_score}/4 "
                f"| BEAR={bear_score}/4 "
                "| 방향 충돌"
            )

        elif bull_confirm:

            raw_signal = "BULLISH"

            raw_reason = (
                "🚀 [KOR KODEX 신규진입 후보] "
                f"| BULL={bull_score}/4"
            )

        elif bear_confirm:

            raw_signal = "BEARISH"

            raw_reason = (
                "🔻 [KOR 인버스 신규진입 후보] "
                f"| BEAR={bear_score}/4"
            )

        else:

            raw_signal = "NEUTRAL"

            raw_reason = (
                "➡️ [KOR 신규진입 관망] "
                f"BULL={bull_score}/4 "
                f"| BEAR={bear_score}/4"
            )

    # =========================================================
    # 25. 최종 신호
    # =========================================================

    final_signal = prev_signal
    final_reason = raw_reason

    # =========================================================
    # 실제 스위칭 플래그 초기화
    #
    # ★ 매우 중요
    # 매 루프마다 False로 시작
    # 실제 확정된 순간에만 True
    # =========================================================

    actual_switch = False
    switch_from = None
    switch_to = None

    # =========================================================
    # NEUTRAL
    # =========================================================

    if raw_signal == "NEUTRAL":

        kor_pending_signal = None
        kor_pending_count = 0

        final_signal = prev_signal
        final_reason = raw_reason

        LIVE_CONFIG[
            "KOR_CURRENT_REQUIRED_COUNT"
        ] = 0

        if prev_signal != "NEUTRAL":

            final_reason += (
                " → 기존 방향 유지"
            )

    # =========================================================
    # 동일 방향
    # =========================================================

    elif raw_signal == prev_signal:

        kor_pending_signal = None
        kor_pending_count = 0

        final_signal = prev_signal
        final_reason = raw_reason

        LIVE_CONFIG[
            "KOR_CURRENT_REQUIRED_COUNT"
        ] = 0

    # =========================================================
    # 방향 변경 후보
    # =========================================================

    else:

        # =====================================================
        # BULLISH → BEARISH
        # =====================================================

        if raw_signal == "BEARISH":

            # -------------------------------------------------
            # 4/4 강한 반전
            # -------------------------------------------------

            if strong_bear_reversal:

                kor_pending_signal = None
                kor_pending_count = 0

                LIVE_CONFIG[
                    "KOR_CURRENT_REQUIRED_COUNT"
                ] = 1

                final_signal = "BEARISH"

                final_reason = (
                    "⚡ [KOR 4/4 즉시전환] "
                    "BULLISH → BEARISH "
                    f"| BULL={bull_score}/4 "
                    f"| BEAR={bear_score}/4"
                )

            # -------------------------------------------------
            # BREAK 하락
            # -------------------------------------------------

            elif fast_bear_reversal:

                required_count = 1

                if (
                    kor_pending_signal
                    == "BEARISH"
                ):

                    kor_pending_count += 1

                else:

                    kor_pending_signal = (
                        "BEARISH"
                    )

                    kor_pending_count = 1

                LIVE_CONFIG[
                    "KOR_CURRENT_REQUIRED_COUNT"
                ] = required_count

                if (
                    kor_pending_count
                    >= required_count
                ):

                    kor_pending_signal = None
                    kor_pending_count = 0

                    final_signal = "BEARISH"

                    final_reason = (
                        "⚡ [KOR BREAK 하락전환] "
                        "BULLISH → BEARISH "
                        f"| BULL={bull_score}/4 "
                        f"| BEAR={bear_score}/4 "
                        "| BREAK_DOWN=True"
                    )

                else:

                    final_signal = "BULLISH"

                    final_reason = (
                        "⏳ [KOR 하락반전 확인중] "
                        f"{kor_pending_count}/"
                        f"{required_count}"
                    )

            # -------------------------------------------------
            # 일반 반전
            # -------------------------------------------------

            elif bear_score >= 3:

                required_count = (
                    required_count_default
                )

                if (
                    kor_pending_signal
                    == "BEARISH"
                ):

                    kor_pending_count += 1

                else:

                    kor_pending_signal = (
                        "BEARISH"
                    )

                    kor_pending_count = 1

                LIVE_CONFIG[
                    "KOR_CURRENT_REQUIRED_COUNT"
                ] = required_count

                current_confirm_count = (
                    kor_pending_count
                )

                if (
                    current_confirm_count
                    >= required_count
                ):

                    # ★ 확정 전 현재 카운트를 보존
                    confirm_count_display = (
                        current_confirm_count
                    )

                    kor_pending_signal = None
                    kor_pending_count = 0

                    final_signal = "BEARISH"

                    final_reason = (
                        "⚡ [KOR 하락반전 확정] "
                        "BULLISH → BEARISH "
                        f"| BULL={bull_score}/4 "
                        f"| BEAR={bear_score}/4 "
                        f"| CONFIRM="
                        f"{confirm_count_display}/"
                        f"{required_count}"
                    )

                else:

                    final_signal = "BULLISH"

                    final_reason = (
                        "⏳ [KOR 하락반전 확인중] "
                        f"{current_confirm_count}/"
                        f"{required_count}"
                    )

            # -------------------------------------------------
            # 약한 반전
            # -------------------------------------------------

            else:

                kor_pending_signal = None
                kor_pending_count = 0

                LIVE_CONFIG[
                    "KOR_CURRENT_REQUIRED_COUNT"
                ] = 0

                final_signal = "BULLISH"

                final_reason = (
                    "⏸️ [KOR 하락반전 약함] "
                    "BULLISH 유지"
                )

        # =====================================================
        # BEARISH → BULLISH
        # =====================================================

        else:

            # -------------------------------------------------
            # 4/4 강한 반전
            # -------------------------------------------------

            if strong_bull_reversal:

                kor_pending_signal = None
                kor_pending_count = 0

                LIVE_CONFIG[
                    "KOR_CURRENT_REQUIRED_COUNT"
                ] = 1

                final_signal = "BULLISH"

                final_reason = (
                    "⚡ [KOR 4/4 즉시전환] "
                    "BEARISH → BULLISH "
                    f"| BULL={bull_score}/4 "
                    f"| BEAR={bear_score}/4"
                )

            # -------------------------------------------------
            # BREAK 상승
            # -------------------------------------------------

            elif fast_bull_reversal:

                required_count = 1

                if (
                    kor_pending_signal
                    == "BULLISH"
                ):

                    kor_pending_count += 1

                else:

                    kor_pending_signal = (
                        "BULLISH"
                    )

                    kor_pending_count = 1

                LIVE_CONFIG[
                    "KOR_CURRENT_REQUIRED_COUNT"
                ] = required_count

                if (
                    kor_pending_count
                    >= required_count
                ):

                    kor_pending_signal = None
                    kor_pending_count = 0

                    final_signal = "BULLISH"

                    final_reason = (
                        "⚡ [KOR BREAK 상승전환] "
                        "BEARISH → BULLISH "
                        f"| BULL={bull_score}/4 "
                        f"| BEAR={bear_score}/4 "
                        "| BREAK_UP=True"
                    )

                else:

                    final_signal = "BEARISH"

                    final_reason = (
                        "⏳ [KOR 상승반전 확인중] "
                        f"{kor_pending_count}/"
                        f"{required_count}"
                    )

            # -------------------------------------------------
            # 일반 반전
            # -------------------------------------------------

            elif bull_score >= 3:

                required_count = (
                    required_count_default
                )

                if (
                    kor_pending_signal
                    == "BULLISH"
                ):

                    kor_pending_count += 1

                else:

                    kor_pending_signal = (
                        "BULLISH"
                    )

                    kor_pending_count = 1

                LIVE_CONFIG[
                    "KOR_CURRENT_REQUIRED_COUNT"
                ] = required_count

                current_confirm_count = (
                    kor_pending_count
                )

                if (
                    current_confirm_count
                    >= required_count
                ):

                    confirm_count_display = (
                        current_confirm_count
                    )

                    kor_pending_signal = None
                    kor_pending_count = 0

                    final_signal = "BULLISH"

                    final_reason = (
                        "⚡ [KOR 상승반전 확정] "
                        "BEARISH → BULLISH "
                        f"| BULL={bull_score}/4 "
                        f"| BEAR={bear_score}/4 "
                        f"| CONFIRM="
                        f"{confirm_count_display}/"
                        f"{required_count}"
                    )

                else:

                    final_signal = "BEARISH"

                    final_reason = (
                        "⏳ [KOR 상승반전 확인중] "
                        f"{current_confirm_count}/"
                        f"{required_count}"
                    )

            # -------------------------------------------------
            # 약한 반전
            # -------------------------------------------------

            else:

                kor_pending_signal = None
                kor_pending_count = 0

                LIVE_CONFIG[
                    "KOR_CURRENT_REQUIRED_COUNT"
                ] = 0

                final_signal = "BEARISH"

                final_reason = (
                    "⏸️ [KOR 상승반전 약함] "
                    "BEARISH 유지"
                )

    # =========================================================
    # 26. ★ 최종 실제 스위칭 판정
    # =========================================================

    actual_switch = (
        prev_signal in (
            "BULLISH",
            "BEARISH"
        )
        and final_signal in (
            "BULLISH",
            "BEARISH"
        )
        and prev_signal != final_signal
    )

    # =========================================================
    # 27. 스위칭 방향
    # =========================================================

    if actual_switch:

        switch_from = prev_signal
        switch_to = final_signal

    else:

        switch_from = None
        switch_to = None

    # =========================================================
    # 28. 상태 저장
    # =========================================================

    LIVE_CONFIG[
        "KOR_TREND_DIRECTION"
    ] = final_signal

    LIVE_CONFIG[
        "KOR_BULL_SCORE"
    ] = bull_score

    LIVE_CONFIG[
        "KOR_BEAR_SCORE"
    ] = bear_score

    LIVE_CONFIG[
        "KOR_BULL_CONFIRM"
    ] = bull_confirm

    LIVE_CONFIG[
        "KOR_BEAR_CONFIRM"
    ] = bear_confirm

    LIVE_CONFIG[
        "KOR_DIRECTION_CONFLICT"
    ] = direction_conflict

    LIVE_CONFIG[
        "KOR_PENDING_SIGNAL"
    ] = kor_pending_signal

    LIVE_CONFIG[
        "KOR_PENDING_COUNT"
    ] = kor_pending_count

    LIVE_CONFIG[
        "KOR_1M_CHANGE"
    ] = change_1m

    LIVE_CONFIG[
        "KOR_5M_CHANGE"
    ] = change_5m

    LIVE_CONFIG[
        "KOR_MA5"
    ] = ma5

    LIVE_CONFIG[
        "KOR_MA5_RISING"
    ] = ma5_rising

    LIVE_CONFIG[
        "KOR_MA5_FALLING"
    ] = ma5_falling

    LIVE_CONFIG[
        "KOR_BB_MID"
    ] = bb_mid

    LIVE_CONFIG[
        "KOR_BB_MID_RISING"
    ] = bb_mid_rising

    LIVE_CONFIG[
        "KOR_BB_MID_FALLING"
    ] = bb_mid_falling

    LIVE_CONFIG[
        "KOR_TREND_STATE"
    ] = trend_state

    LIVE_CONFIG[
        "KOR_BREAK_UP"
    ] = break_up

    LIVE_CONFIG[
        "KOR_BREAK_DOWN"
    ] = break_down

    LIVE_CONFIG[
        "KOR_BULL_REVERSAL_STRENGTH"
    ] = bullish_reversal_strength

    LIVE_CONFIG[
        "KOR_BEAR_REVERSAL_STRENGTH"
    ] = bearish_reversal_strength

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
        "KOR_FINAL_DIRECTION"
    ] = final_signal

    # =========================================================
    # 29. ★ 실제 스위칭 정보
    # =========================================================

    LIVE_CONFIG[
        "KOR_ACTUAL_SWITCH"
    ] = actual_switch

    LIVE_CONFIG[
        "KOR_SWITCH_FROM"
    ] = switch_from

    LIVE_CONFIG[
        "KOR_SWITCH_TO"
    ] = switch_to

    # =========================================================
    # 30. Quant 방향
    # =========================================================

    LIVE_CONFIG[
        "KOR_QUANT_DIRECTION"
    ] = final_signal

    LIVE_CONFIG[
        "KOR_QUANT_REASON"
    ] = final_reason

    # =========================================================
    # 31. ★ 상세 로그
    # =========================================================

    if actual_switch:

        log_to_file(
            f"⚡ [KOR ACTUAL SWITCH] "
            f"{switch_from} → {switch_to} "
            f"| BULL={bull_score}/4 "
            f"| BEAR={bear_score}/4 "
            f"| BREAK_UP={break_up} "
            f"| BREAK_DOWN={break_down} "
            f"| REASON={final_reason}"
        )

    else:

        log_to_file(
            f"🎯 [KOR QUANT FINAL] "
            f"{prev_signal} → {final_signal} "
            f"| MARKET={market_type} "
            f"| BULL={bull_score}/4 "
            f"| BEAR={bear_score}/4 "
            f"| PENDING={kor_pending_signal} "
            f"| COUNT={kor_pending_count} "
            f"| {final_reason}"
        )

    # =========================================================
    # 32. ★ 최종 반환
    # =========================================================

    return {

        "MARKET_STATE": (
            f"SIMPLE_KOR_{market_type}"
        ),

        "KOR_TREND_DIRECTION": final_signal,

        # -----------------------------------------------------
        # 핵심 점수
        # -----------------------------------------------------

        "BULL_SCORE": bull_score,
        "BEAR_SCORE": bear_score,

        "KOR_BULL_SCORE": bull_score,
        "KOR_BEAR_SCORE": bear_score,

        # -----------------------------------------------------
        # 확인 상태
        # -----------------------------------------------------

        "KOR_BULL_CONFIRM": bull_confirm,
        "KOR_BEAR_CONFIRM": bear_confirm,

        "KOR_DIRECTION_CONFLICT": (
            direction_conflict
        ),

        # -----------------------------------------------------
        # Pending
        # -----------------------------------------------------

        "KOR_PENDING_SIGNAL": (
            kor_pending_signal
        ),

        "KOR_PENDING_COUNT": (
            kor_pending_count
        ),

        "KOR_CURRENT_REQUIRED_COUNT": (
            LIVE_CONFIG.get(
                "KOR_CURRENT_REQUIRED_COUNT",
                0
            )
        ),

        # -----------------------------------------------------
        # 변화율
        # -----------------------------------------------------

        "KOR_1M_CHANGE": change_1m,
        "KOR_5M_CHANGE": change_5m,

        # -----------------------------------------------------
        # MA
        # -----------------------------------------------------

        "KOR_MA5": ma5,
        "KOR_MA5_RISING": ma5_rising,
        "KOR_MA5_FALLING": ma5_falling,

        # -----------------------------------------------------
        # Bollinger
        # -----------------------------------------------------

        "KOR_BB_MID": bb_mid,
        "KOR_BB_MID_RISING": bb_mid_rising,
        "KOR_BB_MID_FALLING": bb_mid_falling,

        # -----------------------------------------------------
        # Break
        # -----------------------------------------------------

        "KOR_TREND_STATE": trend_state,
        "KOR_BREAK_UP": break_up,
        "KOR_BREAK_DOWN": break_down,

        # -----------------------------------------------------
        # 반전 강도
        # -----------------------------------------------------

        "KOR_BULL_REVERSAL_STRENGTH": (
            bullish_reversal_strength
        ),

        "KOR_BEAR_REVERSAL_STRENGTH": (
            bearish_reversal_strength
        ),

        "KOR_STRONG_BULL_REVERSAL": (
            strong_bull_reversal
        ),

        "KOR_STRONG_BEAR_REVERSAL": (
            strong_bear_reversal
        ),

        "KOR_FAST_BULL_REVERSAL": (
            fast_bull_reversal
        ),

        "KOR_FAST_BEAR_REVERSAL": (
            fast_bear_reversal
        ),

        # -----------------------------------------------------
        # ★ 실제 스위칭
        # -----------------------------------------------------

        "KOR_ACTUAL_SWITCH": actual_switch,

        "KOR_SWITCH_FROM": switch_from,

        "KOR_SWITCH_TO": switch_to,

        # -----------------------------------------------------
        # Quant
        # -----------------------------------------------------

        "KOR_QUANT_DIRECTION": final_signal,

        "KOR_QUANT_REASON": final_reason,

        # -----------------------------------------------------
        # 최종
        # -----------------------------------------------------

        "REASON": final_reason
    }

# ==============================================================================

# ==============================================================================
# ==============================================================================
# 🧠 KOR / USA 분리형 Gemini AI 분석
# ==============================================================================

def usa_quant_engine(df: pd.DataFrame) -> dict:
    """
    =========================================================
    [USA SOXL ↔ SOXS 전용 퀀트 엔진 - KOR 구조 통일 FINAL]
    =========================================================

    BULLISH = SOXL
    BEARISH = SOXS
    NEUTRAL = 신규 진입 대기

    =========================================================
    핵심 구조
    =========================================================

    1. USA 상태만 사용
    2. KOR 상태 절대 참조하지 않음
    3. VWAP / EMA / 1M / 3M / 5M / RSI / MACD /
       BB / ACC / CANDLE 종합 점수
    4. BULL / BEAR GAP 사용
    5. 조기 반전 후보
    6. 일반 반전
    7. 강한 반전 즉시 전환
    8. 방향 충돌 시 전환 금지
    9. PENDING 확인 횟수 적용
    10. final_signal이 실제로 변경된 순간만
        USA_ACTUAL_SWITCH=True
    11. USA_SWITCH_FROM / USA_SWITCH_TO 저장
    12. 후보/PENDING에서는 ACTUAL_SWITCH=False
    13. Telegram은 이 함수에서 직접 보내지 않음
    14. 상위 data_thread()에서
        USA_ACTUAL_SWITCH=True 감지
        → Telegram
        → 매도
        → 매수
    15. 기존 코드 호환을 위해
        USA_SWITCH_EVENT도 동일한 값으로 저장
    """

    import numpy as np

    # =========================================================
    # 내부 기본 반환
    # =========================================================

    def _empty_result(reason):

        LIVE_CONFIG["USA_ACTUAL_SWITCH"] = False
        LIVE_CONFIG["USA_SWITCH_EVENT"] = False
        LIVE_CONFIG["USA_SWITCH_FROM"] = None
        LIVE_CONFIG["USA_SWITCH_TO"] = None

        return {
            "MARKET_STATE": "USA_SCALPER",
            "USA_TREND_DIRECTION": "NEUTRAL",

            "BULL_SCORE": 0,
            "BEAR_SCORE": 0,
            "SCORE_GAP": 0,

            "USA_BULL_SCORE": 0,
            "USA_BEAR_SCORE": 0,

            "USA_BULL_CONFIRM": False,
            "USA_BEAR_CONFIRM": False,
            "USA_DIRECTION_CONFLICT": False,

            "USA_PENDING_SIGNAL": None,
            "USA_PENDING_COUNT": 0,
            "USA_REQUIRED_COUNT": 0,

            "USA_ACTUAL_SWITCH": False,
            "USA_SWITCH_EVENT": False,

            "USA_SWITCH_FROM": None,
            "USA_SWITCH_TO": None,

            "USA_QUANT_DIRECTION": "NEUTRAL",
            "USA_QUANT_REASON": reason,

            "REASON": reason
        }

    # =========================================================
    # 1. 데이터 검사
    # =========================================================

    if df is None or not isinstance(df, pd.DataFrame):

        return _empty_result(
            "⚠️ [USA] 시장 데이터 없음"
        )

    if len(df) < 30:

        return _empty_result(
            f"⚠️ [USA] 데이터 부족 | bars={len(df)}"
        )

    work_df = df.copy()

    # =========================================================
    # 2. 가격 컬럼
    # =========================================================

    price_col = next(
        (
            c for c in [
                "stck_prpr",
                "close",
                "Close",
                "종가"
            ]
            if c in work_df.columns
        ),
        None
    )

    if price_col is None:

        return _empty_result(
            "⚠️ [USA] 종가 컬럼 없음"
        )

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

    if len(closes) < 30:

        return _empty_result(
            f"⚠️ [USA] 유효 데이터 부족 | bars={len(closes)}"
        )

    # =========================================================
    # 3. 고가 / 저가 / 거래량
    # =========================================================

    high_col = next(
        (
            c for c in [
                "high",
                "stck_hgpr",
                "High"
            ]
            if c in work_df.columns
        ),
        None
    )

    low_col = next(
        (
            c for c in [
                "low",
                "stck_lwpr",
                "Low"
            ]
            if c in work_df.columns
        ),
        None
    )

    volume_col = next(
        (
            c for c in [
                "volume",
                "acml_vol",
                "Volume"
            ]
            if c in work_df.columns
        ),
        None
    )

    if high_col:

        highs = pd.to_numeric(
            work_df[high_col],
            errors="coerce"
        ).fillna(closes)

    else:

        highs = closes.copy()

    if low_col:

        lows = pd.to_numeric(
            work_df[low_col],
            errors="coerce"
        ).fillna(closes)

    else:

        lows = closes.copy()

    if volume_col:

        volumes = pd.to_numeric(
            work_df[volume_col],
            errors="coerce"
        ).fillna(0.0)

    else:

        volumes = pd.Series(
            1.0,
            index=work_df.index
        )

    # =========================================================
    # 4. 이전 USA 방향
    # =========================================================

    prev_signal = str(
        LIVE_CONFIG.get(
            "USA_TREND_DIRECTION",
            "NEUTRAL"
        )
    ).strip().upper()

    if prev_signal not in (
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ):

        prev_signal = "NEUTRAL"

    # =========================================================
    # 5. 현재 가격
    # =========================================================

    c_now = float(
        closes.iloc[-1]
    )

    # =========================================================
    # 6. 모멘텀
    # =========================================================

    def pct_change_from(n):

        if len(closes) <= n:
            return 0.0

        old_price = float(
            closes.iloc[-(n + 1)]
        )

        if old_price == 0:
            return 0.0

        return (
            (c_now - old_price)
            / old_price
        ) * 100.0

    change_1m = pct_change_from(1)
    change_3m = pct_change_from(3)
    change_5m = pct_change_from(5)

    # =========================================================
    # 7. EMA
    # =========================================================

    ema5_series = closes.ewm(
        span=5,
        adjust=False
    ).mean()

    ema20_series = closes.ewm(
        span=20,
        adjust=False
    ).mean()

    ema5 = float(
        ema5_series.iloc[-1]
    )

    ema20 = float(
        ema20_series.iloc[-1]
    )

    ema5_prev = float(
        ema5_series.iloc[-2]
    )

    ema20_prev = float(
        ema20_series.iloc[-2]
    )

    ema5_rising = (
        ema5 > ema5_prev
    )

    ema5_falling = (
        ema5 < ema5_prev
    )

    ema20_rising = (
        ema20 > ema20_prev
    )

    ema20_falling = (
        ema20 < ema20_prev
    )

    bullish_ema = (
        ema5 > ema20
        and ema5_rising
    )

    bearish_ema = (
        ema5 < ema20
        and ema5_falling
    )

    # =========================================================
    # 8. VWAP
    # =========================================================

    typical_price = (
        highs + lows + closes
    ) / 3.0

    cumulative_volume = (
        volumes.cumsum()
    )

    cumulative_pv = (
        typical_price * volumes
    ).cumsum()

    vwap_series = (
        cumulative_pv
        / cumulative_volume.replace(
            0,
            np.nan
        )
    )

    vwap_series = (
        vwap_series
        .ffill()
        .bfill()
    )

    vwap = float(
        vwap_series.iloc[-1]
    )

    bullish_vwap = (
        c_now > vwap
    )

    bearish_vwap = (
        c_now < vwap
    )

    # =========================================================
    # 9. RSI
    # =========================================================

    delta = closes.diff()

    gain = delta.clip(
        lower=0
    )

    loss = -delta.clip(
        upper=0
    )

    avg_gain = gain.rolling(
        14,
        min_periods=14
    ).mean()

    avg_loss = loss.rolling(
        14,
        min_periods=14
    ).mean()

    rs = (
        avg_gain
        / avg_loss.replace(
            0,
            np.nan
        )
    )

    rsi_series = (
        100
        - (
            100
            / (1 + rs)
        )
    )

    rsi = float(
        rsi_series.iloc[-1]
    )

    if not np.isfinite(rsi):

        rsi = 50.0

    # =========================================================
    # 10. MACD
    # =========================================================

    ema12 = closes.ewm(
        span=12,
        adjust=False
    ).mean()

    ema26 = closes.ewm(
        span=26,
        adjust=False
    ).mean()

    macd_series = (
        ema12 - ema26
    )

    signal_series = (
        macd_series
        .ewm(
            span=9,
            adjust=False
        )
        .mean()
    )

    macd = float(
        macd_series.iloc[-1]
    )

    macd_signal = float(
        signal_series.iloc[-1]
    )

    macd_hist = (
        macd - macd_signal
    )

    bullish_macd = (
        macd > macd_signal
        and macd_hist > 0
    )

    bearish_macd = (
        macd < macd_signal
        and macd_hist < 0
    )

    # =========================================================
    # 11. Bollinger 중심선
    # =========================================================

    bb_mid_series = closes.rolling(
        20,
        min_periods=20
    ).mean()

    bb_mid = float(
        bb_mid_series.iloc[-1]
    )

    bb_mid_prev = float(
        bb_mid_series.iloc[-2]
    )

    bb_rising = (
        bb_mid > bb_mid_prev
    )

    bb_falling = (
        bb_mid < bb_mid_prev
    )

    bullish_bb = (
        c_now > bb_mid
        and bb_rising
    )

    bearish_bb = (
        c_now < bb_mid
        and bb_falling
    )

    # =========================================================
    # 12. 모멘텀 가속도
    # =========================================================

    previous_1m = pct_change_from(2)

    acceleration = (
        change_1m
        - previous_1m
    )

    bullish_acceleration = (
        acceleration > 0
    )

    bearish_acceleration = (
        acceleration < 0
    )

    # =========================================================
    # 13. 캔들 방향
    # =========================================================

    candle_bull = (
        float(closes.iloc[-1])
        >
        float(closes.iloc[-2])
    )

    candle_bear = (
        float(closes.iloc[-1])
        <
        float(closes.iloc[-2])
    )

    # =========================================================
    # 14. 점수
    # =========================================================

    bull_score = 0
    bear_score = 0

    bull_reason = []
    bear_reason = []

    # ---------------------------------------------------------
    # VWAP
    # ---------------------------------------------------------

    if bullish_vwap:

        bull_score += 2
        bull_reason.append("VWAP↑")

    elif bearish_vwap:

        bear_score += 2
        bear_reason.append("VWAP↓")

    # ---------------------------------------------------------
    # EMA
    # ---------------------------------------------------------

    if bullish_ema:

        bull_score += 2
        bull_reason.append("EMA↑")

    elif bearish_ema:

        bear_score += 2
        bear_reason.append("EMA↓")

    # ---------------------------------------------------------
    # 1M
    # ---------------------------------------------------------

    if change_1m > 0:

        bull_score += 1
        bull_reason.append("1M↑")

    elif change_1m < 0:

        bear_score += 1
        bear_reason.append("1M↓")

    # ---------------------------------------------------------
    # 3M
    # ---------------------------------------------------------

    if change_3m > 0:

        bull_score += 1
        bull_reason.append("3M↑")

    elif change_3m < 0:

        bear_score += 1
        bear_reason.append("3M↓")

    # ---------------------------------------------------------
    # 5M
    # ---------------------------------------------------------

    if change_5m > 0:

        bull_score += 1
        bull_reason.append("5M↑")

    elif change_5m < 0:

        bear_score += 1
        bear_reason.append("5M↓")

    # ---------------------------------------------------------
    # RSI
    # ---------------------------------------------------------

    if 52 <= rsi <= 72:

        bull_score += 1
        bull_reason.append(
            f"RSI↑({rsi:.1f})"
        )

    elif 28 <= rsi <= 48:

        bear_score += 1
        bear_reason.append(
            f"RSI↓({rsi:.1f})"
        )

    # ---------------------------------------------------------
    # MACD
    # ---------------------------------------------------------

    if bullish_macd:

        bull_score += 1
        bull_reason.append("MACD↑")

    elif bearish_macd:

        bear_score += 1
        bear_reason.append("MACD↓")

    # ---------------------------------------------------------
    # BB
    # ---------------------------------------------------------

    if bullish_bb:

        bull_score += 1
        bull_reason.append("BB↑")

    elif bearish_bb:

        bear_score += 1
        bear_reason.append("BB↓")

    # ---------------------------------------------------------
    # ACC
    # ---------------------------------------------------------

    if bullish_acceleration:

        bull_score += 1
        bull_reason.append("ACC↑")

    elif bearish_acceleration:

        bear_score += 1
        bear_reason.append("ACC↓")

    # ---------------------------------------------------------
    # Candle
    # ---------------------------------------------------------

    if candle_bull:

        bull_score += 1
        bull_reason.append("CANDLE↑")

    elif candle_bear:

        bear_score += 1
        bear_reason.append("CANDLE↓")

    # =========================================================
    # 15. GAP
    # =========================================================

    score_gap = (
        bull_score - bear_score
    )

    # =========================================================
    # 16. 확인 기준
    # =========================================================

    bull_confirm = (
        bull_score >= 8
    )

    bear_confirm = (
        bear_score >= 8
    )

    direction_conflict = (
        bull_confirm
        and bear_confirm
    )

    # =========================================================
    # 17. 조기 반전 후보
    # =========================================================

    early_bear_reversal = (
        bear_score >= 6
        and bear_score >= bull_score + 3
        and not direction_conflict
    )

    early_bull_reversal = (
        bull_score >= 6
        and bull_score >= bear_score + 3
        and not direction_conflict
    )

    # =========================================================
    # 18. 일반 반전
    # =========================================================

    normal_bear_reversal = (
        bear_score >= 8
        and bear_score >= bull_score + 3
        and not direction_conflict
    )

    normal_bull_reversal = (
        bull_score >= 8
        and bull_score >= bear_score + 3
        and not direction_conflict
    )

    # =========================================================
    # 19. 강한 반전
    # =========================================================

    strong_bear_reversal = (
        bear_score >= 10
        and bear_score >= bull_score + 4
        and not direction_conflict
    )

    strong_bull_reversal = (
        bull_score >= 10
        and bull_score >= bear_score + 4
        and not direction_conflict
    )

    # =========================================================
    # 20. Pending 상태
    # =========================================================

    pending_signal = str(
        LIVE_CONFIG.get(
            "USA_PENDING_SIGNAL",
            ""
        )
    ).strip().upper()

    if pending_signal not in (
        "BULLISH",
        "BEARISH"
    ):

        pending_signal = None

    try:

        pending_count = int(
            LIVE_CONFIG.get(
                "USA_PENDING_COUNT",
                0
            )
            or 0
        )

    except (
        ValueError,
        TypeError
    ):

        pending_count = 0

    pending_count = max(
        0,
        pending_count
    )

    # =========================================================
    # 21. 확인 횟수
    # =========================================================

    try:

        required_count = int(
            LIVE_CONFIG.get(
                "USA_SIGNAL_CONFIRM_COUNT",
                2
            )
            or 2
        )

    except (
        ValueError,
        TypeError
    ):

        required_count = 2

    required_count = max(
        1,
        required_count
    )

    # =========================================================
    # 22. 원시 방향
    # =========================================================

    raw_signal = prev_signal
    raw_reason = ""

    # =========================================================
    # 23. 현재 BULLISH
    # =========================================================

    if prev_signal == "BULLISH":

        if strong_bear_reversal:

            raw_signal = "BEARISH"

            raw_reason = (
                "🔥 [USA 강한 하락반전] "
                "SOXL → SOXS "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| GAP={score_gap:+d} "
                f"| {' / '.join(bear_reason)}"
            )

        elif normal_bear_reversal:

            raw_signal = "BEARISH"

            raw_reason = (
                "🔻 [USA 하락반전] "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| GAP={score_gap:+d} "
                f"| {' / '.join(bear_reason)}"
            )

        elif early_bear_reversal:

            raw_signal = "BEARISH"

            raw_reason = (
                "⚠️ [USA 조기 하락반전 후보] "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| GAP={score_gap:+d} "
                f"| {' / '.join(bear_reason)}"
            )

        else:

            raw_signal = "BULLISH"

            raw_reason = (
                "🚀 [USA SOXL 유지] "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| GAP={score_gap:+d}"
            )

    # =========================================================
    # 24. 현재 BEARISH
    # =========================================================

    elif prev_signal == "BEARISH":

        if strong_bull_reversal:

            raw_signal = "BULLISH"

            raw_reason = (
                "🔥 [USA 강한 상승반전] "
                "SOXS → SOXL "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| GAP={score_gap:+d} "
                f"| {' / '.join(bull_reason)}"
            )

        elif normal_bull_reversal:

            raw_signal = "BULLISH"

            raw_reason = (
                "🔺 [USA 상승반전] "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| GAP={score_gap:+d} "
                f"| {' / '.join(bull_reason)}"
            )

        elif early_bull_reversal:

            raw_signal = "BULLISH"

            raw_reason = (
                "⚠️ [USA 조기 상승반전 후보] "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| GAP={score_gap:+d} "
                f"| {' / '.join(bull_reason)}"
            )

        else:

            raw_signal = "BEARISH"

            raw_reason = (
                "🛡️ [USA SOXS 유지] "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| GAP={score_gap:+d}"
            )

    # =========================================================
    # 25. 현재 NEUTRAL
    # =========================================================

    else:

        if direction_conflict:

            raw_signal = "NEUTRAL"

            raw_reason = (
                "⚪ [USA 신규진입 관망] "
                "방향 충돌 "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score}"
            )

        elif (
            strong_bull_reversal
            or normal_bull_reversal
        ):

            raw_signal = "BULLISH"

            raw_reason = (
                "🚀 [USA SOXL 신규진입] "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| GAP={score_gap:+d}"
            )

        elif (
            strong_bear_reversal
            or normal_bear_reversal
        ):

            raw_signal = "BEARISH"

            raw_reason = (
                "🔻 [USA SOXS 신규진입] "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| GAP={score_gap:+d}"
            )

        else:

            raw_signal = "NEUTRAL"

            raw_reason = (
                "➡️ [USA 신규진입 관망] "
                f"| BULL={bull_score} "
                f"| BEAR={bear_score} "
                f"| GAP={score_gap:+d}"
            )

    # =========================================================
    # 26. 최종 신호
    # =========================================================

    final_signal = prev_signal
    final_reason = raw_reason

    # =========================================================
    # ★ 실제 스위칭 플래그
    #
    # KOR와 동일한 구조
    # =========================================================

    actual_switch = False
    switch_from = None
    switch_to = None

    confirmed_pending_count = 0

    # =========================================================
    # 27. NEUTRAL
    # =========================================================

    if raw_signal == "NEUTRAL":

        final_signal = prev_signal
        pending_signal = None
        pending_count = 0

        final_reason = raw_reason

        if prev_signal != "NEUTRAL":

            final_reason += (
                " → 기존 방향 유지"
            )

    # =========================================================
    # 28. 동일 방향
    # =========================================================

    elif raw_signal == prev_signal:

        final_signal = prev_signal

        pending_signal = None
        pending_count = 0

        final_reason = raw_reason

    # =========================================================
    # 29. 방향 변경 후보
    # =========================================================

    else:

        # =====================================================
        # 강한 반전 → 즉시 전환
        # =====================================================

        if (
            strong_bull_reversal
            or strong_bear_reversal
        ):

            final_signal = raw_signal

            final_reason = (
                raw_reason
                + " | 🔥 강한반전 즉시전환"
            )

            pending_signal = None
            pending_count = 0

        # =====================================================
        # 일반 / 조기 반전 → Pending
        # =====================================================

        else:

            if pending_signal == raw_signal:

                pending_count += 1

            else:

                pending_signal = raw_signal
                pending_count = 1

            confirmed_pending_count = (
                pending_count
            )

            # -------------------------------------------------
            # 확인 완료
            # -------------------------------------------------

            if pending_count >= required_count:

                final_signal = raw_signal

                final_reason = (
                    raw_reason
                    + " | ✅ 반전확정 "
                    f"{confirmed_pending_count}/"
                    f"{required_count}"
                )

                pending_signal = None
                pending_count = 0

            # -------------------------------------------------
            # 확인 중
            # -------------------------------------------------

            else:

                final_signal = prev_signal

                final_reason = (
                    "⏳ [USA 반전 확인중] "
                    f"{prev_signal} 유지 "
                    f"| {pending_count}/"
                    f"{required_count} "
                    f"| 후보={raw_signal} "
                    f"| BULL={bull_score} "
                    f"| BEAR={bear_score} "
                    f"| GAP={score_gap:+d}"
                )

    # =========================================================
    # 30. ★★★★★ 실제 스위칭 판정 ★★★★★
    #
    # KOR의 actual_switch와 완전히 동일한 개념
    #
    # 후보       → False
    # Pending    → False
    # 확정 전환  → True
    # =========================================================

    actual_switch = (
        prev_signal in (
            "BULLISH",
            "BEARISH"
        )
        and final_signal in (
            "BULLISH",
            "BEARISH"
        )
        and prev_signal != final_signal
    )

    # =========================================================
    # 31. 스위칭 방향
    # =========================================================

    if actual_switch:

        switch_from = prev_signal
        switch_to = final_signal

        final_reason += (
            " | ⚡ USA ACTUAL SWITCH"
        )

    else:

        switch_from = None
        switch_to = None

    # =========================================================
    # 32. 상태 저장
    # =========================================================

    LIVE_CONFIG[
        "USA_TREND_DIRECTION"
    ] = final_signal

    LIVE_CONFIG[
        "USA_PENDING_SIGNAL"
    ] = pending_signal

    LIVE_CONFIG[
        "USA_PENDING_COUNT"
    ] = pending_count

    LIVE_CONFIG[
        "USA_BULL_SCORE"
    ] = bull_score

    LIVE_CONFIG[
        "USA_BEAR_SCORE"
    ] = bear_score

    LIVE_CONFIG[
        "USA_SCORE_GAP"
    ] = score_gap

    LIVE_CONFIG[
        "USA_BULL_CONFIRM"
    ] = bull_confirm

    LIVE_CONFIG[
        "USA_BEAR_CONFIRM"
    ] = bear_confirm

    LIVE_CONFIG[
        "USA_DIRECTION_CONFLICT"
    ] = direction_conflict

    # =========================================================
    # ★ KOR와 동일한 실제 스위칭 정보
    # =========================================================

    LIVE_CONFIG[
        "USA_ACTUAL_SWITCH"
    ] = actual_switch

    LIVE_CONFIG[
        "USA_SWITCH_FROM"
    ] = switch_from

    LIVE_CONFIG[
        "USA_SWITCH_TO"
    ] = switch_to

    # =========================================================
    # ★ 기존 USA_SWITCH_EVENT도 유지
    #
    # 기존 data_thread가 이 값을 사용하더라도
    # 동일하게 동작하도록 호환
    # =========================================================

    LIVE_CONFIG[
        "USA_SWITCH_EVENT"
    ] = actual_switch

    # =========================================================
    # 33. 기술지표 저장
    # =========================================================

    LIVE_CONFIG[
        "USA_1M_CHANGE"
    ] = change_1m

    LIVE_CONFIG[
        "USA_3M_CHANGE"
    ] = change_3m

    LIVE_CONFIG[
        "USA_5M_CHANGE"
    ] = change_5m

    LIVE_CONFIG[
        "USA_VWAP"
    ] = vwap

    LIVE_CONFIG[
        "USA_EMA5"
    ] = ema5

    LIVE_CONFIG[
        "USA_EMA20"
    ] = ema20

    LIVE_CONFIG[
        "USA_EMA5_RISING"
    ] = ema5_rising

    LIVE_CONFIG[
        "USA_EMA5_FALLING"
    ] = ema5_falling

    LIVE_CONFIG[
        "USA_EMA20_RISING"
    ] = ema20_rising

    LIVE_CONFIG[
        "USA_EMA20_FALLING"
    ] = ema20_falling

    LIVE_CONFIG[
        "USA_RSI"
    ] = rsi

    LIVE_CONFIG[
        "USA_MACD"
    ] = macd

    LIVE_CONFIG[
        "USA_MACD_SIGNAL"
    ] = macd_signal

    LIVE_CONFIG[
        "USA_MACD_HIST"
    ] = macd_hist

    LIVE_CONFIG[
        "USA_BB_MID"
    ] = bb_mid

    LIVE_CONFIG[
        "USA_BB_RISING"
    ] = bb_rising

    LIVE_CONFIG[
        "USA_BB_FALLING"
    ] = bb_falling

    LIVE_CONFIG[
        "USA_ACCELERATION"
    ] = acceleration

    LIVE_CONFIG[
        "USA_CANDLE_BULL"
    ] = candle_bull

    LIVE_CONFIG[
        "USA_CANDLE_BEAR"
    ] = candle_bear

    # =========================================================
    # 34. 반전 상태 저장
    # =========================================================

    LIVE_CONFIG[
        "USA_BULL_REVERSAL_STRENGTH"
    ] = bull_score

    LIVE_CONFIG[
        "USA_BEAR_REVERSAL_STRENGTH"
    ] = bear_score

    LIVE_CONFIG[
        "USA_STRONG_BULL"
    ] = strong_bull_reversal

    LIVE_CONFIG[
        "USA_STRONG_BEAR"
    ] = strong_bear_reversal

    LIVE_CONFIG[
        "USA_NORMAL_BULL"
    ] = normal_bull_reversal

    LIVE_CONFIG[
        "USA_NORMAL_BEAR"
    ] = normal_bear_reversal

    LIVE_CONFIG[
        "USA_EARLY_BULL"
    ] = early_bull_reversal

    LIVE_CONFIG[
        "USA_EARLY_BEAR"
    ] = early_bear_reversal

    LIVE_CONFIG[
        "USA_REQUIRED_COUNT"
    ] = required_count

    # =========================================================
    # 35. Quant 상태
    # =========================================================

    LIVE_CONFIG[
        "USA_QUANT_DIRECTION"
    ] = final_signal

    LIVE_CONFIG[
        "USA_QUANT_REASON"
    ] = final_reason

    # =========================================================
    # 36. 상세 로그
    # =========================================================

    if actual_switch:

        log_to_file(
            f"⚡ [USA ACTUAL SWITCH] "
            f"{switch_from} → {switch_to} "
            f"| BULL={bull_score} "
            f"| BEAR={bear_score} "
            f"| GAP={score_gap:+d} "
            f"| 1M={change_1m:+.3f}% "
            f"| 3M={change_3m:+.3f}% "
            f"| 5M={change_5m:+.3f}% "
            f"| PENDING_CONFIRM="
            f"{confirmed_pending_count}/"
            f"{required_count} "
            f"| REASON={final_reason}"
        )

    else:

        log_to_file(
            f"🎯 [USA QUANT FINAL] "
            f"{prev_signal} → {final_signal} "
            f"| ACTUAL_SWITCH=False "
            f"| BULL={bull_score} "
            f"| BEAR={bear_score} "
            f"| GAP={score_gap:+d} "
            f"| 1M={change_1m:+.3f}% "
            f"| 3M={change_3m:+.3f}% "
            f"| 5M={change_5m:+.3f}% "
            f"| EMA="
            f"{'↑' if bullish_ema else '↓' if bearish_ema else '-'} "
            f"| VWAP="
            f"{'↑' if bullish_vwap else '↓' if bearish_vwap else '-'} "
            f"| RSI={rsi:.1f} "
            f"| MACD="
            f"{'↑' if bullish_macd else '↓' if bearish_macd else '-'} "
            f"| BB="
            f"{'↑' if bullish_bb else '↓' if bearish_bb else '-'} "
            f"| ACC={acceleration:+.3f} "
            f"| PENDING={pending_signal} "
            f"| COUNT={pending_count} "
            f"| REQUIRED={required_count} "
            f"| {final_reason}"
        )

    # =========================================================
    # 37. 최종 반환
    # =========================================================

    return {

        "MARKET_STATE":
            "USA_SCALPER",

        "USA_TREND_DIRECTION":
            final_signal,

        # -----------------------------------------------------
        # 점수
        # -----------------------------------------------------

        "BULL_SCORE":
            bull_score,

        "BEAR_SCORE":
            bear_score,

        "SCORE_GAP":
            score_gap,

        "USA_BULL_SCORE":
            bull_score,

        "USA_BEAR_SCORE":
            bear_score,

        # -----------------------------------------------------
        # 확인
        # -----------------------------------------------------

        "USA_BULL_CONFIRM":
            bull_confirm,

        "USA_BEAR_CONFIRM":
            bear_confirm,

        "USA_DIRECTION_CONFLICT":
            direction_conflict,

        # -----------------------------------------------------
        # Pending
        # -----------------------------------------------------

        "USA_PENDING_SIGNAL":
            pending_signal,

        "USA_PENDING_COUNT":
            pending_count,

        "USA_REQUIRED_COUNT":
            required_count,

        # -----------------------------------------------------
        # ★ 실제 스위칭
        # -----------------------------------------------------

        "USA_ACTUAL_SWITCH":
            actual_switch,

        "USA_SWITCH_FROM":
            switch_from,

        "USA_SWITCH_TO":
            switch_to,

        # -----------------------------------------------------
        # ★ 기존 호환
        # -----------------------------------------------------

        "USA_SWITCH_EVENT":
            actual_switch,

        # -----------------------------------------------------
        # 모멘텀
        # -----------------------------------------------------

        "USA_1M_CHANGE":
            change_1m,

        "USA_3M_CHANGE":
            change_3m,

        "USA_5M_CHANGE":
            change_5m,

        # -----------------------------------------------------
        # 기술지표
        # -----------------------------------------------------

        "USA_VWAP":
            vwap,

        "USA_EMA5":
            ema5,

        "USA_EMA20":
            ema20,

        "USA_RSI":
            rsi,

        "USA_MACD":
            macd,

        "USA_MACD_SIGNAL":
            macd_signal,

        "USA_MACD_HIST":
            macd_hist,

        "USA_BB_MID":
            bb_mid,

        "USA_ACCELERATION":
            acceleration,

        # -----------------------------------------------------
        # Candle
        # -----------------------------------------------------

        "USA_CANDLE_BULL":
            candle_bull,

        "USA_CANDLE_BEAR":
            candle_bear,

        # -----------------------------------------------------
        # 반전
        # -----------------------------------------------------

        "USA_STRONG_BULL":
            strong_bull_reversal,

        "USA_STRONG_BEAR":
            strong_bear_reversal,

        "USA_NORMAL_BULL":
            normal_bull_reversal,

        "USA_NORMAL_BEAR":
            normal_bear_reversal,

        "USA_EARLY_BULL":
            early_bull_reversal,

        "USA_EARLY_BEAR":
            early_bear_reversal,

        # -----------------------------------------------------
        # Quant
        # -----------------------------------------------------

        "USA_QUANT_DIRECTION":
            final_signal,

        "USA_QUANT_REASON":
            final_reason,

        "REASON":
            final_reason
    }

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



def data_thread():
    """
    =========================================================
    [FINAL DATA THREAD]
    KOR / USA 완전 분리
    Quant 1차 판단 → 스위칭 후보 발생 시 Gemini 최종 승인
    =========================================================

    핵심 구조
    ---------------------------------------------------------
    1. Quant가 항상 1차 방향 판단
    2. 현재 방향과 Quant 방향이 같으면 그대로 유지
    3. Quant가 현재 방향과 반대 방향을 만들면 "스위칭 후보"
    4. 스위칭 후보가 발생한 순간 Gemini에게 즉시 확인
    5. Gemini가 같은 방향 + CONF >= 0.70 이면 AI_CONFIRM
    6. AI_CONFIRM일 때만 최종 스위칭
    7. AI_CONFIRM이 아니면 기존 방향 유지
    8. AI는 10분마다 호출하지 않음
    9. Quant 스위칭 후보가 발생할 때만 Gemini 호출
    10. 실제 스위칭과 Telegram도 최종 승인 시에만 실행
    11. GEMINI_TEST_MODE=True이면 WAIT/장외에서도 Gemini 테스트 가능
    12. KOR / USA 상태 완전 분리
    13. kor_quant_engine / usa_quant_engine은 수정하지 않음
    =========================================================
    """

    global CURRENT_MODE
    global CURRENT_LEV
    global CURRENT_INV

    log_to_file(
        "🤖 [DATA_THREAD] "
        "KOR / USA 완전분리 "
        "Quant → Gemini 최종승인 "
        "엔진 시작"
    )

    # =========================================================
    # 초기 상태
    # =========================================================

    last_sheet_sync_time = 0

    startup_position_synced = {
        "KOR": False,
        "USA": False
    }

    opening_guard_logged = {
        "KOR": False,
        "USA": False
    }

    # =========================================================
    # Gemini 호출 기록
    # =========================================================

    last_ai_call_time = {
        "KOR": 0,
        "USA": 0
    }

    # 같은 스위칭 후보 중복 호출 방지
    last_ai_candidate = {
        "KOR": None,
        "USA": None
    }

    # AI 결과 최대 유효시간
    AI_RESULT_MAX_AGE_SECONDS = 180

    # =========================================================
    # 테스트 시장
    # =========================================================

    TEST_MARKET = str(
        LIVE_CONFIG.get(
            "GEMINI_TEST_MODE_MARKET",
            "KOR"
        )
    ).upper().strip()

    if TEST_MARKET not in (
        "KOR",
        "USA"
    ):
        TEST_MARKET = "KOR"

    # =========================================================
    # 마지막 정상 모드
    # =========================================================

    last_mode = None

    # =========================================================
    # 메인 루프
    # =========================================================

    while True:

        try:

            now_ts = time.time()

            # =====================================================
            # 1. Google Sheet 동기화
            # =====================================================

            if (
                now_ts - last_sheet_sync_time
                >= 10
            ):

                try:

                    sync_sheet_settings()

                    update_hybrid_market_mode()

                    last_sheet_sync_time = now_ts

                except Exception as sheet_e:

                    log_to_file(
                        "⚠️ [DATA_THREAD] "
                        "Google Sheet 동기화 실패 "
                        f"→ 매매 계속: {sheet_e}"
                    )

            # =====================================================
            # ★ 2. GEMINI_TEST_MODE 확인
            #
            # 중요:
            # Sheet에서 변경한 값을 우선 사용
            # =====================================================

            raw_test_mode = LIVE_CONFIG.get(
                "GEMINI_TEST_MODE",
                globals().get(
                    "GEMINI_TEST_MODE",
                    False
                )
            )

            if isinstance(
                raw_test_mode,
                str
            ):

                gemini_test_mode = (
                    raw_test_mode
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

                gemini_test_mode = bool(
                    raw_test_mode
                )

            # =====================================================
            # 3. 현재 모드
            # =====================================================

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

            # =====================================================
            # ★ 4. GEMINI TEST MODE
            #
            # WAIT 상태에서도 Gemini 테스트 가능
            # =====================================================

            if (
                mode == "WAIT"
                and gemini_test_mode
            ):

                mode = str(
                    LIVE_CONFIG.get(
                        "GEMINI_TEST_MODE_MARKET",
                        TEST_MARKET
                    )
                ).upper().strip()

                if mode not in (
                    "KOR",
                    "USA"
                ):

                    mode = TEST_MARKET

                log_to_file(
                    f"🧪 [GEMINI_TEST_MODE] "
                    f"WAIT 무시 "
                    f"→ TEST_MARKET={mode} "
                    f"| Gemini 테스트 계속"
                )

            # =====================================================
            # 5. WAIT
            # =====================================================

            if mode == "WAIT":

                time.sleep(60)

                continue

            CURRENT_MODE = mode

            # =====================================================
            # 6. 모드 전환
            # =====================================================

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

                last_ai_candidate[
                    mode
                ] = None

            last_mode = mode

            # =====================================================
            # 7. 엔진 상태
            # =====================================================

            with STATE_LOCK:

                is_running = (
                    IS_ENGINE_RUNNING
                )

                is_shutdown = (
                    TRADING_SHUTDOWN_TODAY
                )

            if (
                not is_running
                or is_shutdown
            ):

                time.sleep(10)

                continue

            # =====================================================
            # 8. 테스트 상태 로그
            # =====================================================

            log_to_file(
                f"🧪 [GEMINI_TEST_CHECK] "
                f"ENABLED={GEMINI_ENABLED} "
                f"TEST_MODE={gemini_test_mode} "
                f"RAW={raw_test_mode} "
                f"OBSERVATION="
                f"{LIVE_CONFIG.get('OBSERVATION_MODE', True)}"
            )

            # =====================================================
            # 9. 휴장일 확인
            # =====================================================

            try:

                is_open, reason = (
                    is_trading_day(
                        mode=mode
                    )
                )

                if (
                    not is_open
                    and gemini_test_mode
                ):

                    log_to_file(
                        f"🧪 [{mode}] 장 휴장 "
                        f"| {reason} "
                        f"| GEMINI_TEST_MODE=True "
                        f"→ 테스트 계속"
                    )

                elif not is_open:

                    log_to_file(
                        f"🛑 [{mode}] 장 휴장 "
                        f"| {reason}"
                    )

                    time.sleep(60)

                    continue

            except Exception as market_e:

                log_to_file(
                    f"⚠️ [{mode}] "
                    f"장시간 확인 실패 "
                    f"→ 계속 진행: {market_e}"
                )

            # =====================================================
            # 10. 장전 / 장중 확인
            # =====================================================

            try:

                check_pre_market_time()

            except Exception:

                pass

            try:

                market_time_open = (
                    check_market_time()
                )

                if not market_time_open:

                    if gemini_test_mode:

                        log_to_file(
                            f"🧪 [{mode}] "
                            f"현재 장외시간 "
                            f"→ GEMINI_TEST_MODE=True "
                            f"시장 분석 계속"
                        )

                    else:

                        time.sleep(10)

                        continue

            except Exception as market_time_e:

                log_to_file(
                    f"⚠️ [MARKET_TIME] "
                    f"확인 실패: {market_time_e}"
                )

            # =====================================================
            # 11. 장초반 가드
            # =====================================================

            try:

                opening_guard = (
                    is_market_opening_guard(
                        mode
                    )
                )

            except Exception as opening_e:

                log_to_file(
                    f"⚠️ [{mode}] "
                    f"OPENING_GUARD 확인 실패: "
                    f"{opening_e}"
                )

                opening_guard = False

            if not opening_guard:

                opening_guard_logged[
                    mode
                ] = False

            # =====================================================
            # 12. 종목 결정
            # =====================================================

            if mode == "KOR":

                analysis_ticker = KOR_LEV

                target_lev = KOR_LEV
                target_inv = KOR_INV

            else:

                analysis_ticker = USA_LEV

                target_lev = USA_LEV
                target_inv = USA_INV

            CURRENT_LEV = target_lev
            CURRENT_INV = target_inv

            # =====================================================
            # 13. 실제 계좌 시작 상태 동기화
            # =====================================================

            if not startup_position_synced[mode]:

                try:

                    log_to_file(
                        f"🔄 [STARTUP_SYNC] "
                        f"{mode} 실제 계좌 확인"
                    )

                    _, _, holdings = (
                        account_balance(
                            mode=mode,
                            force=True
                        )
                    )

                    if not isinstance(
                        holdings,
                        dict
                    ):

                        holdings = {}

                    normalized_holdings = {
                        str(k).strip().upper(): v
                        for k, v in holdings.items()
                    }

                    lev_info = (
                        normalized_holdings.get(
                            str(target_lev)
                            .strip()
                            .upper(),
                            {}
                        )
                    )

                    inv_info = (
                        normalized_holdings.get(
                            str(target_inv)
                            .strip()
                            .upper(),
                            {}
                        )
                    )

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

                    if (
                        lev_qty > 0
                        and inv_qty <= 0
                    ):

                        startup_direction = (
                            "BULLISH"
                        )

                    elif (
                        inv_qty > 0
                        and lev_qty <= 0
                    ):

                        startup_direction = (
                            "BEARISH"
                        )

                    elif (
                        lev_qty <= 0
                        and inv_qty <= 0
                    ):

                        startup_direction = (
                            "NEUTRAL"
                        )

                    else:

                        startup_direction = (
                            "NEUTRAL"
                        )

                        log_to_file(
                            f"⚠️ [STARTUP_SYNC] "
                            f"{mode} LEV/INV 동시 보유 "
                            f"→ 자동 스위칭 금지"
                        )

                    # =================================================
                    # 상태 초기화
                    # =================================================

                    with STATE_LOCK:

                        prefix = (
                            "KOR"
                            if mode == "KOR"
                            else "USA"
                        )

                        LIVE_CONFIG[
                            f"{prefix}_TREND_DIRECTION"
                        ] = startup_direction

                        LIVE_CONFIG[
                            f"{prefix}_CURRENT_POSITION"
                        ] = startup_direction

                        LIVE_CONFIG[
                            f"{prefix}_LAST_CONFIRMED_SIGNAL"
                        ] = startup_direction

                        LIVE_CONFIG[
                            f"{prefix}_PENDING_SIGNAL"
                        ] = None

                        LIVE_CONFIG[
                            f"{prefix}_PENDING_COUNT"
                        ] = 0

                        LIVE_CONFIG[
                            f"{prefix}_AI_TREND_DIRECTION"
                        ] = "NEUTRAL"

                        LIVE_CONFIG[
                            f"{prefix}_AI_CONFIDENCE"
                        ] = 0.0

                        LIVE_CONFIG[
                            f"{prefix}_AI_MARKET_STATE"
                        ] = "UNKNOWN"

                        LIVE_CONFIG[
                            f"{prefix}_AI_CONFIRM"
                        ] = False

                        LIVE_CONFIG[
                            f"{prefix}_AI_STATUS"
                        ] = "NO_AI"

                        LIVE_CONFIG[
                            f"{prefix}_AI_TIMESTAMP"
                        ] = 0

                        LIVE_CONFIG[
                            f"{prefix}_AI_AGE_SECONDS"
                        ] = 999999

                        LIVE_CONFIG[
                            f"{prefix}_AI_STALE"
                        ] = True

                    startup_position_synced[
                        mode
                    ] = True

                    log_to_file(
                        f"✅ [STARTUP_SYNC] "
                        f"{mode} 완료 "
                        f"| LEV={lev_qty} "
                        f"| INV={inv_qty} "
                        f"| DIRECTION="
                        f"{startup_direction}"
                    )

                except Exception as startup_e:

                    log_to_file(
                        f"⚠️ [STARTUP_SYNC] "
                        f"{mode} 실패 "
                        f"→ 매매 보류: "
                        f"{startup_e}"
                    )

                    time.sleep(5)

                    continue

            # =====================================================
            # 14. 시장 데이터
            # =====================================================

            log_to_file(
                f"📡 [MARKET_DATA] "
                f"MODE={mode} "
                f"| TICKER={analysis_ticker}"
            )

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
                or len(df_market) < 3
            ):

                log_to_file(
                    f"⚠️ [{mode}] "
                    f"시장 데이터 부족 "
                    f"| BARS="
                    f"{0 if df_market is None else len(df_market)}"
                )

                time.sleep(5)

                continue

            # =====================================================
            # 15. 이전 확정 방향
            # =====================================================

            prefix = (
                "KOR"
                if mode == "KOR"
                else "USA"
            )

            prev_signal = str(
                LIVE_CONFIG.get(
                    f"{prefix}_TREND_DIRECTION",
                    "NEUTRAL"
                )
            ).upper().strip()

            if prev_signal not in (
                "BULLISH",
                "BEARISH",
                "NEUTRAL"
            ):

                prev_signal = "NEUTRAL"

            # =====================================================
            # 16. Quant 엔진
            #
            # ★ 수정하지 않음
            # =====================================================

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
                    f"Quant 엔진 오류 "
                    f"→ 기존 방향 유지 "
                    f"| {quant_e}\n"
                    f"{traceback.format_exc()}"
                )

                quant_result = {}

            if not isinstance(
                quant_result,
                dict
            ):

                quant_result = {}

            # =====================================================
            # 17. Quant 방향
            # =====================================================

            new_signal = str(
                quant_result.get(
                    f"{prefix}_TREND_DIRECTION",
                    quant_result.get(
                        "TREND_DIRECTION",
                        prev_signal
                    )
                )
            ).upper().strip()

            if new_signal not in (
                "BULLISH",
                "BEARISH",
                "NEUTRAL"
            ):

                new_signal = prev_signal

            reason = str(
                quant_result.get(
                    "REASON",
                    "사유 없음"
                )
            )

            # =====================================================
            # 18. Quant 점수
            # =====================================================

            try:

                bull_score = float(
                    quant_result.get(
                        "BULL_SCORE",
                        0
                    )
                    or 0
                )

            except Exception:

                bull_score = 0.0

            try:

                bear_score = float(
                    quant_result.get(
                        "BEAR_SCORE",
                        0
                    )
                    or 0
                )

            except Exception:

                bear_score = 0.0

            # =====================================================
            # 19. Quant 강도
            # =====================================================

            quant_strong_bear = (
                bear_score >= 8
                and bear_score >= bull_score + 3
            )

            quant_strong_bull = (
                bull_score >= 8
                and bull_score >= bear_score + 3
            )

            # =====================================================
            # 20. Quant 상태 저장
            # =====================================================

            with STATE_LOCK:

                LIVE_CONFIG[
                    f"{prefix}_QUANT_DIRECTION"
                ] = new_signal

                LIVE_CONFIG[
                    f"{prefix}_QUANT_REASON"
                ] = reason

                LIVE_CONFIG[
                    f"{prefix}_BULL_SCORE"
                ] = bull_score

                LIVE_CONFIG[
                    f"{prefix}_BEAR_SCORE"
                ] = bear_score

            # =====================================================
            # ★ 21. 스위칭 후보
            # =====================================================

            switch_candidate = (

                (
                    prev_signal == "BULLISH"
                    and new_signal == "BEARISH"
                )

                or

                (
                    prev_signal == "BEARISH"
                    and new_signal == "BULLISH"
                )

            )

            # =====================================================
            # NEUTRAL → 방향 진입도 Gemini 승인 필요
            # =====================================================

            if (
                prev_signal == "NEUTRAL"
                and new_signal in (
                    "BULLISH",
                    "BEARISH"
                )
            ):

                switch_candidate = True

            # =====================================================
            # ★ 22. AI 기존 결과 읽기
            # =====================================================

            ai_direction = str(
                LIVE_CONFIG.get(
                    f"{prefix}_AI_TREND_DIRECTION",
                    "NEUTRAL"
                )
            ).upper().strip()

            if ai_direction not in (
                "BULLISH",
                "BEARISH",
                "NEUTRAL"
            ):

                ai_direction = "NEUTRAL"

            try:

                ai_confidence = float(
                    LIVE_CONFIG.get(
                        f"{prefix}_AI_CONFIDENCE",
                        0.0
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

            ai_market_state = str(
                LIVE_CONFIG.get(
                    f"{prefix}_AI_MARKET_STATE",
                    "UNKNOWN"
                )
            )

            # =====================================================
            # ★ 23. Gemini 호출
            #
            # Quant 스위칭 후보 발생 순간에만 호출
            #
            # ★★★ 중요 ★★★
            #
            # 반드시 switch_event / from / to / reason을
            # Gemini 함수에 전달한다.
            # =====================================================

            ai_called_this_cycle = False

            if (
                switch_candidate
                and GEMINI_ENABLED
            ):

                candidate_key = (
                    f"{prev_signal}->{new_signal}"
                )

                duplicate_candidate = (
                    last_ai_candidate.get(mode)
                    == candidate_key
                )

                if not duplicate_candidate:

                    log_to_file(
                        f"🚨 [{mode} SWITCH_CANDIDATE] "
                        f"{prev_signal} → {new_signal} "
                        f"| BULL={bull_score:.0f} "
                        f"| BEAR={bear_score:.0f} "
                        f"→ Gemini 최종 승인 요청"
                    )

                    # 후보 기록
                    last_ai_candidate[
                        mode
                    ] = candidate_key

                    last_ai_call_time[
                        mode
                    ] = now_ts

                    try:

                        # =================================================
                        # ★ 핵심 수정
                        #
                        # Gemini에게 실제 스위칭 정보를 전달
                        # =================================================

                        ai_success = (
                            run_mode_ai_analysis(
                                df=df_market,
                                mode=mode,
                                quant_result=quant_result,
                                switch_event=True,
                                switch_from=prev_signal,
                                switch_to=new_signal,
                                switch_reason=reason
                            )
                        )

                        ai_called_this_cycle = True

                        if ai_success:

                            with STATE_LOCK:

                                LIVE_CONFIG[
                                    f"{prefix}_AI_TIMESTAMP"
                                ] = time.time()

                                LIVE_CONFIG[
                                    f"{prefix}_AI_STALE"
                                ] = False

                            log_to_file(
                                f"🧠 [{mode} AI] "
                                f"스위칭 후보 Gemini 검증 완료 "
                                f"| {prev_signal} → {new_signal}"
                            )

                        else:

                            log_to_file(
                                f"⚠️ [{mode} AI] "
                                f"Gemini 응답 실패 "
                                f"→ 스위칭 승인 안 함"
                            )

                    except TypeError:

                        # -------------------------------------------------
                        # 구버전 run_mode_ai_analysis 호환
                        #
                        # 단, 이 경우 switch 정보를 전달하지 못하므로
                        # 최종 스위칭 승인에는 사용하지 않는다.
                        # -------------------------------------------------

                        log_to_file(
                            f"❌ [{mode} AI] "
                            f"run_mode_ai_analysis가 "
                            f"switch_event 인자를 지원하지 않음 "
                            f"→ 스위칭 승인 안 함"
                        )

                    except Exception as ai_e:

                        log_to_file(
                            f"❌ [{mode} AI] "
                            f"호출 오류 "
                            f"→ 스위칭 승인 안 함 "
                            f"| {ai_e}\n"
                            f"{traceback.format_exc()}"
                        )

            # =====================================================
            # ★ 24. AI 결과 다시 읽기
            # =====================================================

            ai_direction = str(
                LIVE_CONFIG.get(
                    f"{prefix}_AI_TREND_DIRECTION",
                    "NEUTRAL"
                )
            ).upper().strip()

            if ai_direction not in (
                "BULLISH",
                "BEARISH",
                "NEUTRAL"
            ):

                ai_direction = "NEUTRAL"

            try:

                ai_confidence = float(
                    LIVE_CONFIG.get(
                        f"{prefix}_AI_CONFIDENCE",
                        0.0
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

            ai_market_state = str(
                LIVE_CONFIG.get(
                    f"{prefix}_AI_MARKET_STATE",
                    "UNKNOWN"
                )
            )

            # =====================================================
            # 25. AI 결과 나이
            # =====================================================

            try:

                ai_timestamp = float(
                    LIVE_CONFIG.get(
                        f"{prefix}_AI_TIMESTAMP",
                        0
                    )
                    or 0
                )

            except Exception:

                ai_timestamp = 0

            if ai_timestamp > 0:

                ai_age_seconds = max(
                    0,
                    time.time() - ai_timestamp
                )

            else:

                ai_age_seconds = 999999

            ai_stale = (
                ai_age_seconds
                > AI_RESULT_MAX_AGE_SECONDS
            )

            with STATE_LOCK:

                LIVE_CONFIG[
                    f"{prefix}_AI_AGE_SECONDS"
                ] = ai_age_seconds

                LIVE_CONFIG[
                    f"{prefix}_AI_STALE"
                ] = ai_stale

            # =====================================================
            # ★ 26. AI_CONFIRM
            #
            # 실제 최종 스위칭 승인 조건
            #
            # 1. switch_candidate
            # 2. AI 결과 존재
            # 3. AI 결과가 최신
            # 4. AI 방향 = Quant 방향
            # 5. BULLISH / BEARISH
            # 6. confidence >= 0.70
            # =====================================================

            ai_confirm = (

                switch_candidate

                and ai_called_this_cycle

                and not ai_stale

                and ai_direction == new_signal

                and ai_direction in (
                    "BULLISH",
                    "BEARISH"
                )

                and ai_confidence >= 0.70

            )

            # =====================================================
            # 27. AI 상태
            # =====================================================

            if not GEMINI_ENABLED:

                ai_status = "NO_AI"

            elif not switch_candidate:

                ai_status = "AI_NOT_REQUIRED"

            elif not ai_called_this_cycle:

                ai_status = "AI_NOT_CALLED"

            elif ai_stale:

                ai_status = "AI_STALE"

            elif ai_direction == "NEUTRAL":

                ai_status = "AI_NEUTRAL"

            elif (
                ai_direction == new_signal
                and ai_confidence >= 0.70
            ):

                ai_status = "AI_CONFIRM"

            elif (
                ai_direction != new_signal
                and ai_confidence >= 0.70
            ):

                ai_status = "AI_CONFLICT"

            else:

                ai_status = "AI_WEAK"

            # =====================================================
            # 28. AI_CONFIRM 상태 저장
            # =====================================================

            with STATE_LOCK:

                LIVE_CONFIG[
                    f"{prefix}_AI_CONFIRM"
                ] = ai_confirm

                LIVE_CONFIG[
                    f"{prefix}_AI_STATUS"
                ] = ai_status

                LIVE_CONFIG[
                    f"{prefix}_AI_CONFLICT"
                ] = (
                    ai_status
                    == "AI_CONFLICT"
                )

                LIVE_CONFIG[
                    f"{prefix}_AI_STRONG_CONFLICT"
                ] = (
                    ai_status
                    == "AI_CONFLICT"
                )

            # =====================================================
            # ★ 29. 최종 방향
            # =====================================================

            final_signal = prev_signal

            # -----------------------------------------------------
            # Quant가 기존 방향과 같은 경우
            # -----------------------------------------------------

            if not switch_candidate:

                if new_signal == prev_signal:

                    final_signal = prev_signal

                elif new_signal == "NEUTRAL":

                    final_signal = prev_signal

            # -----------------------------------------------------
            # ★ Quant 스위칭 후보 + Gemini 최종 승인
            # -----------------------------------------------------

            elif ai_confirm:

                final_signal = new_signal

                log_to_file(
                    f"✅ [{mode} AI_FINAL_APPROVAL] "
                    f"{prev_signal} → {final_signal} "
                    f"| QUANT={new_signal} "
                    f"| AI={ai_direction} "
                    f"| CONF={ai_confidence:.2f} "
                    f"| AGE={ai_age_seconds:.0f}s "
                    f"| Gemini 최종 승인"
                )

            # -----------------------------------------------------
            # Quant 반대지만 Gemini 승인 실패
            # -----------------------------------------------------

            else:

                final_signal = prev_signal

                log_to_file(
                    f"🛑 [{mode} SWITCH_REJECTED] "
                    f"{prev_signal} 유지 "
                    f"| QUANT={new_signal} "
                    f"| AI={ai_direction} "
                    f"| CONF={ai_confidence:.2f} "
                    f"| STATUS={ai_status} "
                    f"| Gemini 최종 승인 없음"
                )

            # =====================================================
            # ★ 30. 종합 분석 로그
            # =====================================================

            log_to_file(
                f"🔍 [{mode} ANALYSIS] "
                f"CURRENT={prev_signal} "
                f"| QUANT={new_signal} "
                f"| FINAL={final_signal} "
                f"| CANDIDATE={switch_candidate} "
                f"| AI_CALLED={ai_called_this_cycle} "
                f"| BULL={bull_score:.0f} "
                f"| BEAR={bear_score:.0f} "
                f"| AI={ai_direction} "
                f"| AI_CONF={ai_confidence:.2f} "
                f"| AI_CONFIRM={ai_confirm} "
                f"| AI_STATUS={ai_status} "
                f"| AI_AGE={ai_age_seconds:.0f}s "
                f"| STATE={ai_market_state} "
                f"| BARS={len(df_market)} "
                f"| TEST={gemini_test_mode} "
                f"| {reason}"
            )

            # =====================================================
            # 31. 장초반 보호
            # =====================================================

            if opening_guard:

                log_to_all(
                    COL_SUMM,
                    f"☕ [OPENING_GUARD] "
                    f"{mode} "
                    f"| QUANT={new_signal} "
                    f"| FINAL={final_signal} "
                    f"| AI={ai_direction} "
                    f"| CONF={ai_confidence:.2f} "
                    f"| 주문 차단"
                )

                if not opening_guard_logged.get(
                    mode,
                    False
                ):

                    log_to_all(
                        COL_DECI,
                        f"☕ [OPENING_GUARD] "
                        f"{mode} 장초반 보호 "
                        f"| 분석 계속 "
                        f"| 실제 주문 차단"
                    )

                    opening_guard_logged[
                        mode
                    ] = True

                time.sleep(10)

                continue

            # =====================================================
            # ★ 32. 최종 스위칭
            #
            # 여기서만 실제 매매 + Telegram
            #
            # 반드시:
            #
            # final_signal != prev_signal
            # AND
            # ai_confirm == True
            # =====================================================

            if (
                final_signal != prev_signal
                and ai_confirm
            ):

                log_to_all(
                    COL_SUMM,
                    f"🚨 [{mode} FINAL_SWITCH] "
                    f"{prev_signal} → "
                    f"{final_signal} "
                    f"| QUANT={new_signal} "
                    f"| BULL={bull_score:.0f} "
                    f"| BEAR={bear_score:.0f} "
                    f"| AI={ai_direction} "
                    f"| CONF={ai_confidence:.2f} "
                    f"| AI_CONFIRM=True "
                    f"| Gemini 최종 승인 "
                    f"| {reason}"
                )

                # =================================================
                # Telegram
                # =================================================

                send_telegram_message(
                    f"🚨 [{mode} FINAL SWITCH]\n"
                    f"{prev_signal} → {final_signal}\n"
                    f"QUANT={new_signal}\n"
                    f"BULL={bull_score:.0f}\n"
                    f"BEAR={bear_score:.0f}\n"
                    f"AI={ai_direction}\n"
                    f"AI CONF={ai_confidence:.2f}\n"
                    f"AI_CONFIRM=True\n"
                    f"AI STATUS={ai_status}\n"
                    f"Gemini 최종 승인\n"
                    f"{reason}"
                )

                # =================================================
                # 실제 주문
                # =================================================

                try:

                    execute_decision(
                        final_signal
                    )

                    log_to_file(
                        f"✅ [{mode} FINAL_SWITCH] "
                        f"실제 주문 실행 완료 "
                        f"| {prev_signal} → "
                        f"{final_signal}"
                    )

                except Exception as decision_e:

                    log_to_all(
                        COL_DECI,
                        f"⚠️ [{mode}] "
                        f"execute_decision 실패: "
                        f"{decision_e}"
                    )

                # =================================================
                # 확정 상태 저장
                # =================================================

                with STATE_LOCK:

                    LIVE_CONFIG[
                        f"{prefix}_TREND_DIRECTION"
                    ] = final_signal

                    LIVE_CONFIG[
                        f"{prefix}_LAST_CONFIRMED_SIGNAL"
                    ] = final_signal

                    LIVE_CONFIG[
                        f"{prefix}_CURRENT_POSITION"
                    ] = final_signal

                    LIVE_CONFIG[
                        f"{prefix}_PENDING_SIGNAL"
                    ] = None

                    LIVE_CONFIG[
                        f"{prefix}_PENDING_COUNT"
                    ] = 0

                # =================================================
                # 다음 스위칭 후보 허용
                # =================================================

                last_ai_candidate[
                    mode
                ] = None

            # =====================================================
            # ★ 33. 스위칭 거부
            # =====================================================

            elif (
                switch_candidate
                and not ai_confirm
            ):

                log_to_all(
                    COL_SUMM,
                    f"🛑 [SWITCH_HOLD] "
                    f"{mode} "
                    f"| 기존={prev_signal} 유지 "
                    f"| Quant={new_signal} "
                    f"| AI={ai_direction} "
                    f"| CONF={ai_confidence:.2f} "
                    f"| AI_CONFIRM=False "
                    f"| 매매하지 않음"
                )

            # =====================================================
            # 34. 신호 유지
            # =====================================================

            else:

                if final_signal in (
                    "BULLISH",
                    "BEARISH"
                ):

                    log_to_all(
                        COL_SUMM,
                        f"➡️ [SIGNAL_HOLD] "
                        f"{mode} "
                        f"{final_signal} 유지 "
                        f"| QUANT={new_signal} "
                        f"| BULL={bull_score:.0f} "
                        f"| BEAR={bear_score:.0f} "
                        f"| AI={ai_direction} "
                        f"| CONF={ai_confidence:.2f} "
                        f"| AI_CONFIRM={ai_confirm}"
                    )

                else:

                    log_to_all(
                        COL_SUMM,
                        f"➡️ [SIGNAL_HOLD] "
                        f"{mode} NEUTRAL "
                        f"→ 매매 스킵"
                    )

            # =====================================================
            # 35. 10초 대기
            # =====================================================

            time.sleep(10)

        # =========================================================
        # 전체 예외 보호
        # =========================================================

        except Exception as e:

            log_to_file(
                f"❌ [DATA_THREAD] "
                f"메인 루프 예외: "
                f"{e}\n"
                f"{traceback.format_exc()}"
            )

            time.sleep(10)


# ==============================================================================

from zoneinfo import ZoneInfo  # <--- 이 구문이 반드시 필요합니다!
# ==============================================================================
# 7. 메인 진입점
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

    # datetime.date.today() 대신 datetime.now() 사용으로 에러 수정
    last_check_day_kr = datetime.now().day
    last_check_day_us = datetime.now(ny_tz).day

    while True:
        try:
            now_kr = datetime.now()
            now_ny = datetime.now(ny_tz)

            # 한국/미국 날짜 변경 체크
            if now_kr.day != last_check_day_kr:
                kr_reset_done_today = False
                last_check_day_kr = now_kr.day

            if now_ny.day != last_check_day_us:
                us_reset_done_today = False
                last_check_day_us = now_ny.day

            # 1. [한국장 리셋] 평일(월~금) 매일 08:30 KST
            if now_kr.weekday() < 5:  # 0(월)~4(금) 평일일 때만 작동
                if now_kr.hour == 8 and now_kr.minute == 30 and not kr_reset_done_today:
                    log_to_all(COL_SUMM, "🇰🇷 [SYSTEM] 한국장 개시 전 일일 변수 초기화를 진행합니다.")
                    reset_daily_variables()
                    sync_sheet_settings()
                    kr_reset_done_today = True

            # 2. [미국장 리셋] 뉴욕 현지 평일(월~금) 09:30 AM
            if now_ny.weekday() < 5:  # 뉴욕 현지 평일일 때만 작동
                if now_ny.hour == 9 and now_ny.minute == 30 and not us_reset_done_today:
                    log_to_all(COL_SUMM, f"🇺🇸 [SYSTEM] 미국 정규장 개장 시각(KST {now_kr.strftime('%H:%M')}) 맞춤 일일 변수 초기화를 진행합니다.")
                    reset_daily_variables()
                    sync_sheet_settings()
                    us_reset_done_today = True

        except Exception as e:
            log_to_file(f"❌ [MAIN LOOP ERROR] {e}")

        time.sleep(1)