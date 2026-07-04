# -*- coding: utf-8 -*-
# server.py
# 6.2.0 (최소 유지 시간 3초, MA 추세 필터, 타임프레임 분리 최적화 버전)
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

print("Starting WaveEngine Dynamic Hybrid Server (Dual-Array Expansion Mode + SQLite History)...")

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

# 스레드 간 안전 공유를 위한 지표 저장소
LATEST_INDICATORS = {
    "ma_is_bull": True,
    "macd_is_bull": True,
    "curr_k": 50.0, "curr_d": 50.0, "prev_k": 50.0, "prev_d": 50.0,
    "market_momentum": "NEUTRAL",
    "updated": False,
    "validated_pattern": "NORMAL"  # 💡 3초 이상 검증되어 진입 가능한 최종 확정 패턴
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
            'minute': current_minute_floor,
            'open': current_price,
            'high': current_price,
            'low': current_price,
            'close': current_price,
            'volume': 1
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
    """
    [진화된 핵심 로직] SK하이닉스와 KODEX 200의 분봉 히스토리 배열 2개를 상호 연산 비교하여,
    선행 지표(하이닉스)와 추종 지표(KODEX 200) 간의 동조화 현상 및 괴리(Divergence)를 역학적으로 진단합니다.
    """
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
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG['APP_KEY'], "appSecret": CONFIG['APP_SECRET'],
        "tr_id": "FHKST01010100"
    }
    params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "001"}
    try:
        res = requests.get(url, headers=headers, params=params, timeout=10).json()
        sign = res.get('output', {}).get('prdy_vrss_sign', '3')
        
        # 삼성전자가 전일 대비 상승(1) 또는 상한(2) 일 때 -> 시장 상방(BULL)
        if sign in ['1', '2']: 
            return "BULL"
        # 삼성전자가 전일 대비 하락(4) 또는 하한(5) 일 때 -> 시장 하방(BEAR)
        elif sign in ['4', '5']: 
            return "BEAR"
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
    """5초마다 백그라운드에서 기술적 지표(MA 추세 필터 등)를 계산하여 메인 루프에 공급"""
    global LATEST_INDICATORS
    log_to_file("🤖 [백그라운드 지표 스레드] 가동 시작")
    while True:
        try:
            if not READY_FOR_TRADING:
                time.sleep(2)
                continue
            
            # 1분봉 데이터 동기화 및 연산 (타임프레임 분리를 통해 무거운 연산 격리)
            fetch_and_sync_minutes_to_sheet(KOR_MONITOR)
            curr_k, curr_d, prev_k, prev_d = calculate_stochastic_slow(KOR_MONITOR)
            trend_indicators = calculate_ma_and_macd(KOR_MONITOR)
            momentum = get_kospi200_futures_momentum()
            
            if curr_k is not None and trend_indicators is not None:
                LATEST_INDICATORS["ma_is_bull"] = trend_indicators.get("ma_is_bull", False)
                LATEST_INDICATORS["macd_is_bull"] = trend_indicators.get("macd_is_bull", False)
                LATEST_INDICATORS["curr_k"] = curr_k
                LATEST_INDICATORS["curr_d"] = curr_d
                LATEST_INDICATORS["prev_k"] = prev_k
                LATEST_INDICATORS["prev_d"] = prev_d
                LATEST_INDICATORS["market_momentum"] = momentum
                LATEST_INDICATORS["updated"] = True
        except Exception as e:
            log_to_file(f"⚠️ [지표 스레드 에러]: {e}")
            time.sleep(5) # <- 에러 발생 시 무한 루프 방지용 대기 필수
        time.sleep(5)

def fetch_and_sync_minutes_to_sheet(ticker):
    global spreadsheet
    if spreadsheet is None: return pd.DataFrame()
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
            
        tsheet = spreadsheet.worksheet("TRADE_SHEET")
        tsheet.clear()
        tsheet.update(range_name="A1:H2000", values=[df.columns.tolist()] + df.values.tolist())
        return df
    except Exception as e:
        log_to_file(f"❌ fetch_and_sync_minutes_to_sheet 오류 : {e}")
        return pd.DataFrame()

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
        "당신은 대한민국 ETF(KODEX200 레버리지 / KODEX 인버스) 자동매매 시스템을 위한 "
        "최상위 퀀트 전략 생성 AI입니다.\n\n"

        "당신의 목표는 단기 수익이 아니라 "
        "장기적으로 안정적인 누적 수익을 극대화하는 것입니다.\n"
        "과도한 매매를 피하고, 명확한 추세 구간에서만 진입하십시오.\n\n"

        "=================================================\n"
        "[입력 데이터]\n"
        "=================================================\n"
        "최근 390개의 1분봉 데이터 (가장 중요한 기준 데이터)\n\n"

        "컬럼 정의:\n"
        "- stck_prpr : 종가 (Close)\n"
        "- stck_oprc : 시가 (Open)\n"
        "- stck_hgpr : 고가 (High)\n"
        "- stck_lwpr : 저가 (Low)\n"
        "- cntg_vol  : 거래량 (Volume)\n\n"

        "시장 보조 지표:\n"
        f"- 390분 실시간 변동성: {vol_390m_daily_equivalent:.3f}%\n"
        f"- 최근 5일 ATR: {atr_5day_pct:.2f}%\n"
        f"- 최근 20일 평균 변동성: {vol_20day:.2f}%\n\n"

        "=================================================\n"
        "[시장 분석 원칙]\n"
        "=================================================\n"
        "1. 최근 390분 데이터가 가장 높은 우선순위입니다.\n"
        "2. 최신 데이터일수록 가중치를 높게 적용하십시오.\n"
        "3. 5일 ATR은 평균 변동성 기준으로만 사용하십시오.\n"
        "4. 20일 변동성은 과열/침체 판단용 보조 지표입니다.\n"
        "5. 가격 노이즈보다 구조적 추세(고점/저점)를 우선합니다.\n\n"

        "=================================================\n"
        "[STEP 1: MARKET_STATE 분류]\n"
        "=================================================\n"
        "반드시 아래 9개 중 하나만 선택하십시오:\n\n"

        "STRONG_TREND_UP\n"
        "TREND_UP\n"
        "RANGE\n"
        "BREAKOUT\n"
        "REVERSAL\n"
        "TREND_DOWN\n"
        "STRONG_TREND_DOWN\n"
        "HIGH_VOLATILITY\n"
        "LOW_VOLATILITY\n\n"

        "[판단 기준]\n"
        "- 고점/저점 구조 (Higher High / Lower Low)\n"
        "- 거래량 증가 또는 감소 추세\n"
        "- 캔들 방향성과 연속성\n"
        "- 변동성 확장 또는 수축\n"
        "- 추세 지속성 또는 붕괴 여부\n\n"

        "=================================================\n"
        "[STEP 2: 전략 파라미터 생성]\n"
        "=================================================\n"

        "① TRIGGER_PERCENT (익절 감시 시작 기준)\n"
        "- 의미: 매수 이후 수익이 발생했을 때 추적 익절(Trailing Stop)을 활성화하기 위한 기준 수익률\n"
        "- 중요: 진입 조건이 아니라 '익절 감시 시작 조건'이다\n"
        "- RANGE: 0.80 ~ 3.50\n"
        "- 박스권: 높게 설정 (익절 늦게 시작)\n"
        "- 강한 추세: 낮게 설정 (빠르게 수익 추적 시작)\n\n"

        "② TRAILING_STOP_PERCENT (추적 손절 폭)\n"
        "- 의미: 최고점 대비 하락 허용폭\n"
        "- 변동성 크면 크게 설정\n"
        "- 추세 강하면 크게 설정 (수익 유지 목적)\n"
        "- 횡보장에서는 작게 설정\n"
        "- 최소값: 0.50\n\n"

        "③ HARD_STOP_PRICE (최대 손절 기준)\n"
        "- 의미: 절대 손실 제한선\n"
        "- 기본 범위: 0.970 ~ 0.995\n"
        "- 변동성 증가 시 더 타이트하게 설정\n"
        "- 추세 확실 시 약간 완화 가능\n\n"

        "=================================================\n"
        "[추가 전략 규칙]\n"
        "=================================================\n"

        "- STRONG_TREND_UP:\n"
        "  → TRIGGER 낮게 / TRAILING 크게 / HARD_STOP 완화\n\n"

        "- STRONG_TREND_DOWN:\n"
        "  → 동일 원칙 적용 (역방향)\n\n"

        "- TREND_UP / TREND_DOWN:\n"
        "  → 균형형 설정 (중간값)\n\n"

        "- RANGE:\n"
        "  → TRIGGER 높게 (매매 빈도 감소)\n\n"

        "- BREAKOUT:\n"
        "  → TRIGGER 낮게 (초기 추세 추종)\n\n"

        "- REVERSAL:\n"
        "  → 가장 보수적 설정 (false breakout 방지)\n\n"

        "- HIGH_VOLATILITY:\n"
        "  → TRAILING 크게 (노이즈 대응)\n\n"

        "- LOW_VOLATILITY:\n"
        "  → TRAILING 작게 (빠른 청산)\n\n"

        "=================================================\n"
        "[STEP 3: 출력 규칙 (중요)]\n"
        "=================================================\n"

        "- 반드시 JSON만 출력\n"
        "- 설명, 주석, 코드블록 절대 금지\n"
        "- 추가 텍스트 절대 금지\n\n"

        "[출력 형식]\n"
        "{\n"
        '  "MARKET_STATE": "TREND_UP",\n'
        '  "CONFIDENCE": 92,\n'
        '  "SUMMARY": "최근 거래량 증가와 함께 상승 추세 유지",\n'
        '  "TRIGGER_PERCENT": 0.82,\n'
        '  "TRAILING_STOP_PERCENT": 0.63,\n'
        '  "HARD_STOP_PRICE": 0.986\n'
        "}\n\n"

        "CONFIDENCE:\n"
        "- 0~100 정수\n"
        "- 현재 MARKET_STATE 판단 확신도\n\n"

        "MARKET_STATE 규칙:\n"
        "- 반드시 9개 중 하나만 선택\n\n"

        "분석 데이터:\n"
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
            "MARKET_STATE",
            "CONFIDENCE",
            "SUMMARY",
            "TRIGGER_PERCENT",
            "TRAILING_STOP_PERCENT",
            "HARD_STOP_PRICE"
        ]

        for row in all_values:
            if not row or len(row) < 2:
                continue
            for i in range(len(row)-1):
                k = str(row[i]).strip()
                v = str(row[i+1]).strip()
                if k in VALID_KEYS:
                    sheet_dict[k] = v
                    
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
    except:
        return None

# ==============================================================================
# 🟢 [핵심 추가] 한투 계좌에서 해당 종목의 실시간 보유 수량을 원격 조회하는 함수
# ==============================================================================
def get_actual_hold_qty(ticker):
    if IS_SIMULATION:
        return QUANTITY
    tok = get_access_token()
    if not tok: return 0
    
    # url = f"{CONFIG['URL_BASE')]/uapi/domestic-stock/v1/trading/inquire-balance"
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
    if not token:
        return None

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
    except:
        return None
    
# ==============================================================================
# ⚡ 주문 집행 엔진 개조 (매매 발생 시 SQLite 영구 적재 연동)
# ==============================================================================    
def execute_order_kor(ticker, side):
    global QUANTITY, IS_SIMULATION, TODAY_BUY_COUNT, TODAY_SELL_COUNT
    global BUY_PRICE, PEAK_PRICE, POSITION
    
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
        else:
            qty_to_log = QUANTITY
            QUANTITY = 0
            TODAY_SELL_COUNT += 1
            BUY_PRICE, PEAK_PRICE = 0, 0
            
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
            else:
                QUANTITY, BUY_PRICE, PEAK_PRICE = 0, 0, 0
                TODAY_SELL_COUNT += 1
                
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
                        send_telegram_message(f"📊 [추적]\n• 보유: {POSITION}\n• 수익률: {yield_pct:+.2f}%\n• 패턴상태: {LIVE_CONFIG.get('DYNAMIC_PATTERN', 'NORMAL')}")
        except: pass
        time.sleep(30)

# ==============================================================================
# 📥 텔레그램 실시간 명령어 수신 루프 (독립 스레드)
# ==============================================================================
def telegram_bot_loop():
    global IS_RUNNING, IS_SIMULATION, POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE, TODAY_SELL_COUNT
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
                    save_state_all()
                    send_telegram_message("▶️ [실전 매매] 코어 엔진 스타트! 레버리지 상방 추적을 시작합니다.")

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
                        f"• 진입 평단가: {f'{BUY_PRICE:,.0f}원' if BUY_PRICE > 0 else '없음'}\n• 현재 보유수량: {QUANTITY}개\n"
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
    already_done = False
    while True:
        try:
            now = datetime.now(timezone.utc).astimezone(KST)
            # 매일 아침 7시 정각에 최적화 AI 실행
            if now.hour == 7 and now.minute == 0:
                if not already_done:
                    daily_data_sync_and_ai_job()
                    already_done = True
            else:
                already_done = False
        except Exception as e:
            print(f"🚨 [Scheduler Exception] : {e}")
        time.sleep(30)

def calculate_stochastic_slow(ticker, n=14, m=3, t=3):
    """
    KODEX 200 레버리지의 현재 분봉 및 직전 분봉의 스토캐스틱 Slow %K, %D 값을 계산합니다.
    최적 파라미터인 (14, 3, 3)을 기본값으로 적용했습니다.
    """
    try:
        df = fetch_and_sync_minutes_to_sheet(ticker)
        if df is None or df.empty or len(df) < n + m + t + 2: return None, None, None, None
        df['stck_prpr'] = pd.to_numeric(df['stck_prpr'])
        df['stck_hgpr'] = pd.to_numeric(df['stck_hgpr'])
        df['stck_lwpr'] = pd.to_numeric(df['stck_lwpr'])

        # Stochastic 계산
        low_n = df['stck_lwpr'].rolling(window=n).min()
        high_n = df['stck_hgpr'].rolling(window=n).max()
        fast_k = ((df['stck_prpr'] - low_n) / (high_n - low_n + 1e-9)) * 100

        slow_k = fast_k.rolling(window=m).mean()
        slow_d = slow_k.rolling(window=t).mean()
        return float(slow_k.iloc[-1]), float(slow_d.iloc[-1]), float(slow_k.iloc[-2]), float(slow_d.iloc[-2])
    except: return None, None, None, None

def calculate_ma_and_macd(ticker, short_ma=20, long_ma=60, macd_fast=12, macd_slow=26, macd_signal=9):
    """
    최근 분봉 데이터를 바탕으로 이동평균선 및 MACD 지표를 계산합니다.
    """
    try:
        df = fetch_and_sync_minutes_to_sheet(ticker)
        if df is None or df.empty or len(df) < long_ma + macd_slow:
            return None
        
        # 안전하게 과거순 정렬 보장 및 숫자형 변환
        df = df.copy()
        df['stck_prpr'] = pd.to_numeric(df['stck_prpr'])
        
        # 1. 이동평균선 계산
        df['ma_short'] = df['stck_prpr'].rolling(window=short_ma).mean()
        df['ma_long'] = df['stck_prpr'].rolling(window=long_ma).mean()
        
        # 2. MACD 계산
        ema_fast = df['stck_prpr'].ewm(span=macd_fast, adjust=False).mean()
        ema_slow = df['stck_prpr'].ewm(span=macd_slow, adjust=False).mean()
        df['macd'] = ema_fast - ema_slow
        df['macd_signal'] = df['macd'].ewm(span=macd_signal, adjust=False).mean()
        
        # NaN 제거 후 마지막 행 추출
        df.dropna(subset=['ma_short', 'ma_long', 'macd', 'macd_signal'], inplace=True)
        return {
            "ma_is_bull": float(df['ma_short'].iloc[-1]) > float(df['ma_long'].iloc[-1]), 
            "macd_is_bull": float(df['macd'].iloc[-1]) > float(df['macd_signal'].iloc[-1]) 
        }
    except Exception as e:
        log_to_file(f"⚠️ [MA/MACD 계산 에러]: {e}")
        return None
         

# ==============================================================================
# 🔄 ⚡ 1초 선행 감시 및 초고속 매매 코어 루프
# ==============================================================================
# def trading_core_loop():
#     """하이닉스 가격 변동을 감시하며, MA/MACD를 '추세 차단 필터'로 사용하는 최적화 엔진"""
#     global POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TODAY_LOSS_COUNT, IS_RUNNING
    
#     log_to_file("🚀 초고속 1초 선행 감시 하이브리드 엔진 매매 코어 기동 완료.")
#     KST = timezone(timedelta(hours=9))
    
#     # 디스크 과부하 및 루프 지연 방지용 화면 출력 제한 주기 설정 (약 5초 단위)
#     print_throttle_count = 0 

#     while True:
#         try:
#             if not READY_FOR_TRADING:
#                 time.sleep(1)
#                 continue

#             now_kst = datetime.now(timezone.utc).astimezone(KST)
#             current_min = now_kst.hour * 60 + now_kst.minute
            
#             is_kor_time = (9 * 60 <= current_min < 15 * 60 + 30)          
#             is_liquidation_time = (15 * 60 + 20 <= current_min < 15 * 60 + 30)
#             is_normal_trading_time = (9 * 60 <= current_min < 15 * 60 + 20)

#             if TODAY_LOSS_COUNT >= CONFIG.get("CONSECUTIVE_LOSS_LIMIT", 3):
#                 time.sleep(10)
#                 continue

#             if IS_RUNNING and is_kor_time:
#                 # 1. 장 마감 강제 청산
#                 if is_liquidation_time and POSITION != "CASH":
#                     active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
#                     if execute_order_kor(ticker=active_ticker, side="SELL"):
#                         POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0.0, 0.0, 0
#                         save_state_all()
#                         log_to_file("🧹 장 마감 강제 청산 완료 (CASH 상태 전환)")
#                         send_telegram_message("🧹 장 마감 강제 청산 완료")

#                 # 2. 정규장 실시간 초고속 선행 스위칭
#                 elif is_normal_trading_time:
#                     # 💡 하이닉스와 KODEX 200의 현재가를 각각 동시에 호출
#                     price_hynix = get_current_price_kor(KOR_MONITOR)
#                     price_kodex = get_current_price_kor(KOR_LEV)
                    
#                     if price_hynix and price_kodex:
#                         # 💡 [배열 연산 확장] 2개의 독립 배열에 데이터 적재 및 상호 비교 패턴 분석 엔진 가동
#                         update_dual_minute_history(KOR_MONITOR, price_hynix)
#                         update_dual_minute_history(KOR_LEV, price_kodex)
                        
#                         current_pattern = classify_dual_asset_pattern()
#                         micro_trend = check_micro_momentum(price_hynix)
                        
#                         # 백그라운드 스레드 기술 지표 참조
#                         market_momentum = LATEST_INDICATORS["market_momentum"]
#                         ma_is_bull = LATEST_INDICATORS["ma_is_bull"]
#                         macd_is_bull = LATEST_INDICATORS["macd_is_bull"]
#                         curr_k, curr_d = LATEST_INDICATORS["curr_k"], LATEST_INDICATORS["curr_d"]
#                         prev_k, prev_d = LATEST_INDICATORS["prev_k"], LATEST_INDICATORS["prev_d"]
                        
#                         # 📈 크로스 시그널 규칙 정의
#                         is_golden_cross = (prev_k <= prev_d and curr_k > curr_d)
#                         is_dead_cross = (prev_k >= prev_d and curr_k < curr_d)

#                         # 🎯 마이크로 가속도 및 모멘텀 규칙 정의
#                         is_rocket_pump = (market_momentum == "BULL" or micro_trend == "ROCKET_PUMP")
#                         is_crash_panic = (market_momentum == "BEAR" or micro_trend == "CRASH_PANIC")

#                         print_throttle_count += 1
#                         if print_throttle_count >= 100:  
#                             print(f"[Live] Hynix: {price_hynix} | KODEX: {price_kodex} | Pattern: {current_pattern}")
#                             print_throttle_count = 0

#                         # ------------------------------------------------------
#                         # CASE 1: 현금 대기 중일 때 진입 판단
#                         # ------------------------------------------------------
#                         if POSITION == "CASH":
#                             # 💡 디싱크/확산형(EXPANSION) 노이즈 구간일 때는 진입 조건을 스킵하여 철저히 자산 방어
#                             if current_pattern == "EXPANSION":
#                                 pass
#                             else:
#                                 # 🎯 [규칙 결합] 레버리지 롱 진입: 골든크로스 발생 + (가속도 폭등 OR 시장 상방) + 이평/MACD 정배열 필터 통과 시
#                                 if is_golden_cross and is_rocket_pump and ma_is_bull and macd_is_bull:
#                                     if execute_order_kor(KOR_LEV, "BUY"):
#                                         POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_kodex, price_kodex
#                                         save_state_all()
#                                         send_telegram_message(f"🚀 [초고속 진입] 레버리지 롱 구매 완료! 패턴:[{current_pattern}] 가속도:[{micro_trend}]")
                                
#                                 # 🎯 [규칙 결합] 인버스 숏 진입: 데드크로스 발생 + (가속도 폭락 OR 시장 하방) + 이평/MACD 역배열 필터 통과 시
#                                 elif is_dead_cross and is_crash_panic and (not ma_is_bull) and (not macd_is_bull):
#                                     price_inv = get_current_price_kor(KOR_INV)
#                                     if price_inv and execute_order_kor(KOR_INV, "BUY"):
#                                         POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
#                                         save_state_all()
#                                         send_telegram_message(f"📉 [초고속 진입] 인버스 숏 구매 완료! 패턴:[{current_pattern}] 가속도:[{micro_trend}]")

#                         # ------------------------------------------------------
#                         # CASE 2: 레버리지 보유 중 ➡️ 인버스로 스위칭
#                         # ------------------------------------------------------
#                         elif POSITION == "KOR_LEV":
#                             # 🎯 보유 중 스위칭 규칙 역방향 조건 완벽 결합
#                             if is_dead_cross and is_crash_panic and (not ma_is_bull) and (not macd_is_bull):
#                                 log_to_file("🔄 [스위칭] 레버리지 ➡️ 인버스 즉시 가속 스위칭 기동")
#                                 if execute_order_kor(KOR_LEV, "SELL"):
#                                     price_inv = get_current_price_kor(KOR_INV)
#                                     if price_inv and execute_order_kor(KOR_INV, "BUY"):
#                                         POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
#                                         save_state_all()
#                                         send_telegram_message(f"🔄 [스위칭 완료] 인버스 전환 성공! 가속도:[{micro_trend}]")
#                                         continue

#                         # ------------------------------------------------------
#                         # CASE 3: 인버스 보유 중 ➡️ 레버리지로 스위칭
#                         # ------------------------------------------------------
#                         elif POSITION == "KOR_INV":
#                             # 🎯 보유 중 스위칭 규칙 정방향 조건 완벽 결합
#                             if is_golden_cross and is_rocket_pump and ma_is_bull and macd_is_bull:
#                                 log_to_file("🔄 [스위칭] 인버스 ➡️ 레버리지 즉시 가속 복귀 기동")
#                                 if execute_order_kor(KOR_INV, "SELL"):
#                                     if execute_order_kor(KOR_LEV, "BUY"):
#                                         POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_kodex, price_kodex
#                                         save_state_all()
#                                         send_telegram_message(f"🔄 [스위칭 완료] 레버리지 복귀 성공! 가속도:[{micro_trend}]")
#                                         continue

#                 # ⚠️ 실보유 종목 기반 익절/손절 감시 기동
#                 if POSITION in ["KOR_LEV", "KOR_INV"]:
#                     active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
#                     current_price = get_current_price_kor(active_ticker)
                    
#                     if current_price:
#                         if current_price > PEAK_PRICE:
#                             PEAK_PRICE = current_price
#                             save_state_all()

#                         # 💡 수렴/확산/V반등 패턴에 의해 실시간 변조된 TRIGGER_PERCENT 및 TRAILING_STOP_PERCENT 연동
#                         ts_percent = LIVE_CONFIG.get('TRAILING_STOP_PERCENT', 1.5)
#                         hard_stop_condition = (current_price <= (BUY_PRICE * LIVE_CONFIG.get('HARD_STOP_PRICE', 0.97)))

#                         if current_price <= PEAK_PRICE * (1.0 - (ts_percent / 100.0)):
#                             if execute_order_kor(active_ticker, "SELL"):
#                                 log_to_file(f"🎉 [트레일링스톱 익절 청산] 가격: {current_price:,.0f}원 (최고가: {PEAK_PRICE:,.0f}원)")
#                                 send_telegram_message(f"🎉 [트레일링스톱 익절] 청산가: {current_price:,.0f}원")
#                                 POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
#                                 save_state_all()
#                                 continue

#                         if hard_stop_condition:
#                             if execute_order_kor(active_ticker, "SELL"):
#                                 log_to_file(f"😭 [하드 로스컷 손절 청산] 가격: {current_price:,.0f}원 (진입가: {BUY_PRICE:,.0f}원)")
#                                 send_telegram_message(f"😭 [하드 로스컷] 청산가: {current_price:,.0f}원")
#                                 POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
#                                 TODAY_LOSS_COUNT += 1
#                                 save_state_all()
#                                 continue
            
#             check_target_proximity()

#         except Exception as e:
#             log_to_file(f"통합 코어 루프 예외 발생: {e}")
                
#         # ⚡ [핵심 수정] 5초 대기를 0.05초(50ms)로 완전히 줄여 초당 수십 회의 틱 도달 속도를 빈틈없이 모니터링합니다.
#         # time.sleep(0.05)
#         time.sleep(0.3)
# ==============================================================================
# 🔄 ⚡ 1초 선행 감시 및 초고속 매매 코어 루프 (듀얼 자산 패턴 전용 매매 버전)
# ==============================================================================
def trading_core_loop():
    """1초 주기로 청산(익절/손절)을 초고속 체크하되, 진입은 3초 연속 지속성 및 추세 필터를 거쳐 연산합니다."""
    global POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TODAY_LOSS_COUNT, IS_RUNNING, PATTERN_STREAK
    
    log_to_file("🚀 초고속 1초 선행 감시 하이브리드 엔진 매매 코어 기동 완료.")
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

            if TODAY_LOSS_COUNT >= CONFIG.get("CONSECUTIVE_LOSS_LIMIT", 3):
                time.sleep(10)
                continue

            if IS_RUNNING and is_kor_time:
                # 1. 장 마감 강제 청산 (초고속 즉시 수행)
                if is_liquidation_time and POSITION != "CASH":
                    active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
                    if execute_order_kor(ticker=active_ticker, side="SELL"):
                        POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0.0, 0.0, 0
                        save_state_all()
                        log_to_file("🧹 장 마감 강제 청산 완료 (CASH 상태 전환)")
                        send_telegram_message("🧹 장 마감 강제 청산 완료")

                # 2. 정규장 실시간 초고속 선행 스위칭
                elif is_normal_trading_time:
                    # 하이닉스와 KODEX 200의 현재가를 각각 동시에 호출
                    price_hynix = get_current_price_kor(KOR_MONITOR)
                    price_kodex = get_current_price_kor(KOR_LEV)
                    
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
                            if elapsed >= 3.0:
                                validated_pattern = raw_pattern  # 3초 관문 통과 확정
                            else:
                                validated_pattern = "NORMAL"

                        # 백그라운드 스레드 공급 지표 바인딩
                        market_momentum = LATEST_INDICATORS["market_momentum"]
                        ma_is_bull = LATEST_INDICATORS["ma_is_bull"]          # 💡 1. MA 추세 필터
                        macd_is_bull = LATEST_INDICATORS["macd_is_bull"]      # 💡 2. MACD 추세 필터
                        
                        curr_k, curr_d = LATEST_INDICATORS["curr_k"], LATEST_INDICATORS["curr_d"]
                        prev_k, prev_d = LATEST_INDICATORS["prev_k"], LATEST_INDICATORS["prev_d"]
                        
                        is_golden_cross = (prev_k <= prev_d and curr_k > curr_d)
                        is_dead_cross = (prev_k >= prev_d and curr_k < curr_d)
                        is_rocket_pump = (market_momentum == "BULL" or micro_trend == "ROCKET_PUMP")
                        is_crash_panic = (market_momentum == "BEAR" or micro_trend == "CRASH_PANIC")

                        print_throttle_count += 1
                        if print_throttle_count >= 20:  
                            print(f"[감시] Raw: {raw_pattern} | Validated: {validated_pattern} | MA_Bull: {ma_is_bull}")
                            print_throttle_count = 0

                        # ------------------------------------------------------
                        # CASE 1: 현금 대기 중 진입 판단 (3초 검증된 패턴 + 추세필터 조건 일치 필수)
                        # ------------------------------------------------------
                        if POSITION == "CASH":
                            if validated_pattern == "EXPANSION":
                                pass
                            else:
                                # 💡 조건 결합: 크로스 + 모멘텀 + MA 정배열(상방) + MACD 정배열 통과 시 진입
                                if is_golden_cross and is_rocket_pump and ma_is_bull and macd_is_bull:
                                    if execute_order_kor(KOR_LEV, "BUY"):
                                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_kodex, price_kodex
                                        save_state_all()
                                        send_telegram_message(f"🚀 [진입] 레버리지 롱! 패턴:{validated_pattern} (추세 필터 통과)")
                                
                                # 💡 조건 결합: 데드크로스 + 하방모멘텀 + MA 역배열(하방) + MACD 역배열 통과 시 진입
                                elif is_dead_cross and is_crash_panic and (not ma_is_bull) and (not macd_is_bull):
                                    price_inv = get_current_price_kor(KOR_INV)
                                    if price_inv and execute_order_kor(KOR_INV, "BUY"):
                                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
                                        save_state_all()
                                        send_telegram_message(f"📉 [진입] 인버스 숏! 패턴:{validated_pattern} (추세 필터 통과)")

                        # ------------------------------------------------------
                        # CASE 2: 레버리지 보유 중 ➡️ 인버스로 스위칭 조건
                        # ------------------------------------------------------
                        elif POSITION == "KOR_LEV":
                            if is_dead_cross and is_crash_panic and (not ma_is_bull) and (not macd_is_bull):
                                log_to_file("🔄 [스위칭 신호 감지] 레버리지 ➡️ 인버스 필터 통과 즉시 실행")
                                if execute_order_kor(KOR_LEV, "SELL"):
                                    price_inv = get_current_price_kor(KOR_INV)
                                    if price_inv and execute_order_kor(KOR_INV, "BUY"):
                                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
                                        save_state_all()
                                        send_telegram_message(f"🔄 [스위칭 완료] 인버스 전환 성공! 패턴:[{validated_pattern}]")
                                        continue

                        # ------------------------------------------------------
                        # CASE 3: 인버스 보유 중 ➡️ 레버리지로 스위칭 조건
                        # ------------------------------------------------------
                        elif POSITION == "KOR_INV":
                            if is_golden_cross and is_rocket_pump and ma_is_bull and macd_is_bull:
                                log_to_file("🔄 [스위칭 신호 감지] 인버스 ➡️ レ버리지 필터 통과 즉시 실행")
                                if execute_order_kor(KOR_INV, "SELL"):
                                    if execute_order_kor(KOR_LEV, "BUY"):
                                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_kodex, price_kodex
                                        save_state_all()
                                        send_telegram_message(f"🔄 [스위칭 완료] 레버리지 복귀 성공! 패턴:[{validated_pattern}]")
                                        continue

                # ⚠️ 3. 실시간 고속 익절/손절 트레일링 청산 감시 (1초 단위 실시간 유지)
                if POSITION in ["KOR_LEV", "KOR_INV"]:
                    active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
                    current_price = get_current_price_kor(active_ticker)
                    
                    if current_price:
                        if current_price > PEAK_PRICE:
                            PEAK_PRICE = current_price
                            save_state_all()

                        # 수렴/확산/V반등 패턴에 의해 실시간 변조된 TRIGGER_PERCENT 및 TRAILING_STOP_PERCENT 연동
                        ts_percent = LIVE_CONFIG.get('TRAILING_STOP_PERCENT', 1.5)
                        hard_stop_condition = (current_price <= (BUY_PRICE * LIVE_CONFIG.get('HARD_STOP_PRICE', 0.97)))

                        if current_price <= PEAK_PRICE * (1.0 - (ts_percent / 100.0)):
                            if execute_order_kor(active_ticker, "SELL"):
                                log_to_file(f"🎉 [트레일링스톱 익절 청산] 가격: {current_price:,.0f}원 (최고가: {PEAK_PRICE:,.0f}원)")
                                send_telegram_message(f"🎉 [트레일링스톱 익절] 청산가: {current_price:,.0f}원")
                                POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                                save_state_all()
                                continue

                        if hard_stop_condition:
                            if execute_order_kor(active_ticker, "SELL"):
                                log_to_file(f"😭 [하드 로스컷 손절 청산] 가격: {current_price:,.0f}원 (진입가: {BUY_PRICE:,.0f}원)")
                                send_telegram_message(f"😭 [하드 로스컷] 청산가: {current_price:,.0f}원")
                                POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                                TODAY_LOSS_COUNT += 1
                                save_state_all()
                                continue
            
            check_target_proximity()

        except Exception as e:
            log_to_file(f"통합 코어 루프 예외 발생: {e}")
                
        time.sleep(0.3)

################################################################################
# 메인 제어 엔트리포인트 실행부
################################################################################
# 💾 DB 초기화 기동
init_db()

load_config_from_google_sheet()

# 🟢 [핵심 패치] 프로그램 켜지자마자 실제 잔고부터 긁어와서 프로그램 눈을 뜨게 만듦
# 1. 시작 시 최초 1회 무조건 동기화 실행
sync_initial_balance_on_start()

# 2. 기존 백그라운드 쓰레드들 기동
threading.Thread(target=telegram_bot_loop, daemon=True).start()
# ai 오전 7시 가동.
threading.Thread(target=daily_scheduler_loop, daemon=True).start()

# 2. ⚡ [핵심 패치] 백그라운드 지표 연동 및 잔고 감시 통합 분리
threading.Thread(target=background_indicator_worker, daemon=True).start()
threading.Thread(target=balance_monitor_loop, daemon=True).start()
threading.Thread(target=check_and_notify_position_status_worker, daemon=True).start()

# 3. 메인 매매 코어 루프 시작 (메인 스레드 독점 점유 및 초고속 루프 전개)
trading_core_loop()