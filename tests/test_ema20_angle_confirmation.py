import math
import unittest

from ema_primary_bos_manager import (
    classify_ema20_angle_direction,
    ema_slope_rule_angle_degrees,
)


class TestEMA20AngleDirection(unittest.TestCase):
    def test_strict_positive_boundary(self):
        self.assertEqual(classify_ema20_angle_direction(3.0), "NEUTRAL")
        self.assertEqual(classify_ema20_angle_direction(3.0 + 5e-10), "NEUTRAL")
        self.assertEqual(classify_ema20_angle_direction(3.000001), "BULLISH")

    def test_strict_negative_boundary(self):
        self.assertEqual(classify_ema20_angle_direction(-3.0), "NEUTRAL")
        self.assertEqual(classify_ema20_angle_direction(-3.0 - 5e-10), "NEUTRAL")
        self.assertEqual(classify_ema20_angle_direction(-3.000001), "BEARISH")

    def test_entire_neutral_band_is_neutral(self):
        for angle in (-2.999, -1.0, 0.0, 1.0, 2.999):
            with self.subTest(angle=angle):
                self.assertEqual(classify_ema20_angle_direction(angle), "NEUTRAL")

    def test_configured_slope_threshold_maps_to_three_degrees(self):
        positive = ema_slope_rule_angle_degrees(0.01, 0.01)
        negative = ema_slope_rule_angle_degrees(-0.01, 0.01)
        self.assertAlmostEqual(positive, 3.0, places=10)
        self.assertAlmostEqual(negative, -3.0, places=10)
        self.assertEqual(classify_ema20_angle_direction(positive), "NEUTRAL")
        self.assertEqual(classify_ema20_angle_direction(negative), "NEUTRAL")

    def test_stronger_slope_moves_outside_neutral_band(self):
        positive = ema_slope_rule_angle_degrees(0.02, 0.01)
        negative = ema_slope_rule_angle_degrees(-0.02, 0.01)
        self.assertGreater(positive, 3.0)
        self.assertLess(negative, -3.0)
        self.assertEqual(classify_ema20_angle_direction(positive), "BULLISH")
        self.assertEqual(classify_ema20_angle_direction(negative), "BEARISH")

    def test_invalid_inputs_are_neutral(self):
        for value in (None, "bad", float("nan"), float("inf"), -float("inf")):
            with self.subTest(value=value):
                self.assertEqual(classify_ema20_angle_direction(value), "NEUTRAL")


if __name__ == "__main__":
    unittest.main()
