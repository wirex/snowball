"""Regression tests for completed 5m HH/HL structure breaks and alert delivery."""
from datetime import datetime, timezone
import threading
import unittest

from forecast_engine import _confirmed_swing_structure
from market_regime_runtime import install_market_regime_runtime


def _base_bars():
    closes = [
        100, 101, 102, 101, 100, 99, 100, 101,
        102, 103, 104, 103, 102, 101, 102, 103,
        104, 105, 106, 105, 104, 103, 104, 105,
    ]
    start = 1_800_000_000.0
    return [
        {
            "timestamp": start + index * 300.0,
            "open": close,
            "high": close + 0.2,
            "low": close - 0.2,
            "close": close,
            "volume": 100.0,
        }
        for index, close in enumerate(closes)
    ]


def _append_bar(bars, close, *, volume=100.0, high=None, low=None):
    return bars + [{
        "timestamp": bars[-1]["timestamp"] + 300.0,
        "open": close,
        "high": high if high is not None else close + 0.2,
        "low": low if low is not None else close - 0.2,
        "close": close,
        "volume": volume,
    }]


class ConfirmedSwingBosTests(unittest.TestCase):
    def test_existing_hh_hl_structure_is_retained_without_a_break(self):
        result = _confirmed_swing_structure(_base_bars())

        self.assertTrue(result["ready"], result)
        self.assertEqual(result["structure_pattern"], "HH_HL")
        self.assertIsNone(result["bos_event"])

    def test_strong_completed_close_above_higher_high_confirms_bullish_bos(self):
        bars = _append_bar(_base_bars(), 107.0, volume=300.0)

        result = _confirmed_swing_structure(bars)

        event = result["bos_event"]
        self.assertEqual(result["structure_pattern"], "HH_HL")
        self.assertIsNotNone(event, result)
        self.assertEqual(event["event_type"], "BOS")
        self.assertEqual(event["direction"], "BULLISH")
        self.assertEqual(event["confirmation_mode"], "STRONG_IMMEDIATE")
        self.assertGreaterEqual(event["break_distance_atr"], 0.40)
        self.assertGreaterEqual(event["relative_volume"], 2.0)

    def test_normal_break_requires_next_completed_bar_to_hold_the_level(self):
        bars = _append_bar(_base_bars(), 106.6, volume=150.0)
        bars = _append_bar(bars, 106.8, volume=100.0)

        result = _confirmed_swing_structure(bars)

        event = result["bos_event"]
        self.assertIsNotNone(event, result)
        self.assertEqual(event["event_type"], "BOS")
        self.assertEqual(event["confirmation_mode"], "NEXT_BAR_HOLD")
        self.assertGreaterEqual(event["break_distance_atr"], 0.15)
        self.assertGreaterEqual(event["relative_volume"], 1.20)

    def test_wick_only_crossing_does_not_create_bos(self):
        bars = _append_bar(
            _base_bars(), 105.7, volume=300.0, high=107.0, low=105.3
        )

        result = _confirmed_swing_structure(bars)

        self.assertEqual(result["structure_pattern"], "HH_HL")
        self.assertIsNone(result["bos_event"])

    def test_opposite_break_of_hh_hl_support_is_classified_as_choch(self):
        bars = _append_bar(_base_bars(), 100.0, volume=300.0)

        result = _confirmed_swing_structure(bars)

        event = result["bos_event"]
        self.assertIsNotNone(event, result)
        self.assertEqual(result["structure_pattern"], "HH_HL")
        self.assertEqual(event["direction"], "BEARISH")
        self.assertEqual(event["event_type"], "CHoCH")


class BosAlertDeliveryTests(unittest.TestCase):
    def _runtime(self, send_results):
        now = datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)
        state = {
            "version": 1,
            "markets": {"KOR": {}, "USA": {}},
            "notifications": {"KOR": {}, "USA": {}},
            "state_load_error": False,
        }
        messages = []
        sheet_rows = []
        send_results = list(send_results)

        def send(message, **_kwargs):
            messages.append(message)
            return send_results.pop(0) if send_results else True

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
            "_market_regime_mode_selected": lambda _mode: True,
            "send_telegram_message": send,
            "log_to_all": lambda *_args, **_kwargs: (
                sheet_rows.append(_args[1]) or True
            ),
            "COL_SUMM": 14,
            "log_to_file": lambda *_args, **_kwargs: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        return namespace, state, messages, sheet_rows, now

    @staticmethod
    def _snapshot(now):
        event = {
            "event_key": "BULLISH:1800000000:1800000300:106.20000000",
            "event_type": "BOS",
            "direction": "BULLISH",
            "structure_pattern": "HH_HL",
            "level": 106.2,
            "break_close": 107.0,
            "confirmation_close": 107.2,
            "atr": 1.3,
            "break_distance_atr": 0.62,
            "relative_volume": 3.0,
            "confirmation_mode": "STRONG_IMMEDIATE",
            "break_timestamp": now.timestamp() - 300.0,
            "confirmation_timestamp": now.timestamp() - 300.0,
        }
        return {"QQQ": {"trend": {"bos_event": event}}}

    def test_confirmed_bos_is_sent_to_telegram_and_trading_sheet_once(self):
        namespace, state, messages, sheet_rows, now = self._runtime([True])
        notify = namespace["_market_regime_notify_bos_structure"]
        snapshot = self._snapshot(now)

        self.assertTrue(notify(snapshot, now_kst=now))
        self.assertEqual(len(messages), 1)
        self.assertEqual(len(sheet_rows), 1)
        self.assertIn("[USA] [BOS 구조 관찰]", messages[0])
        self.assertIn("BULLISH BOS", messages[0])
        self.assertIn("자동주문", messages[0])
        self.assertEqual(
            state["notifications"]["USA"]["bos_last_sent_event_keys"]["QQQ"],
            snapshot["QQQ"]["trend"]["bos_event"]["event_key"],
        )
        self.assertFalse(notify(snapshot, now_kst=now))
        self.assertEqual(len(messages), 1)
        self.assertEqual(len(sheet_rows), 1)

    def test_failed_telegram_delivery_retries_without_duplicate_sheet_row(self):
        namespace, state, messages, sheet_rows, now = self._runtime([False, True])
        notify = namespace["_market_regime_notify_bos_structure"]
        snapshot = self._snapshot(now)

        self.assertFalse(notify(snapshot, now_kst=now))
        self.assertEqual(len(messages), 1)
        self.assertEqual(len(sheet_rows), 1)
        pending = state["notifications"]["USA"]["bos_pending_events"]["QQQ"]
        self.assertFalse(pending["telegram_sent"])
        self.assertTrue(pending["sheet_written"])

        self.assertTrue(notify(snapshot, now_kst=now))
        self.assertEqual(len(messages), 2)
        self.assertEqual(len(sheet_rows), 1)
        self.assertEqual(state["notifications"]["USA"]["bos_pending_events"], {})


if __name__ == "__main__":
    unittest.main()
