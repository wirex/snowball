"""Regression tests for USA ETF factor-row trend traffic lights."""
from datetime import datetime, timedelta, timezone
import unittest

from forecast_engine import _factor_signal
from market_regime_runtime import install_market_regime_runtime


def _safe_float(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


class USAAFactorTrendTrafficLightTests(unittest.TestCase):
    def test_factor_signal_preserves_raw_completed_trend_direction(self):
        snapshot = {
            "source": "KIS OpenAPI",
            "last": 100.0,
            "timestamp": 1_000_000.0,
            "source_frequency": "5m",
            "trend_score": 55.0,
            "trend_direction": "BULLISH",
            "trend": {
                "ready": True,
                "trend_score": 55.0,
                "trend_direction": "BEARISH",
                "five_minute_bars": 30,
                "required_bars": 10,
            },
        }
        _signal, row, _reason = _factor_signal(
            "QQQ",
            snapshot,
            now_ts=1_000_000.0,
            enforce_freshness=False,
            allow_trend_only=True,
        )
        # The nested completed-trend result is authoritative, even when a
        # separate snapshot alias is inconsistent.
        self.assertEqual(row["trend_direction"], "BEARISH")

    def test_usa_status_prefixes_each_row_with_raw_trend_light(self):
        namespace = {
            "_safe_float": _safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "PREMARKET",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"),
            "dtime": __import__("datetime").time,
            "KOR_HOLIDAYS": set(),
        }
        builder = install_market_regime_runtime(namespace)["_market_regime_status_message"]
        rows = {
            "QQQ":  {"trend_direction": "BEARISH"},
            "SOXX": {"trend_direction": "BEARISH"},
            "VIXY": {"trend_direction": "BULLISH"},
            "USO":  {"trend_direction": "BEARISH"},
            "IEF":  {"trend_direction": "WAIT"},
            "UUP":  {"trend_direction": "BULLISH"},
        }
        result = {
            "direction": "NEUTRAL",
            "status": "READY",
            "score": 6.68,
            "confidence": 65.0,
            "reason": "test",
            "details": {
                "component_scores": {
                    "QQQ": -5.8, "SOXX": -5.3, "VIXY": 47.3,
                    "USO": 52.6, "IEF": 1.3, "UUP": -0.5,
                },
                "factor_weights": {
                    "QQQ": 30.0, "SOXX": 30.0, "VIXY": 12.0,
                    "USO": 8.0, "IEF": 12.0, "UUP": 8.0,
                },
                "effective_factor_weights": {"IEF": 7.4, "UUP": 4.6},
                "factor_rows": rows,
            },
        }
        now_kst = datetime(
            2026, 12, 3, 22, 37, tzinfo=timezone(timedelta(hours=9))
        )
        message = builder(
            "USA", result, now_kst, include_quality_diagnostics=False
        )
        expected = (
            "  - 🔴 QQQ 나스닥 ETF:",
            "  - 🔴 SOXX 반도체 ETF:",
            "  - 🟢 VIXY 변동성 ETF:",
            "  - 🔴 USO 원유 ETF:",
            "  - 🟡 IEF 미국채 ETF:",
            "  - 🟢 UUP 달러 ETF:",
        )
        for line in expected:
            with self.subTest(line=line):
                self.assertIn(line, message)

    def test_traffic_light_is_not_derived_from_sentiment_component_score(self):
        namespace = {
            "_safe_float": _safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "PREMARKET",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"),
            "dtime": __import__("datetime").time,
            "KOR_HOLIDAYS": set(),
        }
        builder = install_market_regime_runtime(namespace)["_market_regime_status_message"]
        result = {
            "direction": "NEUTRAL", "status": "READY", "score": 0.0,
            "confidence": 65.0, "reason": "test",
            "details": {
                "component_scores": {"VIXY": 47.3, "USO": 52.6},
                "factor_weights": {"VIXY": 12.0, "USO": 8.0},
                "factor_rows": {
                    "VIXY": {"trend_direction": "BEARISH"},
                    "USO": {"trend_direction": "BULLISH"},
                },
            },
        }
        now_kst = datetime(
            2026, 12, 3, 22, 37, tzinfo=timezone(timedelta(hours=9))
        )
        message = builder(
            "USA", result, now_kst, include_quality_diagnostics=False
        )
        self.assertIn("  - 🔴 VIXY 변동성 ETF:", message)
        self.assertIn("  - 🟢 USO 원유 ETF:", message)


if __name__ == "__main__":
    unittest.main()
