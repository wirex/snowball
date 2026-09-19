#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 ST GAP REFINEMENT - KIS REALISTIC COST
====================================================

목적:
  9월 OOS 손실 진단에서 특정 늦은 시간대 손실이 보였으므로,
  다른 조건은 모두 고정하고 "신규 진입 최종 허용 시각"만 바꿔 검증.

고정:
  - ST 12 / 3.5
  - Context 3/4
  - ATR 1.25x
  - Position 25%
  - 미국장 시작 후 75분 이전 신규진입 금지
  - 동일 ST regime 최대 1회 진입
  - Flip window <= 50분
  - 추가 flip confirmation = 0
  - KIS 왕복비용 0.50206%
  - 고정 ATR STOP
  - 실제 EOD 청산
  - overnight 금지
  - same-bar 재진입 금지

변경:
  신규진입 최종 허용 시각(ET)만 sweep.
  기본값은 EOD 보호 때문에 15:45 ET 이전.

주의:
  이것은 "시간대 필터"의 1차 검증입니다.
  좋은 결과가 나오더라도 다음 단계에서 동일 조건 OOS/월별로 재검증해야 합니다.
"""

import numpy as np
import pandas as pd

from usa_g1_flip_window_sweep_KIS_FIXED4 import (
    prepare,
    build_signals,
    add_flip_info,
    _eod_map,
    INITIAL,
)

KIS_COST_PCT = 0.50206 / 100.0
POSITION_SIZE = 0.25
ATR_MULT = 1.25
OPEN_DELAY_MIN = 75
FLIP_WINDOW_MIN = 50

# ET clock time: last allowed new-entry minute.
# 15:45 is the baseline EOD protection. Earlier cutoffs test whether late entries hurt.
CUT_OFF_MINUTES = [
    11 * 60 + 30,  # 11:30
    12 * 60 + 0,    # 12:00
    12 * 60 + 30,   # 12:30
    13 * 60 + 0,    # 13:00
    13 * 60 + 30,   # 13:30
    14 * 60 + 0,    # 14:00
    14 * 60 + 30,   # 14:30
    15 * 60 + 0,    # 15:00
    15 * 60 + 30,   # 15:30
    15 * 60 + 45,   # 15:45 baseline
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


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def run_backtest(z, cutoff_minute, side_mode="BOTH", start_ny=None, end_ny=None):
    x = z.sort_values("dt").reset_index(drop=True).copy()
    x["dt"] = pd.to_datetime(x["dt"], utc=True)
    x["time_ny"] = x["dt"].dt.tz_convert("America/New_York")
    x["_ny_date_bt"] = x["time_ny"].dt.date

    # Prior completed-bar ATR only.
    soxl_prev = x["soxl"].shift(1)
    soxl_tr = pd.concat([
        x["soxl_high"] - x["soxl_low"],
        (x["soxl_high"] - soxl_prev).abs(),
        (x["soxl_low"] - soxl_prev).abs(),
    ], axis=1).max(axis=1)
    soxl_atr = soxl_tr.ewm(alpha=1 / 12, min_periods=12, adjust=False).mean()

    soxs_prev = x["soxs"].shift(1)
    soxs_tr = pd.concat([
        x["soxs_high"] - x["soxs_low"],
        (x["soxs_high"] - soxs_prev).abs(),
        (x["soxs_low"] - soxs_prev).abs(),
    ], axis=1).max(axis=1)
    soxs_atr = soxs_tr.ewm(alpha=1 / 12, min_periods=12, adjust=False).mean()

    x["soxl_atr_prev"] = soxl_atr.shift(1)
    x["soxs_atr_prev"] = soxs_atr.shift(1)

    mins_from_open = (
        x["time_ny"].dt.hour * 60
        + x["time_ny"].dt.minute
        - (9 * 60 + 30)
    )
    x["entry_after_open_allowed"] = mins_from_open >= OPEN_DELAY_MIN

    # Clock minutes from midnight ET.
    x["clock_minute"] = x["time_ny"].dt.hour * 60 + x["time_ny"].dt.minute
    x["entry_before_cutoff_allowed"] = x["clock_minute"] <= cutoff_minute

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
    blocked_cutoff = 0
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

        if pd.notna(r.get("soxl", np.nan)):
            last_soxl = float(r["soxl"])
            last_soxl_time = r["dt"]
        if pd.notna(r.get("soxs", np.nan)):
            last_soxs = float(r["soxs"])
            last_soxs_time = r["dt"]

        if pd.isna(r.get("st_prev", np.nan)):
            continue

        desired = int(r["st_prev"])
        gate = bool(r["gate_3of4"])
        regime_id = int(r["regime_id"])
        skip_entry = False

        # Position management.
        if pos != 0:
            if pos == 1:
                px = last_soxl
                px_time = last_soxl_time
                bar_open = r["soxl_open"]
                bar_low = r["soxl_low"]
                bar_high = np.nan
            else:
                px = last_soxs
                px_time = last_soxs_time
                bar_open = r["soxs_open"]
                bar_low = np.nan
                bar_high = r["soxs_high"]

            if not np.isfinite(px) or entry_px <= 0:
                continue

            stop = False
            stop_fill_px = None

            if np.isfinite(stop_price):
                if pos == 1 and np.isfinite(bar_low) and bar_low <= stop_price:
                    stop = True
                    stop_fill_px = (
                        float(bar_open)
                        if np.isfinite(bar_open) and bar_open <= stop_price
                        else float(stop_price)
                    )
                elif pos == -1 and np.isfinite(bar_high) and bar_high >= stop_price:
                    stop = True
                    stop_fill_px = (
                        float(bar_open)
                        if np.isfinite(bar_open) and bar_open >= stop_price
                        else float(stop_price)
                    )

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
                overnight += int(is_overnight)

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
                    "minutes_since_flip_entry": float(r["minutes_since_flip"]) if np.isfinite(r["minutes_since_flip"]) else np.nan,
                    "cutoff_minute": cutoff_minute,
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

        # New entry. No post-flip confirmation (baseline = 0).
        after_eod = (
            r["time_ny"].hour > 15
            or (r["time_ny"].hour == 15 and r["time_ny"].minute >= 45)
        )

        if pos == 0 and gate and not skip_entry:
            if after_eod:
                continue

            if not bool(r["entry_after_open_allowed"]):
                blocked_delay += 1
                continue

            if not bool(r["entry_before_cutoff_allowed"]):
                blocked_cutoff += 1
                continue

            if last_entered_regime == regime_id:
                blocked_regime += 1
                continue

            mins = r["minutes_since_flip"]
            if not np.isfinite(mins):
                continue
            if mins > FLIP_WINDOW_MIN:
                blocked_window += 1
                continue

            side_mode = str(side_mode or "BOTH").upper()
            if side_mode == "LONG_ONLY" and desired != 1:
                continue
            if side_mode == "SHORT_ONLY" and desired != -1:
                continue

            if desired == 1:
                if pd.isna(r["soxl_open"]) or pd.isna(r["soxl_atr_prev"]):
                    continue
                px = float(r["soxl_open"])
                entry_atr_value = float(r["soxl_atr_prev"])
                symbol = "SOXL"
                stop_value = px - ATR_MULT * entry_atr_value
            elif desired == -1:
                if pd.isna(r["soxs_open"]) or pd.isna(r["soxs_atr_prev"]):
                    continue
                px = float(r["soxs_open"])
                entry_atr_value = float(r["soxs_atr_prev"])
                symbol = "SOXS"
                stop_value = px + ATR_MULT * entry_atr_value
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

        # MTM / MDD.
        if pos == 1 and np.isfinite(last_soxl) and entry_px > 0:
            mtm = equity + qty * (last_soxl - entry_px)
        elif pos == -1 and np.isfinite(last_soxs) and entry_px > 0:
            mtm = equity + qty * (last_soxs - entry_px)
        else:
            mtm = equity

        peak = max(peak, mtm)
        if peak > 0:
            mdd = min(mdd, mtm / peak - 1.0)

    # Residual final position (should normally be none because of EOD close).
    if pos != 0 and entry_px > 0:
        px = last_soxl if pos == 1 else last_soxs
        if np.isfinite(px):
            gross_ret = (px - entry_px) / entry_px * pos
            net_ret = gross_ret - KIS_COST_PCT
            equity += qty * entry_px * net_ret
            final_time = x.iloc[i]["dt"] if i < len(x) else x.iloc[-1]["dt"]
            exit_ny = final_time.tz_convert("America/New_York")
            e_date = entry_time.tz_convert("America/New_York").date()
            is_overnight = e_date != exit_ny.date()
            overnight += int(is_overnight)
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
                "cutoff_minute": cutoff_minute,
                "entry_regime_id": entry_regime_id,
                "overnight": is_overnight,
            })

    tdf = pd.DataFrame(trades)
    winrate = float((tdf["return_pct"] > 0).mean() * 100) if not tdf.empty else 0.0

    return {
        "cutoff_minute": cutoff_minute,
        "cutoff": hhmm(cutoff_minute),
        "side_mode": side_mode,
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
        "blocked_cutoff": blocked_cutoff,
        "blocked_window": blocked_window,
        "blocked_regime": blocked_regime,
        "blocked_delay": blocked_delay,
        "same_bar": same_bar,
        "overnight": overnight,
        "trade_log": tdf,
    }


def monthly_stats(tdf):
    if tdf.empty:
        return pd.DataFrame()
    t = tdf.copy()
    t["exit_time"] = pd.to_datetime(t["exit_time"], utc=True)
    t["month"] = t["exit_time"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m")
    rows = []
    for month, g in t.groupby("month", sort=True):
        gp = g.loc[g["return_pct"] > 0, "return_pct"].sum()
        gl = -g.loc[g["return_pct"] < 0, "return_pct"].sum()
        rows.append({
            "month": month,
            "trades": len(g),
            "winrate_pct": (g["return_pct"] > 0).mean() * 100,
            "avg_trade_pct": g["return_pct"].mean(),
            "PF": (gp / gl) if gl > 0 else (np.inf if gp > 0 else 0.0),
        })
    return pd.DataFrame(rows)


def compact(r):
    return {
        "cutoff": r["cutoff"],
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
        "blocked_cutoff": r["blocked_cutoff"],
        "blocked_window": r["blocked_window"],
        "blocked_regime": r["blocked_regime"],
        "blocked_delay": r["blocked_delay"],
        "same_bar": r["same_bar"],
        "overnight": r["overnight"],
    }



def main():
    print("=" * 126)
    print("🚀 USA G1 DIRECTION FILTER + WALK-FORWARD - KIS REALISTIC COST")
    print("=" * 126)
    print("고정: ST12/3.5 + Context3/4 + ATR1.25 + 25% + OPEN75분 + Flip<=50분")
    print("고정: confirmation=0 + regime 최대1회 + no overnight + no same-bar")
    print("고정 신규진입 cutoff = 12:00 ET")
    print(f"KIS 왕복비용 = {KIS_COST_PCT*100:.5f}%")
    print("방향 후보 = BOTH / LONG_ONLY / SHORT_ONLY")
    print("최소 train 거래수 = 5")
    print("=" * 126)

    z = prepare()
    z = build_signals(z)
    z = add_flip_info(z)

    cutoff = 12 * 60
    modes = ["BOTH", "LONG_ONLY", "SHORT_ONLY"]

    # Same fold structure used in the prior cutoff WF.
    folds = [
        (
            "FOLD1",
            pd.Timestamp("2026-07-20 23:59:59", tz="America/New_York"),
            pd.Timestamp("2026-07-21", tz="America/New_York"),
            pd.Timestamp("2026-07-31 23:59:59", tz="America/New_York"),
        ),
        (
            "FOLD2",
            pd.Timestamp("2026-07-31 23:59:59", tz="America/New_York"),
            pd.Timestamp("2026-08-01", tz="America/New_York"),
            pd.Timestamp("2026-08-31 23:59:59", tz="America/New_York"),
        ),
        (
            "FOLD3",
            pd.Timestamp("2026-08-31 23:59:59", tz="America/New_York"),
            pd.Timestamp("2026-09-01", tz="America/New_York"),
            pd.Timestamp("2026-09-15 23:59:59", tz="America/New_York"),
        ),
    ]

    wf_rows = []
    trade_rows = []

    print("\n[1] WALK-FORWARD 방향 선택")
    for fold_name, train_end, test_start, test_end in folds:
        train_results = []
        for mode in modes:
            tr = run_backtest(z, cutoff, side_mode=mode, end_ny=train_end)
            train_results.append({
                "side_mode": mode,
                **compact(tr),
            })

        train_df = pd.DataFrame(train_results)

        # Require a minimum number of train trades; if none qualify,
        # fall back to the highest train return.
        eligible = train_df[train_df["trades"] >= 5].copy()
        if eligible.empty:
            eligible = train_df.copy()

        # Primary selection = train return; tie-break by PF then lower MDD.
        eligible = eligible.sort_values(
            ["return_pct", "PF", "mdd_pct"],
            ascending=[False, False, False],
        )
        selected = eligible.iloc[0]
        selected_mode = str(selected["side_mode"])

        test = run_backtest(
            z,
            cutoff,
            side_mode=selected_mode,
            start_ny=test_start,
            end_ny=test_end,
        )

        print("\n" + "-" * 126)
        print(
            f"{fold_name}: train <= {train_end.date()} | "
            f"test {test_start.date()}~{test_end.date()}"
        )
        print(
            f"선택 방향 = {selected_mode} | "
            f"TRAIN ret={selected['return_pct']:.3f}% | "
            f"MDD={selected['mdd_pct']:.3f}% | "
            f"trades={int(selected['trades'])} | PF={selected['PF']:.3f}"
        )
        print(
            f"TEST  ret={test['return_pct']:.3f}% | "
            f"MDD={test['mdd_pct']:.3f}% | "
            f"trades={test['trades']} | "
            f"WR={test['winrate_pct']:.2f}% | PF={test['PF']:.3f}"
        )

        print("TRAIN 후보")
        print(
            train_df[
                ["side_mode", "return_pct", "mdd_pct", "trades", "PF", "avg_trade_pct"]
            ].round(4).to_string(index=False)
        )

        wf_rows.append({
            "fold": fold_name,
            "train_end": train_end,
            "selected_mode": selected_mode,
            "train_return_pct": float(selected["return_pct"]),
            "train_mdd_pct": float(selected["mdd_pct"]),
            "train_trades": int(selected["trades"]),
            "train_PF": float(selected["PF"]),
            "test_return_pct": float(test["return_pct"]),
            "test_mdd_pct": float(test["mdd_pct"]),
            "test_trades": int(test["trades"]),
            "test_winrate_pct": float(test["winrate_pct"]),
            "test_PF": float(test["PF"]),
            "test_avg_trade_pct": float(test["avg_trade_pct"]),
            "test_ATR_exits": int(test["atr_exits"]),
            "test_MARKET_CLOSE": int(test["market_close_exits"]),
        })

        if not test["trade_log"].empty:
            td = test["trade_log"].copy()
            td["fold"] = fold_name
            td["selected_mode"] = selected_mode
            trade_rows.append(td)

    wf_df = pd.DataFrame(wf_rows)

    print("\n" + "=" * 126)
    print("[2] WALK-FORWARD 요약")
    show = [
        "fold", "train_end", "selected_mode",
        "train_return_pct", "train_mdd_pct", "train_trades", "train_PF",
        "test_return_pct", "test_mdd_pct", "test_trades",
        "test_winrate_pct", "test_PF", "test_avg_trade_pct",
        "test_ATR_exits", "test_MARKET_CLOSE",
    ]
    print(wf_df[show].round(4).to_string(index=False))

    # Continuous compounding of the three out-of-sample folds.
    wf_asset = float(INITIAL)
    for r in wf_rows:
        wf_asset *= (1.0 + r["test_return_pct"] / 100.0)

    print(f"\n연속 WF 가상 자산 = {wf_asset:.0f}")
    print(f"연속 WF 누적수익률 = {(wf_asset / INITIAL - 1.0) * 100:.3f}%")

    print("\n[3] 선택 방향 안정성")
    stability = (
        wf_df.groupby("selected_mode", as_index=False)
        .agg(
            selected_folds=("fold", "count"),
            test_return_sum_pct=("test_return_pct", "sum"),
            test_return_avg_pct=("test_return_pct", "mean"),
            positive_folds=("test_return_pct", lambda s: int((s > 0).sum())),
        )
        .sort_values(["selected_folds", "test_return_sum_pct"], ascending=[False, False])
    )
    print(stability.round(4).to_string(index=False))

    print("\n[4] 동일 WF test 구간 기준 고정 방향 비교")
    fixed_rows = []
    for mode in modes:
        fold_test_returns = []
        for fold_name, train_end, test_start, test_end in folds:
            t = run_backtest(
                z,
                cutoff,
                side_mode=mode,
                start_ny=test_start,
                end_ny=test_end,
            )
            fixed_rows.append({
                "fold": fold_name,
                "mode": mode,
                "return_pct": t["return_pct"],
                "mdd_pct": t["mdd_pct"],
                "trades": t["trades"],
                "PF": t["PF"],
            })
            fold_test_returns.append(t["return_pct"])

        print(
            f"{mode:11s} | "
            f"3-fold test 단순합={sum(fold_test_returns):.3f}% | "
            f"평균={np.mean(fold_test_returns):.3f}%"
        )

    fixed_df = pd.DataFrame(fixed_rows)
    print(fixed_df.round(4).to_string(index=False))

    all_trades = pd.concat(trade_rows, ignore_index=True) if trade_rows else pd.DataFrame()

    wf_df.to_csv("USA_G1_DIRECTION_WF_KIS.csv", index=False)
    stability.to_csv("USA_G1_DIRECTION_WF_STABILITY_KIS.csv", index=False)
    fixed_df.to_csv("USA_G1_DIRECTION_WF_FIXED_COMPARE_KIS.csv", index=False)
    if not all_trades.empty:
        all_trades.to_csv("USA_G1_DIRECTION_WF_TRADES_KIS.csv", index=False)

    print("\n[5] 저장")
    print("USA_G1_DIRECTION_WF_KIS.csv")
    print("USA_G1_DIRECTION_WF_STABILITY_KIS.csv")
    print("USA_G1_DIRECTION_WF_FIXED_COMPARE_KIS.csv")
    print("USA_G1_DIRECTION_WF_TRADES_KIS.csv")

    print("\n✅ 확인: same-bar=0 / overnight=0은 run_backtest 고정 조건")


def supertrend(df, period=12, multiplier=3.5):
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    c = df["close"].to_numpy(float)

    prev_c = np.r_[np.nan, c[:-1]]

    tr = np.maximum(
        h - l,
        np.maximum(
            np.abs(h - prev_c),
            np.abs(l - prev_c)
        )
    )

    atr = pd.Series(tr).ewm(
        alpha=1.0 / period,
        min_periods=period,
        adjust=False
    ).mean().to_numpy()

    hl2 = (h + l) / 2.0

    basic_upper = hl2 + multiplier * atr
    basic_lower = hl2 - multiplier * atr

    final_upper = np.full(len(df), np.nan)
    final_lower = np.full(len(df), np.nan)
    direction = np.zeros(len(df), dtype=int)

    # 첫 TR은 이전 종가가 없어 NaN이므로 Wilder ATR(period)의
    # 첫 유효값에서 Supertrend 재귀 계산을 시작해야 합니다.
    valid_atr = np.flatnonzero(np.isfinite(atr))

    if len(valid_atr) == 0:
        return direction, final_upper, final_lower

    start = int(valid_atr[0])

    final_upper[start] = basic_upper[start]
    final_lower[start] = basic_lower[start]

    direction[start] = (
        1 if c[start] >= hl2[start] else -1
    )

    for i in range(start + 1, len(df)):

        if (
            basic_upper[i] < final_upper[i - 1]
            or c[i - 1] > final_upper[i - 1]
        ):
            final_upper[i] = basic_upper[i]
        else:
            final_upper[i] = final_upper[i - 1]

        if (
            basic_lower[i] > final_lower[i - 1]
            or c[i - 1] < final_lower[i - 1]
        ):
            final_lower[i] = basic_lower[i]
        else:
            final_lower[i] = final_lower[i - 1]

        if direction[i - 1] == -1:
            direction[i] = (
                1
                if c[i] > final_upper[i - 1]
                else -1
            )
        else:
            direction[i] = (
                -1
                if c[i] < final_lower[i - 1]
                else 1
            )

    return direction, final_upper, final_lower

# ---------------------------------------------------------------------------
# Supertrend gap / flip-strength refinement + walk-forward
# ---------------------------------------------------------------------------
GAP_THRESHOLDS = [
    0.00, 0.05, 0.10, 0.15, 0.20,
    0.25, 0.30, 0.40, 0.50, 0.75, 1.00
]

FIXED_CUTOFF = 12 * 60
FIXED_ATR = 1.25
OOS_START = pd.Timestamp("2026-07-21", tz="America/New_York")
OOS_END = pd.Timestamp("2026-09-15 23:59:59", tz="America/New_York")

FOLDS = [
    (
        "FOLD1",
        pd.Timestamp("2026-07-20 23:59:59", tz="America/New_York"),
        pd.Timestamp("2026-07-21", tz="America/New_York"),
        pd.Timestamp("2026-07-31 23:59:59", tz="America/New_York"),
    ),
    (
        "FOLD2",
        pd.Timestamp("2026-07-31 23:59:59", tz="America/New_York"),
        pd.Timestamp("2026-08-01", tz="America/New_York"),
        pd.Timestamp("2026-08-31 23:59:59", tz="America/New_York"),
    ),
    (
        "FOLD3",
        pd.Timestamp("2026-08-31 23:59:59", tz="America/New_York"),
        pd.Timestamp("2026-09-01", tz="America/New_York"),
        pd.Timestamp("2026-09-15 23:59:59", tz="America/New_York"),
    ),
]


def add_st_gap(z: pd.DataFrame) -> pd.DataFrame:
    """
    Supertrend 12/3.5의 '활성 ST'와 이전 완료봉 가격의 이격률을 계산.
    진입 판단은 반드시 이전 완료봉 기준.

    LONG:  (price - lower_ST) / price
    SHORT: (upper_ST - price) / price

    단위 = %.
    """
    x = z.copy()
    st_df = pd.DataFrame({
        "open": x["soxl_open"],
        "high": x["soxl_high"],
        "low": x["soxl_low"],
        "close": x["soxl"],
    })

    raw, upper, lower = supertrend(
        st_df,
        period=12,
        multiplier=3.5,
    )

    active_st = np.where(raw == 1, lower, upper)
    active_st = pd.Series(active_st, index=x.index, dtype="float64")

    price_prev = x["soxl"].shift(1)
    st_dir_prev = x["st_prev"]

    long_gap = (price_prev - active_st.shift(1)) / price_prev * 100.0
    short_gap = (active_st.shift(1) - price_prev) / price_prev * 100.0

    x["st_gap_prev_pct"] = np.where(
        st_dir_prev > 0,
        long_gap,
        np.where(st_dir_prev < 0, short_gap, np.nan),
    )

    x["st_active_prev"] = active_st.shift(1)

    return x


def run_gap(z, threshold, start_ny=None, end_ny=None):
    """
    기존 run_backtest는 gate_3of4를 직접 사용하므로,
    gap 조건을 gate에 추가한 뒤 동일 엔진으로 실행.
    """
    x = z.copy()
    base = x["gate_3of4"].fillna(False)
    gap_ok = x["st_gap_prev_pct"].ge(float(threshold)).fillna(False)
    x["gate_3of4"] = base & gap_ok

    # Keep the same fixed strategy. ATR is also fixed explicitly.
    global ATR_MULT
    old_atr = ATR_MULT
    ATR_MULT = FIXED_ATR
    try:
        return run_backtest(
            x,
            FIXED_CUTOFF,
            side_mode="BOTH",
            start_ny=start_ny,
            end_ny=end_ny,
        )
    finally:
        ATR_MULT = old_atr


def pf_label(v):
    return "inf" if np.isinf(v) else f"{v:.3f}"


def monthly_stats(tdf):
    if tdf.empty:
        return pd.DataFrame(
            columns=["month", "trades", "winrate_pct", "avg_trade_pct", "PF"]
        )
    x = tdf.copy()
    x["exit_time"] = pd.to_datetime(x["exit_time"], utc=True)
    x["month"] = (
        x["exit_time"]
        .dt.tz_convert("America/New_York")
        .dt.strftime("%Y-%m")
    )

    rows = []
    for month, g in x.groupby("month", sort=True):
        wins = g.loc[g["return_pct"] > 0, "return_pct"].sum()
        losses = -g.loc[g["return_pct"] < 0, "return_pct"].sum()
        pf = wins / losses if losses > 0 else (np.inf if wins > 0 else 0.0)
        rows.append({
            "month": month,
            "trades": len(g),
            "winrate_pct": (g["return_pct"] > 0).mean() * 100,
            "avg_trade_pct": g["return_pct"].mean(),
            "PF": pf,
        })
    return pd.DataFrame(rows)


def main_gap():
    print("=" * 126)
    print("🚀 USA G1 SUPERTREND-GAP / FLIP-STRENGTH REFINEMENT + WALK-FORWARD")
    print("=" * 126)
    print("고정: ST12/3.5 + Context3/4 + ATR1.25 + 25% + OPEN75분 + Flip<=50분")
    print("고정: confirmation=0 + regime 최대1회 + no overnight + no same-bar")
    print("고정: 신규진입 cutoff = 12:00 ET | direction = BOTH")
    print(f"KIS 왕복비용 = {KIS_COST_PCT*100:.5f}%")
    print("ST gap threshold(%) =", GAP_THRESHOLDS)
    print("최소 train 거래수 = 8")
    print("=" * 126)

    z = add_flip_info(build_signals(prepare()))
    z = add_st_gap(z)

    print("\n[ST GAP sanity]")
    print(
        z["st_gap_prev_pct"]
        .describe()
        .round(4)
        .to_string()
    )

    print("\n[1] GAP SWEEP")
    rows = []
    monthly_rows = []

    for th in GAP_THRESHOLDS:
        rfull = run_gap(z, th)
        roos = run_gap(z, th, OOS_START, OOS_END)

        rows.append({
            "gap_threshold_pct": th,
            "FULL_return_pct": rfull["return_pct"],
            "FULL_mdd_pct": rfull["mdd_pct"],
            "FULL_trades": rfull["trades"],
            "FULL_PF": rfull["PF"],
            "OOS_return_pct": roos["return_pct"],
            "OOS_mdd_pct": roos["mdd_pct"],
            "OOS_trades": roos["trades"],
            "OOS_winrate_pct": roos["winrate_pct"],
            "OOS_PF": roos["PF"],
            "OOS_avg_trade_pct": roos["avg_trade_pct"],
            "OOS_worst_trade_pct": roos["worst_trade_pct"],
            "OOS_ATR_exits": roos["atr_exits"],
            "OOS_MARKET_CLOSE": roos["market_close_exits"],
        })

        mm = monthly_stats(roos["trade_log"])
        if not mm.empty:
            mm.insert(0, "gap_threshold_pct", th)
            monthly_rows.append(mm)

        print(
            f"GAP>={th:>4.2f}% | "
            f"FULL {rfull['return_pct']:>7.3f}% PF={pf_label(rfull['PF']):>6} T={rfull['trades']:>3d} | "
            f"OOS {roos['return_pct']:>7.3f}% PF={pf_label(roos['PF']):>6} "
            f"T={roos['trades']:>3d} WR={roos['winrate_pct']:>6.2f}% "
            f"avg={roos['avg_trade_pct']:>7.3f}%"
        )

    sweep_df = pd.DataFrame(rows)
    monthly_df = (
        pd.concat(monthly_rows, ignore_index=True)
        if monthly_rows else pd.DataFrame()
    )

    print("\n" + "=" * 126)
    print("[2] 3-FOLD WALK-FORWARD: GAP 선택")

    wf_rows = []
    wf_trade_rows = []

    for fold_name, train_end, test_start, test_end in FOLDS:
        train_rows = []
        for th in GAP_THRESHOLDS:
            tr = run_gap(z, th, end_ny=train_end)
            train_rows.append({
                "gap_threshold_pct": th,
                "return_pct": tr["return_pct"],
                "mdd_pct": tr["mdd_pct"],
                "trades": tr["trades"],
                "PF": tr["PF"],
            })

        trdf = pd.DataFrame(train_rows)
        eligible = trdf[trdf["trades"] >= 8].copy()
        if eligible.empty:
            eligible = trdf.copy()

        eligible = eligible.sort_values(
            ["return_pct", "PF", "mdd_pct"],
            ascending=[False, False, False],
        )
        selected = eligible.iloc[0]
        selected_th = float(selected["gap_threshold_pct"])

        test = run_gap(
            z,
            selected_th,
            start_ny=test_start,
            end_ny=test_end,
        )

        print("\n" + "-" * 126)
        print(
            f"{fold_name}: train <= {train_end.date()} | "
            f"test {test_start.date()}~{test_end.date()}"
        )
        print(
            f"선택 GAP >= {selected_th:.2f}% | "
            f"TRAIN ret={selected['return_pct']:.3f}% | "
            f"MDD={selected['mdd_pct']:.3f}% | "
            f"trades={int(selected['trades'])} | PF={selected['PF']:.3f}"
        )
        print(
            f"TEST  ret={test['return_pct']:.3f}% | "
            f"MDD={test['mdd_pct']:.3f}% | "
            f"trades={test['trades']} | "
            f"WR={test['winrate_pct']:.2f}% | PF={test['PF']:.3f}"
        )
        print("TRAIN 후보")
        print(trdf.round(4).to_string(index=False))

        wf_rows.append({
            "fold": fold_name,
            "train_end": train_end,
            "selected_gap_threshold_pct": selected_th,
            "train_return_pct": selected["return_pct"],
            "train_mdd_pct": selected["mdd_pct"],
            "train_trades": int(selected["trades"]),
            "train_PF": selected["PF"],
            "test_return_pct": test["return_pct"],
            "test_mdd_pct": test["mdd_pct"],
            "test_trades": test["trades"],
            "test_winrate_pct": test["winrate_pct"],
            "test_PF": test["PF"],
            "test_avg_trade_pct": test["avg_trade_pct"],
            "test_ATR_exits": test["atr_exits"],
            "test_MARKET_CLOSE": test["market_close_exits"],
        })

        if not test["trade_log"].empty:
            td = test["trade_log"].copy()
            td["fold"] = fold_name
            td["selected_gap_threshold_pct"] = selected_th
            wf_trade_rows.append(td)

    wf_df = pd.DataFrame(wf_rows)

    print("\n[3] WF 요약")
    print(wf_df.round(4).to_string(index=False))

    wf_asset = float(INITIAL)
    for r in wf_rows:
        wf_asset *= 1.0 + r["test_return_pct"] / 100.0

    print(f"\n연속 WF 가상 자산 = {wf_asset:.0f}")
    print(f"연속 WF 누적수익률 = {(wf_asset / INITIAL - 1) * 100:.3f}%")

    print("\n[4] GAP 선택 안정성")
    stability = (
        wf_df.groupby("selected_gap_threshold_pct", as_index=False)
        .agg(
            selected_folds=("fold", "count"),
            test_return_sum_pct=("test_return_pct", "sum"),
            test_return_avg_pct=("test_return_pct", "mean"),
            positive_folds=("test_return_pct", lambda s: int((s > 0).sum())),
        )
        .sort_values(
            ["selected_folds", "test_return_sum_pct"],
            ascending=[False, False],
        )
    )
    print(stability.round(4).to_string(index=False))

    print("\n[5] 동일 WF test 구간 기준 고정 GAP 비교")
    fixed_rows = []
    for th in GAP_THRESHOLDS:
        vals = []
        for fold_name, train_end, test_start, test_end in FOLDS:
            t = run_gap(z, th, start_ny=test_start, end_ny=test_end)
            vals.append(t["return_pct"])
            fixed_rows.append({
                "fold": fold_name,
                "gap_threshold_pct": th,
                "return_pct": t["return_pct"],
                "mdd_pct": t["mdd_pct"],
                "trades": t["trades"],
                "PF": t["PF"],
            })
        print(
            f"GAP>={th:>4.2f}% | "
            f"3-fold test 단순합={sum(vals):>7.3f}% | "
            f"평균={np.mean(vals):>7.3f}%"
        )

    fixed_df = pd.DataFrame(fixed_rows)
    wf_trades_df = (
        pd.concat(wf_trade_rows, ignore_index=True)
        if wf_trade_rows else pd.DataFrame()
    )

    print("\n[6] 9월 residual trade / GAP 값")
    ro = run_gap(z, 0.0, OOS_START, OOS_END)
    if not ro["trade_log"].empty:
        t = ro["trade_log"].copy()
        t["entry_time"] = pd.to_datetime(t["entry_time"], utc=True)
        t = t[
            t["entry_time"].dt.tz_convert("America/New_York").dt.month.eq(9)
        ].copy()
        if not t.empty:
            # Match each entry timestamp to the most recent master row and expose gap.
            lookup = z[["dt", "st_gap_prev_pct"]].copy()
            lookup["dt"] = pd.to_datetime(lookup["dt"], utc=True)
            t["entry_time"] = pd.to_datetime(t["entry_time"], utc=True)
            t = pd.merge_asof(
                t.sort_values("entry_time"),
                lookup.sort_values("dt"),
                left_on="entry_time",
                right_on="dt",
                direction="backward",
            )
            print(
                t[
                    [
                        "entry_time", "entry_symbol", "return_pct",
                        "gross_return_pct", "reason",
                        "minutes_since_flip_entry", "st_gap_prev_pct",
                    ]
                ].to_string(index=False)
            )

    print("\n[7] 저장")
    sweep_df.to_csv("USA_G1_STGAP_SWEEP_KIS.csv", index=False)
    monthly_df.to_csv("USA_G1_STGAP_MONTHLY_KIS.csv", index=False)
    wf_df.to_csv("USA_G1_STGAP_WF_KIS.csv", index=False)
    stability.to_csv("USA_G1_STGAP_WF_STABILITY_KIS.csv", index=False)
    fixed_df.to_csv("USA_G1_STGAP_WF_FIXED_COMPARE_KIS.csv", index=False)
    if not wf_trades_df.empty:
        wf_trades_df.to_csv("USA_G1_STGAP_WF_TRADES_KIS.csv", index=False)

    print("USA_G1_STGAP_SWEEP_KIS.csv")
    print("USA_G1_STGAP_MONTHLY_KIS.csv")
    print("USA_G1_STGAP_WF_KIS.csv")
    print("USA_G1_STGAP_WF_STABILITY_KIS.csv")
    print("USA_G1_STGAP_WF_FIXED_COMPARE_KIS.csv")
    print("USA_G1_STGAP_WF_TRADES_KIS.csv")
    print("\n✅ 확인: same-bar=0 / overnight=0은 기존 run_backtest 고정 조건")


if __name__ == "__main__":
    main_gap()
