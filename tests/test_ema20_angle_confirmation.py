import math
import unittest

from ema_primary_bos_manager import (
    classify_ema20_angle_direction,
    ema_pct_slope_angle_degrees,
    resolve_ema_published_direction,
)


class TestEMA20AngleDirection(unittest.TestCase):
    def test_strict_positive_boundary(self):
        self.assertEqual(classify_ema20_angle_direction(2.0), "NEUTRAL")
        self.assertEqual(classify_ema20_angle_direction(2.5 + 5e-10), "NEUTRAL")
        self.assertEqual(classify_ema20_angle_direction(2.500001), "BULLISH")

    def test_strict_negative_boundary(self):
        self.assertEqual(classify_ema20_angle_direction(-2.0), "NEUTRAL")
        self.assertEqual(classify_ema20_angle_direction(-2.5 - 5e-10), "NEUTRAL")
        self.assertEqual(classify_ema20_angle_direction(-2.500001), "BEARISH")

    def test_entire_neutral_band_is_neutral(self):
        for angle in (-2.499, -1.0, 0.0, 1.0, 2.499):
            with self.subTest(angle=angle):
                self.assertEqual(classify_ema20_angle_direction(angle), "NEUTRAL")

    def test_two_point_five_degree_boundary_is_per_bar_percentage_slope(self):
        threshold_slope = math.tan(math.radians(2.5)) * 3.0
        positive = ema_pct_slope_angle_degrees(threshold_slope, lookback_bars=3)
        negative = ema_pct_slope_angle_degrees(-threshold_slope, lookback_bars=3)
        self.assertAlmostEqual(positive, 2.5, places=10)
        self.assertAlmostEqual(negative, -2.5, places=10)
        self.assertEqual(classify_ema20_angle_direction(positive), "NEUTRAL")
        self.assertEqual(classify_ema20_angle_direction(negative), "NEUTRAL")

    def test_stronger_slope_moves_outside_neutral_band(self):
        threshold_slope = math.tan(math.radians(2.5)) * 3.0
        positive = ema_pct_slope_angle_degrees(threshold_slope * 1.1, lookback_bars=3)
        negative = ema_pct_slope_angle_degrees(-threshold_slope * 1.1, lookback_bars=3)
        self.assertGreater(positive, 2.5)
        self.assertLess(negative, -2.5)
        self.assertEqual(classify_ema20_angle_direction(positive), "BULLISH")
        self.assertEqual(classify_ema20_angle_direction(negative), "BEARISH")

    def test_percentage_slope_is_divided_by_lookback_before_angle_conversion(self):
        angle = ema_pct_slope_angle_degrees(0.39, lookback_bars=3)
        self.assertAlmostEqual(angle, math.degrees(math.atan(0.13)), places=10)
        self.assertLess(angle, 8.0)
        self.assertGreater(angle, 7.0)

    def test_two_point_five_degree_boundary_is_used_for_direction_classification(self):
        threshold_slope = math.tan(math.radians(2.5)) * 3.0
        self.assertAlmostEqual(
            ema_pct_slope_angle_degrees(threshold_slope, lookback_bars=3),
            2.5,
            places=10,
        )
        self.assertEqual(
            classify_ema20_angle_direction(
                ema_pct_slope_angle_degrees(threshold_slope, lookback_bars=3)
            ),
            "NEUTRAL",
        )
        stronger = ema_pct_slope_angle_degrees(threshold_slope * 1.1, lookback_bars=3)
        self.assertEqual(classify_ema20_angle_direction(stronger), "BULLISH")

    def test_5m_primary_is_published_when_1m_is_aligned(self):
        result = resolve_ema_published_direction("BULLISH", "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["alignment"], "ALIGNED")

        result = resolve_ema_published_direction("BEARISH", "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["alignment"], "ALIGNED")

    def test_countertrend_1m_blocks_entry_but_does_not_change_5m_trend(self):
        result = resolve_ema_published_direction("BULLISH", "BEARISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["alignment"], "COUNTERTREND")
        self.assertIn("신규진입 대기", result["reason"])

        result = resolve_ema_published_direction("BEARISH", "BULLISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["alignment"], "COUNTERTREND")

    def test_neutral_1m_blocks_entry_but_keeps_5m_primary(self):
        result = resolve_ema_published_direction("BULLISH", "NEUTRAL")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["alignment"], "NEUTRAL")

    def test_missing_1m_data_blocks_entry_but_keeps_ready_5m_trend(self):
        result = resolve_ema_published_direction(
            "BULLISH", "BULLISH", entry_ready=False
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["alignment"], "DATA_WAIT")

    def test_missing_5m_data_does_not_publish_1m_direction(self):
        result = resolve_ema_published_direction(
            "BULLISH", "BULLISH", primary_ready=False
        )
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["alignment"], "DATA_WAIT")

    def test_active_reversal_watch_does_not_neutralize_5m_trend(self):
        result = resolve_ema_published_direction(
            "BEARISH", "BULLISH", reversal_watch_active=True
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["alignment"], "COUNTERTREND")
        self.assertTrue(result["reversal_watch_active"])
        self.assertIn("반전 감시", result["reason"])

    def test_invalid_lookback_returns_none(self):
        for lookback in (0, -1, None, "bad"):
            with self.subTest(lookback=lookback):
                self.assertIsNone(ema_pct_slope_angle_degrees(0.39, lookback))

    def test_invalid_inputs_are_neutral(self):
        for value in (None, "bad", float("nan"), float("inf"), -float("inf")):
            with self.subTest(value=value):
                self.assertEqual(classify_ema20_angle_direction(value), "NEUTRAL")


if __name__ == "__main__":
    unittest.main()
