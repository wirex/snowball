"""USA core ETF confirmation and optional support reweight regression tests."""
import threading
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from forecast_engine import SIMPLE_US_WEIGHTS, score_usa_decision


NOW = 1_800_000_000.0


def factor(score, *, age=30.0, source_frequency="1m", inverse=False):
    return {
        "timestamp": NOW - age,
        "age_sec": age,
        "last": 100.0,
        "trend_score": float(score),
        "source": "KIS OpenAPI",
        "source_frequency": source_frequency,
        "change_1m_pct": -0.15 if inverse else 0.15,
        "change_5m_pct": -0.40 if inverse else 0.40,
        "change_15m_pct": -0.80 if inverse else 0.80,
    }


class UsaCoreSupportReweightTests(unittest.TestCase):
    def test_stale_optional_etfs_are_dropped_and_remaining_weights_sum_to_100(self):
        snapshot = {
            "QQQ": factor(35.0),
            "SOXX": factor(45.0),
            "VIXY": factor(-30.0, age=720.0, inverse=True),
            "USO": factor(-20.0, age=1800.0, inverse=True),
            "IEF": factor(20.0, age=3600.0, source_frequency="5m"),
            "UUP": factor(-20.0, age=7200.0, source_frequency="5m", inverse=True),
        }
        snapshot["IEF"]["usa_support_trend_age_sec"] = 3600.0
        snapshot["UUP"]["usa_support_trend_age_sec"] = 7200.0

        result = score_usa_decision(snapshot, now_ts=NOW)

        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["core_etf_ready"])
        self.assertTrue(result["core_etf_aligned"])
        self.assertEqual(result["core_etf_direction"], "BULLISH")
        self.assertAlmostEqual(sum(result["factor_weights"].values()), 100.0, places=5)
        self.assertAlmostEqual(result["factor_weights"]["QQQ"], 33.333333, places=4)
        self.assertAlmostEqual(result["factor_weights"]["SOXX"], 66.666667, places=4)
        for symbol in ("VIXY", "USO", "IEF", "UUP"):
            with self.subTest(symbol=symbol):
                self.assertIsNone(result["component_scores"][symbol])
                self.assertEqual(result["factor_weights"][symbol], 0.0)
                self.assertIn(symbol, result["support_etf_excluded"])

    def test_stale_core_etf_still_fails_closed(self):
        snapshot = {
            "QQQ": factor(35.0, age=240.0),
            "SOXX": factor(45.0),
            "VIXY": factor(-30.0, inverse=True),
            "USO": factor(-20.0, inverse=True),
            "IEF": factor(20.0, source_frequency="5m"),
            "UUP": factor(-20.0, source_frequency="5m", inverse=True),
        }

        result = score_usa_decision(snapshot, now_ts=NOW)

        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertFalse(result["core_etf_ready"])
        self.assertIn("QQQ", result["core_etf_missing"])
        self.assertIsNone(result["component_scores"]["QQQ"])

    def test_opposite_core_directions_wait_even_when_support_is_complete(self):
        snapshot = {
            "QQQ": factor(35.0),
            "SOXX": factor(-45.0, inverse=True),
            "VIXY": factor(-30.0, inverse=True),
            "USO": factor(-20.0, inverse=True),
            "IEF": factor(20.0, source_frequency="5m"),
            "UUP": factor(-20.0, source_frequency="5m", inverse=True),
        }

        result = score_usa_decision(snapshot, now_ts=NOW)

        self.assertEqual(result["status"], "PARTIAL")
        self.assertFalse(result["core_etf_aligned"])
        self.assertEqual(result["core_etf_direction"], "WAIT")


class UsaEtfCompositionHistoryTests(unittest.TestCase):
    def test_changed_support_composition_resets_score_delta_history(self):
        from market_regime_runtime import install_market_regime_runtime

        now = datetime(2026, 12, 23, 14, 40, tzinfo=ZoneInfo("Asia/Seoul"))
        state = {
            "markets": {"KOR": {}, "USA": {}},
            "state_load_error": False,
            "usa_etf_universe_weighted_score": {
                "bucket": "202612231435",
                "score": -20.0,
                "previous_score": -18.0,
                "score_history": [
                    {"bucket": "202612231430", "score": -18.0},
                    {"bucket": "202612231435", "score": -20.0},
                ],
                "reference_status": "READY",
                "score_direction": "BEARISH",
                "confidence": 100.0,
                "weight_signature": "SOXX|QQQ",
            },
        }
        namespace = {
            "LIVE_CONFIG": {},
            "MARKET_REGIME_STATE": state,
            "MARKET_REGIME_STATE_LOCK": threading.RLock(),
            "_market_regime_state_load": lambda: state,
            "_market_regime_state_save": lambda: True,
            "_as_kst_datetime": lambda value=None: value or now,
            "_safe_float": lambda value, default=None: (
                float(value) if value is not None else default
            ),
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        namespace["_market_regime_state_load"] = lambda: state
        namespace["_market_regime_state_save"] = lambda: True
        confirmation = installed["_market_regime_usa_etf_confirmation_snapshot"]
        result = {
            "usa_etf_reference_details": {
                "status": "READY",
                "direction": "BEARISH",
                "confidence": 100.0,
                "component_scores": {
                    "SOXX": -30.0, "VIXY": None, "QQQ": -25.0,
                    "USO": -20.0, "IEF": None, "UUP": None,
                },
                "factor_weights": {
                    "SOXX": 60.0, "VIXY": 0.0, "QQQ": 30.0,
                    "USO": 10.0, "IEF": 0.0, "UUP": 0.0,
                },
            }
        }

        sampled = confirmation(result, "202612231440")

        self.assertTrue(sampled["composition_changed"])
        self.assertIsNone(sampled["delta"])
        self.assertEqual(sampled["recent_deltas"], [])
        self.assertIn("구성 변경", sampled["reason"])
        self.assertEqual(
            state["usa_etf_universe_weighted_score"]["weight_signature"],
            "SOXX|QQQ|USO",
        )


if __name__ == "__main__":
    unittest.main()
