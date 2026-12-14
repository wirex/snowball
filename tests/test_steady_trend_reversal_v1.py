"""Regression tests for the official USA Steady Trend Reversal V1 engine."""
import unittest
from pathlib import Path

from steady_trend_reversal_v1 import (
    ENGINE_ID,
    _aggregate_completed_5m,
    _completed_5m_trend_context,
    _efficiency_ratio,
    _last_green_candle,
    analyze_steady_trend_reversal_v1,
)

BASE_TS = 1_800_000_000


def make_bar(index, open_price, high, low, close):
    return {
        "timestamp": BASE_TS + index * 60,
        "open": float(open_price),
        "high": float(high),
        "low": float(low),
        "close": float(close),
    }


def make_steady_rise(prefix_minutes=100):
    bars = []
    price = 100.0
    for index in range(prefix_minutes):
        open_price = price
        close = price + 0.10
        bars.append(make_bar(index, open_price, close + 0.04, open_price - 0.03, close))
        price = close
    return bars


class SteadyTrendReversalV1Tests(unittest.TestCase):
    def test_5m_aggregation_ignores_partial_or_gapped_groups(self):
        bars = [
            make_bar(i, 100 + i, 101 + i, 99 + i, 100.5 + i)
            for i in range(7)
        ]
        aggregated = _aggregate_completed_5m(bars)
        self.assertEqual(len(aggregated), 1)
        self.assertEqual(aggregated[0]["timestamp"], BASE_TS + 4 * 60)
        self.assertEqual(aggregated[0]["open"], 100.0)
        self.assertEqual(aggregated[0]["close"], 104.5)

        gapped = [bar for index, bar in enumerate(bars) if index != 2]
        self.assertEqual(_aggregate_completed_5m(gapped), [])

    def test_efficiency_ratio_rejects_chop_and_accepts_directional_move(self):
        up = [100, 101, 102, 103, 104, 105, 106, 107, 108]
        chop = [100, 102, 100, 102, 100, 102, 100, 102, 100]
        self.assertGreater(_efficiency_ratio(up, 8, 8), 0.99)
        self.assertLess(_efficiency_ratio(chop, 8, 8), 0.10)

    def test_1m_spike_does_not_trigger_entry_when_completed_5m_context_is_choppy(self):
        bars = []
        for index in range(100):
            open_price, close = (
                (100.0, 100.8) if index % 2 == 0 else (100.8, 100.0)
            )
            bars.append(make_bar(index, open_price, 101.0, 99.8, close))
        state = {
            "initialized": True,
            "last_processed_timestamp": bars[-1]["timestamp"],
            "direction": "WAIT",
        }
        # A one-minute breakout candle is not enough to override the completed
        # 5-minute choppy regime; its current 5-minute bucket is still partial.
        bars.append(make_bar(100, 100.0, 103.2, 99.95, 103.0))
        result = analyze_steady_trend_reversal_v1(
            bars, state=state, source_key="SOXL:chop-spike"
        )
        self.assertIsNone(result["event"])
        self.assertEqual(result["events"], [])
        self.assertNotEqual(result["direction"], "BULLISH")

    def test_completed_5m_context_qualifies_steady_uptrend(self):
        bars = make_steady_rise(100)
        five, context = _completed_5m_trend_context(bars)
        self.assertEqual(len(five), 20)
        self.assertEqual(len(context), 20)
        self.assertTrue(context[-1]["qualified"])
        self.assertGreater(context[-1]["efficiency_ratio"], 0.95)

    def test_completed_5m_context_rejects_alternating_chop(self):
        bars = []
        for index in range(100):
            close = 100.8 if index % 2 == 0 else 100.0
            open_price = 100.0 if index % 2 == 0 else 100.8
            bars.append(make_bar(index, open_price, 101.0, 99.8, close))
        _five, context = _completed_5m_trend_context(bars)
        self.assertFalse(context[-1]["qualified"])
        self.assertLess(context[-1]["efficiency_ratio"], 0.45)

    def test_bootstrap_does_not_replay_historical_signals(self):
        bars = make_steady_rise(100)
        result = analyze_steady_trend_reversal_v1(bars, source_key="SOXL:100")
        self.assertEqual(result["engine_id"], ENGINE_ID)
        self.assertEqual(result["status"], "INITIALIZING")
        self.assertIsNone(result["event"])
        self.assertEqual(result["state"]["last_processed_timestamp"], bars[-1]["timestamp"])

    def test_entry_requires_steady_5m_trend_pullback_and_1m_breakout(self):
        bars = make_steady_rise(100)
        # Three-bar pullback under the 1m EMA, followed by a green breakout.
        start = len(bars)
        prices = [
            (109.90, 110.00, 109.45, 109.55),
            (109.55, 109.68, 109.15, 109.28),
            (109.28, 109.45, 109.02, 109.18),
            (109.18, 109.52, 109.10, 109.42),
            (109.42, 110.65, 109.38, 110.55),
        ]
        for offset, (op, hi, lo, cl) in enumerate(prices):
            bars.append(make_bar(start + offset, op, hi, lo, cl))

        state = {
            "initialized": True,
            "last_processed_timestamp": bars[start - 1]["timestamp"],
            "direction": "WAIT",
            "last_green_candle": _last_green_candle(bars, start),
        }
        result = analyze_steady_trend_reversal_v1(
            bars, state=state, source_key="SOXL:entry"
        )
        self.assertEqual(result["status"], "SIGNAL")
        self.assertIsNotNone(result["event"])
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(result["events"][0]["direction"], "BULLISH")
        self.assertEqual(result["event"]["direction"], "BULLISH")
        self.assertEqual(result["event"]["event_type"], "STEADY_UPTREND_PULLBACK_BREAKOUT")
        self.assertEqual(result["event"]["entry_ticker"], "SOXL")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["trend_context"]["qualified"])

    def test_bearish_flip_cannot_reuse_pullback_from_before_flip(self):
        bars = make_steady_rise(100)
        start = len(bars)
        prices = [
            (109.90, 110.00, 109.45, 109.55),
            (109.55, 109.68, 109.15, 109.28),
            (109.28, 109.45, 109.02, 109.18),
            (109.18, 109.52, 109.10, 109.42),
            (109.42, 110.65, 109.38, 110.55),
        ]
        for offset, (op, hi, lo, cl) in enumerate(prices):
            bars.append(make_bar(start + offset, op, hi, lo, cl))

        # The old pullback is before the previous BEARISH direction signal.
        # The final candle alone must not reuse it as a new SOXL entry setup.
        flip_timestamp = bars[-2]["timestamp"]
        state = {
            "initialized": True,
            "last_processed_timestamp": flip_timestamp,
            "last_signal_timestamp": flip_timestamp,
            "direction": "BEARISH",
            "last_green_candle": _last_green_candle(bars, len(bars) - 1),
        }
        result = analyze_steady_trend_reversal_v1(
            bars, state=state, source_key="SOXL:no-stale-pullback"
        )
        self.assertIsNone(result["event"])
        self.assertEqual(result["events"], [])
        self.assertEqual(result["direction"], "BEARISH")

    def _bearish_fixture(self, rebound_high):
        bars = make_steady_rise(100)
        # Peak is the last green candle. Its nearest preceding green candle
        # is the comparison reference, whose high is 102.
        peak_index = len(bars) - 1
        peak = make_bar(peak_index, 109.7, 110.0, 109.6, 109.95)
        bars[-1] = peak
        later = [
            (110.0, 110.0, 98.8, 99.2),  # valid wide red pullback below EMA9
            (99.2, 99.8, 98.9, 99.5),
            (99.5, 100.4, 99.3, 100.2),
            (100.2, rebound_high, 99.9, rebound_high - 0.1),
            (100.2, max(100.5, rebound_high - 0.5), 99.8, 100.0),
        ]
        start = len(bars)
        for offset, (op, hi, lo, cl) in enumerate(later):
            bars.append(make_bar(start + offset, op, hi, lo, cl))
        return bars, peak_index

    def _active_bullish_state(self, bars, peak_index):
        # The threshold candle is the nearest green candle to the left of peak.
        reference = {
            "timestamp": bars[peak_index - 1]["timestamp"],
            "high": 102.0,
            "open": 101.0,
            "close": 101.8,
        }
        return {
            "initialized": True,
            "last_processed_timestamp": bars[peak_index]["timestamp"],
            "direction": "BULLISH",
            "peak_candle": {
                "timestamp": bars[peak_index]["timestamp"],
                "high": bars[peak_index]["high"],
                "open": bars[peak_index]["open"],
                "close": bars[peak_index]["close"],
            },
            "reference_candle": reference,
            "last_green_candle": {
                "timestamp": bars[peak_index]["timestamp"],
                "high": bars[peak_index]["high"],
                "open": bars[peak_index]["open"],
                "close": bars[peak_index]["close"],
            },
        }


    def test_lower_high_waits_for_completed_1m_breakdown_before_bearish(self):
        bars, peak_index = self._bearish_fixture(101.0)
        state = self._active_bullish_state(bars, peak_index)
        pending = analyze_steady_trend_reversal_v1(
            bars, state=state, source_key="SOXL:failed-rebound-pending"
        )
        self.assertEqual(pending["direction"], "BULLISH")
        self.assertIsNone(pending["event"])
        self.assertTrue(pending["bearish_confirmation_pending"])
        self.assertEqual(
            pending["state"]["pending_bearish_confirmation"]["pullback_low"],
            98.8,
        )

        # A later completed red candle must close below the pullback low.
        bars.append(make_bar(len(bars), 100.0, 100.2, 98.5, 98.6))
        confirmed = analyze_steady_trend_reversal_v1(
            bars, state=pending["state"], source_key="SOXL:failed-rebound-confirmed"
        )
        self.assertEqual(confirmed["status"], "SIGNAL")
        self.assertEqual(confirmed["direction"], "BEARISH")
        self.assertEqual(confirmed["event"]["direction"], "BEARISH")
        self.assertEqual(
            confirmed["event"]["event_type"], "FAILED_REBOUND_LOWER_HIGH"
        )
        self.assertEqual(
            confirmed["event"]["bearish_confirmation"]["pullback_low"], 98.8
        )
        self.assertEqual(
            confirmed["event"]["bearish_confirmation"]["confirmation_close"], 98.6
        )
        self.assertFalse(confirmed["bearish_confirmation_pending"])

    def test_lower_high_candidate_expires_without_support_breakdown(self):
        bars, peak_index = self._bearish_fixture(101.0)
        state = self._active_bullish_state(bars, peak_index)
        result = analyze_steady_trend_reversal_v1(
            bars, state=state, source_key="SOXL:failed-rebound-expiry"
        )
        self.assertTrue(result["bearish_confirmation_pending"])
        for offset in range(3):
            next_index = len(bars)
            bars.append(make_bar(next_index, 99.5, 100.0, 99.2, 99.7))
            result = analyze_steady_trend_reversal_v1(
                bars, state=result["state"], source_key=f"SOXL:failed-rebound-expiry-{offset}"
            )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertIsNone(result["event"])
        self.assertFalse(result["bearish_confirmation_pending"])
        self.assertIsNone(result["state"]["pending_bearish_confirmation"])
        self.assertIn("후보 취소", result["reason"])

    def test_rapid_up_move_suppresses_lower_high_candidate(self):
        bars, peak_index = self._bearish_fixture(101.0)
        # Keep the rebound pivot below its reference, while the right-hand
        # completed candle jumps more than the shared +1.00% 1m threshold.
        bars[-2] = make_bar(
            len(bars) - 2, 100.2, 101.0, 99.5, 99.7
        )
        bars[-1] = make_bar(
            len(bars) - 1, 99.8, 100.95, 99.7, 100.8
        )
        state = self._active_bullish_state(bars, peak_index)
        result = analyze_steady_trend_reversal_v1(
            bars, state=state, source_key="SOXL:rapid-up-suppression"
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertIsNone(result["event"])
        self.assertFalse(result["bearish_confirmation_pending"])
        self.assertIn("급등", result["reason"])

    def test_rapid_up_move_cancels_pending_bearish_candidate(self):
        bars, peak_index = self._bearish_fixture(101.0)
        state = self._active_bullish_state(bars, peak_index)
        pending = analyze_steady_trend_reversal_v1(
            bars, state=state, source_key="SOXL:rapid-up-pending"
        )
        self.assertTrue(pending["bearish_confirmation_pending"])
        bars.append(make_bar(len(bars), 100.0, 101.4, 99.9, 101.2))
        result = analyze_steady_trend_reversal_v1(
            bars, state=pending["state"], source_key="SOXL:rapid-up-cancel"
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertIsNone(result["event"])
        self.assertFalse(result["bearish_confirmation_pending"])
        self.assertIn("급등", result["reason"])

    def test_rebound_above_reference_high_does_not_trigger_bearish(self):
        bars, peak_index = self._bearish_fixture(102.5)
        state = self._active_bullish_state(bars, peak_index)
        result = analyze_steady_trend_reversal_v1(
            bars, state=state, source_key="SOXL:successful-rebound"
        )
        self.assertNotEqual(result["direction"], "BEARISH")
        self.assertIsNone(result["event"])

    def test_new_high_green_candle_moves_reference_to_previous_green_candle(self):
        bars = make_steady_rise(100)
        peak_index = len(bars) - 1
        bars[peak_index] = make_bar(peak_index, 109.7, 110.0, 109.6, 109.95)
        new_index = len(bars)
        bars.append(make_bar(new_index, 110.0, 111.2, 109.9, 111.0))
        state = self._active_bullish_state(bars, peak_index)
        result = analyze_steady_trend_reversal_v1(
            bars, state=state, source_key="SOXL:new-peak"
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertIsNone(result["event"])
        self.assertEqual(result["peak_candle"]["high"], 111.2)
        self.assertEqual(result["reference_candle"]["high"], 110.0)

    def test_duplicate_completed_bar_does_not_repeat_signal(self):
        bars = make_steady_rise(100)
        state = {
            "initialized": True,
            "last_processed_timestamp": bars[-1]["timestamp"],
            "direction": "WAIT",
        }
        result = analyze_steady_trend_reversal_v1(
            bars, state=state, source_key="SOXL:duplicate"
        )
        self.assertEqual(result["status"], "DUPLICATE_BAR")
        self.assertIsNone(result["event"])

    def test_bootstrap_requires_a_fresh_post_start_pullback(self):
        bars = make_steady_rise(100)
        start = len(bars)
        prestart_pullback = [
            (109.90, 110.00, 109.45, 109.55),
            (109.55, 109.68, 109.15, 109.28),
            (109.28, 109.45, 109.02, 109.18),
        ]
        for offset, (op, hi, lo, cl) in enumerate(prestart_pullback):
            bars.append(make_bar(start + offset, op, hi, lo, cl))
        warmup = analyze_steady_trend_reversal_v1(
            bars, source_key="SOXL:bootstrap", bootstrap=True
        )
        self.assertEqual(warmup["status"], "INITIALIZING")
        self.assertEqual(
            warmup["state"]["last_signal_timestamp"], bars[-1]["timestamp"]
        )
        # A post-start breakout cannot reuse the pullback that occurred before
        # the bootstrap watermark.
        bars.append(make_bar(start + 3, 109.18, 110.65, 109.10, 110.55))
        result = analyze_steady_trend_reversal_v1(
            bars, state=warmup["state"], source_key="SOXL:post-bootstrap"
        )
        self.assertIsNone(result["event"])
        self.assertEqual(result["events"], [])

    @unittest.skip('Retired USA direction contract: since 12.15.02, USA_ETF_SCORE_V1 is the only official USA direction. Replacement regression coverage is in test_usa_score_official_direction.py, test_usa_strategy_integration.py, test_market_regime_confirmed_direction_persistence.py and test_usa_market_context_wording.py.')
    def test_runtime_routes_official_str_contract_and_keeps_kor_vertex_separate(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = source.index("def _market_regime_usa_tick(")
        end = source.index("\ndef usa_market_regime_thread(", start)
        usa_tick = source[start:end]
        self.assertIn("analyze_steady_trend_reversal_v1(", source)
        self.assertIn('"usa_strategy_signal"', usa_tick)
        self.assertIn("_market_regime_usa_str_make_trade_signal(", source)
        self.assertIn("_market_regime_abcd_direction_result(result)", usa_tick)
        self.assertIn('USA_STEADY_TREND_REVERSAL_V1_ID: "AUTO_ENABLED"', source)
        self.assertNotIn('AUTO2_ENABLED', source)
        self.assertIn("if not strategy_enabled:", source)
        self.assertNotIn("_market_regime_usa_vertex_detection_snapshot(", usa_tick)
        kor_start = source.index("def _market_regime_kor_result(")
        kor_end = source.index("\ndef _market_regime_flash_flip_action(", kor_start)
        self.assertIn("_market_regime_abcd_observe", source)
        self.assertIn('result["direction_source"] = "VERTEX_DETECTION_V3"', source[kor_start:kor_end])


if __name__ == "__main__":
    unittest.main()
