"""Regression tests for SOXL-only STR probability forecasts and entry gating."""
import math
import unittest

from str_probability_engine import (
    HORIZONS,
    evaluate_probability_gate,
    evaluate_str_probabilities,
)


def _bars(count=1600, gap_at=None):
    price = 35.0
    rows = []
    timestamp = 1_750_000_000
    for index in range(count):
        if gap_at is not None and index == gap_at:
            timestamp += 18 * 60 * 60
        previous = price
        drift = 0.00018 if (index // 160) % 2 == 0 else -0.00013
        wave = 0.00042 * math.sin(index / 7.0)
        price = max(0.1, price * (1.0 + drift + wave))
        rows.append({
            "timestamp": timestamp,
            "open": previous,
            "high": max(previous, price) * 1.0008,
            "low": min(previous, price) * 0.9992,
            "close": price,
            "volume": 1000 + (index % 29) * 10,
        })
        timestamp += 60
    return rows


class StrProbabilityEngineTests(unittest.TestCase):
    def test_insufficient_history_fails_closed(self):
        result = evaluate_str_probabilities(_bars(80))
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertFalse(evaluate_probability_gate(result, "BULLISH")["allowed"])
        self.assertFalse(evaluate_probability_gate(result, "BEARISH")["allowed"])

    def test_model_returns_all_four_horizons_and_normalized_probabilities(self):
        result = evaluate_str_probabilities(_bars())
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["engine"], "STR_PROBABILITY_V1")
        self.assertEqual(set(result["horizons"]), {f"{value}m" for value in HORIZONS})
        self.assertEqual(set(result["probabilities"]), {"down", "flat", "up"})
        self.assertAlmostEqual(sum(result["probabilities"].values()), 100.0, delta=0.05)
        for horizon in HORIZONS:
            detail = result["horizons"][f"{horizon}m"]
            self.assertEqual(detail["status"], "READY")
            self.assertEqual(set(detail["probabilities"]), {"down", "flat", "up"})
            self.assertAlmostEqual(sum(detail["probabilities"].values()), 100.0, delta=0.05)
            self.assertGreaterEqual(detail["validation"]["sample_count"], 20)

    def test_session_gap_is_not_treated_as_a_consecutive_minute_horizon(self):
        result = evaluate_str_probabilities(_bars(1600, gap_at=800))
        self.assertEqual(result["status"], "READY")
        self.assertGreater(result["sample_bar_count"], 1500)
        for detail in result["horizons"].values():
            self.assertLessEqual(detail["sample_count"], 1600)

    def test_probability_gate_allows_only_confirmed_directional_probability(self):
        result = {
            "status": "READY",
            "probabilities": {"up": 58.0, "flat": 20.0, "down": 22.0},
            "horizons": {
                f"{horizon}m": {
                    "probabilities": {"up": 56.0, "flat": 22.0, "down": 22.0}
                }
                for horizon in HORIZONS
            },
        }
        self.assertTrue(evaluate_probability_gate(result, "BULLISH")["allowed"])
        self.assertFalse(evaluate_probability_gate(result, "BEARISH")["allowed"])

    def test_flat_or_weak_probability_blocks_new_entry(self):
        result = {
            "status": "READY",
            "probabilities": {"up": 38.0, "flat": 42.0, "down": 20.0},
            "horizons": {
                f"{horizon}m": {
                    "probabilities": {"up": 39.0, "flat": 41.0, "down": 20.0}
                }
                for horizon in HORIZONS
            },
        }
        gate = evaluate_probability_gate(result, "BULLISH")
        self.assertFalse(gate["allowed"])
        self.assertEqual(gate["status"], "BLOCK")
        self.assertIn("확률", gate["reason"])


if __name__ == "__main__":
    unittest.main()
