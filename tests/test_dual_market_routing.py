import unittest

from dual_market_routing import (
    is_market_selected,
    normalize_sheet_current_mode,
    resolve_dual_market_auto_mode,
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

    def test_explicit_sheet_kor_or_usa_is_preserved_even_with_dual_monitoring(self):
        self.assertEqual(normalize_sheet_current_mode("KOR", True), "KOR")
        self.assertEqual(normalize_sheet_current_mode("USA", True), "USA")
        self.assertEqual(normalize_sheet_current_mode("KOR", False), "KOR")
        self.assertEqual(normalize_sheet_current_mode("USA", False), "USA")

    def test_explicit_usa_selection_runs_only_usa_engine(self):
        common = {
            "sheet_mode": "USA",
            "runtime_mode": "USA",
            "dual_monitor_enabled": True,
        }
        self.assertTrue(is_market_selected("USA", **common))
        self.assertFalse(is_market_selected("KOR", **common))

    def test_explicit_kor_selection_runs_only_kor_engine(self):
        common = {
            "sheet_mode": "KOR",
            "runtime_mode": "KOR",
            "dual_monitor_enabled": True,
        }
        self.assertTrue(is_market_selected("KOR", **common))
        self.assertFalse(is_market_selected("USA", **common))

    def test_auto_enables_both_markets_only_when_dual_monitoring_is_enabled(self):
        self.assertTrue(is_market_selected("KOR", sheet_mode="AUTO", dual_monitor_enabled=True))
        self.assertTrue(is_market_selected("USA", sheet_mode="AUTO", dual_monitor_enabled=True))
        self.assertTrue(is_market_selected(
            "USA", sheet_mode="AUTO", runtime_mode="USA", dual_monitor_enabled=False
        ))
        self.assertFalse(is_market_selected(
            "KOR", sheet_mode="AUTO", runtime_mode="USA", dual_monitor_enabled=False
        ))

    def test_manual_mode_override_takes_precedence_over_sheet_selection(self):
        common = {
            "sheet_mode": "USA",
            "manual_override": "KOR",
            "runtime_mode": "KOR",
            "dual_monitor_enabled": True,
        }
        self.assertTrue(is_market_selected("KOR", **common))
        self.assertFalse(is_market_selected("USA", **common))

    def test_wait_and_unknown_values_are_normalized(self):
        self.assertEqual(normalize_sheet_current_mode("WAIT", True), "NONE")
        self.assertEqual(normalize_sheet_current_mode("AUTO", True), "AUTO")
        self.assertEqual(normalize_sheet_current_mode("", True), "AUTO")
        self.assertFalse(is_market_selected("KOR", sheet_mode="WAIT", dual_monitor_enabled=True))
        self.assertFalse(is_market_selected("USA", sheet_mode="NONE", dual_monitor_enabled=True))


if __name__ == "__main__":
    unittest.main()
