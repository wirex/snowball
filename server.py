# -*- coding: utf-8 -*-
# server.py
# v8.0 (LLM 기반 선제적 추세 추종 예측 엔진 전환 버전)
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

print("Starting Simplified WaveEngine (Gemini-Driven Dynamic Server)...")

# --- [시스템 상수 경로 정의] ---
CONFIG_PATH = '/root/trading/config.json'
STATE_PATH = '/root/trading/trading_state.json'
LOG_FILE = "/root/trading/server.log"
SERVICE_ACCOUNT = "/root/trading/service_account.json"
DB_PATH = '/root/trading/trading_history.db'  # 매매 이력이 영구 저장되는 SQLite DB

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

# --- [🔄 LLM 엔진 대응을 위한 실시간 매개변수 구조 구조 변경] ---
LIVE_CONFIG = {
    'MARKET_STATE': 'RANGE',          
    'TREND_DIRECTION': 'neutral',    # 💡 LLM 선행 판정 추세 방향 (bullish / bearish / neutral)
    'CONFIDENCE_SCORE': 0.5,         # 💡 LLM 확신도 스코어 (0.0 ~ 1.0)
    'SUMMARY': '초기화 상태',
    'TRIGGER_PERCENT': 2.0,          # 익절 트레이링 시작선 (%)
    'TRAILING_STOP_PERCENT': 1.5,    # 최고점 대비 허용 낙폭 버퍼 (%)
    'HARD_STOP_PRICE': 0.97         # 무조건 손절선 비율 (평단가 대비 97%)
}

# 패턴 해제 시 복귀할 기본 베이스라인 설정값
BASELINE_CONFIG = {
    'TRIGGER_PERCENT': 2.0,
    'TRAILING_STOP_PERCENT': 1.5,
    'HARD_STOP_PRICE': 0.97
}

TODAY_BUY_COUNT = 0
TODAY_SELL_COUNT = 0
LAST_TRADE_DATE = datetime.now().strftime("%Y%m%d")

spreadsheet = None

# ==============================================================================
# 💾 SQLite3 데이터베이스 적재 인터페이스 내부 로직
# ==============================================================================
def init_db():
    """데이터베이스 초기화"""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS trade_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                ticker TEXT NOT NULL,
                side TEXT NOT NULL,
                qty INTEGER NOT NULL,
                price REAL NOT NULL,
                pattern TEXT,
                is_simulation INTEGER NOT NULL
            )
        """)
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
        cursor.execute("""
            INSERT INTO trade_history (timestamp, ticker, side, qty, price, pattern, is_simulation)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (timestamp, ticker, side, safe_qty, safe_price, pattern, 1 if is_sim else 0))
        conn.commit()
        conn.close()
        log_to_file(f"💾 [SQLite DB 저장 성공] {side} | {ticker} | {safe_qty}주 | {safe_price:,.0f}원")
    except Exception as e:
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
                time.sleep(75)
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
# 🧠 듀얼 자산 실시간 분봉 빌더 및 비교 연산 분류 엔진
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
        except Exception as e:
            log_to_file(f"⚠️ [시트 동기화 스레드 에러]: {e}")
        time.sleep(60)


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

def fetch_and_prepare_sheet_data():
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

# ==============================================================================
# 🧠 제미나이 마켓 분석 전략 엔진
# ==============================================================================
def request_gemini_market_analysis(df):
    
    data_to_text = df.tail(100).to_string(index=False)

    prompt = (
        "당신은 대한민국 대표 ETF(KODEX 200 지수 ETF / KODEX 인버스) 자동매매 시스템을 위한 최상위 퀀트 전략 생성 AI입니다.\n"
        "제공된 데이터는 핵심 선행 지표인 SK하이닉스(000660)의 최근 1분봉 데이터입니다. 이 시계열 장세를 보고 정밀한 매매 방향과 파라미터를 도출하십시오.\n\n"
        "=================================================\n"
        "[분석 대상 데이터]\n"
        f"{data_to_text}\n"  # 👈 여기에 실제 구글 시트에서 가져온 데이터가 주입됩니다!
        "=================================================\n"
        "[STEP 1: MARKET_STATE 분류]\n"
        "① MARKET_STATE: STRONG_TREND_UP, TREND_UP, RANGE, BREAKOUT, REVERSAL, TREND_DOWN, STRONG_TREND_DOWN, HIGH_VOLATILITY, LOW_VOLATILITY 중 택1\n"
        "② TREND_DIRECTION: 반드시 'bullish' (상승 우세), 'bearish' (하락 우세), 'neutral' (횡보) 중 하나 기재\n"
        "③ CONFIDENCE_SCORE: 최종 확신 수준을 '0.00 ~ 1.00' 사이의 실수값으로 표기 (0.80 이상 시 강력한 추세 트리거)\n"
        "④ SUMMARY: 시장 상황과 주의점을 분석한 친근한 한국어 경어체 요약 문장\n"
        "⑤ TRIGGER_PERCENT: 추적 익절 가동 진입선 레벨 (0.80 ~ 3.50)\n"
        "⑥ TRAILING_STOP_PERCENT: 최고점 대비 허용 낙폭 버퍼 (0.50 ~ 2.50)\n"
        "7 HARD_STOP_PRICE: 평단 대비 절대 강제 손절 비율 (0.970 ~ 0.995)\n\n"

        "=================================================\n"
        "[STEP 2: 출력 규칙]\n"
        "- 반드시 마크다운 코드 블록(```json ... ```)을 사용하여 JSON 데이터만 출력하십시오.\n"
        "- SUMMARY는 시장 상황과 주의점을 친근한 한국어 경어체로 요약해 주세요.\n"
        "- 전후에 그 어떤 설명이나 주석도 포함하지 마십시오."
    )
    # 1. 모델명을 원하는 lite 모델로 변경 (예: gemini-3.5-flash-lite)
    # 2. config 옵션에 response_mime_type="application/json"을 명시적으로 주입
    from google.genai import types
    response = ai_client.models.generate_content(
        model='gemini-3.5-flash',        
        #model='gemini-3.5-flash-lite',  # Lite 모델 지정 할때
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
        df = fetch_and_prepare_sheet_data()
        if df is None or df.empty: 
            log_to_file("⚠️ [AI 스케줄러] 구글 시트(TRADE_SHEET)에 분석할 데이터가 없어 작업을 중단합니다.")
            return

        log_to_file("🧠 제미나이 AI 모델에 시황 분석 요청 중...")
        response = request_gemini_market_analysis(df)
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

        trigger = max(0.80, float(parsed_ai.get("TRIGGER_PERCENT", 2.0)))
        trailing = max(0.50, float(parsed_ai.get("TRAILING_STOP_PERCENT", 1.5)))
        hard_stop = float(parsed_ai.get("HARD_STOP_PRICE", 0.97))

        BASELINE_CONFIG["TRIGGER_PERCENT"] = round(trigger, 3)
        BASELINE_CONFIG["TRAILING_STOP_PERCENT"] = round(trailing, 3) 
        BASELINE_CONFIG["HARD_STOP_PRICE"] = round(hard_stop, 3)

        LIVE_CONFIG["TRIGGER_PERCENT"] = BASELINE_CONFIG["TRIGGER_PERCENT"]
        LIVE_CONFIG["TRAILING_STOP_PERCENT"] = BASELINE_CONFIG["TRAILING_STOP_PERCENT"] 
        LIVE_CONFIG["HARD_STOP_PRICE"] = BASELINE_CONFIG["HARD_STOP_PRICE"]

        # ------------------------------------------------------------------
        # 🔄 [구조 변경 교정] 가로모드 역순 누적 업데이트 안전하게 수행
        # ------------------------------------------------------------------
        trading_sheet = spreadsheet.worksheet("TRADING")
        KST = timezone(timedelta(hours=9))
        now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")

        row_data = [
            now_str,                             # A열: LAST_UPDATED
            LIVE_CONFIG["MARKET_STATE"],         # B열: MARKET_STATE
            LIVE_CONFIG["TREND_DIRECTION"],      # C열: TREND_DIRECTION
            LIVE_CONFIG["CONFIDENCE_SCORE"],     # D열: CONFIDENCE_SCORE
            LIVE_CONFIG["TRIGGER_PERCENT"],      # E열: TRIGGER_PERCENT
            LIVE_CONFIG["TRAILING_STOP_PERCENT"], # F열: TRAILING_STOP_PERCENT
            LIVE_CONFIG["HARD_STOP_PRICE"],      # G열: HARD_STOP_PRICE
            LIVE_CONFIG["SUMMARY"]               # H열: SUMMARY
        ]

        # 🌟 인덱스 에러 방지를 위해 gspread 표준 문법(값, 행번호)으로 교정
        trading_sheet.insert_row(row_data, 2)
        # ------------------------------------------------------------------

        log_to_file(f"✅ AI 분석 반영 완료 -> 방향: {LIVE_CONFIG['TREND_DIRECTION']}, 확신도: {LIVE_CONFIG['CONFIDENCE_SCORE']}")
        send_telegram_message(
            f"🧠 AI 시장 분석 완료\n\n📊 상태 : {LIVE_CONFIG['MARKET_STATE']}\n🎯 방향 : {LIVE_CONFIG['TREND_DIRECTION'].upper()}\n🔥 확신도 : {LIVE_CONFIG['CONFIDENCE_SCORE']:.2f}\n📈 Trigger : {LIVE_CONFIG['TRIGGER_PERCENT']:.2f}%\n📉 Trailing : {LIVE_CONFIG['TRAILING_STOP_PERCENT']:.2f}%\n🛑 Hard Stop : {LIVE_CONFIG['HARD_STOP_PRICE']:.3f}"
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
        creds = Credentials.from_service_account_file("/root/trading/service_account.json", scopes=scope)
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
            BASELINE_CONFIG["HARD_STOP_PRICE"] = float(sheet_dict.get("HARD_STOP_PRICE", 0.97))

            LIVE_CONFIG["MARKET_STATE"] = sheet_dict.get("MARKET_STATE", "RANGE")
            LIVE_CONFIG["TREND_DIRECTION"] = sheet_dict.get("TREND_DIRECTION", "neutral").lower()
            LIVE_CONFIG["CONFIDENCE_SCORE"] = float(sheet_dict.get("CONFIDENCE_SCORE", 0.5))
            LIVE_CONFIG["SUMMARY"] = sheet_dict.get("SUMMARY", "")
            LIVE_CONFIG["TRIGGER_PERCENT"] = BASELINE_CONFIG["TRIGGER_PERCENT"]
            LIVE_CONFIG["TRAILING_STOP_PERCENT"] = BASELINE_CONFIG["TRAILING_STOP_PERCENT"]
            LIVE_CONFIG["HARD_STOP_PRICE"] = BASELINE_CONFIG["HARD_STOP_PRICE"]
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
            actual_lev_qty = get_actual_hold_qty(KOR_LEV)
            actual_inv_qty = get_actual_hold_qty(KOR_INV)
            
            if actual_lev_qty > 0 and (POSITION != "KOR_LEV" or QUANTITY != actual_lev_qty):
                if POSITION == "CASH" and BUY_PRICE <= 0: BUY_PRICE = get_current_price_kor(KOR_LEV) or 0
                POSITION, QUANTITY, PEAK_PRICE = "KOR_LEV", actual_lev_qty, max(PEAK_PRICE, BUY_PRICE)
                save_state_all()
            elif actual_inv_qty > 0 and (POSITION != "KOR_INV" or QUANTITY != actual_inv_qty):
                if POSITION == "CASH" and BUY_PRICE <= 0: BUY_PRICE = get_current_price_kor(KOR_INV) or 0
                POSITION, QUANTITY, PEAK_PRICE = "KOR_INV", actual_inv_qty, max(PEAK_PRICE, BUY_PRICE)
                save_state_all()
            elif actual_lev_qty == 0 and actual_inv_qty == 0 and POSITION != "CASH":
                POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE = "CASH", 0, 0, 0
                save_state_all()
        except: pass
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
    
    # 💡 국내주식 잔고조회 API 주소 및 TR_ID 세팅
    url = f"{CONFIG.get('URL_BASE')}/uapi/domestic-stock/v1/trading/inquire-balance"
    
    # 모의투자와 실전투자 TR_ID 구분 (일반적으로 실전은 'TTTC8434R', 모의는 'VTTC8434R')
    tr_id = "TTTC8434R" if "mock" not in CONFIG.get('URL_BASE', '') else "VTTC8434R"
    
    headers = {
        "content-type": "application/json", 
        "authorization": f"Bearer {tok}", 
        "appKey": CONFIG['APP_KEY'], 
        "appSecret": CONFIG['APP_SECRET'], 
        "tr_id": tr_id
    }
    
    # 계좌번호 분할 (보통 앞 8자리, 뒤 2자리)
    cano = CONFIG['CANO']
    acnt_prdt_cd = CONFIG.get('ACNT_PRDT_CD', '01')
    
    params = {
        "CANO": cano,
        "ACNT_PRDT_CD": acnt_prdt_cd,
        "AFHR_FLG": "N",
        "OFR_HEXM_DIV_CD": "N",
        "PRCS_DVSN": "01", # 01: 대출포함 전체
        "CTX_AREA_FK100": "",
        "CTX_AREA_NK100": ""
    }
    
    try:
        res = requests.get(url, headers=headers, params=params, timeout=10).json()
        output_list = res.get('output1', [])
        
        # 보유 종목 리스트를 돌며 매칭되는 티커의 평단가(pchs_avg_pric) 추출
        for item in output_list:
            if item.get('pdno') == ticker:
                return float(item.get('pchs_avg_pric', 0.0)) # pchs_avg_pric = 매입평균가격
                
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
    
    if IS_SIMULATION:
        sim_price = get_current_price_kor(ticker) or 0.0
        if side == "BUY":
            QUANTITY += 10
            TODAY_BUY_COUNT += 1
            BUY_PRICE = sim_price
            PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE)
            ENTRY_TIME = time.time()       
            # 💡 진입 시점 타임스탬프 기록
            TRIGGER_TOUCHED = False       
            # 💡 본전 스톱용 플래그 리셋
            # 💡 [보완] 시뮬레이션 매수 체결 알림 추가
            send_telegram_message(f"🤖 [가상 매매-롱] {ticker} 진입 완료\n평단가: {BUY_PRICE:,.0f}원")
        else:
            QUANTITY, BUY_PRICE, PEAK_PRICE, ENTRY_TIME, TRIGGER_TOUCHED = 0, 0, 0, 0.0, False
            TODAY_SELL_COUNT += 1
        log_trade_to_db(ticker, side, QUANTITY or 10, sim_price, "GEMINI_SIGNAL", is_sim=True)
        return True

    tok = get_access_token()
    if not tok: return False

    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
    tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"
    headers = {"content-type": "application/json", "authorization": f"Bearer {tok}", "appKey": CONFIG['APP_KEY'], "appSecret": CONFIG['APP_SECRET'], "tr_id": tr_id, "custtype": "P"}
    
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

    body = {"CANO": CONFIG['CANO'], "ACNT_PRDT_CD": CONFIG['ACNT_PRDT_CD'], "PDNO": ticker, "ORD_QTY": str(qty), "ORD_UNPR": "0", "ORD_DVSN": "01"}
    try:
        res = requests.post(url, headers=headers, json=body, timeout=4).json()
        if res.get("rt_cd") == "0":
            current_price_kor = get_current_price_kor(ticker) or 0.0
            if side == "BUY":
                BUY_PRICE = current_price_kor
                QUANTITY = int(qty)
                PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE)
                TODAY_BUY_COUNT += 1
                ENTRY_TIME = time.time()       
                TRIGGER_TOUCHED = False       
                send_telegram_message(f"🚀 [실전 매매] {ticker} 진입 완료\n• 평단: {BUY_PRICE:,.0f}원")
            else:
                QUANTITY, BUY_PRICE, PEAK_PRICE, ENTRY_TIME, TRIGGER_TOUCHED = 0, 0, 0, 0.0, False
                TODAY_SELL_COUNT += 1
                send_telegram_message(f"📉 [매도 체결] {ticker} 전량 청산 완료")
            save_state_all()
            log_trade_to_db(ticker, side, qty, current_price_kor, "GEMINI_SIGNAL", is_sim=False)
            return True
    except: pass
    return False

def send_telegram_message(msg):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/sendMessage"
    try: requests.post(url, json={"chat_id": CONFIG['CHAT_ID'], "text": msg}, timeout=5)
    except: pass

def get_available_cash(ticker="069500"):
    bal = inquire_possible_order(ticker)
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
            if (9 * 60 <= now_kst.hour * 60 + now_kst.minute < 15 * 60 + 30):
                if now_kst.minute != last_min:
                    last_min = now_kst.minute
                    if POSITION != "CASH" and QUANTITY > 0:
                        active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
                        current_price = get_current_price_kor(active_ticker)
                        if current_price and BUY_PRICE > 0:
                            profit_pct = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                            
                            # 💰 금액 관련 연산 추가
                            total_buy_amt = BUY_PRICE * QUANTITY      # 총 매수 금액 (원금)
                            total_eval_amt = current_price * QUANTITY  # 현재 평가 금액
                            
                            # 텔레그램 메시지 포맷 고도화
                            msg = (
                                f"📊 [포지션 추적]\n"
                                f"• 종목: {POSITION}\n"
                                f"• 수량: {QUANTITY:,}주\n"
                                f"• 평단가: {BUY_PRICE:,.0f}원\n"
                                f"• 현재가: {current_price:,.0f}원\n"
                                f"━━━━━━━━━━━━━━━━━━\n"
                                f"• 매수금액: {total_buy_amt:,.0f}원\n"
                                f"• 평가금액: {total_eval_amt:,.0f}원\n"
                                f"• 수익률: {profit_pct:+.2f}%"
                            )
                            send_telegram_message(msg)
                    else:
                        send_telegram_message(f"🟢 [매수 대기 중]\n• 대기 상태 유지\n• 계좌 잔액: {get_available_cash('069500'):,.0f} 원")
        except Exception as e:
            print(f"⚠️ [추적 예외]: {e}")
        time.sleep(30)

def update_logic():
    global POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE
    
    live_lev_qty = get_actual_hold_qty(KOR_LEV)
    live_inv_qty = get_actual_hold_qty(KOR_INV)
    
    # 1. KODEX 레버리지 잔고가 있는 경우
    if live_lev_qty > 0:
        POSITION = "KOR_LEV"
        QUANTITY = int(live_lev_qty)
        
        # 🌟 현재가가 아닌 실제 '매수 평단가'를 가져옵니다.
        actual_price = get_actual_buy_price(KOR_LEV)
        
        # 만약 API 오류로 0이 오면 차선책으로 현재가라도 가져와 방어
        if actual_price <= 0:
            actual_price = get_current_price_kor(KOR_LEV) or 1.0
            
        BUY_PRICE = actual_price
        PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE) # 고점 갱신 초기화
        log_to_file(f"🔄 [잔고 복구 완료] 레버리지 {QUANTITY}주 보유 중 / 평단가: {BUY_PRICE:,.0f}원")

    # 2. KODEX 인버스 잔고가 있는 경우
    elif live_inv_qty > 0:
        POSITION = "KOR_INV"
        QUANTITY = int(live_inv_qty)
        
        # 🌟 실제 '매수 평단가'를 가져옵니다.
        actual_price = get_actual_buy_price(KOR_INV)
        
        if actual_price <= 0:
            actual_price = get_current_price_kor(KOR_INV) or 1.0
            
        BUY_PRICE = actual_price
        PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE)
        log_to_file(f"🔄 [잔고 복구 완료] 인버스 {QUANTITY}주 보유 중 / 평단가: {BUY_PRICE:,.0f}원")
        
    else:
        POSITION = "CASH"
        QUANTITY = 0
        BUY_PRICE = 0
        PEAK_PRICE = 0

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
                    send_telegram_message("▶️ [시스템 가동] LLM 선행예측 매매 추적 시작.")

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
                        #    

                        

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
                        f"⚙️ [상태 브리핑]\n"
                        f"• 엔진 상태: {run_txt}\n"
                        f"• 매매 모드: {mode_txt}\n"
                        f"• 현재 포지션: {pos_txt}\n"
                        f"• 현재 수익률: {profit_string}\n"
                        f"• 진입 평단가: {f'{BUY_PRICE:,.0f}원' if BUY_PRICE > 0 else '없음'}\n"
                        f"• 현재 보유수량: {QUANTITY}개\n\n"
                        f"🧭 [AI 분석 국면]\n"
                        f"• 시장 상태: {LIVE_CONFIG.get('MARKET_STATE', 'UNKNOWN')}\n"
                        f"• 예측 방향: {LIVE_CONFIG.get('TREND_DIRECTION', 'neutral').upper()}\n"
                        f"• 신호 확신도: {LIVE_CONFIG.get('CONFIDENCE_SCORE', 0.0):.2f}\n"
                        f"• AI 시황 요약: {LIVE_CONFIG.get('SUMMARY', '정보 없음')}\n\n"
                        f"💰 [실시간 계좌 잔액]\n"
                        f"• 예수금(원화): {get_available_cash('069500'):,.0f} 원\n\n"
                        f"💡 [적용한 파라미터]\n"
                        f"• 익절선 (TRIGGER): {LIVE_CONFIG.get('TRIGGER_PERCENT') or 2.0}%\n"
                        f"• 추적손절 (TRAILING): {LIVE_CONFIG.get('TRAILING_STOP_PERCENT') or 1.5}%\n"
                        f"• 절대손절 (HARD_STOP): {LIVE_CONFIG.get('HARD_STOP_PRICE') or 0.97:.3f}"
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
                        f"• /help : 명령어 가이드라인 표시 (현재 화면)\n"
                        f"━━━━━━━━━━━━━━━━━━\n"
                        f"💡 모든 명령어는 대소문자를 구분하지 않으며, 정규장 외 시간에 수동 매수 시 작동이 제한될 수 있습니다."
                    )
                    send_telegram_message(help_msg)
            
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
        "09:05", "09:11", "09:17", "09:23", "09:29", "09:35", "09:41", "09:47", "09:53", "09:59",
        
        # 2. 오전장 메인 추세 추적 구간 (10:10 ~ 11:30)
        "10:10", "10:20", "10:30", "10:40", "10:50", "11:00", "11:10", "11:20", "11:30",
        
        # 3. 점심 및 횡보 완화 구간 (11:30 ~ 13:30)
        "12:00", "12:30", "13:00", "13:30",
        
        # 4. 오후장 수급 재유입 구간 (13:40 ~ 14:30)
        "13:40", "13:50", "14:00", "14:10", "14:20", "14:30",
        
        # 5. 장마감 직전 변동성 대응 구간 (14:36 ~ 15:20)
        "14:36", "14:42", "14:48", "14:54", "15:00", "15:06", "15:12", "15:20"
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
                
            now_kst = datetime.now(timezone.utc).astimezone(KST)
            if not (9 * 60 <= now_kst.hour * 60 + now_kst.minute < 15 * 60 + 30):
                time.sleep(1)
                continue
            
            # 1. 자산별 시세 실시간 확보
            price_kodex = get_current_price_kor(KOR_LEV)
            price_inv = get_current_price_kor(KOR_INV)
            
            # 🌟 [보완] None 이거나 0 이하인 데이터가 들어오면 루프 안전하게 패스
            if price_kodex is None or price_inv is None or price_kodex <= 0 or price_inv <= 0:
                time.sleep(1)
                continue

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
                # 15시 20분 = 15 * 60 + 20 = 920분
                current_minute_kv = now_kst.hour * 60 + now_kst.minute
                if current_minute_kv >= 920:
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
                hard_stop_line = LIVE_CONFIG.get('HARD_STOP_PRICE', 0.97)

                if profit_pct >= trigger_line: 
                    TRIGGER_TOUCHED = True

                # A. 하드 스톱 (절대 손절선 무너짐 대응)
                if current_price <= BUY_PRICE * hard_stop_line:
                    log_to_file(f"🛑 [HARD STOP] 손절 비율 도달로 시장가 전량 청산")
                    execute_order_kor(KOR_LEV if POSITION == "KOR_LEV" else KOR_INV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TRIGGER_TOUCHED = "CASH", 0, 0, 0, False
                    TODAY_LOSS_COUNT += 1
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
                
                if confidence_score >= 0.8:
                    if trend_direction == "bullish":
                        if execute_order_kor(KOR_LEV, "BUY"):
                            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_kodex, price_kodex
                            save_state_all()
                            
                    elif trend_direction == "bearish":
                        if execute_order_kor(KOR_INV, "BUY"):
                            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
                            save_state_all()
                            
        except Exception as e:
            # 🌟 [보완] 단순히 에러 문자열만 찍지 않고, 어떤 '형태'의 에러 클래스인지 디테일하게 추적하도록 로그 강화
            import traceback
            error_details = traceback.format_exc()
            log_to_file(f"❌ [코어 루프 에러 발생]: {e}\n{error_details}")
            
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
    # threading.Thread(target=daily_scheduler_loop, daemon=True).start()
    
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