"""Tests for symmetric two-pivot Vertex Detection V2."""
import unittest

from vertex_detection import (
    STRATEGY_ID_V2,
    analyze_vertex_detection_v2,
    analyze_usa_vertex_detection_v2,
)

BASE_TS = 1_800_000_000


def bars(highs, lows):
    return [
        {
            "timestamp": BASE_TS + i * 60,
            "open": (float(high) + float(low)) / 2,
            "high": float(high),
            "low": float(low),
            "close": (float(high) + float(low)) / 2,
        }
        for i, (high, low) in enumerate(zip(highs, lows))
    ]


class VertexDetectionV2Tests(unittest.TestCase):
    def test_higher_highs_and_higher_lows_are_bullish(self):
        rows = bars(
            [10, 11, 15, 12, 10, 11, 16, 13, 11, 12],
            [9, 8, 7, 6, 8, 9, 10, 8, 7, 9],
        )
        result = analyze_vertex_detection_v2(rows, 12.0)
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["structure_pattern"], "HH_HL")
        self.assertEqual(result["high_change"], 1.0)
        self.assertEqual(result["low_change"], 1.0)
        self.assertFalse(result["entry_direction"])

    def test_lower_highs_and_lower_lows_are_bearish(self):
        rows = bars(
            [10, 11, 16, 12, 10, 11, 15, 13, 11, 12],
            [9, 8, 7, 6, 8, 9, 10, 6, 5, 9],
        )
        result = analyze_vertex_detection_v2(rows, 12.0)
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["structure_pattern"], "LH_LL")

    def test_mixed_high_low_structure_waits(self):
        rows = bars(
            [10, 11, 15, 12, 10, 11, 16, 13, 11, 12],
            [9, 8, 7, 6, 8, 9, 10, 6, 5, 9],
        )
        result = analyze_vertex_detection_v2(rows, 12.0)
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["structure_pattern"], "MIXED_STRUCTURE")
        self.assertFalse(result["entry_direction"])

    def test_requires_ten_bars_and_two_confirmed_pivots_of_each_type(self):
        rows = bars([10, 11, 15, 12, 10, 11, 16, 13, 11, 12],
                    [9, 8, 7, 6, 8, 9, 10, 8, 7, 9])
        self.assertEqual(analyze_vertex_detection_v2(rows[:9], 12)["direction"], "WAIT")
        flat = bars([10] * 10, [9] * 10)
        self.assertEqual(analyze_vertex_detection_v2(flat, 10)["direction"], "WAIT")

    def test_reversal_creates_opposite_direction_entry(self):
        rows = bars(
            [10, 11, 16, 12, 10, 11, 15, 13, 11, 12],
            [9, 8, 7, 6, 8, 9, 10, 6, 5, 9],
        )
        result = analyze_vertex_detection_v2(
            rows, 12, previous_direction="BULLISH",
            previous_pivot_high={"timestamp": BASE_TS, "index": 0, "price": 17},
            previous_pivot_low={"timestamp": BASE_TS, "index": 0, "price": 4},
            last_entry_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "BEARISH")

    def test_usa_adapter_maps_bullish_to_soxl_and_bearish_to_soxs(self):
        bullish = bars(
            [10, 11, 15, 12, 10, 11, 16, 13, 11, 12],
            [9, 8, 7, 6, 8, 9, 10, 8, 7, 9],
        )
        signal = analyze_usa_vertex_detection_v2(
            bullish, soxl_price=12, source_key="SOXL:test"
        )
        self.assertEqual(STRATEGY_ID_V2, "VERTEX_DETECTION_V2")
        self.assertEqual(signal["market_direction"], "BULLISH")
        self.assertEqual(signal["trade_signal"]["strategy_id"], STRATEGY_ID_V2)
        self.assertEqual(signal["trade_signal"]["entry"]["ticker"], "SOXL")


if __name__ == "__main__":
    unittest.main()
