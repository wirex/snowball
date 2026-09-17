#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA OPENING DRIVE V2 - TRUE WALK-FORWARD (FAST)
------------------------------------------------
V1 was effectively hanging because every 1-minute bar repeatedly filtered
the full 5-minute DataFrame. V2 precomputes all requested 5-minute EMA/ATR
features once per day and maps them to 1-minute bars.

Rules:
- Regular session only, exactly 390 bars per ticker/day.
- Only completed 5-minute bars are used.
- Opening range is formed from the first OR minutes.
- Signal is evaluated at the current 1-minute CLOSE.
- Entry is executed at the NEXT 1-minute OPEN.
- One position at a time: SOXL or SOXS.
- TRUE WALK-FORWARD; OOS windows do not overlap.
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

GRID = {
    "or_min": [15, 30],
    "ema_fast": [6, 8],
    "ema_slow": [18, 24],
    "break_atr": [0.10, 0.20],
    "confirm": [1, 2],
    "trail_atr": [1.5, 2.0],
    "min_hold": [10, 20],
}


def read_csv_bytes(data: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(data))
    df.columns = [str(c).strip().lower() for c in df.columns]

    rename = {}
    aliases = {
        "date": "datetime",
        "time": "datetime",
        "timestamp": "datetime",
        "open_price": "open",
    }
    for c in df.columns:
        if c in aliases:
            rename[c] = aliases[c]
        elif c in ("datetime", "open", "high", "low", "close"):
            rename[c] = c
    df = df.rename(columns=rename)

    need = ["datetime", "open", "high", "low", "close"]
    missing = [c for c in need if c not in df.columns]
    if missing:
        raise ValueError(f"missing columns={missing}, got={df.columns.tolist()}")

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
    df = df[(mins >= 9 * 60 + 30) & (mins <= 15 * 60 + 59)].reset_index(drop=True)
    return df


def load_days(data_path: Path):
    blobs = {}

    if data_path.is_file() and data_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(data_path, "r") as z:
            for name in z.namelist():
                base = Path(name).name
                if base.startswith("USA_SOXL_") or base.startswith("USA_SOXS_"):
                    blobs[base] = z.read(name)

    elif data_path.is_dir():
        for p in sorted(data_path.glob("USA_SOXL_*.csv")):
            blobs[p.name] = p.read_bytes()
        for p in sorted(data_path.glob("USA_SOXS_*.csv")):
            blobs[p.name] = p.read_bytes()
    else:
        raise FileNotFoundError(f"data path not found: {data_path}")

    by_day = {"SOXL": {}, "SOXS": {}}

    for name, raw in blobs.items():
        ticker = "SOXL" if "USA_SOXL_" in name else "SOXS"
        df = read_csv_bytes(raw)
        if len(df) != 390:
            continue
        day = str(df["datetime"].dt.date.iloc[0])
        by_day[ticker][day] = df

    common = sorted(set(by_day["SOXL"]).intersection(by_day["SOXS"]))
    data = {
        d: {"SOXL": by_day["SOXL"][d], "SOXS": by_day["SOXS"][d]}
        for d in common
    }
    return common, data


def compute_5m(df: pd.DataFrame, ema_fast: int, ema_slow: int, atr_n: int = 14):
    """
    Construct true 5-minute bars from 390 one-minute regular-session bars.
    First bar = 09:30:00~09:34:59, timestamped 09:34:00.
    """
    x = df.set_index("datetime")[["open", "high", "low", "close"]]

    df5 = (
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

    pc = df5["close"].shift(1)
    tr = pd.concat(
        [
            df5["high"] - df5["low"],
            (df5["high"] - pc).abs(),
            (df5["low"] - pc).abs(),
        ],
        axis=1,
    ).max(axis=1)

    atr = tr.ewm(alpha=1 / atr_n, adjust=False, min_periods=atr_n).mean()
    ef = df5["close"].ewm(span=ema_fast, adjust=False).mean()
    es = df5["close"].ewm(span=ema_slow, adjust=False).mean()

    feat5 = pd.DataFrame({"ema_fast": ef, "ema_slow": es, "atr": atr})

    # Map last COMPLETED 5m feature to each 1m bar.
    # At 09:34 the 09:30~09:34 5m bar is complete.
    one = df[["datetime"]].copy()
    one["_k"] = one["datetime"]
    right = feat5.reset_index().rename(columns={"datetime": "_k"})
    mapped = pd.merge_asof(
        one.sort_values("_k"),
        right[["_k", "ema_fast", "ema_slow", "atr"]].sort_values("_k"),
        on="_k",
        direction="backward",
        allow_exact_matches=True,
    )
    mapped = mapped.sort_index()
    return mapped[["ema_fast", "ema_slow", "atr"]].reset_index(drop=True)


def prepare_cache(data, day_list):
    ema_pairs = sorted(
        set(itertools.product(GRID["ema_fast"], GRID["ema_slow"]))
    )

    cache = {}
    for day in day_list:
        cache[day] = {}
        for ticker in ("SOXL", "SOXS"):
            df = data[day][ticker].reset_index(drop=True)
            close = df["close"].to_numpy(dtype=np.float64)
            high = df["high"].to_numpy(dtype=np.float64)
            low = df["low"].to_numpy(dtype=np.float64)
            open_ = df["open"].to_numpy(dtype=np.float64)

            feat = {}
            for ef, es in ema_pairs:
                f = compute_5m(df, ef, es)
                feat[(ef, es)] = {
                    "ema_fast": f["ema_fast"].to_numpy(dtype=np.float64),
                    "ema_slow": f["ema_slow"].to_numpy(dtype=np.float64),
                    "atr": f["atr"].to_numpy(dtype=np.float64),
                }

            cache[day, ticker] = {
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "feat": feat,
            }
    return cache


def simulate_days(day_list, cache, params):
    cash = INITIAL_CAPITAL
    exits = []

    for day in day_list:
        a = cache[(day, "SOXL")]
        b = cache[(day, "SOXS")]

        or_n = params["or_min"]
        ef, es = params["ema_fast"], params["ema_slow"]
        break_atr = params["break_atr"]
        confirm_need = params["confirm"]
        trail_atr = params["trail_atr"]
        min_hold = params["min_hold"]

        fa = a["feat"][(ef, es)]
        fb = b["feat"][(ef, es)]

        orh_a = float(np.max(a["high"][:or_n]))
        orl_a = float(np.min(a["low"][:or_n]))
        orh_b = float(np.max(b["high"][:or_n]))
        orl_b = float(np.min(b["low"][:or_n]))

        pos_ticker = None
        pos_side = 0
        entry_px = None
        entry_i = None
        peak = None
        trough = None

        pending = None
        desired_prev = None
        confirm_count = 0

        for i in range(or_n, 390):
            # 1) Execute pending order at NEXT 1m OPEN.
            if pending is not None:
                ticker, side = pending
                d = a if ticker == "SOXL" else b
                px = float(d["open"][i])

                # Entry slippage/fee.
                if side == 1:
                    px *= (1 + FEE_SLIP)
                else:
                    px *= (1 - FEE_SLIP)

                pos_ticker = ticker
                pos_side = side
                entry_px = px
                entry_i = i
                peak = px
                trough = px
                pending = None

            # 2) Manage current position.
            if pos_ticker is not None:
                d = a if pos_ticker == "SOXL" else b
                f = fa if pos_ticker == "SOXL" else fb

                hi = float(d["high"][i])
                lo = float(d["low"][i])
                close = float(d["close"][i])

                peak = max(peak, hi)
                trough = min(trough, lo)

                atrv = float(f["atr"][i])
                efv = float(f["ema_fast"][i])
                esv = float(f["ema_slow"][i])

                reason = None
                if i - entry_i >= min_hold:
                    if np.isfinite(atrv):
                        if pos_side == 1:
                            trail = peak - trail_atr * atrv
                            if close < trail:
                                reason = "TRAIL"
                            elif np.isfinite(efv) and np.isfinite(esv) and close < esv and efv < esv:
                                reason = "TREND_FLIP"
                        else:
                            trail = trough + trail_atr * atrv
                            if close > trail:
                                reason = "TRAIL"
                            elif np.isfinite(efv) and np.isfinite(esv) and close > esv and efv > esv:
                                reason = "TREND_FLIP"

                if i == 389:
                    reason = "EOD"

                if reason:
                    px = close
                    # Exit slippage/fee.
                    if pos_side == 1:
                        px *= (1 - FEE_SLIP)
                    else:
                        px *= (1 + FEE_SLIP)

                    ret = (px / entry_px - 1.0) * pos_side
                    cash *= 1.0 + ret
                    exits.append(ret)

                    pos_ticker = None
                    pos_side = 0
                    entry_px = None
                    entry_i = None
                    peak = None
                    trough = None
                    desired_prev = None
                    confirm_count = 0

            # 3) New entry signal only while flat.
            if pos_ticker is not None:
                continue

            candidates = []

            # SOXL bullish breakout
            atr_a = float(fa["atr"][i])
            efa = float(fa["ema_fast"][i])
            esa = float(fa["ema_slow"][i])
            ca = float(a["close"][i])

            if np.isfinite(atr_a) and ca > orh_a + break_atr * atr_a:
                if np.isfinite(efa) and np.isfinite(esa) and efa > esa:
                    candidates.append(("SOXL", 1, ca - orh_a))

            # SOXS bearish breakout
            atr_b = float(fb["atr"][i])
            efb = float(fb["ema_fast"][i])
            esb = float(fb["ema_slow"][i])
            cb = float(b["close"][i])

            if np.isfinite(atr_b) and cb < orl_b - break_atr * atr_b:
                if np.isfinite(efb) and np.isfinite(esb) and efb < esb:
                    candidates.append(("SOXS", -1, orl_b - cb))

            desired = None
            if candidates:
                candidates.sort(key=lambda x: x[2], reverse=True)
                desired = candidates[0][:2]

            if desired is None:
                desired_prev = None
                confirm_count = 0
            else:
                if desired == desired_prev:
                    confirm_count += 1
                else:
                    desired_prev = desired
                    confirm_count = 1

                if confirm_count >= confirm_need:
                    pending = desired
                    desired_prev = None
                    confirm_count = 0

    ret_pct = (cash / INITIAL_CAPITAL - 1.0) * 100.0

    # Trade-level metrics.
    arr = np.asarray(exits, dtype=float)
    if len(arr):
        equity = INITIAL_CAPITAL * np.cumprod(1.0 + arr)
        peaks = np.maximum.accumulate(np.r_[INITIAL_CAPITAL, equity])
        mdd_pct = float(np.min(equity / peaks[1:] - 1.0) * 100.0)
        wr = float(np.mean(arr > 0) * 100.0)

        maxloss = 0
        streak = 0
        for r in arr:
            if r <= 0:
                streak += 1
                maxloss = max(maxloss, streak)
            else:
                streak = 0
    else:
        mdd_pct = 0.0
        wr = 0.0
        maxloss = 0

    return {
        "ret": ret_pct,
        "mdd": mdd_pct,
        "trades": int(len(arr)),
        "wr": wr,
        "maxloss": int(maxloss),
        "cap": float(cash),
    }


def param_grid():
    keys = list(GRID.keys())
    for vals in itertools.product(*(GRID[k] for k in keys)):
        yield dict(zip(keys, vals))


def choose(train_days, cache, label):
    rows = []
    best = None

    for idx, p in enumerate(param_grid(), start=1):
        r = simulate_days(train_days, cache, p)
        rows.append({
            **p,
            "ret": r["ret"],
            "mdd": r["mdd"],
            "trades": r["trades"],
            "wr": r["wr"],
            "maxloss": r["maxloss"],
        })

        # Minimum activity constraint reduces "winner by doing almost nothing".
        eligible = r["trades"] >= 15

        score = (
            1 if eligible else 0,
            r["ret"],
            r["mdd"],
        )
        if best is None or score > best[0]:
            best = (score, p, r)

    rank = pd.DataFrame(rows).sort_values(
        ["ret", "mdd", "trades"],
        ascending=[False, False, False],
    ).reset_index(drop=True)

    return best[1], best[2], rank


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--data",
        default="/mnt/data/USA_100D_REGULAR_SESSION_CLEAN_20260916.zip",
    )
    ap.add_argument(
        "--out",
        default="usa_opening_drive_v2_result",
    )
    args = ap.parse_args()

    days, raw_data = load_days(Path(args.data))

    print("=" * 88)
    print("🚀 USA OPENING DRIVE V2 - TRUE WALK-FORWARD (FAST)")
    print("=" * 88)
    print(f"✅ 공통 유효일={len(days)}")
    print("⚡ 5분봉 지표를 사전 계산합니다. V1의 반복 DataFrame 검색을 제거했습니다.")

    if len(days) < 76:
        raise RuntimeError(f"유효 공통일이 너무 적습니다: {len(days)}")

    # TRUE non-overlapping OOS windows: 46 / 15 / remainder.
    folds = [
        (days[:46], days[46:61], "WF1"),
        (days[:61], days[61:76], "WF2"),
        (days[:76], days[76:], "WF3"),
    ]

    needed_days = sorted(set(sum((tr + oo for tr, oo, _ in folds), [])))
    cache = prepare_cache(raw_data, needed_days)
    print(f"✅ 캐시 준비 완료: {len(cache)} day/ticker entries")

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    rows = []
    chosen = []

    for train, oos, label in folds:
        print(f"\n🔬 {label}: TRAIN {train[0]}~{train[-1]} / OOS {oos[0]}~{oos[-1]}")
        p, tr, rank = choose(train, cache, label)
        oo = simulate_days(oos, cache, p)

        print("🏆", tuple(p.values()), "TRAIN", tr, "OOS", oo)

        rows.append({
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

    summary = pd.DataFrame(rows)
    summary.to_csv(outdir / "walkforward_summary.csv", index=False)

    compound_oos = float(np.prod(1.0 + summary["oos_ret"].to_numpy() / 100.0) - 1.0)
    positive = int((summary["oos_ret"] > 0).sum())
    trades = int(summary["oos_trades"].sum())

    print("\n" + summary.to_string(index=False))
    print(f"\n합성 OOS 수익률={compound_oos * 100:.2f}% / 양수={positive}/3 / 거래={trades}")

    print("\n선택 파라미터 빈도:")
    print(pd.Series(Counter(chosen)).to_string())

    passed = compound_oos > 0 and positive >= 2
    print(f"\n판정(V2) = {'PASS' if passed else 'FAIL'}")
    print(f"✅ 결과 저장: {outdir.resolve()}")


if __name__ == "__main__":
    main()
