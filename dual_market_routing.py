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
    """Preserve explicit KOR/USA selection; AUTO alone enables dual monitoring."""
    requested = str(sheet_mode or "").strip().upper()
    if requested == "WAIT":
        return "NONE"
    if requested in ("KOR", "USA", "NONE"):
        return requested
    return "AUTO"


def is_market_selected(
    mode,
    *,
    sheet_mode=None,
    manual_override=None,
    runtime_mode=None,
    dual_monitor_enabled=True,
):
    """Return whether a market's Decision Engine should evaluate and publish.

    Explicit /mode overrides win first, followed by the SETTING worksheet.
    KOR/USA are single-market selections even when dual monitoring is enabled.
    Only AUTO permits both markets when DUAL_MARKET_MONITOR_ENABLED is true;
    otherwise the resolved runtime market is the sole active market.
    """
    market = str(mode or "").strip().upper()
    if market not in ("KOR", "USA"):
        return False

    override = str(manual_override or "").strip().upper()
    if override == "WAIT":
        override = "NONE"
    if override in ("KOR", "USA", "NONE"):
        return override == market

    requested = str(sheet_mode or "").strip().upper()
    if requested == "WAIT":
        requested = "NONE"
    if requested in ("KOR", "USA", "NONE"):
        return requested == market

    enabled = (
        dual_monitor_enabled
        if isinstance(dual_monitor_enabled, bool)
        else str(dual_monitor_enabled or "").strip().upper() in ("1", "TRUE", "YES", "ON")
    )
    if enabled:
        return True

    resolved = str(runtime_mode or "").strip().upper()
    if resolved == "WAIT":
        resolved = "NONE"
    return resolved == market
