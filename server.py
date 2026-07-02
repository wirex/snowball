# -*- coding: utf-8 -*-
# server.py
# v3.0 (프로그램 중단 후 , 이어서 매매 하는 API 추가,개선)
import os
import sys
import time
import json
import requests
import threading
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

print("Starting WaveEngine Dynamic Hybrid Server...")

# 시스템 상수 경로 정의
CONFIG_PATH = '/root/trading/config.json'
STATE_PATH = '/root/trading/trading_state.json'
LOG_FILE = "/root/trading/server.log"
SERVICE_ACCOUNT = "/root/trading/service_account.json"

# 알림 도배 방지용 플래그
ALREADY_NOTIFIED_TARGET = False

# 국내 주식 타겟 ticker 정의
KOR_LEV = "069500"       # KODEX 200 레버리지
KOR_LEV_NAME = "(KODEX 200)"
KOR_INV = "114800"       # KODEX 인버스
KOR_INV_NAME = "(KODEX 인버스)"

# 미국 주식 타겟 ticker 정의
# USA_LONG = "SOXX"
# USA_LONG_NAME = "(iShares Semiconductor ETF)"
# USA_SHORT = "SOXS"
# USA_SHORT_NAME = "(Direxion Daily Semiconductor Inverse -3X)"

# 수동 및 자동 매매 글로벌 관리 플래그
# ENABLE_USA_TRADING = False
TODAY_LOSS_COUNT = 0
KOR_PRICE_HISTORY = []

# 전역 가중치 변수 초기값 가이드라인 (시트 연동용)
LIVE_CONFIG = {
    'TRIGGER_PERCENT': 2.0,
    'TRAILING_STOP_PERCENT': 1.5,
    'HARD_STOP_PRICE': 0.97,
    
    # 'BUY_SCALE': 1.0,
    # 'MAX_BUY_COUNT': 3,
    # 'LOOP_WAIT_PERIOD': 5
}

TODAY_BUY_COUNT = 0
TODAY_SELL_COUNT = 0

LAST_TRADE_DATE = datetime.now().strftime("%Y%m%d")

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
            res = requests.post(url, json=body, timeout=10)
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
#
#
#
def sync_initial_balance_on_start():
    """프로그램 시작 시 한투 계좌를 실시간 원격 조회하여 실제 잔고(2주 등)를 완벽히 동기화합니다."""
    global POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE
    log_to_file("🔄 [시스템 시작] 한국투자증권 실제 계좌 잔고 동기화 시도...")
    
    try:
        # 🟢 내부에 실제 존재하는 get_actual_hold_qty 함수를 사용해 수량 조회
        inv_qty = get_actual_hold_qty(KOR_INV)  # 인버스(114800) 수량 조회
        lev_qty = get_actual_hold_qty(KOR_LEV)  # 200 (069500) 수량 조회

        log_to_file(f"inv_qty: {inv_qty},lev_qty:{lev_qty}")
        
        if inv_qty > 0:
            current_inv_price = get_current_price_kor(KOR_INV)
            POSITION = "KOR_INV"
            QUANTITY = int(inv_qty)
            # 평단가는 원격 조회 기능이 없으므로 현재가를 기준삼아 안전하게 이어받습니다.
            BUY_PRICE = current_inv_price if current_inv_price else 0
            PEAK_PRICE = BUY_PRICE
            log_to_file(f"✅ [동기화 성공] 실제 인버스 잔고 감지: {QUANTITY}주 보유 중 (임시 기준가: {BUY_PRICE:,.0f}원)")
            
        elif lev_qty > 0:
            current_lev_price = get_current_price_kor(KOR_LEV)
            POSITION = "KOR_LEV"
            QUANTITY = int(lev_qty)
            BUY_PRICE = current_lev_price if current_lev_price else 0
            PEAK_PRICE = BUY_PRICE
            log_to_file(f"✅ [동기화 성공] 실제 레버리지 잔고 감지: {QUANTITY}주 보유 중 (임시 기준가: {BUY_PRICE:,.0f}원)")
            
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
    params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "001"} # KOSPI 종합지수 추적
    try:
        res = requests.get(url, headers=headers, params=params, timeout=10).json()
        sign = res.get('output', {}).get('prdy_vrss_sign', '3')
        if sign in ['1', '2']: # 전일 대비 상승 혹은 상한
            return "BULL"
        elif sign in ['4', '5']: # 전일 대비 하락 혹은 하한
            return "BEAR"
    except Exception as e:
        log_to_file(f"⚠️ [모멘텀 분석 에러]: {e}")
    return "NEUTRAL"

def check_micro_momentum(current_price):
    """실시간으로 급격한 폭등이나 투매 현상이 발생하는지 틱 단위 기울기를 계산합니다."""
    global KOR_PRICE_HISTORY
    KOR_PRICE_HISTORY.append(current_price)
    if len(KOR_PRICE_HISTORY) > 5: 
        KOR_PRICE_HISTORY.pop(0)
    if len(KOR_PRICE_HISTORY) < 3: 
        return "NORMAL"
        
    immediate_change = (current_price - KOR_PRICE_HISTORY[-2]) / KOR_PRICE_HISTORY[-2] * 100
    short_term_change = (current_price - KOR_PRICE_HISTORY[0]) / KOR_PRICE_HISTORY[0] * 100
    
    if immediate_change <= -0.20 or short_term_change <= -0.35: 
        return "CRASH_PANIC"
    elif immediate_change >= 0.20 or short_term_change >= 0.35: 
        return "ROCKET_PUMP"
    return "NORMAL"

# ==============================================================================
# 📊 분봉 데이터 가져오기 및 구글시트 연동
# ==============================================================================
def fetch_and_sync_minutes_to_sheet(ticker):

    global spreadsheet

    if spreadsheet is None:
        log_to_file("❌ [분봉 동기화 실패] Google Sheet 미초기화")
        return pd.DataFrame()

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

    target_days_ago = (datetime.now() - timedelta(days=5)).strftime("%Y%m%d")
    current_search_date = datetime.now().strftime("%Y%m%d")
    current_search_time = "153000"

    all_outputs = []

    try:

        for loop in range(500):

            params = {
                "FID_COND_MRKT_DIV_CODE": "J",
                "FID_INPUT_ISCD": ticker,
                "FID_INPUT_DATE_1": current_search_date,
                "FID_INPUT_HOUR_1": current_search_time,
                "FID_PW_DATA_INCU_YN": "Y",
                "FID_FAKE_TICK_INCU_YN": "N"
            }
            response = requests.get(url, headers=headers, params=params, timeout=10)
            if response.status_code != 200:
                log_to_file(f"HTTP 오류 : {response.status_code}")
                break

            res_json = response.json()

            if res_json["rt_cd"] != "0":
                log_to_file(f"{res_json['msg_cd']} : {res_json['msg1']}")
                break

            output2 = res_json.get("output2", [])

            if len(output2) == 0:
                break

            all_outputs.extend(output2)

            last = output2[-1]

            current_search_date = last["stck_bsop_date"]
            current_search_time = last["stck_cntg_hour"]

            if current_search_date < target_days_ago:
                break

            time.sleep(0.08)

        if len(all_outputs) == 0:

            log_to_file("분봉 데이터 없음")
            return pd.DataFrame()

        df = pd.DataFrame(all_outputs)
        df.drop_duplicates(subset=["stck_bsop_date", "stck_cntg_hour"], inplace=True)
        df.sort_values(["stck_bsop_date", "stck_cntg_hour"], inplace=True)
        df.reset_index(drop=True, inplace=True)

        numeric_cols = ["stck_prpr", "stck_oprc", "stck_hgpr", "stck_lwpr", "cntg_vol", "acml_tr_pbmn"]
        for col in numeric_cols:

            if col in df.columns:
                df[col] = pd.to_numeric(df[col])

        tsheet = spreadsheet.worksheet("TRADE_SHEET")

        tsheet.clear()

        tsheet.update(
            range_name="A1:H3000",
            values=[df.columns.tolist()] + df.values.tolist()
        )
        log_to_file(f"🟢 {ticker} 분봉 {len(df)}건 저장 완료")
        return df

    except Exception as e:
        log_to_file(f"❌ fetch_and_sync_minutes_to_sheet 오류 : {e}")
        return pd.DataFrame()

# def calculate_rsi(ticker, period=14):
#     """
#     한투 API 혹은 구글 시트 데이터를 기반으로 최근 분봉의 RSI를 계산합니다.
#     """
#     try:
#         # 최근 분봉 데이터 가져오기
#         df = fetch_and_sync_minutes_to_sheet(ticker)
#         if df is None or df.empty or len(df) < period + 1:
#             # 시트 백업 데이터에서 가져오기 시도
#             global spreadsheet
#             if spreadsheet:
#                 sheet_data = spreadsheet.worksheet("TRADE_SHEET").get_all_values()
#                 if len(sheet_data) > period + 1:
#                     df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
#                 else:
#                     return None
#             else:
#                 return None

#         # 종가 숫자형 변환 및 RSI 연산
#         df['stck_prpr'] = pd.to_numeric(df['stck_prpr'])
#         delta = df['stck_prpr'].diff()
        
#         gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
#         loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        
#         rs = gain / (loss + 1e-9) # ZeroDivision 방지
#         rsi = 100 - (100 / (1 + rs))
        
#         current_rsi = float(rsi.iloc[-1])
#         return current_rsi
#     except Exception as e:
#         log_to_file(f"⚠️ [RSI 계산 에러]: {e}")
#         return None
    
# 💡 [STREAMING_CHUNK: 계산 보조 엔진 정의] 최근 20일 일봉 변동성 및 최근 5일 ATR 정밀 연산 모듈
def get_daily_volatility_and_atr(ticker):
    """실시간으로 한투 일일 차트 시세를 조회하여 20일 변동성과 5일 ATR 비율을 정량적으로 산출합니다."""
    tok = get_access_token()
    if not tok: 
        return None, None
    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG["APP_KEY"],
        "appSecret": CONFIG["APP_SECRET"],
        "tr_id": "FHKST03010100",
        "custtype": "P"
    }
    # 주말 및 휴장일을 감안해 45일 전 데이터부터 넉넉히 조회하여 20 영업일을 확보합니다.
    start_date = (datetime.now() - timedelta(days=45)).strftime("%Y%m%d")
    end_date = datetime.now().strftime("%Y%m%d")
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": ticker,
        "FID_INPUT_DATE_1": start_date,
        "FID_INPUT_DATE_2": end_date,
        "FID_PERIOD_DIV_CODE": "D",
        "FID_ORG_ADJ_PRC": "1"
    }
    try:
        res = requests.get(url, headers=headers, params=params, timeout=5).json()
        
        if res.get("rt_cd") != "0":
            log_to_file(f"❌ 일봉 조회 실패 : {res}")
            log_to_file(f"params = {params}")
            return None, None
        
        if res.get("rt_cd") == "0":
            output2 = res.get("output2", [])
            if len(output2) == 0:
                log_to_file("❌ output2 가 비었습니다.")
                return None, None
            
            df_daily = pd.DataFrame(output2)
            numeric_cols = ["stck_clpr", "stck_oprc", "stck_hgpr", "stck_lwpr"]
            for col in numeric_cols:
                df_daily[col] = pd.to_numeric(df_daily[col])
            
            # 과거순 정렬
            df_daily = df_daily.iloc[::-1].reset_index(drop=True)
            
            # 1. 최근 20일 일일 종가 로그수익률의 표준편차(일일 변동성, %)
            df_daily['return'] = df_daily['stck_clpr'].pct_change()
            if len(df_daily) < 20:
                log_to_file(
                    f"❌ 일봉 부족 : {len(df_daily)}일"
                )
                return None, None

            vol_20day = df_daily['return'].tail(20).std() * 100
            
            # 2. 최근 5일 ATR (Average True Range) 비율(%) 계산
            df_daily['prev_clpr'] = df_daily['stck_clpr'].shift(1)
            df_daily['tr1'] = df_daily['stck_hgpr'] - df_daily['stck_lwpr']
            df_daily['tr2'] = (df_daily['stck_hgpr'] - df_daily['prev_clpr']).abs()
            df_daily['tr3'] = (df_daily['stck_lwpr'] - df_daily['prev_clpr']).abs()
            df_daily['TR'] = df_daily[['tr1', 'tr2', 'tr3']].max(axis=1)
            atr_5day = df_daily['TR'].tail(5).mean()
            current_price = df_daily['stck_clpr'].iloc[-1]
            atr_5day_pct = (atr_5day / current_price) * 100
            
            if (
                math.isnan(vol_20day)
                or math.isnan(atr_5day_pct)
            ):
                log_to_file("❌ 계산 결과가 NaN")
                return None, None

            return vol_20day, atr_5day_pct
    except Exception as e:
        log_to_file(f"⚠️ [일봉 지표 계산 실패]: {e}")
    return None, None

# ==============================================================================
# 🧠 AI 최적화 및 구글 시트 1행 날짜 삽입 기동 장치
# ==============================================================================
def daily_data_sync_and_ai_job():
    global LIVE_CONFIG
    global spreadsheet

    log_to_file("🔄 [하이브리드 엔진 업데이트] 시장 분석 및 제미나이 AI 최적화 동기화 실행...")
    try:
        current_target = KOR_INV if POSITION == "KOR_INV" else KOR_LEV
        df = fetch_and_sync_minutes_to_sheet(current_target)
        if df is None or df.empty:
            sheet_data = spreadsheet.worksheet("TRADE_SHEET").get_all_values()
            if len(sheet_data) > 1:
                df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
            else:
                log_to_file("❌ [AI 분석 취소] 시트에 유효한 분봉 데이터가 존재하지 않습니다.")
                return

        # 💡 [정량 지표 계산 영역] 실시간 오프라인 수식 기반 계산 처리
        vol_20day, atr_5day_pct = get_daily_volatility_and_atr(current_target)
        if vol_20day is None or atr_5day_pct is None:
            # 조회 실패 시 시뮬레이션 기반의 안전 디폴트 마진 대입
            vol_20day = 1.35
            atr_5day_pct = 1.85
            log_to_file("⚠️ 일일 지표 산출 실패로 안전 보수값(20일 변동성: 1.35%, 5일 ATR: 1.85%)을 우회 대입합니다.")
        else:
            log_to_file(f"📊 [지표 연산] 최근 20일 일봉 변동성: {vol_20day:.2f}% | 최근 5일 ATR 비율: {atr_5day_pct:.2f}%")

        # 💡 최근 390분(KOSPI 1영업일 정규장 시간)의 분봉 실시간 변동성 환산 계산
        df['stck_prpr'] = pd.to_numeric(df['stck_prpr'])
        df['return_1m'] = df['stck_prpr'].pct_change()
        vol_390m_1m = df['return_1m'].tail(390).std() * 100
        vol_390m_daily_equivalent = vol_390m_1m * (390 ** 0.5) # 1분 변동성을 일일 변동성 등가물로 복원 (루트 390 배율)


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
        "- 의미: 매수 이후 수익이 발생했을 때 "
        "추적 익절(Trailing Stop)을 활성화하기 위한 기준 수익률\n"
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

        # "④ BUY_SCALE (1회 매수 비중)\n"
        # "- 의미: 전체 자금 대비 1회 매수 비율\n"
        # "- 범위: 0.5 ~ 2.0\n"
        # "- 추세 강하면 증가\n"
        # "- 불확실하면 감소\n\n"

        # "⑤ MAX_BUY_COUNT (추가 매수 최대 횟수)\n"
        # "- 의미: 물타기/분할매수 최대 허용 횟수\n"
        # "- 범위: 1 ~ 3\n"
        # "- REVERSAL에서는 최소화\n"
        # "- TREND에서는 허용 증가\n\n"

        # "⑥ LOOP_WAIT_PERIOD (루프 주기)\n"
        # "- 의미: 전략 판단과 무관한 시스템 실행 주기\n"
        # "- 시장 분석 요소가 아님\n"
        # "- 범위: 3 ~ 10\n"
        # "- 안정성 목적 값\n\n"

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
        '  "HARD_STOP_PRICE": 0.986,\n'
        # '  "BUY_SCALE": 1.0,\n'
        # '  "MAX_BUY_COUNT": 3,\n'
        # '  "LOOP_WAIT_PERIOD": 5\n'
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
            log_to_file("❌ [제미나이 오류] API 응답이 비어 있거나 안전 필터에 의해 차단되었습니다.")
            send_telegram_message("⚠️ [Gemini API] 빈 응답 수신. 기존 설정값으로 매매를 계속 진행합니다.")
            return

        ai_text = response.text.strip()
        if not ai_text:
            log_to_file("❌ [제미나이 오류] 응답 텍스트가 공백입니다.")
            send_telegram_message("⚠️ [Gemini API] 공백 응답 수신. 기존 설정값으로 매매를 계속 진행합니다.")
            return

        # 마크다운 태그 및 불필요한 공백 제거
        cleaned_json = re.sub(r"```json|```", "", ai_text).strip()
        
        # JSON 파싱 (실패 시 아래 json.JSONDecodeError 블록으로 이동)
        parsed_ai = json.loads(cleaned_json)

        # 라이브 최적화 가중치 교체
        # LIVE_CONFIG["TRIGGER_PERCENT"] = float(parsed_ai.get("TRIGGER_PERCENT", 2.0))
        # LIVE_CONFIG["TRAILING_STOP_PERCENT"] = float(parsed_ai.get("TRAILING_STOP_PERCENT", 1.5))
        # AI가 아무리 낮은 값을 줘도 익절선(TRIGGER)은 최소 0.8% 이상, 트레일링 스톱은 최소 0.5% 이상으로 강제 제한
        # LIVE_CONFIG["TRIGGER_PERCENT"] = max(0.8, float(parsed_ai.get("TRIGGER_PERCENT", 2.0)))
        # LIVE_CONFIG["TRAILING_STOP_PERCENT"] = max(0.5, float(parsed_ai.get("TRAILING_STOP_PERCENT", 1.5)))
        # LIVE_CONFIG["HARD_STOP_PRICE"] = float(parsed_ai.get("HARD_STOP_PRICE", 0.97))

        market_state = parsed_ai.get("MARKET_STATE", "UNKNOWN")
        confidence = int(parsed_ai.get("CONFIDENCE", 50))
        summary = parsed_ai.get(
            "SUMMARY",
            "AI가 판단 근거를 제공하지 않았습니다."
        )
        # =========================================================
        # AI 응답 읽기
        # =========================================================
        LIVE_CONFIG["MARKET_STATE"] = market_state
        LIVE_CONFIG["CONFIDENCE"] = confidence
        LIVE_CONFIG["SUMMARY"] = summary

        # LIVE_CONFIG["BUY_SCALE"] = 1.0
        # LIVE_CONFIG["MAX_BUY_COUNT"] = 3
        # LIVE_CONFIG["LOOP_WAIT_PERIOD"] = 5

        trigger = max(0.80, float(parsed_ai.get("TRIGGER_PERCENT", 2.0)))
        trailing = max(0.50, float(parsed_ai.get("TRAILING_STOP_PERCENT", 1.5)))
        hard_stop = float(parsed_ai.get("HARD_STOP_PRICE", 0.97))
        # =========================================================
        # MARKET_STATE별 AI 응답 검증 및 보정
        # (AI의 판단을 존중하되 비정상적인 값만 제한)
        # =========================================================

        if market_state == "STRONG_TREND_UP":
            trigger = min(trigger, 1.00)
            trailing = max(trailing, 1.20)
            hard_stop = max(hard_stop, 0.985)
            # LIVE_CONFIG["BUY_SCALE"] = 1.00
            # LIVE_CONFIG["MAX_BUY_COUNT"] = 5
            # LIVE_CONFIG["LOOP_WAIT_PERIOD"] = 2

        elif market_state == "TREND_UP":
            trigger = min(trigger, 1.15)
            trailing = max(trailing, 1.00)
            hard_stop = max(hard_stop, 0.983)
            # LIVE_CONFIG["BUY_SCALE"] = 0.90

        elif market_state == "BREAKOUT":
            trigger = min(trigger, 1.00)
            trailing = max(trailing, 1.20)
            hard_stop = max(hard_stop, 0.983)
            # LIVE_CONFIG["BUY_SCALE"] = 1.00

        elif market_state == "RANGE":
            trigger = max(trigger, 1.30)
            trailing = min(trailing, 1.00)
            hard_stop = min(hard_stop, 0.985)
            # LIVE_CONFIG["BUY_SCALE"] = 0.70
            # LIVE_CONFIG["MAX_BUY_COUNT"] = 2
            # LIVE_CONFIG["LOOP_WAIT_PERIOD"] = 5

        elif market_state == "REVERSAL":
            trigger = max(trigger, 1.50)
            trailing = min(trailing, 0.90)
            hard_stop = min(hard_stop, 0.980)
            # LIVE_CONFIG["BUY_SCALE"] = 0.50
            # LIVE_CONFIG["MAX_BUY_COUNT"] = 1
            # LIVE_CONFIG["LOOP_WAIT_PERIOD"] = 6

        elif market_state == "HIGH_VOLATILITY":
            trigger = max(trigger, 1.20)
            trailing = max(trailing, 1.50)
            hard_stop = min(hard_stop, 0.982)
            # LIVE_CONFIG["BUY_SCALE"] = 0.60
            # LIVE_CONFIG["MAX_BUY_COUNT"] = 2
            # LIVE_CONFIG["LOOP_WAIT_PERIOD"] = 2

        elif market_state == "LOW_VOLATILITY":
            trigger = min(trigger, 1.00)
            trailing = min(trailing, 0.80)
            hard_stop = max(hard_stop, 0.988)
            # LIVE_CONFIG["BUY_SCALE"] = 1.00

        elif market_state == "TREND_DOWN":
            trigger = min(trigger, 1.15)
            trailing = max(trailing, 1.00)
            hard_stop = max(hard_stop, 0.983)
            # LIVE_CONFIG["BUY_SCALE"] = 0.50

        elif market_state == "STRONG_TREND_DOWN":
            trigger = min(trigger, 1.00)
            trailing = max(trailing, 1.20)
            hard_stop = max(hard_stop, 0.985)
            LIVE_CONFIG["BUY_SCALE"] = 0.30
        
        # =========================================================
        # AI가 준 값과 보정된 값을 비교
        # =========================================================

        before_trigger = float(parsed_ai.get("TRIGGER_PERCENT", 2.0))
        before_trailing = float(parsed_ai.get("TRAILING_STOP_PERCENT", 1.5))
        before_stop = float(parsed_ai.get("HARD_STOP_PRICE", 0.97))

        if (
            round(trigger, 3) != round(before_trigger, 3)
            or round(trailing, 3) != round(before_trailing, 3)
            or round(hard_stop, 3) != round(before_stop, 3)
        ):
            log_to_file(
                f"🔧 AI 값 보정 [{market_state}] "
                f"Trigger {before_trigger:.3f} → {trigger:.3f}, "
                f"Trailing {before_trailing:.3f} → {trailing:.3f}, "
                f"Stop {before_stop:.3f} → {hard_stop:.3f}"
            )
        # =========================================================
        # 최종 적용
        # =========================================================
        LIVE_CONFIG["TRIGGER_PERCENT"] = round(trigger, 3)
        LIVE_CONFIG["TRAILING_STOP_PERCENT"] = round(trailing, 3)
        LIVE_CONFIG["HARD_STOP_PRICE"] = round(hard_stop, 3)
        
        ###########################################################################

        # 💡 [날짜 한 줄 삽입 패치 반영]
        # B2:B5 대신 A1:B7를 설정하여 첫 줄에 현재 날짜를 주입하고 매개변수를 차례대로 내립니다.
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
                # ["BUY_SCALE", LIVE_CONFIG["BUY_SCALE"]],
                # ["MAX_BUY_COUNT", LIVE_CONFIG["MAX_BUY_COUNT"]],
                # ["LOOP_WAIT_PERIOD", LIVE_CONFIG["LOOP_WAIT_PERIOD"]],
            ]
        )
        # log_to_file(f"✅ [제미나이-구글시트 1행 날짜 삽입 및 동기화 완벽 완료!!!] {LIVE_CONFIG}")
        log_to_file(
            f"✅ AI="
            f"{LIVE_CONFIG['MARKET_STATE']} "
            f"({LIVE_CONFIG['CONFIDENCE']}%) | "
            f"({LIVE_CONFIG['SUMMARY']}) | "            
            f"TRIGGER={LIVE_CONFIG['TRIGGER_PERCENT']:.2f}% "
            f"TRAILING={LIVE_CONFIG['TRAILING_STOP_PERCENT']:.2f}% "
            f"STOP={LIVE_CONFIG['HARD_STOP_PRICE']:.3f}"
            # f"💰 Buy Scale : {LIVE_CONFIG['BUY_SCALE']:.2f}\n"
            # f"🔁 Max Buy : {LIVE_CONFIG['MAX_BUY_COUNT']}\n"
            # f"⏱ Loop : {LIVE_CONFIG['LOOP_WAIT_PERIOD']}초"
        )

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
            print(f"실적 받은 응답 내용: {response.text[:200]}")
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
        scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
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
            # "BUY_SCALE",
            # "MAX_BUY_COUNT",
            # "LOOP_WAIT_PERIOD",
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
            LIVE_CONFIG = {
                "MARKET_STATE": sheet_dict.get("MARKET_STATE", "RANGE"),
                "CONFIDENCE": int(float(sheet_dict.get("CONFIDENCE", 50))),
                "SUMMARY": sheet_dict.get("SUMMARY", ""),
                "TRIGGER_PERCENT": float(sheet_dict.get("TRIGGER_PERCENT", 2.0)),
                "TRAILING_STOP_PERCENT": float(sheet_dict.get("TRAILING_STOP_PERCENT", 1.5)),
                "HARD_STOP_PRICE": float(sheet_dict.get("HARD_STOP_PRICE", 0.97))
                # "BUY_SCALE": float(sheet_dict.get("BUY_SCALE", 1.0)),
                # "MAX_BUY_COUNT": int(float(sheet_dict.get("MAX_BUY_COUNT", 3))),
                # "LOOP_WAIT_PERIOD": int(float(sheet_dict.get("LOOP_WAIT_PERIOD", 5))),
            }

            log_to_file(f"✅ [구글시트 동기화 완료] {LIVE_CONFIG}")
            return LIVE_CONFIG
        else:
            log_to_file("⚠️ [구글시트] 유효한 설정 키를 찾지 못했습니다. 로컬 설정을 유지합니다.")
            return LIVE_CONFIG
    except Exception as e:
        log_to_file(f"❌ [구글시트 동기화 실패] 에러: {e} -> 로컬/디폴트 백업 값 적용")
        return LIVE_CONFIG

# ==============================================================================
# 📥 거래 상태 관리 파일 스토리지 모듈
# ==============================================================================
def load_state():
    default_state = {
        "consecutive_loss_days": 0, "last_trade_date": "", "POSITION": "CASH",  
        "BUY_PRICE": 0.0, "PEAK_PRICE": 0.0, "QUANTITY": 0, "IS_SIMULATION": False,
        "IS_RUNNING": False, "TODAY_BUY_COUNT": 0, "TODAY_SELL_COUNT": 0
    }
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return default_state
    return default_state

def save_state_all():
    state_to_save = {
        "consecutive_loss_days": STATE.get("consecutive_loss_days", 0),
        "last_trade_date": STATE.get("last_trade_date", ""),
        "POSITION": POSITION, "BUY_PRICE": BUY_PRICE, "PEAK_PRICE": PEAK_PRICE, "QUANTITY": QUANTITY,
        "IS_SIMULATION": IS_SIMULATION, "IS_RUNNING": IS_RUNNING,
        "TODAY_BUY_COUNT": TODAY_BUY_COUNT, "TODAY_SELL_COUNT": TODAY_SELL_COUNT
    }
    with open(STATE_PATH, 'w', encoding='utf-8') as f:
        json.dump(state_to_save, f, ensure_ascii=False, indent=4)

STATE = load_state()
POSITION = STATE["POSITION"]
BUY_PRICE = STATE["BUY_PRICE"]
PEAK_PRICE = STATE["PEAK_PRICE"]
QUANTITY = STATE["QUANTITY"]
IS_SIMULATION = STATE["IS_SIMULATION"]
IS_RUNNING = STATE["IS_RUNNING"]
TODAY_BUY_COUNT = STATE["TODAY_BUY_COUNT"]
TODAY_SELL_COUNT = STATE["TODAY_SELL_COUNT"]
# ==============================================================================
def log_to_file(msg):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {msg}\n")
    print(f"[{timestamp}] {msg}")

# ==============================================================================
def balance_monitor_loop():
    """
    🟢 [백그라운드 쓰레드] 20초마다 한투 실잔고를 조회하여 
    MTS 조작 등으로 수량이 변동되면 내부 로직의 수량과 포지션을 강제 업데이트합니다.
    """
    global POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE, IS_RUNNING
    
    log_to_file("🤖 [잔고 감시 쓰레드] 백그라운드 모니터링 시작 완료.")
    
    # 레버리지와 인버스 종목 코드 매핑 (기존 전역변수가 있다면 그것을 사용하세요)
    TICKER_LEV = KOR_LEV
    TICKER_INV = KOR_INV
    
    # 초반 다른 엔진 기동 트래픽 분산을 위해 10초 대기
    time.sleep(10)

    while True:
        try:
            # 엔진 정지 상태일 때는 한투 API 호출 트래픽을 아끼기 위해 잠시 대기 연장
            # (원하시면 정지 상태여도 계속 감시하게 하려면 이 if문을 빼셔도 됩니다)
            if not IS_RUNNING:  # IS_ENGINE_RUNNING 변수명은 기존 코드에 맞추세요
                time.sleep(5)
                continue
                
            # 앞서 완벽하게 고쳐놓은 실제 잔고 조회 함수 호출
            actual_lev_qty = get_actual_hold_qty(TICKER_LEV)
            actual_inv_qty = get_actual_hold_qty(TICKER_INV)
            
            # 1. 실제 계좌에 레버리지가 있는 경우
            if actual_lev_qty > 0:
                if POSITION != "KOR_LEV" or QUANTITY != actual_lev_qty:
                    log_to_file(f"🔔 [잔고 변동 감지] 외부 조작으로 레버리지 수량 변경: {QUANTITY}주 -> {actual_lev_qty}주")
                    
                    # 만약 CASH 상태에서 새로 주식이 들어온 거라면 평단가 기본 세팅
                    if POSITION == "CASH":
                        # 현재가 조회 함수가 있다면 적용 (예: get_current_price_kor)
                        current_prpr = get_current_price_kor(TICKER_LEV)
                        BUY_PRICE = current_prpr if current_prpr > 0 else 127715
                        PEAK_PRICE = BUY_PRICE
                        
                    POSITION = "KOR_LEV"
                    QUANTITY = actual_lev_qty
                    save_state_all() # 파일 저장
                    
            # 2. 실제 계좌에 인버스가 있는 경우
            elif actual_inv_qty > 0:
                if POSITION != "KOR_INV" or QUANTITY != actual_inv_qty:
                    log_to_file(f"🔔 [잔고 변동 감지] 외부 조작으로 인버스 수량 변경: {QUANTITY}주 -> {actual_inv_qty}주")
                    
                    if POSITION == "CASH":
                        current_prpr = get_current_price_kor(TICKER_INV)
                        BUY_PRICE = current_prpr if current_prpr > 0 else 2500
                        PEAK_PRICE = BUY_PRICE
                        
                    POSITION = "KOR_INV"
                    QUANTITY = actual_inv_qty
                    save_state_all()
                    
            # 3. 실제 계좌가 완전히 비어있는 경우 (CASH)
            else:
                if POSITION != "CASH" or QUANTITY != 0:
                    log_to_file(f"🔔 [잔고 변동 감지] 실제 계좌에 주식 없음 확인 ➡️ CASH 상태로 강제 전환 (기존: {POSITION}/{QUANTITY}주)")
                    POSITION = "CASH"
                    QUANTITY = 0
                    BUY_PRICE = 0
                    PEAK_PRICE = 0
                    save_state_all()

        except Exception as e:
            log_to_file(f"❌ [잔고 감시 쓰레드 에러]: {e}")
            
        # 🟢 한투 API 과부하 방지를 위해 50초에 한 번씩만 체크합니다.
        time.sleep(50)

# ==============================================================================
# 💰 한국투자증권 API 연동 핵심 함수 고도화
# ==============================================================================
def get_current_price_kor(ticker):
    tok = get_access_token()
    if not tok: return None
    url = f"{CONFIG.get('URL_BASE')}/uapi/domestic-stock/v1/quotations/inquire-price"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG['APP_KEY'],
        "appSecret": CONFIG['APP_SECRET'],
        "tr_id": "FHKST01010100"
    }
    params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker}
    try:
        res = requests.get(url, headers=headers, params=params, timeout=5).json()
        return float(res['output']['stck_prpr'])
    except:
        return None

# def get_current_price_usa(ticker):
#     return None

# ==============================================================================
# 🟢 [핵심 추가] 한투 계좌에서 해당 종목의 실시간 보유 수량을 원격 조회하는 함수
# ==============================================================================
def get_actual_hold_qty(ticker):
    if IS_SIMULATION:
        return QUANTITY
    tok = get_access_token()
    if not tok: return 0
    
    # log_to_file(f"ticker: {ticker}")

    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-balance"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG["APP_KEY"],
        "appSecret": CONFIG["APP_SECRET"],
        "tr_id": "TTTC8434R",  # 실전매매용 ID 유지
        "custtype": "P"
    }
    params = {
        "CANO": CONFIG["CANO"],
        "ACNT_PRDT_CD": CONFIG["ACNT_PRDT_CD"],
        "AFHR_FLPR_YN": "N",
        "OVRS_EXC_YG_YN": "N",
        "PRCS_DVSN": "01", 
        "UNPR_DVSN": "01",
        "CTX_AREA_FK100": "",
        "CTX_AREA_NK100": ""
    }
    # print(CONFIG["CANO"])
    # print(CONFIG["ACNT_PRDT_CD"])
    # print(CONFIG["URL_BASE"])
    # print(IS_SIMULATION)

    try:
        res_json = requests.get(url, headers=headers, params=params, timeout=5).json()
        # res_json = res.json()
        # print(res_json)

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
        "Content-Type": "application/json",
        "authorization": f"Bearer {token}",
        "appKey": CONFIG["APP_KEY"],
        "appSecret": CONFIG["APP_SECRET"],
        "tr_id": "TTTC8908R",
        "custtype": "P"
    }
    params = {
        "CANO": CONFIG["CANO"],
        "ACNT_PRDT_CD": CONFIG["ACNT_PRDT_CD"],
        # 조회할 종목
        "PDNO": stock_code,
        # 시장가
        "ORD_UNPR": "0",
        "ORD_DVSN": "01",
        # CMA 포함
        "CMA_EVLU_AMT_ICLD_YN": "Y",
        # 해외자산(통합증거금) 포함
        "OVRS_ICLD_YN": "Y"
    }

    try:
        res = requests.get(url, headers=headers, params=params, timeout=5)
        body = res.json()
        if body["rt_cd"] != "0":
            print(body["msg_cd"], body["msg1"])
            return None
        out = body["output"]

        return {
            # 순수 예수금
            "cash": int(out.get("ord_psbl_cash", 0)),
            # 미수없는 주문가능금액
            "buy_amount": int(out.get("nrcvb_buy_amt", 0)),
            # 최대주문가능금액
            "max_buy_amount": int(out.get("max_buy_amt", 0)),
            # 미수없는 최대매수수량
            "buy_qty": int(out.get("nrcvb_buy_qty", 0))
        }

    except Exception as e:
        print(e)
        return None
    
# ==============================================================================
# 🟢 
# ==============================================================================    
def execute_order_kor(ticker, side):
    global QUANTITY, IS_SIMULATION, TODAY_BUY_COUNT, TODAY_SELL_COUNT
    global BUY_PRICE, PEAK_PRICE
    
    reset_daily_trade_counter()
    
    if IS_SIMULATION:
        if side == "BUY":
            QUANTITY += 10
            TODAY_BUY_COUNT += 1
        else:
            QUANTITY = 0
            TODAY_SELL_COUNT += 1
        log_to_file(f"🤖 [가상-국장] {ticker} {side} 주문 시뮬레이션 완료")
        return True

    tok = get_access_token()
    if not tok: return "TOKEN_ERROR"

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
    
    # 🟢 [개선] 현재 매수/매도 하려는 종목코드(ticker)를 인자로 전달하여 정확한 잔고 연산
    # balance_data = get_balance_won(ticker) 
    # if not balance_data:
    #     log_to_file("❌ [주문 오류] 잔고 데이터를 가져올 수 없습니다.")
    #     return "BALANCE_ERROR"

    if side == "BUY":
        # =========================================================
        # AI가 결정한 오늘 최대 매수 횟수 제한
        # =========================================================
        # if TODAY_BUY_COUNT >= LIVE_CONFIG.get("MAX_BUY_COUNT", 3):
        #     log_to_file(f"🚫 오늘 최대 매수 횟수({LIVE_CONFIG['MAX_BUY_COUNT']}회)에 도달하여 신규 매수를 취소합니다.")
        #     return False
    
        # # 오늘 최대 매수 횟수 제한
        # # =========================================================
        # max_buy_count = LIVE_CONFIG.get("MAX_BUY_COUNT", 3)

        # if TODAY_BUY_COUNT >= max_buy_count:
        #     log_to_file(
        #         f"🚫 오늘 최대 매수 횟수({max_buy_count}회)에 도달하여 매수를 취소합니다."
        #     )
        #     return False
    
        info = inquire_possible_order(ticker)
        if info:
            max_qty = int(info["buy_qty"])
            # buy_scale = LIVE_CONFIG.get("BUY_SCALE", 1.0)
            # qty = max(1, int(max_qty * buy_scale))
            qty = str(qty)
            log_to_file(
                f"📊 최대가능:{max_qty}주 | "
                # f"BUY_SCALE:{buy_scale:.2f} | "
                f"최종주문:{qty}주 | "
                # f"오늘매수:{TODAY_BUY_COUNT + 1}/{LIVE_CONFIG['MAX_BUY_COUNT']}"
            )
            print("주문 가능 수량 :", qty)
        else:
            return False
    else:
        # 🟢 [실제 잔고 전량 청산 로직 v2 유지]
        actual_qty = get_actual_hold_qty(ticker)
        if actual_qty <= 0:
            # log_to_file(f"ℹ️ [전량 매도 패스] 계좌 내 실제 보유 수량이 0주이므로 매도를 취소하고 현금화 처리합니다.")
            # QUANTITY = 0
            # 청산이 안되는 문제.. 무한 루프.. 
            log_to_file("⚠️ 계좌 내 실제 수량이 없으므로 강제로 CASH 상태로 전환합니다.")
            POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
            save_state_all()
            return True
        qty = str(actual_qty)
        log_to_file(f"📊 [계좌 동기화 전량 매도] 한투 계좌 실시간 포지션 {qty}주 한방 청산 기동")

    body = {
        "CANO": CONFIG['CANO'], 
        "ACNT_PRDT_CD": CONFIG['ACNT_PRDT_CD'],
        "PDNO": ticker, 
        "ORD_QTY": str(qty),  
        "ORD_UNPR": "0", 
        "ORD_DVSN": "01"
    }

    try:
        response = requests.post(url, headers=headers, json=body, timeout=5)
        res = response.json()
        if response.status_code == 200 and res.get("rt_cd") == "0":
            log_to_file(f"🟢 [국장 주문 성공] {ticker} {side} {qty}주 처리 완료")
            
            if side == "BUY":
                current_price_kor = get_current_price_kor(ticker)
                if QUANTITY > 0 and BUY_PRICE > 0:
                    # (기존 총 매입금액 + 이번 총 매입금액) / (기존 수량 + 이번 수량)
                    total_cost = (BUY_PRICE * QUANTITY) + (current_price_kor * int(qty))
                    QUANTITY += int(qty)
                    BUY_PRICE = total_cost / QUANTITY
                else:
                    # 처음 매수하는 경우
                    QUANTITY = int(qty)
                    BUY_PRICE = current_price_kor
                # 최고가 기준 재설정
                PEAK_PRICE = max(PEAK_PRICE, BUY_PRICE)
                TODAY_BUY_COUNT += 1
            else:
                # 🟢 매도가 안전하게 한방 체결 완료 시 시스템 변수 완전히 초기화
                QUANTITY = 0
                TODAY_SELL_COUNT += 1
            # 🟢 [추정 반영] 변경된 수량을 실시간 파일 저장소에 즉시 반영     
            save_state_all()
            return True
        else:
            log_to_file(f"❌ [한투 API 거부] 코드: {res.get('rt_cd')}, 사유: {res.get('rt_msg')}, 상세: {res}")
            return "API_REJECT"
    except Exception as e:
        log_to_file(f"❌ [주문 처리 중 시스템 예외 발생] {e}")
        return "BALANCE_ERROR"

# def execute_order_usa(ticker, side):
#     return False

def send_telegram_message(msg):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/sendMessage"
    try:
        requests.post(url, json={"chat_id": CONFIG['CHAT_ID'], "text": msg}, timeout=5)
    except:
        pass

def get_available_cash(ticker="005930"):
    # 기본값으로 삼성전자를 주되, 종목이 지정되면 해당 종목 기준으로 조회합니다.
    bal = inquire_possible_order(ticker)
    if not bal: return 0.0
    return int(bal["buy_amount"])

# def get_balance_won(ticker="005930"):
#     if IS_SIMULATION:
#         return {"cash": 5000000, "orderable": 5000000, "max_buy": 5000000}
#     tok = get_access_token()
#     if not tok: return None
#     url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-psbl-order"
#     headers = {
#         "content-type": "application/json",
#         "authorization": f"Bearer {tok}",
#         "appKey": CONFIG["APP_KEY"],
#         "appSecret": CONFIG["APP_SECRET"],
#         "tr_id": "TTTC8908R",
#         "custtype": "P"
#     }
#     params = {
#         "CANO": CONFIG["CANO"],
#         "ACNT_PRDT_CD": CONFIG["ACNT_PRDT_CD"],
#         "PDNO": ticker,
#         "ORD_UNPR": "0",
#         "ORD_DVSN": "01",
#         "CMA_EVLU_AMT_ICLD_YN": "Y",
#         "OVRS_ICLD_YN": "Y"
#     }
#     try:
#         res = requests.get(url, headers=headers, params=params, timeout=5).json()
#         return {
#             "cash": float(res["output"]["ord_psbl_cash"]),
#             "orderable": float(res["output"]["nrcvb_buy_amt"]),
#             "max_buy": float(res["output"]["max_buy_amt"])
#         }
#     except:
#         return None
    
def check_target_proximity():
    global POSITION, BUY_PRICE, ALREADY_NOTIFIED_TARGET
    if POSITION == "CASH" or BUY_PRICE <= 0:
        ALREADY_NOTIFIED_TARGET = False
        return
    
    target_ticker = KOR_INV if POSITION == "KOR_INV" else KOR_LEV
    current_price = get_current_price_kor(target_ticker)
    if not current_price: return
    
    ratio = current_price / BUY_PRICE
    trigger = 1.0 + (LIVE_CONFIG.get('TRIGGER_PERCENT', 2.0) / 100.0)
    
    if ratio >= (trigger - 0.003) and not ALREADY_NOTIFIED_TARGET:
        name_txt = KOR_INV_NAME if POSITION == "KOR_INV" else KOR_LEV_NAME
        send_telegram_message(f"⚠️ [목표가 임박 알림] 현재 {name_txt} 익절 기준선인 +{LIVE_CONFIG.get('TRIGGER_PERCENT')}% 부근에 도달했습니다! (현재가: {current_price:,.0f}원)")
        ALREADY_NOTIFIED_TARGET = True

LAST_NOTIFIED_MIN = -1
def check_and_notify_position_status():
    global LAST_NOTIFIED_MIN, POSITION, BUY_PRICE, QUANTITY, PEAK_PRICE
    now = datetime.now()
    if now.minute == LAST_NOTIFIED_MIN: return
    
    LAST_NOTIFIED_MIN = now.minute
    if POSITION != "CASH" and QUANTITY > 0:
        target_ticker = KOR_INV if POSITION == "KOR_INV" else KOR_LEV
        name_txt = KOR_INV_NAME if POSITION == "KOR_INV" else KOR_LEV_NAME
        current_price = get_current_price_kor(target_ticker)
        if current_price and BUY_PRICE > 0:
            yield_pct = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
            profit_amount = (current_price - BUY_PRICE) * QUANTITY
            msg = (
                f"📊 [실시간 포지션 추적 시스템]\n"
                f"• 보유 종목: {name_txt}\n"
                f"• 보유 수량: {QUANTITY}주\n"
                f"• 진입 평단: {BUY_PRICE:,.0f}원\n"
                f"• 최고점 기록: {PEAK_PRICE:,.0f}원\n"
                f"• 실시간 현재가: {current_price:,.0f}원\n"
                f"• 실시간 수익률: {yield_pct:+.2f}%\n"
                f"• 실시간 수익금액: {profit_amount:+,.0f}원"
            )
            send_telegram_message(msg)

# ==============================================================================
# 📥 텔레그램 실시간 명령 수신 루프 (독립 스레드)
# ==============================================================================
def telegram_bot_loop():
    global IS_RUNNING, IS_SIMULATION, POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE
    global TODAY_BUY_COUNT, TODAY_SELL_COUNT, TODAY_LOSS_COUNT
    
    offset = 0
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/getUpdates"
    log_to_file("📥 텔레그램 명령어 수신 엔진 가동 완료.")
    KST_ZONE = timezone(timedelta(hours=9))

    while True:
        try:
            res = requests.get(url, params={"offset": offset, "timeout": 10}, timeout=12).json()
            for msg in res.get("result", []):
                offset = msg["update_id"] + 1
                raw_text = msg.get("message", {}).get("text", "").strip()
                cmd = raw_text.lower()
                if not cmd: continue

                if cmd == "/start":
                    IS_RUNNING = True
                    IS_SIMULATION = False
                    POSITION = "CASH"
                    TODAY_LOSS_COUNT = 0  
                    save_state_all()
                    send_telegram_message("▶️ [실전 매매] 코어 엔진 정상 스타트! 상방 추적을 시작합니다.")

                elif cmd == "/start2":
                    IS_RUNNING = True
                    IS_SIMULATION = False
                    now_kst = datetime.now(timezone.utc).astimezone(KST_ZONE)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    
                    if (9 * 60 <= current_min < 15 * 60 + 30):
                        p_price = get_current_price_kor(KOR_INV)
                        order_res = execute_order_kor(KOR_INV, "BUY")
                        if p_price and order_res == True:
                            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", p_price, p_price
                            save_state_all()
                            send_telegram_message(f"📉 [실전-숏 스타트] 국장 {KOR_INV_NAME} 매수 완료 및 하방 모니터링 시작!\n진입가: {BUY_PRICE:,.0f}원")
                        else:
                            IS_RUNNING = False
                            save_state_all()
                            send_telegram_message("❌ [오류] 국장 인버스 주문 전송 실패. 무한 루프 도배 방지를 위해 자동 매매를 일시중지합니다.")
                    else:
                        POSITION = "CASH"
                        save_state_all()
                        send_telegram_message("⏳ 현재는 국장 비영업 시간입니다. 현금 대기 모드로 기동합니다.")
                
                elif cmd == "/stop":
                    IS_RUNNING = False
                    save_state_all()
                    send_telegram_message("⏸️ 시스템 트레이딩 자동 추적 모드가 일시 중지되었습니다.")

                elif cmd == "/buy":
                    now_kst = datetime.now(timezone.utc).astimezone(KST_ZONE)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    if not (9 * 60 <= current_min < 15 * 60 + 30):
                        send_telegram_message("⏳ 현재는 국장 정규 영업 시간이 아닙니다. 수동 매수가 불가능합니다.")
                        continue
                    p_price = get_current_price_kor(KOR_LEV)
                    
                    # 🛠️ 수동 주문 실패 시 메인 루프 오동작 및 로그 누적을 차단하도록 수정
                    order_res = execute_order_kor(KOR_LEV, "BUY")
                    if p_price and order_res == True:
                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", p_price, p_price
                        save_state_all()
                        send_telegram_message(f"🚀 [수동 롱 진입 완료] 평단가: {BUY_PRICE:,.0f}원")
                    else:
                        IS_RUNNING = False
                        save_state_all()
                        send_telegram_message(f"❌ 💰[REAL] 국장 {KOR_LEV_NAME} 주문 실패. 무한 재시도 차단을 위해 엔진을 즉시 정지합니다.")

                elif cmd == "/buy2":
                    now_kst = datetime.now(timezone.utc).astimezone(KST_ZONE)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    if not (9 * 60 <= current_min < 15 * 60 + 30):
                        send_telegram_message("⏳ 현재는 국장 정규 영업 시간이 아닙니다. 수동 매수가 불가능합니다.")
                        continue
                    p_price = get_current_price_kor(KOR_INV)
                    
                    order_res = execute_order_kor(KOR_INV, "BUY")
                    if p_price and order_res == True:
                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", p_price, p_price
                        save_state_all()
                        send_telegram_message(f"📉 [수동 숏 진입 완료] {KOR_INV_NAME} 평단가: {BUY_PRICE:,.0f}원")
                    else:
                        IS_RUNNING = False
                        save_state_all()
                        send_telegram_message(f"❌ 💰[REAL] 국장 {KOR_INV_NAME} 주문 실패. 무한 재시도 차단을 위해 엔진을 즉시 정지합니다.")

                elif cmd == "/sell":
                    if POSITION == "CASH":
                        send_telegram_message("ℹ️ 현재 보유 중인 포지션이 없습니다. (이미 CASH 상태)")
                        continue
                    # 🟢 execute_order_kor 내부에서 한투 실시간 잔고를 동적으로 한방에 다 털어버립니다.
                    if POSITION == "KOR_LEV":
                        execute_order_kor(KOR_LEV, "SELL")
                    elif POSITION == "KOR_INV":
                        execute_order_kor(KOR_INV, "SELL")
                    POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                    save_state_all()
                    send_telegram_message("💥 전량 매도 및 청산 완료 (CASH 전환 완료)")

                elif cmd == "/status":
                    run_txt = "가동중 🟢" if IS_RUNNING else "정지상태 🔴"
                    mode_txt = "시뮬레이션 🤖" if IS_SIMULATION else "실전매매 💰"
                    send_telegram_message(
                        f"⚙️ [상태 브리핑]\n• 엔진 상태: {run_txt}\n• 매매 모드: {mode_txt}\n• 현재 포지션: {POSITION}\n"
                        f"• 진입 평단가: {f'{BUY_PRICE:,.0f}원' if BUY_PRICE > 0 else '없음'}\n• 현재 보유수량: {QUANTITY}개\n"
                        f"• 당일 매매 횟수: 매수 {TODAY_BUY_COUNT}회 / 매도 {TODAY_SELL_COUNT}회\n• 당일 손절 횟수: {TODAY_LOSS_COUNT}회\n\n"
                        f"💰 [실시간 계좌 잔액]\n• 원화 잔액: {get_available_cash("069530"):,.0f} 원\n"
                        "━━━━━━━━━━━━━━━━━━\n"
                        "💡 [현재 적용 중인 AI 최적화 파라미터]\n"
                        f"• 익절 기준선 (TRIGGER): {LIVE_CONFIG.get('TRIGGER_PERCENT', '❌ 설정 없음')}%\n"
                        f"• 추적 손절선 (TRAILING STOP): {LIVE_CONFIG.get('TRAILING_STOP_PERCENT', '❌ 설정 없음')}%\n"
                        f"• 강제 손절 비율 (HARD STOP): {LIVE_CONFIG.get('HARD_STOP_PRICE', '❌ 설정 없음')}%\n"
                    )
                
                elif cmd == "/update":
                    live_inv_qty = get_actual_hold_qty(KOR_INV)
                    live_lev_qty = get_actual_hold_qty(KOR_LEV)

                    if live_inv_qty > 0:
                        current_inv_p = get_current_price_kor(KOR_INV)
                        POSITION = "KOR_INV"
                        QUANTITY = int(live_inv_qty)
                        if BUY_PRICE <= 0:
                            BUY_PRICE = current_inv_p if current_inv_p else 0
                            PEAK_PRICE = BUY_PRICE
                        msg = f"🎰 [잔고 복구 완료]\n실제 한투 계좌에서 인버스 {QUANTITY}주를 확인하여 포지션을 연동했습니다!"
                    elif live_lev_qty > 0:
                        current_lev_p = get_current_price_kor(KOR_LEV)
                        POSITION = "KOR_LEV"
                        QUANTITY = int(live_lev_qty)
                        if BUY_PRICE <= 0:
                            BUY_PRICE = current_lev_p if current_lev_p else 0
                            PEAK_PRICE = BUY_PRICE
                        msg = f"🎰 [잔고 복구 완료]\n실제 한투 계좌에서 레버리지 {QUANTITY}주를 확인하여 포지션을 연동했습니다!"
                    else:
                        POSITION = "CASH"
                        QUANTITY = 0
                        BUY_PRICE = 0
                        PEAK_PRICE = 0
                        msg = "🎰 [잔고 확인 완료]\n실제 계좌가 비어있음을 확인하고 CASH 상태로 정렬했습니다."

                    save_state_all()
                    send_telegram_message(msg)


                elif cmd == "/sync":
                    send_telegram_message("⏳ [수동 동기화 요청] 제미나이 가중치 갱신 및 시트 분석을 즉시 실행합니다...")
                    # 🟢 텔레그램 응답 흐름 방해를 완벽 차단하기 위해 스레드로 분리 실행
                    threading.Thread(target=daily_data_sync_and_ai_job, daemon=True).start()

                # ℹ️ 옵션 12: /help
                elif cmd == "/help":
                    IS_RUNNING = True
                    IS_SIMULATION = False
                    mode_txt = "🤖 시뮬레이션 모드" if IS_SIMULATION else "💰 실전 매매 모드"
                    status_txt = "🟢 가동중" if IS_RUNNING else "🔴 정지상태"
                    
                    help_msg = (
                        f"🤖 [Auto Upbit 명령어 통합 가이드]\n"
                        f"• 현재 엔진 상태: {status_txt} | {mode_txt}\n"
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
        if df is None or df.empty or len(df) < n + m + t + 2:
            global spreadsheet
            if spreadsheet:
                sheet_data = spreadsheet.worksheet("TRADE_SHEET").get_all_values()
                if len(sheet_data) > n + m + t + 2:
                    df = pd.DataFrame(sheet_data[1:], columns=sheet_data[0])
                else:
                    return None, None, None, None
            else:
                return None, None, None, None

        # 가격 데이터 숫자형 변환
        df['stck_prpr'] = pd.to_numeric(df['stck_prpr'])
        df['stck_hgpr'] = pd.to_numeric(df['stck_hgpr'])
        df['stck_lwpr'] = pd.to_numeric(df['stck_lwpr'])

        # Stochastic 계산
        low_n = df['stck_lwpr'].rolling(window=n).min()
        high_n = df['stck_hgpr'].rolling(window=n).max()
        fast_k = ((df['stck_prpr'] - low_n) / (high_n - low_n + 1e-9)) * 100

        slow_k = fast_k.rolling(window=m).mean()
        slow_d = slow_k.rolling(window=t).mean()

        # [현재 봉 값]
        curr_k = float(slow_k.iloc[-1])
        curr_d = float(slow_d.iloc[-1])
        
        # [직전 봉 값] (크로스 판정용)
        prev_k = float(slow_k.iloc[-2])
        prev_d = float(slow_d.iloc[-2])

        return curr_k, curr_d, prev_k, prev_d
    except Exception as e:
        log_to_file(f"⚠️ [스토캐스틱 계산 에러]: {e}")
        return None, None, None, None
     
# ==============================================================================
# 🔄 3. 순수 매매 감시 루프 코어 (레버리지 🔄 인버스 즉시 스위칭 구조로 고도화)
# ==============================================================================
def trading_core_loop():
    """메인 자동매매 시세 감시 및 주문 트래킹 무한 루프"""
    global POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY, TODAY_LOSS_COUNT, IS_RUNNING # ◀ IS_RUNNING 추가
    
    log_to_file("🚀 구글시트-기울기 하이브리드 엔진 매매 코어 가동 (즉시 스위칭 모드)...")
    KST = timezone(timedelta(hours=9))

    while True:
        try:
            now_kst = datetime.now(timezone.utc).astimezone(KST)
            current_min = now_kst.hour * 60 + now_kst.minute
            
            is_kor_time = (9 * 60 <= current_min < 15 * 60 + 30)          
            is_liquidation_time = (15 * 60 + 20 <= current_min < 15 * 60 + 30)
            is_normal_trading_time = (9 * 60 <= current_min < 15 * 60 + 20)

            if not READY_FOR_TRADING:
                time.sleep(5)
                continue
            
            if TODAY_LOSS_COUNT >= CONFIG.get("CONSECUTIVE_LOSS_LIMIT", 3):
                time.sleep(60)
                continue

            if IS_RUNNING and is_kor_time:
                # 🚨 [개선] 장 마감 강제 청산 에러 도배 방지 안전장치
                if is_liquidation_time:
                    if POSITION != "CASH":
                        target_ticker = KOR_INV if POSITION == "KOR_INV" else KOR_LEV
                        name_txt = KOR_INV_NAME if POSITION == "KOR_INV" else KOR_LEV_NAME
                        
                        log_to_file(f"⏳ [장 마감 강제 청산 기동] 오후 3시 20분 도달. 보유 포지션 {name_txt} 전량 청산 시도...")
                        
                        # 실패하더라도 무한루프 API 도배를 막기 위해 무조건 엔진 일시중지 플래그 선제 조치 고려 가능
                        if execute_order_kor(target_ticker, "SELL") == True:
                            send_telegram_message(
                                f"🧹 [장 마감 강제 청산 완료] 당일 오버나잇 리스크 방지를 위해 모든 보유 종목을 정리했습니다.\n"
                                f"• 대상 종목: {name_txt}\n"
                                f"• 현재 포지션: CASH 전환 완료"
                            )
                            POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0.0, 0.0, 0
                        else:
                            send_telegram_message(f"❌ [장 마감 강제 청산 실패] API 오류 발생! 위험 방지를 위해 자동 매매 엔진을 중지합니다.")
                            IS_RUNNING = False # 안전장치 추가
                        save_state_all()

                elif is_normal_trading_time:
                    # 💡 [매우 중요] 스토캐스틱 연산을 위해 매 주기에 분봉 데이터를 동기화하도록 유도
                    current_target = KOR_INV if POSITION == "KOR_INV" else KOR_LEV
                    fetch_and_sync_minutes_to_sheet(current_target) # 데이터 최신화 갱신 유도

                    market_momentum = get_kospi200_futures_momentum()
                    price_lev = get_current_price_kor(KOR_LEV)
                    
                    if price_lev:
                        micro_trend = check_micro_momentum(price_lev)
                        
                        is_market_crash = (market_momentum == "BEAR" or micro_trend == "CRASH_PANIC") 
                        is_market_pump  = (market_momentum == "BULL" or micro_trend == "ROCKET_PUMP") 

                        curr_k, curr_d, prev_k, prev_d = calculate_stochastic_slow(KOR_LEV)

                        is_golden_cross = False
                        is_dead_cross = False

                        if curr_k is not None:
                            is_golden_cross = (prev_k <= prev_d) and (curr_k > curr_d) and (curr_k <= 25)
                            is_dead_cross = (prev_k >= prev_d) and (curr_k < curr_d) and (curr_k >= 75)

                        # ... (이하 스위칭 및 매매 CASE 로직 동일) ...

                        # ------------------------------------------------------
                        # CASE 1: 현금 대기 중일 때 진입
                        # ------------------------------------------------------
                        if POSITION == "CASH" and curr_k is not None:
                            
                            # 🎯 [레버리지 매수]: 시장 급락 시그널 + 레버리지 스토캐스틱 골든크로스(<=25) 완성 시
                            if is_market_crash:
                                if is_golden_cross:
                                    if execute_order_kor(KOR_LEV, "BUY") == True:
                                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_lev, price_lev
                                        save_state_all()
                                        send_telegram_message(f"🛒 [골든크로스 레버리지 매수]\n시장 급락 후 진바닥 탈출 신호 포착!\n📊 Slow %K: {curr_k:.1f} / %D: {curr_d:.1f} (기준 25이하)\n🚀 {KOR_LEV_NAME} 매수 완료 | 평단: {price_lev:,.0f}원")
                                else:
                                    send_telegram_message(f"🚫 [진입 대기] 시장 급락 중이나, 레버리지 골든크로스가 아직 완성되지 않았습니다. (현재 K:{curr_k:.1f}, D:{curr_d:.1f})")
                            
                            # 🎯 [인버스 매수]: 시장 급등 시그널 + 레버리지 스토캐스틱 데드크로스(>=75) 완성 시
                            elif is_market_pump:
                                if is_dead_cross:
                                    price_inv = get_current_price_kor(KOR_INV)
                                    if price_inv and execute_order_kor(KOR_INV, "BUY") == True:
                                        POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
                                        save_state_all()
                                        send_telegram_message(f"🛡️ [데드크로스 인버스 매수]\n시장 광기 급등 후 꺾이는 고점 포착!\n📊 레버리지 Slow %K: {curr_k:.1f} / %D: {curr_d:.1f} (기준 75이상)\n📉 {KOR_INV_NAME} 고점 숏 진입 | 평단: {price_inv:,.0f}원")
                                else:
                                    send_telegram_message(f"🚫 [진입 대기] 시장 급등 중이나, 레버리지 데드크로스가 아직 완성되지 않았습니다. (현재 K:{curr_k:.1f}, D:{curr_d:.1f})")

                        # ------------------------------------------------------
                        # CASE 2: 레버리지 보유 중 ➡️ 인버스로 스위칭
                        # ------------------------------------------------------
                        elif POSITION == "KOR_LEV" and curr_k is not None:
                            if is_market_pump:
                                if is_dead_cross:
                                    log_to_file(f"🔄 [포지션 스위칭] 레버리지 고점 데드크로스(K:{curr_k:.1f}/D:{curr_d:.1f}) 감지 ➡️ 인버스 전환")
                                    if execute_order_kor(KOR_LEV, "SELL") == True:
                                        send_telegram_message(f"🔄 [스위칭-1단계] 과열 데드크로스({curr_k:.1f})에서 {KOR_LEV_NAME} 포지션을 익절 청산했습니다.")
                                        time.sleep(2) 
                                        
                                        price_inv = get_current_price_kor(KOR_INV)
                                        if price_inv and execute_order_kor(KOR_INV, "BUY") == True:
                                            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_INV", price_inv, price_inv
                                            save_state_all()
                                            send_telegram_message(f"📉 [스위칭-2단계] {KOR_INV_NAME} 고점 스위칭 매수 성공!")
                                            continue
                                else:
                                    log_to_file(f"🚫 [스위칭 보류] 시장 급등 중이나 레버리지가 꺾이지 않아(데드크로스 없음) 보유 유지합니다.")

                        # ------------------------------------------------------
                        # CASE 3: 인버스 보유 중 ➡️ 레버리지로 스위칭
                        # ------------------------------------------------------
                        elif POSITION == "KOR_INV" and curr_k is not None:
                            if is_market_crash:
                                if is_golden_cross:
                                    log_to_file(f"🔄 [포지션 스위칭] 레버리지 바닥 골든크로스(K:{curr_k:.1f}/D:{curr_d:.1f}) 감지 ➡️ 레버리지 전환")
                                    if execute_order_kor(KOR_INV, "SELL") == True:
                                        send_telegram_message(f"🔄 [스위칭-1단계] 바닥 탈출 골든크로스({curr_k:.1f}) 확인 후 인버스를 청산했습니다.")
                                        time.sleep(2) 
                                        
                                        price_lev = get_current_price_kor(KOR_LEV)
                                        if price_lev and execute_order_kor(KOR_LEV, "BUY") == True:
                                            POSITION, BUY_PRICE, PEAK_PRICE = "KOR_LEV", price_lev, price_lev
                                            save_state_all()
                                            send_telegram_message(f"📈 [스위칭-2단계] 바닥 돌파 확인완료. {KOR_LEV_NAME} 매수 기동!")
                                            continue
                                else:
                                    log_to_file(f"🚫 [스위칭 보류] 시장 급락 중이나 레버리지 골든크로스가 발생하지 않아 인버스를 유지합니다.")
# replace end

                # ⚠️ 기존 트레일링 스톱 및 절대 하드 손절 감시 로직 (스위칭이 안 일어났을 때의 기본 안전장치)
                if POSITION == "KOR_LEV":
                    current_price = get_current_price_kor(KOR_LEV)
                    if current_price:
                        if current_price > PEAK_PRICE:
                            PEAK_PRICE = current_price
                            save_state_all()
                            log_to_file(f"📈 [레버리지 최고점 갱신] 신고가 달성: {PEAK_PRICE:,.0f}원")

                        ts_percent = LIVE_CONFIG.get('TRAILING_STOP_PERCENT', 1.5)
                        trailing_stop_trigger_price = PEAK_PRICE * (1.0 - (ts_percent / 100.0))

                        if current_price <= trailing_stop_trigger_price:
                            log_to_file(f"🚨 [레버리지 트레일링 스톱 발동] 최고가({PEAK_PRICE:,.0f}원) 대비 {ts_percent}% 하락 돌파.")
                            if execute_order_kor(KOR_LEV, "SELL") == True:
                                send_telegram_message(f"🎉 [레버리지 트레일링 스톱 익절 완료] 최고가: {PEAK_PRICE:,.0f}원 / 청산가: {current_price:,.0f}원")
                                POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                                save_state_all()
                                continue

                        if current_price <= (BUY_PRICE * LIVE_CONFIG.get('HARD_STOP_PRICE', 0.97)):
                            log_to_file(f"📉 [레버리지 하드 손절 발동] 평단가 대비 무조건 매도선 도달.")
                            if execute_order_kor(KOR_LEV, "SELL") == True:
                                send_telegram_message(f"😭 [레버리지 하드 손절 처리 완료] 진입가: {BUY_PRICE:,.0f}원 / 청산가: {current_price:,.0f}원")
                                POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                                TODAY_LOSS_COUNT += 1
                                save_state_all()
                                continue

                elif POSITION == "KOR_INV":
                    current_price = get_current_price_kor(KOR_INV)
                    if current_price:
                        if current_price > PEAK_PRICE:
                            PEAK_PRICE = current_price
                            save_state_all()
                            log_to_file(f"📉 [인버스 최고점 갱신] 신고가 달성: {PEAK_PRICE:,.0f}원")

                        ts_percent = LIVE_CONFIG.get('TRAILING_STOP_PERCENT', 1.5)
                        trailing_stop_trigger_price = PEAK_PRICE * (1.0 - (ts_percent / 100.0))

                        if current_price <= trailing_stop_trigger_price:
                            log_to_file(f"🚨 [인버스 트레일링 스톱 발동] 최고가({PEAK_PRICE:,.0f}원) 대비 {ts_percent}% 하락 돌파.")
                            if execute_order_kor(KOR_INV, "SELL") == True:
                                send_telegram_message(f"🎉 [인버스 트레일링 스톱 익절 완료] 최고가: {PEAK_PRICE:,.0f}원 / 청산가: {current_price:,.0f}원")
                                POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                                save_state_all()
                                continue

                        if current_price <= (BUY_PRICE * LIVE_CONFIG.get('HARD_STOP_PRICE', 0.97)):
                            log_to_file(f"📉 [인버스 하드 손절 발동] 평단가 대비 무조건 매도선 도달.")
                            if execute_order_kor(KOR_INV, "SELL") == True:
                                send_telegram_message(f"😭 [인버스 하드 손절 처리 완료] 진입가: {BUY_PRICE:,.0f}원 / 청산가: {current_price:,.0f}원")
                                POSITION, BUY_PRICE, PEAK_PRICE, QUANTITY = "CASH", 0, 0, 0
                                TODAY_LOSS_COUNT += 1
                                save_state_all()
                                continue
            
            check_target_proximity()
            check_and_notify_position_status()        

        except Exception as e:
            log_to_file(f"통합 코어 루프 예외 발생: {e}")
                
        
        # 변경 후: AI 및 구글시트 설정값 적용 (기본값 5초 백업)
        # time.sleep(LIVE_CONFIG.get('LOOP_WAIT_PERIOD', 5))
        time.sleep(5)

################################################################################
# 메인 제어 엔트리포인트 실행부
################################################################################
load_config_from_google_sheet()

# 🟢 [핵심 패치] 프로그램 켜지자마자 실제 잔고부터 긁어와서 프로그램 눈을 뜨게 만듦
# 1. 시작 시 최초 1회 무조건 동기화 실행
sync_initial_balance_on_start()

# 2. 기존 백그라운드 쓰레드들 기동
threading.Thread(target=telegram_bot_loop, daemon=True).start()
# ai 오전 7시 가동.
#threading.Thread(target=daily_scheduler_loop, daemon=True).start()

# 🟢 [추가] 실시간 잔고 동기화 모니터링 쓰레드 가동!
threading.Thread(target=balance_monitor_loop, daemon=True).start()
# 분리 설계된 자동화 루프를 다른 루프들과 동일 레벨(메인 스레드 점유 방식)에서 동시 가동 시작
# 3. 메인 매매 코어 루프 시작
trading_core_loop()