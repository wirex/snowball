# -*- coding: utf-8 -*-
# server.py
#
VERSION = "v24.0.3 - KO/USA Simple Quant version"
import os
import sys
import time
import json
import requests
import threading
import sqlite3
import gspread
import re
import traceback# -*- coding: utf-8 -*-

import datetime as dt_module
from datetime import datetime, time, timedelta, timezone

import numpy as np
import pandas as pd
from freezegun import freeze_time
from scipy.stats import linregress
from scipy import stats
from google.oauth2.service_account import Credentials
from google import genai

# dt 별칭이 기존 코드에서 쓰였을 경우 대비
dt = dt_module

# ✅ 수정된 안전한 import 구문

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
# 디버깅/테스트용 (True면 장외·주말에도 강제 실행)
FORCE_RUN_OUTSIDE_MARKET = False   # ← 실전용 (False)
# FORCE_RUN_OUTSIDE_MARKET = True   # ← 테스트용 (True) 

TODAY_TRADE_COUNT = 0   # 당일 실행된 매매 횟수 카운터
#--------------------------------------------------------------------
KOR_LEV = "069500"              # 매매 타겟: KODEX 200 
KOR_INV = "114800"              # 매매 타겟: KODEX 인버스
#--------------------------------------------------------------------
# --- 미국 ---
# USA_LEV = "SOXL"
# USA_INV = "SOXS"
USA_LEV = "TQQQ"
USA_INV = "SQQQ"


CURRENT_MODE = "KOR"   # "KOR" | "USA" | "WAIT"
CURRENT_LEV = KOR_LEV
CURRENT_INV = KOR_INV

USA_PRICE_BUFFER = {USA_LEV: [], USA_INV: []}
MAX_BUFFER_LEN = 60

#--------------------------------------------------------------------
COL_DECI = (15)
COL_SUMM = (16)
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
# 💡 [여기에 추가] 당일 누적 수익률 전역 변수
TODAY_NET_RETURN = 0.0
TODAY_TOTAL_LOSS_COUNT = 0

# 현재 보유 방향
CURRENT_POSITION = "NEUTRAL"      # NONE / LEV / INV

#--------------------------------------------------------------------
# AI 분석 완료 신호를 전달할 이벤트 객체
ai_analysis_event = threading.Event()
#
def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f: return json.load(f)
    raise FileNotFoundError("❌ config.json을 찾을 수 없습니다.")

CONFIG = load_config()
#################################################################################
# --- [🔄 실시간 매매 알고리즘 매개변수 (구글 시트 CONFIG 탭에서 연동)] ---
# 순서는 전혀 의미가 없음.
LIVE_CONFIG = {

    # "":0,
    # "":0,

    # 3종.. 손실 로스 하는 파라메터들..
    # "TARGET_PROFIT_PERCENT": 10.0,
    "":0,
    #
    # "TRAILING_START_PERCENT": 1.0,   # 트레일링 스탑 발동 기준 수익률 (%)
    # "TRAILING_STOP_PERCENT": 0.5,    # 고점 대비 허용할 하락 폭 (%)
    "":0,
    "":0,
    "HARD_STOP_PERCENT": 1.0,       # 진입가 대비 무조건 청산할 하드 손절 라인 (%)
        
    # "":0,
    # "":0,
    # "":0,

    # "SUPPORT_PCT":0, 
    # "RESISTANCE_PCT":0,
    "":0,
    "":0,

    # "BUY_SLOPE_THRESHOLD": 0.14,
    # "SELL_SLOPE_THRESHOLD": -0.08,
    "":0,
    "":0,

    "DECISION": "",
    "SUMMARY": "", 
    "CURRENT_POSITION":"NEUTRAL",
    #
}

BASELINE_CONFIG = {}
        
BALANCE_CACHE = {
    "timestamp": 0,
    "total_eval": 0,
    "cash": 0,
    "holdings": {}
}

def log_to_all(column, log_msgs):
    # 입력값이 리스트나 튜플인 경우 하나로 합치고, 단일 문자열이면 그대로 사용
    if isinstance(log_msgs, (list, tuple)):
        combined_msg = "\n".join(str(m) for m in log_msgs if m)
    else:
        combined_msg = str(log_msgs)

    if not combined_msg:
        return

    # 통합 메시지 1회 발송
    send_telegram_message(combined_msg)
    log_to_file(combined_msg)
    log_to_sheet_col(column, combined_msg)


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
                    state["TODAY_TRADE_COUNT"] = 0
                    state["TODAY_LOSS_COUNT"] = 0
                    state["TODAY_TOTAL_LOSS_COUNT"] = 0
                    state["TRADING_SHUTDOWN_TODAY"] = False
                    state["TODAY_NET_RETURN"] = 0.0
                    state["ENTRY_COUNT"] = {}
                    state["PEAK_RETURN"] = {}

                return state
        except: pass
    return default_state



import datetime as dt_module

def is_us_market_open():
    """
    미국 정규장 운영 시간 여부 확인 (서머타임 기준)
    - 운영시간: 한국시간 밤 22:30 ~ 다음날 오전 05:00
    """
    now = datetime.now()
    current_time = now.time()
    
    # dt_module.time 을 사용하여 time 모듈과의 충돌 방지
    night_start = dt_module.time(22, 30)
    morning_end = dt_module.time(5, 0)
    
    if current_time >= night_start or current_time < morning_end:
        return True
    return False

# ==============================================================================
def save_trading_state(state_data):
    """로컬에 감시용 상태 변수 실시간 저장"""
    try:
        with open(STATE_PATH, 'w', encoding='utf-8') as f:
            json.dump(state_data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        log_to_file(f"❌ [상태 파일 저장 실패]: {e}")

# =============================================================================
def check_and_reset_daily_state():
    """날짜 변경 시 당일 매매/손절 카운트 및 셧다운 플래그 일괄 초기화"""
    # 💡 전역 변수 목록에 TODAY_TRADE_COUNT와 TODAY_NET_RETURN을 함께 선언합니다.
    global TODAY_TRADE_COUNT, TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT
    global TRADING_SHUTDOWN_TODAY, trading_shutdown_flag
    global TODAY_NET_RETURN  # 💡 [추가] 당일 누적 수익률 전역 변수

    state = load_trading_state()
    current_date = datetime.now().strftime("%Y-%m-%d")

    # 저장된 날짜와 오늘 날짜가 다른 경우 (새로운 날 시작)
    if state.get("LAST_TRADING_DATE") != current_date:
        log_to_file(f"🌅 [일일 상태 초기화] 날짜 변경 감지 ({state.get('LAST_TRADING_DATE')} -> {current_date})")

        # 1. 전역 변수 리셋
        TODAY_TRADE_COUNT = 0
        TODAY_LOSS_COUNT = 0
        TODAY_TOTAL_LOSS_COUNT = 0
        TRADING_SHUTDOWN_TODAY = False
        trading_shutdown_flag = False
        TODAY_NET_RETURN = 0.0  # 💡 [추가] 당일 누적 수익률 0.0으로 초기화

        # 2. 상태 파일 데이터 업데이트 및 저장
        state["LAST_TRADING_DATE"] = current_date
        state["TODAY_TRADE_COUNT"] = 0  # 파일 저장용 데이터도 리셋
        state["TODAY_LOSS_COUNT"] = 0
        state["TODAY_TOTAL_LOSS_COUNT"] = 0
        state["TRADING_SHUTDOWN_TODAY"] = False
        state["TODAY_NET_RETURN"] = 0.0  # 💡 [추가] 상태 파일(json)에도 0.0 반영
        state["ENTRY_COUNT"] = {}
        state["PEAK_RETURN"] = {}

        save_trading_state(state)
        # 💡 로그 메시지도 살짝 수정했습니다.
        log_to_all(COL_SUMM, f"🧹 [시스템] {current_date} 장 시작 전 당일 매매 횟수, 손절 상태 및 누적 손익 초기화 완료")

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
# ----------------------------------------------------
# 📊 [매매 일지 기록 함수 - 중복 체크 키 개선]
# ----------------------------------------------------
def log_to_sheet_col(col, trade_log_text):
    """
    📊 [구글 시트 TRADING 탭 실시간 매매 일지 기록 - 기존 2행 복사 후 새 행 추가 방식]
    - 기존 2행의 설정 값(B~N열 등)을 그대로 가져오되, O열 등 이전 로그는 초기화합니다.
    - A열(시간)과 지정한 열만 새로 업데이트하여 2행에 삽입합니다.
    """
    try:
        now_str = dt_module.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")

    # 열 번호 변환 (예: 'R' -> 18, 19 -> 19, 'O' -> 15)
    try:
        if isinstance(col, str) and col.strip().isalpha():
            col_str = col.strip().upper()
            c_idx = 0
            for char in col_str:
                c_idx = c_idx * 26 + (ord(char) - ord('A') + 1)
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

            # -------------------------------------------------------------
            # 🎯 기존 2행 데이터를 가져와서 복사
            # -------------------------------------------------------------
            try:
                existing_row_2 = sheet.row_values(2)
            except Exception:
                existing_row_2 = []

            max_len = max(target_col_idx, len(existing_row_2), 1)
            new_row_data = [""] * max_len

            # 1. 기존 2행 데이터 복사
            for idx, val in enumerate(existing_row_2):
                new_row_data[idx] = val


            # 🚨 2. [수정] O열(15번째 열) 및 로그성 메시지 열 초기화
            # O열 (인덱스 14 = 15번째 열)을 기본적으로 비워둡니다.
            O_COL_IDX = 15  # O열
            if len(new_row_data) >= O_COL_IDX:
                new_row_data[O_COL_IDX - 1] = ""

            # 3. A열(시간)과 이번에 지정한 target 열만 새 로그로 업데이트
            new_row_data[0] = str(time_stamp)

            # 💡 대괄호 대신 .get()을 사용하여 키가 없더라도 에러 없이 기본값을 사용하도록 방어합니다.
            new_row_data[1] = LIVE_CONFIG.get("MARKET_STATE", "RANGE") 
            new_row_data[2] = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")          

            # new_row_data[3] = LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 10.0)          
            # new_row_data[4] = LIVE_CONFIG.get("TRAILING_START_PERCENT", 1.0)          
            # new_row_data[5] = LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.5)          
            new_row_data[3] = 0  
            new_row_data[4] = 0
            new_row_data[5] = 0 

            new_row_data[6] = LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.0)    

            # 지정한 타겟 열에만 로그 메시지 입력
            new_row_data[target_col_idx - 1] = str(log_msg)

            # 4. 2행 위치에 새 줄 삽입
            sheet.insert_row(new_row_data, 2, value_input_option='USER_ENTERED')

        except Exception as err:
            if 'log_to_file' in globals():
                log_to_file(f"❌ [시트 스레드 에러]: {type(err).__name__} - {err}")

    t = threading.Thread(target=_worker, args=(now_str, c_idx, trade_log_text), daemon=True)
    t.start()
    return True

# ==============================================================================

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
    """국내/미국 시장가 주문 통합"""
    global TODAY_TRADE_COUNT, LAST_ORDER_TIMESTAMP

    if qty is None or int(qty) <= 0:
        return False
    qty = int(qty)

    # 당일 종료 시 신규 매수만 차단 (손절 매도는 허용)
    if side == "BUY" and TRADING_SHUTDOWN_TODAY:
        log_to_file(f"⛔ [당일 매매 종료] {TRADING_SHUTDOWN_TODAY} — BUY 거부")
        return False

    # 15:20 이후 국내 신규 매수 차단
    now_time = datetime.now().time()
    is_usa = ticker in (USA_LEV, USA_INV)
    if (
        side == "BUY"
        and not is_usa
        and now_time >= dtime(15, 20)
        and not FORCE_RUN_OUTSIDE_MARKET
    ):
        log_to_file(f"🚫 [주문 거부] 15:20 이후 국내 BUY 불가")
        return False

    max_day_tr = int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 300))
    if side == "BUY" and TODAY_TRADE_COUNT >= max_day_tr:
        log_to_file(f"⛔ [매매 중단] 당일 횟수 초과 {TODAY_TRADE_COUNT}/{max_day_tr}")
        return False

    tok = get_access_token()
    if not tok:
        log_to_file("❌ [주문 실패] 토큰 없음")
        return False

    TODAY_TRADE_COUNT += 1
    log_to_file(f"🌟 [매매 진행] 당일 매매 횟수: ({TODAY_TRADE_COUNT}/{max_day_tr}회)")

    try:
        if not is_usa:
            # ---------- 국내 ----------
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
            tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"
            data = {
                "CANO": CONFIG.get("CANO"),
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "PDNO": ticker,
                "ORD_DVSN": "01",
                "ORD_QTY": str(qty),
                "ORD_UNPR": "0",
            }
        else:
            # ---------- 미국 ----------
            url = (
                f"{CONFIG['URL_BASE']}"
                f"/uapi/overseas-stock/v1/trading/order"
            )

            # SOXL / SOXS = AMEX
            # TQQQ / SQQQ = NASD
            # if ticker in (USA_LEV, USA_INV):
            #     ovrs_excg_cd = "AMEX"
            # else:
            #     ovrs_excg_cd = "NASD"

            if ticker in ("SOXL", "SOXS"):
                ovrs_excg_cd = "AMEX"
            else:
                ovrs_excg_cd = "NASD"

            tr_id = (
                "TTTT1002U"
                if side == "BUY"
                else "TTTT1006U"
            )

            # --------------------------------------------
            # 미국 장중 주문
            # 시장가 대신 현재가 기반 지정가 주문
            # --------------------------------------------
            order_price = fetch_current_price_usa(ticker)

            if not order_price:
                log_to_file(
                    f"❌ [USA 주문 실패] 현재가 조회 실패: {ticker}"
                )
                TODAY_TRADE_COUNT = max(
                    0, TODAY_TRADE_COUNT - 1
                )
                return False

            try:
                order_price = float(order_price)
            except (ValueError, TypeError):
                log_to_file(
                    f"❌ [USA 주문 실패] 현재가 오류: "
                    f"{ticker} / {order_price!r}"
                )
                TODAY_TRADE_COUNT = max(
                    0, TODAY_TRADE_COUNT - 1
                )
                return False

            if order_price <= 0:
                log_to_file(
                    f"❌ [USA 주문 실패] 현재가 <= 0: "
                    f"{ticker} / {order_price}"
                )
                TODAY_TRADE_COUNT = max(
                    0, TODAY_TRADE_COUNT - 1
                )
                return False

            data = {
                "CANO": CONFIG.get("CANO"),
                "ACNT_PRDT_CD": CONFIG.get(
                    "ACNT_CD",
                    "01"
                ),

                # ★ SOXL / SOXS는 AMEX
                "OVRS_EXCG_CD": ovrs_excg_cd,

                "PDNO": ticker,
                "ORD_QTY": str(qty),

                # ★ 0을 보내면 안 됨
                "OVRS_ORD_UNPR": f"{order_price:.2f}",

                "ORD_SVR_DVSN_CD": "0",

                # ★ 미국 일반 지정가
                "ORD_DVSN": "00",
            }

            log_to_file(
                f"🇺🇸 [USA 주문] "
                f"{side} {ticker} {qty}주 "
                f"| {ovrs_excg_cd} "
                f"| ${order_price:.4f}"
            )
        ########################################################################
        headers = {
            "content-type": "application/json",
            "authorization": f"Bearer {tok}",
            "appkey": CONFIG["APP_KEY"],
            "appsecret": CONFIG["APP_SECRET"],
            "tr_id": tr_id,
            "custtype": "P",
        }
        res = requests.post(url, headers=headers, json=data, timeout=10)
        res_json = res.json() if res.text else {}

        if res_json.get("rt_cd") == "0":
            LAST_ORDER_TIMESTAMP = time.time()
            LIVE_CONFIG["LAST_ORDER_TIME"] = LAST_ORDER_TIMESTAMP
            if side == "BUY":
                if ticker in (KOR_LEV, USA_LEV):
                    LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH"
                elif ticker in (KOR_INV, USA_INV):
                    LIVE_CONFIG["CURRENT_POSITION"] = "BEARISH"
            else:
                LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"

            name = (
                "레버리지" if ticker == KOR_LEV else
                "인버스" if ticker == KOR_INV else
                "USA 레버리지" if ticker == USA_LEV else
                "USA 인버스" if ticker == USA_INV else ticker
            )

            # 하드코딩된 "SOXL" 대신 실제 주문 대상 종목 변수인 ticker(또나 pname) 사용
            side_kor = "🟢▶️ 매수" if side == "BUY" else "🔴◀️ 매도"
            log_to_all(COL_SUMM, f"{side_kor} : {ticker}({qty}주)")
            log_to_file(
                f"✅ 주문 성공 ({side}) | {TODAY_TRADE_COUNT}/{max_day_tr} | "
                f"포지션: {LIVE_CONFIG.get('CURRENT_POSITION')}"
            )
            return True

        log_to_file(f"❌ 주문 실패: {res_json.get('msg_cd')} {res_json.get('msg1')}")
        TODAY_TRADE_COUNT = max(0, TODAY_TRADE_COUNT - 1)
        return False

    except Exception as e:
        log_to_file(f"❌ [주문 예외]: {e}")
        TODAY_TRADE_COUNT = max(0, TODAY_TRADE_COUNT - 1)
        return False



def execute_decision(signal):
    """
    evaluate_strategy에서 전달받은 최종 신호(BULLISH / BEARISH / NEUTRAL)에 따라
    포지션 스위칭, 중복 매수 방지, 청산 및 주문을 실행합니다.
    """
    mode = LIVE_CONFIG.get("CURRENT_MODE", "USA")
    
    # 1. 모드별 종목 지정
    if mode == "USA":
        target_lev = LIVE_CONFIG.get("USA_LEV", "TQQQ")
        target_inv = LIVE_CONFIG.get("USA_INV", "SQQQ")
    else:
        target_lev = LIVE_CONFIG.get("KOR_LEV", "122630")
        target_inv = LIVE_CONFIG.get("KOR_INV", "252670")

    # 2. 현재 계좌 잔고 및 예수금 조회 (mode 전달)
    total_eval, cash, holdings = account_balance(mode=mode, force=True)

    # 🚨 [디버깅] 증권사 API가 실제로 넘겨주는 holdings 원본 구조 확인용 로그
    log_to_file(f"🔍 [RAW 잔고 데이터]: {holdings}")

    # -------------------------------------------------------------------------
    # A. 종목명 포맷(.US 등) 및 List/Dict 구조 완벽 대응 수량 조회 함수
    # -------------------------------------------------------------------------
    def get_qty(symbol, holdings_data):
        if not holdings_data:
            return 0
        
        target = str(symbol).upper().strip()

        def extract_qty(d):
            if isinstance(d, dict):
                return int(d.get("qty") or d.get("hldg_qty") or d.get("ord_psbl_qty") or 0)
            try:
                return int(d or 0)
            except (ValueError, TypeError):
                return 0

        if isinstance(holdings_data, dict):
            for k, v in holdings_data.items():
                k_str = str(k).upper().strip()
                k_clean = k_str.split('.')[0]
                
                if target == k_clean or target in k_str:
                    return extract_qty(v)

        elif isinstance(holdings_data, list):
            for item in holdings_data:
                if isinstance(item, dict):
                    raw_code = str(
                        item.get("symbol") or item.get("code") or 
                        item.get("pdno") or item.get("symb") or ""
                    ).upper().strip()
                    code_clean = raw_code.split('.')[0]
                    
                    if target == code_clean or target in raw_code:
                        return extract_qty(item)

        return 0

    # 💡 [핵심] 수량 변수 선언 (calculate_buy_qty보다 먼저 선언)
    lev_qty = get_qty(target_lev, holdings)
    inv_qty = get_qty(target_inv, holdings)

    log_to_file(f"📊 [{mode} 잔고판단] {target_lev}: {lev_qty}주 | {target_inv}: {inv_qty}주 | 예수금: ${cash:,.2f}")

    # -------------------------------------------------------------------------
    # B. 💰 매수 수량 자동 계산 함수 (현재가 대비 예수금 기준)
    # -------------------------------------------------------------------------
    def calculate_buy_qty(target_symbol, current_cash, sold_estimated_val=0.0):
        """
        미국/국내 매수 수량 계산

        기존 호출부 변경 없이 사용 가능.
        USA:
            TQQQ / SQQQ -> NASD
            SOXL / SOXS -> AMEX

        가격 조회 실패 또는 예산 부족 시 0주 반환.
        """

        target_symbol = str(target_symbol).upper().strip()

        price = 0.0
        exchange = None

        # ============================================================
        # 1. 거래소 결정
        # ============================================================
        if target_symbol in ("SOXL", "SOXS"):
            exchange = "AMEX"
        elif target_symbol in ("TQQQ", "SQQQ"):
            exchange = "NASD"

        # ============================================================
        # 2. holdings에 현재가가 있으면 우선 사용
        # ============================================================
        if isinstance(holdings, dict) and target_symbol in holdings:

            try:
                h = holdings[target_symbol]

                price = float(
                    h.get("current_price")
                    or h.get("cprice")
                    or 0
                )

                # 잔고 데이터에 거래소가 있으면 활용
                if not exchange:
                    exchange = h.get("exchange")

            except (ValueError, TypeError):
                price = 0.0

        # ============================================================
        # 3. USA 현재가 API
        # ============================================================
        if price <= 0 and mode == "USA":

            try:
                tok = get_access_token()

                if not tok:
                    log_to_file(
                        f"⚠️ [{target_symbol}] 액세스 토큰 없음"
                    )
                else:

                    url = (
                        f"{CONFIG['URL_BASE']}"
                        f"/uapi/overseas-price/v1/quoting/price"
                    )

                    headers = {
                        "content-type": "application/json",
                        "authorization": f"Bearer {tok}",
                        "appkey": CONFIG["APP_KEY"],
                        "appsecret": CONFIG["APP_SECRET"],
                        "tr_id": "HHDFS00000300",
                    }

                    # 거래소가 이미 결정되어 있으면 1개만 조회
                    if exchange:
                        exchanges = [exchange]
                    else:
                        exchanges = ["NASD", "AMEX"]

                    for excd in exchanges:

                        params = {
                            "AUTH": "",
                            "EXCD": excd,
                            "SYMB": target_symbol,
                        }

                        r = requests.get(
                            url,
                            headers=headers,
                            params=params,
                            timeout=5,
                        )

                        if r.status_code != 200:
                            continue

                        data = r.json()

                        if data.get("rt_cd") != "0":
                            continue

                        out = data.get("output", {})

                        # 현재가
                        fetched = float(
                            out.get("last")
                            or out.get("last_pric")
                            or out.get("now_pric2")
                            or out.get("papr")
                            or out.get("base")
                            or 0
                        )

                        if fetched > 0:
                            price = fetched
                            exchange = excd

                            log_to_file(
                                f"💵 [USA 현재가] "
                                f"{target_symbol} | "
                                f"{excd} | "
                                f"${price:.4f}"
                            )

                            break

            except Exception as e:
                log_to_file(
                    f"⚠️ [{target_symbol}] "
                    f"현재가 API 호출 예외: {e}"
                )

        # ============================================================
        # 4. 예산 결정
        # ============================================================
        try:
            current_cash = float(current_cash or 0)
        except (ValueError, TypeError):
            current_cash = 0.0

        try:
            sold_estimated_val = float(
                sold_estimated_val or 0
            )
        except (ValueError, TypeError):
            sold_estimated_val = 0.0

        budget = max(
            0.0,
            current_cash,
            sold_estimated_val
        )

        # ============================================================
        # 5. 가격 조회 실패
        # ============================================================
        if price <= 0:

            log_to_file(
                f"❌ [매수수량 계산 실패] "
                f"{target_symbol} 현재가 조회 실패 "
                f"| 거래소={exchange}"
            )

            # 절대로 임의로 1주 주문하지 않음
            return 0

        # ============================================================
        # 6. 예산 없음
        # ============================================================
        if budget <= 0:

            log_to_file(
                f"❌ [매수수량 계산] "
                f"{target_symbol} 사용 가능 예산 없음 "
                f"| cash=${current_cash:.2f} "
                f"| 매도추정=${sold_estimated_val:.2f}"
            )

            return 0

        # ============================================================
        # 7. 수수료/가격 변동 대비 98%만 사용
        # ============================================================
        usable_budget = budget * 0.98

        calc_qty = int(
            usable_budget // price
        )

        # ============================================================
        # 8. 1주도 살 수 없는 경우
        # ============================================================
        if calc_qty <= 0:

            log_to_file(
                f"❌ [매수수량 부족] "
                f"{target_symbol} "
                f"| 예산=${budget:.2f} "
                f"| 현재가=${price:.4f}"
            )

            return 0

        final_qty = calc_qty

        log_to_file(
            f"💡 [수량 산출] "
            f"{target_symbol} | "
            f"{exchange or '-'} | "
            f"예산=${budget:,.2f} | "
            f"현재가=${price:,.4f} | "
            f"사용예산=${usable_budget:,.2f} | "
            f"수량={final_qty}주"
        )

        return final_qty
    # =========================================================================
    # 1) NEUTRAL (청산 신호)
    # =========================================================================
    if signal == "NEUTRAL":
        if lev_qty > 0:
            log_to_all(COL_SUMM, f"🧹 [{mode}] NEUTRAL 전환: {target_lev} {lev_qty}주 전량 매도")
            execute_order(target_lev, "SELL", lev_qty)
        if inv_qty > 0:
            log_to_all(COL_SUMM, f"🧹 [{mode}] NEUTRAL 전환: {target_inv} {inv_qty}주 전량 매도")
            execute_order(target_inv, "SELL", inv_qty)
        return

    # =========================================================================
    # 2) BULLISH (상승 신호 -> 레버리지 매수 / SQQQ 보유 시 스위칭)
    # =========================================================================
    elif signal == "BULLISH":
        if lev_qty > 0:
            log_to_file(f"ℹ️ [{mode}] 이미 {target_lev} ({lev_qty}주) 보유 중입니다. 매수 스킵.")
            return

        sold_val = 0.0
        if inv_qty > 0:
            inv_price = float(holdings.get(target_inv, {}).get("current_price", 0)) if isinstance(holdings, dict) else 0
            sold_val = inv_qty * inv_price

            log_to_all(COL_SUMM, f"🔄 [{mode} 스위칭] {target_inv} {inv_qty}주 전량 매도 후 {target_lev} 진입")
            old_cash = cash
            if execute_order(target_inv, "SELL", inv_qty):
                total_eval, cash, holdings = wait_for_cash(old_cash)
            else:
                log_to_file(f"❌ [{mode} 스위칭 실패] {target_inv} 매도 실패로 신규 진입 중단")
                return

        buy_qty = calculate_buy_qty(target_lev, cash, sold_estimated_val=sold_val)
        log_to_all(COL_SUMM, f"🟢▶️ 매수 : {target_lev}({buy_qty}주)")
        execute_order(target_lev, "BUY", buy_qty)

    # =========================================================================
    # 3) BEARISH (하락 신호 -> 인버스 매수 / TQQQ 보유 시 스위칭)
    # =========================================================================
    elif signal == "BEARISH":
        if inv_qty > 0:
            log_to_file(f"ℹ️ [{mode}] 이미 {target_inv} ({inv_qty}주) 보유 중입니다. 매수 스킵.")
            return

        sold_val = 0.0
        if lev_qty > 0:
            lev_price = float(holdings.get(target_lev, {}).get("current_price", 0)) if isinstance(holdings, dict) else 0
            sold_val = lev_qty * lev_price

            log_to_all(COL_SUMM, f"🔄 [{mode} 스위칭] {target_lev} {lev_qty}주 전량 매도 후 {target_inv} 진입")
            old_cash = cash
            if execute_order(target_lev, "SELL", lev_qty):
                total_eval, cash, holdings = wait_for_cash(old_cash)
            else:
                log_to_file(f"❌ [{mode} 스위칭 실패] {target_lev} 매도 실패로 신규 진입 중단")
                return

        buy_qty = calculate_buy_qty(target_inv, cash, sold_estimated_val=sold_val)
        log_to_all(COL_SUMM, f"🟢▶️ 매수 : {target_inv}({buy_qty}주)")
        execute_order(target_inv, "BUY", buy_qty)

# ==============================================================================
# 🤖 실시간 분봉 동기화 및 메인 워커 루프
# Thread 1: 1분 주기 주가 데이터 수집 & 정량 분석 워커 스레드
# ==============================================================================
# =============================================================================
# 1. 📊 장세 감지 및 기술적 지표 계산 함수
# =============================================================================
# =============================================================================

def update_hybrid_market_mode():
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV
    t = datetime.now().strftime("%H%M")

    if "0900" <= t <= "1530":
        if CURRENT_MODE != "KOR":
            CURRENT_MODE = "KOR"
            CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV
            log_to_file("🔄 [모드] KOR (KODEX200 / 인버스)")
    elif ("1600" <= t <= "2359") or ("0000" <= t < "0700"):
        if CURRENT_MODE != "USA":
            CURRENT_MODE = "USA"
            CURRENT_LEV, CURRENT_INV = USA_LEV, USA_INV
            log_to_file("🔄 [모드] USA (미국 러버리지 / 인버스)")
    else:
        if CURRENT_MODE != "WAIT":
            CURRENT_MODE = "WAIT"
            log_to_file("⏳ [모드] WAIT 장외 대기")

def fetch_current_price_usa(ticker):
    tok = get_access_token()
    if not tok:
        return None
    url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/price"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appkey": CONFIG["APP_KEY"],
        "appsecret": CONFIG["APP_SECRET"],
        "tr_id": "HHDFS00000300",
        "custtype": "P",
    }
    # SOXL/SOXS: 실제 계좌 기준 EXCD 확인 (NAS / AMS 등)
    # params = {"AUTH": "", "EXCD": "AMS", "SYMB": ticker}
    # TQQQ/SQQQ : 실제 계좌 기준 EXCD 확인 (NAS / AMS 등)
    # params = {"AUTH": "", "EXCD": "NAS", "SYMB": ticker}
    
    # 대소문자 및 공백 정돈
    ticker_clean = str(ticker).upper().strip()

    # 종목군에 따른 거래소 구분
    if ticker_clean in ["SOXL", "SOXS"]:
        excd = "AMS"
    else:
        excd = "NAS"  # 그 외 기본 거래소 설정

    params = {
        "AUTH": "", 
        "EXCD": excd, 
        "SYMB": ticker_clean
    }
    
    try:
        res = requests.get(url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") == "0":
            return float(res.get("output", {}).get("last") or 0)
        log_to_file(f"⚠️ [USA 현재가] {ticker}: {res.get('msg1')}")
    except Exception as e:
        log_to_file(f"❌ [USA 현재가] {ticker}: {e}")
    return None

def update_usa_virtual_dataframe(ticker):
    """미국 현재가 → 1분 단위 가상 분봉 DF"""
    try:
        price = fetch_current_price_usa(ticker)

        if not price or price <= 0:
            log_to_file(f"⚠️ [USA 시세 조회 실패] {ticker}: 현재가 없음")
            return None

        USA_PRICE_BUFFER.setdefault(ticker, [])

        now = datetime.now()
        minute_key = now.strftime("%Y%m%d%H%M")

        # 같은 1분에는 중복 저장하지 않음
        if USA_PRICE_BUFFER[ticker]:
            last = USA_PRICE_BUFFER[ticker][-1]
            last_key = (
                last["stck_bsop_date"]
                + last["stck_cntg_hour"][:4]
            )

            if last_key == minute_key:
                return pd.DataFrame(USA_PRICE_BUFFER[ticker])

        USA_PRICE_BUFFER[ticker].append({
            "stck_bsop_date": now.strftime("%Y%m%d"),
            "stck_cntg_hour": now.strftime("%H%M00"),
            "stck_prpr": float(price),
        })

        if len(USA_PRICE_BUFFER[ticker]) > MAX_BUFFER_LEN:
            USA_PRICE_BUFFER[ticker].pop(0)

        return pd.DataFrame(USA_PRICE_BUFFER[ticker])

    except Exception as e:
        log_to_file(f"❌ [update_usa_virtual_dataframe 에러] {ticker}: {e}")
        
        return pd.DataFrame()

# =============================================================================
# 2. 🎛️ 6단계 장세별 퀀트 분석 엔진
# =============================================================================


def master_quant_engine(df: pd.DataFrame) -> dict:
    """
    단순 엔진:
      - 최근 3개 분봉 종가 연속 상승 → BULLISH
      - 최근 3개 분봉 종가 연속 하락 → BEARISH
      - 그 외 → NEUTRAL
    MA / ATR / Slope / R2 / 장세 분류 사용 안 함.
    """
    empty_result = {
        "MARKET_STATE": "SIMPLE",
        "TREND_DIRECTION": "NEUTRAL",
        # "IS_LOWEST_ZONE": False,
        # "IS_HIGHEST_ZONE": False,
        "REASON": "데이터 부족 또는 가격 컬럼 없음",
    }

    if df is None or len(df) < 3:
        log_to_all(COL_SUMM, "⚠️ [QUANT ENGINE] 분봉 3개 미만 — 관망")
        return empty_result

    price_cols = ["stck_prpr", "close", "Close", "종가"]
    close_col = next((c for c in price_cols if c in df.columns), None)
    if close_col is None:
        log_to_all(COL_SUMM, f"⚠️ [QUANT ENGINE] 가격 컬럼 없음: {list(df.columns)}")
        return empty_result

    closes = pd.to_numeric(df[close_col], errors="coerce").dropna()
    if len(closes) < 3:
        return {**empty_result, "REASON": "유효 종가 3개 미만"}

    c1 = float(closes.iloc[-1])  # 가장 최근
    c2 = float(closes.iloc[-2])
    c3 = float(closes.iloc[-3])

    # --- 3봉 연속 규칙 ---
    if c1 > c2 > c3:
        signal = "BULLISH"
        reason = f"3분봉 연속 상승 ({c3:,.4f} → {c2:,.4f} → {c1:,.4f})"
    elif c1 < c2 < c3:
        signal = "BEARISH"
        reason = f"3분봉 연속 하락 ({c3:,.4f} → {c2:,.4f} → {c1:,.4f})"
    else:
        signal = "NEUTRAL"
        reason = f"3분봉 비연속 (관망) ({c3:,.4f} / {c2:,.4f} / {c1:,.4f})"

    # 트레일/하드스탑 수치만 반영 (장세 분기 없음)
    # market_state = detect_market_state(df)
    LIVE_CONFIG["MARKET_STATE"] = "SIMPLE"
    # LIVE_CONFIG["TRAILING_START_PERCENT"] = market_state["trail_start"]
    # LIVE_CONFIG["TRAILING_STOP_PERCENT"] = market_state["trail_stop"]
    # LIVE_CONFIG["HARD_STOP_PERCENT"] = abs(market_state["hard_stop"])

    log_to_all(
        COL_SUMM,
        f"📊 [SIMPLE QUANT]\n"
        f"  ├ 신호: {signal}\n"
        f"  ├ 3봉: {c3:,.4f} → {c2:,.4f} → {c1:,.4f}\n"
        f"  └ 사유: {reason}"
    )

    return {
        "MARKET_STATE": "SIMPLE",
        "TREND_DIRECTION": signal,
        # "IS_LOWEST_ZONE": False,
        # "IS_HIGHEST_ZONE": False,
        "REASON": reason,
    }

# =============================================================================

# -----------------------------------------------------------------
# 💡 미선언 함수 대비 자체 폴백(Fallback) 지지선/저항선 계산 함수
# -----------------------------------------------------------------
# -----------------------------------------------------------------
# 1. 시간 및 장세 상태 가드 체크
# -----------------------------------------------------------------
def check_market_time_guards_kor(now, is_initialized_today, df_lev, df_inv):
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
        log_to_file("🌙 장외 시간 - 대기중(data_thread)")
        return "SLEEP_5M", False, df_lev, df_inv

    # 장 초반 가드 (09:00 ~ 09:05)
    # is_early_guard = dtime(9, 0) <= current_time < dtime(9, 5)
    # if is_early_guard:
    #     log_to_file("⏱️ [장 초반] 시세 수집 중 — STRONG_UP+BULLISH 만 진입 허용 (그 외 09:05 이후)")

    return "PROCEED", is_initialized_today, df_lev, df_inv
# -----------------------------------------------------------------
# 2. 장 마감 청산 타임가드
# -----------------------------------------------------------------
def check_market_closing_clear(current_time_str, is_market_closing_cleared):
    """
    장 마감 전 강제 포지션 전량 청산 (KOR / USA 하이브리드 지원)
    - /stop 시에는 동작 안 함
    """
    if not IS_ENGINE_RUNNING or is_market_closing_cleared:
        return is_market_closing_cleared

    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")

    # 🌐 1. 거래 모드(KOR/USA)에 따른 장 마감 시간 및 대상 종목 설정
    if mode == "USA":
        # 🇺🇸 미국장 (KST 한국시간 기준, 장 마감 10분 전부터 청산 시작)
        # 서머타임(3~11월): 04:50 ~ 05:00 KST / 표준시(11~3월): 05:50 ~ 06:00 KST
        # ※ current_time_str이 미국 현지시간(EST)이면 start_time="1550", end_time="1600"으로 설정
        is_summer_time = LIVE_CONFIG.get("IS_SUMMER_TIME", True)
        start_time = "0450" if is_summer_time else "0550"
        end_time = "0500" if is_summer_time else "0600"
        
        target_tickers = [USA_LEV, USA_INV]  # 예: SOXL, SOXS
    else:
        # 🇰🇷 한국장 (15:20 ~ 15:30 KST)
        start_time = "1520"
        end_time = "1530"
        
        target_tickers = [KOR_LEV, KOR_INV]  # 예: KODEX 레버리지, KODEX 인버스

    # ⏱️ 2. 지정된 장 마감 청산 시간 구간에 진입했는지 확인
    if start_time <= current_time_str < end_time:
        total_eval, cash, holdings = account_balance(force=True)
        
        # 보유 잔고가 없으면 이미 청산된 것으로 처리
        if not holdings:
            return True

        log_msg = f"⏱️ [{mode} 장 마감 타임가드] {start_time}~{end_time} 구간 진입 -> 보유 포지션 전량 청산 시작"
        log_to_all(COL_SUMM, log_msg)

        cleared_any = False

        # 🧹 3. 대상 종목 탐색 및 무조건 전량 매도 실행
        for target_ticker in target_tickers:
            target_clean = str(target_ticker).upper().strip()

            # holdings에서 대소문자/공백 무시하고 키 찾기
            found_key = None
            for k in holdings.keys():
                if str(k).upper().strip() == target_clean:
                    found_key = k
                    break

            if found_key:
                info = holdings[found_key]
                qty_to_sell = int(info.get("qty", 0) or 0)
                pname = info.get("pname", target_ticker)
                
                # 수익률 가져오기 (참고용 로그 출력)
                profit_rate = float(info.get("profit_rt", info.get("evlu_pfls_rt", 0.0)) or 0.0)

                if qty_to_sell > 0:
                    old_cash = cash
                    log_msg = f"🚨 [{mode} 장마감 강제매도] {pname}({target_ticker}) {qty_to_sell}주 전량 매도 실행 (현재 수익률: {profit_rate:.2f}%)"
                    log_to_all(COL_SUMM, log_msg)

                    if execute_order(target_ticker, "SELL", qty_to_sell):
                        total_eval, cash, holdings = wait_for_cash(old_cash)
                        cleared_any = True
                    else:
                        log_msg = f"❌ [{mode} 장마감 강제매도 실패] {pname}({target_ticker}) 매도 주문 오류"
                        log_to_all(COL_SUMM, log_msg)

        # 포지션 청산 시도가 성공했거나 잔고가 비었으면 True 리턴
        if cleared_any or not holdings:
            log_msg = f"✅ [{mode} 장 마감 타임가드] 모든 포지션 청산 완료"
            log_to_all(COL_SUMM, log_msg)
            return True

    return is_market_closing_cleared

# -----------------------------------------------------------------
# 4. 차트 패턴 & 지지선 기반 매매 스위칭 제어
# -----------------------------------------------------------------
# evaluate_strategy 호출 전 df_lev 전처리 코드 추가
def preprocess_df(df):
    df = df.copy()
    # 1. 한투 API 컬럼명을 표준 컬럼명으로 변경
    rename_map = {
        'stck_prpr': 'close',
        'stck_oprc': 'open',
        'stck_hgpr': 'high',
        'stck_lwpr': 'low',
        'cntg_vol': 'volume'
    }
    df.rename(columns=rename_map, inplace=True)
    
    # 2. 문자열(str) 형태의 수치 데이터를 float 타입으로 일괄 변환
    num_cols = ['close', 'open', 'high', 'low', 'volume']
    for col in num_cols:
        if col in df.columns:
            df[col] = df[col].astype(float)
            
    return df


def evaluate_strategy(df, market_state=None):
    """지지/저항/패턴 없음 — 3봉 신호만 주문"""
    # LIVE_CONFIG["IS_LOWEST_ZONE"] = False
    # LIVE_CONFIG["IS_HIGHEST_ZONE"] = False

    signal = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
    if signal not in ("BULLISH", "BEARISH"):
        log_to_file(f"ℹ️ [전략] 관망 (신호={signal}) mode={CURRENT_MODE}")
        return

    log_to_file(f"🔵 [전략] 진입 신호={signal} mode={CURRENT_MODE} lev={CURRENT_LEV}")
    execute_decision(signal)

# -----------------------------------------------------------------
# 4. 차트 & 프리 마켓 노티피케이션 발송
# -----------------------------------------------------------------
# 중복 발송 방지용 전역 변수
last_pre_market_notified_minute = -1

def check_and_send_pre_market_notification():
    """장 시작 5분 전부터 1분 간격(8:55~8:59)으로 알림을 보냅니다."""
    global last_pre_market_notified_minute
    
    now = datetime.now()
    
    # 주말(토:5, 일:6) 제외
    if now.weekday() >= 5:
        return

    # 오전 8시 55분 ~ 8시 59분 사이 체크
    if now.hour == 8 and 55 <= now.minute <= 59:
        if last_pre_market_notified_minute != now.minute:
            remaining_min = 60 - now.minute  # 55분 -> 5분 전, 59분 -> 1분 전
            now_str = now.strftime("%H:%M:%S")
            
            msg = f"⏰ [장 시작 알림] 장 개장 {remaining_min}분 전입니다! ({now_str})"
            
            # 1. 텔레그램 발송 (사용 중인 텔레그램 전송 함수명으로 확인 필요)
            try:
                log_to_all (COL_SUMM, msg)
            except Exception as e:
                log_to_file(f"❌ 텔레그램 알림 실패: {e}")

            # 2. 파일 로그 및 구글 시트 동기화
            log_msg = (f"📢 {msg}")
            log_to_all (COL_SUMM, log_msg)

            # 해당 '분' 발송 완료 처리 (1분에 1번만 발송)
            last_pre_market_notified_minute = now.minute

    # 장 시작 후(09:00) 초기화
    elif now.hour == 9 and now.minute == 0:
        last_pre_market_notified_minute = -1
        
# =============================================================================
def clean_market_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    데이터프레임 내 중복 컬럼 제거, 가격/거래량 컬럼의 숫자 형변환 및 NaN 제거
    """
    if df is None or df.empty:
        return df

    # 1. 중복 컬럼 이름 제거
    df = df.loc[:, ~df.columns.duplicated()].copy()

    # 2. 가격/거래량 컬럼 숫자 변환
    target_cols = [
        'close', 'Close', '종가', 'open', 'high', 'low',
        'stck_prpr', 'stck_oprc', 'stck_hgpr', 'stck_lwpr',
        'volume', 'cntg_vol', 'acml_vol'
    ]
    for col in target_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')

    # 3. 종가가 NaN인 행 제거
    close_col = next(
        (c for c in ['close', 'Close', '종가', 'stck_prpr'] if c in df.columns),
        None
    )
    if close_col:
        df = df.dropna(subset=[close_col]).reset_index(drop=True)

    return df



def check_market_close_clearing():
    """
    미국 정규장 마감(05:00) 직전(04:50~04:58) 보유 포지션 전량 청산 함수
    """
    mode = LIVE_CONFIG.get("CURRENT_MODE", "USA")
    if mode != "USA":
        return False  # 국내장의 경우 시간 조건 별도 설정 필요

    now = datetime.datetime.now()
    # 한국시간 기준 오전 04:50 ~ 04:59 사이 체크
    if now.hour == 4 and now.minute >= 50:
        log_to_all(COL_SUMM, f"⏰ [장 마감 임박] {now.strftime('%H:%M:%S')} - 정규장 마감 전 보유 포지션 강제 전량 청산을 진행합니다.")
        
        # 계좌 잔고 재조회
        total_eval, cash, holdings = account_balance(mode=mode, force=True)
        
        target_lev = LIVE_CONFIG.get("USA_LEV", "TQQQ")
        target_inv = LIVE_CONFIG.get("USA_INV", "SQQQ")
        
        # 보유 수량 확인용 helper
        def get_qty(symbol, holdings_data):
            if not holdings_data: return 0
            target = str(symbol).upper().strip()
            if isinstance(holdings_data, dict):
                for k, v in holdings_data.items():
                    if target in str(k).upper():
                        return int(v.get("qty") or v.get("hldg_qty") or 0) if isinstance(v, dict) else int(v or 0)
            elif isinstance(holdings_data, list):
                for item in holdings_data:
                    if isinstance(item, dict) and target in str(item.get("symbol") or item.get("code") or "").upper():
                        return int(item.get("qty") or item.get("hldg_qty") or 0)
            return 0

        lev_qty = get_qty(target_lev, holdings)
        inv_qty = get_qty(target_inv, holdings)

        # 레버리지/인버스 보유 시 전량 매도
        if lev_qty > 0:
            log_to_all(COL_SUMM, f"🧹 [장 마감 청산] {target_lev} {lev_qty}주 매도 주문 실행")
            execute_order(target_lev, "SELL", lev_qty)
        
        if inv_qty > 0:
            log_to_all(COL_SUMM, f"🧹 [장 마감 청산] {target_inv} {inv_qty}주 매도 주문 실행")
            execute_order(target_inv, "SELL", inv_qty)

        return True  # 장 마감 청산 수행됨

    return False
# =============================================================================
# 3. 🤖 메인 데이터 수집 & 6단계 스위칭 매매 스레드 (`data_thread`)
# =============================================================================
def data_thread():
    df_lev, df_inv = None, None
    log_to_file("🤖 [데이터 수집 & 스위칭 매매 엔진] 가동 시작")

    is_market_closing_cleared = False
    is_initialized_today = False

    def _merge_bars(df_old, df_new, label=""):
        if df_new is None or df_new.empty:
            return df_old
        df_new = df_new.loc[:, ~df_new.columns.duplicated()].copy().reset_index(drop=True)
        if "stck_prpr" not in df_new.columns and "close" not in df_new.columns:
            log_to_file(f"⚠️ [분봉 스킵:{label}] 가격 컬럼 없음: {list(df_new.columns)}")
            return df_old
        time_col = next(
            (c for c in ["stck_cntg_hour", "time", "datetime"] if c in df_new.columns),
            None,
        )
        if df_old is None or df_old.empty:
            return df_new
        df_old = df_old.loc[:, ~df_old.columns.duplicated()].copy().reset_index(drop=True)
        for c in df_new.columns:
            if c not in df_old.columns:
                df_old[c] = pd.NA
        for c in df_old.columns:
            if c not in df_new.columns:
                df_new[c] = pd.NA
        df_new = df_new[df_old.columns]
        merged = pd.concat([df_old, df_new], ignore_index=True)
        if time_col and time_col in merged.columns:
            merged = merged.drop_duplicates(subset=[time_col], keep="last")
        return merged.reset_index(drop=True)

    while True:
        try:
            now = datetime.now()
            check_and_reset_daily_state()
            update_hybrid_market_mode()

            # 현재 실행 모드 최신화
            mode = LIVE_CONFIG.get("CURRENT_MODE", "USA")

            # 1. USA 정규장 운영시간 외부 체크 (오전 5시 ~ 밤 10시 30분 장외 대기)
            if mode == "USA" and 'is_us_market_open' in globals() and not is_us_market_open():
                if not FORCE_RUN_OUTSIDE_MARKET:
                    log_to_file("🌙 [USA 장 마감] 현재 미국 정규장 운영 시간이 아닙니다. 대기 중...")
                    time.sleep(60)
                    continue

            # 2. 장 마감 직전(04:50 ~ 04:59) 자동 전량 청산 체크 (중복 호출 제거 및 1회 정리)
            if 'check_market_close_clearing' in globals() and check_market_close_clearing():
                time.sleep(10)
                continue

            # WAIT 모드 장외 대기
            if mode == "WAIT" and not FORCE_RUN_OUTSIDE_MARKET:
                log_to_file("⏳ [WAIT] 장외 대기")
                time.sleep(60)
                continue

            # KOR 장전 워밍업 / 장외 체크
            if mode == "KOR":
                status, is_init, df_lev, df_inv = check_market_time_guards_kor(
                    now, is_initialized_today, df_lev, df_inv
                )
                is_initialized_today = is_init
                if status == "WAIT":
                    time.sleep(30)
                    continue
                elif status == "SLEEP_5M":
                    time.sleep(300)
                    continue

            # 엔진 정지 및 당일 매매 종료 플래그 체크
            if not IS_ENGINE_RUNNING:
                log_to_file("⏸️ [ENGINE STOPPED] 매매 스킵")
                time.sleep(60)
                continue

            if TRADING_SHUTDOWN_TODAY:
                log_to_file(f"⛔ [당일 매매 종료] {TRADING_SHUTDOWN_TODAY}")
                time.sleep(60)
                continue

            try:
                load_setting_from_google_sheet_with_cooldown()
            except Exception:
                pass

            # 3. 분봉 수집 및 타겟 종목 지정
            if mode == "KOR":
                cur_lev, cur_inv = KOR_LEV, KOR_INV
                new_lev = fetch_minutes_only_from_kor(KOR_LEV)
                new_inv = fetch_minutes_only_from_kor(KOR_INV)
                df_lev = _merge_bars(df_lev, new_lev, "LEV")
                df_inv = _merge_bars(df_inv, new_inv, "INV")
                if df_lev is not None and not df_lev.empty:
                    df_lev = clean_market_dataframe(df_lev)
            else:
                # USA: 가상 1분봉 생성
                cur_lev, cur_inv = USA_LEV, USA_INV
                df_lev = update_usa_virtual_dataframe(USA_LEV)
                time.sleep(0.3)
                df_inv = update_usa_virtual_dataframe(USA_INV)

            # 장 마감 청산 함수 플래그 체크
            if IS_ENGINE_RUNNING and 'check_market_closing_clear' in globals():
                is_market_closing_cleared = check_market_closing_clear(
                    now.strftime("%H%M"), is_market_closing_cleared
                )

            # 데이터프레임 유효성 검증
            if df_lev is None or df_lev.empty or len(df_lev) < 3:
                log_to_file(f"⚠️ [분봉 부족] mode={mode} rows={0 if df_lev is None else len(df_lev)}")
                time.sleep(60)
                continue

            n = len(df_lev)
            has_price = ("stck_prpr" in df_lev.columns) or ("close" in df_lev.columns)
            log_to_file(
                f"📊 [{mode}] rows={n} has_price={has_price} LEV={cur_lev} INV={cur_inv}"
            )
            if not has_price:
                time.sleep(60)
                continue

            # 4. 단순 3봉 퀀트 엔진 실행 및 신호 업데이트
            quant_result = master_quant_engine(df_lev)
            log_to_all(COL_SUMM, f"🔍 [QUANT] {quant_result}")
            LIVE_CONFIG["MARKET_STATE"] = quant_result.get("MARKET_STATE", "SIMPLE")
            LIVE_CONFIG["TREND_DIRECTION"] = quant_result.get(
                "TREND_DIRECTION", "NEUTRAL"
            )

            # 5. 현재 모드에 맞춘 계좌 포지션 동기화 (💡 mode 전달 보강)
            try:
                now_ts = time.time()
                last_order_time = LIVE_CONFIG.get("LAST_ORDER_TIME", 0)
                if not FORCE_RUN_OUTSIDE_MARKET and (now_ts - last_order_time > 15):
                    # 💡 계좌 조회 시 mode=mode 전달 필수
                    _, _, holdings = account_balance(mode=mode, force=True)

                    def _get_qty(symbol):
                        clean_sym = str(symbol).upper().strip()
                        if isinstance(holdings, dict):
                            for k, v in holdings.items():
                                if str(k).upper().strip().split('.')[0] == clean_sym:
                                    return int(v.get("qty", 0) or v.get("hldg_qty", 0) or 0) if isinstance(v, dict) else int(v or 0)
                        return 0

                    lev_qty = _get_qty(cur_lev)
                    inv_qty = _get_qty(cur_inv)

                    if lev_qty > 0:
                        LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH"
                    elif inv_qty > 0:
                        LIVE_CONFIG["CURRENT_POSITION"] = "BEARISH"
                    else:
                        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
            except Exception as acc_e:
                log_to_file(f"⚠️ [계좌 동기화] {acc_e}")

            # 6. 최종 매매 전략 평가 및 주문 실행
            evaluate_strategy(df_lev)
            time.sleep(60)

        except Exception as e:
            log_to_file(f"❌ [data_thread 예외] {e}\n{traceback.format_exc()}")
            time.sleep(60)

# =====================================================================
# 🛡️ [통합] 초고속 실시간 익절/손절 & Zone 감시 엔진
# 모든 파는 동작은 이 함수로 한다.(SELL)
# =====================================================================

def run_stop_loss_engine(df_lev, df_inv):
    global TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT, TRADING_SHUTDOWN_TODAY
    global trading_shutdown_flag, LAST_SIGNAL_TIME, TODAY_NET_RETURN

    REENTRY_COOLDOWN_SEC = 300

    def _block_reentry():
        LIVE_CONFIG["REENTRY_BLOCK_UNTIL"] = time.time() + REENTRY_COOLDOWN_SEC
        LIVE_CONFIG["CURRENT_POSITION"] = "NEUTRAL"
        LIVE_CONFIG["QUANT_TREND_DIRECTION"] = "NEUTRAL"

    try:
        protect_until = float(LIVE_CONFIG.get("ENTRY_PROTECT_UNTIL", 0) or 0)
        if time.time() < protect_until:
            log_to_file(f"⏳ [진입 보호] {int(protect_until - time.time())}초 매도 보류")
            return

        try:
            total_eval, cash, holdings = account_balance(force=True)
        except Exception as e:
            log_to_file(f"❌ [잔고 조회 실패] {e}")
            return

        if TRADING_SHUTDOWN_TODAY and trading_shutdown_flag:
            send_telegram_message(f"🔔 당일 매매 종료: {TRADING_SHUTDOWN_TODAY}")
            trading_shutdown_flag = False
            return

        if not holdings:
            return

        state = load_trading_state()
        state_changed = False
        TODAY_LOSS_COUNT = state.get("TODAY_LOSS_COUNT", 0)
        TODAY_TOTAL_LOSS_COUNT = state.get("TODAY_TOTAL_LOSS_COUNT", 0)
        TRADING_SHUTDOWN_TODAY = state.get("TRADING_SHUTDOWN_TODAY", False)
        TODAY_NET_RETURN = state.get("TODAY_NET_RETURN", 0.0)
        state.setdefault("PEAK_RETURN", {})

        # 하드스탑만 (트레일/Zone 없음)
        for ticker in [CURRENT_LEV, CURRENT_INV]:
            if ticker not in holdings or holdings[ticker].get("qty", 0) <= 0:
                continue

            info = holdings[ticker]
            qty = info["qty"]
            pprice = float(info.get("avg_price") or 0)
            if pprice <= 0:
                continue

            df_target = df_lev if ticker == CURRENT_LEV else df_inv
            if df_target is not None and not df_target.empty and "stck_prpr" in df_target.columns:
                current_price = float(pd.to_numeric(df_target["stck_prpr"], errors="coerce").iloc[-1])
            else:
                current_price = float(info.get("cprice") or pprice)

            current_return = ((current_price - pprice) / pprice) * 100.0
            hard = -abs(float(LIVE_CONFIG.get("HARD_STOP_PERCENT", 0.6)))

            log_to_file(
                f"⚠️ 손절감시 [{info.get('pname', ticker)}] "
                f"{current_return:.2f}% / 한도 {hard:.2f}% mode={CURRENT_MODE}"
            )

            if current_return <= hard:
                old_cash = cash
                if execute_order(ticker, "SELL", qty):
                    TODAY_NET_RETURN += current_return
                    state["TODAY_NET_RETURN"] = TODAY_NET_RETURN
                    state["PEAK_RETURN"].pop(ticker, None)
                    TODAY_LOSS_COUNT += 1
                    TODAY_TOTAL_LOSS_COUNT += 1
                    state["TODAY_LOSS_COUNT"] = TODAY_LOSS_COUNT
                    state["TODAY_TOTAL_LOSS_COUNT"] = TODAY_TOTAL_LOSS_COUNT

                    max_cons = int(LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 3))
                    max_total = int(LIVE_CONFIG.get("MAX_TOTAL_LOSS", 5))
                    max_net = float(LIVE_CONFIG.get("MAX_NET_RETURN_PCT", -5.0))
                    is_shutdown = False
                    msg = ""
                    if TODAY_LOSS_COUNT >= max_cons:
                        is_shutdown, msg = True, f"연속손절 {TODAY_LOSS_COUNT}/{max_cons}"
                    elif TODAY_TOTAL_LOSS_COUNT >= max_total:
                        is_shutdown, msg = True, f"누적손절 {TODAY_TOTAL_LOSS_COUNT}/{max_total}"
                    elif TODAY_NET_RETURN <= max_net:
                        is_shutdown, msg = True, f"누적손익 {TODAY_NET_RETURN:.2f}% <= {max_net}"

                    if is_shutdown:
                        TRADING_SHUTDOWN_TODAY = msg
                        trading_shutdown_flag = True
                        state["TRADING_SHUTDOWN_TODAY"] = msg
                        log_to_all(COL_SUMM, f"🛑 [위험관리] {msg}")

                    wait_for_cash(old_cash)
                    log_to_all(
                        COL_SUMM,
                        f"🔴 하드스탑 {info.get('pname', ticker)} {current_return:.2f}%",
                    )
                    _block_reentry()
                    state_changed = True
                    break

        if state_changed:
            save_trading_state(state)

    except Exception as e:
        log_to_file(f"❌ [손절엔진] {e}")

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
    """10초 주기 하드스탑 감시 — KOR/USA 모드 대응"""
    log_to_file("🛡️ [실시간 손절 감시 엔진] 가동 시작 (10초 주기)")

    while True:
        try:
            if not IS_ENGINE_RUNNING:
                time.sleep(5)
                continue

            # 전역 변수 모음에서 mode를 안전하게 가져옴 (없으면 기본값 "USA")
            current_mode = globals().get('mode') or globals().get('TRADING_MODE') or "USA"

            # USA 모드이고 장 마감 시간이라면 시세 조회 없이 10초 대기
            if current_mode == "USA" and 'is_us_market_open' in globals() and not is_us_market_open():
                time.sleep(10)
                continue

            ############################
            update_hybrid_market_mode()

            # 장 사이 휴게
            if CURRENT_MODE == "WAIT" and not FORCE_RUN_OUTSIDE_MARKET:
                time.sleep(30)
                continue

            # 당일 종료면 손절 감시만 돌릴지 여부 — 매도는 허용하려면 아래 continue 제거
            # if TRADING_SHUTDOWN_TODAY:
            #     time.sleep(30)
            #     continue

            now = datetime.now()
            t = now.strftime("%H%M")

            # 주말 스킵 (미국 야간은 주말에도 열릴 수 있음 → USA는 허용)
            if not FORCE_RUN_OUTSIDE_MARKET and now.weekday() >= 5 and CURRENT_MODE != "USA":
                time.sleep(30)
                continue

            # ----- 시세 -----
            if CURRENT_MODE == "KOR":
                # 국내 장중에만
                if not FORCE_RUN_OUTSIDE_MARKET and not ("0900" <= t < "1530"):
                    time.sleep(30)
                    continue
                df_lev = fetch_minutes_only_from_kor(CURRENT_LEV)
                df_inv = fetch_minutes_only_from_kor(CURRENT_INV)
            else:
                # USA: 가상 분봉 (16:00~07:00)
                df_lev = update_usa_virtual_dataframe(CURRENT_LEV)
                time.sleep(0.2)
                df_inv = update_usa_virtual_dataframe(CURRENT_INV)

            if df_lev is not None and not df_lev.empty:
                run_stop_loss_engine(df_lev, df_inv)

        except Exception as e:
            log_to_file(f"❌ [손절 루프 예외]: {e}")
            time.sleep(10)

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
            total_eval, cash, holdings = account_balance(force=True)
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
        time.sleep(1)

    log_to_file(
        f"ℹ️ 예수금 증가 확인 실패 ({timeout}초)"
    )

    return account_balance()

# ==============================================================================
# 🎯 get_buy_possible_qty
# ==============================================================================
def get_buy_possible_qty(ticker, current_price, ord_dvsn="01", reserve_cash=0):
    """
    KOR/USA 통합 매수가능 수량 조회 래퍼 함수
    """
    try:
        # LIVE_CONFIG 우선 적용, 없으면 글로벌 CURRENT_MODE 사용
        mode = LIVE_CONFIG.get("CURRENT_MODE", globals().get("CURRENT_MODE", "KOR"))
        
        if mode == "KOR":
            # 💡 반드시 return을 붙여줘야 합니다!
            return get_buy_possible_qty_kor(ticker, current_price, ord_dvsn)
        else:
            # 💡 미국장은 reserve_cash를 전달
            return get_buy_possible_qty_usa(ticker, current_price, reserve_cash=reserve_cash)
            
    except Exception as e:
        log_to_file(f"❌ [get_buy_possible_qty 예외] {ticker}: {e}")
        return 0  # 예외 시 안전하게 0 반환
# ==============================================================================
def get_buy_possible_qty_kor(ticker, current_price, ord_dvsn="01"):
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
        original_qty = int(output.get("nrcvb_buy_qty", "0")) # 원래 API가 준 최대 수량
        cash = output.get("ord_psbl_cash", "")
        amt = output.get("max_buy_amt", "")

        # --------------------------------------------------
        # 🛡️ 예비금 방어 로직 (수량 빼기 방식 적용)
        # --------------------------------------------------
        reserve_cash = LIVE_CONFIG.get("RESERVE_CASH", 0) # 남겨둘 예비금 (기본 100만원)

        try:
            current_price = float(current_price)
        except (ValueError, TypeError):
            log_to_file(
                f"❌ [USA] 현재가 숫자 변환 실패: "
                f"{ticker} / {current_price!r}"
            )
            return 0
         
        try:
            reserve_cash = float(reserve_cash or 0)
        except (ValueError, TypeError):
            log_to_file(
                f"⚠️ [USA] reserve_cash 변환 실패: "
                f"{reserve_cash!r} → 0으로 처리"
            )
            reserve_cash = 0.0

        if current_price <= 0:
            log_to_file(
                f"❌ [USA] 현재가 오류: "
                f"{ticker} / {current_price}"
            )
            return 0

        # 예비금으로 살 수 있는 주식 수 계산
        reserve_qty = int(reserve_cash // current_price)
        
        # 원래 살 수 있던 수량에서 예비금 몫의 수량을 차감 (최소 0 방어)
        final_qty = max(0, original_qty - reserve_qty)
        # --------------------------------------------------

        # 로그에는 원래 수량과, 방어 로직이 적용된 최종 수량을 모두 예쁘게 찍어줍니다.
        log_to_file(f"""
==============================
매수가능조회 성공
종목          : {ticker}
주문가능금액   : {cash}
최대매수금액   : {amt}
------------------------------
원래가능수량   : {original_qty} 주
보호된예비금   : {reserve_cash} 원 (-{reserve_qty}주)
최종매수수량   : {final_qty} 주
==============================
"""
        )

        return final_qty

    except Exception as e:
        log_to_file(f"❌ 매수가능조회 예외\n{e}")
        return 0

# ==============================================================================
def get_buy_possible_qty_usa(
    ticker,
    current_price,
    reserve_cash=0
):
    """
    미국주식 매수가능수량 조회
    TTTS3007R - 해외주식 매수가능금액조회
    """
    # 🔒 1. 입력 매개변수 타입 안전성 보장 (str -> float 변환)
    try:
        current_price = float(current_price or 0)
        reserve_cash = float(reserve_cash or 0)
    except (ValueError, TypeError) as e:
        log_to_file(f"❌ [USA] 매개변수 수치 변환 실패: price={current_price}, reserve={reserve_cash} / {e}")
        return 0

    tok = get_access_token()

    if not tok:
        log_to_file("❌ [USA] 액세스 토큰 획득 실패")
        return 0

    if current_price <= 0:
        log_to_file(f"❌ [USA] 현재가 오류: {ticker} / {current_price}")
        return 0

    url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-psamount"

    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appkey": CONFIG["APP_KEY"],
        "appsecret": CONFIG["APP_SECRET"],
        "tr_id": "TTTS3007R",
        "custtype": "P",
    }

    # 미국 ETF 거래소 (SOXL / SOXS → AMEX)
    ticker = str(ticker).upper().strip()
    exchange = "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"

    params = {
        "CANO": CONFIG["CANO"],
        "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
        "OVRS_EXCG_CD": exchange,
        "OVRS_ORD_UNPR": f"{current_price:.4f}",
        "ITEM_CD": ticker,
    }

    try:
        log_to_file(
            f"🔎 [USA 매수가능조회] "
            f"{ticker} / EXCG={exchange} / "
            f"PRICE={current_price:.4f}"
        )

        response = requests.get(
            url,
            headers=headers,
            params=params,
            timeout=5
        )

        data = response.json()

        if data.get("rt_cd") != "0":
            log_to_file(
                f"❌ [USA 매수가능조회 실패] {ticker}\n"
                f"EXCG={exchange}\n"
                f"PRICE={current_price}\n"
                f"{json.dumps(data, indent=2, ensure_ascii=False)}"
            )
            return 0

        output = data.get("output", {})

        # 🔒 API 응답값 안전 형변환 (문자열 콤마 제거 포함)
        def _to_float(val):
            if not val:
                return 0.0
            return float(str(val).replace(',', '').strip())

        possible_amount = _to_float(output.get("ovrs_ord_psbl_amt"))
        original_qty = int(_to_float(output.get("max_ord_psbl_qty")))

        # 통합증거금 계좌 대응
        if original_qty <= 0:
            original_qty = int(_to_float(output.get("ovrs_max_ord_psbl_qty")))

        # 🔒 예비금 차감 수량 계산 (안전 연산)
        reserve_qty = int(reserve_cash // current_price) if current_price > 0 else 0

        final_qty = max(0, original_qty - reserve_qty)

        log_to_file(
            f"""
==============================
🇺🇸 미국주식 매수가능조회
종목               : {ticker}
거래소             : {exchange}
현재가             : ${current_price:.4f}
주문가능금액       : ${possible_amount:.2f}
------------------------------
API 가능수량       : {original_qty} 주
예비금             : ${reserve_cash:.2f}
예비금 차감수량    : {reserve_qty} 주
최종매수수량       : {final_qty} 주
==============================
"""
        )

        return final_qty

    except requests.exceptions.RequestException as e:
        log_to_file(f"❌ [USA 매수가능조회 통신 오류] {ticker}: {e}")
        return 0

    except (ValueError, TypeError, KeyError) as e:
        log_to_file(f"❌ [USA 매수가능조회 데이터 오류] {ticker}: {e}")
        return 0

    except Exception as e:
        log_to_file(f"❌ [USA 매수가능조회 예외] {ticker}: {e}")
        return 0

# ==============================================================================
# 🎯 _safe_num
# """TRADING 시트 상단(헤더 영역이나 최신 행)에 반영"""
# ==============================================================================
def _safe_num(v, default=0.0):
    """NaN / None / inf → default 로 변환 (JSON/시트 안전)"""
    try:
        if v is None:
            return default
        # numpy bool, pandas NA 등 처리
        if isinstance(v, (bool, str)):
            # 숫자 문자열이 아니면 default
            try:
                f = float(v)
            except (TypeError, ValueError):
                return default
        else:
            f = float(v)
        if f != f or f == float("inf") or f == float("-inf"):
            return default
        return f
    except (TypeError, ValueError):
        return default

# ==============================================================================
# 🎯 sync_config_to_trading_sheet
# """TRADING 시트 상단(헤더 영역이나 최신 행)에 반영"""
# ==============================================================================
def sync_config_to_trading_sheet():
    """SETTING 시트 변경사항을 TRADING 시트 상단에 반영 (NaN 방어 포함)"""
    global spreadsheet, LIVE_CONFIG
    if spreadsheet is None:
        return

    try:
        trading_sheet = spreadsheet.worksheet("TRADING")

        KST = timezone(timedelta(hours=9))
        now_str = datetime.now(timezone.utc).astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")

        # 수동 바이어스가 NEUTRAL이 아닐 때만 강제 반영
        manual_bias = LIVE_CONFIG.get("MARKET_BIAS") or LIVE_CONFIG.get("DIRECTION")
        if manual_bias and str(manual_bias).strip().upper() not in ["NEUTRAL", ""]:
            LIVE_CONFIG["AI_TREND_DIRECTION"] = str(manual_bias).strip().upper()

        config_row = [
            now_str,
            str(LIVE_CONFIG.get("MARKET_STATE", "RANGE") or "RANGE"),
            str(LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL") or "NEUTRAL"),

            # _safe_num(LIVE_CONFIG.get("TARGET_PROFIT_PERCENT", 10.0), 10.0),
            # _safe_num(LIVE_CONFIG.get("TRAILING_START_PERCENT", 1.0), 1.0),
            # _safe_num(LIVE_CONFIG.get("TRAILING_STOP_PERCENT", 0.5), 0.5),
            "",
            "",
            "",
            _safe_num(LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.0), 1.0),

            # str(LIVE_CONFIG.get("PATTERN_DETECTED", "NONE") or "NONE"),
            # _safe_num(LIVE_CONFIG.get("PATTERN_COMPLETION", 0), 0),
            # str(LIVE_CONFIG.get("RISK_LEVEL", "LOW") or "LOW"),
            "",
            "",
            "",
            # _safe_num(LIVE_CONFIG.get("SUPPORT_PCT", 0), 0),
            # _safe_num(LIVE_CONFIG.get("RESISTANCE_PCT", 0), 0),
            "",
            "",
            # bool(LIVE_CONFIG.get("IS_LOWEST_ZONE", False)),
            # bool(LIVE_CONFIG.get("IS_HIGHEST_ZONE", False)),
            "",
            "",
            str(LIVE_CONFIG.get("DECISION", "") or ""),
            str(LIVE_CONFIG.get("SUMMARY", "") or ""),
            _safe_num(LIVE_CONFIG.get("RESERVE_CASH", 0), 0),
        ]

        trading_sheet.insert_row(config_row, 2)
        log_to_file("✅ [SETTING → TRADING] 설정값 동기화 완료")

    except Exception as e:
        log_to_file(f"❌ [SETTING → TRADING 동기화 실패]: {e}")

# ==============================================================================
# 🔍 'SETTING' 탭 설정 매개변수 로더
# load_setting_from_google_sheet
# ==============================================================================
def load_setting_from_google_sheet():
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
        # 🎯 [구글 시트 설정값 로드] 값이 없으면 기본값(Default) 적용
        # =============================================================================

        # 💡 [0순위] TARGET_PROFIT_PERCENT 로드 (기본값: 1.0)
        # if sheet_dict.get("TARGET_PROFIT_PERCENT", "").strip() != "":
        #     LIVE_CONFIG['TARGET_PROFIT_PERCENT'] = float(sheet_dict["TARGET_PROFIT_PERCENT"].replace("%", "").strip())
        # else:
        #     LIVE_CONFIG['TARGET_PROFIT_PERCENT'] = 1.0

        # 1. TRAILING_START_PERCENT (기본값: 1.5)
        # if sheet_dict.get("TRAILING_START_PERCENT", "").strip() != "":
        #     LIVE_CONFIG['TRAILING_START_PERCENT'] = float(sheet_dict["TRAILING_START_PERCENT"].replace("%", "").strip())
        # else:
        #     LIVE_CONFIG['TRAILING_START_PERCENT'] = 1.5

        # # 2. TRAILING_STOP_PERCENT (기본값: 0.5)
        # if sheet_dict.get("TRAILING_STOP_PERCENT", "").strip() != "":
        #     LIVE_CONFIG['TRAILING_STOP_PERCENT'] = float(sheet_dict["TRAILING_STOP_PERCENT"].replace("%", "").strip())
        # else:
        #     LIVE_CONFIG['TRAILING_STOP_PERCENT'] = 0.5

        # 3. HARD_STOP_PERCENT (기본값: 2.0)
        if sheet_dict.get("HARD_STOP_PERCENT", "").strip() != "":
            LIVE_CONFIG['HARD_STOP_PERCENT'] = float(sheet_dict["HARD_STOP_PERCENT"].replace("%", "").strip())
        else:
            LIVE_CONFIG['HARD_STOP_PERCENT'] = 2.0

        # 4. MAX_DAILY_TRADES (기본값: 100.0)
        if sheet_dict.get("MAX_DAILY_TRADES", "").strip() != "":
            LIVE_CONFIG['MAX_DAILY_TRADES'] = float(sheet_dict["MAX_DAILY_TRADES"].replace("%", "").strip())
        else:
            LIVE_CONFIG['MAX_DAILY_TRADES'] = 100

        # 5. RESERVE_CASH (기본값: 0.0)
        if sheet_dict.get("RESERVE_CASH", "").strip() != "":
            # 💡 ₩ 기호, 콤마(,), % 기호를 모두 제거합니다.
            raw_val = sheet_dict["RESERVE_CASH"]
            cleaned_val = raw_val.replace("₩", "").replace(",", "").replace("%", "").strip()
            LIVE_CONFIG['RESERVE_CASH'] = float(cleaned_val)
        else:
            LIVE_CONFIG['RESERVE_CASH'] = 0.0

        # 6. MAX_CONSECUTIVE_LOSS (기본값: 3)
        if sheet_dict.get("MAX_CONSECUTIVE_LOSS", "").strip() != "":
            LIVE_CONFIG['MAX_CONSECUTIVE_LOSS'] = float(sheet_dict["MAX_CONSECUTIVE_LOSS"].replace("%", "").strip())
        else:
            LIVE_CONFIG['MAX_CONSECUTIVE_LOSS'] = 3

        # 7. MAX_TOTAL_LOSS (기본값: 5)
        if sheet_dict.get("MAX_TOTAL_LOSS", "").strip() != "":
            LIVE_CONFIG['MAX_TOTAL_LOSS'] = float(sheet_dict["MAX_TOTAL_LOSS"].replace("%", "").strip())
        else:
            LIVE_CONFIG['MAX_TOTAL_LOSS'] = 5

        # 8. MAX_NET_RETURN_PCT (기본값: -5)
        if sheet_dict.get("MAX_NET_RETURN_PCT", "").strip() != "":
            LIVE_CONFIG['MAX_NET_RETURN_PCT'] = float(sheet_dict["MAX_NET_RETURN_PCT"].replace("%", "").strip())
        else:
            LIVE_CONFIG['MAX_NET_RETURN_PCT'] = -5

        #
        LIVE_CONFIG['SUMMARY'] = "SETTING > TRADING 싱크 완료."
        log_to_file("✅ [SETTING 탭] 사용자 최우선 설정값 로드 및 동기화 완료")

        # f-string 안에서 딕셔너리를 쓸 때는 바깥과 다른 종류의 따옴표를 쓰거나 변수로 미리 담아두는 게 안전합니다.
        # 미리 설정 한 값이 제대로 동작 하는지 확인.
        # max_cons_loss = LIVE_CONFIG['MAX_CONSECUTIVE_LOSS']
        # max_loss = LIVE_CONFIG['MAX_TOTAL_LOSS'] 
        # max_return = LIVE_CONFIG['MAX_NET_RETURN_PCT']
        # log_to_all(COL_SUMM, f"MAX_CONSECUTIVE_LOSS={max_cons_loss}\nMAX_TOTAL_LOSS={max_loss}\nMAX_NET_RETURN_PCT = {max_return}")
        #
        sync_config_to_trading_sheet()
        #
    except Exception as e:
        log_to_file(f"❌ [SETTING 탭 로드 실패]: {e}")

# ==============================================================================
# 🔍 
# load_setting_from_google_sheet_with_cooldown
# ==============================================================================
# data_thread() 상단이나 전역에 마지막 호출 시간 변수 선언
LAST_SHEET_LOAD_TIME = 0

def load_setting_from_google_sheet_with_cooldown():
    global LAST_SHEET_LOAD_TIME
    now_ts = time.time()
    
    # 마지막으로 시트를 읽은 지 30초가 안 지났으면 API 호출 스킵!
    if now_ts - LAST_SHEET_LOAD_TIME < 30:
        return
        
    try:
        load_setting_from_google_sheet()
        LAST_SHEET_LOAD_TIME = now_ts
    except Exception as e:
        log_to_file(f"⚠️ [시트 읽기 예외/429 대기]: {e}")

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
def log_observation():
    """
    1분 주기 메인 관찰 로그
    """
    # 1) 제미나이/AI 방향 및 상태
    # ai_direction = LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL")
    # ai_state = LIVE_CONFIG.get("AI_MARKET_STATE", "RANGE")
    # confidence = LIVE_CONFIG.get("CONFIDENCE_SCORE", 75.0)

    # 2) 퀀트 방향 및 상태 (LIVE_CONFIG에서 가져오기)
    quant_direction = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
    quant_state = LIVE_CONFIG.get("MARKET_STATE", "RANGE")

    # 💡 제미나이 로그와 퀀트 로그를 명확히 나누어 출력
    # log_to_file(f"🧠 [제미나이 관찰 로그] 방향: {ai_direction} | 상태: {ai_state} | 확신도: {confidence}%")
    log_to_file(f"📊 [퀀트 엔진 관찰 로그] 방향: {quant_direction} | 장세: {quant_state}")

###############################################################################################################
# def safe_float(val, default=0.0):
#     """안전한 float 변환 헬퍼 함수"""
#     try:
#         return float(val) if val is not None and str(val).strip() != "" else default
#     except (ValueError, TypeError):
#         return default
    
###############################################################################################################
def update_live_config(state="RANGE", direction="NEUTRAL", support=0.0, resistance=0.0, 
                       is_lowest=False, is_highest=False, reason="", summary="", 
                       pattern="", completion="", risk="NORMAL"):
    global LIVE_CONFIG
    
    # 1. LIVE_CONFIG 딕셔너리 안전하게 갱신 (.get과 유사한 효과)
    LIVE_CONFIG['MARKET_STATE'] = state
    LIVE_CONFIG['TREND_DIRECTION'] = direction
    # LIVE_CONFIG['SUPPORT_PCT'] = support
    # LIVE_CONFIG['RESISTANCE_PCT'] = resistance
    # LIVE_CONFIG['IS_LOWEST_ZONE'] = is_lowest
    # LIVE_CONFIG['IS_HIGHEST_ZONE'] = is_highest
    LIVE_CONFIG['REASON'] = reason
    LIVE_CONFIG['SUMMARY'] = summary
    # LIVE_CONFIG['PATTERN_DETECTED'] = pattern
    # LIVE_CONFIG['PATTERN_COMPLETION'] = completion
    # LIVE_CONFIG['RISK_LEVEL'] = risk

    # 2. 📊 구글 시트 비동기 업데이트 함수
    def _update_sheet_indicators():
        try:
            import json, gspread
            import datetime as dt_module
            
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

            now_str = dt_module.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            # 📌 config_row 순서 깔끔하게 정돈 (A열부터 순차 매칭)
            config_row = [
                now_str,              # A열: 시간
                # state,                # B열: MARKET_STATE
                # direction,            # C열: TREND_DIRECTION
                "",                   # B열: (빈칸)
                "",                   # C열: (빈칸)

                "",                   # D열: (빈칸)
                "",                   # E열: (빈칸)
                "",                   # F열: (빈칸)
                "",                   # G열: (빈칸)                                                
                
                # pattern,              # H열: PATTERN_DETECTED
                # completion,           # I열: PATTERN_COMPLETION
                # risk,                 # J열: RISK_LEVEL

                "",                   # H열: (빈칸)
                "",                   # I열: (빈칸)
                "",                   # J열: (빈칸)

                # str(support),         # K열: SUPPORT_PCT
                # str(resistance),      # L열: RESISTANCE_PCT
                # str(is_lowest),       # M열: IS_LOWEST_ZONE
                # str(is_highest),       # N열: IS_HIGHEST_ZONE

                "",                   # k열: (빈칸)
                "",                   # l열: (빈칸)
                "",                   # m열: (빈칸)
                "",                   # n열: (빈칸)                                                

                reason,               # H열: REASON
                summary,              # I열: SUMMARY
                "",                   # J열: (빈칸)
            ]

            # 📌 2행 위치에 새 줄 삽입
            sheet.insert_row(config_row, 2, value_input_option='USER_ENTERED')

        except Exception as sheet_err:
            if 'log_to_file' in globals():
                log_to_file(f"⚠️ [시황 업데이트 중 시트 기록 실패]: {sheet_err}")

    # 스레드를 통해 비동기로 시트 업데이트 (프로그램 지연 방지)
    import threading
    t = threading.Thread(target=_update_sheet_indicators, daemon=True)
    t.start()

###############################################################################################################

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
# 📥 account_balance
# ==============================================================================

import time
import requests

# 모드별 캐시 구조 초기화 (국내/해외 분리)
BALANCE_CACHE = {
    "USA": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}},
    "KOR": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}}
}

def account_balance(mode=None, force=False):
    """
    모드(USA / KOR)에 따라 한국투자증권 해외/국내 잔고 API를 자동 구분하여 조회합니다.
    """
    global BALANCE_CACHE
    
    # 모드 미지정 시 LIVE_CONFIG에서 현재 모드 자동 가져옴
    if not mode:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "USA")
        
    now = time.time()
    cache = BALANCE_CACHE.get(mode, {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}})
    
    # ⏱️ 캐시 주기 3초로 단축 (매매 직후 빠른 잔고 반영을 위함)
    if not force and (now - cache["timestamp"] < 3):
        return cache["total_eval"], cache["cash"], cache["holdings"]
        
    tok = get_access_token()
    if not tok: 
        return cache["total_eval"], cache["cash"], cache["holdings"]

    is_mock = "openapivts" in CONFIG.get("URL_BASE", "")  # 모의투자 여부 감지

    try:
        # =====================================================================
        # 🇺🇸 1. 미국(해외) 주식 잔고 조회 (USA 모드)
        # =====================================================================
        if mode == "USA":
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-balance"
            tr_id = "VTTS3012R" if is_mock else "TTTS3012R"
            
            headers = {
                "content-type": "application/json",
                "authorization": f"Bearer {tok}",
                "appKey": CONFIG["APP_KEY"],
                "appSecret": CONFIG["APP_SECRET"],
                "tr_id": tr_id,
                "custtype": "P"
            }
            params = {
                "CANO": CONFIG["CANO"],
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "OVRS_EXCG_CD": "NASD",  # 나스닥/미국 주요 거래소
                "TR_CRCY_CD": "USD",
                "CTX_AREA_FK200": "",
                "CTX_AREA_NK200": ""
            }
            
            r = requests.get(url, headers=headers, params=params, timeout=10)
            res = r.json() if r.status_code == 200 else {}

            if res.get("rt_cd") != "0":
                log_to_file(f"⚠️ [USA 잔고조회 실패] {res.get('msg1')}")
                return cache["total_eval"], cache["cash"], cache["holdings"]

            output1 = res.get("output1", [])
            output2 = res.get("output2", {})
            
            # 예수금 및 평가금액 (USD 기준)
            # output2가 리스트로 올 경우 첫 번째 요소 추출
            if isinstance(output2, list) and len(output2) > 0:
                output2 = output2[0]

            total_eval_amt = float(output2.get("frcr_evlu_amt_smtl") or 0)
            cash_amt = float(output2.get("ovrs_ord_psbl_amt") or output2.get("frcr_dnca_amt_smtl") or 0)

            holdings = {}
            for item in output1:
                qty = int(float(item.get("ovrs_ccls_qty") or item.get("ord_psbl_qty") or item.get("hldg_qty") or 0))
                if qty <= 0:
                    continue
                
                ticker = item.get("ovrs_pdno") or item.get("pdno")
                if not ticker:
                    continue
                
                ticker = ticker.upper().strip()
                avg_price = float(item.get("pchs_avg_pric") or 0)
                current_price = float(item.get("now_pric2") or item.get("last_prc") or avg_price)

                holdings[ticker] = {
                    "ticker": ticker,
                    "name": item.get("ovrs_item_name", ticker),
                    "qty": qty,
                    "avg_price": avg_price,
                    "current_price": current_price,
                    "eval_amt": float(item.get("frcr_evlu_amt2") or 0),
                    "profit_amt": float(item.get("frcr_evlu_pfls_amt") or 0),
                    "profit_rate": float(item.get("evlu_pfls_rt") or 0),
                    "purchase_amt": float(item.get("frcr_pchs_amt1") or 0)
                }

            BALANCE_CACHE["USA"] = {
                "timestamp": time.time(),
                "total_eval": total_eval_amt,
                "cash": cash_amt,
                "holdings": holdings
            }
            return total_eval_amt, cash_amt, holdings

        # =====================================================================
        # 🇰🇷 2. 국내 주식 잔고 조회 (KOR 모드)
        # =====================================================================
        else:
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-balance"
            tr_id = "VTTC8434R" if is_mock else "TTTC8434R"
            
            headers = {
                "content-type": "application/json",
                "authorization": f"Bearer {tok}",
                "appKey": CONFIG["APP_KEY"],
                "appSecret": CONFIG["APP_SECRET"],
                "tr_id": tr_id,
                "custtype": "P"
            }
            params = {
                "CANO": CONFIG["CANO"],
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "AFHR_FLPR_YN": "N", "OFL_YN": "", "INQR_DVSN": "02", "UNPR_DVSN": "01",
                "FUND_STTL_ICLD_YN": "N", "FNCG_AMT_AUTO_RDPT_YN": "N", "PRCS_DVSN": "00",
                "CTX_AREA_FK100": "", "CTX_AREA_NK100": ""
            }
            
            r = requests.get(url, headers=headers, params=params, timeout=10)
            res = r.json() if r.status_code == 200 else {}

            if res.get("rt_cd") != "0":
                return cache["total_eval"], cache["cash"], cache["holdings"]

            output1 = res.get("output1", [])
            output2 = res.get("output2", [{}])[0] if isinstance(res.get("output2"), list) else res.get("output2", {})
            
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
                    "profit_rate": float(item.get("evlu_pfls_rt") or 0), "purchase_amt": int(item.get("pchs_amt") or 0)
                }

            BALANCE_CACHE["KOR"] = {
                "timestamp": time.time(),
                "total_eval": total_eval_amt,
                "cash": dnca_tot_amt,
                "holdings": holdings
            }
            return total_eval_amt, dnca_tot_amt, holdings

    except Exception as e:
        log_to_file(f"[잔고조회 예외] {e}")
        return cache["total_eval"], cache["cash"], cache["holdings"]
    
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
                    try:
                        # execute_decision 함수 내부 첫 부분
                        total_eval, cash, holdings = account_balance(force=True)

                        pos_txt = ""
                        if holdings:
                            for tk, info in holdings.items():
                                pos_txt += (
                                    f" - {info.get('pname', tk)}({tk}): {info.get('qty', 0)}주 "
                                    f"(평단: {int(info.get('avg_price', 0)):,}원 | "
                                    f"수익률: {info.get('profit_rate', 0):.2f}%)\n"
                                )
                        else:
                            pos_txt = " - 현재 보유 포지션 없음\n"
                    except Exception as e:
                        total_eval, cash, pos_txt = 0, 0, f" - 잔고 조회 실패: {e}\n"

                    status_msg = (
                        f"📊 WaveEngine 상태 ({VERSION})\n"
                        f"---------------------------------------\n"
                        f"⚙️ 엔진: {'🟢 RUNNING' if IS_ENGINE_RUNNING else '🔴 STOPPED'}\n"
                        f"💰 예수금: {cash:,}원\n"
                        f"📈 총평가: {total_eval:,}원\n"
                        f"📦 보유:\n{pos_txt}"
                        f"🌐 장세: {LIVE_CONFIG.get('MARKET_STATE', '-')}\n"
                        f"📈 방향: {LIVE_CONFIG.get('TREND_DIRECTION', '-')}\n"
                    )
                    send_telegram_message(status_msg)

                elif text == "/start":
                    IS_ENGINE_RUNNING = True
                    log_to_file("ℹ️ [명령어 수신] 사용자에 의해 시스템 가동 개시")
                    send_telegram_message("🚀 WaveEngine 가동을 시작합니다. (데이터 연산 및 주문 엔진 On)")

                elif text == "/stop":
                    IS_ENGINE_RUNNING = False
                    log_to_file("ℹ️ [명령어 수신] 사용자에 의해 시스템 전체 강제 동결")
                    send_telegram_message("🔴WaveEngine 가동을 동결했습니다. (데이터 수집 및 주문 전면 차단)")

                elif text == "/restart":
                    # 1. 텔레그램으로 재시작 알림 전송 (이 코드는 기존 전송 함수 사용)
                    log_msg = ("🔄 서버를 재시작합니다. 잠시만 기다려주세요...")
                    send_telegram_message(log_msg)
                    # 2. 메시지가 전송될 시간을 아주 잠깐 벌어줍니다.
                    time.sleep(1)
                    # 3. 현재 프로세스를 새로운 server.py 프로세스로 덮어씌움 (완전 초기화)
                    python = sys.executable
                    os.execl(python, python, *sys.argv)

                elif text == "/sell":
                    send_telegram_message("⚡ 보유 포지션 긴급 전량 청산(매도) 프로세스를 개시합니다...")
                    try:
                        # 1. 현재 실시간 계좌 잔고 및 보유 종목 조회
                        total_eval, cash, holdings = account_balance(force=True)
                        executed_any = False
                        
                        # 2. 매매 타겟(레버리지/인버스) 보유 수량이 있다면 전량 매도 주문 집행
                        for target_ticker in [CURRENT_LEV, CURRENT_INV]:
                        # for target_ticker in [KOR_LEV, KOR_INV]:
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
                                        send_telegram_message (f"ℹ️ 청산 완료: {pname} {qty_to_sell}주 시장가 매도 완료")           
                                    else:
                                        send_telegram_message (f"❌ 청산 실패: {pname} 매도 주문 중 오류 발생")           
                        
                        if not executed_any:
                            send_telegram_message("ℹ️ 청산 대상 없음: 현재 보유 중인 KODEX 레버리지/인버스 물량이 없습니다.")

                        # 💡 [순위 3] 사용자가 원해서 전량 매도했으므로 재진입 방지 강제 락 작동
                        # MANUAL_CLEAR_LOCK = True
                        LIVE_CONFIG.update({
                            'MARKET_STATE': 'RANGE',          
                            'TREND_DIRECTION': 'NEUTRAL',
                            'SUMMARY': '⚡ 사용자에 의한 수동 전량 청산 완료 후 대기 상태'
                        })

                    except Exception as e:
                        log_to_file(f"❌ [/sell 수동 청산 처리 중 예외 발생]: {e}")
                        send_telegram_message( f"❌ 시스템 오류: 청산 처리 중 예외가 발생했습니다.\n{e}")

                # ==============================================================================
                # 🛒 [통합 수혈 매수]: /buy levrage 또는 /buy inverse 통합 처리
                # ==============================================================================
                elif text.startswith("/buy"):
                    # 1. 최악의 상황인 3회 누적 손실 셧다운 가드만 체크
                    if TRADING_SHUTDOWN_TODAY:
                        send_telegram_message("❌ 매수 실패: 3회 누적 손실 제한으로 금일 매매가 전면 셧다운되었습니다.")
                        continue
                    
                    # 2. 명령어 아규먼트 파싱
                    parts = text.split()
                    if len(parts) < 2:
                        send_telegram_message("💡 올바른 사용법:\n<code>/buy levrage</code> 또는 <code>/buy inverse</code>를 입력하세요.")
                        continue
                    
                    target_type = parts[1].lower().strip()
                    
                    # 3. 입력값 매핑 및 오타 처리 버퍼링
                    if target_type in ["levrage", "lev", "leverage","l"]:
                        target_ticker = KOR_LEV
                        stock_name = "KODEX 레버리지"
                    elif target_type in ["inverse", "inv","i"]:
                        target_ticker = KOR_INV
                        stock_name = "KODEX 인버스"
                    else:
                        send_telegram_message(f"ℹ️ 잘못된 타겟: '{parts[1]}'\n<code>levrage</code> 또는 <code>inverse</code>만 지원합니다.")
                        continue

                    # 4. 💡 [핵심] 락을 우회하여 새로 입금된 금액까지 반영된 실시간 잔고 확인
                    #
                    total_eval, cash, holdings = account_balance(force=True)
                    #
                    qty_to_buy = get_buy_possible_qty(target_ticker, current_price=0)

                    log_msg = (f"📌 매수가능수량 확인 종목={target_ticker} | 수량={qty_to_buy}")
                    send_telegram_message(log_msg)
                    log_to_file(log_msg)
                    log_to_sheet_col(COL_SUMM, log_msg)
                    
                    if qty_to_buy <= 0:

                        log_msg = (f"❌ 매수 실패: {stock_name}의 매수 가능 수량이 0주입니다. (새로 입금된 예수금 없음)")
                        send_telegram_message(log_msg)

                        continue

                    log_msg = (f"🛒 [수동 수혈 매수 개시]: {stock_name} {qty_to_buy}주 시장가 주문을 즉시 집행합니다.")
                    send_telegram_message(log_msg)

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

                        log_msg = (f"ℹ️ 수동 진입 완료: {stock_name} {qty_to_buy}주 추가 물량 확보 성공.")
                        send_telegram_message(log_msg)
                        log_to_file(log_msg)
                        log_to_sheet_col(COL_SUMM, log_msg)
                    else:
                        send_telegram_message(f"❌ 오류: {stock_name} 주문 집행 중 증권사 모듈 에러가 발생했습니다.")

        except: time.sleep(5)
        time.sleep(0.5)
  
####################################################################################
# def get_daily_change_rate(stock_code):
#     """
#     종목의 전일 대비 등락률(%) 조회

#     Parameters
#     ----------
#     stock_code : str
#         예)
#         삼성전자 : "005930"
#         KODEX200 : "069500" 

#     Returns
#     -------
#     float : 등락률(%)
#     """

#     tok = get_access_token()
#     if not tok:
#         log_to_file("❌ [주문 실패] 액세스 토큰을 획득하지 못해 주문을 취소합니다.")
#         TODAY_TRADE_COUNT -= 1  # 토큰 실패 시 카운트 원복
#         return False
 
#     url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-price"
#     headers = {
#         "Content-Type": "application/json",
#         "authorization": f"Bearer {tok}",
#         "appKey": CONFIG["APP_KEY"],
#         "appSecret": CONFIG["APP_SECRET"],
#         "tr_id": "FHKST01010100"
#     }
#     params = {
#         "FID_COND_MRKT_DIV_CODE": "J",
#         "FID_INPUT_ISCD": stock_code
#     }

#     res = requests.get(url, headers=headers, params=params)
#     res.raise_for_status()
#     data = res.json()
#     if data["rt_cd"] != "0":
#         raise Exception(data)
#     return float(data["output"]["prdy_ctrt"])

# ==============================================================================
# def get_market_change_rates():
#     codes = {
#         "삼성전자": "005930",
#         "KODEX200": "069500"
#     }

#     result = {}

#     for name, code in codes.items():
#         result[name] = get_daily_change_rate(code)

#     return result
# ==============================================================================
# 🚀 메인 엔트리 포인트 및 멀티 스레드 분기 기동
# ==============================================================================

if __name__ == "__main__":
    try:
        
        load_setting_from_google_sheet()
        get_access_token() 

        # 1. 주가 데이터 수집 & 정량 분석 워커 스레드(1분 주기 )
        # 데이터 모으고 정량 분석 하는 쓰레드.
        threading.Thread(target=data_thread, daemon=True).start()
        
        # 2. 초고속 실시간 손절/익절 감시 워커 ⚡ (10초 주기)
        threading.Thread(target=stop_loss_thread, daemon=True).start()

        # 4. 텔레그램 메신저 명령어 리스너 스레드
        threading.Thread(target=telegram_thread, daemon=True).start()
        
        while True: 
            time.sleep(1)


    except Exception as e:
        print(f"❌ [치명적 오류] 서버 시작 실패: {e}")
        import traceback
        traceback.print_exc()

