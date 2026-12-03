"""Regression tests for USA ETF factor score traffic lights."""
from datetime import datetime, timedelta, timezone
import unittest

from market_regime_runtime import install_market_regime_runtime


def _safe_float(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


class USAFactorScoreTrafficLightTests(unittest.TestCase):
    def test_each_etf_light_uses_displayed_component_score_sign(self):
        namespace = {
            "_safe_float": _safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "PREMARKET",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"),
            "dtime": __import__("datetime").time,
            "KOR_HOLIDAYS": set(),
        }
        builder = install_market_regime_runtime(namespace)["_market_regime_status_message"]
        # Raw trend_direction deliberately disagrees with some score signs:
        # traffic lights must follow the displayed component score only.
        rows = {
            "QQQ": {"trend_direction": "BULLISH"},
            "SOXX": {"trend_direction": "BULLISH"},
            "VIXY": {"trend_direction": "BEARISH"},
            "USO": {"trend_direction": "BEARISH"},
            "IEF": {"trend_direction": "BEARISH"},
            "UUP": {"trend_direction": "BULLISH"},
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
        message = builder("USA", result, now_kst, include_quality_diagnostics=False)

        expected = (
            "  - 🟢 VIXY 변동성 ETF:",
            "  - 🔴 SOXX 반도체 ETF:",
            "  - 🔴 QQQ 나스닥 ETF:",
            "  - 🟢 USO 원유 ETF:",
            "  - 🟢 IEF 미국채 ETF:",
            "  - 🔴 UUP 달러 ETF:",
        )
        positions = [message.index(line) for line in expected]
        self.assertEqual(positions, sorted(positions), "USA factor rows must follow the configured display order")
        for line in expected:
            with self.subTest(line=line):
                self.assertIn(line, message)

    def test_zero_and_missing_scores_use_yellow(self):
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
            "direction": "NEUTRAL",
            "status": "PARTIAL",
            "score": 0.0,
            "confidence": 60.0,
            "reason": "test",
            "details": {
                "component_scores": {"QQQ": 0.0, "SOXX": None},
                "factor_weights": {"QQQ": 30.0, "SOXX": 30.0},
                "factor_rows": {},
            },
        }
        now_kst = datetime(
            2026, 12, 3, 22, 37, tzinfo=timezone(timedelta(hours=9))
        )
        message = builder("USA", result, now_kst, include_quality_diagnostics=False)
        self.assertIn("  - 🟡 QQQ 나스닥 ETF:", message)
        self.assertIn("  - 🟡 SOXX 반도체 ETF:", message)


if __name__ == "__main__":
    unittest.main()
