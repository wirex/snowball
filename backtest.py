import sqlite3
import pandas as pd
import os
from datetime import datetime

parameter = False
BUY_SLOPE_THRESHOLD = 0.002
SELL_SLOPE_THRESHOLD = -0.002
HARD_STOP_PERCENT = 1.0
TRAILING_START_PERCENT = 1.5
TRAILING_STOP_PERCENT = 0.3

def run_backtest(target_date=None):
    # 1. 제시해주신 설정 경로 반영
    SYS_DIR = '/Users/wirex/src/trading'
    DB_PATH = os.path.join(SYS_DIR, 'trading_history.db')
    
    # DB 파일 존재 여부 확인
    if not os.path.exists(DB_PATH):
        print(f"[오류] DB 파일이 존재하지 않습니다: {DB_PATH}")
        return

    # 2. DB 연결 및 데이터 병합
    conn = sqlite3.connect(DB_PATH)
    
    # 1. 날짜 필터링 쿼리 작성
    # target_date가 입력되면 해당 날짜만 가져오고, 없으면 전체 데이터를 가져옵니다.
    if target_date:
        print(f"=== OLS 추세 전략 백테스팅 시작 (조회 날짜: {target_date}) ===")
        query = """
        SELECT m.*, s.slope_lev, s.r2_lev, s.signal, s.market_state, 
               s.trailing_start, s.trailing_stop, s.hard_stop, 
               s.buy_slope_threshold, s.sell_slope_threshold
        FROM minute_bars m
        LEFT JOIN strategy_snapshots s ON m.timestamp = s.timestamp
        WHERE DATE(m.timestamp) = ?
        ORDER BY m.timestamp ASC
        """
        df = pd.read_sql_query(query, conn, params=(target_date,))
    else:
        print("=== OLS 추세 전략 백테스팅 시작 (전체 기간 조회) ===")
        query = """
        SELECT m.*, s.slope_lev, s.r2_lev, s.signal, s.market_state, 
               s.trailing_start, s.trailing_stop, s.hard_stop, 
               s.buy_slope_threshold, s.sell_slope_threshold
        FROM minute_bars m
        LEFT JOIN strategy_snapshots s ON m.timestamp = s.timestamp
        ORDER BY m.timestamp ASC
        """
        df = pd.read_sql_query(query, conn)

    conn.close()

    if df.empty:
        print("[오류] 불러온 분봉 데이터가 없습니다. DB를 확인해 주세요.")
        return

    # 3. 투자 환경 초기화
    initial_balance = 10000000  # 1천만 원
    balance = initial_balance
    fee_rate = 0.0005
    
    current_position = "CASH" 
    buy_price = 0
    holding_qty = 0
    
    # 트레일링 스톱용 최고/최저 수익률 추적 변수
    max_profit_rate = 0.0  

    print("=== OLS 추세 전략 백테스팅 시작 ===")
    
    for i in range(len(df)):
        row = df.iloc[i]
        curr_price = row['price']
        
        # 전략 판단 데이터 (결측치 방어 처리)
        slope = row['slope_lev'] if pd.notna(row['slope_lev']) else 0
        r2 = row['r2_lev'] if pd.notna(row['r2_lev']) else 0
        
        if parameter == False:
            buy_thr = row['buy_slope_threshold'] if pd.notna(row['buy_slope_threshold']) else 0
            sell_thr = row['sell_slope_threshold'] if pd.notna(row['sell_slope_threshold']) else 0

            # 청산 기준 파라미터 (결측치 기본값 세팅)
            hard_stop_pct = row['hard_stop'] if pd.notna(row['hard_stop']) else 1.5
            trailing_start_pct = row['trailing_start'] if pd.notna(row['trailing_start']) else 2.0
            trailing_stop_pct = row['trailing_stop'] if pd.notna(row['trailing_stop']) else 0.5
        else :
            
            buy_thr = BUY_SLOPE_THRESHOLD
            sell_thr = SELL_SLOPE_THRESHOLD
            hard_stop_pct = HARD_STOP_PERCENT
            trailing_start_pct = TRAILING_START_PERCENT
            trailing_stop_pct = TRAILING_STOP_PERCENT
            #

        # ----------------------------------------
        # [A] 매수 / 진입 로직 (OLS 신호 기반)
        # ----------------------------------------
        if current_position == "CASH":
            # 롱 진입 조건
            if slope > buy_thr and r2 > 0.8:
                buy_price = curr_price
                holding_qty = balance / (buy_price * (1 + fee_rate))
                balance = 0
                current_position = "LONG"
                max_profit_rate = 0.0
                print(f"[{row['timestamp']}] [롱 진입] 가격: {curr_price:,.0f}, 기울기: {slope:.4f}")
                continue

            # 숏 진입 조건
            elif slope < sell_thr and r2 > 0.8:
                buy_price = curr_price
                holding_qty = balance / (buy_price * (1 + fee_rate))
                balance = 0
                current_position = "SHORT"
                max_profit_rate = 0.0
                print(f"[{row['timestamp']}] [숏 진입] 가격: {curr_price:,.0f}, 기울기: {slope:.4f}")
                continue

        # ----------------------------------------
        # [B] 청산 로직 (하드 스톱 & 트레일링 스톱 구현)
        # ----------------------------------------
        if current_position != "CASH":
            # 1. 포지션별 현재 수익률 계산
            if current_position == "LONG":
                profit_rate = ((curr_price - buy_price) / buy_price) * 100
            else:  # SHORT 포지션
                profit_rate = ((buy_price - curr_price) / buy_price) * 100
            
            # 2. 진입 이후 최고 수익률(고점) 갱신
            if profit_rate > max_profit_rate:
                max_profit_rate = profit_rate
            
            # 3. 청산 조건 체크
            is_hard_stop = profit_rate <= -hard_stop_pct
            
            is_trailing_exit = False
            if max_profit_rate >= trailing_start_pct:
                if profit_rate <= (max_profit_rate - trailing_stop_pct):
                    is_trailing_exit = True
            
            # 4. 청산 집행
            if is_hard_stop or is_trailing_exit:
                if current_position == "LONG":
                    balance = holding_qty * curr_price * (1 - fee_rate)
                else:
                    nominal_value = (buy_price * holding_qty) * (1 + profit_rate / 100)
                    balance = nominal_value * (1 - fee_rate)
                
                reason = "손절" if is_hard_stop else f"트레일링 (최고수익률: {max_profit_rate:.2f}%)"
                print(f"[{row['timestamp']}] [{current_position} 청산] 가격: {curr_price:,.0f} | 수익률: {profit_rate:.2f}% | 사유: {reason}")
                
                current_position = "CASH"
                holding_qty = 0
                buy_price = 0

    # 마지막 날 포지션을 보유 중이라면 최종 종가 기준으로 강제 정산
    if current_position != "CASH":
        last_row = df.iloc[-1]
        last_price = last_row['price']
        if current_position == "LONG":
            profit_rate = ((last_price - buy_price) / buy_price) * 100
            balance = holding_qty * last_price * (1 - fee_rate)
        else:
            profit_rate = ((buy_price - last_price) / buy_price) * 100
            balance = ((buy_price * holding_qty) * (1 + profit_rate / 100)) * (1 - fee_rate)
        print(f"[{last_row['timestamp']}] [백테스트 종료 강제청산] 가격: {last_price:,.0f} | 수익률: {profit_rate:.2f}%")

    total_return = ((balance - initial_balance) / initial_balance) * 100
    print(f"\n--- 백테스트 최종 결과 ---")
    print(f"최종 자산: {balance:,.0f}원")
    print(f"누적 수익률: {total_return:.2f}%")

if __name__ == "__main__":
    # run_backtest()
    run_backtest(target_date="2026-07-20")