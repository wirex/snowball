"""Regression tests for Vertex Detection V1 inverse-pivot-high direction rules."""
import unittest

from vertex_detection import (
    STRATEGY_ID,
    analyze_vertex_detection,
    analyze_usa_vertex_detection,
    confirmed_inverse_pivot_highs,
    confirmed_inverse_pivot_lows,
    confirmed_pivot_highs,
    format_daily_pivot_low_sequence,
)


BASE_TS = 1_800_000_000


def make_bars(highs, lows=None):
    """Build completed 1-minute OHLC rows; lows intentionally vary independently."""
    lows = lows or [value - 0.5 for value in highs]
    return [
        {
            "timestamp": BASE_TS + index * 60,
            "open": float(high) - 0.2,
            "high": float(high),
            "low": float(low),
            "close": float(high) - 0.1,
            "volume": 1000,
        }
        for index, (high, low) in enumerate(zip(highs, lows))
    ]


def pivot(timestamp, index, price):
    return {
        "timestamp": timestamp,
        "index": index,
        "price": float(price),
    }


class ConfirmedInversePivotDetectionTests(unittest.TestCase):
    def test_minor_highs_without_0_3_percent_close_reversal_are_ignored(self):
        bars = make_bars(
            [35.00, 35.10, 35.06, 35.08, 35.02, 35.20, 35.15, 35.00, 34.90],
        )
        for bar in bars:
            bar["close"] = bar["high"]
        pivots = confirmed_inverse_pivot_highs(bars)
        self.assertEqual([round(item["price"], 2) for item in pivots], [35.20])

    def test_reversal_percent_setting_controls_zigzag_sensitivity(self):
        bars = make_bars([98.0, 99.0, 100.0, 99.6, 99.4])
        for bar in bars:
            bar["close"] = bar["high"]

        fast = confirmed_inverse_pivot_highs(bars, min_reversal_pct=0.3)
        slower_before_confirmation = confirmed_inverse_pivot_highs(
            bars[:-1], min_reversal_pct=0.5
        )
        slower_after_confirmation = confirmed_inverse_pivot_highs(
            bars, min_reversal_pct=0.5
        )

        self.assertEqual(len(fast), 1)
        self.assertEqual(len(slower_before_confirmation), 0)
        self.assertEqual(len(slower_after_confirmation), 1)
        # The timestamp identifies the 100.00 high; the 0.5% threshold
        # changes confirmation timing rather than rewriting the pivot time.
        self.assertEqual(fast[0]["timestamp"], BASE_TS + 2 * 60)
        self.assertEqual(slower_after_confirmation[0]["timestamp"], BASE_TS + 2 * 60)

    def test_analysis_reports_configured_reversal_percent(self):
        bars = make_bars([1, 2, 5, 3, 1, 2, 6, 3, 1])
        result = analyze_vertex_detection(
            bars, 6.2, min_reversal_pct=0.5
        )
        self.assertEqual(result["min_reversal_pct"], 0.5)

    def test_descending_market_minor_bounces_do_not_create_multiple_vertices(self):
        bars = make_bars(
            [35.70, 35.40, 35.20, 35.28, 35.22, 35.30, 35.18, 35.24, 35.10, 35.16, 34.95],
        )
        for bar in bars:
            bar["close"] = bar["high"]
        pivots = confirmed_inverse_pivot_highs(bars)
        self.assertLessEqual(len(pivots), 1)

    def test_only_completed_right_side_bars_confirm_a_pivot_high(self):
        bars = make_bars([1, 2, 5])
        self.assertEqual(confirmed_inverse_pivot_highs(bars), [])
        bars.append(make_bars([2])[0] | {"timestamp": BASE_TS + 5 * 60})
        self.assertEqual(len(confirmed_inverse_pivot_highs(bars)), 1)
        self.assertEqual(confirmed_inverse_pivot_highs(bars)[0]["price"], 5.0)

    def test_breakout_signal_key_is_stable_across_completed_minutes(self):
        bars = make_bars(
            [35, 34, 33, 34, 35, 34, 33, 32, 31],
            [34, 33, 32, 33, 34, 33, 31, 30, 29],
        )
        bars[-2]["close"], bars[-1]["close"] = 31.0, 30.8
        kwargs = {
            "previous_direction": "BULLISH",
            "previous_pivot_high": pivot(BASE_TS + 2 * 60, 2, 35.0),
            "previous_pivot_low": pivot(BASE_TS + 4 * 60, 4, 34.0),
        }
        first = analyze_vertex_detection(bars, 31.5, **kwargs)
        next_bars = bars + [{
            "timestamp": BASE_TS + len(bars) * 60,
            "open": 30.7, "high": 31.0, "low": 30.0, "close": 30.5,
        }]
        second = analyze_vertex_detection(next_bars, 30.5, **kwargs)
        self.assertTrue(first["breakout_confirmed"])
        self.assertTrue(second["breakout_confirmed"])
        self.assertEqual(first["pivot_key"], second["pivot_key"])

    def test_rebound_candidate_uses_highest_wick_since_intervening_trough(self):
        bars = make_bars(
            [101.0, 103.0, 105.0, 104.8, 104.2, 104.9, 104.4, 104.2],
            [100.5, 102.5, 104.5, 104.3, 103.8, 104.0, 104.1, 103.9],
        )
        closes = [100.9, 102.9, 104.9, 104.6, 104.0, 104.2, 104.32, 104.5]
        for bar, close in zip(bars, closes):
            bar["close"] = close
        pivots = confirmed_inverse_pivot_highs(bars)
        self.assertGreaterEqual(len(pivots), 2)
        self.assertEqual(pivots[1]["timestamp"], BASE_TS + 5 * 60)
        self.assertAlmostEqual(pivots[1]["price"], 104.9)

    def test_pivot_high_detection_does_not_use_low_pivots(self):
        highs = [1, 2, 5, 3, 1, 2, 6, 3, 1]
        bars_a = make_bars(highs, [0, 0, 0, 0, 0, 0, 0, 0, 0])
        bars_b = make_bars(highs, [8, 1, 7, 0, 9, 1, 8, 0, 9])
        self.assertEqual(
            confirmed_inverse_pivot_highs(bars_a),
            confirmed_inverse_pivot_highs(bars_b),
        )


class StandardPivotEarlyExitTests(unittest.TestCase):
    def test_standard_pivot_highs_detect_confirmed_swing_highs(self):
        bars = make_bars([10, 11, 12, 11, 10, 11, 13, 11, 10])
        self.assertEqual([item["price"] for item in confirmed_pivot_highs(bars)], [12.0, 13.0])

    def test_bullish_standard_pivot_break_triggers_sell_without_direction_flip(self):
        highs = [12, 11, 10, 11, 12, 11, 10, 11, 12, 11, 10, 11, 12, 11, 10, 11, 12, 11, 9, 8]
        lows =  [10,  9,  8,  9, 10,  9,  8,  9, 10,  9,  8,  9, 10,  9,  8,  9, 10,  9, 7, 6]
        bars = make_bars(highs, lows)
        for bar in bars:
            bar["close"] = bar["low"] + 0.4
        bars[-2]["close"], bars[-1]["close"] = 8.5, 7.5
        result = analyze_usa_vertex_detection(
            bars, soxl_price=7.5, previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS + 19 * 60, 19, 20.0),
            previous_pivot_low=pivot(BASE_TS + 19 * 60, 19, 7.0),
            last_entry_direction="BULLISH", source_key="SOXL:1800001140",
        )
        vertex = result["vertex"]
        self.assertTrue(vertex["pivot_early_exit_triggered"])
        self.assertEqual(result["market_direction"], "BULLISH")
        self.assertFalse(vertex["direction_changed"])
        exit_spec = result["trade_signal"]["exit_by_direction"]["BULLISH"]
        self.assertTrue(exit_spec["triggered"])
        self.assertEqual(exit_spec["reason_code"], "PIVOT_EARLY_EXIT")
        self.assertEqual(exit_spec["signal_direction"], "BULLISH")
        self.assertEqual(result["trade_signal"]["entry"]["direction"], "")

    def test_bearish_standard_pivot_break_triggers_soxs_exit(self):
        highs = [10, 11, 12, 11, 10, 11, 13, 11, 10, 11, 12, 11, 10, 11, 13, 11, 10, 11, 14, 15]
        lows =  [ 8,  9, 10,  9,  8,  9, 11,  9,  8,  9, 10,  9,  8,  9, 11,  9,  8,  9, 12, 13]
        bars = make_bars(highs, lows)
        for bar in bars:
            bar["close"] = bar["high"] - 0.4
        bars[-2]["close"], bars[-1]["close"] = 13.5, 14.5
        result = analyze_usa_vertex_detection(
            bars, soxl_price=14.5, previous_direction="BEARISH",
            previous_pivot_high=pivot(BASE_TS + 19 * 60, 19, 20.0),
            last_entry_direction="BEARISH", source_key="SOXL:1800001140",
        )
        vertex = result["vertex"]
        self.assertTrue(vertex["pivot_early_exit_triggered"])
        self.assertEqual(result["market_direction"], "BEARISH")
        exit_spec = result["trade_signal"]["exit_by_direction"]["BEARISH"]
        self.assertTrue(exit_spec["triggered"])
        self.assertEqual(exit_spec["reason_code"], "PIVOT_EARLY_EXIT")
        self.assertEqual(exit_spec["signal_direction"], "BEARISH")

    def test_intrabar_wick_does_not_trigger_regular_pivot_exit(self):
        highs = [12, 11, 10, 11, 12, 11, 10, 11, 12, 11, 10, 11, 12, 11, 10, 11, 12, 11, 9, 8]
        lows =  [10,  9,  8,  9, 10,  9,  8,  9, 10,  9,  8,  9, 10,  9,  8,  9, 10,  9, 7, 6]
        bars = make_bars(highs, lows)
        for bar in bars:
            bar["close"] = bar["low"] + 0.8
        bars[-1]["low"], bars[-1]["close"] = 6.0, 8.8
        result = analyze_vertex_detection(
            bars, 8.8, previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS + 19 * 60, 19, 20.0),
            previous_pivot_low=pivot(BASE_TS + 19 * 60, 19, 7.0),
            last_entry_direction="BULLISH",
        )
        self.assertFalse(result["pivot_early_exit_triggered"])


class VertexDirectionComparisonTests(unittest.TestCase):
    def test_higher_new_inverse_pivot_high_does_not_reverse_bearish(self):
        bars = make_bars([1, 2, 5, 3, 1, 2, 6, 3, 1])
        result = analyze_vertex_detection(
            bars,
            6.2,
            previous_direction="BEARISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 5),
            last_entry_direction="BEARISH",
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["new_vertex"])
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "")
        self.assertFalse(result["bullish_setup"])
        self.assertFalse(result["bearish_setup"])

    def test_lower_new_inverse_pivot_high_does_not_reverse_bullish(self):
        bars = make_bars([1, 2, 6, 3, 1, 2, 5, 3, 1])
        result = analyze_vertex_detection(
            bars,
            5.1,
            previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 6),
            last_entry_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["new_vertex"])
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "")
        self.assertFalse(result["bearish_setup"])
        self.assertFalse(result["bullish_setup"])

    def test_first_new_higher_vertex_after_bullish_bootstrap_creates_first_buy_candidate(self):
        bars = make_bars([1, 2, 5, 3, 1, 2, 6, 3, 1])
        result = analyze_vertex_detection(
            bars,
            6.2,
            previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 5),
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["new_vertex"])
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "BULLISH")
        self.assertTrue(result["bullish_setup"])
        self.assertFalse(result["bearish_setup"])

    def test_higher_vertex_after_bullish_entry_does_not_create_another_buy(self):
        bars = make_bars([1, 2, 5, 3, 1, 2, 6, 3, 1])
        result = analyze_vertex_detection(
            bars,
            6.2,
            previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 5),
            last_entry_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["new_vertex"])
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "")
        self.assertFalse(result["bullish_setup"])
        self.assertFalse(result["bearish_setup"])

    def test_equal_new_vertex_retains_previous_direction_without_buy(self):
        bars = make_bars([1, 2, 5, 3, 1, 2, 5, 3, 1])
        result = analyze_vertex_detection(
            bars,
            5.1,
            previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 5),
            last_entry_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["new_vertex"])
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "")

    def test_daily_pivot_low_sequence_uses_kst_date_and_compact_numbering(self):
        from datetime import datetime, timezone, timedelta

        kst = timezone(timedelta(hours=9))
        session_date = datetime.fromtimestamp(
            BASE_TS, tz=timezone.utc
        ).astimezone(kst).date().isoformat()
        pivots = [
            pivot(BASE_TS + index * 60, index, 10.0 - index * 0.1)
            for index in range(10)
        ]
        pivots.append(pivot(BASE_TS - 86400, 99, 9.0))
        self.assertEqual(
            format_daily_pivot_low_sequence(pivots, session_date),
            "P1 → P2 → P3 → … → P8 → P9 → P10",
        )

    def test_daily_pivot_low_sequence_returns_empty_without_same_day_lows(self):
        self.assertEqual(
            format_daily_pivot_low_sequence(
                [pivot(BASE_TS - 86400, 1, 10.0)],
                "2099-01-01",
            ),
            "",
        )

    def test_inverse_pivot_lows_are_detected(self):
        bars = make_bars(
            [5, 4, 3, 4, 5, 4, 2, 4, 5],
            [5, 4, 1, 3, 4, 3, 0.5, 3, 4],
        )
        self.assertEqual(
            [item["price"] for item in confirmed_inverse_pivot_lows(bars)],
            [1.0, 0.5],
        )

    def test_two_completed_closes_above_resistance_flip_bearish_to_bullish(self):
        bars = make_bars(
            [33, 34, 35, 34, 33, 34, 35, 36, 37],
            [32, 33, 34, 33, 32, 33, 34, 35, 36],
        )
        bars[-2]["close"], bars[-1]["close"] = 35.1, 35.4
        result = analyze_vertex_detection(
            bars, 35.4, previous_direction="BEARISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 35.0),
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["breakout_confirmed"])
        self.assertEqual(result["trigger_type"], "RESISTANCE_BREAKOUT")
        self.assertEqual(result["entry_direction"], "BULLISH")

    def test_one_close_above_resistance_does_not_flip_direction(self):
        bars = make_bars(
            [33, 34, 35, 34, 33, 34, 35, 36, 37],
            [32, 33, 34, 33, 32, 33, 34, 35, 36],
        )
        bars[-2]["close"], bars[-1]["close"] = 34.9, 35.4
        result = analyze_vertex_detection(
            bars, 35.4, previous_direction="BEARISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 35.0),
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["breakout_confirmed"])

    def test_two_completed_closes_below_support_flip_bullish_to_bearish(self):
        bars = make_bars(
            [35, 34, 33, 34, 35, 34, 33, 32, 31],
            [34, 33, 32, 33, 34, 33, 31, 30, 29],
        )
        bars[-2]["close"], bars[-1]["close"] = 31.0, 30.8
        result = analyze_vertex_detection(
            bars, 31.5, previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 35.0),
            previous_pivot_low=pivot(BASE_TS + 4 * 60, 4, 34.0),
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["breakout_confirmed"])
        self.assertEqual(result["trigger_type"], "SUPPORT_BREAKDOWN")
        self.assertEqual(result["entry_direction"], "BEARISH")

    def test_lower_vertex_cannot_reverse_bullish_without_two_close_support_break(self):
        bars = make_bars(
            [1, 2, 6, 3, 1, 2, 5, 3, 1],
            [0.8, 1.0, 2.0, 1.5, 0.9, 1.0, 1.5, 1.2, 1.0],
        )
        result = analyze_vertex_detection(
            bars, 5.0, previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 6),
            previous_pivot_low=pivot(BASE_TS + 4 * 60, 4, 0.9),
            last_entry_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["structure_pattern"], "LOWER_VERTEX")
        self.assertFalse(result["direction_changed"])
        self.assertFalse(result["breakout_confirmed"])
        self.assertEqual(result["entry_direction"], "")

    def test_higher_vertex_cannot_reverse_bearish_without_two_close_resistance_break(self):
        bars = make_bars(
            [1, 2, 5, 3, 1, 2, 6, 3, 1],
            [0.8, 1.0, 2.0, 1.5, 0.9, 1.0, 1.5, 1.2, 1.0],
        )
        result = analyze_vertex_detection(
            bars, 5.0, previous_direction="BEARISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 5),
            last_entry_direction="BEARISH",
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["structure_pattern"], "HIGHER_VERTEX")
        self.assertFalse(result["direction_changed"])
        self.assertFalse(result["breakout_confirmed"])
        self.assertEqual(result["entry_direction"], "")

    def test_no_new_vertex_keeps_the_previous_direction(self):
        bars = make_bars([1, 2, 5, 3, 2, 2, 1, 1, 0.9])
        result = analyze_vertex_detection(
            bars,
            3.9,
            previous_direction="BEARISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 5),
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["new_vertex"])
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "")

    def test_first_run_seeds_direction_without_replaying_trade(self):
        bars = make_bars([1, 2, 5, 3, 1, 2, 6, 3, 1])
        result = analyze_vertex_detection(bars, 6.2)
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["bootstrap"])
        self.assertFalse(result["new_vertex"])
        self.assertFalse(result["direction_changed"])
        self.assertEqual(result["entry_direction"], "")

    def test_first_run_with_one_vertex_waits_for_the_next_vertex(self):
        bars = make_bars([1, 2, 5, 3, 1, 2])
        result = analyze_vertex_detection(bars, 2.0)
        self.assertEqual(result["direction"], "WAIT")
        self.assertTrue(result["bootstrap"])
        self.assertFalse(result["direction_changed"])
        self.assertIsNotNone(result["latest_pivot_high"])

    def test_multiple_new_vertices_are_processed_one_at_a_time(self):
        bars = make_bars([
            1, 2, 5, 3, 1, 2, 6, 3, 1, 2, 4, 3, 1, 2
        ])
        first = analyze_vertex_detection(
            bars,
            6.1,
            previous_direction="BEARISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 5),
        )
        self.assertEqual(first["direction"], "BEARISH")
        self.assertEqual(first["latest_pivot_high"]["price"], 6.0)

        second = analyze_vertex_detection(
            bars,
            4.1,
            previous_direction="BEARISH",
            previous_pivot_high=first["latest_pivot_high"],
        )
        self.assertEqual(second["direction"], "BEARISH")
        self.assertEqual(second["latest_pivot_high"]["price"], 4.0)

    def test_usa_trade_signal_maps_bullish_to_soxl_and_bearish_to_soxs(self):
        bullish_bars = make_bars([1, 2, 5, 3, 1, 2, 6, 3, 1])
        bullish_bars[-2]["close"], bullish_bars[-1]["close"] = 5.2, 5.4
        bearish_bars = make_bars(
            [6, 5, 4, 5, 6, 5, 4, 3, 2],
            [5, 4, 3, 4, 5, 4, 2, 1, 0.8],
        )
        bearish_bars[-2]["close"], bearish_bars[-1]["close"] = 2.5, 2.2
        bullish = analyze_usa_vertex_detection(
            bullish_bars,
            soxl_price=5.4,
            previous_direction="BEARISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 5),
            source_key="SOXL:1800000480",
        )
        bearish = analyze_usa_vertex_detection(
            bearish_bars,
            soxl_price=2.2,
            previous_direction="BULLISH",
            previous_pivot_high=pivot(BASE_TS + 2 * 60, 2, 6),
            previous_pivot_low=pivot(BASE_TS + 4 * 60, 4, 3),
            source_key="SOXL:1800000480",
        )
        self.assertEqual(STRATEGY_ID, "VERTEX_DETECTION_V1")
        self.assertEqual(bullish["trade_signal"]["strategy_id"], STRATEGY_ID)
        self.assertEqual(bullish["trade_signal"]["entry"]["ticker"], "SOXL")
        self.assertEqual(bullish["trade_signal"]["entry"]["direction"], "BULLISH")
        self.assertEqual(bearish["trade_signal"]["entry"]["ticker"], "SOXS")
        self.assertEqual(bearish["trade_signal"]["entry"]["direction"], "BEARISH")
        self.assertTrue(bearish["trade_signal"]["exit_by_direction"]["BULLISH"]["triggered"])
        self.assertTrue(bullish["trade_signal"]["exit_by_direction"]["BEARISH"]["triggered"])


if __name__ == "__main__":
    unittest.main()
