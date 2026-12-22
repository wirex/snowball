import unittest

from trading_strategy import (
    BEARISH_DRAWDOWN_PCT,
    BULLISH_BREAKOUT_PCT,
    _aggregate_completed_3m,
    _latest_confirmed_pivot_high,
    evaluate_strategy,
)


def make_minute_rows(three_minute_closes, start=1800000000):
    rows = []
    for index, close in enumerate(three_minute_closes):
        peak = close + (0.0 if index == 2 else 0.01)
        for minute in range(3):
            rows.append({
                "timestamp": start + index * 180 + minute * 60,
                "open": close,
                "high": peak,
                "low": close - 0.01,
                "close": close,
                "volume": 1,
            })
    return rows


class PivotBreakoutTests(unittest.TestCase):
    def test_aggregates_only_complete_three_minute_groups(self):
        start = 1800000000
        rows = [
            {"timestamp": start + i * 60, "open": 10 + i / 10,
             "high": 10.02 + i / 10, "low": 9.98 + i / 10,
             "close": 10 + i / 10, "volume": 100}
            for i in range(6)
        ]
        bars = _aggregate_completed_3m(rows, start + 360)
        self.assertEqual(len(bars), 2)
        self.assertAlmostEqual(bars[0]["close"], 10.2)
        self.assertAlmostEqual(bars[0]["high"], 10.22)

    def test_five_bar_pivot_requires_two_completed_right_bars(self):
        bars = [
            {"timestamp": i * 180, "high": high, "low": low, "close": high}
            for i, (high, low) in enumerate([
                (10.0, 9.9), (10.1, 9.95), (10.8, 10.0),
                (10.2, 10.0), (10.1, 9.9), (10.0, 9.8),
            ])
        ]
        pivot = _latest_confirmed_pivot_high(bars)
        self.assertEqual(pivot["high"], 10.8)

    def test_bearish_uses_point_seven_percent_below_left_pivot_without_new_lower_high(self):
        prices = [99.0, 99.4, 100.0, 99.8, 99.6, 99.1, 99.0]
        rows = make_minute_rows(prices)
        result = evaluate_strategy("USA", rows, [], {"now_ts": 1800000000 + len(prices) * 180})
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["signal_event"])
        self.assertEqual(result["diagnostics"]["trend"], "WAIT")
        self.assertAlmostEqual(
            result["diagnostics"]["bearish_level"],
            100 * (1 - BEARISH_DRAWDOWN_PCT),
        )

    def test_bullish_uses_left_pivot_plus_point_four_percent_without_new_pivot(self):
        prices = [99.0, 99.4, 100.0, 99.8, 99.6, 100.6]
        rows = make_minute_rows(prices)
        result = evaluate_strategy("USA", rows, [], {"now_ts": 1800000000 + len(prices) * 180})
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["trend"], "WAIT")
        self.assertAlmostEqual(
            result["diagnostics"]["bullish_level"],
            100 * (1 + BULLISH_BREAKOUT_PCT),
        )

    def test_same_direction_does_not_emit_duplicate_entry(self):
        rows = make_minute_rows([99.0, 99.4, 100.0, 99.8, 99.6, 99.1, 99.0])
        context = {"now_ts": 1800000000 + 7 * 180, "state": {}}
        first = evaluate_strategy("USA", rows, [], context)
        context["state"] = first["state"]
        second = evaluate_strategy("USA", rows, [], context)
        self.assertTrue(first["signal_event"])
        self.assertFalse(second["signal_event"])


if __name__ == "__main__":
    unittest.main()
