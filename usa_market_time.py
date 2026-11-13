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


def usa_ny_clock_to_kst(now_ny: datetime, hhmm: str) -> datetime:
    """Convert a New York session-clock boundary into an aware KST datetime.

    The supplied datetime identifies the NY trading date/DST rule. All
    boundary comparisons are then performed using KST datetimes.
    """
    if now_ny is None or getattr(now_ny, "tzinfo", None) is None:
        raise ValueError("now_ny must be a timezone-aware New York datetime")
    ny_tz = ZoneInfo("America/New_York")
    kst_tz = ZoneInfo("Asia/Seoul")
    now_ny = now_ny.astimezone(ny_tz)
    digits = "".join(ch for ch in str(hhmm or "") if ch.isdigit())
    if len(digits) != 4:
        raise ValueError(f"invalid NY clock value: {hhmm!r}")
    hour, minute = int(digits[:2]), int(digits[2:])
    if hour > 23 or minute > 59:
        raise ValueError(f"invalid NY clock value: {hhmm!r}")
    boundary_ny = datetime(
        now_ny.year, now_ny.month, now_ny.day,
        hour, minute, tzinfo=ny_tz,
    )
    return boundary_ny.astimezone(kst_tz)


def usa_kst_window_for_ny_clock(
    now_ny: datetime,
    start_hhmm: str,
    end_hhmm: str,
) -> bool:
    """Compare a live instant against NY market-clock boundaries in KST."""
    if now_ny is None or getattr(now_ny, "tzinfo", None) is None:
        raise ValueError("now_ny must be a timezone-aware New York datetime")
    now_kst = now_ny.astimezone(ZoneInfo("Asia/Seoul"))
    start_kst = usa_ny_clock_to_kst(now_ny, start_hhmm)
    end_kst = usa_ny_clock_to_kst(now_ny, end_hhmm)
    return start_kst <= now_kst < end_kst


def is_usa_after_market_close_window(
    now_ny: datetime,
    guard_minutes: int = 10,
) -> bool:
    """Return True during the final guard window before KIS AFTER closes at KST 07:00."""
    if now_ny is None or getattr(now_ny, "tzinfo", None) is None:
        raise ValueError("now_ny must be a timezone-aware New York datetime")

    ny_tz = ZoneInfo("America/New_York")
    kst_tz = ZoneInfo("Asia/Seoul")
    now_ny = now_ny.astimezone(ny_tz)
    now_kst = now_ny.astimezone(kst_tz)
    after_end, _ = usa_after_market_end_times_ny(now_ny)
    close_at_kst = usa_ny_clock_to_kst(now_ny, after_end)
    close_start_kst = close_at_kst - timedelta(
        minutes=max(1, int(guard_minutes or 10))
    )
    return close_start_kst <= now_kst < close_at_kst


def usa_after_market_close_window_label(
    now_ny: datetime,
    guard_minutes: int = 10,
) -> str:
    """Return the AFTER close guard window in Korea Standard Time."""
    if now_ny is None or getattr(now_ny, "tzinfo", None) is None:
        raise ValueError("now_ny must be a timezone-aware New York datetime")

    ny_tz = ZoneInfo("America/New_York")
    now_ny = now_ny.astimezone(ny_tz)
    after_end, _ = usa_after_market_end_times_ny(now_ny)
    close_at_ny = now_ny.replace(
        hour=int(after_end[:2]),
        minute=int(after_end[2:]),
        second=0,
        microsecond=0,
    )
    close_at_kst = close_at_ny.astimezone(ZoneInfo("Asia/Seoul"))
    close_start_kst = close_at_kst - timedelta(minutes=max(1, int(guard_minutes or 10)))
    return f"KST {close_start_kst:%H:%M}~{close_at_kst:%H:%M}"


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
