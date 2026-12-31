"""USA 3m EMA-primary direction and observer-only box regressions."""
import unittest
from pathlib import Path

from trading_strategy import (
    BOX_PRIMARY_LOOKBACK_BARS,
    BOX_PRIMARY_TIMEFRAME_MINUTES,
    BOX_SHADOW_LOOKBACK_BARS,
    VERSION,
    STRATEGY_ID,
    _box_breakout_snapshot,
    _completed_3m_bars,
    evaluate_strategy,
)


START = 1_800_000_000


def bar(timestamp, close, *, high=None, low=None, source="NAS"):
    return {
        "timestamp": float(timestamp),
        "open": float(close),
        "high": float(high if high is not None else close + 0.05),
        "low": float(low if low is not None else close - 0.05),
        "close": float(close),
        "volume": 100.0,
        "_source_exchange": source,
        "_source_session": "REGULAR",
        "_cycle_key": "USA:20261223:REGULAR",
    }


def bullish_etf():
    return {
        "status": "READY",
        "score": 22.0,
        "confidence": 82.0,
        "score_direction": "BULLISH",
        "change_direction": "BEARISH",
        "direction": "BULLISH",
        "delta": -1.25,
        "recent_deltas": [0.7, 0.85, -1.25],
        "bucket": "202612231500",
        "source_key": "QQQ:1800000000|SOXX:1800000000",
    }


def bearish_etf():
    return {
        "status": "READY",
        "score": -22.0,
        "confidence": 82.0,
        "score_direction": "BEARISH",
        "change_direction": "BULLISH",
        "direction": "BEARISH",
        "delta": 1.25,
        "recent_deltas": [-0.7, -0.85, 1.25],
        "bucket": "202612231500",
        "source_key": "QQQ:1800000000|SOXX:1800000000",
    }


def rising_1m(count=180):
    rows = []
    for index in range(count):
        close = 90.0 + index * 0.10
        rows.append(bar(START + index * 60, close))
    return rows


def falling_1m(count=180):
    rows = []
    for index in range(count):
        close = 120.0 - index * 0.10
        rows.append(bar(START + index * 60, close))
    return rows


class USABOXBreakoutTests(unittest.TestCase):
    def test_primary_box_default_is_three_minute_observer_and_shadow_is_one_minute(self):
        self.assertEqual(BOX_PRIMARY_TIMEFRAME_MINUTES, 3)
        self.assertEqual(BOX_PRIMARY_LOOKBACK_BARS, 10)
        self.assertEqual(BOX_SHADOW_LOOKBACK_BARS, 20)

    def test_three_minute_box_snapshot_works_independently_as_observer(self):
        bars = [
            bar(START + index * 180, 100.0, high=101.0, low=99.0)
            for index in range(10)
        ]
        bars.append(bar(START + 10 * 180, 101.5, high=102.0, low=101.2))
        result = _box_breakout_snapshot(
            bars,
            timeframe_minutes=3,
            lookback_bars=10,
            now_ts=START + 11 * 180,
            label="3분봉(관찰)",
            max_bar_age_seconds=360.0,
        )
        self.assertTrue(result["ready"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["state"], "BREAKOUT_UP")

    def test_incomplete_or_gapped_one_minute_bars_are_not_synthesized_into_three_minute_bars(self):
        rows = rising_1m(18)
        del rows[4]
        now_ts = rows[-1]["timestamp"] + 61
        aggregated = _completed_3m_bars(rows, now_ts)
        self.assertLess(len(aggregated), 6)
        self.assertTrue(all(
            aggregated[index]["timestamp"] % 180 == 0
            for index in range(len(aggregated))
        ))
        self.assertNotIn(START + 180, [item["timestamp"] for item in aggregated])

    def test_opposite_etf_reference_does_not_block_bearish_ema_and_bos(self):
        rows = falling_1m()
        now_ts = rows[-1]["timestamp"] + 61
        result = evaluate_strategy(
            "USA",
            rows,
            [],
            {
                "now_ts": now_ts,
                "usa_etf_confirmation": bullish_etf(),
                "state": {},
            },
        )
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["ema_direction"], "BEARISH")
        self.assertEqual(result["diagnostics"]["etf_reference_direction"], "BULLISH")
        self.assertFalse(result["diagnostics"]["ema_can_block_official_direction"])
        self.assertFalse(result["diagnostics"]["etf_can_block_official_direction"])
        self.assertTrue(result["diagnostics"]["ema_bos_direction_agreement"])
        self.assertTrue(result["diagnostics"]["box_primary_is_observation_only"])
        self.assertFalse(result["diagnostics"]["box_primary_signal_gate_enabled"])

    def test_no_three_minute_ema_history_blocks_direction_even_if_etf_is_bullish(self):
        result = evaluate_strategy(
            "USA",
            [],
            [],
            {
                "now_ts": START + 1000,
                "usa_etf_confirmation": bullish_etf(),
                "state": {},
            },
        )
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["etf_reference_status"], "READY")
        self.assertEqual(result["diagnostics"]["ema_direction"], "WAIT")
        self.assertEqual(result["diagnostics"]["etf_reference_direction"], "BULLISH")

    def test_one_minute_box_is_observation_only_and_does_not_issue_direction(self):
        rows = rising_1m(36)
        rows[-1]["high"] = rows[-1]["close"] + 0.2
        rows[-1]["low"] = rows[-1]["close"] - 0.2
        now_ts = rows[-1]["timestamp"] + 61
        result = evaluate_strategy(
            "USA",
            rows,
            [],
            {
                "now_ts": now_ts,
                "usa_etf_confirmation": bullish_etf(),
                "state": {},
            },
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["bos_confirmation_direction"], "BULLISH")
        self.assertTrue(result["diagnostics"]["ema_bos_direction_agreement"])
        self.assertTrue(result["diagnostics"]["box_shadow_is_observation_only"])
        self.assertTrue(result["entry_allowed"])

    def test_opposite_etf_reference_does_not_block_ema_reversal(self):
        rows = rising_1m()
        now_ts = rows[-1]["timestamp"] + 61
        result = evaluate_strategy(
            "USA",
            rows,
            [],
            {
                "now_ts": now_ts,
                "usa_etf_confirmation": bearish_etf(),
                "state": {
                    "last_accepted_direction": "BEARISH",
                    "last_signal_pattern": STRATEGY_ID,
                },
            },
        )
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["ema_candidate_direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["etf_reference_direction"], "BEARISH")
        self.assertEqual(result["state"]["last_accepted_direction"], "BULLISH")

    def test_invalid_etf_inputs_do_not_block_valid_ema_direction(self):
        result = evaluate_strategy(
            "USA",
            rising_1m(),
            [],
            {
                "now_ts": START + 180 * 60 + 61,
                "usa_etf_confirmation": {
                    "status": "DATA_WAIT",
                    "score": None,
                    "confidence": 0.0,
                    "score_direction": "WAIT",
                    "direction": "WAIT",
                },
                "state": {},
            },
        )
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["etf_reference_status"], "DATA_WAIT")

    def test_release_version_is_date_based(self):
        server = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf-8")
        version_line = next(line for line in server.splitlines() if line.startswith('VERSION = "'))
        self.assertEqual(VERSION, version_line.split('"')[1])


if __name__ == "__main__":
    unittest.main()
