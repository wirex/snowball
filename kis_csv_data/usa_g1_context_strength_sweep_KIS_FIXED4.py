#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 Context Strength Sweep - KIS cost included

기준:
  ST = 12 / 3.5
  Context = 2/4
  ATR = 1.5x
  Position = 25%
  USA 진입 = 정규장 시작 후 75분
  Overnight 금지
  Same-bar 재진입 금지
  KIS 기본 왕복비용 = 0.50206%

변경:
  gate_2of4 AND context_strength_pct >= threshold

목적:
  거래 횟수를 줄이면서 실제 비용을 견디는지 확인.
"""

from pathlib import Path
import importlib.util
import numpy as np
import pandas as pd

ROOT = Path.home() / "src" / "trading"
BACKTEST_FILE = ROOT / "usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY.py"

INITIAL = 10_000_000.0
POSITION_SIZE = 0.25
ATR_MULT = 1.5
DELAY_MIN = 75
KIS_COST_PCT = 0.50206

# 너무 촘촘하게 최적화하지 않고 의미 있는 구간만 비교
THRESHOLDS = [0.00, 0.05, 0.10, 0.15, 0.20, 0.30, 0.50, 1.00]


def load_module():
    if not BACKTEST_FILE.exists():
        raise FileNotFoundError(f"백테스트 파일 없음: {BACKTEST_FILE}")

    spec = importlib.util.spec_from_file_location("usa_g1_fixed4", BACKTEST_FILE)
    if spec is None or spec.loader is None:
        raise RuntimeError("백테스트 모듈 로드 실패")

    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ensure_time_ny(z):
    z = z.copy()

    z["dt"] = pd.to_datetime(z["dt"], utc=True)

    if "time_ny" not in z.columns:
        z["time_ny"] = z["dt"].dt.tz_convert("America/New_York")
    else:
        z["time_ny"] = pd.to_datetime(z["time_ny"], utc=False)
        if z["time_ny"].dt.tz is None:
            z["time_ny"] = z["time_ny"].dt.tz_localize("America/New_York")

    return z


def apply_75min_delay(z):
    z = z.copy()
    ny = z["time_ny"]

    mins = (
        ny.dt.hour.astype(int) * 60
        + ny.dt.minute.astype(int)
    )

    cutoff = 9 * 60 + 30 + DELAY_MIN

    allowed = mins >= cutoff

    z["gate_2of4_delay"] = (
        z["gate_2of4"].fillna(False).astype(bool)
        & allowed
    )

    return z


def calc_trade_metrics(tdf):
    if tdf is None or tdf.empty:
        return {
            "pf": 0.0,
            "avg_trade": 0.0,
            "worst_trade": 0.0,
            "same_bar": 0,
            "overnight": 0,
        }

    r = pd.to_numeric(
        tdf["return_pct"],
        errors="coerce"
    ).dropna()

    wins = r[r > 0]
    losses = r[r <= 0]

    gross_profit = float(wins.sum())
    gross_loss = float(-losses.sum())

    pf = (
        gross_profit / gross_loss
        if gross_loss > 0 else np.inf
    )

    same_bar = 0
    overnight = 0

    if "entry_time" in tdf.columns and "exit_time" in tdf.columns:
        et = pd.to_datetime(tdf["entry_time"], utc=True)
        xt = pd.to_datetime(tdf["exit_time"], utc=True)

        same_bar = int((et == xt).sum())
        overnight = int(
            (et.dt.date != xt.dt.date).sum()
        )

    return {
        "pf": float(pf),
        "avg_trade": float(r.mean()) if len(r) else 0.0,
        "worst_trade": float(r.min()) if len(r) else 0.0,
        "same_bar": same_bar,
        "overnight": overnight,
    }


def main():
    print("=" * 100)
    print("USA G1 CONTEXT STRENGTH SWEEP - KIS COST FIXED4")
    print("=" * 100)
    print(
        "기준: ST 12/3.5 + Context 2/4 + ATR 1.5x + "
        "position 25% + 75분 지연 + no overnight + no same-bar"
    )
    print(f"KIS 기본 왕복비용 = {KIS_COST_PCT:.5f}%")
    print(
        "변경: gate_2of4 AND context_strength_pct >= "
        + ", ".join(f"{x:.2f}%" for x in THRESHOLDS)
    )
    print("-" * 100)

    mod = load_module()

    z = mod.prepare()
    z = mod.build_signals(z)
    z = ensure_time_ny(z)
    z = apply_75min_delay(z)

    print(f"Master rows = {len(z):,}")
    print(f"기간 = {z['time_ny'].min()} ~ {z['time_ny'].max()}")

    rows = []

    for threshold in THRESHOLDS:
        gate_col = f"gate_strength_2of4_{str(threshold).replace('.', '_')}"

        z2 = z.copy()

        z2[gate_col] = (
            z2["gate_2of4_delay"].fillna(False).astype(bool)
            & z2["context_strength_pct"].ge(threshold)
        )

        result = mod.run_backtest(
            z2,
            gate_col,
            position_size=POSITION_SIZE,
            stop_atr_mult=ATR_MULT,
            cost_pct=KIS_COST_PCT / 100.0,
            exit_mode=None,
            cooldown_bars=0,
        )

        tdf = result.get("trade_log", pd.DataFrame()).copy()
        metrics = calc_trade_metrics(tdf)

        rows.append({
            "strength_threshold_pct": threshold,
            "final_asset": result.get("final_asset", np.nan),
            "return_pct": result.get("return_pct", np.nan),
            "mdd_pct": result.get("mdd_pct", np.nan),
            "trades": result.get("trades", 0),
            "winrate_pct": result.get("winrate_pct", np.nan),
            "PF": metrics["pf"],
            "avg_trade_pct": metrics["avg_trade"],
            "worst_trade_pct": metrics["worst_trade"],
            "ATR_exits": result.get("atr_exits", 0),
            "MARKET_CLOSE": result.get("market_close_exits", 0),
            "same_bar": metrics["same_bar"],
            "overnight": metrics["overnight"],
        })

        print()
        print("-" * 90)
        print(
            f"▶ Strength >= {threshold:.2f}%"
        )
        print(
            f"최종자산={result.get('final_asset', np.nan):,.0f} | "
            f"수익률={result.get('return_pct', np.nan):.3f}% | "
            f"MDD={result.get('mdd_pct', np.nan):.3f}% | "
            f"거래={result.get('trades', 0)} | "
            f"승률={result.get('winrate_pct', np.nan):.2f}% | "
            f"PF={metrics['pf']:.3f}"
        )
        print(
            f"ATR청산={result.get('atr_exits', 0)} | "
            f"장마감={result.get('market_close_exits', 0)} | "
            f"평균거래={metrics['avg_trade']:.3f}% | "
            f"최악={metrics['worst_trade']:.3f}%"
        )
        print(
            f"✅ same-bar={metrics['same_bar']} | "
            f"overnight={metrics['overnight']}"
        )

        # 거래 상세 저장
        if not tdf.empty:
            fname = (
                f"USA_G1_STRENGTH_{threshold:g}_"
                "KIS_TRADE_LOG.csv"
            )
            tdf.to_csv(
                ROOT / fname,
                index=False
            )

    df = pd.DataFrame(rows)

    print("\n" + "=" * 100)
    print("[1] Context Strength 비교")
    print("=" * 100)
    print(
        df[
            [
                "strength_threshold_pct",
                "final_asset",
                "return_pct",
                "mdd_pct",
                "trades",
                "winrate_pct",
                "PF",
                "avg_trade_pct",
                "worst_trade_pct",
                "ATR_exits",
                "MARKET_CLOSE",
                "same_bar",
                "overnight",
            ]
        ].to_string(index=False)
    )

    # 별도 OOS: 2026-07-21 이후
    print("\n" + "=" * 100)
    print("[2] OOS 2026-07-21 ~ 2026-09-15")
    print("=" * 100)

    OOS_START = pd.Timestamp("2026-07-21", tz="America/New_York")
    zoos = z[
        (z["time_ny"] >= OOS_START)
        & (z["time_ny"].dt.date <= pd.Timestamp("2026-09-15").date())
    ].copy()

    oos_rows = []

    for threshold in THRESHOLDS:
        gate_col = f"gate_strength_oos_{str(threshold).replace('.', '_')}"

        zo = zoos.copy()
        zo[gate_col] = (
            zo["gate_2of4_delay"].fillna(False).astype(bool)
            & zo["context_strength_pct"].ge(threshold)
        )

        result = mod.run_backtest(
            zo,
            gate_col,
            position_size=POSITION_SIZE,
            stop_atr_mult=ATR_MULT,
            cost_pct=KIS_COST_PCT / 100.0,
            exit_mode=None,
            cooldown_bars=0,
        )

        tdf = result.get("trade_log", pd.DataFrame()).copy()
        metrics = calc_trade_metrics(tdf)

        oos_rows.append({
            "strength_threshold_pct": threshold,
            "final_asset": result.get("final_asset", np.nan),
            "return_pct": result.get("return_pct", np.nan),
            "mdd_pct": result.get("mdd_pct", np.nan),
            "trades": result.get("trades", 0),
            "winrate_pct": result.get("winrate_pct", np.nan),
            "PF": metrics["pf"],
            "avg_trade_pct": metrics["avg_trade"],
            "worst_trade_pct": metrics["worst_trade"],
            "same_bar": metrics["same_bar"],
            "overnight": metrics["overnight"],
        })

    oos_df = pd.DataFrame(oos_rows)
    print(oos_df.to_string(index=False))

    # 저장
    full_path = ROOT / "USA_G1_CONTEXT_STRENGTH_KIS_SWEEP_FIXED4.csv"
    oos_path = ROOT / "USA_G1_CONTEXT_STRENGTH_KIS_SWEEP_FIXED4_OOS.csv"

    df.to_csv(full_path, index=False)
    oos_df.to_csv(oos_path, index=False)

    print("\n저장:")
    print(full_path)
    print(oos_path)

    bad = df[
        (df["same_bar"] != 0)
        | (df["overnight"] != 0)
    ]

    if bad.empty:
        print("검증: ✅ 모든 Strength 조건 same-bar=0 / overnight=0")
    else:
        print("검증: ❌ 비정상 거래 발견")
        print(bad.to_string(index=False))


if __name__ == "__main__":
    main()
