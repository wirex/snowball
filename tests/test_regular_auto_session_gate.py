"""AUTO order calendar/session and worksheet-window regression tests."""
import ast
import unittest
from datetime import datetime, time as dtime, timedelta
from pathlib import Path
from server_runtime_source import load_server_runtime_source
from zoneinfo import ZoneInfo

from trading_time_policy import (
    get_trade_allowed_windows,
    is_trade_time_allowed,
    parse_trade_time_value,
)
from usa_market_time import usa_session_from_kst

ROOT = Path(__file__).resolve().parents[1]
SERVER_SOURCE = load_server_runtime_source()
ORDER_SOURCE = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
KST = ZoneInfo("Asia/Seoul")
NEW_YORK = ZoneInfo("America/New_York")

KOR_HOLIDAYS = [
    "2026-01-01", "2026-02-16", "2026-02-17", "2026-02-18",
    "2026-03-02", "2026-05-05", "2026-05-25", "2026-08-17",
    "2026-09-24", "2026-09-25", "2026-10-05", "2026-10-09",
    "2026-12-25", "2026-12-31",
]
USA_HOLIDAYS = [
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03",
    "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07",
    "2026-11-26", "2026-12-25",
]


def _load_session_gate():
    """Load the production server functions with their required server globals."""
    tree = ast.parse(SERVER_SOURCE)
    wanted = {
        "_as_kst_datetime",
        "_previous_usa_trading_date_for_kis_day",
        "_usa_trade_date_for_session",
        "is_trading_day",
        "get_usa_session",
        "is_regular_auto_trade_session",
    }
    nodes = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in wanted
    ]
    found = {node.name for node in nodes}
    if found != wanted:
        raise AssertionError(f"Missing production session helpers: {sorted(wanted - found)}")

    observation = {"enabled": False}
    namespace = {
        "__builtins__": __builtins__,
        "datetime": datetime,
        "timedelta": timedelta,
        "ZoneInfo": ZoneInfo,
        "dtime": dtime,
        "KOR_HOLIDAYS": KOR_HOLIDAYS,
        "USA_HOLIDAYS": USA_HOLIDAYS,
        "LIVE_CONFIG": {},
        "_as_kst_datetime": lambda value=None: (
            datetime.now(KST) if value is None else (
                value.replace(tzinfo=KST) if value.tzinfo is None else value.astimezone(KST)
            )
        ),
        "is_observation_mode": lambda: observation["enabled"],
        "is_trade_time_allowed": is_trade_time_allowed,
        "usa_session_from_kst": usa_session_from_kst,
        "log_to_file": lambda *_args, **_kwargs: None,
        "log_event_keepalive": lambda *_args, **_kwargs: None,
    }
    module = ast.Module(body=nodes, type_ignores=[])
    exec(compile(module, "server.py", "exec"), namespace)
    namespace["_test_observation_state"] = observation
    return namespace


class RegularAutoSessionGateTests(unittest.TestCase):
    def setUp(self):
        self.namespace = _load_session_gate()
        self.gate = self.namespace["is_regular_auto_trade_session"]

    def kst(self, year, month, day, hour, minute=0):
        return datetime(year, month, day, hour, minute, tzinfo=KST)

    def test_kor_allowed_window_boundaries_and_close_only_sells(self):
        self.assertFalse(self.gate("KOR", "BUY", self.kst(2026, 12, 3, 10, 29)))
        self.assertTrue(self.gate("KOR", "BUY", self.kst(2026, 12, 3, 10, 30)))
        self.assertTrue(self.gate("KOR", "SELL", self.kst(2026, 12, 3, 15, 19)))
        self.assertFalse(self.gate("KOR", "BUY", self.kst(2026, 12, 3, 15, 20)))
        self.assertTrue(self.gate("KOR", "SELL", self.kst(2026, 12, 3, 15, 20)))
        self.assertTrue(self.gate("KOR", "SELL", self.kst(2026, 12, 3, 15, 29)))
        self.assertFalse(self.gate("KOR", "SELL", self.kst(2026, 12, 3, 15, 30)))

    def test_kor_weekends_and_holidays_remain_blocked(self):
        self.assertFalse(self.gate("KOR", "BUY", self.kst(2026, 12, 5, 11)))
        self.assertFalse(self.gate("KOR", "BUY", self.kst(2026, 12, 25, 11)))

    def test_usa_window_covers_open_ny_regular_session(self):
        midnight = self.kst(2026, 12, 3, 0)
        before_end = self.kst(2026, 12, 3, 5, 49)
        self.assertEqual(usa_session_from_kst(midnight), "REGULAR")
        self.assertEqual(usa_session_from_kst(before_end), "REGULAR")
        self.assertTrue(self.gate("USA", "BUY", midnight))
        self.assertTrue(self.gate("USA", "SELL", before_end))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 12, 3, 5, 50)))
        self.assertTrue(self.gate("USA", "SELL", self.kst(2026, 12, 3, 5, 50)))
        self.assertTrue(self.gate("USA", "SELL", self.kst(2026, 12, 3, 5, 59)))
        self.assertTrue(self.gate("USA", "SELL", self.kst(2026, 12, 3, 6, 0)))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 12, 3, 6, 30)))
        # The last AFTER minutes are BUY/SELL-eligible; no time-based sell-only window remains.
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 12, 3, 9, 50)))
        self.assertTrue(self.gate("USA", "SELL", self.kst(2026, 12, 3, 9, 50)))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 12, 3, 9, 59)))
        self.assertTrue(self.gate("USA", "SELL", self.kst(2026, 12, 3, 9, 59)))
        # KIS DAY is a supported USA order session beginning at 10:00 KST.
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 12, 3, 10, 0)))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 12, 3, 10, 59)))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 12, 3, 11, 0)))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 7, 15, 10, 0)))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 7, 15, 8, 50)))
        self.assertTrue(self.gate("USA", "SELL", self.kst(2026, 7, 15, 8, 50)))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 7, 15, 8, 59)))
        self.assertTrue(self.gate("USA", "SELL", self.kst(2026, 7, 15, 8, 59)))
        self.assertFalse(self.gate("USA", "BUY", self.kst(2026, 7, 15, 9, 0)))
        self.assertFalse(self.gate("USA", "SELL", self.kst(2026, 7, 15, 9, 0)))

    def test_usa_weekends_and_exchange_holidays_remain_blocked(self):
        # 00:00 KST on Nov 27 is 10:00 NY on Thanksgiving, Nov 26.
        self.assertFalse(self.gate("USA", "BUY", self.kst(2026, 11, 27, 0)))
        # 00:00 KST on Nov 30 is still Sunday evening in New York.
        self.assertFalse(self.gate("USA", "BUY", self.kst(2026, 11, 30, 0)))
        # The next KST midnight maps to Monday regular hours in New York.
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 12, 1, 0)))

    def test_usa_kis_daytime_session_starts_at_10_kst_and_uses_kst_trade_date(self):
        # KIS DAY is a separate broker route and is tradable from 10:00 KST.
        monday_day = self.kst(2026, 12, 7, 10, 0)
        self.assertEqual(usa_session_from_kst(monday_day), "DAY")
        self.assertEqual(
            self.namespace["_usa_trade_date_for_session"](monday_day, "DAY"),
            "2026-12-07",
        )
        self.assertTrue(
            self.namespace["is_trading_day"]("USA", now_kst=monday_day)[0]
        )
        self.assertTrue(self.gate("USA", "BUY", monday_day))

    def test_usa_day_session_is_blocked_when_its_new_york_trade_date_is_a_holiday(self):
        # Friday 11:00 KST maps to Thursday 21:00 NY, beginning Friday's U.S. trade date.
        christmas_day = self.kst(2026, 12, 25, 11, 0)
        self.assertEqual(usa_session_from_kst(christmas_day), "DAY")
        self.assertEqual(
            self.namespace["_usa_trade_date_for_session"](christmas_day, "DAY"),
            "2026-12-25",
        )
        self.assertFalse(
            self.namespace["is_trading_day"]("USA", now_kst=christmas_day)[0]
        )

    def test_standard_time_weekend_maintenance_gap_remains_monitor_only(self):
        saturday_gap = self.kst(2026, 12, 12, 10, 30)
        self.assertEqual(usa_session_from_kst(saturday_gap), "GAP")
        self.assertEqual(
            self.namespace["_usa_trade_date_for_session"](saturday_gap, "GAP"),
            "2026-12-11",
        )
        self.assertTrue(
            self.namespace["is_trading_day"]("USA", now_kst=saturday_gap)[0]
        )

    def test_auto_off_does_not_change_market_session_eligibility(self):
        self.namespace["_test_observation_state"]["enabled"] = True
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 12, 3, 0)))

    def test_worksheet_values_override_default_table(self):
        settings = {
            "REGULAR_TRADING_HOURS_OPEN_KOR": "0915",
            "REGULAR_TRADING_HOURS_CLOSE_KOR": "1505",
            "REGULAR_TRADING_HOURS_OPEN_USA": "1700",
            "REGULAR_TRADING_HOURS_CLOSE_USA": "0545",
        }
        self.namespace["LIVE_CONFIG"] = settings
        windows = get_trade_allowed_windows(settings)
        self.assertEqual(windows["KOR"]["start"].strftime("%H:%M"), "09:15")
        self.assertEqual(windows["KOR"]["end"].strftime("%H:%M"), "15:05")
        self.assertEqual(windows["USA"]["start"].strftime("%H:%M"), "17:00")
        self.assertEqual(windows["USA"]["end"].strftime("%H:%M"), "17:00")
        self.assertTrue(self.gate("KOR", "BUY", self.kst(2026, 12, 3, 9, 15)))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 12, 3, 23, 0)))
        self.assertTrue(self.gate("USA", "BUY", self.kst(2026, 12, 4, 5, 45)))

    def test_2400_and_decimal_formatted_sheet_values_are_normalized(self):
        self.assertEqual(parse_trade_time_value("2400").strftime("%H:%M"), "00:00")
        self.assertEqual(parse_trade_time_value("550.00").strftime("%H:%M"), "05:50")
        self.assertIsNone(parse_trade_time_value("2561"))
        self.assertIsNone(parse_trade_time_value("24:01"))

    def test_unknown_market_or_side_fails_closed(self):
        now = self.kst(2026, 12, 3, 12)
        self.assertFalse(self.gate("WAIT", "BUY", now))
        self.assertFalse(self.gate("KOR", "HOLD", now))

    def test_order_router_has_unconditional_worksheet_allow_list(self):
        start = ORDER_SOURCE.index(
            "# One non-bypassable allow-list for AUTO/manual BUY/SELL, stops and exits."
        )
        end = ORDER_SOURCE.index("    try:\n        qty = int(qty)", start)
        block = ORDER_SOURCE[start:end]
        self.assertIn("is_trade_time_allowed(mode, _trade_time_now, LIVE_CONFIG, side=side)", block)
        self.assertIn("get_trade_allowed_windows(LIVE_CONFIG)", ORDER_SOURCE)
        self.assertIn("return False", block)
        self.assertNotIn("is_manual", block)

    def test_market_close_liquidation_is_kor_only_and_usa_carries_positions(self):
        self.assertIn("def _market_close_liquidation_tick(", SERVER_SOURCE)
        self.assertIn('_market_close_liquidation_tick("KOR", now_kst)', SERVER_SOURCE)
        self.assertNotIn('_market_close_liquidation_tick("USA", now_kst)', SERVER_SOURCE)
        close_start = SERVER_SOURCE.index("def _market_close_liquidation_tick(")
        close_end = SERVER_SOURCE.index("\ndef decision_engine_exit_monitor_thread(", close_start)
        close_runner = SERVER_SOURCE[close_start:close_end]
        self.assertIn('if mode == "USA":\n        return False', close_runner)
        self.assertNotIn("USA_AFTER_CLOSE_2", close_runner)
        self.assertNotIn("_USA_AFTER_LIQUIDATION_DONE_DATE", SERVER_SOURCE)
        self.assertIn('if mode == "USA":\n        return False', close_runner)  # USA exits remain signal/risk-driven, not clock-driven.

    def test_market_close_priority_is_restored_from_persisted_state(self):
        start = SERVER_SOURCE.index("def _market_close_liquidation_tick(")
        end = SERVER_SOURCE.index(
            "\ndef decision_engine_exit_monitor_thread(", start
        )
        close_runner = SERVER_SOURCE[start:end]
        sync_call = close_runner.index("    _sync_active_flag()")
        first_interval_check = close_runner.index(
            "# If the ten-minute interval has ended", sync_call
        )
        self.assertLess(sync_call, first_interval_check)
        self.assertIn('flags[mode] = {', close_runner)
        self.assertIn('LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = any_active', close_runner)

    def test_close_deadline_requires_fresh_balance_before_flat_confirmation(self):
        start = SERVER_SOURCE.index("def _market_close_liquidation_tick(")
        end = SERVER_SOURCE.index(
            "\ndef decision_engine_exit_monitor_thread(", start
        )
        close_runner = SERVER_SOURCE[start:end]
        deadline_start = close_runner.index(
            "# If the ten-minute interval has ended"
        )
        deadline_end = close_runner.index(
            "    is_open, day_reason = is_trading_day", deadline_start
        )
        deadline = close_runner[deadline_start:deadline_end]
        self.assertIn("balance_age > 20.0", deadline)
        self.assertIn('remaining = {"BALANCE": "UNVERIFIED"}', deadline)
        self.assertIn('remaining.get("BALANCE") == "UNVERIFIED"', deadline)
        self.assertIn('bool(pending.get("await_balance"))', deadline)

    def test_order_modules_bind_the_automatic_session_gate(self):
        self.assertIn("is_regular_auto_trade_session(mode, side)", ORDER_SOURCE)
        self.assertIn('is_regular_auto_trade_session(mode, "BUY", now_kst)', 
                      (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8"))
        self.assertIn("def is_regular_auto_trade_session(", SERVER_SOURCE)

    def test_legacy_exchange_blackouts_are_not_in_order_runtime(self):
        for retired in (
            "usa_auto_trade_blackout_reason",
            "USA_TRADE_BLACKOUT",
            "is_market_opening_warmup_active",
            "NY_OPEN_BLACKOUT",
        ):
            self.assertNotIn(retired, ORDER_SOURCE)


if __name__ == "__main__":
    unittest.main()
