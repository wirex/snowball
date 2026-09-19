#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 TREND FILTER SWEEP - KIS REALISTIC COST
================================================

현재까지 검증된 시간 cutoff = 12:00 ET를 고정하고,
9월 residual 손실을 줄이는지 보기 위해 '추세 강도/횡보' 필터만 테스트한다.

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
- ADX(5m) threshold sweep
- Choppiness Index(5m) threshold sweep

중요:
- Entry는 기존처럼 현재 봉 open에 체결하지만 signal/context는 이전 완료봉 기준.
- 따라서 ADX/CHOP도 이전 완료봉 값(adx_prev/chop_prev)만 사용한다.
- 결과는 '필터 발견' 목적이며 작은 OOS 표본 때문에 특정 threshold를 확정하지 않는다.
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

INITIAL = 10_000_000.0
FIXED_CUTOFF = 12 * 60
OOS_START = pd.Timestamp("2026-07-21", tz="America/New_York")
OOS_END = pd.Timestamp("2026-09-15 23:59:59", tz="America/New_York")

ADX_THRESHOLDS = [10, 12, 14, 16, 18, 20, 22, 25, 30]
CHOP_THRESHOLDS = [70, 65, 60, 55, 50, 45, 40]


def calc_adx(df, period=14):
    high = pd.to_numeric(df["soxl_high"], errors="coerce")
    low = pd.to_numeric(df["soxl_low"], errors="coerce")
    close = pd.to_numeric(df["soxl"], errors="coerce")

    prev_close = close.shift(1)
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = pd.Series(
        np.where((up_move > down_move) & (up_move > 0), up_move, 0.0),
        index=df.index,
        dtype=float,
    )
    minus_dm = pd.Series(
        np.where((down_move > up_move) & (down_move > 0), down_move, 0.0),
        index=df.index,
        dtype=float,
    )

    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    alpha = 1.0 / period
    atr = tr.ewm(alpha=alpha, min_periods=period, adjust=False).mean()
    plus_sm = plus_dm.ewm(alpha=alpha, min_periods=period, adjust=False).mean()
    minus_sm = minus_dm.ewm(alpha=alpha, min_periods=period, adjust=False).mean()

    plus_di = 100.0 * plus_sm / atr.replace(0, np.nan)
    minus_di = 100.0 * minus_sm / atr.replace(0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx = dx.ewm(alpha=alpha, min_periods=period, adjust=False).mean()
    return adx


def calc_choppiness(df, period=14):
    high = pd.to_numeric(df["soxl_high"], errors="coerce")
    low = pd.to_numeric(df["soxl_low"], errors="coerce")
    close = pd.to_numeric(df["soxl"], errors="coerce")

    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    atr_sum = tr.rolling(period, min_periods=period).sum()
    hh = high.rolling(period, min_periods=period).max()
    ll = low.rolling(period, min_periods=period).min()
    rng = (hh - ll).replace(0, np.nan)

    chop = 100.0 * np.log10(atr_sum / rng) / np.log10(period)
    return chop


def add_trend_indicators(z):
    x = z.copy().sort_values("dt").reset_index(drop=True)
    x["adx14"] = calc_adx(x, 14)
    x["adx14_prev"] = x["adx14"].shift(1)
    x["chop14"] = calc_choppiness(x, 14)
    x["chop14_prev"] = x["chop14"].shift(1)
    return x


def metrics(res):
    return {
        "final_asset": res["final_asset"],
        "return_pct": res["return_pct"],
        "mdd_pct": res["mdd_pct"],
        "trades": res["trades"],
        "winrate_pct": res["winrate_pct"],
        "PF": res["PF"],
        "avg_trade_pct": res["avg_trade_pct"],
        "worst_trade_pct": res["worst_trade_pct"],
        "ATR_exits": res["atr_exits"],
        "MARKET_CLOSE": res["market_close_exits"],
        "trade_log": res["trade_log"],
    }


def run_filtered(z, filter_col, threshold, direction, start_ny=None, end_ny=None):
    x = z.copy()
    base = x["gate_3of4"].astype(bool)
    val = pd.to_numeric(x[filter_col], errors="coerce")
    if direction == "ge":
        filt = val.ge(threshold)
        label = f">={threshold:g}"
    else:
        filt = val.le(threshold)
        label = f"<={threshold:g}"
    x["gate_3of4"] = base & filt.fillna(False)
    r = run_backtest(x, FIXED_CUTOFF, start_ny=start_ny, end_ny=end_ny)
    return r, label


def print_trade_snapshot(title, tdf):
    print(f"\n[{title}]")
    if tdf.empty:
        print("거래 없음")
        return
    cols = [
        c for c in [
            "entry_time", "entry_symbol", "entry", "exit", "return_pct",
            "gross_return_pct", "reason", "hold_bars", "minutes_since_flip_entry",
            "entry_atr", "stop_price", "cutoff_minute",
        ] if c in tdf.columns
    ]
    print(tdf.sort_values("entry_time")[cols].to_string(index=False))


def main():
    print("=" * 126)
    print("🚀 USA G1 TREND FILTER SWEEP - KIS REALISTIC COST")
    print("=" * 126)
    print("고정: ST12/3.5 + Context3/4 + ATR1.25 + 25% + OPEN75분 + Flip<=50분")
    print("고정: confirmation=0 + regime 최대1회 + no overnight + no same-bar")
    print("고정 신규진입 cutoff = 12:00 ET")
    print(f"KIS 왕복비용 = {KIS_COST_PCT*100:.5f}%")
    print("ADX thresholds =", ADX_THRESHOLDS)
    print("CHOP thresholds =", CHOP_THRESHOLDS)
    print("=" * 126)

    z = add_flip_info(build_signals(prepare()))
    z = add_trend_indicators(z)

    print("\n[지표 sanity]")
    print(z[["adx14_prev", "chop14_prev"]].describe().round(3).to_string())

    # Baseline 12:00
    base_full = metrics(run_backtest(z, FIXED_CUTOFF))
    base_oos = metrics(run_backtest(z, FIXED_CUTOFF, start_ny=OOS_START, end_ny=OOS_END))
    print("\n[BASELINE cutoff=12:00]")
    print(
        f"FULL ret={base_full['return_pct']:.3f}% | MDD={base_full['mdd_pct']:.3f}% | "
        f"trades={base_full['trades']} | WR={base_full['winrate_pct']:.2f}% | PF={base_full['PF']:.3f}"
    )
    print(
        f"OOS  ret={base_oos['return_pct']:.3f}% | MDD={base_oos['mdd_pct']:.3f}% | "
        f"trades={base_oos['trades']} | WR={base_oos['winrate_pct']:.2f}% | PF={base_oos['PF']:.3f}"
    )

    oos_base = base_oos["trade_log"].copy()
    oos_base["date_ny"] = pd.to_datetime(oos_base["entry_time"], utc=True).dt.tz_convert("America/New_York").dt.date
    sep = oos_base[
        pd.to_datetime(oos_base["entry_time"], utc=True).dt.tz_convert("America/New_York").dt.month.eq(9)
    ].copy()
    print_trade_snapshot("OOS 전체 trade log (cutoff 12:00)", oos_base)
    print_trade_snapshot("2026-09 residual trades (cutoff 12:00)", sep)

    # ADX sweep
    rows = []
    trade_logs = []
    print("\n" + "-" * 126)
    print("[1] ADX14 >= threshold")
    for th in ADX_THRESHOLDS:
        rf, lbl = run_filtered(z, "adx14_prev", th, "ge")
        ro, _ = run_filtered(z, "adx14_prev", th, "ge", OOS_START, OOS_END)
        rows.append({
            "filter": "ADX14",
            "threshold": th,
            "condition": lbl,
            "FULL_return_pct": rf["return_pct"],
            "FULL_mdd_pct": rf["mdd_pct"],
            "FULL_trades": rf["trades"],
            "FULL_PF": rf["PF"],
            "OOS_return_pct": ro["return_pct"],
            "OOS_mdd_pct": ro["mdd_pct"],
            "OOS_trades": ro["trades"],
            "OOS_PF": ro["PF"],
            "OOS_avg_trade_pct": ro["avg_trade_pct"],
            "OOS_ATR_exits": ro["atr_exits"],
            "OOS_MARKET_CLOSE": ro["market_close_exits"],
        })
        trade_logs.append((f"ADX14>={th:g}", ro["trade_log"]))
        print(
            f"ADX>={th:>2} | FULL {rf['return_pct']:>7.3f}% PF={rf['PF']:>5.3f} T={rf['trades']:>3} | "
            f"OOS {ro['return_pct']:>7.3f}% PF={ro['PF']:>5.3f} T={ro['trades']:>3} | "
            f"avg={ro['avg_trade_pct']:>7.3f}%"
        )

    # CHOP sweep
    print("\n" + "-" * 126)
    print("[2] CHOP14 <= threshold")
    for th in CHOP_THRESHOLDS:
        rf, lbl = run_filtered(z, "chop14_prev", th, "le")
        ro, _ = run_filtered(z, "chop14_prev", th, "le", OOS_START, OOS_END)
        rows.append({
            "filter": "CHOP14",
            "threshold": th,
            "condition": lbl,
            "FULL_return_pct": rf["return_pct"],
            "FULL_mdd_pct": rf["mdd_pct"],
            "FULL_trades": rf["trades"],
            "FULL_PF": rf["PF"],
            "OOS_return_pct": ro["return_pct"],
            "OOS_mdd_pct": ro["mdd_pct"],
            "OOS_trades": ro["trades"],
            "OOS_PF": ro["PF"],
            "OOS_avg_trade_pct": ro["avg_trade_pct"],
            "OOS_ATR_exits": ro["atr_exits"],
            "OOS_MARKET_CLOSE": ro["market_close_exits"],
        })
        trade_logs.append((f"CHOP14<={th:g}", ro["trade_log"]))
        print(
            f"CHOP<={th:>2} | FULL {rf['return_pct']:>7.3f}% PF={rf['PF']:>5.3f} T={rf['trades']:>3} | "
            f"OOS {ro['return_pct']:>7.3f}% PF={ro['PF']:>5.3f} T={ro['trades']:>3} | "
            f"avg={ro['avg_trade_pct']:>7.3f}%"
        )

    out = pd.DataFrame(rows)
    out.to_csv("USA_G1_TREND_FILTER_SWEEP_KIS.csv", index=False, encoding="utf-8-sig")

    # Monthly OOS summaries for all candidates.
    monthly_rows = []
    for label, tdf in trade_logs:
        if tdf.empty:
            continue
        tdf2 = tdf.copy()
        tdf2["month"] = pd.to_datetime(tdf2["entry_time"], utc=True).dt.tz_convert("America/New_York").dt.strftime("%Y-%m")
        for month, g in tdf2.groupby("month"):
            wins = g.loc[g["return_pct"] > 0, "return_pct"].sum()
            losses = g.loc[g["return_pct"] < 0, "return_pct"].sum()
            pf = wins / abs(losses) if losses < 0 else (np.inf if wins > 0 else 0.0)
            monthly_rows.append({
                "filter": label,
                "month": month,
                "trades": len(g),
                "winrate_pct": (g["return_pct"] > 0).mean() * 100,
                "avg_trade_pct": g["return_pct"].mean(),
                "PF": pf,
            })
    mon = pd.DataFrame(monthly_rows)
    mon.to_csv("USA_G1_TREND_FILTER_SWEEP_MONTHLY_KIS.csv", index=False, encoding="utf-8-sig")

    print("\n" + "=" * 126)
    print("[3] OOS 결과 요약")
    print(out[[
        "filter", "threshold", "condition", "OOS_return_pct", "OOS_mdd_pct",
        "OOS_trades", "OOS_PF", "OOS_avg_trade_pct", "OOS_ATR_exits", "OOS_MARKET_CLOSE"
    ]].round(4).to_string(index=False))

    print("\n[4] 저장")
    print("USA_G1_TREND_FILTER_SWEEP_KIS.csv")
    print("USA_G1_TREND_FILTER_SWEEP_MONTHLY_KIS.csv")
    print("\n✅ 검증: same-bar=0 / overnight=0은 run_backtest 고정 조건")


if __name__ == "__main__":
    main()
