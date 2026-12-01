import unittest

from dual_market_routing import (
    resolve_dual_market_auto_mode,
    normalize_sheet_current_mode,
)


class DualMarketAutoRoutingTests(unittest.TestCase):
    def test_all_tradable_usa_sessions_select_usa_main_engine(self):
        for session in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
            with self.subTest(session=session):
                self.assertEqual(resolve_dual_market_auto_mode(session), "USA")

    def test_gap_and_closed_do_not_start_usa_main_engine(self):
        for session in ("GAP", "CLOSED", "", None):
            with self.subTest(session=session):
                self.assertEqual(resolve_dual_market_auto_mode(session), "NONE")

    def test_sheet_kor_or_usa_keeps_runtime_auto_when_dual_monitor_is_enabled(self):
        self.assertEqual(normalize_sheet_current_mode("KOR", True), "AUTO")
        self.assertEqual(normalize_sheet_current_mode("USA", True), "AUTO")

    def test_sheet_market_selection_remains_single_market_when_dual_monitor_is_disabled(self):
        self.assertEqual(normalize_sheet_current_mode("KOR", False), "KOR")
        self.assertEqual(normalize_sheet_current_mode("USA", False), "USA")

    def test_sheet_wait_and_unknown_values_are_normalized(self):
        self.assertEqual(normalize_sheet_current_mode("WAIT", True), "NONE")
        self.assertEqual(normalize_sheet_current_mode("AUTO", True), "AUTO")
        self.assertEqual(normalize_sheet_current_mode("", True), "AUTO")


if __name__ == "__main__":
    unittest.main()
