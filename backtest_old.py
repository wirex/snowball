import sqlite3
import pandas as pd
from datetime import datetime, time

def classify_dual_asset_pattern(row):
    """
    [실시간 패턴 엔진] 
    현재 행(row)의 데이터(하이닉스 vs 레버리지)를 바탕으로 패턴을 분류합니다.
    (실제 구현 시에는 과거 15분 데이터프레임이 필요하므로, 여기서는 데이터 예시에 맞게 단순화했습니다.)
    """
    # 예시: 특정 컬럼이나 조건에 따라 패턴 리턴 (기본은 NORMAL)
    # 데이터셋에 미리 계산된 패턴 컬럼이 있다면 'return row["pattern"]' 형태로 쓰시면 됩니다.
    if 'pattern' in row:
        return row['pattern']
    return "NORMAL"

def adjust_trigger_percent(pattern):
    """ 패턴별 가변 익절선 변조 룰 """
    if pattern == "V_REVERSAL":
        return 0.25
    elif pattern == "CONVERGENCE":
        return 0.30
    elif pattern == "DIVERGENCE":
        return 0.35
    elif pattern == "EXPANSION":
        return 3.0  # 진입 차단 또는 극단적 보수 타점
    else:
        return 0.50  # NORMAL 평시 익절선 (0.5%)

def check_exit_condition(buy_price, current_price, elapsed_minutes, trigger_pct):
    """ 청산 판정 함수 (하드 손절 및 가변 익절) """
    loss_rate = ((current_price - buy_price) / buy_price) * 100
    
    # 1. 하드 로스컷 (최대 손절 제한: -3%)
    if loss_rate <= -3.0:
        return "손절"
        
    # 2. 가변 패턴 익절 적용
    if loss_rate >= trigger_pct:
        return "익절"
        
    return "HOLD"

def run_backtest():
    conn = sqlite3.connect('/root/trading/trading.db')
    # 날짜와 시간이 함께 정렬되도록 불러옵니다.
    df = pd.read_sql_query("SELECT * FROM price_history ORDER BY updated_at ASC", conn)
    conn.close()

    # 1. 자산 및 포지션 초기화
    balance = 10000000
    fee_rate = 0.0005
    
    current_position = "CASH"  # "CASH", "LONG"(레버리지), "SHORT"(인버스)
    buy_price = 0
    buy_time = None
    holding_qty = 0

    print("=== 백테스팅 시작 ===")
    
    for i in range(1, len(df)):
        prev_row = df.iloc[i-1]
        curr_row = df.iloc[i]
        
        # 2. 날짜 및 시간 파싱 ('YYYY-MM-DD HH:MM:SS' 또는 'HHMMSS' 대응)
        # 데이터 포맷에 맞게 datetime 처리가 필요합니다. 
        try:
            curr_dt = pd.to_datetime(curr_row['updated_at'])
            curr_time = curr_dt.time()
        except:
            # 만약 'HHMMSS' 문자열 형태라면 오늘 날짜를 임의로 붙여 처리
            curr_dt = datetime.strptime(str(curr_row['updated_at']), "%H%M%S")
            curr_time = curr_dt.time()

        # 3. 실시간 지표 및 모멘텀 계산 (이평선/MACD 제외)
        # 하이닉스(선행)의 1초/1분당 변동률 계산
        monitor_change = ((curr_row['monitor_price'] - prev_row['monitor_price']) / prev_row['monitor_price']) * 100
        
        # 스토캐스틱 크로스 판정 (데이터에 slow_k, slow_d 컬럼이 있다고 가정)
        is_golden_cross = (prev_row['slow_k'] <= prev_row['slow_d']) and (curr_row['slow_k'] > curr_row['slow_d'])
        is_dead_cross = (prev_row['slow_k'] >= prev_row['slow_d']) and (curr_row['slow_k'] < curr_row['slow_d'])
        
        # 모멘텀 정의
        is_market_pump = (monitor_change >= 0.2) or is_golden_cross  # 예시: 0.2% 이상 급등 또는 골든크로스
        is_market_crash = (monitor_change <= -0.2) or is_dead_cross # 예시: 0.2% 이상 급락 또는 데드크로스

        # 패턴 엔진 작동 및 익절선 가변 제어
        pattern = classify_dual_asset_pattern(curr_row)
        trigger_pct = adjust_trigger_percent(pattern)

        # ----------------------------------------
        # [A] 매수 / 스위칭 진입 로직
        # ----------------------------------------
        if pattern != "EXPANSION":  # 비동조 확산 구간 진입 차단
            
            # 현금 상태에서 레버리지 롱 진입
            if current_position == "CASH" and is_market_pump and is_golden_cross:
                buy_price = curr_row['last_price'] # 타겟 자산 가격 (KOR_LEV)
                buy_time = curr_dt
                holding_qty = balance / (buy_price * (1 + fee_rate))
                balance = 0
                current_position = "LONG"
                print(f"[{curr_dt}] [롱 매수] 가격: {buy_price:,.0f} | 패턴: {pattern}")
                
            # 현금 상태에서 인버스 숏 진입
            elif current_position == "CASH" and is_market_crash and is_dead_cross:
                buy_price = curr_row['inv_price']  # 타겟 자산 가격 (KOR_INV)
                buy_time = curr_dt
                holding_qty = balance / (buy_price * (1 + fee_rate))
                balance = 0
                current_position = "SHORT"
                print(f"[{curr_dt}] [숏 매수] 가격: {buy_price:,.0f} | 패턴: {pattern}")

            # 🔄 롱 -> 숏 실시간 즉시 스위칭
            elif current_position == "LONG" and is_market_crash and is_dead_cross:
                # 1. 기존 롱 청산
                balance = holding_qty * curr_row['last_price'] * (1 - fee_rate)
                print(f"[{curr_dt}] [롱->숏 스위칭 청산] 가격: {curr_row['last_price']:,.0f}")
                # 2. 즉시 숏 진입
                buy_price = curr_row['inv_price']
                buy_time = curr_dt
                holding_qty = balance / (buy_price * (1 + fee_rate))
                balance = 0
                current_position = "SHORT"
                print(f"[{curr_dt}] [숏 신규 스위칭] 가격: {buy_price:,.0f}")

            # 🔄 숏 -> 롱 실시간 즉시 스위칭
            elif current_position == "SHORT" and is_market_pump and is_golden_cross:
                # 1. 기존 숏 청산
                balance = holding_qty * curr_row['inv_price'] * (1 - fee_rate)
                print(f"[{curr_dt}] [숏->롱 스위칭 청산] 가격: {curr_row['inv_price']:,.0f}")
                # 2. 즉시 롱 진입
                buy_price = curr_row['last_price']
                buy_time = curr_dt
                holding_qty = balance / (buy_price * (1 + fee_rate))
                balance = 0
                current_position = "LONG"
                print(f"[{curr_dt}] [롱 신규 스위칭] 가격: {buy_price:,.0f}")

        # ----------------------------------------
        # [B] 청산(매도) 로직
        # ----------------------------------------
        if current_position != "CASH":
            # 경과 시간(분) 계산
            elapsed_minutes = (curr_dt - buy_time).total_seconds() / 60.0
            current_target_price = curr_row['last_price'] if current_position == "LONG" else curr_row['inv_price']
            
            # 1. 당일 장 마감 강제 청산 (오후 3시 20분 이후)
            if curr_time >= time(15, 20, 0):
                balance = holding_qty * current_target_price * (1 - fee_rate)
                print(f"[{curr_dt}] [장마감 동시청산] 가격: {current_target_price:,.0f} | 최종정산")
                holding_qty = 0
                current_position = "CASH"
                continue

            # 2. 실시간 익절 / 손절 체크
            exit_decision = check_exit_condition(buy_price, current_target_price, elapsed_minutes, trigger_pct)
            
            if exit_decision in ["익절", "손절"]:
                balance = holding_qty * current_target_price * (1 - fee_rate)
                profit_rate = ((current_target_price - buy_price) / buy_price) * 100
                print(f"[{curr_dt}] [{exit_decision} 청산] 가격: {current_target_price:,.0f} | 수익률: {profit_rate:.2f}% | 가변기준: {trigger_pct}%")
                holding_qty = 0
                current_position = "CASH"

    # 최종 자산 출력 (마지막에 포지션이 남아있다면 현재가로 정산)
    if current_position != "CASH":
        final_price = df.iloc[-1]['last_price'] if current_position == "LONG" else df.iloc[-1]['inv_price']
        balance = holding_qty * final_price * (1 - fee_rate)
        
    print(f"\n--- 백테스트 최종 결과 자산: {balance:,.0f}원 ---")

if __name__ == "__main__":
    run_backtest()