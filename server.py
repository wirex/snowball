# -*- coding: utf-8 -*-
# server.py
# 실시간 트레일링스탑 엔진 + 분할 매수 제어 + 재진입 방지 락 완벽 통합. 19.0 이 실험 하는 최종이 되기를..
VERSION = "v19.6.0"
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
# import psutil
from google.oauth2.service_account import Credentials
from google import genai
from datetime import datetime, timedelta, timezone
from scipy import stats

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
ALLOW_INVERSE = False  # ⛔ 인버스 매매 금지 (True: 인버스 매매 허용, False: 레버리지 단독 매매)
KOR_LEV = "069500"              # 매매 타겟: KODEX 200 
KOR_INV = "114800"              # 매매 타겟: KODEX 인버스

################################
# USA_LEV = "SOXL"  
# USA_INV = "SOXS"  
################################
TARGET_PROFIT_PCT = 0.01  # 1% 수익 확정 기준
# TARGET_PROFIT_PCT = 0.008  # 0.8% 수익 확정 기준
################################

# LIVE_CONFIG에 스위치 추가
USE_VOLUME_FILTER = False  # 확신이 없을 땐 False로 두고 기존대로 운영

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
    ########## 중요 #########
    # 기본값. 여기서 변경 해야 함. 
    "AI_TRAILING_START_PERCENT" :1.0,
    "AI_TRAILING_STOP_PERCENT" :1.0,
    "AI_HARD_STOP_PERCENT" :1.0,
    #
    "AI_BUY_SLOPE_THRESHOLD": 0.14,
    "AI_SELL_SLOPE_THRESHOLD": -0.08,

    # 📐 [실시간 분당 정량 영역]
    "MARKET_STATE": "RANGE",    # 실시간 엔진 상태 (STRONG_TREND_UP / STRONG_TREND_DOWN / RANGE)
    "TREND_DIRECTION": "NEUTRAL",        # 실시간 수식 신호 (BULLISH / BEARISH / NEUTRAL)
    #
    # 3종.. 손실 로스 하는 파라메터들..
    # 💡 [누락 해결] 실시간 트레일링 스탑 / 하드 손절용 파라미터 3종 추가!
    "TRAILING_START_PERCENT": 0.5,   # 트레일링 스탑 발동 기준 수익률 (%)
    "TRAILING_STOP_PERCENT": 0.1,    # 고점 대비 허용할 하락 폭 (%)
    "HARD_STOP_PERCENT": 0.5,       # 진입가 대비 무조건 청산할 하드 손절 라인 (%)
    #
    "BUY_SLOPE_THRESHOLD": 0.14,
    "SELL_SLOPE_THRESHOLD": -0.08,
    #
    "DECISION": "",
    "SUMMARY":"",
    #

    "AI_SUMMARY": "", # 👈 기존 SUMMARY를 AI_SUMMARY로 분리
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

# ==============================================================================
# 📥 log_to_sheet_col
# ==============================================================================
def log_to_sheet_col(col,trade_log_text):
    """
    📊 [구글 시트 TRADING 탭 실시간 매매 일지 기록]
    TRADING 시트의 2번째 줄에 새로운 빈 행을 삽입하고, 
    Q2 셀(17번째 컬럼)에 전달받은 텍스트를 기록합니다.
    """
    global SERVICE_ACCOUNT, CONFIG_PATH
    try:
        # 1. 구글 API 인증 및 클라이언트 권한 부여
        scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
        creds = Credentials.from_service_account_file(SERVICE_ACCOUNT, scopes=scope)
        client = gspread.authorize(creds)
        
        # 2. SPREADSHEET_ID 및 대상 시트 로드
        with open(CONFIG_PATH, 'r') as f:
            cfg = json.load(f)
        spreadsheet_id = cfg.get("SPREADSHEET_ID")
        sheet = client.open_by_key(spreadsheet_id).worksheet("TRADING")
        
        # 3. 1분 워커와의 충돌 방지용 미세 대기 후 행 삽입 및 기록
        time.sleep(0.5)  
        all_rows = sheet.get_all_values()
        
        if len(all_rows) > 1:
            # 2번째 행에 빈 셀 삽입 (기존 기록들은 아래로 밀림)
            sheet.insert_row([], 2)
            # Q2 셀(17번째 열)에 텍스트 업데이트
            sheet.update_cell(2, col, trade_log_text)
            log_to_file(f"ℹ️ [시트 기록 성공] '{trade_log_text[:100]}...'")
            return True
            
    except Exception as e:
        log_to_file(f"❌ [구글 시트 업데이트 중 오류]: {e}")
        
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
    if qty <= 0:
        return False
        
    log_to_file(f"ℹ️ [주문 실행 시도] {ticker} | {side} | {qty}주 시장가 주문")
    log_to_sheet_col(17,f"ℹ️ [주문 실행 시도] {ticker} | {side} | {qty}주 시장가 주문")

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
            log_to_sheet_col(17,trade_log_text)
            # =========================================================================
            return True
        
        else:
            msg = res_json.get("msg1", "오류 메시지 없음")
            log_to_file(f"❌ [주문 실패] {res_json.get('rt_cd')} | {msg}")
            # 새로 만든 간결한 구글 시트 기록 전용 함수 호출
            log_to_sheet_col(17,f"❌ [주문 실패] {res_json.get('rt_cd')} | {msg}")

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
def data_fetch_and_sheet_sync_thread():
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

            # data_fetch_and_sheet_sync_thread 함수 내부 진입 판단 직전 추가
            # current_time_str = datetime.now().strftime("%H%M")
            # if "0900" <= current_time_str < "0920":
            #     # 장 초반 20분 가드 동작 중에는 수급 진입 로직 건너뛰기
            #     return
            # 수정 후 (continue 사용)
            if "0900" <= current_time_str < "0910":
                log_to_file("⏱️ [장 초반 가드] 09:10 이전 신규 진입 대기 중...")
                time.sleep(10)
                continue

            if now.weekday() >= 5 or not ("0900" <= current_time_str < "1530"):
                log_to_file("🌙 장외 시간 - 대기중(data_fetch_and_sheet_sync_thread)")
                time.sleep(300)      # 5분마다만 확인
                continue

            # =================================================================
            # 📅 여기서부터는 평일(월~금) 장중 시간대 ("0900" <= current_time <= "1530")
            # =================================================================
            load_config_from_google_sheet()
            log_to_file("🤖 [data_fetch_and_sheet_sync_thread] 가동 중")

            if not IS_ENGINE_RUNNING:
                time.sleep(10)
                continue
            
            # 🚨 [신규 추가] ⏱️ 오후 3시 20분 ~ 3시 30분 사이 당일 포지션 전량 강제 매도 (오버나잇 방지)
            if "1520" <= current_time_str < "1530":
                log_to_file("⏱️ [장 마감 타임가드] 당일 포지션 전량 청산 및 오버나잇 방지 가드 발동.")
                send_telegram_message("⏱️ <b>[장 마감 타임가드]</b> 동시호가 진입 전 당일 포지션 전량 청산을 시작합니다.")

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
                                send_telegram_message(f"❌ <b>장마감 강제 청산 완료:</b> {pname} {qty_to_sell}주 매도 완료")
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

            if (
                df_lev is not None 
                and not df_lev.empty
                and df_inv is not None
                and not df_inv.empty
            ):
                # # ####################################################################################

                # 1. 각 알고리즘의 분석 데이터 수집 (주문은 아직 넣지 않음)
                decision_ols = analyze_slope_trend_strategy(df_lev, df_inv)
                decision_v = analyze_v_shape_strategy(df_lev, df_inv)

                # 💡 [필수] 스케줄러가 읽을 수 있도록 현재 장세를 전역 변수에 저장
                if decision_ols: 
                    CURRENT_MARKET_STATE = decision_ols.get("market_state", "RANGE")
                
                # 2. 두 전략의 신호를 하나의 패키지로 통합 (중복 주문 방지용)
                unified_package = {
                    "signal": decision_ols.get("signal", "NEUTRAL") if decision_ols else "NEUTRAL",
                    "v_signal": decision_v.get("v_signal", "NEUTRAL") if decision_v else "NEUTRAL",
                    "inverted_v_signal": decision_v.get("inverted_v_signal", "NEUTRAL") if decision_v else "NEUTRAL"
                }
                
                # 3. 🚀 통합 주문 집행 엔진 딱 하나만 실행!
                execute_unified_trend_and_v_trade(unified_package, df_lev, df_inv)
                ####################################################################################
                # 1. OLS 기울기 추세 분석 및 독립 매매 집행
                # decision_ols = analyze_slope_trend_strategy(df_lev, df_inv)

                # # 💡 [필수] 스케줄러가 읽을 수 있도록 현재 장세를 전역 변수에 저장
                # if decision_ols: 
                #     CURRENT_MARKET_STATE = decision_ols.get("market_state", "RANGE")
                #     # 🚀 예전 방식: OLS 추세 매매 독립 집행
                #     execute_slope_trend_trade(decision_ols, df_lev, df_inv)

                # 2. V자 / 역V자 반등 분석 및 독립 매매 집행
                # decision_v = analyze_v_shape_strategy(df_lev, df_inv)
                # if decision_v:
                #     # 🚀 예전 방식: V자 반등 매매 독립 집행
                #     execute_v_shape_trade(decision_v, df_lev, df_inv)
                # ####################################################################################
            else:
                log_to_file(
                    f"ℹ️ 분석 스킵 "
                    f"LEV:{len(df_lev) if df_lev is not None else 0}"
                )
            #   
            time.sleep(60)
               
        except Exception as e:
            log_to_file(f"{e}\n\n{traceback.format_exc()}")
            time.sleep(60)
############################################################

# ==============================================================================
# 🎯 [순위 1] 실시간 익절/손절 트레일링 스탑 감시 및 집행 코어 엔진 (TRAIL_STOP AND HARD_STOP))
# ==============================================================================
def run_realtime_stop_loss_engine(df_lev, df_inv):
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, trading_shutdown_flag
    global LAST_SIGNAL_TIME

    # log_to_file("📉 [run_realtime_stop_loss_engine] ")
    try:
        # 🚨 [방어 코드 1] 한투 500 에러 발생 시 엔진이 죽거나 꼬이지 않게 통째로 패스
        try:
            #
            total_eval, cash, holdings = fetch_account_balance()
        except Exception as balance_err:
            log_to_file(f"❌ [한투 서버 통신 장애] 잔고 조회 실패 (3초 후 재시도): {balance_err}")
            return  # 이번 루프는 잔고를 못 읽었으니 주문을 내지 않고 안전하게 그냥 패스!
        
        # 🚨 [방어 코드 2] 당일 매매 종료 조건을 딱 1번만 발송하고 이후 진입 차단
        if TRADING_SHUTDOWN_TODAY and trading_shutdown_flag:
            send_telegram_message(f"🔔 <b>당일 매매 종료 통지:</b> {TRADING_SHUTDOWN_TODAY}")
            trading_shutdown_flag = False  # 발송 직후 False로 닫아서 다신 안 들어옴
            return
        
        if not holdings: return

        state = load_trading_state()
        state_changed = False

        # 장중 메모리 변수가 파일과 싱크가 안 맞을 경우를 대비한 방어 코드
        TODAY_LOSS_COUNT = state.get("TODAY_LOSS_COUNT", 0)
        TRADING_SHUTDOWN_TODAY = state.get("TRADING_SHUTDOWN_TODAY", False)
        
        if "PEAK_RETURN" not in state:
            state["PEAK_RETURN"] = {}
            state_changed = True

        # =====================================================================
        # 🎯 [순위 0순위 - 최상위 배치] 목표 익절(TARGET_PROFIT_PERCENT) 체크 및 집행
        # =====================================================================
        TARGET_PROFIT_PCT = float(LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0)) / 100.0
        
        # (A) 레버리지(KOR_LEV) 보유 중일 때 익절 체크
        if KOR_LEV in holdings and holdings[KOR_LEV]['qty'] > 0:
            current_price_lev = float(str(df_lev['stck_prpr'].iloc[-1]).replace(",", ""))
            avg_price_lev = float(holdings[KOR_LEV].get('avg_price', 0))
            if avg_price_lev > 0:
                return_lev = (current_price_lev - avg_price_lev) / avg_price_lev
                if return_lev >= TARGET_PROFIT_PCT:
                    success_sell = execute_market_order(KOR_LEV, 'SELL', holdings[KOR_LEV]['qty'])
                    if success_sell:
                        send_telegram_message(f"🎯 <b>[목표 익절]</b> KODEX 레버리지 목표 수익 도달 ({return_lev*100:.2f}%) -> 즉시 청산")
                        log_to_sheet_col(18, f"🎯 [익절] 레버리지 {return_lev*100:.2f}% 수익 청산")
                        LAST_SIGNAL_TIME = datetime.now() 
                        
                        log_trade_event_to_db(KOR_LEV, "SELL", holdings[KOR_LEV]['qty'], current_price_lev, "TARGET_PROFIT_CLEAR")
                        total_eval, cash, holdings = wait_for_cash(cash)

        # (B) 인버스(KOR_INV) 보유 중일 때 익절 체크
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
                            log_to_sheet_col(18, f"🎯 [익절] 인버스 {return_inv*100:.2f}% 수익 청산")
                            LAST_SIGNAL_TIME = datetime.now() 
                            log_trade_event_to_db(KOR_INV, "SELL", holdings[KOR_INV]['qty'], current_price_inv, "TARGET_PROFIT_CLEAR")
                            total_eval, cash, holdings = wait_for_cash(cash)

        # =====================================================================

        for ticker in [KOR_LEV, KOR_INV]:
            if ticker not in holdings: continue
            
            holding_info = holdings[ticker]
            qty = holding_info["qty"]
            pprice = holding_info["avg_price"]
            
            # 평단가 방어 가드를 통과하기 전에 PEAK_RETURN 기본 등록을 먼저 수행하도록 수정
            df_target = df_lev if ticker == KOR_LEV else df_inv
            current_price = float(df_target['stck_prpr'].iloc[-1]) if (df_target is not None and not df_target.empty) else holding_info["cprice"]
            current_return = ((current_price - pprice) / pprice) * 100 if pprice > 0 else 0.0
            
            # 💡 [핵심 수정] 114800(인버스) 등 보유 중인 모든 종목이 딕셔너리에 없으면 즉시 현재 수익률로 등록
            if ticker not in state["PEAK_RETURN"]:
                state["PEAK_RETURN"][ticker] = current_return
                state_changed = True
                log_to_file(f"ℹ️[PEAK NEW] {holding_info['pname']}({ticker}) 최초 등록: {current_return:.2f}%")
                log_to_sheet_col(18, f"ℹ️[PEAK NEW] {holding_info['pname']}({ticker}) 최초 등록: {current_return:.2f}%")

            # 평단가가 없는 비정상 데이터는 트레일링/손절 연산에서 제외
            if pprice <= 0:
                continue

            # 최고 수익률 바인딩
            peak_return = state["PEAK_RETURN"][ticker]

            # 음수 최고수익률은 0으로 보정
            if peak_return < 0:
                peak_return = 0
                state["PEAK_RETURN"][ticker] = 0
                state_changed = True

            # 최고수익률 갱신 연산
            if current_return > peak_return:
                state["PEAK_RETURN"][ticker] = current_return
                peak_return = current_return
                state_changed = True
                log_to_file(f"ℹ️[PEAK UPDATE] {holding_info['pname']}({ticker}) 최고수익률 경신: {peak_return:.2f}%")
                log_to_sheet_col(18, f"ℹ️[PEAK UPDATE] {holding_info['pname']}({ticker}) 최고수익률 경신: {peak_return:.2f}%")
                
            trail = LIVE_CONFIG["TRAILING_STOP_PERCENT"]

            # ⛔ 최고수익률이 2% 이상일 때만 트레일링 스탑 활성화
            # if peak_return >= 2.0:
            if peak_return >= LIVE_CONFIG["TRAILING_START_PERCENT"]:                
            #     # 최고수익률에서 일정 이상 밀리면 익절
            #     if peak_return > 0 and current_return <= peak_return - trail:
                    # [수정 후]
                # 💡 현재 수익률(current_return)이 0보다 큰 '수익 구간'일 때만 트레일링 스탑 익절 발동!
                if current_return > 0 and current_return <= (peak_return - trail):
                    log_to_file(
                        f"⛔ 트레일링 스탑"
                        f"{holding_info['pname']} "
                        f"최고:{peak_return:.2f}% "
                        f"현재:{current_return:.2f}% "
                        f"허용={trail:.2f}%"
                    )

                    log_to_file( f"⛔ HARD_STOP_PERCENT : {LIVE_CONFIG['HARD_STOP_PERCENT']}\n")
                    log_to_sheet_col(18, f"⛔ HARD_STOP_PERCENT : {LIVE_CONFIG['HARD_STOP_PERCENT']}\n")
                    old_cash = cash
                    # 🚀 주문 먼저!
                    success = execute_market_order(ticker,"SELL",qty)
                    if success:
                        total_eval, cash, holdings = wait_for_cash(old_cash)
                        # 다음 진입을 위해 초기화
                        state["PEAK_RETURN"].pop(ticker,None)
                        state_changed=True
                        # 👈 DB 기록 (수익률 정보 등을 사유에 표기)
                        log_trade_event_to_db(ticker, "SELL", qty, current_price, f"TRAILING_STOP(Peak:{peak_return:.2f}%, Cur:{current_return:.2f}%)")
                        
                        send_telegram_message(
                            f"⛔ <b>트레일링 스탑</b>\n"
                            f"종목 : {holding_info['pname']}\n"
                            f"최고수익률 : {peak_return:.2f}%\n"
                            f"현재수익률 : {current_return:.2f}%"
                        )
                        log_to_sheet_col(17,
                            f"⛔ 트레일링 스탑 | "
                            f"종목 : {holding_info['pname']}\n"
                            f"최고수익률 : {peak_return:.2f}% :"
                            f"현재수익률 : {current_return:.2f}%"
                        )
                        break

            # ============================
            # 📈 Hard Stop
            # ============================
            # ⛔ 하드 손절 감시 체계
            hard_stop_th = -abs(LIVE_CONFIG['HARD_STOP_PERCENT'])
            
            # [디버깅 로그 추가]: 현재 수익률과 프로그램이 인식한 실제 손절 기준선을 정확히 비교 관찰합니다.
            log_to_file(f"⛔ 스탑 로스(Hard stop) 종목: {holding_info['pname']} | 현재수익률: {current_return:.4f}% | 실제 적용된 손절선: {hard_stop_th:.4f}%")
            
            if current_return <= hard_stop_th:
                log_to_file(f"⛔ 스탑 로스(Hard stop) {holding_info['pname']} 손절선 이탈 전량 청산 (수익률: {current_return:.4f}% <= 손절선: {hard_stop_th:.4f}%)")
                old_cash = cash
                success = execute_market_order(ticker, "SELL", qty)
                if success:
                    state_changed = True
                    total_eval, cash, holdings = wait_for_cash(old_cash) # 필요시 잔고 동기화 동반
                    # 👈 DB 기록
                    log_trade_event_to_db(ticker, "SELL", qty, current_price, f"HARD_STOP_LOSS(LossTh:{hard_stop_th:.2f}%, Cur:{current_return:.2f}%)")

                    send_telegram_message(
                        f"⛔ <b>스탑 로스(Hard stop</b>\n"
                        f"종목 : {holding_info['pname']}\n"
                        f"실제 적용된 손절선: {hard_stop_th:.4f}% "
                        f"현재수익률 : {current_return:.2f}%"
                    )
                    log_to_sheet_col(17,
                        f"⛔스탑 로스(Hard stop | "
                        f"종목 : {holding_info['pname']}\n"
                        f"실제 적용된 손절선: {hard_stop_th:.4f}% "
                        f"현재수익률 : {current_return:.2f}%"
                    )
                    break # 청산 발생 시 루프 탈출 후 즉시 저장

        if state_changed:
            # 로컬에 감시용 상태 변수 실시간 저장
            save_trading_state(state)
            log_to_file(
                f"[SAVE] PEAK={state['PEAK_RETURN']}"
            )
    except Exception as e:
        log_to_file(f"❌ [실시간 감시 엔진 내부 오류]: {e}")


# ==============================================================================
# Thread 2: 초고속 실시간 스탑로스 감시 루프
# ==============================================================================
def realtime_stop_loss_fast_thread():
    """💡 [신규] 한투 API 차단을 원천 봉쇄하는 3초 주기 초고속 실시간 손절 엔진"""
    log_to_file("🛡️ [실시간 초고속 익절/손절 감시 엔진] 가동 시작 (5초 주기)\n")
    while True:
        try:
            if not IS_ENGINE_RUNNING:
                time.sleep(5)
                continue

            now = datetime.now()
            current_time_str = now.strftime("%H%M")
            
            # 국장 시간에만 동작
            if now.weekday() >= 5 or not ("0900" <= current_time_str < "1530"):
                log_to_file("🌙 장외 시간 - 대기중(realtime_stop_loss_fast_thread)")
                time.sleep(300)      # 5분마다만 확인
                continue

            if now.weekday() < 5 and ("0900" <= current_time_str <= "1530"):
                # 현재 시가 데이터 가볍게 호출
                df_lev = fetch_minutes_only_from_kor(KOR_LEV)
                df_inv = fetch_minutes_only_from_kor(KOR_INV)
                
                # 3초 주기로 초고속 엔진 구동
                run_realtime_stop_loss_engine(df_lev, df_inv)
                
        except Exception as e:
            log_to_file(f"❌ [초고속 손절 루프 예외]: {e}")
            time.sleep(2) # ⚡ 2초마다 체크하여 실시간성 확보

        time.sleep(3) # ⚡ 3초마다 체크하여 실시간성 확보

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

# def analyze_slope_trend_strategy(df_lev, df_inv):
#     """
#     [역할] OLS 기울기 + 눌림목(Pullback) 재상승 검증 + 거래량 연동형 R² 다이내믹 필터
#     """
#     global LAST_DECISION_SIGNAL, LAST_SIGNAL_TIME
#     global PENDING_SIGNAL, PENDING_TIME

#     COOL_DOWN_MINUTES = 3
#     MIN_R2_THRESHOLD = 0.6
#     DYNAMIC_R2_THRESHOLD = 0.3
#     VOLUME_WINDOW = 5
#     VOLUME_MULTIPLIER = 1.5

#     try:
#         if df_lev is None or df_lev.empty:
#             log_to_file("ℹ️ [알고리즘 연산 스킵] 입력 데이터가 불완전합니다.")
#             return None

#         # 1. 기울기와 R² 연산
#         slope_lev, r2_lev = calculate_slope_and_r2(df_lev, column='stck_prpr', window=5)

#         # 2. 거래량 필터 연산
#         avg_volume = df_lev['cntg_vol'].iloc[-(VOLUME_WINDOW+1):-1].mean()
#         current_volume = df_lev['cntg_vol'].iloc[-1]
#         if pd.isna(avg_volume) or avg_volume <= 0:
#             avg_volume = 1.0
            
#         is_volume_spike = current_volume >= (avg_volume * VOLUME_MULTIPLIER)
#         target_r2_threshold = DYNAMIC_R2_THRESHOLD if is_volume_spike else MIN_R2_THRESHOLD

#         # 3. R² 추세 신뢰도 검증
#         if r2_lev < target_r2_threshold:
#             log_to_file(f"⛔[필터링] 노이즈 과다 (R²:{r2_lev:.2f} / 요구기준:{target_r2_threshold:.2f}) - 판단 보류")
#             log_to_sheet_col(18, f"⛔[필터링] 노이즈 과다 (R²:{r2_lev:.2f}) - 판단 보류")

#             return {
#                 "signal": "NEUTRAL",
#                 "market_state": "RANGE",
#                 "summary": f"Ⓘ 박스권(R²:{r2_lev:.2f})",
#                 "slope_lev": slope_lev,
#             }

#         # 4. 임계값 로직 및 눌림목 조건 검증 (수정된 핵심 파트)
#         th_buy = float(LIVE_CONFIG.get('BUY_SLOPE_THRESHOLD') or LIVE_CONFIG.get('AI_BUY_SLOPE_THRESHOLD') or 0.14)
#         th_sell = float(LIVE_CONFIG.get('SELL_SLOPE_THRESHOLD') or LIVE_CONFIG.get('AI_SELL_SLOPE_THRESHOLD') or -0.08)
        
#         # 5. 임계값 로직 및 시그널 일차 판정
#         raw_signal = "NEUTRAL"
#         if slope_lev >= th_buy:
#             # 💡 [신규] 최근 5분 최고가 대비 0.3% 이상 급등 시 추격매수 방지 가드
#             recent_high = float(df_lev['stck_prpr'].tail(5).max())
#             current_price = float(df_lev['stck_prpr'].iloc[-1])

#             if current_price > recent_high * 1.003:
#                 log_to_file(
#                     f"⛔ [추격매수 금지] 기울기 조건 충족({slope_lev:.2f})했으나, "
#                     f"최근 5분 최고가({recent_high}) 대비 0.3% 이상 급등하여 매수 제한 "
#                     f"(현재가: {current_price})"
#                 )
#                 log_to_sheet_col(
#                     18, f"⛔ [추격매수 금지] 고점 단기 과열 (현재가:{current_price})"
#                 )
#                 raw_signal = "NEUTRAL"
#             else:
#                 raw_signal = "BULLISH"

#         elif slope_lev <= th_sell:
#             raw_signal = "BEARISH"

#         # 🎯 [해결 방법 1 핵심 적용]
#         # OLS 기울기가 기준치를 넘었더라도, 바로 사지 않고 "눌림목 후 재상승" 패턴이 나왔는지 검증합니다.
#         if slope_lev >= th_buy:
#             is_pullback_valid, pullback_msg = check_pullback_entry(df_lev, th_buy=th_buy)
            
#             if is_pullback_valid:
#                 raw_signal = "BULLISH"
#                 log_to_file(f"🎯 [눌림목 매수 승인] {pullback_msg} (Slope:{slope_lev:.2f})")
#                 log_to_sheet_col(18, f"🎯 [눌림목 매수] {pullback_msg}")
#             else:
#                 raw_signal = "NEUTRAL"  # 눌림목이 진행 중이거나 돌파만 한 상태면 진입 보류
#                 log_to_file(f"⏳ [눌림목 대기중] 추세는 상승이나 진입 타점이 아닙니다: {pullback_msg}")

#         elif slope_lev <= th_sell:
#             raw_signal = "BEARISH"

#         # 5. 신호 확정 및 히스테리시스 쿨다운 처리
#         new_signal = raw_signal

#         if new_signal != LAST_DECISION_SIGNAL:
#             if new_signal == "NEUTRAL":
#                 PENDING_SIGNAL = None
#                 PENDING_TIME = None
#             elif is_volume_spike and new_signal != "NEUTRAL":
#                 log_to_file(f"🚀 [수급 폭발] 거래량 {current_volume/avg_volume:.2f}배! 즉시 진입 확정: {new_signal}")
#                 LAST_DECISION_SIGNAL = new_signal
#                 PENDING_SIGNAL = None
#                 PENDING_TIME = None
#             elif PENDING_SIGNAL != new_signal:
#                 PENDING_SIGNAL = new_signal
#                 PENDING_TIME = datetime.now()
#                 new_signal = LAST_DECISION_SIGNAL
#             else:
#                 LAST_DECISION_SIGNAL = new_signal
#                 PENDING_SIGNAL = None
#                 PENDING_TIME = None

#         res_package = {
#             "signal": new_signal,
#             "market_state": "STRONG_TREND_UP" if new_signal == "BULLISH" else ("STRONG_TREND_DOWN" if new_signal == "BEARISH" else "RANGE"),
#             "summary": f"ℹ️ {new_signal} (R²:{r2_lev:.2f}) (KODEX:{slope_lev:.2f}) Vol:({current_volume/avg_volume:.1f}x)",
#             "slope_lev": slope_lev,
#         }

#         log_strategy_snapshot_to_db(slope_lev, r2_lev, res_package["signal"], res_package["market_state"])
#         return res_package

#     except Exception as e:
#         log_to_file(f"❌ [분석 엔진 에러]: {e}")
#         return None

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
# 🧠 [알고리즘 엔진] analyze_slope_trend_strategy (TRIX 필터 및 MA 이격도 연동)
# ==============================================================================
# def analyze_slope_trend_strategy(df_lev, df_inv):
#     global LAST_DECISION_SIGNAL, LAST_SIGNAL_TIME
#     global PENDING_SIGNAL, PENDING_TIME

#     COOL_DOWN_MINUTES = 3
#     MIN_R2_THRESHOLD = 0.6
#     DYNAMIC_R2_THRESHOLD = 0.3
#     VOLUME_WINDOW = 5
#     VOLUME_MULTIPLIER = 1.5

#     try:
#         if df_lev is None or df_lev.empty:
#             log_to_file("ℹ️ [알고리즘 연산 스킵] 입력 데이터가 불완전합니다.")
#             return None

#         # 1. OLS 기울기와 R² 연산
#         slope_lev, r2_lev = calculate_slope_and_r2(df_lev, column='stck_prpr', window=5)

#         # 2. TRIX 상승 여부 필터 계산
#         _, is_trix_rising = calculate_trix(df_lev, column='stck_prpr', n=12)

#         # 3. 20일 이동평균선 근처(예: ±0.3% 이격도 이내) 위치 여부 검증
#         is_near_ma, ma_disparity = check_ma_proximity(df_lev, column='stck_prpr', ma_period=20, threshold_pct=0.3)

#         # 4. 거래량 필터 연산
#         avg_volume = df_lev['cntg_vol'].iloc[-(VOLUME_WINDOW+1):-1].mean()
#         current_volume = df_lev['cntg_vol'].iloc[-1]
#         if pd.isna(avg_volume) or avg_volume <= 0:
#             avg_volume = 1.0
            
#         is_volume_spike = current_volume >= (avg_volume * VOLUME_MULTIPLIER)
#         target_r2_threshold = DYNAMIC_R2_THRESHOLD if is_volume_spike else MIN_R2_THRESHOLD

#         # 5. R² 추세 신뢰도 검증
#         if r2_lev < target_r2_threshold:
#             log_to_file(f"⛔[필터링] 노이즈 과다 (R²:{r2_lev:.2f} / 요구기준:{target_r2_threshold:.2f}) - 판단 보류")
#             return {
#                 "signal": "NEUTRAL",
#                 "market_state": "RANGE",
#                 "summary": f"Ⓘ 박스권(R²:{r2_lev:.2f})",
#                 "slope_lev": slope_lev,
#             }

#         # 6. 임계값 설정
#         th_buy = float(LIVE_CONFIG.get('BUY_SLOPE_THRESHOLD') or LIVE_CONFIG.get('AI_BUY_SLOPE_THRESHOLD') or 0.14)
#         th_sell = float(LIVE_CONFIG.get('SELL_SLOPE_THRESHOLD') or LIVE_CONFIG.get('AI_SELL_SLOPE_THRESHOLD') or -0.08)

#         # 7. 3중 복합 조건 매수 필터링 (OLS 상승 + TRIX 상승 + MA 근처)
#         raw_signal = "NEUTRAL"

#         if slope_lev >= th_buy:
#             # 💡 [3중 필터 매수 진입] 
#             # Condition 1: OLS 기울기 상승 (slope_lev >= th_buy)
#             # Condition 2: TRIX 상승 중 (is_trix_rising == True)
#             # Condition 3: 가격이 이동평균선 근처에 위치 (is_near_ma == True)
#             if is_trix_rising and is_near_ma:
#                 # 단기 고점 과열 추격매수 가드
#                 recent_high = float(df_lev['stck_prpr'].tail(5).max())
#                 current_price = float(df_lev['stck_prpr'].iloc[-1])

#                 if current_price > recent_high * 1.003:
#                     log_to_file(f"⛔ [추격매수 금지] 필터 만족했으나 고점 과열로 제한 (현재가: {current_price})")
#                     raw_signal = "NEUTRAL"
#                 else:
#                     raw_signal = "BULLISH"
#                     log_to_file(f"🎯 [매수 승인] OLS 상승({slope_lev:.2f}) + TRIX 상승 + MA 근접(이격도:{ma_disparity:.2f}%)")
#                     log_to_sheet_col(18, f"🎯 [매수 필터 통과] OLS+TRIX 상승 / MA 이격:{ma_disparity:.2f}%")
#             else:
#                 log_to_file(
#                     f"⏳ [매수 보류] OLS 조건만 만족. "
#                     f"TRIX상승:{is_trix_rising} | MA근접:{is_near_ma}(이격:{ma_disparity:.2f}%)"
#                 )
#                 raw_signal = "NEUTRAL"

#         elif slope_lev <= th_sell:
#             raw_signal = "BEARISH"

#         # 8. 신호 확정 처리
#         new_signal = raw_signal

#         if new_signal != LAST_DECISION_SIGNAL:
#             if new_signal == "NEUTRAL":
#                 PENDING_SIGNAL = None
#                 PENDING_TIME = None
#             elif is_volume_spike and new_signal != "NEUTRAL":
#                 log_to_file(f"🚀 [수급 폭발] 거래량 폭증! 즉시 진입 확정: {new_signal}")
#                 LAST_DECISION_SIGNAL = new_signal
#                 PENDING_SIGNAL = None
#                 PENDING_TIME = None
#             elif PENDING_SIGNAL != new_signal:
#                 PENDING_SIGNAL = new_signal
#                 PENDING_TIME = datetime.now()
#                 new_signal = LAST_DECISION_SIGNAL
#             else:
#                 LAST_DECISION_SIGNAL = new_signal
#                 PENDING_SIGNAL = None
#                 PENDING_TIME = None

#         res_package = {
#             "signal": new_signal,
#             "market_state": "STRONG_TREND_UP" if new_signal == "BULLISH" else ("STRONG_TREND_DOWN" if new_signal == "BEARISH" else "RANGE"),
#             "summary": f"ℹ️ {new_signal} (R²:{r2_lev:.2f}) (OLS:{slope_lev:.2f}) TRIX_UP:{is_trix_rising} MA_NEAR:{is_near_ma}",
#             "slope_lev": slope_lev,
#         }

#         log_strategy_snapshot_to_db(slope_lev, r2_lev, res_package["signal"], res_package["market_state"])
#         return res_package

#     except Exception as e:
#         log_to_file(f"❌ [분석 엔진 에러]: {e}")
#         return None
# def analyze_slope_trend_strategy(df_lev, df_inv):
    global LAST_DECISION_SIGNAL, LAST_SIGNAL_TIME
    global PENDING_SIGNAL, PENDING_TIME

    COOL_DOWN_MINUTES = 3
    MIN_R2_THRESHOLD = 0.6
    DYNAMIC_R2_THRESHOLD = 0.3
    VOLUME_WINDOW = 5
    VOLUME_MULTIPLIER = 1.5
    ACCEL_THRESHOLD = 0.0  # 노이즈 차단을 위해 필요시 0.01 등으로 상향 가능
    # Tip: 상단에 정의된 ACCEL_THRESHOLD = 0.0 변수를 0.0으로 두면 '단순 상승세 지속' 조건이 되며, 
    # 0.005~0.01 수준으로 소폭 올리면 진짜 폭발하는 장대양봉 수급만 골라내는 정밀 필터로 작동하게 됩니다!
    
    try:
        if df_lev is None or df_lev.empty:
            log_to_file("ℹ️ [알고리즘 연산 스킵] 입력 데이터가 불완전합니다.")
            return None

        # 1. OLS 기울기, 가속도(2차 미분), R² 연산 (calculate_slope_and_accel 함수 호출)
        slope_lev, slope_prev, accel_lev, r2_lev = calculate_slope_and_accel(df_lev, column='stck_prpr', window=5)

        # 2. TRIX 상승 여부 필터 계산
        _, is_trix_rising = calculate_trix(df_lev, column='stck_prpr', n=12)

        # 3. 20일 이동평균선 근처(예: ±0.3% 이격도 이내) 위치 여부 검증
        is_near_ma, ma_disparity = check_ma_proximity(df_lev, column='stck_prpr', ma_period=20, threshold_pct=0.3)

        # 4. 거래량 필터 연산
        avg_volume = df_lev['cntg_vol'].iloc[-(VOLUME_WINDOW+1):-1].mean()
        current_volume = df_lev['cntg_vol'].iloc[-1]
        if pd.isna(avg_volume) or avg_volume <= 0:
            avg_volume = 1.0
            
        is_volume_spike = current_volume >= (avg_volume * VOLUME_MULTIPLIER)
        target_r2_threshold = DYNAMIC_R2_THRESHOLD if is_volume_spike else MIN_R2_THRESHOLD

        # 5. R² 추세 신뢰도 검증
        if r2_lev < target_r2_threshold:
            log_to_file(f"⛔[필터링] 노이즈 과다 (R²:{r2_lev:.2f} / 요구기준:{target_r2_threshold:.2f}) - 판단 보류")
            return {
                "signal": "NEUTRAL",
                "market_state": "RANGE",
                "summary": f"Ⓘ 박스권(R²:{r2_lev:.2f})",
                "slope_lev": slope_lev,
                "accel_lev": accel_lev,
            }

        # 6. 임계값 설정
        th_buy = float(LIVE_CONFIG.get('BUY_SLOPE_THRESHOLD') or LIVE_CONFIG.get('AI_BUY_SLOPE_THRESHOLD') or 0.14)
        th_sell = float(LIVE_CONFIG.get('SELL_SLOPE_THRESHOLD') or LIVE_CONFIG.get('AI_SELL_SLOPE_THRESHOLD') or -0.08)

        # 7. 4중 복합 조건 매수 필터링 (OLS 상승 + 가속도 양수 + TRIX 상승 + MA 근처)
        raw_signal = "NEUTRAL"

        if slope_lev >= th_buy:
            # 💡 [4중 필터 매수 진입] 
            # Condition 1: OLS 기울기 상승 (slope_lev >= th_buy)
            # Condition 2: 추세 가속도 증가 (accel_lev > ACCEL_THRESHOLD)
            # Condition 3: TRIX 상승 중 (is_trix_rising == True)
            # Condition 4: 가격이 이동평균선 근처에 위치 (is_near_ma == True)
            
            is_accel_valid = accel_lev > ACCEL_THRESHOLD

            if is_accel_valid and is_trix_rising and is_near_ma:
                # 단기 고점 과열 추격매수 가드
                recent_high = float(df_lev['stck_prpr'].tail(5).max())
                current_price = float(df_lev['stck_prpr'].iloc[-1])

                if current_price > recent_high * 1.003:
                    log_to_file(f"⛔ [추격매수 금지] 필터 만족했으나 고점 과열로 제한 (현재가: {current_price})")
                    raw_signal = "NEUTRAL"
                else:
                    raw_signal = "BULLISH"
                    log_to_file(f"🎯 [매수 승인] OLS상승({slope_lev:.2f}) + 가속도증가({accel_lev:+.3f}) + TRIX상승 + MA근접(이격도:{ma_disparity:.2f}%)")
                    log_to_sheet_col(18, f"🎯 [매수 필터 통과] OLS+가속도+TRIX 상승 / MA 이격:{ma_disparity:.2f}%")
            else:
                log_to_file(
                    f"⏳ [매수 보류] OLS조건 만족 / "
                    f"가속도증가:{is_accel_valid}({accel_lev:+.3f}) | TRIX상승:{is_trix_rising} | MA근접:{is_near_ma}(이격:{ma_disparity:.2f}%)"
                )
                raw_signal = "NEUTRAL"

        elif slope_lev <= th_sell:
            raw_signal = "BEARISH"

        # 8. 신호 확정 처리
        new_signal = raw_signal

        if new_signal != LAST_DECISION_SIGNAL:
            if new_signal == "NEUTRAL":
                PENDING_SIGNAL = None
                PENDING_TIME = None
            elif is_volume_spike and new_signal != "NEUTRAL":
                log_to_file(f"🚀 [수급 폭발] 거래량 폭증! 즉시 진입 확정: {new_signal}")
                LAST_DECISION_SIGNAL = new_signal
                PENDING_SIGNAL = None
                PENDING_TIME = None
            elif PENDING_SIGNAL != new_signal:
                PENDING_SIGNAL = new_signal
                PENDING_TIME = datetime.now()
                new_signal = LAST_DECISION_SIGNAL
            else:
                LAST_DECISION_SIGNAL = new_signal
                PENDING_SIGNAL = None
                PENDING_TIME = None

        res_package = {
            "signal": new_signal,
            "market_state": "STRONG_TREND_UP" if new_signal == "BULLISH" else ("STRONG_TREND_DOWN" if new_signal == "BEARISH" else "RANGE"),
            "summary": f"ℹ️ {new_signal} (R²:{r2_lev:.2f}) (OLS:{slope_lev:.2f}/Acc:{accel_lev:+.3f}) TRIX_UP:{is_trix_rising} MA_NEAR:{is_near_ma}",
            "slope_lev": slope_lev,
            "accel_lev": accel_lev,
        }

        log_strategy_snapshot_to_db(slope_lev, r2_lev, res_package["signal"], res_package["market_state"])
        return res_package

    except Exception as e:
        log_to_file(f"❌ [분석 엔진 에러]: {e}")
        return None
def analyze_slope_trend_strategy(df_lev, df_inv):
    global LAST_DECISION_SIGNAL, LAST_SIGNAL_TIME
    global PENDING_SIGNAL, PENDING_TIME

    COOL_DOWN_MINUTES = 3
    MIN_R2_THRESHOLD = 0.6
    DYNAMIC_R2_THRESHOLD = 0.3
    VOLUME_WINDOW = 5
    VOLUME_MULTIPLIER = 1.5
    ACCEL_THRESHOLD = 0.0  # 노이즈 차단을 위해 필요시 0.01 등으로 상향 가능
    
    # 🎯 [신규] 손익비(Risk/Reward) 최소 기준 설정
    # 1.0 = Risk와 Reward가 동일 (1.0 미만은 손실폭이 기대수익보다 크므로 차단)
    MIN_RR_RATIO = 1.0 

    try:
        if df_lev is None or df_lev.empty:
            log_to_file("ℹ️ [알고리즘 연산 스킵] 입력 데이터가 불완전합니다.")
            return None

        # 1. OLS 기울기, 가속도(2차 미분), R² 연산 (calculate_slope_and_accel 함수 호출)
        slope_lev, slope_prev, accel_lev, r2_lev = calculate_slope_and_accel(df_lev, column='stck_prpr', window=5)

        # 2. TRIX 상승 여부 필터 계산
        _, is_trix_rising = calculate_trix(df_lev, column='stck_prpr', n=12)

        # 3. 20일 이동평균선 근처(예: ±0.3% 이격도 이내) 위치 여부 검증
        is_near_ma, ma_disparity = check_ma_proximity(df_lev, column='stck_prpr', ma_period=20, threshold_pct=0.3)

        # 4. 거래량 필터 연산
        avg_volume = df_lev['cntg_vol'].iloc[-(VOLUME_WINDOW+1):-1].mean()
        current_volume = df_lev['cntg_vol'].iloc[-1]
        if pd.isna(avg_volume) or avg_volume <= 0:
            avg_volume = 1.0
            
        is_volume_spike = current_volume >= (avg_volume * VOLUME_MULTIPLIER)
        target_r2_threshold = DYNAMIC_R2_THRESHOLD if is_volume_spike else MIN_R2_THRESHOLD

        # 5. R² 추세 신뢰도 검증
        if r2_lev < target_r2_threshold:
            log_to_file(f"⛔[필터링] 노이즈 과다 (R²:{r2_lev:.2f} / 요구기준:{target_r2_threshold:.2f}) - 판단 보류")
            return {
                "signal": "NEUTRAL",
                "market_state": "RANGE",
                "summary": f"Ⓘ 박스권(R²:{r2_lev:.2f})",
                "slope_lev": slope_lev,
                "accel_lev": accel_lev,
            }

        # 6. 임계값 설정
        th_buy = float(LIVE_CONFIG.get('BUY_SLOPE_THRESHOLD') or LIVE_CONFIG.get('AI_BUY_SLOPE_THRESHOLD') or 0.14)
        th_sell = float(LIVE_CONFIG.get('SELL_SLOPE_THRESHOLD') or LIVE_CONFIG.get('AI_SELL_SLOPE_THRESHOLD') or -0.08)

        # 7. 5중 복합 조건 매수 필터링 (OLS 상승 + 가속도 양수 + TRIX 상승 + MA 근처 + 손익비 적합)
        raw_signal = "NEUTRAL"

        if slope_lev >= th_buy:
            is_accel_valid = accel_lev > ACCEL_THRESHOLD

            if is_accel_valid and is_trix_rising and is_near_ma:
                current_price = float(df_lev['stck_prpr'].iloc[-1])
                recent_high = float(df_lev['stck_prpr'].tail(5).max())
                recent_low = float(df_lev['stck_prpr'].tail(5).min())

                # 💡 [손익비(Risk/Reward) 계산]
                risk = current_price - recent_low      # 손절폭 (현재가 - 최근저점)
                reward = recent_high - current_price    # 기대수익 (최근고점 - 현재가)

                # 분모 0 예방 및 손익비 비율 산정 (Reward / Risk)
                rr_ratio = (reward / risk) if risk > 0 else 0.0

                # ⛔ 1) 단기 고점 과열 추격매수 가드
                if current_price > recent_high * 1.003:
                    log_to_file(f"⛔ [추격매수 금지] 필터 만족했으나 고점 과열로 제한 (현재가: {current_price})")
                    raw_signal = "NEUTRAL"

                # ⛔ 2) 손익비(Risk vs Reward) 필터링
                elif risk >= reward or rr_ratio < MIN_RR_RATIO:
                    log_to_file(
                        f"⛔ [손익비 불량] 진입 금지 (Risk:{risk:,.0f}원 >= Reward:{reward:,.0f}원 | "
                        f"R/R 비율:{rr_ratio:.2f})"
                    )
                    raw_signal = "NEUTRAL"

                # 🎯 모든 필터 통과 시 매수 승인
                else:
                    raw_signal = "BULLISH"
                    log_to_file(
                        f"🎯 [매수 승인] OLS상승({slope_lev:.2f}) + 가속도증가({accel_lev:+.3f}) + "
                        f"손익비 합격(Risk:{risk:,.0f}원 < Reward:{reward:,.0f}원, R/R:{rr_ratio:.2f}) + "
                        f"TRIX상승 + MA근접(이격도:{ma_disparity:.2f}%)"
                    )
                    log_to_sheet_col(18, f"🎯 [매수 필터 통과] R/R:{rr_ratio:.2f} (Risk:{risk:,.0f}원 / Reward:{reward:,.0f}원)")
            else:
                log_to_file(
                    f"⏳ [매수 보류] OLS조건 만족 / "
                    f"가속도증가:{is_accel_valid}({accel_lev:+.3f}) | TRIX상승:{is_trix_rising} | MA근접:{is_near_ma}(이격:{ma_disparity:.2f}%)"
                )
                raw_signal = "NEUTRAL"

        elif slope_lev <= th_sell:
            raw_signal = "BEARISH"

        # 8. 신호 확정 처리
        new_signal = raw_signal

        if new_signal != LAST_DECISION_SIGNAL:
            if new_signal == "NEUTRAL":
                PENDING_SIGNAL = None
                PENDING_TIME = None
            elif is_volume_spike and new_signal != "NEUTRAL":
                log_to_file(f"🚀 [수급 폭발] 거래량 폭증! 즉시 진입 확정: {new_signal}")
                LAST_DECISION_SIGNAL = new_signal
                PENDING_SIGNAL = None
                PENDING_TIME = None
            elif PENDING_SIGNAL != new_signal:
                PENDING_SIGNAL = new_signal
                PENDING_TIME = datetime.now()
                new_signal = LAST_DECISION_SIGNAL
            else:
                LAST_DECISION_SIGNAL = new_signal
                PENDING_SIGNAL = None
                PENDING_TIME = None

        res_package = {
            "signal": new_signal,
            "market_state": "STRONG_TREND_UP" if new_signal == "BULLISH" else ("STRONG_TREND_DOWN" if new_signal == "BEARISH" else "RANGE"),
            "summary": f"ℹ️ {new_signal} (R²:{r2_lev:.2f}) (OLS:{slope_lev:.2f}/Acc:{accel_lev:+.3f}) TRIX_UP:{is_trix_rising} MA_NEAR:{is_near_ma}",
            "slope_lev": slope_lev,
            "accel_lev": accel_lev,
        }

        log_strategy_snapshot_to_db(slope_lev, r2_lev, res_package["signal"], res_package["market_state"])
        return res_package

    except Exception as e:
        log_to_file(f"❌ [분석 엔진 에러]: {e}")
        return None
            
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
# 💰 [주문 집행 엔진] execute_slope_trend_trade (익절 체크 최상위 전면 수정)
# ==============================================================================
# def execute_slope_trend_trade(decision_package, df_lev, df_inv):
#     """
#     [역할] 분석된 시그널 패키지를 수신하여 계좌 잔고 대조 후, 
#     실제 증권사 주문 집행, 텔레그램 발송 및 스프레드시트 업데이트를 담당합니다.
#     """
#     global spreadsheet, TRADING_SHUTDOWN_TODAY
#     global LAST_ORDER_SIGNAL
    
#     if decision_package is None:
#         return

#     # 분석 패키지 변수 바인딩
#     signal = decision_package["signal"]
#     market_state = decision_package["market_state"]
#     summary_txt = decision_package["summary"]
#     slope_lev = decision_package["slope_lev"]
    
#     try:
#         # 먼저 실시간 잔고와 가격 데이터를 로드하여 익절 검사 준비
#         total_eval, cash, holdings = fetch_account_balance()

#          # [가드 1순위] 시스템 안정화 대기 가드 (이제 익절 체크보다 아래에 위치하므로 안심하셔도 됩니다)
#         if not check_stabilization():
#             send_telegram_message("🚫 시스템 안정화 대기 중 (진입 불가)")
#             return
        
#         # ==========================================
#         # 🧠 AI 장세 가드: RANGE인 경우 거래 안 함
#         # ==========================================
#         if LIVE_CONFIG.get("AI_MARKET_STATE") == "RANGE":
#             LIVE_CONFIG.update({
#                 "TREND_DIRECTION": "NEUTRAL", 
#                 "MARKET_STATE": "RANGE", 
#                 "SUMMARY": f"🚫 AI 분석 결과 박스권 횡보장(RANGE)으로 판단되어 신규 진입을 제한합니다. ({summary_txt})"
#             })
#             if LAST_ORDER_SIGNAL != "NEUTRAL":
#                 send_telegram_message("🚫 <b>[AI 장세 가드]</b> 현재 시장이 횡보(RANGE) 상태이므로 매매를 진행하지 않습니다.")
#                 LAST_ORDER_SIGNAL = "NEUTRAL"
#             return
#         # ==========================================

#         # 🛑 [가드 2순위] 일일 누적 손실 셧다운 체크
#         if TRADING_SHUTDOWN_TODAY:
#             LIVE_CONFIG.update({
#                 "TREND_DIRECTION": "NEUTRAL", 
#                 "MARKET_STATE": "SHUTDOWN", 
#                 "SUMMARY": "🚫 3회 누적 손실 제한으로 금일 매매 종료 (진입 불가)"
#             })
#             send_telegram_message("🚫 3회 누적 손실 제한으로 금일 매매 종료 (진입 불가)")
#             return

#         # ⏱️ [가드 3순위] 오전 09:00 ~ 09:20 까지 시초가 변동성 보호 가드, 09:20 부터 첫 주문 가능함
#         current_time_str = datetime.now().strftime("%H%M")
#         if "0900" <= current_time_str < "0920" :
#             LIVE_CONFIG.update({
#                 "TREND_DIRECTION": "NEUTRAL", 
#                 "MARKET_STATE": "EARLY_MARKET_GUARD",
#                 "SUMMARY": "⏱️ 장 초반 20분간 매매 동결 가드 작동 중"
#             })
#             send_telegram_message("⏱️ 장 초반 20분간 매매 동결 가드 작동 중")
#             return

#         # 3. 상태 변수 재로드 및 검증
#         state = load_trading_state()
#         if "ENTRY_COUNT" not in state: 
#             state["ENTRY_COUNT"] = {}

#         if total_eval <= 0:
#             log_to_file("❌ 총평가금액 조회 실패로 주문 프로세스 중단")
#             return

#         # 4. 📢 텔레그램 돌파 시점 알림 핸들러
#         if LAST_ORDER_SIGNAL != signal:
#             if signal == "BULLISH":
#                 send_telegram_message(f"↗️ 상방 추세 매수 신호\nKODEX:{slope_lev:.4f}%\n")
#                 log_to_sheet_col(18, f"↗️ 상방 추세 매수 신호\nKODEX:{slope_lev:.4f}%\n")
#             elif signal == "BEARISH":
#                 send_telegram_message(f"↘️ 하방 추세 매수 신호\nKODEX:{slope_lev:.4f}%")
#                 log_to_sheet_col(18, f"↘️ 하방 추세 매수 신호\nKODEX:{slope_lev:.4f}%")
#             LAST_ORDER_SIGNAL = signal

#         # *. 🛒 주문 프로세스 분기 집행
#         if signal == "BULLISH":
#             LIVE_CONFIG.update({
#                 "MARKET_STATE": "STRONG_TREND_UP",
#                 "TREND_DIRECTION": "BULLISH", 
#                 "SUMMARY": summary_txt
#             })
#             current_entry_cnt = state["ENTRY_COUNT"].get(KOR_LEV, 0)
            
#             if KOR_INV in holdings and holdings[KOR_INV]['qty'] > 0:
#                 old_cash = cash
#                 success_sell = execute_market_order(KOR_INV, 'SELL', holdings[KOR_INV]['qty'])
#                 if success_sell:
#                     inv_qty_sold = holdings[KOR_INV]['qty']
#                     inv_sell_price = float(df_inv['stck_prpr'].iloc[-1]) if df_inv is not None else 0
#                     total_eval, cash, holdings = fetch_account_balance()
#                     log_trade_event_to_db(KOR_INV, "SELL", inv_qty_sold, inv_sell_price, "TREND_SWITCH_TO_BULLISH(CLEAR)")
#                     log_to_file(f"❌ 매도 후 잔고 갱신 cash={cash:,}")

#             if KOR_LEV not in holdings or holdings[KOR_LEV]['qty'] == 0:
#                 current_price_lev = float(str(df_lev['stck_prpr'].iloc[-1]).replace(",", ""))
#                 qty_to_buy = get_buy_possible_qty(KOR_LEV, current_price_lev)

#                 if qty_to_buy > 0:
#                     old_cash = cash
#                     success = execute_market_order(KOR_LEV, 'BUY', qty=qty_to_buy)
#                     if success:
#                         total_eval, cash, holdings = wait_for_cash(old_cash)
#                         state["ENTRY_COUNT"][KOR_LEV] = current_entry_cnt + 1
#                         state.setdefault("PEAK_RETURN", {})[KOR_LEV] = 0
#                         save_trading_state(state)
#                         send_telegram_message(f"ℹ️ [주문 실행 완료-매수] 종목명: KODEX 레버리지 | 수량: {qty_to_buy}주")
#                         log_to_sheet_col(17,f"ℹ️ [주문 실행 완료-매수] 종목명: KODEX 레버리지 | 수량: {qty_to_buy}주")
#                         LAST_ORDER_SIGNAL = "BULLISH"
#                         log_trade_event_to_db(KOR_LEV, "BUY", qty_to_buy, current_price_lev, "TREND_SIGNAL_BULLISH(ENTRY)")

#         elif signal == "BEARISH":
#             LIVE_CONFIG.update({
#                 "MARKET_STATE": "STRONG_TREND_DOWN",
#                 "TREND_DIRECTION": "BEARISH", 
#                 "SUMMARY": summary_txt
#             })
#             current_entry_cnt = state["ENTRY_COUNT"].get(KOR_INV, 0)

#             if KOR_LEV in holdings and holdings[KOR_LEV]['qty'] > 0:
#                 old_cash = cash
#                 # ⚡ 로컬 변수 미선언 버그 방지를 위해 기본값 우선 바인딩
#                 lev_sell_price = float(df_lev['stck_prpr'].iloc[-1]) if df_lev is not None and not df_lev.empty else 0
#                 if execute_market_order(KOR_LEV, 'SELL', holdings[KOR_LEV]['qty']):
#                     lev_qty_sold = holdings[KOR_LEV]['qty']
#                     lev_sell_price = float(df_lev['stck_prpr'].iloc[-1]) if df_lev is not None else 0
#                     total_eval, cash, holdings = fetch_account_balance()
#                     log_trade_event_to_db(KOR_LEV, "SELL", lev_qty_sold, lev_sell_price, "TREND_SWITCH_TO_BULLISH(CLEAR)")
#                     log_to_file(f"❌ 매도 후 잔고 갱신 cash={cash:,}")

#             if KOR_INV not in holdings or holdings[KOR_INV]['qty'] == 0:
#                 current_price_inv = float(df_inv['stck_prpr'].iloc[-1])
#                 if current_price_inv > 0:
#                     qty_to_buy = get_buy_possible_qty(KOR_INV, current_price_inv)

#                     if qty_to_buy > 0:
#                         old_cash = cash
#                         success = execute_market_order(KOR_INV, 'BUY', qty=qty_to_buy)
#                         if success:
#                             total_eval, cash, holdings = wait_for_cash(old_cash)
#                             state["ENTRY_COUNT"][KOR_INV] = current_entry_cnt + 1
#                             state.setdefault("PEAK_RETURN", {})[KOR_INV] = 0
#                             save_trading_state(state)
#                             send_telegram_message(f"ℹ️ [주문 실행 완료-매수] 종목명: KODEX 인버스 | 수량: {qty_to_buy}주")
#                             log_to_sheet_col(17,f"ℹ️ [주문 실행 완료-매수] 종목명: KODEX 인버스 | 수량: {qty_to_buy}주")
#                             LAST_ORDER_SIGNAL = "BEARISH"
#                             log_trade_event_to_db(KOR_INV, "BUY", qty_to_buy, current_price_inv, "TREND_SIGNAL_BEARISH(ENTRY)")    

#         else:
#             LIVE_CONFIG.update({
#                 "TREND_DIRECTION": "NEUTRAL", 
#                 "MARKET_STATE": "RANGE",
#                 "SUMMARY": f"ℹ️ 박스권 KODEX:{slope_lev:.4f}% "
#             })
#             LAST_ORDER_SIGNAL = "NEUTRAL"

#         # 📊 구글 스프레드시트 동기화 기록
#         if spreadsheet is not None:
#             try:
#                 trading_sheet = spreadsheet.worksheet("TRADING")
#                 KST = timezone(timedelta(hours=9))
#                 now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")
                
#                 row_data = [
#                     now_str, 
#                     LIVE_CONFIG["AI_MARKET_STATE"],
#                     LIVE_CONFIG["AI_TREND_DIRECTION"],
#                     LIVE_CONFIG["AI_TRAILING_START_PERCENT"], 
#                     LIVE_CONFIG["AI_TRAILING_STOP_PERCENT"], 
#                     LIVE_CONFIG["AI_HARD_STOP_PERCENT"],
#                     LIVE_CONFIG["AI_BUY_SLOPE_THRESHOLD"], 
#                     LIVE_CONFIG["AI_SELL_SLOPE_THRESHOLD"],
#                     LIVE_CONFIG["MARKET_STATE"],    
#                     LIVE_CONFIG["TREND_DIRECTION"],          
#                     LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0),
#                     LIVE_CONFIG["TRAILING_START_PERCENT"],  
#                     LIVE_CONFIG["TRAILING_STOP_PERCENT"], 
#                     LIVE_CONFIG["HARD_STOP_PERCENT"], 
#                     LIVE_CONFIG["BUY_SLOPE_THRESHOLD"],      
#                     LIVE_CONFIG["SELL_SLOPE_THRESHOLD"],     
#                     LIVE_CONFIG["DECISION"],                 
#                     LIVE_CONFIG["SUMMARY"],                  
#                     "",
#                 ]
#                 trading_sheet.insert_row(row_data, 2)
#             except Exception as e:
#                 log_to_file(f"❌ [TRADING 시트 업데이트 실패]: {e}")
            
#         LIVE_CONFIG["KODEX_SLOPE"] = slope_lev

#     except Exception as e:
#         log_to_file(f"❌ [주문 집행 엔진 내부 오류]: {e}")

# ==============================================================================
# 🎯 [4번 항목] analyze_v_shape_strategy 및 execute_v_shape_trade (기존 로직 보존)
# ==============================================================================
import numpy as np

def analyze_v_shape_strategy(df_lev, df_inv):
    """
    [알고리즘 엔진 2] 장기 V자 반등 & 역V자 피크아웃 감지 전용 (15분 이하 제거 / 노이즈 극소화)
    """
    # 💡 15분 이하 배제 -> 20분, 30분, 40분, 60분 장기 윈도우 구성
    ruler_windows = [20, 30, 40, 60]
    max_window = max(ruler_windows)
    
    # 🚀 최소 데이터 요구량 검증 (60분 윈도우 사용 시 최소 61개 필요 = 장 시작 후 1시간 뒤부터 작동)
    if df_lev is None or len(df_lev) < (max_window + 1) or df_inv is None:
        return None

    prices_lev = df_lev['stck_prpr'].values
    p_now = prices_lev[-1]
    
    v_signal = "일반"
    inverted_v_signal = "일반"
    
    # 💡 윈도우별 반등 인정 최소 변동 폭 (장기 윈도우일수록 변동 폭 요구치를 높임)
    target_ratios = {
        20: 0.007,  # 0.7%
        30: 0.008,  # 0.8%
        40: 0.010,  # 1.0%
        60: 0.012   # 1.2%
    }
    
    for w in ruler_windows:
        p_prev = prices_lev[-(w + 1)]
        
        # 장기 패턴인 만큼 시점 오차 허용 범위를 0.25%(0.0025)로 미세 조정
        allowed_gap = 0.0025
        if abs(p_now - p_prev) / p_prev > allowed_gap: 
            continue
        
        interval_prices = prices_lev[-(w + 1):]
        min_in = np.min(interval_prices)
        max_in = np.max(interval_prices)
        
        target_ratio = target_ratios.get(w, 0.008)
        
        # V자 감지 (장기 추세이므로 직전 캔들 대비 확실한 상방 흐름 확인)
        if (p_prev - min_in) / p_prev >= target_ratio and prices_lev[-1] > prices_lev[-3]:
            v_signal = f"V자 반등 ({w}분)"
            break
            
        # 역V자 감지
        if (max_in - p_prev) / p_prev >= target_ratio and prices_lev[-1] < prices_lev[-3]:
            inverted_v_signal = f"역V자 하락 ({w}분)"
            break
            
    return {
        "signal": "BULLISH" if "V자" in v_signal else ("BEARISH" if "역V자" in inverted_v_signal else "NEUTRAL"),
        "v_signal": v_signal,
        "inverted_v_signal": inverted_v_signal
    }

def execute_unified_trend_and_v_trade(decision_package, df_lev, df_inv):
    """
    [통합 주문 집행 엔진] 
    기울기 추세와 V자 전략을 한곳에서 제어하여 중복 주문(Double-Buy)을 원천 차단합니다.
    """
    global LAST_POSITION_SWITCH_TIME
    
    # ⏱️ [시간 가드] 09:10 이전 신규 매수 제한
    current_time_str = datetime.now().strftime("%H%M")
    if "0900" <= current_time_str < "0910":
        return
    
    # 1. 딕셔너리에서 모든 신호 추출
    signal = decision_package.get("signal", "NEUTRAL")
    v_sig = decision_package.get("v_signal", "NEUTRAL")
    inv_v_sig = decision_package.get("inverted_v_signal", "NEUTRAL")
    
    # 잔고 및 보유 상태 실시간 조회 (방어벽)
    total_eval, cash, holdings = fetch_account_balance()
    has_lev = KOR_LEV in holdings and holdings[KOR_LEV]['qty'] > 0
    has_inv = KOR_INV in holdings and holdings[KOR_INV]['qty'] > 0
    state = load_trading_state()

    # V자 전략용 10분 가드 체크
    time_elapsed = datetime.now() - LAST_POSITION_SWITCH_TIME
    v_shape_allowed = time_elapsed >= timedelta(minutes=10)

    final_target = None
    target_reason = ""
    entry_type = ""

    # 🛒 [A. 레버리지(LEV) 진입 판단]
    if not has_lev:  # 이미 레버리지가 없을 때만 진입 허용
        recent_high = float(df_lev['stck_prpr'].tail(5).max())
        current_price = float(df_lev['stck_prpr'].iloc[-1])

        # 추격매수 가드 검사
        if current_price > recent_high * 1.003:
            log_to_file(
                f"⛔ [매수 가드] 단기 고점 추격매수 방지 발동 (현재가:{current_price} > 최고가기준:{recent_high * 1.003:.1f})"
            )
        else:
            # 1순위: V자 반등
            if "V자" in v_sig and v_shape_allowed:
                final_target = KOR_LEV
                target_reason = f"⚡ V자 급반등 포착 ({v_sig})"
                entry_type = "V_SHAPE"
            # 2순위: 기울기 추세 상승
            elif signal == "BULLISH":
                final_target = KOR_LEV
                target_reason = "📈 기울기 추세 상승 전환"
                entry_type = "TREND"

    # 🛒 [B. 인버스(INV) 진입 판단]
    # ALLOW_INVERSE가 True일 때만 인버스 진입 로직을 탑니다.
    if ALLOW_INVERSE and not has_inv and final_target is None:
        if "역V자" in inv_v_sig and v_shape_allowed:
            final_target = KOR_INV
            target_reason = f"⚡ 역V자 피크 포착 ({inv_v_sig})"
            entry_type = "V_SHAPE"
        elif signal == "BEARISH":
            final_target = KOR_INV
            target_reason = "📉 기울기 추세 하락 전환"
            entry_type = "TREND"

    # 🛒 [C. 통합 주문 실행 및 스위칭]
    if final_target == KOR_LEV:
        log_to_file(f"🚨 [통합 엔진] 레버리지 매수 전환 결정 -> 사유: {target_reason}")
        if has_inv: 
            log_to_file("ℹ️ [탈출] 기존 인버스 잔고 전량 매도")
            log_to_sheet_col(17,"ℹ️ [탈출] 기존 인버스 잔고 전량 매도")
            # execute_market_order(KOR_INV, 'SELL', holdings[KOR_INV]['qty'])
            # time.sleep(1.5)
            # _, _, holdings = fetch_account_balance() # 청산 후 잔고 동기화
        
        # current_price_lev = float(df_lev['stck_prpr'].iloc[-1])  
        # qty = get_buy_possible_qty(KOR_LEV, df_lev['stck_prpr'].iloc[-1])
        # if qty > 0 and execute_market_order(KOR_LEV, 'BUY', qty):
        #     if entry_type == "V_SHAPE":
        #         LAST_POSITION_SWITCH_TIME = datetime.now()
        #     state["ENTRY_REASON"] = entry_type
        #     save_trading_state(state)
        #     send_telegram_message(f"🔥 [{entry_type}] 레버리지 매수 집행 완료\n사유: {target_reason}")
        #     log_to_sheet_col(17,f"🔥 [{entry_type}] 레버리지 매수 집행 완료\n사유: {target_reason}")

    elif final_target == KOR_INV:
        log_to_file(f"🚨 [통합 엔진] 인버스 매수 전환 결정 -> 사유: {target_reason}")
        if has_lev: 
            log_to_file("ℹ️ [탈출] 기존 레버리지 잔고 전량 매도")         
            log_to_sheet_col(17,"ℹ️ [탈출] 기존 레버리지 잔고 전량 매도")              
        #     execute_market_order(KOR_LEV, 'SELL', holdings[KOR_LEV]['qty'])
        #     time.sleep(1.5)
        #     _, _, holdings = fetch_account_balance() # 청산 후 잔고 동기화
            
        # qty = get_buy_possible_qty(KOR_INV, df_inv['stck_prpr'].iloc[-1])
        # if qty > 0 and execute_market_order(KOR_INV, 'BUY', qty):
        #     if entry_type == "V_SHAPE":
        #         LAST_POSITION_SWITCH_TIME = datetime.now()
        #     state["ENTRY_REASON"] = entry_type
        #     save_trading_state(state)
        #     send_telegram_message(f"ℹ️ [{entry_type}] 인버스 매수 집행 완료\n사유: {target_reason}")
        #     log_to_sheet_col(17,f"ℹ️ [{entry_type}] 인버스 매수 집행 완료\n사유: {target_reason}")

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
            LIVE_CONFIG.get("AI_MARKET_STATE", "RANGE"),
            LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL"),
            # LIVE_CONFIG.get("CONFIDENCE_SCORE", 0.0),
            
            LIVE_CONFIG.get("AI_TRAILING_START_PERCENT", 0.5), 
            LIVE_CONFIG.get("AI_TRAILING_STOP_PERCENT", 0.1), 
            LIVE_CONFIG.get("AI_HARD_STOP_PERCENT", 0.5),        
            
            LIVE_CONFIG.get("AI_BUY_SLOPE_THRESHOLD", 1.5), 
            LIVE_CONFIG.get("AI_SELL_SLOPE_THRESHOLD", 2.0),        
                            
            LIVE_CONFIG.get("MARKET_STATE", "RANGE"),
            LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL"),
            LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0), # 👈 HARD_STOP_PERCENT 바로 뒤에 저장
            
            LIVE_CONFIG.get("TRAILING_START_PERCENT", 0.5),
            LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.1),
            LIVE_CONFIG.get("HARD_STOP_PERCENT", 0.5),

            LIVE_CONFIG.get("BUY_SLOPE_THRESHOLD", 0.06),
            LIVE_CONFIG.get("SELL_SLOPE_THRESHOLD", -0.06),
        
            LIVE_CONFIG.get("DECISION","SETTING 동기화 완료"),
            LIVE_CONFIG.get("SUMMARY", "SETTING 동기화 완료"),  # J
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

        # 4. BUY_SLOPE_THRESHOLD
        if sheet_dict.get("BUY_SLOPE_THRESHOLD", "").strip() != "":
            LIVE_CONFIG['BUY_SLOPE_THRESHOLD'] = float(sheet_dict["BUY_SLOPE_THRESHOLD"])
        elif GEMINI_ENABLED and LIVE_CONFIG.get("AI_BUY_SLOPE_THRESHOLD") is not None:
            LIVE_CONFIG['BUY_SLOPE_THRESHOLD'] = LIVE_CONFIG['AI_BUY_SLOPE_THRESHOLD']

        # 5. SELL_SLOPE_THRESHOLD
        if sheet_dict.get("SELL_SLOPE_THRESHOLD", "").strip() != "":
            LIVE_CONFIG['SELL_SLOPE_THRESHOLD'] = float(sheet_dict["SELL_SLOPE_THRESHOLD"])
        elif GEMINI_ENABLED and LIVE_CONFIG.get("AI_SELL_SLOPE_THRESHOLD") is not None:
            LIVE_CONFIG['SELL_SLOPE_THRESHOLD'] = LIVE_CONFIG['AI_SELL_SLOPE_THRESHOLD']
            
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
        log_to_file(f"업로드 시작 rows={len(df)}")

        ws = spreadsheet.worksheet("TRADE_SHEET")

        # 최신 gspread 라이브러리 포맷 및 오류 방지를 위한 구조 변경
        data_to_upload = [df.columns.tolist()] + df.fillna("").values.tolist()
        ws.update(range_name="A1", values=data_to_upload)

        log_to_file("✅ TRADE_SHEET 업데이트 완료")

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
    📊 가로 누적형 구조의 SNAPSHOT 시트에서 최신 미국 데이터를 가져옵니다.
    - 최신 행(Index 1, 2번째 줄)을 '현재가'로 간주합니다.
    - 그 직전 과거 행(Index 2, 3번째 줄)을 '전일종가'로 간주합니다.
    - 종목(컬럼명)들을 행 단위의 DataFrame('종목명', '티커', '현재가', '전일종가')으로 재구조화하여 반환합니다.
    """
    global spreadsheet
    if spreadsheet is None: 
        load_config_from_google_sheet()
        
    try:
        # 1. SNAPSHOT 시트의 전체 데이터 로드
        sheet_data = spreadsheet.worksheet("SNAPSHOT").get_all_values() 
        if len(sheet_data) <= 2: 
            # 헤더와 데이터 2개 이상(현재가용 최신행 + 전일종가용 과거행)이 필수
            log_to_file("ℹ️ [fetch_and_prepare_sheet_data_usa] 비교 분석을 위한 충분한 SNAPSHOT 데이터 행이 부족합니다.")
            return None
            
        # 2. 컬럼 정의 및 데이터 분리
        headers = [col.strip() for col in sheet_data[0]]  # 헤더(자산군 티커명들)
        latest_row = sheet_data[1]    # 가장 최신 시점 (현재가 데이터)
        previous_row = sheet_data[2]  # 직전 수집 시점 (전일종가 대용 데이터)
        
        # 3. 가로형 행 데이터를 분석용 세로 DataFrame 포맷으로 재구조화
        processed_records = []
        
        # 첫 번째 컬럼인 'date'는 제외하고 각 자산(티커)별로 루프 실행
        for i in range(1, len(headers)):
            ticker = headers[i]
            if not ticker:
                continue
                
            try:
                # 콤마, 공백, 화폐 기호($) 제거 후 실수로 안전하게 변환
                current_val = re.sub(r'[₩\$,\s]', '', str(latest_row[i]))
                current_price = float(current_val) if current_val else None
                
                prev_val = re.sub(r'[₩\$,\s]', '', str(previous_row[i]))
                prev_price = float(prev_val) if prev_val else None
            except ValueError:
                # 숫자가 아닌 빈 텍스트나 이상 문자가 들어있는 경우 예외 처리 후 skip
                continue
                
            if current_price is not None:
                processed_records.append({
                    "종목명": ticker,
                    "티커": ticker,
                    "현재가": current_price,
                    "전일종가": prev_price
                })
        
        # 4. 분석에 최적화된 DataFrame 생성
        final_df = pd.DataFrame(processed_records)
        
        if final_df.empty:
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
    ####################################################
    # global call_counter
    # call_counter += 1  # 함수가 호출될 때마다 1씩 증가
    # # 카운터가 홀수(1, 3, 5, 7...)일 때. return
    # # ✅ 수정 코드: 홀수 회차일 때는 None을 반환하여 상위 함수에서 안전하게 방어하도록 수정
    # if call_counter % 2 == 1:
    #     return None
    ####################################################
    # 1. 각각의 데이터프레임을 텍스트로 변환 (최근 데이터 위주로 슬라이싱)
    kor_data_to_text = df_lev.tail(200).to_string(index=False)
    usa_data_to_text = df_usa.tail(3).to_string(index=False) 
    """
    df_lev: 한국 데이터프레임
    """
 
    prompt = (
        "당신은 대한민국 대표 ETF(KODEX 200 지수 ETF / KODEX 인버스) 자동매매 시스템을 위한 최상위 퀀트 전략 생성 AI입니다.\n"
        "장세가 횡보 박스권(RANGE)인지, 추세장인지를 정밀하게 판단하여 리스크를 극도로 통제하고, "
        "AI_TREND_DIRECTION을 'BULLISH', 'BEARISH' 중 하나로 정확히 판별해야 합니다.\n\n"

        "[제공되는 입력 데이터 설명]\n"
        "1. TRADE_SHEET: 최근 5분봉(window=12) 시계열 데이터입니다. 가격 등락, 이평선 돌파 여부, 거래량 급증/급감 패턴을 시각적 차트 분석 관점으로 해석하십시오.\n"
        "2. SNAPSHOT_SHEET: 전일 마감된 미국 뉴욕 증시 주요 지표(EWY, USDKRW, NVDA, MU, SOXX, SAMSUNG 등)로, 글로벌 수급의 선행 모멘텀 방향성을 판별합니다.\n\n"

        "=================================================\n"
        "[분석 대상 데이터 1: TRADE_SHEET]\n"
        f"{kor_data_to_text}\n\n"
        "[분석 대상 데이터 2: SNAPSHOT_SHEET (전일 미국 증시 데이터)]\n"
        f"{usa_data_to_text}\n"
        "=================================================\n\n"

        "[분석 및 판단 가이드라인 (5분봉 환경 최적화)]\n"
        "- 5분봉은 변동성이 높고 신호 노이즈가 잦으므로, 거래량과 이동평균선의 정배열/역배열을 면밀히 살피어 노이즈를 필터링하십시오.\n"
        "- 가격 변화 폭이 좁고 확실한 지지/저항선 내 움직임이라면 AI_MARKET_STATE를 반드시 'RANGE'로 설정하십시오.\n"
        "- [★미국 증시 선행 필터 적용 규칙]\n"
        "  한국 증시는 미국 반도체/지수 데이터와 높은 동 커플링 경향을 보입니다.\n"
        "  SNAPSHOT_SHEET 지표(EWY, SOXX, NVDA 등)가 일제히 하락했거나 환율(USDKRW)이 급등한 경우, 장 초반 국내 5분봉의 일시적 상승은 '기술적 반등(노이즈)'일 확률이 매우 높습니다.\n"
        "  따라서 미국 증시와 반대되는 방향('BULLISH')을 제시할 때는 국내 5분봉의 거래량 폭발 및 강력한 이평선 돌파 등 명확한 반등 근거가 있을 때만 신중히 판단하십시오.\n\n"

        "=================================================\n"
        "[출력 항목 정의 및 제약 범위]\n"
        "1. AI_MARKET_STATE: STRONG_TREND_UP, TREND_UP, RANGE, BREAKOUT, REVERSAL, TREND_DOWN, STRONG_TREND_DOWN, HIGH_VOLATILITY, LOW_VOLATILITY 중 엄격히 택 1\n"
        "2. AI_TREND_DIRECTION: 'BULLISH', 'BEARISH', 'NEUTRAL' 중 엄격히 택 1\n"
        "3. CONFIDENCE_SCORE: AI_TREND_DIRECTION 판단에 대한 확신을 0 ~ 100 사이의 정수(퍼센트)로 기재\n"
        "4. AI_SUMMARY: 시장 상황, 주요 지지/저항선, 매매 주의점을 정리한 친근한 한국어 경어체 2~3문장 요약\n\n"

        "=================================================\n"
        "[출력 규칙] - 반드시 준수\n"
        "- 반드시 마크다운 코드 블록(```json ... ```)을 사용하여 아래 JSON 구조만 출력하십시오.\n"
        "- JSON의 Key와 Value는 완벽히 유효해야 하며, 자연어 설명이나 주석(// 등)을 절대 포함하지 마십시오.\n\n"

        "```json\n"
        "{\n"
        '  "AI_MARKET_STATE": "RANGE",\n'
        '  "AI_TREND_DIRECTION": "NEUTRAL",\n'
        '  "CONFIDENCE_SCORE": 80,\n'
        '  "AI_SUMMARY": "요약 문장을 입력하세요."\n'
        "}\n"
        "```"
    )
 
    # 1. 모델명을 원하는 lite 모델로 변경 (예: gemini-3.5-flash-lite)
    # 2. config 옵션에 response_mime_type="application/json"을 명시적으로 주입
    from google.genai import types
    response = ai_client.models.generate_content(
        model='gemini-2.5-flash',        
        #model='gemini-3.5-flash',  # 사용량이 많아 , 어쩔수 없이 배제...
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json"  # 💡 AI가 무조건 JSON 구조만 뱉도록 강제
        )
    )
    return response

# ==============================================================================
# 📥 제미나이 JSON 응답 파싱 및 '참고용' 데이터 적재 (실시간 매매 영향 無)
# daily_data_sync_and_ai_job
# ==============================================================================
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
            log_to_file("ℹ️ [AI 스케줄러] 구글 시트(SNAPSHOT)에 USA 데이터가 없어 작업을 중단합니다.")
            return
        ###########################################################################################
        log_to_file("🧠 제미나이 AI 모델에 시황 분석 요청 중...")
        # 함수에 2개 다 던지기
        response = request_gemini_market_analysis(df_lev_sheet, df_usa_sheet)
        if not response or not response.text: 
            log_to_file("❌ [AI 스케줄러] 제미나이 응답이 비어있습니다. 이전 값을 유지합니다.")
            return

        # ----------------------------------------------------
        # 🛡️ [안전 가드 구조 적용] 데이터 정형화 및 유효성 검증 단계
        # ----------------------------------------------------
        ai_text = response.text.strip()
        cleaned_json = re.sub(r"```json|```", "", ai_text).strip()
        parsed_ai = json.loads(cleaned_json)
        
        # 제미나이 응답 결과에서 필수 데이터가 누락되었거나 비어있는지 1차 검증
        required_keys = ["AI_MARKET_STATE", "AI_TREND_DIRECTION", "AI_TRAILING_START_PERCENT", "AI_TRAILING_STOP_PERCENT", "AI_HARD_STOP_PERCENT"]
        if not all(k in parsed_ai for k in required_keys) or not parsed_ai.get("AI_MARKET_STATE"):
            log_to_file("❌ [AI 스케줄러] 제미나이 반환 JSON 데이터가 불완전합니다. 이전 값을 유지합니다.")
            return
        # ----------------------------------------------------

        # 완벽하게 파싱에 성공한 경우에만 변수 할당 진행
        LIVE_CONFIG["AI_MARKET_STATE"] = parsed_ai.get("AI_MARKET_STATE")
        LIVE_CONFIG["AI_TREND_DIRECTION"] = parsed_ai.get("AI_TREND_DIRECTION")
        # 문자열로 올 수 있는 확신도(예: "95" 또는 "95%")를 안전하게 숫자로 변환
        conf_raw = str(parsed_ai.get("CONFIDENCE_SCORE", 0)).replace("%", "").strip()
        LIVE_CONFIG["CONFIDENCE_SCORE"] = float(conf_raw) / 100.0 if float(conf_raw) > 1.0 else float(conf_raw)
        
        LIVE_CONFIG["AI_SUMMARY"] = parsed_ai.get("AI_SUMMARY", "")
        
        LIVE_CONFIG["AI_TRAILING_START_PERCENT"] = float(parsed_ai.get("AI_TRAILING_START_PERCENT", 1.0))
        LIVE_CONFIG["AI_TRAILING_STOP_PERCENT"] = float(parsed_ai.get("AI_TRAILING_STOP_PERCENT", 1.0))
        LIVE_CONFIG["AI_HARD_STOP_PERCENT"] = float(parsed_ai.get("AI_HARD_STOP_PERCENT", 1.0))
        LIVE_CONFIG["AI_BUY_SLOPE_THRESHOLD"] = float(parsed_ai.get("AI_BUY_SLOPE_THRESHOLD", 0.14))
        LIVE_CONFIG["AI_SELL_SLOPE_THRESHOLD"] = float(parsed_ai.get("AI_SELL_SLOPE_THRESHOLD", -0.08))

        # 가이드용 수치 세팅 파싱
        ai_trigger = max(0.40, float(parsed_ai.get("AI_TRAILING_START_PERCENT", 1.0)))
        ai_trailing = max(0.30, float(parsed_ai.get("AI_TRAILING_STOP_PERCENT", 1.0)))
        ai_hard_stop_pct = float(parsed_ai.get("AI_HARD_STOP_PERCENT", 1.0)) 
        
        ai_buy_th = float(parsed_ai.get("AI_BUY_SLOPE_THRESHOLD", 0.22))
        ai_sell_th = float(parsed_ai.get("AI_SELL_SLOPE_THRESHOLD", -0.20))

        # 📝 AI 추천 베이스라인 백업 적재
        BASELINE_CONFIG["AI_TRAILING_START_PERCENT"] = round(ai_trigger, 3)
        BASELINE_CONFIG["AI_TRAILING_STOP_PERCENT"] = round(ai_trailing, 3) 
        BASELINE_CONFIG["AI_HARD_STOP_PERCENT"] = round(ai_hard_stop_pct, 3)
        BASELINE_CONFIG["AI_BUY_SLOPE_THRESHOLD"] = round(ai_buy_th, 3) 
        BASELINE_CONFIG["AI_SELL_SLOPE_THRESHOLD"] = round(ai_sell_th, 3)

        # LIVE_CONFIG 백업 및 연동 수치 실시간 갱신
        LIVE_CONFIG["AI_TRAILING_START_PERCENT"] = BASELINE_CONFIG["AI_TRAILING_START_PERCENT"]
        LIVE_CONFIG["AI_TRAILING_STOP_PERCENT"] = BASELINE_CONFIG["AI_TRAILING_STOP_PERCENT"]
        LIVE_CONFIG["AI_HARD_STOP_PERCENT"] = BASELINE_CONFIG["AI_HARD_STOP_PERCENT"]
        LIVE_CONFIG["AI_BUY_SLOPE_THRESHOLD"] = BASELINE_CONFIG["AI_BUY_SLOPE_THRESHOLD"]
        LIVE_CONFIG["AI_SELL_SLOPE_THRESHOLD"] = BASELINE_CONFIG["AI_SELL_SLOPE_THRESHOLD"]
        
        # =============================================================================
        # 🎯 [핵심 수정] 사용자 설정 유무 확인 후 LIVE_CONFIG 반영 (사용자 설정 최우선)
        # =============================================================================
        # 구글 시트의 SETTING 탭 데이터를 실시간으로 다시 가져와 딕셔너리로 만듭니다.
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
            LIVE_CONFIG["TRAILING_START_PERCENT"] = BASELINE_CONFIG["AI_TRAILING_START_PERCENT"]
            log_to_file(f"🧠 [AI 동기화] Trailing Start -> 제미나이 추천값 적용: {LIVE_CONFIG['TRAILING_START_PERCENT']}%")

        # 2. TRAILING_STOP_PERCENT
        if sheet_dict.get("TRAILING_STOP_PERCENT", "").strip() != "":
            LIVE_CONFIG['TRAILING_STOP_PERCENT'] = float(sheet_dict["TRAILING_STOP_PERCENT"])
            log_to_file(f"👤 [AI 동기화] Trailing Stop -> 사용자 설정 유지: {LIVE_CONFIG['TRAILING_STOP_PERCENT']}%")
        else:
            LIVE_CONFIG["TRAILING_STOP_PERCENT"] = BASELINE_CONFIG["AI_TRAILING_STOP_PERCENT"]
            log_to_file(f"🧠 [AI 동기화] Trailing Stop -> 제미나이 추천값 적용: {LIVE_CONFIG['TRAILING_STOP_PERCENT']}%")

        # 3. HARD_STOP_PERCENT
        if sheet_dict.get("HARD_STOP_PERCENT", "").strip() != "":
            LIVE_CONFIG['HARD_STOP_PERCENT'] = float(sheet_dict["HARD_STOP_PERCENT"])
            log_to_file(f"👤 [AI 동기화] Hard Stop -> 사용자 설정 유지: {LIVE_CONFIG['HARD_STOP_PERCENT']}%")
        else:
            LIVE_CONFIG["HARD_STOP_PERCENT"] = BASELINE_CONFIG["AI_HARD_STOP_PERCENT"]
            log_to_file(f"🧠 [AI 동기화] Hard Stop -> 제미나이 추천값 적용: {LIVE_CONFIG['HARD_STOP_PERCENT']}%")

        # 4. BUY_SLOPE_THRESHOLD
        if sheet_dict.get("BUY_SLOPE_THRESHOLD", "").strip() != "":
            LIVE_CONFIG['BUY_SLOPE_THRESHOLD'] = float(sheet_dict["BUY_SLOPE_THRESHOLD"])
            log_to_file(f"👤 [AI 동기화] Buy Slope -> 사용자 설정 유지: {LIVE_CONFIG['BUY_SLOPE_THRESHOLD']}%")
        else:
            LIVE_CONFIG["BUY_SLOPE_THRESHOLD"] = BASELINE_CONFIG["AI_BUY_SLOPE_THRESHOLD"]
            log_to_file(f"🧠 [AI 동기화] Buy Slope -> 제미나이 추천값 적용: {LIVE_CONFIG['BUY_SLOPE_THRESHOLD']}%")

        # 5. SELL_SLOPE_THRESHOLD
        if sheet_dict.get("SELL_SLOPE_THRESHOLD", "").strip() != "":
            LIVE_CONFIG['SELL_SLOPE_THRESHOLD'] = float(sheet_dict["SELL_SLOPE_THRESHOLD"])
            log_to_file(f"👤 [AI 동기화] Sell Slope -> 사용자 설정 유지: {LIVE_CONFIG['SELL_SLOPE_THRESHOLD']}%")
        else:
            LIVE_CONFIG["SELL_SLOPE_THRESHOLD"] = BASELINE_CONFIG["AI_SELL_SLOPE_THRESHOLD"]
            log_to_file(f"🧠 [AI 동기화] Sell Slope -> 제미나이 추천값 적용: {LIVE_CONFIG['SELL_SLOPE_THRESHOLD']}%")

        if spreadsheet is not None:
            try:
                trading_sheet = spreadsheet.worksheet("TRADING")
                
                row_data = [
                    "GEMINI ANALYSIS", 
                    LIVE_CONFIG["AI_MARKET_STATE"], 
                    LIVE_CONFIG["AI_TREND_DIRECTION"], 
                    # LIVE_CONFIG["CONFIDENCE_SCORE"],
                    LIVE_CONFIG["AI_TRAILING_START_PERCENT"], 
                    LIVE_CONFIG["AI_TRAILING_STOP_PERCENT"], 
                    LIVE_CONFIG["AI_HARD_STOP_PERCENT"],
                    LIVE_CONFIG["AI_BUY_SLOPE_THRESHOLD"], 
                    LIVE_CONFIG["AI_SELL_SLOPE_THRESHOLD"],

                    LIVE_CONFIG["MARKET_STATE"],      
                    LIVE_CONFIG["TREND_DIRECTION"],      
                    LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0), # 👈 HARD_STOP_PERCENT 바로 뒤에 저장
                    LIVE_CONFIG["TRAILING_START_PERCENT"], 
                    LIVE_CONFIG["TRAILING_STOP_PERCENT"], 
                    LIVE_CONFIG["HARD_STOP_PERCENT"],
                    
                    LIVE_CONFIG["BUY_SLOPE_THRESHOLD"],      
                    LIVE_CONFIG["SELL_SLOPE_THRESHOLD"], 

                    LIVE_CONFIG["DECISION"],                       
                    LIVE_CONFIG["AI_SUMMARY"],  # SUMMRY 칸에 AI_SUMMARY 내용을 기록

                ]
                trading_sheet.insert_row(row_data, 2)
            except: pass
           
        send_telegram_message(
            f"🧠 <b>AI 시장 분석 동기화 완료 (사용자 설정 우선)</b>\n\n"
            f"📊 상태 : {LIVE_CONFIG['AI_MARKET_STATE']}\n"
            f"🎯 방향 : {LIVE_CONFIG['AI_TREND_DIRECTION'].upper()}\n"
            f"🔥 확신도 : {LIVE_CONFIG['CONFIDENCE_SCORE']*100:.1f}%\n"
            f"📈 Trailing Start: {LIVE_CONFIG['TRAILING_START_PERCENT']:.2f}% (AI 추천: {BASELINE_CONFIG['AI_TRAILING_START_PERCENT']:.2f}%)\n"
            f"📉 Trailing Stop: {LIVE_CONFIG['TRAILING_STOP_PERCENT']:.2f}% (AI 추천: {BASELINE_CONFIG['AI_TRAILING_STOP_PERCENT']:.2f}%)\n"
            f"🔴 Hard Stop : {LIVE_CONFIG['HARD_STOP_PERCENT']:.2f}% (AI 추천: {BASELINE_CONFIG['AI_HARD_STOP_PERCENT']:.2f}%)\n" 
            f"🎯 Buy Slope: {LIVE_CONFIG['BUY_SLOPE_THRESHOLD']:.2f}% (AI 추천: {BASELINE_CONFIG['AI_BUY_SLOPE_THRESHOLD']:.2f}%)\n"
            f"🎯 Sell Slope: {LIVE_CONFIG['SELL_SLOPE_THRESHOLD']:.2f}% (AI 추천: {BASELINE_CONFIG['AI_SELL_SLOPE_THRESHOLD']:.2f}%)\n"
            f"🌟 SUMMARY : {LIVE_CONFIG['AI_SUMMARY']}" 
        )
     
    except Exception as e: 
        err_msg = str(e)
        truncated_msg = f"{err_msg[:100]}..." if len(err_msg) > 100 else err_msg
        log_to_file(f"❌ [AI 동기화 작업 에러] JSON 파싱 혹은 데이터 포맷 불일치로 기존 설정을 보존합니다. 에러내용: {e}")
        log_to_sheet_col(17, f"❌ [AI 동기화 작업 실패]: '{truncated_msg}'")

# ==============================================================================
# ⏱️ [신규 추가] 제미나이 장중 10분 주기 정기 자동 분석 타이머 (하루 약 40회 가동)
# Thread 3
# ==============================================================================
def gemini_timer_thread():
    global PREV_MARKET_STATE
    
    log_to_file("⏱️ [AI 스마트 타이머] 가동 시작 (09:10 정기 분석 + 장세 전환 감지 모드)\n")
    
    if not GEMINI_ENABLED:
        return

    # 오늘 09:10 분석을 실행했는지 기록하는 변수
    last_scheduled_date = None
    
    # AI 호출 쿨타임 관리 (마지막 호출 시각 기록)
    last_call_time = None
    COOLTIME_MINUTES = 10  # 💡 원하시는 쿨타임(분 단위)을 설정하세요. (예: 30분, 60분)

    while True:
        try:
            if not IS_ENGINE_RUNNING:
                time.sleep(10)
                continue

            now = datetime.now()
            today_str = now.strftime("%Y-%m-%d")
            current_time_str = now.strftime("%H%M")
            
            # 평일 장중(09:00 ~ 15:30) 외에는 1분 단위 대기
            if now.weekday() >= 5 or not ("0900" <= current_time_str <= "1530"):
                time.sleep(60)
                continue

            current_state = CURRENT_MARKET_STATE  
            
            # 조건 1) 매일 09:10분 정기 실행
            is_time_for_910 = ("0910" <= current_time_str <= "1530") and (last_scheduled_date != today_str)
            
            # 조건 2) 장세 변경 감지
            is_state_changed = (PREV_MARKET_STATE is not None) and (current_state != PREV_MARKET_STATE)

            # 💡 쿨타임 체킹: 마지막 호출 후 설정한 시간(분)이 지났는지 검증
            is_cooltime_passed = True
            if last_call_time is not None:
                elapsed_minutes = (now - last_call_time).total_seconds() / 60
                if elapsed_minutes < COOLTIME_MINUTES:
                    is_cooltime_passed = False

            if is_time_for_910 or is_state_changed:
                # 09:10 정기 분석이거나, 쿨타임이 지난 장세 변화일 때만 호출
                if is_time_for_910 or is_cooltime_passed:
                    if is_time_for_910:
                        log_to_file(f"⏰ [09:10 정기 실행] AI 시황 분석을 시작합니다.")
                        send_telegram_message("⏰ <b>[정기 AI 분석]</b> 09:10(또는 실행 시점) 장중 정기 AI 시황 분석을 진행합니다.")
                        last_scheduled_date = today_str  # 오늘자 09:10 실행 완료 처리
                    
                    elif is_state_changed:
                        log_to_file(f"ℹ️ [장세 전환 트리거] {PREV_MARKET_STATE} ➡️ {current_state} -> AI 분석 집행")
                        send_telegram_message(f"ℹ️ <b>[장세 전환 감지]</b> 시장 상태가 <code>{PREV_MARKET_STATE}</code>에서 <code>{current_state}</code>(으)로 변경되어 AI 정밀 시황 분석을 진행합니다.")
                        log_to_sheet_col(18, f"ℹ️ [장세 전환 감지] 시장 상태가 {PREV_MARKET_STATE}에서 {current_state}(으)로 변경되어 AI 정밀 시황 분석을 진행합니다.")
                    
                    # 현재 장세 상태 업데이트 및 AI 분석 실행
                    PREV_MARKET_STATE = current_state
                    last_call_time = now  # 💡 AI 호출 시각 업데이트
                    daily_data_sync_and_ai_job()

                else:
                    # 장세는 변했지만 쿨타임 때문에 스킵하는 경우 (로그만 남기고 PREV_MARKET_STATE만 업데이트)
                    log_to_file(f"⏳ [장세 전환 감지 스킵] {PREV_MARKET_STATE} ➡️ {current_state} (쿨타임 {COOLTIME_MINUTES}분 미경과로 AI 분석 생략)")
                    PREV_MARKET_STATE = current_state

            # 상태 초기화: 최초 가동 시 PREV_MARKET_STATE가 None이면 현재 상태로 기준 설정
            if PREV_MARKET_STATE is None:
                PREV_MARKET_STATE = current_state

            # 1분 단위 체크
            time.sleep(60)

        except Exception as e:
            log_to_file(f"❌ [AI 동적 타이머 루프 예외]: {e}")
            time.sleep(10)    

# ==============================================================================
# 📥 텔레그램 명령어 수신 핸들러 (유지)
# Thread 4
# ==============================================================================
def telegram_bot_thread():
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
                        f"📐 <b>[분봉 미시] OLS 엔진</b>\n"
                        f" 📉 실시간 상태: {LIVE_CONFIG.get('MARKET_STATE', 'RANGE')}\n"
                        f" ⚡ 실시간 신호: {LIVE_CONFIG.get('TREND_DIRECTION', 'NEUTRAL')}\n"
                        f" 📈 KODEX 레버리지 기울기: {sl_lev:.2f}%\n"
                        f" 🎯 (매수 진입 임계치: {LIVE_CONFIG.get('BUY_SLOPE_THRESHOLD', 0.12)}%)\n"
                        f" 🎯 (매도 진입 임계치: {LIVE_CONFIG.get('SELL_SLOPE_THRESHOLD', -0.12)}%)\n"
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
                    log_to_sheet_col(17,f"📌 매수가능수량 확인 종목={target_ticker} | 수량={qty_to_buy}")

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
                        log_to_sheet_col(17,f"ℹ️ 수동 진입 완료: {stock_name} {qty_to_buy}주 추가 물량 확보 성공.")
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
        threading.Thread(target=data_fetch_and_sheet_sync_thread, daemon=True).start()
        
        # 2. 초고속 실시간 손절/익절 감시 워커 ⚡ (3초 주기)
        threading.Thread(target=realtime_stop_loss_fast_thread, daemon=True).start()

        # 3. AI 장중 제미나이 정기 동적 스케줄링 타이머 스레드  (약10분 주기)
        threading.Thread(target=gemini_timer_thread, daemon=True).start()
        
        # 4. 텔레그램 메신저 명령어 리스너 스레드
        threading.Thread(target=telegram_bot_thread, daemon=True).start()
        
        while True: 
            time.sleep(1)


    except Exception as e:
        print(f"❌ [치명적 오류] 서버 시작 실패: {e}")
        import traceback
        traceback.print_exc()