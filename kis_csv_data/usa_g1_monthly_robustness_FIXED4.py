#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA G1 MONTHLY ROBUSTNESS TEST - FIXED4

기준:
- ST 12/3.5
- Context 2/4
- ATR 1.5x
- position 25%
- no overnight
- no same-bar re-entry

목적:
- 75분 진입 지연이 특정 월 몇 개에만 의존하는지 확인
- 70/75/80/85/90분을 동일 조건으로 각 NY 월별 독립 백테스트
- 월별 return / MDD / PF / trades / winrate를 비교
- 75분의 월별 승패와 평균을 별도로 출력

주의:
- 월별 백테스트는 신호를 전체 기간에서 먼저 계산한 뒤 월 구간만 잘라 실행한다.
- 따라서 Supertrend/Context 초기 워밍업 손실을 줄이면서 월간 성능을 비교할 수 있다.
- 각 월은 INITIAL 자산에서 독립적으로 계산되므로 월별 return은 실제 누적계좌곡선이 아니라
  "동일한 초기자산을 가정한 월별 독립 성능"이다.
"""

from pathlib import Path
import importlib.util
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
CANDIDATES = [
    BASE / "usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY.py",
    BASE / "usa_g1_union_timeline_backtest_ET_FIXED3_FIXED_ATR_NO_OVERNIGHT.py",
    BASE / "usa_g1_union_timeline_backtest_ET_FIXED2_NO_OVERNIGHT.py",
    Path.home() / "src/trading/usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY.py",
]

INITIAL = 10_000_000.0
DELAYS = [70, 75, 80, 85, 90]


def load_module():
    for p in CANDIDATES:
        if p.exists():
            spec = importlib.util.spec_from_file_location("usa_g1_base", str(p))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            print(f"백테스트 파일: {p}")
            return mod
    raise FileNotFoundError("FIXED4 백테스트 파일을 찾지 못했습니다.")


def ensure_time_ny(z):
    z = z.copy()
    if "time_ny" not in z.columns:
        dt = pd.to_datetime(z["dt"])
        if getattr(dt.dt, "tz", None) is None:
            dt = dt.dt.tz_localize("UTC")
        z["time_ny"] = dt.dt.tz_convert("America/New_York")
    return z


def apply_entry_delay(z, delay_min):
    z = ensure_time_ny(z)
    gate = z["gate_2of4"].astype(bool).copy()
    ny = z["time_ny"]
    # 매 NY 거래일 09:30 + delay_min 이후부터 신규진입 허용.
    start = ny.dt.normalize() + pd.Timedelta(hours=9, minutes=30)
    cutoff = start + pd.Timedelta(minutes=delay_min)
    allow = ny >= cutoff
    z["gate_2of4_delay"] = gate & allow
    return z


def metrics(result, delay, month):
    return {
        "month": month,
        "delay_min": delay,
        "final_asset": result.get("final_asset", np.nan),
        "return_pct": result.get("return_pct", np.nan),
        "mdd_pct": result.get("mdd_pct", np.nan),
        "trades": result.get("trades", 0),
        "winrate_pct": result.get("winrate_pct", np.nan),
        "pf": np.nan,
        "atr_exits": result.get("atr_exits", 0),
        "market_close": result.get("market_close_exits", 0),
        "overnight": np.nan,
        "same_bar": np.nan,
        "avg_trade_pct": np.nan,
    }


def trade_metrics(result):
    tdf = result.get("trade_log")
    if tdf is None or tdf.empty:
        return 0.0, 0, 0.0, 0
    r = pd.to_numeric(tdf["return_pct"], errors="coerce").dropna()
    wins = r[r > 0]
    losses = r[r <= 0]
    gross_profit = wins.sum()
    gross_loss = -losses.sum()
    pf = float(gross_profit / gross_loss) if gross_loss > 0 else np.inf
    avg_trade = float(r.mean()) if len(r) else 0.0
    overnight = int(tdf["overnight"].sum()) if "overnight" in tdf.columns else 0
    same_bar = int(((tdf["entry_time"] == tdf["exit_time"]) if "entry_time" in tdf.columns else pd.Series(dtype=bool)).sum())
    return pf, avg_trade, overnight, same_bar


def main():
    print("=" * 100)
    print("USA G1 MONTHLY ROBUSTNESS TEST - FIXED4")
    print("=" * 100)
    print("기준: ST 12/3.5 + Context 2/4 + ATR 1.5x + position 25% + no overnight + no same-bar")
    print("월별 비교: 70 / 75 / 80 / 85 / 90분")

    mod = load_module()
    z = ensure_time_ny(mod.build_signals(mod.prepare()))

    print(f"Master rows = {len(z):,}")
    print(f"기간 = {z['time_ny'].min()} ~ {z['time_ny'].max()}")

    # 월별 NY date 기준
    z["month_key"] = z["time_ny"].dt.to_period("M").astype(str)
    months = sorted(z["month_key"].dropna().unique())

    rows = []
    for month in months:
        zm = z[z["month_key"] == month].copy()
        if zm.empty:
            continue

        print("\n" + "-" * 100)
        print(f"월 = {month} | rows={len(zm):,} | {zm['time_ny'].min()} ~ {zm['time_ny'].max()}")

        for delay in DELAYS:
            z2 = apply_entry_delay(zm, delay)
            try:
                result = mod.run_backtest(
                    z2,
                    "gate_2of4_delay",
                    position_size=0.25,
                    stop_atr_mult=1.5,
                    cost_pct=0.0,
                    exit_mode=None,
                    cooldown_bars=0,
                )
            except Exception as e:
                print(f"  {delay:>3}분 ERROR: {e}")
                continue

            pf, avg_trade, overnight, same_bar = trade_metrics(result)
            rows.append({
                "month": month,
                "delay_min": delay,
                "final_asset": result.get("final_asset", np.nan),
                "return_pct": result.get("return_pct", np.nan),
                "mdd_pct": result.get("mdd_pct", np.nan),
                "trades": result.get("trades", 0),
                "winrate_pct": result.get("winrate_pct", np.nan),
                "PF": pf,
                "ATR_exits": result.get("atr_exits", 0),
                "MARKET_CLOSE": result.get("market_close_exits", 0),
                "avg_trade_pct": avg_trade,
                "overnight": overnight,
                "same_bar": same_bar,
            })
            print(
                f"  {delay:>3}분 | ret={result.get('return_pct', np.nan):+.3f}% "
                f"| MDD={result.get('mdd_pct', np.nan):+.3f}% "
                f"| trades={result.get('trades', 0):3d} "
                f"| win={result.get('winrate_pct', np.nan):.2f}% "
                f"| PF={pf:.3f}"
            )

    df = pd.DataFrame(rows)
    if df.empty:
        raise RuntimeError("월별 결과가 없습니다.")

    # 월별/지연별 집계
    summary = []
    for delay in DELAYS:
        d = df[df["delay_min"] == delay]
        pos_months = int((d["return_pct"] > 0).sum())
        neg_months = int((d["return_pct"] <= 0).sum())
        summary.append({
            "delay_min": delay,
            "months": len(d),
            "positive_months": pos_months,
            "negative_months": neg_months,
            "positive_month_ratio_pct": 100 * pos_months / len(d) if len(d) else np.nan,
            "mean_month_return_pct": d["return_pct"].mean(),
            "median_month_return_pct": d["return_pct"].median(),
            "worst_month_pct": d["return_pct"].min(),
            "best_month_pct": d["return_pct"].max(),
            "mean_mdd_pct": d["mdd_pct"].mean(),
            "worst_mdd_pct": d["mdd_pct"].min(),
            "mean_PF": d["PF"].replace([np.inf, -np.inf], np.nan).mean(),
            "total_trades": int(d["trades"].sum()),
        })

    summary_df = pd.DataFrame(summary)

    print("\n" + "=" * 100)
    print("[1] 월별 강건성 요약")
    print(summary_df.to_string(index=False, float_format=lambda x: f"{x:.3f}"))

    print("\n" + "=" * 100)
    print("[2] 월별 수익률 표")
    pivot = df.pivot(index="month", columns="delay_min", values="return_pct")
    print(pivot.to_string(float_format=lambda x: f"{x:+.3f}%"))

    print("\n" + "=" * 100)
    print("[3] 75분 월별 상세")
    detail = df[df["delay_min"] == 75].copy()
    print(detail[[
        "month", "return_pct", "mdd_pct", "trades", "winrate_pct", "PF",
        "ATR_exits", "MARKET_CLOSE", "avg_trade_pct"
    ]].to_string(index=False, float_format=lambda x: f"{x:.3f}"))

    print("\n" + "=" * 100)
    print("[4] 검증")
    print(f"✅ same-bar 합계 = {int(df['same_bar'].sum())}")
    print(f"✅ overnight 합계 = {int(df['overnight'].sum())}")

    df.to_csv(BASE / "USA_G1_MONTHLY_ROBUSTNESS_DETAIL.csv", index=False)
    summary_df.to_csv(BASE / "USA_G1_MONTHLY_ROBUSTNESS_SUMMARY.csv", index=False)
    print("\n저장:")
    print(BASE / "USA_G1_MONTHLY_ROBUSTNESS_DETAIL.csv")
    print(BASE / "USA_G1_MONTHLY_ROBUSTNESS_SUMMARY.csv")


if __name__ == "__main__":
    main()
