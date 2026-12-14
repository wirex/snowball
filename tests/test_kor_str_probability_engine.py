import unittest

from kor_str_probability_engine import (
    ENGINE_ID,
    evaluate_kor_probability_gate,
    evaluate_kor_str_probabilities,
)
from kor_entry_loss_prevention import evaluate_kor_entry_risk


class KorProbabilityAndRiskTests(unittest.TestCase):
    def test_probability_model_fails_closed_with_insufficient_kor_bars(self):
        result = evaluate_kor_str_probabilities([])
        self.assertEqual(result["engine"], ENGINE_ID)
        self.assertEqual(result["version"], "12.14.02")
        self.assertEqual(result["status"], "DATA_WAIT")

    def test_probability_gate_rejects_unready_estimate(self):
        result = evaluate_kor_probability_gate(
            {"status": "DATA_WAIT", "reason": "표본 부족"},
            "BULLISH",
        )
        self.assertFalse(result["allowed"])
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["engine"], ENGINE_ID)

    def test_entry_risk_fails_closed_with_insufficient_bars(self):
        result = evaluate_kor_entry_risk([], "BULLISH", now_ts=1_800_000_000)
        self.assertEqual(result["engine"], "KOR_ENTRY_LOSS_PREVENTION_V1")
        self.assertEqual(result["status"], "WAIT")
        self.assertFalse(result["allowed"])


if __name__ == "__main__":
    unittest.main()
