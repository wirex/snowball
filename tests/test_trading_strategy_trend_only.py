import unittest

from forecast_engine import SIMPLE_US_WEIGHTS
from trading_strategy import (
    STRATEGY_ID,
    TREND_FAST_EMA_PERIOD,
    TREND_SLOW_EMA_PERIOD,
    TREND_TIMEFRAME_MINUTES,
    _completed_5m_bars,
    evaluate_strategy,
)

START = 1_800_000_000


def make_5m_bars(closes):
    bars = []
    for index, close in enumerate(closes):
        bars.append({
            "timestamp": START + index * 300,
            "open": close - 0.02,
            "high": close + 0.12,
            "low": close - 0.12,
            "close": close,
            "volume": 5000,
            "_source_exchange": "NAS",
            "_source_session": "REGULAR",
            "_cycle_key": "USA:20261223:REGULAR",
        })
    return bars


def make_1m_bars(closes):
    """Create five real, consecutive one-minute candles for every target 5m close."""
    bars = []
    for index, close in enumerate(closes):
        for offset in range(5):
            candle_open = close - 0.02 if offset == 0 else close
            candle_close = close - 0.01 if offset == 0 else close
            bars.append({
                "timestamp": START + index * 300 + offset * 60,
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


def confirmation(direction, *, score=None, confidence=80.0, delta=1.0, change="WAIT"):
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


def evaluate(
    closes, *, state=None, one_minute_bars=None, five_minute_bars=None,
    etf=None, now_offset=1,
):
    one_rows = one_minute_bars if one_minute_bars is not None else make_1m_bars(closes)
    five_rows = five_minute_bars if five_minute_bars is not None else make_5m_bars(closes)
    now_ts = (
        five_rows[-1]["timestamp"] + 300 + now_offset
        if five_rows else START + now_offset
    )
    inferred = (
        "BULLISH" if closes and closes[-1] > closes[0]
        else "BEARISH" if closes and closes[-1] < closes[0]
        else "WAIT"
    )
    return evaluate_strategy(
        "USA",
        one_rows,
        five_rows,
        {
            "now_ts": now_ts,
            "state": state or {},
            "usa_etf_confirmation": etf if etf is not None else confirmation(inferred),
        },
    )


class TrendOnlyStrategyTests(unittest.TestCase):
    def test_strategy_is_ema_primary_with_secondary_etf_confirmation(self):
        self.assertEqual(STRATEGY_ID, "USA_SOXL_5M_EMA12_26_PRIMARY_V1")
        self.assertEqual(TREND_TIMEFRAME_MINUTES, 5)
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

    def test_rising_5m_ema_and_aligned_etf_confirm_bullish(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(closes, etf=confirmation("BULLISH"))
        diagnostics = result["diagnostics"]

        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(diagnostics["official_direction_basis"], STRATEGY_ID)
        self.assertTrue(diagnostics["ema_is_primary_engine"])
        self.assertFalse(diagnostics["ema_is_supplementary_only"])
        self.assertFalse(diagnostics["etf_is_primary_engine"])
        self.assertEqual(diagnostics["etf_role"], "SECONDARY_CONFIRMATION")
        self.assertEqual(diagnostics["trend_timeframe"], "5m")
        self.assertEqual(diagnostics["trend_direction"], "BULLISH")

    def test_falling_5m_ema_and_aligned_etf_confirm_bearish(self):
        closes = [130.0 - index * 0.18 for index in range(60)]
        result = evaluate(closes, etf=confirmation("BEARISH"))

        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["trend_direction"], "BEARISH")

    def test_opposing_etf_cannot_reverse_or_replace_ema_direction(self):
        rising_prices = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(rising_prices, etf=confirmation("BEARISH"))

        self.assertEqual(result["diagnostics"]["ema_direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["etf_confirmation_direction"], "BEARISH")
        self.assertEqual(result["diagnostics"]["etf_confirmation_state"], "OPPOSED_OR_UNCONFIRMED")
        self.assertFalse(result["diagnostics"]["etf_can_override_ema_direction"])
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_opposing_etf_does_not_overwrite_last_confirmed_ema_direction(self):
        rising_prices = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(
            rising_prices,
            state={"last_accepted_direction": "BULLISH"},
            etf=confirmation("BEARISH"),
        )

        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["signal_event"])
        self.assertEqual(result["state"]["last_accepted_direction"], "BULLISH")

    def test_flat_etf_delta_bypasses_secondary_filter_and_ema_decides(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(
            closes,
            etf=confirmation("WAIT", score=0.0, confidence=40.0, delta=0.0, change="FLAT"),
        )

        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["diagnostics"]["etf_confirmation_bypass"])
        self.assertEqual(result["diagnostics"]["etf_confirmation_state"], "BYPASS_FLAT_DELTA")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])

    def test_nonflat_etf_threshold_and_consensus_are_secondary_requirements(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        low_score = evaluate(
            closes,
            etf=confirmation("BULLISH", score=9.99, confidence=90.0, delta=0.2),
        )
        low_consensus = evaluate(
            closes,
            etf=confirmation("BULLISH", score=24.0, confidence=59.99, delta=0.2),
        )

        self.assertEqual(low_score["direction"], "WAIT")
        self.assertEqual(low_consensus["direction"], "WAIT")

    def test_etf_score_delta_does_not_override_aligned_ema_direction(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(
            closes,
            etf=confirmation(
                "BULLISH", score=24.0, confidence=80.0,
                delta=-5.0, change="BEARISH",
            ),
        )
        self.assertEqual(result["direction"], "BULLISH")

    def test_stale_or_missing_5m_ema_data_fails_closed_even_with_bullish_etf(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        stale = evaluate(closes, etf=confirmation("BULLISH"), now_offset=601)
        missing = evaluate(
            closes,
            five_minute_bars=[],
            etf=confirmation("BULLISH"),
        )

        self.assertEqual(stale["direction"], "WAIT")
        self.assertEqual(stale["status"], "DATA_WAIT")
        self.assertEqual(stale["diagnostics"]["ema_direction"], "WAIT")
        self.assertEqual(missing["direction"], "WAIT")
        self.assertEqual(missing["status"], "DATA_WAIT")

    def test_incomplete_5m_candle_is_excluded(self):
        bars = make_5m_bars([100.0 + index * 0.2 for index in range(10)])
        completed = _completed_5m_bars(bars, bars[-1]["timestamp"] + 299.0)
        self.assertEqual(len(completed), len(bars) - 1)

    def test_5m_ema_uses_native_completed_candles_not_synthetic_1m_buckets(self):
        bars = make_5m_bars([100.0 + index * 0.2 for index in range(12)])
        del bars[-2]
        completed = _completed_5m_bars(bars, bars[-1]["timestamp"] + 301.0)
        self.assertEqual(len(completed), len(bars))
        self.assertNotIn(START + 10 * 300, [row["timestamp"] for row in completed])

    def test_etf_input_not_ready_fails_closed_as_secondary_confirmation(self):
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

        self.assertEqual(result["diagnostics"]["ema_direction"], "BULLISH")
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_same_confirmed_direction_does_not_emit_duplicate_entry_event(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(
            closes,
            state={"last_accepted_direction": "BULLISH"},
            etf=confirmation("BULLISH"),
        )

        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])

    def test_non_usa_strategy_never_uses_usa_ema_engine(self):
        result = evaluate_strategy(
            "KOR", [], [], {"now_ts": START + 1000, "state": {}}
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])


if __name__ == "__main__":
    unittest.main()
