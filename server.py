# -*- coding: utf-8 -*-
# server.py
# 7.1.1 (승률 55% 고지 달성을 위한 4대 필터링 및 방어 시스템 결합 버전 - chatGPT 제안 수렴.)
import os
import sys
import time
import json
import requests
import threading
import sqlite3  # SQLite3 모듈 명시적 추가
import pandas as pd
import gspread
import re  # 정규식 re 모듈 유지
import math

from google.api_core.exceptions import GoogleAPIError
from google.oauth2.service_account import Credentials
from google import genai  # 신형 google.genai 패키지 유지
from datetime import datetime, timedelta, timezone

# 출력 라인 버퍼링 해제
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

print("Starting WaveEngine Dynamic Hybrid Server (v7.1.0 Win-Rate Booster)...")

# 시스템 상수 경로 정의
CONFIG_PATH = '/root/trading/config.json'
STATE_PATH = '/root/trading/trading_state.json'
LOG_FILE = "/root/trading/server.log"
SERVICE_ACCOUNT = "/root/trading/service_account.json"
DB_PATH = '/root/trading/trading_history.db'  # 💾 SQLite DB 경로 추가

# 알림 도배 방지용 플래그
ALREADY_NOTIFIED_TARGET = False

# ==============================================================================
# 🎯 타겟 종목 및 선행 지표 모니터링 종목 정의
# ==============================================================================
# KOR_MONITOR = "005930"        # 💡 선행 지표 모니터링: 삼성전자
# KOR_MONITOR_NAME = "(삼성전자)"
KOR_MONITOR = "000660"        # 💡 선행 지표 모니터링: SK하이닉스로 전면 교체!
KOR_MONITOR_NAME = "(SK하이닉스)"

# 매매하실 타겟에 따라 아래 둘 중 하나만 주석을 해제하여 사용하세요.
KOR_LEV = "069500"            # 타겟 1: KODEX 200 (현재 기본값)
# KOR_LEV = "122630"          # 타겟 2: KODEX 레버리지 
KOR_LEV_NAME = "(KODEX 200 계열)"

# 기존 인버스 변수는 구조 유지를 위해 KODEX 인버스
KOR_INV = "114800"            
KOR_INV_NAME = "(KODEX 인버스)"


# 수동 및 자동 매매 글로벌 관리 플래그
TODAY_LOSS_COUNT = 0
KOR_PRICE_HISTORY = []

# ==============================================================================
# ⏱️ [승률 부스터 고도화] 포지션 타임아웃 및 본전 스톱 추적 제어 장치
# ==============================================================================
ENTRY_TIME = 0.0              # 💡 [전략 1] 시간 기반 타임아웃 처리를 위한 진입 타임스탬프
TRIGGER_TOUCHED = False       # 💡 [전략 3] 익절 트리거 도달 여부를 기록하는 실시간 플래그
MAX_HOLDING_MINUTES = 30      # 💡 지루한 횡보장에 털리지 않기 위한 최대 보유 시간 (분 단위)

# ==============================================================================
# 🔄 [배열 확장] SK하이닉스와 KODEX 200을 동시에 감시하기 위한 듀얼 히스토리 저장소
# ==============================================================================
SK_MINUTE_HISTORY = []         # SK하이닉스 실시간 분봉 히스토리 (최대 15개 봉)
KODEX_MINUTE_HISTORY = []      # KODEX 200 실시간 분봉 히스토리 (최대 15개 봉)

# 💡 [최소 유지 시간 도입] 실시간 패턴의 시작 시간과 상태를 추적하기 위한 관리용 변수
PATTERN_STREAK = {
    "last_pattern": "NORMAL",
    "first_detected_time": 0.0
}

# 전역 가중치 변수 초기값 가이드라인 (시트 연동용)
LIVE_CONFIG = {
    'MARKET_STATE': 'RANGE',
    'CONFIDENCE': 50,
    'SUMMARY': '초기화 상태',
    'TRIGGER_PERCENT': 2.0,
    'TRAILING_STOP_PERCENT': 1.5,
    'HARD_STOP_PRICE': 0.97,
    'DYNAMIC_PATTERN': 'NORMAL' 
    # 💡 실시간 분봉 패턴 상태 기록 필드
}

# 기본 베이스라인 스냅샷 (패턴 해제 시 복귀용)
BASELINE_CONFIG = {
    'TRIGGER_PERCENT': 2.0,
    'TRAILING_STOP_PERCENT': 1.5,
    'HARD_STOP_PRICE': 0.97
}

TODAY_BUY_COUNT = 0
TODAY_SELL_COUNT = 0

LAST_TRADE_DATE = datetime.now().strftime("%Y%m%d")
LAST_TELEGRAM_STATE = ""

# 스레드 간 안전 공유를 위한 지표 저장소 (ADX 및 국면 판정 필드 추가)
LATEST_INDICATORS = {
    "ma_is_bull": True,
    "macd_is_bull": True,
    "curr_k": 50.0, "curr_d": 50.0, "prev_k": 50.0, "prev_d": 50.0,
    "market_momentum": "NEUTRAL",
    "adx_value": 20.0,              # 📈 새로 추가된 ADX 추세 강도 값
    "market_regime": "RANGE_MODE",  # 🧭 분기 결정 엔진용 최종 상태 필드 (TREND_MODE / RANGE_MODE)
    "updated": False,
    "validated_pattern": "NORMAL" 
}

# ==============================================================================
# 💾 SQLite3 데이터베이스 적재 인터페이스 내부 로직
# ==============================================================================
def init_db():
    """데이터베이스 및 매매 이력 테이블 초기화"""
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
    """주문 성공 시 영구 히스토리 DB 레코드 인서트"""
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
        log_to_file(f"💾 [SQLite DB 저장 성공] {side} | {ticker} | {qty}주 | {price:,.0f}원")
    except Exception as e:
        log_to_file(f"❌ [SQLite DB 저장이 실패했습니다]: {e}")


def reset_daily_trade_counter():
    """날짜가 바뀌면 일일 매매 카운터 초기화"""
    global LAST_TRADE_DATE, TODAY_BUY_COUNT, TODAY_SELL_COUNT
    today = datetime.now().strftime("%Y%m%d")
    if today != LAST_TRADE_DATE:
        LAST_TRADE_DATE = today
        TODAY_BUY_COUNT = 0
        TODAY_SELL_COUNT = 0
        log_to_file("📅 날짜 변경 감지 → 일일 매매 카운터 초기화")

# ==============================================================================
# 🔍 로컬 config.json 로더
# ==============================================================================
def load_config():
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

# 신형 구글 제미나이 Client 인증 초기화 유지
if CONFIG.get("GEMINI_API_KEY"):
    ai_client = genai.Client(api_key=CONFIG.get("GEMINI_API_KEY"))
    print("🟢 [Gemini AI] 신형 API 인증 설정 완료.")
else:
    print("⚠️ [Gemini AI] API_KEY가 config.json에 누락되었습니다.")

# 고도화된 API 인증 엔진 (Lock 보호 및 초기화 안전장치)
def get_access_token():
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME, READY_FOR_TRADING
    if ACCESS_TOKEN and time.time() < TOKEN_EXPIRE_TIME - 600:
        READY_FOR_TRADING = True
        return ACCESS_TOKEN
    
    with TOKEN_LOCK:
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
    """프로그램 시작 시 한국투자증권 계좌의 레버리지 및 인버스 잔고를 모두 원격 조회하여 완벽 동기화합니다."""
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
    except Exception as e:
        log_to_file(f"❌ 초기 잔고 동기화 중 예외 발생: {e} -> 기존 상태 유지")

# ==============================================================================
# 🧠 [배열 확장 및 진화] 듀얼 자산 실시간 분봉 빌더 및 비교 연산 분류 엔진
# ==============================================================================
def update_dual_minute_history(ticker, current_price):
    """지정된 자산(하이닉스 또는 KODEX)의 1분봉 데이터를 간이 빌드하여 각각의 큐를 독립적으로 갱신합니다."""
    global SK_MINUTE_HISTORY, KODEX_MINUTE_HISTORY
    now_sec = time.time()
    current_minute_floor = int(now_sec / 60) * 60

    # 대상 히스토리 선택
    history_target = SK_MINUTE_HISTORY if ticker == KOR_MONITOR else KODEX_MINUTE_HISTORY

    if not history_target or history_target[-1]['minute'] != current_minute_floor:
        new_candle = {
            'minute': current_minute_floor, open: current_price, 'high': current_price, 'low': current_price, 'close': current_price, 'volume': 1
        }
        history_target.append(new_candle)
        if len(history_target) > 15: 
            history_target.pop(0)
    else:
        candle = history_target[-1]
        candle['high'] = max(candle['high'], current_price)
        candle['low'] = min(candle['low'], current_price)
        candle['close'] = current_price
        candle['volume'] += 1

def classify_dual_asset_pattern():
    """SK하이닉스와 KODEX 200의 분봉 히스토리 배열 2개를 상호 연산 비교하여 패턴에 맞춰 파라미터 임계값을 실시간 보정합니다."""
    global SK_MINUTE_HISTORY, KODEX_MINUTE_HISTORY, LIVE_CONFIG, BASELINE_CONFIG
    
    # 두 배열 모두 최소 판정 프레임 개수가 확보되어야 연산 가능
    if len(SK_MINUTE_HISTORY) < 6 or len(KODEX_MINUTE_HISTORY) < 6:
        return "NORMAL"

    # 1. SK하이닉스 데이터 프레임 매트릭스 변환 및 지형 추출
    sk_closes = [c['close'] for c in SK_MINUTE_HISTORY]
    sk_highs = [c['high'] for c in SK_MINUTE_HISTORY]
    sk_lows = [c['low'] for c in SK_MINUTE_HISTORY]
    
    # 2. KODEX 200 데이터 프레임 매트릭스 변환 및 지형 추출
    kx_closes = [c['close'] for c in KODEX_MINUTE_HISTORY]
    kx_highs = [c['high'] for c in KODEX_MINUTE_HISTORY]
    kx_lows = [c['low'] for c in KODEX_MINUTE_HISTORY]

    # 최근 3분 및 6분의 지형 구조 분석 (하이닉스)
    sk_max_h_last = max(sk_highs[-3:])
    sk_min_l_last = min(sk_lows[-3:])
    sk_max_h_prev = max(sk_highs[-6:-3])
    sk_min_l_prev = min(sk_lows[-6:-3])

    # 최근 3분 및 6분의 지형 구조 분석 (KODEX 200)
    kx_max_h_last = max(kx_highs[-3:])
    kx_min_l_last = min(kx_lows[-3:])
    kx_max_h_prev = max(kx_highs[-6:-3])
    kx_min_l_prev = min(kx_lows[-6:-3])

    # 최근 3분간의 동조화 수익률 계산 (서로 비교 연산의 핵심 요소)
    sk_return_3m = (sk_closes[-1] - sk_closes[-3]) / sk_closes[-3]
    kx_return_3m = (kx_closes[-1] - kx_closes[-3]) / kx_closes[-3]

    # 1️⃣ 듀얼 V자 반등 (Co-V-Reversal) 판정
    # 선행 지표(하이닉스)와 추종 지표(KODEX)가 둘 다 직전 낙폭 대비 강한 복원력을 가질 때 (동조화 폭발 진입)
    sk_total_drop = (sk_max_h_prev - sk_min_l_last)
    sk_immediate_return = (sk_closes[-1] - sk_lows[-1])
    
    kx_total_drop = (kx_max_h_prev - kx_min_l_last)
    kx_immediate_return = (kx_closes[-1] - kx_lows[-1])

    # 1️⃣ 듀얼 V자 반등 (Co-V-Reversal) 판정
    if (sk_total_drop > (sk_closes[-1] * 0.005) and sk_immediate_return >= (sk_total_drop * 0.618)) and \
       (kx_total_drop > (kx_closes[-1] * 0.003) and kx_immediate_return >= (kx_total_drop * 0.618)):
        if LIVE_CONFIG['DYNAMIC_PATTERN'] != "V_REVERSAL":
            log_to_file("🚨 [듀얼 패턴 감지] 하이닉스 & KODEX 200 동시 초강력 V자 반등 포착! 임계값 0.25% 긴급 하향 가속")
        LIVE_CONFIG['DYNAMIC_PATTERN'] = "V_REVERSAL"
        LIVE_CONFIG['TRIGGER_PERCENT'] = 0.25  
        return "V_REVERSAL"

    # 2️⃣ 괴리형 수렴 (Spread Convergence / Squeeze) 판정
    # 두 자산 모두 변동성이 극도로 축소되며 삼각 수렴을 거치고 있으면서 상호 간의 방향 타점이 압축될 때
    sk_amplitude_pct = (sk_max_h_last - sk_min_l_last) / sk_closes[-1] * 100
    kx_amplitude_pct = (kx_max_h_last - kx_min_l_last) / kx_closes[-1] * 100

    if sk_max_h_last < sk_max_h_prev and sk_min_l_last > sk_min_l_prev and \
       kx_max_h_last < kx_max_h_prev and kx_min_l_last > kx_min_l_prev:
        if sk_amplitude_pct < 0.15 and kx_amplitude_pct < 0.12:
            if LIVE_CONFIG['DYNAMIC_PATTERN'] != "CONVERGENCE":
                log_to_file("💤 [듀얼 패턴 감지] 두 자산 동시 삼각 수렴 진입. 완충지대 가동 및 돌파 스나이핑 세팅")
            LIVE_CONFIG['DYNAMIC_PATTERN'] = "CONVERGENCE"
            LIVE_CONFIG['TRIGGER_PERCENT'] = max(0.3, BASELINE_CONFIG['TRIGGER_PERCENT'] * 0.7) 
            return "CONVERGENCE"

    # 3️⃣ 비동조 확산 (De-Sync Expansion / Megaphone) 판정
    # 하이닉스는 고점을 깨는데 KODEX는 저점을 깨거나, 두 배열의 진폭 방향이 엇갈리며 비정상 노이즈가 난무할 때
    if (sk_max_h_last > sk_max_h_prev and sk_min_l_last < sk_min_l_prev) or \
       (kx_max_h_last > kx_max_h_prev and kx_min_l_last < kx_min_l_prev) or \
       (sk_return_3m * kx_return_3m < 0 and (abs(sk_return_3m) > 0.003 or abs(kx_return_3m) > 0.002)):
        if LIVE_CONFIG['DYNAMIC_PATTERN'] != "EXPANSION":
            log_to_file("⚠️ [듀얼 패턴 감지] 하이닉스-KODEX 간 디싱크 및 확산 메가폰 발생! 타점 3%로 대폭 상향 방어 차단")
        LIVE_CONFIG['DYNAMIC_PATTERN'] = "EXPANSION"
        LIVE_CONFIG['TRIGGER_PERCENT'] = 3.0  
        LIVE_CONFIG['TRAILING_STOP_PERCENT'] = max(2.5, BASELINE_CONFIG['TRAILING_STOP_PERCENT'] * 1.5) 
        return "EXPANSION"

    # 4️⃣ 초동조 강력 발산 (Perfect Synchronized Divergence) 판정
    # 선행(하이닉스)과 타겟(KODEX)의 계단식 배열 방향이 완벽히 일치하여 한쪽으로 직진 레이스를 달릴 때
    sk_up_dive = all(sk_closes[i] > sk_closes[i-1] for i in range(-3, 0)) and (sk_closes[-1] > sk_closes[-4] * 1.003)
    kx_up_dive = all(kx_closes[i] > kx_closes[i-1] for i in range(-3, 0)) and (kx_closes[-1] > kx_closes[-4] * 1.002)
    
    sk_down_dive = all(sk_closes[i] < sk_closes[i-1] for i in range(-3, 0)) and (sk_closes[-1] < sk_closes[-4] * 0.997)
    kx_down_dive = all(kx_closes[i] < kx_closes[i-1] for i in range(-3, 0)) and (kx_closes[-1] < kx_closes[-4] * 0.998)

    if (sk_up_dive and kx_up_dive) or (sk_down_dive and kx_down_dive):
        LIVE_CONFIG['TRIGGER_PERCENT'] = 0.35  
        return "DIVERGENCE"

    return "NORMAL"

# ==============================================================================
# 📈 하이브리드 기울기 및 마이크로 모멘텀 분석 엔진
# ==============================================================================
def get_kospi200_futures_momentum():
    """코스피 지수 실시간 일일 상승/하락 사인을 분석하여 추세를 파악합니다."""
    tok = get_access_token()
    if not tok: return "NEUTRAL"
    url = f"{CONFIG.get('URL_BASE')}/uapi/domestic-stock/v1/quotations/inquire-price"
    headers = {
        "content-type": "application/json", "authorization": f"Bearer {tok}",
        "appKey": CONFIG['APP_KEY'], "appSecret": CONFIG['APP_SECRET'], "tr_id": "FHKST01010100"
    }
    # get_kospi200_futures_momentum 함수를 작성 중이시라면, 
    # 3개월마다 만기월 코드를 수동으로 바꾸는 것보다 10100을 종목코드로 입력하여 
    # 연결선물(최근월물) 시세를 받아오도록 구현하는 것이 가장 안전하고 자동화에 유리합니다.
    params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "10100"}
    try:
        res = requests.get(url, headers=headers, params=params, timeout=10).json()
        sign = res.get('output', {}).get('prdy_vrss_sign', '3')
        if sign in ['1', '2']: return "BULL"
        elif sign in ['4', '5']: return "BEAR"
    except Exception as e:
        log_to_file(f"⚠️ [모멘텀 분석 에러]: {e}")
    return "NEUTRAL"

def check_micro_momentum(current_price):
    """시간 축(dt)을 반영한 속도 및 가속도를 계산하여 폭등/투매를 감지합니다."""
    global KOR_PRICE_HISTORY
    current_time = time.time()
    
    KOR_PRICE_HISTORY.append((current_price, current_time))
    if len(KOR_PRICE_HISTORY) > 10: 
        KOR_PRICE_HISTORY.pop(0)
    
    if len(KOR_PRICE_HISTORY) < 5: 
        return "NORMAL"
        
    p_curr, t_curr = KOR_PRICE_HISTORY[-1]    
    p_prev, t_prev = KOR_PRICE_HISTORY[-2]    
    p_short, t_short = KOR_PRICE_HISTORY[-5]  
    
    dt_immediate = t_curr - t_prev
    dt_short = t_curr - t_short
    
    if dt_immediate <= 0 or dt_short <= 0:
        return "NORMAL"
        
    # 초당 변동률(%) 단위 가속도 산출
    immediate_velocity = ((p_curr - p_prev) / p_prev * 100) / dt_immediate
    short_term_velocity = ((p_curr - p_short) / p_short * 100) / dt_short
    
    # 임계값 설정
    IMMEDIATE_CRASH_LIMIT = -0.045  
    SHORT_CRASH_LIMIT     = -0.030  
    IMMEDIATE_PUMP_LIMIT  = 0.045   
    SHORT_PUMP_LIMIT      = 0.030   
    
    if immediate_velocity <= IMMEDIATE_CRASH_LIMIT or short_term_velocity <= SHORT_CRASH_LIMIT:
        return "CRASH_PANIC"
    elif immediate_velocity >= IMMEDIATE_PUMP_LIMIT or short_term_velocity >= SHORT_PUMP_LIMIT:
        return "ROCKET_PUMP"
        
    return "NORMAL"

# ==============================================================================
# 📥 백그라운드 지표 계산 스레드
# ==============================================================================
def background_indicator_worker():
    """5초마다 백그라운드에서 기술적 지표 및 ADX를 연산하여 시장 국면 모드를 최종 판정함 (한투 패치 1회 한정 및 시트 1분 락)"""
    global LATEST_INDICATORS, LIVE_CONFIG
    log_to_file("🤖 [백그라운드 지표 스레드] 가동 시작")
    
    last_sheet_update_time = 0.0  
    # ⏳ 구글 시트 쓰기 무차별 도배 방지용 시간 추적 타임 캐시
    
    while True:
        try:
            if not READY_FOR_TRADING:
                time.sleep(2)
                continue
            
            # 💡 [핵심 최적화] 한투 API 호출은 여기서 '단 1번만' 수행하여 순수 df 구조를 만듭니다.
            df = fetch_minutes_only_from_kor(KOR_MONITOR)
            
            if df is not None and not df.empty:
                # 💡 [핵심 최적화] 가져온 df를 재활용하여 중복 API 요청 없이 연산 지표 도출
                curr_k, curr_d, prev_k, prev_d = calculate_stochastic_slow(df)
                trend_indicators = calculate_ma_and_macd(df)
                momentum = get_kospi200_futures_momentum()
                
                # 📈 분봉 데이터 프레임을 활용한 정밀 ADX 지표 계산 로직
                adx_val = 20.0
                if len(df) >= 20:
                    try:
                        df_adx = df.copy()
                        df_adx['stck_prpr'] = pd.to_numeric(df_adx['stck_prpr'])
                        df_adx['stck_hgpr'] = pd.to_numeric(df_adx['stck_hgpr'])
                        df_adx['stck_lwpr'] = pd.to_numeric(df_adx['stck_lwpr'])
                        
                        df_adx['prev_clpr'] = df_adx['stck_prpr'].shift(1)
                        df_adx['tr1'] = df_adx['stck_hgpr'] - df_adx['stck_lwpr']
                        df_adx['tr2'] = abs(df_adx['stck_hgpr'] - df_adx['prev_clpr'])
                        df_adx['tr3'] = abs(df_adx['stck_lwpr'] - df_adx['prev_clpr'])
                        df_adx['tr'] = df_adx[['tr1', 'tr2', 'tr3']].max(axis=1)
                        
                        df_adx['up_move'] = df_adx['stck_hgpr'] - df_adx['stck_hgpr'].shift(1)
                        df_adx['dn_move'] = df_adx['stck_lwpr'].shift(1) - df_adx['stck_lwpr']
                        
                        df_adx['plus_dm'] = df_adx.apply(lambda r: r['up_move'] if (r['up_move'] > r['dn_move'] and r['up_move'] > 0) else 0.0, axis=1)
                        df_adx['minus_dm'] = df_adx.apply(lambda r: r['dn_move'] if (r['dn_move'] > r['up_move'] and r['dn_move'] > 0) else 0.0, axis=1)
                        
                        atr_p = df_adx['tr'].rolling(window=14).mean()
                        plus_di = 100 * (df_adx['plus_dm'].rolling(window=14).mean() / (atr_p + 1e-9))
                        minus_di = 100 * (df_adx['minus_dm'].rolling(window=14).mean() / (atr_p + 1e-9))
                        
                        dx = 100 * (abs(plus_di - minus_di) / (plus_di + minus_di + 1e-9))
                        adx_series = dx.rolling(window=14).mean()
                        if not pd.isna(adx_series.iloc[-1]):
                            adx_val = float(adx_series.iloc[-1])
                    except Exception as adx_err:
                        log_to_file(f"⚠️ [내부 ADX 계산 오류]: {adx_err}")

                if curr_k is not None and trend_indicators is not None:
                    LATEST_INDICATORS["ma_is_bull"] = trend_indicators.get("ma_is_bull", False)
                    LATEST_INDICATORS["macd_is_bull"] = trend_indicators.get("macd_is_bull", False)
                    LATEST_INDICATORS["curr_k"] = curr_k
                    LATEST_INDICATORS["curr_d"] = curr_d
                    LATEST_INDICATORS["prev_k"] = prev_k
                    LATEST_INDICATORS["prev_d"] = prev_d
                    LATEST_INDICATORS["market_momentum"] = momentum
                    LATEST_INDICATORS["adx_value"] = adx_val
                    
                    # 🧭 듀얼 아키텍처 국면 분석 전환 필터 작동 규칙
                    ai_state = LIVE_CONFIG.get('MARKET_STATE', 'RANGE')
                    if "STRONG_TREND" in ai_state or ai_state in ["BREAKOUT", "TREND_UP", "TREND_DOWN"] or adx_val >= 23.0:
                        LATEST_INDICATORS["market_regime"] = "TREND_MODE"
                    else:
                        LATEST_INDICATORS["market_regime"] = "RANGE_MODE"
                        
                    LATEST_INDICATORS["updated"] = True
                
                # 💡 [핵심 최적화] 무거운 구글 시트 밀어넣기 작업은 60초(1분)에 딱 1번만 집행하도록 잠금 처리
                now_sec = time.time()
                if now_sec - last_sheet_update_time >= 60.0:
                    sync_df_to_google_sheet(df)
                    last_sheet_update_time = now_sec

        except Exception as e:
            log_to_file(f"⚠️ [지표 스레드 에러]: {e}")
            time.sleep(5) 
            # <- 에러 발생 시 무한 루프 방지용 대기 필수
        time.sleep(5)

def fetch_minutes_only_from_kor(ticker):
    """[신설] 한국투자증권으로부터 순수하게 분봉 데이터프레임 구조만 받아오는 최적화 패치 함수"""
    tok = get_access_token()
    if not tok: return pd.DataFrame()

    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG["APP_KEY"], "appSecret": CONFIG["APP_SECRET"],
        "tr_id": "FHKST03010230", "custtype": "P"
    }

    target_days_ago = (datetime.now() - timedelta(days=5)).strftime("%Y%m%d")
    current_search_date = datetime.now().strftime("%Y%m%d")
    current_search_time = "153000"
    all_outputs = []

    try:
        for loop in range(10):
            params = {
                "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker,
                "FID_INPUT_DATE_1": current_search_date, "FID_INPUT_HOUR_1": current_search_time,
                "FID_PW_DATA_INCU_YN": "Y", "FID_FAKE_TICK_INCU_YN": "N"
            }
            res_json = requests.get(url, headers=headers, params=params, timeout=3).json()
            if res_json.get("rt_cd") != "0": break
            output2 = res_json.get("output2", [])
            if not output2: break
            all_outputs.extend(output2)

            last = output2[-1]
            current_search_date = last["stck_bsop_date"]
            current_search_time = last["stck_cntg_hour"]
            if current_search_date < target_days_ago: break
            time.sleep(0.05)

        if not all_outputs: return pd.DataFrame()
        df = pd.DataFrame(all_outputs).drop_duplicates(subset=["stck_bsop_date", "stck_cntg_hour"])
        df.sort_values(["stck_bsop_date", "stck_cntg_hour"], inplace=True)
        df.reset_index(drop=True, inplace=True)
        
        for col in ["stck_prpr", "stck_oprc", "stck_hgpr", "stck_lwpr", "cntg_vol"]:
            if col in df.columns: df[col] = pd.to_numeric(df[col])
            
        return df
    except Exception as e:
        log_to_file(f"❌ fetch_minutes_only_from_kor 오류 : {e}")
        return pd.DataFrame()

def sync_df_to_google_sheet(df):
    """[신설] 이미 생성된 데이터프레임을 받아 구글 시트에 기록하는 독립 인터페이스"""
    global spreadsheet
    if spreadsheet is None or df is None or df.empty: return
    try:
        tsheet = spreadsheet.worksheet("TRADE_SHEET")
        tsheet.clear()
        tsheet.update(range_name="A1:H2000", values=[df.columns.tolist()] + df.values.tolist())
    except Exception as e:
        log_to_file(f"❌ [구글 시트 동기화 쓰기 오류]: {e}")

def get_daily_volatility_and_atr(ticker):
    """실시간으로 한투 일일 차트 시세를 조회하여 20일 변동성과 5일 ATR 비율을 산출합니다."""
    tok = get_access_token()
    if not tok: return None, None
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG['APP_KEY'], "appSecret": CONFIG['APP_SECRET'],
        "tr_id": "FHKST03010100", "custtype": "P"
    }
    params = {
        "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker,
        "FID_INPUT_DATE_1": (datetime.now() - timedelta(days=45)).strftime("%Y%m%d"),
        "FID_INPUT_DATE_2": datetime.now().strftime("%Y%m%d"),
        "FID_PERIOD_DIV_CODE": "D", "FID_ORG_ADJ_PRC": "1"
    }
    try:
        res = requests.get(url, headers=headers, params=params, timeout=3).json()
        if res.get("rt_cd") == "0":
            df_daily = pd.DataFrame(res.get("output2", [])).iloc[::-1].reset_index(drop=True)
            for col in ["stck_clpr", "stck_oprc", "stck_hgpr", "stck_lwpr"]:
                df_daily[col] = pd.to_numeric(df_daily[col])
            df_daily['return'] = df_daily['stck_clpr'].pct_change()
            vol_20day = df_daily['return'].tail(20).std() * 100
            df_daily['prev_clpr'] = df_daily['stck_clpr'].shift(1)
            tr = df_daily[['stck_hgpr', 'stck_lwpr']].max(axis=1) - df_daily[['stck_hgpr', 'stck_lwpr']].min(axis=1)
            atr_5day_pct = (tr.tail(5).mean() / df_daily['stck_clpr'].iloc[-1]) * 100
            return vol_20day, atr_5day_pct
    except: pass
    return None, None

# ==============================================================================
# 🧠 AI 최적화 및 구글 시트 매개변수 동기화
# ==============================================================================
def daily_data_sync_and_ai_job():
    global BASELINE_CONFIG, spreadsheet
    try:
        sheet_data = spreadsheet.worksheet("TRADE_SHEET").get_all_values()
        if len(sheet_data) <= 1: return
        df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
        vol_20day, atr_5day_pct = get_daily_volatility_and_atr(KOR_MONITOR)
        
        if vol_20day is None: vol_20day, atr_5day_pct = 1.35, 1.85

        df['stck_prpr'] = pd.to_numeric(df['stck_prpr'])
        vol_390m_daily_equivalent = df['stck_prpr'].pct_change().tail(390).std() * 100 * (390 ** 0.5)

        prompt = (
                "당신은 대한민국 대표 ETF(KODEX 200 지수 ETF / KODEX 인버스) 자동매매 시스템을 위한 "
                "최상위 퀀트 전략 생성 AI입니다.\n\n"

                "당신의 목표는 단기 노이즈에 흔들리는 것이 아니라, "
                "장기적으로 안정적인 누적 수익을 극대화하는 것입니다.\n"
                "과도한 매매를 지양하고, 명확한 추세 구간 및 변동성 임계점 구조에서만 진입 파라미터를 튜닝하십시오.\n\n"

                "=================================================\n"
                "[입력 데이터 컨텍스트]\n"
                "=================================================\n"
                f"제공된 데이터는 시스템의 핵심 선행 지표인 **SK하이닉스(000660)**의 최근 390개 1분봉 데이터입니다.\n"
                "이 데이터를 바탕으로 국내 증시 대형주 및 지수의 전반적인 기술적 흐름을 분석하십시오.\n\n"

                "컬럼 정의:\n"
                "- stck_prpr : 종가 (Close)\n"
                "- stck_oprc : 시가 (Open)\n"
                "- stck_hgpr : 고가 (High)\n"
                "- stck_lwpr : 저가 (Low)\n"
                "- cntg_vol  : 거래량 (Volume)\n\n"

                "시장 보조 지표 (SK하이닉스 기준):\n"
                f"- 390분 실시간 변동성: {vol_390m_daily_equivalent:.3f}%\n"
                f"- 최근 5일 ATR 비율: {atr_5day_pct:.2f}%\n"
                f"- 최근 20일 평균 변동성: {vol_20day:.2f}%\n\n"

                "=================================================\n"
                "[시장 분석 원칙]\n"
                "=================================================\n"
                "1. 제공된 390분 분봉 데이터의 지형적 추세가 가장 높은 우선순위입니다.\n"
                "2. 최신 캔들 데이터일수록 가중치를 높게 적용하여 미세 구조를 파악하십시오.\n"
                "3. 5일 ATR은 평균적인 지수 변동폭의 기준으로만 사용하십시오.\n"
                "4. 20일 변동성은 현재 장세가 과열(추세 폭발)인지 침체(박스권 소외)인지 판단하는 보조 지표입니다.\n"
                "5. 단순 일시적 꼬리(노이즈)보다 구조적인 고점/저점의 돌파 및 지지 여부를 우선합니다.\n\n"

                "=================================================\n"
                "[STEP 1: MARKET_STATE 분류]\n"
                "=================================================\n"
                "현재 장세를 진단하여 반드시 아래 9개 상태 중 '정확히 하나'만 선택하십시오:\n\n"

                "STRONG_TREND_UP (강한 상승 추세)\n"
                "TREND_UP (완만한 상승 추세)\n"
                "RANGE (박스권 횡보)\n"
                "BREAKOUT (박스권 상단/하단 돌파 초입)\n"
                "REVERSAL (추세 반전 발생)\n"
                "TREND_DOWN (완만한 하락 추세)\n"
                "STRONG_TREND_DOWN (강한 하락 추세)\n"
                "HIGH_VOLATILITY (방향성 없는 극심한 변동성 소동)\n"
                "LOW_VOLATILITY (변동성 극소화 및 거래량 고갈)\n\n"

                "[판단 기준]\n"
                "- 고점과 저점의 연속적 구조 (Higher High / Lower Low)\n"
                "- 주요 가격대 돌파 시 거래량 동반 여부\n"
                "- 캔들 몸통의 크기와 연속적인 방향성\n"
                "- 역사적 변동성 대비 현재 변동성의 확장/수축 구조\n\n"

                "=================================================\n"
                "[STEP 2: 전략 파라미터 생성 가이드]\n"
                "=================================================\n"

                "① TRIGGER_PERCENT (익절 감시 시작 기준 수익률)\n"
                "- 의미: 진입 이후 추적 익절(Trailing Stop) 기능을 활성화하기 위한 시점\n"
                "- 주의: 매수 진입 타점이 아니라, 진입 후 '수익 락인(Lock-in) 개시선'입니다.\n"
                "- 허용 범위: 0.80 ~ 3.50\n"
                "- RANGE(박스권) 장세: 목표가를 높여 잡거나 필터링하기 위해 TRIGGER를 높게 설정\n"
                "- STRONG_TREND(강한 추세) 장세: 빠르게 수익 추적을 시작하기 위해 TRIGGER를 낮게 설정\n\n"

                "② TRAILING_STOP_PERCENT (최고점 대비 허용 낙폭)\n"
                "- 의미: 활성화된 이후 최고점 대비 이만큼 밀리면 즉시 전량 익절 청산\n"
                "- 변동성이 크거나 추세가 강할 때: 수익 극대화를 위해 버퍼(폭)를 넓게 설정\n"
                "- 횡보장(RANGE)일 때: 단기 반등만 먹고 빠지기 위해 버퍼를 좁게 설정\n"
                "- 최소값: 0.50\n\n"

                "③ HARD_STOP_PRICE (진입가 대비 절대 손절선 비율)\n"
                "- 의미: 예측이 틀렸을 때 계좌를 보호하기 위한 1차 방어선\n"
                "- 허용 범위: 0.970 ~ 0.995\n"
                "- 리스크가 크거나 돌파 실패 가능성이 높은 역추세 장세: 타이트하게 세팅 (예: 0.990)\n"
                "- 확실한 추세 추종 장세: 노이즈에 털리지 않도록 약간의 여유 부여 (예: 0.975)\n\n"

                "=================================================\n"
                "[STEP 3: 출력 규칙 (Strictest Rule)]\n"
                "=================================================\n"
                "- 오직 JSON 포맷 데이터만 출력하십시오.\n"
                "- 마크다운 코드 블록(```json ... ```), 주석, 전후방 설명 텍스트는 절대 금지합니다.\n"
                "- 공백문자로 시작하거나 끝내지 말고 중괄호로 시작해 중괄호로 끝내십시오.\n\n"

                "[출력 형식 예시]\n"
                "{\n"
                '  "MARKET_STATE": "TREND_UP",\n'
                '  "CONFIDENCE": 90,\n'
                '  "SUMMARY": "SK하이닉스 거래량 폭발 및 계단식 고점 경신 흐름 확인됨.",\n'
                '  "TRIGGER_PERCENT": 0.85,\n'
                '  "TRAILING_STOP_PERCENT": 0.70,\n'
                '  "HARD_STOP_PRICE": 0.985\n'
                "}\n\n"

                "분석 대상 데이터 (JSON):\n"
                f"{df.tail(390).to_json()}"
                )

        response = ai_client.models.generate_content(
            model='gemini-3.5-flash',
            contents=prompt
        )
        
        if not response or not hasattr(response, 'text') or not response.text:
            log_to_file("❌ [제미나이 오류] API 응답이 비어 있습니다.")
            return

        ai_text = response.text.strip()
        cleaned_json = re.sub(r"```json|```", "", ai_text).strip()
        
        # JSON 파싱 (실패 시 아래 json.JSONDecodeError 블록으로 이동)
        parsed_ai = json.loads(cleaned_json)

        market_state = parsed_ai.get("MARKET_STATE", "UNKNOWN")
        confidence = int(parsed_ai.get("CONFIDENCE", 50))
        summary = parsed_ai.get("SUMMARY", "AI 데이터 동기화")

        LIVE_CONFIG["MARKET_STATE"] = market_state
        LIVE_CONFIG["CONFIDENCE"] = confidence
        LIVE_CONFIG["SUMMARY"] = summary

        trigger = max(0.80, float(parsed_ai.get("TRIGGER_PERCENT", 2.0)))
        trailing = max(0.50, float(parsed_ai.get("TRAILING_STOP_PERCENT", 1.5)))
        hard_stop = float(parsed_ai.get("HARD_STOP_PRICE", 0.97))

        # [MARKET_STATE별 예외 안전 보정 로직 작동...]
        if market_state == "STRONG_TREND_UP":
            trigger, trailing, hard_stop = min(trigger, 1.00), max(trailing, 1.20), max(hard_stop, 0.985)
        elif market_state == "RANGE":
            trigger, trailing, hard_stop = max(trigger, 1.30), min(trailing, 1.00), min(hard_stop, 0.985)

        # 💡 베이스라인 캐시에 보관하여 분봉 형태 분석 시 유기적 가감의 기준점으로 삼음
        BASELINE_CONFIG["TRIGGER_PERCENT"] = round(trigger, 3)
        BASELINE_CONFIG["TRAILING_STOP_PERCENT"] = round(trailing, 3)
        BASELINE_CONFIG["HARD_STOP_PRICE"] = round(hard_stop, 3)

        # 실시간 세팅에도 동시 동기화
        LIVE_CONFIG["TRIGGER_PERCENT"] = BASELINE_CONFIG["TRIGGER_PERCENT"]
        LIVE_CONFIG["TRAILING_STOP_PERCENT"] = BASELINE_CONFIG["TRAILING_STOP_PERCENT"]
        LIVE_CONFIG["HARD_STOP_PRICE"] = BASELINE_CONFIG["HARD_STOP_PRICE"]
        
        trading_sheet = spreadsheet.worksheet("TRADING")
        KST = timezone(timedelta(hours=9))
        now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")

        trading_sheet.update(
            range_name="A1:B7",
            values=[
                ["LAST_UPDATED", now_str],
                ["MARKET_STATE", LIVE_CONFIG["MARKET_STATE"]],
                ["CONFIDENCE", LIVE_CONFIG["CONFIDENCE"]],
                ["SUMMARY", LIVE_CONFIG["SUMMARY"]],
                ["TRIGGER_PERCENT", LIVE_CONFIG["TRIGGER_PERCENT"]],
                ["TRAILING_STOP_PERCENT", LIVE_CONFIG["TRAILING_STOP_PERCENT"]],
                ["HARD_STOP_PRICE", LIVE_CONFIG["HARD_STOP_PRICE"]],
            ]
        )

        log_to_file(
            f"✅ AI="
            f"{LIVE_CONFIG['MARKET_STATE']} "
            f"({LIVE_CONFIG['CONFIDENCE']}%) | "
            f"({LIVE_CONFIG['SUMMARY']}) | "            
            f"TRIGGER={LIVE_CONFIG['TRIGGER_PERCENT']:.2f}% "
            f"TRAILING={LIVE_CONFIG['TRAILING_STOP_PERCENT']:.2f}% "
            f"STOP={LIVE_CONFIG['HARD_STOP_PRICE']:.3f}"
        )

        # 구글 시트의 특정 셀을 수동으로 고친 값까지 실시간으로 반영
        load_config_from_google_sheet()

        send_telegram_message(
            f"🧠 AI 시장 분석 완료\n\n"
            f"📅 {now_str}\n\n"
            f"📊 시장상태 : {LIVE_CONFIG['MARKET_STATE']}\n"
            f"🎯 확신도 : {LIVE_CONFIG['CONFIDENCE']}%\n\n"
            f"🎯 Summary : {LIVE_CONFIG['SUMMARY']}\n\n"            
            f"📈 Trigger : {LIVE_CONFIG['TRIGGER_PERCENT']:.2f}%\n"
            f"📉 Trailing : {LIVE_CONFIG['TRAILING_STOP_PERCENT']:.2f}%\n"
            f"🛑 Hard Stop : {LIVE_CONFIG['HARD_STOP_PRICE']:.3f}"
        )

    except json.JSONDecodeError as e:
        log_to_file(f"❌ [JSON 파싱 오류] 제미나이 응답이 올바른 JSON 형식이 아닙니다: {e}")
        # response 변수가 존재하고 text 속성이 있는 경우에만 상위 200자 출력
        if 'response' in locals() and hasattr(response, 'text'):
            print(f"실제 받은 응답 내용: {response.text[:200]}")
        send_telegram_message("⚠️ [Gemini API] JSON 파싱 실패. 기존 설정값으로 매매를 계속 진행합니다.")

    except GoogleAPIError as e:
        # 구글 API 네트워크 관련 에러들을 처리하기 위한 블록 추가
        log_to_file(f"❌ [Gemini API 통신 오류] {e}")
        send_telegram_message(f"⚠️ [Gemini API] 통신 실패(GoogleAPIError). 기존 값 유지: {LIVE_CONFIG}")

    except Exception as e:
        # 🟢 [보안 및 안정성 강화] 에러 발생 시 기존 LIVE_CONFIG를 유지하고 텔레그램 알림 누락 방지
        log_to_file(f"❌ [daily_data_sync_and_ai_job 오류] {e}")
        err_msg = str(e)
        if "429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg:
            send_telegram_message("⚠️ [Gemini API] 429 TooManyRequests / 할당량 초과. 기존 설정값으로 매매를 계속 진행합니다.")
        elif "503" in err_msg:
            send_telegram_message("⚠️ [Gemini API] 503 ServiceUnavailable. 기존 설정값으로 매매를 계속 진행합니다.")
        elif "404" in err_msg:
            send_telegram_message("⚠️ [Gemini API] 404 NotFound. 기존 설정값으로 매매를 계속 진행합니다.")
        elif "400" in err_msg:
            send_telegram_message("⚠️ [Gemini API] 400 BadRequest. 기존 설정값으로 매매를 계속 진행합니다.")
        else:
            send_telegram_message(f"⚠️ [Gemini API] 가중치 갱신 실패. 기존 값 유지: {LIVE_CONFIG}")

# 구글 시트 실시간 동기화 함수 (날짜 행을 완벽하게 예외처리하여 연동)
def load_config_from_google_sheet():
    global LIVE_CONFIG, g_client, spreadsheet
    try:
        scope = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive"
        ]
        creds = Credentials.from_service_account_file("/root/trading/service_account.json", scopes=scope)
        client = gspread.authorize(creds)
        
        spreadsheet = client.open_by_key("1ai2TZaUYjJzq2TcxuEygAbUdcgHZxyA4wCCTWxIv-p4")
        worksheet = spreadsheet.worksheet("TRADING")
        all_values = worksheet.get_all_values()
        sheet_dict = {}

        VALID_KEYS = [
            "MARKET_STATE", "CONFIDENCE", "SUMMARY",
            "TRIGGER_PERCENT", "TRAILING_STOP_PERCENT", "HARD_STOP_PRICE"
        ]

        for row in all_values:
            if not row or len(row) < 2: continue
            for i in range(len(row)-1):
                k = str(row[i]).strip()
                v = str(row[i+1]).strip()
                if k in VALID_KEYS: sheet_dict[k] = v
                    
        if sheet_dict:
            # 베이스라인 복구 및 갱신
            BASELINE_CONFIG["TRIGGER_PERCENT"] = float(sheet_dict.get("TRIGGER_PERCENT", 2.0))
            BASELINE_CONFIG["TRAILING_STOP_PERCENT"] = float(sheet_dict.get("TRAILING_STOP_PERCENT", 1.5))
            BASELINE_CONFIG["HARD_STOP_PRICE"] = float(sheet_dict.get("HARD_STOP_PRICE", 0.97))

            LIVE_CONFIG["MARKET_STATE"] = sheet_dict.get("MARKET_STATE", "RANGE")
            LIVE_CONFIG["CONFIDENCE"] = int(float(sheet_dict.get("CONFIDENCE", 50)))
            LIVE_CONFIG["SUMMARY"] = sheet_dict.get("SUMMARY", "")
            
            # 실시간 패턴 분류 장치가 오버라이딩 하지 않은 평시 상태라면 즉시 갱신 반영
            if LIVE_CONFIG.get('DYNAMIC_PATTERN', 'NORMAL') == 'NORMAL':
                LIVE_CONFIG["TRIGGER_PERCENT"] = BASELINE_CONFIG["TRIGGER_PERCENT"]
                LIVE_CONFIG["TRAILING_STOP_PERCENT"] = BASELINE_CONFIG["TRAILING_STOP_PERCENT"]
            LIVE_CONFIG["HARD_STOP_PRICE"] = BASELINE_CONFIG["HARD_STOP_PRICE"]
            log_to_file(f"✅ [구글시트 동기화 완] {LIVE_CONFIG}")
    except Exception as e:
        log_to_file(f"❌ [구글시트 연동 실패]: {e}")

# ==============================================================================
# 📥 스토리지 및 제어 스레드 상태 모듈
# ==============================================================================
def log_to_file(msg):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {msg}\n")
    print(f"[{timestamp}] {msg}")

def load_state():
    default_state = {
        "consecutive_loss_days": 0, "last_trade_date": "", "POSITION": "CASH",  
        "BUY_PRICE": 0.0, "PEAK_PRICE": 0.0, "QUANTITY": 0, "IS_SIMULATION": False,
        "IS_RUNNING": False, "TODAY_BUY_COUNT": 0, "TODAY_SELL_COUNT": 0
    }
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, 'r', encoding='utf-8') as f: return json.load(f)
        except: return default_state
    return default_state

def save_state_all():
    state_to_save = {
        "consecutive_loss_days": STATE.get("consecutive_loss_days", 0), "last_trade_date": STATE.get("last_trade_date", ""),
        "POSITION": POSITION, "BUY_PRICE": BUY_PRICE, "PEAK_PRICE": PEAK_PRICE, "QUANTITY": QUANTITY,
        "IS_SIMULATION": IS_SIMULATION, "IS_RUNNING": IS_RUNNING, "TODAY_BUY_COUNT": TODAY_BUY_COUNT, "TODAY_SELL_COUNT": TODAY_SELL_COUNT
    }
    with open(STATE_PATH, 'w', encoding='utf-8') as f: json.dump(state_to_save, f, ensure_ascii=False, indent=4)

# 글로벌 상태 기동
STATE = load_state()
POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = STATE["POSITION"], STATE["BUY_PRICE"], STATE["PEAK_PRICE"], STATE["QUANTITY"]
IS_SIMULATION, IS_RUNNING, TODAY_BUY_COUNT, TODAY_SELL_COUNT = STATE["IS_SIMULATION"], STATE["IS_RUNNING"], STATE["TODAY_BUY_COUNT"], STATE["TODAY_SELL_COUNT"]

# ==============================================================================
# 🟢 [백그라운드 쓰레드] 잔고 변동 모니터링 (단일 종목 추적화 설계)
# ==============================================================================
def balance_monitor_loop():
    global POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE, IS_RUNNING
    log_to_file("🤖 [잔고 감시 스레드] 백그라운드 구동 중")
    KST = timezone(timedelta(hours=9))
    
    while True:
        try:
            # 💡 [시간 필터 추가] 정규장 시간(09:00 ~ 15:30)이 아니면 잔고 조회를 건너뜁니다.
            now_kst = datetime.now(timezone.utc).astimezone(KST)
            current_min = now_kst.hour * 60 + now_kst.minute
            if not (9 * 60 <= current_min < 15 * 60 + 30):
                time.sleep(60) 
                # 장외 시간에는 1분씩 쉽니다.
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
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG['APP_KEY'], "appSecret": CONFIG['APP_SECRET'],
        "tr_id": "FHKST01010100"
    }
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
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG["APP_KEY"], "appSecret": CONFIG["APP_SECRET"],
        "tr_id": "TTTC8434R", "custtype": "P"
    }
    params = {
        "CANO": CONFIG["CANO"], "ACNT_PRDT_CD": CONFIG["ACNT_PRDT_CD"],
        "AFHR_FLPR_YN": "N", "OVRS_EXC_YG_YN": "N", "PRCS_DVSN": "01", 
        "UNPR_DVSN": "01", "CTX_AREA_FK100": "", "CTX_AREA_NK100": ""
    }
    try:
        res_json = requests.get(url, headers=headers, params=params, timeout=5).json()
        if res_json.get("rt_cd") == "0":
            for item in res_json.get("output1", []):
                if str(item.get("pdno")).strip() == str(ticker).strip():
                    return int(item.get("hldg_qty", "0"))             
        return 0
    except Exception as e:
        log_to_file(f"❌ [잔고 수량 조회 실패]: {e}")
        return 0

# ==============================================================================
# 🟢 
# ==============================================================================    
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
    headers = {
        "Content-Type": "application/json", "authorization": f"Bearer {token}",
        "appKey": CONFIG["APP_KEY"], "appSecret": CONFIG["APP_SECRET"],
        "tr_id": "TTTC8908R", "custtype": "P"
    }
    params = {
        "CANO": CONFIG["CANO"], "ACNT_PRDT_CD": CONFIG["ACNT_PRDT_CD"],
        "PDNO": stock_code, "ORD_UNPR": "0", "ORD_DVSN": "01",
        "CMA_EVLU_AMT_ICLD_YN": "Y", "OVRS_ICLD_YN": "Y"
    }
    try:
        res = requests.get(url, headers=headers, params=params, timeout=5)
        body = res.json()
        if body["rt_cd"] != "0": return None
        out = body["output"]
        return {
            "cash": int(out.get("ord_psbl_cash", 0)),
            # 미수없는 주문가능금액
            "buy_amount": int(out.get("nrcvb_buy_amt", 0)),
            # 최대주문가능금액
            "max_buy_amount": int(out.get("max_buy_amt", 0)),
            # 미수없는 최대매수수량
            "buy_qty": int(out.get("nrcvb_buy_qty", 0))
        }
    except: return None
    
# ==============================================================================
# ⚡ 주문 집행 엔진 개조 (진입 타임스탬프 및 익절 추적 플래그 동시 리셋 장치 마련)
# ==============================================================================    
def execute_order_kor(ticker, side):
    global QUANTITY, IS_SIMULATION, TODAY_BUY_COUNT, TODAY_SELL_COUNT
    global BUY_PRICE, PEAK_PRICE, POSITION, ENTRY_TIME, TRIGGER_TOUCHED
    
    reset_daily_trade_counter()
    pattern_state = LIVE_CONFIG.get('DYNAMIC_PATTERN', 'NORMAL')
    
    if IS_SIMULATION:
        sim_price = get_current_price_kor(ticker) or 0.0
        if side == "BUY":
            qty_to_log = 10
            QUANTITY += qty_to_log
            TODAY_BUY_COUNT += 1
            BUY_PRICE = sim_price
            PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE)
            ENTRY_TIME = time.time()       # 💡 진입 시점 타임스탬프 기록
            TRIGGER_TOUCHED = False       # 💡 본전 스톱용 플래그 리셋
        else:
            qty_to_log = QUANTITY
            QUANTITY = 0
            TODAY_SELL_COUNT += 1
            BUY_PRICE, PEAK_PRICE = 0, 0
            ENTRY_TIME = 0.0
            TRIGGER_TOUCHED = False
            
        log_to_file(f"🤖 [가상-국장] {ticker} {side} 주문 시뮬레이션 완료")
        # 💾 SQLite 가상 거래 적재
        log_trade_to_db(ticker, side, qty_to_log, sim_price, pattern_state, is_sim=True)
        return True

    tok = get_access_token()
    if not tok: return False

    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
    tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"
    headers = {
        "content-type": "application/json", "authorization": f"Bearer {tok}",
        "appKey": CONFIG['APP_KEY'], "appSecret": CONFIG['APP_SECRET'],
        "tr_id": tr_id, "custtype": "P"
    }
    
    if side == "BUY":
        info = inquire_possible_order(ticker)
        if not info or info["buy_qty"] <= 0: return False
        qty = info["buy_qty"]
    else:
        actual_qty = get_actual_hold_qty(ticker)
        if actual_qty <= 0:
            log_to_file("⚠️ 계좌 내 실제 수량이 없으므로 강제로 CASH 상태로 전환합니다.")
            POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
            ENTRY_TIME = 0.0
            TRIGGER_TOUCHED = False
            save_state_all()
            return True
        qty = actual_qty

    body = {
        "CANO": CONFIG['CANO'], "ACNT_PRDT_CD": CONFIG['ACNT_PRDT_CD'],
        "PDNO": ticker, "ORD_QTY": str(qty), "ORD_UNPR": "0", "ORD_DVSN": "01"
    }

    try:
        res = requests.post(url, headers=headers, json=body, timeout=4).json()
        if res.get("rt_cd") == "0":
            current_price_kor = get_current_price_kor(ticker) or 0.0
            if side == "BUY":
                if QUANTITY > 0 and POSITION == ("KOR_LEV" if ticker == KOR_LEV else "KOR_INV"):
                    BUY_PRICE = ((BUY_PRICE * QUANTITY) + (current_price_kor * int(qty))) / (QUANTITY + int(qty))
                    QUANTITY += int(qty)
                else:
                    QUANTITY = int(qty)
                    BUY_PRICE = current_price_kor
                PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE)
                TODAY_BUY_COUNT += 1
                ENTRY_TIME = time.time()       # 💡 실전 매수 진입 시점 기록
                TRIGGER_TOUCHED = False       # 💡 본전 스톱용 플래그 리셋
            else:
                QUANTITY, BUY_PRICE, PEAK_PRICE = 0, 0, 0
                TODAY_SELL_COUNT += 1
                ENTRY_TIME = 0.0
                TRIGGER_TOUCHED = False
                
            save_state_all()
            # 💾 SQLite 실전 거래 데이터 영구 적재
            log_trade_to_db(ticker, side, qty, current_price_kor, pattern_state, is_sim=False)
            return True
    except Exception as e:
        log_to_file(f"❌ [주문 처리 익셉션]: {e}")
    return False

def send_telegram_message(msg):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/sendMessage"
    try: requests.post(url, json={"chat_id": CONFIG['CHAT_ID'], "text": msg}, timeout=5)
    except: pass

def check_target_proximity():
    global POSITION, BUY_PRICE, ALREADY_NOTIFIED_TARGET
    if POSITION == "CASH" or BUY_PRICE <= 0:
        ALREADY_NOTIFIED_TARGET = False
        return
    active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
    current_price = get_current_price_kor(active_ticker)
    if not current_price: return
    if (current_price / BUY_PRICE) >= (1.0 + (LIVE_CONFIG.get('TRIGGER_PERCENT', 2.0) / 100.0) - 0.003) and not ALREADY_NOTIFIED_TARGET:
        send_telegram_message(f"⚠️ [목표가 임박] 익절 기준선 접근 중! (현재가: {current_price:,.0f}원)")
        ALREADY_NOTIFIED_TARGET = True

# 별도 스레드로 격리 실행하여 메인 루프 지연 방지
def check_and_notify_position_status_worker():
    global POSITION, BUY_PRICE, QUANTITY
    last_min = -1
    KST = timezone(timedelta(hours=9))
    
    while True:
        try:
            now_kst = datetime.now(timezone.utc).astimezone(KST)
            current_min = now_kst.hour * 60 + now_kst.minute
            
            # 💡 [시간 필터 추가] 정규장 시간(09:00 ~ 15:30) 내에서만 추적 메시지를 작동시킵니다.
            if (9 * 60 <= current_min < 15 * 60 + 30):
                if now_kst.minute != last_min and POSITION != "CASH" and QUANTITY > 0:
                    last_min = now_kst.minute
                    active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
                    current_price = get_current_price_kor(active_ticker)
                    if current_price and BUY_PRICE > 0:
                        yield_pct = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                        send_telegram_message(f"📊 [추적]\n• 보유: {POSITION}\n• 수익률: {yield_pct:+.2f}%\n• 국면: {LATEST_INDICATORS['market_regime']}")
        except: pass
        time.sleep(30)

# ==============================================================================
# 📥 텔레그램 실시간 명령어 수신 루프 (독립 스레드)
# ==============================================================================
def telegram_bot_loop():
    global IS_RUNNING, IS_SIMULATION, POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE, TODAY_SELL_COUNT, ENTRY_TIME, TRIGGER_TOUCHED
    offset = 0
    KST_ZONE = timezone(timedelta(hours=9))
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
                    ENTRY_TIME = 0.0
                    TRIGGER_TOUCHED = False
                    save_state_all()
                    send_telegram_message("▶️ [실전 매매] 코어 엔진 스타트! 듀얼 알고리즘 추적을 가동합니다.")

                elif cmd == "/start2":
                    IS_RUNNING, IS_SIMULATION = True, False
                    now_kst = datetime.now(timezone.utc).astimezone(KST_ZONE)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    if (9 * 60 <= current_min < 15 * 60 + 30):
                        p_price = get_current_price_kor(KOR_INV)
                        order_res = execute_order_kor(KOR_INV, "BUY")
                        if p_price and order_res:
                            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", p_price, p_price
                            save_state_all()
                            send_telegram_message(f"📉 [실전-인버스 실제 매수 스타트] {KOR_INV_NAME} 매수 진입 완료!\n진입가: {BUY_PRICE:,.0f}원")
                        else:
                            IS_RUNNING = False
                            save_state_all()
                            send_telegram_message("❌ [오류] 주문 전송 실패. 자동 매매를 일시중지합니다.")
                    else:
                        POSITION = "CASH"
                        save_state_all()
                        send_telegram_message("⏳ 현재는 비영업 시간입니다. 현금 대기 모드로 기동합니다.")

                elif cmd == "/buy":
                    now_kst = datetime.now(timezone.utc).astimezone(KST_ZONE)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    if not (9 * 60 <= current_min < 15 * 60 + 30): continue
                    p_price = get_current_price_kor(KOR_LEV)
                    order_res = execute_order_kor(KOR_LEV, "BUY")
                    if p_price and order_res:
                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", p_price, p_price
                        save_state_all()
                        send_telegram_message(f"🚀 [수동 레버리지 롱 진입 완료] 평단가: {BUY_PRICE:,.0f}원")

                elif cmd == "/buy2":
                    now_kst = datetime.now(timezone.utc).astimezone(KST_ZONE)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    if not (9 * 60 <= current_min < 15 * 60 + 30): continue
                    p_price = get_current_price_kor(KOR_INV)
                    order_res = execute_order_kor(KOR_INV, "BUY")
                    if p_price and order_res:
                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", p_price, p_price
                        save_state_all()
                        send_telegram_message(f"📉 [수동 숏 인버스 플래그 진입] 평단가: {BUY_PRICE:,.0f}원")
 
                elif cmd == "/status":
                    run_txt = "가동중 🟢" if IS_RUNNING else "정지상태 🔴"
                    mode_txt = "시뮬레이션 🤖" if IS_SIMULATION else "실전매매 💰"
                    pos_txt = "현금화(CASH)" if POSITION == "CASH" else (KOR_LEV_NAME if POSITION == "KOR_LEV" else KOR_INV_NAME)
                    send_telegram_message(
                        f"⚙️ [상태 브리핑]\n• 엔진 상태: {run_txt}\n• 매매 모드: {mode_txt}\n• 현재 포지션: {pos_txt}\n"
                        f"🧭 [시장 국면]: {LATEST_INDICATORS['market_regime']} (ADX: {LATEST_INDICATORS['adx_value']:.1f})\n"
                        f"💥 [실시간 분봉 패턴]: {LIVE_CONFIG.get('DYNAMIC_PATTERN', 'NORMAL')}\n"
                        f"💡 [적용 파라미터]\n• 익절선 (TRIGGER): {LIVE_CONFIG.get('TRIGGER_PERCENT')}%\n• 추적손절 (TRAILING): {LIVE_CONFIG.get('TRAILING_STOP_PERCENT')}%\n"
                    )
                
                elif cmd == "/stop":
                    IS_RUNNING = False
                    save_state_all()
                    send_telegram_message("⏸️ 시스템 트레이딩 자동 추적 모드가 일시 중지되었습니다.")

                elif cmd == "/update":
                    live_lev_qty = get_actual_hold_qty(KOR_LEV)
                    if live_lev_qty > 0:
                        current_lev_p = get_current_price_kor(KOR_LEV)
                        POSITION, QUANTITY = "KOR_LEV", int(live_lev_qty)
                        if BUY_PRICE <= 0: BUY_PRICE = current_lev_p or 0; PEAK_PRICE = BUY_PRICE
                        msg = f"🎰 [잔고 복구] 레버리지 {QUANTITY}주 확인"
                    else:
                        POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE = "CASH", 0, 0, 0
                        msg = "🎰 계좌가 비어있음을 확인하고 CASH 상태로 리셋했습니다."
                    save_state_all()
                    send_telegram_message(msg)

                elif cmd == "/sync":
                    send_telegram_message("⏳ [수동 동기화 요청] 제미나이 가중치 갱신 및 시트 분석을 즉시 실행합니다...")
                    # 🟢 텔레그램 응답 흐름 방해를 완벽 차단하기 위해 스레드로 분리 실행
                    threading.Thread(target=daily_data_sync_and_ai_job, daemon=True).start()

                elif cmd == "/sell":
                    if POSITION != "CASH":
                        active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
                        execute_order_kor(active_ticker, "SELL")
                        POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                        ENTRY_TIME = 0.0
                        TRIGGER_TOUCHED = False
                        save_state_all()
                        send_telegram_message("💥 전량 매도 및 청산 완료 (CASH 전환 완료)")
                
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


                # ℹ️ 옵션 12: /help
                elif cmd == "/help":
                    run_txt = "가동중 🟢" if IS_RUNNING else "정지상태 🔴"
                    mode_txt = "시뮬레이션 🤖" if IS_SIMULATION else "실전매매 💰"
                    help_msg = (
                        f"🤖 [Auto ETF 명령어 통합 가이드]\n"
                        f"• 현재 엔진 상태: {run_txt} | {mode_txt}\n"
                        f"━━━━━━━━━━━━━━━━━━\n\n"
                        f"🏁 [1] 자동 트레이딩 스타트\n"
                        f"• /start : 실전 [상방/롱] 추적 시작\n"
                        f"• /start2 : 실전 [하방/숏] 추적 시작(인버스)\n\n"
                        f"🛒 [2] 즉시 수동 매매 제어\n"
                        f"• /buy : 현재 장세 상방 진입\n"
                        f"• /buy2 : 현재 장세 하방 진입 (인버스)\n"
                        f"• /sell : 보유 포지션 전량 매도 및 청산 (CASH 전환)\n\n"
                        f"⚙️ [3] 시스템 제어 및 모니터링\n"
                        f"• /status : 현재 포지션, 수익률, 매매/손절 횟수, 계좌 잔액 조회\n"
                        f"• /stop : 시스템 일시 정지 (포지션은 유지, 자동 추적만 중단)\n"
                        f"• /sync : AI 가중치 동기화 및 즉시 최적화 실행\n"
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
    
    # 💡 하루 중 제미나이 AI 시황 갱신을 실행할 정시(Hour) 목록
    # 07:00 (장 시작 전 분석), 11:00 (오전장 반영), 13:00 (오후장 변동성 반영)
    TARGET_HOURS = [7, 11, 13]
    last_run_hour = -1  # 중복 실행을 방지하기 위해 마지막으로 실행된 '시(Hour)'를 기록
    
    while True:
        try:
            now = datetime.now(timezone.utc).astimezone(KST)
            
            # 지정된 시간 리스트에 포함되어 있고, '0분' 정각일 때
            if now.hour in TARGET_HOURS and now.minute == 0:
                # 이번 '시(Hour)'에 아직 실행한 적이 없다면 실행
                if last_run_hour != now.hour:
                    print(f"⏰ [정기 스케줄러] {now.hour}시 정각 AI 시황 분석 및 동기화 시작...")
                    daily_data_sync_and_ai_job()
                    last_run_hour = now.hour  # 현재 '시'를 기록하여 중복 방지
            else:
                # 정각 분(0분)이 지나면 초기화 (다음 타겟 시간을 위해)
                if now.minute != 0:
                    last_run_hour = -1
                    
        except Exception as e:
            print(f"🚨 [Scheduler Exception] : {e}")
            
        time.sleep(30)

# 💡 [개선] 외부에서 이미 캐싱한 단일 'df' 구조를 전달받아 중복조회 차단
def calculate_stochastic_slow(df, n=14, m=3, t=3):
    """KODEX 200 레버리지의 현재 분봉 및 직전 분봉의 스토캐스틱 Slow %K, %D 값을 계산합니다. (중복 API 요청 제거 버전)"""
    try:
        if df is None or df.empty or len(df) < n + m + t + 2: return None, None, None, None
        
        df_calc = df.copy()
        df_calc['stck_prpr'] = pd.to_numeric(df_calc['stck_prpr'])
        df_calc['stck_hgpr'] = pd.to_numeric(df_calc['stck_hgpr'])
        df_calc['stck_lwpr'] = pd.to_numeric(df_calc['stck_lwpr'])

        low_n = df_calc['stck_lwpr'].rolling(window=n).min()
        high_n = df_calc['stck_hgpr'].rolling(window=n).max()
        fast_k = ((df_calc['stck_prpr'] - low_n) / (high_n - low_n + 1e-9)) * 100

        slow_k = fast_k.rolling(window=m).mean()
        slow_d = slow_k.rolling(window=t).mean()
        return float(slow_k.iloc[-1]), float(slow_d.iloc[-1]), float(slow_k.iloc[-2]), float(slow_d.iloc[-2])
    except: return None, None, None, None

# 💡 [개선] 외부에서 이미 캐싱한 단일 'df' 구조를 전달받아 중복조회 차단
def calculate_ma_and_macd(df, short_ma=20, long_ma=60, macd_fast=12, macd_slow=26, macd_signal=9):
    """최근 분봉 데이터를 바탕으로 이동평균선 및 MACD 지표를 계산합니다. (중복 API 요청 제거 버전)"""
    try:
        if df is None or df.empty or len(df) < long_ma + macd_slow:
            return None
        
        df_calc = df.copy()
        df_calc['stck_prpr'] = pd.to_numeric(df_calc['stck_prpr'])
        
        df_calc['ma_short'] = df_calc['stck_prpr'].rolling(window=short_ma).mean()
        df_calc['ma_long'] = df_calc['stck_prpr'].rolling(window=long_ma).mean()
        
        ema_fast = df_calc['stck_prpr'].ewm(span=macd_fast, adjust=False).mean()
        ema_slow = df_calc['stck_prpr'].ewm(span=macd_slow, adjust=False).mean()
        df_calc['macd'] = ema_fast - ema_slow
        df_calc['macd_signal'] = df_calc['macd'].ewm(span=macd_signal, adjust=False).mean()
        
        df_calc.dropna(subset=['ma_short', 'ma_long', 'macd', 'macd_signal'], inplace=True)
        return {
            "ma_is_bull": float(df_calc['ma_short'].iloc[-1]) > float(df_calc['ma_long'].iloc[-1]),
            "macd_is_bull": float(df_calc['macd'].iloc[-1]) > float(df_calc['macd_signal'].iloc[-1])
        }
    except Exception as e:
        log_to_file(f"⚠️ [MA/MACD 계산 에러]: {e}")
        return None

# ==============================================================================
# 🧭 [핵심 엔진 분리] 듀얼 아키텍처 개별 기동 알고리즘 서브 루틴
# ==============================================================================
def run_trend_following_strategy(price_kodex, price_inv, validated_pattern, micro_trend, criteria):
    """🔥 엔진 1: 추세 추종 알고리즘 (진입 조건 완화 버전)"""
    global POSITION, BUY_PRICE, PEAK_PRICE
    
    # 💡 [전략 4] 제미나이의 확신도(CONFIDENCE) 값 검증 필터 연동
    ai_confidence = LIVE_CONFIG.get("CONFIDENCE", 50)
    
    # 확신도가 80% 이상으로 높을 때만 진입 규칙 완화 (or 조합 작동)
    if ai_confidence >= 80:
        is_long_signal = criteria["ma_is_bull"] and criteria["macd_is_bull"] and (criteria["is_golden_cross"] or criteria["is_rocket_pump"])
        is_short_signal = (not criteria["ma_is_bull"]) and (not criteria["macd_is_bull"]) and (criteria["is_dead_cross"] or criteria["is_crash_panic"])
    else:
        # 확신도가 낮을 때는 휩쏘 방지를 위해 기존의 깐깐한 수비형 조건(and 조합)으로 강제 롤백
        is_long_signal = criteria["ma_is_bull"] and criteria["macd_is_bull"] and criteria["is_golden_cross"] and criteria["is_rocket_pump"]
        is_short_signal = (not criteria["ma_is_bull"]) and (not criteria["macd_is_bull"]) and criteria["is_dead_cross"] and criteria["is_crash_panic"]
    
    # 레버리지 롱 진입 조건 분기
    mf = criteria["market_filter"]

    if (
        is_long_signal
        and mf["direction"] == "LONG"
        and mf["score"] >= 70
    ):
        if execute_order_kor(KOR_LEV, "BUY"):
            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_kodex, price_kodex
            save_state_all()
            send_telegram_message(f"🚀 [추세 엔진 진입] 레버리지 롱 구매 완료! 패턴:[{validated_pattern}] (CONFIDENCE: {ai_confidence}%)")
            
    # 인버스 숏 진입 조건 분기
    elif (
        is_short_signal
        and mf["direction"] == "SHORT"
        and mf["score"] <= 30
    ):
        if price_inv and execute_order_kor(KOR_INV, "BUY"):
            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
            save_state_all()
            send_telegram_message(f"📉 [추세 엔진 진입] 인버스 숏 구매 완료! 패턴:[{validated_pattern}] (CONFIDENCE: {ai_confidence}%)")

    log_to_file(
        f"[FILTER] "
        f"{mf['direction']} "
        f"{mf['score']}점 "
        f"{','.join(mf['reasons'])}"
    )


def run_range_bound_strategy(price_kodex, price_inv, validated_pattern, criteria):
    """🛑 엔진 2: 박스권 평균회귀 알고리즘"""
    global POSITION, BUY_PRICE, PEAK_PRICE
    
    curr_k = LATEST_INDICATORS["curr_k"]
    
    # 🎯 과매도 저점 권역 반등 (K < 20에서 골든크로스 발생 시 레버리지 진입)
    if criteria["is_golden_cross"] and curr_k <= 25.0:
        if execute_order_kor(KOR_LEV, "BUY"):
            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_kodex, price_kodex
            save_state_all()
            send_telegram_message(f"🛑 [박스권 역추세 매수] 하단 권역 스토캐스틱 반등 포착! 레버리지 진입")

    # 🎯 과매수 고점 권역 꺾임 (K > 80에서 데드크로스 발생 시 인버스 진입)
    elif criteria["is_dead_cross"] and curr_k >= 75.0:
        if price_inv and execute_order_kor(KOR_INV, "BUY"):
            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
            save_state_all()
            send_telegram_message(f"🛑 [박스권 역추세 매도] 상단 권역 스토캐스틱 무너짐 포착! 인버스 진입")
#
def get_market_filter(criteria, adx_value, market_momentum):
    """
    시장 필터
    score : 0~100
    direction : LONG / SHORT / NEUTRAL
    confidence : LOW / MID / HIGH
    """

    score = 50
    reasons = []

    # ① 코스피200 선물 (가장 중요)
    if market_momentum == "BULL":
        score += 20
        reasons.append("선물상승")
    elif market_momentum == "BEAR":
        score -= 20
        reasons.append("선물하락")

    # ② ADX
    if adx_value >= 25:
        score += 10
        reasons.append("추세장")
    else:
        reasons.append("횡보장")

    # ③ MA
    if criteria["ma_is_bull"]:
        score += 10
        reasons.append("MA정배열")
    else:
        score -= 10

    # ④ MACD
    if criteria["macd_is_bull"]:
        score += 10
        reasons.append("MACD골든")
    else:
        score -= 10

    # ⑤ 스토캐
    if criteria["is_golden_cross"]:
        score += 5
        reasons.append("스토캐골든")

    if criteria["is_dead_cross"]:
        score -= 5

    # ⑥ Micro Trend
    if criteria["is_rocket_pump"]:
        score += 5
        reasons.append("상승가속")

    if criteria["is_crash_panic"]:
        score -= 5

    score = max(0, min(100, score))

    if score >= 70:
        direction = "LONG"
        confidence = "HIGH"

    elif score <= 30:
        direction = "SHORT"
        confidence = "HIGH"

    elif score >= 55:
        direction = "LONG"
        confidence = "MID"

    elif score <= 45:
        direction = "SHORT"
        confidence = "MID"

    else:
        direction = "NEUTRAL"
        confidence = "LOW"

    return {
        "score": score,
        "direction": direction,
        "confidence": confidence,
        "reasons": reasons
    }

# ==============================================================================
# 🔄 ⚡ 1초 선행 감시 및 초고속 매매 코어 루프 (듀얼 국면 스위칭 7.0 버전)
# ==============================================================================
def trading_core_loop():
    global POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TODAY_LOSS_COUNT, IS_RUNNING, PATTERN_STREAK, ENTRY_TIME, TRIGGER_TOUCHED
    
    log_to_file("🚀 초고속 듀얼 아키텍처 스위칭 하이브리드 엔진 매매 코어 기동 완료.")
    KST = timezone(timedelta(hours=9))
    
    # 디스크 과부하 및 루프 지연 방지용 화면 출력 제한 주기 설정 (약 5초 단위)
    print_throttle_count = 0 

    while True:
        try:
            if not READY_FOR_TRADING:
                time.sleep(1)
                continue

            now_kst = datetime.now(timezone.utc).astimezone(KST)
            current_min = now_kst.hour * 60 + now_kst.minute
            
            is_kor_time = (9 * 60 <= current_min < 15 * 60 + 30)          
            is_liquidation_time = (15 * 60 + 20 <= current_min < 15 * 60 + 30)
            is_normal_trading_time = (9 * 60 <= current_min < 15 * 60 + 20)

            # 💡 [전략 2] 장 시작 직후 15분 '마녀의 시간' (09:00 ~ 09:15) 진입 통제 필터링 플래그
            is_witching_hour = (9 * 60 <= current_min <= 9 * 60 + 15)

            if TODAY_LOSS_COUNT >= CONFIG.get("CONSECUTIVE_LOSS_LIMIT", 3):
                time.sleep(10)
                continue

            if IS_RUNNING and is_kor_time:
                # 1. 장 마감 강제 청산
                if is_liquidation_time and POSITION != "CASH":
                    active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
                    if execute_order_kor(ticker=active_ticker, side="SELL"):
                        POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0.0, 0.0, 0
                        ENTRY_TIME = 0.0
                        TRIGGER_TOUCHED = False
                        save_state_all()
                        log_to_file("🧹 장 마감 강제 청산 완료 (CASH 상태 전환)")
                        send_telegram_message("🧹 장 마감 강제 청산 완료")

                # 2. 정규장 실시간 초고속 선행 스위칭 국면 가동
                elif is_normal_trading_time:
                    # 하이닉스와 KODEX 200의 현재가를 각각 동시에 호출
                    price_hynix = get_current_price_kor(KOR_MONITOR)
                    price_kodex = get_current_price_kor(KOR_LEV)
                    price_inv = get_current_price_kor(KOR_INV)
                    
                    if price_hynix and price_kodex:
                        # [배열 연산 확장] 2개의 독립 배열에 데이터 적재 및 상호 비교 패턴 분석 엔진 가동
                        update_dual_minute_history(KOR_MONITOR, price_hynix)
                        update_dual_minute_history(KOR_LEV, price_kodex)
                        
                        # raw_pattern: 매 초마다 도출되는 1차 날것의 신호
                        raw_pattern = classify_dual_asset_pattern()
                        micro_trend = check_micro_momentum(price_hynix)
                        
                        # 💡 [최소 유지 시간 3초 필터 로직 가동]
                        now_time = time.time()
                        if raw_pattern != PATTERN_STREAK["last_pattern"]:
                            # 패턴이 바뀌는 순간 타이머 리셋
                            PATTERN_STREAK["last_pattern"] = raw_pattern
                            PATTERN_STREAK["first_detected_time"] = now_time
                            validated_pattern = "NORMAL"
                        else:
                            # 동일한 패턴이 유지 중인 경우 지속된 시간을 계산
                            elapsed = now_time - PATTERN_STREAK["first_detected_time"]
                            validated_pattern = raw_pattern if elapsed >= 3.0 else "NORMAL"

                        # 백그라운드 지표 공유 바인딩
                        regime_mode = LATEST_INDICATORS["market_regime"]
                        market_momentum = LATEST_INDICATORS["market_momentum"]
                        ma_is_bull = LATEST_INDICATORS["ma_is_bull"]          
                        macd_is_bull = LATEST_INDICATORS["macd_is_bull"]      
                        curr_k, curr_d = LATEST_INDICATORS["curr_k"], LATEST_INDICATORS["curr_d"]
                        prev_k, prev_d = LATEST_INDICATORS["prev_k"], LATEST_INDICATORS["prev_d"]
                        
                        # 판단 서브 팩터 구조화
                        criteria = {
                            "is_golden_cross": (prev_k <= prev_d and curr_k > curr_d),
                            "is_dead_cross": (prev_k >= prev_d and curr_k < curr_d),
                            "is_rocket_pump": (market_momentum == "BULL" or micro_trend == "ROCKET_PUMP"),
                            "is_crash_panic": (market_momentum == "BEAR" or micro_trend == "CRASH_PANIC"),
                            "ma_is_bull": ma_is_bull, "macd_is_bull": macd_is_bull
                        }
#
                        market_filter = get_market_filter(
                            criteria,
                            LATEST_INDICATORS["adx_value"],
                            market_momentum
                        )

                        criteria["market_filter"] = market_filter
#

                        print_throttle_count += 1
                        if print_throttle_count >= 20:  
                            print(f"[Engine] Regime: {regime_mode} | ADX: {LATEST_INDICATORS['adx_value']:.2f} | Pattern: {validated_pattern} | Pos: {POSITION}")
                            print_throttle_count = 0

                        # ------------------------------------------------------
                        # 진입 의사결정 분기 스위칭 (현금 상태일 때 진입 실행)
                        # ------------------------------------------------------
                        if POSITION == "CASH":
                            # 💡 [전략 2] 변동성 노이즈 구간(09:00 ~ 09:15)인 경우 진입 연산 완전 차단
                            if is_witching_hour:
                                pass
                            elif validated_pattern == "EXPANSION":
                                pass
                            else:
                                # 🎛️ 시장 진단 판독 엔진 스위칭 가동
                                if regime_mode == "TREND_MODE":
                                    run_trend_following_strategy(price_kodex, price_inv, validated_pattern, micro_trend, criteria)
                                elif regime_mode == "RANGE_MODE":
                                    run_range_bound_strategy(price_kodex, price_inv, validated_pattern, criteria)

                        # ------------------------------------------------------
                        # 보유 포지션 실시간 반대 방향 추세 스위칭 탈출 감시 (수정 및 보완)
                        # ------------------------------------------------------
                        # 💡 [주의] 추세추종 모드일 때 "아예 포기"하기보다, 
                        # 잦은 컷&스위칭(Whipsaw)으로 계좌가 녹는 것을 방지하기 위해 
                        # 단기 스토캐스틱 신호에 의한 '실시간 추세 스위칭'을 차단하거나 조건을 극도로 강화합니다.
                        # 추세장에서는 스위칭 대신 하단에 배치된 트레일링 스톱(Trailing Stop)으로 청산하는 것이 안전합니다.
                        
                        elif POSITION == "KOR_LEV" and regime_mode == "TREND_MODE":
                            # 단순히 스토캐스틱 데드크로스로 스위칭하지 않고, 이평선과 MACD가 완벽히 붕괴되었을 때만 제한적 스위칭
                            if criteria["is_dead_cross"] and criteria["is_crash_panic"] and (not ma_is_bull) and (not macd_is_bull):
                                log_to_file("🔄 [추세 스위칭] 레버리지 ➡️ 인버스 가속 역발산 스위칭 기동")
                                if execute_order_kor(KOR_LEV, "SELL"):
                                    if price_inv and execute_order_kor(KOR_INV, "BUY"):
                                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
                                        save_state_all()
                                        send_telegram_message(f"🔄 [추세 스위칭 완료] 인버스 전환 성공!")
                                        continue

                        elif POSITION == "KOR_INV" and regime_mode == "TREND_MODE":
                            # 이평선 정배열 귀환 및 맥디 골든크로스 등 확실한 추세 반전시에만 스위칭
                            if criteria["is_golden_cross"] and criteria["is_rocket_pump"] and ma_is_bull and macd_is_bull:
                                log_to_file("🔄 [추세 스위칭] 인버스 ➡️ 레버리지 정방향 귀환 스위칭 기동")
                                if execute_order_kor(KOR_INV, "SELL"):
                                    if execute_order_kor(KOR_LEV, "BUY"):
                                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_kodex, price_kodex
                                        save_state_all()
                                        send_telegram_message(f"🔄 [추세 스위칭 완료] 레버리지 복귀 성공!")
                                        continue

                # ⚠️ 3. 실시간 고속 익절/손절 트레일링 및 생존 부스터 필터링
                if POSITION in ["KOR_LEV", "KOR_INV"]:
                    active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
                    current_price = get_current_price_kor(active_ticker)
                    
                    if current_price:
                        if current_price > PEAK_PRICE:
                            PEAK_PRICE = current_price
                            save_state_all()

                        # 💡 [전략 1] 시간 기반 타임아웃 제한 (30분 경과 시 강제 본전 근처 청산)
                        if ENTRY_TIME > 0.0 and (time.time() - ENTRY_TIME) >= (MAX_HOLDING_MINUTES * 60):
                            log_to_file(f"⏳ [타임아웃 구출 청산 트리거] {MAX_HOLDING_MINUTES}분간 목표 도달 실패로 기계적 청산 진행")
                            if execute_order_kor(active_ticker, "SELL"):
                                send_telegram_message(f"⏳ [타임아웃 청산] {MAX_HOLDING_MINUTES}분간 흐름 정체로 자금 회수 (CASH 회귀)")
                                POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                                ENTRY_TIME = 0.0
                                TRIGGER_TOUCHED = False
                                save_state_all()
                                continue

                        # 💡 [전략 3] 익절 트리거 도달 여부 감시 및 플래그 셋업
                        trigger_line = BUY_PRICE * (1.0 + (LIVE_CONFIG.get('TRIGGER_PERCENT', 2.0) / 100.0))
                        if not TRIGGER_TOUCHED and current_price >= trigger_line:
                            TRIGGER_TOUCHED = True
                            log_to_file("🎯 [본전 보호대 장착] 익절 트리거선 터치 완료! 손절선을 평단가 수수료 보정 레벨로 강제 고정합니다.")

                        # 국면별 트레일링 스톱 비율 설정
                        if LATEST_INDICATORS["market_regime"] == "RANGE_MODE":
                            ts_percent = min(1.0, LIVE_CONFIG.get('TRAILING_STOP_PERCENT', 1.0))
                        else:
                            ts_percent = LIVE_CONFIG.get('TRAILING_STOP_PERCENT', 1.5)
                            
                        # 💡 [전략 3] 익절 트리거 터치 후에는 하드 스톱 기준선을 내 평단가(+0.05% 수수료 버퍼)로 타이트하게 끌어올려 고정
                        if TRIGGER_TOUCHED:
                            hard_stop_price_line = BUY_PRICE * 1.0005
                        else:
                            hard_stop_price_line = BUY_PRICE * LIVE_CONFIG.get('HARD_STOP_PRICE', 0.97)

                        hard_stop_condition = (current_price <= hard_stop_price_line)

                        # 트레일링 스톱 익절 집행
                        if current_price <= PEAK_PRICE * (1.0 - (ts_percent / 100.0)):
                            if execute_order_kor(active_ticker, "SELL"):
                                log_to_file(f"🎉 [트레일링스톱 익절 청산] 가격: {current_price:,.0f}원 (국면: {LATEST_INDICATORS['market_regime']})")
                                send_telegram_message(f"🎉 [트레일링 익절] 청산 완료 ({LATEST_INDICATORS['market_regime']})")
                                POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                                ENTRY_TIME = 0.0
                                TRIGGER_TOUCHED = False
                                save_state_all()
                                continue

                        # 하드 로스컷 손절(또는 본전 보호 스톱) 집행
                        if hard_stop_condition:
                            if execute_order_kor(active_ticker, "SELL"):
                                log_to_file(f"😭 [하드 로스컷 손절 청산] 가격: {current_price:,.0f}원")
                                send_telegram_message(f"😭 [하드 로스컷] 방어 청산 완료")
                                POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                                TODAY_LOSS_COUNT += 1
                                save_state_all()
                                continue
            
            check_target_proximity()

        except Exception as e:
            log_to_file(f"통합 코어 루프 예외 발생: {e}")
                
        time.sleep(0.3)

# ==============================================================================
# 메인 제어 엔트리포인트 실행부
# ==============================================================================
init_db()

load_config_from_google_sheet()

# 🟢 [핵심 패치] 프로그램 켜지자마자 실제 잔고부터 긁어와서 프로그램 눈을 뜨게 만듦
# 1. 시작 시 최초 1회 무조건 동기화 실행
sync_initial_balance_on_start()

# 2. 기존 백그라운드 쓰레드들 기동
threading.Thread(target=telegram_bot_loop, daemon=True).start()
# ai 제미나이 오전 7시 가동.
threading.Thread(target=daily_scheduler_loop, daemon=True).start()

# 2. ⚡ [핵심 패치] 백그라운드 지표 연동 및 잔고 감시 통합 분리
threading.Thread(target=background_indicator_worker, daemon=True).start()
threading.Thread(target=balance_monitor_loop, daemon=True).start()
threading.Thread(target=check_and_notify_position_status_worker, daemon=True).start()

# 3. 메인 매매 코어 루프 시작 (메인 스레드 독점 점유 및 초고속 루프 전개)
trading_core_loop()