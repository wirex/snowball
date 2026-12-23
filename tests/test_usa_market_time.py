import unittest

from datetime import datetime
from zoneinfo import ZoneInfo

from usa_market_time import (
    format_usa_ny_kst_time_label,
    format_usa_kis_bar_time,
    usa_kis_bar_timezone,
    usa_after_market_end_times_ny,
    usa_ny_clock_to_kst,
    usa_kst_window_for_ny_clock,
    is_usa_after_market_close_window,
    usa_exchange_clock_to_kst,
    usa_kst_window_for_exchange_clock,
    usa_after_market_bounds_kst,
    usa_overnight_exchange_session_bounds_kst,
    usa_overnight_exchange_session_active_kst,
    usa_session_from_kst,
    usa_direction_change_window_kst,
    is_usa_daytime_handoff_kst,
    usa_regular_session_bounds_kst,
    usa_regular_auto_trade_start_kst,
    is_usa_daymarket_close_window_kst,
    usa_daymarket_close_window_label_kst,
    is_usa_after_market_close_window_kst,
    usa_after_market_close_window_label_kst,
)


class TestUsaMarketTime(unittest.TestCase):
    def test_kis_bar_clock_is_new_york_in_every_usa_session(self):
        for session in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
            with self.subTest(session=session):
                self.assertEqual(
                    usa_kis_bar_timezone(session),
                    "America/New_York",
                )

    def test_standard_time_day_bar_key_is_displayed_in_kst_and_new_york(self):
        self.assertEqual(
            format_usa_kis_bar_time("202611100247", interval_minutes=1),
            "NY 2026-11-10 02:47 / KST 2026-11-10 16:47",
        )

    def test_completed_five_minute_bar_shows_its_full_span_in_both_zones(self):
        self.assertEqual(
            format_usa_kis_bar_time("202611100240", interval_minutes=5),
            "NY 2026-11-10 02:40~02:44 / KST 2026-11-10 16:40~16:44",
        )


    def test_standard_time_day_close_maps_to_1800_kst(self):
        self.assertEqual(
            format_usa_kis_bar_time("202611100400", interval_minutes=1),
            "NY 2026-11-10 04:00 / KST 2026-11-10 18:00",
        )


    def test_after_market_close_is_2000_ny_during_dst(self):
        now_ny = datetime(2026, 7, 15, 16, 30, tzinfo=ZoneInfo("America/New_York"))
        after_end, gap_end = usa_after_market_end_times_ny(now_ny)
        close_kst = datetime(2026, 7, 15, 20, 0, tzinfo=ZoneInfo("America/New_York")).astimezone(
            ZoneInfo("Asia/Seoul")
        )
        self.assertEqual(after_end, "2000")
        self.assertEqual(gap_end, "2100")
        self.assertEqual(close_kst.strftime("%H:%M"), "09:00")

    def test_after_market_close_is_2000_ny_during_standard_time(self):
        now_ny = datetime(2026, 11, 12, 16, 30, tzinfo=ZoneInfo("America/New_York"))
        after_end, gap_end = usa_after_market_end_times_ny(now_ny)
        close_kst = datetime(2026, 11, 12, 20, 0, tzinfo=ZoneInfo("America/New_York")).astimezone(
            ZoneInfo("Asia/Seoul")
        )
        self.assertEqual(after_end, "2000")
        self.assertEqual(gap_end, "2100")
        self.assertEqual(close_kst.strftime("%H:%M"), "10:00")


    def test_regular_session_boundaries_are_compared_in_kst_after_midnight(self):
        now_ny = datetime(2026, 11, 12, 10, 30, tzinfo=ZoneInfo("America/New_York"))
        now_kst = now_ny.astimezone(ZoneInfo("Asia/Seoul"))
        self.assertEqual(now_kst.strftime("%Y-%m-%d %H:%M"), "2026-11-13 00:30")
        self.assertTrue(usa_kst_window_for_ny_clock(now_ny, "0930", "1600"))

    def test_regular_open_kst_boundary_respects_dst(self):
        summer_ny = datetime(2026, 7, 15, 9, 30, tzinfo=ZoneInfo("America/New_York"))
        winter_ny = datetime(2026, 11, 12, 9, 30, tzinfo=ZoneInfo("America/New_York"))
        self.assertEqual(usa_ny_clock_to_kst(summer_ny, "0930").strftime("%H:%M"), "22:30")
        self.assertEqual(usa_ny_clock_to_kst(winter_ny, "0930").strftime("%H:%M"), "23:30")

    def test_after_close_guard_is_kst_based_in_dst_and_standard_time(self):
        cases = (
            (datetime(2026, 7, 15, 19, 55, tzinfo=ZoneInfo("America/New_York")), True),
            (datetime(2026, 7, 15, 19, 49, tzinfo=ZoneInfo("America/New_York")), False),
            (datetime(2026, 7, 15, 20, 0, tzinfo=ZoneInfo("America/New_York")), False),
            (datetime(2026, 11, 12, 19, 55, tzinfo=ZoneInfo("America/New_York")), True),
            (datetime(2026, 11, 12, 19, 49, tzinfo=ZoneInfo("America/New_York")), False),
            (datetime(2026, 11, 12, 20, 0, tzinfo=ZoneInfo("America/New_York")), False),
        )
        for now_ny, expected in cases:
            with self.subTest(now_ny=now_ny):
                self.assertEqual(is_usa_after_market_close_window(now_ny), expected)


class TestKstFirstMarketWindows(unittest.TestCase):
    kst = ZoneInfo("Asia/Seoul")

    def test_winter_regular_window_crosses_kst_midnight(self):
        open_kst, close_kst = usa_regular_session_bounds_kst(
            datetime(2026, 11, 14, 0, 30, tzinfo=self.kst)
        )
        self.assertEqual(open_kst.strftime("%Y-%m-%d %H:%M"), "2026-11-13 23:30")
        self.assertEqual(close_kst.strftime("%Y-%m-%d %H:%M"), "2026-11-14 06:00")
        self.assertTrue(usa_kst_window_for_exchange_clock(
            datetime(2026, 11, 14, 0, 30, tzinfo=self.kst), "0930", "1600"
        ))
        self.assertFalse(usa_kst_window_for_exchange_clock(
            datetime(2026, 11, 14, 6, 0, tzinfo=self.kst), "0930", "1600"
        ))

    def test_dst_regular_window_boundaries_are_22_30_to_05_00_kst(self):
        start = datetime(2026, 7, 15, 22, 30, tzinfo=self.kst)
        after_midnight = datetime(2026, 7, 16, 0, 30, tzinfo=self.kst)
        close = datetime(2026, 7, 16, 5, 0, tzinfo=self.kst)
        self.assertTrue(usa_kst_window_for_exchange_clock(start, "0930", "1600"))
        self.assertTrue(usa_kst_window_for_exchange_clock(after_midnight, "0930", "1600"))
        self.assertFalse(usa_kst_window_for_exchange_clock(close, "0930", "1600"))

    def test_session_classification_uses_kst_boundaries_in_dst(self):
        cases = (
            (datetime(2026, 7, 15, 16, 59, tzinfo=self.kst), "DAY"),
            (datetime(2026, 7, 15, 17, 0, tzinfo=self.kst), "PREMARKET"),
            (datetime(2026, 7, 15, 22, 29, tzinfo=self.kst), "PREMARKET"),
            (datetime(2026, 7, 15, 22, 30, tzinfo=self.kst), "REGULAR"),
            (datetime(2026, 7, 16, 4, 59, tzinfo=self.kst), "REGULAR"),
            (datetime(2026, 7, 16, 5, 0, tzinfo=self.kst), "AFTER"),
            (datetime(2026, 7, 16, 8, 59, tzinfo=self.kst), "AFTER"),
            (datetime(2026, 7, 16, 9, 0, tzinfo=self.kst), "GAP"),
            (datetime(2026, 7, 16, 9, 59, tzinfo=self.kst), "GAP"),
            (datetime(2026, 7, 16, 10, 0, tzinfo=self.kst), "DAY"),
        )
        for stamp, expected in cases:
            with self.subTest(stamp=stamp):
                self.assertEqual(usa_session_from_kst(stamp), expected)

    def test_session_classification_uses_kst_boundaries_in_standard_time(self):
        cases = (
            (datetime(2026, 11, 13, 17, 59, tzinfo=self.kst), "DAY"),
            (datetime(2026, 11, 13, 18, 0, tzinfo=self.kst), "PREMARKET"),
            (datetime(2026, 11, 13, 23, 29, tzinfo=self.kst), "PREMARKET"),
            (datetime(2026, 11, 13, 23, 30, tzinfo=self.kst), "REGULAR"),
            (datetime(2026, 11, 14, 5, 59, tzinfo=self.kst), "REGULAR"),
            (datetime(2026, 11, 14, 6, 0, tzinfo=self.kst), "AFTER"),
            (datetime(2026, 11, 14, 9, 59, tzinfo=self.kst), "AFTER"),
            (datetime(2026, 11, 14, 10, 0, tzinfo=self.kst), "GAP"),
            (datetime(2026, 11, 14, 10, 59, tzinfo=self.kst), "GAP"),
            (datetime(2026, 11, 12, 10, 0, tzinfo=self.kst), "DAY"),
            (datetime(2026, 11, 12, 10, 59, tzinfo=self.kst), "DAY"),
            (datetime(2026, 11, 12, 11, 0, tzinfo=self.kst), "DAY"),
            (datetime(2026, 11, 13, 11, 0, tzinfo=self.kst), "DAY"),
            (datetime(2026, 11, 14, 11, 0, tzinfo=self.kst), "CLOSED"),
        )
        for stamp, expected in cases:
            with self.subTest(stamp=stamp):
                self.assertEqual(usa_session_from_kst(stamp), expected)

    def test_standard_time_kis_daytime_handoff_is_open_only_on_kst_weekdays(self):
        self.assertTrue(is_usa_daytime_handoff_kst(datetime(2026, 12, 23, 10, 0, tzinfo=self.kst)))
        self.assertTrue(is_usa_daytime_handoff_kst(datetime(2026, 12, 23, 10, 59, tzinfo=self.kst)))
        self.assertFalse(is_usa_daytime_handoff_kst(datetime(2026, 12, 23, 11, 0, tzinfo=self.kst)))
        self.assertFalse(is_usa_daytime_handoff_kst(datetime(2026, 12, 26, 10, 30, tzinfo=self.kst)))
        self.assertFalse(is_usa_daytime_handoff_kst(datetime(2026, 7, 16, 10, 30, tzinfo=self.kst)))

    def test_usa_direction_change_cap_rolls_at_10_kst_without_a_one_hour_pause(self):
        before = datetime(2026, 12, 23, 9, 59, tzinfo=self.kst)
        opening = datetime(2026, 12, 23, 10, 0, tzinfo=self.kst)
        self.assertEqual(usa_direction_change_window_kst(before), ("20261222", True))
        self.assertEqual(usa_direction_change_window_kst(opening), ("20261223", True))

    def test_new_overnight_exchange_segment_maps_to_korean_daytime_in_winter(self):
        start, end = usa_overnight_exchange_session_bounds_kst(
            datetime(2026, 12, 7, 11, 30, tzinfo=self.kst)
        )
        self.assertEqual(start.strftime("%Y-%m-%d %H:%M"), "2026-12-07 11:00")
        self.assertEqual(end.strftime("%Y-%m-%d %H:%M"), "2026-12-07 17:55")
        self.assertTrue(usa_overnight_exchange_session_active_kst(
            datetime(2026, 12, 7, 11, 0, tzinfo=self.kst)
        ))
        self.assertTrue(usa_overnight_exchange_session_active_kst(
            datetime(2026, 12, 7, 17, 54, tzinfo=self.kst)
        ))
        self.assertFalse(usa_overnight_exchange_session_active_kst(
            datetime(2026, 12, 7, 10, 59, tzinfo=self.kst)
        ))
        self.assertFalse(usa_overnight_exchange_session_active_kst(
            datetime(2026, 12, 7, 17, 55, tzinfo=self.kst)
        ))

    def test_new_overnight_exchange_segment_maps_to_korean_daytime_during_dst(self):
        start, end = usa_overnight_exchange_session_bounds_kst(
            datetime(2026, 7, 15, 10, 30, tzinfo=self.kst)
        )
        self.assertEqual(start.strftime("%Y-%m-%d %H:%M"), "2026-07-15 10:00")
        self.assertEqual(end.strftime("%Y-%m-%d %H:%M"), "2026-07-15 16:55")
        self.assertTrue(usa_overnight_exchange_session_active_kst(
            datetime(2026, 7, 15, 10, 0, tzinfo=self.kst)
        ))
        self.assertFalse(usa_overnight_exchange_session_active_kst(
            datetime(2026, 7, 15, 16, 55, tzinfo=self.kst)
        ))

    def test_new_overnight_exchange_segment_does_not_open_on_korean_weekend(self):
        self.assertFalse(usa_overnight_exchange_session_active_kst(
            datetime(2026, 12, 12, 11, 30, tzinfo=self.kst)
        ))

    def test_after_bounds_follow_ny_1600_to_2000_and_gap_to_2100(self):
        dst_start, dst_close, dst_gap = usa_after_market_bounds_kst(
            datetime(2026, 7, 16, 6, 30, tzinfo=self.kst)
        )
        std_start, std_close, std_gap = usa_after_market_bounds_kst(
            datetime(2026, 11, 14, 6, 30, tzinfo=self.kst)
        )
        self.assertEqual(
            (dst_start.strftime("%H:%M"), dst_close.strftime("%H:%M"), dst_gap.strftime("%H:%M")),
            ("05:00", "09:00", "10:00"),
        )
        self.assertEqual(
            (std_start.strftime("%H:%M"), std_close.strftime("%H:%M"), std_gap.strftime("%H:%M")),
            ("06:00", "10:00", "11:00"),
        )

    def test_next_after_bounds_roll_to_the_following_kst_date_before_the_next_session(self):
        start, close, gap_end = usa_after_market_bounds_kst(
            datetime(2026, 11, 13, 23, 30, tzinfo=self.kst)
        )
        self.assertEqual(start.strftime("%Y-%m-%d %H:%M"), "2026-11-14 06:00")
        self.assertEqual(close.strftime("%Y-%m-%d %H:%M"), "2026-11-14 10:00")
        self.assertEqual(gap_end.strftime("%Y-%m-%d %H:%M"), "2026-11-14 11:00")

    def test_after_close_guard_uses_kst_in_both_dst_modes(self):
        cases = (
            (datetime(2026, 7, 16, 8, 50, tzinfo=self.kst), True),
            (datetime(2026, 7, 16, 8, 59, tzinfo=self.kst), True),
            (datetime(2026, 7, 16, 9, 0, tzinfo=self.kst), False),
            (datetime(2026, 11, 14, 9, 50, tzinfo=self.kst), True),
            (datetime(2026, 11, 14, 9, 59, tzinfo=self.kst), True),
            (datetime(2026, 11, 14, 10, 0, tzinfo=self.kst), False),
        )
        for stamp, expected in cases:
            with self.subTest(stamp=stamp):
                self.assertEqual(is_usa_after_market_close_window_kst(stamp), expected)
        self.assertEqual(
            usa_after_market_close_window_label_kst(
                datetime(2026, 11, 14, 9, 55, tzinfo=self.kst)
            ),
            "KST 09:50~10:00",
        )

    def test_daymarket_close_guard_uses_kst_and_dst(self):
        cases = (
            (datetime(2026, 7, 16, 16, 50, tzinfo=self.kst), True),
            (datetime(2026, 7, 16, 16, 49, tzinfo=self.kst), False),
            (datetime(2026, 7, 16, 17, 0, tzinfo=self.kst), False),
            (datetime(2026, 11, 13, 17, 50, tzinfo=self.kst), True),
            (datetime(2026, 11, 13, 17, 49, tzinfo=self.kst), False),
            (datetime(2026, 11, 13, 18, 0, tzinfo=self.kst), False),
        )
        for stamp, expected in cases:
            with self.subTest(stamp=stamp):
                self.assertEqual(is_usa_daymarket_close_window_kst(stamp), expected)

    def test_overnight_regular_auto_start_is_anchored_to_the_kst_open_date(self):
        before_custom_start = datetime(2026, 11, 13, 23, 59, tzinfo=self.kst)
        after_custom_start = datetime(2026, 11, 14, 0, 30, tzinfo=self.kst)
        default_start = usa_regular_auto_trade_start_kst(after_custom_start, "2230")
        custom_start = usa_regular_auto_trade_start_kst(after_custom_start, "0030")
        self.assertEqual(default_start.strftime("%Y-%m-%d %H:%M"), "2026-11-13 22:30")
        self.assertEqual(custom_start.strftime("%Y-%m-%d %H:%M"), "2026-11-14 00:30")
        self.assertLess(before_custom_start, custom_start)
        self.assertEqual(after_custom_start, custom_start)



class TestCrossTimezoneNormalization(unittest.TestCase):
    kst = ZoneInfo("Asia/Seoul")
    ny = ZoneInfo("America/New_York")
    utc = ZoneInfo("UTC")

    def test_same_instant_has_identical_session_and_auto_start(self):
        kst_instant = datetime(2026, 11, 14, 0, 30, tzinfo=self.kst)
        equivalent_inputs = (
            kst_instant,
            kst_instant.astimezone(self.ny),
            kst_instant.astimezone(self.utc),
        )
        expected_start = datetime(2026, 11, 13, 22, 30, tzinfo=self.kst)

        for value in equivalent_inputs:
            with self.subTest(value=value):
                self.assertEqual(usa_session_from_kst(value), "REGULAR")
                self.assertTrue(
                    usa_kst_window_for_exchange_clock(value, "0930", "1600")
                )
                self.assertEqual(
                    usa_regular_auto_trade_start_kst(value, "2230"),
                    expected_start,
                )

    def test_ny_kst_label_normalizes_kst_ny_and_utc_inputs(self):
        kst_instant = datetime(2026, 11, 14, 0, 30, tzinfo=self.kst)
        expected = "NY 10:30 / KST 00:30"

        for value in (
            kst_instant,
            kst_instant.astimezone(self.ny),
            kst_instant.astimezone(self.utc),
            datetime(2026, 11, 14, 0, 30),  # naive means KST
        ):
            with self.subTest(value=value):
                self.assertEqual(format_usa_ny_kst_time_label(value), expected)

    def test_ny_kst_label_includes_seconds_from_same_instant(self):
        value = datetime(2026, 11, 14, 0, 30, 45, tzinfo=self.kst)
        self.assertEqual(
            format_usa_ny_kst_time_label(value, include_seconds=True),
            "NY 10:30:45 / KST 00:30:45",
        )


if __name__ == "__main__":
    unittest.main()
