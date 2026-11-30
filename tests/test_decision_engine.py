"""Tests for the shared KOR/USA Decision Engine contract."""
import unittest

from decision_engine import DecisionEngine, KOR_PARAMETERS, USA_PARAMETERS


class DecisionEngineTests(unittest.TestCase):
    def test_profiles_are_independent(self):
        self.assertIsNot(KOR_PARAMETERS, USA_PARAMETERS)
        self.assertIsNot(KOR_PARAMETERS, USA_PARAMETERS.get("macro_weights"))
        self.assertEqual(KOR_PARAMETERS["flow_context_weight"], 40.0)
        self.assertEqual(KOR_PARAMETERS["samsung_weight"], 20.0)
        self.assertEqual(KOR_PARAMETERS["hynix_weight"], 20.0)
        self.assertEqual(KOR_PARAMETERS["us_market_weight"], 20.0)
        self.assertEqual(USA_PARAMETERS["constituent_weight"], 30.0)
        self.assertEqual(USA_PARAMETERS["strong_bullish_threshold"], 35.0)
        self.assertEqual(USA_PARAMETERS["strong_bearish_threshold"], -35.0)
        self.assertEqual(sum(USA_PARAMETERS["macro_weights"].values()), 20.0)

    def test_shared_output_contract_and_market_specific_parameters(self):
        seen = {}

        def kor_scorer(*args, params=None):
            seen["kor"] = params
            return {"status": "READY", "score": 32.5, "reason": "kor ok", "data_key": "k1"}

        def usa_scorer(*args, params=None):
            seen["usa"] = params
            return {"status": "READY", "score": -41.25, "reason": "usa ok", "data_key": "u1"}

        engine = DecisionEngine(
            kor_scorer=kor_scorer,
            usa_scorer=usa_scorer,
            kor_bluechip_fetcher=lambda: {},
            usa_snapshot_fetcher=lambda: {},
        )
        kor = engine.evaluate_kor(
            market={}, current_flow={}, previous_flow={}, fx={}, bluechips={}
        )
        usa = engine.evaluate_usa(snapshot={})

        expected = {"market", "direction", "weight", "score", "decision", "status", "reason"}
        self.assertTrue(expected.issubset(kor))
        self.assertTrue(expected.issubset(usa))
        self.assertEqual(kor["direction"], "BULLISH")
        self.assertEqual(kor["weight"], 32.5)
        self.assertEqual(kor["score"], 32.5)
        self.assertEqual(usa["direction"], "BEARISH")
        self.assertEqual(usa["weight"], 41.25)
        self.assertEqual(usa["score"], -41.25)
        self.assertEqual(seen["kor"]["profile"], "KOR")
        self.assertEqual(seen["usa"]["profile"], "USA")

    def test_neutral_score_returns_wait_and_zero_weight(self):
        engine = DecisionEngine(
            kor_scorer=lambda *args, params=None: {
                "status": "READY", "score": 12.0, "reason": "weak edge"
            },
            usa_scorer=lambda *args, params=None: {
                "status": "READY", "score": 12.0, "reason": "weak edge"
            },
            kor_bluechip_fetcher=lambda: {},
            usa_snapshot_fetcher=lambda: {},
        )
        result = engine.evaluate_usa(snapshot={})
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["decision"], "WAIT")
        self.assertEqual(result["weight"], 0.0)

    def test_data_wait_never_publishes_direction_or_weight(self):
        engine = DecisionEngine(
            kor_scorer=lambda *args, params=None: {
                "status": "DATA_WAIT", "score": 85.0, "reason": "stale data"
            },
            usa_scorer=lambda *args, params=None: {
                "status": "DATA_WAIT", "score": 85.0, "reason": "stale data"
            },
            kor_bluechip_fetcher=lambda: {},
            usa_snapshot_fetcher=lambda: {},
        )
        result = engine.evaluate_usa(snapshot={})
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["weight"], 0.0)
        self.assertEqual(result["decision"], "WAIT")
        self.assertEqual(result["status"], "DATA_WAIT")

    def test_same_completed_bar_is_evaluated_once_per_market(self):
        calls = {"usa": 0, "kor": 0}

        def usa_scorer(*args, params=None):
            calls["usa"] += 1
            return {"status": "READY", "score": 25.0, "reason": "ok", "data_key": "u"}

        def kor_scorer(*args, params=None):
            calls["kor"] += 1
            return {"status": "READY", "score": -25.0, "reason": "ok", "data_key": "k"}

        engine = DecisionEngine(
            kor_scorer=kor_scorer,
            usa_scorer=usa_scorer,
            kor_bluechip_fetcher=lambda: {},
            usa_snapshot_fetcher=lambda: {},
        )
        first = engine.evaluate_minute("USA", "20261130-1000", snapshot={})
        duplicate = engine.evaluate_minute("USA", "20261130-1000", snapshot={})
        kor = engine.evaluate_minute(
            "KOR", "20261130-1000",
            market={}, current_flow={}, previous_flow={}, fx={}, bluechips={}
        )

        self.assertTrue(first["evaluated"])
        self.assertFalse(duplicate["evaluated"])
        self.assertTrue(duplicate["duplicate_bar"])
        self.assertEqual(calls["usa"], 1)
        self.assertEqual(calls["kor"], 1)
        self.assertEqual(kor["direction"], "BEARISH")


if __name__ == "__main__":
    unittest.main()
