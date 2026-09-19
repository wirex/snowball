#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA PAIR MEAN-REVERSION V1 - TRUE WALK-FORWARD (FAST)

Structural change after repeated trend/breakout OOS failures:
- Do NOT predict a persistent trend.
- Trade only when SOXL/SOXS intraday ratio becomes statistically extreme
  and starts reverting.
- Use completed 5-minute bars only for the signal.
- Execute at the next 1-minute open.
- One position at a time.
- Force flat at session end.
- TRUE walk-forward with non-overlapping OOS windows.

Research/backtest only. Not live trading code.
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

GRID = {
    "lookback5": [24, 36, 48, 72],
    "entry_z": [1.0, 1.5, 2.0],
    "exit_z": [0.2, 0.5, 0.8],
    "confirm": [1, 2],
    "stop_z": [2.5, 3.0],
    "max_hold": [30, 60, 120],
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
    miss = [c for c in need if c not in df.columns]
    if miss:
        raise ValueError(f"missing={miss}; columns={df.columns.tolist()}")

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
        t = "SOXL" if "USA_SOXL_" in name else "SOXS"
        df = read_csv_bytes(raw)
        if len(df) != 390:
            rejected[t] += 1
            continue
        day = str(df["datetime"].dt.date.iloc[0])
        by[t][day] = df

    common = sorted(set(by["SOXL"]) & set(by["SOXS"]))
    data = {d: {"SOXL": by["SOXL"][d], "SOXS": by["SOXS"][d]} for d in common}
    return common, data, rejected


def completed_5m_close(df: pd.DataFrame) -> pd.Series:
    x = df.set_index("datetime")["close"]
    return x.resample(
        "5min",
        origin="start_day",
        offset="30min",
        label="right",
        closed="right",
    ).last().dropna()


def build_day_cache(df_a, df_b):
    """
    Create 5m ratio-z and map ONLY completed 5m values back to 1m bars.
    Also keep 1m arrays for execution.
    """
    c5a = completed_5m_close(df_a)
    c5b = completed_5m_close(df_b)

    pair = pd.concat([c5a.rename("soxl"), c5b.rename("soxs")], axis=1).dropna()
    pair["log_ratio"] = np.log(np.maximum(pair["soxl"], 1e-12) /
                               np.maximum(pair["soxs"], 1e-12))

    # Cache every requested lookback.
    out = {
        "SOXL": {
            "open": df_a["open"].to_numpy(float),
            "high": df_a["high"].to_numpy(float),
            "low": df_a["low"].to_numpy(float),
            "close": df_a["close"].to_numpy(float),
        },
        "SOXS": {
            "open": df_b["open"].to_numpy(float),
            "high": df_b["high"].to_numpy(float),
            "low": df_b["low"].to_numpy(float),
            "close": df_b["close"].to_numpy(float),
        },
    }

    # Convert each 5m timestamp to features.
    for lookback in GRID["lookback5"]:
        mean = pair["log_ratio"].rolling(lookback, min_periods=lookback).mean()
        std = pair["log_ratio"].rolling(lookback, min_periods=lookback).std(ddof=0)
        z = (pair["log_ratio"] - mean) / std.replace(0, np.nan)
        z_delta = z.diff()

        feat5 = pd.DataFrame({"z": z, "dz": z_delta}).dropna(subset=["z"])
        left = df_a[["datetime"]].copy()
        left["_k"] = left["datetime"]
        right = feat5.reset_index().rename(columns={"datetime": "_k"})
        mp = pd.merge_asof(
            left.sort_values("_k"),
            right[["_k", "z", "dz"]].sort_values("_k"),
            on="_k",
            direction="backward",
            allow_exact_matches=True,
        ).sort_index()

        out[("z", lookback)] = mp["z"].to_numpy(float)
        out[("dz", lookback)] = mp["dz"].to_numpy(float)

    return out


def simulate(day_list, cache, params):
    cash = INITIAL_CAPITAL
    trade_rets = []

    lb = params["lookback5"]
    entry_z = params["entry_z"]
    exit_z = params["exit_z"]
    confirm_need = params["confirm"]
    stop_z = params["stop_z"]
    max_hold = params["max_hold"]

    for day in day_list:
        a = cache[day]["SOXL"]
        b = cache[day]["SOXS"]
        z = cache[day][("z", lb)]
        dz = cache[day][("dz", lb)]

        pos_side = 0
        entry_ticker = None
        entry_px = None
        entry_i = None
        pending = None
        pending_side = 0
        sig_side = 0
        sig_count = 0

        for i in range(1, 390):
            # Execute confirmed signal on next 1m OPEN.
            if pending is not None:
                ticker = pending
                side = pending_side
                d = a if ticker == "SOXL" else b
                px = float(d["open"][i])
                px *= (1 + FEE_SLIP) if side == 1 else (1 - FEE_SLIP)

                pos_side = side
                entry_ticker = ticker
                entry_px = px
                entry_i = i
                pending = None
                pending_side = 0

            # Manage open position.
            if entry_ticker is not None:
                d = a if entry_ticker == "SOXL" else b
                zz = float(z[i])
                held = i - entry_i
                close = float(d["close"][i])
                reason = None

                if np.isfinite(zz):
                    if held >= 1:
                        # Mean reversion target.
                        if pos_side == 1 and zz >= exit_z:
                            reason = "MEAN_REVERT"
                        elif pos_side == -1 and zz <= -exit_z:
                            reason = "MEAN_REVERT"

                        # Adverse extension stop.
                        if pos_side == 1 and zz <= -stop_z:
                            reason = "Z_STOP"
                        elif pos_side == -1 and zz >= stop_z:
                            reason = "Z_STOP"

                if held >= max_hold:
                    reason = "MAX_HOLD"
                if i == 389:
                    reason = "EOD"

                if reason:
                    px = close
                    px *= (1 - FEE_SLIP) if pos_side == 1 else (1 + FEE_SLIP)
                    r = (px / entry_px - 1.0) * pos_side
                    cash *= (1 + r)
                    trade_rets.append(r)

                    entry_ticker = None
                    entry_px = None
                    entry_i = None
                    pos_side = 0
                    sig_side = 0
                    sig_count = 0

            if entry_ticker is not None:
                continue

            # Need a valid completed 5m z-score.
            zz = float(z[i])
            dd = float(dz[i])
            if not np.isfinite(zz) or not np.isfinite(dd):
                sig_side = 0
                sig_count = 0
                continue

            desired = 0

            # z < 0 means SOXL/SOXS ratio is depressed -> fade via SOXL.
            # z > 0 means ratio is rich -> fade via SOXS.
            if zz <= -entry_z and dd > 0:
                desired = 1
            elif zz >= entry_z and dd < 0:
                desired = -1

            if desired == 0:
                sig_side = 0
                sig_count = 0
            else:
                if desired == sig_side:
                    sig_count += 1
                else:
                    sig_side = desired
                    sig_count = 1

                if sig_count >= confirm_need:
                    pending = "SOXL" if desired == 1 else "SOXS"
                    pending_side = desired
                    sig_side = 0
                    sig_count = 0

        # Day loop forces flat through the i==389 path.

    arr = np.asarray(trade_rets, dtype=float)
    if len(arr):
        equity = INITIAL_CAPITAL * np.cumprod(1 + arr)
        peaks = np.maximum.accumulate(np.r_[INITIAL_CAPITAL, equity])
        mdd = float(np.min(equity / peaks[1:] - 1) * 100)
        wr = float(np.mean(arr > 0) * 100)
        streak = maxloss = 0
        for r in arr:
            if r <= 0:
                streak += 1
                maxloss = max(maxloss, streak)
            else:
                streak = 0
            maxloss = max(maxloss, streak)
    else:
        mdd = wr = 0.0
        maxloss = 0

    return {
        "ret": (cash / INITIAL_CAPITAL - 1) * 100,
        "mdd": mdd,
        "trades": int(len(arr)),
        "wr": wr,
        "maxloss": int(maxloss),
        "cap": float(cash),
    }


def precompute(data, days):
    cache = {}
    for n, day in enumerate(days, 1):
        cache[day] = build_day_cache(data[day]["SOXL"], data[day]["SOXS"])
    return cache


def param_grid():
    keys = list(GRID)
    for vals in itertools.product(*(GRID[k] for k in keys)):
        p = dict(zip(keys, vals))
        if p["exit_z"] >= p["entry_z"]:
            continue
        if p["stop_z"] <= p["entry_z"]:
            continue
        yield p


def choose(train_days, cache):
    rows = []
    best = None

    for p in param_grid():
        r = simulate(train_days, cache, p)
        row = {**p, **r}
        rows.append(row)

        # Avoid selecting a zero/near-zero activity strategy.
        eligible = r["trades"] >= 15
        score = (
            1 if eligible else 0,
            r["ret"],
            r["mdd"],
        )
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
        default="usa_pair_mean_reversion_v1_result",
    )
    args = ap.parse_args()

    days, data, rejected = load_days(Path(args.data))

    print("=" * 94)
    print("🚀 USA PAIR MEAN-REVERSION V1 - TRUE WALK-FORWARD")
    print("=" * 94)
    print(f"✅ 공통 유효일={len(days)}")
    print(f"⚠️ 제외 파일 SOXL={rejected['SOXL']}, SOXS={rejected['SOXS']}")
    print("⚡ 완료된 5분봉의 SOXL/SOXS ratio z-score를 사전 계산합니다.")

    if len(days) < 76:
        raise RuntimeError(f"유효 공통일이 너무 적습니다: {len(days)}")

    folds = [
        (days[:46], days[46:61], "WF1"),
        (days[:61], days[61:76], "WF2"),
        (days[:76], days[76:], "WF3"),
    ]

    needed = sorted(set(sum((tr + oo for tr, oo, _ in folds), [])))
    cache = precompute(data, needed)
    print(f"✅ 캐시 준비 완료: {len(cache)}일")

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    rows = []
    chosen = []

    for train, oos, label in folds:
        print(f"\n🔬 {label}: TRAIN {train[0]}~{train[-1]} / OOS {oos[0]}~{oos[-1]}")
        p, tr, rank = choose(train, cache)
        oo = simulate(oos, cache, p)

        print("🏆", tuple(p.values()))
        print("   TRAIN", tr)
        print("   OOS  ", oo)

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
