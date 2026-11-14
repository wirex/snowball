"""Pure helpers for recording completed-bar EMA whipsaw observations.

This module deliberately has no broker or order dependencies. The runtime can
pass a confirmed flip plus the result of ``update_ema_whipsaw_state`` to build a
Google Sheets row without affecting direction or execution.
"""
from __future__ import annotations

from datetime import datetime
from math import isfinite
from typing import Any, Mapping, Optional
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
MARKET_TYPE = "EMA520_WHIPSAW_OBS"
SHEET_NAME = "WHIPSAW_OBSERVATION"
HEADERS = (
    "TIMESTAMP_KST",
    "MARKET",
    "SESSION_DATE",
    "SESSION",
    "MARKET_TYPE",
    "EVENT_KEY",
    "BAR_KEY",
    "PREVIOUS_DIRECTION",
    "CANDIDATE_DIRECTION",
    "FLIPS_IN_WINDOW",
    "WHIPSAWS_IN_WINDOW",
    "WINDOW_MINUTES",
    "EMA5_EMA20_GAP_PCT",
    "EMA20_SLOPE_PCT",
    "ATR_PCT",
    "RVOL",
    "BREAKOUT_5BAR",
    "BOS_STATUS",
    "BOS_DIRECTION",
    "OBSERVATION_REASON",
)


def _text(value: Any, limit: int = 240) -> str:
    return " ".join(str(value or "").split())[:limit]


def _number(value: Any) -> Optional[float]:
    try:
        result = float(value)
        return result if isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def build_whipsaw_observation_row(
    *,
    market: str,
    session_date: str,
    session: str,
    event: Mapping[str, Any],
    whipsaw_state: Mapping[str, Any],
    metrics: Optional[Mapping[str, Any]] = None,
    observed_at: Optional[datetime] = None,
) -> Optional[list[Any]]:
    """Return a sheet row for one confirmed direction flip, or ``None`` if invalid.

    This is an audit/observation record only. It never approves, suppresses, or
    submits an order. Callers should de-duplicate by the returned EVENT_KEY.
    """
    market = _text(market, 8).upper()
    if market not in ("KOR", "USA"):
        return None
    event = event if isinstance(event, Mapping) else {}
    whipsaw_state = whipsaw_state if isinstance(whipsaw_state, Mapping) else {}
    metrics = metrics if isinstance(metrics, Mapping) else {}

    previous = _text(event.get("from"), 16).upper()
    candidate = _text(event.get("to"), 16).upper()
    bar_key = _text(event.get("bar_key"), 32)
    if previous not in ("BULLISH", "BEARISH") or candidate not in ("BULLISH", "BEARISH"):
        return None
    if previous == candidate or not bar_key:
        return None

    event_key = _text(event.get("event_key") or f"{market}:{session_date}:{bar_key}:{previous}>{candidate}", 120)
    flips = max(0, int(_number(whipsaw_state.get("flip_count_10m")) or 0))
    whipsaws = max(0, int(_number(whipsaw_state.get("whipsaw_count_10m")) or 0))
    window = max(1, int(_number(metrics.get("window_minutes")) or 10))
    reason = _text(
        whipsaw_state.get("shutdown_reason")
        or metrics.get("hold_reason")
        or (f"관찰 기록: 최근 {window}분 방향 전환 {flips}회, 휩소 {whipsaws}회"),
        500,
    )
    now = observed_at or datetime.now(KST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=KST)
    else:
        now = now.astimezone(KST)

    values = {
        "TIMESTAMP_KST": now.isoformat(timespec="seconds"),
        "MARKET": market,
        "SESSION_DATE": _text(session_date, 24),
        "SESSION": _text(session, 16).upper(),
        "MARKET_TYPE": MARKET_TYPE,
        "EVENT_KEY": event_key,
        "BAR_KEY": bar_key,
        "PREVIOUS_DIRECTION": previous,
        "CANDIDATE_DIRECTION": candidate,
        "FLIPS_IN_WINDOW": flips,
        "WHIPSAWS_IN_WINDOW": whipsaws,
        "WINDOW_MINUTES": window,
        "EMA5_EMA20_GAP_PCT": _number(metrics.get("ema_gap_pct")),
        "EMA20_SLOPE_PCT": _number(metrics.get("ema20_slope_pct")),
        "ATR_PCT": _number(metrics.get("atr_pct")),
        "RVOL": _number(metrics.get("relative_volume")),
        "BREAKOUT_5BAR": bool(metrics.get("prior_5bar_breakout", False)),
        "BOS_STATUS": _text(metrics.get("bos_status") or "UNKNOWN", 16).upper(),
        "BOS_DIRECTION": _text(metrics.get("bos_direction") or "NEUTRAL", 16).upper(),
        "OBSERVATION_REASON": reason,
    }
    return [values[name] for name in HEADERS]


def append_whipsaw_observation(worksheet: Any, row: list[Any]) -> bool:
    """Append a prepared observation row to a WHIPSAW_OBSERVATION worksheet.

    The caller owns worksheet lookup, authentication, retries, and de-duplication.
    """
    if not worksheet or not isinstance(row, list) or len(row) != len(HEADERS):
        return False
    worksheet.append_row(row, value_input_option="USER_ENTERED")
    return True
