import unittest

from rapid_move_direction import classify_rapid_move_direction
from vertex_detection import detect_rapid_move


def close_bars(values, start=1_800_000_000):
    return [
        {
            "timestamp": float(start + index * 60),
            "open": float(value),
            "high": float(value),
            "low": float(value),
            "close": float(value),
        }
        for index, value in enumerate(values)
    ]


class TestRapidMoveDirection(unittest.TestCase):
    def test_negative_one_minute_trigger_is_red_even_if_longer_window_is_positive(self):
        result = classify_rapid_move_direction(
            "1분 변화", -1.70, -0.02, 1.11, move_2m_pct=-0.9
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["icon"], "🔴")
        self.assertEqual(result["label"], "하방 급변동")
        self.assertAlmostEqual(result["move_pct"], -1.70)

    def test_positive_one_minute_trigger_is_green(self):
        result = classify_rapid_move_direction(
            "1분 변화", 1.70, 0.02, -1.11, move_2m_pct=0.8
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["icon"], "🟢")
        self.assertEqual(result["label"], "상방 급변동")

    def test_two_minute_trigger_uses_two_minute_signed_move(self):
        result = classify_rapid_move_direction(
            "2분 변화", 0.10, 0.25, -0.20, move_2m_pct=-1.31
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["basis"], "2분 변화 기준")
        self.assertAlmostEqual(result["move_pct"], -1.31)

    def test_three_minute_trigger_uses_three_minute_signed_move(self):
        result = classify_rapid_move_direction(
            "3분 변화", 0.15, -1.60, 1.10, move_2m_pct=-0.8
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["basis"], "3분 변화 기준")
        self.assertAlmostEqual(result["move_pct"], -1.60)

    def test_latest_qualifying_short_window_wins_when_windows_disagree(self):
        # A final 1m up-impulse wins over a negative 2m/3m background move.
        result = classify_rapid_move_direction(
            "1분 변화", 1.10, -1.30, -1.70, move_2m_pct=-0.40
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertAlmostEqual(result["move_pct"], 1.10)

    def test_legacy_range_trigger_falls_back_to_latest_meaningful_signed_move(self):
        result = classify_rapid_move_direction(
            "1분 고저폭", -1.70, -0.02, 1.11
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["basis"], "1분 변화 기준")

    def test_unknown_direction_is_yellow_not_guessed(self):
        result = classify_rapid_move_direction(
            "1분 고저폭", 0.01, -0.01, 0.01
        )
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["icon"], "🟡")
        self.assertIsNone(result["move_pct"])

    def test_one_minute_threshold_is_exactly_one_percent(self):
        result = detect_rapid_move(
            close_bars([100.0, 101.0]),
            threshold_1m_pct=1.0,
            threshold_2m_pct=1.25,
            threshold_3m_pct=1.5,
        )
        self.assertTrue(result["detected"])
        self.assertEqual(result["trigger_period"], "1분 변화")
        self.assertAlmostEqual(result["move_pct"], 1.0)

    def test_two_minute_threshold_is_exactly_one_point_two_five_percent(self):
        result = detect_rapid_move(
            close_bars([100.0, 100.4, 101.25]),
            threshold_1m_pct=1.0,
            threshold_2m_pct=1.25,
            threshold_3m_pct=1.5,
        )
        self.assertTrue(result["detected"])
        self.assertEqual(result["trigger_period"], "2분 변화")
        self.assertAlmostEqual(result["move_pct"], 1.25)

    def test_three_minute_threshold_is_exactly_one_point_five_percent(self):
        result = detect_rapid_move(
            close_bars([100.0, 100.4, 100.6, 101.5]),
            threshold_1m_pct=1.0,
            threshold_2m_pct=1.25,
            threshold_3m_pct=1.5,
        )
        self.assertTrue(result["detected"])
        self.assertEqual(result["trigger_period"], "3분 변화")
        self.assertAlmostEqual(result["move_pct"], 1.5)

    def test_missing_minute_does_not_count_as_a_shorter_window(self):
        rows = close_bars([100.0, 100.2, 100.8, 101.2])
        rows[-2]["timestamp"] += 60.0
        result = detect_rapid_move(
            rows,
            threshold_1m_pct=1.0,
            threshold_2m_pct=1.25,
            threshold_3m_pct=1.5,
        )
        self.assertFalse(result["detected"])

    def test_direction_follows_the_final_sharp_candle_in_an_alternating_sequence(self):
        # DOWN -> UP -> DOWN -> final UP. The final completed 1m impulse is decisive.
        result = detect_rapid_move(
            close_bars([100.0, 98.7, 100.8, 99.7, 100.8]),
            threshold_1m_pct=1.0,
            threshold_2m_pct=1.25,
            threshold_3m_pct=1.5,
        )
        self.assertTrue(result["detected"])
        self.assertEqual(result["trigger_period"], "1분 변화")
        self.assertEqual(result["direction"], "BULLISH")

    def test_no_four_minute_threshold_is_applied(self):
        # Four-minute rise is >1.5%, but every trailing window up to 3m is below its limit.
        result = detect_rapid_move(
            close_bars([30.20, 30.35, 30.50, 30.60, 30.70]),
            threshold_1m_pct=1.0,
            threshold_2m_pct=1.25,
            threshold_3m_pct=1.5,
        )
        self.assertFalse(result["detected"])
        self.assertEqual(result["trigger_period"], "")


if __name__ == "__main__":
    unittest.main()
