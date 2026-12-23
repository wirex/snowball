"""Completed 5-minute EMA trend-only direction strategy for USA / SOXL."""
from __future__ import annotations

from math import isfinite

VERSION = "12.23.10"
STRATEGY_ID = "EMA_TREND_12_26_ETF_CONFIRM_V1"

# One deliberately slow, single-source trend model.
TREND_TIMEFRAME_MINUTES = 5
TREND_FAST_EMA_PERIOD = 12
TREND_SLOW_EMA_PERIOD = 26
TREND_SLOPE_LOOKBACK_BARS = 3
TREND_CONFIRMATION_BARS = 2
TREND_MIN_EMA_SPREAD_PCT = 0.03
TREND_MIN_SLOW_EMA_SLOPE_PCT = 0.02
ETF_SCORE_DIRECTION_THRESHOLD = 10.0
ETF_CHANGE_CONFIRMATION_WINDOW = 3
ETF_MIN_DIRECTIONAL_CHANGES = 2
TREND_MAX_BAR_AGE_SECONDS = 900.0
TREND_MIN_SIGNAL_BARS = max(
    TREND_SLOPE_LOOKBACK_BARS + 1,
    TREND_CONFIRMATION_BARS,
)


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if isfinite(result) else None


def _completed_5m_bars(rows, now_ts):
    """Normalize real completed 5m OHLC bars; never synthesize missing bars."""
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
        # Input timestamps are candle opening times.
        if now_ts > 0 and stamp + TREND_TIMEFRAME_MINUTES * 60 > now_ts:
            continue
        by_timestamp[stamp] = {
            "timestamp": stamp,
            **values,
            "volume": max(0.0, _number(row.get("volume")) or 0.0),
        }
    return [by_timestamp[key] for key in sorted(by_timestamp)][-240:]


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
    """Evaluate completed 5m EMA alignment using all available bars after a small minimum."""
    count = len(bars)
    if count < TREND_MIN_SIGNAL_BARS:
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": (
                f"완료 5분봉 부족({count}/{TREND_MIN_SIGNAL_BARS}, "
                f"최소 {TREND_MIN_SIGNAL_BARS}개 필요)"
            ),
            "diagnostics": {
                "completed_5m_bars": count,
                "trend_direction": "WAIT",
                "trend_timeframe": "5m",
                "trend_fast_ema_period": TREND_FAST_EMA_PERIOD,
                "trend_slow_ema_period": TREND_SLOW_EMA_PERIOD,
                "trend_confirmation_bars": TREND_CONFIRMATION_BARS,
                "trend_ema_warmup_status": "INSUFFICIENT",
                "trend_ema_warmup_bars": count,
            },
        }

    latest = bars[-1]
    age_sec = (
        max(0.0, now_ts - (latest["timestamp"] + 300.0))
        if now_ts > 0 else 0.0
    )
    if age_sec > TREND_MAX_BAR_AGE_SECONDS:
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": f"완료 5분봉 데이터 지연({age_sec:.0f}초)",
            "diagnostics": {
                "completed_5m_bars": count,
                "trend_direction": "WAIT",
                "trend_timeframe": "5m",
                "trend_bar_age_sec": age_sec,
                "trend_ema_warmup_status": (
                    "MATURE" if count >= TREND_SLOW_EMA_PERIOD else "PARTIAL"
                ),
            },
        }

    recent = bars[-(TREND_SLOPE_LOOKBACK_BARS + 1):]
    if any(
        recent[index]["timestamp"] - recent[index - 1]["timestamp"] > 600.0
        for index in range(1, len(recent))
    ):
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": "최근 완료 5분봉 데이터에 큰 공백 — 추세 확인 대기",
            "diagnostics": {
                "completed_5m_bars": count,
                "trend_direction": "WAIT",
                "trend_timeframe": "5m",
                "trend_bar_age_sec": age_sec,
                "trend_ema_warmup_status": (
                    "MATURE" if count >= TREND_SLOW_EMA_PERIOD else "PARTIAL"
                ),
            },
        }

    closes = [row["close"] for row in bars]
    fast = _ema_series(closes, TREND_FAST_EMA_PERIOD)
    slow = _ema_series(closes, TREND_SLOW_EMA_PERIOD)
    last_index = len(closes) - 1
    slope_index = last_index - TREND_SLOPE_LOOKBACK_BARS
    confirmation_start = last_index - TREND_CONFIRMATION_BARS + 1

    ema_fast = fast[last_index]
    ema_slow = slow[last_index]
    prior_slow = slow[slope_index]
    if any(value is None or value <= 0 for value in (ema_fast, ema_slow, prior_slow)):
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": "EMA 추세 계산 자료 부족 — 완료봉 추가 대기",
            "diagnostics": {
                "completed_5m_bars": count,
                "trend_direction": "WAIT",
                "trend_timeframe": "5m",
            },
        }

    spread_pct = (ema_fast / ema_slow - 1.0) * 100.0
    slow_slope_pct = (ema_slow / prior_slow - 1.0) * 100.0
    bullish_confirmations = 0
    bearish_confirmations = 0
    for index in range(confirmation_start, last_index + 1):
        if (
            fast[index] is not None
            and slow[index] is not None
            and closes[index] > fast[index]
            and fast[index] > slow[index]
        ):
            bullish_confirmations += 1
        if (
            fast[index] is not None
            and slow[index] is not None
            and closes[index] < fast[index]
            and fast[index] < slow[index]
        ):
            bearish_confirmations += 1

    warmup_status = (
        "MATURE" if count >= TREND_SLOW_EMA_PERIOD else "PARTIAL"
    )
    direction = "WAIT"
    reason = (
        "5분 EMA12/EMA26 정렬 또는 기울기 미확인 — "
        "추세 확정 전 WAIT"
    )
    if (
        bullish_confirmations == TREND_CONFIRMATION_BARS
        and spread_pct >= TREND_MIN_EMA_SPREAD_PCT
        and slow_slope_pct >= TREND_MIN_SLOW_EMA_SLOPE_PCT
    ):
        direction = "BULLISH"
        reason = (
            "완료 5분봉 2개 연속 종가가 EMA12 위, EMA12>EMA26, "
            f"EMA26 기울기 +{slow_slope_pct:.3f}% 확인"
        )
    elif (
        bearish_confirmations == TREND_CONFIRMATION_BARS
        and spread_pct <= -TREND_MIN_EMA_SPREAD_PCT
        and slow_slope_pct <= -TREND_MIN_SLOW_EMA_SLOPE_PCT
    ):
        direction = "BEARISH"
        reason = (
            "완료 5분봉 2개 연속 종가가 EMA12 아래, EMA12<EMA26, "
            f"EMA26 기울기 {slow_slope_pct:.3f}% 확인"
        )
    if warmup_status == "PARTIAL":
        reason = (
            f"{reason} | EMA26 부분 워밍업({count}/{TREND_SLOW_EMA_PERIOD}개 "
            "완료봉으로 계산)"
        )

    diagnostics = {
        "trend_timeframe": "5m",
        "trend_direction": direction,
        "completed_5m_bars": count,
        "trend_fast_ema_period": TREND_FAST_EMA_PERIOD,
        "trend_slow_ema_period": TREND_SLOW_EMA_PERIOD,
        "trend_fast_ema": ema_fast,
        "trend_slow_ema": ema_slow,
        "trend_ema_spread_pct": spread_pct,
        "trend_slow_ema_slope_pct": slow_slope_pct,
        "trend_confirmation_bars": TREND_CONFIRMATION_BARS,
        "trend_bullish_confirmations": bullish_confirmations,
        "trend_bearish_confirmations": bearish_confirmations,
        "trend_latest_close": closes[-1],
        "trend_bar_age_sec": age_sec,
        "trend_basis": "COMPLETED_5M_EMA_12_26",
        "trend_ema_warmup_status": warmup_status,
        "trend_ema_warmup_bars": count,
        "trend_ema_warmup_required": TREND_SLOW_EMA_PERIOD,
    }
    return {
        "ready": True,
        "direction": direction,
        "reason": reason,
        "diagnostics": diagnostics,
    }


def _etf_confirmation_direction(snapshot):
    """Validate the observer score and its recent five-minute change trend."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    status = str(snapshot.get("status") or "DATA_WAIT").upper().strip()
    score = _number(snapshot.get("score"))
    delta = _number(snapshot.get("delta"))
    score_direction = str(snapshot.get("score_direction") or "WAIT").upper().strip()
    supplied_change_direction = str(snapshot.get("change_direction") or "WAIT").upper().strip()
    supplied_direction = str(snapshot.get("direction") or "WAIT").upper().strip()
    deltas = [
        value for value in (
            _number(item) for item in snapshot.get("recent_deltas", [])
        )
        if value is not None
    ][-ETF_CHANGE_CONFIRMATION_WINDOW:]

    # A valid ETF score whose latest five-minute change rounds to 0.00
    # is neutral: bypass this confirmation filter and let EMA decide alone.
    if status == "READY" and score is not None and delta is not None and round(delta, 2) == 0.0:
        return {
            "confirmed": True,
            "bypass": True,
            "direction": "EMA_ONLY",
            "score_direction": score_direction,
            "change_direction": "FLAT",
            "status": status,
            "score": score,
            "delta": 0.0,
            "recent_deltas": deltas,
            "reason": "ETF 직전 대비 0.00점 보합 — ETF 필터 생략, EMA 방향 단독 적용",
        }

    positive = sum(1 for value in deltas if value > 0.0)
    negative = sum(1 for value in deltas if value < 0.0)
    change_direction = "WAIT"
    if len(deltas) >= ETF_MIN_DIRECTIONAL_CHANGES:
        if positive >= ETF_MIN_DIRECTIONAL_CHANGES:
            change_direction = "BULLISH"
        elif negative >= ETF_MIN_DIRECTIONAL_CHANGES:
            change_direction = "BEARISH"

    score_threshold_ok = bool(
        score is not None
        and (
            (score_direction == "BULLISH" and score >= ETF_SCORE_DIRECTION_THRESHOLD)
            or (score_direction == "BEARISH" and score <= -ETF_SCORE_DIRECTION_THRESHOLD)
        )
    )
    confirmed = bool(
        status == "READY"
        and score_threshold_ok
        and change_direction in {"BULLISH", "BEARISH"}
        and supplied_change_direction == change_direction
        and supplied_direction == score_direction == change_direction
    )
    if status != "READY":
        reason = f"ETF 6종 점수 데이터 미완성({status})"
    elif not score_threshold_ok:
        reason = (
            f"ETF 합산점수·합의 미확정(score={score if score is not None else 'N/A'}, "
            f"direction={score_direction})"
        )
    elif change_direction == "WAIT":
        reason = (
            f"ETF 최근 변화 추세 확인 대기({len(deltas)}개 변화 중 "
            f"{ETF_MIN_DIRECTIONAL_CHANGES}개 같은 방향 필요)"
        )
    elif supplied_direction != change_direction:
        reason = (
            f"ETF 점수 방향({score_direction})과 변화 추세({change_direction}) 불일치"
        )
    else:
        reason = (
            f"ETF 점수 {score:+.2f}점 및 최근 변화 {change_direction} 확인"
        )
    return {
        "confirmed": confirmed,
        "bypass": False,
        "direction": change_direction if confirmed else "WAIT",
        "score_direction": score_direction,
        "change_direction": change_direction,
        "status": status,
        "score": score,
        "delta": _number(snapshot.get("delta")),
        "recent_deltas": deltas,
        "reason": reason,
    }



# USA entry timing is gated by a fixed lookback box built from prior completed bars.
# The current completed candle is always excluded from the box and tested for breakout.
BOX_PRIMARY_TIMEFRAME_MINUTES = 5
BOX_PRIMARY_LOOKBACK_BARS = 10
BOX_SHADOW_TIMEFRAME_MINUTES = 1
BOX_SHADOW_LOOKBACK_BARS = 20
BOX_MAX_GAP_MULTIPLIER = 2.0


def _completed_1m_bars(rows, now_ts):
    """Normalize real completed 1m OHLC bars for the comparison-only box."""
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


def evaluate_strategy(market, bars_1m, bars_5m, context):
    """Official USA direction requires EMA/ETF agreement plus a completed 5m box breakout."""
    market = str(market or "").upper().strip()
    context = context if isinstance(context, dict) else {}
    state = dict(context.get("state") or {})
    if market != "USA":
        return {
            "status": "WAIT",
            "direction": "WAIT",
            "candidate_direction": "WAIT",
            "reason": "EMA_TREND_12_26_ETF_CONFIRM_V1는 USA/SOXL 전용",
            "selected_pattern": STRATEGY_ID,
            "entry_allowed": False,
            "signal_event": False,
            "state": state,
        }

    now_ts = _number(context.get("now_ts")) or 0.0
    bars = _completed_5m_bars(bars_5m, now_ts)
    one_minute_bars = _completed_1m_bars(bars_1m, now_ts)
    snapshot = _trend_snapshot(bars, now_ts)
    ema_direction = snapshot["direction"] if snapshot["ready"] else "WAIT"
    etf_confirmation = _etf_confirmation_direction(
        context.get("usa_etf_confirmation")
    )
    filter_direction = "WAIT"
    filter_reason = str(snapshot.get("reason") or "")

    if ema_direction in {"BULLISH", "BEARISH"}:
        if etf_confirmation.get("bypass"):
            filter_direction = ema_direction
            filter_reason = (
                f"{filter_reason} | ETF 보합(0.00점) — ETF 필터 생략, "
                f"EMA {ema_direction} 단독 적용"
            )
        elif etf_confirmation["direction"] != ema_direction:
            filter_reason = (
                f"EMA {ema_direction} 추세는 확인됐으나 ETF 필터 미충족 — "
                f"{etf_confirmation['reason']}"
            )
        else:
            filter_direction = ema_direction
            filter_reason = f"{filter_reason} | {etf_confirmation['reason']}"

    primary_box = _box_breakout_snapshot(
        bars,
        timeframe_minutes=BOX_PRIMARY_TIMEFRAME_MINUTES,
        lookback_bars=BOX_PRIMARY_LOOKBACK_BARS,
        now_ts=now_ts,
        label="5분봉",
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

    direction = "WAIT"
    reason = filter_reason
    if filter_direction in {"BULLISH", "BEARISH"}:
        if not primary_box["ready"]:
            reason = (
                f"{filter_reason} | 5분봉 박스 확인 대기 — "
                f"{primary_box['reason']}"
            )
        elif primary_box["direction"] == filter_direction:
            direction = filter_direction
            reason = f"{filter_reason} | {primary_box['reason']} — 진입 방향 일치"
        elif primary_box["direction"] in {"BULLISH", "BEARISH"}:
            reason = (
                f"{filter_reason} | 박스 이탈 방향({primary_box['direction']})과 "
                f"EMA·ETF 필터({filter_direction}) 불일치 — WAIT"
            )
        else:
            reason = f"{filter_reason} | {primary_box['reason']} — 돌파 확인 전 WAIT"

    previous_direction = str(
        state.get("last_accepted_direction") or "WAIT"
    ).upper()
    if previous_direction not in {"BULLISH", "BEARISH"}:
        previous_direction = "WAIT"

    event = bool(
        direction in {"BULLISH", "BEARISH"}
        and direction != previous_direction
    )
    if event:
        state["last_accepted_direction"] = direction
        state["last_signal_timestamp"] = float(bars[-1]["timestamp"])
        state["last_signal_pattern"] = STRATEGY_ID
        state["last_box_timeframe"] = "5m"
        state["last_box_lookback_bars"] = primary_box.get("lookback_bars", 0)
        state["last_box_requested_lookback_bars"] = BOX_PRIMARY_LOOKBACK_BARS
        state["last_box_high"] = primary_box.get("box_high")
        state["last_box_low"] = primary_box.get("box_low")

    status = (
        "READY"
        if snapshot["ready"] and primary_box["ready"]
        else "DATA_WAIT"
    )
    diagnostics = dict(snapshot.get("diagnostics") or {})
    diagnostics.update({
        "trend_ema_direction": ema_direction,
        "trend_direction": ema_direction,
        "etf_confirmation_status": etf_confirmation["status"],
        "etf_confirmation_bypassed": bool(etf_confirmation.get("bypass")),
        "etf_score": etf_confirmation["score"],
        "etf_score_delta": etf_confirmation["delta"],
        "etf_score_direction": etf_confirmation["score_direction"],
        "etf_change_direction": etf_confirmation["change_direction"],
        "etf_confirmation_direction": etf_confirmation["direction"],
        "etf_recent_deltas": etf_confirmation["recent_deltas"],
        "etf_confirmation_reason": etf_confirmation["reason"],
        "ema_etf_filter_direction": filter_direction,
        "official_direction": direction,
        "last_confirmed_direction": previous_direction,
        "trend_signal_event": event,
        "box_primary": primary_box,
        "box_shadow_1m20": shadow_box,
        "box_shadow_is_observation_only": True,
    })

    latest_ts = float(bars[-1]["timestamp"]) if bars else 0.0
    box_candidate_ts = int(primary_box.get("candidate_timestamp") or latest_ts)
    return {
        "status": status,
        "direction": direction,
        "candidate_direction": direction,
        "previous_direction": previous_direction,
        "signal_event": event,
        "entry_allowed": event,
        "trade_cycle_event": False,
        "selected_pattern": STRATEGY_ID,
        "reason": reason,
        "source_key": (
            f"USA:{STRATEGY_ID}:5m:{int(latest_ts)}:"
            f"BOX{BOX_PRIMARY_TIMEFRAME_MINUTES}M{primary_box.get('lookback_bars', 0)}:"
            f"{box_candidate_ts}:{direction}"
            if latest_ts > 0 else ""
        ),
        "state": state,
        "confidence": min(
            100.0,
            abs(_number(diagnostics.get("trend_ema_spread_pct")) or 0.0) * 100.0
            + abs(_number(diagnostics.get("trend_slow_ema_slope_pct")) or 0.0) * 100.0,
        ),
        "diagnostics": diagnostics,
    }
