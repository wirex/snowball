#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA KAMA+ADX OOS 50/50 - FAST NUMBA VERSION
- TRAIN 50%에서만 파라미터 탐색
- OOS 50%는 선택된 파라미터 고정
- SOXL/SOXS 실제 가격 사용
- 가능하면 numba 사용, 없으면 Python fallback
"""

from __future__ import annotations
import argparse, json, math, re, zipfile
from io import BytesIO
from pathlib import Path
from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd

try:
    from numba import njit
    NUMBA_OK = True
except Exception:
    NUMBA_OK = False
    def njit(*args, **kwargs):
        def deco(f):
            return f
        return deco


INITIAL = 10_000_000.0
FEE = 0.015
SLIPPAGE = 0.010


# ------------------------------------------------------------
# CSV / ZIP
# ------------------------------------------------------------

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
        for x in names:
            if x.lower() in cols:
                return cols[x.lower()]
        return None

    tc, oc, hc, lc, cc = (
        pick("datetime", "date", "timestamp", "time", "local_datetime"),
        pick("open", "stck_oprc"),
        pick("high", "stck_hgpr"),
        pick("low", "stck_lwpr"),
        pick("close", "stck_prpr"),
    )
    if not all((tc, oc, hc, lc, cc)):
        raise ValueError(f"{name}: 필요한 컬럼 없음: {list(df.columns)}")

    out = pd.DataFrame({
        "datetime": pd.to_datetime(df[tc], errors="coerce"),
        "open": pd.to_numeric(df[oc], errors="coerce"),
        "high": pd.to_numeric(df[hc], errors="coerce"),
        "low": pd.to_numeric(df[lc], errors="coerce"),
        "close": pd.to_numeric(df[cc], errors="coerce"),
    }).dropna().sort_values("datetime").drop_duplicates("datetime")
    out = out.set_index("datetime")
    return out


def load_pair_days(zpath):
    raw_days = {"SOXL": {}, "SOXS": {}}
    pat = re.compile(r"USA_(SOXL|SOXS)_(\d{8})\.csv$", re.I)
    bad = []

    with zipfile.ZipFile(zpath, "r") as z:
        members = [n for n in z.namelist() if pat.search(Path(n).name)]
        print(f"📦 ZIP 파일: {len(members)}개", flush=True)

        for ix, member in enumerate(members, 1):
            m = pat.search(Path(member).name)
            ticker = m.group(1).upper()
            try:
                df = read_csv_bytes(member, z.read(member))
                df = df.between_time("09:30:00", "15:59:59")

                for d, g in df.groupby(df.index.date):
                    if len(g) != 390:
                        bad.append(f"{member} {d}: {len(g)}봉")
                        continue
                    idx = g.index
                    if len(idx) != 390:
                        continue
                    dif = idx.to_series().diff().dropna().dt.total_seconds().div(60)
                    if len(dif) and not np.allclose(dif.values, 1.0):
                        bad.append(f"{member} {d}: 1분 연속성 오류")
                        continue
                    raw_days[ticker][pd.Timestamp(d)] = g

            except Exception as e:
                bad.append(f"{member}: {e}")

    common = sorted(set(raw_days["SOXL"]) & set(raw_days["SOXS"]))
    pair = {}
    for d in common:
        a = raw_days["SOXL"][d]
        b = raw_days["SOXS"][d]
        idx = a.index.intersection(b.index)
        if len(idx) != 390:
            continue
        pair[d] = (
            a.loc[idx].reset_index(drop=True),
            b.loc[idx].reset_index(drop=True),
        )

    print(f"✅ SOXL 일수={len(raw_days['SOXL'])}", flush=True)
    print(f"✅ SOXS 일수={len(raw_days['SOXS'])}", flush=True)
    print(f"✅ 공통 페어 거래일={len(common)}", flush=True)
    if bad:
        print(f"⚠️ 제외 데이터={len(bad)}건", flush=True)

    return common, pair


# ------------------------------------------------------------
# Indicator: vectorized/Numba-friendly
# ------------------------------------------------------------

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
    atr = np.empty(n); plus = np.empty(n); minus = np.empty(n)
    atr[:] = np.nan; plus[:] = np.nan; minus[:] = np.nan

    tr = np.zeros(n)
    pdm = np.zeros(n)
    mdm = np.zeros(n)

    for i in range(n):
        if i == 0:
            tr[i] = high[i] - low[i]
            continue
        tr1 = high[i] - low[i]
        tr2 = abs(high[i] - close[i-1])
        tr3 = abs(low[i] - close[i-1])
        tr[i] = max(tr1, tr2, tr3)

        up = high[i] - high[i-1]
        down = low[i-1] - low[i]
        pdm[i] = up if (up > down and up > 0) else 0.0
        mdm[i] = down if (down > up and down > 0) else 0.0

    # Wilder-style EMA alpha = 1/period, matching server
    alpha = 1.0 / period
    if n > period:
        atr[period-1] = np.mean(tr[:period])
        plus[period-1] = np.mean(pdm[:period])
        minus[period-1] = np.mean(mdm[:period])
        for i in range(period, n):
            atr[i] = atr[i-1] + alpha * (tr[i] - atr[i-1])
            plus[i] = plus[i-1] + alpha * (pdm[i] - plus[i-1])
            minus[i] = minus[i-1] + alpha * (mdm[i] - minus[i-1])

    pdi = np.empty(n); mdi = np.empty(n); dx = np.empty(n); adx = np.empty(n)
    pdi[:] = np.nan; mdi[:] = np.nan; dx[:] = np.nan; adx[:] = np.nan

    for i in range(period-1, n):
        if atr[i] == 0 or np.isnan(atr[i]):
            continue
        pdi[i] = 100.0 * plus[i] / atr[i]
        mdi[i] = 100.0 * minus[i] / atr[i]
        den = pdi[i] + mdi[i]
        if den != 0:
            dx[i] = 100.0 * abs(pdi[i] - mdi[i]) / den

    first_adx = 2 * period - 2
    if first_adx < n:
        # initialize from available dx values
        s = 0.0; cnt = 0
        lo = period - 1
        hi = min(n, lo + period)
        for i in range(lo, hi):
            if not np.isnan(dx[i]):
                s += dx[i]; cnt += 1
        if cnt:
            adx[hi-1] = s / cnt
            for i in range(hi, n):
                if not np.isnan(dx[i]):
                    adx[i] = adx[i-1] + alpha * (dx[i] - adx[i-1])

    return adx, pdi, mdi


@njit(cache=False)
def raw_signal_numba(close, high, low, kp, ap, ath):
    k = kama_numba(close, kp, 2, 30)
    adx, pdi, mdi = adx_numba(high, low, close, ap)
    n = len(close)
    out = np.zeros(n, dtype=np.int8)  # 1 bull, -1 bear, 0 neutral
    for i in range(n):
        if not (np.isnan(k[i]) or np.isnan(adx[i]) or np.isnan(pdi[i]) or np.isnan(mdi[i])):
            if close[i] > k[i] and pdi[i] > mdi[i] and adx[i] >= ath:
                out[i] = 1
            elif close[i] < k[i] and mdi[i] > pdi[i] and adx[i] >= ath:
                out[i] = -1
    return out


@njit(cache=False)
def confirm_numba(raw, confirm):
    n = len(raw)
    out = np.zeros(n, dtype=np.int8)
    current = 0
    pending = 0
    count = 0
    for i in range(n):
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


@njit(cache=False)
def backtest_numba(soxl_open, soxl_close, soxs_open, soxs_close,
                   desired, cooldown_min, initial, one_way_cost):
    n = len(desired)
    capital = initial
    pos = 0
    last_switch = -10**9
    equity_peak = capital
    mdd = 0.0

    trades = 0
    wins = 0
    ret_sum = 0.0
    hold_sum = 0.0
    loss_run = 0
    max_loss = 0

    entry_idx = -1
    entry_price = 0.0
    entry_pos = 0

    # Same-day arrays only, 390 rows.
    for i in range(n):
        d = desired[i]

        if d != 0 and d != pos and pos != 0:
            if i - last_switch < cooldown_min:
                d = pos

        if d != pos:
            # exit old at current open
            if pos != 0 and entry_idx >= 0:
                ep = soxl_open[i] if pos == 1 else soxs_open[i]
                gross = ((ep - entry_price) / entry_price) * pos
                net = gross - 2.0 * one_way_cost
                capital *= 1.0 + net
                trades += 1
                if net > 0:
                    wins += 1
                    loss_run = 0
                else:
                    loss_run += 1
                    if loss_run > max_loss:
                        max_loss = loss_run
                ret_sum += net * 100.0
                hold_sum += i - entry_idx

            if d != 0:
                # actual entry next bar open
                if i + 1 < n:
                    entry_idx = i + 1
                    entry_pos = d
                    entry_price = soxl_open[i+1] if d == 1 else soxs_open[i+1]
                else:
                    entry_idx = -1
                    entry_pos = 0
                    entry_price = 0.0
                    d = 0
            else:
                entry_idx = -1
                entry_pos = 0
                entry_price = 0.0

            pos = d
            last_switch = i

        if capital > equity_peak:
            equity_peak = capital
        dd = capital / equity_peak - 1.0
        if dd < mdd:
            mdd = dd

    # force flat at last close
    if pos != 0 and entry_idx >= 0:
        xp = soxl_close[-1] if pos == 1 else soxs_close[-1]
        gross = ((xp - entry_price) / entry_price) * pos
        net = gross - 2.0 * one_way_cost
        capital *= 1.0 + net
        trades += 1
        if net > 0:
            wins += 1
        else:
            loss_run += 1
            if loss_run > max_loss:
                max_loss = loss_run
        ret_sum += net * 100.0
        hold_sum += (n - 1) - entry_idx

    if capital > equity_peak:
        equity_peak = capital
    dd = capital / equity_peak - 1.0
    if dd < mdd:
        mdd = dd

    if trades:
        wr = wins / trades * 100.0
        avg_trade = ret_sum / trades
        avg_hold = hold_sum / trades
    else:
        wr = avg_trade = avg_hold = 0.0

    return capital, mdd * 100.0, trades, wr, avg_trade, avg_hold, max_loss


# ------------------------------------------------------------
# Prepare train day arrays
# ------------------------------------------------------------

def make_arrays(pair_days, days):
    arr = []
    for d in days:
        a, b = pair_days[d]
        arr.append((
            a["open"].to_numpy(dtype=np.float64),
            a["high"].to_numpy(dtype=np.float64),
            a["low"].to_numpy(dtype=np.float64),
            a["close"].to_numpy(dtype=np.float64),
            b["open"].to_numpy(dtype=np.float64),
            b["close"].to_numpy(dtype=np.float64),
        ))
    return arr


def calc_all_raw(train_arrays, kp, ap, ath):
    return [
        raw_signal_numba(x[3], x[1], x[2], kp, ap, ath)
        for x in train_arrays
    ]


def run_candidate(train_arrays, confirmed_list, cooldown, initial, fee, slippage):
    capital = initial
    total_trades = 0
    wins_weighted = 0
    ret_sum_weighted = 0.0
    hold_sum_weighted = 0.0
    max_loss = 0
    peak = capital
    max_dd = 0.0

    one_way = (fee + slippage) / 100.0

    for x, desired in zip(train_arrays, confirmed_list):
        result = backtest_numba(
            x[0], x[3], x[4], x[5],
            desired, int(round(cooldown)),
            capital, one_way
        )
        capital, dd, trades, wr, avg_trade, avg_hold, ml = result
        total_trades += trades
        wins_weighted += wr * trades / 100.0
        ret_sum_weighted += avg_trade * trades
        hold_sum_weighted += avg_hold * trades
        max_loss = max(max_loss, int(ml))

        # daily backtest starts from current capital; dd returned within day
        peak = max(peak, capital)
        max_dd = min(max_dd, dd)

    ret = (capital / initial - 1.0) * 100.0
    wr = wins_weighted / total_trades * 100.0 if total_trades else 0.0
    avg_trade = ret_sum_weighted / total_trades if total_trades else 0.0
    avg_hold = hold_sum_weighted / total_trades if total_trades else 0.0
    return {
        "final_asset": capital,
        "return_pct": ret,
        "mdd_pct": max_dd,
        "trades": total_trades,
        "win_rate_pct": wr,
        "avg_trade_pct": avg_trade,
        "avg_hold_min": avg_hold,
        "max_consecutive_loss": max_loss,
    }


# ------------------------------------------------------------
# Main
# ------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="/mnt/data/USA_100D_REGULAR_SESSION_CLEAN_20260916.zip")
    ap.add_argument("--initial", type=float, default=INITIAL)
    ap.add_argument("--fee", type=float, default=FEE)
    ap.add_argument("--slippage", type=float, default=SLIPPAGE)
    ap.add_argument("--split", type=float, default=0.5)
    ap.add_argument("--output", default="usa_oos_results")
    args = ap.parse_args()

    print("=" * 72, flush=True)
    print("🚀 USA KAMA+ADX OOS 50/50 FAST", flush=True)
    print("=" * 72, flush=True)
    print(f"NUMBA: {'ON' if NUMBA_OK else 'OFF'}", flush=True)

    data_path = Path(args.data)
    outdir = Path(args.output)
    outdir.mkdir(parents=True, exist_ok=True)

    days, pair_days = load_pair_days(data_path)
    if len(days) < 40:
        raise SystemExit("❌ 공통 거래일이 너무 적습니다.")

    split = int(len(days) * args.split)
    train_days = days[:split]
    oos_days = days[split:]

    print(f"TRAIN: {train_days[0].date()} ~ {train_days[-1].date()} ({len(train_days)}일)", flush=True)
    print(f"OOS  : {oos_days[0].date()} ~ {oos_days[-1].date()} ({len(oos_days)}일)", flush=True)

    train_arrays = make_arrays(pair_days, train_days)
    oos_arrays = make_arrays(pair_days, oos_days)

    kama_values = [10, 12, 15, 18, 20, 22, 25]
    adx_period_values = [10, 12, 14, 16, 18]
    adx_threshold_values = [20, 22, 25, 28, 30, 32, 35, 38, 40]
    confirm_values = [5, 6, 7, 8]
    cooldown_values = [0, 3, 5, 10]

    total = len(kama_values)*len(adx_period_values)*len(adx_threshold_values)*len(confirm_values)*len(cooldown_values)
    print(f"🔎 조합: {total:,}", flush=True)
    print("⚡ 지표/확인봉은 캐시하고, 백테스트 핵심 루프는 Numba로 가속합니다.", flush=True)

    # Warm-up compilation
    dummy = train_arrays[0]
    _ = raw_signal_numba(dummy[3], dummy[1], dummy[2], 10, 14, 20)
    _ = confirm_numba(np.zeros(20, dtype=np.int8), 5)
    _ = backtest_numba(dummy[0], dummy[3], dummy[4], dummy[5],
                       np.zeros(390, dtype=np.int8), 0, args.initial,
                       (args.fee+args.slippage)/100.0)
    print("✅ 계산 엔진 워밍업 완료", flush=True)

    rows = []
    done = 0
    raw_cache = {}

    # raw cache: 315 x 50일
    for kp in kama_values:
        for ap in adx_period_values:
            for ath in adx_threshold_values:
                print(f"📊 지표 계산 KAMA={kp} ADX={ap} TH={ath}", flush=True)
                raw_cache[(kp, ap, ath)] = calc_all_raw(train_arrays, kp, ap, ath)

    print("✅ TRAIN 지표 캐시 완료", flush=True)

    for kp in kama_values:
        for ap in adx_period_values:
            for ath in adx_threshold_values:
                raws = raw_cache[(kp, ap, ath)]
                for cf in confirm_values:
                    confirmed = [confirm_numba(r, cf) for r in raws]
                    for cd in cooldown_values:
                        r = run_candidate(
                            train_arrays, confirmed, cd,
                            args.initial, args.fee, args.slippage
                        )
                        score = -9999.0 if r["mdd_pct"] < -45 else r["return_pct"] + 0.60*r["mdd_pct"]
                        rows.append({
                            "kama_period": kp, "adx_period": ap,
                            "adx_threshold": ath, "confirm": cf,
                            "cooldown": cd, **r, "score": score
                        })
                        done += 1
                        if done % 100 == 0 or done == total:
                            print(f"  진행 {done:,}/{total:,} ({done/total*100:.1f}%)", flush=True)

    rank = pd.DataFrame(rows).sort_values(["score","return_pct"], ascending=False).reset_index(drop=True)
    rank.to_csv(outdir/"train_parameter_ranking.csv", index=False, encoding="utf-8-sig")

    best = rank.iloc[0]
    params = {
        "kama_period": int(best.kama_period),
        "adx_period": int(best.adx_period),
        "adx_threshold": float(best.adx_threshold),
        "confirm": int(best.confirm),
        "cooldown": float(best.cooldown),
    }

    print()
    print("="*72, flush=True)
    print("🏆 TRAIN 선택 파라미터", flush=True)
    print(params, flush=True)
    print(f"TRAIN return={best.return_pct:+.2f}% MDD={best.mdd_pct:.2f}% trades={int(best.trades)}", flush=True)

    # OOS signal from scratch using fixed params
    oos_raw = calc_all_raw(
        oos_arrays, params["kama_period"], params["adx_period"], params["adx_threshold"]
    )
    oos_confirmed = [confirm_numba(r, params["confirm"]) for r in oos_raw]

    train_raw = calc_all_raw(
        train_arrays, params["kama_period"], params["adx_period"], params["adx_threshold"]
    )
    train_confirmed = [confirm_numba(r, params["confirm"]) for r in train_raw]

    train_final = run_candidate(
        train_arrays, train_confirmed, params["cooldown"],
        args.initial, args.fee, args.slippage
    )
    oos_final = run_candidate(
        oos_arrays, oos_confirmed, params["cooldown"],
        args.initial, args.fee, args.slippage
    )

    print()
    print("="*72, flush=True)
    print("🧪 OOS 결과", flush=True)
    print("="*72, flush=True)
    print(f"파라미터: {params}", flush=True)
    print(f"OOS return={oos_final['return_pct']:+.2f}%", flush=True)
    print(f"OOS MDD   ={oos_final['mdd_pct']:.2f}%", flush=True)
    print(f"OOS asset =₩{oos_final['final_asset']:,.0f}", flush=True)
    print(f"OOS trades={oos_final['trades']}", flush=True)
    print(f"OOS win   ={oos_final['win_rate_pct']:.2f}%", flush=True)
    print(f"OOS avg   ={oos_final['avg_trade_pct']:+.4f}%", flush=True)
    print(f"OOS hold  ={oos_final['avg_hold_min']:.1f}분", flush=True)
    print(f"OOS maxCL ={oos_final['max_consecutive_loss']}", flush=True)

    summary = {
        "all_days": len(days),
        "train_days": len(train_days),
        "oos_days": len(oos_days),
        "train_period": f"{train_days[0].date()}~{train_days[-1].date()}",
        "oos_period": f"{oos_days[0].date()}~{oos_days[-1].date()}",
        "best_params": params,
        "train": train_final,
        "oos": oos_final,
    }
    (outdir/"oos_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    pd.DataFrame([
        {"period":"TRAIN", **train_final},
        {"period":"OOS", **oos_final},
    ]).to_csv(outdir/"train_vs_oos.csv", index=False, encoding="utf-8-sig")

    print()
    print("✅ 완료:", outdir.resolve(), flush=True)


if __name__ == "__main__":
    main()
