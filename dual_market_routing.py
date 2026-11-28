"""Pure routing helpers for SnowBall's independent KOR/USA AUTO workers."""
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
USA_ACTIVE_SESSIONS = frozenset({"DAY", "PREMARKET", "REGULAR", "AFTER"})


def resolve_dual_market_auto_mode(usa_session):
    """Choose the USA main-loop market when a tradable USA session is active.

    The KOR engine is scheduled independently, so AUTO must not choose KOR
    as the sole primary market during the KOR/USA DAY overlap.
    """
    session = str(usa_session or "").strip().upper()
    return "USA" if session in USA_ACTIVE_SESSIONS else "NONE"


def should_run_kor_vwap_worker(
    now_kst,
    is_kor_trading_day,
    strategy_enabled=True,
    dual_monitor_enabled=True,
    raw_mode="AUTO",
    manual_override="",
    has_managed_position=False,
    primary_market_mode="",
):
    """Return whether the independent KOR worker should monitor this KOR session.

    New entries are allowed only in AUTO dual-market mode. When a KOR VWAP-owned
    position/order is already active, the worker remains alive in monitor-only
    mode while USA/NONE is selected, so a manual market override cannot orphan
    an existing KOR position. Explicit KOR mode leaves ownership to data_thread.
    """
    if not isinstance(now_kst, datetime):
        raise TypeError("now_kst must be datetime")

    if not bool(is_kor_trading_day):
        return False

    current = (
        now_kst.replace(tzinfo=KST)
        if now_kst.tzinfo is None
        else now_kst.astimezone(KST)
    )
    if (
        current.weekday() >= 5
        or not (dtime(8, 30) <= current.time().replace(tzinfo=None) < dtime(15, 30))
    ):
        return False

    override = str(manual_override or "").strip().upper()
    primary = str(primary_market_mode or "").strip().upper()
    if override == "KOR" or primary == "KOR":
        # The main data_thread owns KOR in explicit KOR mode, including
        # protection/exit handling when the dedicated VWAP entry toggle is off.
        # Never allow the independent worker to race the main KOR loop.
        return False

    raw = str(raw_mode or "AUTO").strip().upper()
    if raw in {"", "TREND", "SIDEWAYS"}:
        raw = "AUTO"

    # New KOR entries are permitted only for the independent AUTO dual worker.
    if (
        raw == "AUTO"
        and not override
        and bool(strategy_enabled)
        and bool(dual_monitor_enabled)
    ):
        return True

    # Preserve management of an already-owned KOR position/order even if the
    # operator switches the primary engine to USA/NONE or disables new entries.
    if bool(has_managed_position):
        if override in {"USA", "NONE"}:
            return True
        if raw in {"AUTO", "USA", "NONE"}:
            return True

    return False


def normalize_sheet_current_mode(sheet_mode, dual_monitor_enabled=True):
    """Keep the runtime in AUTO when a sheet KOR/USA label meets dual monitoring."""
    requested = str(sheet_mode or "").strip().upper()
    if requested == "WAIT":
        requested = "NONE"
    if requested in ("KOR", "USA") and bool(dual_monitor_enabled):
        return "AUTO"
    if requested in ("KOR", "USA", "NONE"):
        return requested
    return "AUTO"
