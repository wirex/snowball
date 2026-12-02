"""Tests for timestamp-based analysis of sparse but real completed ETF candles."""
import unittest

from forecast_engine import analyze_completed_trend


class SparseCompletedTrendTests(unittest.TestCase):
    def test_sparse_native_five_minute_history_uses_elapsed_time_without_fabrication(self):
        base = 1_800_000_000.0
        bars = []
        for index in range(120):
            # Omit every fourth bucket's third candle to model a thinly traded ETF.
            if index % 4 == 2:
                continue
            close = 100.0 + index * 0.15
            bars.append({
                "timestamp": base + index * 300.0,
                "open": close - 0.05,
                "high": close + 0.25,
                "low": close - 0.25,
                "close": close,
                "volume": 100.0,
            })

        result = analyze_completed_trend(
            bars, input_interval_minutes=5
        )

        self.assertTrue(result["ready"], result)
        self.assertEqual(
            result["basis"], "COMMON_TIME_BASED_SPARSE_5M_STRUCTURE"
        )
        self.assertTrue(result["gaps_present"])
        self.assertLess(result["consecutive_five_minute_bars"], 10)
        self.assertEqual(result["five_minute_bars"], len(bars))
        self.assertEqual(result["bars_used"], len(bars))
        self.assertIn("15m", result["horizons_used"])
        self.assertTrue(result["horizon_returns_pct"])
        self.assertGreater(result["trend_score"], 0.0)
        self.assertEqual(result["trend_direction"], "BULLISH")

    def test_sparse_history_with_fewer_than_ten_real_bars_stays_wait(self):
        base = 1_800_000_000.0
        bars = [
            {
                "timestamp": base + index * 600.0,
                "open": 100.0 + index,
                "high": 101.0 + index,
                "low": 99.0 + index,
                "close": 100.5 + index,
                "volume": 10.0,
            }
            for index in range(9)
        ]

        result = analyze_completed_trend(
            bars, input_interval_minutes=5
        )

        self.assertFalse(result["ready"])
        self.assertEqual(result["trend_direction"], "WAIT")
        self.assertEqual(result["five_minute_bars"], 9)
        self.assertEqual(result["required_bars"], 10)

    def test_dense_native_five_minute_history_keeps_existing_scoring_path(self):
        base = 1_800_000_000.0
        bars = []
        for index in range(60):
            close = 100.0 + index * 0.10
            bars.append({
                "timestamp": base + index * 300.0,
                "open": close - 0.02,
                "high": close + 0.15,
                "low": close - 0.15,
                "close": close,
                "volume": 100.0,
            })

        result = analyze_completed_trend(
            bars, input_interval_minutes=5
        )

        self.assertTrue(result["ready"], result)
        self.assertEqual(
            result["basis"], "COMMON_MULTI_HORIZON_5M_OHLC_STRUCTURE"
        )
        self.assertEqual(result["five_minute_bars"], 60)


if __name__ == "__main__":
    unittest.main()
