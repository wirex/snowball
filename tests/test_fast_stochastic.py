import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from fast_stochastic import (
    build_completed_10m_bars,
    build_completed_3m_bars,
    calculate_fast_stochastic_10m,
    detect_bearish_bos_3m,
    summarize_nxt_premarket_quotes,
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


def make_10m_bars(close, count=17):
    base = datetime(2026, 11, 27, 9, 0)
    return [
        {
            "bar_key": (base + timedelta(minutes=index * 5 + 4)).strftime("%Y%m%d%H%M"),
            "session_date": "20261127",
            "high": 101.0,
            "low": 1.0,
            "close": float(close),
        }
        for index in range(count)
    ]


def make_kd_cross_bars(values=(10.0, 5.0, 5.0, 12.0)):
    base = datetime(2026, 11, 26, 13, 0)
    closes = [10.0] * 13 + list(values)
    return [
        {
            "bar_key": (base + timedelta(minutes=index * 5)).strftime("%Y%m%d%H%M"),
            "session_date": "20261126",
            "high": 101.0,
            "low": 1.0,
            "close": float(close),
        }
        for index, close in enumerate(closes)
    ]


def make_usa_minute_rows(start="202611271000", count=90, missing=()):
    base = datetime.strptime(start, "%Y%m%d%H%M")
    rows = []
    missing = set(missing)
    for offset in range(count):
        if offset in missing:
            continue
        stamp = base + timedelta(minutes=offset)
        price = 50.0 + offset * 0.05
        minute_key = stamp.strftime("%Y%m%d%H%M")
        rows.append({
            "minute_key": minute_key, "session": "DAY",
            "session_date": "20261127", "open": price,
            "high": price + 0.10, "low": price - 0.10,
            "close": price + 0.02, "volume": 100,
        })
    frame = pd.DataFrame(rows)
    frame.attrs["bar_timezone"] = "America/New_York"
    return frame


class TestFastStochastic10m(unittest.TestCase):
    def test_aggregates_only_four_complete_contiguous_kor_five_minute_bars(self):
        frame = make_kor_minute_rows(count=20)
        now = datetime(2026, 11, 27, 9, 20, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_10m_bars(frame, now=now, market="KOR")
        self.assertEqual(len(bars), 4)
        self.assertEqual(bars.iloc[0]["bar_key"], "202611270904")
        self.assertEqual(bars.iloc[1]["bar_key"], "202611270909")
        self.assertEqual(bars.iloc[2]["bar_key"], "202611270914")
        self.assertEqual(bars.iloc[3]["bar_key"], "202611270919")
        self.assertTrue((bars["minute_count"] == 5).all())

    def test_accepts_kor_time_without_seconds(self):
        frame = make_kor_minute_rows(count=5, short_time=True)
        now = datetime(2026, 11, 27, 9, 5, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_10m_bars(frame, now=now, market="KOR")
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars.iloc[0]["bar_key"], "202611270904")

    def test_discards_bucket_with_missing_source_minute(self):
        frame = make_kor_minute_rows(count=10, missing=(4,))
        now = datetime(2026, 11, 27, 9, 20, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_10m_bars(frame, now=now, market="KOR")
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars.iloc[0]["bar_key"], "202611270909")

    def test_does_not_use_forming_minute_or_incomplete_five_minute_bucket(self):
        frame = make_kor_minute_rows(count=5)
        now = datetime(2026, 11, 27, 9, 4, 30, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_10m_bars(frame, now=now, market="KOR")
        self.assertTrue(bars.empty)

    def test_fast_stochastic_buy_requires_kd_bullish_cross_at_or_below_20(self):
        result = calculate_fast_stochastic_10m(make_kd_cross_bars())
        self.assertTrue(result["ready"])
        self.assertEqual(result["required_bars"], 17)
        self.assertEqual(result["k_period"], 14)
        self.assertEqual(result["d_period"], 3)
        self.assertEqual(result["signal"], "BUY")
        self.assertTrue(result["bullish_cross"])
        self.assertLessEqual(result["fast_k"], 20.0)
        self.assertGreater(result["fast_k"], result["fast_d"])
        self.assertLessEqual(result["previous_fast_k"], result["previous_fast_d"])

    def test_buy_threshold_includes_exactly_20(self):
        result = calculate_fast_stochastic_10m(
            make_kd_cross_bars(values=(10.0, 5.0, 5.0, 21.0))
        )
        self.assertAlmostEqual(result["fast_k"], 20.0)
        self.assertTrue(result["bullish_cross"])
        self.assertEqual(result["signal"], "BUY")

    def test_oversold_without_kd_cross_is_wait(self):
        result = calculate_fast_stochastic_10m(
            make_kd_cross_bars(values=(10.0, 12.0, 11.0, 9.0))
        )
        self.assertTrue(result["ready"])
        self.assertEqual(result["signal"], "WAIT")
        self.assertEqual(result["zone"], "OVERSOLD")
        self.assertFalse(result["bullish_cross"])

    def test_kd_cross_above_20_is_not_buy(self):
        result = calculate_fast_stochastic_10m(
            make_kd_cross_bars(values=(10.0, 5.0, 5.0, 30.0))
        )
        self.assertTrue(result["ready"])
        self.assertTrue(result["bullish_cross"])
        self.assertGreater(result["fast_k"], 20.0)
        self.assertEqual(result["signal"], "WAIT")

    def test_standard_overbought_default_is_80(self):
        result = calculate_fast_stochastic_10m(make_10m_bars(85.0))
        self.assertTrue(result["ready"])
        self.assertEqual(result["overbought"], 80.0)
        self.assertEqual(result["zone"], "OVERBOUGHT")
        self.assertEqual(result["signal"], "WAIT")

    def test_stochastic_overbought_does_not_generate_sell(self):
        result = calculate_fast_stochastic_10m(make_10m_bars(90.0))
        self.assertTrue(result["ready"])
        self.assertEqual(result["zone"], "OVERBOUGHT")
        self.assertEqual(result["signal"], "WAIT")

    def test_mid_range_is_wait(self):
        result = calculate_fast_stochastic_10m(make_10m_bars(50.0))
        self.assertTrue(result["ready"])
        self.assertEqual(result["zone"], "NEUTRAL")
        self.assertEqual(result["signal"], "WAIT")

    def test_requires_seventeen_complete_bars_for_kd_crossover(self):
        result = calculate_fast_stochastic_10m(make_10m_bars(5.0, count=16))
        self.assertFalse(result["ready"])
        self.assertEqual(result["signal"], "DATA_WAIT")
        self.assertEqual(result["required_bars"], 17)

    
    def test_build_completed_3m_bars_uses_three_source_minutes(self):
        frame = make_kor_minute_rows(count=6)
        now = datetime(2026, 11, 27, 9, 6, tzinfo=ZoneInfo("Asia/Seoul"))
        bars = build_completed_3m_bars(frame, now=now, market="KOR")
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars.iloc[0]["bar_key"], "202611270902")
        self.assertEqual(bars.iloc[1]["bar_key"], "202611270905")

    def test_bearish_bos_requires_completed_close_below_confirmed_swing_low(self):
        bars = [
            {"bar_key": str(i), "high": high, "low": low, "close": close}
            for i, (high, low, close) in enumerate([
                (13, 10, 12), (12, 9, 11), (11, 8, 10),
                (8, 5, 6), (11, 8, 10), (12, 9, 11),
                (6, 4, 4.5),
            ])
        ]
        result = detect_bearish_bos_3m(bars)
        self.assertTrue(result["ready"])
        self.assertTrue(result["event"])
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["pivot_bar_key"], "3")
        self.assertEqual(result["level"], 5.0)

    def test_nxt_premarket_context_uses_breadth_and_average_move(self):
        result = summarize_nxt_premarket_quotes([
            {"ticker": "005930", "change_pct": 0.40},
            {"ticker": "000660", "change_pct": 0.25},
            {"ticker": "005380", "change_pct": 0.18},
            {"ticker": "035420", "change_pct": -0.02},
        ])
        self.assertTrue(result["ready"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["symbol_count"], 4)

    def test_nxt_premarket_context_waits_when_too_few_quotes(self):
        result = summarize_nxt_premarket_quotes([
            {"ticker": "005930", "change_pct": 0.50},
            {"ticker": "000660", "change_pct": 0.30},
        ])
        self.assertFalse(result["ready"])
        self.assertEqual(result["direction"], "UNKNOWN")


    def test_usa_completed_five_minute_bars_and_fast_stochastic_are_ready(self):
        frame = make_usa_minute_rows(count=90)
        now = datetime(2026, 11, 27, 11, 30, tzinfo=ZoneInfo("America/New_York"))
        bars = build_completed_10m_bars(
            frame, now=now, market="USA", width_minutes=5
        )
        self.assertEqual(len(bars), 18)
        self.assertEqual(bars.iloc[0]["bar_key"], "202611271004")
        result = calculate_fast_stochastic_10m(bars)
        self.assertTrue(result["ready"])
        self.assertEqual(result["required_bars"], 17)
        self.assertEqual(result["signal"], "WAIT")

    def test_minute_frame_evaluator_reports_timeframe_and_source(self):
        frame = make_kor_minute_rows(count=170)
        now = datetime(2026, 11, 27, 11, 50, tzinfo=ZoneInfo("Asia/Seoul"))
        result = evaluate_fast_stochastic_10m(frame, now=now, market="KOR")
        self.assertEqual(result["timeframe_minutes"], 5)
        self.assertEqual(result["source"], "KIS_1M_AGGREGATED_COMPLETED_5M")
        self.assertTrue(result["ready"])


if __name__ == "__main__":
    unittest.main()
