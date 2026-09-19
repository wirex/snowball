#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import pandas as pd
from pathlib import Path

from usa_g1_HOLDOUT_0916_LOCKED import (
    prepare_features,
    run_bt,
    BASE,
)

HOLDOUT_START = pd.Timestamp(
    "2026-09-16 00:00:00",
    tz="America/New_York"
)

LOCK_A = {
    "confirmation": 0,
    "gate_mode": "3of4",
    "side_mode": "BOTH",
    "atr_mult": 2.00,
    "flip_window": 50,
    "cutoff": 11 * 60 + 30,
    "open_delay": 75,
    "ma20_mode": "NONE",
    "chop_max": None,
    "gap_pct_min": None,
    "gap_atr_min": 1.50,
    "strength_min_pct": None,
}

LOCK_B = dict(LOCK_A)
LOCK_B["gap_atr_min"] = 2.00

CONFIGS = {
    "BASELINE": dict(BASE),
    "LOCK_A": LOCK_A,
    "LOCK_B": LOCK_B,
}

OUT = Path("USA_G1_HOLDOUT_DAILY_TRACKER.csv")


def main():

    print("=" * 120)
    print("🚀 USA G1 HOLDOUT DAILY TRACKER")
    print("=" * 120)
    print("LOCK-A / LOCK-B 파라미터는 수정하지 않습니다.")
    print(f"HOLDOUT START = {HOLDOUT_START}")
    print("=" * 120)

    z, eod = prepare_features()

    z = z[
        z["time_ny"] >= HOLDOUT_START
    ].copy()

    if z.empty:
        print("❌ HOLDOUT 데이터 없음")
        return

    dates = sorted(z["ny_date"].dropna().unique())

    rows = []

    cumulative = {
        name: 10_000_000.0
        for name in CONFIGS
    }

    for day in dates:

        day_start = pd.Timestamp(
            str(day),
            tz="America/New_York"
        )

        day_end = day_start + pd.Timedelta(
            days=1
        ) - pd.Timedelta(seconds=1)

        print("\n" + "-" * 120)
        print(f"📅 {day}")

        row = {
            "date": str(day),
        }

        for name, cfg in CONFIGS.items():

            r = run_bt(
                z,
                eod,
                cfg,
                start_ny=day_start,
                end_ny=day_end,
            )

            daily_ret = float(
                r["return_pct"]
            )

            cumulative[name] *= (
                1.0 + daily_ret / 100.0
            )

            row[f"{name}_return_pct"] = daily_ret
            row[f"{name}_trades"] = int(
                r["trades"]
            )
            row[f"{name}_winrate_pct"] = float(
                r["winrate_pct"]
            )
            row[f"{name}_PF"] = float(
                r["PF"]
            )
            row[f"{name}_MDD_pct"] = float(
                r["mdd_pct"]
            )

            row[f"{name}_blocked_delay"] = int(
                r["blocked_delay"]
            )
            row[f"{name}_blocked_cutoff"] = int(
                r["blocked_cutoff"]
            )
            row[f"{name}_blocked_flip"] = int(
                r["blocked_flip"]
            )
            row[f"{name}_blocked_gate"] = int(
                r["blocked_gate"]
            )
            row[f"{name}_blocked_gap_atr"] = int(
                r["blocked_gap_atr"]
            )

            print(
                f"{name:9s} | "
                f"R={daily_ret:7.3f}% | "
                f"T={r['trades']:2d} | "
                f"MDD={r['mdd_pct']:7.3f}% | "
                f"PF={r['PF']:.3f}"
                if r["PF"] != float("inf")
                else
                f"{name:9s} | "
                f"R={daily_ret:7.3f}% | "
                f"T={r['trades']:2d} | "
                f"MDD={r['mdd_pct']:7.3f}% | "
                f"PF=inf"
            )

        rows.append(row)

    out = pd.DataFrame(rows)

    out.to_csv(
        OUT,
        index=False,
        encoding="utf-8-sig"
    )

    print("\n" + "=" * 120)
    print("📊 HOLDOUT 누적 결과")
    print("=" * 120)

    for name in CONFIGS:

        final_equity = cumulative[name]

        ret = (
            final_equity / 10_000_000.0
            - 1.0
        ) * 100.0

        trades = int(
            out[f"{name}_trades"].sum()
        )

        print(
            f"{name:9s} | "
            f"누적수익={ret:8.3f}% | "
            f"거래={trades:3d}"
        )

    print("\n저장 =", OUT.resolve())
    print("=" * 120)


if __name__ == "__main__":
    main()
