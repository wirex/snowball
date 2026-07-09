# -*- coding: utf-8 -*-
import os
import sys
import time
import json
import requests
import threading
from datetime import datetime

sys.stdout.reconfigure(line_buffering=True)

CONFIG_PATH = '/root/trading/config.json'
STATE_PATH = '/root/trading/trading_state.json'
LOG_FILE = "/root/trading/server.log"

# ==============================================================================
# 🔍 config.json 통합 자동 탐색 엔진
# ==============================================================================
def load_config():
    search_paths = [
        '/root/trading/config.json',
        '/root/upbit/config.json',
        '/root/engine/config.json',
        '/root/newsbot/config.json',
        '/root/config.json',
        'config.json'
    ]
    
    for path in search_paths:
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if data.get('URL_BASE'):
                        print(f"🟢 [성공] 설정 파일 로드 완료: {path}")
                        return data
            except Exception as e:
                print(f"⚠️ 파일 읽기 실패: {path}, 에러: {e}")
    
    raise FileNotFoundError("❌ URL_BASE가 포함된 올바른 config.json을 찾을 수 없습니다!")

CONFIG = load_config()
ACCESS_TOKEN = ""

def log_to_file(msg):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {msg}\n")
    print(f"[{timestamp}] {msg}")

def load_state():
    default_state = {
        "consecutive_loss_days": 0, 
        "last_trade_date": "",
        "POSITION": "CASH",  # CASH, KOR_LEV, KOR_INV, USA_LONG, USA_SHORT
        "BUY_PRICE": 0.0,
        "PEAK_PRICE": 0.0,
        "QUANTITY": 0,
        "IS_SIMULATION": False,
        "IS_RUNNING": False,
        "TODAY_BUY_COUNT": 0,
        "TODAY_SELL_COUNT": 0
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
        "POSITION": POSITION,
        "BUY_PRICE": BUY_PRICE,
        "PEAK_PRICE": PEAK_PRICE,
        "QUANTITY": QUANTITY,
        "IS_SIMULATION": IS_SIMULATION,
        "IS_RUNNING": IS_RUNNING,
        "TODAY_BUY_COUNT": TODAY_BUY_COUNT,
        "TODAY_SELL_COUNT": TODAY_SELL_COUNT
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
TODAY_DATE = datetime.now().strftime("%Y-%m-%d")

# ==============================================================================
# 💰 한국투자증권 API 연동 핵심 함수
# ==============================================================================

# ==============================================================================
# 💰 한국투자증권 API 연동 핵심 함수 (초고속 메모리 캐싱 및 토큰 재사용 패치 완료)
# ==============================================================================

def get_access_token():
    global ACCESS_TOKEN, CONFIG
    
    # 1. 메모리에 이미 10자 이상의 유효한 토큰이 탑재되어 있다면 서버에 요청하지 않고 즉시 반환
    if ACCESS_TOKEN and len(ACCESS_TOKEN) > 10:
        return ACCESS_TOKEN

    # 2. 메모리에 없다면 파일(.txt)에 캐싱된 토큰이 있는지 체크
    token_paths = ['/root/trading/token.txt', 'token.txt']
    for p in token_paths:
        if os.path.exists(p):
            try:
                with open(p, 'r', encoding='utf-8') as f:
                    t_data = f.read().strip()
                if len(t_data) > 10:
                    ACCESS_TOKEN = t_data
                    return ACCESS_TOKEN
            except: pass

    # 3. 파일에도 전혀 없다면 그때 비로소 한투 서버에 정식 신규 발급 요청
    base_url = CONFIG.get('URL_BASE')
    if not base_url:
        return None
    url = f"{base_url}/oauth2/tokenP"
    headers = {"content-type": "application/json"}
    
    app_key = CONFIG.get('HANTU_APPKEY', CONFIG.get('APP_KEY'))
    app_secret = CONFIG.get('HANTU_APPSECRET', CONFIG.get('APP_SECRET'))
    body = {"grant_type": "client_credentials", "appkey": app_key, "appsecret": app_secret}
    
    try:
        res = requests.post(url, headers=headers, data=json.dumps(body), timeout=5)
        res_json = res.json()
        token = res_json.get("access_token")
        if token:
            ACCESS_TOKEN = token
            # 다음에 엔진을 재시작해도 재사용할 수 있도록 파일에 백업 저장
            for p in token_paths:
                try:
                    with open(p, 'w', encoding='utf-8') as f: f.write(ACCESS_TOKEN)
                except: pass
            return ACCESS_TOKEN
    except Exception as e:
        log_to_file(f"⚠️ 토큰 신규 발급 실패 에러: {e}")
    
    return None


def get_current_price_kor(ticker):
    # 🚨 [개선] 매번 발급받지 않고 전역 변수에서 초고속 로드
    tok = get_access_token()
    if not tok: return None

    base_url = CONFIG.get('URL_BASE')
    if not base_url: return None
    url = f"{base_url}/uapi/domestic-stock/v1/quotations/inquire-price"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}", # 👈 최적화 적용
        "appKey": CONFIG['APP_KEY'], "appSecret": CONFIG['APP_SECRET'],
        "tr_id": "FHKST01010100"
    }
    params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": ticker}
    try:
        res = requests.get(url, headers=headers, params=params, timeout=5).json()
        return float(res['output']['stck_prpr'])
    except:
        return None


def get_current_price_usa(ticker):
    tok = get_access_token()
    if not tok:
        return None

    # 한국 시간 기준 프리마켓 기간 체크
    from datetime import datetime, timezone, timedelta
    KST = timezone(timedelta(hours=9))
    now_kst = datetime.now(timezone.utc).astimezone(KST)
    current_min = now_kst.hour * 60 + now_kst.minute
    
    is_pre_market = (17 * 60 <= current_min < 22 * 60 + 30)

    # 🚨 [핵심 교정] 프리마켓 시간대에는 무조건 주간/시외 통합 코드인 'AMS'로 조회해야 
    # 데이터가 빈 값으로 내려오는 현상을 원천 차단할 수 있습니다.
    if is_pre_market:
        excd = "AMS"
    else:
        excd = "NAS"  # 본장 시간대용 나스닥 코드

    url = f"{CONFIG.get('URL_BASE')}/uapi/overseas-price/v1/quotations/price"
    
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG.get('APP_KEY') or CONFIG.get('appkey'),
        "appSecret": CONFIG.get('APP_SECRET') or CONFIG.get('appsecret'),
        "tr_id": "HHDFS00000300"  # 실전 미국 주식 현재가 TR ID
    }

    # 🚨 종목 코드 앞에 거래소 식별자가 결합되는 한투 규격 방어
    # 이 시간대에는 D + AMS + 종목코드 형식이어야 정상 수신됩니다.
    params = {
        "AUTH": "",
        "EXCD": excd,
        "SYBL": ticker.upper().strip()
    }

    try:
        res = requests.get(url, headers=headers, params=params, timeout=5)
        res_json = res.json()
        
        # 서버에서 응답은 왔으나 알맹이 데이터가 없는 경우 방어 선언
        output = res_json.get("output", {})
        if not output or not output.get("last"):
            # 🚨 만약 NAS로 조회해서 실패한 경우 AMS로 즉시 재시도하는 2중 안전장치
            if excd == "NAS":
                params["EXCD"] = "AMS"
                res = requests.get(url, headers=headers, params=params, timeout=5)
                res_json = res.json()
                output = res_json.get("output", {})

        last_price = output.get("last")
        if last_price and last_price.strip():
            return float(last_price)
        else:
            # 텔레그램 창 및 로그에 로깅
            print(f"⚠️ [시세 데이터 공백 에러] 서버 응답: {res_json}")
            return None
    except Exception as e:
        print(f"❌ [미장 현재가 예외 발생]: {e}")
        return None

def execute_order_kor(ticker, side):
    global QUANTITY, IS_SIMULATION, TODAY_BUY_COUNT, TODAY_SELL_COUNT
    if IS_SIMULATION:
        QUANTITY = 10 if side == "BUY" else 0
        if side == "BUY": TODAY_BUY_COUNT += 1
        else: TODAY_SELL_COUNT += 1
        log_to_file(f"🤖 [가상-국장] {ticker} {side} 주문 시뮬레이션 완료")
        return True

    tok = get_access_token()
    if not tok:
        log_to_file("❌ [국장 주문 실패] 유효한 접근 토큰을 확보하지 못했습니다.")
        return "TOKEN_ERROR"

    url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
    tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}", # 👈 최적화 적용
        "appKey": CONFIG['APP_KEY'], "appSecret": CONFIG['APP_SECRET'],
        "tr_id": tr_id, "custtype": "P"
    }
    qty = "10"
    body = {
        "CANO": CONFIG['CANO'], "ACNT_PRDT_CD": CONFIG['ACNT_PRDT_CD'],
        "INQR_DVSN_CODE": "01", "PDNO": ticker, "ORD_QTY": qty, "ORD_UNPR": "0", "ORD_DVSN": "01"
    }
    try:
        res = requests.post(url, headers=headers, json=body, timeout=5).json()
        if res.get("rt_cd") == "0":
            QUANTITY = int(qty) if side == "BUY" else 0
            if side == "BUY": TODAY_BUY_COUNT += 1
            else: TODAY_SELL_COUNT += 1
            return True
        else:
            if res.get("msg_cd") in ["EGW00001", "EGW00002"]: # 토큰 만료 에러 감지 시 초기화
                global ACCESS_TOKEN
                ACCESS_TOKEN = ""
            log_to_file(f"❌ [국장 API 거부] 코드: {res.get('rt_cd')}, 사유: {res.get('msg1')}")
            return "API_REJECT"
    except:
        return "BALANCE_ERROR"

def execute_order_usa(ticker, side):
    global QUANTITY, IS_SIMULATION, TODAY_BUY_COUNT, TODAY_SELL_COUNT, BUY_PRICE
    if IS_SIMULATION:
        current_price = get_current_price_usa(ticker)
        if not current_price: return False
        if side == "BUY":
            BUY_PRICE = current_price
            TODAY_BUY_COUNT += 1
        elif side == "SELL":
            TODAY_SELL_COUNT += 1
        return True

    tok = get_access_token()
    if not tok:
        log_to_file("❌ [미장 주문 실패] 유효한 접근 토큰이 없습니다.")
        return "TOKEN_ERROR"

    # 한국 시간 기준 프리마켓 및 정규장 시간 정밀 판정
    from datetime import timezone, timedelta
    KST = timezone(timedelta(hours=9))
    now_kst = datetime.now(timezone.utc).astimezone(KST)
    current_min = now_kst.hour * 60 + now_kst.minute
    
    is_main_market = (22 * 60 + 30 <= current_min) or (current_min < 5 * 60)
    is_pre_market = (17 * 60 <= current_min < 22 * 60 + 30)

    if side == "BUY" and not is_main_market and not is_pre_market:
        log_to_file("⚠️ [미장 주문 거부] 현재 거래 가능한 시간이 아닙니다.")
        return "API_REJECT"

    # 실전용 베이스 URL 강제 교정
    base_url = CONFIG.get('URL_BASE', '')
    if "vts.koreainvestment.com" in base_url:
        real_url_base = "https://openapi.koreainvestment.com:9443"
    else:
        real_url_base = base_url if base_url else "https://openapi.koreainvestment.com:9443"

    url = f"{real_url_base}/uapi/overseas-stock/v1/trading/order"

    # 🚨 [시간대별 TR_ID 및 주문 구분(ORD_DVSN), 거래소 코드 변수 최적화]
    if is_pre_market:
        # tr_id = "TTTT1022U" if side == "BUY" else "TTTT1023U"
        tr_id ="TTTS1002U"
        # ord_dvsn = "04"       # 프리마켓 전용 시간외지정가 코드
        ord_dvsn = "00"
        exchange_code = "NAS" # 프리마켓 주문 서버 타겟 규격
    else:
        tr_id = "TTTT1002U" if side == "BUY" else "TTTT1006U"
        ord_dvsn = "00"       # 정규장 지정가 코드
        exchange_code = "NAS" # 정규장 나스닥 기본 규격

    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {tok}",
        "appKey": CONFIG.get('APP_KEY') or CONFIG.get('appkey'),
        "appSecret": CONFIG.get('APP_SECRET') or CONFIG.get('appsecret'),
        "tr_id": tr_id,
        "custtype": "P"
    }

    current_price = get_current_price_usa(ticker)
    if not current_price:
        log_to_file(f"❌ [미장 주문 실패] {ticker} 현재가를 가져오지 못했습니다.")
        return False

    order_qty = "1"  # 테스트용 1주 고정
    order_price = f"{current_price:.2f}"

    cano = CONFIG.get('CANO') or CONFIG.get('ACCOUNT_NO', '')[:8]
    acnt_prdt_cd = CONFIG.get('ACNT_PRDT_CD') or CONFIG.get('ACCOUNT_NO', '')[8:]
    if not acnt_prdt_cd: acnt_prdt_cd = "01"

    target_ticker = ticker.upper().strip()

    # 🚨 전문 구성 오류 방지를 위한 정밀 데이터 패킷 빌드
    data = {
        "CANO": cano,
        "ACNT_PRDT_CD": acnt_prdt_cd,
        "OVRS_EXCG_CD": exchange_code,  # 시간대별 자동 맵핑 (AMEX / NASD)
        "PDNO": target_ticker,
        "ORD_QTY": order_qty,
        "ORD_UNPR": order_price,
        "ORD_DVSN": ord_dvsn           # 👈 "00"에서 프리마켓 전용 "04"로 유연성 교정
    }

    try:
        res = requests.post(url, headers=headers, json=data, timeout=5)
        res_json = res.json()
        
        if res.status_code == 200 and res_json.get('rt_cd') == '0':
            log_to_file(f"🟢 [미장 실전 주문 성공] {side} -> {target_ticker} {order_qty}개 (${order_price})")
            if side == "BUY":
                BUY_PRICE = current_price
                TODAY_BUY_COUNT += 1
            else:
                TODAY_SELL_COUNT += 1
            return True
        else:
            err_code = res_json.get('rt_cd', '알수없음')
            err_msg = res_json.get('msg1', '메시지 없음')
            log_to_file(f"❌ [미장 API 거부] 코드: {err_code}, 사유: {err_msg}")
            return False
    except Exception as e:
        log_to_file(f"❌ [미장 주문 예외 발생]: {e}")
        return False

# ==============================================================================

def send_telegram_message(msg):
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/sendMessage"
    try: requests.post(url, json={"chat_id": CONFIG['CHAT_ID'], "text": msg}, timeout=5)
    except: pass

def get_balance_won():
    if IS_SIMULATION: return 5000000.0
    
    app_key = CONFIG.get('APP_KEY') or CONFIG.get('appkey')
    app_secret = CONFIG.get('APP_SECRET') or CONFIG.get('appsecret')
    cano = CONFIG.get('CANO', '')
    acnt_prdt_cd = CONFIG.get('ACNT_PRDT_CD', '01')

    url = f"{CONFIG.get('URL_BASE')}/uapi/domestic-stock/v1/trading/inquire-psbl-order"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {get_access_token()}",
        "appKey": app_key, "appSecret": app_secret,
        "tr_id": "TTTC8908R", "custtype": "P"
    }
    params = {
        "CANO": cano, "ACNT_PRDT_CD": acnt_prdt_cd,
        "PDNO": "122630", "ORD_UNPR": "0", "ORD_DVSN": "01", 
        "CMA_EVLU_AMT_ICLD_YN": "Y", # CMA 평가금액 포함 필수!
        "OVRS_ICLD_YN": "Y"          # 해외 연동 자산 포함 필수!
    }
    try:
        res = requests.get(url, headers=headers, params=params, timeout=5).json()
        if 'output' in res:
            # 🚨 [최적화] 순수 현금 잔액 대신, CMA와 해외 자산까지 묶인 '최대 주문 가능 금액'을 반환합니다.
            max_buy = res['output'].get('max_buy_amt', res['output'].get('ord_psbl_cash', 0))
            return float(max_buy)
        return 0.0
    except: return 0.0

def get_balance_dollar():
    if IS_SIMULATION: return 3000.0
    
    app_key = CONFIG.get('APP_KEY') or CONFIG.get('appkey')
    app_secret = CONFIG.get('APP_SECRET') or CONFIG.get('appsecret')
    cano = CONFIG.get('CANO', '')
    acnt_prdt_cd = CONFIG.get('ACNT_PRDT_CD', '01')

    url = f"{CONFIG.get('URL_BASE')}/uapi/overseas-stock/v1/trading/inquire-psbl-order"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {get_access_token()}",
        "appKey": app_key, "appSecret": app_secret,
        "tr_id": "TTTT1001R"
    }
    params = {
        "CANO": cano, "ACNT_PRDT_CD": acnt_prdt_cd,
        "OVRS_EXCG_CD": "USA", "PDNO": "", "ORD_UNPR": "0"
    }
    try:
        res = requests.get(url, headers=headers, params=params, timeout=5).json()
        if 'output' in res:
            out = res['output']
            
            # 🚨 [최종 방어 구조] 순수 달러 잔액이 0일 때, 통합증거금(원화 연동) 포함 필드들을 순차 탐색합니다.
            tot_dollar = out.get('tot_ord_psbl_amt', 0)       # 1순위: 총 주문가능 외화
            
            if not tot_dollar or float(tot_dollar) == 0:
                tot_dollar = out.get('exse_sys_unre_amts', 0) # 2순위: 외화통합증거금 미반영 주문가능액
                
            if not tot_dollar or float(tot_dollar) == 0:
                tot_dollar = out.get('frcr_ord_psbl_amt1', 0) # 3순위: 순수 외화 예수금
            
            # 💡 만약 모든 해외 필드가 원화 전용 계좌 특성상 0을 뱉는다면, 
            # 위에서 검증 완료된 국내 주문 가능 원화를 가상 환율(예: 1390원)로 환산하여 봇 연산 무력화를 방어합니다.
            if float(tot_dollar) == 0:
                won_ready = get_balance_won()
                if won_ready > 0:
                    return round(won_ready / 1390.0, 2) # 임시 고정환율 환산 적용
                    
            return float(tot_dollar)
        return 0.0
    except: return 0.0
                
# ==============================================================================
# 📥 텔레그램 명령 처리 루프 (★ /start2 수동 숏 모드 완전 이식)
# ==============================================================================
from datetime import datetime, timedelta, timezone # 👈 최상단에 이 import가 있는지 확인해주세요.

def telegram_bot_loop():
    global IS_RUNNING, IS_SIMULATION, POSITION, QUANTITY, BUY_PRICE, PEAK_PRICE
    global TODAY_BUY_COUNT, TODAY_SELL_COUNT 
    
    offset = 0
    url = f"https://api.telegram.org/bot{CONFIG['TELEGRAM_TOKEN']}/getUpdates"
    
    log_to_file("📥 텔레그램 명령어 수신 엔진 가동 완료.")
    
    KOR_LEV = "122630"
    KOR_INV = "252670"
    USA_LONG = "SOXL"
    USA_SHORT = "SOXS"

    # 🚨 한국 표준시(KST, UTC+9) 타임존 정의
    KST = timezone(timedelta(hours=9))

    while True:
        try:
            res = requests.get(url, params={"offset": offset, "timeout": 10}, timeout=12).json()
            for msg in res.get("result", []):
                offset = msg["update_id"] + 1
                
                raw_text = msg.get("message", {}).get("text", "").strip()
                cmd = raw_text.lower()
                
                if not cmd:
                    continue

                # 🟢 옵션 1: /start
                if cmd == "/start":
                    IS_RUNNING = True
                    IS_SIMULATION = False
                    POSITION = "CASH"
                    save_state_all()
                    send_telegram_message("▶️ [실전-롱 스타트] 매매 엔진 가동! 기본 상방 추세 추적을 시작합니다.")
                
                # 🔴 옵션 2: /start2 (실전 숏 즉시 진입)
                elif cmd == "/start2":
                    IS_RUNNING = True
                    IS_SIMULATION = False
                    
                    # 🚨 [패치] 서버 시간 무시, 무조건 한국 표준시(KST) 기준으로 계산
                    now_kst = datetime.now(timezone.utc).astimezone(KST)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    
                    # is_kor_time = (9 * 60 <= current_min < 15 * 30)          
                    # is_usa_time = (17 * 60 <= current_min) or (current_min < 5 * 60) 
                    # 🚨 [수정] 15 * 30 ➔ 15 * 60 + 30 (930분) / 17 * 60 ➔ 17 * 60 (1020분)으로 명확히 교정
                    is_kor_time = (9 * 60 <= current_min < 15 * 60 + 30)          
                    is_usa_time = (17 * 60 <= current_min) or (current_min < 5 * 60)

                    
                    if is_kor_time:
                        p_price = get_current_price_kor(KOR_INV)
                        if p_price:
                            if execute_order_kor(KOR_INV, "BUY") == True:
                                POSITION = "KOR_INV"
                                BUY_PRICE = p_price
                                PEAK_PRICE = p_price
                                save_state_all()
                                send_telegram_message(f"📉 [실전-숏 스타트] 국장 KODEX 인버스2X 강제 진입 완료!\n진입가: {BUY_PRICE:,.0f}원")
                            else:
                                send_telegram_message("❌ [오류] 국장 인버스 주문 전송 실패")
                        else:
                            send_telegram_message("❌ [오류] 국장 인버스 현재가(API) 조회 실패")
                            
                    elif is_usa_time:
                        p_price = get_current_price_usa(USA_SHORT)
                        if p_price:
                            if execute_order_usa(USA_SHORT, "BUY") in [True, "SUCCESS"]:
                                POSITION = "USA_SHORT"
                                BUY_PRICE = p_price
                                PEAK_PRICE = p_price
                                QUANTITY = 1
                                save_state_all()
                                send_telegram_message(f"📉 [실전-숏 스타트] 미장 SOXS 강제 진입 완료!\n진입가: ${BUY_PRICE:.2f}")
                            else:
                                send_telegram_message("❌ [오류] 미장 SOXS 주문 전송 실패")
                        else:
                            send_telegram_message("❌ [오류] 미장 SOXS 현재가(API) 조회 실패")
                    else:
                        POSITION = "CASH"
                        save_state_all()
                        send_telegram_message("⏳ 현재는 정규 주식 시장이 아닙니다. 다음 개장 시간부터 하방 진입 감시를 대기합니다.")

                # 🤖 옵션 3: /simul_start
                elif cmd == "/simul_start":
                    IS_RUNNING = True
                    IS_SIMULATION = True
                    POSITION = "CASH"
                    TODAY_BUY_COUNT = 0
                    TODAY_SELL_COUNT = 0
                    save_state_all()
                    send_telegram_message("🤖 [시뮬레이션-롱 스타트] 시스템 개시 완료 (CASH 대기)")

                # 🤖 옵션 4: /simul_start2 (시뮬레이션 숏 즉시 가동 - 타이밍 엇박자 완벽 방지 패치)
                elif cmd == "/simul_start2":
                    IS_RUNNING = True
                    IS_SIMULATION = True
                    
                    # 🚨 [안전핀] 메인 루프가 중간에 레버리지를 채어가지 못하도록 임시 상태 지정
                    POSITION = "WAITING_SHORT" 
                    TODAY_BUY_COUNT = 0
                    TODAY_SELL_COUNT = 0
                    
                    now_kst = datetime.now(timezone.utc).astimezone(KST)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    
                    is_kor_time = (9 * 60 <= current_min < 15 * 60 + 30)          
                    is_usa_time = (17 * 60 <= current_min) or (current_min < 5 * 60)
                    
                    if is_kor_time:
                        p_price = get_current_price_kor(KOR_INV)
                        if p_price:
                            POSITION = "KOR_INV" # 가격 확보 후 완벽하게 포지션 지정
                            BUY_PRICE = p_price
                            PEAK_PRICE = p_price
                            TODAY_BUY_COUNT += 1
                            save_state_all()
                            send_telegram_message(f"🤖 [시뮬-숏 스타트] 현재 시각 한국 정규장 확인.\nKODEX 인버스2X 가상 진입 완료!\n진입가: {BUY_PRICE:,.0f}원")
                        else:
                            POSITION = "CASH" # 실패 시에만 안전하게 CASH로 복귀
                            save_state_all()
                            send_telegram_message("⚠️ [시뮬-주의] 국장 인버스 현재가 조회 실패로 우선 현금(CASH) 상태로 시뮬레이션을 가동합니다.")
                            
                    elif is_usa_time:
                        p_price = get_current_price_usa(USA_SHORT)
                        if p_price:
                            POSITION = "USA_SHORT" # 가격 확보 후 완벽하게 포지션 지정
                            BUY_PRICE = p_price
                            PEAK_PRICE = p_price
                            QUANTITY = 1
                            TODAY_BUY_COUNT += 1
                            save_state_all()
                            send_telegram_message(f"🤖 [시뮬-숏 스타트] 현재 시각 미장 정규장 확인.\n미장 SOXS 가상 진입 완료!\n진입가: ${BUY_PRICE:.2f}")
                        else:
                            POSITION = "CASH"
                            save_state_all()
                            send_telegram_message("⚠️ [시뮬-주의] 미장 SOXS 현재가 조회 실패로 우선 현금(CASH) 상태로 시뮬레이션을 가동합니다.")
                    else:
                        POSITION = "CASH"
                        save_state_all()
                        send_telegram_message(f"⏳ [시뮬] 비영업 타임 판정 (KST 기준 현재 분: {current_min}분). CASH 상태로 대기하며 개장 시 추적을 시작합니다.")

                # ⏸️ 옵션 5: /stop
                elif cmd == "/stop":
                    IS_RUNNING = False
                    save_state_all()
                    send_telegram_message("⏸️ 시스템 일시 중지 (포지션 변동 없음)")

                # 🔓 옵션 7: /sell (현재 보유 포지션 즉시 전량 매도 및 청산)
                elif cmd == "/sell":
                    if POSITION == "CASH":
                        send_telegram_message("ℹ️ 현재 보유 중인 주식 포지션이 없습니다. (이미 현금 CASH 상태)")
                        continue
                    
                    mode_prefix = "🤖[SIMUL]" if IS_SIMULATION else "💰[REAL]"
                    log_to_file(f"🚨 [수동 청산] 사용자에 의한 /sell 명령어 수신. 현재 포지션({POSITION}) 즉시 매도 시작.")
                    
                    # 1) 국장 레버리지 청산
                    if POSITION == "KOR_LEV":
                        current_price = get_current_price_kor(KOR_LEV)
                        execute_order_kor(KOR_LEV, "SELL")
                        price_str = f"{current_price:,.0f}원" if current_price else "확인불가"
                        send_telegram_message(f"💥 {mode_prefix} [수동 전량 매도 완료]\n• 종목: KODEX 레버리지\n• 매도 청산가: {price_str}\n• 포지션이 현금(CASH)으로 전환되었습니다.")
                    
                    # 2) 국장 인버스 청산
                    elif POSITION == "KOR_INV":
                        current_price = get_current_price_kor(KOR_INV)
                        execute_order_kor(KOR_INV, "SELL")
                        price_str = f"{current_price:,.0f}원" if current_price else "확인불가"
                        send_telegram_message(f"💥 {mode_prefix} [수동 전량 매도 완료]\n• 종목: KODEX 인버스2X\n• 매도 청산가: {price_str}\n• 포지션이 현금(CASH)으로 전환되었습니다.")
                    
                    # 3) 미장 SOXL 청산
                    elif POSITION == "USA_LONG":
                        current_price = get_current_price_usa(USA_LONG)
                        execute_order_usa(USA_LONG, "SELL")
                        price_str = f"${current_price:.2f}" if current_price else "확인불가"
                        send_telegram_message(f"💥 {mode_prefix} [수동 전량 매도 완료]\n• 종목: SOXL (반도체 3배 롱)\n• 매도 청산가: {price_str}\n• 포지션이 현금(CASH)으로 전환되었습니다.")
                    
                    # 4) 미장 SOXS 청산
                    elif POSITION == "USA_SHORT":
                        current_price = get_current_price_usa(USA_SHORT)
                        execute_order_usa(USA_SHORT, "SELL")
                        price_str = f"${current_price:.2f}" if current_price else "확인불가"
                        send_telegram_message(f"💥 {mode_prefix} [수동 전량 매도 완료]\n• 종목: SOXS (반도체 3배 숏)\n• 매도 청산가: {price_str}\n• 포지션이 현금(CASH)으로 전환되었습니다.")
                    
                    # 상태 초기화 및 저장
                    POSITION = "CASH"
                    BUY_PRICE = 0
                    PEAK_PRICE = 0
                    QUANTITY = 0
                    save_state_all()

                # 🟢 옵션 8: /buy (현재 시장 시간에 따른 상방/롱 즉시 매수)
                elif cmd == "/buy":
                    mode_prefix = "🤖[SIMUL]" if IS_SIMULATION else "💰[REAL]"
                    
                    # 현재 한국 표준시 기준 시각 계산
                    now_kst = datetime.now(timezone.utc).astimezone(KST)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    
                    is_kor_time = (9 * 60 <= current_min < 15 * 60 + 30)          
                    is_usa_time = (17 * 60 <= current_min) or (current_min < 5 * 60)
                    
                    if not (is_kor_time or is_usa_time):
                        send_telegram_message(f"⏳ {mode_prefix} 현재는 국장/미장 정규 영업 시간이 아닙니다. 수동 매수(/buy)가 불가능합니다.")
                        continue
                        
                    # 🚨 [안전핀] 메인 루프 엇박자 가로채기 방지 잠금
                    POSITION = "WAITING_BUY"
                    log_to_file(f"📥 [수동 매수] 사용자에 의한 /buy 명령어 수신 (상방/롱 진입).")
                    
                    # [A] 국장 시간 ➔ KODEX 레버리지 매수
                    if is_kor_time:
                        p_price = get_current_price_kor(KOR_LEV)
                        if p_price:
                            # 실전 모드면 실제 주문, 시뮬레이션 모드면 무조건 True 통과
                            is_success = execute_order_kor(KOR_LEV, "BUY") if not IS_SIMULATION else True
                            if is_success == True:
                                POSITION = "KOR_LEV"
                                BUY_PRICE = p_price
                                PEAK_PRICE = p_price
                                save_state_all()
                                send_telegram_message(f"🚀 {mode_prefix} [수동 롱 진입 완료]\n• 종목: KODEX 레버리지\n• 진입가: {BUY_PRICE:,.0f}원")
                            else:
                                POSITION = "CASH"
                                send_telegram_message(f"❌ {mode_prefix} 국장 KODEX 레버리지 주문 전송 실패.")
                        else:
                            POSITION = "CASH"
                            send_telegram_message(f"❌ {mode_prefix} 국장 레버리지 현재가 조회 실패로 매수를 취소합니다.")
                            
                    # [B] 미장 시간 ➔ SOXL 매수
                    elif is_usa_time:
                        p_price = get_current_price_usa(USA_LONG)
                        if p_price:
                            is_success = execute_order_usa(USA_LONG, "BUY") if not IS_SIMULATION else "SUCCESS"
                            if is_success in [True, "SUCCESS"]:
                                POSITION = "USA_LONG"
                                BUY_PRICE = p_price
                                PEAK_PRICE = p_price
                                QUANTITY = 1
                                save_state_all()
                                send_telegram_message(f"🚀 {mode_prefix} [수동 롱 진입 완료]\n• 종목: SOXL (반도체 3배 롱)\n• 진입가: ${BUY_PRICE:.2f}")
                            else:
                                POSITION = "CASH"
                                send_telegram_message(f"❌ {mode_prefix} 미장 SOXL 주문 전송 실패.")
                        else:
                            POSITION = "CASH"
                            send_telegram_message(f"❌ {mode_prefix} 미장 SOXL 현재가 조회 실패로 매수를 취소합니다.")

                # 🔴 옵션 9: /buy2 (현재 시장 시간에 따른 하방/숏 즉시 매수)
                elif cmd == "/buy2":
                    mode_prefix = "🤖[SIMUL]" if IS_SIMULATION else "💰[REAL]"
                    
                    now_kst = datetime.now(timezone.utc).astimezone(KST)
                    current_min = now_kst.hour * 60 + now_kst.minute
                    
                    is_kor_time = (9 * 60 <= current_min < 15 * 60 + 30)          
                    is_usa_time = (17 * 60 <= current_min) or (current_min < 5 * 60)
                    
                    if not (is_kor_time or is_usa_time):
                        send_telegram_message(f"⏳ {mode_prefix} 현재는 국장/미장 정규 영업 시간이 아닙니다. 수동 매수(/buy1)가 불가능합니다.")
                        continue
                        
                    # 🚨 [안전핀] 메인 루프 엇박자 가로채기 방지 잠금
                    POSITION = "WAITING_BUY"
                    log_to_file(f"📥 [수동 매수] 사용자에 의한 /buy1 명령어 수신 (하방/숏 진입).")
                    
                    # [A] 국장 시간 ➔ KODEX 인버스2X 매수
                    if is_kor_time:
                        p_price = get_current_price_kor(KOR_INV)
                        if p_price:
                            is_success = execute_order_kor(KOR_INV, "BUY") if not IS_SIMULATION else True
                            if is_success == True:
                                POSITION = "KOR_INV"
                                BUY_PRICE = p_price
                                PEAK_PRICE = p_price
                                save_state_all()
                                send_telegram_message(f"📉 {mode_prefix} [수동 숏 진입 완료]\n• 종목: KODEX 인버스2X\n• 진입가: {BUY_PRICE:,.0f}원")
                            else:
                                POSITION = "CASH"
                                send_telegram_message(f"❌ {mode_prefix} 국장 KODEX 인버스2X 주문 전송 실패.")
                        else:
                            POSITION = "CASH"
                            send_telegram_message(f"❌ {mode_prefix} 국장 인버스 현재가 조회 실패로 매수를 취소합니다.")
                            
                    # [B] 미장 시간 ➔ SOXS 매수
                    elif is_usa_time:
                        p_price = get_current_price_usa(USA_SHORT)
                        if p_price:
                            is_success = execute_order_usa(USA_SHORT, "BUY") if not IS_SIMULATION else "SUCCESS"
                            if is_success in [True, "SUCCESS"]:
                                POSITION = "USA_SHORT"
                                BUY_PRICE = p_price
                                PEAK_PRICE = p_price
                                QUANTITY = 1
                                save_state_all()
                                send_telegram_message(f"📉 {mode_prefix} [수동 숏 진입 완료]\n• 종목: SOXS (반도체 3배 숏)\n• 진입가: ${BUY_PRICE:.2f}")
                            else:
                                POSITION = "CASH"
                                send_telegram_message(f"❌ {mode_prefix} 미장 SOXS 주문 전송 실패.")
                        else:
                            POSITION = "CASH"
                            send_telegram_message(f"❌ {mode_prefix} 미장 SOXS 현재가 조회 실패로 매수를 취소합니다.")

                # 📊 옵션 6: /status
                # elif cmd == "/status":
                #     run_txt = "가동중 🟢" if IS_RUNNING else "정지상태 🔴"
                #     mode_txt = "시뮬레이션 🤖" if IS_SIMULATION else "실전매매 💰"
                #     won_bal = get_balance_won()
                #     dollar_bal = get_balance_dollar()
                    
                #     status_msg = (
                #         f"⚙️ [상태 브리핑]\n"
                #         f"• 엔진 상태: {run_txt}\n"
                #         f"• 매매 모드: {mode_txt}\n"
                #         f"• 현재 포지션: {POSITION}\n"
                #         f"• 진입 평단가: {BUY_PRICE if BUY_PRICE > 0 else '없음'}\n"
                #         f"• 현재 보유수량: {QUANTITY}개\n"
                #         f"• 당일 매매 횟수: 매수 {TODAY_BUY_COUNT}회 / 매도 {TODAY_SELL_COUNT}회\n\n"
                #         f"💰 [실시간 계좌 잔액]\n"
                #         f"• 원화 잔액: {won_bal:,.0f} 원\n"
                #         f"• 달러 잔액: ${dollar_bal:,.2f}"
                #     )
                #     send_telegram_message(status_msg)
                elif cmd == "/status":
                    run_txt = "가동중 🟢" if IS_RUNNING else "정지상태 🔴"
                    mode_txt = "시뮬레이션 🤖" if IS_SIMULATION else "실전매매 💰"
                    
                    # 🚨 [글로벌 코어 동기화]
                    # 단순 화면 표시용이 아니라 매수 계산 엔진의 전역 변수를 실시간 강제 최신화합니다.
                    global COR_CASH, USA_CASH
                    COR_CASH = get_balance_won()
                    USA_CASH = get_balance_dollar()
                    
                    # 📈 진입 평단가 출력 포맷 최적화
                    if BUY_PRICE > 0:
                        if "KOR" in POSITION:
                            buy_price_txt = f"{BUY_PRICE:,.0f}원"
                        else:
                            buy_price_txt = f"${BUY_PRICE:.2f}"
                    else:
                        buy_price_txt = "없음"
                    
                    status_msg = (
                        f"⚙️ [상태 브리핑]\n"
                        f"• 엔진 상태: {run_txt}\n"
                        f"• 매매 모드: {mode_txt}\n"
                        f"• 현재 포지션: {POSITION}\n"
                        f"• 진입 평단가: {buy_price_txt}\n"
                        f"• 현재 보유수량: {QUANTITY}개\n"
                        f"• 당일 매매 횟수: 매수 {TODAY_BUY_COUNT}회 / 매도 {TODAY_SELL_COUNT}회\n\n"
                        f"💰 [실시간 계좌 잔액]\n"
                        f"• 원화 잔액: {COR_CASH:,.0f} 원\n"
                        f"• 달러 잔액: ${USA_CASH:,.2f}"
                    )
                    send_telegram_message(status_msg)

                # ℹ️ 옵션 10: /help (전체 명령어 가이드 라인 출력)
                elif cmd == "/help":
                    mode_txt = "🤖 시뮬레이션 모드" if IS_SIMULATION else "💰 실전 매매 모드"
                    status_txt = "🟢 가동중" if IS_RUNNING else "🔴 정지상태"
                    
                    help_msg = (
                        f"🤖 [Wave Engine 명령어 통합 가이드]\n"
                        f"• 현재 엔진 상태: {status_txt} | {mode_txt}\n"
                        f"━━━━━━━━━━━━━━━━━━\n\n"
                        f"🏁 [1] 자동 트레이딩 스타트\n"
                        f"• /start : 실전 [상방/롱] 추적 시작\n"
                        f"• /start2 : 실전 [하방/숏] 강제 진입 후 시작\n"
                        f"• /simul_start : 시뮬 [상방/롱] 추적 시작\n"
                        f"• /simul_start2 : 시뮬 [하방/숏] 강제 진입 후 시작\n\n"
                        f"🛒 [2] 즉시 수동 매매 제어\n"
                        f"• /buy : 현재 장세 상방 진입 (국장: 레버리지 / 미장: SOXL)\n"
                        f"• /buy2 : 현재 장세 하방 진입 (국장: 인버스2X / 미장: SOXS)\n"
                        f"• /sell : 보유 포지션 전량 매도 및 청산 (CASH 전환)\n\n"
                        f"⚙️ [3] 시스템 제어 및 모니터링\n"
                        f"• /status : 현재 포지션, 수익률, 당일 매매 횟수, 계좌 잔액 조회\n"
                        f"• /stop : 시스템 일시 정지 (포지션은 유지, 자동 추적만 중단)\n"
                        f"• /help : 명령어 가이드라인 표시 (현재 화면)\n"
                        f"━━━━━━━━━━━━━━━━━━\n"
                        f"💡 모든 명령어는 대소문자를 구분하지 않으며, 정규장 외 시간에 수동 매수 시 작동이 제한될 수 있습니다."
                    )
                    send_telegram_message(help_msg)

        except Exception as e:
            log_to_file(f"텔레그램 명령어 루프 예외 발생: {e}")
        time.sleep(1)

threading.Thread(target=telegram_bot_loop, daemon=True).start()

# ==============================================================================
# 🔄 메인 무한 루프 코어 (서버 시간 버그 및 국장/미장 마감 연산 전면 교정)
# ==============================================================================
log_to_file("🚀 통합 매매 코어 가동... (/START: 롱 베팅 시작, /START2: 숏 베팅 시작)")

from datetime import timedelta, timezone
KST = timezone(timedelta(hours=9))

KOR_LEV = "122630"
KOR_INV = "252670"
USA_LONG = "SOXL"
USA_SHORT = "SOXS"

while True:
    try:
        # 🚨 [패치] 메인 루프도 서버 로컬 시간 대신 무조건 한국 표준시(KST) 강제 적용
        now_kst = datetime.now(timezone.utc).astimezone(KST)
        current_min = now_kst.hour * 60 + now_kst.minute

        # 🚨 [수식 교정] 15 * 30 ➔ 15 * 60 + 30 (930분 = 15시 30분)
        is_kor_time = (9 * 60 <= current_min < 15 * 60 + 30)          
        is_usa_time = (17 * 60 <= current_min) or (current_min < 5 * 60) 
        is_usa_forced_sell = (5 * 60 <= current_min < 5 * 60 + 10) 

        # ⏰ [1] 장마감 포지션 자동 클리닝 및 당일 성과 요약 리포트 (국장)
        # 🚨 [수식 교정] 15 * 30 ➔ 15 * 60 + 30 (오후 3시 30분 정시 정조준)
        if current_min >= (15 * 60 + 30) and POSITION in ["KOR_LEV", "KOR_INV"]:
            log_to_file(f"⏰ [국장 마감] 정시 도달 ➔ 최종 포지션({POSITION}) 청산 및 일일 결산 시작")
            
            active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
            current_price = get_current_price_kor(active_ticker)
            
            if current_price:
                final_profit_rate = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                execute_order_kor(active_ticker, "SELL")
                
                status_emoji = "📈" if final_profit_rate >= 0 else "📉"
                mode_prefix = "🤖[SIMUL]" if IS_SIMULATION else "💰[REAL]"
                
                send_telegram_message(
                    f"{status_emoji} {mode_prefix} [국장 오늘 일일 결산 보고]\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"📆 마감 일시: {now_kst.strftime('%Y-%m-%d %H:%M')} (KST)\n"
                    f"🏁 최종 청산 종목: {'KODEX 레버리지' if POSITION == 'KOR_LEV' else 'KODEX 인버스2X'}\n"
                    f"• 최초 진입가: {BUY_PRICE:,.0f}원\n"
                    f"• 장마감 청산가: {current_price:,.0f}원\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"💰 오늘 최종 수익률: {final_profit_rate:+.2f}%\n"
                    f"🔄 오늘 총 매매 횟수: 매수 {TODAY_BUY_COUNT}회 / 매도 {TODAY_SELL_COUNT}회\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"🤖 오늘 국장 매매가 안전하게 종료되었습니다. 데일리 카운터가 초기화됩니다."
                )
            
            POSITION = "CASH"
            QUANTITY = 0
            TODAY_BUY_COUNT = 0
            TODAY_SELL_COUNT = 0
            save_state_all()

        # ⏰ [2] 장마감 포지션 자동 클리닝 및 당일 성과 요약 리포트 (미장)
        if is_usa_forced_sell and POSITION in ["USA_LONG", "USA_SHORT"]:
            log_to_file(f"⏰ [미장 마감] 정시 도달 ➔ 최종 포지션({POSITION}) 청산 및 일일 결산 시작")
            
            active_ticker = USA_LONG if POSITION == "USA_LONG" else USA_SHORT
            current_price = get_current_price_usa(active_ticker)
            
            if current_price:
                final_profit_rate = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                execute_order_usa(active_ticker, "SELL")
                
                status_emoji = "📈" if final_profit_rate >= 0 else "📉"
                mode_prefix = "🤖[SIMUL]" if IS_SIMULATION else "💰[REAL]"
                
                send_telegram_message(
                    f"{status_emoji} {mode_prefix} [미장 오늘 일일 결산 보고]\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"📆 마감 일시: {now_kst.strftime('%Y-%m-%d %H:%M')} (KST)\n"
                    f"🏁 최종 청산 종목: {'SOXL (반도체 3배 롱)' if POSITION == 'USA_LONG' else 'SOXS (반도체 3배 숏)'}\n"
                    f"• 최초 진입가: ${BUY_PRICE:.2f}\n"
                    f"• 장마감 청산가: ${current_price:.2f}\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"💰 오늘 최종 수익률: {final_profit_rate:+.2f}%\n"
                    f"🔄 오늘 총 매매 횟수: 매수 {TODAY_BUY_COUNT}회 / 매도 {TODAY_SELL_COUNT}회\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"🤖 오늘 미장 매매가 안전하게 종료되었습니다. 데일리 카운터가 초기화됩니다."
                )
            
            POSITION = "CASH"
            QUANTITY = 0
            TODAY_BUY_COUNT = 0
            TODAY_SELL_COUNT = 0
            save_state_all()

        mode_prefix = "🤖[SIMUL]" if IS_SIMULATION else "💰[REAL]"

        # 🚀 메인 트레일링 스탑 및 절대 손절 알고리즘 가동
        if IS_RUNNING:
            
            # ==================================================================
            # ☀️ --- [A] 국장 타임 운영 로직 ---
            # ==================================================================
            if is_kor_time:
                if POSITION in ["USA_LONG", "USA_SHORT"]:
                    active_ticker = USA_LONG if POSITION == "USA_LONG" else USA_SHORT
                    execute_order_usa(active_ticker, "SELL")
                    POSITION = "CASH"
                    save_state_all()

                if POSITION == "CASH":
                    current_price = get_current_price_kor(KOR_LEV)
                    if current_price:
                        log_to_file(f"{mode_prefix} ☀️ 국장 최초 레버리지 진입 시도.")
                        if execute_order_kor(KOR_LEV, "BUY") == True:
                            POSITION = "KOR_LEV"
                            BUY_PRICE = current_price
                            PEAK_PRICE = current_price
                            save_state_all()
                            send_telegram_message(f"{mode_prefix} ☀️ [국장 최초 진입] KODEX 레버리지 매수 완료\n진입가: {BUY_PRICE:,.0f}원")
                
                # 2) KODEX 레버리지 보유 중
                elif POSITION == "KOR_LEV":
                    current_price = get_current_price_kor(KOR_LEV)
                    if current_price:
                        # 🚨 [안전장치] 진입가 기준 무조건 -3% 절대 손절벽
                        hard_stop_price = BUY_PRICE * 0.97
                        if current_price <= hard_stop_price:
                            log_to_file(f"🚨 {mode_prefix} 국장 레버리지 '진입가 기준 -3%' 절대 손절 작동!")
                            execute_order_kor(KOR_LEV, "SELL")
                            
                            # 🚨 [수정] 종목명 및 청산 상태를 명확하게 알림에 추가
                            send_telegram_message(
                                f"🚨 {mode_prefix} [국장 절대 손절 발생]\n"
                                f"━━━━━━━━━━━━━━━━━━\n"
                                f"🏁 강제 청산 종목: KODEX 레버리지\n"
                                f"• 진입평단: {BUY_PRICE:,.0f}원\n"
                                f"• 현재가격: {current_price:,.0f}원\n"
                                f"━━━━━━━━━━━━━━━━━━\n"
                                f"💥 손실률 -3% 돌파로 전량 강제 매도(청산) 후 현금 관망 전환."
                            )
                            POSITION = "CASH"
                            save_state_all()
                            continue

                        # 📈 [트레일링 스탑 상단 고점 경신 감시 및 텔레그램 연동]
                        trigger_unit = BUY_PRICE * (CONFIG['TRIGGER_PERCENT'] / 100.0)
                        # if current_price >= PEAK_PRICE + trigger_unit:
                        #     old_peak = PEAK_PRICE
                        #     PEAK_PRICE = current_price
                        #     save_state_all()
                            
                        #     current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                        #     new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                        #     send_telegram_message(
                        #         f"🔥 {mode_prefix} [국장 고점 경신]\n"
                        #         f"📈 KODEX 레버리지 트레일링 상단 터치!\n"
                        #         f"• 이전고점: {old_peak:,.0f}원 ➔ 🚀 신규고점: {PEAK_PRICE:,.0f}원\n"
                        #         f"• 현재 평가수익률: {current_profit:+.2f}%\n"
                        #         f"• 조정된 익절기준선: {new_stop_loss:,.0f}원"
                        #     )
                        # # 📈 [트레일링 스톱 고점 실시간 무조건 갱신]
                        if current_price > PEAK_PRICE:
                            old_peak = PEAK_PRICE
                            PEAK_PRICE = current_price
                            save_state_all()
                            
                            current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                            new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                            
                            # 텔레그램 알림이 너무 자주 오는 것을 방지하기 위해 '수익률이 0.5% 올랐을 때만' 알림 발송
                            if (PEAK_PRICE - old_peak) >= (BUY_PRICE * 0.005): 
                                send_telegram_message(
                                    f"🔥 {mode_prefix} [국장 고점 실시간 갱신]\n"
                                    f"📈 KODEX 레버리지 고점 추적 중!\n"
                                    f"• 이전고점: {old_peak:,.0f}원 ➔ 🚀 신규고점: {PEAK_PRICE:,.0f}원\n"
                                    f"• 현재 최고수익률: {current_profit:+.2f}%\n"
                                    f"• 대응 익절기준선: {new_stop_loss:,.0f}원"
                                )
                                
                        stop_loss_price = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                        if current_price <= stop_loss_price:
                            exit_price_lev = current_price
                            profit_rate = ((exit_price_lev - BUY_PRICE) / BUY_PRICE) * 100.0
                            execute_order_kor(KOR_LEV, "SELL")
                            
                            inv_price = get_current_price_kor(KOR_INV)
                            if inv_price and execute_order_kor(KOR_INV, "BUY") == True:
                                POSITION = "KOR_INV"
                                old_buy_price = BUY_PRICE
                                BUY_PRICE = inv_price
                                PEAK_PRICE = inv_price
                                save_state_all()
                                send_telegram_message(
                                    f"🔴 {mode_prefix} [국장 스위칭 완료]\n━━━━━━━━━━━━━━━━━━\n"
                                    f"🔓 [KODEX 레버리지 청산]\n• 평단가: {old_buy_price:,.0f}원\n• 청산가: {exit_price_lev:,.0f}원\n• 수익률: {profit_rate:+.2f}%\n"
                                    f"━━━━━━━━━━━━━━━━━━\n"
                                    f"🔒 [KODEX 인버스2X 진입]\n• 신규평단: {inv_price:,.0f}원"
                                )

                # elif POSITION == "KOR_INV":
                #     current_price = get_current_price_kor(KOR_INV)
                #     if current_price:
                #         hard_stop_price = BUY_PRICE * 0.97
                #         if current_price <= hard_stop_price:
                #             log_to_file(f"🚨 {mode_prefix} 국장 인버스 '진입가 기준 -3%' 절대 손절 작동!")
                #             execute_order_kor(KOR_INV, "SELL")
                #             POSITION = "CASH"
                #             save_state_all()
                #             send_telegram_message(f"🚨 {mode_prefix} [국장 절대 손절 발생] \n• 진입평단: {BUY_PRICE:,.0f}원\n• 현재가격: {current_price:,.0f}원\n• 손실률 -3% 돌파로 전량 강제 매도 후 현금 관망 전환.")
                #             continue
                # 3) KODEX 인버스2X 보유 중
                elif POSITION == "KOR_INV":
                    current_price = get_current_price_kor(KOR_INV)
                    if current_price:
                        # 🚨 [안전장치] 진입가 기준 무조건 -3% 절대 손절벽
                        hard_stop_price = BUY_PRICE * 0.97
                        if current_price <= hard_stop_price:
                            log_to_file(f"🚨 {mode_prefix} 국장 인버스 '진입가 기준 -3%' 절대 손절 작동!")
                            execute_order_kor(KOR_INV, "SELL")
                            
                            # 🚨 [수정] 종목명 및 청산 상태를 명확하게 알림에 추가
                            send_telegram_message(
                                f"🚨 {mode_prefix} [국장 절대 손절 발생]\n"
                                f"━━━━━━━━━━━━━━━━━━\n"
                                f"🏁 강제 청산 종목: KODEX 인버스2X\n"
                                f"• 진입평단: {BUY_PRICE:,.0f}원\n"
                                f"• 현재가격: {current_price:,.0f}원\n"
                                f"━━━━━━━━━━━━━━━━━━\n"
                                f"💥 손실률 -3% 돌파로 전량 강제 매도(청산) 후 현금 관망 전환."
                            )
                            POSITION = "CASH"
                            save_state_all()
                            continue
                        
                        # 📈 [트레일링 스탑 상단 고점 경신 감시 및 텔레그램 연동]
                        trigger_unit = BUY_PRICE * (CONFIG['TRIGGER_PERCENT'] / 100.0)
                        # if current_price >= PEAK_PRICE + trigger_unit:
                        #     old_peak = PEAK_PRICE
                        #     PEAK_PRICE = current_price
                        #     save_state_all()
                            
                        #     current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                        #     new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                        #     send_telegram_message(
                        #         f"🔥 {mode_prefix} [국장 고점 경신]\n"
                        #         f"📈 KODEX 인버스2X 트레일링 상단 터치!\n"
                        #         f"• 이전고점: {old_peak:,.0f}원 ➔ 🚀 신규고점: {PEAK_PRICE:,.0f}원\n"
                        #         f"• 현재 평가수익률: {current_profit:+.2f}%\n"
                        #         f"• 조정된 익절기준선: {new_stop_loss:,.0f}원"
                        #     )
                        # 📈 [트레일링 스톱 고점 실시간 무조건 갱신]
                        if current_price > PEAK_PRICE:
                            old_peak = PEAK_PRICE
                            PEAK_PRICE = current_price
                            save_state_all()
                            
                            current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                            new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                            
                            if (PEAK_PRICE - old_peak) >= (BUY_PRICE * 0.005):
                                send_telegram_message(
                                    f"🔥 {mode_prefix} [국장 고점 실시간 갱신]\n"
                                    f"📈 KODEX 인버스2X 고점 추적 중!\n"
                                    f"• 이전고점: {old_peak:,.0f}원 ➔ 🚀 신규고점: {PEAK_PRICE:,.0f}원\n"
                                    f"• 현재 최고수익률: {current_profit:+.2f}%\n"
                                    f"• 대응 익절기준선: {new_stop_loss:,.0f}원"
                                )

                        stop_loss_price = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                        if current_price <= stop_loss_price:
                            exit_price_inv = current_price
                            profit_rate = ((exit_price_inv - BUY_PRICE) / BUY_PRICE) * 100.0
                            execute_order_kor(KOR_INV, "SELL")
                            
                            lev_price = get_current_price_kor(KOR_LEV)
                            if lev_price and execute_order_kor(KOR_LEV, "BUY") == True:
                                POSITION = "KOR_LEV"
                                old_buy_price = BUY_PRICE
                                BUY_PRICE = lev_price
                                PEAK_PRICE = lev_price
                                save_state_all()
                                send_telegram_message(
                                    f"🟢 {mode_prefix} [국장 스위칭 완료]\n━━━━━━━━━━━━━━━━━━\n"
                                    f"🔓 [KODEX 인버스2X 청산]\n• 평단가: {old_buy_price:,.0f}원\n• 청산가: {exit_price_inv:,.0f}원\n• 수익률: {profit_rate:+.2f}%\n"
                                    f"━━━━━━━━━━━━━━━━━━\n"
                                    f"🔒 [KODEX 레버리지 재진입]\n• 신규평단: {lev_price:,.0f}원"
                                )

            # ==================================================================
            # 🌙 --- [B] 미장 타임 운영 로직 ---
            # ==================================================================
            elif is_usa_time:
                if POSITION in ["KOR_LEV", "KOR_INV"]:
                    active_ticker = KOR_LEV if POSITION == "KOR_LEV" else KOR_INV
                    execute_order_kor(active_ticker, "SELL")
                    POSITION = "CASH"
                    save_state_all()

                if POSITION == "CASH":
                    current_price = get_current_price_usa(USA_LONG)
                    if current_price:
                        order_res = execute_order_usa(USA_LONG, "BUY")
                        if order_res in [True, "SUCCESS"]:
                            POSITION = "USA_LONG"
                            BUY_PRICE = current_price
                            PEAK_PRICE = current_price
                            QUANTITY = 1
                            save_state_all()
                            send_telegram_message(f"{mode_prefix} 🌙 [미장 최초 진입] SOXL(롱) 매수 완료\n진입가: ${BUY_PRICE:.2f}")

                elif POSITION == "USA_LONG":
                    current_price = get_current_price_usa(USA_LONG)
                    if current_price:
                        hard_stop_price = BUY_PRICE * 0.97
                        if current_price <= hard_stop_price:
                            log_to_file(f"🚨 {mode_prefix} 미장 SOXL '진입가 기준 -3%' 절대 손절 작동!")
                            execute_order_usa(USA_LONG, "SELL")
                            POSITION = "CASH"
                            save_state_all()
                            send_telegram_message(f"🚨 {mode_prefix} [미장 절대 손절 발생]\n• 진입평단: ${BUY_PRICE:.2f}\n• 현재가격: ${current_price:.2f}\n• 손실률 -3% 돌파로 전량 강제 매도 후 현금 관망 전환.")
                            continue

                        # 📈 [트레일링 스탑 상단 고점 경신 감시 및 텔레그램 연동]
                        trigger_unit = BUY_PRICE * (CONFIG['TRIGGER_PERCENT'] / 100.0)
                        # if current_price >= PEAK_PRICE + trigger_unit:
                        #     old_peak = PEAK_PRICE
                        #     PEAK_PRICE = current_price
                        #     save_state_all()
                            
                        #     current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                        #     new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                        #     send_telegram_message(
                        #         f"🔥 {mode_prefix} [미장 고점 경신]\n"
                        #         f"📈 SOXL 트레일링 상단 터치!\n"
                        #         f"• 이전고점: ${old_peak:.2f} ➔ 🚀 신규고점: ${PEAK_PRICE:.2f}\n"
                        #         f"• 현재 평가수익률: {current_profit:+.2f}%\n"
                        #         f"• 조정된 익절기준선: ${new_stop_loss:.2f}"
                        #     )
                        # 📈 [트레일링 스톱 고점 실시간 무조건 갱신]
                        if current_price > PEAK_PRICE:
                            old_peak = PEAK_PRICE
                            PEAK_PRICE = current_price
                            save_state_all()
                            
                            current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                            new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                            
                            if (PEAK_PRICE - old_peak) >= (BUY_PRICE * 0.005):
                                send_telegram_message(
                                    f"🔥 {mode_prefix} [미장 고점 실시간 갱신]\n"
                                    f"📈 SOXL 고점 추적 중!\n"
                                    f"• 이전고점: ${old_peak:.2f} ➔ 🚀 신규고점: ${PEAK_PRICE:.2f}\n"
                                    f"• 현재 최고수익률: {current_profit:+.2f}%\n"
                                    f"• 대응 익절기준선: ${new_stop_loss:.2f}"
                                )
                                                        
                        stop_loss_price = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                        if current_price <= stop_loss_price:
                            exit_price_long = current_price
                            profit_rate = ((exit_price_long - BUY_PRICE) / BUY_PRICE) * 100.0
                            execute_order_usa(USA_LONG, "SELL")
                            
                            short_price = get_current_price_usa(USA_SHORT)
                            if short_price and execute_order_usa(USA_SHORT, "BUY") in [True, "SUCCESS"]:
                                POSITION = "USA_SHORT"
                                old_buy_price = BUY_PRICE
                                BUY_PRICE = short_price
                                PEAK_PRICE = short_price
                                QUANTITY = 1
                                save_state_all()
                                send_telegram_message(
                                    f"🔴 {mode_prefix} [미장 스위칭 완료]\n━━━━━━━━━━━━━━━━━━\n"
                                    f"🔓 [SOXL 청산] 수량: {QUANTITY}개\n• 평단가: ${old_buy_price:.2f}\n• 청산가: ${exit_price_long:.2f}\n• 수익률: {profit_rate:+.2f}%\n"
                                    f"━━━━━━━━━━━━━━━━━━\n"
                                    f"🔒 [SOXS 진입] 수량: 1개\n• 신규평단: ${short_price:.2f}"
                                )

                elif POSITION == "USA_SHORT":
                    current_price = get_current_price_usa(USA_SHORT)
                    if current_price:
                        hard_stop_price = BUY_PRICE * 0.97
                        if current_price <= hard_stop_price:
                            log_to_file(f"🚨 {mode_prefix} 미장 SOXS '진입가 기준 -3%' 절대 손절 작동!")
                            execute_order_usa(USA_SHORT, "SELL")
                            POSITION = "CASH"
                            save_state_all()
                            send_telegram_message(f"🚨 {mode_prefix} [미장 절대 손절 발생]\n• 진입평단: ${BUY_PRICE:.2f}\n• 현재가격: ${current_price:.2f}\n• 손실률 -3% 돌파로 전량 강제 매도 후 현금 관망 전환.")
                            continue

                        # 📈 [트레일링 스탑 상단 고점 경신 감시 및 텔레그램 연동]
                        trigger_unit = BUY_PRICE * (CONFIG['TRIGGER_PERCENT'] / 100.0)
                        # if current_price >= PEAK_PRICE + trigger_unit:
                        #     old_peak = PEAK_PRICE
                        #     PEAK_PRICE = current_price
                        #     save_state_all()
                            
                        #     current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                        #     new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                        #     send_telegram_message(
                        #         f"🔥 {mode_prefix} [미장 고점 경신]\n"
                        #         f"📈 SOXS 트레일링 상단 터치!\n"
                        #         f"• 이전고점: ${old_peak:.2f} ➔ 🚀 신규고점: ${PEAK_PRICE:.2f}\n"
                        #         f"• 현재 평가수익률: {current_profit:+.2f}%\n"
                        #         f"• 조정된 익절기준선: ${new_stop_loss:.2f}"
                        #     )
                        # 📈 [트레일링 스톱 고점 실시간 무조건 갱신]
                        if current_price > PEAK_PRICE:
                            old_peak = PEAK_PRICE
                            PEAK_PRICE = current_price
                            save_state_all()
                            
                            current_profit = ((current_price - BUY_PRICE) / BUY_PRICE) * 100.0
                            new_stop_loss = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                            
                            if (PEAK_PRICE - old_peak) >= (BUY_PRICE * 0.005):
                                send_telegram_message(
                                    f"🔥 {mode_prefix} [미장 고점 실시간 갱신]\n"
                                    f"📈 SOXS 고점 추적 중!\n"
                                    f"• 이전고점: ${old_peak:.2f} ➔ 🚀 신규고점: ${PEAK_PRICE:.2f}\n"
                                    f"• 현재 최고수익률: {current_profit:+.2f}%\n"
                                    f"• 대응 익절기준선: ${new_stop_loss:.2f}"
                                )

                        stop_loss_price = PEAK_PRICE * (1.0 - (CONFIG['TRAILING_STOP_PERCENT'] / 100.0))
                        if current_price <= stop_loss_price:
                            exit_price_short = current_price
                            profit_rate = ((exit_price_short - BUY_PRICE) / BUY_PRICE) * 100.0
                            execute_order_usa(USA_SHORT, "SELL")
                            
                            long_price = get_current_price_usa(USA_LONG)
                            if long_price and execute_order_usa(USA_LONG, "BUY") in [True, "SUCCESS"]:
                                POSITION = "USA_LONG"
                                old_buy_price = BUY_PRICE
                                BUY_PRICE = long_price
                                PEAK_PRICE = long_price
                                QUANTITY = 1
                                save_state_all()
                                send_telegram_message(
                                    f"🟢 {mode_prefix} [미장 스위칭 완료]\n━━━━━━━━━━━━━━━━━━\n"
                                    f"🔓 [SOXS 청산] 수량: {QUANTITY}개\n• 평단가: ${old_buy_price:.2f}\n• 청산가: ${exit_price_short:.2f}\n• 수익률: {profit_rate:+.2f}%\n"
                                    f"━━━━━━━━━━━━━━━━━━\n"
                                    f"🔒 [SOXL 진입] 수량: 1개\n• 신규평단: ${long_price:.2f}"
                                )
    except Exception as e:
        log_to_file(f"통합 코어 루프 예외 발생: {e}")
    time.sleep(5)