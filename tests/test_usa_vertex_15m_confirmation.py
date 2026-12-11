"""Regression tests for the SOXL 15m direction / 1m entry architecture."""
import unittest
from pathlib import Path

from vertex_detection import (
    aggregate_completed_15m_bars,
    filter_vertex_bars_after_rapid_move,
    resolve_vertex_timeframe_alignment,
)


ROOT = Path(__file__).resolve().parents[1]


def minute_bars(start, count=30, *, omit=None):
    omit = set(omit or ())
    rows = []
    for index in range(count):
        if index in omit:
            continue
        close = 30.0 + index * 0.01
        rows.append({
            "timestamp": float(start + index * 60),
            "open": close - 0.01,
            "high": close + 0.05,
            "low": close - 0.05,
            "close": close,
        })
    return rows


class Completed15mAggregationTests(unittest.TestCase):
    def setUp(self):
        self.start = (1_800_000_000 // 900) * 900

    def test_aggregates_only_fully_completed_15m_buckets(self):
        rows = minute_bars(self.start, 30)
        completed = aggregate_completed_15m_bars(
            rows, now_ts=self.start + 1800
        )
        self.assertEqual(len(completed), 2)
        self.assertEqual(completed[0]["timestamp"], float(self.start))
        self.assertEqual(completed[1]["timestamp"], float(self.start + 900))
        self.assertAlmostEqual(completed[0]["open"], 30.0)
        self.assertAlmostEqual(completed[0]["close"], 30.14)
        self.assertGreaterEqual(completed[0]["high"], completed[0]["close"])
        self.assertLessEqual(completed[0]["low"], completed[0]["close"])

    def test_excludes_a_still_forming_15m_bucket(self):
        rows = minute_bars(self.start, 30)
        completed = aggregate_completed_15m_bars(
            rows, now_ts=self.start + 1799
        )
        self.assertEqual(len(completed), 1)
        self.assertEqual(completed[0]["timestamp"], float(self.start))

    def test_missing_minute_fails_closed_for_its_15m_bucket(self):
        rows = minute_bars(self.start, 30, omit={7})
        completed = aggregate_completed_15m_bars(
            rows, now_ts=self.start + 1800
        )
        self.assertEqual(len(completed), 1)
        self.assertEqual(completed[0]["timestamp"], float(self.start + 900))


class RapidMovePostShockHistoryTests(unittest.TestCase):
    def setUp(self):
        self.start = (1_800_000_000 // 900) * 900

    def test_only_full_fifteen_minute_buckets_after_shock_are_rebuilt(self):
        rows = minute_bars(self.start, 75)
        shock_timestamp = float(self.start + 900)
        result = filter_vertex_bars_after_rapid_move(
            rows,
            shock_timestamp,
            now_ts=self.start + 4500,
        )
        # The shock candle and its partly formed 15m bucket are excluded.
        self.assertEqual(
            result["first_post_shock_minute_timestamp"],
            float(self.start + 960),
        )
        self.assertEqual(
            result["first_full_15m_timestamp"],
            float(self.start + 1800),
        )
        self.assertEqual(
            [bar["timestamp"] for bar in result["fifteen_minute_bars"]],
            [
                float(self.start + 1800),
                float(self.start + 2700),
                float(self.start + 3600),
            ],
        )
        self.assertTrue(
            all(bar["timestamp"] >= result["first_full_15m_timestamp"]
                for bar in result["fifteen_minute_bars"])
        )

    def test_zero_or_missing_shock_time_is_rejected(self):
        with self.assertRaises(ValueError):
            filter_vertex_bars_after_rapid_move(
                minute_bars(self.start, 30),
                0,
                now_ts=self.start + 1800,
            )


class VertexTimeframeWiringTests(unittest.TestCase):
    def test_opposite_1m_candidate_cannot_flip_confirmed_15m_direction(self):
        result = resolve_vertex_timeframe_alignment(
            "BEARISH", "BULLISH", "BULLISH"
        )
        self.assertFalse(result["aligned"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["direction_changed"])

    def test_reversal_requires_both_timeframes_to_agree(self):
        result = resolve_vertex_timeframe_alignment(
            "BEARISH", "BEARISH", "BULLISH"
        )
        self.assertTrue(result["aligned"])
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["direction_changed"])

    def test_initial_direction_waits_until_both_timeframes_agree(self):
        waiting = resolve_vertex_timeframe_alignment("BULLISH", "WAIT", "")
        self.assertEqual(waiting["direction"], "WAIT")
        self.assertFalse(waiting["bootstrap"])
        accepted = resolve_vertex_timeframe_alignment("BULLISH", "BULLISH", "")
        self.assertEqual(accepted["direction"], "BULLISH")
        self.assertTrue(accepted["bootstrap"])

    def test_confirmed_reversal_is_latched_through_temporary_1m_counter_signal(self):
        first = resolve_vertex_timeframe_alignment(
            "BEARISH", "BEARISH", "BULLISH"
        )
        self.assertEqual(first["pending_direction"], "BEARISH")
        held = resolve_vertex_timeframe_alignment(
            "BEARISH", "BULLISH", "BULLISH", first["pending_direction"]
        )
        self.assertEqual(held["direction"], "BEARISH")
        self.assertTrue(held["direction_changed"])
        self.assertTrue(held["pending_reversal"])
        self.assertFalse(held["aligned"])
        cleared = resolve_vertex_timeframe_alignment(
            "BULLISH", "BULLISH", "BULLISH", first["pending_direction"]
        )
        self.assertEqual(cleared["direction"], "BULLISH")
        self.assertEqual(cleared["pending_direction"], "")
        self.assertFalse(cleared["direction_changed"])

    def test_15m_is_direction_authority_and_1m_only_confirms_entry(self):
        source = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = source.index("def _market_regime_usa_vertex_detection_snapshot(")
        end = source.index("\ndef _market_regime_usa_soxl_reference_quote(", start)
        snapshot = source[start:end]
        self.assertIn("aggregate_completed_15m_bars(bars_1m, now_ts=now_ts)", snapshot)
        self.assertIn("direction_signal = analyze_usa_vertex_detection(", snapshot)
        self.assertIn("bars_15m,", snapshot)
        self.assertIn("entry_signal = analyze_usa_vertex_detection(", snapshot)
        self.assertIn("bars_1m,", snapshot)
        self.assertIn("resolve_vertex_timeframe_alignment(", snapshot)
        self.assertIn("15M_DIRECTION_1M_ENTRY", snapshot)
        self.assertIn("direction_changed and previous_direction", snapshot)

    def test_stale_feed_is_data_wait_and_never_publishes_old_direction_as_current(self):
        source = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = source.index("    def _wait(reason, source_key=\"\"")
        end = source.index("\n    if state_unavailable:", start)
        wait = source[start:end]
        self.assertIn('"market_direction": "WAIT"', wait)
        self.assertIn('"last_confirmed_direction": previous_direction or "WAIT"', wait)
        self.assertIn('"data_status": "DATA_WAIT"', wait)
        self.assertIn('status="WAIT"', wait)
        self.assertIn('"soxl_completed_1m_age_sec"', wait)

    def test_v2_startup_banner_and_after_feed_route_clock_diagnostics_are_explicit(self):
        source = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = source.index("def usa_market_regime_thread():")
        end = source.index("\ndef install_market_regime_runtime(", start)
        self.assertIn("Vertex Detection V2 (15분봉 방향 + 1분봉 진입 확인)", source[start:end])
        self.assertNotIn("Vertex Detection V1 역피봇 고점", source[start:end])
        market_data = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        self.assertIn('"latest_source_timezone"', market_data)
        self.assertIn('"latest_raw_local_clock"', market_data)
        self.assertIn('"latest_raw_kst_clock"', market_data)


if __name__ == "__main__":
    unittest.main()
