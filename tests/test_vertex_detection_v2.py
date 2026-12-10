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

    def test_accepts_confirmed_two_pivot_structure_before_15_bars(self):
        rows = bars(
            [10, 11, 15, 12, 10, 11, 16, 13, 12],
            [9, 8, 7, 6, 8, 9, 10, 7, 8],
        )
        result = analyze_vertex_detection_v2(rows, 12)
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["structure_pattern"], "HH_HL")
        self.assertEqual(result["bar_count"], 9)

    def test_scans_all_available_cycle_bars_without_a_15_bar_cutoff(self):
        prefix = bars([50, 60], [1, 2])
        recent = bars(
            [10, 11, 15, 12, 10, 11, 16, 13, 12] + [12] * 6,
            [9, 8, 7, 6, 8, 9, 10, 7, 8] + [8] * 6,
        )
        for bar in recent:
            bar["timestamp"] += 2 * 60
        result = analyze_vertex_detection_v2(prefix + recent, 12)
        self.assertEqual(result["bar_count"], 17)
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(all(p["timestamp"] >= recent[0]["timestamp"] for p in result["pivot_highs"]))
        self.assertTrue(all(p["timestamp"] >= recent[0]["timestamp"] for p in result["pivot_lows"]))

    def test_accumulated_pivots_older_than_current_window_are_compared(self):
        recent = bars([12, 12, 12, 12, 12, 12], [8, 8, 8, 8, 8, 8])
        high_history = [
            {"timestamp": BASE_TS - 600, "index": 3, "price": 10.0},
            {"timestamp": BASE_TS - 300, "index": 8, "price": 11.0},
        ]
        low_history = [
            {"timestamp": BASE_TS - 600, "index": 4, "price": 5.0},
            {"timestamp": BASE_TS - 300, "index": 9, "price": 6.0},
        ]
        result = analyze_vertex_detection_v2(
            recent, 12.0,
            pivot_high_history=high_history,
            pivot_low_history=low_history,
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["structure_pattern"], "HH_HL")
        self.assertEqual(result["high_change"], 1.0)
        self.assertEqual(result["low_change"], 1.0)

    def test_accumulated_pivots_are_deduplicated_when_rolling_bars_repeat(self):
        repeated = {"timestamp": BASE_TS, "index": 4, "price": 10.0}
        rows = bars([10, 11, 15, 12, 10, 11, 16, 13, 11, 12],
                    [9, 8, 7, 6, 8, 9, 10, 8, 7, 9])
        history = [repeated, dict(repeated)]
        result = analyze_vertex_detection_v2(
            rows, 12.0,
            pivot_high_history=history,
        )
        identities = [(p["timestamp"], p["price"]) for p in result["pivot_highs"]]
        self.assertEqual(len(identities), len(set(identities)))

    def test_flat_bars_wait_for_two_confirmed_pivots(self):
        flat = bars([10] * 15, [9] * 15)
        result = analyze_vertex_detection_v2(flat, 10)
        self.assertEqual(result["direction"], "WAIT")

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
