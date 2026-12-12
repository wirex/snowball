import unittest

from rapid_move_direction import classify_rapid_move_direction


class TestRapidMoveDirection(unittest.TestCase):
    def test_negative_one_minute_trigger_is_red_even_if_five_minute_is_positive(self):
        result = classify_rapid_move_direction("1분 변화", -1.70, -0.02, 1.11)
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["icon"], "🔴")
        self.assertEqual(result["label"], "하방 급변동")
        self.assertAlmostEqual(result["move_pct"], -1.70)

    def test_positive_one_minute_trigger_is_green(self):
        result = classify_rapid_move_direction("1분 변화", 1.70, 0.02, -1.11)
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["icon"], "🟢")
        self.assertEqual(result["label"], "상방 급변동")

    def test_three_minute_trigger_uses_three_minute_signed_move(self):
        result = classify_rapid_move_direction("3분 변화", 0.15, -2.60, 1.10)
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["basis"], "3분 변화 기준")
        self.assertAlmostEqual(result["move_pct"], -2.60)

    def test_range_trigger_uses_latest_meaningful_signed_move(self):
        result = classify_rapid_move_direction("1분 고저폭", -1.70, -0.02, 1.11)
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["basis"], "1분 변화 기준")

    def test_range_trigger_falls_back_to_three_minute_when_one_minute_is_flat(self):
        result = classify_rapid_move_direction("1분 고저폭", 0.01, -0.70, 1.10)
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["basis"], "3분 변화 기준")

    def test_unknown_direction_is_yellow_not_guessed(self):
        result = classify_rapid_move_direction("1분 고저폭", 0.01, -0.01, 0.01)
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["icon"], "🟡")
        self.assertIsNone(result["move_pct"])


if __name__ == "__main__":
    unittest.main()
