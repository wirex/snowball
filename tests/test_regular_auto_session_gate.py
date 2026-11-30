"""Tests for the temporary regular-session-only AUTO order policy."""
import ast
import unittest
from datetime import datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

from usa_market_time import usa_session_from_kst


ROOT = Path(__file__).resolve().parents[1]
SERVER_SOURCE = (ROOT / "server.py").read_text(encoding="utf-8")
ORDER_SOURCE = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
KST = ZoneInfo("Asia/Seoul")
NEW_YORK = ZoneInfo("America/New_York")


def _load_session_gate():
    tree = ast.parse(SERVER_SOURCE)
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "is_regular_auto_trade_session"
    )
    namespace = {
        "AUTO_TRADE_REGULAR_SESSION_ONLY": True,
        "CURRENT_MODE": "KOR",
        "LIVE_CONFIG": {"CURRENT_MODE": "KOR"},
        "KOR_HOLIDAYS": {"2026-12-25"},
        "USA_HOLIDAYS": {"2026-11-26"},
        "ZoneInfo": ZoneInfo,
        "dtime": dtime,
        "is_observation_mode": lambda: False,
        "_as_kst_datetime": lambda value=None: (
            value.replace(tzinfo=KST)
            if isinstance(value, datetime) and value.tzinfo is None
            else value.astimezone(KST)
            if isinstance(value, datetime)
            else datetime(2026, 11, 26, 12, 0, tzinfo=KST)
        ),
        "get_usa_session": usa_session_from_kst,
        "log_event_keepalive": lambda *args, **kwargs: None,
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]), "server.py", "exec"), namespace)
    return namespace


class RegularAutoSessionGateTests(unittest.TestCase):
    def setUp(self):
        self.namespace = _load_session_gate()
        self.gate = self.namespace["is_regular_auto_trade_session"]

    def kst(self, year, month, day, hour, minute=0):
        return datetime(year, month, day, hour, minute, tzinfo=KST)

    def ny(self, year, month, day, hour, minute=0):
        return datetime(year, month, day, hour, minute, tzinfo=NEW_YORK).astimezone(KST)

    def test_kor_allows_only_regular_hours(self):
        self.assertTrue(self.gate("KOR", "BUY", self.kst(2026, 11, 26, 9, 0)))
        self.assertTrue(self.gate("KOR", "SELL", self.kst(2026, 11, 26, 15, 29)))
        self.assertFalse(self.gate("KOR", "BUY", self.kst(2026, 11, 26, 8, 59)))
        self.assertFalse(self.gate("KOR", "SELL", self.kst(2026, 11, 26, 15, 30)))

    def test_kor_weekends_and_holidays_are_blocked(self):
        self.assertFalse(self.gate("KOR", "BUY", self.kst(2026, 11, 28, 10, 0)))
        self.assertFalse(self.gate("KOR", "BUY", self.kst(2026, 12, 25, 10, 0)))

    def test_usa_allows_only_new_york_regular_hours(self):
        self.assertFalse(self.gate("USA", "BUY", self.ny(2026, 11, 25, 9, 29)))
        self.assertTrue(self.gate("USA", "BUY", self.ny(2026, 11, 25, 9, 30)))
        self.assertTrue(self.gate("USA", "SELL", self.ny(2026, 11, 25, 15, 59)))
        self.assertFalse(self.gate("USA", "SELL", self.ny(2026, 11, 25, 16, 0)))

    def test_usa_day_premarket_after_hours_weekends_and_holidays_are_blocked(self):
        self.assertFalse(self.gate("USA", "BUY", self.ny(2026, 11, 25, 4, 30)))
        self.assertFalse(self.gate("USA", "BUY", self.kst(2026, 11, 26, 10, 30)))  # KIS DAY
        self.assertFalse(self.gate("USA", "BUY", self.ny(2026, 11, 25, 16, 30)))
        self.assertFalse(self.gate("USA", "BUY", self.ny(2026, 11, 28, 10, 0)))
        self.assertFalse(self.gate("USA", "BUY", self.ny(2026, 11, 26, 10, 0)))  # Thanksgiving

    def test_observation_mode_blocks_even_during_regular_session(self):
        self.namespace["is_observation_mode"] = lambda: True
        self.assertFalse(self.gate("KOR", "BUY", self.kst(2026, 11, 26, 10, 0)))

    def test_temporary_switch_can_restore_previous_all_session_policy(self):
        self.namespace["AUTO_TRADE_REGULAR_SESSION_ONLY"] = False
        self.assertTrue(self.gate("USA", "BUY", self.ny(2026, 11, 25, 4, 30)))

    def test_final_order_gate_does_not_allow_market_close_bypass(self):
        start = ORDER_SOURCE.index("def _execute_order_impl(")
        end = ORDER_SOURCE.index("def execute_order(", start)
        implementation = ORDER_SOURCE[start:end]
        gate_start = implementation.index("# 10.21.14: 자동주문은 세션별")
        gate_end = implementation.index("# 관망 모드 최우선 차단", gate_start)
        gate_source = implementation[gate_start:gate_end]
        self.assertIn("not is_manual", gate_source)
        self.assertIn("not is_regular_auto_trade_session(mode, side)", gate_source)
        self.assertNotIn("and not is_market_close", gate_source)


if __name__ == "__main__":
    unittest.main()
