import unittest

from trading_strategy import evaluate_strategy


class TestSoxlLlReboundBullish(unittest.TestCase):
    def _minute_bars(self):
        # Ten completed 3-minute candles. The second confirmed pivot low (7.5)
        # is lower than the first (8.0); the final close is >0.7% above 7.5.
        candles = [
            (10.0, 9.0, 9.5),
            (10.0, 8.0, 8.5),
            (10.0, 9.0, 9.5),
            (11.0, 9.5, 10.0),
            (12.0, 10.0, 11.0),
            (11.0, 8.5, 9.0),
            (10.0, 7.5, 8.0),
            (10.0, 8.2, 9.0),
            (10.0, 8.8, 9.2),
            (10.0, 7.7, 8.0),
        ]
        rows = []
        start = 1_800_000_000
        for index, (high, low, close) in enumerate(candles):
            bucket = start + index * 180
            for minute in range(3):
                rows.append({
                    "timestamp": bucket + minute * 60,
                    "open": close,
                    "high": high,
                    "low": low,
                    "close": close,
                    "volume": 1,
                })
        return rows, start + len(candles) * 180 + 1

    def test_confirmed_lower_low_rebound_emits_bullish(self):
        bars, now_ts = self._minute_bars()
        result = evaluate_strategy("USA", bars, [], {"now_ts": now_ts, "state": {}})
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertIn("확정 LL 저점 대비 +0.7% 반등", result["reason"])
        self.assertAlmostEqual(result["diagnostics"]["latest_confirmed_ll"], 7.5)
        self.assertAlmostEqual(result["diagnostics"]["ll_rebound_level"], 7.5525)

    def test_same_ll_rebound_does_not_repeat_after_signal(self):
        bars, now_ts = self._minute_bars()
        first = evaluate_strategy("USA", bars, [], {"now_ts": now_ts, "state": {}})
        second = evaluate_strategy("USA", bars, [], {"now_ts": now_ts, "state": first["state"]})
        self.assertTrue(first["signal_event"])
        self.assertFalse(second["signal_event"])


if __name__ == "__main__":
    unittest.main()
