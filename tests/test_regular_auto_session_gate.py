"""AUTO order session/calendar tests using the shared KST trade allow-list."""
import ast
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from trading_time_policy import is_trade_time_allowed
from usa_market_time import usa_session_from_kst

ROOT = Path(__file__).resolve().parents[1]
SERVER_SOURCE = (ROOT / "server.py").read_text(encoding="utf-8")
ORDER_SOURCE = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
KST = ZoneInfo("Asia/Seoul")
NEW_YORK = ZoneInfo("America/New_York")


def _load_session_gate():
    tree = ast.parse(SERVER_SOURCE)
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "is_regular_auto_trade_session")
    namespace = {
        "CURRENT_MODE": "KOR", "LIVE_CONFIG": {"CURRENT_MODE": "KOR"},
        "KOR_HOLIDAYS": {"2026-12-25"}, "USA_HOLIDAYS": {"2026-11-26"},
        "ZoneInfo": ZoneInfo, "is_observation_mode": lambda: False,
        "_as_kst_datetime": lambda value=None: (
            value.replace(tzinfo=KST) if isinstance(value, datetime) and value.tzinfo is None
            else value.astimezone(KST) if isinstance(value, datetime)
            else datetime(2026, 11, 26, 12, 0, tzinfo=KST)
        ),
        "is_trade_time_allowed": is_trade_time_allowed, "get_usa_session": usa_session_from_kst,
        "log_event_keepalive": lambda *args, **kwargs: None,
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]), "server.py", "exec"), namespace)
    return namespace


class RegularAutoSessionGateTests(unittest.TestCase):
    def setUp(self):
        self.namespace = _load_session_gate()
        self.gate = self.namespace["is_regular_auto_trade_session"]

    def kst(self, y, m, d, h, minute=0):
        return datetime(y, m, d, h, minute, tzinfo=KST)

    def ny(self, y, m, d, h, minute=0):
        return datetime(y, m, d, h, minute, tzinfo=NEW_YORK).astimezone(KST)

    def test_kor_allowed_window_boundaries(self):
        self.assertFalse(self.gate("KOR", "BUY", self.kst(2026, 11, 26, 10, 29)))
        self.assertTrue(self.gate("KOR", "BUY", self.kst(2026, 11, 26, 10, 30)))
        self.assertTrue(self.gate("KOR", "SELL", self.kst(2026, 11, 26, 15, 19)))
        self.assertFalse(self.gate("KOR", "SELL", self.kst(2026, 11, 26, 15, 20)))

    def test_kor_weekends_and_holidays_remain_blocked(self):
        self.assertFalse(self.gate("KOR", "BUY", self.kst(2026, 11, 28, 11)))
        self.assertFalse(self.gate("KOR", "BUY", self.kst(2026, 12, 25, 11)))

    def test_usa_window_covers_kis_day_and_overnight_regular_session(self):
        midnight = self.kst(2026, 11, 26, 0)
        before_end = self.kst(2026, 11, 26, 5, 49)
        self.assertEqual(usa_session_from_kst(midnight), "REGULAR")
        self.assertEqual(usa_session_from_kst(before_end), "REGULAR")
        self.assertTrue(self.gate("USA", "BUY", midnight))
        self.assertTrue(self.gate("USA", "SELL", before_end))

    def test_usa_end_exclusive_and_next_day_start_inclusive(self):
        self.assertFalse(self.gate("USA", "BUY", self.kst(2026, 11, 26, 5, 50)))
        self.assertFalse(self.gate("USA", "BUY", self.kst(2026, 11, 26, 23, 59)))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 11, 27, 0)))

    def test_usa_weekends_and_exchange_holidays_remain_blocked(self):
        self.assertFalse(self.gate("USA", "BUY", self.kst(2026, 11, 28, 12)))
        self.assertFalse(self.gate("USA", "BUY", self.ny(2026, 11, 26, 12)))

    def test_observation_mode_still_blocks_auto_orders(self):
        self.namespace["is_observation_mode"] = lambda: True
        self.assertFalse(self.gate("USA", "BUY", self.kst(2026, 11, 25, 12)))

    def test_order_execution_allowlist_is_unconditional_for_manual_and_auto(self):
        start = ORDER_SOURCE.index("# One non-bypassable allow-list for AUTO/manual BUY/SELL, stops and exits.")
        end = ORDER_SOURCE.index("    # 중간호가 주문의 취소 상태가 불확실하면", start)
        block = ORDER_SOURCE[start:end]
        self.assertIn("is_trade_time_allowed(mode, _trade_time_now)", block)
        self.assertIn("return False", block)
        self.assertNotIn("is_manual", block)
        self.assertNotIn('side == "BUY"', block)

    def test_old_order_time_gates_are_removed(self):
        for token in ("usa_auto_trade_blackout_reason","USA_TRADE_BLACKOUT","is_market_opening_warmup_active","1520 <= _kst_hm < 1530"):
            self.assertNotIn(token, ORDER_SOURCE)


if __name__ == "__main__":
    unittest.main()
