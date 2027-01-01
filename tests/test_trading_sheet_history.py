"""Regression checks for BOS direction and actual trade history publication."""
import re
import unittest
from pathlib import Path
from server_runtime_source import load_server_runtime_source


ROOT = Path(__file__).resolve().parents[1]


def _load_helper(source, name):
    start = source.index(f"def {name}(")
    end = source.find("\ndef ", start + 1)
    block = source[start:end if end >= 0 else None]
    namespace = {"re": re}
    exec(compile(block, f"telegram_notification_runtime.py::{name}", "exec"), namespace)
    return namespace[name]


class TestTradeSignalOnlyTradingSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_runtime_source()
        cls.notification = (
            ROOT / "telegram_notification_runtime.py"
        ).read_text(encoding="utf-8")
        cls.telegram_commands = (
            ROOT / "telegram_commands_runtime.py"
        ).read_text(encoding="utf-8")
        cls.official_status = staticmethod(_load_helper(
            cls.notification, "_is_telegram_official_direction_status"
        ))
        cls.official_sheet = staticmethod(_load_helper(
            cls.notification, "_is_official_direction_sheet_row"
        ))
        cls.trade_row = staticmethod(_load_helper(
            cls.notification, "_is_trade_signal_sheet_row"
        ))
        cls.command_row = staticmethod(_load_helper(
            cls.notification, "_is_telegram_trade_command_sheet_row"
        ))
        cls.version_row = staticmethod(_load_helper(
            cls.notification, "_is_system_version_sheet_row"
        ))

        start = cls.notification.index("def log_to_sheet_col(")
        end = cls.notification.find("\ndef ", start + 1)
        cls.sheet_logger = cls.notification[start:end if end >= 0 else None]

    def test_bos_official_direction_passes_telegram_and_sheet_filters(self):
        messages = (
            "🟢 [KOR] [DIRECTION] [KOR_BOS_3M_ONLY_V1] 공식 방향: BULLISH",
            "🔴 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: BEARISH",
            "🟡 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: WAIT",
        )
        for message in messages:
            with self.subTest(message=message):
                self.assertTrue(self.official_status(message))
                self.assertTrue(self.official_sheet(message))

    def test_legacy_score_and_vertex_titles_are_not_official_direction_rows(self):
        rejected = (
            "🟡 [USA] [DIRECTION] [DECISION ENGINE] 총점 -8.68/100",
            "🔴 [USA] [VERTEX DETECTION SIGNAL] BEARISH",
            "🟢 [USA] [SOXL SIGNAL] BULLISH",
            "🟢 [USA] [STR V1.1 SIGNAL] BULLISH",
        )
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.official_status(message))
                self.assertFalse(self.official_sheet(message))

    def test_only_actual_buy_sell_order_events_enter_trade_history(self):
        accepted = (
            "🟢 [KOR] [매매] BUY 069500\n• 알고리즘: KOR_BOS_3M_ONLY_V1",
            "🔴 [USA] [매매] SELL SOXL\n• 알고리즘: USA_BOS_3M_ONLY_V1",
        )
        rejected = (
            "🟡 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: WAIT",
            "🟢 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: BULLISH",
            "🟢 [USA] [VERTEX DETECTION SIGNAL] BULLISH\n• 알고리즘: VERTEX_DETECTION_V3",
            "🟢 [USA] [SOXL SIGNAL] BULLISH\n• 알고리즘: VERTEX_DETECTION_V3",
            "🟢 [USA] [매매] BUY",
            "📤 [ORDER REQUEST] USA AUTO BUY SOXL 1주",
        )
        for message in accepted:
            with self.subTest(message=message):
                self.assertTrue(self.trade_row(message))
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.trade_row(message))

    def test_sheet_logger_accepts_official_direction_trade_command_and_version_rows(self):
        self.assertIn("is_trade_signal_row = _is_trade_signal_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("is_system_version_row = _is_system_version_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("is_telegram_trade_command_row = _is_telegram_trade_command_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("_is_official_direction_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("is_direction_row", self.sheet_logger)
        self.assertIn("or is_start_direction_row", self.sheet_logger)
        self.assertIn("return False", self.sheet_logger)

    def test_startup_direction_notice_is_not_a_trade_event(self):
        message = (
            "✅ [USA] [SYSTEM RESTART] [STARTUP DIRECTION] 재시작 완료\n"
            "• 공식 엔진 출처: USA_BOS_3M_ONLY_V1"
        )
        self.assertFalse(self.trade_row(message))
        self.assertTrue(self.official_sheet(
            "🔴 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: BEARISH"
        ))
        self.assertIn("is_start_direction_row = bool(", self.sheet_logger)

    def test_auto_toggle_commands_are_audited_but_status_queries_are_not(self):
        accepted = (
            "🕹️ [USA] [TRADE COMMAND] /auto on",
            "🕹️ [KOR] [TRADE COMMAND] /auto off",
        )
        rejected = (
            "🕹️ [USA] [TRADE COMMAND] /auto1 on",
            "🕹️ [USA] [TRADE COMMAND] /auto2 off",
            "🕹️ [USA] [TRADE COMMAND] /status",
        )
        for message in accepted:
            self.assertTrue(self.command_row(message))
        for message in rejected:
            self.assertFalse(self.command_row(message))
        self.assertIn('cmd in {"/auto1", "/auto2"}', self.telegram_commands)

    def test_exact_startup_banner_is_the_only_version_system_row(self):
        self.assertTrue(self.version_row(
            "🚀 [SYSTEM] [MARKET=USA] Starting SnowBall Engine Control System (1.01.03)..."
        ))
        self.assertFalse(self.version_row("[SYSTEM] SnowBall Engine 시작 | VERSION=1.01.03"))

    def test_source_version_matches_the_release_header(self):
        version_line = next(
            line for line in self.server.splitlines()
            if line.startswith('VERSION = "')
        )
        version = version_line.split('"')[1]
        self.assertEqual(version, "1.01.03")
        self.assertIn(f"# Version: {version}", self.server.splitlines()[:10])
        for path in ("forecast_engine.py", "market_regime_runtime.py",
                     "strategy_plugin.py", "trading_strategy.py",
                     "telegram_notification_runtime.py"):
            source = (ROOT / path).read_text(encoding="utf-8")
            self.assertIn(f'VERSION = "{version}"', source)


if __name__ == "__main__":
    unittest.main()
