"""Tests for the read-only 15m/30m SOXL trend context observer."""
import unittest
from pathlib import Path

from multi_timeframe_trend_observer import (
    ENGINE_ID, VERSION, aggregate_completed_timeframe_bars,
    evaluate_multi_timeframe_trend, format_multi_timeframe_trend,
)
from market_regime_runtime import install_market_regime_runtime

ROOT = Path(__file__).resolve().parents[1]


def make_bars(count=960, start=1_800_000_000, change_pct=0.03):
    rows = []
    price = 40.0
    for index in range(count):
        previous = price
        price *= 1.0 + change_pct / 100.0
        rows.append({
            "timestamp": float(start + index * 60),
            "open": previous,
            "high": max(previous, price) * 1.0002,
            "low": min(previous, price) * 0.9998,
            "close": price,
            "volume": 1000.0 + index,
            "_source_exchange": "NAS",
            "_source_session": "REGULAR",
            "_source_timezone": "America/New_York",
        })
    return rows


class MultiTimeframeTrendObserverTests(unittest.TestCase):
    def test_builds_only_complete_completed_15m_and_30m_bars(self):
        bars = make_bars(count=960)
        now_ts = bars[-1]["timestamp"] + 60.0
        bars_15m = aggregate_completed_timeframe_bars(bars, 15, now_ts)
        bars_30m = aggregate_completed_timeframe_bars(bars, 30, now_ts)
        self.assertEqual(len(bars_15m), 64)
        self.assertEqual(len(bars_30m), 32)
        self.assertEqual(bars_15m[-1]["source_1m_count"], 15)
        self.assertEqual(bars_30m[-1]["source_1m_count"], 30)
        self.assertEqual(bars_30m[-1]["open"], bars[-30]["open"])
        self.assertEqual(bars_30m[-1]["close"], bars[-1]["close"])

    def test_missing_minute_does_not_create_synthetic_timeframe_bar(self):
        bars = make_bars(count=960)
        now_ts = bars[-1]["timestamp"] + 60.0
        expected_last_bucket = int(bars[-1]["timestamp"] // 1800) * 1800
        missing_stamp = expected_last_bucket + 7 * 60
        incomplete = [item for item in bars if item["timestamp"] != missing_stamp]
        result = aggregate_completed_timeframe_bars(incomplete, 30, now_ts)
        self.assertNotEqual(result[-1]["timestamp"], expected_last_bucket)
        self.assertEqual(result[-1]["source_1m_count"], 30)

    def test_uses_completed_bars_and_returns_aligned_bullish_context(self):
        bars = make_bars(count=960, change_pct=0.03)
        now_ts = bars[-1]["timestamp"] + 60.0
        result = evaluate_multi_timeframe_trend(bars, now_ts=now_ts)
        self.assertEqual(result["engine_id"], ENGINE_ID)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["timeframes"]["15m"]["direction"], "BULLISH")
        self.assertEqual(result["timeframes"]["30m"]["direction"], "BULLISH")
        self.assertEqual(result["context_state"], "ALIGNED_BULLISH")
        self.assertTrue(result["observer_only"])
        self.assertEqual(result["signal_authority"], "NONE")
        self.assertFalse(result["orders_allowed"])

    def test_downtrend_context_is_bearish(self):
        bars = make_bars(count=960, change_pct=-0.03)
        now_ts = bars[-1]["timestamp"] + 60.0
        result = evaluate_multi_timeframe_trend(bars, now_ts=now_ts)
        self.assertEqual(result["timeframes"]["15m"]["direction"], "BEARISH")
        self.assertEqual(result["timeframes"]["30m"]["direction"], "BEARISH")
        self.assertEqual(result["context_state"], "ALIGNED_BEARISH")

    def test_live_incomplete_minute_is_excluded_from_latest_input(self):
        bars = make_bars(count=960)
        now_ts = bars[-1]["timestamp"] + 30.0
        result = evaluate_multi_timeframe_trend(bars, now_ts=now_ts)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(
            result["latest_completed_1m_timestamp"],
            bars[-2]["timestamp"],
        )

    def test_insufficient_or_stale_data_fails_to_wait(self):
        bars = make_bars(count=90)
        now_ts = bars[-1]["timestamp"] + 60.0
        result = evaluate_multi_timeframe_trend(bars, now_ts=now_ts)
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["context_state"], "DATA_WAIT")
        self.assertTrue(all(item["direction"] == "WAIT" for item in result["timeframes"].values()))

    def test_formatter_explicitly_labels_observation_only(self):
        bars = make_bars(count=960)
        now_ts = bars[-1]["timestamp"] + 60.0
        result = evaluate_multi_timeframe_trend(bars, now_ts=now_ts)
        message = format_multi_timeframe_trend(result, now_ts=now_ts)
        self.assertIn("[30M/15M TREND OBSERVER]", message)
        self.assertIn("30m: BULLISH", message)
        self.assertIn("15m: BULLISH", message)
        self.assertIn("관찰 전용", message)
        self.assertIn("주문에 영향 없음", message)

    def test_runtime_wires_file_observer_before_official_publish(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_tick(")
        end = runtime.index("\ndef usa_market_regime_thread(", start)
        tick = runtime[start:end]
        observer_at = tick.index("evaluate_multi_timeframe_trend(")
        publish_at = tick.index("publish_started = time.perf_counter()")
        self.assertLess(observer_at, publish_at)
        self.assertIn("max_bars=1800", tick)
        self.assertIn("USA_MULTI_TIMEFRAME_TREND_OBSERVER_STATE", tick)
        self.assertIn("format_multi_timeframe_trend(", tick)
        observer_block = tick[observer_at:publish_at]
        self.assertNotIn("send_telegram_message(", observer_block)
        self.assertNotIn("log_to_sheet", observer_block)
        self.assertNotIn("execute_order(", observer_block)
        self.assertNotIn("submit_order(", observer_block)
        self.assertNotIn("dispatch_trade_event(", observer_block)

    def test_installer_exposes_observer_in_rebound_server_namespace(self):
        namespace = {}
        install_market_regime_runtime(namespace)
        self.assertIs(namespace["evaluate_multi_timeframe_trend"], evaluate_multi_timeframe_trend)
        self.assertIs(namespace["format_multi_timeframe_trend"], format_multi_timeframe_trend)
        self.assertIn("last_log_bucket", namespace["USA_MULTI_TIMEFRAME_TREND_OBSERVER_STATE"])

    def test_version_is_date_based(self):
        self.assertEqual(VERSION, "12.23.16")


if __name__ == "__main__":
    unittest.main()
