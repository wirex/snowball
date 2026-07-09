# -*- coding: utf-8 -*-
# server.py
# v9.0.1 (120MA 추세 스위칭 및 무한 재매수 방지 락 탑재 최종 버전)
VERSION ="v9.0.1"
import os
import sys
import time
import json
import requests
import threading
import sqlite3  # SQLite3 모듈 명시적 추가
import pandas as pd
import gspread
import re

from google.api_core.exceptions import GoogleAPIError
from google.oauth2.service_account import Credentials
from google import genai  # 신형 google.genai 패키지 유지
from datetime import datetime, timedelta, timezone

# 데이터가 쌓이지 않고 즉시 출력되도록 라인 버퍼링 해제 (실시간 로그 모니터링용)
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

print("Starting Enhanced WaveEngine (Gemini + 120MA Filter + Safe Sell)...")

# --- [시스템 상수 경로 정의] ---
CONFIG_PATH = '/Users/wirex/src/trading/config.json'
STATE_PATH = '/Users/wirex/src/trading/trading_state.json'
LOG_FILE = "/Users/wirex/src/trading/server.log"
SERVICE_ACCOUNT = "/Users/wirex/src/trading/service_account.json"
DB_PATH = '/Users/wirex/src/trading/trading_history.db'  # 매매 이력이 영구 저장되는 SQLite DB

ALREADY_NOTIFIED_TARGET = False # 목표가 임박 알림 도배 방지 플래그

# --- [🎯 모니터링 및 매매 타겟 종목 정의] ---
KOR_MONITOR = "000660"          # 선행 지표 역할을 하는 SK하이닉스 종목 코드
KOR_MONITOR_NAME = "(SK하이닉스)"

# 매매하실 타겟에 따라 아래 둘 중 하나만 주석을 해제하여 사용하세요.
KOR_LEV = "069500"            # 타겟 1: KODEX 200 (현재 기본값)
# KOR_LEV = "122630"          # 타겟 2: KODEX 레버리지 
KOR_LEV_NAME = "(KODEX 200 계열)"

# 기존 인버스 변수는 구조 유지를 위해 KODEX 인버스
KOR_INV = "114800"            
KOR_INV_NAME = "(KODEX 인버스)"

# --- [실시간 관리용 글로벌 변수] ---
TODAY_LOSS_COUNT = 0
ENTRY_TIME = 0.0              # 매수 진입 시점의 타임스탬프 (시간 기반 청산용)
TRIGGER_TOUCHED = False       # 익절 기준선(Trigger) 터치 여부 플래그
MAX_HOLDING_MINUTES = 30      # 횡보장 방어용 최대 주식 보유 시간 (30분 지나면 자동 매도)
# --- [글로벌 플래그 및 시간 관리 변수] ---
ALREADY_NOTIFIED_TARGET = False 
LAST_TREND_SWITCH_TIME = 0.0    # 🌟 [추가] 120MA/추세 전환이 발생한 마지막 timestamp 기록용
PREV_TREND_DIRECTION = "neutral" # 🌟 [추가] 이전 루프의 추세를 추적하여 전환 여부를 판별하기 위함

# --- [🔄 LLM 엔진 대응을 위한 실시간 매개변수 구조 구조 변경] ---
LIVE_CONFIG = {
    'MARKET_STATE': 'RANGE',          
    'TREND_DIRECTION': 'neutral',
    'CONFIDENCE_SCORE': 0.5,
    'SUMMARY': '초기화 상태',
    'TRIGGER_PERCENT': 2.0,
    'TRAILING_STOP_PERCENT': 1.5,
    'HARD_STOP_PERCENT': 2.0,          # 🌟 [수정] 0.98 대신 퍼센트(%) 단위로 변경 (2.0 = -2% 손절)
    'MA120_LEV': 0.0,
    'PREV_PRICE_LEV': 0.0
}

# 패턴 해제 시 복귀할 기본 베이스라인 설정값
BASELINE_CONFIG = {
    'TRIGGER_PERCENT': 2.0,
    'TRAILING_STOP_PERCENT': 1.5,
    'HARD_STOP_PERCENT': 2.0           # 🌟 [수정] 기본값 2% 허용 손실 낙폭
}

TODAY_BUY_COUNT = 0
TODAY_SELL_COUNT = 0
LAST_TRADE_DATE = datetime.now().strftime("%Y%m%d")
# 전역 변수 추가 (최상단 글로벌 변수 부분)
LAST_EXIT_TIME = 0.0   # 마지막 청산 시각
spreadsheet = None
IS_MANUAL_TRAILING = False        # ←←← 이 줄 추가!!!

# ==============================================================================
# 💾 SQLite3 데이터베이스 적재 인터페이스 내부 로직
# ==============================================================================
def init_db():
    """데이터베이스 초기화"""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        # 🌟 테이블명을 trade_history로 매칭하고 컬럼 구조를 함수와 일치시킵니다.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS trade_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                ticker TEXT,
                side TEXT,
                qty INTEGER,
                price REAL,
                pattern TEXT,
                is_simulation INTEGER
            )
        ''')
        conn.commit()
        conn.close()
        log_to_file("🟢 [SQLite DB] 매매 이력 데이터베이스 초기화 및 테이블 검증 완료.")
    except Exception as e:
        log_to_file(f"❌ [SQLite DB 초기화 실패]: {e}")

def log_trade_to_db(ticker, side, qty, price, pattern, is_sim):
    """주문 집행 성공 시 영구 히스토리 데이터베이스에 거래 내용 기입"""
    try:
        # 데이터가 안전하지 않게 들어올 경우를 대비한 방어적 캐스팅
        safe_qty = int(qty) if qty is not None else 0
        safe_price = float(price) if price is not None else 0.0
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # 🎯 [수정 완료] VALUES 뒤에 있던 불필요한 괄호 '('를 지우고 정배열로 수정했습니다.
        cursor.execute("""
            INSERT INTO trade_history (timestamp, ticker, side, qty, price, pattern, is_simulation)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (timestamp, ticker, side, safe_qty, safe_price, pattern, 1 if is_sim else 0))
        
        conn.commit()
        conn.close()
        log_to_file(f"💾 [SQLite DB 저장 성공] {side} | {ticker} | {safe_qty}주 | {safe_price:,.0f}원")
    except Exception as e:
        # 터미널 창에서도 즉시 확인할 수 있도록 print도 함께 추가하는 것을 권장합니다.
        print(f"❌ [SQLite DB 저장 실패]: {e}")
        log_to_file(f"❌ [SQLite DB 저장 실패]: {e}")

def reset_daily_trade_counter():
    """날짜(일자) 변경 감지 시 하루 매매 카운터들을 0으로 리셋"""
    global LAST_TRADE_DATE, TODAY_BUY_COUNT, TODAY_SELL_COUNT, TODAY_LOSS_COUNT
    today = datetime.now().strftime("%Y%m%d")
    if today != LAST_TRADE_DATE:
        LAST_TRADE_DATE = today
        TODAY_BUY_COUNT = 0
        TODAY_SELL_COUNT = 0
        TODAY_LOSS_COUNT = 0
        log_to_file("📅 날짜 변경 감지 → 일일 카운터 초기화")

# ==============================================================================
# 🔍 로컬 config.json 로더
# ==============================================================================
def load_config():
    """로컬 경로에서 한투 API 키 등이 담긴 config.json 파일 로드"""
    search_paths = [CONFIG_PATH, 'config.json']
    for path in search_paths:
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if data.get('URL_BASE'):
                        print(f"🟢 [성공] 로컬 설정 파일 로드 완료: {path}")
                        return data
            except Exception as e:
                print(f"⚠️ 파일 읽기 실패: {path}, 에러: {e}")
    raise FileNotFoundError("❌ URL_BASE가 포함된 올바른 config.json을 찾을 수 없습니다!")

CONFIG = load_config()
ACCESS_TOKEN = ""
TOKEN_EXPIRE_TIME = 0
TOKEN_LOCK = threading.Lock()
READY_FOR_TRADING = False

# 제미나이 AI 클라이언트 인증 처리
if CONFIG.get("GEMINI_API_KEY"):
    ai_client = genai.Client(api_key=CONFIG.get("GEMINI_API_KEY"))
    print("🟢 [Gemini AI] 신형 API 인증 설정 완료.")
else:
    print("⚠️ [Gemini AI] API_KEY가 config.json에 누락되었습니다.")

# 고도화된 API 인증 엔진 (Lock 보호 및 초기화 안전장치)
def get_access_token():
    """한국투자증권 OAuth2 API 접근 토큰(Access Token) 발급 및 만료 시간 관리 수동 제어"""
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME, READY_FOR_TRADING
    if ACCESS_TOKEN and time.time() < TOKEN_EXPIRE_TIME - 600:
        READY_FOR_TRADING = True
        return ACCESS_TOKEN
    
    with TOKEN_LOCK: # 스레드 중복 요청 방지 락
        if ACCESS_TOKEN and time.time() < TOKEN_EXPIRE_TIME - 600:
            READY_FOR_TRADING = True
            return ACCESS_TOKEN
            
        url = f"{CONFIG.get('URL_BASE')}/oauth2/tokenP"
        body = {
            "grant_type": "client_credentials",
            "appkey": CONFIG.get("APP_KEY"),
            "appsecret": CONFIG.get("APP_SECRET")
        }
        try:
            res = requests.post(url, json=body, timeout=5)
            if res.status_code == 200:
                result = res.json()
                ACCESS_TOKEN = result["access_token"]
                TOKEN_EXPIRE_TIME = time.time() + int(result.get("expires_in", 86400))
                READY_FOR_TRADING = True
                log_to_file("🟢 [토큰 발급 성공] 시스템 준비 완료")
                return ACCESS_TOKEN
            elif res.status_code == 403:
                log_to_file("⚠️ [속도 제한 감지] 토큰 요청 대기 중...")
                time.sleep(10)
                return None
        except Exception as e:
            log_to_file(f"❌ [토큰 발급 예외]: {e}")
        return None

def sync_initial_balance_on_start():
    """프로그램 시작 시, 한투 실제 계좌 내부의 레버리지/인버스 잔고 상황을 원격 조회하여 프로그램 전역 상태와 강제 동기화"""
    global POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE
    log_to_file("🔄 [시스템 시작] 한국투자증권 실제 계좌 잔고 동기화 시도...")
    
    try:
        lev_qty = get_actual_hold_qty(KOR_LEV)
        inv_qty = get_actual_hold_qty(KOR_INV)
        
        if lev_qty > 0:
            current_lev_price = get_current_price_kor(KOR_LEV)
            POSITION = "KOR_LEV"
            QUANTITY = int(lev_qty)
            
            # 💡 [보정] json 파일에서 이미 불러온 평단가(BUY_PRICE)가 있다면 그것을 최우선으로 존중합니다.
            if BUY_PRICE <= 0:
                BUY_PRICE = current_lev_price if current_lev_price else 0
            
            # 최고가도 현재 json에 적힌 평단가나 현재가 중 최댓값으로 안전하게 세팅
            PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE, (current_lev_price if current_lev_price else 0))
            log_to_file(f"✅ [동기화 성공] 실제 레버리지 잔고 감지: {QUANTITY}주 보유 중 (지정 평단가: {BUY_PRICE:,.0f}원)")
        elif inv_qty > 0:
            current_inv_price = get_current_price_kor(KOR_INV)
            POSITION = "KOR_INV"
            QUANTITY = int(inv_qty)
            if BUY_PRICE <= 0:
                BUY_PRICE = current_inv_price if current_inv_price else 0
            PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE, (current_inv_price if current_inv_price else 0))
            log_to_file(f"✅ [동기화 성공] 실제 인버스 잔고 감지: {QUANTITY}주 보유 중 (지정 평단가: {BUY_PRICE:,.0f}원)")
        else:
            POSITION = "CASH"
            QUANTITY = 0
            BUY_PRICE = 0
            PEAK_PRICE = 0
            log_to_file("✅ 실제 보유 주식 없음 확인 (CASH 현금 상태로 깨끗하게 시작)")
            
        # 복구된 상태를 상태 파일(trading_state.json)에 즉시 저장
        save_state_all()
        log_to_file(f"✅ 동기화 완료: 포지션={POSITION}, 수량={QUANTITY}")
    except Exception as e:
        log_to_file(f"❌ 초기 잔고 동기화 실패: {e}")

# ==============================================================================
# 🧠 듀얼 자산 실시간 분봉 빌더 엔진
# ==============================================================================
def data_fetch_and_sheet_sync_worker():
    """1분 주기로 하이닉스 분봉 데이터를 수집하고 구글 시트에 업데이트하는 독립 스레드"""
    log_to_file("🤖 [데이터/시트 동기화 스레드] 가동 시작")
    while True:
        try:
            # 🌟 READY_FOR_TRADING 체크를 제거하고 fetch 함수 내부에서 토큰을 체크하도록 변경
            df = fetch_minutes_only_from_kor(KOR_MONITOR)
            if df is not None and not df.empty:
                sync_df_to_google_sheet(df)
            
            time.sleep(1) # API 부하 방지용 짧은 갭
            
            # 🌟 [추가] 2. KODEX 200(KOR_LEV) 분봉 데이터 수집 및 실시간 120MA 연산
            df_lev = fetch_minutes_only_from_kor(KOR_LEV)
            if df_lev is not None and not df_lev.empty and len(df_lev) >= 120:
                # 최신 120개 분봉의 종가 평균 연산
                ma120 = df_lev['stck_prpr'].rolling(window=120).mean().iloc[-1]
                prev_close = df_lev['stck_prpr'].iloc[-2] # 직전 봉 종가 (크로스오버 판정용)
                
                LIVE_CONFIG["MA120_LEV"] = float(ma120)
                LIVE_CONFIG["PREV_PRICE_LEV"] = float(prev_close)

        except Exception as e:
            log_to_file(f"⚠️ [데이터 수집/120MA 스레드 에러]: {e}")
        time.sleep(60)

# ==============================================================================
# 🧠 듀얼 자산 실시간 비교 연산 분류 엔진
# ==============================================================================
def fetch_minutes_only_from_kor(ticker):
    """당일 장중 실시간 데이터 누수 파손 없이 과거 포함 연속 '5일치 분봉(약 2000개 마디 배열)'을 완벽 청크 페이징 기법으로 한투 API에서 전량 쓸어 담아오는 퀀트 로더 함수"""
    tok = get_access_token()
    if not tok: return pd.DataFrame()

    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice"
    headers = {
        "content-type": "application/json", "authorization": f"Bearer {tok}",
        "appKey": CONFIG["APP_KEY"], "appSecret": CONFIG["APP_SECRET"],
        "tr_id": "FHKST03010230", "custtype": "P"
    }

    # 5일 전 날짜 계산
    target_days_ago = (datetime.now() - timedelta(days=5)).strftime("%Y%m%d")
    current_search_date = datetime.now().strftime("%Y%m%d")
    
    # 💡 [보정] 153000 고정을 해제하고, 현재 시각 기준(장중이면 현재 시간, 장후면 153000)으로 세팅
    now_time = datetime.now().strftime("%H%M%S")
    current_search_time = now_time if now_time < "153000" else "153000" # 정규장 마감시간 안전 보정 패치
    
    all_outputs = []

    try:
        for loop in range(30): # 최대 30번 백페이징 조회
            params = {
                "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker,
                "FID_INPUT_DATE_1": current_search_date, "FID_INPUT_HOUR_1": current_search_time,
                "FID_PW_DATA_INCU_YN": "Y", "FID_FAKE_TICK_INCU_YN": "N"
            }
            res_json = requests.get(url, headers=headers, params=params, timeout=10).json()
            if res_json.get("rt_cd") != "0": break
            output2 = res_json.get("output2", [])
            if not output2: break
            all_outputs.extend(output2)

            if len(all_outputs) >= 2000:
                break

            last = output2[-1]
            current_search_date = last["stck_bsop_date"]
            current_search_time = last["stck_cntg_hour"]
            
            if current_search_date < target_days_ago: break
            time.sleep(0.05)

        if not all_outputs: return pd.DataFrame()
        
        # 중복 분봉 틱 제거 및 시간 프레임 정순 정렬 데이터프레임 빌드
        df = pd.DataFrame(all_outputs).drop_duplicates(subset=["stck_bsop_date", "stck_cntg_hour"])
        df.sort_values(["stck_bsop_date", "stck_cntg_hour"], inplace=True)
        df.reset_index(drop=True, inplace=True)
        
        for col in ["stck_prpr", "stck_oprc", "stck_hgpr", "stck_lwpr", "cntg_vol"]:
            if col in df.columns: df[col] = pd.to_numeric(df[col])
            
        return df
    except Exception as e:
        log_to_file(f"❌ 분봉 데이터 수집 오류: {e}")
        return pd.DataFrame()
        
def sync_df_to_google_sheet(df):
    """수집 완료 데이터프레임을 원격 구글 스프레드시트 워크시트('TRADE_SHEET') 셀 공간에 초기화 클리어 후 전체 업로드 대입 기입"""
    global spreadsheet
    if spreadsheet is None or df is None or df.empty: return
    try:
        tsheet = spreadsheet.worksheet("TRADE_SHEET")
        tsheet.clear()
        # 데이터 유실 및 범위 매칭 에러 방지를 위해 컬럼명과 밸류값을 안전하게 적재
        data_to_sync = [df.columns.tolist()] + df.fillna("").values.tolist()
        tsheet.update(data_to_sync, "A1")
    except Exception as e:
        log_to_file(f"❌ [구글 시트 동기화 에러]: {e}")

def fetch_and_prepare_sheet_data_kor():
    """
    [기능 분리 1] 구글 시트에서 데이터를 가져와 AI 프롬프트에 필요한 형태로 전처리합니다.
    구글 시트 접근 제한이 제미나이보다 널널하므로 필요 시 이 함수만 독립적으로 자주 호출할 수 있습니다.
    """
    global spreadsheet
    if spreadsheet is None:
        load_config_from_google_sheet()
    
    sheet_data = spreadsheet.worksheet("TRADE_SHEET").get_all_values()
    if len(sheet_data) <= 1: 
        return None
        
    df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
    df['stck_prpr'] = pd.to_numeric(df['stck_prpr'])
    
    return df

def fetch_and_prepare_sheet_data_usa():
    if spreadsheet is None:
        load_config_from_google_sheet()
    
    # 1. 시트 데이터 가져오기 (오타 수정 반영)
    sheet_data = spreadsheet.worksheet("FINANCE").get_all_values() 
    if len(sheet_data) <= 1: 
        log_to_file("⚠️ [경고] FINANCE 시트에 데이터가 없거나 헤더만 존재합니다.")
        return None
        
    # 2. 데이터프레임 생성 및 컬럼명 공백 제거
    df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
    df.columns = df.columns.str.strip()
    
    # 3. 실제 시트의 컬럼명인 '현재가'가 있는지 확인
    if '현재가' not in df.columns:
        log_to_file(f"❌ [오류] FINANCE 시트에서 '현재가' 컬럼을 찾을 수 없습니다. 현재 컬럼: {list(df.columns)}")
        return None
        
    try:
        # 콤마(,)가 포함되어 있을 수 있으므로 제거 후 숫자로 변환
        df['현재가'] = df['현재가'].str.replace(',', '')
        df['현재가'] = pd.to_numeric(df['현재가'], errors='coerce')
        
        # 제미나이가 복잡한 데이터를 다 읽으면 토큰을 낭비하므로 
        # 주요 컬럼(종목명, 티커, 현재가, 전일종가)만 필터링해서 리턴
        available_cols = [col for col in ['종목명', '티커', '현재가', '전일종가'] if col in df.columns]
        df = df[available_cols]
        
        return df
        
    except Exception as e:
        log_to_file(f"❌ [fetch_and_prepare_sheet_data_usa 오류]: {e}")
        return None

# def fetch_and_prepare_sheet_data_news():
#     if spreadsheet is None:
#         load_config_from_google_sheet()
    
#     # 1. 시트 데이터 가져오기 (오타 수정 반영)
#     sheet_data = spreadsheet.worksheet("NEWS").get_all_values() 
#     if len(sheet_data) <= 1: 
#         log_to_file("⚠️ [경고] NEWS 시트에 데이터가 없거나 헤더만 존재합니다.")
#         return None
        
#     # 2. 데이터프레임 생성 및 컬럼명 공백 제거
#     df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
#     df.columns = df.columns.str.strip()
    
#     # 3. 실제 시트의 컬럼명인 '현재가'가 있는지 확인
#     if '뉴스' not in df.columns:
#         log_to_file(f"❌ [오류] NEWS 시트에서 '뉴스' 컬럼을 찾을 수 없습니다. 현재 컬럼: {list(df.columns)}")
#         return None
        
#     try:
#         # 콤마(,)가 포함되어 있을 수 있으므로 제거 후 숫자로 변환
#         df['뉴스'] = df['뉴스'].str.replace(',', '')
#         df['뉴스'] = pd.to_numeric(df['뉴스'], errors='coerce')
        
#         # 제미나이가 복잡한 데이터를 다 읽으면 토큰을 낭비하므로 
#         # 주요 컬럼(종목명, 티커, 현재가, 전일종가)만 필터링해서 리턴
#         available_cols = [col for col in ['날짜', '뉴스'] if col in df.columns]
#         df = df[available_cols]
        
#         return df
        
#     except Exception as e:
#         log_to_file(f"❌ [fetch_and_prepare_sheet_data_news 오류]: {e}")
#         return None
def fetch_and_prepare_sheet_data_news():
    if spreadsheet is None:
        load_config_from_google_sheet()
    
    try:
        # 1. 시트 데이터 가져오기
        sheet_data = spreadsheet.worksheet("NEWS").get_all_values() 
        if len(sheet_data) <= 1: 
            log_to_file("⚠️ [경고] NEWS 시트에 데이터가 없거나 헤더만 존재합니다.")
            return None
            
        # 2. 데이터프레임 생성 및 컬럼명 공백 제거
        df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
        df.columns = df.columns.str.strip()
        
        # 3. 실제 시트의 필수 컬럼인 '뉴스'가 있는지 확인
        if '뉴스' not in df.columns:
            log_to_file(f"❌ [오류] NEWS 시트에서 '뉴스' 컬럼을 찾을 수 없습니다. 현재 컬럼: {list(df.columns)}")
            return None
            
        # 🌟 [수정] 무한히 늘어나는 뉴스를 방지하기 위해 상위(최신) 20개 행만 도려냅니다.
        # (만약 최신 뉴스가 시트 맨 아래에 쌓이는 구조라면 head(20) 대신 tail(20)을 사용하세요)
        df = df.head(30)
        
        # 🌟 [보완] 주식용 숫자 변환 연산(콤마 제거 및 to_numeric)을 걷어내고 
        # 뉴스 텍스트가 잘리지 않도록 문자열(String) 타입으로 깔끔하게 정리합니다.
        df['뉴스'] = df['뉴스'].astype(str).str.strip()
        
        # '날짜'나 '제목' 등 시트에 존재하는 유용한 텍스트 컬럼이 있다면 함께 가져옵니다.
        available_cols = [col for col in ['날짜', '제목', '뉴스', 'content'] if col in df.columns]
        df = df[available_cols]
        
        return df
        
    except Exception as e:
        log_to_file(f"❌ [fetch_and_prepare_sheet_data_news 오류]: {e}")
        return None
    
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
        "=================================================\n\n"        
        
        "=================================================\n"
        "[분석 지시사항] - MARKET_STATE 분류\n"
        "1. MARKET_STATE: STRONG_TREND_UP, TREND_UP, RANGE, BREAKOUT, REVERSAL, TREND_DOWN, STRONG_TREND_DOWN, HIGH_VOLATILITY, LOW_VOLATILITY 중 택1\n"
        "2. TREND_DIRECTION: 반드시 'bullish' (상승 우세), 'bearish' (하락 우세), 'neutral' (횡보) 중 하나 기재\n"
        "3. CONFIDENCE_SCORE: 최종 확신 수준을 '0.00 ~ 1.00' 사이의 실수값으로 표기 (0.80 이상 시 강력한 추세 트리거)\n"
        "4. SUMMARY: 시장 상황과 주의점을 분석한 친근한 한국어 경어체 요약 문장\n"
        "5. TRIGGER_PERCENT: 추적 익절 가동 진입선 레벨 (0.80 ~ 3.50)\n"
        "6. TRAILING_STOP_PERCENT: 최고점 대비 허용 낙폭 버퍼 (0.50 ~ 2.50)\n"
        "7. HARD_STOP_PERCENT: 평단 대비 허용 절대 강제 손절 % 수치 (1.0 ~ 4.0 사이의 양수값 입력, 예시: 2.0 기입 시 -2% 손절선 생성)\n"
        "=================================================\n"

        "[추가 지침: 시장 상태(MARKET_STATE) 및 확신도에 따른 파라미터 조절 규칙]\n"
            "1. 대전제: MARKET_STATE (시장 상태) 기준 설정\n"
            "  A. 'BULLISH'(상승) 또는 'BEARISH'(하락) 같은 강한 추세장일 때:\n"
            "     - 기본적으로 수익을 길게 가져가는 추세 매매를 적용한다.\n"
            "     - TRIGGER_PERCENT: 1.5% ~ 2.5% 사이로 제안하라.\n"
            "     - TRAILING_STOP_PERCENT: 1.0% ~ 1.5% 사이로 넉넉하게 잡으라.\n"
            "     - HARD_STOP_PERCENT: 2.0 ~ 3.0 %사이 (-3.0% ~ -.0% 손절선)\n\n"
            "  B. 'RANGE' (박스권/횡보장) 일 때:\n"
            "     - 반드시 짧게 치고 빠지는 '게릴라 매매 모드'를 적용한다.\n"
            "     - TRIGGER_PERCENT: 0.40% ~ 0.60% 사이로 극단적으로 낮추라. (짧은 반등에 익절 스위치 작동)\n"
            "     - TRAILING_STOP_PERCENT: 0.30% ~ 0.40% 사이로 바짝 좁히라. (조금만 꺾여도 바로 익절)\n"
            "     - HARD_STOP_PERCENT: 1.0 (-1.0% 손절선으로 바짝 올려 박스권 이탈 시 칼손절)\n\n"
            "2. 소전제: CONFIDENCE_SCORE (확신도)에 따른 미세 조정\n"
            "  위 1번에서 결정된 기본 범위를 바탕으로, 확신도 점수에 따라 최종 수치를 튜닝한다.\n"
            "  - 확신도가 0.85 이상으로 매우 높다면: 각 상태(추세/박스권)에서 허용하는 가장 공격적인 수치(TRIGGER는 범위 내 최고치, 손절선은 넉넉하게)를 선택하라.\n"
            "  - 확신도가 0.70 ~ 0.80 사이로 진입 신호치고는 다소 애매하다면: 추세장(BULLISH/BEARISH)이라 할지라도 리스크 관리를 위해 TRIGGER_PERCENT를 범위 내 최하단(예: 1.0%~1.2%)으로 낮추고, HARD_STOP_PERCENT 평소보다 낮춰서 타이트하게 방어하라.\n"

        "[출력 규칙] - 반드시 준수\n"
        "- 반드시 마크다운 코드 블록(```json ... ```)을 사용하여 JSON 데이터만 출력하십시오.\n"
        "- SUMMARY는 시장 상황과 주의점을 친근한 한국어 경어체로 요약해 주세요.\n"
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
# 📥 제미나이 JSON 응답 파싱 및 실시간 가중치 적재 자동화 로직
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

        LIVE_CONFIG["MARKET_STATE"] = parsed_ai.get("MARKET_STATE", "RANGE")
        LIVE_CONFIG["TREND_DIRECTION"] = parsed_ai.get("TREND_DIRECTION", "neutral").lower()
        LIVE_CONFIG["CONFIDENCE_SCORE"] = float(parsed_ai.get("CONFIDENCE_SCORE", 0.5))
        LIVE_CONFIG["SUMMARY"] = parsed_ai.get("SUMMARY", "")
        
        trigger = max(0.40, float(parsed_ai.get("TRIGGER_PERCENT", 2.0)))
        trailing = max(0.30, float(parsed_ai.get("TRAILING_STOP_PERCENT", 1.5)))
        hard_stop_pct = float(parsed_ai.get("HARD_STOP_PERCENT", 2.0)) # 🌟 [수정] % 수치 직접 수집

        BASELINE_CONFIG["TRIGGER_PERCENT"] = round(trigger, 3)
        BASELINE_CONFIG["TRAILING_STOP_PERCENT"] = round(trailing, 3) 
        BASELINE_CONFIG["HARD_STOP_PERCENT"] = round(hard_stop_pct, 3)
        LIVE_CONFIG["TRIGGER_PERCENT"], LIVE_CONFIG["TRAILING_STOP_PERCENT"], LIVE_CONFIG["HARD_STOP_PERCENT"] = BASELINE_CONFIG["TRIGGER_PERCENT"], BASELINE_CONFIG["TRAILING_STOP_PERCENT"], BASELINE_CONFIG["HARD_STOP_PERCENT"]

        # ------------------------------------------------------------------
        # 🔄 [구조 변경 교정] 가로모드 역순 누적 업데이트 안전하게 수행
        # ------------------------------------------------------------------
        trading_sheet = spreadsheet.worksheet("TRADING")
        KST = timezone(timedelta(hours=9))
        now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")

        row_data = [now_str, LIVE_CONFIG["MARKET_STATE"], LIVE_CONFIG["TREND_DIRECTION"], LIVE_CONFIG["CONFIDENCE_SCORE"], LIVE_CONFIG["TRIGGER_PERCENT"], LIVE_CONFIG["TRAILING_STOP_PERCENT"], LIVE_CONFIG["HARD_STOP_PERCENT"], LIVE_CONFIG["SUMMARY"]]
        trading_sheet.insert_row(row_data, 2)
        
        send_telegram_message(
            f"🧠 AI 시장 분석 완료\n\n"
            f"📊 상태 : {LIVE_CONFIG['MARKET_STATE']}\n"
            f"🎯 방향 : {LIVE_CONFIG['TREND_DIRECTION'].upper()}\n"
            f"🔥 확신도 : {LIVE_CONFIG['CONFIDENCE_SCORE']*100:.1f}%\n"
            f"📈 Trigger : {LIVE_CONFIG['TRIGGER_PERCENT']:.2f}%\n"
            f"📉 Trailing : {LIVE_CONFIG['TRAILING_STOP_PERCENT']:.2f}%\n"
            f"🛑 Hard Stop : {LIVE_CONFIG['HARD_STOP_PERCENT']:.2f}%" # 🌟 [수정] 마이너스 퍼센트로 노출
        )
        
    except json.JSONDecodeError as e:
        log_to_file(f"❌ [JSON 파싱 오류] 제미나이 응답 형식이 무효합니다: {e}")
        send_telegram_message("⚠️ [Gemini API] JSON 파싱 실패. 기존 설정값으로 매매를 계속 진행합니다.")

    except Exception as e:
        # 🌟 이제 에러를 숨기지 않고 무조건 로그와 텔레그램으로 명확하게 뱉어냅니다!
        log_to_file(f"❌ [daily_data_sync_and_ai_job 치명적 오류]: {e}")
        send_telegram_message(f"⚠️ [스케줄러 엔진] 가중치 갱신 중 예외 발생: {str(e)[:100]}")

# 구글 시트 실시간 동기화 함수 (날짜 행을 완벽하게 예외처리하여 연동)
def load_config_from_google_sheet():
    global LIVE_CONFIG, spreadsheet
    try:
        scope = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
        creds = Credentials.from_service_account_file("/Users/wirex/src/trading/service_account.json", scopes=scope)
        client = gspread.authorize(creds)
        spreadsheet = client.open_by_key("1ai2TZaUYjJzq2TcxuEygAbUdcgHZxyA4wCCTWxIv-p4")
        worksheet = spreadsheet.worksheet("TRADING")
        all_values = worksheet.get_all_values()
        
        sheet_dict = {}
        for row in all_values:
            if not row or len(row) < 2: continue
            sheet_dict[str(row[0]).strip()] = str(row[1]).strip()
                    
        if sheet_dict:
            # 베이스라인 복구 및 갱신
            BASELINE_CONFIG["TRIGGER_PERCENT"] = float(sheet_dict.get("TRIGGER_PERCENT", 2.0))
            BASELINE_CONFIG["TRAILING_STOP_PERCENT"] = float(sheet_dict.get("TRAILING_STOP_PERCENT", 1.5))
            # 🌟 [수정] 구글시트 키 명칭 변경 반영 (구글 시트에 'HARD_STOP_PERCENT' 행으로 매핑 권장)
            BASELINE_CONFIG["HARD_STOP_PERCENT"] = float(sheet_dict.get("HARD_STOP_PERCENT", sheet_dict.get("HARD_STOP_PRICE", 2.0)))
            if BASELINE_CONFIG["HARD_STOP_PERCENT"] < 1.0: 
                BASELINE_CONFIG["HARD_STOP_PERCENT"] = 2.0 # 혹시 과거 소수점이 남아있으면 2%로 강제 보정
            LIVE_CONFIG.update(BASELINE_CONFIG)
            LIVE_CONFIG["MARKET_STATE"] = sheet_dict.get("MARKET_STATE", "RANGE")
            LIVE_CONFIG["TREND_DIRECTION"] = sheet_dict.get("TREND_DIRECTION", "neutral").lower()
            LIVE_CONFIG["CONFIDENCE_SCORE"] = float(sheet_dict.get("CONFIDENCE_SCORE", 0.5))
 
    except Exception as e:
        log_to_file(f"❌ [구글시트 로드 실패]: {e}")

# ==============================================================================
# 📥 상태 및 유틸리티 함수
# ==============================================================================
def log_to_file(msg):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {msg}\n")
    print(f"[{timestamp}] {msg}")

def load_state():
    default_state = {"POSITION": "CASH", "BUY_PRICE": 0.0, "PEAK_PRICE": 0.0, "QUANTITY": 0, "IS_SIMULATION": False, "IS_RUNNING": False, "TODAY_BUY_COUNT": 0, "TODAY_SELL_COUNT": 0}
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, 'r', encoding='utf-8') as f: return json.load(f)
        except: return default_state
    return default_state

def save_state_all():
    state_to_save = {"POSITION": POSITION, "BUY_PRICE": BUY_PRICE, "PEAK_PRICE": PEAK_PRICE, "QUANTITY": QUANTITY, "IS_SIMULATION": IS_SIMULATION, "IS_RUNNING": IS_RUNNING, "TODAY_BUY_COUNT": TODAY_BUY_COUNT, "TODAY_SELL_COUNT": TODAY_SELL_COUNT}
    with open(STATE_PATH, 'w', encoding='utf-8') as f: json.dump(state_to_save, f, ensure_ascii=False, indent=4)

STATE = load_state()
POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = STATE["POSITION"], STATE["BUY_PRICE"], STATE["PEAK_PRICE"], STATE["QUANTITY"]
IS_SIMULATION, IS_RUNNING, TODAY_BUY_COUNT, TODAY_SELL_COUNT = STATE["IS_SIMULATION"], STATE["IS_RUNNING"], STATE["TODAY_BUY_COUNT"], STATE["TODAY_SELL_COUNT"]

def balance_monitor_loop():
    global POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE, IS_RUNNING
    # 🌟 [추가] 5분 가드에 필요한 전역 변수 호출
    global LAST_TREND_SWITCH_TIME, PREV_TREND_DIRECTION
    
    log_to_file("🤖 [잔고 감시 스레드] 백그라운드 구동 중")
    KST = timezone(timedelta(hours=9))
    
    while True:
        try:
            # 💡 [시간 필터 추가] 정규장 시간(09:00 ~ 15:30)이 아니면 잔고 조회를 건너뜁니다.
            now_kst = datetime.now(timezone.utc).astimezone(KST)
            if not (9 * 60 <= now_kst.hour * 60 + now_kst.minute < 15 * 60 + 30):
                time.sleep(60)
                continue
            if not IS_RUNNING:
                time.sleep(5)
                continue

            # ======================================================================
            # 🛡️ [120MA 흔들림(채터링) 방지 5분 매매 동결 가드 엔진]
            # ======================================================================
            current_trend = LIVE_CONFIG.get("TREND_DIRECTION", "neutral").lower()
            current_timestamp = time.time()
            
            # 1) AI 추세가 전 루프와 다르게 뒤집혔는지 체크 (bullish ↔ bearish)
            if current_trend != PREV_TREND_DIRECTION and current_trend in ["bullish", "bearish"]:
                if PREV_TREND_DIRECTION != "neutral":  # 최초 기동 시점 제외
                    LAST_TREND_SWITCH_TIME = current_timestamp
                    log_to_file(f"🚩 [추세 전환 감지] {PREV_TREND_DIRECTION.upper()} ➔ {current_trend.upper()} | 5분간 신규 진입 동결 잠금.")
                    send_telegram_message(f"🚩 [시스템 가드] 120MA 부근 추세 반전 감지 ({PREV_TREND_DIRECTION.upper()} ➔ {current_trend.upper()})\n⚠️ 향후 5분간 잦은 매매 방지를 위해 거래를 동결합니다.")
                PREV_TREND_DIRECTION = current_trend

            # 2) 추세가 바뀐 지 5분(300초)이 지났는지 계산
            time_elapsed = current_timestamp - LAST_TREND_SWITCH_TIME
            
            # 3) 🌟 5분 쿨타임 중일 때 가드 작동 (단, 주식을 보유 중인 상태일 때는 강제 청산(매도) 리스크가 있으므로 CASH(현금) 상태일 때만 신규 진입을 완벽히 차단)
            if POSITION == "CASH" and (time_elapsed < 300):
                print(f"⏳ [가드 작동] 120MA 흔들림 구간... 전환 후 {int(time_elapsed)}초 경과 (5분 대기)")
                time.sleep(10)  # 루프가 너무 빠르게 돌지 않도록 10초 쉬고
                continue        # 하단의 잔고 연산 및 매수 진입 유도 패스
            # ======================================================================

            actual_lev_qty = get_actual_hold_qty(KOR_LEV)
            actual_inv_qty = get_actual_hold_qty(KOR_INV)
            
            if actual_lev_qty > 0 and (POSITION != "KOR_LEV" or QUANTITY != actual_lev_qty):
                # 🌟 [수정] 현재가를 평단가로 쓰던 치명적인 오류를 제거하고, 한투 실제 원장 평단가를 가져옵니다.
                if POSITION == "CASH" and BUY_PRICE <= 0: 
                    actual_buy_price = get_actual_buy_price(KOR_LEV)
                    BUY_PRICE = actual_buy_price if actual_buy_price > 0 else (get_current_price_kor(KOR_LEV) or 0)
                
                POSITION, QUANTITY, PEAK_PRICE = "KOR_LEV", actual_lev_qty, max(PEAK_PRICE, BUY_PRICE)
                save_state_all()
                
            elif actual_inv_qty > 0 and (POSITION != "KOR_INV" or QUANTITY != actual_inv_qty):
                # 🌟 [수정] 인버스도 동일하게 한투 실제 원장 평단가 조회로 복구 규칙 변경
                if POSITION == "CASH" and BUY_PRICE <= 0: 
                    actual_buy_price = get_actual_buy_price(KOR_INV)
                    BUY_PRICE = actual_buy_price if actual_buy_price > 0 else (get_current_price_kor(KOR_INV) or 0)
                
                POSITION, QUANTITY, PEAK_PRICE = "KOR_INV", actual_inv_qty, max(PEAK_PRICE, BUY_PRICE)
                save_state_all()
                
        except: 
            pass
        time.sleep(30)

# ==============================================================================
# 💰 한국투자증권 API 연동 핵심 함수
# ==============================================================================
def get_current_price_kor(ticker):
    tok = get_access_token()
    if not tok: return None
    url = f"{CONFIG.get('URL_BASE')}/uapi/domestic-stock/v1/quotations/inquire-price"
    headers = {"content-type": "application/json", "authorization": f"Bearer {tok}", "appKey": CONFIG['APP_KEY'], "appSecret": CONFIG['APP_SECRET'], "tr_id": "FHKST01010100"}
    params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker}
    try:
        res = requests.get(url, headers=headers, params=params, timeout=5).json()
        return float(res['output']['stck_prpr'])
    except: return None

# ==============================================================================
# 🟢 [핵심 추가] 한투 계좌에서 해당 종목의 실시간 보유 수량을 원격 조회하는 함수
# ==============================================================================
def get_actual_hold_qty(ticker):
    if IS_SIMULATION: return QUANTITY
    tok = get_access_token()
    if not tok: return 0
    
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-balance"
    headers = {"content-type": "application/json", "authorization": f"Bearer {tok}", "appKey": CONFIG["APP_KEY"], "appSecret": CONFIG["APP_SECRET"], "tr_id": "TTTC8434R", "custtype": "P"}
    params = {"CANO": CONFIG["CANO"], "ACNT_PRDT_CD": CONFIG["ACNT_PRDT_CD"], "AFHR_FLPR_YN": "N", "OVRS_EXC_YG_YN": "N", "PRCS_DVSN": "01", "UNPR_DVSN": "01", "CTX_AREA_FK100": "", "CTX_AREA_NK100": ""}
    try:
        res_json = requests.get(url, headers=headers, params=params, timeout=10).json()
        if res_json.get("rt_cd") == "0":
            for item in res_json.get("output1", []):
                if str(item.get("pdno")).strip() == str(ticker).strip(): return int(item.get("hldg_qty", "0"))
        return 0
    except: return 0


def get_actual_buy_price(ticker):
    """
    한국투자증권 계좌 잔고를 조회하여 특정 티커의 '매수 평단가(pchs_avg_pric)'를 반환합니다.
    """
    tok = get_access_token()
    if not tok: return 0.0
    
    url = f"{CONFIG.get('URL_BASE')}/uapi/domestic-stock/v1/trading/inquire-balance"
    tr_id = "TTTC8434R" if "mock" not in CONFIG.get('URL_BASE', '') else "VTTC8434R"
    headers = { "content-type": "application/json", "authorization": f"Bearer {tok}", "appKey": CONFIG['APP_KEY'], "appSecret": CONFIG['APP_SECRET'], "tr_id": tr_id }
    cano = CONFIG['CANO']
    acnt_prdt_cd = CONFIG.get('ACNT_PRDT_CD', '01')
    params = { "CANO": cano, "ACNT_PRDT_CD": acnt_prdt_cd, "AFHR_FLG": "N", "OFR_HEXM_DIV_CD": "N", "PRCS_DVSN": "01", "CTX_AREA_FK100": "", "CTX_AREA_NK100": "" }
    
    try:
        res = requests.get(url, headers=headers, params=params, timeout=10).json()
        output_list = res.get('output1', [])
        
        for item in output_list:
            # 🌟 [수정] 증권사 API가 던지는 쓸데없는 공백을 .strip()으로 완벽히 제거 후 비교
            if str(item.get('pdno')).strip() == str(ticker).strip():
                return float(item.get('pchs_avg_pric', 0.0))
                
        return 0.0
    except Exception as e:
        log_to_file(f"❌ [평단가 조회 에러]: {e}")
        return 0.0 

def inquire_possible_order(stock_code):
    """
    국내주식 시장가 매수가능조회
    Args:
        stock_code (str): 종목코드 (예: "005930")

    Returns:
        dict | None
    """

    token = get_access_token()
    if not token: return None
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-psbl-order"
    headers = {"Content-Type": "application/json", "authorization": f"Bearer {token}", "appKey": CONFIG["APP_KEY"], "appSecret": CONFIG["APP_SECRET"], "tr_id": "TTTC8908R", "custtype": "P"}
    params = {"CANO": CONFIG["CANO"], "ACNT_PRDT_CD": CONFIG["ACNT_PRDT_CD"], "PDNO": stock_code, "ORD_UNPR": "0", "ORD_DVSN": "01", "CMA_EVLU_AMT_ICLD_YN": "Y", "OVRS_ICLD_YN": "Y"}
    try:
        res = requests.get(url, headers=headers, params=params, timeout=5).json()
        if res["rt_cd"] != "0": return None
        return {"cash": int(res["output"].get("ord_psbl_cash", 0)), "buy_amount": int(res["output"].get("nrcvb_buy_amt", 0)), "max_buy_amount": int(res["output"].get("max_buy_amt", 0)), "buy_qty": int(res["output"].get("nrcvb_buy_qty", 0))}
    except: return None
    
# ==============================================================================
# ⚡ 주문 집행 엔진
# ==============================================================================    
def execute_order_kor(ticker, side):
    global QUANTITY, IS_SIMULATION, TODAY_BUY_COUNT, TODAY_SELL_COUNT, BUY_PRICE, PEAK_PRICE, POSITION, ENTRY_TIME, TRIGGER_TOUCHED
    reset_daily_trade_counter()
    
    # 🌟 [추가] 텔레그램 메시지용 한글 종목명 동적 매칭
    if ticker == KOR_LEV:
        ticker_name = KOR_LEV_NAME
    elif ticker == KOR_MONITOR:
        ticker_name = KOR_MONITOR_NAME
    else:
        ticker_name = ""

    # ==========================================================================
    # 1. 🤖 가상 매매 (IS_SIMULATION == True) 처리 루틴
    # ==========================================================================
    if IS_SIMULATION:
        sim_price = get_current_price_kor(ticker) or 0.0
        if side == "BUY":
            # 가상 매매 가중평균 보정
            if POSITION == "CASH" or QUANTITY == 0:
                BUY_PRICE = sim_price
                QUANTITY = 10
            else:
                total_amt = (BUY_PRICE * QUANTITY) + (sim_price * 10)
                QUANTITY += 10
                BUY_PRICE = total_amt / QUANTITY
                
            TODAY_BUY_COUNT += 1
            PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE)
            
            # 🌟 [중요] 가상 매매 시에도 사용자의 판단 진입 보호막을 위해 ENTRY_TIME을 현재 시간으로 세팅
            ENTRY_TIME = time.time()       
            TRIGGER_TOUCHED = False       
            POSITION = "KOR_LEV" if ticker == KOR_LEV else "KOR_INV" # 가상 매매 포지션 상태 갱신 누락 보완
            
            send_telegram_message(f"🤖 [가상 매매-롱] {ticker}{ticker_name} 진입 완료\n• 평단가: {BUY_PRICE:,.0f}원")
        else:
            QUANTITY, BUY_PRICE, PEAK_PRICE, ENTRY_TIME, TRIGGER_TOUCHED = 0, 0, 0, 0.0, False
            POSITION = "CASH"
            TODAY_SELL_COUNT += 1
            send_telegram_message(f"🤖 [가상 매매-청산] {ticker}{ticker_name} 전량 청산 완료")
    # ==========================================================================            
        save_state_all()
        log_trade_to_db(ticker, side, QUANTITY or 10, sim_price, "GEMINI_SIGNAL", is_sim=True)
        return True

    # ==========================================================================
    # 2. 💼 실전 매매 (한투증권 API 원장 연동) 처리 루틴
    # ==========================================================================
    tok = get_access_token()
    if not tok: return False

    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
    tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"
    headers = {
        "content-type": "application/json", 
        "authorization": f"Bearer {tok}", 
        "appKey": CONFIG['APP_KEY'], 
        "appSecret": CONFIG['APP_SECRET'], 
        "tr_id": tr_id, 
        "custtype": "P"
    }
    
    if side == "BUY":
        info = inquire_possible_order(ticker)
        if not info or info["buy_qty"] <= 0: return False
        qty = info["buy_qty"]
    else:
        qty = get_actual_hold_qty(ticker)
        if qty <= 0:
            POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, ENTRY_TIME, TRIGGER_TOUCHED = "CASH", 0, 0, 0, 0.0, False
            save_state_all()
            return True

    body = {
        "CANO": CONFIG['CANO'], 
        "ACNT_PRDT_CD": CONFIG['ACNT_PRDT_CD'], 
        "PDNO": ticker, 
        "ORD_QTY": str(qty), 
        "ORD_UNPR": "0", 
        "ORD_DVSN": "01"
    }
    
    try:
        res = requests.post(url, headers=headers, json=body, timeout=4).json()
        if res.get("rt_cd") == "0":
            current_price_kor = get_current_price_kor(ticker) or 0.0
            
            if side == "BUY":
                # 주가가 체결되고 한투 서버 계좌 원장에 반영될 때까지 잠시 대기 (안전장치)
                time.sleep(1.5)
                
                # 계산하지 않고 한투증권 API를 호출해 실제 매입단가 및 수량 강제 취득
                actual_buy_price = get_actual_buy_price(ticker)
                actual_hold_qty = get_actual_hold_qty(ticker)
                
                if actual_buy_price > 0:
                    BUY_PRICE = actual_buy_price
                    QUANTITY = int(actual_hold_qty)
                    print(f"🎯 [원장 동기화 완] 한투 실제 매입단가: {BUY_PRICE}, 수량: {QUANTITY}")
                else:
                    # 혹시나 API 통신 오류 발생 시에만 차선책으로 현재가 보정 적용
                    BUY_PRICE = current_price_kor if current_price_kor else sim_price
                    QUANTITY = int(actual_hold_qty) if actual_hold_qty > 0 else (QUANTITY + int(qty))
                
                PEAK_PRICE = BUY_PRICE
                
                # 🌟 [중요] 실전 매수 체결 성공 즉시 ENTRY_TIME을 기록하여 30분간 AI 자동 강제 청산을 방어함
                ENTRY_TIME = time.time()
                TRIGGER_TOUCHED = False
                POSITION = "KOR_LEV" if ticker == KOR_LEV else "KOR_INV"
                 
                send_telegram_message(f"🚀 [BUY] {ticker}{ticker_name} 진입 완료\n• 평단: {BUY_PRICE:,.0f}원")
            else:
                QUANTITY, BUY_PRICE, PEAK_PRICE, ENTRY_TIME, TRIGGER_TOUCHED = 0, 0, 0, 0.0, False
                POSITION = "CASH"
                TODAY_SELL_COUNT += 1
                # ==========================================================================
                send_telegram_message(f"📉 [SELL] {ticker}{ticker_name} 전량 청산 완료")
                # ==========================================================================
            save_state_all()
            log_trade_to_db(ticker, side, qty, current_price_kor, "GEMINI_SIGNAL", is_sim=False)
            return True
    except: 
        pass
        
    return False

def send_telegram_message(msg):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/sendMessage"
    try: requests.post(url, json={"chat_id": CONFIG['CHAT_ID'], "text": msg}, timeout=5)
    except: pass

def get_available_cash(ticker="069500"):
    bal = inquire_possible_order(ticker)
    
    # print (int(bal["buy_amount"]))

    return int(bal["buy_amount"]) if bal else 0  

# 기존: def check_target_proximity():
# 변경 후 🌟
def check_target_proximity(price_kodex, price_inv):
    global BUY_PRICE, POSITION, ALREADY_NOTIFIED_TARGET
    
    if POSITION == "CASH" or BUY_PRICE <= 0:
        ALREADY_NOTIFIED_TARGET = False
        return
        
    # 🌟 외부에서 전달받은 안전한 가격 변수를 사용합니다.
    current_price = price_kodex if POSITION == "KOR_LEV" else price_inv
    
    if current_price is None or current_price <= 0: 
        return
        
    if (current_price / BUY_PRICE) >= (1.0 + (LIVE_CONFIG.get('TRIGGER_PERCENT', 2.0) / 100.0) - 0.003) and not ALREADY_NOTIFIED_TARGET:
        send_telegram_message(f"⚠️ [목표가 임박] 익절선 접근! (현재가: {current_price:,.0f}원)")
        ALREADY_NOTIFIED_TARGET = True

# 🛠️ [수정 완료] 제너레이터 yield 표기 제거 및 독립 스레드 상시 무한루프로 재조정
# 🛠️ [수정] 포지션 추적 시 매수 금액 및 평가 금액을 직관적으로 볼 수 있도록 개선
def check_and_notify_position_status_worker():
    global POSITION, BUY_PRICE, QUANTITY
    last_min = -1
    KST = timezone(timedelta(hours=9))
    while True:
        try:
            now_kst = datetime.now(timezone.utc).astimezone(KST)
            if (9 * 60 <= now_kst.hour * 60 + now_kst.minute < 15 * 60 + 30) and now_kst.minute != last_min:
                last_min = now_kst.minute
                if POSITION != "CASH" and QUANTITY > 0:
                    current_price = get_current_price_kor(KOR_LEV if POSITION == "KOR_LEV" else KOR_INV)
                    if current_price and BUY_PRICE > 0:
                        send_telegram_message(
                            f"🔴 [Waiting to Sell]\n• 종목: {POSITION}\n• 수량: {QUANTITY:,}주\n• 평단가: {BUY_PRICE:,.0f}원\n• 현재가: {current_price:,.0f}원\n━━━━━━━━━━━━━━━━━━\n• 매수금액: {BUY_PRICE * QUANTITY:,.0f}원\n• 평가금액: {current_price * QUANTITY:,.0f}원\n• 수익률: {((current_price - BUY_PRICE) / BUY_PRICE) * 100.0:+.2f}%"
                        )
                else: send_telegram_message(f"🟢 [Waiting to Buy]\n• 대기 상태 유지\n• 계좌 잔액: {get_available_cash('069500'):,.0f} 원")
        except: pass
        time.sleep(30)

def update_logic():
    global POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE
    
    live_lev_qty = get_actual_hold_qty(KOR_LEV)
    live_inv_qty = get_actual_hold_qty(KOR_INV)
    
    if live_lev_qty > 0:
        POSITION = "KOR_LEV"
        QUANTITY = int(live_lev_qty)

        # actual_price = get_actual_buy_price(KOR_LEV)
        # # 🌟 [수정] 기존 평단가가 없을 때만 현재가로 초기화하고, 평단가가 존재하면 보호합니다.
        # if actual_price > 0:
        #     BUY_PRICE = actual_price
        # elif BUY_PRICE <= 0:
        #     BUY_PRICE = get_current_price_kor(KOR_LEV) or 1.0
        # PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE)
       
        # 🌟 [추가] 매 루프마다 한투증권 원장 평단가를 가져와 덮어씌움
        actual_price = get_actual_buy_price(KOR_LEV)
        if actual_price > 0:
            BUY_PRICE = actual_price
        
        log_to_file(f"🔄 [잔고 복구 완료] 레버리지 {QUANTITY}주 보유 중 / 평단가: {BUY_PRICE:,.0f}원")
        send_telegram_message(f"🔄 [잔고 복구 완료] 레버리지 {QUANTITY}주 보유 중 / 평단가: {BUY_PRICE:,.0f}원")

    elif live_inv_qty > 0:
        POSITION = "KOR_INV"
        QUANTITY = int(live_inv_qty)
        
        # 🌟 [추가] 인버스도 마찬가지로 한투증권 원장 평단가 동기화
        actual_price = get_actual_buy_price(KOR_INV)
        if actual_price > 0:
            BUY_PRICE = actual_price
            
        PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE)
        log_to_file(f"🔄 [잔고 복구 완료] 인버스 {QUANTITY}주 보유 중 / 평단가: {BUY_PRICE:,.0f}원")
        send_telegram_message(f"🔄 [잔고 복구 완료] 인버스 {QUANTITY}주 보유 중 / 평단가: {BUY_PRICE:,.0f}원")

    else:
        POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE = "CASH", 0, 0, 0


# ==============================================================================
# 📥 텔레그램 명령어 수신 핸들러 (유지)
# ==============================================================================
def telegram_bot_loop():
    global IS_RUNNING, IS_SIMULATION, POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE, ENTRY_TIME, TRIGGER_TOUCHED
    offset = 0
    KST = timezone(timedelta(hours=9)) # 🌟 [추가] 함수 초입에 KST 정의
    
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/getUpdates"
    while True:
        try:
            res = requests.get(url, params={"offset": offset, "timeout": 10}, timeout=12).json()
            for msg in res.get("result", []):
                offset = msg["update_id"] + 1
                cmd = msg.get("message", {}).get("text", "").strip().lower()
                if not cmd: continue

                if cmd == "/start":
                    IS_RUNNING, IS_SIMULATION, POSITION = True, False, "CASH"
                    save_state_all()
                    send_telegram_message("▶️ [IGNITION] LLM 선행예측 매매 추적 시작.")

                # [2] /start2 : 인버스 즉시 수동 진입 기동 (KST_ZONE 에러 수정 버전)
                elif cmd == "/start2":
                    IS_RUNNING, IS_SIMULATION = True, False
                    now_kst = datetime.now(timezone.utc).astimezone(KST) # 💡 KST로 수정
                    current_min = now_kst.hour * 60 + now_kst.minute
                    
                    if (9 * 60 <= current_min < 15 * 60 + 30):
                        p_price = get_current_price_kor(KOR_INV)
                        
                        # 인버스 시장가 매수 집행
                        if execute_order_kor(KOR_INV, "BUY"):
                            # execute_order_kor 내부에서 상태 저장을 해주지만 명시적 정렬
                            POSITION = "KOR_INV" 
                            send_telegram_message(f"📉 [실전-인버스 매수 스타트] {KOR_INV_NAME} 진입 완료!\n진입가: {BUY_PRICE:,.0f}원")
                        else:
                            IS_RUNNING = False
                            save_state_all()
                            send_telegram_message("❌ [오류] 인버스 주문 전송 실패. 자동 매매를 일시중지합니다.")
                    else:
                        POSITION = "CASH"
                        save_state_all()
                        send_telegram_message("⏳ 현재는 비영업 시간입니다. 현금 대기 모드로 기동합니다.")

                # [BUY] 수동 레버리지 매수
                elif cmd == "/buy":
                    # 강제 /stop 하는 코드 추가.  /sell 을 했더니, 수행 되자 마자, 인버스를 /buy 를 하는 현상이 생김.. 다시 /start 해야 함
                    IS_RUNNING = False
                    
                    now_kst = datetime.now(timezone.utc).astimezone(KST)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    if not (9 * 60 <= current_min < 15 * 60 + 30): 
                        send_telegram_message("⏳ 정규장 시간이 아닙니다. 수동 매매가 제한됩니다.")
                        continue
                    
                    # execute_order_kor 내부에서 POSITION, BUY_PRICE, PEAK_PRICE를 세팅하므로 중복 대입 제거
                    if execute_order_kor(KOR_LEV, "BUY"):
                        POSITION = "KOR_LEV"
                        send_telegram_message(f"🚀 [수동 레버리지 롱 진입 완료] 평단가: {BUY_PRICE:,.0f}원")
                    else:
                        send_telegram_message("❌ [오류] 수동 레버리지 주문 전송에 실패했습니다.")

                # [BUY2] 수동 인버스 매수
                elif cmd == "/buy2":
                    # 강제 /stop 하는 코드 추가.  /sell 을 했더니, 수행 되자 마자, 인버스를 /buy 를 하는 현상이 생김.. 다시 /start 해야 함
                    IS_RUNNING = False

                    now_kst = datetime.now(timezone.utc).astimezone(KST)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    if not (9 * 60 <= current_min < 15 * 60 + 30): 
                        send_telegram_message("⏳ 정규장 시간이 아닙니다. 수동 매매가 제한됩니다.")
                        continue
                    
                    if execute_order_kor(KOR_INV, "BUY"):
                        POSITION = "KOR_INV"
                        send_telegram_message(f"📉 [수동 숏 인버스 플래그 진입] 평단가: {BUY_PRICE:,.0f}원")
                    else:
                        send_telegram_message("❌ [오류] 수동 인버스 주문 전송에 실패했습니다.")

                elif cmd == "/update":
                    #
                    update_logic()
                    send_telegram_message("⏸️ 시스템 업데이트가 완료 되었습니다.")
                
                elif cmd == "/stop":
                    IS_RUNNING = False
                    save_state_all()
                    send_telegram_message("⏸️ 시스템 자동 매매가 일시 중지되었습니다.")

                elif cmd == "/sync":
                    send_telegram_message("⏳ [수동 요청] 제미나이 시황 동기화 즉시 실행...")
                    threading.Thread(target=daily_data_sync_and_ai_job, daemon=True).start()
                    
                # [SELL] 보유 포지션 전량 즉시 청산
                elif cmd == "/sell":
                    if POSITION != "CASH":
                        # 강제 /stop 하는 코드 추가.  /sell 을 했더니, 수행 되자 마자, 인버스를 /buy 를 하는 현상이 생김..다시 /start 해야 함
                        IS_RUNNING = False
                        # 현재 들고 있는 포지션 종목 자동 판별 청산
                        target_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
                        execute_order_kor(target_ticker, "SELL")
                        # 전역 변수 일괄 초기화 안전망
                        POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, ENTRY_TIME, TRIGGER_TOUCHED = "CASH", 0, 0, 0, 0.0, False
                        save_state_all()
                        send_telegram_message("💥 전량 매도 및 청산 완료 (CASH 전환 완료)")
                    else:
                        send_telegram_message("보유 중인 포지션이 없어 청산 단계를 건너뜁니다.")
 
                elif cmd == "/status":
                    run_txt = "가동중 🟢" if IS_RUNNING else "정지상태 🔴"
                    mode_txt = "시뮬레이션 🤖" if IS_SIMULATION else "실전매매 💰"
                    pos_txt = "현금화(CASH)" if POSITION == "CASH" else (KOR_LEV_NAME if POSITION == "KOR_LEV" else KOR_INV_NAME)
                    
                    # 현재 포지션에 따른 실시간 수익률 계산 안전망
                    profit_string = "없음"
                    if POSITION != "CASH" and BUY_PRICE > 0:
                        active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
                        current_p = get_current_price_kor(active_ticker)
                        if current_p:
                            profit_pct = ((current_p - BUY_PRICE) / BUY_PRICE) * 100.0
                            profit_string = f"{profit_pct:+.2f}%"

                    status_msg = (
                        f"⚙️ [상태 브리핑 {VERSION}]\n"
                        f"• 엔진 상태: {run_txt}\n"
                        f"• 매매 모드: {mode_txt}\n"
                        f"• 현재 포지션: {pos_txt}\n"
                        f"• 현재 수익률: {profit_string}\n"
                        f"• 진입 평단가: {f'{BUY_PRICE:,.0f}원' if BUY_PRICE > 0 else '없음'}\n"
                        f"• 현재 보유수량: {QUANTITY}개\n\n"
                        f"🧭 [AI 분석 국면]\n"
                        f"• 시장 상태: {LIVE_CONFIG.get('MARKET_STATE', 'UNKNOWN')}\n"
                        f"• 예측 방향: {LIVE_CONFIG.get('TREND_DIRECTION', 'neutral').upper()}\n"
                        f"• 신호 확신도: {LIVE_CONFIG.get('CONFIDENCE_SCORE', 0.0)*100:.1f}%\n"  # ← 여기 수정
                        f"• AI 시황 요약: {LIVE_CONFIG.get('SUMMARY', '정보 없음')}\n\n"
                        f"💰 [실시간 계좌 잔액]\n"
                        f"• 예수금(원화): {get_available_cash('069500'):,.0f} 원\n\n"
                        f"💡 [적용한 파라미터]\n"
                        f"• 익절선 (TRIGGER): {LIVE_CONFIG.get('TRIGGER_PERCENT') or 2.0}%\n"
                        f"• 추적손절 (TRAILING): {LIVE_CONFIG.get('TRAILING_STOP_PERCENT') or 1.5}%\n"
                        f"• 절대손절 (HARD_STOP): {LIVE_CONFIG.get('HARD_STOP_PERCENT') or 2.0}%\n"
                    )
                    send_telegram_message(status_msg)

                elif cmd.startswith("/fix "):
                    try:
                        # 명령어 뒤의 숫자만 추출
                        new_price = float(cmd.split(" ")[1])
                        BUY_PRICE = new_price
                        PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE) 
                        # 진입 평단 변경 시 최고가도 보정
                        save_state_all() 
                        # 변경된 상태 파일 저장
                        send_telegram_message(f"🔧 [평단 수정] 진입 평단가가 {BUY_PRICE:,.0f}로 수동 설정되었습니다.")
                    except: send_telegram_message("⚠️ [오류] 형식 무효. 예: /fix 984")

                elif cmd == "/help":
                    run_txt = "가동중 🟢" if IS_RUNNING else "정지상태 🔴"
                    mode_txt = "시뮬레이션 🤖" if IS_SIMULATION else "실전매매 💰"
                    help_msg = (
                        f"🤖 [명령어 통합 가이드]\n"
                        f"• 현재 엔진 상태: {run_txt} | {mode_txt}\n"
                        f"━━━━━━━━━━━━━━━━━━\n\n"
                        f"🏁 [1] 자동 트레이딩 스타트\n"
                        f"• /start : 실전 [상방/롱] 추적 시작\n"
                        f"• /start2 : 실전 [하방/숏] 추적 시작(인버스)\n\n"
                        f"• /stop : 시스템 일시 정지 (포지션은 유지, 자동 추적만 중단)\n"
                        f"🛒 [2] 즉시 수동 매매 제어\n"
                        f"• /buy : 현재 장세 상방 진입\n"
                        f"• /buy2 : 현재 장세 하방 진입 (인버스)\n"
                        f"• /sell : 보유 포지션 전량 매도 및 청산 (CASH 전환)\n\n"
                        f"⚙️ [3] 시스템 제어 및 모니터링\n"
                        f"• /status : 현재 포지션, 수익률, 매매/손절 횟수, 계좌 잔액 조회\n"                        
                        f"• /sync : AI 가중치 동기화 및 즉시 최적화 실행\n"
                        f"• /update : 동기화 기능 실행\n"
                        f"• /fix xxx : 진입 평단 수정\n"
                        f"• /up : 트레일링 스톱 올리고 수동 고정(0.5 up)\n"
                        f"• /down : 트레일링 스톱 내리고 수동 고정(0.5 down)\n"
                        f"• /auto : 수동 고정 해제.AI 권장값으로.\n"
                        f"• /help : 명령어 가이드라인 표시 (현재 화면)\n"
                        f"━━━━━━━━━━━━━━━━━━\n"
                        f"💡 모든 명령어는 대소문자를 구분하지 않으며, 정규장 외 시간에 수동 매수 시 작동이 제한될 수 있습니다."
                    )
                    send_telegram_message(help_msg)

                # ==========================================
                # 📈 [수정] /up 명령어: 트레일링 스톱 올리고 수동 고정
                # ==========================================
                elif cmd == "/up":
                    # global LIVE_CONFIG, IS_MANUAL_TRAILING
                    old_val = LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 2.0)
                    new_val = round(old_val + 0.5, 2)
                    
                    LIVE_CONFIG["TRAILING_STOP_PERCENT"] = new_val
                    IS_MANUAL_TRAILING = True # 🌟 AI 덮어쓰기 방지 잠금 활성화
                    
                    reply_msg = f"📈 [트레일링 스톱 변경]\n기존: {old_val}%\n➔ 변경: {new_val}% (+0.5% 올림)\n⚠️ 현재 수동 고정 모드입니다. (/auto 입력 시 해제)"
                    send_telegram_message(reply_msg)
                    continue

                # ==========================================
                # 📉 [수정] /down 명령어: 트레일링 스톱 내리고 수동 고정
                # ==========================================
                elif cmd == "/down":
                    # global LIVE_CONFIG, IS_MANUAL_TRAILING
                    old_val = LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 2.0)
                    if old_val <= 0.5:
                        send_telegram_message(f"⚠️ 현재 트레일링 스톱이 {old_val}% 입니다. 더 이상 낮출 수 없습니다.")
                        continue
                        
                    new_val = round(old_val - 0.5, 2)
                    LIVE_CONFIG["TRAILING_STOP_PERCENT"] = new_val
                    IS_MANUAL_TRAILING = True # 🌟 AI 덮어쓰기 방지 잠금 활성화
                    
                    reply_msg = f"📉 [트레일링 스톱 변경]\n기존: {old_val}%\n➔ 변경: {new_val}% (-0.5% 내림)\n⚠️ 현재 수동 고정 모드입니다. (/auto 입력 시 해제)"
                    send_telegram_message(reply_msg)
                    continue

                # ==========================================
                # 🤖 [추가] /auto 명령어: 수동 고정 해제 (AI 권장값 모드로 복귀)
                # ==========================================
                elif cmd == "/auto":
                    # global IS_MANUAL_TRAILING
                    IS_MANUAL_TRAILING = False
                    send_telegram_message("🤖 [트레일링 스톱] 수동 고정이 해제되었습니다. 이제부터 다시 AI 권장값으로 자동 업데이트됩니다.")
                    continue


        except Exception as e:
            pass
        time.sleep(1)

# ==============================================================================
# ⏰ 시간 스케줄러 루프 및 최초 즉시 실행 장치
# ==============================================================================
def daily_scheduler_loop():
    KST = timezone(timedelta(hours=9))
    
    # 🎯 직관적이고 오차가 없는 "HH:MM" 24시간제 문자열 포맷으로 통합 관리
    TARGET_TIMES = [
        # 1. 장 초반 초정밀 감시 구간 (09:05 ~ 10:00)
        # "09:01",
        # "09:05", "09:11", "09:17", "09:23", "09:29", "09:35", "09:41", "09:47", "09:53", "09:59",
        # # 2. 오전장 메인 추세 추적 구간 (10:10 ~ 11:30)
        # "10:10", "10:20", "10:30", "10:40", "10:50", "11:00", "11:10", "11:20", "11:30",
        # # 3. 점심 및 횡보 완화 구간 (11:30 ~ 13:30)
        # "12:00", "12:30", "13:00", "13:30",
        # # 4. 오후장 수급 재유입 구간 (13:40 ~ 14:30)
        # "13:40", "13:50", "14:00", "14:10", "14:20", "14:30",
        # # 5. 장마감 직전 변동성 대응 구간 (14:36 ~ 15:20)
        # "14:36", "14:42", "14:48", "14:54", "15:00", "15:06", "15:12", "15:20"
        
        # 쿼터 땜시 줄여서 해보자
        # 1. 장 초반 초정밀 감시 구간 (09:05 ~ 10:00)
        "09:05", "09:17", "09:29", "09:41",  "09:53", 
        # 2. 오전장 메인 추세 추적 구간 (10:10 ~ 11:30)
        "10:10", "10:30", "10:50", "11:10", "11:30",
        # 3. 점심 및 횡보 완화 구간 (11:30 ~ 13:30)
        "12:00",  "13:00", 
        # 4. 오후장 수급 재유입 구간 (13:40 ~ 14:30)
        "13:40", "14:00",  "14:20", 
        # 5. 장마감 직전 변동성 대응 구간 (14:36 ~ 15:20)
        "14:36",  "14:48",  "15:00",  "15:12" 
    ]

    last_run_time = "" 
    print("⏰ [스케줄러 엔진] 타임라인 매핑 완료 및 상시 감시 기동.")
    
    while True:
        try:
            now = datetime.now(timezone.utc).astimezone(KST)
            # 비교하기 가장 안전한 포맷인 "13:40" 형태로 추출
            current_hm = now.strftime("%H:%M")
            current_date_str = now.strftime("%Y-%m-%d %H:%M")
            
            # 1. 현재 시각이 타겟 타임 목록에 존재하는지 문자열 완전 일치 비교
            if current_hm in TARGET_TIMES:
                
                # 2. 해당 분(Minute)에 중복 실행 이력이 없는지 검증
                if last_run_time != current_date_str:
                    print(f"🎯 [정기 스케줄러 트리거] 현재 시각 {current_hm} -> AI 시황 분석 가동")
                    
                    daily_data_sync_and_ai_job()
                    
                    # 실행 완료 표기
                    last_run_time = current_date_str  
                    
        except Exception as e:
            print(f"🚨 [Scheduler Exception] : {e}")
            
        # 체크 주기를 15초로 단축하여, 30초 대기 중 발생할 수 있는 타임 오차 누수를 원천 차단
        time.sleep(15)


# ==============================================================================
# 🔄 ⚡ 1초 주기 순수 제미나이 판단 및 매매 코어 루프
# ==============================================================================
def trading_core_loop():
    global POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TODAY_LOSS_COUNT, IS_RUNNING, PATTERN_STREAK, ENTRY_TIME, TRIGGER_TOUCHED
    log_to_file("⚡ [매매 코어 루프] 엔진 가동 시작 (1초 주기 스캔)")
    KST = timezone(timedelta(hours=9))
    
    while True:
        try:
            if not IS_RUNNING or not READY_FOR_TRADING:
                time.sleep(1)
                continue
            # 9:00 ~ 15:30 까지 이나, 9:10 부터 함(가비지를 날리기 위해)
            now_kst = datetime.now(timezone.utc).astimezone(KST)
            if not (9 * 60 + 10 <= (now_kst.hour * 60 + now_kst.minute) < 15 * 60 + 30):
                time.sleep(1)
                continue
            
            # 1. 자산별 시세 실시간 확보
            price_kodex = get_current_price_kor(KOR_LEV)
            price_inv = get_current_price_kor(KOR_INV)
            
            # 🌟 [보완] None 이거나 0 이하인 데이터가 들어오면 루프 안전하게 패스
            if price_kodex is None or price_inv is None or price_kodex <= 0 or price_inv <= 0:
                time.sleep(1)
                continue

            # 🌟 [120MA 크로스오버 실시간 판정 레벨]
            ma120 = LIVE_CONFIG.get("MA120_LEV", 0.0)
            prev_price = LIVE_CONFIG.get("PREV_PRICE_LEV", 0.0)
            curr_price = price_kodex # 레버리지(KODEX 200) 기준으로 돌파 판단
            
            is_upward_cross = (prev_price <= ma120 and curr_price > ma120) if ma120 > 0 else False
            is_downward_cross = (prev_price >= ma120 and curr_price < ma120) if ma120 > 0 else False

            # --------------------------------------------------------
            # 1. 청산 로직 (포지션 보유 중인 경우)
            # --------------------------------------------------------
            if POSITION != "CASH":
                # 🌟 [보완] 포지션이 CASH가 아님에도 평단가가 유실된 경우 방어
                if BUY_PRICE <= 0:
                    time.sleep(1)
                    continue

                current_price = price_kodex if POSITION == "KOR_LEV" else price_inv
                
                # 🌟 [보완] 현재가가 정상 수집되지 않았을 경우 연산 스킵
                if current_price is None or current_price <= 0:
                    time.sleep(1)
                    continue

                # 🌟 [추가] 오후 3시 20분 이후 당일 포지션 강제 전량 청산 (오버나잇 방지)
                # 15시 20분 = 15 * 60 + 29 = 929분
                current_minute_kv = now_kst.hour * 60 + now_kst.minute
                if current_minute_kv >= 929:
                    log_to_file(f"⏱️ [장마감 강제 청산] 오후 3시 20분 도달로 인한 당일 포지션 오버나잇 방지 전량 청산")
                    execute_order_kor(KOR_LEV if POSITION == "KOR_LEV" else KOR_INV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TRIGGER_TOUCHED = "CASH", 0, 0, 0, False
                    save_state_all()
                    continue
                    
                PEAK_PRICE = max(PEAK_PRICE, current_price)
                
                # 🌟 [보완] 분모가 0이 되는 것을 원천 차단하는 초정밀 안전장치
                if BUY_PRICE <= 0 or PEAK_PRICE <= 0:
                    time.sleep(1)
                    continue
                    
                profit_pct = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                drop_from_peak = ((PEAK_PRICE - current_price) / PEAK_PRICE) * 100.0

                # 파라미터 임계값 로드
                trigger_line = LIVE_CONFIG.get('TRIGGER_PERCENT', 2.0)
                trailing_buffer = LIVE_CONFIG.get('TRAILING_STOP_PERCENT', 1.5)
                hard_stop_percent_config = LIVE_CONFIG.get('HARD_STOP_PERCENT', 2.0) # 🌟 [수정] % 수치 호출

                # AI가 계산한 신규 설정값들을 시스템 변수에 적용하는 코드 위치 시점
                # 예: new_trailing_from_ai = ...
                if IS_MANUAL_TRAILING:
                    # 🌟 사용자가 수동으로 고정해 둔 상태라면 AI가 추천한 트레일링 스톱 값은 무시합니다.
                    print("⏳ 사용자의 수동 트레일링 스톱 유지 중... AI 업데이트를 보류합니다.")
                else:
                    # 수동 모드가 아닐 때만 AI 권장값으로 덮어씁니다.
                    LIVE_CONFIG["TRAILING_STOP_PERCENT"] = trailing_buffer
                #

                if profit_pct >= trigger_line: TRIGGER_TOUCHED = True

                # 🌟 [120MA 돌파 실시간 스위칭 청산 단독 적용]
                if POSITION == "KOR_LEV" and is_downward_cross:
                    log_to_file("📉 [120MA 돌파 전략] 레버리지 지지선 하향 이탈 → 즉시 매도 (인버스 대기)")
                    send_telegram_message("📉 [120MA 하향 이탈] 레버리지 전량 매도 후 관망합니다.")
                    execute_order_kor(KOR_LEV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TRIGGER_TOUCHED = "CASH", 0, 0, 0, False
                    save_state_all()
                    continue
                    
                elif POSITION == "KOR_INV" and is_upward_cross:
                    log_to_file("📈 [120MA 돌파 전략] 레버리지 저항선 상향 돌파 → 인버스 즉시 매도 (레버리지 대기)")
                    send_telegram_message("📈 [120MA 상향 돌파] 인버스 전량 매도 후 관망합니다.")
                    execute_order_kor(KOR_INV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TRIGGER_TOUCHED = "CASH", 0, 0, 0, False
                    save_state_all()
                    continue

                # 기존 AI 추세 반전 청산
                # 4) AI 추세 반전 청산 
                # victor : ai 랑 충돌한 케이스 임. 반대 행동을 함.
                trend_direction = LIVE_CONFIG.get("TREND_DIRECTION", "neutral")
                confidence_score = LIVE_CONFIG.get("CONFIDENCE_SCORE", 0.0)
                opposite_trend = False
                
                if POSITION == "KOR_LEV" and trend_direction == "bearish":
                    opposite_trend = True
                elif POSITION == "KOR_INV" and trend_direction == "bullish":
                    opposite_trend = True
                    
                # 🌟 [수정] 수동 매수 후 AI가 즉시 던지는 것을 방지하는 안전장치
                # 진입(ENTRY_TIME) 후 30분(1800초)이 지나지 않았다면, AI 신호가 반대로 나와도 강제 청산하지 않고 사용자 판단을 최우선시합니다.
                if opposite_trend and confidence_score >= 0.78:
                    if (time.time() - ENTRY_TIME) < 1800:
                        # 30분이 안 지났으면 AI 청산 구간을 안전하게 그냥 통과(패스)시킵니다.
                        pass
                    else:
                        # 30분이 지난 이후에만 AI가 리스크 관리를 위해 강제 청산을 집행할 수 있습니다.
                        log_to_file(f"🔄 [추세 반전 강제 청산] {POSITION} → {trend_direction.upper()} 신호로 전량 매도")
                        send_telegram_message(f"🔄 [추세 반전 감지] {POSITION} 포지션을 강제 청산합니다.\nAI 방향: {trend_direction.upper()} (확신도: {confidence_score*100:.1f}%)")
                        execute_order_kor(KOR_LEV if POSITION == "KOR_LEV" else KOR_INV, "SELL")
                        continue
               
                # 🌟 [수정] % 단위 기반의 하드 스톱 연산 (예: 2.0 이면 평단의 98% 도달 시 매도)
                stop_target_ratio = 1.0 - (hard_stop_percent_config / 100.0)
                if current_price <= BUY_PRICE * stop_target_ratio:
                    execute_order_kor(KOR_LEV if POSITION == "KOR_LEV" else KOR_INV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TRIGGER_TOUCHED = "CASH", 0, 0, 0, False
                    TODAY_LOSS_COUNT += 1

                    # 🌟🌟🌟 연속 3회 손실 시 당일 거래 종료
                    if TODAY_LOSS_COUNT >= 3:
                        IS_RUNNING = False
                        send_telegram_message(f"🚨 [위험 관리] 연속 {TODAY_LOSS_COUNT}회 손실 발생! 오늘 자동 매매를 종료합니다.")
                    save_state_all()
                    continue

                # B. 트레일링 스톱 (익절선 터치 후 최고점 대비 일정 비율 하락 시)
                if TRIGGER_TOUCHED and drop_from_peak >= trailing_buffer:
                    log_to_file(f"📈 [트레이링 스톱] 최고점 대비 {drop_from_peak:.2f}% 하락 익절 청산")
                    execute_order_kor(KOR_LEV if POSITION == "KOR_LEV" else KOR_INV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TRIGGER_TOUCHED = "CASH", 0, 0, 0, False
                    save_state_all()
                    continue

                # C. 횡보 시간 초과 강제 타임아웃 (30분 경과 시 자동 청산)
                if ENTRY_TIME > 0 and (time.time() - ENTRY_TIME) >= (MAX_HOLDING_MINUTES * 60):
                    log_to_file(f"⏱️ [횡보 타임아웃] 보유 시간 {MAX_HOLDING_MINUTES}분 경과로 인한 자동 청산")
                    execute_order_kor(KOR_LEV if POSITION == "KOR_LEV" else KOR_INV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TRIGGER_TOUCHED = "CASH", 0, 0, 0, False
                    save_state_all()
                    continue

                # 🌟 [수정] 실시간 가격 변수들을 인자로 넘겨줍니다.
                check_target_proximity(price_kodex, price_inv)

            # --------------------------------------------------------
            # 2. 신규 진입 로직 (무포지션 현금 상태인 경우)
            # --------------------------------------------------------
            elif POSITION == "CASH":
                trend_direction = LIVE_CONFIG.get("TREND_DIRECTION", "neutral")
                confidence_score = LIVE_CONFIG.get("CONFIDENCE_SCORE", 0.0)
            
                # 반전 직후에는 기준을 낮춰서 빠르게 진입
                entry_threshold = 0.75 if (time.time() - LAST_EXIT_TIME) < 180 else 0.80   # 3분 이내
            
                if confidence_score >= entry_threshold:
                    # 🌟 [120MA 안전판 필터 가동] AI 신호와 120선 정배열 조건이 일치할 때만 스위칭 진입 허용
                    if trend_direction == "bullish" and (curr_price > ma120 or is_upward_cross):
                        if execute_order_kor(KOR_LEV, "BUY"):
                            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_kodex, price_kodex
                            save_state_all()
                            
                    elif trend_direction == "bearish" and (curr_price < ma120 or is_downward_cross):
                        if execute_order_kor(KOR_INV, "BUY"):
                            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
                            save_state_all()
                            
        except Exception as e:
            # 🌟 [보완] 단순히 에러 문자열만 찍지 않고, 어떤 '형태'의 에러 클래스인지 디테일하게 추적하도록 로그 강화
            import traceback
            error_details = traceback.format_exc()
            log_to_file(f"❌ [코어 루프 에러 발생]: {e}\n{error_details}")
            # 🌟 에러 시 데이터 오염 방지를 위해 변수 강제 초기화
            status = "STABLE"
            direction = "NEUTRAL" # 👈 에러 발생 시 추세 판단을 중립으로 강제 리셋
            confidence = 0.0      # 👈 확신도를 0으로 만들어 매매 신호가 안 나가게 함
            
            time.sleep(5)         # 에러 직후에는 API 호출을 잠시 멈춤 (5초 대기)
        
        time.sleep(1)

# ==============================================================================
# 🚀 메인 엔트리 포인트 및 멀티 스레드 분기 기동
# ==============================================================================
if __name__ == "__main__":
    init_db()
    load_config_from_google_sheet()
    
    # 🌟 [추가] 시작 시 토큰을 먼저 강제로 받아 READY_FOR_TRADING을 True로 전환합니다.
    print("🔑 초기 API 접근 토큰 발급 시도...")
    get_access_token() 
        
    sync_initial_balance_on_start()
    
    # 1. 1분 주기 데이터 수집 및 구글 시트 원천 백업 스레드 가동
    threading.Thread(target=data_fetch_and_sheet_sync_worker, daemon=True).start()
    
    # 2. 텔레그램 실시간 리스너 봇 가동
    threading.Thread(target=telegram_bot_loop, daemon=True).start()
    
    # 3. 일일 정기 AI 분석 및 매개변수 가중치 스케줄러 가동
    threading.Thread(target=daily_scheduler_loop, daemon=True).start()
    
    # 4. 계좌 실시간 잔고 상태 동기화 모니터 가동
    threading.Thread(target=balance_monitor_loop, daemon=True).start()
    
    # 5. 실시간 정규장 추적 감시 스레드 가동
    threading.Thread(target=check_and_notify_position_status_worker, daemon=True).start()
    
    try:
        update_logic()  # 기존에 /update 명령어에 연결된 함수
    except Exception as e:
        print(f"자동 업데이트 중 오류 발생: {e}")

    # 메인 코어 무한 루프 진입
    trading_core_loop()