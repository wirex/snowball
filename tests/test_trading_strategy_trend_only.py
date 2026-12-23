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


def confirmation(direction):
    if direction == "BULLISH":
        deltas = [1.2, 0.8, -0.2]
        score = 24.0
    elif direction == "BEARISH":
        deltas = [-1.2, -0.8, 0.2]
        score = -24.0
    else:
        deltas = [0.0, 0.0]
        score = 0.0
    return {
        "status": "READY",
        "score": score,
        "delta": deltas[-1],
        "recent_deltas": deltas,
        "score_direction": direction,
        "change_direction": direction,
        "direction": direction,
    }


def evaluate(closes, *, state=None, now_offset=301, bars_1m=None, etf=None):
    bars = make_bars(closes)
    inferred = (
        "BULLISH" if closes[-1] > closes[0]
        else "BEARISH" if closes[-1] < closes[0]
        else "WAIT"
    )
    return evaluate_strategy(
        "USA",
        bars_1m or [],
        bars,
        {
            "now_ts": bars[-1]["timestamp"] + now_offset,
            "state": state or {},
            "usa_etf_confirmation": etf if etf is not None else confirmation(inferred),
        },
    )


class TrendOnlyStrategyTests(unittest.TestCase):
    def test_strategy_is_the_new_ema_trend_engine(self):
        self.assertEqual(STRATEGY_ID, "EMA_TREND_12_26_ETF_CONFIRM_V1")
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

    def test_short_five_minute_history_uses_available_ema_bars(self):
        closes = [100.0 + index * 0.3 for index in range(20)]
        result = evaluate(closes)

        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["completed_5m_bars"], 20)
        self.assertEqual(result["diagnostics"]["trend_ema_warmup_status"], "PARTIAL")
        self.assertEqual(result["diagnostics"]["box_primary"]["lookback_bars"], 10)
        self.assertIn("20/26개", result["reason"])

    def test_forming_five_minute_bar_is_ignored(self):
        bars = make_bars([100.0 + index * 0.2 for index in range(60)])
        now_ts = bars[-1]["timestamp"] + 120
        result = evaluate_strategy(
            "USA", [], bars,
            {"now_ts": now_ts, "state": {}, "usa_etf_confirmation": confirmation("BULLISH")},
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


    def test_ema_bullish_waits_when_etf_score_or_change_trend_disagrees(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(closes, etf=confirmation("BEARISH"))

        self.assertEqual(result["diagnostics"]["trend_ema_direction"], "BULLISH")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])
        self.assertIn("ETF 필터 미충족", result["reason"])

    def test_ema_bullish_is_confirmed_by_bullish_etf_score_and_two_of_three_rises(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(closes, etf=confirmation("BULLISH"))

        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["etf_confirmation_direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])

    def test_ema_bullish_confirms_with_one_latest_etf_change_sample(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        etf = confirmation("BULLISH")
        etf["recent_deltas"] = [2.03]
        etf["delta"] = 2.03
        etf["change_direction"] = "BULLISH"
        etf["direction"] = "BULLISH"
        result = evaluate(closes, etf=etf)

        self.assertEqual(result["diagnostics"]["trend_ema_direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["etf_change_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])

    def test_latest_etf_change_overrides_opposite_older_delta(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        etf = confirmation("BULLISH")
        etf["recent_deltas"] = [-0.8, 2.03]
        etf["delta"] = 2.03
        etf["change_direction"] = "BULLISH"
        etf["direction"] = "BULLISH"
        result = evaluate(closes, etf=etf)

        self.assertEqual(result["diagnostics"]["etf_recent_deltas"], [-0.8, 2.03])
        self.assertEqual(result["diagnostics"]["etf_change_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")

    def test_latest_opposite_etf_change_still_blocks_direction(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        etf = confirmation("BULLISH")
        etf["recent_deltas"] = [1.0, -0.5]
        etf["delta"] = -0.5
        etf["change_direction"] = "BEARISH"
        etf["direction"] = "WAIT"
        result = evaluate(closes, etf=etf)

        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_flat_etf_score_change_bypasses_filter_and_uses_ema_only(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        etf = {
            "status": "READY",
            "score": 0.0,
            "delta": 0.0,
            "recent_deltas": [0.4, -0.3, 0.0],
            "score_direction": "WAIT",
            "change_direction": "FLAT",
            "direction": "EMA_ONLY",
        }
        result = evaluate(closes, etf=etf)

        self.assertEqual(result["diagnostics"]["trend_ema_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])
        self.assertTrue(result["diagnostics"]["etf_confirmation_bypassed"])
        self.assertIn("ETF 보합(0.00점)", result["reason"])

    def test_missing_etf_confirmation_fails_closed(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(closes, etf={})

        self.assertEqual(result["diagnostics"]["trend_ema_direction"], "BULLISH")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_korean_market_does_not_use_usa_trend_plugin(self):
        result = evaluate_strategy("KOR", [], [], {"now_ts": START, "state": {}})

        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])
        self.assertIn("USA/SOXL 전용", result["reason"])


if __name__ == "__main__":
    unittest.main()
