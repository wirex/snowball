import math
import unittest

from forecast_engine import SIMPLE_US_WEIGHTS
from trading_strategy import (
    STRATEGY_ID,
    TREND_FAST_EMA_PERIOD,
    TREND_SLOW_EMA_PERIOD,
    evaluate_strategy,
)


START = 1_800_000_000


def make_bars(closes, *, last_forming=False):
    bars = []
    for index, close in enumerate(closes):
        bars.append({
            "timestamp": START + index * 300,
            "open": close - 0.02,
            "high": close + 0.12,
            "low": close - 0.12,
            "close": close,
            "volume": 1000,
        })
    return bars


def evaluate(closes, *, state=None, now_offset=301, bars_1m=None):
    bars = make_bars(closes)
    return evaluate_strategy(
        "USA",
        bars_1m or [],
        bars,
        {
            "now_ts": bars[-1]["timestamp"] + now_offset,
            "state": state or {},
        },
    )


class TrendOnlyStrategyTests(unittest.TestCase):
    def test_strategy_is_the_new_ema_trend_engine(self):
        self.assertEqual(STRATEGY_ID, "EMA_TREND_12_26_V1")
        self.assertEqual(TREND_FAST_EMA_PERIOD, 12)
        self.assertEqual(TREND_SLOW_EMA_PERIOD, 26)

    def test_existing_six_etf_universe_and_weights_are_unchanged(self):
        self.assertEqual(
            SIMPLE_US_WEIGHTS,
            {
                "SOXX": 40.0,
                "VIXY": 25.0,
                "QQQ": 20.0,
                "USO": 5.0,
                "IEF": 5.0,
                "UUP": 5.0,
            },
        )
        self.assertAlmostEqual(sum(SIMPLE_US_WEIGHTS.values()), 100.0)

    def test_sustained_rising_five_minute_trend_confirms_bullish(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(closes)
        diagnostics = result["diagnostics"]

        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(diagnostics["trend_direction"], "BULLISH")
        self.assertEqual(diagnostics["trend_confirmation_bars"], 2)
        self.assertGreater(diagnostics["trend_ema_spread_pct"], 0.03)
        self.assertGreater(diagnostics["trend_slow_ema_slope_pct"], 0.02)
        self.assertEqual(result["selected_pattern"], STRATEGY_ID)

    def test_sustained_falling_five_minute_trend_confirms_bearish(self):
        closes = [130.0 - index * 0.18 for index in range(60)]
        result = evaluate(closes)
        diagnostics = result["diagnostics"]

        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(diagnostics["trend_direction"], "BEARISH")
        self.assertLess(diagnostics["trend_ema_spread_pct"], -0.03)
        self.assertLess(diagnostics["trend_slow_ema_slope_pct"], -0.02)

    def test_sideways_market_stays_wait(self):
        closes = [100.0 + (0.015 if index % 2 else -0.015) for index in range(60)]
        result = evaluate(closes, state={"last_accepted_direction": "BULLISH"})

        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])
        self.assertEqual(result["state"]["last_accepted_direction"], "BULLISH")

    def test_opposite_trend_requires_two_completed_confirmation_bars(self):
        rising = [100.0 + index * 0.2 for index in range(45)]
        # Reverse only the very end; one contrary completed close must not
        # immediately turn an established bullish trend into bearish.
        rising[-1] = rising[-2] - 0.5
        result = evaluate(rising, state={"last_accepted_direction": "BULLISH"})

        self.assertNotEqual(result["direction"], "BEARISH")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])
        self.assertEqual(result["previous_direction"], "BULLISH")

    def test_two_consecutive_bearish_trend_confirmations_emit_one_flip(self):
        closes = [130.0 - index * 0.2 for index in range(60)]
        result = evaluate(closes, state={"last_accepted_direction": "BULLISH"})

        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["state"]["last_accepted_direction"], "BEARISH")

    def test_same_confirmed_trend_does_not_emit_duplicate_entry_event(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(closes, state={"last_accepted_direction": "BULLISH"})

        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])

    def test_insufficient_five_minute_history_stays_wait(self):
        closes = [100.0 + index * 0.3 for index in range(20)]
        result = evaluate(closes)

        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])
        self.assertIn("부족", result["reason"])

    def test_forming_five_minute_bar_is_ignored(self):
        bars = make_bars([100.0 + index * 0.2 for index in range(60)])
        now_ts = bars[-1]["timestamp"] + 120
        result = evaluate_strategy(
            "USA", [], bars,
            {"now_ts": now_ts, "state": {}},
        )

        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["completed_5m_bars"], 59)
        self.assertAlmostEqual(
            result["diagnostics"]["trend_latest_close"], bars[-2]["close"]
        )

    def test_stale_five_minute_data_stays_wait(self):
        closes = [100.0 + index * 0.2 for index in range(60)]
        bars = make_bars(closes)
        result = evaluate_strategy(
            "USA", [], bars,
            {
                "now_ts": bars[-1]["timestamp"] + 300 + 901,
                "state": {},
            },
        )

        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertIn("지연", result["reason"])

    def test_large_recent_bar_gap_stays_wait(self):
        closes = [100.0 + index * 0.2 for index in range(60)]
        bars = make_bars(closes)
        bars[-1]["timestamp"] = bars[-2]["timestamp"] + 1800
        result = evaluate_strategy(
            "USA", [], bars,
            {"now_ts": bars[-1]["timestamp"] + 301, "state": {}},
        )

        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertIn("공백", result["reason"])

    def test_one_minute_bars_cannot_override_five_minute_trend(self):
        flat_5m = [100.0] * 60
        falling_1m = [
            {"timestamp": START + index * 60, "close": 100.0 - index * 0.2}
            for index in range(200)
        ]
        result = evaluate(flat_5m, bars_1m=falling_1m)

        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_korean_market_does_not_use_usa_trend_plugin(self):
        result = evaluate_strategy("KOR", [], [], {"now_ts": START, "state": {}})

        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])
        self.assertIn("USA/SOXL 전용", result["reason"])


if __name__ == "__main__":
    unittest.main()