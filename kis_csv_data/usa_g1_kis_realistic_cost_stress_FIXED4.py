#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA G1 KIS REALISTIC COST / SLIPPAGE STRESS TEST - FIXED4

기준
- ST 12/3.5
- Context 2/4
- ATR 1.5x
- position 25%
- no overnight
- no same-bar re-entry
- 신규진입 지연 70 / 75 / 80 / 85 / 90분

한국투자증권 현재 일반 미국 온라인 수수료 가정
- 매수 0.25%
- 매도 0.25%
- SEC Fee(매도) 0.00206%
=> 기본 왕복 비용 약 0.50206%

주의
- 실제 계좌의 협의/이벤트 수수료가 다르면 아래 KIS_BASE_ROUNDTRIP_COST_PCT를 수정.
- 슬리피지는 별도 왕복 가정이며 실제 체결 데이터가 있으면 교체하는 것이 가장 정확함.
"""

from pathlib import Path
import importlib.util
import numpy as np
import pandas as pd

BASE = Path.home() / "src" / "trading" / "usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY.py"
DELAYS = [70, 75, 80, 85, 90]

# KIS 일반 미국 온라인 기준: 매수 0.25% + 매도 0.25% + SEC 0.00206% (매도)
KIS_BASE_ROUNDTRIP_COST_PCT = 0.50206

# 추가 슬리피지: 거래 1회(왕복) 기준
SLIPPAGE_PCTS = [0.00, 0.05, 0.10, 0.15, 0.20]


def load_module():
    if not BASE.exists():
        raise FileNotFoundError(f"기준 백테스트 파일 없음: {BASE}")
    spec = importlib.util.spec_from_file_location("usa_fixed4", BASE)
    if spec is None or spec.loader is None:
        raise ImportError("백테스트 모듈 로딩 실패")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ensure_time_ny(z):
    z = z.copy()
    if "time_ny" not in z.columns:
        z["time_ny"] = pd.to_datetime(z["dt"], utc=True).dt.tz_convert("America/New_York")
    else:
        z["time_ny"] = pd.to_datetime(z["time_ny"])
        if z["time_ny"].dt.tz is None:
            z["time_ny"] = z["time_ny"].dt.tz_localize("America/New_York")
    return z


def apply_entry_delay(z, delay_min):
    z = z.copy()
    ny = z["time_ny"]
    mins = ny.dt.hour * 60 + ny.dt.minute
    cutoff = 9 * 60 + 30 + int(delay_min)
    allowed = mins >= cutoff
    z["gate_2of4_delay"] = z["gate_2of4"].fillna(False).astype(bool) & allowed
    return z


def calc_metrics(result):
    tdf = result.get("trade_log", pd.DataFrame()).copy()
    if tdf.empty:
        return {"PF": 0.0, "avg_trade_pct": 0.0, "worst_trade_pct": 0.0,
                "same_bar": 0, "overnight": 0}

    r = pd.to_numeric(tdf["return_pct"], errors="coerce").dropna()
    wins = r[r > 0]
    losses = r[r <= 0]
    gross_loss = -losses.sum()
    pf = float(wins.sum() / gross_loss) if gross_loss > 0 else np.inf
    same_bar = int((tdf["entry_time"] == tdf["exit_time"]).sum()) if "entry_time" in tdf.columns else 0
    overnight = int(tdf["overnight"].sum()) if "overnight" in tdf.columns else 0
    return {
        "PF": pf,
        "avg_trade_pct": float(r.mean()) if len(r) else 0.0,
        "worst_trade_pct": float(r.min()) if len(r) else 0.0,
        "same_bar": same_bar,
        "overnight": overnight,
    }


def main():
    print("=" * 110)
    print("USA G1 KIS REALISTIC COST / SLIPPAGE STRESS TEST - FIXED4")
    print("=" * 110)
    print("기준: ST 12/3.5 + Context 2/4 + ATR 1.5x + position 25% + no overnight + no same-bar")
    print("진입 지연: 70 / 75 / 80 / 85 / 90분")
    print(f"KIS 기본 왕복비용 가정 = {KIS_BASE_ROUNDTRIP_COST_PCT:.5f}%")
    print("추가 슬리피지(왕복) = 0 / 0.05 / 0.10 / 0.15 / 0.20%")

    mod = load_module()
    z = ensure_time_ny(mod.build_signals(mod.prepare()))

    print(f"Master rows = {len(z):,}")
    print(f"기간 = {z['time_ny'].min()} ~ {z['time_ny'].max()}")

    rows = []

    for delay in DELAYS:
        z2 = apply_entry_delay(z, delay)

        for slip in SLIPPAGE_PCTS:
            total_cost_pct = KIS_BASE_ROUNDTRIP_COST_PCT + slip

            result = mod.run_backtest(
                z2,
                "gate_2of4_delay",
                position_size=0.25,
                stop_atr_mult=1.5,
                cost_pct=total_cost_pct / 100.0,
                exit_mode=None,
                cooldown_bars=0,
            )

            m = calc_metrics(result)

            row = {
                "delay_min": delay,
                "kis_base_cost_pct": KIS_BASE_ROUNDTRIP_COST_PCT,
                "slippage_roundtrip_pct": slip,
                "total_cost_pct": total_cost_pct,
                "final_asset": result.get("final_asset", np.nan),
                "return_pct": result.get("return_pct", np.nan),
                "mdd_pct": result.get("mdd_pct", np.nan),
                "trades": result.get("trades", 0),
                "winrate_pct": result.get("winrate_pct", np.nan),
                "PF": m["PF"],
                "avg_trade_pct": m["avg_trade_pct"],
                "worst_trade_pct": m["worst_trade_pct"],
                "ATR_exits": result.get("atr_exits", 0),
                "MARKET_CLOSE": result.get("market_close_exits", 0),
                "same_bar": m["same_bar"],
                "overnight": m["overnight"],
            }
            rows.append(row)

            print(
                f"delay={delay:3d} | KIS={KIS_BASE_ROUNDTRIP_COST_PCT:6.3f}% | "
                f"slip={slip:4.2f}% | total={total_cost_pct:6.3f}% | "
                f"ret={result.get('return_pct', np.nan):7.3f}% | "
                f"MDD={result.get('mdd_pct', np.nan):7.3f}% | "
                f"trades={result.get('trades', 0):3d} | PF={m['PF']:5.3f}"
            )

    df = pd.DataFrame(rows)

    out = Path.home() / "src" / "trading" / "USA_G1_KIS_REALISTIC_COST_STRESS_FIXED4.csv"
    df.to_csv(out, index=False)

    print("\n" + "=" * 110)
    print("75분 상세")
    print("=" * 110)
    print(
        df[df["delay_min"] == 75][
            [
                "delay_min", "kis_base_cost_pct", "slippage_roundtrip_pct",
                "total_cost_pct", "final_asset", "return_pct", "mdd_pct",
                "trades", "winrate_pct", "PF", "avg_trade_pct", "worst_trade_pct",
                "ATR_exits", "MARKET_CLOSE", "same_bar", "overnight"
            ]
        ].to_string(index=False)
    )

    print("\n" + "=" * 110)
    print("슬리피지별 75분 상태")
    print("=" * 110)
    p75 = df[df["delay_min"] == 75].copy()
    for _, r in p75.iterrows():
        status = "✅" if (r["return_pct"] > 0 and r["PF"] >= 1.0) else "❌"
        print(
            f"{status} slip={r['slippage_roundtrip_pct']:.2f}% | "
            f"total={r['total_cost_pct']:.5f}% | "
            f"ret={r['return_pct']:.3f}% | PF={r['PF']:.3f} | MDD={r['mdd_pct']:.3f}%"
        )

    print("\n저장:")
    print(out)
    valid = bool(df["same_bar"].sum() == 0 and df["overnight"].sum() == 0)
    print("검증:", "✅ same-bar=0 / overnight=0" if valid else "❌ 구조 검증 실패")


if __name__ == "__main__":
    main()
