import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from dual_market_routing import (
    resolve_dual_market_auto_mode,
    should_run_kor_vwap_worker,
    normalize_sheet_current_mode,
)

KST = ZoneInfo("Asia/Seoul")


class DualMarketAutoRoutingTests(unittest.TestCase):
    def test_usa_day_session_runs_usa_main_engine_during_kor_overlap(self):
        self.assertEqual(resolve_dual_market_auto_mode("DAY"), "USA")
        self.assertTrue(should_run_kor_vwap_worker(
            datetime(2026, 11, 26, 10, 30, tzinfo=KST),
            is_kor_trading_day=True,
            raw_mode="AUTO",
        ))

    def test_all_tradable_usa_sessions_select_usa_main_engine(self):
        for session in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
            with self.subTest(session=session):
                self.assertEqual(resolve_dual_market_auto_mode(session), "USA")

    def test_gap_and_closed_do_not_start_usa_main_engine(self):
        for session in ("GAP", "CLOSED", "", None):
            with self.subTest(session=session):
                self.assertEqual(resolve_dual_market_auto_mode(session), "NONE")

    def test_kor_worker_uses_kor_regular_session_boundaries(self):
        cases = (
            (datetime(2026, 11, 26, 7, 59, tzinfo=KST), False),
            (datetime(2026, 11, 26, 8, 0, tzinfo=KST), True),
            (datetime(2026, 11, 26, 8, 59, tzinfo=KST), True),
            (datetime(2026, 11, 26, 9, 0, tzinfo=KST), True),
            (datetime(2026, 11, 26, 15, 29, tzinfo=KST), True),
            (datetime(2026, 11, 26, 15, 30, tzinfo=KST), False),
            (datetime(2026, 11, 26, 16, 0, tzinfo=KST), False),
        )
        for stamp, expected in cases:
            with self.subTest(stamp=stamp):
                self.assertEqual(
                    should_run_kor_vwap_worker(stamp, is_kor_trading_day=True),
                    expected,
                )

    def test_kor_worker_rejects_weekends_and_holidays(self):
        saturday = datetime(2026, 11, 28, 10, 0, tzinfo=KST)
        weekday_holiday = datetime(2026, 11, 26, 10, 0, tzinfo=KST)
        self.assertFalse(should_run_kor_vwap_worker(
            saturday, is_kor_trading_day=True
        ))
        self.assertFalse(should_run_kor_vwap_worker(
            weekday_holiday, is_kor_trading_day=False
        ))

    def test_manual_mode_overrides_keep_single_market_behavior(self):
        stamp = datetime(2026, 11, 26, 10, 30, tzinfo=KST)
        for override in ("KOR", "USA", "NONE"):
            with self.subTest(override=override):
                self.assertFalse(should_run_kor_vwap_worker(
                    stamp,
                    is_kor_trading_day=True,
                    manual_override=override,
                ))
        self.assertFalse(should_run_kor_vwap_worker(
            stamp, is_kor_trading_day=True, raw_mode="KOR"
        ))

    def test_sheet_switches_can_disable_dual_market_monitoring(self):
        stamp = datetime(2026, 11, 26, 10, 30, tzinfo=KST)
        self.assertFalse(should_run_kor_vwap_worker(
            stamp,
            is_kor_trading_day=True,
            dual_monitor_enabled=False,
        ))
        self.assertFalse(should_run_kor_vwap_worker(
            stamp,
            is_kor_trading_day=True,
            strategy_enabled=False,
        ))

    def test_existing_kor_position_remains_monitored_in_usa_override(self):
        stamp = datetime(2026, 11, 26, 10, 30, tzinfo=KST)
        self.assertTrue(should_run_kor_vwap_worker(
            stamp,
            is_kor_trading_day=True,
            strategy_enabled=False,
            dual_monitor_enabled=False,
            raw_mode="AUTO",
            manual_override="USA",
            has_managed_position=True,
            primary_market_mode="USA",
        ))

    def test_existing_kor_position_is_not_orphaned_when_primary_mode_is_none(self):
        stamp = datetime(2026, 11, 26, 14, 0, tzinfo=KST)
        self.assertTrue(should_run_kor_vwap_worker(
            stamp,
            is_kor_trading_day=True,
            raw_mode="NONE",
            has_managed_position=True,
            primary_market_mode="NONE",
        ))

    def test_monitor_only_does_not_start_without_an_owned_position(self):
        stamp = datetime(2026, 11, 26, 10, 30, tzinfo=KST)
        self.assertFalse(should_run_kor_vwap_worker(
            stamp,
            is_kor_trading_day=True,
            strategy_enabled=False,
            dual_monitor_enabled=False,
            raw_mode="USA",
            manual_override="USA",
            has_managed_position=False,
            primary_market_mode="USA",
        ))

    def test_explicit_kor_override_keeps_enabled_strategy_in_main_thread(self):
        stamp = datetime(2026, 11, 26, 10, 30, tzinfo=KST)
        self.assertFalse(should_run_kor_vwap_worker(
            stamp,
            is_kor_trading_day=True,
            strategy_enabled=True,
            raw_mode="AUTO",
            manual_override="KOR",
            has_managed_position=True,
            primary_market_mode="KOR",
        ))

    def test_explicit_kor_override_keeps_all_kor_ownership_in_main_thread(self):
        stamp = datetime(2026, 11, 26, 10, 30, tzinfo=KST)
        for strategy_enabled in (True, False):
            with self.subTest(strategy_enabled=strategy_enabled):
                self.assertFalse(should_run_kor_vwap_worker(
                    stamp,
                    is_kor_trading_day=True,
                    strategy_enabled=strategy_enabled,
                    raw_mode="AUTO",
                    manual_override="KOR",
                    has_managed_position=True,
                    primary_market_mode="KOR",
                ))

    def test_naive_time_is_interpreted_as_kst(self):
        self.assertTrue(should_run_kor_vwap_worker(
            datetime(2026, 11, 26, 10, 30),
            is_kor_trading_day=True,
        ))

    def test_legacy_market_type_aliases_resolve_to_auto(self):
        stamp = datetime(2026, 11, 26, 10, 30, tzinfo=KST)
        self.assertTrue(should_run_kor_vwap_worker(
            stamp, is_kor_trading_day=True, raw_mode="TREND"
        ))
        self.assertTrue(should_run_kor_vwap_worker(
            stamp, is_kor_trading_day=True, raw_mode="SIDEWAYS"
        ))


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
