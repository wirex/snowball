"""Regression tests for paired inverse-high / standard-low USA Vertex V3."""
import unittest

from vertex_detection import (
    STRATEGY_ID_V3,
    analyze_vertex_detection_v3,
    analyze_usa_vertex_detection_v3,
    V3_MIN_DIRECTION_CHANGE_PCT,
    confirmed_inverse_pivot_highs,
    confirmed_pivot_lows,
    confirmed_zigzag_pivot_lows,
)

BASE_TS = 1_800_000_000


def make_bars(highs, lows=None, closes=None):
    lows = lows if lows is not None else [float(value) - 0.5 for value in highs]
    closes = closes if closes is not None else [
        (float(high) + float(low)) / 2 for high, low in zip(highs, lows)
    ]
    return [
        {
            "timestamp": BASE_TS + index * 60,
            "open": float(close),
            "high": float(high),
            "low": float(low),
            "close": float(close),
        }
        for index, (high, low, close) in enumerate(zip(highs, lows, closes))
    ]


def pivot(timestamp, index, price):
    return {"timestamp": timestamp, "index": index, "price": float(price)}


class VertexDetectionV3Tests(unittest.TestCase):
    def test_inverse_high_and_standard_low_wait_for_two_completed_right_bars(self):
        lows = [95, 94, 93, 92, 94, 96, 95]
        highs = [100, 101, 102, 103, 102, 101, 100]
        bars = make_bars(highs, lows, [99.5] * len(lows))
        self.assertEqual(
            confirmed_pivot_lows(bars[:5], left_bars=3, right_bars=2),
            [],
        )
        pivots = confirmed_pivot_lows(bars, left_bars=3, right_bars=2)
        self.assertEqual(len(pivots), 1)
        self.assertEqual(pivots[0]["index"], 3)
        self.assertEqual(pivots[0]["price"], 92.0)
        self.assertEqual(
            confirmed_inverse_pivot_highs(bars[:5], left_bars=3, right_bars=2),
            [],
        )

    def test_inverse_high_pivot_requires_two_right_bars_and_03_percent_reversal(self):
        highs = [95.0, 96.0, 97.0, 100.0, 99.8, 99.7, 99.6]
        lows = [94.0, 95.0, 96.0, 98.0, 98.0, 98.0, 98.0]
        closes = [95.0, 96.0, 97.0, 99.5, 99.3, 99.2, 99.6]
        bars = make_bars(highs, lows, closes)
        self.assertEqual(
            confirmed_inverse_pivot_highs(
                bars[:5], left_bars=3, right_bars=2, min_reversal_pct=0.30
            ),
            [],
        )
        pivots = confirmed_inverse_pivot_highs(
            bars[:6], left_bars=3, right_bars=2, min_reversal_pct=0.30
        )
        self.assertEqual(len(pivots), 1)
        self.assertEqual(pivots[0]["index"], 3)
        self.assertEqual(pivots[0]["price"], 100.0)

    def test_mirrored_low_pivot_requires_two_right_bars_and_03_percent_rebound(self):
        lows = [95.0, 94.0, 93.0, 92.0, 92.10, 92.15, 92.20]
        highs = [96.0, 95.0, 94.0, 93.0, 93.0, 93.0, 93.0]
        closes = [95.0, 94.0, 93.0, 92.50, 92.15, 92.30, 92.30]
        bars = make_bars(highs, lows, closes)
        self.assertEqual(
            confirmed_zigzag_pivot_lows(
                bars[:5], left_bars=3, right_bars=2, min_reversal_pct=0.30
            ),
            [],
        )
        pivots = confirmed_zigzag_pivot_lows(
            bars[:6], left_bars=3, right_bars=2, min_reversal_pct=0.30
        )
        self.assertEqual(len(pivots), 1)
        self.assertEqual(pivots[0]["index"], 3)
        self.assertEqual(pivots[0]["price"], 92.0)

        insufficient_closes = list(closes)
        insufficient_closes[5] = 92.25
        insufficient_closes[6] = 92.25
        insufficient_rebound = make_bars(highs, lows, insufficient_closes)
        self.assertEqual(
            confirmed_zigzag_pivot_lows(
                insufficient_rebound,
                left_bars=3,
                right_bars=2,
                min_reversal_pct=0.30,
            ),
            [],
        )

    def test_mirrored_low_detector_rearms_only_after_a_three_tenths_percent_decline(self):
        lows = [
            95.0, 94.0, 93.0, 92.0, 92.1, 92.2, 92.3,
            92.8, 92.9, 93.0, 92.6, 92.65, 92.7, 92.9,
        ]
        highs = [value + 0.5 for value in lows]
        closes = [
            95.0, 94.0, 93.0, 92.0, 92.1, 92.2, 92.3,
            93.0, 93.1, 93.2, 92.6, 92.65, 92.7, 92.9,
        ]
        pivots = confirmed_zigzag_pivot_lows(
            make_bars(highs, lows, closes),
            left_bars=3,
            right_bars=3,
            min_reversal_pct=0.30,
        )
        self.assertEqual([item["index"] for item in pivots], [3, 10])
        self.assertEqual([item["price"] for item in pivots], [92.0, 92.6])

    def test_legacy_v3_helper_applies_market_reversal_threshold_to_inverse_highs(self):
        from unittest.mock import patch

        bars = make_bars(
            [99.0, 100.0, 101.0, 102.0, 101.0, 100.0],
            lows=[98.0, 97.0, 96.0, 95.0, 96.0, 97.0],
            closes=[98.5, 99.5, 100.5, 101.5, 100.5, 99.5],
        )
        with patch(
            "vertex_detection.confirmed_inverse_pivot_highs", return_value=[]
        ) as high_detector:
            result = analyze_vertex_detection_v3(
                bars, 99.5, previous_direction="BULLISH",
                min_reversal_pct=0.18, min_direction_change_pct=0.15,
            )
        self.assertEqual(result["timeframe"], "1M_4L_2R")
        self.assertAlmostEqual(result["minimum_direction_change_pct"], 0.15)
        self.assertEqual(
            high_detector.call_args.kwargs["min_reversal_pct"], 0.18
        )
        self.assertIn("6-bar pivots", result["diagnostic"])
        self.assertIn("right=2", result["diagnostic"])

    def test_v3_waits_when_only_five_completed_bars_are_available(self):
        bars = make_bars([99.8, 100.2, 101.0, 102.0, 101.8])
        result = analyze_vertex_detection_v3(bars, 101.5, previous_direction="BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertIn("5/6", result["reason"])
        self.assertEqual(result["timeframe"], "1M_4L_2R")

    def test_higher_confirmed_inverse_pivot_establishes_bullish(self):
        bars = make_bars([99.5] * 7, lows=[98.0] * 7, closes=[99.4] * 7)
        history = [
            pivot(BASE_TS - 600, 10, 100.0),
            pivot(BASE_TS - 300, 15, 101.0),
        ]
        result = analyze_vertex_detection_v3(bars, 101.2, pivot_high_history=history)
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["structure_pattern"], "HIGHER_INVERSE_PIVOT")
        self.assertTrue(result["bootstrap"])
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["latest_pivot_high"]["price"], 101.0)
        self.assertEqual(result["entry_direction"], "")

    def test_higher_inverse_pivot_reverses_bearish_to_bullish(self):
        bars = make_bars([99.0] * 7, lows=[98.0] * 7, closes=[98.9] * 7)
        previous = pivot(BASE_TS - 600, 10, 100.0)
        latest = pivot(BASE_TS - 300, 15, 101.0)
        result = analyze_vertex_detection_v3(
            bars,
            101.2,
            previous_direction="BEARISH",
            previous_pivot_high=previous,
            pivot_high_history=[previous, latest],
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "BULLISH")

    def test_lower_inverse_pivot_alone_does_not_flip_bullish_to_bearish(self):
        bars = make_bars([100.5] * 7, lows=[99.0] * 7, closes=[100.2] * 7)
        previous = pivot(BASE_TS - 600, 10, 100.0)
        latest = pivot(BASE_TS - 300, 15, 99.0)
        result = analyze_vertex_detection_v3(
            bars,
            100.2,
            previous_direction="BULLISH",
            previous_pivot_high=previous,
            pivot_high_history=[previous, latest],
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["trigger_type"], "LOWER_INVERSE_PIVOT_OBSERVATION")
        self.assertEqual(result["entry_direction"], "")

    def test_lower_standard_pivot_low_reverses_bullish_to_bearish(self):
        lows = [95, 94, 93, 92, 94, 96, 95, 94, 91, 93, 94, 95]
        bars = make_bars([100.0] * len(lows), lows, [99.5] * len(lows))
        previous_low = pivot(BASE_TS - 60, 99, 93.0)
        result = analyze_vertex_detection_v3(
            bars,
            99.5,
            previous_direction="BULLISH",
            previous_pivot_low=previous_low,
            pivot_low_history=[previous_low],
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["direction_changed"])
        self.assertEqual(result["trigger_type"], "LOWER_STANDARD_PIVOT_LOW")
        self.assertEqual(result["previous_pivot_low"]["price"], 93.0)
        self.assertEqual(result["latest_pivot_low"]["price"], 91.0)
        self.assertEqual(result["entry_direction"], "BEARISH")

    def test_higher_standard_pivot_low_does_not_reverse_bullish(self):
        lows = [95, 94, 93, 92, 94, 96, 95, 94, 93, 94, 95, 96]
        bars = make_bars([100.0] * len(lows), lows, [99.5] * len(lows))
        previous_low = pivot(BASE_TS - 60, 99, 91.0)
        result = analyze_vertex_detection_v3(
            bars,
            99.5,
            previous_direction="BULLISH",
            previous_pivot_low=previous_low,
            pivot_low_history=[previous_low],
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["direction_changed"])
        self.assertEqual(
            result["trigger_type"], "HIGHER_STANDARD_PIVOT_LOW_OBSERVATION"
        )
        self.assertEqual(result["latest_pivot_low"]["price"], 93.0)
        self.assertEqual(result["entry_direction"], "")

    def test_bootstrap_lower_standard_pivot_lows_set_bearish_without_replaying_order(self):
        lows = [95, 94, 93, 92, 94, 96, 95, 94, 91, 93, 94, 95]
        bars = make_bars([100.0] * len(lows), lows, [99.5] * len(lows))
        result = analyze_vertex_detection_v3(bars, 99.5)
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(
            result["trigger_type"], "BOOTSTRAP_LOWER_STANDARD_PIVOT_LOW"
        )
        self.assertTrue(result["bootstrap"])
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "")

    def test_usa_adapter_maps_standard_lower_low_reversal_to_soxs(self):
        lows = [95, 94, 93, 92, 94, 96, 95, 94, 91, 93, 94, 95]
        bars = make_bars([100.0] * len(lows), lows, [99.5] * len(lows))
        previous_low = pivot(BASE_TS - 60, 99, 93.0)
        signal = analyze_usa_vertex_detection_v3(
            bars,
            soxl_price=99.5,
            source_key="SOXL:V3:lower-standard-low",
            previous_direction="BULLISH",
            previous_pivot_low=previous_low,
            pivot_low_history=[previous_low],
        )
        self.assertEqual(STRATEGY_ID_V3, "VERTEX_DETECTION_V3")
        self.assertEqual(signal["market_direction"], "BEARISH")
        self.assertEqual(signal["trade_signal"]["entry"]["ticker"], "SOXS")
        self.assertEqual(signal["trade_signal"]["entry"]["direction"], "BEARISH")
        self.assertEqual(
            signal["trade_signal"]["entry"]["reason_code"],
            "VERTEX_V3_LOWER_STANDARD_PIVOT_LOW",
        )
        self.assertTrue(
            signal["trade_signal"]["exit_by_direction"]["BULLISH"]["triggered"]
        )
        self.assertEqual(
            signal["trade_signal"]["exit_by_direction"]["BULLISH"]["reason_code"],
            "VERTEX_V3_LOWER_STANDARD_PIVOT_LOW",
        )

    def test_small_lower_standard_pivot_change_does_not_reverse_bullish(self):
        bars = make_bars([100.0] * 7, lows=[40.0] * 7, closes=[99.5] * 7)
        previous = pivot(BASE_TS - 600, 10, 32.5100)
        latest = pivot(BASE_TS - 300, 15, 32.4930)
        result = analyze_vertex_detection_v3(
            bars,
            32.8050,
            previous_direction="BULLISH",
            previous_pivot_low=previous,
            pivot_low_history=[previous, latest],
        )
        self.assertAlmostEqual(V3_MIN_DIRECTION_CHANGE_PCT, 0.20)
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "")
        self.assertEqual(
            result["trigger_type"],
            "LOWER_STANDARD_PIVOT_LOW_BELOW_MIN_CHANGE",
        )
        self.assertAlmostEqual(result["low_change_pct"], -0.052292, places=5)

    def test_small_higher_inverse_pivot_change_does_not_reverse_bearish(self):
        bars = make_bars([90.0] * 7, lows=[80.0] * 7, closes=[85.0] * 7)
        previous = pivot(BASE_TS - 600, 10, 33.1000)
        latest = pivot(BASE_TS - 300, 15, 33.1400)
        result = analyze_vertex_detection_v3(
            bars,
            32.9986,
            previous_direction="BEARISH",
            previous_pivot_high=previous,
            pivot_high_history=[previous, latest],
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "")
        self.assertEqual(
            result["trigger_type"],
            "HIGHER_INVERSE_PIVOT_BELOW_MIN_CHANGE",
        )
        self.assertAlmostEqual(result["high_change_pct"], 0.120846, places=5)

    def test_pivot_change_at_minimum_threshold_is_accepted(self):
        bars = make_bars([90.0] * 7, lows=[80.0] * 7, closes=[85.0] * 7)
        previous = pivot(BASE_TS - 600, 10, 100.0)
        latest = pivot(BASE_TS - 300, 15, 100.3)
        result = analyze_vertex_detection_v3(
            bars,
            100.4,
            previous_direction="BEARISH",
            previous_pivot_high=previous,
            pivot_high_history=[previous, latest],
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "BULLISH")

    def test_v3_source_has_no_five_close_bearish_fallback(self):
        from pathlib import Path
        source = Path(__file__).resolve().parents[1] / "vertex_detection.py"
        code = source.read_text(encoding="utf-8")
        start = code.index("def analyze_vertex_detection_v3(")
        end = code.index("def analyze_usa_vertex_detection_v3(", start)
        v3 = code[start:end]
        self.assertIn("confirmed_pivot_lows(", v3)
        self.assertNotIn("V3_BEARISH_CONFIRMATION_BARS", code)
        self.assertNotIn("_consecutive_declining_close_streak", code)
        self.assertNotIn("STANDARD_PIVOT_5_BAR_DECLINE", code)
        self.assertNotIn("RESTART_5_BAR_DECLINE", code)


if __name__ == "__main__":
    unittest.main()
