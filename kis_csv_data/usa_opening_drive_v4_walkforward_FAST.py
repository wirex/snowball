#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA OPENING DRIVE V4 - TRUE WALK-FORWARD (FAST)

Purpose
-------
The prior Opening Drive V2 failed OOS in all 3 windows. V3 changes the
structure rather than increasing the parameter grid:

1) Opening range defines a reference zone.
2) Require a BREAK + RETEST instead of buying the first breakout.
3) Add a RELATIVE-STRENGTH confirmation using SOXL/SOXS.
   Opening/retest and trailing use 1-minute ATR so early-session entries are possible.
4) No mandatory trend-flip exit; use ATR trailing stop + session-end exit.
5) Only one entry per direction per day; avoids churn.
6) All 5-minute information is precomputed. Only completed 5-minute bars
   are mapped to 1-minute bars.
7) Entry is always next 1-minute OPEN after signal bar CLOSE.
8) TRUE walk-forward: non-overlapping OOS.

This is a research/backtest program, not live trading code.
"""

import argparse
import itertools
import io
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd


INITIAL_CAPITAL = 10_000_000.0
FEE_SLIP = 0.00025
TZ = "America/New_York"


# Deliberately compact grid to reduce brute-force overfitting.
GRID = {
    "or_min": [15, 30],
    "retest_bars": [3, 5],
    "retest_tol_atr": [0.10, 0.20],
    "rs_ema": [6, 10],
    "rs_min_z": [0.00, 0.20],
    "confirm": [1, 2],
    "trail_atr": [2.0, 2.5],
    "max_hold": [90, 150],
}


def read_csv_bytes(data: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(data))
    df.columns = [str(c).strip().lower() for c in df.columns]

    aliases = {
        "date": "datetime",
        "time": "datetime",
        "timestamp": "datetime",
        "open_price": "open",
    }
    ren = {c: aliases[c] for c in df.columns if c in aliases}
    df = df.rename(columns=ren)

    need = ["datetime", "open", "high", "low", "close"]
    missing = [c for c in need if c not in df.columns]
    if missing:
        raise ValueError(f"missing={missing}; columns={df.columns.tolist()}")

    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
    if getattr(df["datetime"].dt, "tz", None) is None:
        df["datetime"] = df["datetime"].dt.tz_localize(TZ)
    else:
        df["datetime"] = df["datetime"].dt.tz_convert(TZ)

    for c in ["open", "high", "low", "close"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    df = (
        df.dropna(subset=need)
        .sort_values("datetime")
        .drop_duplicates("datetime")
        .reset_index(drop=True)
    )

    mins = df["datetime"].dt.hour * 60 + df["datetime"].dt.minute
    df = df[(mins >= 570) & (mins <= 959)].reset_index(drop=True)
    return df


def load_days(path: Path):
    blobs = {}

    if path.is_file() and path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path, "r") as z:
            for name in z.namelist():
                base = Path(name).name
                if base.startswith("USA_SOXL_") or base.startswith("USA_SOXS_"):
                    blobs[base] = z.read(name)
    elif path.is_dir():
        for p in sorted(path.glob("USA_SOXL_*.csv")):
            blobs[p.name] = p.read_bytes()
        for p in sorted(path.glob("USA_SOXS_*.csv")):
            blobs[p.name] = p.read_bytes()
    else:
        raise FileNotFoundError(path)

    by = {"SOXL": {}, "SOXS": {}}
    rejected = {"SOXL": 0, "SOXS": 0}

    for name, raw in blobs.items():
        ticker = "SOXL" if "USA_SOXL_" in name else "SOXS"
        df = read_csv_bytes(raw)
        if len(df) != 390:
            rejected[ticker] += 1
            continue
        day = str(df["datetime"].dt.date.iloc[0])
        by[ticker][day] = df

    common = sorted(set(by["SOXL"]).intersection(by["SOXS"]))
    data = {d: {"SOXL": by["SOXL"][d], "SOXS": by["SOXS"][d]} for d in common}
    return common, data, rejected


def atr_ewm(df5: pd.DataFrame, n: int = 14):
    pc = df5["close"].shift(1)
    tr = pd.concat([
        df5["high"] - df5["low"],
        (df5["high"] - pc).abs(),
        (df5["low"] - pc).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def make_5m(df: pd.DataFrame, ema_span: int):
    x = df.set_index("datetime")[["open", "high", "low", "close"]]
    m5 = (
        x.resample(
            "5min",
            origin="start_day",
            offset="30min",
            label="right",
            closed="right",
        )
        .agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
        )
        .dropna()
    )

    m5["ema"] = m5["close"].ewm(span=ema_span, adjust=False).mean()
    m5["atr"] = atr_ewm(m5)
    return m5


def build_day_cache(df_a, df_b, rs_ema):
    """
    Cache:
    - 1m arrays
    - 5m completed ATR/EMA for each ticker
    - 1m-mapped completed 5m features
    - log ratio and ratio EMA/z-score proxy
    """
    out = {}

    a5 = make_5m(df_a, 8)
    b5 = make_5m(df_b, 8)

    # 1-minute ATR is available much earlier than 14 completed 5-minute bars.
    # This prevents the opening-range/retest logic from becoming a no-trade
    # strategy simply because the 5m ATR is not initialized yet.
    def make_1m_atr(df, n=20):
        pc = df["close"].shift(1)
        tr = pd.concat([
            df["high"] - df["low"],
            (df["high"] - pc).abs(),
            (df["low"] - pc).abs(),
        ], axis=1).max(axis=1)
        return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()

    atr1_a = make_1m_atr(df_a).to_numpy(float)
    atr1_b = make_1m_atr(df_b).to_numpy(float)

    # Relative strength: log(SOXL/SOXS) on aligned 1m closes.
    ca = df_a["close"].to_numpy(float)
    cb = df_b["close"].to_numpy(float)
    ratio = np.log(np.maximum(ca, 1e-12) / np.maximum(cb, 1e-12))
    ratio_s = pd.Series(ratio)
    ratio_ema = ratio_s.ewm(span=rs_ema, adjust=False).mean()
    ratio_dev = ratio_s - ratio_ema
    ratio_std = ratio_dev.rolling(60, min_periods=20).std()
    ratio_z = ratio_dev / ratio_std.replace(0, np.nan)

    # 5m alignment: map only completed right-labelled bars to 1m timestamps.
    for ticker, df1, m5 in (
        ("SOXL", df_a, a5),
        ("SOXS", df_b, b5),
    ):
        left = df1[["datetime"]].copy()
        left["_k"] = left["datetime"]
        right = m5.reset_index().rename(columns={"datetime": "_k"})
        mp = pd.merge_asof(
            left.sort_values("_k"),
            right[["_k", "ema", "atr"]].sort_values("_k"),
            on="_k",
            direction="backward",
            allow_exact_matches=True,
        )
        mp = mp.sort_index()
        out[ticker] = {
            "open": df1["open"].to_numpy(float),
            "high": df1["high"].to_numpy(float),
            "low": df1["low"].to_numpy(float),
            "close": df1["close"].to_numpy(float),
            "ema5": mp["ema"].to_numpy(float),
            "atr5": mp["atr"].to_numpy(float),
            "atr1": atr1_a if ticker == "SOXL" else atr1_b,
        }

    out["ratio"] = ratio
    out["ratio_ema"] = ratio_ema.to_numpy(float)
    out["ratio_z"] = ratio_z.to_numpy(float)
    return out


def simulate_days(days_data, params):
    cash = INITIAL_CAPITAL
    exits = []

    for day in days_data:
        a = days_data[day]["SOXL"]
        b = days_data[day]["SOXS"]

        or_n = params["or_min"]
        retest_bars = params["retest_bars"]
        tol_atr = params["retest_tol_atr"]
        rs_ema = params["rs_ema"]
        min_z = params["rs_min_z"]
        confirm_need = params["confirm"]
        trail_mult = params["trail_atr"]
        max_hold = params["max_hold"]

        # Opening range.
        orh_a, orl_a = np.max(a["high"][:or_n]), np.min(a["low"][:or_n])
        orh_b, orl_b = np.max(b["high"][:or_n]), np.min(b["low"][:or_n])

        pos = None
        entry_px = None
        entry_i = None
        peak = None
        trough = None
        pending = None

        # Breakout state: after breakout, wait for retest.
        broke_a_up = broke_b_dn = False
        break_i_a = break_i_b = -999
        confirm_side = None
        confirm_count = 0

        # One entry per direction/day prevents repeated flip churn.
        used_long = False
        used_short = False

        for i in range(or_n, 390):
            # Execute signal on next minute open.
            if pending is not None:
                ticker, side = pending
                d = a if ticker == "SOXL" else b
                px = float(d["open"][i])
                px *= (1 + FEE_SLIP) if side == 1 else (1 - FEE_SLIP)

                pos = (ticker, side)
                entry_px = px
                entry_i = i
                peak = px
                trough = px
                pending = None

                if side == 1:
                    used_long = True
                else:
                    used_short = True

            # Manage.
            if pos is not None:
                ticker, side = pos
                d = a if ticker == "SOXL" else b
                close = float(d["close"][i])
                peak = max(peak, float(d["high"][i]))
                trough = min(trough, float(d["low"][i]))

                atr = float(d["atr5"][i])
                reason = None
                held = i - entry_i

                if held >= 15 and np.isfinite(atr):
                    if side == 1:
                        trail = peak - trail_mult * atr
                        if close < trail:
                            reason = "TRAIL"
                    else:
                        trail = trough + trail_mult * atr
                        if close > trail:
                            reason = "TRAIL"

                if held >= max_hold:
                    reason = "MAX_HOLD"
                if i == 389:
                    reason = "EOD"

                if reason:
                    px = close
                    px *= (1 - FEE_SLIP) if side == 1 else (1 + FEE_SLIP)
                    ret = (px / entry_px - 1.0) * side
                    cash *= 1 + ret
                    exits.append(ret)

                    pos = None
                    entry_px = entry_i = None
                    peak = trough = None
                    confirm_side = None
                    confirm_count = 0

            if pos is not None:
                continue

            # Detect FIRST breakout and retain that breakout timestamp.
            # V3 accidentally reset break_i on every above-OR close, which
            # made (i - break_i) always 0 and produced zero trades.
            ca, cb = a["close"][i], b["close"][i]

            if (not broke_a_up) and ca > orh_a:
                broke_a_up = True
                break_i_a = i

            if (not broke_b_dn) and cb < orl_b:
                broke_b_dn = True
                break_i_b = i

            # Expire stale breakout/retest windows.
            if broke_a_up and (i - break_i_a) > retest_bars:
                broke_a_up = False
                break_i_a = -999

            if broke_b_dn and (i - break_i_b) > retest_bars:
                broke_b_dn = False
                break_i_b = -999

            candidates = []

            # Long retest of SOXL opening-range high.
            if broke_a_up and 1 <= i - break_i_a <= retest_bars and not used_long:
                atr = a["atr1"][i]
                if np.isfinite(atr):
                    tol = tol_atr * atr
                    # Retest: low comes back near/through OR high, close reclaims it.
                    if a["low"][i] <= orh_a + tol and ca > orh_a:
                        # Relative strength must support SOXL.
                        z = a["ratio_z"][i]
                        if np.isfinite(z) and z >= min_z:
                            score = ca - orh_a
                            candidates.append(("SOXL", 1, score))

            # Short retest of SOXS opening-range low.
            if broke_b_dn and 1 <= i - break_i_b <= retest_bars and not used_short:
                atr = b["atr1"][i]
                if np.isfinite(atr):
                    tol = tol_atr * atr
                    if b["high"][i] >= orl_b - tol and cb < orl_b:
                        z = a["ratio_z"][i]
                        if np.isfinite(z) and z <= -min_z:
                            score = orl_b - cb
                            candidates.append(("SOXS", -1, score))

            # Choose stronger candidate.
            desired = None
            if candidates:
                candidates.sort(key=lambda x: x[2], reverse=True)
                desired = candidates[0][:2]

            if desired is None:
                confirm_side = None
                confirm_count = 0
            else:
                if desired == confirm_side:
                    confirm_count += 1
                else:
                    confirm_side = desired
                    confirm_count = 1

                if confirm_count >= confirm_need:
                    pending = desired
                    confirm_side = None
                    confirm_count = 0

        # end day

    arr = np.asarray(exits, dtype=float)
    if len(arr):
        equity = INITIAL_CAPITAL * np.cumprod(1 + arr)
        peaks = np.maximum.accumulate(np.r_[INITIAL_CAPITAL, equity])
        mdd = float(np.min(equity / peaks[1:] - 1) * 100)
        wr = float(np.mean(arr > 0) * 100)
        streak = maxloss = 0
        for x in arr:
            if x <= 0:
                streak += 1
                maxloss = max(maxloss, streak)
            else:
                streak = 0
    else:
        mdd = wr = 0.0
        maxloss = 0

    return {
        "ret": (cash / INITIAL_CAPITAL - 1) * 100,
        "mdd": mdd,
        "trades": len(arr),
        "wr": wr,
        "maxloss": maxloss,
        "cap": cash,
    }


def param_grid():
    keys = list(GRID.keys())
    for values in itertools.product(*(GRID[k] for k in keys)):
        p = dict(zip(keys, values))
        # rs_ema is used in the cache, but the cache includes every requested rs_ema.
        yield p


def precompute(data, days):
    needed_rs = GRID["rs_ema"]
    cache = {}

    for n, day in enumerate(days, 1):
        for rs in needed_rs:
            c = build_day_cache(
                data[day]["SOXL"],
                data[day]["SOXS"],
                rs,
            )
            cache[(day, "SOXL", rs)] = c["SOXL"]
            cache[(day, "SOXS", rs)] = c["SOXS"]
            cache[(day, "ratio", rs)] = c["ratio"]
            cache[(day, "ratio_ema", rs)] = c["ratio_ema"]
            cache[(day, "ratio_z", rs)] = c["ratio_z"]
    return cache


def simulate_cached(day_list, data, cache, params):
    # Adapter for the hot loop. Build exactly the structure expected by
    # simulate_days(): patched[day]["SOXL"/"SOXS"].
    patched = {}
    rs = params["rs_ema"]

    for day in day_list:
        ratio_z = cache[(day, "ratio_z", rs)]

        patched[day] = {
            "SOXL": {
                **cache[(day, "SOXL", rs)],
                "ratio_z": ratio_z,
            },
            "SOXS": {
                **cache[(day, "SOXS", rs)],
                "ratio_z": ratio_z,
            },
        }

    return simulate_days(patched, params)


def choose(train_days, data, cache):
    rows = []
    best = None

    for p in param_grid():
        r = simulate_cached(train_days, data, cache, p)

        row = {
            **p,
            "ret": r["ret"],
            "mdd": r["mdd"],
            "trades": r["trades"],
            "wr": r["wr"],
            "maxloss": r["maxloss"],
        }
        rows.append(row)

        eligible = r["trades"] >= 15
        score = (1 if eligible else 0, r["ret"], r["mdd"])
        if best is None or score > best[0]:
            best = (score, p, r)

    return best[1], best[2], pd.DataFrame(rows).sort_values(
        ["ret", "mdd", "trades"],
        ascending=[False, False, False]
    ).reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="/mnt/data/USA_100D_REGULAR_SESSION_CLEAN_20260916.zip")
    ap.add_argument("--out", default="usa_opening_drive_v4_result")
    args = ap.parse_args()

    days, data, rejected = load_days(Path(args.data))

    print("=" * 92)
    print("🚀 USA OPENING DRIVE V4 - TRUE WALK-FORWARD")
    print("=" * 92)
    print(f"✅ 공통 유효일={len(days)}")
    print(f"⚠️ 제외 파일 SOXL={rejected['SOXL']}, SOXS={rejected['SOXS']}")
    print("⚡ 5분 지표/상대강도는 사전 계산합니다.")

    if len(days) < 76:
        raise RuntimeError(f"유효 공통일이 너무 적습니다: {len(days)}")

    folds = [
        (days[:46], days[46:61], "WF1"),
        (days[:61], days[61:76], "WF2"),
        (days[:76], days[76:], "WF3"),
    ]

    needed = sorted(set(sum((tr + oo for tr, oo, _ in folds), [])))
    cache = precompute(data, needed)
    print(f"✅ 캐시 준비 완료: {len(needed)}일 × {len(GRID['rs_ema'])} RS EMA")

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    results = []
    chosen = []

    for train, oos, label in folds:
        print(f"\n🔬 {label}: TRAIN {train[0]}~{train[-1]} / OOS {oos[0]}~{oos[-1]}")
        p, tr, rank = choose(train, data, cache)
        oo = simulate_cached(oos, data, cache, p)

        print("🏆", tuple(p.values()))
        print("   TRAIN", tr)
        print("   OOS  ", oo)

        results.append({
            "window": label,
            "train_start": train[0],
            "train_end": train[-1],
            "oos_start": oos[0],
            "oos_end": oos[-1],
            **p,
            "train_ret": tr["ret"],
            "train_mdd": tr["mdd"],
            "train_trades": tr["trades"],
            "train_wr": tr["wr"],
            "train_maxloss": tr["maxloss"],
            "oos_ret": oo["ret"],
            "oos_mdd": oo["mdd"],
            "oos_trades": oo["trades"],
            "oos_wr": oo["wr"],
            "oos_maxloss": oo["maxloss"],
        })
        chosen.append(tuple(p.values()))
        rank.to_csv(outdir / f"{label}_train_ranking.csv", index=False)

    summary = pd.DataFrame(results)
    summary.to_csv(outdir / "walkforward_summary.csv", index=False)

    compound = float(np.prod(1 + summary["oos_ret"].to_numpy() / 100) - 1)
    positive = int((summary["oos_ret"] > 0).sum())
    trades = int(summary["oos_trades"].sum())

    print("\n" + summary.to_string(index=False))
    print(f"\n합성 OOS 수익률={compound * 100:.2f}% / 양수={positive}/3 / 거래={trades}")
    print("\n선택 파라미터 빈도:")
    print(pd.Series(Counter(chosen)).to_string())
    print(f"\n판정(V4) = {'PASS' if compound > 0 and positive >= 2 else 'FAIL'}")
    print(f"✅ 결과 저장: {outdir.resolve()}")


if __name__ == "__main__":
    main()
