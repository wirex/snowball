"""USA market-timing alerts require two consecutive completed 5m samples."""
from datetime import datetime, timezone
import threading
import unittest

from market_regime_runtime import install_market_regime_runtime


class UsaTimingFiveMinuteConfirmationTests(unittest.TestCase):
    def _build_runtime(self):
        now = datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)
        state = {
            "version": 1,
            "markets": {"KOR": {}, "USA": {}},
            "notifications": {"KOR": {}, "USA": {}},
        }
        messages = []
        namespace = {
            "LIVE_CONFIG": {},
            "MARKET_REGIME_STATE": state,
            "MARKET_REGIME_STATE_LOCK": threading.RLock(),
            "MARKET_REGIME_STATE_PATH": "unused-test-state.json",
            "write_json_state_file_atomic": lambda *_args, **_kwargs: None,
            "_safe_float": lambda value, default=0.0: (
                float(value) if value is not None else default
            ),
            "_as_kst_datetime": lambda value=None: value or now,
            "send_telegram_message": lambda message, **_kwargs: (
                messages.append(message) or True
            ),
            "log_to_file": lambda *_args, **_kwargs: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        # Keep this notifier-only quote stub after the installer binds its
        # production helper into the shared namespace.
        namespace["_market_regime_timing_price_line"] = lambda *_args, **_kwargs: (
            "• 현재가: test"
        )
        return installed, state, messages, now

    def test_installer_publishes_usa_timing_constants_to_shared_namespace(self):
        namespace = {}
        install_market_regime_runtime(namespace)
        self.assertEqual(namespace["USA_TIMING_CORE_KEYS"], ("QQQ", "SOXX", "VIXY"))
        self.assertEqual(namespace["USA_TIMING_PRIMARY_KEYS"], ("QQQ", "SOXX"))
        self.assertEqual(namespace["USA_TIMING_SUPPORT_MAX_STALE_BUCKETS"], 1)
        self.assertEqual(namespace["USA_TIMING_MIN_SCORE"], 15.0)
        self.assertEqual(namespace["USA_TIMING_CONFIRM_BARS"], 2)

    @staticmethod
    def _result(bucket, data_key, *, direction="BULLISH", score=20.0, status="READY"):
        return {
            "market": "USA",
            "direction": direction,
            "status": status,
            "confidence": 80.0,
            "score": score,
            "data_key": data_key,
            "evaluated": True,
            "duplicate_bar": False,
            "usa_timing_5m_bucket": bucket,
        }

    def test_primary_5m_bars_must_align_and_vixy_may_lag_one_bucket(self):
        installed, _state, _messages, _now = self._build_runtime()
        bucket_for = installed["_market_regime_usa_timing_5m_bucket"]
        alignment_for = installed["_market_regime_usa_timing_5m_alignment"]
        base = 100 * 300
        snapshot = {
            ticker: {
                "trend_source_frequency": "5m",
                "trend_source_timestamp": base + 10 + index,
            }
            for index, ticker in enumerate(("QQQ", "SOXX", "VIXY"))
        }
        self.assertEqual(bucket_for(snapshot, now_ts=101 * 300 + 60), 100)

        # VIXY can be one completed bucket behind while remaining within the
        # 10-minute freshness limit. QQQ and SOXX define the sample key.
        snapshot["VIXY"]["trend_source_timestamp"] = 99 * 300 + 12
        aligned = alignment_for(snapshot, now_ts=101 * 300 + 60)
        self.assertEqual(bucket_for(snapshot, now_ts=101 * 300 + 60), 100)
        self.assertEqual(aligned["reason"], "ALIGNED_QQQ_SOXX_VIXY_LAG_1")

        # Two buckets behind is stale and cannot hold up or qualify the sample.
        snapshot["VIXY"]["trend_source_timestamp"] = 98 * 300 + 12
        self.assertIsNone(bucket_for(snapshot, now_ts=101 * 300 + 60))
        self.assertIn("STALE", alignment_for(snapshot, now_ts=101 * 300 + 60)["reason"])

        # The two primary anchors must still be synchronized.
        snapshot["VIXY"]["trend_source_timestamp"] = 100 * 300 + 12
        snapshot["SOXX"]["trend_source_timestamp"] = 101 * 300 + 12
        self.assertIsNone(bucket_for(snapshot, now_ts=102 * 300 + 60))
        self.assertEqual(
            alignment_for(snapshot, now_ts=102 * 300 + 60)["reason"],
            "PRIMARY_BUCKET_MISMATCH",
        )

    def test_timing_5m_diagnostic_reports_missing_frequency_and_timestamp(self):
        installed, _state, _messages, _now = self._build_runtime()
        alignment_for = installed["_market_regime_usa_timing_5m_alignment"]
        snapshot = {
            "QQQ": {"trend_source_frequency": "1m", "trend_source_timestamp": 100 * 300},
            "SOXX": {"trend_source_frequency": "5m", "trend_source_timestamp": 100 * 300},
            "VIXY": {"trend_source_frequency": "5m", "trend_source_timestamp": 100 * 300},
        }
        result = alignment_for(snapshot, now_ts=101 * 300 + 60)
        self.assertIsNone(result["bucket"])
        self.assertIn("QQQ:FREQ_1m", result["reason"])

    def test_same_5m_bucket_is_counted_once_and_second_consecutive_bucket_sends(self):
        installed, state, messages, now = self._build_runtime()
        notify = installed["_market_regime_notify_direction_change"]

        self.assertFalse(notify("USA", self._result(100, "minute-1"), now))
        self.assertEqual(
            state["notifications"]["USA"]["telegram_candidate_count"], 1
        )
        # A new 1m evaluation in the same completed 5m bucket cannot become sample 2.
        self.assertFalse(notify("USA", self._result(100, "minute-2"), now))
        self.assertEqual(
            state["notifications"]["USA"]["telegram_candidate_count"], 1
        )

        self.assertTrue(notify("USA", self._result(101, "minute-3"), now))
        self.assertEqual(len(messages), 1)
        self.assertIn("서로 다른 연속 완료 5분봉 2개", messages[0])
        self.assertIn("총점 ±15 이상", messages[0])

    def test_partial_sample_breaks_confirmation_and_never_sends(self):
        installed, state, messages, now = self._build_runtime()
        notify = installed["_market_regime_notify_direction_change"]

        self.assertFalse(
            notify(
                "USA",
                self._result(100, "minute-1", status="PARTIAL", score=24.0),
                now,
            )
        )
        self.assertEqual(
            state["notifications"]["USA"]["telegram_candidate_count"], 0
        )
        self.assertFalse(notify("USA", self._result(101, "minute-2"), now))
        self.assertEqual(messages, [])
        self.assertTrue(notify("USA", self._result(102, "minute-3"), now))
        self.assertEqual(len(messages), 1)

    def test_borderline_score_below_15_does_not_count(self):
        installed, state, messages, now = self._build_runtime()
        notify = installed["_market_regime_notify_direction_change"]

        self.assertFalse(
            notify("USA", self._result(100, "minute-1", score=14.99), now)
        )
        self.assertEqual(
            state["notifications"]["USA"]["telegram_candidate_count"], 0
        )
        self.assertFalse(notify("USA", self._result(101, "minute-2"), now))
        self.assertTrue(notify("USA", self._result(102, "minute-3"), now))
        self.assertEqual(len(messages), 1)

    def test_direction_reversal_requires_two_new_consecutive_5m_bars(self):
        installed, _state, messages, now = self._build_runtime()
        notify = installed["_market_regime_notify_direction_change"]

        self.assertFalse(notify("USA", self._result(100, "m1"), now))
        self.assertTrue(notify("USA", self._result(101, "m2"), now))
        self.assertEqual(len(messages), 1)

        self.assertFalse(
            notify(
                "USA",
                self._result(102, "m3", direction="BEARISH", score=-21.0),
                now,
            )
        )
        self.assertEqual(len(messages), 1)
        self.assertTrue(
            notify(
                "USA",
                self._result(103, "m4", direction="BEARISH", score=-22.0),
                now,
            )
        )
        self.assertEqual(len(messages), 2)
        self.assertIn("매도 타이밍 확정", messages[1])

    def test_gap_in_5m_buckets_restarts_confirmation_at_one(self):
        installed, state, messages, now = self._build_runtime()
        notify = installed["_market_regime_notify_direction_change"]

        self.assertFalse(notify("USA", self._result(100, "m1"), now))
        self.assertFalse(notify("USA", self._result(102, "m2"), now))
        self.assertEqual(
            state["notifications"]["USA"]["telegram_candidate_count"], 1
        )
        self.assertTrue(notify("USA", self._result(103, "m3"), now))
        self.assertEqual(len(messages), 1)


if __name__ == "__main__":
    unittest.main()
