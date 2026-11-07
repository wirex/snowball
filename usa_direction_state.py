"""USA direction selection shared by the trade signal and final-direction heartbeat.

USA direction must come only from the completed-bar SOXL/SOXS Quant engine.
PHLX SOX, SLM news, Naver news, SOXX and macro readings are intentionally not
accepted as arguments to this resolver.
"""

from typing import Any

_VALID_DIRECTIONS = {"BULLISH", "BEARISH"}


def resolve_usa_quant_direction(*candidates: Any) -> str:
    """Return the first valid persisted/live Quant direction, or UNCONFIRMED."""
    for candidate in candidates:
        direction = str(candidate or "").upper().strip()
        if direction in _VALID_DIRECTIONS:
            return direction
    return "UNCONFIRMED"
