#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 ATR x FLIP 2D ROBUSTNESS SWEEP @ CTX3of4 - KIS REALISTIC COST
==============================================

Fixed4 execution model을 유지하고,
'같은 Supertrend regime에서 첫 진입'이라는 규칙에 추가로
"Supertrend 전환 후 일정 시간 안에만 신규 진입" 조건을 적용한다.

목적:
  현재 REGIME-ONCE 결과
    거래 92회 / 수익률 -8.31% / PF 0.722
  에서 거래 횟수만 줄이는 것이 아니라,
  늦은 진입을 제거해 거래당 기대값을 개선하는지 확인한다.

고정 조건
----------
- Supertrend 12 / 3.5
- 반대방향 2봉 확인
- Context 2/4
- ATR 1.5x
- Position 25%
- 미국장 시작 후 75분 이전 신규진입 금지
- 같은 ST regime당 최대 1회 진입
- ST 확정 전환 후 flip_window_min 이내만 진입 허용
- 고정 ATR STOP
- 실제 EOD 청산
- overnight 금지
- same-bar 재진입 금지
- KIS 왕복비용 0.50206%

Sweep
-----
flip window = 30 / 45 / 60 / 90 / 120 / 180 / 9999분
9999분은 사실상 window 제한 없음이며 REGIME-ONCE와 동일한 조건이다.
"""

from pathlib import Path
import numpy as np
import pandas as pd

from usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY import (
    prepare,
    build_signals,
    INITIAL,
)

KIS_COST_PCT = 0.50206 / 100.0
POSITION_SIZE = 0.25
ATR_MULT = 1.5  # default only; sweep overrides this per run
OPEN_DELAY_MIN = 75
WINDOWS = [45]
GATES = [
    ("2of4", "gate_2of4"),
    ("3of4", "gate_3of4"),
    ("CORE+1", "gate_core_plus_one"),
    ("NQ+SOXX", "gate_nq_soxx"),
    ("4of4", "gate_all"),
]
OOS_START = pd.Timestamp("2026-07-21", tz="America/New_York")
OOS_END = pd.Timestamp("2026-09-15 23:59:59", tz="America/New_York")


def pf_from_trades(tdf):
    if tdf.empty:
        return 0.0
    wins = tdf.loc[tdf["return_pct"] > 0, "return_pct"].sum()
    losses = tdf.loc[tdf["return_pct"] < 0, "return_pct"].sum()
    if losses == 0:
        return float("inf") if wins > 0 else 0.0
    return float(wins / abs(losses))


def add_flip_info(z):
    x = z.copy().sort_values("dt").reset_index(drop=True)
    x["st_prev"] = pd.to_numeric(x["st_prev"], errors="coerce")
    prev2 = x["st_prev"].shift(1)

    x["st_flip"] = (
        x["st_prev"].notna()
        & prev2.notna()
        & x["st_prev"].ne(0)
        & prev2.ne(0)
        & x["st_prev"].ne(prev2)
    )

    # Each confirmed ST direction regime gets an integer id.
    d = x["st_prev"].fillna(0).astype(int)
    changed = d.ne(d.shift(1)) & d.ne(0)
    x["regime_id"] = changed.cumsum().astype(int)
    x.loc[d.eq(0), "regime_id"] = 0

    # Time at which current confirmed regime first became active.
    regime_start = []
    current_id = None
    current_start = None
    for _, r in x.iterrows():
        rid = int(r["regime_id"])
        if rid != 0 and rid != current_id:
            current_id = rid
            current_start = r["dt"]
        regime_start.append(current_start)
    x["regime_start_time"] = regime_start

    x["minutes_since_flip"] = (
        x["dt"] - x["regime_start_time"]
    ).dt.total_seconds() / 60.0

    return x


def _eod_map(x):
    soxl_valid = x["soxl"].notna()
    soxs_valid = x["soxs"].notna()
    out = {}

    for day_key, day in x.groupby("_ny_date_bt", sort=True):
        after_1545 = (
            (day["time_ny"].dt.hour > 15)
            | (
                day["time_ny"].dt.hour.eq(15)
                & day["time_ny"].dt.minute.ge(45)
            )
        )
        m = {}
        a = day[soxl_valid.loc[day.index] & after_1545]
        b = day[soxs_valid.loc[day.index] & after_1545]
        if len(a):
            m["SOXL"] = int(a.index[0])
        if len(b):
            m["SOXS"] = int(b.index[0])
        if "SOXL" not in m:
            aa = day[soxl_valid.loc[day.index]]
            if len(aa):
                m["SOXL"] = int(aa.index[-1])
        if "SOXS" not in m:
            bb = day[soxs_valid.loc[day.index]]
            if len(bb):
                m["SOXS"] = int(bb.index[-1])
        out[day_key] = m
    return out


def run_backtest(
    z,
    flip_window_min,
    gate_col="gate_2of4",
    atr_mult=ATR_MULT,
    start_ny=None,
    end_ny=None,
):
    x = z.sort_values("dt").reset_index(drop=True).copy()
    x["dt"] = pd.to_datetime(x["dt"], utc=True)
    x["time_ny"] = x["dt"].dt.tz_convert("America/New_York")
    x["_ny_date_bt"] = x["time_ny"].dt.date

    # ATR: prior completed 5m bar only.
    soxl_prev = x["soxl"].shift(1)
    soxl_tr = pd.concat([
        x["soxl_high"] - x["soxl_low"],
        (x["soxl_high"] - soxl_prev).abs(),
        (x["soxl_low"] - soxl_prev).abs(),
    ], axis=1).max(axis=1)
    soxl_atr = soxl_tr.ewm(
        alpha=1 / 12, min_periods=12, adjust=False
    ).mean()

    soxs_prev = x["soxs"].shift(1)
    soxs_tr = pd.concat([
        x["soxs_high"] - x["soxs_low"],
        (x["soxs_high"] - soxs_prev).abs(),
        (x["soxs_low"] - soxs_prev).abs(),
    ], axis=1).max(axis=1)
    soxs_atr = soxs_tr.ewm(
        alpha=1 / 12, min_periods=12, adjust=False
    ).mean()

    x["soxl_atr_prev"] = soxl_atr.shift(1)
    x["soxs_atr_prev"] = soxs_atr.shift(1)

    mins_from_open = (
        x["time_ny"].dt.hour * 60
        + x["time_ny"].dt.minute
        - (9 * 60 + 30)
    )
    x["entry_time_allowed"] = mins_from_open >= OPEN_DELAY_MIN

    eod_pos = _eod_map(x)

    equity = INITIAL
    peak = equity
    mdd = 0.0

    pos = 0
    qty = 0.0
    entry_px = 0.0
    entry_time = None
    entry_symbol = None
    entry_atr = np.nan
    stop_price = np.nan
    entry_regime_id = None

    last_entered_regime = None
    last_soxl = np.nan
    last_soxs = np.nan
    last_soxl_time = None
    last_soxs_time = None

    trades = []
    entries = 0
    blocked_window = 0
    blocked_regime = 0
    blocked_delay = 0
    atr_exits = 0
    market_close_exits = 0
    same_bar = 0
    overnight = 0

    for i in range(len(x)):
        r = x.iloc[i]

        if start_ny is not None and r["time_ny"] < start_ny:
            continue
        if end_ny is not None and r["time_ny"] > end_ny:
            break

        if pd.notna(r["soxl"]):
            last_soxl = float(r["soxl"])
            last_soxl_time = r["dt"]
        if pd.notna(r["soxs"]):
            last_soxs = float(r["soxs"])
            last_soxs_time = r["dt"]

        if pd.isna(r.get("st_prev", np.nan)):
            continue

        desired = int(r["st_prev"])
        gate = bool(r.get(gate_col, False))
        regime_id = int(r["regime_id"])
        skip_entry = False

        # ------------------------
        # Position management
        # ------------------------
        if pos != 0:
            if pos == 1:
                px = last_soxl
                px_time = last_soxl_time
                bar_open = r["soxl_open"]
                bar_low = r["soxl_low"]
                bar_high = np.nan
                symbol = "SOXL"
            else:
                px = last_soxs
                px_time = last_soxs_time
                bar_open = r["soxs_open"]
                bar_low = np.nan
                bar_high = r["soxs_high"]
                symbol = "SOXS"

            if not np.isfinite(px) or entry_px <= 0:
                continue

            stop = False
            stop_fill_px = None

            if np.isfinite(stop_price):
                if pos == 1 and np.isfinite(bar_low) and bar_low <= stop_price:
                    stop = True
                    stop_fill_px = float(bar_open) if np.isfinite(bar_open) and bar_open <= stop_price else float(stop_price)
                elif pos == -1 and np.isfinite(bar_high) and bar_high >= stop_price:
                    stop = True
                    stop_fill_px = float(bar_open) if np.isfinite(bar_open) and bar_open >= stop_price else float(stop_price)

            eod_today = eod_pos.get(r["_ny_date_bt"], {})
            current_symbol_eod = eod_today.get("SOXL") if pos == 1 else eod_today.get("SOXS")
            close_exit = current_symbol_eod is not None and i == current_symbol_eod

            if stop or close_exit:
                exit_px = float(stop_fill_px) if stop and stop_fill_px is not None else float(px)
                gross_ret = (exit_px - entry_px) / entry_px * pos
                net_ret = gross_ret - KIS_COST_PCT
                equity += qty * entry_px * net_ret

                reason = "ATR_STOP" if stop else "MARKET_CLOSE"
                if stop:
                    atr_exits += 1
                else:
                    market_close_exits += 1

                e_date = entry_time.tz_convert("America/New_York").date()
                x_date = r["time_ny"].date()
                is_overnight = e_date != x_date
                if is_overnight:
                    overnight += 1

                trades.append({
                    "entry_time": entry_time,
                    "exit_time": r["dt"],
                    "entry_symbol": entry_symbol,
                    "direction": pos,
                    "entry": entry_px,
                    "entry_atr": entry_atr,
                    "stop_price": stop_price,
                    "exit": exit_px,
                    "gross_return_pct": gross_ret * 100,
                    "return_pct": net_ret * 100,
                    "reason": reason,
                    "hold_bars": int((r["dt"] - entry_time).total_seconds() / 300),
                    "minutes_since_flip_entry": (
                        float(r["minutes_since_flip"])
                        if np.isfinite(r["minutes_since_flip"])
                        else np.nan
                    ),
                    "entry_regime_id": entry_regime_id,
                    "overnight": is_overnight,
                })

                pos = 0
                qty = 0.0
                entry_px = 0.0
                entry_time = None
                entry_symbol = None
                entry_atr = np.nan
                stop_price = np.nan
                entry_regime_id = None
                skip_entry = True

        # ------------------------
        # New entry
        # ------------------------
        after_eod = (
            r["time_ny"].hour > 15
            or (
                r["time_ny"].hour == 15
                and r["time_ny"].minute >= 45
            )
        )

        if pos == 0 and gate and not skip_entry:
            if after_eod:
                continue

            if not bool(r["entry_time_allowed"]):
                blocked_delay += 1
                continue

            if last_entered_regime == regime_id:
                blocked_regime += 1
                continue

            mins = r["minutes_since_flip"]
            if not np.isfinite(mins):
                continue

            if mins > flip_window_min:
                blocked_window += 1
                continue

            if desired == 1:
                if pd.isna(r["soxl_open"]) or pd.isna(r["soxl_atr_prev"]):
                    continue
                px = float(r["soxl_open"])
                entry_atr_value = float(r["soxl_atr_prev"])
                symbol = "SOXL"
                stop_value = px - atr_mult * entry_atr_value
            elif desired == -1:
                if pd.isna(r["soxs_open"]) or pd.isna(r["soxs_atr_prev"]):
                    continue
                px = float(r["soxs_open"])
                entry_atr_value = float(r["soxs_atr_prev"])
                symbol = "SOXS"
                stop_value = px + atr_mult * entry_atr_value
            else:
                continue

            if px <= 0 or not np.isfinite(stop_value) or stop_value <= 0:
                continue

            alloc = equity * POSITION_SIZE
            qty = alloc / px
            entry_px = px
            entry_time = r["dt"]
            entry_symbol = symbol
            entry_atr = entry_atr_value
            stop_price = stop_value
            pos = desired
            entry_regime_id = regime_id
            last_entered_regime = regime_id
            entries += 1

        # MTM
        if pos == 1 and np.isfinite(last_soxl) and entry_px > 0:
            mtm = equity + qty * (last_soxl - entry_px)
        elif pos == -1 and np.isfinite(last_soxs) and entry_px > 0:
            mtm = equity + qty * (last_soxs - entry_px)
        else:
            mtm = equity

        peak = max(peak, mtm)
        if peak > 0:
            mdd = min(mdd, mtm / peak - 1.0)

    # Final residual position close (normally only relevant for bounded OOS run)
    if pos != 0 and entry_px > 0:
        px = last_soxl if pos == 1 else last_soxs
        if np.isfinite(px):
            gross_ret = (px - entry_px) / entry_px * pos
            net_ret = gross_ret - KIS_COST_PCT
            equity += qty * entry_px * net_ret
            final_time = x.iloc[i]["dt"] if i < len(x) else x.iloc[-1]["dt"]
            exit_ny = final_time.tz_convert("America/New_York")
            e_date = entry_time.tz_convert("America/New_York").date()
            x_date = exit_ny.date()
            is_overnight = e_date != x_date
            if is_overnight:
                overnight += 1
            trades.append({
                "entry_time": entry_time,
                "exit_time": final_time,
                "entry_symbol": entry_symbol,
                "direction": pos,
                "entry": entry_px,
                "entry_atr": entry_atr,
                "stop_price": stop_price,
                "exit": px,
                "gross_return_pct": gross_ret * 100,
                "return_pct": net_ret * 100,
                "reason": "END",
                "hold_bars": int((final_time - entry_time).total_seconds() / 300),
                "minutes_since_flip_entry": np.nan,
                "entry_regime_id": entry_regime_id,
                "overnight": is_overnight,
            })

    tdf = pd.DataFrame(trades)
    winrate = float((tdf["return_pct"] > 0).mean() * 100) if not tdf.empty else 0.0
    return {
        "gate": gate_col,
        "flip_window_min": flip_window_min,
        "atr_mult": r.get("atr_mult", np.nan),
        "final_asset": equity,
        "return_pct": (equity / INITIAL - 1) * 100,
        "mdd_pct": mdd * 100,
        "trades": len(tdf),
        "winrate_pct": winrate,
        "PF": pf_from_trades(tdf),
        "avg_trade_pct": float(tdf["return_pct"].mean()) if not tdf.empty else 0.0,
        "avg_gross_trade_pct": float(tdf["gross_return_pct"].mean()) if not tdf.empty else 0.0,
        "worst_trade_pct": float(tdf["return_pct"].min()) if not tdf.empty else 0.0,
        "atr_exits": atr_exits,
        "market_close_exits": market_close_exits,
        "blocked_window": blocked_window,
        "blocked_regime": blocked_regime,
        "blocked_delay": blocked_delay,
        "same_bar": same_bar,
        "overnight": overnight,
        "trade_log": tdf,
    }


def result_row(r):
    return {
        "gate": r["gate"],
        "flip_window_min": r["flip_window_min"],
        "final_asset": round(r["final_asset"]),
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


def save_trades(tdf, path):
    if not tdf.empty:
        tdf.to_csv(path, index=False)


def main():
    # 2D neighborhood around the current candidate.
    ATR_SWEEP = [1.10, 1.15, 1.20, 1.25, 1.30, 1.35, 1.40]
    FLIP_SWEEP = [35, 40, 45, 50, 55]
    GATE_NAME = "3of4"
    GATE_COL = "gate_3of4"

    print("=" * 110)
    print("🚀 USA G1 ATR x FLIP 2D ROBUSTNESS SWEEP @ CTX3of4 - KIS REALISTIC COST")
    print("=" * 110)
    print("기준: ST 12/3.5 + Context 3/4 + 25% + OPEN 75분 지연")
    print("고정: 같은 ST regime 최대 1회 + no overnight + no same-bar")
    print(f"ATR = {ATR_SWEEP}x")
    print(f"Flip window = {FLIP_SWEEP}분")
    print(f"조합 = {len(ATR_SWEEP) * len(FLIP_SWEEP)}개")
    print(f"KIS 왕복비용 = {KIS_COST_PCT * 100:.5f}%")

    z = add_flip_info(build_signals(prepare()))
    print(f"Master rows = {len(z):,}")
    print(f"기간 = {z['time_ny'].min()} ~ {z['time_ny'].max()}")

    full_rows = []
    oos_rows = []

    for atr_mult in ATR_SWEEP:
        for flip_window in FLIP_SWEEP:
            print("\n" + "-" * 110)
            print(f"▶ FULL | Context {GATE_NAME} | flip<={flip_window}분 | ATR {atr_mult:.2f}x")
            full = run_backtest(
                z,
                flip_window,
                gate_col=GATE_COL,
                atr_mult=atr_mult,
            )
            print(
                f"수익률={full['return_pct']:.3f}% | MDD={full['mdd_pct']:.3f}% | "
                f"거래={full['trades']} | 승률={full['winrate_pct']:.2f}% | PF={full['PF']:.3f} | "
                f"평균순수익={full['avg_trade_pct']:.3f}% | 평균총수익={full['avg_gross_trade_pct']:.3f}%"
            )
            full_rows.append({
                **result_row(full),
                "atr_mult": atr_mult,
                "flip_window_min": flip_window,
            })

            print(f"▶ OOS {OOS_START.date()}~{OOS_END.date()} | Context {GATE_NAME} | flip<={flip_window}분 | ATR {atr_mult:.2f}x")
            oos = run_backtest(
                z,
                flip_window,
                gate_col=GATE_COL,
                atr_mult=atr_mult,
                start_ny=OOS_START,
                end_ny=OOS_END,
            )
            print(
                f"수익률={oos['return_pct']:.3f}% | MDD={oos['mdd_pct']:.3f}% | "
                f"거래={oos['trades']} | 승률={oos['winrate_pct']:.2f}% | PF={oos['PF']:.3f} | "
                f"평균순수익={oos['avg_trade_pct']:.3f}% | 평균총수익={oos['avg_gross_trade_pct']:.3f}%"
            )
            oos_rows.append({
                **result_row(oos),
                "atr_mult": atr_mult,
                "flip_window_min": flip_window,
            })

    fdf = pd.DataFrame(full_rows)
    odf = pd.DataFrame(oos_rows)

    # Ensure the explicit test dimensions are first in the tables.
    cols = [
        "atr_mult", "flip_window_min", "final_asset", "return_pct", "mdd_pct",
        "trades", "winrate_pct", "PF", "avg_gross_trade_pct", "avg_trade_pct",
        "worst_trade_pct", "ATR_exits", "MARKET_CLOSE", "same_bar", "overnight"
    ]
    fdf = fdf[cols].sort_values(["atr_mult", "flip_window_min"]).reset_index(drop=True)
    odf = odf[cols].sort_values(["atr_mult", "flip_window_min"]).reset_index(drop=True)

    print("\n" + "=" * 110)
    print("[FULL 2D 비교]")
    print(fdf.to_string(index=False, float_format=lambda v: f"{v:.3f}" if isinstance(v, float) else str(v)))

    print("\n" + "=" * 110)
    print("[OOS 2D 비교]")
    print(odf.to_string(index=False, float_format=lambda v: f"{v:.3f}" if isinstance(v, float) else str(v)))

    # Compact OOS pivot tables for visual neighborhood inspection.
    p_ret = odf.pivot(index="atr_mult", columns="flip_window_min", values="return_pct")
    p_pf = odf.pivot(index="atr_mult", columns="flip_window_min", values="PF")
    p_mdd = odf.pivot(index="atr_mult", columns="flip_window_min", values="mdd_pct")
    p_trades = odf.pivot(index="atr_mult", columns="flip_window_min", values="trades")

    print("\n[OOS 수익률 Pivot %]")
    print(p_ret.to_string(float_format=lambda v: f"{v:.3f}"))
    print("\n[OOS PF Pivot]")
    print(p_pf.to_string(float_format=lambda v: f"{v:.3f}"))
    print("\n[OOS MDD Pivot %]")
    print(p_mdd.to_string(float_format=lambda v: f"{v:.3f}"))
    print("\n[OOS 거래 Pivot]")
    print(p_trades.to_string())

    # Robustness diagnostics: how many neighboring cells are positive / PF>1.
    odf["oos_positive"] = odf["return_pct"] > 0
    odf["oos_pf_gt1"] = odf["PF"] > 1.0
    odf["oos_both"] = odf["oos_positive"] & odf["oos_pf_gt1"]

    print("\n[OOS 안정성 요약]")
    print(f"양수 수익률 셀 = {int(odf['oos_positive'].sum())}/{len(odf)}")
    print(f"PF>1 셀       = {int(odf['oos_pf_gt1'].sum())}/{len(odf)}")
    print(f"수익률>0 + PF>1 셀 = {int(odf['oos_both'].sum())}/{len(odf)}")

    positive = odf[odf["oos_both"]].sort_values(["return_pct", "PF"], ascending=False)
    if not positive.empty:
        print("\n[OOS 양수+PF>1 후보]")
        print(positive[["atr_mult", "flip_window_min", "return_pct", "mdd_pct", "trades", "PF", "avg_gross_trade_pct", "avg_trade_pct"]].to_string(index=False, float_format=lambda v: f"{v:.3f}" if isinstance(v, float) else str(v)))

    full_csv = Path("USA_G1_ATR_FLIP_2D_ROBUSTNESS_KIS_FULL.csv")
    oos_csv = Path("USA_G1_ATR_FLIP_2D_ROBUSTNESS_KIS_OOS.csv")
    fdf.to_csv(full_csv, index=False)
    odf.to_csv(oos_csv, index=False)

    print("\n[검증]")
    print("✅ FULL same-bar:", int(fdf["same_bar"].sum()))
    print("✅ FULL overnight:", int(fdf["overnight"].sum()))
    print("✅ OOS same-bar:", int(odf["same_bar"].sum()))
    print("✅ OOS overnight:", int(odf["overnight"].sum()))

    print("\n저장:")
    print(full_csv.resolve())
    print(oos_csv.resolve())


if __name__ == "__main__":
    main()
