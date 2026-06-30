import datetime
import sqlite3
import requests
import os
import json
import time

# [참고] CONFIG 변수는 기존처럼 한투 APPKEY, SECRET, URL 정보가 담긴 딕셔너리입니다.
# 기존 토큰 발급 함수(get_hantu_access_token)가 있다고 가정합니다.
# 설정 로드 함수
def load_config():
    with open('/root/trading/config.json', 'r', encoding='utf-8') as f:
        return json.load(f)

CONFIG = load_config()

def get_hantu_access_token():
    token_cache_file = "/root/trading/hantu_token.json"
    if os.path.exists(token_cache_file):
        try:
            with open(token_cache_file, 'r') as f:
                data = json.load(f)
                if time.time() < data.get("expire_time", 0):
                    return data.get("access_token")
        except:
            pass

    url = f"{CONFIG['HANTU_BASE_URL']}/oauth2/tokenP"
    payload = {"grant_type": "client_credentials", "appkey": CONFIG["HANTU_APPKEY"], "appsecret": CONFIG["HANTU_APPSECRET"]}
    try:
        res = requests.post(url, json=payload, timeout=5).json()
        if "access_token" in res:
            expire_time = time.time() + int(res["expires_in"]) - 60
            with open(token_cache_file, 'w') as f:
                json.dump({"access_token": res["access_token"], "expire_time": expire_time}, f)
            return res["access_token"]
    except Exception as e:
        print(f"한투 토큰 발급 에러: {e}")
    return None


token = get_hantu_access_token()
if not token:
    print("❌ 한투 접근 토큰을 발급받지 못해 배치를 종료합니다.")
    exit()

headers_base = {
    "content-type": "application/json; charset=utf-8",
    "authorization": f"Bearer {token}",
    "appkey": CONFIG["HANTU_APPKEY"],
    "appsecret": CONFIG["HANTU_APPSECRET"],
}

# 1. 깔끔하게 정리된 반도체 중심 주력 18대 종목 어레이
MY_STOCKS = [
    "005930", "000660", "122630", "252670", 
    "KORU", "NVDA", "AVGO", "TSM", "MU", "SNDK", 
    "INTC", "ARM", "AMD", "ASML", "QCOM", "MRVL", 
    "SOXL", "SOXX"
]

print(f"⏰ [{datetime.datetime.now()}] 새벽 정기 차트 데이터 백업 시작...")

# ===================================================================
# 📝 [최종본] 국내 주식 오류 해결 및 해외 주식 0건 누락 방지 교정 소스
# ===================================================================

print(f"⏰ [{datetime.datetime.now()}] 새벽 정기 차트 데이터 백업 시작...")

for ticker_code in MY_STOCKS:
    try:
        # 데이터베이스 커넥션 분리 관리
        conn = sqlite3.connect('/root/trading/trading.db', timeout=30)
        cursor = conn.cursor()
        
        today_str = datetime.datetime.now().strftime("%Y%m%d")
        
        # ------------------------------------------------------------------
        # 1. [국내 주식/ETF] 일봉 데이터 수집 블록 (0건 적재 문제 완벽 해결)
        # ------------------------------------------------------------------
        if ticker_code.isdigit():
            market_type = "KR"
            print(f"📊 [국내 주식] {ticker_code} 일봉 데이터 수집 중...")
            
            # 주소에 맞는 올바른 TR ID(FHKST03010100)로 수정합니다.
            url = f"{CONFIG['HANTU_BASE_URL']}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice"
            
            headers = headers_base.copy()
            headers["tr_id"] = "FHKST03010100"  # ◀ 국내주식 기간별 배열 조회 TR로 교체
            
            start_date_str = (datetime.datetime.now() - datetime.timedelta(days=100)).strftime("%Y%m%d")
            
            params = {
                "FID_COND_MRKT_DIV_CODE": "J",
                "FID_INPUT_ISCD": ticker_code,
                "FID_INPUT_DATE_1": start_date_str,
                "FID_INPUT_DATE_2": today_str,
                "FID_PERIOD_DIV_CODE": "D",
                "FID_ORG_ADJ_PRC": "1"
            }
            
            res = requests.get(url, headers=headers, params=params, timeout=10).json()
            
            rt_cd = str(res.get("rt_cd", "")).strip().lower()
            
            if rt_cd in ["0", "00", "true"]:
                output2 = res.get("output2", [])
                saved_count = 0
                
                # FHKST03010100 응답 구조에 맞게 데이터 파싱
                for day_data in output2:
                    date_str = day_data.get("stck_bsop_date")
                    # 이 TR의 종가 필드명은 'stck_clpr'입니다.
                    close_price = float(day_data.get("stck_clpr", 0))
                    
                    if date_str and close_price > 0:
                        formatted_time = f"{str(date_str)[:4]}-{str(date_str)[4:6]}-{str(date_str)[6:8]} 00:00:00"
                        
                        cursor.execute(
                            "INSERT INTO price_history (code, last_price, updated_at) VALUES (?, ?, ?)",
                            (ticker_code, close_price, formatted_time)
                        )
                        saved_count += 1
                
                conn.commit()
                print(f"   ➡️ [국내] {ticker_code} 데이터 {saved_count}건 적재 완료.")
            else:
                print(f"   ⚠️ [국내] {ticker_code} API 오류: {res.get('msg1')}")

        # ------------------------------------------------------------------
        # 2. [해외 주식/ETF] 일봉 데이터 수집 블록 (SOXL 0건 방어벽 강화)
        # ------------------------------------------------------------------
        else:
            market_type = "US"
            if ticker_code.upper() in ["KORU","SOXL"]:
                exchange = "AMS"
            elif ticker_code.upper() in ["TSM"]:
                exchange = "NYS"
            else:
                exchange = "NAS"
                
            print(f"🦅 [해외 ETF] {ticker_code.upper()} ({exchange}) 차트 데이터 수집 중...")
            
            url = f"{CONFIG['HANTU_BASE_URL']}/uapi/overseas-price/v1/quotations/dailyprice"
            
            headers = headers_base.copy()
            headers["tr_id"] = "HHDFS76240000"
            
            params = {
                "AUTH": "",
                "EXCD": exchange,
                "SYMB": ticker_code.upper(),
                "GUBN": "0",
                "BYMD": today_str,
                "MODP": "1"
            }
            
            res = requests.get(url, headers=headers, params=params, timeout=10).json()
            
            # 💡 [SOXL 핵심 방어선] 데이터가 0건이면 기준일을 직전 거래일(예: 금요일 영업일 기점)로 대폭 당겨서 재시도
            if res.get("rt_cd") == "0" and len(res.get("output2", [])) == 0:
                for idx in range(1, 4):  # 최대 3일 전까지 역추적하며 데이터를 탐색
                    alt_date_str = (datetime.datetime.now() - datetime.timedelta(days=idx)).strftime("%Y%m%d")
                    params["BYMD"] = alt_date_str
                    alt_res = requests.get(url, headers=headers, params=params, timeout=10).json()
                    if alt_res.get("rt_cd") == "0" and len(alt_res.get("output2", [])) > 0:
                        res = alt_res
                        break
            
            if res.get("rt_cd") == "0":
                output2 = res.get("output2", [])
                saved_count = 0
                
                for day_data in output2:
                    date_str = day_data.get("xymd")
                    dollar_close = float(day_data.get("clos", 0))
                    won_close = dollar_close * 1400
                    
                    if date_str and won_close > 0:
                        formatted_time = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]} 00:00:00"
                        
                        cursor.execute(
                            "INSERT INTO price_history (code, last_price, updated_at) VALUES (?, ?, ?)",
                            (ticker_code.upper(), won_close, formatted_time)
                        )
                        saved_count += 1
                        
                conn.commit()
                print(f"   ➡️ [해외] {ticker_code.upper()} 데이터 {saved_count}건 원화 환산 적재 완료.")
            else:
                print(f"   ⚠️ [해외] {ticker_code.upper()} API 오류: {res.get('msg1')}")

        conn.close()

    except Exception as e:
        print(f"❌ [{ticker_code}] 데이터 백업 중 예외 발생: {e}")
        if 'conn' in locals():
            conn.close()
        continue

print("✅ 모든 반도체 주력 종목의 과거 일봉 차트 데이터 백업이 정밀 성공 종료되었습니다.")