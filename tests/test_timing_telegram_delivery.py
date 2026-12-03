import ast
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from market_regime_runtime import install_market_regime_runtime


class TestDecisionEngineTelegramDelivery(unittest.TestCase):
    def test_notifier_requires_strong_confirmed_neutral_score_momentum(self):
        path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(
            item for item in tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name == "_market_regime_notify_direction_change"
        )
        function_source = ast.get_source_segment(source, node)
        self.assertIn('action = "BUY" if direction == "BULLISH" else "SELL"', function_source)
        self.assertIn("telegram_neutral_count", function_source)
        self.assertIn("telegram_neutral_score", function_source)
        self.assertIn("confidence >= 60.0", function_source)
        self.assertIn("abs(delta) < 3.0", function_source)
        self.assertIn("telegram_neutral_candidate_action", function_source)
        self.assertIn("candidate_count < 2", function_source)
        self.assertIn('for core_key in ("QQQ", "SOXX")', function_source)
        self.assertIn('core_row.get("effective_score")', function_source)
        self.assertIn("send_telegram_message(message", function_source)
        self.assertNotIn("is_regular_auto_trade_session", function_source)
        self.assertNotIn("is_trade_time_allowed", function_source)
        self.assertNotIn("get_usa_session", function_source)

    def _timing_notifier_harness(self):
        messages = []
        state = {"notifications": {"USA": {}}}
        fixed_now = datetime(
            2026, 12, 3, 10, 45, tzinfo=timezone(timedelta(hours=9))
        )

        def safe_float(value, default=0.0):
            try:
                return float(value) if value is not None else default
            except (TypeError, ValueError, OverflowError):
                return default

        namespace = {
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_safe_float": safe_float,
            "_market_regime_state_load": lambda: state,
            "_market_regime_state_save": lambda: True,
            "send_telegram_message": (
                lambda message, **kwargs: messages.append(message) or True
            ),
            "log_event_keepalive": lambda *args, **kwargs: None,
            "log_to_file": lambda *args, **kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        raw_notify = installed["_market_regime_notify_direction_change"]

        def notify(mode, result, now_kst=None):
            payload = dict(result)
            core_scores = payload.pop("core_scores", (20.0, 20.0))
            payload.setdefault("details", {
                "factor_rows": {
                    "QQQ": {"effective_score": core_scores[0]},
                    "SOXX": {"effective_score": core_scores[1]},
                }
            })
            return raw_notify(mode, payload, now_kst=now_kst)

        return notify, messages, state, fixed_now

    def test_neutral_timing_rejects_the_recent_score_whipsaw(self):
        notify, messages, _state, now = self._timing_notifier_harness()
        scores = (4.83, -0.98, 6.89, 0.96)
        for index, score in enumerate(scores, start=1):
            sent = notify("USA", {
                "evaluated": True,
                "data_key": f"neutral-{index}",
                "status": "READY",
                "direction": "NEUTRAL",
                "confidence": 60.0,
                "score": score,
            }, now_kst=now)
            self.assertFalse(sent)

        # The score must then fall by at least 3 points on two consecutive
        # distinct completed samples before SELL is confirmed.
        self.assertFalse(notify("USA", {
            "evaluated": True, "data_key": "neutral-5", "status": "READY",
            "direction": "NEUTRAL", "confidence": 60.0, "score": -4.20,
            "core_scores": (-20.0, -15.0),
        }, now_kst=now))
        self.assertTrue(notify("USA", {
            "evaluated": True, "data_key": "neutral-6", "status": "READY",
            "direction": "NEUTRAL", "confidence": 60.0, "score": -8.10,
            "core_scores": (-20.0, -15.0),
        }, now_kst=now))
        self.assertEqual(len(messages), 1)
        self.assertIn("알림 동작: SELL", messages[0])
        self.assertIn("연속 변화=-5.16 → -3.90", messages[0])

    def test_neutral_timing_requires_60_percent_and_three_point_moves(self):
        notify, messages, _state, now = self._timing_notifier_harness()

        def sample(key, score, confidence=60.0):
            return notify("USA", {
                "evaluated": True,
                "data_key": key,
                "status": "READY",
                "direction": "NEUTRAL",
                "confidence": confidence,
                "score": score,
            }, now_kst=now)

        self.assertFalse(sample("n1", 0.0))
        # A 59% sample breaks the run instead of contributing to it.
        self.assertFalse(sample("n2", 4.0, confidence=59.0))
        self.assertFalse(sample("n3", 8.0))
        # Less than 3 points is noise and resets the candidate.
        self.assertFalse(sample("n4", 10.0))
        self.assertFalse(sample("n5", 13.0))
        self.assertTrue(sample("n6", 16.0))
        self.assertEqual(len(messages), 1)
        self.assertIn("알림 동작: BUY", messages[0])
        self.assertIn("방향 합의도: 60%", messages[0])

    def test_usa_neutral_sell_is_blocked_while_qqq_and_soxx_scores_are_bullish(self):
        notify, messages, _state, now = self._timing_notifier_harness()
        for index, score in enumerate((0.0, -4.5, -8.0, -12.0), start=1):
            self.assertFalse(notify("USA", {
                "evaluated": True,
                "data_key": f"bullish-core-{index}",
                "status": "READY",
                "direction": "NEUTRAL",
                "confidence": 65.0,
                "score": score,
                "core_scores": (18.0, 12.0),
            }, now_kst=now))
        self.assertEqual(messages, [])

        # Once both QQQ and SOXX factor scores turn negative, two further
        # consecutive score declines are eligible to confirm SELL.
        self.assertFalse(notify("USA", {
            "evaluated": True, "data_key": "bearish-core-5", "status": "READY",
            "direction": "NEUTRAL", "confidence": 65.0, "score": -16.0,
            "core_scores": (-8.0, -5.0),
        }, now_kst=now))
        self.assertTrue(notify("USA", {
            "evaluated": True, "data_key": "bearish-core-6", "status": "READY",
            "direction": "NEUTRAL", "confidence": 65.0, "score": -20.0,
            "core_scores": (-10.0, -7.0),
        }, now_kst=now))
        self.assertEqual(len(messages), 1)
        self.assertIn("알림 동작: SELL", messages[0])

    def test_bullish_bearish_two_sample_confirmation_is_unchanged(self):
        notify, messages, _state, now = self._timing_notifier_harness()
        for index in (1, 2):
            sent = notify("USA", {
                "evaluated": True,
                "data_key": f"bull-{index}",
                "status": "READY",
                "direction": "BULLISH",
                "confidence": 70.0,
                "score": 25.0,
            }, now_kst=now)
            self.assertEqual(sent, index == 2)
        self.assertEqual(len(messages), 1)
        self.assertIn("알림 동작: BUY", messages[0])

    def test_notifier_runs_from_publisher_but_full_status_is_not_sent(self):
        path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def _market_regime_publish_status(")
        end = source.index("def _market_regime_try_buy(", start)
        publisher = source[start:end]
        self.assertIn("_market_regime_notify_direction_change(", publisher)
        self.assertNotIn("send_telegram_message(", publisher)

    def test_telegram_gate_does_not_allow_session_or_full_status_messages(self):
        path = Path(__file__).resolve().parents[1] / "server.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        gate_start = source.index("    if not (", start)
        gate_end = source.index("    # 11.30.02:", gate_start)
        gate = source[gate_start:gate_end]
        self.assertIn("_manual_command_output", gate)
        self.assertIn("_verified_trade_fill", gate)
        self.assertIn("_telegram_market_timing", gate)
        self.assertNotIn("_telegram_session_boundary", gate)
        self.assertNotIn("_telegram_startup_notice", gate)
        self.assertNotIn("_telegram_decision_status", gate)

    def test_timing_bypasses_regular_open_warmup_and_usa_gap_quiet(self):
        path = Path(__file__).resolve().parents[1] / "server.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        warmup_start = source.index(
            "if (\n        is_market_opening_warmup_active(_opening_warmup_mode)",
            start,
        )
        token_start = source.index("    token = CONFIG.get(\"TELEGRAM_TOKEN\")", warmup_start)
        warmup = source[warmup_start:token_start]
        self.assertIn("and not _telegram_market_timing", warmup)
        gap_start = source.index("    if (\n        _telegram_usa_gap", start)
        gap_end = source.index("    # 10.21.02:", gap_start)
        gap = source[gap_start:gap_end]
        self.assertIn("and not _telegram_market_timing", gap)

    def test_session_notices_are_sheet_only(self):
        path = Path(__file__).resolve().parents[1] / "server.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def notify_market_session_boundaries():")
        end = source.index("def is_usa_open_warmup_active", start)
        notice = source[start:end]
        self.assertNotIn("send_telegram_message(", notice)
        self.assertIn('for channel in ("SHEET",):', notice)


if __name__ == "__main__":
    unittest.main()
