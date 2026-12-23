import unittest

from forecast_engine import SIMPLE_US_WEIGHTS
from trading_strategy import (
    STRATEGY_ID,
    TREND_FAST_EMA_PERIOD,
    TREND_SLOW_EMA_PERIOD,
    TREND_TIMEFRAME_MINUTES,
    _completed_3m_bars,
    evaluate_strategy,
)


START = 1_800_000_000


def make_1m_bars(three_minute_closes):
    """Create three real, consecutive one-minute candles for every target 3m close."""
    bars = []
    for index, close in enumerate(three_minute_closes):
        for offset in range(3):
            candle_open = close - 0.02 if offset == 0 else close
            candle_close = close - 0.01 if offset == 0 else close
            bars.append({
                "timestamp": START + index * 180 + offset * 60,
                "open": candle_open,
                "high": close + 0.12,
                "low": close - 0.12,
                "close": candle_close,
                "volume": 1000,
                "_source_exchange": "NAS",
                "_source_session": "REGULAR",
                "_cycle_key": "USA:20261223:REGULAR",
            })
    return bars


def confirmation(direction, *, score=None, confidence=80.0, delta=None, change="WAIT"):
    if score is None:
        score = 24.0 if direction == "BULLISH" else -24.0 if direction == "BEARISH" else 0.0
    return {
        "status": "READY",
        "score": score,
        "confidence": confidence,
        "delta": delta,
        "recent_deltas": [delta] if delta is not None else [],
        "score_direction": direction,
        "change_direction": change,
        "direction": direction,
        "bucket": "202612231500",
        "source_key": "QQQ:1800000000|SOXX:1800000000",
    }


def evaluate(closes, *, state=None, one_minute_bars=None, etf=None, now_offset=61):
    rows = one_minute_bars if one_minute_bars is not None else make_1m_bars(closes)
    now_ts = rows[-1]["timestamp"] + now_offset if rows else START + now_offset
    inferred = (
        "BULLISH" if closes and closes[-1] > closes[0]
        else "BEARISH" if closes and closes[-1] < closes[0]
        else "WAIT"
    )
    return evaluate_strategy(
        "USA",
        rows,
        [],
        {
            "now_ts": now_ts,
            "state": state or {},
            "usa_etf_confirmation": etf if etf is not None else confirmation(inferred),
        },
    )


class TrendOnlyStrategyTests(unittest.TestCase):
    def test_strategy_is_etf_primary_with_supplementary_three_minute_ema(self):
        self.assertEqual(STRATEGY_ID, "USA_ETF_UNIVERSE_PRIMARY_V1")
        self.assertEqual(TREND_TIMEFRAME_MINUTES, 3)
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

    def test_rising_etf_universe_confirms_bullish_and_ema_is_diagnostic(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(closes, etf=confirmation("BULLISH"))
        diagnostics = result["diagnostics"]

        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(diagnostics["official_direction_basis"], "USA_ETF_UNIVERSE_PRIMARY_V1")
        self.assertTrue(diagnostics["ema_is_supplementary_only"])
        self.assertEqual(diagnostics["trend_direction"], "BULLISH")
        self.assertGreater(diagnostics["trend_ema_spread_pct"], 0.03)
        self.assertGreater(diagnostics["trend_slow_ema_slope_pct"], 0.02)

    def test_falling_etf_universe_confirms_bearish(self):
        closes = [130.0 - index * 0.18 for index in range(60)]
        result = evaluate(closes, etf=confirmation("BEARISH"))

        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["trend_direction"], "BEARISH")

    def test_ema_opposite_direction_never_blocks_etf_primary_signal(self):
        falling_prices = [130.0 - index * 0.18 for index in range(60)]
        result = evaluate(falling_prices, etf=confirmation("BULLISH"))

        self.assertEqual(result["diagnostics"]["ema_direction"], "BEARISH")
        self.assertEqual(result["diagnostics"]["ema_alignment"], "OPPOSED")
        self.assertFalse(result["diagnostics"]["ema_can_block_official_direction"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])

    def test_missing_or_stale_three_minute_ema_does_not_block_etf_direction(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        rows = make_1m_bars(closes)
        result = evaluate(
            closes,
            one_minute_bars=rows,
            etf=confirmation("BULLISH"),
            now_offset=61 + 361,
        )

        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["diagnostics"]["ema_direction"], "WAIT")
        self.assertTrue(result["entry_allowed"])

    def test_insufficient_three_minute_data_does_not_block_etf_direction(self):
        result = evaluate(
            [],
            one_minute_bars=[],
            etf=confirmation("BEARISH"),
        )

        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["diagnostics"]["trend_direction"], "WAIT")
        self.assertTrue(result["entry_allowed"])

    def test_one_minute_gaps_do_not_create_synthetic_three_minute_bars(self):
        closes = [100.0 + index * 0.18 for index in range(12)]
        rows = make_1m_bars(closes)
        # Remove the middle minute from one 3m bucket. That bucket must be omitted.
        del rows[3 * 5 + 1]
        bars_3m = _completed_3m_bars(rows, rows[-1]["timestamp"] + 61)
        self.assertEqual(len(bars_3m), 11)

    def test_flat_etf_score_does_not_fall_back_to_ema_only(self):
        closes = [100.0 + (0.015 if index % 2 else -0.015) for index in range(60)]
        result = evaluate(
            closes,
            state={"last_accepted_direction": "BULLISH"},
            etf=confirmation("WAIT", score=0.0, confidence=40.0),
        )

        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])
        self.assertEqual(result["state"]["last_accepted_direction"], "BULLISH")

    def test_etf_score_threshold_and_consensus_are_primary_requirements(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        low_score = evaluate(
            closes,
            etf=confirmation("BULLISH", score=9.99, confidence=90.0),
        )
        low_consensus = evaluate(
            closes,
            etf=confirmation("BULLISH", score=24.0, confidence=59.99),
        )

        self.assertEqual(low_score["direction"], "WAIT")
        self.assertEqual(low_consensus["direction"], "WAIT")

    def test_three_minute_score_delta_does_not_gate_current_etf_direction(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        opposing_delta = evaluate(
            closes,
            etf=confirmation(
                "BULLISH", score=24.0, confidence=80.0,
                delta=-5.0, change="BEARISH",
            ),
        )
        flat_delta = evaluate(
            closes,
            etf=confirmation(
                "BULLISH", score=24.0, confidence=80.0,
                delta=0.0, change="FLAT",
            ),
        )

        self.assertEqual(opposing_delta["direction"], "BULLISH")
        self.assertEqual(flat_delta["direction"], "BULLISH")

    def test_opposite_etf_direction_controls_reversal_even_if_ema_is_opposite(self):
        rising_prices = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(
            rising_prices,
            state={"last_accepted_direction": "BULLISH"},
            etf=confirmation("BEARISH"),
        )

        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["signal_event"])
        self.assertEqual(result["state"]["last_accepted_direction"], "BEARISH")

    def test_same_confirmed_etf_direction_does_not_emit_duplicate_entry_event(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(
            closes,
            state={"last_accepted_direction": "BULLISH"},
            etf=confirmation("BULLISH"),
        )

        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])

    def test_etf_input_not_ready_fails_closed(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(
            closes,
            etf={
                "status": "DATA_WAIT",
                "score": None,
                "confidence": 0.0,
                "score_direction": "WAIT",
                "direction": "WAIT",
            },
        )

        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_non_usa_strategy_never_uses_usa_etf_engine(self):
        result = evaluate_strategy(
            "KOR", [], [], {"now_ts": START + 1000, "state": {}}
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])


if __name__ == "__main__":
    unittest.main()
