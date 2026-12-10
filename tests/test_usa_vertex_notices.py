"""Telegram-only notices for confirmed Vertex Detection V2 inverse-pivot highs."""
import time
import unittest

from market_regime_runtime import install_market_regime_runtime


STRATEGY_ID = "VERTEX_DETECTION_V2"
BASE_TS = 1_800_000_000


class UsaVertexNoticeTests(unittest.TestCase):

    def test_vertex_observer_notices_bypass_usa_gap_and_open_warmup_suppression(self):
        root = __import__("pathlib").Path(__file__).resolve().parents[1]
        source = (root / "server.py").read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        end = source.index("\ndef ", start + 1)
        sender = source[start:end]

        self.assertIn("or _telegram_usa_vertex_notice", sender)
        gap_start = sender.index("if (\n        _telegram_usa_gap")
        gap_end = sender.index("# 10.21.02:", gap_start)
        self.assertIn("and not _telegram_usa_vertex_notice", sender[gap_start:gap_end])

        warmup_start = sender.index("if (\n        is_market_opening_warmup_active")
        warmup_end = sender.index("token = CONFIG.get", warmup_start)
        self.assertIn("and not _telegram_usa_vertex_notice", sender[warmup_start:warmup_end])

    def test_runtime_installer_exports_soxl_bar_age_setting(self):
        import market_regime_runtime as runtime

        installed = runtime.install_market_regime_runtime({})
        self.assertEqual(
            installed["USA_VERTEX_SOXL_MAX_BAR_AGE_SEC"],
            runtime.USA_VERTEX_SOXL_MAX_BAR_AGE_SEC,
        )
        self.assertNotIn("USA_VERTEX_SOXX_MAX_BAR_AGE_SEC", installed)

    def _runtime(self):
        messages = []
        logs = []

        def sender(message, **kwargs):
            messages.append((message, kwargs))
            return True

        namespace = {
            "send_telegram_message": sender,
            "log_to_file": logs.append,
            "_market_regime_state_save": lambda: True,
            "fetch_current_price": (
                lambda ticker, mode=None: 45.67
                if ticker == "SOXL" and mode == "USA" else 0.0
            ),
            "USA_LIVE_QUOTE": {
                "SOXL": {
                    "price": 45.67,
                    "prior_close": 44.55,
                    "day_change_pct": 2.51,
                    "ts": time.time(),
                }
            },
        }
        installed = install_market_regime_runtime(namespace)
        return (
            installed["_market_regime_notify_usa_vertex_detection"],
            messages,
            logs,
        )

    @staticmethod
    def _signal(
        *,
        direction="BEARISH",
        direction_changed=True,
        entry_direction=None,
        pivot_number=1,
    ):
        previous = {
            "index": 12,
            "timestamp": BASE_TS + 12 * 60,
            "price": 133.54,
        }
        latest = {
            "index": 22 + pivot_number,
            "timestamp": BASE_TS + (22 + pivot_number) * 60,
            "price": (
                132.90 - (pivot_number * 0.05)
                if direction == "BEARISH"
                else 134.10 + (pivot_number * 0.05)
            ),
        }
        key = (
            f"VERTEX:{previous['timestamp']}:{previous['price']:.8f}>"
            f"{latest['timestamp']}:{latest['price']:.8f}"
        )
        if entry_direction is None:
            entry_direction = direction if direction_changed else ""
        return {
            "market_direction": direction,
            "entry_direction": entry_direction,
            "trade_signal": {
                "status": "READY",
                "strategy_id": STRATEGY_ID,
                "source_key": f"SOXL:{latest['timestamp'] + 60}",
            },
            "vertex": {
                "new_vertex": True,
                "direction_changed": direction_changed,
                "entry_direction": entry_direction,
                "previous_pivot_high": previous,
                "latest_pivot_high": latest,
                "pivot_key": key,
                "high_change_pct": (
                    (latest["price"] / previous["price"] - 1.0) * 100.0
                ),
                "diagnostic": (
                    f"INVERSE PIVOT {previous['price']:.4f} -> "
                    f"{latest['price']:.4f}"
                ),
            },
        }

    def test_bootstrap_direction_sends_baseline_notice_without_buy(self):
        notify, messages, _logs = self._runtime()
        state = {}
        signal = self._signal(
            direction="BEARISH",
            direction_changed=False,
            entry_direction="",
        )
        signal["vertex"]["new_vertex"] = False
        signal["vertex"]["bootstrap"] = True

        self.assertTrue(notify(signal, state))
        self.assertEqual(len(messages), 1)
        self.assertIn("최초 역피봇 기준 방향 설정", messages[0][0])
        self.assertIn("초기 기준점 등록, 신규 매수 신호 아님", messages[0][0])
        self.assertNotIn("SOXS 매수(BUY)", messages[0][0])

    def test_startup_restore_notice_is_not_blocked_by_pivot_event_dedup(self):
        notify, messages, _logs = self._runtime()
        signal = self._signal(
            direction="BEARISH",
            direction_changed=False,
            entry_direction="",
        )
        signal["vertex"]["new_vertex"] = False
        state = {"last_vertex_notice_key": signal["vertex"]["pivot_key"]}

        self.assertTrue(notify(signal, state, startup_restore=True))
        self.assertEqual(len(messages), 1)
        self.assertIn("재시작 후 마지막 확정 방향 복원", messages[0][0])
        self.assertIn("재시작 복원", messages[0][0])
        self.assertEqual(state["last_vertex_notice_key"], signal["vertex"]["pivot_key"])

    def test_false_sender_result_is_logged_and_does_not_consume_pivot_dedup(self):
        logs = []
        namespace = {
            "send_telegram_message": lambda *_args, **_kwargs: False,
            "log_to_file": logs.append,
            "_market_regime_state_save": lambda: True,
        }
        installed = install_market_regime_runtime(namespace)
        notify = installed["_market_regime_notify_usa_vertex_detection"]
        state = {}
        signal = self._signal()

        self.assertFalse(notify(signal, state))
        self.assertNotIn("last_vertex_notice_key", state)
        self.assertTrue(any("Telegram 미전송" in item for item in logs))

    def test_confirmed_direction_reversal_suppresses_duplicate_observer_notice(self):
        notify, messages, _logs = self._runtime()
        state = {}
        signal = self._signal(direction="BEARISH", direction_changed=True)
        signal["vertex"].update({
            "breakout_confirmed": True,
            "trigger_type": "SUPPORT_BREAKDOWN",
            "breakout_level": 132.0,
        })
        signal["trade_signal"]["entry"] = {
            "direction": "BEARISH",
            "ticker": "SOXS",
        }

        self.assertFalse(notify(signal, state))
        self.assertEqual(messages, [])
        self.assertNotIn("last_vertex_notice_key", state)

    def test_new_lower_vertex_announces_bearish_and_deduplicates(self):
        notify, messages, logs = self._runtime()
        state = {}
        signal = self._signal()

        self.assertTrue(notify(signal, state))
        self.assertEqual(len(messages), 1)
        message, kwargs = messages[0]
        self.assertFalse(kwargs["apply_direction_light"])
        self.assertIn("[USA] [VERTEX DETECTION] BEARISH", message)
        self.assertIn("VERTEX_DETECTION_V2", message)
        self.assertIn("이전 역피봇 고점: 133.5400", message)
        self.assertIn("새 역피봇 고점: 132.8500", message)
        self.assertIn("SOXS 매수(BUY)", message)
        self.assertNotIn("HH/HL", message)
        self.assertNotIn("LH/LL", message)
        self.assertNotIn("BOS", message)
        self.assertNotIn("VIXY", message)
        self.assertNotIn("SOXL 현재가", message)

        self.assertFalse(notify(signal, state))
        self.assertEqual(len(messages), 1)
        self.assertTrue(logs)

    def test_first_new_bullish_vertex_after_bootstrap_announces_first_soxl_buy(self):
        notify, messages, _logs = self._runtime()
        state = {}
        signal = self._signal(
            direction="BULLISH",
            direction_changed=False,
            entry_direction="BULLISH",
        )
        self.assertTrue(notify(signal, state))
        self.assertEqual(len(messages), 1)
        self.assertIn("복원된 BULLISH 방향의 첫 진입 신호", messages[0][0])
        self.assertIn("SOXL 매수(BUY)", messages[0][0])

    def test_same_direction_new_vertex_notifies_without_another_buy(self):
        notify, messages, _logs = self._runtime()
        state = {}
        first = self._signal(direction="BULLISH", direction_changed=True)
        self.assertTrue(notify(first, state))

        second = self._signal(
            direction="BULLISH",
            direction_changed=False,
            entry_direction="",
            pivot_number=2,
        )
        self.assertTrue(notify(second, state))
        self.assertEqual(len(messages), 2)
        self.assertIn("BULLISH 유지", messages[1][0])
        self.assertIn("같은 방향 추가 매수 없음", messages[1][0])
        self.assertNotIn("SOXL 매수(BUY)", messages[1][0])


if __name__ == "__main__":
    unittest.main()
