"""KOR/USA completed 3m BOS-only direction; EMA12/EMA26 and ETF remain diagnostic-only."""
from __future__ import annotations

from math import isfinite

VERSION = "1.01.03"
# 1.01.03: Remove disconnected legacy score and strategy modules; preserve BOS direction and execution safeguards.
STRATEGY_ID = "USA_BOS_3M_ONLY_V1"
KOR_STRATEGY_ID = "KOR_BOS_3M_ONLY_V1"

# KOR completed KODEX 200 and USA completed SOXL 3m BOS determine direction; EMA12/EMA26 stays diagnostic-only.
TREND_TIMEFRAME_MINUTES = 3
TREND_FAST_EMA_PERIOD = 12
TREND_SLOW_EMA_PERIOD = 26
TREND_SLOPE_LOOKBACK_BARS = 3
TREND_CONFIRMATION_BARS = 2
TREND_MIN_EMA_SPREAD_PCT = 0.10
TREND_MIN_SLOW_EMA_SLOPE_PCT = 0.05
ETF_SCORE_DIRECTION_THRESHOLD = 10.0
ETF_CHANGE_CONFIRMATION_WINDOW = 3
ETF_MIN_DIRECTIONAL_CHANGES = 1
TREND_MAX_BAR_AGE_SECONDS = 360.0
TREND_MIN_SIGNAL_BARS = TREND_SLOPE_LOOKBACK_BARS + TREND_CONFIRMATION_BARS


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if isfinite(result) else None



def _completed_3m_bars(rows, now_ts):
    """Aggregate only three consecutive, completed 1m bars from one source/session."""
    minute_bars = _completed_1m_bars(rows, now_ts)
    grouped = {}
    for bar in minute_bars:
        stamp = _number(bar.get("timestamp"))
        if stamp is None:
            continue
        minute_start = int(stamp // 60.0) * 60
        bucket_start = (minute_start // 180) * 180
        offset = int(round((minute_start - bucket_start) / 60.0))
        if offset not in (0, 1, 2) or abs(stamp - minute_start) > 2.0:
            continue
        grouped.setdefault(bucket_start, {})[offset] = bar

    completed = []
    for bucket_start in sorted(grouped):
        if now_ts > 0 and bucket_start + 180.0 > now_ts:
            continue
        members = grouped[bucket_start]
        if set(members) != {0, 1, 2}:
            continue
        ordered = [members[index] for index in (0, 1, 2)]
        continuity_fields = ("_source_exchange", "_source_session", "_cycle_key")
        received_times = [
            _number(row.get("_fetched_at"))
            for row in ordered
            if _number(row.get("_fetched_at")) is not None
        ]
        if any(
            len({str(row.get(field) or "") for row in ordered}) > 1
            for field in continuity_fields
        ):
            continue
        completed.append({
            "timestamp": float(bucket_start),
            "open": float(ordered[0]["open"]),
            "high": max(float(row["high"]) for row in ordered),
            "low": min(float(row["low"]) for row in ordered),
            "close": float(ordered[-1]["close"]),
            "volume": sum(float(row.get("volume") or 0.0) for row in ordered),
            "_source_exchange": str(ordered[0].get("_source_exchange") or ""),
            "_source_session": str(ordered[0].get("_source_session") or ""),
            "_cycle_key": str(ordered[0].get("_cycle_key") or ""),
            "_fetched_at": max(received_times) if received_times else None,
        })
    return completed[-240:]


def _ema_series(values, period):
    """Keep the SMA seed when mature; seed from first available close during warmup."""
    if not values:
        return []
    result = [None] * len(values)
    alpha = 2.0 / (float(period) + 1.0)
    if len(values) >= period:
        seed_index = period - 1
        result[seed_index] = sum(values[:period]) / period
        start_index = period
    else:
        # A short sample is still usable. This is an EMA estimate, not a
        # reason to suppress every signal until a full 26-bar warmup completes.
        seed_index = 0
        result[seed_index] = float(values[0])
        start_index = 1
    for index in range(start_index, len(values)):
        result[index] = (
            float(values[index]) * alpha
            + result[index - 1] * (1.0 - alpha)
        )
    return result



def _trend_snapshot(bars, now_ts):
    """Describe completed 3m EMA12/26 as diagnostics; never determine official direction."""
    count = len(bars)
    if count < TREND_MIN_SIGNAL_BARS:
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": f"3분봉 EMA 공식방향 데이터 부족({count}/{TREND_MIN_SIGNAL_BARS})",
            "diagnostics": {
                "completed_3m_bars": count,
                "trend_direction": "WAIT",
                "trend_timeframe": "3m",
                "trend_fast_ema_period": TREND_FAST_EMA_PERIOD,
                "trend_slow_ema_period": TREND_SLOW_EMA_PERIOD,
                "trend_confirmation_bars": TREND_CONFIRMATION_BARS,
                "trend_ema_warmup_status": "INSUFFICIENT",
                "trend_ema_warmup_bars": count,
            },
        }

    latest = bars[-1]
    source_bar_age_sec = (
        max(0.0, now_ts - (latest["timestamp"] + 180.0))
        if now_ts > 0 else 0.0
    )
    received_at = _number(latest.get("_fetched_at"))
    if received_at is not None and now_ts > 0:
        # The KIS response can contain a valid current price while its
        # exchange-local candle clock is offset or mislabeled. Freshness is
        # therefore measured from the successful response receipt, not that
        # source clock. Source timestamps still define candle order/buckets.
        age_sec = max(0.0, now_ts - received_at)
        freshness_basis = "KIS_RESPONSE_RECEIVED_AT"
    else:
        # Compatibility for historical/test rows without a receipt timestamp.
        age_sec = source_bar_age_sec
        freshness_basis = "SOURCE_BAR_TIMESTAMP_LEGACY"
    if age_sec > TREND_MAX_BAR_AGE_SECONDS:
        delay_label = (
            "KIS 수신 데이터 지연"
            if freshness_basis == "KIS_RESPONSE_RECEIVED_AT"
            else "완료 3분봉 EMA 데이터 지연"
        )
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": f"{delay_label}({age_sec:.0f}초)",
            "diagnostics": {
                "completed_3m_bars": count,
                "trend_direction": "WAIT",
                "trend_timeframe": "3m",
                "trend_bar_age_sec": age_sec,
                "trend_data_received_age_sec": (
                    age_sec if freshness_basis == "KIS_RESPONSE_RECEIVED_AT" else None
                ),
                "trend_source_timestamp_age_sec": source_bar_age_sec,
                "trend_freshness_basis": freshness_basis,
                "trend_ema_warmup_status": (
                    "MATURE" if count >= TREND_SLOW_EMA_PERIOD else "PARTIAL"
                ),
            },
        }

    recent = bars[-(TREND_SLOPE_LOOKBACK_BARS + 1):]
    if any(
        recent[index]["timestamp"] - recent[index - 1]["timestamp"] > 360.0
        for index in range(1, len(recent))
    ):
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": "최근 완료 3분봉에 큰 데이터 공백 — EMA 방향 대기",
            "diagnostics": {
                "completed_3m_bars": count,
                "trend_direction": "WAIT",
                "trend_timeframe": "3m",
                "trend_bar_age_sec": age_sec,
                "trend_data_received_age_sec": (
                    age_sec if freshness_basis == "KIS_RESPONSE_RECEIVED_AT" else None
                ),
                "trend_source_timestamp_age_sec": source_bar_age_sec,
                "trend_freshness_basis": freshness_basis,
                "trend_ema_warmup_status": (
                    "MATURE" if count >= TREND_SLOW_EMA_PERIOD else "PARTIAL"
                ),
            },
        }

    closes = [row["close"] for row in bars]

    def _ema_state(end_index):
        sample = closes[:end_index + 1]
        fast_values = _ema_series(sample, TREND_FAST_EMA_PERIOD)
        slow_values = _ema_series(sample, TREND_SLOW_EMA_PERIOD)
        slope_index = end_index - TREND_SLOPE_LOOKBACK_BARS
        ema_fast_value = fast_values[end_index]
        ema_slow_value = slow_values[end_index]
        prior_slow_value = slow_values[slope_index]
        if any(
            value is None or value <= 0
            for value in (ema_fast_value, ema_slow_value, prior_slow_value)
        ):
            return None
        spread_value = (ema_fast_value / ema_slow_value - 1.0) * 100.0
        slope_value = (ema_slow_value / prior_slow_value - 1.0) * 100.0
        close_value = float(sample[-1])
        candidate = "WAIT"
        if (
            close_value > ema_fast_value
            and ema_fast_value > ema_slow_value
            and spread_value >= TREND_MIN_EMA_SPREAD_PCT
            and slope_value >= TREND_MIN_SLOW_EMA_SLOPE_PCT
        ):
            candidate = "BULLISH"
        elif (
            close_value < ema_fast_value
            and ema_fast_value < ema_slow_value
            and spread_value <= -TREND_MIN_EMA_SPREAD_PCT
            and slope_value <= -TREND_MIN_SLOW_EMA_SLOPE_PCT
        ):
            candidate = "BEARISH"
        return {
            "direction": candidate,
            "fast": ema_fast_value,
            "slow": ema_slow_value,
            "spread": spread_value,
            "slope": slope_value,
            "close": close_value,
        }

    last_index = len(closes) - 1
    latest_state = _ema_state(last_index)
    if latest_state is None:
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": "3분봉 EMA 계산 자료 부족",
            "diagnostics": {
                "completed_3m_bars": count,
                "trend_direction": "WAIT",
                "trend_timeframe": "3m",
            },
        }

    candidate_direction = latest_state["direction"]
    confirmation_start = last_index - TREND_CONFIRMATION_BARS + 1
    confirmation_states = [
        _ema_state(index)
        for index in range(confirmation_start, last_index + 1)
    ]
    confirmation_passed = sum(
        1 for item in confirmation_states
        if item is not None
        and candidate_direction in {"BULLISH", "BEARISH"}
        and item["direction"] == candidate_direction
    )
    confirmation_complete = (
        candidate_direction in {"BULLISH", "BEARISH"}
        and len(confirmation_states) == TREND_CONFIRMATION_BARS
        and confirmation_passed == TREND_CONFIRMATION_BARS
    )
    direction = candidate_direction if confirmation_complete else "WAIT"

    ema_fast = latest_state["fast"]
    ema_slow = latest_state["slow"]
    spread_pct = latest_state["spread"]
    slow_slope_pct = latest_state["slope"]
    latest_close = latest_state["close"]

    warmup_status = "MATURE" if count >= TREND_SLOW_EMA_PERIOD else "PARTIAL"
    reason = (
        f"3분봉 EMA12/EMA26 방향={direction} "
        f"| 원시후보={candidate_direction} "
        f"| EMA 간격={spread_pct:+.3f}% (기준 ±{TREND_MIN_EMA_SPREAD_PCT:.2f}%) "
        f"| EMA26 기울기={slow_slope_pct:+.3f}% (기준 ±{TREND_MIN_SLOW_EMA_SLOPE_PCT:.2f}%) "
        f"| 연속 확인={confirmation_passed}/{TREND_CONFIRMATION_BARS}봉"
    )
    if warmup_status == "PARTIAL":
        reason += f" | EMA26 부분 워밍업({count}/{TREND_SLOW_EMA_PERIOD})"

    diagnostics = {
        "trend_timeframe": "3m",
        "trend_direction": direction,
        "trend_candidate_direction": candidate_direction,
        "completed_3m_bars": count,
        "trend_fast_ema_period": TREND_FAST_EMA_PERIOD,
        "trend_slow_ema_period": TREND_SLOW_EMA_PERIOD,
        "trend_fast_ema": ema_fast,
        "trend_slow_ema": ema_slow,
        "trend_ema_spread_pct": spread_pct,
        "trend_slow_ema_slope_pct": slow_slope_pct,
        "trend_confirmation_bars": TREND_CONFIRMATION_BARS,
        "trend_confirmation_passed_bars": confirmation_passed,
        "trend_confirmation_required_bars": TREND_CONFIRMATION_BARS,
        "trend_min_ema_spread_pct": TREND_MIN_EMA_SPREAD_PCT,
        "trend_min_slow_ema_slope_pct": TREND_MIN_SLOW_EMA_SLOPE_PCT,
        "trend_latest_close": latest_close,
        "trend_bar_age_sec": age_sec,
        "trend_data_received_age_sec": (
            age_sec if freshness_basis == "KIS_RESPONSE_RECEIVED_AT" else None
        ),
        "trend_source_timestamp_age_sec": source_bar_age_sec,
        "trend_freshness_basis": freshness_basis,
        "trend_ema_warmup_status": warmup_status,
        "trend_ema_warmup_bars": count,
        "trend_ema_is_supplementary_only": False,
        "trend_ema_is_primary_engine": True,
    }
    return {"ready": True, "direction": direction, "reason": reason, "diagnostics": diagnostics}



def _etf_reference_snapshot(snapshot):
    """Normalize the ETF-universe direction used to confirm the EMA proposal."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    status = str(snapshot.get("status") or "DATA_WAIT").upper().strip()
    score = _number(snapshot.get("score"))
    confidence = _number(snapshot.get("confidence")) or 0.0
    delta = _number(snapshot.get("delta"))
    score_direction = str(snapshot.get("score_direction") or "WAIT").upper().strip()
    change_direction = str(snapshot.get("change_direction") or "WAIT").upper().strip()
    supplied_direction = str(snapshot.get("direction") or "WAIT").upper().strip()
    recent_deltas = [
        value for value in (
            _number(item) for item in snapshot.get("recent_deltas", [])
        )
        if value is not None
    ][-3:]

    direction = "WAIT"
    if status == "READY" and confidence >= 60.0 and score is not None:
        if (
            score >= ETF_SCORE_DIRECTION_THRESHOLD
            and score_direction == "BULLISH"
            and supplied_direction == "BULLISH"
        ):
            direction = "BULLISH"
        elif (
            score <= -ETF_SCORE_DIRECTION_THRESHOLD
            and score_direction == "BEARISH"
            and supplied_direction == "BEARISH"
        ):
            direction = "BEARISH"

    if status != "READY":
        reason = f"ETF 유니버스 입력 미완성({status})"
    elif direction == "WAIT":
        reason = str(snapshot.get("reason") or (
            f"ETF 합산점수·합의 조건 미충족(score={score if score is not None else 'N/A'}, "
            f"합의도={confidence:.1f}%, 방향={score_direction})"
        ))
    else:
        delta_text = f", 3분 변화={delta:+.2f}" if delta is not None else ""
        reason = (
            f"ETF 유니버스 공식 방향={direction} "
            f"(점수={score:+.2f}, 합의도={confidence:.1f}%{delta_text})"
        )
    return {
        "confirmed": direction in {"BULLISH", "BEARISH"},
        "bypass": False,
        "direction": direction,
        "score_direction": score_direction,
        "change_direction": change_direction,
        "status": status,
        "score": score,
        "confidence": confidence,
        "delta": delta,
        "recent_deltas": recent_deltas,
        "bucket": str(snapshot.get("bucket") or ""),
        "source_key": str(snapshot.get("source_key") or ""),
        "reason": reason,
    }


# BOS is a mandatory third confirmation: a completed 3m close must break
# the prior 10-bar structure. The latest confirmed BOS remains valid for at
# most 10 completed 3m bars, and is replaced only by an opposite BOS.
BOS_LOOKBACK_BARS = 10
BOS_MAX_AGE_BARS = 10


def _bos_snapshot(bars, *, lookback_bars=BOS_LOOKBACK_BARS, max_age_bars=BOS_MAX_AGE_BARS):
    """Return the latest confirmed close-based 3m break of prior structure."""
    rows = list(bars) if isinstance(bars, list) else []
    lookback = max(2, int(lookback_bars))
    if len(rows) <= lookback:
        return {
            "ready": False, "direction": "WAIT", "state": "DATA_WAIT",
            "level": None, "age_bars": None,
            "reason": f"3분봉 BOS 구조 데이터 부족({len(rows)}/{lookback + 1})",
        }

    last_event = None
    for index in range(lookback, len(rows)):
        prior = rows[index - lookback:index]
        candle = rows[index]
        prior_high = max(float(item["high"]) for item in prior)
        prior_low = min(float(item["low"]) for item in prior)
        close = float(candle["close"])
        if close > prior_high:
            last_event = {
                "index": index, "direction": "BULLISH",
                "level": prior_high, "close": close,
                "timestamp": float(candle["timestamp"]),
                "state": "BOS_UP",
            }
        elif close < prior_low:
            last_event = {
                "index": index, "direction": "BEARISH",
                "level": prior_low, "close": close,
                "timestamp": float(candle["timestamp"]),
                "state": "BOS_DOWN",
            }

    if last_event is None:
        return {
            "ready": True, "direction": "WAIT", "state": "NO_BREAK",
            "level": None, "age_bars": None,
            "reason": f"3분봉 BOS 미발생 — 최근 {lookback}개 구조 상·하단 종가 이탈 없음",
        }

    age_bars = len(rows) - 1 - int(last_event["index"])
    if age_bars > max(0, int(max_age_bars)):
        return {
            "ready": True, "direction": "WAIT", "state": "STALE",
            "level": last_event["level"], "age_bars": age_bars,
            "reason": f"3분봉 BOS 확인 신호 만료({age_bars}/{max_age_bars}봉)",
        }

    return {
        "ready": True,
        "direction": last_event["direction"],
        "state": last_event["state"],
        "level": last_event["level"],
        "close": last_event["close"],
        "timestamp": last_event["timestamp"],
        "age_bars": age_bars,
        "reason": (
            f"3분봉 {last_event['state']} 확인 "
            f"(종가={last_event['close']:.4f}, 구조레벨={last_event['level']:.4f}, "
            f"경과={age_bars}/{max_age_bars}봉)"
        ),
    }


# Legacy range boxes remain diagnostics only; final direction uses EMA plus ETF-universe agreement.
BOX_PRIMARY_TIMEFRAME_MINUTES = 3
BOX_PRIMARY_LOOKBACK_BARS = 10
BOX_SHADOW_TIMEFRAME_MINUTES = 1
BOX_SHADOW_LOOKBACK_BARS = 20
BOX_MAX_GAP_MULTIPLIER = 2.0


def _completed_1m_bars(rows, now_ts):
    """Normalize completed 1m OHLC bars, retaining source continuity metadata."""
    by_timestamp = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        stamp = _number(row.get("timestamp"))
        values = {
            key: _number(row.get(key))
            for key in ("open", "high", "low", "close")
        }
        if stamp is None or stamp <= 0:
            continue
        if any(value is None or value <= 0 for value in values.values()):
            continue
        if values["high"] < max(values["open"], values["close"], values["low"]):
            continue
        if values["low"] > min(values["open"], values["close"], values["high"]):
            continue
        if now_ts > 0 and stamp + 60.0 > now_ts:
            continue
        by_timestamp[stamp] = {
            "timestamp": stamp,
            **values,
            "volume": max(0.0, _number(row.get("volume")) or 0.0),
            "_source_exchange": str(row.get("_source_exchange") or ""),
            "_source_session": str(row.get("_source_session") or ""),
            "_cycle_key": str(row.get("_cycle_key") or ""),
            "_fetched_at": _number(row.get("_fetched_at")),
        }
    return [by_timestamp[key] for key in sorted(by_timestamp)][-240:]


def _box_breakout_snapshot(
    bars, *, timeframe_minutes, lookback_bars, now_ts, label,
    max_bar_age_seconds,
):
    """Use up to N prior completed bars; use a smaller observed range during warmup."""
    interval_seconds = float(timeframe_minutes) * 60.0
    requested_lookback = max(2, int(lookback_bars))
    rows = list(bars) if isinstance(bars, list) else []
    available_range_count = max(0, len(rows) - 1)
    effective_lookback = min(requested_lookback, available_range_count)
    required = effective_lookback + 1
    selected = rows[-required:] if required else []
    result = {
        "ready": False,
        "timeframe": str(label),
        "timeframe_minutes": int(timeframe_minutes),
        "lookback_bars": effective_lookback,
        "requested_lookback_bars": requested_lookback,
        "available_completed_bars": len(rows),
        "direction": "WAIT",
        "state": "DATA_WAIT",
        "box_high": None,
        "box_low": None,
        "latest_close": None,
        "candidate_timestamp": None,
        "range_start_timestamp": None,
        "range_end_timestamp": None,
        "reason": (
            f"{label} 박스 데이터 부족(과거 완료봉 {effective_lookback}개, "
            "최소 2개와 돌파 확인봉 1개 필요)"
        ),
    }
    # A valid range needs at least two completed bars before the candidate close.
    if effective_lookback < 2 or len(selected) < 3:
        return result

    timestamps = [_number(row.get("timestamp")) for row in selected]
    if any(value is None or value <= 0 for value in timestamps):
        result["reason"] = f"{label} 박스 시간 데이터 오류"
        return result
    if any(
        timestamps[index] - timestamps[index - 1]
        > interval_seconds * BOX_MAX_GAP_MULTIPLIER + 1.0
        for index in range(1, len(timestamps))
    ):
        result["reason"] = f"{label} 박스 구간에 큰 데이터 공백"
        return result

    candidate = selected[-1]
    candidate_age = (
        max(0.0, float(now_ts) - (candidate["timestamp"] + interval_seconds))
        if now_ts and float(now_ts) > 0 else 0.0
    )
    if candidate_age > float(max_bar_age_seconds):
        result["reason"] = (
            f"{label} 최신 완료봉 지연({candidate_age:.0f}초)"
        )
        return result

    range_bars = selected[:-1]
    box_high = max(float(row["high"]) for row in range_bars)
    box_low = min(float(row["low"]) for row in range_bars)
    latest_close = float(candidate["close"])
    range_label = (
        f"{effective_lookback}/{requested_lookback}개"
        if effective_lookback < requested_lookback
        else f"{effective_lookback}개"
    )
    if latest_close > box_high:
        direction, state = "BULLISH", "BREAKOUT_UP"
        reason = (
            f"{label} 박스 상단 종가 돌파({range_label}) "
            f"({latest_close:.4f}>{box_high:.4f})"
        )
    elif latest_close < box_low:
        direction, state = "BEARISH", "BREAKOUT_DOWN"
        reason = (
            f"{label} 박스 하단 종가 이탈({range_label}) "
            f"({latest_close:.4f}<{box_low:.4f})"
        )
    else:
        direction, state = "WAIT", "IN_BOX"
        reason = (
            f"{label} 박스 내부({range_label}) "
            f"({box_low:.4f}~{box_high:.4f}, 종가 {latest_close:.4f})"
        )

    result.update({
        "ready": True,
        "direction": direction,
        "state": state,
        "box_high": box_high,
        "box_low": box_low,
        "latest_close": latest_close,
        "candidate_timestamp": float(candidate["timestamp"]),
        "range_start_timestamp": float(range_bars[0]["timestamp"]),
        "range_end_timestamp": float(range_bars[-1]["timestamp"]),
        "candidate_age_sec": candidate_age,
        "range_width_pct": (
            (box_high / box_low - 1.0) * 100.0 if box_low > 0 else None
        ),
        "reason": reason,
    })
    return result



def _kor_scheduled_cycle(
    state, direction, *, latest_3m_timestamp, now_ts,
    session_date, regular_session, opening_minute, closing_minute,
    rapid_raw=None,
):
    """Emit the three normal KOR slots plus one BOS-aligned rapid extra cycle."""
    from datetime import datetime, timedelta, timezone

    next_state = dict(state or {})
    date_key = str(session_date or "")
    saved_date = str(next_state.get("direction_change_window_key") or "")
    if date_key and saved_date != date_key:
        next_state.update({
            "direction_change_window_key": date_key,
            "direction_change_count": 0,
            "direction_change_slots_used": [],
            "exception_flip_used": False,
        })

    used = sorted({
        int(value) for value in next_state.get("direction_change_slots_used", [])
        if str(value).isdigit() and int(value) in {1, 2, 3}
    })
    slot = None
    trade_window_active = False
    if bool(regular_session) and now_ts and float(now_ts) > 0:
        local_now = datetime.fromtimestamp(
            float(now_ts), timezone(timedelta(hours=9))
        )
        minute = local_now.hour * 60 + local_now.minute
        try:
            opening = max(0, min(23 * 60 + 59, int(opening_minute)))
        except (TypeError, ValueError, OverflowError):
            opening = 9 * 60
        try:
            closing = max(0, min(23 * 60 + 59, int(closing_minute)))
        except (TypeError, ValueError, OverflowError):
            closing = 15 * 60 + 20
        if opening <= minute < closing:
            trade_window_active = True
            if minute < min(11 * 60 + 30, closing):
                slot = 1
            elif max(opening, 11 * 60 + 30) <= minute < min(14 * 60 + 30, closing):
                slot = 2
            elif max(opening, 14 * 60 + 30) <= minute < closing:
                slot = 3

    previous_direction = str(
        next_state.get("last_accepted_direction") or "WAIT"
    ).upper().strip()
    if previous_direction not in {"BULLISH", "BEARISH"}:
        previous_direction = "WAIT"

    event = False
    trade_cycle_event = False
    trade_cycle_slot = None
    trade_cycle_kind = ""
    candidate_key = (
        f"{KOR_STRATEGY_ID}:{direction}:{int(latest_3m_timestamp)}"
        if latest_3m_timestamp else ""
    )
    rapid_raw = rapid_raw if isinstance(rapid_raw, dict) else {}
    rapid_event = rapid_raw.get("event")
    rapid_event = rapid_event if isinstance(rapid_event, dict) else {}
    rapid_direction = str(
        rapid_event.get("direction") or rapid_raw.get("direction") or ""
    ).upper().strip()
    rapid_key = str(
        rapid_event.get("signal_key") or rapid_raw.get("source_key") or ""
    ).strip()
    rapid_extra_ready = bool(
        trade_window_active
        and direction in {"BULLISH", "BEARISH"}
        and rapid_direction == direction
        and rapid_raw.get("entry_confirmed")
        and rapid_key
        and rapid_key != str(next_state.get("last_rapid_cycle_key") or "")
        and not bool(next_state.get("exception_flip_used"))
    )

    if direction in {"BULLISH", "BEARISH"}:
        direction_changed = direction != previous_direction
        if direction_changed:
            next_state.update({
                "last_accepted_direction": direction,
                "last_signal_timestamp": float(latest_3m_timestamp or now_ts or 0.0),
                "last_candidate_key": candidate_key,
                "last_signal_pattern": KOR_STRATEGY_ID,
            })
            event = True

        if rapid_extra_ready:
            event = True
            trade_cycle_event = True
            trade_cycle_kind = "RAPID_EXTRA"
            next_state.update({
                "exception_flip_used": True,
                "last_rapid_cycle_key": rapid_key,
                "last_signal_timestamp": float(latest_3m_timestamp or now_ts or 0.0),
                "last_candidate_key": candidate_key,
                "last_signal_pattern": KOR_STRATEGY_ID,
            })
        elif slot is not None and slot not in used:
            used.append(slot)
            used = sorted(set(used))
            event = True
            trade_cycle_event = True
            trade_cycle_slot = slot
            trade_cycle_kind = "NORMAL_SLOT"
            next_state.update({
                "last_signal_timestamp": float(latest_3m_timestamp or now_ts or 0.0),
                "last_candidate_key": candidate_key,
                "last_signal_pattern": KOR_STRATEGY_ID,
            })

    next_state.update({
        "direction_change_count": len(used),
        "direction_change_slots_used": used,
        "kor_pending_direction": "",
        "kor_pending_count": 0,
        "kor_pending_timestamp": 0.0,
    })
    if direction in {"BULLISH", "BEARISH"} and event and not trade_cycle_event:
        coordinator_status = "DIRECTION_CONFIRMED_NO_TRADE_SLOT"
    elif trade_cycle_event:
        coordinator_status = "SCHEDULED_TRADE_CYCLE"
    elif direction in {"BULLISH", "BEARISH"}:
        coordinator_status = "SAME_DIRECTION_HOLD"
    else:
        coordinator_status = "NO_BOS_DIRECTION"

    return {
        "state": next_state,
        "previous_direction": previous_direction,
        "event": event,
        "trade_cycle_event": trade_cycle_event,
        "trade_cycle_kind": trade_cycle_kind,
        "trade_cycle_slot": trade_cycle_slot,
        "daily_direction_change_count": len(used),
        "exception_flip_used": bool(next_state.get("exception_flip_used")),
        "coordinator_status": coordinator_status,
    }


def evaluate_strategy(market, bars_1m, bars_5m, context):
    """Use completed 3m BOS alone for KOR/USA official direction."""
    market = str(market or "").upper().strip()
    context = context if isinstance(context, dict) else {}
    if market not in {"KOR", "USA"}:
        return {
            "status": "WAIT",
            "direction": "WAIT",
            "candidate_direction": "WAIT",
            "reason": "지원하지 않는 시장",
            "selected_pattern": "BOS_ONLY_UNSUPPORTED_MARKET",
            "entry_allowed": False,
            "signal_event": False,
            "state": dict(context.get("state") or {}),
        }

    strategy_id = KOR_STRATEGY_ID if market == "KOR" else STRATEGY_ID
    symbol = "069500" if market == "KOR" else "SOXL"
    now_ts = _number(context.get("now_ts")) or 0.0
    one_minute_bars = _completed_1m_bars(bars_1m, now_ts)
    bars_3m = _completed_3m_bars(one_minute_bars, now_ts)
    ema_snapshot = _trend_snapshot(bars_3m, now_ts)
    ema_direction = (
        str(ema_snapshot.get("direction") or "WAIT").upper().strip()
        if ema_snapshot.get("ready") else "WAIT"
    )
    if ema_direction not in {"BULLISH", "BEARISH", "WAIT"}:
        ema_direction = "WAIT"

    etf_context = (
        context.get("kor_etf_confirmation")
        if market == "KOR" else context.get("usa_etf_confirmation")
    )
    etf_reference = _etf_reference_snapshot(etf_context)
    etf_direction = str(etf_reference.get("direction") or "WAIT").upper().strip()
    bos_reference = _bos_snapshot(bars_3m)
    bos_direction = str(bos_reference.get("direction") or "WAIT").upper().strip()

    rapid_raw = (
        context.get("kor_rapid_move")
        if market == "KOR" else context.get("usa_soxx_rapid_risk_alert")
    )
    rapid_raw = rapid_raw if isinstance(rapid_raw, dict) else {}
    rapid_direction = str(rapid_raw.get("direction") or "WAIT").upper().strip()
    rapid_timestamp = _number(rapid_raw.get("timestamp"))
    rapid_source_key = str(rapid_raw.get("source_key") or "").strip()
    rapid_age = _number(rapid_raw.get("age_sec"))
    if rapid_age is None and rapid_timestamp is not None and now_ts > 0:
        rapid_age = max(0.0, now_ts - (rapid_timestamp + 60.0))
    rapid_symbol = str(
        rapid_raw.get("symbol") or ("069500" if market == "KOR" else "SOXX")
    ).upper().strip()
    rapid_category = str(rapid_raw.get("category") or "").upper().strip()
    rapid_risk_alert = bool(
        rapid_raw.get("ready", rapid_raw.get("entry_confirmed", False))
        and rapid_raw.get("confirmed", rapid_raw.get("entry_confirmed", False))
        and rapid_direction in {"BULLISH", "BEARISH"}
        and rapid_category in {"RAPID_UP", "RAPID_DOWN"}
        and rapid_timestamp is not None
        and rapid_timestamp > 0
        and rapid_age is not None
        and 0.0 <= rapid_age <= 180.0
    )
    if market == "USA":
        rapid_risk_alert = bool(
            rapid_risk_alert
            and rapid_symbol == "SOXX"
            and rapid_source_key == str(int(rapid_timestamp))
            and (now_ts <= 0 or rapid_timestamp + 60.0 <= now_ts + 1.0)
        )
    else:
        # KOR rapid movement may be observed, but never changes the BOS direction.
        rapid_risk_alert = bool(rapid_risk_alert and rapid_symbol in {"069500", "KODEX200"})

    latest_bos_bar = bars_3m[-1] if bars_3m else {}
    bos_received_at = _number(latest_bos_bar.get("_fetched_at"))
    if bos_received_at is not None and now_ts > 0:
        bos_data_age = max(0.0, now_ts - bos_received_at)
    elif latest_bos_bar:
        bos_data_age = max(
            0.0,
            now_ts - (float(latest_bos_bar.get("timestamp") or 0.0) + 180.0),
        ) if now_ts > 0 else 0.0
    else:
        bos_data_age = None

    direction = "WAIT"
    if not bars_3m:
        status = "DATA_WAIT"
        reason = "완료 3분봉 BOS 데이터 대기"
    elif bos_data_age is not None and bos_data_age > TREND_MAX_BAR_AGE_SECONDS:
        status = "DATA_WAIT"
        reason = f"완료 3분봉 BOS 데이터 지연({bos_data_age:.0f}초)"
    elif bos_direction not in {"BULLISH", "BEARISH"}:
        status = "WAIT"
        reason = f"BOS 신호 대기 | {bos_reference.get('reason')}"
    else:
        direction = bos_direction
        status = "READY"
        reason = (
            f"BOS 단독 공식 방향={direction} | {bos_reference.get('reason')} "
            f"| EMA 참고(판정 미반영)={ema_direction} "
            f"({ema_snapshot.get('reason') or 'EMA 진단 데이터 대기'}) "
            f"| ETF 참고(판정 미반영)={etf_direction} ({etf_reference.get('reason')})"
        )

    state = dict(context.get("state") or {})
    if str(state.get("last_signal_pattern") or "") != strategy_id:
        # Discard the prior market-specific direction latch; no legacy EMA,
        # Vertex, or common-pattern direction is promoted into BOS-only mode.
        state.pop("last_accepted_direction", None)
        state.pop("last_signal_timestamp", None)
        state.pop("last_candidate_key", None)
        state.pop("last_signal_pattern", None)
        if market == "KOR":
            state.pop("direction_change_window_key", None)
            state.pop("direction_change_slots_used", None)
            state.pop("direction_change_count", None)

    direction_changed = False
    trade_cycle_event = False
    trade_cycle_kind = ""
    trade_cycle_slot = None
    coordinator_status = "WAIT"
    daily_direction_change_count = 0
    exception_flip_used = False
    if market == "KOR":
        try:
            opening_minute = int(context.get("kor_entry_start_minutes", 9 * 60))
        except (TypeError, ValueError, OverflowError):
            opening_minute = 9 * 60
        try:
            closing_minute = int(context.get("kor_entry_end_minutes", 15 * 60 + 20))
        except (TypeError, ValueError, OverflowError):
            closing_minute = 15 * 60 + 20
        session_date = str(context.get("session_date") or "")
        cycle = _kor_scheduled_cycle(
            state, direction,
            latest_3m_timestamp=(float(bars_3m[-1]["timestamp"]) if bars_3m else 0.0),
            now_ts=now_ts,
            session_date=session_date,
            regular_session=bool(context.get("regular_session")),
            opening_minute=opening_minute,
            closing_minute=closing_minute,
            rapid_raw=rapid_raw,
        )
        state = cycle["state"]
        previous_direction = cycle["previous_direction"]
        signal_event = bool(cycle["event"])
        trade_cycle_event = bool(cycle["trade_cycle_event"])
        trade_cycle_kind = str(cycle["trade_cycle_kind"] or "")
        trade_cycle_slot = cycle["trade_cycle_slot"]
        daily_direction_change_count = int(cycle["daily_direction_change_count"])
        exception_flip_used = bool(cycle["exception_flip_used"])
        coordinator_status = str(cycle["coordinator_status"])
        direction_changed = direction in {"BULLISH", "BEARISH"} and direction != previous_direction
    else:
        previous_direction = str(state.get("last_accepted_direction") or "WAIT").upper()
        if previous_direction not in {"BULLISH", "BEARISH"}:
            previous_direction = "WAIT"
        signal_event = bool(
            direction in {"BULLISH", "BEARISH"}
            and direction != previous_direction
            and status == "READY"
        )
        if signal_event:
            state["last_accepted_direction"] = direction
            state["last_signal_timestamp"] = float(
                bars_3m[-1]["timestamp"] if bars_3m
                else one_minute_bars[-1]["timestamp"] if one_minute_bars
                else now_ts
            )
            state["last_signal_pattern"] = strategy_id
        coordinator_status = (
            "DIRECTION_CONFIRMED" if signal_event
            else "SAME_DIRECTION_HOLD" if direction in {"BULLISH", "BEARISH"}
            else "WAIT"
        )

    primary_box = _box_breakout_snapshot(
        bars_3m,
        timeframe_minutes=BOX_PRIMARY_TIMEFRAME_MINUTES,
        lookback_bars=BOX_PRIMARY_LOOKBACK_BARS,
        now_ts=now_ts,
        label="3분봉(관찰)",
        max_bar_age_seconds=TREND_MAX_BAR_AGE_SECONDS,
    )
    shadow_box = _box_breakout_snapshot(
        one_minute_bars,
        timeframe_minutes=BOX_SHADOW_TIMEFRAME_MINUTES,
        lookback_bars=BOX_SHADOW_LOOKBACK_BARS,
        now_ts=now_ts,
        label="1분봉(비교관찰)",
        max_bar_age_seconds=180.0,
    )
    latest_1m_ts = float(one_minute_bars[-1]["timestamp"]) if one_minute_bars else 0.0
    latest_3m_ts = float(bars_3m[-1]["timestamp"]) if bars_3m else 0.0
    current_price = (
        float(bars_3m[-1]["close"]) if bars_3m
        else float(one_minute_bars[-1]["close"]) if one_minute_bars else None
    )
    data_timestamp = latest_3m_ts or latest_1m_ts
    source_key = (
        f"{market}:{strategy_id}:3m:{int(data_timestamp)}:{direction}"
        if data_timestamp > 0 else f"{market}:{strategy_id}:DATA_WAIT"
    )

    ema_diagnostics = dict(ema_snapshot.get("diagnostics") or {})
    diagnostics = dict(ema_diagnostics)
    diagnostics.update({
        "official_direction_basis": strategy_id,
        "official_direction": direction,
        "direction_engine": strategy_id,
        "ema_role": "DIAGNOSTIC_ONLY",
        "ema_direction": ema_direction,
        "ema_confirmed_direction": ema_direction,
        "ema_etf_direction_agreement": bool(
            ema_direction in {"BULLISH", "BEARISH"}
            and ema_direction == etf_direction
        ),
        "ema_candidate_direction": str(
            ema_diagnostics.get("trend_candidate_direction") or "WAIT"
        ).upper().strip(),
        "ema_bos_direction_agreement": bool(
            ema_direction in {"BULLISH", "BEARISH"}
            and bos_direction == ema_direction
        ),
        "etf_direction_agreement_is_diagnostic_only": True,
        "soxx_rapid_risk_alert": bool(
            market == "USA" and rapid_risk_alert
        ),
        "soxx_rapid_direction": (
            rapid_direction if market == "USA" and rapid_risk_alert else "WAIT"
        ),
        "soxx_rapid_reason": (
            str(rapid_raw.get("reason") or "")
            if market == "USA" and rapid_risk_alert else ""
        ),
        "soxx_rapid_move_pct": _number(rapid_raw.get("move_pct")),
        "ema_is_primary_engine": False,
        "ema_is_supplementary_only": True,
        "ema_can_block_official_direction": False,
        "ema_can_override_official_direction": False,
        "ema_confirmation_status": "DIAGNOSTIC_ONLY",
        "ema_confirmation_bypassed": True,
        "trend_ema_is_primary_engine": False,
        "trend_ema_is_supplementary_only": True,
        "official_direction_confirmation": "BOS_ONLY",
        "bos_confirmation_enabled": True,
        "bos_confirmation_direction": bos_direction,
        "bos_confirmation_state": bos_reference.get("state"),
        "bos_confirmation_level": bos_reference.get("level"),
        "bos_confirmation_age_bars": bos_reference.get("age_bars"),
        "bos_confirmation_reason": bos_reference.get("reason"),
        "bos_lookback_bars": BOS_LOOKBACK_BARS,
        "bos_max_age_bars": BOS_MAX_AGE_BARS,
        "etf_confirmation_direction": etf_direction,
        "etf_confirmation_bypassed": True,
        "etf_reference_only": True,
        "etf_reference_used_for_direction": False,
        "etf_can_block_official_direction": False,
        "etf_can_override_official_direction": False,
        "etf_confirmation_filter_enabled": False,
        "etf_role": "REFERENCE_ONLY",
        "etf_reference_status": etf_reference["status"],
        "etf_reference_direction": etf_reference["direction"],
        "etf_reference_score_direction": etf_reference["score_direction"],
        "etf_reference_change_direction": etf_reference["change_direction"],
        "etf_reference_score": etf_reference["score"],
        "etf_reference_confidence": etf_reference["confidence"],
        "etf_reference_score_delta": etf_reference["delta"],
        "etf_reference_reason": etf_reference["reason"],
        "rapid_risk_alert": rapid_risk_alert,
        "rapid_direction": rapid_direction if rapid_risk_alert else "WAIT",
        "rapid_category": rapid_category if rapid_risk_alert else "NORMAL",
        "rapid_reason": str(rapid_raw.get("reason") or "") if rapid_risk_alert else "",
        "last_confirmed_direction": previous_direction,
        "signal_event": signal_event,
        "direction_changed": direction_changed,
        "trade_cycle_event": trade_cycle_event,
        "trade_cycle_kind": trade_cycle_kind,
        "trade_cycle_slot": trade_cycle_slot,
        "daily_direction_change_count": daily_direction_change_count,
        "exception_flip_used": exception_flip_used,
        "coordinator_status": coordinator_status,
        "box_primary": primary_box,
        "box_shadow_1m20": shadow_box,
        "box_primary_is_observation_only": True,
        "box_primary_signal_gate_enabled": False,
        "box_shadow_is_observation_only": True,
    })

    return {
        "status": status,
        "direction": direction,
        "candidate_direction": direction,
        "previous_direction": previous_direction,
        "signal_event": signal_event,
        "entry_allowed": bool(
            signal_event and (
                trade_cycle_event if market == "KOR" else True
            )
        ),
        "trade_cycle_event": trade_cycle_event,
        "trade_cycle_kind": trade_cycle_kind,
        "trade_cycle_slot": trade_cycle_slot,
        "selected_pattern": strategy_id,
        "symbol": symbol,
        "reason": reason,
        "rapid_move": (
            dict(rapid_raw)
            if market == "KOR" and isinstance(rapid_raw, dict)
            else dict(rapid_raw) if rapid_risk_alert else {}
        ),
        "source_key": source_key,
        "state": state,
        "score": None,
        "confidence": 0.0,
        "confidence_basis": "BOS_ONLY_EMA_AND_ETF_DIAGNOSTIC_ONLY",
        "current_price": current_price,
        "latest_1m_timestamp": latest_1m_ts,
        "latest_3m_timestamp": latest_3m_ts,
        "diagnostics": diagnostics,
    }
