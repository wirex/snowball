"""Single source of truth for KOR/USA order-allowed hours (all times KST)."""
from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

# Edit this table only to change the recurring order-permitted hours.
# start is inclusive; end is exclusive. USA crosses midnight into the next day.
TRADE_ALLOWED_WINDOWS = {
    "KOR": {
        "start": time(10, 30),
        "end": time(15, 20),
        "label": "KST 10:30~15:20",
    },
    "USA": {
        "start": time(12, 0),
        "end": time(5, 50),
        "label": "KST 12:00~익일 05:50",
    },
}


def _as_kst(value: datetime | None = None) -> datetime:
    """Normalize an instant to KST; naive datetimes are interpreted as KST."""
    if value is None:
        return datetime.now(KST)
    if not isinstance(value, datetime):
        raise TypeError("now must be a datetime or None")
    if value.tzinfo is None:
        return value.replace(tzinfo=KST)
    return value.astimezone(KST)


def is_trade_time_allowed(mode: str, now: datetime | None = None) -> bool:
    """Return whether the market is inside its configured KST order window."""
    market = str(mode or "").upper().strip()
    window = TRADE_ALLOWED_WINDOWS.get(market)
    if not isinstance(window, dict):
        return False

    current = _as_kst(now).time().replace(tzinfo=None)
    start = window["start"]
    end = window["end"]
    if start < end:
        return start <= current < end

    # Overnight window, e.g. USA 12:00 noon through 05:50 next morning.
    return current >= start or current < end
