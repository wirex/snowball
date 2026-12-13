"""Three-state USA SOXL/SOXS position policy with mandatory cash waiting after exits."""
from __future__ import annotations

from copy import deepcopy
import math
import re

HOLD_SOXL = "HOLD_SOXL"
CASH_WAIT = "CASH_WAIT"
HOLD_SOXS = "HOLD_SOXS"
VALID_POSITION_STATES = {HOLD_SOXL, CASH_WAIT, HOLD_SOXS}


def _number(value, default=0.0):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


def source_timestamp(value):
    """Extract the last Unix timestamp from a source or strategy signal key."""
    text = str(value or "").strip()
    matches = re.findall(r"(?<!\d)(\d{9,})(?!\d)", text)
    return _number(matches[-1], 0.0) if matches else 0.0


def default_usa_position_state(raw=None):
    state = deepcopy(raw) if isinstance(raw, dict) else {}
    candidate = str(state.get("state") or CASH_WAIT).upper().strip()
    state["state"] = candidate if candidate in VALID_POSITION_STATES else CASH_WAIT
    state["requires_fresh_entry"] = bool(state.get("requires_fresh_entry", False))
    state["exit_pending"] = bool(state.get("exit_pending", False))
    state["held_ticker"] = str(state.get("held_ticker") or "").upper().strip()
    state["exit_signal_key"] = str(state.get("exit_signal_key") or "")
    state["exit_source_key"] = str(state.get("exit_source_key") or "")
    state["exit_source_timestamp"] = _number(state.get("exit_source_timestamp"), 0.0)
    state["last_entry_signal_key"] = str(state.get("last_entry_signal_key") or "")
    state["last_rejected_signal_key"] = str(state.get("last_rejected_signal_key") or "")
    state["pending_entry_signal_key"] = str(state.get("pending_entry_signal_key") or "")
    state["pending_entry_direction"] = str(state.get("pending_entry_direction") or "").upper()
    state["version"] = 1
    return state


def direction_for_ticker(ticker):
    ticker = str(ticker or "").upper().strip()
    if ticker == "SOXL":
        return "BULLISH"
    if ticker == "SOXS":
        return "BEARISH"
    return ""


def state_for_ticker(ticker):
    direction = direction_for_ticker(ticker)
    return HOLD_SOXL if direction == "BULLISH" else HOLD_SOXS if direction == "BEARISH" else CASH_WAIT


def prepare_exit(
    raw_state, *, held_ticker="", signal_key="", source_key="",
    source_time=None, reason="", now_timestamp=None
):
    """Latch an exit request without claiming the account is flat before fills verify."""
    state = default_usa_position_state(raw_state)
    ticker = str(held_ticker or state.get("held_ticker") or "").upper().strip()
    if ticker not in {"SOXL", "SOXS"}:
        ticker = "SOXL" if state["state"] == HOLD_SOXL else "SOXS" if state["state"] == HOLD_SOXS else ""
    if ticker:
        state["state"] = state_for_ticker(ticker)
        state["held_ticker"] = ticker
    state["exit_pending"] = True
    state["requires_fresh_entry"] = True
    state["exit_signal_key"] = str(signal_key or source_key or "EXIT")
    state["exit_source_key"] = str(source_key or "")
    state["exit_source_timestamp"] = _number(
        source_time, source_timestamp(source_key) or source_timestamp(signal_key)
    )
    state["exit_direction"] = direction_for_ticker(ticker)
    state["exit_reason"] = str(reason or "")
    state["exit_recorded_at"] = _number(now_timestamp, 0.0)
    state["pending_entry_signal_key"] = ""
    state["pending_entry_direction"] = ""
    return state


def reconcile_position(
    raw_state, ticker, *, source_key="", now_timestamp=None
):
    """Mirror the confirmed broker/ledger holding and only enter CASH_WAIT when flat."""
    state = default_usa_position_state(raw_state)
    ticker = str(ticker or "").upper().strip()
    if ticker in {"SOXL", "SOXS"}:
        state["state"] = state_for_ticker(ticker)
        state["held_ticker"] = ticker
        state["requires_fresh_entry"] = False
        state["pending_entry_signal_key"] = ""
        state["pending_entry_direction"] = ""
        return state

    if state["state"] in {HOLD_SOXL, HOLD_SOXS}:
        previous_ticker = state.get("held_ticker") or (
            "SOXL" if state["state"] == HOLD_SOXL else "SOXS"
        )
        if not state.get("exit_source_timestamp"):
            state["exit_source_key"] = str(source_key or state.get("exit_source_key") or "")
            state["exit_source_timestamp"] = (
                source_timestamp(state["exit_source_key"])
                or _number(now_timestamp, 0.0)
            )
        if not state.get("exit_signal_key"):
            state["exit_signal_key"] = (
                f"EXTERNAL_FLAT:{state.get('exit_source_key') or 'RECONCILED'}"
            )
        state["exit_direction"] = direction_for_ticker(previous_ticker)
        state["exit_reason"] = str(
            state.get("exit_reason") or "BROKER_POSITION_BECAME_FLAT"
        )
    state["state"] = CASH_WAIT
    state["held_ticker"] = ""
    state["exit_pending"] = False
    state["requires_fresh_entry"] = bool(
        state.get("requires_fresh_entry")
        or state.get("exit_signal_key")
        or state.get("exit_source_key")
    )
    state["pending_entry_signal_key"] = ""
    state["pending_entry_direction"] = ""
    return state


def can_enter_after_exit(
    raw_state, direction, signal_key, signal_source_key, signal_timestamp=None
):
    state = default_usa_position_state(raw_state)
    direction = str(direction or "").upper().strip()
    signal_key = str(signal_key or "").strip()
    source_key = str(signal_source_key or "").strip()
    timestamp = (
        _number(signal_timestamp, 0.0)
        or source_timestamp(signal_key)
        or source_timestamp(source_key)
    )

    if direction not in {"BULLISH", "BEARISH"}:
        return False, "INVALID_DIRECTION"
    if state["state"] in {HOLD_SOXL, HOLD_SOXS}:
        return False, "POSITION_ALREADY_HELD"
    if state["exit_pending"]:
        return False, "EXIT_NOT_VERIFIED_FLAT"
    if not signal_key or not source_key or timestamp <= 0.0:
        return False, "FRESH_SIGNAL_METADATA_REQUIRED"
    if signal_key in {
        state.get("exit_signal_key"),
        state.get("last_entry_signal_key"),
        state.get("last_rejected_signal_key"),
    }:
        return False, "SIGNAL_ALREADY_CONSUMED"
    if state["requires_fresh_entry"]:
        exit_time = _number(state.get("exit_source_timestamp"), 0.0)
        if exit_time <= 0.0 or timestamp <= exit_time:
            return False, "WAITING_FOR_INDEPENDENT_POST_EXIT_SIGNAL"
    if state.get("pending_entry_signal_key"):
        return False, "ENTRY_ALREADY_PENDING"
    return True, "FRESH_SIGNAL_AFTER_CASH_WAIT" if state["requires_fresh_entry"] else "INITIAL_ENTRY"


def record_entry_pending(raw_state, direction, signal_key):
    state = default_usa_position_state(raw_state)
    direction = str(direction or "").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        return state
    state["last_entry_signal_key"] = str(signal_key or "")
    state["pending_entry_signal_key"] = str(signal_key or "")
    state["pending_entry_direction"] = direction
    return state


def record_entry_rejected(raw_state, signal_key):
    state = default_usa_position_state(raw_state)
    key = str(signal_key or "").strip()
    if key:
        state["last_rejected_signal_key"] = key
    return state
