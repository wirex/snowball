"""Single source of truth for KOR/USA order-allowed hours (all times KST)."""
from __future__ import annotations

import math
from datetime import datetime, time
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

# Safe defaults are used until the SETTING worksheet supplies valid overrides.
_DEFAULT_CLOCKS = {
    "KOR": (time(10, 30), time(15, 20)),
    # Spreadsheet 2400 is interpreted as 24:00 / 00:00 KST.
    "USA": (time(0, 0), time(5, 50)),
}

_SETTING_KEYS = {
    "KOR": ("REGULAR_TRADING_HOURS_OPEN_KOR", "REGULAR_TRADING_HOURS_CLOSE_KOR"),
    "USA": ("REGULAR_TRADING_HOURS_OPEN_USA", "REGULAR_TRADING_HOURS_CLOSE_USA"),
}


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

        label = f"KST {start:%H:%M}~{end:%H:%M}"
        if start > end:
            label = f"KST {start:%H:%M}~익일 {end:%H:%M}"
        windows[market] = {"start": start, "end": end, "label": label}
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


def is_trade_time_allowed(
    mode: str,
    now: datetime | None = None,
    settings: dict | None = None,
) -> bool:
    """Return whether the market is inside its current Google-Sheets KST order window."""
    market = str(mode or "").upper().strip()
    window = get_trade_allowed_windows(settings).get(market)
    if not isinstance(window, dict):
        return False

    current = _as_kst(now).time().replace(tzinfo=None)
    start = window["start"]
    end = window["end"]
    if start == end:
        return True
    if start < end:
        return start <= current < end
    return current >= start or current < end
