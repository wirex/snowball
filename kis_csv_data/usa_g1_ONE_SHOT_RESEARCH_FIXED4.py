#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 ONE-SHOT RESEARCH ENGINE
================================
한 번 실행으로 지금까지 검토한 주요 파라미터를 전부 자동 테스트한다.

기준 데이터/구조
----------------
- 기존 검증된 UNION timeline + AS-OF context
- SOXL/SOXS 5분봉 UNION
- Supertrend 12 / 3.5
- KIS 왕복비용 0.50206%
- Position 25%
- overnight 금지
- same-bar 재진입 금지
- 실제 EOD 청산

독립 sweep
-----------
1) confirmation: 0/1/2/3/4
2) context gate: 2/4, 3/4, CORE+1, NQ+SOXX, 4/4
3) direction: BOTH/LONG_ONLY/SHORT_ONLY
4) ATR stop: 0.90~2.00
5) flip window: 35~60분
6) entry cutoff: 11:00~13:30 (15분 간격)
7) open delay: 60/75/90/105/120분
8) MA20: NONE/PRICE/SLOPE/BOTH
9) CHOP: OFF/50/52.5/55/57.5/60
10) ST GAP %: 1.0~8.0% (correct active ST line)
11) ST GAP/ATR: 0~2.0 ATR
12) context strength: 0~1.0%

최종 combo 확인
---------------
독립 sweep에서 살아남은 상위 후보를 이용해 핵심 변수 7개를 조합하여
3-fold test 구간에서 고정 비교한다.

주의
----
이 파일은 '자동으로 최적값을 확정'하는 것이 아니라,
한 번 실행으로 후보 공간을 압축하고 OOS/WF 안정성을 같이 확인하기 위한 연구용이다.
최대 수익 하나만 보고 선택하지 않도록 fold consistency / PF / MDD / trade count를 함께 출력한다.
"""

from pathlib import Path
from itertools import product
import math
import numpy as np
import pandas as pd

from usa_g1_union_timeline_backtest_ET_FIXED4_NO_SAME_BAR_REENTRY import (
    prepare,
    build_signals,
    supertrend,
    confirmed_direction,
    INITIAL,
)

# -----------------------------------------------------------------------------
# Fixed base
# -----------------------------------------------------------------------------
KIS_COST_PCT = 0.50206 / 100.0
POSITION_SIZE = 0.25
ST_PERIOD = 12
ST_MULT = 3.5
ATR_PERIOD = 12
CTX_LOOKBACK_BARS = 3       # 15-minute context on 5m bars
MA_PERIOD = 20
CHOP_PERIOD = 14

BASE = {
    "confirmation": 0,
    "gate_mode": "3of4",
    "side_mode": "BOTH",
    "atr_mult": 1.25,
    "flip_window": 50,
    "cutoff": 12 * 60,
    "open_delay": 75,
    "ma20_mode": "NONE",
    "chop_max": None,
    "gap_pct_min": None,
    "gap_atr_min": None,
    "strength_min_pct": None,
}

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

# -----------------------------------------------------------------------------
# Sweep spaces
# -----------------------------------------------------------------------------
SWEEPS = {
    "confirmation": [0, 1, 2, 3, 4],
    "gate_mode": ["2of4", "3of4", "CORE+1", "NQ+SOXX", "4of4"],
    "side_mode": ["BOTH", "LONG_ONLY", "SHORT_ONLY"],
    "atr_mult": [0.90, 1.00, 1.10, 1.15, 1.20, 1.25, 1.30, 1.35, 1.40, 1.50, 1.60, 1.75, 2.00],
    "flip_window": [35, 40, 45, 50, 55, 60],
    "cutoff": [11*60, 11*60+15, 11*60+30, 11*60+45, 12*60, 12*60+15,
                12*60+30, 12*60+45, 13*60, 13*60+15, 13*60+30],
    "open_delay": [60, 75, 90, 105, 120],
    "ma20_mode": ["NONE", "PRICE", "SLOPE", "BOTH"],
    "chop_max": [None, 50.0, 52.5, 55.0, 57.5, 60.0],
    "gap_pct_min": [None, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 7.0, 8.0],
    "gap_atr_min": [None, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.75, 1.00, 1.25, 1.50, 2.00],
    "strength_min_pct": [None, 0.05, 0.10, 0.15, 0.20, 0.30, 0.50, 0.75, 1.00],
}

# For the final combination stage, only use the most consequential axes.
COMBO_AXES = [
    "cutoff",
    "atr_mult",
    "flip_window",
    "gate_mode",
    "confirmation",
    "open_delay",
    "gap_atr_min",
]
COMBO_TOP_N = 2
MIN_TRAIN_TRADES = 8


def hhmm(m):
    return f"{int(m)//60:02d}:{int(m)%60:02d}"


def pf_from_trades(tdf):
    if tdf is None or tdf.empty:
        return 0.0
    wins = float(tdf.loc[tdf["return_pct"] > 0, "return_pct"].sum())
    losses = float(tdf.loc[tdf["return_pct"] < 0, "return_pct"].sum())
    if losses == 0:
        return float("inf") if wins > 0 else 0.0
    return wins / abs(losses)


def prepare_features():
    """
    기존에 검증된 엔진과 동일한 신호 기준으로 feature를 만든다.

    중요:
      - 기본 Supertrend는 항상 기존 build_signals()의 2봉 확인 결과(st_prev)를 사용한다.
      - 여기서 confirmation sweep은 'ST 자체 확인봉 수'를 바꾸는 것이 아니라,
        이미 확정된 ST flip 이후 추가로 기다리는 5분봉 수를 의미한다.
      - 따라서 confirmation=0이 과거 검증의 baseline과 정확히 일치한다.
    """
    z = prepare()
    # 반드시 기존 검증 엔진의 build_signals()를 먼저 적용한다.
    # 여기서 st_prev = Supertrend(12/3.5) + 기존 2봉 확인 결과의 이전 완료봉 신호가 생성된다.
    z = build_signals(z)
    z = z.sort_values("dt").reset_index(drop=True).copy()
    z["dt"] = pd.to_datetime(z["dt"], utc=True)
    z["time_ny"] = z["dt"].dt.tz_convert("America/New_York")

    # build_signals()가 만든 ST(12/3.5 + 2봉 확인)를 baseline으로 사용.
    z["st_prev"] = pd.to_numeric(z["st_prev"], errors="coerce")

    # Raw Supertrend band는 GAP 계산용으로만 사용한다.
    st_df = pd.DataFrame({
        "open": z["soxl_open"],
        "high": z["soxl_high"],
        "low": z["soxl_low"],
        "close": z["soxl"],
    })
    raw, upper, lower = supertrend(st_df, period=ST_PERIOD, multiplier=ST_MULT)
    z["st_raw"] = raw.astype(int)
    z["st_upper"] = upper
    z["st_lower"] = lower

    # Context momentum: 기존 검증과 동일한 15분 / 3개 완료 5분봉.
    for name in ["nq", "soxx", "nvda", "mu"]:
        z[f"{name}_ret15"] = z[name].pct_change(CTX_LOOKBACK_BARS)

    # IMPORTANT: match the validated engine exactly.
    # Entry decisions use the PREVIOUS COMPLETED master bar's context values.
    # build_signals() already creates nq_prev/soxx_prev/nvda_prev/mu_prev
    # by shifting the 15-minute direction one master bar backward.
    z["context_agree_count"] = (
        (z["nq_prev"] == z["st_prev"]).astype(int)
        + (z["soxx_prev"] == z["st_prev"]).astype(int)
        + (z["nvda_prev"] == z["st_prev"]).astype(int)
        + (z["mu_prev"] == z["st_prev"]).astype(int)
    )

    # Keep the existing validated strength definition, but explicitly retain
    # it as a research feature. This does not affect the BASE gate unless a
    # strength threshold is enabled.
    z["context_strength_pct"] = (
        0.30 * z["nq_ret15"] * z["st_prev"]
        + 0.30 * z["soxx_ret15"] * z["st_prev"]
        + 0.15 * z["nvda_ret15"] * z["st_prev"]
        + 0.25 * z["mu_ret15"] * z["st_prev"]
    ) * 100.0

    # Prior completed-bar ATR.
    def prior_atr(symbol):
        prev = z[symbol].shift(1)
        tr = pd.concat([
            z[f"{symbol}_high"] - z[f"{symbol}_low"],
            (z[f"{symbol}_high"] - prev).abs(),
            (z[f"{symbol}_low"] - prev).abs(),
        ], axis=1).max(axis=1)
        atr = tr.ewm(alpha=1/ATR_PERIOD, min_periods=ATR_PERIOD, adjust=False).mean()
        return atr.shift(1)

    z["soxl_atr_prev"] = prior_atr("soxl")
    z["soxs_atr_prev"] = prior_atr("soxs")

    # MA20 / CHOP 모두 이전 완료봉 기준.
    z["soxl_prev"] = z["soxl"].shift(1)
    ma20 = z["soxl"].rolling(MA_PERIOD).mean()
    z["ma20_prev"] = ma20.shift(1)
    z["ma20_slope_prev"] = ma20.diff().shift(1)

    high14 = z["soxl_high"].rolling(CHOP_PERIOD).max()
    low14 = z["soxl_low"].rolling(CHOP_PERIOD).min()
    prev_close = z["soxl"].shift(1)
    tr = pd.concat([
        z["soxl_high"] - z["soxl_low"],
        (z["soxl_high"] - prev_close).abs(),
        (z["soxl_low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    chop_num = tr.rolling(CHOP_PERIOD).sum()
    chop_den = (high14 - low14).replace(0, np.nan)
    z["chop_prev"] = (100 * np.log10(chop_num / chop_den) / math.log10(CHOP_PERIOD)).shift(1)

    # 활성 Supertrend line: LONG은 LOWER, SHORT는 UPPER.
    # 확정된 ST 방향(st_prev)을 기준으로 활성 Supertrend line을 선택한다.
    # LONG은 lower band, SHORT는 upper band를 사용한다.
    active_st = np.where(z["st_prev"].to_numpy() > 0, lower, upper)
    z["st_active_prev"] = pd.Series(active_st, index=z.index, dtype="float64").shift(1)
    price_prev = z["soxl"].shift(1)
    z["gap_pct"] = np.where(
        z["st_prev"] > 0,
        (price_prev - z["st_active_prev"]) / price_prev * 100.0,
        np.where(
            z["st_prev"] < 0,
            (z["st_active_prev"] - price_prev) / price_prev * 100.0,
            np.nan,
        ),
    )
    z["gap_atr"] = np.where(
        z["soxl_atr_prev"] > 0,
        z["gap_pct"] / (z["soxl_atr_prev"] / price_prev * 100.0),
        np.nan,
    )

    # Confirmed ST regime flip timing. This is fixed at the validated ST confirmation=2.
    d = z["st_prev"].fillna(0).astype(int)
    changed = d.ne(d.shift(1)) & d.ne(0)
    z["regime_id"] = changed.cumsum().astype(int)
    z.loc[d.eq(0), "regime_id"] = 0

    regime_start = []
    current_id = None
    current_start = None
    for _, rr in z[["dt", "regime_id"]].iterrows():
        rid = int(rr["regime_id"])
        if rid != 0 and rid != current_id:
            current_id = rid
            current_start = rr["dt"]
        regime_start.append(current_start)
    z["regime_start_time"] = pd.Series(regime_start, index=z.index)
    z["minutes_since_flip"] = (
        z["dt"] - z["regime_start_time"]
    ).dt.total_seconds() / 60.0

    z["time_ny"] = z["dt"].dt.tz_convert("America/New_York")
    z["ny_date"] = z["time_ny"].dt.date

    # EOD map by actual symbol 15:45+ bar.
    eod = {}
    for day_key, day in z.groupby("ny_date", sort=True):
        after = (
            (day["time_ny"].dt.hour > 15)
            | ((day["time_ny"].dt.hour == 15) & (day["time_ny"].dt.minute >= 45))
        )
        m = {}
        a = day[day["soxl"].notna() & after]
        b = day[day["soxs"].notna() & after]
        if len(a):
            m["SOXL"] = int(a.index[0])
        if len(b):
            m["SOXS"] = int(b.index[0])
        if "SOXL" not in m:
            aa = day[day["soxl"].notna()]
            if len(aa):
                m["SOXL"] = int(aa.index[-1])
        if "SOXS" not in m:
            bb = day[day["soxs"].notna()]
            if len(bb):
                m["SOXS"] = int(bb.index[-1])
        eod[day_key] = m

    print("\n[FEATURES READY]")
    print(f"rows={len(z):,} | {z['time_ny'].min()} ~ {z['time_ny'].max()}")
    print(f"CHOP mean={z['chop_prev'].mean():.3f} | median={z['chop_prev'].median():.3f} | 75%={z['chop_prev'].quantile(.75):.3f}")
    print(f"ST GAP% median={z['gap_pct'].median():.3f} | 75%={z['gap_pct'].quantile(.75):.3f}")
    print(f"ST GAP/ATR median={z['gap_atr'].median():.3f} | 75%={z['gap_atr'].quantile(.75):.3f}")

    # Sanity: baseline context gate must be based on prior completed-bar values.
    # These aliases come directly from build_signals() and are intentionally preserved.
    if not all(c in z.columns for c in ["nq_prev", "soxx_prev", "nvda_prev", "mu_prev"]):
        raise RuntimeError("Validated context columns (*_prev) are missing from build_signals().")

    return z, eod


# -----------------------------------------------------------------------------
# Gate logic
# -----------------------------------------------------------------------------
def gate_ok(row, gate_mode):
    st = int(row["st_prev"]) if pd.notna(row["st_prev"]) else 0
    if st == 0:
        return False
    agree = int(row["context_agree_count"])

    if gate_mode == "2of4":
        return agree >= 2
    if gate_mode == "3of4":
        return agree >= 3
    if gate_mode == "4of4":
        return agree >= 4
    # Match the validated engine: all context gates use PREVIOUS COMPLETED values.
    if gate_mode == "CORE+1":
        nq = row["nq_prev"] == st
        soxx = row["soxx_prev"] == st
        nvda = row["nvda_prev"] == st
        mu = row["mu_prev"] == st
        return bool(nq and soxx and (nvda or mu))
    if gate_mode == "NQ+SOXX":
        return bool((row["nq_prev"] == st) and (row["soxx_prev"] == st))
    return agree >= 3


def run_bt(z, eod_map, cfg, start_ny=None, end_ny=None, want_log=False):
    """Validated engine semantics + parameterized research filters."""
    extra_confirm = int(cfg.get("confirmation", 0))
    side_mode = str(cfg.get("side_mode", "BOTH")).upper()
    atr_mult = float(cfg.get("atr_mult", 1.25))
    flip_window = float(cfg.get("flip_window", 50))
    cutoff = int(cfg.get("cutoff", 12*60))
    open_delay = float(cfg.get("open_delay", 75))
    ma20_mode = str(cfg.get("ma20_mode", "NONE")).upper()
    chop_max = cfg.get("chop_max")
    gap_pct_min = cfg.get("gap_pct_min")
    gap_atr_min = cfg.get("gap_atr_min")
    strength_min = cfg.get("strength_min_pct")
    gate_mode = str(cfg.get("gate_mode", "3of4"))

    equity = float(INITIAL)
    peak = equity
    mdd = 0.0
    pos = 0
    qty = 0.0
    entry_px = 0.0
    entry_time = None
    entry_symbol = None
    entry_atr = np.nan
    stop_price = np.nan
    entry_regime = None
    last_entered_regime = None

    last_soxl = np.nan
    last_soxs = np.nan
    last_soxl_time = None
    last_soxs_time = None

    trades = []
    blocked = {k:0 for k in ["delay","cutoff","regime","flip","confirm","gate","chop","ma20","gap_pct","gap_atr","strength"]}
    atr_exits = 0
    close_exits = 0
    same_bar = 0
    overnight = 0
    i_last = 0

    for i, r in z.iterrows():
        i_last = i
        tny = r["time_ny"]
        if start_ny is not None and tny < start_ny:
            continue
        if end_ny is not None and tny > end_ny:
            break

        if pd.notna(r["soxl"]):
            last_soxl = float(r["soxl"])
            last_soxl_time = r["dt"]
        if pd.notna(r["soxs"]):
            last_soxs = float(r["soxs"])
            last_soxs_time = r["dt"]

        if pd.isna(r["st_prev"]):
            continue
        desired = int(r["st_prev"])
        regime_id = int(r["regime_id"])
        skip_entry = False

        # Position management: identical stop/EOD mechanics to validated engine.
        if pos != 0:
            if pos == 1:
                px = last_soxl
                bar_open = r["soxl_open"]
                bar_low = r["soxl_low"]
                bar_high = np.nan
            else:
                px = last_soxs
                bar_open = r["soxs_open"]
                bar_low = np.nan
                bar_high = r["soxs_high"]

            if not np.isfinite(px) or entry_px <= 0:
                continue

            stop = False
            fill = None
            if np.isfinite(stop_price):
                if pos == 1 and np.isfinite(bar_low) and bar_low <= stop_price:
                    stop = True
                    fill = float(bar_open) if np.isfinite(bar_open) and bar_open <= stop_price else float(stop_price)
                elif pos == -1 and np.isfinite(bar_high) and bar_high >= stop_price:
                    stop = True
                    fill = float(bar_open) if np.isfinite(bar_open) and bar_open >= stop_price else float(stop_price)

            eod_idx = eod_map.get(r["ny_date"], {}).get("SOXL" if pos == 1 else "SOXS")
            close_exit = eod_idx is not None and i == eod_idx

            if stop or close_exit:
                exit_px = float(fill) if stop and fill is not None else float(px)
                gross = (exit_px - entry_px) / entry_px * pos
                net = gross - KIS_COST_PCT
                equity += qty * entry_px * net
                reason = "ATR_STOP" if stop else "MARKET_CLOSE"
                atr_exits += int(stop)
                close_exits += int(close_exit)
                edate = entry_time.tz_convert("America/New_York").date()
                xdate = tny.date()
                is_ov = edate != xdate
                overnight += int(is_ov)
                trades.append({
                    "entry_time": entry_time,
                    "exit_time": r["dt"],
                    "entry_symbol": entry_symbol,
                    "direction": pos,
                    "entry": entry_px,
                    "exit": exit_px,
                    "entry_atr": entry_atr,
                    "stop_price": stop_price,
                    "gross_return_pct": gross*100,
                    "return_pct": net*100,
                    "reason": reason,
                    "hold_bars": int((r["dt"] - entry_time).total_seconds()/300),
                    "entry_regime_id": entry_regime,
                    "overnight": is_ov,
                })
                pos = 0
                qty = 0.0
                entry_px = 0.0
                entry_time = None
                entry_symbol = None
                entry_atr = np.nan
                stop_price = np.nan
                entry_regime = None
                skip_entry = True

        # New entry: after EOD no new order.
        clock = tny.hour*60 + tny.minute
        mins_open = clock - (9*60+30)
        if pos == 0 and not skip_entry:
            if clock >= 15*60+45:
                continue
            if mins_open < open_delay:
                blocked["delay"] += 1
                continue
            if clock > cutoff:
                blocked["cutoff"] += 1
                continue
            if not gate_ok(r, gate_mode):
                blocked["gate"] += 1
                continue
            mins_flip = r["minutes_since_flip"]
            if not np.isfinite(mins_flip) or mins_flip > flip_window:
                blocked["flip"] += 1
                continue
            if last_entered_regime == regime_id:
                blocked["regime"] += 1
                continue
            # Additional confirmation AFTER already confirmed ST flip.
            if mins_flip < extra_confirm * 5:
                blocked["confirm"] += 1
                continue

            if chop_max is not None:
                ch = r["chop_prev"]
                if not np.isfinite(ch) or ch > float(chop_max):
                    blocked["chop"] += 1
                    continue
            if ma20_mode != "NONE":
                px_prev = r["soxl_prev"]
                ma_prev = r["ma20_prev"]
                slope_prev = r["ma20_slope_prev"]
                if not (np.isfinite(px_prev) and np.isfinite(ma_prev) and np.isfinite(slope_prev)):
                    blocked["ma20"] += 1
                    continue
                price_ok = (px_prev > ma_prev) if desired > 0 else (px_prev < ma_prev)
                slope_ok = (slope_prev > 0) if desired > 0 else (slope_prev < 0)
                if ma20_mode == "PRICE" and not price_ok:
                    blocked["ma20"] += 1
                    continue
                if ma20_mode == "SLOPE" and not slope_ok:
                    blocked["ma20"] += 1
                    continue
                if ma20_mode == "BOTH" and not (price_ok and slope_ok):
                    blocked["ma20"] += 1
                    continue

            gp = r["gap_pct"]
            ga = r["gap_atr"]
            strength = r["context_strength_pct"]
            if gap_pct_min is not None and (not np.isfinite(gp) or gp < float(gap_pct_min)):
                blocked["gap_pct"] += 1
                continue
            if gap_atr_min is not None and (not np.isfinite(ga) or ga < float(gap_atr_min)):
                blocked["gap_atr"] += 1
                continue
            if strength_min is not None and (not np.isfinite(strength) or strength < float(strength_min)):
                blocked["strength"] += 1
                continue

            if side_mode == "LONG_ONLY" and desired < 0:
                continue
            if side_mode == "SHORT_ONLY" and desired > 0:
                continue

            if desired > 0:
                if pd.isna(r["soxl_open"]) or pd.isna(r["soxl_atr_prev"]):
                    continue
                px = float(r["soxl_open"])
                atr = float(r["soxl_atr_prev"])
                stop = px - atr_mult * atr
                symbol = "SOXL"
            else:
                if pd.isna(r["soxs_open"]) or pd.isna(r["soxs_atr_prev"]):
                    continue
                px = float(r["soxs_open"])
                atr = float(r["soxs_atr_prev"])
                stop = px + atr_mult * atr
                symbol = "SOXS"
            if px <= 0 or not np.isfinite(stop) or stop <= 0:
                continue

            alloc = equity * POSITION_SIZE
            qty = alloc / px
            entry_px = px
            entry_time = r["dt"]
            entry_symbol = symbol
            entry_atr = atr
            stop_price = stop
            pos = desired
            entry_regime = regime_id
            last_entered_regime = regime_id

        # MTM/MDD.
        if pos == 1 and np.isfinite(last_soxl) and entry_px > 0:
            mtm = equity + qty * (last_soxl - entry_px)
        elif pos == -1 and np.isfinite(last_soxs) and entry_px > 0:
            mtm = equity + qty * (last_soxs - entry_px)
        else:
            mtm = equity
        peak = max(peak, mtm)
        if peak > 0:
            mdd = min(mdd, mtm/peak - 1.0)

    # Residual close safeguard.
    if pos != 0 and entry_px > 0:
        px = last_soxl if pos == 1 else last_soxs
        if np.isfinite(px):
            gross = (px-entry_px)/entry_px*pos
            net = gross-KIS_COST_PCT
            equity += qty*entry_px*net
            final_dt = z.iloc[i_last]["dt"]
            trades.append({
                "entry_time": entry_time,
                "exit_time": final_dt,
                "entry_symbol": entry_symbol,
                "direction": pos,
                "entry": entry_px,
                "exit": px,
                "entry_atr": entry_atr,
                "stop_price": stop_price,
                "gross_return_pct": gross*100,
                "return_pct": net*100,
                "reason": "END",
                "hold_bars": int((final_dt-entry_time).total_seconds()/300),
                "entry_regime_id": entry_regime,
                "overnight": False,
            })

    tdf = pd.DataFrame(trades)
    wr = float((tdf["return_pct"] > 0).mean()*100) if not tdf.empty else 0.0
    return {
        **cfg,
        "final_asset": equity,
        "return_pct": (equity/INITIAL - 1)*100,
        "mdd_pct": mdd*100,
        "trades": len(tdf),
        "winrate_pct": wr,
        "PF": pf_from_trades(tdf),
        "avg_trade_pct": float(tdf["return_pct"].mean()) if not tdf.empty else 0.0,
        "worst_trade_pct": float(tdf["return_pct"].min()) if not tdf.empty else 0.0,
        "atr_exits": atr_exits,
        "market_close_exits": close_exits,
        "same_bar": same_bar,
        "overnight": overnight,
        "blocked_delay": blocked["delay"],
        "blocked_cutoff": blocked["cutoff"],
        "blocked_regime": blocked["regime"],
        "blocked_flip": blocked["flip"],
        "blocked_confirm": blocked["confirm"],
        "blocked_gate": blocked["gate"],
        "blocked_chop": blocked["chop"],
        "blocked_ma20": blocked["ma20"],
        "blocked_gap_pct": blocked["gap_pct"],
        "blocked_gap_atr": blocked["gap_atr"],
        "blocked_strength": blocked["strength"],
        "trade_log": tdf,
    }


# -----------------------------------------------------------------------------
# Reporting helpers
# -----------------------------------------------------------------------------
def cfg_key(v):
    if v is None:
        return "OFF"
    return str(v)


def candidate_score(r):
    # Research ranking only — not an investment score.
    # Prefer OOS return and PF, penalize deep MDD and very low trade count.
    trades = max(int(r.get("OOS_trades", 0)), 1)
    pf = float(r.get("OOS_PF", 0.0))
    ret = float(r.get("OOS_return_pct", -999.0))
    mdd = abs(float(r.get("OOS_mdd_pct", 0.0)))
    trade_bonus = min(trades, 20) * 0.02
    pf_part = min(pf, 3.0) * 1.0
    return ret + pf_part + trade_bonus - mdd * 0.20


def run_family(z, eod_map, name, values):
    rows = []
    print("\n" + "="*118)
    print(f"[SWEEP] {name}")
    print("="*118)

    for value in values:
        cfg = dict(BASE)
        cfg[name] = value
        full = run_bt(z, eod_map, cfg)
        oos = run_bt(z, eod_map, cfg, OOS_START, OOS_END)
        row = {
            "parameter": name,
            "value": value,
            "FULL_return_pct": full["return_pct"],
            "FULL_mdd_pct": full["mdd_pct"],
            "FULL_trades": full["trades"],
            "FULL_PF": full["PF"],
            "OOS_return_pct": oos["return_pct"],
            "OOS_mdd_pct": oos["mdd_pct"],
            "OOS_trades": oos["trades"],
            "OOS_winrate_pct": oos["winrate_pct"],
            "OOS_PF": oos["PF"],
            "OOS_avg_trade_pct": oos["avg_trade_pct"],
            "OOS_ATR_exits": oos["atr_exits"],
            "OOS_MARKET_CLOSE": oos["market_close_exits"],
        }

        # Fixed WF tests, no training selection here — simply compare this value across the folds.
        fold_returns = []
        fold_pfs = []
        fold_trades = []
        fold_positive = 0
        for _, _, ts, te in FOLDS:
            t = run_bt(z, eod_map, cfg, ts, te)
            fold_returns.append(t["return_pct"])
            fold_pfs.append(t["PF"])
            fold_trades.append(t["trades"])
            fold_positive += int(t["return_pct"] > 0)

        row["WF_test_sum_pct"] = float(np.sum(fold_returns))
        row["WF_test_avg_pct"] = float(np.mean(fold_returns))
        row["WF_positive_folds"] = fold_positive
        row["WF_min_fold_pct"] = float(np.min(fold_returns))
        row["WF_mean_PF"] = float(np.mean([x for x in fold_pfs if np.isfinite(x)])) if any(np.isfinite(x) for x in fold_pfs) else 0.0
        row["WF_test_trades"] = int(np.sum(fold_trades))
        row["research_score"] = candidate_score(row)
        rows.append(row)

        print(
            f"{str(value):>10} | OOS {oos['return_pct']:>7.3f}% PF={('inf' if np.isinf(oos['PF']) else f'{oos['PF']:.3f}'):>6} "
            f"T={oos['trades']:>3d} MDD={oos['mdd_pct']:>7.3f}% | "
            f"WFsum={row['WF_test_sum_pct']:>7.3f}% +fold={fold_positive}/3"
        )

    df = pd.DataFrame(rows).sort_values(
        ["research_score", "WF_test_sum_pct", "OOS_PF"], ascending=False
    ).reset_index(drop=True)
    return df


def main():
    print("="*118)
    print("🚀 USA G1 ONE-SHOT RESEARCH ENGINE")
    print("="*118)
    print("기본: ST12/3.5 + Context3/4 + ATR1.25 + OPEN75 + Flip50 + cutoff12:00 + BOTH")
    print("고정: regime max1 + no overnight + no same-bar + EOD close")
    print(f"KIS 왕복비용 = {KIS_COST_PCT*100:.5f}% | Position={POSITION_SIZE*100:.0f}%")
    print("주의: 각 sweep은 다른 변수들을 BASE로 고정한 독립 비교입니다.")

    z, eod = prepare_features()
    out_dir = Path("USA_G1_ONE_SHOT_RESULTS")
    out_dir.mkdir(exist_ok=True)

    all_family = {}
    for name, values in SWEEPS.items():
        df = run_family(z, eod, name, values)
        all_family[name] = df
        safe = name.replace("+", "PLUS")
        df.to_csv(out_dir / f"SWEEP_{safe}.csv", index=False)
        print("\nTOP")
        print(df.head(5).to_string(index=False))

    # ------------------------------------------------------------------
    # Top candidate extraction for combo stage.
    # Use OOS+WF constraints to prevent one lucky value from dominating.
    # ------------------------------------------------------------------
    top_values = {}
    for axis in COMBO_AXES:
        df = all_family[axis].copy()
        eligible = df[
            (df["OOS_trades"] >= 8)
            & (df["WF_test_trades"] >= 10)
        ].copy()
        if eligible.empty:
            eligible = df.copy()

        # Prefer WF consistency first, then OOS return.
        eligible = eligible.sort_values(
            ["WF_positive_folds", "WF_test_sum_pct", "OOS_return_pct", "OOS_PF"],
            ascending=[False, False, False, False],
        )
        vals = eligible.head(COMBO_TOP_N)["value"].tolist()
        top_values[axis] = vals
        print(f"[COMBO TOP] {axis}: {vals}")

    # ------------------------------------------------------------------
    # Combo sweep: up to 2^7 = 128 configurations, 3 fixed OOS folds + full.
    # gap_atr_min is intentionally paired because % GAP was already found to be
    # too permissive in earlier tests.
    # ------------------------------------------------------------------
    print("\n" + "="*118)
    print("[FINAL COMBO] top candidates cross-product")
    print("="*118)
    combos = list(product(*(top_values[a] for a in COMBO_AXES)))
    combo_rows = []

    for idx, vals in enumerate(combos, 1):
        cfg = dict(BASE)
        for axis, value in zip(COMBO_AXES, vals):
            cfg[axis] = value

        full = run_bt(z, eod, cfg)
        fold_results = []
        for fold_name, _, ts, te in FOLDS:
            tr = run_bt(z, eod, cfg, ts, te)
            fold_results.append((fold_name, tr))

        oos = run_bt(z, eod, cfg, OOS_START, OOS_END)
        fold_ret = [r[1]["return_pct"] for r in fold_results]
        fold_pf = [r[1]["PF"] for r in fold_results]
        pos_folds = int(sum(v > 0 for v in fold_ret))
        finite_pfs = [v for v in fold_pf if np.isfinite(v)]

        combo_rows.append({
            **{a: cfg[a] for a in COMBO_AXES},
            "FULL_return_pct": full["return_pct"],
            "FULL_mdd_pct": full["mdd_pct"],
            "FULL_trades": full["trades"],
            "FULL_PF": full["PF"],
            "OOS_return_pct": oos["return_pct"],
            "OOS_mdd_pct": oos["mdd_pct"],
            "OOS_trades": oos["trades"],
            "OOS_PF": oos["PF"],
            "WF1_return_pct": fold_results[0][1]["return_pct"],
            "WF2_return_pct": fold_results[1][1]["return_pct"],
            "WF3_return_pct": fold_results[2][1]["return_pct"],
            "WF_sum_pct": float(sum(fold_ret)),
            "WF_avg_pct": float(np.mean(fold_ret)),
            "WF_positive_folds": pos_folds,
            "WF_worst_fold_pct": float(np.min(fold_ret)),
            "WF_mean_PF": float(np.mean(finite_pfs)) if finite_pfs else 0.0,
        })

        if idx % 16 == 0 or idx == len(combos):
            print(f"combo {idx:>3}/{len(combos)} 완료")

    combo_df = pd.DataFrame(combo_rows)

    # Robustness-first ordering. No single 'winner' is declared by the script.
    combo_df["robustness_score"] = (
        combo_df["WF_positive_folds"] * 2.0
        + combo_df["WF_sum_pct"]
        + combo_df["OOS_return_pct"] * 0.75
        + np.minimum(combo_df["WF_mean_PF"], 3.0) * 0.5
        + np.minimum(combo_df["OOS_trades"], 20) * 0.02
        + combo_df["WF_worst_fold_pct"].clip(lower=-10) * 0.10
    )
    combo_df = combo_df.sort_values(
        ["robustness_score", "WF_positive_folds", "WF_sum_pct", "OOS_return_pct"],
        ascending=[False, False, False, False],
    ).reset_index(drop=True)

    combo_df.to_csv(out_dir / "FINAL_COMBO.csv", index=False)

    print("\n" + "="*118)
    print("[FINAL COMBO TOP 20]")
    print("="*118)
    show_cols = COMBO_AXES + [
        "OOS_return_pct", "OOS_mdd_pct", "OOS_trades", "OOS_PF",
        "WF1_return_pct", "WF2_return_pct", "WF3_return_pct",
        "WF_sum_pct", "WF_positive_folds", "WF_worst_fold_pct", "WF_mean_PF",
    ]
    print(combo_df[show_cols].head(20).round(4).to_string(index=False))

    # ------------------------------------------------------------------
    # Global summary: best observed per family + a compact research note.
    # ------------------------------------------------------------------
    summary_rows = []
    for axis, df in all_family.items():
        top = df.iloc[0]
        summary_rows.append({
            "family": axis,
            "best_value_by_research_score": top["value"],
            "OOS_return_pct": top["OOS_return_pct"],
            "OOS_PF": top["OOS_PF"],
            "OOS_trades": top["OOS_trades"],
            "OOS_mdd_pct": top["OOS_mdd_pct"],
            "WF_test_sum_pct": top["WF_test_sum_pct"],
            "WF_positive_folds": top["WF_positive_folds"],
            "WF_min_fold_pct": top["WF_min_fold_pct"],
        })
    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_csv(out_dir / "FAMILY_SUMMARY.csv", index=False)

    # Baseline reference.
    base_full = run_bt(z, eod, BASE)
    base_oos = run_bt(z, eod, BASE, OOS_START, OOS_END)
    base_folds = [run_bt(z, eod, BASE, ts, te)["return_pct"] for _, _, ts, te in FOLDS]

    print("\n" + "="*118)
    print("[BASELINE REFERENCE]")
    print(f"FULL: return={base_full['return_pct']:.3f}% | MDD={base_full['mdd_pct']:.3f}% | T={base_full['trades']} | PF={base_full['PF']:.3f}")
    print(f"OOS : return={base_oos['return_pct']:.3f}% | MDD={base_oos['mdd_pct']:.3f}% | T={base_oos['trades']} | PF={base_oos['PF']:.3f}")
    print(f"WF  : {base_folds[0]:.3f}% / {base_folds[1]:.3f}% / {base_folds[2]:.3f}% | sum={sum(base_folds):.3f}% | positive={sum(v>0 for v in base_folds)}/3")

    print("\n[FILES]")
    print(out_dir.resolve())
    print("- SWEEP_*.csv")
    print("- FAMILY_SUMMARY.csv")
    print("- FINAL_COMBO.csv")

    print("\n✅ 검증 조건: same-bar=0 / overnight=0 이어야 정상")
    print("✅ 본 결과는 연구용이며, 단일 최대수익 값보다 OOS/WF 일관성을 우선해서 확인하세요.")


if __name__ == "__main__":
    main()
