#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA PAIR ENGINE V1 - TRUE WALK-FORWARD BACKTEST
SOXL vs SOXS 상대강도 + 5분 상위방향 + 1분 진입확인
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

# 작은 파라미터 그리드: 과최적화 억제
MOM5_VALUES = [0.00, 0.10, 0.20, 0.30, 0.40]
REL1_VALUES = [0.00, 0.05, 0.10, 0.20]
ADX_VALUES = [0.0, 20.0, 25.0, 30.0]  # 0 = ADX 필터 OFF
CONFIRM_VALUES = [3, 5, 7]
COOLDOWN_VALUES = [0, 3, 5, 10]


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
        raise ValueError(f"{name}: 필수 컬럼 부족: {list(df.columns)}")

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
                    day = pd.Timestamp(d)
                    g = g.sort_index()

                    if len(g) != 390:
                        bad.append(f"{member} {day.date()} rows={len(g)}")
                        continue

                    dif = g.index.to_series().diff().dropna().dt.total_seconds().div(60)
                    if len(dif) and not np.allclose(dif.values, 1.0):
                        bad.append(f"{member} {day.date()} 1분 연속성 오류")
                        continue

                    raw[ticker][day] = g
            except Exception as e:
                bad.append(f"{member}: {e}")

    common = sorted(set(raw["SOXL"]) & set(raw["SOXS"]))
    pair = {}

    for day in common:
        a = raw["SOXL"][day]
        b = raw["SOXS"][day]
        idx = a.index.intersection(b.index)
        if len(idx) != 390:
            continue
        pair[day] = (a.reset_index(drop=True), b.reset_index(drop=True))

    print(f"✅ SOXL={len(raw['SOXL'])}일", flush=True)
    print(f"✅ SOXS={len(raw['SOXS'])}일", flush=True)
    print(f"✅ 공통 유효={len(pair)}일", flush=True)
    if bad:
        print(f"⚠️ 제외={len(bad)}건", flush=True)
    return sorted(pair), pair


# ============================================================
# 5분 ADX / 상대강도 특징
# ============================================================

@njit(cache=False)
def adx_5m_numba(high, low, close, period=14):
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
            abs(high[i] - close[i-1]),
            abs(low[i] - close[i-1]),
        )
        up = high[i] - high[i-1]
        down = low[i-1] - low[i]
        if up > down and up > 0:
            pdm[i] = up
        if down > up and down > 0:
            mdm[i] = down

    alpha = 1.0 / period
    atr = np.full(n, np.nan)
    plus = np.full(n, np.nan)
    minus = np.full(n, np.nan)

    if n > period:
        atr[period-1] = np.mean(tr[:period])
        plus[period-1] = np.mean(pdm[:period])
        minus[period-1] = np.mean(mdm[:period])
        for i in range(period, n):
            atr[i] = atr[i-1] + alpha * (tr[i] - atr[i-1])
            plus[i] = plus[i-1] + alpha * (pdm[i] - plus[i-1])
            minus[i] = minus[i-1] + alpha * (mdm[i] - minus[i-1])

    pdi = np.full(n, np.nan)
    mdi = np.full(n, np.nan)
    dx = np.full(n, np.nan)
    adx = np.full(n, np.nan)

    for i in range(period-1, n):
        if np.isnan(atr[i]) or atr[i] == 0:
            continue
        pdi[i] = 100.0 * plus[i] / atr[i]
        mdi[i] = 100.0 * minus[i] / atr[i]
        den = pdi[i] + mdi[i]
        if den != 0:
            dx[i] = 100.0 * abs(pdi[i] - mdi[i]) / den

    first = min(n, 2*period - 1)
    if first > period - 1:
        s = 0.0
        cnt = 0
        for i in range(period-1, first):
            if not np.isnan(dx[i]):
                s += dx[i]
                cnt += 1
        if cnt:
            adx[first-1] = s / cnt
            for i in range(first, n):
                if not np.isnan(dx[i]):
                    adx[i] = adx[i-1] + alpha * (dx[i] - adx[i-1])
    return adx


@njit(cache=False)
def pair_features(soxl_close, soxs_close, soxl_high, soxl_low):
    n = len(soxl_close)
    rel1 = np.zeros(n)
    rel5 = np.zeros(n)
    f5_rel = np.zeros(n)
    f5_adx = np.full(n, np.nan)

    for i in range(1, n):
        rel1[i] = (
            (soxl_close[i] / soxl_close[i-1] - 1.0)
            - (soxs_close[i] / soxs_close[i-1] - 1.0)
        ) * 100.0

    for i in range(5, n):
        rel5[i] = (
            (soxl_close[i] / soxl_close[i-5] - 1.0)
            - (soxs_close[i] / soxs_close[i-5] - 1.0)
        ) * 100.0

    m = n // 5
    if m < 28:
        return rel1, rel5, f5_rel, f5_adx

    h5 = np.empty(m)
    l5 = np.empty(m)
    c5 = np.empty(m)

    for b in range(m):
        s = b * 5
        e = min((b+1)*5, n)
        hh = soxl_high[s]
        ll = soxl_low[s]
        for j in range(s+1, e):
            if soxl_high[j] > hh:
                hh = soxl_high[j]
            if soxl_low[j] < ll:
                ll = soxl_low[j]
        h5[b] = hh
        l5[b] = ll
        c5[b] = soxl_close[e-1]

    adx5 = adx_5m_numba(h5, l5, c5, 14)

    for i in range(n):
        b = min(i // 5, m-1)
        f5_adx[i] = adx5[b]
        if b >= 1:
            prev5_soxl = c5[b-1]
            prev5_soxs = soxs_close[min(b*5-1, n-1)]
            cur5_soxl = c5[b]
            cur5_soxs = soxs_close[min((b+1)*5-1, n-1)]
            if prev5_soxl != 0 and prev5_soxs != 0:
                f5_rel[i] = (
                    (cur5_soxl / prev5_soxl - 1.0)
                    - (cur5_soxs / prev5_soxs - 1.0)
                ) * 100.0

    return rel1, rel5, f5_rel, f5_adx


@njit(cache=False)
def raw_signal(rel1, f5_rel, f5_adx, mom5, rel1_th, adx_th):
    out = np.zeros(len(rel1), dtype=np.int8)

    for i in range(len(rel1)):
        if i < 5:
            continue

        if adx_th > 0:
            if np.isnan(f5_adx[i]) or f5_adx[i] < adx_th:
                continue

        if f5_rel[i] >= mom5 and rel1[i] >= rel1_th:
            out[i] = 1
        elif f5_rel[i] <= -mom5 and rel1[i] <= -rel1_th:
            out[i] = -1

    return out


@njit(cache=False)
def confirm_signal(raw, confirm):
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
# Backtest
# ============================================================

@njit(cache=False)
def backtest_day(soxl_open, soxl_close, soxs_open, soxs_close,
                 desired, cooldown, initial, one_way_cost):
    capital = initial
    pos = 0
    last_switch = -10**9
    entry_idx = -1
    entry_price = 0.0

    trades = 0
    wins = 0
    ret_sum = 0.0
    hold_sum = 0.0
    loss_run = 0
    max_loss = 0

    peak = capital
    mdd = 0.0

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
                hold_sum += i - entry_idx

                if net > 0:
                    wins += 1
                    loss_run = 0
                else:
                    loss_run += 1
                    max_loss = max(max_loss, loss_run)

            if d != 0 and i + 1 < len(desired):
                entry_idx = i + 1
                entry_price = soxl_open[i+1] if d == 1 else soxs_open[i+1]
            else:
                entry_idx = -1
                entry_price = 0.0
                d = 0

            pos = d
            last_switch = i

        if capital > peak:
            peak = capital
        mdd = min(mdd, capital / peak * 100.0 - 100.0)

    if pos != 0 and entry_idx >= 0:
        xp = soxl_close[-1] if pos == 1 else soxs_close[-1]
        gross = ((xp - entry_price) / entry_price) * pos
        net = gross - 2.0 * one_way_cost
        capital *= 1.0 + net

        trades += 1
        ret_sum += net * 100.0
        hold_sum += len(desired)-1-entry_idx

        if net > 0:
            wins += 1
        else:
            loss_run += 1
            max_loss = max(max_loss, loss_run)

    mdd = min(mdd, (capital / peak - 1.0) * 100.0)

    wr = wins / trades * 100.0 if trades else 0.0
    avg_trade = ret_sum / trades if trades else 0.0
    avg_hold = hold_sum / trades if trades else 0.0

    return capital, mdd, trades, wr, avg_trade, avg_hold, max_loss


def prep(pair, days):
    arr = []
    for d in days:
        a, b = pair[d]
        feat = pair_features(
            a["close"].to_numpy(np.float64),
            b["close"].to_numpy(np.float64),
            a["high"].to_numpy(np.float64),
            a["low"].to_numpy(np.float64),
        )
        arr.append({
            "soxl_open": a["open"].to_numpy(np.float64),
            "soxl_close": a["close"].to_numpy(np.float64),
            "soxs_open": b["open"].to_numpy(np.float64),
            "soxs_close": b["close"].to_numpy(np.float64),
            "rel1": feat[0],
            "f5_rel": feat[2],
            "f5_adx": feat[3],
        })
    return arr


def evaluate(arrays, raws, confirm, cooldown, initial, fee, slippage):
    one_way = (fee + slippage) / 100.0
    capital = initial
    trades = wins = 0
    ret_sum = hold_sum = 0.0
    max_loss = 0
    max_mdd = 0.0

    for x, raw in zip(arrays, raws):
        desired = confirm_signal(raw, confirm)
        r = backtest_day(
            x["soxl_open"], x["soxl_close"],
            x["soxs_open"], x["soxs_close"],
            desired, int(cooldown), capital, one_way
        )
        capital, dd, tr, wr, at, ah, ml = r
        trades += tr
        wins += int(round(wr * tr / 100.0))
        ret_sum += at * tr
        hold_sum += ah * tr
        max_loss = max(max_loss, int(ml))
        max_mdd = min(max_mdd, float(dd))

    return {
        "final_asset": float(capital),
        "return_pct": float((capital / initial - 1.0) * 100.0),
        "mdd_pct": float(max_mdd),
        "trades": int(trades),
        "win_rate_pct": float(wins / trades * 100.0 if trades else 0.0),
        "avg_trade_pct": float(ret_sum / trades if trades else 0.0),
        "avg_hold_min": float(hold_sum / trades if trades else 0.0),
        "max_consecutive_loss": int(max_loss),
    }


def optimize(arrays, initial, fee, slippage, label):
    total = (
        len(MOM5_VALUES) *
        len(REL1_VALUES) *
        len(ADX_VALUES) *
        len(CONFIRM_VALUES) *
        len(COOLDOWN_VALUES)
    )
    print(f"🔎 {label} 최적화 조합={total:,}", flush=True)

    cache = {}
    done_feat = 0

    # Feature/signals: only 80 combinations.
    for mom in MOM5_VALUES:
        for rel1 in REL1_VALUES:
            for adx in ADX_VALUES:
                done_feat += 1
                print(
                    f"  📊 signal feature {done_feat}/80 "
                    f"M5={mom} REL1={rel1} ADX={adx}",
                    flush=True
                )
                cache[(mom, rel1, adx)] = [
                    raw_signal(
                        x["rel1"],
                        x["f5_rel"],
                        x["f5_adx"],
                        mom, rel1, adx
                    )
                    for x in arrays
                ]

    rows = []
    done = 0
    one_way = (fee + slippage) / 100.0

    for mom in MOM5_VALUES:
        for rel1 in REL1_VALUES:
            for adx in ADX_VALUES:
                raws = cache[(mom, rel1, adx)]

                for cf in CONFIRM_VALUES:
                    confirmed = [
                        confirm_signal(r, cf)
                        for r in raws
                    ]

                    for cd in COOLDOWN_VALUES:
                        capital = initial
                        trades = wins = 0
                        ret_sum = hold_sum = 0.0
                        max_loss = 0
                        mdd = 0.0
                        peak = capital

                        for x, desired in zip(arrays, confirmed):
                            r = backtest_day(
                                x["soxl_open"], x["soxl_close"],
                                x["soxs_open"], x["soxs_close"],
                                desired, int(cd), capital, one_way
                            )
                            capital, dd, tr, wr, at, ah, ml = r
                            trades += tr
                            wins += int(round(wr * tr / 100.0))
                            ret_sum += at * tr
                            hold_sum += ah * tr
                            max_loss = max(max_loss, int(ml))
                            peak = max(peak, capital)
                            mdd = min(mdd, float(dd), (capital / peak - 1.0) * 100.0)

                        ret = (capital / initial - 1.0) * 100.0
                        wr = wins / trades * 100.0 if trades else 0.0
                        at = ret_sum / trades if trades else 0.0
                        ah = hold_sum / trades if trades else 0.0

                        # 극소 거래수 우연을 배제
                        score = -9999.0
                        if trades >= 8 and mdd >= -35.0:
                            score = ret + 0.50 * mdd + min(trades, 40) * 0.02

                        rows.append({
                            "mom5_pct": mom,
                            "rel1_threshold_pct": rel1,
                            "adx5_threshold": adx,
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
                        if done % 200 == 0 or done == total:
                            print(
                                f"  ▶ {label} {done:,}/{total:,} "
                                f"({done/total*100:.1f}%)",
                                flush=True
                            )

    return pd.DataFrame(rows).sort_values(
        ["score", "return_pct"],
        ascending=False
    ).reset_index(drop=True)


# ============================================================
# MAIN
# ============================================================

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="/mnt/data/USA_100D_REGULAR_SESSION_CLEAN_20260916.zip")
    ap.add_argument("--initial", type=float, default=INITIAL)
    ap.add_argument("--fee", type=float, default=FEE)
    ap.add_argument("--slippage", type=float, default=SLIPPAGE)
    ap.add_argument("--output", default="usa_pair_engine_v1_walkforward")
    args = ap.parse_args()

    print("=" * 78, flush=True)
    print("🚀 USA PAIR ENGINE V1 - TRUE WALK-FORWARD", flush=True)
    print("=" * 78, flush=True)
    print(f"NUMBA={'ON' if NUMBA else 'OFF'}", flush=True)

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    days, pair = load_pair_days(Path(args.data))

    if len(days) < 77:
        raise SystemExit("❌ 공통 유효 거래일이 77일 미만입니다.")

    print("⚙️ 1분/5분 상대강도 특징 계산...", flush=True)
    prepared = prep(pair, days)
    print(f"✅ {len(prepared)}일 특징 계산 완료", flush=True)

    # compile warmup
    x = prepared[0]
    _ = raw_signal(x["rel1"], x["f5_rel"], x["f5_adx"], 0.1, 0.05, 25.0)
    _ = confirm_signal(np.zeros(20, dtype=np.int8), 5)
    _ = backtest_day(
        x["soxl_open"], x["soxl_close"],
        x["soxs_open"], x["soxs_close"],
        np.zeros(390, dtype=np.int8),
        0, args.initial,
        (args.fee + args.slippage) / 100.0
    )
    print("✅ 계산 엔진 준비 완료", flush=True)

    n = len(days)
    windows = [
        ("WF1", days[:46], days[46:61]),
        ("WF2", days[:61], days[61:76]),
        ("WF3", days[:76], days[76:n]),
    ]

    summary = []

    idx_map = {d: i for i, d in enumerate(days)}

    for name, train_days, oos_days in windows:
        print()
        print("=" * 78, flush=True)
        print(f"🔬 {name}", flush=True)
        print(
            f"TRAIN {train_days[0].date()} ~ {train_days[-1].date()} ({len(train_days)}일)",
            flush=True
        )
        print(
            f"OOS   {oos_days[0].date()} ~ {oos_days[-1].date()} ({len(oos_days)}일)",
            flush=True
        )

        train_arrays = [prepared[idx_map[d]] for d in train_days]
        oos_arrays = [prepared[idx_map[d]] for d in oos_days]

        rank = optimize(
            train_arrays,
            args.initial,
            args.fee,
            args.slippage,
            name
        )
        rank.insert(0, "window", name)
        rank.to_csv(
            out / f"{name}_train_ranking.csv",
            index=False,
            encoding="utf-8-sig"
        )

        best = rank.iloc[0]
        params = {
            "mom5_pct": float(best.mom5_pct),
            "rel1_threshold_pct": float(best.rel1_threshold_pct),
            "adx5_threshold": float(best.adx5_threshold),
            "confirm": int(best.confirm),
            "cooldown": float(best.cooldown),
        }

        train_raw = [
            raw_signal(
                x["rel1"], x["f5_rel"], x["f5_adx"],
                params["mom5_pct"],
                params["rel1_threshold_pct"],
                params["adx5_threshold"]
            )
            for x in train_arrays
        ]

        oos_raw = [
            raw_signal(
                x["rel1"], x["f5_rel"], x["f5_adx"],
                params["mom5_pct"],
                params["rel1_threshold_pct"],
                params["adx5_threshold"]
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

        print(f"🏆 TRAIN params={params}", flush=True)
        print(
            f"TRAIN {train_result['return_pct']:+.2f}% "
            f"MDD={train_result['mdd_pct']:.2f}% "
            f"trades={train_result['trades']}",
            flush=True
        )
        print(
            f"🧪 OOS {oos_result['return_pct']:+.2f}% "
            f"MDD={oos_result['mdd_pct']:.2f}% "
            f"trades={oos_result['trades']} "
            f"win={oos_result['win_rate_pct']:.2f}%",
            flush=True
        )

        summary.append({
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

    sdf = pd.DataFrame(summary)

    asset = args.initial
    for r in sdf["oos_return_pct"]:
        asset *= 1.0 + float(r) / 100.0

    sdf.to_csv(
        out / "walkforward_summary.csv",
        index=False,
        encoding="utf-8-sig"
    )

    freq = (
        sdf.groupby(
            [
                "mom5_pct",
                "rel1_threshold_pct",
                "adx5_threshold",
                "confirm",
                "cooldown"
            ],
            dropna=False
        )
        .size()
        .reset_index(name="wf_count")
        .sort_values("wf_count", ascending=False)
    )

    freq.to_csv(
        out / "chosen_parameter_frequency.csv",
        index=False,
        encoding="utf-8-sig"
    )

    aggregate = {
        "oos_compound_final_asset": float(asset),
        "oos_compound_return_pct": float((asset / args.initial - 1.0) * 100.0),
        "positive_oos_windows": int((sdf["oos_return_pct"] > 0).sum()),
        "negative_oos_windows": int((sdf["oos_return_pct"] < 0).sum()),
        "mean_oos_return_pct": float(sdf["oos_return_pct"].mean()),
        "median_oos_return_pct": float(sdf["oos_return_pct"].median()),
        "total_oos_trades": int(sdf["oos_trades"].sum()),
    }

    with open(
        out / "walkforward_aggregate.json",
        "w",
        encoding="utf-8"
    ) as f:
        json.dump(aggregate, f, ensure_ascii=False, indent=2)

    print()
    print("=" * 78, flush=True)
    print("📌 USA PAIR ENGINE V1 - TRUE WALK-FORWARD RESULT", flush=True)
    print("=" * 78, flush=True)
    print(sdf.to_string(index=False), flush=True)
    print()
    print(
        f"합성 OOS 수익률 : {aggregate['oos_compound_return_pct']:+.2f}%",
        flush=True
    )
    print(
        f"OOS 양수 구간   : "
        f"{aggregate['positive_oos_windows']}/3",
        flush=True
    )
    print(
        f"OOS 총 거래수   : {aggregate['total_oos_trades']}",
        flush=True
    )
    print()
    print("선택 파라미터 빈도:", flush=True)
    print(freq.to_string(index=False), flush=True)
    print()
    print(f"✅ 결과 저장: {out.resolve()}", flush=True)


if __name__ == "__main__":
    main()
