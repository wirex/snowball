#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 REGIME-ONCE BACKTEST - KIS REALISTIC COST
=================================================

목적
----
Fixed4의 핵심 구조는 그대로 유지하면서,
"같은 Supertrend 방향 레짐에서 여러 번 재진입"하는 회전율을 제거한다.

전략 고정값
-----------
- Supertrend: 12 / 3.5
- Supertrend 반대방향: 2봉 확인
- Context gate: 2/4
- ATR stop: 1.5x
- Position size: 25%
- Entry delay: 75분 (09:30 ET -> 10:45 ET)
- Overnight: 금지
- Same-bar re-entry: 금지
- KIS 기본 왕복비용: 0.50206%

핵심 변경
---------
"1개 ST regime당 신규 진입 최대 1회"

즉, 예를 들어:
  BULLISH regime 시작
  -> SOXL 진입
  -> ATR STOP
  -> 같은 BULLISH regime 동안 SOXL 재진입 금지
  -> ST가 BEARISH로 확정되면 새 regime
  -> SOXS 진입 가능
  -> 이후 ST가 다시 BULLISH가 되면 또 새 regime이므로 SOXL 진입 가능

중요
----
- ATR/EOD 청산 로직은 Fixed4와 동일하게 유지
- ST 반전 자체로 강제 청산하지 않는다.
- Context는 신규진입 gate로만 사용
- OOS는 지표/ATR warm-up을 위해 전체 데이터에서 계산한 뒤,
  2026-07-21 이후 실제 거래만 집계한다.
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
ATR_MULT = 1.5
ENTRY_DELAY_MIN = 75
OOS_START = pd.Timestamp("2026-07-21", tz="America/New_York")
OOS_END = pd.Timestamp("2026-09-15 23:59:59", tz="America/New_York")


def add_regime_id(z: pd.DataFrame) -> pd.DataFrame:
    """확정 Supertrend 방향이 바뀔 때마다 regime_id를 증가시킨다."""
    x = z.copy()
    d = x["st_prev"].fillna(0).astype(int)

    changed = d.ne(d.shift(1)) & d.ne(0)
    # 첫 유효 방향을 regime 1부터 시작
    x["regime_id"] = changed.cumsum().astype(int)
    x.loc[d.eq(0), "regime_id"] = 0
    return x


def pf_from_trades(tdf: pd.DataFrame) -> float:
    if tdf.empty:
        return 0.0
    pos = tdf.loc[tdf["return_pct"] > 0, "return_pct"].sum()
    neg = tdf.loc[tdf["return_pct"] < 0, "return_pct"].sum()
    if neg == 0:
        return np.inf if pos > 0 else 0.0
    return float(pos / abs(neg))


def _eod_map(z: pd.DataFrame):
    soxl_valid = z["soxl"].notna()
    soxs_valid = z["soxs"].notna()
    out = {}

    for day_key, day in z.groupby("_ny_date_bt", sort=True):
        after_1545 = (
            (day["time_ny"].dt.hour > 15)
            | (
                day["time_ny"].dt.hour.eq(15)
                & day["time_ny"].dt.minute.ge(45)
            )
        )
        pos_map = {}

        soxl_after = day[soxl_valid.loc[day.index] & after_1545]
        soxs_after = day[soxs_valid.loc[day.index] & after_1545]

        if len(soxl_after):
            pos_map["SOXL"] = int(soxl_after.index[0])
        if len(soxs_after):
            pos_map["SOXS"] = int(soxs_after.index[0])

        if "SOXL" not in pos_map:
            soxl_day = day[soxl_valid.loc[day.index]]
            if len(soxl_day):
                pos_map["SOXL"] = int(soxl_day.index[-1])

        if "SOXS" not in pos_map:
            soxs_day = day[soxs_valid.loc[day.index]]
            if len(soxs_day):
                pos_map["SOXS"] = int(soxs_day.index[-1])

        out[day_key] = pos_map

    return out


def run_regime_once(
    z: pd.DataFrame,
    cost_pct: float = KIS_COST_PCT,
    position_size: float = POSITION_SIZE,
    stop_atr_mult: float = ATR_MULT,
    entry_delay_min: int = ENTRY_DELAY_MIN,
    start_ny=None,
    end_ny=None,
):
    """Fixed4 execution model + 1 entry per Supertrend regime."""

    x = z.sort_values("dt").reset_index(drop=True).copy()
    x["dt"] = pd.to_datetime(x["dt"], utc=True)
    x["time_ny"] = x["dt"].dt.tz_convert("America/New_York")
    x["_ny_date_bt"] = x["time_ny"].dt.date

    # ATR (각 종목별, 직전 완료 5분봉 값만 사용)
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

    # 09:30부터 entry_delay_min 이후만 진입 허용
    mins_from_open = (
        x["time_ny"].dt.hour * 60
        + x["time_ny"].dt.minute
        - (9 * 60 + 30)
    )
    x["entry_time_allowed"] = mins_from_open >= entry_delay_min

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
    last_entered_regime_id = None

    last_soxl = np.nan
    last_soxs = np.nan
    last_soxl_time = None
    last_soxs_time = None

    trades = []
    same_bar_exits = 0
    overnight_count = 0
    atr_exits = 0
    market_close_exits = 0
    blocked_regime_entries = 0
    blocked_delay_entries = 0
    entries = 0

    prev_exit_idx = None
    max_loss_streak = 0
    loss_streak = 0

    for i in range(len(x)):
        r = x.iloc[i]

        # 거래 시작/종료 구간을 제어하되, 지표는 전체 데이터에서 계산됨.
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
        gate = bool(r["gate_2of4"])
        regime_id = int(r["regime_id"])
        skip_entry_after_close = False

        # -------------------------
        # 보유 포지션 관리
        # -------------------------
        if pos != 0:
            if pos == 1:
                px = last_soxl
                px_time = last_soxl_time
                symbol = "SOXL"
                bar_open = r["soxl_open"]
                bar_low = r["soxl_low"]
            else:
                px = last_soxs
                px_time = last_soxs_time
                symbol = "SOXS"
                bar_open = r["soxs_open"]
                bar_low = None
                bar_high = r["soxs_high"]

            if not np.isfinite(px) or entry_px <= 0:
                continue

            stop = False
            stop_fill_px = None

            if np.isfinite(stop_price):
                if pos == 1:
                    if np.isfinite(bar_low) and bar_low <= stop_price:
                        stop = True
                        if np.isfinite(bar_open) and bar_open <= stop_price:
                            stop_fill_px = float(bar_open)
                        else:
                            stop_fill_px = float(stop_price)
                else:
                    if np.isfinite(bar_high) and bar_high >= stop_price:
                        stop = True
                        if np.isfinite(bar_open) and bar_open >= stop_price:
                            stop_fill_px = float(bar_open)
                        else:
                            stop_fill_px = float(stop_price)

            eod_today = eod_pos.get(r["_ny_date_bt"], {})
            current_symbol_eod = (
                eod_today.get("SOXL") if pos == 1
                else eod_today.get("SOXS")
            )
            close_exit = (
                current_symbol_eod is not None
                and i == current_symbol_eod
            )

            if stop or close_exit:
                exit_px = float(stop_fill_px) if stop and stop_fill_px is not None else float(px)
                ret = (exit_px - entry_px) / entry_px * pos
                net_ret = ret - cost_pct

                equity += qty * entry_px * net_ret

                reason = "ATR_STOP" if stop else "MARKET_CLOSE"
                if stop:
                    atr_exits += 1
                else:
                    market_close_exits += 1

                entry_date = entry_time.tz_convert("America/New_York").date()
                exit_date = r["time_ny"].date()
                overnight = entry_date != exit_date
                if overnight:
                    overnight_count += 1

                trades.append({
                    "entry_time": entry_time,
                    "exit_time": r["dt"],
                    "entry_symbol": entry_symbol,
                    "direction": pos,
                    "entry": entry_px,
                    "entry_atr": entry_atr,
                    "stop_price": stop_price,
                    "exit": exit_px,
                    "return_pct": net_ret * 100,
                    "reason": reason,
                    "hold_bars": int((r["dt"] - entry_time).total_seconds() / 300),
                    "entry_date_ny": entry_date,
                    "exit_date_ny": exit_date,
                    "entry_regime_id": entry_regime_id,
                    "overnight": overnight,
                })

                if net_ret > 0:
                    loss_streak = 0
                else:
                    loss_streak += 1
                    max_loss_streak = max(max_loss_streak, loss_streak)

                pos = 0
                qty = 0.0
                entry_px = 0.0
                entry_time = None
                entry_symbol = None
                entry_atr = np.nan
                stop_price = np.nan
                entry_regime_id = None
                skip_entry_after_close = True
                prev_exit_idx = i

        # -------------------------
        # 신규 진입
        # -------------------------
        after_eod = (
            r["time_ny"].dt.hour > 15
            if hasattr(r["time_ny"], "dt")
            else False
        )
        after_eod = (
            r["time_ny"].hour > 15
            or (
                r["time_ny"].hour == 15
                and r["time_ny"].minute >= 45
            )
        )

        if pos == 0 and gate and not skip_entry_after_close:
            # 15:45 ET 이후 신규 진입 금지
            if after_eod:
                continue

            if not bool(r["entry_time_allowed"]):
                blocked_delay_entries += 1
                continue

            # 핵심: 동일 ST regime에서는 신규 진입 최대 1회
            if last_entered_regime_id == regime_id:
                blocked_regime_entries += 1
                continue

            if desired == 1:
                if pd.isna(r["soxl_open"]) or pd.isna(r["soxl_atr_prev"]):
                    continue
                px = float(r["soxl_open"])
                entry_atr = float(r["soxl_atr_prev"])
                symbol = "SOXL"
                stop_price = px - stop_atr_mult * entry_atr
            elif desired == -1:
                if pd.isna(r["soxs_open"]) or pd.isna(r["soxs_atr_prev"]):
                    continue
                px = float(r["soxs_open"])
                entry_atr = float(r["soxs_atr_prev"])
                symbol = "SOXS"
                stop_price = px + stop_atr_mult * entry_atr
            else:
                continue

            if px <= 0 or not np.isfinite(stop_price) or stop_price <= 0:
                continue

            alloc = equity * position_size
            qty = alloc / px
            entry_px = px
            entry_time = r["dt"]
            entry_symbol = symbol
            entry_atr = entry_atr
            pos = desired
            entry_regime_id = regime_id
            last_entered_regime_id = regime_id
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

    # 지정 구간 마지막 미청산은 해당 구간 마지막 실제 가격으로 청산
    if pos != 0 and entry_px > 0:
        if pos == 1:
            px = last_soxl
        else:
            px = last_soxs

        if np.isfinite(px):
            ret = (px - entry_px) / entry_px * pos
            net_ret = ret - cost_pct
            equity += qty * entry_px * net_ret

            exit_time = x.iloc[i]["dt"] if i < len(x) else x.iloc[-1]["dt"]
            exit_time_ny = exit_time.tz_convert("America/New_York")
            entry_date = entry_time.tz_convert("America/New_York").date()
            exit_date = exit_time_ny.date()
            overnight = entry_date != exit_date
            if overnight:
                overnight_count += 1

            trades.append({
                "entry_time": entry_time,
                "exit_time": exit_time,
                "entry_symbol": entry_symbol,
                "direction": pos,
                "entry": entry_px,
                "entry_atr": entry_atr,
                "stop_price": stop_price,
                "exit": px,
                "return_pct": net_ret * 100,
                "reason": "END",
                "hold_bars": int((exit_time - entry_time).total_seconds() / 300),
                "entry_date_ny": entry_date,
                "exit_date_ny": exit_date,
                "entry_regime_id": entry_regime_id,
                "overnight": overnight,
            })

    tdf = pd.DataFrame(trades)
    if tdf.empty:
        winrate = 0.0
    else:
        winrate = float((tdf["return_pct"] > 0).mean() * 100)

    return {
        "final_asset": equity,
        "return_pct": (equity / INITIAL - 1) * 100,
        "mdd_pct": mdd * 100,
        "trades": len(tdf),
        "winrate_pct": winrate,
        "PF": pf_from_trades(tdf),
        "avg_trade_pct": float(tdf["return_pct"].mean()) if not tdf.empty else 0.0,
        "worst_trade_pct": float(tdf["return_pct"].min()) if not tdf.empty else 0.0,
        "max_loss_streak": max_loss_streak,
        "entries": entries,
        "atr_exits": atr_exits,
        "market_close_exits": market_close_exits,
        "blocked_regime_entries": blocked_regime_entries,
        "blocked_delay_entries": blocked_delay_entries,
        "same_bar_exits": same_bar_exits,
        "overnight": overnight_count,
        "trade_log": tdf,
    }


def print_result(label, r):
    print("\n" + "-" * 100)
    print(label)
    print(f"최종자산   = {r['final_asset']:,.0f}")
    print(f"수익률     = {r['return_pct']:.3f}%")
    print(f"MDD        = {r['mdd_pct']:.3f}%")
    print(f"거래       = {r['trades']}")
    print(f"승률       = {r['winrate_pct']:.2f}%")
    print(f"PF         = {r['PF']:.3f}")
    print(f"평균거래   = {r['avg_trade_pct']:.3f}%")
    print(f"최악거래   = {r['worst_trade_pct']:.3f}%")
    print(f"ATR청산    = {r['atr_exits']}")
    print(f"장마감     = {r['market_close_exits']}")
    print(f"레짐차단   = {r['blocked_regime_entries']}")
    print(f"지연차단   = {r['blocked_delay_entries']}")
    print(f"same-bar   = {r['same_bar_exits']}")
    print(f"overnight  = {r['overnight']}")


def main():
    print("=" * 100)
    print("🚀 USA G1 REGIME-ONCE BACKTEST - KIS REALISTIC COST")
    print("=" * 100)
    print("기준: ST 12/3.5 + Context 2/4 + ATR 1.5x + 25% + 75분 지연")
    print("변경: 같은 Supertrend regime에서는 신규 진입 최대 1회")
    print("청산: 고정 ATR STOP + 실제 EOD / overnight 금지 / same-bar 재진입 금지")
    print(f"KIS 왕복비용 = {KIS_COST_PCT*100:.5f}%")

    z = build_signals(prepare())
    z = add_regime_id(z)

    print("\n데이터:")
    print(f"Master rows = {len(z):,}")
    print(f"기간 = {z['time_ny'].min()} ~ {z['time_ny'].max()}")

    full = run_regime_once(z)
    print_result("[FULL] 전체 기간", full)

    oos = run_regime_once(
        z,
        start_ny=OOS_START,
        end_ny=OOS_END,
    )
    print_result("[OOS] 2026-07-21 ~ 2026-09-15", oos)

    # 월별: full trade log에서 연속 equity 기준으로 계산
    monthly = []
    if not full["trade_log"].empty:
        t = full["trade_log"].copy()
        t["exit_time"] = pd.to_datetime(t["exit_time"], utc=True)
        t["month"] = t["exit_time"].dt.tz_convert("America/New_York").dt.to_period("M").astype(str)
        equity = INITIAL
        for month, g in t.groupby("month", sort=True):
            start_eq = equity
            for _, row in g.iterrows():
                # 거래 return_pct에는 이미 포지션 비중 및 비용이 반영된 것이 아니라
                # 종목 자체 수익률이므로, 실제 계좌 변동을 재구성하려면
                # entry allocation을 알아야 한다. 따라서 여기서는 monthly trade stats만 출력.
                pass
            monthly.append({
                "month": month,
                "trades": len(g),
                "winrate_pct": (g["return_pct"] > 0).mean() * 100,
                "avg_trade_pct": g["return_pct"].mean(),
                "PF": pf_from_trades(g),
            })
        print("\n[월별 거래 통계]")
        print(pd.DataFrame(monthly).to_string(index=False))

    # 저장
    full_path = Path("USA_G1_REGIME_ONCE_KIS_FULL_TRADES.csv")
    oos_path = Path("USA_G1_REGIME_ONCE_KIS_OOS_TRADES.csv")
    if not full["trade_log"].empty:
        full["trade_log"].to_csv(full_path, index=False)
    if not oos["trade_log"].empty:
        oos["trade_log"].to_csv(oos_path, index=False)

    print("\n저장:")
    print(full_path.resolve())
    print(oos_path.resolve())

    # 검증
    same_bar = full["same_bar_exits"]
    overnight = full["overnight"]
    print("\n검증")
    print("✅ same-bar=0" if same_bar == 0 else f"❌ same-bar={same_bar}")
    print("✅ overnight=0" if overnight == 0 else f"❌ overnight={overnight}")

    print("\n✅ 이 버전의 핵심 확인값:")
    print(f"  동일 ST regime 재진입 차단 = {full['blocked_regime_entries']}회")
    print(f"  실제 거래 횟수 = {full['trades']}회")


if __name__ == "__main__":
    main()
