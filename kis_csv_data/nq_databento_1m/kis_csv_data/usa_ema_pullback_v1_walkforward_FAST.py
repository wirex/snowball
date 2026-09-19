#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA EMA PULLBACK V1 - TRUE WALK-FORWARD (FAST)

Structural change:
- Previous approaches focused on breakouts, ratio extremes, or broad regime filters.
- This strategy trades a 5-minute trend AFTER a pullback toward the trend EMA.
- It avoids first-breakout chasing.
- It does not require a fixed "trend/sideways" regime classifier.
- One position at a time.
- Completed 5-minute bars only for 5m features.
- Signal at 1m close, entry next 1m open.
- Force flat at session end.
"""

import argparse
import io
import itertools
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

INITIAL_CAPITAL = 10_000_000.0
FEE_SLIP = 0.00025
TZ = "America/New_York"

# Compact grid: enough variation to test mechanics without enormous search.
GRID = {
    "ema_fast": [6, 8, 10],
    "ema_slow": [18, 24, 30],
    "pullback_atr": [0.15, 0.25, 0.40],
    "resume_atr": [0.05, 0.10, 0.20],
    "slope_min": [0.02, 0.05],
    "confirm": [1, 2],
    "trail_atr": [1.5, 2.0],
    "min_hold": [5, 10],
    "max_hold": [60, 120],
}


def read_csv_bytes(raw: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw))
    df.columns = [str(c).strip().lower() for c in df.columns]

    aliases = {
        "date": "datetime",
        "time": "datetime",
        "timestamp": "datetime",
        "open_price": "open",
    }
    df = df.rename(columns={c: aliases[c] for c in df.columns if c in aliases})

    need = ["datetime", "open", "high", "low", "close"]
    missing = [c for c in need if c not in df.columns]
    if missing:
        raise ValueError(f"missing columns={missing}; columns={df.columns.tolist()}")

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


def atr_5m(df5: pd.DataFrame, n=14) -> pd.Series:
    pc = df5["close"].shift(1)
    tr = pd.concat(
        [
            df5["high"] - df5["low"],
            (df5["high"] - pc).abs(),
            (df5["low"] - pc).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def make_features(df: pd.DataFrame, ema_fast: int, ema_slow: int):
    """
    5m features are right-labeled, so 09:34 timestamp represents the
    completed 09:30-09:34 five-minute bar.
    """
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

    m5["ema_fast"] = m5["close"].ewm(span=ema_fast, adjust=False).mean()
    m5["ema_slow"] = m5["close"].ewm(span=ema_slow, adjust=False).mean()
    m5["atr"] = atr_5m(m5)

    # Normalized EMA slope measured over one completed 5m bar.
    m5["slope_norm"] = (
        (m5["ema_fast"] - m5["ema_fast"].shift(1)) /
        m5["atr"].replace(0, np.nan)
    )

    left = df[["datetime"]].copy()
    left["_k"] = left["datetime"]
    right = m5.reset_index().rename(columns={"datetime": "_k"})

    mp = pd.merge_asof(
        left.sort_values("_k"),
        right[["_k", "ema_fast", "ema_slow", "atr", "slope_norm"]].sort_values("_k"),
        on="_k",
        direction="backward",
        allow_exact_matches=True,
    ).sort_index()

    return {
        "open": df["open"].to_numpy(float),
        "high": df["high"].to_numpy(float),
        "low": df["low"].to_numpy(float),
        "close": df["close"].to_numpy(float),
        "ema_fast": mp["ema_fast"].to_numpy(float),
        "ema_slow": mp["ema_slow"].to_numpy(float),
        "atr": mp["atr"].to_numpy(float),
        "slope": mp["slope_norm"].to_numpy(float),
    }


def build_cache(data, days):
    cache = {}
    pairs = sorted(set(itertools.product(GRID["ema_fast"], GRID["ema_slow"])))
    pairs = [(f, s) for f, s in pairs if f < s]

    for day in days:
        cache[day] = {}
        for ticker in ("SOXL", "SOXS"):
            cache[day][ticker] = {}
            df = data[day][ticker]
            for ef, es in pairs:
                cache[day][ticker][(ef, es)] = make_features(df, ef, es)
    return cache


def simulate(day_list, cache, params):
    cash = INITIAL_CAPITAL
    trade_rets = []

    ef = params["ema_fast"]
    es = params["ema_slow"]
    pb_atr = params["pullback_atr"]
    resume_atr = params["resume_atr"]
    slope_min = params["slope_min"]
    confirm_need = params["confirm"]
    trail_mult = params["trail_atr"]
    min_hold = params["min_hold"]
    max_hold = params["max_hold"]

    for day in day_list:
        a = cache[day]["SOXL"][(ef, es)]
        b = cache[day]["SOXS"][(ef, es)]

        pos_ticker = None
        side = 0
        entry_px = None
        entry_i = None
        peak = None
        trough = None
        pending = None

        # Pullback setup states:
        # bullish setup = fast EMA > slow EMA and price has pulled down
        # toward fast EMA, then recovers above it.
        setup = 0
        sig_count = 0

        for i in range(1, 390):
            if pending is not None:
                ticker, side_exec = pending
                d = a if ticker == "SOXL" else b
                px = float(d["open"][i])
                px *= (1 + FEE_SLIP) if side_exec == 1 else (1 - FEE_SLIP)

                pos_ticker = ticker
                side = side_exec
                entry_px = px
                entry_i = i
                peak = px
                trough = px
                pending = None

            if pos_ticker is not None:
                d = a if pos_ticker == "SOXL" else b
                high = float(d["high"][i])
                low = float(d["low"][i])
                close = float(d["close"][i])

                peak = max(peak, high)
                trough = min(trough, low)

                emaf = float(d["ema_fast"][i])
                emas = float(d["ema_slow"][i])
                atr = float(d["atr"][i])
                held = i - entry_i
                reason = None

                if held >= min_hold and np.isfinite(atr):
                    if side == 1:
                        trail = peak - trail_mult * atr
                        if close < trail:
                            reason = "TRAIL"
                        elif np.isfinite(emaf) and np.isfinite(emas) and close < emas:
                            reason = "TREND_FAIL"
                    else:
                        trail = trough + trail_mult * atr
                        if close > trail:
                            reason = "TRAIL"
                        elif np.isfinite(emaf) and np.isfinite(emas) and close > emas:
                            reason = "TREND_FAIL"

                if held >= max_hold:
                    reason = "MAX_HOLD"
                if i == 389:
                    reason = "EOD"

                if reason:
                    px = close
                    px *= (1 - FEE_SLIP) if side == 1 else (1 + FEE_SLIP)
                    r = (px / entry_px - 1.0) * side
                    cash *= (1 + r)
                    trade_rets.append(r)

                    pos_ticker = None
                    side = 0
                    entry_px = None
                    entry_i = None
                    peak = None
                    trough = None
                    setup = 0
                    sig_count = 0

            if pos_ticker is not None:
                continue

            # Evaluate both ETFs and select the stronger completed pullback.
            candidates = []

            for ticker, d in (("SOXL", a), ("SOXS", b)):
                close = float(d["close"][i])
                high = float(d["high"][i])
                low = float(d["low"][i])
                emaf = float(d["ema_fast"][i])
                emas = float(d["ema_slow"][i])
                atr = float(d["atr"][i])
                slope = float(d["slope"][i])

                if not all(np.isfinite(x) for x in [close, high, low, emaf, emas, atr, slope]):
                    continue

                # Bullish pullback continuation.
                if ticker == "SOXL":
                    if emaf <= emas or slope < slope_min:
                        continue

                    # Pullback touches/approaches fast EMA without completely
                    # destroying the slow trend.
                    pullback = (emaf - low) / atr
                    recovery = (close - emaf) / atr

                    if pullback >= -0.10 and pullback <= pb_atr and recovery >= resume_atr:
                        strength = recovery + max(0.0, pb_atr - pullback)
                        candidates.append((ticker, 1, strength))

                # Bearish pullback continuation.
                else:
                    if emaf >= emas or slope > -slope_min:
                        continue

                    pullback = (high - emaf) / atr
                    recovery = (emaf - close) / atr

                    if pullback >= -0.10 and pullback <= pb_atr and recovery >= resume_atr:
                        strength = recovery + max(0.0, pb_atr - pullback)
                        candidates.append((ticker, -1, strength))

            if not candidates:
                setup = 0
                sig_count = 0
                continue

            candidates.sort(key=lambda x: x[2], reverse=True)
            desired = candidates[0][:2]

            if desired == setup:
                sig_count += 1
            else:
                setup = desired
                sig_count = 1

            if sig_count >= confirm_need:
                pending = desired
                setup = 0
                sig_count = 0

        # i==389 closes any open position.

    arr = np.asarray(trade_rets, dtype=float)
    if len(arr):
        equity = INITIAL_CAPITAL * np.cumprod(1 + arr)
        peaks = np.maximum.accumulate(np.r_[INITIAL_CAPITAL, equity])
        mdd = float(np.min(equity / peaks[1:] - 1) * 100)
        wr = float(np.mean(arr > 0) * 100)

        streak = 0
        maxloss = 0
        for r in arr:
            if r <= 0:
                streak += 1
                maxloss = max(maxloss, streak)
            else:
                streak = 0
    else:
        mdd = 0.0
        wr = 0.0
        maxloss = 0

    return {
        "ret": (cash / INITIAL_CAPITAL - 1) * 100,
        "mdd": mdd,
        "trades": int(len(arr)),
        "wr": wr,
        "maxloss": int(maxloss),
        "cap": float(cash),
    }


def param_grid():
    keys = list(GRID)
    for vals in itertools.product(*(GRID[k] for k in keys)):
        yield dict(zip(keys, vals))


def choose(train_days, cache):
    rows = []
    best = None

    for p in param_grid():
        # Skip logically weak configurations.
        if p["ema_fast"] >= p["ema_slow"]:
            continue
        if p["resume_atr"] > p["pullback_atr"]:
            continue

        r = simulate(train_days, cache, p)
        row = {**p, **r}
        rows.append(row)

        eligible = r["trades"] >= 15
        score = (1 if eligible else 0, r["ret"], r["mdd"])

        if best is None or score > best[0]:
            best = (score, p, r)

    rank = (
        pd.DataFrame(rows)
        .sort_values(["ret", "mdd", "trades"], ascending=[False, False, False])
        .reset_index(drop=True)
    )
    return best[1], best[2], rank


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--data",
        default="/mnt/data/USA_100D_REGULAR_SESSION_CLEAN_20260916.zip",
    )
    ap.add_argument(
        "--out",
        default="usa_ema_pullback_v1_result",
    )
    args = ap.parse_args()

    days, data, rejected = load_days(Path(args.data))

    print("=" * 96)
    print("🚀 USA EMA PULLBACK V1 - TRUE WALK-FORWARD")
    print("=" * 96)
    print(f"✅ 공통 유효일={len(days)}")
    print(f"⚠️ 제외 파일 SOXL={rejected['SOXL']}, SOXS={rejected['SOXS']}")
    print("⚡ 완료된 5분봉 EMA/ATR을 사전 계산합니다.")

    if len(days) < 76:
        raise RuntimeError(f"유효 공통일이 너무 적습니다: {len(days)}")

    folds = [
        (days[:46], days[46:61], "WF1"),
        (days[:61], days[61:76], "WF2"),
        (days[:76], days[76:], "WF3"),
    ]

    needed = sorted(set(sum((tr + oo for tr, oo, _ in folds), [])))
    cache = build_cache(data, needed)
    print(f"✅ 캐시 준비 완료: {len(cache)}일")

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    results = []
    chosen = []

    for train, oos, label in folds:
        print(f"\n🔬 {label}: TRAIN {train[0]}~{train[-1]} / OOS {oos[0]}~{oos[-1]}")
        p, tr, rank = choose(train, cache)
        oo = simulate(oos, cache, p)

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

    passed = compound > 0 and positive >= 2
    print(f"\n판정(V1) = {'PASS' if passed else 'FAIL'}")
    print(f"✅ 결과 저장: {outdir.resolve()}")


if __name__ == "__main__":
    main()
