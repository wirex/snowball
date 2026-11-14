"""Helpers for Google Sheets whipsaw observation records.

This module does not import broker APIs or alter trading decisions. Call
``record_whipsaw_observation`` only from the completed-bar runtime observer.
"""
from __future__ import annotations

import threading
from datetime import datetime
from math import isfinite
from typing import Any, Mapping, Optional
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
MARKET_TYPE = "EMA520_WHIPSAW_OBS"
SHEET_NAME = "WHIPSAW_OBSERVATION"
HEADERS = (
    "TIMESTAMP_KST", "MARKET", "SESSION_DATE", "SESSION", "MARKET_TYPE",
    "EVENT_KEY", "BAR_KEY", "PREVIOUS_DIRECTION", "CANDIDATE_DIRECTION",
    "FLIPS_IN_WINDOW", "WHIPSAWS_IN_WINDOW", "WINDOW_MINUTES",
    "EMA5_EMA20_GAP_PCT", "EMA20_SLOPE_PCT", "ATR_PCT", "RVOL",
    "BREAKOUT_5BAR", "BOS_STATUS", "BOS_DIRECTION", "OBSERVATION_REASON",
)
_APPEND_LOCK = threading.Lock()


def _text(value: Any, limit: int = 240) -> str:
    return " ".join(str(value or "").split())[:limit]


def _number(value: Any) -> Optional[float]:
    try:
        result = float(value)
        return result if isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def build_whipsaw_observation_row(
    *, market: str, session_date: str, session: str,
    event: Mapping[str, Any], whipsaw_state: Mapping[str, Any],
    metrics: Optional[Mapping[str, Any]] = None,
    observed_at: Optional[datetime] = None,
) -> Optional[list[Any]]:
    """Build a sheet row for one confirmed direction flip; never drives orders."""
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

    event_key = _text(
        event.get("event_key") or f"{market}:{session_date}:{bar_key}:{previous}>{candidate}", 120
    )
    flips = max(0, int(_number(whipsaw_state.get("flip_count_10m")) or 0))
    whipsaws = max(0, int(_number(whipsaw_state.get("whipsaw_count_10m")) or 0))
    window = max(1, int(_number(metrics.get("window_minutes")) or 10))
    reason = _text(
        whipsaw_state.get("shutdown_reason") or metrics.get("hold_reason")
        or f"관찰 기록: 최근 {window}분 방향 전환 {flips}회, 휩소 {whipsaws}회",
        500,
    )
    now = observed_at or datetime.now(KST)
    now = now.replace(tzinfo=KST) if now.tzinfo is None else now.astimezone(KST)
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


def get_or_create_whipsaw_worksheet(spreadsheet: Any) -> Any:
    """Return the dedicated sheet, creating it with headers if absent."""
    try:
        worksheet = spreadsheet.worksheet(SHEET_NAME)
    except Exception:
        worksheet = spreadsheet.add_worksheet(
            title=SHEET_NAME, rows=1000, cols=len(HEADERS)
        )
    try:
        first_row = worksheet.row_values(1)
    except Exception:
        first_row = []
    if not first_row:
        worksheet.append_row(list(HEADERS), value_input_option="USER_ENTERED")
    elif tuple(first_row[:len(HEADERS)]) != HEADERS:
        raise ValueError(f"{SHEET_NAME} has an unexpected header row")
    return worksheet


def append_whipsaw_observation(worksheet: Any, row: list[Any]) -> bool:
    """Append a valid row once per event key; safe to retry after repeated polls."""
    if not worksheet or not isinstance(row, list) or len(row) != len(HEADERS):
        return False
    event_key = str(row[HEADERS.index("EVENT_KEY")] or "").strip()
    if not event_key:
        return False
    with _APPEND_LOCK:
        keys = worksheet.col_values(HEADERS.index("EVENT_KEY") + 1)
        if event_key in keys:
            return False
        worksheet.append_row(row, value_input_option="USER_ENTERED")
    return True


def record_whipsaw_observation(
    spreadsheet: Any, *, market: str, session_date: str, session: str,
    event: Mapping[str, Any], whipsaw_state: Mapping[str, Any],
    metrics: Optional[Mapping[str, Any]] = None,
    observed_at: Optional[datetime] = None,
) -> bool:
    """Prepare and append one observation row to the dedicated worksheet."""
    row = build_whipsaw_observation_row(
        market=market, session_date=session_date, session=session,
        event=event, whipsaw_state=whipsaw_state, metrics=metrics,
        observed_at=observed_at,
    )
    if row is None:
        return False
    worksheet = get_or_create_whipsaw_worksheet(spreadsheet)
    return append_whipsaw_observation(worksheet, row)
