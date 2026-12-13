"""KOR adapter for the shared steady-trend-reversal signal logic.

It runs the same completed 1m/5m STR pattern as the USA engine, but uses
independent state and KODEX 200 / KODEX inverse instrument identifiers.
This module observes signals only; it never submits broker orders.
"""
from __future__ import annotations

from copy import deepcopy

VERSION = "12.13.06"
ENGINE_ID = "STEADY_TREND_REVERSAL_KOR_V1"
LONG_TICKER = "069500"
INVERSE_TICKER = "114800"


def _rewrite_event(event):
    if not isinstance(event, dict):
        return None
    value = deepcopy(event)
    direction = str(value.get("direction") or "").upper()
    timestamp = int(float(value.get("timestamp") or 0))
    value["engine_id"] = ENGINE_ID
    value["signal_key"] = f"{ENGINE_ID}:{direction}:{timestamp}"
    value["entry_ticker"] = LONG_TICKER if direction == "BULLISH" else INVERSE_TICKER
    value["exit_ticker"] = INVERSE_TICKER if direction == "BULLISH" else LONG_TICKER
    reason = str(value.get("reason") or "")
    value["reason"] = (
        reason.replace("SOXL", "KODEX 200")
        .replace("SOXS", "KODEX 인버스")
        .replace("미국", "한국")
    )
    return value


def analyze_kor_steady_trend_reversal_v1(
    candles, *, state=None, source_key="", bootstrap=False
):
    """Run the shared STR pattern with a separate KOR state namespace."""
    from steady_trend_reversal_v1 import analyze_steady_trend_reversal_v1

    incoming_state = deepcopy(state) if isinstance(state, dict) else {}
    # The shared pure engine does not use its engine_id as a logic input.
    # Restore the KOR identity after evaluation to keep persisted state isolated.
    result = analyze_steady_trend_reversal_v1(
        candles,
        state=incoming_state,
        source_key=source_key,
        bootstrap=bootstrap,
    )
    output = deepcopy(result)
    output["engine_id"] = ENGINE_ID
    state_out = output.get("state")
    if isinstance(state_out, dict):
        state_out["engine_id"] = ENGINE_ID
        last_key = str(state_out.get("last_signal_key") or "")
        if last_key.startswith("STEADY_TREND_REVERSAL_V1:"):
            state_out["last_signal_key"] = last_key.replace(
                "STEADY_TREND_REVERSAL_V1:", f"{ENGINE_ID}:", 1
            )
    events = [_rewrite_event(item) for item in (output.get("events") or [])]
    events = [item for item in events if item is not None]
    output["events"] = events
    output["event"] = _rewrite_event(output.get("event"))
    if output.get("event") is None and events:
        output["event"] = events[0]
    reason = str(output.get("reason") or "")
    output["reason"] = (
        reason.replace("SOXL", "KODEX 200")
        .replace("SOXS", "KODEX 인버스")
        .replace("미국", "한국")
    )
    return output
