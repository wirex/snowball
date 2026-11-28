import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from fast_stochastic import (
    build_completed_10m_bars,
    calculate_fast_stochastic_10m,
    evaluate_fast_stochastic_10m,
)


def make_kor_minute_rows(start="202611270900", count=20, missing=(), short_time=False):
    base = datetime.strptime(start, "%Y%m%d%H%M")
    rows = []
    missing = set(missing)
    for offset in range(count):
        if offset in missing:
            continue
        stamp = base + timedelta(minutes=offset)
        price = 100.0 + offset * 0.1
        time_key = stamp.strftime("%H%M") if short_time else stamp.strftime("%H%M%S")
        rows.append({
            "stck_bsop_date": stamp.strftime("%Y%m%d"),
            "stck_cntg_hour": time_key,
            "stck_oprc": price,
            "stck_hgpr": price + 0.2,
            "stck_lwpr": price - 0.2,
            "stck_prpr": price + 0.05,
            "cntg_vol": 100,
        })
    return pd.DataFrame(rows)


def make_10m_bars(close, count=16):
    base = datetime(2026, 11, 27, 9, 0)
    return [
        {
            "bar_key": (base + timedelta(minutes=index * 10 + 9)).strftime("%Y%m%d%H%M"),
            "session_date": "20261127",
            "high": 101.0,
            "low": 1.0,
            "close": float(close),
        }
        for index in range(count)
    ]


class TestFastStochastic10m(unittest.TestCase):
    def test_aggregates_only_two_complete_contiguous_kor_ten_minute_bars(self):
        frame = make_kor_minute_rows(count=20)
        now = datetime(2026, 11, 27, 9, 20, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_10m_bars(frame, now=now, market="KOR")
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars.iloc[0]["bar_key"], "202611270909")
        self.assertEqual(bars.iloc[1]["bar_key"], "202611270919")
        self.assertTrue((bars["minute_count"] == 10).all())

    def test_accepts_kor_time_without_seconds(self):
        frame = make_kor_minute_rows(count=10, short_time=True)
        now = datetime(2026, 11, 27, 9, 10, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_10m_bars(frame, now=now, market="KOR")
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars.iloc[0]["bar_key"], "202611270909")

    def test_discards_bucket_with_missing_source_minute(self):
        frame = make_kor_minute_rows(count=20, missing=(4,))
        now = datetime(2026, 11, 27, 9, 20, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_10m_bars(frame, now=now, market="KOR")
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars.iloc[0]["bar_key"], "202611270919")

    def test_does_not_use_forming_minute_or_incomplete_ten_minute_bucket(self):
        frame = make_kor_minute_rows(count=10)
        now = datetime(2026, 11, 27, 9, 9, 30, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_10m_bars(frame, now=now, market="KOR")
        self.assertTrue(bars.empty)

    def test_fast_stochastic_14_3_oversold_k_emits_buy(self):
        result = calculate_fast_stochastic_10m(make_10m_bars(5.0))
        self.assertTrue(result["ready"])
        self.assertEqual(result["k_period"], 14)
        self.assertEqual(result["d_period"], 3)
        self.assertEqual(result["signal"], "BUY")
        self.assertLessEqual(result["fast_k"], 17.0)
        self.assertIsNotNone(result["fast_d"])

    def test_fast_stochastic_14_3_overbought_k_emits_sell(self):
        result = calculate_fast_stochastic_10m(make_10m_bars(95.0))
        self.assertTrue(result["ready"])
        self.assertEqual(result["signal"], "SELL")
        self.assertGreaterEqual(result["fast_k"], 83.0)
        self.assertIsNotNone(result["fast_d"])

    def test_buy_threshold_is_inclusive_at_17(self):
        result = calculate_fast_stochastic_10m(make_10m_bars(18.0))
        self.assertAlmostEqual(result["fast_k"], 17.0)
        self.assertEqual(result["signal"], "BUY")
        self.assertEqual(result["oversold"], 17.0)
        self.assertEqual(result["overbought"], 83.0)

    def test_sell_threshold_is_inclusive_at_83(self):
        result = calculate_fast_stochastic_10m(make_10m_bars(84.0))
        self.assertAlmostEqual(result["fast_k"], 83.0)
        self.assertEqual(result["signal"], "SELL")
        self.assertEqual(result["oversold"], 17.0)
        self.assertEqual(result["overbought"], 83.0)

    def test_mid_range_is_wait(self):
        result = calculate_fast_stochastic_10m(make_10m_bars(50.0))
        self.assertTrue(result["ready"])
        self.assertEqual(result["zone"], "NEUTRAL")
        self.assertEqual(result["signal"], "WAIT")

    def test_requires_sixteen_complete_bars_for_fast_14_3(self):
        result = calculate_fast_stochastic_10m(make_10m_bars(5.0, count=15))
        self.assertFalse(result["ready"])
        self.assertEqual(result["signal"], "DATA_WAIT")
        self.assertEqual(result["required_bars"], 16)

    def test_minute_frame_evaluator_reports_timeframe_and_source(self):
        frame = make_kor_minute_rows(count=170)
        now = datetime(2026, 11, 27, 11, 50, tzinfo=ZoneInfo("Asia/Seoul"))
        result = evaluate_fast_stochastic_10m(frame, now=now, market="KOR")
        self.assertEqual(result["timeframe_minutes"], 10)
        self.assertEqual(result["source"], "KIS_1M_AGGREGATED_COMPLETED_10M")
        self.assertTrue(result["ready"])


if __name__ == "__main__":
    unittest.main()
