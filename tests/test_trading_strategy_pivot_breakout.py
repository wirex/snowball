import unittest

from trading_strategy import (
    BEARISH_BREAKDOWN_PCT,
    BULLISH_BREAKOUT_PCT,
    _aggregate_completed_3m,
    _latest_confirmed_pivot_high,
    evaluate_strategy,
)


def make_minute_rows(candles, start=1800000000):
    rows = []
    for index, (high, low, close) in enumerate(candles):
        for minute in range(3):
            rows.append({
                "timestamp": start + index * 180 + minute * 60,
                "open": close,
                "high": high,
                "low": low,
                "close": close,
                "volume": 1,
            })
    return rows


def make_bars_5m(direction):
    if direction == "BULLISH":
        closes = [100.0 + index for index in range(20)]
    else:
        closes = [120.0 - index for index in range(20)]
    return [{"timestamp": 1800000000 + index * 300, "close": close} for index, close in enumerate(closes)]


def make_bars_5m_mixed():
    closes = [100.0] * 20
    return [{"timestamp": 1800000000 + index * 300, "close": close}
            for index, close in enumerate(closes)]


BULLISH_CANDLES = [
    (10.3, 9.7, 10.0), (10.4, 9.8, 10.2), (11.0, 10.0, 10.8),
    (10.6, 9.8, 10.0), (10.2, 9.4, 9.7), (10.5, 9.8, 10.2),
    (10.8, 10.0, 10.6), (12.0, 10.2, 11.5), (11.6, 10.3, 11.0),
    (11.2, 9.9, 10.2), (11.0, 10.0, 10.5), (11.8, 10.1, 11.2),
    (13.0, 10.2, 12.5),
]

BEARISH_CANDLES = [
    (10.3, 9.7, 10.0), (10.2, 9.6, 9.9), (11.0, 9.5, 10.8),
    (10.6, 9.5, 10.0), (10.0, 9.0, 9.4), (10.3, 9.4, 9.8),
    (10.1, 9.2, 9.5), (10.5, 9.3, 9.8), (10.0, 9.1, 9.4),
    (9.6, 8.8, 9.0), (9.8, 9.0, 9.2), (9.7, 8.9, 9.1),
    (9.0, 8.6, 8.7),
]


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

    def test_less_than_eight_completed_three_minute_bars_waits_for_data(self):
        rows = make_minute_rows(BULLISH_CANDLES[:7])
        now_ts = 1800000000 + 7 * 180 + 1
        result = evaluate_strategy("USA", rows, [], {"now_ts": now_ts})
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertFalse(result["signal_event"])

    def test_bullish_requires_hh_hl_breakout_and_aligned_five_minute_trend(self):
        rows = make_minute_rows(BULLISH_CANDLES)
        now_ts = 1800000000 + len(BULLISH_CANDLES) * 180 + 1
        result = evaluate_strategy(
            "USA", rows, make_bars_5m("BULLISH"), {
                "now_ts": now_ts, "state": {"last_accepted_direction": "BEARISH"}
            }
        )
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["previous_direction"], "BEARISH")
        self.assertEqual(result["diagnostics"]["structure"], "BULLISH")
        self.assertEqual(result["diagnostics"]["trend"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertGreaterEqual(
            BULLISH_CANDLES[-1][2],
            result["diagnostics"]["bullish_breakout_level"],
        )

    def test_bearish_requires_lh_ll_breakdown_and_aligned_five_minute_trend(self):
        rows = make_minute_rows(BEARISH_CANDLES)
        now_ts = 1800000000 + len(BEARISH_CANDLES) * 180 + 1
        result = evaluate_strategy(
            "USA", rows, make_bars_5m("BEARISH"), {
                "now_ts": now_ts, "state": {"last_accepted_direction": "BULLISH"}
            }
        )
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["previous_direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["structure"], "BEARISH")
        self.assertEqual(result["diagnostics"]["trend"], "BEARISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertLessEqual(
            BEARISH_CANDLES[-1][2],
            result["diagnostics"]["bearish_breakdown_level"],
        )

    def test_bearish_bos_overrides_stale_hh_hl_when_five_minute_trend_is_bearish(self):
        candles = list(BULLISH_CANDLES[:-1]) + [(13.0, 9.0, 9.0)]
        rows = make_minute_rows(candles)
        now_ts = 1800000000 + len(candles) * 180 + 1
        result = evaluate_strategy(
            "USA", rows, make_bars_5m("BEARISH"), {"now_ts": now_ts}
        )
        diagnostics = result["diagnostics"]
        self.assertTrue(diagnostics["hh"])
        self.assertTrue(diagnostics["hl"])
        self.assertEqual(diagnostics["trend"], "BEARISH")
        self.assertEqual(diagnostics["structure_trigger"], "BOS_DOWN")
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertTrue(result["signal_event"])

    def test_bearish_direction_is_held_during_bullish_pullback_without_bullish_5m_confirmation(self):
        rows = make_minute_rows(BULLISH_CANDLES)
        now_ts = 1800000000 + len(BULLISH_CANDLES) * 180 + 1
        result = evaluate_strategy(
            "USA", rows, make_bars_5m_mixed(), {
                "now_ts": now_ts, "state": {"last_accepted_direction": "BEARISH"}
            }
        )
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])
        self.assertFalse(result["diagnostics"]["official_direction_hold"])
        self.assertTrue(result["diagnostics"]["structural_candidate_active"])
        self.assertEqual(result["diagnostics"]["last_confirmed_direction"], "BEARISH")
        self.assertIn("마지막 확정 방향 BEARISH", result["reason"])

    def test_bullish_direction_is_held_during_bearish_pullback_without_bearish_5m_confirmation(self):
        rows = make_minute_rows(BEARISH_CANDLES)
        now_ts = 1800000000 + len(BEARISH_CANDLES) * 180 + 1
        result = evaluate_strategy(
            "USA", rows, make_bars_5m_mixed(), {
                "now_ts": now_ts, "state": {"last_accepted_direction": "BULLISH"}
            }
        )
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])
        self.assertFalse(result["diagnostics"]["official_direction_hold"])
        self.assertTrue(result["diagnostics"]["structural_candidate_active"])
        self.assertEqual(result["diagnostics"]["last_confirmed_direction"], "BULLISH")

    def test_missing_five_minute_history_does_not_hold_a_stale_direction(self):
        rows = make_minute_rows(BULLISH_CANDLES)
        now_ts = 1800000000 + len(BULLISH_CANDLES) * 180 + 1
        result = evaluate_strategy(
            "USA", rows, [], {
                "now_ts": now_ts, "state": {"last_accepted_direction": "BEARISH"}
            }
        )
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["diagnostics"]["official_direction_hold"])

    def test_reversal_diagnostics_report_bearish_pullback_without_changing_direction(self):
        rows = make_minute_rows(BULLISH_CANDLES)
        now_ts = 1800000000 + len(BULLISH_CANDLES) * 180 + 1
        result = evaluate_strategy(
            "USA", rows, make_bars_5m("BEARISH"), {
                "now_ts": now_ts, "state": {"last_accepted_direction": "BEARISH"}
            }
        )
        diagnostics = result["diagnostics"]
        self.assertIn(diagnostics["swing_structure"], {"HH+HL", "HH+LL", "LH+HL", "LH+LL", "MIXED"})
        self.assertIsNotNone(diagnostics["one_minute_change_pct"])
        self.assertEqual(diagnostics["completed_5m_trend"], "BEARISH")
        self.assertIsNotNone(diagnostics["completed_5m_sma5"])
        self.assertIsNotNone(diagnostics["completed_5m_sma20"])
        self.assertIn("bullish_bos_distance_pct", diagnostics)
        self.assertIn("bearish_bos_distance_pct", diagnostics)
        self.assertEqual(diagnostics["reversal_progress"], "BULLISH_STRUCTURE_CANDIDATE")
        self.assertEqual(result["direction"], "WAIT")
        self.assertTrue(diagnostics["structural_candidate_active"])
        self.assertEqual(diagnostics["last_confirmed_direction"], "BEARISH")
        self.assertFalse(result["entry_allowed"])

    def test_reversal_diagnostics_report_confirmed_opposite_bos(self):
        rows = make_minute_rows(BULLISH_CANDLES)
        now_ts = 1800000000 + len(BULLISH_CANDLES) * 180 + 1
        result = evaluate_strategy(
            "USA", rows, make_bars_5m("BULLISH"), {
                "now_ts": now_ts, "state": {"last_accepted_direction": "BEARISH"}
            }
        )
        self.assertEqual(result["diagnostics"]["reversal_progress"], "REVERSAL_CONFIRMED_BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])

    def test_structural_setup_without_five_minute_confirmation_stays_wait(self):
        rows = make_minute_rows(BULLISH_CANDLES)
        now_ts = 1800000000 + len(BULLISH_CANDLES) * 180 + 1
        result = evaluate_strategy("USA", rows, [], {"now_ts": now_ts})
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["diagnostics"]["structure"], "BULLISH")
        self.assertEqual(result["diagnostics"]["trend"], "WAIT")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])


if __name__ == "__main__":
    unittest.main()