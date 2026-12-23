"""Single source of truth for KOR/USA order-allowed hours (all times KST)."""
from __future__ import annotations

import math
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

# Safe defaults are used until the SETTING worksheet supplies valid overrides.
_DEFAULT_CLOCKS = {
    "KOR": (time(10, 30), time(15, 20)),
    # USA automatic orders start with the KIS DAY route at 10:00 KST.
    # The 09:50~10:00 AFTER sell-only close window remains unchanged.
    "USA": (time(10, 0), time(5, 50)),
}

_SETTING_KEYS = {
    "KOR": ("REGULAR_TRADING_HOURS_OPEN_KOR", "REGULAR_TRADING_HOURS_CLOSE_KOR"),
    "USA": ("REGULAR_TRADING_HOURS_OPEN_USA", "REGULAR_TRADING_HOURS_CLOSE_USA"),
}


def _shift_clock_minutes(value: time, minutes: int) -> time:
    """Shift a wall-clock time with 24-hour wraparound (no date underflow)."""
    total_minutes = (value.hour * 60 + value.minute + int(minutes)) % (24 * 60)
    return time(total_minutes // 60, total_minutes % 60)


def parse_trade_time_value(value: object) -> time | None:
    """Parse worksheet HHMM values such as 1030, 2400, or numeric 550.00.

    2400 is the common spreadsheet representation of midnight and normalizes
    to 00:00. Decimal-formatted numeric cells (e.g. 550.00) are accepted.
    """
    if isinstance(value, time):
        return value.replace(tzinfo=None)
    if value is None:
        return None

    raw = str(value).strip()
    if not raw:
        return None

    try:
        if ":" in raw:
            parts = raw.split(":")
            if len(parts) != 2:
                return None
            hour = int(parts[0].strip())
            minute = int(parts[1].strip())
        else:
            numeric = float(raw.replace(",", ""))
            if not math.isfinite(numeric) or numeric < 0 or not numeric.is_integer():
                return None
            digits = str(int(numeric))
            if len(digits) > 4:
                return None
            digits = digits.zfill(4)
            hour, minute = int(digits[:2]), int(digits[2:])
    except (TypeError, ValueError, OverflowError):
        return None

    if minute > 59 or hour > 24:
        return None
    if hour == 24:
        if minute != 0:
            return None
        hour = 0
    return time(hour, minute)


def get_trade_allowed_windows(settings: dict | None = None) -> dict:
    """Return current order windows, using valid LIVE_CONFIG settings over defaults."""
    settings = settings if isinstance(settings, dict) else {}
    windows = {}
    for market, (default_start, default_end) in _DEFAULT_CLOCKS.items():
        open_key, close_key = _SETTING_KEYS[market]
        start = parse_trade_time_value(settings.get(open_key))
        end = parse_trade_time_value(settings.get(close_key))
        if start is None:
            start = default_start
        if end is None:
            end = default_end

        sell_end = _shift_clock_minutes(end, 10)
        if market == "USA":
            dst_start = _shift_clock_minutes(start, -60)
            # KIS DAY does not open before 10:00 KST in either season.
            dst_start = max(dst_start, time(10, 0))
            label = (
                f"KST {start:%H:%M} (표준시) / {dst_start:%H:%M} (서머타임)"
                f"~익일 {end:%H:%M} + AFTER 06:00~09:50 (표준시) / 05:00~08:50 (서머타임)"
            )
        else:
            label = f"KST {start:%H:%M}~{end:%H:%M}"
            if start > end:
                label = f"KST {start:%H:%M}~익일 {end:%H:%M}"
        liquidation_label = f"KST {end:%H:%M}~{sell_end:%H:%M}"
        if end > sell_end:
            liquidation_label = f"KST {end:%H:%M}~익일 {sell_end:%H:%M}"
        if market == "USA":
            liquidation_label += (
                " + AFTER 청산전용2 09:50~10:00 (표준시) / 08:50~09:00 (서머타임)"
            )
        windows[market] = {
            "start": start,
            "end": end,
            "sell_end": sell_end,
            "label": label,
            "liquidation_label": liquidation_label,
        }
    return windows


# Backward-compatible default table for callers without LIVE_CONFIG.
TRADE_ALLOWED_WINDOWS = get_trade_allowed_windows()


def _as_kst(value: datetime | None = None) -> datetime:
    """Normalize an instant to KST; naive datetimes are interpreted as KST."""
    if value is None:
        return datetime.now(KST)
    if not isinstance(value, datetime):
        raise TypeError("now must be a datetime or None")
    if value.tzinfo is None:
        return value.replace(tzinfo=KST)
    return value.astimezone(KST)


def _clock_window_contains(current: time, start: time, end: time) -> bool:
    """Check a half-open KST clock interval, including intervals across midnight."""
    if start == end:
        return True
    if start < end:
        return start <= current < end
    return current >= start or current < end


def get_market_close_window(
    mode: str,
    now: datetime | None = None,
    settings: dict | None = None,
) -> dict | None:
    """Return an active ten-minute KST sell-only interval.

    This covers the worksheet CLOSE interval and the USA AFTER close-only
    interval immediately before the New York 20:00 maintenance GAP.
    """
    market = str(mode or "").upper().strip()
    window = get_trade_allowed_windows(settings).get(market)
    if not isinstance(window, dict) or window["start"] == window["end"]:
        return None

    current = _as_kst(now)

    # USA AFTER has a second sell-only interval immediately before the
    # New York 20:00~21:00 maintenance GAP. Keep it aligned with the exchange:
    # 09:50~10:00 KST in standard time, 08:50~09:00 during U.S. DST.
    if market == "USA":
        current_ny = current.astimezone(ZoneInfo("America/New_York"))
        after_end = time(9, 0) if bool(current_ny.dst()) else time(10, 0)
        after_start = _shift_clock_minutes(after_end, -10)
        current_clock = current.time().replace(tzinfo=None)
        if after_start <= current_clock < after_end:
            close_at = datetime.combine(
                current.date(), after_start, tzinfo=KST
            )
            deadline = close_at + timedelta(minutes=10)
            return {
                "mode": market,
                "close_at": close_at,
                "deadline": deadline,
                "session_key": f"USA:AFTER_CLOSE_2:{close_at:%Y%m%d%H%M}",
                "window_id": "USA_AFTER_CLOSE_2",
            }

    for day_offset in (0, -1):
        close_date = current.date() + timedelta(days=day_offset)
        close_at = datetime.combine(close_date, window["end"], tzinfo=KST)
        deadline = close_at + timedelta(minutes=10)
        if close_at <= current < deadline:
            return {
                "mode": market,
                "close_at": close_at,
                "deadline": deadline,
                "session_key": f"{market}:{close_at:%Y%m%d%H%M}",
                "window_id": f"{market}_WORKSHEET_CLOSE",
            }
    return None


def is_trade_time_allowed(
    mode: str,
    now: datetime | None = None,
    settings: dict | None = None,
    side: str | None = None,
) -> bool:
    """Check KST USA worksheet windows and the fixed worksheet CLOSE interval.

    USA defaults to a 10:00 KST opening for the supported KIS DAY route.
    Later configured openings still shift one hour earlier during DST, but
    never before 10:00 KST. The configured CLOSE retains its ten-minute
    sell-only interval; AFTER has a second sell-only interval during the ten
    minutes before the NY 20:00 maintenance GAP (09:50~10:00 KST standard time,
    08:50~09:00 during DST). KOR semantics remain unchanged.
    """
    market = str(mode or "").upper().strip()
    window = get_trade_allowed_windows(settings).get(market)
    if not isinstance(window, dict):
        return False

    current_dt = _as_kst(now)
    current = current_dt.time().replace(tzinfo=None)
    start = window["start"]
    end = window["end"]
    if start == end:
        return True

    after_extension = False
    usa_after_close_2 = False
    if market == "USA":
        # SETTING OPEN is the winter-time KST anchor; advance one hour for U.S. DST.
        current_ny = current_dt.astimezone(ZoneInfo("America/New_York"))
        is_dst = bool(current_ny.dst())
        if is_dst:
            start = _shift_clock_minutes(start, -60)
            # Keep the configured window aligned with the earliest supported KIS DAY order time.
            start = max(start, time(10, 0))

        # AFTER is tradable from 06:00 KST (05:00 during DST) after the first
        # close-only interval. The second interval closes it before the GAP.
        try:
            from usa_market_time import usa_session_from_kst
            after_extension = (
                usa_session_from_kst(current_dt) == "AFTER"
                and current >= time(6, 0)
            )
        except Exception:
            after_extension = False

        after_end = time(9, 0) if is_dst else time(10, 0)
        after_start = _shift_clock_minutes(after_end, -10)
        usa_after_close_2 = after_start <= current < after_end

    normalized_side = str(side or "").upper().strip()
    if normalized_side == "BUY":
        return (
            not usa_after_close_2
            and (after_extension or _clock_window_contains(current, start, end))
        )
    if normalized_side == "SELL":
        return after_extension or _clock_window_contains(current, start, window["sell_end"])
    if normalized_side:
        return False
    return (
        not usa_after_close_2
        and (after_extension or _clock_window_contains(current, start, end))
    )
