#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA G1 - HTF REGIME FILTER TEST
================================
핵심 목적:
  기존 6개 ATR/Flip 파라미터를 더 최적화하지 않고,
  9월에 모든 후보가 동시에 손실난 공통 레짐 문제를 줄이는지 테스트한다.

고정 전략
----------
- ST 12 / 3.5
- Context 3/4
- ATR = 1.25x
- Flip window <= 50분
- Position 25%
- OPEN delay 75분
- 동일 ST regime 최대 1회
- no overnight / no same-bar
- KIS 왕복비용 0.50206%

레짐 필터
----------
NONE
NQ_60M       : 직전 완료 60분 NQ 수익률 방향이 ST와 일치
NQSOXX_60M   : NQ + SOXX 모두 ST와 일치
NQ_90M       : 직전 완료 90분 NQ 방향이 ST와 일치
NQSOXX_90M   : NQ + SOXX 모두 ST와 일치

모든 필터는 entry row에서 직전 완료값만 사용한다.
"""

from pathlib import Path
import numpy as np
import pandas as pd

from usa_g1_atr_flip_2d_robustness_KIS_FIXED4 import (
    prepare,
    build_signals,
    add_flip_info,
    run_backtest,
)

BASE_ATR = 1.25
BASE_FLIP = 50
BASE_GATE = "gate_3of4"
KIS_COST_PCT = 0.50206 / 100.0

OOS_MONTHS = [
    ("2026-07", "2026-07-21", "2026-07-31 23:59:59"),
    ("2026-08", "2026-08-01", "2026-08-31 23:59:59"),
    ("2026-09", "2026-09-01", "2026-09-15 23:59:59"),
]


def pf_from_trades(tdf):
    if tdf.empty:
        return 0.0
    w = tdf.loc[tdf["return_pct"] > 0, "return_pct"].sum()
    l = tdf.loc[tdf["return_pct"] < 0, "return_pct"].sum()
    if l == 0:
        return float("inf") if w > 0 else 0.0
    return float(w / abs(l))


def add_htf_filters(z):
    x = z.copy().sort_values("dt").reset_index(drop=True)
    x["dt"] = pd.to_datetime(x["dt"], utc=True)
    x["time_ny"] = x["dt"].dt.tz_convert("America/New_York")
    x["_date"] = x["time_ny"].dt.date

    # 직전 완료 master row만 사용: 60/90분 momentum을 한 칸 shift.
    # 현재 row의 signal은 st_prev를 쓰므로, filter도 같은 정보 시점으로 정렬한다.
    x["nq_ret60_raw"] = x["nq"].pct_change(12)
    x["soxx_ret60_raw"] = x["soxx"].pct_change(12)
    x["nq_ret90_raw"] = x["nq"].pct_change(18)
    x["soxx_ret90_raw"] = x["soxx"].pct_change(18)

    x["nq_ret60_prev"] = x["nq_ret60_raw"].shift(1)
    x["soxx_ret60_prev"] = x["soxx_ret60_raw"].shift(1)
    x["nq_ret90_prev"] = x["nq_ret90_raw"].shift(1)
    x["soxx_ret90_prev"] = x["soxx_ret90_raw"].shift(1)

    st = x["st_prev"]

    x["filter_none"] = True
    x["filter_nq60"] = (
        st.ne(0) & x["nq_ret60_prev"].notna()
        & (np.sign(x["nq_ret60_prev"]) == st)
    )
    x["filter_nqsoxx60"] = (
        st.ne(0)
        & x["nq_ret60_prev"].notna()
        & x["soxx_ret60_prev"].notna()
        & (np.sign(x["nq_ret60_prev"]) == st)
        & (np.sign(x["soxx_ret60_prev"]) == st)
    )
    x["filter_nq90"] = (
        st.ne(0) & x["nq_ret90_prev"].notna()
        & (np.sign(x["nq_ret90_prev"]) == st)
    )
    x["filter_nqsoxx90"] = (
        st.ne(0)
        & x["nq_ret90_prev"].notna()
        & x["soxx_ret90_prev"].notna()
        & (np.sign(x["nq_ret90_prev"]) == st)
        & (np.sign(x["soxx_ret90_prev"]) == st)
    )

    filters = {
        "NONE": "filter_none",
        "NQ_60M": "filter_nq60",
        "NQSOXX_60M": "filter_nqsoxx60",
        "NQ_90M": "filter_nq90",
        "NQSOXX_90M": "filter_nqsoxx90",
    }

    # 기존 gate와 HTF filter의 교집합을 실제 gate로 생성.
    for name, col in filters.items():
        gate_name = f"gate_htf_{col}"
        x[gate_name] = x[BASE_GATE].fillna(False) & x[col].fillna(False)

    return x, filters


def result_dict(r, name, period):
    return {
        "period": period,
        "filter": name,
        "ATR": BASE_ATR,
        "flip_min": BASE_FLIP,
        "return_pct": r["return_pct"],
        "mdd_pct": r["mdd_pct"],
        "trades": r["trades"],
        "winrate_pct": r["winrate_pct"],
        "PF": r["PF"],
        "avg_gross_trade_pct": r["avg_gross_trade_pct"],
        "avg_trade_pct": r["avg_trade_pct"],
        "worst_trade_pct": r["worst_trade_pct"],
        "ATR_exits": r["atr_exits"],
        "MARKET_CLOSE": r["market_close_exits"],
        "same_bar": r["same_bar"],
        "overnight": r["overnight"],
    }


def main():
    print("=" * 110)
    print("🚀 USA G1 HTF REGIME FILTER TEST - KIS REALISTIC COST")
    print("=" * 110)
    print(f"고정: ST12/3.5 + Context3/4 + ATR{BASE_ATR:.2f}x + 25% + OPEN75분 + flip<={BASE_FLIP}분")
    print("고정: 같은 ST regime 최대 1회 + no overnight + no same-bar")
    print(f"KIS 왕복비용 = {KIS_COST_PCT * 100:.5f}%")
    print("필터: NONE / NQ_60M / NQSOXX_60M / NQ_90M / NQSOXX_90M")

    z = add_flip_info(build_signals(prepare()))
    z, filters = add_htf_filters(z)

    full_rows = []
    monthly_rows = []

    for name, gate_col in filters.items():
        r = run_backtest(
            z,
            BASE_FLIP,
            gate_col=f"gate_htf_{gate_col}",
            atr_mult=BASE_ATR,
        )
        full_rows.append(result_dict(r, name, "FULL"))

        print("\n" + "-" * 110)
        print(f"▶ FULL | {name}")
        print(
            f"수익률={r['return_pct']:.3f}% | MDD={r['mdd_pct']:.3f}% | 거래={r['trades']} | "
            f"승률={r['winrate_pct']:.2f}% | PF={r['PF']:.3f} | "
            f"평균순수익={r['avg_trade_pct']:.3f}% | 평균총수익={r['avg_gross_trade_pct']:.3f}%"
        )

        for month, start_s, end_s in OOS_MONTHS:
            start = pd.Timestamp(start_s, tz="America/New_York")
            end = pd.Timestamp(end_s, tz="America/New_York")
            rr = run_backtest(
                z,
                BASE_FLIP,
                gate_col=f"gate_htf_{gate_col}",
                atr_mult=BASE_ATR,
                start_ny=start,
                end_ny=end,
            )
            row = result_dict(rr, name, month)
            monthly_rows.append(row)
            print(
                f"   OOS {month}: ret={rr['return_pct']:.3f}% | MDD={rr['mdd_pct']:.3f}% | "
                f"trades={rr['trades']} | PF={rr['PF']:.3f} | avg_net={rr['avg_trade_pct']:.3f}%"
            )

    fdf = pd.DataFrame(full_rows)
    mdf = pd.DataFrame(monthly_rows)

    print("\n" + "=" * 110)
    print("[FULL 비교]")
    print(fdf.to_string(index=False, float_format=lambda x: f"{x:.3f}"))

    print("\n" + "=" * 110)
    print("[월별 OOS 비교]")
    print(mdf.to_string(index=False, float_format=lambda x: f"{x:.3f}"))

    print("\n[9월 집중 비교]")
    sep = mdf[mdf["period"] == "2026-09"].sort_values("return_pct", ascending=False)
    print(sep[["filter", "return_pct", "mdd_pct", "trades", "winrate_pct", "PF", "avg_gross_trade_pct", "avg_trade_pct"]].to_string(index=False, float_format=lambda x: f"{x:.3f}"))

    print("\n[검증]")
    print("✅ FULL same-bar:", int(fdf["same_bar"].sum()))
    print("✅ FULL overnight:", int(fdf["overnight"].sum()))
    print("✅ MONTHLY same-bar:", int(mdf["same_bar"].sum()))
    print("✅ MONTHLY overnight:", int(mdf["overnight"].sum()))

    out_full = Path("USA_G1_HTF_REGIME_FILTER_KIS_FULL.csv")
    out_monthly = Path("USA_G1_HTF_REGIME_FILTER_KIS_MONTHLY_OOS.csv")
    fdf.to_csv(out_full, index=False)
    mdf.to_csv(out_monthly, index=False)

    print("\n저장:")
    print(out_full.resolve())
    print(out_monthly.resolve())


if __name__ == "__main__":
    main()
