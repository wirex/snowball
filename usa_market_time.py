"""KST-first time helpers for KIS overseas-stock session and bar handling.

KIS overseas-stock xhms/minute_key values are New York exchange-wall-clock
source data. They must be localized as New York source timestamps, then
converted to KST before any live-time comparison. New York dates are retained
only as U.S. exchange trading-date identifiers.
"""
from __future__ import annotations

from datetime import datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

USA_KIS_BAR_TIMEZONE = "America/New_York"
KST = ZoneInfo("Asia/Seoul")
NEW_YORK = ZoneInfo("America/New_York")


def _as_kst(value: datetime) -> datetime:
    """Normalize an aware instant to KST; interpret a naive value as KST."""
    if value is None or not isinstance(value, datetime):
        raise TypeError("a datetime value is required")
    if value.tzinfo is None:
        return value.replace(tzinfo=KST)
    return value.astimezone(KST)


def _hhmm(value: str) -> tuple[int, int]:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(digits) != 4:
        raise ValueError(f"invalid HHMM value: {value!r}")
    hour, minute = int(digits[:2]), int(digits[2:])
    if hour > 23 or minute > 59:
        raise ValueError(f"invalid HHMM value: {value!r}")
    return hour, minute


def usa_exchange_clock_to_kst(now_kst: datetime, hhmm: str) -> datetime:
    """Create an NY exchange-clock boundary and return it as an aware KST instant.

    The input instant is normalized to KST first. New York is used only to
    identify the exchange trading date and its DST rule; comparisons are KST.
    """
    current_kst = _as_kst(now_kst)
    current_ny = current_kst.astimezone(NEW_YORK)
    hour, minute = _hhmm(hhmm)
    boundary_ny = datetime(
        current_ny.year,
        current_ny.month,
        current_ny.day,
        hour,
        minute,
        tzinfo=NEW_YORK,
    )
    return boundary_ny.astimezone(KST)


def usa_ny_clock_to_kst(now_ny: datetime, hhmm: str) -> datetime:
    """Backward-compatible wrapper; normalize the supplied instant to KST first."""
    if now_ny is None or not isinstance(now_ny, datetime):
        raise TypeError("a datetime value is required")
    if now_ny.tzinfo is None:
        now_ny = now_ny.replace(tzinfo=NEW_YORK)
    return usa_exchange_clock_to_kst(now_ny.astimezone(KST), hhmm)


def usa_kst_window_for_exchange_clock(
    now_kst: datetime,
    start_hhmm: str,
    end_hhmm: str,
) -> bool:
    """Compare NY exchange-clock boundaries against the current instant in KST."""
    current_kst = _as_kst(now_kst)
    start_kst = usa_exchange_clock_to_kst(current_kst, start_hhmm)
    end_kst = usa_exchange_clock_to_kst(current_kst, end_hhmm)
    return start_kst <= current_kst < end_kst


def usa_kst_window_for_ny_clock(
    now_ny: datetime,
    start_hhmm: str,
    end_hhmm: str,
) -> bool:
    """Backward-compatible wrapper for callers that still supply an NY datetime."""
    if now_ny is None or not isinstance(now_ny, datetime):
        raise TypeError("a datetime value is required")
    if now_ny.tzinfo is None:
        now_ny = now_ny.replace(tzinfo=NEW_YORK)
    return usa_kst_window_for_exchange_clock(
        now_ny.astimezone(KST), start_hhmm, end_hhmm
    )


def usa_after_market_bounds_kst(now_kst: datetime) -> tuple[datetime, datetime, datetime]:
    """Return AFTER start, AFTER close, and GAP end as KST datetimes.

    The KIS base AFTER session always closes at 07:00 KST; GAP ends at 10:00.
    Its KST start is 05:00 during U.S. DST and 06:00 during standard time.
    """
    current_kst = _as_kst(now_kst)
    current_ny = current_kst.astimezone(NEW_YORK)
    # 07:00 KST belongs to the current KST date during the overnight
    # AFTER/GAP leg (00:00~09:59). From the DAY/PRE/REGULAR side (10:00+),
    # the next AFTER close is on the following KST date.
    close_date = current_kst.date()
    if current_kst.hour >= 10:
        close_date += timedelta(days=1)
    close_at_kst = datetime.combine(
        close_date, dtime(7, 0), tzinfo=KST
    )
    after_duration_hours = 2 if bool(current_ny.dst()) else 1
    after_start_kst = close_at_kst - timedelta(hours=after_duration_hours)
    gap_end_kst = close_at_kst + timedelta(hours=3)
    return after_start_kst, close_at_kst, gap_end_kst


def usa_after_market_end_times_ny(now_ny: datetime) -> tuple[str, str]:
    """Legacy NY labels for the AFTER/GAP boundary; do not use for comparisons."""
    if now_ny is None or getattr(now_ny, "tzinfo", None) is None:
        raise ValueError("now_ny must be a timezone-aware New York datetime")
    now_ny = now_ny.astimezone(NEW_YORK)
    if bool(now_ny.dst()):
        return "1800", "2100"
    return "1700", "2000"


# Centralized USA automatic-trading blackout timetable.
# Session analysis is independent: these windows suppress orders only.
# KST windows are fixed local times; NY opening volatility follows DST automatically.
USA_AUTO_TRADE_BLACKOUT_WINDOWS = (
    {
        "name": "USA AFTER 종료 후 DAYMARKET 개장 전 거래 공백 (KST 07:00~10:00)",
        "timezone": "KST",
        "start": dtime(7, 0),
        "end": dtime(10, 0),
    },
    {
        "name": "KST midday volatility pause",
        "timezone": "KST",
        "start": dtime(11, 20),
        "end": dtime(12, 20),
    },
    {
        "name": "New York regular open blackout (08:40~10:00 NY)",
        "timezone": "NEW_YORK",
        "start": dtime(8, 40),
        "end": dtime(9, 40),
    },
)


def usa_auto_trade_blackout_window(now_kst: datetime):
    """Return the active no-order timetable row with both KST and NY boundaries."""
    current_kst = _as_kst(now_kst)
    current_ny = current_kst.astimezone(NEW_YORK)
    for window in USA_AUTO_TRADE_BLACKOUT_WINDOWS:
        clock = current_kst.time().replace(tzinfo=None)
        matched = dict(window)
        if window["timezone"] == "NEW_YORK":
            clock = current_ny.time().replace(tzinfo=None)
            start_hhmm = window["start"].strftime("%H%M")
            end_hhmm = window["end"].strftime("%H%M")
            matched["start_kst"] = usa_exchange_clock_to_kst(current_kst, start_hhmm)
            matched["end_kst"] = usa_exchange_clock_to_kst(current_kst, end_hhmm)
        if window["start"] <= clock < window["end"]:
            return matched
    return None


def usa_auto_trade_blackout_reason(now_kst: datetime) -> str:
    """Return the matching no-order window label, or an empty string.

    Analysis may continue 24/7. The caller uses this result only as an order gate.
    """
    window = usa_auto_trade_blackout_window(now_kst)
    return str(window.get("name") or "") if isinstance(window, dict) else ""


def usa_session_from_kst(now_kst: datetime) -> str:
    """Classify DAY/PREMARKET/REGULAR/AFTER/GAP/CLOSED using KST comparisons only."""
    current_kst = _as_kst(now_kst)
    current_ny = current_kst.astimezone(NEW_YORK)
    kst_hm = current_kst.strftime("%H%M")

    # KIS DAY is anchored to the Korean weekday and local KST clock.
    if current_kst.weekday() < 5:
        day_end = "1700" if bool(current_ny.dst()) else "1800"
        if "1000" <= kst_hm < day_end:
            return "DAY"

    # NY weekday is used only as the U.S. exchange calendar identifier.
    if current_ny.weekday() >= 5:
        return "CLOSED"

    if usa_kst_window_for_exchange_clock(current_kst, "0400", "0930"):
        return "PREMARKET"
    if usa_kst_window_for_exchange_clock(current_kst, "0930", "1600"):
        return "REGULAR"

    after_start_kst, after_close_kst, gap_end_kst = usa_after_market_bounds_kst(current_kst)
    if after_start_kst <= current_kst < after_close_kst:
        return "AFTER"
    if after_close_kst <= current_kst < gap_end_kst:
        return "GAP"
    return "CLOSED"


def usa_regular_session_bounds_kst(now_kst: datetime) -> tuple[datetime, datetime]:
    """Return NY regular open/close boundaries as aware KST datetimes."""
    current_kst = _as_kst(now_kst)
    return (
        usa_exchange_clock_to_kst(current_kst, "0930"),
        usa_exchange_clock_to_kst(current_kst, "1600"),
    )


def usa_regular_auto_trade_start_kst(
    now_kst: datetime,
    configured_hhmm: str = "2230",
) -> datetime:
    """Resolve the configured earliest regular-session start as a KST datetime.

    Clock values before 12:00 are treated as the after-midnight leg of the
    same NY regular session. Evening values remain on the KST date on which
    that NY session opens.
    """
    current_kst = _as_kst(now_kst)
    hour, minute = _hhmm(configured_hhmm)
    regular_open_kst, _ = usa_regular_session_bounds_kst(current_kst)
    start_date = regular_open_kst.date()
    if hour < 12:
        start_date += timedelta(days=1)
    return datetime.combine(
        start_date,
        dtime(hour, minute),
        tzinfo=KST,
    )


def is_usa_daymarket_close_window_kst(
    now_kst: datetime,
    guard_minutes: int = 10,
) -> bool:
    """Return True during the final KIS DAY guard window, compared in KST."""
    current_kst = _as_kst(now_kst)
    current_ny = current_kst.astimezone(NEW_YORK)
    end_hour = 17 if bool(current_ny.dst()) else 18
    close_at_kst = current_kst.replace(
        hour=end_hour, minute=0, second=0, microsecond=0
    )
    close_start_kst = close_at_kst - timedelta(
        minutes=max(1, int(guard_minutes or 10))
    )
    return close_start_kst <= current_kst < close_at_kst


def is_usa_daymarket_close_window(
    now_ny: datetime,
    guard_minutes: int = 10,
) -> bool:
    """Backward-compatible wrapper; all comparisons are performed in KST."""
    return is_usa_daymarket_close_window_kst(_as_kst(now_ny), guard_minutes)


def usa_daymarket_close_window_label_kst(
    now_kst: datetime,
    guard_minutes: int = 10,
) -> str:
    """Return the KIS DAY close guard interval in KST."""
    current_kst = _as_kst(now_kst)
    current_ny = current_kst.astimezone(NEW_YORK)
    end_hour = 17 if bool(current_ny.dst()) else 18
    close_at_kst = current_kst.replace(
        hour=end_hour, minute=0, second=0, microsecond=0
    )
    close_start_kst = close_at_kst - timedelta(
        minutes=max(1, int(guard_minutes or 10))
    )
    return f"KST {close_start_kst:%H:%M}~{close_at_kst:%H:%M}"


def is_usa_after_market_close_window_kst(
    now_kst: datetime,
    guard_minutes: int = 10,
) -> bool:
    """Return True during the final KIS AFTER guard window, compared in KST."""
    current_kst = _as_kst(now_kst)
    _, close_at_kst, _ = usa_after_market_bounds_kst(current_kst)
    close_start_kst = close_at_kst - timedelta(
        minutes=max(1, int(guard_minutes or 10))
    )
    return close_start_kst <= current_kst < close_at_kst


def is_usa_after_market_close_window(
    now_ny: datetime,
    guard_minutes: int = 10,
) -> bool:
    """Backward-compatible wrapper; all comparisons are performed in KST."""
    return is_usa_after_market_close_window_kst(_as_kst(now_ny), guard_minutes)


def usa_after_market_close_window_label_kst(
    now_kst: datetime,
    guard_minutes: int = 10,
) -> str:
    """Return the KIS AFTER close guard interval in KST."""
    current_kst = _as_kst(now_kst)
    _, close_at_kst, _ = usa_after_market_bounds_kst(current_kst)
    close_start_kst = close_at_kst - timedelta(
        minutes=max(1, int(guard_minutes or 10))
    )
    return f"KST {close_start_kst:%H:%M}~{close_at_kst:%H:%M}"


def usa_after_market_close_window_label(
    now_ny: datetime,
    guard_minutes: int = 10,
) -> str:
    """Backward-compatible wrapper; return KST wall-clock labels."""
    return usa_after_market_close_window_label_kst(_as_kst(now_ny), guard_minutes)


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
            tzinfo=NEW_YORK
        )
    except ValueError:
        return str(bar_key or "-")

    interval = max(1, min(60, int(interval_minutes or 1)))
    end = start + timedelta(minutes=interval - 1)
    start_kst = start.astimezone(KST)
    end_kst = end.astimezone(KST)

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

def format_usa_ny_kst_time_label(now=None, include_seconds: bool = False) -> str:
    """Format one instant in NY and KST; naive inputs are interpreted as KST."""
    current_kst = _as_kst(now)
    current_ny = current_kst.astimezone(NEW_YORK)
    time_fmt = "%H:%M:%S" if include_seconds else "%H:%M"
    return (
        f"NY {current_ny.strftime(time_fmt)} / "
        f"KST {current_kst.strftime(time_fmt)}"
    )
