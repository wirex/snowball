# -*- coding: utf-8 -*-
# server.py - KOR / USA Unified Trading System with Full Telegram Bot, Emoji Logs & Google Sheets (SETTING/TRADING)
#
VERSION = "v24.2.4 - KOR/USA Unified Quant Engine + Telegram Bot + Sheet (SETTING/TRADING) Complete"

import os
import sys
import time
import json
import re
import sqlite3
import requests
import threading
import traceback
import numpy as np
import pandas as pd
import datetime as dt_module
from datetime import datetime, time as dtime, timedelta, timezone

import gspread
from google.oauth2.service_account import Credentials

# 표준 출력 라인 버퍼링 설정
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

print(f"\n\n\n\n\n\n\n\n\n\n\n🚀 [SYSTEM] Starting WaveEngine Control System ({VERSION})...\n")

# ==============================================================================
# 1. 시스템 환경설정 및 전역 변수
# ==============================================================================
SYS_DIR = '/Users/wirex/src/trading'
CONFIG_PATH = os.path.join(SYS_DIR, 'config.json')
STATE_PATH = os.path.join(SYS_DIR, 'trading_state.json')
LOG_FILE = os.path.join(SYS_DIR, 'server.log')
SERVICE_ACCOUNT = os.path.join(SYS_DIR, 'service_account.json')
DB_PATH = os.path.join(SYS_DIR, 'trading_history.db')

FORCE_RUN_OUTSIDE_MARKET = False  # 테스트 시 True
# FORCE_RUN_OUTSIDE_MARKET = True  # 테스트 시 True

# 매매 타겟 종목
KOR_LEV, KOR_INV = "069500", "114800"
USA_LEV, USA_INV = "TQQQ", "SQQQ"

CURRENT_MODE = "KOR"  # "KOR" | "USA" | "WAIT"
CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV

USA_PRICE_BUFFER = {USA_LEV: [], USA_INV: []}
MAX_BUFFER_LEN = 60

COL_DECI, COL_SUMM = 15, 16
ACCESS_TOKEN, TOKEN_EXPIRE_TIME = "", 0

# 글로벌 제어 상태
TODAY_TRADE_COUNT = 0
TODAY_LOSS_COUNT = 0
TODAY_TOTAL_LOSS_COUNT = 0
TODAY_NET_RETURN = 0.0
TRADING_SHUTDOWN_TODAY = False
trading_shutdown_flag = True
IS_ENGINE_RUNNING = True
LAST_SHEET_LOAD_TIME = 0.0
LAST_ORDER_TIMESTAMP = 0.0

spreadsheet = None

LIVE_CONFIG = {
    "HARD_STOP_PERCENT": 1.0,
    "MAX_DAILY_TRADES": 100,
    "RESERVE_CASH": 0.0,
    "MAX_CONSECUTIVE_LOSS": 3,
    "MAX_TOTAL_LOSS": 5,
    "MAX_NET_RETURN_PCT": -5.0,
    "DECISION": "",
    "SUMMARY": "",
    "CURRENT_POSITION": "NEUTRAL",
    "CURRENT_MODE": "KOR"
}

BALANCE_CACHE = {
    "USA": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}},
    "KOR": {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}}
}
# ==============================================================================
# KIS REST API 공통 호출 제어
# ==============================================================================
KIS_API_LOCK = threading.Lock()

# KIS 실전 REST API 권장 최소 간격
# 0.05초 = 이론상 초당 20건
# 안전 여유를 두어 0.06초 = 이론상 초당 약 16.6건
KIS_MIN_REQUEST_INTERVAL = 0.06

# 마지막 KIS REST API 호출 시각
KIS_LAST_REQUEST_TIME = 0.0

# 호출 통계
KIS_REQUEST_COUNT = 0
KIS_LAST_REQUEST_TS = 0.0

# ==============================================================================
# 2. 유틸리티 및 구글 시트 (SETTING / TRADING) & 텔레그램 연동
# ==============================================================================
def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    print("❌ [CONFIG] config.json 파일이 존재하지 않습니다.")
    raise FileNotFoundError("❌ config.json을 찾을 수 없습니다.")

CONFIG = load_config()

def log_to_file(msg):
    """파일 및 콘솔 통합 로그 기록"""
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {msg}\n")
    print(f"[{threading.current_thread().name}] [{ts}] {msg}")

def send_telegram_message(msg):
    """텔레그램 메시지 발송"""
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/sendMessage"
    try:
        # requests.post(url, json={"chat_id": CONFIG['CHAT_ID'], "text": msg, "parse_mode": "HTML"}, timeout=5)
        res = kis_request(
            "POST",
            url,
            json={"chat_id": CONFIG['CHAT_ID'], "text": msg, "parse_mode": "HTML"},
            timeout=5
        ) # check

    except Exception as e:
        log_to_file(f"❌ [TELEGRAM] 발송 실패 예외: {e}")

def get_gspread_client():
    """구글 시트 클라이언트 객체 생성"""
    try:
        creds = Credentials.from_service_account_file(
            SERVICE_ACCOUNT, 
            scopes=["https://www.googleapis.com/auth/spreadsheets"]
        )
        return gspread.authorize(creds)
    except Exception as e:
        log_to_file(f"❌ [GSPREAD] 서비스 계정 인증 실패: {e}")
        return None

def sync_sheet_settings():
    """구글 시트 'SETTING' 탭 (가로 헤더 형태)에서 실시간 파라미터 동기화"""
    global LAST_SHEET_LOAD_TIME, LIVE_CONFIG
    now = time.time()

    # 60초 주기 체크
    if now - LAST_SHEET_LOAD_TIME < 60:
        return

    try:
        client = get_gspread_client()
        if not client:
            return

        sheet_id = CONFIG.get("SPREADSHEET_ID")
        doc = client.open_by_key(sheet_id)
        
        # 'SETTING' 워크시트 선택
        setting_ws = doc.worksheet("SETTING")
        
        # 가로 열(Column Header) 기반 데이터 읽기
        records = setting_ws.get_all_records(value_render_option='UNFORMATTED_VALUE')
        if not records:
            return

        # 2행(첫 번째 데이터 행) 추출
        row = records[0]

        # 숫자 파싱 보조 함수 (%, ₩, 쉼표 정화 및 float 변환)
        def parse_num(v, default=0.0):
            if v is None or str(v).strip() == "":
                return default
            try:
                clean_v = str(v).replace("%", "").replace("₩", "").replace(",", "").strip()
                return float(clean_v)
            except ValueError:
                return default

        updated_keys = []

        # 1. HARD_STOP_PERCENT
        if "HARD_STOP_PERCENT" in row:
            val = abs(parse_num(row["HARD_STOP_PERCENT"], 0.5))
            if LIVE_CONFIG.get("HARD_STOP_PERCENT") != val:
                LIVE_CONFIG["HARD_STOP_PERCENT"] = val
                updated_keys.append(f"HardStop={val}%")

        # # 2. TARGET_PROFIT_PERCENT
        # if "TARGET_PROFIT_PERCENT" in row:
        #     LIVE_CONFIG["TARGET_PROFIT_PERCENT"] = parse_num(row["TARGET_PROFIT_PERCENT"], 0.5)

        # # 3. TRAILING_START_PERCENT
        # if "TRAILING_START_PERCENT" in row:
        #     LIVE_CONFIG["TRAILING_START_PERCENT"] = parse_num(row["TRAILING_START_PERCENT"], 1.0)

        # # 4. TRAILING_STOP_PERCENT
        # if "TRAILING_STOP_PERCENT" in row:
        #     LIVE_CONFIG["TRAILING_STOP_PERCENT"] = parse_num(row["TRAILING_STOP_PERCENT"], 0.5)

        # 5. MAX_DAILY_TRADES
        if "MAX_DAILY_TRADES" in row:
            val = int(parse_num(row["MAX_DAILY_TRADES"], 10))
            if LIVE_CONFIG.get("MAX_DAILY_TRADES") != val:
                LIVE_CONFIG["MAX_DAILY_TRADES"] = val
                updated_keys.append(f"MaxTrades={val}")

        # 6. RESERVE_CASH
        if "RESERVE_CASH" in row:
            LIVE_CONFIG["RESERVE_CASH"] = parse_num(row["RESERVE_CASH"], 200000.0)

        # 7. MAX_CONSECUTIVE_LOSS
        if "MAX_CONSECUTIVE_LOSS" in row:
            LIVE_CONFIG["MAX_CONSECUTIVE_LOSS"] = int(parse_num(row["MAX_CONSECUTIVE_LOSS"], 3))

        # 8. CURRENT_MODE
        if "CURRENT_MODE" in row:
            m = str(row["CURRENT_MODE"]).strip().upper()
            if m in ["KOR", "USA", "WAIT"] and LIVE_CONFIG.get("CURRENT_MODE") != m:
                LIVE_CONFIG["CURRENT_MODE"] = m
                updated_keys.append(f"Mode={m}")

        LAST_SHEET_LOAD_TIME = now

        # 로그 출력
        if updated_keys:
            log_to_file(f"🔄 [SETTING] 시트 설정 변경 반영됨: {', '.join(updated_keys)}")
        else:
            log_to_file(f"⚙️ [SETTING] 구글 시트 동기화 확인 (HardStop={LIVE_CONFIG.get('HARD_STOP_PERCENT')}%, 변경사항 없음)")

    except Exception as err:
        log_to_file(f"⚠️ [SETTING] 'SETTING' 탭 불러오기 실패 (기존 설정 유지): {err}")

def log_to_sheet_col(col, trade_log_text):
    """복구됨: 구글 시트 'TRADING' 탭 비동기 로그 기록"""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    try:
        if isinstance(col, str) and col.strip().isalpha():
            c_idx = sum((ord(char.upper()) - ord('A') + 1) * (26 ** i) for i, char in enumerate(reversed(col.strip())))
        else:
            c_idx = int(col)
        c_idx = max(1, c_idx)
    except Exception:
        c_idx = 1

    def _worker(time_stamp, target_col_idx, log_msg):
        try:
            client = get_gspread_client()
            if not client:
                return
            
            sheet = client.open_by_key(CONFIG.get("SPREADSHEET_ID")).worksheet("TRADING")

            existing_row_2 = sheet.row_values(2) or []
            max_len = max(target_col_idx, len(existing_row_2), 16)
            new_row_data = [""] * max_len

            for idx, val in enumerate(existing_row_2):
                new_row_data[idx] = val

            new_row_data[14] = ""  # O열 초기화
            new_row_data[0] = str(time_stamp)
            new_row_data[1] = LIVE_CONFIG.get("MARKET_STATE", "SIMPLE")
            new_row_data[2] = LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
            new_row_data[6] = LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.0)
            new_row_data[target_col_idx - 1] = str(log_msg)

            sheet.insert_row(new_row_data, 2, value_input_option='USER_ENTERED')
        except Exception as err:
            log_to_file(f"❌ [TRADING_SHEET] 'TRADING' 탭 저장 에러: {err}")

    threading.Thread(target=_worker, args=(now_str, c_idx, trade_log_text), daemon=True).start()
    return True

def log_to_all(column, log_msgs):
    """텔레그램, 로컬파일, 구글시트 TRADING 탭 통합 출력"""
    combined_msg = "\n".join(str(m) for m in log_msgs if m) if isinstance(log_msgs, (list, tuple)) else str(log_msgs)
    if not combined_msg:
        return
    send_telegram_message(combined_msg)
    log_to_file(combined_msg)
    log_to_sheet_col(column, combined_msg)

# ==============================================================================
# 3. 텔레그램 대화형 명령 핸들러
# ==============================================================================
def get_telegram_updates(offset=None):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/getUpdates"
    params = {"timeout": 5, "offset": offset}
    try:
        res = requests.get(url, params=params, timeout=10).json()
   
        if res.get("ok"):
            return res.get("result", [])
    except Exception:
        pass
    return []

def handle_telegram_command(text, chat_id):
    global IS_ENGINE_RUNNING, TRADING_SHUTDOWN_TODAY, TODAY_LOSS_COUNT, LIVE_CONFIG
    parts = text.strip().split()
    if not parts:
        return
    cmd = parts[0].lower()

    log_to_file(f"📥 [TELEGRAM] 명령 수신: {text}")

    if cmd in ["/start", "/help", "/도움말"]:
        msg = (
            "<b>🤖 WaveEngine 텔레그램 명령어 안내</b>\n\n"
            "• <b>/status</b> 또는 <b>/상태</b> : 시스템 현황 및 잔고 조회\n"
            "• <b>/mode kor</b> / <b>/mode usa</b> : 매매 시장 모드 변경\n"
            "• <b>/stop</b> : 자동 매매 즉시 중지\n"
            "• <b>/resume</b> : 매매 엔진 재개 및 셧다운 해제\n"
            "• <b>/buy [종목/심볼] [수량 또는 max]</b> : 수동 매수 (/buy TQQQ max)\n"
            "• <b>/sell [종목/심볼] [수량]</b> : 수동 매도"
        )
        send_telegram_message(msg)

    elif cmd in ["/status", "/상태"]:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
        tot, cash, holdings = account_balance(mode=mode, force=True)
        
        h_lines = []
        for tk, data in holdings.items():
            h_lines.append(f"  └ <b>{tk}</b>: {data['qty']}주 (평단: {data['avg_price']:,.2f})")
        h_str = "\n".join(h_lines) if h_lines else "  └ 보유 종목 없음"

        msg = (
            f"<b>📊 WaveEngine 시스템 상태 보고</b>\n\n"
            f"• 매매 모드: <b>{mode}</b>\n"
            f"• 엔진 상태: {'🟢 가동 중' if IS_ENGINE_RUNNING else '🔴 일시 정지'}\n"
            f"• 당일 셧다운: {'🔴 발동됨 (매매불가)' if TRADING_SHUTDOWN_TODAY else '🟢 정상'}\n"
            f"• 총 평가금: <b>{tot:,.2f}</b>\n"
            f"• 주문가능 예수금: <b>{cash:,.2f}</b>\n"
            f"• 현재 보유 잔고:\n{h_str}\n\n"
            f"• 당일 매매 횟수: {TODAY_TRADE_COUNT} 회\n"
            f"• 당일 손절 횟수: {TODAY_LOSS_COUNT} 회"
        )
        send_telegram_message(msg)

    elif cmd == "/mode":
        if len(parts) > 1:
            target_mode = parts[1].upper()
            if target_mode in ["KOR", "USA"]:
                LIVE_CONFIG["CURRENT_MODE"] = target_mode
                log_to_file(f"🔄 [MODE] 사용자 명령어에 의해 매매 모드가 {target_mode}로 변경되었습니다.")
                send_telegram_message(f"✅ 매매 모드가 <b>{target_mode}</b>로 변경되었습니다.")
            else:
                send_telegram_message("❌ 올바른 모드를 입력하세요 (예: /mode kor 또는 /mode usa)")
        else:
            send_telegram_message(f"ℹ️ 현재 매매 모드: <b>{LIVE_CONFIG.get('CURRENT_MODE')}</b>")

    elif cmd in ["/stop", "/중지"]:
        IS_ENGINE_RUNNING = False
        log_to_file("⛔ [ENGINE] 텔레그램 명령으로 자동 매매 엔진 일시 정지")
        send_telegram_message("⛔ <b>자동 매매 엔진이 일시 정지되었습니다.</b>")

    elif cmd in ["/resume", "/재개"]:
        IS_ENGINE_RUNNING = True
        TRADING_SHUTDOWN_TODAY = False
        TODAY_LOSS_COUNT = 0
        log_to_file("▶️ [ENGINE] 텔레그램 명령으로 매매 엔진 재개 및 당일 셧다운 해제")
        send_telegram_message("▶️ <b>자동 매매 엔진 재개 및 당일 셧다운 상태가 해제되었습니다.</b>")

    elif cmd == "/buy":
        if len(parts) >= 3:
            ticker = parts[1].upper()
            mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
            
            # max 입력 시 예수금 기준 최대 가능 수량 자동 계산
            if parts[2].lower() == "max":
                price = fetch_current_price(ticker, mode=mode)
                qty = get_buy_possible_qty(ticker, price, mode=mode, reserve_cash=LIVE_CONFIG.get("RESERVE_CASH", 0))
            else:
                try:
                    qty = int(parts[2])
                except ValueError:
                    qty = 0

            if qty > 0:
                res = execute_order(ticker, "BUY", qty)
                send_telegram_message(f"🛒 <b>[{ticker}]</b> {qty}주 매수 요청: {'✅ 성공' if res else '❌ 실패'}")
            else:
                send_telegram_message(f"❌ <b>[{ticker}]</b> 매수 가능 수량이 부족하거나 수량이 올바르지 않습니다.")
        else:
            send_telegram_message("❌ 사용법: /buy [종목코드/심볼] [수량 또는 max]\n(예: /buy TQQQ max)")

    elif cmd == "/sell":
        if len(parts) >= 3:
            ticker, qty = parts[1].upper(), int(parts[2])
            res = execute_order(ticker, "SELL", qty)
            send_telegram_message(f"💰 <b>[{ticker}]</b> {qty}주 수동 매도 요청: {'✅ 성공' if res else '❌ 실패'}")
        else:
            send_telegram_message("❌ 사용법: /sell [종목코드/심볼] [수량]")

def telegram_command_thread():
    log_to_file("📱 [TELEGRAM] 대화형 폴링 멀티스레드 가동 시작")
    offset = None
    while True:
        try:
            updates = get_telegram_updates(offset)
            for update in updates:
                offset = update["update_id"] + 1
                message = update.get("message", {})
                text = message.get("text", "")
                chat_id = str(message.get("chat", {}).get("id", ""))

                if str(chat_id) == str(CONFIG.get("CHAT_ID")):
                    handle_telegram_command(text, chat_id)
        except Exception as e:
            log_to_file(f"❌ [TELEGRAM] 폴링 스레드 루프 예외: {e}")
        time.sleep(2)

# ==============================================================================
# 4-0. 
# ==============================================================================
def kis_request(method, url, **kwargs):
    """
    한국투자증권 REST API 공통 호출 함수.

    모든 KIS REST API 요청은 이 함수를 통과합니다.

    기능:
    1. 여러 스레드의 KIS API 호출 직렬화
    2. 호출 간 최소 0.06초 간격 확보
    3. 전체 호출 횟수 통계
    4. 호출 로그/디버깅 기반 제공

    주의:
    - 자동 retry를 하지 않습니다.
    - retry를 자동으로 넣으면 유량 제한을 오히려 악화시킬 수 있습니다.
    """
    global KIS_LAST_REQUEST_TIME
    global KIS_REQUEST_COUNT
    global KIS_LAST_REQUEST_TS

    method = method.upper()

    # KIS API 호출 전체를 하나의 Lock으로 직렬화
    with KIS_API_LOCK:

        now = time.monotonic()
        elapsed = now - KIS_LAST_REQUEST_TIME

        if elapsed < KIS_MIN_REQUEST_INTERVAL:
            sleep_time = KIS_MIN_REQUEST_INTERVAL - elapsed
            time.sleep(sleep_time)

        request_start = time.monotonic()

        try:
            response = requests.request(
                method,
                url,
                **kwargs
            )

            KIS_LAST_REQUEST_TIME = time.monotonic()
            KIS_LAST_REQUEST_TS = time.time()
            KIS_REQUEST_COUNT += 1

            elapsed_ms = (time.monotonic() - request_start) * 1000

            # log_to_file(
            #     f"📡 [KIS API] {method} {url} "
            #     f"status={response.status_code} "
            #     f"elapsed={elapsed_ms:.0f}ms "
            #     f"count={KIS_REQUEST_COUNT}"
            # )

            # KIS 유량 초과/접근 거부 감시
            if response.status_code == 403:
                log_to_file(
                    "🚨 [KIS API] HTTP 403 발생 - "
                    "유량 제한 또는 접근 거부 여부를 확인하세요."
                )

            return response

        except Exception as e:
            KIS_LAST_REQUEST_TIME = time.monotonic()

            log_to_file(
                f"❌ [KIS API] {method} 요청 실패: {url} / {e}"
            )
            raise
# ==============================================================================
# 4. 통합 증권 API 레이어
# ==============================================================================
def get_access_token():
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME
    if ACCESS_TOKEN and time.time() < TOKEN_EXPIRE_TIME - 600:
        return ACCESS_TOKEN
    
    url = f"{CONFIG.get('URL_BASE')}/oauth2/tokenP"
    body = {"grant_type": "client_credentials", "appkey": CONFIG.get("APP_KEY"), "appsecret": CONFIG.get("APP_SECRET")}
    try:
        # res = requests.post(url, json=body, timeout=5)
        res = kis_request(
            "POST",
            url,
            json=body,
            timeout=5
        )
        if res.status_code == 200 and res.text.strip():
            res_json = res.json()
            ACCESS_TOKEN = res_json["access_token"]
            TOKEN_EXPIRE_TIME = time.time() + int(res_json.get("expires_in", 86400))
            log_to_file("🔑 [AUTH] 한국투자증권 API AccessToken 발급 완료")
            return ACCESS_TOKEN
    except Exception as e:
        log_to_file(f"❌ [AUTH] 토큰 발급 예외 발생: {e}")
    return None

def build_headers(tr_id):
    tok = get_access_token()
    if not tok:
        return None
    return {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appkey": CONFIG["APP_KEY"],
        "appsecret": CONFIG["APP_SECRET"],
        "tr_id": tr_id,
        "custtype": "P"
    }

def account_balance(mode=None, force=False):
    global BALANCE_CACHE
    if not mode:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")

    now = time.time()
    cache = BALANCE_CACHE.get(mode, {"timestamp": 0, "total_eval": 0, "cash": 0, "holdings": {}})
    if not force and (now - cache["timestamp"] < 3):
        return cache["total_eval"], cache["cash"], cache["holdings"]

    tok = get_access_token()
    if not tok:
        return cache["total_eval"], cache["cash"], cache["holdings"]

    is_mock = "openapivts" in CONFIG.get("URL_BASE", "")

    try:
        if mode == "USA":
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-balance"
            headers = build_headers("VTTS3012R" if is_mock else "TTTS3012R")
            params = {
                "CANO": CONFIG["CANO"],
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "OVRS_EXCG_CD": "NASD",
                "TR_CRCY_CD": "USD",
                "CTX_AREA_FK200": "", "CTX_AREA_NK200": ""
            }
            # res = requests.get(url, headers=headers, params=params, timeout=10).json()
            res = kis_request(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=10
            ).json()
                        
            if res.get("rt_cd") != "0":
                log_to_file(f"⚠️ [USA] 계좌 잔고 조회 응답 실패: {res.get('msg1')}")
                return cache["total_eval"], cache["cash"], cache["holdings"]

            out2 = res.get("output2", [{}])[0] if isinstance(res.get("output2"), list) else res.get("output2", {})
            total_eval = float(out2.get("frcr_evlu_amt_smtl") or 0)
            cash = float(out2.get("ovrs_ord_psbl_amt") or out2.get("frcr_dnca_amt_smtl") or 0)

            holdings = {}
            for item in res.get("output1", []):
                qty = int(float(item.get("ovrs_ccls_qty") or item.get("ord_psbl_qty") or item.get("hldg_qty") or 0))
                if qty <= 0:
                    continue
                ticker = (item.get("ovrs_pdno") or item.get("pdno", "")).upper().strip()
                holdings[ticker] = {
                    "ticker": ticker,
                    "qty": qty,
                    "avg_price": float(item.get("pchs_avg_pric") or 0),
                    "current_price": float(item.get("now_pric2") or 0)
                }

        else:  # KOR
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-balance"
            headers = build_headers("VTTC8434R" if is_mock else "TTTC8434R")
            params = {
                "CANO": CONFIG["CANO"],
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "AFHR_FLPR_YN": "N", "OFL_YN": "", "INQR_DVSN": "02", "UNPR_DVSN": "01",
                "FUND_STTL_ICLD_YN": "N", "FNCG_AMT_AUTO_RDPT_YN": "N",
                "PRCS_DVSN": "00", "CTX_AREA_FK100": "", "CTX_AREA_NK100": ""
            }
            # res = requests.get(url, headers=headers, params=params, timeout=10).json()
            res = kis_request(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=10
            ).json() # check

            if res.get("rt_cd") != "0":
                log_to_file(f"⚠️ [KOR] 계좌 잔고 조회 응답 실패: {res.get('msg1')}")
                return cache["total_eval"], cache["cash"], cache["holdings"]

            out2 = res.get("output2", [{}])[0] if isinstance(res.get("output2"), list) else res.get("output2", {})
            total_eval = float(out2.get("tot_evlu_amt") or 0)
            cash = float(out2.get("dnca_tot_amt") or 0)

            holdings = {}
            for item in res.get("output1", []):
                qty = int(float(item.get("hldg_qty") or 0))
                if qty <= 0:
                    continue
                ticker = str(item.get("pdno", "")).strip()
                holdings[ticker] = {
                    "ticker": ticker,
                    "qty": qty,
                    "avg_price": float(item.get("pprc") or 0),
                    "current_price": float(item.get("prpr") or 0)
                }

        BALANCE_CACHE[mode] = {"timestamp": time.time(), "total_eval": total_eval, "cash": cash, "holdings": holdings}
        return total_eval, cash, holdings
    except Exception as e:
        log_to_file(f"❌ [{mode}] 계좌 잔고 조회 예외: {e}")
        return cache["total_eval"], cache["cash"], cache["holdings"]

def fetch_current_price(ticker, mode="KOR"):
    headers = build_headers("FHKST01010100" if mode == "KOR" else "HHDFS00000300")
    if not headers:
        return 0.0

    ticker_clean = str(ticker).upper().strip()
    if mode == "KOR":
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-price"
        params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker_clean}
    else:
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-price/v1/quotations/price"
        excd = "AMS" if ticker_clean in ("SOXL", "SOXS") else "NAS"
        params = {"AUTH": "", "EXCD": excd, "SYMB": ticker_clean}

    try:
        # res = requests.get(url, headers=headers, params=params, timeout=5).json()
        res = kis_request(
            "GET",
            url,
            headers=headers,
            params=params,
            timeout=5
        ).json()
                
        if res.get("rt_cd") == "0":
            out = res.get("output", {})
            return float(out.get("stck_prpr") if mode == "KOR" else out.get("last", 0))
    except Exception as e:
        log_to_file(f"❌ [PRICE] 현재가 조회 실패 ({ticker}): {e}")
    return 0.0

def fetch_market_dataframe(ticker, mode="KOR"):
    if mode == "KOR":
        headers = build_headers("FHKST03010230")
        if not headers:
            return pd.DataFrame()
        now = datetime.now()
        params = {
            "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker,
            "FID_INPUT_DATE_1": now.strftime("%Y%m%d"),
            "FID_INPUT_HOUR_1": now.strftime("%H%M%S"),
            "FID_PW_DATA_INCU_YN": "Y", "FID_FAKE_TICK_INCU_YN": "N"
        }
        try:
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice"
            # res = requests.get(url, headers=headers, params=params, timeout=5).json()
            res = kis_request(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=5
            ).json()

            if res.get("rt_cd") == "0" and res.get("output2"):
                df = pd.DataFrame(res["output2"])
                for col in ["stck_prpr", "cntg_vol"]:
                    if col in df.columns:
                        df[col] = pd.to_numeric(df[col], errors="coerce")
                return df.iloc[::-1].reset_index(drop=True)
        except Exception as e:
            log_to_file(f"⚠️ [KOR] 분봉 데이터 수집 에러 ({ticker}): {e}")
        return pd.DataFrame()

    else:  # USA Virtual DataFrame
        price = fetch_current_price(ticker, mode="USA")
        if price <= 0:
            return pd.DataFrame()

        USA_PRICE_BUFFER.setdefault(ticker, [])
        now = datetime.now()
        minute_key = now.strftime("%Y%m%d%H%M")

        if USA_PRICE_BUFFER[ticker]:
            last = USA_PRICE_BUFFER[ticker][-1]
            if (last["stck_bsop_date"] + last["stck_cntg_hour"][:4]) == minute_key:
                return pd.DataFrame(USA_PRICE_BUFFER[ticker])

        USA_PRICE_BUFFER[ticker].append({
            "stck_bsop_date": now.strftime("%Y%m%d"),
            "stck_cntg_hour": now.strftime("%H%M00"),
            "stck_prpr": price
        })
        if len(USA_PRICE_BUFFER[ticker]) > MAX_BUFFER_LEN:
            USA_PRICE_BUFFER[ticker].pop(0)

        return pd.DataFrame(USA_PRICE_BUFFER[ticker])

def get_buy_possible_qty(ticker, current_price, mode="KOR", reserve_cash=0):
    if current_price <= 0:
        return 0

    ticker = str(ticker).upper().strip()
    if mode == "KOR":
        tr_id = "TTTC8908R"
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-psbl-order"
        params = {
            "CANO": CONFIG["CANO"], "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "PDNO": ticker, "ORD_UNPR": str(int(current_price)), "ORD_DVSN": "01",
            "CMA_EVLU_AMT_ICLD_YN": "N", "OVRS_ICLD_YN": "N"
        }
    else:
        tr_id = "TTTS3007R"
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-psamount"
        exchange = "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"
        params = {
            "CANO": CONFIG["CANO"], "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "OVRS_EXCG_CD": exchange, "OVRS_ORD_UNPR": f"{current_price:.4f}", "ITEM_CD": ticker
        }

    headers = build_headers(tr_id)
    if not headers:
        return 0

    try:
        # res = requests.get(url, headers=headers, params=params, timeout=5).json()
        res = kis_request(
            "GET",
            url,
            headers=headers,
            params=params,
            timeout=5
        ).json()
                
        if res.get("rt_cd") != "0":
            log_to_file(f"⚠️ [ORDER_QTY] 매수가능 수량 조회 실패: {res.get('msg1')}")
            return 0

        out = res.get("output", {})
        if mode == "KOR":
            original_qty = int(out.get("nrcvb_buy_qty", 0))
        else:
            original_qty = int(float(out.get("max_ord_psbl_qty") or out.get("ovrs_max_ord_psbl_qty") or 0))

        reserve_qty = int(reserve_cash // current_price) if current_price > 0 else 0
        return max(0, original_qty - reserve_qty)
    except Exception as e:
        log_to_file(f"❌ [ORDER_QTY] 매수가능 수량 계산 예외 ({ticker}): {e}")
        return 0

def execute_order(ticker, side, qty, order_price=None):
# def execute_order(ticker, side, qty):
    """국내/미국 매수/매도 통합 주문 실행 (장외 테스트 모드 분기 처리)"""
    global TODAY_TRADE_COUNT, LAST_ORDER_TIMESTAMP

    if not qty or int(qty) <= 0:
        log_to_file(f"⚠️ [EXECUTE] 수량 미달로 주문 취소: {ticker} ({qty}주)")
        return False
    qty = int(qty)

    is_usa = ticker in (USA_LEV, USA_INV)
    max_day_tr = int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 100))

    if side == "BUY":
        if TRADING_SHUTDOWN_TODAY:
            log_to_file(f"🛑 [EXECUTE] 당일 셧다운 상태로 매수 불가: {ticker}")
            return False
        if not is_usa and datetime.now().time() >= dtime(15, 20) and not FORCE_RUN_OUTSIDE_MARKET:
            log_to_file("⏳ [EXECUTE] 장 마감 직전(15:20 이후) 매수 제한")
            return False
        if TODAY_TRADE_COUNT >= max_day_tr:
            log_to_file(f"🛑 [EXECUTE] 당일 최대 거래 횟수 초과 ({TODAY_TRADE_COUNT}/{max_day_tr})")
            return False

    # --------------------------------------------------------------------------
    # 🧪 FORCE_RUN_OUTSIDE_MARKET = True 일 때 장외 모의 테스트 가상 주문 처리
    # --------------------------------------------------------------------------
    if FORCE_RUN_OUTSIDE_MARKET:
        TODAY_TRADE_COUNT += 1
        LAST_ORDER_TIMESTAMP = time.time()
        LIVE_CONFIG["LAST_ORDER_TIME"] = LAST_ORDER_TIMESTAMP
        LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH" if (side == "BUY" and ticker in (KOR_LEV, USA_LEV)) else \
                                          "BEARISH" if (side == "BUY" and ticker in (KOR_INV, USA_INV)) else "NEUTRAL"

        side_kor = "🟢▶️ [TEST] 가상 매수" if side == "BUY" else "🔴◀️ [TEST] 가상 매도"
        log_to_all(COL_SUMM, f"{side_kor} 성공 (장외 테스트): {ticker} ({qty}주)")
        return True

    # --------------------------------------------------------------------------
    # 🚀 실시간 장중 실제 증권사 API 주문 전송
    # --------------------------------------------------------------------------
    TODAY_TRADE_COUNT += 1
    
    if not is_usa:
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
        tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"
        data = {
            "CANO": CONFIG.get("CANO"), "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "PDNO": ticker, "ORD_DVSN": "01", "ORD_QTY": str(qty), "ORD_UNPR": "0"
        }
    # else:
    #     url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/order"
    #     tr_id = "TTTT1002U" if side == "BUY" else "TTTT1006U"
    #     exchange = "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"
    #     price = fetch_current_price(ticker, mode="USA")
    #     if price <= 0:
    #         log_to_file(f"❌ [EXECUTE] 시세 조회 실패로 미국주식 주문 취소: {ticker}")
    #         TODAY_TRADE_COUNT = max(0, TODAY_TRADE_COUNT - 1)
    #         return False

    #     data = {
    #         "CANO": CONFIG.get("CANO"), "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
    #         "OVRS_EXCG_CD": exchange, "PDNO": ticker, "ORD_QTY": str(qty),
    #         "OVRS_ORD_UNPR": f"{price:.2f}", "ORD_SVR_DVSN_CD": "0", "ORD_DVSN": "00"
    #     }
    else:
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/order"
        tr_id = "TTTT1002U" if side == "BUY" else "TTTT1006U"

        exchange = (
            "AMEX"
            if ticker in ("SOXL", "SOXS")
            else "NASD"
        )

        # 이미 가격을 전달받았다면 재조회하지 않음
        if order_price is not None and order_price > 0:
            price = float(order_price)
        else:
            price = fetch_current_price(
                ticker,
                mode="USA"
            )

        if price <= 0:
            log_to_file(
                f"❌ [EXECUTE] 시세 조회 실패로 "
                f"미국주식 주문 취소: {ticker}"
            )

            TODAY_TRADE_COUNT = max(
                0,
                TODAY_TRADE_COUNT - 1
            )

            return False

        data = {
            "CANO": CONFIG.get("CANO"),
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "OVRS_EXCG_CD": exchange,
            "PDNO": ticker,
            "ORD_QTY": str(qty),
            "OVRS_ORD_UNPR": f"{price:.2f}",
            "ORD_SVR_DVSN_CD": "0",
            "ORD_DVSN": "00"
        }

    headers = build_headers(tr_id)
    try:
        # res = requests.post(url, headers=headers, json=data, timeout=10).json()
        res = kis_request(
            "POST",
            url,
            json=data,
            timeout=10
        ).json() # check.

        if res.get("rt_cd") == "0":
            LAST_ORDER_TIMESTAMP = time.time()
            LIVE_CONFIG["LAST_ORDER_TIME"] = LAST_ORDER_TIMESTAMP
            LIVE_CONFIG["CURRENT_POSITION"] = "BULLISH" if (side == "BUY" and ticker in (KOR_LEV, USA_LEV)) else \
                                              "BEARISH" if (side == "BUY" and ticker in (KOR_INV, USA_INV)) else "NEUTRAL"

            side_kor = "🟢▶️ 매수" if side == "BUY" else "🔴◀️ 매도"
            log_to_all(COL_SUMM, f"{side_kor} 성공: {ticker} ({qty}주)")
            return True
        else:
            log_to_file(f"❌ [ORDER_FAIL] 주문 전송 실패 ({ticker}): {res.get('msg1')}")
            TODAY_TRADE_COUNT = max(0, TODAY_TRADE_COUNT - 1)
    except Exception as e:
        log_to_file(f"❌ [ORDER_EXCEPT] 주문 실행 예외 ({ticker}): {e}")
        TODAY_TRADE_COUNT = max(0, TODAY_TRADE_COUNT - 1)

    return False

# ==============================================================================
# 5. 퀀트 분석 및 매매 결정 엔진
# ==============================================================================
def master_quant_engine(df: pd.DataFrame) -> dict:

    # ★ 1. 루프가 돌 때마다 시트 동기화 시도 (60초 주기 조건 체크)
    sync_sheet_settings()

    #
    if df is None or len(df) < 3:
        return {"MARKET_STATE": "SIMPLE", "TREND_DIRECTION": "NEUTRAL", "REASON": "⚠️ 데이터 부족"}

    price_col = next((c for c in ["stck_prpr", "close"] if c in df.columns), None)
    if not price_col:
        return {"MARKET_STATE": "SIMPLE", "TREND_DIRECTION": "NEUTRAL", "REASON": "⚠️ 종가 컬럼 없음"}

    closes = pd.to_numeric(df[price_col], errors="coerce").dropna()
    if len(closes) < 3:
        return {"MARKET_STATE": "SIMPLE", "TREND_DIRECTION": "NEUTRAL", "REASON": "⚠️ 데이터 수량 부족"}

    c1, c2, c3 = float(closes.iloc[-1]), float(closes.iloc[-2]), float(closes.iloc[-3])

    if c1 > c2 > c3:
        signal, reason = "BULLISH", f"📈 3봉 연속 상승 ({c3:.2f} -> {c2:.2f} -> {c1:.2f})"
    elif c1 < c2 < c3:
        signal, reason = "BEARISH", f"📉 3봉 연속 하락 ({c3:.2f} -> {c2:.2f} -> {c1:.2f})"
    else:
        signal, reason = "NEUTRAL", "➡️ 관망 (횡보)"

    LIVE_CONFIG["MARKET_STATE"] = "SIMPLE"
    LIVE_CONFIG["TREND_DIRECTION"] = signal

    return {"MARKET_STATE": "SIMPLE", "TREND_DIRECTION": signal, "REASON": reason}

# ==============================================================================
# 6. 판단
# ==============================================================================
def execute_decision(signal):
    """
    퀀트 신호(BULLISH / BEARISH / NEUTRAL)에 따른 안전한 스위칭 매매 실행
    """
    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV

    _, cash, holdings = account_balance(mode=mode, force=True)

    lev_qty = holdings.get(target_lev, {}).get("qty", 0)
    inv_qty = holdings.get(target_inv, {}).get("qty", 0)

    # --------------------------------------------------------------------------
    # 1. 관망 신호 (NEUTRAL): 보유 중인 레버리지/인버스 전량 청산
    # --------------------------------------------------------------------------
    if signal == "NEUTRAL":
        if lev_qty > 0:
            log_to_file(f"🧹 [DECISION] 관망 전환으로 청산: {target_lev} ({lev_qty}주)")
            execute_order(target_lev, "SELL", lev_qty)
        if inv_qty > 0:
            log_to_file(f"🧹 [DECISION] 관망 전환으로 청산: {target_inv} ({inv_qty}주)")
            execute_order(target_inv, "SELL", inv_qty)

    # --------------------------------------------------------------------------
    # 2. 상승 신호 (BULLISH): 인버스 보유 시 매도 후 -> 레버리지 매수
    # --------------------------------------------------------------------------
    elif signal == "BULLISH":
        if lev_qty > 0:
            return  # 이미 레버리지 보유 중이면 유지

        # 반대 종목(인버스) 보유 중인 경우 스위칭 매도
        if inv_qty > 0:
            log_to_file(f"🔄 [DECISION] 스위칭 매도 실행: {target_inv} ({inv_qty}주)")
            sell_ok = execute_order(target_inv, "SELL", inv_qty)
            
            if not sell_ok:
                log_to_file(f"❌ [DECISION] {target_inv} 매도 실패로 인해 매수 스위칭을 중단합니다.")
                return

            # 증권사 체결 처리 및 예수금 동기화 대기 (1.5초)
            time.sleep(1.5)

        # 레버리지 매수 진행
        price = fetch_current_price(target_lev, mode=mode)
        buy_qty = get_buy_possible_qty(target_lev, price, mode=mode, reserve_cash=LIVE_CONFIG.get("RESERVE_CASH", 0))
        
        if buy_qty > 0:
            log_to_file(f"📈 [DECISION] 레버리지 스위칭 매수: {target_lev} ({buy_qty}주)")
            execute_order(target_lev, "BUY", buy_qty)
        else:
            log_to_file(f"⚠️ [DECISION] {target_lev} 매수 가능 수량이 0주로 계산되어 매수를 진행하지 않습니다.")

    # --------------------------------------------------------------------------
    # 3. 하락 신호 (BEARISH): 레버리지 보유 시 매도 후 -> 인버스 매수
    # --------------------------------------------------------------------------
    elif signal == "BEARISH":
        if inv_qty > 0:
            return  # 이미 인버스 보유 중이면 유지

        # 반대 종목(레버리지) 보유 중인 경우 스위칭 매도
        if lev_qty > 0:
            log_to_file(f"🔄 [DECISION] 스위칭 매도 실행: {target_lev} ({lev_qty}주)")
            sell_ok = execute_order(target_lev, "SELL", lev_qty)
            
            if not sell_ok:
                log_to_file(f"❌ [DECISION] {target_lev} 매도 실패로 인해 매수 스위칭을 중단합니다.")
                return

            # 증권사 체결 처리 및 예수금 동기화 대기 (1.5초)
            time.sleep(1.5)

        # 인버스 매수 진행
        price = fetch_current_price(target_inv, mode=mode)
        buy_qty = get_buy_possible_qty(target_inv, price, mode=mode, reserve_cash=LIVE_CONFIG.get("RESERVE_CASH", 0))
        
        if buy_qty > 0:
            log_to_file(f"📉 [DECISION] 인버스 스위칭 매수: {target_inv} ({buy_qty}주)")
            execute_order(target_inv, "BUY", buy_qty)
        else:
            log_to_file(f"⚠️ [DECISION] {target_inv} 매수 가능 수량이 0주로 계산되어 매수를 진행하지 않습니다.")

# ==============================================================================
# 6-2. 
# ==============================================================================
from datetime import datetime
import zoneinfo  # Python 3.9+ 표준 라이브러리

def check_market_time():
    """
    장마감 임박 시 보유 포지션 강제 청산 체크 (서머타임 자동 감지)
    """
    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")

    # 1. 국내장: 한국 시간(KST) 기준 체크 (15:15 ~ 15:30)
    now_kst = datetime.now(zoneinfo.ZoneInfo("Asia/Seoul"))
    kst_str = now_kst.strftime("%H%M")

    if mode == "KOR" and "1515" <= kst_str <= "1530":
        log_to_all(COL_SUMM, "⏰ [장마감 청산] 국내장 마감 임박 (15:15) -> 보유 포지션 전량 청산")
        execute_decision("NEUTRAL")
        LIVE_CONFIG["CURRENT_MODE"] = "WAIT"
        return False

    # 2. 미국장: 뉴욕 현지 시간(ET) 기준 체크 (서머타임 자동 반영)
    now_ny = datetime.now(zoneinfo.ZoneInfo("America/New_York"))
    ny_str = now_ny.strftime("%H%M")

    # 뉴욕 현지 시각 15:45 ~ 16:00 사이 (미국장 마감 15분 전)
    if mode == "USA" and "1545" <= ny_str <= "1600":
        log_to_all(COL_SUMM, f"⏰ [장마감 청산] 미국장 마감 임박 (뉴욕 현지 {now_ny.strftime('%H:%M')}) -> 보유 포지션 전량 청산")
        execute_decision("NEUTRAL")
        LIVE_CONFIG["CURRENT_MODE"] = "WAIT"
        return False

    return True


# ==============================================================================
# 7. 장마감 청산 함수
# ==============================================================================
def update_hybrid_market_mode():
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV
    
    now = datetime.now()
    t = now.strftime("%H%M")
    weekday = now.weekday()  # 0:월, 1:화, 2:수, 3:목, 4:금, 5:토, 6:일

    # ★ 1. 토요일(5) 또는 일요일(6)이면 무조건 WAIT(휴식) 모드 유지
    if weekday >= 5:
        if CURRENT_MODE != "WAIT":
            CURRENT_MODE = "WAIT"
            LIVE_CONFIG["CURRENT_MODE"] = "WAIT"
            log_to_file("☕ [MODE] 주말(토/일) 휴장으로 WAIT 모드로 진입합니다.")
        return

    # ★ 2. 평일 시간대별 모드 전환
    if "0900" <= t <= "1530":
        if CURRENT_MODE != "KOR":
            CURRENT_MODE, CURRENT_LEV, CURRENT_INV = "KOR", KOR_LEV, KOR_INV
            LIVE_CONFIG["CURRENT_MODE"] = "KOR"
            log_to_file("🇰🇷 [MODE] KOR 모드로 자동 전환되었습니다.")
    elif ("1600" <= t <= "2359") or ("0000" <= t < "0700"):
        if CURRENT_MODE != "USA":
            CURRENT_MODE, CURRENT_LEV, CURRENT_INV = "USA", USA_LEV, USA_INV
            LIVE_CONFIG["CURRENT_MODE"] = "USA"
            log_to_file("🇺🇸 [MODE] USA 모드로 자동 전환되었습니다.")
    else:
        if CURRENT_MODE != "WAIT":
            CURRENT_MODE = "WAIT"
            LIVE_CONFIG["CURRENT_MODE"] = "WAIT"
            log_to_file("⏳ [MODE] 장외 휴식 시간(WAIT 모드)으로 진입했습니다.")

# ==============================================================================
# 6. 실시간 백그라운드 멀티스레드 루프
# ==============================================================================
def data_thread():
    log_to_file("🤖 [DATA_THREAD] 통합 데이터 분석 및 퀀트 매매 스레드 가동 시작")
    while True:
        try:
            # 1. 구글 시트 'SETTING' 탭에서 주기적으로 설정값 읽어오기
            sync_sheet_settings()

            # 2. 시장 모드 업데이트
            update_hybrid_market_mode()

            # ★ 3. 장마감 임박 강제 청산 체크 추가 ★
            if not FORCE_RUN_OUTSIDE_MARKET:
                if not check_market_time():
                    time.sleep(60)
                    continue

            mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
            if mode == "WAIT" and not FORCE_RUN_OUTSIDE_MARKET:
                time.sleep(60)
                continue

            if not IS_ENGINE_RUNNING or TRADING_SHUTDOWN_TODAY:
                time.sleep(60)
                continue

            df_lev = fetch_market_dataframe(CURRENT_LEV, mode=mode)
            if df_lev is None or df_lev.empty or len(df_lev) < 3:
                time.sleep(60)
                continue

            quant_result = master_quant_engine(df_lev)
            # TRADING 탭 및 텔레그램, 로그 파일 기록
            log_to_all(COL_SUMM, f"🔍 [QUANT]\n{quant_result}")

            execute_decision(quant_result.get("TREND_DIRECTION", "NEUTRAL"))
            time.sleep(60)

        except Exception as e:
            log_to_file(f"❌ [DATA_THREAD] 메인 루프 예외 발생: {e}\n{traceback.format_exc()}")
            time.sleep(60)

def stop_loss_thread():
    global TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, TODAY_NET_RETURN
    log_to_file("🛡️ [STOP_LOSS] 초고속 손절 감시 멀티스레드 가동 시작 (10초 주기)")

    while True:
        try:
            if not IS_ENGINE_RUNNING:
                time.sleep(5)
                continue

            mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
            if mode == "WAIT" and not FORCE_RUN_OUTSIDE_MARKET:
                time.sleep(10)
                continue

            _, _, holdings = account_balance(mode=mode, force=True)
            if not holdings:
                time.sleep(10)
                continue

            hard_stop = -abs(float(LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.0)))

            for ticker in [CURRENT_LEV, CURRENT_INV]:
                if ticker not in holdings:
                    continue

                info = holdings[ticker]
                qty = info.get("qty", 0)
                pprice = info.get("avg_price", 0)
                cprice = info.get("current_price", pprice)

                if qty <= 0 or pprice <= 0:
                    continue

                ret = ((cprice - pprice) / pprice) * 100.0
                if ret <= hard_stop:
                    log_to_all(COL_SUMM, f"🚨 [HARD_STOP] 손절 기준 초과 발동: {ticker} ({ret:.2f}%) 전량 청산 실행")
                    execute_order(ticker, "SELL", qty)
                    TODAY_LOSS_COUNT += 1
                    TODAY_TOTAL_LOSS_COUNT += 1
                    TODAY_NET_RETURN += ret

                    if TODAY_LOSS_COUNT >= int(LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 3)):
                        TRADING_SHUTDOWN_TODAY = True
                        log_to_all(COL_SUMM, "🛑 [RISK_CONTROL] 당일 연속 손절 한도 도달로 오늘 매매를 전면 중단합니다.")

        except Exception as e:
            log_to_file(f"❌ [STOP_LOSS] 손절 감시 루프 예외: {e}")

        time.sleep(10)

# ==============================================================================
# 7. 메인 진입점
# ==============================================================================
if __name__ == "__main__":
    t_data = threading.Thread(target=data_thread, name="DataThread", daemon=True)
    t_stop = threading.Thread(target=stop_loss_thread, name="StopLossThread", daemon=True)
    t_tele = threading.Thread(target=telegram_command_thread, name="TelegramThread", daemon=True)

    t_data.start()
    t_stop.start()
    t_tele.start()

    log_to_file("🚀 [SYSTEM] WaveEngine의 모든 백그라운드 멀티스레드가 정상 가동되었습니다.")

    while True:
        time.sleep(1)