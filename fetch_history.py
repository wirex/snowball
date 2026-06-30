import sqlite3
import requests
import json
# (한투 API 접속에 필요한 기존 헤더 및 설정값 불러오기)

def fetch_and_save_history(code):
    # 한투 주식분봉조회 API URL 및 파라미터 설정
    # (박사님의 기존 한투 연동 코드의 API 호출 로직 사용)
    url = "https://openapi.koreainvestment.com:9443/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice"
    # ... (필요한 파라미터 및 헤더 설정) ...

    # API 호출
    res = requests.get(url, headers=headers, params=params)
    data = res.json()['output2'] # 분봉 데이터 리스트

    # DB 저장 (누적 방식)
    conn = sqlite3.connect('/root/trading/trading.db')
    cursor = conn.cursor()
    for item in data:
        # 시간(stck_cntg_hour)과 가격(stck_prpr) 추출
        time_str = item['stck_cntg_hour']
        price = int(item['stck_prpr'])
        
        cursor.execute('INSERT INTO price_history (code, last_price, updated_at) VALUES (?, ?, ?)', 
                       (code, price, time_str))
    conn.commit()
    conn.close()
    print(f"✅ {len(data)}개의 과거 데이터 저장 완료.")