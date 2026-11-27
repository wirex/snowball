"""Observation-only USA regular-session flow detector.

The detector consumes one lightweight KIS REST SOXL/SOXS quote sample every
5 seconds during the USA REGULAR session. It does not open a separate WebSocket feed.
Trade direction is estimated with the tick rule; this is not exchange-level
time-and-sales aggressor data or a full Level-2 order-book imbalance feed.
"""
from collections import deque
from typing import Deque, Dict, Optional, Any



_FLOW_DIRECTION_LIGHTS = {
    "BULLISH": "🟢",
    "BEARISH": "🔴",
    "NEUTRAL": "🟡",
}


def format_flow_watch_header(current_direction: Any, event_direction: Any, ticker: Any) -> str:
    """Format FLOW WATCH as current market state + this flow event direction."""
    current = str(current_direction or "").upper().strip()
    event = str(event_direction or "").upper().strip()
    current_icon = _FLOW_DIRECTION_LIGHTS.get(current, "⚪")
    event_icon = _FLOW_DIRECTION_LIGHTS.get(event, "⚪")
    symbol = str(ticker or "").upper().strip() or "UNKNOWN"
    return f"{current_icon} {event_icon} [FLOW WATCH] USA — {symbol}"


class SmartMoneyFlowDetector:
    """Detect unusual short-window volume and price-tick pressure."""

    SHORT_WINDOW_SEC = 30.0
    BASELINE_WINDOW_SEC = 180.0
    MIN_WARMUP_SEC = 120.0
    MIN_WINDOW_VOLUME = 500.0
    MIN_RELATIVE_VOLUME = 2.0
    MIN_DIRECTIONAL_RATIO = 0.68
    MIN_DIRECTIONAL_COVERAGE = 0.35
    MIN_PRICE_RESPONSE_PCT = 0.015
    ALERT_COOLDOWN_SEC = 90.0
    MAX_HISTORY_SEC = 300.0

    def __init__(self) -> None:
        self._states: Dict[str, Dict[str, Any]] = {}

    @staticmethod
    def _as_float(value: Any) -> Optional[float]:
        try:
            if value in (None, ""):
                return None
            result = float(str(value).replace(",", "").strip())
            return result if result >= 0 else None
        except (TypeError, ValueError, OverflowError):
            return None

    def reset(self, ticker: Optional[str] = None) -> None:
        """Reset one ticker or all detector history."""
        if ticker:
            self._states.pop(str(ticker).upper().strip(), None)
        else:
            self._states.clear()

    def update(
        self,
        ticker: str,
        price: Any,
        cumulative_volume: Any,
        timestamp: float,
        session: str,
    ) -> Optional[dict]:
        """Consume one fresh quote snapshot and return a new alert event, if any."""
        symbol = str(ticker or "").upper().strip()
        session_name = str(session or "").upper().strip()
        price_value = self._as_float(price)
        volume_value = self._as_float(cumulative_volume)
        try:
            now = float(timestamp)
        except (TypeError, ValueError, OverflowError):
            return None

        # FLOW WATCH is valid only during the U.S. exchange regular session.
        if session_name != "REGULAR" or symbol not in ("SOXL", "SOXS"):
            return None
        if not symbol or price_value is None or price_value <= 0 or volume_value is None:
            return None

        state = self._states.get(symbol)
        if state is None:
            self._states[symbol] = {
                "session_key": "REGULAR",
                "first_ts": now,
                "last_ts": now,
                "last_price": price_value,
                "last_cumulative_volume": volume_value,
                "last_tick_direction": 0,
                "samples": deque(maxlen=500),
                "candidate_type": "",
                "candidate_count": 0,
                "last_alert_type": "",
                "last_alert_ts": 0.0,
            }
            return None

        # Ignore repeated/stale quote snapshots.
        if now <= float(state.get("last_ts", 0.0)):
            return None

        previous_cumulative = float(state.get("last_cumulative_volume", volume_value))
        delta_volume = volume_value - previous_cumulative
        if delta_volume < 0:
            # Cumulative volume rolled over (new trading session or feed reset).
            self._states[symbol] = {
                "session_key": "REGULAR",
                "first_ts": now,
                "last_ts": now,
                "last_price": price_value,
                "last_cumulative_volume": volume_value,
                "last_tick_direction": 0,
                "samples": deque(maxlen=500),
                "candidate_type": "",
                "candidate_count": 0,
                "last_alert_type": "",
                "last_alert_ts": 0.0,
            }
            return None

        previous_price = float(state.get("last_price", price_value))
        if price_value > previous_price:
            tick_direction = 1
            state["last_tick_direction"] = 1
        elif price_value < previous_price:
            tick_direction = -1
            state["last_tick_direction"] = -1
        else:
            # Do not invent buyer/seller aggression for unchanged-price volume.
            tick_direction = 0

        buy_volume = delta_volume if tick_direction > 0 else 0.0
        sell_volume = delta_volume if tick_direction < 0 else 0.0
        unknown_volume = delta_volume if tick_direction == 0 else 0.0

        samples: Deque[dict] = state["samples"]
        samples.append({
            "ts": now,
            "price": price_value,
            "volume": delta_volume,
            "buy": buy_volume,
            "sell": sell_volume,
            "unknown": unknown_volume,
        })
        cutoff = now - self.MAX_HISTORY_SEC
        while samples and float(samples[0]["ts"]) < cutoff:
            samples.popleft()

        state["last_ts"] = now
        state["last_price"] = price_value
        state["last_cumulative_volume"] = volume_value

        if now - float(state.get("first_ts", now)) < self.MIN_WARMUP_SEC:
            return None

        short_start = now - self.SHORT_WINDOW_SEC
        baseline_start = now - self.SHORT_WINDOW_SEC - self.BASELINE_WINDOW_SEC
        recent = [row for row in samples if float(row["ts"]) > short_start]
        baseline = [
            row for row in samples
            if baseline_start < float(row["ts"]) <= short_start
        ]
        if not recent or not baseline:
            return None

        recent_volume = sum(float(row["volume"]) for row in recent)
        baseline_volume = sum(float(row["volume"]) for row in baseline)
        # Use the observed baseline span during warm-up instead of pretending
        # the full 180 seconds were collected after a process restart.
        baseline_seconds = min(
            self.BASELINE_WINDOW_SEC,
            max(1.0, short_start - float(baseline[0]["ts"])),
        )
        expected_30s_volume = baseline_volume / baseline_seconds * self.SHORT_WINDOW_SEC
        if expected_30s_volume <= 0:
            return None

        relative_volume = recent_volume / expected_30s_volume
        if (
            recent_volume < self.MIN_WINDOW_VOLUME
            or relative_volume < self.MIN_RELATIVE_VOLUME
        ):
            state["candidate_type"] = ""
            state["candidate_count"] = 0
            return None

        buy_volume_30s = sum(float(row["buy"]) for row in recent)
        sell_volume_30s = sum(float(row["sell"]) for row in recent)
        directional_volume = buy_volume_30s + sell_volume_30s
        directional_coverage = directional_volume / recent_volume if recent_volume > 0 else 0.0
        buy_ratio = buy_volume_30s / directional_volume if directional_volume > 0 else 0.0
        sell_ratio = sell_volume_30s / directional_volume if directional_volume > 0 else 0.0

        first_price = float(recent[0]["price"])
        price_change_pct = (
            (price_value / first_price - 1.0) * 100.0 if first_price > 0 else 0.0
        )

        event_type = "VOLUME_SURGE_UNCONFIRMED"
        direction = "NEUTRAL"
        if directional_coverage >= self.MIN_DIRECTIONAL_COVERAGE:
            if buy_ratio >= self.MIN_DIRECTIONAL_RATIO:
                direction = "BULLISH"
                event_type = (
                    "BUY_PRESSURE"
                    if price_change_pct >= self.MIN_PRICE_RESPONSE_PCT
                    else "BUY_ABSORPTION"
                )
            elif sell_ratio >= self.MIN_DIRECTIONAL_RATIO:
                direction = "BEARISH"
                event_type = (
                    "SELL_PRESSURE"
                    if price_change_pct <= -self.MIN_PRICE_RESPONSE_PCT
                    else "SELL_ABSORPTION"
                )

        # Require two consecutive evaluations of the same condition to reduce noise.
        if state.get("candidate_type") == event_type:
            state["candidate_count"] = int(state.get("candidate_count", 0)) + 1
        else:
            state["candidate_type"] = event_type
            state["candidate_count"] = 1
        if int(state["candidate_count"]) < 2:
            return None

        last_alert_type = str(state.get("last_alert_type") or "")
        last_alert_ts = float(state.get("last_alert_ts", 0.0) or 0.0)
        if (
            event_type == last_alert_type
            and now - last_alert_ts < self.ALERT_COOLDOWN_SEC
        ):
            return None

        state["last_alert_type"] = event_type
        state["last_alert_ts"] = now
        labels = {
            "BUY_PRESSURE": "틱 기준 매수 우위 + 가격 상승 반응",
            "BUY_ABSORPTION": "틱 기준 매수 우위, 가격 반응 약함(흡수 가능성)",
            "SELL_PRESSURE": "틱 기준 매도 우위 + 가격 하락 반응",
            "SELL_ABSORPTION": "틱 기준 매도 우위, 가격 반응 약함(흡수 가능성)",
            "VOLUME_SURGE_UNCONFIRMED": "거래량 급증, 매수·매도 틱 방향 불명",
        }
        return {
            "ticker": symbol,
            "event_type": event_type,
            "direction": direction,
            "label": labels[event_type],
            "price": price_value,
            "volume_30s": recent_volume,
            "expected_volume_30s": expected_30s_volume,
            "relative_volume": relative_volume,
            "buy_volume_30s": buy_volume_30s,
            "sell_volume_30s": sell_volume_30s,
            "buy_ratio": buy_ratio,
            "sell_ratio": sell_ratio,
            "directional_coverage": directional_coverage,
            "price_change_pct": price_change_pct,
            "confirmation_count": int(state.get("candidate_count", 0) or 0),
            "required_confirmation_count": 2,
            "timestamp": now,
            "session": session_name,
            "observation_only": True,
        }
