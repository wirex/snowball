"""Shared SOXL Vertex Detection V3 pivot primitives.

The live USA direction path uses the independent BULLISH and BEARISH engines
with a coordinator. These functions provide completed-bar pivot detection
shared by those V3 components.
"""
from __future__ import annotations

import math

from trade_signal_contract import make_strategy_signal


LEFT_BARS = 2
RIGHT_BARS = 1
MIN_REVERSAL_PCT = 0.3
MIN_VERTEX_INTERVAL_SEC = 3 * 60


def _finite(value, default=None):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number):
        return default
    return number


def _clean_bars(bars):
    selected = {}
    for item in list(bars or []):
        if not isinstance(item, dict):
            continue
        stamp = _finite(item.get("timestamp"))
        close = _finite(item.get("close"))
        high = _finite(item.get("high"), close)
        if stamp is None or close is None or close <= 0:
            continue
        if high is None or high <= 0:
            continue
        low = _finite(item.get("low"), close)
        if low is None or low <= 0:
            low = close
        selected[stamp] = {
            "timestamp": stamp,
            "high": max(high, close),
            "low": min(low, close),
            "close": close,
        }
    return [selected[key] for key in sorted(selected)]


def confirmed_inverse_pivot_highs(
    candles, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS,
    min_reversal_pct=MIN_REVERSAL_PCT,
):
    """Find alternating swing highs confirmed by a close-based reversal.

    A candidate high is not a pivot merely because one candle has a locally
    higher wick. It becomes a confirmed vertex only after a completed close
    retraces at least min_reversal_pct from that high. After confirmation,
    another high cannot be considered until price first rebounds the same
    percentage from the intervening trough. This percentage ZigZag filter
    suppresses clusters of minor highs during a steady decline.
    """
    rows = _clean_bars(candles)
    left = max(1, int(_finite(left_bars, LEFT_BARS)))
    right = max(1, int(_finite(right_bars, RIGHT_BARS)))
    reversal_pct = max(0.0, _finite(min_reversal_pct, MIN_REVERSAL_PCT))
    reversal = reversal_pct / 100.0
    pivots = []
    candidate_high = None
    trough_close = None
    trough_index = None
    rebound_high = None
    seeking_high = True

    for index, row in enumerate(rows):
        close = row["close"]
        if seeking_high:
            left_window = rows[index - left:index + 1] if index >= left else []
            left_high_confirmed = bool(
                left_window
                and row["high"] >= max(item["high"] for item in left_window)
            )
            if left_high_confirmed and (
                candidate_high is None or row["high"] >= candidate_high["price"]
            ):
                candidate_high = {
                    "index": index,
                    "timestamp": row["timestamp"],
                    "price": row["high"],
                }
            if (
                candidate_high is not None
                and index - candidate_high["index"] >= right
                and close <= candidate_high["price"] * (1.0 - reversal)
            ):
                pivots.append(dict(candidate_high))
                seeking_high = False
                trough_close = close
                trough_index = index
                rebound_high = None
                candidate_high = None
        else:
            if close < trough_close:
                trough_close = close
                trough_index = index
                rebound_high = None
            elif index > trough_index:
                if rebound_high is None or row["high"] > rebound_high["price"]:
                    rebound_high = {
                        "index": index,
                        "timestamp": row["timestamp"],
                        "price": row["high"],
                    }
            if close >= trough_close * (1.0 + reversal):
                seeking_high = True
                candidate_high = dict(rebound_high) if rebound_high else {
                    "index": index,
                    "timestamp": row["timestamp"],
                    "price": row["high"],
                }
                trough_close = None
                trough_index = None
                rebound_high = None

    return pivots








def confirmed_inverse_pivot_lows(
    candles, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS
):
    """Find completed-bar standard pivot lows used by the V3 BEARISH path."""
    rows = _clean_bars(candles)
    left = max(1, int(_finite(left_bars, LEFT_BARS)))
    right = max(1, int(_finite(right_bars, RIGHT_BARS)))
    pivots = []
    stop = len(rows) - right
    for index in range(left, max(left, stop)):
        low = rows[index]["low"]
        left_values = [rows[pos]["low"] for pos in range(index - left, index)]
        right_values = [rows[pos]["low"] for pos in range(index + 1, index + right + 1)]
        if left_values and right_values and low < min(left_values) and low < min(right_values):
            pivots.append({
                "index": index,
                "timestamp": rows[index]["timestamp"],
                "price": low,
            })
    return pivots


def confirmed_pivot_lows(
    candles, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS,
    min_reversal_pct=None,
):
    """Find completed standard pivot lows or mirrored ZigZag lows."""
    if min_reversal_pct is not None:
        return confirmed_zigzag_pivot_lows(
            candles,
            left_bars=left_bars,
            right_bars=right_bars,
            min_reversal_pct=min_reversal_pct,
        )
    return confirmed_inverse_pivot_lows(
        candles, left_bars=left_bars, right_bars=right_bars
    )


def confirmed_zigzag_pivot_lows(
    candles, *, left_bars=2, right_bars=1,
    min_reversal_pct=MIN_REVERSAL_PCT,
):
    """Find confirmed swing lows using the inverse-high detector's mirrored rules.

    A candidate low must be the lowest low in its left-side window, including
    the candidate candle. It is confirmed only after the configured number of
    completed right-side candles and a close-based rebound of at least
    min_reversal_pct. After confirmation, another low cannot be considered
    until price first falls by the same percentage from the highest close of
    the intervening upswing.
    """
    rows = _clean_bars(candles)
    left = max(1, int(_finite(left_bars, 2)))
    right = max(1, int(_finite(right_bars, 1)))
    reversal_pct = max(0.0, _finite(min_reversal_pct, MIN_REVERSAL_PCT))
    reversal = reversal_pct / 100.0
    pivots = []
    candidate_low = None
    peak_close = None
    peak_index = None
    dip_low = None
    seeking_low = True

    for index, row in enumerate(rows):
        close = row["close"]
        if seeking_low:
            left_window = rows[index - left:index + 1] if index >= left else []
            left_low_confirmed = bool(
                left_window
                and row["low"] <= min(item["low"] for item in left_window)
            )
            if left_low_confirmed and (
                candidate_low is None or row["low"] <= candidate_low["price"]
            ):
                candidate_low = {
                    "index": index,
                    "timestamp": row["timestamp"],
                    "price": row["low"],
                }
            if (
                candidate_low is not None
                and index - candidate_low["index"] >= right
                and close >= candidate_low["price"] * (1.0 + reversal)
            ):
                pivots.append(dict(candidate_low))
                seeking_low = False
                peak_close = close
                peak_index = index
                dip_low = None
                candidate_low = None
        else:
            if peak_close is None or close > peak_close:
                peak_close = close
                peak_index = index
                dip_low = None
            elif peak_index is not None and index > peak_index:
                if dip_low is None or row["low"] < dip_low["price"]:
                    dip_low = {
                        "index": index,
                        "timestamp": row["timestamp"],
                        "price": row["low"],
                    }
            if (
                peak_close is not None
                and close <= peak_close * (1.0 - reversal)
            ):
                seeking_low = True
                candidate_low = dict(dip_low) if dip_low else {
                    "index": index,
                    "timestamp": row["timestamp"],
                    "price": row["low"],
                }
                peak_close = None
                peak_index = None
                dip_low = None

    return pivots




def _pivot_identity(pivot):
    if not isinstance(pivot, dict):
        return ""
    timestamp = _finite(pivot.get("timestamp"), None)
    price = _finite(pivot.get("price"), None)
    index = _finite(pivot.get("index"), -1)
    if timestamp is None or price is None or price <= 0:
        return ""
    return f"{int(timestamp)}:{int(index)}:{price:.8f}"


def _pivot_key(previous_pivot, latest_pivot):
    previous_identity = _pivot_identity(previous_pivot)
    latest_identity = _pivot_identity(latest_pivot)
    if not previous_identity or not latest_identity:
        return ""
    return f"VERTEX:{previous_identity}>{latest_identity}"








# Shared confirmed-pivot history helper used by V3.
STRUCTURE_HISTORY_MAX_PIVOTS = 2000

def _merge_confirmed_pivot_history(history, detected, *, max_items=STRUCTURE_HISTORY_MAX_PIVOTS):
    """Merge newly confirmed pivots into a timestamp-ordered, de-duplicated history."""
    merged = {}
    for pivot in list(history or []) + list(detected or []):
        if not isinstance(pivot, dict):
            continue
        timestamp = _finite(pivot.get("timestamp"), None)
        price = _finite(pivot.get("price"), None)
        index = _finite(pivot.get("index"), -1)
        if timestamp is None or price is None or price <= 0:
            continue
        # Timestamp + price remains stable when the SQLite rolling window shifts.
        key = f"{int(timestamp)}:{price:.8f}"
        merged.setdefault(key, {
            "timestamp": float(timestamp),
            "price": float(price),
            "index": int(index) if index is not None else -1,
        })
    ordered = sorted(merged.values(), key=lambda item: (item["timestamp"], item["price"]))
    return ordered[-max(1, int(max_items)):]

# Vertex Detection V3.1: rolling 6-completed-1m-bar pivot confirmation.
STRATEGY_ID_V3 = "VERTEX_DETECTION_V3"
V3_LEFT_SIDE_BARS = 4  # includes the candidate candle itself
V3_RIGHT_SIDE_BARS = 2
V3_LEFT_COMPARISON_BARS = V3_LEFT_SIDE_BARS - 1
V3_CONFIRMATION_WINDOW = V3_LEFT_SIDE_BARS + V3_RIGHT_SIDE_BARS
V3_MIN_DIRECTION_CHANGE_PCT = 0.20


def analyze_vertex_detection_v3(
    candles, current_price, *, previous_direction="", previous_pivot_high=None,
    previous_pivot_low=None, last_entry_direction="", pivot_high_history=None,
    pivot_low_history=None, min_reversal_pct=MIN_REVERSAL_PCT,
    min_direction_change_pct=V3_MIN_DIRECTION_CHANGE_PCT,
):
    """Use completed inverse-high and standard-low pivot pairs for V3.1 direction.

    Reversal and pivot-to-pivot movement thresholds are independently configurable.
    Each pivot uses the 4-left-including-candidate / 2-right completed-bar window.
    """
    rows = _clean_bars(candles)
    price = _finite(current_price)
    saved_direction = str(previous_direction or "").upper().strip()
    if saved_direction not in {"BULLISH", "BEARISH"}:
        saved_direction = ""
    saved_entry = str(last_entry_direction or "").upper().strip()
    if saved_entry not in {"BULLISH", "BEARISH"}:
        saved_entry = ""
    saved_high = dict(previous_pivot_high) if isinstance(previous_pivot_high, dict) else None
    saved_low = dict(previous_pivot_low) if isinstance(previous_pivot_low, dict) else None
    reversal_threshold = _finite(min_reversal_pct, MIN_REVERSAL_PCT)
    if not 0.05 <= reversal_threshold <= 5.0:
        reversal_threshold = MIN_REVERSAL_PCT
    direction_threshold = _finite(min_direction_change_pct, V3_MIN_DIRECTION_CHANGE_PCT)
    if not 0.05 <= direction_threshold <= 5.0:
        direction_threshold = V3_MIN_DIRECTION_CHANGE_PCT

    result = {
        "algorithm": STRATEGY_ID_V3, "timeframe": "1M_4L_2R",
        "ready": False, "direction": saved_direction or "WAIT",
        "previous_direction": saved_direction or "WAIT",
        "structure_pattern": "UNCONFIRMED", "current_price": price,
        "bar_count": len(rows), "pivot_highs": [], "pivot_high_count": 0,
        "pivot_lows": [], "pivot_low_count": 0,
        "previous_pivot_high": saved_high, "latest_pivot_high": saved_high,
        "previous_pivot_low": saved_low, "latest_pivot_low": saved_low,
        "standard_pivot_low_count": 0, "new_vertex": False,
        "direction_changed": False, "bootstrap": not bool(saved_direction),
        "entry_direction": "", "breakout_confirmed": False,
        "breakout_level": None, "trigger_type": "PIVOT_WAIT",
        "pivot_key": "", "high_change": None, "high_change_pct": None,
        "low_change": None, "low_change_pct": None,
        "minimum_direction_change_pct": direction_threshold,
        "reason": "",
        "diagnostic": "",
    }
    if len(rows) < V3_CONFIRMATION_WINDOW:
        result["reason"] = (
            f"완료 1분봉 부족({len(rows)}/{V3_CONFIRMATION_WINDOW}) "
            "| 역피봇 고점·정피봇 저점 모두 좌측 4개(후보 포함)+우측 2개 완료 필요"
        )
        result["diagnostic"] = (
            f"VERTEX_V3_WAIT bars={len(rows)}/{V3_CONFIRMATION_WINDOW} "
            "left=4(including_candidate) right=2"
        )
        return result
    if price is None or price <= 0:
        result["reason"] = "SOXL 현재가 없음"
        result["diagnostic"] = "VERTEX_V3_WAIT price=N/A"
        return result

    detected_highs = confirmed_inverse_pivot_highs(
        rows, left_bars=V3_LEFT_COMPARISON_BARS,
        right_bars=V3_RIGHT_SIDE_BARS, min_reversal_pct=reversal_threshold,
    )
    detected_lows = confirmed_pivot_lows(
        rows, left_bars=V3_LEFT_COMPARISON_BARS,
        right_bars=V3_RIGHT_SIDE_BARS,
    )
    highs = _merge_confirmed_pivot_history(pivot_high_history, detected_highs)
    lows = _merge_confirmed_pivot_history(pivot_low_history, detected_lows)
    result.update({
        "pivot_highs": highs, "pivot_high_count": len(highs),
        "pivot_lows": lows, "pivot_low_count": len(lows),
        "standard_pivot_low_count": len(lows),
        "last_bar_timestamp": rows[-1]["timestamp"],
        "last_completed_close": rows[-1]["close"],
        "inverse_pivot_confirmation_pct": reversal_threshold,
    })

    # Inverse-pivot high comparison: higher high => BULLISH. A lower high
    # remains an observation and does not by itself establish BEARISH.
    high_previous, high_latest = saved_high, saved_high
    high_event = high_observation = None
    saved_high_ts = _finite((saved_high or {}).get("timestamp"), 0.0) or 0.0
    new_highs = [
        item for item in highs
        if (_finite(item.get("timestamp"), 0.0) or 0.0) > saved_high_ts
    ] if saved_high else []
    if saved_direction and saved_high is None and highs:
        high_latest = dict(highs[-1])
        high_previous = dict(highs[-2]) if len(highs) >= 2 else None
    elif new_highs:
        high_previous, high_latest = dict(saved_high), dict(new_highs[-1])
        previous_price, latest_price = float(high_previous["price"]), float(high_latest["price"])
        change_pct = (latest_price / previous_price - 1.0) * 100.0
        result["high_change"] = round(latest_price - previous_price, 8)
        result["high_change_pct"] = round(change_pct, 6)
        event = {
            "timestamp": float(high_latest["timestamp"]),
            "previous": high_previous, "latest": high_latest, "side": "HIGH",
            "pivot_key": _pivot_key(high_previous, high_latest),
        }
        if latest_price > previous_price and change_pct >= direction_threshold - 1e-9:
            high_event = {
                **event, "direction": "BULLISH",
                "trigger_type": "HIGHER_INVERSE_PIVOT",
                "structure_pattern": "HIGHER_INVERSE_PIVOT",
                "reason": (
                    f"새 역피봇 고점 {latest_price:.4f}이 이전 {previous_price:.4f}보다 "
                    f"{change_pct:+.4f}% 상승 — 최소 {direction_threshold:.2f}% 충족 — BULLISH"
                ),
            }
        elif latest_price > previous_price:
            high_observation = {
                **event,
                "trigger_type": "HIGHER_INVERSE_PIVOT_BELOW_MIN_CHANGE",
                "structure_pattern": "HIGHER_INVERSE_PIVOT_OBSERVATION",
                "reason": (
                    f"새 역피봇 고점 상승 {change_pct:+.4f}% — "
                    f"최소 변화폭 {direction_threshold:.2f}% 미만, 기존 방향 유지"
                ),
            }
        else:
            high_observation = {
                **event, "trigger_type": "LOWER_INVERSE_PIVOT_OBSERVATION",
                "structure_pattern": "LOWER_INVERSE_PIVOT",
                "reason": "새 역피봇 고점 하락 관찰 — 이것만으로 BEARISH 전환하지 않음",
            }
    elif not saved_direction and len(highs) >= 2:
        high_previous, high_latest = dict(highs[-2]), dict(highs[-1])
        previous_price, latest_price = float(high_previous["price"]), float(high_latest["price"])
        change_pct = (latest_price / previous_price - 1.0) * 100.0
        result["high_change"] = round(latest_price - previous_price, 8)
        result["high_change_pct"] = round(change_pct, 6)
        event = {
            "timestamp": float(high_latest["timestamp"]),
            "previous": high_previous, "latest": high_latest, "side": "HIGH",
            "pivot_key": _pivot_key(high_previous, high_latest),
        }
        if latest_price > previous_price and change_pct >= direction_threshold - 1e-9:
            high_event = {
                **event, "direction": "BULLISH",
                "trigger_type": "BOOTSTRAP_HIGHER_INVERSE_PIVOT",
                "structure_pattern": "HIGHER_INVERSE_PIVOT",
                "reason": (
                    f"초기 역피봇 고점 {change_pct:+.4f}% 상승 — "
                    f"최소 {direction_threshold:.2f}% 충족, BULLISH 기준 방향 설정"
                ),
            }
        elif latest_price > previous_price:
            high_observation = {
                **event,
                "trigger_type": "HIGHER_INVERSE_PIVOT_BELOW_MIN_CHANGE",
                "structure_pattern": "HIGHER_INVERSE_PIVOT_OBSERVATION",
                "reason": (
                    f"초기 역피봇 고점 상승 {change_pct:+.4f}% — "
                    f"최소 변화폭 {direction_threshold:.2f}% 미만, 방향 기준 설정 대기"
                ),
            }
        else:
            high_observation = {
                **event, "trigger_type": "LOWER_INVERSE_PIVOT_OBSERVATION",
                "structure_pattern": "LOWER_INVERSE_PIVOT_NOT_BROKEN",
                "reason": "초기 역피봇 고점 하락 관찰 — 이것만으로 BEARISH 확정하지 않음",
            }
    elif highs and high_latest is None:
        high_latest = dict(highs[-1])

    # Standard pivot lows are an independent bearish structure.
    low_previous, low_latest = saved_low, saved_low
    low_event = low_observation = None
    saved_low_ts = _finite((saved_low or {}).get("timestamp"), 0.0) or 0.0
    new_lows = [
        item for item in lows
        if (_finite(item.get("timestamp"), 0.0) or 0.0) > saved_low_ts
    ] if saved_low else []
    if saved_direction and saved_low is None and lows:
        # Migrate the old snapshot by seeding the latest low only; do not
        # retroactively execute a trade from a low pair formed before upgrade.
        low_latest = dict(lows[-1])
        low_previous = dict(lows[-2]) if len(lows) >= 2 else None
    elif new_lows:
        low_previous, low_latest = dict(saved_low), dict(new_lows[-1])
        previous_price, latest_price = float(low_previous["price"]), float(low_latest["price"])
        change = latest_price - previous_price
        change_pct = (latest_price / previous_price - 1.0) * 100.0
        result["low_change"] = round(change, 8)
        result["low_change_pct"] = round(change_pct, 6)
        event = {
            "timestamp": float(low_latest["timestamp"]),
            "previous": low_previous, "latest": low_latest, "side": "LOW",
            "pivot_key": (
                f"VERTEX_STANDARD_LOW:{_pivot_identity(low_previous)}>"
                f"{_pivot_identity(low_latest)}"
            ),
        }
        if latest_price < previous_price and abs(change_pct) >= direction_threshold - 1e-9:
            low_event = {
                **event, "direction": "BEARISH",
                "trigger_type": "LOWER_STANDARD_PIVOT_LOW",
                "structure_pattern": "LOWER_STANDARD_PIVOT_LOW",
                "reason": (
                    f"새 정피봇 저점 {latest_price:.4f}이 이전 {previous_price:.4f}보다 "
                    f"{abs(change_pct):.4f}% 하락 — 최소 {direction_threshold:.2f}% 충족 — BEARISH"
                ),
            }
        elif latest_price < previous_price:
            low_observation = {
                **event,
                "trigger_type": "LOWER_STANDARD_PIVOT_LOW_BELOW_MIN_CHANGE",
                "structure_pattern": "LOWER_STANDARD_PIVOT_LOW_OBSERVATION",
                "reason": (
                    f"새 정피봇 저점 하락 {abs(change_pct):.4f}% — "
                    f"최소 변화폭 {direction_threshold:.2f}% 미만, 기존 방향 유지"
                ),
            }
        else:
            low_observation = {
                **event, "trigger_type": "HIGHER_STANDARD_PIVOT_LOW_OBSERVATION",
                "structure_pattern": "HIGHER_STANDARD_PIVOT_LOW",
                "reason": f"새 정피봇 저점 {latest_price:.4f}이 이전 {previous_price:.4f}보다 높거나 같음 — BEARISH 전환 없음",
            }
    elif not saved_direction and len(lows) >= 2:
        low_previous, low_latest = dict(lows[-2]), dict(lows[-1])
        previous_price, latest_price = float(low_previous["price"]), float(low_latest["price"])
        change = latest_price - previous_price
        change_pct = (latest_price / previous_price - 1.0) * 100.0
        result["low_change"] = round(change, 8)
        result["low_change_pct"] = round(change_pct, 6)
        event = {
            "timestamp": float(low_latest["timestamp"]),
            "previous": low_previous, "latest": low_latest, "side": "LOW",
            "pivot_key": (
                f"VERTEX_STANDARD_LOW:{_pivot_identity(low_previous)}>"
                f"{_pivot_identity(low_latest)}"
            ),
        }
        if latest_price < previous_price and abs(change_pct) >= direction_threshold - 1e-9:
            low_event = {
                **event, "direction": "BEARISH",
                "trigger_type": "BOOTSTRAP_LOWER_STANDARD_PIVOT_LOW",
                "structure_pattern": "LOWER_STANDARD_PIVOT_LOW",
                "reason": (
                    f"초기 정피봇 저점 {previous_price:.4f} → {latest_price:.4f} "
                    f"{abs(change_pct):.4f}% 하락 — 최소 {direction_threshold:.2f}% "
                    "충족으로 BEARISH 기준 방향 설정"
                ),
            }
        elif latest_price < previous_price:
            low_observation = {
                **event,
                "trigger_type": "LOWER_STANDARD_PIVOT_LOW_BELOW_MIN_CHANGE",
                "structure_pattern": "LOWER_STANDARD_PIVOT_LOW_OBSERVATION",
                "reason": (
                    f"초기 정피봇 저점 하락 {abs(change_pct):.4f}% — "
                    f"최소 변화폭 {direction_threshold:.2f}% 미만, 방향 기준 설정 대기"
                ),
            }
        else:
            low_observation = {
                **event, "trigger_type": "HIGHER_STANDARD_PIVOT_LOW_OBSERVATION",
                "structure_pattern": "STANDARD_PIVOT_LOW_NOT_LOWER",
                "reason": f"초기 정피봇 저점 {previous_price:.4f} → {latest_price:.4f} 상승/동일 — BEARISH 기준 미충족",
            }
    elif lows and low_latest is None:
        low_latest = dict(lows[-1])

    result.update({
        "previous_pivot_high": dict(high_previous) if high_previous else None,
        "latest_pivot_high": dict(high_latest) if high_latest else None,
        "previous_pivot_low": dict(low_previous) if low_previous else None,
        "latest_pivot_low": dict(low_latest) if low_latest else None,
        "standard_pivot_low": dict(low_latest) if low_latest else None,
    })

    candidates = [item for item in (high_event, low_event) if isinstance(item, dict)]
    chosen = None
    conflict = False
    if len(candidates) == 1:
        chosen = candidates[0]
    elif len(candidates) > 1:
        candidates.sort(key=lambda item: float(item["timestamp"]))
        if (
            float(candidates[-1]["timestamp"]) == float(candidates[-2]["timestamp"])
            and candidates[-1]["direction"] != candidates[-2]["direction"]
        ):
            conflict = True
        else:
            chosen = candidates[-1]

    observations = [item for item in (high_observation, low_observation) if isinstance(item, dict)]
    observation = None
    if observations:
        observations.sort(key=lambda item: float(item["timestamp"]))
        observation = observations[-1]

    direction = saved_direction or "WAIT"
    trigger_type = "PIVOT_WAIT"
    structure_pattern = "UNCONFIRMED"
    reason = "확정 피봇 대기 — 역피봇 고점 상승 또는 정피봇 저점 하락 비교 대기"
    pivot_key = ""
    breakout_confirmed = False
    if conflict:
        trigger_type = "CONFLICTING_PIVOT_CONFIRMATIONS"
        structure_pattern = "MIXED_PIVOT_CONFIRMATION"
        reason = "같은 시점에 역피봇 상승과 정피봇 저점 하락이 함께 확정됨 — 방향 전환 보류"
    elif chosen is not None:
        direction = chosen["direction"]
        trigger_type = chosen["trigger_type"]
        structure_pattern = chosen["structure_pattern"]
        reason = chosen["reason"]
        pivot_key = chosen["pivot_key"]
        breakout_confirmed = direction == "BEARISH"
    elif observation is not None:
        trigger_type = observation["trigger_type"]
        structure_pattern = observation["structure_pattern"]
        reason = observation["reason"]
        pivot_key = observation["pivot_key"]
    elif not saved_direction and (highs or lows):
        direction = "WAIT"
        trigger_type = "PIVOT_BASELINE_WAIT"
        structure_pattern = "PIVOT_BASELINE_WAIT"
        reason = "첫 확정 피봇 기준점 저장 — 다음 피봇과 비교 대기"

    bootstrap = bool(not saved_direction and (highs or lows))
    direction_changed = bool(saved_direction and chosen is not None and direction != saved_direction)
    entry_direction = ""
    if direction_changed and saved_entry != direction:
        entry_direction = direction
    elif (
        chosen is not None and not bootstrap and direction == "BULLISH"
        and saved_direction == "BULLISH"
        and trigger_type == "HIGHER_INVERSE_PIVOT" and saved_entry != "BULLISH"
    ):
        entry_direction = "BULLISH"
    elif (
        chosen is not None and not bootstrap and direction == "BEARISH"
        and saved_direction == "BEARISH"
        and trigger_type == "LOWER_STANDARD_PIVOT_LOW" and saved_entry != "BEARISH"
    ):
        entry_direction = "BEARISH"
    new_vertex = bool(new_highs or new_lows or bootstrap)
    if bootstrap:
        entry_direction = ""

    result.update({
        "ready": direction in {"BULLISH", "BEARISH"},
        "direction": direction,
        "previous_direction": saved_direction or "WAIT",
        "structure_pattern": structure_pattern,
        "new_vertex": new_vertex,
        "direction_changed": direction_changed,
        "bootstrap": bootstrap,
        "entry_direction": entry_direction if direction in {"BULLISH", "BEARISH"} else "",
        "breakout_confirmed": breakout_confirmed,
        "trigger_type": trigger_type,
        "pivot_key": pivot_key or (
            _pivot_identity(high_latest) if high_latest else
            _pivot_identity(low_latest) if low_latest else ""
        ),
        "high_change": result.get("high_change"),
        "high_change_pct": result.get("high_change_pct"),
        "low_change": result.get("low_change"),
        "low_change_pct": result.get("low_change_pct"),
        "reason": reason,
    })
    high_previous_text = f"{float(high_previous['price']):.4f}" if high_previous else "N/A"
    high_latest_text = f"{float(high_latest['price']):.4f}" if high_latest else "N/A"
    low_previous_text = f"{float(low_previous['price']):.4f}" if low_previous else "N/A"
    low_latest_text = f"{float(low_latest['price']):.4f}" if low_latest else "N/A"
    result["diagnostic"] = (
        f"VERTEX_DETECTION_V3.1 | 1M 6-bar pivots (left=4 incl. candidate, right=2) "
        f"| inverse_high={high_previous_text}->{high_latest_text} "
        f"| standard_low={low_previous_text}->{low_latest_text} "
        f"| min_direction_change={direction_threshold:.2f}% "
        f"| trigger={trigger_type} | direction={direction}"
    )
    return result


def analyze_usa_vertex_detection_v3(
    soxl_bars, *, soxl_price, source_key="", previous_direction="",
    previous_pivot_high=None, previous_pivot_low=None,
    last_entry_direction="", pivot_high_history=None, pivot_low_history=None,
):
    """Create the USA trade signal for paired inverse-high / standard-low V3 pivots."""
    vertex = analyze_vertex_detection_v3(
        soxl_bars, soxl_price, previous_direction=previous_direction,
        previous_pivot_high=previous_pivot_high, previous_pivot_low=previous_pivot_low,
        last_entry_direction=last_entry_direction,
        pivot_high_history=pivot_high_history, pivot_low_history=pivot_low_history,
    )
    direction = str(vertex.get("direction") or "WAIT").upper().strip()
    entry_direction = str(vertex.get("entry_direction") or "").upper().strip()
    previous_direction = str(vertex.get("previous_direction") or "WAIT").upper().strip()
    signal_key = str(vertex.get("pivot_key") or source_key) if entry_direction else str(vertex.get("pivot_key") or "")
    direction_changed = bool(vertex.get("direction_changed"))
    trigger_type = str(vertex.get("trigger_type") or "")
    bearish_pivot_reversal = trigger_type == "LOWER_STANDARD_PIVOT_LOW"
    exit_by_direction = {
        "BULLISH": {
            "triggered": bool(direction_changed and previous_direction == "BULLISH" and direction == "BEARISH"),
            "signal_direction": direction if direction_changed else "",
            "signal_key": signal_key,
            "reason_code": "VERTEX_V3_LOWER_STANDARD_PIVOT_LOW" if direction_changed and direction == "BEARISH" and bearish_pivot_reversal else "",
            "reason": str(vertex.get("reason") or "") if direction_changed and direction == "BEARISH" else "",
        },
        "BEARISH": {
            "triggered": bool(direction_changed and previous_direction == "BEARISH" and direction == "BULLISH"),
            "signal_direction": direction if direction_changed else "",
            "signal_key": signal_key,
            "reason_code": "VERTEX_V3_HIGHER_INVERSE_PIVOT" if direction_changed and direction == "BULLISH" else "",
            "reason": str(vertex.get("reason") or "") if direction_changed and direction == "BULLISH" else "",
        },
    }
    ticker = "SOXL" if entry_direction == "BULLISH" else "SOXS" if entry_direction == "BEARISH" else ""
    entry_reason = (
        "새 역피봇 고점 상승 확인 — SOXL 매수"
        if entry_direction == "BULLISH" else
        str(vertex.get("reason") or "정피봇 저점 하락 확인") + " — SOXS 매수"
        if entry_direction == "BEARISH" else ""
    )
    reason = f"SOXL {vertex.get('reason') or '역피봇·정피봇 대기'}"
    trade_signal = make_strategy_signal(
        market="USA", strategy_id=STRATEGY_ID_V3, source_key=source_key,
        status="READY" if vertex.get("ready") else "WAIT",
        entry={
            "direction": entry_direction, "ticker": ticker,
            "signal_key": signal_key if entry_direction else "",
            "reason_code": (
                "VERTEX_V3_HIGHER_INVERSE_PIVOT" if entry_direction == "BULLISH"
                else "VERTEX_V3_LOWER_STANDARD_PIVOT_LOW"
                if entry_direction == "BEARISH" and bearish_pivot_reversal else ""
            ),
            "reason": entry_reason,
        },
        exit_by_direction=exit_by_direction,
        evidence={
            "summary": reason,
            "observations": [{
                "symbol": "SOXL", "structure": vertex.get("structure_pattern") or "UNCONFIRMED",
                "price": _finite(vertex.get("current_price")), "currency": "$",
                "previous_inverse_pivot": _finite((vertex.get("previous_pivot_high") or {}).get("price")),
                "latest_inverse_pivot": _finite((vertex.get("latest_pivot_high") or {}).get("price")),
                "previous_standard_pivot_low": _finite((vertex.get("previous_pivot_low") or {}).get("price")),
                "latest_standard_pivot_low": _finite((vertex.get("latest_pivot_low") or {}).get("price")),
            }],
            "confirmation": str(vertex.get("diagnostic") or ""),
        },
        reason=reason,
    )
    return {
        "ready": bool(vertex.get("ready")), "market_direction": direction,
        "market_direction_reason": str(vertex.get("reason") or ""),
        "last_confirmed_direction": direction if direction in {"BULLISH", "BEARISH"} else previous_direction,
        "entry_direction": entry_direction,
        "exit_bullish_position": bool(direction_changed and previous_direction == "BULLISH" and direction == "BEARISH"),
        "exit_bearish_position": bool(direction_changed and previous_direction == "BEARISH" and direction == "BULLISH"),
        "setup_key": signal_key, "source_key": source_key, "vertex": vertex,
        "soxl": {
            "ready": bool(vertex.get("ready")),
            "structure_pattern": vertex.get("structure_pattern") or "UNCONFIRMED",
            "reason": str(vertex.get("reason") or ""),
            "diagnostic": str(vertex.get("diagnostic") or ""),
        },
        "reason": reason, "trade_signal": trade_signal,
    }

