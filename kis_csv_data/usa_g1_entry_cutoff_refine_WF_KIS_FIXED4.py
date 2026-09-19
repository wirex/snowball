#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 ENTRY CUTOFF REFINEMENT + WALK-FORWARD
=============================================

목적:
  1차 cutoff sweep에서 11:30~12:30 ET가 상대적으로 강하게 나타났지만,
  OOS 거래 수가 적어 단순히 하나를 고정하지 않고 15분 간격으로 미세 탐색.

고정 조건:
  - ST 12 / 3.5
  - Context 3/4
  - ATR 1.25x
  - Position 25%
  - OPEN_DELAY 75분
  - FLIP WINDOW <= 50분
  - 추가 confirmation = 0
  - 동일 ST regime 최대 1회
  - no overnight
  - no same-bar re-entry
  - KIS 왕복비용 0.50206%

변경:
  - 신규진입 최종 허용 시각만 15분 간격으로 탐색
    11:00 ~ 13:30 ET
  - 월별 Walk-Forward:
      Fold 1: train <= 2026-07-20 -> test 2026-07-21~07-31
      Fold 2: train <= 2026-07-31 -> test 2026-08-01~08-31
      Fold 3: train <= 2026-08-31 -> test 2026-09-01~09-15

주의:
  - 이 결과도 표본이 작으므로 cutoff를 '확정'하는 것이 아니라
    파라미터 안정 구간이 존재하는지 확인하는 용도.
"""

import numpy as np
import pandas as pd

from usa_g1_entry_time_cutoff_sweep_KIS_FIXED4 import (
    run_backtest,
    hhmm,
    KIS_COST_PCT,
    POSITION_SIZE,
    ATR_MULT,
    OPEN_DELAY_MIN,
    FLIP_WINDOW_MIN,
)

from usa_g1_flip_window_sweep_KIS_FIXED4 import (
    prepare,
    build_signals,
    add_flip_info,
)

INITIAL = 10_000_000.0

# Fine sweep around the promising 11:30~12:30 region,
# while keeping enough room to see the local stability curve.
CUT_OFF_MINUTES = list(range(11 * 60, 13 * 60 + 30 + 1, 15))

FULL_START = pd.Timestamp("2026-05-22", tz="America/New_York")
FULL_END = pd.Timestamp("2026-09-15 23:59:59", tz="America/New_York")

FOLDS = [
    {
        "name": "FOLD1",
        "train_start": FULL_START,
        "train_end": pd.Timestamp("2026-07-20 23:59:59", tz="America/New_York"),
        "test_start": pd.Timestamp("2026-07-21 00:00:00", tz="America/New_York"),
        "test_end": pd.Timestamp("2026-07-31 23:59:59", tz="America/New_York"),
    },
    {
        "name": "FOLD2",
        "train_start": FULL_START,
        "train_end": pd.Timestamp("2026-07-31 23:59:59", tz="America/New_York"),
        "test_start": pd.Timestamp("2026-08-01 00:00:00", tz="America/New_York"),
        "test_end": pd.Timestamp("2026-08-31 23:59:59", tz="America/New_York"),
    },
    {
        "name": "FOLD3",
        "train_start": FULL_START,
        "train_end": pd.Timestamp("2026-08-31 23:59:59", tz="America/New_York"),
        "test_start": pd.Timestamp("2026-09-01 00:00:00", tz="America/New_York"),
        "test_end": pd.Timestamp("2026-09-15 23:59:59", tz="America/New_York"),
    },
]

MIN_TRAIN_TRADES = 8


def metrics_from_result(res):
    return {
        "cutoff": res["cutoff"],
        "cutoff_minute": res["cutoff_minute"],
        "final_asset": res["final_asset"],
        "return_pct": res["return_pct"],
        "mdd_pct": res["mdd_pct"],
        "trades": res["trades"],
        "winrate_pct": res["winrate_pct"],
        "PF": res["PF"],
        "avg_trade_pct": res["avg_trade_pct"],
        "avg_gross_trade_pct": res["avg_gross_trade_pct"],
        "worst_trade_pct": res["worst_trade_pct"],
        "ATR_exits": res["atr_exits"],
        "MARKET_CLOSE": res["market_close_exits"],
        "blocked_cutoff": res["blocked_cutoff"],
        "blocked_window": res["blocked_window"],
        "blocked_regime": res["blocked_regime"],
        "blocked_delay": res["blocked_delay"],
        "same_bar": res["same_bar"],
        "overnight": res["overnight"],
        "trade_log": res["trade_log"],
    }


def choose_cutoff(train_df):
    """Choose by train return, with minimum trade count and stable tie-breaks."""
    q = train_df[train_df["trades"] >= MIN_TRAIN_TRADES].copy()
    if q.empty:
        q = train_df.copy()

    # Primary: net return. Then lower MDD, then PF, then more trades.
    q = q.sort_values(
        ["return_pct", "mdd_pct", "PF", "trades"],
        ascending=[False, False, False, False],
    )
    return int(q.iloc[0]["cutoff_minute"])


def print_compact(title, rows):
    df = pd.DataFrame(rows)
    cols = [
        "cutoff", "return_pct", "mdd_pct", "trades", "winrate_pct", "PF", "avg_trade_pct"
    ]
    print(f"\n[{title}]")
    if df.empty:
        print("거래 없음")
    else:
        print(df[cols].round(4).to_string(index=False))
    return df


def main():
    print("=" * 126)
    print("🚀 USA G1 ENTRY CUTOFF REFINEMENT + WALK-FORWARD - KIS REALISTIC COST")
    print("=" * 126)
    print("고정: ST12/3.5 + Context3/4 + ATR1.25 + 25% + OPEN75분 + Flip<=50분")
    print("고정: confirmation=0 + regime 최대1회 + no overnight + no same-bar")
    print(f"KIS 왕복비용 = {KIS_COST_PCT*100:.5f}%")
    print("미세 탐색 cutoff(ET):", [hhmm(x) for x in CUT_OFF_MINUTES])
    print("최소 train 거래수:", MIN_TRAIN_TRADES)
    print("=" * 126)

    z = add_flip_info(build_signals(prepare())).copy()

    # ------------------------------------------------------------------
    # FULL fine sweep
    # ------------------------------------------------------------------
    full_rows = []
    full_logs = []

    print("\n[1] FULL 미세 cutoff sweep")
    for cutoff in CUT_OFF_MINUTES:
        r = metrics_from_result(run_backtest(z, cutoff))
        full_rows.append({k: v for k, v in r.items() if k != "trade_log"})
        full_logs.append(r["trade_log"])
        print(
            f"{r['cutoff']:>5} | ret={r['return_pct']:>7.3f}% | MDD={r['mdd_pct']:>7.3f}% | "
            f"trades={r['trades']:>3} | WR={r['winrate_pct']:>6.2f}% | PF={r['PF']:>6.3f} | "
            f"avg={r['avg_trade_pct']:>7.3f}%"
        )

    full_df = pd.DataFrame(full_rows)

    # ------------------------------------------------------------------
    # Walk-forward
    # ------------------------------------------------------------------
    wf_selection_rows = []
    wf_test_rows = []
    wf_test_logs = []

    print("\n" + "=" * 126)
    print("[2] WALK-FORWARD")
    print("=" * 126)

    continuous_equity = INITIAL
    continuous_peak = INITIAL
    continuous_mdd = 0.0

    for fold in FOLDS:
        train_rows = []
        for cutoff in CUT_OFF_MINUTES:
            rr = metrics_from_result(
                run_backtest(
                    z,
                    cutoff,
                    start_ny=fold["train_start"],
                    end_ny=fold["train_end"],
                )
            )
            train_rows.append({k: v for k, v in rr.items() if k != "trade_log"})
        train_df = pd.DataFrame(train_rows)

        selected_cutoff = choose_cutoff(train_df)
        selected = train_df[train_df["cutoff_minute"] == selected_cutoff].iloc[0]

        test_res = metrics_from_result(
            run_backtest(
                z,
                selected_cutoff,
                start_ny=fold["test_start"],
                end_ny=fold["test_end"],
            )
        )

        # Because each run starts from INITIAL by design, combine test fold returns
        # on a continuous equity curve without resetting capital.
        fold_growth = test_res["return_pct"] / 100.0
        continuous_equity *= (1.0 + fold_growth)
        continuous_peak = max(continuous_peak, continuous_equity)
        # Fold-level MDD is measured from fold-start equity. For a conservative
        # continuous summary, include the worst fold drawdown scaled to account size.
        if continuous_peak > 0:
            # Conservative reference: combine the fold result while keeping the
            # continuous equity curve monotonic across fold boundaries.
            fold_mdd = test_res["mdd_pct"] / 100.0
            fold_equity_trough = continuous_equity / (1.0 + fold_growth)
            # Approximate trough relative to the equity peak entering the fold.
            approx_trough = (fold_equity_trough * (1.0 + fold_mdd))
            continuous_mdd = min(
                continuous_mdd,
                (approx_trough / continuous_peak) - 1.0,
            )

        wf_selection_rows.append({
            "fold": fold["name"],
            "train_end": fold["train_end"],
            "selected_cutoff": hhmm(selected_cutoff),
            "selected_cutoff_minute": selected_cutoff,
            "train_return_pct": float(selected["return_pct"]),
            "train_mdd_pct": float(selected["mdd_pct"]),
            "train_trades": int(selected["trades"]),
            "train_PF": float(selected["PF"]),
            "test_return_pct": float(test_res["return_pct"]),
            "test_mdd_pct": float(test_res["mdd_pct"]),
            "test_trades": int(test_res["trades"]),
            "test_winrate_pct": float(test_res["winrate_pct"]),
            "test_PF": float(test_res["PF"]),
            "test_avg_trade_pct": float(test_res["avg_trade_pct"]),
            "test_ATR_exits": int(test_res["ATR_exits"]),
            "test_MARKET_CLOSE": int(test_res["MARKET_CLOSE"]),
        })

        if not test_res["trade_log"].empty:
            x = test_res["trade_log"].copy()
            x["fold"] = fold["name"]
            x["selected_cutoff"] = hhmm(selected_cutoff)
            wf_test_logs.append(x)

        print("\n" + "-" * 126)
        print(f"{fold['name']}: train <= {fold['train_end'].date()} | test {fold['test_start'].date()}~{fold['test_end'].date()}")
        print(
            f"선택 cutoff = {hhmm(selected_cutoff)} | "
            f"TRAIN ret={selected['return_pct']:.3f}% | MDD={selected['mdd_pct']:.3f}% | "
            f"trades={int(selected['trades'])} | PF={selected['PF']:.3f}"
        )
        print(
            f"TEST  ret={test_res['return_pct']:.3f}% | MDD={test_res['mdd_pct']:.3f}% | "
            f"trades={test_res['trades']} | WR={test_res['winrate_pct']:.2f}% | PF={test_res['PF']:.3f}"
        )
        print("TRAIN 후보")
        train_show = train_df[["cutoff", "return_pct", "mdd_pct", "trades", "PF"]].copy()
        print(train_show.round(4).to_string(index=False))

    wf_sel_df = pd.DataFrame(wf_selection_rows)
    wf_test_df = pd.concat(wf_test_logs, ignore_index=True) if wf_test_logs else pd.DataFrame()

    total_test_return = (continuous_equity / INITIAL - 1.0) * 100.0

    print("\n" + "=" * 126)
    print("[3] WALK-FORWARD 요약")
    print("=" * 126)
    print(wf_sel_df.to_string(index=False))
    print("\n연속 WF 가상 자산 =", round(continuous_equity))
    print(f"연속 WF 누적수익률 = {total_test_return:.3f}%")
    print(f"연속 WF MDD 참고값(근사) = {continuous_mdd*100:.3f}%")

    # ------------------------------------------------------------------
    # Stability summary: how often each cutoff is selected and how its
    # 3-fold test outcomes behaved when selected.
    # ------------------------------------------------------------------
    stab = []
    for cutoff in CUT_OFF_MINUTES:
        s = wf_sel_df[wf_sel_df["selected_cutoff_minute"] == cutoff]
        stab.append({
            "cutoff": hhmm(cutoff),
            "selected_folds": int(len(s)),
            "test_return_sum_pct": float(s["test_return_pct"].sum()) if not s.empty else 0.0,
            "test_return_avg_pct": float(s["test_return_pct"].mean()) if not s.empty else np.nan,
            "test_positive_folds": int((s["test_return_pct"] > 0).sum()) if not s.empty else 0,
        })
    stab_df = pd.DataFrame(stab)
    print("\n[4] cutoff 선택 안정성")
    print(stab_df.to_string(index=False))

    # ------------------------------------------------------------------
    # Baseline 15:45 for comparison across the exact same WF folds.
    # ------------------------------------------------------------------
    baseline_rows = []
    for fold in FOLDS:
        b = metrics_from_result(
            run_backtest(
                z,
                15 * 60 + 45,
                start_ny=fold["test_start"],
                end_ny=fold["test_end"],
            )
        )
        baseline_rows.append({
            "fold": fold["name"],
            "cutoff": "15:45",
            "return_pct": b["return_pct"],
            "mdd_pct": b["mdd_pct"],
            "trades": b["trades"],
            "PF": b["PF"],
        })

    baseline_df = pd.DataFrame(baseline_rows)
    print("\n[5] 동일 WF test 구간 기준 baseline 15:45")
    print(baseline_df.round(4).to_string(index=False))
    print(f"baseline 3-fold 합계(단순 합): {baseline_df['return_pct'].sum():.3f}%")

    # ------------------------------------------------------------------
    # Save
    # ------------------------------------------------------------------
    full_path = "USA_G1_ENTRY_CUTOFF_REFINEMENT_FULL_KIS.csv"
    wf_path = "USA_G1_ENTRY_CUTOFF_REFINEMENT_WF_KIS.csv"
    stab_path = "USA_G1_ENTRY_CUTOFF_REFINEMENT_STABILITY_KIS.csv"
    baseline_path = "USA_G1_ENTRY_CUTOFF_REFINEMENT_BASELINE_KIS.csv"
    trades_path = "USA_G1_ENTRY_CUTOFF_REFINEMENT_WF_TRADES_KIS.csv"

    full_df.to_csv(full_path, index=False, encoding="utf-8-sig")
    wf_sel_df.to_csv(wf_path, index=False, encoding="utf-8-sig")
    stab_df.to_csv(stab_path, index=False, encoding="utf-8-sig")
    baseline_df.to_csv(baseline_path, index=False, encoding="utf-8-sig")
    wf_test_df.to_csv(trades_path, index=False, encoding="utf-8-sig")

    print("\n저장:")
    print(full_path)
    print(wf_path)
    print(stab_path)
    print(baseline_path)
    print(trades_path)
    print("\n✅ 확인: same-bar=0 / overnight=0이어야 합니다.")


if __name__ == "__main__":
    main()
