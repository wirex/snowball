"""Routing helpers for SnowBall automatic market selection and worksheet mode normalization."""

USA_ACTIVE_SESSIONS = frozenset({"DAY", "PREMARKET", "REGULAR", "AFTER"})


def resolve_dual_market_auto_mode(usa_session):
    """Choose the USA main-loop market when a tradable USA session is active.

    The KOR engine is scheduled independently, so AUTO must not choose KOR
    as the sole primary market during the KOR/USA DAY overlap.
    """
    session = str(usa_session or "").strip().upper()
    return "USA" if session in USA_ACTIVE_SESSIONS else "NONE"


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
