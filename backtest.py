import sqlite3
import pandas as pd
# from datetime import datetime
import datetime  # 모듈 전체를 import
# 필요하다면 아래처럼 클래스만 따로 쓰거나, 
# datetime.datetime.now() 형태로 호출해야 합니다.

def get_time_from_string(date_str):
    # '2026-06-19 15:00:00' 형태 처리
    if ' ' in date_str:
        return pd.to_datetime(date_str).time()
    # '20260619' 형태 처리 (시간 정보가 없으면 장 마감인 15:30으로 간주)
    else:
        return pd.to_datetime(date_str + " 15:30:00").time()
# 1. 함수 추가 (위쪽에 배치)
def check_exit_condition(buy_price, current_price, elapsed_time):
    loss_rate = ((current_price - buy_price) / buy_price) * 100
    
    # [손절 알고리즘]
    if elapsed_time >= 60 and loss_rate <= -3.0: # 60분 경과 & -3% 손실 시
        return "손절"
    # [익절 알고리즘]
    elif loss_rate >= 0.5:
        return "익절"
    return "홀딩"
    
def run_backtest():
    conn = sqlite3.connect('/root/trading/trading.db')
    # df = pd.read_sql_query("SELECT * FROM price_history ORDER BY updated_at ASC", conn)
    # backtest.py 의 데이터 로드 부분
    # ORDER BY updated_at ASC가 없으면 데이터가 뒤죽박죽이라 로직이 꼬입니다.
    df = pd.read_sql_query("SELECT * FROM price_history ORDER BY updated_at ASC", conn)

    conn.close()

    balance, holding_qty, fee_rate = 10000000, 0, 0.0005
    
    for i in range(1, len(df)):
        # 데이터가 'HHMMSS' 형식이므로 바로 파싱
        current_time = datetime.strptime(str(df.iloc[i]['updated_at']), "%H%M%S").time()
        change_rate = ((df.iloc[i]['last_price'] - df.iloc[i-1]['last_price']) / df.iloc[i-1]['last_price']) * 100
        
        # 09:00 ~ 10:00 사이 급락(2% 이상) -> 매수
        if datetime.strptime("090000", "%H%M%S").time() <= current_time <= datetime.strptime("100000", "%H%M%S").time():
            if change_rate <= -2.0 and holding_qty == 0:
                balance -= (df.iloc[i]['last_price'] * (1 + fee_rate))
                holding_qty += 1
                print(f"[매수] {df.iloc[i]['updated_at']} | 가격: {df.iloc[i]['last_price']}")

        # 10:00 이후 반등(0.5% 이상) -> 매도
        elif current_time > datetime.strptime("100000", "%H%M%S").time() and holding_qty > 0:
            if change_rate >= 0.5:
                balance += (df.iloc[i]['last_price'] * (1 - fee_rate))
                holding_qty = 0
                print(f"[매도] {df.iloc[i]['updated_at']} | 가격: {df.iloc[i]['last_price']}")

    print(f"--- 최종 자산: {balance:,.0f}원 ---")

if __name__ == "__main__":
    run_backtest()