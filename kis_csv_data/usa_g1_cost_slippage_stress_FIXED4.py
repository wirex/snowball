#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from pathlib import Path
import importlib.util
import numpy as np
import pandas as pd

BASE = Path.home() / "src" / "trading" / "usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY.py"
DELAYS = [70, 75, 80, 85, 90]
COSTS = [0.00, 0.05, 0.10, 0.20, 0.30]


def load_module():
    if not BASE.exists():
        raise FileNotFoundError("기준 백테스트 파일 없음: %s" % BASE)
    spec = importlib.util.spec_from_file_location("usa_fixed4", BASE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ensure_time_ny(z):
    z = z.copy()
    if "time_ny" not in z.columns:
        z["time_ny"] = pd.to_datetime(z["dt"], utc=True).dt.tz_convert("America/New_York")
    else:
        z["time_ny"] = pd.to_datetime(z["time_ny"])
        if z["time_ny"].dt.tz is None:
            z["time_ny"] = z["time_ny"].dt.tz_localize("America/New_York")
    return z


def apply_entry_delay(z, delay_min):
    z = z.copy()
    ny = z["time_ny"]
    mins = ny.dt.hour * 60 + ny.dt.minute
    cutoff = 9 * 60 + 30 + int(delay_min)
    allowed = mins >= cutoff
    z["gate_2of4_delay"] = z["gate_2of4"].fillna(False).astype(bool) & allowed
    return z


def main():
    print("=" * 100)
    print("USA G1 COST / SLIPPAGE STRESS TEST - FIXED4")
    print("=" * 100)
    print("기준: ST 12/3.5 + Context 2/4 + ATR 1.5x + position 25% + no overnight + no same-bar")
    print("진입 지연 후보: 70 / 75 / 80 / 85 / 90분")
    print("비용은 거래 1회당 총 왕복비용 가정(%)")

    mod = load_module()
    z = ensure_time_ny(mod.build_signals(mod.prepare()))
    print("Master rows = %s" % format(len(z), ","))
    print("기간 = %s ~ %s" % (z["time_ny"].min(), z["time_ny"].max()))

    rows = []
    for delay in DELAYS:
        z2 = apply_entry_delay(z, delay)
        for cost in COSTS:
            result = mod.run_backtest(
                z2,
                "gate_2of4_delay",
                position_size=0.25,
                stop_atr_mult=1.5,
                cost_pct=cost / 100.0,
                exit_mode=None,
                cooldown_bars=0,
            )
            tdf = result.get("trade_log", pd.DataFrame()).copy()
            if not tdf.empty:
                r = pd.to_numeric(tdf["return_pct"], errors="coerce").dropna()
                wins = r[r > 0]
                losses = r[r <= 0]
                gross_loss = -losses.sum()
                pf = float(wins.sum() / gross_loss) if gross_loss > 0 else np.inf
                avg_trade = float(r.mean())
                worst = float(r.min())
                same_bar = int((tdf["entry_time"] == tdf["exit_time"]).sum()) if "entry_time" in tdf.columns else 0
                overnight = int(tdf["overnight"].sum()) if "overnight" in tdf.columns else 0
            else:
                pf = 0.0
                avg_trade = 0.0
                worst = 0.0
                same_bar = 0
                overnight = 0
            rows.append({
                "delay_min": delay,
                "cost_pct": cost,
                "final_asset": result.get("final_asset", np.nan),
                "return_pct": result.get("return_pct", np.nan),
                "mdd_pct": result.get("mdd_pct", np.nan),
                "trades": result.get("trades", 0),
                "winrate_pct": result.get("winrate_pct", np.nan),
                "PF": pf,
                "avg_trade_pct": avg_trade,
                "worst_trade_pct": worst,
                "ATR_exits": result.get("atr_exits", 0),
                "MARKET_CLOSE": result.get("market_close_exits", 0),
                "same_bar": same_bar,
                "overnight": overnight,
            })
            print("delay=%3d | cost=%4.2f%% | ret=%7.3f%% | MDD=%7.3f%% | trades=%3d | PF=%5.3f" % (
                delay, cost, result.get("return_pct", np.nan), result.get("mdd_pct", np.nan), result.get("trades", 0), pf
            ))

    df = pd.DataFrame(rows)
    out = Path.home() / "src" / "trading" / "USA_G1_COST_SLIPPAGE_STRESS_FIXED4.csv"
    df.to_csv(out, index=False)

    print("\n" + "=" * 100)
    print("75분 비용 민감도")
    print("=" * 100)
    print(df[df["delay_min"] == 75].to_string(index=False))
    print("\n저장:")
    print(out)
    print("검증:", "✅" if (df["same_bar"].sum() == 0 and df["overnight"].sum() == 0) else "❌")


if __name__ == "__main__":
    main()
