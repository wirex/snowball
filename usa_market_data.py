# -*- coding: utf-8 -*-
"""Data-only KIS OHLC normalization helpers for Vertex Detection V3."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from usa_market_time import usa_session_from_kst


def _number(value, default=None):
    try:
        if value is None:
            return default
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _pct_change(current, reference):
    current = _number(current)
    reference = _number(reference)
    if current is None or reference is None or reference <= 0:
        return None
    return (current / reference - 1.0) * 100.0


def usa_market_cycle_key(timestamp):
    """Return the KST trade-cycle key for DAY/PREMARKET/REGULAR/AFTER bars."""
    stamp = _number(timestamp)
    if stamp is None:
        return ""
    local_kst = datetime.fromtimestamp(stamp, timezone.utc).astimezone(ZoneInfo("Asia/Seoul"))
    session = usa_session_from_kst(local_kst)
    if session not in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
        return ""
    trade_date = local_kst.date()
    if session in {"REGULAR", "AFTER"} and local_kst.hour < 10:
        trade_date -= timedelta(days=1)
    return trade_date.isoformat()





def _usa_regular_close_clock(session_date):
    """Return standard or known early U.S. equity close time."""
    day = session_date.date() if isinstance(session_date, datetime) else session_date
    first_november = datetime(day.year, 11, 1)
    thanksgiving = first_november + timedelta(days=(3 - first_november.weekday()) % 7 + 21)
    black_friday = (thanksgiving + timedelta(days=1)).date()
    if day == black_friday or (day.month == 12 and day.day == 24 and day.weekday() < 4):
        return (13, 0)
    return (16, 0)








def build_usa_intraday_snapshot_from_bars(bars, now_ts=None, bar_interval_minutes=1,
                                          source="KIS", trend_history_bars=None):
    """Normalize completed KIS OHLC bars; never calculate indicators or direction."""
    now_value = float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    interval_minutes = max(1, int(_number(bar_interval_minutes, 1)))
    interval_seconds = interval_minutes * 60.0
    normalized = []
    for item in list(bars or []):
        if not isinstance(item, dict):
            continue
        stamp = _number(item.get("timestamp"))
        close = _number(item.get("close"))
        if stamp is None or close is None or close <= 0 or stamp + interval_seconds > now_value:
            continue
        high = _number(item.get("high"), close)
        low = _number(item.get("low"), close)
        open_price = _number(item.get("open"), close)
        volume = _number(item.get("volume"), 0.0) or 0.0
        normalized.append({"timestamp": stamp,
                           "open": open_price if open_price is not None else close,
                           "high": max(close, high if high is not None else close),
                           "low": min(close, low if low is not None else close),
                           "close": close, "volume": max(0.0, volume)})
    by_timestamp = {row["timestamp"]: row for row in normalized}
    normalized = [by_timestamp[key] for key in sorted(by_timestamp)][-1600:]
    if not normalized:
        raise ValueError(f"{source} completed {interval_minutes}m candles unavailable")
    latest_row = normalized[-1]
    latest_ts = float(latest_row["timestamp"])
    latest_ny = datetime.fromtimestamp(latest_ts, timezone.utc).astimezone(ZoneInfo("America/New_York"))
    latest_date = latest_ny.date()
    regular_close_by_date = {}
    for row in normalized:
        row_ny = datetime.fromtimestamp(row["timestamp"], timezone.utc).astimezone(ZoneInfo("America/New_York"))
        if (9, 30) <= (row_ny.hour, row_ny.minute) < _usa_regular_close_clock(row_ny.date()):
            regular_close_by_date[row_ny.date()] = row
    if (latest_ny.hour, latest_ny.minute) >= _usa_regular_close_clock(latest_date):
        ref_row = regular_close_by_date.get(latest_date)
        ref_source = "same_session_regular_close"
    else:
        prior_dates = [day for day in regular_close_by_date if day < latest_date]
        ref_row = regular_close_by_date[max(prior_dates)] if prior_dates else None
        ref_source = "previous_regular_session_close"
    previous_close = ref_row["close"] if ref_row else None
    if ref_row is None:
        ref_source = "unavailable"
    latest = float(latest_row["close"])
    return {
        "last": latest,
        "previous_close": previous_close,
        "previous_close_source": ref_source,
        "day_change_pct": _pct_change(latest, previous_close),
        "change_1m_pct": _pct_change(latest, normalized[-2]["close"]) if len(normalized) > 1 and latest_ts - normalized[-2]["timestamp"] <= max(90.0, interval_seconds * 1.5) else None,
        "change_5m_pct": None,
        "change_15m_pct": None,
        "change_60m_pct": None,
        "change_120m_pct": None,
        "volume": float(latest_row.get("volume") or 0.0),
        "timestamp": latest_ts,
        "age_sec": max(0.0, now_value - (latest_ts + interval_seconds)),
        "completed_bars": len(normalized),
        "trend": {},
        "trend_score": None,
        "trend_direction": None,
        "source": str(source or "KIS"),
        "source_frequency": f"{interval_minutes}m",
    }
