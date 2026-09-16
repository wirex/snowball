#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA REGIME FILTER V1 - TRUE WALK-FORWARD BACKTEST

목적
- SOXL/SOXS 1분 상대강도 전략에 5분 시장 REGIME 필터를 추가
- 5분 TREND_UP / TREND_DOWN / SIDEWAYS를 먼저 판단
- SIDEWAYS에서는 신규 진입 금지
- TREND_UP에서는 SOXL, TREND_DOWN에서는 SOXS만 허용
- 5분 값은 반드시 '완료된 5분봉'만 사용 (look-ahead 방지)
- TRUE WALK-FORWARD: OOS 구간이 서로 겹치지 않음

데이터
- USA_100D_REGULAR_SESSION_CLEAN_20260916.zip
- SOXL/SOXS 모두 390개 1분봉인 공통 유효일만 사용

비용
- fee 0.015% + slippage 0.010% / 편도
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

# 과최적화 억제를 위한 작은 그리드
REGIME_ADX_VALUES = [20.0, 25.0, 30.0]
REGIME_REL5_VALUES = [0.10, 0.20, 0.30, 0.40]   # %
ENTRY_REL1_VALUES = [0.00, 0.05, 0.10]          # %
CONFIRM_VALUES = [3, 5, 7]
COOLDOWN_VALUES = [0, 5, 10]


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


def load_pair_days(path):
    """ZIP 또는 디렉터리에서 SOXL/SOXS 1분 데이터를 읽습니다.

    사용 우선순위:
    1) --data로 지정한 ZIP
    2) --data로 지정한 디렉터리 아래 CSV
    3) 실행 폴더의 USA_100D_REGULAR_SESSION_CLEAN_20260916.zip
    4) ./kis_csv_data 아래 CSV
    """
    raw = {"SOXL": {}, "SOXS": {}}
    bad = []
    pat = re.compile(r"USA_(SOXL|SOXS)_(\d{8})\.csv$", re.I)

    path = Path(path).expanduser()
    if not path.exists():
        candidates = [
            Path.cwd() / "USA_100D_REGULAR_SESSION_CLEAN_20260916.zip",
            Path(__file__).resolve().parent / "USA_100D_REGULAR_SESSION_CLEAN_20260916.zip",
            Path.cwd() / "kis_csv_data",
            Path(__file__).resolve().parent / "kis_csv_data",
        ]
        path = next((c for c in candidates if c.exists()), path)

    print(f"📂 데이터 경로={path}", flush=True)

    def consume(name, raw_bytes=None):
        try:
            m = pat.search(Path(name).name)
            if not m:
                return
            ticker = m.group(1).upper()
            if raw_bytes is not None:
                df = read_csv_bytes(name, raw_bytes)
            else:
                df = pd.read_csv(name)
                cols = {str(c).strip().lower(): c for c in df.columns}
                def pick(*names):
                    for n in names:
                        if n.lower() in cols:
                            return cols[n.lower()]
                    return None
                tc, oc, hc, lc, cc = (pick("datetime", "date", "timestamp", "time", "local_datetime"),
                                      pick("open", "stck_oprc"), pick("high", "stck_hgpr"),
                                      pick("low", "stck_lwpr"), pick("close", "stck_prpr"))
                if not all((tc, oc, hc, lc, cc)):
                    raise ValueError(f"필수 컬럼 부족: {list(df.columns)}")
                df = pd.DataFrame({
                    "datetime": pd.to_datetime(df[tc], errors="coerce"),
                    "open": pd.to_numeric(df[oc], errors="coerce"),
                    "high": pd.to_numeric(df[hc], errors="coerce"),
                    "low": pd.to_numeric(df[lc], errors="coerce"),
                    "close": pd.to_numeric(df[cc], errors="coerce"),
                }).dropna().sort_values("datetime").drop_duplicates("datetime").set_index("datetime")

            df = df.between_time("09:30:00", "15:59:59")
            for d, g in df.groupby(df.index.date):
                day = pd.Timestamp(d)
                g = g.sort_index()
                if len(g) != 390:
                    bad.append(f"{name} {day.date()} rows={len(g)}")
                    continue
                dif = g.index.to_series().diff().dropna().dt.total_seconds().div(60)
                if len(dif) and not np.allclose(dif.values, 1.0):
                    bad.append(f"{name} {day.date()} 1분 연속성 오류")
                    continue
                raw[ticker][day] = g
        except Exception as e:
            bad.append(f"{name}: {e}")

    if path.is_file() and path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path, "r") as z:
            members = [n for n in z.namelist() if pat.search(Path(n).name)]
            print(f"📦 ZIP CSV 후보={len(members)}", flush=True)
            for member in members:
                consume(member, z.read(member))
    elif path.is_dir():
        files = [p for p in path.rglob("*.csv") if pat.search(p.name)]
        print(f"📄 디렉터리 CSV 후보={len(files)}", flush=True)
        for f in files:
            consume(str(f))
    else:
        raise FileNotFoundError(
            f"데이터를 찾지 못했습니다: {path}\n"
            "--data에 ZIP 파일 또는 USA_SOXL_YYYYMMDD.csv / USA_SOXS_YYYYMMDD.csv가 있는 디렉터리를 지정하세요."
        )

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
# 5분 지표
# ============================================================

@njit(cache=False)
def adx_numba(high, low, close, period=14):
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

    if n >= period:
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

    first = min(n, 2 * period - 1)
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
def build_completed_5m_features(soxl_close, soxs_close, soxl_high, soxl_low):
    """
    각 1분봉 i에서 사용 가능한 가장 최근 '완료된' 5분봉의 지표를 반환.

    핵심:
      block = i // 5
      i가 block 내부에 있으면 block 자체는 아직 미완료이므로
      regime은 block-1을 사용한다.
    """
    n = len(soxl_close)
    blocks = n // 5
    rel5_completed = np.full(n, np.nan)
    adx5_completed = np.full(n, np.nan)
    vol5_completed = np.full(n, np.nan)

    if blocks < 2:
        return rel5_completed, adx5_completed, vol5_completed

    h5 = np.empty(blocks)
    l5 = np.empty(blocks)
    c5_soxl = np.empty(blocks)
    c5_soxs = np.empty(blocks)

    for b in range(blocks):
        s = b * 5
        e = min((b + 1) * 5, n)
        hh = soxl_high[s]
        ll = soxl_low[s]
        for j in range(s + 1, e):
            hh = max(hh, soxl_high[j])
            ll = min(ll, soxl_low[j])
        h5[b] = hh
        l5[b] = ll
        c5_soxl[b] = soxl_close[e - 1]
        c5_soxs[b] = soxs_close[e - 1]

    adx5 = adx_numba(h5, l5, c5_soxl, 14)

    # 5분봉 상대강도: 직전 완료 5분봉 대비 수익률 차이
    rel5 = np.full(blocks, np.nan)
    for b in range(1, blocks):
        if c5_soxl[b-1] != 0 and c5_soxs[b-1] != 0:
            rel5[b] = (
                (c5_soxl[b] / c5_soxl[b-1] - 1.0)
                - (c5_soxs[b] / c5_soxs[b-1] - 1.0)
            ) * 100.0

    # 5분 변동성: 완료 5분봉의 range / close (%)
    vol5 = np.full(blocks, np.nan)
    for b in range(blocks):
        if c5_soxl[b] != 0:
            vol5[b] = (h5[b] - l5[b]) / c5_soxl[b] * 100.0

    for i in range(n):
        b = i // 5
        completed = b - 1
        if completed >= 1:
            rel5_completed[i] = rel5[completed]
            adx5_completed[i] = adx5[completed]
            vol5_completed[i] = vol5[completed]

    return rel5_completed, adx5_completed, vol5_completed


# ============================================================
# REGIME / ENTRY
# ============================================================

@njit(cache=False)
def build_regime_signal(rel5, adx5, adx_threshold, rel5_threshold):
    """
    1 = TREND_UP, -1 = TREND_DOWN, 0 = SIDEWAYS / unavailable
    """
    n = len(rel5)
    regime = np.zeros(n, dtype=np.int8)
    for i in range(n):
        if np.isnan(adx5[i]) or np.isnan(rel5[i]):
            continue
        if adx5[i] >= adx_threshold and rel5[i] >= rel5_threshold:
            regime[i] = 1
        elif adx5[i] >= adx_threshold and rel5[i] <= -rel5_threshold:
            regime[i] = -1
    return regime


@njit(cache=False)
def build_filtered_raw(rel1, regime, rel1_threshold):
    """1분 상대강도는 regime 방향과 일치할 때만 raw entry signal 생성."""
    out = np.zeros(len(rel1), dtype=np.int8)
    for i in range(len(rel1)):
        if regime[i] == 1 and rel1[i] >= rel1_threshold:
            out[i] = 1
        elif regime[i] == -1 and rel1[i] <= -rel1_threshold:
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
                # 포지션 전환 시 현재 1분 open에 청산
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
        hold_sum += len(desired) - 1 - entry_idx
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


@njit(cache=False)
def regime_stats(regime):
    n = len(regime)
    up = 0
    down = 0
    side = 0
    prev = 0
    regime_switches = 0
    for i in range(n):
        r = regime[i]
        if r == 1:
            up += 1
        elif r == -1:
            down += 1
        else:
            side += 1
        if r != 0 and r != prev:
            regime_switches += 1
            prev = r
    return up, down, side, regime_switches


def prep(pair, days):
    arr = []
    for d in days:
        a, b = pair[d]
        r1 = np.zeros(len(a), dtype=np.float64)
        for i in range(1, len(a)):
            if a["close"].iloc[i-1] != 0 and b["close"].iloc[i-1] != 0:
                r1[i] = (
                    (a["close"].iloc[i] / a["close"].iloc[i-1] - 1.0)
                    - (b["close"].iloc[i] / b["close"].iloc[i-1] - 1.0)
                ) * 100.0

        rel5, adx5, vol5 = build_completed_5m_features(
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
            "rel1": r1,
            "rel5": rel5,
            "adx5": adx5,
            "vol5": vol5,
        })
    return arr


def evaluate(arrays, params, initial, fee, slippage, collect_regime=False):
    one_way = (fee + slippage) / 100.0
    capital = initial
    trades = wins = 0
    ret_sum = hold_sum = 0.0
    max_loss = 0
    mdd = 0.0
    up_bars = down_bars = side_bars = regime_switches = 0

    for x in arrays:
        regime = build_regime_signal(
            x["rel5"], x["adx5"], params["adx5"], params["rel5"]
        )
        raw = build_filtered_raw(x["rel1"], regime, params["rel1"])
        desired = confirm_signal(raw, params["confirm"])

        if collect_regime:
            u, dn, s, rs = regime_stats(regime)
            up_bars += int(u)
            down_bars += int(dn)
            side_bars += int(s)
            regime_switches += int(rs)

        r = backtest_day(
            x["soxl_open"], x["soxl_close"],
            x["soxs_open"], x["soxs_close"],
            desired, int(params["cooldown"]), capital, one_way
        )
        capital, dd, tr, wr, at, ah, ml = r
        trades += tr
        wins += int(round(wr * tr / 100.0))
        ret_sum += at * tr
        hold_sum += ah * tr
        max_loss = max(max_loss, int(ml))
        mdd = min(mdd, float(dd))

    return {
        "final_asset": float(capital),
        "return_pct": float((capital / initial - 1.0) * 100.0),
        "mdd_pct": float(mdd),
        "trades": int(trades),
        "win_rate_pct": float(wins / trades * 100.0 if trades else 0.0),
        "avg_trade_pct": float(ret_sum / trades if trades else 0.0),
        "avg_hold_min": float(hold_sum / trades if trades else 0.0),
        "max_consecutive_loss": int(max_loss),
        "up_bars": int(up_bars),
        "down_bars": int(down_bars),
        "side_bars": int(side_bars),
        "regime_non_side_pct": float(
            (up_bars + down_bars) / (up_bars + down_bars + side_bars) * 100.0
            if (up_bars + down_bars + side_bars) else 0.0
        ),
        "regime_switches": int(regime_switches),
    }


def optimize(arrays, initial, fee, slippage, label):
    total = (
        len(REGIME_ADX_VALUES)
        * len(REGIME_REL5_VALUES)
        * len(ENTRY_REL1_VALUES)
        * len(CONFIRM_VALUES)
        * len(COOLDOWN_VALUES)
    )
    print(f"🔎 {label} 최적화 조합={total:,}", flush=True)

    rows = []
    done = 0

    for adx in REGIME_ADX_VALUES:
        for rel5 in REGIME_REL5_VALUES:
            for rel1 in ENTRY_REL1_VALUES:
                for cf in CONFIRM_VALUES:
                    for cd in COOLDOWN_VALUES:
                        params = {
                            "adx5": adx,
                            "rel5": rel5,
                            "rel1": rel1,
                            "confirm": cf,
                            "cooldown": cd,
                        }
                        r = evaluate(arrays, params, initial, fee, slippage, True)
                        trades = r["trades"]

                        # 수익률 + MDD를 함께 보되 극소 거래수 제거
                        score = -9999.0
                        if trades >= 8 and r["mdd_pct"] >= -35.0:
                            score = (
                                r["return_pct"]
                                + 0.50 * r["mdd_pct"]
                                + min(trades, 40) * 0.02
                            )

                        rows.append({
                            **params,
                            **r,
                            "score": float(score),
                        })
                        done += 1
                        if done % 100 == 0 or done == total:
                            print(
                                f"  ▶ {label} {done:,}/{total:,} ({done/total*100:.1f}%)",
                                flush=True,
                            )

    return pd.DataFrame(rows).sort_values(
        ["score", "return_pct"], ascending=False
    ).reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    default_data = str(Path.cwd() / "USA_100D_REGULAR_SESSION_CLEAN_20260916.zip")
    ap.add_argument(
        "--data",
        default=default_data,
        help="USA clean ZIP 또는 per-day CSV가 들어 있는 디렉터리 (기본: 실행 폴더)",
    )
    ap.add_argument("--initial", type=float, default=INITIAL)
    ap.add_argument("--fee", type=float, default=FEE)
    ap.add_argument("--slippage", type=float, default=SLIPPAGE)
    ap.add_argument("--output", default="usa_regime_filter_v1_walkforward")
    args = ap.parse_args()

    print("=" * 82, flush=True)
    print("🚀 USA REGIME FILTER V1 - TRUE WALK-FORWARD", flush=True)
    print("=" * 82, flush=True)
    print(f"NUMBA={'ON' if NUMBA else 'OFF'}", flush=True)
    print("⚠️ REGIME은 완료된 5분봉만 사용합니다.", flush=True)

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    days, pair = load_pair_days(Path(args.data))
    if len(days) < 77:
        raise SystemExit("❌ 공통 유효 거래일이 77일 미만입니다.")

    print("⚙️ 1분 상대강도 + 완료 5분봉 REGIME 특징 계산...", flush=True)
    prepared = prep(pair, days)
    print(f"✅ {len(prepared)}일 특징 계산 완료", flush=True)

    # numba warmup
    x = prepared[0]
    rg = build_regime_signal(x["rel5"], x["adx5"], 25.0, 0.2)
    raw = build_filtered_raw(x["rel1"], rg, 0.05)
    _ = confirm_signal(raw, 5)
    _ = backtest_day(
        x["soxl_open"], x["soxl_close"],
        x["soxs_open"], x["soxs_close"],
        np.zeros(390, dtype=np.int8), 0, args.initial,
        (args.fee + args.slippage) / 100.0,
    )
    print("✅ 계산 엔진 준비 완료", flush=True)

    n = len(days)
    windows = [
        ("WF1", days[:46], days[46:61]),
        ("WF2", days[:61], days[61:76]),
        ("WF3", days[:76], days[76:n]),
    ]

    idx_map = {d: i for i, d in enumerate(days)}
    summary = []

    for name, train_days, oos_days in windows:
        print() 
        print("=" * 82, flush=True)
        print(f"🔬 {name}", flush=True)
        print(f"TRAIN {train_days[0].date()} ~ {train_days[-1].date()} ({len(train_days)}일)", flush=True)
        print(f"OOS   {oos_days[0].date()} ~ {oos_days[-1].date()} ({len(oos_days)}일)", flush=True)

        train_arrays = [prepared[idx_map[d]] for d in train_days]
        oos_arrays = [prepared[idx_map[d]] for d in oos_days]

        rank = optimize(train_arrays, args.initial, args.fee, args.slippage, name)
        rank.insert(0, "window", name)
        rank.to_csv(out / f"{name}_train_ranking.csv", index=False, encoding="utf-8-sig")

        best = rank.iloc[0]
        params = {
            "adx5": float(best.adx5),
            "rel5": float(best.rel5),
            "rel1": float(best.rel1),
            "confirm": int(best.confirm),
            "cooldown": float(best.cooldown),
        }

        tr = evaluate(train_arrays, params, args.initial, args.fee, args.slippage, True)
        oo = evaluate(oos_arrays, params, args.initial, args.fee, args.slippage, True)

        print(f"🏆 TRAIN params={params}", flush=True)
        print(
            f"TRAIN {tr['return_pct']:+.2f}% MDD={tr['mdd_pct']:.2f}% "
            f"trades={tr['trades']} win={tr['win_rate_pct']:.2f}% "
            f"non-side={tr['regime_non_side_pct']:.1f}%",
            flush=True,
        )
        print(
            f"🧪 OOS {oo['return_pct']:+.2f}% MDD={oo['mdd_pct']:.2f}% "
            f"trades={oo['trades']} win={oo['win_rate_pct']:.2f}% "
            f"non-side={oo['regime_non_side_pct']:.1f}%",
            flush=True,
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
            "train_return_pct": tr["return_pct"],
            "train_mdd_pct": tr["mdd_pct"],
            "train_trades": tr["trades"],
            "oos_return_pct": oo["return_pct"],
            "oos_mdd_pct": oo["mdd_pct"],
            "oos_trades": oo["trades"],
            "oos_win_rate_pct": oo["win_rate_pct"],
            "oos_avg_trade_pct": oo["avg_trade_pct"],
            "oos_avg_hold_min": oo["avg_hold_min"],
            "oos_max_consecutive_loss": oo["max_consecutive_loss"],
            "oos_regime_non_side_pct": oo["regime_non_side_pct"],
            "oos_regime_switches": oo["regime_switches"],
        })

    sdf = pd.DataFrame(summary)

    asset = args.initial
    for r in sdf["oos_return_pct"]:
        asset *= 1.0 + float(r) / 100.0

    sdf.to_csv(out / "walkforward_summary.csv", index=False, encoding="utf-8-sig")

    # 선택 파라미터 반복 빈도
    freq = (
        sdf.groupby(["adx5", "rel5", "rel1", "confirm", "cooldown"], dropna=False)
        .size().reset_index(name="wf_count")
        .sort_values("wf_count", ascending=False)
    )
    freq.to_csv(out / "chosen_parameter_frequency.csv", index=False, encoding="utf-8-sig")

    aggregate = {
        "oos_compound_final_asset": float(asset),
        "oos_compound_return_pct": float((asset / args.initial - 1.0) * 100.0),
        "positive_oos_windows": int((sdf["oos_return_pct"] > 0).sum()),
        "negative_oos_windows": int((sdf["oos_return_pct"] < 0).sum()),
        "mean_oos_return_pct": float(sdf["oos_return_pct"].mean()),
        "median_oos_return_pct": float(sdf["oos_return_pct"].median()),
        "total_oos_trades": int(sdf["oos_trades"].sum()),
        "mean_oos_regime_non_side_pct": float(sdf["oos_regime_non_side_pct"].mean()),
    }

    with open(out / "walkforward_aggregate.json", "w", encoding="utf-8") as f:
        json.dump(aggregate, f, ensure_ascii=False, indent=2)

    # 사람이 바로 읽을 수 있는 결과 메모
    passed = (
        aggregate["positive_oos_windows"] >= 2
        and aggregate["oos_compound_return_pct"] > 0
    )
    verdict = {
        "regime_filter_v1_pass": bool(passed),
        "rule": "OOS 3구간 중 최소 2구간 양수 AND 합성 OOS 양수",
        "note": "자동매매 적용 전 추가 검증 필요; 이 결과만으로 실전 투입하지 않음.",
    }
    with open(out / "verdict.json", "w", encoding="utf-8") as f:
        json.dump(verdict, f, ensure_ascii=False, indent=2)

    print()
    print("=" * 82, flush=True)
    print("📌 USA REGIME FILTER V1 - TRUE WALK-FORWARD RESULT", flush=True)
    print("=" * 82, flush=True)
    print(sdf.to_string(index=False), flush=True)
    print()
    print(f"합성 OOS 수익률 : {aggregate['oos_compound_return_pct']:+.2f}%", flush=True)
    print(f"OOS 양수 구간   : {aggregate['positive_oos_windows']}/3", flush=True)
    print(f"OOS 총 거래수   : {aggregate['total_oos_trades']}", flush=True)
    print(f"평균 OOS 추세구간 비율(non-side) : {aggregate['mean_oos_regime_non_side_pct']:.1f}%", flush=True)
    print(f"판정(V1)        : {'PASS' if passed else 'FAIL'}", flush=True)
    print()
    print("선택 파라미터 빈도:", flush=True)
    print(freq.to_string(index=False), flush=True)
    print()
    print(f"✅ 결과 저장: {out.resolve()}", flush=True)


if __name__ == "__main__":
    main()
