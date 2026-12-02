"""Small, order-free market direction engine for KOR and USA."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from threading import RLock
from typing import Any, Callable, Mapping

from forecast_engine import MIN_DIRECTION_CONFIDENCE


VERSION = "12.02.30"
# Inclusive direction boundaries: +10 is BULLISH and -10 is BEARISH.
BULLISH_THRESHOLD = 10.0
BEARISH_THRESHOLD = -10.0


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


def _normalize_result(
    market: str,
    raw: Mapping[str, Any] | None,
    *,
    evaluated: bool = True,
) -> dict[str, Any]:
    raw = raw if isinstance(raw, Mapping) else {}
    status = str(raw.get("status") or "DATA_WAIT").upper()
    score_value = raw.get("score")
    score = _number(score_value, 0.0)
    confidence_value = raw.get("confidence")
    confidence = max(0.0, min(100.0, _number(confidence_value, 100.0)))

    # READY is a complete input set. PARTIAL keeps its fixed-weight score;
    # unavailable factors already contributed zero in forecast_engine.py.
    score_is_usable = status in {"READY", "PARTIAL"} and score_value is not None
    if not score_is_usable:
        direction = "NEUTRAL"
        weight = 0.0
        decision = "WAIT"
        if status not in {"ERROR", "DATA_ERROR"}:
            status = "DATA_WAIT"
    else:
        supplied_direction = str(raw.get("direction") or "").upper().strip()
        if supplied_direction in {"BULLISH", "BEARISH", "NEUTRAL"}:
            direction = supplied_direction
        elif score >= BULLISH_THRESHOLD:
            direction = "BULLISH"
        elif score <= BEARISH_THRESHOLD:
            direction = "BEARISH"
        else:
            direction = "NEUTRAL"

        # A partial score remains visible, but it can only produce a direction
        # when the available factors still meet the shared 60% consensus gate.
        if direction in {"BULLISH", "BEARISH"} and confidence < MIN_DIRECTION_CONFIDENCE:
            direction = "NEUTRAL"
        weight = round(min(100.0, abs(score)), 2) if direction != "NEUTRAL" else 0.0
        decision = direction if direction in {"BULLISH", "BEARISH"} else "WAIT"

    return {
        "version": VERSION,
        "market": market,
        "direction": direction,
        "weight": weight,
        "score": round(score, 2) if score_is_usable else None,
        "confidence": round(confidence, 2) if score_is_usable else 0.0,
        "decision": decision,
        "status": status,
        "reason": str(raw.get("reason") or "판단 근거 없음"),
        "data_key": str(raw.get("data_key") or ""),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evaluated": bool(evaluated),
        "details": {
            key: deepcopy(value)
            for key, value in raw.items()
            if key not in {"direction", "score", "status", "reason", "data_key", "confidence"}
        },
    }


def _error_result(market: str, exc: Exception) -> dict[str, Any]:
    return _normalize_result(
        market,
        {
            "status": "ERROR",
            "score": None,
            "reason": f"{type(exc).__name__}: {str(exc)[:240]}",
        },
    )


class DecisionEngine:
    """One small direction scorer per market; no user-tunable parameter maps."""

    def __init__(
        self,
        *,
        kor_scorer: Callable[..., Mapping[str, Any]] | None = None,
        usa_scorer: Callable[..., Mapping[str, Any]] | None = None,
    ) -> None:
        # Production uses one shared scorer with market-specific input profiles.
        # Explicit per-market scorers remain available for isolated unit tests.
        if kor_scorer is None and usa_scorer is None:
            from forecast_engine import score_market_forecast
            self._forecast_scorer = score_market_forecast
            self._kor_scorer = None
            self._usa_scorer = None
        else:
            from forecast_engine import score_market_forecast
            self._forecast_scorer = None
            self._kor_scorer = kor_scorer or (
                lambda snapshot: score_market_forecast("KOR", snapshot)
            )
            self._usa_scorer = usa_scorer or (
                lambda snapshot: score_market_forecast("USA", snapshot)
            )
        self._lock = RLock()
        self._last_bar_key: dict[str, str] = {}
        self._last_result: dict[str, dict[str, Any]] = {}

    def evaluate_kor(self, *, snapshot: Mapping[str, Any]) -> dict[str, Any]:
        try:
            raw = (
                self._forecast_scorer("KOR", snapshot)
                if self._forecast_scorer is not None
                else self._kor_scorer(snapshot)
            )
            return _normalize_result("KOR", raw)
        except Exception as exc:
            return _error_result("KOR", exc)

    def evaluate_usa(self, *, snapshot: Mapping[str, Any]) -> dict[str, Any]:
        try:
            raw = (
                self._forecast_scorer("USA", snapshot)
                if self._forecast_scorer is not None
                else self._usa_scorer(snapshot)
            )
            return _normalize_result("USA", raw)
        except Exception as exc:
            return _error_result("USA", exc)

    def evaluate_minute(
        self,
        market_code: str,
        completed_bar_key: str,
        **inputs: Any,
    ) -> dict[str, Any]:
        """Evaluate once per distinct completed input minute, separately per market."""
        market_code = str(market_code or "").strip().upper()
        if market_code not in {"KOR", "USA"}:
            raise ValueError("market must be 'KOR' or 'USA'")
        bar_key = str(completed_bar_key or "").strip()
        if not bar_key:
            raise ValueError("completed_bar_key is required")
        with self._lock:
            if self._last_bar_key.get(market_code) == bar_key:
                # Re-score the same completed bars so their age/freshness can
                # transition to DATA_WAIT even when no newer candle arrives.
                # This is still not a new sample and cannot advance confirmations.
                if market_code == "KOR":
                    result = self.evaluate_kor(**inputs)
                else:
                    result = self.evaluate_usa(**inputs)
                result["bar_key"] = bar_key
                result["evaluated"] = False
                result["duplicate_bar"] = True
                self._last_result[market_code] = deepcopy(result)
                return result
            if market_code == "KOR":
                result = self.evaluate_kor(**inputs)
            else:
                result = self.evaluate_usa(**inputs)
            result["bar_key"] = bar_key
            result["evaluated"] = True
            result["duplicate_bar"] = False
            self._last_bar_key[market_code] = bar_key
            self._last_result[market_code] = deepcopy(result)
            return result

    def last_result(self, market: str) -> dict[str, Any] | None:
        market_code = str(market or "").strip().upper()
        with self._lock:
            result = self._last_result.get(market_code)
            return deepcopy(result) if result is not None else None


DECISION_ENGINE = DecisionEngine()


def evaluate_kor_decision(**inputs: Any) -> dict[str, Any]:
    return DECISION_ENGINE.evaluate_kor(**inputs)


def evaluate_usa_decision(**inputs: Any) -> dict[str, Any]:
    return DECISION_ENGINE.evaluate_usa(**inputs)


def evaluate_decision_minute(
    market_code: str, completed_bar_key: str, **inputs: Any
) -> dict[str, Any]:
    return DECISION_ENGINE.evaluate_minute(market_code, completed_bar_key, **inputs)
