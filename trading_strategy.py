"""Completed 5-minute EMA trend-only direction strategy for USA / SOXL."""
from __future__ import annotations

from math import isfinite

VERSION = "12.23.01"
STRATEGY_ID = "EMA_TREND_12_26_V1"

# One deliberately slow, single-source trend model.
TREND_TIMEFRAME_MINUTES = 5
TREND_FAST_EMA_PERIOD = 12
TREND_SLOW_EMA_PERIOD = 26
TREND_SLOPE_LOOKBACK_BARS = 3
TREND_CONFIRMATION_BARS = 2
TREND_MIN_EMA_SPREAD_PCT = 0.03
TREND_MIN_SLOW_EMA_SLOPE_PCT = 0.02
TREND_MAX_BAR_AGE_SECONDS = 900.0
TREND_MIN_COMPLETED_BARS = (
    TREND_SLOW_EMA_PERIOD + TREND_SLOPE_LOOKBACK_BARS + 1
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
    """EMA seeded from a period-length SMA to reduce first-value bias."""
    if len(values) < period:
        return [None] * len(values)
    result = [None] * len(values)
    seed_index = period - 1
    result[seed_index] = sum(values[:period]) / period
    alpha = 2.0 / (period + 1.0)
    for index in range(period, len(values)):
        result[index] = (
            values[index] * alpha
            + result[index - 1] * (1.0 - alpha)
        )
    return result


def _trend_snapshot(bars, now_ts):
    """Evaluate only 5m EMA alignment, slope and completed-bar confirmation."""
    count = len(bars)
    if count < TREND_MIN_COMPLETED_BARS:
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": (
                f"완료 5분봉 부족({count}/{TREND_MIN_COMPLETED_BARS})"
            ),
            "diagnostics": {
                "completed_5m_bars": count,
                "trend_direction": "WAIT",
                "trend_timeframe": "5m",
                "trend_fast_ema_period": TREND_FAST_EMA_PERIOD,
                "trend_slow_ema_period": TREND_SLOW_EMA_PERIOD,
                "trend_confirmation_bars": TREND_CONFIRMATION_BARS,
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
            "reason": "EMA 추세 준비 데이터 부족",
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
    }
    return {
        "ready": True,
        "direction": direction,
        "reason": reason,
        "diagnostics": diagnostics,
    }


def evaluate_strategy(market, bars_1m, bars_5m, context):
    """Official USA direction uses only completed 5m EMA trend."""
    market = str(market or "").upper().strip()
    context = context if isinstance(context, dict) else {}
    state = dict(context.get("state") or {})
    if market != "USA":
        return {
            "status": "WAIT",
            "direction": "WAIT",
            "candidate_direction": "WAIT",
            "reason": "EMA_TREND_12_26_V1는 USA/SOXL 전용",
            "selected_pattern": STRATEGY_ID,
            "entry_allowed": False,
            "signal_event": False,
            "state": state,
        }

    now_ts = _number(context.get("now_ts")) or 0.0
    bars = _completed_5m_bars(bars_5m, now_ts)
    snapshot = _trend_snapshot(bars, now_ts)
    direction = snapshot["direction"] if snapshot["ready"] else "WAIT"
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

    status = "READY" if snapshot["ready"] else "DATA_WAIT"
    diagnostics = dict(snapshot.get("diagnostics") or {})
    diagnostics["last_confirmed_direction"] = previous_direction
    diagnostics["trend_signal_event"] = event

    latest_ts = float(bars[-1]["timestamp"]) if bars else 0.0
    return {
        "status": status,
        "direction": direction,
        "candidate_direction": direction,
        "previous_direction": previous_direction,
        "signal_event": event,
        "entry_allowed": event,
        "trade_cycle_event": False,
        "selected_pattern": STRATEGY_ID,
        "reason": snapshot["reason"],
        "source_key": (
            f"USA:{STRATEGY_ID}:5m:{int(latest_ts)}:{direction}"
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