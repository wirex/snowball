"""One-minute KODEX 200 flash-crash detector.

This module only classifies completed KRX ETF candles. It never sends orders.
A confirmed signal is consumed by the KOR risk-exit path in market_regime_runtime.
"""
from __future__ import annotations

from statistics import median
from typing import Any, Mapping


MIN_BARS = 20
MAX_GAP_SECONDS = 90.0


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _pct(current: float, previous: float) -> float | None:
    if previous <= 0:
        return None
    return (current / previous - 1.0) * 100.0


def _ema(values: list[float], period: int) -> float:
    alpha = 2.0 / (period + 1.0)
    value = values[0]
    for item in values[1:]:
        value = alpha * item + (1.0 - alpha) * value
    return value


def evaluate_kor_flash_crash(
    bars: list[Mapping[str, Any]] | None,
    profile: str = "KOR",
) -> dict[str, Any]:
    """Evaluate completed 1m ETF bars using a market-specific downside profile.

    KOR thresholds are tuned for KODEX 200. USA thresholds are faster and are
    intended for SOXX/QQQ market-risk context, not for scoring individual
    leveraged ETF candles. This module never sends orders.
    """
    profile = str(profile or "KOR").upper().strip()
    if profile not in {"KOR", "USA"}:
        profile = "KOR"
    rows: list[dict[str, float]] = []
    for item in list(bars or [])[-240:]:
        if not isinstance(item, Mapping):
            continue
        timestamp = _finite(item.get("timestamp"))
        close = _finite(item.get("close"))
        high = _finite(item.get("high"))
        low = _finite(item.get("low"))
        volume = _finite(item.get("volume"))
        if timestamp is None or close is None or close <= 0:
            continue
        rows.append({
            "timestamp": timestamp,
            "close": close,
            "high": max(close, high if high is not None else close),
            "low": min(close, low if low is not None else close),
            "volume": max(0.0, volume if volume is not None else 0.0),
        })

    rows.sort(key=lambda row: row["timestamp"])
    if len(rows) < MIN_BARS:
        return {
            "ready": False, "warning": False, "confirmed": False,
            "recovered": False, "reason": f"완료 1분봉 부족({len(rows)}/{MIN_BARS})",
            "bars": len(rows),
        }

    # Do not bridge missing or repeated bars when measuring fast price changes.
    recent = rows[-6:]
    gaps = [
        recent[index]["timestamp"] - recent[index - 1]["timestamp"]
        for index in range(1, len(recent))
    ]
    if any(gap <= 0 or gap > MAX_GAP_SECONDS for gap in gaps):
        return {
            "ready": False, "warning": False, "confirmed": False,
            "recovered": False, "reason": "최근 완료 1분봉 공백 — 급락 판정 보류",
            "bars": len(rows),
        }

    closes = [row["close"] for row in rows]
    current = rows[-1]
    change_1m = _pct(closes[-1], closes[-2])
    change_3m = _pct(closes[-1], closes[-4])
    change_5m = _pct(closes[-1], closes[-6])
    if change_1m is None or change_3m is None or change_5m is None:
        return {
            "ready": False, "warning": False, "confirmed": False,
            "recovered": False, "reason": "가격 기준 데이터 부족",
            "bars": len(rows),
        }

    ema5 = _ema(closes[-20:], 5)
    ema12 = _ema(closes[-30:], 12)
    below_ema5 = current["close"] < ema5
    below_ema12 = current["close"] < ema12

    prior_lows = [row["low"] for row in rows[-6:-1]]
    lower_low = bool(prior_lows and current["low"] < min(prior_lows))
    recent_high = max(row["high"] for row in rows[-16:])
    drawdown_15m = _pct(current["close"], recent_high) or 0.0

    previous_volumes = [
        row["volume"] for row in rows[-21:-1] if row["volume"] > 0
    ]
    volume_ratio = None
    if current["volume"] > 0 and len(previous_volumes) >= 5:
        baseline = median(previous_volumes)
        if baseline > 0:
            volume_ratio = current["volume"] / baseline

    # Yellow/amber observation: it does not place or request an order.
    if profile == "USA":
        warning = bool(
            below_ema5 and (
                change_3m <= -0.20
                or change_5m <= -0.35
                or drawdown_15m <= -0.55
            )
        )
        # SOXX/QQQ typically move less than a 3x leveraged ETF. Use the
        # unleveraged semiconductor ETF's own completed candles with tighter
        # thresholds so the protective signal is early but not noise-only.
        emergency = bool(
            change_3m <= -0.90
            or change_5m <= -1.30
            or (change_1m <= -0.55 and lower_low)
        )
        structure_break = bool(
            change_3m <= -0.45 and lower_low and below_ema5
        )
        extended_drop = bool(
            change_5m <= -0.70
            and drawdown_15m <= -0.90
            and below_ema5
        )
        volume_break = bool(
            change_1m <= -0.30
            and lower_low
            and below_ema5
            and volume_ratio is not None
            and volume_ratio >= 1.7
        )
    else:
        warning = bool(
            below_ema5 and (
                change_3m <= -0.30
                or change_5m <= -0.50
                or drawdown_15m <= -0.75
            )
        )
        # Red confirmation is intentionally faster than the standard 2-sample
        # BULLISH/BEARISH direction reversal rule.
        emergency = bool(
            change_3m <= -1.00
            or change_5m <= -1.50
            or (change_1m <= -0.65 and lower_low)
        )
        structure_break = bool(
            change_3m <= -0.55 and lower_low and below_ema5
        )
        extended_drop = bool(
            change_5m <= -0.80
            and drawdown_15m <= -1.00
            and below_ema5
        )
        volume_break = bool(
            change_1m <= -0.35
            and lower_low
            and below_ema5
            and volume_ratio is not None
            and volume_ratio >= 1.8
        )
    confirmed = emergency or structure_break or extended_drop or volume_break

    # Release a market-specific risk lock only after price has reclaimed EMA5
    # with positive short-horizon momentum on three completed candles.
    recovery_checks = []
    for index in range(len(closes) - 3, len(closes)):
        sample = closes[max(0, index - 19):index + 1]
        recovery_checks.append(closes[index] > _ema(sample, 5))
    recovered = bool(
        len(recovery_checks) == 3
        and all(recovery_checks)
        and change_3m >= 0.15
        and change_5m >= -0.15
    )

    reasons = []
    if emergency:
        reasons.append("급격한 가격 충격")
    if structure_break:
        reasons.append("3분 하락 + 직전 저점 이탈 + EMA5 하회")
    if extended_drop:
        reasons.append("5분 급락 + 15분 고점 대비 낙폭 + EMA5 하회")
    if volume_break:
        reasons.append("거래량 급증 동반 저점 이탈")
    if not reasons and warning:
        reasons.append("단기 하락 및 EMA5 하회")
    if not reasons:
        reasons.append("급락 확정 조건 미충족")

    return {
        "ready": True,
        "profile": profile,
        "warning": warning,
        "confirmed": confirmed,
        "emergency": emergency,
        "recovered": recovered,
        "reason": " / ".join(reasons),
        "timestamp": current["timestamp"],
        "source_key": str(int(current["timestamp"])),
        "price": current["close"],
        "change_1m_pct": round(change_1m, 4),
        "change_3m_pct": round(change_3m, 4),
        "change_5m_pct": round(change_5m, 4),
        "drawdown_15m_pct": round(drawdown_15m, 4),
        "volume_ratio": round(volume_ratio, 3) if volume_ratio is not None else None,
        "ema5": round(ema5, 4),
        "ema12": round(ema12, 4),
        "below_ema5": below_ema5,
        "below_ema12": below_ema12,
        "lower_low": lower_low,
        "bars": len(rows),
    }
