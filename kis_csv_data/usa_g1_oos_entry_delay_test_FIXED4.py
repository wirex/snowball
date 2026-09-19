#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA G1 OOS ENTRY DELAY TEST - FIXED4
====================================
목적:
  기존 FIXED4 기준 전략(ST 12/3.5 + Context 2/4 + ATR 1.5x + 25%
  + no overnight + no same-bar re-entry)을 그대로 유지하고,
  미국장 시작 후 신규진입 허용 지연시간을 전반기(in-sample)에서 비교한 뒤
  후반기(out-of-sample)에서 검증한다.

후보: 70 / 75 / 80 / 85 / 90분
분할: NY 거래일 기준 50% / 50%
중요:
  - 전체 데이터로 신호/ATR을 계산하되, 매매 허용 gate만 구간별로 차단한다.
    이렇게 해야 OOS 시작 시 ATR warm-up 때문에 수치가 달라지는 문제를 피한다.
  - train/test 경계에서 overnight가 생기지 않도록 기존 no-overnight 엔진을 그대로 사용한다.
"""

from pathlib import Path
import importlib.util
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
BACKTEST_FILE = BASE_DIR / "usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY.py"
INITIAL = 10_000_000.0
DELAYS = [70, 75, 80, 85, 90]
GATE_COL = "gate_2of4"


def load_module(path):
    spec = importlib.util.spec_from_file_location("usa_g1_fixed4_oos", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def stats(result, label, delay, period_name):
    tdf = result.get("trade_log", pd.DataFrame()).copy()
    overnight = 0
    same_bar = 0
    if not tdf.empty:
        et = pd.to_datetime(tdf["entry_time"], utc=True)
        xt = pd.to_datetime(tdf["exit_time"], utc=True)
        overnight = int((et.dt.date != xt.dt.date).sum())
        # same-bar은 수정된 엔진에서 원칙적으로 0이어야 함.
        same_bar = int(((et == xt) & (tdf["reason"] == "ATR_STOP")).sum())

    return {
        "기간": period_name,
        "구분": label,
        "지연분": delay,
        "최종자산": round(result["final_asset"], 2),
        "수익률_%": round(result["return_pct"], 3),
        "MDD_%": round(result["mdd_pct"], 3),
        "거래": int(result["trades"]),
        "승률_%": round(result["winrate_pct"], 3),
        "ATR청산": int(result["atr_exits"]),
        "장마감": int(result["market_close_exits"]),
        "평균거래_%": round(float(tdf["return_pct"].mean()), 3) if not tdf.empty else 0.0,
        "PF": round(_profit_factor(tdf), 3),
        "최악거래_%": round(float(tdf["return_pct"].min()), 3) if not tdf.empty else 0.0,
        "same_bar": same_bar,
        "overnight": overnight,
    }


def _profit_factor(tdf):
    if tdf.empty:
        return 0.0
    wins = float(tdf.loc[tdf["return_pct"] > 0, "return_pct"].sum())
    losses = float(-tdf.loc[tdf["return_pct"] < 0, "return_pct"].sum())
    if losses <= 0:
        return float("inf") if wins > 0 else 0.0
    return wins / losses


def make_window_gate(z, delay_min, start_date=None, end_date=None):
    """기존 gate에 날짜구간 + 장 시작 후 delay 조건을 추가."""
    gate = z[GATE_COL].fillna(False).astype(bool).copy()
    ny = z["time_ny"]

    if start_date is not None:
        gate &= ny.dt.date >= start_date
    if end_date is not None:
        gate &= ny.dt.date <= end_date

    # 09:30 ET + delay분 이후만 신규진입 허용.
    minutes_from_open = (
        ny.dt.hour * 60
        + ny.dt.minute
        - (9 * 60 + 30)
    )
    gate &= minutes_from_open >= delay_min

    return gate


def main():
    mod = load_module(BACKTEST_FILE)

    print("=" * 100)
    print("USA G1 OOS ENTRY DELAY TEST - FIXED4")
    print("=" * 100)
    print("기준: ST 12/3.5 + Context 2/4 + ATR 1.5x + position 25% + no overnight + no same-bar re-entry")
    print("후보: 70 / 75 / 80 / 85 / 90분")
    print("분할: NY 거래일 기준 전반기 50% = IN-SAMPLE / 후반기 50% = OUT-OF-SAMPLE")

    z = mod.prepare()
    z = mod.build_signals(z)
    z = z.sort_values("dt").reset_index(drop=True)

    dates = pd.Series(z["time_ny"].dt.date).drop_duplicates().sort_values().tolist()
    if len(dates) < 10:
        raise RuntimeError(f"NY 거래일이 너무 적습니다: {len(dates)}")

    split_idx = len(dates) // 2
    train_dates = dates[:split_idx]
    test_dates = dates[split_idx:]
    train_start, train_end = train_dates[0], train_dates[-1]
    test_start, test_end = test_dates[0], test_dates[-1]

    print("\n[분할]")
    print(f"IN-SAMPLE : {train_start} ~ {train_end} ({len(train_dates)} 거래일)")
    print(f"OUT-OF-SAMPLE: {test_start} ~ {test_end} ({len(test_dates)} 거래일)")

    results = []
    trade_rows = []

    print("\n" + "-" * 90)
    print("[1] IN-SAMPLE (전반기)")
    print("-" * 90)

    for delay in DELAYS:
        gate_col = f"_gate_train_{delay}"
        z[gate_col] = make_window_gate(z, delay, train_start, train_end)
        r = mod.run_backtest(
            z,
            gate_col,
            position_size=0.25,
            stop_atr_mult=1.5,
            cost_pct=0.0,
            exit_mode=None,
            cooldown_bars=0,
        )
        row = stats(r, "IN_SAMPLE", delay, "train")
        results.append(row)
        print(
            f"{delay:>3}분 | ret={row['수익률_%']:+.3f}% | MDD={row['MDD_%']:+.3f}% | "
            f"trades={row['거래']} | win={row['승률_%']:.2f}% | PF={row['PF']:.3f} | "
            f"worst={row['최악거래_%']:+.3f}%"
        )

    train_df = pd.DataFrame([r for r in results if r["구분"] == "IN_SAMPLE"])
    train_pick = train_df.sort_values(
        ["수익률_%", "PF", "MDD_%"], ascending=[False, False, False]
    ).iloc[0]
    selected_delay = int(train_pick["지연분"])

    print("\n▶ IN-SAMPLE 최고 수익률 후보:", selected_delay, "분")

    print("\n" + "-" * 90)
    print("[2] OUT-OF-SAMPLE (후반기)")
    print("-" * 90)

    for delay in DELAYS:
        gate_col = f"_gate_test_{delay}"
        z[gate_col] = make_window_gate(z, delay, test_start, test_end)
        r = mod.run_backtest(
            z,
            gate_col,
            position_size=0.25,
            stop_atr_mult=1.5,
            cost_pct=0.0,
            exit_mode=None,
            cooldown_bars=0,
        )
        row = stats(r, "OUT_OF_SAMPLE", delay, "test")
        results.append(row)
        print(
            f"{delay:>3}분 | ret={row['수익률_%']:+.3f}% | MDD={row['MDD_%']:+.3f}% | "
            f"trades={row['거래']} | win={row['승률_%']:.2f}% | PF={row['PF']:.3f} | "
            f"worst={row['최악거래_%']:+.3f}%"
        )

        tdf = r.get("trade_log", pd.DataFrame()).copy()
        if not tdf.empty:
            tdf.insert(0, "DELAY_MIN", delay)
            tdf.insert(1, "PERIOD", "OUT_OF_SAMPLE")
            trade_rows.append(tdf)

    all_df = pd.DataFrame(results)
    test_df = all_df[all_df["구분"] == "OUT_OF_SAMPLE"].copy()
    selected_test = test_df[test_df["지연분"] == selected_delay].iloc[0]
    test_best = test_df.sort_values(
        ["수익률_%", "PF", "MDD_%"], ascending=[False, False, False]
    ).iloc[0]

    print("\n" + "=" * 100)
    print("[3] OOS 핵심 확인")
    print("=" * 100)
    print(
        f"훈련에서 선택된 지연 = {selected_delay}분"
        f" | TRAIN ret={float(train_pick['수익률_%']):+.3f}%"
        f" | TEST ret={float(selected_test['수익률_%']):+.3f}%"
        f" | TEST MDD={float(selected_test['MDD_%']):+.3f}%"
        f" | TEST PF={float(selected_test['PF']):.3f}"
    )
    print(
        f"OOS 자체 최고 수익률 = {int(test_best['지연분'])}분"
        f" | ret={float(test_best['수익률_%']):+.3f}%"
        f" | MDD={float(test_best['MDD_%']):+.3f}%"
        f" | PF={float(test_best['PF']):.3f}"
    )

    # 75분 고정 OOS도 명시
    fixed75 = test_df[test_df["지연분"] == 75].iloc[0]
    print(
        f"75분 고정 OOS = ret={float(fixed75['수익률_%']):+.3f}%"
        f" | MDD={float(fixed75['MDD_%']):+.3f}%"
        f" | trades={int(fixed75['거래'])}"
        f" | PF={float(fixed75['PF']):.3f}"
    )

    print("\n[4] 전체 표")
    print(all_df.to_string(index=False))

    out_summary = BASE_DIR / "USA_G1_OOS_ENTRY_DELAY_SUMMARY.csv"
    all_df.to_csv(out_summary, index=False)

    if trade_rows:
        out_trades = BASE_DIR / "USA_G1_OOS_ENTRY_DELAY_TRADES.csv"
        pd.concat(trade_rows, ignore_index=True).to_csv(out_trades, index=False)
        print("\n저장:")
        print(" ", out_summary)
        print(" ", out_trades)
    else:
        print("\n저장:")
        print(" ", out_summary)

    # 정확성 확인
    if int(all_df["same_bar"].max()) != 0 or int(all_df["overnight"].max()) != 0:
        raise RuntimeError("검증 실패: same-bar 또는 overnight 거래가 발견되었습니다.")
    print("✅ 검증: same-bar=0 / overnight=0")


if __name__ == "__main__":
    main()
