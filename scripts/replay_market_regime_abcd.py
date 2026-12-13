#!/usr/bin/env python3
"""Walk-forward replay of Market Regime Detector V1 on KRX KODEX 200 CSVs.

This is a detector/strategy-classification replay, not an order-level backtest.
It reports no PnL, win rate, fees, slippage, or drawdown.
"""
from __future__ import annotations

import argparse
import csv
import glob
import os
import sys
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import market_regime_abcd as detector
from market_regime_abcd import (
    SIDEWAYS_ADX_MAX,
    SIDEWAYS_GAP_PERCENTILE,
    RAPID_RETURN_PERCENTILE,
    STRATEGY_A_ID,
    STRATEGY_B_ID,
    STRATEGY_C_ID,
    STRATEGY_D_ID,
    _aggregate_completed_5m,
    _atr_adx,
    _ema,
    _normalize_bars,
    _percentile,
    _returns,
    _apply_strategy_hysteresis,
    evaluate_strategy_a_trend_following,
    evaluate_strategy_b_volatility_expansion,
    evaluate_strategy_c_volume_breakout,
)


KST = ZoneInfo("Asia/Seoul")
EXPECTED_MINUTES = 380  # 09:00–15:19; isolated 15:30 print is excluded.


def load_full_sessions(csv_dir, symbol):
    by_date = {}
    pattern = os.path.join(csv_dir, f"KOR_{symbol}_*.csv")
    for path in sorted(glob.glob(pattern)):
        with open(path, "r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                try:
                    local = datetime.strptime(row["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)
                    clock = local.hour * 60 + local.minute
                    if not (9 * 60 <= clock < 15 * 60 + 20):
                        continue
                    item = {
                        "timestamp": local.timestamp(),
                        "open": float(row["open"]),
                        "high": float(row["high"]),
                        "low": float(row["low"]),
                        "close": float(row["close"]),
                        "volume": float(row.get("volume") or 0.0),
                    }
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue
                by_date.setdefault(local.date().isoformat(), {})[item["timestamp"]] = item
    full = []
    for day, rows in sorted(by_date.items()):
        ordered = [rows[key] for key in sorted(rows)]
        if len(ordered) != EXPECTED_MINUTES:
            continue
        contiguous = all(
            abs(ordered[i]["timestamp"] - ordered[i - 1]["timestamp"] - 60.0) <= 0.5
            for i in range(1, len(ordered))
        )
        if contiguous:
            full.append((day, ordered))
    return full


def run_replay(csv_dir, symbol="069500", train_days=60, sample_step=1):
    sessions = load_full_sessions(csv_dir, symbol)
    paired_symbol = "114800" if str(symbol) == "069500" else "069500"
    paired_dates = {day for day, _rows in load_full_sessions(csv_dir, paired_symbol)}
    sessions = [(day, rows) for day, rows in sessions if day in paired_dates]
    if len(sessions) <= train_days:
        raise RuntimeError(f"not enough full sessions: {len(sessions)} (train={train_days})")
    train_sessions = sessions[:train_days]
    holdout_sessions = sessions[train_days:]
    train_bars = [bar for _, rows in train_sessions for bar in rows]
    holdout_bars = [bar for _, rows in holdout_sessions for bar in rows]
    by_timestamp = {
        int(row["timestamp"]): row
        for row in train_bars + holdout_bars
    }
    all_bars = [by_timestamp[key] for key in sorted(by_timestamp)]
    train_end_ts = train_bars[-1]["timestamp"]
    train_count = sum(1 for bar in all_bars if bar["timestamp"] <= train_end_ts)
    if train_count != len(train_bars):
        raise RuntimeError(f"training rows mismatch: {train_count} != {len(train_bars)}")

    # Training-only 1m/3m rapid thresholds (strictly no holdout leakage).
    train_only = all_bars[:train_count]
    one_returns = _returns(train_only, 1)
    three_returns = _returns(train_only, 3)
    rapid_1m = _percentile([abs(value) for _, value in one_returns], RAPID_RETURN_PERCENTILE)
    rapid_3m = _percentile([abs(value) for _, value in three_returns], RAPID_RETURN_PERCENTILE)
    if rapid_1m is None or rapid_3m is None:
        raise RuntimeError("rapid calibration unavailable")

    all_5m = _aggregate_completed_5m(all_bars)
    train_5m_count = sum(1 for bar in all_5m if bar["timestamp"] + 300.0 <= train_end_ts + 60.0)
    train_5m = all_5m[:train_5m_count]
    closes = [float(row["close"]) for row in train_5m]
    train_ema12 = _ema(closes, 12)
    train_ema26 = _ema(closes, 26)
    train_gaps = [
        abs(float(train_ema12[i]) - float(train_ema26[i])) / closes[i] * 100.0
        for i in range(len(closes))
        if train_ema12[i] is not None and train_ema26[i] is not None and closes[i] > 0
    ]
    gap_p10 = _percentile(train_gaps, SIDEWAYS_GAP_PERCENTILE)
    if gap_p10 is None:
        raise RuntimeError("sideways calibration unavailable")

    # Calculate chronological EMA/ADX values once. Each value at index i only
    # depends on bars <= i, so the full-array pass does not introduce lookahead.
    all_closes = [float(row["close"]) for row in all_5m]
    ema12 = _ema(all_closes, 12)
    ema26 = _ema(all_closes, 26)
    atr14, adx14 = _atr_adx(all_5m, 14)
    gap_series = [
        (abs(float(ema12[i]) - float(ema26[i])) / all_closes[i] * 100.0)
        if ema12[i] is not None and ema26[i] is not None and all_closes[i] > 0
        else None
        for i in range(len(all_5m))
    ]

    # Per-minute rapid trigger + 2 following minute hold. Missing-minute
    # returns are excluded by _returns' exact timestamp-contiguity condition.
    one_by_idx = dict(_returns(all_bars, 1))
    three_by_idx = dict(_returns(all_bars, 3))
    rapid_trigger = [False] * len(all_bars)
    hold_until = -1
    rapid_active = [False] * len(all_bars)
    for i in range(train_count, len(all_bars)):
        one = one_by_idx.get(i)
        three = three_by_idx.get(i)
        triggered = (
            (one is not None and abs(one) >= rapid_1m)
            or (three is not None and abs(three) >= rapid_3m)
        )
        if triggered:
            rapid_trigger[i] = True
            hold_until = max(hold_until, i + 2)
        rapid_active[i] = i <= hold_until

    # For each holdout minute, use the latest fully completed 5m bar.
    side_active = [False] * len(all_bars)
    five_idx = 0
    for i in range(train_count, len(all_bars)):
        sample_close_ts = float(all_bars[i]["timestamp"]) + 60.0
        while five_idx + 1 < len(all_5m) and float(all_5m[five_idx + 1]["timestamp"]) + 300.0 <= sample_close_ts:
            five_idx += 1
        if five_idx < len(all_5m):
            adx = adx14[five_idx]
            gap = gap_series[five_idx]
            side_active[i] = (
                adx is not None and gap is not None
                and float(adx) < SIDEWAYS_ADX_MAX
                and float(gap) < float(gap_p10)
            )

    holdout_minute_count = len(all_bars) - train_count
    rapid_count = sum(rapid_active[train_count:])
    sideways_count = sum(side_active[train_count:])
    overlap_count = sum(
        1 for i in range(train_count, len(all_bars))
        if rapid_active[i] and side_active[i]
    )
    union_count = sum(
        1 for i in range(train_count, len(all_bars))
        if rapid_active[i] or side_active[i]
    )

    # Evaluate A/B/C on completed 5m bars in holdout. Apply the same selection
    # priority and two-distinct-bar hysteresis as runtime; this is still a
    # classification replay, not an order-fill or PnL simulation.
    first_holdout_5m_index = next(
        (i for i, row in enumerate(all_5m) if row["timestamp"] > train_end_ts),
        len(all_5m),
    )
    strategy_counts = Counter()
    candidate_counts = Counter()
    regime_counts = Counter()
    entry_ready_counts = Counter()
    entry_confirmed_counts = Counter()
    previous_state = {}
    checked_strategy_samples = 0
    sample_stride = max(1, int(sample_step))
    # Build a timestamp->minute-index map for the five-minute closing sample.
    minute_index_by_ts = {int(row["timestamp"]): i for i, row in enumerate(all_bars)}
    for five_index in range(first_holdout_5m_index, len(all_5m), sample_stride):
        rows_5m = all_5m[max(0, five_index - 199):five_index + 1]
        latest5 = rows_5m[-1]
        closing_minute_idx = minute_index_by_ts.get(int(latest5["timestamp"] + 240.0))
        if closing_minute_idx is None:
            continue
        is_rapid = rapid_active[closing_minute_idx]
        is_side = side_active[closing_minute_idx]
        if is_rapid or is_side:
            candidate = {"strategy": "D", "direction": ""}
            regime = "RAPID_RISK" if is_rapid else "SIDEWAYS"
            selected = "D"
            _selected, _direction, _reason, previous_state = _apply_strategy_hysteresis(
                candidate, f"KOR:{int(latest5['timestamp'])}", previous_state, 2
            )
        else:
            a = evaluate_strategy_a_trend_following(rows_5m)
            b = evaluate_strategy_b_volatility_expansion(rows_5m)
            c = evaluate_strategy_c_volume_breakout(rows_5m)
            candidate_counts.update(
                key for key, item in (("A", a), ("B", b), ("C", c)) if item.get("ready")
            )
            if c.get("regime_active"):
                candidate = {"strategy": "C", "direction": c.get("direction") or ""}
                regime = "VOLUME_CONFIRMED_BREAKOUT"
            elif b.get("regime_active"):
                candidate = {"strategy": "B", "direction": b.get("direction") or ""}
                regime = "VOLATILITY_EXPANSION"
            elif a.get("regime_active"):
                candidate = {"strategy": "A", "direction": a.get("direction") or ""}
                regime = "TRENDING"
            else:
                candidate = {"strategy": "D", "direction": ""}
                regime = "NO_SETUP"
            selected = candidate["strategy"]
            if selected in {"A", "B", "C"} and (
                selected == "A" and a.get("ready")
                or selected == "B" and b.get("ready")
                or selected == "C" and c.get("ready")
            ):
                entry_ready_counts[selected] += 1
                confirmed_strategy, confirmed_direction, transition_reason, previous_state = _apply_strategy_hysteresis(
                    candidate, f"KOR:{int(latest5['timestamp'])}", previous_state, 2
                )
                if (
                    confirmed_strategy == selected
                    and confirmed_direction == candidate["direction"]
                    and not transition_reason
                ):
                    entry_confirmed_counts[selected] += 1
            else:
                # Keep the assigned regime, but reset a broken entry-signal streak.
                previous = dict(previous_state or {})
                confirmed_strategy = str(previous.get("confirmed_strategy") or "D")
                confirmed_direction = str(previous.get("confirmed_direction") or "")
                if confirmed_strategy not in {"A", "B", "C"}:
                    confirmed_strategy, confirmed_direction = "D", ""
                previous_state = {
                    "confirmed_strategy": confirmed_strategy,
                    "confirmed_direction": confirmed_direction,
                    "pending_signature": "", "pending_count": 0,
                    "last_source_key": f"KOR:{int(latest5['timestamp'])}",
                }
        strategy_counts[selected] += 1
        regime_counts[regime] += 1
        checked_strategy_samples += 1

    def pct(count, total):
        return 100.0 * count / total if total else 0.0

    return {
        "symbol": symbol,
        "full_sessions": len(sessions),
        "train_sessions": len(train_sessions),
        "holdout_sessions": len(holdout_sessions),
        "train_range": (train_sessions[0][0], train_sessions[-1][0]),
        "holdout_range": (holdout_sessions[0][0], holdout_sessions[-1][0]),
        "train_1m_bars": train_count,
        "holdout_1m_bars": holdout_minute_count,
        "rapid_1m_threshold_pct": rapid_1m,
        "rapid_3m_threshold_pct": rapid_3m,
        "sideways_ema_gap_p10_pct": gap_p10,
        "rapid_d_minutes": rapid_count,
        "sideways_d_minutes": sideways_count,
        "d_overlap_minutes": overlap_count,
        "d_union_minutes": union_count,
        "rapid_d_coverage_pct": pct(rapid_count, holdout_minute_count),
        "sideways_d_coverage_pct": pct(sideways_count, holdout_minute_count),
        "d_union_coverage_pct": pct(union_count, holdout_minute_count),
        "d_overlap_coverage_pct": pct(overlap_count, holdout_minute_count),
        "strategy_samples_5m": checked_strategy_samples,
        "strategy_counts": dict(strategy_counts),
        "strategy_pct": {key: pct(value, checked_strategy_samples) for key, value in strategy_counts.items()},
        "candidate_signal_counts": dict(candidate_counts),
        "entry_ready_counts": dict(entry_ready_counts),
        "entry_confirmed_counts": dict(entry_confirmed_counts),
        "regime_counts": dict(regime_counts),
        "regime_pct": {key: pct(value, checked_strategy_samples) for key, value in regime_counts.items()},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv-dir", required=True)
    parser.add_argument("--symbol", default="069500")
    parser.add_argument("--train-days", type=int, default=60)
    parser.add_argument("--sample-step", type=int, default=1, help="sample every N completed 5m bars for A/B/C")
    parser.add_argument("--adx-min", type=float, default=detector.TREND_ADX_MIN)
    parser.add_argument("--trend-confirm-bars", type=int, default=detector.TREND_PRICE_CONFIRM_BARS)
    parser.add_argument("--atr-expansion", type=float, default=detector.VOLATILITY_ATR_EXPANSION)
    parser.add_argument("--b-range-bars", type=int, default=detector.VOLATILITY_RANGE_LOOKBACK)
    parser.add_argument("--c-range-bars", type=int, default=detector.BREAKOUT_RANGE_LOOKBACK)
    parser.add_argument("--volume-multiple", type=float, default=detector.BREAKOUT_VOLUME_MULTIPLE)
    args = parser.parse_args()
    detector.TREND_ADX_MIN = args.adx_min
    detector.TREND_PRICE_CONFIRM_BARS = args.trend_confirm_bars
    detector.VOLATILITY_ATR_EXPANSION = args.atr_expansion
    detector.VOLATILITY_RANGE_LOOKBACK = args.b_range_bars
    detector.BREAKOUT_RANGE_LOOKBACK = args.c_range_bars
    detector.BREAKOUT_VOLUME_MULTIPLE = args.volume_multiple
    result = run_replay(args.csv_dir, args.symbol, args.train_days, args.sample_step)
    print("MARKET REGIME ABCD WALK-FORWARD REPLAY (classification only; paired full sessions)")
    for key in (
        "symbol", "full_sessions", "train_sessions", "holdout_sessions",
        "train_range", "holdout_range", "train_1m_bars", "holdout_1m_bars",
        "rapid_1m_threshold_pct", "rapid_3m_threshold_pct", "sideways_ema_gap_p10_pct",
        "rapid_d_coverage_pct", "sideways_d_coverage_pct", "d_overlap_coverage_pct",
        "d_union_coverage_pct", "strategy_samples_5m", "strategy_pct",
        "candidate_signal_counts", "entry_ready_counts",
        "entry_confirmed_counts", "regime_pct",
    ):
        print(f"{key}: {result[key]}")
    print("NOTE: no entries, exits, fills, costs, PnL, win rate, or drawdown were simulated.")


if __name__ == "__main__":
    main()
