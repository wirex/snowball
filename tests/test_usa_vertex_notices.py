"""Non-trade Vertex structure notices stay in file logs; trade events use the trade dispatcher."""
import time
import unittest
from pathlib import Path
from market_regime_runtime import install_market_regime_runtime

STRATEGY_ID = "VERTEX_DETECTION_V3"
BASE_TS = 1_800_000_000


class UsaVertexNoticeTests(unittest.TestCase):
    def _runtime(self):
        messages, logs = [], []
        def sender(message, **kwargs):
            messages.append((message, kwargs))
            return True
        namespace = {"send_telegram_message": sender, "log_to_file": logs.append,
                     "_market_regime_state_save": lambda: True,
                     "fetch_current_price": lambda ticker, mode=None: 45.67 if ticker == "SOXL" and mode == "USA" else 0.0,
                     "USA_LIVE_QUOTE": {"SOXL": {"price": 45.67, "prior_close": 44.55, "day_change_pct": 2.51, "ts": time.time()}}}
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        # Runtime installer rebinds the production state writer into the test
        # namespace; keep this observer-notice test isolated from disk state.
        namespace["_market_regime_state_save"] = lambda: True
        return installed["_market_regime_notify_usa_vertex_detection"], messages, logs

    @staticmethod
    def _signal(*, direction="BEARISH", direction_changed=True, entry_direction=None, pivot_number=1):
        previous = {"index": 12, "timestamp": BASE_TS + 12 * 60, "price": 133.54}
        latest = {"index": 22 + pivot_number, "timestamp": BASE_TS + (22 + pivot_number) * 60,
                  "price": 132.90 - pivot_number * 0.05 if direction == "BEARISH" else 134.10 + pivot_number * 0.05}
        key = f"VERTEX:{previous['timestamp']}:{previous['price']:.8f}>{latest['timestamp']}:{latest['price']:.8f}"
        if entry_direction is None:
            entry_direction = direction if direction_changed else ""
        return {"market_direction": direction,
                "trade_signal": {"status": "READY", "strategy_id": STRATEGY_ID, "source_key": f"SOXL:{latest['timestamp'] + 60}"},
                "vertex": {"new_vertex": True, "direction_changed": direction_changed, "entry_direction": entry_direction,
                           "previous_pivot_high": previous, "latest_pivot_high": latest, "pivot_key": key,
                           "high_change_pct": (latest["price"] / previous["price"] - 1.0) * 100.0,
                           "diagnostic": f"INVERSE PIVOT {previous['price']:.4f} -> {latest['price']:.4f}"}}

    def test_pivot_bootstrap_and_same_direction_notices_are_file_log_only(self):
        notify, messages, logs = self._runtime()
        state = {}
        signal = self._signal(direction="BEARISH", direction_changed=False, entry_direction="")
        signal["vertex"]["new_vertex"] = False
        signal["vertex"]["bootstrap"] = True
        self.assertTrue(notify(signal, state))
        self.assertEqual(messages, [])
        self.assertIn("last_vertex_notice_key", state)
        self.assertTrue(any("VERTEX DETECTION — FILE LOG ONLY" in item for item in logs))
        self.assertTrue(any("최초 피봇 기준 방향 설정" in item for item in logs))
        self.assertFalse(notify(signal, state))

    def test_startup_restore_is_file_log_only(self):
        notify, messages, logs = self._runtime()
        signal = self._signal(direction="BEARISH", direction_changed=False, entry_direction="")
        signal["vertex"]["new_vertex"] = False
        state = {"last_vertex_notice_key": signal["vertex"]["pivot_key"]}
        self.assertTrue(notify(signal, state, startup_restore=True))
        self.assertEqual(messages, [])
        self.assertTrue(any("재시작 후 마지막 확정 방향 복원" in item for item in logs))

    def test_actionable_reversal_has_no_duplicate_observer_notice(self):
        notify, messages, logs = self._runtime()
        signal = self._signal(direction="BEARISH", direction_changed=True)
        signal["vertex"].update({"breakout_confirmed": True, "trigger_type": "INVERSE_PIVOT_CLOSE_BREAKDOWN", "breakout_level": 132.0})
        signal["trade_signal"]["entry"] = {"direction": "BEARISH", "ticker": "SOXS"}
        self.assertFalse(notify(signal, {}))
        self.assertEqual(messages, [])
        self.assertEqual(logs, [])

    def test_structure_notifier_never_calls_telegram_sender(self):
        notify, messages, _logs = self._runtime()
        self.assertTrue(notify(self._signal(), {}))
        self.assertEqual(messages, [])

    def test_usa_startup_uses_pattern_authority_and_only_one_official_signal(self):
        source = (Path(__file__).resolve().parents[1] / "market_regime_runtime.py").read_text(encoding="utf-8")
        startup_start = source.index("def _market_regime_startup_direction_notice(")
        startup_end = source.index("\ndef _market_regime_publish_status(", startup_start)
        startup = source[startup_start:startup_end]
        self.assertIn("STRATEGY_PLUGIN_V1", startup)
        self.assertIn("공식 방향 엔진: USA_BOS_3M_ONLY_V1", startup)
        self.assertIn("완료 3분봉 BOS 단독으로 BULLISH/BEARISH/WAIT를 결정합니다. EMA12/EMA26은 기존 계산을 유지한 참고 진단입니다.", startup)
        self.assertIn("BULLISH=SOXL BUY", startup)
        self.assertIn("BEARISH=SOXS BUY", startup)
        self.assertIn("최종 매매신호: 🟡WAIT", startup)
        self.assertIn('f"✅ [{mode}] [SYSTEM RESTART] [STARTUP DIRECTION]', startup)
        self.assertIn("pending.discard(mode)", startup)

        timing_start = source.index("def _market_regime_notify_direction_change(")
        timing_end = source.find("\ndef ", timing_start + 1)
        timing = source[timing_start:timing_end]
        self.assertIn("direction_source == COMMON_PATTERN_ENGINE_ID", timing)
        self.assertIn("return False", timing)

    def test_startup_direction_notice_uses_common_wait_until_fresh_evaluation(self):
        source = (Path(__file__).resolve().parents[1] / "market_regime_runtime.py").read_text(encoding="utf-8")
        startup_start = source.index("def _market_regime_startup_direction_notice(")
        startup_end = source.index("\ndef _market_regime_publish_status(", startup_start)
        startup = source[startup_start:startup_end]
        self.assertIn("STRATEGY_PLUGIN_V1", startup)
        self.assertIn("최종 매매신호: 🟡WAIT", startup)
        self.assertIn("official_source = COMMON_PATTERN_ENGINE_ID", startup)
        self.assertIn("expected_algorithm = (", startup)
        self.assertIn("algorithm == expected_algorithm", startup)
        self.assertNotIn("accepted_sources", startup)
        self.assertNotIn("완료 5분봉 상승 추세", startup)
        self.assertNotIn("새로 확정된 역피봇 고점", startup)

    def test_runtime_installer_exports_soxl_bar_age_setting(self):
        import market_regime_runtime as runtime
        installed = runtime.install_market_regime_runtime({})
        self.assertEqual(installed["USA_VERTEX_SOXL_MAX_BAR_AGE_SEC"], runtime.USA_VERTEX_SOXL_MAX_BAR_AGE_SEC)
        self.assertEqual(installed["USA_VERTEX_COORDINATOR_ID"], "VERTEX_DIRECTION_COORDINATOR_V1")
        self.assertTrue(callable(installed["default_usa_vertex_coordinator_state"]))
        self.assertNotIn("USA_VERTEX_SOXX_MAX_BAR_AGE_SEC", installed)


if __name__ == "__main__":
    unittest.main()

