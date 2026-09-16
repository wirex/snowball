#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WaveEngine 알고리즘 비교 백테스트
--------------------------------
목적:
1) 현재 Supertrend 계열을 기준선으로 비교
2) KAMA + ADX
3) ZLEMA + ADX
4) KAMA + ADX + Donchian

중요:
- 실전 server.py를 수정하지 않습니다.
- KIS 1분봉 원천 데이터만 사용합니다.
- 신호는 각 봉 종가에서 계산하고, 포지션 수익률은 다음 봉부터 적용하여
  look-ahead를 피합니다.
- 현재 업로드된 kis_csv_data.zip 안의 KIS_1MIN_ALL.csv를 바로 읽을 수 있습니다.
- 069500 데이터만 있는 경우에는 "069500 롱/숏 합성"으로 알고리즘을 비교합니다.
  이는 실제 KODEX 인버스 수익률과 동일하지 않습니다.
- 114800 CSV를 별도로 넣으면 실제 레버리지/인버스 가격을 이용하도록 확장할 수 있습니다.

사용 예:
  python3 algorithm_compare_backtest.py

  python3 algorithm_compare_backtest.py \
      --data /Users/wirex/src/trading/kis_csv_data/KIS_1MIN_ALL.csv

옵션:
  --confirm 3          전환 확인 봉 수
  --cooldown 0         전환 후 재전환 금지 시간(분)
  --fee 0.0            편도 거래비용(%), 기본 0
  --slippage 0.0       편도 슬리피지(%), 기본 0
  --initial 10000000   초기자금
  --st 10               Supertrend period
  --st-mult 2.5         Supertrend multiplier
  --adx 14              ADX period
  --adx-th 20            ADX 추세 최소값
  --kama 10             KAMA period
  --zlema 21            ZLEMA period
  --donchian 20         Donchian period
  --csv-out result.csv   결과 CSV 저장

주의:
- 이 프로그램은 투자 권유 프로그램이 아닙니다.
- 데이터의 누락/장중 공백/실제 주문 체결비용에 따라 실거래 결과와 달라질 수 있습니다.
"""

from __future__ import annotations

import argparse
import io
import math
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd


# ============================================================
# 데이터
# ============================================================

def load_data(path: str) -> pd.DataFrame:
    p = Path(path)

    if not p.exists():
        # 기본 경로 후보
        candidates = [
            Path("/Users/wirex/src/trading/kis_csv_data/KIS_1MIN_ALL.csv"),
            Path("/mnt/data/algorithm_compare_inputs/KIS_1MIN_ALL.csv"),
            Path("/mnt/data/KIS_1MIN_ALL.csv"),
        ]
        for c in candidates:
            if c.exists():
                p = c
                break

    if p.suffix.lower() == ".zip":
        with zipfile.ZipFile(p) as z:
            names = z.namelist()
            target = next((n for n in names if n.upper().endswith("KIS_1MIN_ALL.CSV")), None)
            if target is None:
                target = next((n for n in names if "069500" in n.upper() and n.upper().endswith(".CSV")), None)
            if target is None:
                raise FileNotFoundError("ZIP 안에서 KIS_1MIN_ALL.csv 또는 069500 CSV를 찾지 못했습니다.")
            with z.open(target) as f:
                df = pd.read_csv(f)
    else:
        df = pd.read_csv(p)

    rename_map = {
        "stck_bsop_date": "date",
        "stck_cntg_hour": "time",
        "stck_prpr": "close",
        "stck_oprc": "open",
        "stck_hgpr": "high",
        "stck_lwpr": "low",
        "cntg_vol": "volume",
    }

    df = df.rename(columns=rename_map)

    if "datetime" not in df.columns:
        if "date" in df.columns and "time" in df.columns:
            df["datetime"] = pd.to_datetime(
                df["date"].astype(str) + " " + df["time"].astype(str),
                errors="coerce",
            )
        else:
            raise ValueError("datetime 컬럼을 찾을 수 없습니다.")

    if "ticker" in df.columns:
        ticker = (
            df["ticker"]
            .astype(str)
            .str.replace(".0", "", regex=False)
            .str.strip()
        )
        df = df[ticker.str.endswith("69500")]

    required = ["datetime", "open", "high", "low", "close"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"필수 컬럼 누락: {missing}")

    for c in ["open", "high", "low", "close", "volume"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
    df = df.dropna(subset=["datetime", "close", "high", "low"]).copy()
    df = df.sort_values("datetime").drop_duplicates("datetime")
    df = df.set_index("datetime")

    # 한국장 연속거래 구간.
    # 15:30 단일 경계/공백 바는 비교에서 제외하여 데이터 공백이 신호를 왜곡하지 않게 함.
    hm = df.index.strftime("%H:%M")
    df = df[(hm >= "09:00") & (hm <= "15:19")].copy()

    # 날짜별로 최소 데이터가 있는 거래일만 사용
    counts = df.groupby(df.index.date).size()
    valid_dates = set(counts[counts >= 100].index)
    df = df[[d in valid_dates for d in df.index.date]].copy()

    return df


# ============================================================
# 공통 지표
# ============================================================

def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev).abs(),
            (df["low"] - prev).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    tr = true_range(df)
    return tr.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    up = delta.clip(lower=0)
    down = -delta.clip(upper=0)
    au = up.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    ad = down.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = au / ad.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


# ============================================================
# A. Supertrend
# ============================================================

def supertrend_signal(df: pd.DataFrame, period: int = 10, multiplier: float = 2.5) -> pd.Series:
    a = atr(df, period)
    hl2 = (df["high"] + df["low"]) / 2.0

    upper = hl2 + multiplier * a
    lower = hl2 - multiplier * a

    final_upper = upper.copy()
    final_lower = lower.copy()
    direction = pd.Series(0, index=df.index, dtype=int)

    for i in range(1, len(df)):
        if pd.isna(a.iloc[i]):
            continue

        if (
            final_upper.iloc[i] > final_upper.iloc[i - 1]
            or df["close"].iloc[i - 1] > final_upper.iloc[i - 1]
        ):
            fu = upper.iloc[i]
        else:
            fu = final_upper.iloc[i - 1]

        if (
            final_lower.iloc[i] < final_lower.iloc[i - 1]
            or df["close"].iloc[i - 1] < final_lower.iloc[i - 1]
        ):
            fl = lower.iloc[i]
        else:
            fl = final_lower.iloc[i - 1]

        final_upper.iloc[i] = fu
        final_lower.iloc[i] = fl

        prev_dir = direction.iloc[i - 1]
        if prev_dir == 0:
            direction.iloc[i] = 1 if df["close"].iloc[i] >= hl2.iloc[i] else -1
        elif prev_dir == 1:
            direction.iloc[i] = -1 if df["close"].iloc[i] < fl else 1
        else:
            direction.iloc[i] = 1 if df["close"].iloc[i] > fu else -1

    return direction.map({1: "BULLISH", -1: "BEARISH", 0: "NEUTRAL"})


# ============================================================
# B. KAMA
# ============================================================

def kama(series: pd.Series, period: int = 10, fast: int = 2, slow: int = 30) -> pd.Series:
    s = series.astype(float)
    change = s.diff(period).abs()

    volatility = s.diff().abs().rolling(period).sum()
    er = (change / volatility.replace(0, np.nan)).fillna(0.0)

    fast_sc = 2.0 / (fast + 1.0)
    slow_sc = 2.0 / (slow + 1.0)
    sc = (er * (fast_sc - slow_sc) + slow_sc) ** 2

    out = pd.Series(np.nan, index=s.index, dtype=float)
    if len(s) == 0:
        return out

    first = min(period, len(s) - 1)
    out.iloc[first] = s.iloc[first]

    for i in range(first + 1, len(s)):
        prev = out.iloc[i - 1]
        if pd.isna(prev):
            prev = s.iloc[i - 1]
        out.iloc[i] = prev + sc.iloc[i] * (s.iloc[i] - prev)

    return out


# ============================================================
# ADX + DI
# ============================================================

def adx_di(df: pd.DataFrame, period: int = 14):
    high = df["high"]
    low = df["low"]
    prev_high = high.shift(1)
    prev_low = low.shift(1)

    up_move = high - prev_high
    down_move = prev_low - low

    plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)

    tr = true_range(df)

    atr_v = tr.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    plus = plus_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    minus = minus_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()

    plus_di = 100 * plus / atr_v.replace(0, np.nan)
    minus_di = 100 * minus / atr_v.replace(0, np.nan)

    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx_v = dx.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()

    return adx_v, plus_di, minus_di


def kama_adx_signal(df: pd.DataFrame, kama_period=10, adx_period=14, adx_threshold=20) -> pd.Series:
    k = kama(df["close"], kama_period)
    adx_v, plus, minus = adx_di(df, adx_period)

    out = pd.Series("NEUTRAL", index=df.index, dtype=object)

    bull = (df["close"] > k) & (plus > minus) & (adx_v >= adx_threshold)
    bear = (df["close"] < k) & (minus > plus) & (adx_v >= adx_threshold)

    out.loc[bull] = "BULLISH"
    out.loc[bear] = "BEARISH"
    return out


# ============================================================
# C. ZLEMA + ADX
# ============================================================

def zlema(series: pd.Series, period: int = 21) -> pd.Series:
    lag = max(1, (period - 1) // 2)
    adjusted = series + (series - series.shift(lag))
    return adjusted.ewm(span=period, adjust=False, min_periods=period).mean()


def zlema_adx_signal(df: pd.DataFrame, z_period=21, adx_period=14, adx_threshold=20) -> pd.Series:
    z = zlema(df["close"], z_period)
    adx_v, plus, minus = adx_di(df, adx_period)

    out = pd.Series("NEUTRAL", index=df.index, dtype=object)
    bull = (df["close"] > z) & (plus > minus) & (adx_v >= adx_threshold)
    bear = (df["close"] < z) & (minus > plus) & (adx_v >= adx_threshold)
    out.loc[bull] = "BULLISH"
    out.loc[bear] = "BEARISH"
    return out


# ============================================================
# D. KAMA + ADX + Donchian
# ============================================================

def kama_adx_donchian_signal(
    df: pd.DataFrame,
    kama_period=10,
    adx_period=14,
    adx_threshold=20,
    donchian_period=20,
) -> pd.Series:
    k = kama(df["close"], kama_period)
    adx_v, plus, minus = adx_di(df, adx_period)

    upper = df["high"].rolling(donchian_period).max().shift(1)
    lower = df["low"].rolling(donchian_period).min().shift(1)

    out = pd.Series("NEUTRAL", index=df.index, dtype=object)

    bull = (
        (df["close"] > k)
        & (plus > minus)
        & (adx_v >= adx_threshold)
        & (df["close"] > upper)
    )
    bear = (
        (df["close"] < k)
        & (minus > plus)
        & (adx_v >= adx_threshold)
        & (df["close"] < lower)
    )

    out.loc[bull] = "BULLISH"
    out.loc[bear] = "BEARISH"
    return out


# ============================================================
# 공통 확인봉 필터
# ============================================================

def confirmed_position(raw_signal: pd.Series, confirm: int = 3) -> pd.Series:
    """
    새로운 방향이 confirm개 연속 봉 유지될 때만 방향 전환.
    NEUTRAL은 기존 방향 유지에 사용하지 않고,
    새 방향 확인이 없으면 마지막 확정 방향을 유지합니다.
    """
    confirm = max(1, int(confirm))
    out = pd.Series("NEUTRAL", index=raw_signal.index, dtype=object)

    current = "NEUTRAL"
    pending = None
    count = 0

    for i, sig in enumerate(raw_signal.astype(str)):
        sig = sig.upper()

        if sig == current:
            pending = None
            count = 0
            out.iloc[i] = current
            continue

        if sig == "NEUTRAL":
            out.iloc[i] = current
            continue

        if sig != pending:
            pending = sig
            count = 1
        else:
            count += 1

        if count >= confirm:
            current = sig
            pending = None
            count = 0

        out.iloc[i] = current

    return out


# ============================================================
# 백테스트
# ============================================================

@dataclass
class Trade:
    entry_time: pd.Timestamp
    exit_time: pd.Timestamp
    direction: str
    entry_price: float
    exit_price: float
    return_pct: float
    hold_minutes: float


def max_drawdown(equity: pd.Series) -> float:
    peak = equity.cummax()
    dd = equity / peak - 1.0
    return float(dd.min() * 100.0)


def backtest(
    df: pd.DataFrame,
    signal: pd.Series,
    initial=10_000_000.0,
    fee_pct=0.0,
    slippage_pct=0.0,
    cooldown_minutes=0,
):
    """
    synthetic long/short:
      BULLISH -> +1 (069500 롱)
      BEARISH -> -1 (069500 숏)
      NEUTRAL -> 0
    실제 114800 가격이 제공되지 않은 경우의 공정 비교용입니다.
    """

    price = df["close"].astype(float)
    sig = signal.reindex(df.index).fillna("NEUTRAL")

    # 다음 봉 수익률에 현재 확정 포지션 적용
    desired = sig.map({"BULLISH": 1, "BEARISH": -1, "NEUTRAL": 0}).fillna(0).astype(int)

    # 날짜가 바뀌면 강제로 flat -> overnight 노출 방지
    dates = pd.Series(df.index.date, index=df.index)
    pos = []
    current_pos = 0
    last_switch = None

    for i, ts in enumerate(df.index):
        d = desired.iloc[i]

        if i > 0 and dates.iloc[i] != dates.iloc[i - 1]:
            current_pos = 0
            last_switch = ts

        if d != current_pos:
            if last_switch is not None:
                elapsed = (ts - last_switch).total_seconds() / 60.0
            else:
                elapsed = 1e9

            if cooldown_minutes > 0 and elapsed < cooldown_minutes:
                d = current_pos
            else:
                current_pos = int(d)
                last_switch = ts

        pos.append(current_pos)

    pos = pd.Series(pos, index=df.index, dtype=float)

    # t 신호는 t+1 수익에 적용
    ret = price.pct_change().fillna(0.0)
    pnl = pos.shift(1).fillna(0.0) * ret

    # 포지션이 바뀌는 순간 편도 비용 1회씩 적용
    turnover = pos.diff().abs().fillna(pos.abs())
    one_way_cost = (fee_pct + slippage_pct) / 100.0
    pnl_after = pnl - turnover * one_way_cost

    equity = initial * (1.0 + pnl_after).cumprod()

    # 거래 내역
    trades = []
    active_pos = 0
    entry_i = None
    entry_price = None

    for i in range(1, len(pos)):
        prev = int(pos.iloc[i - 1])
        cur = int(pos.iloc[i])

        if prev == 0 and cur != 0:
            active_pos = cur
            entry_i = i
            entry_price = float(price.iloc[i])

        elif prev != cur:
            if active_pos != 0 and entry_i is not None:
                exit_price = float(price.iloc[i])
                direction = "BULLISH" if active_pos == 1 else "BEARISH"
                gross = ((exit_price - entry_price) / entry_price) * active_pos
                cost2 = 2 * one_way_cost
                trade_ret = gross - cost2
                hold_min = (df.index[i] - df.index[entry_i]).total_seconds() / 60.0

                trades.append(
                    Trade(
                        entry_time=df.index[entry_i],
                        exit_time=df.index[i],
                        direction=direction,
                        entry_price=entry_price,
                        exit_price=exit_price,
                        return_pct=trade_ret * 100.0,
                        hold_minutes=hold_min,
                    )
                )

            if cur != 0:
                active_pos = cur
                entry_i = i
                entry_price = float(price.iloc[i])
            else:
                active_pos = 0
                entry_i = None
                entry_price = None

        # 날짜 종료 전 마지막 포지션은 다음 날짜 첫 봉에서 닫히지 않도록 별도 처리
        if i + 1 < len(pos) and dates.iloc[i + 1] != dates.iloc[i]:
            if active_pos != 0 and entry_i is not None:
                exit_price = float(price.iloc[i])
                direction = "BULLISH" if active_pos == 1 else "BEARISH"
                gross = ((exit_price - entry_price) / entry_price) * active_pos
                trade_ret = gross - 2 * one_way_cost
                hold_min = (df.index[i] - df.index[entry_i]).total_seconds() / 60.0

                trades.append(
                    Trade(
                        entry_time=df.index[entry_i],
                        exit_time=df.index[i],
                        direction=direction,
                        entry_price=entry_price,
                        exit_price=exit_price,
                        return_pct=trade_ret * 100.0,
                        hold_minutes=hold_min,
                    )
                )
                active_pos = 0
                entry_i = None
                entry_price = None

    final_asset = float(equity.iloc[-1]) if len(equity) else initial
    total_return = (final_asset / initial - 1.0) * 100.0

    if trades:
        win = [t for t in trades if t.return_pct > 0]
        win_rate = len(win) / len(trades) * 100.0
        avg_trade = np.mean([t.return_pct for t in trades])
        avg_hold = np.mean([t.hold_minutes for t in trades])

        max_consecutive_loss = 0
        run = 0
        for t in trades:
            if t.return_pct < 0:
                run += 1
                max_consecutive_loss = max(max_consecutive_loss, run)
            else:
                run = 0
    else:
        win_rate = 0.0
        avg_trade = 0.0
        avg_hold = 0.0
        max_consecutive_loss = 0

    return {
        "final_asset": final_asset,
        "return_pct": total_return,
        "mdd_pct": max_drawdown(equity),
        "trades": len(trades),
        "win_rate_pct": win_rate,
        "avg_trade_pct": avg_trade,
        "avg_hold_min": avg_hold,
        "max_consecutive_loss": max_consecutive_loss,
        "signal_flips": int((pos.diff().abs() > 0).sum()),
        "bull_bars_pct": float((pos == 1).mean() * 100.0),
        "bear_bars_pct": float((pos == -1).mean() * 100.0),
        "equity": equity,
        "trade_list": trades,
    }


# ============================================================
# 실행
# ============================================================

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="/mnt/data/algorithm_compare_inputs/kis_csv_data.zip")
    ap.add_argument("--confirm", type=int, default=3)
    ap.add_argument("--cooldown", type=int, default=0)
    ap.add_argument("--fee", type=float, default=0.0)
    ap.add_argument("--slippage", type=float, default=0.0)
    ap.add_argument("--initial", type=float, default=10_000_000.0)
    ap.add_argument("--st", type=int, default=10)
    ap.add_argument("--st-mult", type=float, default=2.5)
    ap.add_argument("--adx", type=int, default=14)
    ap.add_argument("--adx-th", type=float, default=20.0)
    ap.add_argument("--kama", type=int, default=10)
    ap.add_argument("--zlema", type=int, default=21)
    ap.add_argument("--donchian", type=int, default=20)
    ap.add_argument("--csv-out", default="algorithm_compare_result.csv")
    args = ap.parse_args()

    df = load_data(args.data)

    if df.empty:
        raise RuntimeError("백테스트 데이터가 없습니다.")

    print("=" * 88)
    print("🚀 WAVEENGINE ALGORITHM COMPARISON BACKTEST")
    print("=" * 88)
    print(f"데이터       : {args.data}")
    print(f"기간         : {df.index.min()} ~ {df.index.max()}")
    print(f"1분봉 수     : {len(df):,}")
    print(f"거래일 수    : {len(set(df.index.date)):,}")
    print(f"초기자금     : ₩{args.initial:,.0f}")
    print(f"확인봉       : {args.confirm}")
    print(f"Cooldown     : {args.cooldown}분")
    print(f"수수료       : {args.fee:.4f}% 편도")
    print(f"슬리피지     : {args.slippage:.4f}% 편도")
    print()
    print("⚠️ 현재 데이터에는 069500이므로 P&L은 069500 롱/숏 합성 기준입니다.")
    print("   실제 114800 인버스 가격을 사용한 결과가 아닙니다.")
    print()

    raw = {
        "A. Supertrend": supertrend_signal(df, args.st, args.st_mult),
        "B. KAMA + ADX": kama_adx_signal(df, args.kama, args.adx, args.adx_th),
        "C. ZLEMA + ADX": zlema_adx_signal(df, args.zlema, args.adx, args.adx_th),
        "D. KAMA + ADX + Donchian": kama_adx_donchian_signal(
            df, args.kama, args.adx, args.adx_th, args.donchian
        ),
    }

    results = []
    for name, r in raw.items():
        confirmed = confirmed_position(r, args.confirm)
        bt = backtest(
            df,
            confirmed,
            initial=args.initial,
            fee_pct=args.fee,
            slippage_pct=args.slippage,
            cooldown_minutes=args.cooldown,
        )
        row = {
            "algorithm": name,
            "final_asset": bt["final_asset"],
            "return_pct": bt["return_pct"],
            "mdd_pct": bt["mdd_pct"],
            "trades": bt["trades"],
            "win_rate_pct": bt["win_rate_pct"],
            "avg_trade_pct": bt["avg_trade_pct"],
            "avg_hold_min": bt["avg_hold_min"],
            "max_consecutive_loss": bt["max_consecutive_loss"],
            "signal_flips": bt["signal_flips"],
            "bull_bars_pct": bt["bull_bars_pct"],
            "bear_bars_pct": bt["bear_bars_pct"],
        }
        results.append(row)

    out = pd.DataFrame(results)

    print("=" * 88)
    print("📊 알고리즘 비교 결과")
    print("=" * 88)

    cols = [
        "algorithm",
        "final_asset",
        "return_pct",
        "mdd_pct",
        "trades",
        "win_rate_pct",
        "avg_trade_pct",
        "avg_hold_min",
        "max_consecutive_loss",
        "signal_flips",
    ]

    display_df = out[cols].copy()
    display_df["final_asset"] = display_df["final_asset"].map(lambda x: f"{x:,.0f}")
    display_df["return_pct"] = display_df["return_pct"].map(lambda x: f"{x:+.2f}%")
    display_df["mdd_pct"] = display_df["mdd_pct"].map(lambda x: f"{x:+.2f}%")
    display_df["win_rate_pct"] = display_df["win_rate_pct"].map(lambda x: f"{x:.2f}%")
    display_df["avg_trade_pct"] = display_df["avg_trade_pct"].map(lambda x: f"{x:+.3f}%")
    display_df["avg_hold_min"] = display_df["avg_hold_min"].map(lambda x: f"{x:.1f}")
    print(display_df.to_string(index=False))

    print()
    print("해석용 체크 항목")
    print("  - trades가 지나치게 많으면 1분봉 핑퐁 가능성")
    print("  - MDD는 절대값이 클수록 위험 구간이 큼")
    print("  - win rate 하나만으로 알고리즘을 판단하지 않음")
    print("  - signal_flips는 방향 전환 빈도 확인용")
    print("  - 실제 인버스 ETF 가격 백테스트와는 결과가 달라질 수 있음")

    out.to_csv(args.csv_out, index=False, encoding="utf-8-sig")
    print()
    print(f"✅ 결과 CSV 저장: {args.csv_out}")


if __name__ == "__main__":
    main()
