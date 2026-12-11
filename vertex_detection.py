"""SOXL Vertex Detection helpers.

V2 compares confirmed HH/HL and LH/LL pivot pairs. The USA runtime uses completed
15-minute bars for official direction and aligned completed 1-minute bars for
entry timing. Legacy V1 helpers remain available for compatibility.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from trade_signal_contract import make_strategy_signal


LEFT_BARS = 2
RIGHT_BARS = 1
MIN_BARS = 6
MIN_REVERSAL_PCT = 0.3
PIVOT_EARLY_EXIT_ATR_MULTIPLIER = 0.1
STRATEGY_ID = "VERTEX_DETECTION_V1"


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


def aggregate_completed_15m_bars(minute_bars, *, now_ts=None):
    """Aggregate only fully populated, completed 15-minute buckets from 1m bars.

    A bucket is accepted only when all 15 minute timestamps are present. This
    deliberately fails closed rather than manufacturing prices for missing bars.
    """
    rows = _clean_bars(minute_bars)
    buckets = {}
    for row in rows:
        stamp = _finite(row.get("timestamp"))
        if stamp is None:
            continue
        bucket_start = int(stamp // 900) * 900
        minute_index = int((stamp - bucket_start) // 60)
        expected_stamp = bucket_start + minute_index * 60
        if minute_index < 0 or minute_index >= 15:
            continue
        if abs(stamp - expected_stamp) > 2.0:
            continue
        buckets.setdefault(bucket_start, {})[minute_index] = row

    completed = []
    for bucket_start in sorted(buckets):
        if now_ts is not None and bucket_start + 900 > float(now_ts):
            continue
        minutes = buckets[bucket_start]
        if len(minutes) != 15 or any(index not in minutes for index in range(15)):
            continue
        ordered = [minutes[index] for index in range(15)]
        completed.append({
            "timestamp": float(bucket_start),
            "open": float(ordered[0]["close"]),
            "high": max(float(item["high"]) for item in ordered),
            "low": min(float(item["low"]) for item in ordered),
            "close": float(ordered[-1]["close"]),
        })
    return completed




def detect_rapid_move(
    candles,
    *,
    threshold_1m_pct=1.0,
    threshold_2m_pct=1.25,
    threshold_3m_pct=1.5,
):
    """Detect the latest completed 1m/2m/3m displacement, capped at three minutes.

    The shortest window that reaches its own threshold wins. This makes the
    direction follow the latest completed impulse (for example, a final sharp
    up minute wins over an older down move) instead of a longer stale window.
    """
    rows = _clean_bars(candles)
    thresholds = (
        (1, "1분 변화", max(0.01, _finite(threshold_1m_pct, 1.0))),
        (2, "2분 변화", max(0.01, _finite(threshold_2m_pct, 1.25))),
        (3, "3분 변화", max(0.01, _finite(threshold_3m_pct, 1.5))),
    )
    moves = {}
    if len(rows) < 2:
        return {
            "detected": False, "direction": "", "trigger_period": "",
            "move_pct": None, "threshold_pct": None, "moves": moves,
            "reason": "완료 1분봉 2개 미만",
        }

    latest_close = _finite(rows[-1].get("close"), None)
    if latest_close is None or latest_close <= 0:
        return {
            "detected": False, "direction": "", "trigger_period": "",
            "move_pct": None, "threshold_pct": None, "moves": moves,
            "reason": "최신 완료 1분봉 종가 오류",
        }

    triggered = None
    for minutes, label, threshold in thresholds:
        if len(rows) < minutes + 1:
            continue
        window = rows[-(minutes + 1):]
        timestamps = [_finite(item.get("timestamp"), None) for item in window]
        # A longer move is valid only if every intervening completed minute exists.
        if any(
            stamp is None
            or (index > 0 and abs((stamp - timestamps[index - 1]) - 60.0) > 2.0)
            for index, stamp in enumerate(timestamps)
        ):
            continue
        base_close = _finite(rows[-(minutes + 1)].get("close"), None)
        if base_close is None or base_close <= 0:
            continue
        move_pct = (latest_close / base_close - 1.0) * 100.0
        moves[minutes] = round(move_pct, 6)
        if triggered is None and abs(move_pct) >= threshold:
            triggered = {
                "minutes": minutes,
                "trigger_period": label,
                "move_pct": round(move_pct, 6),
                "threshold_pct": round(threshold, 6),
            }

    if triggered is None:
        return {
            "detected": False, "direction": "", "trigger_period": "",
            "move_pct": None, "threshold_pct": None, "moves": moves,
            "reason": "정상 변동 — 1분/2분/3분 기준 미도달",
        }

    move_pct = float(triggered["move_pct"])
    direction = "BULLISH" if move_pct > 0 else "BEARISH" if move_pct < 0 else ""
    return {
        "detected": bool(direction),
        "direction": direction,
        "trigger_period": triggered["trigger_period"],
        "trigger_minutes": triggered["minutes"],
        "move_pct": move_pct,
        "threshold_pct": triggered["threshold_pct"],
        "moves": moves,
        "timestamp": float(rows[-1]["timestamp"]),
        "previous_close": _finite(rows[-(triggered["minutes"] + 1)].get("close"), None),
        "latest_close": latest_close,
        "reason": (
            f"{triggered['trigger_period']} 급등"
            if direction == "BULLISH"
            else f"{triggered['trigger_period']} 급락"
        ),
    }


def detect_rapid_move_1m(candles, *, threshold_pct=1.0):
    """Compatibility wrapper for callers that explicitly need a 1m-only check."""
    return detect_rapid_move(
        candles,
        threshold_1m_pct=threshold_pct,
        threshold_2m_pct=1.0e12,
        threshold_3m_pct=1.0e12,
    )

def filter_vertex_bars_after_rapid_move(minute_bars, event_timestamp, *, now_ts=None):
    """Discard every pre-shock candle and rebuild only fully post-shock 15m bars.

    The shock minute is considered complete at timestamp + 60 seconds. The first
    eligible direction candle is the next 15m bucket that starts at or after that
    completion boundary; partial buckets spanning the shock are intentionally
    excluded so pre-shock pivots cannot leak into the new structure.
    """
    event_ts = _finite(event_timestamp, None)
    if event_ts is None or event_ts <= 0:
        raise ValueError("rapid-move event timestamp must be a positive epoch value")

    rows = _clean_bars(minute_bars)
    first_post_shock_minute = event_ts + 60.0
    first_full_15m_bucket = math.ceil(first_post_shock_minute / 900.0) * 900.0
    post_shock_1m = [
        row for row in rows
        if float(row["timestamp"]) >= first_post_shock_minute
    ]
    post_shock_15m = aggregate_completed_15m_bars(
        post_shock_1m, now_ts=now_ts
    )
    post_shock_15m = [
        row for row in post_shock_15m
        if float(row["timestamp"]) >= first_full_15m_bucket
    ]
    return {
        "minute_bars": post_shock_1m,
        "fifteen_minute_bars": post_shock_15m,
        "first_post_shock_minute_timestamp": first_post_shock_minute,
        "first_full_15m_timestamp": first_full_15m_bucket,
        "source_1m_count": len(rows),
        "post_shock_1m_count": len(post_shock_1m),
        "post_shock_15m_count": len(post_shock_15m),
    }


def resolve_vertex_timeframe_alignment(
    direction_15m, direction_1m, previous_direction="", pending_direction=""
):
    """Require 15m/1m agreement and latch an accepted reversal until confirmed back."""
    candidate = str(direction_15m or "WAIT").upper().strip()
    entry = str(direction_1m or "WAIT").upper().strip()
    previous = str(previous_direction or "").upper().strip()
    pending = str(pending_direction or "").upper().strip()
    if candidate not in {"BULLISH", "BEARISH"}:
        candidate = "WAIT"
    if entry not in {"BULLISH", "BEARISH"}:
        entry = "WAIT"
    if previous not in {"BULLISH", "BEARISH"}:
        previous = ""
    if pending not in {"BULLISH", "BEARISH"} or pending == previous:
        pending = ""

    if pending:
        # Once a reversal has passed both timeframes, do not let a temporary
        # 1m counter-signal cancel it. Clear the latch only after both frames
        # independently confirm a return to the previous direction.
        if candidate == previous and entry == previous:
            pending = ""
            accepted = previous
            aligned = True
        else:
            accepted = pending
            aligned = bool(candidate == pending and entry == pending)
    else:
        aligned = bool(candidate in {"BULLISH", "BEARISH"} and entry == candidate)
        accepted = (
            candidate if aligned
            else previous if previous in {"BULLISH", "BEARISH"}
            else "WAIT"
        )
        if (
            previous in {"BULLISH", "BEARISH"}
            and accepted in {"BULLISH", "BEARISH"}
            and accepted != previous
        ):
            pending = accepted

    direction_changed = bool(
        previous in {"BULLISH", "BEARISH"}
        and accepted in {"BULLISH", "BEARISH"}
        and accepted != previous
    )
    return {
        "aligned": aligned,
        "direction": accepted,
        "pending_direction": pending,
        "bootstrap": bool(not previous and not pending and accepted in {"BULLISH", "BEARISH"}),
        "direction_changed": direction_changed,
        "pending_reversal": bool(pending and direction_changed),
    }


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
            if index >= left and (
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


def format_daily_pivot_low_sequence(pivots, session_date):
    """Format KST-session pivot lows as compact P1..Pn labels."""
    target_date = str(session_date or "").strip()
    if not target_date:
        return ""
    kst = timezone(timedelta(hours=9))
    daily = []
    seen = set()
    for pivot in list(pivots or []):
        if not isinstance(pivot, dict):
            continue
        timestamp = _finite(pivot.get("timestamp"))
        if timestamp is None:
            continue
        try:
            local_date = datetime.fromtimestamp(
                timestamp, tz=timezone.utc
            ).astimezone(kst).date().isoformat()
        except (OverflowError, OSError, ValueError):
            continue
        if local_date != target_date:
            continue
        identity = _pivot_identity(pivot)
        if identity and identity not in seen:
            seen.add(identity)
            daily.append(pivot)
    count = len(daily)
    if not count:
        return ""
    labels = [f"P{index}" for index in range(1, count + 1)]
    if count > 8:
        labels = labels[:3] + ["…"] + labels[-3:]
    return " → ".join(labels)


def confirmed_inverse_pivot_lows(
    candles, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS
):
    """Find strict local lows after the configured right-side bars complete."""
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


def confirmed_pivot_highs(candles, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS):
    """Find standard local swing highs after the configured right-side bars complete."""
    rows = _clean_bars(candles)
    left = max(1, int(_finite(left_bars, LEFT_BARS)))
    right = max(1, int(_finite(right_bars, RIGHT_BARS)))
    pivots = []
    stop = len(rows) - right
    for index in range(left, max(left, stop)):
        high = rows[index]["high"]
        left_values = [rows[pos]["high"] for pos in range(index - left, index)]
        right_values = [rows[pos]["high"] for pos in range(index + 1, index + right + 1)]
        if left_values and right_values and high > max(left_values) and high > max(right_values):
            pivots.append({
                "index": index,
                "timestamp": rows[index]["timestamp"],
                "price": high,
            })
    return pivots


def confirmed_pivot_lows(candles, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS):
    """Find standard local swing lows; retain the legacy function as an alias."""
    return confirmed_inverse_pivot_lows(
        candles, left_bars=left_bars, right_bars=right_bars
    )


def _average_true_range(rows, period=14):
    """Return a simple ATR from completed OHLC bars, or None when unavailable."""
    rows = list(rows or [])
    if len(rows) < 2:
        return None
    ranges = []
    start = max(1, len(rows) - max(2, int(period)))
    for index in range(start, len(rows)):
        row = rows[index]
        previous_close = _finite(rows[index - 1].get("close"), None)
        high = _finite(row.get("high"), None)
        low = _finite(row.get("low"), None)
        if previous_close is None or high is None or low is None:
            continue
        ranges.append(max(high - low, abs(high - previous_close), abs(low - previous_close)))
    return sum(ranges) / len(ranges) if ranges else None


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


def _pivot_label(pivot):
    if not isinstance(pivot, dict):
        return "-"
    try:
        index = int(float(pivot.get("index", -1)))
        timestamp = float(pivot["timestamp"])
        price = float(pivot["price"])
        clock = datetime.fromtimestamp(
            timestamp, tz=timezone.utc
        ).astimezone(timezone(timedelta(hours=9))).strftime("%H:%M:%S")
        return f"#{index}@{clock} {price:.4f}"
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return "-"


def analyze_vertex_detection(
    candles,
    current_price,
    *,
    previous_direction="",
    previous_pivot_high=None,
    previous_pivot_low=None,
    last_entry_direction="",
    left_bars=LEFT_BARS,
    right_bars=RIGHT_BARS,
    min_reversal_pct=MIN_REVERSAL_PCT,
):
    """Track inverse-pivot highs and reverse only on confirmed opposite structure breaks.

    Historical pivots seed the initial direction. After initialization, a new
    pivot high updates the comparison baseline but cannot reverse direction by
    itself; two completed closes beyond the opposite support/resistance are
    required.
    """
    rows = _clean_bars(candles)
    price = _finite(current_price)
    saved_direction = str(previous_direction or "").upper().strip()
    if saved_direction not in {"BULLISH", "BEARISH"}:
        saved_direction = ""
    saved_entry_direction = str(last_entry_direction or "").upper().strip()
    if saved_entry_direction not in {"BULLISH", "BEARISH"}:
        saved_entry_direction = ""
    saved_pivot = (
        dict(previous_pivot_high)
        if isinstance(previous_pivot_high, dict) else None
    )
    saved_pivot_low = (
        dict(previous_pivot_low)
        if isinstance(previous_pivot_low, dict) else None
    )
    saved_timestamp = _finite((saved_pivot or {}).get("timestamp"), 0.0) or 0.0
    left = max(1, int(_finite(left_bars, LEFT_BARS)))
    right = max(1, int(_finite(right_bars, RIGHT_BARS)))

    result = {
        "ready": False,
        "direction": saved_direction or "WAIT",
        "previous_direction": saved_direction or "WAIT",
        "structure_pattern": "UNCONFIRMED",
        "current_price": price,
        "pivot_highs": [],
        "pivot_lows": [],
        "previous_pivot_high": saved_pivot,
        "latest_pivot_high": saved_pivot,
        "previous_pivot_low": saved_pivot_low,
        "latest_pivot_low": saved_pivot_low,
        "breakout_confirmed": False,
        "breakout_level": None,
        "trigger_type": "PIVOT",
        "pivot_early_exit_triggered": False,
        "pivot_early_exit_direction": "",
        "pivot_early_exit_type": "",
        "pivot_early_exit_level": None,
        "pivot_early_exit_atr": None,
        "pivot_early_exit_buffer": None,
        "pivot_early_exit_key": "",
        "pivot_early_exit_reason": "",
        "high_change": None,
        "high_change_pct": None,
        "pivot_key": "",
        "new_vertex": False,
        "direction_changed": False,
        "bootstrap": False,
        "entry_direction": "",
        "bullish_setup": False,
        "bearish_setup": False,
        "diagnostic": "VERTEX_DETECTION_V1=WAIT",
        "reason": "",
        "min_reversal_pct": round(max(0.0, _finite(min_reversal_pct, MIN_REVERSAL_PCT)), 4),
    }
    required_bars = max(MIN_BARS, left + right + 2)
    if len(rows) < required_bars:
        result["reason"] = f"완료 1분봉 부족({len(rows)}/{required_bars})"
        result["diagnostic"] = f"VERTEX_WAIT bars={len(rows)}/{required_bars}"
        result["ready"] = bool(saved_direction)
        return result
    if price is None or price <= 0:
        result["reason"] = "SOXL 현재가 없음"
        result["diagnostic"] = "VERTEX_WAIT price=N/A"
        result["ready"] = bool(saved_direction)
        return result

    pivots = confirmed_inverse_pivot_highs(
        rows, left_bars=left, right_bars=right,
        min_reversal_pct=min_reversal_pct,
    )
    low_pivots = confirmed_pivot_lows(
        rows, left_bars=left, right_bars=right
    )
    regular_high_pivots = confirmed_pivot_highs(
        rows, left_bars=left, right_bars=right
    )
    latest_low_pivot = low_pivots[-1] if low_pivots else saved_pivot_low
    latest_regular_high = regular_high_pivots[-1] if regular_high_pivots else None
    result["pivot_lows"] = low_pivots
    result["pivot_low_count"] = len(low_pivots)
    result["latest_pivot_low"] = dict(latest_low_pivot) if latest_low_pivot else None
    result["regular_pivot_highs"] = regular_high_pivots[-8:]
    result["regular_pivot_lows"] = low_pivots[-8:]
    result["latest_regular_pivot_high"] = dict(latest_regular_high) if latest_regular_high else None

    # Standard pivots are independent position-exit levels. They never change
    # the official inverse-pivot direction. Completed closes and an ATR buffer
    # filter marginal touches and wick-only breaks.
    atr_value = _average_true_range(rows, period=14)
    early_exit = None
    if atr_value is not None and atr_value > 0 and rows:
        buffer_value = atr_value * PIVOT_EARLY_EXIT_ATR_MULTIPLIER
        last_close = rows[-1]["close"]
        if saved_direction == "BULLISH" and latest_low_pivot:
            support = _finite(latest_low_pivot.get("price"), None)
            if support is not None and last_close < support - buffer_value:
                early_exit = {
                    "direction": "BULLISH", "kind": "PIVOT_LOW_BREAK",
                    "level": support, "atr": atr_value, "buffer": buffer_value,
                    "pivot": latest_low_pivot,
                    "key": f"PIVOT_EARLY_EXIT:BULLISH:{_pivot_identity(latest_low_pivot)}",
                    "reason": (
                        f"일반 피봇 저점 {support:.4f}에서 ATR 완충폭 "
                        f"{buffer_value:.4f} 포함 하향 이탈 — SOXL 조기 매도"
                    ),
                }
        elif saved_direction == "BEARISH" and latest_regular_high:
            resistance = _finite(latest_regular_high.get("price"), None)
            if resistance is not None and last_close > resistance + buffer_value:
                early_exit = {
                    "direction": "BEARISH", "kind": "PIVOT_HIGH_BREAK",
                    "level": resistance, "atr": atr_value, "buffer": buffer_value,
                    "pivot": latest_regular_high,
                    "key": f"PIVOT_EARLY_EXIT:BEARISH:{_pivot_identity(latest_regular_high)}",
                    "reason": (
                        f"일반 피봇 고점 {resistance:.4f}에서 ATR 완충폭 "
                        f"{buffer_value:.4f} 포함 상향 돌파 — SOXS 조기 매도"
                    ),
                }

    def apply_early_exit():
        if not early_exit:
            return
        result.update({
            "pivot_early_exit_triggered": True,
            "pivot_early_exit_direction": early_exit["direction"],
            "pivot_early_exit_type": early_exit["kind"],
            "pivot_early_exit_level": round(early_exit["level"], 8),
            "pivot_early_exit_atr": round(early_exit["atr"], 8),
            "pivot_early_exit_buffer": round(early_exit["buffer"], 8),
            "pivot_early_exit_key": early_exit["key"],
            "pivot_early_exit_reason": early_exit["reason"],
            "reason": early_exit["reason"] + f" | 공식 방향 {saved_direction} 유지",
            "diagnostic": (
                f"VERTEX_DETECTION_V1 | {early_exit['kind']} "
                f"| pivot={early_exit['level']:.4f} | ATR14={early_exit['atr']:.4f} "
                f"| buffer={early_exit['buffer']:.4f} | close={rows[-1]['close']:.4f} "
                f"| 조기청산=Y | 공식방향={saved_direction}"
            ),
        })
    result["bar_count"] = len(rows)
    result["last_bar_timestamp"] = rows[-1]["timestamp"]
    result["pivot_highs"] = pivots[-8:]
    result["pivot_high_count"] = len(pivots)

    if saved_pivot is None:
        if len(pivots) >= 2:
            previous_pivot, latest_pivot = pivots[-2:]
            previous_price = float(previous_pivot["price"])
            latest_price = float(latest_pivot["price"])
            change = latest_price - previous_price
            change_pct = (latest_price / previous_price - 1.0) * 100.0
            direction = (
                "BULLISH" if change > 0
                else "BEARISH" if change < 0 else "WAIT"
            )
            result.update({
                "ready": direction in {"BULLISH", "BEARISH"},
                "direction": direction,
                "previous_direction": saved_direction or "WAIT",
                "structure_pattern": (
                    "HIGHER_VERTEX" if change > 0
                    else "LOWER_VERTEX" if change < 0 else "EQUAL_VERTEX"
                ),
                "previous_pivot_high": dict(previous_pivot),
                "latest_pivot_high": dict(latest_pivot),
                "previous_pivot_low": saved_pivot_low,
                "latest_pivot_low": dict(latest_low_pivot) if latest_low_pivot else None,
                "high_change": round(change, 8),
                "high_change_pct": round(change_pct, 6),
                "pivot_key": _pivot_key(previous_pivot, latest_pivot),
                "bootstrap": True,
                "reason": (
                    "초기 역피봇 기준점 설정 — 과거 두 고점으로 현재 방향만 초기화"
                    if direction in {"BULLISH", "BEARISH"}
                    else "초기 역피봇 두 고점이 같음 — 새 역피봇 대기"
                ),
            })
            result["diagnostic"] = (
                "VERTEX_DETECTION_V1 | 초기화 "
                f"{_pivot_label(previous_pivot)} → {_pivot_label(latest_pivot)} "
                f"| 변화={change:+.4f} ({change_pct:+.4f}%) "
                f"| 방향={direction} | 신규 주문 신호=N"
            )
            return result

        if len(pivots) == 1:
            result.update({
                "latest_pivot_high": dict(pivots[-1]),
                "latest_pivot_low": dict(latest_low_pivot) if latest_low_pivot else None,
                "bootstrap": True,
                "reason": "첫 역피봇 고점 저장 — 다음 역피봇과 비교 대기",
                "diagnostic": (
                    f"VERTEX_WAIT first={_pivot_label(pivots[-1])} "
                    "| compare=NEXT_CONFIRMED_VERTEX"
                ),
            })
        else:
            result["reason"] = "확정 역피봇 고점 없음"
            result["diagnostic"] = "VERTEX_WAIT confirmed_high=0"
        return result

    # Two completed 1m closes beyond the last confirmed structure level
    # override a stale direction. Intrabar wicks do not trigger a reversal.
    recent_closes = [row["close"] for row in rows[-2:]]
    breakout_direction = ""
    breakout_level = None
    trigger_type = ""
    if saved_direction == "BEARISH" and saved_pivot is not None:
        resistance = _finite(saved_pivot.get("price"), None)
        if resistance is not None and len(recent_closes) == 2 and all(c > resistance for c in recent_closes):
            breakout_direction, breakout_level, trigger_type = "BULLISH", resistance, "RESISTANCE_BREAKOUT"
    elif saved_direction == "BULLISH" and saved_pivot_low is not None:
        support = _finite(saved_pivot_low.get("price"), None)
        if support is not None and len(recent_closes) == 2 and all(c < support for c in recent_closes):
            breakout_direction, breakout_level, trigger_type = "BEARISH", support, "SUPPORT_BREAKDOWN"

    if breakout_direction:
        # Keep one stable identity for the same structural break. Using the
        # latest candle timestamp here made a sustained breakout look like a
        # fresh signal every minute.
        breakout_anchor = (
            _pivot_identity(saved_pivot)
            if breakout_direction == "BULLISH"
            else _pivot_identity(saved_pivot_low)
        )
        pivot_key = (
            f"VERTEX_BREAKOUT:{'UP' if breakout_direction == 'BULLISH' else 'DOWN'}:"
            f"{breakout_anchor}:{breakout_level:.8f}"
        )
        result.update({
            "ready": True,
            "direction": breakout_direction,
            "previous_direction": saved_direction,
            "structure_pattern": trigger_type,
            "previous_pivot_high": dict(saved_pivot) if saved_pivot else None,
            "latest_pivot_high": dict(saved_pivot) if saved_pivot else None,
            "previous_pivot_low": dict(saved_pivot_low) if saved_pivot_low else None,
            "latest_pivot_low": dict(latest_low_pivot) if latest_low_pivot else None,
            "pivot_key": pivot_key,
            "new_vertex": True,
            "direction_changed": True,
            "breakout_confirmed": True,
            "breakout_level": breakout_level,
            "trigger_type": trigger_type,
            "entry_direction": breakout_direction,
            "bullish_setup": breakout_direction == "BULLISH",
            "bearish_setup": breakout_direction == "BEARISH",
            "reason": (
                f"2개 완료 1분봉 종가가 역피봇 고점 {breakout_level:.4f} 상향 돌파 — BULLISH"
                if breakout_direction == "BULLISH"
                else f"2개 완료 1분봉 종가가 역피봇 저점 {breakout_level:.4f} 하향 이탈 — BEARISH"
            ),
            "diagnostic": (
                f"VERTEX_DETECTION_V1 | {trigger_type} | 기준={breakout_level:.4f} "
                f"| 완료봉 종가={recent_closes[0]:.4f},{recent_closes[1]:.4f} "
                f"| 방향={breakout_direction} | 방향전환=Y"
            ),
        })
        return result

    new_pivots = [
        pivot for pivot in pivots
        if (_finite(pivot.get("timestamp"), 0.0) or 0.0) > saved_timestamp
    ]
    if not new_pivots:
        result.update({
            "ready": bool(saved_direction),
            "direction": saved_direction or "WAIT",
            "previous_direction": saved_direction or "WAIT",
            "latest_pivot_high": dict(saved_pivot),
            "previous_pivot_low": saved_pivot_low,
            "latest_pivot_low": dict(latest_low_pivot) if latest_low_pivot else None,
            "reason": "새 역피봇 미확정 — 마지막 방향 유지(구조 돌파 2봉 확인 대기)",
            "diagnostic": (
                f"VERTEX_DETECTION_V1 | 마지막 고점={_pivot_label(saved_pivot)} "
                f"| 방향={saved_direction or 'WAIT'} | 신규역피봇 대기"
            ),
        })
        apply_early_exit()
        return result

    # Process the earliest pending vertex; the runtime stores this baseline,
    # allowing the next minute to process the next vertex without skipping it.
    latest_pivot = new_pivots[0]
    previous_pivot = saved_pivot
    previous_price = _finite(previous_pivot.get("price"), None)
    latest_price = _finite(latest_pivot.get("price"), None)
    if previous_price is None or latest_price is None or previous_price <= 0:
        result["reason"] = "역피봇 고점 가격 데이터 오류"
        result["ready"] = bool(saved_direction)
        return result

    change = latest_price - previous_price
    change_pct = (latest_price / previous_price - 1.0) * 100.0
    if latest_price > previous_price:
        pattern = "HIGHER_VERTEX"
    elif latest_price < previous_price:
        pattern = "LOWER_VERTEX"
    else:
        pattern = "EQUAL_VERTEX"

    # A new inverse-pivot high is an observation, not an automatic reversal.
    # Once a direction is established, only the opposite two-completed-close
    # structure break above may reverse it: resistance for BEARISH -> BULLISH,
    # support for BULLISH -> BEARISH. This prevents a lower high from cancelling
    # a confirmed bullish resistance breakout while price remains above support.
    direction = saved_direction or (
        "BULLISH" if change > 0
        else "BEARISH" if change < 0 else "WAIT"
    )
    direction_changed = False
    if saved_direction == "BULLISH":
        reason = (
            "새 역피봇 고점 하락 관찰 — BULLISH 유지, 지지선 2봉 이탈 대기"
            if pattern == "LOWER_VERTEX"
            else "새 역피봇 고점 확인 — BULLISH 유지"
        )
    elif saved_direction == "BEARISH":
        reason = (
            "새 역피봇 고점 상승 관찰 — BEARISH 유지, 저항선 2봉 돌파 대기"
            if pattern == "HIGHER_VERTEX"
            else "새 역피봇 고점 확인 — BEARISH 유지"
        )
    else:
        reason = "저장된 방향 없음 — 역피봇 비교로 초기 방향 설정"

    # Startup bootstrap restores direction without replaying a historical trade.
    # The first new vertex in that direction may still create its first BUY.
    # Once the adapter records an accepted/adopted entry for this direction,
    # subsequent same-direction vertices are observer-only.
    entry_direction = (
        direction
        if direction in {"BULLISH", "BEARISH"}
        and saved_entry_direction != direction
        and not early_exit
        else ""
    )
    pivot_key = _pivot_key(previous_pivot, latest_pivot)
    result.update({
        "ready": direction in {"BULLISH", "BEARISH"},
        "direction": direction,
        "previous_direction": saved_direction or "WAIT",
        "structure_pattern": pattern,
        "previous_pivot_high": dict(previous_pivot),
        "latest_pivot_high": dict(latest_pivot),
        "previous_pivot_low": saved_pivot_low,
        "latest_pivot_low": dict(latest_low_pivot) if latest_low_pivot else None,
        "high_change": round(change, 8),
        "high_change_pct": round(change_pct, 6),
        "pivot_key": pivot_key,
        "new_vertex": True,
        "direction_changed": direction_changed,
        "entry_direction": entry_direction,
        "bullish_setup": bool(entry_direction == "BULLISH"),
        "bearish_setup": bool(entry_direction == "BEARISH"),
        "reason": reason,
        "diagnostic": (
            "VERTEX_DETECTION_V1 | "
            f"이전 역피봇={_pivot_label(previous_pivot)} → "
            f"새 역피봇={_pivot_label(latest_pivot)} "
            f"| 변화={change:+.4f} ({change_pct:+.4f}%) "
            f"| 방향={direction} "
            f"| 방향전환={'Y' if direction_changed else 'N'} "
            f"| 현재가={price:.4f}"
        ),
    })
    apply_early_exit()
    return result


def analyze_usa_vertex_detection(
    soxl_bars,
    *,
    soxl_price,
    source_key="",
    previous_direction="",
    previous_pivot_high=None,
    previous_pivot_low=None,
    last_entry_direction="",
    left_bars=LEFT_BARS,
    right_bars=RIGHT_BARS,
    min_reversal_pct=MIN_REVERSAL_PCT,
):
    """Build the shared platform-neutral trade signal from SOXL vertices."""
    vertex = analyze_vertex_detection(
        soxl_bars,
        soxl_price,
        previous_direction=previous_direction,
        previous_pivot_high=previous_pivot_high,
        previous_pivot_low=previous_pivot_low,
        last_entry_direction=last_entry_direction,
        left_bars=left_bars,
        right_bars=right_bars,
        min_reversal_pct=min_reversal_pct,
    )
    direction = str(vertex.get("direction") or "WAIT").upper()
    entry_direction = str(vertex.get("entry_direction") or "").upper()
    signal_key = str(vertex.get("pivot_key") or "") if entry_direction else ""

    def exit_spec(held_direction):
        opposite = "BEARISH" if held_direction == "BULLISH" else "BULLISH"
        early_exit = bool(
            vertex.get("pivot_early_exit_triggered")
            and str(vertex.get("pivot_early_exit_direction") or "").upper() == held_direction
        )
        reversal_exit = bool(vertex.get("direction_changed") and direction == opposite)
        triggered = early_exit or reversal_exit
        return {
            "triggered": triggered,
            "signal_direction": (
                held_direction if early_exit
                else entry_direction if reversal_exit else ""
            ),
            "signal_key": (
                str(vertex.get("pivot_early_exit_key") or "") if early_exit
                else signal_key if reversal_exit else ""
            ),
            "reason_code": (
                "PIVOT_EARLY_EXIT" if early_exit
                else "VERTEX_SUPPORT_BREAKDOWN"
                if reversal_exit and vertex.get("trigger_type") == "SUPPORT_BREAKDOWN"
                else "VERTEX_RESISTANCE_BREAKOUT"
                if reversal_exit and vertex.get("trigger_type") == "RESISTANCE_BREAKOUT"
                else ""
            ),
            "reason": (
                str(vertex.get("pivot_early_exit_reason") or "일반 피봇 ATR 이탈 — 보유 포지션 조기 청산")
                if early_exit
                else "확정 지지선 2개 완료봉 종가 하향 이탈"
                if reversal_exit and vertex.get("trigger_type") == "SUPPORT_BREAKDOWN"
                else "확정 저항선 2개 완료봉 종가 상향 돌파"
                if reversal_exit and vertex.get("trigger_type") == "RESISTANCE_BREAKOUT"
                else ""
            ),
        }

    previous = vertex.get("previous_pivot_high") or {}
    latest = vertex.get("latest_pivot_high") or {}
    strategy_reason = (
        f"SOXL {vertex.get('reason')}"
        if vertex.get("ready")
        else f"SOXL 역피봇 데이터 대기: {vertex.get('reason')}"
    )
    entry_reason = (
        "저항선 2개 완료봉 종가 상향 돌파 — SOXL BULLISH, SOXL 매수"
        if entry_direction == "BULLISH" and vertex.get("trigger_type") == "RESISTANCE_BREAKOUT"
        else "지지선 2개 완료봉 종가 하향 이탈 — SOXL BEARISH, SOXS 매수"
        if entry_direction == "BEARISH" and vertex.get("trigger_type") == "SUPPORT_BREAKDOWN"
        else "초기 방향 설정 — " + ("SOXL" if entry_direction == "BULLISH" else "SOXS") + " 매수"
        if entry_direction in {"BULLISH", "BEARISH"} else ""
    )
    trade_signal = make_strategy_signal(
        market="USA",
        strategy_id=STRATEGY_ID,
        source_key=source_key,
        status="READY" if vertex.get("ready") else "WAIT",
        entry={
            "direction": entry_direction,
            "ticker": "SOXL" if entry_direction == "BULLISH" else "SOXS",
            "signal_key": signal_key,
            "reason_code": (
                "VERTEX_RESISTANCE_BREAKOUT"
                if entry_direction == "BULLISH" and vertex.get("trigger_type") == "RESISTANCE_BREAKOUT"
                else "VERTEX_SUPPORT_BREAKDOWN"
                if entry_direction == "BEARISH" and vertex.get("trigger_type") == "SUPPORT_BREAKDOWN"
                else "VERTEX_INITIAL_DIRECTION"
                if entry_direction in {"BULLISH", "BEARISH"} else ""
            ),
            "reason": entry_reason,
        },
        exit_by_direction={
            "BULLISH": exit_spec("BULLISH"),
            "BEARISH": exit_spec("BEARISH"),
        },
        evidence={
            "summary": strategy_reason,
            "observations": [{
                "symbol": "SOXL",
                "structure": vertex.get("structure_pattern") or "UNCONFIRMED",
                "price": _finite(vertex.get("current_price")),
                "currency": "$",
                "previous_inverse_pivot_high": _finite(previous.get("price")),
                "latest_inverse_pivot_high": _finite(latest.get("price")),
            "latest_inverse_pivot_low": _finite((vertex.get("latest_pivot_low") or {}).get("price")),
            "breakout_confirmed": bool(vertex.get("breakout_confirmed")),
            "breakout_level": _finite(vertex.get("breakout_level")),
            }],
            "confirmation": str(vertex.get("diagnostic") or ""),
        },
        reason=strategy_reason,
    )
    return {
        "ready": bool(vertex.get("ready")),
        "market_direction": direction,
        "market_direction_reason": str(vertex.get("reason") or ""),
        "entry_direction": entry_direction,
        "exit_bullish_position": bool(
            (vertex.get("direction_changed") and direction == "BEARISH")
            or (vertex.get("pivot_early_exit_triggered") and vertex.get("pivot_early_exit_direction") == "BULLISH")
        ),
        "exit_bearish_position": bool(
            (vertex.get("direction_changed") and direction == "BULLISH")
            or (vertex.get("pivot_early_exit_triggered") and vertex.get("pivot_early_exit_direction") == "BEARISH")
        ),
        "setup_key": signal_key or str(vertex.get("pivot_key") or ""),
        "source_key": source_key,
        "vertex": vertex,
        "soxl": {
            "ready": bool(vertex.get("ready")),
            "structure_pattern": vertex.get("structure_pattern") or "UNCONFIRMED",
            "bullish_setup": bool(vertex.get("bullish_setup")),
            "bearish_setup": bool(vertex.get("bearish_setup")),
            "latest_hh": dict(latest) if direction == "BULLISH" and latest else None,
            "latest_lh": dict(latest) if direction == "BEARISH" and latest else None,
            "reason": str(vertex.get("reason") or ""),
            "diagnostic": str(vertex.get("diagnostic") or ""),
        },
        "reason": strategy_reason,
        "trade_signal": trade_signal,
    }


# Symmetric two-pivot structure strategy (V2).
STRATEGY_ID_V2 = "VERTEX_DETECTION_V2"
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


def analyze_vertex_detection_v2(
    candles, current_price, *, previous_direction="",
    previous_pivot_high=None, previous_pivot_low=None,
    last_entry_direction="", left_bars=LEFT_BARS, right_bars=RIGHT_BARS,
    min_reversal_pct=None, pivot_high_history=None, pivot_low_history=None,
):
    """Compare the latest two confirmed pivots accumulated across the current USA cycle.

    Both pivot types use the same strict 2-left/1-right local-extreme rule.
    Confirmed pivots are retained by timestamp across rolling candle windows and
    process restarts. Higher highs + higher lows => BULLISH; lower highs + lower
    lows => BEARISH. Mixed, equal, or insufficient structures => WAIT.
    """
    rows = _clean_bars(candles)
    left = max(1, int(_finite(left_bars, LEFT_BARS)))
    right = max(1, int(_finite(right_bars, RIGHT_BARS)))
    price = _finite(current_price)
    saved_direction = str(previous_direction or "").upper().strip()
    if saved_direction not in {"BULLISH", "BEARISH"}:
        saved_direction = ""
    saved_entry = str(last_entry_direction or "").upper().strip()
    detected_highs = confirmed_pivot_highs(rows, left_bars=left, right_bars=right)
    detected_lows = confirmed_pivot_lows(rows, left_bars=left, right_bars=right)
    highs = _merge_confirmed_pivot_history(pivot_high_history, detected_highs)
    lows = _merge_confirmed_pivot_history(pivot_low_history, detected_lows)
    high_pair = highs[-2:] if len(highs) >= 2 else []
    low_pair = lows[-2:] if len(lows) >= 2 else []

    # Preserve the independent ATR early-exit diagnostic from the prior engine.
    legacy = analyze_vertex_detection(
        rows, current_price, previous_direction=saved_direction,
        previous_pivot_high=previous_pivot_high,
        previous_pivot_low=previous_pivot_low,
        last_entry_direction=saved_entry, left_bars=left, right_bars=right,
    )
    result = dict(legacy)
    result.update({
        "algorithm": STRATEGY_ID_V2,
        "ready": False, "direction": "WAIT",
        "previous_direction": saved_direction or "WAIT",
        "structure_pattern": "UNCONFIRMED",
        "pivot_highs": highs, "pivot_lows": lows,
        "pivot_high_count": len(highs), "pivot_low_count": len(lows),
        "previous_pivot_high": high_pair[0] if high_pair else None,
        "latest_pivot_high": high_pair[-1] if high_pair else None,
        "previous_pivot_low": low_pair[0] if low_pair else None,
        "latest_pivot_low": low_pair[-1] if low_pair else None,
        "high_change": None, "low_change": None,
        "high_change_pct": None, "low_change_pct": None,
        "pivot_key": "", "new_vertex": False, "direction_changed": False,
        "bootstrap": not bool(saved_direction), "entry_direction": "",
        "bullish_setup": False, "bearish_setup": False,
        "breakout_confirmed": False, "breakout_level": None,
        "trigger_type": "TWO_PIVOT_STRUCTURE",
    })
    if price is None or price <= 0:
        result["reason"] = "SOXL 현재가 없음"
        result["diagnostic"] = "VERTEX_V2_WAIT price=N/A"
        return result
    if len(high_pair) < 2 or len(low_pair) < 2:
        result["reason"] = (
            f"피봇 부족 — 고점 {len(high_pair)}/2, 저점 {len(low_pair)}/2 "
            "(당일 누적 확정 피봇 기준)"
        )
        result["diagnostic"] = (
            f"VERTEX_V2_WAIT highs={len(high_pair)}/2 lows={len(low_pair)}/2"
        )
        return result

    high_delta = float(high_pair[1]["price"]) - float(high_pair[0]["price"])
    low_delta = float(low_pair[1]["price"]) - float(low_pair[0]["price"])
    high_pct = high_delta / float(high_pair[0]["price"]) * 100.0
    low_pct = low_delta / float(low_pair[0]["price"]) * 100.0
    if high_delta > 0 and low_delta > 0:
        direction, pattern = "BULLISH", "HH_HL"
    elif high_delta < 0 and low_delta < 0:
        direction, pattern = "BEARISH", "LH_LL"
    else:
        direction, pattern = "WAIT", "MIXED_STRUCTURE"
    key = (
        f"VERTEX_V2:{_pivot_identity(high_pair[0])}>{_pivot_identity(high_pair[1])}:"
        f"{_pivot_identity(low_pair[0])}>{_pivot_identity(low_pair[1])}"
    )
    prior_high = previous_pivot_high if isinstance(previous_pivot_high, dict) else {}
    prior_low = previous_pivot_low if isinstance(previous_pivot_low, dict) else {}
    new_vertex = bool(saved_direction) and (
        _pivot_identity(prior_high) != _pivot_identity(high_pair[-1])
        or _pivot_identity(prior_low) != _pivot_identity(low_pair[-1])
    )
    direction_changed = bool(
        saved_direction and direction in {"BULLISH", "BEARISH"}
        and direction != saved_direction
    )
    entry_direction = ""
    if direction in {"BULLISH", "BEARISH"}:
        if saved_direction and (direction_changed or saved_entry != direction):
            entry_direction = direction
    result.update({
        "ready": direction in {"BULLISH", "BEARISH"},
        "direction": direction,
        "previous_direction": saved_direction or "WAIT",
        "structure_pattern": pattern,
        "high_change": round(high_delta, 8),
        "low_change": round(low_delta, 8),
        "high_change_pct": round(high_pct, 6),
        "low_change_pct": round(low_pct, 6),
        "pivot_key": key,
        "new_vertex": new_vertex,
        "direction_changed": direction_changed,
        "entry_direction": entry_direction,
        "bullish_setup": entry_direction == "BULLISH",
        "bearish_setup": entry_direction == "BEARISH",
        "reason": (
            "최근 2개 피봇 고점 상승 + 역피봇 저점 상승 — BULLISH"
            if direction == "BULLISH" else
            "최근 2개 피봇 고점 하락 + 역피봇 저점 하락 — BEARISH"
            if direction == "BEARISH" else
            "고점·저점 피봇 방향 불일치 — WAIT"
        ),
        "diagnostic": (
            f"VERTEX_DETECTION_V2 | {pattern} | 고점 "
            f"{high_pair[0]['price']:.4f}→{high_pair[1]['price']:.4f} "
            f"({high_pct:+.3f}%) | 저점 "
            f"{low_pair[0]['price']:.4f}→{low_pair[1]['price']:.4f} "
            f"({low_pct:+.3f}%) | 방향={direction}"
        ),
    })
    if direction == "WAIT":
        result["entry_direction"] = ""
        result["bullish_setup"] = result["bearish_setup"] = False
    return result


def analyze_usa_vertex_detection_v2(
    soxl_bars, *, soxl_price, source_key="", previous_direction="",
    previous_pivot_high=None, previous_pivot_low=None,
    last_entry_direction="", left_bars=LEFT_BARS, right_bars=RIGHT_BARS,
    min_reversal_pct=None, pivot_high_history=None, pivot_low_history=None,
):
    """Create the USA trade signal from symmetric two-pivot structure V2."""
    vertex = analyze_vertex_detection_v2(
        soxl_bars, soxl_price, previous_direction=previous_direction,
        previous_pivot_high=previous_pivot_high,
        previous_pivot_low=previous_pivot_low,
        last_entry_direction=last_entry_direction,
        left_bars=left_bars, right_bars=right_bars,
        min_reversal_pct=min_reversal_pct,
        pivot_high_history=pivot_high_history,
        pivot_low_history=pivot_low_history,
    )
    direction = str(vertex.get("direction") or "WAIT").upper()
    entry_direction = str(vertex.get("entry_direction") or "").upper()
    signal_key = str(vertex.get("pivot_key") or "") if entry_direction else ""

    def exit_spec(held_direction):
        early = bool(
            vertex.get("pivot_early_exit_triggered")
            and str(vertex.get("pivot_early_exit_direction") or "").upper() == held_direction
        )
        reversal = bool(
            vertex.get("direction_changed")
            and direction == ("BEARISH" if held_direction == "BULLISH" else "BULLISH")
        )
        return {
            "triggered": early or reversal,
            "signal_direction": held_direction if early else entry_direction if reversal else "",
            "signal_key": str(vertex.get("pivot_early_exit_key") or "") if early else signal_key if reversal else "",
            "reason_code": "PIVOT_EARLY_EXIT" if early else "VERTEX_TWO_PIVOT_REVERSAL" if reversal else "",
            "reason": str(vertex.get("pivot_early_exit_reason") or "피봇 ATR 조기청산") if early else
                "HH/HL ↔ LH/LL 구조 반전" if reversal else "",
        }

    reason = f"SOXL {vertex.get('reason') or '2개 피봇 구조 대기'}"
    entry_reason = (
        "HH/HL 구조 확인 — SOXL 매수" if entry_direction == "BULLISH" else
        "LH/LL 구조 확인 — SOXS 매수" if entry_direction == "BEARISH" else ""
    )
    trade_signal = make_strategy_signal(
        market="USA", strategy_id=STRATEGY_ID_V2, source_key=source_key,
        status="READY" if vertex.get("ready") else "WAIT",
        entry={
            "direction": entry_direction,
            "ticker": "SOXL" if entry_direction == "BULLISH" else "SOXS",
            "signal_key": signal_key,
            "reason_code": "VERTEX_TWO_PIVOT_ENTRY" if entry_direction else "",
            "reason": entry_reason,
        },
        exit_by_direction={
            "BULLISH": exit_spec("BULLISH"),
            "BEARISH": exit_spec("BEARISH"),
        },
        evidence={
            "summary": reason,
            "observations": [{
                "symbol": "SOXL", "structure": vertex.get("structure_pattern"),
                "price": _finite(vertex.get("current_price")), "currency": "$",
                "previous_pivot_high": _finite((vertex.get("previous_pivot_high") or {}).get("price")),
                "latest_pivot_high": _finite((vertex.get("latest_pivot_high") or {}).get("price")),
                "previous_pivot_low": _finite((vertex.get("previous_pivot_low") or {}).get("price")),
                "latest_pivot_low": _finite((vertex.get("latest_pivot_low") or {}).get("price")),
            }],
            "confirmation": str(vertex.get("diagnostic") or ""),
        },
        reason=reason,
    )
    return {
        "ready": bool(vertex.get("ready")),
        "market_direction": direction,
        "market_direction_reason": str(vertex.get("reason") or ""),
        "entry_direction": entry_direction,
        "exit_bullish_position": bool(
            (vertex.get("direction_changed") and direction == "BEARISH")
            or (vertex.get("pivot_early_exit_triggered") and vertex.get("pivot_early_exit_direction") == "BULLISH")
        ),
        "exit_bearish_position": bool(
            (vertex.get("direction_changed") and direction == "BULLISH")
            or (vertex.get("pivot_early_exit_triggered") and vertex.get("pivot_early_exit_direction") == "BEARISH")
        ),
        "setup_key": signal_key or str(vertex.get("pivot_key") or ""),
        "source_key": source_key, "vertex": vertex,
        "soxl": {
            "ready": bool(vertex.get("ready")),
            "structure_pattern": vertex.get("structure_pattern") or "UNCONFIRMED",
            "bullish_setup": bool(vertex.get("bullish_setup")),
            "bearish_setup": bool(vertex.get("bearish_setup")),
            "latest_hh": vertex.get("latest_pivot_high") if direction == "BULLISH" else None,
            "latest_lh": vertex.get("latest_pivot_high") if direction == "BEARISH" else None,
            "reason": str(vertex.get("reason") or ""),
            "diagnostic": str(vertex.get("diagnostic") or ""),
        },
        "reason": reason, "trade_signal": trade_signal,
    }
