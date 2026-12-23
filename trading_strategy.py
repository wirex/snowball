"""Completed 5-minute SOXL EMA12/26 primary direction with ETF secondary confirmation."""
from __future__ import annotations

from math import isfinite

VERSION = "12.23.18"
STRATEGY_ID = "USA_SOXL_5M_EMA12_26_PRIMARY_V1"

# Completed 5m SOXL EMA12/26 is primary; ETF-universe score is secondary confirmation.
TREND_TIMEFRAME_MINUTES = 5
TREND_FAST_EMA_PERIOD = 12
TREND_SLOW_EMA_PERIOD = 26
TREND_SLOPE_LOOKBACK_BARS = 3
TREND_CONFIRMATION_BARS = 1
TREND_MIN_EMA_SPREAD_PCT = 0.03
TREND_MIN_SLOW_EMA_SLOPE_PCT = 0.02
ETF_SCORE_DIRECTION_THRESHOLD = 10.0
ETF_CHANGE_CONFIRMATION_WINDOW = 3
ETF_MIN_DIRECTIONAL_CHANGES = 1
TREND_MAX_BAR_AGE_SECONDS = 600.0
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
        })
    return completed[-240:]



def _completed_5m_bars(rows, now_ts):
    """Normalize native completed 5m SOXL candles; never synthesize from 1m bars."""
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
        if now_ts > 0 and stamp + 300.0 > now_ts:
            continue
        by_timestamp[stamp] = {
            "timestamp": stamp,
            **values,
            "volume": max(0.0, _number(row.get("volume")) or 0.0),
            "_source_exchange": str(row.get("_source_exchange") or ""),
            "_source_session": str(row.get("_source_session") or ""),
            "_cycle_key": str(row.get("_cycle_key") or ""),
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
    """Classify the latest completed 5m SOXL EMA12/26 primary direction."""
    count = len(bars)
    if count < TREND_MIN_SIGNAL_BARS:
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": f"5분봉 EMA 메인 데이터 부족({count}/{TREND_MIN_SIGNAL_BARS})",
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
            "reason": f"완료 5분봉 EMA 메인 데이터 지연({age_sec:.0f}초)",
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
            "reason": "최근 완료 5분봉에 큰 데이터 공백 — EMA 보조 진단 대기",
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
    ema_fast = fast[last_index]
    ema_slow = slow[last_index]
    prior_slow = slow[slope_index]
    if any(value is None or value <= 0 for value in (ema_fast, ema_slow, prior_slow)):
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": "5분봉 EMA 메인 계산 자료 부족",
            "diagnostics": {
                "completed_5m_bars": count,
                "trend_direction": "WAIT",
                "trend_timeframe": "5m",
            },
        }

    spread_pct = (ema_fast / ema_slow - 1.0) * 100.0
    slow_slope_pct = (ema_slow / prior_slow - 1.0) * 100.0
    latest_close = float(closes[-1])
    direction = "WAIT"
    if (
        latest_close > ema_fast
        and ema_fast > ema_slow
        and spread_pct >= TREND_MIN_EMA_SPREAD_PCT
        and slow_slope_pct >= TREND_MIN_SLOW_EMA_SLOPE_PCT
    ):
        direction = "BULLISH"
    elif (
        latest_close < ema_fast
        and ema_fast < ema_slow
        and spread_pct <= -TREND_MIN_EMA_SPREAD_PCT
        and slow_slope_pct <= -TREND_MIN_SLOW_EMA_SLOPE_PCT
    ):
        direction = "BEARISH"

    warmup_status = "MATURE" if count >= TREND_SLOW_EMA_PERIOD else "PARTIAL"
    reason = (
        f"5분봉 EMA12/EMA26 메인방향={direction} "
        f"| EMA 간격={spread_pct:+.3f}% | EMA26 기울기={slow_slope_pct:+.3f}%"
    )
    if warmup_status == "PARTIAL":
        reason += f" | EMA26 부분 워밍업({count}/{TREND_SLOW_EMA_PERIOD})"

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
        "trend_confirmation_bars": 1,
        "trend_latest_close": latest_close,
        "trend_bar_age_sec": age_sec,
        "trend_ema_warmup_status": warmup_status,
        "trend_ema_warmup_bars": count,
        "trend_ema_is_primary_engine": True,
    }
    return {"ready": True, "direction": direction, "reason": reason, "diagnostics": diagnostics}



def _etf_confirmation_direction(snapshot):
    """Use the live ETF-universe score/consensus as secondary confirmation for EMA direction."""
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
        reason = (
            f"ETF 합산점수·합의 조건 미충족(score={score if score is not None else 'N/A'}, "
            f"합의도={confidence:.1f}%, 방향={score_direction})"
        )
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


# Legacy range boxes remain diagnostics only; they cannot gate ETF-primary direction.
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
    """EMA12/26 on completed 5m SOXL bars is primary; ETF universe is secondary confirmation."""
    market = str(market or "").upper().strip()
    context = context if isinstance(context, dict) else {}
    state = dict(context.get("state") or {})
    if market != "USA":
        return {
            "status": "WAIT",
            "direction": "WAIT",
            "candidate_direction": "WAIT",
            "reason": "USA_SOXL_5M_EMA12_26_PRIMARY_V1는 USA/SOXL 전용",
            "selected_pattern": STRATEGY_ID,
            "entry_allowed": False,
            "signal_event": False,
            "state": state,
        }

    now_ts = _number(context.get("now_ts")) or 0.0
    one_minute_bars = _completed_1m_bars(bars_1m, now_ts)
    # Native 5-minute completed candles are the only EMA authority.
    # The separate 3-minute aggregation remains observation-only for box diagnostics.
    bars_5m_completed = _completed_5m_bars(bars_5m, now_ts)
    bars_3m = _completed_3m_bars(one_minute_bars, now_ts)
    ema_snapshot = _trend_snapshot(bars_5m_completed, now_ts)
    ema_direction = (
        ema_snapshot["direction"] if ema_snapshot.get("ready") else "WAIT"
    )
    etf = _etf_confirmation_direction(context.get("usa_etf_confirmation"))

    etf_flat_bypass = bool(
        etf["status"] == "READY"
        and (
            etf["change_direction"] == "FLAT"
            and etf["delta"] is not None
            and (
                etf["delta"] is not None
                and round(float(etf["delta"]), 2) == 0.0
            )
        )
    )
    etf_alignment = (
        "ALIGNED" if ema_direction in {"BULLISH", "BEARISH"} and etf["direction"] == ema_direction
        else "OPPOSED" if ema_direction in {"BULLISH", "BEARISH"} and etf["direction"] in {"BULLISH", "BEARISH"}
        else "FLAT_BYPASS" if ema_direction in {"BULLISH", "BEARISH"} and etf_flat_bypass
        else "DATA_WAIT" if etf["status"] != "READY"
        else "UNCONFIRMED"
    )

    if ema_direction not in {"BULLISH", "BEARISH"}:
        direction = "WAIT"
        status = "DATA_WAIT"
        confirmation_state = "EMA_DATA_WAIT"
    elif etf["status"] != "READY":
        direction = "WAIT"
        status = "DATA_WAIT"
        confirmation_state = "ETF_DATA_WAIT"
    elif etf_flat_bypass:
        direction = ema_direction
        status = "READY"
        confirmation_state = "BYPASS_FLAT_DELTA"
    elif etf["direction"] == ema_direction:
        direction = ema_direction
        status = "READY"
        confirmation_state = "ALIGNED"
    else:
        # ETF is a secondary confirmation only: disagreement can pause a signal,
        # but it can never reverse or replace the EMA-derived direction.
        direction = "WAIT"
        status = "WAIT"
        confirmation_state = "OPPOSED_OR_UNCONFIRMED"

    previous_direction = str(
        state.get("last_accepted_direction") or "WAIT"
    ).upper()
    if previous_direction not in {"BULLISH", "BEARISH"}:
        previous_direction = "WAIT"
    event = bool(
        direction in {"BULLISH", "BEARISH"}
        and direction != previous_direction
    )
    latest_5m_ts = (
        float(bars_5m_completed[-1]["timestamp"]) if bars_5m_completed else 0.0
    )
    latest_1m_ts = (
        float(one_minute_bars[-1]["timestamp"]) if one_minute_bars else 0.0
    )
    if event:
        state["last_accepted_direction"] = direction
        state["last_signal_timestamp"] = latest_5m_ts or now_ts
        state["last_signal_pattern"] = STRATEGY_ID

    if ema_snapshot.get("ready"):
        ema_reason = str(ema_snapshot.get("reason") or "")
    else:
        ema_reason = str(ema_snapshot.get("reason") or "완료 5분봉 EMA12/EMA26 자료 대기")
    if confirmation_state == "ALIGNED":
        etf_reason = (
            f"ETF UNIVERSE 보조확인 일치(score={etf['score']:+.2f}, "
            f"합의도={etf['confidence']:.1f}%)"
        )
    elif confirmation_state == "BYPASS_FLAT_DELTA":
        etf_reason = "ETF 보조점수 변화=0.00(보합) — 보조 필터 우회, EMA 단독 판정"
    elif confirmation_state == "OPPOSED_OR_UNCONFIRMED":
        etf_reason = (
            f"ETF 보조확인 불일치/미충족(ETF={etf['direction']}, "
            f"EMA={ema_direction}) — 방향 뒤집지 않고 WAIT"
        )
    elif confirmation_state == "ETF_DATA_WAIT":
        etf_reason = f"ETF 보조자료 미완성({etf['status']}) — 확인 전 WAIT"
    else:
        etf_reason = "EMA 메인 데이터 준비 전 — WAIT"

    reason = f"SOXL 완료 5분봉 EMA12/EMA26 메인={ema_direction} | {etf_reason}"
    if ema_snapshot.get("ready"):
        reason += f" | {ema_reason}"

    primary_box = _box_breakout_snapshot(
        bars_3m,
        timeframe_minutes=BOX_PRIMARY_TIMEFRAME_MINUTES,
        lookback_bars=BOX_PRIMARY_LOOKBACK_BARS,
        now_ts=now_ts,
        label="3분봉(관찰)",
        max_bar_age_seconds=360.0,
    )
    shadow_box = _box_breakout_snapshot(
        one_minute_bars,
        timeframe_minutes=BOX_SHADOW_TIMEFRAME_MINUTES,
        lookback_bars=BOX_SHADOW_LOOKBACK_BARS,
        now_ts=now_ts,
        label="1분봉(비교관찰)",
        max_bar_age_seconds=180.0,
    )

    diagnostics = dict(ema_snapshot.get("diagnostics") or {})
    diagnostics.update({
        "official_direction_basis": STRATEGY_ID,
        "official_direction": direction,
        "ema_role": "PRIMARY_DIRECTION_ENGINE",
        "ema_direction": ema_direction,
        "ema_alignment": etf_alignment,
        "ema_can_block_official_direction": True,
        "ema_can_be_overridden_by_etf": False,
        "trend_ema_direction": ema_direction,
        "trend_direction": ema_direction,
        "etf_confirmation_status": etf["status"],
        "etf_confirmation_state": confirmation_state,
        "etf_confirmation_bypass": etf_flat_bypass,
        "etf_score": etf["score"],
        "etf_confidence": etf["confidence"],
        "etf_score_delta": etf["delta"],
        "etf_score_direction": etf["score_direction"],
        "etf_change_direction": etf["change_direction"],
        "etf_confirmation_direction": etf["direction"],
        "etf_recent_deltas": etf["recent_deltas"],
        "etf_confirmation_reason": etf["reason"],
        "etf_role": "SECONDARY_CONFIRMATION",
        "etf_is_primary_engine": False,
        "etf_can_override_ema_direction": False,
        "ema_is_primary_engine": True,
        "ema_is_supplementary_only": False,
        "last_confirmed_direction": previous_direction,
        "trend_signal_event": event,
        "latest_5m_timestamp": latest_5m_ts,
        "completed_5m_bars": len(bars_5m_completed),
        "box_primary": primary_box,
        "box_shadow_1m20": shadow_box,
        "box_primary_is_observation_only": True,
        "box_primary_signal_gate_enabled": False,
        "box_shadow_is_observation_only": True,
    })

    current_price = (
        float(bars_5m_completed[-1]["close"]) if bars_5m_completed
        else float(one_minute_bars[-1]["close"]) if one_minute_bars else None
    )
    bucket = etf["bucket"] or "LIVE"
    etf_source = etf["source_key"] or "ETF"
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
            f"USA:{STRATEGY_ID}:{int(latest_5m_ts)}:{bucket}:{etf_source}:{direction}"
            if latest_5m_ts > 0 else f"USA:{STRATEGY_ID}:{bucket}:{direction}"
        ),
        "state": state,
        "score": etf["score"],
        "confidence": etf["confidence"],
        "current_price": current_price,
        "latest_1m_timestamp": latest_1m_ts,
        "latest_5m_timestamp": latest_5m_ts,
        "confidence_basis": "EMA12_26_PRIMARY_WITH_ETF_SECONDARY_CONFIRMATION",
        "diagnostics": diagnostics,
    }
