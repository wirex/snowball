"""Regression tests for retired settings and orphaned USA event gating."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

RETIRED_SETTINGS = (
    "MAX_CONSECUTIVE_LOSS",
    "USA_SOXX_ORB_MAX_DAILY_STOPS",
    "USA_SOXX_ORB_STOP_COOLDOWN_MINUTES",
    "USA_SOXX_ORB_EVENT_BLACKOUT_ENABLED",
    "USA_SOXX_ORB_EVENT_BLACKOUTS",
    "FAST_STOCH_K_PERIOD",
    "FAST_STOCH_D_PERIOD",
    "FAST_STOCH_OVERSOLD",
    "FAST_STOCH_OVERBOUGHT",
)


class RetiredRiskSettingCleanupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.orders = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
        cls.telegram = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")
        cls.runtime = "\n".join((cls.server, cls.orders, cls.telegram))

    def test_retired_settings_are_not_consumed_by_active_runtime(self):
        for key in RETIRED_SETTINGS:
            with self.subTest(key=key):
                self.assertNotIn(key, self.runtime)

    def test_orphaned_usa_event_blackout_callback_is_removed(self):
        self.assertNotIn("_usa_soxx_orb_current_event_blackout", self.runtime)
        self.assertNotIn("USA_EVENT_BLACKOUT_ORDER_", self.orders)

    def test_live_account_and_execution_safeguards_remain(self):
        for key in (
            "MAX_DAILY_LOSS_PERCENT",
            "MAX_DAILY_TRADES",
            "STOP_LOSS_COOLDOWN_SEC",
            "HARD_STOP_PERCENT_USA",
        ):
            with self.subTest(key=key):
                self.assertIn(key, self.server)
        self.assertIn("RAPID_MOVE_GUARD", self.server + self.orders)
        self.assertIn("EMA520_WHIPSAW", self.server + self.orders)
        self.assertIn("PREFLIGHT_ENABLED", self.server)

    def test_consecutive_loss_counter_remains_statistical_only(self):
        self.assertIn("CONSECUTIVE_LOSS_COUNT", self.server)
        self.assertIn("연속 손실 누적 카운터", self.telegram)
        self.assertNotIn(" / {max_c}", self.telegram)

    def test_decision_engine_fill_message_no_longer_says_stochastic(self):
        self.assertIn("DECISION ENGINE 실제 매수 체결 확인", self.server)
        self.assertNotIn("STOCH 실제 매수 체결 확인", self.server)

    def test_runtime_versions_are_synchronized(self):
        decision = (ROOT / "decision_engine.py").read_text(encoding="utf-8")
        forecast = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
        self.assertIn('# Version: 12.03.16', self.server)
        self.assertIn('VERSION = "12.03.16"', self.server)
        self.assertIn('VERSION = "12.03.16"', decision)
        self.assertIn('VERSION = "12.03.16"', forecast)


if __name__ == "__main__":
    unittest.main()
