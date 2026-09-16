
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA OPENING DRIVE V1 - TRUE WALK-FORWARD
- Clean regular-session SOXL/SOXS minute data only.
- Uses only completed 5-minute bars for the 5m trend filter.
- Opening-range breakout on 1-minute bars.
- One position at a time: SOXL for bullish drive, SOXS for bearish drive.
- No look-ahead: signal at bar close, execution at next 1-minute open.
- TRUE WALK-FORWARD with non-overlapping OOS windows.
"""

import argparse
import io
import zipfile
from pathlib import Path
from collections import Counter
import numpy as np
import pandas as pd

INITIAL_CAPITAL = 10_000_000.0
FEE_SLIP = 0.00025   # round-trip modeled as 0.025% per side in equity multiplier form
TZ = "America/New_York"

# Small, deliberately constrained grid to reduce parameter overfitting.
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
    # common aliases
    rename = {}
    for c in df.columns:
        if c in ("date", "datetime", "time", "timestamp"):
            rename[c] = "datetime"
        elif c in ("open", "open_price"):
            rename[c] = "open"
        elif c in ("high",):
            rename[c] = "high"
        elif c in ("low",):
            rename[c] = "low"
        elif c in ("close",):
            rename[c] = "close"
    df = df.rename(columns=rename)
    need = ["datetime", "open", "high", "low", "close"]
    if any(c not in df.columns for c in need):
        raise ValueError(f"missing columns: {need}; got={df.columns.tolist()}")
    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
    if df["datetime"].dt.tz is None:
        df["datetime"] = df["datetime"].dt.tz_localize(TZ)
    else:
        df["datetime"] = df["datetime"].dt.tz_convert(TZ)
    for c in ["open", "high", "low", "close"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=need).sort_values("datetime")
    df = df[(df["datetime"].dt.hour > 9) | ((df["datetime"].dt.hour == 9) & (df["datetime"].dt.minute >= 30))]
    df = df[(df["datetime"].dt.hour < 16)]
    df = df.drop_duplicates("datetime")
    return df

def load_days(data_path: Path):
    files = {}
    if data_path.is_file() and data_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(data_path, "r") as z:
            for name in z.namelist():
                base = Path(name).name
                if base.startswith("USA_SOXL_") or base.startswith("USA_SOXS_"):
                    files[base] = read_csv_bytes(z.read(name))
    elif data_path.is_dir():
        for p in sorted(data_path.glob("USA_SOXL_*.csv")) + sorted(data_path.glob("USA_SOXS_*.csv")):
            files[p.name] = read_csv_bytes(p.read_bytes())
    else:
        raise FileNotFoundError(data_path)

    by_day = {"SOXL": {}, "SOXS": {}}
    for name, df in files.items():
        ticker = "SOXL" if "USA_SOXL_" in name else "SOXS"
        ds = df["datetime"].dt.date.iloc[0] if len(df) else None
        if ds is None:
            continue
        # strict 390-minute regular session only
        if len(df) != 390:
            continue
        by_day[ticker][str(ds)] = df.reset_index(drop=True)

    common = sorted(set(by_day["SOXL"]).intersection(by_day["SOXS"]))
    return common, {d: {"SOXL": by_day["SOXL"][d], "SOXS": by_day["SOXS"][d]} for d in common}

def atr_wilder(df5: pd.DataFrame, n: int):
    pc = df5["close"].shift(1)
    tr = pd.concat([
        df5["high"] - df5["low"],
        (df5["high"] - pc).abs(),
        (df5["low"] - pc).abs()
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1/n, adjust=False, min_periods=n).mean()

def prepare_day(df):
    x = df.copy()
    # 5-min completed bars; right-labeled so each timestamp is bar close.
    df5 = x.set_index("datetime").resample("5min", label="right", closed="right").agg(
        open=("open","first"), high=("high","max"), low=("low","min"), close=("close","last")
    ).dropna()
    # only timestamps strictly after 09:30, avoid synthetic first partial interval
    df5["ema_fast"] = df5["close"].ewm(span=8, adjust=False).mean()
    df5["ema_slow"] = df5["close"].ewm(span=21, adjust=False).mean()
    df5["atr"] = atr_wilder(df5.reset_index(), 14).to_numpy()
    return x, df5

def next_completed_5m_features(df5, ts, ef, es):
    # last fully completed 5m bar at or before current 1m close.
    sub = df5[df5.index <= ts]
    if len(sub) == 0:
        return None
    # recompute EMAs with requested parameters only on available completed bars
    c = sub["close"]
    efv = c.ewm(span=ef, adjust=False).mean().iloc[-1]
    esv = c.ewm(span=es, adjust=False).mean().iloc[-1]
    atrv = sub["atr"].iloc[-1]
    if not np.isfinite(atrv):
        return None
    return float(efv), float(esv), float(atrv)

def simulate(days_data, params):
    cash = INITIAL_CAPITAL
    equity = [cash]
    trades = []
    current = None
    for day in sorted(days_data):
        # day arrays
        bars = {t: days_data[day][t] for t in ("SOXL","SOXS")}
        # opening range from chosen minutes
        or_n = params["or_min"]
        rngs = {}
        for t, df in bars.items():
            first = df.iloc[:or_n]
            rngs[t] = (float(first["high"].max()), float(first["low"].min()))

        xmap = {}
        f5map = {}
        for t, df in bars.items():
            xmap[t], f5map[t] = prepare_day(df)

        pos = None
        entry_price = None
        entry_i = None
        peak = None
        trough = None
        pending = None
        confirm_count = 0
        last_side = None

        for i in range(or_n, 389):
            ts = xmap["SOXL"].iloc[i]["datetime"]

            # execute pending order at current open
            if pending is not None:
                ticker, side = pending
                px = float(xmap[ticker].iloc[i]["open"]) * (1 + (FEE_SLIP if side == 1 else -FEE_SLIP))
                pos = {"ticker": ticker, "side": side}
                entry_price = px
                entry_i = i
                peak = px
                trough = px
                trades.append({"type":"entry","day":day,"ticker":ticker,"side":side,"price":px,"i":i})
                pending = None

            # manage open position
            if pos is not None:
                dfp = xmap[pos["ticker"]]
                row = dfp.iloc[i]
                px_close = float(row["close"])
                peak = max(peak, float(row["high"]))
                trough = min(trough, float(row["low"]))

                f = next_completed_5m_features(f5map[pos["ticker"]], row["datetime"], params["ema_fast"], params["ema_slow"])
                exit_reason = None
                if f is not None:
                    efv, esv, atrv = f
                    if i - entry_i >= params["min_hold"]:
                        if pos["side"] == 1:
                            trail = peak - params["trail_atr"] * atrv
                            if px_close < trail:
                                exit_reason = "TRAIL"
                            elif px_close < esv and efv < esv:
                                exit_reason = "TREND_FLIP"
                        else:
                            trail = trough + params["trail_atr"] * atrv
                            if px_close > trail:
                                exit_reason = "TRAIL"
                            elif px_close > esv and efv > esv:
                                exit_reason = "TREND_FLIP"
                # forced flat on final bar
                if i == 389:
                    exit_reason = "EOD"

                if exit_reason:
                    side = pos["side"]
                    exit_px = px_close * (1 - (FEE_SLIP if side == 1 else -FEE_SLIP))
                    ret = (exit_px / entry_price - 1) * side
                    cash *= (1 + ret)
                    trades.append({"type":"exit","day":day,"ticker":pos["ticker"],"side":side,"price":exit_px,"ret":ret,"reason":exit_reason,"i":i})
                    pos = None
                    entry_price = None
                    entry_i = None
                    peak = trough = None
                    confirm_count = 0

            if pos is not None:
                equity.append(cash)
                continue

            # Generate new signal only after opening range, based on bar close.
            candidates = []
            for t, df in xmap.items():
                row = df.iloc[i]
                close = float(row["close"])
                orh, orl = rngs[t]
                f = next_completed_5m_features(f5map[t], row["datetime"], params["ema_fast"], params["ema_slow"])
                if f is None:
                    continue
                efv, esv, atrv = f
                if close > orh + params["break_atr"] * atrv and efv > esv:
                    candidates.append((t, 1, close-orh))
                if close < orl - params["break_atr"] * atrv and efv < esv:
                    candidates.append((t, -1, orl-close))

            # Select only the stronger side; never hold both.
            desired = None
            if candidates:
                candidates.sort(key=lambda z: z[2], reverse=True)
                desired = candidates[0][:2]

            if desired is not None:
                if last_side == desired:
                    confirm_count += 1
                else:
                    last_side = desired
                    confirm_count = 1
                if confirm_count >= params["confirm"]:
                    pending = desired
                    confirm_count = 0
                    last_side = None
            else:
                confirm_count = 0
                last_side = None

            equity.append(cash)

        equity.append(cash)

    exits = [t for t in trades if t["type"] == "exit"]
    vals = np.asarray(equity, dtype=float)
    peakv = np.maximum.accumulate(vals)
    mdd = float(np.min(vals / peakv - 1) * 100) if len(vals) else 0.0
    rets = [x["ret"] for x in exits]
    wins = sum(r > 0 for r in rets)
    maxloss = 0
    streak = 0
    for r in rets:
        if r <= 0:
            streak += 1; maxloss=max(maxloss, streak)
        else:
            streak=0
    return {
        "ret": (cash / INITIAL_CAPITAL - 1) * 100,
        "mdd": mdd,
        "trades": len(exits),
        "wr": wins / len(rets) * 100 if rets else 0.0,
        "maxloss": maxloss,
        "cap": cash,
    }

def param_grid():
    keys = list(GRID)
    import itertools
    for vals in itertools.product(*(GRID[k] for k in keys)):
        yield dict(zip(keys, vals))

def choose(train_days, data):
    best = None
    ranking = []
    for p in param_grid():
        r = simulate({d:data[d] for d in train_days}, p)
        ranking.append((r["ret"], r["mdd"], r["trades"], p, r))
    # prioritize return but reject extremely low activity.
    ranking.sort(key=lambda x: (x[0], x[1]), reverse=True)
    for item in ranking:
        if item[2] >= 15:
            return item[3], item[4], pd.DataFrame([
                {**p, "ret":r["ret"], "mdd":r["mdd"], "trades":r["trades"], "wr":r["wr"], "maxloss":r["maxloss"]}
                for _,_,_,p,r in ranking
            ])
    item = ranking[0]
    return item[3], item[4], pd.DataFrame([
        {**p, "ret":r["ret"], "mdd":r["mdd"], "trades":r["trades"], "wr":r["wr"], "maxloss":r["maxloss"]}
        for _,_,_,p,r in ranking
    ])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="/mnt/data/USA_100D_REGULAR_SESSION_CLEAN_20260916.zip")
    ap.add_argument("--out", default="usa_opening_drive_v1_result")
    args = ap.parse_args()

    days, data = load_days(Path(args.data))
    print("="*88)
    print("🚀 USA OPENING DRIVE V1 - TRUE WALK-FORWARD")
    print("="*88)
    print(f"✅ 공통 유효일={len(days)}")

    if len(days) < 60:
        raise RuntimeError("유효 공통일이 너무 적습니다.")

    # Non-overlapping OOS: 46 train / 15 / 15 / remaining
    folds = [
        (days[:46], days[46:61], "WF1"),
        (days[:61], days[61:76], "WF2"),
        (days[:76], days[76:], "WF3"),
    ]

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    rows=[]
    chosen=[]
    for train, oos, label in folds:
        p, tr, rank = choose(train, data)
        oo = simulate({d:data[d] for d in oos}, p)
        print(f"\n🔬 {label}: TRAIN {train[0]}~{train[-1]} / OOS {oos[0]}~{oos[-1]}")
        print("🏆", tuple(p.values()), "TRAIN", tr, "OOS", oo)
        row = {"window":label, "train_start":train[0], "train_end":train[-1],
               "oos_start":oos[0], "oos_end":oos[-1], **p,
               "train_ret":tr["ret"],"train_mdd":tr["mdd"],"train_trades":tr["trades"],
               "train_wr":tr["wr"],"train_maxloss":tr["maxloss"],
               "oos_ret":oo["ret"],"oos_mdd":oo["mdd"],"oos_trades":oo["trades"],
               "oos_wr":oo["wr"],"oos_maxloss":oo["maxloss"]}
        rows.append(row)
        chosen.append(tuple(p.values()))
        rank.to_csv(outdir/f"{label}_train_ranking.csv", index=False)

    summary = pd.DataFrame(rows)
    summary.to_csv(outdir/"walkforward_summary.csv", index=False)
    print("\n" + summary.to_string(index=False))
    prod = np.prod([1 + r/100 for r in summary["oos_ret"]]) - 1
    positive = int((summary["oos_ret"] > 0).sum())
    trades = int(summary["oos_trades"].sum())
    print(f"\n합성 OOS 수익률={prod*100:.2f}% / 양수={positive}/3 / 거래={trades}")
    print("\n선택 파라미터 빈도:")
    print(Counter(chosen))
    if prod > 0 and positive >= 2:
        print("판정(V1) = PASS")
    else:
        print("판정(V1) = FAIL")

if __name__ == "__main__":
    main()
