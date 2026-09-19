#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 ENTRY TIME SWEEP - FIXED4

고정 기준:
- ST 12/3.5
- Context 2/4
- ATR STOP = 1.5x
- position size = 25%
- no overnight
- no same-bar re-entry

변경하는 것은 '미국장 시작 후 신규 진입 허용 시점' 하나뿐.
65 / 70 / 75 / 80 / 85 / 90분 지연을 비교한다.
"""

from pathlib import Path
import sys
import importlib.util
import numpy as np
import pandas as pd

BASE_FILE = Path(__file__).with_name(
    "usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY.py"
)

if not BASE_FILE.exists():
    print(f"❌ 기준 백테스트 파일 없음: {BASE_FILE}")
    sys.exit(1)

spec = importlib.util.spec_from_file_location("usa_g1_fixed4", BASE_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

GATE = "gate_2of4"
ATR_STOP = 1.5
POSITION_SIZE = 0.25
COST_PCT = 0.0
DELAYS = [65, 70, 75, 80, 85, 90]


def metrics(result, label):
    tdf = result["trade_log"].copy()
    if tdf.empty:
        return {
            "진입지연_분": label,
            "최종자산": result["final_asset"],
            "수익률_%": result["return_pct"],
            "MDD_%": result["mdd_pct"],
            "거래": 0,
            "승률_%": 0,
            "ATR청산": result["atr_exits"],
            "장마감": result["market_close_exits"],
            "평균거래_%": 0,
            "PF": 0,
            "최악거래_%": 0,
            "same_bar": 0,
            "overnight": 0,
        }

    ret = pd.to_numeric(tdf["return_pct"], errors="coerce").dropna()
    wins = ret[ret > 0]
    losses = ret[ret <= 0]

    gross_profit = wins.sum()
    gross_loss = abs(losses.sum())
    pf = (gross_profit / gross_loss) if gross_loss > 0 else np.inf

    tdf = tdf.sort_values("entry_time").reset_index(drop=True)
    same_bar = 0
    prev_exit = None
    for _, row in tdf.iterrows():
        et = row["entry_time"]
        if prev_exit is not None and pd.notna(et) and et <= prev_exit:
            same_bar += 1
        xt = row["exit_time"]
        if pd.notna(xt):
            prev_exit = xt

    entry_dt = pd.to_datetime(tdf["entry_time"], utc=True, errors="coerce")
    exit_dt = pd.to_datetime(tdf["exit_time"], utc=True, errors="coerce")
    overnight = int((entry_dt.dt.date != exit_dt.dt.date).sum())

    return {
        "진입지연_분": label,
        "최종자산": result["final_asset"],
        "수익률_%": result["return_pct"],
        "MDD_%": result["mdd_pct"],
        "거래": len(tdf),
        "승률_%": float((ret > 0).mean() * 100.0),
        "ATR청산": result["atr_exits"],
        "장마감": result["market_close_exits"],
        "평균거래_%": ret.mean(),
        "PF": pf,
        "최악거래_%": ret.min(),
        "same_bar": same_bar,
        "overnight": overnight,
    }


def ensure_time_ny(z):
    """Ensure America/New_York timezone column exists."""
    z2 = z.copy()

    if "time_ny" not in z2.columns:
        if "dt" not in z2.columns:
            raise KeyError("'dt' 컬럼이 없어 time_ny를 만들 수 없습니다.")
        z2["dt"] = pd.to_datetime(z2["dt"], utc=True, errors="coerce")
        z2["time_ny"] = z2["dt"].dt.tz_convert("America/New_York")
    else:
        z2["time_ny"] = pd.to_datetime(
            z2["time_ny"], utc=True, errors="coerce"
        ).dt.tz_convert("America/New_York")

    return z2


def apply_delay(z, delay_min):
    z2 = ensure_time_ny(z)
    if delay_min <= 0:
        return z2

    ny = z2["time_ny"]
    minutes_from_open = (
        (ny.dt.hour - 9) * 60
        + ny.dt.minute
        - 30
    )

    blocked = (
        (minutes_from_open >= 0)
        & (minutes_from_open < delay_min)
    )
    z2.loc[blocked, GATE] = False
    return z2


def main():
    print("=" * 100)
    print("USA G1 ENTRY TIME SWEEP - FIXED4")
    print("=" * 100)
    print("기준: ST 12/3.5 + Context 2/4 + ATR 1.5x + position 25% + no overnight + no same-bar re-entry")
    print("변경: 미국장 시작 후 신규 진입 허용 시점 = 65 / 70 / 75 / 80 / 85 / 90분")

    print("\n[1] 데이터 준비")
    # prepare()는 데이터만 구성하고, st_prev/gate_*는 build_signals()에서 생성한다.
    z = mod.build_signals(mod.prepare())
    z = ensure_time_ny(z)
    print(f"Master UNION rows = {len(z):,}")
    print("time_ny =", "✅ 정상" if "time_ny" in z.columns and z["time_ny"].notna().any() else "❌ 없음")

    rows = []
    for delay in DELAYS:
        z2 = apply_delay(z, delay)
        result = mod.run_backtest(
            z2,
            GATE,
            position_size=POSITION_SIZE,
            stop_atr_mult=ATR_STOP,
            cost_pct=COST_PCT,
            exit_mode=None,
            cooldown_bars=0,
        )

        m = metrics(result, delay)
        rows.append(m)

        print("\n" + "-" * 90)
        print(f"▶ 시장 시작 후 {delay}분간 신규진입 차단")
        print(
            f"최종자산={result['final_asset']:,.0f} | "
            f"수익률={result['return_pct']:.2f}% | "
            f"MDD={result['mdd_pct']:.2f}% | "
            f"거래={result['trades']} | "
            f"승률={result['winrate_pct']:.2f}% | "
            f"ATR청산={result['atr_exits']} | "
            f"장마감={result['market_close_exits']}"
        )
        print(f"✅ same-bar={m['same_bar']} | overnight={m['overnight']}")

    df = pd.DataFrame(rows)
    out = Path("USA_G1_ENTRY_TIME_SWEEP_FIXED4_CENTER.csv")
    df.to_csv(out, index=False, encoding="utf-8-sig")

    print("\n" + "=" * 100)
    print("[2] 비교")
    print("=" * 100)
    print(df.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    print(f"\n저장: {out.resolve()}")


if __name__ == "__main__":
    main()
