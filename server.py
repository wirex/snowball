# -*- coding: utf-8 -*-
# server.py
# 실시간 트레일링스탑 엔진 + 분할 매수 제어 + 재진입 방지 락 완벽 통합. 19.0 이 실험 하는 최종이 되기를..
VERSION = "v21.0.0"
import os
import sys
import time
import json
import requests
import threading
import sqlite3
import numpy as np
import pandas as pd
import gspread
import re
import traceback
# import datetime
# import psutil
from google.oauth2.service_account import Credentials
from google import genai
from datetime import datetime, timedelta, timezone
from scipy import stats

from datetime import datetime, timedelta, timezone
import datetime as dt_module  # (혹시 모를 모듈 전체 참조용)

import datetime as dt  # dt 모듈명 별칭 사용
from datetime import datetime, timedelta, timezone

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)


print(f"\n\n\n\n\n\n\n\n"
      f"Starting WaveEngine Max-Control System ({VERSION})...\n")

SYS_DIR = '/Users/wirex/src/trading'   # 마지막에 / 빼는 게 좋음
CONFIG_PATH = os.path.join(SYS_DIR, 'config.json')
STATE_PATH = os.path.join(SYS_DIR, 'trading_state.json')
LOG_FILE = os.path.join(SYS_DIR, 'server.log')
SERVICE_ACCOUNT = os.path.join(SYS_DIR, 'service_account.json')
DB_PATH = os.path.join(SYS_DIR, 'trading_history.db')

# --- [🎯 매매 타겟 정의] ---
# ==========================================
# ALLOW_INVERSE = True  # ⛔ 인버스 매매 금지 (True: 인버스 매매 허용, False: 레버리지 단독 매매)
KOR_LEV = "069500"              # 매매 타겟: KODEX 200 
KOR_INV = "114800"              # 매매 타겟: KODEX 인버스
################################
# 당일 매매 진행 단계 관리 (0: 장시작 전, 1: 최초매수완료, 2: 인버스스위칭완료, 3: 레버리지스위칭완료, 4: 장마감청산완료)
MAX_DAILY_TRADES = 100   # 하루 최대 매매 실행 횟수 제한 - 1 트랜잭선이 2회가 됨.(2x5)
TODAY_TRADE_COUNT = 0   # 당일 실행된 매매 횟수 카운터
################################
COL10 = 10
COL15 = 15
COL16 = 16
################################
TARGET_PROFIT_PCT = 0.03  # 3% 수익 확정 기준
# TARGET_PROFIT_PCT = 0.008  # 0.8% 수익 확정 기준
################################

# LIVE_CONFIG에 스위치 추가
USE_VOLUME_FILTER = False  # 확신이 없을 땐 False로 두고 기존대로 운영
# --- [🧠 AI 이벤트 및 주문 가드 변수] ---

#
ACCESS_TOKEN = ""
TOKEN_EXPIRE_TIME = 0

# --- [🛡️ 글로벌 제어 변수] ---
TODAY_LOSS_COUNT = 0          
# MAX_ALLOWED_LOSSES = 100 # 임시로 100 으로 해서 안쓰는 것 처럼.

TRADING_SHUTDOWN_TODAY = False 
IS_ENGINE_RUNNING = True        # /start, /stop 제어용 글로벌 플래그
# MANUAL_CLEAR_LOCK = False       # 💡 [신규] /sell 청산 혹은 손절 후 당일 자동 재진입 금지 플래그
# ⏳ 토글 및 역상 스위칭 방지를 위한 글로벌 제어 변수
LAST_POSITION_SWITCH_TIME = datetime.now() - timedelta(minutes=10)  # 초기화 (즉시 진입 가능 상태)
# LAST_TRIGGERED_SIGNAL = "NEUTRAL"                                   # 마지막으로 발동된 신호 저장 ('bullish' 또는 'bearish')

LAST_ORDER_SIGNAL = None
# True 로 해야만 실행됨..
GEMINI_ENABLED = True   # 기본값 on
spreadsheet = None
trading_shutdown_flag = True
# --- [🧠 AI 이벤트 트리거 제어 변수] ---
CURRENT_MARKET_STATE = "RANGE" # 🟢 반드시 초기값을 명시적으로 선언해야 합니다.
PREV_MARKET_STATE = "RANGE"    # 초기 상태 바인딩
# 1부터 시작하는 카운터 변수 (함수 외부에 선언)
call_counter = 0
#####################################################
# Gemini 마지막 호출 시각
LAST_GEMINI_CALL = None
# 마지막 Gemini 방향
LAST_GEMINI_SIGNAL = None      # "BULLISH" / "BEARISH"
# 현재 보유 방향
CURRENT_POSITION = "NONE"      # NONE / LEV / INV

# AI 분석 완료 신호를 전달할 이벤트 객체
ai_analysis_event = threading.Event()


def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f: return json.load(f)
    raise FileNotFoundError("❌ config.json을 찾을 수 없습니다.")

CONFIG = load_config()
#################################################################################
# 제미나이 AI 클라이언트 인증 처리
if CONFIG.get("GEMINI_API_KEY"):
    ai_client = genai.Client(api_key=CONFIG.get("GEMINI_API_KEY"))
    print("ℹ️ [Gemini AI] 신형 API 인증 설정 완료.")
else:
    print("❌ [Gemini AI] API_KEY가 config.json에 누락되었습니다.")
#################################################################################
# --- [🔄 실시간 매매 알고리즘 매개변수 (구글 시트 CONFIG 탭에서 연동)] ---
LIVE_CONFIG = {
    # 🧠 [AI 일간 거시 영역]
    "AI_MARKET_STATE":"RANGE",
    "AI_TREND_DIRECTION":"NEUTRAL",
    "CONFIDENCE_SCORE":0.0, 
    #
    "SUPPORT_PCT":0, 
    "RESISTANCE_PCT":0,
    ########## 중요 ############
    # "MARKET_STATE": "RANGE",    # 실시간 엔진 상태 (STRONG_TREND_UP / STRONG_TREND_DOWN / RANGE)
    # "TREND_DIRECTION": "NEUTRAL",        # 실시간 수식 신호 (BULLISH / BEARISH / NEUTRAL)
    ############################
    # 3종.. 손실 로스 하는 파라메터들..
    "TARGET_PROFIT_PERCENT": 1.0,
    #
    "TRAILING_START_PERCENT": 0.5,   # 트레일링 스탑 발동 기준 수익률 (%)
    "TRAILING_STOP_PERCENT": 0.1,    # 고점 대비 허용할 하락 폭 (%)
    "HARD_STOP_PERCENT": 0.5,       # 진입가 대비 무조건 청산할 하드 손절 라인 (%)
    #############################
    "BUY_SLOPE_THRESHOLD": 0.14,
    "SELL_SLOPE_THRESHOLD": -0.08,
    #############################
    "DECISION": "",
    "AI_SUMMARY": "", # 👈 기존 SUMMARY를 AI_SUMMARY로 분리
    #

}

BASELINE_CONFIG = {}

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
        total_eval, cash, holdings = fetch_account_balance(force=True)
        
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


def save_trading_state(state_data):
    """로컬에 감시용 상태 변수 실시간 저장"""
    try:
        with open(STATE_PATH, 'w', encoding='utf-8') as f:
            json.dump(state_data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        log_to_file(f"❌ [상태 파일 저장 실패]: {e}")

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

import re

# def execute_gemini_decision(ai_signal):
#     """
#     ai_signal : "BULLISH" | "BEARISH"
#     스위칭 매매 허용.
#     """
#     total_eval, cash, holdings = fetch_account_balance()

#     # ===============================
#     # 📈 상승장 (BULLISH)
#     # ===============================
#     if ai_signal == "BULLISH":
#         if KOR_LEV in holdings:
#             log_to_file("ℹ️ [Gemini] 이미 레버리지 포지션을 보유 중입니다. 매수 스킵.")
#             return

#         df_lev = fetch_minutes_only_from_kor(KOR_LEV)
#         if df_lev is None or df_lev.empty:
#             log_to_file("❌ [Gemini 매수 실패] 레버리지 현재가를 가져오지 못함")
#             return
        
#         current_price_lev = float(df_lev['stck_prpr'].iloc[-1])

#         # 기존 인버스 매도 (스위칭)
#         if KOR_INV in holdings:
#             qty = holdings[KOR_INV]["qty"]
#             if qty > 0:
#                 old_cash = cash
#                 log_to_file(f"🔄 [스위칭] 인버스 {qty}주 매도 실행 (BULLISH 전환)")
#                 log_to_sheet_col(COL16, f"🔄 [스위칭] 인버스 {qty}주 매도 실행 (BULLISH 전환)")
#                 send_telegram_message(f"🔄 [스위칭] 인버스 {qty}주 매도 실행 (BULLISH 전환)")
                
#                 if execute_market_order(KOR_INV, "SELL", qty):
#                     time.sleep(1.5)
#                     total_eval, cash, holdings = fetch_account_balance()

#         # ----------------------------------------------------
#         # 🛒 잔여 현금 탈탈 털어 연속 매수 로직 (최대 3회)
#         # ----------------------------------------------------
#         bought_any = False
#         for attempt in range(1, 4):
#             qty = get_buy_possible_qty(KOR_LEV, current_price_lev)
#             if qty <= 0:
#                 if attempt == 1:
#                     log_to_file(f"❌ [Gemini 매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주 (예수금 부족 또는 동기화 지연)")
#                     log_to_sheet_col(COL16, f"❌ [Gemini 매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주")
#                     send_telegram_message(f"❌ [Gemini 매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주")
#                 break

#             log_to_file(f"🚀 [Gemini 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")
#             log_to_sheet_col(COL16, f"🚀 [Gemini 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")
#             send_telegram_message(f"🚀 [Gemini 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")

#             if execute_market_order(KOR_LEV, "BUY", qty):
#                 bought_any = True
#                 time.sleep(1.0)  # 체결 처리 및 잔고 갱신 대기
#                 # 최신 현재가 및 잔고 갱신 후 재측정
#                 df_lev = fetch_minutes_only_from_kor(KOR_LEV)
#                 if df_lev is not None and not df_lev.empty:
#                     current_price_lev = float(df_lev['stck_prpr'].iloc[-1])

#         # 🔥 매수가 단 1회라도 성공했으면 PEAK_RETURN 0.0% 리셋
#         if bought_any:
#             state = load_trading_state()
#             state["PEAK_RETURN"][KOR_LEV] = 0.0
#             save_trading_state(state)
#             log_to_file(f"🧹 [{KOR_LEV}] 매수 완료 - PEAK_RETURN 0.0% 초기화")

#         return

#     # ===============================
#     # 📉 하락장 (BEARISH)
#     # ===============================
#     if ai_signal == "BEARISH":
#         if KOR_INV in holdings:
#             log_to_file("ℹ️ [Gemini] 이미 인버스 포지션을 보유 중입니다. 매수 스킵.")
#             return

#         # 과낙폭 판별을 위해 레버리지 데이터 및 인버스 데이터 모두 수집
#         df_lev = fetch_minutes_only_from_kor(KOR_LEV)
#         df_inv = fetch_minutes_only_from_kor(KOR_INV)

#         if df_inv is None or df_inv.empty:
#             log_to_file("❌ [Gemini 매수 실패] 인버스 현재가를 가져오지 못함")
#             return

#         # ------------------------------------------------------------------
#         # 🛡️ [과낙폭 안전장치 적용]
#         # 레버리지(지수) 차트 기준 단기 과매도/폭락 구간인지 검증
#         # ------------------------------------------------------------------
#         if is_oversold_condition(df_lev, rsi_threshold=32.0, drop_threshold=-1.8):
#             msg = "🛑 [과낙폭 경보] 지수가 이미 단기 폭락/과매도 구간입니다. 추격 인버스 매수 및 레버리지 스위칭을 차단합니다."
#             log_to_file(msg)
#             log_to_sheet_col(COL16, msg)
#             send_telegram_message(msg)
#             return  # 👈 여기서 바로 종료하여 인버스 추격 매수와 레버리지 매도를 차단함!

#         current_price_inv = float(df_inv['stck_prpr'].iloc[-1])

#         # 기존 레버리지 매도 (스위칭)
#         if KOR_LEV in holdings:
#             qty = holdings[KOR_LEV]["qty"]
#             if qty > 0:
#                 old_cash = cash
#                 # 기존 (오해하기 쉬운 문구)

#                 # log_to_file(f"🔄 [스위칭] 레버리지 {qty}주 매도 실행 (BEARISH 전환)")
#                 # log_to_sheet_col(COL16, f"🔄 [스위칭] 레버리지 {qty}주 매도 실행 (BEARISH 전환)")
#                 # send_telegram_message(f"🔄 [스위칭] 레버리지 {qty}주 매도 실행 (BEARISH 전환)")
#                 log_to_file(f"🧹 [포지션 청산] {ai_signal} 전환을 위해 기존 보유 중인 레버리지 {qty}주 전량 매도")
#                 log_to_sheet_col(COL16, f"🧹 [포지션 청산] {ai_signal} 전환을 위해 기존 보유 중인 레버리지 {qty}주 전량 매도")
#                 send_telegram_message(f"🧹 [포지션 청산] {ai_signal} 전환을 위해 기존 보유 중인 레버리지 {qty}주 전량 매도")
                
#                 if execute_market_order(KOR_LEV, "SELL", qty):
#                     time.sleep(1.5)
#                     total_eval, cash, holdings = fetch_account_balance()

#         # ----------------------------------------------------
#         # 🛒 잔여 현금 탈탈 털어 연속 매수 로직 (최대 3회)
#         # ----------------------------------------------------
#         bought_any = False
#         for attempt in range(1, 4):
#             qty = get_buy_possible_qty(KOR_INV, current_price_inv)
#             if qty <= 0:
#                 if attempt == 1:
#                     log_to_file(f"❌ [Gemini 매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주 (예수금 부족 또는 동기화 지연)")
#                     log_to_sheet_col(COL16, f"❌ [Gemini 매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주")
#                     send_telegram_message(f"❌ [Gemini 매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주")
#                 break

#             log_to_file(f"🚀 [Gemini 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")
#             log_to_sheet_col(COL16, f"🚀 [Gemini 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")
#             send_telegram_message(f"🚀 [Gemini 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")

#             if execute_market_order(KOR_INV, "BUY", qty):
#                 bought_any = True
#                 time.sleep(1.0)  # 체결 처리 및 잔고 갱신 대기
#                 # 최신 현재가 및 잔고 갱신 후 재측정
#                 df_inv = fetch_minutes_only_from_kor(KOR_INV)
#                 if df_inv is not None and not df_inv.empty:
#                     current_price_inv = float(df_inv['stck_prpr'].iloc[-1])

#         # 🔥 매수가 단 1회라도 성공했으면 PEAK_RETURN 0.0% 리셋
#         if bought_any:
#             state = load_trading_state()
#             state["PEAK_RETURN"][KOR_INV] = 0.0
#             save_trading_state(state)
#             log_to_file(f"🧹 [{KOR_INV}] 매수 완료 - PEAK_RETURN 0.0% 초기화")

#         return

def execute_gemini_decision(ai_signal):
    """
    ai_signal : "BULLISH" | "BEARISH"
    - 스위칭 매매 완벽 폐지: 매도(청산)와 매수(신규 진입)를 독립적으로 분리 처리
    """
    total_eval, cash, holdings = fetch_account_balance()

    # =========================================================================
    # 📈 1. BULLISH (상승장 신호)
    # =========================================================
    if ai_signal == "BULLISH":
        # Case A: 반대 포지션(인버스)을 보유 중이라면 -> 매도만 실행하여 현금화 후 종료
        if KOR_INV in holdings:
            qty = holdings[KOR_INV]["qty"]
            if qty > 0:
                log_to_file(f"🧹 [포지션 청산] BULLISH 신호 감지 -> 보유 중인 인버스 {qty}주 전량 매도 (현금화)")
                log_to_sheet_col(COL16, f"🧹 [포지션 청산] BULLISH 신호 감지 -> 보유 중인 인버스 {qty}주 전량 매도 (현금화)")
                send_telegram_message(f"🧹 [포지션 청산] BULLISH 신호 감지 -> 보유 중인 인버스 {qty}주 전량 매도 (현금화)")
                
                execute_market_order(KOR_INV, "SELL", qty)
            return  # 🚨 매도 후 즉시 종료 (당 회차 신규 매수 금지 -> 현금 보유 관망)

        # Case B: 이미 레버리지를 보유 중인 경우 -> 중복 매수 스킵
        if KOR_LEV in holdings:
            log_to_file("ℹ️ [Gemini] 이미 레버리지 포지션을 보유 중입니다. 추가 매수 스킵.")
            return

        # Case C: 보유 종목이 없는 완전 무포지션 상태 -> 신규 레버리지 매수 검토
        df_lev = fetch_minutes_only_from_kor(KOR_LEV)
        if df_lev is None or df_lev.empty:
            log_to_file("❌ [Gemini 매수 실패] 레버리지 현재가를 가져오지 못함")
            return
        
        current_price_lev = float(df_lev['stck_prpr'].iloc[-1])

        # 🛒 잔여 현금 분할 매수 로직 (최대 3회)
        bought_any = False
        for attempt in range(1, 4):
            qty = get_buy_possible_qty(KOR_LEV, current_price_lev)
            if qty <= 0:
                if attempt == 1:
                    log_to_file(f"❌ [Gemini 매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주 (예수금 부족 또는 동기화 지연)")
                    log_to_sheet_col(COL16, f"❌ [Gemini 매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주")
                    send_telegram_message(f"❌ [Gemini 매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주")
                break

            log_to_file(f"🚀 [Gemini 신규 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")
            log_to_sheet_col(COL16, f"🚀 [Gemini 신규 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")
            send_telegram_message(f"🚀 [Gemini 신규 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")

            if execute_market_order(KOR_LEV, "BUY", qty):
                bought_any = True
                time.sleep(1.0)  # 체결 및 잔고 반영 대기
                df_lev = fetch_minutes_only_from_kor(KOR_LEV)
                if df_lev is not None and not df_lev.empty:
                    current_price_lev = float(df_lev['stck_prpr'].iloc[-1])

        # 매수 성공 시 고점 수익률(PEAK_RETURN) 초기화
        if bought_any:
            state = load_trading_state()
            state["PEAK_RETURN"][KOR_LEV] = 0.0
            save_trading_state(state)
            log_to_file(f"🧹 [{KOR_LEV}] 신규 매수 완료 - PEAK_RETURN 0.0% 초기화")

        return

    # =========================================================================
    # 📉 2. BEARISH (하락장 신호)
    # =========================================================
    if ai_signal == "BEARISH":
        # Case A: 반대 포지션(레버리지)을 보유 중이라면 -> 매도만 실행하여 현금화 후 종료
        if KOR_LEV in holdings:
            qty = holdings[KOR_LEV]["qty"]
            if qty > 0:
                log_to_file(f"🧹 [포지션 청산] BEARISH 신호 감지 -> 보유 중인 레버리지 {qty}주 전량 매도 (현금화)")
                log_to_sheet_col(COL16, f"🧹 [포지션 청산] BEARISH 신호 감지 -> 보유 중인 레버리지 {qty}주 전량 매도 (현금화)")
                send_telegram_message(f"🧹 [포지션 청산] BEARISH 신호 감지 -> 보유 중인 레버리지 {qty}주 전량 매도 (현금화)")
                
                execute_market_order(KOR_LEV, "SELL", qty)
            return  # 🚨 매도 후 즉시 종료 (당 회차 신규 매수 금지 -> 현금 보유 관망)

        # Case B: 이미 인버스를 보유 중인 경우 -> 중복 매수 스킵
        if KOR_INV in holdings:
            log_to_file("ℹ️ [Gemini] 이미 인버스 포지션을 보유 중입니다. 추가 매수 스킵.")
            return

        # Case C: 보유 종목이 없는 완전 무포지션 상태 -> 신규 인버스 매수 검토
        df_lev = fetch_minutes_only_from_kor(KOR_LEV)
        df_inv = fetch_minutes_only_from_kor(KOR_INV)

        if df_inv is None or df_inv.empty:
            log_to_file("❌ [Gemini 매수 실패] 인버스 현재가를 가져오지 못함")
            return

        # 🛡️ [과낙폭 안전장치 적용]
        if is_oversold_condition(df_lev, rsi_threshold=32.0, drop_threshold=-1.8):
            msg = "🛑 [과낙폭 경보] 지수가 단기 폭락/과매도 구간입니다. 추격 인버스 매수를 차단합니다."
            log_to_file(msg)
            log_to_sheet_col(COL16, msg)
            send_telegram_message(msg)
            return

        current_price_inv = float(df_inv['stck_prpr'].iloc[-1])

        # 🛒 잔여 현금 분할 매수 로직 (최대 3회)
        bought_any = False
        for attempt in range(1, 4):
            qty = get_buy_possible_qty(KOR_INV, current_price_inv)
            if qty <= 0:
                if attempt == 1:
                    log_to_file(f"❌ [Gemini 매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주 (예수금 부족 또는 동기화 지연)")
                    log_to_sheet_col(COL16, f"❌ [Gemini 매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주")
                    send_telegram_message(f"❌ [Gemini 매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주")
                break

            log_to_file(f"🚀 [Gemini 신규 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")
            log_to_sheet_col(COL16, f"🚀 [Gemini 신규 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")
            send_telegram_message(f"🚀 [Gemini 신규 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")

            if execute_market_order(KOR_INV, "BUY", qty):
                bought_any = True
                time.sleep(1.0)  # 체결 및 잔고 반영 대기
                df_inv = fetch_minutes_only_from_kor(KOR_INV)
                if df_inv is not None and not df_inv.empty:
                    current_price_inv = float(df_inv['stck_prpr'].iloc[-1])

        # 매수 성공 시 고점 수익률(PEAK_RETURN) 초기화
        if bought_any:
            state = load_trading_state()
            state["PEAK_RETURN"][KOR_INV] = 0.0
            save_trading_state(state)
            log_to_file(f"🧹 [{KOR_INV}] 신규 매수 완료 - PEAK_RETURN 0.0% 초기화")

        return
        
# ==============================================================================

import datetime as dt_module
import threading
import json
import time

def log_to_sheet_col(col, trade_log_text):
    """
    📊 [구글 시트 TRADING 탭 실시간 매매 일지 기록 - 스레드/시간 안심 버전]
    시간 처리를 스레드 생성 직전에 먼저 완료하여 스레드 내부 시간 충돌을 완벽 차단합니다.
    """
    # 1. 스레드에 들어가기 '전' 메인 흐름에서 미리 시간 문자열을 확정 (스레드 시간 에러 방지)
    try:
        now_str = dt_module.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")

    def _worker(time_stamp, target_col_idx, log_msg):
        try:
            # 2. 서비스 계정 및 설정 경로 탐색
            sa_path = globals().get('SERVICE_ACCOUNT') or globals().get('SERVICE_ACCOUNT_FILE') or globals().get('SERVICE_ACCOUNT_PATH')
            cfg_path = globals().get('CONFIG_PATH', 'config.json')

            if not sa_path:
                log_to_file("❌ [시트 기록 실패]: SERVICE_ACCOUNT 경로 변수가 없습니다.")
                return

            # 3. 구글 API 인증
            scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
            try:
                from google.oauth2.service_account import Credentials
                creds = Credentials.from_service_account_file(sa_path, scopes=scope)
            except ImportError:
                import oauth2client.service_account
                creds = oauth2client.service_account.ServiceAccountCredentials.from_json_keyfile_name(sa_path, scope)

            client = gspread.authorize(creds)

            # 4. 시트 로드
            with open(cfg_path, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            spreadsheet_id = cfg.get("SPREADSHEET_ID")
            
            sheet = client.open_by_key(spreadsheet_id).worksheet("TRADING")

            # 5. 행 데이터 생성 (A열 = 미리 만들어둔 time_stamp)
            row_data = [""] * target_col_idx
            row_data[0] = str(time_stamp)                     # A열: 시간
            row_data[target_col_idx - 1] = str(log_msg)       # 지정열: 내용

            # 6. 시트 2번째 행에 직접 삽입
            sheet.insert_row(row_data, 2)
            log_to_file(f"ℹ️ [시트 기록 성공] [{time_stamp}] A열(시간) & {target_col_idx}번 열 기입 완료")

        except Exception as err:
            # 스레드가 조용히 죽지 않도록 예외 상황을 파일 로그로 강제 배출
            log_to_file(f"❌ [시트 스레드 내부 에러 발생]: {type(err).__name__} - {err}")

    # 열(col) 번호 안전 계산
    try:
        if isinstance(col, str) and col.strip().isalpha():
            c_idx = ord(col.strip().upper()[0]) - ord('A') + 1
        else:
            c_idx = int(col)
        c_idx = max(1, c_idx)
    except Exception:
        c_idx = 1

    # 확정된 인자값들만 스레드로 안전하게 넘겨서 실행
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

def is_oversold_condition(df, rsi_threshold=32.0, drop_threshold=-1.8):
    """
    지나친 단기 과낙폭(Oversold) 구간인지 판별하는 안전장치 함수
    - rsi_threshold: 5분봉 RSI가 32 이하이면 과매도
    - drop_threshold: 당일 고점 대비 -1.8% 이상 폭락했으면 과매도
    """
    if df is None or len(df) < 15:
        return False

    try:
        # 1. 5분봉 종가 기준 RSI 계산
        close_prices = df['stck_prpr'].astype(float)
        current_rsi = calculate_rsi(close_prices, period=14)

        # 2. 당일 고점 대비 현재가 낙폭 계산 (%)
        high_price = float(df['stck_hgpr'].max())
        current_price = float(close_prices.iloc[-1])
        drop_rate = ((current_price - high_price) / high_price) * 100

        # 조건 충족 여부 체크
        if current_rsi <= rsi_threshold or drop_rate <= drop_threshold:
            log_to_file(f"⚠️ [과낙폭 감지] 5분봉 RSI: {current_rsi:.1f} (기준: {rsi_threshold}), 고점대비: {drop_rate:.2f}% (기준: {drop_threshold}%)")
            return True

    except Exception as e:
        log_to_file(f"⚠️ [과매도 판별 오류]: {e}")
        
    return False

# ==============================================================================
# 📥 execute_market_order
# ==============================================================================
def execute_market_order(ticker, side, qty):
    """
    시장가 주문 집행 및 구글 시트 TRADING 탭 K 컬럼 실시간 매매 내역 기록 엔진
    - side: 'BUY' 또는 'SELL'
    - 성공 시 K 컬럼(11번째 열)에 "매수 : (종목명)(수량주)" 형태로 기록
    """
    global TODAY_TRADE_COUNT

    if qty <= 0:
        return False
        
    # 이미 x회 이상이면 주문 자체를 실행하지 않음
    if TODAY_TRADE_COUNT >= MAX_DAILY_TRADES:
        log_to_file(f"⛔ [매매 중단] 당일 최대 매매 횟수({TODAY_TRADE_COUNT}/{MAX_DAILY_TRADES}회) 초과로 주문 거부")
        log_to_sheet_col(COL16,f"⛔ [매매 중단] 당일 최대 매매 횟수({TODAY_TRADE_COUNT}/{MAX_DAILY_TRADES}회) 초과로 주문 거부")
        return False
    else :
        log_to_file(f"🌟 [매매 허용] 당일 최대 매매 횟수({TODAY_TRADE_COUNT}/{MAX_DAILY_TRADES}회) - 주문 가능")
        log_to_sheet_col(COL16,f"🌟 [매매 허용] 당일 최대 매매 횟수({TODAY_TRADE_COUNT}/{MAX_DAILY_TRADES}회) - 주문 가능")
        
    log_to_file(f"ℹ️ [주문 실행 시도] {ticker} | {side} | {qty}주 시장가 주문")
    log_to_sheet_col(COL16,f"ℹ️ [주문 실행 시도] {ticker} | {side} | {qty}주 시장가 주문")

    tok = get_access_token()
    if not tok:
        log_to_file("❌ [주문 실패] 액세스 토큰을 획득하지 못해 주문을 취소합니다.")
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
        "ACNT_PRDT_CD": CONFIG.get("ACNT_CD","01"),
        "PDNO": ticker,
        "ORD_DVSN": "01",
        "ORD_QTY": str(int(qty)),
        "ORD_UNPR": "0"
    }
    
    try:
        res = requests.post(url, headers=headers, json=data)
        res_json = res.json()
        
        if res_json.get("rt_cd") == "0":
            ord_no = res_json.get("output", {}).get("ODNO", "알수없음")
            log_to_file(f"✅ [주문 성공] {side} 완료 | 주문번호: {ord_no} | {ticker} {qty}주")
            
            # =========================================================================
            # 📊 [시트 기록 함수 호출] 지저분한 시트 로직은 가라! 단 한 줄로 해결
            # =========================================================================
            stock_name = "레버리지" if ticker == KOR_LEV else ("인버스" if ticker == KOR_INV else ticker)
            side_kor = "✅ 매수" if side == "BUY" else "✅ 매도"
            trade_log_text = f"{side_kor} : {stock_name}({int(qty)}주)"
            
            # 새로 만든 간결한 구글 시트 기록 전용 함수 호출
            log_to_sheet_col(COL15,trade_log_text)
            # =========================================================================
            
            # success            
            TODAY_TRADE_COUNT += 1  # 🔥 카운트 1 증가
            log_to_file(f"✅ 주문 성공 ({side}) | 당일 매매 횟수: {TODAY_TRADE_COUNT}/{MAX_DAILY_TRADES}")

            return True
        
        else:
            msg = res_json.get("msg1", "오류 메시지 없음")
            log_to_file(f"❌ [주문 실패] {res_json.get('rt_cd')} | {msg}")
            # 새로 만든 간결한 구글 시트 기록 전용 함수 호출
            log_to_sheet_col(COL15,f"❌ [주문 실패] {res_json.get('rt_cd')} | {msg}")

            return False
            
    except Exception as e:
        log_to_file(f"❌ [주문 API 호출 예외 발생]: {e}")
        return False
    
BALANCE_CACHE = {
    "timestamp": 0,
    "total_eval": 0,
    "cash": 0,
    "holdings": {}
}

# ==============================================================================
# 📥 fetch_account_balance
# ==============================================================================
def fetch_account_balance(force=False):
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
# 📈 OLS 최소자승법 기반 5분 분봉 선형 회귀 기울기 계산 함수
# ==============================================================================
from scipy import stats

# ==============================================================================
# 📈 TRIX 및 이동평균선(MA) 계산 유틸리티 함수
# ==============================================================================
def calculate_trix(df, column='stck_prpr', n=12):
    """
    TRIX(Triple Exponential Average) 지표 및 기울기(상승여부) 계산
    """
    if df is None or len(df) < (n * 3 + 2):
        return pd.Series(dtype=float), False

    price = pd.to_numeric(df[column], errors='coerce')
    
    # 지수이동평균(EMA) 3중 연산
    ema1 = price.ewm(span=n, adjust=False).mean()
    ema2 = ema1.ewm(span=n, adjust=False).mean()
    ema3 = ema2.ewm(span=n, adjust=False).mean()
    
    # TRIX 값 (지수이동평균의 1주기 변화율 %)
    trix = ema3.pct_change() * 100
    
    # TRIX 상승 여부 (최근 1분전 대비 현재 TRIX 값이 증가했는지 판별)
    is_trix_rising = False
    if len(trix.dropna()) >= 2:
        is_trix_rising = trix.iloc[-1] > trix.iloc[-2]
        
    return trix, is_trix_rising

def check_ma_proximity(df, column='stck_prpr', ma_period=20, threshold_pct=0.3):
    """
    현재 가격이 이동평균선 근처(±threshold_pct 범위 내)에 위치하는지 검증
    """
    if df is None or len(df) < ma_period:
        return False, 0.0

    price = pd.to_numeric(df[column], errors='coerce')
    ma = price.rolling(window=ma_period).mean().iloc[-1]
    current_price = price.iloc[-1]
    
    if pd.isna(ma) or ma == 0:
        return False, 0.0

    # 이동평균선과의 이격률 계산 (%)
    disparity_pct = abs(current_price - ma) / ma * 100.0
    is_near_ma = disparity_pct <= threshold_pct
    
    return is_near_ma, disparity_pct

def calculate_slope_and_r2(df, column, window):
    """Return scaled slope and R^2 for the latest window."""
    if df is None or len(df) < window or column not in df.columns:
        return 0.0, 0.0

    y = pd.to_numeric(df[column].tail(window), errors="coerce").dropna().values
    if len(y) < window or np.all(y == y[0]):
        return 0.0, 0.0

    x = np.arange(len(y))
    slope, intercept, r_value, p_value, std_err = stats.linregress(x, y)
    
    r2 = r_value**2
    
    # 💡 백분율(%) 변동성 단위 스케일링 적용 (단위 일치화)
    current_price = y[-1]
    scaled_slope = (slope / current_price) * 100 if current_price > 0 else 0.0
    return scaled_slope, r2

# ==============================================================================
# 🤖 실시간 분봉 동기화 및 메인 워커 루프
# 1. 1분 주기 주가 데이터 수집 & 정량 분석 워커 스레드
# Thread 1
# ==============================================================================
def data_handling_thread():
    # global MANUAL_CLEAR_LOCK
    global CURRENT_MARKET_STATE


    df_lev = None
    df_inv = None

    log_to_file("🤖 [데이터 수집 및 실시간 매매 조건 검색 엔진] 가동 시작\n")
    
    # 장 마감 청산이 오늘 실행되었는지 체크하는 플래그
    is_market_closing_cleared = False 
    
    while True:
        try:
             # ✅ 국장 시간에만 동작
            now = datetime.now()
            current_time_str = now.strftime("%H%M")             

            # 1. 📅 날짜가 바뀌면 장 마감 청산 완료 플래그 초기화
            if current_time_str == "0830":
                is_market_closing_cleared = False
                TODAY_TRADE_COUNT = 0
            
            # 핵심..시간 제한 루틴임. victor
            if "0900" <= current_time_str < "0902":
                log_to_file("⏱️ [장 초반 가드] 09:02 이전 신규 진입 대기 중...\n")
                time.sleep(60)
                continue

            # =================================================================
            # 📅 여기서부터는 평일(월~금) 장중 시간대 ("0900" <= current_time <= "1530")
            # =================================================================
            if now.weekday() >= 5 or not ("0900" <= current_time_str < "1530"):
                log_to_file("🌙 장외 시간 - 대기중(data_handling_thread)\n")
                time.sleep(300)      # 5분마다만 확인
                continue
            
            # 장이 열려 있을 때만 시트 설정 로드 & 작업 진행
            load_config_from_google_sheet()
            log_to_file("⚙️ [data_handling_thread] 가동 중\n")

            if not IS_ENGINE_RUNNING:
                time.sleep(10)
                continue
            
            # 🚨 [신규 추가] ⏱️ 오후 3시 20분 ~ 3시 30분 사이 당일 포지션 전량 강제 매도 (오버나잇 방지)
            # if "1520" <= current_time_str < "1530":
            if "1520" == current_time_str :
                log_to_file("⏱️ [장 마감 타임가드] 동시호가 진입 전 당일 포지션 전량 청산을 시작합니다.\n")
                send_telegram_message("⏱️ <b>[장 마감 타임가드]</b> 동시호가 진입 전 당일 포지션 전량 청산을 시작합니다.\n")

            if "1528" <= current_time_str < "1530" and not is_market_closing_cleared:
                total_eval, cash, holdings = fetch_account_balance()
                for target_ticker in [KOR_LEV, KOR_INV]:
                    if target_ticker in holdings:
                        qty_to_sell = holdings[target_ticker]["qty"]
                        pname = holdings[target_ticker]["pname"]
                        if qty_to_sell > 0:
                            old_cash = cash
                            if execute_market_order(target_ticker, "SELL", qty_to_sell):
                                total_eval, cash, holdings = wait_for_cash(old_cash)
                                send_telegram_message(f"⭕ <b>장마감 강제 청산 완료:</b> {pname} {qty_to_sell}주 매도 완료")
                is_market_closing_cleared = True
                time.sleep(60)
                continue

            df_lev = fetch_minutes_only_from_kor(KOR_LEV)
            if df_lev is not None and not df_lev.empty:
                sync_df_to_google_sheet(df_lev)
                log_minute_bar_to_db(KOR_LEV, df_lev) # 👈 레버리지 분봉 DB 누적
                
            time.sleep(1)
            df_inv = fetch_minutes_only_from_kor(KOR_INV)

            if df_inv is not None and not df_inv.empty:
                log_minute_bar_to_db(KOR_INV, df_inv) # 👈 인버스 분봉 DB 누적

            ###################################################################
            # =================================================================
            # 🤖 [Gemini AI 신호 집행 구역 - 최종 안전 보완 버전]
            # =================================================================

            # now = datetime.now()
            now = datetime.now()
            today_str = now.strftime("%Y%m%d")
            current_time_str = now.strftime("%H%M") # "0905" 형태

            # 🎯 오늘 날짜 기준으로 최소 1회 이상 Gemini 함수가 호출되었는지 체크
            is_analysis_done = (
                LIVE_CONFIG.get("LAST_CALL_DATE") == today_str and 
                bool(LIVE_CONFIG.get("IS_ANALYSIS_DONE", False))
            )

            if not is_analysis_done:
                # 🚨 [보완] 09:05 이후 프로그램 재시작 시, 이전 분석 기록이 없더라도 시초 매수를 스킵
                if current_time_str > "0905":
                    log_to_file("⚠️ [Gemini Signal] 09:05 이후 재시작 감지 - 당일 첫 AI 시초 매수 로직을 스킵합니다.")
                    # 다음 분부터 정상 장중 추세 매매를 수행할 수 있도록 플래그를 완료 상태로 강제 변경
                    LIVE_CONFIG["LAST_CALL_DATE"] = today_str
                    LIVE_CONFIG["IS_ANALYSIS_DONE"] = True
                else:
                    log_to_file("⏳ [Gemini Signal] 당일 첫 AI 분석 호출 대기 중...")

            else:
                ai_direction = LIVE_CONFIG.get("AI_TREND_DIRECTION", "HOLD")
                ai_status = LIVE_CONFIG.get("AI_MARKET_STATE", "RANGE") # AI_MARKET_STATE 또는 STATUS
                raw_confidence = LIVE_CONFIG.get("CONFIDENCE_SCORE", None)
                ai_confidence = float(raw_confidence) if raw_confidence is not None else 0.0

                # 💡 [.pop() 사용] 플래그를 읽자마자 LIVE_CONFIG에서 삭제하여 다음 분에 연속 발동되는 것 완전 차단!
                is_lowest_zone = bool(LIVE_CONFIG.pop("IS_LOWEST_ZONE", False))
                is_highest_zone = bool(LIVE_CONFIG.pop("IS_HIGHEST_ZONE", False))

                # 현재 실제 계좌 보유 포지션 확인 ('BULLISH', 'BEARISH', 'NONE')
                current_position = LIVE_CONFIG.get("CURRENT_POSITION", "NONE") 
                has_position = bool(LIVE_CONFIG.get("HAS_POSITION", False))

                # =============================================================
                # =============================================================
                # 🚨 [스위칭 & 포지션 결정 로직 - 안전 가드레일 강화]
                # =============================================================
                # =============================================================
                # 🚨 [스위칭 & 포지션 결정 로직]
                # =============================================================

                # 📉 [안전 가드레일] 단기 연속 하락 추세(급락장) 감지 계산
                is_falling_trend = False
                if df_lev is not None and len(df_lev) >= 5:
                    try:
                        close_col = next((col for col in ['close', 'Close', '종가', 'CLOSE', 'current'] if col in df_lev.columns), None)
                        if close_col:
                            recent_closes = df_lev[close_col].tail(5).astype(float)
                            ma5 = recent_closes.mean()
                            current_close = recent_closes.iloc[-1]
                            # 현재가가 5봉 평균보다 낮고, 직전 봉보다도 낮아 연속 하락 중일 때
                            if current_close < ma5 and current_close < recent_closes.iloc[-2]:
                                is_falling_trend = True
                    except Exception as e:
                        log_to_file(f"⚠️ [추세 가드 계산 예외] {e}")

                # -------------------------------------------------------------
                # 1. 🚨 [최우선] 극단 구간 감지 시 스위칭 (장세 상태 + AI 방향성 + 중복 보유 방어)
                # -------------------------------------------------------------
                if is_lowest_zone:
                    # 박스권(RANGE)이면서 AI 판단도 레버리지(BULLISH)를 지지할 때만 진입
                    if ai_status == "RANGE":
                        if ai_direction == "BULLISH":
                            if is_falling_trend:
                                msg = f"🛑 [진입 차단] 바닥권 감지 및 AI BULLISH 상태이나, 단기 연속 하락 추세 중이므로 레버리지 매수를 차단합니다."
                                log_to_file(msg); log_to_sheet_col(COL16, msg)
                            elif current_position != "BULLISH":
                                msg = f"📉 [Gemini Signal] 박스권 바닥 및 AI BULLISH 일치! 레버리지(BULLISH) 스위칭 집행"
                                log_to_file(msg); log_to_sheet_col(COL16, msg)
                                execute_gemini_decision("BULLISH")
                            else:
                                log_to_file("📉 [Gemini Signal] 바닥권 감지되었으나 이미 레버리지 보유 중 (스킵)")
                        else:
                            log_to_file(f"📉 [Gemini Signal] 바닥권 감지되었으나 AI 판단({ai_direction})이 BULLISH가 아니므로 스위칭 보류")
                    else:
                        log_to_file(f"📉 [Gemini Signal] 바닥권 감지되었으나 추세장({ai_status})이므로 역매매 보류")

                elif is_highest_zone:
                    # 박스권(RANGE)이면서 AI 판단도 인버스(BEARISH)를 지지할 때만 진입
                    if ai_status == "RANGE":
                        if ai_direction == "BEARISH":
                            if current_position != "BEARISH":
                                msg = f"📈 [Gemini Signal] 박스권 천장 및 AI BEARISH 일치! 인버스(BEARISH) 스위칭 집행"
                                log_to_file(msg); log_to_sheet_col(COL16, msg)
                                execute_gemini_decision("BEARISH")
                            else:
                                log_to_file("📈 [Gemini Signal] 천장권 감지되었으나 이미 인버스 보유 중 (스킵)")
                        else:
                            log_to_file(f"📈 [Gemini Signal] 천장권 감지되었으나 AI 판단({ai_direction})이 BEARISH가 아니므로 스위칭 보류")
                    else:
                        log_to_file(f"📈 [Gemini Signal] 천장권 감지되었으나 추세장({ai_status})이므로 역매매 보류")

                # -------------------------------------------------------------
                # 4. ⚠️ 확신도 80% 미만 시 신규 진입/스위칭 제한 (현 포지션 유지)
                # -------------------------------------------------------------
                elif ai_confidence < 80:
                    msg = f"⚠️ [Gemini Signal] 확신도 부족 ({ai_confidence}% < 80%). 기존 포지션({current_position}) 유지"
                    log_to_file(msg); log_to_sheet_col(COL16, msg)

                # -------------------------------------------------------------
                # 5. 🟢 AI 판단이 HOLD(관망) 또는 NEUTRAL(중립)일 경우
                # -------------------------------------------------------------
                elif ai_direction in ["HOLD", "NEUTRAL"]:
                    msg = f"💤 [Gemini Signal] AI 판단 관망/중립({ai_direction}). 기존 포지션({current_position}) 유지"
                    log_to_file(msg); log_to_sheet_col(COL16, msg)

                # -------------------------------------------------------------
                # 6. 🔄 AI 신호에 따른 정상 포지션 스위칭 (확신도 80% 이상 조건 만족 시)
                # -------------------------------------------------------------
                else:
                    if ai_direction == "BULLISH" and is_falling_trend:
                        msg = f"🛑 [진입 차단] AI 판단은 BULLISH이나, 차트가 단기 급락 진행 중이므로 추격 매수를 차단합니다."
                        log_to_file(msg); log_to_sheet_col(COL16, msg)
                    elif ai_direction != current_position:
                        msg = f"🔄 [Gemini Signal] AI 판단({ai_direction})에 따른 포지션 스위칭 집행"
                        log_to_file(msg); log_to_sheet_col(COL16, msg)
                        execute_gemini_decision(ai_direction)
                    else:
                        msg = f"✅ [Gemini Signal] AI 판단({ai_direction})과 현재 포지션 일치. 유지"
                        log_to_file(msg); log_to_sheet_col(COL16, msg)
            ###################################################################
            ###################################################################
            ###################################################################
            ###################################################################

        except Exception as e:
            log_to_file(f"{e}\n\n{traceback.format_exc()}")
            time.sleep(60)

# ==============================================================================
# 🎯 [순위 1] 실시간 익절/손절 트레일링 스탑 감시 및 집행 코어 엔진 (TRAIL_STOP AND HARD_STOP))
# ==============================================================================
def run_stop_loss_engine(df_lev, df_inv):
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, trading_shutdown_flag
    global LAST_SIGNAL_TIME, CURRENT_AI_STATE # 💡 AI 분석 상태 변수 참조 추가

    try:
        # 🚨 [방어 코드 1] 한투 500 에러 발생 시 엔진이 죽거나 꼬이지 않게 통째로 패스
        try:
            total_eval, cash, holdings = fetch_account_balance()
        except Exception as balance_err:
            log_to_file(f"❌ [한투 서버 통신 장애] 잔고 조회 실패 (3초 후 재시도): {balance_err}")
            return  # 안전하게 패스

        # 🚨 [방어 코드 2] 당일 매매 종료 조건 통지
        if TRADING_SHUTDOWN_TODAY and trading_shutdown_flag:
            send_telegram_message(f"🔔 <b>당일 매매 종료 통지:</b> {TRADING_SHUTDOWN_TODAY}")
            trading_shutdown_flag = False
            return

        if not holdings: return

        state = load_trading_state()
        state_changed = False

        TODAY_LOSS_COUNT = state.get("TODAY_LOSS_COUNT", 0)
        TRADING_SHUTDOWN_TODAY = state.get("TRADING_SHUTDOWN_TODAY", False)

        if "PEAK_RETURN" not in state:
            state["PEAK_RETURN"] = {}
            state_changed = True

        # =====================================================================
        # 🎯 [순위 0순위] 목표 익절(TARGET_PROFIT_PERCENT) 체크 및 집행
        # =====================================================================
        TARGET_PROFIT_PCT = float(LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0)) / 100.0

        # (A) 레버리지(KOR_LEV) 익절
        if KOR_LEV in holdings and holdings[KOR_LEV]['qty'] > 0:
            current_price_lev = float(str(df_lev['stck_prpr'].iloc[-1]).replace(",", ""))
            avg_price_lev = float(holdings[KOR_LEV].get('avg_price', 0))
            if avg_price_lev > 0:
                return_lev = (current_price_lev - avg_price_lev) / avg_price_lev
                if return_lev >= TARGET_PROFIT_PCT:
                    success_sell = execute_market_order(KOR_LEV, 'SELL', holdings[KOR_LEV]['qty'])
                    if success_sell:
                        send_telegram_message(f"🎯 <b>[목표 익절]</b> KODEX 레버리지 목표 수익 도달 ({return_lev*100:.2f}%) -> 즉시 청산")
                        log_to_sheet_col(COL16, f"🎯 [익절] 레버리지 {return_lev*100:.2f}% 수익 청산")
                        LAST_SIGNAL_TIME = datetime.now()
                        log_trade_event_to_db(KOR_LEV, "SELL", holdings[KOR_LEV]['qty'], current_price_lev, "TARGET_PROFIT_CLEAR")
                        total_eval, cash, holdings = wait_for_cash(cash)

        # (B) 인버스(KOR_INV) 익절
        if KOR_INV in holdings and holdings[KOR_INV]['qty'] > 0:
            if df_inv is not None and not df_inv.empty:
                current_price_inv = float(str(df_inv['stck_prpr'].iloc[-1]).replace(",", ""))
                avg_price_inv = float(holdings[KOR_INV].get('avg_price', 0))
                if avg_price_inv > 0:
                    return_inv = (current_price_inv - avg_price_inv) / avg_price_inv
                    if return_inv >= TARGET_PROFIT_PCT:
                        success_sell = execute_market_order(KOR_INV, 'SELL', holdings[KOR_INV]['qty'])
                        if success_sell:
                            send_telegram_message(f"🎯 <b>[목표 익절]</b> KODEX 인버스 목표 수익 도달 ({return_inv*100:.2f}%) -> 즉시 청산")
                            log_to_sheet_col(COL16, f"🎯 [익절] 인버스 {return_inv*100:.2f}% 수익 청산")
                            LAST_SIGNAL_TIME = datetime.now()
                            log_trade_event_to_db(KOR_INV, "SELL", holdings[KOR_INV]['qty'], current_price_inv, "TARGET_PROFIT_CLEAR")
                            total_eval, cash, holdings = wait_for_cash(cash)

        # =====================================================================
        # 🛡️ 트레일링 스탑 & AI 지지선 기반 하드 스탑(Hard Stop) 감시
        # =====================================================================
        for ticker in [KOR_LEV, KOR_INV]:
            if ticker not in holdings: continue

            holding_info = holdings[ticker]
            qty = holding_info["qty"]
            pprice = holding_info["avg_price"]

            df_target = df_lev if ticker == KOR_LEV else df_inv
            current_price = float(df_target['stck_prpr'].iloc[-1]) if (df_target is not None and not df_target.empty) else holding_info["cprice"]
            current_return = ((current_price - pprice) / pprice) * 100 if pprice > 0 else 0.0

            if ticker not in state["PEAK_RETURN"]:
                state["PEAK_RETURN"][ticker] = max(0.0, current_return)
                state_changed = True
                log_to_file(f"ℹ️[PEAK NEW] {holding_info['pname']}({ticker}) 최초 등록: {current_return:.2f}%")
                log_to_sheet_col(COL16, f"ℹ️[PEAK NEW] {holding_info['pname']}({ticker}) 최초 등록: {current_return:.2f}%")

            if pprice <= 0: continue

            peak_return = state["PEAK_RETURN"][ticker]

            if peak_return < 0:
                peak_return = 0
                state["PEAK_RETURN"][ticker] = 0
                state_changed = True

            if current_return > peak_return:
                state["PEAK_RETURN"][ticker] = current_return
                peak_return = current_return
                state_changed = True
                log_to_file(f"ℹ️[PEAK UPDATE] {holding_info['pname']}({ticker}) 최고수익률 경신: {peak_return:.2f}%")
                log_to_sheet_col(COL16, f"ℹ️[PEAK UPDATE] {holding_info['pname']}({ticker}) 최고수익률 경신: {peak_return:.2f}%")

            trail = LIVE_CONFIG["TRAILING_STOP_PERCENT"]

            # 🚨 트레일링 스탑 감시
            if peak_return >= LIVE_CONFIG["TRAILING_START_PERCENT"]:
                if current_return > 0 and current_return <= (peak_return - trail):
                    log_to_file(f"🚨 트레일링 스탑 {holding_info['pname']} 최고:{peak_return:.2f}% 현재:{current_return:.2f}% 허용={trail:.2f}%")
                    old_cash = cash
                    success = execute_market_order(ticker, "SELL", qty)
                    if success:
                        total_eval, cash, holdings = wait_for_cash(old_cash)
                        state["PEAK_RETURN"].pop(ticker, None)
                        state_changed = True
                        log_trade_event_to_db(ticker, "SELL", qty, current_price, f"TRAILING_STOP(Peak:{peak_return:.2f}%, Cur:{current_return:.2f}%)")

                        send_telegram_message(
                            f"🚨 <b>트레일링 스탑</b>\n"
                            f"종목 : {holding_info['pname']}\n"
                            f"최고수익률 : {peak_return:.2f}%\n"
                            f"현재수익률 : {current_return:.2f}%"
                        )
                        log_to_sheet_col(COL15, f"🚨 트레일링 스탑 | 종목 : {holding_info['pname']} | 최고:{peak_return:.2f}% | 현재:{current_return:.2f}%")
                        break
                    
            # =====================================================================
            # 📈 [하드 손절 체계] - AI 동적 지지선 손절선 연동 로직
            # =====================================================================
            # 1) 기본 고정 하드 손절선 (예: -1.5%)
            fixed_hard_stop = -abs(float(LIVE_CONFIG.get('HARD_STOP_PERCENT', 1.5)))
            final_stop_th = fixed_hard_stop
            stop_reason_tag = "FIXED_HARD_STOP"

            # 2) AI 지지선 기반 손절가 산출 (LIVE_CONFIG 파싱)
            try:
                ai_support_pct = float(LIVE_CONFIG.get('SUPPORT_PCT', 0.0))  # 예: -0.80

                if ai_support_pct < 0:
                    BUFFER_PCT = 0.20
                    ai_stop_th = ai_support_pct - BUFFER_PCT
                    
                    if ai_stop_th > fixed_hard_stop:
                        final_stop_th = ai_stop_th
                        stop_reason_tag = f"AI_SUPPORT_LINE({ai_support_pct:.2f}%+버퍼)"
            except Exception as ai_parse_err:
                log_to_file(f"⚠️ [AI 지지선 파싱 예외 - 고정 손절선 적용]: {ai_parse_err}")

            # 메모리에 최종 결정된 손절선 저장
            LIVE_CONFIG['APPLIED_HARD_STOP'] = final_stop_th

            # [디버깅 로그]: 현재 수익률과 결정된 최종 손절 기준선 출력
            # log_to_file(f"⚠️ 스탑 로스 감시 [{holding_info['pname']}] 현재수익률: {current_return:.4f}% | 적용 손절선: {final_stop_th:.4f}% ({stop_reason_tag})")
            # log_to_sheet_col(COL16, f"⚠️ 스탑 로스 감시 [{holding_info['pname']}] 현재수익률: {current_return:.4f}% | 적용 손절선: {final_stop_th:.4f}% ({stop_reason_tag})")
            # 💡 [추가] 실제 목표 손절 가격(원) 계산
            target_stop_price = int(pprice * (1 + (final_stop_th / 100.0)))

            # [디버깅 로그]: 현재 수익률, 적용 손절선(%), 목표 손절가(원) 함께 출력
            # 💡 [손절 가격 산출] 매수가(pprice) 대비 최종 적용 손절선(final_stop_th) 적용
            target_stop_price = int(pprice * (1 + (final_stop_th / 100.0)))

            # [J컬럼 업데이트 및 로그 출력]
            # ※(또는 프로젝트의 J컬럼 변수)으로 J컬럼에 목표 손절가(원) 기록
            log_to_sheet_col(COL10, f"{target_stop_price:,}원 ({final_stop_th:.2f}%)")

            # [디버깅 로그]: 파일 로그 및 텍스트 로그
            log_msg = (
                f"⚠️ 스탑 로스 감시 [{holding_info['pname']}] "
                f"현재가: {current_price:,}원({current_return:.2f}%) | "
                f"목표 손절가: {target_stop_price:,}원 ({final_stop_th:.2f}%, {stop_reason_tag})"
            )
            log_to_file(log_msg)
            log_to_sheet_col(COL16, log_msg)

            # 3) 최종 손절선 이탈 시 청산 집행
            if current_return <= final_stop_th:
                log_to_file(f"⚠️ 스탑 로스({stop_reason_tag}) {holding_info['pname']} 손절선 이탈 전량 청산 (수익률: {current_return:.4f}% <= 기준: {final_stop_th:.4f}%)")
                old_cash = cash
                success = execute_market_order(ticker, "SELL", qty)
                if success:
                    state_changed = True
                    state["PEAK_RETURN"].pop(ticker, None)  # 매도 완료 시 PEAK 기록 제거
                    total_eval, cash, holdings = wait_for_cash(old_cash)
                    
                    # DB 기록
                    log_trade_event_to_db(ticker, "SELL", qty, current_price, f"STOP_LOSS({stop_reason_tag}, Th:{final_stop_th:.2f}%, Cur:{current_return:.2f}%)")

                    send_telegram_message(
                        f"⚠️ <b>스탑 로스 발동 ({stop_reason_tag})</b>\n"
                        f"종목 : {holding_info['pname']}\n"
                        f"적용 손절선 : {final_stop_th:.4f}%\n"
                        f"현재 수익률 : {current_return:.2f}%"
                    )
                    log_to_sheet_col(COL15,
                        f"⚠️ 스탑 로스 | {holding_info['pname']} | "
                        f"손절선: {final_stop_th:.4f}% ({stop_reason_tag}) | "
                        f"현재: {current_return:.2f}%"
                    )
                    break # 청산 발생 시 루프 탈출 후 상태 저장

        if state_changed:
            save_trading_state(state)
            log_to_file(f"[SAVE] PEAK={state['PEAK_RETURN']}")

    except Exception as e:
        log_to_file(f"❌ [실시간 감시 엔진 내부 오류]: {e}")

# ==============================================================================
# Thread 2: 초고속 실시간 스탑로스 감시 루프
# ==============================================================================
def stop_loss_thread():
    """💡 [신규] 한투 API 차단을 원천 봉쇄하는 3초 주기 초고속 실시간 손절 엔진"""
    log_to_file("🛡️ [실시간 초고속 익절/손절 감시 엔진] 가동 시작 (10초 주기)\n")
    while True:
        try:
            if not IS_ENGINE_RUNNING:
                time.sleep(10)
                continue

            now = datetime.now()
            current_time_str = now.strftime("%H%M")
            
            # 국장 시간에만 동작
            if now.weekday() >= 5 or not ("0900" <= current_time_str < "1530"):
                log_to_file("🌙 장외 시간 - 대기중(stop_loss_thread)\n")
                time.sleep(60)      # 1분마다 확인
                continue

            # if now.weekday() < 5 and ("0900" <= current_time_str <= "1530"):
            # 현재 시가 데이터 가볍게 호출
            df_lev = fetch_minutes_only_from_kor(KOR_LEV)
            df_inv = fetch_minutes_only_from_kor(KOR_INV)
            
            # 3초 주기로 초고속 엔진 구동
            if df_lev is not None:
                run_stop_loss_engine(df_lev, df_inv)
                
        except Exception as e:
            log_to_file(f"❌ [초고속 손절 루프 예외]: {e}")
            time.sleep(10) # ⚡ 10초마다 체크하여 실시간성 확보

        time.sleep(10) # ⚡ 10초마다 체크하여 실시간성 확보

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
            total_eval, cash, holdings = fetch_account_balance()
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
        time.sleep(0.5)

    log_to_file(
        f"ℹ️ 예수금 증가 확인 실패 ({timeout}초)"
    )

    return fetch_account_balance()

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
        qty = int(output.get("nrcvb_buy_qty", "0"))
        cash = output.get("ord_psbl_cash", "")
        amt = output.get("max_buy_amt", "")

        log_to_file(f"""
==============================
매수가능조회 성공
종목          : {ticker}
주문가능금액   : {cash}
최대매수금액   : {amt}
최대매수수량   : {qty}
==============================
"""
        )
        return qty

    except Exception as e:
        log_to_file(f"❌ 매수가능조회 예외\n{e}")
        return 0

# ==============================================================================
# 🎯 [해결 방법 1] 눌림목(Pullback) 재상승 진입 판정 로직
# ==============================================================================
def check_pullback_entry(df, th_buy=0.14):
    """
    [해결 방법 1] 고점 추격 매수를 방지하고 눌림목 후 재상승 시점에 진입
    패턴 조건:
      1. 기본 추세: 최근 OLS 기울기가 설정된 임계치(th_buy) 이상 유지 중 (상승 추세)
      2. 눌림목(조정): 최근 2~3분 이내에 가격 조정(1~2분 음봉/하락) 발생
      3. 재상승 전환: 
         - 현재 1분봉이 양봉(종가 > 시가)
         - 직전 봉 대비 가격이 반등(current_price > prev_price)
         - 최근 최고점 대비 적절히 눌린 상태 (고점 대비 0.05%~0.5% 아래)
    """
    if df is None or len(df) < 6:
        return False, "데이터 부족"

    prices = df['stck_prpr'].tail(6).values
    
    # 1. 시가/종가 정보 파싱 (한투 분봉 output2 포맷)
    # stck_oprc가 없을 경우 이전 종가를 시가 대용으로 사용
    if 'stck_oprc' in df.columns:
        opens = df['stck_oprc'].tail(6).values
    else:
        opens = np.roll(prices, 1)
        opens[0] = prices[0]

    current_price = prices[-1]
    prev_price = prices[-2]
    
    # 2. 최근 5분간의 최고가 및 눌림 폭 확인
    recent_high = np.max(prices[:-1]) # 현재 봉을 제외한 최근 5분 최고가
    pullback_pct = (recent_high - current_price) / recent_high * 100.0

    # 3. 최근 2~3분 내에 눌림(조정) 흔적이 있었는지 확인
    # (직전 2분 중 최소 1번 이상 음봉이거나 가격 하락이 존재)
    had_pullback = (prices[-2] < prices[-3]) or (prices[-3] < prices[-4]) or (prices[-2] < opens[-2])

    # 4. 현재 봉에서 재상승(Turnaround)으로 전환되었는지 확인
    is_rebounding = (current_price > prev_price) and (current_price >= opens[-1])

    # 5. 고점 대비 과도한 폭락이 아닌 '적정 눌림' 범위에 있는지 확인 (0.05% ~ 0.5% 눌림)
    is_valid_pullback_zone = 0.03 <= pullback_pct <= 0.60

    # 종합 판단
    if had_pullback and is_rebounding and is_valid_pullback_zone:
        reason = f"눌림목 반등 성공 (최고가:{recent_high} -> 눌림:{pullback_pct:.2f}% -> 재상승 전환)"
        return True, reason
        
    return False, f"눌림목 미성립 (HadPullback:{had_pullback}, Rebounding:{is_rebounding}, PullbackPct:{pullback_pct:.2f}%)"

# ==============================================================================
# 🧠 ***[알고리즘 엔진] analyze_slope_trend_strategy (눌림목 매수 적용 버전)
# ==============================================================================
LAST_DECISION_SIGNAL = "NEUTRAL"
LAST_SIGNAL_TIME = datetime.now()
PENDING_SIGNAL = None
PENDING_TIME = None

def calculate_slope_and_accel(df, column='stck_prpr', window=5):
    """현재 기울기(slope_now), 직전 기울기(slope_prev), 가속도(accel)를 반환"""
    if df is None or len(df) < (window + 1):
        return 0.0, 0.0, 0.0, 0.0  # slope_now, slope_prev, accel, r2

    # 1. 직전 윈도우 (window+1 전부터 1 전까지)
    y_prev = pd.to_numeric(df[column].iloc[-(window+1):-1], errors="coerce").dropna().values
    # 2. 현재 윈도우 (최근 window개)
    y_now = pd.to_numeric(df[column].tail(window), errors="coerce").dropna().values

    if len(y_now) < window or len(y_prev) < window:
        return 0.0, 0.0, 0.0, 0.0

    x = np.arange(window)
    
    # 기울기 계산
    slope_now, _, r_val, _, _ = stats.linregress(x, y_now)
    slope_prev, _, _, _, _ = stats.linregress(x, y_prev)

    # 퍼센트 스케일링
    curr_price = y_now[-1]
    scaled_now = (slope_now / curr_price) * 100 if curr_price > 0 else 0.0
    scaled_prev = (slope_prev / curr_price) * 100 if curr_price > 0 else 0.0
    
    # 가속도(Accel) 계산
    accel = scaled_now - scaled_prev
    r2 = r_val**2

    return scaled_now, scaled_prev, accel, r2

            
# ==============================================================================
# 프로그램 시작 시점에 현재 시간을 기록
start_time = time.time()

# 매수 로직이 실행되는 곳 바로 위에 배치
def check_stabilization():
    if (time.time() - start_time) < 60 :  # 60초 = 1분
        print("********************시스템 안정화 대기 중: 매수 로직을 건너뜁니다.")
        return False
    return True


# ==============================================================================
# 구글 시트 동기화 로직 관련
# ==============================================================================
def sync_config_to_trading_sheet():
    """SETTING 시트 변경사항을 TRADING 시트 상단(헤더 영역이나 최신 행)에 반영"""
    global spreadsheet, LIVE_CONFIG
    if spreadsheet is None:
        return
    
    try:
        trading_sheet = spreadsheet.worksheet("TRADING")
        #
        KST = timezone(timedelta(hours=9))
        now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")
        
        # 현재 최신 설정값으로 TRADING 시트에 반영 (예: A1~Q1 영역 업데이트)
        config_row = [
            now_str, 
            # LIVE_CONFIG.get("AI_MARKET_STATE", "RANGE"),
            # LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL"),
            # LIVE_CONFIG.get("CONFIDENCE_SCORE", 0.0),
            "",
            "",
            "",
           
            # LIVE_CONFIG.get("SUPPORT_PCT", 0), 
            # LIVE_CONFIG.get("RESISTANCE_PCT", 0),
            "",
            "",

            #
            # LIVE_CONFIG.get("IS_LOWEST_ZONE", 0),
            # LIVE_CONFIG.get("IS_HIGHEST_ZONE", 0),
            "",
            "",

            #
            "",
            "",
            #
            LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0), # 👈 HARD_STOP_PERCENT 바로 뒤에 저장
            #
            LIVE_CONFIG.get("TRAILING_START_PERCENT", 0.5),
            LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.1),
            LIVE_CONFIG.get("HARD_STOP_PERCENT", 0.5),
            #
            # LIVE_CONFIG.get("DECISION",""),
            # LIVE_CONFIG.get("SUMMARY", ""), 
            "",
            "",

            "",
        ]
        
        # TRADING 시트의 1행(헤더 바로 아래)에 SETTING 상태 기록
        trading_sheet.insert_row(config_row, 2)
        log_to_file("✅ [SETTING → TRADING] 설정값 동기화 완료")
        
    except Exception as e:
        log_to_file(f"ℹ️ [SETTING → TRADING 동기화 실패]: {e}")

# ==============================================================================
# 🔍 독립 'SETTING' 탭 설정 매개변수 로더
# load_config_from_google_sheet
# ==============================================================================
def load_config_from_google_sheet():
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
        # 🎯 [최우선순위 제어] 구글 시트 사용자 설정을 최우선 적용, 없을 때만 AI 값 백업 사용
        # =============================================================================

        # 💡 [🔥 0순위 추가] TARGET_PROFIT_PERCENT 로드 로직 누락 보완
        if sheet_dict.get("TARGET_PROFIT_PERCENT", "").strip() != "":
            LIVE_CONFIG['TARGET_PROFIT_PERCENT'] = float(sheet_dict["TARGET_PROFIT_PERCENT"].replace("%", "").strip())
        else:
            # 시트에 값이 없을 경우 기본값 1.0% 지정
            LIVE_CONFIG['TARGET_PROFIT_PERCENT'] = 1.0

        # 1. TRAILING_START_PERCENT
        if sheet_dict.get("TRAILING_START_PERCENT", "").strip() != "":
            LIVE_CONFIG['TRAILING_START_PERCENT'] = float(sheet_dict["TRAILING_START_PERCENT"])
        elif GEMINI_ENABLED and LIVE_CONFIG.get("AI_TRAILING_START_PERCENT") is not None:
            LIVE_CONFIG['TRAILING_START_PERCENT'] = LIVE_CONFIG['AI_TRAILING_START_PERCENT']

        # 2. TRAILING_STOP_PERCENT
        if sheet_dict.get("TRAILING_STOP_PERCENT", "").strip() != "":
            LIVE_CONFIG['TRAILING_STOP_PERCENT'] = float(sheet_dict["TRAILING_STOP_PERCENT"])
        elif GEMINI_ENABLED and LIVE_CONFIG.get("AI_TRAILING_STOP_PERCENT") is not None:
            LIVE_CONFIG['TRAILING_STOP_PERCENT'] = LIVE_CONFIG['AI_TRAILING_STOP_PERCENT']

        # 3. HARD_STOP_PERCENT (★ 요청하신 핵심 수정 사항)
        if sheet_dict.get("HARD_STOP_PERCENT", "").strip() != "":
            LIVE_CONFIG['HARD_STOP_PERCENT'] = float(sheet_dict["HARD_STOP_PERCENT"])
        elif GEMINI_ENABLED and LIVE_CONFIG.get("AI_HARD_STOP_PERCENT") is not None:
            LIVE_CONFIG['HARD_STOP_PERCENT'] = LIVE_CONFIG['AI_HARD_STOP_PERCENT']

        log_to_file("✅ [SETTING 탭] 사용자 최우선 설정값 로드 및 동기화 완료")
        sync_config_to_trading_sheet()
    except Exception as e: log_to_file(f"❌ [SETTING 탭 로드 실패]: {e}")

def fetch_minutes_only_from_kor(ticker):
    """
    한국투자증권 국내주식 당일 분봉 조회
    """
    tok = get_access_token()
    if not tok:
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

    now = datetime.now()

    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": ticker,
        "FID_INPUT_DATE_1": now.strftime("%Y%m%d"),
        "FID_INPUT_HOUR_1": now.strftime("%H%M%S"),   # ★ 현재 시각
        "FID_PW_DATA_INCU_YN": "Y",
        "FID_FAKE_TICK_INCU_YN": "N"
    }

    try:
        res = requests.get(
            url,
            headers=headers,
            params=params,
            timeout=10
        )
        res_json = res.json()
        if res_json.get("rt_cd") != "0":
            log_to_file(
                f"[분봉조회 실패] {ticker} : "
                f"{res_json.get('msg_cd')} / {res_json.get('msg1')}"
            )
            return pd.DataFrame()
        #
        if not res_json.get("output2"):
            log_to_file(f"[분봉조회] {ticker} : output2 없음")
            return pd.DataFrame()
        df = pd.DataFrame(res_json["output2"])
        # 숫자 컬럼 변환
        for col in ["stck_prpr", "cntg_vol"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
        # 오래된→최신 순
        df = df.iloc[::-1].reset_index(drop=True)
        # 마지막 데이터 확인
        # log_to_file(
        #     f"[{ticker}] 마지막 분봉\n"
        #     f"{df.tail(3).to_string()}"
        # )
        return df

    except Exception as e:
        log_to_file(f"[분봉조회 예외] {ticker} : {e}")
        log_to_file(traceback.format_exc())
        return pd.DataFrame()

# ==============================================================================
# sync_df_to_google_sheet
# ==============================================================================
def sync_df_to_google_sheet(df):
    global spreadsheet

    if spreadsheet is None:
        log_to_file("❌ spreadsheet is None")
        return

    if df is None or df.empty:
        log_to_file("❌ df empty")
        return

    try:
        # log_to_file(f"업로드 시작 rows={len(df)}")

        ws = spreadsheet.worksheet("TRADE_SHEET")

        # 최신 gspread 라이브러리 포맷 및 오류 방지를 위한 구조 변경
        data_to_upload = [df.columns.tolist()] + df.fillna("").values.tolist()
        ws.update(range_name="A1", values=data_to_upload)

        # log_to_file("✅ TRADE_SHEET 업데이트 완료")

    except Exception as e:
        log_to_file(f"❌ Google 오류 : {e}")
        log_to_file(traceback.format_exc())

# ==============================================================================
# 제미나이 지원 함수
# fetch_and_prepare_sheet_data_kor
# ==============================================================================
def fetch_and_prepare_sheet_data_kor():
    """
    [기능 분리 1] 구글 시트에서 데이터를 가져와 AI 프롬프트에 필요한 형태로 전처리합니다.
    구글 시트 접근 제한이 제미나이보다 널널하므로 필요 시 이 함수만 독립적으로 자주 호출할 수 있습니다.
    """
    global spreadsheet
    if spreadsheet is None: load_config_from_google_sheet()
    sheet_data = spreadsheet.worksheet("TRADE_SHEET").get_all_values()
    if len(sheet_data) <= 1: return None
    df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
    df['stck_prpr'] = pd.to_numeric(df['stck_prpr'])
    return df

def fetch_and_prepare_sheet_data_usa():
    """
    📊 신규 FINANCE 시트 데이터 파싱 함수 (세로 누적형)
    - Row 0: 종목 한글명
    - Row 1: 티커명
    - Row 2: 현재가
    - Row 3: 전일종가
    - 종목별 데이터를 행 단위의 DataFrame('종목명', '티커', '현재가', '전일종가')으로 재구조화하여 반환합니다.
    """
    global spreadsheet
    if spreadsheet is None: 
        load_config_from_google_sheet()
        
    try:
        # 1. FINANCE 시트의 전체 데이터 로드
        sheet_data = spreadsheet.worksheet("FINANCE").get_all_values() 
        
        # 4개 행(종목명, 티커, 현재가, 전일종가)이 필수
        if len(sheet_data) < 4: 
            log_to_file("ℹ️ [fetch_and_prepare_sheet_data_usa] 비교 분석을 위한 충분한 FINANCE 데이터 행이 부족합니다.")
            return None
            
        # 2. 행별 데이터 정의 (새로운 시트 구조 반영)
        headers_name = [col.strip() for col in sheet_data[0]]    # Row 0: 종목 한글명
        headers_ticker = [col.strip() for col in sheet_data[1]]  # Row 1: 티커명
        latest_row = sheet_data[2]                               # Row 2: 현재가 데이터
        previous_row = sheet_data[3]                             # Row 3: 전일종가 데이터
        
        # 3. 세로형 구조를 분석용 DataFrame 포맷으로 재구조화
        processed_records = []
        
        # 첫 번째 컬럼(구분, 날짜, 현재가 등 텍스트 라벨)은 제외하고 index 1부터 루프
        num_cols = min(len(headers_name), len(headers_ticker), len(latest_row), len(previous_row))
        
        for i in range(1, num_cols):
            item_name = headers_name[i]
            ticker = headers_ticker[i]
            
            # 티커나 종목명이 없는 열은 건너뜀
            if not ticker and not item_name:
                continue
                
            try:
                # 콤마, 공백, 화폐 기호(₩, $) 제거 후 실수로 변환
                current_val = re.sub(r'[₩\$,\s]', '', str(latest_row[i]))
                current_price = float(current_val) if current_val != '' else None
                
                prev_val = re.sub(r'[₩\$,\s]', '', str(previous_row[i]))
                prev_price = float(prev_val) if prev_val != '' else None
            except (ValueError, TypeError):
                # 숫자가 아니거나 형변환 실패 시 skip
                continue
                
            if current_price is not None:
                processed_records.append({
                    "종목명": item_name if item_name else ticker,
                    "티커": ticker if ticker else item_name,
                    "현재가": current_price,
                    "전일종가": prev_price
                })
        
        # 4. DataFrame 생성 및 검증
        final_df = pd.DataFrame(processed_records)
        
        if final_df.empty:
            log_to_file("⚠️ [fetch_and_prepare_sheet_data_usa] 파싱된 유효 데이터가 없습니다.")
            return None
            
        return final_df

    except Exception as e:
        log_to_file(f"❌ [fetch_and_prepare_sheet_data_usa 에러]: {e}")
        return None
    
# ==============================================================================
# 📥 상태 및 유틸리티 함수
# log_to_file
# ==============================================================================
def log_to_file(msg):
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {msg}\n")

    import threading
    print(f"[{threading.current_thread().name}] [{ts}] {msg}")

#==============================================================================
# 📥 상태 및 유틸리티 함수
# send_telegram_message
# ==============================================================================
def send_telegram_message(msg):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/sendMessage"
    try: requests.post(url, json={"chat_id": CONFIG['CHAT_ID'], "text": msg,"parse_mode": "HTML"}, timeout=5)
    except: pass

# ==============================================================================
# 🧠 제미나이 마켓 분석 전략 엔진
# request_gemini_market_analysis
# ==============================================================================

def request_gemini_market_analysis(df_lev, df_usa): 
    # import datetime
    import json
    import re
    from google.genai import types
    from datetime import datetime, timezone, timedelta

    today_str = datetime.now().strftime("%Y%m%d")

    # 🎯 [핵심] 당일 날짜 기준으로 1회라도 호출되었는지 체크 및 플래그 세트
    if LIVE_CONFIG.get("LAST_CALL_DATE") != today_str:
        LIVE_CONFIG["LAST_CALL_DATE"] = today_str
        LIVE_CONFIG["IS_ANALYSIS_DONE"] = True  # 오늘 기준 1회 이상 호출 완료 플래그!
        log_to_file(f"📅 [{today_str}] 당일 최초 Gemini AI 호출이 기록되었습니다. (IS_ANALYSIS_DONE = True)")

    # 1. 각각의 데이터프레임을 텍스트로 변환
    kor_data_to_text = df_lev.tail(200).to_string(index=False)
    usa_data_to_text = df_usa.tail(4).to_string(index=False)

    prompt = (
        "당신은 대한민국 대표 ETF(KODEX 200 / KODEX 인버스 등) 자동매매 시스템을 위한 최상위 퀀트 전략 생성 AI입니다.\n"
        "장세가 횡보 박스권(RANGE)인지, 추세장인지를 정밀하게 판단하여 리스크를 극도로 통제하고, "
        "AI_TREND_DIRECTION을 'BULLISH', 'BEARISH', 'NEUTRAL' 중 하나로 정확히 판별해야 합니다.\n\n"

        "[제공되는 입력 데이터 설명]\n"
        "1. TRADE_SHEET: 최근 5분봉(window=12) 시계열 데이터 및 계좌 현황입니다. 가격 등락, 이평선 돌파 여부, 거래량 급증/급감 패턴, 현재가 위치를 시각적 차트 및 손익 관점으로 해석하십시오.\n"
        "2. FINANCE_SHEET: 전일 마감된 미국 뉴욕 증시 주요 지표(SPY, QQQ, VIXY, TLT, USO, USDKRW, NVDA, SOXX, SMH, MU, DRAM, SAMSUNG, EWY, KOSPI 등)로, 글로벌 수급의 선행 모멘텀 방향성을 판별합니다.\n\n"

        "=================================================\n"
        "[분석 대상 데이터 1: TRADE_SHEET (국내 5분봉 및 계좌)]\n"
        f"{kor_data_to_text}\n"
        "[분석 대상 데이터 2: FINANCE_SHEET (전일 미국 증시 및 글로벌 지표)]\n"
        f"{usa_data_to_text}\n"
        "=================================================\n\n"

        "# ------------------------------------------------------------------\n"
        "# ★ [핵심 필터 1] 미국 시장 4대 섹터 및 MEMORY_CYCLE 선행 분석 규칙\n"
        "# ------------------------------------------------------------------\n"
        "AI는 미국 시장을 하나의 통으로 해석하지 않고, 아래 4개 섹터를 각각 독립적으로 우선 평가합니다.\n\n"

        "① 거시경제 (MACRO): SPY, QQQ, VIXY, TLT, USO, USDKRW를 통해 위험자산 선호도 [Risk On | Neutral | Risk Off] 판단\n"
        "② AI 반도체 섹터 (AI CHIP): NVDA, SOXX, SMH를 통해 AI GPU/빅테크 심리 [Strong Bullish | Bullish | Neutral | Bearish] 판단\n\n"

        "③ 메모리 반도체 섹터 (MEMORY CHIP) ★★★★★ [핵심 가이드라인]:\n"
        "   - [1단계: 메모리 사이클 정의] 단기 등락에 휩쓸리지 않도록 먼저 MEMORY_CYCLE을 엄격히 정의합니다.\n"
        "     * RECOVERY (회복기) / EXPANSION (확장기) / PEAK (정점) / CONTRACTION (수축기) / UNKNOWN 중 엄격히 택 1\n"
        "     * 예시: MU +4%, DRAM +8%, 삼성전자 +3% 등 동반 강세 시 -> EXPANSION\n"
        "     * 예시: MU -5%, DRAM -7%, 삼성전자 -4% 등 동반 약세 시 -> CONTRACTION\n\n"

        "   - [2단계: 메모리 업황 절대 우선 법칙] ★★★★★\n"
        "     * SOXX의 방향만으로 한국 반도체 ETF의 방향을 결정하지 않습니다.\n"
        "     * MU, DRAM, SAMSUNG이 동일 방향이라면, 메모리 업황을 SOXX보다 우선적으로 고려합니다.\n"
        "     * SMH 는 반도체 ETF 로써, 삼성전자,MU 같은 메모리 반도체 업계를 대표 하지 않습니다.\n"
        "     * 특히 KODEX 200 같은 한국 KOSPI 중심 ETF를 판단할 때는 전세계 메모리 업황의 방향성을 가장 중요한 선행지표 중 하나로 사용합니다.\n\n"

        "④ 한국 영향도 (KOREA IMPACT): EWY, USDKRW, KOSPI를 이용해 미국장의 한국 전이 파급력 판단\n\n"

        "[최종 판단 계층적 우선순위 (Priority Hierarchy)]\n"
        " 분석 결과를 종합할 때 반드시 아래 순서로 가중치를 부여하십시오:\n"
        " 1순위: 거시경제(MACRO) -> 2순위: 메모리 반도체(MEMORY CHIP & CYCLE) -> 3순위: AI 반도체(AI CHIP) -> 4순위: 한국 영향도\n\n"

        "# ------------------------------------------------------------------\n"
        "# 🔥 [핵심 필터 2] 현재가 극단 구간 판단 및 스위칭 반영 규칙\n"
        "# ------------------------------------------------------------------\n"
        "- 5분봉은 변동성이 높고 신호 노이즈가 잦으므로, 거래량과 이동평균선의 정배열/역배열을 면밀히 살피어 노이즈를 필터링하십시오.\n"
        "- 가격 변화 폭이 좁고 확실한 지지/저항선 내 움직임이라면 AI_MARKET_STATE를 반드시 'RANGE'로 설정하십시오.\n"
        "- TRADE_SHEET의 최근 가격 흐름을 기반으로 당일 시가(Open) 대비 지지선 비율(SUPPORT_PCT)과 저항선 비율(RESISTANCE_PCT)을 소수점 둘째 자리까지 산출하십시오.\n"
        "- 1) 최고점/과열 구간: 현재가가 당일/최근 최고점 근처(저항선 도달)까지 크게 상승하여 추가 상승 여력이 적거나 꺾이는 신호가 보인다면, IS_HIGHEST_ZONE을 true로 설정하고 'BEARISH' 또는 'NEUTRAL' 전환을 적극 검토하십시오.\n"
        "- 2) 최저점/과매도 구간: 현재가가 당일/최근 최저점 근처(지지선 도달)까지 크게 떨어져 바닥권에 도달했고 반등 가능성이 보인다면, IS_LOWEST_ZONE을 true로 설정하고 'BULLISH' 전환을 적극 검토하십시오.\n"
        "- 3) 미국 증시 선행 필터: 미국 거시/메모리 지표가 악화되었거나 환율이 급등한 경우, 국내 5분봉의 일시적 상승은 기술적 반등(노이즈)일 확률이 높으므로 'BULLISH' 제시 시 명확한 거래량 폭발 근거가 있을 때만 신중히 판단하십시오.\n\n"

        "# ------------------------------------------------------------------\n"
        "# 🚨 [핵심 필터 3] 판단 언행일치 및 상/하방 극단 구간 추격 매매 금지 규칙 (양방향 강화)\n"
        "# ------------------------------------------------------------------\n"
        "- AI_SUMMARY(요약)의 문맥적 뉘앙스와 AI_TREND_DIRECTION(최종 시그널)은 100% 완벽히 일치해야 합니다.\n"
        "- [하방 모순 금지]: 요약문에 '단기 바닥', '반등 시도', '지지선 형성' 등의 표현이 있다면 절대로 'BEARISH'를 출력을 내지 마십시오. (NEUTRAL로 지정)\n"
        "- [상방 모순 금지]: 요약문에 '고점 도달', '저항선 부근', '상승 둔화', '밀리는 흐름' 등의 표현이 있다면 절대로 'BULLISH' 출력을 내지 마십시오. (NEUTRAL로 지정)\n"
        "- 방향성이 모호하거나 극단 구간에서 반대 신호가 관찰될 때는 추격 매매를 차단하기 위해 AI_TREND_DIRECTION을 반드시 'NEUTRAL'(관망)로 제시하십시오.\n\n"

        "=================================================\n"
        "[출력 항목 정의 및 제약 범위]\n"
        "1. AI_MARKET_STATE: STRONG_TREND_UP, TREND_UP, RANGE, BREAKOUT, REVERSAL, TREND_DOWN, STRONG_TREND_DOWN, HIGH_VOLATILITY, LOW_VOLATILITY 중 엄격히 택 1\n"
        "2. AI_TREND_DIRECTION: 'BULLISH', 'BEARISH', 'NEUTRAL' 중 엄격히 택 1\n"
        "3. CONFIDENCE_SCORE: AI_TREND_DIRECTION 판단에 대한 확신을 0 ~ 100 사이의 정수(퍼센트)로 기재\n"
        "4. MEMORY_CYCLE: RECOVERY, EXPANSION, PEAK, CONTRACTION, UNKNOWN 중 엄격히 택 1 (메모리 구조적 사이클 판단)\n"
        "5. SUPPORT_PCT: 당일 시가 대비 1차 지지선 비율 (소수점 둘째 자리 실수, 예: -1.25)\n"
        "6. RESISTANCE_PCT: 당일 시가 대비 1차 저항선 비율 (소수점 둘째 자리 실수, 예: 1.80)\n"
        "7. IS_LOWEST_ZONE: 현재 주가가 당일/최근 최저점 부근(바닥권/지지선)에 도달했는지 여부 (true 또는 false)\n"
        "8. IS_HIGHEST_ZONE: 현재 주가가 당일/최근 최고점 부근(과열/저항선)에 도달했는지 여부 (true 또는 false)\n"
        "9. AI_SUMMARY: 메모리 사이클 상태, SOXX 대비 메모리 업황 판단, 지지/저항선 위치(%)를 포함한 친근한 한국어 경어체 2~3문장 요약\n\n"

        "=================================================\n"
        "[출력 규칙] - 반드시 준수\n"
        "- 반드시 마크다운 코드 블록(```json ... ```)을 사용하여 아래 JSON 구조만 출력하십시오.\n"
        "- JSON의 Key와 Value는 완벽히 유효해야 하며, 자연어 설명이나 주석(// 등)을 절대 포함하지 마십시오.\n\n"

        "```json\n"
        "{\n"
        '  "AI_MARKET_STATE": "RANGE",\n'
        '  "AI_TREND_DIRECTION": "NEUTRAL",\n'
        '  "CONFIDENCE_SCORE": 80,\n'
        '  "MEMORY_CYCLE": "EXPANSION",\n'
        '  "SUPPORT_PCT": -1.20,\n'
        '  "RESISTANCE_PCT": 1.50,\n'
        '  "IS_LOWEST_ZONE": false,\n'
        '  "IS_HIGHEST_ZONE": false,\n'
        '  "AI_SUMMARY": "MU와 DRAM 지수 동반 상승으로 메모리 사이클은 EXPANSION 구간입니다. SOXX 약세에도 불구하고 KODEX 반도체 레버리지 등 한국 메모리 중심 ETF는 메모리 업황을 최우선 반영하여 상방 우위 관망을 추천합니다."\n'
        "}\n"
        "```"
    )

    max_retries = 3
    retry_delay = 60  # 429 에러 시 60초 대기 (로그에서 53.9초 대기 요청함)

    try:
        response = ai_client.models.generate_content(
            model='gemini-3.5-flash',
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json"
            )
        )

        # -------------------------------------------------------------
        # 🚨 [안전한 텍스트 추출 로직] AttributeError 완벽 방어
        # -------------------------------------------------------------
        raw_text = None
        
        if response and hasattr(response, "candidates") and response.candidates:
            candidate = response.candidates[0]
            
            # finish_reason이 SAFETY, RECITATION 등으로 중단되었는지 우선 확인
            finish_reason = getattr(candidate, "finish_reason", None)
            
            if getattr(candidate, "content", None) and getattr(candidate.content, "parts", None):
                part_texts = []
                for p in candidate.content.parts:
                    p_text = getattr(p, "text", None)
                    if p_text:
                        part_texts.append(p_text)
                if part_texts:
                    raw_text = "".join(part_texts)

        # ❌ (삭제 권장) response.text 직접 호출 구간
        # response.text 프로퍼티 내부에서 AttributeError('NoneType' object has no attribute 'text')가 발생하여
        # getattr()의 default 처리나 inner try-except를 우회해버립니다.
        
        # raw_text 추출 실패 시 명확한 사유를 포함하여 예외 발생
        if not raw_text:
            finish_reason = "UNKNOWN"
            if response and hasattr(response, "candidates") and response.candidates:
                finish_reason = getattr(response.candidates[0], "finish_reason", "UNKNOWN")
            raise ValueError(f"Gemini 응답 생성 중단/실패 (사유: {finish_reason})")
        
        # -------------------------------------------------------------
        # 🧹 마크다운 펜스 제거 및 JSON 파싱
        # -------------------------------------------------------------
        clean_json_str = re.sub(r"```json\s*|\s*```", "", raw_text.strip()).strip()
        result_dict = json.loads(clean_json_str)

        # -------------------------------------------------------------
        # 🛡️ 데이터 정제 및 규격화 로직 (AI 추천값 원본 유지)
        # -------------------------------------------------------------
        
        # 1. CONFIDENCE_SCORE 보정 (0.8 -> 80.0)
        raw_score = float(result_dict.get("CONFIDENCE_SCORE", 0))
        if 0 < raw_score <= 1.0:
            result_dict["CONFIDENCE_SCORE"] = round(raw_score * 100, 1)
        else:
            result_dict["CONFIDENCE_SCORE"] = raw_score

        # 2. SUPPORT_PCT / RESISTANCE_PCT (AI 판단값 그대로 적용)
        supp = float(result_dict.get("SUPPORT_PCT", -1.0))
        resi = float(result_dict.get("RESISTANCE_PCT", 1.0))

        if supp > 0: supp = -supp
        if resi < 0: resi = abs(resi)

        result_dict["SUPPORT_PCT"] = round(supp, 2)
        result_dict["RESISTANCE_PCT"] = round(resi, 2)

        # 3. MEMORY_CYCLE 정제 및 기본값 부여
        memory_cycle = str(result_dict.get("MEMORY_CYCLE", "UNKNOWN")).strip().upper()
        if memory_cycle not in ["RECOVERY", "EXPANSION", "PEAK", "CONTRACTION"]:
            memory_cycle = "UNKNOWN"
        result_dict["MEMORY_CYCLE"] = memory_cycle

        # -------------------------------------------------------------
        # 🛠️ [양방향 교정 로직] 요약문 텍스트 분석을 통한 헛발질 시그널 교정
        # -------------------------------------------------------------
        ai_signal = str(result_dict.get("AI_TREND_DIRECTION", "NEUTRAL")).upper()
        summary_text = str(result_dict.get("AI_SUMMARY", ""))

        # 1) 하방/바닥 모순 감지 키워드 (BEARISH일 때 나오면 안 되는 명확한 반등 신호)
        rebound_keywords = ["반등", "바닥", "저점", "지지선", "지지", "최저점"]
        has_rebound_mention = any(kw in summary_text for kw in rebound_keywords)

        # 2) 상방/고점 모순 감지 키워드 (BULLISH일 때 나오면 안 되는 명확한 과열/상투 신호)
        peak_keywords = ["고점", "저항선", "저항", "꺾임", "밀리는", "상승 둔화", "과열", "최고점"]
        has_peak_mention = any(kw in summary_text for kw in peak_keywords)

        # [교정 Case 1] 시그널은 BEARISH인데 요약문은 반등/바닥을 말할 때 -> NEUTRAL 교정 (추격 인버스 차단)
        if ai_signal == "BEARISH" and has_rebound_mention:
            log_to_file("⚠️ [양방향 교정] AI 요약문('반등/바닥' 언급)과 시그널(BEARISH) 불일치 감지!")
            log_to_file(f"📝 AI 요약 내용: '{summary_text}'")
            result_dict["AI_TREND_DIRECTION"] = "NEUTRAL"
            result_dict["CONFIDENCE_SCORE"] = 50.0  # 확신도 중립 조정
            log_to_file("🔄 AI_TREND_DIRECTION 교정 완료: BEARISH ➡️ NEUTRAL (추격 인버스 차단)")
            log_to_sheet_col(COL16,"🔄 AI_TREND_DIRECTION 교정 완료: BEARISH ➡️ NEUTRAL (추격 인버스 차단)")
        # [교정 Case 2] 시그널은 BULLISH인데 요약문은 고점/밀림을 말할 때 -> NEUTRAL 교정 (고점 추격 매수 차단)
        elif ai_signal == "BULLISH" and has_peak_mention:
            log_to_file("⚠️ [양방향 교정] AI 요약문('고점/저항/밀림' 언급)과 시그널(BULLISH) 불일치 감지!")
            log_to_file(f"📝 AI 요약 내용: '{summary_text}'")
            result_dict["AI_TREND_DIRECTION"] = "NEUTRAL"
            result_dict["CONFIDENCE_SCORE"] = 50.0  # 확신도 중립 조정
            log_to_file("🔄 AI_TREND_DIRECTION 교정 완료: BULLISH ➡️ NEUTRAL (고점 추격 매수 차단)")
            log_to_sheet_col(COL16,"🔄 AI_TREND_DIRECTION 교정 완료: BULLISH ➡️ NEUTRAL (고점 추격 매수 차단)")

        # 💡 AI_TREND_DIRECTION이 이미 NEUTRAL인 경우에는 AI 판단 그대로 유지!
        # -------------------------------------------------------------
        # LIVE_CONFIG 동기화
        # -------------------------------------------------------------
        LIVE_CONFIG.update(result_dict)
        
        log_to_file(
            f"✅ [AI 동기화 완료] 방향성: {result_dict['AI_TREND_DIRECTION']} | "
            f"메모리사이클: {result_dict['MEMORY_CYCLE']} | "
            f"지지선: {result_dict['SUPPORT_PCT']}%, 저항선: {result_dict['RESISTANCE_PCT']}%, "
            f"확신도: {result_dict['CONFIDENCE_SCORE']}%"
        )

        # [Thread-4] AI 동기화 완료 신호 전송
        ai_analysis_event.set()

        return response

    except Exception as e:
        error_str = str(e)
        if "429" in error_str or "RESOURCE_EXHAUSTED" in error_str:
            log_to_file(f"⚠️ [API 할당량 초과 (429)]: {retry_delay}초 후 재시도합니다... ({attempt + 1}/{max_retries})")
            time.sleep(retry_delay)
        else:
            log_to_file(f"❌ [API 호출 실패]: {e}")
            # break

def daily_data_sync_and_ai_job():
    global BASELINE_CONFIG, spreadsheet, LIVE_CONFIG
    try:
        # TRADE_SHEET sheet
        df_lev_sheet = fetch_and_prepare_sheet_data_kor()
        if df_lev_sheet is None or df_lev_sheet.empty: 
            log_to_file("ℹ️ [AI 스케줄러] 구글 시트(TRADE_SHEET)에 KOR 데이터가 없어 작업을 중단합니다.")
            return

        df_usa_sheet = fetch_and_prepare_sheet_data_usa()
        if df_usa_sheet is None or df_usa_sheet.empty: 
            log_to_file("ℹ️ [AI 스케줄러] 구글 시트(FINANCE)에 USA 데이터가 없어 작업을 중단합니다.")
            return

        log_to_file("🧠 제미나이 AI 모델에 시황 분석 요청 중...")
        # 제미나이 분석 요청
        response = request_gemini_market_analysis(df_lev_sheet, df_usa_sheet)

        # ----------------------------------------------------
        # 🛡️ [안전 가드 구조 적용] 데이터 정형화 및 유효성 검증 단계
        # ----------------------------------------------------
        ai_text = response.text.strip()
        cleaned_json = re.sub(r"```json|```", "", ai_text).strip()
        parsed_ai = json.loads(cleaned_json)
        
        # 제미나이 응답 결과에서 필수 데이터가 누락되었거나 비어있는지 1차 검증
        required_keys = ["AI_MARKET_STATE", "AI_TREND_DIRECTION"]
        if not all(k in parsed_ai for k in required_keys) or not parsed_ai.get("AI_MARKET_STATE"):
            log_to_file("❌ [AI 스케줄러] 제미나이 반환 JSON 데이터가 불완전합니다. 이전 값을 유지합니다.")
            return

        # -----------------------------------------------------------------------------
        # 🟢 1. MEMORY_CYCLE 정제 및 검증 (새로 추가)
        # -----------------------------------------------------------------------------
        mem_cycle = str(parsed_ai.get("MEMORY_CYCLE", "UNKNOWN")).strip().upper()
        if mem_cycle not in ["RECOVERY", "EXPANSION", "PEAK", "CONTRACTION"]:
            mem_cycle = "UNKNOWN"
        LIVE_CONFIG["MEMORY_CYCLE"] = mem_cycle

        # -----------------------------------------------------------------------------
        # 🟢 2. CONFIDENCE_SCORE 100점 만점(0~100) 및 실수형 규격화
        # -----------------------------------------------------------------------------
        try:
            conf_raw = str(parsed_ai.get("CONFIDENCE_SCORE", 0)).replace("%", "").strip()
            conf_val = float(conf_raw)
            # 0.0~1.0 사이 소수로 반환된 경우(예: 0.8) 100을 곱해 80.0으로 보정
            if 0 < conf_val <= 1.0:
                LIVE_CONFIG["CONFIDENCE_SCORE"] = round(conf_val * 100, 1)
            else:
                LIVE_CONFIG["CONFIDENCE_SCORE"] = conf_val
        except (ValueError, TypeError):
            LIVE_CONFIG["CONFIDENCE_SCORE"] = 0.0

        # -----------------------------------------------------------------------------
        # 🟢 3. SUPPORT_PCT / RESISTANCE_PCT 최소 안전 폭(Buffer) 보정 로직 (±0.8% 이상)
        # -----------------------------------------------------------------------------
        MIN_BUFFER_PCT = 0.8  # 최소 인정할 수치 폭 (0.5% ~ 1.0%)

        try:
            supp = float(parsed_ai.get("SUPPORT_PCT", -1.0))
        except (ValueError, TypeError):
            supp = -1.0

        try:
            resi = float(parsed_ai.get("RESISTANCE_PCT", 1.0))
        except (ValueError, TypeError):
            resi = 1.0

        # 지지선 보정 (음수이면서 절댓값이 MIN_BUFFER_PCT보다 작거나, 양수로 넘어온 경우)
        if supp > -MIN_BUFFER_PCT:
            old_supp = supp
            supp = -MIN_BUFFER_PCT
            log_to_file(f"⚠️ [AI 보정] 지지선 폭이 너무 좁음 ({old_supp}%) -> 최소 안전 폭 적용 ({supp}%)")

        # 저항선 보정 (양수이면서 MIN_BUFFER_PCT보다 작은 경우)
        if resi < MIN_BUFFER_PCT:
            old_resi = resi
            resi = MIN_BUFFER_PCT
            log_to_file(f"⚠️ [AI 보정] 저항선 폭이 너무 좁음 ({old_resi}%) -> 최소 안전 폭 적용 ({resi}%)")

        # 최종 보정값 할당 및 베이스라인 백업
        ai_support_th = round(supp, 2)
        ai_resitance_th = round(resi, 2)

        BASELINE_CONFIG["SUPPORT_PCT"] = ai_support_th 
        BASELINE_CONFIG["RESISTANCE_PCT"] = ai_resitance_th

        LIVE_CONFIG["SUPPORT_PCT"] = BASELINE_CONFIG["SUPPORT_PCT"]
        LIVE_CONFIG["RESISTANCE_PCT"] = BASELINE_CONFIG["RESISTANCE_PCT"]

        # -----------------------------------------------------------------------------
        # 4. 기타 기본 AI 판단 결과 할당
        # -----------------------------------------------------------------------------
        LIVE_CONFIG["AI_MARKET_STATE"] = parsed_ai.get("AI_MARKET_STATE")
        LIVE_CONFIG["AI_TREND_DIRECTION"] = parsed_ai.get("AI_TREND_DIRECTION")
        LIVE_CONFIG["IS_LOWEST_ZONE"] = bool(parsed_ai.get("IS_LOWEST_ZONE", False))
        LIVE_CONFIG["IS_HIGHEST_ZONE"] = bool(parsed_ai.get("IS_HIGHEST_ZONE", False))
        LIVE_CONFIG["AI_SUMMARY"] = parsed_ai.get("AI_SUMMARY", "")

        log_to_file(
            f"✅ [AI 동기화 완료] 메모리사이클: {LIVE_CONFIG['MEMORY_CYCLE']} | "
            f"지지선: {LIVE_CONFIG['SUPPORT_PCT']}%, 저항선: {LIVE_CONFIG['RESISTANCE_PCT']}%, "
            f"확신도: {LIVE_CONFIG['CONFIDENCE_SCORE']}%"
        )

        # =============================================================================
        # 🎯 사용자 설정 유무 확인 후 LIVE_CONFIG 반영 (사용자 설정 최우선)
        # =============================================================================
        worksheet = spreadsheet.worksheet("SETTING")
        all_values = worksheet.get_all_values()
        sheet_dict = {}
        if len(all_values) >= 2:
            headers = [str(h).strip() for h in all_values[0]]
            values = [str(v).strip() for v in all_values[1]]
            sheet_dict = dict(zip(headers, values))

        # 1. TRAILING_START_PERCENT
        if sheet_dict.get("TRAILING_START_PERCENT", "").strip() != "":
            LIVE_CONFIG['TRAILING_START_PERCENT'] = float(sheet_dict["TRAILING_START_PERCENT"])
            log_to_file(f"👤 [AI 동기화] Trailing Start -> 사용자 설정 유지: {LIVE_CONFIG['TRAILING_START_PERCENT']}%")
        else:
            LIVE_CONFIG["TRAILING_START_PERCENT"] = BASELINE_CONFIG.get("AI_TRAILING_START_PERCENT", 1.0)
            log_to_file(f"🧠 [AI 동기화] Trailing Start -> 제미나이 추천값 적용: {LIVE_CONFIG['TRAILING_START_PERCENT']}%")

        # 2. TRAILING_STOP_PERCENT
        if sheet_dict.get("TRAILING_STOP_PERCENT", "").strip() != "":
            LIVE_CONFIG['TRAILING_STOP_PERCENT'] = float(sheet_dict["TRAILING_STOP_PERCENT"])
            log_to_file(f"👤 [AI 동기화] Trailing Stop -> 사용자 설정 유지: {LIVE_CONFIG['TRAILING_STOP_PERCENT']}%")
        else:
            LIVE_CONFIG["TRAILING_STOP_PERCENT"] = BASELINE_CONFIG.get("AI_TRAILING_STOP_PERCENT", 1.0)
            log_to_file(f"🧠 [AI 동기화] Trailing Stop -> 제미나이 추천값 적용: {LIVE_CONFIG['TRAILING_STOP_PERCENT']}%")

        # 3. HARD_STOP_PERCENT
        if sheet_dict.get("HARD_STOP_PERCENT", "").strip() != "":
            LIVE_CONFIG['HARD_STOP_PERCENT'] = float(sheet_dict["HARD_STOP_PERCENT"])
            log_to_file(f"👤 [AI 동기화] Hard Stop -> 사용자 설정 유지: {LIVE_CONFIG['HARD_STOP_PERCENT']}%")
        else:
            LIVE_CONFIG["HARD_STOP_PERCENT"] = BASELINE_CONFIG.get("AI_HARD_STOP_PERCENT", 1.0)
            log_to_file(f"🧠 [AI 동기화] Hard Stop -> 제미나이 추천값 적용: {LIVE_CONFIG['HARD_STOP_PERCENT']}%")

        # -----------------------------------------------------------------------------
        # 📊 구글 시트 TRADING 탭 기록
        # -----------------------------------------------------------------------------
        if spreadsheet is not None:
            try:
                trading_sheet = spreadsheet.worksheet("TRADING")
                
                KST = timezone(timedelta(hours=9))
                now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")
        
                # 현재 최신 설정값으로 TRADING 시트에 반영 (MEMORY_CYCLE도 표기 가능)
                row_data = [
                    now_str, 
                    LIVE_CONFIG["AI_MARKET_STATE"], 
                    LIVE_CONFIG["AI_TREND_DIRECTION"], 
                    LIVE_CONFIG["CONFIDENCE_SCORE"],
                    LIVE_CONFIG["SUPPORT_PCT"], 
                    LIVE_CONFIG["RESISTANCE_PCT"],
                    # MEMORY_CYCLE과 최저점/최고점 여부를 비고 칸에 표기
                    LIVE_CONFIG['IS_LOWEST_ZONE'],
                    LIVE_CONFIG['IS_HIGHEST_ZONE'],
                    #
                    LIVE_CONFIG['MEMORY_CYCLE'],
                    "",
                    #
                    LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0), 

                    LIVE_CONFIG["TRAILING_START_PERCENT"], 
                    LIVE_CONFIG["TRAILING_STOP_PERCENT"],                    
                    LIVE_CONFIG["HARD_STOP_PERCENT"],

                    "GEMINI ANALYSIS", 
                    LIVE_CONFIG["AI_SUMMARY"]
                ]
                trading_sheet.insert_row(row_data, 2)
            except Exception as e:
                log_to_file(f"⚠️ [구글 시트 기록 실패]: {e}")

        # -----------------------------------------------------------------------------
        # 📲 텔레그램 메시지 발송
        # -----------------------------------------------------------------------------
        # 최저점 / 최고점 상태 텍스트 생성
        zone_info = ""
        if LIVE_CONFIG["IS_LOWEST_ZONE"]:
            zone_info = "\n📉 <b>[바닥권 감지]</b> 현재 주가가 일중/최근 최저점 부근(과매도)입니다."
        elif LIVE_CONFIG["IS_HIGHEST_ZONE"]:
            zone_info = "\n📈 <b>[과열권 감지]</b> 현재 주가가 일중/최근 최고점 부근(과열)입니다."

        # 퍼센티지 및 확신도 값 안전하게 추출 (None 대비)
        conf_score = float(LIVE_CONFIG.get("CONFIDENCE_SCORE", 0))
        supp_pct = float(LIVE_CONFIG.get("SUPPORT_PCT", 0.0))
        resi_pct = float(LIVE_CONFIG.get("RESISTANCE_PCT", 0.0))

        send_telegram_message(
            f"🧠 <b>AI 시장 분석 동기화 완료 (사용자 설정 우선)</b>\n\n"
            f"📊 상태 : {LIVE_CONFIG.get('AI_MARKET_STATE', 'N/A')}\n"
            f"🎯 방향 : {str(LIVE_CONFIG.get('AI_TREND_DIRECTION', 'NEUTRAL')).upper()}\n"
            f"🔥 확신도 : {conf_score:.0f}%\n"
            f"🛡️ 지지선 : 시가 대비 {supp_pct:+.2f}%\n"
            f"🛑 저항선 : 시가 대비 {resi_pct:+.2f}%\n"
            f"{zone_info}\n"
            f"🌟 SUMMARY : {LIVE_CONFIG.get('AI_SUMMARY', '')}" 
        )

    except Exception as e: 
        err_msg = str(e)
        truncated_msg = f"{err_msg[:100]}..." if len(err_msg) > 100 else err_msg
        log_to_file(f"❌ [AI 동기화 작업 에러] JSON 파싱 혹은 데이터 포맷 불일치로 기존 설정을 보존합니다. 에러내용: {e}")
        log_to_sheet_col(COL15, f"❌ [AI 동기화 작업 실패]: '{truncated_msg}'")

# ==============================================================================
# ⏱️ [신규 수정] 제미나이 장중 최소 1시간 주기 정기 자동 분석 타이머
# Thread 3
# ==============================================================================
def gemini_thread():
    log_to_file("⏱️ [AI 타이머] 가동 시작 (09:01 ~ 15:10, 10분 간격 정기 분석 모드)\n")
    
    if not GEMINI_ENABLED:
        return

    # 마지막으로 AI 분석을 실행한 분(minute)을 기록하여 중복 실행 방지
    last_executed_time_str = None

    while True:
        try:
            if not IS_ENGINE_RUNNING:
                time.sleep(10)
                continue

            now = datetime.now()
            
            # 주말(토=5, 일=6)이면 대기
            if now.weekday() >= 5:
                time.sleep(60)
                continue

            current_time_str = now.strftime("%H%M")

            # 🎯 실행 조건: 09:01 ~ 15:11 사이 + 분 단위가 10분 간격(00분, 10분, 20분...) + 해당 분에 아직 실행 안 함
            if "0901" <= current_time_str <= "1511":
                minute = now.minute
                
                # 10분 간격 체크 (% 10 == 0) 및 동일 시간 중복 실행 방지
                if minute % 10 == 1 and current_time_str != last_executed_time_str:
                    last_executed_time_str = current_time_str
                    
                    trigger_reason = f"정기 10분 주기 분석 ({now.strftime('%H:%M')})"
                    log_to_file(f"⏰ [AI 분석 트리거] {trigger_reason}")
                    send_telegram_message(f"⏰ <b>[AI 시황 분석]</b> {trigger_reason}을 시작합니다.")
                    log_to_sheet_col(COL16, f"⏰ [AI 분석] {trigger_reason}")
                    
                    # Gemini 분석 작업 실행
                    daily_data_sync_and_ai_job()
                    #

        except Exception as e:
            log_to_file(f"❌ [gemini_thread 예외 발생]: {e}")
            
        # 10초 단위로 짧게 루프를 돌며 시각 체크
        time.sleep(10)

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
                    total_eval, cash, holdings  = fetch_account_balance()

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
                        f"📊 <b>WaveEngine 시스템 상태 ({VERSION})</b>\n"
                        f"----------------------------------------------------\n"
                        f"⚙️ 엔진 모드: 🟢 가동 중(RUNNING)\n"
                        # f"🚫 재진입 가드: {'🔒 잠금' if MANUAL_CLEAR_LOCK else '🔓 해제 (진입 가능)'}\n"
                        f"💰 예수금: {cash:,}원\n"
                        f"📈 총평가 자산: {total_eval:,}원\n"
                        f"📦 보유 포지션:\n{pos_txt}"
                        f"\n"
                        f"🧠 <b>[일간 거시] AI 시황 분석</b>\n"
                        f" 🌐 AI 상태: {LIVE_CONFIG['AI_MARKET_STATE']}\n"
                        f" 📈 AI 방향: {LIVE_CONFIG['AI_TREND_DIRECTION']}\n"
                        f" 📝 <b>AI 시황:</b>\n {LIVE_CONFIG.get('AI_SUMMARY', '분석 대기 중...')}\n"
                        f"\n"
                        # f"📐 <b>[분봉 미시] OLS 엔진</b>\n"
                        # f" 📉 실시간 상태: {LIVE_CONFIG.get('MARKET_STATE', 'RANGE')}\n"
                        # f" ⚡ 실시간 신호: {LIVE_CONFIG.get('TREND_DIRECTION', 'NEUTRAL')}\n"
                        f"\n"
                        f" 📝 <b>엔진 수식 요약:</b>\n {LIVE_CONFIG.get('SUMMARY', '분석 대기 중...')}\n"   # ← 안전하게 수정
                    )
                    send_telegram_message(status_msg)

                elif text == "/start":
                    IS_ENGINE_RUNNING = True
                    log_to_file("ℹ️ [명령어 수신] 사용자에 의해 시스템 가동 개시")
                    send_telegram_message("🚀 <b>WaveEngine 가동을 시작합니다.</b> (데이터 연산 및 주문 엔진 On)")

                elif text == "/stop":
                    IS_ENGINE_RUNNING = False
                    log_to_file("ℹ️ [명령어 수신] 사용자에 의해 시스템 전체 강제 동결")
                    send_telegram_message("🔴<b>WaveEngine 가동을 동결했습니다.</b> (데이터 수집 및 주문 전면 차단)")

                elif text == "/sync":
                    sync_config_to_trading_sheet()   # ← 추가
                    send_telegram_message("🧠 <b>AI 시장 분석 동기화 중(수동)...</b>")
                    threading.Thread(target=daily_data_sync_and_ai_job, daemon=True).start()
                    
                elif text == "/sell":
                    send_telegram_message("⚡ <b>보유 포지션 긴급 전량 청산(매도) 프로세스를 개시합니다...</b>")
                    try:
                        # 1. 현재 실시간 계좌 잔고 및 보유 종목 조회
                        total_eval, cash, holdings = fetch_account_balance()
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
                                    success = execute_market_order(target_ticker, "SELL", qty_to_sell)
                                    if success:
                                        #
                                        total_eval, cash, holdings = wait_for_cash(old_cash)
                                        #
                                        executed_any = True
                                        send_telegram_message (f"ℹ️ <b>청산 완료:</b> {pname} {qty_to_sell}주 시장가 매도 완료")           
                                    else:
                                        send_telegram_message (f"❌ <b>청산 실패:</b> {pname} 매도 주문 중 오류 발생")           
                        
                        if not executed_any:
                            send_telegram_message("ℹ️ <b>청산 대상 없음:</b> 현재 보유 중인 KODEX 레버리지/인버스 물량이 없습니다.")

                        # 💡 [순위 3] 사용자가 원해서 전량 매도했으므로 재진입 방지 강제 락 작동
                        # MANUAL_CLEAR_LOCK = True
                        LIVE_CONFIG.update({
                            'AI_MARKET_STATE': 'RANGE',          
                            'AI_TREND_DIRECTION': 'NEUTRAL',
                            'CONFIDENCE_SCORE': 0.0,
                            'SUMMARY': '⚡ 사용자에 의한 수동 전량 청산 완료 후 대기 상태'
                        })

                    except Exception as e:
                        log_to_file(f"❌ [/sell 수동 청산 처리 중 예외 발생]: {e}")
                        send_telegram_message( f"❌ <b>시스템 오류:</b> 청산 처리 중 예외가 발생했습니다.\n{e}")

                elif text == "/gemini":
                    global GEMINI_ENABLED
                    if not GEMINI_ENABLED:
                        GEMINI_ENABLED = True
                        send_telegram_message (f"ℹ️ Gemini AI 분석 엔진 ON")           
                    else:
                        GEMINI_ENABLED = False
                        send_telegram_message (f"🔴 Gemini AI 분석 엔진 OFF")           

                # ==============================================================================
                # 🛒 [통합 수혈 매수]: /buy levrage 또는 /buy inverse 통합 처리
                # ==============================================================================
                elif text.startswith("/buy"):
                    # 1. 최악의 상황인 3회 누적 손실 셧다운 가드만 체크
                    if TRADING_SHUTDOWN_TODAY:
                        send_telegram_message("❌ <b>매수 실패:</b> 3회 누적 손실 제한으로 금일 매매가 전면 셧다운되었습니다.")
                        continue
                    
                    # 2. 명령어 아규먼트 파싱
                    parts = text.split()
                    if len(parts) < 2:
                        send_telegram_message("💡 <b>올바른 사용법:</b>\n<code>/buy levrage</code> 또는 <code>/buy inverse</code>를 입력하세요.")
                        continue
                    
                    target_type = parts[1].lower().strip()
                    
                    # 3. 입력값 매핑 및 오타 처리 버퍼링
                    if target_type in ["levrage", "lev", "leverage"]:
                        target_ticker = KOR_LEV
                        stock_name = "KODEX 레버리지"
                    elif target_type in ["inverse", "inv"]:
                        target_ticker = KOR_INV
                        stock_name = "KODEX 인버스"
                    else:
                        send_telegram_message(f"ℹ️ <b>잘못된 타겟:</b> '{parts[1]}'\n<code>levrage</code> 또는 <code>inverse</code>만 지원합니다.")
                        continue

                    # 4. 💡 [핵심] 락을 우회하여 새로 입금된 금액까지 반영된 실시간 잔고 확인
                    #
                    total_eval, cash, holdings = fetch_account_balance(force=True)
                    #
                    qty_to_buy = get_buy_possible_qty(target_ticker, current_price=0)
                    log_to_file(f"📌 매수가능수량 확인 종목={target_ticker} | 수량={qty_to_buy}")
                    log_to_sheet_col(COL16,f"📌 매수가능수량 확인 종목={target_ticker} | 수량={qty_to_buy}")

                    if qty_to_buy <= 0:
                        send_telegram_message(f"❌ <b>매수 실패:</b> {stock_name}의 매수 가능 수량이 0주입니다. (새로 입금된 예수금 없음)")
                        continue

                    send_telegram_message(f"🛒 <b>[수동 수혈 매수 개시]:</b> {stock_name} {qty_to_buy}주 시장가 주문을 즉시 집행합니다.")
                    
                    # 5. 주문 실행 및 평단가 추적 피크 리턴 리셋
                    success = execute_market_order(target_ticker, "BUY", qty=qty_to_buy)
                    if success:
                        state = load_trading_state()
                        # 추가 매수로 평단가가 변하므로 트레일링 스탑 최고점 기준점 초기화
                        state.setdefault("PEAK_RETURN", {})[target_ticker] = 0
                        
                        # 수동 수혈 매수 시에는 ENTRY_COUNT 락에 걸리지 않도록 카운트를 차감하거나 리셋해 줍니다.
                        if target_ticker in state.get("ENTRY_COUNT", {}):
                            state["ENTRY_COUNT"][target_ticker] = max(0, state["ENTRY_COUNT"][target_ticker] - 1)
                        # 로컬에 감시용 상태 변수 실시간 저장    
                        save_trading_state(state)
                        send_telegram_message(f"ℹ️ <b>수동 진입 완료:</b> {stock_name} {qty_to_buy}주 추가 물량 확보 성공.")
                        log_to_sheet_col(COL16,f"ℹ️ 수동 진입 완료: {stock_name} {qty_to_buy}주 추가 물량 확보 성공.")
                    else:
                        send_telegram_message(f"❌ <b>오류:</b> {stock_name} 주문 집행 중 증권사 모듈 에러가 발생했습니다.")

        except: time.sleep(5)
        time.sleep(0.5)


# ==============================================================================
# 🚀 메인 엔트리 포인트 및 멀티 스레드 분기 기동
# ==============================================================================
if __name__ == "__main__":
    try:
        init_db()
        load_config_from_google_sheet()
        get_access_token() 
        
        # 1. 주가 데이터 수집 & 정량 분석 워커 스레드(1분 주기 )
        threading.Thread(target=data_handling_thread, daemon=True).start()
        
        # 2. 초고속 실시간 손절/익절 감시 워커 ⚡ (10초 주기)
        threading.Thread(target=stop_loss_thread, daemon=True).start()

        # 3. AI 장중 제미나이 정기 동적 스케줄링 타이머 스레드  (약10분 주기)
        threading.Thread(target=gemini_thread, daemon=True).start()
        
        # 4. 텔레그램 메신저 명령어 리스너 스레드
        threading.Thread(target=telegram_thread, daemon=True).start()
        
        while True: 
            time.sleep(1)


    except Exception as e:
        print(f"❌ [치명적 오류] 서버 시작 실패: {e}")
        import traceback
        traceback.print_exc()