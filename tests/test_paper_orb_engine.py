import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from paper_orb_engine import (
    build_opening_range,
    create_position,
    find_exit,
    realize_trade,
)


NY = ZoneInfo("America/New_York")
TRADE_DATE = "20261207"


def minute(hhmm, open_price, high, low, close):
    return {
        "minute_key": TRADE_DATE + hhmm,
        "open": open_price,
        "high": high,
        "low": low,
        "close": close,
        "volume": 1000,
    }


def rising_opening_rows():
    return [
        minute("0930", 100.0, 101.0, 99.0, 100.5),
        minute("0931", 100.5, 101.5, 100.2, 101.0),
        minute("0932", 101.0, 102.0, 100.8, 101.5),
        minute("0933", 101.5, 102.0, 101.0, 101.8),
        minute("0934", 101.8, 102.2, 101.2, 102.0),
        minute("0935", 101.0, 102.0, 100.0, 101.5),
    ]


class PaperOrbEngineTests(unittest.TestCase):
    def test_rising_first_candle_enters_long_at_second_candle_open(self):
        rows = rising_opening_rows()
        opening, reason = build_opening_range(
            rows, TRADE_DATE, datetime(2026, 12, 7, 9, 36, tzinfo=NY)
        )
        self.assertEqual(reason, "")
        self.assertEqual(opening["direction"], 1)
        self.assertEqual(opening["open"], 100.0)
        self.assertEqual(opening["close"], 102.0)
        self.assertEqual(opening["high"], 102.2)
        self.assertEqual(opening["low"], 99.0)

        position, reason = create_position("QQQ", opening, rows, 25_000)
        self.assertEqual(reason, "")
        self.assertEqual(position["side"], "LONG")
        self.assertEqual(position["entry_price"], 101.0)
        self.assertEqual(position["stop_price"], 99.0)
        self.assertEqual(position["target_price"], 121.0)
        self.assertEqual(position["shares"], 125)

    def test_bearish_qqq_signal_selects_sqqq_but_position_is_long_only(self):
        qqq_rows = [
            minute("0930", 100.0, 102.0, 99.0, 99.5),
            minute("0931", 99.5, 100.0, 98.8, 99.0),
            minute("0932", 99.0, 99.6, 98.5, 98.8),
            minute("0933", 98.8, 99.2, 98.0, 98.4),
            minute("0934", 98.4, 99.0, 97.9, 98.0),
        ]
        qqq_opening, reason = build_opening_range(
            qqq_rows, TRADE_DATE, datetime(2026, 12, 7, 9, 36, tzinfo=NY)
        )
        self.assertEqual(reason, "")
        self.assertEqual(qqq_opening["direction"], -1)

        sqqq_rows = [
            minute("0930", 50.0, 50.5, 49.5, 50.3),
            minute("0931", 50.3, 50.6, 50.0, 50.4),
            minute("0932", 50.4, 50.8, 50.2, 50.6),
            minute("0933", 50.6, 50.9, 50.4, 50.7),
            minute("0934", 50.7, 51.0, 50.5, 50.9),
            minute("0935", 51.0, 51.5, 50.8, 51.2),
        ]
        sqqq_opening, reason = build_opening_range(
            sqqq_rows, TRADE_DATE, datetime(2026, 12, 7, 9, 36, tzinfo=NY)
        )
        self.assertEqual(reason, "")
        # QQQ decides direction. SQQQ is purchased long; it is never shorted.
        sqqq_opening["direction"] = 1
        position, reason = create_position(
            "SQQQ", sqqq_opening, sqqq_rows, 25_000,
            signal_direction=qqq_opening["direction"],
        )
        self.assertEqual(reason, "")
        self.assertEqual(position["symbol"], "SQQQ")
        self.assertEqual(position["signal_source"], "QQQ")
        self.assertEqual(position["signal_direction"], -1)
        self.assertEqual(position["side"], "LONG")
        self.assertEqual(position["side_sign"], 1)
        self.assertEqual(position["entry_price"], 51.0)
        self.assertEqual(position["stop_price"], 49.5)
        self.assertEqual(position["target_price"], 66.0)

    def test_doji_skips_the_day(self):
        rows = [
            minute("0930", 100, 101, 99, 100),
            minute("0931", 100, 101, 99, 100),
            minute("0932", 100, 101, 99, 100),
            minute("0933", 100, 101, 99, 100),
            minute("0934", 100, 101, 99, 100),
            minute("0935", 100, 101, 99, 100),
        ]
        opening, reason = build_opening_range(
            rows, TRADE_DATE, datetime(2026, 12, 7, 9, 36, tzinfo=NY)
        )
        self.assertEqual(reason, "")
        self.assertEqual(opening["direction"], 0)
        position, reason = create_position("QQQ", opening, rows, 25_000)
        self.assertIsNone(position)
        self.assertEqual(reason, "DOJI_NO_TRADE")

    def test_missing_opening_minute_waits_instead_of_creating_partial_range(self):
        rows = rising_opening_rows()
        rows = [row for row in rows if not row["minute_key"].endswith("0932")]
        opening, reason = build_opening_range(
            rows, TRADE_DATE, datetime(2026, 12, 7, 9, 37, tzinfo=NY)
        )
        self.assertIsNone(opening)
        self.assertEqual(reason, "OPENING_RANGE_DATA_WAIT")

    def test_position_size_respects_four_times_leverage_cap(self):
        rows = rising_opening_rows()
        opening, _ = build_opening_range(
            rows, TRADE_DATE, datetime(2026, 12, 7, 9, 36, tzinfo=NY)
        )
        position, reason = create_position(
            "QQQ", opening, rows, 25_000, risk_fraction=1.0, max_leverage=4.0
        )
        self.assertEqual(reason, "")
        self.assertLessEqual(position["gross_exposure"], 100_000)
        self.assertEqual(position["shares"], 990)

    def test_stop_has_priority_when_stop_and_target_are_touched_in_same_minute(self):
        rows = rising_opening_rows() + [
            minute("0936", 101.0, 122.0, 98.0, 110.0),
        ]
        opening, _ = build_opening_range(
            rows, TRADE_DATE, datetime(2026, 12, 7, 9, 36, tzinfo=NY)
        )
        position, _ = create_position("QQQ", opening, rows, 25_000)
        exit_info, last_processed = find_exit(
            position, rows, datetime(2026, 12, 7, 9, 37, tzinfo=NY)
        )
        self.assertEqual(exit_info["reason"], "STOP")
        self.assertEqual(exit_info["price"], 99.0)
        self.assertEqual(last_processed, "0936")

    def test_ten_r_target_and_commission_are_applied(self):
        rows = rising_opening_rows() + [
            minute("0936", 101.0, 121.5, 100.5, 121.0),
        ]
        opening, _ = build_opening_range(
            rows, TRADE_DATE, datetime(2026, 12, 7, 9, 36, tzinfo=NY)
        )
        position, _ = create_position("QQQ", opening, rows, 25_000)
        exit_info, _ = find_exit(
            position, rows, datetime(2026, 12, 7, 9, 37, tzinfo=NY)
        )
        self.assertEqual(exit_info["reason"], "TARGET")
        self.assertEqual(exit_info["price"], 121.0)
        trade = realize_trade(position, exit_info)
        self.assertAlmostEqual(trade["gross_pnl"], 2_500.0)
        self.assertAlmostEqual(trade["commission"], 0.125)
        self.assertAlmostEqual(trade["net_pnl"], 2_499.875)
        self.assertAlmostEqual(trade["r_multiple"], 10.0)

    def test_eod_exit_uses_last_regular_minute_close(self):
        rows = rising_opening_rows() + [
            minute("1559", 110.0, 111.0, 109.0, 110.5),
        ]
        opening, _ = build_opening_range(
            rows, TRADE_DATE, datetime(2026, 12, 7, 9, 36, tzinfo=NY)
        )
        position, _ = create_position("QQQ", opening, rows, 25_000)
        exit_info, _ = find_exit(
            position, rows, datetime(2026, 12, 7, 16, 0, tzinfo=NY)
        )
        self.assertEqual(exit_info["reason"], "EOD")
        self.assertEqual(exit_info["price"], 110.5)


if __name__ == "__main__":
    unittest.main()
