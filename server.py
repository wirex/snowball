# -*- coding: utf-8 -*-
# server.py
#
VERSION = "v21.0.5"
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
from freezegun import freeze_time
import datetime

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

# 디버깅/테스트용 (True면 장외·주말에도 강제 실행)
FORCE_RUN_OUTSIDE_MARKET = False   # ← 테스트할 때만 True, 실전에서는 False

SYS_DIR = '/Users/wirex/src/trading'   # 마지막에 / 빼는 게 좋음
CONFIG_PATH = os.path.join(SYS_DIR, 'config.json')
STATE_PATH = os.path.join(SYS_DIR, 'trading_state.json')
LOG_FILE = os.path.join(SYS_DIR, 'server.log')
SERVICE_ACCOUNT = os.path.join(SYS_DIR, 'service_account.json')
DB_PATH = os.path.join(SYS_DIR, 'trading_history.db')

################################
# ALLOW_INVERSE = True  # ⛔ 인버스 매매 금지 (True: 인버스 매매 허용, False: 레버리지 단독 매매)
KOR_LEV = "069500"              # 매매 타겟: KODEX 200 
KOR_INV = "114800"              # 매매 타겟: KODEX 인버스
################################
# Gemini enable - True 로 해야만 실행됨..
GEMINI_ENABLED = True   # 기본값 on
# 10분 주기 자동 실행 여부 (수동 /sync 만 쓸 거면 False)
GEMINI_AUTO_SYNC_ENABLED = False
################################
# 당일 매매 진행 단계 관리 (0: 장시작 전, 1: 최초매수완료, 2: 인버스스위칭완료, 3: 레버리지스위칭완료, 4: 장마감청산완료)
MAX_DAILY_TRADES = 100   # 하루 최대 매매 실행 횟수 제한 - 1 트랜잭선이 2회가 됨.(2x5)
TARGET_PROFIT_PCT = 0.03  # 3% 수익 확정 기준
# TARGET_PROFIT_PCT = 0.008  # 0.8% 수익 확정 기준
################################
TODAY_TRADE_COUNT = 0   # 당일 실행된 매매 횟수 카운터
COL10 = 10
COL15 = 15
COL16 = 16
################################
ACCESS_TOKEN = ""
TOKEN_EXPIRE_TIME = 0
# --- [🛡️ 글로벌 제어 변수] ---
TODAY_LOSS_COUNT = 0          
TRADING_SHUTDOWN_TODAY = False 
IS_ENGINE_RUNNING = True        # /start, /stop 제어용 글로벌 플래그
################################
spreadsheet = None
trading_shutdown_flag = True
# 현재 보유 방향
CURRENT_POSITION = "NONE"      # NONE / LEV / INV

# AI 분석 완료 신호를 전달할 이벤트 객체
ai_analysis_event = threading.Event()
#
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
    "AI_MARKET_STATE":"RANGE",  # 실시간 엔진 상태 (STRONG_TREND_UP / STRONG_TREND_DOWN / RANGE)
    "AI_TREND_DIRECTION":"NEUTRAL", # 실시간 수식 신호 (BULLISH / BEARISH / NEUTRAL)
    "CONFIDENCE_SCORE":0.0, 
    #
    "SUPPORT_PCT":0, 
    "RESISTANCE_PCT":0,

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

# ==============================================================================
# 📥 get_slope_signal
# 백 테스트 하고 동일한 로직
# ==============================================================================
def get_slope_signal(df_lev, window=12):
    """
    Gemini AI 분석을 대체하여 Slope + R² + 극단 구간(지지/저항)을 종합 판단하는 고도화 퀀트 함수
    """
    # 기본 안전 리턴 구조
    default_config = {
        "AI_MARKET_STATE": "RANGE",
        "AI_TREND_DIRECTION": "NEUTRAL",
        "CONFIDENCE_SCORE": 50,
        "MEMORY_CYCLE": "UNKNOWN",
        "SUPPORT_PCT": -1.50,
        "RESISTANCE_PCT": 1.50,
        "IS_LOWEST_ZONE": False,
        "IS_HIGHEST_ZONE": False,
        "AI_SUMMARY": "데이터 부족 또는 조건 미충족으로 관망(NEUTRAL)을 유지합니다."
    }

    # 1. 데이터 유효성 검사
    if df_lev is None or len(df_lev) < window:
        log_to_file(f"⚠️ [Slope 분석 실패] 데이터 수 부족 (최소 {window}개 필요)")
        return "NEUTRAL"

    # 2. 컬럼명 호환성 처리
    price_col = None
    for col in ["stck_prpr", "price", "close", "stck_clpr"]:
        if col in df_lev.columns:
            price_col = col
            break

    if not price_col:
        log_to_file("❌ [Slope 분석 실패] 가격 컬럼을 찾을 수 없습니다.")
        return "NEUTRAL"

    # 3. Slope 및 R² 계산
    try:
        slope, r2 = calculate_slope_and_r2(df_lev, column=price_col, window=window)
    except Exception as e:
        log_to_file(f"❌ [Slope 계산 에러]: {e}")
        return "NEUTRAL"

    # 4. CONFIG 설정값 임계치 로드 (LIVE_CONFIG 활용)
    buy_th   = float(LIVE_CONFIG.get("BUY_SLOPE_THRESHOLD", 0.14))
    sell_th  = float(LIVE_CONFIG.get("SELL_SLOPE_THRESHOLD", -0.08))
    r2_th    = float(LIVE_CONFIG.get("R2_THRESHOLD", 0.55))

    # 5. 지지선 / 저항선 및 바닥/고점 극단 구간 계산
    curr_price = float(df_lev[price_col].iloc[-1])
    recent_window_df = df_lev.tail(window)
    
    # 시가 기준 또는 최근 윈도우 기준 변동성 산출
    open_price = float(df_lev["stck_oprc"].iloc[0]) if "stck_oprc" in df_lev.columns else float(recent_window_df[price_col].iloc[0])
    
    high_price = float(recent_window_df["stck_hgpr"].max()) if "stck_hgpr" in recent_window_df.columns else float(recent_window_df[price_col].max())
    low_price  = float(recent_window_df["stck_lwpr"].min()) if "stck_lwpr" in recent_window_df.columns else float(recent_window_df[price_col].min())

    support_pct    = round(((low_price - curr_price) / curr_price) * 100, 2)
    resistance_pct = round(((high_price - curr_price) / curr_price) * 100, 2)

    # 고점/바닥권 도달 여부 판단 (0.2% 이내 접근 시 극단 구간 판정)
    is_highest_zone = (high_price - curr_price) / curr_price < 0.002
    is_lowest_zone  = (curr_price - low_price) / curr_price < 0.002

    # 6. 방향성 판단 (Direction Logic)
    signal = "NEUTRAL"
    confidence = int(min(100, max(0, r2 * 100)))

    # 추세 강도 및 극단 구간 필터링 적용
    if slope > buy_th and r2 >= r2_th:
        if is_highest_zone:
            # 고점 과열 구간 추격 매수 방지 (추격 매매 금지 규칙)
            signal = "NEUTRAL"
            log_to_file("⚠️ [상승 추세 감지] 단, 고점 과열 구간(HIGHEST_ZONE)에 도달하여 NEUTRAL로 전환합니다.")
        else:
            signal = "BULLISH"
    elif slope < sell_th and r2 >= r2_th:
        if is_lowest_zone:
            # 바닥 과매도 구간 추격 매도 방지
            signal = "NEUTRAL"
            log_to_file("⚠️ [하락 추세 감지] 단, 바닥 과매도 구간(LOWEST_ZONE)에 도달하여 NEUTRAL로 전환합니다.")
        else:
            signal = "BEARISH"

    # 7. 분석 로그 출력
    log_to_file(
        f"📐 [Slope 종합 분석] Signal={signal} | slope={slope:.4f} (Buy>{buy_th}/Sell<{sell_th}) | "
        f"r2={r2:.3f} (Cut={r2_th}) | LowZone={is_lowest_zone} | HighZone={is_highest_zone}"
    )

    # 8. 상황에 따른 결과 처리 및 반환
    # 만약 기존 시스템에서 문자열 신호("BULLISH", "BEARISH", "NEUTRAL")만 필요할 경우:
    return signal

# ==============================================================================
# 📥 execute_decision
# called by data_thread()
# 레버리지 매도 후 , 매수 할때 까지 조건 본 후 다시 진입 
# 스위칭 매매 완벽 폐지: 매도(청산)와 매수(신규 진입)를 독립적으로 분리 처리
# ==============================================================================    
# def execute_decision(ai_signal):
#     """
#     ai_signal : "BULLISH" | "BEARISH"
#     - 스위칭 매매 완벽 폐지: 매도(청산)와 매수(신규 진입)를 독립적으로 분리 처리
#     """
#     total_eval, cash, holdings = account_balance()

#     # =========================================================================
#     # 📈 1. BULLISH (상승장 신호)
#     # =========================================================
#     if ai_signal == "BULLISH":
#         # Case A: 반대 포지션(인버스)을 보유 중이라면 -> 매도만 실행하여 현금화 후 종료
#         if KOR_INV in holdings:
#             qty = holdings[KOR_INV]["qty"]
#             if qty > 0:
#                 log_to_file(f"🧹 [포지션 청산] BULLISH 신호 감지 -> 보유 중인 인버스 {qty}주 전량 매도 (현금화)")
#                 log_to_sheet_col(COL16, f"🧹 [포지션 청산] BULLISH 신호 감지 -> 보유 중인 인버스 {qty}주 전량 매도 (현금화)")
#                 send_telegram_message(f"🧹 [포지션 청산] BULLISH 신호 감지 -> 보유 중인 인버스 {qty}주 전량 매도 (현금화)")
                
#                 execute_order(KOR_INV, "SELL", qty)
#             return  # 🚨 매도 후 즉시 종료 (당 회차 신규 매수 금지 -> 현금 보유 관망)

#         # Case B: 이미 레버리지를 보유 중인 경우 -> 중복 매수 스킵
#         if KOR_LEV in holdings:
#             log_to_file("ℹ️ [Gemini] 이미 레버리지 포지션을 보유 중입니다. 추가 매수 스킵.")
#             return

#         # Case C: 보유 종목이 없는 완전 무포지션 상태 -> 신규 레버리지 매수 검토
#         df_lev = fetch_minutes_only_from_kor(KOR_LEV)
#         if df_lev is None or df_lev.empty:
#             log_to_file("❌ [Gemini 매수 실패] 레버리지 현재가를 가져오지 못함")
#             return
        
#         current_price_lev = float(df_lev['stck_prpr'].iloc[-1])

#         # 🛒 잔여 현금 분할 매수 로직 (최대 3회)
#         bought_any = False
#         for attempt in range(1, 4):
#             qty = get_buy_possible_qty(KOR_LEV, current_price_lev)
#             if qty <= 0:
#                 if attempt == 1:
#                     log_to_file(f"❌ [Gemini 매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주 (예수금 부족 또는 동기화 지연)")
#                     log_to_sheet_col(COL16, f"❌ [Gemini 매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주")
#                     send_telegram_message(f"❌ [Gemini 매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주")
#                 break

#             log_to_file(f"🚀 [Gemini 신규 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")
#             log_to_sheet_col(COL16, f"🚀 [Gemini 신규 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")
#             send_telegram_message(f"🚀 [Gemini 신규 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")

#             if execute_order(KOR_LEV, "BUY", qty):
#                 bought_any = True
#                 time.sleep(1.0)  # 체결 및 잔고 반영 대기
#                 df_lev = fetch_minutes_only_from_kor(KOR_LEV)
#                 if df_lev is not None and not df_lev.empty:
#                     current_price_lev = float(df_lev['stck_prpr'].iloc[-1])

#         # 매수 성공 시 고점 수익률(PEAK_RETURN) 초기화
#         if bought_any:
#             state = load_trading_state()
#             state["PEAK_RETURN"][KOR_LEV] = 0.0
#             save_trading_state(state)
#             log_to_file(f"🧹 [{KOR_LEV}] 신규 매수 완료 - PEAK_RETURN 0.0% 초기화")

#         return

#     # =========================================================================
#     # 📉 2. BEARISH (하락장 신호)
#     # =========================================================
#     if ai_signal == "BEARISH":
#         # Case A: 반대 포지션(레버리지)을 보유 중이라면 -> 매도만 실행하여 현금화 후 종료
#         if KOR_LEV in holdings:
#             qty = holdings[KOR_LEV]["qty"]
#             if qty > 0:
#                 log_to_file(f"🧹 [포지션 청산] BEARISH 신호 감지 -> 보유 중인 레버리지 {qty}주 전량 매도 (현금화)")
#                 log_to_sheet_col(COL16, f"🧹 [포지션 청산] BEARISH 신호 감지 -> 보유 중인 레버리지 {qty}주 전량 매도 (현금화)")
#                 send_telegram_message(f"🧹 [포지션 청산] BEARISH 신호 감지 -> 보유 중인 레버리지 {qty}주 전량 매도 (현금화)")
                
#                 execute_order(KOR_LEV, "SELL", qty)
#             return  # 🚨 매도 후 즉시 종료 (당 회차 신규 매수 금지 -> 현금 보유 관망)

#         # Case B: 이미 인버스를 보유 중인 경우 -> 중복 매수 스킵
#         if KOR_INV in holdings:
#             log_to_file("ℹ️ [Gemini] 이미 인버스 포지션을 보유 중입니다. 추가 매수 스킵.")
#             return

#         # Case C: 보유 종목이 없는 완전 무포지션 상태 -> 신규 인버스 매수 검토
#         df_lev = fetch_minutes_only_from_kor(KOR_LEV)
#         df_inv = fetch_minutes_only_from_kor(KOR_INV)

#         if df_inv is None or df_inv.empty:
#             log_to_file("❌ [Gemini 매수 실패] 인버스 현재가를 가져오지 못함")
#             return

#         # 🛡️ [과낙폭 안전장치 적용]
#         if is_oversold_condition(df_lev, rsi_threshold=32.0, drop_threshold=-1.8):
#             msg = "🛑 [과낙폭 경보] 지수가 단기 폭락/과매도 구간입니다. 추격 인버스 매수를 차단합니다."
#             log_to_file(msg)
#             log_to_sheet_col(COL16, msg)
#             send_telegram_message(msg)
#             return

#         current_price_inv = float(df_inv['stck_prpr'].iloc[-1])

#         # 🛒 잔여 현금 분할 매수 로직 (최대 3회)
#         bought_any = False
#         for attempt in range(1, 4):
#             qty = get_buy_possible_qty(KOR_INV, current_price_inv)
#             if qty <= 0:
#                 if attempt == 1:
#                     log_to_file(f"❌ [Gemini 매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주 (예수금 부족 또는 동기화 지연)")
#                     log_to_sheet_col(COL16, f"❌ [Gemini 매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주")
#                     send_telegram_message(f"❌ [Gemini 매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주")
#                 break

#             log_to_file(f"🚀 [Gemini 신규 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")
#             log_to_sheet_col(COL16, f"🚀 [Gemini 신규 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")
#             send_telegram_message(f"🚀 [Gemini 신규 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")

#             if execute_order(KOR_INV, "BUY", qty):
#                 bought_any = True
#                 time.sleep(1.0)  # 체결 및 잔고 반영 대기
#                 df_inv = fetch_minutes_only_from_kor(KOR_INV)
#                 if df_inv is not None and not df_inv.empty:
#                     current_price_inv = float(df_inv['stck_prpr'].iloc[-1])

#         # 매수 성공 시 고점 수익률(PEAK_RETURN) 초기화
#         if bought_any:
#             state = load_trading_state()
#             state["PEAK_RETURN"][KOR_INV] = 0.0
#             save_trading_state(state)
#             log_to_file(f"🧹 [{KOR_INV}] 신규 매수 완료 - PEAK_RETURN 0.0% 초기화")

#         return
# ==============================================================================
# 📥 execute_decision
# called by data_thread()
# 레버리지 매도 후 바로, 매수 - 즉시 스위칭(Immediate Switching) 방식
# ============================================================================== 
def execute_decision(ai_signal):
    """
    ai_signal : "BULLISH" | "BEARISH"
    - 즉시 스위칭 적용: 반대 포지션 전량 청산 후 예수금 동기화를 확인하고 즉시 신규 포지션 매수
    """
    total_eval, cash, holdings = account_balance()

    # =========================================================================
    # 📈 1. BULLISH (상승장 신호 -> 레버리지 스위칭/매수)
    # =========================================================================
    if ai_signal == "BULLISH":
        # Case A: 반대 포지션(인버스) 보유 중 -> 전량 청산 후 레버리지 즉시 매수
        if KOR_INV in holdings:
            qty = holdings[KOR_INV]["qty"]
            if qty > 0:
                log_to_file(f"🔄 [포지션 스위칭] BULLISH 신호 감지 -> 인버스 {qty}주 매도 후 레버리지 전환 시작")
                log_to_sheet_col(COL16, f"🔄 [포지션 스위칭] 인버스 {qty}주 매도 후 레버리지 전환")
                send_telegram_message(f"🔄 <b>[스위칭]</b> 인버스({KOR_INV}) {qty}주 매도 후 레버리지 전환을 시작합니다.")
                
                old_cash = cash
                if execute_order(KOR_INV, "SELL", qty):
                    # ⚠️ 매도금 잔고 반영 및 예수금 정산 대기 (핵심)
                    total_eval, cash, holdings = wait_for_cash(old_cash)

        # Case B: 이미 레버리지를 보유 중인 경우 -> 중복 매수 스킵
        if KOR_LEV in holdings:
            log_to_file("ℹ️ [Gemini] 이미 레버리지 포지션을 보유 중입니다. 추가 매수 스킵.")
            return

        # Case C: 신규 레버리지 매수 집행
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

            if execute_order(KOR_LEV, "BUY", qty):
                bought_any = True
                time.sleep(1.0)  # 체결 및 잔고 반영 대기
                df_lev = fetch_minutes_only_from_kor(KOR_LEV)
                if df_lev is not None and not df_lev.empty:
                    current_price_lev = float(df_lev['stck_prpr'].iloc[-1])

        # 매수 성공 시 고점 수익률(PEAK_RETURN) 및 포지션 상태 초기화
        if bought_any:
            state = load_trading_state()
            state["PEAK_RETURN"][KOR_LEV] = 0.0
            save_trading_state(state)
            LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH"
            log_to_file(f"🧹 [{KOR_LEV}] 스위칭/신규 매수 완료 - PEAK_RETURN 0.0% 초기화")

        return

    # =========================================================================
    # 📉 2. BEARISH (하락장 신호 -> 인버스 스위칭/매수)
    # =========================================================================
    if ai_signal == "BEARISH":
        # Case A: 반대 포지션(레버리지) 보유 중 -> 전량 청산 후 인버스 즉시 매수
        if KOR_LEV in holdings:
            qty = holdings[KOR_LEV]["qty"]
            if qty > 0:
                log_to_file(f"🔄 [포지션 스위칭] BEARISH 신호 감지 -> 레버리지 {qty}주 매도 후 인버스 전환 시작")
                log_to_sheet_col(COL16, f"🔄 [포지션 스위칭] 레버리지 {qty}주 매도 후 인버스 전환")
                send_telegram_message(f"🔄 <b>[스위칭]</b> 레버리지({KOR_LEV}) {qty}주 매도 후 인버스 전환을 시작합니다.")
                
                old_cash = cash
                if execute_order(KOR_LEV, "SELL", qty):
                    # ⚠️ 매도금 잔고 반영 및 예수금 정산 대기 (핵심)
                    total_eval, cash, holdings = wait_for_cash(old_cash)

        # Case B: 이미 인버스를 보유 중인 경우 -> 중복 매수 스킵
        if KOR_INV in holdings:
            log_to_file("ℹ️ [Gemini] 이미 인버스 포지션을 보유 중입니다. 추가 매수 스킵.")
            return

        # Case C: 신규 인버스 매수 집행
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

            if execute_order(KOR_INV, "BUY", qty):
                bought_any = True
                time.sleep(1.0)  # 체결 및 잔고 반영 대기
                df_inv = fetch_minutes_only_from_kor(KOR_INV)
                if df_inv is not None and not df_inv.empty:
                    current_price_inv = float(df_inv['stck_prpr'].iloc[-1])

        # 매수 성공 시 고점 수익률(PEAK_RETURN) 및 포지션 상태 초기화
        if bought_any:
            state = load_trading_state()
            state["PEAK_RETURN"][KOR_INV] = 0.0
            save_trading_state(state)
            LIVE_CONFIG["CURRENT_POSITION"] = "BEARISH"
            log_to_file(f"🧹 [{KOR_INV}] 스위칭/신규 매수 완료 - PEAK_RETURN 0.0% 초기화")

        return

# ==============================================================================

# import datetime as dt_module
# import threading
# import json
# import time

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
# 📥 execute_order
# called by execute_decision - data_thread
# called by data_thread
# called by run_stop_loss_engine - stop_loss_thread
# called by telegram_thread
# ==============================================================================
def execute_order(ticker, side, qty):
    """
    시장가 주문 집행 및 구글 시트 TRADING 탭 K 컬럼 실시간 매매 내역 기록 엔진
    - side: 'BUY' 또는 'SELL'
    - 성공 시 K 컬럼(11번째 열)에 "매수 : (종목명)(수량주)" 형태로 기록
    """
    global TODAY_TRADE_COUNT

    if FORCE_RUN_OUTSIDE_MARKET:
        log_to_file(f"⚠️ [테스트모드] 실제 주문 차단: {ticker} {side} {qty}주")
        return False

    if qty <= 0:
        return False

    MAX_DAILY_TRADES = LIVE_CONFIG.get("MAX_DAILY_TRADES", 1.0)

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
# from scipy import stats

# ==============================================================================
# 📈 TRIX 및 이동평균선(MA) 계산 유틸리티 함수
# ==============================================================================
# def calculate_trix(df, column='stck_prpr', n=12):
#     """
#     TRIX(Triple Exponential Average) 지표 및 기울기(상승여부) 계산
#     """
#     if df is None or len(df) < (n * 3 + 2):
#         return pd.Series(dtype=float), False

#     price = pd.to_numeric(df[column], errors='coerce')
    
#     # 지수이동평균(EMA) 3중 연산
#     ema1 = price.ewm(span=n, adjust=False).mean()
#     ema2 = ema1.ewm(span=n, adjust=False).mean()
#     ema3 = ema2.ewm(span=n, adjust=False).mean()
    
#     # TRIX 값 (지수이동평균의 1주기 변화율 %)
#     trix = ema3.pct_change() * 100
    
#     # TRIX 상승 여부 (최근 1분전 대비 현재 TRIX 값이 증가했는지 판별)
#     is_trix_rising = False
#     if len(trix.dropna()) >= 2:
#         is_trix_rising = trix.iloc[-1] > trix.iloc[-2]
        
#     return trix, is_trix_rising

# def check_ma_proximity(df, column='stck_prpr', ma_period=20, threshold_pct=0.3):
#     """
#     현재 가격이 이동평균선 근처(±threshold_pct 범위 내)에 위치하는지 검증
#     """
#     if df is None or len(df) < ma_period:
#         return False, 0.0

#     price = pd.to_numeric(df[column], errors='coerce')
#     ma = price.rolling(window=ma_period).mean().iloc[-1]
#     current_price = price.iloc[-1]
    
#     if pd.isna(ma) or ma == 0:
#         return False, 0.0

#     # 이동평균선과의 이격률 계산 (%)
#     disparity_pct = abs(current_price - ma) / ma * 100.0
#     is_near_ma = disparity_pct <= threshold_pct
    
#     return is_near_ma, disparity_pct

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


# import time
import traceback
from datetime import datetime, time as dtime

# ==============================================================================
# 🤖 실시간 분봉 동기화 및 메인 워커 루프
# Thread 1: 1분 주기 주가 데이터 수집 & 정량 분석 워커 스레드
# ==============================================================================
# def data_thread():
#     df_lev = None
#     df_inv = None

#     log_to_file("🤖 [데이터 수집 & Smart LLM 스위칭 매매 엔진] 가동 시작\n")
    
#     # 장 마감 청산 완료 플래그
#     is_market_closing_cleared = False 
    
#     # LLM 호출 제어를 위한 내부 상태 변수
#     last_llm_call_time = 0  # 마지막 LLM 호출 타임스탬프
#     last_quant_state = "UNKNOWN"

#     while True:
#         try:
#             now = datetime.now()
#             current_time = now.time()
#             current_time_str = now.strftime("%H%M")
#             today_str = now.strftime("%Y%m%d")

#             # -----------------------------------------------------------------
#             # 1. 📅 날짜/시간 초기화 (08:50)
#             # -----------------------------------------------------------------
#             if current_time_str == "0850":
#                 is_market_closing_cleared = False
#                 TODAY_TRADE_COUNT = 0
#                 last_quant_state = "UNKNOWN"

#             # -----------------------------------------------------------------
#             # 2. ⏱️ 장 초반 가드 (09:00 ~ 09:05 신규 진입 대기)
#             # -----------------------------------------------------------------
#             if dtime(9, 0) <= current_time < dtime(9, 5):
#                 log_to_file("⏱️ [장 초반 가드] 09:05 이전 신규 진입 대기 중...\n")
#                 time.sleep(60)
#                 continue

#             # -----------------------------------------------------------------
#             # 3. 🌙 평일 장중 외 시간 대기 ("0900" <= time < "1530")
#             # -----------------------------------------------------------------
#             is_weekday = now.weekday() < 5
#             is_market_hours = dtime(9, 0) <= current_time < dtime(15, 30)

#             if not FORCE_RUN_OUTSIDE_MARKET and not (is_weekday and is_market_hours):
#             # if not (is_weekday and is_market_hours):
#                 log_to_file("🌙 장외 시간 - 대기중(data_thread)\n")
#                 time.sleep(300)  # 5분 대기
#                 continue

#             # -----------------------------------------------------------------
#             # 4. ⚙️ 구글 시트 설정 로드 & 시세 데이터 누적 (레버리지 / 인버스)
#             # -----------------------------------------------------------------
#             load_config_from_google_sheet()
#             log_to_file("⚙️ [data_thread] 1분 주기 수집 및 Quant 감시 중...\n")

#             # 레버리지 수집
#             df_lev = fetch_minutes_only_from_kor(KOR_LEV)
#             if df_lev is not None and not df_lev.empty:
#                 sync_df_to_google_sheet(df_lev)
#                 log_minute_bar_to_db(KOR_LEV, df_lev)

#             time.sleep(1)

#             # 인버스 수집
#             df_inv = fetch_minutes_only_from_kor(KOR_INV)
#             if df_inv is not None and not df_inv.empty:
#                 log_minute_bar_to_db(KOR_INV, df_inv)

#             # 엔진 작동 중단 체크
#             if not IS_ENGINE_RUNNING:
#                 time.sleep(10)
#                 continue

#             # -----------------------------------------------------------------
#             # 5. 🚨 장 마감 동시호가 청산 타임가드 (15:20 / 15:28 ~ 15:30)
#             # -----------------------------------------------------------------
#             if current_time_str == "1520":
#                 log_to_file("⏱️ [장 마감 타임가드] 동시호가 진입 전 당일 포지션 전량 청산을 시작합니다.\n")
#                 send_telegram_message("⏱️ <b>[장 마감 타임가드]</b> 동시호가 진입 전 당일 포지션 전량 청산을 시작합니다.\n")

#             if "1528" <= current_time_str < "1530" and not is_market_closing_cleared:
#                 total_eval, cash, holdings = account_balance()
#                 for target_ticker in [KOR_LEV, KOR_INV]:
#                     if target_ticker in holdings:
#                         qty_to_sell = holdings[target_ticker].get("qty", 0)
#                         pname = holdings[target_ticker].get("pname", target_ticker)
#                         if qty_to_sell > 0:
#                             old_cash = cash
#                             if execute_order(target_ticker, "SELL", qty_to_sell):
#                                 total_eval, cash, holdings = wait_for_cash(old_cash)
#                                 send_telegram_message(f"⭕ <b>장마감 강제 청산 완료:</b> {pname} {qty_to_sell}주 매도 완료")
                
#                 is_market_closing_cleared = True
#                 time.sleep(60)
#                 continue

#             # =================================================================
#             # 🎛️ 6. [Master Quant 감시 & Smart LLM Trigger 구역]
#             # =================================================================
#             if df_lev is None or df_lev.empty:
#                 time.sleep(60)
#                 continue

#             # A. 퀀트 엔진을 매분 실행하여 현재 장세 파악 (비용 0원)
#             quant_result = master_quant_engine(df_lev)
#             current_quant_state = quant_result.get("AI_MARKET_STATE", "RANGE")
            
#             # B. LLM 호출 트리거 조건 체크
#             is_first_today = (LIVE_CONFIG.get("LAST_CALL_DATE") != today_str)
#             is_state_changed = (last_quant_state != "UNKNOWN" and current_quant_state != last_quant_state)
#             is_extreme_zone = bool(quant_result.get("IS_LOWEST_ZONE", False)) or bool(quant_result.get("IS_HIGHEST_ZONE", False))
#             time_since_last_call = time.time() - last_llm_call_time
#             is_hourly_refresh = (time_since_last_call >= 3600) # 최소 1시간 경과시 보장 업데이트

#             should_call_llm = (
#                 GEMINI_ENABLED and 
#                 GEMINI_AUTO_SYNC_ENABLED and 
#                 (is_first_today or is_state_changed or is_extreme_zone or is_hourly_refresh)
#             )

#             # C. 스위칭 조건 충족 시 비동기 백그라운드(Thread)로 LLM 가동! ⚡
#             if should_call_llm:
#                 log_msg = f"💡 [LLM Trigger 감지] 이유: (첫분석:{is_first_today} / 상태변화:{is_state_changed} / 극단구간:{is_extreme_zone} / 1시간경과:{is_hourly_refresh}) -> 제미나이 비동기 분석 요청!"
#                 log_to_file(log_msg)
                
#                 # -------------------------------------------------------------
#                 # 👉 백그라운드 스레드로 실행하여 data_thread 멈춤(블로킹) 방지
#                 # -------------------------------------------------------------
#                 threading.Thread(target=data_and_ai_job, daemon=True).start()
                
#                 # 중복 호출 방지를 위해 타임스탬프 및 플래그 즉시 업데이트
#                 last_llm_call_time = time.time()
#                 LIVE_CONFIG["LAST_CALL_DATE"] = today_str
#                 LIVE_CONFIG["IS_ANALYSIS_DONE"] = True
            
#             # 퀀트 상태 기록 업데이트
#             last_quant_state = current_quant_state

#             # =================================================================
#             # 🤖 7. [AI / Quant 신호 최종 매매 집행 구역]
#             # =================================================================
#             ai_direction = LIVE_CONFIG.get("AI_TREND_DIRECTION", "HOLD")
#             ai_status = LIVE_CONFIG.get("AI_MARKET_STATE", "RANGE")
#             raw_confidence = LIVE_CONFIG.get("CONFIDENCE_SCORE", None)
#             ai_confidence = float(raw_confidence) if raw_confidence is not None else 0.0

#             # pop()을 사용해 일회성 천장/바닥 플래그 소진 (연속 발동 방지)
#             is_lowest_zone = bool(LIVE_CONFIG.pop("IS_LOWEST_ZONE", False))
#             is_highest_zone = bool(LIVE_CONFIG.pop("IS_HIGHEST_ZONE", False))

#             current_position = LIVE_CONFIG.get("CURRENT_POSITION", "NONE") 

#             # 📉 [안전 가드레일] 단기 연속 하락 추세(급락장) 계산
#             is_falling_trend = False
#             if len(df_lev) >= 5:
#                 try:
#                     close_col = next((col for col in ['close', 'Close', '종가', 'CLOSE', 'current', 'stck_prpr'] if col in df_lev.columns), None)
#                     if close_col:
#                         recent_closes = df_lev[close_col].tail(5).astype(float)
#                         ma5 = recent_closes.mean()
#                         current_close = recent_closes.iloc[-1]
                        
#                         if current_close < ma5 and current_close < recent_closes.iloc[-2]:
#                             is_falling_trend = True
#                 except Exception as e:
#                     log_to_file(f"⚠️ [추세 가드 계산 예외] {e}\n")

#             # -------------------------------------------------------------
#             # 1. 🚨 [최우선] 극단 구간 감지 시 스위칭
#             # -------------------------------------------------------------
#             if is_lowest_zone:
#                 if ai_status == "RANGE":
#                     if ai_direction == "BULLISH":
#                         if is_falling_trend:
#                             msg = "🛑 [진입 차단] 바닥권 감지 및 AI BULLISH 상태이나, 단기 연속 하락 추세 중이므로 레버리지 매수를 차단합니다."
#                             log_to_file(msg); log_to_sheet_col(COL16, msg)
#                         elif current_position != "BULLISH":
#                             msg = "📉 [Gemini Signal] 박스권 바닥 및 AI BULLISH 일치! 레버리지(BULLISH) 스위칭 집행\n"
#                             log_to_file(msg); log_to_sheet_col(COL16, msg)
#                             execute_decision("BULLISH")
#                         else:
#                             msg = "📉 [Gemini Signal] 바닥권 감지되었으나 이미 레버리지 보유 중 (스킵)\n"
#                             log_to_file(msg); log_to_sheet_col(COL16, msg)
#                     else:
#                         msg = f"📉 [Gemini Signal] 바닥권 감지되었으나 AI 판단({ai_direction})이 BULLISH가 아니므로 스위칭 보류\n"
#                         log_to_file(msg); log_to_sheet_col(COL16, msg)
#                 else:
#                     msg = f"📉 [Gemini Signal] 바닥권 감지되었으나 추세장({ai_status})이므로 역매매 보류\n"
#                     log_to_file(msg); log_to_sheet_col(COL16, msg)

#             elif is_highest_zone:
#                 if ai_status == "RANGE":
#                     if ai_direction == "BEARISH":
#                         if current_position != "BEARISH":
#                             msg = "📈 [Gemini Signal] 박스권 천장 및 AI BEARISH 일치! 인버스(BEARISH) 스위칭 집행."
#                             log_to_file(msg); log_to_sheet_col(COL16, msg)
#                             execute_decision("BEARISH")
#                         else:
#                             msg = "📈 [Gemini Signal] 천장권 감지되었으나 이미 인버스 보유 중 (스킵)\n"
#                             log_to_file(msg); log_to_sheet_col(COL16, msg)
#                     else:
#                         msg = f"📈 [Gemini Signal] 천장권 감지되었으나 AI 판단({ai_direction})이 BEARISH가 아니므로 스위칭 보류\n"
#                         log_to_file(msg); log_to_sheet_col(COL16, msg)
#                 else:
#                     msg = f"📈 [Gemini Signal] 천장권 감지되었으나 추세장({ai_status})이므로 역매매 보류\n"
#                     log_to_file(msg); log_to_sheet_col(COL16, msg)

#             # -------------------------------------------------------------
#             # 2. ⚠️ 확신도 75% 미만 시 신규 진입/스위칭 제한
#             # -------------------------------------------------------------
#             elif ai_confidence < 75:
#                 msg = f"⚠️ [Gemini Signal] 확신도 부족 ({ai_confidence}% < 75%). 기존 포지션({current_position}) 유지."
#                 log_to_file(msg); log_to_sheet_col(COL16, msg)

#             # -------------------------------------------------------------
#             # 3. 🟢 AI 판단이 HOLD(관망) 또는 NEUTRAL(중립)일 경우
#             # -------------------------------------------------------------
#             elif ai_direction in ["HOLD", "NEUTRAL"]:
#                 msg = f"💤 [Gemini Signal] AI 판단 관망/중립({ai_direction}). 기존 포지션({current_position}) 유지"
#                 log_to_file(msg); log_to_sheet_col(COL16, msg)

#             # -------------------------------------------------------------
#             # 4. 🔄 AI 신호에 따른 정상 포지션 스위칭 (확신도 80% 이상 조건)
#             # -------------------------------------------------------------
#             else:
#                 if ai_direction == "BULLISH" and is_falling_trend:
#                     msg = "🛑 [진입 차단] AI 판단은 BULLISH이나, 차트가 단기 급락 진행 중이므로 추격 매수를 차단합니다."
#                     log_to_file(msg); log_to_sheet_col(COL16, msg)
#                 elif ai_direction != current_position:
#                     msg = f"🔄 [Gemini Signal] AI 판단({ai_direction})에 따른 포지션 스위칭 집행"
#                     log_to_file(msg); log_to_sheet_col(COL16, msg)
#                     execute_decision(ai_direction)
#                 else:
#                     msg = f"✅ [Gemini Signal] AI 판단({ai_direction})과 현재 포지션 일치. 유지"
#                     log_to_file(msg); log_to_sheet_col(COL16, msg)

#             # 다음 1분 주기 수집 대기
#             time.sleep(60)

#         except Exception as e:
#             log_to_file(f"❌ [data_thread 예외] {e}\n{traceback.format_exc()}\n")
#             time.sleep(60)
import time
import threading
import traceback
from datetime import datetime, time as dtime
import numpy as np
import pandas as pd
from scipy.stats import linregress

# =============================================================================
# 1. 📊 시장 상태 감지 및 기술적 지표 계산 함수
# =============================================================================
def calculate_market_indicators(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """
    ATR, ADX, Slope, R2, BB Width 등 6단계 시장 상태 판단에 필요한 지표 계산
    """
    df = df.copy()
    
    # 필수 컬럼 대응
    close_col = next((col for col in ['close', 'Close', '종가', 'CLOSE', 'current', 'stck_prpr'] if col in df.columns), None)
    high_col = next((col for col in ['high', 'High', '고가', 'HIGH', 'stck_hgpr'] if col in df.columns), close_col)
    low_col = next((col for col in ['low', 'Low', '저가', 'LOW', 'stck_lwpr'] if col in df.columns), close_col)
    
    if not close_col:
        return df

    # ------------------------------------------------------------------
    # 🔒 [수정] 수치형(Numeric) 변환 및 예외 처리 (문자열/쉼표 제거)
    # ------------------------------------------------------------------
    price_cols = list({close_col, high_col, low_col})  # 중복 제거된 컬럼 리스트
    for col in price_cols:
        if col in df.columns:
            # str로 변환 후 콤마 제거, pd.to_numeric으로 float 변환 (변환 실패시 이전 값으로 채움)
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

    # 3) Bollinger Band Width
    ma20 = df[close_col].rolling(window=20).mean()
    std20 = df[close_col].rolling(window=20).std()
    df['BB_Width'] = ((ma20 + (std20 * 2)) - (ma20 - (std20 * 2))) / ma20 * 100

    # 4) Linear Regression (Slope & R2) - 최근 12개 1분봉 기준
    window = 12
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

def detect_market_state(df: pd.DataFrame) -> str:
    """
    최신 데이터를 기반으로 시장 상태를 6가지 상태 중 하나로 정확히 판별
    (HIGH_VOLATILITY, STRONG_UP, STRONG_DOWN, WEAK_UP, WEAK_DOWN, RANGE)
    """
    if len(df) < 20:
        return "RANGE"

    df_ind = calculate_market_indicators(df)
    latest = df_ind.iloc[-1]
    
    adx = latest.get('ADX', 0)
    atr_ratio = latest.get('ATR_Ratio', 0)
    slope = latest.get('Slope', 0)
    r2 = latest.get('R2', 0)
    
    # Threshold 가이드라인 (1분봉 스케일 기준)
    ATR_HIGH_THRESHOLD = 0.8   # 변동성이 가격 대비 0.8% 초과 시 고변동성 위험
    ADX_STRONG = 25.0          # 강한 추세 임계점
    ADX_WEAK = 18.0            # 약한 추세 임계점
    R2_THRESHOLD = 0.50        # 추세 직선 적합도
    SLOPE_THRESHOLD = 0.04     # 기울기 (%)

    # 1. 고변동성 위기 장세 (신규 매수 제어)
    if atr_ratio >= ATR_HIGH_THRESHOLD:
        return "HIGH_VOLATILITY"

    # 2. 강한 상승 추세
    if adx >= ADX_STRONG and r2 >= R2_THRESHOLD and slope > SLOPE_THRESHOLD:
        return "STRONG_UP"

    # 3. 강한 하락 추세
    if adx >= ADX_STRONG and r2 >= R2_THRESHOLD and slope < -SLOPE_THRESHOLD:
        return "STRONG_DOWN"

    # 4. 완만한 상승
    if slope > 0 and (ADX_WEAK <= adx < ADX_STRONG or r2 < R2_THRESHOLD):
        return "WEAK_UP"

    # 5. 완만한 하락
    if slope < 0 and (ADX_WEAK <= adx < ADX_STRONG or r2 < R2_THRESHOLD):
        return "WEAK_DOWN"

    # 6. 횡보 장세
    return "RANGE"


# =============================================================================
# 2. 🎛️ 6단계 시장 상태별 퀀트 분석 엔진
# =============================================================================

def master_quant_engine(df: pd.DataFrame) -> dict:
    """
    통합 퀀트 엔진: 시장 상태를 6단계로 판별 후 전략 분기 수행
    """
    if df is None or len(df) < 20:
        return {
            "AI_MARKET_STATE": "RANGE",
            "SIGNAL": "NEUTRAL",
            "IS_LOWEST_ZONE": False,
            "IS_HIGHEST_ZONE": False,
            "REASON": "데이터 수량 부족 (최소 20개 필요)"
        }

    market_state = detect_market_state(df)
    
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
    if market_state == "STRONG_UP":
        signal = "BULLISH"
        reason = "강한 상승 추세: 레버리지 추세 추종"
    elif market_state == "WEAK_UP":
        signal = "BULLISH" if latest_close >= ma20 else "NEUTRAL"
        reason = "완만한 상승: EMA/MA20 눌림목 매수 타점"
    elif market_state == "STRONG_DOWN":
        signal = "BEARISH"
        reason = "강한 하락 추세: 인버스 스위칭 또는 현금화"
    elif market_state == "WEAK_DOWN":
        signal = "NEUTRAL"
        reason = "완만한 하락: 신규 진입 자제 및 관망"
    elif market_state == "HIGH_VOLATILITY":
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

    return {
        "AI_MARKET_STATE": market_state,
        "SIGNAL": signal,
        "IS_LOWEST_ZONE": is_lowest,
        "IS_HIGHEST_ZONE": is_highest,
        "REASON": reason
    }


# =============================================================================
# 3. 🤖 메인 데이터 수집 & 6단계 스위칭 매매 스레드 (`data_thread`)
# =============================================================================

def data_thread():
    df_lev = None
    df_inv = None

    log_to_file("🤖 [데이터 수집 & 6단계 Smart LLM 스위칭 매매 엔진] 가동 시작\n")
    
    # 장 마감 청산 완료 플래그
    is_market_closing_cleared = False 
    
    # LLM 호출 제어를 위한 내부 상태 변수
    last_llm_call_time = 0  # 마지막 LLM 호출 타임스탬프
    last_quant_state = "UNKNOWN"

    while True:
        try:
            now = datetime.now()
            current_time = now.time()
            current_time_str = now.strftime("%H%M")
            today_str = now.strftime("%Y%m%d")

            # -----------------------------------------------------------------
            # 1. 📅 날짜/시간 초기화 & 전일 데이터 로드 (08:50)
            # -----------------------------------------------------------------
            if current_time_str == "0850":
                is_market_closing_cleared = False
                TODAY_TRADE_COUNT = 0
                last_quant_state = "UNKNOWN"
                
                # 🚀 [방법 1] 장 시작 전 전일 분봉 데이터(최근 30개) 미리 확보
                log_to_file("📥 [장전 준비] 09:05 즉시 매매를 위해 전일 분봉 데이터(30개) 사전 워밍업 중...\n")
                try:
                    df_lev = fetch_minutes_only_from_kor(KOR_LEV)
                    df_inv = fetch_minutes_only_from_kor(KOR_INV)
                    if df_lev is not None and not df_lev.empty:
                        log_to_file(f"✅ [워밍업 완료] 레버리지 사전 데이터 {len(df_lev)}개 로드 완료\n")
                except Exception as warm_e:
                    log_to_file(f"⚠️ [사전 데이터 로드 예외] {warm_e}\n")

            # -----------------------------------------------------------------
            # 2. 🌙 평일 장중 외 시간 대기 ("0900" <= time < "1530")
            # -----------------------------------------------------------------
            is_weekday = now.weekday() < 5
            is_market_hours = dtime(9, 0) <= current_time < dtime(15, 30)

            if not FORCE_RUN_OUTSIDE_MARKET and not (is_weekday and is_market_hours):
                log_to_file("🌙 장외 시간 - 대기중(data_thread)\n")
                time.sleep(300)  # 5분 대기
                continue

            # -----------------------------------------------------------------
            # 3. ⏱️ 장 초반 가드 플래그 체크 (09:00 ~ 09:05)
            # -----------------------------------------------------------------
            is_early_guard = dtime(9, 0) <= current_time < dtime(9, 5)
            if is_early_guard:
                log_to_file("⏱️ [장 초반 가드] 시세 수집 및 차트 분석 중 (신규 주문은 09:05 이후 집행)\n")

            # -----------------------------------------------------------------
            # 4. ⚙️ 구글 시트 설정 로드 & 시세 데이터 누적 (레버리지 / 인버스)
            # -----------------------------------------------------------------
            load_config_from_google_sheet()
            log_to_file("⚙️ [data_thread] 1분 주기 수집 및 6단계 Quant 감시 중...\n")

            # 레버리지 수집 및 데이터 병합/누적
            new_lev = fetch_minutes_only_from_kor(KOR_LEV)
            if new_lev is not None and not new_lev.empty:
                if df_lev is not None and not df_lev.empty:
                    df_lev = pd.concat([df_lev, new_lev]).drop_duplicates().reset_index(drop=True)
                else:
                    df_lev = new_lev
                
                sync_df_to_google_sheet(df_lev)
                log_minute_bar_to_db(KOR_LEV, df_lev)

            time.sleep(1)

            # 인버스 수집 및 데이터 병합/누적
            new_inv = fetch_minutes_only_from_kor(KOR_INV)
            if new_inv is not None and not new_inv.empty:
                if df_inv is not None and not df_inv.empty:
                    df_inv = pd.concat([df_inv, new_inv]).drop_duplicates().reset_index(drop=True)
                else:
                    df_inv = new_inv
                    
                log_minute_bar_to_db(KOR_INV, df_inv)

            # 엔진 작동 중단 체크
            if not IS_ENGINE_RUNNING:
                time.sleep(10)
                continue

            # -----------------------------------------------------------------
            # 5. 🚨 장 마감 동시호가 청산 타임가드 (15:20 / 15:28 ~ 15:30)
            # -----------------------------------------------------------------
            if current_time_str == "1520":
                log_to_file("⏱️ [장 마감 타임가드] 동시호가 진입 전 당일 포지션 전량 청산을 시작합니다.\n")
                send_telegram_message("⏱️ <b>[장 마감 타임가드]</b> 동시호가 진입 전 당일 포지션 전량 청산을 시작합니다.\n")

            if "1528" <= current_time_str < "1530" and not is_market_closing_cleared:
                total_eval, cash, holdings = account_balance()
                for target_ticker in [KOR_LEV, KOR_INV]:
                    if target_ticker in holdings:
                        qty_to_sell = holdings[target_ticker].get("qty", 0)
                        pname = holdings[target_ticker].get("pname", target_ticker)
                        if qty_to_sell > 0:
                            old_cash = cash
                            if execute_order(target_ticker, "SELL", qty_to_sell):
                                total_eval, cash, holdings = wait_for_cash(old_cash)
                                send_telegram_message(f"⭕ <b>장마감 강제 청산 완료:</b> {pname} {qty_to_sell}주 매도 완료")
                
                is_market_closing_cleared = True
                time.sleep(60)
                continue

            # =================================================================
            # 🎛️ 6. [6단계 Master Quant 감시 & Smart LLM Trigger 구역]
            # =================================================================
            if df_lev is None or df_lev.empty:
                time.sleep(60)
                continue

            # A. 6단계 퀀트 엔진으로 매분 장세 정밀 파악
            quant_result = master_quant_engine(df_lev)
            current_quant_state = quant_result.get("AI_MARKET_STATE", "RANGE")
            
            # B. LLM 호출 트리거 조건 체크
            is_first_today = (LIVE_CONFIG.get("LAST_CALL_DATE") != today_str)
            is_state_changed = (last_quant_state != "UNKNOWN" and current_quant_state != last_quant_state)
            is_extreme_zone = bool(quant_result.get("IS_LOWEST_ZONE", False)) or bool(quant_result.get("IS_HIGHEST_ZONE", False))
            time_since_last_call = time.time() - last_llm_call_time
            is_hourly_refresh = (time_since_last_call >= 3600)  # 최소 1시간 경과 시 정기 업데이트

            should_call_llm = (
                GEMINI_ENABLED and 
                GEMINI_AUTO_SYNC_ENABLED and 
                (is_first_today or is_state_changed or is_extreme_zone or is_hourly_refresh)
            )

            # C. 상태 변화/트리거 발생 시 백그라운드 스레드로 LLM 가동! ⚡
            if should_call_llm:
                log_msg = f"💡 [LLM Trigger 감지] 이유: (첫분석:{is_first_today} / 상태변화[{last_quant_state}->{current_quant_state}]:{is_state_changed} / 극단구간:{is_extreme_zone} / 1시간경과:{is_hourly_refresh}) -> 제미나이 비동기 분석 요청!"
                log_to_file(log_msg)
                
                threading.Thread(target=data_and_ai_job, daemon=True).start()
                
                last_llm_call_time = time.time()
                LIVE_CONFIG["LAST_CALL_DATE"] = today_str
                LIVE_CONFIG["IS_ANALYSIS_DONE"] = True
            
            # 퀀트 상태 기록 업데이트
            last_quant_state = current_quant_state

            # =================================================================
            # 🤖 7. [6단계 AI/Quant + 가변 지지선 기반 스위칭 집행 구역]
            # =================================================================
            # ⏱️ 장 초반 5분 동안은 신규 주문 차단
            if is_early_guard:
                log_to_file("⏱️ [장 초반 가드] 09:05 이전 신규 주문 집행 보류 중...\n")
                time.sleep(60)
                continue

            ai_direction = LIVE_CONFIG.get("AI_TREND_DIRECTION", "HOLD")
            ai_status = LIVE_CONFIG.get("AI_MARKET_STATE", current_quant_state)
            raw_confidence = LIVE_CONFIG.get("CONFIDENCE_SCORE", None)
            ai_confidence = float(raw_confidence) if raw_confidence is not None else 0.0

            # pop()을 사용해 일회성 천장/바닥 플래그 소진 (연속 발동 방지)
            is_lowest_zone = bool(LIVE_CONFIG.pop("IS_LOWEST_ZONE", False))
            is_highest_zone = bool(LIVE_CONFIG.pop("IS_HIGHEST_ZONE", False))

            current_position = LIVE_CONFIG.get("CURRENT_POSITION", "NONE") 

            # Gemini가 설정해둔 실시간 지지선 / 저항선
            support_price = float(LIVE_CONFIG.get("SUPPORT_PRICE", 0))
            resistance_price = float(LIVE_CONFIG.get("RESISTANCE_PRICE", 0))

            # 레버리지 기준 종가 확인
            close_col = next((col for col in ['close', 'Close', '종가', 'CLOSE', 'current', 'stck_prpr'] if col in df_lev.columns), None)
            current_close = float(df_lev[close_col].iloc[-1]) if close_col else 0.0

            # -------------------------------------------------------------
            # 🛡️ [가드레일 1] 단기 연속 하락 추세(급락장) 계산
            # -------------------------------------------------------------
            is_falling_trend = False
            if len(df_lev) >= 5 and close_col:
                try:
                    recent_closes = df_lev[close_col].tail(5).astype(float)
                    ma5 = recent_closes.mean()
                    if current_close < ma5 and current_close < recent_closes.iloc[-2]:
                        is_falling_trend = True
                except Exception as e:
                    log_to_file(f"⚠️ [추세 가드 계산 예외] {e}\n")

            # -------------------------------------------------------------
            # 🚨 [가드레일 2] 가변 지지선/저항선 이탈 감지 (속임수 방지: 2연속 봉)
            # -------------------------------------------------------------
            is_support_broken = False
            if close_col and len(df_lev) >= 2:
                prev_close = float(df_lev[close_col].iloc[-2])

                # 1) 레버리지 보유 중 지지선 붕괴 체크
                if current_position == "BULLISH" and support_price > 0:
                    if current_close < support_price and prev_close < support_price:
                        is_support_broken = True
                        msg = f"🚨 [기술적 이탈 감지] 레버리지 종가({current_close:.0f})가 지지선({support_price:.0f})을 2연속 하회!"
                        log_to_file(msg); log_to_sheet_col(COL16, msg)

                # 2) 인버스 보유 중 저항선 돌파(손실) 체크
                elif current_position == "BEARISH" and resistance_price > 0:
                    if current_close > resistance_price and prev_close > resistance_price:
                        is_support_broken = True
                        msg = f"🚨 [기술적 이탈 감지] 레버리지 종가({current_close:.0f})가 저항선({resistance_price:.0f})을 2연속 상회!"
                        log_to_file(msg); log_to_sheet_col(COL16, msg)

            # -------------------------------------------------------------
            # [제어 0] 🛡️ 고변동성 위험 장세 (HIGH_VOLATILITY) - 신규 매수 차단
            # -------------------------------------------------------------
            if current_quant_state == "HIGH_VOLATILITY":
                msg = "🚨 [HIGH_VOLATILITY 경보] 이상 고변동성 장세 감지! 신규 진입 및 스위칭 차단."
                log_to_file(msg); log_to_sheet_col(COL16, msg)

            # -------------------------------------------------------------
            # [제어 1] 📉 핵심 지지선/저항선 이탈 시 대응
            # -------------------------------------------------------------
            elif is_support_broken:
                # 지지선도 깨지고 AI/퀀트도 하락 방향이면 -> 즉시 인버스 스위칭
                if ai_direction == "BEARISH" or current_quant_state in ["WEAK_DOWN", "STRONG_DOWN"]:
                    msg = "💥 [기술적+논리적 일치] 지지선 이탈 및 AI 하락 신호! 인버스(BEARISH) 스위칭 집행."
                    log_to_file(msg); log_to_sheet_col(COL16, msg)
                    execute_decision("BEARISH")
                else:
                    # 지지선은 깨졌으나 AI가 아직 BULLISH인 경우 -> 리스크 관리를 위해 관망(HOLD) 청산
                    msg = "⚠️ [경고] Gemini는 BULLISH이나 지지선이 붕괴되었습니다. 리스크 관리를 위해 우선 청산(HOLD) 집행."
                    log_to_file(msg); log_to_sheet_col(COL16, msg)
                    execute_decision("HOLD")

            # -------------------------------------------------------------
            # [제어 2] 🚨 박스권 극단 구간 스위칭
            # -------------------------------------------------------------
            elif is_lowest_zone:
                if ai_status in ["RANGE", "WEAK_UP"]:
                    if ai_direction == "BULLISH":
                        if is_falling_trend:
                            msg = "🛑 [진입 차단] 바닥권 감지 및 AI BULLISH 상태이나, 단기 급락 중이므로 매수를 차단합니다."
                            log_to_file(msg); log_to_sheet_col(COL16, msg)
                        elif current_position != "BULLISH":
                            msg = "📉 [Smart Signal] 박스권 바닥 및 AI BULLISH 일치! 레버리지(BULLISH) 스위칭 집행"
                            log_to_file(msg); log_to_sheet_col(COL16, msg)
                            execute_decision("BULLISH")
                        else:
                            msg = "📉 [Smart Signal] 바닥권 감지되었으나 이미 레버리지 보유 중 (스킵)\n"
                            log_to_file(msg); log_to_sheet_col(COL16, msg)
                    else:
                        msg = f"📉 [Smart Signal] 바닥권 감지되었으나 AI 판단({ai_direction})이 BULLISH가 아니므로 스위칭 보류\n"
                        log_to_file(msg); log_to_sheet_col(COL16, msg)
                else:
                    msg = f"📉 [Smart Signal] 바닥권 감지되었으나 추세장({ai_status})이므로 역매매 보류\n"
                    log_to_file(msg); log_to_sheet_col(COL16, msg)

            elif is_highest_zone:
                if ai_status in ["RANGE", "WEAK_DOWN"]:
                    if ai_direction == "BEARISH":
                        if current_position != "BEARISH":
                            msg = "📈 [Smart Signal] 박스권 천장 및 AI BEARISH 일치! 인버스(BEARISH) 스위칭 집행."
                            log_to_file(msg); log_to_sheet_col(COL16, msg)
                            execute_decision("BEARISH")
                        else:
                            msg = "📈 [Smart Signal] 천장권 감지되었으나 이미 인버스 보유 중 (스킵)\n"
                            log_to_file(msg); log_to_sheet_col(COL16, msg)
                    else:
                        msg = f"📈 [Smart Signal] 천장권 감지되었으나 AI 판단({ai_direction})이 BEARISH가 아니므로 스위칭 보류\n"
                        log_to_file(msg); log_to_sheet_col(COL16, msg)
                else:
                    msg = f"📈 [Smart Signal] 천장권 감지되었으나 추세장({ai_status})이므로 역매매 보류\n"
                    log_to_file(msg); log_to_sheet_col(COL16, msg)

            # -------------------------------------------------------------
            # [제어 3] ⚠️ 확신도 부족 제한 (75% 미만)
            # -------------------------------------------------------------
            elif ai_confidence < 75:
                msg = f"⚠️ [Smart Signal] 확신도 부족 ({ai_confidence}% < 75%). 기존 포지션({current_position}) 유지."
                log_to_file(msg); log_to_sheet_col(COL16, msg)

            # -------------------------------------------------------------
            # [제어 4] 🟢 관망 / 중립 / 하락 관망
            # -------------------------------------------------------------
            elif ai_direction in ["HOLD", "NEUTRAL"] or current_quant_state == "WEAK_DOWN":
                msg = f"💤 [Smart Signal] 장세({current_quant_state}) 및 AI 판단({ai_direction}). 기존 포지션({current_position}) 유지"
                log_to_file(msg); log_to_sheet_col(COL16, msg)

            # -------------------------------------------------------------
            # [제어 5] 🔄 일반 추세에 따른 포지션 스위칭
            # -------------------------------------------------------------
            else:
                if ai_direction == "BULLISH" and is_falling_trend:
                    msg = "🛑 [진입 차단] AI 판단은 BULLISH이나 단기 급락 중이므로 추격 매수를 차단합니다."
                    log_to_file(msg); log_to_sheet_col(COL16, msg)
                elif ai_direction != current_position:
                    msg = f"🔄 [Smart Signal] 시장 상태({current_quant_state}) 및 AI 판단({ai_direction})에 따른 포지션 스위칭 집행"
                    log_to_file(msg); log_to_sheet_col(COL16, msg)
                    execute_decision(ai_direction)
                else:
                    msg = f"✅ [Smart Signal] AI 판단({ai_direction})과 현재 포지션 일치. 유지"
                    log_to_file(msg); log_to_sheet_col(COL16, msg)

            # 다음 1분 주기 수집 대기
            time.sleep(60)

        except Exception as e:
            log_to_file(f"❌ [data_thread 예외] {e}\n{traceback.format_exc()}\n")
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
            total_eval, cash, holdings = account_balance()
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
                    success_sell = execute_order(KOR_LEV, 'SELL', holdings[KOR_LEV]['qty'])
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
                        success_sell = execute_order(KOR_INV, 'SELL', holdings[KOR_INV]['qty'])
                        if success_sell:
                            send_telegram_message(f"🎯 <b>[목표 익절]</b> KODEX 인버스 목표 수익 도달 ({return_inv*100:.2f}%) -> 즉시 청산")
                            log_to_sheet_col(COL16, f"🎯 [익절] 인버스 {return_inv*100:.2f}% 수익 청산")
                            LAST_SIGNAL_TIME = datetime.now()
                            log_trade_event_to_db(KOR_INV, "SELL", holdings[KOR_INV]['qty'], current_price_inv, "TARGET_PROFIT_CLEAR")
                            total_eval, cash, holdings = wait_for_cash(cash)

        # =====================================================================
        # 🛡️ 손절/보존 감시 엔진 (트레일링 스탑 / AI 스탑 / 하드 스탑)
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

            # -----------------------------------------------------------------
            # 🚨 [보호 로직 1] 트레일링 스탑 (수익 보존용 - 기존 유지)
            # -----------------------------------------------------------------
            trail = LIVE_CONFIG["TRAILING_STOP_PERCENT"]
            if peak_return >= LIVE_CONFIG["TRAILING_START_PERCENT"]:
                if current_return > 0 and current_return <= (peak_return - trail):
                    log_to_file(f"🚨 트레일링 스탑 {holding_info['pname']} 최고:{peak_return:.2f}% 현재:{current_return:.2f}% 허용={trail:.2f}%")
                    old_cash = cash
                    success = execute_order(ticker, "SELL", qty)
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

            # -----------------------------------------------------------------
            # 🤖 [보호 로직 2] 손절 기준선 계산 (AI 지지선 vs 고정 하드 스탑)
            # -----------------------------------------------------------------
            # -----------------------------------------------------------------
            # 🤖 [보호 로직 2] 손절 기준선 계산 (AI 지지선 vs 고정 하드 스탑)
            # -----------------------------------------------------------------
            # ① 기본 값: 고정 하드 스탑 설정 (시트에서 2가 들어와도 -2.0으로 안전 변환)
            fixed_hard_stop = -abs(float(LIVE_CONFIG.get('HARD_STOP_PERCENT', 2.0)))

            # 적용할 최종 손절선 초기화 (기본값 = 고정 하드 스탑)
            final_stop_th = fixed_hard_stop
            stop_reason_tag = f"FIXED_HARD_STOP({fixed_hard_stop:.2f}%)"

            # ② AI 동적 지지선 손절 계산 (AI 스탑)
            try:
                ai_support_pct = float(LIVE_CONFIG.get('SUPPORT_PCT', 0.0))  # AI가 산출한 지지선 % (예: -0.80)

                if ai_support_pct < 0:
                    # 💡 엔진 상태(TREND vs RANGE)에 따른 동적 노이즈 버퍼 할당
                    engine_mode = LIVE_CONFIG.get("MARKET_STATE", CURRENT_AI_STATE)

                    if engine_mode == "TREND":
                        BUFFER_PCT = 1.00  # 📈 추세장: 스탑헌팅 방지용 넓은 버퍼 (1.0%)
                    elif engine_mode == "RANGE":
                        BUFFER_PCT = 0.20  # 🌀 횡보장: 즉시 칼손절용 타이트한 버퍼 (0.2%)
                    else:
                        BUFFER_PCT = 0.50  # 기본값

                    # AI 손절 기준가 = 지지선 - 엔진별 버퍼
                    ai_stop_th = ai_support_pct - BUFFER_PCT

                    # AI 손절선이 고정 하드 스탑보다 위에 있다면(손실 폭이 더 적다면) AI 손절선 적용
                    if ai_stop_th > fixed_hard_stop:
                        final_stop_th = ai_stop_th
                        stop_reason_tag = f"AI_SUPPORT({ai_support_pct:.2f}%)-BUF({BUFFER_PCT:.2f}%)"
                    else:
                        # AI 지지선+버퍼가 하드 스탑(-2%)보다 낮으면, 2% 하드 스탑으로 캡(Cap) 씌움
                        final_stop_th = fixed_hard_stop
                        stop_reason_tag = f"HARD_STOP_CAPPED(AI calculated {ai_stop_th:.2f}%)"

            except Exception as e:
                # LIVE_CONFIG 파싱 에러 등에 대한 예외 처리
                final_stop_th = fixed_hard_stop
                stop_reason_tag = f"FIXED_HARD_STOP_FALLBACK(Error: {e})"
            #

            # 최종 적용된 손절 기준선을 메모리에 저장
            LIVE_CONFIG['APPLIED_HARD_STOP'] = final_stop_th

            # 목표 손절 금액(원) 계산
            target_stop_price = int(pprice * (1 + (final_stop_th / 100.0)))

            # 구글 시트 J컬럼(COL10)에 실시간 목표 손절가 기록
            log_to_sheet_col(COL10, f"{target_stop_price:,}원 ({final_stop_th:.2f}%)")

            # 실시간 손절 감시 디버그 로그
            log_msg = (
                f"⚠️ 손절 감시 [{holding_info['pname']}] "
                f"현재가: {current_price:,}원({current_return:.2f}%) | "
                f"목표 손절가: {target_stop_price:,}원 ({final_stop_th:.2f}%, 방식: {stop_reason_tag})"
            )
            log_to_file(log_msg)
            log_to_sheet_col(COL16, log_msg)

            # -----------------------------------------------------------------
            # 💥 [손절 집행] 현재 수익률이 결정된 손절선(final_stop_th) 이탈 시 청산
            # -----------------------------------------------------------------
            if current_return <= final_stop_th:
                log_to_file(f"⚠️ 스탑 로스 발동({stop_reason_tag}) {holding_info['pname']} 전량 손절 (현재수익률: {current_return:.4f}% <= 기준: {final_stop_th:.4f}%)")
                old_cash = cash
                success = execute_order(ticker, "SELL", qty)
                if success:
                    state_changed = True
                    state["PEAK_RETURN"].pop(ticker, None)  # 매도 완료 시 최고수익률 기록 초기화
                    total_eval, cash, holdings = wait_for_cash(old_cash)
                    
                    # DB 기록
                    log_trade_event_to_db(ticker, "SELL", qty, current_price, f"STOP_LOSS({stop_reason_tag}, 기준:{final_stop_th:.2f}%, 현재:{current_return:.2f}%)")

                    # 텔레그램 알림 전송 (손절 원인 태그 포함: AI_SUPPORT_LINE 또는 FIXED_HARD_STOP)
                    send_telegram_message(
                        f"⚠️ <b>손절 청산 발동 ({stop_reason_tag})</b>\n"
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
            if not FORCE_RUN_OUTSIDE_MARKET and (now.weekday() >= 5 or not ("0900" <= current_time_str < "1530")):
                log_to_file("🌙 장외 시간 - 대기중(stop_loss_thread)\n")
                time.sleep(60)
                continue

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
        time.sleep(0.5)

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
# def check_pullback_entry(df, th_buy=0.14):
#     """
#     [해결 방법 1] 고점 추격 매수를 방지하고 눌림목 후 재상승 시점에 진입
#     패턴 조건:
#       1. 기본 추세: 최근 OLS 기울기가 설정된 임계치(th_buy) 이상 유지 중 (상승 추세)
#       2. 눌림목(조정): 최근 2~3분 이내에 가격 조정(1~2분 음봉/하락) 발생
#       3. 재상승 전환: 
#          - 현재 1분봉이 양봉(종가 > 시가)
#          - 직전 봉 대비 가격이 반등(current_price > prev_price)
#          - 최근 최고점 대비 적절히 눌린 상태 (고점 대비 0.05%~0.5% 아래)
#     """
#     if df is None or len(df) < 6:
#         return False, "데이터 부족"

#     prices = df['stck_prpr'].tail(6).values
    
#     # 1. 시가/종가 정보 파싱 (한투 분봉 output2 포맷)
#     # stck_oprc가 없을 경우 이전 종가를 시가 대용으로 사용
#     if 'stck_oprc' in df.columns:
#         opens = df['stck_oprc'].tail(6).values
#     else:
#         opens = np.roll(prices, 1)
#         opens[0] = prices[0]

#     current_price = prices[-1]
#     prev_price = prices[-2]
    
#     # 2. 최근 5분간의 최고가 및 눌림 폭 확인
#     recent_high = np.max(prices[:-1]) # 현재 봉을 제외한 최근 5분 최고가
#     pullback_pct = (recent_high - current_price) / recent_high * 100.0

#     # 3. 최근 2~3분 내에 눌림(조정) 흔적이 있었는지 확인
#     # (직전 2분 중 최소 1번 이상 음봉이거나 가격 하락이 존재)
#     had_pullback = (prices[-2] < prices[-3]) or (prices[-3] < prices[-4]) or (prices[-2] < opens[-2])

#     # 4. 현재 봉에서 재상승(Turnaround)으로 전환되었는지 확인
#     is_rebounding = (current_price > prev_price) and (current_price >= opens[-1])

#     # 5. 고점 대비 과도한 폭락이 아닌 '적정 눌림' 범위에 있는지 확인 (0.05% ~ 0.5% 눌림)
#     is_valid_pullback_zone = 0.03 <= pullback_pct <= 0.60

#     # 종합 판단
#     if had_pullback and is_rebounding and is_valid_pullback_zone:
#         reason = f"눌림목 반등 성공 (최고가:{recent_high} -> 눌림:{pullback_pct:.2f}% -> 재상승 전환)"
#         return True, reason
        
#     return False, f"눌림목 미성립 (HadPullback:{had_pullback}, Rebounding:{is_rebounding}, PullbackPct:{pullback_pct:.2f}%)"

# ==============================================================================
# 🧠 ***[알고리즘 엔진] analyze_slope_trend_strategy (눌림목 매수 적용 버전)
# ==============================================================================
# LAST_DECISION_SIGNAL = "NEUTRAL"
# LAST_SIGNAL_TIME = datetime.now()
# PENDING_SIGNAL = None
# PENDING_TIME = None

# def calculate_slope_and_accel(df, column='stck_prpr', window=5):
#     """현재 기울기(slope_now), 직전 기울기(slope_prev), 가속도(accel)를 반환"""
#     if df is None or len(df) < (window + 1):
#         return 0.0, 0.0, 0.0, 0.0  # slope_now, slope_prev, accel, r2

#     # 1. 직전 윈도우 (window+1 전부터 1 전까지)
#     y_prev = pd.to_numeric(df[column].iloc[-(window+1):-1], errors="coerce").dropna().values
#     # 2. 현재 윈도우 (최근 window개)
#     y_now = pd.to_numeric(df[column].tail(window), errors="coerce").dropna().values

#     if len(y_now) < window or len(y_prev) < window:
#         return 0.0, 0.0, 0.0, 0.0

#     x = np.arange(window)
    
#     # 기울기 계산
#     slope_now, _, r_val, _, _ = stats.linregress(x, y_now)
#     slope_prev, _, _, _, _ = stats.linregress(x, y_prev)

#     # 퍼센트 스케일링
#     curr_price = y_now[-1]
#     scaled_now = (slope_now / curr_price) * 100 if curr_price > 0 else 0.0
#     scaled_prev = (slope_prev / curr_price) * 100 if curr_price > 0 else 0.0
    
#     # 가속도(Accel) 계산
#     accel = scaled_now - scaled_prev
#     r2 = r_val**2

#     return scaled_now, scaled_prev, accel, r2

            
# ==============================================================================
# 프로그램 시작 시점에 현재 시간을 기록
# start_time = time.time()

# 매수 로직이 실행되는 곳 바로 위에 배치
# def check_stabilization():
#     if (time.time() - start_time) < 60 :  # 60초 = 1분
#         print("********************시스템 안정화 대기 중: 매수 로직을 건너뜁니다.")
#         return False
#     return True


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
        
        # TRADING 시트의 2행(헤더 바로 아래)에 SETTING 상태 기록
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

# ==============================================================================
# 🔍 
# def fetch_minutes_only_from_kor(ticker):
# ==============================================================================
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
# 🔍 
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

# ==============================================================================
# 🧠 제미나이 마켓 분석 전략 엔진
# build_quant_sensor_report
# called by request_gemini_market_analysis
# ==============================================================================
def build_quant_sensor_report(df_lev, window=12, hull_length=55):
    """
    [1단계: 퀀트 센서 리포트 생성기]
    Slope, R², Hull Suite, Bollinger, RSI 지표를 연산하여
    제미나이 AI가 이해하기 쉬운 텍스트 리포트 형태로 포맷팅합니다.
    """
    if df_lev is None or len(df_lev) < max(window, hull_length):
        return None, "데이터 부족으로 퀀트 센서 측정 불가"

    price_col = None
    for col in ["stck_prpr", "price", "close", "stck_clpr"]:
        if col in df_lev.columns:
            price_col = col
            break

    if not price_col:
        return None, "가격 컬럼 누락"

    try:
        series = df_lev[price_col].astype(float)
        curr_price = float(series.iloc[-1])

        # 1. Slope & R² 계산 (추세 및 장세 강도)
        slope, r2 = calculate_slope_and_r2(df_lev, column=price_col, window=window)
        safe_r2 = 0.5 if np.isnan(r2) else r2

        # 2. Hull Suite 지표 계산
        hma_series = calculate_hma(series, hull_length).dropna()
        if len(hma_series) >= 2:
            curr_hma = float(hma_series.iloc[-1])
            prev_hma = float(hma_series.iloc[-2])
            is_hull_up = curr_hma > prev_hma
            is_price_above = curr_price > curr_hma
            hull_status = "BULLISH (상승)" if (is_hull_up and is_price_above) else \
                          "BEARISH (하락)" if (not is_hull_up and not is_price_above) else "NEUTRAL (혼조)"
        else:
            hull_status = "UNKNOWN"

        # 3. 볼린저 밴드 & RSI 계산 (횡보장/과매수/과매도)
        rsi_val = float(calculate_rsi(series, period=14).iloc[-1]) if len(series) >= 15 else 50.0
        
        # 볼린저 밴드 (20, 2)
        ma20 = series.rolling(20).mean().iloc[-1]
        std20 = series.rolling(20).std().iloc[-1]
        bb_upper = ma20 + (2.0 * std20)
        bb_lower = ma20 - (2.0 * std20)
        bb_pos_pct = round(((curr_price - bb_lower) / (bb_upper - bb_lower + 1e-8)) * 100, 1)

        # 4. 고점/저점 위치 (% 계산)
        recent_df = df_lev.tail(window)
        high_price = float(recent_df["stck_hgpr"].max()) if "stck_hgpr" in recent_df.columns else float(recent_df[price_col].max())
        low_price = float(recent_df["stck_lwpr"].min()) if "stck_lwpr" in recent_df.columns else float(recent_df[price_col].min())

        support_pct = round(((low_price - curr_price) / curr_price) * 100, 2)
        resistance_pct = round(((high_price - curr_price) / curr_price) * 100, 2)

        # 퀀트 요약 리포트 문자열 생성
        market_type_str = "추세장 (Trend)" if safe_r2 >= 0.55 else "횡보장 (Range)"
        
        report_text = f"""
[실시간 퀀트 센서 종합 측정 데이터]
- 현재가: {curr_price:,.0f}원
- 결정계수(R²): {safe_r2:.3f} -> 현재 판단 장세: [{market_type_str}] (기준치: 0.55)
- 기울기(Slope): {slope:.4f}
- Hull Suite 신호: {hull_status}
- RSI(14): {rsi_val:.1f} (30 이하: 과매도, 70 이상: 과매수)
- 볼린저 밴드 내 위치: {bb_pos_pct}% (0%=하단, 50%=중앙, 100%=상단)
- 단기 지원선(최저가 대비): {support_pct}% / 저항선(최고가 대비): +{resistance_pct}%
"""
        meta_data = {
            "support_pct": support_pct,
            "resistance_pct": resistance_pct,
            "r2": safe_r2,
            "curr_price": curr_price
        }
        return meta_data, report_text

    except Exception as e:
        log_to_file(f"❌ [퀀트 센서 리포트 생성 에러]: {e}")
        return None, f"퀀트 센서 연산 오류: {e}"
    
        
import json
import re
import traceback
# ==============================================================================
# 🧠 제미나이 마켓 분석 전략 엔진
# request_gemini_market_analysis - data_and_ai_job - gemini_thread
# ==============================================================================
def request_gemini_market_analysis(df_lev, kor_data_to_text="", usa_data_to_text=""):
    """
    [제미나이 최상위 의사결정 파이프라인]
    1. 퀀트 센서 측정 리포트(Slope, R², Hull, RSI, BB)를 생성합니다.
    2. 미국 증시 지표(FINANCE_SHEET) 및 국내 시계열(TRADE_SHEET)과 통합하여 제미나이에 주입합니다.
    3. 네트워크 장애 또는 API 오류 발생 시 백업 퀀트 로직(analyze_market_with_slope)으로 자동 대체됩니다.
    """
    # 1. 퀀트 센서 데이터 측정
    meta_data, quant_report = build_quant_sensor_report(df_lev)
    
    # 연산 실패 시 백업 퀀트 엔진 즉시 가동
    if not meta_data:
        log_to_file("⚠️ 퀀트 센서 측정 실패 -> 백업 퀀트 엔진으로 전환")
        return analyze_market_with_slope(df_lev)

    # 2. 제미나이 주입용 프롬프트 작성 (문자열 튜플 결합 방식)
    prompt = (
        "당신은 대한민국 대표 ETF(KODEX 200 / KODEX 레버리지 / KODEX 인버스 등) 자동매매 시스템을 위한 최상위 퀀트 전략 생성 AI입니다.\n"
        "장세가 횡보 박스권(RANGE)인지, 추세장인지를 정밀하게 판단하여 리스크를 극도로 통제하고, "
        "AI_TREND_DIRECTION을 'BULLISH', 'BEARISH', 'NEUTRAL' 중 하나로 정확히 판별해야 합니다.\n\n"

        "[제공되는 입력 데이터 설명]\n"
        "1. QUANT_SENSOR_REPORT: 퀀트 엔진이 실시간 연산한 핵심 기술적 지표(R², Slope, Hull Suite, RSI, 볼린저 밴드 위치 등) 종합 센서 측정 데이터입니다.\n"
        "2. TRADE_SHEET: 최근 1분봉 시계열 데이터 및 계좌 현황입니다. 가격 등락, 이평선 돌파 여부, 거래량 급증/급감 패턴, 현재가 위치를 시각적 차트 및 손익 관점으로 해석하십시오.\n"
        "3. FINANCE_SHEET: 전일 마감된 미국 뉴욕 증시 주요 지표(SPY, QQQ, VIXY, TLT, USO, USDKRW, NVDA, SOXX, SMH, MU, DRAM, SAMSUNG, EWY, KOSPI 등)로, 글로벌 수급의 선행 모멘텀 방향성을 판별합니다.\n\n"

        "=================================================\n"
        "[분석 대상 데이터 1: QUANT_SENSOR_REPORT (실시간 기술적 지표 리포트)]\n"
        f"{quant_report}\n"
        "[분석 대상 데이터 2: TRADE_SHEET (국내 1분봉 및 계좌)]\n"
        f"{kor_data_to_text}\n"
        "[분석 대상 데이터 3: FINANCE_SHEET (전일 미국 증시 및 글로벌 지표)]\n"
        f"{usa_data_to_text}\n"
        "=================================================\n\n"

        "# ------------------------------------------------------------------\n"
        "# ★ [핵심 필터 1] 미국 시장 4대 섹터 및 MEMORY_CYCLE 선행 분석 규칙\n"
        "# ------------------------------------------------------------------\n"
        "AI는 미국 시장을 하나의 통으로 해석하지 않고, 아래 4개 섹터를 각각 독립적으로 우선 평가합니다.\n\n"

        "① 거시경제 (MACRO): SPY, QQQ, VIXY, TLT, USO, USDKRW를 통해 위험자산 선호도 [Risk On | Neutral | Risk Off] 판단\n"
        "   - [USO: United States Oil Fund] 밤사이 지정학적 속보 발발 시 갭상승/갭하락 유의. 유가 급등은 위험자산에 부정적 신호입니다.\n\n"

        "② AI 반도체 섹터 (AI CHIP): NVDA, SOXX, SMH를 통해 AI GPU/빅테크 심리 [Strong Bullish | Bullish | Neutral | Bearish] 판단\n\n"

        "③ 메모리 반도체 섹터 (MEMORY CHIP) ★★★★★ [핵심 가이드라인]:\n"
        "   - [1단계: 메모리 사이클 정의] 단기 등락에 휩쓸리지 않도록 먼저 MEMORY_CYCLE을 엄격히 정의합니다.\n"
        "     * RECOVERY (회복기) / EXPANSION (확장기) / PEAK (정점) / CONTRACTION (수축기) / UNKNOWN 중 엄격히 택 1\n"
        "     * 예시: MU +4%, DRAM +8%, 삼성전자 +3% 등 동반 강세 시 -> EXPANSION\n"
        "     * 예시: MU -5%, DRAM -7%, 삼성전자 -4% 등 동반 약세 시 -> CONTRACTION\n\n"

        "   - [2단계: 메모리 업황 절대 우선 법칙] ★★★★★\n"
        "     * SOXX의 방향만으로 한국 반도체 ETF의 방향을 결정하지 않습니다.\n"
        "     * MU, DRAM, SAMSUNG이 동일 방향이라면, 메모리 업황을 SOXX보다 우선적으로 고려합니다.\n"
        "     * 특히 KODEX 200 / 반도체 ETF를 판단할 때는 전세계 메모리 업황의 방향성을 가장 중요한 선행지표로 사용합니다.\n\n"

        "④ 한국 영향도 (KOREA IMPACT): EWY, USDKRW, KOSPI를 이용해 미국장의 한국 전이 파급력 판단\n\n"

        "[최종 판단 계층적 우선순위 (Priority Hierarchy)]\n"
        " 분석 결과를 종합할 때 반드시 아래 순서로 가중치를 부여하십시오:\n"
        " 1순위: 거시경제(MACRO) -> 2순위: 퀀트 센서 지표(R² & Hull Suite) -> 3순위: 메모리 반도체(MEMORY CHIP & CYCLE) -> 4순위: AI 반도체(AI CHIP) -> 5순위: 한국 영향도\n\n"

        "# ------------------------------------------------------------------\n"
        "# 🔥 [핵심 필터 2] 퀀트 센서 연동 및 극단 구간 스위칭 규칙\n"
        "# ------------------------------------------------------------------\n"
        "- 1) 6단계 장세 판별 및 매매 전략 가이드라인:\n"
        "   * HIGH_VOLATILITY (고변동성): 가격 대비 ATR 비율이 급등하거나 폭등/폭락 중인 경우. 신규 진입 차단을 위해 AI_TREND_DIRECTION을 'NEUTRAL'로 설정하십시오.\n"
        "   * STRONG_UP (강한 상승): ADX 25 이상, R² 0.50 이상, Slope 0.04% 초과. 이동평균선 정배열 및 모멘텀을 추종하여 'BULLISH'를 적극 판단하십시오.\n"
        "   * WEAK_UP (완만한 상승): 기울기는 양수이나 ADX나 R²가 다소 부족한 경우. 단기 눌림목(EMA/MA20 근처) 반등 여부를 확인하여 신중하게 'BULLISH' 또는 'NEUTRAL'를 판단하십시오.\n"
        "   * RANGE (박스권 횡보): ADX가 낮고 기울기가 0에 가까운 경우. RSI 및 볼린저 밴드 상/하단 위치를 기준으로 역매매 타점을 잡거나 'NEUTRAL' 위주로 제어하십시오.\n"
        "   * WEAK_DOWN (완만한 하락): 기울기가 음수이며 약한 하락세. 리스크 관리를 위해 'NEUTRAL' 또는 관망을 권장합니다.\n"
        "   * STRONG_DOWN (강한 하락): ADX 25 이상, R² 0.50 이상, Slope -0.04% 미만. 강력한 하락 추세이므로 'BEARISH'(인버스 매수 또는 전량 현금화)로 판단하십시오.\n"

        "- 2) 최고점/과열 구간 (저항선 도달): 현재 주가가 볼린저 밴드 상단(90% 이상) 또는 당일/최근 최고점 근처에 도달하고 Slope만 높을 경우, 휩소일 확률이 높으므로 IS_HIGHEST_ZONE을 true로 설정하고 'BEARISH' 또는 'NEUTRAL' 전환을 적극 검토하십시오.\n"
        "- 3) 최저점/과매도 구간 (지지선 도달): 현재 주가가 볼린저 밴드 하단(10% 이하) 또는 당일/최근 최저점 근처에 도달하고 과매도 반등 가능성이 보인다면, IS_LOWEST_ZONE을 true로 설정하고 'BULLISH' 전환을 적극 검토하십시오.\n"
        "- 4) 지원/저항 비율: 당일 시가 대비 1차 지지선 비율(SUPPORT_PCT)과 저항선 비율(RESISTANCE_PCT)을 산출하여 적용하십시오.\n\n"

        "# ------------------------------------------------------------------\n"
        "# 🚨 [핵심 필터 3] 판단 언행일치 및 상/하방 극단 구간 추격 매매 금지 규칙\n"
        "# ------------------------------------------------------------------\n"
        "- AI_SUMMARY(요약)의 문맥적 뉘앙스와 AI_TREND_DIRECTION(최종 시그널)은 100% 완벽히 일치해야 합니다.\n"
        "- [하방 모순 금지]: 요약문에 '단기 바닥', '반등 시도', '지지선 형성' 등의 표현이 있다면 절대로 'BEARISH' 출력을 내지 마십시오. (NEUTRAL로 지정)\n"
        "- [상방 모순 금지]: 요약문에 '고점 도달', '저항선 부근', '상승 둔화', '밀리는 흐름' 등의 표현이 있다면 절대로 'BULLISH' 출력을 내지 마십시오. (NEUTRAL로 지정)\n"
        "- 방향성이 모호하거나 극단 구간에서 반대 신호가 관찰될 때는 추격 매매를 차단하기 위해 AI_TREND_DIRECTION을 반드시 'NEUTRAL'(관망)로 제시하십시오.\n\n"

        "=================================================\n"
        "[출력 항목 정의 및 제약 범위]\n"
        "1. AI_MARKET_STATE: STRONG_UP, WEAK_UP, RANGE, WEAK_DOWN, STRONG_DOWN, HIGH_VOLATILITY 중 엄격히 택 1\n"
        "2. AI_TREND_DIRECTION: 'BULLISH', 'BEARISH', 'NEUTRAL' 중 엄격히 택 1\n"
        "3. CONFIDENCE_SCORE: AI_TREND_DIRECTION 판단에 대한 확신을 0 ~ 100 사이의 정수(퍼센트)로 기재\n"
        "4. MEMORY_CYCLE: RECOVERY, EXPANSION, PEAK, CONTRACTION, UNKNOWN 중 엄격히 택 1 (메모리 구조적 사이클 판단)\n"
        f"5. SUPPORT_PCT: 당일 시가 대비 1차 지지선 비율 (소수점 둘째 자리 실수, 현재 측정값: {meta_data['support_pct']})\n"
        f"6. RESISTANCE_PCT: 당일 시가 대비 1차 저항선 비율 (소수점 둘째 자리 실수, 현재 측정값: {meta_data['resistance_pct']})\n"
        "7. IS_LOWEST_ZONE: 현재 주가가 당일/최근 최저점 부근(바닥권/지지선)에 도달했는지 여부 (true 또는 false)\n"
        "8. IS_HIGHEST_ZONE: 현재 주가가 당일/최근 최고점 부근(과열/저항선)에 도달했는지 여부 (true 또는 false)\n"
        "9. AI_SUMMARY: 메모리 사이클 상태, 퀀트 지표 종합 판단, 지지/저항선 위치(%)를 포함한 친근한 한국어 경어체 2~3문장 요약\n\n"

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
        f'  "SUPPORT_PCT": {meta_data["support_pct"]},\n'
        f'  "RESISTANCE_PCT": {meta_data["resistance_pct"]},\n'
        '  "IS_LOWEST_ZONE": false,\n'
        '  "IS_HIGHEST_ZONE": false,\n'
        '  "AI_SUMMARY": "R2 수치가 낮아 횡보장으로 판단되며, MU 상승에도 불구하고 보수적 관망(NEUTRAL)을 유지합니다."\n'
        "}\n"
        "```"
    )

    try:
        # 3. 제미나이 API 호출
        response = model.generate_content(prompt)
        raw_text = response.text.strip()

        # 안전한 JSON 추출 (가장 처음 나오는 '{'와 가장 마지막 나오는 '}' 구획 슬라이싱)
        start_idx = raw_text.find('{')
        end_idx = raw_text.rfind('}')
        
        if start_idx != -1 and end_idx != -1:
            json_str = raw_text[start_idx:end_idx + 1]
            result_json = json.loads(json_str)
        else:
            raise ValueError("Gemini 응답에서 JSON 구격을 찾을 수 없습니다.")

        log_to_file(f"🤖 [Gemini AI 판단 완료]: Direction={result_json.get('AI_TREND_DIRECTION')} | Summary={result_json.get('AI_SUMMARY')}")
        return result_json

    except Exception as e:
        log_to_file(f"⚠️ [Gemini API 호출/파싱 실패 -> 백업 퀀트 엔진 가동]: {e}")
        # API 오류/타임아웃 시 시스템 멈춤을 방지하는 백업 퀀트 로직 호출
        return analyze_market_with_slope(df_lev)
    
# ==========================================
# 1. Hull Suite 연산용 보조 함수
# ==========================================
def calculate_wma(series, length):
    """가중 이동평균(WMA) 계산"""
    weights = np.arange(1, length + 1)
    return series.rolling(length).apply(lambda w: np.dot(w, weights) / weights.sum(), raw=True)

def calculate_hma(series, length):
    """Hull Moving Average (HMA) 계산"""
    half_length = int(length / 2)
    sqrt_length = int(np.sqrt(length))
    wma_half = calculate_wma(series, half_length)
    wma_full = calculate_wma(series, length)
    diff = 2 * wma_half - wma_full
    return calculate_wma(diff, sqrt_length)


# ==========================================
# 2. Hull Suite + Slope 융합 메인 함수
# ==========================================
def analyze_market_with_slope(df_lev, window=12, hull_length=55):
    """
    [Gemini API 1:1 대체 완성형 함수 - 안전성 강화 버전]
    Slope + R² + Hull Suite 지표를 내부에서 종합 연산하여 
    Gemini 응답 규격과 100% 동일한 Dictionary를 반환합니다.
    """
    # 1. 예외 기본 반환 구조
    default_response = {
        "AI_MARKET_STATE": "RANGE",
        "AI_TREND_DIRECTION": "NEUTRAL",
        "CONFIDENCE_SCORE": 50,
        "MEMORY_CYCLE": "UNKNOWN",
        "SUPPORT_PCT": -1.50,
        "RESISTANCE_PCT": 1.50,
        "IS_LOWEST_ZONE": False,
        "IS_HIGHEST_ZONE": False,
        "AI_SUMMARY": "데이터 부족 또는 오류로 인해 안전하게 관망(NEUTRAL)을 유지합니다."
    }

    # Hull Suite 연산을 고려해 최소 데이터 개수 체크
    required_len = max(window, hull_length) + 5  # 여유분 +5봉 추가
    if df_lev is None or len(df_lev) < required_len:
        log_to_file(f"⚠️ [Quant 엔진] 데이터 수 부족 (최소 {required_len}개 필요) -> NEUTRAL 반환")
        return default_response

    # 2. 가격 컬럼 자동 판별
    price_col = None
    for col in ["stck_prpr", "price", "close", "stck_clpr"]:
        if col in df_lev.columns:
            price_col = col
            break

    if not price_col:
        log_to_file("❌ [Quant 엔진] 가격 컬럼을 찾을 수 없습니다.")
        return default_response

    try:
        series = df_lev[price_col].astype(float)
        curr_price = float(series.iloc[-1])

        # --------------------------------------------------
        # A. Slope 및 R² 계산
        # --------------------------------------------------
        slope, r2 = calculate_slope_and_r2(df_lev, column=price_col, window=window)

        # --------------------------------------------------
        # B. Hull Suite 지표 계산 (안전한 NaN 제거 및 값 추출)
        # --------------------------------------------------
        hma_series = calculate_hma(series, hull_length).dropna()
        if len(hma_series) < 2:
            return default_response

        curr_hma = float(hma_series.iloc[-1])
        prev_hma = float(hma_series.iloc[-2])

        is_hull_up = curr_hma > prev_hma            # Hull 라인 상승 여부
        is_price_above_hull = curr_price > curr_hma # 현재가가 Hull 라인 위에 있는지 여부

        if is_hull_up and is_price_above_hull:
            hull_signal = "BULLISH"
        elif (not is_hull_up) and (not is_price_above_hull):
            hull_signal = "BEARISH"
        else:
            hull_signal = "NEUTRAL"

        # --------------------------------------------------
        # C. Config 설정값 및 극단 구간(% 비율) 계산
        # --------------------------------------------------
        buy_th  = float(LIVE_CONFIG.get("BUY_SLOPE_THRESHOLD", 0.14))
        sell_th = float(LIVE_CONFIG.get("SELL_SLOPE_THRESHOLD", -0.08))
        r2_th   = float(LIVE_CONFIG.get("R2_THRESHOLD", 0.55))

        recent_df  = df_lev.tail(window)
        high_price = float(recent_df["stck_hgpr"].max()) if "stck_hgpr" in recent_df.columns else float(recent_df[price_col].max())
        low_price  = float(recent_df["stck_lwpr"].min()) if "stck_lwpr" in recent_df.columns else float(recent_df[price_col].min())

        support_pct    = round(((low_price - curr_price) / curr_price) * 100, 2)
        resistance_pct = round(((high_price - curr_price) / curr_price) * 100, 2)

        is_highest_zone = bool((high_price - curr_price) / curr_price < 0.0015)
        is_lowest_zone  = bool((curr_price - low_price) / curr_price < 0.0015)

        # --------------------------------------------------
        # D. 최종 방향성 결합 (Slope + Hull Suite 크로스 검증)
        # --------------------------------------------------
        # 1차 Slope 판단
        raw_slope_signal = "NEUTRAL"
        if slope > buy_th and r2 >= r2_th:
            raw_slope_signal = "BULLISH"
        elif slope < sell_th and r2 >= r2_th:
            raw_slope_signal = "BEARISH"

        # 2차 Hull Suite 필터링 및 극단 구역 필터링
        final_signal = "NEUTRAL"
        
        # 매수: Slope와 Hull 모두 BULLISH일 때 (단, 초강력 추세가 아니면서 고점이면 관망)
        if raw_slope_signal == "BULLISH" and hull_signal == "BULLISH":
            if is_highest_zone and slope < (buy_th * 1.5):
                final_signal = "NEUTRAL" # 상단 저항에 막힐 가능성 방지
            else:
                final_signal = "BULLISH"
                
        # 매도: Slope와 Hull 모두 BEARISH일 때 (단, 초강력 하락이 아니면서 바닥이면 관망)
        elif raw_slope_signal == "BEARISH" and hull_signal == "BEARISH":
            if is_lowest_zone and slope > (sell_th * 1.5):
                final_signal = "NEUTRAL" # 하단 지지 반등 가능성 방지
            else:
                final_signal = "BEARISH"

        # AI_MARKET_STATE 결정
        if final_signal == "BULLISH":
            market_state = "STRONG_TREND_UP" if slope > (buy_th * 1.5) else "TREND_UP"
        elif final_signal == "BEARISH":
            market_state = "STRONG_TREND_DOWN" if slope < (sell_th * 1.5) else "TREND_DOWN"
        else:
            market_state = "RANGE"

        # R² 기반 확신도 계산 (NaN 예외 안전 처리)
        safe_r2 = 0.5 if np.isnan(r2) else r2
        confidence_score = int(min(100, max(10, safe_r2 * 100)))

        # 로그 기록
        log_to_file(
            f"📐 [Quant 종합 분석] Final: {final_signal} ({market_state}) | "
            f"Slope: {slope:.4f} ({raw_slope_signal}) | Hull: {hull_signal} | R²: {safe_r2:.3f}"
        )

        # --------------------------------------------------
        # E. Gemini 대체 1:1 반환
        # --------------------------------------------------
        return {
            "AI_MARKET_STATE": market_state,
            "AI_TREND_DIRECTION": final_signal,
            "CONFIDENCE_SCORE": confidence_score,
            "MEMORY_CYCLE": "UNKNOWN",
            "SUPPORT_PCT": support_pct,
            "RESISTANCE_PCT": resistance_pct,
            "IS_LOWEST_ZONE": is_lowest_zone,
            "IS_HIGHEST_ZONE": is_highest_zone,
            "AI_SUMMARY": f"Slope({slope:.4f}) 및 Hull Suite({hull_signal}) 필터 교차 검증 결과 '{final_signal}' 방향성이 확정되었습니다."
        }

    except Exception as e:
        log_to_file(f"❌ [Quant 엔진 오류 발생]: {e}")
        return default_response
    

def analyze_range_market(df_lev, window=20):
    """
    [횡보장 전용 평균회귀 엔진]
    볼린저 밴드(20, 2) + RSI(14)를 조합하여 박스권 매매 시그널을 추출합니다.
    """
    default_response = {
        "AI_MARKET_STATE": "RANGE",
        "AI_TREND_DIRECTION": "NEUTRAL",
        "CONFIDENCE_SCORE": 50,
        "SUPPORT_PCT": -1.0,
        "RESISTANCE_PCT": 1.0,
        "IS_LOWEST_ZONE": False,
        "IS_HIGHEST_ZONE": False,
        "AI_SUMMARY": "횡보장 데이터 부족으로 NEUTRAL 유지"
    }

    if df_lev is None or len(df_lev) < window:
        return default_response

    # 가격 컬럼 추출
    price_col = "stck_prpr" if "stck_prpr" in df_lev.columns else "price"
    series = df_lev[price_col].astype(float)
    curr_price = series.iloc[-1]

    # 1. 볼린저 밴드 계산 (20봉, 2표준편차)
    sma = series.rolling(window=window).mean().iloc[-1]
    std = series.rolling(window=window).std().iloc[-1]
    
    upper_band = sma + (2 * std)  # 상단 저항선
    lower_band = sma - (2 * std)  # 하단 지지선
    
    # %b (밴드 내 현재가 위치: 0이면 하단, 1이면 상단)
    percent_b = (curr_price - lower_band) / (upper_band - lower_band + 1e-9)

    # 2. RSI 계산 (14봉)
    rsi_series = calculate_rsi(series, period=14)
    curr_rsi = rsi_series.iloc[-1]

    # 3. 지지/저항 비율 계산
    support_pct    = round(((lower_band - curr_price) / curr_price) * 100, 2)
    resistance_pct = round(((upper_band - curr_price) / curr_price) * 100, 2)

    is_lowest_zone  = bool(percent_b <= 0.1)  # 하단 밴드 10% 이내 접근 (바닥권)
    is_highest_zone = bool(percent_b >= 0.9)  # 상단 밴드 90% 이내 접근 (과열권)

    # 4. 횡보장 매매 시그널 판단 (평균 회귀 전략)
    signal = "NEUTRAL"
    
    # [매수 조건] 볼린저 하단 부근(%b < 0.15) AND RSI 과매도(RSI < 35)
    if percent_b < 0.15 and curr_rsi < 35:
        signal = "BULLISH" # 바닥 반등 기대 매수
        
    # [매도 조건] 볼린저 상단 부근(%b > 0.85) AND RSI 과열(RSI > 65)
    elif percent_b > 0.85 and curr_rsi > 65:
        signal = "BEARISH" # 천장 꺾임 기대 매도

    log_to_file(
        f"🌀 [횡보장 분석] Signal: {signal} | %b: {percent_b:.2f} | RSI: {curr_rsi:.1f} | "
        f"하단: {lower_band:.0f} / 상단: {upper_band:.0f}"
    )

    return {
        "AI_MARKET_STATE": "RANGE",
        "AI_TREND_DIRECTION": signal,
        "CONFIDENCE_SCORE": int(abs(50 - curr_rsi) * 2), # 과매도/과열일수록 확신도 증가
        "SUPPORT_PCT": support_pct,
        "RESISTANCE_PCT": resistance_pct,
        "IS_LOWEST_ZONE": is_lowest_zone,
        "IS_HIGHEST_ZONE": is_highest_zone,
        "AI_SUMMARY": f"횡보장 전용 엔진 분석 결과(%b: {percent_b:.2f}, RSI: {curr_rsi:.1f}) {signal} 신호입니다."
    }

# def master_quant_engine(df_lev, window=12, r2_threshold=0.55):
#     """
#     [마스터 스위칭 퀀트 엔진]
#     1. R²(결정계수) 수치를 계산하여 현재 장세가 '추세장'인지 '횡보장'인지 판별합니다.
#     2. R² >= 0.55 (추세장) -> Hull Suite + Slope 융합 엔진 실행
#     3. R² < 0.55 (횡보장)  -> Bollinger Bands + RSI 횡보 엔진 실행
#     """
#     if df_lev is None or len(df_lev) < window:
#         return {
#             "AI_MARKET_STATE": "RANGE",
#             "AI_TREND_DIRECTION": "NEUTRAL",
#             "CONFIDENCE_SCORE": 50,
#             "SUPPORT_PCT": -1.0,
#             "RESISTANCE_PCT": 1.0,
#             "IS_LOWEST_ZONE": False,
#             "IS_HIGHEST_ZONE": False,
#             "AI_SUMMARY": "데이터 부족으로 NEUTRAL 유지"
#         }

#     # 가격 컬럼 자동 판별
#     price_col = "stck_prpr" if "stck_prpr" in df_lev.columns else "price"

#     try:
#         # R²(결정계수) 계산
#         _, r2 = calculate_slope_and_r2(df_lev, column=price_col, window=window)

#         # R² 수치 기반 장세 스위칭
#         if r2 >= r2_threshold:
#             # 추세장 -> Hull + Slope 엔진 호출
#             result = analyze_market_with_slope(df_lev, window=window, hull_length=55)
#             log_to_file(f"📈 [마스터 스위칭] 추세장 감지 (R²={r2:.3f} >= {r2_threshold}) -> Hull+Slope 엔진 가동")
#             return result
#         else:
#             # 횡보장 -> Bollinger + RSI 엔진 호출
#             result = analyze_range_market(df_lev, window=20)
#             log_to_file(f"🌀 [마스터 스위칭] 횡보장 감지 (R²={r2:.3f} < {r2_threshold}) -> Bollinger+RSI 엔진 가동")
#             return result

#     except Exception as e:
#         log_to_file(f"⚠️ [마스터 스위칭 엔진 오류]: {e}")
#         return analyze_market_with_slope(df_lev, window=window)

# ==========================================
# data_and_ai_job
# called by gemini_thread
# ==========================================

def data_and_ai_job():
    global BASELINE_CONFIG, spreadsheet, LIVE_CONFIG
    try:

        ##################################################################################################
        # 1. 시황 분석을 위한 데이터 준비 (KOR & USA)
        ##################################################################################################
        df_lev_sheet = fetch_and_prepare_sheet_data_kor()
        if df_lev_sheet is None or df_lev_sheet.empty: 
            log_to_file("ℹ️ [AI 스케줄러] 구글 시트(TRADE_SHEET)에 KOR 데이터가 없어 작업을 중단합니다.")
            return

        df_usa_sheet = fetch_and_prepare_sheet_data_usa()
        if df_usa_sheet is None or df_usa_sheet.empty: 
            log_to_file("ℹ️ [AI 스케줄러] 구글 시트(FINANCE)에 USA 데이터가 없어 작업을 중단합니다.")
            return

        kor_data_to_text = df_lev_sheet.tail(15).to_string(index=False)
        usa_data_to_text = df_usa_sheet.to_string(index=False)

        ##################################################################################################
        # 2. 제미나이 AI 시황 분석 (인자 전달)
        ##################################################################################################
        log_to_file("🧠 제미나이 AI 모델에 시황 분석 요청 중...")
        
        response = request_gemini_market_analysis(
            df_lev=df_lev_sheet, 
            kor_data_to_text=kor_data_to_text, 
            usa_data_to_text=usa_data_to_text
        )

        ##################################################################################################
        # 3. Quant 엔진 테스트 및 비교 검증
        ##################################################################################################
        try:
            log_to_file("🧪 [테스트 비교] Quant 엔진(추세/횡보/마스터) 종합 데이터 검증 중...")
            
            if df_lev_sheet is not None and not df_lev_sheet.empty:
                trend_quant = analyze_market_with_slope(df_lev_sheet, window=12, hull_length=55)
                range_quant = analyze_range_market(df_lev_sheet, window=20)
                master_quant = master_quant_engine(df_lev_sheet)

                gemini_sig = response.get("AI_TREND_DIRECTION", "UNKNOWN") if isinstance(response, dict) else "UNKNOWN"
                gemini_state = response.get("AI_MARKET_STATE", "UNKNOWN") if isinstance(response, dict) else "UNKNOWN"

                trend_sig   = trend_quant.get("AI_TREND_DIRECTION", "UNKNOWN")
                range_sig   = range_quant.get("AI_TREND_DIRECTION", "UNKNOWN")
                master_sig  = master_quant.get("AI_TREND_DIRECTION", "UNKNOWN")
                master_state = master_quant.get("AI_MARKET_STATE", "UNKNOWN")

                log_to_file(
                    f"📊 [신호 종합 비교]\n"
                    f" ├ 🧠 Gemini (실제사용) : {gemini_sig} ({gemini_state})\n"
                    f" ├ 📈 추세엔진(Hull+Slope) : {trend_sig}\n"
                    f" ├ 🌀 횡보엔진(B-Band+RSI): {range_sig}\n"
                    f" └ 🎛️ 마스터(스위칭엔진) : {master_sig} ({master_state})"
                )

                if gemini_sig != master_sig:
                    msg = f"⚠️ [신호 불일치] Gemini({gemini_sig}) <-> MasterQuant({master_sig}) 판단이 다릅니다!"
                    log_to_file(msg)
                    log_to_sheet_col(COL16, msg)
                else:
                    msg = f"✅ [신호 일치] Gemini와 MasterQuant 모두 '{gemini_sig}' 방향으로 판단했습니다."
                    log_to_file(msg)
                    log_to_sheet_col(COL16, msg)

            else:
                log_to_file("ℹ️ [테스트 건너뜀] 구글 시트(TRADE_SHEET) 데이터가 부족하여 Quant 비교를 스킵합니다.")
                log_to_sheet_col(COL16, "ℹ️ [테스트 건너뜀] 구글 시트(TRADE_SHEET) 데이터가 부족하여 Quant 비교를 스킵합니다.")

        except Exception as test_err:
            log_to_file(f"⚠️ [Quant 테스트 비교 중 에러 발생]: {test_err}")

        ##################################################################################################
        # 🛡️ [안전 가드] 응답 타입에 따른 정형화 및 필수 키 검증
        ##################################################################################################
        parsed_ai = {}
        if isinstance(response, str):
            try:
                cleaned_json = re.sub(r"```json|```", "", response).strip()
                parsed_ai = json.loads(cleaned_json)
            except Exception as parse_err:
                log_to_file(f"❌ [AI 스케줄러] JSON 파싱 실패: {parse_err}")
                return
        elif isinstance(response, dict):
            parsed_ai = response
        else:
            log_to_file("❌ [AI 스케줄러] 제미나이 응답이 올바른 형식이 아닙니다.")
            return

        required_keys = ["AI_MARKET_STATE", "AI_TREND_DIRECTION"]
        if not all(k in parsed_ai for k in required_keys) or not parsed_ai.get("AI_MARKET_STATE"):
            log_to_file("❌ [AI 스케줄러] 제미나이 반환 데이터가 불완전합니다. 이전 값을 유지합니다.")
            return

        # -----------------------------------------------------------------------------
        # 🟢 1. MEMORY_CYCLE 정제 및 검증
        # -----------------------------------------------------------------------------
        mem_cycle = str(parsed_ai.get("MEMORY_CYCLE", "UNKNOWN")).strip().upper()
        if mem_cycle not in ["RECOVERY", "EXPANSION", "PEAK", "CONTRACTION"]:
            mem_cycle = "UNKNOWN"
        LIVE_CONFIG["MEMORY_CYCLE"] = mem_cycle

        # -----------------------------------------------------------------------------
        # 🟢 2. CONFIDENCE_SCORE 규격화
        # -----------------------------------------------------------------------------
        try:
            conf_raw = str(parsed_ai.get("CONFIDENCE_SCORE", 0)).replace("%", "").strip()
            conf_val = float(conf_raw)
            if 0 < conf_val <= 1.0:
                LIVE_CONFIG["CONFIDENCE_SCORE"] = round(conf_val * 100, 1)
            else:
                LIVE_CONFIG["CONFIDENCE_SCORE"] = conf_val
        except (ValueError, TypeError):
            LIVE_CONFIG["CONFIDENCE_SCORE"] = 0.0

        # -----------------------------------------------------------------------------
        # 🟢 3. SUPPORT_PCT / RESISTANCE_PCT 최소 안전 폭(Buffer) 보정 로직 (±0.8% 이상)
        # -----------------------------------------------------------------------------
        MIN_BUFFER_PCT = 0.8

        try:
            supp = float(parsed_ai.get("SUPPORT_PCT", -1.0))
        except (ValueError, TypeError):
            supp = -1.0

        try:
            resi = float(parsed_ai.get("RESISTANCE_PCT", 1.0))
        except (ValueError, TypeError):
            resi = 1.0

        if supp > -MIN_BUFFER_PCT:
            old_supp = supp
            supp = -MIN_BUFFER_PCT
            log_to_file(f"⚠️ [AI 보정] 지지선 폭이 너무 좁음 ({old_supp}%) -> 최소 안전 폭 적용 ({supp}%)")

        if resi < MIN_BUFFER_PCT:
            old_resi = resi
            resi = MIN_BUFFER_PCT
            log_to_file(f"⚠️ [AI 보정] 저항선 폭이 너무 좁음 ({old_resi}%) -> 최소 안전 폭 적용 ({resi}%)")

        ai_support_th = round(supp, 2)
        ai_resitance_th = round(resi, 2)

        BASELINE_CONFIG["SUPPORT_PCT"] = ai_support_th 
        BASELINE_CONFIG["RESISTANCE_PCT"] = ai_resitance_th

        LIVE_CONFIG["SUPPORT_PCT"] = BASELINE_CONFIG["SUPPORT_PCT"]
        LIVE_CONFIG["RESISTANCE_PCT"] = BASELINE_CONFIG["RESISTANCE_PCT"]

        # -----------------------------------------------------------------------------
        # 🟢 4. 기타 기본 AI 판단 결과 할당 (KeyError 완전 방지)
        # -----------------------------------------------------------------------------
        LIVE_CONFIG["AI_MARKET_STATE"] = parsed_ai.get("AI_MARKET_STATE", "RANGE")
        LIVE_CONFIG["AI_TREND_DIRECTION"] = parsed_ai.get("AI_TREND_DIRECTION", "NEUTRAL")
        
        # bool 변환 시 안전 처리
        LIVE_CONFIG["IS_LOWEST_ZONE"] = bool(parsed_ai.get("IS_LOWEST_ZONE", False))
        LIVE_CONFIG["IS_HIGHEST_ZONE"] = bool(parsed_ai.get("IS_HIGHEST_ZONE", False))
        LIVE_CONFIG["AI_SUMMARY"] = str(parsed_ai.get("AI_SUMMARY", ""))

        log_to_file(
            f"✅ [AI 동기화 완료] 메모리사이클: {LIVE_CONFIG.get('MEMORY_CYCLE', 'UNKNOWN')} | "
            f"지지선: {LIVE_CONFIG.get('SUPPORT_PCT', 0)}%, 저항선: {LIVE_CONFIG.get('RESISTANCE_PCT', 0)}%, "
            f"확신도: {LIVE_CONFIG.get('CONFIDENCE_SCORE', 0)}%"
        )

        # =============================================================================
        # 🎯 사용자 설정 유무 확인 후 LIVE_CONFIG 반영 (독립 try-except 처리)
        # =============================================================================
        sheet_dict = {}
        if spreadsheet is not None:
            try:
                worksheet = spreadsheet.worksheet("SETTING")
                all_values = worksheet.get_all_values()
                if len(all_values) >= 2:
                    headers = [str(h).strip() for h in all_values[0]]
                    values = [str(v).strip() for v in all_values[1]]
                    sheet_dict = dict(zip(headers, values))
            except Exception as sheet_err:
                log_to_file(f"⚠️ [SETTING 시트 읽기 실패 - 기본값/AI 제안값 적용]: {sheet_err}")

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
        
                row_data = [
                    now_str, 
                    LIVE_CONFIG.get("AI_MARKET_STATE", "RANGE"), 
                    LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL"), 
                    LIVE_CONFIG.get("CONFIDENCE_SCORE", 0.0),
                    LIVE_CONFIG.get("SUPPORT_PCT", 0.0), 
                    LIVE_CONFIG.get("RESISTANCE_PCT", 0.0),
                    LIVE_CONFIG.get('IS_LOWEST_ZONE', False),
                    LIVE_CONFIG.get('IS_HIGHEST_ZONE', False),
                    LIVE_CONFIG.get('MEMORY_CYCLE', 'UNKNOWN'),
                    "",
                    LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0), 
                    LIVE_CONFIG.get("TRAILING_START_PERCENT", 1.0), 
                    LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 1.0),                     
                    LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.0),
                    "GEMINI ANALYSIS",
                    LIVE_CONFIG.get("AI_SUMMARY", "")
                ]
                trading_sheet.insert_row(row_data, 2)
            except Exception as e:
                log_to_file(f"⚠️ [구글 시트 TRADING 기록 실패]: {e}")

        # -----------------------------------------------------------------------------
        # 📲 텔레그램 메시지 발송
        # -----------------------------------------------------------------------------
        zone_info = ""
        if LIVE_CONFIG.get("IS_LOWEST_ZONE", False):
            zone_info = "\n📉 <b>[바닥권 감지]</b> 현재 주가가 일중/최근 최저점 부근(과매도)입니다."
        elif LIVE_CONFIG.get("IS_HIGHEST_ZONE", False):
            zone_info = "\n📈 <b>[과열권 감지]</b> 현재 주가가 일중/최근 최고점 부근(과열)입니다."

        conf_score = float(LIVE_CONFIG.get("CONFIDENCE_SCORE", 0))
        supp_pct = float(LIVE_CONFIG.get("SUPPORT_PCT", 0.0))
        resi_pct = float(LIVE_CONFIG.get("RESISTANCE_PCT", 0.0))

        send_telegram_message(
            f"🧠 <b>AI 시장 분석 동기화 완료</b>\n\n"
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
        log_to_file(f"❌ [AI 동기화 작업 에러] 작업 처리 중 에러가 발생했습니다: {e}")
        log_to_sheet_col(COL15, f"❌ [AI 동기화 작업 실패]: '{truncated_msg}'")

# ==============================================================================
# ⏱️ [신규 수정] 제미나이 장중 최소 1시간 주기 정기 자동 분석 타이머
# Thread 3
# ==============================================================================
# =============================================================================
# [미사용] 기존 10분 정기 주기 실행 쓰레드 
# (현재는 data_thread 내 Master Quant 조건부 스마트 스위칭 방식으로 대체됨)
# =============================================================================
# def gemini_thread():
#     # • Gemini AI 분석 함수(data_and_ai_job) 호출
#     # • 분석 결과를 LIVE_CONFIG 글로벌 변수에 저장
#     log_to_file("⏱️ [AI 타이머] 가동 시작 (09:01 ~ 15:10, 10분 간격 정기 분석 모드)\n")
    
#     # 💡 AUTO_SYNC 설정까지 함께 체크하여 꺼져있으면 바로 종료
#     if not GEMINI_ENABLED or not GEMINI_AUTO_SYNC_ENABLED:
#         log_to_file("⏸️ [AI 타이머] 정기 자동 분석 기능이 비활성화되어 타이머를 종료합니다.\n")
#         return

#     # 마지막으로 AI 분석을 실행한 분(minute)을 기록하여 중복 실행 방지
#     last_executed_time_str = None

#     while True:
#         try:
#             # 💡 루프 중간에 구글 시트 등에서 설정이 변경될 경우를 대비한 2차 안전장치
#             if not GEMINI_ENABLED or not GEMINI_AUTO_SYNC_ENABLED:
#                 time.sleep(60)
#                 continue

#             if not IS_ENGINE_RUNNING:
#                 time.sleep(10)
#                 continue

#             now = datetime.now()
            
#             # 주말(토=5, 일=6)이면 대기
#             if now.weekday() >= 5:
#                 time.sleep(60)
#                 continue            

#             current_time_str = now.strftime("%H%M")

#             # 🎯 실행 조건: 09:01 ~ 15:11 사이 + 분 단위가 10분 간격(00분, 10분, 20분...) + 해당 분에 아직 실행 안 함
#             if "0905" <= current_time_str <= "1515":
#                 minute = now.minute
                
#                 # 10분 간격 체크 (% 10 == 0) 및 동일 시간 중복 실행 방지
#                 if minute % 10 == 5 and current_time_str != last_executed_time_str:
#                     last_executed_time_str = current_time_str
                    
#                     trigger_reason = f"정기 10분 주기 분석 ({now.strftime('%H:%M')})"
#                     log_to_file(f"⏰ [AI 분석 트리거] {trigger_reason}")
#                     send_telegram_message(f"⏰ <b>[AI 시황 분석]</b> {trigger_reason}을 시작합니다.")
#                     log_to_sheet_col(COL16, f"⏰ [AI 분석] {trigger_reason}")

#                     #############################
#                     # Gemini 분석 작업 실행
#                     data_and_ai_job()
#                     #############################

#         except Exception as e:
#             log_to_file(f"❌ [gemini_thread 예외 발생]: {e}")
            
#         # 10초 단위로 짧게 루프를 돌며 시각 체크
#         time.sleep(10)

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
                    threading.Thread(target=data_and_ai_job, daemon=True).start()
                    
                elif text == "/sell":
                    send_telegram_message("⚡ <b>보유 포지션 긴급 전량 청산(매도) 프로세스를 개시합니다...</b>")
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
                    total_eval, cash, holdings = account_balance(force=True)
                    #
                    qty_to_buy = get_buy_possible_qty(target_ticker, current_price=0)
                    log_to_file(f"📌 매수가능수량 확인 종목={target_ticker} | 수량={qty_to_buy}")
                    log_to_sheet_col(COL16,f"📌 매수가능수량 확인 종목={target_ticker} | 수량={qty_to_buy}")

                    if qty_to_buy <= 0:
                        send_telegram_message(f"❌ <b>매수 실패:</b> {stock_name}의 매수 가능 수량이 0주입니다. (새로 입금된 예수금 없음)")
                        continue

                    send_telegram_message(f"🛒 <b>[수동 수혈 매수 개시]:</b> {stock_name} {qty_to_buy}주 시장가 주문을 즉시 집행합니다.")
                    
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
        # 데이터 모으고 정량 분석 하는 쓰레드.
        threading.Thread(target=data_thread, daemon=True).start()
        
        # 2. 초고속 실시간 손절/익절 감시 워커 ⚡ (10초 주기)
        threading.Thread(target=stop_loss_thread, daemon=True).start()

        # 3. AI 장중 제미나이 정기 동적 스케줄링 타이머 스레드 (약 10분 주기)
        # 💡 GEMINI_ENABLED와 GEMINI_AUTO_SYNC_ENABLED가 모두 True일 때만 스레드 시작
        # 의사 결정 하는 쓰레드.
        # if GEMINI_ENABLED and GEMINI_AUTO_SYNC_ENABLED:
        #     threading.Thread(target=gemini_thread, daemon=True).start()
        #     print("🤖 [Gemini] 10분 정기 동적 스케줄링 스레드가 시작되었습니다.")
        # else:
        #     print("⏸️ [Gemini] 정기 스케줄링이 비활성화되었습니다. (수동 /sync 가능)")
        
        # 4. 텔레그램 메신저 명령어 리스너 스레드
        threading.Thread(target=telegram_thread, daemon=True).start()
        
        while True: 
            time.sleep(1)


    except Exception as e:
        print(f"❌ [치명적 오류] 서버 시작 실패: {e}")
        import traceback
        traceback.print_exc()

