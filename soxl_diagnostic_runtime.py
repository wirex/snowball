"""Observer-only SOXL diagnostics and delayed direction outcome tracking."""
from __future__ import annotations

import json
import math
import os
import threading
import time
from datetime import datetime, timedelta, timezone

VERSION = "12.19.02"
ENGINE_ID = "SOXL_DIAGNOSTIC_V1"
HORIZONS_MINUTES = (1, 3, 5, 10)
RAPID_THRESHOLDS_PCT = {1: 1.00, 2: 1.25, 3: 1.50}
FLAT_BAND_PCT = 0.05
MAX_PENDING_SAMPLES = 720
BAR_SECONDS = 60.0
STALE_SECONDS = 180.0
KST = timezone(timedelta(hours=9))

_LOCK = threading.RLock()
_LAST_BAR_TIMESTAMP = 0.0
_LAST_SNAPSHOT_SIGNATURE = ""
_LAST_ISSUE_SIGNATURE = ()
_PENDING = []


def _number(value, default=None):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


def _completed_bars(rows, now_ts):
    selected = {}
    for raw in rows if isinstance(rows, list) else []:
        if not isinstance(raw, dict):
            continue
        stamp = _number(raw.get("timestamp"))
        close = _number(raw.get("close"))
        if stamp is None or stamp <= 0 or close is None or close <= 0:
            continue
        if stamp + BAR_SECONDS > now_ts + 1e-6:
            continue
        open_price = _number(raw.get("open"), close)
        high = _number(raw.get("high"), max(open_price, close))
        low = _number(raw.get("low"), min(open_price, close))
        if (
            open_price is None or high is None or low is None
            or min(open_price, high, low) <= 0
            or high < max(open_price, close)
            or low > min(open_price, close)
            or high < low
        ):
            continue
        selected[int(stamp)] = {
            "timestamp": float(int(stamp)),
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": max(0.0, _number(raw.get("volume"), 0.0) or 0.0),
        }
    return [selected[key] for key in sorted(selected)]


def _pct_change(current, previous):
    if previous is None or current is None or previous <= 0:
        return None
    return round((current / previous - 1.0) * 100.0, 4)


def _component_map(evaluation):
    result = {}
    patterns = evaluation.get("patterns")
    for item in patterns if isinstance(patterns, list) else []:
        if not isinstance(item, dict):
            continue
        pattern_id = str(item.get("pattern_id") or "").upper().strip()
        if not pattern_id:
            continue
        result[pattern_id] = {
            "direction": str(item.get("direction") or "WAIT").upper(),
            "valid": bool(item.get("valid")),
            "confirmed": bool(item.get("confirmed")),
            "reason": str(item.get("reason") or "")[:240],
            "priority": _number(item.get("priority")),
        }
        for key in (
            "move_pct", "threshold_pct", "horizon_minutes", "moves",
            "high_trend", "low_trend", "net_100m_pct", "net_return_bias",
            "slope_30m_pct", "change_15m_pct", "formation",
        ):
            if key in item:
                result[pattern_id][key] = item.get(key)
    return result


def _swing_sequence(points, rising_label, falling_label):
    prices = [
        _number(item.get("price"))
        for item in points if isinstance(item, dict)
    ]
    prices = [price for price in prices if price is not None and price > 0]
    if len(prices) < 3:
        return "INSUFFICIENT"
    last = prices[-3:]
    rising = last[0] < last[1] < last[2]
    falling = last[0] > last[1] > last[2]
    if rising:
        return rising_label
    if falling:
        return falling_label
    return "MIXED"


def _recent_returns(bars):
    if not bars:
        return {}
    by_ts = {int(item["timestamp"]): item["close"] for item in bars}
    latest = bars[-1]
    latest_ts = int(latest["timestamp"])
    output = {}
    for minutes in (1, 2, 3, 5, 10, 15):
        previous = by_ts.get(latest_ts - minutes * 60)
        output[f"{minutes}m"] = _pct_change(latest["close"], previous)
    return output


def _rapid_crossings(returns):
    up = []
    down = []
    for minutes in (1, 2, 3):
        value = returns.get(f"{minutes}m")
        threshold = RAPID_THRESHOLDS_PCT[minutes]
        if value is None:
            continue
        if value >= threshold:
            up.append(minutes)
        if value <= -threshold:
            down.append(minutes)
    return up, down


def _directional_outcome(direction, return_pct):
    if return_pct is None:
        return "UNAVAILABLE"
    if abs(return_pct) < FLAT_BAND_PCT:
        return "FLAT"
    aligned = (
        (direction == "BULLISH" and return_pct > 0)
        or (direction == "BEARISH" and return_pct < 0)
    )
    return "ALIGNED" if aligned else "OPPOSED"


def _json_safe(value):
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return str(value)[:240]


def _diagnostic_path(log_dir, now_ts):
    root = str(log_dir or "").strip()
    if not root:
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    folder = os.path.join(root, "diagnostics")
    os.makedirs(folder, exist_ok=True)
    day = datetime.fromtimestamp(now_ts, KST).strftime("%Y%m%d")
    return os.path.join(folder, f"soxl_{day}.jsonl")


def _append_record(path, record):
    encoded = json.dumps(
        _json_safe(record),
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    with open(path, "a", encoding="utf-8") as stream:
        stream.write(encoded + "\n")
        stream.flush()


def _resolve_pending(bars, now_ts, path):
    global _PENDING
    if not bars:
        return 0
    by_ts = {int(item["timestamp"]): item["close"] for item in bars}
    latest_ts = int(bars[-1]["timestamp"])
    remaining = []
    resolved = 0
    for sample in _PENDING:
        base_ts = int(sample["base_timestamp"])
        completed = dict(sample.get("completed") or {})
        for horizon in HORIZONS_MINUTES:
            key = str(horizon)
            if key in completed:
                continue
            target_ts = base_ts + horizon * 60
            target_close = by_ts.get(target_ts)
            if target_close is not None:
                change = _pct_change(target_close, sample["base_close"])
                outcome = _directional_outcome(sample["direction"], change)
                _append_record(path, {
                    "record_type": "forward_outcome",
                    "diagnostic_engine": ENGINE_ID,
                    "version": VERSION,
                    "source_key": sample["source_key"],
                    "base_timestamp": base_ts,
                    "target_timestamp": target_ts,
                    "horizon_minutes": horizon,
                    "direction": sample["direction"],
                    "signal_event": sample["signal_event"],
                    "selected_pattern": sample["selected_pattern"],
                    "base_close": sample["base_close"],
                    "target_close": target_close,
                    "return_pct": change,
                    "outcome": outcome,
                    "evaluated_at_utc": datetime.fromtimestamp(now_ts, timezone.utc).isoformat(),
                })
                completed[key] = outcome
                resolved += 1
            elif latest_ts >= target_ts + 60:
                _append_record(path, {
                    "record_type": "forward_outcome",
                    "diagnostic_engine": ENGINE_ID,
                    "version": VERSION,
                    "source_key": sample["source_key"],
                    "base_timestamp": base_ts,
                    "target_timestamp": target_ts,
                    "horizon_minutes": horizon,
                    "direction": sample["direction"],
                    "signal_event": sample["signal_event"],
                    "selected_pattern": sample["selected_pattern"],
                    "base_close": sample["base_close"],
                    "target_close": None,
                    "return_pct": None,
                    "outcome": "MISSING_BAR",
                    "evaluated_at_utc": datetime.fromtimestamp(now_ts, timezone.utc).isoformat(),
                })
                completed[key] = "MISSING_BAR"
                resolved += 1
        sample["completed"] = completed
        if len(completed) < len(HORIZONS_MINUTES):
            remaining.append(sample)
    _PENDING = remaining[-MAX_PENDING_SAMPLES:]
    return resolved


def observe_soxl_diagnostic(
    bars_1m,
    evaluation,
    official_result,
    *,
    now_ts=None,
    log_dir=None,
):
    """Record SOXL market/engine diagnostics; never changes official signals or orders."""
    global _LAST_BAR_TIMESTAMP, _LAST_SNAPSHOT_SIGNATURE, _LAST_ISSUE_SIGNATURE, _PENDING
    now_ts = _number(now_ts, time.time())
    evaluation = evaluation if isinstance(evaluation, dict) else {}
    official_result = official_result if isinstance(official_result, dict) else {}
    bars = _completed_bars(bars_1m, now_ts)
    latest = bars[-1] if bars else {}
    latest_ts = int(latest.get("timestamp") or 0)
    price = latest.get("close")
    age = max(0.0, now_ts - (latest_ts + BAR_SECONDS)) if latest_ts else None
    components = _component_map(evaluation)
    returns = _recent_returns(bars)
    up_crossings, down_crossings = _rapid_crossings(returns)

    official_direction = str(
        official_result.get("final_trade_signal")
        or official_result.get("direction")
        or evaluation.get("direction")
        or "WAIT"
    ).upper().strip()
    if official_direction not in {"BULLISH", "BEARISH"}:
        official_direction = "WAIT"
    candidate = str(evaluation.get("candidate_direction") or "WAIT").upper()
    selected_pattern = str(evaluation.get("selected_pattern") or "NONE")
    status = str(official_result.get("status") or evaluation.get("status") or "DATA_WAIT").upper()
    pivot = next(
        (item for item in (evaluation.get("patterns") or [])
         if isinstance(item, dict) and item.get("pattern_id") == "PIVOT_STRUCTURE"),
        {},
    )
    highs = pivot.get("high_pivots") if isinstance(pivot.get("high_pivots"), list) else []
    lows = pivot.get("low_pivots") if isinstance(pivot.get("low_pivots"), list) else []
    structure = {
        "high_sequence": _swing_sequence(highs, "HH", "LH"),
        "low_sequence": _swing_sequence(lows, "HL", "LL"),
        "high_trend": str(pivot.get("high_trend") or "WAIT"),
        "low_trend": str(pivot.get("low_trend") or "WAIT"),
        "pivot_direction": str(pivot.get("direction") or "WAIT"),
        "trend_bias": str(evaluation.get("trend_bias") or "WAIT"),
        "high_pivots": highs[-3:],
        "low_pivots": lows[-3:],
    }

    recent = bars[-15:]
    gaps = [
        int(recent[index]["timestamp"] - recent[index - 1]["timestamp"])
        for index in range(1, len(recent))
    ]
    gap_count = sum(1 for gap in gaps if gap > 90)
    issues = []
    issue_codes = set()

    def add_issue(code, severity, detail):
        if code not in issue_codes:
            issue_codes.add(code)
            issues.append({
                "code": code,
                "severity": severity,
                "detail": str(detail)[:240],
            })

    if status == "READY" and age is not None and age > STALE_SECONDS:
        add_issue("READY_WITH_STALE_FEED", "HIGH", f"완료 1분봉 age={age:.1f}s")
    if age is not None and age > STALE_SECONDS:
        add_issue("STALE_1M_DATA", "HIGH", f"최신 완료 1분봉 지연 {age:.1f}s")
    if gap_count:
        add_issue("ONE_MINUTE_BAR_GAP", "MEDIUM", f"최근 15개 봉 구간에서 90초 초과 공백 {gap_count}회")

    short = components.get("COUNTERTREND_15M", {})
    short_direction = str(short.get("direction") or "WAIT").upper()
    pivot_direction = str(pivot.get("direction") or "WAIT").upper()
    trend = components.get("TREND_30M", {})
    trend_direction = str(trend.get("direction") or "WAIT").upper()

    if official_direction in {"BULLISH", "BEARISH"}:
        if short_direction in {"BULLISH", "BEARISH"} and short_direction != official_direction:
            add_issue(
                "OFFICIAL_VS_15M_COUNTERTREND", "MEDIUM",
                f"공식={official_direction}, 15분={short_direction}; 15분은 원래 참고 전용",
            )
        if pivot_direction in {"BULLISH", "BEARISH"} and pivot_direction != official_direction:
            add_issue(
                "OFFICIAL_VS_PIVOT_STRUCTURE", "HIGH",
                f"공식={official_direction}, 확정 피봇={pivot_direction}",
            )
        if trend_direction in {"BULLISH", "BEARISH"} and trend_direction != official_direction:
            add_issue(
                "OFFICIAL_VS_TREND_30M", "HIGH",
                f"공식={official_direction}, TREND_30M={trend_direction}",
            )
        for horizon in (3, 5):
            move = returns.get(f"{horizon}m")
            if move is not None and (
                (official_direction == "BULLISH" and move <= -0.50)
                or (official_direction == "BEARISH" and move >= 0.50)
            ):
                add_issue(
                    "SHORT_TERM_PRICE_CONTRADICTION", "MEDIUM",
                    f"공식={official_direction}, 최근 {horizon}분 가격변화={move:+.3f}%",
                )
                break

    rapid = components.get("RAPID_MOVE", {})
    rapid_confirmed = bool(rapid.get("confirmed"))
    if up_crossings and down_crossings:
        add_issue(
            "RAPID_OPPOSING_WINDOWS", "MEDIUM",
            f"급등 기준 충족 구간={up_crossings}, 급락 기준 충족 구간={down_crossings}",
        )
    elif (up_crossings or down_crossings) and not rapid_confirmed:
        add_issue(
            "RAPID_THRESHOLD_NOT_CONFIRMED", "HIGH",
            f"가격 변화는 RAPID 기준 충족했으나 엔진 미확정: 상승={up_crossings}, 하락={down_crossings}",
        )

    if status == "READY" and selected_pattern in {"NONE", "NO_TRADE"}:
        add_issue("READY_WITHOUT_SELECTED_PATTERN", "HIGH", f"READY인데 선택 패턴={selected_pattern}")

    now_utc = datetime.fromtimestamp(now_ts, timezone.utc)
    now_kst = datetime.fromtimestamp(now_ts, KST)
    source_key = str(
        official_result.get("data_key")
        or evaluation.get("source_key")
        or f"SOXL:1m:{latest_ts}"
    )
    signal_event = bool(
        official_result.get("signal_event")
        or official_result.get("entry_allowed")
        or evaluation.get("event")
    )
    signature = (
        latest_ts, status, official_direction, candidate, selected_pattern,
        tuple(sorted(issue_codes)),
    )
    path = _diagnostic_path(log_dir, now_ts)

    with _LOCK:
        resolved_outcomes = _resolve_pending(bars, now_ts, path)
        new_bar = bool(latest_ts and latest_ts > _LAST_BAR_TIMESTAMP)
        if signature == _LAST_SNAPSHOT_SIGNATURE:
            return {
                "written": False,
                "reason": "DUPLICATE_DIAGNOSTIC_SNAPSHOT",
                "resolved_outcomes": resolved_outcomes,
                "issues": issues,
            }

        snapshot = {
            "record_type": "snapshot",
            "diagnostic_engine": ENGINE_ID,
            "version": VERSION,
            "evaluated_at_utc": now_utc.isoformat(),
            "evaluated_at_kst": now_kst.isoformat(),
            "market": "USA",
            "symbol": "SOXL",
            "source_key": source_key,
            "latest_completed_1m_timestamp": latest_ts or None,
            "latest_completed_1m_close": price,
            "latest_bar_age_sec": round(age, 2) if age is not None else None,
            "completed_1m_bar_count": len(bars),
            "recent_15m_gap_count": gap_count,
            "recent_gap_seconds": gaps,
            "returns_pct": returns,
            "market_structure": structure,
            "components": components,
            "rapid_threshold_crossings": {
                "up_minutes": up_crossings,
                "down_minutes": down_crossings,
                "thresholds_pct": RAPID_THRESHOLDS_PCT,
            },
            "official": {
                "direction": official_direction,
                "candidate_direction": candidate,
                "status": status,
                "selected_pattern": selected_pattern,
                "signal_event": signal_event,
                "coordinator_status": evaluation.get("coordinator_status"),
                "reason": str(official_result.get("reason") or evaluation.get("reason") or "")[:320],
            },
            "issues": issues,
            "observer_only": True,
            "orders_allowed": False,
        }

        try:
            _append_record(path, snapshot)
        except (OSError, TypeError, ValueError) as exc:
            return {
                "written": False,
                "reason": f"DIAGNOSTIC_WRITE_ERROR:{type(exc).__name__}:{str(exc)[:120]}",
                "resolved_outcomes": resolved_outcomes,
                "issues": issues,
            }

        if new_bar and official_direction in {"BULLISH", "BEARISH"} and price:
            _PENDING.append({
                "source_key": source_key,
                "base_timestamp": latest_ts,
                "base_close": price,
                "direction": official_direction,
                "signal_event": signal_event,
                "selected_pattern": selected_pattern,
                "completed": {},
            })
            _PENDING = _PENDING[-MAX_PENDING_SAMPLES:]

        should_alert = bool(issue_codes) and tuple(sorted(issue_codes)) != _LAST_ISSUE_SIGNATURE
        _LAST_ISSUE_SIGNATURE = tuple(sorted(issue_codes)) if issue_codes else ()
        _LAST_SNAPSHOT_SIGNATURE = signature
        if new_bar:
            _LAST_BAR_TIMESTAMP = latest_ts

    return {
        "written": True,
        "path": path,
        "source_key": source_key,
        "new_bar": new_bar,
        "resolved_outcomes": resolved_outcomes,
        "issues": issues,
        "should_alert": should_alert,
        "alert_summary": ", ".join(sorted(issue_codes)),
        "snapshot": snapshot,
    }


def _reset_diagnostic_state_for_tests():
    """Reset process-local observer state; tests only."""
    global _LAST_BAR_TIMESTAMP, _LAST_SNAPSHOT_SIGNATURE, _LAST_ISSUE_SIGNATURE, _PENDING
    with _LOCK:
        _LAST_BAR_TIMESTAMP = 0.0
        _LAST_SNAPSHOT_SIGNATURE = ""
        _LAST_ISSUE_SIGNATURE = ()
        _PENDING = []

[executed on device: Minion-2.local (d1dbae32-33e0-4961-956a-171b60460776)]