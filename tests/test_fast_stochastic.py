import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from fast_stochastic import (
    build_completed_10m_bars,
    calculate_fast_stochastic_10m,
    evaluate_fast_stochastic_10m,
)


def make_minute_rows(start="202611270900", count=20, missing=()):
    base = datetime.strptime(start, "%Y%m%d%H%M")
    rows = []
    for offset in range(count):
        if offset in set(missing):
            continue
        stamp = base + pd.Timedelta(minutes=offset)
        price = 100.0 + offset * 0.1
        key = stamp.strftime("%Y%m%d%H%M")
        rows.append({
            "minute_key": key,
            "open": price,
            "high": price + 0.2,
            "low": price - 0.2,
            "close": price + 0.05,
            "volume": 100,
            "session": "REGULAR",
            "session_date": "20261127",
        })
    return pd.DataFrame(rows)


def make_10m_bars(closes):
    return [
        {
            "bar_key": f"20261127{900 + index * 10:04d}",
            "high": 100.0,
            "low": 0.0,
            "close": float(close),
        }
        for index, close in enumerate(closes)
    ]


class TestFastStochastic10m(unittest.TestCase):
    def test_aggregates_only_two_complete_contiguous_ten_minute_bars(self):
        frame = make_minute_rows(count=20)
        now = datetime(2026, 11, 27, 9, 20, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_10m_bars(frame, now=now, market="KOR")
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars.iloc[0]["bar_key"], "202611270909")
        self.assertEqual(bars.iloc[1]["bar_key"], "202611270919")
        self.assertTrue((bars["minute_count"] == 10).all())

    def test_discards_bucket_with_missing_minute(self):
        frame = make_minute_rows(count=20, missing=(4,))
        now = datetime(2026, 11, 27, 9, 20, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_10m_bars(frame, now=now, market="KOR")
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars.iloc[0]["bar_key"], "202611270919")

    def test_does_not_use_forming_minute_or_incomplete_ten_minute_bucket(self):
        frame = make_minute_rows(count=10)
        now = datetime(2026, 11, 27, 9, 9, 30, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_10m_bars(frame, now=now, market="KOR")
        self.assertTrue(bars.empty)

    def test_fast_k_five_oversold_turn_up_emits_buy(self):
        result = calculate_fast_stochastic_10m(make_10m_bars([10, 15, 12, 8, 5, 15]))
        self.assertTrue(result["ready"])
        self.assertEqual(result["k_period"], 5)
        self.assertEqual(result["signal"], "BUY")
        self.assertLessEqual(result["fast_k"], 20.0)
        self.assertGreater(result["fast_k"], result["previous_fast_k"])

    def test_fast_k_five_overbought_turn_down_emits_sell(self):
        result = calculate_fast_stochastic_10m(make_10m_bars([80, 85, 90, 95, 98, 90]))
        self.assertTrue(result["ready"])
        self.assertEqual(result["signal"], "SELL")
        self.assertGreaterEqual(result["fast_k"], 80.0)
        self.assertLess(result["fast_k"], result["previous_fast_k"])

    def test_oversold_while_still_falling_is_wait_not_buy(self):
        result = calculate_fast_stochastic_10m(make_10m_bars([15, 12, 10, 8, 5, 2]))
        self.assertEqual(result["zone"], "OVERSOLD")
        self.assertEqual(result["signal"], "WAIT")

    def test_d_line_is_display_only_and_does_not_gate_fast_k_signal(self):
        result = calculate_fast_stochastic_10m(make_10m_bars([10, 15, 12, 8, 5, 15, 18]))
        self.assertIsNotNone(result["fast_d"])
        self.assertEqual(result["signal"], "BUY")

    def test_minute_frame_evaluator_reports_source_and_timeframe(self):
        frame = make_minute_rows(count=70)
        now = datetime(2026, 11, 27, 10, 10, tzinfo=ZoneInfo("Asia/Seoul"))
        result = evaluate_fast_stochastic_10m(frame, now=now, market="KOR")
        self.assertEqual(result["timeframe_minutes"], 10)
        self.assertEqual(result["source"], "KIS_1M_AGGREGATED_COMPLETED_10M")


if __name__ == "__main__":
    unittest.main()
