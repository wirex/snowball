"""Tests for the shared pattern engine's SHADOW-only signal contract."""
import unittest

from common_pattern_engine import (
    ENGINE_ID,
    PROFILES,
    VERSION,
    evaluate_common_pattern,
)


def make_bars(count=120, start=1_800_000_000, change_pct=0.04, initial=100.0):
    bars = []
    price = initial
    for index in range(count):
        open_price = price
        price = price * (1.0 + change_pct / 100.0)
        bars.append({
            "timestamp": float(start + index * 60),
            "open": open_price,
            "high": max(open_price, price) * 1.0004,
            "low": min(open_price, price) * 0.9996,
            "close": price,
            "volume": 1000.0 + index,
        })
    return bars


class CommonPatternEngineTests(unittest.TestCase):
    def test_version_profiles_and_engine_identity(self):
        self.assertEqual(VERSION, "12.16.07")
        self.assertEqual(ENGINE_ID, "COMMON_PATTERN_ENGINE_V1")
        self.assertNotEqual(
            PROFILES["KOR"]["pivot_reversal_pct"],
            PROFILES["USA"]["pivot_reversal_pct"],
        )
        self.assertNotEqual(
            PROFILES["KOR"]["pivot_change_pct"],
            PROFILES["USA"]["pivot_change_pct"],
        )

    def test_rising_structure_creates_bullish_official_direction(self):
        bars = make_bars()
        result = evaluate_common_pattern(
            "KOR", bars, now_ts=bars[-1]["timestamp"] + 60.0
        )
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["event"])
        self.assertNotEqual(result["selected_pattern"], "RAPID_MOVE")
        self.assertFalse(result["shadow_only"])
        self.assertFalse(result["broker_order_submitted"])

    def test_rapid_move_has_priority_over_kor_structure(self):
        bars = make_bars()
        previous = bars[-1]["close"]
        stamp = bars[-1]["timestamp"] + 60.0
        bars.append({
            "timestamp": stamp,
            "open": previous,
            "high": previous * 1.0002,
            "low": previous * 0.985,
            "close": previous * 0.988,
            "volume": 10000.0,
        })
        prior_state = {
            "last_accepted_direction": "BULLISH",
            "last_signal_timestamp": stamp - 600.0,
        }
        result = evaluate_common_pattern(
            "KOR", bars, now_ts=stamp + 60.0, state=prior_state
        )
        self.assertEqual(result["selected_pattern"], "RAPID_MOVE")
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["event"])

    def test_usa_countertrend_rapid_move_does_not_override_structure(self):
        bars = make_bars(change_pct=-0.05)
        stamp = bars[-1]["timestamp"] + 60.0
        previous = bars[-1]["close"]
        bars.append({
            "timestamp": stamp,
            "open": previous,
            "high": previous * 1.012,
            "low": previous * 0.999,
            "close": previous * 1.011,
            "volume": 12000.0,
        })
        result = evaluate_common_pattern(
            "USA", bars, now_ts=stamp + 60.0,
            state={"last_accepted_direction": "BEARISH", "last_signal_timestamp": stamp - 600.0},
        )
        self.assertEqual(result["rapid_move"]["direction"], "BULLISH")
        self.assertEqual(result["selected_pattern"], "TREND_30M")
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["event"])

    def test_rapid_move_can_decide_before_structural_warmup(self):
        bars = make_bars(count=4, change_pct=0.0)
        previous = bars[-2]["close"]
        bars[-1].update({
            "open": previous,
            "high": previous * 1.0002,
            "low": previous * 0.984,
            "close": previous * 0.985,
        })
        result = evaluate_common_pattern(
            "KOR", bars, now_ts=bars[-1]["timestamp"] + 60.0
        )
        self.assertEqual(result["bar_count"], 4)
        self.assertEqual(result["selected_pattern"], "RAPID_MOVE")
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["event"])
        self.assertFalse(result["broker_order_submitted"])

    def test_coordinator_holds_same_direction_and_requires_alternation(self):
        bars = make_bars()
        first = evaluate_common_pattern(
            "USA", bars, now_ts=bars[-1]["timestamp"] + 60.0
        )
        self.assertEqual(first["direction"], "BULLISH")
        self.assertTrue(first["event"])

        more = make_bars(
            count=1,
            start=int(bars[-1]["timestamp"] + 60.0),
            initial=bars[-1]["close"],
            change_pct=0.04,
        )
        continued = evaluate_common_pattern(
            "USA",
            bars + more,
            now_ts=more[-1]["timestamp"] + 60.0,
            state=first["state"],
        )
        self.assertEqual(continued["candidate_direction"], "BULLISH")
        self.assertEqual(continued["direction"], "BULLISH")
        self.assertFalse(continued["event"])
        self.assertEqual(continued["coordinator_status"], "SAME_DIRECTION_HOLD")

    def test_stale_completed_bars_fail_closed_without_erasing_direction(self):
        bars = make_bars()
        state = {
            "last_accepted_direction": "BEARISH",
            "last_signal_timestamp": bars[-1]["timestamp"],
        }
        result = evaluate_common_pattern(
            "KOR", bars,
            now_ts=bars[-1]["timestamp"] + 60.0 + 181.0,
            state=state,
        )
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["broker_order_submitted"])

    def test_unsupported_market_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_common_pattern("CRYPTO", make_bars())


if __name__ == "__main__":
    unittest.main()
