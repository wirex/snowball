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
    """Return NY 16:00-20:00 AFTER and 20:00-21:00 GAP as KST instants.

    Standard time maps to AFTER 06:00-10:00 / GAP 10:00-11:00 KST.
    U.S. daylight time maps to AFTER 05:00-09:00 / GAP 09:00-10:00 KST.
    The next DAY/overnight session begins at NY 21:00.
    """
    current_kst = _as_kst(now_kst)
    current_ny = current_kst.astimezone(NEW_YORK)
    session_date = current_ny.date()
    if current_ny.time() >= dtime(21, 0):
        session_date += timedelta(days=1)

    after_start_ny = datetime.combine(session_date, dtime(16, 0), tzinfo=NEW_YORK)
    after_close_ny = datetime.combine(session_date, dtime(20, 0), tzinfo=NEW_YORK)
    gap_end_ny = datetime.combine(session_date, dtime(21, 0), tzinfo=NEW_YORK)
    return (
        after_start_ny.astimezone(KST),
        after_close_ny.astimezone(KST),
        gap_end_ny.astimezone(KST),
    )


def usa_after_market_end_times_ny(now_ny: datetime) -> tuple[str, str]:
    """Return New York AFTER close and next DAY open labels."""
    if now_ny is None or getattr(now_ny, "tzinfo", None) is None:
        raise ValueError("now_ny must be a timezone-aware New York datetime")
    return "2000", "2100"

def usa_overnight_exchange_session_bounds_kst(
    now_kst: datetime,
) -> tuple[datetime, datetime]:
    """Return the new 21:00-03:55 New York overnight session as KST bounds.

    This is the newly added 23/5 exchange segment, not the full KIS DAY
    session. The preceding one-hour pause remains outside this window.
    """
    current_kst = _as_kst(now_kst)
    current_ny = current_kst.astimezone(NEW_YORK)
    session_start_date = current_ny.date()
    # Before 03:55 ET, the active session started at 21:00 ET
    # on the previous New York calendar date.
    if current_ny.time() < dtime(3, 55):
        session_start_date -= timedelta(days=1)
    start_ny = datetime.combine(
        session_start_date, dtime(21, 0), tzinfo=NEW_YORK
    )
    end_ny = datetime.combine(
        session_start_date + timedelta(days=1), dtime(3, 55), tzinfo=NEW_YORK
    )
    return start_ny.astimezone(KST), end_ny.astimezone(KST)


def usa_overnight_exchange_session_active_kst(now_kst: datetime) -> bool:
    """Whether the new U.S. overnight exchange segment is active right now.

    The Sunday 21:00 ET opening maps to Monday daytime in Korea, so the
    KST weekday is the correct weekday gate for this daytime window.
    """
    current_kst = _as_kst(now_kst)
    if current_kst.weekday() >= 5:
        return False
    start_kst, end_kst = usa_overnight_exchange_session_bounds_kst(current_kst)
    return start_kst <= current_kst < end_kst


def usa_session_from_kst(now_kst: datetime) -> str:
    """Classify DAY/PREMARKET/REGULAR/AFTER/GAP/CLOSED using KST comparisons."""
    current_kst = _as_kst(now_kst)
    current_ny = current_kst.astimezone(NEW_YORK)
    kst_hm = current_kst.strftime("%H%M")

    # KIS U.S. daytime order/quote session opens at 10:00 KST in both
    # standard time and daylight time. In standard time, 10:00~11:00 KST
    # is NY Sunday/weekday 20:00~21:00 maintenance, but KIS daytime trading
    # is a separate broker session and must not be treated as an exchange GAP.
    # The NY 21:00 overnight-exchange segment still begins at 11:00 KST (ST)
    # / 10:00 KST (DST) and is routed separately by the market-data collector.
    if current_kst.weekday() < 5:
        day_start = "1000"
        day_end = "1700" if bool(current_ny.dst()) else "1800"
        if day_start <= kst_hm < day_end:
            return "DAY"

    # The NY 20:00~21:00 exchange maintenance gap remains GAP only when the
    # separate KIS DAY window is not active (e.g. KST weekends or DST 09:00~10:00).
    if current_ny.weekday() == 6 and dtime(20, 0) <= current_ny.time() < dtime(21, 0):
        return "GAP"

    # NY weekday is the U.S. exchange calendar identifier for all other legs.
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

def usa_direction_change_window_kst(now_kst: datetime) -> tuple[str, bool]:
    """Return the 24-hour USA direction-change cycle key, rolling at 10:00 KST.

    The KIS daytime session starts at 10:00 KST; direction-change counters
    therefore roll from 10:00 today through 09:59:59 the following day.
    """
    current_kst = _as_kst(now_kst)
    window_date = (
        current_kst.date()
        if current_kst.time().replace(tzinfo=None) >= dtime(10, 0)
        else current_kst.date() - timedelta(days=1)
    )
    return window_date.strftime("%Y%m%d"), True


def is_usa_daytime_handoff_kst(now_kst: datetime) -> bool:
    """Whether KIS DAY is in its early standard-time-only 10:00~11:00 KST leg."""
    current_kst = _as_kst(now_kst)
    current_ny = current_kst.astimezone(NEW_YORK)
    return (
        current_kst.weekday() < 5
        and not bool(current_ny.dst())
        and dtime(10, 0) <= current_kst.time().replace(tzinfo=None) < dtime(11, 0)
    )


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
