#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA KAMA + ADX + MA20 + 5M MOMENTUM TRUE WALK-FORWARD

목적
- USA SOXL/SOXS 실제 1분봉 92일 공통 유효 데이터 사용
- 각 WF에서 TRAIN으로만 파라미터 탐색
- 다음 OOS 구간에는 선택 파라미터 고정
- KAMA + ADX에 MA20 방향/거리 + 5분 모멘텀을 함께 적용
- OOS 구간은 서로 겹치지 않는다.

신호
BULL:
  close > KAMA
  +DI > -DI
  ADX >= threshold
  close > MA20 + margin
  MA20 slope > +slope margin
  5분 수익률 >= +momentum threshold

BEAR:
  close < KAMA
  -DI > +DI
  ADX >= threshold
  close < MA20 - margin
  MA20 slope < -slope margin
  5분 수익률 <= -momentum threshold

중립 조건에서는 직전 방향 유지.
확인봉은 연속 N봉.
Cooldown은 방향 전환 후 분 단위.
"""

from __future__ import annotations

import argparse
import json
import re
import zipfile
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd

try:
    from numba import njit
    NUMBA = True
except Exception:
    NUMBA = False
    def njit(*args, **kwargs):
        def deco(f):
            return f
        return deco


INITIAL = 10_000_000.0
FEE = 0.015
SLIPPAGE = 0.010


# 제한된 탐색 범위: 과최적화 방지
KAMA_VALUES = [10, 12, 15, 18, 20]
ADX_PERIOD_VALUES = [12, 14, 18]
ADX_THRESHOLD_VALUES = [25, 30, 35, 40]
MA20_MARGIN_VALUES = [0.00, 0.10, 0.20, 0.30]
MA20_SLOPE_VALUES = [0.00, 0.05, 0.10, 0.20]
MOM5_VALUES = [0.00, 0.10, 0.20, 0.30]
CONFIRM_VALUES = [5, 6, 7]
COOLDOWN_VALUES = [0, 5, 10]

# 총 5*3*4*4*4*4*3*3 = 8640
# 너무 공격적인 조합을 피하기 위해 score에 MDD penalty 적용.


# ============================================================
# DATA
# ============================================================

def read_csv_bytes(name, raw):
    last = None
    for enc in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            df = pd.read_csv(BytesIO(raw), encoding=enc)
            break
        except Exception as e:
            last = e
    else:
        raise ValueError(f"{name}: CSV 읽기 실패: {last}")

    cols = {str(c).strip().lower(): c for c in df.columns}

    def pick(*names):
        for n in names:
            if n.lower() in cols:
                return cols[n.lower()]
        return None

    tc = pick("datetime", "date", "timestamp", "time", "local_datetime")
    oc = pick("open", "stck_oprc")
    hc = pick("high", "stck_hgpr")
    lc = pick("low", "stck_lwpr")
    cc = pick("close", "stck_prpr")
    if not all((tc, oc, hc, lc, cc)):
        raise ValueError(f"{name}: 필수 컬럼 부족")

    out = pd.DataFrame({
        "datetime": pd.to_datetime(df[tc], errors="coerce"),
        "open": pd.to_numeric(df[oc], errors="coerce"),
        "high": pd.to_numeric(df[hc], errors="coerce"),
        "low": pd.to_numeric(df[lc], errors="coerce"),
        "close": pd.to_numeric(df[cc], errors="coerce"),
    }).dropna().sort_values("datetime").drop_duplicates("datetime")

    return out.set_index("datetime")


def load_pair_days(zpath):
    raw = {"SOXL": {}, "SOXS": {}}
    bad = []
    pat = re.compile(r"USA_(SOXL|SOXS)_(\d{8})\.csv$", re.I)

    with zipfile.ZipFile(zpath, "r") as z:
        members = [n for n in z.namelist() if pat.search(Path(n).name)]
        print(f"📦 CSV 후보={len(members)}", flush=True)

        for member in members:
            try:
                ticker = pat.search(Path(member).name).group(1).upper()
                df = read_csv_bytes(member, z.read(member))
                df = df.between_time("09:30:00", "15:59:59")

                for d, g in df.groupby(df.index.date):
                    d = pd.Timestamp(d)
                    g = g.sort_index()

                    if len(g) != 390:
                        bad.append(f"{member} {d.date()} rows={len(g)}")
                        continue

                    dif = g.index.to_series().diff().dropna().dt.total_seconds().div(60)
                    if len(dif) and not np.allclose(dif.values, 1.0):
                        bad.append(f"{member} {d.date()} 1분 연속성 오류")
                        continue

                    raw[ticker][d] = g

            except Exception as e:
                bad.append(f"{member}: {e}")

    common = sorted(set(raw["SOXL"]) & set(raw["SOXS"]))
    pair = {}

    for d in common:
        a = raw["SOXL"][d]
        b = raw["SOXS"][d]
        idx = a.index.intersection(b.index)
        if len(idx) != 390:
            continue

        pair[d] = (
            a.reset_index(drop=True),
            b.reset_index(drop=True)
        )

    print(f"✅ SOXL={len(raw['SOXL'])}일", flush=True)
    print(f"✅ SOXS={len(raw['SOXS'])}일", flush=True)
    print(f"✅ 공통 유효={len(pair)}일", flush=True)
    if bad:
        print(f"⚠️ 제외={len(bad)}개", flush=True)

    return sorted(pair), pair


# ============================================================
# INDICATORS
# ============================================================

@njit(cache=False)
def kama_numba(close, period, fast=2, slow=30):
    n = len(close)
    out = np.empty(n)
    out[:] = np.nan

    first = min(period, n - 1)
    out[first] = close[first]

    fast_sc = 2.0 / (fast + 1.0)
    slow_sc = 2.0 / (slow + 1.0)

    for i in range(first + 1, n):
        change = abs(close[i] - close[i - period])
        vol = 0.0
        for j in range(i - period + 1, i + 1):
            vol += abs(close[j] - close[j - 1])
        er = 0.0 if vol == 0 else change / vol
        sc = (er * (fast_sc - slow_sc) + slow_sc) ** 2

        prev = out[i - 1]
        if np.isnan(prev):
            prev = close[i - 1]

        out[i] = prev + sc * (close[i] - prev)

    return out


@njit(cache=False)
def adx_numba(high, low, close, period):
    n = len(close)

    tr = np.zeros(n)
    pdm = np.zeros(n)
    mdm = np.zeros(n)

    for i in range(n):
        if i == 0:
            tr[i] = high[i] - low[i]
            continue

        tr[i] = max(
            high[i] - low[i],
            abs(high[i] - close[i - 1]),
            abs(low[i] - close[i - 1]),
        )

        up = high[i] - high[i - 1]
        down = low[i - 1] - low[i]

        if up > down and up > 0:
            pdm[i] = up
        if down > up and down > 0:
            mdm[i] = down

    alpha = 1.0 / period
    atr = np.full(n, np.nan)
    plus = np.full(n, np.nan)
    minus = np.full(n, np.nan)

    if n > period:
        atr[period - 1] = np.mean(tr[:period])
        plus[period - 1] = np.mean(pdm[:period])
        minus[period - 1] = np.mean(mdm[:period])

        for i in range(period, n):
            atr[i] = atr[i - 1] + alpha * (tr[i] - atr[i - 1])
            plus[i] = plus[i - 1] + alpha * (pdm[i] - plus[i - 1])
            minus[i] = minus[i - 1] + alpha * (mdm[i] - minus[i - 1])

    pdi = np.full(n, np.nan)
    mdi = np.full(n, np.nan)
    dx = np.full(n, np.nan)
    adx = np.full(n, np.nan)

    for i in range(period - 1, n):
        if np.isnan(atr[i]) or atr[i] == 0:
            continue
        pdi[i] = 100.0 * plus[i] / atr[i]
        mdi[i] = 100.0 * minus[i] / atr[i]
        den = pdi[i] + mdi[i]
        if den != 0:
            dx[i] = 100.0 * abs(pdi[i] - mdi[i]) / den

    hi = min(n, 2 * period - 1)
    if hi > period - 1:
        s = 0.0
        cnt = 0
        for i in range(period - 1, hi):
            if not np.isnan(dx[i]):
                s += dx[i]
                cnt += 1
        if cnt:
            adx[hi - 1] = s / cnt
            for i in range(hi, n):
                if not np.isnan(dx[i]):
                    adx[i] = adx[i - 1] + alpha * (dx[i] - adx[i - 1])

    return adx, pdi, mdi


@njit(cache=False)
def raw_combo_numba(close, high, low, kp, ap, ath, ma_margin, ma_slope, mom5):
    k = kama_numba(close, kp, 2, 30)
    adx, pdi, mdi = adx_numba(high, low, close, ap)

    n = len(close)
    out = np.zeros(n, dtype=np.int8)

    # MA20 in percent distance from current price, and slope in percent.
    ma20 = np.full(n, np.nan)
    for i in range(19, n):
        s = 0.0
        for j in range(i - 19, i + 1):
            s += close[j]
        ma20[i] = s / 20.0

    for i in range(n):
        if i < 20 or i < 5:
            continue
        if (np.isnan(k[i]) or np.isnan(adx[i]) or
            np.isnan(pdi[i]) or np.isnan(mdi[i]) or np.isnan(ma20[i])):
            continue

        dist = (close[i] - ma20[i]) / close[i] * 100.0
        slope = (ma20[i] - ma20[i - 5]) / ma20[i - 5] * 100.0
        mom = (close[i] - close[i - 5]) / close[i - 5] * 100.0

        bull = (
            close[i] > k[i]
            and pdi[i] > mdi[i]
            and adx[i] >= ath
            and dist >= ma_margin
            and slope >= ma_slope
            and mom >= mom5
        )

        bear = (
            close[i] < k[i]
            and mdi[i] > pdi[i]
            and adx[i] >= ath
            and dist <= -ma_margin
            and slope <= -ma_slope
            and mom <= -mom5
        )

        if bull:
            out[i] = 1
        elif bear:
            out[i] = -1

    return out


@njit(cache=False)
def confirm_numba(raw, confirm):
    out = np.zeros(len(raw), dtype=np.int8)
    current = 0
    pending = 0
    count = 0

    for i in range(len(raw)):
        sig = raw[i]

        if sig == current:
            pending = 0
            count = 0
            out[i] = current
            continue

        if sig == 0:
            out[i] = current
            continue

        if sig != pending:
            pending = sig
            count = 1
        else:
            count += 1

        if count >= confirm:
            current = sig
            pending = 0
            count = 0

        out[i] = current

    return out


# ============================================================
# BACKTEST
# ============================================================

@njit(cache=False)
def backtest_day(soxl_open, soxl_close, soxs_open, soxs_close,
                 desired, cooldown, initial, one_way_cost):
    capital = initial
    pos = 0
    last_switch = -10**9
    peak = capital
    mdd = 0.0

    trades = 0
    wins = 0
    ret_sum = 0.0
    hold_sum = 0.0
    loss_run = 0
    max_loss = 0

    entry_idx = -1
    entry_price = 0.0

    for i in range(len(desired)):
        d = desired[i]

        if d != 0 and d != pos and pos != 0:
            if i - last_switch < cooldown:
                d = pos

        if d != pos:
            if pos != 0 and entry_idx >= 0:
                exit_price = soxl_open[i] if pos == 1 else soxs_open[i]
                gross = ((exit_price - entry_price) / entry_price) * pos
                net = gross - 2.0 * one_way_cost
                capital *= 1.0 + net

                trades += 1
                ret_sum += net * 100.0
                hold_sum += (i - entry_idx)

                if net > 0:
                    wins += 1
                    loss_run = 0
                else:
                    loss_run += 1
                    if loss_run > max_loss:
                        max_loss = loss_run

            if d != 0 and i + 1 < len(desired):
                entry_idx = i + 1
                entry_price = soxl_open[i + 1] if d == 1 else soxs_open[i + 1]
            else:
                entry_idx = -1
                entry_price = 0.0
                d = 0

            pos = d
            last_switch = i

        if capital > peak:
            peak = capital
        dd = capital / peak - 1.0
        if dd < mdd:
            mdd = dd

    if pos != 0 and entry_idx >= 0:
        exit_price = soxl_close[-1] if pos == 1 else soxs_close[-1]
        gross = ((exit_price - entry_price) / entry_price) * pos
        net = gross - 2.0 * one_way_cost
        capital *= 1.0 + net

        trades += 1
        ret_sum += net * 100.0
        hold_sum += len(desired) - 1 - entry_idx

        if net > 0:
            wins += 1
        else:
            loss_run += 1
            if loss_run > max_loss:
                max_loss = loss_run

    if capital > peak:
        peak = capital
    dd = capital / peak - 1.0
    if dd < mdd:
        mdd = dd

    wr = wins / trades * 100.0 if trades else 0.0
    avg_trade = ret_sum / trades if trades else 0.0
    avg_hold = hold_sum / trades if trades else 0.0

    return capital, mdd * 100.0, trades, wr, avg_trade, avg_hold, max_loss


def arrays_for_days(pair, days):
    out = []
    for d in days:
        a, b = pair[d]
        out.append({
            "soxl_open": a["open"].to_numpy(np.float64),
            "soxl_high": a["high"].to_numpy(np.float64),
            "soxl_low": a["low"].to_numpy(np.float64),
            "soxl_close": a["close"].to_numpy(np.float64),
            "soxs_open": b["open"].to_numpy(np.float64),
            "soxs_close": b["close"].to_numpy(np.float64),
        })
    return out


def evaluate(arrays, raw_list, confirm, cooldown, initial, fee, slippage):
    confirmed = [confirm_numba(r, confirm) for r in raw_list]
    one_way = (fee + slippage) / 100.0

    capital = initial
    total_trades = 0
    total_wins = 0
    total_ret = 0.0
    total_hold = 0.0
    max_loss = 0
    overall_mdd = 0.0

    for x, desired in zip(arrays, confirmed):
        r = backtest_day(
            x["soxl_open"], x["soxl_close"],
            x["soxs_open"], x["soxs_close"],
            desired, int(cooldown), capital, one_way
        )

        capital, dd, tr, wr, at, ah, ml = r
        total_trades += tr
        total_wins += int(round(wr * tr / 100.0))
        total_ret += at * tr
        total_hold += ah * tr
        max_loss = max(max_loss, int(ml))
        overall_mdd = min(overall_mdd, float(dd))

    return {
        "final_asset": float(capital),
        "return_pct": float((capital / initial - 1.0) * 100.0),
        "mdd_pct": float(overall_mdd),
        "trades": int(total_trades),
        "win_rate_pct": float(total_wins / total_trades * 100.0 if total_trades else 0.0),
        "avg_trade_pct": float(total_ret / total_trades if total_trades else 0.0),
        "avg_hold_min": float(total_hold / total_trades if total_trades else 0.0),
        "max_consecutive_loss": int(max_loss),
    }


# ============================================================
# OPTIMIZATION
# ============================================================

def optimize(train_arrays, initial, fee, slippage, name):
    total = (
        len(KAMA_VALUES)
        * len(ADX_PERIOD_VALUES)
        * len(ADX_THRESHOLD_VALUES)
        * len(MA20_MARGIN_VALUES)
        * len(MA20_SLOPE_VALUES)
        * len(MOM5_VALUES)
        * len(CONFIRM_VALUES)
        * len(COOLDOWN_VALUES)
    )

    print(f"🔎 {name} 최적화 조합={total:,}", flush=True)

    # Precompute raw signal per KAMA/ADX/threshold/filters.
    cache = {}
    counter = 0

    for kp in KAMA_VALUES:
        for ap in ADX_PERIOD_VALUES:
            for ath in ADX_THRESHOLD_VALUES:
                for margin in MA20_MARGIN_VALUES:
                    for slope in MA20_SLOPE_VALUES:
                        for mom in MOM5_VALUES:
                            counter += 1
                            if counter % 100 == 1 or counter == 1:
                                print(
                                    f"  📊 indicator/filter cache "
                                    f"{counter}/480 | "
                                    f"KAMA={kp} ADX={ap} TH={ath} "
                                    f"MA={margin} S={slope} M5={mom}",
                                    flush=True
                                )

                            cache[(kp, ap, ath, margin, slope, mom)] = [
                                raw_combo_numba(
                                    x["soxl_close"],
                                    x["soxl_high"],
                                    x["soxl_low"],
                                    kp, ap, ath, margin, slope, mom
                                )
                                for x in train_arrays
                            ]

    print("✅ indicator/filter cache 완료", flush=True)

    rows = []
    done = 0

    for kp in KAMA_VALUES:
        for ap in ADX_PERIOD_VALUES:
            for ath in ADX_THRESHOLD_VALUES:
                for margin in MA20_MARGIN_VALUES:
                    for slope in MA20_SLOPE_VALUES:
                        for mom in MOM5_VALUES:
                            raws = cache[(kp, ap, ath, margin, slope, mom)]

                            for cf in CONFIRM_VALUES:
                                confirmed = [
                                    confirm_numba(r, cf) for r in raws
                                ]

                                for cd in COOLDOWN_VALUES:
                                    one_way = (fee + slippage) / 100.0
                                    capital = initial
                                    trades = 0
                                    wins = 0
                                    ret_sum = 0.0
                                    hold_sum = 0.0
                                    max_loss = 0
                                    mdd = 0.0
                                    peak = capital

                                    for x, desired in zip(train_arrays, confirmed):
                                        r = backtest_day(
                                            x["soxl_open"], x["soxl_close"],
                                            x["soxs_open"], x["soxs_close"],
                                            desired, int(cd),
                                            capital, one_way
                                        )

                                        capital, dd, tr, wr, at, ah, ml = r
                                        trades += tr
                                        wins += int(round(wr * tr / 100.0))
                                        ret_sum += at * tr
                                        hold_sum += ah * tr
                                        max_loss = max(max_loss, int(ml))

                                        peak = max(peak, capital)
                                        mdd = min(
                                            mdd,
                                            float(dd),
                                            (capital / peak - 1.0) * 100.0
                                        )

                                    ret = (capital / initial - 1.0) * 100.0
                                    wr = wins / trades * 100.0 if trades else 0.0
                                    at = ret_sum / trades if trades else 0.0
                                    ah = hold_sum / trades if trades else 0.0

                                    score = (
                                        -9999.0
                                        if mdd < -45.0
                                        else ret + 0.50 * mdd
                                    )

                                    rows.append({
                                        "kama_period": kp,
                                        "adx_period": ap,
                                        "adx_threshold": ath,
                                        "ma20_margin_pct": margin,
                                        "ma20_slope_pct": slope,
                                        "mom5_pct": mom,
                                        "confirm": cf,
                                        "cooldown": cd,
                                        "final_asset": capital,
                                        "return_pct": ret,
                                        "mdd_pct": mdd,
                                        "trades": trades,
                                        "win_rate_pct": wr,
                                        "avg_trade_pct": at,
                                        "avg_hold_min": ah,
                                        "max_consecutive_loss": max_loss,
                                        "score": score,
                                    })

                                    done += 1
                                    if done % 500 == 0 or done == total:
                                        print(
                                            f"  ▶ {name} {done:,}/{total:,} "
                                            f"({done/total*100:.1f}%)",
                                            flush=True
                                        )

    return pd.DataFrame(rows).sort_values(
        ["score", "return_pct"], ascending=False
    ).reset_index(drop=True)


# ============================================================
# MAIN
# ============================================================

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--data",
        default="/mnt/data/USA_100D_REGULAR_SESSION_CLEAN_20260916.zip"
    )
    ap.add_argument("--initial", type=float, default=INITIAL)
    ap.add_argument("--fee", type=float, default=FEE)
    ap.add_argument("--slippage", type=float, default=SLIPPAGE)
    ap.add_argument("--output", default="usa_kama_ma20_mom_walkforward")
    args = ap.parse_args()

    print("=" * 78, flush=True)
    print("🚀 USA KAMA + ADX + MA20 + 5M MOMENTUM TRUE WALK-FORWARD", flush=True)
    print("=" * 78, flush=True)
    print(f"NUMBA={'ON' if NUMBA else 'OFF'}", flush=True)

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    days, pair = load_pair_days(Path(args.data))
    if len(days) < 77:
        raise SystemExit("❌ 공통 유효 거래일이 77일 미만입니다.")

    # Warm up
    warm = arrays_for_days(pair, days[:1])[0]
    _ = raw_combo_numba(
        warm["soxl_close"], warm["soxl_high"], warm["soxl_low"],
        10, 14, 30, 0.10, 0.05, 0.10
    )
    _ = confirm_numba(np.zeros(20, dtype=np.int8), 5)
    _ = backtest_day(
        warm["soxl_open"], warm["soxl_close"],
        warm["soxs_open"], warm["soxs_close"],
        np.zeros(390, dtype=np.int8), 0, args.initial,
        (args.fee + args.slippage) / 100.0
    )
    print("✅ 계산 엔진 준비 완료", flush=True)

    # Non-overlapping OOS:
    # 46 train -> 15 OOS
    # 61 train -> 15 OOS
    # 76 train -> final 16 OOS
    n = len(days)
    windows = [
        ("WF1", days[:46], days[46:61]),
        ("WF2", days[:61], days[61:76]),
        ("WF3", days[:76], days[76:n]),
    ]

    summary_rows = []
    param_rows = []

    for name, train_days, oos_days in windows:
        print()
        print("=" * 78, flush=True)
        print(f"🔬 {name}", flush=True)
        print(
            f"TRAIN {train_days[0].date()} ~ {train_days[-1].date()} "
            f"({len(train_days)}일)",
            flush=True
        )
        print(
            f"OOS   {oos_days[0].date()} ~ {oos_days[-1].date()} "
            f"({len(oos_days)}일)",
            flush=True
        )

        train_arrays = arrays_for_days(pair, train_days)
        oos_arrays = arrays_for_days(pair, oos_days)

        ranking = optimize(
            train_arrays,
            args.initial,
            args.fee,
            args.slippage,
            name
        )

        ranking.insert(0, "window", name)
        ranking.to_csv(
            out / f"{name}_train_ranking.csv",
            index=False,
            encoding="utf-8-sig"
        )

        best = ranking.iloc[0]
        params = {
            "kama_period": int(best.kama_period),
            "adx_period": int(best.adx_period),
            "adx_threshold": float(best.adx_threshold),
            "ma20_margin_pct": float(best.ma20_margin_pct),
            "ma20_slope_pct": float(best.ma20_slope_pct),
            "mom5_pct": float(best.mom5_pct),
            "confirm": int(best.confirm),
            "cooldown": float(best.cooldown),
        }

        train_raw = [
            raw_combo_numba(
                x["soxl_close"], x["soxl_high"], x["soxl_low"],
                params["kama_period"],
                params["adx_period"],
                params["adx_threshold"],
                params["ma20_margin_pct"],
                params["ma20_slope_pct"],
                params["mom5_pct"],
            )
            for x in train_arrays
        ]

        oos_raw = [
            raw_combo_numba(
                x["soxl_close"], x["soxl_high"], x["soxl_low"],
                params["kama_period"],
                params["adx_period"],
                params["adx_threshold"],
                params["ma20_margin_pct"],
                params["ma20_slope_pct"],
                params["mom5_pct"],
            )
            for x in oos_arrays
        ]

        train_result = evaluate(
            train_arrays, train_raw,
            params["confirm"], params["cooldown"],
            args.initial, args.fee, args.slippage
        )

        oos_result = evaluate(
            oos_arrays, oos_raw,
            params["confirm"], params["cooldown"],
            args.initial, args.fee, args.slippage
        )

        print("🏆 TRAIN 선택:", params, flush=True)
        print(
            f"   TRAIN return={train_result['return_pct']:+.2f}% "
            f"MDD={train_result['mdd_pct']:.2f}% "
            f"trades={train_result['trades']}",
            flush=True
        )
        print(
            f"🧪 OOS return={oos_result['return_pct']:+.2f}% "
            f"MDD={oos_result['mdd_pct']:.2f}% "
            f"trades={oos_result['trades']} "
            f"win={oos_result['win_rate_pct']:.2f}%",
            flush=True
        )

        summary_rows.append({
            "window": name,
            "train_start": str(train_days[0].date()),
            "train_end": str(train_days[-1].date()),
            "train_days": len(train_days),
            "oos_start": str(oos_days[0].date()),
            "oos_end": str(oos_days[-1].date()),
            "oos_days": len(oos_days),
            **params,
            "train_return_pct": train_result["return_pct"],
            "train_mdd_pct": train_result["mdd_pct"],
            "train_trades": train_result["trades"],
            "oos_return_pct": oos_result["return_pct"],
            "oos_mdd_pct": oos_result["mdd_pct"],
            "oos_trades": oos_result["trades"],
            "oos_win_rate_pct": oos_result["win_rate_pct"],
            "oos_avg_trade_pct": oos_result["avg_trade_pct"],
            "oos_avg_hold_min": oos_result["avg_hold_min"],
            "oos_max_consecutive_loss": oos_result["max_consecutive_loss"],
        })

    summary = pd.DataFrame(summary_rows)
    summary.to_csv(
        out / "walkforward_summary.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # Parameter frequency
    pcols = [
        "kama_period", "adx_period", "adx_threshold",
        "ma20_margin_pct", "ma20_slope_pct", "mom5_pct",
        "confirm", "cooldown"
    ]
    freq = (
        summary.groupby(pcols, dropna=False)
        .size()
        .reset_index(name="wf_count")
        .sort_values(["wf_count"] + pcols, ascending=[False] + [True]*len(pcols))
    )
    freq.to_csv(
        out / "chosen_parameter_frequency.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # Conservative/common parameter region report
    common = {}
    for col in pcols:
        vals = summary[col].tolist()
        common[col] = {
            "values": vals,
            "unique": sorted(set(vals))
        }

    oos_asset = args.initial
    for r in summary["oos_return_pct"]:
        oos_asset *= 1.0 + float(r) / 100.0

    aggregate = {
        "oos_compound_final_asset": float(oos_asset),
        "oos_compound_return_pct": float((oos_asset / args.initial - 1.0) * 100.0),
        "positive_oos_windows": int((summary["oos_return_pct"] > 0).sum()),
        "negative_oos_windows": int((summary["oos_return_pct"] < 0).sum()),
        "mean_oos_return_pct": float(summary["oos_return_pct"].mean()),
        "median_oos_return_pct": float(summary["oos_return_pct"].median()),
        "total_oos_trades": int(summary["oos_trades"].sum()),
        "parameter_values_by_window": common,
    }

    with open(out / "walkforward_aggregate.json", "w", encoding="utf-8") as f:
        json.dump(aggregate, f, ensure_ascii=False, indent=2, default=str)

    print()
    print("=" * 78, flush=True)
    print("📌 TRUE WALK-FORWARD RESULT", flush=True)
    print("=" * 78, flush=True)
    print(summary.to_string(index=False), flush=True)
    print()
    print(
        f"합성 OOS 수익률 : "
        f"{aggregate['oos_compound_return_pct']:+.2f}%",
        flush=True
    )
    print(
        f"OOS 양수 구간   : "
        f"{aggregate['positive_oos_windows']}/3",
        flush=True
    )
    print(
        f"OOS 총 거래수   : "
        f"{aggregate['total_oos_trades']}",
        flush=True
    )
    print()
    print("파라미터별 WF 선택값:", flush=True)
    print(freq.to_string(index=False), flush=True)
    print()
    print(f"✅ 결과 저장: {out.resolve()}", flush=True)


if __name__ == "__main__":
    main()
