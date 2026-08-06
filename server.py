# -*- coding: utf-8 -*-
# server.py
#
VERSION = "v23.1.2-init Quant version - working version"
import os
import sys
import time
import json
import requests
import threading
import sqlite3
import gspread
import re
import traceback
import datetime
import numpy as np
import pandas as pd
import datetime as dt_module  # (혹시 모를 모듈 전체 참조용)
import datetime as dt  # dt 모듈명 별칭 사용

from datetime import datetime, timezone, timedelta, time as dtime
from freezegun import freeze_time
from scipy.stats import linregress
from scipy import stats
# import psutil
from google.oauth2.service_account import Credentials
from google import genai

# ✅ 수정된 안전한 import 구문

#--------------------------------------------------------------------

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

#--------------------------------------------------------------------
print(f"\n\n\n\n\n\n\n\n"
      f"Starting WaveEngine Max-Control System ({VERSION})...\n")

#--------------------------------------------------------------------
SYS_DIR = '/Users/wirex/src/trading'   # 마지막에 / 빼는 게 좋음
CONFIG_PATH = os.path.join(SYS_DIR, 'config.json')
STATE_PATH = os.path.join(SYS_DIR, 'trading_state.json')
LOG_FILE = os.path.join(SYS_DIR, 'server.log')
SERVICE_ACCOUNT = os.path.join(SYS_DIR, 'service_account.json')
DB_PATH = os.path.join(SYS_DIR, 'trading_history.db')
#--------------------------------------------------------------------
# 디버깅/테스트용 (True면 장외·주말에도 강제 실행)
FORCE_RUN_OUTSIDE_MARKET = False   # ← 테스트할 때만 True, 실전에서는 False
# FORCE_RUN_OUTSIDE_MARKET = True   # ← 테스트할 때만 True, 실전에서는 False

TODAY_TRADE_COUNT = 0   # 당일 실행된 매매 횟수 카운터
#--------------------------------------------------------------------
KOR_LEV = "069500"              # 매매 타겟: KODEX 200 
KOR_INV = "114800"              # 매매 타겟: KODEX 인버스
#--------------------------------------------------------------------
COL_DECI = (15)
COL_SUMM = (16)
#--------------------------------------------------------------------
ACCESS_TOKEN = ""
TOKEN_EXPIRE_TIME = 0
# --- [🛡️ 글로벌 제어 변수] ---
TODAY_LOSS_COUNT = 0          
TRADING_SHUTDOWN_TODAY = False 
IS_ENGINE_RUNNING = True        # /start, /stop 제어용 글로벌 플래그
#--------------------------------------------------------------------
spreadsheet = None
trading_shutdown_flag = True
# 💡 [여기에 추가] 당일 누적 수익률 전역 변수
TODAY_NET_RETURN = 0.0

# 현재 보유 방향
CURRENT_POSITION = "NEUTRAL"      # NONE / LEV / INV

#--------------------------------------------------------------------
# AI 분석 완료 신호를 전달할 이벤트 객체
ai_analysis_event = threading.Event()
#
def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f: return json.load(f)
    raise FileNotFoundError("❌ config.json을 찾을 수 없습니다.")

CONFIG = load_config()
#################################################################################
# --- [🔄 실시간 매매 알고리즘 매개변수 (구글 시트 CONFIG 탭에서 연동)] ---
# 순서는 전혀 의미가 없음.
LIVE_CONFIG = {

    # "":0,
    # "":0,

    # 3종.. 손실 로스 하는 파라메터들..
    "TARGET_PROFIT_PERCENT": 10.0,
    #
    "TRAILING_START_PERCENT": 1.0,   # 트레일링 스탑 발동 기준 수익률 (%)
    "TRAILING_STOP_PERCENT": 0.5,    # 고점 대비 허용할 하락 폭 (%)
    "HARD_STOP_PERCENT": 1.0,       # 진입가 대비 무조건 청산할 하드 손절 라인 (%)
        
    # "":0,
    # "":0,
    # "":0,

    "SUPPORT_PCT":0, 
    "RESISTANCE_PCT":0,

    "BUY_SLOPE_THRESHOLD": 0.14,
    "SELL_SLOPE_THRESHOLD": -0.08,

    "DECISION": "",
    "SUMMARY": "", 
    "CURRENT_POSITION":"NEUTRAL",
    #
}

BASELINE_CONFIG = {}
        
BALANCE_CACHE = {
    "timestamp": 0,
    "total_eval": 0,
    "cash": 0,
    "holdings": {}
}

def log_to_all(column, log_msgs):
    # 입력값이 리스트나 튜플인 경우 하나로 합치고, 단일 문자열이면 그대로 사용
    if isinstance(log_msgs, (list, tuple)):
        combined_msg = "\n".join(str(m) for m in log_msgs if m)
    else:
        combined_msg = str(log_msgs)

    if not combined_msg:
        return

    # 통합 메시지 1회 발송
    send_telegram_message(combined_msg)
    log_to_file(combined_msg)
    log_to_sheet_col(column, combined_msg)

# ==============================================================================
# 💾 SQLite3 및 로컬 내부 로직
# ==============================================================================
def init_db():
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # 1. 분봉 가격 데이터 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS minute_bars (
                timestamp TEXT,
                ticker TEXT,
                price REAL,
                volume REAL,
                PRIMARY KEY (timestamp, ticker)
            )
        ''')
        
        # 2. 전략 판단 로그 및 5종 파라미터 스냅샷 테이블
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS strategy_snapshots (
                timestamp TEXT PRIMARY KEY,
                slope_lev REAL,
                r2_lev REAL,
                signal TEXT,
                market_state TEXT,
                trailing_start REAL,
                trailing_stop REAL,
                hard_stop REAL,
                buy_slope_threshold REAL,
                sell_slope_threshold REAL
            )
        ''')
        
        # 3. 상세 매매 이벤트 테이블 (잔고 및 체결 사유 포함)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS trade_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                ticker TEXT,
                side TEXT,
                qty INTEGER,
                fill_price REAL,
                reason TEXT,
                cash REAL,
                equity REAL,
                position_qty INTEGER,
                avg_price REAL
            )
        ''')
        conn.commit()
        conn.close()
        print("🟢 [DB 초기화 완료] 백테스트용 3대 핵심 테이블 생성 완료.")
    except Exception as e: 
        print(f"❌ [DB 초기화 에러]: {e}")

# --- 신규 실시간 DB 저장 전용 헬퍼 함수들 ---

def log_minute_bar_to_db(ticker, df):
    """최신 분봉 1건을 중복 없이 DB에 저장"""
    return  # 👈 이 줄을 추가하면 아래 DB 저장 로직을 실행하지 않고 바로 종료됩니다.

    if df is None or df.empty: return
    try:
        latest = df.iloc[-1]
        # 한투 output2 포맷에 맞게 시간 가공 (YYYY-MM-DD HH:MM:00)
        now_date = datetime.now().strftime("%Y-%m-%d")
        time_str = str(latest.get('stck_cntg_hour', '000000'))[:4] # HHMM
        timestamp = f"{now_date} {time_str[:2]}:{time_str[2:]}:00"
        
        price = float(latest['stck_prpr'])
        volume = float(latest['cntg_vol'])
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR IGNORE INTO minute_bars (timestamp, ticker, price, volume)
            VALUES (?, ?, ?, ?)
        """, (timestamp, ticker, price, volume))
        conn.commit()
        conn.close()
    except Exception as e:
        log_to_file(f"❌ [DB 분봉 저장 실패]: {e}")

def log_strategy_snapshot_to_db(slope_lev, r2_lev, signal, market_state):
    """매 분 판단 시점의 OLS 연산값과 적용 중인 5종 파라미터 실시간 스냅샷 저장"""
    try:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:00")
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO strategy_snapshots (
                timestamp, slope_lev, r2_lev, signal, market_state,
                trailing_start, trailing_stop, hard_stop, buy_slope_threshold, sell_slope_threshold
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            timestamp, slope_lev, r2_lev, signal, market_state,
            float(LIVE_CONFIG["TRAILING_START_PERCENT"]),
            float(LIVE_CONFIG["TRAILING_STOP_PERCENT"]),
            float(LIVE_CONFIG["HARD_STOP_PERCENT"]),
            float(LIVE_CONFIG["BUY_SLOPE_THRESHOLD"]),
            float(LIVE_CONFIG["SELL_SLOPE_THRESHOLD"])
        ))
        conn.commit()
        conn.close()
    except Exception as e:
        log_to_file(f"❌ [DB 전략 스냅샷 저장 실패]: {e}")

def log_trade_event_to_db(ticker, side, qty, fill_price, reason):
    """주문 체결 성공 시점의 계좌 잔고상태(예수금, 평가액, 보유량 등)를 연동하여 저장"""
    try:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        total_eval, cash, holdings = account_balance(force=True)
        
        # 현재 종목의 체결 후 잔고 정보 파싱
        holding_info = holdings.get(ticker, {"qty": 0, "avg_price": 0.0})
        pos_qty = holding_info["qty"]
        avg_price = holding_info["avg_price"]
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO trade_events (timestamp, ticker, side, qty, fill_price, reason, cash, equity, position_qty, avg_price)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (timestamp, ticker, side, int(qty), float(fill_price), reason, cash, total_eval, pos_qty, avg_price))
        conn.commit()
        conn.close()
    except Exception as e:
        log_to_file(f"❌ [DB 매매 이벤트 저장 실패]: {e}")


# ==============================================================================
def load_trading_state():
    """로컬에 백업된 상태 복원 (날짜 보존 및 손절 카운트 포함)"""
    default_state = {
        "LAST_TRADING_DATE": datetime.now().strftime("%Y-%m-%d"),
        "TODAY_LOSS_COUNT": 0,
        "TRADING_SHUTDOWN_TODAY": False,
        "ENTRY_COUNT": {},
        "HIGHEST_PRICE": {}
    }
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, 'r', encoding='utf-8') as f:
                state = json.load(f)
                # 만약 날짜가 바뀌었다면 당일 누적 손실 카운트 리셋
                current_date = datetime.now().strftime("%Y-%m-%d")
                if state.get("LAST_TRADING_DATE") != current_date:
                    state["LAST_TRADING_DATE"] = current_date
                    state["TODAY_LOSS_COUNT"] = 0
                    state["TRADING_SHUTDOWN_TODAY"] = False
                    state["ENTRY_COUNT"] = {}
                return state
        except: pass
    return default_state


# ==============================================================================
def save_trading_state(state_data):
    """로컬에 감시용 상태 변수 실시간 저장"""
    try:
        with open(STATE_PATH, 'w', encoding='utf-8') as f:
            json.dump(state_data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        log_to_file(f"❌ [상태 파일 저장 실패]: {e}")

# =============================================================================
def check_and_reset_daily_state():
    """날짜 변경 시 당일 매매/손절 카운트 및 셧다운 플래그 일괄 초기화"""
    # 💡 전역 변수 목록에 TODAY_TRADE_COUNT와 TODAY_NET_RETURN을 함께 선언합니다.
    global TODAY_TRADE_COUNT, TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT
    global TRADING_SHUTDOWN_TODAY, trading_shutdown_flag
    global TODAY_NET_RETURN  # 💡 [추가] 당일 누적 수익률 전역 변수

    state = load_trading_state()
    current_date = datetime.now().strftime("%Y-%m-%d")

    # 저장된 날짜와 오늘 날짜가 다른 경우 (새로운 날 시작)
    if state.get("LAST_TRADING_DATE") != current_date:
        log_to_file(f"🌅 [일일 상태 초기화] 날짜 변경 감지 ({state.get('LAST_TRADING_DATE')} -> {current_date})")

        # 1. 전역 변수 리셋
        TODAY_TRADE_COUNT = 0
        TODAY_LOSS_COUNT = 0
        TODAY_TOTAL_LOSS_COUNT = 0
        TRADING_SHUTDOWN_TODAY = False
        trading_shutdown_flag = False
        TODAY_NET_RETURN = 0.0  # 💡 [추가] 당일 누적 수익률 0.0으로 초기화

        # 2. 상태 파일 데이터 업데이트 및 저장
        state["LAST_TRADING_DATE"] = current_date
        state["TODAY_TRADE_COUNT"] = 0  # 파일 저장용 데이터도 리셋
        state["TODAY_LOSS_COUNT"] = 0
        state["TODAY_TOTAL_LOSS_COUNT"] = 0
        state["TRADING_SHUTDOWN_TODAY"] = False
        state["TODAY_NET_RETURN"] = 0.0  # 💡 [추가] 상태 파일(json)에도 0.0 반영
        state["ENTRY_COUNT"] = {}
        state["PEAK_RETURN"] = {}

        save_trading_state(state)
        # 💡 로그 메시지도 살짝 수정했습니다.
        log_to_all(COL_SUMM, f"🧹 [시스템] {current_date} 장 시작 전 당일 매매 횟수, 손절 상태 및 누적 손익 초기화 완료")

# ==============================================================================
# 📥 get_access_token
# ==============================================================================
def get_access_token():
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME
    if ACCESS_TOKEN and time.time() < TOKEN_EXPIRE_TIME - 600: return ACCESS_TOKEN
    url = f"{CONFIG.get('URL_BASE')}/oauth2/tokenP"
    body = {"grant_type": "client_credentials", "appkey": CONFIG.get("APP_KEY"), "appsecret": CONFIG.get("APP_SECRET")}
    try:
        res = requests.post(url, json=body, timeout=5)
        # 🛡️ 응답 코드가 200이 아니거나 본문이 없으면 방어
        if res.status_code != 200 or not res.text.strip():
            log_to_file(f"❌ [토큰 에러] 서버 응답 이상 (Status: {res.status_code})")
            return None
        
        res_json = res.json()
        ACCESS_TOKEN = res_json["access_token"]
        TOKEN_EXPIRE_TIME = time.time() + int(res_json.get("expires_in", 86400))
        return ACCESS_TOKEN
    except Exception as e: print(f"❌ [토큰 에러 예외]: {e}"); return None

        
# ==============================================================================
# 📥 execute_decision
# called by data_thread()
# 레버리지 매도 후 바로, 매수 - 즉시 스위칭(Immediate Switching) 방식
# ============================================================================== 

def execute_decision(ai_signal):
    """
    ai_signal : "BULLISH" | "BEARISH" | "NEUTRAL"
    - 사전 검증(Pre-validation): 반대 포지션 매도 전 신규 진입 조건(과낙폭 등)을 먼저 체크하여 붕 뜨는 현상 방지
    """
    # 관망 신호이거나 무효 신호인 경우 즉시 리턴
    if ai_signal not in ["BULLISH", "BEARISH"]:
        log_to_file(f"ℹ️ [주문 스킵] 현재 신호: {ai_signal} (관망/대기)")
        return

    total_eval, cash, holdings = account_balance()

    # =========================================================================
    # 📈 1. BULLISH (상승장 신호 -> 레버리지 스위칭/매수)
    # =========================================================================
    if ai_signal == "BULLISH":
        df_lev = fetch_minutes_only_from_kor(KOR_LEV)
        if df_lev is None or df_lev.empty:
            log_msg = ("❌ [매수 실패] 레버리지 현재가를 가져오지 못함")
            log_to_all (COL_SUMM, log_msg)
            return

        # Case A: 반대 포지션(인버스) 보유 중 -> 사전 검증 후 스위칭
        if KOR_INV in holdings and holdings[KOR_INV]["qty"] > 0:
            qty = holdings[KOR_INV]["qty"]
            
            # (필요시 상승장 사전 검증 로직이 있다면 여기에 배치)
            current_market_state = LIVE_CONFIG.get("QUANT_MARKET_STATE", "UNKNOWN")
            log_msg = f"🟠 [포지션 스위칭] 장세: [{current_market_state}] / BULLISH 신호 감지 -> 인버스 {qty}주 매도 후 레버리지 전환 시작"
            # log_msg = (f"🟠 [포지션 스위칭] BULLISH 신호 감지 -> 인버스 {qty}주 매도 후 레버리지 전환 시작")
            log_to_all (COL_SUMM, log_msg)

            old_cash = cash
            if execute_order(KOR_INV, "SELL", qty):
                total_eval, cash, holdings = wait_for_cash(old_cash)
            else:

                log_msg = ("❌ [스위칭 실패] 인버스 매도 주문 실패로 레버리지 신규 매수를 중단합니다.")
                log_to_all (COL_SUMM, log_msg)

                return

        # Case B: 이미 레버리지를 보유 중인 경우 -> 중복 매수 스킵
        if KOR_LEV in holdings:
            log_to_file("ℹ️ 이미 레버리지 포지션을 보유 중입니다. 추가 매수 스킵.")
            
            return

        # Case C: 신규 레버리지 매수 집행
        current_price_lev = float(df_lev['stck_prpr'].iloc[-1])

        bought_any = False
        # 최대한 5번 나눠서 주문 하는 기능.
        for attempt in range(1, 6):
            qty = get_buy_possible_qty(KOR_LEV, current_price_lev)
            if qty <= 0:
                if attempt == 1:
                    log_msg = (f"❌ [매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주")
                    log_to_all (COL_SUMM, log_msg)
                break

            log_msg = (f"🚀 [신규 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")
            log_to_all (COL_SUMM, log_msg)

            if execute_order(KOR_LEV, "BUY", qty):
                bought_any = True
                time.sleep(1.5)
                df_lev = fetch_minutes_only_from_kor(KOR_LEV)
                if df_lev is not None and not df_lev.empty:
                    current_price_lev = float(df_lev['stck_prpr'].iloc[-1])

        if bought_any:
            state = load_trading_state()
            state["PEAK_RETURN"][KOR_LEV] = 0.0
            save_trading_state(state)
            LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH"

            log_msg = (f"🧹 [{KOR_LEV}] 스위칭/신규 매수 완료 - PEAK_RETURN 0.0% 초기화")
            log_to_all (COL_SUMM, log_msg)

        return

    # =========================================================================
    # 📉 2. BEARISH (하락장 신호 -> 인버스 스위칭/매수)
    # =========================================================================
    if ai_signal == "BEARISH":
        df_lev = fetch_minutes_only_from_kor(KOR_LEV)
        df_inv = fetch_minutes_only_from_kor(KOR_INV)

        if df_inv is None or df_inv.empty:
            log_msg = ("❌ [매수 실패] 인버스 현재가를 가져오지 못함")
            log_to_all (COL_SUMM, log_msg)
            return

        # 🎯 [사전 검증 1] 과낙폭 안전장치 미리 체크! (매도하기 전에 먼저 거름)
        # if is_oversold_condition(df_lev, rsi_threshold=32.0, drop_threshold=-1.8):
        # RSI 25.0 이하 또는 단기 -2.5% 이상 폭락 시에만 발동하도록 변경 >> 낮춤.
        if is_oversold_condition(df_lev, rsi_threshold=25.0, drop_threshold=-2.5):

            log_msg = "🚨 [과낙폭 경보] 지수가 단기 폭락/과매도 구간입니다. 스위칭 및 추격 인버스 매수를 모두 보류합니다."
            log_to_all (COL_SUMM, log_msg)

            return  # 💡 레버리지를 매도하지 않고 기존 보유 상태로 유지 후 즉시 종료

        # Case A: 반대 포지션(레버리지) 보유 중 -> 사전 검증 통과 시 전량 청산 후 스위칭
        if KOR_LEV in holdings and holdings[KOR_LEV]["qty"] > 0:
            qty = holdings[KOR_LEV]["qty"]
            log_msg = (f"🔄 [포지션 스위칭] BEARISH 신호 감지 -> 레버리지 {qty}주 매도 후 인버스 전환 시작")
            log_to_all (COL_SUMM, log_msg)

            old_cash = cash
            if execute_order(KOR_LEV, "SELL", qty):
                total_eval, cash, holdings = wait_for_cash(old_cash)
            else:
                log_msg = ("❌ [스위칭 실패] 레버리지 매도 주문 실패로 인버스 신규 매수를 중단합니다.")
                log_to_all (COL_SUMM, log_msg)

                return

        # Case B: 이미 인버스를 보유 중인 경우 -> 중복 매수 스킵
        if KOR_INV in holdings:
            log_msg = ("ℹ️ 이미 인버스 포지션을 보유 중입니다. 추가 매수 스킵.")
            log_to_all (COL_SUMM, log_msg)

            return

        # Case C: 신규 인버스 매수 집행
        current_price_inv = float(df_inv['stck_prpr'].iloc[-1])

        bought_any = False
        # 최대한 5번 나눠서 주문 하는 기능
        for attempt in range(1, 6):
            qty = get_buy_possible_qty(KOR_INV, current_price_inv)
            if qty <= 0:
                if attempt == 1:
                    log_msg =(f"❌ [매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주 (예수금 부족 또는 동기화 지연)")
                    log_to_all (COL_SUMM, log_msg)

                break

            log_msg = (f"🚀 [신규 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")
            log_to_all (COL_SUMM, log_msg)

            if execute_order(KOR_INV, "BUY", qty):
                bought_any = True
                time.sleep(1.5)
                df_inv = fetch_minutes_only_from_kor(KOR_INV)
                if df_inv is not None and not df_inv.empty:
                    current_price_inv = float(df_inv['stck_prpr'].iloc[-1])

        if bought_any:
            state = load_trading_state()
            state["PEAK_RETURN"][KOR_INV] = 0.0
            save_trading_state(state)
            LIVE_CONFIG["CURRENT_POSITION"] = "BEARISH"

            log_msg = (f"🧹 [{KOR_INV}] 스위칭/신규 매수 완료 - PEAK_RETURN 0.0% 초기화")
            log_to_all (COL_SUMM, log_msg)

        return

# ==============================================================================
# ----------------------------------------------------
# 📊 [매매 일지 기록 함수 - 중복 체크 키 개선]
# ----------------------------------------------------
def log_to_sheet_col(col, trade_log_text):
    """
    📊 [구글 시트 TRADING 탭 실시간 매매 일지 기록 - 기존 2행 복사 후 새 행 추가 방식]
    - 기존 2행의 설정 값(B~N열 등)을 그대로 가져오되, O열 등 이전 로그는 초기화합니다.
    - A열(시간)과 지정한 열만 새로 업데이트하여 2행에 삽입합니다.
    """
    try:
        now_str = dt_module.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")

    # 열 번호 변환 (예: 'R' -> 18, 19 -> 19, 'O' -> 15)
    try:
        if isinstance(col, str) and col.strip().isalpha():
            col_str = col.strip().upper()
            c_idx = 0
            for char in col_str:
                c_idx = c_idx * 26 + (ord(char) - ord('A') + 1)
        else:
            c_idx = int(col)
        c_idx = max(1, c_idx)
    except Exception:
        c_idx = 1


    def _worker(time_stamp, target_col_idx, log_msg):
        try:
            sa_path = globals().get('SERVICE_ACCOUNT') or globals().get('SERVICE_ACCOUNT_FILE') or globals().get('SERVICE_ACCOUNT_PATH')
            cfg_path = globals().get('CONFIG_PATH', 'config.json')

            if not sa_path:
                return

            scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
            try:
                from google.oauth2.service_account import Credentials
                creds = Credentials.from_service_account_file(sa_path, scopes=scope)
            except ImportError:
                import oauth2client.service_account
                creds = oauth2client.service_account.ServiceAccountCredentials.from_json_keyfile_name(sa_path, scope)

            client = gspread.authorize(creds)

            with open(cfg_path, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            spreadsheet_id = cfg.get("SPREADSHEET_ID")
            
            sheet = client.open_by_key(spreadsheet_id).worksheet("TRADING")

            # -------------------------------------------------------------
            # 🎯 기존 2행 데이터를 가져와서 복사
            # -------------------------------------------------------------
            try:
                existing_row_2 = sheet.row_values(2)
            except Exception:
                existing_row_2 = []

            max_len = max(target_col_idx, len(existing_row_2), 1)
            new_row_data = [""] * max_len

            # 1. 기존 2행 데이터 복사
            for idx, val in enumerate(existing_row_2):
                new_row_data[idx] = val


            # 🚨 2. [수정] O열(15번째 열) 및 로그성 메시지 열 초기화
            # O열 (인덱스 14 = 15번째 열)을 기본적으로 비워둡니다.
            O_COL_IDX = 15  # O열
            if len(new_row_data) >= O_COL_IDX:
                new_row_data[O_COL_IDX - 1] = ""

            # 3. A열(시간)과 이번에 지정한 target 열만 새 로그로 업데이트
            new_row_data[0] = str(time_stamp)

            # 💡 대괄호 대신 .get()을 사용하여 키가 없더라도 에러 없이 기본값을 사용하도록 방어합니다.
            new_row_data[1] = LIVE_CONFIG.get("QUANT_MARKET_STATE", "RANGE") 
            new_row_data[2] = LIVE_CONFIG.get("QUANT_TREND_DIRECTION", "NEUTRAL")          

            new_row_data[3] = LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 10.0)          
            new_row_data[4] = LIVE_CONFIG.get("TRAILING_START_PERCENT", 1.0)          
            new_row_data[5] = LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.5)          
            new_row_data[6] = LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.0)    

            # 지정한 타겟 열에만 로그 메시지 입력
            new_row_data[target_col_idx - 1] = str(log_msg)

            # 4. 2행 위치에 새 줄 삽입
            sheet.insert_row(new_row_data, 2, value_input_option='USER_ENTERED')

        except Exception as err:
            if 'log_to_file' in globals():
                log_to_file(f"❌ [시트 스레드 에러]: {type(err).__name__} - {err}")

    t = threading.Thread(target=_worker, args=(now_str, c_idx, trade_log_text), daemon=True)
    t.start()
    return True

# ==============================================================================
def calculate_rsi(series, period=14):
    """RSI(상대강도지수) 계산 함수"""
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    
    rs = gain / (loss + 1e-9)  # 0으로 나누기 방지
    rsi = 100 - (100 / (1 + rs))
    return rsi.iloc[-1]

# ==============================================================================
def is_oversold_condition(df, rsi_threshold=25.0, drop_threshold=-2.5):
    """
    지나친 단기 과낙폭(Oversold) 구간인지 판별하는 안전장치 함수
    - rsi_threshold: RSI가 25.0 이하이면서 (AND)
    - drop_threshold: 최근 10개 봉(분) 최고가 대비 -2.5% 이상 '단기 급락'했을 때만 발동
    """
    if df is None or len(df) < 15:
        return False

    try:
        # 1. 종가 기준 RSI 계산
        close_prices = df['stck_prpr'].astype(float)
        current_rsi = calculate_rsi(close_prices, period=14)

        # 2. 🎯 [수정] 당일 전체 고점이 아닌 '최근 10개 봉' 기준 고점 대비 단기 낙폭 계산 (%)
        recent_high_price = float(df['stck_hgpr'].iloc[-10:].max())
        current_price = float(close_prices.iloc[-1])
        drop_rate = ((current_price - recent_high_price) / recent_high_price) * 100

        # 3. 🎯 [수정] or -> and 조건으로 변경 (RSI 과매도 + 단기 폭락이 동시에 터져야 발동)
        if current_rsi <= rsi_threshold and drop_rate <= drop_threshold:
            log_msg = (f"⚠️ [과낙폭 감지] RSI: {current_rsi:.1f} (기준: {rsi_threshold}), 최근단기낙폭: {drop_rate:.2f}% (기준: {drop_threshold}%)")
            log_to_all (COL_SUMM, log_msg)

            return True

    except Exception as e:
        log_to_file(f"⚠️ [과매도 판별 오류]: {e}")
        
    return False
# ==============================================================================
# 📥 execute_order
# called by execute_decision - data_thread
# called by data_thread
# called by run_stop_loss_engine - stop_loss_thread
# called by telegram_thread
# ==============================================================================
# 💡 전역 주문 락 및 연사 방지 변수
ORDER_LOCK = threading.Lock()
LAST_ORDER_TIMESTAMP = 0.0

def execute_order(ticker, side, qty):
    """
    시장가 주문 집행 및 구글 시트 TRADING 탭 K 컬럼 실시간 매매 내역 기록 엔진
    - side: 'BUY' 또는 'SELL'
    - Threading Lock 및 쿨타임 적용으로 중복/연속 주문 100% 차단
    """
    global TODAY_TRADE_COUNT, LAST_ORDER_TIMESTAMP
    # ============================================================
    # 🚨 [최우선 시간 가드] 15:20 이후 신규 매수(BUY) 원천 차단
    # ============================================================
    now_time = datetime.now().time()
    
    # 15:20 이후이고, 매수(BUY) 주문이며, 장외 강제 테스트 모드(FORCE_RUN)가 아닐 때 차단
    if side == "BUY" and now_time >= dtime(15, 20) and not FORCE_RUN_OUTSIDE_MARKET:
        log_msg = f"🚫 [주문 거부] 15:20 이후에는 신규 매수(BUY)가 불가능합니다. (시도시간: {now_time.strftime('%H:%M:%S')})"
        log_to_all(COL_SUMM, log_msg)
        return False
    # ============================================================
    # 주문 시뮬레이션
    # 실제 API는 호출하지 않고 모든 주문이 성공한 것처럼 처리
    # ============================================================
    if FORCE_RUN_OUTSIDE_MARKET:
        log_to_file(
            f"🧪 [SIMULATION] {side} {ticker} {qty}주 (가상주문)"
        )
        # 주문 시간 기록
        LAST_ORDER_TIMESTAMP = time.time()
        LIVE_CONFIG["LAST_ORDER_TIME"] = LAST_ORDER_TIMESTAMP
        # 당일 매매 횟수 증가
        TODAY_TRADE_COUNT += 1

        # 포지션 변경
        if side == "BUY":
            if ticker == KOR_LEV:
                LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH"
            elif ticker == KOR_INV:
                LIVE_CONFIG["CURRENT_POSITION"] = "BEARISH"
        else:
            LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"

        # 실제 주문과 동일한 로그 출력
        stock_name = (
            "레버리지"
            if ticker == KOR_LEV
            else "인버스"
            if ticker == KOR_INV
            else ticker
        )
        side_kor = "🟢▶️ 매수" if side == "BUY" else "🔴◀️ 매도"
        # 1. 딕셔너리에서 값을 가져올 때 안전하게 정수(int)로 변환
        max_day_tr  = int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 3))

        log_to_all(
            COL_DECI,
            f"{side_kor} : {stock_name}({int(qty)}주) [SIM]"
        )
        log_to_all(
            COL_SUMM,
            f"🧪 [SIMULATION] 주문 성공 ({side}) "
            f"| {TODAY_TRADE_COUNT}/{max_day_tr} "
            f"| 현재 포지션 : {LIVE_CONFIG['CURRENT_POSITION']}"
        )
        return True
    
    #################################################################################################################
    # 진짜 돌아가는 모드
    # 💡 [보호막 1] 스레드 주문 락 (동시에 2개 이상의 스레드가 주문 진입 불가)
    #################################################################################################################
    with ORDER_LOCK:
        now_ts = time.time()

        # 테스트 모드 체크
        if FORCE_RUN_OUTSIDE_MARKET:
            log_to_file(f"⚠️ [테스트모드] 실제 주문 차단: {ticker} {side} {qty}주")
            
            # 쿨타임 타임스탬프 기록
            LIVE_CONFIG["LAST_ORDER_TIME"] = time.time()
            
            # 포지션을 가상으로 매수한 것으로 변경하여 분할 매수 연사 차단
            if side == "BUY":
                if ticker == KOR_LEV:
                    LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH"
                elif ticker == KOR_INV:
                    LIVE_CONFIG["CURRENT_POSITION"] = "BEARISH"
            elif side == "SELL":
                LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"

            # 🌟 핵심: 상위 엔진이 "성공했구나"로 받아들이도록 True 반환
            return True

        if qty <= 0:
            return False

        # 1. 딕셔너리에서 값을 가져올 때 안전하게 정수(int)로 변환
        max_day_tr = int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 3))

        # 💡 [보호막 3] 당일 최대 매매 횟수 검사
        if side == "BUY" and TODAY_TRADE_COUNT >= max_day_tr:
            log_msg = (f"⛔ [매매 중단] 당일 최대 매매 횟수({TODAY_TRADE_COUNT}/{max_day_tr}회) 초과로 주문 거부")
            log_to_all (COL_SUMM, log_msg)
            return False

        # 💡 [핵심] 선제적 카운터 증가 (API 호출 전 먼저 잠가서 다른 스레드 침입 차단)
        TODAY_TRADE_COUNT += 1
        log_msg =(f"🌟 [매매 진행] 당일 매매 횟수 적용: ({TODAY_TRADE_COUNT}/{max_day_tr}회)")
        log_to_all (COL_SUMM, log_msg)

        tok = get_access_token()
        if not tok:
            log_to_file("❌ [주문 실패] 액세스 토큰을 획득하지 못해 주문을 취소합니다.")
            TODAY_TRADE_COUNT -= 1  # 토큰 실패 시 카운트 원복
            return False

        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
        tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"
        
        headers = {
            "content-type": "application/json",
            "authorization": f"Bearer {tok}",
            "appkey": CONFIG["APP_KEY"],
            "appsecret": CONFIG["APP_SECRET"],
            "tr_id": tr_id,
            "custtype": "P"
        }
        
        data = {
            "CANO": CONFIG.get("CANO"),
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "PDNO": ticker,
            "ORD_DVSN": "01",
            "ORD_QTY": str(int(qty)),
            "ORD_UNPR": "0"
        }
        
        try:
            res = requests.post(url, headers=headers, json=data)
            res_json = res.json()
            
            # 성공 여부 판단과 관계없이 주문 시도가 이뤄졌으므로 타임스탬프 갱신
            LAST_ORDER_TIMESTAMP = time.time()
            
            # 🎯 [핵심 수정 1] 계좌 동기화 덮어쓰기 방지용 타임스탬프 저장
            LIVE_CONFIG["LAST_ORDER_TIME"] = time.time()

            if res_json.get("rt_cd") == "0":
                ord_no = res_json.get("output", {}).get("ODNO", "알수없음")
                log_to_file(f"✅ [주문 성공] {side} 완료 | 주문번호: {ord_no} | {ticker} {qty}주")
                
                stock_name = "레버리지" if ticker == KOR_LEV else ("인버스" if ticker == KOR_INV else ticker)
                side_kor = "🟢▶️ 매수" if side == "BUY" else "🔴◀️ 매도"
                trade_log_text = f"{side_kor} : {stock_name}({int(qty)}주)"
                
                # 🎯 [핵심 수정 2] 매수 성공 시 해당 티커에 맞춰 CURRENT_POSITION 즉시 변경
                if side == "BUY":
                    if ticker == KOR_LEV:
                        LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH"
                    elif ticker == KOR_INV:
                        LIVE_CONFIG["CURRENT_POSITION"] = "BEARISH"
                elif side == "SELL":
                    # 청산/매도 시 우선 NEUTRAL 처리
                    LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
                # 매수/매도 메시지 출력
                log_to_all (COL_DECI, trade_log_text)

                # 1. 딕셔너리에서 값을 가져올 때 안전하게 정수(int)로 변환
                max_day_tr = int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 3))

                log_msg = (f"✅ 주문 성공 ({side}) | 당일 매매 횟수: {TODAY_TRADE_COUNT}/{max_day_tr} | 현재 포지션 설정: {LIVE_CONFIG['CURRENT_POSITION']}")
                log_to_all (COL_SUMM, log_msg)

                return True
            
            else:
                msg = res_json.get("msg1", "오류 메시지 없음")
                log_msg = (f"❌ [주문 실패] {res_json.get('rt_cd')} | {msg}")
                log_to_all (COL_SUMM, log_msg)

                # 증권사 거부/실패 시 카운터 복구
                TODAY_TRADE_COUNT -= 1
                return False
                
        except Exception as e:
            log_msg =(f"❌ [주문 API 호출 예외 발생]: {e}")
            log_to_all (COL_SUMM, log_msg)

            TODAY_TRADE_COUNT -= 1  # 예외 발생 시 카운터 복구
            return False

# ==============================================================================
# 🤖 실시간 분봉 동기화 및 메인 워커 루프
# Thread 1: 1분 주기 주가 데이터 수집 & 정량 분석 워커 스레드
# ==============================================================================
# =============================================================================
# 1. 📊 장세 감지 및 기술적 지표 계산 함수
# =============================================================================
def calculate_market_indicators(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """
    ATR, ADX, Slope, R2, BB Width, MA20, MA60, Vol_Ratio 지표 계산
    """
    df = df.copy()
    
    # 필수 컬럼 대응
    close_col = next((col for col in ['close', 'Close', '종가', 'CLOSE', 'current', 'stck_prpr'] if col in df.columns), None)
    high_col = next((col for col in ['high', 'High', '고가', 'HIGH', 'stck_hgpr'] if col in df.columns), close_col)
    low_col = next((col for col in ['low', 'Low', '저가', 'LOW', 'stck_lwpr'] if col in df.columns), close_col)
    volume_col = next((col for col in ['cntg_vol','volume', 'Volume', '거래량', 'VOLUME', 'acml_vol'] if col in df.columns), None)
    
    if not close_col:
        return df

    # ------------------------------------------------------------------
    # 🔒 수치형(Numeric) 변환 및 예외 처리 (문자열/쉼표 제거)
    # ------------------------------------------------------------------
    price_cols = list({close_col, high_col, low_col})
    if volume_col:
        price_cols.append(volume_col)

    for col in price_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(
                df[col].astype(str).str.replace(',', '').str.strip(), 
                errors='coerce'
            ).ffill().bfill().fillna(0.0)
    # ------------------------------------------------------------------

    # 1) ATR (Average True Range)
    high_low = df[high_col] - df[low_col]
    high_close = (df[high_col] - df[close_col].shift(1)).abs()
    low_close = (df[low_col] - df[close_col].shift(1)).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    df['ATR'] = tr.rolling(window=period).mean()
    df['ATR_Ratio'] = (df['ATR'] / df[close_col]) * 100

    # 2) ADX (Average Directional Index)
    up_move = df[high_col] - df[high_col].shift(1)
    down_move = df[low_col].shift(1) - df[low_col]
    
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    
    tr_smooth = tr.rolling(window=period).sum().replace(0, np.nan)
    plus_di = 100 * (pd.Series(plus_dm, index=df.index).rolling(window=period).sum() / tr_smooth)
    minus_di = 100 * (pd.Series(minus_dm, index=df.index).rolling(window=period).sum() / tr_smooth)
    
    di_sum = (plus_di + minus_di).replace(0, np.nan)
    dx = (abs(plus_di - minus_di) / di_sum) * 100
    df['ADX'] = dx.rolling(window=period).mean().fillna(0)

    # 3) 이동평균선(MA20, MA60) 및 Bollinger Band Width
    # df['MA20'] = df[close_col].rolling(window=20).mean()
    # df['MA60'] = df[close_col].rolling(window=60).mean()
    # 수정: 반응 속도를 올리기 위해 단기(5), 장기(20) 또는 (3, 10) 등으로 축소
    df['MA20'] = df[close_col].rolling(window=5).mean()    # 20 -> 5 (또는 3)
    df['MA60'] = df[close_col].rolling(window=20).mean()   # 60 -> 20 (또는 10)
    
    # std20 = df[close_col].rolling(window=20).std()
    # df['BB_Width'] = ((df['MA20'] + (std20 * 2)) - (df['MA20'] - (std20 * 2))) / df['MA20'] * 100
    # 볼린저밴드 및 거래량 기준선도 변경된 단기 이평(5)에 맞춤
    std5 = df[close_col].rolling(window=5).std()
    df['BB_Width'] = ((df['MA20'] + (std5 * 2)) - (df['MA20'] - (std5 * 2))) / df['MA20'] * 100

    # 4) 💡 [추가] 거래량 비율 (20분 평균 거래량 대비 현재 거래량 %)
    # if volume_col:
    #     vol_ma20 = df[volume_col].rolling(window=20).mean().replace(0, np.nan)
    #     df['Vol_Ratio'] = (df[volume_col] / vol_ma20) * 100
    # else:
    #     df['Vol_Ratio'] = 100.0  # 거래량 컬럼이 없을 때 통과용 기본값
    # 4) 거래량 비율 기준선도 20 -> 5로 단축
    if volume_col:
        vol_ma5 = df[volume_col].rolling(window=5).mean().replace(0, np.nan)
        df['Vol_Ratio'] = (df[volume_col] / vol_ma5) * 100
    else:
        df['Vol_Ratio'] = 100.0

    # 5) Linear Regression (Slope & R2) - 최근 12개 1분봉 기준
    # window = 12
    # 5) 추세 기울기(Slope) 계산 캔들 개수 단축
    # 기존: 12개 봉 (12분)
    # 수정: 5~6개 봉으로 단축하면 기울기 변화 감지가 훨씬 빨라집니다.
    window = 6  # 12 -> 6 으로 변경

    slopes = [0.0] * len(df)
    r2_scores = [0.0] * len(df)
    
    closes = df[close_col].values
    for i in range(window - 1, len(df)):
        y = closes[i - window + 1 : i + 1]
        x = np.arange(window)
        slope, intercept, r_value, p_value, std_err = linregress(x, y)
        slopes[i] = (slope / y[-1]) * 100 if y[-1] != 0 else 0.0
        r2_scores[i] = r_value ** 2

    df['Slope'] = slopes
    df['R2'] = r2_scores

    return df

# =============================================================================

def detect_market_state(df: pd.DataFrame) -> dict:
    """
    [고도화] 이평선 정/역배열 + 최근 3봉 평균 필터링 + 거래량 분출 조건 결합
    """
    default_config = {
        "state": "RANGE",
        "trail_start": 1.0,
        "trail_stop": 0.5,
        "hard_stop": -1.0
    }

    # 최소 60개 분봉 데이터 확보 필요 (60분 이동평균선 계산용)
    if len(df) < 60:
        return default_config

    df_ind = calculate_market_indicators(df)
    
    # 최근 3개 캔들의 평균 지표 사용 (노이즈 방지)
    recent_3 = df_ind.tail(3)
    
    adx = recent_3['ADX'].mean()
    atr_ratio = recent_3['ATR_Ratio'].mean()
    slope = recent_3['Slope'].mean()
    r2 = recent_3['R2'].mean()
    vol_ratio = recent_3.get('Vol_Ratio', pd.Series([100.0])).mean()  # 💡 거래량 비율 (3봉 평균)
    
    # 마지막 캔들 기준 가격 및 이동평균선
    latest = df_ind.iloc[-1]
    close = latest.get('stck_prpr', latest.get('close', 0))
    ma20 = latest.get('MA20', close)
    ma60 = latest.get('MA60', close)

    # 이평선 정배열/역배열 여부 (추세 검증용)
    is_bullish_ma = (close > ma20) and (ma20 >= ma60)
    is_bearish_ma = (close < ma20) and (ma20 <= ma60)

    # 임계값 설정
    ATR_HIGH_THRESHOLD = 1.2
    ADX_STRONG = 22.0
    ADX_WEAK = 15.0
    R2_THRESHOLD = 0.45
    SLOPE_THRESHOLD = 0.04
    VOL_THRESHOLD = 120.0  # 💡 평소(20분 평균) 거래량 대비 120% 이상일 때만 강한 추세 인정

    # 1. 고변동성 위기 장세
    if atr_ratio >= ATR_HIGH_THRESHOLD:
        return {
            "state": "HIGH_VOLATILITY",
            # "trail_start": 1.5,
            # "trail_stop": 1.0,
            # "hard_stop": -2.0
             "trail_start": 0.7,
             "trail_stop": 0.3,
             "hard_stop": -0.7
         }

    # 2. 강한 상승 추세 (지표 + 정배열 + 거래량 분출 조건 필수)
    if adx >= ADX_STRONG and r2 >= R2_THRESHOLD and slope > SLOPE_THRESHOLD and is_bullish_ma and vol_ratio >= VOL_THRESHOLD:
        return {
            "state": "STRONG_UP",
            # "trail_start": 1.5,  # 🔥 공격적 추세 추적
            # "trail_stop": 0.6,
            # "hard_stop": -1.4
            "trail_start": 0.7,
            "trail_stop": 0.3,
            "hard_stop": -0.7
        }

    # 3. 강한 하락 추세 (지표 + 역배열 + 투매 거래량 분출 조건 필수)
    if adx >= ADX_STRONG and r2 >= R2_THRESHOLD and slope < -SLOPE_THRESHOLD and is_bearish_ma and vol_ratio >= VOL_THRESHOLD:
        return {
            "state": "STRONG_DOWN",
            # "trail_start": 1.4,  # 🛡️ 빠른 익절 확정
            # "trail_stop": 0.6,
            # "hard_stop": -1.3
            "trail_start": 0.7,
            "trail_stop": 0.3,
            "hard_stop": -0.7
        }

    # 4. 완만한 상승
    if slope > 0 and (ADX_WEAK <= adx < ADX_STRONG or r2 < R2_THRESHOLD or close > ma20):
        return {
            "state": "WEAK_UP",
            # "trail_start": 0.8,
            # "trail_stop": 0.3,
            # "hard_stop": -1.0
            "trail_start": 0.6,
            "trail_stop": 0.3,
            "hard_stop": -0.6
        }

    # 5. 완만한 하락
    if slope < 0 and (ADX_WEAK <= adx < ADX_STRONG or r2 < R2_THRESHOLD or close < ma20):
        return {
            "state": "WEAK_DOWN",
            # "trail_start": 0.8,
            # "trail_stop": 0.3,
            # "hard_stop": -1.0
            "trail_start": 0.6,
            "trail_stop": 0.3,
            "hard_stop": -0.6
        }

    # 6. 횡보 장세
    return {
        "state": "RANGE",
        # "trail_start": 0.9,
        # "trail_stop": 0.4,
        # "hard_stop": -1.0
        "trail_start": 0.6,
        "trail_stop": 0.3,
        "hard_stop": -0.6
    }

# =============================================================================
# 2. 🎛️ 6단계 장세별 퀀트 분석 엔진
# =============================================================================
def master_quant_engine(df: pd.DataFrame) -> dict:
    """
    통합 퀀트 엔진: 장세를 6단계로 판별 후 전략 분기 수행 (순수 Quant 전용)
    """
    if df is None or len(df) < 20:
        return {
            "QUANT_MARKET_STATE": "RANGE",
            "QUANT_TREND_DIRECTION": "NEUTRAL",
            # "SIGNAL": "NEUTRAL",
            "IS_LOWEST_ZONE": False,
            "IS_HIGHEST_ZONE": False,
            "REASON": "데이터 수량 부족 (최소 20개 필요)"
        }

    market_state = detect_market_state(df)

    LIVE_CONFIG["QUANT_MARKET_STATE"] = market_state["state"]
    LIVE_CONFIG["TRAILING_START_PERCENT"] = market_state["trail_start"]
    LIVE_CONFIG["TRAILING_STOP_PERCENT"] = market_state["trail_stop"]
    LIVE_CONFIG["HARD_STOP_PERCENT"] = abs(market_state["hard_stop"])  # 👈 하드스탑 반영

    close_col = next((col for col in ['close', 'Close', '종가', 'CLOSE', 'current', 'stck_prpr'] if col in df.columns), None)
    latest_close = df[close_col].iloc[-1] if close_col else 0

    # 극단 구간 판별 (볼린저 밴드 기준)
    ma20 = df[close_col].rolling(20).mean().iloc[-1]
    std20 = df[close_col].rolling(20).std().iloc[-1]
    lower_band = ma20 - (std20 * 2)
    upper_band = ma20 + (std20 * 2)

    is_lowest = latest_close <= lower_band
    is_highest = latest_close >= upper_band

    # 국면별 전략 및 매매 방향 지정
    if market_state["state"] == "STRONG_UP":
        signal = "BULLISH"
        reason = "강한 상승 추세: 레버리지 추세 추종"
    elif market_state["state"] == "WEAK_UP":
        signal = "BULLISH" if latest_close >= ma20 else "NEUTRAL"
        reason = "완만한 상승: EMA/MA20 눌림목 매수 타점"
    elif market_state["state"] == "STRONG_DOWN":
        signal = "BEARISH"
        reason = "강한 하락 추세: 인버스 스위칭 또는 현금화"
    elif market_state["state"] == "WEAK_DOWN":
        signal = "NEUTRAL"
        reason = "완만한 하락: 신규 진입 자제 및 관망"
    elif market_state["state"] == "HIGH_VOLATILITY":
        signal = "NEUTRAL"
        reason = "고변동성 위험 감지: 신규 매수 차단 및 리스크 관리"
    else:  # RANGE
        if is_lowest:
            signal = "BULLISH"
            reason = "박스권 하단 반등 타점 (BULLISH)"
        elif is_highest:
            signal = "BEARISH"
            reason = "박스권 상단 돌파 실패/맞고 하락 타점 (BEARISH)"
        else:
            signal = "NEUTRAL"
            reason = "박스권 중앙 관망"

    #
    log_to_all (COL_SUMM,f"master_quant_engine\n>> QUANT_MARKET_STATE ={market_state["state"]}\n>> QUANT_TREND_DIRECTION={signal}\nTRAILING_START_PERCENT={market_state["trail_start"]}\nTRAILING_STOP_PERCENT={market_state["trail_stop"]}\nHARD_STOP_PERCENT={market_state["hard_stop"]}")
    #
    
    LIVE_CONFIG["TRAILING_START_PERCENT"] = market_state["trail_start"]
    LIVE_CONFIG["TRAILING_STOP_PERCENT"] = market_state["trail_stop"]
    LIVE_CONFIG["HARD_STOP_PERCENT"] = abs(market_state["hard_stop"])  # 👈 하드스탑 반영

    return {
        "QUANT_MARKET_STATE": market_state["state"],        # 퀀트 자체 장세
        "QUANT_TREND_DIRECTION": signal,          # 퀀트 자체 방향성
        # "SIGNAL": signal,                         # 기존 레거시 호환용 (필요시)
        "IS_LOWEST_ZONE": is_lowest,
        "IS_HIGHEST_ZONE": is_highest,
        "REASON": reason
    }

# =============================================================================

def calculate_support_resistance(df):
    """
    차트 기반 동적 지지선/저항선 % 계산 함수
    (최근 20개 분봉 기준 현재가 대비 지지/저항 퍼센트 반환)
    """
    try:
        if df is None or df.empty:
            log_to_file("⚠️ [지지/저항 계산 실패] df가 None이거나 비어있습니다.")
            return 0.0, 0.0

        if len(df) < 20:
            log_to_file(f"⚠️ [지지/저항 계산 스킵] 데이터 개수 부족 ({len(df)}개 < 20개)")
            return 0.0, 0.0

        # 종가 컬럼 찾기
        close_col = next((c for c in ['close', 'Close', '종가', 'CLOSE', 'stck_prpr'] if c in df.columns), None)
        if not close_col:
            log_to_file(f"⚠️ [지지/저항 계산 실패] 종가 컬럼을 찾을 수 없음. 현재 컬럼들: {list(df.columns)}")
            return 0.0, 0.0

        recent_df = df.tail(20)

        # 💡 핵심: 쉼표(,) 제거 및 숫자 변환 (문자열 타입 문제 방지)
        closes = recent_df[close_col].astype(str).str.replace(',', '').astype(float)

        current_price = closes.iloc[-1]  # 가장 최근 종가
        if current_price <= 0:
            log_to_file("⚠️ [지지/저항 계산 실패] 현재가가 0 이하입니다.")
            return 0.0, 0.0

        support_price = closes.min()     # 최근 20봉 최저가
        resistance_price = closes.max()  # 최근 20봉 최고가

        # 퍼센트(%) 계산 (현재가 기준 차이)
        support_pct = round(((support_price - current_price) / current_price) * 100.0, 2)
        resistance_pct = round(((resistance_price - current_price) / current_price) * 100.0, 2)

        return support_pct, resistance_pct

    except Exception as e:
        log_to_file(f"❌ [calculate_support_resistance 내부 에러 발생]: {e}")
        return 0.0, 0.0

# -----------------------------------------------------------------
# 💡 미선언 함수 대비 자체 폴백(Fallback) 지지선/저항선 계산 함수
# -----------------------------------------------------------------
def calculate_support_resistance_fallback(df, window=20):
    try:
        close_col = next((col for col in ['close', 'Close', '종가', 'CLOSE', 'current', 'stck_prpr'] if col in df.columns), None)
        high_col = next((col for col in ['high', 'High', '고가', 'HIGH', 'stck_hgpr'] if col in df.columns), close_col)
        low_col = next((col for col in ['low', 'Low', '저가', 'LOW', 'stck_lwpr'] if col in df.columns), close_col)
        
        if close_col and len(df) >= 2:
            sup = float(df[low_col].tail(window).min())
            res = float(df[high_col].tail(window).max())
            return sup, res
    except Exception:
        pass
    return 0.0, 0.0

# -----------------------------------------------------------------
# 1. 시간 및 장세 상태 가드 체크
# -----------------------------------------------------------------
def check_market_time_guards(now, is_initialized_today, df_lev, df_inv):
    """장전 준비, 장외 시간 대기, 장 초반 가드 처리"""
    current_time = now.time()
    current_time_str = now.strftime("%H%M")
    is_weekday = now.weekday() < 5
    is_market_hours = dtime(9, 0) <= current_time < dtime(15, 30)

    # 08:50 하루 1회 워밍업
    if current_time_str == "0850":
        if not is_initialized_today:
            log_to_file("📥 [장전 준비] 전일 데이터 사전 워밍업 중...\n")
            try:
                df_lev = fetch_minutes_only_from_kor(KOR_LEV)
                df_inv = fetch_minutes_only_from_kor(KOR_INV)
            except Exception as warm_e:
                log_to_file(f"⚠️ [사전 데이터 로드 예외] {warm_e}\n")
        return "WAIT", True, df_lev, df_inv

    # 평일 장외 시간 대기
    if not FORCE_RUN_OUTSIDE_MARKET and not (is_weekday and is_market_hours):
        log_to_file("🌙 장외 시간 - 대기중(data_thread)")
        return "SLEEP_5M", False, df_lev, df_inv

    # 장 초반 가드 (09:00 ~ 09:10)
    is_early_guard = dtime(9, 0) <= current_time < dtime(9, 5)
    if is_early_guard:
        log_to_file("⏱️ [장 초반 가드] 시세 수집 및 차트 분석 중 (신규 주문은 09:10 이후 집행)")

    return "PROCEED", False, df_lev, df_inv

# -----------------------------------------------------------------
# 2. 장 마감 청산 타임가드
# -----------------------------------------------------------------
def check_market_closing_clear(current_time_str, is_market_closing_cleared):
    """장 마감 전 동시호가 강제 청산 (수익률 기반 차등 청산)"""
    
    # 15시 20분 정각 알림 로그
    if current_time_str == "1520":
        log_msg = "⏱️ [장 마감 타임가드] 동시호가 진입 전 포지션 점검 및 청산 준비를 시작합니다."
        log_to_all(COL_SUMM, log_msg)

    # 15시 20분 이후부터 15시 30분 전까지 계속 모니터링하며 청산 수행
    if "1520" <= current_time_str < "1530" and not is_market_closing_cleared:
        total_eval, cash, holdings = account_balance()
        
        for target_ticker in [KOR_LEV, KOR_INV]:
            if target_ticker in holdings:
                qty_to_sell = holdings[target_ticker].get("qty", 0)
                pname = holdings[target_ticker].get("pname", target_ticker)
                
                # 📌 수익률 가져오기 (사용하시는 API/함수의 잔고 딕셔너리 키 이름에 맞게 수정 필요)
                # 보통 'profit_rt', 'evlu_pfls_rt', 'returns' 등의 이름을 씁니다.
                profit_rate = float(holdings[target_ticker].get("profit_rt", 0.0)) 
                
                if qty_to_sell > 0:
                    old_cash = cash
                    
                    # 🔴 [조건 1: 수익이 마이너스(-)인 경우] -> 15시 20분이 되자마자 (즉시) 손절 매도
                    if profit_rate < 0:
                        if current_time_str >= "1520":
                            if execute_order(target_ticker, "SELL", qty_to_sell):
                                total_eval, cash, holdings = wait_for_cash(old_cash)
                                log_msg = f"📉 [마이너스 즉시 손절] {pname} (수익률: {profit_rate}%) {qty_to_sell}주 조기 매도 완료"
                                log_to_all(COL_SUMM, log_msg)
                    
                    # 🟢 [조건 2: 수익이 플러스(+)인 경우] -> 기존대로 15시 28분 ~ 30분 사이에 익절 매도
                    elif profit_rate >= 0:
                        if "1528" <= current_time_str < "1530":
                            if execute_order(target_ticker, "SELL", qty_to_sell):
                                total_eval, cash, holdings = wait_for_cash(old_cash)
                                log_msg = f"📈 [플러스 장마감 익절] {pname} (수익률: {profit_rate}%) {qty_to_sell}주 매도 완료"
                                log_to_all(COL_SUMM, log_msg)
                                return True # 정상 익절 완료 처리

    return is_market_closing_cleared

# -----------------------------------------------------------------
# 4. 차트 패턴 & 지지선 기반 매매 스위칭 제어
# -----------------------------------------------------------------
# def evaluate_strategy(df_lev, current_quant_state):
#     """
#     최종 매매 스위칭 및 리스크 제어 (Pure Quant 전용 - 퀀트 지표 실시간 연동 버전)
#     """

#     # 1. 퀀트 방향성 결정
#     q_dir = str(LIVE_CONFIG.get("QUANT_TREND_DIRECTION", "NEUTRAL")).strip().upper()
    
#     if q_dir in ["UP", "BULL", "BUY", "BULLISH"]:
#         final_direction = "BULLISH"
#     elif q_dir in ["DOWN", "BEAR", "SELL", "BEARISH"]:
#         final_direction = "BEARISH"
#     else:
#         final_direction = "NEUTRAL"

#     # 지지 / 저항선 계산
#     calc_sup, calc_res = calculate_support_resistance(df_lev) if 'calculate_support_resistance' in globals() else calculate_support_resistance_fallback(df_lev)
#     support_price, resistance_price = float(calc_sup), float(calc_res)
#     LIVE_CONFIG["SUPPORT_PRICE"], LIVE_CONFIG["RESISTANCE_PRICE"] = support_price, resistance_price

#     # 2. 상태 변수 세팅
#     current_position = str(LIVE_CONFIG.get("CURRENT_POSITION", "NONE")).strip().upper()
#     close_col = next((col for col in ['close', 'Close', '종가', 'stck_prpr'] if col in df_lev.columns), None)
#     current_close = float(df_lev[close_col].iloc[-1]) if close_col else 0.0

#     # ====================================================================
#     # 📊 [퀀트 지표 실시간 계산 및 LIVE_CONFIG 업데이트]
#     # ====================================================================
    
#     # ① RISK_LEVEL 계산 (장세 및 변동성 기반 위험도 평가)
#     state_upper = str(current_quant_state).strip().upper()
#     if "HIGH_VOLATILITY" in state_upper:
#         risk_level = "HIGH"
#     elif "STRONG" in state_upper:
#         risk_level = "MEDIUM"
#     else:
#         risk_level = "LOW"
#     LIVE_CONFIG["RISK_LEVEL"] = risk_level

#     # ② PATTERN_DETECTED & PATTERN_COMPLETION 계산 (지지/저항선 기반 국면 분석)
#     pattern_detected = "NEUTRAL_ZONE"
#     pattern_completion = 0.0

#     if support_price > 0 and resistance_price > 0 and current_close > 0:
#         total_range = resistance_price - support_price
        
#         if total_range > 0:
#             price_position_pct = ((current_close - support_price) / total_range) * 100
#             price_position_pct = max(0.0, min(100.0, price_position_pct))

#             if current_close >= (resistance_price * 0.995):
#                 pattern_detected = "RESISTANCE_TEST"
#                 pattern_completion = 100.0
#             elif current_close <= (support_price * 1.005):
#                 pattern_detected = "SUPPORT_TEST"
#                 pattern_completion = 100.0
#             elif final_direction == "BULLISH":
#                 pattern_detected = "BULLISH_CHANNEL_PROGRESS"
#                 pattern_completion = round(price_position_pct, 1)
#             elif final_direction == "BEARISH":
#                 pattern_detected = "BEARISH_CHANNEL_PROGRESS"
#                 pattern_completion = round(100.0 - price_position_pct, 1)
#             else:
#                 pattern_detected = "RANGE_CONSOLIDATION"
#                 pattern_completion = round(price_position_pct, 1)

#     LIVE_CONFIG["PATTERN_DETECTED"] = pattern_detected
#     LIVE_CONFIG["PATTERN_COMPLETION"] = pattern_completion
#     # ====================================================================

#     # 🎯 [신규 추가] 최고점(HIGHEST) / 최저점(LOWEST) Zone 도달 여부 판별
#     if support_price > 0 and resistance_price > 0 and current_close > 0:
#         is_highest = current_close >= (resistance_price * 0.995)
#         is_lowest = current_close <= (support_price * 1.005)
        
#         LIVE_CONFIG["IS_HIGHEST_ZONE"] = is_highest
#         LIVE_CONFIG["IS_LOWEST_ZONE"] = is_lowest
#     else:
#         LIVE_CONFIG["IS_HIGHEST_ZONE"] = False
#         LIVE_CONFIG["IS_LOWEST_ZONE"] = False

#     # 3. 라인 붕괴 여부 계산
#     is_support_broken = False
#     if close_col and len(df_lev) >= 2:
#         prev_close = float(df_lev[close_col].iloc[-2])
#         if current_position == "BULLISH" and support_price > 0 and current_close < support_price and prev_close < support_price:
#             is_support_broken = True
#         elif current_position == "BEARISH" and resistance_price > 0 and current_close > resistance_price and prev_close > resistance_price:
#             is_support_broken = True

#     # 4. 매매 제어 분기
#     # [제어 1] 고변동성 장세 진입 차단
#     if current_quant_state == "HIGH_VOLATILITY":
#         if LIVE_CONFIG.get("LAST_LOG_STATE") != "HIGH_VOLATILITY":
#             log_to_all(COL_SUMM, f"🚨 [HIGH_VOLATILITY 경보] 이상 고변동성 장세! 진입 차단. (Risk: {risk_level})")
#             LIVE_CONFIG["LAST_LOG_STATE"] = "HIGH_VOLATILITY"

#     # [제어 2] 지지/저항 라인 붕괴 시 스위칭
#     elif is_support_broken:
#         action = "BEARISH" if (final_direction == "BEARISH" or current_quant_state in ["WEAK_DOWN", "STRONG_DOWN"]) else "NEUTRAL"
#         if action in ["BULLISH", "BEARISH"] and current_position != action:
#             log_to_all(COL_SUMM, f"💥 [라인 붕괴] 포지션 스위칭({action}) 집행. (Risk: {risk_level})")
#             LIVE_CONFIG["CURRENT_POSITION"] = action
#             execute_decision(action)
#         else:
#             LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"

#     # [제어 3] 일반 스위칭 판단 (BULLISH <-> BEARISH) - 서서히 움직일 때는 2회, 급변 시 1회
#     else:
#         state_score_map = {
#             "STRONG_UP": 3,
#             "WEAK_UP": 2,
#             "RANGE": 1,
#             "WEAK_DOWN": 0,
#             "STRONG_DOWN": -1,
#             "HIGH_VOLATILITY": -99
#         }
        
#         prev_quant_state = LIVE_CONFIG.get("PREV_QUANT_STATE", current_quant_state)
        
#         prev_score = state_score_map.get(str(prev_quant_state).upper(), 1)
#         curr_score = state_score_map.get(state_upper, 1)
#         is_sudden_jump = abs(curr_score - prev_score) >= 2
        
#         LIVE_CONFIG["PREV_QUANT_STATE"] = current_quant_state

#         # 💡 서서히 움직일 때의 확인 횟수를 최대 2회로 단축 (고변동성 장세만 안전을 위해 2회 유지하되, 나머지는 2회 또는 1회로 간소화)
#         if "HIGH_VOLATILITY" in state_upper:
#             REQUIRED_STREAK = 2  # 기존 3회에서 2회로 단축
#         elif "STRONG" in state_upper:
#             REQUIRED_STREAK = 2  # 기존 3회에서 2회로 단축
#         else:
#             REQUIRED_STREAK = 2  # 일반/약한 장세도 모두 2회로 통일

#         if current_position in ["NONE", "CASH", "NEUTRAL", ""] and final_direction in ["BULLISH", "BEARISH"]:
#             log_to_all(COL_SUMM, f"🔵 [신규진입] 포지션({final_direction}) 설정 [Pattern: {pattern_detected}, Risk: {risk_level}]")
#             LIVE_CONFIG["CURRENT_POSITION"] = final_direction
#             execute_decision(final_direction)

#         elif (current_position == "BULLISH" and final_direction == "BEARISH") or \
#              (current_position == "BEARISH" and final_direction == "BULLISH"):
             
#             # 2단계 이상 급변 시에는 횟수 확인 없이 즉시(1회) 스위칭
#             if is_sudden_jump:
#                 log_to_sheet_col(COL_DECI, "⚡ [급변 스위칭 확정]")
#                 log_to_all(COL_SUMM, f"⚡ [장세 급변 스위칭] {prev_quant_state} -> {current_quant_state} (2단계 이상 급변 감지) 대기 없이 즉시 스위칭 ({current_position} -> {final_direction})")
#                 LIVE_CONFIG["CURRENT_POSITION"] = final_direction
#                 LIVE_CONFIG["PENDING_STREAK"] = 0
#                 execute_decision(final_direction)
#             else:
#                 # 서서히 움직일 때는 2회 연속 확인 후 스위칭
#                 pending_dir = LIVE_CONFIG.get("PENDING_DIRECTION")
#                 streak_count = LIVE_CONFIG.get("PENDING_STREAK", 0)
                
#                 if pending_dir == final_direction:
#                     streak_count += 1
#                 else:
#                     LIVE_CONFIG["PENDING_DIRECTION"] = final_direction
#                     streak_count = 1
                    
#                 LIVE_CONFIG["PENDING_STREAK"] = streak_count
                
#                 if streak_count >= REQUIRED_STREAK:
#                     log_to_sheet_col(COL_DECI, "🔵 [패턴][스위칭 확정]")
#                     log_to_all(COL_SUMM, f"🔵 [패턴][스위칭 확정] 장세[{current_quant_state}] 조건 충족 - {streak_count}회 연속 유지 ({current_position} -> {final_direction}) 전환 [Pattern Comp: {pattern_completion}%]")
#                     LIVE_CONFIG["CURRENT_POSITION"] = final_direction
#                     LIVE_CONFIG["PENDING_STREAK"] = 0
#                     #################################
#                     execute_decision(final_direction)
#                 else:
#                     log_to_all(COL_SUMM, f"⏳ [패턴][스위칭 대기] 장세[{current_quant_state}] 적용 중 (필요: {REQUIRED_STREAK}회) - 현재 연속성 확인 중 ({streak_count}/{REQUIRED_STREAK})")

#         elif final_direction == current_position:
#             LIVE_CONFIG["PENDING_STREAK"] = 0
#             log_to_all(COL_SUMM, f"🟢 [패턴][포지션 유지] 디렉션 동일 ({final_direction})\n[Pattern: {pattern_detected} ({pattern_completion}%)]")

#         else:
#             LIVE_CONFIG["PENDING_STREAK"] = 0
#             log_to_all(COL_SUMM, f"⚪ [패턴][상태 유지] 현재:{current_position} | 목표:{final_direction}")

# evaluate_strategy 호출 전 df_lev 전처리 코드 추가
def preprocess_df(df):
    df = df.copy()
    # 1. 한투 API 컬럼명을 표준 컬럼명으로 변경
    rename_map = {
        'stck_prpr': 'close',
        'stck_oprc': 'open',
        'stck_hgpr': 'high',
        'stck_lwpr': 'low',
        'cntg_vol': 'volume'
    }
    df.rename(columns=rename_map, inplace=True)
    
    # 2. 문자열(str) 형태의 수치 데이터를 float 타입으로 일괄 변환
    num_cols = ['close', 'open', 'high', 'low', 'volume']
    for col in num_cols:
        if col in df.columns:
            df[col] = df[col].astype(float)
            
    return df

def evaluate_strategy(df_lev, current_quant_state):
    """
    최종 매매 스위칭 및 리스크 제어 (Pure Quant 전용 - 퀀트 지표 실시간 연동 버전)
    """

    # 1. 퀀트 방향성 결정
    q_dir = str(LIVE_CONFIG.get("QUANT_TREND_DIRECTION", "NEUTRAL")).strip().upper()
    
    if q_dir in ["UP", "BULL", "BUY", "BULLISH"]:
        final_direction = "BULLISH"
    elif q_dir in ["DOWN", "BEAR", "SELL", "BEARISH"]:
        final_direction = "BEARISH"
    else:
        final_direction = "NEUTRAL"

    # 지지 / 저항선 계산
    calc_sup, calc_res = calculate_support_resistance(df_lev) if 'calculate_support_resistance' in globals() else calculate_support_resistance_fallback(df_lev)
    support_price, resistance_price = float(calc_sup), float(calc_res)
    LIVE_CONFIG["SUPPORT_PRICE"], LIVE_CONFIG["RESISTANCE_PRICE"] = support_price, resistance_price

    # 2. 상태 변수 세팅
    current_position = str(LIVE_CONFIG.get("CURRENT_POSITION", "NONE")).strip().upper()
    close_col = next((col for col in ['close', 'Close', '종가', 'stck_prpr'] if col in df_lev.columns), None)
    current_close = float(df_lev[close_col].iloc[-1]) if close_col else 0.0

    # ====================================================================
    # 📊 [퀀트 지표 실시간 계산 및 LIVE_CONFIG 업데이트]
    # ====================================================================
    
    # ① RISK_LEVEL 계산 (장세 및 변동성 기반 위험도 평가)
    state_upper = str(current_quant_state).strip().upper()
    if "HIGH_VOLATILITY" in state_upper:
        risk_level = "HIGH"
    elif "STRONG" in state_upper:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"
    LIVE_CONFIG["RISK_LEVEL"] = risk_level

    # ② PATTERN_DETECTED & PATTERN_COMPLETION 계산 (지지/저항선 기반 국면 분석)
    pattern_detected = "NEUTRAL_ZONE"
    pattern_completion = 0.0

    if support_price > 0 and resistance_price > 0 and current_close > 0:
        total_range = resistance_price - support_price
        
        if total_range > 0:
            price_position_pct = ((current_close - support_price) / total_range) * 100
            price_position_pct = max(0.0, min(100.0, price_position_pct))

            if current_close >= (resistance_price * 0.995):
                pattern_detected = "RESISTANCE_TEST"
                pattern_completion = 100.0
            elif current_close <= (support_price * 1.005):
                pattern_detected = "SUPPORT_TEST"
                pattern_completion = 100.0
            elif final_direction == "BULLISH":
                pattern_detected = "BULLISH_CHANNEL_PROGRESS"
                pattern_completion = round(price_position_pct, 1)
            elif final_direction == "BEARISH":
                pattern_detected = "BEARISH_CHANNEL_PROGRESS"
                pattern_completion = round(100.0 - price_position_pct, 1)
            else:
                pattern_detected = "RANGE_CONSOLIDATION"
                pattern_completion = round(price_position_pct, 1)

    LIVE_CONFIG["PATTERN_DETECTED"] = pattern_detected
    LIVE_CONFIG["PATTERN_COMPLETION"] = pattern_completion
    # ====================================================================

    # 🎯 최고점(HIGHEST) / 최저점(LOWEST) Zone 도달 여부 판별
    if support_price > 0 and resistance_price > 0 and current_close > 0:
        is_highest = current_close >= (resistance_price * 0.995)
        is_lowest = current_close <= (support_price * 1.005)
        
        LIVE_CONFIG["IS_HIGHEST_ZONE"] = is_highest
        LIVE_CONFIG["IS_LOWEST_ZONE"] = is_lowest
    else:
        LIVE_CONFIG["IS_HIGHEST_ZONE"] = False
        LIVE_CONFIG["IS_LOWEST_ZONE"] = False

    # 3. 라인 붕괴 여부 계산
    is_support_broken = False
    if close_col and len(df_lev) >= 2:
        prev_close = float(df_lev[close_col].iloc[-2])
        if current_position == "BULLISH" and support_price > 0 and current_close < support_price and prev_close < support_price:
            is_support_broken = True
        elif current_position == "BEARISH" and resistance_price > 0 and current_close > resistance_price and prev_close > resistance_price:
            is_support_broken = True

    # 4. 매매 제어 분기
    # [제어 1] 고변동성 장세 진입 차단
    if current_quant_state == "HIGH_VOLATILITY":
        if LIVE_CONFIG.get("LAST_LOG_STATE") != "HIGH_VOLATILITY":
            log_to_all(COL_SUMM, f"🚨 [HIGH_VOLATILITY 경보] 이상 고변동성 장세! 진입 차단. (Risk: {risk_level})")
            LIVE_CONFIG["LAST_LOG_STATE"] = "HIGH_VOLATILITY"

    # [제어 2] 지지/저항 라인 붕괴 시 스위칭
    elif is_support_broken:
        action = "BEARISH" if (final_direction == "BEARISH" or current_quant_state in ["WEAK_DOWN", "STRONG_DOWN"]) else "NEUTRAL"
        if action in ["BULLISH", "BEARISH"] and current_position != action:
            log_to_all(COL_SUMM, f"💥 [라인 붕괴] 포지션 스위칭({action}) 집행. (Risk: {risk_level})")
            LIVE_CONFIG["CURRENT_POSITION"] = action
            execute_decision(action)
        else:
            LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"

    # [제어 3] 일반 매매 및 스위칭 판단 (즉시 1회 실행)
    else:
        LIVE_CONFIG["PREV_QUANT_STATE"] = current_quant_state

        # ① 신규 진입 (포지션이 없는 상태)
        if current_position in ["NONE", "CASH", "NEUTRAL", ""] and final_direction in ["BULLISH", "BEARISH"]:
            log_to_all(COL_SUMM, f"🔵 [신규진입] 포지션({final_direction}) 설정 [Pattern: {pattern_detected}, Risk: {risk_level}]")
            LIVE_CONFIG["CURRENT_POSITION"] = final_direction
            LIVE_CONFIG["PENDING_STREAK"] = 0
            execute_decision(final_direction)

        # ② 포지션 스위칭 (BULLISH <-> BEARISH 즉시 전환)
        # elif (current_position == "BULLISH" and final_direction == "BEARISH") or \
        #      (current_position == "BEARISH" and final_direction == "BULLISH"):
            
        #     log_to_sheet_col(COL_DECI, "⚡ [즉시 스위칭 확정]")
        #     log_to_all(COL_SUMM, f"⚡ [포지션 즉시 스위칭] 신호 전환 감지 ({current_position} -> {final_direction}) 즉시 실행 [Pattern Comp: {pattern_completion}%]")
            
        #     LIVE_CONFIG["CURRENT_POSITION"] = final_direction
        #     LIVE_CONFIG["PENDING_STREAK"] = 0
        #     execute_decision(final_direction)

        # ② 포지션 스위칭 (BULLISH <-> BEARISH 즉시 전환 및 NEUTRAL 청산)
        elif (current_position == "BULLISH" and final_direction == "BEARISH") or \
             (current_position == "BEARISH" and final_direction == "BULLISH"):
            
            log_to_sheet_col(COL_DECI, "⚡ [즉시 스위칭 확정]")
            log_to_all(COL_SUMM, f"⚡ [포지션 즉시 스위칭] 신호 전환 감지 ({current_position} -> {final_direction}) 즉시 실행 [Pattern Comp: {pattern_completion}%]")
            
            LIVE_CONFIG["CURRENT_POSITION"] = final_direction
            LIVE_CONFIG["PENDING_STREAK"] = 0
            execute_decision(final_direction)

        # 🆕 [추가] 목표 방향이 NEUTRAL로 바뀐 경우 기존 포지션 청산
        elif final_direction == "NEUTRAL" and current_position in ["BULLISH", "BEARISH"]:
            log_to_all(COL_SUMM, f"🧹 [포지션 청산] 방향성 중립(NEUTRAL) 전환에 따른 포지션 정리 ({current_position} -> NEUTRAL)")
            LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
            LIVE_CONFIG["PENDING_STREAK"] = 0
            execute_decision("NEUTRAL")  # 또는 청산 전용 함수/주문 호출

        # ③ 포지션 유지
        elif final_direction == current_position:
            LIVE_CONFIG["PENDING_STREAK"] = 0
            log_to_all(COL_SUMM, f"🟢 [패턴][포지션 유지] 디렉션 동일 ({final_direction})\n[Pattern: {pattern_detected} ({pattern_completion}%)]")

        # ④ 기타 상태 유지
        else:
            LIVE_CONFIG["PENDING_STREAK"] = 0
            log_to_all(COL_SUMM, f"⚪ [패턴][상태 유지] 현재:{current_position} | 목표:{final_direction}")

# -----------------------------------------------------------------
# 4. 차트 & 프리 마켓 노티피케이션 발송
# -----------------------------------------------------------------
# 중복 발송 방지용 전역 변수
last_pre_market_notified_minute = -1

def check_and_send_pre_market_notification():
    """장 시작 5분 전부터 1분 간격(8:55~8:59)으로 알림을 보냅니다."""
    global last_pre_market_notified_minute
    
    now = datetime.now()
    
    # 주말(토:5, 일:6) 제외
    if now.weekday() >= 5:
        return

    # 오전 8시 55분 ~ 8시 59분 사이 체크
    if now.hour == 8 and 55 <= now.minute <= 59:
        if last_pre_market_notified_minute != now.minute:
            remaining_min = 60 - now.minute  # 55분 -> 5분 전, 59분 -> 1분 전
            now_str = now.strftime("%H:%M:%S")
            
            msg = f"⏰ [장 시작 알림] 장 개장 {remaining_min}분 전입니다! ({now_str})"
            
            # 1. 텔레그램 발송 (사용 중인 텔레그램 전송 함수명으로 확인 필요)
            try:
                log_to_all (COL_SUMM, msg)
            except Exception as e:
                log_to_file(f"❌ 텔레그램 알림 실패: {e}")

            # 2. 파일 로그 및 구글 시트 동기화
            log_msg = (f"📢 {msg}")
            log_to_all (COL_SUMM, log_msg)

            # 해당 '분' 발송 완료 처리 (1분에 1번만 발송)
            last_pre_market_notified_minute = now.minute

    # 장 시작 후(09:00) 초기화
    elif now.hour == 9 and now.minute == 0:
        last_pre_market_notified_minute = -1
        
# =============================================================================
def check_and_reset_daily_state():
    """날짜 변경 시 당일 매매/손절 카운트 및 셧다운 플래그 일괄 초기화"""
    global TODAY_TRADE_COUNT, TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT
    global TRADING_SHUTDOWN_TODAY, trading_shutdown_flag

    state = load_trading_state()
    current_date = datetime.now().strftime("%Y-%m-%d")

    # 저장된 날짜와 오늘 날짜가 다른 경우 (새로운 날 시작)
    if state.get("LAST_TRADING_DATE") != current_date:
        log_to_file(f"🌅 [일일 상태 초기화] 날짜 변경 감지 ({state.get('LAST_TRADING_DATE')} -> {current_date})")

        # 1. 전역 변수 리셋
        TODAY_TRADE_COUNT = 0
        TODAY_LOSS_COUNT = 0
        TODAY_TOTAL_LOSS_COUNT = 0
        TRADING_SHUTDOWN_TODAY = False
        trading_shutdown_flag = False

        # 2. 상태 파일 데이터 업데이트 및 저장
        state["LAST_TRADING_DATE"] = current_date
        state["TODAY_LOSS_COUNT"] = 0
        state["TODAY_TOTAL_LOSS_COUNT"] = 0
        state["TRADING_SHUTDOWN_TODAY"] = False
        state["ENTRY_COUNT"] = {}
        state["PEAK_RETURN"] = {}

        save_trading_state(state)
        log_to_all(COL_SUMM, f"🧹 [시스템] {current_date} 장 시작 전 당일 매매/손절 상태 카운터 초기화 완료")

# =============================================================================
# 3. 🤖 메인 데이터 수집 & 6단계 스위칭 매매 스레드 (`data_thread`)
# =============================================================================
def data_thread():
    df_lev, df_inv = None, None
    log_to_file("🤖 [데이터 수집 & 스위칭 매매 엔진] 가동 시작")
    
    is_market_closing_cleared = False 
    is_initialized_today = False

    while True:
        try:
            now = datetime.now()
            today_str = now.strftime("%Y%m%d")

            # ⬇️ [추가] 매 루프마다 날짜 변경 여부 체크 및 초기화 수행 ⬇️
            check_and_reset_daily_state()

            # 🔔 [추가] 장 시작 전 알림 체크 (08:55 ~ 08:59)
            check_and_send_pre_market_notification()

            # 1. 시간 및 시간대 가드 체크
            status, is_init, df_lev, df_inv = check_market_time_guards(now, is_initialized_today, df_lev, df_inv)
            is_initialized_today = is_init
            if status == "WAIT":
                time.sleep(30); continue
            elif status == "SLEEP_5M":
                time.sleep(300); continue

            # 1-1. 초기화 및 과거 데이터 보충 (최소 60개 이상 확보)
            if df_lev is None or len(df_lev) < 60:
                log_to_file("🔄 [데이터 보충] 레버리지 과거 분봉 데이터 수집 중...")
                init_lev = fetch_minutes_only_from_kor(KOR_LEV)
                if init_lev is not None and not init_lev.empty:
                    df_lev = init_lev if df_lev is None else pd.concat([init_lev, df_lev]).drop_duplicates(keep='last').reset_index(drop=True)

            if df_inv is None or len(df_inv) < 60:
                log_to_file("🔄 [데이터 보충] 인버스 과거 분봉 데이터 수집 중...")
                init_inv = fetch_minutes_only_from_kor(KOR_INV)
                if init_inv is not None and not init_inv.empty:
                    df_inv = init_inv if df_inv is None else pd.concat([init_inv, df_inv]).drop_duplicates(keep='last').reset_index(drop=True)

            # 2. 시세 데이터 수집 & 구글 시트 동기화
            load_setting_from_google_sheet_with_cooldown()
            #
            new_lev, new_inv = fetch_minutes_only_from_kor(KOR_LEV), fetch_minutes_only_from_kor(KOR_INV)
            
            if new_lev is not None and not new_lev.empty:
                time_col = next((c for c in ['stck_cntg_hour', 'time', 'datetime'] if c in new_lev.columns), new_lev.columns[0])
                df_lev = pd.concat([df_lev, new_lev]).drop_duplicates(subset=[time_col], keep='last').reset_index(drop=True) if df_lev is not None else new_lev
                sync_df_to_google_sheet(df_lev); log_minute_bar_to_db(KOR_LEV, df_lev)
                log_observation()

            if new_inv is not None and not new_inv.empty:
                time_col_inv = next((c for c in ['stck_cntg_hour', 'time', 'datetime'] if c in new_inv.columns), new_inv.columns[0])
                df_inv = pd.concat([df_inv, new_inv]).drop_duplicates(subset=[time_col_inv], keep='last').reset_index(drop=True) if df_inv is not None else new_inv
                log_minute_bar_to_db(KOR_INV, df_inv)

            #########################################
            if not IS_ENGINE_RUNNING:
                time.sleep(10) 
                continue
            ##########################################
            # 3. 장 마감 동시호가 청산 타임가드
            is_market_closing_cleared = check_market_closing_clear(now.strftime("%H%M"), is_market_closing_cleared)

            # 퀀트 지표(지지/저항 %) 계산 및 구글시트 실시간 갱신
            try:
                update_market_analysis()
            except Exception as ma_err:
                log_msg = (f"⚠️ [update_market_analysis 실행 에러]: {ma_err}")
                log_to_all (COL_SUMM, log_msg)

            # 4. Master Quant 계산 
            if df_lev is None or df_lev.empty:
                time.sleep(60); continue
            ########################################################################
            quant_result = master_quant_engine(df_lev)
            ########################################################################
            LIVE_CONFIG["QUANT_MARKET_STATE"] = quant_result.get("QUANT_MARKET_STATE", "RANGE")
            LIVE_CONFIG["QUANT_TREND_DIRECTION"] = quant_result.get("QUANT_TREND_DIRECTION", "NEUTRAL")

            #
            # 5. 장 초반 가드 시간 체크 (09:05 이전엔 매매만 보류)
            # 장 초반 가드 (09:00 ~ 09:10) aka 0900 ~ 0905
            if dtime(9, 0) <= now.time() < dtime(9, 5):
                time.sleep(60); continue

            # 6. 계좌 포지션 실시간 동기화 (수정 완료) 
            try:
                now_time = time.time()
                last_order_time = LIVE_CONFIG.get("LAST_ORDER_TIME", 0)

                # 🎯 [핵심 수정] 실매매 장중(FORCE_RUN이 False)이고, 주문 후 15초가 지났을 때만 실제 계좌 조회
                if not FORCE_RUN_OUTSIDE_MARKET and (now_time - last_order_time > 15):
                    _, _, holdings = account_balance()
                    
                    lev_qty = holdings.get(KOR_LEV, {}).get("qty", 0) if KOR_LEV in holdings else 0
                    inv_qty = holdings.get(KOR_INV, {}).get("qty", 0) if KOR_INV in holdings else 0
                    
                    if lev_qty > 0:
                        LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH"
                    elif inv_qty > 0:
                        LIVE_CONFIG["CURRENT_POSITION"] = "BEARISH"
                    else:
                        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
                elif FORCE_RUN_OUTSIDE_MARKET:
                    # 🎯 테스트/바깥장 가동 시 기본값이 없으면 NEUTRAL로 가동 유지
                    if "CURRENT_POSITION" not in LIVE_CONFIG:
                        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
                else:
                    log_to_file("⏳ [계좌 동기화 유예] 주문 후 체결 반영 대기 중...")

            except Exception as acc_e:
                log_to_file(f"⚠️ [계좌 동기화 예외] {acc_e}")

            # 7. 매매 전략 및 패턴 대응 실행
            ########################################################################
            df_lev = preprocess_df(df_lev)
            evaluate_strategy(df_lev, LIVE_CONFIG["QUANT_MARKET_STATE"])
            ########################################################################

            time.sleep(60)

        except Exception as e:
            log_to_file(f"❌ [data_thread 예외] {e}\n{traceback.format_exc()}")
            time.sleep(60)

# =====================================================================
# 🛡️ [통합] 초고속 실시간 익절/손절 & Zone 감시 엔진
# 모든 파는 동작은 이 함수로 한다.(SELL)
# =====================================================================

# def run_stop_loss_engine(df_lev, df_inv):
#     # 💡 [전역 변수] 당일 누적 손익 및 상태 변수
#     global TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, trading_shutdown_flag
#     global LAST_SIGNAL_TIME, TODAY_NET_RETURN
    
#     try:
#         # 🚨 [방어 코드 1] 잔고 조회 실패 시 안전 패스
#         try:
#             total_eval, cash, holdings = account_balance()
#         except Exception as balance_err:
#             log_to_file(f"❌ [한투 서버 통신 장애] 잔고 조회 실패 (3초 후 재시도): {balance_err}")
#             return

#         # 🚨 [방어 코드 2] 당일 매매 종료 조건 통지
#         if TRADING_SHUTDOWN_TODAY and trading_shutdown_flag:
#             send_telegram_message(f"🔔 당일 매매 종료 통지: {TRADING_SHUTDOWN_TODAY}")
#             trading_shutdown_flag = False
#             return

#         if not holdings:
#             return

#         state = load_trading_state()
#         state_changed = False

#         # 💡 [상태 불러오기] 연속 손실, 총 누적 손실 및 당일 누적 수익률 상태 복원
#         TODAY_LOSS_COUNT = state.get("TODAY_LOSS_COUNT", 0)
#         TODAY_TOTAL_LOSS_COUNT = state.get("TODAY_TOTAL_LOSS_COUNT", 0)
#         TRADING_SHUTDOWN_TODAY = state.get("TRADING_SHUTDOWN_TODAY", False)
#         TODAY_NET_RETURN = state.get("TODAY_NET_RETURN", 0.0)

#         if "PEAK_RETURN" not in state:
#             state["PEAK_RETURN"] = {}
#             state_changed = True

#         # =====================================================================
#         # 🎯 [0위: Zone 기반 익절/손절 청산] (HIGHEST_ZONE / LOWEST_ZONE)
#         # =====================================================================
#         is_lowest_zone = LIVE_CONFIG.get("IS_LOWEST_ZONE", False)
#         is_highest_zone = LIVE_CONFIG.get("IS_HIGHEST_ZONE", False)

#         # 레버리지 보유 중 최고점 영역(HIGHEST_ZONE) 도달 시 익절 청산
#         if KOR_LEV in holdings and holdings[KOR_LEV]['qty'] > 0 and is_highest_zone:
#             holding_info = holdings[KOR_LEV]
#             pname = holding_info.get('pname', KOR_LEV)
#             qty = holding_info['qty']
#             df_target = df_lev
#             current_price = float(df_target['stck_prpr'].iloc[-1]) if (df_target is not None and not df_target.empty) else holding_info["cprice"]
            
#             avg_price = float(holding_info.get('avg_price', 0))
#             current_return = ((current_price - avg_price) / avg_price) * 100.0 if avg_price > 0 else 0.0
            
#             old_cash = cash
#             if execute_order(KOR_LEV, "SELL", qty):
#                 TODAY_NET_RETURN += current_return
#                 state["TODAY_NET_RETURN"] = TODAY_NET_RETURN

#                 log_msg = f"🎯 [최고점 Zone 도달] {pname} 천장 영역 진입 -> 안전 익절 청산 (NEUTRAL)"
#                 log_to_all(COL_SUMM, log_msg)

#                 LAST_SIGNAL_TIME = datetime.now()
#                 log_trade_event_to_db(KOR_LEV, "SELL", qty, current_price, "HIGHEST_ZONE_CLEAR")
#                 state["PEAK_RETURN"].pop(KOR_LEV, None)

#                 TODAY_LOSS_COUNT = 0
#                 state["TODAY_LOSS_COUNT"] = 0

#                 state_changed = True
#                 save_trading_state(state)
#                 total_eval, cash, holdings = wait_for_cash(old_cash)
#                 return

#         # 인버스 보유 중 최저점 영역(LOWEST_ZONE) 도달 시 익절 청산
#         if KOR_INV in holdings and holdings[KOR_INV]['qty'] > 0 and is_lowest_zone:
#             holding_info = holdings[KOR_INV]
#             pname = holding_info.get('pname', KOR_INV)
#             qty = holding_info['qty']
#             df_target = df_inv
#             current_price = float(df_target['stck_prpr'].iloc[-1]) if (df_target is not None and not df_target.empty) else holding_info["cprice"]

#             avg_price = float(holding_info.get('avg_price', 0))
#             current_return = ((current_price - avg_price) / avg_price) * 100.0 if avg_price > 0 else 0.0

#             log_to_file(f"🎯 [Zone 익절] 최저점 영역(IS_LOWEST_ZONE) 도달 -> {pname} 안전 청산")
#             old_cash = cash
#             if execute_order(KOR_INV, "SELL", qty):
#                 TODAY_NET_RETURN += current_return
#                 state["TODAY_NET_RETURN"] = TODAY_NET_RETURN

#                 log_msg = f"🎯 [최저점 Zone 도달] {pname} 바닥 영역 진입 -> 안전 익절 청산 (NEUTRAL)"
#                 log_to_all(COL_SUMM, log_msg)

#                 LAST_SIGNAL_TIME = datetime.now()
#                 log_trade_event_to_db(KOR_INV, "SELL", qty, current_price, "LOWEST_ZONE_CLEAR")
#                 state["PEAK_RETURN"].pop(KOR_INV, None)

#                 TODAY_LOSS_COUNT = 0
#                 state["TODAY_LOSS_COUNT"] = 0

#                 state_changed = True
#                 save_trading_state(state)
#                 total_eval, cash, holdings = wait_for_cash(old_cash)
#                 return

#         # =====================================================================
#         # 🎯 [1위: 목표 익절] (TARGET_PROFIT_PERCENT) 체크 및 집행
#         # =====================================================================
#         default_profit_pct = float(LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0))
#         TARGET_PROFIT_PCT = default_profit_pct / 100.0

#         for ticker, df_target in [(KOR_LEV, df_lev), (KOR_INV, df_inv)]:
#             if ticker in holdings and holdings[ticker]['qty'] > 0:
#                 if df_target is not None and not df_target.empty:
#                     current_price = float(str(df_target['stck_prpr'].iloc[-1]).replace(",", ""))
#                     avg_price = float(holdings[ticker].get('avg_price', 0))

#                     if avg_price > 0:
#                         ret = (current_price - avg_price) / avg_price
#                         if ret >= TARGET_PROFIT_PCT:
#                             pname = holdings[ticker].get('pname', ticker)
#                             if execute_order(ticker, 'SELL', holdings[ticker]['qty']):
#                                 current_return = ret * 100.0
#                                 TODAY_NET_RETURN += current_return
#                                 state["TODAY_NET_RETURN"] = TODAY_NET_RETURN

#                                 log_msg = f"🎯[목표 익절] {pname} 목표 수익 도달 ({ret * 100:.2f}%) -> 즉시 청산"
#                                 log_to_all(COL_SUMM, log_msg)

#                                 LAST_SIGNAL_TIME = datetime.now()
#                                 log_trade_event_to_db(ticker, "SELL", holdings[ticker]['qty'], current_price, "TARGET_PROFIT_CLEAR")
#                                 state["PEAK_RETURN"].pop(ticker, None)

#                                 TODAY_LOSS_COUNT = 0
#                                 state["TODAY_LOSS_COUNT"] = 0

#                                 save_trading_state(state)
#                                 total_eval, cash, holdings = wait_for_cash(cash)
#                                 return

#         # =====================================================================
#         # 🛡️ [2위: 손절/보존 감시] (트레일링 스탑 / 하드 스탑)
#         # =====================================================================
#         from datetime import time as dtime

#         current_time = datetime.now().time()
#         is_early_market = dtime(9, 0, 0) <= current_time < dtime(9, 20, 0)
#         EARLY_MARKET_BUFFER = 0.50 if is_early_market else 0.0

#         for ticker in [KOR_LEV, KOR_INV]:
#             if ticker not in holdings:
#                 continue

#             holding_info = holdings[ticker]
#             qty = holding_info["qty"]
#             pprice = holding_info["avg_price"]
#             if pprice <= 0:
#                 continue

#             df_target = df_lev if ticker == KOR_LEV else df_inv
#             current_price = float(df_target['stck_prpr'].iloc[-1]) if (df_target is not None and not df_target.empty) else holding_info["cprice"]
#             current_return = ((current_price - pprice) / pprice) * 100.0

#             if ticker not in state["PEAK_RETURN"]:
#                 state["PEAK_RETURN"][ticker] = max(0.0, current_return)
#                 state_changed = True
#                 log_msg = f"ℹ️[PEAK NEW] {holding_info['pname']}({ticker}) 최초 등록: {current_return:.2f}%"
#                 log_to_all(COL_SUMM, log_msg)

#             peak_return = max(0.0, state["PEAK_RETURN"].get(ticker, 0.0))

#             if current_return > peak_return:
#                 state["PEAK_RETURN"][ticker] = current_return
#                 peak_return = current_return
#                 state_changed = True
#                 log_msg = f"ℹ️[PEAK UPDATE] 최고수익률 경신: {peak_return:.2f}%"
#                 log_to_all(COL_SUMM, log_msg)

#             # -----------------------------------------------------------------
#             # 🚨 [보호 로직 1] 트레일링 스탑 (동적 추세 스킵 조건 포함)
#             # -----------------------------------------------------------------
#             trail = float(LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.1))
#             trail_start = float(LIVE_CONFIG.get("TRAILING_START_PERCENT", 0.5))

#             if peak_return >= trail_start and current_return > 0 and current_return <= (peak_return - trail):
                
#                 # -------------------------------------------------------------
#                 # 🚀 [추세 판단 스킵 로직] 기존 추세가 완벽히 유지되면 매도 보류
#                 # -------------------------------------------------------------
#                 engine_mode = LIVE_CONFIG.get("QUANT_MARKET_STATE", LIVE_CONFIG.get("MARKET_STATE", "RANGE"))
                
#                 is_strong_trend = False
#                 if ticker == KOR_LEV and engine_mode in ["TREND", "STRONG_UP", "BULLISH"]:
#                     is_strong_trend = True
#                 elif ticker == KOR_INV and engine_mode in ["STRONG_DOWN", "BEARISH"]:
#                     is_strong_trend = True

#                 # 안전 캡: 최고점 대비 하락 폭이 설정된 허용치의 2배 이상 꺾이면 추세와 상관없이 강제 익절
#                 is_drop_too_deep = current_return <= (peak_return - (trail * 2.0))

#                 if is_strong_trend and not is_drop_too_deep:
#                     log_msg = (
#                         f"🛡️ [트레일링 스킵] {holding_info['pname']} 조건 달성(최고:{peak_return:.2f}%, 현재:{current_return:.2f}%)되었으나 "
#                         f"추세({engine_mode}) 유지 중으로 홀딩합니다."
#                     )
#                     log_to_all(COL_SUMM, log_msg)
#                     continue  # 매도 안 하고 다음 보유종목/루프로 스킵
#                 # -------------------------------------------------------------

#                 log_to_all(COL_DECI,f"🟢 트레일링 스탑 매도 완료{holding_info['pname']} 최고:{peak_return:.2f}% 현재:{current_return:.2f}% 허용={trail:.2f}%")
#                 old_cash = cash
#                 if execute_order(ticker, "SELL", qty):
#                     TODAY_NET_RETURN += current_return
#                     state["TODAY_NET_RETURN"] = TODAY_NET_RETURN

#                     total_eval, cash, holdings = wait_for_cash(old_cash)
#                     state["PEAK_RETURN"].pop(ticker, None)
#                     state_changed = True
#                     log_trade_event_to_db(ticker, "SELL", qty, current_price, f"TRAILING_STOP(Peak:{peak_return:.2f}%, Cur:{current_return:.2f}%)")

#                     log_msg = (
#                         f"🟢 트레일링 스탑\n"
#                         f"종목 : {holding_info['pname']}\n"
#                         f"최고수익률 : {peak_return:.2f}%\n"
#                         f"현재수익률 : {current_return:.2f}%"
#                     )
#                     log_to_all(COL_SUMM, log_msg)
#                     break

#             # -----------------------------------------------------------------
#             # 📊 [보호 로직 2] 하드 스탑 (Fixed Hard Stop)
#             # -----------------------------------------------------------------
#             fixed_hard_stop_base = -abs(float(LIVE_CONFIG.get('HARD_STOP_PERCENT', 2.0)))
#             fixed_hard_stop = fixed_hard_stop_base - EARLY_MARKET_BUFFER
#             final_stop_th = fixed_hard_stop

#             time_tag = "[EARLY_NOISE_BUFF] " if is_early_market else ""
#             stop_reason_tag = f"{time_tag}FIXED_HARD_STOP({fixed_hard_stop:.2f}%)"

#             LIVE_CONFIG['APPLIED_HARD_STOP'] = final_stop_th
#             target_stop_price = int(pprice * (1 + (final_stop_th / 100.0)))

#             log_msg = (
#                 f"⚠️ 손절 감시 [{holding_info['pname']}] | "
#                 f"현재가: {current_price:,}원({current_return:.2f}%) \n"
#                 f"목표 손절가: {target_stop_price:,}원\n"
#                 f"손절 비율: {final_stop_th:.2f}%\n"
#                 f"방식: {stop_reason_tag}"
#             )
#             log_to_all(COL_SUMM, log_msg)

#             # -----------------------------------------------------------------
#             # 💥 [손절 집행 및 셧다운 판단]
#             # -----------------------------------------------------------------
#             if current_return <= final_stop_th:
#                 log_to_file(f"🔴 스탑 로스 발동({stop_reason_tag}) {holding_info['pname']} 전량 손절 (현재수익률: {current_return:.4f}% <= 기준: {final_stop_th:.4f}%)")
#                 old_cash = cash
#                 if execute_order(ticker, "SELL", qty):
#                     TODAY_NET_RETURN += current_return
#                     state["TODAY_NET_RETURN"] = TODAY_NET_RETURN
                    
#                     state_changed = True
#                     state["PEAK_RETURN"].pop(ticker, None)
                    
#                     TODAY_LOSS_COUNT += 1
#                     TODAY_TOTAL_LOSS_COUNT += 1
#                     state["TODAY_LOSS_COUNT"] = TODAY_LOSS_COUNT
#                     state["TODAY_TOTAL_LOSS_COUNT"] = TODAY_TOTAL_LOSS_COUNT
                    
#                     # 🛑 [당일 셧다운 조건 체크]
#                     is_shutdown = False
#                     shutdown_msg = ""

#                     max_cons_loss = int(LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 3))
#                     max_total_loss = int(LIVE_CONFIG.get("MAX_TOTAL_LOSS", 5))
#                     max_net_return = float(LIVE_CONFIG.get("MAX_NET_RETURN_PCT", -5.0))

#                     if TODAY_LOSS_COUNT >= max_cons_loss:
#                         shutdown_msg = f"당일 연속 손절 {TODAY_LOSS_COUNT}/{max_cons_loss}회 달성 (연속 손실 회피)"
#                         is_shutdown = True
#                     elif TODAY_TOTAL_LOSS_COUNT >= max_total_loss:
#                         shutdown_msg = f"당일 누적 총 손절 {TODAY_TOTAL_LOSS_COUNT}/{max_total_loss}회 달성 (일일 최대 손실한도 초과)"
#                         is_shutdown = True
#                     elif TODAY_NET_RETURN <= max_net_return:
#                         shutdown_msg = f"당일 누적 손익 {TODAY_NET_RETURN:.2f}% 도달 (일일 목표 손실한도 {max_net_return:.2f}% 초과)"
#                         is_shutdown = True

#                     if is_shutdown:
#                         TRADING_SHUTDOWN_TODAY = shutdown_msg
#                         trading_shutdown_flag = True
#                         state["TRADING_SHUTDOWN_TODAY"] = shutdown_msg
#                         log_to_all(COL_SUMM, f"🛑 [위험 관리] {shutdown_msg} -> 금일 신규 매매를 전면 중단합니다.")

#                     total_eval, cash, holdings = wait_for_cash(old_cash)
#                     log_trade_event_to_db(ticker, "SELL", qty, current_price, f"STOP_LOSS({stop_reason_tag}, 기준:{final_stop_th:.2f}%, 현재:{current_return:.2f}%)")

#                     log_msg = (
#                         f"🔴 손절 청산 발동 ({stop_reason_tag})\n"
#                         f"종목 : {holding_info['pname']}\n"
#                         f"적용 손절선 : {final_stop_th:.4f}%\n"
#                         f"현재 수익률 : {current_return:.2f}%\n"
#                         f"⚠️ 당일 연속 손절 : {TODAY_LOSS_COUNT}/{max_cons_loss} 회\n"
#                         f"🚨 당일 누적 손절 : {TODAY_TOTAL_LOSS_COUNT}/{max_total_loss} 회\n"
#                         f"📉 당일 누적 손익 : {TODAY_NET_RETURN:.2f}%\n" +
#                         (f"🛑 매매 제한 조건 달성으로 오늘 장을 중단합니다!" if is_shutdown else "")
#                     )
#                     log_to_all(COL_SUMM, log_msg)
#                     break

#         if state_changed:
#             save_trading_state(state)

#     except Exception as e:
#         log_to_file(f"❌ [실시간 감시 엔진 내부 오류]: {e}")
def run_stop_loss_engine(df_lev, df_inv):
    # 💡 [전역 변수] 당일 누적 손익 및 상태 변수
    global TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, trading_shutdown_flag
    global LAST_SIGNAL_TIME, TODAY_NET_RETURN
    
    try:
        # 🚨 [방어 코드 1] 잔고 조회 실패 시 안전 패스
        try:
            total_eval, cash, holdings = account_balance()
        except Exception as balance_err:
            log_to_file(f"❌ [한투 서버 통신 장애] 잔고 조회 실패 (3초 후 재시도): {balance_err}")
            return

        # 🚨 [방어 코드 2] 당일 매매 종료 조건 통지
        if TRADING_SHUTDOWN_TODAY and trading_shutdown_flag:
            send_telegram_message(f"🔔 당일 매매 종료 통지: {TRADING_SHUTDOWN_TODAY}")
            trading_shutdown_flag = False
            return

        if not holdings:
            return

        state = load_trading_state()
        state_changed = False

        # 💡 [상태 불러오기] 연속 손실, 총 누적 손실 및 당일 누적 수익률 상태 복원
        TODAY_LOSS_COUNT = state.get("TODAY_LOSS_COUNT", 0)
        TODAY_TOTAL_LOSS_COUNT = state.get("TODAY_TOTAL_LOSS_COUNT", 0)
        TRADING_SHUTDOWN_TODAY = state.get("TRADING_SHUTDOWN_TODAY", False)
        TODAY_NET_RETURN = state.get("TODAY_NET_RETURN", 0.0)

        if "PEAK_RETURN" not in state:
            state["PEAK_RETURN"] = {}
            state_changed = True

        # =====================================================================
        # 🎯 [0위: Zone 기반 익절/손절 청산] (HIGHEST_ZONE / LOWEST_ZONE)
        # =====================================================================
        is_lowest_zone = LIVE_CONFIG.get("IS_LOWEST_ZONE", False)
        is_highest_zone = LIVE_CONFIG.get("IS_HIGHEST_ZONE", False)

        # 레버리지 보유 중 최고점 영역(HIGHEST_ZONE) 도달 시 익절 청산
        if KOR_LEV in holdings and holdings[KOR_LEV]['qty'] > 0 and is_highest_zone:
            holding_info = holdings[KOR_LEV]
            pname = holding_info.get('pname', KOR_LEV)
            qty = holding_info['qty']
            df_target = df_lev
            current_price = float(df_target['stck_prpr'].iloc[-1]) if (df_target is not None and not df_target.empty) else holding_info["cprice"]
            
            avg_price = float(holding_info.get('avg_price', 0))
            current_return = ((current_price - avg_price) / avg_price) * 100.0 if avg_price > 0 else 0.0
            
            old_cash = cash
            if execute_order(KOR_LEV, "SELL", qty):
                TODAY_NET_RETURN += current_return
                state["TODAY_NET_RETURN"] = TODAY_NET_RETURN

                log_msg = f"🎯 [최고점 Zone 도달] {pname} 천장 영역 진입 -> 안전 익절 청산 (NEUTRAL)"
                log_to_all(COL_SUMM, log_msg)

                LAST_SIGNAL_TIME = datetime.now()
                log_trade_event_to_db(KOR_LEV, "SELL", qty, current_price, "HIGHEST_ZONE_CLEAR")
                state["PEAK_RETURN"].pop(KOR_LEV, None)

                TODAY_LOSS_COUNT = 0
                state["TODAY_LOSS_COUNT"] = 0

                state_changed = True
                save_trading_state(state)
                total_eval, cash, holdings = wait_for_cash(old_cash)
                return

        # 인버스 보유 중 최저점 영역(LOWEST_ZONE) 도달 시 익절 청산
        if KOR_INV in holdings and holdings[KOR_INV]['qty'] > 0 and is_lowest_zone:
            holding_info = holdings[KOR_INV]
            pname = holding_info.get('pname', KOR_INV)
            qty = holding_info['qty']
            df_target = df_inv
            current_price = float(df_target['stck_prpr'].iloc[-1]) if (df_target is not None and not df_target.empty) else holding_info["cprice"]

            avg_price = float(holding_info.get('avg_price', 0))
            current_return = ((current_price - avg_price) / avg_price) * 100.0 if avg_price > 0 else 0.0

            log_to_file(f"🎯 [Zone 익절] 최저점 영역(IS_LOWEST_ZONE) 도달 -> {pname} 안전 청산")
            old_cash = cash
            if execute_order(KOR_INV, "SELL", qty):
                TODAY_NET_RETURN += current_return
                state["TODAY_NET_RETURN"] = TODAY_NET_RETURN

                log_msg = f"🎯 [최저점 Zone 도달] {pname} 바닥 영역 진입 -> 안전 익절 청산 (NEUTRAL)"
                log_to_all(COL_SUMM, log_msg)

                LAST_SIGNAL_TIME = datetime.now()
                log_trade_event_to_db(KOR_INV, "SELL", qty, current_price, "LOWEST_ZONE_CLEAR")
                state["PEAK_RETURN"].pop(KOR_INV, None)

                TODAY_LOSS_COUNT = 0
                state["TODAY_LOSS_COUNT"] = 0

                state_changed = True
                save_trading_state(state)
                total_eval, cash, holdings = wait_for_cash(old_cash)
                return

        # =====================================================================
        # 🎯 [1위: 목표 익절] (TARGET_PROFIT_PERCENT) 체크 및 집행
        # =====================================================================
        default_profit_pct = float(LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0))
        TARGET_PROFIT_PCT = default_profit_pct / 100.0

        for ticker, df_target in [(KOR_LEV, df_lev), (KOR_INV, df_inv)]:
            if ticker in holdings and holdings[ticker]['qty'] > 0:
                if df_target is not None and not df_target.empty:
                    current_price = float(str(df_target['stck_prpr'].iloc[-1]).replace(",", ""))
                    avg_price = float(holdings[ticker].get('avg_price', 0))

                    if avg_price > 0:
                        ret = (current_price - avg_price) / avg_price
                        if ret >= TARGET_PROFIT_PCT:
                            pname = holdings[ticker].get('pname', ticker)
                            if execute_order(ticker, 'SELL', holdings[ticker]['qty']):
                                current_return = ret * 100.0
                                TODAY_NET_RETURN += current_return
                                state["TODAY_NET_RETURN"] = TODAY_NET_RETURN

                                log_msg = f"🎯[목표 익절] {pname} 목표 수익 도달 ({ret * 100:.2f}%) -> 즉시 청산"
                                log_to_all(COL_SUMM, log_msg)

                                LAST_SIGNAL_TIME = datetime.now()
                                log_trade_event_to_db(ticker, "SELL", holdings[ticker]['qty'], current_price, "TARGET_PROFIT_CLEAR")
                                state["PEAK_RETURN"].pop(ticker, None)

                                TODAY_LOSS_COUNT = 0
                                state["TODAY_LOSS_COUNT"] = 0

                                save_trading_state(state)
                                total_eval, cash, holdings = wait_for_cash(cash)
                                return

        # =====================================================================
        # 🛡️ [2위: 손절/보존 감시] (트레일링 스탑 / 하드 스탑)
        # =====================================================================
        from datetime import time as dtime

        current_time = datetime.now().time()
        is_early_market = dtime(9, 0, 0) <= current_time < dtime(9, 20, 0)
        EARLY_MARKET_BUFFER = 0.50 if is_early_market else 0.0

        for ticker in [KOR_LEV, KOR_INV]:
            if ticker not in holdings:
                continue

            holding_info = holdings[ticker]
            qty = holding_info["qty"]
            pprice = holding_info["avg_price"]
            if pprice <= 0:
                continue

            df_target = df_lev if ticker == KOR_LEV else df_inv
            current_price = float(df_target['stck_prpr'].iloc[-1]) if (df_target is not None and not df_target.empty) else holding_info["cprice"]
            current_return = ((current_price - pprice) / pprice) * 100.0

            if ticker not in state["PEAK_RETURN"]:
                state["PEAK_RETURN"][ticker] = max(0.0, current_return)
                state_changed = True
                log_msg = f"ℹ️[PEAK NEW] {holding_info['pname']}({ticker}) 최초 등록: {current_return:.2f}%"
                log_to_all(COL_SUMM, log_msg)

            peak_return = max(0.0, state["PEAK_RETURN"].get(ticker, 0.0))

            if current_return > peak_return:
                state["PEAK_RETURN"][ticker] = current_return
                peak_return = current_return
                state_changed = True
                log_msg = f"ℹ️[PEAK UPDATE] 최고수익률 경신: {peak_return:.2f}%"
                log_to_all(COL_SUMM, log_msg)

            # -----------------------------------------------------------------
            # 🚨 [보호 로직 1] 트레일링 스탑 (동적 추세 스킵 조건 포함)
            # -----------------------------------------------------------------
            trail = float(LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.1))
            trail_start = float(LIVE_CONFIG.get("TRAILING_START_PERCENT", 0.5))

            if peak_return >= trail_start and current_return > 0 and current_return <= (peak_return - trail):
                
                # -------------------------------------------------------------
                # 🚀 [추세 판단 스킵 로직] 기존 추세가 완벽히 유지되면 매도 보류
                # -------------------------------------------------------------
                engine_mode = LIVE_CONFIG.get("QUANT_MARKET_STATE", LIVE_CONFIG.get("MARKET_STATE", "RANGE"))
                
                is_strong_trend = False
                if ticker == KOR_LEV and engine_mode in ["TREND", "STRONG_UP", "BULLISH"]:
                    is_strong_trend = True
                elif ticker == KOR_INV and engine_mode in ["STRONG_DOWN", "BEARISH"]:
                    is_strong_trend = True

                # 안전 캡: 최고점 대비 하락 폭이 설정된 허용치의 2배 이상 꺾이면 추세와 상관없이 강제 익절
                is_drop_too_deep = current_return <= (peak_return - (trail * 2.0))

                if is_strong_trend and not is_drop_too_deep:
                    log_msg = (
                        f"🛡️ [트레일링 스킵] {holding_info['pname']} 조건 달성(최고:{peak_return:.2f}%, 현재:{current_return:.2f}%)되었으나 "
                        f"추세({engine_mode}) 유지 중으로 홀딩합니다."
                    )
                    log_to_all(COL_SUMM, log_msg)
                    continue  # 매도 안 하고 다음 보유종목/루프로 스킵
                # -------------------------------------------------------------

                log_to_all(COL_DECI,f"🟢 트레일링 스탑 매도 완료{holding_info['pname']} 최고:{peak_return:.2f}% 현재:{current_return:.2f}% 허용={trail:.2f}%")
                old_cash = cash
                if execute_order(ticker, "SELL", qty):
                    TODAY_NET_RETURN += current_return
                    state["TODAY_NET_RETURN"] = TODAY_NET_RETURN

                    total_eval, cash, holdings = wait_for_cash(old_cash)
                    state["PEAK_RETURN"].pop(ticker, None)
                    state_changed = True
                    log_trade_event_to_db(ticker, "SELL", qty, current_price, f"TRAILING_STOP(Peak:{peak_return:.2f}%, Cur:{current_return:.2f}%)")

                    log_msg = (
                        f"🟢 트레일링 스탑\n"
                        f"종목 : {holding_info['pname']}\n"
                        f"최고수익률 : {peak_return:.2f}%\n"
                        f"현재수익률 : {current_return:.2f}%"
                    )
                    log_to_all(COL_SUMM, log_msg)
                    break

            # -----------------------------------------------------------------
            # 📊 [보호 로직 2] 하드 스탑 (Fixed Hard Stop)
            # -----------------------------------------------------------------
            fixed_hard_stop_base = -abs(float(LIVE_CONFIG.get('HARD_STOP_PERCENT', 2.0)))
            fixed_hard_stop = fixed_hard_stop_base - EARLY_MARKET_BUFFER
            final_stop_th = fixed_hard_stop

            time_tag = "[EARLY_NOISE_BUFF] " if is_early_market else ""
            stop_reason_tag = f"{time_tag}FIXED_HARD_STOP({fixed_hard_stop:.2f}%)"

            LIVE_CONFIG['APPLIED_HARD_STOP'] = final_stop_th
            target_stop_price = int(pprice * (1 + (final_stop_th / 100.0)))

            log_msg = (
                f"⚠️ 손절 감시 [{holding_info['pname']}] | "
                f"현재가: {current_price:,}원({current_return:.2f}%) \n"
                f"목표 손절가: {target_stop_price:,}원\n"
                f"손절 비율: {final_stop_th:.2f}%\n"
                f"방식: {stop_reason_tag}"
            )
            log_to_all(COL_SUMM, log_msg)

            # -----------------------------------------------------------------
            # 💥 [손절 집행 및 셧다운 / 즉시 스위칭 판단]
            # -----------------------------------------------------------------
            if current_return <= final_stop_th:
                log_to_file(f"🔴 스탑 로스 발동({stop_reason_tag}) {holding_info['pname']} 전량 손절 (현재수익률: {current_return:.4f}% <= 기준: {final_stop_th:.4f}%)")
                old_cash = cash
                if execute_order(ticker, "SELL", qty):
                    TODAY_NET_RETURN += current_return
                    state["TODAY_NET_RETURN"] = TODAY_NET_RETURN
                    
                    state_changed = True
                    state["PEAK_RETURN"].pop(ticker, None)
                    
                    TODAY_LOSS_COUNT += 1
                    TODAY_TOTAL_LOSS_COUNT += 1
                    state["TODAY_LOSS_COUNT"] = TODAY_LOSS_COUNT
                    state["TODAY_TOTAL_LOSS_COUNT"] = TODAY_TOTAL_LOSS_COUNT
                    
                    # 🛑 [당일 셧다운 조건 체크]
                    is_shutdown = False
                    shutdown_msg = ""

                    max_cons_loss = int(LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 3))
                    max_total_loss = int(LIVE_CONFIG.get("MAX_TOTAL_LOSS", 5))
                    max_net_return = float(LIVE_CONFIG.get("MAX_NET_RETURN_PCT", -5.0))

                    if TODAY_LOSS_COUNT >= max_cons_loss:
                        shutdown_msg = f"당일 연속 손절 {TODAY_LOSS_COUNT}/{max_cons_loss}회 달성 (연속 손실 회피)"
                        is_shutdown = True
                    elif TODAY_TOTAL_LOSS_COUNT >= max_total_loss:
                        shutdown_msg = f"당일 누적 총 손절 {TODAY_TOTAL_LOSS_COUNT}/{max_total_loss}회 달성 (일일 최대 손실한도 초과)"
                        is_shutdown = True
                    elif TODAY_NET_RETURN <= max_net_return:
                        shutdown_msg = f"당일 누적 손익 {TODAY_NET_RETURN:.2f}% 도달 (일일 목표 손실한도 {max_net_return:.2f}% 초과)"
                        is_shutdown = True

                    if is_shutdown:
                        TRADING_SHUTDOWN_TODAY = shutdown_msg
                        trading_shutdown_flag = True
                        state["TRADING_SHUTDOWN_TODAY"] = shutdown_msg
                        log_to_all(COL_SUMM, f"🛑 [위험 관리] {shutdown_msg} -> 금일 신규 매매를 전면 중단합니다.")
                    else:
                        # 🔄 [핵심 수정: 반대 방향 즉시 강제 스위칭]
                        opposite_signal = "BEARISH" if ticker == KOR_LEV else "BULLISH"
                        LIVE_CONFIG["QUANT_MARKET_STATE"] = opposite_signal
                        LIVE_CONFIG["PREV_QUANT_STATE"] = opposite_signal
                        LAST_SIGNAL_TIME = datetime.now()
                        log_to_all(COL_SUMM, f"🔄 [손절 후 강제 스위칭] {holding_info['pname']} 손절 후 반대 방향({opposite_signal}) 신호 설정 완료.")

                    total_eval, cash, holdings = wait_for_cash(old_cash)
                    log_trade_event_to_db(ticker, "SELL", qty, current_price, f"STOP_LOSS({stop_reason_tag}, 기준:{final_stop_th:.2f}%, 현재:{current_return:.2f}%)")

                    log_msg = (
                        f"🔴 손절 청산 발동 ({stop_reason_tag})\n"
                        f"종목 : {holding_info['pname']}\n"
                        f"적용 손절선 : {final_stop_th:.4f}%\n"
                        f"현재 수익률 : {current_return:.2f}%\n"
                        f"⚠️ 당일 연속 손절 : {TODAY_LOSS_COUNT}/{max_cons_loss} 회\n"
                        f"🚨 당일 누적 손절 : {TODAY_TOTAL_LOSS_COUNT}/{max_total_loss} 회\n"
                        f"📉 당일 누적 손익 : {TODAY_NET_RETURN:.2f}%\n" +
                        (f"🛑 매매 제한 조건 달성으로 오늘 장을 중단합니다!" if is_shutdown else f"🔄 반대 방향({LIVE_CONFIG.get('QUANT_MARKET_STATE')})으로 매수 준비 완료")
                    )
                    log_to_all(COL_SUMM, log_msg)
                    break

        if state_changed:
            save_trading_state(state)

    except Exception as e:
        log_to_file(f"❌ [실시간 감시 엔진 내부 오류]: {e}")

# ==============================================================================
# 🎯 [순위 1] 실시간 익절/손절 트레일링 스탑 감시 및 집행 코어 엔진 (TRAIL_STOP AND HARD_STOP))
# ==============================================================================
# ==============================================================================
# Thread 2: 초고속 실시간 스탑로스 감시 루프
# ==============================================================================
# =====================================================================
# ⚡ [실시간 초고속 감시 스레드] (한투 API 초당 건수 제한 완벽 방어)
# =====================================================================
def stop_loss_thread():
    """💡 10초 주기로 실시간 익절/손절/Zone을 감시하는 스레드 (구글 시트 API 429 방지 적용)"""
    log_to_file("🛡️ [실시간 익절/손절 감시 엔진] 가동 시작 (10초 주기)")
    
    while True:
        try:
            if not IS_ENGINE_RUNNING:
                time.sleep(5)
                continue

            now = datetime.now()
            current_time_str = now.strftime("%H%M")
            
            # 장외 시간 체크 (주말 또는 09:00 ~ 15:30 외 대기)
            if not FORCE_RUN_OUTSIDE_MARKET and (now.weekday() >= 5 or not ("0900" <= current_time_str < "1530")):
                time.sleep(30)
                continue

            # 시세 조회
            df_lev = fetch_minutes_only_from_kor(KOR_LEV)
            df_inv = fetch_minutes_only_from_kor(KOR_INV)
            
            if df_lev is not None and not df_lev.empty:
                # 💡 TIP: run_stop_loss_engine 내부에서 매번 log_to_sheet_col()을 호출한다면
                # 시트 기록은 값이 변하거나 '손절 주문 집행' 시에만 하도록 내부 조절이 필요합니다.
                ##########################################################################
                run_stop_loss_engine(df_lev, df_inv)
                ##########################################################################

        except Exception as e:
            log_to_file(f"❌ [손절 루프 예외]: {e}")
            time.sleep(10)

        # ⚡ 3초 -> 10초로 주기를 조율하여 Google Sheets API(Read/Write Quota 429) 대폭 완화
        time.sleep(10)


# ==============================================================================
# 🎯 wait_for_cash
# ==============================================================================
def wait_for_cash(previous_cash, timeout=15):
    """
    매도 후 예수금이 실제 증가할 때까지 대기

    Returns
    -------
    total_eval, cash, holdings
    """

    start = time.time()
    last_cash = previous_cash
    while time.time() - start < timeout:
        try:
            #
            total_eval, cash, holdings = account_balance()
            # 예수금 증가 확인
            if cash > previous_cash:
                log_to_file(
                    f"ℹ️ [예수금 확인] "
                    f"{previous_cash:,} → {cash:,}"
                )
                return total_eval, cash, holdings
            # 로그는 금액이 변할 때만 출력
            if cash != last_cash:
                log_to_file(
                    f"⏳ 예수금 대기중... {cash:,}"
                )
                last_cash = cash
        except Exception as e:
            log_to_file(f"wait_for_cash 오류 : {e}")
        time.sleep(1)

    log_to_file(
        f"ℹ️ 예수금 증가 확인 실패 ({timeout}초)"
    )

    return account_balance()

# ==============================================================================
# 🎯 get_buy_possible_qty
# ==============================================================================
def get_buy_possible_qty(ticker, current_price, ord_dvsn="01"):
    """
    한국투자 OpenAPI 매수가능조회
    반환값 : 미수 없는 최대 매수가능수량(int)
    """
    tok = get_access_token()
    if not tok:
        log_to_file("❌ 액세스 토큰 획득 실패")
        return 0

    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-psbl-order"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appkey": CONFIG["APP_KEY"],
        "appsecret": CONFIG["APP_SECRET"],
        "tr_id": "TTTC8908R",      # 실전
        "custtype": "P"
    }
    params = {
        "CANO": CONFIG["CANO"],
        "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
        "PDNO": ticker,
        "ORD_UNPR": str(int(current_price)),     # 아래 설명 참고
        "ORD_DVSN": ord_dvsn,
        "CMA_EVLU_AMT_ICLD_YN": "N",
        "OVRS_ICLD_YN": "N"
    }
    try:
        res = requests.get(url, headers=headers, params=params)
        data = res.json()
        if data["rt_cd"] != "0":
            log_to_file(
                f"❌ 매수가능조회 실패\n"
                f"{json.dumps(data, indent=2, ensure_ascii=False)}"
            )
            return 0

        output = data["output"]
        original_qty = int(output.get("nrcvb_buy_qty", "0")) # 원래 API가 준 최대 수량
        cash = output.get("ord_psbl_cash", "")
        amt = output.get("max_buy_amt", "")

        # --------------------------------------------------
        # 🛡️ 예비금 방어 로직 (수량 빼기 방식 적용)
        # --------------------------------------------------
        reserve_cash = LIVE_CONFIG.get("RESERVE_CASH", 0) # 남겨둘 예비금 (기본 100만원)
        
        # 예비금으로 살 수 있는 주식 수 계산
        reserve_qty = int(reserve_cash // current_price)
        
        # 원래 살 수 있던 수량에서 예비금 몫의 수량을 차감 (최소 0 방어)
        final_qty = max(0, original_qty - reserve_qty)
        # --------------------------------------------------

        # 로그에는 원래 수량과, 방어 로직이 적용된 최종 수량을 모두 예쁘게 찍어줍니다.
        log_to_file(f"""
==============================
매수가능조회 성공
종목          : {ticker}
주문가능금액   : {cash}
최대매수금액   : {amt}
------------------------------
원래가능수량   : {original_qty} 주
보호된예비금   : {reserve_cash} 원 (-{reserve_qty}주)
최종매수수량   : {final_qty} 주
==============================
"""
        )

        return final_qty

    except Exception as e:
        log_to_file(f"❌ 매수가능조회 예외\n{e}")
        return 0

# ==============================================================================
# 🎯 sync_config_to_trading_sheet
# """TRADING 시트 상단(헤더 영역이나 최신 행)에 반영"""
# ==============================================================================
def sync_config_to_trading_sheet():
    """SETTING 시트 변경사항을 TRADING 시트 상단(헤더 영역이나 최신 행)에 반영"""
    global spreadsheet, LIVE_CONFIG
    if spreadsheet is None:
        return
    
    try:
        trading_sheet = spreadsheet.worksheet("TRADING")
        
        KST = timezone(timedelta(hours=9))
        now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")
        
        # 🎯 [핵심 수정] 수동 설정값(MARKET_BIAS)이 'NEUTRAL'이나 빈값이 아닐 때만 강제 반영
        # (NEUTRAL일 때 덮어쓰면 퀀트/LLM이 판단한 포지션이 1초만에 초기화되어 무한 주문이 나갑니다!)
        manual_bias = LIVE_CONFIG.get("MARKET_BIAS") or LIVE_CONFIG.get("DIRECTION")
        if manual_bias and str(manual_bias).strip().upper() not in ["NEUTRAL", ""]:
            LIVE_CONFIG["AI_TREND_DIRECTION"] = str(manual_bias).strip().upper()

        # 현재 최신 설정값으로 TRADING 시트에 반영
        config_row = [
            now_str, 
            LIVE_CONFIG.get("QUANT_MARKET_STATE", "RANGE"),
            LIVE_CONFIG.get("QUANT_TREND_DIRECTION", "NEUTRAL"),

            LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 10.0),

            LIVE_CONFIG.get("TRAILING_START_PERCENT", 1.0),
            LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.5),
            LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.0),

            LIVE_CONFIG.get("PATTERN_DETECTED", "NONE"),
            LIVE_CONFIG.get("PATTERN_COMPLETION", 0),
            LIVE_CONFIG.get("RISK_LEVEL", "LOW"),
            #--------------------------------------------------------
            LIVE_CONFIG.get("SUPPORT_PCT", 0), 
            LIVE_CONFIG.get("RESISTANCE_PCT", 0),
            
            LIVE_CONFIG.get("IS_LOWEST_ZONE", 0),
            LIVE_CONFIG.get("IS_HIGHEST_ZONE", 0),

            LIVE_CONFIG.get("DECISION", ""),
            LIVE_CONFIG.get("SUMMARY", ""),

            LIVE_CONFIG.get("RESERVE_CASH", ""),
            # LIVE_CONFIG.get("MAX_NET_RETURN_PCT", ""), 

        ]
        
        # TRADING 시트의 2행(헤더 바로 아래)에 SETTING 상태 기록
        trading_sheet.insert_row(config_row, 2)
        log_to_file("✅ [SETTING → TRADING] 설정값 동기화 완료")
        
    except Exception as e:
        log_to_file(f"❌ [SETTING → TRADING 동기화 실패]: {e}")



# ==============================================================================
# 🔍 'SETTING' 탭 설정 매개변수 로더
# load_setting_from_google_sheet
# ==============================================================================
def load_setting_from_google_sheet():
    global LIVE_CONFIG, spreadsheet

    try:
        scope = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive"
        ]
        creds = Credentials.from_service_account_file(
            SERVICE_ACCOUNT,
            scopes=scope
        )
        client = gspread.authorize(creds)
        with open(CONFIG_PATH, 'r') as f:
            cfg = json.load(f)
        spreadsheet_id = cfg.get("SPREADSHEET_ID")
        
        # ⭐ 실제 Spreadsheet 객체 저장
        spreadsheet = client.open_by_key(spreadsheet_id)
        
        # SETTING 탭
        worksheet = spreadsheet.worksheet("SETTING")
        all_values = worksheet.get_all_values()
                
        sheet_dict = {}
        if len(all_values) >= 2:
            headers = [str(h).strip() for h in all_values[0]]
            values = [str(v).strip() for v in all_values[1]]
            sheet_dict = dict(zip(headers, values))

        # =============================================================================
        # 🎯 [구글 시트 설정값 로드] 값이 없으면 기본값(Default) 적용
        # =============================================================================

        # 💡 [0순위] TARGET_PROFIT_PERCENT 로드 (기본값: 1.0)
        if sheet_dict.get("TARGET_PROFIT_PERCENT", "").strip() != "":
            LIVE_CONFIG['TARGET_PROFIT_PERCENT'] = float(sheet_dict["TARGET_PROFIT_PERCENT"].replace("%", "").strip())
        else:
            LIVE_CONFIG['TARGET_PROFIT_PERCENT'] = 1.0

        # 1. TRAILING_START_PERCENT (기본값: 1.5)
        # if sheet_dict.get("TRAILING_START_PERCENT", "").strip() != "":
        #     LIVE_CONFIG['TRAILING_START_PERCENT'] = float(sheet_dict["TRAILING_START_PERCENT"].replace("%", "").strip())
        # else:
        #     LIVE_CONFIG['TRAILING_START_PERCENT'] = 1.5

        # # 2. TRAILING_STOP_PERCENT (기본값: 0.5)
        # if sheet_dict.get("TRAILING_STOP_PERCENT", "").strip() != "":
        #     LIVE_CONFIG['TRAILING_STOP_PERCENT'] = float(sheet_dict["TRAILING_STOP_PERCENT"].replace("%", "").strip())
        # else:
        #     LIVE_CONFIG['TRAILING_STOP_PERCENT'] = 0.5

        # # 3. HARD_STOP_PERCENT (기본값: 2.0)
        # if sheet_dict.get("HARD_STOP_PERCENT", "").strip() != "":
        #     LIVE_CONFIG['HARD_STOP_PERCENT'] = float(sheet_dict["HARD_STOP_PERCENT"].replace("%", "").strip())
        # else:
        #     LIVE_CONFIG['HARD_STOP_PERCENT'] = 2.0

        # 4. MAX_DAILY_TRADES (기본값: 100.0)
        if sheet_dict.get("MAX_DAILY_TRADES", "").strip() != "":
            LIVE_CONFIG['MAX_DAILY_TRADES'] = float(sheet_dict["MAX_DAILY_TRADES"].replace("%", "").strip())
        else:
            LIVE_CONFIG['MAX_DAILY_TRADES'] = 100

        # 5. RESERVE_CASH (기본값: 0.0)
        if sheet_dict.get("RESERVE_CASH", "").strip() != "":
            # 💡 ₩ 기호, 콤마(,), % 기호를 모두 제거합니다.
            raw_val = sheet_dict["RESERVE_CASH"]
            cleaned_val = raw_val.replace("₩", "").replace(",", "").replace("%", "").strip()
            LIVE_CONFIG['RESERVE_CASH'] = float(cleaned_val)
        else:
            LIVE_CONFIG['RESERVE_CASH'] = 0.0

        # 6. MAX_CONSECUTIVE_LOSS (기본값: 3)
        if sheet_dict.get("MAX_CONSECUTIVE_LOSS", "").strip() != "":
            LIVE_CONFIG['MAX_CONSECUTIVE_LOSS'] = float(sheet_dict["MAX_CONSECUTIVE_LOSS"].replace("%", "").strip())
        else:
            LIVE_CONFIG['MAX_CONSECUTIVE_LOSS'] = 3

        # 7. MAX_TOTAL_LOSS (기본값: 5)
        if sheet_dict.get("MAX_TOTAL_LOSS", "").strip() != "":
            LIVE_CONFIG['MAX_TOTAL_LOSS'] = float(sheet_dict["MAX_TOTAL_LOSS"].replace("%", "").strip())
        else:
            LIVE_CONFIG['MAX_TOTAL_LOSS'] = 5

        # 8. MAX_NET_RETURN_PCT (기본값: -5)
        if sheet_dict.get("MAX_NET_RETURN_PCT", "").strip() != "":
            LIVE_CONFIG['MAX_NET_RETURN_PCT'] = float(sheet_dict["MAX_NET_RETURN_PCT"].replace("%", "").strip())
        else:
            LIVE_CONFIG['MAX_NET_RETURN_PCT'] = -5

        #
        LIVE_CONFIG['SUMMARY'] = "SETTING > TRADING 싱크 완료."
        log_to_file("✅ [SETTING 탭] 사용자 최우선 설정값 로드 및 동기화 완료")

        # f-string 안에서 딕셔너리를 쓸 때는 바깥과 다른 종류의 따옴표를 쓰거나 변수로 미리 담아두는 게 안전합니다.
        # 미리 설정 한 값이 제대로 동작 하는지 확인.
        max_cons_loss = LIVE_CONFIG['MAX_CONSECUTIVE_LOSS']
        max_loss = LIVE_CONFIG['MAX_TOTAL_LOSS'] 
        max_return = LIVE_CONFIG['MAX_NET_RETURN_PCT']
        log_to_all(COL_SUMM, f"MAX_CONSECUTIVE_LOSS={max_cons_loss}\nMAX_TOTAL_LOSS={max_loss}\nMAX_NET_RETURN_PCT = {max_return}")
        #
        sync_config_to_trading_sheet()
        #
    except Exception as e:
        log_to_file(f"❌ [SETTING 탭 로드 실패]: {e}")

# ==============================================================================
# 🔍 
# load_setting_from_google_sheet_with_cooldown
# ==============================================================================
# data_thread() 상단이나 전역에 마지막 호출 시간 변수 선언
LAST_SHEET_LOAD_TIME = 0

def load_setting_from_google_sheet_with_cooldown():
    global LAST_SHEET_LOAD_TIME
    now_ts = time.time()
    
    # 마지막으로 시트를 읽은 지 30초가 안 지났으면 API 호출 스킵!
    if now_ts - LAST_SHEET_LOAD_TIME < 30:
        return
        
    try:
        load_setting_from_google_sheet()
        LAST_SHEET_LOAD_TIME = now_ts
    except Exception as e:
        log_to_file(f"⚠️ [시트 읽기 예외/429 대기]: {e}")

# ==============================================================================
# 🔍 'TRADE_SHEET' 시트에서 df 가져옴.
# sync_df_to_google_sheet
# ==============================================================================
import time
import traceback
from gspread.exceptions import APIError

def sync_df_to_google_sheet(df):
    global spreadsheet

    if spreadsheet is None:
        log_to_file("❌ spreadsheet is None")
        return

    if df is None or df.empty:
        log_to_file("❌ df empty")
        return

    # 🔄 구글 서버 500/429 오류 대비 최대 3회 재시도
    max_retries = 3
    for attempt in range(1, max_retries + 1):
        try:
            ws = spreadsheet.worksheet("TRADE_SHEET")

            # 최신 gspread 라이브러리 포맷 반영
            data_to_upload = [df.columns.tolist()] + df.fillna("").values.tolist()
            ws.update(range_name="A1", values=data_to_upload)

            # 성공 시 루프 탈출
            # log_to_file("✅ TRADE_SHEET 업데이트 완료")
            return

        except APIError as e:
            # 구글 API 서버 내부 오류(500) 또는 요청 과다(429) 처리
            err_code = getattr(e.response, 'status_code', None)
            if err_code in [500, 429, 502, 503] or "Internal error" in str(e):
                wait_time = attempt * 2  # 2초, 4초, 6초 지연 후 재시도
                log_to_file(f"⚠️ [Google API {err_code} 서버 오류] ({attempt}/{max_retries} 재시도 중... {wait_time}초 대기): {e}")
                time.sleep(wait_time)
            else:
                # 404, 권한 문제 등 다른 API 에러는 즉시 예외 처리
                log_to_file(f"❌ Google API 치명적 오류 : {e}")
                log_to_file(traceback.format_exc())
                break

        except Exception as e:
            # 기타 일반 예외 예방
            log_to_file(f"❌ Google 시트 동기화 예외 발생 : {e}")
            log_to_file(traceback.format_exc())
            break
# ==============================================================================
# 지원 함수
# fetch_and_prepare_sheet_data_kor
# ==============================================================================
def fetch_and_prepare_sheet_data_kor():
    """
    [기능 분리 1] 구글 시트에서 데이터를 가져와 AI 프롬프트에 필요한 형태로 전처리합니다.
    구글 시트 접근 제한이 제미나이보다 널널하므로 필요 시 이 함수만 독립적으로 자주 호출할 수 있습니다.
    """
    global spreadsheet
    if spreadsheet is None: load_setting_from_google_sheet()
    sheet_data = spreadsheet.worksheet("TRADE_SHEET").get_all_values()
    if len(sheet_data) <= 1: return None
    df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
    df['stck_prpr'] = pd.to_numeric(df['stck_prpr'])
    return df

# ==============================================================================
# 📥 상태 및 유틸리티 함수
# log_to_file
# ==============================================================================
def log_to_file(msg):
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {msg}\n")

    # import threading
    print(f"[{threading.current_thread().name}] [{ts}] {msg}")

#==============================================================================
# 📥 상태 및 유틸리티 함수
# send_telegram_message
# ==============================================================================
def send_telegram_message(msg):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/sendMessage"
    try: requests.post(url, json={"chat_id": CONFIG['CHAT_ID'], "text": msg,"parse_mode": "HTML"}, timeout=5)
    except: pass


def log_observation():
    """
    1분 주기 메인 관찰 로그
    """
    # 1) 제미나이/AI 방향 및 상태
    # ai_direction = LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL")
    # ai_state = LIVE_CONFIG.get("AI_MARKET_STATE", "RANGE")
    # confidence = LIVE_CONFIG.get("CONFIDENCE_SCORE", 75.0)

    # 2) 퀀트 방향 및 상태 (LIVE_CONFIG에서 가져오기)
    quant_direction = LIVE_CONFIG.get("QUANT_TREND_DIRECTION", "NEUTRAL")
    quant_state = LIVE_CONFIG.get("QUANT_MARKET_STATE", "RANGE")

    # 💡 제미나이 로그와 퀀트 로그를 명확히 나누어 출력
    # log_to_file(f"🧠 [제미나이 관찰 로그] 방향: {ai_direction} | 상태: {ai_state} | 확신도: {confidence}%")
    log_to_file(f"📊 [퀀트 엔진 관찰 로그] 방향: {quant_direction} | 장세: {quant_state}")

###############################################################################################################
def safe_float(val, default=0.0):
    """안전한 float 변환 헬퍼 함수"""
    try:
        return float(val) if val is not None and str(val).strip() != "" else default
    except (ValueError, TypeError):
        return default
###############################################################################################################
def update_live_config(state="RANGE", direction="NEUTRAL", support=0.0, resistance=0.0, 
                       is_lowest=False, is_highest=False, reason="", summary="", 
                       pattern="", completion="", risk="NORMAL"):
    global LIVE_CONFIG
    
    # 1. LIVE_CONFIG 딕셔너리 안전하게 갱신 (.get과 유사한 효과)
    LIVE_CONFIG['QUANT_MARKET_STATE'] = state
    LIVE_CONFIG['QUANT_TREND_DIRECTION'] = direction
    LIVE_CONFIG['SUPPORT_PCT'] = support
    LIVE_CONFIG['RESISTANCE_PCT'] = resistance
    LIVE_CONFIG['IS_LOWEST_ZONE'] = is_lowest
    LIVE_CONFIG['IS_HIGHEST_ZONE'] = is_highest
    LIVE_CONFIG['REASON'] = reason
    LIVE_CONFIG['SUMMARY'] = summary
    LIVE_CONFIG['PATTERN_DETECTED'] = pattern
    LIVE_CONFIG['PATTERN_COMPLETION'] = completion
    LIVE_CONFIG['RISK_LEVEL'] = risk

    # 2. 📊 구글 시트 비동기 업데이트 함수
    def _update_sheet_indicators():
        try:
            import json, gspread
            import datetime as dt_module
            
            sa_path = globals().get('SERVICE_ACCOUNT') or globals().get('SERVICE_ACCOUNT_FILE') or globals().get('SERVICE_ACCOUNT_PATH')
            cfg_path = globals().get('CONFIG_PATH', 'config.json')
            
            if not sa_path:
                return

            # 구글 API 인증
            scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
            try:
                from google.oauth2.service_account import Credentials
                creds = Credentials.from_service_account_file(sa_path, scopes=scope)
            except ImportError:
                import oauth2client.service_account
                creds = oauth2client.service_account.ServiceAccountCredentials.from_json_keyfile_name(sa_path, scope)

            client = gspread.authorize(creds)
            with open(cfg_path, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            spreadsheet_id = cfg.get("SPREADSHEET_ID")
            
            sheet = client.open_by_key(spreadsheet_id).worksheet("TRADING")

            now_str = dt_module.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            # 📌 config_row 순서 깔끔하게 정돈 (A열부터 순차 매칭)
            config_row = [
                now_str,              # A열: 시간
                # state,                # B열: MARKET_STATE
                # direction,            # C열: TREND_DIRECTION
                "",                   # B열: (빈칸)
                "",                   # C열: (빈칸)

                "",                   # D열: (빈칸)
                "",                   # E열: (빈칸)
                "",                   # F열: (빈칸)
                "",                   # G열: (빈칸)                                                
                
                pattern,              # H열: PATTERN_DETECTED
                completion,           # I열: PATTERN_COMPLETION
                risk,                 # J열: RISK_LEVEL

                str(support),         # K열: SUPPORT_PCT
                str(resistance),      # L열: RESISTANCE_PCT
                str(is_lowest),       # M열: IS_LOWEST_ZONE
                str(is_highest),       # N열: IS_HIGHEST_ZONE

                reason,               # H열: REASON
                summary,              # I열: SUMMARY
                "",                   # J열: (빈칸)
            ]

            # 📌 2행 위치에 새 줄 삽입
            sheet.insert_row(config_row, 2, value_input_option='USER_ENTERED')

        except Exception as sheet_err:
            if 'log_to_file' in globals():
                log_to_file(f"⚠️ [시황 업데이트 중 시트 기록 실패]: {sheet_err}")

    # 스레드를 통해 비동기로 시트 업데이트 (프로그램 지연 방지)
    import threading
    t = threading.Thread(target=_update_sheet_indicators, daemon=True)
    t.start()
###############################################################################################################
def calculate_zone_bounds(df, window=20, threshold=0.05):
    """
    최근 N개 봉의 고점/저점 범위 내에서 현재가가 최저점/최고점 구간인지 퀀트로 산출
    - threshold=0.05: 하위 5% 범위 내면 IS_LOWEST_ZONE=True
    """
    try:
        if df is None or df.empty or 'close' not in df.columns:
            return False, False

        recent_df = df.tail(window)
        low_val = recent_df['low'].min() if 'low' in recent_df.columns else recent_df['close'].min()
        high_val = recent_df['high'].max() if 'high' in recent_df.columns else recent_df['close'].max()
        curr_close = safe_float(df['close'].iloc[-1])

        price_range = high_val - low_val
        if price_range <= 0:
            return False, False

        is_lowest = ((curr_close - low_val) / price_range) <= threshold
        is_highest = ((high_val - curr_close) / price_range) <= threshold

        return is_lowest, is_highest
    except Exception as e:
        log_to_file(f"⚠️ [Zone 산출 오류]: {e}")
        return False, False

def update_market_analysis():
    """퀀트 지표 계산 전담하여 LIVE_CONFIG를 갱신합니다. (Pure Quant 전용)"""
    global LIVE_CONFIG

    log_to_file("🔄 [시황분석 루틴 시작] 데이터 수집 및 분석을 준비합니다.")

    # 1. 시황 분석용 데이터 준비
    df_lev_sheet = fetch_and_prepare_sheet_data_kor()
    if df_lev_sheet is None or df_lev_sheet.empty:
        log_to_file("❌ [시황분석 중단] 구글 시트에 KOR 데이터가 없거나 수집에 실패했습니다.")
        return False

    curr_cnt = len(df_lev_sheet)
    log_to_file(f"📥 [데이터 수집 완료] 현재 로드된 봉 개수: {curr_cnt}개")

    # ------------------------------------------------------------------
    # 🛑 데이터 수가 부족하면 퀀트 전체 스킵 및 관망(NEUTRAL) 유지
    # ------------------------------------------------------------------
    MIN_DATA_COUNT = 60  # 최소 필요한 봉 개수 (지표 계산용)
    if curr_cnt < MIN_DATA_COUNT:
        log_to_file(f"🛡️ [데이터 부족] 현재 수집 봉({curr_cnt}개) < 최소 필요({MIN_DATA_COUNT}개) -> 안전하게 관망(NEUTRAL) 상태를 유지합니다.")
        
        update_live_config(
            state="RANGE",
            direction="NEUTRAL",
            confidence=100.0,
            support=0.0,
            resistance=0.0,
            is_lowest=False,
            is_highest=False,
            reason=f"장 초반 데이터 수집 중 ({curr_cnt}/{MIN_DATA_COUNT}개)",
            summary="데이터 부족으로 인한 안전 관망 상태 유지",
            pattern="NEUTRAL",
            completion=0,
            risk="LOW"
        )
        return True
    # ------------------------------------------------------------------

    # 2. 💡 [수정] 중복 계산 엔진 호출을 제거하고, 메인 스레드에서 이미 산출된 LIVE_CONFIG 값을 안전하게 가져다 사용합니다.
    q_state = LIVE_CONFIG.get("QUANT_MARKET_STATE", "RANGE")
    q_dir = LIVE_CONFIG.get("QUANT_TREND_DIRECTION", "NEUTRAL")

    calc_fn = globals().get('calculate_support_resistance', calculate_support_resistance_fallback)
    calc_sup, calc_res = calc_fn(df_lev_sheet)
    q_lowest, q_highest = calculate_zone_bounds(df_lev_sheet, window=20, threshold=0.05)

    log_to_file(f"📊 [Quant 연산 결과 참조] 장세: {q_state} | 방향: {q_dir} | 지지: {calc_sup}% / 저항: {calc_res}%")

    # 3. Pure Quant 지표 최종 동기화 (기존 설정값 유지 및 시트 상태 갱신 연동)
    update_live_config(
        state=q_state,
        direction=q_dir,
        support=calc_sup,
        resistance=calc_res,
        is_lowest=q_lowest,
        is_highest=q_highest,
        summary="100% Quant 지표 모드 동작 중",
        pattern="NEUTRAL",
        completion=0,
        risk="LOW"
    )

    log_to_file("✅ [시황분석 완료] LIVE_CONFIG 동기화 완료")
    return True

# ==============================================================================
# 🔍 한국투자증권 국내주식 당일 분봉 조회
# ==============================================================================
def fetch_minutes_only_from_kor(ticker, max_retries=3):
    """
    한국투자증권 당일 분봉 조회 API (ConnectTimeout 및 네트워크 예외 완전 방어)
    """
    tok = get_access_token()
    if not tok:
        log_to_file(f"⚠️ [분봉조회 스킵] {ticker} : Access Token 없음")
        return pd.DataFrame()

    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice"

    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG["APP_KEY"],
        "appSecret": CONFIG["APP_SECRET"],
        "tr_id": "FHKST03010230",
        "custtype": "P"
    }

    # 💡 from datetime import datetime 기준: datetime.now() 호출
    now = datetime.now()

    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": ticker,
        "FID_INPUT_DATE_1": now.strftime("%Y%m%d"),
        "FID_INPUT_HOUR_1": now.strftime("%H%M%S"),   # 현재 시각
        "FID_PW_DATA_INCU_YN": "Y",
        "FID_FAKE_TICK_INCU_YN": "N"
    }

    # 🔄 타임아웃 및 재시도(Retry) 루프 적용
    for attempt in range(1, max_retries + 1):
        try:
            # timeout=(연결 타임아웃 3초, 읽기 타임아웃 7초)
            res = requests.get(
                url,
                headers=headers,
                params=params,
                timeout=(3, 7)
            )
            
            # HTTP 상태 코드가 200이 아닌 경우 처리
            if res.status_code != 200:
                log_to_file(f"⚠️ [분봉조회 HTTP {res.status_code}] {ticker} (시도 {attempt}/{max_retries})")
                time.sleep(0.5)
                continue

            res_json = res.json()
            
            if res_json.get("rt_cd") != "0":
                log_to_file(
                    f"[분봉조회 실패] {ticker} : "
                    f"{res_json.get('msg_cd')} / {res_json.get('msg1')}"
                )
                return pd.DataFrame()

            if not res_json.get("output2"):
                log_to_file(f"[분봉조회] {ticker} : output2 없음")
                return pd.DataFrame()

            df = pd.DataFrame(res_json["output2"])

            # 숫자 컬럼 변환
            for col in ["stck_prpr", "cntg_vol", "stck_oprc", "stck_hgpr", "stck_lwpr"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")

            # 오래된→최신 순 정렬
            df = df.iloc[::-1].reset_index(drop=True)
            return df

        except (requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout) as e:
            log_to_file(f"⏳ [분봉조회 타임아웃 {attempt}/{max_retries}] {ticker} 서버 응답 지연: {e}")
            time.sleep(0.5)  # 짧게 재시도 대기
            
        except requests.exceptions.RequestException as e:
            log_to_file(f"⚠️ [분봉조회 네트워크 요청 에러 {attempt}/{max_retries}] {ticker} : {e}")
            time.sleep(0.5)

        except Exception as e:
            log_to_file(f"[분봉조회 치명적 예외] {ticker} : {e}")
            log_to_file(traceback.format_exc())
            return pd.DataFrame()

    # 최대 재시도 실패 시 안전하게 빈 DataFrame 반환
    log_to_file(f"❌ [분봉조회 최종 실패] {ticker} : {max_retries}회 재시도 모두 실패")
    return pd.DataFrame()

# ==============================================================================
# 📥 account_balance
# ==============================================================================
def account_balance(force=False):
    """
    한국투자증권 잔고조회
    """
    global BALANCE_CACHE

    now = time.time()
    # 10초 이내 재조회 방지
    # if not force and now - BALANCE_CACHE["timestamp"] < 10:
    if not force and now - BALANCE_CACHE["timestamp"] < 30:
        return (
            BALANCE_CACHE["total_eval"],
            BALANCE_CACHE["cash"],
            BALANCE_CACHE["holdings"]
        )
    #
    #[HTTP 500] msg_cd=EGW00215 msg1=원장에서 허용 가능한 초당 거래건수를 초과하였습니다. 에러 방지용.
    time.sleep(0.5)  # 👈 한투 API TPS 제한 방지를 위해 0.5초 대기 추가
    #    
    tok = get_access_token()
    if not tok:
        return 0, 0, {}
    ##############################################################################
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-balance"

    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG["APP_KEY"],
        "appSecret": CONFIG["APP_SECRET"],
        "tr_id": "TTTC8434R",
        "custtype": "P"
    }

    params = {
        "CANO": CONFIG["CANO"],
        "ACNT_PRDT_CD": CONFIG.get("ACNT_CD","01"),
        "AFHR_FLPR_YN": "N",
        "OFL_YN": "",
        "INQR_DVSN": "02",
        "UNPR_DVSN": "01",
        "FUND_STTL_ICLD_YN": "N",
        "FNCG_AMT_AUTO_RDPT_YN": "N",
        "PRCS_DVSN": "00",
        "CTX_AREA_FK100": "",
        "CTX_AREA_NK100": ""
    }
    ##############################################################################
    try:
        r = requests.get(url, headers=headers, params=params, timeout=10)
        try:
            res = r.json()
        except Exception:
            res = {}

        if r.status_code != 200:
            log_to_file(
                f"[HTTP {r.status_code}] "
                f"msg_cd={res.get('msg_cd')} "
                f"msg1={res.get('msg1')}"
            )

            return (
                BALANCE_CACHE["total_eval"],
                BALANCE_CACHE["cash"],
                BALANCE_CACHE["holdings"]
            )

        if res.get("rt_cd") != "0":
            log_to_file(
                f"[잔고조회 실패] "
                f"{res.get('msg_cd')} "
                f"{res.get('msg1')}"
            )
            return (
                BALANCE_CACHE["total_eval"],
                BALANCE_CACHE["cash"],
                BALANCE_CACHE["holdings"]
            )
        output1 = res.get("output1", [])
        output2 = res.get("output2", [{}])[0]

        total_eval_amt = int(output2.get("tot_evlu_amt") or 0)
        dnca_tot_amt = int(output2.get("dnca_tot_amt") or 0)

        holdings = {}

        for item in output1:
            qty = int(item.get("hldg_qty") or 0)
            if qty <= 0:
                continue

            ticker = item.get("pdno")
            if not ticker:
                continue

            avg_price = float(item.get("pchs_avg_pric") or 0)
            if avg_price <= 0:
                avg_price = float(item.get("pchs_avg_pric1") or 0)

            current_price = float(item.get("prpr") or 0)
            if current_price <= 0:
                current_price = avg_price

            # holdings 구조 정의
            holding = {
                # 표준 키
                "ticker": ticker,
                "name": item.get("prdt_name", ""),
                "qty": qty,
                "avg_price": avg_price,
                "current_price": current_price,
                "eval_amt": int(item.get("evlu_amt") or 0),
                "profit_amt": int(item.get("evlu_pfls_amt") or 0),
                "profit_rate": float(item.get("evlu_pfls_rt") or 0),
                "purchase_amt": int(item.get("pchs_amt") or 0),

                # 기존 코드 호환용 (기존 코드가 pprice, cprice, pname 사용)
                "pprice": avg_price,
                "cprice": current_price,
                "pname": item.get("prdt_name", ""),
            }

            holdings[ticker] = holding

        BALANCE_CACHE["timestamp"] = time.time()
        BALANCE_CACHE["total_eval"] = total_eval_amt
        BALANCE_CACHE["cash"] = dnca_tot_amt
        BALANCE_CACHE["holdings"] = holdings

        return total_eval_amt, dnca_tot_amt, holdings

    except Exception as e:
            log_to_file(f"[잔고조회 예외] {e}")
            # 에러 메시지에 초당 거래건수 초과(EGW00215)가 포함되어 있는지 확인
            if "EGW00215" in str(e) or "초당 거래건수" in str(e):
                log_to_file("ℹ️ [API 과부하 방지] 초당 거래건수 초과 감지. 3초간 강제 대기 후 루프를 재개합니다.")
                time.sleep(3.0) # 🚨 1.0초에서 3.0초로 늘려서 한투 트래픽 차단 주기를 완전히 벗어납니다.
            else:
                log_to_file(f"❌ 잔고 조회 실패: {e}")
                time.sleep(1.5) # 일반 에러 시에도 숨고르기 지정
                
            return BALANCE_CACHE["total_eval"], BALANCE_CACHE["cash"], BALANCE_CACHE["holdings"] # 🚨 0, 0, {} 대신 캐시된 기존 데이터를 주어 하단 엔진이 꼬이지 않게 함


# ==============================================================================
# 📥 텔레그램 명령어 수신 핸들러 (유지)
# Thread 4
# ==============================================================================
def telegram_thread():
    global IS_ENGINE_RUNNING
    # global MANUAL_CLEAR_LOCK
    token = CONFIG.get("TELEGRAM_TOKEN")
    if not token: return
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    offset = None

    while True:
        try:
            res = requests.get(url, params={"timeout": 10, "offset": offset}, timeout=12).json()
            for update in res.get("result", []):
                offset = update["update_id"] + 1
                msg = update.get("message", {})
                chat_id = msg.get("chat", {}).get("id")
                text = msg.get("text", "").strip()
                                
                if text == "/status":
                    #
                    total_eval, cash, holdings  = account_balance()

                    pos_txt = ""
                    if holdings:
                        for tk, info in holdings.items():
                            # pos_txt += f" - {info['pname']}({tk}): {info['qty']}주 (평단: {int(info['pprice']):,}원 | 수익률: {info['pgrt']:.2f}%)\n"
                            pos_txt += f" - {info['pname']}({tk}): {info['qty']}주 (평단: {int(info['avg_price']):,}원 | 수익률: {info.get('profit_rate', 0):.2f}%)\n"
                    else:
                        pos_txt = " - 현재 보유 포지션 없음\n"

                    # 💡 LIVE_CONFIG에서 구워진 실시간 기울기 안전하게 가져오기
                    sl_lev = LIVE_CONFIG.get("KODEX_SLOPE", 0.0)
                    sl_ref = LIVE_CONFIG.get("MON_SLOPE", 0.0)
                    
                    # import html # 코드 상단에 import 하세요
                    
                    status_msg = (
                        f"📊 WaveEngine 시스템 상태 ({VERSION})\n"
                        f"----------------------------------------------------\n"
                        f"⚙️ 엔진 모드: 🟢 가동 중(RUNNING)\n"
                        # f"🚫 재진입 가드: {'🔒 잠금' if MANUAL_CLEAR_LOCK else '🔓 해제 (진입 가능)'}\n"
                        f"💰 예수금: {cash:,}원\n"
                        f"📈 총평가 자산: {total_eval:,}원\n"
                        f"📦 보유 포지션:\n{pos_txt}"
                        f"\n"
                        f"📐  QUANT 엔진\n"
                        f" 🌐 시장 상태: {LIVE_CONFIG['QUANT_MARKET_STATE']}\n"
                        f" 📈 시장 방향: {LIVE_CONFIG['QUANT_TREND_DIRECTION']}\n"
                        f"\n"
                        f" 📝 엔진 수식 요약:\n {LIVE_CONFIG.get('SUMMARY', '분석 대기 중...')}\n"   # ← 안전하게 수정
                    )
                    send_telegram_message(status_msg)

                elif text == "/start":
                    IS_ENGINE_RUNNING = True
                    log_to_file("ℹ️ [명령어 수신] 사용자에 의해 시스템 가동 개시")
                    send_telegram_message("🚀 WaveEngine 가동을 시작합니다. (데이터 연산 및 주문 엔진 On)")

                elif text == "/stop":
                    IS_ENGINE_RUNNING = False
                    log_to_file("ℹ️ [명령어 수신] 사용자에 의해 시스템 전체 강제 동결")
                    send_telegram_message("🔴WaveEngine 가동을 동결했습니다. (데이터 수집 및 주문 전면 차단)")

                # elif text == "/report":
                #     log_msg = ("🛒 [report] 생성 중")
                #     send_telegram_message(log_msg)
                #     send_today_trade_history_to_telegram()

                elif text == "/restart":
                    # 1. 텔레그램으로 재시작 알림 전송 (이 코드는 기존 전송 함수 사용)
                    log_msg = ("🔄 서버를 재시작합니다. 잠시만 기다려주세요...")
                    send_telegram_message(log_msg)
                    # 2. 메시지가 전송될 시간을 아주 잠깐 벌어줍니다.
                    time.sleep(1)
                    # 3. 현재 프로세스를 새로운 server.py 프로세스로 덮어씌움 (완전 초기화)
                    python = sys.executable
                    os.execl(python, python, *sys.argv)

                elif text == "/sell":
                    send_telegram_message("⚡ 보유 포지션 긴급 전량 청산(매도) 프로세스를 개시합니다...")
                    try:
                        # 1. 현재 실시간 계좌 잔고 및 보유 종목 조회
                        total_eval, cash, holdings = account_balance()
                        executed_any = False
                        
                        # 2. 매매 타겟(레버리지/인버스) 보유 수량이 있다면 전량 매도 주문 집행
                        for target_ticker in [KOR_LEV, KOR_INV]:
                            if target_ticker in holdings:
                                qty_to_sell = holdings[target_ticker]["qty"]
                                pname = holdings[target_ticker]["pname"]
                                
                                if qty_to_sell > 0:
                                    log_to_file(f"🚨 [🔥 수동 청산] {pname}({target_ticker}) {qty_to_sell}주 전량 매도 주문 송신")
                                    # 한투 시장가 매도 실행 (side="SELL"은 내부 tr_id "TTTC0801U"로 처리됨)
                                    old_cash = cash
                                    success = execute_order(target_ticker, "SELL", qty_to_sell)
                                    if success:
                                        #
                                        total_eval, cash, holdings = wait_for_cash(old_cash)
                                        #
                                        executed_any = True
                                        send_telegram_message (f"ℹ️ 청산 완료: {pname} {qty_to_sell}주 시장가 매도 완료")           
                                    else:
                                        send_telegram_message (f"❌ 청산 실패: {pname} 매도 주문 중 오류 발생")           
                        
                        if not executed_any:
                            send_telegram_message("ℹ️ 청산 대상 없음: 현재 보유 중인 KODEX 레버리지/인버스 물량이 없습니다.")

                        # 💡 [순위 3] 사용자가 원해서 전량 매도했으므로 재진입 방지 강제 락 작동
                        # MANUAL_CLEAR_LOCK = True
                        LIVE_CONFIG.update({
                            'QUANT_MARKET_STATE': 'RANGE',          
                            'QUANT_TREND_DIRECTION': 'NEUTRAL',
                            'SUMMARY': '⚡ 사용자에 의한 수동 전량 청산 완료 후 대기 상태'
                        })

                    except Exception as e:
                        log_to_file(f"❌ [/sell 수동 청산 처리 중 예외 발생]: {e}")
                        send_telegram_message( f"❌ 시스템 오류: 청산 처리 중 예외가 발생했습니다.\n{e}")

                # ==============================================================================
                # 🛒 [통합 수혈 매수]: /buy levrage 또는 /buy inverse 통합 처리
                # ==============================================================================
                elif text.startswith("/buy"):
                    # 1. 최악의 상황인 3회 누적 손실 셧다운 가드만 체크
                    if TRADING_SHUTDOWN_TODAY:
                        send_telegram_message("❌ 매수 실패: 3회 누적 손실 제한으로 금일 매매가 전면 셧다운되었습니다.")
                        continue
                    
                    # 2. 명령어 아규먼트 파싱
                    parts = text.split()
                    if len(parts) < 2:
                        send_telegram_message("💡 올바른 사용법:\n<code>/buy levrage</code> 또는 <code>/buy inverse</code>를 입력하세요.")
                        continue
                    
                    target_type = parts[1].lower().strip()
                    
                    # 3. 입력값 매핑 및 오타 처리 버퍼링
                    if target_type in ["levrage", "lev", "leverage","l"]:
                        target_ticker = KOR_LEV
                        stock_name = "KODEX 레버리지"
                    elif target_type in ["inverse", "inv","i"]:
                        target_ticker = KOR_INV
                        stock_name = "KODEX 인버스"
                    else:
                        send_telegram_message(f"ℹ️ 잘못된 타겟: '{parts[1]}'\n<code>levrage</code> 또는 <code>inverse</code>만 지원합니다.")
                        continue

                    # 4. 💡 [핵심] 락을 우회하여 새로 입금된 금액까지 반영된 실시간 잔고 확인
                    #
                    total_eval, cash, holdings = account_balance(force=True)
                    #
                    qty_to_buy = get_buy_possible_qty(target_ticker, current_price=0)

                    log_msg = (f"📌 매수가능수량 확인 종목={target_ticker} | 수량={qty_to_buy}")
                    send_telegram_message(log_msg)
                    log_to_file(log_msg)
                    log_to_sheet_col(COL_SUMM, log_msg)
                    
                    if qty_to_buy <= 0:

                        log_msg = (f"❌ 매수 실패: {stock_name}의 매수 가능 수량이 0주입니다. (새로 입금된 예수금 없음)")
                        send_telegram_message(log_msg)

                        continue

                    log_msg = (f"🛒 [수동 수혈 매수 개시]: {stock_name} {qty_to_buy}주 시장가 주문을 즉시 집행합니다.")
                    send_telegram_message(log_msg)

                    # 5. 주문 실행 및 평단가 추적 피크 리턴 리셋
                    success = execute_order(target_ticker, "BUY", qty=qty_to_buy)
                    if success:
                        state = load_trading_state()
                        # 추가 매수로 평단가가 변하므로 트레일링 스탑 최고점 기준점 초기화
                        state.setdefault("PEAK_RETURN", {})[target_ticker] = 0
                        
                        # 수동 수혈 매수 시에는 ENTRY_COUNT 락에 걸리지 않도록 카운트를 차감하거나 리셋해 줍니다.
                        if target_ticker in state.get("ENTRY_COUNT", {}):
                            state["ENTRY_COUNT"][target_ticker] = max(0, state["ENTRY_COUNT"][target_ticker] - 1)
                        # 로컬에 감시용 상태 변수 실시간 저장    
                        save_trading_state(state)

                        log_msg = (f"ℹ️ 수동 진입 완료: {stock_name} {qty_to_buy}주 추가 물량 확보 성공.")
                        send_telegram_message(log_msg)
                        log_to_file(log_msg)
                        log_to_sheet_col(COL_SUMM, log_msg)
                    else:
                        send_telegram_message(f"❌ 오류: {stock_name} 주문 집행 중 증권사 모듈 에러가 발생했습니다.")



        except: time.sleep(5)
        time.sleep(0.5)


   
####################################################################################
def get_daily_change_rate(stock_code):
    """
    종목의 전일 대비 등락률(%) 조회

    Parameters
    ----------
    stock_code : str
        예)
        삼성전자 : "005930"
        KODEX200 : "069500" 

    Returns
    -------
    float : 등락률(%)
    """

    tok = get_access_token()
    if not tok:
        log_to_file("❌ [주문 실패] 액세스 토큰을 획득하지 못해 주문을 취소합니다.")
        TODAY_TRADE_COUNT -= 1  # 토큰 실패 시 카운트 원복
        return False
 
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-price"
    headers = {
        "Content-Type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG["APP_KEY"],
        "appSecret": CONFIG["APP_SECRET"],
        "tr_id": "FHKST01010100"
    }
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": stock_code
    }

    res = requests.get(url, headers=headers, params=params)
    res.raise_for_status()
    data = res.json()
    if data["rt_cd"] != "0":
        raise Exception(data)
    return float(data["output"]["prdy_ctrt"])

# ==============================================================================
def get_market_change_rates():
    codes = {
        "삼성전자": "005930",
        "KODEX200": "069500"
    }

    result = {}

    for name, code in codes.items():
        result[name] = get_daily_change_rate(code)

    return result
# ==============================================================================
# 🚀 메인 엔트리 포인트 및 멀티 스레드 분기 기동
# ==============================================================================

if __name__ == "__main__":
    try:
        init_db()
        load_setting_from_google_sheet()
        get_access_token() 

        # 1. 주가 데이터 수집 & 정량 분석 워커 스레드(1분 주기 )
        # 데이터 모으고 정량 분석 하는 쓰레드.
        threading.Thread(target=data_thread, daemon=True).start()
        
        # 2. 초고속 실시간 손절/익절 감시 워커 ⚡ (10초 주기)
        threading.Thread(target=stop_loss_thread, daemon=True).start()

        # 4. 텔레그램 메신저 명령어 리스너 스레드
        threading.Thread(target=telegram_thread, daemon=True).start()
        
        while True: 
            time.sleep(1)


    except Exception as e:
        print(f"❌ [치명적 오류] 서버 시작 실패: {e}")
        import traceback
        traceback.print_exc()

