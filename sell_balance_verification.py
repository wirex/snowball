"""Fresh broker-balance confirmation for post-sell position verification."""
from __future__ import annotations


from math import isfinite
from typing import Any


def _finite_number(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if isfinite(number) else default


def observe_sell_balance_snapshot(
    state: dict | None,
    *,
    request_ts: float,
    cache_timestamp: float,
    filled_at: float,
    remaining_qty: float,
    min_interval: float,
    expected_remaining_qty: float | None = None,
) -> tuple[str, dict]:
    """Accept only successful balance snapshots requested after the sell fill.

    A fresh zero balance confirms liquidation immediately. A positive balance
    must appear in two independent post-fill snapshots separated by the normal
    account-ledger request interval before it is labelled a partial sell.
    """
    current = dict(state or {})
    request = _finite_number(request_ts)
    cached = _finite_number(cache_timestamp)
    fill = _finite_number(filled_at)
    qty = max(0.0, _finite_number(remaining_qty))
    interval = max(0.0, _finite_number(min_interval))
    last_request = _finite_number(current.get("last_request_ts"))
    expected = (
        None if expected_remaining_qty is None
        else max(0.0, _finite_number(expected_remaining_qty))
    )

    # Ignore old requests, rate-limited cache returns, and failed refreshes.
    if request <= fill or request <= last_request or cached < request:
        return "PENDING", current

    # A fresh ledger response can still lag the just-confirmed broker fill.
    # Do not treat a quantity above the expected post-fill remainder as real
    # residual inventory, and never submit a second SELL from that stale value.
    if expected is not None and qty > expected + 1e-8:
        current["lagging_remaining_qty"] = qty
        current["expected_remaining_qty"] = expected
        current["last_lagging_request_ts"] = request
        return "PENDING", current

    current["last_request_ts"] = request
    current["samples"] = int(current.get("samples", 0) or 0) + 1
    current["remaining_qty"] = qty

    if qty <= 1e-8:
        current["status"] = "SOLD"
        current["remaining_qty"] = 0.0
        return "SOLD", current

    first_positive = _finite_number(current.get("first_positive_request_ts"))
    if first_positive <= 0:
        current["first_positive_request_ts"] = request
        current["first_positive_qty"] = qty
        current["status"] = "PENDING"
        return "PENDING", current

    if request - first_positive >= max(1.0, interval * 0.8):
        current["status"] = "PARTIAL"
        current["remaining_qty"] = qty
        return "PARTIAL", current

    return "PENDING", current
