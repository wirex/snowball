import ast
import unittest
from pathlib import Path

from ema_primary_bos_manager import classify_ema_direction_alignment, classify_ema_trend_persistence


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"


class EMATrendPersistenceTests(unittest.TestCase):
    def test_bullish_is_confirmed_only_with_two_closes_and_higher_low(self):
        result = classify_ema_trend_persistence(
            published_direction="BULLISH",
            angle_degrees=3.2,
            previous_angle_degrees=2.8,
            previous_angle_2_degrees=2.1,
            price_aligned_bars=2,
            higher_low=True,
        )
        self.assertEqual(result["status"], "CONFIRMED")
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])

    def test_bearish_is_confirmed_symmetrically_with_lower_high(self):
        result = classify_ema_trend_persistence(
            published_direction="BEARISH",
            angle_degrees=-3.4,
            previous_angle_degrees=-2.9,
            previous_angle_2_degrees=-2.2,
            price_aligned_bars=2,
            lower_high=True,
        )
        self.assertEqual(result["status"], "CONFIRMED")
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertTrue(result["entry_allowed"])

    def test_early_candidate_is_observed_but_not_entry_allowed(self):
        result = classify_ema_trend_persistence(
            published_direction="NEUTRAL",
            angle_degrees=0.7,
            previous_angle_degrees=0.1,
            previous_angle_2_degrees=-0.4,
            price_aligned_bars=1,
        )
        self.assertEqual(result["status"], "EARLY")
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertTrue(result["angle_improving"])
        self.assertFalse(result["entry_allowed"])

    def test_early_opposite_candidate_can_precede_published_direction_flip(self):
        result = classify_ema_trend_persistence(
            published_direction="BEARISH",
            angle_degrees=0.8,
            previous_angle_degrees=0.2,
            previous_angle_2_degrees=-0.3,
            price_aligned_bars=1,
        )
        self.assertEqual(result["status"], "EARLY")
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertFalse(result["entry_allowed"])

    def test_two_closes_against_ema_without_support_are_whipsaw_risk(self):
        result = classify_ema_trend_persistence(
            published_direction="BULLISH",
            angle_degrees=0.5,
            previous_angle_degrees=0.8,
            previous_angle_2_degrees=1.1,
            price_opposite_bars=2,
        )
        self.assertEqual(result["status"], "WHIPSAW_RISK")
        self.assertFalse(result["entry_allowed"])

    def test_direction_angle_conflict_without_early_support_is_risk(self):
        result = classify_ema_trend_persistence(
            published_direction="BEARISH",
            angle_degrees=0.3,
            previous_angle_degrees=0.5,
            previous_angle_2_degrees=0.7,
            price_opposite_bars=2,
            lower_high=True,
        )
        self.assertEqual(result["status"], "WHIPSAW_RISK")
        self.assertFalse(result["entry_allowed"])

    def test_aligned_bos_can_confirm_without_higher_low_flag(self):
        result = classify_ema_trend_persistence(
            published_direction="BULLISH",
            angle_degrees=2.9,
            previous_angle_degrees=2.5,
            previous_angle_2_degrees=2.2,
            price_aligned_bars=2,
            aligned_bos=True,
        )
        self.assertEqual(result["status"], "CONFIRMED")
        self.assertTrue(result["entry_allowed"])

    def test_missing_angle_stays_wait_and_never_allows_entry(self):
        result = classify_ema_trend_persistence(
            published_direction="BULLISH",
            angle_degrees=None,
            price_aligned_bars=2,
            higher_low=True,
        )
        self.assertEqual(result["status"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_confirmed_entry_requires_the_full_1m_angle_threshold(self):
        result = classify_ema_trend_persistence(
            published_direction="BULLISH",
            angle_degrees=2.2,
            previous_angle_degrees=1.9,
            previous_angle_2_degrees=1.5,
            price_aligned_bars=2,
            higher_low=True,
            minimum_confirmed_angle_degrees=2.5,
        )
        self.assertEqual(result["status"], "EARLY")
        self.assertFalse(result["entry_allowed"])
        self.assertFalse(result["angle_threshold_confirmed"])

    def test_confirmed_entry_requires_5m_direction_and_1m_timing_to_align(self):
        result = classify_ema_trend_persistence(
            published_direction="BEARISH",
            angle_degrees=3.1,
            previous_angle_degrees=2.7,
            previous_angle_2_degrees=2.1,
            price_aligned_bars=2,
            higher_low=True,
            minimum_confirmed_angle_degrees=2.5,
        )
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertNotEqual(result["status"], "CONFIRMED")
        self.assertFalse(result["entry_allowed"])


    def test_live_direction_and_execution_use_decision_engine_separation(self):
        source = SERVER.read_text(encoding="utf-8")
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        decision = (ROOT / "decision_engine.py").read_text(encoding="utf-8")
        order_source = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
        exit_source = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")
        self.assertNotIn("def _calculate_session_ema_direction(", source)
        self.assertIn("DECISION_ENGINE.evaluate_minute(", runtime)
        self.assertIn("def _market_regime_notify_direction_change(", runtime)
        self.assertIn("def evaluate_minute(", decision)
        self.assertIn("def execute_order(", order_source)
        self.assertIn("def _decision_engine_process_exit(", exit_source)

    def test_5m_bearish_and_1m_neutral_is_neutral_entry_wait(self):
        result = classify_ema_direction_alignment(
            primary_direction="BEARISH",
            entry_direction="NEUTRAL",
            primary_ready=True,
            entry_ready=True,
        )
        self.assertEqual(result, "NEUTRAL")

    def test_5m_bearish_and_1m_bullish_is_countertrend_entry_block(self):
        result = classify_ema_direction_alignment(
            primary_direction="BEARISH",
            entry_direction="BULLISH",
            primary_ready=True,
            entry_ready=True,
        )
        self.assertEqual(result, "COUNTERTREND")

    def test_5m_and_1m_matching_directions_are_aligned(self):
        self.assertEqual(
            classify_ema_direction_alignment("BEARISH", "BEARISH"),
            "ALIGNED",
        )
        self.assertEqual(
            classify_ema_direction_alignment("BULLISH", "BULLISH"),
            "ALIGNED",
        )

    def test_missing_5m_or_1m_data_blocks_entry_alignment(self):
        self.assertEqual(
            classify_ema_direction_alignment("BEARISH", "BEARISH", entry_ready=False),
            "DATA_WAIT",
        )
        self.assertEqual(
            classify_ema_direction_alignment("NEUTRAL", "BULLISH", primary_ready=True),
            "DATA_WAIT",
        )



if __name__ == "__main__":
    unittest.main()
