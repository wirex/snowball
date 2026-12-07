"""Tests for timestamp-based analysis of sparse but real completed ETF candles."""
import unittest

from forecast_engine import analyze_completed_trend, _factor_signal


class SparseCompletedTrendTests(unittest.TestCase):
    def test_kor_opening_session_uses_only_same_day_real_one_minute_bars(self):
        from datetime import datetime, timedelta, timezone

        kst = timezone(timedelta(hours=9))
        base = datetime(2026, 12, 7, 9, 0, tzinfo=kst).timestamp()
        bars = []
        # Prior-session data must never be used as an opening-session horizon.
        for index in range(30):
            bars.append({
                "timestamp": base - 86400 + index * 60,
                "open": 90.0 + index,
                "high": 90.2 + index,
                "low": 89.8 + index,
                "close": 90.0 + index,
            })
        for index in range(19):
            close = 100.0 + index * 0.12
            bars.append({
                "timestamp": base + index * 60,
                "open": close - 0.03,
                "high": close + 0.08,
                "low": close - 0.08,
                "close": close,
            })

        result = analyze_completed_trend(
            bars, input_interval_minutes=1, opening_session=True
        )

        self.assertEqual(result["basis"], "KOR_OPENING_SESSION_1M_STRUCTURE")
        self.assertTrue(result["ready"], result)
        self.assertEqual(result["bar_interval_minutes"], 1)
        self.assertEqual(result["bars_used"], 19)
        self.assertEqual(result["five_minute_bars"], 19)
        self.assertIn("전일 데이터 제외", result["reason"])
        self.assertGreater(result["trend_score"], 0.0)

    def test_kor_opening_session_waits_until_ten_same_day_bars_exist(self):
        from datetime import datetime, timedelta, timezone

        kst = timezone(timedelta(hours=9))
        base = datetime(2026, 12, 7, 9, 0, tzinfo=kst).timestamp()
        bars = [{
            "timestamp": base + index * 60,
            "open": 100.0 + index,
            "high": 101.0 + index,
            "low": 99.0 + index,
            "close": 100.5 + index,
        } for index in range(9)]

        result = analyze_completed_trend(
            bars, input_interval_minutes=1, opening_session=True
        )

        self.assertFalse(result["ready"])
        self.assertEqual(result["trend_direction"], "WAIT")
        self.assertEqual(result["bars_used"], 9)
        self.assertIn("부족(9/10)", result["reason"])

    def test_sparse_native_five_minute_history_uses_elapsed_time_without_fabrication(self):
        base = 1_800_000_000.0
        bars = []
        for index in range(120):
            # Omit every fourth bucket's third candle to model a thinly traded ETF.
            if index % 4 == 2:
                continue
            close = 100.0 + index * 0.15
            bars.append({
                "timestamp": base + index * 300.0,
                "open": close - 0.05,
                "high": close + 0.25,
                "low": close - 0.25,
                "close": close,
                "volume": 100.0,
            })

        result = analyze_completed_trend(
            bars, input_interval_minutes=5
        )

        self.assertTrue(result["ready"], result)
        self.assertEqual(
            result["basis"], "COMMON_TIME_BASED_SPARSE_5M_STRUCTURE"
        )
        self.assertTrue(result["gaps_present"])
        self.assertLess(result["consecutive_five_minute_bars"], 10)
        self.assertEqual(result["five_minute_bars"], len(bars))
        self.assertEqual(result["bars_used"], len(bars))
        self.assertIn("15m", result["horizons_used"])
        self.assertTrue(result["horizon_returns_pct"])
        self.assertGreater(result["trend_score"], 0.0)
        self.assertEqual(result["trend_direction"], "BULLISH")

    def test_sparse_history_with_fewer_than_ten_real_bars_stays_wait(self):
        base = 1_800_000_000.0
        bars = [
            {
                "timestamp": base + index * 600.0,
                "open": 100.0 + index,
                "high": 101.0 + index,
                "low": 99.0 + index,
                "close": 100.5 + index,
                "volume": 10.0,
            }
            for index in range(9)
        ]

        result = analyze_completed_trend(
            bars, input_interval_minutes=5
        )

        self.assertFalse(result["ready"])
        self.assertEqual(result["trend_direction"], "WAIT")
        self.assertEqual(result["five_minute_bars"], 9)
        self.assertEqual(result["required_bars"], 10)

    def test_sparse_trend_wait_reason_survives_factor_diagnostics(self):
        now_ts = 1_800_000_000.0
        detail = "희소 5m 구조 구간 데이터 부족(7/6/9; 각 구간 2개 이상 필요)"
        snapshot = {
            "source": "KIS OpenAPI",
            "timestamp": now_ts,
            "last": 19.05,
            "source_frequency": "5m",
            "trend": {
                "ready": False,
                "trend_score": None,
                "five_minute_bars": 22,
                "required_bars": 10,
                "basis": "COMMON_TIME_BASED_SPARSE_5M_STRUCTURE",
                "reason": detail,
            },
        }

        signal, row, reason = _factor_signal(
            "VIXY",
            snapshot,
            now_ts=now_ts,
            max_age_sec=86400.0,
            inverse=True,
            allow_trend_only=False,
        )

        self.assertIsNone(signal)
        self.assertEqual(row["trend_bars"], 22)
        self.assertEqual(row["trend_reason"], detail)
        self.assertIn(detail, reason)
        self.assertIn("실측 22봉", reason)


    def test_dense_native_five_minute_history_keeps_existing_scoring_path(self):
        base = 1_800_000_000.0
        bars = []
        for index in range(60):
            close = 100.0 + index * 0.10
            bars.append({
                "timestamp": base + index * 300.0,
                "open": close - 0.02,
                "high": close + 0.15,
                "low": close - 0.15,
                "close": close,
                "volume": 100.0,
            })

        result = analyze_completed_trend(
            bars, input_interval_minutes=5
        )

        self.assertTrue(result["ready"], result)
        self.assertEqual(
            result["basis"], "COMMON_MULTI_HORIZON_5M_OHLC_STRUCTURE"
        )
        self.assertEqual(result["five_minute_bars"], 60)


if __name__ == "__main__":
    unittest.main()
