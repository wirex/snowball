#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 - 6 CANDIDATE MONTHLY + WALK-FORWARD OOS
================================================

목적
----
앞선 2D robustness 결과에서 살아남은 6개 조합을 대상으로:

1) 월별 독립 OOS 성과 비교
2) 월별 순차 Walk-Forward
   - 각 검증월 직전까지의 TRAIN 구간에서 6개 후보를 비교
   - 선택 기준은 TRAIN 누적수익률, 동률/유사시 PF/평균거래를 보조 사용
   - 선택된 후보를 바로 다음 OOS 월에 적용
   - 월말 EOD에서 반드시 청산 (overnight=0)

중요
----
- 지표/ATR/ST/context는 전체 데이터에서 먼저 계산하므로 OOS 시작 전 워밍업을 확보한다.
- 실제 거래는 각 월 내부에서만 발생하므로 월별 수익률은 독립 월별 backtest로 계산할 수 있다.
- 최종 Walk-Forward equity는 각 월의 OOS return factor를 순차적으로 곱해 연속 자산으로 재구성한다.
- 같은 월 안에서 후보를 고르지 않는다. 반드시 이전 월까지의 TRAIN만 사용한다.

고정 조건
----------
- ST 12 / 3.5
- Context 3/4
- Position 25%
- OPEN delay 75분
- same ST regime 최대 1회
- no overnight
- no same-bar re-entry
- KIS 왕복비용 0.50206%

후보 6개
--------
(ATR 1.20, Flip 45)
(ATR 1.20, Flip 50)
(ATR 1.25, Flip 45)
(ATR 1.25, Flip 50)
(ATR 1.30, Flip 45)
(ATR 1.30, Flip 50)

월별 OOS
--------
2026-07 / 2026-08 / 2026-09

주의
----
현재 데이터의 OOS 마지막 날짜는 2026-09-15이므로 9월은 부분 월이다.
"""

from pathlib import Path
import math
import pandas as pd

from usa_g1_atr_flip_2d_robustness_KIS_FIXED4 import (
    prepare,
    build_signals,
    add_flip_info,
    run_backtest,
    INITIAL,
)

GATE_COL = "gate_3of4"
GATE_NAME = "3of4"
KIS_COST_PCT = 0.50206 / 100.0

CANDIDATES = [
    {"name": "A", "atr": 1.20, "flip": 45},
    {"name": "B", "atr": 1.20, "flip": 50},
    {"name": "C", "atr": 1.25, "flip": 45},
    {"name": "D", "atr": 1.25, "flip": 50},
    {"name": "E", "atr": 1.30, "flip": 45},
    {"name": "F", "atr": 1.30, "flip": 50},
]

# 검증 구간. 7월은 7/1~7/20이 TRAIN에 포함되고 7/21부터 첫 OOS가 된다.
OOS_MONTHS = [
    ("2026-07", "2026-07-21", "2026-07-31 23:59:59"),
    ("2026-08", "2026-08-01", "2026-08-31 23:59:59"),
    ("2026-09", "2026-09-01", "2026-09-15 23:59:59"),
]

# 월별 전체 데이터 기간은 첫 데이터부터 직전 월말까지 자동 구성.
DATA_START = "2026-05-22"


def ts_ny(s):
    return pd.Timestamp(s, tz="America/New_York")


def run_candidate(z, cand, start=None, end=None):
    r = run_backtest(
        z,
        flip_window_min=cand["flip"],
        gate_col=GATE_COL,
        atr_mult=cand["atr"],
        start_ny=start,
        end_ny=end,
    )
    return r


def summarize_result(r, candidate_name, period_type, period_name):
    return {
        "period_type": period_type,
        "period": period_name,
        "candidate": candidate_name,
        "ATR": float(r["atr_mult"]),
        "flip_min": int(r["flip_window_min"]),
        "return_pct": float(r["return_pct"]),
        "mdd_pct": float(r["mdd_pct"]),
        "trades": int(r["trades"]),
        "winrate_pct": float(r["winrate_pct"]),
        "PF": float(r["PF"]),
        "avg_gross_trade_pct": float(r["avg_gross_trade_pct"]),
        "avg_trade_pct": float(r["avg_trade_pct"]),
        "worst_trade_pct": float(r["worst_trade_pct"]),
        "ATR_exits": int(r["atr_exits"]),
        "MARKET_CLOSE": int(r["market_close_exits"]),
        "same_bar": int(r["same_bar"]),
        "overnight": int(r["overnight"]),
    }


def train_rank(df):
    """이전 기간 TRAIN에서 다음 후보를 선택한다.

    1순위: 누적 수익률
    2순위: PF
    3순위: 평균거래 수익률
    4순위: MDD가 덜 나쁜 후보
    5순위: 거래 수가 적당히 많은 후보(완전 저표본 방지)
    """
    d = df.copy()
    d["trade_ok"] = d["trades"] >= 5
    d.loc[~d["trade_ok"], "return_pct"] = -999.0
    d.loc[~d["trade_ok"], "PF"] = -999.0
    d.loc[~d["trade_ok"], "avg_trade_pct"] = -999.0

    d = d.sort_values(
        by=["return_pct", "PF", "avg_trade_pct", "mdd_pct", "trades"],
        ascending=[False, False, False, False, False],
    ).reset_index(drop=True)
    return d


def compound(initial, returns):
    equity = float(initial)
    for r in returns:
        equity *= 1.0 + float(r) / 100.0
    return equity


def main():
    print("=" * 115)
    print("🚀 USA G1 MONTHLY + WALK-FORWARD OOS - 6 CANDIDATES - KIS REALISTIC COST")
    print("=" * 115)
    print("고정: ST12/3.5 + Context3/4 + 25% + OPEN75분 + regime 1회 + no overnight + no same-bar")
    print(f"KIS 왕복비용 = {KIS_COST_PCT * 100:.5f}%")
    print("후보:", [(c["name"], c["atr"], c["flip"]) for c in CANDIDATES])
    print("월별 OOS = 2026-07-21~07-31, 08-01~08-31, 09-01~09-15")

    z = add_flip_info(build_signals(prepare()))
    z["time_ny"] = pd.to_datetime(z["dt"], utc=True).dt.tz_convert("America/New_York")

    data_start = z["time_ny"].min()
    data_end = z["time_ny"].max()
    print(f"\nMaster rows = {len(z):,}")
    print(f"기간 = {data_start} ~ {data_end}")

    monthly_rows = []
    train_rows = []
    wf_rows = []
    selected_names = []

    # ------------------------------------------------------------
    # 월별 독립 평가 + rolling train
    # ------------------------------------------------------------
    for month_name, oos_start_s, oos_end_s in OOS_MONTHS:
        oos_start = ts_ny(oos_start_s)
        oos_end = ts_ny(oos_end_s)
        # OOS가 시작되는 달의 1일 기준으로 그 전일까지 TRAIN
        train_end = oos_start.normalize() - pd.Timedelta(seconds=1)

        train_period_start = data_start
        train_period_end = train_end

        print("\n" + "=" * 115)
        print(f"📅 {month_name} | TRAIN <= {train_period_end} | OOS {oos_start} ~ {oos_end}")
        print("=" * 115)

        this_train = []
        this_oos = []

        for cand in CANDIDATES:
            tr = run_candidate(
                z,
                cand,
                start=train_period_start,
                end=train_period_end,
            )
            orr = run_candidate(
                z,
                cand,
                start=oos_start,
                end=oos_end,
            )

            tr_row = summarize_result(tr, cand["name"], "TRAIN", f"<= {month_name}-prev")
            oos_row = summarize_result(orr, cand["name"], "OOS", month_name)
            tr_row.update({"train_start": str(train_period_start), "train_end": str(train_period_end)})
            oos_row.update({"oos_start": str(oos_start), "oos_end": str(oos_end)})

            this_train.append(tr_row)
            this_oos.append(oos_row)
            train_rows.append(tr_row)
            monthly_rows.append(oos_row)

        train_df = pd.DataFrame(this_train)
        oos_df = pd.DataFrame(this_oos)

        ranked = train_rank(train_df)
        selected = ranked.iloc[0]
        sel_name = selected["candidate"]
        selected_names.append(sel_name)

        sel_oos = oos_df[oos_df["candidate"] == sel_name].iloc[0]

        wf_rows.append({
            "OOS_month": month_name,
            "selected_candidate": sel_name,
            "ATR": float(sel_oos["ATR"]),
            "flip_min": int(sel_oos["flip_min"]),
            "train_return_pct": float(selected["return_pct"]),
            "train_PF": float(selected["PF"]),
            "train_trades": int(selected["trades"]),
            "OOS_return_pct": float(sel_oos["return_pct"]),
            "OOS_mdd_pct": float(sel_oos["mdd_pct"]),
            "OOS_trades": int(sel_oos["trades"]),
            "OOS_winrate_pct": float(sel_oos["winrate_pct"]),
            "OOS_PF": float(sel_oos["PF"]),
            "OOS_avg_gross_trade_pct": float(sel_oos["avg_gross_trade_pct"]),
            "OOS_avg_trade_pct": float(sel_oos["avg_trade_pct"]),
            "same_bar": int(sel_oos["same_bar"]),
            "overnight": int(sel_oos["overnight"]),
        })

        print("\n[TRAIN ranking]")
        print(
            ranked[[
                "candidate", "ATR", "flip_min", "return_pct", "PF", "trades", "avg_trade_pct", "mdd_pct"
            ]].to_string(index=False, float_format=lambda x: f"{x:0.3f}")
        )

        print(f"\n✅ 선택: {sel_name} | ATR={sel_oos['ATR']:.2f}x | flip={int(sel_oos['flip_min'])}분")
        print(
            f"OOS {month_name}: 수익률={sel_oos['return_pct']:.3f}% | "
            f"MDD={sel_oos['mdd_pct']:.3f}% | 거래={int(sel_oos['trades'])} | "
            f"승률={sel_oos['winrate_pct']:.2f}% | PF={sel_oos['PF']:.3f} | "
            f"평균순수익={sel_oos['avg_trade_pct']:.3f}%"
        )

    monthly_df = pd.DataFrame(monthly_rows)
    train_all_df = pd.DataFrame(train_rows)
    wf_df = pd.DataFrame(wf_rows)

    # ------------------------------------------------------------
    # 6개 후보별 순차 월별 compound 성과
    # ------------------------------------------------------------
    candidate_summary = []
    for cand in CANDIDATES:
        d = monthly_df[monthly_df["candidate"] == cand["name"]].sort_values("period")
        rets = d["return_pct"].tolist()
        eq = compound(INITIAL, rets)
        positive_months = int((d["return_pct"] > 0).sum())
        candidate_summary.append({
            "candidate": cand["name"],
            "ATR": cand["atr"],
            "flip_min": cand["flip"],
            "final_equity_from_months": eq,
            "compound_return_pct": (eq / INITIAL - 1) * 100,
            "positive_months": positive_months,
            "months": len(rets),
            "mean_month_return_pct": float(d["return_pct"].mean()),
            "worst_month_return_pct": float(d["return_pct"].min()),
            "mean_month_mdd_pct": float(d["mdd_pct"].mean()),
            "worst_month_mdd_pct": float(d["mdd_pct"].min()),
            "total_trades": int(d["trades"].sum()),
            "same_bar": int(d["same_bar"].sum()),
            "overnight": int(d["overnight"].sum()),
        })
    candidate_summary_df = pd.DataFrame(candidate_summary)

    # ------------------------------------------------------------
    # 진짜 Walk-Forward 연속 자산 재구성
    # ------------------------------------------------------------
    wf_equity = INITIAL
    wf_peak = wf_equity
    wf_mdd = 0.0
    wf_trace = []

    for _, row in wf_df.iterrows():
        wf_equity *= 1.0 + float(row["OOS_return_pct"]) / 100.0
        wf_peak = max(wf_peak, wf_equity)
        wf_mdd = min(wf_mdd, wf_equity / wf_peak - 1.0)
        wf_trace.append({
            "OOS_month": row["OOS_month"],
            "selected_candidate": row["selected_candidate"],
            "ATR": row["ATR"],
            "flip_min": row["flip_min"],
            "start_equity": wf_equity / (1.0 + float(row["OOS_return_pct"]) / 100.0),
            "OOS_return_pct": row["OOS_return_pct"],
            "end_equity": wf_equity,
            "running_MDD_pct": wf_mdd * 100.0,
            "OOS_PF": row["OOS_PF"],
            "OOS_trades": row["OOS_trades"],
        })
    wf_trace_df = pd.DataFrame(wf_trace)

    print("\n" + "=" * 115)
    print("[1] 월별 OOS - 6개 후보")
    print("=" * 115)
    print(
        monthly_df[[
            "period", "candidate", "ATR", "flip_min",
            "return_pct", "mdd_pct", "trades", "winrate_pct", "PF", "avg_trade_pct"
        ]].sort_values(["period", "candidate"]).to_string(
            index=False,
            float_format=lambda x: f"{x:0.3f}"
        )
    )

    print("\n" + "=" * 115)
    print("[2] 후보별 OOS 누적 비교")
    print("=" * 115)
    print(
        candidate_summary_df[[
            "candidate", "ATR", "flip_min", "compound_return_pct",
            "positive_months", "months", "mean_month_return_pct",
            "worst_month_return_pct", "mean_month_mdd_pct",
            "worst_month_mdd_pct", "total_trades"
        ]].sort_values("compound_return_pct", ascending=False).to_string(
            index=False,
            float_format=lambda x: f"{x:0.3f}"
        )
    )

    print("\n" + "=" * 115)
    print("[3] WALK-FORWARD 선택 결과")
    print("=" * 115)
    print(
        wf_df.to_string(
            index=False,
            float_format=lambda x: f"{x:0.3f}"
        )
    )

    print("\n" + "=" * 115)
    print("[4] WALK-FORWARD 연속 자산")
    print("=" * 115)
    print(wf_trace_df.to_string(index=False, float_format=lambda x: f"{x:0.3f}"))

    print("\n" + "=" * 115)
    print("[5] 최종 검증")
    print("=" * 115)
    print(f"WF 최종자산 = {wf_equity:,.0f}원")
    print(f"WF 총수익률 = {(wf_equity / INITIAL - 1) * 100:.3f}%")
    print(f"WF MDD      = {wf_mdd * 100:.3f}%")
    print(f"선택 순서    = {' → '.join(selected_names)}")
    print(f"same-bar 합계 = {int(wf_df['same_bar'].sum())}")
    print(f"overnight 합계 = {int(wf_df['overnight'].sum())}")

    # 저장
    out_monthly = Path("USA_G1_WF6_MONTHLY_OOS_KIS.csv")
    out_train = Path("USA_G1_WF6_TRAIN.csv")
    out_wf = Path("USA_G1_WF6_WALKFORWARD.csv")
    out_summary = Path("USA_G1_WF6_CANDIDATE_SUMMARY.csv")
    out_trace = Path("USA_G1_WF6_EQUITY_TRACE.csv")

    monthly_df.to_csv(out_monthly, index=False)
    train_all_df.to_csv(out_train, index=False)
    wf_df.to_csv(out_wf, index=False)
    candidate_summary_df.to_csv(out_summary, index=False)
    wf_trace_df.to_csv(out_trace, index=False)

    print("\n저장:")
    print(out_monthly.resolve())
    print(out_train.resolve())
    print(out_wf.resolve())
    print(out_summary.resolve())
    print(out_trace.resolve())

    if int(wf_df["same_bar"].sum()) == 0 and int(wf_df["overnight"].sum()) == 0:
        print("\n✅ 모든 Walk-Forward OOS 조건 same-bar=0 / overnight=0")
    else:
        print("\n❌ Walk-Forward에서 same-bar 또는 overnight 발생")


if __name__ == "__main__":
    main()
