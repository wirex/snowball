import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, time

# ==========================================
# 📌 종목 티커 설정
# (KODEX 200 모니터링 기반으로 변경)
# ==========================================
MONITOR_TICKER = '069500'  # KODEX 200 (선행 모니터링 자산)
LONG_TICKER    = '069500'  # KODEX 레버리지 (롱 자산)
SHORT_TICKER   = '114800'  # KODEX 인버스 / 2X (숏 자산)

def calculate_stochastic(df, n=14, k_period=3, d_period=3):
    """ 스토캐스틱 Slow K, Slow D 계산 함수 """
    low_min = df['price'].rolling(window=n).min()
    high_max = df['price'].rolling(window=n).max()
    
    fast_k = 100 * ((df['price'] - low_min) / (high_max - low_min + 1e-9))
    slow_k = fast_k.rolling(window=k_period).mean()
    slow_d = slow_k.rolling(window=d_period).mean()
    
    return slow_k, slow_d

def classify_dual_asset_pattern(row):
    if 'pattern' in row and pd.notna(row['pattern']):
        return row['pattern']
    return "NORMAL"

def adjust_trigger_percent(pattern):
    if pattern == "V_REVERSAL":
        return 0.25
    elif pattern == "CONVERGENCE":
        return 0.30
    elif pattern == "DIVERGENCE":
        return 0.35
    elif pattern == "EXPANSION":
        return 3.0
    else:
        return 0.50

def check_exit_condition(buy_price, current_price, trigger_pct):
    if buy_price <= 0:
        return "HOLD"
    return_rate = ((current_price - buy_price) / buy_price) * 100
    if return_rate <= -3.0:
        return "손절"
    if return_rate >= trigger_pct:
        return "익절"
    return "HOLD"

def run_backtest():
    db_path = './trading_history0724.db'
    
    print("==========================================")
    print(f"📂 DB 읽기 및 데이터 전처리 시작 ({db_path})")
    
    try:
        conn = sqlite3.connect(db_path)
        raw_df = pd.read_sql_query("SELECT timestamp, ticker, price FROM minute_bars ORDER BY timestamp ASC", conn)
        conn.close()
    except Exception as e:
        print(f"❌ DB 로드 실패: {e}")
        return

    if raw_df.empty:
        print("⚠️ minute_bars 테이블이 비어 있습니다.")
        return

    # DB에 포함된 실제 ticker 목록 출력
    available_tickers = list(raw_df['ticker'].unique())
    print(f"🔍 DB 내 발견된 티커 목록: {available_tickers}")

    # 1. Pivot Table 변환 (timestamp 기준)
    df_pivot = raw_df.pivot_table(index='timestamp', columns='ticker', values='price').ffill().dropna()
    df_pivot.reset_index(inplace=True)

    # 문자열 매칭 유연화 (한글명 혹은 6자리 종목 코드 지원)
    def find_actual_ticker(target, keywords):
        if target in df_pivot.columns:
            return target
        for col in df_pivot.columns:
            if any(kw in str(col) for kw in keywords):
                return col
        return None

    real_monitor = find_actual_ticker(MONITOR_TICKER, ['200', 'KODEX200', '069500'])
    real_long    = find_actual_ticker(LONG_TICKER, ['레버리지', '122630'])
    real_short   = find_actual_ticker(SHORT_TICKER, ['인버스', '114800', '2X'])

    if not all([real_monitor, real_long, real_short]):
        print(f"\n❌ 필요한 종목을 DB에서 매칭하지 못했습니다.")
        print(f"   - 모니터링(KODEX 200): {real_monitor}")
        print(f"   - 롱(레버리지): {real_long}")
        print(f"   - 숏(인버스): {real_short}")
        print(f"👉 실제 DB의 티커명({available_tickers})에 맞게 상단 티커 코드를 맞춰주세요.")
        return

    print(f"✅ 종목 매칭 완료 -> 모니터링: [{real_monitor}], 롱: [{real_long}], 숏: [{real_short}]")

    # 백테스트 전용 데이터프레임 구성
    df = pd.DataFrame()
    df['updated_at'] = df_pivot['timestamp']
    df['monitor_price'] = df_pivot[real_monitor]
    df['last_price'] = df_pivot[real_long]
    df['inv_price'] = df_pivot[real_short]

    # 2. KODEX 200 기반 스토캐스틱 (Slow K, Slow D) 지표 계산
    df['slow_k'], df['slow_d'] = calculate_stochastic(pd.DataFrame({'price': df['monitor_price']}))

    df.dropna(inplace=True)
    df.reset_index(drop=True, inplace=True)

    # ==========================================
    # 🚀 백테스트 실행 시뮬레이터
    # ==========================================
    initial_balance = 10000000
    balance = initial_balance
    fee_rate = 0.0005  # 수수료 + 슬리피지 (0.05%)
    
    current_position = "CASH"
    buy_price = 0
    holding_qty = 0

    print(f"🚀 백테스팅 시작 (데이터 수: {len(df)}개 | 초기 자산: {initial_balance:,.0f}원)")
    print("==========================================")

    for i in range(1, len(df)):
        prev_row = df.iloc[i-1]
        curr_row = df.iloc[i]
        
        try:
            curr_dt = pd.to_datetime(curr_row['updated_at'])
            curr_time = curr_dt.time()
        except Exception:
            curr_dt = datetime.strptime(str(curr_row['updated_at']).zfill(6), "%H%M%S")
            curr_time = curr_dt.time()

        prev_monitor = prev_row['monitor_price']
        curr_monitor = curr_row['monitor_price']
        
        monitor_change = ((curr_monitor - prev_monitor) / prev_monitor) * 100 if prev_monitor > 0 else 0
        
        is_golden_cross = (prev_row['slow_k'] <= prev_row['slow_d']) and (curr_row['slow_k'] > curr_row['slow_d'])
        is_dead_cross = (prev_row['slow_k'] >= prev_row['slow_d']) and (curr_row['slow_k'] < curr_row['slow_d'])
        
        is_market_pump = (monitor_change >= 0.2) or is_golden_cross
        is_market_crash = (monitor_change <= -0.2) or is_dead_cross

        pattern = classify_dual_asset_pattern(curr_row)
        trigger_pct = adjust_trigger_percent(pattern)

        # [A] 진입 / 스위칭 로직
        if pattern != "EXPANSION":
            if current_position == "CASH" and is_market_pump and is_golden_cross:
                buy_price = curr_row['last_price']
                holding_qty = balance / (buy_price * (1 + fee_rate))
                balance = 0
                current_position = "LONG"
                print(f"[{curr_dt}] 🟢 [롱 매수] 진입가: {buy_price:,.0f}원 | KODEX 200: {curr_monitor:,.0f}원")

            elif current_position == "CASH" and is_market_crash and is_dead_cross:
                buy_price = curr_row['inv_price']
                holding_qty = balance / (buy_price * (1 + fee_rate))
                balance = 0
                current_position = "SHORT"
                print(f"[{curr_dt}] 🔴 [숏 매수] 진입가: {buy_price:,.0f}원 | KODEX 200: {curr_monitor:,.0f}원")

            elif current_position == "LONG" and is_market_crash and is_dead_cross:
                balance = holding_qty * curr_row['last_price'] * (1 - fee_rate)
                print(f"[{curr_dt}] 🔄 [롱->숏 스위칭] 롱 청산가: {curr_row['last_price']:,.0f}원")
                
                buy_price = curr_row['inv_price']
                holding_qty = balance / (buy_price * (1 + fee_rate))
                balance = 0
                current_position = "SHORT"
                print(f"[{curr_dt}] 🔴 [숏 신규 진입] 진입가: {buy_price:,.0f}원")

            elif current_position == "SHORT" and is_market_pump and is_golden_cross:
                balance = holding_qty * curr_row['inv_price'] * (1 - fee_rate)
                print(f"[{curr_dt}] 🔄 [숏->롱 스위칭] 숏 청산가: {curr_row['inv_price']:,.0f}원")
                
                buy_price = curr_row['last_price']
                holding_qty = balance / (buy_price * (1 + fee_rate))
                balance = 0
                current_position = "LONG"
                print(f"[{curr_dt}] 🟢 [롱 신규 진입] 진입가: {buy_price:,.0f}원")

        # [B] 청산 로직
        if current_position != "CASH":
            current_target_price = curr_row['last_price'] if current_position == "LONG" else curr_row['inv_price']
            
            if curr_time >= time(15, 20, 0):
                balance = holding_qty * current_target_price * (1 - fee_rate)
                profit_rate = ((current_target_price - buy_price) / buy_price) * 100
                print(f"[{curr_dt}] 🔔 [장마감 청산] 가격: {current_target_price:,.0f}원 | 수익률: {profit_rate:.2f}% | 잔고: {balance:,.0f}원")
                holding_qty = 0
                current_position = "CASH"
                continue

            exit_decision = check_exit_condition(buy_price, current_target_price, trigger_pct)
            
            if exit_decision in ["익절", "손절"]:
                balance = holding_qty * current_target_price * (1 - fee_rate)
                profit_rate = ((current_target_price - buy_price) / buy_price) * 100
                tag = "✨" if exit_decision == "익절" else "💥"
                print(f"[{curr_dt}] {tag} [{exit_decision} 청산] 가격: {current_target_price:,.0f}원 | 수익률: {profit_rate:.2f}% | 잔고: {balance:,.0f}원")
                holding_qty = 0
                current_position = "CASH"

    if current_position != "CASH":
        final_price = df.iloc[-1]['last_price'] if current_position == "LONG" else df.iloc[-1]['inv_price']
        balance = holding_qty * final_price * (1 - fee_rate)
        
    total_return = ((balance - initial_balance) / initial_balance) * 100
    print("==========================================")
    print(f"🏁 백테스트 종료")
    print(f"💵 최종 자산: {balance:,.0f} 원")
    print(f"📈 총 수익률: {total_return:.2f} %")
    print("==========================================")

if __name__ == "__main__":
    run_backtest()