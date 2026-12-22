"""SOXL pivot breakout strategy on completed 3-minute candles."""
from __future__ import annotations

from math import isfinite

VERSION = "12.22.03"
STRATEGY_ID = "PIVOT_BREAKOUT_V1"
TIMEFRAME_SECONDS = 180
PIVOT_LEFT = 2
PIVOT_RIGHT = 2
PIVOT_MIN_REVERSAL_PCT = 0.005
BULLISH_BREAKOUT_PCT = 0.004
BEARISH_DRAWDOWN_PCT = 0.007
BULLISH_LL_REBOUND_PCT = 0.007


def _num(row, key):
    try:
        value = float(row.get(key))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None
    return value if isfinite(value) else None


def _aggregate_completed_3m(bars_1m, now_ts):
    buckets = {}
    for row in bars_1m if isinstance(bars_1m, list) else []:
        if not isinstance(row, dict):
            continue
        stamp = _num(row, "timestamp")
        o, h, low, close = (_num(row, key) for key in ("open", "high", "low", "close"))
        if stamp is None or min(stamp, o or 0, h or 0, low or 0, close or 0) <= 0:
            continue
        bucket = int(stamp // TIMEFRAME_SECONDS) * TIMEFRAME_SECONDS
        if bucket + TIMEFRAME_SECONDS > now_ts:
            continue
        minute = int(stamp // 60) * 60
        buckets.setdefault(bucket, {})[minute] = row

    result = []
    for bucket in sorted(buckets):
        rows = buckets[bucket]
        expected = (bucket, bucket + 60, bucket + 120)
        if any(ts not in rows for ts in expected):
            continue
        first, middle, last = (rows[ts] for ts in expected)
        highs = [_num(item, "high") for item in (first, middle, last)]
        lows = [_num(item, "low") for item in (first, middle, last)]
        opens = _num(first, "open")
        closes = _num(last, "close")
        if any(value is None for value in highs + lows) or opens is None or closes is None:
            continue
        result.append({
            "timestamp": float(bucket),
            "open": opens,
            "high": max(highs),
            "low": min(lows),
            "close": closes,
            "volume": sum(_num(item, "volume") or 0.0 for item in (first, middle, last)),
        })
    return result


def _latest_confirmed_pivot_high(bars):
    # A five-candle window: two candles on the left and two on the right.
    # The pivot is usable only after both right-hand candles have completed.
    for index in range(len(bars) - PIVOT_RIGHT - 1, PIVOT_LEFT - 1, -1):
        center = bars[index]
        high = center["high"]
        left = bars[index - PIVOT_LEFT:index]
        right = bars[index + 1:index + PIVOT_RIGHT + 1]
        if not all(high >= item["high"] for item in left):
            continue
        if not all(high > item["high"] for item in right):
            continue
        preceding_low = min(item["low"] for item in left)
        if preceding_low <= 0 or (high / preceding_low - 1.0) < PIVOT_MIN_REVERSAL_PCT:
            continue
        return center
    return None


def _confirmed_pivot_lows(bars):
    # Five-candle pivot low, confirmed only after two right-hand candles close.
    pivots = []
    for index in range(PIVOT_LEFT, len(bars) - PIVOT_RIGHT):
        center = bars[index]
        low = center["low"]
        left = bars[index - PIVOT_LEFT:index]
        right = bars[index + 1:index + PIVOT_RIGHT + 1]
        if not all(low <= item["low"] for item in left):
            continue
        if not all(low < item["low"] for item in right):
            continue
        rebound_high = max(item["high"] for item in right)
        if low <= 0 or (rebound_high / low - 1.0) < PIVOT_MIN_REVERSAL_PCT:
            continue
        pivots.append(center)
    return pivots


def evaluate_strategy(market, bars_1m, bars_5m, context):
    market = str(market or "").upper().strip()
    if market != "USA":
        return {
            "status": "WAIT",
            "direction": "WAIT",
            "candidate_direction": "WAIT",
            "reason": "PIVOT_BREAKOUT_V1은 현재 USA/SOXL 전용",
            "selected_pattern": STRATEGY_ID,
            "entry_allowed": False,
            "signal_event": False,
            "state": context.get("state", {}) if isinstance(context, dict) else {},
        }

    context = context if isinstance(context, dict) else {}
    state = dict(context.get("state") or {})
    try:
        now_ts = float(context.get("now_ts") or 0.0)
    except (TypeError, ValueError, OverflowError):
        now_ts = 0.0
    bars = _aggregate_completed_3m(bars_1m, now_ts)
    if len(bars) < 5:
        return {
            "status": "DATA_WAIT",
            "direction": "WAIT",
            "candidate_direction": "WAIT",
            "reason": f"완료 3분봉 부족({len(bars)}/5)",
            "selected_pattern": STRATEGY_ID,
            "entry_allowed": False,
            "signal_event": False,
            "state": state,
            "diagnostics": {"completed_3m_bars": len(bars)},
        }

    pivot = _latest_confirmed_pivot_high(bars)
    confirmed_lows = _confirmed_pivot_lows(bars)
    latest_ll = None
    if len(confirmed_lows) >= 2:
        prior_low, candidate_low = confirmed_lows[-2], confirmed_lows[-1]
        if float(candidate_low["low"]) < float(prior_low["low"]):
            latest_ll = candidate_low

    if pivot is None and latest_ll is None:
        return {
            "status": "WAIT",
            "direction": str(state.get("last_accepted_direction") or "WAIT"),
            "candidate_direction": "WAIT",
            "reason": "확정 피봇 고점 또는 LL 구조 대기",
            "selected_pattern": STRATEGY_ID,
            "entry_allowed": False,
            "signal_event": False,
            "state": state,
            "diagnostics": {"completed_3m_bars": len(bars), "confirmed_pivot_lows": len(confirmed_lows)},
        }

    pivot_high = float(pivot["high"]) if pivot is not None else None
    pivot_ts = float(pivot["timestamp"]) if pivot is not None else 0.0
    latest = bars[-1]
    close = float(latest["close"])
    previous_direction = str(state.get("last_accepted_direction") or "WAIT").upper()
    if previous_direction not in {"BULLISH", "BEARISH"}:
        previous_direction = "WAIT"

    # A new confirmed structural high becomes the reference. No new pivot is
    # required to trigger either side: the latest completed 3m close is compared
    # directly with this left-side pivot high.
    previous_pivot_ts = float(state.get("reference_pivot_timestamp") or 0.0)
    if pivot is not None:
        if pivot_ts >= previous_pivot_ts:
            state["reference_pivot_high"] = pivot_high
            state["reference_pivot_timestamp"] = pivot_ts
        else:
            pivot_high = float(state.get("reference_pivot_high") or pivot_high)
            pivot_ts = previous_pivot_ts or pivot_ts

    reference_high = pivot_high
    bullish_level = reference_high * (1.0 + BULLISH_BREAKOUT_PCT) if reference_high else None
    bearish_level = reference_high * (1.0 - BEARISH_DRAWDOWN_PCT) if reference_high else None
    ll_rebound_level = float(latest_ll["low"]) * (1.0 + BULLISH_LL_REBOUND_PCT) if latest_ll else None
    last_ll_signal_ts = float(state.get("last_ll_rebound_signal_pivot_timestamp") or 0.0)
    ll_rebound_ready = bool(
        latest_ll is not None
        and float(latest_ll["timestamp"]) > last_ll_signal_ts
        and close >= ll_rebound_level
    )
    candidate = "WAIT"
    reason = "기준 피봇 주변 — 방향 확인 대기"
    if ll_rebound_ready:
        candidate = "BULLISH"
        reason = f"확정 LL 저점 대비 +0.7% 반등 확인 ({close:.4f} >= {ll_rebound_level:.4f}; LL={float(latest_ll['low']):.4f})"
    elif bullish_level is not None and close >= bullish_level:
        candidate = "BULLISH"
        reason = f"3분봉 종가가 기준 피봇 고점 +0.4% 돌파 ({close:.4f} >= {bullish_level:.4f})"
    elif bearish_level is not None and close <= bearish_level:
        candidate = "BEARISH"
        reason = f"3분봉 종가가 기준 피봇 고점 -0.7% 하락 ({close:.4f} <= {bearish_level:.4f})"

    event = bool(candidate in {"BULLISH", "BEARISH"} and candidate != previous_direction)
    if event:
        state["last_accepted_direction"] = candidate
        state["last_signal_timestamp"] = float(latest["timestamp"])
        state["last_signal_pattern"] = STRATEGY_ID
        if ll_rebound_ready:
            state["last_ll_rebound_signal_pivot_timestamp"] = float(latest_ll["timestamp"])
    direction = candidate if candidate in {"BULLISH", "BEARISH"} else previous_direction
    state["last_processed_3m_timestamp"] = float(latest["timestamp"])

    return {
        "status": "READY",
        "direction": direction,
        "candidate_direction": candidate,
        "previous_direction": previous_direction,
        "signal_event": event,
        "entry_allowed": event,
        "trade_cycle_event": False,
        "selected_pattern": STRATEGY_ID,
        "reason": reason,
        "source_key": f"USA:{STRATEGY_ID}:3m:{int(latest['timestamp'])}:{direction}",
        "state": state,
        "confidence": 100.0 if candidate != "WAIT" else 0.0,
        "diagnostics": {
            "timeframe": "3m",
            "pivot_window": 5,
            "pivot_left": PIVOT_LEFT,
            "pivot_right": PIVOT_RIGHT,
            "pivot_high": reference_high,
            "pivot_timestamp": pivot_ts,
            "bullish_level": bullish_level,
            "bearish_level": bearish_level,
            "latest_confirmed_ll": float(latest_ll["low"]) if latest_ll else None,
            "ll_timestamp": float(latest_ll["timestamp"]) if latest_ll else None,
            "ll_rebound_level": ll_rebound_level,
            "ll_rebound_pct": BULLISH_LL_REBOUND_PCT * 100,
            "confirmed_pivot_lows": len(confirmed_lows),
            "latest_close": close,
            "completed_3m_bars": len(bars),
            "bullish_breakout_pct": BULLISH_BREAKOUT_PCT * 100,
            "bearish_drawdown_pct": BEARISH_DRAWDOWN_PCT * 100,
        },
    }
