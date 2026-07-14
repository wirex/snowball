# -*- coding: utf-8 -*-
# server.py
# 실시간 트레일링스탑 엔진 + 분할 매수 제어 + 재진입 방지 락 완벽 통합. 19.0 이 실험 하는 최종이 되기를..
VERSION = "v19.3.2"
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
from google.oauth2.service_account import Credentials
from google import genai
from datetime import datetime, timedelta, timezone

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

print(f"\nStarting WaveEngine Max-Control System ({VERSION})...\n")
################################
# TRADING_MODE = "KOR" # USA 
################################

SYS_DIR = '/Users/wirex/src/trading'   # 마지막에 / 빼는 게 좋음
CONFIG_PATH = os.path.join(SYS_DIR, 'config.json')
STATE_PATH = os.path.join(SYS_DIR, 'trading_state.json')
LOG_FILE = os.path.join(SYS_DIR, 'server.log')
SERVICE_ACCOUNT = os.path.join(SYS_DIR, 'service_account.json')
DB_PATH = os.path.join(SYS_DIR, 'trading_history.db')

# --- [🎯 매매 타겟 정의] ---
KOR_MONITOR = "000660"          # 선행 지표: SK하이닉스
KOR_LEV = "069500"              # 매매 타겟: KODEX 200 레버리지
KOR_INV = "114800"              # 매매 타겟: KODEX 인버스

################################
# USA_MONITOR = "SOXX"
# USA_LEV = "SOXL"  
# USA_INV = "SOXS"  
################################

ACCESS_TOKEN = ""
TOKEN_EXPIRE_TIME = 0

# --- [🛡️ 글로벌 제어 변수] ---
TODAY_LOSS_COUNT = 0          
MAX_ALLOWED_LOSSES = 5        
TRADING_SHUTDOWN_TODAY = False 
IS_ENGINE_RUNNING = True        # /start, /stop 제어용 글로벌 플래그
MANUAL_CLEAR_LOCK = False       # 💡 [신규] /sell 청산 혹은 손절 후 당일 자동 재진입 금지 플래그
# ⏳ 토글 및 역상 스위칭 방지를 위한 글로벌 제어 변수
LAST_POSITION_SWITCH_TIME = datetime.now() - timedelta(minutes=10)  # 초기화 (즉시 진입 가능 상태)
# LAST_TRIGGERED_SIGNAL = "NEUTRAL"                                   # 마지막으로 발동된 신호 저장 ('bullish' 또는 'bearish')

# 글로벌 제어 변수 정의 구역에 추가
CURRENT_LEV_SLOPE = 0.0
CURRENT_HYNIX_SLOPE = 0.0
#
LAST_ORDER_SIGNAL = None
GEMINI_ENABLED = False   # 기본값 on
spreadsheet = None
trading_shutdown_flag = True

LAST_SIGNAL = "NEUTRAL"
LAST_DECISION_SIGNAL = None

########################################################
def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f: return json.load(f)
    raise FileNotFoundError("❌ config.json을 찾을 수 없습니다.")

CONFIG = load_config()

# --- [🔄 실시간 매매 알고리즘 매개변수 (구글 시트 CONFIG 탭에서 연동)] ---
LIVE_CONFIG = {
    # 🧠 [AI 일간 거시 영역]
    "AI_MARKET_STATE":"RANGE",
    "AI_TREND_DIRECTION":"NEUTRAL",
    "CONFIDENCE_SCORE":0.0, 
    #
    "AI_TRAILING_START_PERCENT" :2.0,
    "AI_TRAILING_STOP_PERCENT" :2.0,
    "AI_HARD_STOP_PERCENT" :2.0,
    "AI_BUY_SLOPE_THRESHOLD": 0.12,
    "AI_SELL_SLOPE_THRESHOLD": -0.12,
    "AI_BUY_SLOPE_THRESHOLD": 0.12,
    "AI_SELL_SLOPE_THRESHOLD": -0.12,
    # 📐 [실시간 분당 정량 영역]
    "MARKET_STATE": "RANGE",    # 실시간 엔진 상태 (STRONG_TREND_UP / STRONG_TREND_DOWN / RANGE)
    "TREND_DIRECTION": "NEUTRAL",        # 실시간 수식 신호 (BULLISH / BEARISH / NEUTRAL)
    #
    # 3종.. 손실 로스 하는 파라메터들..
    # 💡 [누락 해결] 실시간 트레일링 스탑 / 하드 손절용 파라미터 3종 추가!
    "TRAILING_START_PERCENT": 2.0,   # 트레일링 스탑 발동 기준 수익률 (%)
    "TRAILING_STOP_PERCENT": 2.0,    # 고점 대비 허용할 하락 폭 (%)
    "HARD_STOP_PERCENT": 2.0,        # 진입가 대비 무조건 청산할 하드 손절 라인 (%)
    #
    "BUY_SLOPE_THRESHOLD": 0.12,
    "SELL_SLOPE_THRESHOLD": -0.12,
    #
    "DECISION": "",
    "SUMMARY":"",
    #
    # "DAILY_MACRO_VIEW": "DYNAMIC_WAIT",  # AI 일간 시황 (RANGE / BULL_MARKET / BEAR_MARKET 등)
    # "DAILY_TREND": "NEUTRAL",            # AI 일간 방향 (BULLISH / BEARISH / NEUTRAL)
    "AI_SUMMARY": "", # 👈 기존 SUMMARY를 AI_SUMMARY로 분리
    # 설정값 및 기타
    "MAX_INVEST_RATIO": 1,
    "MAX_ENTRY_COUNT": 100,

}
BASELINE_CONFIG = {}
# LAST_SUMMARY = ""
LAST_TREND_DIRECTION = "NEUTRAL"


# ==============================================================================
# 💾 SQLite3 및 로컬 내부 로직
# ==============================================================================
def init_db():
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS trade_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, ticker TEXT,
                side TEXT, qty INTEGER, price REAL, pattern TEXT, is_simulation INTEGER
            )
        ''')
        conn.commit()
        conn.close()
    except Exception as e: print(f"❌ [DB 초기화 에러]: {e}")

def log_trade_to_db(ticker, side, qty, price, pattern, is_sim):
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("""
            INSERT INTO trade_history (timestamp, ticker, side, qty, price, pattern, is_simulation)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (timestamp, ticker, side, int(qty), float(price), pattern, 1 if is_sim else 0))
        conn.commit()
        conn.close()
    except Exception as e: log_to_file(f"❌ [DB 저장 실패]: {e}")

# --- 기존 load_trading_state() 함수 수정 및 보완 ---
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
#################################################################################
# 제미나이 AI 클라이언트 인증 처리
if CONFIG.get("GEMINI_API_KEY"):
    ai_client = genai.Client(api_key=CONFIG.get("GEMINI_API_KEY"))
    print("🟢 [Gemini AI] 신형 API 인증 설정 완료.")
else:
    print("⚠️ [Gemini AI] API_KEY가 config.json에 누락되었습니다.")

#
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
#
# ==============================================================================
# 📥 상태 및 유틸리티 함수
# ==============================================================================
def log_to_sheet_decision(trade_log_text):
    """
    📊 [구글 시트 TRADING 탭 실시간 매매 일지 기록]
    TRADING 시트의 2번째 줄에 새로운 빈 행을 삽입하고, 
    O2 셀(15번째 컬럼)에 전달받은 텍스트를 기록합니다.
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
            log_to_file(f"📊 [시트 빈 행 삽입] TRADING 시트 2번째 행 생성 완료")
            
            # Q2 셀(17번째 열)에 텍스트 업데이트
            sheet.update_cell(2, 17, trade_log_text)
            log_to_file(f"📊 [시트 기록 성공] TRADING O2 ➡️ '{trade_log_text}'")
            return True
            
    except Exception as e:
        log_to_file(f"❌ [구글 시트 업데이트 중 오류]: {e}")
        
    return False

def execute_market_order(ticker, side, qty):
    """
    시장가 주문 집행 및 구글 시트 TRADING 탭 K 컬럼 실시간 매매 내역 기록 엔진
    - side: 'BUY' 또는 'SELL'
    - 성공 시 K 컬럼(11번째 열)에 "매수 : (종목명)(수량주)" 형태로 기록
    """
    if qty <= 0:
        return False
        
    log_to_file(f"☎️ [주문 실행 시도] {ticker} | {side} | {qty}주 시장가 주문")
    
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
            side_kor = "매수" if side == "BUY" else "매도"
            trade_log_text = f"{side_kor} : {stock_name}({int(qty)}주)"
            
            # 새로 만든 간결한 구글 시트 기록 전용 함수 호출
            log_to_sheet_decision(trade_log_text)
            # =========================================================================
            return True
        
        else:
            msg = res_json.get("msg1", "오류 메시지 없음")
            log_to_file(f"❌ [주문 실패] {res_json.get('rt_cd')} | {msg}")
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

    # except requests.exceptions.RequestException as e:
    #     log_to_file(f"[잔고조회 HTTP 오류] {e}")
    #     time.sleep(1.5)  # 👈 에러가 났을 때는 즉시 다음 3초를 세지 말고, 1.5초 정도 숨을 고르고 다음 루프로 넘어가도록 유도
    #     return 0, 0, {}
    except Exception as e:
            log_to_file(f"[잔고조회 예외] {e}")
            # 에러 메시지에 초당 거래건수 초과(EGW00215)가 포함되어 있는지 확인
            if "EGW00215" in str(e) or "초당 거래건수" in str(e):
                log_to_file("⚠️ [API 과부하 방지] 초당 거래건수 초과 감지. 3초간 강제 대기 후 루프를 재개합니다.")
                time.sleep(3.0) # 🚨 1.0초에서 3.0초로 늘려서 한투 트래픽 차단 주기를 완전히 벗어납니다.
            else:
                log_to_file(f"⚠️ 잔고 조회 실패: {e}")
                time.sleep(1.5) # 일반 에러 시에도 숨고르기 지정
                
            return BALANCE_CACHE["total_eval"], BALANCE_CACHE["cash"], BALANCE_CACHE["holdings"] # 🚨 0, 0, {} 대신 캐시된 기존 데이터를 주어 하단 엔진이 꼬이지 않게 함
        
# ==============================================================================
# 📈 OLS 최소자승법 기반 5분 분봉 선형 회귀 기울기 계산 함수
# ==============================================================================
def calculate_slope(df, column='stck_prpr', window=5):
    if df is None or len(df) < window: return 0.0
    try:
        y = df[column].tail(window).values
        x = np.arange(window)
        slope = np.polyfit(x, y, 1)[0]
        current_price = y[-1]
        if current_price > 0: return (slope / current_price) * 100
    except Exception as e: log_to_file(f"❌ [기울기 연산 에러]: {e}")
    return 0.0

# ==============================================================================
# 🤖 debug_dataframe
# ==============================================================================
def debug_dataframe(name, df):

    if df is None:
        log_to_file(f"❌ {name}: None")
        return

    if df.empty:
        log_to_file(f"⚠️ {name}: EMPTY")
        return

    log_to_file(
        f"""
📊 {name}
rows={len(df)}
columns={list(df.columns)}
last_price={df.iloc[-1].get('stck_prpr')}
last_time={df.iloc[-1].get('stck_bsop_date')}
"""
    )

# ==============================================================================
# 🤖 실시간 분봉 동기화 및 메인 워커 루프
# ==============================================================================
def data_fetch_and_sheet_sync_worker():
    global MANUAL_CLEAR_LOCK
    
    df_kor = None
    df_lev = None
    df_inv = None
    # df_monitor = None

    log_to_file("🤖 [데이터 수집 및 실시간 매매 조건 검색 엔진] 가동 시작")
    
    # 장 마감 청산이 오늘 실행되었는지 체크하는 플래그
    is_market_closing_cleared = False 
    
    while True:
        try:
            # 💡 [여기에 배치]: 매 1분 주기가 시작될 때마다 구글 시트 설정을 최신 상태로 새로고침합니다.
            load_config_from_google_sheet()
            
            #
            log_to_file("🤖 [data_fetch_and_sheet_sync_worker] 가동 중")
            if not IS_ENGINE_RUNNING:
                time.sleep(10)
                continue

            now = datetime.now()
            current_time_str = now.strftime("%H%M")

             # ✅ 국장 시간에만 동작
            if now.weekday() >= 5 or not ("0900" <= current_time_str < "1530"):
                log_to_file("🌙 장외 시간 - 대기중")
                time.sleep(300)      # 5분마다만 확인
                continue

            # 1. 📅 날짜가 바뀌면 장 마감 청산 완료 플래그 초기화
            if current_time_str == "0830":
                is_market_closing_cleared = False

            if now.weekday() < 5 and ("0900" <= current_time_str <= "1530"):
                
                # 🚨 [신규 추가] ⏱️ 오후 3시 20분 ~ 3시 30분 사이 당일 포지션 전량 강제 매도 (오버나잇 방지)
                if "1520" <= current_time_str < "1530":
                    if not is_market_closing_cleared:
                        log_to_file("⏱️ [장 마감 타임가드] 3시 20분 도달. 당일 포지션 전량 청산 및 오버나잇 방지 가드 발동.")
                        send_telegram_message("⏱️ <b>[장 마감 타임가드]</b> 동시호가 진입 전 당일 포지션 전량 청산을 시작합니다.")
                        
                        total_eval, cash, holdings = fetch_account_balance()
                        for target_ticker in [KOR_LEV, KOR_INV]:
                            if target_ticker in holdings:
                                qty_to_sell = holdings[target_ticker]["qty"]
                                pname = holdings[target_ticker]["pname"]
                                if qty_to_sell > 0:
                                    old_cash = cash
                                    success = execute_market_order(target_ticker, "SELL", qty_to_sell)
                                    if success:
                                        #
                                        total_eval, cash, holdings = wait_for_cash(old_cash)
                                        #
                                        send_telegram_message(f"✅ <b>장마감 강제 청산 완료:</b> {pname} {qty_to_sell}주 매도 완료")
                        
                        MANUAL_CLEAR_LOCK = True  # 당일 추가 진입 금지
                        is_market_closing_cleared = True # 오늘 청산 완료 처리
                        time.sleep(60)
                        continue

            # if 밖에 위치 해야 함
            # --- 기존 수집 및 분석 로직 ---
            # if TRADING_MODE == "KOR":
            df_kor = fetch_minutes_only_from_kor(KOR_MONITOR)
            if df_kor is None:
                log_to_file("❌ df_kor is None")
            elif df_kor.empty:
                log_to_file("❌ df_kor is EMPTY")
            else:
                log_to_file(f"✅ df_kor rows = {len(df_kor)}")
            
                sync_df_to_google_sheet(df_kor)
                
            time.sleep(1)
            df_lev = fetch_minutes_only_from_kor(KOR_LEV)
            df_inv = fetch_minutes_only_from_kor(KOR_INV)

            #
            if (
                df_lev is not None 
                and not df_lev.empty
                and df_kor is not None
                and not df_kor.empty
            ):
                run_slope_trend_analysis(df_lev, df_inv, df_kor)
            else:
                log_to_file(
                    f"⚠️ 분석 스킵 "
                    f"LEV:{len(df_lev) if df_lev is not None else 0}, "
                    f"MONITOR:{len(df_kor) if df_kor is not None else 0}"
                )
            #   
            time.sleep(60)
               
        except Exception as e:
            log_to_file(
                f"{e}\n\n{traceback.format_exc()}"
            )
            time.sleep(60)


# ==============================================================================
# 🎯 [순위 1] 실시간 익절/손절 트레일링 스탑 감시 및 집행 코어 엔진 (TRAIL_STOP AND HARD_STOP))
# ==============================================================================
def run_realtime_stop_loss_engine(df_lev, df_inv):
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, MANUAL_CLEAR_LOCK,trading_shutdown_flag
    
    # log_to_file("📉 [run_realtime_stop_loss_engine] ")
    try:
        # 🚨 [방어 코드 1] 한투 500 에러 발생 시 엔진이 죽거나 꼬이지 않게 통째로 패스
        # total_eval, cash, holdings = fetch_account_balance()
        try:
            total_eval, cash, holdings = fetch_account_balance()
        except Exception as balance_err:
            log_to_file(f"⚠️ [한투 서버 통신 장애] 잔고 조회 실패 (3초 후 재시도): {balance_err}")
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

        if TRADING_SHUTDOWN_TODAY and trading_shutdown_flag: 
                send_telegram_message(f"당일 매매 종료 = {TRADING_SHUTDOWN_TODAY}")
                trading_shutdown_flag = False  # 1번 실행 후 False로 만들어 차단
                return

        for ticker in [KOR_LEV, KOR_INV]:
            if ticker not in holdings: continue
            
            holding_info = holdings[ticker]
            qty = holding_info["qty"]
            # pprice = holding_info["pprice"]
            pprice = holding_info["avg_price"]
            # 🛡️ [영구 패치] 평단가(pprice)가 0 이하로 잘못 들어온 경우 예외 방어 후 스킵
            if pprice <= 0:
                continue
            df_target = df_lev if ticker == KOR_LEV else df_inv
            current_price = float(df_target['stck_prpr'].iloc[-1]) if (df_target is not None and not df_target.empty) else holding_info["cprice"]
            # 이제 안전하게 수익률 연산이 가능합니다.
            current_return = ((current_price - pprice) / pprice) * 100
            #
            # ============================
            # 📈 Trailing Stop
            # ============================
            # 🛑 트레일링 스탑 감시 체계
            # log_to_file("📉 [TRAILING STOP] ")
            state.setdefault("PEAK_RETURN", {})
            if ticker not in state["PEAK_RETURN"]:
                state["PEAK_RETURN"][ticker] = current_return
                state_changed = True
                log_to_file(
                    f"[PEAK UPDATE] "
                    f"{holding_info['pname']} "
                    f"{peak_return:.2f}%"
                )

            peak_return = state["PEAK_RETURN"][ticker]
            # peak_return = state.setdefault("PEAK_RETURN", {}).get(ticker, current_return)
            # 음수 최고수익률은 0으로 보정
            if peak_return < 0:
                peak_return = 0
                state["PEAK_RETURN"][ticker] = 0
                state_changed = True
            #

            # 최고수익률 갱신
            if current_return > peak_return:
                state["PEAK_RETURN"][ticker] = current_return
                peak_return = current_return
                state_changed = True
            trail = LIVE_CONFIG["TRAILING_STOP_PERCENT"]

            # ⭐ 최고수익률이 2% 이상일 때만 트레일링 스탑 활성화
            # if peak_return >= 2.0:
            if peak_return >= LIVE_CONFIG["TRAILING_START_PERCENT"]:                
                # 최고수익률에서 일정 이상 밀리면 익절
                if peak_return > 0 and current_return <= peak_return - trail:
                    log_to_file(
                        f"📉 [TRAILING STOP] "
                        f"{holding_info['pname']} "
                        f"최고:{peak_return:.2f}% "
                        f"현재:{current_return:.2f}% "
                        f"허용={trail:.2f}%"
                    )
                    old_cash = cash
                    success = execute_market_order(ticker,"SELL",qty)
                    if success:
                        total_eval, cash, holdings = wait_for_cash(old_cash)
                        # 다음 진입을 위해 초기화
                        state["PEAK_RETURN"].pop(ticker,None)
                        state_changed=True
                        send_telegram_message(
                            f"📉 <b>트레일링 스탑 익절</b>\n"
                            f"종목 : {holding_info['pname']}\n"
                            f"최고수익률 : {peak_return:.2f}%\n"
                            f"현재수익률 : {current_return:.2f}%"
                        )
                        break
            #
            # ============================
            # 📈 Hard Stop
            # ============================
            # 🛑 하드 손절 감시 체계
            # log_to_file(f"📉 [HARD STOP] ")
            hard_stop_th = -abs(LIVE_CONFIG['HARD_STOP_PERCENT'])
            if current_return <= hard_stop_th:
                log_to_file(f"🛑 [HARD STOP 발생] {holding_info['pname']} 손절선 이탈 전량 청산")
                old_cash = cash
                success = execute_market_order(ticker, "SELL", qty)
                if success:
                    #
                    total_eval, cash, holdings = wait_for_cash(old_cash)
                    #
                    # ★ 추가
                    state["PEAK_RETURN"].pop(ticker, None)
                    # 파일 저장용 state 구조 업데이트
                    state["TODAY_LOSS_COUNT"] = state.get("TODAY_LOSS_COUNT", 0) + 1
                    TODAY_LOSS_COUNT = state["TODAY_LOSS_COUNT"]
                    
                    if TODAY_LOSS_COUNT >= MAX_ALLOWED_LOSSES:
                        state["TRADING_SHUTDOWN_TODAY"] = True
                        TRADING_SHUTDOWN_TODAY = True
                        
                    MANUAL_CLEAR_LOCK = True
                    state_changed = True
                    
                    send_telegram_message(
                        f"🛑 <b>하드 손절 및 셧다운 카운트 적용</b>\n"
                        f"종목: {holding_info['pname']}\n"
                        f"금일 손절 횟수: {TODAY_LOSS_COUNT}/{MAX_ALLOWED_LOSSES}\n"
                        f"셧다운 여부: {'🚨 당일 매매 종료' if TRADING_SHUTDOWN_TODAY else '관망 중'}"
                    )
                    break # 청산 발생 시 루프 탈출 후 즉시 저장

        if state_changed:
            save_trading_state(state)
            log_to_file(
                f"[SAVE] PEAK={state['PEAK_RETURN']}"
            )
    except Exception as e:
        log_to_file(f"❌ [실시간 감시 엔진 내부 오류]: {e}")

# ==============================================================================
# 🎯 [순위 1] 실시간 익절/손절 트레일링 스탑 감시 및 집행 코어 엔진 - 메인 함수
# ==============================================================================
def realtime_stop_loss_fast_loop():
    """💡 [신규] 한투 API 차단을 원천 봉쇄하는 3초 주기 초고속 실시간 손절 엔진"""
    log_to_file("🛡️ [실시간 초고속 익절/손절 감시 엔진] 가동 시작 (5초 주기)\n")
    while True:
        try:
            if not IS_ENGINE_RUNNING:
                time.sleep(5)
                continue

            now = datetime.now()
            current_time_str = now.strftime("%H%M")
            
            # ✅ 국장 시간에만 동작
            if now.weekday() >= 5 or not ("0900" <= current_time_str < "1530"):
                log_to_file("🌙 장외 시간 - 대기중")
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
        time.sleep(5) # ⚡ 5초마다 체크하여 실시간성 확보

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
            total_eval, cash, holdings = fetch_account_balance()
            # 예수금 증가 확인
            if cash > previous_cash:
                log_to_file(
                    f"✅ [예수금 확인] "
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
        f"⚠️ 예수금 증가 확인 실패 ({timeout}초)"
    )

    return fetch_account_balance()

# ==============================================================================
# 🧠 [핵심] calculate_buy_quantity
# ==============================================================================
def calculate_buy_quantity(cash, current_price):
    if current_price <= 0:
        return 0
    target_cash = (
        cash * LIVE_CONFIG['MAX_INVEST_RATIO']
    )
    return int(
        target_cash // current_price
    )

# def get_buy_possible_qty(ticker, ord_dvsn="01"):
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
        "CANO": CONFIG["CANO"],                  # 또는 CONFIG.get("CANO")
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
# 🧠 [핵심] run_slope_trend_analysis
# ==============================================================================
def run_slope_trend_analysis(df_lev, df_inv , df_kor):
    global spreadsheet, TRADING_SHUTDOWN_TODAY, MANUAL_CLEAR_LOCK
    # global LAST_TRIGGERED_SIGNAL
    # 👇 함수 맨 위에 전역 변수 LAST_ORDER_SIGNAL을 호출해 줍니다.
    global CURRENT_LEV_SLOPE, CURRENT_HYNIX_SLOPE
    global LAST_ORDER_SIGNAL, LAST_DECISION_SIGNAL
    
    # 🚨 [안전 장치 추가] 수량 변수들을 함수 최상단에서 미리 0으로 선언 및 초기화
    qty_to_buy = 0
    qty_to_sell = 0
    
    total_eval, cash, holdings = fetch_account_balance()
    lev_holding = holdings.get(KOR_LEV)
    inv_holding = holdings.get(KOR_INV)

    # # 뇌동매매를 막기 위한 변수 추가 : 신호 변경을 막기 위한 전역 변수
    # last_signal_time = datetime.now() - timedelta(minutes=10) # 마지막 신호 변경 시간
    # lock_duration = 2 # 2회(분) 동안은 신호 변경 금지

    log_to_file(
        f"[SLOPE] cash={cash:,} "
        f"LEV={lev_holding['qty'] if lev_holding else 0} "
        f"INV={inv_holding['qty'] if inv_holding else 0}"
    )
    
    try:
        # [수정] 데이터가 불완전하면 아예 연산을 취소하고 안전하게 탈출
        if df_lev.empty or df_kor.empty:
            log_to_file("⚠️ [추세 분석 스킵] 가져온 주가 데이터프레임이 비어있습니다.")
            return
        
        if df_lev is None or df_lev.empty: return

        # 1. 🛑 [가드 1순위] 일일 누적 손실 셧다운 체크
        if TRADING_SHUTDOWN_TODAY:
            LIVE_CONFIG.update({
                "TREND_DIRECTION": "NEUTRAL", 
                "MARKET_STATE": "SHUTDOWN", 
                "SUMMARY": "🚨 3회 누적 손실 제한으로 금일 매매 종료 (진입 불가)"
            })
            send_telegram_message ("🚨 3회 누적 손실 제한으로 금일 매매 종료 (진입 불가)")
            return

        # 2. 🔒 [가드 2순위] 수동/자동 청산 후 당일 자동 재진입 금지 가드
        if MANUAL_CLEAR_LOCK:
            LIVE_CONFIG.update({
                "TREND_DIRECTION": "NEUTRAL",
                "MARKET_STATE": "RANGE",
                "SUMMARY": "🔒 수동/자동 청산 후 당일 매수 잠금 상태 (텔레그램 /auto 입력 시 풀림)"
            })
            # ⏱️ 현재 시간이 장중(09:00 ~ 15:30)인지 판단하는 로직이 있다면 결합
            now = datetime.now()
            is_market_time = (now.hour == 9 and now.minute >= 0) or (9 < now.hour < 15) or (now.hour == 15 and now.minute <= 30)

            if MANUAL_CLEAR_LOCK:
                # 오직 장중에만 텔레그램 경고를 보내고, 장이 끝났으면 로그만 남기거나 조용히 리턴합니다.
                if is_market_time:
                    send_telegram_message("🔒 수동/자동 청산 후 당일 매수 잠금 상태 (텔레그램 /auto 입력 시 풀림)")
                else:
                    log_to_file("🔒 [장마감 이후] 당일 매수 잠금 상태 유지 중 (알림 패스)")
                    MANUAL_CLEAR_LOCK = False
                return

        #3. ⏱️ [가드 3순위] 오전 09:00 ~ 09:03 시초가 변동성 보호 가드
        current_time_str = datetime.now().strftime("%H%M")
        if "0900" <= current_time_str < "0903":
            LIVE_CONFIG.update({
                "TREND_DIRECTION": "NEUTRAL", 
                "MARKET_STATE": "EARLY_MARKET_GUARD",
                "SUMMARY": "⏱️ 장 초반 5분간 매매 동결 가드 작동 중"
            })
            send_telegram_message ("⏱️ 장 초반 5분간 매매 동결 가드 작동 중")
            return

        state = load_trading_state()
        if "ENTRY_COUNT" not in state: state["ENTRY_COUNT"] = {}
        if state.get("TRADING_SHUTDOWN_TODAY", False):
            TRADING_SHUTDOWN_TODAY = True
            LIVE_CONFIG.update({
                "TREND_DIRECTION": "NEUTRAL", 
                "MARKET_STATE": "SHUTDOWN", 
                "SUMMARY": f"🚨 금일 누적 손실 제한({state.get('TODAY_LOSS_COUNT')}/{MAX_ALLOWED_LOSSES}회)으로 매매가 영구 셧다운되었습니다."
            })
            send_telegram_message ( f"🚨 금일 누적 손실 제한({state.get('TODAY_LOSS_COUNT')}/{MAX_ALLOWED_LOSSES}회)으로 매매가 영구 셧다운되었습니다.")
            return

        # 📊 [오류 완벽 봉쇄] 실시간 데이터프레임에서 레버리지 현재가 추출
        # current_price_lev = float(df_lev['stck_prpr'].iloc[-1])
        # 💡 df_inv가 없는 환경이므로, 계좌 잔고(holdings)나 기존 전역 변수 구조를 이용해 
        # 인버스의 현재가를 안전하게 추출합니다. 만약 조회가 안 되면 레버리지 가격을 이용해 역산(추정)합니다.
     
        total_eval, cash, holdings = fetch_account_balance()
        lev_holding = holdings.get(KOR_LEV)
        inv_holding = holdings.get(KOR_INV)

        current_price_inv = float(
            df_inv['stck_prpr'].iloc[-1]
        )
         
        #############################################################################################################
        # 📐 OLS 기울기 진단 알고리즘
        #############################################################################################################

        slope_lev = calculate_slope(df_lev, column='stck_prpr', window=5)
        slope_hynix = calculate_slope(df_kor, column='stck_prpr', window=5) if df_kor is not None else 0.0
        
        th_buy = LIVE_CONFIG['BUY_SLOPE_THRESHOLD']
        th_sell = LIVE_CONFIG['SELL_SLOPE_THRESHOLD']

        is_bullish = False
        is_bearish = False
        summary_txt = "정량적 수식 매매 엔진 감시 중"

        #############################################################################################################
        # 📐 OLS 기울기 진단 알고리즘 (긴호흡 13분 방식 - 테스트 중. 연동 미흡)
        #############################################################################################################
        # 그림으로 제미나이에게 던지고 리턴된 내용임.. 13, 0.0015, 0.006
        # -----------------------------------------------------------------------------------------------------------
        # 🌟 [실전 차트 피드백 반영] V자 반등 & 역V자 피크아웃 초정밀 감지 엔진
        # -----------------------------------------------------------------------------------------------------------
        # -----------------------------------------------------------------------------------------------------------
        # 🌟 [실전 다중 척도 엔진] 크기가 다른 3개의 투명 자(10분, 15분, 25분)를 동시에 대보는 알고리즘
        # -----------------------------------------------------------------------------------------------------------
        # -----------------------------------------------------------------------------------------------------------
        # 🌟 [초정밀 7단계 척도 엔진] 5분부터 120분까지의 투명 자를 동시에 오버레이
        # -----------------------------------------------------------------------------------------------------------
        v_signal = "일반"
        inverted_v_signal = "일반"
        
        # 가장 긴 자(120분 자)를 대보기 위해 최소 121개 이상의 데이터가 축적되었을 때 작동
        if len(df_lev) >= 121:
            prices_lev = df_lev['stck_prpr'].values
            p_now = prices_lev[-1]  
            
            # 🎯 60분, 120분 장기 자를 뒤에 추가하여 7단계로 업그레이드!
            ruler_windows = [5, 10, 15, 25, 40, 60, 120]
            
            for w in ruler_windows:
                p_prev = prices_lev[-(w + 1)]  
                
                # 제자리 복귀 격차 기준 (장기 호흡은 변동 폭이 크므로 0.2%까지 마진을 살짝 넓혀줍니다)
                allowed_gap = 0.0020 if w >= 60 else 0.0015
                is_price_recovered = abs(p_now - p_prev) / p_prev <= allowed_gap
                
                if is_price_recovered:
                    interval_prices = prices_lev[-(w + 1):]
                    min_in_interval = np.min(interval_prices)
                    max_in_interval = np.max(interval_prices)
                    
                    # 자의 크기(시간축)에 맞는 다이내믹 세로 척도 매칭
                    if w == 5: target_ratio = 0.004
                    elif w == 10: target_ratio = 0.005
                    elif w == 15: target_ratio = 0.007
                    elif w == 25: target_ratio = 0.010
                    elif w == 40: target_ratio = 0.012
                    elif w == 60: target_ratio = 0.010   # 60분 자: 1.0%
                    else: target_ratio = 0.012           # 120분 자: 1.2% (새로 올려주신 차트 완벽 저격)
                    
                    # 📈 V자 반등 검증
                    has_dipped = (p_prev - min_in_interval) / p_prev >= target_ratio
                    is_rising_now = prices_lev[-1] > prices_lev[-3]
                    
                    if has_dipped and is_rising_now:
                        v_signal = f"V자 반등 성공 ({w}분 자 적중)"
                        log_to_file(f"🔥 [장기 V자 포착] {w}분짜리 거대 자에 매칭 성공! (낙폭: {((p_prev-min_in_interval)/p_prev)*100:.2f}%)")
                        log_to_sheet(f"🔥 [장기 V자 포착] {w}분짜리 거대 자에 매칭 성공! (낙폭: {((p_prev-min_in_interval)/p_prev)*100:.2f}%)")
                        send_telegram_message(f"🔥 <b>[대형 V자 반등 감지]</b> KODEX 레버리지가 {w}분 거대 호흡으로 바닥 확인 후 추세 반전! 진입.")
                        break
                    
                    # 📉 역V자 하락 검증
                    has_peaked = (max_in_interval - p_prev) / p_prev >= target_ratio
                    is_falling_now = prices_lev[-1] < prices_lev[-3]
                    
                    if has_peaked and is_falling_now:
                        inverted_v_signal = f"역V자 하락 확정 ({w}분 자 적중)"
                        log_to_file(f"⚠️ [장기 역V자 포착] {w}분짜리 거대 자에 매칭 성공! (상승폭: {((max_in_interval-p_prev)/p_prev)*100:.2f}%)")
                        log_to_sheet(f"⚠️ [장기 역V자 포착] {w}분짜리 거대 자에 매칭 성공! (상승폭: {((max_in_interval-p_prev)/p_prev)*100:.2f}%)")
                        send_telegram_message(f"⚠️ <b>[대형 역V자 감지]</b> KODEX 레버리지가 {w}분 호흡으로 고점 찍고 피크아웃! 전량 청산 및 인버스 스위칭.")
                        break
                                            
                # 장중 모니터링을 위한 패턴 매칭 로그
                if v_signal != "일반" or inverted_v_signal != "일반":
                    log_to_file(f"🔍 [5대 척도 모니터링 결과] V자: {v_signal} | 역V자: {inverted_v_signal}")
                    log_to_sheet(f"🔍 [5대 척도 모니터링 결과] V자: {v_signal} | 역V자: {inverted_v_signal}")
                                    
            # ===========================================================================================================
            # 3. 🚨 [최우선 위험 통제 및 인버스 스위칭] 역V자 하락 확정 시 레버리지 청산 후 인버스 즉시 매수
            # ===========================================================================================================
            if "역V자 하락 확정" in inverted_v_signal:
                log_to_file("🚨 [역V자 포지션 스위칭 트리거 발동] 시장 피크아웃 감지 ➡️ 하락장 베팅 전환")
                
                # [STEP 1] 보유 중인 레버리지가 있다면 즉시 전량 매도 청산
                if KOR_LEV in holdings and holdings[KOR_LEV]['qty'] > 0:
                    qty_to_sell = holdings[KOR_LEV]['qty']
                    log_to_file(f"🔄 [스위칭-1] 기존 레버리지 보유 물량 {qty_to_sell}주 즉시 전량 청산")
                    execute_market_order(KOR_LEV, 'SELL', qty_to_sell)
                    total_eval, cash, holdings = wait_for_cash(cash) # 예수금 동기화 대기
                    
                # [STEP 2] 방어 플래그 및 타임가드가 없을 때만 인버스 즉시 매수 실행
                if not TRADING_SHUTDOWN_TODAY and not MANUAL_CLEAR_LOCK:
                    if datetime.now() - LAST_POSITION_SWITCH_TIME >= timedelta(minutes=10):
                        current_price_inv = df_inv['stck_prpr'].iloc[-1]
                        qty_to_buy_inv = calculate_buy_quantity(cash, current_price_inv)
                        
                        if qty_to_buy_inv > 0:
                            log_to_file(f"🛒 [스위칭-2] 인버스(하락 베팅) {qty_to_buy_inv}주 즉시 추격 매수 집행")
                            success = execute_market_order(KOR_INV, 'BUY', qty_to_buy_inv)
                            if success:
                                LAST_POSITION_SWITCH_TIME = datetime.now()
                                LAST_DECISION_SIGNAL = "BEARISH" # 곰마켓(하락) 신호로 기록
                                return # 스위칭 주문을 완료했으므로 함수 종료
                
        # # 당일 재진입 제한 등 방어 플래그 확인 (독립 수행용)
        # if TRADING_SHUTDOWN_TODAY or MANUAL_CLEAR_LOCK:
        #     return

        # # 스위칭 타임가드 확인 (10분 보호 가드)
        # if datetime.now() - LAST_POSITION_SWITCH_TIME < timedelta(minutes=10):
        #     return
        
        signal = "NEUTRAL"
        
        if slope_lev >= th_buy and slope_hynix > 0:
            signal = "BULLISH"
        elif slope_lev <= th_sell:
            signal = "BEARISH"
        else:
            signal = "NEUTRAL"

        # ===========================================================================================================
        # 🛒 4-1. [레버리지 매수 진입 통제 영역] - OLS 우상향 또는 V자 반등 성공 시
        # ===========================================================================================================
        # 🚨 [방어막 추가] 이미 레버리지(KOR_LEV)를 보유 중(holding)이라면 매수 판단을 원천 패스합니다.
        # is_already_holding_lev = (KOR_LEV in holdings and holdings[KOR_LEV]['qty'] > 0)        
        # #
        # is_buy_signal_lev = (slope_lev >= LIVE_CONFIG['BUY_SLOPE_THRESHOLD']) or (("V자 반등 성공" in v_signal) or (signal == "BULLISH"))
        # ⭕ 수정 해야 하는 상태 (앞에 결합해주기)
        is_already_holding_lev = (KOR_LEV in holdings and holdings[KOR_LEV]['qty'] > 0)        
        is_buy_signal_lev = (not is_already_holding_lev) and (
            (slope_lev >= LIVE_CONFIG['BUY_SLOPE_THRESHOLD']) or ("V자 반등 성공" in v_signal) or (signal == "BULLISH")
        )
        if is_buy_signal_lev:
            # 인버스를 가지고 있다면 먼저 청산
            if KOR_INV in holdings and holdings[KOR_INV]['qty'] > 0:
                log_to_file("🔄 [포지션 스위칭] 레버리지 매수 진입을 위해 기존 인버스 포지션 전량 청산")
                execute_market_order(KOR_INV, 'SELL', holdings[KOR_INV]['qty'])
                total_eval, cash, holdings = wait_for_cash(cash)
                
            # 레버리지 매수 수량 계산 및 주문 실행
            current_price = df_lev['stck_prpr'].iloc[-1]
            qty_to_buy = calculate_buy_quantity(cash, current_price)
            
            if qty_to_buy > 0:
                log_to_file(f"🛒 [레버리지 매수 집행] 신호 일치 진입 수량: {qty_to_buy}주")
                success = execute_market_order(KOR_LEV, 'BUY', qty_to_buy)
                if success:
                    LAST_POSITION_SWITCH_TIME = datetime.now()
                    LAST_DECISION_SIGNAL = "BULLISH"
        # ===========================================================================================================
        # 🛒 4-2. [인버스 매수 진입 통제 영역] - 단일 엔진 BEARISH 또는 패턴 엔진 역V자 확정 시
        # ===========================================================================================================
        # 🚨 [방어막 추가] 이미 인버스(KOR_INV)를 보유 중(holding)이라면 매수 판단을 원천 패스합니다.
        is_already_holding_inv = (KOR_INV in holdings and holdings[KOR_INV]['qty'] > 0)
        
        # 인버스 매수 시그널 조건 결합 (역V자 패턴 적중 OR 단일 엔진 BEARISH)
        is_buy_signal_inv = (not is_already_holding_inv) and (("역V자 하락 확정" in inverted_v_signal) or (signal == "BEARISH"))
        
        if is_buy_signal_inv:
            # 레버리지를 가지고 있다면 먼저 청산
            if KOR_LEV in holdings and holdings[KOR_LEV]['qty'] > 0:
                log_to_file("🔄 [포지션 스위칭] 인버스 매수 진입을 위해 기존 레버리지 포지션 전량 청산")
                execute_market_order(KOR_LEV, 'SELL', holdings[KOR_LEV]['qty'])
                total_eval, cash, holdings = wait_for_cash(cash)
                
            # 인버스 매수 수량 계산 및 주문 실행
            current_price_inv = df_inv['stck_prpr'].iloc[-1]
            qty_to_buy_inv = calculate_buy_quantity(cash, current_price_inv)
            
            if qty_to_buy_inv > 0:
                log_to_file(f"🛒 [인버스 매수 집행] 신호 일치 진입 수량: {qty_to_buy_inv}주")
                success = execute_market_order(KOR_INV, 'BUY', qty_to_buy_inv)
                if success:
                    LAST_POSITION_SWITCH_TIME = datetime.now()
                    LAST_DECISION_SIGNAL = "BEARISH"
        # -----------------------------------------------------------------------------------------------------------
        # -----------------------------------------------------------------------------------------------------------
        # -----------------------------------------------------------------------------------------------------------

        ####################################################################
        # 📐 단일 매매 시그널 엔진
        ####################################################################

        # 

        if slope_lev >= th_buy and slope_hynix > 0:
            signal = "BULLISH"
            LIVE_CONFIG.update({
                "MARKET_STATE": "STRONG_TREND_UP",
                "TREND_DIRECTION": "BULLISH",
                "SUMMARY":
                    f"🟢 상방 추세 "
                    f"KODEX:{slope_lev:.4f}% "
                    f"하이닉스:{slope_hynix:.4f}%"
            })
            if LAST_DECISION_SIGNAL != "BULLISH":
                LIVE_CONFIG["DECISION"] = "레버리지 매수 준비"
                LAST_DECISION_SIGNAL = "BULLISH"

        elif slope_lev <= th_sell:
            signal = "BEARISH"

            LIVE_CONFIG.update({
                "MARKET_STATE": "STRONG_TREND_DOWN",
                "TREND_DIRECTION": "BEARISH",
                "SUMMARY":
                    f"🔴 하방 추세 "
                    f"KODEX:{slope_lev:.4f}%"
            })

            if LAST_DECISION_SIGNAL != "BEARISH":
                LIVE_CONFIG["DECISION"] = "인버스 매수 준비"
                LAST_DECISION_SIGNAL = "BEARISH"
        else:
            signal = "NEUTRAL"

            LIVE_CONFIG.update({
                "MARKET_STATE":"RANGE",
                "TREND_DIRECTION":"NEUTRAL",
                "SUMMARY":
                    f"🟡 박스권 "
                    f"KODEX:{slope_lev:.4f}% "
                    f"하이닉스:{slope_hynix:.4f}%"
            })

            LAST_DECISION_SIGNAL = "NEUTRAL"
        
        #############################################################################################################
        # 텔레그램 돌파 시점 알림 핸들러
        #############################################################################################################
        if LAST_ORDER_SIGNAL != signal:
            if signal == "BULLISH":
                send_telegram_message(
                    f"🚀 상방 추세 매수 신호\n"
                    f"KODEX:{slope_lev:.4f}%\n"
                    f"하이닉스:{slope_hynix:.4f}%"
                )
            elif signal == "BEARISH":
                send_telegram_message(
                    f"📉 하방 추세 매수 신호\n"
                    f"KODEX:{slope_lev:.4f}%"
                )
            LAST_ORDER_SIGNAL = signal
            
        #############################################################################################################
        # 💰 계좌 초기 조회
        total_eval, cash, holdings = fetch_account_balance()
        if total_eval <= 0:
            log_to_file("총평가금액 조회 실패")
            return
        #############################################################################################################
        # 🛒 주문 집행 프로세스 (상방)

        if signal == "BULLISH":
            # 0. 뇌동매매 방지
            # if LAST_ORDER_SIGNAL == "BULLISH":
            #     log_to_file("⚠️ 동일 Bullish 신호 - 재매수 차단")
            #     return
            #
            # 실시간 엔진 상태 (STRONG_TREND_UP / STRONG_TREND_DOWN / RANGE)
            # 실시간 수식 신호 (BULLISH / BEARISH / NEUTRAL)
            LIVE_CONFIG.update({
                "MARKET_STATE": "STRONG_TREND_UP",
                "TREND_DIRECTION": "BULLISH", 
            })
            current_entry_cnt = state["ENTRY_COUNT"].get(KOR_LEV, 0)
            
            # 1. 인버스 전량 매도 청산
            # if KOR_INV in holdings:
            if KOR_INV in holdings and holdings[KOR_INV]['qty'] > 0:
                old_cash = cash
                success_sell = execute_market_order(KOR_INV, 'SELL', holdings[KOR_INV]['qty'])
                if success_sell:
                    time.sleep(2)
                    total_eval, cash, holdings = fetch_account_balance()
                    log_to_file(
                        f"🔄 매도 후 잔고 갱신 cash={cash:,}"
                    )
                    #
                    # if total_eval <= 0: total_eval = cash
                    if total_eval <= 0:
                        log_to_file("총평가금액 조회 실패")
                        # return
                        # 실패 해도 그냥 사야한다.잘못되면 한투에서 막겠지..

            # 2. 레버리지 매수 (예수금 사용 비율 : 1.0 = 전액, 0.5 = 절반)
            # allowed_entry_cash = total_eval * LIVE_CONFIG['MAX_INVEST_RATIO']
            allowed_entry_cash = cash * LIVE_CONFIG['MAX_INVEST_RATIO']
            target_buy_cash = min(cash, allowed_entry_cash)
            #
            log_to_file(
                f"📌 LEV 진입체크 "
                f"현재진입={current_entry_cnt} "
                f"최대진입={LIVE_CONFIG['MAX_ENTRY_COUNT']}"
            )

            # MAX_ENTRY_COUNT 이게 정말 중요.. ㅠㅠ
            if current_entry_cnt < LIVE_CONFIG['MAX_ENTRY_COUNT']:
                current_price_lev = float(str(df_lev['stck_prpr'].iloc[-1]).replace(",",""))
                # 주문 가능 수량만 오더
                qty_to_buy = get_buy_possible_qty(
                    KOR_LEV,
                    current_price_lev
                )

                log_to_file(
                    f"📌 매수가능수량 확인 "
                    f"종목={KOR_LEV} "
                    f"가격={current_price_lev} "
                    f"수량={qty_to_buy}"
                )

                if qty_to_buy > 0:
                    # 실제 매수 오더 내는 곳
                    old_cash = cash
                    success = execute_market_order(KOR_LEV, 'BUY', qty=qty_to_buy)
                    if success:
                        #
                        total_eval, cash, holdings = wait_for_cash(old_cash)
                        #
                        LIVE_CONFIG.update({"DECISION": "인버스 매도/레버리지 매수"})
                        #
                        state["ENTRY_COUNT"][KOR_LEV] = current_entry_cnt + 1
                        save_trading_state(state)
                        send_telegram_message(f"🛒 <b>정량 수식 분할 매수 집행 ({state['ENTRY_COUNT'][KOR_LEV]}/{LIVE_CONFIG['MAX_ENTRY_COUNT']}회)</b>\n종목명: KODEX 레버리지\n수량: {qty_to_buy}주")
                        _, _, holdings = fetch_account_balance()
                        # tailing_stop 초기화
                        state.setdefault("PEAK_RETURN", {})[KOR_LEV] = 0
                        save_trading_state(state)
                        LAST_ORDER_SIGNAL = "BULLISH"
            
        # ######################################################################################################################################
        # 🛒 주문 집행 프로세스 (하방)
        # elif is_bearish:
        # elif LAST_TRIGGERED_SIGNAL == "BEARISH":
        elif signal == "BEARISH":
            # 0. 뇌동매매 방지
            # if LAST_ORDER_SIGNAL == "BEARISH":
            #     log_to_file("⚠️ 동일 Bearish 신호 - 재매도 차단")
            #     return
            #
            # 실시간 엔진 상태 (STRONG_TREND_UP / STRONG_TREND_DOWN / RANGE)
            # 실시간 수식 신호 (BULLISH / BEARISH / NEUTRAL)
            LIVE_CONFIG.update({
                "MARKET_STATE": "STRONG_TREND_DOWN",
            #     "CONFIDENCE_SCORE": 1.0, 
                "TREND_DIRECTION": "BEARISH", 
            })
            current_entry_cnt = state["ENTRY_COUNT"].get(KOR_INV, 0)

            # 1. 레버리지 전량 매도 청산
            if KOR_LEV in holdings:
                old_cash = cash
                success_sell = execute_market_order(KOR_LEV, 'SELL', holdings[KOR_LEV]['qty'])
                if success_sell:
                    time.sleep(2)  # ⏳ 한투 트래픽 거부 방지 및 예수금 정산 대기
                    # 
                    total_eval, cash, holdings = fetch_account_balance()
                    log_to_file(
                        f"🔄 매도 후 잔고 갱신 cash={cash:,}"
                    )
                    #                    
                    if total_eval <= 0:
                        log_to_file("총평가금액 조회 실패")
                        # return
                        # 위와 똑같은 이유..
                    
            # 🔥 [핵심]: 최신화된 잔고(holdings)나 한투 실시간 체결가 등을 통해 인버스 현재가 바인딩
            # 만약 한투에서 가져온 잔고 정보에 인버스 현재가(cprice)가 있다면 그걸 쓰고, 없으면 안전한 추정치 사용
                
            # 3. 인버스 매수 (예수금 전액 사용)
            # 인버스 현재가 조회

            current_price_inv = float(
                df_inv['stck_prpr'].iloc[-1]
            )

            if current_price_inv <= 0:
                log_to_file("❌ 인버스 현재가 조회 실패 - 매수 취소")
                return

            # 레버리지와 동일한 매수금 계산
            # 2. 인버스 매수 (예수금 사용 비율 : 1.0 = 전액, 0.5 = 절반)
            allowed_entry_cash = cash * LIVE_CONFIG['MAX_INVEST_RATIO']
            target_buy_cash = min(cash, allowed_entry_cash)
            #
            if current_entry_cnt < LIVE_CONFIG['MAX_ENTRY_COUNT']:
                # 얼마나 살 수 있는지 확인
                qty_to_buy = get_buy_possible_qty(KOR_INV,current_price_inv)

                if qty_to_buy > 0:
                    # 실제 매수 오더 내는 곳.
                    old_cash = cash

                    success = execute_market_order(KOR_INV, 'BUY', qty=qty_to_buy)
                    if success:
                        #
                        total_eval, cash, holdings = wait_for_cash(old_cash)
                        #
                        LIVE_CONFIG.update({"DECISION": "레버리지 매도/인버스 매수"})
                        #
                        state["ENTRY_COUNT"][KOR_INV] = current_entry_cnt + 1
                        save_trading_state(state)
                        send_telegram_message(f"🛒 <b>정량 수식 분할 매수 집행 ({state['ENTRY_COUNT'][KOR_INV]}/{LIVE_CONFIG['MAX_ENTRY_COUNT']}회)</b>\n종목명: KODEX 인버스\n수량: {qty_to_buy}주")
                        _, _, holdings = fetch_account_balance()
                        # tailing_stop 초기화
                        state.setdefault("PEAK_RETURN", {})[KOR_INV] = 0
                        save_trading_state(state)
                        LAST_ORDER_SIGNAL = "BEARLISH"

        # ######################################################################################################################################
        else:
            LIVE_CONFIG.update({
                "TREND_DIRECTION": "NEUTRAL", 
                # "CONFIDENCE_SCORE": 0.0, 
                "MARKET_STATE": "RANGE",
                # "DECISION": "----------"
                })
            summary_txt = f"⚖️ 박스권 횡보 중"
            # ⭐ 신호 리셋
            LAST_ORDER_SIGNAL = "NEUTRAL"
        #

        # 구글 스프레드시트 업데이트 부분을 아래처럼 교체하세요
        if spreadsheet is not None:
            try:
                trading_sheet = spreadsheet.worksheet("TRADING")
                KST = timezone(timedelta(hours=9))
                now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")
                
                row_data = [
                    now_str, 
                    LIVE_CONFIG["AI_MARKET_STATE"],
                    LIVE_CONFIG["AI_TREND_DIRECTION"],
                    LIVE_CONFIG["CONFIDENCE_SCORE"], 

                    LIVE_CONFIG["AI_TRAILING_START_PERCENT"], 
                    LIVE_CONFIG["AI_TRAILING_STOP_PERCENT"], 
                    LIVE_CONFIG["AI_HARD_STOP_PERCENT"],
                    LIVE_CONFIG["AI_BUY_SLOPE_THRESHOLD"], 
                    LIVE_CONFIG["AI_SELL_SLOPE_THRESHOLD"],
    
                    LIVE_CONFIG["MARKET_STATE"],    
                    LIVE_CONFIG["TREND_DIRECTION"],          

                    LIVE_CONFIG["TRAILING_START_PERCENT"],  
                    LIVE_CONFIG["TRAILING_STOP_PERCENT"], 
                    LIVE_CONFIG["HARD_STOP_PERCENT"], 
                    
                    LIVE_CONFIG["BUY_SLOPE_THRESHOLD"],      
                    LIVE_CONFIG["SELL_SLOPE_THRESHOLD"],     
                 
                    LIVE_CONFIG["DECISION"],                 
                    LIVE_CONFIG["SUMMARY"],                  
                    "",
                ]
                trading_sheet.insert_row(row_data, 2)
            except Exception as e:
                log_to_file(f"❌ [TRADING 시트 업데이트 실패]: {e}")
            
        LIVE_CONFIG["KODEX_SLOPE"] = slope_lev
        LIVE_CONFIG["HYNIX_SLOPE"] = slope_hynix
        
    except Exception as e: log_to_file(f"❌ [추세 분석 엔진 내부 오류]: {e}")

# ==============================================================================
# google sheet - 실제 장표에 쓰는 부분. (TRADING - 계속 모니터링 하는 부분)
# ==============================================================================
def sync_config_to_trading_sheet():
    """CONFIG 시트 변경사항을 TRADING 시트 상단(헤더 영역이나 최신 행)에 반영"""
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
            LIVE_CONFIG.get("CONFIDENCE_SCORE", 0.0),
            LIVE_CONFIG.get("AI_TRAILING_START_PERCENT", 2.0), 
            LIVE_CONFIG.get("AI_TRAILING_STOP_PERCENT", 1.5), 
            LIVE_CONFIG.get("AI_HARD_STOP_PERCENT", 2.0),        
            LIVE_CONFIG.get("AI_BUY_SLOPE_THRESHOLD", 1.5), 
            LIVE_CONFIG.get("AI_SELL_SLOPE_THRESHOLD", 2.0),        
                            
            LIVE_CONFIG.get("MARKET_STATE", "RANGE"),
            LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL"),
            LIVE_CONFIG.get("TRAILING_START_PERCENT", 0.8),
            LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.3),
            LIVE_CONFIG.get("HARD_STOP_PERCENT", 0),
            LIVE_CONFIG.get("BUY_SLOPE_THRESHOLD", 0.12),
            LIVE_CONFIG.get("SELL_SLOPE_THRESHOLD", -0.12),
        
            LIVE_CONFIG.get("DECISION","CONFIG 동기화 완료"),
            LIVE_CONFIG.get("SUMMARY", "CONFIG 동기화 완료"),  # J
            "",
        ]
        
        # TRADING 시트의 1행(헤더 바로 아래)에 CONFIG 상태 기록
        trading_sheet.insert_row(config_row, 2)
        log_to_file("✅ [CONFIG → TRADING] 설정값 동기화 완료")
        
    except Exception as e:
        log_to_file(f"⚠️ [CONFIG → TRADING 동기화 실패]: {e}")
# ==============================================================================
# 🔍 독립 'CONFIG' 탭 설정 매개변수 로더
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
        # CONFIG 탭
        worksheet = spreadsheet.worksheet("CONFIG")
        all_values = worksheet.get_all_values()
        sheet_dict = {
            str(row[0]).strip(): str(row[1]).strip()
            for row in all_values
            if row and len(row) >= 2
        }

        if sheet_dict:
            LIVE_CONFIG['BUY_SLOPE_THRESHOLD'] = float(
                sheet_dict.get("BUY_SLOPE_THRESHOLD", 0.12)
            )
            LIVE_CONFIG['SELL_SLOPE_THRESHOLD'] = float(
                sheet_dict.get("SELL_SLOPE_THRESHOLD", -0.12)
            )
            LIVE_CONFIG['TRAILING_START_PERCENT'] = float(
                sheet_dict.get("TRAILING_START_PERCENT", 2.0)
            )
            LIVE_CONFIG['TRAILING_STOP_PERCENT'] = float(
                sheet_dict.get("TRAILING_STOP_PERCENT", 1.5)
            )
            LIVE_CONFIG['HARD_STOP_PERCENT'] = float(
                sheet_dict.get("HARD_STOP_PERCENT", 2.0)
            )
            LIVE_CONFIG['MAX_INVEST_RATIO'] = float(
                sheet_dict.get("MAX_INVEST_RATIO", 1)
            )
            LIVE_CONFIG['MAX_ENTRY_COUNT'] = int(
                float(sheet_dict.get("MAX_ENTRY_COUNT", 3))
            )
            log_to_file("✅ [CONFIG 탭] 고정 설정값 로드 및 동기화 완료")
            sync_config_to_trading_sheet()

    except Exception as e:
        log_to_file(f"❌ [CONFIG 탭 로드 실패]: {e}")

# ==============================================================================
# 데이터 보조 함수군
# ==============================================================================
# def fetch_minutes_only_from_kor(ticker):
#     tok = get_access_token()
#     if not tok: return pd.DataFrame()
#     url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice"
#     headers = {"content-type": "application/json", "authorization": f"Bearer {tok}",
#                "appKey": CONFIG["APP_KEY"], "appSecret": CONFIG["APP_SECRET"], "tr_id": "FHKST03010230", "custtype": "P"}
#     try:
#         params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker,
#                   "FID_INPUT_DATE_1": datetime.now().strftime("%Y%m%d"), "FID_INPUT_HOUR_1": "153000",
#                   "FID_PW_DATA_INCU_YN": "Y", "FID_FAKE_TICK_INCU_YN": "N"}
#         res = requests.get(url, headers=headers, params=params, timeout=10).json()
#         if res.get("rt_cd") == "0" and res.get("output2"):
#             df = pd.DataFrame(res["output2"])
#             for col in ["stck_prpr", "cntg_vol"]: df[col] = pd.to_numeric(df[col])
#             return df.iloc[::-1].reset_index(drop=True)
#     except: pass
#     return pd.DataFrame()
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

        # # 마지막 데이터 확인
        # log_to_file(
        #     f"[{ticker}] 마지막 분봉\n"
        #     f"{df.tail(3).to_string()}"
        # )

        return df

    except Exception as e:
        log_to_file(f"[분봉조회 예외] {ticker} : {e}")
        log_to_file(traceback.format_exc())
        return pd.DataFrame()
    
# def sync_df_to_google_sheet(df):
#     """수집 완료 데이터프레임을 원격 구글 스프레드시트 워크시트('TRADE_SHEET') 셀 공간에 초기화 클리어 후 전체 업로드 대입 기입"""
#     global spreadsheet
#     if spreadsheet is None or df is None or df.empty: return
#     try:
#         tsheet = spreadsheet.worksheet("TRADE_SHEET")
#         tsheet.clear()
#         tsheet.update([df.columns.tolist()] + df.fillna("").values.tolist(), "A1")
#     except: pass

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
        # ws.clear()
        ws.update(
            [df.columns.tolist()] + df.fillna("").values.tolist(),
            "A1"
        )
        log_to_file("✅ TRADE_SHEET 업데이트 완료")

    except Exception as e:
        log_to_file(f"❌ Google 오류 : {e}")
        log_to_file(traceback.format_exc())

# ==============================================================================
# 제미나이 지원 함수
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

# def fetch_and_prepare_sheet_data_usa():
#     if spreadsheet is None: load_config_from_google_sheet()
#     sheet_data = spreadsheet.worksheet("SNAPSHOT").get_all_values() 
#     if len(sheet_data) <= 1: return None
#     df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
#     df.columns = df.columns.str.strip()
#     if '현재가' not in df.columns: return None
#     try:
#         # 콤마(,)가 포함되어 있을 수 있으므로 제거 후 숫자로 변환
#         df['현재가'] = df['현재가'].str.replace(',', '')
#         df['현재가'] = pd.to_numeric(df['현재가'], errors='coerce')
        
#         # 제미나이가 복잡한 데이터를 다 읽으면 토큰을 낭비하므로 
#         # 주요 컬럼(종목명, 티커, 현재가, 전일종가)만 필터링해서 리턴
#         available_cols = [col for col in ['종목명', '티커', '현재가', '전일종가'] if col in df.columns]
#         return df[available_cols]
#     except: return None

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
            log_to_file("⚠️ [fetch_and_prepare_sheet_data_usa] 비교 분석을 위한 충분한 SNAPSHOT 데이터 행이 부족합니다.")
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
    
def fetch_and_prepare_sheet_data_news():
    if spreadsheet is None: load_config_from_google_sheet()
    try:
        sheet_data = spreadsheet.worksheet("NEWS").get_all_values() 
        if len(sheet_data) <= 1: return None
        df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
        df.columns = df.columns.str.strip()
        if '뉴스' not in df.columns: return None
        df = df.head(30)
        
        # 🌟 [보완] 주식용 숫자 변환 연산(콤마 제거 및 to_numeric)을 걷어내고 
        # 뉴스 텍스트가 잘리지 않도록 문자열(String) 타입으로 깔끔하게 정리합니다.
        df['뉴스'] = df['뉴스'].astype(str).str.strip()
        
        # '날짜'나 '제목' 등 시트에 존재하는 유용한 텍스트 컬럼이 있다면 함께 가져옵니다.
        available_cols = [col for col in ['날짜', '제목', '뉴스', 'content'] if col in df.columns]
        return df[available_cols]
    except Exception as e:
        log_to_file(f"❌ [fetch_and_prepare_sheet_data_news 오류]: {e}")
        return None


# ==============================================================================
# 📥 상태 및 유틸리티 함수
# ==============================================================================
def log_to_sheet(message):
    """
    TRADING 시트 O열(Event Log)에 로그 추가
    """
    global spreadsheet

    if spreadsheet is None:
        return

    try:
        trading_sheet = spreadsheet.worksheet("TRADING")

        # KST = timezone(timedelta(hours=9))
        # now_str = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")

        # A~N은 비워두고 P열에만 기록
        # row = [""] * 14 + [f"{now_str} | {message}", "", ""]
        row = [""] * 17 + [f"{message}", "", ""]
        trading_sheet.insert_row(row, 2)

    except Exception as e:
        log_to_file(f"❌ [log_to_sheet 실패] {e}")

# ==============================================================================
# 📥 상태 및 유틸리티 함수
# ==============================================================================
def log_to_file(msg):
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {msg}\n")

    import threading
    print(f"[{threading.current_thread().name}] [{ts}] {msg}")

#
def send_telegram_message(msg):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/sendMessage"
    try: requests.post(url, json={"chat_id": CONFIG['CHAT_ID'], "text": msg,"parse_mode": "HTML"}, timeout=5)
    except: pass

# ==============================================================================
# 🧠 제미나이 마켓 분석 전략 엔진
# ==============================================================================
def request_gemini_market_analysis(df_kor, df_usa, df_news):
    
    # 1. 각각의 데이터프레임을 텍스트로 변환 (최근 데이터 위주로 슬라이싱)
    kor_data_to_text = df_kor.tail(100).to_string(index=False)
    usa_data_to_text = df_usa.to_string(index=False) # 미국 시세는 전체 종목 수가 적다면 tail 없이 통째로 보셔도 됩니다.
    news_context = df_news.to_string(index=False) 

    """
    df_kor: 한국 데이터프레임 (SK하이닉스 1분봉)
    df_usa: 미국 데이터프레임 (전일 미국 시세)
    df_news: 한국/미국 데이터프레임 (전일 힌국 미국 뉴스)
    """
    prompt = (
        "당신은 대한민국 대표 ETF(KODEX 200 지수 ETF / KODEX 인버스) 자동매매 시스템을 위한 최상위 퀀트 전략 생성 AI입니다.\n\n"
        
        "[제공되는 입력 데이터 설명]\n"
        "1. TRADE_SHEET: 핵심 선행 지표인 SK하이닉스(000660)의 최근 1분봉 데이터입니다.\n"
        "   - 대한민국 반도체 대장주로서 시장 장중 수급과 지지/저항, 거래량 추세를 분석하는 데 사용합니다.\n"
        "2. FINANCE_SHEET: 전일 마감된 미국 뉴욕 증시의 주요 기술주 및 반도체 섹터 종목들의 시세 데이터입니다.\n"
        "   - 엔비디아(NVDA), 마이크론(MU), SOXX(필라델피아 반도체 지수) 등 글로벌 시장의 위험 선호도를 파악하는 선행 이정표로 활용합니다.\n"
        "3. NEWS: 최신 시장 뉴스 및 이벤트\n\n"
        "=================================================\n"
        "[분석 대상 데이터 1: TRADE_SHEET (SK하이닉스 1분봉)]\n"
        f"{kor_data_to_text}\n"  # 👈 한국 데이터 주입
        "=================================================\n"
        "[분석 대상 데이터 2: FINANCE_SHEET (전일 미국 시장 데이터)]\n"
        f"{usa_data_to_text}\n"  # 👈 미국 데이터 주입
        "=================================================\n"
        "[최신 시장 뉴스]\n"
        f"{news_context}\n"
        "=================================================\n"
        "[분석 지시사항] - AI_MARKET_STATE 분류\n"
        "1. AI_MARKET_STATE: STRONG_TREND_UP, TREND_UP, RANGE, BREAKOUT, REVERSAL, TREND_DOWN, STRONG_TREND_DOWN, HIGH_VOLATILITY, LOW_VOLATILITY 중 택1\n"
        "2. AI_TREND_DIRECTION: 반드시 'BULLISH' (상승 우세), 'BEARISH' (하락 우세), 'NEUTRAL' (횡보) 중 하나 기재\n"
        "3. CONFIDENCE_SCORE: 최종 확신 수준을 '0.00 ~ 1.00' 사이의 실수값으로 표기 (0.80 이상 시 강력한 추세 트리거)\n"
        "4. AI_SUMMARY: 시장 상황과 주의점을 분석한 친근한 한국어 경어체 요약 문장\n"
        "5. TRAILING_START_PERCENT: 추적 익절 가동 진입선 레벨 (0.50 ~ 3.50)\n"
        "6. TRAILING_STOP_PERCENT: 최고점 대비 허용 낙폭 버퍼 (0.10 ~ 2.50)\n"
        "7. HARD_STOP_PERCENT: 평단 대비 허용 절대 강제 손절 % 수치 (0.0 ~ 4.0 사이의 양수값 입력, 예시: 2.0 기입 시 -2% 손절선 생성)\n"
        "8. AI_BUY_SLOPE_THRESHOLD (상승 추세 돌파 매수 임계값): TRIX(12,9) 기울기 지표 기준입니다. 보통 박스권 소음 차단선은 0.08 부근이므로, 이를 돌파하는 0.10 ~ 0.16 사이의 최적 값을 시장 강도에 맞춰 소수점 둘째 자리로 제안하십시오. (강한 상승장일수록 타이트하게)"
        "9. AI_SELL_SLOPE_THRESHOLD (하방 추세 붕괴 인버스 진입 임계값): TRIX(12,9) 기울기 지표 기준입니다. 일시적 눌림을 버티고 추세가 완전히 무너지는 임계값으로 -0.15 ~ -0.12 사이의 음수 값을 제안하십시오."

        "=================================================\n"
        "[추가 지침: 시장 상태(AI_MARKET_STATE)에 따른 파라미터 추천 범위]\n"
        "제미나이는 데이터 분석 후 판정한 AI_MARKET_STATE(추세)에 따라 반드시 아래 가이드라인 범위 내에서 최적의 파라미터를 추천해야 합니다.\n\n"
        
        "1. BULLISH (강한 우상향 추세 판정 시):\n"
        "   - 수익 극대화를 위해 버퍼를 넓게 가져갑니다.\n"
        "   - TRAILING_START_PERCENT: 1.50 ~ 3.50 사이에서 결정\n"
        "   - TRAILING_STOP_PERCENT: 1.00 ~ 2.00 사이에서 결정\n"
        "   - HARD_STOP_PERCENT: 2.5 ~ 4.0 사이에서 결정 (절대 손절 %)\n"
        "   - AI_BUY_SLOPE_THRESHOLD: 0.08 ~ 0.11 사이에서 결정 (진입 장벽 완화)\n"
        "   - AI_SELL_SLOPE_THRESHOLD: -0.15 ~ -0.12 사이에서 결정\n\n"
        
        "2. BEARISH (강한 우하향 추세 판정 시):\n"
        "   - 하락 리스크 방어 및 숏 포지션 대응용 세팅입니다.\n"
        "   - TRAILING_START_PERCENT: 1.00 ~ 2.00 사이에서 결정\n"
        "   - TRAILING_STOP_PERCENT: 0.50 ~ 1.00 사이에서 결정\n"
        "   - HARD_STOP_PERCENT: 1.5 ~ 2.0 사이에서 결정\n"
        "   - AI_BUY_SLOPE_THRESHOLD: 0.13 ~ 0.16 사이에서 결정 (속임수 매수 방지 장벽 강화)\n"
        "   - AI_SELL_SLOPE_THRESHOLD: -0.09 ~ -0.07 사이에서 결정 (빠른 숏 전환)\n\n"
        
        "3. RANGE (박스권 및 횡보장 판정 시 - 게릴라 모드):\n"
        "   - 철저하게 짧게 치고 빠지는 방어적 세팅입니다.\n"
        "   - TRAILING_START_PERCENT: 0.40 ~ 0.80 사이에서 결정\n"
        "   - TRAILING_STOP_PERCENT: 0.20 ~ 0.40 사이에서 결정\n"
        "   - HARD_STOP_PERCENT: 0.8 ~ 1.2 사이에서 결정\n"
        "   - AI_BUY_SLOPE_THRESHOLD: 0.11 ~ 0.13 사이에서 결정 (박스권 내부 미세 소음 필터링)\n"
        "   - AI_SELL_SLOPE_THRESHOLD: -0.11 ~ -0.09 사이에서 결정\n"
        "=================================================\n"
        "[소전제: CONFIDENCE_SCORE (확신도)에 따른 미세 조정]\n"
        "  위 1번에서 결정된 기본 범위를 바탕으로, 확신도 점수에 따라 최종 수치를 튜닝한다.\n"
        "  - 확신도가 0.85 이상으로 매우 높다면: 각 상태(추세/박스권)에서 허용하는 가장 공격적인 수치(TRIGGER는 범위 내 최고치, 손절선은 넉넉하게)를 선택하라.\n"
        "  - 확신도가 0.70 ~ 0.80 사이로 진입 신호치고는 다소 애매하다면: 추세장(BULLISH/BEARISH)이라 할지라도 리스크 관리를 위해 TRAILING_START_PERCENT 범위 내 최하단(예: 1.0%~1.2%)으로 낮추고, HARD_STOP_PERCENT 평소보다 낮춰서 타이트하게 방어하라.\n"
        "=================================================\n"
        "[출력 규칙] - 반드시 준수\n"
        "- 반드시 마크다운 코드 블록(```json ... ```)을 사용하여 JSON 데이터만 출력하십시오.\n"
        "- AI_SUMMARY는 시장 상황과 주의점을 친근한 한국어 경어체로 요약해 주세요.\n"
        "- 전후에 그 어떤 설명이나 주석도 포함하지 마십시오."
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
# ==============================================================================
def daily_data_sync_and_ai_job():
    global BASELINE_CONFIG, spreadsheet
    try:
        # TRADE_SHEET sheet
        df_kor_sheet = fetch_and_prepare_sheet_data_kor()
        if df_kor_sheet is None or df_kor_sheet.empty: 
            log_to_file("⚠️ [AI 스케줄러] 구글 시트(TRADE_SHEET)에 KOR 데이터가 없어 작업을 중단합니다.")
            return

        # FINANCE sheet
        df_usa_sheet = fetch_and_prepare_sheet_data_usa() # 미국 시세 시트 읽기
        if df_usa_sheet is None or df_usa_sheet.empty: 
            log_to_file("⚠️ [AI 스케줄러] 구글 시트(FINANCE)에 USA 데이터가 없어 작업을 중단합니다.")
            return
        
        # NEWS sheet
        df_news_sheet = fetch_and_prepare_sheet_data_news() # news 읽기
        if df_news_sheet is None or df_news_sheet.empty: 
            log_to_file("⚠️ [AI 스케줄러] 구글 시트(NEWS)에 USA 데이터가 없어 작업을 중단합니다.")
            return
        
        log_to_file("🧠 제미나이 AI 모델에 시황 분석 요청 중...")
        # 함수에 세개 다 던지기
        response = request_gemini_market_analysis(df_kor_sheet, df_usa_sheet, df_news_sheet)
        if not response or not response.text: 
            log_to_file("❌ [AI 스케줄러] 제미나이 응답이 비어있습니다.")
            return

        ai_text = response.text.strip()
        cleaned_json = re.sub(r"```json|```", "", ai_text).strip()
        parsed_ai = json.loads(cleaned_json)
        ####################################################
        new_state = parsed_ai.get("AI_MARKET_STATE") 
        if new_state:  # new_state가 None이거나 빈 문자열이 아니면 실행
            LIVE_CONFIG["AI_MARKET_STATE"] = new_state
        # LIVE_CONFIG["AI_MARKET_STATE"] = parsed_ai.get("AI_MARKET_STATE", "RANGE")

        new_trend = parsed_ai.get("AI_TREND_DIRECTION") 
        if new_trend:  # new_state가 None이거나 빈 문자열이 아니면 실행
            LIVE_CONFIG["AI_TREND_DIRECTION"] = new_trend
        # LIVE_CONFIG["AI_TREND_DIRECTION"] = parsed_ai.get("AI_TREND_DIRECTION", "NEUTRAL").lower()

        new_conf = parsed_ai.get("CONFIDENCE_SCORE") 
        if new_conf:  # new_state가 None이거나 빈 문자열이 아니면 실행
            LIVE_CONFIG["CONFIDENCE_SCORE"] = new_conf
        # LIVE_CONFIG["CONFIDENCE_SCORE"] = float(parsed_ai.get("CONFIDENCE_SCORE", 0.5))
        
        # 🎯 변경: 제미나이가 정제한 시황은 SUMMARY 로 해서, AI_SUMMARY에 저장 (1분 OLS 엔진이 덮어쓰지 못함)
        LIVE_CONFIG["AI_SUMMARY"] = parsed_ai.get("AI_SUMMARY", "")     
        ####################################################
        
        # 가이드용 수치 세팅 파싱
        ai_trigger = max(0.40, float(parsed_ai.get("TRAILING_START_PERCENT", 2.0)))
        ai_trailing = max(0.30, float(parsed_ai.get("TRAILING_STOP_PERCENT", 1.5)))
        ai_hard_stop_pct = float(parsed_ai.get("HARD_STOP_PERCENT", 2.0)) 
        ai_buy_th = float(parsed_ai.get("AI_BUY_SLOPE_THRESHOLD", 0.22))
        ai_sell_th = float(parsed_ai.get("AI_SELL_SLOPE_THRESHOLD", -0.20))

        # 📝 참고용 로그 구글 시트 적재
        BASELINE_CONFIG["AI_TRAILING_START_PERCENT"] = round(ai_trigger, 3)
        BASELINE_CONFIG["AI_TRAILING_STOP_PERCENT"] = round(ai_trailing, 3) 
        BASELINE_CONFIG["AI_HARD_STOP_PERCENT"] = round(ai_hard_stop_pct, 3)

        BASELINE_CONFIG["AI_BUY_SLOPE_THRESHOLD"] = round(ai_buy_th, 3) 
        BASELINE_CONFIG["AI_SELL_SLOPE_THRESHOLD"] = round(ai_sell_th, 3)


        LIVE_CONFIG["AI_TRAILING_START_PERCENT"] = BASELINE_CONFIG["AI_TRAILING_START_PERCENT"]
        LIVE_CONFIG["AI_TRAILING_STOP_PERCENT"] = BASELINE_CONFIG["AI_TRAILING_STOP_PERCENT"]
        LIVE_CONFIG["AI_HARD_STOP_PERCENT"] = BASELINE_CONFIG["AI_HARD_STOP_PERCENT"]

        LIVE_CONFIG["AI_BUY_SLOPE_THRESHOLD"] = BASELINE_CONFIG["AI_BUY_SLOPE_THRESHOLD"]
        LIVE_CONFIG["AI_SELL_SLOPE_THRESHOLD"] = BASELINE_CONFIG["AI_SELL_SLOPE_THRESHOLD"]


        if spreadsheet is not None:
            try:
                trading_sheet = spreadsheet.worksheet("TRADING")
                KST = timezone(timedelta(hours=9))
                now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")
                
                row_data = [
                    now_str, 
                    LIVE_CONFIG["AI_MARKET_STATE"], 
                    LIVE_CONFIG["AI_TREND_DIRECTION"], 
                    LIVE_CONFIG["CONFIDENCE_SCORE"],
                    LIVE_CONFIG["AI_TRAILING_START_PERCENT"], 
                    LIVE_CONFIG["AI_TRAILING_STOP_PERCENT"], 
                    LIVE_CONFIG["AI_HARD_STOP_PERCENT"],
                    LIVE_CONFIG["AI_BUY_SLOPE_THRESHOLD"], 
                    LIVE_CONFIG["AI_SELL_SLOPE_THRESHOLD"],

                    LIVE_CONFIG["MARKET_STATE"],      
                    LIVE_CONFIG["TREND_DIRECTION"],      

                    LIVE_CONFIG["TRAILING_START_PERCENT"], 
                    LIVE_CONFIG["TRAILING_STOP_PERCENT"], 
                    LIVE_CONFIG["HARD_STOP_PERCENT"],
                    LIVE_CONFIG["BUY_SLOPE_THRESHOLD"],      
                    LIVE_CONFIG["SELL_SLOPE_THRESHOLD"], 
                    
                    LIVE_CONFIG["DECISION"],         
                    LIVE_CONFIG["SUMMARY"], # (AI_SUMMARY가 아니라 SUMMARY 사용 중)
                    "",
                ]
                trading_sheet.insert_row(row_data, 2)
            except: pass
           
        send_telegram_message(
            f"🧠 <b>AI 시장 분석 동기화 완료</b>\n\n"
            f"📊 상태 : {LIVE_CONFIG['AI_MARKET_STATE']}\n"
            f"🎯 방향 : {LIVE_CONFIG['AI_TREND_DIRECTION'].upper()}\n"
            f"🔥 확신도 : {LIVE_CONFIG['CONFIDENCE_SCORE']*100:.1f}%\n"
            f"📈 Trailing START: {LIVE_CONFIG['TRAILING_START_PERCENT']:.2f}%\n"
            f"📉 Trailing STOP: {LIVE_CONFIG['TRAILING_STOP_PERCENT']:.2f}%\n"
            f"🛑 Hard Stop : {LIVE_CONFIG['HARD_STOP_PERCENT']:.2f}%\n" 
            f"🌟 SUMMARY : {LIVE_CONFIG['AI_SUMMARY']}" 
        )
     
    except Exception as e: log_to_file(f"❌ [AI 동기화 작업 실패]: {e}")

# ==============================================================================
# ⏱️ [신규 추가] 제미나이 장중 10분 주기 정기 자동 분석 타이머 (하루 약 40회 가동)
# ==============================================================================
def gemini_timer_scheduler_worker():
    log_to_file("⏱️ [AI 스마트 타이머] 가동 시작 (장초반/중반/마감반 동적 주기 제어)")
    
    # gemini 구동 스위치 
    if GEMINI_ENABLED == False:
        return
    
    while True:
        try:
            # [가드] 사용자가 /stop 시켜둔 상태면 타이머 대기
            if not IS_ENGINE_RUNNING:
                time.sleep(10)
                continue

            now = datetime.now()
            current_time_str = now.strftime("%H%M")
            
            # 평일 장중(09:00 ~ 15:30) 외에는 1분 단위 관망 대기
            if now.weekday() >= 5 or not ("0900" <= current_time_str <= "1530"):
                time.sleep(60)
                continue

            # 1. 실행 조건 충족 시 제미나이 시황 분석 집행
            log_to_file(f"⏱️ [동적 타이머 활성화] 현재 시각 {now.strftime('%H:%M')} -> AI 시황 분석 집행")
            daily_data_sync_and_ai_job()
            
            # 2. 현재 시간에 따라 다음 눈뜰 때까지의 대기 시간(Interval)을 동적으로 결정
            # 💡 [장 초반 변동성 구간] 09:00 ~ 11:00 -> 7분 주기 (자주)
            if "0900" <= current_time_str < "1100":
                sleep_minutes = 5 # 120 / 5 = 24회
                log_to_file("⚡ [장초반 핫존] 다음 제미나이 분석 5분 대기합니다.")
                
            # 💡 [장 마감 스퍼트 구간] 14:30 ~ 15:30 -> 7분 주기 (자주)
            elif "1430" <= current_time_str <= "1530":
                sleep_minutes = 7 # 60 / 7 = 8회
                log_to_file("⚡ [장마감 핫존] 다음 제미나이 분석 7분 대기합니다.")
                
            # 💡 [장 중반 횡보 구간] 11:00 ~ 14:30 -> 20분 주기 (중간)
            else:
                sleep_minutes = 20 # 210 / 20 = 10회
                log_to_file("💤 [장중반 평온 구간] 다음 제미나이 분석 20분 대기합니다.")
                
            # 결정된 분 단위만큼 슬립 (분 * 60초)
            time.sleep(sleep_minutes * 60)

        except Exception as e:
            log_to_file(f"❌ [AI 동적 타이머 루프 예외]: {e}")
            time.sleep(60)

# ==============================================================================
# 📥 텔레그램 명령어 수신 핸들러 (유지)
# ==============================================================================
def telegram_bot_loop():
    global IS_ENGINE_RUNNING, MANUAL_CLEAR_LOCK
    token = CONFIG.get("TELEGRAM_TOKEN")
    if not token: return
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    offset = None
    while True:
        try:
            # now = datetime.now()
            # current_time_str = now.strftime("%H%M")
            # # ✅ 국장 시간에만 동작
            # if now.weekday() >= 5 or not ("0900" <= current_time_str < "1530"):
            #     log_to_file("🌙 장외 시간 - 대기중")
            #     time.sleep(300)      # 5분마다만 확인
            #     continue

            res = requests.get(url, params={"timeout": 10, "offset": offset}, timeout=12).json()
            for update in res.get("result", []):
                offset = update["update_id"] + 1
                msg = update.get("message", {})
                chat_id = msg.get("chat", {}).get("id")
                text = msg.get("text", "").strip()
                                
                if text == "/status":
                    total_eval, cash, holdings  = fetch_account_balance()

                    pos_txt = ""
                    if holdings:
                        for tk, info in holdings.items():
                            # pos_txt += f" - {info['pname']}({tk}): {info['qty']}주 (평단: {int(info['pprice']):,}원 | 수익률: {info['pgrt']:.2f}%)\n"
                            pos_txt += f" - {info['pname']}({tk}): {info['qty']}주 (평단: {int(info['avg_price']):,}원 | 수익률: {info['pgrt']:.2f}%)\n"
                    else:
                        pos_txt = " - 현재 보유 포지션 없음\n"

                    # 💡 LIVE_CONFIG에서 구워진 실시간 기울기 안전하게 가져오기
                    sl_lev = LIVE_CONFIG.get("KODEX_SLOPE", 0.0)
                    sl_hx = LIVE_CONFIG.get("HYNIX_SLOPE", 0.0)
                    
                    # import html # 코드 상단에 import 하세요
                    
                    status_msg = (
                        f"📊 <b>WaveEngine 시스템 상태 ({VERSION})</b>\n"
                        f"----------------------------------------------------\n"
                        f"⚙️ 엔진 모드: 🟢 가동 중(RUNNING)\n"
                        f"🚫 재진입 가드: {'🔒 잠금' if MANUAL_CLEAR_LOCK else '🔓 해제 (진입 가능)'}\n"
                        f"💰 예수금: {cash:,}원\n"
                        f"📈 총평가 자산: {total_eval:,}원\n"
                        f"📦 보유 포지션:\n{pos_txt}"
                        f"\n"
                        f"🧠 <b>[일간 거시] AI 시황 분석</b>\n"
                        f" 🌐 거시 상태: {LIVE_CONFIG['AI_MARKET_STATE']}\n"
                        f" 📈 거시 방향: {LIVE_CONFIG['AI_TREND_DIRECTION']}\n"
                        f" 📝 <b>AI 시황 요약:</b>\n {LIVE_CONFIG.get('AI_SUMMARY', '분석 대기 중...')}\n"
                        f"\n"
                        f"📐 <b>[분봉 미시] OLS 엔진</b>\n"
                        f" 📉 실시간 상태: {LIVE_CONFIG.get('MARKET_STATE', 'RANGE')}\n"
                        f" ⚡ 실시간 신호: {LIVE_CONFIG.get('TREND_DIRECTION', 'NEUTRAL')}\n"
                        f" 📈 KODEX 레버리지 기울기: {sl_lev:.2f}%\n"
                        f" 🍏 SK하이닉스 기울기: {sl_hx:.2f}%\n"
                        f" 📊 (매수 진입 임계치: {LIVE_CONFIG.get('BUY_SLOPE_THRESHOLD', 0.12)}%)\n"
                        f" 📊 (매도 진입 임계치: {LIVE_CONFIG.get('SELL_SLOPE_THRESHOLD', -0.12)}%)\n"
                        f"\n"
                        f" 📝 <b>엔진 수식 요약:</b>\n {LIVE_CONFIG.get('SUMMARY', '분석 대기 중...')}\n"   # ← 안전하게 수정
                    )
                    send_telegram_message(status_msg)

                elif text == "/start":
                    IS_ENGINE_RUNNING = True
                    log_to_file("🟢 [명령어 수신] 사용자에 의해 시스템 가동 개시")
                    send_telegram_message("🚀 <b>WaveEngine 가동을 시작합니다.</b> (데이터 연산 및 주문 엔진 On)")

                elif text == "/stop":
                    IS_ENGINE_RUNNING = False
                    log_to_file("🚨 [명령어 수신] 사용자에 의해 시스템 전체 강제 동결")
                    send_telegram_message("🔴<b>WaveEngine 가동을 동결했습니다.</b> (데이터 수집 및 주문 전면 차단)")

                # telegram_bot_loop() 내부 elif text == "/auto": 구문 아래나 위에 추가
                elif text == "/lock":
                    # 💡 사용자가 명시적으로 재진입 가드를 🔒 잠금 상태로 설정
                    MANUAL_CLEAR_LOCK = True
                    LIVE_CONFIG.update({
                        'AI_MARKET_STATE': 'RANGE',          
                        'AI_TREND_DIRECTION': 'NEUTRAL',
                        'SUMMARY': '🔒 사용자에 의해 수동으로 매수 진입 잠금(Lock) 상태가 설정되었습니다.'
                    })
                    send_telegram_message("🔒 <b>재진입 가드 강제 잠금 완료</b>\n이제 자동 매수 신호가 발생해도 진입하지 않습니다. (해제는 /auto 입력)")
                elif text == "/sync":
                    sync_config_to_trading_sheet()   # ← 추가
                    send_telegram_message("🔵 <b>제미나이 브리핑 즉시 수동 동기화 중...</b>")
                    threading.Thread(target=daily_data_sync_and_ai_job, daemon=True).start()
                    
                elif text == "/auto":
                    # 💡 [순위 3] 청산 락 명시적 해제 및 수식 카운트 초기화 역할 포함
                    MANUAL_CLEAR_LOCK = False
                    state = load_trading_state()
                    state["ENTRY_COUNT"] = {}
                    save_trading_state(state)
                    
                    LIVE_CONFIG.update({
                        'AI_MARKET_STATE': 'SLOPE_TRADING',          
                        'AI_TREND_DIRECTION': 'NEUTRAL',
                        'SUMMARY': '정량적 수식 매매 엔진 복귀 완료'
                    })
                    send_telegram_message("🤖 <b>정량 수식 매매 모드로 전환 완료</b>")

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
                                        send_telegram_message (f"✅ <b>청산 완료:</b> {pname} {qty_to_sell}주 시장가 매도 완료")           
                                    else:
                                        send_telegram_message (f"❌ <b>청산 실패:</b> {pname} 매도 주문 중 오류 발생")           
                        
                        if not executed_any:
                            send_telegram_message("ℹ️ <b>청산 대상 없음:</b> 현재 보유 중인 KODEX 레버리지/인버스 물량이 없습니다.")

                        # 💡 [순위 3] 사용자가 원해서 전량 매도했으므로 재진입 방지 강제 락 작동
                        MANUAL_CLEAR_LOCK = True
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
                        send_telegram_message (f"🟢 Gemini AI 분석 엔진 ON")           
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
                        send_telegram_message(f"⚠️ <b>잘못된 타겟:</b> '{parts[1]}'\n<code>levrage</code> 또는 <code>inverse</code>만 지원합니다.")
                        continue

                    # 4. 💡 [핵심] 락을 우회하여 새로 입금된 금액까지 반영된 실시간 잔고 확인
                    # get_buy_possible_qty의 원래 시그니처 get_buy_possible_qty(ticker, current_price)에 맞게 세팅
                    total_eval, cash, holdings = fetch_account_balance(force=True)
                    qty_to_buy = get_buy_possible_qty(target_ticker, current_price=0)
                    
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
                            
                        save_trading_state(state)
                        send_telegram_message(f"✅ <b>수동 진입 완료:</b> {stock_name} {qty_to_buy}주 추가 물량 확보 성공.")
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
        
        # 1. 1분 주기 주가 데이터 수집 & 정량 분석 워커 스레드
        threading.Thread(target=data_fetch_and_sheet_sync_worker, daemon=True).start()
        
        # 2. 3초 주기 초고속 실시간 손절/익절 감시 워커 ⚡ (추가된 부분)
        threading.Thread(target=realtime_stop_loss_fast_loop, daemon=True).start()

        # 3. 10분 주기 장중 제미나이 정기 동적 스케줄링 타이머 스레드 
        threading.Thread(target=gemini_timer_scheduler_worker, daemon=True).start()
        
        # 4. 텔레그램 메신저 명령어 리스너 스레드
        threading.Thread(target=telegram_bot_loop, daemon=True).start()
        
        while True: time.sleep(1)

    except Exception as e:
        print(f"❌ [치명적 오류] 서버 시작 실패: {e}")
        import traceback
        traceback.print_exc()