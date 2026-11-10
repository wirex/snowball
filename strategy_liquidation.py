"""Price helpers for safe strategy-only liquidation retries."""
from __future__ import annotations

import math
from typing import Tuple


def strategy_sell_retry_prices(mode: str, bid: object, last: object) -> Tuple[float, ...]:
    """Return a current bid/last sell limit and one tick more aggressive.

    KRX-listed strategy ETFs use a 5 KRW tick; U.S. listed ETFs use USD 0.01.
    A sell retry is priced at or below the current best bid whenever available.
    """
    market = str(mode or "").upper().strip()
    if market not in ("KOR", "USA"):
        return ()

    def _positive(value: object) -> float:
        try:
            parsed = float(value)
        except (TypeError, ValueError, OverflowError):
            return 0.0
        return parsed if math.isfinite(parsed) and parsed > 0 else 0.0

    reference = _positive(bid) or _positive(last)
    if reference <= 0:
        return ()

    tick = 0.01 if market == "USA" else 5.0
    current = math.floor((reference + tick * 1e-9) / tick) * tick
    digits = 2 if market == "USA" else 0
    current = round(current, digits)
    if current <= 0:
        return ()

    lower = round(current - tick, digits)
    if lower <= 0:
        return (current,)
    return (current, lower)
