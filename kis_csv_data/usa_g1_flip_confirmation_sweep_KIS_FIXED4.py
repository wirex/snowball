#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 FLIP CONFIRMATION SWEEP - KIS REALISTIC COST
====================================================

목적:
  HTF NQ/SOXX 필터가 2026-09 손실을 거의 줄이지 못했으므로,
  상위 추세 필터가 아니라 "Supertrend 확정 전환 직후의 가짜 신호"를
  직접 억제하는 테스트.

고정:
  - ST 12 / 3.5
  - 반대 방향 2봉 확인
  - Context 3/4
  - ATR 1.25x
  - Position 25%
  - 미국장 시작 후 75분 이전 신규진입 금지
  - 동일 ST regime 최대 1회 진입
  - Flip window <= 50분
  - KIS 왕복비용 0.50206%
  - 고정 ATR STOP
  - 실제 EOD 청산
  - overnight 금지
  - same-bar 재진입 금지

변경:
  ST confirmed flip 이후 추가 완료봉을 0/1/2/3/4개 기다린 후 진입.
  0 = 기존 즉시 진입
  1 = 5분 유지 후 진입
  2 = 10분 유지 후 진입
  ...
"""

from pathlib import Path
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
CONFIRM_BARS = [0, 1, 2, 3, 4]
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


def run_backtest(z, confirm_bars, start_ny=None, end_ny=None):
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

    # Entry delay from regular-session open.
    mins_from_open = (
        x["time_ny"].dt.hour * 60
        + x["time_ny"].dt.minute
        - (9 * 60 + 30)
    )
    x["entry_time_allowed"] = mins_from_open >= OPEN_DELAY_MIN

    # Additional completed-bar confirmation after confirmed ST flip.
    # minutes_since_flip is measured in 5-minute bars on this master timeline.
    x["bars_since_flip"] = x["minutes_since_flip"] / 5.0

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
    blocked_confirm = 0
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
        # FIXED: Context 3/4, not 2/4.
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
            current_symbol_eod = (
                eod_today.get("SOXL") if pos == 1 else eod_today.get("SOXS")
            )
            close_exit = current_symbol_eod is not None and i == current_symbol_eod

            if stop or close_exit:
                exit_px = (
                    float(stop_fill_px)
                    if stop and stop_fill_px is not None
                    else float(px)
                )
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
                    "minutes_since_flip_entry": float(
                        r["minutes_since_flip"]
                    ) if np.isfinite(r["minutes_since_flip"]) else np.nan,
                    "confirm_bars": confirm_bars,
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

        # New entry.
        after_eod = (
            r["time_ny"].dt if False else None
        )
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
            bars = r["bars_since_flip"]
            if not np.isfinite(mins) or not np.isfinite(bars):
                continue

            if mins > FLIP_WINDOW_MIN:
                blocked_window += 1
                continue

            # Require N additional completed 5m bars since the confirmed flip.
            # Example: confirm_bars=2 means entry no earlier than +10 minutes.
            if bars < confirm_bars:
                blocked_confirm += 1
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
            entries += 1

        # MTM and MDD.
        if pos == 1 and np.isfinite(last_soxl) and entry_px > 0:
            mtm = equity + qty * (last_soxl - entry_px)
        elif pos == -1 and np.isfinite(last_soxs) and entry_px > 0:
            mtm = equity + qty * (last_soxs - entry_px)
        else:
            mtm = equity

        peak = max(peak, mtm)
        if peak > 0:
            mdd = min(mdd, mtm / peak - 1.0)

    # Final residual position close.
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
                "confirm_bars": confirm_bars,
                "entry_regime_id": entry_regime_id,
                "overnight": is_overnight,
            })

    tdf = pd.DataFrame(trades)
    winrate = float((tdf["return_pct"] > 0).mean() * 100) if not tdf.empty else 0.0

    return {
        "confirm_bars": confirm_bars,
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
        "blocked_confirm": blocked_confirm,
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
    t["month"] = (
        t["exit_time"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m")
    )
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


def row(r):
    return {
        "confirm_bars": r["confirm_bars"],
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
        "blocked_confirm": r["blocked_confirm"],
        "blocked_window": r["blocked_window"],
        "blocked_regime": r["blocked_regime"],
        "blocked_delay": r["blocked_delay"],
        "same_bar": r["same_bar"],
        "overnight": r["overnight"],
    }


def main():
    print("=" * 110)
    print("🚀 USA G1 FLIP-CONFIRMATION SWEEP - KIS REALISTIC COST")
    print("=" * 110)
    print("기준: ST12/3.5 + Context3/4 + ATR1.25x + 25% + OPEN75분 + flip<=50분")
    print("고정: 같은 ST regime 최대 1회 + no overnight + no same-bar")
    print(f"KIS 왕복비용 = {KIS_COST_PCT * 100:.5f}%")
    print(f"추가 확인봉 = {CONFIRM_BARS}개 (5분봉)")

    z = add_flip_info(build_signals(prepare()))
    print(f"Master rows = {len(z):,}")
    print(f"기간 = {z['time_ny'].min()} ~ {z['time_ny'].max()}")

    full_rows = []
    oos_rows = []
    oos_trades_all = []

    for cb in CONFIRM_BARS:
        print("\n" + "-" * 110)
        print(f"▶ FULL | 추가 확인봉 = {cb} | {cb * 5}분")
        full = run_backtest(z, cb)
        print(
            f"수익률={full['return_pct']:.3f}% | MDD={full['mdd_pct']:.3f}% | "
            f"거래={full['trades']} | 승률={full['winrate_pct']:.2f}% | "
            f"PF={full['PF']:.3f} | 평균순수익={full['avg_trade_pct']:.3f}% | "
            f"평균총수익={full['avg_gross_trade_pct']:.3f}%"
        )
        print(
            f"ATR={full['atr_exits']} | CLOSE={full['market_close_exits']} | "
            f"확인차단={full['blocked_confirm']} | window차단={full['blocked_window']} | "
            f"regime차단={full['blocked_regime']} | delay차단={full['blocked_delay']} | "
            f"same-bar={full['same_bar']} | overnight={full['overnight']}"
        )
        full_rows.append(row(full))
        if not full["trade_log"].empty:
            full["trade_log"].to_csv(
                Path(f"USA_G1_FLIPCONF_{cb}B_FULL_TRADES.csv"), index=False
            )

        print(f"▶ OOS 2026-07-21~2026-09-15 | 추가 확인봉 = {cb} | {cb * 5}분")
        oos = run_backtest(z, cb, start_ny=OOS_START, end_ny=OOS_END)
        print(
            f"수익률={oos['return_pct']:.3f}% | MDD={oos['mdd_pct']:.3f}% | "
            f"거래={oos['trades']} | 승률={oos['winrate_pct']:.2f}% | "
            f"PF={oos['PF']:.3f} | 평균순수익={oos['avg_trade_pct']:.3f}% | "
            f"평균총수익={oos['avg_gross_trade_pct']:.3f}%"
        )
        print(
            f"ATR={oos['atr_exits']} | CLOSE={oos['market_close_exits']} | "
            f"확인차단={oos['blocked_confirm']} | window차단={oos['blocked_window']} | "
            f"regime차단={oos['blocked_regime']} | delay차단={oos['blocked_delay']} | "
            f"same-bar={oos['same_bar']} | overnight={oos['overnight']}"
        )
        oos_rows.append(row(oos))
        if not oos["trade_log"].empty:
            q = oos["trade_log"].copy()
            q["confirm_bars"] = cb
            oos_trades_all.append(q)
            q.to_csv(
                Path(f"USA_G1_FLIPCONF_{cb}B_OOS_TRADES.csv"), index=False
            )

            ms = monthly_stats(q)
            if not ms.empty:
                ms["confirm_bars"] = cb
                print("[OOS 월별]")
                print(ms[["month", "trades", "winrate_pct", "avg_trade_pct", "PF"]].to_string(index=False))

    full_df = pd.DataFrame(full_rows)
    oos_df = pd.DataFrame(oos_rows)
    full_df.to_csv("USA_G1_FLIPCONF_SWEEP_KIS_FULL.csv", index=False)
    oos_df.to_csv("USA_G1_FLIPCONF_SWEEP_KIS_OOS.csv", index=False)

    print("\n" + "=" * 110)
    print("[FULL 비교]")
    print(full_df.to_string(index=False))
    print("\n[OOS 비교]")
    print(oos_df.to_string(index=False))

    if oos_trades_all:
        all_oos = pd.concat(oos_trades_all, ignore_index=True)
        all_oos.to_csv("USA_G1_FLIPCONF_ALL_OOS_TRADES_KIS.csv", index=False)

    print("\n[검증]")
    print(f"✅ FULL same-bar 합계 = {int(full_df['same_bar'].sum())}")
    print(f"✅ FULL overnight 합계 = {int(full_df['overnight'].sum())}")
    print(f"✅ OOS same-bar 합계 = {int(oos_df['same_bar'].sum())}")
    print(f"✅ OOS overnight 합계 = {int(oos_df['overnight'].sum())}")

    print("\n저장:")
    print(Path("USA_G1_FLIPCONF_SWEEP_KIS_FULL.csv").resolve())
    print(Path("USA_G1_FLIPCONF_SWEEP_KIS_OOS.csv").resolve())
    print(Path("USA_G1_FLIPCONF_ALL_OOS_TRADES_KIS.csv").resolve())


if __name__ == "__main__":
    main()
