"""Regression tests for SOXL Vertex Detection V3 (1m, left 4 incl. candidate + right 3)."""
import unittest

from vertex_detection import (
    STRATEGY_ID_V3,
    analyze_vertex_detection_v3,
    analyze_usa_vertex_detection_v3,
    confirmed_inverse_pivot_highs,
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
    def test_inverse_pivot_requires_three_completed_right_bars(self):
        rows = make_bars(
            [9.8, 10.2, 11.0, 12.0, 11.8, 11.5, 11.4],
            [9.3, 9.7, 10.5, 11.5, 11.3, 11.0, 10.9],
            [9.7, 10.0, 10.8, 11.9, 11.75, 11.45, 11.85],
        )
        # Candidate is the fourth candle: 3 candles before it and itself.
        # The pivot is not confirmed after only two right-side candles.
        self.assertEqual(confirmed_inverse_pivot_highs(rows[:6], left_bars=3, right_bars=3), [])
        pivots = confirmed_inverse_pivot_highs(rows, left_bars=3, right_bars=3)
        self.assertEqual(len(pivots), 1)
        self.assertEqual(pivots[0]["index"], 3)
        self.assertEqual(pivots[0]["price"], 12.0)

    def test_v3_waits_when_only_six_completed_bars_are_available(self):
        rows = make_bars([9.8, 10.2, 11.0, 12.0, 11.8, 11.5])
        result = analyze_vertex_detection_v3(rows, 11.5)
        self.assertEqual(result["direction"], "WAIT")
        self.assertIn("6/7", result["reason"])
        self.assertEqual(result["timeframe"], "1M_4L_3R")

    def test_higher_confirmed_inverse_pivot_establishes_bullish(self):
        rows = make_bars([99.5] * 7, closes=[99.4] * 7)
        history = [
            pivot(BASE_TS - 600, 10, 100.0),
            pivot(BASE_TS - 300, 15, 101.0),
        ]
        result = analyze_vertex_detection_v3(
            rows, 101.2, pivot_high_history=history
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["structure_pattern"], "HIGHER_INVERSE_PIVOT")
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["latest_pivot_high"]["price"], 101.0)

    def test_lower_inverse_pivot_alone_does_not_flip_bullish_to_bearish(self):
        rows = make_bars([100.5] * 7, closes=[100.2] * 7)
        history = [
            pivot(BASE_TS - 600, 10, 100.0),
            pivot(BASE_TS - 300, 15, 99.0),
        ]
        result = analyze_vertex_detection_v3(
            rows,
            100.2,
            previous_direction="BULLISH",
            previous_pivot_high=history[0],
            pivot_high_history=history,
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["trigger_type"], "LOWER_INVERSE_PIVOT_OBSERVATION")
        self.assertEqual(result["entry_direction"], "")

    def test_one_completed_close_below_inverse_pivot_does_not_confirm_bearish(self):
        rows = make_bars([100.5] * 7, lows=[100.0] * 6 + [98.0],
                         closes=[100.2] * 6 + [99.9])
        previous = pivot(BASE_TS - 60, 20, 100.0)
        result = analyze_vertex_detection_v3(
            rows,
            99.9,
            previous_direction="BULLISH",
            previous_pivot_high=previous,
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["direction_changed"])
        self.assertFalse(result["breakout_confirmed"])
        self.assertNotEqual(result["trigger_type"], "INVERSE_PIVOT_CLOSE_BREAKDOWN")
        self.assertEqual(result["entry_direction"], "")

    def test_wick_below_inverse_pivot_does_not_confirm_bearish(self):
        rows = make_bars([100.5] * 7, lows=[100.0] * 6 + [98.0],
                         closes=[100.2] * 7)
        result = analyze_vertex_detection_v3(
            rows,
            100.2,
            previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS - 60, 20, 100.0),
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["direction_changed"])
        self.assertFalse(result["breakout_confirmed"])

    def test_higher_inverse_pivot_reverses_bearish_to_bullish(self):
        rows = make_bars([99.0] * 7, closes=[98.9] * 7)
        previous = pivot(BASE_TS - 600, 10, 100.0)
        latest = pivot(BASE_TS - 300, 15, 101.0)
        result = analyze_vertex_detection_v3(
            rows,
            101.2,
            previous_direction="BEARISH",
            previous_pivot_high=previous,
            pivot_high_history=[previous, latest],
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "BULLISH")

    def test_usa_adapter_maps_v3_bullish_to_soxl_and_bearish_to_soxs(self):
        rows = make_bars([100.5] * 7, lows=[100.0] * 6 + [98.0],
                         closes=[100.2] * 6 + [99.9])
        bearish = analyze_usa_vertex_detection_v3(
            rows,
            soxl_price=99.9,
            source_key="SOXL:V3:test",
            previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS - 60, 20, 100.0),
        )
        self.assertEqual(STRATEGY_ID_V3, "VERTEX_DETECTION_V3")
        self.assertEqual(bearish["trade_signal"]["strategy_id"], STRATEGY_ID_V3)
        self.assertEqual(bearish["trade_signal"]["entry"]["ticker"], "SOXS")
        self.assertEqual(bearish["trade_signal"]["entry"]["direction"], "BEARISH")


    def test_five_consecutive_declines_after_standard_pivot_confirm_bearish(self):
        highs = [10, 11, 12, 13, 12, 11, 10, 9, 8]
        lows = [9, 10, 11, 12, 11, 10, 9, 8, 7]
        closes = [9.5, 10.5, 11.5, 12.5, 11.5, 10.5, 9.5, 8.5, 7.5]
        result = analyze_vertex_detection_v3(
            make_bars(highs, lows, closes),
            7.5,
            previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS - 60, 20, 100.0),
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["direction_changed"])
        self.assertTrue(result["breakout_confirmed"])
        self.assertEqual(result["trigger_type"], "STANDARD_PIVOT_5_BAR_DECLINE")
        self.assertEqual(result["standard_pivot_high"]["index"], 3)
        self.assertEqual(result["bearish_declining_bar_count"], 5)
        self.assertEqual(result["entry_direction"], "BEARISH")

    def test_four_consecutive_declines_after_standard_pivot_do_not_confirm_bearish(self):
        highs = [10, 11, 12, 13, 12, 11, 10, 9]
        lows = [9, 10, 11, 12, 11, 10, 9, 8]
        closes = [9.5, 10.5, 11.5, 12.5, 11.5, 10.5, 9.5, 8.5]
        result = analyze_vertex_detection_v3(
            make_bars(highs, lows, closes),
            8.5,
            previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS - 60, 20, 100.0),
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["bearish_declining_bar_count"], 4)

    def test_restart_with_exactly_five_declines_bootstraps_bearish_after_six_bars(self):
        closes = [20, 19, 18, 17, 16, 15]
        result = analyze_vertex_detection_v3(
            make_bars(closes, [value - 0.5 for value in closes], closes),
            15,
            previous_direction="",
            previous_pivot_high=None,
            pivot_high_history=[],
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["trigger_type"], "RESTART_5_BAR_DECLINE")
        self.assertEqual(result["bearish_declining_bar_count"], 5)
        self.assertEqual(result["entry_direction"], "BEARISH")

    def test_restart_with_five_consecutive_declines_bootstraps_bearish(self):
        closes = [20, 19, 18, 17, 16, 15, 14]
        result = analyze_vertex_detection_v3(
            make_bars(closes, [value - 0.5 for value in closes], closes),
            14,
            previous_direction="",
            previous_pivot_high=None,
            pivot_high_history=[],
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["bootstrap"])
        self.assertTrue(result["direction_changed"])
        self.assertEqual(result["trigger_type"], "RESTART_5_BAR_DECLINE")
        self.assertEqual(result["bearish_declining_bar_count"], 6)
        self.assertEqual(result["entry_direction"], "BEARISH")

    def test_restart_decline_counter_resets_after_an_up_close(self):
        closes = [20, 19, 18, 17, 18, 17, 16, 15]
        result = analyze_vertex_detection_v3(
            make_bars(closes, [value - 0.5 for value in closes], closes),
            15,
            previous_direction="",
            previous_pivot_high=None,
            pivot_high_history=[],
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["bearish_declining_bar_count"], 3)
        self.assertEqual(result["entry_direction"], "")

    def test_same_bearish_direction_does_not_repeat_five_bar_entry(self):
        closes = [20, 19, 18, 17, 16, 15, 14]
        result = analyze_vertex_detection_v3(
            make_bars(closes, [value - 0.5 for value in closes], closes),
            14,
            previous_direction="BEARISH",
            previous_pivot_high=None,
            last_entry_direction="BEARISH",
            pivot_high_history=[],
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "")

    def test_v3_uses_standard_pivot_high_only_for_five_bar_bearish_confirmation(self):
        source = __import__("pathlib").Path(__file__).resolve().parents[1] / "vertex_detection.py"
        code = source.read_text(encoding="utf-8")
        start = code.index("def analyze_vertex_detection_v3(")
        end = code.index("\\ndef analyze_usa_vertex_detection_v3(", start)
        v3 = code[start:end]
        self.assertIn("confirmed_pivot_highs(", v3)
        self.assertIn("V3_BEARISH_CONFIRMATION_BARS = 5", code)
        self.assertNotIn("confirmed_pivot_lows(", v3)
        self.assertNotIn("pivot_low_history", v3)
        self.assertNotIn("ATR", v3)

    def test_v3_has_no_pivot_low_or_atr_exit_dependency(self):
        result = analyze_vertex_detection_v3(
            make_bars([100.5] * 7, closes=[100.2] * 7),
            100.2,
            previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS - 60, 20, 100.0),
        )
        self.assertNotIn("pivot_lows", result)
        self.assertNotIn("latest_pivot_low", result)
        self.assertNotIn("pivot_early_exit_triggered", result)

if __name__ == "__main__":
    unittest.main()
