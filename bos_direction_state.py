"""Pure helpers for the 5-minute BOS final-direction authority."""

from typing import Any, Iterable, Sequence


_VALID_DIRECTIONS = {"BULLISH", "BEARISH"}
_ENTRY_STATUSES = {"CONFIRMED", "ACTIVE"}


def normalize_bos_direction(value: Any) -> str:
    direction = str(value or "").upper().strip()
    return direction if direction in _VALID_DIRECTIONS else "NEUTRAL"


def evaluate_bos_structure(
    pivots_high: Sequence[tuple[int, float]],
    pivots_low: Sequence[tuple[int, float]],
    previous_close: float,
    latest_close: float,
    buffer_pct: float = 0.0,
) -> dict:
    """Confirm BOS only when the ordered HL/LH structure's intervening level breaks."""
    result = {
        "direction": "NEUTRAL",
        "event": "NONE",
        "prior_swing_high": None,
        "swing_high": None,
        "prior_swing_low": None,
        "swing_low": None,
        "lower_high": False,
        "higher_low": False,
        "bearish_break_level": None,
        "bullish_break_level": None,
        "break_level": None,
        "reason": "스윙 구조 돌파 대기",
    }
    try:
        highs = sorted(
            ((int(i), float(price)) for i, price in pivots_high if float(price) > 0),
            key=lambda item: item[0],
        )
        lows = sorted(
            ((int(i), float(price)) for i, price in pivots_low if float(price) > 0),
            key=lambda item: item[0],
        )
        prev_close = float(previous_close)
        close = float(latest_close)
        buffer = max(0.0, min(2.0, float(buffer_pct)))
        if len(highs) < 2 or len(lows) < 2 or min(prev_close, close) <= 0:
            result["reason"] = "확정 Pivot 또는 완료 종가 부족"
            return result

        prior_high, swing_high = highs[-2], highs[-1]
        prior_low, swing_low = lows[-2], lows[-1]
        result.update({
            "prior_swing_high": prior_high[1],
            "swing_high": swing_high[1],
            "prior_swing_low": prior_low[1],
            "swing_low": swing_low[1],
        })

        # A valid bearish sequence is prior high -> intervening support -> lower high.
        bearish_supports = [
            pivot for pivot in lows
            if prior_high[0] < pivot[0] < swing_high[0]
        ]
        # A valid bullish sequence is prior low -> intervening resistance -> higher low.
        bullish_resistances = [
            pivot for pivot in highs
            if prior_low[0] < pivot[0] < swing_low[0]
        ]
        lower_high = bool(bearish_supports) and swing_high[1] < prior_high[1]
        higher_low = bool(bullish_resistances) and swing_low[1] > prior_low[1]
        bearish_level = bearish_supports[-1][1] if bearish_supports else None
        bullish_level = bullish_resistances[-1][1] if bullish_resistances else None

        result.update({
            "lower_high": bool(lower_high),
            "higher_low": bool(higher_low),
            "bearish_break_level": bearish_level,
            "bullish_break_level": bullish_level,
        })

        bearish_cross = bool(
            lower_high
            and bearish_level is not None
            and prev_close >= bearish_level * (1.0 - buffer / 100.0)
            and close < bearish_level * (1.0 - buffer / 100.0)
        )
        bullish_cross = bool(
            higher_low
            and bullish_level is not None
            and prev_close <= bullish_level * (1.0 + buffer / 100.0)
            and close > bullish_level * (1.0 + buffer / 100.0)
        )

        if bearish_cross and bullish_cross:
            result["reason"] = "상·하방 구조 돌파가 동시에 계산되어 확정 보류"
            return result
        if bearish_cross:
            result.update({
                "direction": "BEARISH",
                "event": "BEARISH_BOS",
                "break_level": bearish_level,
                "reason": (
                    f"Lower High {swing_high[1]:.4f} < {prior_high[1]:.4f} "
                    f"형성 후 중간 지지 {bearish_level:.4f} 종가 하향 이탈"
                ),
            })
        elif bullish_cross:
            result.update({
                "direction": "BULLISH",
                "event": "BULLISH_BOS",
                "break_level": bullish_level,
                "reason": (
                    f"Higher Low {swing_low[1]:.4f} > {prior_low[1]:.4f} "
                    f"형성 후 중간 저항 {bullish_level:.4f} 종가 상향 돌파"
                ),
            })
        elif lower_high:
            result["reason"] = (
                f"Lower High 구조 형성 — 중간 지지 {bearish_level:.4f} 이탈 대기"
            )
        elif higher_low:
            result["reason"] = (
                f"Higher Low 구조 형성 — 중간 저항 {bullish_level:.4f} 돌파 대기"
            )
        return result
    except (TypeError, ValueError, IndexError):
        result["reason"] = "BOS Pivot/종가 값 검증 실패"
        return result


def is_bos_entry_allowed(status: Any, bos_direction: Any, entry_direction: Any) -> bool:
    """Entry is permitted only for a fresh/active BOS direction that matches GainzAlgo."""
    return bool(
        str(status or "").upper().strip() in _ENTRY_STATUSES
        and normalize_bos_direction(bos_direction) in _VALID_DIRECTIONS
        and normalize_bos_direction(bos_direction) == normalize_bos_direction(entry_direction)
    )


def apply_bos_final_direction(result: dict, enabled: bool = True) -> dict:
    """Keep Quant as diagnostics; expose BOS as the sole final direction when enabled."""
    out = dict(result or {})
    candidate = normalize_bos_direction(
        out.get("EMA520_CANDIDATE_DIRECTION")
        or out.get("TREND_DIRECTION")
        or out.get("FINAL_SIGNAL_DIRECTION")
        or out.get("SIGNAL")
    )
    out["EMA520_CANDIDATE_DIRECTION"] = candidate
    bos_direction = normalize_bos_direction(out.get("SWING_BOS_5M_DIRECTION"))
    status = str(out.get("SWING_BOS_5M_STATUS") or "WAIT").upper().strip()
    if enabled:
        final_direction = bos_direction
        authority = "SWING_BOS_5M"
    else:
        final_direction = candidate
        authority = "EMA520_QUANT_ROLLBACK"
    out["BOS_FINAL_DIRECTION"] = final_direction
    out["BOS_FINAL_DIRECTION_ENABLED"] = bool(enabled)
    out["BOS_DIRECTION_AUTHORITY"] = authority
    out["BOS_FINAL_DIRECTION_STATUS"] = status
    out["BOS_ENTRY_ALLOWED"] = bool(
        enabled and status in _ENTRY_STATUSES and bos_direction in _VALID_DIRECTIONS
    )
    if enabled:
        out["TREND_DIRECTION"] = final_direction
        out["FINAL_SIGNAL_DIRECTION"] = final_direction
        out["SIGNAL"] = final_direction
        out["SCORE"] = 1 if final_direction == "BULLISH" else -1 if final_direction == "BEARISH" else 0
    return out
