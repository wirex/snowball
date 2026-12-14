"""STEADY TREND REVERSAL V1 — official USA trend continuation/reversal signal engine.

The pure engine analyzes completed SOXL 1-minute candles and completed
5-minute trend context. It emits confirmed directional events; the market
runtime converts those events into the shared trade contract and protected
order adapter. This module itself never submits broker orders.
"""
from __future__ import annotations

from bisect import bisect_right
from copy import deepcopy
import math

from usa_rapid_move import evaluate_usa_rapid_move

ENGINE_ID = "STEADY_TREND_REVERSAL_V1"

# 5-minute steady-trend qualification.
TREND_FAST_EMA = 5
TREND_SLOW_EMA = 13
TREND_EFFICIENCY_LOOKBACK = 8
TREND_MIN_EFFICIENCY = 0.45

# 1-minute continuation entry.
ENTRY_EMA_PERIOD = 9
ENTRY_PULLBACK_LOOKBACK = 8
ENTRY_BREAKOUT_LOOKBACK = 3

# Rebound peak confirmation: two candles to the left, one completed candle right.
REVERSAL_LEFT_BARS = 2
REVERSAL_RIGHT_BARS = 1

# A lower-high reversal needs a later completed 1m close below the pullback low.
BEARISH_CONFIRMATION_MAX_BARS = 3


def _number(value, default=None):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


def _clean_candles(candles):
    selected = {}
    for raw in list(candles or []):
        if not isinstance(raw, dict):
            continue
        timestamp = _number(raw.get("timestamp"))
        open_price = _number(raw.get("open"))
        high = _number(raw.get("high"))
        low = _number(raw.get("low"))
        close = _number(raw.get("close"))
        if (
            timestamp is None or timestamp <= 0
            or open_price is None or high is None or low is None or close is None
            or min(open_price, high, low, close) <= 0
        ):
            continue
        if high < max(open_price, close) or low > min(open_price, close) or high < low:
            continue
        selected[int(timestamp)] = {
            "timestamp": float(int(timestamp)),
            "open": float(open_price),
            "high": float(high),
            "low": float(low),
            "close": float(close),
        }
    return [selected[key] for key in sorted(selected)]


def _ema(values, period):
    result = []
    alpha = 2.0 / (float(period) + 1.0)
    current = None
    for value in values:
        current = float(value) if current is None else alpha * float(value) + (1.0 - alpha) * current
        result.append(current)
    return result


def _efficiency_ratio(values, index, lookback):
    start = index - int(lookback)
    if start < 0:
        return None
    path = sum(abs(values[pos] - values[pos - 1]) for pos in range(start + 1, index + 1))
    if path <= 1e-12:
        return 0.0
    return abs(values[index] - values[start]) / path


def _aggregate_completed_5m(candles):
    """Aggregate only exact five-consecutive-minute groups; skip partial/gapped groups."""
    buckets = {}
    for candle in candles:
        stamp = int(candle["timestamp"])
        bucket = (stamp // 300) * 300
        buckets.setdefault(bucket, []).append(candle)

    result = []
    for bucket in sorted(buckets):
        rows = sorted(buckets[bucket], key=lambda item: item["timestamp"])
        if len(rows) != 5:
            continue
        expected = [bucket + offset * 60 for offset in range(5)]
        if [int(item["timestamp"]) for item in rows] != expected:
            continue
        result.append({
            "timestamp": float(expected[-1]),
            "open": rows[0]["open"],
            "high": max(item["high"] for item in rows),
            "low": min(item["low"] for item in rows),
            "close": rows[-1]["close"],
        })
    return result


def _completed_5m_trend_context(candles):
    """Return per-completed-5m-bar trend context without looking into forming bars."""
    five = _aggregate_completed_5m(candles)
    if not five:
        return [], []
    closes = [item["close"] for item in five]
    fast = _ema(closes, TREND_FAST_EMA)
    slow = _ema(closes, TREND_SLOW_EMA)
    context = []
    for index, bar in enumerate(five):
        efficiency = _efficiency_ratio(
            closes, index, TREND_EFFICIENCY_LOOKBACK
        )
        slope_up = index > 0 and fast[index] > fast[index - 1]
        qualified = bool(
            efficiency is not None
            and efficiency >= TREND_MIN_EFFICIENCY
            and fast[index] > slow[index]
            and slope_up
            and bar["close"] > fast[index]
        )
        context.append({
            "timestamp": bar["timestamp"],
            "qualified": qualified,
            "close": bar["close"],
            "ema_fast": fast[index],
            "ema_slow": slow[index],
            "efficiency_ratio": efficiency,
        })
    return five, context


def _last_green_candle(candles, before_index):
    for index in range(int(before_index) - 1, -1, -1):
        candle = candles[index]
        if candle["close"] > candle["open"]:
            return {
                "timestamp": candle["timestamp"],
                "high": candle["high"],
                "open": candle["open"],
                "close": candle["close"],
            }
    return None


def _candle_ref(candle):
    if not isinstance(candle, dict):
        return None
    timestamp = _number(candle.get("timestamp"))
    high = _number(candle.get("high"))
    open_price = _number(candle.get("open"))
    close = _number(candle.get("close"))
    if timestamp is None or high is None or high <= 0:
        return None
    return {
        "timestamp": float(timestamp),
        "high": float(high),
        "open": float(open_price) if open_price is not None else float(high),
        "close": float(close) if close is not None else float(high),
    }


def _rapid_up_move(candles, index):
    """Return the shared completed-bar rapid-up classification at index."""
    result = evaluate_usa_rapid_move(candles[:int(index) + 1])
    if (
        isinstance(result, dict)
        and result.get("ready")
        and result.get("confirmed")
        and result.get("direction") == "BULLISH"
    ):
        return result
    return None


def _pending_bearish_confirmation(raw):
    """Normalize a persisted lower-high candidate; reject incomplete state."""
    if not isinstance(raw, dict):
        return None
    created_timestamp = _number(raw.get("created_timestamp"))
    pivot_timestamp = _number(raw.get("pivot_timestamp"))
    pivot_high = _number(raw.get("pivot_high"))
    pullback_low = _number(raw.get("pullback_low"))
    reference_high = _number(raw.get("reference_high"))
    reference_candle = _candle_ref(raw.get("reference_candle"))
    rebound = raw.get("rebound_candle")
    if not isinstance(rebound, dict):
        return None
    rebound_values = {
        key: _number(rebound.get(key))
        for key in ("timestamp", "open", "high", "low", "close")
    }
    if (
        created_timestamp is None or pivot_timestamp is None
        or pivot_high is None or pullback_low is None or reference_high is None
        or min(created_timestamp, pivot_timestamp, pivot_high, pullback_low, reference_high) <= 0
        or reference_candle is None
        or any(value is None or value <= 0 for value in rebound_values.values())
    ):
        return None
    if (
        rebound_values["high"] < max(rebound_values["open"], rebound_values["close"])
        or rebound_values["low"] > min(rebound_values["open"], rebound_values["close"])
        or rebound_values["high"] < rebound_values["low"]
    ):
        return None
    return {
        "created_timestamp": float(created_timestamp),
        "pivot_timestamp": float(pivot_timestamp),
        "pivot_high": float(pivot_high),
        "pullback_low": float(pullback_low),
        "reference_high": float(reference_high),
        "reference_candle": reference_candle,
        "rebound_candle": {
            key: float(value) for key, value in rebound_values.items()
        },
    }


def _state(raw):
    value = deepcopy(raw) if isinstance(raw, dict) else {}
    value["engine_id"] = ENGINE_ID
    value["version"] = 2
    value["initialized"] = bool(value.get("initialized", False))
    value["last_processed_timestamp"] = _number(
        value.get("last_processed_timestamp"), 0.0
    ) or 0.0
    direction = str(value.get("direction") or "WAIT").upper().strip()
    value["direction"] = direction if direction in {"WAIT", "BULLISH", "BEARISH"} else "WAIT"
    value["peak_candle"] = _candle_ref(value.get("peak_candle"))
    value["reference_candle"] = _candle_ref(value.get("reference_candle"))
    value["last_green_candle"] = _candle_ref(value.get("last_green_candle"))
    value["pullback_seen_after_peak"] = bool(value.get("pullback_seen_after_peak"))
    value["last_signal_key"] = str(value.get("last_signal_key") or "")
    value["last_signal_timestamp"] = _number(value.get("last_signal_timestamp"), 0.0) or 0.0
    value["pending_bearish_confirmation"] = (
        _pending_bearish_confirmation(value.get("pending_bearish_confirmation"))
        if value["direction"] == "BULLISH" else None
    )
    return value


def _signal_event(direction, previous_direction, candle, reference, rebound=None):
    timestamp = int(candle["timestamp"])
    event_type = (
        "FAILED_REBOUND_LOWER_HIGH" if direction == "BEARISH"
        else "STEADY_UPTREND_PULLBACK_BREAKOUT"
    )
    reference_high = _number((reference or {}).get("high"))
    rebound_high = _number((rebound or {}).get("high"))
    signal_key = f"{ENGINE_ID}:{direction}:{timestamp}"
    if direction == "BULLISH":
        reason = (
            "완료 5분봉 꾸준한 상승 추세 + 1분봉 눌림 후 직전 3봉 고점 돌파 "
            "— SOXL 매수 후보"
        )
        entry_ticker, exit_ticker = "SOXL", "SOXS"
    else:
        reason = (
            "최고 상승봉 직전 상승봉의 고가를 반등 고점이 넘지 못함 "
            f"(기준 {reference_high:.4f}, 반등 {rebound_high:.4f}) "
            "— 상승 실패 확인, SOXL 매도·SOXS 매수 후보"
        )
        entry_ticker, exit_ticker = "SOXS", "SOXL"
    return {
        "engine_id": ENGINE_ID,
        "event_type": event_type,
        "direction": direction,
        "previous_direction": previous_direction,
        "timestamp": float(timestamp),
        "signal_key": signal_key,
        "entry_ticker": entry_ticker,
        "exit_ticker": exit_ticker,
        "reference_candle": dict(reference) if isinstance(reference, dict) else None,
        "rebound_candle": dict(rebound) if isinstance(rebound, dict) else None,
        "reason": reason,
    }


def analyze_steady_trend_reversal_v1(
    candles, *, state=None, source_key="", bootstrap=False
):
    """Analyze completed SOXL 1m candles and emit at most one official strategy event.

    Bootstrap mode stores the current bar watermark without replaying historical
    entry/reversal signals. A fresh post-bootstrap pullback is required before
    a bullish continuation entry. Subsequent calls process only newer candles.
    The caller is responsible for passing completed candles only.
    """
    bars = _clean_candles(candles)
    next_state = _state(state)
    if not bars:
        return {
            "engine_id": ENGINE_ID,
            "direction": next_state["direction"],
            "status": "DATA_WAIT",
            "event": None,
            "events": [],
            "state": next_state,
            "reason": "완료 1분봉 데이터 대기",
            "source_key": str(source_key or ""),
        }

    latest_timestamp = bars[-1]["timestamp"]
    if bootstrap or not next_state["initialized"]:
        next_state["initialized"] = True
        next_state["last_processed_timestamp"] = latest_timestamp
        next_state["direction"] = "WAIT"
        # Treat the latest warm-up candle as the prior signal watermark so
        # pre-bootstrap pullbacks cannot be reused for a fresh live entry.
        next_state["last_signal_timestamp"] = latest_timestamp
        next_state["peak_candle"] = None
        next_state["reference_candle"] = None
        next_state["pullback_seen_after_peak"] = False
        next_state["pending_bearish_confirmation"] = None
        next_state["last_green_candle"] = _last_green_candle(bars, len(bars))
        return {
            "engine_id": ENGINE_ID,
            "direction": "WAIT",
            "status": "INITIALIZING",
            "event": None,
            "events": [],
            "state": next_state,
            "reason": "STR V1 초기화 — 과거 신호 재생 없이 다음 완료 1분봉부터 관찰",
            "source_key": str(source_key or ""),
            "completed_1m_timestamp": latest_timestamp,
        }

    last_timestamp = float(next_state["last_processed_timestamp"])
    new_indices = [
        index for index, bar in enumerate(bars)
        if bar["timestamp"] > last_timestamp
    ]
    if not new_indices:
        return {
            "engine_id": ENGINE_ID,
            "direction": next_state["direction"],
            "status": "DUPLICATE_BAR",
            "event": None,
            "events": [],
            "state": next_state,
            "reason": "새 완료 1분봉 없음",
            "source_key": str(source_key or ""),
            "completed_1m_timestamp": latest_timestamp,
        }

    five_bars, trend_context = _completed_5m_trend_context(bars)
    five_timestamps = [item["timestamp"] for item in trend_context]
    trend_closes = [item["close"] for item in trend_context]
    one_closes = [item["close"] for item in bars]
    one_highs = [item["high"] for item in bars]
    ema_fast_1m = _ema(one_closes, ENTRY_EMA_PERIOD)

    previous_direction = next_state["direction"]
    events = []
    last_trend_context = None
    processed_timestamp = last_timestamp
    bearish_guard_reason = ""

    for index in new_indices:
        candle = bars[index]
        bar_event = None
        stamp = candle["timestamp"]
        processed_timestamp = stamp
        trend_position = bisect_right(five_timestamps, stamp) - 1
        trend = trend_context[trend_position] if trend_position >= 0 else None
        trend_ok = bool(trend and trend["qualified"])
        last_trend_context = trend

        # A continuation entry is allowed only after a recent pullback, then a
        # completed green candle must close above the prior three-bar high.
        if next_state["direction"] != "BULLISH" and trend_ok and index >= ENTRY_BREAKOUT_LOOKBACK:
            pullback_start = max(0, index - ENTRY_PULLBACK_LOOKBACK)
            last_signal_timestamp = _number(
                next_state.get("last_signal_timestamp"), 0.0
            ) or 0.0
            signal_bar_position = (
                bisect_right(
                    [item["timestamp"] for item in bars],
                    last_signal_timestamp,
                )
                if last_signal_timestamp > 0.0 else 0
            )
            # Do not reuse a pullback that occurred before the previous
            # direction change. Require three completed bars after that
            # signal, then a fresh pullback before the next breakout.
            pullback_start = max(pullback_start, signal_bar_position)
            enough_post_signal_bars = (
                last_signal_timestamp <= 0.0
                or index - signal_bar_position >= ENTRY_BREAKOUT_LOOKBACK
            )
            pulled_back = enough_post_signal_bars and any(
                bars[pos]["low"] <= ema_fast_1m[pos]
                or bars[pos]["close"] < ema_fast_1m[pos]
                for pos in range(pullback_start, index)
            )
            prior_high = max(one_highs[index - ENTRY_BREAKOUT_LOOKBACK:index])
            continuation_breakout = (
                pulled_back
                and candle["close"] > candle["open"]
                and candle["close"] > ema_fast_1m[index]
                and candle["close"] > prior_high
            )
            if continuation_breakout:
                previous_direction = next_state["direction"]
                reference = next_state.get("last_green_candle")
                bar_event = _signal_event(
                    "BULLISH", previous_direction, candle, reference
                )
                events.append(bar_event)
                next_state["direction"] = "BULLISH"
                next_state["peak_candle"] = {
                    "timestamp": candle["timestamp"],
                    "high": candle["high"],
                    "open": candle["open"],
                    "close": candle["close"],
                }
                next_state["reference_candle"] = _candle_ref(reference)
                next_state["pullback_seen_after_peak"] = False
                next_state["pending_bearish_confirmation"] = None
                next_state["last_signal_key"] = bar_event["signal_key"]
                next_state["last_signal_timestamp"] = stamp


        if next_state["direction"] == "BULLISH":
            pending = next_state.get("pending_bearish_confirmation")
            pending_checked = isinstance(pending, dict)
            pending_active = False

            # A lower-high pivot does not reverse direction by itself. Require
            # a later completed red 1m close below the post-peak pullback low.
            if pending_checked:
                age_seconds = stamp - pending["created_timestamp"]
                peak = next_state.get("peak_candle")
                new_peak = bool(
                    isinstance(peak, dict)
                    and candle["high"] > peak["high"]
                )
                rapid_up = _rapid_up_move(bars, index)
                if age_seconds <= 0:
                    pending_active = True
                elif age_seconds > BEARISH_CONFIRMATION_MAX_BARS * 60:
                    next_state["pending_bearish_confirmation"] = None
                    bearish_guard_reason = (
                        f"{BEARISH_CONFIRMATION_MAX_BARS}개 완료 1분봉 안에 "
                        "반등 저점 하향 이탈이 없어 BEARISH 후보 취소"
                    )
                elif new_peak:
                    next_state["pending_bearish_confirmation"] = None
                    bearish_guard_reason = (
                        "반등 대기 중 기존 고점을 다시 돌파 — BEARISH 후보 취소"
                    )
                elif rapid_up:
                    next_state["pending_bearish_confirmation"] = None
                    bearish_guard_reason = (
                        f"{rapid_up.get('reason', 'SOXL 급등 감지')} "
                        "— 급등 중 BEARISH 후보 취소"
                    )
                elif (
                    candle["close"] < pending["pullback_low"]
                    and candle["close"] < candle["open"]
                ):
                    previous_direction = next_state["direction"]
                    bar_event = _signal_event(
                        "BEARISH",
                        previous_direction,
                        candle,
                        pending["reference_candle"],
                        rebound=pending["rebound_candle"],
                    )
                    bar_event["reason"] += (
                        f" — 완료 1분봉 종가 {candle['close']:.4f}가 "
                        f"반등 저점 {pending['pullback_low']:.4f} 하회 확인"
                    )
                    bar_event["bearish_confirmation"] = {
                        "pullback_low": pending["pullback_low"],
                        "confirmation_close": candle["close"],
                        "confirmation_timestamp": stamp,
                        "pivot_high": pending["pivot_high"],
                        "reference_high": pending["reference_high"],
                    }
                    events.append(bar_event)
                    next_state["direction"] = "BEARISH"
                    next_state["peak_candle"] = None
                    next_state["reference_candle"] = None
                    next_state["pullback_seen_after_peak"] = False
                    next_state["pending_bearish_confirmation"] = None
                    next_state["last_signal_key"] = bar_event["signal_key"]
                    next_state["last_signal_timestamp"] = stamp
                elif age_seconds >= BEARISH_CONFIRMATION_MAX_BARS * 60:
                    next_state["pending_bearish_confirmation"] = None
                    bearish_guard_reason = (
                        f"{BEARISH_CONFIRMATION_MAX_BARS}개 완료 1분봉 안에 "
                        "반등 저점 하향 이탈이 없어 BEARISH 후보 취소"
                    )
                else:
                    pending_active = True

            if next_state["direction"] == "BULLISH" and not pending_active:
                peak = next_state.get("peak_candle")
                if (
                    candle["close"] > candle["open"]
                    and isinstance(peak, dict)
                    and candle["high"] > peak["high"]
                ):
                    # A fresh higher high invalidates any previous lower-high idea.
                    previous_green = next_state.get("last_green_candle")
                    next_state["reference_candle"] = _candle_ref(previous_green)
                    next_state["peak_candle"] = {
                        "timestamp": candle["timestamp"],
                        "high": candle["high"],
                        "open": candle["open"],
                        "close": candle["close"],
                    }
                    next_state["pullback_seen_after_peak"] = False
                    peak = next_state["peak_candle"]

                # Confirm a rebound pivot only after one completed right-hand
                # candle makes a lower high. This arms a candidate; it does
                # not emit BEARISH until a later support breakdown.
                candidate_index = index - REVERSAL_RIGHT_BARS
                if (
                    not pending_checked
                    and bar_event is None
                    and isinstance(peak, dict)
                    and isinstance(next_state.get("reference_candle"), dict)
                    and next_state["pullback_seen_after_peak"]
                    and candidate_index >= REVERSAL_LEFT_BARS
                ):
                    candidate = bars[candidate_index]
                    left = bars[candidate_index - REVERSAL_LEFT_BARS:candidate_index]
                    right = bars[candidate_index + 1:index + 1]
                    is_rebound_pivot = (
                        candidate["timestamp"] > peak["timestamp"]
                        and len(left) == REVERSAL_LEFT_BARS
                        and len(right) == REVERSAL_RIGHT_BARS
                        and candidate["high"] > max(item["high"] for item in left)
                        and candidate["high"] > max(item["high"] for item in right)
                    )
                    reference = next_state["reference_candle"]
                    reference_high = reference["high"]
                    if is_rebound_pivot and candidate["high"] <= reference_high:
                        rapid_up = _rapid_up_move(bars, index)
                        if rapid_up:
                            bearish_guard_reason = (
                                f"{rapid_up.get('reason', 'SOXL 급등 감지')} "
                                "— 급등 중 BEARISH 후보 보류"
                            )
                        else:
                            timestamps = [item["timestamp"] for item in bars]
                            peak_position = bisect_right(
                                timestamps, peak["timestamp"]
                            ) - 1
                            pullback_bars = (
                                bars[peak_position + 1:candidate_index + 1]
                                if peak_position >= 0 else []
                            )
                            if pullback_bars:
                                pullback_low = min(
                                    item["low"] for item in pullback_bars
                                )
                                next_state["pending_bearish_confirmation"] = {
                                    "created_timestamp": stamp,
                                    "pivot_timestamp": candidate["timestamp"],
                                    "pivot_high": candidate["high"],
                                    "pullback_low": pullback_low,
                                    "reference_high": reference_high,
                                    "reference_candle": dict(reference),
                                    "rebound_candle": dict(candidate),
                                }
                                pending_active = True
                                bearish_guard_reason = (
                                    "낮은 반등 고점 감지 — "
                                    f"반등 저점 {pullback_low:.4f} 아래 "
                                    "완료 1분봉 종가 확인 대기"
                                )

            if (
                next_state["direction"] == "BULLISH"
                and not pending_active
                and isinstance(next_state.get("peak_candle"), dict)
                and candle["timestamp"] > next_state["peak_candle"]["timestamp"]
                and ema_fast_1m[index] is not None
                and candle["close"] < ema_fast_1m[index]
            ):
                next_state["pullback_seen_after_peak"] = True

        if candle["close"] > candle["open"]:
            next_state["last_green_candle"] = {
                "timestamp": candle["timestamp"],
                "high": candle["high"],
                "open": candle["open"],
                "close": candle["close"],
            }

    next_state["last_processed_timestamp"] = processed_timestamp
    event = events[-1] if events else None
    status = "SIGNAL" if events else (
        "BULLISH" if next_state["direction"] == "BULLISH"
        else "BEARISH" if next_state["direction"] == "BEARISH"
        else "WAIT"
    )
    if event:
        reason = event["reason"]
    elif next_state["direction"] == "BULLISH" and isinstance(next_state.get("pending_bearish_confirmation"), dict):
        pending = next_state["pending_bearish_confirmation"]
        reason = (
            "낮은 반등 고점 감지 — "
            f"반등 저점 {pending['pullback_low']:.4f} 아래 "
            "완료 1분봉 종가 확인 대기"
        )
    elif bearish_guard_reason:
        reason = bearish_guard_reason
    elif next_state["direction"] == "BULLISH":
        reason = "꾸준한 상승 방향 유지 — 직전 최고 상승봉 기준선과 반등 구조 감시"
    elif next_state["direction"] == "BEARISH":
        reason = "상승 실패 확인 — 다음 꾸준한 상승 추세 진입 대기"
    elif last_trend_context and last_trend_context["qualified"]:
        reason = "5분 꾸준한 상승 확인 — 1분봉 눌림 후 직전 3봉 고점 돌파 대기"
    else:
        efficiency = (
            last_trend_context.get("efficiency_ratio")
            if isinstance(last_trend_context, dict) else None
        )
        efficiency_text = (
            f"{efficiency:.2f}" if efficiency is not None else "N/A"
        )
        reason = (
            "등락/횡보 구간 — 5분 추세 필터 미충족, 신규 진입 보류 "
            f"(최근 효율비={efficiency_text}, 기준={TREND_MIN_EFFICIENCY:.2f})"
        )

    return {
        "engine_id": ENGINE_ID,
        "direction": next_state["direction"],
        "status": status,
        "event": event,
        "events": events,
        "state": next_state,
        "reason": reason,
        "source_key": str(source_key or ""),
        "completed_1m_timestamp": latest_timestamp,
        "completed_5m_count": len(five_bars),
        "bearish_confirmation_pending": isinstance(
            next_state.get("pending_bearish_confirmation"), dict
        ),
        "trend_context": dict(last_trend_context) if last_trend_context else None,
        "reference_candle": (
            dict(next_state["reference_candle"])
            if isinstance(next_state.get("reference_candle"), dict) else None
        ),
        "peak_candle": (
            dict(next_state["peak_candle"])
            if isinstance(next_state.get("peak_candle"), dict) else None
        ),
    }


__all__ = [
    "ENGINE_ID",
    "TREND_FAST_EMA",
    "TREND_SLOW_EMA",
    "TREND_EFFICIENCY_LOOKBACK",
    "TREND_MIN_EFFICIENCY",
    "ENTRY_EMA_PERIOD",
    "ENTRY_PULLBACK_LOOKBACK",
    "ENTRY_BREAKOUT_LOOKBACK",
    "REVERSAL_LEFT_BARS",
    "REVERSAL_RIGHT_BARS",
    "analyze_steady_trend_reversal_v1",
]
