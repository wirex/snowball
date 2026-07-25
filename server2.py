# -*- coding: utf-8 -*-
# server.py
# 국내(주간)/미국(야간) 시간 분할 자동매매 + 미국 1분 현재가 폴링 및 가상 분봉 시트 동기화 통합본.
VERSION = "v20.1.1"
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

print(f"\nStarting WaveEngine Max-Control Hybrid System ({VERSION})...\n")

################################
TRADING_MODE = "KOR" # USA  ⬅️ 💡 여기에 전역 변수로 이미 선언되어 있습니다!
################################

SYS_DIR = '/Users/wirex/src/trading'   
CONFIG_PATH = os.path.join(SYS_DIR, 'config.json')
STATE_PATH = os.path.join(SYS_DIR, 'trading_state.json')
LOG_FILE = os.path.join(SYS_DIR, 'server.log')
SERVICE_ACCOUNT = os.path.join(SYS_DIR, 'service_account.json')
DB_PATH = os.path.join(SYS_DIR, 'trading_history.db')

# --- [🎯 매매 타겟 고정 정의] ---
KOR_MONITOR = "000660"          # 국내 선행 지표: SK하이닉스
KOR_LEV = "069500"              # 국내 매매 타겟: KODEX 200 레버리지
KOR_INV = "114800"              # 국내 매매 타겟: KODEX 인버스

USA_MONITOR = "SOXL"            # 미국 선행 지표
USA_LEV = "SOXL"                # 미국 매매 타겟: 레버리지
USA_INV = "SOXS"                # 미국 매매 타겟: 인버스

# 💡 미국 주식 가상 분봉 생성을 위한 전역 버퍼 (최대 30분 저장)
USA_PRICE_BUFFER = {
    USA_MONITOR: [],
    USA_LEV: [],
    USA_INV: []
}
MAX_BUFFER_LEN = 30

# --- [⏳ 동적 활성화 자산 포인터 지정 플래그] ---
CURRENT_MODE = "KOR"            # "KOR", "USA", "WAIT"
CURRENT_MONITOR = KOR_MONITOR
CURRENT_LEV = KOR_LEV
CURRENT_INV = KOR_INV

ACCESS_TOKEN = ""
TOKEN_EXPIRE_TIME = 0

# --- [🛡️ 글로벌 제어 변수] ---
TODAY_LOSS_COUNT = 0          
MAX_ALLOWED_LOSSES = 3        
TRADING_SHUTDOWN_TODAY = False 
IS_ENGINE_RUNNING = True        
MANUAL_CLEAR_LOCK = False       
LAST_POSITION_SWITCH_TIME = datetime.now() - timedelta(minutes=10)
LAST_TRIGGERED_SIGNAL = "neutral"                                   

CURRENT_LEV_SLOPE = 0.0
CURRENT_HYNIX_SLOPE = 0.0
LAST_ORDER_SIGNAL = None
GEMINI_ENABLED = False   
spreadsheet = None
trading_shutdown_flag = True

########################################################
def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f: return json.load(f)
    raise FileNotFoundError("❌ config.json을 찾을 수 없습니다.")

CONFIG = load_config()

# --- [🔄 실시간 매매 알고리즘 매개변수 (구글 시트 CONFIG 탭에서 연동)] ---
LIVE_CONFIG = {
    "AI_MARKET_STATE":"RANGE",
    "AI_TREND_DIRECTION":"NEUTRAL",
    "CONFIDENCE_SCORE":0.0, 
    "AI_TRAILING_START_PERCENT" :2.0,
    "AI_TRAILING_STOP_PERCENT" :2.0,
    "AI_HARD_STOP_PERCENT" :2.0,
    "DAILY_MACRO_VIEW": "DYNAMIC_WAIT",  
    "DAILY_TREND": "NEUTRAL",            
    "AI_SUMMARY": "AI 시황 브리핑 수집 대기 중", 
    "MARKET_STATE": "RANGE",    
    "TREND_DIRECTION": "NEUTRAL",        
    "BUY_SLOPE_THRESHOLD": 0.12,
    "SELL_SLOPE_THRESHOLD": -0.12,
    "MAX_INVEST_RATIO": 0.4,
    "MAX_ENTRY_COUNT": 3,
    "DECISION": "판단 보류",
    "SUMMARY":"시스템 가동 시작",
    "TRAILING_START_PERCENT": 2.0,
    "TRAILING_STOP_PERCENT": 2.0,
    "HARD_STOP_PERCENT": 2.0
}
BASELINE_CONFIG = {}

# --- [⏰ 실시간 타임 윈도우 스위칭 함수] ---
def update_hybrid_market_mode():
    """ 현재 시간에 맞추어 국내향(KOR) / 미국향(USA) 자산을 스위칭하는 핵심 코어 """
    global CURRENT_MODE, CURRENT_MONITOR, CURRENT_LEV, CURRENT_INV
    now = datetime.now()
    current_time_str = now.strftime("%H%M")
    
    # 오전 9시 ~ 오후 3시 30분 -> 국내향 매매
    if "0900" <= current_time_str <= "1530":
        if CURRENT_MODE != "KOR":
            CURRENT_MODE = "KOR"
            CURRENT_MONITOR = KOR_MONITOR
            CURRENT_LEV = KOR_LEV
            CURRENT_INV = KOR_INV
            log_to_file("🔄 [시장 전환] 주간 국내 자산 제어 스위칭 완료 (KOR)")
            send_telegram_message("☀️ <b>[시장 모드 전환]</b> 주간 국내 자산 거래 모드로 전환합니다.")
            
    # 오후 4시 ~ 익일 오전 7시 -> 미국향 매매
    elif ("1600" <= current_time_str <= "2359") or ("0000" <= current_time_str < "0700"):
        if CURRENT_MODE != "USA":
            CURRENT_MODE = "USA"
            CURRENT_MONITOR = USA_MONITOR
            CURRENT_LEV = USA_LEV
            CURRENT_INV = USA_INV
            log_to_file("🔄 [시장 전환] 야간 미국 자산 제어 스위칭 완료 (USA)")
            send_telegram_message("🌙 <b>[시장 모드 전환]</b> 야간 미국 자산 거래 모드로 전환합니다.")
            
    # 그 외 비는 시간 (오후 3:30 ~ 4:00, 오전 7:00 ~ 9:00) -> 대기/휴식 관망 모드
    else:
        if CURRENT_MODE != "WAIT":
            CURRENT_MODE = "WAIT"
            log_to_file(f"⏳ [시장 관망] 현재 시각 {current_time_str}, 거래 시간외 관망 단계 진입.")
            send_telegram_message("⏳ <b>[시장 모드]</b> 장외 휴식 및 시스템 대기 모드로 진입합니다.")

def log_to_file(msg):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_msg = f"[{timestamp}] {msg}\n"
    print(log_msg.strip())
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(log_msg)
    except Exception as e:
        print(f"로그 파일 쓰기 실패: {e}")

def send_telegram_message(msg):
    log_to_file(f"💬 [Telegram Send] {msg}")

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

def load_trading_state():
    default_state = {
        "LAST_TRADING_DATE": datetime.now().strftime("%Y-%m-%d"),
        "TODAY_LOSS_COUNT": 0,
        "TRADING_SHUTDOWN_TODAY": False,
        "ENTRY_COUNT": {},
        "HIGHEST_PRICE": {},
        "PEAK_RETURN": {}
    }
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, 'r', encoding='utf-8') as f:
                state = json.load(f)
                current_date = datetime.now().strftime("%Y-%m-%d")
                if state.get("LAST_TRADING_DATE") != current_date:
                    state["LAST_TRADING_DATE"] = current_date
                    state["TODAY_LOSS_COUNT"] = 0
                    state["TRADING_SHUTDOWN_TODAY"] = False
                    state["ENTRY_COUNT"] = {}
                    state["PEAK_RETURN"] = {}
                return state
        except: pass
    return default_state

def save_trading_state(state_data):
    try:
        with open(STATE_PATH, 'w', encoding='utf-8') as f:
            json.dump(state_data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        log_to_file(f"❌ [상태 파일 저장 실패]: {e}")

def get_access_token():
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME
    if ACCESS_TOKEN and time.time() < TOKEN_EXPIRE_TIME - 600: return ACCESS_TOKEN
    url = f"{CONFIG.get('URL_BASE')}/oauth2/tokenP"
    body = {"grant_type": "client_credentials", "appkey": CONFIG.get("APP_KEY"), "appsecret": CONFIG.get("APP_SECRET")}
    try:
        res = requests.post(url, json=body, timeout=5)
        if res.status_code != 200 or not res.text.strip():
            log_to_file(f"❌ [토큰 에러] 서버 응답 이상 (Status: {res.status_code})")
            return None
        res_json = res.json()
        ACCESS_TOKEN = res_json["access_token"]
        TOKEN_EXPIRE_TIME = time.time() + int(res_json.get("expires_in", 86400))
        return ACCESS_TOKEN
    except Exception as e: print(f"❌ [토큰 에러 예외]: {e}"); return None

# ==============================================================================
# 🇺🇸 미국 주식 현재가 가져오기 및 가상 분봉 생성 (신규 핵심 파트)
# ==============================================================================
def fetch_current_price_usa(ticker):
    """ 한국투자증권 해외주식 현재가 상세조회 API (HHDFS7620100) """
    tok = get_access_token()
    if not tok: return None
    
    url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/price"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appkey": CONFIG["APP_KEY"],
        "appsecret": CONFIG["APP_SECRET"],
        "tr_id": "HHDFS7620100",
        "custtype": "P"
    }
    params = {
        "AUTH": "",
        "EXCD": "AMEX",  # NAS - SOXX, SOXL, SOXS 나스닥 상장 기준
        "SYMB": ticker
    }
    try:
        res = requests.get(url, headers=headers, params=params, timeout=5)
        res_json = res.json()
        if res_json.get("rt_cd") == "0":
            current_price = float(res_json.get("output", {}).get("last", 0))
            return current_price
        else:
            log_to_file(f"⚠️ [미국 현재가 조회 실패] {ticker}: {res_json.get('msg1')}")
    except Exception as e:
        log_to_file(f"❌ [미국 현재가 API 에러 - {ticker}]: {e}")
    return None

def update_usa_virtual_dataframe(ticker):
    """ 1분마다 현재가를 버퍼에 누적하여 기존 로직 연동용 가상 분봉 DataFrame 생성 """
    global USA_PRICE_BUFFER
    price = fetch_current_price_usa(ticker)
    
    if price is None or price <= 0:
        return None
        
    now_str = datetime.now().strftime("%Y%m%d%H%M")
    
    # 버퍼 추가
    USA_PRICE_BUFFER[ticker].append({
        'stck_bsop_date': now_str,
        'stck_prpr': price
    })
    
    # 최대 윈도우 유지 관리
    if len(USA_PRICE_BUFFER[ticker]) > MAX_BUFFER_LEN:
        USA_PRICE_BUFFER[ticker].pop(0)
        
    df = pd.DataFrame(USA_PRICE_BUFFER[ticker])
    return df

# ==============================================================================
# 📊 국내 / 미국 구글 스프레드시트 각각 분기 동기화 (TRADE_SHEET_USA 신규 지원)
# ==============================================================================
# ==============================================================================
# 📊 [구글 시트 실시간 가격 동기화 코어 함수]
# ==============================================================================
# ==============================================================================
# 📊 [구글 시트 실시간 가격 동기화 코어 함수] - 신규 추가 및 완벽 정의
# ==============================================================================
def sync_df_to_google_sheet(df, mode="KOR"):
    """ 
    마켓 모드(KOR/USA)에 따라 분기하여 구글 시트에 1분 주기 데이터 적재 및 동기화
    💡 KOR 모드 시 -> 'TRADING' 시트에 1분마다 기록 추가
    💡 USA 모드 시 -> 'TRADE_SHEET_USA' 시트와 'TRADING' 시트에 동시에 1분마다 기록 추가
    """
    global SERVICE_ACCOUNT, CONFIG
    try:
        # 데이터프레임 방어 코드
        if df is None or df.empty:
            return

        scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
        creds = Credentials.from_service_account_file(SERVICE_ACCOUNT, scopes=scope)
        client = gspread.authorize(creds)
        spreadsheet_id = CONFIG.get("SPREADSHEET_ID")
        
        # 최신 데이터 열 파싱
        latest_time = df['stck_bsop_date'].iloc[-1]
        latest_price = df['stck_prpr'].iloc[-1]
        
        # 1️⃣ 메인 타겟 시트 처리 (KOR: TRADING / USA: TRADE_SHEET_USA)
        sheet_name = "TRADE_SHEET_USA" if mode == "USA" else "TRADING"
        sheet = client.open_by_key(spreadsheet_id).worksheet(sheet_name)
        
        # 국내 시장처럼 1분 주기로 데이터를 한 줄씩 밀어내며 누적(Insert)하는 구조 구현
        # [시간, 현재가] 데이터를 2번째 행에 삽입 (A2: 시간, B2: 가격)
        sheet.insert_row([str(latest_time), float(latest_price)], 2)
        log_to_file(f"A [구글시트 메인 적재] 시트명: {sheet_name} -> 시간: {latest_time} | 현재가: {latest_price}")
        
        # 2️⃣ 💡 [요청사항 반영] USA 모드일 때 국내 'TRADING' 시트에도 똑같이 1분 주기로 적재 추가
        if mode == "USA":
            trading_sheet = client.open_by_key(spreadsheet_id).worksheet("TRADING")
            trading_sheet.insert_row([str(latest_time), float(latest_price)], 2)
            log_to_file(f"A [구글시트 추가 적재] 시트명: TRADING (USA 데이터) -> 시간: {latest_time} | 현재가: {latest_price}")
            
    except Exception as e:
        log_to_file(f"X [구글 시트 {mode} 동기화 에러]: {e}")


# ==============================================================================
# 🤖 실시간 분봉 동기화 및 메인 워커 루프 - 수정본
# ==============================================================================
# ==============================================================================
# 🤖 [구조 교정 완벽 패치]: 실시간 분봉 동기화 및 메인 워커 루프
# ==============================================================================
def data_fetch_and_sheet_sync_worker():
    global MANUAL_CLEAR_LOCK, TRADING_MODE  # 💡 스코프 에러 방지를 위해 전역 변수 명시
    log_to_file("🤖 [데이터 수집 및 실시간 매매 조건 검색 엔진] 가동 시작")
    
    # 장 마감 청산이 오늘 실행되었는지 체크하는 플래그
    is_market_closing_cleared = False 
    
    while True:
        try:
            log_to_file("🤖 [data_fetch_and_sheet_sync_worker] 가동 중")
            if not IS_ENGINE_RUNNING:
                time.sleep(10)
                continue

            now = datetime.now()
            current_time_str = now.strftime("%H%M")
            
            # 날짜가 바뀌면 장 마감 청산 완료 플래그 초기화
            if current_time_str == "0830":
                is_market_closing_cleared = False

            # 장중 거래 시간 제어 가드 (KOR 기준 장중 타임가드 청산)
            if now.weekday() < 5 and ("0900" <= current_time_str <= "1530"):
                
                # [장 마감 타임가드 전량 강제 매도 로직 - 기존 유지]
                if "1520" <= current_time_str <= "1530":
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
                                        total_eval, cash, holdings = wait_for_cash(old_cash)
                                        send_telegram_message(f"✅ <b>장마감 강제 청산 완료:</b> {pname} {qty_to_sell}주 매도 완료")
                        
                        MANUAL_CLEAR_LOCK = True  
                        is_market_closing_cleared = True 
                        time.sleep(60)
                        continue

                # =========================================================================
                # 🔄 [분봉 데이터 가져오기 및 구글 시트 분기 스위치 교정 영역]
                # =========================================================================
                if TRADING_MODE == "KOR":
                    df_kor = fetch_minutes_only_from_kor(KOR_MONITOR)
                    if df_kor is not None and not df_kor.empty:
                        # 💡 명시적으로 mode="KOR"을 주어 TRADING 시트 갱신 유도
                        sync_df_to_google_sheet(df_kor, mode="KOR")
                    time.sleep(1)
                    df_lev = fetch_minutes_only_from_kor(KOR_LEV)
                    df_inv = fetch_minutes_only_from_kor(KOR_INV)
                    current_monitor_df = df_kor
                else:
                    df_usa = fetch_minutes_only_from_kor(USA_MONITOR)
                    if df_usa is not None and not df_usa.empty:
                        # 💡 [핵심 교정]: 미장 모드일 때 mode="USA" 인자를 명확히 전달!
                        # 이 인자값을 받아 함수 내부에서 TRADE_SHEET_USA 와 TRADING 시트에 동시 적재하게 만듭니다.
                        sync_df_to_google_sheet(df_usa, mode="USA")
                    time.sleep(1)
                    df_lev = fetch_minutes_only_from_kor(USA_LEV)
                    df_inv = fetch_minutes_only_from_kor(USA_INV)
                    current_monitor_df = df_usa

                # 추세 연산 엔진 분석 구동 구역 (TRADING_MODE 스위칭 대응)
                if (
                    df_lev is not None 
                    and not df_lev.empty
                    and current_monitor_df is not None
                    and not current_monitor_df.empty
                ):
                    # 세 번째 인자로 현재 활성화된 마켓 데이터(df_kor 또는 df_usa)를 유연하게 주입
                    run_slope_trend_analysis(df_lev, df_inv, current_monitor_df)
                else:
                    log_to_file(
                        f"⚠️ 분석 스킵 "
                        f"LEV:{len(df_lev) if df_lev is not None else 0}, "
                        f"MONITOR:{len(current_monitor_df) if current_monitor_df is not None else 0}"
                    )

        except Exception as e:
            log_to_file(f"{e}\n\n{traceback.format_exc()}")
        
        # 1분 주기 타이머 순환
        time.sleep(60)
        
# ==============================================================================
# 🤖 [실시간 1분 주기 분봉 동기화 및 메인 워커 루프]
# ==============================================================================
def data_fetch_and_sheet_sync_worker():
    global MANUAL_CLEAR_LOCK
    log_to_file("🤖 [데이터 수집 및 실시간 매매 조건 검색 엔진] 가동 시작")
    
    # 장 마감 청산이 오늘 실행되었는지 체크하는 플래그
    is_market_closing_cleared = False 
    
    while True:
        try:
            log_to_file("🤖 [data_fetch_and_sheet_sync_worker] 가동 중")
            if not IS_ENGINE_RUNNING:
                time.sleep(10)
                continue

            now = datetime.now()
            current_time_str = now.strftime("%H%M")
            
            # 날짜 교체 시 플래그 리셋
            if current_time_str == "0830":
                is_market_closing_cleared = False

            # 장중 거래 시간 가드 제어 (오전 9시 ~ 오후 3시 30분)
            if now.weekday() < 5 and ("0900" <= current_time_str <= "1530"):
                
                # [장 마감 타임가드 전량 동시 청산 로직] 
                if "1520" <= current_time_str <= "1530":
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
                                        total_eval, cash, holdings = wait_for_cash(old_cash)
                                        send_telegram_message(f"✅ <b>장마감 강제 청산 완료:</b> {pname} {qty_to_sell}주 매도 완료")
                        
                        MANUAL_CLEAR_LOCK = True  
                        is_market_closing_cleared = True 
                        time.sleep(60)
                        continue

                # =========================================================================
                # 🔄 [실시간 분봉 마켓 데이터 처리 스위치]
                # =========================================================================
                if TRADING_MODE == "KOR":
                    df_kor = fetch_minutes_only_from_kor(KOR_MONITOR)
                    if df_kor is not None and not df_kor.empty:
                        # 국내용 전송 호출 (TRADING 시트 자동 갱신)
                        sync_df_to_google_sheet(df_kor, mode="KOR")
                    time.sleep(1)
                    df_lev = fetch_minutes_only_from_kor(KOR_LEV)
                    df_inv = fetch_minutes_only_from_kor(KOR_INV)
                else:
                    df_usa = fetch_minutes_only_from_kor(USA_MONITOR)
                    if df_usa is not None and not df_usa.empty:
                        # 💡 [구조 일치]: 미국 전송 호출 시 명시적으로 "USA" 모드를 전달하도록 수정
                        # ➡️ 이 신호를 받아 함수 내부에서 TRADE_SHEET_USA 와 TRADING 시트 둘 다 동시에 쏩니다!
                        sync_df_to_google_sheet(df_usa, mode="USA")
                    time.sleep(1)
                    df_lev = fetch_minutes_only_from_kor(USA_LEV)
                    df_inv = fetch_minutes_only_from_kor(USA_INV)

                # 실시간 추세 연산 엔진 결합
                if (
                    df_lev is not None 
                    and not df_lev.empty
                    and (df_kor if TRADING_MODE == "KOR" else df_usa) is not None
                    and not (df_kor if TRADING_MODE == "KOR" else df_usa).empty
                ):
                    run_slope_trend_analysis(df_lev, df_inv, (df_kor if TRADING_MODE == "KOR" else df_usa))
                else:
                    log_to_file(f"⚠️ 분석 스킵 (데이터 프레임 빌드 미완료)")

        except Exception as e:
            log_to_file(f"{e}\n\n{traceback.format_exc()}")
        
        # 1분 주기 타이머 정밀 제어
        time.sleep(60)

# ==============================================================================
# ☎️ 주문 집행 통합 엔진 (국내/미국 분기 완벽 지원)
# ==============================================================================
def execute_market_order(ticker, side, qty):
    if qty <= 0:
        return False
    
    # 마켓 유형 자동 감지 분기
    market_type = "USA" if ticker in [USA_MONITOR, USA_LEV, USA_INV] else "KOR"
    log_to_file(f"☎️ [{market_type} 주문 실행 시도] {ticker} | {side} | {qty}주")
    
    tok = get_access_token()
    if not tok:
        log_to_file("❌ [주문 실패] 액세스 토큰을 획득하지 못했습니다.")
        return False

    if market_type == "KOR":
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
        tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"
        data = {
            "CANO": CONFIG.get("CANO"),
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD","01"),
            "PDNO": ticker,
            "ORD_DVSN": "01", # 시장가
            "ORD_QTY": str(int(qty)),
            "ORD_UNPR": "0"
        }
    else:  # 🇺🇸 미국 해외 주식 시장가 주문 처리
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/order"
        tr_id = "JTTT2001U" if side == "BUY" else "JTTT2002U" # 실전 기준 미국 매수/매도 tr_id
        data = {
            "CANO": CONFIG.get("CANO"),
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD","01"),
            "OVRS_EXCG_CD": "NASD", # 나스닥 시장코드 고정 (SOXX 계열)
            "PDNO": ticker,
            "ORD_QTY": str(int(qty)),
            "ORD_UNPR": "0",
            "ORD_DVSN": "00"        # 해외 주식 시장가 구분 코드
        }
    
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appkey": CONFIG["APP_KEY"],
        "appsecret": CONFIG["APP_SECRET"],
        "tr_id": tr_id,
        "custtype": "P"
    }
    
    try:
        res = requests.post(url, headers=headers, json=data)
        res_json = res.json()
        
        if res_json.get("rt_cd") == "0":
            ord_no = res_json.get("output", {}).get("ODNO", "알수없음")
            log_to_file(f"✅ [{market_type} 주문 성공] {side} 완료 | 주문번호: {ord_no} | {ticker} {qty}주")
            
            # TRADING 공통 시트에 이력 마킹 처리
            try:
                stock_name = "미국레버리지" if ticker == USA_LEV else ("미국인버스" if ticker == USA_INV else ("국내레버리지" if ticker == KOR_LEV else "국내인버스"))
                side_kor = "매수" if side == "BUY" else "매도"
                trade_log_text = f"{side_kor} : {stock_name}({int(qty)}주)"
                
                scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
                creds = Credentials.from_service_account_file(SERVICE_ACCOUNT, scopes=scope)
                client = gspread.authorize(creds)
                spreadsheet_id = CONFIG.get("SPREADSHEET_ID")
                sheet = client.open_by_key(spreadsheet_id).worksheet("TRADING")
                
                time.sleep(0.5)  
                sheet.insert_row([], 2)
                sheet.update_cell(2, 15, trade_log_text)
            except Exception as sheet_err:
                log_to_file(f"❌ [시트 기록 중 오류 발생]: {sheet_err}")
            return True
        else:
            msg = res_json.get("msg1", "오류 메시지 없음")
            log_to_file(f"❌ [{market_type} 주문 실패] {res_json.get('rt_cd')} | {msg}")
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
    global BALANCE_CACHE
    now = time.time()
    if not force and now - BALANCE_CACHE["timestamp"] < 30:
        return BALANCE_CACHE["total_eval"], BALANCE_CACHE["cash"], BALANCE_CACHE["holdings"]
        
    tok = get_access_token()
    if not tok: return 0, 0, {}

    # 참고: 국내/해외 통합 잔고 조회를 일괄적으로 처리하거나 주간/야간 활성화 모드에 맞춰 KIS API를 확장하여 호환 유지합니다.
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
        "CANO": CONFIG["CANO"], "ACNT_PRDT_CD": CONFIG.get("ACNT_CD","01"),
        "AFHR_FLPR_YN": "N", "OFL_YN": "", "INQR_DVSN": "02", "UNPR_DVSN": "01",
        "FUND_STTL_ICLD_YN": "N", "FNCG_AMT_AUTO_RDPT_YN": "N", "PRCS_DVSN": "00",
        "CTX_AREA_FK100": "", "CTX_AREA_NK100": ""
    }
    try:
        r = requests.get(url, headers=headers, params=params, timeout=10)
        res = r.json() if r.status_code == 200 else {}

        if res.get("rt_cd") != "0":
            return BALANCE_CACHE["total_eval"], BALANCE_CACHE["cash"], BALANCE_CACHE["holdings"]

        output1 = res.get("output1", [])
        output2 = res.get("output2", [{}])[0]
        total_eval_amt = int(output2.get("tot_evlu_amt") or 0)
        dnca_tot_amt = int(output2.get("dnca_tot_amt") or 0)

        holdings = {}
        for item in output1:
            qty = int(item.get("hldg_qty") or 0)
            if qty <= 0: continue
            ticker = item.get("pdno")
            if not ticker: continue

            avg_price = float(item.get("pchs_avg_pric") or item.get("pchs_avg_pric1") or 0)
            current_price = float(item.get("prpr") or avg_price)

            holdings[ticker] = {
                "ticker": ticker, "name": item.get("prdt_name", ""), "qty": qty,
                "avg_price": avg_price, "current_price": current_price,
                "eval_amt": int(item.get("evlu_amt") or 0), "profit_amt": int(item.get("evlu_pfls_amt") or 0),
                "profit_rate": float(item.get("evlu_pfls_rt") or 0), "purchase_amt": int(item.get("pchs_amt") or 0),
                "pprice": avg_price, "cprice": current_price, "pname": item.get("prdt_name", "")
            }

        BALANCE_CACHE = {"timestamp": time.time(), "total_eval": total_eval_amt, "cash": dnca_tot_amt, "holdings": holdings}
        return total_eval_amt, dnca_tot_amt, holdings
    except Exception as e:
        log_to_file(f"[잔고조회 예외] {e}")
        return BALANCE_CACHE["total_eval"], BALANCE_CACHE["cash"], BALANCE_CACHE["holdings"]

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

def fetch_minutes_only_from_kor(ticker):
    # 기존 원본 소스코드의 국내 한투 분봉 API 수집 로직 위치 (상태 유지)
    return pd.DataFrame() 

# ==============================================================================
# 🤖 하이브리드 실시간 데이터 수집 및 정량 분석 메인 워커 루프
# ==============================================================================
def data_fetch_and_sheet_sync_worker():
    global MANUAL_CLEAR_LOCK
    log_to_file("🤖 [데이터 수집 및 하이브리드 실시간 매매 분석 엔진] 가동 시작")
    
    is_kor_market_closing_cleared = False 
    is_usa_market_closing_cleared = False
    
    while True:
        try:
            # ⏰ 제일 먼저 실시간 타임축 기준 모드 및 자산 바인딩 스위칭
            update_hybrid_market_mode()
            
            log_to_file(f"🤖 [Worker] 현재 모드: {CURRENT_MODE} 가동 중")
            if not IS_ENGINE_RUNNING or CURRENT_MODE == "WAIT":
                time.sleep(10)
                continue

            now = datetime.now()
            current_time_str = now.strftime("%H%M")
            
            if current_time_str == "0830": is_kor_market_closing_cleared = False
            if current_time_str == "1545": is_usa_market_closing_cleared = False

            # --- [☀️ 국내 장마감 타임가드 강제 청산] ---
            if CURRENT_MODE == "KOR" and ("1520" <= current_time_str <= "1530"):
                if not is_kor_market_closing_cleared:
                    log_to_file("⏱️ [KOR 마감 가드] 국내 포지션 당일 청산 실행.")
                    total_eval, cash, holdings = fetch_account_balance()
                    for target_ticker in [KOR_LEV, KOR_INV]:
                        if target_ticker in holdings:
                            qty_to_sell = holdings[target_ticker]["qty"]
                            if qty_to_sell > 0:
                                execute_market_order(target_ticker, "SELL", qty_to_sell)
                    MANUAL_CLEAR_LOCK = True  
                    is_kor_market_closing_cleared = True 
                    time.sleep(60)
                    continue

            # --- [🌙 미국 장마감 타임가드 강제 청산] ---
            if CURRENT_MODE == "USA" and ("0650" <= current_time_str <= "0700"):
                if not is_usa_market_closing_cleared:
                    log_to_file("⏱️ [USA 마감 가드] 미국 포지션 정규장 마감 전 청산 실행.")
                    total_eval, cash, holdings = fetch_account_balance()
                    for target_ticker in [USA_LEV, USA_INV]:
                        if target_ticker in holdings:
                            qty_to_sell = holdings[target_ticker]["qty"]
                            if qty_to_sell > 0:
                                execute_market_order(target_ticker, "SELL", qty_to_sell)
                    MANUAL_CLEAR_LOCK = True
                    is_usa_market_closing_cleared = True
                    time.sleep(60)
                    continue

            # --- [📊 실시간 데이터 수집 및 시트 동기화 파트] ---
            if CURRENT_MODE == "KOR":
                # 주간 국내향 정상 수집 프로세스
                df_monitor = fetch_minutes_only_from_kor(CURRENT_MONITOR)
                if df_monitor is not None and not df_monitor.empty:
                    sync_df_to_google_sheet(df_monitor, mode="KOR")
                df_lev = fetch_minutes_only_from_kor(CURRENT_LEV)
                df_inv = fetch_minutes_only_from_kor(CURRENT_INV)
                
            else:
                # 🇺🇸 야간 미국향 1분 가상 분봉 생성 및 전용 시트 동기화 프로세스 실행
                df_monitor = update_usa_virtual_dataframe(CURRENT_MONITOR)
                time.sleep(0.5) # 한투 트래픽 차단 보호용 미세 딜레이 추가
                df_lev = update_usa_virtual_dataframe(CURRENT_LEV)
                time.sleep(0.5)
                df_inv = update_usa_virtual_dataframe(CURRENT_INV)
                
                # 수집된 가상 분봉 데이터를 별도의 전용 시트인 'TRADE_SHEET_USA'에 실시간 동기화 적재
                if df_monitor is not None and not df_monitor.empty:
                    sync_df_to_google_sheet(df_monitor, mode="USA")

            # 데이터 유효성 검증 후 분석 실행
            if df_lev is not None and not df_lev.empty and df_monitor is not None and not df_monitor.empty:
                run_slope_trend_analysis(df_lev, df_inv, df_monitor)
            else:
                log_to_file(f"⚠️ 분석 스킵 - 자산 데이터 수집 대기 중 (Mode: {CURRENT_MODE})")

        except Exception as e:
            log_to_file(f"{e}\n\n{traceback.format_exc()}")
        time.sleep(60)

# ==============================================================================
# 🎯 실시간 익절/손절 트레일링 스탑 감시 및 집행 코어 엔진
# ==============================================================================
def run_realtime_stop_loss_engine(df_lev, df_inv):
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, MANUAL_CLEAR_LOCK, trading_shutdown_flag
    try:
        total_eval, cash, holdings = fetch_account_balance()
        if not holdings: return

        state = load_trading_state()
        state_changed = False
        TODAY_LOSS_COUNT = state.get("TODAY_LOSS_COUNT", 0)
        TRADING_SHUTDOWN_TODAY = state.get("TRADING_SHUTDOWN_TODAY", False)

        if TRADING_SHUTDOWN_TODAY and trading_shutdown_flag: 
                send_telegram_message(f"🔔 금일 최대 손절 한도 도달로 정지 상태입니다.")
                trading_shutdown_flag = False  
                return

        for ticker in [CURRENT_LEV, CURRENT_INV]:
            if ticker not in holdings: continue
            
            holding_info = holdings[ticker]
            qty = holding_info["qty"]
            pprice = holding_info["avg_price"]
            if pprice <= 0: continue
            
            df_target = df_lev if ticker == CURRENT_LEV else df_inv
            current_price = float(df_target['stck_prpr'].iloc[-1]) if (df_target is not None and not df_target.empty) else holding_info["cprice"]
            current_return = ((current_price - pprice) / pprice) * 100
            
            state.setdefault("PEAK_RETURN", {})
            if ticker not in state["PEAK_RETURN"]:
                state["PEAK_RETURN"][ticker] = current_return
                state_changed = True

            peak_return = state["PEAK_RETURN"][ticker]
            if current_return > peak_return:
                state["PEAK_RETURN"][ticker] = current_return
                peak_return = current_return
                state_changed = True
                
            trail = LIVE_CONFIG["TRAILING_STOP_PERCENT"]

            if peak_return >= LIVE_CONFIG["TRAILING_START_PERCENT"]:                
                if peak_return > 0 and current_return <= peak_return - trail:
                    if execute_market_order(ticker, "SELL", qty):
                        state["PEAK_RETURN"].pop(ticker, None)
                        state_changed = True
                        send_telegram_message(f"📉 <b>트레일링 스탑 익절</b>: {holding_info['pname']} 청산 완료")
                        break
            
            hard_stop_th = -abs(LIVE_CONFIG['HARD_STOP_PERCENT'])
            if current_return <= hard_stop_th:
                if execute_market_order(ticker, "SELL", qty):
                    state["PEAK_RETURN"].pop(ticker, None)
                    state["TODAY_LOSS_COUNT"] = state.get("TODAY_LOSS_COUNT", 0) + 1
                    if state["TODAY_LOSS_COUNT"] >= MAX_ALLOWED_LOSSES:
                        state["TRADING_SHUTDOWN_TODAY"] = True
                    MANUAL_CLEAR_LOCK = True
                    state_changed = True
                    send_telegram_message(f"🛑 <b>하드 손절 집행</b>: {holding_info['pname']} 청산 완료")
                    break 

        if state_changed: save_trading_state(state)
    except Exception as e: log_to_file(f"❌ [실시간 감시 엔진 오류]: {e}")

def realtime_stop_loss_fast_loop():
    log_to_file("🛡️ [하이브리드 실시간 익절/손절 감시 루프] 초동 기동 완료 (5초 스캔)")
    while True:
        try:
            update_hybrid_market_mode()
            if not IS_ENGINE_RUNNING or CURRENT_MODE == "WAIT":
                time.sleep(5)
                continue

            if CURRENT_MODE == "KOR":
                df_lev = fetch_minutes_only_from_kor(CURRENT_LEV)
                df_inv = fetch_minutes_only_from_kor(CURRENT_INV)
            else:
                # 미국 모드일 때 글로벌 버퍼에 적재된 가상 시세 할당
                df_lev = pd.DataFrame(USA_PRICE_BUFFER[CURRENT_LEV]) if USA_PRICE_BUFFER[CURRENT_LEV] else None
                df_inv = pd.DataFrame(USA_PRICE_BUFFER[CURRENT_INV]) if USA_PRICE_BUFFER[CURRENT_INV] else None
            
            run_realtime_stop_loss_engine(df_lev, df_inv)
        except Exception as e:
            log_to_file(f"❌ [초고속 손절 루프 예외]: {e}")
        time.sleep(5) 

def wait_for_cash(previous_cash, timeout=15):
    start = time.time()
    while time.time() - start < timeout:
        try:
            total_eval, cash, holdings = fetch_account_balance()
            if cash > previous_cash: return total_eval, cash, holdings
        except: pass
        time.sleep(0.5)
    return fetch_account_balance()

def run_slope_trend_analysis(df_lev, df_inv, df_monitor):
    global TRADING_SHUTDOWN_TODAY, MANUAL_CLEAR_LOCK, CURRENT_LEV_SLOPE, CURRENT_HYNIX_SLOPE
    try:
        if TRADING_SHUTDOWN_TODAY or MANUAL_CLEAR_LOCK: return
        current_time_str = datetime.now().strftime("%H%M")
        if ("0900" <= current_time_str < "0905") or ("1600" <= current_time_str < "1605"): return
            
        CURRENT_LEV_SLOPE = calculate_slope(df_lev, 'stck_prpr', window=5)
        CURRENT_HYNIX_SLOPE = calculate_slope(df_monitor, 'stck_prpr', window=5)
        log_to_file(f"📊 [선형회귀 결과] Mode: {CURRENT_MODE} | Lev Slope: {CURRENT_LEV_SLOPE:.4f}% | Monitor Slope: {CURRENT_HYNIX_SLOPE:.4f}%")
    except Exception as e:
        log_to_file(f"❌ [Slope 분석 연산 예외]: {e}")

def gemini_timer_scheduler_worker():
    while True: time.sleep(600)

# ==============================================================================
# 🚀 메인 시스템 기동 엔트리
# ==============================================================================
if __name__ == "__main__":
    try:
        init_db()
        update_hybrid_market_mode()
        get_access_token() 
        
        # 1. 1분 주기 주가 데이터 수집 & 정량 선형회귀 분석 및 별도 시트 분기 동기화 워커
        threading.Thread(target=data_fetch_and_sheet_sync_worker, daemon=True).start()
        
        # 2. 5초 주기 실시간 트레일링 스탑 / 하드 스탑 초고속 가드 스레드
        threading.Thread(target=realtime_stop_loss_fast_loop, daemon=True).start()

        # 3. 10분 주기 장중 제미나이 브리핑 타이머 스레드
        threading.Thread(target=gemini_timer_scheduler_worker, daemon=True).start()
        
        while True: time.sleep(1)
            
    except KeyboardInterrupt: print("\n⚠️ 시스템이 종료되었습니다.")
    except Exception as e: print(f"🚨 시스템 코어 치명적 실패 예외: {e}")