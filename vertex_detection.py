"""SOXL Vertex Detection helpers.

V3 uses completed SOXL 1-minute candles only. Inverse pivots are confirmed
with a four-candle left side (candidate included), at least three completed
right-side candles, and the existing 0.3% close-reversal filter. Legacy V1
helpers remain inactive compatibility code; V3 is the live USA authority.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from trade_signal_contract import make_strategy_signal


LEFT_BARS = 2
RIGHT_BARS = 1
MIN_BARS = 6
MIN_REVERSAL_PCT = 0.3
MIN_VERTEX_INTERVAL_SEC = 5 * 60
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


def confirmed_pivot_lows(
    candles, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS,
    min_reversal_pct=None,
):
    """Find legacy standard lows, or mirrored ZigZag lows when a reversal is set."""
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

# Vertex Detection V3: rolling 7-completed-1m-bar pivot confirmation.
STRATEGY_ID_V3 = "VERTEX_DETECTION_V3"
V3_LEFT_SIDE_BARS = 4  # includes the candidate candle itself
V3_RIGHT_SIDE_BARS = 3
V3_LEFT_COMPARISON_BARS = V3_LEFT_SIDE_BARS - 1
V3_CONFIRMATION_WINDOW = V3_LEFT_SIDE_BARS + V3_RIGHT_SIDE_BARS
V3_MIN_DIRECTION_CHANGE_PCT = 0.30


def analyze_vertex_detection_v3(
    candles, current_price, *, previous_direction="", previous_pivot_high=None,
    previous_pivot_low=None, last_entry_direction="", pivot_high_history=None,
    pivot_low_history=None,
):
    """Use completed inverse-high and standard-low pivot pairs for V3 direction.

    Both structures require a 0.30% minimum difference between the compared
    confirmed pivots before they can set or reverse direction. Smaller moves
    are retained as observations and do not change the current direction.
    Each pivot still uses the 4-left-including-candidate / 3-right window.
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

    result = {
        "algorithm": STRATEGY_ID_V3, "timeframe": "1M_4L_3R",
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
        "minimum_direction_change_pct": V3_MIN_DIRECTION_CHANGE_PCT,
        "reason": "",
        "diagnostic": "",
    }
    if len(rows) < V3_CONFIRMATION_WINDOW:
        result["reason"] = (
            f"완료 1분봉 부족({len(rows)}/{V3_CONFIRMATION_WINDOW}) "
            "| 역피봇 고점·정피봇 저점 모두 좌측 4개(후보 포함)+우측 3개 완료 필요"
        )
        result["diagnostic"] = (
            f"VERTEX_V3_WAIT bars={len(rows)}/{V3_CONFIRMATION_WINDOW} "
            "left=4(including_candidate) right=3"
        )
        return result
    if price is None or price <= 0:
        result["reason"] = "SOXL 현재가 없음"
        result["diagnostic"] = "VERTEX_V3_WAIT price=N/A"
        return result

    detected_highs = confirmed_inverse_pivot_highs(
        rows, left_bars=V3_LEFT_COMPARISON_BARS,
        right_bars=V3_RIGHT_SIDE_BARS, min_reversal_pct=MIN_REVERSAL_PCT,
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
        "inverse_pivot_confirmation_pct": MIN_REVERSAL_PCT,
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
        if latest_price > previous_price and change_pct >= V3_MIN_DIRECTION_CHANGE_PCT - 1e-9:
            high_event = {
                **event, "direction": "BULLISH",
                "trigger_type": "HIGHER_INVERSE_PIVOT",
                "structure_pattern": "HIGHER_INVERSE_PIVOT",
                "reason": (
                    f"새 역피봇 고점 {latest_price:.4f}이 이전 {previous_price:.4f}보다 "
                    f"{change_pct:+.4f}% 상승 — 최소 {V3_MIN_DIRECTION_CHANGE_PCT:.2f}% 충족 — BULLISH"
                ),
            }
        elif latest_price > previous_price:
            high_observation = {
                **event,
                "trigger_type": "HIGHER_INVERSE_PIVOT_BELOW_MIN_CHANGE",
                "structure_pattern": "HIGHER_INVERSE_PIVOT_OBSERVATION",
                "reason": (
                    f"새 역피봇 고점 상승 {change_pct:+.4f}% — "
                    f"최소 변화폭 {V3_MIN_DIRECTION_CHANGE_PCT:.2f}% 미만, 기존 방향 유지"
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
        if latest_price > previous_price and change_pct >= V3_MIN_DIRECTION_CHANGE_PCT - 1e-9:
            high_event = {
                **event, "direction": "BULLISH",
                "trigger_type": "BOOTSTRAP_HIGHER_INVERSE_PIVOT",
                "structure_pattern": "HIGHER_INVERSE_PIVOT",
                "reason": (
                    f"초기 역피봇 고점 {change_pct:+.4f}% 상승 — "
                    f"최소 {V3_MIN_DIRECTION_CHANGE_PCT:.2f}% 충족, BULLISH 기준 방향 설정"
                ),
            }
        elif latest_price > previous_price:
            high_observation = {
                **event,
                "trigger_type": "HIGHER_INVERSE_PIVOT_BELOW_MIN_CHANGE",
                "structure_pattern": "HIGHER_INVERSE_PIVOT_OBSERVATION",
                "reason": (
                    f"초기 역피봇 고점 상승 {change_pct:+.4f}% — "
                    f"최소 변화폭 {V3_MIN_DIRECTION_CHANGE_PCT:.2f}% 미만, 방향 기준 설정 대기"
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
        if latest_price < previous_price and abs(change_pct) >= V3_MIN_DIRECTION_CHANGE_PCT - 1e-9:
            low_event = {
                **event, "direction": "BEARISH",
                "trigger_type": "LOWER_STANDARD_PIVOT_LOW",
                "structure_pattern": "LOWER_STANDARD_PIVOT_LOW",
                "reason": (
                    f"새 정피봇 저점 {latest_price:.4f}이 이전 {previous_price:.4f}보다 "
                    f"{abs(change_pct):.4f}% 하락 — 최소 {V3_MIN_DIRECTION_CHANGE_PCT:.2f}% 충족 — BEARISH"
                ),
            }
        elif latest_price < previous_price:
            low_observation = {
                **event,
                "trigger_type": "LOWER_STANDARD_PIVOT_LOW_BELOW_MIN_CHANGE",
                "structure_pattern": "LOWER_STANDARD_PIVOT_LOW_OBSERVATION",
                "reason": (
                    f"새 정피봇 저점 하락 {abs(change_pct):.4f}% — "
                    f"최소 변화폭 {V3_MIN_DIRECTION_CHANGE_PCT:.2f}% 미만, 기존 방향 유지"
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
        if latest_price < previous_price and abs(change_pct) >= V3_MIN_DIRECTION_CHANGE_PCT - 1e-9:
            low_event = {
                **event, "direction": "BEARISH",
                "trigger_type": "BOOTSTRAP_LOWER_STANDARD_PIVOT_LOW",
                "structure_pattern": "LOWER_STANDARD_PIVOT_LOW",
                "reason": (
                    f"초기 정피봇 저점 {previous_price:.4f} → {latest_price:.4f} "
                    f"{abs(change_pct):.4f}% 하락 — 최소 {V3_MIN_DIRECTION_CHANGE_PCT:.2f}% "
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
                    f"최소 변화폭 {V3_MIN_DIRECTION_CHANGE_PCT:.2f}% 미만, 방향 기준 설정 대기"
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
        f"VERTEX_DETECTION_V3 | 1M 7-bar pivots (left=4 incl. candidate, right=3) "
        f"| inverse_high={high_previous_text}->{high_latest_text} "
        f"| standard_low={low_previous_text}->{low_latest_text} "
        f"| min_direction_change={V3_MIN_DIRECTION_CHANGE_PCT:.2f}% "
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

