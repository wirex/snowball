#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 CHOP14 REFINEMENT + WALK-FORWARD
=======================================

고정:
- ST 12 / 3.5
- Context 3/4
- ATR 1.25x
- Position 25%
- OPEN_DELAY 75분
- FLIP WINDOW <= 50분
- confirmation = 0
- 동일 ST regime 최대 1회
- no overnight
- no same-bar
- 신규진입 cutoff = 12:00 ET
- KIS 왕복비용 = 0.50206%

변경:
- CHOP14 <= threshold 만 미세 탐색
- 동일한 3개 Walk-Forward fold로 학습구간에서 threshold를 선택
- 선택은 train return 최대값을 기본으로 하되, 최소 거래수 조건 적용

후보:
50 / 52.5 / 55 / 57.5 / 60

목적:
앞선 OOS sweep에서 CHOP<=55가 개선된 것이 단순 우연인지,
walk-forward에서도 비슷한 threshold가 반복 선택되는지 검증한다.
"""

from pathlib import Path
import numpy as np
import pandas as pd

from usa_g1_entry_time_cutoff_sweep_KIS_FIXED4 import (
    run_backtest,
    KIS_COST_PCT,
    POSITION_SIZE,
    ATR_MULT,
    OPEN_DELAY_MIN,
    FLIP_WINDOW_MIN,
)
from usa_g1_flip_window_sweep_KIS_FIXED4 import prepare, build_signals, add_flip_info
from usa_g1_trend_filter_sweep_KIS_FIXED4 import calc_choppiness

INITIAL = 10_000_000.0
FIXED_CUTOFF = 12 * 60
MIN_TRAIN_TRADES = 8

CHOP_THRESHOLDS = [50.0, 52.5, 55.0, 57.5, 60.0]

OOS_START = pd.Timestamp("2026-07-21", tz="America/New_York")
OOS_END = pd.Timestamp("2026-09-15 23:59:59", tz="America/New_York")

FOLDS = [
    (
        "FOLD1",
        pd.Timestamp("2026-05-22", tz="America/New_York"),
        pd.Timestamp("2026-07-20 23:59:59", tz="America/New_York"),
        pd.Timestamp("2026-07-21", tz="America/New_York"),
        pd.Timestamp("2026-07-31 23:59:59", tz="America/New_York"),
    ),
    (
        "FOLD2",
        pd.Timestamp("2026-05-22", tz="America/New_York"),
        pd.Timestamp("2026-07-31 23:59:59", tz="America/New_York"),
        pd.Timestamp("2026-08-01", tz="America/New_York"),
        pd.Timestamp("2026-08-31 23:59:59", tz="America/New_York"),
    ),
    (
        "FOLD3",
        pd.Timestamp("2026-05-22", tz="America/New_York"),
        pd.Timestamp("2026-08-31 23:59:59", tz="America/New_York"),
        pd.Timestamp("2026-09-01", tz="America/New_York"),
        pd.Timestamp("2026-09-15 23:59:59", tz="America/New_York"),
    ),
]


def add_chop(z):
    x = z.copy().sort_values("dt").reset_index(drop=True)
    x["chop14"] = calc_choppiness(x, 14)
    x["chop14_prev"] = x["chop14"].shift(1)
    return x


def result_metrics(res):
    return {
        "final_asset": float(res["final_asset"]),
        "return_pct": float(res["return_pct"]),
        "mdd_pct": float(res["mdd_pct"]),
        "trades": int(res["trades"]),
        "winrate_pct": float(res["winrate_pct"]),
        "PF": float(res["PF"]),
        "avg_trade_pct": float(res["avg_trade_pct"]),
        "worst_trade_pct": float(res["worst_trade_pct"]),
        "ATR_exits": int(res["atr_exits"]),
        "MARKET_CLOSE": int(res["market_close_exits"]),
        "trade_log": res["trade_log"],
    }


def run_chop(z, threshold, start_ny=None, end_ny=None):
    x = z.copy()
    base = x["gate_3of4"].astype(bool)
    val = pd.to_numeric(x["chop14_prev"], errors="coerce")
    x["gate_3of4"] = base & val.le(float(threshold)).fillna(False)
    return run_backtest(x, FIXED_CUTOFF, start_ny=start_ny, end_ny=end_ny)


def select_threshold(train_rows):
    eligible = [r for r in train_rows if r["trades"] >= MIN_TRAIN_TRADES]
    if not eligible:
        return None
    # 기본: train return 최대. 동률이면 PF, 그 다음 MDD 덜 나쁜 쪽.
    eligible = sorted(
        eligible,
        key=lambda r: (r["return_pct"], r["PF"], r["mdd_pct"]),
        reverse=True,
    )
    return eligible[0]


def main():
    print("=" * 126)
    print("🚀 USA G1 CHOP14 REFINEMENT + WALK-FORWARD - KIS REALISTIC COST")
    print("=" * 126)
    print("고정: ST12/3.5 + Context3/4 + ATR1.25 + 25% + OPEN75분 + Flip<=50분")
    print("고정: confirmation=0 + regime 최대1회 + no overnight + no same-bar")
    print("고정 신규진입 cutoff = 12:00 ET")
    print(f"KIS 왕복비용 = {KIS_COST_PCT*100:.5f}%")
    print("CHOP 후보 =", [f"{x:g}" for x in CHOP_THRESHOLDS])
    print(f"최소 train 거래수 = {MIN_TRAIN_TRADES}")
    print("=" * 126)

    z = add_chop(add_flip_info(build_signals(prepare())))

    print("\n[CHOP sanity]")
    print(z[["chop14_prev"]].describe().round(3).to_string())

    baseline_full = result_metrics(run_backtest(z, FIXED_CUTOFF))
    baseline_oos = result_metrics(run_backtest(z, FIXED_CUTOFF, OOS_START, OOS_END))
    print("\n[BASELINE cutoff=12:00, CHOP filter 없음]")
    print(
        f"FULL ret={baseline_full['return_pct']:.3f}% | MDD={baseline_full['mdd_pct']:.3f}% | "
        f"trades={baseline_full['trades']} | WR={baseline_full['winrate_pct']:.2f}% | PF={baseline_full['PF']:.3f}"
    )
    print(
        f"OOS  ret={baseline_oos['return_pct']:.3f}% | MDD={baseline_oos['mdd_pct']:.3f}% | "
        f"trades={baseline_oos['trades']} | WR={baseline_oos['winrate_pct']:.2f}% | PF={baseline_oos['PF']:.3f}"
    )

    # Full / original OOS sweep for candidate thresholds.
    sweep_rows = []
    monthly_rows = []
    oos_trade_logs = {}

    print("\n" + "-" * 126)
    print("[1] CHOP14 미세 sweep")
    for th in CHOP_THRESHOLDS:
        rf = result_metrics(run_chop(z, th))
        ro = result_metrics(run_chop(z, th, OOS_START, OOS_END))
        sweep_rows.append({
            "filter": "CHOP14",
            "threshold": th,
            "FULL_return_pct": rf["return_pct"],
            "FULL_mdd_pct": rf["mdd_pct"],
            "FULL_trades": rf["trades"],
            "FULL_PF": rf["PF"],
            "OOS_return_pct": ro["return_pct"],
            "OOS_mdd_pct": ro["mdd_pct"],
            "OOS_trades": ro["trades"],
            "OOS_winrate_pct": ro["winrate_pct"],
            "OOS_PF": ro["PF"],
            "OOS_avg_trade_pct": ro["avg_trade_pct"],
            "OOS_ATR_exits": ro["ATR_exits"],
            "OOS_MARKET_CLOSE": ro["MARKET_CLOSE"],
        })
        t = ro["trade_log"].copy()
        oos_trade_logs[th] = t
        if not t.empty:
            tt = t.copy()
            tt["month"] = pd.to_datetime(tt["entry_time"], utc=True).dt.tz_convert("America/New_York").dt.strftime("%Y-%m")
            for month, g in tt.groupby("month"):
                wins = g.loc[g["return_pct"] > 0, "return_pct"].sum()
                losses = g.loc[g["return_pct"] < 0, "return_pct"].sum()
                pf = wins / abs(losses) if losses < 0 else (np.inf if wins > 0 else 0.0)
                monthly_rows.append({
                    "threshold": th,
                    "month": month,
                    "trades": len(g),
                    "winrate_pct": (g["return_pct"] > 0).mean() * 100,
                    "avg_trade_pct": g["return_pct"].mean(),
                    "PF": pf,
                })
        print(
            f"CHOP<={th:>4g} | FULL {rf['return_pct']:>7.3f}% PF={rf['PF']:>5.3f} T={rf['trades']:>3} | "
            f"OOS {ro['return_pct']:>7.3f}% PF={ro['PF']:>5.3f} T={ro['trades']:>3} | "
            f"avg={ro['avg_trade_pct']:>7.3f}%"
        )

    # Walk-forward.
    print("\n" + "=" * 126)
    print("[2] WALK-FORWARD")
    wf_rows = []
    wf_trade_rows = []
    selected_thresholds = []

    for fold_name, train_start, train_end, test_start, test_end in FOLDS:
        train_rows = []
        for th in CHOP_THRESHOLDS:
            rr = result_metrics(run_chop(z, th, train_start, train_end))
            train_rows.append({"threshold": th, **rr})

        selected = select_threshold(train_rows)
        if selected is None:
            print(f"{fold_name}: eligible threshold 없음 (최소 거래수 {MIN_TRAIN_TRADES})")
            continue

        test = result_metrics(run_chop(z, selected["threshold"], test_start, test_end))
        selected_thresholds.append(float(selected["threshold"]))

        print("\n" + "-" * 126)
        print(
            f"{fold_name}: train {train_start.date()}~{train_end.date()} | "
            f"test {test_start.date()}~{test_end.date()}"
        )
        print(
            f"선택 CHOP <= {selected['threshold']:g} | "
            f"TRAIN ret={selected['return_pct']:.3f}% | MDD={selected['mdd_pct']:.3f}% | "
            f"trades={selected['trades']} | PF={selected['PF']:.3f}"
        )
        print(
            f"TEST  ret={test['return_pct']:.3f}% | MDD={test['mdd_pct']:.3f}% | "
            f"trades={test['trades']} | WR={test['winrate_pct']:.2f}% | PF={test['PF']:.3f}"
        )
        print("TRAIN 후보")
        tr_df = pd.DataFrame(train_rows)[["threshold", "return_pct", "mdd_pct", "trades", "PF"]]
        print(tr_df.round(4).to_string(index=False))

        wf_rows.append({
            "fold": fold_name,
            "train_end": train_end,
            "selected_threshold": selected["threshold"],
            "train_return_pct": selected["return_pct"],
            "train_mdd_pct": selected["mdd_pct"],
            "train_trades": selected["trades"],
            "train_PF": selected["PF"],
            "test_return_pct": test["return_pct"],
            "test_mdd_pct": test["mdd_pct"],
            "test_trades": test["trades"],
            "test_winrate_pct": test["winrate_pct"],
            "test_PF": test["PF"],
            "test_avg_trade_pct": test["avg_trade_pct"],
            "test_ATR_exits": test["ATR_exits"],
            "test_MARKET_CLOSE": test["MARKET_CLOSE"],
        })

        if not test["trade_log"].empty:
            t = test["trade_log"].copy()
            t["fold"] = fold_name
            t["selected_threshold"] = selected["threshold"]
            wf_trade_rows.append(t)

    wf_df = pd.DataFrame(wf_rows)

    # Continuous virtual asset across folds using each selected fold's test return.
    wf_asset = INITIAL
    if not wf_df.empty:
        for _, r in wf_df.sort_values("fold").iterrows():
            wf_asset *= 1.0 + float(r["test_return_pct"]) / 100.0
    wf_return = (wf_asset / INITIAL - 1.0) * 100.0

    print("\n" + "=" * 126)
    print("[3] WALK-FORWARD 요약")
    if wf_df.empty:
        print("WF 결과 없음")
    else:
        show_cols = [
            "fold", "train_end", "selected_threshold",
            "train_return_pct", "train_mdd_pct", "train_trades", "train_PF",
            "test_return_pct", "test_mdd_pct", "test_trades",
            "test_winrate_pct", "test_PF", "test_avg_trade_pct",
            "test_ATR_exits", "test_MARKET_CLOSE",
        ]
        print(wf_df[show_cols].round(4).to_string(index=False))

    print(f"\n연속 WF 가상 자산 = {wf_asset:.0f}")
    print(f"연속 WF 누적수익률 = {wf_return:.3f}%")

    # Threshold stability.
    stab_rows = []
    for th in CHOP_THRESHOLDS:
        sel_count = int(sum(abs(x - th) < 1e-9 for x in selected_thresholds))
        test_returns = []
        positive = 0
        if not wf_df.empty:
            for _, r in wf_df.iterrows():
                if abs(float(r["selected_threshold"]) - th) < 1e-9:
                    test_returns.append(float(r["test_return_pct"]))
                    if float(r["test_return_pct"]) > 0:
                        positive += 1
        stab_rows.append({
            "threshold": th,
            "selected_folds": sel_count,
            "selected_test_return_sum_pct": sum(test_returns),
            "selected_test_return_avg_pct": np.mean(test_returns) if test_returns else np.nan,
            "selected_positive_folds": positive,
        })

    stab_df = pd.DataFrame(stab_rows)
    print("\n[4] CHOP threshold 선택 안정성")
    print(stab_df.round(4).to_string(index=False))

    # Baseline on identical WF test windows.
    base_wf_rows = []
    for fold_name, train_start, train_end, test_start, test_end in FOLDS:
        br = result_metrics(run_backtest(z, FIXED_CUTOFF, start_ny=test_start, end_ny=test_end))
        base_wf_rows.append({
            "fold": fold_name,
            "cutoff": "12:00",
            "return_pct": br["return_pct"],
            "mdd_pct": br["mdd_pct"],
            "trades": br["trades"],
            "PF": br["PF"],
        })
    base_wf_df = pd.DataFrame(base_wf_rows)
    print("\n[5] 동일 WF test 구간 기준 baseline CHOP 없음")
    print(base_wf_df.round(4).to_string(index=False))
    print(f"baseline 3-fold 합계(단순 합): {base_wf_df['return_pct'].sum():.3f}%")

    # Save outputs.
    pd.DataFrame(sweep_rows).to_csv("USA_G1_CHOP_REFINEMENT_FULL_KIS.csv", index=False, encoding="utf-8-sig")
    wf_df.to_csv("USA_G1_CHOP_REFINEMENT_WF_KIS.csv", index=False, encoding="utf-8-sig")
    stab_df.to_csv("USA_G1_CHOP_REFINEMENT_STABILITY_KIS.csv", index=False, encoding="utf-8-sig")
    base_wf_df.to_csv("USA_G1_CHOP_REFINEMENT_BASELINE_KIS.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(monthly_rows).to_csv("USA_G1_CHOP_REFINEMENT_MONTHLY_KIS.csv", index=False, encoding="utf-8-sig")
    if wf_trade_rows:
        pd.concat(wf_trade_rows, ignore_index=True).to_csv("USA_G1_CHOP_REFINEMENT_WF_TRADES_KIS.csv", index=False, encoding="utf-8-sig")

    print("\n[6] 저장")
    print("USA_G1_CHOP_REFINEMENT_FULL_KIS.csv")
    print("USA_G1_CHOP_REFINEMENT_WF_KIS.csv")
    print("USA_G1_CHOP_REFINEMENT_STABILITY_KIS.csv")
    print("USA_G1_CHOP_REFINEMENT_BASELINE_KIS.csv")
    print("USA_G1_CHOP_REFINEMENT_MONTHLY_KIS.csv")
    if wf_trade_rows:
        print("USA_G1_CHOP_REFINEMENT_WF_TRADES_KIS.csv")
    print("\n✅ 확인: same-bar=0 / overnight=0은 run_backtest 고정 조건")


if __name__ == "__main__":
    main()
