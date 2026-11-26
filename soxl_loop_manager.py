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
DEFAULT_TP_TARGETS_PCT = (8.0, 11.5, 15.0, 18.5, 22.0)
DEFAULT_TP_SELL_PCTS = (20.0, 20.0, 20.0, 20.0, 20.0)
EXIT_EPSILON = 1e-9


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
        "exit_sold_qty": 0,
        "exit_sell_pcts": [],
        "exit_tp_targets_pct": [],
        "exit_started": False,
        "tp1_done": False,
        "tp2_done": False,
        "tp3_done": False,
        "tp4_done": False,
        "tp5_done": False,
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


def _cumulative_sell_target_qty(reference_qty: int, sell_pcts: tuple[float, ...], stage_index: int) -> int:
    cumulative_pct = sum(sell_pcts[:stage_index])
    return min(reference_qty, int(math.ceil(reference_qty * cumulative_pct / 100.0 - EXIT_EPSILON)))


def _validated_exit_plan(tp_targets: tuple[float, ...], sell_pcts: tuple[float, ...]) -> bool:
    if len(tp_targets) != 5 or len(sell_pcts) != 5:
        return False
    if any(not math.isfinite(v) or v < 0.1 or v > 100.0 for v in tp_targets):
        return False
    if any(tp_targets[i] >= tp_targets[i + 1] for i in range(4)):
        return False
    if any(not math.isfinite(v) or v < 0.1 or v > 100.0 for v in sell_pcts):
        return False
    return abs(sum(sell_pcts) - 100.0) <= 0.01


def _sync_exit_stage_flags(state: Dict[str, Any]) -> None:
    reference_qty = int(_positive(state.get("exit_reference_qty")))
    if reference_qty <= 0:
        return
    try:
        sell_pcts = tuple(float(v) for v in state.get("exit_sell_pcts"))
    except (TypeError, ValueError, OverflowError):
        sell_pcts = DEFAULT_TP_SELL_PCTS
    if not _validated_exit_plan(DEFAULT_TP_TARGETS_PCT, sell_pcts):
        sell_pcts = DEFAULT_TP_SELL_PCTS
    sold_qty = _positive(state.get("exit_sold_qty"))
    for stage in range(1, 6):
        target = _cumulative_sell_target_qty(reference_qty, sell_pcts, stage)
        state[f"tp{stage}_done"] = sold_qty + EXIT_EPSILON >= target


def apply_sell_fill(
    state: Dict[str, Any],
    filled_qty: float,
    fill_price: float,
    fx_krw_per_usd: float,
    staged: bool = False,
) -> Dict[str, Any]:
    """Account for confirmed sale fills; staged TP fills advance only by actual shares sold."""
    old_qty = _positive(state.get("qty"))
    qty = min(_positive(filled_qty), old_qty)
    price = _positive(fill_price)
    avg = _positive(state.get("avg_price"))
    fx = _positive(fx_krw_per_usd)
    if qty <= 0 or price <= 0 or avg <= 0 or fx <= 0:
        return state
    state["realized_pnl_krw"] = (
        _positive(state.get("realized_pnl_krw"))
        + (price - avg) * qty * fx
    )
    state["qty"] = max(0.0, old_qty - qty)
    if state["qty"] <= 1e-8:
        state["qty"] = 0
    if staged:
        reference_qty = int(_positive(state.get("exit_reference_qty")))
        if reference_qty > 0:
            if state.get("exit_sold_qty") is None:
                state["exit_sold_qty"] = max(0.0, reference_qty - old_qty)
            state["exit_sold_qty"] = min(
                float(reference_qty), _positive(state.get("exit_sold_qty")) + qty
            )
            _sync_exit_stage_flags(state)
    return state


def next_exit_action(
    state: Dict[str, Any],
    current_price: float,
    current_direction: str,
    fx_krw_per_usd: float,
    max_cycle_loss_pct: float = 2.0,
    tp1_pct: float = 8.0,
    tp2_pct: float = 11.5,
    tp3_pct: float = 15.0,
    tp4_pct: float = 18.5,
    tp5_pct: float = 22.0,
    tp1_sell_pct: float = 20.0,
    tp2_sell_pct: float = 20.0,
    tp3_sell_pct: float = 20.0,
    tp4_sell_pct: float = 20.0,
    tp5_sell_pct: float = 20.0,
    structure_invalidated: bool = False,
) -> Optional[Dict[str, Any]]:
    """Return one sequential TP1..TP5 exit action; caller confirms every fill."""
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

    # Emergency exits remain prior to the staged take-profit ladder.
    if cycle_pnl <= -loss_limit_krw:
        return {"action": "MAX_CYCLE_LOSS", "qty": int(math.ceil(qty)),
                "return_pct": return_pct, "cycle_pnl_krw": cycle_pnl,
                "loss_limit_krw": loss_limit_krw}
    if structure_invalidated:
        return {"action": "STRUCTURE_INVALIDATED", "qty": int(math.ceil(qty)),
                "return_pct": return_pct, "cycle_pnl_krw": cycle_pnl}
    if direction in ("BULLISH", "BEARISH") and direction != held_direction:
        return {"action": "DIRECTION_REVERSED", "qty": int(math.ceil(qty)),
                "return_pct": return_pct, "cycle_pnl_krw": cycle_pnl}

    configured_targets = (float(tp1_pct), float(tp2_pct), float(tp3_pct), float(tp4_pct), float(tp5_pct))
    configured_sell_pcts = (
        float(tp1_sell_pct), float(tp2_sell_pct), float(tp3_sell_pct),
        float(tp4_sell_pct), float(tp5_sell_pct),
    )

    reference_qty = int(_positive(state.get("exit_reference_qty")))
    if reference_qty <= 0:
        # Validate the current SETTING only when this cycle first reaches TP1.
        if not _validated_exit_plan(configured_targets, configured_sell_pcts):
            return None
        if return_pct + EXIT_EPSILON < configured_targets[0]:
            return None
        reference_qty = int(math.ceil(qty))
        state["exit_reference_qty"] = reference_qty
        state["exit_sold_qty"] = 0.0
        state["exit_sell_pcts"] = list(configured_sell_pcts)
        state["exit_tp_targets_pct"] = list(configured_targets)
    else:
        # Existing cycles retain their TP plan even if SETTING changes.
        # Do not reject a valid latched plan because the new SETTING is invalid
        # or has changed the ordering of targets midway through a cycle.
        try:
            latched_sell_pcts = tuple(float(v) for v in state.get("exit_sell_pcts"))
        except (TypeError, ValueError, OverflowError):
            latched_sell_pcts = ()
        try:
            latched_targets = tuple(float(v) for v in state.get("exit_tp_targets_pct"))
        except (TypeError, ValueError, OverflowError):
            latched_targets = ()
        if not _validated_exit_plan(latched_targets, latched_sell_pcts):
            if not _validated_exit_plan(configured_targets, configured_sell_pcts):
                return None
            latched_targets, latched_sell_pcts = configured_targets, configured_sell_pcts
            state["exit_tp_targets_pct"] = list(latched_targets)
            state["exit_sell_pcts"] = list(latched_sell_pcts)
        configured_targets, configured_sell_pcts = latched_targets, latched_sell_pcts
        if state.get("exit_sold_qty") is None:
            # One-time migration for cycles saved by the former 3-stage engine.
            state["exit_sold_qty"] = max(0.0, reference_qty - qty)
    state["exit_started"] = True

    sold_qty = _positive(state.get("exit_sold_qty"))
    _sync_exit_stage_flags(state)
    completed = [stage for stage in range(1, 6) if state.get(f"tp{stage}_done")]
    last_completed = max(completed, default=0)

    if last_completed:
        floor_pct = 0.2 if last_completed == 1 else configured_targets[last_completed - 2]
        if return_pct <= floor_pct + EXIT_EPSILON:
            protect_action = "PROTECT_BREAK_EVEN" if last_completed == 1 else f"PROTECT_TP{last_completed - 1}"
            return {"action": protect_action, "qty": int(math.ceil(qty)),
                    "return_pct": return_pct, "cycle_pnl_krw": cycle_pnl}

    for stage in range(1, 6):
        target_sold_qty = _cumulative_sell_target_qty(reference_qty, configured_sell_pcts, stage)
        state[f"tp{stage}_done"] = sold_qty + EXIT_EPSILON >= target_sold_qty
        if state[f"tp{stage}_done"]:
            continue
        if return_pct + EXIT_EPSILON < configured_targets[stage - 1]:
            return None
        request_qty = min(
            int(math.ceil(qty)),
            max(0, target_sold_qty - int(math.floor(sold_qty + EXIT_EPSILON))),
        )
        if request_qty <= 0:
            continue
        return {
            "action": f"TP{stage}", "qty": request_qty,
            "return_pct": return_pct, "cycle_pnl_krw": cycle_pnl,
            "target_pct": configured_targets[stage - 1],
            "sell_pct": configured_sell_pcts[stage - 1],
            "reference_qty": reference_qty, "cumulative_target_qty": target_sold_qty,
        }
    return None
