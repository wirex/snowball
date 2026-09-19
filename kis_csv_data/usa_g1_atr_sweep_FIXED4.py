#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 ATR STOP SWEEP - FIXED4 BASELINE

FIXED4 기준:
- ET timestamp 정상화
- SOXL/SOXS UNION timeline
- 5분봉
- SOXL/SOXS 각각 직전 완료봉 ATR
- 진입 시 ATR stop 고정
- 5분봉 High/Low 기준 stop hit
- 갭이면 해당 봉 Open 체결
- 어떤 청산 봉에서도 same-bar 재진입 금지
- 15:45 ET 이후 신규 진입 금지
- overnight 금지

변경하는 것은 ATR stop multiplier 하나뿐.
기본 sweep: 1.5 / 2.0 / 2.5 / 3.0
"""

from pathlib import Path
import sys
import numpy as np
import pandas as pd

BASE_FILE = Path(__file__).with_name(
    "usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY.py"
)

# 사용자가 같은 폴더에 기준 백테스트 파일을 두었다는 전제.
if not BASE_FILE.exists():
    print(f"❌ 기준 백테스트 파일 없음: {BASE_FILE}")
    sys.exit(1)

# import by file path
import importlib.util

spec = importlib.util.spec_from_file_location("usa_g1_fixed4", BASE_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

INITIAL = mod.INITIAL
GATE = "gate_2of4"
STOPS = [1.5, 2.0, 2.5, 3.0]
POSITION_SIZE = 0.25
COST_PCT = 0.0


def calc_metrics(result):
    tdf = result["trade_log"].copy()
    if tdf.empty:
        return {
            "ATR_STOP": np.nan,
            "최종자산": result["final_asset"],
            "수익률_%": result["return_pct"],
            "MDD_%": result["mdd_pct"],
            "거래": 0,
            "승률_%": 0,
            "ATR청산": result["atr_exits"],
            "장마감": result["market_close_exits"],
            "평균거래_%": 0,
            "평균이익_%": 0,
            "평균손실_%": 0,
            "PF": 0,
            "최악거래_%": 0,
            "same_bar_reentry": 0,
            "overnight": 0,
        }

    tdf["entry_time"] = pd.to_datetime(tdf["entry_time"], utc=True, errors="coerce")
    tdf["exit_time"] = pd.to_datetime(tdf["exit_time"], utc=True, errors="coerce")
    tdf = tdf.sort_values("entry_time").reset_index(drop=True)

    ret = pd.to_numeric(tdf["return_pct"], errors="coerce").dropna()
    wins = ret[ret > 0]
    losses = ret[ret <= 0]

    # 연속 거래 사이에서 같은 timestamp 재진입 여부
    same_bar = 0
    prev_exit = None
    for _, row in tdf.iterrows():
        if prev_exit is not None and pd.notna(row["entry_time"]):
            if row["entry_time"] <= prev_exit:
                same_bar += 1
        prev_exit = row["exit_time"]

    overnight = int((tdf["entry_time"].dt.date != tdf["exit_time"].dt.date).sum())

    gross_profit = wins.sum()
    gross_loss = abs(losses.sum())
    pf = gross_profit / gross_loss if gross_loss > 0 else np.inf

    return {
        "ATR_STOP": current_stop,
        "최종자산": result["final_asset"],
        "수익률_%": result["return_pct"],
        "MDD_%": result["mdd_pct"],
        "거래": result["trades"],
        "승률_%": result["winrate_pct"],
        "ATR청산": result["atr_exits"],
        "장마감": result["market_close_exits"],
        "평균거래_%": ret.mean() if len(ret) else 0,
        "평균이익_%": wins.mean() if len(wins) else 0,
        "평균손실_%": losses.mean() if len(losses) else 0,
        "PF": pf,
        "최악거래_%": ret.min() if len(ret) else 0,
        "same_bar_reentry": same_bar,
        "overnight": overnight,
    }


def main():
    global current_stop

    print("=" * 100)
    print("USA G1 ATR STOP SWEEP - FIXED4")
    print("=" * 100)
    print("기준: ST 12/3.5 + Context 2/4 + position 25% + no overnight + no same-bar re-entry")
    print("ATR만 변경: 1.5 / 2.0 / 2.5 / 3.0")

    print("\n[1] 데이터 준비")
    z = mod.prepare()
    z = mod.build_signals(z)

    print(f"Master UNION rows = {len(z):,}")
    print(f"SOXL actual rows  = {int(z['soxl'].notna().sum()):,}")
    print(f"SOXS actual rows  = {int(z['soxs'].notna().sum()):,}")

    rows = []
    detail_frames = []

    for current_stop in STOPS:
        print(f"\n{'-' * 90}\n▶ ATR STOP = {current_stop:.1f}x")

        result = mod.run_backtest(
            z,
            GATE,
            position_size=POSITION_SIZE,
            stop_atr_mult=current_stop,
            cost_pct=COST_PCT,
            exit_mode=None,
            cooldown_bars=0,
        )

        metrics = calc_metrics(result)
        rows.append(metrics)

        tdf = result["trade_log"].copy()
        if not tdf.empty:
            tdf.insert(0, "ATR_STOP_SETTING", current_stop)
            detail_frames.append(tdf)

        print(
            f"최종자산={result['final_asset']:,.0f} | "
            f"수익률={result['return_pct']:.2f}% | "
            f"MDD={result['mdd_pct']:.2f}% | "
            f"거래={result['trades']} | 승률={result['winrate_pct']:.2f}% | "
            f"ATR청산={result['atr_exits']} | 장마감={result['market_close_exits']}"
        )

        if metrics["same_bar_reentry"]:
            print(f"❌ same-bar 재진입 = {metrics['same_bar_reentry']}")
        else:
            print("✅ same-bar 재진입 = 0")

        if metrics["overnight"]:
            print(f"❌ overnight = {metrics['overnight']}")
        else:
            print("✅ overnight = 0")

    summary = pd.DataFrame(rows)

    print("\n" + "=" * 100)
    print("[2] ATR 비교")
    print("=" * 100)
    display_cols = [
        "ATR_STOP", "최종자산", "수익률_%", "MDD_%", "거래", "승률_%",
        "ATR청산", "장마감", "평균거래_%", "평균이익_%", "평균손실_%",
        "PF", "최악거래_%", "same_bar_reentry", "overnight"
    ]
    print(summary[display_cols].to_string(index=False, float_format=lambda x: f"{x:.2f}"))

    summary_path = Path.cwd() / "USA_G1_ATR_SWEEP_FIXED4.csv"
    summary.to_csv(summary_path, index=False, encoding="utf-8-sig")

    if detail_frames:
        details = pd.concat(detail_frames, ignore_index=True)
        details_path = Path.cwd() / "USA_G1_ATR_SWEEP_FIXED4_TRADES.csv"
        details.to_csv(details_path, index=False, encoding="utf-8-sig")
    else:
        details_path = None

    print("\n[3] 저장")
    print(f"  {summary_path}")
    if details_path:
        print(f"  {details_path}")


if __name__ == "__main__":
    main()
