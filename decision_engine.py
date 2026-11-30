"""Unified, order-free Decision Engine for KOR and USA.

The engine is limited to market direction scoring. It does not import a broker,
place/cancel orders, manage positions, or execute exits. The caller supplies
completed source-bar keys and invokes evaluate_minute when a new active source bar arrives
(typically 1m; native KIS equity inputs are 5m).
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from threading import RLock
from typing import Any, Callable, Mapping


VERSION = "12.01.07"

# Separate profiles: changing one market cannot silently modify the other.
KOR_PARAMETERS: dict[str, Any] = {
    "profile": "KOR",
    "bullish_threshold": 18.0,
    "bearish_threshold": -18.0,
    "flow_context_weight": 40.0,
    "samsung_weight": 20.0,
    "hynix_weight": 20.0,
    "bluechip_weight_multipliers": {"SAMSUNG": 1.5, "SK_HYNIX": 2.0},
    "us_market_weight": 20.0,
    "us_market_weights": {"SOX": 8.0, "SOXX": 4.0, "NQ": 4.0, "US10Y": 2.0, "VIX": 2.0},
    "us_market_weight_multipliers": {"SOXX": 2.5, "NQ": 1.2, "US10Y": 1.0, "VIX": 2.0},
    "fx_trend_weight_multiplier": 1.5,
    "us_market_max_age_sec": 259200.0,
    "us_futures_max_age_sec": 180.0,
    "min_us_market_weight_coverage": 6.0,
    "max_data_age_sec": 180.0,
}

USA_PARAMETERS: dict[str, Any] = {
    "profile": "USA",
    "bullish_threshold": 18.0,
    "bearish_threshold": -18.0,
    "strong_bullish_threshold": 35.0,
    "strong_bearish_threshold": -35.0,
    "soxx_weight": 50.0,
    "constituent_weight": 30.0,
    "min_component_count": 15,
    "min_component_coverage": 0.80,
    "constituent_weight_multipliers": {"NVDA": 2.0, "MU": 1.5, "WDC": 1.0, "STX": 1.0},
    "vix_spike_parameters": {
        "daily_warning_pct": 15.0,
        "daily_confirmed_pct": 25.0,
        "intraday_pct": 15.0,
        "ma10_deviation_pct": 15.0,
        "high_retention_pct": -5.0,
        "term_ratio": 1.0,
        "max_age_sec": 180.0,
        "max_term_age_sec": 1200.0,
    },
    "macro_weights": {
        "US10Y": 10.0,
        "VIX": 5.0,
        "DXY": 3.0,
        "WTI": 2.0,
    },
    "macro_weight_multipliers": {"US10Y": 1.0, "VIX": 2.0, "DXY": 1.0, "WTI": 0.3},
    "min_macro_weight_coverage": 15.0,
    "max_data_age_sec": 180.0,
    "off_session_intraday_max_age_sec": 900.0,
    "off_session_daily_max_age_sec": 604800.0,
    "required_macro_keys": ("US10Y", "VIX"),
}


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


def _normalize_result(
    market: str,
    raw: Mapping[str, Any] | None,
    params: Mapping[str, Any],
    *,
    evaluated: bool = True,
) -> dict[str, Any]:
    raw = raw if isinstance(raw, Mapping) else {}
    status = str(raw.get("status") or "DATA_WAIT").upper()
    score_value = raw.get("score")
    score = _number(score_value, 0.0)
    bullish_threshold = _number(params.get("bullish_threshold"), 18.0)
    bearish_threshold = _number(params.get("bearish_threshold"), -18.0)

    if status != "READY" or score_value is None:
        direction = "NEUTRAL"
        weight = 0.0
        decision = "WAIT"
        status = "DATA_WAIT" if status not in {"ERROR", "DATA_ERROR"} else status
    elif score >= bullish_threshold:
        direction = "BULLISH"
        weight = round(min(100.0, abs(score)), 2)
        decision = "BULLISH"
    elif score <= bearish_threshold:
        direction = "BEARISH"
        weight = round(min(100.0, abs(score)), 2)
        decision = "BEARISH"
    else:
        direction = "NEUTRAL"
        weight = 0.0
        decision = "WAIT"

    return {
        "version": VERSION,
        "market": market,
        "direction": direction,
        "weight": weight,
        "score": round(score, 2),
        "decision": decision,
        "status": status,
        "reason": str(raw.get("reason") or "판단 근거 없음"),
        "data_key": str(raw.get("data_key") or ""),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evaluated": bool(evaluated),
        "details": {
            key: deepcopy(value)
            for key, value in raw.items()
            if key not in {"direction", "score", "status", "reason", "data_key"}
        },
    }


def _error_result(market: str, exc: Exception) -> dict[str, Any]:
    params = KOR_PARAMETERS if market == "KOR" else USA_PARAMETERS
    return _normalize_result(
        market,
        {
            "status": "ERROR",
            "score": None,
            "reason": f"{type(exc).__name__}: {str(exc)[:240]}",
        },
        params,
    )


class DecisionEngine:
    """One scoring interface with independent KOR/USA parameter profiles."""

    def __init__(
        self,
        *,
        kor_scorer: Callable[..., Mapping[str, Any]] | None = None,
        usa_scorer: Callable[..., Mapping[str, Any]] | None = None,
        kor_bluechip_fetcher: Callable[..., Mapping[str, Any]] | None = None,
        usa_snapshot_fetcher: Callable[..., Mapping[str, Any]] | None = None,
        kor_parameters: Mapping[str, Any] | None = None,
        usa_parameters: Mapping[str, Any] | None = None,
    ) -> None:
        # Deferred imports let tests inject pure scorers without network access.
        if kor_scorer is None or usa_scorer is None:
            from market_regime_strategy import (
                score_kor_market_regime,
                score_usa_market_regime,
            )
            kor_scorer = kor_scorer or score_kor_market_regime
            usa_scorer = usa_scorer or score_usa_market_regime

        if kor_bluechip_fetcher is None or usa_snapshot_fetcher is None:
            from market_regime_strategy import (
                fetch_kor_bluechip_snapshots,
                fetch_usa_market_snapshot,
            )
            kor_bluechip_fetcher = kor_bluechip_fetcher or fetch_kor_bluechip_snapshots
            usa_snapshot_fetcher = usa_snapshot_fetcher or fetch_usa_market_snapshot

        self._kor_scorer = kor_scorer
        self._usa_scorer = usa_scorer
        self._kor_bluechip_fetcher = kor_bluechip_fetcher
        self._usa_snapshot_fetcher = usa_snapshot_fetcher
        self.kor_parameters = deepcopy(dict(kor_parameters or KOR_PARAMETERS))
        self.usa_parameters = deepcopy(dict(usa_parameters or USA_PARAMETERS))
        self._lock = RLock()
        self._last_bar_key: dict[str, str] = {}
        self._last_result: dict[str, dict[str, Any]] = {}

    def evaluate_kor(
        self,
        *,
        market: Mapping[str, Any],
        current_flow: Mapping[str, Any],
        previous_flow: Mapping[str, Any],
        fx: Mapping[str, Any],
        bluechips: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Score KOR futures/spot/FX context plus Samsung and SK hynix."""
        params = deepcopy(self.kor_parameters)
        try:
            if bluechips is None:
                bluechips = self._kor_bluechip_fetcher()
            raw = self._kor_scorer(
                market,
                current_flow,
                previous_flow,
                fx,
                bluechips,
                params=params,
            )
            return _normalize_result("KOR", raw, params)
        except Exception as exc:
            return _error_result("KOR", exc)

    def evaluate_usa(
        self,
        *,
        snapshot: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Score SOXX constituent breadth/weights plus USA macro context."""
        params = deepcopy(self.usa_parameters)
        try:
            if snapshot is None:
                snapshot = self._usa_snapshot_fetcher()
            raw = self._usa_scorer(snapshot, params=params)
            return _normalize_result("USA", raw, params)
        except Exception as exc:
            return _error_result("USA", exc)

    def evaluate_minute(
        self,
        market_code: str,
        completed_bar_key: str,
        **inputs: Any,
    ) -> dict[str, Any]:
        """Evaluate once per new completed source-bar key, independently per market.

        completed_bar_key must identify a fully completed source bar. Repeated
        calls for the same key return the previous result without rescoring or
        refetching. Source cadence may be 1m or native 5m, depending on feed.
        KOR and USA keep independent result caches.
        """
        market_code = str(market_code or "").strip().upper()
        if market_code not in {"KOR", "USA"}:
            raise ValueError("market must be 'KOR' or 'USA'")
        bar_key = str(completed_bar_key or "").strip()
        if not bar_key:
            raise ValueError("completed_bar_key is required")

        with self._lock:
            if self._last_bar_key.get(market_code) == bar_key:
                cached = deepcopy(self._last_result[market_code])
                cached["evaluated"] = False
                cached["duplicate_bar"] = True
                return cached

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
        """Return a copy of the latest result for one market."""
        market_code = str(market or "").strip().upper()
        with self._lock:
            result = self._last_result.get(market_code)
            return deepcopy(result) if result is not None else None


# One shared instance, with independent market profiles and bar-key caches.
DECISION_ENGINE = DecisionEngine()


def evaluate_kor_decision(**inputs: Any) -> dict[str, Any]:
    """Convenience entry point for the KOR profile."""
    return DECISION_ENGINE.evaluate_kor(**inputs)


def evaluate_usa_decision(**inputs: Any) -> dict[str, Any]:
    """Convenience entry point for the USA profile."""
    return DECISION_ENGINE.evaluate_usa(**inputs)


def evaluate_decision_minute(
    market_code: str,
    completed_bar_key: str,
    **inputs: Any,
) -> dict[str, Any]:
    """Entry point for a server's completed-one-minute-bar loop."""
    return DECISION_ENGINE.evaluate_minute(market_code, completed_bar_key, **inputs)
