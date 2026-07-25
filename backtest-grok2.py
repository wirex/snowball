import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, time, timedelta
from scipy import stats
import sys

KOR_LEV = "069500"
KOR_INV = "114800"

TARGET_PROFIT_PCT = 10
TRAILING_START_PCT = 4    # 수익률 4% 이상 나야 트레일링 시작
TRAILING_STOP_PCT  = 1    # 고점 대비 하락 허용폭
HARD_STOP_PCT      = 1.5
FEE_RATE = 0.0005

def calculate_slope_and_r2(df, window=12):
    if len(df) < window: return 0.0, 0.0
    y = pd.to_numeric(df['price'].tail(window), errors='coerce').dropna().values
    if len(y) < window or np.all(y == y[0]): return 0.0, 0.0
    x = np.arange(len(y))
    slope, _, r_value, _, _ = stats.linregress(x, y)
    r2 = r_value ** 2
    scaled = (slope / y[-1]) * 100 if y[-1] > 0 else 0.0
    return scaled, r2

def run_backtest(db_path='./trading_history.db'):
    print("🚀 server.py v21 백테스트 (Trailing Start 적용)")

    conn = sqlite3.connect(db_path)
    raw = pd.read_sql_query("SELECT timestamp, ticker, price FROM minute_bars ORDER BY timestamp", conn)
    conn.close()

    pivot = raw.pivot_table(index='timestamp', columns='ticker', values='price').ffill().dropna().reset_index()
    pivot['timestamp'] = pd.to_datetime(pivot['timestamp'])
    pivot['date'] = pivot['timestamp'].dt.date

    dates = sorted(pivot['date'].unique())
    print(f"📅 총 {len(dates)}일 데이터: {dates}\n")

    total_balance = 10_000_000.0
    initial = total_balance
    all_trades = 0

    for trading_date in dates:
        print(f"\n{'='*60}")
        print(f"📆 {trading_date} 백테스트 시작")
        print('='*60)

        day_data = pivot[pivot['date'] == trading_date].copy().reset_index(drop=True)
        
        day_start_balance = total_balance
        balance = total_balance
        position = "NONE"
        entry_price = 0.0
        peak_price = 0.0
        trailing_activated = False   # 트레일링 시작 여부
        holding_qty = 0
        trade_count = 0
        last_ai_time = None

        for i in range(20, len(day_data)):
            row = day_data.iloc[i]
            dt = row['timestamp']
            lev_p = float(row[KOR_LEV])
            inv_p = float(row[KOR_INV])

            # ==================== Gemini AI 판단 (10분 주기) ====================
            if last_ai_time is None or (dt - last_ai_time) >= timedelta(minutes=10):
                last_ai_time = dt
                hist = day_data.iloc[max(0, i-40):i+1][[KOR_LEV]].rename(columns={KOR_LEV: 'price'})
                slope, r2 = calculate_slope_and_r2(hist)

                if slope > 0.09 and r2 > 0.55:
                    ai_signal = "BULLISH"
                elif slope < -0.07 and r2 > 0.55:
                    ai_signal = "BEARISH"
                else:
                    ai_signal = "NEUTRAL"

                print(f"[{dt.strftime('%H:%M')}] 🧠 AI: {ai_signal} (slope={slope:.4f})")

                # 반대 신호 → 스위칭/청산 매도
                if position != "NONE":
                    if (position == "LEV" and ai_signal == "BEARISH") or (position == "INV" and ai_signal == "BULLISH"):
                        curr = lev_p if position == "LEV" else inv_p
                        profit = (curr - entry_price) / entry_price * 100
                        balance = holding_qty * curr * (1 - FEE_RATE)
                        
                        print(f"  → 🛒 SELL {position} @ {curr:,.0f} (AI 스위칭 청산) | {profit:+.2f}% | 잔고 {balance:,.0f}원")
                        
                        position = "NONE"
                        trailing_activated = False
                        trade_count += 1
                        continue

                # 신규 진입 매수
                if position == "NONE":
                    if ai_signal == "BULLISH":
                        qty = balance / (lev_p * (1 + FEE_RATE))
                        entry_price = lev_p
                        peak_price = lev_p
                        trailing_activated = False
                        holding_qty = qty
                        position = "LEV"
                        trade_count += 1
                        print(f"  → 🟢 BUY LEV @ {lev_p:,.0f}")

                    elif ai_signal == "BEARISH":
                        qty = balance / (inv_p * (1 + FEE_RATE))
                        entry_price = inv_p
                        peak_price = inv_p
                        trailing_activated = False
                        holding_qty = qty
                        position = "INV"
                        trade_count += 1
                        print(f"  → 🔴 BUY INV @ {inv_p:,.0f}")

            # ==================== 손절 / 트레일링 / 익절 / 장마감 ====================
            if position != "NONE":
                curr = lev_p if position == "LEV" else inv_p
                profit = (curr - entry_price) / entry_price * 100

                # 1. Hard Stop (무조건 손절 매도)
                hard_price = entry_price * (1 - HARD_STOP_PCT / 100)
                if curr <= hard_price:
                    balance = holding_qty * curr * (1 - FEE_RATE)
                    print(f"[{dt.strftime('%H:%M')}] 🚨 SELL {position} @ {curr:,.0f} (HARD STOP) | {profit:+.2f}% | 잔고 {balance:,.0f}원")
                    position = "NONE"
                    trailing_activated = False
                    trade_count += 1
                    continue

                # 2. Trailing Start 조건 체크
                if not trailing_activated and profit >= TRAILING_START_PCT:
                    trailing_activated = True
                    peak_price = curr
                    print(f"[{dt.strftime('%H:%M')}] 🔔 Trailing 활성화 (수익률 {profit:+.2f}%)")

                # 3. Trailing Stop (트레일링 익절 매도)
                if trailing_activated:
                    if curr > peak_price:
                        peak_price = curr
                    trailing_price = peak_price * (1 - TRAILING_STOP_PCT / 100)
                    if curr <= trailing_price:
                        balance = holding_qty * curr * (1 - FEE_RATE)
                        print(f"[{dt.strftime('%H:%M')}] 🔻 SELL {position} @ {curr:,.0f} (TRAILING EXIT) | {profit:+.2f}% | 잔고 {balance:,.0f}원")
                        position = "NONE"
                        trailing_activated = False
                        trade_count += 1
                        continue

                # 4. 목표가 익절 매도
                if profit >= TARGET_PROFIT_PCT:
                    balance = holding_qty * curr * (1 - FEE_RATE)
                    print(f"[{dt.strftime('%H:%M')}] ✨ SELL {position} @ {curr:,.0f} (TARGET EXIT) | {profit:+.2f}% | 잔고 {balance:,.0f}원")
                    position = "NONE"
                    trailing_activated = False
                    trade_count += 1
                    continue

                # 5. 장마감 동시호가 전 강제 청산 매도 (15:20)
                if dt.time() >= time(15, 20):
                    balance = holding_qty * curr * (1 - FEE_RATE)
                    print(f"[{dt.strftime('%H:%M')}] ⌛ SELL {position} @ {curr:,.0f} (장마감 강제 청산) | {profit:+.2f}% | 잔고 {balance:,.0f}원")
                    position = "NONE"
                    trailing_activated = False
                    trade_count += 1

        # 하루 루프 종료 시 남은 포지션 예외 강제 청산 매도
        if position != "NONE":
            final = lev_p if position == "LEV" else inv_p
            profit = (final - entry_price) / entry_price * 100
            balance = holding_qty * final * (1 - FEE_RATE)
            print(f"[장마감 예외] ⌛ SELL {position} @ {final:,.0f} (일 마감 강제 청산) | {profit:+.2f}% | 잔고 {balance:,.0f}원")
            position = "NONE"

        daily_ret = (balance - day_start_balance) / day_start_balance * 100
        total_balance = balance
        all_trades += trade_count

        print(f"\n📊 [{trading_date}] 일별 결과")
        print(f"   거래 횟수 : {trade_count}회")
        print(f"   일 수익률 : {daily_ret:+.2f}%")
        print(f"   일 마감 자산 : {balance:,.0f}원")

    final_ret = (total_balance - initial) / initial * 100
    print("\n" + "="*70)
    print(f"🏁 전체 기간 ({len(dates)}일) 최종 결과")
    print(f"총 거래     : {all_trades}회")
    print(f"총 수익률   : {final_ret:+.2f}%")
    print(f"최종 자산   : {total_balance:,.0f}원")
    print("="*70)

if __name__ == "__main__":
    if len(sys.argv) > 1:
        db_path = sys.argv[1]
    else:
        db_path = './trading_history.db'
    
    print(f"📂 사용할 DB: {db_path}")
    run_backtest(db_path)