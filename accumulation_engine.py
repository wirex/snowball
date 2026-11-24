"""Observation-only accumulation/distribution detector for SnowBall.

The detector reuses existing KIS cumulative-volume/price quote snapshots. It does
not request market data itself and never participates in EMA, QUANT, or order flow.
Trade-side pressure is estimated with a simple price-tick rule; it is not
exchange-provided aggressor-side volume or Level-2 order-book data.
"""
from collections import deque
from typing import Any, Deque, Dict, Optional


class AccumulationEngine:
    """Detect sustained high-volume absorption while price remains contained."""

    ALLOWED_SESSIONS = {"DAY", "PREMARKET", "REGULAR", "AFTER"}
    MIN_SAMPLE_INTERVAL_SEC = 3.5
    ACCUMULATION_WINDOW_SEC = 180.0
    BASELINE_WINDOW_SEC = 720.0
    MIN_WARMUP_SEC = 360.0
    MAX_HISTORY_SEC = 960.0

    MIN_RELATIVE_VOLUME = 1.8
    MIN_WINDOW_NOTIONAL_USD = 150_000.0
    MIN_DIRECTIONAL_RATIO = 0.58
    MIN_DIRECTIONAL_COVERAGE = 0.30
    MAX_ACCUMULATION_PRICE_CHANGE_PCT = 0.45
    MIN_ACCUMULATION_PRICE_CHANGE_PCT = -0.20
    MAX_PRICE_RANGE_PCT = 0.75
    MIN_ACCUMULATION_PRICE_POSITION = 0.45
    MIN_ABSORPTION_PRICE_CHANGE_PCT = -0.15
    MAX_ABSORPTION_PRICE_CHANGE_PCT = 0.30
    MAX_ABSORPTION_PRICE_RANGE_PCT = 0.50
    MIN_ABSORPTION_PRICE_POSITION = 0.45

    CONFIRMATION_COUNT = 3
    ALERT_COOLDOWN_SEC = 300.0

    def __init__(self) -> None:
        self._states: Dict[str, Dict[str, Any]] = {}

    @staticmethod
    def _as_float(value: Any) -> Optional[float]:
        try:
            if value in (None, ""):
                return None
            parsed = float(str(value).replace(",", "").strip())
            return parsed if parsed >= 0 else None
        except (TypeError, ValueError, OverflowError):
            return None

    def reset(self, ticker: Optional[str] = None) -> None:
        """Clear one symbol's rolling history or all symbols."""
        if ticker:
            self._states.pop(str(ticker).upper().strip(), None)
        else:
            self._states.clear()

    @staticmethod
    def _new_state(session: str, price: float, volume: float, now: float) -> Dict[str, Any]:
        return {
            "session": session,
            "first_ts": now,
            "last_ts": now,
            "last_price": price,
            "last_cumulative_volume": volume,
            "samples": deque(maxlen=1200),
            "candidate_type": "",
            "candidate_count": 0,
            "last_alert_type": "",
            "last_alert_ts": 0.0,
        }

    def update(
        self,
        ticker: str,
        price: Any,
        cumulative_volume: Any,
        timestamp: float,
        session: str,
    ) -> Optional[dict]:
        """Consume a fresh quote snapshot and emit a confirmed observation event."""
        symbol = str(ticker or "").upper().strip()
        session_name = str(session or "").upper().strip()
        price_value = self._as_float(price)
        volume_value = self._as_float(cumulative_volume)
        try:
            now = float(timestamp)
        except (TypeError, ValueError, OverflowError):
            return None

        if symbol not in ("SOXL", "SOXS") or session_name not in self.ALLOWED_SESSIONS:
            return None
        if price_value is None or price_value <= 0 or volume_value is None or now <= 0:
            return None

        state = self._states.get(symbol)
        if state is None or state.get("session") != session_name:
            self._states[symbol] = self._new_state(
                session_name, price_value, volume_value, now
            )
            return None

        last_ts = float(state.get("last_ts", 0.0) or 0.0)
        if now <= last_ts or now - last_ts < self.MIN_SAMPLE_INTERVAL_SEC:
            return None

        previous_cumulative = float(state.get("last_cumulative_volume", volume_value))
        delta_volume = volume_value - previous_cumulative
        if delta_volume < 0:
            # KIS cumulative volume reset: warm up again rather than mixing sessions.
            self._states[symbol] = self._new_state(
                session_name, price_value, volume_value, now
            )
            return None

        previous_price = float(state.get("last_price", price_value))
        if price_value > previous_price:
            buy_volume, sell_volume, unknown_volume = delta_volume, 0.0, 0.0
        elif price_value < previous_price:
            buy_volume, sell_volume, unknown_volume = 0.0, delta_volume, 0.0
        else:
            # Unchanged-price volume is deliberately left unclassified.
            buy_volume, sell_volume, unknown_volume = 0.0, 0.0, delta_volume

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

        recent_start = now - self.ACCUMULATION_WINDOW_SEC
        baseline_start = recent_start - self.BASELINE_WINDOW_SEC
        recent = [row for row in samples if float(row["ts"]) > recent_start]
        baseline = [
            row for row in samples
            if baseline_start < float(row["ts"]) <= recent_start
        ]
        if not recent or not baseline:
            return None

        recent_volume = sum(float(row["volume"]) for row in recent)
        baseline_volume = sum(float(row["volume"]) for row in baseline)
        baseline_seconds = min(
            self.BASELINE_WINDOW_SEC,
            max(1.0, recent_start - float(baseline[0]["ts"])),
        )
        expected_volume = baseline_volume / baseline_seconds * self.ACCUMULATION_WINDOW_SEC
        if expected_volume <= 0:
            return None

        relative_volume = recent_volume / expected_volume
        recent_notional = sum(
            float(row["volume"]) * float(row["price"]) for row in recent
        )
        buy_volume = sum(float(row["buy"]) for row in recent)
        sell_volume = sum(float(row["sell"]) for row in recent)
        directional_volume = buy_volume + sell_volume
        directional_coverage = (
            directional_volume / recent_volume if recent_volume > 0 else 0.0
        )
        buy_ratio = buy_volume / directional_volume if directional_volume > 0 else 0.0
        sell_ratio = sell_volume / directional_volume if directional_volume > 0 else 0.0

        first_price = float(recent[0]["price"])
        price_change_pct = (
            (price_value / first_price - 1.0) * 100.0 if first_price > 0 else 0.0
        )
        prices = [float(row["price"]) for row in recent] + [price_value]
        window_high = max(prices)
        window_low = min(prices)
        price_range_pct = (
            (window_high / window_low - 1.0) * 100.0 if window_low > 0 else 0.0
        )
        price_position = (
            (price_value - window_low) / (window_high - window_low)
            if window_high > window_low else 0.5
        )

        enough_activity = (
            recent_notional >= self.MIN_WINDOW_NOTIONAL_USD
            and relative_volume >= self.MIN_RELATIVE_VOLUME
        )
        accumulation_candidate = bool(
            enough_activity
            and directional_coverage >= self.MIN_DIRECTIONAL_COVERAGE
            and buy_ratio >= self.MIN_DIRECTIONAL_RATIO
            and self.MIN_ACCUMULATION_PRICE_CHANGE_PCT <= price_change_pct
            <= self.MAX_ACCUMULATION_PRICE_CHANGE_PCT
            and price_range_pct <= self.MAX_PRICE_RANGE_PCT
            and price_position >= self.MIN_ACCUMULATION_PRICE_POSITION
        )
        distribution_candidate = bool(
            enough_activity
            and directional_coverage >= self.MIN_DIRECTIONAL_COVERAGE
            and sell_ratio >= self.MIN_DIRECTIONAL_RATIO
            and -self.MAX_ACCUMULATION_PRICE_CHANGE_PCT <= price_change_pct
            <= abs(self.MIN_ACCUMULATION_PRICE_CHANGE_PCT)
            and price_range_pct <= self.MAX_PRICE_RANGE_PCT
            and price_position <= 1.0 - self.MIN_ACCUMULATION_PRICE_POSITION
        )
        # A large amount of trading with almost no price movement can indicate
        # absorption, but if tick-side coverage is weak its direction is unknown.
        # Keep this separate from a directional accumulation claim.
        absorption_candidate = bool(
            enough_activity
            and not accumulation_candidate
            and not distribution_candidate
            and self.MIN_ABSORPTION_PRICE_CHANGE_PCT <= price_change_pct
            <= self.MAX_ABSORPTION_PRICE_CHANGE_PCT
            and price_range_pct <= self.MAX_ABSORPTION_PRICE_RANGE_PCT
            and price_position >= self.MIN_ABSORPTION_PRICE_POSITION
            and (
                directional_coverage < self.MIN_DIRECTIONAL_COVERAGE
                or (buy_ratio < self.MIN_DIRECTIONAL_RATIO and sell_ratio < self.MIN_DIRECTIONAL_RATIO)
            )
        )

        event_type = (
            "ACCUMULATION_CANDIDATE" if accumulation_candidate
            else "DISTRIBUTION_CANDIDATE" if distribution_candidate
            else "ABSORPTION_CANDIDATE" if absorption_candidate
            else ""
        )
        if not event_type:
            state["candidate_type"] = ""
            state["candidate_count"] = 0
            return None

        if state.get("candidate_type") == event_type:
            state["candidate_count"] = int(state.get("candidate_count", 0)) + 1
        else:
            state["candidate_type"] = event_type
            state["candidate_count"] = 1
        if int(state["candidate_count"]) < self.CONFIRMATION_COUNT:
            return None

        last_alert_type = str(state.get("last_alert_type") or "")
        last_alert_ts = float(state.get("last_alert_ts", 0.0) or 0.0)
        if event_type == last_alert_type and now - last_alert_ts < self.ALERT_COOLDOWN_SEC:
            return None

        # Weighted score: relative volume 25, buy/sell imbalance 25,
        # directional coverage 15, price stability 20, range compression 15.
        volume_score = min(25.0, 15.0 + max(0.0, relative_volume - self.MIN_RELATIVE_VOLUME) * 8.0)
        if event_type == "ACCUMULATION_CANDIDATE":
            imbalance = buy_ratio
            imbalance_score = min(25.0, max(0.0, (imbalance - 0.50) * 100.0))
        elif event_type == "DISTRIBUTION_CANDIDATE":
            imbalance = sell_ratio
            imbalance_score = min(25.0, max(0.0, (imbalance - 0.50) * 100.0))
        else:
            # Unknown direction earns no directional-pressure points.
            imbalance_score = 0.0
        coverage_score = min(15.0, directional_coverage / 0.60 * 15.0)
        stability_score = max(0.0, 20.0 * (1.0 - abs(price_change_pct) / 0.60))
        compression_score = max(0.0, 15.0 * (1.0 - price_range_pct / self.MAX_PRICE_RANGE_PCT))
        score = int(round(min(100.0, volume_score + imbalance_score + coverage_score + stability_score + compression_score)))

        state["last_alert_type"] = event_type
        state["last_alert_ts"] = now
        label = {
            "ACCUMULATION_CANDIDATE": "거래량 증가 + 매수 압력 + 가격 하락 억제(매집 후보)",
            "DISTRIBUTION_CANDIDATE": "거래량 증가 + 매도 압력 + 가격 상승 억제(분산 후보)",
            "ABSORPTION_CANDIDATE": "대량 거래량 + 좁은 가격 범위 + 하락 억제(흡수 가능성, 수급 방향 불명)",
        }[event_type]
        return {
            "ticker": symbol,
            "session": session_name,
            "event_type": event_type,
            "direction": (
                "BULLISH" if event_type == "ACCUMULATION_CANDIDATE"
                else "BEARISH" if event_type == "DISTRIBUTION_CANDIDATE"
                else "NEUTRAL"
            ),
            "label": label,
            "score": score,
            "score_breakdown": {
                "volume": round(volume_score, 1),
                "imbalance": round(imbalance_score, 1),
                "coverage": round(coverage_score, 1),
                "stability": round(stability_score, 1),
                "compression": round(compression_score, 1),
            },
            "price": price_value,
            "volume_3m": recent_volume,
            "expected_volume_3m": expected_volume,
            "relative_volume": relative_volume,
            "recent_notional_usd": recent_notional,
            "buy_ratio": buy_ratio,
            "sell_ratio": sell_ratio,
            "directional_coverage": directional_coverage,
            "price_change_pct": price_change_pct,
            "price_range_pct": price_range_pct,
            "price_position": price_position,
            "confirmation_count": int(state["candidate_count"]),
            "timestamp": now,
            "observation_only": True,
        }
