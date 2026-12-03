"""Regression tests for the centralized KST worksheet order-time allow-list.

This module tests the time-window helper only. Exchange calendars/sessions,
AUTO state, risk checks, and broker preflight are separate execution gates.
"""
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from trading_time_policy import (
    get_trade_allowed_windows,
    is_trade_time_allowed,
    parse_trade_time_value,
)

ROOT = Path(__file__).resolve().parents[1]
ORDER_SOURCE = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
KST = ZoneInfo("Asia/Seoul")


class RegularAutoSessionGateTests(unittest.TestCase):
    def kst(self, day, hour, minute=0):
        return datetime(2026, 12, day, hour, minute, tzinfo=KST)

    def test_kor_allowed_window_boundaries(self):
        self.assertFalse(is_trade_time_allowed("KOR", self.kst(3, 10, 29)))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 10, 30)))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 15, 19)))
        self.assertFalse(is_trade_time_allowed("KOR", self.kst(3, 15, 20)))

    def test_usa_end_exclusive_and_next_day_start_inclusive(self):
        self.assertFalse(is_trade_time_allowed("USA", self.kst(3, 23, 59)))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 0, 0)))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 5, 49)))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(4, 5, 50)))

    def test_worksheet_values_override_the_default_table(self):
        settings = {
            "REGULAR_TRADING_HOURS_OPEN_KOR": "0915",
            "REGULAR_TRADING_HOURS_CLOSE_KOR": "1505",
            "REGULAR_TRADING_HOURS_OPEN_USA": "1700",
            "REGULAR_TRADING_HOURS_CLOSE_USA": "0545",
        }
        windows = get_trade_allowed_windows(settings)
        self.assertEqual(windows["KOR"]["start"].strftime("%H:%M"), "09:15")
        self.assertEqual(windows["KOR"]["end"].strftime("%H:%M"), "15:05")
        self.assertEqual(windows["USA"]["start"].strftime("%H:%M"), "17:00")
        self.assertEqual(windows["USA"]["end"].strftime("%H:%M"), "05:45")
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 9, 15), settings))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 23, 0), settings))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(4, 5, 45), settings))

    def test_2400_and_decimal_formatted_values_are_normalized(self):
        self.assertEqual(parse_trade_time_value("2400").strftime("%H:%M"), "00:00")
        self.assertEqual(parse_trade_time_value("550.00").strftime("%H:%M"), "05:50")
        self.assertIsNone(parse_trade_time_value("2561"))
        self.assertIsNone(parse_trade_time_value("24:01"))

    def test_aware_datetime_is_compared_as_kst(self):
        utc_in_window = self.kst(3, 0, 30).astimezone(ZoneInfo("UTC"))
        self.assertTrue(is_trade_time_allowed("USA", utc_in_window))

    def test_unknown_market_fails_closed(self):
        self.assertFalse(is_trade_time_allowed("WAIT", self.kst(3, 13)))

    def test_order_router_uses_one_non_bypassable_allow_list(self):
        start = ORDER_SOURCE.index(
            "# One non-bypassable allow-list for AUTO/manual BUY/SELL, stops and exits."
        )
        end = ORDER_SOURCE.index("    try:\n        qty = int(qty)", start)
        block = ORDER_SOURCE[start:end]
        self.assertIn("is_trade_time_allowed(mode, _trade_time_now, LIVE_CONFIG)", block)
        self.assertIn("get_trade_allowed_windows(LIVE_CONFIG)", ORDER_SOURCE)
        self.assertIn("return False", block)
        self.assertNotIn("is_manual", block)

    def test_legacy_exchange_blackouts_are_not_in_buy_time_allow_list(self):
        buy_start = ORDER_SOURCE.index("def execute_buy(")
        buy_end = ORDER_SOURCE.index("\ndef execute_decision(", buy_start)
        buy_source = ORDER_SOURCE[buy_start:buy_end]
        for retired in (
            "usa_auto_trade_blackout_reason",
            "USA_TRADE_BLACKOUT",
            "is_market_opening_warmup_active",
            "NY_OPEN_BLACKOUT",
        ):
            self.assertNotIn(retired, buy_source)


if __name__ == "__main__":
    unittest.main()
