"""Tests for AUTO trading across supported USA sessions with overnight holds."""
import ast
import unittest
from datetime import datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

from usa_market_time import usa_auto_trade_blackout_reason, usa_session_from_kst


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
        "usa_auto_trade_blackout_reason": usa_auto_trade_blackout_reason,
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

    def test_usa_allows_buy_and_sell_in_all_supported_sessions(self):
        supported = (
            ("DAY", self.kst(2026, 11, 26, 11, 0)),
            ("PREMARKET", self.ny(2026, 11, 25, 5, 0)),
            ("REGULAR", self.ny(2026, 11, 25, 11, 0)),
            ("AFTER", self.ny(2026, 11, 25, 16, 30)),
        )
        for expected_session, stamp in supported:
            with self.subTest(session=expected_session):
                self.assertEqual(usa_session_from_kst(stamp), expected_session)
                self.assertTrue(self.gate("USA", "BUY", stamp))
                self.assertTrue(self.gate("USA", "SELL", stamp))

    def test_usa_kis_gap_engine_pause_weekends_and_holidays_are_blocked(self):
        # The KIS AFTER→DAY gap has no supported overseas-stock order session.
        self.assertEqual(usa_session_from_kst(self.ny(2026, 11, 25, 17, 30)), "GAP")
        self.assertFalse(self.gate("USA", "BUY", self.ny(2026, 11, 25, 17, 30)))
        self.assertFalse(self.gate("USA", "SELL", self.ny(2026, 11, 25, 17, 30)))

        # The old fixed 17:00~18:00 KST analysis pause is removed.
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 11, 25, 17, 30)))
        self.assertTrue(self.gate("USA", "SELL", self.kst(2026, 11, 25, 17, 30)))

        self.assertFalse(self.gate("USA", "BUY", self.ny(2026, 11, 28, 12, 0)))
        self.assertFalse(self.gate("USA", "BUY", self.ny(2026, 11, 26, 12, 0)))  # Thanksgiving

        # DAY uses the KST weekday calendar; KOR-listed holiday blocks its DAY session.
        self.assertFalse(self.gate("USA", "BUY", self.kst(2026, 12, 25, 11, 0)))

    def test_usa_central_blackout_timetable_blocks_buy_and_sell(self):
        blocked = (
            self.kst(2026, 11, 25, 7, 0),       # KST AFTER->DAY gap
            self.kst(2026, 11, 25, 11, 20),     # KST midday window
            self.ny(2026, 11, 25, 8, 30),       # NY one hour before regular open
            self.ny(2026, 11, 25, 10, 0),       # NY one hour after regular open
        )
        for stamp in blocked:
            with self.subTest(stamp=stamp):
                self.assertFalse(self.gate("USA", "BUY", stamp))
                self.assertFalse(self.gate("USA", "SELL", stamp))

        # Window ends are exclusive. KST 07:00~10:00 is blocked, but 10:00 is not.
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 11, 25, 10, 0)))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 11, 25, 12, 20)))
        # NY 08:30~10:30 is blocked; 10:30 is available (subject to session/data).
        self.assertTrue(self.gate("USA", "BUY", self.ny(2026, 11, 25, 10, 30)))

    def test_observation_mode_blocks_even_during_supported_usa_session(self):
        self.namespace["is_observation_mode"] = lambda: True
        self.assertFalse(self.gate("USA", "BUY", self.ny(2026, 11, 25, 10, 0)))

    def test_usa_blackout_gate_is_non_bypassable_for_manual_and_risk_orders(self):
        start = ORDER_SOURCE.index("# The USA blackout timetable blocks EVERY new order")
        end = ORDER_SOURCE.index("# General automatic orders also require", start)
        gate = ORDER_SOURCE[start:end]

        # A blackout match always returns before any KIS order request; there is no
        # manual, hard-stop, range-guard, reversal, or market-close bypass.
        self.assertIn("if _usa_blackout_reason:", gate)
        self.assertIn("return False", gate)
        self.assertNotIn("_usa_emergency_exit", gate)
        self.assertNotIn("and not is_manual", gate)
        self.assertNotIn("is_range_guard", gate)
        self.assertNotIn("is_market_close", gate)
        self.assertNotIn("is_early_reversal_exit", gate)

    def test_stop_loss_worker_defers_risk_orders_during_usa_blackout(self):
        start = SERVER_SOURCE.index("def _execute_stop_loss_order(")
        end = SERVER_SOURCE.index("# ==============================================================================", start)
        stop_source = SERVER_SOURCE[start:end]

        self.assertIn("usa_auto_trade_blackout_reason(_stop_now_kst)", stop_source)
        self.assertIn("USA RISK ORDER PAUSE", stop_source)
        self.assertIn("return False", stop_source)
        self.assertLess(
            stop_source.index("usa_auto_trade_blackout_reason(_stop_now_kst)"),
            stop_source.index("STOP_LOSS_IN_PROGRESS = True"),
        )

    def test_regular_only_override_was_removed(self):
        self.assertNotIn("AUTO_TRADE_REGULAR_SESSION_ONLY", SERVER_SOURCE)

    def test_final_order_gate_keeps_session_authorization_but_no_usa_close_cutoff(self):
        start = ORDER_SOURCE.index("def _execute_order_impl(")
        end = ORDER_SOURCE.index("def execute_order(", start)
        implementation = ORDER_SOURCE[start:end]

        self.assertIn("not is_regular_auto_trade_session(mode, side)", implementation)
        close_start = implementation.index("# KOR retains its final 10-minute BUY/SELL guard.")
        close_end = implementation.index("max_day_tr =", close_start)
        close_source = implementation[close_start:close_end]
        self.assertIn('mode == "KOR"', close_source)
        self.assertNotIn("is_usa_after_market_close_window_kst", close_source)
        self.assertNotIn("is_usa_daymarket_close_window_kst", close_source)


if __name__ == "__main__":
    unittest.main()
