import unittest

from usa_rapid_move import evaluate_usa_rapid_move


def make_bars(closes, *, start_ts=1_800_000_000):
    return [
        {
            "timestamp": start_ts + index * 60,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1000,
        }
        for index, close in enumerate(closes)
    ]


class UsaRapidMoveTests(unittest.TestCase):
    def test_flat_market_is_normal(self):
        result = evaluate_usa_rapid_move(make_bars([100.0] * 10))
        self.assertTrue(result["ready"])
        self.assertEqual(result["category"], "NORMAL")
        self.assertFalse(result["confirmed"])

    def test_one_minute_down_threshold_is_one_percent(self):
        result = evaluate_usa_rapid_move(make_bars([100.0] * 24 + [99.0]))
        self.assertEqual(result["category"], "RAPID_DOWN")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["horizon_minutes"], 1)
        self.assertEqual(result["threshold_pct"], 1.00)

    def test_one_minute_up_threshold_is_one_percent(self):
        result = evaluate_usa_rapid_move(make_bars([100.0] * 24 + [101.0]))
        self.assertEqual(result["category"], "RAPID_UP")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["horizon_minutes"], 1)
        self.assertEqual(result["threshold_pct"], 1.00)

    def test_two_minute_down_threshold_is_one_point_two_five_percent(self):
        closes = [100.0] * 24 + [100.0, 99.5, 98.75]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "RAPID_DOWN")
        self.assertEqual(result["horizon_minutes"], 2)
        self.assertEqual(result["threshold_pct"], 1.25)
        self.assertAlmostEqual(result["change_2m_pct"], -1.25, places=4)

    def test_two_minute_up_threshold_is_one_point_two_five_percent(self):
        closes = [100.0] * 24 + [100.0, 100.5, 101.25]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "RAPID_UP")
        self.assertEqual(result["horizon_minutes"], 2)
        self.assertEqual(result["threshold_pct"], 1.25)
        self.assertAlmostEqual(result["change_2m_pct"], 1.25, places=4)

    def test_three_minute_down_threshold_is_one_point_five_percent(self):
        closes = [100.0] * 24 + [100.0, 99.5, 99.0, 98.5]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "RAPID_DOWN")
        self.assertEqual(result["horizon_minutes"], 3)
        self.assertEqual(result["threshold_pct"], 1.50)
        self.assertAlmostEqual(result["change_3m_pct"], -1.50, places=4)

    def test_three_minute_up_threshold_is_one_point_five_percent(self):
        closes = [100.0] * 24 + [100.0, 100.5, 101.0, 101.5]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "RAPID_UP")
        self.assertEqual(result["horizon_minutes"], 3)
        self.assertEqual(result["threshold_pct"], 1.50)
        self.assertAlmostEqual(result["change_3m_pct"], 1.50, places=4)

    def test_five_minute_move_alone_does_not_trigger(self):
        closes = [100.0] * 24 + [100.0, 99.8, 99.6, 99.4, 99.2, 98.4]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "NORMAL")
        self.assertFalse(result["confirmed"])
        self.assertIsNone(result["horizon_minutes"])

    def test_missing_or_repeated_minute_blocks_classification(self):
        bars = make_bars([100.0] * 24 + [100.0, 99.7, 99.3, 98.5])
        bars[-2]["timestamp"] += 180
        result = evaluate_usa_rapid_move(bars)
        self.assertFalse(result["ready"])
        self.assertEqual(result["category"], "DATA_WAIT")

    def test_stale_completed_bars_block_classification(self):
        bars = make_bars([100.0] * 24 + [100.0, 99.7, 99.3, 98.5])
        now_ts = bars[-1]["timestamp"] + 241
        result = evaluate_usa_rapid_move(bars, now_ts=now_ts)
        self.assertFalse(result["ready"])
        self.assertEqual(result["category"], "DATA_WAIT")


    def test_soxx_symbol_uses_the_same_rapid_up_thresholds(self):
        closes = [100.0] * 24 + [100.0, 101.0]
        result = evaluate_usa_rapid_move(make_bars(closes), symbol="SOXX")
        self.assertEqual(result["symbol"], "SOXX")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["category"], "RAPID_UP")
        self.assertEqual(result["horizon_minutes"], 1)
        self.assertIn("SOXX", result["reason"])

    def test_soxx_symbol_uses_the_same_rapid_down_thresholds(self):
        closes = [100.0] * 24 + [100.0, 99.0]
        result = evaluate_usa_rapid_move(make_bars(closes), symbol="SOXX")
        self.assertEqual(result["symbol"], "SOXX")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["category"], "RAPID_DOWN")
        self.assertEqual(result["horizon_minutes"], 1)
        self.assertIn("SOXX", result["reason"])

    def test_forming_one_minute_bar_is_excluded_from_shock_detection(self):
        bars = make_bars([100.0, 100.0, 100.0, 101.0], start_ts=1_800_000_000)
        result = evaluate_usa_rapid_move(
            bars, now_ts=bars[-1]["timestamp"] + 59, symbol="SOXX"
        )
        self.assertFalse(result["ready"])
        self.assertFalse(result["confirmed"])
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["category"], "DATA_WAIT")

    def test_simultaneous_opposite_shocks_wait_for_direction(self):
        closes = [100.0] * 24 + [100.0, 98.0, 97.0, 98.1]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "MIXED")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["confirmed"])


if __name__ == "__main__":
    unittest.main()
