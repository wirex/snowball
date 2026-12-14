"""Regression tests for retired settings and orphaned USA event gating."""
from pathlib import Path
from server_runtime_source import load_server_runtime_source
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
    "STOCKDATA_API_KEY",
)


class RetiredRiskSettingCleanupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_runtime_source()
        cls.orders = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
        cls.telegram = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")
        cls.runtime = "\n".join((cls.server, cls.orders, cls.telegram))

    def test_retired_settings_are_not_consumed_by_active_runtime(self):
        for key in RETIRED_SETTINGS:
            with self.subTest(key=key):
                self.assertNotIn(key, self.runtime)

    def test_unused_setting_sheet_keys_are_removed(self):
        self.assertNotIn('"MARKET_TYPE": "AUTO"', self.server)
        self.assertNotIn('if "MARKET_TYPE" in row:', self.server)
        self.assertNotIn('row["MARKET_TYPE"]', self.server)
        self.assertNotIn('"SIGNAL_CONFIRM_COUNT": 2', self.server)
        self.assertNotIn('if "SIGNAL_CONFIRM_COUNT" in row:', self.server)
        self.assertNotIn('row["SIGNAL_CONFIRM_COUNT"]', self.server)
        # USA-specific confirmation controls are separate and remain active.
        self.assertIn('"USA_PREMARKET_SIGNAL_CONFIRM_COUNT": 3', self.server)
        self.assertIn('"USA_REGULAR_SIGNAL_CONFIRM_COUNT": 2', self.server)
        # MARKET_TYPE remains only as a legacy TRADING header migration label.
        self.assertIn('str(header_values[2] or "").strip().upper() == "MARKET_TYPE"', self.server)

    def test_dual_market_monitor_setting_remains_active(self):
        self.assertIn('"DUAL_MARKET_MONITOR_ENABLED": True', self.server)
        self.assertIn('if "DUAL_MARKET_MONITOR_ENABLED" in row', self.server)
        self.assertIn('normalize_sheet_current_mode(', self.server)
        self.assertIn('if bool(LIVE_CONFIG.get("DUAL_MARKET_MONITOR_ENABLED", True)):', self.server)
        self.assertIn("resolve_dual_market_auto_mode", self.server)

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
        server_version_line = next(
            line for line in self.server.splitlines()
            if line.startswith('VERSION = "')
        )
        version = server_version_line.split('"')[1]
        self.assertIn(f"# Version: {version}", self.server)
        self.assertIn(f'VERSION = "{version}"', self.server)
        self.assertIn(f'VERSION = "{version}"', decision)
        self.assertIn(f'VERSION = "{version}"', forecast)

if __name__ == "__main__":
    unittest.main()
