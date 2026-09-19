#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA KAMA + ADX WALK-FORWARD TEST (3 WINDOWS)

핵심
----
- 100일 SOXL/SOXS 정규장 데이터에서 공통 92일을 사용
- 시간순으로 3개 TRAIN->OOS 구간을 순차 평가
- 각 WINDOW의 TRAIN에서만 최적 파라미터 선택
- 해당 WINDOW의 OOS에서는 파라미터를 고정
- OOS 결과를 합산하여 파라미터 안정성 확인
- 미래 OOS 데이터로 파라미터를 다시 고르지 않음

WINDOW
-------
1) TRAIN = 앞 50%, OOS = 다음 약 1/3
2) TRAIN = 앞 2/3, OOS = 마지막 약 1/6
3) 최근 국면을 포함하는 TRAIN/OOS
실제 날짜는 공통 유효 92일을 자동 분할한다.

주의
----
현재 보유 데이터 중 SOXS 8일이 387~389봉이라 제외되어 공통 92일만 사용된다.
"""

from __future__ import annotations
import argparse
import json
import math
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
        raise ValueError(f"{name}: 컬럼 부족: {list(df.columns)}")

    out = pd.DataFrame({
        "datetime": pd.to_datetime(df[tc], errors="coerce"),
        "open": pd.to_numeric(df[oc], errors="coerce"),
        "high": pd.to_numeric(df[hc], errors="coerce"),
        "low": pd.to_numeric(df[lc], errors="coerce"),
        "close": pd.to_numeric(df[cc], errors="coerce"),
    }).dropna().sort_values("datetime").drop_duplicates("datetime")

    return out.set_index("datetime")


def load_pair_days(zpath: Path):
    raw = {"SOXL": {}, "SOXS": {}}
    bad = []
    pat = re.compile(r"USA_(SOXL|SOXS)_(\d{8})\.csv$", re.I)

    with zipfile.ZipFile(zpath, "r") as z:
        members = [n for n in z.namelist() if pat.search(Path(n).name)]
        print(f"📦 CSV 후보={len(members)}", flush=True)

        for i, member in enumerate(members, 1):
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
            b.reset_index(drop=True),
        )

    print(f"✅ SOXL={len(raw['SOXL'])}일", flush=True)
    print(f"✅ SOXS={len(raw['SOXS'])}일", flush=True)
    print(f"✅ 공통 유효={len(pair)}일", flush=True)

    if bad:
        print(f"⚠️ 제외={len(bad)}개 파일/일", flush=True)
        for x in bad[:12]:
            print("   ", x, flush=True)

    return sorted(pair), pair


# ============================================================
# INDICATORS
# ============================================================

@njit(cache=False)
def kama_numba(close, period, fast=2, slow=30):
    n = len(close)
    out = np.empty(n, dtype=np.float64)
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

        er = 0.0 if vol == 0.0 else change / vol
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

        tr1 = high[i] - low[i]
        tr2 = abs(high[i] - close[i - 1])
        tr3 = abs(low[i] - close[i - 1])
        tr[i] = max(tr1, tr2, tr3)

        up = high[i] - high[i - 1]
        down = low[i - 1] - low[i]

        if up > down and up > 0:
            pdm[i] = up
        if down > up and down > 0:
            mdm[i] = down

    alpha = 1.0 / period
    atr = np.empty(n); plus = np.empty(n); minus = np.empty(n)
    atr[:] = np.nan; plus[:] = np.nan; minus[:] = np.nan

    if n > period:
        # Match server's EMA-like Wilder smoothing closely enough for test consistency.
        atr[period - 1] = np.mean(tr[:period])
        plus[period - 1] = np.mean(pdm[:period])
        minus[period - 1] = np.mean(mdm[:period])

        for i in range(period, n):
            atr[i] = atr[i - 1] + alpha * (tr[i] - atr[i - 1])
            plus[i] = plus[i - 1] + alpha * (pdm[i] - plus[i - 1])
            minus[i] = minus[i - 1] + alpha * (mdm[i] - minus[i - 1])

    pdi = np.empty(n); mdi = np.empty(n); dx = np.empty(n); adx = np.empty(n)
    pdi[:] = np.nan; mdi[:] = np.nan; dx[:] = np.nan; adx[:] = np.nan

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
def raw_signal_numba(close, high, low, kp, ap, ath):
    k = kama_numba(close, kp, 2, 30)
    adx, pdi, mdi = adx_numba(high, low, close, ap)

    out = np.zeros(len(close), dtype=np.int8)

    for i in range(len(close)):
        if np.isnan(k[i]) or np.isnan(adx[i]) or np.isnan(pdi[i]) or np.isnan(mdi[i]):
            continue

        if close[i] > k[i] and pdi[i] > mdi[i] and adx[i] >= ath:
            out[i] = 1
        elif close[i] < k[i] and mdi[i] > pdi[i] and adx[i] >= ath:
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

    trades = 0
    wins = 0
    ret_sum = 0.0
    hold_sum = 0.0
    loss_run = 0
    max_loss = 0

    entry_idx = -1
    entry_price = 0.0

    peak = capital
    max_dd = 0.0

    for i in range(len(desired)):
        d = desired[i]

        if d != 0 and d != pos and pos != 0:
            if i - last_switch < cooldown:
                d = pos

        if d != pos:
            if pos != 0 and entry_idx >= 0:
                xp = soxl_open[i] if pos == 1 else soxs_open[i]
                gross = ((xp - entry_price) / entry_price) * pos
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
        if dd < max_dd:
            max_dd = dd

    if pos != 0 and entry_idx >= 0:
        xp = soxl_close[-1] if pos == 1 else soxs_close[-1]
        gross = ((xp - entry_price) / entry_price) * pos
        net = gross - 2.0 * one_way_cost
        capital *= 1.0 + net

        trades += 1
        ret_sum += net * 100.0
        hold_sum += (len(desired) - 1 - entry_idx)

        if net > 0:
            wins += 1
        else:
            loss_run += 1
            if loss_run > max_loss:
                max_loss = loss_run

    if capital > peak:
        peak = capital
    dd = capital / peak - 1.0
    if dd < max_dd:
        max_dd = dd

    win_rate = wins / trades * 100.0 if trades else 0.0
    avg_trade = ret_sum / trades if trades else 0.0
    avg_hold = hold_sum / trades if trades else 0.0

    return capital, max_dd * 100.0, trades, win_rate, avg_trade, avg_hold, max_loss


def arrays_for_days(pair_days, days):
    out = []
    for d in days:
        a, b = pair_days[d]
        out.append({
            "soxl_open": a["open"].to_numpy(dtype=np.float64),
            "soxl_high": a["high"].to_numpy(dtype=np.float64),
            "soxl_low": a["low"].to_numpy(dtype=np.float64),
            "soxl_close": a["close"].to_numpy(dtype=np.float64),
            "soxs_open": b["open"].to_numpy(dtype=np.float64),
            "soxs_close": b["close"].to_numpy(dtype=np.float64),
        })
    return out


def evaluate(arrays, raw_list, confirm, cooldown, initial, fee, slippage):
    one_way = (fee + slippage) / 100.0
    capital = initial
    total_trades = 0
    total_wins = 0
    total_ret = 0.0
    total_hold = 0.0
    max_loss = 0

    # For MDD across the entire segment, carry capital across days.
    peak = capital
    overall_mdd = 0.0

    confirmed = [confirm_numba(r, confirm) for r in raw_list]

    for x, desired in zip(arrays, confirmed):
        c0 = capital
        c1, dd, trades, wr, avg_trade, avg_hold, ml = backtest_day(
            x["soxl_open"], x["soxl_close"],
            x["soxs_open"], x["soxs_close"],
            desired, int(round(cooldown)),
            capital, one_way
        )

        if c0 > 0:
            # Approximate segment-level drawdown contribution from daily endpoint.
            day_dd_equiv = (c1 / peak - 1.0) * 100.0
            peak = max(peak, c1)
            overall_mdd = min(overall_mdd, day_dd_equiv, dd)

        capital = c1
        total_trades += trades
        total_wins += int(round(wr * trades / 100.0))
        total_ret += avg_trade * trades
        total_hold += avg_hold * trades
        max_loss = max(max_loss, int(ml))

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
# OPTIMIZER
# ============================================================

GRID = {
    "kama_period": [10, 12, 15, 18, 20, 22, 25],
    "adx_period": [10, 12, 14, 16, 18],
    "adx_threshold": [20, 22, 25, 28, 30, 32, 35, 38, 40],
    "confirm": [5, 6, 7, 8],
    "cooldown": [0, 3, 5, 10],
}


def optimize(arrays, days, initial, fee, slippage):
    total = (
        len(GRID["kama_period"])
        * len(GRID["adx_period"])
        * len(GRID["adx_threshold"])
        * len(GRID["confirm"])
        * len(GRID["cooldown"])
    )

    raws_cache = {}
    print(f"🔎 최적화 조합={total:,}", flush=True)

    nraw = 0
    for kp in GRID["kama_period"]:
        for ap in GRID["adx_period"]:
            for ath in GRID["adx_threshold"]:
                print(
                    f"📊 지표 {nraw+1}/315  "
                    f"KAMA={kp} ADX={ap} TH={ath}",
                    flush=True
                )
                raws_cache[(kp, ap, ath)] = [
                    raw_signal_numba(
                        x["soxl_close"],
                        x["soxl_high"],
                        x["soxl_low"],
                        kp, ap, ath
                    )
                    for x in arrays
                ]
                nraw += 1

    rows = []
    done = 0

    for kp in GRID["kama_period"]:
        for ap in GRID["adx_period"]:
            for ath in GRID["adx_threshold"]:
                raws = raws_cache[(kp, ap, ath)]

                for cf in GRID["confirm"]:
                    # confirmation once per cf
                    conf = [confirm_numba(r, cf) for r in raws]

                    for cd in GRID["cooldown"]:
                        # Small local evaluator without recomputing indicators.
                        one_way = (fee + slippage) / 100.0
                        capital = initial
                        total_trades = 0
                        wins = 0
                        ret_sum = 0.0
                        hold_sum = 0.0
                        max_loss = 0
                        peak = capital
                        seg_mdd = 0.0

                        for x, desired in zip(arrays, conf):
                            r = backtest_day(
                                x["soxl_open"], x["soxl_close"],
                                x["soxs_open"], x["soxs_close"],
                                desired, int(cd), capital, one_way
                            )
                            capital, dd, tr, wr, at, ah, ml = r

                            total_trades += tr
                            wins += int(round(wr * tr / 100.0))
                            ret_sum += at * tr
                            hold_sum += ah * tr
                            max_loss = max(max_loss, int(ml))

                            peak = max(peak, capital)
                            seg_mdd = min(seg_mdd, dd, (capital / peak - 1.0) * 100.0)

                        ret = (capital / initial - 1.0) * 100.0
                        wr = wins / total_trades * 100.0 if total_trades else 0.0
                        at = ret_sum / total_trades if total_trades else 0.0
                        ah = hold_sum / total_trades if total_trades else 0.0

                        # Same spirit as earlier test: reward return, penalize MDD.
                        score = -9999.0 if seg_mdd < -45.0 else ret + 0.60 * seg_mdd

                        rows.append({
                            "kama_period": kp,
                            "adx_period": ap,
                            "adx_threshold": ath,
                            "confirm": cf,
                            "cooldown": cd,
                            "final_asset": capital,
                            "return_pct": ret,
                            "mdd_pct": seg_mdd,
                            "trades": total_trades,
                            "win_rate_pct": wr,
                            "avg_trade_pct": at,
                            "avg_hold_min": ah,
                            "max_consecutive_loss": max_loss,
                            "score": score,
                        })

                        done += 1
                        if done % 100 == 0 or done == total:
                            print(
                                f"   진행 {done:,}/{total:,} ({done/total*100:.1f}%)",
                                flush=True
                            )

    return pd.DataFrame(rows).sort_values(
        ["score", "return_pct"], ascending=False
    ).reset_index(drop=True)


# ============================================================
# WALK-FORWARD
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
    ap.add_argument("--output", default="usa_walkforward_results")
    args = ap.parse_args()

    print("=" * 76, flush=True)
    print("🚀 USA KAMA + ADX WALK-FORWARD 3-WINDOW TEST", flush=True)
    print("=" * 76, flush=True)
    print(f"NUMBA={'ON' if NUMBA else 'OFF'}", flush=True)
    print(f"데이터={args.data}", flush=True)

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    days, pair = load_pair_days(Path(args.data))
    if len(days) < 60:
        raise SystemExit("❌ 공통 유효 거래일이 60일 미만입니다.")

    # Warmup
    x0 = arrays_for_days(pair, days[:1])[0]
    _ = raw_signal_numba(x0["soxl_close"], x0["soxl_high"], x0["soxl_low"], 10, 14, 20)
    _ = confirm_numba(np.zeros(20, dtype=np.int8), 5)
    _ = backtest_day(
        x0["soxl_open"], x0["soxl_close"],
        x0["soxs_open"], x0["soxs_close"],
        np.zeros(390, dtype=np.int8), 0, args.initial,
        (args.fee + args.slippage) / 100.0
    )
    print("✅ 계산 엔진 준비 완료", flush=True)

    n = len(days)

    # Three sequential windows.
    # W1: 46 train / 23 oos
    # W2: 61 train / 15 oos
    # W3: 76 train / 16 oos
    # This uses progressively more history while always testing unseen future days.
    w = [
        ("WF1", days[:46], days[46:69]),
        ("WF2", days[:61], days[61:76]),
        ("WF3", days[:76], days[76:]),
    ]

    all_oos_rows = []
    all_param_rows = []

    for name, train_days, oos_days in w:
        print()
        print("=" * 76, flush=True)
        print(f"🔬 {name}", flush=True)
        print(
            f"TRAIN {train_days[0].date()} ~ {train_days[-1].date()} ({len(train_days)}일)",
            flush=True
        )
        print(
            f"OOS   {oos_days[0].date()} ~ {oos_days[-1].date()} ({len(oos_days)}일)",
            flush=True
        )

        train_arrays = arrays_for_days(pair, train_days)
        oos_arrays = arrays_for_days(pair, oos_days)

        # train optimization only
        rank = optimize(
            train_arrays,
            train_days,
            args.initial,
            args.fee,
            args.slippage,
        )

        rank.insert(0, "window", name)
        rank.to_csv(
            out / f"{name}_train_ranking.csv",
            index=False,
            encoding="utf-8-sig",
        )

        best = rank.iloc[0]
        params = {
            "kama_period": int(best["kama_period"]),
            "adx_period": int(best["adx_period"]),
            "adx_threshold": float(best["adx_threshold"]),
            "confirm": int(best["confirm"]),
            "cooldown": float(best["cooldown"]),
        }

        train_raw = [
            raw_signal_numba(
                x["soxl_close"], x["soxl_high"], x["soxl_low"],
                params["kama_period"],
                params["adx_period"],
                params["adx_threshold"],
            )
            for x in train_arrays
        ]
        oos_raw = [
            raw_signal_numba(
                x["soxl_close"], x["soxl_high"], x["soxl_low"],
                params["kama_period"],
                params["adx_period"],
                params["adx_threshold"],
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

        print(f"🏆 {name} TRAIN params={params}", flush=True)
        print(
            f"   TRAIN return={train_result['return_pct']:+.2f}% "
            f"MDD={train_result['mdd_pct']:.2f}% "
            f"trades={train_result['trades']}",
            flush=True
        )
        print(
            f"🧪 {name} OOS return={oos_result['return_pct']:+.2f}% "
            f"MDD={oos_result['mdd_pct']:.2f}% "
            f"trades={oos_result['trades']} "
            f"win={oos_result['win_rate_pct']:.2f}%",
            flush=True
        )

        row = {
            "window": name,
            "train_start": train_days[0].date(),
            "train_end": train_days[-1].date(),
            "train_days": len(train_days),
            "oos_start": oos_days[0].date(),
            "oos_end": oos_days[-1].date(),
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
        }

        all_oos_rows.append(row)

    result = pd.DataFrame(all_oos_rows)
    result.to_csv(
        out / "walkforward_summary.csv",
        index=False,
        encoding="utf-8-sig",
    )

    # OOS-only aggregate. Since each OOS uses its own fixed parameters,
    # this is the honest walk-forward sequence.
    total_oos_asset = args.initial
    # Recreate sequential compound from OOS returns.
    for r in all_oos_rows:
        total_oos_asset *= 1.0 + r["oos_return_pct"] / 100.0

    aggregate = {
        "windows": len(all_oos_rows),
        "total_oos_asset_compound": total_oos_asset,
        "total_oos_return_pct": (total_oos_asset / args.initial - 1.0) * 100.0,
        "mean_oos_return_pct": float(result["oos_return_pct"].mean()),
        "median_oos_return_pct": float(result["oos_return_pct"].median()),
        "positive_oos_windows": int((result["oos_return_pct"] > 0).sum()),
        "negative_oos_windows": int((result["oos_return_pct"] < 0).sum()),
        "mean_oos_mdd_pct": float(result["oos_mdd_pct"].mean()),
        "total_oos_trades": int(result["oos_trades"].sum()),
    }

    with open(out / "walkforward_aggregate.json", "w", encoding="utf-8") as f:
        json.dump(aggregate, f, ensure_ascii=False, indent=2, default=str)

    print()
    print("=" * 76, flush=True)
    print("📌 WALK-FORWARD SUMMARY", flush=True)
    print("=" * 76, flush=True)
    print(result.to_string(index=False), flush=True)
    print()
    print(f"합성 OOS 수익률 : {aggregate['total_oos_return_pct']:+.2f}%", flush=True)
    print(f"OOS 양수 구간   : {aggregate['positive_oos_windows']}/{aggregate['windows']}", flush=True)
    print(f"OOS 총 거래수   : {aggregate['total_oos_trades']}", flush=True)
    print()
    print(f"✅ 결과 저장: {out.resolve()}", flush=True)


if __name__ == "__main__":
    main()
