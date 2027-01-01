"""USA market history warm-up and completed-3m BOS direction contract."""
import unittest
from pathlib import Path

from trading_strategy import (
    BOS_LOOKBACK_BARS,
    BOS_MAX_AGE_BARS,
    _bos_snapshot,
    _completed_3m_bars,
    evaluate_strategy,
)


ROOT = Path(__file__).resolve().parents[1]


def _one_minute_rows(bucket_count=11, *, breakout=False):
    """Create contiguous completed 1m OHLC rows that aggregate into 3m candles."""
    start = 1_800_000_000.0  # Unix minute and 3-minute boundary.
    rows = []
    for index in range(bucket_count * 3):
        bucket = index // 3
        close = 100.0
        high = 101.0
        low = 99.0
        if breakout and bucket == bucket_count - 1:
            close = (100.3, 100.8, 102.0)[index % 3]
            high = max(101.0, close + 0.2)
            low = min(99.0, close - 0.2)
        rows.append({
            "timestamp": start + index * 60.0,
            "open": close,
            "high": high,
            "low": low,
            "close": close,
            "volume": 1000.0,
            "_source_exchange": "NASD",
            "_source_session": "REGULAR",
            "_cycle_key": "20261213",
        })
    return rows, start


class TestUsaBosWarmup(unittest.TestCase):
    def test_usa_history_merge_keeps_completed_bar_data_available_before_bos_evaluation(self):
        market_data = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        regime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("_symbol_market_db_get_bars(", market_data)
        self.assertIn("history_5m = _symbol_market_db_get_bars(", market_data)
        self.assertIn("minute_bars = _symbol_market_db_get_bars(", market_data)
        self.assertIn("SYMBOL SQLITE: DAY→PREMARKET→REGULAR→AFTER", market_data)
        self.assertIn("_completed_3m_bars(one_minute_bars, now_ts)", (ROOT / "trading_strategy.py").read_text(encoding="utf-8"))
        self.assertIn('"USA_BOS_3M_ONLY_V1"', regime)

    def test_forming_three_minute_bucket_is_excluded_until_all_three_minutes_complete(self):
        rows, start = _one_minute_rows(bucket_count=1)
        before_close = _completed_3m_bars(rows, start + 179.0)
        at_close = _completed_3m_bars(rows, start + 180.0)
        self.assertEqual(before_close, [])
        self.assertEqual(len(at_close), 1)
        self.assertEqual(at_close[0]["timestamp"], start)
        self.assertEqual(at_close[0]["close"], 100.0)

    def test_missing_minute_breaks_three_minute_candle_continuity(self):
        rows, start = _one_minute_rows(bucket_count=1)
        rows.pop(1)
        self.assertEqual(_completed_3m_bars(rows, start + 180.0), [])

    def test_bos_waits_until_eleven_completed_three_minute_bars_are_available(self):
        rows, start = _one_minute_rows(bucket_count=BOS_LOOKBACK_BARS)
        completed = _completed_3m_bars(rows, start + BOS_LOOKBACK_BARS * 180.0)
        self.assertEqual(len(completed), BOS_LOOKBACK_BARS)
        snapshot = _bos_snapshot(completed)
        self.assertFalse(snapshot["ready"])
        self.assertEqual(snapshot["direction"], "WAIT")
        self.assertEqual(snapshot["state"], "DATA_WAIT")

    def test_bos_direction_is_official_even_when_etf_reference_disagrees(self):
        rows, start = _one_minute_rows(bucket_count=BOS_LOOKBACK_BARS + 1, breakout=True)
        now_ts = start + (BOS_LOOKBACK_BARS + 1) * 180.0
        result = evaluate_strategy(
            "USA",
            rows,
            [],
            {
                "now_ts": now_ts,
                "session_date": "2026-12-13",
                "usa_etf_confirmation": {
                    "status": "READY",
                    "direction": "BEARISH",
                    "score": -42.0,
                    "confidence": 100.0,
                    "reason": "contradictory reference only",
                },
            },
        )
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["official_direction_confirmation"], "BOS_ONLY")
        self.assertEqual(result["diagnostics"]["bos_confirmation_direction"], "BULLISH")
        self.assertFalse(result["diagnostics"]["etf_can_block_official_direction"])
        self.assertFalse(result["diagnostics"]["ema_can_block_official_direction"])
        self.assertEqual(BOS_LOOKBACK_BARS, 10)
        self.assertEqual(BOS_MAX_AGE_BARS, 10)

    def test_status_shows_bos_progress_and_keeps_ema_reference_only(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        strategy = (ROOT / "trading_strategy.py").read_text(encoding="utf-8")
        self.assertIn("BOS =", runtime)
        self.assertIn("완료 3분봉 BOS 데이터 확인 대기", runtime)
        self.assertIn("EMA 방향 제안 진단", runtime)
        self.assertIn('"ema_role": "DIAGNOSTIC_ONLY"', strategy)
        self.assertIn('"etf_role": "REFERENCE_ONLY"', strategy)
        self.assertNotIn("trend_ready", runtime)
        self.assertNotIn("_quant_5m_progress_percent", runtime)


if __name__ == "__main__":
    unittest.main()
