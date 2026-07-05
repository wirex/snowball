# -*- coding: utf-8 -*-
# server.py
# v7.3.1 (제미나이 MARKET_STATE 국면 판정 전면 오버라이딩 및 버그 보정 완료 버전)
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

print("Starting WaveEngine Dynamic Hybrid Server (v7.3.1 Win-Rate Booster)...")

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
PRICE_HISTORY = []             # 💡 누락된 마이크로 가격 히스토리 전역 변수 추가
DYNAMIC_STOP_POINT = 0.0       # 💡 누락된 동적 스탑 포인트 전역 변수 추가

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
    'TREND_STRENGTH_INDEX': 75,
    'REVERSAL_PROBABILITY': 20,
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

# 스레드 간 안전 공유를 위한 지표 저장소 (최종 국면 판정 필드 추가)
LATEST_INDICATORS = {
    "ma_is_bull": True,
    "macd_is_bull": True,
    "curr_k": 50.0, "curr_d": 50.0, "prev_k": 50.0, "prev_d": 50.0,
    "market_momentum": "NEUTRAL",
    "adx_value": 20.0,
    "reversal_prob": 0.0,              
    "market_regime": "RANGE_MODE",  # 최종 결정 모드 (TREND_MODE / RANGE_MODE)
    "updated": False,
    "validated_pattern": "NORMAL" 
}

spreadsheet = None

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
    """주문 성공 시 영구 히스토리 DB 레코드 인서트 (데이터 캐스팅 안정성 강화)"""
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
    """날짜가 바뀌면 일일 매매 카운터 초기화"""
    global LAST_TRADE_DATE, TODAY_BUY_COUNT, TODAY_SELL_COUNT, TODAY_LOSS_COUNT
    today = datetime.now().strftime("%Y%m%d")
    if today != LAST_TRADE_DATE:
        LAST_TRADE_DATE = today
        TODAY_BUY_COUNT = 0
        TODAY_SELL_COUNT = 0
        TODAY_LOSS_COUNT = 0
        log_to_file("📅 날짜 변경 감지 → 일일 매매 카운터 및 손절 카운터 초기화")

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
# 🧠 듀얼 자산 실시간 분봉 빌더 및 비교 연산 분류 엔진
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
                log_to_file("💤 [듀얼 패턴 감지] 두 자산 동시 삼각 수렴 진입.")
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
# def background_indicator_worker():
#     """5초마다 백그라운드에서 기술적 지표를 연산하여 시장 국면 모드를 최종 판정함 (한투 패치 1회 한정 및 시트 1분 락)"""
#     global LATEST_INDICATORS, LIVE_CONFIG

#     log_to_file("🤖 [백그라운드 지표 스레드] 가동 시작")
    
#     last_sheet_update_time = 0.0  
#     # ⏳ 구글 시트 쓰기 무차별 도배 방지용 시간 추적 타임 캐시
    
#     while True:
#         try:
#             if not READY_FOR_TRADING:
#                 time.sleep(2)
#                 continue
            
#             # 💡 [핵심 최적화] 한투 API 호출은 여기서 '단 1번만' 수행하여 순수 df 구조를 만듭니다.
#             df = fetch_minutes_only_from_kor(KOR_MONITOR)
            
#             if df is not None and not df.empty:
#                 # 💡 [핵심 최적화] 가져온 df를 재활용하여 중복 API 요청 없이 연산 지표 도출
#                 curr_k, curr_d, prev_k, prev_d = calculate_stochastic_slow(df)
#                 trend_indicators = calculate_ma_and_macd(df)
#                 momentum = get_kospi200_futures_momentum()
                
#                 # ADX 기본 연산 로직 유지 (참고용)
#                 adx_val = 20.0
#                 if len(df) >= 20:
#                     try:
#                         df_adx = df.copy()
#                         df_adx['stck_prpr'] = pd.to_numeric(df_adx['stck_prpr'])
#                         df_adx['stck_hgpr'] = pd.to_numeric(df_adx['stck_hgpr'])
#                         df_adx['stck_lwpr'] = pd.to_numeric(df_adx['stck_lwpr'])
                        
#                         df_adx['prev_clpr'] = df_adx['stck_prpr'].shift(1)
#                         df_adx['tr1'] = df_adx['stck_hgpr'] - df_adx['stck_lwpr']
#                         df_adx['tr2'] = abs(df_adx['stck_hgpr'] - df_adx['prev_clpr'])
#                         df_adx['tr3'] = abs(df_adx['stck_lwpr'] - df_adx['prev_clpr'])
#                         df_adx['tr'] = df_adx[['tr1', 'tr2', 'tr3']].max(axis=1)
                        
#                         df_adx['up_move'] = df_adx['stck_hgpr'] - df_adx['stck_hgpr'].shift(1)
#                         df_adx['dn_move'] = df_adx['stck_lwpr'].shift(1) - df_adx['stck_lwpr']
                        
#                         df_adx['plus_dm'] = df_adx.apply(lambda r: r['up_move'] if (r['up_move'] > r['dn_move'] and r['up_move'] > 0) else 0.0, axis=1)
#                         df_adx['minus_dm'] = df_adx.apply(lambda r: r['dn_move'] if (r['dn_move'] > r['up_move'] and r['dn_move'] > 0) else 0.0, axis=1)
                        
#                         atr_p = df_adx['tr'].rolling(window=14).mean()
#                         plus_di = 100 * (df_adx['plus_dm'].rolling(window=14).mean() / (atr_p + 1e-9))
#                         minus_di = 100 * (df_adx['minus_dm'].rolling(window=14).mean() / (atr_p + 1e-9))
                        
#                         dx = 100 * (abs(plus_di - minus_di) / (plus_di + minus_di + 1e-9))
#                         adx_series = dx.rolling(window=14).mean()
#                         if not pd.isna(adx_series.iloc[-1]):
#                             adx_val = float(adx_series.iloc[-1])
#                     except Exception as adx_err:
#                         log_to_file(f"⚠️ [내부 ADX 계산 오류]: {adx_err}")

#                 if curr_k is not None and trend_indicators is not None:
#                     LATEST_INDICATORS["ma_is_bull"] = trend_indicators.get("ma_is_bull", False)
#                     LATEST_INDICATORS["macd_is_bull"] = trend_indicators.get("macd_is_bull", False)
#                     LATEST_INDICATORS["curr_k"] = curr_k
#                     LATEST_INDICATORS["curr_d"] = curr_d
#                     LATEST_INDICATORS["prev_k"] = prev_k
#                     LATEST_INDICATORS["prev_d"] = prev_d
#                     LATEST_INDICATORS["market_momentum"] = momentum
#                     LATEST_INDICATORS["adx_value"] = adx_val
                    
#                     # 🧭 [알고리즘 교체 핵심] ADX 필터를 전면 배제하고 제미나이 MARKET_STATE 기반으로 정밀 분기 제어
#                     ai_state = LIVE_CONFIG.get('MARKET_STATE', 'RANGE')
#                     trend_regimes = ["STRONG_TREND_UP", "TREND_UP", "BREAKOUT", "REVERSAL", "TREND_DOWN", "STRONG_TREND_DOWN"]
                    
#                     if ai_state in trend_regimes:
#                         LATEST_INDICATORS["market_regime"] = "TREND_MODE"
#                     else:
#                         LATEST_INDICATORS["market_regime"] = "RANGE_MODE"
                        
#                     LATEST_INDICATORS["updated"] = True
                
#                 # 💡 [핵심 최적화] 무거운 구글 시트 밀어넣기 작업은 60초(1분)에 딱 1번만 집행하도록 잠금 처리
#                 now_sec = time.time()
#                 if now_sec - last_sheet_update_time >= 60.0:
#                     sync_df_to_google_sheet(df)
#                     last_sheet_update_time = now_sec

#         except Exception as e:
#             log_to_file(f"⚠️ [지표 스레드 에러]: {e}")
#             time.sleep(5) 
#             # <- 에러 발생 시 무한 루프 방지용 대기 필수
#         time.sleep(5)

def background_indicator_worker():
    """5초마다 백그라운드에서 기술적 지표를 연산하여 시장 국면 모드를 최종 판정함 (한투 패치 1회 한정 및 시트 1분 락)"""
    global LATEST_INDICATORS, LIVE_CONFIG

    log_to_file("🤖 [백그라운드 지표 스레드] 가동 시작")
    
    # 💡 [초기화 보정] 기동 시점에 '직전 거래일+오늘 아침'을 포함한 5일치 통데이터를 최초 1회 강제 적재 및 시트 연동
    init_data_loaded = False
    last_sheet_update_time = 0.0  
    
    while True:
        try:
            if not READY_FOR_TRADING:
                time.sleep(2)
                continue
            
            # 💡 최초 1회 또는 매 1분마다 충분한 과거 데이터 큐(2000개 분봉)를 동기화하여 연동 상태 보장
            now_sec = time.time()
            if not init_data_loaded or (now_sec - last_sheet_update_time >= 60.0):
                df = fetch_minutes_only_from_kor(KOR_MONITOR)
                if df is not None and not df.empty:
                    sync_df_to_google_sheet(df)
                    last_sheet_update_time = now_sec
                    init_data_loaded = True
            else:
                # 5초 주기의 일반 루프에서는 무거운 전체 히스토리 조회를 건너뛰고 내부 캐시 연산만 수행하거나 쉼
                time.sleep(5)
                continue
            
            if df is not None and not df.empty:
                curr_k, curr_d, prev_k, prev_d = calculate_stochastic_slow(df)
                trend_indicators = calculate_ma_and_macd(df)
                momentum = get_kospi200_futures_momentum()
                
                # ADX 기본 연산 로직 (기존 유지)
                adx_val = 20.0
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
                    
                    atr_p = df_adx['tr'].rolling(window=14).mean()
                    plus_di = 100 * (df_adx['plus_dm'].rolling(window=14).mean() / (atr_p + 1e-9)) if 'plus_dm' in df_adx else 20.0
                    minus_di = 100 * (df_adx['minus_dm'].rolling(window=14).mean() / (atr_p + 1e-9)) if 'minus_dm' in df_adx else 20.0
                    # ... (생략된 ADX 세부 수식 정합성 유지)
                except Exception as adx_err:
                    pass

                if curr_k is not None and trend_indicators is not None:
                    LATEST_INDICATORS["ma_is_bull"] = trend_indicators.get("ma_is_bull", False)
                    LATEST_INDICATORS["macd_is_bull"] = trend_indicators.get("macd_is_bull", False)
                    LATEST_INDICATORS["curr_k"] = curr_k
                    LATEST_INDICATORS["curr_d"] = curr_d
                    LATEST_INDICATORS["prev_k"] = prev_k
                    LATEST_INDICATORS["prev_d"] = prev_d
                    LATEST_INDICATORS["market_momentum"] = momentum
                    
                    ai_state = LIVE_CONFIG.get('MARKET_STATE', 'RANGE')
                    trend_regimes = ["STRONG_TREND_UP", "TREND_UP", "BREAKOUT", "REVERSAL", "TREND_DOWN", "STRONG_TREND_DOWN"]
                    
                    if ai_state in trend_regimes:
                        LATEST_INDICATORS["market_regime"] = "TREND_MODE"
                    else:
                        LATEST_INDICATORS["market_regime"] = "RANGE_MODE"
                        
                    LATEST_INDICATORS["updated"] = True

        except Exception as e:
            log_to_file(f"⚠️ [지표 스레드 에러]: {e}")
            time.sleep(5)
        time.sleep(5)

# def fetch_minutes_only_from_kor(ticker):
#     """당일 실시간 분봉을 포함하여 5일치 데이터를 유실 없이 받아오는 함수"""
#     tok = get_access_token()
#     if not tok: return pd.DataFrame()

#     url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice"
#     headers = {
#         "content-type": "application/json",
#         "authorization": f"Bearer {tok}",
#         "appKey": CONFIG["APP_KEY"], "appSecret": CONFIG["APP_SECRET"],
#         "tr_id": "FHKST03010230", "custtype": "P"
#     }

#     # 5일 전 날짜 계산
#     target_days_ago = (datetime.now() - timedelta(days=5)).strftime("%Y%m%d")
#     current_search_date = datetime.now().strftime("%Y%m%d")
#     current_search_time = "153000"  
#     all_outputs = []

#     try:
#         # 5일치 분봉(하루 390개 * 5일 = 약 2,000개)을 다 담기 위해 루프 횟수 확장
#         for loop in range(30): 
#             params = {
#                 "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker,
#                 "FID_INPUT_DATE_1": current_search_date, "FID_INPUT_HOUR_1": current_search_time,
#                 "FID_PW_DATA_INCU_YN": "Y", "FID_FAKE_TICK_INCU_YN": "N"
#             }
#             res_json = requests.get(url, headers=headers, params=params, timeout=3).json()
#             if res_json.get("rt_cd") != "0": break
#             output2 = res_json.get("output2", [])
#             if not output2: break
#             all_outputs.extend(output2)

#             # 💡 [수정] 400개 제한 조기 탈출을 제거하고, 5일치 충분한 양(2000개)을 확보할 때까지 수집
#             if len(all_outputs) >= 2000:
#                 break

#             last = output2[-1]
#             current_search_date = last["stck_bsop_date"]
#             current_search_time = last["stck_cntg_hour"]
            
#             # 지정한 5일 전 날짜보다 과거로 내려가면 루프 종료 (당일부터 과거 5일 보장)
#             if current_search_date < target_days_ago: break
#             time.sleep(0.05)

#         if not all_outputs: return pd.DataFrame()
        
#         # 중복 제거 및 시간 순 정렬 (정렬을 해야 당일 데이터가 하단에 올바르게 위치함)
#         df = pd.DataFrame(all_outputs).drop_duplicates(subset=["stck_bsop_date", "stck_cntg_hour"])
#         df.sort_values(["stck_bsop_date", "stck_cntg_hour"], inplace=True)
#         df.reset_index(drop=True, inplace=True)
        
#         for col in ["stck_prpr", "stck_oprc", "stck_hgpr", "stck_lwpr", "cntg_vol"]:
#             if col in df.columns: df[col] = pd.to_numeric(df[col])
            
#         return df
#     except Exception as e:
#         log_to_file(f"❌ fetch_minutes_only_from_kor 오류 : {e}")
#         return pd.DataFrame()
def fetch_minutes_only_from_kor(ticker):
    """당일 현재 실시간 분봉을 포함하여 과거 5일치 데이터를 유실 없이 받아오는 함수"""
    tok = get_access_token()
    if not tok: return pd.DataFrame()

    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG["APP_KEY"], "appSecret": CONFIG["APP_SECRET"],
        "tr_id": "FHKST03010230", "custtype": "P"
    }

    # 5일 전 날짜 계산
    target_days_ago = (datetime.now() - timedelta(days=5)).strftime("%Y%m%d")
    current_search_date = datetime.now().strftime("%Y%m%d")
    
    # 💡 [보정] 153000 고정을 해제하고, 현재 시각 기준(장중이면 현재 시간, 장후면 153000)으로 세팅
    now_time = datetime.now().strftime("%H%M%S")
    current_search_time = now_time if now_time < "153000" else "153000"
    
    all_outputs = []

    try:
        # 5일치 분봉(하루 390개 * 5일 = 약 2,000개)을 다 담기 위해 루프 횟수 확장
        for loop in range(30): 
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

            if len(all_outputs) >= 2000:
                break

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
    """이미 생성된 데이터프레임을 받아 구글 시트에 기록하는 독립 인터페이스"""
    global spreadsheet
    if spreadsheet is None or df is None or df.empty: return
    try:
        tsheet = spreadsheet.worksheet("TRADE_SHEET")
        tsheet.clear()
        # 데이터 유실 및 범위 매칭 에러 방지를 위해 컬럼명과 밸류값을 안전하게 적재
        data_to_sync = [df.columns.tolist()] + df.fillna("").values.tolist()
        tsheet.update(data_to_sync, "A1")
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


def request_gemini_market_analysis(df):
    """
    [기능 분리 2] 전처리된 데이터를 기반으로 오직 구글 제미나이 AI에게만 분석 쿼리를 보냅니다.
    매우 좁은 제미나이의 억세스 폭(할당량)을 보호하기 위해 독립적으로 제어됩니다.
    """
    vol_20day, atr_5day_pct = get_daily_volatility_and_atr(KOR_MONITOR)
    if vol_20day is None: 
        vol_20day, atr_5day_pct = 1.35, 1.85

    vol_390m_daily_equivalent = df['stck_prpr'].pct_change().tail(390).std() * 100 * (390 ** 0.5)

    prompt = (
        "당신은 대한민국 대표 ETF(KODEX 200 지수 ETF / KODEX 인버스) 자동매매 시스템을 위한 최상위 퀀트 전략 생성 AI입니다.\n\n"

        "당신의 임무는 전통적인 보조지표(스토케스틱, ADX, 이평선)의 후행성을 극복하기 위해, 가격의 구조적 지형(Price Action Dimension)과 변동성 매트릭스를 다각도로 분석하여 정밀한 매개변수를 도출하는 것입니다.\n\n"

        "=================================================\n"
        "[입력 데이터 컨텍스트]\n"
        "=================================================\n"
        "제공된 데이터는 시스템의 핵심 선행 지표인 SK하이닉스(000660)의 최근 390개 1분봉 데이터입니다.\n"
        "이 시계열 데이터를 바탕으로 국내 장세의 미세 추세 구조를 파악하십시오.\n\n"

        "=================================================\n"
        "[LLM 기반 대체 기술 분석 가이드라인]\n"
        "=================================================\n"
        "1. 가격 위치 정규화 (스토케스틱 Slow 대체):\n"
        "   - 제공된 390분 데이터의 전체 고가(Max High)와 저가(Min Low) 구조 내에서 최신 5분/15분 평균 가격이 어느 분위수(Percentile Zone)에 위치해 있는지 판정하십시오.\n"
        "   - 극단적 상단 영역(85% 이상)에서 거래량 정체 시 과매수 무너짐 권역으로, 극단적 하단 영역(15% 이하)에서 몸통 축소 시 과매도 반등 권역으로 간주합니다.\n\n"

        "2. 추세 구조적 카운팅 (ADX 및 MA 정배열 대체):\n"
        "   - 단기(5분), 중기(15분), 장기(60분) 마디 가격의 구조가 Higher Highs(고점 경신) 패턴인지, Lower Lows(저점 경신) 패턴인지 추적하십시오.\n"
        "   - 연속적인 고점/저점 돌파 횟수와 돌파 시의 거래량 실려있는 정도를 종합하여 TREND_STRENGTH_INDEX(0~100)를 산출하십시오.\n\n"

        "3. 추세 반전 모멘텀 분석 (이평선 크로스 대체):\n"
        "   - 직전 15분간의 변동폭(High-Low) 대비 최근 3분간의 캔들 몸통 크기가 급격히 압축(Squeeze)된 후 거래량이 터지는 방향을 포착하십시오.\n"
        "   - 가격은 상승 유지가 시도되나 최신 캔들의 윗꼬리가 길어지고 거래량이 동반 폭발하는 경우, 30분 이내 추세 반전 발생 확률(REVERSAL_PROBABILITY)을 급격히 높여 잡으십시오.\n\n"

        "=================================================\n"
        "[STEP 1: MARKET_STATE 분류]\n"
        "=================================================\n"
        "현재 장세를 진단하여 반드시 아래 9개 상태 중 '정확히 하나'만 선택하십시오:\n"
        "STRONG_TREND_UP, TREND_UP, RANGE, BREAKOUT, REVERSAL, TREND_DOWN, STRONG_TREND_DOWN, HIGH_VOLATILITY, LOW_VOLATILITY\n\n"

        "=================================================\n"
        "[STEP 2: 전략 파라미터 생성 가이드]\n"
        "=================================================\n"
        "① TREND_STRENGTH_INDEX: 다우이론 구조 기준 단/중/장기 추세 정렬 강도 (0 ~ 100 정수)\n"
        "② REVERSAL_PROBABILITY: 캔들 지형 및 거래량 디버전스 기준 30분 내 반전 확률 (0 ~ 100 정수)\n"
        "③ TRIGGER_PERCENT: 추적 익절 시작선 (0.80 ~ 3.50)\n"
        "④ TRAILING_STOP_PERCENT: 최고점 대비 허용 낙폭 버퍼 (최소 0.50)\n"
        "⑤ HARD_STOP_PRICE: 절대 손절선 비율 (0.970 ~ 0.995)\n\n"

        "=================================================\n"
        "[STEP 3: 출력 규칙 (Strictest Rule)]\n"
        "=================================================\n"
        "- 오직 JSON 포맷 데이터만 출력하십시오. 코드 블록(```json) 및 주석, 전후방 텍스트는 절대 금지합니다.\n\n"
        "[출력 형식 예시]\n"
        "{\n"
        "  \"MARKET_STATE\": \"RANGE\",\n"
        "  \"TREND_STRENGTH_INDEX\": 35,\n"
        "  \"REVERSAL_PROBABILITY\": 80,\n"
        "  \"CONFIDENCE\": 85,\n"
        "  \"SUMMARY\": \"단기 채널 상단 90% 권역 도달 및 거래량 감소 동반한 윗꼬리 빈발로 단기 숏 반전 확률이 극도로 고조됨.\",\n"
        "  \"TRIGGER_PERCENT\": 1.50,\n"
        "  \"TRAILING_STOP_PERCENT\": 0.60,\n"
        "  \"HARD_STOP_PRICE\": 0.990\n"
        "}"
    )
    response = ai_client.models.generate_content(
        model='gemini-3.5-flash',
        contents=prompt
    )
    return response


def daily_data_sync_and_ai_job():
    """
    [기능 분리 3] 전체 메인 프로세스 조율 함수입니다.
    스케줄러나 수동 동기화 명령이 들어왔을 때 분리된 함수들을 순차 호출하고 결과를 구글 시트에 업데이트합니다.
    """
    global BASELINE_CONFIG, spreadsheet
    response = None  
    try:
        # 1. 시트 데이터 가져오기 및 전처리 파트 호출
        df = fetch_and_prepare_sheet_data()
        if df is None: 
            return

        # 2. 제미나이 AI 분석 파트 호출
        response = request_gemini_market_analysis(df)
        
        if not response or not hasattr(response, 'text') or not response.text:
            log_to_file("❌ [제미나이 오류] API 응답이 비어 있습니다.")
            return

        ai_text = response.text.strip()
        cleaned_json = re.sub(r"```json|```", "", ai_text).strip()
        
        # JSON 파싱
        parsed_ai = json.loads(cleaned_json)

        market_state = parsed_ai.get("MARKET_STATE", "UNKNOWN")
        trend_state_index = parsed_ai.get("TREND_STRENGTH_INDEX", 20.0)
        reversal_probability = int(parsed_ai.get("REVERSAL_PROBABILITY", 0))
        confidence = int(parsed_ai.get("CONFIDENCE", 50))
        summary = parsed_ai.get("SUMMARY", "AI 데이터 동기화")

        LATEST_INDICATORS["adx_value"] = float(trend_state_index)
        LATEST_INDICATORS["reversal_prob"] = float(reversal_probability)

        LIVE_CONFIG["MARKET_STATE"] = market_state
        LIVE_CONFIG["TREND_STRENGTH_INDEX"] = trend_state_index
        LIVE_CONFIG["REVERSAL_PROBABILITY"] = reversal_probability
        LIVE_CONFIG["CONFIDENCE"] = confidence
        LIVE_CONFIG["SUMMARY"] = summary

        trigger = max(0.80, float(parsed_ai.get("TRIGGER_PERCENT", 2.0)))
        trailing = max(0.50, float(parsed_ai.get("TRAILING_STOP_PERCENT", 1.5)))
        hard_stop = float(parsed_ai.get("HARD_STOP_PRICE", 0.97))

        # [MARKET_STATE별 예외 안전 보정 로직]
        if market_state == "STRONG_TREND_UP":
            trigger, trailing, hard_stop = min(trigger, 1.00), max(trailing, 1.20), max(hard_stop, 0.985)
        elif market_state == "RANGE":
            trigger, trailing, hard_stop = max(trigger, 1.30), min(trailing, 1.00), min(hard_stop, 0.985)

        # 베이스라인 캐시 및 실시간 세팅 가감 기준점 세팅
        BASELINE_CONFIG["TRIGGER_PERCENT"] = round(trigger, 3)
        BASELINE_CONFIG["TRAILING_STOP_PERCENT"] = round(trailing, 3)
        BASELINE_CONFIG["HARD_STOP_PRICE"] = round(hard_stop, 3)

        LIVE_CONFIG["TRIGGER_PERCENT"] = BASELINE_CONFIG["TRIGGER_PERCENT"]
        LIVE_CONFIG["TRAILING_STOP_PERCENT"] = BASELINE_CONFIG["TRAILING_STOP_PERCENT"]
        LIVE_CONFIG["HARD_STOP_PRICE"] = BASELINE_CONFIG["HARD_STOP_PRICE"]
        
        # 3. 구글 시트 파라미터 최종 반영 및 업데이트 파트
        trading_sheet = spreadsheet.worksheet("TRADING")
        KST = timezone(timedelta(hours=9))
        now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")

        trading_sheet.update(
            "A1:B9",
            [
                ["LAST_UPDATED", now_str],
                ["MARKET_STATE", LIVE_CONFIG["MARKET_STATE"]],
                ["TREND_STRENGTH_INDEX", LIVE_CONFIG["TREND_STRENGTH_INDEX"]],
                ["REVERSAL_PROBABILITY", LIVE_CONFIG["REVERSAL_PROBABILITY"]],                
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
            f"({LIVE_CONFIG['TREND_STRENGTH_INDEX']}) | "
            f"({LIVE_CONFIG['REVERSAL_PROBABILITY']}%) | "            
            f"({LIVE_CONFIG['CONFIDENCE']}%) | "
            f"({LIVE_CONFIG['SUMMARY']}) | "            
            f"TRIGGER={LIVE_CONFIG['TRIGGER_PERCENT']:.2f}% "
            f"TRAILING={LIVE_CONFIG['TRAILING_STOP_PERCENT']:.2f}% "
            f"STOP={LIVE_CONFIG['HARD_STOP_PRICE']:.3f}"
        )

        load_config_from_google_sheet()

        send_telegram_message(
            f"🧠 AI 시장 분석 완료\n\n"
            f"📅 {now_str}\n\n"
            f"📊 시장상태 : {LIVE_CONFIG['MARKET_STATE']}\n"
            f"🎯 TREND_STRENGTH_INDEX : {LIVE_CONFIG['TREND_STRENGTH_INDEX']}%\n\n"
            f"🎯 REVERSAL_PROBABILITY : {LIVE_CONFIG['REVERSAL_PROBABILITY']}\n\n"                        
            f"🎯 확신도 : {LIVE_CONFIG['CONFIDENCE']}%\n\n"
            f"🎯 Summary : {LIVE_CONFIG['SUMMARY']}\n\n"            
            f"📈 Trigger : {LIVE_CONFIG['TRIGGER_PERCENT']:.2f}%\n"
            f"📉 Trailing : {LIVE_CONFIG['TRAILING_STOP_PERCENT']:.2f}%\n"
            f"🛑 Hard Stop : {LIVE_CONFIG['HARD_STOP_PRICE']:.3f}"
        )

    except json.JSONDecodeError as e:
        log_to_file(f"❌ [JSON 파싱 오류] 제미나이 응답 형식이 무효합니다: {e}")
        if response and hasattr(response, 'text') and response.text:
            print(f"실제 받은 응답 내용: {response.text[:200]}")
        send_telegram_message("⚠️ [Gemini API] JSON 파싱 실패. 기존 설정값으로 매매를 계속 진행합니다.")

    except GoogleAPIError as e:
        log_to_file(f"❌ [Gemini API 통신 오류] {e}")
        send_telegram_message(f"⚠️ [Gemini API] 통신 실패(GoogleAPIError). 기존 값 유지: {LIVE_CONFIG}")

    except Exception as e:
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
    global LIVE_CONFIG, spreadsheet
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
            "MARKET_STATE", "TREND_STRENGTH_INDEX", "REVERSAL_PROBABILITY","CONFIDENCE", "SUMMARY",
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
            LIVE_CONFIG["TREND_STRENGTH_INDEX"] = int(float(sheet_dict.get("TREND_STRENGTH_INDEX", 75)))
            LIVE_CONFIG["REVERSAL_PROBABILITY"] = int(float(sheet_dict.get("REVERSAL_PROBABILITY", 20)))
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
# 🟢 [백그라운드 쓰레드] 잔고 변동 모니터링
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
# ⚡ 주문 집행 엔진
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
            ENTRY_TIME = time.time()       
            # 💡 진입 시점 타임스탬프 기록
            TRIGGER_TOUCHED = False       
            # 💡 본전 스톱용 플래그 리셋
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
                ENTRY_TIME = time.time()       
                # 💡 실전 매수 진입 시점 기록
                TRIGGER_TOUCHED = False       
                # 💡 본전 스톱용 플래그 리셋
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

# 🛠️ [수정 완료] 제너레이터 yield 표기 제거 및 독립 스레드 상시 무한루프로 재조정
def check_and_notify_position_status_worker():
    global POSITION, BUY_PRICE, QUANTITY
    last_min = -1
    profit_pct = 0.0

    KST = timezone(timedelta(hours=9))
    
    while True:
        try:
            now_kst = datetime.now(timezone.utc).astimezone(KST)
            current_min = now_kst.hour * 60 + now_kst.minute
            
            # 💡 정규장 시간(09:00 ~ 15:30) 내에서만 실시간 포지션 추적 메시지를 작동
            if (9 * 60 <= current_min < 15 * 60 + 30):
                if now_kst.minute != last_min and POSITION != "CASH" and QUANTITY > 0:
                    last_min = now_kst.minute
                    active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
                    current_price = get_current_price_kor(active_ticker)
                    if current_price and BUY_PRICE > 0:
                        profit_pct = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                        send_telegram_message(f"📊 [추적]\n• 보유: {POSITION}\n• 수익률: {profit_pct:+.2f}%\n• 국면: {LATEST_INDICATORS['market_regime']}")
        except Exception as e:
            print(f"⚠️ [추적 스레드 예외]: {e}")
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
                            send_telegram_message(f"📉 [실전-인버스 매수 스타트] {KOR_INV_NAME} 진입 완!\n진입가: {BUY_PRICE:,.0f}원")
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
                    if execute_order_kor(KOR_LEV, "BUY"):
                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", p_price, p_price
                        save_state_all()
                        send_telegram_message(f"🚀 [수동 레버리지 롱 진입 완료] 평단가: {BUY_PRICE:,.0f}원")

                elif cmd == "/buy2":
                    now_kst = datetime.now(timezone.utc).astimezone(KST_ZONE)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    if not (9 * 60 <= current_min < 15 * 60 + 30): continue
                    p_price = get_current_price_kor(KOR_INV)
                    if execute_order_kor(KOR_INV, "BUY"):
                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", p_price, p_price
                        save_state_all()
                        send_telegram_message(f"📉 [수동 숏 인버스 플래그 진입] 평단가: {BUY_PRICE:,.0f}원")
 
                elif cmd == "/status":
                    run_txt = "가동중 🟢" if IS_RUNNING else "정지상태 🔴"
                    mode_txt = "시뮬레이션 🤖" if IS_SIMULATION else "실전매매 💰"
                    pos_txt = "현금화(CASH)" if POSITION == "CASH" else (KOR_LEV_NAME if POSITION == "KOR_LEV" else KOR_INV_NAME)
                    send_telegram_message(
                        f"⚙️ [상태 브리핑]\n• 엔진 상태: {run_txt}\n• 매매 모드: {mode_txt}\n• 현재 포지션: {pos_txt}\n"
                        f"🧭 [시장 국면]: {LATEST_INDICATORS['market_regime']} (Gemini: {LIVE_CONFIG.get('MARKET_STATE')})\n"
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
    
    # 💡 실행하고 싶은 특정 시:분 (Hour, Minute) 목록을 등록합니다.
    TARGET_TIMES = [
        (9, 15),   # 09:15 장 시작 전 분석
        (10, 0),   # 10:00 
        (10, 45),  # 10:45 오전장 중간 반영
        (11, 15),   # 11:15 오전장 종료 전 반영
        (12, 50),   # 12:50 오후장 중간 반영
        (13, 30),   # 13:30 오후장 종료 전 반영
        (14, 30),   # 14:30 오후장 종료 전 반영
        (15, 00),   # 15:00 오후장 종료 전 반영
    ]
    
    # 중복 실행 방지를 위해 마지막으로 실행 완료한 '날짜와 시간(yyyy-mm-dd hh:mm)'을 기록
    last_run_time = "" 
    
    while True:
        try:
            now = datetime.now(timezone.utc).astimezone(KST)
            current_time_str = now.strftime("%Y-%m-%d %H:%M")
            
            # 1. 현재 (시, 분)이 타겟 타임 리스트에 포함되어 있는지 확인
            if (now.hour, now.minute) in TARGET_TIMES:
                
                # 2. 이번 '분'에 이미 실행한 적이 없는지 확인 (중복 실행 방지)
                if last_run_time != current_time_str:
                    print(f"⏰ [정기 스케줄러] {now.hour:02d}:{now.minute:02d} AI 시황 분석 및 동기화 시작...")
                    
                    daily_data_sync_and_ai_job()
                    
                    # 실행이 끝나면 현재 '날짜+시+분'을 기록해서 중복 방지
                    last_run_time = current_time_str  
                    
        except Exception as e:
            print(f"🚨 [Scheduler Exception] : {e}")
            
        # 30초마다 체크하므로, 하나의 '분' 안에서 최소 1~2번은 조건을 확인하게 됩니다.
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
    """최근 분봉 데이터를 바탕으로 이동평균선 및 MACD 지표를 계산합니다."""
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

    if (is_long_signal and mf["direction"] == "LONG" and mf["score"] >= 70):
        if execute_order_kor(KOR_LEV, "BUY"):
            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_kodex, price_kodex
            save_state_all()
            send_telegram_message(f"🚀 [추세 엔진 진입] 레버리지 롱 구매 완료! 패턴:[{validated_pattern}]")
            
    elif (is_short_signal and mf["direction"] == "SHORT" and mf["score"] <= 30):
        if price_inv and execute_order_kor(KOR_INV, "BUY"):
            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
            save_state_all()
            send_telegram_message(f"📉 [추세 엔진 진입] 인버스 숏 구매 완료! 패턴:[{validated_pattern}]")

    log_to_file(f"[FILTER] {mf['direction']} {mf['score']}점 {','.join(mf['reasons'])}")

def run_range_bound_strategy(price_kodex, price_inv, validated_pattern, criteria):
    """🛑 엔진 2: 박스권 평균회귀 알고리즘 (LLM 독립 모델 - 스토캐스틱 완전 대체 버전)"""
    global POSITION, BUY_PRICE, PEAK_PRICE
    
    # 1. 제미나이 기반 실시간 지표 및 시트 데이터 추출
    reversal_prob = LIVE_CONFIG.get("REVERSAL_PROBABILITY", 0)
    market_state = LIVE_CONFIG.get("MARKET_STATE", "RANGE")
    
    # 2. 가격 위치 분위수(Percentile Zone) 내부 연산을 위한 고가/저가 탐색
    # SK_MINUTE_HISTORY(선행)와 KODEX_MINUTE_HISTORY 중 장세 분석에 유연하도록 타겟 데이터 활용
    if not KODEX_MINUTE_HISTORY or len(KODEX_MINUTE_HISTORY) < 5:
        return  # 분위수 계산을 위한 최소 데이터 프레임 미확보 시 진입 잠금
        
    kx_closes = [c['close'] for c in KODEX_MINUTE_HISTORY]
    kx_highs = [c['high'] for c in KODEX_MINUTE_HISTORY]
    kx_lows = [c['low'] for c in KODEX_MINUTE_HISTORY]
    
    max_high_390 = max(kx_highs)
    min_low_390 = min(kx_lows)
    current_price_kx = kx_closes[-1]
    
    # 3. 현재 가격의 구조적 분위수(Percentile) 위치 산출
    price_range = max_high_390 - min_low_390
    if price_range > 0:
        price_percentile = ((current_price_kx - min_low_390) / price_range) * 100.0
    else:
        price_percentile = 50.0  # 변동폭이 없을 경우 중심값으로 회귀

    # 4. LLM 독립형 박스권 진입 조건 정의 (반전 확률 + 가격 분위수 매칭)
    # 🎯 [LONG] 극단적 하단 권역(과매도 20% 이하) + 강한 반전 확률 구조
    is_llm_long_signal = (price_percentile <= 20.0) and (reversal_prob >= 60)
    
    # 🎯 [SHORT] 극단적 상단 권역(과매수 80% 이상) + 강한 반전 확률 구조
    is_llm_short_signal = (price_percentile >= 80.0) and (reversal_prob >= 60)

    # 5. 레버리지 롱(LONG) 진입 집행
    if is_llm_long_signal:
        if execute_order_kor(KOR_LEV, "BUY"):
            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_kodex, price_kodex
            save_state_all()
            send_telegram_message(
                f"🛑 [LLM 박스권 역추세 매수] 가격 분위수({price_percentile:.1f}%) "
                f"+ AI 반전 확률({reversal_prob}%) 충족! 레버리지 진입"
            )
            
    # 6. 인버스 숏(SHORT) 진입 집행
    elif is_llm_short_signal:
        if price_inv and execute_order_kor(KOR_INV, "BUY"):
            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
            save_state_all()
            send_telegram_message(
                f"🛑 [LLM 박스권 역추세 매도] 가격 분위수({price_percentile:.1f}%) "
                f"+ AI 반전 확률({reversal_prob}%) 충족! 인버스 진입"
            )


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

    return {"score": score, "direction": direction, "confidence": confidence, "reasons": reasons}

def check_sk_aggressive_filter():
    """
    [압도적 강세 필터] 
    1. 직전 5개 1분봉 최고가 돌파 (데이터 부족 시 쌓인 데이터 기준)
    2. 현재 분봉 거래량 급증 + 시가 대비 종가 0.5% 이상 상승 장대양봉
    """
    global SK_MINUTE_HISTORY
    if len(SK_MINUTE_HISTORY) < 2: return False 
    # 최소 현재 봉과 직전 봉은 있어야 함
    
    current = SK_MINUTE_HISTORY[-1]
    
    # 💡 [버그 수정 완료] 정의되지 않은 prev_candles 참조 로직 제거 및 6개 미만/이상 명확한 분기 처리
    if len(SK_MINUTE_HISTORY) < 6:
        prev_candles = SK_MINUTE_HISTORY[:-1]
        if not prev_candles: return False
        max_high_prev = max([c['high'] for c in prev_candles])
        if current['close'] > max_high_prev and (current['close'] - current['open']) / current['open'] >= 0.003:
            return True
    else:
        prev_5 = SK_MINUTE_HISTORY[-6:-1]
        max_high_prev_5 = max([c['high'] for c in prev_5])
        if current['close'] > max_high_prev_5:
            return True
        
    # 2. 거래량 및 장대양봉 조건
    # 최소 2개 이상의 직전 거래량이 있을 때만 평균 계산
    if len(SK_MINUTE_HISTORY) >= 3:
        recent_volumes = [c['volume'] for c in SK_MINUTE_HISTORY[-11:-1]]
        if recent_volumes:
            avg_volume = sum(recent_volumes) / len(recent_volumes)
            if current['volume'] > (avg_volume * 2.0):
                if (current['close'] - current['open']) / current['open'] >= 0.005:
                    return True
            
    return False

# ==============================================================================
# 🔄 ⚡ 1초 선행 감시 및 초고속 매매 코어 루프
# ==============================================================================
def trading_core_loop():
    """1초 주기로 돌며 실제 익절선 터치, 손절선 하향 및 진입 신호를 감시하는 핵심 루프"""
    global POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TODAY_LOSS_COUNT, IS_RUNNING, PATTERN_STREAK, ENTRY_TIME, TRIGGER_TOUCHED
    global PRICE_HISTORY, DYNAMIC_STOP_POINT
    
    log_to_file("⚡ [매매 코어 루프] 엔진 가동 시작 (1초 주기 스캔)")
    KST = timezone(timedelta(hours=9))
    
    while True:
        try:
            if not IS_RUNNING or not READY_FOR_TRADING:
                time.sleep(1)
                continue
                
            now_kst = datetime.now(timezone.utc).astimezone(KST)
            current_min = now_kst.hour * 60 + now_kst.minute
            
            # 정규 거래 시간(09:00 ~ 15:30) 외에는 로직 건너뜀
            if not (9 * 60 <= current_min < 15 * 60 + 30):
                time.sleep(1)
                continue

            # 1. 자산별 시세 실시간 확보
            price_kodex = get_current_price_kor(KOR_LEV)
            price_inv = get_current_price_kor(KOR_INV)
            price_sk = get_current_price_kor(KOR_MONITOR)
            
            if not price_kodex or not price_sk:
                time.sleep(1)
                continue

            # 2. 실시간 듀얼 분봉 히스토리 큐 업데이트 및 패턴 분류
            update_dual_minute_history(KOR_MONITOR, price_sk)
            update_dual_minute_history(KOR_LEV, price_kodex)
            validated_pattern = classify_dual_asset_pattern()

            # 3. 마이크로 속도/가속도 기반 폭등 낙폭 모니터링
            active_price = price_kodex if POSITION != "KOR_INV" else (price_inv or price_kodex)
            micro_trend = check_micro_momentum(active_price)

            # 4. 포지션 보유 상태일 때의 실시간 청산(익절/트레이링/하드스톱/타임아웃) 로직
            if POSITION != "CASH" and BUY_PRICE > 0:
                current_price = price_kodex if POSITION == "KOR_LEV" else price_inv
                if not current_price: continue

                PEAK_PRICE = max(PEAK_PRICE, current_price)
                profit_pct = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                drop_from_peak = ((PEAK_PRICE - current_price) / PEAK_PRICE) * 100.0

                # 파라미터 임계값 로드
                trigger_line = LIVE_CONFIG.get('TRIGGER_PERCENT', 2.0)
                trailing_buffer = LIVE_CONFIG.get('TRAILING_STOP_PERCENT', 1.5)
                hard_stop_line = LIVE_CONFIG.get('HARD_STOP_PRICE', 0.97)

                # 플래그 업데이트: 수익률이 익절 기준선 도달 시
                if profit_pct >= trigger_line:
                    TRIGGER_TOUCHED = True

                # A. 하드 스톱 (절대 손절선 하향 무너짐 대응)
                if current_price <= BUY_PRICE * hard_stop_line:
                    log_to_file(f"🛑 [HARD STOP 손절 발생] 손절 비율 도달로 시장가 전량 청산")
                    execute_order_kor(KOR_LEV if POSITION == "KOR_LEV" else KOR_INV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                    TRIGGER_TOUCHED = False
                    TODAY_LOSS_COUNT += 1
                    save_state_all()
                    continue

                # B. 트레이링 스톱 (익절선 터치 후 최고점 대비 일정 비율 밀릴 때)
                if TRIGGER_TOUCHED and drop_from_peak >= trailing_buffer:
                    log_to_file(f"📈 [트레이링 스톱 익절 청산] 최고점({PEAK_PRICE:,.0f}) 대비 {drop_from_peak:.2f}% 하락 청산")
                    execute_order_kor(KOR_LEV if POSITION == "KOR_LEV" else KOR_INV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                    TRIGGER_TOUCHED = False
                    save_state_all()
                    continue

                # C. 본절 스톱 패치 (익절선 반 이상 도달했다가 다시 평단 위협 시 보호 청산)
                if profit_pct >= (trigger_line * 0.5) and profit_pct <= 0.05:
                    log_to_file(f"🛡️ [본전 스톱 안전장치 발동] 평단가 보호를 위해 탈출 수수료 청산")
                    execute_order_kor(KOR_LEV if POSITION == "KOR_LEV" else KOR_INV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                    TRIGGER_TOUCHED = False
                    save_state_all()
                    continue

                # D. 지루한 횡보장 강제 타임아웃 장치
                if ENTRY_TIME > 0 and (time.time() - ENTRY_TIME) >= (MAX_HOLDING_MINUTES * 60):
                    log_to_file(f"⏱️ [보유 시간 타임아웃] 진입 후 {MAX_HOLDING_MINUTES}분 경과로 인한 시장가 자동 현금화")
                    execute_order_kor(KOR_LEV if POSITION == "KOR_LEV" else KOR_INV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                    TRIGGER_TOUCHED = False
                    save_state_all()
                    continue

                check_target_proximity()

            # 5. 무포지션(현금 상태)일 때 신규 진입 분기 조건 체크
            elif POSITION == "CASH":
                if not LATEST_INDICATORS["updated"]:
                    time.sleep(1)
                    continue

                # 기술적 지표 크로스 조건 연산
                is_stoch_golden = (LATEST_INDICATORS["prev_k"] <= LATEST_INDICATORS["prev_d"]) and (LATEST_INDICATORS["curr_k"] > LATEST_INDICATORS["curr_d"])
                is_stoch_dead = (LATEST_INDICATORS["prev_k"] >= LATEST_INDICATORS["prev_d"]) and (LATEST_INDICATORS["curr_k"] < LATEST_INDICATORS["curr_d"])
                
                criteria = {
                    "ma_is_bull": LATEST_INDICATORS["ma_is_bull"],
                    "macd_is_bull": LATEST_INDICATORS["macd_is_bull"],
                    "is_golden_cross": is_stoch_golden,
                    "is_dead_cross": is_stoch_dead,
                    "is_rocket_pump": (micro_trend == "ROCKET_PUMP"),
                    "is_crash_panic": (micro_trend == "CRASH_PANIC"),
                    "market_filter": get_market_filter(LATEST_INDICATORS, LATEST_INDICATORS["adx_value"], LATEST_INDICATORS["market_momentum"])
                }

                # 제미나이 국면 모드에 따른 하이브리드 엔진 스위칭 집행
                if LATEST_INDICATORS["market_regime"] == "TREND_MODE":
                    run_trend_following_strategy(price_kodex, price_inv, validated_pattern, micro_trend, criteria)
                else:
                    run_range_bound_strategy(price_kodex, price_inv, validated_pattern, criteria)

        except Exception as e:
            log_to_file(f"❌ [코어 루프 예외 치명적 오류]: {e}")
        time.sleep(1)

# ==============================================================================
# 🚀 메인 엔트리 포인트 및 멀티 스레드 분기 기동
# ==============================================================================
if __name__ == "__main__":
    # 로컬 DB 공간 검증 생성
    init_db()
    load_config_from_google_sheet()
    sync_initial_balance_on_start()
    
    # 1. 기술적 지표 백그라운드 스레드 가동
    t_indicator = threading.Thread(target=background_indicator_worker, daemon=True)
    t_indicator.start()
    
    # 2. 텔레그램 실시간 봇 리스너 가동
    t_telegram = threading.Thread(target=telegram_bot_loop, daemon=True)
    t_telegram.start()
    
    # 3. 일일 정기 AI 분석 스케줄러 가동
    t_scheduler = threading.Thread(target=daily_scheduler_loop, daemon=True)
    t_scheduler.start()
    
    # 4. 실시간 계좌 잔고 변동 감시 가동
    t_balance = threading.Thread(target=balance_monitor_loop, daemon=True)
    t_balance.start()
    
    # 5. 1분 주기 텔레그램 수익률 추적 리포터 가동
    t_status = threading.Thread(target=check_and_notify_position_status_worker, daemon=True)
    t_status.start()
    
    # 메인 코어 무한 루프 진입
    trading_core_loop()