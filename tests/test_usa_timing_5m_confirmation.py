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
            "file_logs": [],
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
            "log_to_file": lambda message, *_args, **_kwargs: state["file_logs"].append(str(message)),
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        # The rebound functions share this test namespace. Keep all state I/O
        # isolated from the user's runtime JSON file.
        namespace["_market_regime_state_load"] = lambda: state
        namespace["_market_regime_state_save"] = lambda: True
        # Keep this notifier-only quote stub after the installer binds its
        # production helper into the shared namespace.
        namespace["_market_regime_timing_price_line"] = lambda *_args, **_kwargs: (
            "• 현재가: test"
        )
        return installed, state, messages, now

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_installer_publishes_usa_timing_constants_to_shared_namespace(self):
        namespace = {}
        install_market_regime_runtime(namespace)
        self.assertEqual(namespace["USA_TIMING_CORE_KEYS"], ("SOXX",))
        self.assertEqual(namespace["USA_TIMING_PRIMARY_KEYS"], ("SOXX",))
        self.assertEqual(namespace["USA_TIMING_SUPPORT_MAX_STALE_BUCKETS"], 0)
        self.assertEqual(namespace["USA_TIMING_MIN_SCORE"], 15.0)
        self.assertEqual(namespace["USA_TIMING_CONFIRM_BARS"], 2)

    @staticmethod
    def _result(bucket, data_key, *, direction="BULLISH", score=20.0, status="READY"):
        return {
            "market": "USA",
            "direction_source": "VERTEX_DETECTION_V3",
            "direction": direction,
            "status": status,
            "confidence": 80.0,
            "score": score,
            "data_key": data_key,
            "evaluated": True,
            "duplicate_bar": False,
            "usa_timing_5m_bucket": bucket,
        }

    def test_soxx_5m_bar_alone_controls_timing_bucket(self):
        installed, _state, _messages, _now = self._build_runtime()
        bucket_for = installed["_market_regime_usa_timing_5m_bucket"]
        alignment_for = installed["_market_regime_usa_timing_5m_alignment"]
        base = 100 * 300
        snapshot = {
            "SOXX": {
                "trend_source_frequency": "5m",
                "trend_source_timestamp": base + 10,
            },
            # VIXY may be absent, stale, or in a different bucket. It is not
            # part of official direction timing alignment.
            "VIXY": {
                "trend_source_frequency": "5m",
                "trend_source_timestamp": 98 * 300 + 12,
            },
        }
        self.assertEqual(bucket_for(snapshot, now_ts=101 * 300 + 60), 100)
        self.assertEqual(
            alignment_for(snapshot, now_ts=101 * 300 + 60)["reason"],
            "SOXX_5M_READY",
        )
        snapshot.pop("VIXY")
        self.assertEqual(bucket_for(snapshot, now_ts=101 * 300 + 60), 100)

        # Only a missing, malformed, or stale SOXX 5m bar blocks the sample.
        snapshot["SOXX"]["trend_source_timestamp"] = 98 * 300 + 12
        self.assertIsNone(bucket_for(snapshot, now_ts=101 * 300 + 60))
        self.assertIn("STALE", alignment_for(snapshot, now_ts=101 * 300 + 60)["reason"])


    def test_timing_5m_diagnostic_reports_missing_frequency_and_timestamp(self):
        installed, _state, _messages, _now = self._build_runtime()
        alignment_for = installed["_market_regime_usa_timing_5m_alignment"]
        snapshot = {
            "SOXX": {"trend_source_frequency": "1m", "trend_source_timestamp": 100 * 300},
            "VIXY": {"trend_source_frequency": "5m", "trend_source_timestamp": 100 * 300},
        }
        result = alignment_for(snapshot, now_ts=101 * 300 + 60)
        self.assertIsNone(result["bucket"])
        self.assertIn("SOXX:FREQ_1m", result["reason"])


    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_same_5m_bucket_is_counted_once_and_second_consecutive_bucket_sends(self):
        installed, state, messages, now = self._build_runtime()
        notify = installed["_market_regime_notify_direction_change"]

        self.assertFalse(notify("USA", self._result(100, "minute-1"), now))
        self.assertEqual(state["notifications"]["USA"]["telegram_candidate_count"], 1)
        self.assertFalse(notify("USA", self._result(100, "minute-2"), now))
        self.assertEqual(state["notifications"]["USA"]["telegram_candidate_count"], 1)

        self.assertTrue(notify("USA", self._result(101, "minute-3"), now))
        self.assertEqual(messages, [])
        self.assertTrue(any("[DIRECTION TIMING — FILE LOG ONLY]" in line for line in state["file_logs"]))
        self.assertTrue(any("BULLISH 2/2 완료" in line for line in state["file_logs"]))

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_partial_sample_breaks_confirmation_and_never_sends(self):
        installed, state, messages, now = self._build_runtime()
        notify = installed["_market_regime_notify_direction_change"]

        self.assertFalse(
            notify("USA", self._result(100, "minute-1", status="PARTIAL", score=24.0), now)
        )
        self.assertEqual(state["notifications"]["USA"]["telegram_candidate_count"], 0)
        self.assertFalse(notify("USA", self._result(101, "minute-2"), now))
        self.assertEqual(state["notifications"]["USA"]["telegram_candidate_count"], 1)
        self.assertTrue(notify("USA", self._result(102, "minute-3"), now))

        self.assertEqual(messages, [])
        self.assertTrue(any("BULLISH 2/2 완료" in line for line in state["file_logs"]))

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_low_six_etf_reference_score_does_not_block_soxx_direction_alert(self):
        installed, state, messages, now = self._build_runtime()
        notify = installed["_market_regime_notify_direction_change"]

        self.assertFalse(notify("USA", self._result(100, "minute-1", score=2.5), now))
        self.assertEqual(state["notifications"]["USA"]["telegram_candidate_count"], 1)
        self.assertTrue(notify("USA", self._result(101, "minute-2", score=-1.0), now))

        # V3 direction timing is diagnostic; actionable trade events own Telegram.
        self.assertEqual(messages, [])
        self.assertTrue(any("BULLISH 2/2 완료" in line for line in state["file_logs"]))

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_direction_reversal_requires_two_new_consecutive_5m_bars(self):
        installed, state, messages, now = self._build_runtime()
        notify = installed["_market_regime_notify_direction_change"]

        self.assertFalse(notify("USA", self._result(100, "m1"), now))
        self.assertTrue(notify("USA", self._result(101, "m2"), now))
        self.assertFalse(
            notify("USA", self._result(102, "m3", direction="BEARISH", score=-21.0), now)
        )
        self.assertTrue(
            notify("USA", self._result(103, "m4", direction="BEARISH", score=-22.0), now)
        )

        self.assertEqual(messages, [])
        self.assertTrue(any("BULLISH 2/2 완료" in line for line in state["file_logs"]))
        self.assertTrue(any("BEARISH 2/2 완료" in line for line in state["file_logs"]))

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_gap_in_5m_buckets_restarts_confirmation_at_one(self):
        installed, state, messages, now = self._build_runtime()
        notify = installed["_market_regime_notify_direction_change"]

        self.assertFalse(notify("USA", self._result(100, "m1"), now))
        self.assertFalse(notify("USA", self._result(102, "m2"), now))
        self.assertEqual(state["notifications"]["USA"]["telegram_candidate_count"], 1)
        self.assertTrue(notify("USA", self._result(103, "m3"), now))

        self.assertEqual(messages, [])
        self.assertTrue(any("BULLISH 2/2 완료" in line for line in state["file_logs"]))


if __name__ == "__main__":
    unittest.main()
