"""Timestamp helpers for KIS overseas-stock minute bars.

KIS overseas-stock xhms/minute_key values use the US exchange's New York
wall-clock time for both the BAA DAY feed and the regular/extended-hours feeds.
Do not reinterpret DAY bars as Seoul timestamps; convert only for display.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

USA_KIS_BAR_TIMEZONE = "America/New_York"


def usa_after_market_end_times_ny(now_ny: datetime) -> tuple[str, str]:
    """Return (AFTER close, non-trading gap end) in NY HHMM.

    The base KIS after-market ends at KST 07:00 without an extension contract.
    NY wall-clock close is 18:00 during DST and 17:00 during standard time.
    DAY still opens at KST 10:00, so the gap ends at 21:00/20:00 NY respectively.
    """
    if now_ny is None or getattr(now_ny, "tzinfo", None) is None:
        raise ValueError("now_ny must be a timezone-aware New York datetime")
    if bool(now_ny.dst()):
        return "1800", "2100"
    return "1700", "2000"


def usa_kis_bar_timezone(session: object = None) -> str:
    """Return the source timezone for all KIS US minute feeds.

    The exchange/session changes (BAA for DAY, AMS/NAS for other sessions),
    but the overseas-stock bar timestamps remain New York local time.
    """
    return USA_KIS_BAR_TIMEZONE


def format_usa_kis_bar_time(bar_key: object, interval_minutes: int = 1) -> str:
    """Render an NY-local KIS bar key in both NY and KST, without shifting data."""
    digits = "".join(ch for ch in str(bar_key or "") if ch.isdigit())[:12]
    if len(digits) != 12:
        return str(bar_key or "-")
    try:
        start = datetime.strptime(digits, "%Y%m%d%H%M").replace(
            tzinfo=ZoneInfo(USA_KIS_BAR_TIMEZONE)
        )
    except ValueError:
        return str(bar_key or "-")

    interval = max(1, min(60, int(interval_minutes or 1)))
    end = start + timedelta(minutes=interval - 1)
    kst_tz = ZoneInfo("Asia/Seoul")
    start_kst = start.astimezone(kst_tz)
    end_kst = end.astimezone(kst_tz)

    def _clock_range(left: datetime, right: datetime) -> str:
        if interval == 1:
            return left.strftime("%Y-%m-%d %H:%M")
        if left.date() == right.date():
            return f"{left:%Y-%m-%d %H:%M}~{right:%H:%M}"
        return f"{left:%Y-%m-%d %H:%M}~{right:%Y-%m-%d %H:%M}"

    return (
        f"NY {_clock_range(start, end)} / "
        f"KST {_clock_range(start_kst, end_kst)}"
    )
