import math
import unittest

from ema_primary_bos_manager import (
    classify_ema20_angle_direction,
    ema_pct_slope_angle_degrees,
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
