# -*- coding: utf-8 -*-
# server.py
#
VERSION = "v22.0.2"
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
KOR_LEV = "069500"              # 매매 타겟: KODEX 200 
KOR_INV = "114800"              # 매매 타겟: KODEX 인버스
#--------------------------------------------------------------------
# 디버깅/테스트용 (True면 장외·주말에도 강제 실행)
# FORCE_RUN_OUTSIDE_MARKET = True   # ← 테스트할 때만 True, 실전에서는 False
FORCE_RUN_OUTSIDE_MARKET = False   # ← 테스트할 때만 True, 실전에서는 False

# Gemini enable - True 로 해야만 실행됨..
# GEMINI_ENABLED = True  # Gemini 실행 함.
GEMINI_ENABLED = False   # Gemini 실행 중단.
#
# [글로벌 설정 영역]
# True  : 퀀트 단독 매매 (제미나이는 모니터링 로그만 남김)
# False : 제미나이(AI) 우선 하이브리드 매매
USE_ONLY_QUANT = True
#
# 당일 매매 진행 단계 관리 (0: 장시작 전, 1: 최초매수완료, 2: 인버스스위칭완료, 3: 레버리지스위칭완료, 4: 장마감청산완료)
# MAX_DAILY_TRADES = 100   # 하루 최대 매매 실행 횟수 제한 - 1 트랜잭선이 2회가 됨.(2x5)
MAX_DAILY_TRADES = 50   # 하루 최대 매매 실행 횟수 제한 - 1 트랜잭선이 2회가 됨.(2x5)

#--------------------------------------------------------------------

TODAY_TRADE_COUNT = 0   # 당일 실행된 매매 횟수 카운터
COL_DECI = 18
COL_SUMM = 19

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
# 현재 보유 방향
CURRENT_POSITION = "NEUTRAL"      # NONE / LEV / INV

# AI 분석 완료 신호를 전달할 이벤트 객체
ai_analysis_event = threading.Event()
#
def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f: return json.load(f)
    raise FileNotFoundError("❌ config.json을 찾을 수 없습니다.")

CONFIG = load_config()
#################################################################################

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
    "CURRENT_POSITION":"NEUTRAL",
    # 🧠 [AI 일간 거시 영역]
    "AI_MARKET_STATE":"RANGE",  # 실시간 엔진 상태 (STRONG_TREND_UP / STRONG_TREND_DOWN / RANGE)
    "AI_TREND_DIRECTION":"NEUTRAL", # 실시간 수식 신호 (BULLISH / BEARISH / NEUTRAL)
    "CONFIDENCE_SCORE": 75.0, 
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
            log_to_file("❌ [매수 실패] 레버리지 현재가를 가져오지 못함")
            return

        # Case A: 반대 포지션(인버스) 보유 중 -> 사전 검증 후 스위칭
        if KOR_INV in holdings and holdings[KOR_INV]["qty"] > 0:
            qty = holdings[KOR_INV]["qty"]
            
            # (필요시 상승장 사전 검증 로직이 있다면 여기에 배치)
            
            log_to_file(f"🔄 [포지션 스위칭] BULLISH 신호 감지 -> 인버스 {qty}주 매도 후 레버리지 전환 시작")
            log_to_sheet_col(COL_SUMM, f"🔄 [포지션 스위칭] 인버스 {qty}주 매도 후 레버리지 전환")
            send_telegram_message(f"🔄 <b>[스위칭]</b> 인버스({KOR_INV}) {qty}주 매도 후 레버리지 전환을 시작합니다.")
            
            old_cash = cash
            if execute_order(KOR_INV, "SELL", qty):
                total_eval, cash, holdings = wait_for_cash(old_cash)
            else:
                log_to_file("❌ [스위칭 실패] 인버스 매도 주문 실패로 레버리지 신규 매수를 중단합니다.")
                send_telegram_message("❌ [스위칭 실패] 인버스 매도 주문 실패로 스위칭을 중단합니다.")
                return

        # Case B: 이미 레버리지를 보유 중인 경우 -> 중복 매수 스킵
        if KOR_LEV in holdings:
            log_to_file("ℹ️ 이미 레버리지 포지션을 보유 중입니다. 추가 매수 스킵.")
            return

        # Case C: 신규 레버리지 매수 집행
        current_price_lev = float(df_lev['stck_prpr'].iloc[-1])

        bought_any = False
        for attempt in range(1, 4):
            qty = get_buy_possible_qty(KOR_LEV, current_price_lev)
            if qty <= 0:
                if attempt == 1:
                    log_to_file(f"❌ [매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주 (예수금 부족 또는 동기화 지연)")
                    log_to_sheet_col(COL_SUMM, f"❌ [매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주")
                    send_telegram_message(f"❌ [매수 실패] 레버리지({KOR_LEV}) 매수 가능 수량 0주")
                break

            log_to_file(f"🚀 [신규 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")
            log_to_sheet_col(COL_SUMM, f"🚀 [신규 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")
            send_telegram_message(f"🚀 [신규 매수 {attempt}차] 레버리지({KOR_LEV}) {qty}주 매수 실행")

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
            log_to_file(f"🧹 [{KOR_LEV}] 스위칭/신규 매수 완료 - PEAK_RETURN 0.0% 초기화")

        return

    # =========================================================================
    # 📉 2. BEARISH (하락장 신호 -> 인버스 스위칭/매수)
    # =========================================================================
    if ai_signal == "BEARISH":
        df_lev = fetch_minutes_only_from_kor(KOR_LEV)
        df_inv = fetch_minutes_only_from_kor(KOR_INV)

        if df_inv is None or df_inv.empty:
            log_to_file("❌ [매수 실패] 인버스 현재가를 가져오지 못함")
            return

        # 🎯 [사전 검증 1] 과낙폭 안전장치 미리 체크! (매도하기 전에 먼저 거름)
        if is_oversold_condition(df_lev, rsi_threshold=32.0, drop_threshold=-1.8):
            msg = "🚨 [과낙폭 경보] 지수가 단기 폭락/과매도 구간입니다. 스위칭 및 추격 인버스 매수를 모두 보류합니다."
            log_to_file(msg)
            log_to_sheet_col(COL_SUMM, msg)
            send_telegram_message(msg)
            return  # 💡 레버리지를 매도하지 않고 기존 보유 상태로 유지 후 즉시 종료

        # Case A: 반대 포지션(레버리지) 보유 중 -> 사전 검증 통과 시 전량 청산 후 스위칭
        if KOR_LEV in holdings and holdings[KOR_LEV]["qty"] > 0:
            qty = holdings[KOR_LEV]["qty"]
            log_to_file(f"🔄 [포지션 스위칭] BEARISH 신호 감지 -> 레버리지 {qty}주 매도 후 인버스 전환 시작")
            log_to_sheet_col(COL_SUMM, f"🔄 [포지션 스위칭] 레버리지 {qty}주 매도 후 인버스 전환")
            send_telegram_message(f"🔄 <b>[스위칭]</b> 레버리지({KOR_LEV}) {qty}주 매도 후 인버스 전환을 시작합니다.")
            
            old_cash = cash
            if execute_order(KOR_LEV, "SELL", qty):
                total_eval, cash, holdings = wait_for_cash(old_cash)
            else:
                log_to_file("❌ [스위칭 실패] 레버리지 매도 주문 실패로 인버스 신규 매수를 중단합니다.")
                send_telegram_message("❌ [스위칭 실패] 레버리지 매도 주문 실패로 스위칭을 중단합니다.")
                return

        # Case B: 이미 인버스를 보유 중인 경우 -> 중복 매수 스킵
        if KOR_INV in holdings:
            log_to_file("ℹ️ 이미 인버스 포지션을 보유 중입니다. 추가 매수 스킵.")
            return

        # Case C: 신규 인버스 매수 집행
        current_price_inv = float(df_inv['stck_prpr'].iloc[-1])

        bought_any = False
        for attempt in range(1, 4):
            qty = get_buy_possible_qty(KOR_INV, current_price_inv)
            if qty <= 0:
                if attempt == 1:
                    log_to_file(f"❌ [매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주 (예수금 부족 또는 동기화 지연)")
                    log_to_sheet_col(COL_SUMM, f"❌ [매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주")
                    send_telegram_message(f"❌ [매수 실패] 인버스({KOR_INV}) 매수 가능 수량 0주")
                break

            log_to_file(f"🚀 [신규 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")
            log_to_sheet_col(COL_SUMM, f"🚀 [신규 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")
            send_telegram_message(f"🚀 [신규 매수 {attempt}차] 인버스({KOR_INV}) {qty}주 매수 실행")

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
            log_to_file(f"🧹 [{KOR_INV}] 스위칭/신규 매수 완료 - PEAK_RETURN 0.0% 초기화")

        return

# ==============================================================================

# import threading
# import time
# import json
# import gspread

# 💡 [전역 변수] 시트 클라이언트 재사용 및 중복 로그 방지용
# GLOBAL_GSPREAD_CLIENT = None
# LAST_LOGGED_STATE = {}  # 열별 마지막 기록 메시지 저장 (중복 호출 차단)
# SHEET_LOCK = threading.Lock()  # 스레드 동시 접근 방지 락

# def get_gspread_sheet():
#     """구글 시트 객체를 전역 재사용하여 인증/연결 API 호출을 최소화"""
#     global GLOBAL_GSPREAD_CLIENT
    
#     with SHEET_LOCK:
#         if GLOBAL_GSPREAD_CLIENT is None:
#             sa_path = globals().get('SERVICE_ACCOUNT') or globals().get('SERVICE_ACCOUNT_FILE') or globals().get('SERVICE_ACCOUNT_PATH')
#             if not sa_path:
#                 return None
            
#             scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
#             try:
#                 from google.oauth2.service_account import Credentials
#                 creds = Credentials.from_service_account_file(sa_path, scopes=scope)
#             except ImportError:
#                 import oauth2client.service_account
#                 creds = oauth2client.service_account.ServiceAccountCredentials.from_json_keyfile_name(sa_path, scope)

#             GLOBAL_GSPREAD_CLIENT = gspread.authorize(creds)
            
#         cfg_path = globals().get('CONFIG_PATH', 'config.json')
#         with open(cfg_path, 'r', encoding='utf-8') as f:
#             cfg = json.load(f)
#         spreadsheet_id = cfg.get("SPREADSHEET_ID")
        
#         return GLOBAL_GSPREAD_CLIENT.open_by_key(spreadsheet_id).worksheet("TRADING")

# ----------------------------------------------------
# 📊 [매매 일지 기록 함수 - 중복 체크 키 개선]
# ----------------------------------------------------

def log_to_sheet_col(col, trade_log_text):
    """
    📊 [구글 시트 TRADING 탭 실시간 매매 일지 기록 - 새 행 추가(insert_row) 방식]
    - 매 호출마다 2행 위치에 새 줄을 삽입하므로 이전 로그가 아래로 깔끔하게 밀려납니다.
    """
    try:
        now_str = dt_module.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")

    # 열 번호 변환 (예: 'R' -> 18, 19 -> 19)
    try:
        if isinstance(col, str) and col.strip().isalpha():
            c_idx = ord(col.strip().upper()[0]) - ord('A') + 1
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

            # 🎯 2행 위치에 새 줄 삽입
            # target_col_idx 크기만큼 빈 문자열 리스트를 만들고 해당 위치에만 값 대입
            new_row_data = [""] * max(target_col_idx, 1)
            new_row_data[0] = str(time_stamp)                   # 1열(A열): 시간
            new_row_data[target_col_idx - 1] = str(log_msg)    # target_col_idx열: 로그 문구

            # USER_ENTERED 옵션을 주어 구글 시트 포맷에 맞게 새 행 삽입
            sheet.insert_row(new_row_data, 2, value_input_option='USER_ENTERED')
            
            # if 'log_to_file' in globals():
            #     log_to_file(f"ℹ️ [시트 새 행 추가 성공] [{time_stamp}] {target_col_idx}번 열 기록 완료")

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

    # 💡 [보호막 1] 스레드 주문 락 (동시에 2개 이상의 스레드가 주문 진입 불가)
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

        # 💡 [보호막 3] 당일 최대 매매 횟수 검사
        if TODAY_TRADE_COUNT >= MAX_DAILY_TRADES:
            log_to_file(f"⛔ [매매 중단] 당일 최대 매매 횟수({TODAY_TRADE_COUNT}/{MAX_DAILY_TRADES}회) 초과로 주문 거부")
            log_to_sheet_col(COL_SUMM, f"⛔ [매매 중단] 당일 최대 매매 횟수({TODAY_TRADE_COUNT}/{MAX_DAILY_TRADES}회) 초과로 주문 거부")
            return False

        # 💡 [핵심] 선제적 카운터 증가 (API 호출 전 먼저 잠가서 다른 스레드 침입 차단)
        TODAY_TRADE_COUNT += 1
        log_to_file(f"🌟 [매매 진행] 당일 매매 횟수 적용: ({TODAY_TRADE_COUNT}/{MAX_DAILY_TRADES}회)")
        log_to_sheet_col(COL_SUMM, f"ℹ️ [주문 실행] {ticker} | {side} | {qty}주 시장가 주문")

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
                side_kor = "✅ 매수" if side == "BUY" else "✅ 매도"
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
                
                log_to_sheet_col(COL_DECI, trade_log_text)
                log_to_file(f"✅ 주문 성공 ({side}) | 당일 매매 횟수: {TODAY_TRADE_COUNT}/{MAX_DAILY_TRADES} | 현재 포지션 설정: {LIVE_CONFIG['CURRENT_POSITION']}")

                return True
            
            else:
                msg = res_json.get("msg1", "오류 메시지 없음")
                log_to_file(f"❌ [주문 실패] {res_json.get('rt_cd')} | {msg}")
                log_to_sheet_col(COL_SUMM, f"❌ [주문 실패] {res_json.get('rt_cd')} | {msg}")
                
                # 증권사 거부/실패 시 카운터 복구
                TODAY_TRADE_COUNT -= 1
                return False
                
        except Exception as e:
            log_to_file(f"❌ [주문 API 호출 예외 발생]: {e}")
            TODAY_TRADE_COUNT -= 1  # 예외 발생 시 카운터 복구
            return False
        
BALANCE_CACHE = {
    "timestamp": 0,
    "total_eval": 0,
    "cash": 0,
    "holdings": {}
}

# ==============================================================================
# 📈 OLS 최소자승법 기반 5분 분봉 선형 회귀 기울기 계산 함수
# ==============================================================================
# ==============================================================================
# 📈 TRIX 및 이동평균선(MA) 계산 유틸리티 함수
# ==============================================================================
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
# Thread 1: 1분 주기 주가 데이터 수집 & 정량 분석 워커 스레드
# ==============================================================================
# =============================================================================
# 1. 📊 장세 감지 및 기술적 지표 계산 함수
# =============================================================================
def calculate_market_indicators(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """
    ATR, ADX, Slope, R2, BB Width 등 6단계 장세 판단에 필요한 지표 계산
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

# =============================================================================

def detect_market_state(df: pd.DataFrame) -> str:
    """
    최신 데이터를 기반으로 장세를 6가지 상태 중 하나로 정확히 판별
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
        "QUANT_MARKET_STATE": market_state,        # 퀀트 자체 장세
        "QUANT_TREND_DIRECTION": signal,          # 퀀트 자체 방향성
        "SIGNAL": signal,                         # 기존 레거시 호환용 (필요시)
        "IS_LOWEST_ZONE": is_lowest,
        "IS_HIGHEST_ZONE": is_highest,
        "REASON": reason
    }

# =============================================================================

def calculate_support_resistance(df):
    """
    Gemini 미작동 시 사용되는 차트 기반 동적 지지선/저항선 % 계산 함수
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


# =============================================================================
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
        log_to_file("🌙 장외 시간 - 대기중(data_thread)\n")
        return "SLEEP_5M", False, df_lev, df_inv

    # 장 초반 가드 (09:00 ~ 09:05)
    is_early_guard = dtime(9, 0) <= current_time < dtime(9, 5)
    if is_early_guard:
        log_to_file("⏱️ [장 초반 가드] 시세 수집 및 차트 분석 중 (신규 주문은 09:05 이후 집행)\n")

    return "PROCEED", False, df_lev, df_inv


# -----------------------------------------------------------------
# 2. 장 마감 청산 타임가드
# -----------------------------------------------------------------
def check_market_closing_clear(current_time_str, is_market_closing_cleared):
    """장 마감 전 동시호가 강제 청산"""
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
        return True
    return is_market_closing_cleared


# -----------------------------------------------------------------
# 3. LLM 트리거 판별 및 호출
# -----------------------------------------------------------------
def check_llm_trigger_conditions(quant_result, today_str, last_llm_call_time, last_quant_state):
    """Gemini 비동기 트리거 판단"""
    current_quant_state = quant_result.get("QUANT_MARKET_STATE", "RANGE")
    
    LLM_COOL_DOWN_SECONDS = 900  # 15분 쿨다운
    time_since_last_call = time.time() - last_llm_call_time
    is_cool_down_passed = (time_since_last_call >= LLM_COOL_DOWN_SECONDS)

    is_first_today = (LIVE_CONFIG.get("LAST_CALL_DATE") != today_str)
    is_state_changed = (last_quant_state not in ["UNKNOWN", None] and current_quant_state != last_quant_state)
    is_extreme_zone = bool(quant_result.get("IS_LOWEST_ZONE", False)) or bool(quant_result.get("IS_HIGHEST_ZONE", False))
    is_hourly_refresh = (time_since_last_call >= 3600)

    trigger_event_occurred = (is_state_changed or is_extreme_zone or is_hourly_refresh)
    should_call_llm = (GEMINI_ENABLED and (is_first_today or (is_cool_down_passed and trigger_event_occurred)))

    if should_call_llm:
        # 트리거 사유를 명확히 구별하여 로그 작성
        reasons = []
        if is_first_today: reasons.append("당일최초분석")
        if is_state_changed: reasons.append(f"장세변화({last_quant_state}->{current_quant_state})")
        if is_extreme_zone: reasons.append("최저/최고극단구간")
        if is_hourly_refresh: reasons.append("1시간주기갱신")
        
        reason_str = ", ".join(reasons) if reasons else "조건충족"
        log_msg = f"💡 [LLM Trigger 발동] 사유: [{reason_str}] -> 제미나이 분석 쓰레드 생성"
        
        log_to_file(log_msg)
        log_to_sheet_col(COL_SUMM, log_msg)

        # 쓰레드 가동
        threading.Thread(target=run_llm_analysis, daemon=True).start()
        
        LIVE_CONFIG["LAST_CALL_DATE"] = today_str
        LIVE_CONFIG["IS_ANALYSIS_DONE"] = True
        
        # 💡 [핵심 보완] LLM을 실제로 호출했으므로 last_llm_call_time을 현재 시간으로 갱신하여 리턴
        return time.time(), current_quant_state

    else:
        # 스킵 사유 디버깅 로그 (쿨다운 미통과 vs 이벤트 미발생)
        if not GEMINI_ENABLED:
            log_to_file("⏳ [LLM Trigger 스킵] GEMINI_ENABLED가 False입니다.")
        elif not is_cool_down_passed and trigger_event_occurred:
            remaining_time = int(LLM_COOL_DOWN_SECONDS - time_since_last_call)
            log_to_file(f"⏳ [LLM Trigger 대기] 이벤트는 감지되었으나 쿨다운 대기 중입니다. (남은시간: {remaining_time}초)")
        # 필요 시 매 통과마다 스킵 로그를 남기고 싶다면 아래 주석을 해제하세요.
        # else:
        #     log_to_file(f"⏳ [LLM Trigger 스킵] 조건 미충족 (상태: {current_quant_state} 유지 중)")

    return last_llm_call_time, current_quant_state

# -----------------------------------------------------------------
# 4. 차트 패턴 & 지지선 기반 매매 스위칭 제어
# -----------------------------------------------------------------
def evaluate_pattern_and_trade_strategy(df_lev, current_quant_state):
    """최종 매매 스위칭 및 차트 패턴 대응 제어 (NEUTRAL 완벽 매수 차단 및 구조 최적화)"""

    # -------------------------------------------------------------
    # 1. AI / Quant 설정값 정제 및 final_direction 최종 결정
    # -------------------------------------------------------------
    raw_ai_dir = LIVE_CONFIG.get("AI_TREND_DIRECTION", None)
    is_gemini_active = GEMINI_ENABLED and (raw_ai_dir and raw_ai_dir not in ["UNKNOWN", "N/A", "", None])

    if is_gemini_active and not USE_ONLY_QUANT:
        final_direction = str(raw_ai_dir).strip().upper()
        final_market_state = LIVE_CONFIG.get("AI_MARKET_STATE", current_quant_state)
        support_price = float(LIVE_CONFIG.get("SUPPORT_PRICE", 0))
        resistance_price = float(LIVE_CONFIG.get("RESISTANCE_PRICE", 0))
        final_confidence = safe_float(LIVE_CONFIG.get("CONFIDENCE_SCORE", 75.0))
        if 0.0 < final_confidence <= 1.0: 
            final_confidence *= 100.0

    else:
        if is_gemini_active and USE_ONLY_QUANT:
            ai_state = LIVE_CONFIG.get("AI_MARKET_STATE", "N/A")
            ai_conf = safe_float(LIVE_CONFIG.get("CONFIDENCE_SCORE", 75.0))
            if 0.0 < ai_conf <= 1.0: 
                ai_conf *= 100.0
            log_to_file(f"🧠 [제미나이 관찰 로그] 방향: {raw_ai_dir} | 상태: {ai_state} | 확신도: {ai_conf:.1f}%")

        q_dir = str(LIVE_CONFIG.get("QUANT_TREND_DIRECTION", "NEUTRAL")).strip().upper()
        
        if q_dir in ["UP", "BULL", "BUY", "BULLISH"]:
            final_direction = "BULLISH"
        elif q_dir in ["DOWN", "BEAR", "SELL", "BEARISH"]:
            final_direction = "BEARISH"
        else:
            final_direction = "NEUTRAL"

        final_market_state = current_quant_state
        final_confidence = 100.0

        calc_sup, calc_res = calculate_support_resistance(df_lev) if 'calculate_support_resistance' in globals() else calculate_support_resistance_fallback(df_lev)
        support_price, resistance_price = float(calc_sup), float(calc_res)
        LIVE_CONFIG["SUPPORT_PRICE"], LIVE_CONFIG["RESISTANCE_PRICE"] = support_price, resistance_price

    # 🎯 [핵심 철벽 방어막] 최종 결정된 방향이 NEUTRAL이면 매매 로직 진입 전에 즉시 종료!
    if final_direction in ["NEUTRAL", "NONE", "", None]:
        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
        msg = "ℹ️ [관망 유지] 현재 신호가 NEUTRAL이므로 매매를 스킵합니다."
        log_to_file(msg)
        log_to_sheet_col(COL_SUMM, msg)
        return

    # -------------------------------------------------------------
    # 2. 공통 포지션 / 패턴 / 가격 변수 세팅
    # -------------------------------------------------------------
    current_position = str(LIVE_CONFIG.get("CURRENT_POSITION", "NEUTRAL")).strip().upper() 
    detected_pattern = str(LIVE_CONFIG.get("PATTERN_DETECTED", "NEUTRAL")).strip().upper()
    pattern_completion = int(safe_float(LIVE_CONFIG.get("PATTERN_COMPLETION", 0)))

    close_col = next((col for col in ['close', 'Close', '종가', 'stck_prpr'] if col in df_lev.columns), None)
    current_close = float(df_lev[close_col].iloc[-1]) if close_col else 0.0

    # -------------------------------------------------------------
    # 3. 추세 및 이탈 조건 계산
    # -------------------------------------------------------------
    is_falling_trend = False
    if len(df_lev) >= 5 and close_col:
        recent_closes = df_lev[close_col].tail(5).astype(float)
        if current_close < recent_closes.mean() and current_close < recent_closes.iloc[-2]:
            is_falling_trend = True

    is_support_broken = False
    if close_col and len(df_lev) >= 2:
        prev_close = float(df_lev[close_col].iloc[-2])
        if current_position == "BULLISH" and support_price > 0 and current_close < support_price and prev_close < support_price:
            is_support_broken = True
        elif current_position == "BEARISH" and resistance_price > 0 and current_close > resistance_price and prev_close > resistance_price:
            is_support_broken = True

    # -------------------------------------------------------------
    # 4. 매매 제어 분기 실행 (final_direction이 BULLISH / BEARISH인 경우만 진입)
    # -------------------------------------------------------------
    
    # [제어 1] 이상 고변동성 장세
    if current_quant_state == "HIGH_VOLATILITY":
        if LIVE_CONFIG.get("LAST_LOG_STATE") != "HIGH_VOLATILITY":
            msg = "🚨 [HIGH_VOLATILITY 경보] 이상 고변동성 장세! 진입 차단."
            log_to_file(msg)
            log_to_sheet_col(COL_SUMM, msg)
            LIVE_CONFIG["LAST_LOG_STATE"] = "HIGH_VOLATILITY"

    # [제어 2] 차트 패턴 경보 (헤드앤숄더 / 더블탑)
    elif detected_pattern in ["HEAD_AND_SHOULDERS", "DOUBLE_TOP"] and pattern_completion >= 80:
        if current_position == "BULLISH":
            msg = f"🚨 [차트 패턴 경보] {detected_pattern} ({pattern_completion}% 완성) -> 레버리지 매도 및 인버스(BEARISH) 스위칭!"
            log_to_file(msg)
            log_to_sheet_col(COL_SUMM, msg)
            LIVE_CONFIG["CURRENT_POSITION"] = "BEARISH"
            execute_decision("BEARISH")
        else:
            if LIVE_CONFIG.get("LAST_LOG_STATE") != f"PATTERN_{detected_pattern}":
                msg = f"🚨 [차트 패턴 경보] {detected_pattern} 감지 -> 현재({current_position}). 신규 매수 차단."
                log_to_file(msg)
                log_to_sheet_col(COL_SUMM, msg)
                LIVE_CONFIG["LAST_LOG_STATE"] = f"PATTERN_{detected_pattern}"

    # [제어 3] 차트 패턴 신호 (역헤드앤숄더 / 더블바텀)
    elif detected_pattern in ["INVERSE_HS", "DOUBLE_BOTTOM"] and pattern_completion >= 80:
        if not is_falling_trend and current_position != "BULLISH":
            msg = f"📈 [차트 패턴 신호] {detected_pattern} ({pattern_completion}% 완성) -> 레버리지(BULLISH) 스위칭 집행!"
            log_to_file(msg)
            log_to_sheet_col(COL_SUMM, msg)
            LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH"
            execute_decision("BULLISH")

    # [제어 4] 지지/저항 라인 붕괴
    elif is_support_broken:
        action = "BEARISH" if (final_direction == "BEARISH" or current_quant_state in ["WEAK_DOWN", "STRONG_DOWN"]) else "NEUTRAL"
        if action in ["BULLISH", "BEARISH"] and current_position != action:
            msg = f"💥 [라인 붕괴] 포지션 스위칭({action}) 집행."
            log_to_file(msg)
            log_to_sheet_col(COL_SUMM, msg)
            LIVE_CONFIG["CURRENT_POSITION"] = action
            execute_decision(action)
        else:
            LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"

    # [제어 5] 확신도 부족
    elif final_confidence < 75:
        if LIVE_CONFIG.get("LAST_LOG_STATE") != "LOW_CONFIDENCE":
            msg = f"⚠️ [확신도 부족] {final_confidence:.1f}% < 75%. 포지션({current_position}) 유지."
            log_to_file(msg)
            log_to_sheet_col(COL_SUMM, msg)
            LIVE_CONFIG["LAST_LOG_STATE"] = "LOW_CONFIDENCE"

    # [제어 6] 일반 스위칭 판단 (BULLISH / BEARISH 전용)
    else:
        curr_pos = current_position

        # 1) 무포지션/관망 상태에서 최초 신규 진입인 경우
        if curr_pos in ["NONE", "CASH", "NEUTRAL", ""] and final_direction in ["BULLISH", "BEARISH"]:
            msg = f"🔵 [신규진입] 포지션({final_direction}) 설정"
            log_to_file(msg)
            log_to_sheet_col(COL_SUMM, msg)
            LIVE_CONFIG["CURRENT_POSITION"] = final_direction
            execute_decision(final_direction)

        # 2) 실질적인 스위칭 신호 (BULLISH <-> BEARISH 교차 전환만 집행)
        elif (curr_pos == "BULLISH" and final_direction == "BEARISH") or \
             (curr_pos == "BEARISH" and final_direction == "BULLISH"):
            msg = f"🟠 [스위칭] 포지션({curr_pos} -> {final_direction}) 전환"
            log_to_file(msg)
            log_to_sheet_col(COL_SUMM, msg)
            LIVE_CONFIG["CURRENT_POSITION"] = final_direction
            execute_decision(final_direction)

        # 3) 이미 동일한 포지션을 유지 중인 경우
        elif final_direction == curr_pos:
            msg = f"🟢 [포지션 유지] 디렉션 동일 ({final_direction})"
            log_to_file(msg)
            log_to_sheet_col(COL_SUMM, msg)

        # 4) 예외 방어 조건
        else:
            msg = f"⚪ [상태 유지] 현재:{curr_pos} | 목표:{final_direction}"
            log_to_file(msg)
            log_to_sheet_col(COL_SUMM, msg)

# =============================================================================
# 3. 🤖 메인 데이터 수집 & 6단계 스위칭 매매 스레드 (`data_thread`)
# =============================================================================

def data_thread():
    df_lev, df_inv = None, None
    log_to_file("🤖 [데이터 수집 & 6단계 Smart LLM 스위칭 매매 엔진] 가동 시작\n")
    
    is_market_closing_cleared = False 
    is_initialized_today = False
    last_llm_call_time = 0
    last_quant_state = "UNKNOWN"

    while True:
        try:
            now = datetime.now()
            today_str = now.strftime("%Y%m%d")

            # 1. 시간 및 시간대 가드 체크
            status, is_init, df_lev, df_inv = check_market_time_guards(now, is_initialized_today, df_lev, df_inv)
            is_initialized_today = is_init
            if status == "WAIT":
                time.sleep(30); continue
            elif status == "SLEEP_5M":
                time.sleep(300); continue

            # 1-1. 초기화 및 과거 데이터 보충 (최소 60개 이상 확보)
            if df_lev is None or len(df_lev) < 60:
                log_to_file("🔄 [데이터 보충] 레버리지 과거 분봉 데이터 수집 중...\n")
                init_lev = fetch_minutes_only_from_kor(KOR_LEV)
                if init_lev is not None and not init_lev.empty:
                    df_lev = init_lev if df_lev is None else pd.concat([init_lev, df_lev]).drop_duplicates(keep='last').reset_index(drop=True)

            if df_inv is None or len(df_inv) < 60:
                log_to_file("🔄 [데이터 보충] 인버스 과거 분봉 데이터 수집 중...\n")
                init_inv = fetch_minutes_only_from_kor(KOR_INV)
                if init_inv is not None and not init_inv.empty:
                    df_inv = init_inv if df_inv is None else pd.concat([init_inv, df_inv]).drop_duplicates(keep='last').reset_index(drop=True)

            # 2. 시세 데이터 수집 & 구글 시트 동기화
            load_config_from_google_sheet_with_cooldown()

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

            if not IS_ENGINE_RUNNING:
                time.sleep(10) 
                continue

            # 3. 장 마감 동시호가 청산 타임가드
            is_market_closing_cleared = check_market_closing_clear(now.strftime("%H%M"), is_market_closing_cleared)

            # 퀀트 지표(지지/저항 %) 계산 및 구글시트 실시간 갱신
            try:
                update_market_analysis()
            except Exception as ma_err:
                log_to_file(f"⚠️ [update_market_analysis 실행 에러]: {ma_err}\n")

            # 4. Master Quant 계산 및 LLM 백그라운드 호출 판단
            if df_lev is None or df_lev.empty:
                time.sleep(60); continue

            quant_result = master_quant_engine(df_lev)
            LIVE_CONFIG["QUANT_MARKET_STATE"] = quant_result.get("QUANT_MARKET_STATE", "RANGE")
            LIVE_CONFIG["QUANT_TREND_DIRECTION"] = quant_result.get("QUANT_TREND_DIRECTION", "NEUTRAL")

            last_llm_call_time, last_quant_state = check_llm_trigger_conditions(
                quant_result, today_str, last_llm_call_time, last_quant_state
            )

            # 5. 장 초반 가드 시간 체크 (09:05 이전엔 매매만 보류)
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
                log_to_file(f"⚠️ [계좌 동기화 예외] {acc_e}\n")

            # 7. 매매 전략 및 패턴 대응 실행
            evaluate_pattern_and_trade_strategy(df_lev, LIVE_CONFIG["QUANT_MARKET_STATE"])

            time.sleep(60)

        except Exception as e:
            log_to_file(f"❌ [data_thread 예외] {e}\n{traceback.format_exc()}\n")
            time.sleep(60)

######################################################            

# =====================================================================
# 🛡️ [통합] 초고속 실시간 익절/손절 & Zone 감시 엔진
# =====================================================================
def run_stop_loss_engine(df_lev, df_inv):
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, trading_shutdown_flag
    global LAST_SIGNAL_TIME
    
    try:
        # 🚨 [방어 코드 1] 잔고 조회 실패 시 안전 패스
        try:
            total_eval, cash, holdings = account_balance()
        except Exception as balance_err:
            log_to_file(f"❌ [한투 서버 통신 장애] 잔고 조회 실패 (3초 후 재시도): {balance_err}")
            return

        # 🚨 [방어 코드 2] 당일 매매 종료 조건 통지
        if TRADING_SHUTDOWN_TODAY and trading_shutdown_flag:
            send_telegram_message(f"🔔 <b>당일 매매 종료 통지:</b> {TRADING_SHUTDOWN_TODAY}")
            trading_shutdown_flag = False
            return

        if not holdings:
            return

        state = load_trading_state()
        state_changed = False

        TODAY_LOSS_COUNT = state.get("TODAY_LOSS_COUNT", 0)
        TRADING_SHUTDOWN_TODAY = state.get("TRADING_SHUTDOWN_TODAY", False)

        if "PEAK_RETURN" not in state:
            state["PEAK_RETURN"] = {}
            state_changed = True

        # =====================================================================
        # 🎯 [0위: Zone 기반 익절/손절 청산] (HIGHEST_ZONE / LOWEST_ZONE)
        # =====================================================================
        # LIVE_CONFIG 메모리에서 바로 꺼내와 청산 조건만 감시합니다.
        # (구글 시트 H~K열 업데이트는 update_market_analysis 쪽에서 전담함)
        is_lowest_zone = LIVE_CONFIG.get("IS_LOWEST_ZONE", False)
        is_highest_zone = LIVE_CONFIG.get("IS_HIGHEST_ZONE", False)

        # 레버리지 보유 중 최고점 영역(HIGHEST_ZONE) 도달 시 익절 청산
        if KOR_LEV in holdings and holdings[KOR_LEV]['qty'] > 0 and is_highest_zone:
            holding_info = holdings[KOR_LEV]
            pname = holding_info.get('pname', KOR_LEV)
            qty = holding_info['qty']
            df_target = df_lev
            current_price = float(df_target['stck_prpr'].iloc[-1]) if (df_target is not None and not df_target.empty) else holding_info["cprice"]
            
            log_to_file(f"🎯 [Zone 익절] 최고점 영역(IS_HIGHEST_ZONE) 도달 -> {pname} 안전 청산")
            old_cash = cash
            if execute_order(KOR_LEV, "SELL", qty):
                send_telegram_message(f"🎯 <b>[최고점 Zone 도달]</b> {pname} 천장 영역 진입 -> 안전 익절 청산 (NEUTRAL)")
                log_to_sheet_col(COL_SUMM, f"🎯 [Zone 익절] {pname} 최고점 영역 도달 청산")
                LAST_SIGNAL_TIME = datetime.now()
                log_trade_event_to_db(KOR_LEV, "SELL", qty, current_price, "HIGHEST_ZONE_CLEAR")
                state["PEAK_RETURN"].pop(KOR_LEV, None)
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

            log_to_file(f"🎯 [Zone 익절] 최저점 영역(IS_LOWEST_ZONE) 도달 -> {pname} 안전 청산")
            old_cash = cash
            if execute_order(KOR_INV, "SELL", qty):
                send_telegram_message(f"🎯 <b>[최저점 Zone 도달]</b> {pname} 바닥 영역 진입 -> 안전 익절 청산 (NEUTRAL)")
                log_to_sheet_col(COL_SUMM, f"🎯 [Zone 익절] {pname} 최저점 영역 도달 청산")
                LAST_SIGNAL_TIME = datetime.now()
                log_trade_event_to_db(KOR_INV, "SELL", qty, current_price, "LOWEST_ZONE_CLEAR")
                state["PEAK_RETURN"].pop(KOR_INV, None)
                state_changed = True
                save_trading_state(state)
                total_eval, cash, holdings = wait_for_cash(old_cash)
                return

        # =====================================================================
        # 🎯 [1위: 목표 익절] (TARGET_PROFIT_PERCENT) 체크 및 집행 (통합 루프)
        # =====================================================================
        TARGET_PROFIT_PCT = float(LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0)) / 100.0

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
                                send_telegram_message(f"🎯 <b>[목표 익절]</b> {pname} 목표 수익 도달 ({ret * 100:.2f}%) -> 즉시 청산")
                                log_to_sheet_col(COL_SUMM, f"🎯 [익절] {pname} {ret * 100:.2f}% 수익 청산")
                                LAST_SIGNAL_TIME = datetime.now()
                                log_trade_event_to_db(ticker, "SELL", holdings[ticker]['qty'], current_price, "TARGET_PROFIT_CLEAR")
                                state["PEAK_RETURN"].pop(ticker, None)
                                save_trading_state(state)
                                total_eval, cash, holdings = wait_for_cash(cash)
                                return

        # =====================================================================
        # 🛡️ [2위: 손절/보존 감시] (트레일링 스탑 / 퀀트 지지선 스탑 / 하드 스탑)
        # =====================================================================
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

            # 최고 수익률(PEAK_RETURN) 갱신 및 동기화
            if ticker not in state["PEAK_RETURN"]:
                state["PEAK_RETURN"][ticker] = max(0.0, current_return)
                state_changed = True
                log_to_file(f"ℹ️[PEAK NEW] {holding_info['pname']}({ticker}) 최초 등록: {current_return:.2f}%")
                log_to_sheet_col(COL_SUMM, f"ℹ️[PEAK NEW] {holding_info['pname']}({ticker}) 최초 등록: {current_return:.2f}%")

            peak_return = max(0.0, state["PEAK_RETURN"].get(ticker, 0.0))

            if current_return > peak_return:
                state["PEAK_RETURN"][ticker] = current_return
                peak_return = current_return
                state_changed = True
                log_to_file(f"ℹ️[PEAK UPDATE] {holding_info['pname']}({ticker}) 최고수익률 경신: {peak_return:.2f}%")
                log_to_sheet_col(COL_SUMM, f"ℹ️[PEAK UPDATE] {holding_info['pname']}({ticker}) 최고수익률 경신: {peak_return:.2f}%")

            # -----------------------------------------------------------------
            # 🚨 [보호 로직 1] 트레일링 스탑
            # -----------------------------------------------------------------
            trail = float(LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.1))
            trail_start = float(LIVE_CONFIG.get("TRAILING_START_PERCENT", 0.5))

            if peak_return >= trail_start and current_return > 0 and current_return <= (peak_return - trail):
                log_to_file(f"🟢 트레일링 스탑 {holding_info['pname']} 최고:{peak_return:.2f}% 현재:{current_return:.2f}% 허용={trail:.2f}%")
                old_cash = cash
                if execute_order(ticker, "SELL", qty):
                    total_eval, cash, holdings = wait_for_cash(old_cash)
                    state["PEAK_RETURN"].pop(ticker, None)
                    state_changed = True
                    log_trade_event_to_db(ticker, "SELL", qty, current_price, f"TRAILING_STOP(Peak:{peak_return:.2f}%, Cur:{current_return:.2f}%)")

                    send_telegram_message(
                        f"🟢 <b>트레일링 스탑</b>\n"
                        f"종목 : {holding_info['pname']}\n"
                        f"최고수익률 : {peak_return:.2f}%\n"
                        f"현재수익률 : {current_return:.2f}%"
                    )
                    log_to_sheet_col(COL_SUMM, f"🟢 트레일링 스탑 | 종목 : {holding_info['pname']} | 최고:{peak_return:.2f}% | 현재:{current_return:.2f}%")
                    break

            # -----------------------------------------------------------------
            # 📊 [보호 로직 2] 손절 기준선 계산 (퀀트 지지선 vs 고정 하드 스탑)
            # -----------------------------------------------------------------
            # 💡 [테스트용 스위치] True: 퀀트 지지선 사용 / False: 내가 설정한 HARD_STOP_PERCENT(-2%)만 사용
            USE_QUANT_STOP = True  # <-- 테스트할 때 True 또는 False로 변경만 하시면 됩니다!

            fixed_hard_stop = -abs(float(LIVE_CONFIG.get('HARD_STOP_PERCENT', 2.0)))
            final_stop_th = fixed_hard_stop
            stop_reason_tag = f"FIXED_HARD_STOP({fixed_hard_stop:.2f}%)"

            try:
                quant_support_pct = float(LIVE_CONFIG.get('SUPPORT_PCT', 0.0))
                
                # USE_QUANT_STOP이 True이고 지지선 값이 음수일 때만 퀀트 스탑 동작
                if USE_QUANT_STOP and quant_support_pct < 0:
                    engine_mode = LIVE_CONFIG.get("QUANT_MARKET_STATE", LIVE_CONFIG.get("MARKET_STATE", "RANGE"))
                    # buffer_pct = 1.00 if engine_mode == "TREND" else (0.20 if engine_mode == "RANGE" else 0.50)
                    # 💡 버퍼(여유 폭)를 늘려 손절선을 더 완만하고 여유있게 만듭니다.
                    # RANGE(기본): 0.75% 여유 / DEFENSIVE: 1.00% 여유 / TREND: 1.50% 여유
                    buffer_pct = 1.50 if engine_mode == "TREND" else (0.75 if engine_mode == "RANGE" else 1.00)

                    quant_stop_th = quant_support_pct - buffer_pct

                    if quant_stop_th > fixed_hard_stop:
                        final_stop_th = quant_stop_th
                        stop_reason_tag = f"QUANT_SUPPORT({quant_support_pct:.2f}%)-BUF({buffer_pct:.2f}%)"
                    else:
                        final_stop_th = fixed_hard_stop
                        stop_reason_tag = f"HARD_STOP_CAPPED(Quant calculated {quant_stop_th:.2f}%)"
                else:
                    stop_reason_tag = f"FIXED_HARD_STOP({fixed_hard_stop:.2f}%)"

            except Exception as e:
                final_stop_th = fixed_hard_stop
                stop_reason_tag = f"FIXED_HARD_STOP_FALLBACK(Error: {e})"

            LIVE_CONFIG['APPLIED_HARD_STOP'] = final_stop_th
            target_stop_price = int(pprice * (1 + (final_stop_th / 100.0)))

            # 시트/로그 기록
            log_msg = (
                f"⚠️ 손절 감시 [{holding_info['pname']}] | "
                f"현재가: {current_price:,}원({current_return:.2f}%) \n"
                f"목표 손절가: {target_stop_price:,}원 ({final_stop_th:.2f}%, 방식: {stop_reason_tag})"
            )
            log_to_file(log_msg)
            log_to_sheet_col(COL_SUMM, log_msg)

            # -----------------------------------------------------------------
            # 💥 [손절 집행]
            # -----------------------------------------------------------------
            if current_return <= final_stop_th:
                log_to_file(f"🔴 스탑 로스 발동({stop_reason_tag}) {holding_info['pname']} 전량 손절 (현재수익률: {current_return:.4f}% <= 기준: {final_stop_th:.4f}%)")
                old_cash = cash
                if execute_order(ticker, "SELL", qty):
                    state_changed = True
                    state["PEAK_RETURN"].pop(ticker, None)
                    total_eval, cash, holdings = wait_for_cash(old_cash)

                    log_trade_event_to_db(ticker, "SELL", qty, current_price, f"STOP_LOSS({stop_reason_tag}, 기준:{final_stop_th:.2f}%, 현재:{current_return:.2f}%)")
                    send_telegram_message(
                        f"🔴 <b>손절 청산 발동 ({stop_reason_tag})</b>\n"
                        f"종목 : {holding_info['pname']}\n"
                        f"적용 손절선 : {final_stop_th:.4f}%\n"
                        f"현재 수익률 : {current_return:.2f}%"
                    )
                    log_to_sheet_col(COL_SUMM,
                        f"🔴 스탑 로스 | {holding_info['pname']} | "
                        f"손절선: {final_stop_th:.4f}% ({stop_reason_tag}) | "
                        f"현재: {current_return:.2f}%"
                    )
                    break

        if state_changed:
            save_trading_state(state)
            log_to_file(f"[SAVE] PEAK={state['PEAK_RETURN']}")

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
    log_to_file("🛡️ [실시간 익절/손절 감시 엔진] 가동 시작 (10초 주기)\n")
    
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
                run_stop_loss_engine(df_lev, df_inv)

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
# 구글 시트 동기화 로직 관련
# ==============================================================================
# def sync_config_to_trading_sheet():
#     """SETTING 시트 변경사항을 TRADING 시트 상단(헤더 영역이나 최신 행)에 반영"""
#     global spreadsheet, LIVE_CONFIG
#     if spreadsheet is None:
#         return
    
#     try:
#         trading_sheet = spreadsheet.worksheet("TRADING")
        
#         KST = timezone(timedelta(hours=9))
#         now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")
        
#         # 💡 [핵심 추가] 시트에서 읽어온 수동 방향 설정(MARKET_BIAS)이 있다면 AI_TREND_DIRECTION에 강제 반영
#         manual_bias = LIVE_CONFIG.get("MARKET_BIAS") or LIVE_CONFIG.get("DIRECTION")
#         if manual_bias:
#             LIVE_CONFIG["AI_TREND_DIRECTION"] = str(manual_bias).strip().upper()

#         # 현재 최신 설정값으로 TRADING 시트에 반영
#         config_row = [
#             now_str, 
#             LIVE_CONFIG.get("AI_MARKET_STATE", "RANGE"),
#             LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL"), # 👈 이제 BULLISH가 정상적으로 들어갑니다!
#             LIVE_CONFIG.get("CONFIDENCE_SCORE", 75.0),

#             LIVE_CONFIG.get("PATTERN_DETECTED", "NONE"),
#             LIVE_CONFIG.get("PATTERN_COMPLETION", 0),
#             LIVE_CONFIG.get("RISK_LEVEL", "LOW"),

#             #--------------------------------------------------------
#             LIVE_CONFIG.get("SUPPORT_PCT", 0), 
#             LIVE_CONFIG.get("RESISTANCE_PCT", 0),
            
#             LIVE_CONFIG.get("IS_LOWEST_ZONE", 0),
#             LIVE_CONFIG.get("IS_HIGHEST_ZONE", 0),

#             LIVE_CONFIG.get("QUANT_MARKET_STATE", "RANGE"),
#             LIVE_CONFIG.get("QUANT_TREND_DIRECTION", "NEUTRAL"),
            
#             LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0),
            
#             LIVE_CONFIG.get("TRAILING_START_PERCENT", 0.5),
#             LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.1),
#             LIVE_CONFIG.get("HARD_STOP_PERCENT", 0.5),
#         ]
        
#         # TRADING 시트의 2행(헤더 바로 아래)에 SETTING 상태 기록
#         trading_sheet.insert_row(config_row, 2)
#         log_to_file("✅ [SETTING → TRADING] 설정값 동기화 완료")
        
#     except Exception as e:
#         log_to_file(f"ℹ️ [SETTING → TRADING 동기화 실패]: {e}")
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
            LIVE_CONFIG.get("AI_MARKET_STATE", "RANGE"),
            LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL"),

            LIVE_CONFIG.get("CONFIDENCE_SCORE", 75.0),

            LIVE_CONFIG.get("PATTERN_DETECTED", "NEUTRAL"),
            LIVE_CONFIG.get("PATTERN_COMPLETION", 0),
            LIVE_CONFIG.get("RISK_LEVEL", "LOW"),

            #--------------------------------------------------------
            LIVE_CONFIG.get("SUPPORT_PCT", 0), 
            LIVE_CONFIG.get("RESISTANCE_PCT", 0),
            
            LIVE_CONFIG.get("IS_LOWEST_ZONE", 0),
            LIVE_CONFIG.get("IS_HIGHEST_ZONE", 0),

            LIVE_CONFIG.get("QUANT_MARKET_STATE", "RANGE"),
            LIVE_CONFIG.get("QUANT_TREND_DIRECTION", "NEUTRAL"),
            
            LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 1.0),
            
            LIVE_CONFIG.get("TRAILING_START_PERCENT", 0.5),
            LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.1),
            LIVE_CONFIG.get("HARD_STOP_PERCENT", 0.5),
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

        # 💡 [0순위] TARGET_PROFIT_PERCENT 로드
        if sheet_dict.get("TARGET_PROFIT_PERCENT", "").strip() != "":
            LIVE_CONFIG['TARGET_PROFIT_PERCENT'] = float(sheet_dict["TARGET_PROFIT_PERCENT"].replace("%", "").strip())
        else:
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

        # 3. HARD_STOP_PERCENT
        if sheet_dict.get("HARD_STOP_PERCENT", "").strip() != "":
            LIVE_CONFIG['HARD_STOP_PERCENT'] = float(sheet_dict["HARD_STOP_PERCENT"])
        elif GEMINI_ENABLED and LIVE_CONFIG.get("AI_HARD_STOP_PERCENT") is not None:
            LIVE_CONFIG['HARD_STOP_PERCENT'] = LIVE_CONFIG['AI_HARD_STOP_PERCENT']

        log_to_file("✅ [SETTING 탭] 사용자 최우선 설정값 로드 및 동기화 완료")
        sync_config_to_trading_sheet()
    except Exception as e:
        log_to_file(f"❌ [SETTING 탭 로드 실패]: {e}")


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


# data_thread() 상단이나 전역에 마지막 호출 시간 변수 선언
LAST_SHEET_LOAD_TIME = 0

def load_config_from_google_sheet_with_cooldown():
    global LAST_SHEET_LOAD_TIME
    now_ts = time.time()
    
    # 마지막으로 시트를 읽은 지 30초가 안 지났으면 API 호출 스킵!
    if now_ts - LAST_SHEET_LOAD_TIME < 30:
        return
        
    try:
        load_config_from_google_sheet()
        LAST_SHEET_LOAD_TIME = now_ts
    except Exception as e:
        log_to_file(f"⚠️ [시트 읽기 예외/429 대기]: {e}")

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
# called by llm_request
# ==============================================================================
    
def safe_get_last(val, default=0.0):
    """Series/DataFrame이면 마지막 값을, 이미 단일 숫자(float 등)면 그대로 반환"""
    if val is None:
        return default
    if hasattr(val, 'iloc'):
        return val.iloc[-1] if len(val) > 0 else default
    return val  # 이미 float, int, numpy.float64인 경우 그대로 반환
    
def build_quant_sensor_report(df_lev, window=12, hull_length=55):
    """
    [1단계: 퀀트 센서 리포트 생성기] - 안전 연산 예외 처리 강화 버전
    """
    if df_lev is None or len(df_lev) == 0:
        return None, "데이터 없음"

    price_col = None
    for col in ["stck_prpr", "price", "close", "stck_clpr"]:
        if col in df_lev.columns:
            price_col = col
            break

    if not price_col:
        return None, "가격 컬럼 누락"

    try:
        # 데이터 타입 변환 및 정리
        series = pd.to_numeric(df_lev[price_col], errors='coerce').dropna()
        if len(series) == 0:
            return None, "유효한 가격 데이터 없음"
            
        curr_price = float(series.iloc[-1])

        # 1. Slope & R² 계산 (안전 추출)
        slope, safe_r2 = 0.0, 0.5
        try:
            slope_raw, r2_raw = calculate_slope_and_r2(df_lev, column=price_col, window=window)
            
            # 타입 안전하게 값 추출
            if hasattr(slope_raw, 'iloc'): slope = float(slope_raw.iloc[-1])
            elif isinstance(slope_raw, (list, np.ndarray)) and len(slope_raw) > 0: slope = float(slope_raw[-1])
            elif isinstance(slope_raw, (int, float)): slope = float(slope_raw)

            if hasattr(r2_raw, 'iloc'): r2_val = float(r2_raw.iloc[-1])
            elif isinstance(r2_raw, (list, np.ndarray)) and len(r2_raw) > 0: r2_val = float(r2_raw[-1])
            elif isinstance(r2_raw, (int, float)): r2_val = float(r2_raw)
            else: r2_val = 0.5

            safe_r2 = 0.5 if (np.isnan(r2_val) or r2_val is None) else r2_val
        except Exception as e_quant:
            log_to_file(f"⚠️ [퀀트 센서] Slope/R2 계산 경고: {e_quant}")

        # 2. Hull Suite 지표 계산
        hull_status = "UNKNOWN"
        try:
            effective_hull_len = min(hull_length, len(series) - 1)
            if effective_hull_len >= 2:
                hma_series = calculate_hma(series, effective_hull_len)
                if hasattr(hma_series, 'dropna'): hma_series = hma_series.dropna()
                
                if len(hma_series) >= 2:
                    curr_hma = float(hma_series.iloc[-1])
                    prev_hma = float(hma_series.iloc[-2])
                    is_hull_up = curr_hma > prev_hma
                    is_price_above = curr_price > curr_hma
                    hull_status = "BULLISH (상승)" if (is_hull_up and is_price_above) else \
                                  "BEARISH (하락)" if (not is_hull_up and not is_price_above) else "NEUTRAL (혼조)"
        except Exception as e_hull:
            log_to_file(f"⚠️ [퀀트 센서] Hull 계산 경고: {e_hull}")

        # 3. 볼린저 밴드 & RSI
        rsi_val = 50.0
        try:
            if len(series) >= 15:
                rsi_raw = calculate_rsi(series, period=14)
                if hasattr(rsi_raw, 'iloc'): rsi_val = float(rsi_raw.iloc[-1])
                elif isinstance(rsi_raw, (int, float)): rsi_val = float(rsi_raw)
        except Exception: pass

        # 볼린저 밴드 (20, 2)
        bb_pos_pct = 50.0
        try:
            bb_period = min(20, len(series))
            ma20 = float(series.rolling(bb_period).mean().iloc[-1])
            std20 = float(series.rolling(bb_period).std().iloc[-1])
            
            if not np.isnan(std20) and std20 > 0:
                bb_upper = ma20 + (2.0 * std20)
                bb_lower = ma20 - (2.0 * std20)
                bb_pos_pct = round(((curr_price - bb_lower) / (bb_upper - bb_lower + 1e-8)) * 100, 1)
        except Exception: pass

        # 4. 고점/저점 위치 (% 계산)
        recent_df = df_lev.tail(window)
        high_price = float(pd.to_numeric(recent_df["stck_hgpr"], errors='coerce').max()) if "stck_hgpr" in recent_df.columns else curr_price
        low_price = float(pd.to_numeric(recent_df["stck_lwpr"], errors='coerce').min()) if "stck_lwpr" in recent_df.columns else curr_price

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
- RSI(14): {rsi_val:.1f}
- 볼린저 밴드 내 위치: {bb_pos_pct}%
- 단기 지원선: {support_pct}% / 저항선: +{resistance_pct}%
"""
        meta_data = {
            "support_pct": support_pct,
            "resistance_pct": resistance_pct,
            "r2": safe_r2,
            "curr_price": curr_price
        }
        return meta_data, report_text

    except Exception as e:
        # ★ 치명적 예외 발생 시 로그에 원인 트레이스백을 출력하여 디버깅
        log_to_file(f"❌ [퀀트 센서 리포트 치명적 에러]: {e}\n{traceback.format_exc()}")
        return None, f"퀀트 센서 연산 오류: {e}"

def run_llm_analysis():
    """텔레그램 /sync 요청이나 조건부 트리거 시 '1회' 제미나이 분석 및 동기화를 수행"""
    try:
        log_to_file("🧠 [LLM 분석 실행] AI 차트/시황 분석 및 동기화 시작...")
        
        # 1. 시황 분석 (퀀트 + LLM 제미나이 호출)
        if update_market_analysis():
            # 2. 사용자 설정 동기화
            sync_user_settings()
            # 3. 로그 기록
            record_trading_log()
            
            log_to_file("✅ [LLM 분석 성공] 분석 및 시트 동기화 완료")
            return True
        else:
            log_to_file("⚠️ [LLM 분석 실패] 분석 업데이트 실패")
            return False
            
    except Exception as e:
        log_to_file(f"❌ [LLM 분석 예외 발생]: {e}")
        return False
    
def log_observation():
    """
    1분 주기 메인 관찰 로그
    """
    # 1) 제미나이/AI 방향 및 상태
    ai_direction = LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL")
    ai_state = LIVE_CONFIG.get("AI_MARKET_STATE", "RANGE")
    confidence = LIVE_CONFIG.get("CONFIDENCE_SCORE", 75.0)

    # 2) 퀀트 방향 및 상태 (LIVE_CONFIG에서 가져오기)
    quant_direction = LIVE_CONFIG.get("QUANT_TREND_DIRECTION", "NEUTRAL")
    quant_state = LIVE_CONFIG.get("QUANT_MARKET_STATE", "RANGE")

    # 💡 제미나이 로그와 퀀트 로그를 명확히 나누어 출력
    log_to_file(f"🧠 [제미나이 관찰 로그] 방향: {ai_direction} | 상태: {ai_state} | 확신도: {confidence}%")
    log_to_file(f"📊 [퀀트 엔진 관찰 로그] 방향: {quant_direction} | 장세: {quant_state}")

# ==============================================================================
# 🧠 제미나이 마켓 분석 전략 엔진
# llm_request - run_llm_analysis - llm_thread
# ==============================================================================
import json

def llm_request(df_lev, kor_data_to_text="", usa_data_to_text=""):
    """
    [제미나이 최상위 의사결정 파이프라인]
    1. 퀀트 센서 측정 리포트(Slope, R², Hull, RSI, BB)를 생성합니다.
    2. 미국 증시 지표(FINANCE_SHEET) 및 국내 시계열(TRADE_SHEET)과 통합하여 제미나이에 주입합니다.
    3. 네트워크 장애 또는 API 오류 발생 시 백업 퀀트 로직(analyze_market_with_slope)으로 자동 대체됩니다.
    """
    global ai_client  

    log_to_file("📌 [llm_request] 제미나이 분석 파이프라인 진입")
    log_to_sheet_col(COL_SUMM, "📌 llm_request 진입")

    # 1. ai_client 존재 여부 검사
    if 'ai_client' not in globals() or ai_client is None:
        log_msg = "⚠️ [Gemini] ai_client가 초기화되지 않음 -> 백업 퀀트 엔진 가동"
        log_to_file(log_msg)
        log_to_sheet_col(COL_SUMM, log_msg)
        return analyze_market_with_slope(df_lev)

    # 2. DataFrame 입력 데이터 유효성 검사
    if df_lev is None or not hasattr(df_lev, 'columns') or len(df_lev) == 0:
        log_msg = "⚠️ [Gemini] 유효하지 않은 DataFrame 데이터 -> 백업 퀀트 엔진 가동"
        log_to_file(log_msg)
        log_to_sheet_col(COL_SUMM, log_msg)
        return analyze_market_with_slope(df_lev)

    # 3. 퀀트 센서 데이터 측정
    meta_data, quant_report = build_quant_sensor_report(df_lev)
    
    if not meta_data:
        log_msg = "⚠️ [Gemini] 퀀트 센서 측정 실패 -> 백업 퀀트 엔진으로 전환"
        log_to_file(log_msg)
        log_to_sheet_col(COL_SUMM, log_msg)
        return analyze_market_with_slope(df_lev)

    # 4. 제미나이 주입용 프롬프트 작성
    prompt = (
        "당신은 대한민국 대표 ETF(KODEX 200 / 레버리지 / 인버스) 자동매매를 위한 차트 패턴 인식 및 종합 추세 판단 AI입니다.\n"
        "제공된 실시간 데이터와 퀀트 지표를 바탕으로 시각적/구조적 차트 패턴을 정밀하게 감지하고, "
        "글로벌 시장 모멘텀을 종합하여 최종 매매 방향성(AI_TREND_DIRECTION)을 신속하게 결정하십시오.\n\n"

        "[제공되는 데이터 설명]\n"
        "1. QUANT_SENSOR_REPORT: 수식 기반 퀀트 엔진이 즉시 계산한 6단계 장세 상태 및 핵심 지표(R², Hull Suite, RSI 등)입니다.\n"
        "2. TRADE_SHEET: 최근 1분봉 시계열 데이터(OHLCV) 및 현재 계좌 현황입니다.\n"
        "3. FINANCE_SHEET: 전일 미국 증시 및 글로벌 선행 지표(NVDA, SOXX, MU, DRAM, USDKRW 등) 현황입니다.\n\n"

        "=================================================\n"
        "[데이터 1: QUANT_SENSOR_REPORT (실시간 계산 지표)]\n"
        f"{quant_report}\n"
        "[데이터 2: TRADE_SHEET (국내 1분봉 OHLCV 및 계좌)]\n"
        f"{kor_data_to_text}\n"
        "[데이터 3: FINANCE_SHEET (글로벌 증시 선행 지표)]\n"
        f"{usa_data_to_text}\n"
        "=================================================\n\n"

        "# ------------------------------------------------------------------\n"
        "# 📐 [핵심 미션 1] 기술적 차트 패턴 감지 (Pattern Recognition)\n"
        "# ------------------------------------------------------------------\n"
        "제공된 1분봉 시계열(OHLCV)을 바탕으로 아래 차트 패턴 형성 여부를 정밀 분석하십시오.\n"
        "- HEAD_AND_SHOULDERS (헤드앤숄더): 우측 어깨 완성 후 넥라인 하향 이탈 시 strong BEARISH 신호\n"
        "- INVERSE_HS (역헤드앤숄더): 넥라인 상향 돌파 시 strong BULLISH 신호\n"
        "- DOUBLE_TOP (이중천장) / DOUBLE_BOTTOM (이중바닥): 주요 저항/지지 재테스트 후 반전 체크\n"
        "- 감지된 패턴이 없거나 불명확한 경우: PATTERN_DETECTED='NONE', PATTERN_COMPLETION=0 설정\n\n"

        "# ------------------------------------------------------------------\n"
        "# 🌐 [핵심 미션 2] 글로벌 모멘텀 & 메모리 사이클 가중치 평가\n"
        "# ------------------------------------------------------------------\n"
        "1. 거시경제(MACRO: SPY, QQQ, VIXY, USDKRW) 및 유가(USO) 변동성 확인\n"
        # "2. 메모리 반도체(MU, DRAM, 삼성전자) 방향성을 우선 분석하여 MEMORY_CYCLE을 산출하십시오.\n"
        # "   (RECOVERY / EXPANSION / PEAK / CONTRACTION / UNKNOWN 중 택 1)\n"
        # "3. 판단 우선순위: 거시경제(MACRO) > 퀀트 센서 > 메모리 반도체 > AI 반도체(NVDA, SOXX) > 한국 영향도\n\n"
        "3. 판단 우선순위: 거시경제(MACRO) > 퀀트 센서 > AI 반도체(NVDA, SOXX) > 한국 영향도\n\n"
        "# ------------------------------------------------------------------\n"
        "# 🚨 [핵심 미션 3] 최종 추세 판별 및 뇌동매매 방지 규칙\n"
        "# ------------------------------------------------------------------\n"
        "- AI_SUMMARY의 뉘앙스와 AI_TREND_DIRECTION은 100% 일치해야 합니다.\n"
        "- 방향성이 모호하거나 리스크가 높을 때는 뇌동매매 방지를 위해 AI_TREND_DIRECTION을 'NEUTRAL'(관망)로 출력하십시오.\n\n"

        "=================================================\n"
        "[출력 항목 정의]\n"
        "1. AI_MARKET_STATE: STRONG_UP, WEAK_UP, RANGE, WEAK_DOWN, STRONG_DOWN, HIGH_VOLATILITY 중 택 1\n"
        "2. AI_TREND_DIRECTION: 'BULLISH', 'BEARISH', 'NEUTRAL' 중 택 1\n"
        "3. CONFIDENCE_SCORE: 판단 확신도 (0 ~ 100 정수)\n"
        # "4. MEMORY_CYCLE: RECOVERY, EXPANSION, PEAK, CONTRACTION, UNKNOWN 중 택 1\n"
        "5. PATTERN_DETECTED: NONE, HEAD_AND_SHOULDERS, INVERSE_HS, DOUBLE_TOP, DOUBLE_BOTTOM 중 택 1\n"
        "6. PATTERN_COMPLETION: 감지된 패턴의 완성도 (0 ~ 100 정수 %)\n"
        "7. RISK_LEVEL: LOW, MEDIUM, HIGH 중 택 1\n"
        "8. REASON: 차트 패턴 및 추세 판단 근거 (1~2문장 간단명료하게)\n"
        # "9. AI_SUMMARY: 메모리 사이클, 패턴 감지 여부, 추세 방향을 포함한 친근한 한국어 경어체 2문장 요약\n"
        "9. AI_SUMMARY: 패턴 감지 여부, 추세 방향을 포함한 친근한 한국어 경어체 2문장 요약\n"
    )

    try:
        log_to_file("📡 [Gemini API] 서버 호출 중...")

        # 5. 제미나이 API 호출 (JSON 모드 적용)
        response = ai_client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt,
            config={
                'response_mime_type': 'application/json'  # 👈 Pure JSON 출력을 강제함
            }
        )
        raw_text = response.text.strip()

        # 6. JSON 추출 및 파싱
        start_idx = raw_text.find('{')
        end_idx = raw_text.rfind('}')
        
        if start_idx != -1 and end_idx != -1:
            json_str = raw_text[start_idx:end_idx + 1]
            result_json = json.loads(json_str)
        else:
            raise ValueError("Gemini 응답에서 JSON 구조('{...}')를 찾을 수 없습니다.")

        direction = result_json.get('AI_TREND_DIRECTION', 'NEUTRAL')
        summary = result_json.get('AI_SUMMARY', '')

        log_to_file(f"🤖 [Gemini 완료] Direction={direction} | Summary={summary}")
        log_to_sheet_col(COL_SUMM, f"🤖 [Gemini 완료] Direction={direction}")

        return result_json

    except Exception as e:
        err_msg = f"⚠️ [Gemini API 호출/파싱 실패 -> 백업 퀀트 엔진 가동]: {e}"
        log_to_file(err_msg)
        log_to_sheet_col(COL_SUMM, err_msg)
                
        # API 오류/타임아웃 발생 시 시스템 멈춤을 방지하고 Pure Quant 결과를 리턴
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
        "QUANT_MARKET_STATE": "RANGE",
        "QUANT_TREND_DIRECTION": "NEUTRAL",
        "CONFIDENCE_SCORE": 75.0,
        # "MEMORY_CYCLE": "UNKNOWN",
        "SUPPORT_PCT": -1.50,
        "RESISTANCE_PCT": 1.50,
        "IS_LOWEST_ZONE": False,
        "IS_HIGHEST_ZONE": False,
        "AI_SUMMARY": "🔍데이터 부족 또는 오류로 인해 안전하게 관망(NEUTRAL)을 유지합니다."
    }

    # Hull Suite 연산을 고려해 최소 데이터 개수 체크
    required_len = max(window, hull_length) + 5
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
        curr_price = safe_get_last(series)

        # --------------------------------------------------
        # A. Slope 및 R² 계산 (★ safe_get_last 적용)
        # --------------------------------------------------
        slope_raw, r2_raw = calculate_slope_and_r2(df_lev, column=price_col, window=window)
        slope = safe_get_last(slope_raw)
        r2 = safe_get_last(r2_raw)

        # --------------------------------------------------
        # B. Hull Suite 지표 계산 (★ safe_get_last 및 iloc 예외 처리)
        # --------------------------------------------------
        hma_series = calculate_hma(series, hull_length).dropna()
        if len(hma_series) < 2:
            return default_response

        curr_hma = safe_get_last(hma_series)
        prev_hma = float(hma_series.iloc[-2]) if hasattr(hma_series, 'iloc') else float(hma_series[-2])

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
        raw_slope_signal = "NEUTRAL"
        if slope > buy_th and r2 >= r2_th:
            raw_slope_signal = "BULLISH"
        elif slope < sell_th and r2 >= r2_th:
            raw_slope_signal = "BEARISH"

        final_signal = "NEUTRAL"
        
        # 매수: Slope와 Hull 모두 BULLISH일 때
        if raw_slope_signal == "BULLISH" and hull_signal == "BULLISH":
            if is_highest_zone and slope < (buy_th * 1.5):
                final_signal = "NEUTRAL"
            else:
                final_signal = "BULLISH"
                
        # 매도: Slope와 Hull 모두 BEARISH일 때
        elif raw_slope_signal == "BEARISH" and hull_signal == "BEARISH":
            if is_lowest_zone and slope > (sell_th * 1.5):
                final_signal = "NEUTRAL"
            else:
                final_signal = "BEARISH"

        # AI_MARKET_STATE 결정
        if final_signal == "BULLISH":
            market_state = "STRONG_TREND_UP" if slope > (buy_th * 1.5) else "TREND_UP"
        elif final_signal == "BEARISH":
            market_state = "STRONG_TREND_DOWN" if slope < (sell_th * 1.5) else "TREND_DOWN"
        else:
            market_state = "RANGE"

        # R² 기반 확신도 계산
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
            "QUANT_MARKET_STATE": market_state,
            "QUANT_TREND_DIRECTION": final_signal,
            "CONFIDENCE_SCORE": confidence_score,
            # "MEMORY_CYCLE": "UNKNOWN",
            "SUPPORT_PCT": support_pct,
            "RESISTANCE_PCT": resistance_pct,
            "IS_LOWEST_ZONE": is_lowest_zone,
            "IS_HIGHEST_ZONE": is_highest_zone,
            "AI_SUMMARY": f"Slope({slope:.4f}) 및 Hull Suite({hull_signal}) 필터 교차 검증 결과 '{final_signal}' 방향성이 확정되었습니다."
        }

    except Exception as e:
        log_to_file(f"❌ [Quant 엔진 오류 발생]: {e}")
        return default_response

#-----------------------------------------------------------------------------------------

def analyze_range_market(df_lev, window=20):
    """
    [횡보장 전용 평균회귀 엔진]
    볼린저 밴드(20, 2) + RSI(14)를 조합하여 박스권 매매 시그널을 추출합니다.
    """
    # 1) 함수 상단 default_response 수정
    default_response = {
        "QUANT_MARKET_STATE": "RANGE",  # 👈 AI_MARKET_STATE -> QUANT_MARKET_STATE
        "QUANT_TREND_DIRECTION": "NEUTRAL",
        "CONFIDENCE_SCORE": 75.0,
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
    
    # 🔴 수정 1: 가격 안전 추출
    curr_price = safe_get_last(series)

    # 1. 볼린저 밴드 계산 (20봉, 2표준편차)
    sma = safe_get_last(series.rolling(window=window).mean())
    std = safe_get_last(series.rolling(window=window).std())
    
    upper_band = sma + (2 * std)  # 상단 저항선
    lower_band = sma - (2 * std)  # 하단 지지선
    
    # %b (밴드 내 현재가 위치: 0이면 하단, 1이면 상단)
    percent_b = (curr_price - lower_band) / (upper_band - lower_band + 1e-9)

    # 2. RSI 계산 (14봉)
    # 🔴 수정 2: calculate_rsi 반환값이 float/Series 무엇이든 안전하게 처리
    rsi_raw = calculate_rsi(series, period=14)
    curr_rsi = safe_get_last(rsi_raw)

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

    # 🔴 누락되었던 CONFIDENCE_SCORE 계산 로직 추가
    # RSI가 50(중립)에서 멀어질수록(과매도/과열) 확신도 증가 (0~100 범위 보장)
    raw_confidence = abs(50.0 - curr_rsi) * 2
    confidence_score = int(min(100, max(0, raw_confidence)))

    log_to_file(
        f"🌀 [횡보장 분석] Signal: {signal} | %b: {percent_b:.2f} | RSI: {curr_rsi:.1f} | "
        f"하단: {lower_band:.0f} / 상단: {upper_band:.0f}"
    )

    return {
        "QUANT_MARKET_STATE": "RANGE",  # 👈 AI_MARKET_STATE -> QUANT_MARKET_STATE
        "QUANT_TREND_DIRECTION": signal,
        "CONFIDENCE_SCORE": confidence_score,
        "SUPPORT_PCT": support_pct,
        "RESISTANCE_PCT": resistance_pct,
        "IS_LOWEST_ZONE": is_lowest_zone,
        "IS_HIGHEST_ZONE": is_highest_zone,
        "AI_SUMMARY": f"횡보장 전용 엔진 분석 결과(%b: {percent_b:.2f}, RSI: {curr_rsi:.1f}) {signal} 신호입니다."
    }

###############################################################################################################


def safe_float(val, default=0.0):
    """안전한 float 변환 헬퍼 함수"""
    try:
        return float(val) if val is not None and str(val).strip() != "" else default
    except (ValueError, TypeError):
        return default

def update_live_config(state, direction, confidence, support, resistance, is_lowest, is_highest, reason, summary, pattern, completion, risk):
    global LIVE_CONFIG
    
    # 1. LIVE_CONFIG 딕셔너리 갱신 (기존 코드 유지)
    LIVE_CONFIG['MARKET_STATE'] = state
    LIVE_CONFIG['TREND_DIRECTION'] = direction
    LIVE_CONFIG['CONFIDENCE_SCORE'] = confidence
    LIVE_CONFIG['SUPPORT_PCT'] = support        # <-- 이 값이 H열에 들어갈 지지선
    LIVE_CONFIG['RESISTANCE_PCT'] = resistance  # <-- 이 값이 I열에 들어갈 저항선
    LIVE_CONFIG['IS_LOWEST_ZONE'] = is_lowest   # <-- 이 값이 J열에 들어갈 최저점 여부
    LIVE_CONFIG['IS_HIGHEST_ZONE'] = is_highest # <-- 이 값이 K열에 들어갈 최고점 여부
    LIVE_CONFIG['REASON'] = reason
    LIVE_CONFIG['AI_SUMMARY'] = summary
    LIVE_CONFIG['PATTERN_DETECTED'] = pattern
    LIVE_CONFIG['PATTERN_COMPLETION'] = completion
    LIVE_CONFIG['RISK_LEVEL'] = risk

    # 2. 📊 구글 시트 H, I, J, K 열 실시간 업데이트 로직 추가
    def _update_sheet_indicators():
        try:
            import json, gspread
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

            # H(8): SUPPORT_PCT, I(9): RESISTANCE_PCT, J(10): IS_LOWEST_ZONE, K(11): IS_HIGHEST_ZONE
            # 2행(가장 최근 데이터 줄)에 업데이트
            sheet.update_cell(2, 8, str(support))
            sheet.update_cell(2, 9, str(resistance))
            sheet.update_cell(2, 10, str(is_lowest))
            sheet.update_cell(2, 11, str(is_highest))

        except Exception as sheet_err:
            log_to_file(f"⚠️ [시황 업데이트 중 시트 H~K열 기록 실패]: {sheet_err}")

    # 스레드를 통해 비동기로 시트 업데이트 (프로그램 지연 방지)
    import threading
    t = threading.Thread(target=_update_sheet_indicators, daemon=True)
    t.start()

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
    """퀀트 지표 계산 및 LLM 시황 분석만 전담하여 LIVE_CONFIG를 갱신합니다."""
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
    # 🛑 데이터 수가 부족하면 퀀트/LLM 전체 스킵 및 관망(NEUTRAL) 유지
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

    # 2. Pure Quant 기본 및 Zone/지지저항 계산
    log_to_file("⚙️ [Quant 엔진] 퀀트 지표 및 지지/저항 구간 연산 중...")
    master_quant = master_quant_engine(df_lev_sheet)
    q_state = master_quant.get("QUANT_MARKET_STATE", "RANGE")
    q_dir = master_quant.get("QUANT_TREND_DIRECTION", "NEUTRAL")

    calc_fn = globals().get('calculate_support_resistance', calculate_support_resistance_fallback)
    calc_sup, calc_res = calc_fn(df_lev_sheet)
    q_lowest, q_highest = calculate_zone_bounds(df_lev_sheet, window=20, threshold=0.05)

    log_to_file(f"📊 [Quant 연산 결과] 장세: {q_state} | 방향: {q_dir} | 지지: {calc_sup}% / 저항: {calc_res}%")

    # Pure Quant 지표 직접 반영
    LIVE_CONFIG["QUANT_MARKET_STATE"] = q_state
    LIVE_CONFIG["QUANT_TREND_DIRECTION"] = q_dir
    LIVE_CONFIG["SUPPORT_PCT"] = calc_sup
    LIVE_CONFIG["RESISTANCE_PCT"] = calc_res
    LIVE_CONFIG["IS_LOWEST_ZONE"] = q_lowest
    LIVE_CONFIG["IS_HIGHEST_ZONE"] = q_highest

    # 3. LLM 분석 요청 (ON / OFF)
    if GEMINI_ENABLED:
        log_to_file("🧠 [LLM 모드] 제미나이 AI 시황 분석 및 패턴 감지를 요청합니다...")
        try:
            # 💡 df_lev_sheet(DataFrame) 전달
            llm_res = llm_request(df_lev_sheet)

            # 만약 llm_res가 None이거나 dict가 아니면 예외 발생시켜 Quant로 전환
            if not isinstance(llm_res, dict):
                raise ValueError(f"llm_request 반환 타입 불일치 (반환값: {type(llm_res)})")

            # --- [패턴 및 리스크 데이터 정제 및 검증] ---
            ai_state = llm_res.get("AI_MARKET_STATE", q_state)
            ai_dir = llm_res.get("AI_TREND_DIRECTION", q_dir)
            ai_conf = safe_float(llm_res.get("CONFIDENCE_SCORE", 75.0))
            reason = llm_res.get("REASON", "LLM 판단")
            summary = llm_res.get("AI_SUMMARY", "LLM 분석 완료")

            raw_pattern = str(llm_res.get("PATTERN_DETECTED", "NEUTRAL")).strip().upper()
            valid_patterns = {"NEUTRAL", "HEAD_AND_SHOULDERS", "INVERSE_HS", "DOUBLE_TOP", "DOUBLE_BOTTOM"}
            pattern = raw_pattern if raw_pattern in valid_patterns else "NEUTRAL"

            completion = int(safe_float(llm_res.get("PATTERN_COMPLETION", 0)))
            completion = max(0, min(100, completion))

            raw_risk = str(llm_res.get("RISK_LEVEL", "LOW")).strip().upper()
            risk = raw_risk if raw_risk in {"LOW", "MEDIUM", "HIGH"} else "LOW"

            log_to_file(f"✅ [LLM 분석 성공] AI 장세: {ai_state} | AI 방향: {ai_dir} | 확신도: {ai_conf}% | 리스크: {risk}")
            log_to_file(f"   ┗ 📝 [AI 근거]: {reason}")

            if pattern in ["HEAD_AND_SHOULDERS", "DOUBLE_TOP"] and completion >= 80:
                log_to_file(f"⚠️ [패턴 경보] 하락 패턴({pattern}) 완성도 {completion}% 감지! 리스크 -> HIGH 격상 및 하드스탑 축소")
                risk = "HIGH"
                LIVE_CONFIG['HARD_STOP_PERCENT'] = min(LIVE_CONFIG.get('HARD_STOP_PERCENT', 2.0), 1.0)
            
            elif pattern in ["INVERSE_HS", "DOUBLE_BOTTOM"] and completion >= 80:
                log_to_file(f"📈 [패턴 신호] 상승 반전 패턴({pattern}) 완성도 {completion}% 감지!")
                risk = "LOW"

            update_live_config(
                state=ai_state,
                direction=ai_dir,
                confidence=ai_conf,
                support=calc_sup,
                resistance=calc_res,
                is_lowest=q_lowest,
                is_highest=q_highest,
                reason=reason,
                summary=summary,
                pattern=pattern,
                completion=completion,
                risk=risk
            )
        except Exception as llm_err:
            log_to_file(f"⚠️ [LLM 호출 실패 ➡️ Pure Quant 자동 전환]: {llm_err}")
            
            # 🎯 LLM 예외 발생 시 포지션 보존
            current_dir = LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL")

            target_dir = q_dir if q_dir != "NEUTRAL" else (current_dir if 
            current_dir in ["BULLISH", "BEARISH"] else "NEUTRAL")

            update_live_config(
                state=q_state,
                direction=target_dir,
                confidence=100.0,
                support=calc_sup,
                resistance=calc_res,
                is_lowest=q_lowest,
                is_highest=q_highest,
                reason="LLM 오류로 인한 Pure Quant 자동 적용",
                summary="Pure Quant 대체 동작",
                pattern="NEUTRAL",
                completion=0,
                risk="LOW"
            )
    else:
        log_to_file("🧪 [Pure Quant 모드] GEMINI_ENABLED=False 상태이므로 퀀트 지표로 동기화합니다.")
        
        # 🎯 [수정] 억지로 이전 포지션을 읽어와 BULLISH로 만자리 만드는 로직을 제거합니다.
        # 퀀트 산출 결과(q_dir)가 NEUTRAL이면 정확하게 NEUTRAL을 유지합니다.
        final_dir = q_dir

        update_live_config(
            state=q_state,
            direction=final_dir, # 퀀트 산출 방향(q_dir) 적용
            confidence=100.0,
            support=calc_sup,
            resistance=calc_res,
            is_lowest=q_lowest,
            is_highest=q_highest,
            reason="Pure Quant 알고리즘 자동 산출",
            summary="100% Quant 지표 모드 동작 중",
            pattern="NEUTRAL",
            completion=0,
            risk="LOW"
        )

    log_to_file("✅ [시황분석 완료] LIVE_CONFIG 동기화 완료")
    return True

def sync_user_settings():
    """SETTING 시트에서 손절/익절/트레일링 수치를 읽어 LIVE_CONFIG에 동기화합니다."""
    global spreadsheet, LIVE_CONFIG, BASELINE_CONFIG
    if spreadsheet is None:
        return

    try:
        worksheet = spreadsheet.worksheet("SETTING")
        all_values = worksheet.get_all_values()
        if len(all_values) >= 2:
            headers = [str(h).strip() for h in all_values[0]]
            values = [str(v).strip() for v in all_values[1]]
            sheet_dict = dict(zip(headers, values))

            LIVE_CONFIG['TRAILING_START_PERCENT'] = safe_float(sheet_dict.get("TRAILING_START_PERCENT"), BASELINE_CONFIG.get("AI_TRAILING_START_PERCENT", 3.0))
            LIVE_CONFIG['TRAILING_STOP_PERCENT'] = safe_float(sheet_dict.get("TRAILING_STOP_PERCENT"), BASELINE_CONFIG.get("AI_TRAILING_STOP_PERCENT", 0.5))
            LIVE_CONFIG['HARD_STOP_PERCENT'] = safe_float(sheet_dict.get("HARD_STOP_PERCENT"), BASELINE_CONFIG.get("AI_HARD_STOP_PERCENT", 2.0))
            LIVE_CONFIG['TARGET_PROFIT_PERCENT'] = safe_float(sheet_dict.get("TARGET_PROFIT_PERCENT"), BASELINE_CONFIG.get("AI_TARGET_PROFIT_PERCENT", 9.0))
    except Exception as sheet_err:
        log_to_file(f"⚠️ [SETTING 시트 읽기 실패]: {sheet_err}")

def record_trading_log():
    """현재 LIVE_CONFIG 상태를 구글 시트 TRADING 탭에 한 줄 기록합니다."""
    global spreadsheet, LIVE_CONFIG
    if spreadsheet is None:
        return

    try:
        trading_sheet = spreadsheet.worksheet("TRADING")
        KST = timezone(timedelta(hours=9))
        now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")

        row_data = [
            now_str,
            LIVE_CONFIG.get("AI_MARKET_STATE", "RANGE"),
            LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL"),
            LIVE_CONFIG.get("CONFIDENCE_SCORE", 75.0),

            LIVE_CONFIG.get("PATTERN_DETECTED", "NEUTRAL"),
            LIVE_CONFIG.get("PATTERN_COMPLETION", 0),
            LIVE_CONFIG.get("RISK_LEVEL", "LOW"),

            LIVE_CONFIG.get("SUPPORT_PCT", 0.0),
            LIVE_CONFIG.get("RESISTANCE_PCT", 0.0),
            LIVE_CONFIG.get("IS_LOWEST_ZONE", False),
            LIVE_CONFIG.get("IS_HIGHEST_ZONE", False),

            LIVE_CONFIG.get("QUANT_MARKET_STATE", "RANGE"),
            LIVE_CONFIG.get("QUANT_TREND_DIRECTION", "NEUTRAL"),
            LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 9.0),
            LIVE_CONFIG.get("TRAILING_START_PERCENT", 3.0),
            LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.5),
            LIVE_CONFIG.get("HARD_STOP_PERCENT", 2.0),
            LIVE_CONFIG.get("REASON", "LLM 판단"),
            LIVE_CONFIG.get("AI_SUMMARY", "분석 완료")
        ]
        trading_sheet.insert_row(row_data, 2)
    except Exception as e:
        log_to_file(f"⚠️ [구글 시트 기록 실패]: {e}")        

# ==============================================================================
# 📥 LLM_THREAD (유지)
# Thread 3
# ==============================================================================
# def llm_thread():
#     log_to_file("⏱️ [Quant/LLM 스케줄러 스레드] 가동 시작")
    
#     while True:
#         try:
#             # 엔진이 꺼져있을 때는 10초 대기 후 재확인
#             if not IS_ENGINE_RUNNING:
#                 time.sleep(10)
#                 continue

#             # 1. 시황 분석 (퀀트 + LLM)
#             if update_market_analysis():
#                 # 2. 사용자 설정 동기화
#                 sync_user_settings()
#                 # 3. 로그 기록
#                 record_trading_log()

#         except Exception as e:
#             log_to_file(f"❌ [스케줄러 루프 예외 발생]: {e}")

#         # 10분(600초) 대기
#         time.sleep(600)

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
                        # f"🧠 <b> AI 시황 분석</b>\n"
                        # f" 🌐 AI 상태: {LIVE_CONFIG['AI_MARKET_STATE']}\n"
                        # f" 📈 AI 방향: {LIVE_CONFIG['AI_TREND_DIRECTION']}\n"
                        # f" 📝 <b>AI 시황:</b>\n {LIVE_CONFIG.get('AI_SUMMARY', '분석 대기 중...')}\n"
                        # f"\n"
                        f"📐 <b> QUANT 엔진</b>\n"
                        f" 🌐 AI 상태: {LIVE_CONFIG['QUANT_MARKET_STATE']}\n"
                        f" 📈 AI 방향: {LIVE_CONFIG['QUANT_TREND_DIRECTION']}\n"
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

                # elif text == "/sync":
                #     sync_config_to_trading_sheet()   # ← 추가
                #     send_telegram_message("🧠 <b>AI 시장 분석 동기화 중(수동)...</b>")
                #     threading.Thread(target=run_llm_analysis, daemon=True).start()
                    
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
                            'CONFIDENCE_SCORE': 75.0,
                            'QUANT_MARKET_STATE': 'RANGE',          
                            'QUANT_TREND_DIRECTION': 'NEUTRAL',

                            'SUMMARY': '⚡ 사용자에 의한 수동 전량 청산 완료 후 대기 상태'
                        })

                    except Exception as e:
                        log_to_file(f"❌ [/sell 수동 청산 처리 중 예외 발생]: {e}")
                        send_telegram_message( f"❌ <b>시스템 오류:</b> 청산 처리 중 예외가 발생했습니다.\n{e}")

                # elif text == "/gemini":
                #     global GEMINI_ENABLED
                #     if not GEMINI_ENABLED:
                #         GEMINI_ENABLED = True
                #         send_telegram_message (f"ℹ️ Gemini AI 분석 엔진 ON")           
                #     else:
                #         GEMINI_ENABLED = False
                #         send_telegram_message (f"🔴 Gemini AI 분석 엔진 OFF")           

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
                    log_to_sheet_col(COL_SUMM,f"📌 매수가능수량 확인 종목={target_ticker} | 수량={qty_to_buy}")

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
                        log_to_sheet_col(COL_SUMM,f"ℹ️ 수동 진입 완료: {stock_name} {qty_to_buy}주 추가 물량 확보 성공.")
                    else:
                        send_telegram_message(f"❌ <b>오류:</b> {stock_name} 주문 집행 중 증권사 모듈 에러가 발생했습니다.")

        except: time.sleep(5)
        time.sleep(0.5)

def sync_account_position():
    """재시작 시 실제 계좌 잔고를 조회하여 LIVE_CONFIG의 포지션 상태를 복원"""
    try:
        # 강제로 최신 계좌 잔고 조회 (force=True)
        total_eval, cash, holdings = account_balance(force=True)
        
        has_leverage = False
        has_inverse = False

        # 보유 종목(holdings) 순회 확인
        # (holdings 내부 키 이름이 'pdno' 또는 'code', 수량이 'hldg_qty' 또는 'qty' 등일 수 있으니 확인 필요)
        for item in holdings:
            code = item.get('pdno') or item.get('code') or item.get('symbol', '')
            qty = int(safe_float(item.get('hldg_qty') or item.get('qty', 0)))
            
            if qty > 0:
                # 069500: KODEX 200 (또는 레버리지 종목코드)
                if code in ["069500", "122630"]:  
                    has_leverage = True
                # 인버스 종목코드 (필요시 추가)
                elif code in ["114800", "252670"]: 
                    has_inverse = True

        if has_leverage:
            LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH"
        elif has_inverse:
            LIVE_CONFIG["CURRENT_POSITION"] = "BEARISH"
        else:
            LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"

        log_to_file(f"🔄 [계좌 동기화 완료] 현재 포지션: {LIVE_CONFIG['CURRENT_POSITION']} (레버리지:{has_leverage}, 인버스:{has_inverse})")
        
    except Exception as e:
        log_to_file(f"⚠️ [계좌 동기화 실패] {e}")
        # 실패 시 기본값 안전하게 NEUTRAL 유지
        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"

# ==============================================================================
# 🚀 메인 엔트리 포인트 및 멀티 스레드 분기 기동
# ==============================================================================
def main():
    init_db()
    load_config_from_google_sheet()
    get_access_token() 


# 📌 [추가] 메인 매매/수집 루프가 시작되기 전 계좌 잔고 동기화!
    try:
        sync_account_position()
        log_to_file("🔄 [초기화] 계좌 잔고 동기화 완료")
    except Exception as e:
        log_to_file(f"⚠️ [초기화 실패] 계좌 동기화 중 오류: {e}")

    # 1. 주가 데이터 수집 & 정량 분석 워커 스레드(1분 주기 )
    # 데이터 모으고 정량 분석 하는 쓰레드.
    threading.Thread(target=data_thread, daemon=True).start()
    
    # 2. 초고속 실시간 손절/익절 감시 워커 ⚡ (10초 주기)
    threading.Thread(target=stop_loss_thread, daemon=True).start()

    # 3. AI 장중 제미나이 정기 동적 스케줄링 타이머 스레드 (약 10분 주기)
    # 💡 GEMINI_ENABLED와 GEMINI_AUTO_SYNC_ENABLED가 모두 True일 때만 스레드 시작
    # 의사 결정 하는 쓰레드.
    # if GEMINI_ENABLED :
    #     threading.Thread(target=llm_thread, daemon=True).start()
    #     print("🤖 [Gemini] 10분 정기 동적 스케줄링 스레드가 시작되었습니다.")
    # else:
    #     print("⏸️ [Gemini] 정기 스케줄링이 비활성화되었습니다. (수동 /sync 가능)")
    
    # 4. 텔레그램 메신저 명령어 리스너 스레드
    threading.Thread(target=telegram_thread, daemon=True).start()
    
    while True: 
        time.sleep(1)

if __name__ == "__main__":
    try:
        main() # 딱 한 번만 깔끔하게 실행됨!

    except Exception as e:
        print(f"❌ [치명적 오류] 서버 시작 실패: {e}")
        import traceback
        traceback.print_exc()

