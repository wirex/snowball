#
# 안쓰는 것으로 잠정 결정
#
import requests
import json
import os

# 박사님의 정보를 여기에 입력하세요 (이 파일은 절대 외부 유출 금지!)

URL_BASE = "https://openapi.koreainvestment.com:9443"

# 토큰 발급 (매번 호출하지 않고 메모리에 저장)
_access_token = ""
# 설정 파일 로드 함수
def load_config():
    # 봇이 config.json을 찾을 경로 리스트 (우선순위대로)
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
                    print(f"🟢 [성공] 설정 파일 로드 완료: {path}")
                    return json.load(f)
            except Exception as e:
                print(f"⚠️ 파일은 찾았으나 읽기 실패: {path}, 에러: {e}")
    
    raise FileNotFoundError("❌ 모든 경로를 뒤졌지만 config.json을 찾을 수 없습니다!")

# CONFIG = load_config()
config = load_config()

APP_KEY = config['HANTU_APPKEY']
APP_SECRET = config['HANTU_APPSECRET']
CANO = config['HANTU_CANO']
ACNT_PRDT_CD = config['HANTU_ACNT_PRDT_CD']

def get_access_token():
    global _access_token
    if _access_token: return _access_token
    path = "oauth2/tokenP"
    url = f"{URL_BASE}/{path}"
    body = {
        "grant_type": "client_credentials",
        "appkey": APP_KEY,
        "appsecret": APP_SECRET
    }
    res = requests.post(url, data=json.dumps(body))
    _access_token = res.json()['access_token']
    return _access_token

def get_hantu_krw_balance():
    """실제 한투 잔고 조회"""
    path = "uapi/domestic-stock/v1/trading/inquire-balance"
    url = f"{URL_BASE}/{path}"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {get_access_token()}",
        "appKey": APP_KEY,
        "appSecret": APP_SECRET,
        "tr_id": "TTTC8434R"
    }
    params = {
        "CANO": CANO,
        "ACNT_PRDT_CD": ACNT_PRDT_CD,
        "AFHR_FLPR_YN": "N",
        "OFL_YN": "",
        "INQR_DVSN": "02",
        "UNPR_DVSN": "01",
        "FUND_STTL_ICLD_YN": "N",
        "FNCG_AMT_AUTO_RDPT_YN": "N",
        "PRCS_DVSN": "01",
        "CTX_AREA_FK100": "",
        "CTX_AREA_NK100": ""
    }
    res = requests.get(url, headers=headers, params=params)
    data = res.json()
    # 예수금 총액 반환
    return float(data['output2'][0]['dnca_tot_amt'])

def hantu_buy_market(code, qty):
    """실제 시장가 매수 주문"""
    path = "uapi/domestic-stock/v1/trading/order-cash"
    url = f"{URL_BASE}/{path}"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {get_access_token()}",
        "appKey": APP_KEY,
        "appSecret": APP_SECRET,
        "tr_id": "TTTC0802U" # 시장가 매수 TR
    }
    body = {
        "CANO": CANO,
        "ACNT_PRDT_CD": ACNT_PRDT_CD,
        "PDNO": code,
        "ORD_DVSN": "01", # 시장가
        "ORD_QTY": str(qty),
        "ORD_UNPR": "0" # 시장가는 가격 0
    }
    # 아래 부분이 수정되었습니다 (headers를 하나로 합침)
    res = requests.post(url, data=json.dumps(body), headers=headers)
    return res.json()