"""Capital-sized, single-side SOXL/SOXS loop-trading rules.

This module is deliberately broker-agnostic. It calculates allocations and
exit actions; server.py owns KIS quotes, account snapshots, persistence and
order submission.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional


TICKER_BY_DIRECTION = {
    "BULLISH": "SOXL",
    "BEARISH": "SOXS",
}
STAGE_KEYS = {
    2: ("BUY1", "SOXL_LOOP_BUY1_PCT"),
    3: ("BUY2", "SOXL_LOOP_BUY2_PCT"),
    4: ("BUY3", "SOXL_LOOP_BUY3_PCT"),
}


def _positive(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
        if math.isfinite(number) and number >= 0:
            return number
    except (TypeError, ValueError, OverflowError):
        pass
    return float(default)


def normalize_direction(value: Any) -> str:
    text = str(value or "").strip().upper()
    return text if text in ("BULLISH", "BEARISH") else "NEUTRAL"


def ticker_for_direction(direction: Any) -> str:
    return TICKER_BY_DIRECTION.get(normalize_direction(direction), "")


def build_tranche_budgets(
    total_equity_krw: float,
    max_alloc_pct: float = 100.0,
    buy1_pct: float = 25.0,
    buy2_pct: float = 35.0,
    buy3_pct: float = 40.0,
) -> Dict[str, Any]:
    """Allocate tranche amounts from whole-account equity, not cash balance."""
    equity = _positive(total_equity_krw)
    alloc_pct = min(100.0, _positive(max_alloc_pct, 100.0))
    weights = {
        "BUY1": _positive(buy1_pct, 25.0),
        "BUY2": _positive(buy2_pct, 35.0),
        "BUY3": _positive(buy3_pct, 40.0),
    }
    weight_total = sum(weights.values())
    if equity <= 0:
        return {"ready": False, "reason": "TOTAL_EQUITY_UNAVAILABLE"}
    if not (99.99 <= weight_total <= 100.01):
        return {
            "ready": False,
            "reason": "BUY_STAGE_WEIGHTS_MUST_SUM_TO_100",
            "weight_total": weight_total,
        }

    allocated = equity * alloc_pct / 100.0
    amounts = {
        "BUY1": round(allocated * weights["BUY1"] / 100.0),
        "BUY2": round(allocated * weights["BUY2"] / 100.0),
    }
    # Assign rounding remainder to BUY3 so the staged total exactly matches
    # the configured capital-use percentage.
    amounts["BUY3"] = max(0.0, round(allocated - amounts["BUY1"] - amounts["BUY2"]))
    return {
        "ready": True,
        "total_equity_krw": round(equity, 2),
        "allocation_pct": alloc_pct,
        "allocated_total_krw": round(allocated, 2),
        "weights_pct": weights,
        "tranches_krw": amounts,
    }


def target_quantity(budget_krw: float, price_usd: float, fx_krw_per_usd: float) -> int:
    """Whole-share target quantity; exchange/fee headroom is enforced separately by KIS."""
    budget = _positive(budget_krw)
    price = _positive(price_usd)
    fx = _positive(fx_krw_per_usd)
    if budget <= 0 or price <= 0 or fx <= 0:
        return 0
    return max(0, int(math.floor((budget / fx) / price + 1e-10)))


def create_cycle_state(
    *,
    cycle_id: str,
    ticker: str,
    direction: str,
    budgets: Dict[str, Any],
    started_at: str,
    paper: bool,
) -> Dict[str, Any]:
    if ticker not in ("SOXL", "SOXS") or normalize_direction(direction) == "NEUTRAL":
        raise ValueError("A loop cycle requires one directional SOXL/SOXS target.")
    if ticker != ticker_for_direction(direction):
        raise ValueError("Ticker and confirmed direction do not match.")
    if not budgets.get("ready"):
        raise ValueError("A valid whole-account budget is required.")
    return {
        "cycle_id": str(cycle_id),
        "phase": "ACTIVE",
        "ticker": ticker,
        "direction": normalize_direction(direction),
        "paper": bool(paper),
        "started_at": str(started_at),
        "equity_start_krw": float(budgets["total_equity_krw"]),
        "allocation_pct": float(budgets["allocation_pct"]),
        "allocated_total_krw": float(budgets["allocated_total_krw"]),
        "tranches_krw": dict(budgets["tranches_krw"]),
        "last_stage": 0,
        "qty": 0,
        "avg_price": 0.0,
        "exit_reference_qty": 0,
        "exit_started": False,
        "tp1_done": False,
        "tp2_done": False,
        "tp3_done": False,
        "realized_pnl_krw": 0.0,
        "last_order_status": "",
        "last_order_ts": 0.0,
        "cooldown_until": 0.0,
        "last_signal_bar": "",
    }


def stage_for_watcher_result(result: Optional[dict]) -> int:
    if not isinstance(result, dict) or not result.get("ready"):
        return 0
    if result.get("entry_risk_block") or result.get("invalidated"):
        return 0
    try:
        return max(0, min(4, int(result.get("stage") or 0)))
    except (TypeError, ValueError, OverflowError):
        return 0


def next_buy_stage(state: Dict[str, Any], watcher_result: Optional[dict]) -> Optional[str]:
    """Return only the next sequential tranche. Never skip a missing stage."""
    if not isinstance(state, dict) or state.get("phase") != "ACTIVE":
        return None
    if state.get("exit_started"):
        return None
    observed = stage_for_watcher_result(watcher_result)
    last_stage = int(_positive(state.get("last_stage"), 0))
    wanted = 2 if last_stage < 2 else 3 if last_stage < 3 else 4 if last_stage < 4 else 5
    if wanted > 4 or observed < wanted:
        return None
    return STAGE_KEYS[wanted][0]


def stage_budget_krw(state: Dict[str, Any], stage_key: str) -> float:
    tranches = state.get("tranches_krw") if isinstance(state, dict) else {}
    return _positive((tranches or {}).get(str(stage_key)))


def apply_buy_fill(
    state: Dict[str, Any],
    filled_qty: float,
    fill_price: float,
) -> Dict[str, Any]:
    """Update a loop position from confirmed fills only."""
    qty = _positive(filled_qty)
    price = _positive(fill_price)
    if qty <= 0 or price <= 0:
        return state
    old_qty = _positive(state.get("qty"))
    old_avg = _positive(state.get("avg_price"))
    new_qty = old_qty + qty
    state["avg_price"] = (
        (old_qty * old_avg + qty * price) / new_qty
        if new_qty > 0 else 0.0
    )
    state["qty"] = new_qty
    return state


def apply_sell_fill(
    state: Dict[str, Any],
    filled_qty: float,
    fill_price: float,
    fx_krw_per_usd: float,
) -> Dict[str, Any]:
    """Account for a confirmed partial/full sale using the loop's weighted cost."""
    qty = min(_positive(filled_qty), _positive(state.get("qty")))
    price = _positive(fill_price)
    avg = _positive(state.get("avg_price"))
    fx = _positive(fx_krw_per_usd)
    if qty <= 0 or price <= 0 or avg <= 0 or fx <= 0:
        return state
    state["realized_pnl_krw"] = (
        _positive(state.get("realized_pnl_krw"))
        + (price - avg) * qty * fx
    )
    state["qty"] = max(0.0, _positive(state.get("qty")) - qty)
    if state["qty"] <= 1e-8:
        state["qty"] = 0
    return state


def next_exit_action(
    state: Dict[str, Any],
    current_price: float,
    current_direction: str,
    fx_krw_per_usd: float,
    max_cycle_loss_pct: float = 2.0,
    tp1_pct: float = 8.0,
    tp2_pct: float = 15.0,
    tp3_pct: float = 22.0,
    structure_invalidated: bool = False,
) -> Optional[Dict[str, Any]]:
    """Return one sequential exit action; caller executes and confirms its fill."""
    qty = _positive(state.get("qty"))
    avg = _positive(state.get("avg_price"))
    price = _positive(current_price)
    fx = _positive(fx_krw_per_usd)
    equity = _positive(state.get("equity_start_krw"))
    if qty <= 0 or avg <= 0 or price <= 0 or fx <= 0 or equity <= 0:
        return None

    direction = normalize_direction(current_direction)
    held_direction = normalize_direction(state.get("direction"))
    realized = float(state.get("realized_pnl_krw") or 0.0)
    unrealized = (price - avg) * qty * fx
    cycle_pnl = realized + unrealized
    loss_limit_krw = equity * _positive(max_cycle_loss_pct, 2.0) / 100.0
    return_pct = (price / avg - 1.0) * 100.0

    if cycle_pnl <= -loss_limit_krw:
        return {
            "action": "MAX_CYCLE_LOSS",
            "qty": int(math.ceil(qty)),
            "return_pct": return_pct,
            "cycle_pnl_krw": cycle_pnl,
            "loss_limit_krw": loss_limit_krw,
        }
    if structure_invalidated:
        return {
            "action": "STRUCTURE_INVALIDATED",
            "qty": int(math.ceil(qty)),
            "return_pct": return_pct,
            "cycle_pnl_krw": cycle_pnl,
        }
    if direction in ("BULLISH", "BEARISH") and direction != held_direction:
        return {
            "action": "DIRECTION_REVERSED",
            "qty": int(math.ceil(qty)),
            "return_pct": return_pct,
            "cycle_pnl_krw": cycle_pnl,
        }

    reference_qty = int(_positive(state.get("exit_reference_qty")))
    if not state.get("tp1_done") and return_pct >= _positive(tp1_pct, 8.0):
        if reference_qty <= 0:
            reference_qty = int(math.ceil(qty))
            state["exit_reference_qty"] = reference_qty
        state["exit_started"] = True
        return {
            "action": "TP1",
            "qty": min(int(math.ceil(qty)), max(1, reference_qty // 3)),
            "return_pct": return_pct,
            "cycle_pnl_krw": cycle_pnl,
        }

    if state.get("tp1_done") and not state.get("tp2_done"):
        # After TP1, protect the remaining position around break-even.
        if price <= avg * 1.002:
            return {
                "action": "PROTECT_BREAK_EVEN",
                "qty": int(math.ceil(qty)),
                "return_pct": return_pct,
                "cycle_pnl_krw": cycle_pnl,
            }
        if return_pct >= _positive(tp2_pct, 15.0):
            return {
                "action": "TP2",
                "qty": min(int(math.ceil(qty)), max(1, reference_qty // 3)),
                "return_pct": return_pct,
                "cycle_pnl_krw": cycle_pnl,
            }

    if state.get("tp2_done") and not state.get("tp3_done"):
        # After TP2, protect at least the first target's gross return.
        if price <= avg * (1.0 + _positive(tp1_pct, 8.0) / 100.0):
            return {
                "action": "PROTECT_FIRST_TARGET",
                "qty": int(math.ceil(qty)),
                "return_pct": return_pct,
                "cycle_pnl_krw": cycle_pnl,
            }
        if return_pct >= _positive(tp3_pct, 22.0):
            return {
                "action": "TP3",
                "qty": int(math.ceil(qty)),
                "return_pct": return_pct,
                "cycle_pnl_krw": cycle_pnl,
            }
    return None
