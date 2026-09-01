# -*- coding: utf-8 -*-
# server.py - KOR / USA Unified Trading System with Full Telegram Bot, Emoji Logs & Google Sheets (SETTING/TRADING)
#
VERSION = "v30.0.0 - new thinking - 260901"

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
import datetime as dt_module
from datetime import datetime, time as dtime, timedelta, timezone

import zoneinfo  # Python 3.9+ 표준 라이브러리 (서머타임 자동 반영)

import gspread
from google.oauth2.service_account import Credentials

# 표준 출력 라인 버퍼링 설정
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

print("\n\n\n\n\n")
print(f"🚀 [SYSTEM] Starting WaveEngine Control System ({VERSION})...\n")


# ==============================================================================
# 1. 시스템 환경설정 및 전역 변수
# ==============================================================================
SYS_DIR = '/Users/wirex/src/trading'
CONFIG_PATH = os.path.join(SYS_DIR, 'config.json')
STATE_PATH = os.path.join(SYS_DIR, 'trading_state.json')
LOG_FILE = os.path.join(SYS_DIR, 'server.log')
SERVICE_ACCOUNT = os.path.join(SYS_DIR, 'service_account.json')
DB_PATH = os.path.join(SYS_DIR, 'trading_history.db')

FORCE_RUN_OUTSIDE_MARKET = True  # 테스트 시 True. 
# FORCE_RUN_OUTSIDE_MARKET = False  # 정상 운용 시 False.

OBSERVATION_MODE = True # 관망 모드
# OBSERVATION_MODE = False # 정상 모드

MANUAL_PROTECTED_TICKERS = set()  # 💡 수동 매수 보호 종목 집합 추가

# 매매 타겟 종목
KOR_LEV, KOR_INV = "069500", "114800"
USA_LEV, USA_INV = "SOXL", "SOXS"

CURRENT_MODE = "KOR"  # "KOR" | "USA" | "WAIT"
CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV

USA_PRICE_BUFFER = {USA_LEV: [], USA_INV: []}
MAX_BUFFER_LEN = 60

COL_DECI, COL_SUMM = 15, 16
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

BUY_DISABLED = False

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
CONFIG = load_config()
# ==============================================================================
def log_to_file(msg):
    """파일 및 콘솔 통합 로그 기록"""
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {msg}\n")
    print(f"[{threading.current_thread().name}] [{ts}] {msg}")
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
    global LAST_SHEET_LOAD_TIME, LIVE_CONFIG, FORCE_RUN_OUTSIDE_MARKET ,OBSERVATION_MODE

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
            val = abs(parse_num(row["HARD_STOP_PERCENT"], 0.15))
            if LIVE_CONFIG.get("HARD_STOP_PERCENT") != val:
                LIVE_CONFIG["HARD_STOP_PERCENT"] = val
                updated_keys.append(f"HardStop={val}%")

        # 2. RAPID_DROP_PERCENT (단기 급락 감지)
        if "RAPID_DROP_PERCENT" in row:
            val = abs(parse_num(row["RAPID_DROP_PERCENT"], 0.15))
            if LIVE_CONFIG.get("RAPID_DROP_PERCENT") != val:
                LIVE_CONFIG["RAPID_DROP_PERCENT"] = val
                updated_keys.append(f"RapidDrop={val}%")

        # 3. TAKE_PROFIT_PERCENT (목표가 익절 %)
        # if "TAKE_PROFIT_PERCENT" in row:
        #     val = abs(parse_num(row["TAKE_PROFIT_PERCENT"], 0.4))
        #     if LIVE_CONFIG.get("TAKE_PROFIT_PERCENT") != val:
        #         LIVE_CONFIG["TAKE_PROFIT_PERCENT"] = val
        #         updated_keys.append(f"TakeProfit={val}%")

        # 4. TRAILING_START_PERCENT & TRAILING_STOP_PERCENT (트레일링스탑)\
        # if "TRAILING_START_PERCENT" in row:
        #     val = abs(parse_num(row["TRAILING_START_PERCENT"], 0.25))
        #     if LIVE_CONFIG.get("TRAILING_START_PERCENT") != val:
        #         LIVE_CONFIG["TRAILING_START_PERCENT"] = val
        #         updated_keys.append(f"TrailingStart={val}%")
# 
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

        # 10. FORCE_RUN_OUTSIDE_MARKET (장외 실행 여부)
        # if "FORCE_RUN_OUTSIDE_MARKET" in row:
        #     val = parse_bool(row["FORCE_RUN_OUTSIDE_MARKET"], default=False)
        #     FORCE_RUN_OUTSIDE_MARKET = val
        #     if LIVE_CONFIG.get("FORCE_RUN_OUTSIDE_MARKET") != val:
        #         LIVE_CONFIG["FORCE_RUN_OUTSIDE_MARKET"] = val
        #         updated_keys.append(f"ForceRun={val}")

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
def log_to_sheet_col(col, trade_log_text):
    """복구됨: 구글 시트 'TRADING' 탭 비동기 로그 기록"""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    try:
        if isinstance(col, str) and col.strip().isalpha():
            c_idx = sum((ord(char.upper()) - ord('A') + 1) * (26 ** i) for i, char in enumerate(reversed(col.strip())))
        else:
            c_idx = int(col)
        c_idx = max(1, c_idx)
    except Exception:
        c_idx = 1

    def _worker(time_stamp, target_col_idx, log_msg):
        try:
            client = get_gspread_client()
            if not client:
                return
            
            sheet = client.open_by_key(CONFIG.get("SPREADSHEET_ID")).worksheet("TRADING")

            existing_row_2 = sheet.row_values(2) or []
            max_len = max(target_col_idx, len(existing_row_2), 16)
            new_row_data = [""] * max_len

            for idx, val in enumerate(existing_row_2):
                new_row_data[idx] = val

            new_row_data[0] = str(time_stamp)
            # new_row_data[1] = LIVE_CONFIG.get("MARKET_STATE", "SIMPLE")
            new_row_data[1] = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")

            new_row_data[2] = LIVE_CONFIG.get("CURRENT_RESOLVED_MARKET_TYPE", "SIDEWAYS")
            new_row_data[3] = LIVE_CONFIG.get("SIGNAL_CONFIRM_COUNT", 2)
            # new_row_data[5] = LIVE_CONFIG.get("SWITCH_UP_PERCENT", 0.3)
            # new_row_data[6] = LIVE_CONFIG.get("RAPID_RISE_PERCENT", 0.3)

            new_row_data[7] = LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.0)

            new_row_data[8] = LIVE_CONFIG.get("MIN_TREND_PERCENT", 1.0)
            new_row_data[9] = LIVE_CONFIG.get("MIN_TREND_PERCENT_USA", 2.0)
            new_row_data[10] = LIVE_CONFIG.get("MAX_DAILY_TRADES", 100)

            new_row_data[11] = LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 5)
            new_row_data[12] = LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 180)

            new_row_data[13] = LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5)
            new_row_data[14] = ""  # O열 초기화

            new_row_data[target_col_idx - 1] = str(log_msg)

            sheet.insert_row(new_row_data, 2, value_input_option='USER_ENTERED')
        except Exception as err:
            log_to_file(f"❌ [TRADING_SHEET] 'TRADING' 탭 저장 에러: {err}")

    threading.Thread(target=_worker, args=(now_str, c_idx, trade_log_text), daemon=True).start()
    return True
# ==============================================================================
def log_to_all(column, log_msgs):
    """텔레그램, 로컬파일, 구글시트 TRADING 탭 통합 출력"""
    combined_msg = "\n".join(str(m) for m in log_msgs if m) if isinstance(log_msgs, (list, tuple)) else str(log_msgs)
    if not combined_msg:
        return
    send_telegram_message(combined_msg)
    log_to_file(combined_msg)
    log_to_sheet_col(column, combined_msg)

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

def account_balance(mode=None, force=False):
    """
    국내(KOR) / 미국(USA) 잔고 조회.

    반환:
        KOR -> (total_eval, cash, holdings)
        USA -> (total_eval, cash, holdings)
        ALL / INTEGRATED -> (k_tot, k_cash, k_hold, u_tot, u_cash, u_hold)
    """
    global BALANCE_CACHE

    if not mode:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")

    mode = str(mode).upper().strip()

    # ---------------------------------------------------------
    # 국내 + 해외 통합 반환
    # ---------------------------------------------------------
    if mode in ("ALL", "INTEGRATED"):
        k_tot, k_cash, k_hold = account_balance(mode="KOR", force=force)
        u_tot, u_cash, u_hold = account_balance(mode="USA", force=force)
        return (k_tot, k_cash, k_hold, u_tot, u_cash, u_hold)

    if mode not in ("KOR", "USA"):
        log_to_file(f"⚠️ [BALANCE] 지원하지 않는 mode: {mode}")
        return 0.0, 0.0, {}

    # ---------------------------------------------------------
    # 캐시 확인 및 헬퍼 함수
    # ---------------------------------------------------------
    now = time.time()
    cache = BALANCE_CACHE.get(
        mode,
        {
            "timestamp": 0,
            "total_eval": 0.0,
            "cash": 0.0,
            "holdings": {},
        },
    )

    def _get_cached_tuple():
        return (
            cache.get("total_eval", 0.0),
            cache.get("cash", 0.0),
            cache.get("holdings", {}),
        )

    if not force and (now - cache.get("timestamp", 0) < 3):
        return _get_cached_tuple()

    # ---------------------------------------------------------
    # Access Token
    # ---------------------------------------------------------
    tok = get_access_token()
    if not tok:
        log_to_file(f"⚠️ [{mode}] 접근토큰을 확보하지 못했습니다.")
        return _get_cached_tuple()

    is_mock = "openapivts" in CONFIG.get("URL_BASE", "")

    try:
        # =====================================================
        # 해외주식 (USA)
        # =====================================================
        if mode == "USA":
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-balance"
            tr_id = "VTTS3012R" if is_mock else "TTTS3012R"
            headers = build_headers(tr_id)
            params = {
                "CANO": CONFIG["CANO"],
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "OVRS_EXCG_CD": "NASD",
                "TR_CRCY_CD": "USD",
                "CTX_AREA_FK200": "",
                "CTX_AREA_NK200": "",
            }

            response = kis_request("GET", url, headers=headers, params=params, timeout=10)
            res = response.json()

            if res.get("rt_cd") != "0":
                log_to_file(
                    f"⚠️ [USA] 잔고조회 실패: {res.get('msg_cd')} / {res.get('msg1')}")
                return _get_cached_tuple()

            # output2
            output2 = res.get("output2", {})
            if isinstance(output2, list):
                out2 = output2[0] if output2 else {}
            elif isinstance(output2, dict):
                out2 = output2
            else:
                out2 = {}

            total_eval = _safe_float(
                out2.get("frcr_evlu_amt_smtl")
                or out2.get("tot_evlu_amt")
                or out2.get("evlu_amt_smtl_amt")
            )

            cash = _safe_float(
                out2.get("frcr_dnca_amt_smtl")
                or out2.get("ovrs_dncl_amt")
            )

            # [보완] 달러 예수금이 0 이하이고 통합증거금 사용 시 원화 예수금 조회
            if cash <= 0 and LIVE_CONFIG.get("INTEGRATED_MARGIN", True):
                try:
                    # KOR 캐시를 직접 먼저 확인하여 무한 재귀 호출 방지
                    kor_cache = BALANCE_CACHE.get("KOR", {})
                    kor_cache_time = kor_cache.get("timestamp", 0)
                    kor_cash = kor_cache.get("cash", 0.0)

                    # KOR 캐시가 없거나 3초 이상 오래된 경우에만 KOR 잔고 재조회
                    if kor_cash <= 0 or (now - kor_cache_time >= 3):
                        _, kor_cash, _ = account_balance(mode="KOR", force=True)

                    # 환율 값 안전 파싱
                    raw_ex = LIVE_CONFIG.get("EXCHANGE_RATE", 1350.0)
                    if isinstance(raw_ex, bool) or not raw_ex:
                        exchange_rate = 1350.0
                    else:
                        try:
                            exchange_rate = float(raw_ex)
                            if exchange_rate <= 0:
                                exchange_rate = 1350.0
                        except (ValueError, TypeError):
                            exchange_rate = 1350.0

                    if kor_cash > 0 and exchange_rate > 0:
                        cash = round(kor_cash / exchange_rate, 2)
                        log_to_file(f"💡 [USA] 통합증거금 적용 완료: 원화예수금 {kor_cash:,.0f}원 -> ${cash:,.2f} (적용 환율: {exchange_rate})")
                    else:
                        log_to_file(f"⚠️ [USA] 통합증거금 환산 불가: kor_cash={kor_cash}, exchange_rate={exchange_rate}")

                except Exception as ex:
                    log_to_file(f"⚠️ [USA] 통합증거금 원화 환산 예외: {ex}")

            # output1 (보유종목)
            output1 = res.get("output1", [])
            if not isinstance(output1, list):
                output1 = []

            holdings = {}
            for item in output1:
                if not isinstance(item, dict):
                    continue

                qty = _safe_int(
                    item.get("ovrs_cblc_qty")
                    or item.get("ovrs_ccls_qty")
                    or item.get("hldg_qty")
                )

                if qty <= 0:
                    continue

                ticker = str(
                    item.get("ovrs_pdno")
                    or item.get("pdno")
                    or ""
                ).strip().upper()

                if not ticker:
                    continue

                avg_price = _safe_float(
                    item.get("pchs_avg_pric")
                    or item.get("pprc")
                )

                current_price = _safe_float(
                    item.get("now_pric2")
                    or item.get("ovrs_now_pric1")
                )

                holdings[ticker] = {
                    "ticker": ticker,
                    "qty": qty,
                    "avg_price": avg_price,
                    "current_price": current_price,
                }

            log_to_file(
                f"📊 [USA] 잔고 조회 완료: "
                f"total_eval=${total_eval:,.2f}, "
                f"cash=${cash:,.2f}, "
                f"holdings={list(holdings.keys())}"
            )

        # =====================================================
        # 국내주식 (KOR)
        # =====================================================
        else:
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

            response = kis_request("GET", url, headers=headers, params=params, timeout=10)
            res = response.json()

            if res.get("rt_cd") != "0":
                log_to_file(
                    f"⚠️ [KOR] 잔고조회 실패: {res.get('msg_cd')} / {res.get('msg1')}")
                return _get_cached_tuple()

            # output2
            output2 = res.get("output2", {})
            if isinstance(output2, list):
                out2 = output2[0] if output2 else {}
            elif isinstance(output2, dict):
                out2 = output2
            else:
                out2 = {}

            total_eval = _safe_float(out2.get("tot_evlu_amt"))

            # 예수금 총액(dnca_tot_amt) 또는 D+2 예수금/주식매수가능금액
            cash = _safe_float(
                out2.get("dnca_tot_amt")
                or out2.get("prvs_rcdl_exn_amt")
                or out2.get("nxdy_excc_amt")
            )

            # output1
            output1 = res.get("output1", [])
            if not isinstance(output1, list):
                output1 = []

            holdings = {}
            for item in output1:
                if not isinstance(item, dict):
                    continue

                qty = _safe_int(item.get("hldg_qty"))
                if qty <= 0:
                    continue

                ticker = str(item.get("pdno") or "").strip()
                if not ticker:
                    continue

                avg_price = _safe_float(item.get("pchs_avg_pric") or item.get("pprc"))
                current_price = _safe_float(item.get("prpr"))

                holdings[ticker] = {
                    "ticker": ticker,
                    "qty": qty,
                    "avg_price": avg_price,
                    "current_price": current_price,
                }

            log_to_file(
                f"📊 [KOR] 잔고 조회 완료: "
                f"total_eval={total_eval:,.0f}원, "
                f"cash={cash:,.0f}원, "
                f"holdings={list(holdings.keys())}"
            )

        # =====================================================
        # 캐시 저장
        # =====================================================
        BALANCE_CACHE[mode] = {
            "timestamp": time.time(),
            "total_eval": total_eval,
            "cash": cash,
            "holdings": holdings,
        }

        return total_eval, cash, holdings

    except Exception as e:
        log_to_file(f"❌ [{mode}] 계좌 잔고 조회 예외: {e}")
        return _get_cached_tuple()

# ==============================================================================
def fetch_current_price(ticker, mode="KOR"):
    headers = build_headers("FHKST01010100" if mode == "KOR" else "HHDFS00000300")
    if not headers:
        return 0.0

    ticker_clean = str(ticker).upper().strip()

    # ★ 방어 1: USA 모드인데 한국 종목코드(숫자)가 넘어온 경우 API 호출 차단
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
        res = kis_request(
            "GET",
            url,
            headers=headers,
            params=params,
            timeout=5
        ).json()
                
        if res.get("rt_cd") == "0":
            out = res.get("output", {})

            raw_val = out.get("stck_prpr") if mode == "KOR" else out.get("last")

            log_to_file(
                f"🔎 [USA_PRICE] ticker={ticker_clean} "
                f"EXCD={excd if mode == 'USA' else 'KOR'} "
                f"last={out.get('last')} "
                f"rt_cd={res.get('rt_cd')} "
                f"msg={res.get('msg1')}"
            )

            if raw_val is not None:
                clean_val = str(raw_val).replace(",", "").strip()
                if clean_val != "":
                    return float(clean_val)
                

    except Exception as e:
        log_to_all(
            COL_SUMM,
            f"❌ [PRICE] 현재가 조회 실패 ({ticker}): {e}")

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

def fetch_market_dataframe(ticker, mode="KOR"):
    global USA_PRICE_BUFFER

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
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice"
            res = kis_request(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=5
            ).json()

            if res.get("rt_cd") == "0" and res.get("output2"):
                df = pd.DataFrame(res["output2"])
                for col in ["stck_prpr", "cntg_vol"]:
                    if col in df.columns:
                        df[col] = pd.to_numeric(df[col], errors="coerce")
                return df.iloc[::-1].reset_index(drop=True)
        except Exception as e:
            log_to_file(f"⚠️ [KOR] 분봉 데이터 수집 에러 ({ticker}): {e}")
        return pd.DataFrame()
    # USA 
    elif mode == "USA":
        ticker = str(ticker).strip().upper()
        if not ticker or ticker.isdigit():
            return pd.DataFrame()

        price = fetch_current_price(ticker, mode="USA")
        if price <= 0:
            return pd.DataFrame()

        if ticker not in USA_PRICE_BUFFER:
            USA_PRICE_BUFFER[ticker] = []

        now = datetime.now()
        current_min_key = now.strftime("%Y%m%d%H%M")
        buf = USA_PRICE_BUFFER[ticker]

        if buf:
            last_min_key = buf[-1].get("minute_key", "")
            if last_min_key == current_min_key:
                # 같은 분 내: 종가 최신화
                buf[-1]["stck_prpr"] = price
            else:
                # 새로운 분 진입: 새 봉 추가
                buf.append(
                    {
                        "minute_key": current_min_key,
                        "stck_bsop_date": now.strftime("%Y%m%d"),
                        "stck_cntg_hour": now.strftime("%H%M00"),
                        "stck_prpr": price,
                    }
                )
                save_usa_buffer()  # 파일 저장
        else:
            # 최초 레코드
            buf.append(
                {
                    "minute_key": current_min_key,
                    "stck_bsop_date": now.strftime("%Y%m%d"),
                    "stck_cntg_hour": now.strftime("%H%M00"),
                    "stck_prpr": price,
                }
            )
            save_usa_buffer()

        # [중요] 최대 길이는 LIVE_CONFIG의 MAX_BUFFER_LEN(기본 60)으로 유지
        # 혹시 어디선가 2로 슬라이싱하고 있는지 확인하세요!
        max_len = LIVE_CONFIG.get("MAX_BUFFER_LEN", 60)
        if len(buf) > max_len:
            buf = buf[-max_len:]
            USA_PRICE_BUFFER[ticker] = buf

        df = pd.DataFrame(buf)

        # [중요] 더미 데이터 결합 조건: 오직 '순수 데이터가 1개일 때만' 더미 1개 추가!
        # 만약 len(df) >= 2 이면 더미를 붙이지 않고 그대로 반환해야 bars가 3, 4, 5...로 증가합니다.
        if len(df) == 1:
            dummy_row = df.iloc[0].copy()
            dummy_row["minute_key"] = "000000000000"
            dummy_row["stck_cntg_hour"] = "000000"
            df = pd.concat([pd.DataFrame([dummy_row]), df], ignore_index=True)

        return df    
    else :
        log_to_file(f"⚠️ no CASE error!!!!")

# ==============================================================================    

def get_buy_possible_qty(
    ticker,
    current_price,
    mode="KOR",
    reserve_cash=0
):
    """
    실제 주문 전 종목별 매수가능수량 조회.

    KOR:
        TTTC8908R
        nrcvb_buy_qty 사용
        → 미수 없는 매수가능수량

    USA:
        TTTS3007R
        통합증거금 여부에 따라
            - 일반계좌: max_ord_psbl_qty
            - 통합증거금: ovrs_max_ord_psbl_qty

    주의:
        account_balance()의 cash를 이용하여
        해외 매수가능수량을 직접 계산하지 않는다.
    """

    if current_price is None or current_price <= 0:
        return 0

    ticker = str(ticker).upper().strip()
    mode = str(mode).upper().strip()

    # ==========================================================
    # 국내
    # ==========================================================
    if mode == "KOR":

        tr_id = (
            "VTTC8908R"
            if "openapivts" in CONFIG.get("URL_BASE", "")
            else "TTTC8908R"
        )

        url = (
            f"{CONFIG['URL_BASE']}"
            "/uapi/domestic-stock/v1/trading/inquire-psbl-order"
        )

        params = {
            "CANO": CONFIG["CANO"],
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "PDNO": ticker,
            "ORD_UNPR": str(int(current_price)),
            "ORD_DVSN": "01",

            # 미수 없는 현금 매수 기준
            "CMA_EVLU_AMT_ICLD_YN": "N",
            "OVRS_ICLD_YN": "N",
        }

    # ==========================================================
    # 해외
    # ==========================================================
    elif mode == "USA":

        tr_id = (
            "VTTS3007R"
            if "openapivts" in CONFIG.get("URL_BASE", "")
            else "TTTS3007R"
        )

        url = (
            f"{CONFIG['URL_BASE']}"
            "/uapi/overseas-stock/v1/trading/inquire-psamount"
        )

        # SOXL / SOXS는 AMEX
        exchange = (
            "AMEX"
            if ticker in ("SOXL", "SOXS")
            else "NASD"
        )

        params = {
            "CANO": CONFIG["CANO"],
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "OVRS_EXCG_CD": exchange,
            "OVRS_ORD_UNPR": f"{current_price:.4f}",
            "ITEM_CD": ticker,
        }

    else:
        log_to_file(
            f"⚠️ [ORDER_QTY] 지원하지 않는 mode: {mode}"
        )
        return 0

    headers = build_headers(tr_id)

    if not headers:
        return 0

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
                f"⚠️ [ORDER_QTY] {ticker} "
                f"매수가능조회 실패: "
                f"{res.get('msg_cd')} / {res.get('msg1')}"
            )

            return 0

        out = res.get("output", {}) or {}

        # ======================================================
        # 국내
        # ======================================================
        if mode == "KOR":

            # 미수 없는 매수가능수량
            original_qty = int(
                float(
                    out.get("nrcvb_buy_qty")
                    or 0
                )
            )

            # reserve_cash는 '추가로 남겨둘 원화'
            # 이미 KIS가 계산한 가능수량에서 차감
            reserve_qty = (
                int(reserve_cash // current_price)
                if reserve_cash > 0
                else 0
            )

            final_qty = max(
                0,
                original_qty - reserve_qty
            )

            log_to_file(
                f"📊 [ORDER_QTY][KOR] {ticker} "
                f"nrcvb_buy_qty={original_qty}, "
                f"reserve_qty={reserve_qty}, "
                f"final={final_qty}"
            )

            return final_qty

        # ======================================================
        # 해외
        # ======================================================
        else:

            # --------------------------------------------------
            # 통합증거금 계좌:
            # 반드시 ovrs_max_ord_psbl_qty 사용
            # --------------------------------------------------
            if LIVE_CONFIG.get(
                "INTEGRATED_MARGIN",
                True
            ):

                original_qty = int(
                    float(
                        out.get("ovrs_max_ord_psbl_qty")
                        or 0
                    )
                )

                available_amt = float(
                    out.get("frcr_ord_psbl_amt1")
                    or 0
                )

                qty_field = "ovrs_max_ord_psbl_qty"
                amt_field = "frcr_ord_psbl_amt1"

            # --------------------------------------------------
            # 일반 해외주식 계좌
            # --------------------------------------------------
            else:

                original_qty = int(
                    float(
                        out.get("max_ord_psbl_qty")
                        or 0
                    )
                )

                available_amt = float(
                    out.get("ovrs_ord_psbl_amt")
                    or 0
                )

                qty_field = "max_ord_psbl_qty"
                amt_field = "ovrs_ord_psbl_amt"

            # --------------------------------------------------
            # 해외 reserve
            # --------------------------------------------------
            reserve_usd = float(
                LIVE_CONFIG.get(
                    "RESERVE_CASH_USD",
                    0
                ) or 0
            )

            reserve_qty = (
                int(reserve_usd // current_price)
                if reserve_usd > 0
                else 0
            )

            final_qty = max(
                0,
                original_qty - reserve_qty
            )

            log_to_file(
                f"🔎 [ORDER_QTY][USA] "
                f"{ticker} | "
                f"margin="
                f"{'INTEGRATED' if LIVE_CONFIG.get('INTEGRATED_MARGIN', True) else 'NORMAL'} | "
                f"{amt_field}={available_amt:,.2f} | "
                f"{qty_field}={original_qty} | "
                f"reserve_usd={reserve_usd:,.2f} | "
                f"reserve_qty={reserve_qty} | "
                f"final={final_qty}"
            )

            return final_qty

    except Exception as e:

        log_to_file(
            f"❌ [ORDER_QTY] 매수가능수량 계산 예외 "
            f"({ticker}): {e}"
        )

        return 0

# ==============================================================================

def execute_order(ticker, side, qty, order_price=None, is_manual=False):
    """국내/미국 매수/매도 통합 주문 실행 (주문 락으로 스레드 경쟁 방지 + 유량 초과 자동 재시도 적용)"""
    global TODAY_TRADE_COUNT, LAST_ORDER_TIMESTAMP
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_DICT  # 💡 쿨다운 딕셔너리 참조 반영
    global BALANCE_REFRESH_REQUESTED
    global BUY_DISABLED  # global 선언에 추가

    # 1. 수량 검증
    try:
        qty = int(qty)
    except (ValueError, TypeError):
        qty = 0

    if qty <= 0:
        log_to_file(f"⚠️ [EXECUTE] 수량 미달로 주문 취소: {ticker} ({qty}주)")
        return False

    # 2. 손절 진행 중 또는 종목별 쿨다운 중에는 신규 매수 차단 (수동 주문일 경우 우회)
    if side == "BUY" and not is_manual:
        if STOP_LOSS_IN_PROGRESS:
            log_to_file(f"🛑 [EXECUTE] 손절 진행 중 — 매수 차단: {ticker}")
            return False

        # 💡 [수정] 종목별 쿨다운 딕셔너리 체크
        if 'STOP_LOSS_COOLDOWN_DICT' in globals() and ticker in STOP_LOSS_COOLDOWN_DICT:
            if time.time() < STOP_LOSS_COOLDOWN_DICT[ticker]:
                remain = int(STOP_LOSS_COOLDOWN_DICT[ticker] - time.time())
                log_to_file(f"🛑 [EXECUTE] {ticker} 손절 쿨다운 {remain}s 남음 — 매수 차단")
                return False

    is_usa = ticker in (USA_LEV, USA_INV)
    max_day_tr = int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 100))

    # 3. 매수 사전 조건 검사
    if side == "BUY":
        # 💡 [추가] /stop2 명령어로 매수 중지된 경우 자동 매수 차단 (수동 매수는 허용)
        if BUY_DISABLED and not is_manual:
            log_to_file(f"🛑 [EXECUTE] /stop2 매수 차단 상태 — 자동 매수 취소: {ticker}")
            return False
    
        if TRADING_SHUTDOWN_TODAY:
            log_to_file(f"🛑 [EXECUTE] 당일 셧다운 상태로 매수 불가: {ticker}")
            return False

        if (
            not is_usa
            and datetime.now().time() >= dtime(15, 20)
            and not FORCE_RUN_OUTSIDE_MARKET
            and not is_manual
        ):
            log_to_file("⏳ [EXECUTE] 장 마감 직전(15:20 이후) 매수 제한")
            return False

        if TODAY_TRADE_COUNT >= max_day_tr:
            log_to_file(f"🛑 [EXECUTE] 당일 최대 거래 횟수 초과 ({TODAY_TRADE_COUNT}/{max_day_tr})")
            return False

    # ==========================================================================
    # 주문 락 (Thread Safety)
    # ==========================================================================
    if not ORDER_LOCK.acquire(timeout=10):
        log_to_all(COL_SUMM, f"⚠️ [EXECUTE] 주문 락 획득 실패(timeout): {ticker} {side}")
        return False

    try:
        # 락 획득 후 매수 조건 재검사
        if side == "BUY" and not is_manual:
            if STOP_LOSS_IN_PROGRESS:
                log_to_file(f"🛑 [EXECUTE] 락 획득 후 재검사 — 손절 진행 중 매수 차단: {ticker}")
                return False
                
            # 💡 [수정] 락 획득 후 재검사에서도 종목별 쿨다운 딕셔너리 체크
            if 'STOP_LOSS_COOLDOWN_DICT' in globals() and ticker in STOP_LOSS_COOLDOWN_DICT:
                if time.time() < STOP_LOSS_COOLDOWN_DICT[ticker]:
                    remain = int(STOP_LOSS_COOLDOWN_DICT[ticker] - time.time())
                    log_to_file(f"🛑 [EXECUTE] 락 획득 후 재검사 — {ticker} 손절 쿨다운 {remain}s 남음 매수 차단")
                    return False

        # 종목 타입 판별
        if ticker in (KOR_LEV, USA_LEV):
            asset_type = "레버리지"
        elif ticker in (KOR_INV, USA_INV):
            asset_type = "인버스"
        else:
            asset_type = "일반"

        # 1) FORCE_RUN_OUTSIDE_MARKET 테스트 (장외 가상 매매)
        if FORCE_RUN_OUTSIDE_MARKET:
            TODAY_TRADE_COUNT += 1
            LAST_ORDER_TIMESTAMP = time.time()
            LIVE_CONFIG["LAST_ORDER_TIME"] = LAST_ORDER_TIMESTAMP
            
            # 포지션 상태 갱신 수정
            if side == "BUY":
                LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH" if asset_type == "레버리지" else ("BEARISH" if asset_type == "인버스" else "LONG")
            else:
                LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"

            BALANCE_REFRESH_REQUESTED = True
            side_kor = "🟢▶️ [TEST] 가상 매수" if side == "BUY" else "🔴◀️ [TEST] 가상 매도"
            log_to_all(COL_DECI, f"{side_kor} 성공 (장외 테스트): {ticker} [{asset_type}] ({qty}주)")
            return True

        # 2) 관망 모드 (OBSERVATION_MODE)
        if OBSERVATION_MODE:
            log_to_file(f"👁️ [관망 모드] 신호 발생했으나 실주문 차단됨 ({ticker} [{asset_type}] / {side})")
            send_telegram_message(
                f"👁️ [관망 모드 신호 감지]\n"
                f"• 종목: {ticker} ({asset_type})\n"
                f"• 구분: {side}\n"
                f"※ 실제 주문은 실행되지 않았습니다."
            )
            return False  # 실제 주문이 안 나갔으므로 False 반환

            
        # 3) 실시간 주문 파라미터 준비
        if not is_usa:
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
            tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"
            data = {
                "CANO": CONFIG.get("CANO"),
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "PDNO": ticker,
                "ORD_DVSN": "01",
                "ORD_QTY": str(qty),
                "ORD_UNPR": "0",
            }
        else:
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/order"
            tr_id = "TTTT1002U" if side == "BUY" else "TTTT1006U"
            exchange = "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"

            price = 0.0
            if order_price is not None and float(order_price) > 0:
                price = float(order_price)
            elif side == "BUY":
                price = fetch_usa_ask_price(ticker)
                if price > 0:
                    log_to_file(f"🎯 [EXECUTE] 미국 BUY {ticker} [{asset_type}] → Ask 1호가 ${price:.2f} 지정가 주문")
            else:
                price = fetch_current_price(ticker, mode="USA")

            if price <= 0:
                log_to_all(COL_SUMM, f"❌ [EXECUTE] 시세/호가 조회 실패로 미국주식 주문 취소: {ticker} [{asset_type}]")
                return False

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

        # 4) API 호출 및 재시도 (최대 3회)
        headers = build_headers(tr_id)
        max_retries = 3

        for attempt in range(1, max_retries + 1):
            try:
                res = kis_request(
                    "POST",
                    url,
                    headers=headers,
                    json=data,
                    timeout=10
                ).json()

                if res.get("rt_cd") == "0":
                    TODAY_TRADE_COUNT += 1  # 체결 성공 시에만 거래 횟수 증가
                    LAST_ORDER_TIMESTAMP = time.time()
                    LIVE_CONFIG["LAST_ORDER_TIME"] = LAST_ORDER_TIMESTAMP
                    
                    # 포지션 상태 정확히 반영
                    if side == "BUY":
                        LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH" if asset_type == "레버리지" else ("BEARISH" if asset_type == "인버스" else "LONG")
                    else:
                        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"

                    BALANCE_REFRESH_REQUESTED = True
                    side_kor = "🟢▶️ 매수" if side == "BUY" else "🔴◀️ 매도"
                    log_to_all(COL_DECI, f"{side_kor} 성공: {ticker} [{asset_type}] ({qty}주)")
                    return True

                else:
                    msg = res.get("msg1", "")
                    log_to_all(
                        COL_SUMM,
                        f"❌ [ORDER_FAIL] 주문 전송 실패 ({ticker} [{asset_type}]) ({attempt}/{max_retries}차): {msg}"
                    )

                    if any(k in msg for k in ("초당", "유량", "건수")) and attempt < max_retries:
                        time.sleep(0.5)
                        continue
                    else:
                        break

            except Exception as e:
                log_to_file(f"❌ [ORDER_EXCEPT] 주문 실행 예외 ({ticker} [{asset_type}]) ({attempt}/{max_retries}차): {e}")
                if attempt < max_retries:
                    time.sleep(0.5)
                    continue
                else:
                    break

        return False

    finally:
        ORDER_LOCK.release()

# ==============================================================================

def execute_buy(target_symbol, mode=None, reserve_cash=None, is_manual=False):
    """
    잔여 예수금 최대 5회 분할 매수 (전략/텔레그램 공용)
    국장/미장 환경 구분 및 예수금 체결 반영 지연을 고려한 안정적인 매수 루프
    """
    global BALANCE_REFRESH_REQUESTED

    # 1. 시장 모드(mode) 검증 및 정규화
    if mode is None:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    # 2. 예비금(reserve_cash) 설정
    if reserve_cash is None:
        reserve_cash = (
            LIVE_CONFIG.get("RESERVE_CASH_USD", 0)
            if mode == "USA"
            else LIVE_CONFIG.get("RESERVE_CASH", 0)
        )

    target_symbol = str(target_symbol).strip().upper()
    bought_any = False
    
    # 💡 [핵심 보완] 이번 루프에서 이미 주문 성공한 수량을 추적하여 API 지연 완화
    accumulated_bought_qty = 0 

    for attempt in range(1, 6):
        # 현재가 조회
        try:
            price = float(fetch_current_price(target_symbol, mode=mode) or 0)
        except Exception:
            price = 0.0

        if price <= 0:
            log_to_all(
                COL_SUMM,
                f"❌ [BUY] {target_symbol} 현재가 조회 실패 ({attempt}차) → 매수 중단"
            )
            break

        # 매수 가능 수량 계산
        try:
            raw_qty = get_buy_qty_with_retry(
                target_symbol,
                price,
                mode=mode,
                reserve_cash=reserve_cash,
                retries=3,
                gap=0.4,
            )
            
            # 💡 [핵심 수정] 미장/국장 모두 주문 API 규격에 맞춰 정수(int) 처리
            calculated_qty = int(raw_qty or 0)
            
            # API 잔고 반영 지연 대응: 전체 가능 수량에서 '이번 루프에서 이미 주문한 수량' 차감
            buy_qty = calculated_qty - accumulated_bought_qty

        except Exception as e:
            log_to_file(f"❌ [BUY] 수량 계산 중 오류 발생: {e}")
            break

        if buy_qty <= 0:
            if attempt == 1:
                log_to_all(
                    COL_DECI,
                    f"⚠️ [BUY] {target_symbol} 매수 가능 수량이 0주 → 매수 불가"
                )
            else:
                log_to_all(
                    COL_DECI,
                    f"ℹ️ [BUY] {target_symbol} 잔여 예수금 소진 완료 ({attempt-1}차까지 매수 성공)"
                )
            break

        log_to_all(
            COL_DECI,
            f"📈 [BUY {attempt}/5차] {target_symbol} {buy_qty}주 매수 실행 ({mode})"
        )

        # 미장일 경우 order_price에 현재가 지정
        order_price = price if mode == "USA" else None

        # 주문 집행
        if execute_order(target_symbol, "BUY", buy_qty, order_price=order_price, is_manual=is_manual):
            bought_any = True
            accumulated_bought_qty += buy_qty  # 성공 수량 누적
            BALANCE_REFRESH_REQUESTED = True   # 다음 잔고/예수금 강제 갱신 유도
            time.sleep(1.5)  # 예수금 차감 반영을 위한 체결 대기 시간
        else:
            # 관망 모드이거나 주문 실패 시 반복문 중단
            if not OBSERVATION_MODE:
                log_to_all(
                    COL_SUMM,
                    f"❌ [BUY {attempt}차] {target_symbol} 매수 주문 실패 → 추가 분할 매수 중단"
                )
            break

    return bought_any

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

def master_quant_engine(df: pd.DataFrame) -> dict:
    """[KODEX 200 ↔ 인버스 스위칭 전용 스캘퍼 엔진]
    BULLISH = KODEX 200
    BEARISH = 인버스
    NEUTRAL = 현재 포지션 유지
    1분/5분 모멘텀 + MA5 + BB 중심선 + 추세선 확인
    BB 상단/하단 터치는 단독 매매 신호로 사용하지 않음
    """
    # sync_sheet_settings()

    if df is None or len(df) < 2:
        return {"MARKET_STATE": "SIMPLE", "TREND_DIRECTION": "NEUTRAL", "REASON": "⚠️ 데이터 부족 (최소 2봉 필요)"}
    price_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
    if not price_col:
        return {"MARKET_STATE": "SIMPLE", "TREND_DIRECTION": "NEUTRAL", "REASON": "⚠️ 종가 컬럼 없음"}
    closes = pd.to_numeric(df[price_col], errors="coerce").dropna()
    if len(closes) < 2:
        return {"MARKET_STATE": "SIMPLE", "TREND_DIRECTION": "NEUTRAL", "REASON": "⚠️ 종가 데이터 부족"}
    market_mode = str(LIVE_CONFIG.get("CURRENT_MODE", "KOR")).upper()
    now = datetime.now()
    raw_market_type = str(LIVE_CONFIG.get("MARKET_TYPE", "AUTO")).strip().upper()
    if raw_market_type == "AUTO":
        market_type = detect_market_type(df, price_col)
    elif raw_market_type in ["TREND", "SIDEWAYS"]:
        market_type = raw_market_type
    else:
        market_type = "SIDEWAYS"
    LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = market_type
    is_market_opening = market_mode == "KOR" and now.hour == 9 and now.minute < 5
    prev_signal = "NEUTRAL" if is_market_opening else LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
    if prev_signal not in ["BULLISH", "BEARISH", "NEUTRAL"]:
        prev_signal = "NEUTRAL"
    ##############################
    # =========================================================
    # 시장별 최소 변동폭
    # KOR → MIN_TREND_PERCENT
    # USA → MIN_TREND_PERCENT_USA
    # =========================================================
    if market_mode == "USA":
        min_pct = float(
            LIVE_CONFIG.get(
                "MIN_TREND_PERCENT_USA",
                0.20
            )
        )
    else:
        min_pct = float(
            LIVE_CONFIG.get(
                "MIN_TREND_PERCENT",
                0.15
            )
        )

    # 구글 시트에서 실시간 동기화되는 확인 횟수
    base_required_count = max(
        1,
        int(
            LIVE_CONFIG.get(
                "SIGNAL_CONFIRM_COUNT",
                2
            )
        )
    )
    ##############################
    switch_pct = float(LIVE_CONFIG.get("SWITCH_UP_PERCENT", min_pct * 2.0))
    # rapid_drop_pct = float(LIVE_CONFIG.get("RAPID_DROP_PERCENT", -0.30))
    rapid_drop_pct = -abs(
        float(LIVE_CONFIG.get("RAPID_DROP_PERCENT", -0.30))
    )
    rapid_rise_pct = abs(float(LIVE_CONFIG.get("RAPID_RISE_PERCENT", abs(switch_pct))))
    c_now = float(closes.iloc[-1])
    c_prev = float(closes.iloc[-2])
    change_1m = ((c_now - c_prev) / c_prev) * 100.0 if c_prev != 0 else 0.0
    five_min_available = len(closes) >= 6
    if five_min_available:
        c_5m_ago = float(closes.iloc[-6])
        change_5m = ((c_now - c_5m_ago) / c_5m_ago) * 100.0 if c_5m_ago != 0 else 0.0
    else:
        change_5m = 0.0
    ma5 = float(closes.tail(5).mean()) if len(closes) >= 5 else c_now
    ma5_prev = float(closes.iloc[-6:-1].mean()) if len(closes) >= 6 else ma5
    ma5_rising = ma5 > ma5_prev
    ma5_falling = ma5 < ma5_prev
    price_above_ma5 = c_now > ma5
    price_below_ma5 = c_now < ma5
    bb_period = int(LIVE_CONFIG.get("BB_PERIOD", 20))
    bb_std_mult = float(LIVE_CONFIG.get("BB_STD", 2.0))
    bb_available = len(closes) >= bb_period
    bb_mid = c_now
    bb_mid_prev = c_now
    bb_upper = c_now
    bb_lower = c_now
    bb_mid_rising = False
    bb_mid_falling = False
    bb_expanding = False
    price_above_bb = False
    price_below_bb = False
    if bb_available:
        bb_mid_series = closes.rolling(bb_period).mean()
        bb_std_series = closes.rolling(bb_period).std(ddof=0)
        mid_now = bb_mid_series.iloc[-1]
        mid_prev = bb_mid_series.iloc[-2]
        std_now = bb_std_series.iloc[-1]
        std_prev = bb_std_series.iloc[-2]
        if pd.notna(mid_now) and pd.notna(std_now):
            bb_mid = float(mid_now)
            bb_mid_prev = float(mid_prev) if pd.notna(mid_prev) else bb_mid
            bb_upper = bb_mid + bb_std_mult * float(std_now)
            bb_lower = bb_mid - bb_std_mult * float(std_now)
            bb_mid_rising = bb_mid > bb_mid_prev
            bb_mid_falling = bb_mid < bb_mid_prev
            price_above_bb = c_now > bb_mid
            price_below_bb = c_now < bb_mid
            if pd.notna(std_prev) and bb_mid_prev != 0:
                prev_upper = bb_mid_prev + bb_std_mult * float(std_prev)
                prev_lower = bb_mid_prev - bb_std_mult * float(std_prev)
                prev_width = ((prev_upper - prev_lower) / bb_mid_prev) * 100.0
                current_width = ((bb_upper - bb_lower) / bb_mid) * 100.0 if bb_mid != 0 else 0.0
                bb_expanding = current_width > prev_width * 1.01
    trend_state = check_trendline_and_break(df, price_col)
    bullish_1m = change_1m >= min_pct
    bearish_1m = change_1m <= -min_pct
    bullish_5m = five_min_available and change_5m >= min_pct
    bearish_5m = five_min_available and change_5m <= -min_pct
    bullish_ma = price_above_ma5 and ma5_rising
    bearish_ma = price_below_ma5 and ma5_falling
    bullish_bb = bb_available and price_above_bb and bb_mid_rising
    bearish_bb = bb_available and price_below_bb and bb_mid_falling
    bull_core = bullish_1m and bullish_5m and bullish_ma
    bear_core = bearish_1m and bearish_5m and bearish_ma
    bull_confirm = bull_core and (bullish_bb or trend_state == "BREAK_ABOVE")
    bear_confirm = bear_core and (bearish_bb or trend_state == "BREAK_BELOW")
    bull_score = int(bullish_1m) + int(bullish_5m) + int(bullish_ma) + int(bullish_bb)
    bear_score = int(bearish_1m) + int(bearish_5m) + int(bearish_ma) + int(bearish_bb)
    bb_conflict_bull = bull_core and bb_available and bearish_bb
    bb_conflict_bear = bear_core and bb_available and bullish_bb
    hard_drop = change_1m <= rapid_drop_pct
    hard_rise = change_1m >= rapid_rise_pct
    break_down = trend_state == "BREAK_BELOW"
    break_up = trend_state == "BREAK_ABOVE"
    log_to_file(
        f"🔍 [KODEX_SCALPER | {market_type}] 이전={prev_signal} 현재={c_now:.2f} "
        f"| 1분={change_1m:+.3f}% 5분={change_5m:+.3f}% "
        f"| MA5={ma5:.2f} {'↑' if ma5_rising else '↓'} "
        f"| BB중심={bb_mid:.2f} {'↑' if bb_mid_rising else '↓'} "
        f"| BULL={bull_score}/4 BEAR={bear_score}/4 "
        f"| 확인(B={bull_confirm}/S={bear_confirm}) "
        f"| 추세={trend_state}"
    )
    raw_signal = prev_signal
    raw_reason = ""
    if prev_signal == "BULLISH":
        if hard_drop or break_down:
            raw_signal = "BEARISH"
            raw_reason = (
                f"💧 [KODEX→인버스] 빠른 하락전환 "
                f"(1분={change_1m:+.3f}%, 급락={hard_drop}, BREAK_BELOW={break_down})"
            )
        elif bear_confirm and not bb_conflict_bear:
            raw_signal = "BEARISH"
            raw_reason = (
                f"💧 [KODEX→인버스] 추세전환 확인 "
                f"(1분={change_1m:+.3f}%, 5분={change_5m:+.3f}%, "
                f"MA5↓, BB중심↓/추세선 확인)"
            )
        elif bearish_1m or bearish_5m:
            raw_signal = "NEUTRAL"
            raw_reason = (
                f"➡️ [KODEX 유지] 하락 감지하지만 전환 확인 부족 "
                f"(1분={change_1m:+.3f}%, 5분={change_5m:+.3f}%, "
                f"BEAR={bear_score}/4)"
            )
        else:
            raw_signal = "BULLISH"
            raw_reason = (
                f"🚀 [KODEX 유지] 상승 추세 "
                f"(1분={change_1m:+.3f}%, 5분={change_5m:+.3f}%, "
                f"BULL={bull_score}/4)"
            )
    elif prev_signal == "BEARISH":
        if hard_rise or break_up:
            raw_signal = "BULLISH"
            raw_reason = (
                f"🚀 [인버스→KODEX] 빠른 상승전환 "
                f"(1분={change_1m:+.3f}%, 급등={hard_rise}, BREAK_ABOVE={break_up})"
            )
        elif bull_confirm and not bb_conflict_bull:
            raw_signal = "BULLISH"
            raw_reason = (
                f"🚀 [인버스→KODEX] 추세전환 확인 "
                f"(1분={change_1m:+.3f}%, 5분={change_5m:+.3f}%, "
                f"MA5↑, BB중심↑/추세선 확인)"
            )
        elif bullish_1m or bullish_5m:
            raw_signal = "NEUTRAL"
            raw_reason = (
                f"➡️ [인버스 유지] 상승 감지하지만 전환 확인 부족 "
                f"(1분={change_1m:+.3f}%, 5분={change_5m:+.3f}%, "
                f"BULL={bull_score}/4)"
            )
        else:
            raw_signal = "BEARISH"
            raw_reason = (
                f"🛡️ [인버스 유지] 하락 추세 "
                f"(1분={change_1m:+.3f}%, 5분={change_5m:+.3f}%, "
                f"BEAR={bear_score}/4)"
            )
    else:
        if bull_confirm and not bb_conflict_bull:
            raw_signal = "BULLISH"
            raw_reason = (
                f"🚀 [KODEX 신규진입] 상승 추세 확인 "
                f"(1분={change_1m:+.3f}%, 5분={change_5m:+.3f}%, "
                f"MA5↑ + BB중심↑/추세선 확인)"
            )
        elif bear_confirm and not bb_conflict_bear:
            raw_signal = "BEARISH"
            raw_reason = (
                f"💧 [인버스 신규진입] 하락 추세 확인 "
                f"(1분={change_1m:+.3f}%, 5분={change_5m:+.3f}%, "
                f"MA5↓ + BB중심↓/추세선 확인)"
            )
        else:
            raw_signal = "NEUTRAL"
            raw_reason = (
                f"➡️ [관망] 방향 미확정 "
                f"(1분={change_1m:+.3f}%, 5분={change_5m:+.3f}%, "
                f"BULL={bull_score}/4 BEAR={bear_score}/4)"
            )
    pending_signal = LIVE_CONFIG.get("PENDING_SIGNAL", None)
    pending_count = int(LIVE_CONFIG.get("PENDING_COUNT", 0))
    last_confirmed_signal = LIVE_CONFIG.get("LAST_CONFIRMED_SIGNAL", None)
    if raw_signal == "NEUTRAL":
        LIVE_CONFIG["PENDING_SIGNAL"] = None
        LIVE_CONFIG["PENDING_COUNT"] = 0
        final_signal = prev_signal
        final_reason = raw_reason + " → 현재 포지션 유지"
    elif raw_signal == prev_signal:
        LIVE_CONFIG["PENDING_SIGNAL"] = None
        LIVE_CONFIG["PENDING_COUNT"] = 0
        final_signal = prev_signal
        final_reason = raw_reason
    elif raw_signal != pending_signal:
        LIVE_CONFIG["PENDING_SIGNAL"] = raw_signal
        LIVE_CONFIG["PENDING_COUNT"] = 1
        required_count = base_required_count
        if raw_signal == last_confirmed_signal:
            required_count += 1
        LIVE_CONFIG["CURRENT_REQUIRED_COUNT"] = required_count
        final_signal = prev_signal
        final_reason = (
            f"⏳ {prev_signal} → {raw_signal} "
            f"(1/{required_count}) 스위칭 확인 | {raw_reason}"
        )
    else:
        pending_count += 1
        LIVE_CONFIG["PENDING_COUNT"] = pending_count
        required_count = int(LIVE_CONFIG.get("CURRENT_REQUIRED_COUNT", base_required_count))
        if pending_count >= required_count:
            LIVE_CONFIG["PENDING_SIGNAL"] = None
            LIVE_CONFIG["PENDING_COUNT"] = 0
            LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = raw_signal
            final_signal = raw_signal
            final_reason = f"{raw_reason} → {required_count}회 확인 완료 → {raw_signal} 확정"
        else:
            final_signal = prev_signal
            final_reason = (
                f"⏳ {prev_signal} → {raw_signal} "
                f"({pending_count}/{required_count}) 스위칭 확인"
            )
    LIVE_CONFIG["TREND_DIRECTION"] = final_signal
    LIVE_CONFIG["QUANT_BULL_SCORE"] = bull_score
    LIVE_CONFIG["QUANT_BEAR_SCORE"] = bear_score
    LIVE_CONFIG["QUANT_BULL_CONFIRM"] = bull_confirm
    LIVE_CONFIG["QUANT_BEAR_CONFIRM"] = bear_confirm
    LIVE_CONFIG["QUANT_BB_AVAILABLE"] = bb_available
    LIVE_CONFIG["QUANT_BB_CONFLICT_BULL"] = bb_conflict_bull
    LIVE_CONFIG["QUANT_BB_CONFLICT_BEAR"] = bb_conflict_bear
    return {
        "MARKET_STATE": f"SIMPLE_{market_mode}_{market_type}",
        "TREND_DIRECTION": final_signal,
        "REASON": final_reason,
    }

# ==============================================================================
# 6. 판단
# ==============================================================================
def wait_until_sold(ticker, mode, timeout=5.0, interval=0.4):
    """
    해당 종목 보유수량이 0이 될 때까지 잔고를 폴링.
    성공(True) / 타임아웃(False) 반환.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, _, holdings = account_balance(mode=mode, force=True)
        qty = float(holdings.get(ticker, {}).get("qty", 0) or 0)
        if qty <= 0:
            return True
        time.sleep(interval)
    return False

# ==============================================================================
def get_buy_qty_with_retry(ticker, price, mode, reserve_cash, retries=3, gap=0.4):
    """매수가능수량이 0이면 짧게 재시도"""
    for _ in range(retries):
        qty = get_buy_possible_qty(
            ticker,
            price,
            mode=mode,
            reserve_cash=reserve_cash,
        )
        if qty and qty > 0:
            return int(qty)
        time.sleep(gap)
    return 0

# ==============================================================================

def close_all_positions_at_market_close():
    """
    [장마감 강제 청산] 보유 중인 모든 레버리지/인버스 포지션을 전량 매도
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
        LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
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

# ==============================================================================

def execute_decision(signal: str) -> bool:
    """
    퀀트 신호에 따른 안전한 스위칭 매매 실행
    - BULLISH : 인버스 → 레버리지
    - BEARISH : 레버리지 → 인버스
    - NEUTRAL : 기존 포지션 유지
    - 방향 판단은 master_quant_engine()에서만 수행
    """

    global STOP_LOSS_IN_PROGRESS
    global STOP_LOSS_COOLDOWN_UNTIL
    global STOP_LOSS_COOLDOWN_DICT
    global CONSECUTIVE_LOSS_COUNT
    global TRADING_SHUTDOWN_TODAY
    global TODAY_LOSS_COUNT

    # =========================================================
    # 현재 시장 모드
    # =========================================================
    mode = LIVE_CONFIG.get(
        "CURRENT_MODE",
        "KOR"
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

    target_ticker = (
        target_lev
        if signal == "BULLISH"
        else target_inv
    )

    # =========================================================
    # 장외 강제실행 / 테스트 모드
    # =========================================================
    is_test_mode = bool(
        LIVE_CONFIG.get("TEST_MODE", False)
        or LIVE_CONFIG.get(
            "FORCE_RUN_OUTSIDE_MARKET",
            False
        )
    )

    # =========================================================
    # 1. 손절 진행 / 쿨다운 검사
    # =========================================================
    if signal in ("BULLISH", "BEARISH"):

        if STOP_LOSS_IN_PROGRESS:
            log_to_file(
                "🛑 [DECISION] 손절 진행 중 "
                "— 진입 신호 무시"
            )
            return False

        now_time = time.time()

        # -----------------------------------------------------
        # 전체 쿨다운
        # -----------------------------------------------------
        if now_time < STOP_LOSS_COOLDOWN_UNTIL:
            log_to_file(
                "🛑 [DECISION] 손절 쿨다운 진행 중 "
                "— 진입 신호 무시"
            )
            return False

        # -----------------------------------------------------
        # 종목별 쿨다운
        # -----------------------------------------------------
        ticker_cooldown = 0

        if "STOP_LOSS_COOLDOWN_DICT" in globals():
            ticker_cooldown = (
                STOP_LOSS_COOLDOWN_DICT.get(
                    target_ticker,
                    0
                )
            )

        if now_time < ticker_cooldown:
            log_to_file(
                f"🛑 [DECISION] {target_ticker} "
                f"종목 쿨다운 진행 중 "
                f"({int(ticker_cooldown - now_time)}초 남음) "
                f"— 진입 스킵"
            )
            return False

    base_wait = 0.5 if mode == "KOR" else 1.0

    # =========================================================
    # 2. 잔고 확인
    # =========================================================
    _, _, holdings = account_balance(
        mode=mode,
        force=True
    )

    lev_info = (
        holdings.get(target_lev, {})
        if isinstance(holdings, dict)
        else {}
    )

    inv_info = (
        holdings.get(target_inv, {})
        if isinstance(holdings, dict)
        else {}
    )

    raw_lev_qty = float(
        lev_info.get("qty", 0) or 0
    )

    raw_inv_qty = float(
        inv_info.get("qty", 0) or 0
    )

    lev_qty = (
        int(raw_lev_qty)
        if mode == "KOR"
        else raw_lev_qty
    )

    inv_qty = (
        int(raw_inv_qty)
        if mode == "KOR"
        else raw_inv_qty
    )

    # =========================================================
    # 3. NEUTRAL
    # =========================================================
    if signal == "NEUTRAL":

        if lev_qty > 0 or inv_qty > 0:
            log_to_file(
                f"➡️ [DECISION] 관망(NEUTRAL) 신호 "
                f"— 기존 포지션 유지 "
                f"(LEV: {lev_qty}주, INV: {inv_qty}주)"
            )
        else:
            log_to_file(
                "➡️ [DECISION] 관망(NEUTRAL) 신호 "
                "— 포지션 없음 (관망 유지)"
            )

        return True

    # =========================================================
    # 4. BULLISH
    # 인버스 → 레버리지
    # =========================================================
    if signal == "BULLISH":

        # 이미 레버리지 보유
        if lev_qty > 0:

            log_to_file(
                f"ℹ️ [DECISION] 상승(BULLISH) 신호 "
                f"— 이미 {target_lev} "
                f"{lev_qty}주 보유 중 (유지)"
            )

            return True

        # -----------------------------------------------------
        # 인버스 보유 → 인버스 매도
        # -----------------------------------------------------
        if inv_qty > 0:

            sell_qty = (
                int(inv_qty)
                if mode == "KOR"
                else inv_qty
            )

            log_to_file(
                f"🔄 [DECISION] 스위칭 매도: "
                f"{target_inv} ({sell_qty}주)"
            )

            avg_p = float(
                inv_info.get("avg_price", 0) or 0
            )

            cur_p = float(
                inv_info.get("current_price", 0) or 0
            )

            sell_ok = execute_order(
                target_inv,
                "SELL",
                sell_qty
            )

            if not sell_ok:

                log_to_all(
                    COL_DECI,
                    f"❌ [DECISION] {target_inv} "
                    f"매도 실패 → 레버리지 매수 중단"
                )

                return False

            # -------------------------------------------------
            # 손익 / 연속 손실 처리
            # -------------------------------------------------
            with STATE_LOCK:

                if "CONSECUTIVE_LOSS_COUNT" not in globals():
                    CONSECUTIVE_LOSS_COUNT = 0

                max_consecutive = int(
                    LIVE_CONFIG.get(
                        "MAX_CONSECUTIVE_LOSS",
                        4
                    )
                )

                if (
                    cur_p > 0
                    and avg_p > 0
                    and cur_p >= avg_p
                ):

                    CONSECUTIVE_LOSS_COUNT = 0

                    log_to_file(
                        f"🎉 [DECISION] {target_inv} "
                        f"수익/보전 청산 "
                        f"-> 연속 손절 카운트 리셋(0)"
                    )

                else:

                    CONSECUTIVE_LOSS_COUNT += 1

                    log_to_file(
                        f"📉 [DECISION] {target_inv} "
                        f"손실 스위칭 청산 "
                        f"-> 연속 손절 카운트: "
                        f"{CONSECUTIVE_LOSS_COUNT}/"
                        f"{max_consecutive}"
                    )

                    if (
                        CONSECUTIVE_LOSS_COUNT
                        >= max_consecutive
                    ):

                        TRADING_SHUTDOWN_TODAY = True

                        log_to_all(
                            COL_DECI,
                            f"🚫 [SHUTDOWN] "
                            f"연속 손절 횟수("
                            f"{CONSECUTIVE_LOSS_COUNT}회) "
                            f"도달로 당일 매매 전면 중단"
                        )

            time.sleep(base_wait)

            # -------------------------------------------------
            # 매도 체결 확인
            # -------------------------------------------------
            if not is_test_mode:

                if not wait_until_sold(
                    target_inv,
                    mode,
                    timeout=5.0,
                    interval=0.4
                ):

                    log_to_file(
                        f"⚠️ [DECISION] {target_inv} "
                        f"매도 잔고 미반영 "
                        f"→ 레버리지 매수 중단"
                    )

                    return False

            else:

                log_to_file(
                    f"ℹ️ [TEST/FORCE] "
                    f"가상/장외 매도 완료 간주 "
                    f"({target_inv})"
                )

        # -----------------------------------------------------
        # 레버리지 5회 분할 매수
        # -----------------------------------------------------

        execute_buy(target_lev)

        return True

    # =========================================================
    # 5. BEARISH
    # 레버리지 → 인버스
    # =========================================================
    if signal == "BEARISH":

        # 이미 인버스 보유
        if inv_qty > 0:

            log_to_file(
                f"ℹ️ [DECISION] 하락(BEARISH) 신호 "
                f"— 이미 {target_inv} "
                f"{inv_qty}주 보유 중 (유지)"
            )

            return True

        # -----------------------------------------------------
        # 레버리지 보유 → 레버리지 매도
        # -----------------------------------------------------
        if lev_qty > 0:

            sell_qty = (
                int(lev_qty)
                if mode == "KOR"
                else lev_qty
            )

            log_to_file(
                f"🔄 [DECISION] 스위칭 매도: "
                f"{target_lev} ({sell_qty}주)"
            )

            avg_p = float(
                lev_info.get("avg_price", 0) or 0
            )

            cur_p = float(
                lev_info.get("current_price", 0) or 0
            )

            sell_ok = execute_order(
                target_lev,
                "SELL",
                sell_qty
            )

            if not sell_ok:

                log_to_all(
                    COL_DECI,
                    f"❌ [DECISION] {target_lev} "
                    f"매도 실패 → 인버스 매수 중단"
                )

                return False

            # -------------------------------------------------
            # 손익 / 연속 손실 처리
            # -------------------------------------------------
            with STATE_LOCK:

                if "CONSECUTIVE_LOSS_COUNT" not in globals():
                    CONSECUTIVE_LOSS_COUNT = 0

                max_consecutive = int(
                    LIVE_CONFIG.get(
                        "MAX_CONSECUTIVE_LOSS",
                        4
                    )
                )

                if (
                    cur_p > 0
                    and avg_p > 0
                    and cur_p >= avg_p
                ):

                    CONSECUTIVE_LOSS_COUNT = 0

                    log_to_file(
                        f"🎉 [DECISION] {target_lev} "
                        f"수익/보전 청산 "
                        f"-> 연속 손절 카운트 리셋(0)"
                    )

                else:

                    CONSECUTIVE_LOSS_COUNT += 1

                    log_to_file(
                        f"📉 [DECISION] {target_lev} "
                        f"손실 스위칭 청산 "
                        f"-> 연속 손절 카운트: "
                        f"{CONSECUTIVE_LOSS_COUNT}/"
                        f"{max_consecutive}"
                    )

                    if (
                        CONSECUTIVE_LOSS_COUNT
                        >= max_consecutive
                    ):

                        TRADING_SHUTDOWN_TODAY = True

                        log_to_all(
                            COL_DECI,
                            f"🚫 [SHUTDOWN] "
                            f"연속 손절 횟수("
                            f"{CONSECUTIVE_LOSS_COUNT}회) "
                            f"도달로 당일 매매 전면 중단"
                        )

            time.sleep(base_wait)

            # -------------------------------------------------
            # 매도 체결 확인
            # -------------------------------------------------
            if not is_test_mode:

                if not wait_until_sold(
                    target_lev,
                    mode,
                    timeout=5.0,
                    interval=0.4
                ):

                    log_to_file(
                        f"⚠️ [DECISION] {target_lev} "
                        f"매도 잔고 미반영 "
                        f"→ 인버스 매수 중단"
                    )

                    return False

            else:

                log_to_file(
                    f"ℹ️ [TEST/FORCE] "
                    f"가상/장외 매도 완료 간주 "
                    f"({target_lev})"
                )

        # -----------------------------------------------------
        # 인버스 5회 분할 매수
        # -----------------------------------------------------

        execute_buy(target_inv)

        return True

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

def check_market_time():
    """장 시간 검사 및 장마감 임박 시 강제 청산 (미국 정규장 전용)"""
    # 💡 강제 실행 모드가 켜져 있다면 시간 검사를 아예 스킵하고 True 반환
    if bool(LIVE_CONFIG.get("FORCE_RUN_OUTSIDE_MARKET", False)):
        return True

    mode = (
        CURRENT_MODE
        if CURRENT_MODE in ("KOR", "USA")
        else LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    )

    now_kst = datetime.now(zoneinfo.ZoneInfo("Asia/Seoul"))
    kst_str = now_kst.strftime("%H%M")

    now_ny = datetime.now(zoneinfo.ZoneInfo("America/New_York"))
    ny_str = now_ny.strftime("%H%M")

    # -------------------------------------------------------------
    # 1. 국내장 (KOR) 시간 검사 (09:00 ~ 15:30)
    # -------------------------------------------------------------
    if mode == "KOR":
        # A. 장마감 임박 구간 (15:20 ~ 15:30) -> 청산 진행 후 매매 차단
        if "1520" < kst_str <= "1530":
            if not LIVE_CONFIG.get("MARKET_CLOSE_DONE", False):
                log_to_all(
                    COL_SUMM,
                    "⏰ [장마감 청산] 국내장 마감 임박 (15:20) -> 보유 포지션 전량 청산 개시",
                )
                success = close_all_positions_at_market_close()
                if success:
                    LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
            return False

        # B. 정규장 외 시간 (15:30 이후 또는 09:00 이전) -> 매매 차단
        elif kst_str > "1530" or kst_str < "0900":
            if now_kst.second < 10:
                log_to_file(
                    f"🛑 [KOR 장마감] 현재 시각({now_kst.strftime('%H:%M')}) - 정규장 외 시간입니다. (매매 스킵)"
                )
            return False

    # -------------------------------------------------------------
    # 2. 미국장 (USA) 시간 검사 (뉴욕 현지 정규장 09:30 ~ 16:00, 프리마켓 제외)
    # -------------------------------------------------------------
    elif mode == "USA":
        # A. 장마감 임박 구간 (뉴욕 15:45 ~ 16:00) -> 청산 진행 후 매매 차단
        if "1545" <= ny_str <= "1600":
            if not LIVE_CONFIG.get("MARKET_CLOSE_DONE", False):
                log_to_all(
                    COL_SUMM,
                    f"⏰ [장마감 청산] 미국장 마감 임박 (뉴욕 {now_ny.strftime('%H:%M')}) -> 보유 포지션 전량 청산 개시",
                )
                success = close_all_positions_at_market_close()
                if success:
                    LIVE_CONFIG["MARKET_CLOSE_DONE"] = True
            return False

        # B. 정규장 외 시간 (뉴욕 16:00 이후 또는 09:30 이전) -> 프리마켓(04:00~09:30) 포함하여 매매 차단
        elif ny_str > "1600" or ny_str < "0930":
            if now_ny.second < 10:
                log_to_file(
                    f"🛑 [USA 장외] 뉴욕 현지 시각({now_ny.strftime('%H:%M')}) - 정규장 외 시간(프리/애프터)입니다. (매매 스킵)"
                )
            return False

    # -------------------------------------------------------------
    # 3. 정상 매매 허용 시간대 (KOR: 09:00~15:20 / USA 정규장: 09:30~15:45 ET)
    # -------------------------------------------------------------
    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
    return True

# ==============================================================================

def update_hybrid_market_mode():
    """
    시장 모드 자동 전환

    Google Sheet MarketType:
        KOR  -> 한국시장 강제
        USA  -> 미국시장 강제
        WAIT -> 대기
        AUTO -> KST 시간 기준 자동 판정

    AUTO 시간:
        🇰🇷 KOR : 월~금 08:50 ~ 15:20

        🇺🇸 USA :
            월~금 17:00 ~ 22:20
            월~금 22:30 ~ 23:59
            화~토 00:00 ~ 08:50

        그 외:
            WAIT

    주의:
        CURRENT_MODE에는 AUTO를 저장하지 않음.
        AUTO 여부는 MarketType에서 계속 확인.
    """

    global CURRENT_MODE
    global CURRENT_LEV
    global CURRENT_INV

    try:

        # =====================================================
        # 0. Google Sheet 설정값
        # =====================================================

        raw_mode = str(
            LIVE_CONFIG.get(
                "MarketType",
                LIVE_CONFIG.get(
                    "RAW_CURRENT_MODE",
                    "AUTO"
                )
            )
        ).strip().upper()

        force_run = bool(
            LIVE_CONFIG.get(
                "FORCE_RUN_OUTSIDE_MARKET",
                False
            )
        )

        # =====================================================
        # 1. 수동 모드
        # =====================================================

        if raw_mode in ("KOR", "USA", "WAIT"):

            target_mode = raw_mode

        # =====================================================
        # 2. AUTO 모드
        # =====================================================

        elif raw_mode == "AUTO":

            now_kst = datetime.now(
                zoneinfo.ZoneInfo("Asia/Seoul")
            )

            kst_wd = now_kst.weekday()
            kst_t = now_kst.strftime("%H%M")

            target_mode = "WAIT"

            # -------------------------------------------------
            # 🇰🇷 한국시장
            # 월~금 08:50 ~ 15:20
            # -------------------------------------------------

            if (
                kst_wd < 5
                and "0850" <= kst_t < "1520"
            ):

                target_mode = "KOR"

            # -------------------------------------------------
            # 🇺🇸 미국시장
            #
            # 월~금 17:00 ~ 22:20
            # 월~금 22:30 ~ 23:59
            # 화~토 00:00 ~ 08:50
            # -------------------------------------------------

            elif (
                (
                    0 <= kst_wd < 5
                    and "1700" <= kst_t <= "2220"
                )
                or
                (
                    0 <= kst_wd < 5
                    and "2230" <= kst_t <= "2359"
                )
                or
                (
                    1 <= kst_wd <= 5
                    and "0000" <= kst_t <= "0850"
                )
            ):

                target_mode = "USA"

        # =====================================================
        # 3. 잘못된 설정값
        # =====================================================

        else:

            log_to_file(
                f"⚠️ [MODE] 알 수 없는 MarketType: {raw_mode}"
            )

            target_mode = "WAIT"

        # =====================================================
        # 4. 장외 강제 실행
        # =====================================================

        if (
            force_run
            and target_mode == "WAIT"
            and CURRENT_MODE in ("KOR", "USA")
        ):

            target_mode = CURRENT_MODE

        # =====================================================
        # 5. 실제 모드 변경
        # =====================================================

        if target_mode != CURRENT_MODE:

            old_mode = CURRENT_MODE

            CURRENT_MODE = target_mode

            # 실제 현재 모드만 저장
            LIVE_CONFIG["CURRENT_MODE"] = target_mode

            # -------------------------------------------------
            # 🇰🇷 KOR
            # -------------------------------------------------

            if target_mode == "KOR":

                CURRENT_LEV = KOR_LEV
                CURRENT_INV = KOR_INV

                log_to_file(
                    f"🇰🇷 [MODE] "
                    f"{old_mode} → KOR "
                    f"(MarketType={raw_mode})"
                )

            # -------------------------------------------------
            # 🇺🇸 USA
            # -------------------------------------------------

            elif target_mode == "USA":

                CURRENT_LEV = USA_LEV
                CURRENT_INV = USA_INV

                log_to_file(
                    f"🇺🇸 [MODE] "
                    f"{old_mode} → USA "
                    f"(MarketType={raw_mode})"
                )

            # -------------------------------------------------
            # ☕ WAIT
            # -------------------------------------------------

            elif target_mode == "WAIT":

                log_to_file(
                    f"☕ [MODE] "
                    f"{old_mode} → WAIT "
                    f"(MarketType={raw_mode})"
                )

        # =====================================================
        # 6. 현재 상태 로그
        # =====================================================

        else:

            log_to_file(
                f"ℹ️ [MODE] 유지: "
                f"{CURRENT_MODE} "
                f"(MarketType={raw_mode})"
            )

    except Exception as e:

        log_to_file(
            f"❌ [MODE] "
            f"update_hybrid_market_mode 오류: {e}"
        )

# ==============================================================================
# 6. 실시간 백그라운드 멀티스레드 루프
# ==============================================================================

def data_thread():
    log_to_file("🤖 [DATA_THREAD] 통합 데이터 분석 및 퀀트 매매 스레드 가동 시작\n")

    last_sheet_sync_time = 0  # 구글 시트 주기적 동기화용 타임스탬프

    while True:
        try:
            now_ts = time.time()

            # =========================================================
            # 0. 구글 시트 실시간 설정 동기화
            #    → 10초에 한 번만 실행
            # =========================================================
            if now_ts - last_sheet_sync_time > 10:
                try:
                    sync_sheet_settings()
                    update_hybrid_market_mode()
                    last_sheet_sync_time = now_ts

                except Exception as sheet_e:
                    log_to_file(
                        f"⚠️ [DATA_THREAD] 구글 시트 동기화 실패 "
                        f"(매매는 계속 진행): {sheet_e}"
                    )

            # =========================================================
            # 모드 동기화
            # =========================================================
            mode = LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE)

            if mode not in ("KOR", "USA", "WAIT"):
                mode = (
                    CURRENT_MODE
                    if CURRENT_MODE in ("KOR", "USA", "WAIT")
                    else "WAIT"
                )

            force_run = bool(
                LIVE_CONFIG.get("FORCE_RUN_OUTSIDE_MARKET", False)
            )

            # =========================================================
            # 1. 엔진 동작 / 당일 셧다운
            # =========================================================
            with STATE_LOCK:
                is_running = IS_ENGINE_RUNNING
                is_shutdown = TRADING_SHUTDOWN_TODAY

            if not is_running or is_shutdown:
                time.sleep(10)
                continue

            # =========================================================
            # 2. 휴장일 / WAIT
            # =========================================================
            if mode in ("KOR", "USA"):
                is_open, reason = is_trading_day(mode=mode)

                if not is_open and not force_run:
                    log_to_file(
                        f"🛑 [{mode} 장 휴장] {reason} — 60초 후 재확인"
                    )
                    time.sleep(60)
                    continue

            if mode == "WAIT" and not force_run:
                time.sleep(10)
                continue

            # =========================================================
            # 3. 장전 / 장마감 체크
            # =========================================================
            try:
                check_pre_market_time()
            except NameError:
                pass

            if not force_run:

                # -----------------------------------------------------
                # USA 정규장 시간만 허용
                # 한국시간 22:30 ~ 익일 05:00
                # -----------------------------------------------------
                if mode == "USA":
                    now = datetime.now()
                    now_hm = now.hour * 100 + now.minute

                    if not (2230 <= now_hm or now_hm < 500):
                    # if not (1700 <= now_hm or now_hm < 500):
                        time.sleep(10)
                        continue

                if not check_market_time():
                    time.sleep(10)
                    continue

                now = datetime.now()

                if mode == "KOR" and now.hour < 9:
                    time.sleep(5)
                    continue

            # =========================================================
            # 4. 시세 수신 및 퀀트 분석
            # =========================================================
            fetch_mode = (
                mode if mode in ("KOR", "USA")
                else "USA"
            )

            df_lev = fetch_market_dataframe(
                CURRENT_LEV,
                mode=fetch_mode
            )

            if df_lev is None or df_lev.empty or len(df_lev) < 2:
                time.sleep(5)
                continue

            # 현재 확정된 방향
            prev_signal = LIVE_CONFIG.get(
                "TREND_DIRECTION",
                "NEUTRAL"
            )

            # ---------------------------------------------------------
            # 퀀트 엔진
            #
            # ★ 중요:
            # master_quant_engine() 내부에서 시트 동기화하지 않음.
            # 위에서 10초 주기로 이미 동기화 완료.
            # ---------------------------------------------------------
            quant_result = master_quant_engine(df_lev)

            new_signal = quant_result.get(
                "TREND_DIRECTION",
                "NEUTRAL"
            )

            reason = quant_result.get(
                "REASON",
                "사유 없음"
            )

            # =========================================================
            # 서버 로그
            # =========================================================
            log_to_file(
                f"🔍 [QUANT] {new_signal} "
                f"(prev={prev_signal}) | "
                f"bars={len(df_lev)} | "
                f"mode={mode} | {reason}"
            )

            # =========================================================
            # 5. 신호 스위칭 및 매매
            # =========================================================
            if new_signal != prev_signal:

                log_to_all(
                    COL_SUMM,
                    f"🔄 [SIGNAL] {prev_signal} → {new_signal}\n"
                    f"📊 bars={len(df_lev)} | {reason}",
                )

                # -----------------------------------------------------
                # ★ 방향 결정은 master_quant_engine()
                # ★ 실제 매매만 execute_decision()
                #
                # TREND_DIRECTION을 여기서 다시 변경하지 않음
                # -----------------------------------------------------
                execute_decision(new_signal)

            else:

                # =====================================================
                # 신호 유지
                # =====================================================
                if new_signal in ("BULLISH", "BEARISH"):

                    try:
                        # WAIT일 경우 잔고 조회용 안전 모드
                        target_mode = (
                            mode
                            if mode in ("KOR", "USA")
                            else "USA"
                        )

                        _, _, holdings = account_balance(
                            mode=target_mode,
                            force=False
                        )

                        lev = (
                            USA_LEV
                            if target_mode == "USA"
                            else KOR_LEV
                        )

                        inv = (
                            USA_INV
                            if target_mode == "USA"
                            else KOR_INV
                        )

                        # -------------------------------------------------
                        # 안전한 딕셔너리 처리
                        # -------------------------------------------------
                        lev_info = (
                            holdings.get(lev, {})
                            if isinstance(holdings, dict)
                            else {}
                        )

                        inv_info = (
                            holdings.get(inv, {})
                            if isinstance(holdings, dict)
                            else {}
                        )

                        lev_q = float(
                            lev_info.get("qty", 0)
                            if isinstance(lev_info, dict)
                            else 0
                        )

                        inv_q = float(
                            inv_info.get("qty", 0)
                            if isinstance(inv_info, dict)
                            else 0
                        )

                        # -------------------------------------------------
                        # 양쪽 모두 포지션이 없으면 진입 보완
                        # -------------------------------------------------
                        if lev_q <= 0 and inv_q <= 0:

                            log_to_all(
                                COL_DECI,
                                f"ℹ️ [SIGNAL_HOLD] "
                                f"{new_signal} 유지·무포지션 "
                                f"→ 진입 보완 실행"
                            )

                            execute_decision(new_signal)

                        else:

                            log_to_file(
                                f"➡️ [SIGNAL_HOLD] "
                                f"{new_signal} — 매매 스킵 "
                                f"(포지션 보유 중)"
                            )

                    except Exception as hold_e:

                        log_to_file(
                            f"⚠️ [SIGNAL_HOLD] "
                            f"잔고 확인 실패: {hold_e}"
                        )

                else:

                    log_to_file(
                        f"➡️ [SIGNAL_HOLD] "
                        f"{new_signal} — 매매 스킵 (관망)"
                    )

            time.sleep(10)

        except Exception as e:

            log_to_file(
                f"❌ [DATA_THREAD] 메인 루프 예외: "
                f"{e}\n{traceback.format_exc()}"
            )

            time.sleep(10)

# =====================================================================
# 🎯 [NEW] 익절 & 동적 트레일링 스탑 감시 스레드
# =====================================================================

def check_market_trend_reversal(ticker: str, mode: str = "KOR") -> bool:
    """
    대장주/지수의 추세를 확인하여 소프트스탑 매도 유예 여부 판정
    - Return True : 대장주 반등 중 → 손절 유예 (Hold)
    - Return False: 대장주 밀리는 중 → 즉시 손절 매도 (Sell)
    """
    try:
        # 국장은 삼성전자(005930), 미장은 SOXL 기준
        ref_ticker = "005930" if mode == "KOR" else "SOXL"
        df = fetch_market_dataframe(ref_ticker, mode=mode)
        
        if df is not None and not df.empty and len(df) >= 2:
            c_now = float(df['close'].iloc[-1])
            o_now = float(df['open'].iloc[-1])
            
            is_bullish = c_now > o_now  # 양봉 (상승 중)
            is_bearish = c_now < o_now  # 음봉 (밀리는 중)

            # 1. 레버리지 보유 시
            if ticker in (KOR_LEV, USA_LEV):
                # 삼성전자/지수가 밀리고 있으면(음봉) False 반환 → 즉시 매도 실행
                # 삼성전자가 상승 중(양봉)일 때만 True 반환 → 손절 유예
                return is_bullish

            # 2. 인버스 보유 시
            elif ticker in (KOR_INV, USA_INV):
                # 삼성전자/지수가 오른다면(양봉) False 반환 → 즉시 매도 실행
                # 삼성전자가 밀리고(음봉) 있을 때만 True 반환 → 손절 유예
                return is_bearish

    except Exception as e:
        log_to_file(f"⚠️ [TREND_CHECK] 추세 확인 실패: {e}")
        
    return False  # 예외 발생 시 안전하게 유예 없이 즉시 매도

# =====================================================================

def stop_loss_thread():
    """
    [통합 리스크 관리 스레드] 
    손절(Hard/Soft Stop) 및 쿨다운 관리 전담 스레드
    (※ 익절은 매매 엔진의 포지션 스위칭 신호 발생 시 전량 청산/교체로 처리)
    """
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, BALANCE_REFRESH_REQUESTED, STOP_LOSS_COOLDOWN_DICT

    log_to_file("🛡️ [MONITOR] 손절 전용 리스크 감시 스레드 가동 시작 (5초 주기)")

    hold_timers = {}    # 소프트스탑 유예 타이머

    while True:
        try:
            # 1. 엔진 상태 및 셧다운 여부 체크
            with STATE_LOCK:
                is_running = IS_ENGINE_RUNNING
                is_shutdown = TRADING_SHUTDOWN_TODAY

            if not is_running or is_shutdown:
                time.sleep(5)
                continue

            # 🚨 관망 모드(ObservationMode)일 경우 스탑로스 감시 및 잔고 조회 전체 바이패스
            is_obs_mode = LIVE_CONFIG.get("OBSERVATION_MODE", False) or LIVE_CONFIG.get("ObservationMode", False)
            if is_obs_mode:
                time.sleep(5)
                continue

            # =========================================================
            # 🔄 [모드 판별] AUTO, KOR, USA 처리 로직
            # =========================================================
            mode = LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE)
            now = datetime.now()

            if mode == "AUTO":
                # KOR: 한국 장전/정규장/장후 영역 (08:00 ~ 16:30)
                if 8 <= now.hour < 16 or (now.hour == 16 and now.minute <= 30):
                    bal_mode = "KOR"
                # USA: 미국 프리마켓 ~ 정규장 ~ 애프터마켓 (17:00 ~ 다음날 06:00)
                elif now.hour >= 17 or now.hour < 6:
                    bal_mode = "USA"
                else:
                    # 장외 교대 시간대(06:00~08:00, 16:30~17:00)는 바이패스
                    time.sleep(10)
                    continue
            else:
                bal_mode = mode if mode in ("KOR", "USA") else CURRENT_MODE

            if bal_mode not in ("KOR", "USA"):
                time.sleep(10)
                continue

            # =========================================================
            # ⏰ [시간대 가드] KOR / USA 별 개장 및 노이즈 방지
            # =========================================================
            if bal_mode == "USA":
                now_hour_min = now.hour * 100 + now.minute
                
                # 미국 정규장 시간(한국 시간 22:30 ~ 익일 05:00) 외에는 대기 (프리마켓, 애프터마켓 차단)
                if not (2230 <= now_hour_min or now_hour_min < 500):
                # if not (1700 <= now_hour_min or now_hour_min < 500):
                    time.sleep(10)
                    continue

            # 2. 잔고 조회 (1회만 호출하여 API 낭비 방지)
            _, _, holdings = account_balance(mode=bal_mode, force=False)
            if not holdings:
                hold_timers.clear()
                time.sleep(5)
                continue

            target_tickers = [str(t).strip().upper() for t in [CURRENT_LEV, CURRENT_INV] if t]
            norm_holdings = {str(k).strip().upper(): v for k, v in holdings.items()}

            # 손절 및 쿨다운 설정값 로드
            hard_stop_pct = float(LIVE_CONFIG.get("HARD_STOP_LOSS_PERCENT", -2.0))
            soft_stop_pct = float(LIVE_CONFIG.get("SOFT_STOP_LOSS_PERCENT", -1.0))
            max_daily_loss = int(LIVE_CONFIG.get("MAX_DAILY_LOSS_COUNT", 3))
            hold_time_limit = float(LIVE_CONFIG.get("HOLD_TIME_LIMIT_SEC", 180.0))
            cooldown_sec = float(LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 150.0))

            for ticker in target_tickers:
                if ticker not in norm_holdings:
                    hold_timers.pop(ticker, None)
                    continue

                if 'MANUAL_PROTECTED_TICKERS' in globals() and ticker in MANUAL_PROTECTED_TICKERS:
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

                # 비정상 시세 방어
                if cprice <= 0 or cprice < (pprice * 0.1) or cprice > (pprice * 3.0):
                    log_to_file(f"⚠️ [MONITOR] {ticker} 비정상 시세 감지 ({cprice}) → 스킵")
                    continue

                # 현재 수익률 계산
                current_ret = ((cprice - pprice) / pprice) * 100.0

                # =========================================================
                # 🚨 손절 조건 검사 (Hard Stop / Soft Stop)
                # =========================================================
                
                # 1-A. 하드 스탑 (조건 불문 즉시 매도)
                if current_ret <= hard_stop_pct:
                    log_to_all(COL_SUMM, f"🚨 [HARD_STOP] {ticker} 하드스탑 도달 ({current_ret:.2f}% <= {hard_stop_pct}%) → 즉시 긴급 매도!")
                    
                    # 💡 [수정] current_ret 전달
                    _execute_stop_loss_order(ticker, qty, bal_mode, max_daily_loss, current_ret=current_ret)
                    
                    # 쿨다운 등록
                    with STATE_LOCK:
                        if 'STOP_LOSS_COOLDOWN_DICT' not in globals():
                            STOP_LOSS_COOLDOWN_DICT = {}
                        STOP_LOSS_COOLDOWN_DICT[ticker] = time.time() + cooldown_sec
                    log_to_all(COL_SUMM, f"⏱️ [COOLDOWN] {ticker} 손절 후 {cooldown_sec:.0f}초간 재매수 금지 설정")

                    hold_timers.pop(ticker, None)
                    continue

                # 1-B. 소프트 스탑 (추세 유예)
                if current_ret <= soft_stop_pct:
                    trend_reversal_likely = check_market_trend_reversal(ticker, mode=bal_mode)

                    if trend_reversal_likely:
                        if ticker not in hold_timers:
                            hold_timers[ticker] = time.time()
                            log_to_all(COL_SUMM, f"⏳ [SOFT_STOP_HOLD] {ticker} 소프트스탑 범위({current_ret:.2f}%) 진입 → 매도 유예")

                        elapsed = time.time() - hold_timers[ticker]
                        if elapsed >= hold_time_limit:
                            log_to_all(COL_SUMM, f"⏰ [SOFT_STOP_TIMEOUT] {ticker} 유예시간 초과 → 소프트스탑 매도")
                            
                            # 💡 [수정] current_ret 전달
                            _execute_stop_loss_order(ticker, qty, bal_mode, max_daily_loss, current_ret=current_ret)
                            
                            # 쿨다운 등록
                            with STATE_LOCK:
                                if 'STOP_LOSS_COOLDOWN_DICT' not in globals():
                                    STOP_LOSS_COOLDOWN_DICT = {}
                                STOP_LOSS_COOLDOWN_DICT[ticker] = time.time() + cooldown_sec
                            log_to_all(COL_SUMM, f"⏱️ [COOLDOWN] {ticker} 손절 후 {cooldown_sec:.0f}초간 재매수 금지 설정")

                            hold_timers.pop(ticker, None)
                    else:
                        log_to_all(COL_SUMM, f"📉 [SOFT_STOP] {ticker} 소프트스탑 도달({current_ret:.2f}%) 및 추세 악화 → 매도")
                        
                        # 💡 [수정] current_ret 전달
                        _execute_stop_loss_order(ticker, qty, bal_mode, max_daily_loss, current_ret=current_ret)
                        
                        # 쿨다운 등록
                        with STATE_LOCK:
                            if 'STOP_LOSS_COOLDOWN_DICT' not in globals():
                                STOP_LOSS_COOLDOWN_DICT = {}
                            STOP_LOSS_COOLDOWN_DICT[ticker] = time.time() + cooldown_sec
                        log_to_all(COL_SUMM, f"⏱️ [COOLDOWN] {ticker} 손절 후 {cooldown_sec:.0f}초간 재매수 금지 설정")

                        hold_timers.pop(ticker, None)
                    continue
                else:
                    hold_timers.pop(ticker, None)

        except Exception as e:
            log_to_file(f"❌ [MONITOR] 리스크 감시 스레드 예외 발생: {e}\n{traceback.format_exc()}")

        time.sleep(5)

# ==============================================================================

def _execute_stop_loss_order(ticker, qty, bal_mode, max_daily_loss, current_ret=0.0):
    """손절 주문 실행 및 전역 상태(원자적 변경) 헬퍼 함수 (당일 누적 손실률 % 방어 포함)"""
    global TODAY_LOSS_COUNT, CONSECUTIVE_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, BALANCE_REFRESH_REQUESTED, STOP_LOSS_IN_PROGRESS, TODAY_CUMULATIVE_LOSS_PCT

    # ------------------------------------------------------------- 
    # 💡 [핵심 차단] 관망 모드일 경우 손절 처리(카운트/셧다운) 전면 차단
    # -------------------------------------------------------------
    raw_obs = LIVE_CONFIG.get("OBSERVATION_MODE", LIVE_CONFIG.get("ObservationMode", False))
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
    global IS_ENGINE_RUNNING, OBSERVATION_MODE, TRADING_SHUTDOWN_TODAY, TODAY_LOSS_COUNT, LIVE_CONFIG
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV
    global MANUAL_PROTECTED_TICKERS
    global STOP_LOSS_COOLDOWN_UNTIL
    global TODAY_TRADE_COUNT, hold_timers
    global BUY_DISABLED  # 💡 [추가] 매수 차단 전역 변수

    parts = text.strip().split()
    if not parts:
        return
    cmd = parts[0].lower()

    log_to_file(f"📥 [TELEGRAM] 명령 수신: {text}")

    # 구글 시트 자동 동기화
    try:
        sync_sheet_settings()
        log_to_file("🔄 [TELEGRAM] 메시지 수신에 따른 구글 시트 자동 동기화 완료")
    except Exception as e:
        log_to_file(f"⚠️ [TELEGRAM] 메시지 수신 자동 구글 싱크 중 오류 발생: {e}")

    # 현재 적용 중인 시장 모드 확인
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
            "• /mode kor / /mode usa / /mode auto : 매매 시장 모드 변경\n"
            "• /stop : 자동 매매 전체 즉시 중지 (매수/매도 모두 정지)\n"
            "• /stop2 : 신규 매수만 중지 (기존 포지션 매도는 정상 실행)\n"
            "• /start : 매매 엔진 재개, 매수 금지 해제 및 셧다운 해제\n"
            "• /buy lev / /buy inv : 대표 종목 최대(MAX) 매수\n"
            "• /buy [종목] [수량/max] : 지정 종목 수동 매수\n"
            "• /sell : 현재 모드 보유 종목 전량 매도 (모두 팔기)\n"
            "• /sell lev / /sell inv : 대표 종목 전량 매도\n"
            "• /sell [종목] [수량/max] : 지정 종목 수동 매도"
        )
        send_telegram_message(msg)

    # --------------------------------------------------------------------------
    # 🔄 시스템 변수 및 상태 초기화 (/reset, /리셋)
    # --------------------------------------------------------------------------
    elif cmd in ["/reset", "/리셋"]:
        TRADING_SHUTDOWN_TODAY = False
        BUY_DISABLED = False  # 💡 매수 차단 해제
        TODAY_LOSS_COUNT = 0
        TODAY_TRADE_COUNT = 0
        STOP_LOSS_COOLDOWN_UNTIL = 0

        if 'MANUAL_PROTECTED_TICKERS' in globals() and isinstance(MANUAL_PROTECTED_TICKERS, set):
            MANUAL_PROTECTED_TICKERS.clear()

        if 'hold_timers' in globals() and isinstance(hold_timers, dict):
            hold_timers.clear()

        try:
            account_balance(mode="ALL", force=True)
        except Exception:
            pass

        log_to_file("🔄 [RESET] 텔레그램 명령으로 당일 매매/손절/매수금지 상태 및 시스템 변수 초기화 완료")
        send_telegram_message(
            "🔄 시스템 상태 및 내부 변수가 초기화되었습니다.\n\n"
            "• 당일 셧다운: 🟢 정상 (해제)\n"
            "• 매수 상태: 🟢 정상 (매수 허용)\n"
            "• 당일 손절 횟수: 0 회\n"
            "• 당일 매매 횟수: 0 회\n"
            "• 손절 유예/쿨다운: 초기화 완료\n"
            "• 수동 매수 보호 종목: 초기화 완료"
        )

    # --------------------------------------------------------------------------
    # 🔄 수동 구글 시트 동기화 (/sync, /싱크)
    # --------------------------------------------------------------------------
    elif cmd in ["/sync", "/싱크", "/sheet"]:
        send_telegram_message("🔄 구글 시트 설정 동기화를 시작합니다...")
        try:
            res = sync_sheet_settings()
            if isinstance(res, (dict, list)):
                sync_msg = "✅ 구글 시트 동기화 완료!\n\n"
                if isinstance(res, dict):
                    for k, v in res.items():
                        sync_msg += f"• {k}: {v}\n"
                else:
                    for item in res:
                        sync_msg += f"• {item}\n"
            elif res:
                sync_msg = f"✅ 구글 시트 동기화 완료!\n{res}"
            else:
                sync_msg = "✅ 구글 시트 설정값 동기화가 완료되었습니다."
            
            send_telegram_message(sync_msg)
        except Exception as e:
            send_telegram_message(f"❌ 구글 시트 동기화 실패:\n<code>{e}</code>")

    # --------------------------------------------------------------------------
    # 📊 시스템 상태 보고 (/status, /상태)
    # --------------------------------------------------------------------------
    elif cmd in ["/status", "/상태"]:
        current_mode = CURRENT_MODE

        k_tot, k_cash, k_hold, u_tot, u_cash, u_hold = (
            account_balance(mode="ALL", force=True)
        )

        def _fmt_holdings(holdings, currency_prefix=""):
            lines = []
            for tk, data in holdings.items():
                lines.append(
                    f"   └ {tk}: {data['qty']}주 "
                    f"(평단: {currency_prefix}{data['avg_price']:,.2f})"
                )
            return "\n".join(lines) if lines else "   └ 보유 종목 없음"

        k_h = _fmt_holdings(k_hold, "₩")
        u_h = _fmt_holdings(u_hold, "$")

        # 매수 동작 상태 문자열 생성
        if not IS_ENGINE_RUNNING:
            buy_status_str = "🔴 전체 정지 (/stop)"
        elif BUY_DISABLED:
            buy_status_str = "🟠 매수 금지 중 (/stop2)"
        else:
            buy_status_str = "🟢 정상 작동"

        msg = (
            f"📊 WaveEngine 시스템 상태 보고\n\n"
            f"• 매매 모드: {current_mode}\n"
            f"• 엔진 상태: "
            f"{'🟢 가동 중' if IS_ENGINE_RUNNING else '🔴 일시 정지'}\n"
            f"• 매수 상태: {buy_status_str}\n"  # 💡 [추가] 매수 동작 상태 표시
            f"• 장세 타입: "
            f"{'🔄 SIDEWAYS' if LIVE_CONFIG.get('CURRENT_RESOLVED_MARKET_TYPE') == 'SIDEWAYS' else '🚀 TREND'}\n"
            f"• 당일 셧다운: "
            f"{'🔴 발동됨 (매매불가)' if TRADING_SHUTDOWN_TODAY else '🟢 정상'}\n\n"
            f"🇰🇷 국내 (KOR)\n"
            f"• 관망 모드: "
            f"{'🟢 On' if OBSERVATION_MODE else '🔴 Off'}\n"
            f"• 총 평가금: ₩{k_tot:,.0f}\n"
            f"• 예수금: ₩{k_cash:,.0f}\n"
            f"• 보유:\n{k_h}\n\n"
            f"🇺🇸 해외 (USA)\n"
            f"• 총 평가금: ${u_tot:,.2f}\n"
            f"• 외화 예수금: ${u_cash:,.2f}\n"
            f"• 보유:\n{u_h}\n\n"
            f"• 당일 매매 횟수: {TODAY_TRADE_COUNT} 회\n"
            f"• 당일 손절 횟수: {TODAY_LOSS_COUNT} 회"
        )

        if 'hold_timers' in globals() and hold_timers:
            msg += "\n\n⏳ 손절 유예 감시 중\n"
            now_ts = time.time()
            for tk, start_ts in hold_timers.items():
                elapsed = int(now_ts - start_ts)
                remains = max(0, 60 - elapsed)
                msg += f"• {tk}: {elapsed}초 경과 (남은 유예: {remains}초)\n"

        send_telegram_message(msg)

    elif cmd == "/mode":
        if len(parts) > 1:
            target_mode = parts[1].upper()
            
            if target_mode in ["KOR", "USA", "WAIT"]:
                LIVE_CONFIG["RAW_CURRENT_MODE"] = target_mode
                LIVE_CONFIG["CURRENT_MODE"] = target_mode
                
                update_hybrid_market_mode()

                log_to_file(
                    f"🔄 [MODE] 사용자 명령어에 의해 매매 모드가 {target_mode}로 변경되었습니다. "
                    f"(LEV: {CURRENT_LEV} / INV: {CURRENT_INV})"
                )
                send_telegram_message(
                    f"✅ 매매 모드가 수동 [{target_mode}] 모드로 변경되었습니다.\n"
                    f"• Target LEV: {CURRENT_LEV}\n"
                    f"• Target INV: {CURRENT_INV}"
                )

            elif target_mode == "AUTO":
                LIVE_CONFIG["RAW_CURRENT_MODE"] = "AUTO"
                update_hybrid_market_mode()

                log_to_file(f"🔄 [MODE] 사용자 명령어에 의해 매매 모드가 AUTO(자동)로 전환되었습니다. (현재: {CURRENT_MODE})")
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
            send_telegram_message(
                f"ℹ️ 현재 실행 모드: {CURRENT_MODE}\n"
                f"• 원본 설정 모드: {raw_m}"
            )

    # --------------------------------------------------------------------------
    # ⛔ 엔진 및 매수 제어 명령어 (/stop, /stop2, /start)
    # --------------------------------------------------------------------------
    elif cmd in ["/stop", "/중지"]:
        IS_ENGINE_RUNNING = False
        log_to_file("⛔ [ENGINE] 텔레그램 명령으로 자동 매매 엔진 일시 정지 (매수/매도 전체 중지)")
        send_telegram_message("⛔ 자동 매매 엔진이 일시 정지되었습니다. (매수/매도 전체 중지)")

    elif cmd in ["/stop2", "/매수중지"]:
        BUY_DISABLED = True
        log_to_file("🟠 [ENGINE] 텔레그램 명령으로 신규 자동 매수만 중지 (매도는 정상 작동)")
        send_telegram_message(
            "🟠 신규 자동 매수가 중지되었습니다.\n"
            "<i>※ 기존 보유 종목의 자동 익절/손절/스케줄 매도는 계획대로 계속 작동합니다.</i>"
        )

    elif cmd in ["/start", "/시작"]:
        IS_ENGINE_RUNNING = True
        BUY_DISABLED = False  # 💡 매수 차단 해제
        TRADING_SHUTDOWN_TODAY = False
        TODAY_LOSS_COUNT = 0
        log_to_file("▶️ [ENGINE] 텔레그램 명령으로 매매 엔진 재개, 매수 금지 해제 및 당일 셧다운 해제")
        send_telegram_message("▶️ 자동 매매 엔진 재개, 신규 매수 허용 및 당일 셧다운 상태가 해제되었습니다.")

    # --------------------------------------------------------------------------
    # 🛒 수동 매수 처리 (/buy, /buy lev, /buy inv, /buy SOXL max 등)
    # --------------------------------------------------------------------------
    elif cmd == "/buy":
        STOP_LOSS_COOLDOWN_UNTIL = time.time() + 60
        log_to_file("🛡️ [TELEGRAM] 수동 매수 명령 수신 — 손절 스레드 60초간 유예/일시정지 설정")

        mode = LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE)
        target_lev = USA_LEV if mode == "USA" else KOR_LEV
        target_inv = USA_INV if mode == "USA" else KOR_INV

        if len(parts) < 2:
            send_telegram_message("❌ 사용법: /buy [lev/inv/종목코드] [수량 또는 max]\n(예: /buy lev, /buy SOXL max)")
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
                
                res = execute_order(ticker, "BUY", qty, order_price=order_price, is_manual=True)
                
                if res:
                    MANUAL_PROTECTED_TICKERS.add(ticker)
                    send_telegram_message(f"🛒 [{ticker}] {qty}주 매수 성공 (🛡️ 자동 손절 제외/보호 적용)")
                else:
                    send_telegram_message(f"🛒 [{ticker}] {qty}주 매수 요청: ❌ 실패")
            else:
                send_telegram_message(f"❌ [{ticker}] 매수 수량은 0보다 커야 합니다.")

    # --------------------------------------------------------------------------
    # 💰 수동 매도 처리 (/sell)
    # --------------------------------------------------------------------------
    elif cmd == "/sell":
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
                    
                    res = execute_order(ticker, "SELL", sell_qty, order_price=order_price)
                    send_telegram_message(
                        f"💰 [{ticker}] {sell_qty}주 매도: {'✅ 성공' if res else '❌ 실패'}"
                    )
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
            
            res = execute_order(ticker, "SELL", sell_qty, order_price=order_price)
            send_telegram_message(f"💰 [{ticker}] {sell_qty}주 수동 매도 요청: {'✅ 성공' if res else '❌ 실패'}")
        else:
            send_telegram_message(f"❌ [{ticker}] 매도 수량이 올바르지 않습니다.")

    else:
        if cmd.startswith("/"):
            send_telegram_message(
                f"❌ 알 수 없는 명령어입니다: <code>{cmd}</code>\n\n"
                f"💡 사용 가능한 명령어를 확인하려면 /help 또는 /도움말을 입력하세요."
            )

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

            # 1. [한국장 리셋] 매일 08:30 KST
            if now_kr.hour == 8 and now_kr.minute == 30 and not kr_reset_done_today:
                log_to_all(COL_SUMM, "🇰🇷 [SYSTEM] 한국장 개시 전 일일 변수 초기화를 진행합니다.")
                reset_daily_variables()
                sync_sheet_settings()
                kr_reset_done_today = True

            # 2. [미국장 리셋] 뉴욕 시각 04:00 AM (프리마켓 개장 시각)
            if now_ny.hour == 4 and now_ny.minute == 0 and not us_reset_done_today:
                log_to_all(COL_SUMM, f"🇺🇸 [SYSTEM] 미국 프리마켓 개장 시각(KST {now_kr.strftime('%H:%M')}) 맞춤 일일 변수 초기화를 진행합니다.")
                reset_daily_variables()
                sync_sheet_settings()
                us_reset_done_today = True

        except Exception as e:
            log_to_file(f"❌ [MAIN LOOP ERROR] {e}")

        time.sleep(1)