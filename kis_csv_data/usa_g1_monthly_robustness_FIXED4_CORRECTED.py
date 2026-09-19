#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA G1 MONTHLY ROBUSTNESS TEST - FIXED4 CORRECTED
=================================================
목적:
  기존 월별 분석의 "월별로 run_backtest를 따로 실행하며 INITIAL을 매번 리셋"하는
  방식을 제거하고, 전체 기간을 하나의 연속 백테스트로 실행한 뒤 실제 거래 순서를
  이용해 월별 성과를 복원한다.

기준:
  ST 12/3.5 + Context 2/4 + ATR 1.5x + position 25%
  no overnight + no same-bar re-entry

지연 후보:
  70 / 75 / 80 / 85 / 90분

추가:
  앞서 사용한 OOS 구간과 정확히 일치하는
  2026-07-21 ~ 2026-09-15 구간을 별도로 월별 분해한다.

중요:
  - 모든 신호/ATR은 전체 데이터에서 계산한 뒤 전체 기간을 연속 백테스트한다.
  - 월별 자산은 각 월마다 INITIAL로 재설정하지 않는다.
  - 현재 no-overnight 구조에서는 월 경계를 넘는 보유 거래가 없어
    거래별 순차 복원으로 월별 계좌수익률을 정확히 계산할 수 있다.
"""

from pathlib import Path
import importlib.util
import numpy as np
import pandas as pd

ROOT = Path.home() / "src" / "trading"
BACKTEST_FILE = ROOT / "usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY.py"
INITIAL = 10_000_000.0
POSITION_SIZE = 0.25
DELAYS = [70, 75, 80, 85, 90]
OOS_START = pd.Timestamp("2026-07-21", tz="America/New_York")
OOS_END = pd.Timestamp("2026-09-15 23:59:59", tz="America/New_York")


def load_module():
    if not BACKTEST_FILE.exists():
        raise FileNotFoundError(f"백테스트 파일 없음: {BACKTEST_FILE}")
    spec = importlib.util.spec_from_file_location("usa_g1_bt_fixed4", BACKTEST_FILE)
    if spec is None or spec.loader is None:
        raise RuntimeError("백테스트 모듈 로드 실패")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ensure_time_ny(z):
    z = z.copy()
    if "time_ny" not in z.columns:
        z["dt"] = pd.to_datetime(z["dt"], utc=True)
        z["time_ny"] = z["dt"].dt.tz_convert("America/New_York")
    else:
        z["time_ny"] = pd.to_datetime(z["time_ny"], utc=False)
        if z["time_ny"].dt.tz is None:
            z["time_ny"] = z["time_ny"].dt.tz_localize("America/New_York")
    return z


def apply_entry_delay(z, delay_min):
    z2 = z.copy()
    if "time_ny" not in z2.columns:
        z2 = ensure_time_ny(z2)

    # 09:30 ET 기준 delay분 이전의 신규진입만 차단.
    mins = (
        z2["time_ny"].dt.hour.astype(int) * 60
        + z2["time_ny"].dt.minute.astype(int)
    )
    cutoff = 9 * 60 + 30 + int(delay_min)

    gate = z2["gate_2of4"].astype(bool).copy()
    regular_day = z2["time_ny"].dt.hour.between(9, 15)
    before_cutoff = regular_day & (mins < cutoff)
    gate.loc[before_cutoff] = False

    z2["gate_2of4_delay"] = gate
    return z2


def reconstruct_trade_equity(tdf, position_size=POSITION_SIZE):
    """
    run_backtest의 자산 갱신 구조:
      qty = equity_before * position_size / entry_px
      equity += qty * entry_px * net_ret
            = equity_before * position_size * net_ret

    따라서 trade_log만으로도 실제 순차 계좌 자산을 정확히 복원할 수 있다.
    """
    if tdf is None or tdf.empty:
        return pd.DataFrame()

    x = tdf.copy()
    x["entry_time"] = pd.to_datetime(x["entry_time"], utc=True)
    x["exit_time"] = pd.to_datetime(x["exit_time"], utc=True)
    x = x.sort_values(["exit_time", "entry_time"]).reset_index(drop=True)

    equity = INITIAL
    rows = []

    for _, r in x.iterrows():
        ret = float(r.get("return_pct", 0.0)) / 100.0
        equity_before = equity
        pnl = equity_before * position_size * ret
        equity_after = equity_before + pnl

        rr = r.to_dict()
        rr["equity_before"] = equity_before
        rr["pnl"] = pnl
        rr["equity_after"] = equity_after
        rr["month"] = r["entry_time"].tz_convert("America/New_York").strftime("%Y-%m")
        rr["entry_date_ny"] = r["entry_time"].tz_convert("America/New_York").date()
        rr["exit_date_ny"] = r["exit_time"].tz_convert("America/New_York").date()
        rows.append(rr)
        equity = equity_after

    out = pd.DataFrame(rows)
    return out


def summarize_group(g):
    if g.empty:
        return None

    g = g.sort_values("exit_time")
    start_equity = float(g.iloc[0]["equity_before"])
    end_equity = float(g.iloc[-1]["equity_after"])
    ret = (end_equity / start_equity - 1.0) * 100.0

    r = pd.to_numeric(g["return_pct"], errors="coerce").dropna()
    wins = r[r > 0]
    losses = r[r <= 0]
    gross_profit = float(wins.sum())
    gross_loss = float(-losses.sum())
    pf = gross_profit / gross_loss if gross_loss > 0 else np.inf

    # 거래 종료 시점 기준의 계좌 equity MDD.
    eq = pd.to_numeric(g["equity_after"], errors="coerce")
    path = pd.concat([pd.Series([start_equity]), eq], ignore_index=True)
    running_peak = path.cummax()
    dd = path / running_peak - 1.0
    mdd = float(dd.min() * 100.0)

    return {
        "start_equity": start_equity,
        "end_equity": end_equity,
        "return_pct": ret,
        "mdd_pct": mdd,
        "trades": int(len(g)),
        "winrate_pct": float((r > 0).mean() * 100.0) if len(r) else 0.0,
        "PF": pf,
        "avg_trade_pct": float(r.mean()) if len(r) else 0.0,
        "worst_trade_pct": float(r.min()) if len(r) else 0.0,
        "best_trade_pct": float(r.max()) if len(r) else 0.0,
    }


def print_month_table(monthly, title):
    print("\n" + "=" * 100)
    print(title)
    print("=" * 100)
    if monthly.empty:
        print("데이터 없음")
        return

    pivot = monthly.pivot(index="month", columns="delay_min", values="return_pct")
    print("\n[월별 수익률]")
    print(pivot.to_string(float_format=lambda v: f"{v:+.3f}%"))

    print("\n[상세]")
    cols = [
        "delay_min", "month", "return_pct", "mdd_pct", "trades",
        "winrate_pct", "PF", "avg_trade_pct", "worst_trade_pct"
    ]
    print(monthly[cols].sort_values(["month", "delay_min"]).to_string(index=False))


def robustness_summary(monthly):
    rows = []
    for delay, g in monthly.groupby("delay_min"):
        pos = int((g["return_pct"] > 0).sum())
        neg = int((g["return_pct"] < 0).sum())
        rows.append({
            "delay_min": int(delay),
            "months": int(len(g)),
            "positive_months": pos,
            "negative_months": neg,
            "positive_month_ratio_pct": pos / len(g) * 100.0 if len(g) else 0.0,
            "mean_month_return_pct": float(g["return_pct"].mean()),
            "median_month_return_pct": float(g["return_pct"].median()),
            "worst_month_pct": float(g["return_pct"].min()),
            "best_month_pct": float(g["return_pct"].max()),
            "mean_mdd_pct": float(g["mdd_pct"].mean()),
            "worst_mdd_pct": float(g["mdd_pct"].min()),
            "mean_PF": float(g["PF"].replace([np.inf, -np.inf], np.nan).mean()),
            "total_trades": int(g["trades"].sum()),
        })
    return pd.DataFrame(rows).sort_values("delay_min")


def main():
    print("=" * 100)
    print("USA G1 MONTHLY ROBUSTNESS TEST - FIXED4 CORRECTED")
    print("=" * 100)
    print("기준: ST 12/3.5 + Context 2/4 + ATR 1.5x + position 25% + no overnight + no same-bar")
    print("월별 분석: 전체 연속 백테스트 후 거래별 자산 흐름 복원")
    print("지연: 70 / 75 / 80 / 85 / 90분")

    mod = load_module()
    z = mod.build_signals(mod.prepare())
    z = ensure_time_ny(z)

    print(f"Master rows = {len(z):,}")
    print(f"기간 = {z['time_ny'].min()} ~ {z['time_ny'].max()}")
    print("⚠️ 이번 버전은 월별로 INITIAL을 리셋하지 않습니다.")

    all_month_rows = []
    oos_month_rows = []
    all_trade_frames = []

    for delay in DELAYS:
        z2 = apply_entry_delay(z, delay)

        result = mod.run_backtest(
            z2,
            "gate_2of4_delay",
            position_size=POSITION_SIZE,
            stop_atr_mult=1.5,
            cost_pct=0.0,
            exit_mode=None,
            cooldown_bars=0,
        )

        tdf = reconstruct_trade_equity(result["trade_log"], POSITION_SIZE)
        if tdf.empty:
            continue

        tdf["delay_min"] = delay
        all_trade_frames.append(tdf)

        # 전체 기간 월별
        for month, g in tdf.groupby("month", sort=True):
            s = summarize_group(g)
            if s:
                all_month_rows.append({"delay_min": delay, "month": month, **s})

        # 앞서 OOS 테스트와 동일한 날짜 범위.
        entry_ny = tdf["entry_time"].dt.tz_convert("America/New_York")
        mask = (entry_ny >= OOS_START) & (entry_ny <= OOS_END)
        oos_tdf = tdf.loc[mask].copy()

        for month, g in oos_tdf.groupby("month", sort=True):
            s = summarize_group(g)
            if s:
                oos_month_rows.append({"delay_min": delay, "month": month, **s})

        print(
            f"\n{delay:>3}분 | 전체 ret={result['return_pct']:+.3f}% | "
            f"OOS(고정 7/21~9/15 진입기준 거래) 거래={len(oos_tdf)}"
        )

    all_monthly = pd.DataFrame(all_month_rows)
    oos_monthly = pd.DataFrame(oos_month_rows)

    print_month_table(all_monthly, "[1] 전체 기간 월별 - 연속 자산 기준")
    all_summary = robustness_summary(all_monthly)
    print("\n[전체 월별 강건성 요약]")
    print(all_summary.to_string(index=False))

    print_month_table(
        oos_monthly,
        "[2] OOS 정확 구간 월별 - 2026-07-21 ~ 2026-09-15"
    )
    oos_summary = robustness_summary(oos_monthly)
    print("\n[OOS 월별 강건성 요약]")
    print(oos_summary.to_string(index=False))

    if all_trade_frames:
        trades_all = pd.concat(all_trade_frames, ignore_index=True)
    else:
        trades_all = pd.DataFrame()

    if not trades_all.empty:
        check_overnight = int(trades_all.get("overnight", pd.Series(dtype=bool)).fillna(False).sum()) if "overnight" in trades_all else 0
        same_bar = int((trades_all["entry_time"] == trades_all["exit_time"]).sum())
        print("\n[3] 검증")
        print(f"✅ same-bar 합계 = {same_bar}")
        print(f"✅ overnight 합계 = {check_overnight}")

    out1 = ROOT / "USA_G1_MONTHLY_ROBUSTNESS_CORRECTED_DETAIL.csv"
    out2 = ROOT / "USA_G1_MONTHLY_ROBUSTNESS_CORRECTED_SUMMARY.csv"
    out3 = ROOT / "USA_G1_OOS_MONTHLY_ROBUSTNESS_CORRECTED_DETAIL.csv"
    out4 = ROOT / "USA_G1_OOS_MONTHLY_ROBUSTNESS_CORRECTED_SUMMARY.csv"
    out5 = ROOT / "USA_G1_MONTHLY_TRADE_EQUITY_RECONSTRUCTED.csv"

    all_monthly.to_csv(out1, index=False)
    all_summary.to_csv(out2, index=False)
    oos_monthly.to_csv(out3, index=False)
    oos_summary.to_csv(out4, index=False)
    trades_all.to_csv(out5, index=False)

    print("\n저장:")
    print(out1)
    print(out2)
    print(out3)
    print(out4)
    print(out5)


if __name__ == "__main__":
    main()
