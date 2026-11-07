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
    prior_direction: Any = "NEUTRAL",
) -> dict:
    """Confirm a 5m close-only break of the level between an ordered LH/HL pair.

    A break in the saved direction is BOS (continuation); a break against it is
    CHoCH (reversal). If the process missed the exact crossing candle, an opposite
    saved direction may still reverse once the latest completed close is beyond
    the level. A same-direction saved state prevents repeated events.
    """
    result = {
        "direction": "NEUTRAL",
        "event": "NONE",
        "event_type": "NONE",
        "prior_direction": "NEUTRAL",
        "structure_bias": "MIXED",
        "prior_swing_high": None,
        "swing_high": None,
        "prior_swing_low": None,
        "swing_low": None,
        "higher_high": False,
        "lower_high": False,
        "higher_low": False,
        "lower_low": False,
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
        prior_dir = normalize_bos_direction(prior_direction)
        result["prior_direction"] = prior_dir

        if len(highs) < 2 or len(lows) < 2 or min(prev_close, close) <= 0:
            result["reason"] = "확정 Pivot 또는 완료 종가 부족"
            return result

        prior_high, swing_high = highs[-2], highs[-1]
        prior_low, swing_low = lows[-2], lows[-1]
        higher_high = swing_high[1] > prior_high[1]
        lower_high = swing_high[1] < prior_high[1]
        higher_low = swing_low[1] > prior_low[1]
        lower_low = swing_low[1] < prior_low[1]

        result.update({
            "prior_swing_high": prior_high[1],
            "swing_high": swing_high[1],
            "prior_swing_low": prior_low[1],
            "swing_low": swing_low[1],
            "higher_high": bool(higher_high),
            "lower_high": bool(lower_high),
            "higher_low": bool(higher_low),
            "lower_low": bool(lower_low),
            "structure_bias": (
                "BULLISH" if higher_high and higher_low
                else "BEARISH" if lower_high and lower_low
                else "MIXED"
            ),
        })

        # Bearish structure: previous high -> intervening support -> lower high.
        bearish_supports = [
            pivot for pivot in lows
            if prior_high[0] < pivot[0] < swing_high[0]
        ]
        # Bullish structure: previous low -> intervening resistance -> higher low.
        bullish_resistances = [
            pivot for pivot in highs
            if prior_low[0] < pivot[0] < swing_low[0]
        ]
        bearish_level = bearish_supports[-1][1] if bearish_supports else None
        bullish_level = bullish_resistances[-1][1] if bullish_resistances else None

        result.update({
            "bearish_break_level": bearish_level,
            "bullish_break_level": bullish_level,
        })

        bearish_threshold = (
            bearish_level * (1.0 - buffer / 100.0)
            if bearish_level is not None else None
        )
        bullish_threshold = (
            bullish_level * (1.0 + buffer / 100.0)
            if bullish_level is not None else None
        )

        # Crossing is based on completed CLOSE values, never wick touches.
        # If the last observed close already crossed while the persisted direction
        # is opposite, accept the reversal once instead of waiting for a second cross.
        bearish_cross = bool(
            lower_high
            and bearish_threshold is not None
            and close < bearish_threshold
            and (prev_close >= bearish_threshold or prior_dir != "BEARISH")
        )
        bullish_cross = bool(
            higher_low
            and bullish_threshold is not None
            and close > bullish_threshold
            and (prev_close <= bullish_threshold or prior_dir != "BULLISH")
        )

        if bearish_cross and bullish_cross:
            result["reason"] = "상·하방 구조 돌파가 동시에 계산되어 확정 보류"
            return result

        if bearish_cross:
            event_type = "CHoCH" if prior_dir == "BULLISH" else "BOS"
            result.update({
                "direction": "BEARISH",
                "event": f"BEARISH_{event_type.upper()}",
                "event_type": event_type.upper(),
                "break_level": bearish_level,
                "reason": (
                    f"{'CHoCH 추세 반전' if event_type == 'CHoCH' else 'BOS 구조 하향 돌파'}: "
                    f"Lower High {swing_high[1]:.4f} < {prior_high[1]:.4f} "
                    f"형성 후 중간 지지 {bearish_level:.4f} 완료봉 종가 이탈"
                ),
            })
        elif bullish_cross:
            event_type = "CHoCH" if prior_dir == "BEARISH" else "BOS"
            result.update({
                "direction": "BULLISH",
                "event": f"BULLISH_{event_type.upper()}",
                "event_type": event_type.upper(),
                "break_level": bullish_level,
                "reason": (
                    f"{'CHoCH 추세 반전' if event_type == 'CHoCH' else 'BOS 구조 상향 돌파'}: "
                    f"Higher Low {swing_low[1]:.4f} > {prior_low[1]:.4f} "
                    f"형성 후 중간 저항 {bullish_level:.4f} 완료봉 종가 돌파"
                ),
            })
        elif lower_high and bearish_level is not None:
            result["reason"] = (
                f"Lower High 구조 형성 — 중간 지지 {bearish_level:.4f} 종가 이탈 대기"
            )
        elif higher_low and bullish_level is not None:
            result["reason"] = (
                f"Higher Low 구조 형성 — 중간 저항 {bullish_level:.4f} 종가 돌파 대기"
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
