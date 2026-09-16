#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA KAMA + ADX Walk-Forward / Out-of-Sample Test

목적
----
1) USA SOXL/SOXS 100일 데이터를 읽는다.
2) 전체 날짜를 시간순으로 정렬한다.
3) 앞 50% TRAIN 구간에서만 KAMA/ADX/확인봉/Cooldown을 탐색한다.
4) TRAIN에서 선택된 조합을 뒤 50% TEST(OOS)에 그대로 고정한다.
5) SOXL(+1) / SOXS(-1) 실제 가격을 사용해 스위칭 백테스트한다.
6) TRAIN / OOS 결과와 선택 파라미터를 CSV/JSON으로 저장한다.

중요
----
- OOS 구간의 가격을 사용해 파라미터를 재선택하지 않는다.
- 신호는 각 1분봉 종가로 계산하고 다음 1분봉부터 포지션 수익을 반영한다.
- 날짜가 바뀌면 overnight 포지션은 강제로 종료한다.
- 거래비용/슬리피지는 편도 기준.
- 데이터 파일명은 USA_SOXL_YYYYMMDD.csv / USA_SOXS_YYYYMMDD.csv 형식을 기대한다.
- 한 날짜에 390봉이 아닌 경우 해당 날짜는 자동으로 제외한다.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import zipfile
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd


DEFAULT_INITIAL = 10_000_000.0
DEFAULT_FEE_PCT = 0.015
DEFAULT_SLIPPAGE_PCT = 0.010


# ============================================================
# 데이터 로딩
# ============================================================

def read_csv_bytes(name: str, data: bytes) -> pd.DataFrame:
    encodings = ["utf-8-sig", "utf-8", "cp949", "euc-kr"]
    last = None
    for enc in encodings:
        try:
            from io import BytesIO
            df = pd.read_csv(BytesIO(data), encoding=enc)
            break
        except Exception as e:
            last = e
    else:
        raise ValueError(f"{name}: CSV 읽기 실패: {last}")

    # 컬럼명 표준화
    cols = {str(c).strip().lower(): c for c in df.columns}

    def pick(*names):
        for n in names:
            if n.lower() in cols:
                return cols[n.lower()]
        return None

    ts_col = pick("datetime", "date", "timestamp", "time", "local_datetime")
    o_col = pick("open", "stck_oprc")
    h_col = pick("high", "stck_hgpr")
    l_col = pick("low", "stck_lwpr")
    c_col = pick("close", "stck_prpr")

    if not all([ts_col, o_col, h_col, l_col, c_col]):
        raise ValueError(
            f"{name}: 필요한 컬럼이 없습니다. "
            f"현재={list(df.columns)}"
        )

    out = pd.DataFrame({
        "datetime": pd.to_datetime(df[ts_col], errors="coerce"),
        "open": pd.to_numeric(df[o_col], errors="coerce"),
        "high": pd.to_numeric(df[h_col], errors="coerce"),
        "low": pd.to_numeric(df[l_col], errors="coerce"),
        "close": pd.to_numeric(df[c_col], errors="coerce"),
    }).dropna()

    out = out.sort_values("datetime").drop_duplicates("datetime")
    out = out.set_index("datetime")
    return out


def load_from_zip(zip_path: Path) -> Tuple[Dict[str, Dict[pd.Timestamp, pd.DataFrame]], List[str]]:
    """
    returns:
      {"SOXL": {date: df_day}, "SOXS": {...}}
    """
    day_map = {"SOXL": {}, "SOXS": {}}
    bad_files = []

    pat = re.compile(r"USA_(SOXL|SOXS)_(\d{8})\.csv$", re.I)

    with zipfile.ZipFile(zip_path, "r") as z:
        for member in z.namelist():
            m = pat.search(Path(member).name)
            if not m:
                continue

            ticker = m.group(1).upper()

            try:
                raw = z.read(member)
                df = read_csv_bytes(member, raw)

                # 혼합 데이터(KIS extended + Twelve Data)도 정규장만 사용
                df = df.between_time("09:30:00", "15:59:59")

                if df.empty:
                    bad_files.append(f"{member}: 정규장 데이터 없음")
                    continue

                for d, g in df.groupby(df.index.date):
                    day = pd.Timestamp(d)
                    g = g.sort_index().copy()

                    # 미국 정규장 09:30~15:59 = 390개 1분봉
                    if len(g) != 390:
                        bad_files.append(
                            f"{member}: {d} rows={len(g)} (390 아님)"
                        )
                        continue

                    diffs = (
                        g.index.to_series()
                        .diff()
                        .dropna()
                        .dt.total_seconds()
                        .div(60)
                    )
                    if len(diffs) and not np.allclose(diffs.values, 1.0):
                        bad_files.append(f"{member}: {d} 1분 연속성 오류")
                        continue

                    day_map[ticker][day] = g

            except Exception as e:
                bad_files.append(f"{member}: 읽기 오류: {e}")

    return day_map, bad_files

def build_pair_days(day_map) -> Tuple[List[pd.Timestamp], Dict[pd.Timestamp, pd.DataFrame]]:
    common = sorted(set(day_map["SOXL"]) & set(day_map["SOXS"]))
    pair = {}

    for day in common:
        a = day_map["SOXL"][day]
        b = day_map["SOXS"][day]

        # 같은 시각만 남김
        x = a[["open", "high", "low", "close"]].copy()
        y = b[["open", "high", "low", "close"]].copy()

        idx = x.index.intersection(y.index)
        x = x.loc[idx]
        y = y.loc[idx]

        if len(idx) != 390:
            continue

        x.columns = [f"SOXL_{c}" for c in x.columns]
        y.columns = [f"SOXS_{c}" for c in y.columns]

        p = pd.concat([x, y], axis=1).sort_index()
        pair[day] = p

    return sorted(pair), pair


# ============================================================
# 지표
# ============================================================

def kama(series: pd.Series, period: int, fast: int = 2, slow: int = 30) -> pd.Series:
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
        coeff = sc.iloc[i]
        if pd.isna(coeff):
            coeff = slow_sc ** 2
        out.iloc[i] = prev + float(coeff) * (s.iloc[i] - prev)

    return out


def true_range(high, low, close):
    prev_close = close.shift(1)
    return pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)


def adx_di(df: pd.DataFrame, period: int = 14):
    high = df["SOXL_high"]
    low = df["SOXL_low"]
    close = df["SOXL_close"]

    prev_high = high.shift(1)
    prev_low = low.shift(1)

    up_move = high - prev_high
    down_move = prev_low - low

    plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)

    tr = true_range(high, low, close)

    atr = tr.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    plus = plus_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    minus = minus_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()

    plus_di = 100.0 * plus / atr.replace(0, np.nan)
    minus_di = 100.0 * minus / atr.replace(0, np.nan)

    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx = dx.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()

    return adx, plus_di, minus_di


def raw_signal(df: pd.DataFrame, kama_period: int, adx_period: int, adx_threshold: float) -> pd.Series:
    k = kama(df["SOXL_close"], kama_period)
    adx_v, plus_di, minus_di = adx_di(df, adx_period)

    # neutral은 "방향 미확정"이며 confirm 필터에서 기존 방향 유지에 사용
    out = pd.Series("NEUTRAL", index=df.index, dtype=object)

    bull = (
        (df["SOXL_close"] > k)
        & (plus_di > minus_di)
        & (adx_v >= adx_threshold)
    )
    bear = (
        (df["SOXL_close"] < k)
        & (minus_di > plus_di)
        & (adx_v >= adx_threshold)
    )

    out.loc[bull] = "BULLISH"
    out.loc[bear] = "BEARISH"
    return out


# ============================================================
# 확인봉
# ============================================================

def confirmed_position(raw: pd.Series, confirm: int) -> pd.Series:
    confirm = max(1, int(confirm))
    out = pd.Series("NEUTRAL", index=raw.index, dtype=object)

    current = "NEUTRAL"
    pending = None
    count = 0

    for i, sig in enumerate(raw.astype(str).str.upper()):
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
# USA 실제 SOXL/SOXS 스위칭 백테스트
# ============================================================

@dataclass
class BTResult:
    final_asset: float
    return_pct: float
    mdd_pct: float
    trades: int
    win_rate_pct: float
    avg_trade_pct: float
    avg_hold_min: float
    max_consecutive_loss: int
    switches: int


def max_drawdown(equity: pd.Series) -> float:
    if equity.empty:
        return 0.0
    peak = equity.cummax()
    dd = equity / peak - 1.0
    return float(dd.min() * 100.0)


def backtest_days(
    pair_days: Dict[pd.Timestamp, pd.DataFrame],
    days: List[pd.Timestamp],
    signal_params: dict,
    initial: float,
    fee_pct: float,
    slippage_pct: float,
    cooldown_minutes: float,
    confirmed_per_day=None,
):
    capital = float(initial)
    equity_points = []
    trades = []

    total_switches = 0
    last_switch_ts = None

    current_pos = 0     # +1 SOXL, -1 SOXS, 0 flat
    entry_ts = None
    entry_price = None
    entry_ticker = None

    one_way_cost = (fee_pct + slippage_pct) / 100.0

    for day in days:
        df = pair_days[day].copy()

        if confirmed_per_day is not None and day in confirmed_per_day:
            desired = confirmed_per_day[day]
        else:
            raw = raw_signal(
                df,
                signal_params["kama_period"],
                signal_params["adx_period"],
                signal_params["adx_threshold"],
            )
            desired = confirmed_position(
                raw,
                signal_params["confirm"],
            )

        # 당일만 사용하도록 처음에 리셋
        current_pos = 0
        entry_ts = None
        entry_price = None
        entry_ticker = None
        last_switch_ts = None

        for i, ts in enumerate(df.index):
            sig = desired.iloc[i]
            d = {"BULLISH": 1, "BEARISH": -1, "NEUTRAL": 0}.get(sig, 0)

            # cooldown
            if d != current_pos and d != 0 and current_pos != 0:
                if last_switch_ts is not None:
                    elapsed = (ts - last_switch_ts).total_seconds() / 60.0
                    if elapsed < cooldown_minutes:
                        d = current_pos

            prev_pos = current_pos

            if d != current_pos:
                # 기존 포지션 종료
                if current_pos != 0 and entry_ts is not None:
                    exit_ticker = "SOXL" if current_pos == 1 else "SOXS"
                    exit_price = float(df.loc[ts, f"{exit_ticker}_open"])

                    gross = ((exit_price - entry_price) / entry_price) * current_pos
                    net = gross - 2 * one_way_cost

                    capital *= (1.0 + net)

                    hold_min = (ts - entry_ts).total_seconds() / 60.0
                    trades.append({
                        "entry_time": entry_ts,
                        "exit_time": ts,
                        "direction": entry_ticker,
                        "entry_price": entry_price,
                        "exit_price": exit_price,
                        "return_pct": net * 100.0,
                        "hold_min": hold_min,
                    })

                # 새 포지션 진입: 다음 봉 open에서 체결
                if d != 0:
                    ticker = "SOXL" if d == 1 else "SOXS"
                    if i + 1 < len(df.index):
                        entry_ts = df.index[i + 1]
                        entry_price = float(df.iloc[i + 1][f"{ticker}_open"])
                        entry_ticker = ticker
                    else:
                        current_pos = 0
                        entry_ts = None
                        entry_price = None
                        entry_ticker = None
                        break
                else:
                    entry_ts = None
                    entry_price = None
                    entry_ticker = None

                current_pos = d
                total_switches += 1
                last_switch_ts = ts

            equity_points.append((ts, capital))

        # 하루 종료 시 마지막 포지션 청산: 마지막 종가
        if current_pos != 0 and entry_ts is not None:
            ticker = "SOXL" if current_pos == 1 else "SOXS"
            last_ts = df.index[-1]
            exit_price = float(df.iloc[-1][f"{ticker}_close"])

            gross = ((exit_price - entry_price) / entry_price) * current_pos
            net = gross - 2 * one_way_cost

            capital *= (1.0 + net)

            hold_min = (last_ts - entry_ts).total_seconds() / 60.0
            trades.append({
                "entry_time": entry_ts,
                "exit_time": last_ts,
                "direction": entry_ticker,
                "entry_price": entry_price,
                "exit_price": exit_price,
                "return_pct": net * 100.0,
                "hold_min": hold_min,
            })

        current_pos = 0
        entry_ts = None
        entry_price = None
        entry_ticker = None

    eq = pd.Series([v for _, v in equity_points], dtype=float)
    if eq.empty:
        eq = pd.Series([initial, capital], dtype=float)

    total_return = (capital / initial - 1.0) * 100.0

    if trades:
        ret = np.array([t["return_pct"] for t in trades], dtype=float)
        hold = np.array([t["hold_min"] for t in trades], dtype=float)
        losses = ret < 0

        max_loss = 0
        run = 0
        for x in losses:
            if x:
                run += 1
                max_loss = max(max_loss, run)
            else:
                run = 0

        win_rate = float((ret > 0).mean() * 100.0)
        avg_trade = float(ret.mean())
        avg_hold = float(hold.mean())
    else:
        win_rate = avg_trade = avg_hold = 0.0
        max_loss = 0

    return BTResult(
        final_asset=float(capital),
        return_pct=float(total_return),
        mdd_pct=max_drawdown(eq),
        trades=len(trades),
        win_rate_pct=win_rate,
        avg_trade_pct=avg_trade,
        avg_hold_min=avg_hold,
        max_consecutive_loss=int(max_loss),
        switches=int(total_switches),
    ), trades, eq


# ============================================================
# TRAIN 파라미터 탐색
# ============================================================

def optimize_train(
    pair_days,
    train_days,
    initial,
    fee_pct,
    slippage_pct,
    cooldown_values,
):
    """
    빠른 TRAIN 최적화:
    - KAMA/ADX 계산은 (KAMA period, ADX period, threshold)마다 1회만 수행
    - 확인봉/Cooldown 조합만 재사용
    - 기존 버전은 각 조합마다 지표를 다시 계산해서 매우 느렸음
    """
    candidates = []

    kama_values = [10, 12, 15, 18, 20, 22, 25]
    adx_period_values = [10, 12, 14, 16, 18]
    adx_threshold_values = [20, 22, 25, 28, 30, 32, 35, 38, 40]
    confirm_values = [5, 6, 7, 8]

    total = (
        len(kama_values)
        * len(adx_period_values)
        * len(adx_threshold_values)
        * len(confirm_values)
        * len(cooldown_values)
    )
    print(f"🔎 TRAIN 최적화 조합 수: {total:,}")
    print("⚡ 지표 캐시 방식으로 실행합니다.")

    # train_df를 한 번에 연결하되 날짜별 경계는 유지
    raw_cache = {}

    for kp in kama_values:
        for ap in adx_period_values:
            for ath in adx_threshold_values:
                key = (kp, ap, ath)
                per_day = {}
                for day in train_days:
                    per_day[day] = raw_signal(
                        pair_days[day],
                        kp,
                        ap,
                        ath,
                    )
                raw_cache[key] = per_day

    print(f"✅ raw signal cache 완료: {len(raw_cache):,}개")

    n = 0
    for kp in kama_values:
        for ap in adx_period_values:
            for ath in adx_threshold_values:
                raw_per_day = raw_cache[(kp, ap, ath)]

                for cf in confirm_values:
                    confirmed_per_day = {
                        day: confirmed_position(raw_per_day[day], cf)
                        for day in train_days
                    }

                    for cd in cooldown_values:
                        n += 1

                        params = {
                            "kama_period": kp,
                            "adx_period": ap,
                            "adx_threshold": ath,
                            "confirm": cf,
                            "cooldown": cd,
                        }

                        r, _, _ = backtest_days(
                            pair_days,
                            train_days,
                            params,
                            initial,
                            fee_pct,
                            slippage_pct,
                            cd,
                            confirmed_per_day=confirmed_per_day,
                        )

                        # 기존 백테스트 함수와 동일한 공정 비교 기준
                        if r.mdd_pct < -45:
                            score = -9999.0
                        else:
                            score = r.return_pct + 0.60 * r.mdd_pct

                        candidates.append({
                            **params,
                            **asdict(r),
                            "score": score,
                        })

                        if n % 250 == 0 or n == total:
                            print(
                                f"  진행 {n:,}/{total:,} "
                                f"({n / total * 100:.1f}%)"
                            )

    result = pd.DataFrame(candidates)

    result = result.replace(
        [np.inf, -np.inf], np.nan
    ).dropna(
        subset=["score", "return_pct", "mdd_pct"]
    )

    result = result.sort_values(
        ["score", "return_pct"],
        ascending=[False, False],
    ).reset_index(drop=True)

    return result


# ============================================================
# 메인
# ============================================================

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--data",
        default="/mnt/data/USA_100D_REGULAR_SESSION_CLEAN_20260916.zip",
    )
    ap.add_argument("--initial", type=float, default=DEFAULT_INITIAL)
    ap.add_argument("--fee", type=float, default=DEFAULT_FEE_PCT)
    ap.add_argument("--slippage", type=float, default=DEFAULT_SLIPPAGE_PCT)
    ap.add_argument(
        "--cooldowns",
        default="0,3,5,10",
        help="TRAIN에서 탐색할 cooldown(분), 예: 0,3,5,10",
    )
    ap.add_argument("--split", type=float, default=0.5)
    ap.add_argument("--output", default="usa_oos_results")
    args = ap.parse_args()

    data_path = Path(args.data)
    outdir = Path(args.output)
    outdir.mkdir(parents=True, exist_ok=True)

    cooldown_values = [float(x.strip()) for x in args.cooldowns.split(",") if x.strip()]

    print("=" * 78)
    print("🚀 USA KAMA + ADX OUT-OF-SAMPLE / WALK-FORWARD TEST")
    print("=" * 78)
    print(f"데이터        : {data_path}")
    print(f"초기자금      : ₩{args.initial:,.0f}")
    print(f"수수료        : {args.fee:.4f}% 편도")
    print(f"슬리피지      : {args.slippage:.4f}% 편도")
    print(f"TRAIN 비율    : {args.split:.1%}")
    print(f"Cooldown 탐색 : {cooldown_values}")
    print()

    day_map, bad_files = load_from_zip(data_path)
    days, pair_days = build_pair_days(day_map)

    print(f"✅ SOXL 정규장 파일/일수: {len(day_map['SOXL'])}")
    print(f"✅ SOXS 정규장 파일/일수: {len(day_map['SOXS'])}")
    print(f"✅ 실제 공통 페어 거래일: {len(days)}")

    if bad_files:
        print()
        print(f"⚠️ 제외된/검증 실패 데이터: {len(bad_files)}건")
        for x in bad_files[:30]:
            print("   ", x)
        if len(bad_files) > 30:
            print(f"   ... +{len(bad_files)-30}건")

    if len(days) < 40:
        raise SystemExit("❌ 공통 거래일이 너무 적습니다.")

    split_idx = int(math.floor(len(days) * args.split))
    split_idx = max(1, min(split_idx, len(days) - 1))

    train_days = days[:split_idx]
    test_days = days[split_idx:]

    print()
    print(f"TRAIN : {train_days[0].date()} ~ {train_days[-1].date()} ({len(train_days)}일)")
    print(f"OOS   : {test_days[0].date()} ~ {test_days[-1].date()} ({len(test_days)}일)")
    print()

    # --------------------------------------------------------
    # 1. TRAIN 최적화
    # --------------------------------------------------------
    train_rank = optimize_train(
        pair_days,
        train_days,
        args.initial,
        args.fee,
        args.slippage,
        cooldown_values,
    )

    train_rank.to_csv(
        outdir / "train_parameter_ranking.csv",
        index=False,
        encoding="utf-8-sig",
    )

    best = train_rank.iloc[0].to_dict()

    best_params = {
        "kama_period": int(best["kama_period"]),
        "adx_period": int(best["adx_period"]),
        "adx_threshold": float(best["adx_threshold"]),
        "confirm": int(best["confirm"]),
        "cooldown": float(best["cooldown"]),
    }

    print()
    print("=" * 78)
    print("🏆 TRAIN에서 선택된 파라미터")
    print("=" * 78)
    print(json.dumps(best_params, ensure_ascii=False, indent=2))
    print(f"TRAIN 수익률 : {best['return_pct']:+.2f}%")
    print(f"TRAIN MDD    : {best['mdd_pct']:.2f}%")
    print(f"TRAIN 거래수 : {int(best['trades'])}")
    print()

    # --------------------------------------------------------
    # 2. TRAIN 최종 재실행
    # --------------------------------------------------------
    train_result, train_trades, train_eq = backtest_days(
        pair_days,
        train_days,
        best_params,
        args.initial,
        args.fee,
        args.slippage,
        best_params["cooldown"],
    )

    # --------------------------------------------------------
    # 3. OOS 고정 테스트
    # --------------------------------------------------------
    oos_result, oos_trades, oos_eq = backtest_days(
        pair_days,
        test_days,
        best_params,
        args.initial,
        args.fee,
        args.slippage,
        best_params["cooldown"],
    )

    # OOS에는 절대 재최적화하지 않음
    print("=" * 78)
    print("🧪 OOS TEST — TRAIN에서 정한 파라미터 그대로 사용")
    print("=" * 78)
    print(f"파라미터      : {best_params}")
    print(f"OOS 기간      : {test_days[0].date()} ~ {test_days[-1].date()}")
    print(f"OOS 수익률    : {oos_result.return_pct:+.2f}%")
    print(f"OOS MDD       : {oos_result.mdd_pct:.2f}%")
    print(f"OOS 최종자산  : ₩{oos_result.final_asset:,.0f}")
    print(f"OOS 거래수    : {oos_result.trades}")
    print(f"OOS 승률      : {oos_result.win_rate_pct:.2f}%")
    print(f"OOS 평균거래  : {oos_result.avg_trade_pct:+.4f}%")
    print(f"OOS 평균보유  : {oos_result.avg_hold_min:.1f}분")
    print(f"OOS 연속손실  : {oos_result.max_consecutive_loss}")
    print()

    train_dict = asdict(train_result)
    oos_dict = asdict(oos_result)

    summary = {
        "data": str(data_path),
        "all_days": len(days),
        "train_days": len(train_days),
        "oos_days": len(test_days),
        "train_period": f"{train_days[0].date()}~{train_days[-1].date()}",
        "oos_period": f"{test_days[0].date()}~{test_days[-1].date()}",
        "best_params": best_params,
        "train": train_dict,
        "oos": oos_dict,
        "oos_return_vs_train_return_ratio": (
            oos_result.return_pct / train_result.return_pct
            if train_result.return_pct != 0 else None
        ),
    }

    with open(outdir / "oos_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    pd.DataFrame([
        {"period": "TRAIN", **train_dict},
        {"period": "OOS", **oos_dict},
    ]).to_csv(
        outdir / "train_vs_oos.csv",
        index=False,
        encoding="utf-8-sig",
    )

    pd.DataFrame(train_trades).to_csv(
        outdir / "train_trades.csv",
        index=False,
        encoding="utf-8-sig",
    )
    pd.DataFrame(oos_trades).to_csv(
        outdir / "oos_trades.csv",
        index=False,
        encoding="utf-8-sig",
    )

    pd.DataFrame({
        "equity": train_eq.values,
    }).to_csv(
        outdir / "train_equity.csv",
        index=False,
        encoding="utf-8-sig",
    )

    pd.DataFrame({
        "equity": oos_eq.values,
    }).to_csv(
        outdir / "oos_equity.csv",
        index=False,
        encoding="utf-8-sig",
    )

    print("=" * 78)
    print("📁 저장 완료")
    print("=" * 78)
    for p in sorted(outdir.iterdir()):
        print(" ", p)

    print()
    print("다음 판단은 OOS 결과를 기준으로 합니다.")
    print("특히 TRAIN 대비 OOS 수익률, MDD, 거래수, 연속손실을 확인하세요.")


if __name__ == "__main__":
    main()
