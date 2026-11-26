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
):
    """Return whether the independent KOR VWAP worker should process this instant.

    Naive datetimes are interpreted as KST. Explicit /mode overrides retain
    the legacy single-market behavior and therefore suspend this AUTO worker.
    """
    if not isinstance(now_kst, datetime):
        raise TypeError("now_kst must be datetime")

    if not bool(is_kor_trading_day):
        return False
    if not bool(strategy_enabled) or not bool(dual_monitor_enabled):
        return False

    override = str(manual_override or "").strip().upper()
    if override in {"KOR", "USA", "NONE"}:
        return False

    raw = str(raw_mode or "AUTO").strip().upper()
    if raw in {"", "TREND", "SIDEWAYS"}:
        raw = "AUTO"
    if raw != "AUTO":
        return False

    current = (
        now_kst.replace(tzinfo=KST)
        if now_kst.tzinfo is None
        else now_kst.astimezone(KST)
    )
    return (
        current.weekday() < 5
        and dtime(9, 0) <= current.time().replace(tzinfo=None) < dtime(15, 30)
    )
