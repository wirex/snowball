"""Configured order-window start Telegram direction alerts."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest

from market_regime_runtime import install_market_regime_runtime
from trading_time_policy import TRADE_ALLOWED_WINDOWS, is_trade_time_allowed

ROOT = Path(__file__).resolve().parents[1]
KST = timezone(timedelta(hours=9))


class _DecisionEngine:
    def __init__(self, result=None):
        self.result = result

    def last_result(self, _mode):
        return self.result


class TradeWindowDirectionAlertTests(unittest.TestCase):
    def make_notifier(self, now, notifications=None, last_result=None):
        messages = []
        state = {
            "markets": {"KOR": {}, "USA": {}},
            "notifications": notifications or {"KOR": None, "USA": None},
            "trade_window_alerts": {},
            "state_load_error": False,
        }
        namespace = {
            "_as_kst_datetime": lambda value=None: now if value is None else value,
            "TRADE_ALLOWED_WINDOWS": TRADE_ALLOWED_WINDOWS,
            "is_trade_time_allowed": is_trade_time_allowed,
            "is_trading_day": lambda _mode: (True, "normal trading day"),
            "_market_regime_state_load": lambda: state,
            "_market_regime_state_save": lambda: True,
            "DECISION_ENGINE": _DecisionEngine(last_result),
            "send_telegram_message": lambda message, apply_direction_light=False: (
                messages.append((message, apply_direction_light)) or True
            ),
            "log_to_file": lambda *_args, **_kwargs: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        return installed["_market_regime_notify_trade_window_start"], messages, state

    def test_kor_start_uses_last_previously_confirmed_state_once_per_day(self):
        prior = {
            "direction": "BULLISH", "status": "READY", "score": 24.5,
            "confidence": 80.0, "last_source_key": "kor-bar-before-start",
        }
        now = datetime(2026, 12, 3, 10, 29, tzinfo=KST)
        notify, messages, state = self.make_notifier(
            now, {"KOR": prior, "USA": None}
        )

        self.assertFalse(notify("KOR", now))
        self.assertEqual(messages, [])

        now = datetime(2026, 12, 3, 10, 30, tzinfo=KST)
        self.assertTrue(notify("KOR", now))
        self.assertEqual(len(messages), 1)
        message, apply_light = messages[0]
        self.assertFalse(apply_light)
        self.assertTrue(message.startswith("🟢 [KOR] [SESSION] [DECISION ENGINE] START"))
        self.assertIn("이전 확정 방향: 🟢 BULLISH", message)
        self.assertIn("KST 10:30~15:20", message)
        self.assertEqual(state["trade_window_alerts"]["KOR"], "2026-12-03")

        self.assertFalse(notify("KOR", datetime(2026, 12, 3, 10, 31, tzinfo=KST)))
        self.assertEqual(len(messages), 1)

    def test_usa_start_reports_previous_neutral_state(self):
        prior = {
            "direction": "NEUTRAL", "status": "READY", "score": 3.2,
            "confidence": 48.0, "last_source_key": "usa-bar-before-start",
        }
        now = datetime(2026, 12, 3, 12, 0, tzinfo=KST)
        notify, messages, state = self.make_notifier(
            now, {"KOR": None, "USA": prior}
        )

        self.assertTrue(notify("USA", now))
        self.assertEqual(len(messages), 1)
        message, _ = messages[0]
        self.assertTrue(message.startswith("🟡 [USA] [SESSION] [DECISION ENGINE] START"))
        self.assertIn("이전 확정 방향: 🟡 NEUTRAL", message)
        self.assertIn("KST 12:00~익일 05:50", message)
        self.assertEqual(state["trade_window_alerts"]["USA"], "2026-12-03")

    def test_first_run_falls_back_to_engine_last_result_before_tick(self):
        now = datetime(2026, 12, 3, 10, 30, tzinfo=KST)
        prior = {
            "status": "PARTIAL", "direction": "BEARISH", "score": -18.2,
            "confidence": 70.0, "data_key": "previous-kor-sample",
        }
        notify, messages, _state = self.make_notifier(
            now, {"KOR": None, "USA": None}, last_result=prior
        )

        self.assertTrue(notify("KOR", now))
        self.assertIn("이전 확정 방향: 🔴 BEARISH", messages[0][0])

    def test_missing_prior_usable_state_is_reported_as_wait_not_fake_neutral(self):
        now = datetime(2026, 12, 3, 10, 30, tzinfo=KST)
        notify, messages, _state = self.make_notifier(now)

        self.assertTrue(notify("KOR", now))
        self.assertTrue(messages[0][0].startswith("⚪ [KOR] [SESSION] [DECISION ENGINE] START"))
        self.assertIn("이전 확정 방향: ⚪ WAIT", messages[0][0])
        self.assertIn("DATA_WAIT", messages[0][0])

    def test_runtime_checks_start_alert_before_scoring_new_sample(self):
        source = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        kor_start = source.index('def _market_regime_kor_tick(')
        kor_end = source.index('def _market_regime_usa_tick(', kor_start)
        kor_tick = source[kor_start:kor_end]
        self.assertLess(
            kor_tick.index('_market_regime_notify_trade_window_start("KOR"'),
            kor_tick.index("result = _market_regime_kor_result("),
        )

        usa_start = source.index('def _market_regime_usa_tick(')
        usa_end = source.index('def usa_market_regime_thread(', usa_start)
        usa_tick = source[usa_start:usa_end]
        self.assertLess(
            usa_tick.index('_market_regime_notify_trade_window_start("USA"'),
            usa_tick.index("snapshot = _market_regime_fetch_usa_snapshot("),
        )


if __name__ == "__main__":
    unittest.main()
