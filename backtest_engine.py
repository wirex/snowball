#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
backtest_engine.py

현재 KODEX 200 <-> 인버스 스캘퍼의 QUANT 핵심 로직을
실전 주문/API와 분리하여 과거 1분봉 CSV로 재현하는 백테스트 엔진.

BULLISH = 069500 KODEX 200
BEARISH = 114800 KODEX 200선물인버스

실전 로직 기준
- 1분 변화폭
- 5분 변화폭
- 가격 vs MA5 + MA5 방향
- 가격 vs BB 중심선 + BB 중심선 방향
- 4개 점수 중 3개 이상이면 확인
- 반전은 SIGNAL_CONFIRM_COUNT회 연속 확인
- 4봉 즉시전환/4번째 DOJI 규칙은 제외
- 장중 휴식 구간 없음
- 급등/급락/BREAK 자체는 단독 스위칭 조건으로 사용하지 않음

CSV 입력은 KIS collector가 만든 파일(단일 파일 또는 디렉토리/와일드카드 pattern)을 지원한다.
"""

from __future__ import annotations

import argparse
import glob
import math
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional, List

import numpy as np
import pandas as pd

BULLISH = "BULLISH"
BEARISH = "BEARISH"
NEUTRAL = "NEUTRAL"
CASH = "CASH"

BULL_TICKER = "069500"
BEAR_TICKER = "114800"

DEFAULT_CASH = 10_000_000.0
DEFAULT_MIN_TREND = 0.15
DEFAULT_SIGNAL_CONFIRM_COUNT = 2
DEFAULT_BB_PERIOD = 20
DEFAULT_BB_STD = 2.0
DEFAULT_FEE = 0.00015
DEFAULT_SLIPPAGE = 0.00020
DEFAULT_RAPID_DROP = 0.30
DEFAULT_RAPID_RISE = 0.60


@dataclass
class Trade:
    timestamp: str
    action: str
    from_position: str
    to_position: str
    ticker: str
    market_price: float
    execution_price: float
    quantity: int
    pnl: float
    reason: str
    bull_score: int
    bear_score: int
    change_1m: float
    change_5m: float
    ma5: float
    bb_mid: float


@dataclass
class Result:
    initial_cash: float
    final_cash: float
    pnl: float
    return_pct: float
    completed_trades: int
    wins: int
    losses: int
    win_rate_pct: float
    max_drawdown_pct: float
    bullish_entries: int
    bearish_entries: int


def find_col(df: pd.DataFrame, names: list[str]) -> Optional[str]:
    cols = {str(c).strip().lower(): c for c in df.columns}
    for n in names:
        if n.lower() in cols:
            return cols[n.lower()]
    return None


def resolve_file_paths(path_pattern: str) -> List[Path]:
    """단일 파일 경로, 디렉토리 경로, 또는 와일드카드 패턴을 처리하여 파일 리스트로 반환"""
    p = Path(path_pattern)
    if p.is_dir():
        files = sorted(list(p.glob("*.csv")))
    elif "*" in path_pattern:
        files = sorted([Path(f) for f in glob.glob(path_pattern)])
    else:
        files = [p]
    
    existing_files = [f for f in files if f.exists()]
    if not existing_files:
        raise FileNotFoundError(f"CSV 파일을 찾을 수 없습니다: {path_pattern}")
    
    return existing_files


def load_csv(path_pattern: str) -> pd.DataFrame:
    files = resolve_file_paths(path_pattern)
    df_list = []

    for file_path in files:
        try:
            df_item = pd.read_csv(file_path)
            close_col = find_col(df_item, ["close", "stck_prpr", "종가", "price"])
            if close_col is None:
                continue

            time_col = find_col(df_item, ["timestamp", "datetime", "date_time", "date", "time", "stck_bsop_date"])
            
            # 날짜와 시간 컬럼이 분리된 경우 처리 (stck_bsop_date + stck_cntg_hour)
            date_col = find_col(df_item, ["stck_bsop_date", "date"])
            hour_col = find_col(df_item, ["stck_cntg_hour", "time"])

            if date_col and hour_col and date_col != hour_col:
                datetime_str = df_item[date_col].astype(str) + df_item[hour_col].astype(str).str.zfill(6)
                df_item["_timestamp"] = pd.to_datetime(datetime_str, format="%Y%m%d%H%M%S", errors="coerce")
            elif time_col:
                df_item["_timestamp"] = pd.to_datetime(df_item[time_col], errors="coerce")
            else:
                df_item["_timestamp"] = np.arange(len(df_item))

            df_item["_close"] = pd.to_numeric(df_item[close_col], errors="coerce")
            df_item = df_item.dropna(subset=["_close"]).copy()
            df_list.append(df_item)
        except Exception:
            continue

    if not df_list:
        raise ValueError(f"유효한 데이터를 불러오지 못했습니다: {path_pattern}")

    df = pd.concat(df_list, ignore_index=True)
    df = df.drop_duplicates("_timestamp")
    df = df.sort_values("_timestamp").reset_index(drop=True)
    return df


def features(df: pd.DataFrame, prefix: str) -> pd.DataFrame:
    out = df[["_timestamp", "_close"]].copy()
    out.rename(columns={"_close": f"{prefix}_close"}, inplace=True)
    c = out[f"{prefix}_close"]

    out[f"{prefix}_change_1m"] = c.pct_change(1) * 100.0
    out[f"{prefix}_change_5m"] = c.pct_change(5) * 100.0
    out[f"{prefix}_ma5"] = c.rolling(5).mean()
    out[f"{prefix}_ma5_prev"] = c.shift(1).rolling(5).mean()

    out[f"{prefix}_bb_mid"] = c.rolling(DEFAULT_BB_PERIOD).mean()
    out[f"{prefix}_bb_std"] = c.rolling(DEFAULT_BB_PERIOD).std(ddof=0)
    return out


def merge_data(bullish_path: str, bearish_path: str) -> pd.DataFrame:
    bull = features(load_csv(bullish_path), "bull")
    bear = features(load_csv(bearish_path), "bear")

    if pd.api.types.is_datetime64_any_dtype(bull["_timestamp"]) and pd.api.types.is_datetime64_any_dtype(bear["_timestamp"]):
        df = pd.merge_asof(
            bull.sort_values("_timestamp"),
            bear.sort_values("_timestamp"),
            on="_timestamp",
            direction="nearest",
            tolerance=pd.Timedelta(seconds=59),
        )
    else:
        df = pd.merge(bull, bear, on="_timestamp", how="inner")

    return df.dropna(subset=["bull_close", "bear_close"]).reset_index(drop=True)


def trend_state(closes: pd.Series, lookback: int = 5) -> str:
    """단순 추세선 돌파 판정. 핵심 점수에는 직접 포함하지 않는다."""
    if len(closes) < lookback + 1:
        return "NONE"
    now = float(closes.iloc[-1])
    prev_high = float(closes.iloc[-lookback-1:-1].max())
    prev_low = float(closes.iloc[-lookback-1:-1].min())
    if now > prev_high:
        return "BREAK_ABOVE"
    if now < prev_low:
        return "BREAK_BELOW"
    return "NONE"


def calc_signal(
    closes: pd.Series,
    min_trend_pct: float,
    bb_period: int,
    bb_std: float,
) -> dict:
    closes = pd.to_numeric(closes, errors="coerce").dropna().reset_index(drop=True)
    if len(closes) < 2:
        return {"raw_signal": NEUTRAL, "bull_score": 0, "bear_score": 0, "reason": "DATA_SHORT"}

    c_now = float(closes.iloc[-1])
    c_prev = float(closes.iloc[-2])
    change_1m = ((c_now - c_prev) / c_prev) * 100.0 if c_prev else 0.0

    if len(closes) >= 6:
        c_5m = float(closes.iloc[-6])
        change_5m = ((c_now - c_5m) / c_5m) * 100.0 if c_5m else 0.0
        five_available = True
    else:
        change_5m = 0.0
        five_available = False

    ma5 = float(closes.iloc[-5:].mean()) if len(closes) >= 5 else c_now
    ma5_prev = float(closes.iloc[-6:-1].mean()) if len(closes) >= 6 else ma5
    ma5_rising = ma5 > ma5_prev
    ma5_falling = ma5 < ma5_prev

    bb_available = len(closes) >= bb_period
    bb_mid = c_now
    bb_mid_prev = c_now
    bb_mid_rising = False
    bb_mid_falling = False
    if bb_available:
        mids = closes.rolling(bb_period).mean()
        stds = closes.rolling(bb_period).std(ddof=0)
        if pd.notna(mids.iloc[-1]):
            bb_mid = float(mids.iloc[-1])
            bb_mid_prev = float(mids.iloc[-2]) if pd.notna(mids.iloc[-2]) else bb_mid
            bb_mid_rising = bb_mid > bb_mid_prev
            bb_mid_falling = bb_mid < bb_mid_prev

    bullish_1m = change_1m >= min_trend_pct
    bearish_1m = change_1m <= -min_trend_pct
    bullish_5m = five_available and change_5m >= min_trend_pct
    bearish_5m = five_available and change_5m <= -min_trend_pct
    bullish_ma = c_now > ma5 and ma5_rising
    bearish_ma = c_now < ma5 and ma5_falling
    bullish_bb = bb_available and c_now > bb_mid and bb_mid_rising
    bearish_bb = bb_available and c_now < bb_mid and bb_mid_falling

    bull_score = int(bullish_1m) + int(bullish_5m) + int(bullish_ma) + int(bullish_bb)
    bear_score = int(bearish_1m) + int(bearish_5m) + int(bearish_ma) + int(bearish_bb)

    bull_confirm = bull_score >= 3
    bear_confirm = bear_score >= 3
    conflict = bull_confirm and bear_confirm

    raw_signal = NEUTRAL
    if not conflict and bull_confirm:
        raw_signal = BULLISH
    elif not conflict and bear_confirm:
        raw_signal = BEARISH

    return {
        "raw_signal": raw_signal,
        "bull_score": bull_score,
        "bear_score": bear_score,
        "bull_confirm": bull_confirm,
        "bear_confirm": bear_confirm,
        "conflict": conflict,
        "change_1m": change_1m,
        "change_5m": change_5m,
        "ma5": ma5,
        "ma5_rising": ma5_rising,
        "ma5_falling": ma5_falling,
        "bb_mid": bb_mid,
        "bb_mid_rising": bb_mid_rising,
        "bb_mid_falling": bb_mid_falling,
        "trend_state": trend_state(closes),
        "reason": f"BULL={bull_score}/4 BEAR={bear_score}/4 1M={change_1m:+.3f}% 5M={change_5m:+.3f}%",
    }


class Backtest:
    def __init__(self, cash: float, fee: float, slippage: float, min_trend: float, confirm_count: int, bb_period: int, bb_std: float):
        self.initial_cash = cash
        self.cash = cash
        self.fee = fee
        self.slippage = slippage
        self.min_trend = min_trend
        self.confirm_count = max(1, confirm_count)
        self.bb_period = max(2, bb_period)
        self.bb_std = bb_std

        self.position = CASH
        self.qty = 0
        self.entry_cost = 0.0
        self.entry_price = 0.0
        self.entry_ticker = ""

        self.pending_signal: Optional[str] = None
        self.pending_count = 0
        self.trades: list[Trade] = []
        self.equity: list[tuple] = []

    def exec_price(self, price: float, side: str) -> float:
        return price * (1 + self.slippage) if side == "BUY" else price * (1 - self.slippage)

    def buy(self, ts, position: str, ticker: str, market_price: float, sig: dict, reason: str):
        px = self.exec_price(market_price, "BUY")
        qty = int(math.floor(self.cash / (px * (1 + self.fee))))
        if qty <= 0:
            return
        gross = qty * px
        total = gross * (1 + self.fee)
        self.cash -= total
        self.position = position
        self.qty = qty
        self.entry_cost = total
        self.entry_price = px
        self.entry_ticker = ticker
        self.trades.append(Trade(str(ts), "BUY", CASH, position, ticker, market_price, px, qty, 0.0, reason, sig["bull_score"], sig["bear_score"], sig["change_1m"], sig["change_5m"], sig["ma5"], sig["bb_mid"]))

    def sell(self, ts, ticker: str, market_price: float, sig: dict, reason: str):
        if self.position == CASH or self.qty <= 0:
            return 0.0
        px = self.exec_price(market_price, "SELL")
        net = self.qty * px * (1 - self.fee)
        pnl = net - self.entry_cost
        old = self.position
        self.cash += net
        self.trades.append(Trade(str(ts), "SELL", old, CASH, ticker, market_price, px, self.qty, pnl, reason, sig["bull_score"], sig["bear_score"], sig["change_1m"], sig["change_5m"], sig["ma5"], sig["bb_mid"]))
        self.position = CASH
        self.qty = 0
        self.entry_cost = 0.0
        self.entry_price = 0.0
        self.entry_ticker = ""
        return pnl

    def current_equity(self, row: pd.Series) -> float:
        if self.position == BULLISH:
            return self.cash + self.qty * float(row["bull_close"])
        if self.position == BEARISH:
            return self.cash + self.qty * float(row["bear_close"])
        return self.cash

    def process(self, df: pd.DataFrame):
        bull_closes = df["bull_close"].reset_index(drop=True)
        bear_closes = df["bear_close"].reset_index(drop=True)

        for i in range(len(df)):
            row = df.iloc[i]
            ts = row["_timestamp"]

            bull_sig = calc_signal(bull_closes.iloc[: i + 1], self.min_trend, self.bb_period, self.bb_std)
            bear_sig = calc_signal(bear_closes.iloc[: i + 1], self.min_trend, self.bb_period, self.bb_std)

            bull_ok = bull_sig["raw_signal"] == BULLISH
            bear_ok = bear_sig["raw_signal"] == BEARISH

            if bull_ok and not bear_ok:
                raw = BULLISH
                sig = bull_sig
                reason = "KODEX " + bull_sig["reason"]
            elif bear_ok and not bull_ok:
                raw = BEARISH
                sig = bear_sig
                reason = "INVERSE " + bear_sig["reason"]
            else:
                raw = NEUTRAL
                sig = bull_sig
                reason = "NEUTRAL/CONFLICT " + bull_sig["reason"]

            if self.position == CASH:
                self.pending_signal = None
                self.pending_count = 0
                if raw == BULLISH:
                    self.buy(ts, BULLISH, BULL_TICKER, float(row["bull_close"]), sig, reason)
                elif raw == BEARISH:
                    self.buy(ts, BEARISH, BEAR_TICKER, float(row["bear_close"]), sig, reason)

            elif self.position == BULLISH:
                if raw == BEARISH:
                    if self.pending_signal != raw:
                        self.pending_signal = raw
                        self.pending_count = 1
                    else:
                        self.pending_count += 1
                    if self.pending_count >= self.confirm_count:
                        self.sell(ts, BULL_TICKER, float(row["bull_close"]), sig, "SWITCH_TO_BEARISH")
                        self.pending_signal = None
                        self.pending_count = 0
                        self.buy(ts, BEARISH, BEAR_TICKER, float(row["bear_close"]), bear_sig, reason)
                else:
                    self.pending_signal = None
                    self.pending_count = 0

            elif self.position == BEARISH:
                if raw == BULLISH:
                    if self.pending_signal != raw:
                        self.pending_signal = raw
                        self.pending_count = 1
                    else:
                        self.pending_count += 1
                    if self.pending_count >= self.confirm_count:
                        self.sell(ts, BEAR_TICKER, float(row["bear_close"]), sig, "SWITCH_TO_BULLISH")
                        self.pending_signal = None
                        self.pending_count = 0
                        self.buy(ts, BULLISH, BULL_TICKER, float(row["bull_close"]), bull_sig, reason)
                else:
                    self.pending_signal = None
                    self.pending_count = 0

            self.equity.append((ts, self.current_equity(row)))

        if len(df):
            row = df.iloc[-1]
            sig = calc_signal(bull_closes, self.min_trend, self.bb_period, self.bb_std)
            if self.position == BULLISH:
                self.sell(row["_timestamp"], BULL_TICKER, float(row["bull_close"]), sig, "END_OF_BACKTEST")
            elif self.position == BEARISH:
                self.sell(row["_timestamp"], BEAR_TICKER, float(row["bear_close"]), sig, "END_OF_BACKTEST")

    def result(self) -> Result:
        sells = [t for t in self.trades if t.action == "SELL"]
        wins = [t for t in sells if t.pnl > 0]
        losses = [t for t in sells if t.pnl <= 0]
        wr = len(wins) / len(sells) * 100 if sells else 0.0
        if self.equity:
            e = pd.Series([v for _, v in self.equity], dtype=float)
            dd = (e - e.cummax()) / e.cummax() * 100
            mdd = float(dd.min())
        else:
            mdd = 0.0
        return Result(self.initial_cash, self.cash, self.cash - self.initial_cash, (self.cash / self.initial_cash - 1) * 100, len(sells), len(wins), len(losses), wr, mdd, sum(t.action == "BUY" and t.to_position == BULLISH for t in self.trades), sum(t.action == "BUY" and t.to_position == BEARISH for t in self.trades))

    def save(self, out: Path):
        out.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([asdict(t) for t in self.trades]).to_csv(out / "trades.csv", index=False, encoding="utf-8-sig")
        pd.DataFrame(self.equity, columns=["timestamp", "equity"]).to_csv(out / "equity_curve.csv", index=False, encoding="utf-8-sig")


def main():
    p = argparse.ArgumentParser(description="KODEX 200 <-> 인버스 1분봉 백테스트")
    p.add_argument("--bullish", default="/Users/wirex/src/trading/kis_csv_data/KOR_069500_*.csv")
    p.add_argument("--bearish", default="/Users/wirex/src/trading/kis_csv_data/KOR_114800_*.csv")
    p.add_argument("--cash", type=float, default=DEFAULT_CASH)
    p.add_argument("--min-trend", type=float, default=DEFAULT_MIN_TREND)
    p.add_argument("--confirm", type=int, default=DEFAULT_SIGNAL_CONFIRM_COUNT)
    p.add_argument("--bb-period", type=int, default=DEFAULT_BB_PERIOD)
    p.add_argument("--bb-std", type=float, default=DEFAULT_BB_STD)
    p.add_argument("--fee", type=float, default=DEFAULT_FEE)
    p.add_argument("--slippage", type=float, default=DEFAULT_SLIPPAGE)
    p.add_argument("--output", default="backtest_results")
    args = p.parse_args()

    print("=" * 72)
    print("🚀 KODEX 200 ↔ 인버스 BACKTEST ENGINE")
    print("=" * 72)
    print(f"KODEX 200 : {args.bullish}")
    print(f"INVERSE   : {args.bearish}")
    print(f"초기자금  : {args.cash:,.0f}원")
    print(f"MIN_TREND : {args.min_trend:.3f}%")
    print(f"CONFIRM   : {args.confirm}회")
    print(f"BB        : {args.bb_period}, std={args.bb_std}")
    print(f"FEE       : {args.fee:.5f}")
    print(f"SLIPPAGE  : {args.slippage:.5f}")

    try:
        df = merge_data(args.bullish, args.bearish)
    except Exception as e:
        print(f"\n❌ 오류 발생: {e}")
        sys.exit(1)

    if len(df) < max(args.bb_period + 2, 10):
        raise ValueError(f"데이터가 부족합니다: {len(df)}개 봉")

    print(f"데이터    : {len(df):,}개 1분봉")
    print(f"기간      : {df['_timestamp'].iloc[0]} ~ {df['_timestamp'].iloc[-1]}")

    engine = Backtest(args.cash, args.fee, args.slippage, args.min_trend, args.confirm, args.bb_period, args.bb_std)
    engine.process(df)
    result = engine.result()
    engine.save(Path(args.output))

    print()
    print("=" * 72)
    print("📊 BACKTEST RESULT")
    print("=" * 72)
    print(f"최종자산       : {result.final_cash:,.0f}원")
    print(f"총손익         : {result.pnl:+,.0f}원")
    print(f"수익률         : {result.return_pct:+.2f}%")
    print(f"완료 거래      : {result.completed_trades:,}")
    print(f"승리 / 패배    : {result.wins:,} / {result.losses:,}")
    print(f"승률           : {result.win_rate_pct:.2f}%")
    print(f"최대낙폭 MDD   : {result.max_drawdown_pct:.2f}%")
    print(f"BULLISH 진입   : {result.bullish_entries:,}")
    print(f"BEARISH 진입   : {result.bearish_entries:,}")
    print("=" * 72)
    print(f"거래내역        : {Path(args.output) / 'trades.csv'}")
    print(f"자산곡선        : {Path(args.output) / 'equity_curve.csv'}")


if __name__ == "__main__":
    main()