"""Tests for the simplified, order-free Decision Engine."""
import unittest

from decision_engine import DecisionEngine
from market_regime_strategy import (
    SIMPLE_KOR_WEIGHTS,
    SIMPLE_US_WEIGHTS,
    score_kor_decision,
    score_usa_decision,
)


NOW = 1_800_000_000.0


def snap(score, symbol="TEST", proxy="", age=10.0):
    return {
        "timestamp": NOW - age,
        "age_sec": age,
        "last": 100.0,
        "trend_score": float(score),
        "source": "KIS OpenAPI",
        "symbol": symbol,
        "proxy_symbol": proxy,
        "source_frequency": "1m",
    }


class SimpleDecisionEngineTests(unittest.TestCase):
    def test_fixed_weights_are_simple_and_sum_to_100(self):
        self.assertEqual(SIMPLE_KOR_WEIGHTS, {
            "K200F": 40.0, "SAMSUNG": 20.0,
            "SK_HYNIX": 20.0, "US_MARKET": 20.0,
        })
        self.assertEqual(sum(SIMPLE_US_WEIGHTS.values()), 100.0)
        self.assertEqual(SIMPLE_US_WEIGHTS, {
            "NQ": 30.0, "SOXX": 30.0, "VIX": 15.0,
            "OIL": 10.0, "TNX": 15.0,
        })

    def test_kor_kis_futures_can_set_bullish_direction_without_optional_inputs(self):
        result = score_kor_decision({
            "futures": snap(80, "KOSPI200 FUTURES"),
            "stocks": {},
            "us_market": {},
        }, now_ts=NOW)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertGreaterEqual(result["score"], 30.0)
        engine = DecisionEngine(
            kor_scorer=lambda snapshot: result,
            usa_scorer=lambda snapshot: {"status": "READY", "score": 0.0},
        )
        normalized = engine.evaluate_kor(snapshot={})
        self.assertEqual(normalized["direction"], "BULLISH")

    def test_kor_uses_only_four_primary_factor_groups(self):
        result = score_kor_decision({
            "futures": snap(70, "KOSPI200"),
            "stocks": {
                "SAMSUNG": snap(50, "005930"),
                "SK_HYNIX": snap(40, "000660"),
            },
            "us_market": {
                "NQ": snap(40, "NQ=F"),
                "SOXX": snap(50, "SOXX"),
                "VIX": snap(-30, "VIX"),
                "OIL": snap(-20, "CL=F"),
                "TNX": snap(-20, "TNX"),
            },
        }, now_ts=NOW)
        self.assertEqual(result["status"], "READY")
        self.assertGreater(result["score"], 18.0)
        self.assertEqual(set(result["component_scores"]), {
            "K200F", "SAMSUNG", "SK_HYNIX", "US_MARKET"
        })

    def test_usa_risk_factor_directions_are_inverted_and_proxies_are_supported(self):
        result = score_usa_decision({
            "NQ": snap(60, "NQ=F"),
            "SOXX": snap(60, "SOXX"),
            "VIX": snap(-40, "VIXY", "VIXY"),
            "OIL": snap(-30, "CL=F"),
            "TNX": snap(30, "IEF", "IEF"),
        }, now_ts=NOW)
        self.assertEqual(result["status"], "READY")
        self.assertGreater(result["score"], 18.0)
        self.assertGreater(result["component_scores"]["VIX"], 0.0)
        self.assertGreater(result["component_scores"]["OIL"], 0.0)
        self.assertGreater(result["component_scores"]["TNX"], 0.0)

    def test_usa_off_session_accepts_previous_session_uso_within_24_hours(self):
        result = score_usa_decision({
            "off_session": True,
            "NQ": snap(10, "NQ=F"),
            "SOXX": snap(-20, "SOXX"),
            "VIX": snap(30, "VIXY", "VIXY"),
            "OIL": snap(-25, "USO", "USO", age=24862.0),
            "TNX": snap(10, "IEF", "IEF"),
        }, now_ts=NOW)

        self.assertEqual(result["status"], "READY")
        self.assertNotIn("OIL", result["missing"])
        self.assertEqual(result["component_scores"]["OIL"], 25.0)

    def test_usa_off_session_rejects_stale_soxx_from_current_score(self):
        result = score_usa_decision({
            "off_session": True,
            "NQ": snap(10, "NQ=F"),
            "SOXX": snap(-34.8, "SOXX", age=37297.0),
            "VIX": snap(30, "VIXY", "VIXY"),
            "OIL": snap(-25, "USO", "USO"),
            "TNX": snap(10, "IEF", "IEF"),
        }, now_ts=NOW)

        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertIsNone(result["score"])
        self.assertIsNone(result["component_scores"]["SOXX"])
        self.assertIn("SOXX", result["missing"])
        self.assertEqual(result["factor_rows"]["SOXX"]["age_sec"], 37297.0)
        self.assertEqual(result["factor_rows"]["SOXX"]["freshness_limit_sec"], 180.0)
        self.assertFalse(result["factor_rows"]["SOXX"]["freshness_ok"])

    def test_usa_soxx_five_minute_bar_uses_completion_grace(self):
        soxx = snap(-20, "SOXX", age=250.0)
        soxx["source_frequency"] = "5m"
        result = score_usa_decision({
            "off_session": True,
            "NQ": snap(10, "NQ=F"),
            "SOXX": soxx,
            "VIX": snap(30, "VIXY", "VIXY"),
            "OIL": snap(-25, "USO", "USO"),
            "TNX": snap(10, "IEF", "IEF"),
        }, now_ts=NOW)

        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["factor_rows"]["SOXX"]["freshness_limit_sec"], 300.0)
        self.assertTrue(result["factor_rows"]["SOXX"]["freshness_ok"])

    def test_usa_regular_session_still_rejects_stale_uso(self):
        result = score_usa_decision({
            "off_session": False,
            "NQ": snap(10, "NQ=F"),
            "SOXX": snap(-20, "SOXX"),
            "VIX": snap(30, "VIXY", "VIXY"),
            "OIL": snap(-25, "USO", "USO", age=24862.0),
            "TNX": snap(10, "IEF", "IEF"),
        }, now_ts=NOW)

        self.assertEqual(result["status"], "PARTIAL")
        self.assertIn("OIL", result["missing"])

    def test_usa_bearish_risk_factors_reduce_score(self):
        result = score_usa_decision({
            "NQ": snap(-60, "NQ=F"),
            "SOXX": snap(-50, "SOXX"),
            "VIX": snap(70, "VIX"),
            "OIL": snap(50, "CL=F"),
            "TNX": snap(60, "TNX"),
        }, now_ts=NOW)
        self.assertEqual(result["status"], "READY")
        self.assertLess(result["score"], -18.0)
        self.assertEqual(result["direction"] if "direction" in result else "derived", "derived")

    def test_missing_primary_usa_anchors_returns_data_wait(self):
        result = score_usa_decision({
            "NQ": None, "SOXX": snap(50), "VIX": snap(20),
        }, now_ts=NOW)
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertIsNone(result["score"])

    def test_partial_result_can_publish_direction(self):
        engine = DecisionEngine(
            kor_scorer=lambda snapshot: {
                "status": "PARTIAL", "score": 35.0, "reason": "some optional factors missing"
            },
            usa_scorer=lambda snapshot: {
                "status": "PARTIAL", "score": -35.0, "reason": "some optional factors missing"
            },
        )
        self.assertEqual(engine.evaluate_kor(snapshot={})["direction"], "BULLISH")
        self.assertEqual(engine.evaluate_usa(snapshot={})["direction"], "BEARISH")

    def test_same_completed_bar_is_evaluated_once_per_market(self):
        calls = {"kor": 0, "usa": 0}

        def kor_scorer(snapshot):
            calls["kor"] += 1
            return {"status": "READY", "score": 25.0}

        def usa_scorer(snapshot):
            calls["usa"] += 1
            return {"status": "READY", "score": -25.0}

        engine = DecisionEngine(kor_scorer=kor_scorer, usa_scorer=usa_scorer)
        first = engine.evaluate_minute("USA", "20261201-1000", snapshot={})
        duplicate = engine.evaluate_minute("USA", "20261201-1000", snapshot={})
        kor = engine.evaluate_minute("KOR", "20261201-1000", snapshot={})
        self.assertTrue(first["evaluated"])
        self.assertFalse(duplicate["evaluated"])
        self.assertTrue(duplicate["duplicate_bar"])
        self.assertEqual(calls, {"kor": 1, "usa": 1})
        self.assertEqual(kor["direction"], "BULLISH")


if __name__ == "__main__":
    unittest.main()
