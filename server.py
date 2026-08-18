# -*- coding: utf-8 -*-
# server.py - KOR / USA Unified Trading System with Full Telegram Bot, Emoji Logs & Google Sheets (SETTING/TRADING)
#
VERSION = "v25.0.2 - KOR/USA Unified Quant Engine + samsung logic added"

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

print("\n\n\n\n\n\n\n\n\n\n\n")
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

FORCE_RUN_OUTSIDE_MARKET = False  # 테스트 시 True. but 구글 setting 시트에서 변경 할 것..

# 매매 타겟 종목
KOR_LEV, KOR_INV = "069500", "114800"
USA_LEV, USA_INV = "TQQQ", "SQQQ"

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

spreadsheet = None

LIVE_CONFIG = {
    "HARD_STOP_PERCENT": 1.0,
    "MAX_DAILY_TRADES": 100,
    "RESERVE_CASH": 0.0,
    "MAX_CONSECUTIVE_LOSS": 3,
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

# KIS 실전 REST API 권장 최소 간격
# 0.05초 = 이론상 초당 20건
# 안전 여유를 두어 0.06초 = 이론상 초당 약 16.6건
# KIS_MIN_REQUEST_INTERVAL = 0.06
KIS_MIN_REQUEST_INTERVAL = 0.15

# 마지막 KIS REST API 호출 시각
KIS_LAST_REQUEST_TIME = 0.0

# 호출 통계
KIS_REQUEST_COUNT = 0
KIS_LAST_REQUEST_TS = 0.0

# 손절 스레드 잔고 즉시 갱신 요청 플래그
BALANCE_REFRESH_REQUESTED = True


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
    """텔레그램 메시지 발송"""
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/sendMessage"
    try:
        requests.post(url, json={"chat_id": CONFIG['CHAT_ID'], "text": msg, "parse_mode": "HTML"}, timeout=5)

    except Exception as e:
        log_to_file(f"❌ [TELEGRAM] 발송 실패 예외: {e}")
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

def sync_sheet_settings():
    """구글 시트 'SETTING' 탭 (가로 헤더 형태)에서 실시간 파라미터 동기화 (초단타 최적화 버전)"""
    global LAST_SHEET_LOAD_TIME, LIVE_CONFIG, FORCE_RUN_OUTSIDE_MARKET
    now = time.time()

    # 60초 주기 체크
    if now - LAST_SHEET_LOAD_TIME < 60:
        return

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
        if "TAKE_PROFIT_PERCENT" in row:
            val = abs(parse_num(row["TAKE_PROFIT_PERCENT"], 0.4))
            if LIVE_CONFIG.get("TAKE_PROFIT_PERCENT") != val:
                LIVE_CONFIG["TAKE_PROFIT_PERCENT"] = val
                updated_keys.append(f"TakeProfit={val}%")

        # 4. TRAILING_START_PERCENT & TRAILING_STOP_PERCENT (트레일링스탑)
        if "TRAILING_START_PERCENT" in row:
            val = abs(parse_num(row["TRAILING_START_PERCENT"], 0.25))
            if LIVE_CONFIG.get("TRAILING_START_PERCENT") != val:
                LIVE_CONFIG["TRAILING_START_PERCENT"] = val
                updated_keys.append(f"TrailingStart={val}%")

        if "TRAILING_STOP_PERCENT" in row :
            col_name = "TRAILING_STOP_PERCENT" in row
            val = abs(parse_num(row[col_name], 0.1))
            if LIVE_CONFIG.get("TRAILING_STOP_PERCENT") != val:
                LIVE_CONFIG["TRAILING_STOP_PERCENT"] = val
                updated_keys.append(f"TrailingDrop={val}%")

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
        if "LONG_COOLDOWN_SEC" in row:
            val = float(parse_num(row["LONG_COOLDOWN_SEC"], 1800))
            if LIVE_CONFIG.get("LONG_COOLDOWN_SEC") != val:
                LIVE_CONFIG["LONG_COOLDOWN_SEC"] = val
                updated_keys.append(f"LongCooldown={val}s")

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
                LIVE_CONFIG["CURRENT_LEV"] = "TQQQ"
                LIVE_CONFIG["CURRENT_INV"] = "SQQQ"
            elif active_mode == "KOR":
                LIVE_CONFIG["CURRENT_LEV"] = "069500"
                LIVE_CONFIG["CURRENT_INV"] = "114800"

        # 10. FORCE_RUN_OUTSIDE_MARKET (장외 실행 여부)
        if "FORCE_RUN_OUTSIDE_MARKET" in row:
            val = parse_bool(row["FORCE_RUN_OUTSIDE_MARKET"], default=False)
            FORCE_RUN_OUTSIDE_MARKET = val
            if LIVE_CONFIG.get("FORCE_RUN_OUTSIDE_MARKET") != val:
                LIVE_CONFIG["FORCE_RUN_OUTSIDE_MARKET"] = val
                updated_keys.append(f"ForceRun={val}")

        LAST_SHEET_LOAD_TIME = now

        # 로그 출력
        if updated_keys:
            log_to_file(f"🔄 [SETTING] 시트 설정 변경 반영됨: {', '.join(updated_keys)}")

    except Exception as err:
        log_to_all(
            COL_SUMM,
            f"⚠️ [SETTING] 'SETTING' 탭 불러오기 실패 (기존 설정 유지): {err}")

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

            new_row_data[14] = ""  # O열 초기화
            new_row_data[0] = str(time_stamp)
            new_row_data[1] = LIVE_CONFIG.get("MARKET_STATE", "SIMPLE")
            new_row_data[2] = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")

            new_row_data[3] = LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 0.5)
            new_row_data[4] = LIVE_CONFIG.get("TRAILING_START_PERCENT", 0.1)
            new_row_data[5] = LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.1)
            new_row_data[6] = LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.0)

            new_row_data[7] = LIVE_CONFIG.get("MIN_TREND_PERCENT", 1.0)
            new_row_data[8] = LIVE_CONFIG.get("MIN_TREND_PERCENT_USA", 2.0)
            new_row_data[9] = LIVE_CONFIG.get("MAX_DAILY_TRADES", 100)

            new_row_data[10] = LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 5)
            new_row_data[11] = LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 180)
            new_row_data[12] = LIVE_CONFIG.get("LONG_COOLDOWN_SEC", 1800)
            new_row_data[13] = LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5)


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
    한국투자증권 REST API 공통 호출 함수.

    모든 KIS REST API 요청은 이 함수를 통과합니다.

    기능:
    1. 여러 스레드의 KIS API 호출 직렬화
    2. 호출 간 최소 0.06초 간격 확보
    3. 전체 호출 횟수 통계
    4. 호출 로그/디버깅 기반 제공

    주의:
    - 자동 retry를 하지 않습니다.
    - retry를 자동으로 넣으면 유량 제한을 오히려 악화시킬 수 있습니다.
    """
    global KIS_LAST_REQUEST_TIME
    global KIS_REQUEST_COUNT
    global KIS_LAST_REQUEST_TS

    method = method.upper()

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

            elapsed_ms = (time.monotonic() - request_start) * 1000

            # log_to_file(
            #     f"📡 [KIS API] {method} {url} "
            #     f"status={response.status_code} "
            #     f"elapsed={elapsed_ms:.0f}ms "
            #     f"count={KIS_REQUEST_COUNT}"
            # )

            # KIS 유량 초과/접근 거부 감시
            if response.status_code == 403:
                log_to_file(
                    "🚨 [KIS API] HTTP 403 발생 - "
                    "유량 제한 또는 접근 거부 여부를 확인하세요."
                )

            return response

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
                log_to_all(
                    COL_SUMM,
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
                log_to_all(
                    COL_SUMM,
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
            # 국장/미장에 맞춰 필드값 추출
            raw_val = out.get("stck_prpr") if mode == "KOR" else out.get("last")
            
            # ★ 방어 2: 빈 문자열(''), None, 쉼표(,) 예외 처리 및 안전한 float 변환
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
def fetch_usa_ask_price(ticker):
    """
    한투 해외주식 현재가 호가 API를 이용해
    미국주식 매도 1호가(ASK1)를 조회한다.

    웹소켓 사용 안 함.
    REST API만 사용.
    """

    ticker = str(ticker).upper().strip()

    if not ticker or ticker.isdigit():
        return 0.0

    # 현재 프로그램의 거래소 구분과 동일하게 사용
    excd = "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"

    headers = build_headers("HHDFS00000300")

    if not headers:
        return 0.0

    url = (
        f"{CONFIG['URL_BASE']}"
        "/uapi/overseas-price/v1/quotations/"
        "inquire-asking-price"
    )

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
                f"⚠️ [ASK] {ticker} "
                f"호가 조회 실패: {res.get('msg1')}"
            )
            return 0.0

        output = res.get("output1") or {}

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
def fetch_market_dataframe(ticker, mode="KOR"):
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

    else:  # USA Virtual DataFrame
        # 미국 모드인데 한국 종목(숫자로만 된 종목코드)이 넘어왔거나 잘못된 티커면 차단
        if not ticker or ticker.isdigit():
            return pd.DataFrame()

        price = fetch_current_price(ticker, mode="USA")
        if price <= 0:
            return pd.DataFrame()

        USA_PRICE_BUFFER.setdefault(ticker, [])
        now = datetime.now()
        minute_key = now.strftime("%Y%m%d%H%M")

        if USA_PRICE_BUFFER[ticker]:
            last = USA_PRICE_BUFFER[ticker][-1]
            if (last["stck_bsop_date"] + last["stck_cntg_hour"][:4]) == minute_key:
                return pd.DataFrame(USA_PRICE_BUFFER[ticker])

        USA_PRICE_BUFFER[ticker].append({
            "stck_bsop_date": now.strftime("%Y%m%d"),
            "stck_cntg_hour": now.strftime("%H%M00"),
            "stck_prpr": price
        })
        if len(USA_PRICE_BUFFER[ticker]) > MAX_BUFFER_LEN:
            USA_PRICE_BUFFER[ticker].pop(0)

        return pd.DataFrame(USA_PRICE_BUFFER[ticker])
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

def execute_order(ticker, side, qty, order_price=None):
    """국내/미국 매수/매도 통합 주문 실행 (주문 락으로 스레드 경쟁 방지 + 유량 초과 자동 재시도 적용)"""
    global TODAY_TRADE_COUNT, LAST_ORDER_TIMESTAMP
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_UNTIL
    global BALANCE_REFRESH_REQUESTED

    if not qty or int(qty) <= 0:
        log_to_file(
            f"⚠️ [EXECUTE] 수량 미달로 주문 취소: "
            f"{ticker} ({qty}주)"
        )
        return False

    qty = int(qty)

    # --------------------------------------------------------------------------
    # 손절 진행 중 또는 쿨다운 중에는 신규 매수 차단
    # --------------------------------------------------------------------------
    if side == "BUY":

        if STOP_LOSS_IN_PROGRESS:
            log_to_file(
                f"🛑 [EXECUTE] 손절 진행 중 — "
                f"매수 차단: {ticker}"
            )
            return False

        if time.time() < STOP_LOSS_COOLDOWN_UNTIL:
            remain = int(
                STOP_LOSS_COOLDOWN_UNTIL - time.time()
            )

            log_to_file(
                f"🛑 [EXECUTE] 손절 쿨다운 "
                f"{remain}s 남음 — "
                f"매수 차단: {ticker}"
            )
            return False

    is_usa = ticker in (USA_LEV, USA_INV)

    max_day_tr = int(
        LIVE_CONFIG.get(
            "MAX_DAILY_TRADES",
            100
        )
    )

    # --------------------------------------------------------------------------
    # 매수 사전 조건
    # --------------------------------------------------------------------------
    if side == "BUY":

        if TRADING_SHUTDOWN_TODAY:
            log_to_file(
                f"🛑 [EXECUTE] 당일 셧다운 상태로 "
                f"매수 불가: {ticker}"
            )
            return False

        if (
            not is_usa
            and datetime.now().time() >= dtime(15, 20)
            and not FORCE_RUN_OUTSIDE_MARKET
        ):
            log_to_file(
                "⏳ [EXECUTE] 장 마감 직전"
                "(15:20 이후) 매수 제한"
            )
            return False

        if TODAY_TRADE_COUNT >= max_day_tr:
            log_to_file(
                f"🛑 [EXECUTE] 당일 최대 거래 횟수 초과 "
                f"({TODAY_TRADE_COUNT}/{max_day_tr})"
            )
            return False

    # ==========================================================================
    # 주문 락
    # ==========================================================================
    if not ORDER_LOCK.acquire(timeout=10):

        log_to_all(
            COL_SUMM,            
            f"⚠️ [EXECUTE] 주문 락 획득 실패(timeout): "
            f"{ticker} {side}"
        )

        return False

    try:

        # ----------------------------------------------------------------------
        # 락 획득 후 매수 조건 재검사
        # ----------------------------------------------------------------------
        if side == "BUY":

            if (
                STOP_LOSS_IN_PROGRESS
                or time.time() < STOP_LOSS_COOLDOWN_UNTIL
            ):
                log_to_file(
                    f"🛑 [EXECUTE] 락 획득 후 재검사 "
                    f"— 매수 차단: {ticker}"
                )
                return False

        # ==========================================================================
        # FORCE_RUN_OUTSIDE_MARKET 테스트
        # ==========================================================================
        if FORCE_RUN_OUTSIDE_MARKET:

            TODAY_TRADE_COUNT += 1
            LAST_ORDER_TIMESTAMP = time.time()

            LIVE_CONFIG["LAST_ORDER_TIME"] = (
                LAST_ORDER_TIMESTAMP
            )

            LIVE_CONFIG["CURRENT_POSITION"] = (
                "BULLISH"
                if (
                    side == "BUY"
                    and ticker in (KOR_LEV, USA_LEV)
                )
                else
                "BEARISH"
                if (
                    side == "BUY"
                    and ticker in (KOR_INV, USA_INV)
                )
                else
                "NEUTRAL"
            )

            # --------------------------------------------------------------
            # 테스트 주문도 잔고 갱신 요청
            # --------------------------------------------------------------
            BALANCE_REFRESH_REQUESTED = True

            side_kor = (
                "🟢▶️ [TEST] 가상 매수"
                if side == "BUY"
                else
                "🔴◀️ [TEST] 가상 매도"
            )

            log_to_all(
                COL_SUMM,
                f"{side_kor} 성공 (장외 테스트): "
                f"{ticker} ({qty}주)"
            )

            return True

        # ==========================================================================
        # 실시간 주문 준비
        # ==========================================================================
        TODAY_TRADE_COUNT += 1

        if not is_usa:

            # ==================================================================
            # 국내주식
            # ==================================================================
            url = (
                f"{CONFIG['URL_BASE']}"
                f"/uapi/domestic-stock/v1/trading/order-cash"
            )

            tr_id = (
                "TTTC0802U"
                if side == "BUY"
                else
                "TTTC0801U"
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

        else:

            # ==================================================================
            # 미국주식
            # ==================================================================
            url = (
                f"{CONFIG['URL_BASE']}"
                f"/uapi/overseas-stock/v1/trading/order"
            )

            tr_id = (
                "TTTT1002U"
                if side == "BUY"
                else
                "TTTT1006U"
            )

            exchange = (
                "AMEX"
                if ticker in ("SOXL", "SOXS")
                else
                "NASD"
            )

            if (
                order_price is not None
                and order_price > 0
            ):

                price = float(order_price)

            elif side == "BUY":

                price = fetch_usa_ask_price(ticker)

                if price <= 0:

                    log_to_all(
                        COL_SUMM,                        
                        f"❌ [EXECUTE] {ticker} "
                        f"Ask 1호가 조회 실패 → "
                        f"미국주식 매수 취소"
                    )

                    TODAY_TRADE_COUNT = max(
                        0,
                        TODAY_TRADE_COUNT - 1
                    )

                    return False

                log_to_file(
                    f"🎯 [EXECUTE] 미국 BUY "
                    f"{ticker} → Ask 1호가 "
                    f"${price:.2f} 지정가 주문"
                )

            else:

                price = fetch_current_price(
                    ticker,
                    mode="USA"
                )

            if price <= 0:

                log_to_all(
                    COL_SUMM,                    
                    f"❌ [EXECUTE] 시세 조회 실패로 "
                    f"미국주식 주문 취소: {ticker}"
                )

                TODAY_TRADE_COUNT = max(
                    0,
                    TODAY_TRADE_COUNT - 1
                )

                return False

            data = {
                "CANO": CONFIG.get("CANO"),
                "ACNT_PRDT_CD": CONFIG.get(
                    "ACNT_CD",
                    "01"
                ),
                "OVRS_EXCG_CD": exchange,
                "PDNO": ticker,
                "ORD_QTY": str(qty),
                "OVRS_ORD_UNPR": f"{price:.2f}",
                "ORD_SVR_DVSN_CD": "0",
                "ORD_DVSN": "00",
            }

        # ==========================================================================
        # 주문 실행 (유량 초과시 최대 3회 재시도 적용)
        # ==========================================================================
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

                    LAST_ORDER_TIMESTAMP = time.time()

                    LIVE_CONFIG["LAST_ORDER_TIME"] = (
                        LAST_ORDER_TIMESTAMP
                    )

                    LIVE_CONFIG["CURRENT_POSITION"] = (
                        "BULLISH"
                        if (
                            side == "BUY"
                            and ticker in (KOR_LEV, USA_LEV)
                        )
                        else
                        "BEARISH"
                        if (
                            side == "BUY"
                            and ticker in (KOR_INV, USA_INV)
                        )
                        else
                        "NEUTRAL"
                    )

                    BALANCE_REFRESH_REQUESTED = True

                    side_kor = (
                        "🟢▶️ 매수"
                        if side == "BUY"
                        else
                        "🔴◀️ 매도"
                    )

                    log_to_all(
                        COL_SUMM,
                        f"{side_kor} 성공: "
                        f"{ticker} ({qty}주)"
                    )

                    return True

                else:

                    msg = res.get("msg1", "")
                    log_to_all(
                        COL_SUMM,
                        f"❌ [ORDER_FAIL] "
                        f"주문 전송 실패 ({ticker}) ({attempt}/{max_retries}차): "
                        f"{msg}"
                    )

                    # 초당 유량 제한 에러인 경우 0.5초 대기 후 재시도
                    if ("초당" in msg or "유량" in msg or "건수" in msg) and attempt < max_retries:
                        time.sleep(0.5)
                        continue
                    else:
                        break  # 잔고 부족, 장 마감 등 일반 에러는 즉시 중단

            except Exception as e:

                log_to_file(
                    f"❌ [ORDER_EXCEPT] "
                    f"주문 실행 예외 ({ticker}) ({attempt}/{max_retries}차): {e}"
                )

                if attempt < max_retries:
                    time.sleep(0.5)
                    continue
                else:
                    break

        # 모든 재시도 실패 시 일일 거래 횟수 차감
        TODAY_TRADE_COUNT = max(
            0,
            TODAY_TRADE_COUNT - 1
        )
        return False

    finally:
        ORDER_LOCK.release()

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
# =============================================================================
def master_quant_engine(df: pd.DataFrame) -> dict:
    """
    1분 변동폭 감지 + 추세선/지점 필터 결합 엔진
    """
    # 구글 시트 파라미터 동기화
    sync_sheet_settings()

    if df is None or len(df) < 2:
        return {
            "MARKET_STATE": "SIMPLE",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ 데이터 부족 (최소 2봉 필요)"
        }

    # 종가 컬럼 탐색
    price_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
    if not price_col:
        return {
            "MARKET_STATE": "SIMPLE",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ 종가 컬럼 없음"
        }

    closes = pd.to_numeric(df[price_col], errors="coerce").dropna()
    if len(closes) < 2:
        return {
            "MARKET_STATE": "SIMPLE",
            "TREND_DIRECTION": "NEUTRAL",
            "REASON": "⚠️ 종가 데이터 부족"
        }

    market_mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")

    # 슬리피지 및 수수료를 넘어서는 최소 진입 변동폭 (%) - 기본 0.10% / USA 0.20%
    if market_mode == "USA":
        min_pct = float(LIVE_CONFIG.get("MIN_TREND_PERCENT_USA", LIVE_CONFIG.get("MIN_TREND_PERCENT", 0.20)))
    else:
        min_pct = float(LIVE_CONFIG.get("MIN_TREND_PERCENT", 0.10))

    c_now = float(closes.iloc[-1])   # 현재가
    c_prev = float(closes.iloc[-2])  # 1분 전 종가

    # 1분간 변동률 (%)
    change_pct = ((c_now - c_prev) / c_prev) * 100.0

    # Step 2: 추세선 지지 및 지지선 이탈 여부 계산
    trend_state = check_trendline_and_break(df, price_col)

    # -------------------------------------------------------------
    # 🎯 하이브리드 판단 (1분 변동률 + 추세선 필터)
    # -------------------------------------------------------------
    
    # 1. 상승 돌파 (BULLISH): 1분 변동률 조건 만족 + (추세선 지지선 유지 중일 때만)
    if change_pct >= min_pct:
        if trend_state in ("ABOVE_TREND", "UNKNOWN"):
            signal = "BULLISH"
            reason = f"🚀 [{market_mode}] +{change_pct:.2f}% 상승 + 추세선 지지 (즉시 매수)"
        else:
            signal = "NEUTRAL"
            reason = f"⚠️ [{market_mode}] +{change_pct:.2f}% 상승했으나 지지선 불안정/저항 구간 (관망)"

    # 2. 하락 스위칭 (BEARISH): 1분 급락 발생 OR 지지선 하향 이탈 시
    elif change_pct <= -min_pct or trend_state == "BREAK_BELOW":
        signal = "BEARISH"
        if trend_state == "BREAK_BELOW" and change_pct > -min_pct:
            reason = f"📉 [{market_mode}] 추세 지지선 하향 이탈 감지 (스위칭/매도)"
        else:
            reason = f"💧 [{market_mode}] {change_pct:.2f}% 하락 (슬리피지 이상 하락 -> 즉시 스위칭/매도)"

    # 3. 중립 (NEUTRAL): 변동폭 미미함
    else:
        signal = "NEUTRAL"
        reason = f"➡️ [{market_mode}] 변동폭 소소함 ({change_pct:.2f}% / 관망)"

    LIVE_CONFIG["MARKET_STATE"] = f"SIMPLE_{market_mode}"
    LIVE_CONFIG["TREND_DIRECTION"] = signal

    return {
        "MARKET_STATE": f"SIMPLE_{market_mode}",
        "TREND_DIRECTION": signal,
        "REASON": reason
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
    잔고가 0주가 될 때까지 최대 5회 반복 재시도합니다.
    """
    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV

    log_to_all(COL_SUMM, f"🚨 [MARKET_CLOSE] 장마감 강제 청산 프로세스 개시 ({mode})")

    max_attempts = 5
    for attempt in range(1, max_attempts + 1):
        # 실시간 계좌 잔고 강제 조회
        _, _, holdings = account_balance(mode=mode, force=True)

        lev_qty = float(holdings.get(target_lev, {}).get("qty", 0) or 0)
        inv_qty = float(holdings.get(target_inv, {}).get("qty", 0) or 0)

        lev_qty = int(lev_qty) if mode == "KOR" else lev_qty
        inv_qty = int(inv_qty) if mode == "KOR" else inv_qty

        # 잔고가 모두 청산되었으면 완료 처리
        if lev_qty <= 0 and inv_qty <= 0:
            log_to_all(COL_SUMM, f"✅ [MARKET_CLOSE] 모든 포지션 청산 완료! (잔고: 0주)")
            LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
            return True

        log_to_file(f"⏳ [MARKET_CLOSE {attempt}/{max_attempts}차] 잔고 청산 중... (LEV: {lev_qty}주, INV: {inv_qty}주)")

        # 레버리지 잔고 매도
        if lev_qty > 0:
            execute_order(target_lev, "SELL", lev_qty)
            time.sleep(0.5)

        # 인버스 잔고 매도
        if inv_qty > 0:
            execute_order(target_inv, "SELL", inv_qty)
            time.sleep(0.5)

        time.sleep(1.5)

    log_to_all(
        COL_SUMM, 
        f"❌ [MARKET_CLOSE_FAIL] 장마감 청산 실패! 잔고를 수동 확인하세요.")
    return False

# ==============================================================================
# ----------------------------------------------------------
# 🛒 잔여 예수금 5회 분할 매수 내부 함수
# ----------------------------------------------------------
def execute_split_buy(target_symbol, mode=None, reserve_cash=None):
    """잔여 예수금 최대 5회 분할 매수 (전략/텔레그램 공용)"""

    if mode is None:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = "KOR"

    if reserve_cash is None:
        reserve_cash = (
            LIVE_CONFIG.get("RESERVE_CASH_USD", 0)
            if mode == "USA"
            else LIVE_CONFIG.get("RESERVE_CASH", 0)
        )

    bought_any = False
    for attempt in range(1, 6):
        price = fetch_current_price(target_symbol, mode=mode)
        if not price or price <= 0:
            log_to_all(
                COL_SUMM,
                f"❌ [SPLIT_BUY] {target_symbol} 현재가 조회 실패 ({attempt}차) → 매수 중단")
            break

        buy_qty = get_buy_qty_with_retry(
            target_symbol,
            price,
            mode=mode,
            reserve_cash=reserve_cash,  # ← reserve 아님
            retries=3,
            gap=0.4,
        )

        if buy_qty <= 0:
            if attempt == 1:
                log_to_file(f"⚠️ [SPLIT_BUY] {target_symbol} 매수 가능 수량이 0주 → 매수하지 않습니다.")
            else:
                log_to_file(f"ℹ️ [SPLIT_BUY] {target_symbol} 잔여 예수금 소진 ({attempt-1}차까지)")
            break

        log_to_file(f"📈 [SPLIT_BUY {attempt}/5차] {target_symbol} {buy_qty}주 매수 실행")

        order_price = price if mode == "USA" else None

        if execute_order(target_symbol, "BUY", buy_qty, order_price=order_price):
            bought_any = True
            time.sleep(1.0)
        else:
            log_to_all(
                COL_SUMM,
                f"❌ [SPLIT_BUY {attempt}차] {target_symbol} 매수 주문 실패")
            break

    return bought_any

# ==============================================================================
def execute_decision(signal):
    """
    퀀트 신호에 따른 안전한 스위칭 매매 실행 (5회 분할 매수 적용).

    규칙:
        - NEUTRAL : 보유 유지 (청산하지 않음)
        - BULLISH : 인버스 보유 시 매도 후 레버리지 5회 분할 매수 / 이미 레버리지면 유지
        - BEARISH : 레버리지 보유 시 매도 후 인버스 5회 분할 매수 / 이미 인버스면 유지

    스위칭 지연:
        - 고정 sleep(1.5) 제거
        - 시장별 최소 대기 후 잔고 폴링으로 매도 반영 확인
        - 매수가능수량 0이면 짧게 재시도 및 최대 5회 잔여 예수금 소진 매수
    """

    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_UNTIL

    # 손절 중이거나 쿨다운이면 신규 스위칭/진입 스킵
    if signal in ("BULLISH", "BEARISH"):
        if STOP_LOSS_IN_PROGRESS:
            log_to_file("🛑 [DECISION] 손절 진행 중 — 진입 신호 무시")
            return
        if time.time() < STOP_LOSS_COOLDOWN_UNTIL:
            log_to_file("🛑 [DECISION] 손절 쿨다운 중 — 진입 신호 무시")
            return

    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV

    # 시장별 매도 후 최소 대기 (초)
    base_wait = 0.5 if mode == "KOR" else 1.0

    # 예비금 (시장별)
    reserve = (
        LIVE_CONFIG.get("RESERVE_CASH_USD", 0)
        if mode == "USA"
        else LIVE_CONFIG.get("RESERVE_CASH", 0)
    )

    # ----------------------------------------------------------
    # 잔고는 '보유수량 확인' 용도로만 사용
    # ----------------------------------------------------------
    _, _, holdings = account_balance(mode=mode, force=True)

    raw_lev_qty = float(holdings.get(target_lev, {}).get("qty", 0) or 0)
    raw_inv_qty = float(holdings.get(target_inv, {}).get("qty", 0) or 0)

    # 국장은 정수(주), 미장은 소수점 표기 지원
    lev_qty = int(raw_lev_qty) if mode == "KOR" else raw_lev_qty
    inv_qty = int(raw_inv_qty) if mode == "KOR" else raw_inv_qty

 
    # ----------------------------------------------------------
    # NEUTRAL : 관망 — 보유 유지 (전량 청산 하지 않음)
    # ----------------------------------------------------------
    if signal == "NEUTRAL":
        if lev_qty > 0 or inv_qty > 0:
            log_to_file(
                f"➡️ [DECISION] 관망(NEUTRAL) 신호 — 기존 포지션 유지 "
                f"(LEV: {lev_qty}주, INV: {inv_qty}주)"
            )
        else:
            log_to_file("➡️ [DECISION] 관망(NEUTRAL) 신호 — 포지션 없음 (관망 유지)")
        return

    # ----------------------------------------------------------
    # BULLISH : 상승 — 인버스 → 레버리지 스위칭 / 신규 매수
    # ----------------------------------------------------------
    if signal == "BULLISH":

        # 이미 레버리지 보유 중이면 유지 (로그 명확화)
        if lev_qty > 0:
            log_to_file(
                f"ℹ️ [DECISION] 상승(BULLISH) 신호 수신 — 이미 {target_lev} {lev_qty}주 보유 중 "
                f"(포지션 유지, 추가 매수 스킵)"
            )
            return

        # 반대 포지션(인버스) 청산
        if inv_qty > 0:
            sell_qty = int(inv_qty) if mode == "KOR" else inv_qty
            log_to_file(
                f"🔄 [DECISION] 스위칭 매도: {target_inv} ({sell_qty}주)"
            )
            sell_ok = execute_order(target_inv, "SELL", sell_qty)
            if not sell_ok:
                log_to_all(
                    COL_DECI,
                    f"❌ [DECISION] {target_inv} 매도 실패 → 레버리지 매수를 중단합니다."
                )
                return

            # 최소 대기 + 잔고 반영 폴링
            time.sleep(base_wait)
            if not wait_until_sold(target_inv, mode, timeout=5.0, interval=0.4):
                log_to_file(
                    f"⚠️ [DECISION] {target_inv} 매도 잔고 미반영 → 레버리지 매수를 중단합니다."
                )
                return

        # 레버리지 5회 분할 매수 실행
        execute_split_buy(target_lev)
        return

    # ----------------------------------------------------------
    # BEARISH : 하락 — 레버리지 → 인버스 스위칭 / 신규 매수
    # ----------------------------------------------------------
    if signal == "BEARISH":

        # 이미 인버스 보유 중이면 유지 (로그 명확화)
        if inv_qty > 0:
            log_to_file(
                f"ℹ️ [DECISION] 하락(BEARISH) 신호 수신 — 이미 다행히도 {target_inv} {inv_qty}주 보유 중"
                f"(포지션 유지, 추가 매수 스킵)"
            )
            return

        # 반대 포지션(레버리지) 청산
        if lev_qty > 0:
            sell_qty = int(lev_qty) if mode == "KOR" else lev_qty
            log_to_file(
                f"🔄 [DECISION] 스위칭 매도: {target_lev} ({sell_qty}주)"
            )
            sell_ok = execute_order(target_lev, "SELL", sell_qty)
            if not sell_ok:
                log_to_all(
                    COL_DECI,
                    f"❌ [DECISION] {target_lev} 매도 실패 → 인버스 매수를 중단합니다."
                )
                return

            time.sleep(base_wait)
            if not wait_until_sold(target_lev, mode, timeout=5.0, interval=0.4):
                log_to_file(
                    f"⚠️ [DECISION] {target_lev} 매도 잔고 미반영 → 인버스 매수를 중단합니다."
                )
                return

        # 인버스 5회 분할 매수 실행
        execute_split_buy(target_inv)
        return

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
            log_to_all(COL_SUMM, "🔔 <b>[장 시작 알림]</b> 10분 후 한국 증시(KOR)가 개장합니다. 시스템이 자동 매매를 준비합니다.")
            KOR_NOTIFY_DONE = True

    # 2. 미장 개장 15분 전 알림 (뉴욕 현지 평일 시각 09:15 ~ 09:29)
    now_ny = datetime.now(zoneinfo.ZoneInfo("America/New_York"))
    ny_time = now_ny.strftime("%H%M")
    
    if now_ny.weekday() < 5:  # 뉴욕 현지 평일 기준
        # [수정 전]
        if "0915" <= ny_time < "0930" and not USA_NOTIFY_DONE:
            log_to_all(COL_SUMM, f"🔔 <b>[장 시작 알림]</b> 15분 후 미국 정규장(USA)이 개장합니다. (현지시각 {now_ny.strftime('%H:%M')})")
            USA_NOTIFY_DONE = True
        # [수정 후] 뉴욕 현지 03:45 ~ 04:00 사이에 프리마켓 개장 알림
        # # if "0345" <= ny_time < "0400" and not USA_NOTIFY_DONE:
        #     log_to_all(COL_SUMM, f"🔔 <b>[장 시작 알림]</b> 15분 후 미국 프리마켓(USA)이 개장합니다. (현지시각 {now_ny.strftime('%H:%M')})")
        #     USA_NOTIFY_DONE = True
# ==============================================================================
# 6-2. 
# ==============================================================================
from datetime import datetime
import zoneinfo  # Python 3.9+ 표준 라이브러리

def check_market_time():
    """
    장마감 임박 시 보유 포지션 강제 청산 체크 (서머타임 자동 감지)
    """
    # 현재 적용 중인 모드 확인
    mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else LIVE_CONFIG.get("CURRENT_MODE", "KOR")

    # 1. 국내장: 한국 시간(KST) 기준 체크 (15:15 ~ 15:30)
    now_kst = datetime.now(zoneinfo.ZoneInfo("Asia/Seoul"))
    kst_str = now_kst.strftime("%H%M")

    if mode == "KOR" and "1520" < kst_str <= "1530":
        log_to_all(COL_SUMM, "⏰ [장마감 청산] 국내장 마감 임박 (15:20) -> 보유 포지션 전량 청산")
        # NEUTRAL 신호 대신 실제 잔고 강제 청산 함수 실행
        close_all_positions_at_market_close()
        return False

    # 2. 미국장: 뉴욕 현지 시간(ET) 기준 체크 (서머타임 자동 반영)
    now_ny = datetime.now(zoneinfo.ZoneInfo("America/New_York"))
    ny_str = now_ny.strftime("%H%M")

    # 뉴욕 현지 시각 15:45 ~ 16:00 사이 (미국장 마감 15분 전)
    if mode == "USA" and "1545" <= ny_str <= "1600":
        log_to_all(COL_SUMM, f"⏰ [장마감 청산] 미국장 마감 임박 (뉴욕 현지 {now_ny.strftime('%H:%M')}) -> 보유 포지션 전량 청산")
        # NEUTRAL 신호 대신 실제 잔고 강제 청산 함수 실행
        close_all_positions_at_market_close()
        return False

    return True

# ==============================================================================
# 7. 장마감 청산 및 하이브리드 모드 전환 함수
# ==============================================================================

def update_hybrid_market_mode():
    """
    시장 모드 자동 전환.
    - 시트 CURRENT_MODE가 KOR/USA/WAIT 이면 그대로 강제
    - AUTO(또는 빈값)이면 서울/뉴욕 zoneinfo 기준으로 판정
      * 국장: 서울 월~금 08:50~15:30
      * 미장: 뉴욕 월~금 09:15~16:00 (서머타임 자동 반영)
      * 그 외(주말·장외) → WAIT
    """
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV

    force_run = LIVE_CONFIG.get("FORCE_RUN_OUTSIDE_MARKET", False)
    # 시트/설정 파일에서 읽은 원본 설정값 ("AUTO", "KOR", "USA", "WAIT")
    sheet_mode = str(LIVE_CONFIG.get("CURRENT_MODE", "AUTO")).strip().upper()

    # --------------------------------------------------------------------------
    # 🧪 [1. 수동 지정 모드] (시트가 KOR / USA / WAIT 중 하나일 때)
    # --------------------------------------------------------------------------
    if sheet_mode in ["KOR", "USA", "WAIT"]:
        target_mode = sheet_mode

        if target_mode == "KOR" and CURRENT_MODE != "KOR":
            CURRENT_MODE, CURRENT_LEV, CURRENT_INV = "KOR", KOR_LEV, KOR_INV
        elif target_mode == "USA" and CURRENT_MODE != "USA":
            CURRENT_MODE, CURRENT_LEV, CURRENT_INV = "USA", USA_LEV, USA_INV
        elif target_mode == "WAIT" and CURRENT_MODE != "WAIT":
            CURRENT_MODE = "WAIT"
        return

    # --------------------------------------------------------------------------
    # ⏰ [2. AUTO 모드: 서울/뉴욕 현지 시간 + 주말 자동 판정]
    # --------------------------------------------------------------------------
    now_kst = datetime.now(zoneinfo.ZoneInfo("Asia/Seoul"))
    now_ny = datetime.now(zoneinfo.ZoneInfo("America/New_York"))

    kst_wd = now_kst.weekday()   # 0=월 ... 6=일
    kst_t = now_kst.strftime("%H%M")
    ny_wd = now_ny.weekday()
    ny_t = now_ny.strftime("%H%M")

    target_mode = "WAIT"

    # [국장] 서울 기준 월~금 08:50 ~ 15:30 (15:15~15:30은 check_market_time에서 청산 후 WAIT 전환 대기)
    if kst_wd < 5 and "0850" <= kst_t < "1530":
        target_mode = "KOR"

    # [미장] 뉴욕 기준 월~금 09:15 ~ 16:00 (서머타임/표준시 자동)
    elif ny_wd < 5 and "0915" <= ny_t < "1600":
        target_mode = "USA"
    else:
        target_mode = "WAIT"

    # FORCE_RUN_OUTSIDE_MARKET=True 이면 장외에서도 마지막 유효 모드 유지 가능
    if force_run and target_mode == "WAIT" and CURRENT_MODE in ("KOR", "USA"):
        return

    # --------------------------------------------------------------------------
    # 🔄 [3. 실행 상태(CURRENT_MODE) 변경] - LIVE_CONFIG는 덮어쓰지 않음!
    # --------------------------------------------------------------------------
    if target_mode == "KOR" and CURRENT_MODE != "KOR":
        CURRENT_MODE, CURRENT_LEV, CURRENT_INV = "KOR", KOR_LEV, KOR_INV
        log_to_file("🇰🇷 [MODE] KOR 모드로 자동 전환되었습니다.")

    elif target_mode == "USA" and CURRENT_MODE != "USA":
        CURRENT_MODE, CURRENT_LEV, CURRENT_INV = "USA", USA_LEV, USA_INV
        log_to_file("🇺🇸 [MODE] USA 모드로 자동 전환되었습니다.")

    elif target_mode == "WAIT" and CURRENT_MODE != "WAIT":
        CURRENT_MODE = "WAIT"
        log_to_file("☕ [MODE] 장외 휴식 시간(WAIT 모드)으로 진입했습니다.")

# ==============================================================================
# 삼성전자 유예 타이머 및 상태 관리용 전역 변수
hold_timers = {}

def check_samsung_trend() -> str:
    """
    삼성전자(005930) 분봉 데이터를 조회하여 현재 추세를 판정합니다.
    Returns: 'BULLISH', 'BEARISH', 'NEUTRAL'
    """
    try:
        df_sam = fetch_market_dataframe("005930", mode="KOR")
        if df_sam is None or df_sam.empty or len(df_sam) < 2:
            return "NEUTRAL"
        
        closes = pd.to_numeric(df_sam["stck_prpr"], errors="coerce").dropna()
        if len(closes) < 2:
            return "NEUTRAL"
            
        c_now = float(closes.iloc[-1])
        c_prev = float(closes.iloc[-2])
        samsung_pct = ((c_now - c_prev) / c_prev) * 100.0
        
        if samsung_pct >= 0.10:
            return "BULLISH"
        elif samsung_pct <= -0.10:
            return "BEARISH"
        else:
            return "NEUTRAL"
    except Exception as e:
        log_to_file(f"⚠️ 삼성전자 추세 확인 예외: {e}")
        return "NEUTRAL"
# ==============================================================================
# 6. 실시간 백그라운드 멀티스레드 루프
# ==============================================================================

def data_thread():
    log_to_file("🤖 [DATA_THREAD] 통합 데이터 분석 및 퀀트 매매 스레드 가동 시작\n")
    
    while True:
        try:
            # 1. 구글 시트 'SETTING' 탭에서 주기적으로 설정값 읽어오기
            sync_sheet_settings()

            # 2. 시장 모드 업데이트 (전역 변수 CURRENT_MODE 최신화: KOR, USA, WAIT)
            update_hybrid_market_mode()

            mode = CURRENT_MODE
            force_run = LIVE_CONFIG.get("FORCE_RUN_OUTSIDE_MARKET", False)

            # 장 개장 여부 검사 (주말, 공휴일 등)
            is_open, reason = is_trading_day(mode=mode)

            if not is_open and not force_run:
                log_to_file(f"🛑 [{mode} 장 휴장] {reason} — 1시간 대기 후 재확인합니다.")
                time.sleep(3600)  # return 대신 1시간 대기 후 루프 재개
                continue

            # 🚨 WAIT(장외/주말) 모드 체크
            if mode == "WAIT" and not force_run:
                time.sleep(60)
                continue

            # 3. 장 시작 전 알림 체크 (평일 장외에서만 동작)
            check_pre_market_time()

            # 4. 장마감 임박 강제 청산 및 장운영 시간 체크
            if not force_run:
                if not check_market_time():
                    time.sleep(60)
                    continue

            # 엔진 정지 상태이거나 당일 매매 중단(손절 한도 초과) 상태 체크
            if not IS_ENGINE_RUNNING or TRADING_SHUTDOWN_TODAY:
                time.sleep(60)
                continue

            # 5. CURRENT_MODE(KOR 또는 USA) 기준으로 데이터 수집 및 퀀트 분석 실행
            df_lev = fetch_market_dataframe(CURRENT_LEV, mode=mode)
            if df_lev is None or df_lev.empty or len(df_lev) < 3:
                time.sleep(60)
                continue

            quant_result = master_quant_engine(df_lev)
            
            # TRADING 탭 및 텔레그램, 로그 파일 기록
            log_to_all(COL_SUMM, f"🔍 [QUANT]\n{quant_result}")

            # 매매 판단 및 주문 집행
            execute_decision(quant_result.get("TREND_DIRECTION", "NEUTRAL"))
            
            time.sleep(60)

        except Exception as e:
            log_to_file(f"❌ [DATA_THREAD] 메인 루프 예외 발생: {e}\n{traceback.format_exc()}")
            time.sleep(60)

# =====================================================================
# 🎯 [NEW] 익절 & 동적 트레일링 스탑 감시 스레드
# =====================================================================
def trailing_stop_thread():
    global TODAY_LOSS_COUNT, BALANCE_REFRESH_REQUESTED
    
    log_to_file("🎯 [TRAILING_STOP] 동적 트레일링 스탑 익절 감시 시작 (10초 주기)")
    
    # 종목별 고점 수익률(peak_ret) 저장용
    peak_returns = {}
    
    while True:
        try:
            if not IS_ENGINE_RUNNING:
                time.sleep(5)
                continue
                
            mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
            bal_mode = mode if mode in ("KOR", "USA") else CURRENT_MODE
            
            if bal_mode not in ("KOR", "USA"):
                time.sleep(10)
                continue
                
            # 잔고 및 보유 종목 조회
            _, _, holdings = account_balance(mode=bal_mode, force=False)
            if not holdings:
                peak_returns.clear()
                time.sleep(10)
                continue
                
            target_tickers = [str(t).strip().upper() for t in [CURRENT_LEV, CURRENT_INV] if t]
            norm_holdings = {str(k).strip().upper(): v for k, v in holdings.items()}
            
            for ticker in target_tickers:
                if ticker not in norm_holdings:
                    peak_returns.pop(ticker, None)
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
                        
                # 현재 수익률 계산 (%)
                current_ret = ((cprice - pprice) / pprice) * 100.0
                
                # 최고 수익률(Peak) 갱신
                prev_peak = peak_returns.get(ticker, current_ret)
                max_ret = max(prev_peak, current_ret)
                peak_returns[ticker] = max_ret
                
                # -----------------------------------------------------
                # 설정값 로드
                # -----------------------------------------------------
                target_profit = float(LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 0.5))
                trail_start = float(LIVE_CONFIG.get("TRAILING_START_PERCENT", 0.10))
                base_trail_stop = float(LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.05))
                
                # 1. Target Profit(목표가) 달성 시 즉시 익절
                if current_ret >= target_profit:
                    log_to_all(COL_SUMM, f"🎉 [TAKE_PROFIT] {ticker} 목표 수익률({current_ret:.2f}% >= {target_profit}%) 달성! 전량 익절")
                    execute_order(ticker, "SELL", int(qty) if bal_mode == "KOR" else qty)
                    TODAY_LOSS_COUNT = 0 # 연속 손절 초기화
                    peak_returns.pop(ticker, None)
                    BALANCE_REFRESH_REQUESTED = True
                    continue

                # 2. 트레일링 스탑 감시 시작 조건 만족 시
                if max_ret >= trail_start:
                    # 💡 동적 트레일링 스탑 로직 (고점이 높아질수록 스탑 버퍼 확대!)
                    if max_ret >= 1.5:
                        dynamic_stop_pct = 0.20  # 1.5% 이상 대승 시 0.2% 버퍼
                    elif max_ret >= 0.8:
                        dynamic_stop_pct = 0.10  # 0.8% 이상 시 0.1% 버퍼
                    else:
                        dynamic_stop_pct = base_trail_stop # 기본 설정값 (0.05%)

                    # 고점 대비 하락 폭 계산
                    drop_from_peak = max_ret - current_ret
                    
                    # 최고점 대비 dynamic_stop_pct 만큼 밀리면 익절 매도
                    if drop_from_peak >= dynamic_stop_pct:
                        log_to_all(
                            COL_SUMM, 
                            f"💰 [TRAILING_STOP] {ticker} 고점({max_ret:.2f}%) 대비 "
                            f"-{drop_from_peak:.2f}% 밀림 (기준: -{dynamic_stop_pct}%) → 익절 매도! (최종 수익률: {current_ret:.2f}%)"
                        )
                        sell_qty = int(qty) if bal_mode == "KOR" else qty
                        sell_ok = execute_order(ticker, "SELL", sell_qty)
                        
                        if sell_ok:
                            TODAY_LOSS_COUNT = 0  # 익절 성공 시 연속 손절 카운트 0으로 초기화
                            peak_returns.pop(ticker, None)
                            BALANCE_REFRESH_REQUESTED = True

        except Exception as e:
            log_to_file(f"❌ [TRAILING_STOP] 익절 루프 예외: {e}")
            
        time.sleep(10)
# ==============================================================================
# stop_loss_thread():
# 
# 스캘핑 알고리즘에 추천하는 2가지 보완책
# 2단계 쿨다운 시스템 (3연속 일시 정지 + 5연속 완전 마감)
# 3연속 손실 시: 30분 동안 매매를 일시 정지(Cool-down)하여 횡보 구간을 피함.
# 5연속 손실 시: 그날 장을 완전 마감(Shutdown)하고 당일 매매 종료.
# 횟수 + '당일 총 손실률(Daily Max Loss)' 연동
# 스캘핑은 개별 손절 폭이 짧기 때문에(-0.3% 내외), 횟수만 세기보다 "오늘 누적 손실이 -1.5%에 도달하면 마감"과 같이 계좌 손실율 조건을 함께 거는 것이 훨씬 안전합니다.

def stop_loss_thread():
    global TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT
    global TRADING_SHUTDOWN_TODAY, TODAY_NET_RETURN
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_UNTIL
    global BALANCE_REFRESH_REQUESTED

    log_to_file(
        "🛡️ [STOP_LOSS] 초단기 스캘핑 삼성전자 연동 손절 감시 시작 "
        "(10초 주기 / 잔고 30초 갱신)\n"
    )

    prev_prices_1min = {}
    cached_holdings = {}
    last_balance_update = 0.0

    BALANCE_REFRESH_SEC = 30.0

    while True:
        try:
            mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")

            is_open, reason = is_trading_day(mode=mode)

            if not is_open:
                log_to_file(
                    f"🛑 [{mode} 장 휴장] {reason} "
                    f"— 감시 스레드를 대기 상태로 전환합니다."
                )
                time.sleep(60)
                continue

            if not IS_ENGINE_RUNNING:
                time.sleep(5)
                continue

            # ---------------------------------------------------------
            # 현재 시장 모드 갱신
            # ---------------------------------------------------------
            update_hybrid_market_mode()

            mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
            force_run = LIVE_CONFIG.get(
                "FORCE_RUN_OUTSIDE_MARKET",
                False
            )

            if mode == "WAIT" and not force_run:
                time.sleep(10)
                continue

            bal_mode = (
                mode
                if mode in ("KOR", "USA")
                else CURRENT_MODE
            )

            if bal_mode not in ("KOR", "USA"):
                time.sleep(10)
                continue

            # =========================================================
            # 잔고 조회
            # =========================================================
            now_ts = time.time()

            if (
                BALANCE_REFRESH_REQUESTED
                or not cached_holdings
                or now_ts - last_balance_update >= BALANCE_REFRESH_SEC
            ):
                _, _, holdings = account_balance(
                    mode=bal_mode,
                    force=True
                )

                cached_holdings = holdings or {}
                last_balance_update = now_ts

                BALANCE_REFRESH_REQUESTED = False

                log_to_file(
                    f"📋 [STOP_LOSS] 잔고 갱신 "
                    f"({bal_mode}) / "
                    f"{len(cached_holdings)}종목"
                )

            holdings = cached_holdings

            if not holdings:
                hold_timers.clear()
                time.sleep(10)
                continue

            norm_holdings = {
                str(k).strip().upper(): v
                for k, v in holdings.items()
            }

            # =========================================================
            # 리스크 관리 파라미터
            # =========================================================
            hard_stop = -abs(float(
                LIVE_CONFIG.get("HARD_STOP_PERCENT", 2.0)
            ))

            rapid_drop_limit = -abs(float(
                LIVE_CONFIG.get("RAPID_DROP_PERCENT", 1.2)
            ))

            cooldown_sec = float(
                LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 180)
            )

            long_cooldown_sec = float(
                LIVE_CONFIG.get("LONG_COOLDOWN_SEC", 1800)
            )

            max_consecutive_loss = int(
                LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 5)
            )

            max_daily_loss_pct = -abs(float(
                LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5)
            ))

            # 한국 장일 경우 삼성전자 추세 체크
            samsung_state = check_samsung_trend() if bal_mode == "KOR" else "BEARISH"

            # =========================================================
            # 현재 운용 대상
            # =========================================================
            target_tickers = [
                str(t).strip().upper()
                for t in [CURRENT_LEV, CURRENT_INV]
                if t
            ]

            now_ts = time.time()

            # =========================================================
            # 종목별 손절 감시
            # =========================================================
            for ticker in target_tickers:

                if ticker not in norm_holdings:
                    prev_prices_1min.pop(ticker, None)
                    hold_timers.pop(ticker, None)
                    continue

                info = norm_holdings[ticker]

                qty = float(info.get("qty", 0))
                pprice = float(info.get("avg_price", 0))
                cprice = float(info.get("current_price", 0))

                if qty <= 0 or pprice <= 0:
                    continue

                if cprice <= 0:
                    try:
                        cprice = float(
                            fetch_current_price(ticker, mode=bal_mode)
                        )
                    except Exception:
                        cprice = 0.0

                    if cprice <= 0:
                        log_to_all(
                            COL_DECI,
                            f"⚠️ [STOP_LOSS] {ticker} 현재가 조회 실패 (0원) → 스킵"
                        )
                        continue

                # =====================================================
                # 진입가 대비 수익률 계산
                # =====================================================
                ret = ((cprice - pprice) / pprice) * 100.0

                # =====================================================
                # 1분 급락 감시
                # =====================================================
                if ticker not in prev_prices_1min:
                    prev_prices_1min[ticker] = (cprice, now_ts)
                    short_drop = 0.0
                else:
                    old_price, old_ts = prev_prices_1min[ticker]
                    short_drop = (
                        ((cprice - old_price) / old_price) * 100.0
                        if old_price > 0 else 0.0
                    )

                    if now_ts - old_ts >= 60:
                        prev_prices_1min[ticker] = (cprice, now_ts)

                # =====================================================
                # 손절 조건 판단
                # =====================================================
                is_hard_stop = ret <= hard_stop
                is_rapid_drop = short_drop <= rapid_drop_limit

                # 손절 조건이 둘 다 아니면 유예 타이머 리셋 후 통과
                if not (is_hard_stop or is_rapid_drop):
                    if ticker in hold_timers:
                        log_to_all(
                            COL_SUMM,
                            f"✅ [HOLD_CANCEL] {ticker} 가격 반등으로 손실 회복({short_drop:.2f}%) → 1분 손절 유예 취소"
                        )
                        hold_timers.pop(ticker, None)
                    continue

                # =====================================================
                # 💡 삼성전자 상태에 따른 손절 유예(Hold Timer) 제어
                # =====================================================
                # 하드스탑(초폭락)이 아니고, 삼성전자가 보합(NEUTRAL) 상태인 경우 1분 유예
                if not is_hard_stop and is_rapid_drop and samsung_state == "NEUTRAL":
                    if ticker not in hold_timers:
                        hold_timers[ticker] = now_ts
                        log_to_all(
                            COL_SUMM,
                            f"⏳ [HOLD_TIMER] {ticker} 1분 급락({short_drop:.2f}%) 발생했으나 삼성전자 보합(NEUTRAL) 유지 → 1분간 손절 유예 시작"
                        )
                        continue
                    else:
                        elapsed = now_ts - hold_timers[ticker]
                        if elapsed < 60:
                            log_to_file(f"⏳ [HOLDING] {ticker} 삼성전자 보합 유예 진행 중 ({int(elapsed)}초 경과 / 60초)")
                            continue
                        else:
                            log_to_all(
                                COL_SUMM,
                                f"⏰ [HOLD_TIMEOUT] {ticker} 1분 유예 초과 (급락 {short_drop:.2f}%) → 손절 집행"
                            )

                # =====================================================
                # 손절 발동
                # =====================================================
                trigger_msg = (
                    f"하드스탑 {ret:.2f}%"
                    if is_hard_stop
                    else f"1분 내 급락 {short_drop:.2f}%"
                )

                log_to_all(
                    COL_SUMM,
                    f"🚨 [STOP_LOSS] 초단기 손절 발동 "
                    f"({trigger_msg} / 삼성전자: {samsung_state}): "
                    f"{ticker} ({qty}주) 전량 청산"
                )

                sell_qty = (
                    int(qty)
                    if bal_mode == "KOR"
                    else qty
                )

                STOP_LOSS_IN_PROGRESS = True

                try:
                    order_price = (
                        cprice
                        if bal_mode == "USA"
                        else None
                    )

                    sell_ok = execute_order(
                        ticker,
                        "SELL",
                        sell_qty,
                        order_price=order_price
                    )

                    if not sell_ok:
                        log_to_all(
                            COL_DECI,
                            f"⚠️ [STOP_LOSS] {ticker} 매도 주문 실패"
                        )
                        continue

                    # =================================================
                    # 매도 성공
                    # =================================================
                    TODAY_TOTAL_LOSS_COUNT += 1
                    TODAY_NET_RETURN += ret

                    if ret < 0:
                        TODAY_LOSS_COUNT += 1
                    else:
                        TODAY_LOSS_COUNT = 0

                    prev_prices_1min.pop(ticker, None)
                    hold_timers.pop(ticker, None)

                    cached_holdings = {}
                    last_balance_update = 0.0

                    # =================================================
                    # 차등 쿨다운
                    # =================================================
                    if TODAY_LOSS_COUNT == 3:
                        STOP_LOSS_COOLDOWN_UNTIL = time.time() + long_cooldown_sec
                        log_to_all(
                            COL_SUMM,
                            f"⏳ [COOL_DOWN] 3연속 손절 발생! "
                            f"{long_cooldown_sec // 60:.0f}분간 매매를 일시 정지합니다."
                        )
                    else:
                        STOP_LOSS_COOLDOWN_UNTIL = time.time() + cooldown_sec
                        log_to_file(
                            f"⏳ [STOP_LOSS] 단발 손절 쿨다운 {cooldown_sec:.0f}초 적용"
                        )

                    # =================================================
                    # 당일 리스크 한도
                    # =================================================
                    is_hit_consecutive = TODAY_LOSS_COUNT >= max_consecutive_loss
                    is_hit_max_loss = TODAY_NET_RETURN <= max_daily_loss_pct

                    if is_hit_consecutive or is_hit_max_loss:
                        TRADING_SHUTDOWN_TODAY = True
                        shutdown_reason = (
                            f"연속 손절 한도({max_consecutive_loss}회)"
                            if is_hit_consecutive
                            else f"당일 누적 손실률 한도({TODAY_NET_RETURN:.2f}% / {max_daily_loss_pct}%)"
                        )

                        log_to_all(
                            COL_SUMM,
                            f"🛑 [RISK_CONTROL] {shutdown_reason} 도달 → 오늘 매매를 전면 중단합니다."
                        )

                finally:
                    STOP_LOSS_IN_PROGRESS = False

        except Exception as e:
            STOP_LOSS_IN_PROGRESS = False
            log_to_file(f"❌ [STOP_LOSS] 손절 감시 루프 예외: {e}")

        time.sleep(10)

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

def handle_telegram_command(text, chat_id):
    global IS_ENGINE_RUNNING, TRADING_SHUTDOWN_TODAY, TODAY_LOSS_COUNT, LIVE_CONFIG
    parts = text.strip().split()
    if not parts:
        return
    cmd = parts[0].lower()

    log_to_file(f"📥 [TELEGRAM] 명령 수신: {text}")

    # 현재 적용 중인 시장 모드 및 종목 지정
    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV

    if cmd in ["/start", "/help", "/도움말"]:
        msg = (
            "<b>🤖 WaveEngine 텔레그램 명령어 안내</b>\n\n"
            "• <b>/status</b> 또는 <b>/상태</b> : 시스템 현황 및 잔고 조회\n"
            "• <b>/mode kor</b> / <b>/mode usa</b> : 매매 시장 모드 변경\n"
            "• <b>/stop</b> : 자동 매매 즉시 중지\n"
            "• <b>/resume</b> : 매매 엔진 재개 및 셧다운 해제\n"
            "• <b>/buy lev</b> / <b>/buy inv</b> : 대표 종목 최대(MAX) 매수\n"
            "• <b>/buy [종목] [수량/max]</b> : 지정 종목 수동 매수\n"
            "• <b>/sell</b> : 현재 모드 보유 종목 <b>전량 매도 (모두 팔기)</b>\n"
            "• <b>/sell lev</b> / <b>/sell inv</b> : 대표 종목 전량 매도\n"
            "• <b>/sell [종목] [수량/max]</b> : 지정 종목 수동 매도"
        )
        send_telegram_message(msg)

    elif cmd in ["/status", "/상태"]:
        # 국내 + 해외 잔고 각각 조회
        k_tot, k_cash, k_hold, u_tot, u_cash, u_hold = (
            account_balance(mode="ALL", force=True)
        )

        def _fmt_holdings(holdings, currency_prefix=""):
            lines = []
            for tk, data in holdings.items():
                lines.append(
                    f"  └ <b>{tk}</b>: {data['qty']}주 "
                    f"(평단: {currency_prefix}{data['avg_price']:,.2f})"
                )
            return "\n".join(lines) if lines else "  └ 보유 종목 없음"

        k_h = _fmt_holdings(k_hold, "₩")
        u_h = _fmt_holdings(u_hold, "$")

        msg = (
            f"<b>📊 WaveEngine 시스템 상태 보고</b>\n\n"
            f"• 매매 모드: <b>{mode}</b>\n"
            f"• 엔진 상태: "
            f"{'🟢 가동 중' if IS_ENGINE_RUNNING else '🔴 일시 정지'}\n"
            f"• 당일 셧다운: "
            f"{'🔴 발동됨 (매매불가)' if TRADING_SHUTDOWN_TODAY else '🟢 정상'}\n\n"
            f"<b>🇰🇷 국내 (KOR)</b>\n"
            f"• 총 평가금: <b>₩{k_tot:,.0f}</b>\n"
            f"• 예수금: <b>₩{k_cash:,.0f}</b>\n"
            f"• 보유:\n{k_h}\n\n"
            f"<b>🇺🇸 해외 (USA)</b>\n"
            f"• 총 평가금: <b>${u_tot:,.2f}</b>\n"
            f"• 외화 예수금: <b>${u_cash:,.2f}</b>\n"
            f"• 보유:\n{u_h}\n\n"
            f"• 당일 매매 횟수: {TODAY_TRADE_COUNT} 회\n"
            f"• 당일 손절 횟수: {TODAY_LOSS_COUNT} 회"
        )
        send_telegram_message(msg)

    elif cmd == "/mode":
        if len(parts) > 1:
            target_mode = parts[1].upper()
            if target_mode in ["KOR", "USA"]:
                LIVE_CONFIG["CURRENT_MODE"] = target_mode
                log_to_file(f"🔄 [MODE] 사용자 명령어에 의해 매매 모드가 {target_mode}로 변경되었습니다.")
                send_telegram_message(f"✅ 매매 모드가 <b>{target_mode}</b>로 변경되었습니다.")
            else:
                send_telegram_message("❌ 올바른 모드를 입력하세요 (예: /mode kor 또는 /mode usa)")
        else:
            send_telegram_message(f"ℹ️ 현재 매매 모드: <b>{LIVE_CONFIG.get('CURRENT_MODE')}</b>")

    elif cmd in ["/stop", "/중지"]:
        IS_ENGINE_RUNNING = False
        log_to_file("⛔ [ENGINE] 텔레그램 명령으로 자동 매매 엔진 일시 정지")
        send_telegram_message("⛔ <b>자동 매매 엔진이 일시 정지되었습니다.</b>")

    elif cmd in ["/start", "/재개"]:
        IS_ENGINE_RUNNING = True
        TRADING_SHUTDOWN_TODAY = False
        TODAY_LOSS_COUNT = 0
        log_to_file("▶️ [ENGINE] 텔레그램 명령으로 매매 엔진 재개 및 당일 셧다운 해제")
        send_telegram_message("▶️ <b>자동 매매 엔진 재개 및 당일 셧다운 상태가 해제되었습니다.</b>")

    # --------------------------------------------------------------------------
    # 🛒 수동 매수 처리 (/buy, /buy lev, /buy inv, /buy 069500 10 등)
    # --------------------------------------------------------------------------
    elif cmd == "/buy":
        if len(parts) < 2:
            send_telegram_message("❌ 사용법: /buy [lev/inv/종목코드] [수량 또는 max]\n(예: /buy lev, /buy TQQQ max)")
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
            send_telegram_message(f"🛒 <b>[{ticker}]</b> {mode} 모드 잔여 예수금 전량(MAX) 매수 실행 중...")
            res = execute_split_buy(ticker)
            send_telegram_message(f"🛒 <b>[{ticker}]</b> 전량 매수 결과: {'✅ 완료' if res else '❌ 실패/잔고부족'}")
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
                res = execute_order(ticker, "BUY", qty, order_price=order_price)
                send_telegram_message(f"🛒 <b>[{ticker}]</b> {qty}주 매수 요청: {'✅ 성공' if res else '❌ 실패'}")
            else:
                send_telegram_message(f"❌ <b>[{ticker}]</b> 매수 수량은 0보다 커야 합니다.")

    # --------------------------------------------------------------------------
    # 💰 수동 매도 처리 (/sell 입력 시 보유 종목 전량 청산)
    # --------------------------------------------------------------------------
    elif cmd == "/sell":
        # 현재 모드 잔고 확인
        _, _, holdings = account_balance(mode=mode, force=True)

        # 1. 인자 없이 '/sell' 만 입력한 경우 -> 모든 보유 종목 전량 청산
        if len(parts) == 1:
            if not holdings:
                send_telegram_message(f"⚠️ [{mode}] 보유 중인 종목이 없습니다.")
                return

            send_telegram_message(f"🚨 <b>[{mode}] 보유 종목 전체 매도(전량 청산)를 시작합니다.</b>")
            for ticker, data in list(holdings.items()):
                raw_qty = float(data.get("qty", 0) or 0)
                sell_qty = int(raw_qty) if mode == "KOR" else raw_qty
                
                if sell_qty > 0:
                    res = execute_order(ticker, "SELL", sell_qty)
                    send_telegram_message(
                        f"💰 <b>[{ticker}]</b> {sell_qty}주 매도: {'✅ 성공' if res else '❌ 실패'}"
                    )
            return

        # 2. '/sell lev', '/sell inv', '/sell 069500 10' 등 지정 매도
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
            send_telegram_message(f"⚠️ <b>[{ticker}]</b> 보유 중인 잔고가 없습니다.")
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
            res = execute_order(ticker, "SELL", sell_qty)
            send_telegram_message(f"💰 <b>[{ticker}]</b> {sell_qty}주 수동 매도 요청: {'✅ 성공' if res else '❌ 실패'}")
        else:
            send_telegram_message(f"❌ <b>[{ticker}]</b> 매도 수량이 올바르지 않습니다.")

    # --------------------------------------------------------------------------
    # ❓ 미정의 / 오타 명령어 예외 처리
    # --------------------------------------------------------------------------
    else:
        if cmd.startswith("/"):
            send_telegram_message(
                f"❌ <b>알 수 없는 명령어입니다:</b> <code>{cmd}</code>\n\n"
                f"💡 사용 가능한 명령어를 확인하려면 <b>/help</b> 또는 <b>/도움말</b>을 입력하세요."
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


# ==============================================================================
# 7. 메인 진입점
# ==============================================================================
if __name__ == "__main__":
    t_data = threading.Thread(target=data_thread, name="DataThread", daemon=True)
    t_stop = threading.Thread(target=stop_loss_thread, name="StopLossThread", daemon=True)
    t_trail = threading.Thread(target=trailing_stop_thread, name="TraingStopThread",daemon=True)
    t_tele = threading.Thread(target=telegram_command_thread, name="TelegramThread", daemon=True)

    t_data.start()
    t_stop.start()
    t_trail.start()
    t_tele.start()

    log_to_file("🚀 [SYSTEM] WaveEngine의 모든 백그라운드 멀티스레드가 정상 가동되었습니다.")

    while True:
        time.sleep(1)