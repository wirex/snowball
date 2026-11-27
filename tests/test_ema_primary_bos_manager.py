import math
import unittest

from ema_primary_bos_manager import (
    ema_slope_rule_angle_degrees,
    ema_angle_signal_light,
    is_ema520_gap_actionable,
    resolve_ema_primary_bos_actions,
    update_ema_whipsaw_state,
    update_final_direction_event_state,
    evaluate_adaptive_fast_reversal,
    evaluate_countertrend_structure_gate,
    build_ema_telegram_evidence,
    update_bullish_dead_cross_watch,
    resolve_trade_alert_previous_direction,
    classify_bos_ema_relation,
    update_primary_trend_state,
    update_20bar_swing_structure_state,
    update_30bar_swing_structure_state,
    update_primary_direction_signal_latch,
    apply_5m_direction_backup,
    build_bos_authority_quant_reason,
    classify_ema_direction_alignment,
    resolve_bos_trade_decision,
)



class TestStructuralVsTradeDirection(unittest.TestCase):
    def test_countertrend_entry_is_wait_without_overwriting_structure(self):
        decision = resolve_bos_trade_decision(
            structure_direction="BULLISH",
            entry_direction="BEARISH",
            structure_ready=True,
            entry_ready=True,
            entry_allowed=False,
        )
        self.assertEqual(decision["structure_direction"], "BULLISH")
        self.assertEqual(decision["entry_direction"], "BEARISH")
        self.assertEqual(decision["trade_direction"], "NEUTRAL")
        self.assertEqual(decision["status"], "WAIT")
        self.assertFalse(decision["allowed"])
        self.assertIn("방향 충돌", decision["reason"])

    def test_confirmed_aligned_entry_publishes_trade_direction(self):
        decision = resolve_bos_trade_decision(
            structure_direction="BEARISH",
            entry_direction="BEARISH",
            structure_ready=True,
            entry_ready=True,
            entry_allowed=True,
        )
        self.assertEqual(decision["structure_direction"], "BEARISH")
        self.assertEqual(decision["trade_direction"], "BEARISH")
        self.assertEqual(decision["status"], "ALLOW")
        self.assertTrue(decision["allowed"])

    def test_reversal_watch_forces_wait_even_when_ema_points_same_way(self):
        decision = resolve_bos_trade_decision(
            structure_direction="BULLISH",
            entry_direction="BULLISH",
            structure_ready=True,
            entry_ready=True,
            entry_allowed=True,
            reversal_watch_active=True,
            reversal_watch_direction="BEARISH",
        )
        self.assertEqual(decision["status"], "WAIT")
        self.assertEqual(decision["trade_direction"], "NEUTRAL")


class TestEmaSlopeAngleDisplay(unittest.TestCase):
    def test_angle_is_percentage_change_per_candle_not_threshold_ratio(self):
        angle = ema_slope_rule_angle_degrees(
            0.15712, 0.01, lookback_bars=3
        )
        self.assertAlmostEqual(angle, 3.0, places=2)

    def test_stronger_slope_produces_reasonable_angle_not_50_degrees(self):
        angle = ema_slope_rule_angle_degrees(
            0.39, 0.01, lookback_bars=3
        )
        self.assertAlmostEqual(angle, math.degrees(math.atan(0.13)), places=8)
        self.assertLess(angle, 8.0)
        self.assertGreater(angle, 7.0)

    def test_angle_handles_flat_missing_and_invalid_values(self):
        self.assertAlmostEqual(ema_slope_rule_angle_degrees(0.0, 0.02), 0.0)
        self.assertIsNone(ema_slope_rule_angle_degrees(None, 0.02))
        self.assertIsNone(ema_slope_rule_angle_degrees("bad", 0.02))

    def test_signal_light_uses_plus_minus_two_point_five_degree_rule(self):
        self.assertEqual(ema_angle_signal_light(2.0), "🟡")
        self.assertEqual(ema_angle_signal_light(2.5), "🟡")
        self.assertEqual(ema_angle_signal_light(2.500001), "🟢")
        self.assertEqual(ema_angle_signal_light(5.0), "🟢")
        self.assertEqual(ema_angle_signal_light(-2.0), "🟡")
        self.assertEqual(ema_angle_signal_light(-2.5), "🟡")
        self.assertEqual(ema_angle_signal_light(-2.500001), "🔴")
        self.assertEqual(ema_angle_signal_light(-5.0), "🔴")
        self.assertEqual(ema_angle_signal_light(1.9), "🟡")
        self.assertEqual(ema_angle_signal_light(-1.9), "🟡")
        self.assertEqual(ema_angle_signal_light(0.0), "🟡")
        self.assertEqual(ema_angle_signal_light(None), "🟡")
        self.assertEqual(ema_angle_signal_light(5.0, enabled=False), "⚪")



class TestBosAuthorityEntryAlignment(unittest.TestCase):
    def test_bearish_1m_ema_is_countertrend_to_bullish_bos_direction(self):
        self.assertEqual(
            classify_ema_direction_alignment("BULLISH", "BEARISH"),
            "COUNTERTREND",
        )

    def test_bullish_1m_ema_is_aligned_to_bullish_bos_direction(self):
        self.assertEqual(
            classify_ema_direction_alignment("BULLISH", "BULLISH"),
            "ALIGNED",
        )

    def test_neutral_or_unready_entry_ema_does_not_report_alignment(self):
        self.assertEqual(
            classify_ema_direction_alignment("BULLISH", "NEUTRAL"),
            "NEUTRAL",
        )
        self.assertEqual(
            classify_ema_direction_alignment(
                "BULLISH", "BEARISH", entry_ready=False
            ),
            "DATA_WAIT",
        )


class TestBosAuthorityQuantReason(unittest.TestCase):
    def test_bos_final_direction_is_not_mislabeled_by_bearish_ema(self):
        reason = build_bos_authority_quant_reason(
            final_direction="BULLISH",
            five_minute_ema_direction="BEARISH",
            one_minute_ema_direction="BEARISH",
            reversal_watch_active=True,
            reversal_watch_direction="BEARISH",
            entry_allowed=False,
            entry_status="EARLY",
        )
        self.assertIn("BOS/CHoCH 구조 방향 BULLISH 유지", reason)
        self.assertIn("5분 EMA20 BEARISH 반대 신호", reason)
        self.assertIn("1분 EMA20 반전 감시 (BEARISH)", reason)
        self.assertIn("신규진입 대기 (EARLY)", reason)

    def test_aligned_bos_direction_can_report_entry_allowed(self):
        reason = build_bos_authority_quant_reason(
            final_direction="BEARISH",
            five_minute_ema_direction="BEARISH",
            one_minute_ema_direction="BEARISH",
            entry_allowed=True,
            entry_status="CONFIRMED",
        )
        self.assertIn("BOS/CHoCH 구조 방향 BEARISH 유지", reason)
        self.assertIn("1분 EMA20 방향 일치", reason)
        self.assertTrue(reason.endswith("신규진입 허용"))


class TestAdaptiveFastReversal(unittest.TestCase):
    def _strong_bearish(self, **overrides):
        values = {
            "direction": "BEARISH",
            "move_1m_pct": -0.45,
            "move_3m_pct": -0.95,
            "atr_pct": 0.20,
            "relative_volume": 2.10,
            "ema20_slope_3_pct": -0.14,
            "ema20_slope_20_pct": -0.03,
            "prior_5bar_breakout": True,
            "ema510_aligned": True,
            "directional_bars": 3,
            "recent_flip_count": 0,
            "metrics_ready": True,
            "fast_score_threshold": 8,
        }
        values.update(overrides)
        return evaluate_adaptive_fast_reversal(**values)

    def test_strong_impulse_volume_breakout_allows_fast(self):
        result = self._strong_bearish()
        self.assertEqual(result["mode"], "FAST")
        self.assertEqual(result["required_bars"], 1)
        self.assertGreaterEqual(result["score"], 8)

    def test_recent_confirmed_flip_blocks_fast_even_with_strong_statistics(self):
        result = self._strong_bearish(recent_flip_count=1)
        self.assertEqual(result["mode"], "FAST_BLOCKED")
        self.assertEqual(result["required_bars"], 3)
        self.assertIn("RECENT_FLIPS_1", result["reasons"])

    def test_missing_volume_or_atr_statistics_fail_closed(self):
        result = self._strong_bearish(relative_volume=None, metrics_ready=False)
        self.assertEqual(result["mode"], "FAST_BLOCKED")
        self.assertEqual(result["required_bars"], 3)
        self.assertFalse(result["metrics_ready"])

    def test_moderate_candidate_requires_three_completed_bars(self):
        result = self._strong_bearish(
            move_1m_pct=-0.16,
            move_3m_pct=-0.50,
            relative_volume=1.55,
            prior_5bar_breakout=False,
            ema20_slope_3_pct=-0.06,
            ema20_slope_20_pct=0.02,
            directional_bars=2,
        )
        self.assertEqual(result["mode"], "CONFIRM_3")
        self.assertEqual(result["required_bars"], 3)

    def test_weak_candidate_blocks_fast(self):
        result = self._strong_bearish(
            move_1m_pct=-0.02,
            move_3m_pct=-0.03,
            relative_volume=0.70,
            prior_5bar_breakout=False,
            ema20_slope_3_pct=-0.01,
            ema20_slope_20_pct=0.10,
            ema510_aligned=False,
            directional_bars=0,
        )
        self.assertEqual(result["mode"], "FAST_BLOCKED")
        self.assertEqual(result["required_bars"], 3)

    def test_bullish_fast_uses_symmetric_directional_statistics(self):
        result = evaluate_adaptive_fast_reversal(
            "BULLISH",
            move_1m_pct=0.45,
            move_3m_pct=0.95,
            atr_pct=0.20,
            relative_volume=2.10,
            ema20_slope_3_pct=0.14,
            ema20_slope_20_pct=0.03,
            prior_5bar_breakout=True,
            ema510_aligned=True,
            directional_bars=3,
            recent_flip_count=0,
            metrics_ready=True,
        )
        self.assertEqual(result["mode"], "FAST")





class TestTwentyBarSwingStructureState(unittest.TestCase):
    def setUp(self):
        self.bull_highs = [
            100, 101, 105, 102, 101, 100, 102, 106, 104, 101,
            100, 102, 107, 104, 103, 102, 104, 108, 106, 105,
        ]
        self.bull_lows = [
            100, 99, 98, 99, 100, 95, 99, 100, 99, 98,
            94, 98, 100, 99, 98, 96, 100, 101, 100, 99,
        ]
        self.bear_highs = [300 - value for value in self.bull_lows]
        self.bear_lows = [300 - value for value in self.bull_highs]
        self.mixed_lows = [
            99, 98, 97, 98, 99, 96, 97, 98, 97, 96,
            95, 96, 97, 95, 94, 93, 94, 95, 94, 92,
        ]

    def test_higher_high_and_higher_low_select_bullish(self):
        result = update_20bar_swing_structure_state(
            {}, self.bull_highs, self.bull_lows, bar_key="bull-0"
        )
        self.assertTrue(result["ready"])
        self.assertTrue(result["structure_ready"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["high_relation"], "HH")
        self.assertEqual(result["low_relation"], "HL")
        self.assertTrue(result["initialized"])

    def test_lower_high_and_lower_low_select_bearish(self):
        result = update_20bar_swing_structure_state(
            {}, self.bear_highs, self.bear_lows, bar_key="bear-0"
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["high_relation"], "LH")
        self.assertEqual(result["low_relation"], "LL")

    def test_mixed_high_low_structure_holds_previous_direction(self):
        result = update_20bar_swing_structure_state(
            {
                "direction": "BULLISH",
                "swing20_direction": "BULLISH",
                "swing20_initialized": True,
            },
            self.bull_highs,
            self.mixed_lows,
            bar_key="mixed-0",
        )
        self.assertEqual(result["high_relation"], "HH")
        self.assertEqual(result["low_relation"], "LL")
        self.assertEqual(result["structure_direction"], "NEUTRAL")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["changed"])

    def test_reversal_needs_two_distinct_completed_bars_and_duplicate_is_ignored(self):
        state = {
            "direction": "BULLISH",
            "swing20_direction": "BULLISH",
            "swing20_initialized": True,
        }
        first = update_20bar_swing_structure_state(
            state, self.bear_highs, self.bear_lows, bar_key="bear-1"
        )
        self.assertEqual(first["direction"], "BULLISH")
        self.assertEqual(first["candidate_count"], 1)
        state = first["state"]

        duplicate = update_20bar_swing_structure_state(
            state, self.bear_highs, self.bear_lows, bar_key="bear-1"
        )
        self.assertEqual(duplicate["candidate_count"], 1)
        self.assertFalse(duplicate["switched"])
        state = duplicate["state"]

        confirmed = update_20bar_swing_structure_state(
            state, self.bear_highs, self.bear_lows, bar_key="bear-2"
        )
        self.assertEqual(confirmed["direction"], "BEARISH")
        self.assertTrue(confirmed["switched"])
        self.assertTrue(confirmed["changed"])

    def test_less_than_twenty_completed_bars_does_not_invent_a_direction(self):
        result = update_20bar_swing_structure_state(
            {}, self.bull_highs[:-1], self.bull_lows[:-1], bar_key="warmup"
        )
        self.assertFalse(result["ready"])
        self.assertEqual(result["direction"], "NEUTRAL")


class TestThirtyCompletedFiveMinuteBarSwingBOS(unittest.TestCase):
    def test_final_structure_requires_thirty_completed_five_minute_bars(self):
        highs = [100.0 + ((index * 7) % 11) for index in range(30)]
        lows = [value - 5.0 for value in highs]
        warmup = update_30bar_swing_structure_state(
            {}, highs[:-1], lows[:-1], [99.0] * 29, bar_key="warmup"
        )
        self.assertFalse(warmup["ready"])
        self.assertEqual(warmup["lookback_bars"], 30)

        complete = update_30bar_swing_structure_state(
            {}, highs, lows, [99.0] * 30, bar_key="complete"
        )
        self.assertTrue(complete["ready"])
        self.assertEqual(complete["lookback_bars"], 30)


    def _bullish_bos_bars(self):
        highs = [100.0] * 30
        lows = [98.0] * 30
        closes = [99.0] * 30
        lows[4] = 95.0
        highs[8] = 102.0
        lows[12] = 97.0
        highs[-1], lows[-1] = 102.3, 102.0
        closes[-2], closes[-1] = 101.9, 102.2
        return highs, lows, closes

    def _bearish_bos_bars(self):
        highs = [106.0] * 30
        lows = [104.5] * 30
        closes = [105.0] * 30
        highs[4] = 110.0
        lows[8] = 104.0
        highs[12] = 108.0
        highs[-1], lows[-1] = 104.2, 103.6
        closes[-2], closes[-1] = 104.1, 103.8
        return highs, lows, closes

    def test_bullish_5m_bos_requires_higher_low_then_resistance_close_break(self):
        highs, lows, closes = self._bullish_bos_bars()
        result = update_30bar_swing_structure_state(
            {}, highs, lows, closes, bar_key="bullish-bos"
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["bos_event"], "BULLISH_BOS")
        self.assertEqual(result["setup_pivot_type"], "HIGHER_LOW")
        self.assertEqual(result["break_level"], 102.0)
        self.assertTrue(result["changed"])

    def test_bearish_5m_bos_requires_lower_high_then_support_close_break(self):
        highs, lows, closes = self._bearish_bos_bars()
        result = update_30bar_swing_structure_state(
            {}, highs, lows, closes, bar_key="bearish-bos"
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["bos_event"], "BEARISH_BOS")
        self.assertEqual(result["setup_pivot_type"], "LOWER_HIGH")
        self.assertEqual(result["break_level"], 104.0)
        self.assertTrue(result["changed"])

    def test_5m_wick_above_resistance_without_completed_close_does_not_confirm_bos(self):
        highs, lows, closes = self._bullish_bos_bars()
        closes[-2], closes[-1] = 101.9, 102.0
        result = update_30bar_swing_structure_state(
            {}, highs, lows, closes, bar_key="wick-only"
        )
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["bos_event"], "")
        self.assertEqual(result["setup_direction"], "BULLISH")



    def test_5m_break_that_already_happened_before_current_close_is_not_backfilled(self):
        highs, lows, closes = self._bullish_bos_bars()
        closes[-2], closes[-1] = 102.2, 102.3
        result = update_30bar_swing_structure_state(
            {}, highs, lows, closes, bar_key="missed-cross"
        )
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["bos_event"], "")
        self.assertEqual(result["setup_direction"], "BULLISH")

    def test_opposite_5m_bos_switches_saved_direction_on_the_break_close(self):
        highs, lows, closes = self._bearish_bos_bars()
        state = {
            "direction": "BULLISH",
            "swing30_direction": "BULLISH",
            "swing30_initialized": True,
        }
        result = update_30bar_swing_structure_state(
            state, highs, lows, closes, bar_key="bearish-switch"
        )
        self.assertEqual(result["previous_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["bos_event"], "BEARISH_BOS")
        self.assertTrue(result["switched"])
        self.assertTrue(result["changed"])


class TestPrimaryTrendState(unittest.TestCase):
    def _bearish_history(self):
        closes = [130.0 - i for i in range(31)]
        ema20 = [130.0 - i * 0.90 for i in range(31)]
        return closes, ema20

    def _bullish_history(self):
        closes = [100.0 + i for i in range(31)]
        ema20 = [100.0 + i * 0.90 for i in range(31)]
        return closes, ema20

    def test_initial_primary_trend_uses_configured_long_slope_not_short_ema(self):
        closes, ema20 = self._bearish_history()
        result = update_primary_trend_state(
            {},
            closes,
            ema20,
            ema5_current=99.0,
            ema20_current=99.5,
            short_slope_pct=-0.10,
            bar_key="202611180900",
            lookback_bars=30,
            min_slope_pct=0.30,
            fallback_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["initialized"])
        self.assertFalse(result["switched"])

    def test_default_primary_lookback_is_180_completed_bars(self):
        closes = [100.0 + index * 0.01 for index in range(181)]
        ema20 = [100.0 + index * 0.01 for index in range(181)]
        ready = update_primary_trend_state(
            {}, closes, ema20,
            ema5_current=102.0, ema20_current=101.8,
            short_slope_pct=0.10, bar_key="default-180-ready",
        )
        self.assertEqual(ready["lookback_bars"], 180)
        self.assertTrue(ready["ready"])
        self.assertEqual(ready["state"]["lookback_bars"], 180)

        warmup = update_primary_trend_state(
            {}, closes[:-1], ema20[:-1],
            ema5_current=101.9, ema20_current=101.8,
            short_slope_pct=0.10, bar_key="default-180-warmup",
        )
        self.assertEqual(warmup["lookback_bars"], 180)
        self.assertFalse(warmup["ready"])

    def test_lookback_change_clears_old_240_bar_breakout_candidate(self):
        history = [100.0] * 181
        previous_state = {
            "direction": "BEARISH",
            "candidate_direction": "BULLISH",
            "candidate_count": 2,
            "candidate_level": 99.0,
            "last_bar_key": "old-lookback-bar",
            "lookback_bars": 240,
        }
        result = update_primary_trend_state(
            previous_state, history, history,
            ema5_current=100.2, ema20_current=100.0,
            short_slope_pct=0.10, bar_key="new-lookback-bar",
            lookback_bars=180,
        )
        self.assertFalse(result["switched"])
        self.assertEqual(result["candidate_count"], 0)
        self.assertEqual(result["state"]["candidate_count"], 0)
        self.assertIsNone(result["candidate_level"])

    def test_short_bullish_bounce_does_not_change_bearish_primary_trend(self):
        closes, ema20 = self._bearish_history()
        seeded = update_primary_trend_state(
            {}, closes, ema20,
            ema5_current=99.0, ema20_current=99.5,
            short_slope_pct=-0.10, bar_key="bar-0",
            lookback_bars=30, min_slope_pct=0.30,
        )
        bounce_closes = closes[1:] + [105.0]
        bounce_ema = ema20[1:] + [104.8]
        result = update_primary_trend_state(
            seeded["state"], bounce_closes, bounce_ema,
            ema5_current=105.1, ema20_current=104.8,
            short_slope_pct=0.10, bar_key="bar-1",
            lookback_bars=30, min_slope_pct=0.30,
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["switched"])
        self.assertIn("HOLD_BEARISH_PULLBACK", result["reason"])

    def test_bearish_to_bullish_requires_three_distinct_breakout_closes(self):
        closes, ema20 = self._bearish_history()
        state = update_primary_trend_state(
            {}, closes, ema20,
            ema5_current=99.0, ema20_current=99.5,
            short_slope_pct=-0.10, bar_key="bar-0",
            lookback_bars=30, min_slope_pct=0.30,
        )["state"]
        for index, close in enumerate((131.0, 131.5), start=1):
            closes = closes[1:] + [close]
            ema20 = ema20[1:] + [close - 0.2]
            result = update_primary_trend_state(
                state, closes, ema20,
                ema5_current=close + 0.1, ema20_current=close - 0.2,
                short_slope_pct=0.10, bar_key=f"bar-{index}",
                lookback_bars=30, min_slope_pct=0.30,
                break_buffer_pct=0.10, confirm_bars=3,
            )
            state = result["state"]
            self.assertEqual(result["direction"], "BEARISH")
            self.assertFalse(result["switched"])

        # Polling the same completed candle again must not count twice.
        duplicate = update_primary_trend_state(
            state, closes, ema20,
            ema5_current=131.6, ema20_current=131.3,
            short_slope_pct=0.10, bar_key="bar-2",
            lookback_bars=30, min_slope_pct=0.30,
            break_buffer_pct=0.10, confirm_bars=3,
        )
        self.assertEqual(duplicate["candidate_count"], 2)
        self.assertFalse(duplicate["switched"])

        closes = closes[1:] + [132.0]
        ema20 = ema20[1:] + [131.8]
        final = update_primary_trend_state(
            state, closes, ema20,
            ema5_current=132.1, ema20_current=131.8,
            short_slope_pct=0.10, bar_key="bar-3",
            lookback_bars=30, min_slope_pct=0.30,
            break_buffer_pct=0.10, confirm_bars=3,
        )
        self.assertEqual(final["direction"], "BULLISH")
        self.assertTrue(final["switched"])

    def test_short_bearish_dip_does_not_change_bullish_primary_trend(self):
        closes, ema20 = self._bullish_history()
        seeded = update_primary_trend_state(
            {}, closes, ema20,
            ema5_current=130.0, ema20_current=129.5,
            short_slope_pct=0.10, bar_key="bar-0",
            lookback_bars=30, min_slope_pct=0.30,
        )
        dip_closes = closes[1:] + [125.0]
        dip_ema = ema20[1:] + [125.2]
        result = update_primary_trend_state(
            seeded["state"], dip_closes, dip_ema,
            ema5_current=124.9, ema20_current=125.2,
            short_slope_pct=-0.10, bar_key="bar-1",
            lookback_bars=30, min_slope_pct=0.30,
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["switched"])
        self.assertIn("HOLD_BULLISH_PULLBACK", result["reason"])

    def test_insufficient_history_uses_one_fallback_side(self):
        result = update_primary_trend_state(
            {}, [100.0] * 20, [100.0] * 20,
            ema5_current=100.0, ema20_current=100.0,
            short_slope_pct=0.0, bar_key="warmup",
            lookback_bars=30, fallback_direction="NEUTRAL",
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["state"]["direction"], "BULLISH")
        self.assertTrue(result["initialized"])
        self.assertFalse(result["ready"])
        self.assertEqual(result["reason"], "PRIMARY_TREND_WARMUP_HOLD")

    def test_warmup_fallback_side_is_locked_until_confirmed_range_break(self):
        warmup = update_primary_trend_state(
            {}, [100.0] * 20, [100.0] * 20,
            ema5_current=100.0, ema20_current=100.0,
            short_slope_pct=0.0, bar_key="warmup",
            lookback_bars=30, fallback_direction="NEUTRAL",
        )
        self.assertEqual(warmup["direction"], "BULLISH")
        self.assertTrue(warmup["initialized"])

        closes = [130.0 - i for i in range(31)]
        ema20 = [130.0 - i * 0.90 for i in range(31)]
        result = update_primary_trend_state(
            warmup["state"], closes, ema20,
            ema5_current=100.0, ema20_current=101.0,
            short_slope_pct=-0.10, bar_key="full-history-1",
            lookback_bars=30, min_slope_pct=0.30,
            break_buffer_pct=0.10, confirm_bars=3,
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["switched"])
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertEqual(result["candidate_count"], 1)



class TestPrimaryDirectionSignalLatch(unittest.TestCase):
    def test_first_same_direction_reentry_is_allowed_but_repeats_are_suppressed(self):
        first = update_primary_direction_signal_latch(
            {},
            "BULLISH",
            signal_candidate=True,
            new_primary_regime=True,
        )
        self.assertTrue(first["emit"])
        self.assertTrue(first["state"]["direction_signal_emitted"])

        second = update_primary_direction_signal_latch(
            first["state"],
            "BULLISH",
            signal_candidate=True,
        )
        third = update_primary_direction_signal_latch(
            second["state"],
            "BULLISH",
            signal_candidate=True,
        )
        self.assertFalse(second["emit"])
        self.assertFalse(third["emit"])
        self.assertEqual(third["state"]["direction_signal_latch_direction"], "BULLISH")

    def test_existing_primary_regime_without_latch_does_not_replay_signal_after_upgrade(self):
        result = update_primary_direction_signal_latch(
            {"direction": "BULLISH"},
            "BULLISH",
            signal_candidate=True,
            new_primary_regime=False,
        )
        self.assertFalse(result["emit"])
        self.assertTrue(result["state"]["direction_signal_emitted"])

    def test_confirmed_primary_direction_change_resets_latch_once(self):
        bullish = update_primary_direction_signal_latch(
            {},
            "BULLISH",
            signal_candidate=True,
            new_primary_regime=True,
        )
        bearish = update_primary_direction_signal_latch(
            bullish["state"],
            "BEARISH",
            signal_candidate=True,
            new_primary_regime=True,
        )
        duplicate_bearish = update_primary_direction_signal_latch(
            bearish["state"],
            "BEARISH",
            signal_candidate=True,
            new_primary_regime=False,
        )
        self.assertTrue(bearish["emit"])
        self.assertFalse(duplicate_bearish["emit"])


class TestCountertrendStructureContext(unittest.TestCase):
    def test_initial_direction_and_same_direction_continuation_are_allowed(self):
        self.assertTrue(
            evaluate_countertrend_structure_gate(
                "NEUTRAL", "BULLISH", bullish_structure_blocked=True
            )["allowed"]
        )
        self.assertTrue(
            evaluate_countertrend_structure_gate(
                "BULLISH", "BULLISH", bullish_structure_blocked=True
            )["allowed"]
        )

    def test_bullish_ema_reversal_is_not_vetoed_by_60bar_down_structure(self):
        result = evaluate_countertrend_structure_gate(
            "BEARISH", "BULLISH", bullish_structure_blocked=True
        )
        self.assertTrue(result["allowed"])
        self.assertFalse(result["blocked"])
        self.assertTrue(result["structure_conflict"])
        self.assertEqual(result["reason"], "STRUCTURE_CONTEXT_ONLY")

    def test_bearish_ema_reversal_is_not_vetoed_by_60bar_up_structure(self):
        result = evaluate_countertrend_structure_gate(
            "BULLISH", "BEARISH", bearish_structure_blocked=True
        )
        self.assertTrue(result["allowed"])
        self.assertFalse(result["blocked"])
        self.assertTrue(result["structure_conflict"])
        self.assertEqual(result["reason"], "STRUCTURE_CONTEXT_ONLY")

    def test_reversal_without_structure_conflict_is_allowed(self):
        self.assertTrue(
            evaluate_countertrend_structure_gate("BEARISH", "BULLISH")["allowed"]
        )
        self.assertTrue(
            evaluate_countertrend_structure_gate("BULLISH", "BEARISH")["allowed"]
        )

    def test_adaptive_fast_reason_is_preserved(self):
        result = evaluate_countertrend_structure_gate(
            "BEARISH", "BULLISH",
            bullish_structure_blocked=True,
            fast_reversal_approved=True,
        )
        self.assertTrue(result["allowed"])
        self.assertTrue(result["structure_conflict"])
        self.assertEqual(result["reason"], "ADAPTIVE_FAST_APPROVED")


class TestTelegramDirectionEvidence(unittest.TestCase):
    def test_fast_approval_explains_metrics_and_keeps_bos_role_separate(self):
        lines = build_ema_telegram_evidence(
            {
                "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "EMA520_CROSS",
                "EMA520_CROSS_DIRECTION": "BULLISH",
                "EMA5_EMA20_GAP_PCT": 0.12,
                "EMA20_SLOPE_PCT": 0.10,
                "EMA20_TREND_SLOPE_PCT": 0.03,
                "EMA520_ADAPTIVE_FAST_MODE": "FAST",
                "EMA520_ADAPTIVE_FAST_SCORE": 9,
                "EMA520_ADAPTIVE_FAST_SCORE_THRESHOLD": 8,
                "EMA520_ADAPTIVE_FAST_METRICS_READY": True,
                "EMA520_ADAPTIVE_FAST_MOVE_1M_PCT": 0.24,
                "EMA520_ADAPTIVE_FAST_MOVE_3M_PCT": 0.55,
                "EMA520_ADAPTIVE_FAST_ATR_PCT": 0.20,
                "EMA520_ADAPTIVE_FAST_RVOL": 1.8,
                "EMA520_ADAPTIVE_FAST_BREAKOUT_5BAR": True,
                "EMA520_ADAPTIVE_FAST_RECENT_FLIPS": 0,
                "EMA520_ADAPTIVE_FAST_REASONS": [
                    "1M_IMPULSE_STRONG", "3M_IMPULSE_STRONG",
                    "RVOL_ELEVATED", "PRIOR_5BAR_BREAKOUT",
                    "EMA20_SHORT_SLOPE_STRONG", "EMA510_ALIGNED",
                ],
                "SWING_BOS_5M_STATUS": "CONFIRMED",
                "SWING_BOS_5M_EVENT_TYPE": "BOS",
                "SWING_BOS_5M_DIRECTION": "BULLISH",
                "SWING_BOS_5M_STRUCTURE_BIAS": "BULLISH",
            },
            "BULLISH",
        )
        text = "\n".join(lines)
        self.assertIn("골든크로스", text)
        self.assertIn("FAST 승인 (9/10점", text)
        self.assertIn("1분 변화 +0.240%", text)
        self.assertIn("상대 거래량 1.80배", text)
        self.assertIn("5분 구조 참고: 완료 5분봉 상승 BOS 확인", text)
        self.assertIn("CHoCH=조기 경고", text)
        self.assertIn("반대 확정 BOS=기존 전략 보유분 위험청산만(반대 매수 없음)", text)
        self.assertIn("최근 20개 완료 1분봉 스윙 고점·저점(HH·HL/LH·LL)=최종 방향·ETF 선택", text)
        self.assertIn("180봉 추세=보조 참고", text)

    def test_opposite_ema_confirmation_is_shown_while_old_final_direction_is_held(self):
        lines = build_ema_telegram_evidence(
            {
                "EMA5_EMA20_GAP_PCT": -2.12,
                "EMA20_SLOPE_PCT": -0.699,
                "EMA20_TREND_SLOPE_PCT": -5.424,
                "EMA520_PENDING_DIRECTION": "BEARISH",
                "EMA520_PENDING_COUNT": 1,
                "EMA520_REQUIRED_CONFIRM_BARS": 3,
                "PRIMARY_TREND_DIRECTION": "BULLISH",
                "PRIMARY_TREND_READY": True,
                "PRIMARY_TREND_SLOPE_PCT": 0.42,
                "SWING_BOS_5M_STATUS": "WAIT",
            },
            "BULLISH",
        )
        text = "\\n".join(lines)
        self.assertIn("EMA5/20 이격 -2.120%", text)
        self.assertIn("EMA20 단기 기울기 -0.699%", text)
        self.assertIn("EMA20 장기 기울기 -5.424%", text)
        self.assertIn("반대 방향 EMA 확인: 하락 (BEARISH) 후보 1/3 완료봉 확인 중", text)
        self.assertIn(
            "현재 유지 사유: 기존 상승 최종 방향 유지 — 반대 방향 확인봉 완료 전에는 전환 미확정",
            text,
        )
        self.assertIn("180봉 추세 참고", text)
        self.assertNotIn("180봉 주 추세=최종 ETF 선택", text)


    def test_swing30_final_authority_is_reported_and_ema_fast_is_not_presented_as_a_signal(self):
        lines = build_ema_telegram_evidence(
            {
                "SWING30_FINAL_AUTHORITY": True,
                "SWING30_HIGH_RELATION": "LH",
                "SWING30_LOW_RELATION": "LL",
                "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "SWING30_STRUCTURE_30",
                "EMA520_PENDING_DIRECTION": "BULLISH",
                "EMA520_PENDING_COUNT": 1,
                "EMA520_REQUIRED_CONFIRM_BARS": 3,
                "EMA520_ADAPTIVE_FAST_MODE": "FAST",
                "EMA520_ADAPTIVE_FAST_SCORE": 10,
                "EMA520_ADAPTIVE_FAST_METRICS_READY": True,
            },
            "BEARISH",
        )
        rendered = "\\n".join(lines)
        self.assertIn("방향 확정 근거: 최근 30개 완료 5분봉 하락 BOS | 고점=LH | 저점=LL", rendered)
        self.assertIn("고점=LH | 저점=LL", rendered)
        self.assertNotIn("EMA5/EMA20 데드크로스", rendered)
        self.assertNotIn("FAST 승인", rendered)
        self.assertNotIn("반대 방향 EMA 확인", rendered)

    def test_fast_hold_explains_missing_confirmation_conditions(self):
        lines = build_ema_telegram_evidence(
            {
                "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "EMA520_CROSS",
                "EMA520_CROSS_DIRECTION": "BEARISH",
                "EMA520_ADAPTIVE_FAST_MODE": "CONFIRM_3",
                "EMA520_ADAPTIVE_FAST_SCORE": 5,
                "EMA520_ADAPTIVE_FAST_SCORE_THRESHOLD": 8,
                "EMA520_ADAPTIVE_FAST_METRICS_READY": True,
                "EMA520_ADAPTIVE_FAST_MOVE_1M_PCT": -0.05,
                "EMA520_ADAPTIVE_FAST_MOVE_3M_PCT": -0.10,
                "EMA520_ADAPTIVE_FAST_ATR_PCT": 0.20,
                "EMA520_ADAPTIVE_FAST_RVOL": 1.10,
                "EMA520_ADAPTIVE_FAST_BREAKOUT_5BAR": False,
                "EMA520_ADAPTIVE_FAST_RECENT_FLIPS": 1,
                "EMA20_SLOPE_PCT": 0.01,
                "SWING_BOS_5M_STATUS": "WAIT",
            },
            "BEARISH",
        )
        text = "\n".join(lines)
        self.assertIn("FAST 보류", text)
        self.assertIn("완료 1분봉 3개 확인", text)
        self.assertIn("최근 10분 방향 반전 1회", text)
        self.assertIn("상대 거래량 1.50배 미달", text)
        self.assertIn("직전 5봉 고점/저점 돌파 미확인", text)
        self.assertIn("5분 구조 참고: 확정된 BOS/CHoCH 없음 (최종 방향은 20봉 스윙 고점·저점 기준)", text)
        self.assertNotIn("5분봉 BOS/CHoCH 확정 이벤트 대기", text)


    def test_latest_choch_is_observation_not_final_direction_source(self):
        lines = build_ema_telegram_evidence(
            {
                "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "",
                "EMA520_CROSS_DIRECTION": "BULLISH",
                "SWING_BOS_5M_STATUS": "CONFIRMED",
                "SWING_BOS_5M_EVENT_TYPE": "CHOCH",
                "SWING_BOS_5M_DIRECTION": "BEARISH",
            },
            "BULLISH",
        )
        rendered = "\\n".join(lines)
        self.assertIn("EMA5/EMA20 골든크로스", rendered)
        self.assertIn("5분 구조 참고: 완료 5분봉 하락 CHoCH 확인 (조기 경고 전용 · 자동매도 없음)", rendered)
        self.assertIn("CHoCH=조기 경고", rendered)
        self.assertNotIn("자동청산 미사용", rendered)
        self.assertNotIn("5분봉 CHoCH 이벤트로 하락 확정", rendered)
    def test_structure_bias_waiting_label_is_descriptive_not_a_trade_wait(self):
        lines = build_ema_telegram_evidence(
            {
                "SWING_BOS_5M_STATUS": "WATCH",
                "SWING_BOS_5M_STRUCTURE_BIAS": "BULLISH",
            },
            "BULLISH",
        )
        text = "\\n".join(lines)
        self.assertIn("5분 구조 참고: 상승 구조 형성 중 (BOS/CHoCH 미확정)", text)
        self.assertNotIn("확정 이벤트 대기", text)

    def test_restored_status_does_not_claim_a_new_trade_signal(self):
        lines = build_ema_telegram_evidence(
            {"SWING_BOS_5M_STATUS": "WAIT"},
            "BULLISH",
            status_only=True,
        )
        text = "\n".join(lines)
        self.assertIn("저장된 EMA5/EMA20 1분봉 최종 방향 복원", text)
        self.assertNotIn("FAST 승인", text)
        self.assertIn("신규 주문 신호 아님", text)



    def test_confirmed_swing30_bos_shows_all_five_tmgm_checklist_items(self):
        lines = build_ema_telegram_evidence(
            {
                "SWING30_FINAL_AUTHORITY": True,
                "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "SWING30_STRUCTURE_30",
                "SWING30_BOS_EVENT": "BULLISH_BOS",
                "SWING30_HIGH_RELATION": "HH",
                "SWING30_LOW_RELATION": "HL",
                "SWING30_BOS_SETUP_PIVOT_TYPE": "HIGHER_LOW",
                "SWING30_BOS_SETUP_PIVOT_PRICE": 101.0,
                "SWING30_BOS_PRIOR_PIVOT_PRICE": 100.0,
                "SWING30_BOS_BREAK_LEVEL": 103.0,
                "SWING30_BOS_PREVIOUS_CLOSE": 102.9,
                "SWING30_BOS_CURRENT_CLOSE": 103.2,
                "SWING30_BOS_BUFFER_PCT": 0.03,
                "SWING30_TOLERANCE_PCT": 0.10,
                "SWING30_PIVOT_WIDTH": 2,
                "SWING30_BAR_INTERVAL_MINUTES": 5,
                "PRIMARY_TREND_DIRECTION": "BULLISH",
                "PRIMARY_TREND_SLOPE_PCT": 0.42,
                "EMA20_TREND_DIRECTION": "BULLISH",
                "SWING30_WINDOW_RANGE_PCT": 3.8,
                "SWING30_RANGE_ATR_MULTIPLE": 6.4,
                "SWING30_CLOSE_POSITION_PCT": 91.0,
            },
            "BULLISH",
        )
        rendered = "\n".join(lines)
        for label in (
            "① 지배 추세:",
            "② 유의미한 스윙:",
            "③ 돌파 대기선 통과:",
            "④ 캔들 종가 확인:",
            "⑤ 시장 맥락:",
        ):
            self.assertIn(label, rendered)
        self.assertIn("Higher Low 이후 저항 상향 돌파", rendered)
        self.assertIn("좌·우 각 2개 완료 5분봉 확정", rendered)
        self.assertIn("범위/ATR14 6.4배", rendered)
        self.assertIn("돌파선 재테스트는 아직 미확인", rendered)
        self.assertIn("BOS 확정·방향·주문을 차단하거나 변경하지 않음", rendered)
        self.assertIn("종가 기준 통과", rendered)
        self.assertNotIn("EMA5/EMA20 골든크로스", rendered)


class TestBosEmaRelation(unittest.TestCase):
    def test_bearish_structure_against_bullish_ema_is_countertrend_choch_context(self):
        result = classify_bos_ema_relation("BULLISH", "BEARISH")
        self.assertEqual(result["relation"], "COUNTERTREND")
        self.assertEqual(result["context_event_type"], "CHOCH")
        self.assertTrue(result["countertrend"])

    def test_bullish_structure_against_bearish_ema_is_countertrend_choch_context(self):
        result = classify_bos_ema_relation("BEARISH", "BULLISH")
        self.assertEqual(result["relation"], "COUNTERTREND")
        self.assertEqual(result["context_event_type"], "CHOCH")
        self.assertTrue(result["countertrend"])

    def test_bullish_structure_with_bullish_ema_is_aligned_bos_context(self):
        result = classify_bos_ema_relation("BULLISH", "BULLISH")
        self.assertEqual(result["relation"], "ALIGNED")
        self.assertEqual(result["context_event_type"], "BOS")
        self.assertFalse(result["countertrend"])

    def test_missing_ema_baseline_is_not_misclassified(self):
        result = classify_bos_ema_relation("NEUTRAL", "BEARISH")
        self.assertEqual(result["relation"], "NO_BASELINE")
        self.assertEqual(result["context_event_type"], "UNCLASSIFIED")
        self.assertFalse(result["countertrend"])


class TestEmaPrimaryBosActions(unittest.TestCase):
    def test_countertrend_ema_golden_cross_is_not_blocked_when_no_fresh_bos_exists(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "BEARISH", "NONE", False, True,
            bos_prior_direction="BEARISH",
            bos_status="CONFIRMED",
            bos_structure_bias="BEARISH",
            current_final_direction="BEARISH",
            bos_event_is_latest=False,
        )
        self.assertTrue(result["ema_entry"])
        self.assertFalse(result["ema_entry_blocked_by_bos"])
        self.assertFalse(result["bos_exit_only"])
        self.assertFalse(result["choch_exit"])
        self.assertFalse(result["bos_add_entry"])

    def test_ema_entry_does_not_require_matching_confirmed_bos(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "BULLISH", "NONE", False, True,
            bos_prior_direction="BULLISH",
            bos_status="CONFIRMED",
            bos_structure_bias="BULLISH",
        )
        self.assertTrue(result["ema_entry"])
        self.assertFalse(result["ema_entry_blocked_by_bos"])
        self.assertFalse(result["bos_add_entry"])

    def test_ema_entry_is_allowed_while_bos_is_unconfirmed(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "NEUTRAL", "NONE", False, True,
            bos_status="WATCH",
            bos_structure_bias="BULLISH",
        )
        self.assertTrue(result["ema_entry"])
        self.assertFalse(result["bos_exit_only"])

    def test_fresh_opposite_choch_is_warning_only_not_an_exit(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "BEARISH", "CHOCH", True, False,
            bos_prior_direction="BULLISH",
            bos_status="CONFIRMED",
            bos_structure_bias="BEARISH",
            current_final_direction="BULLISH",
            bos_event_is_latest=True,
        )
        self.assertTrue(result["choch_observation"])
        self.assertFalse(result["bos_exit_only"])
        self.assertFalse(result["choch_exit"])
        self.assertFalse(result["ema_entry"])
        self.assertFalse(result["bos_add_entry"])

    def test_choch_observation_does_not_suppress_same_cycle_ema_entry(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "BEARISH", "CHOCH", True, True,
            bos_prior_direction="BULLISH",
            bos_status="CONFIRMED",
            bos_structure_bias="BEARISH",
            current_final_direction="BULLISH",
            bos_event_is_latest=True,
            ema_event_is_latest=False,
        )
        self.assertTrue(result["ema_entry"])
        self.assertTrue(result["choch_observation"])
        self.assertFalse(result["bos_exit_only"])

    def test_countertrend_uses_ema_direction_captured_at_event_not_later_current_direction(self):
        result = resolve_ema_primary_bos_actions(
            "BEARISH", "BEARISH", "BOS", True, False,
            bos_status="CONFIRMED",
            bos_ema_reference_direction="BULLISH",
            current_final_direction="NEUTRAL",
            bos_event_is_latest=True,
        )
        self.assertTrue(result["countertrend_structure_observation"])
        self.assertEqual(result["bos_ema_reference_direction"], "BULLISH")
        self.assertEqual(result["bos_ema_relation"], "COUNTERTREND")
        self.assertEqual(result["ema_context_event_type"], "CHOCH")
        self.assertFalse(result["bos_exit_only"])

    def test_same_direction_bos_never_adds_or_exits_position(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "BULLISH", "BOS", True, False,
            bos_prior_direction="BULLISH",
            bos_status="CONFIRMED",
            bos_structure_bias="BULLISH",
            current_final_direction="BULLISH",
            bos_event_is_latest=True,
        )
        self.assertFalse(result["ema_entry"])
        self.assertFalse(result["countertrend_structure_observation"])
        self.assertFalse(result["bos_exit_only"])
        self.assertFalse(result["choch_exit"])
        self.assertFalse(result["bos_add_entry"])

    def test_fresh_opposite_confirmed_bos_requests_exit_only(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "BEARISH", "BOS", True, False,
            bos_prior_direction="BULLISH",
            bos_status="CONFIRMED",
            bos_structure_bias="BEARISH",
            current_final_direction="BULLISH",
            bos_event_is_latest=True,
            ema_event_is_latest=False,
        )
        self.assertTrue(result["countertrend_structure_observation"])
        self.assertTrue(result["bos_exit_only"])
        self.assertEqual(result["bos_exit_direction"], "BULLISH")
        self.assertFalse(result["ema_entry"])
        self.assertFalse(result["bos_add_entry"])
        self.assertFalse(result["choch_exit"])

    def test_opposite_bos_does_not_exit_when_ema_event_is_newer(self):
        result = resolve_ema_primary_bos_actions(
            "BEARISH", "BEARISH", "BOS", True, True,
            bos_prior_direction="BULLISH",
            bos_status="CONFIRMED",
            current_final_direction="BULLISH",
            bos_event_is_latest=False,
            ema_event_is_latest=True,
        )
        self.assertFalse(result["bos_exit_only"])
        self.assertTrue(result["ema_entry"])

    def test_opposite_bos_requires_current_final_direction_and_latest_event(self):
        no_baseline = resolve_ema_primary_bos_actions(
            "NEUTRAL", "BEARISH", "BOS", True, False,
            bos_status="CONFIRMED",
            current_final_direction="NEUTRAL",
            bos_event_is_latest=True,
        )
        stale = resolve_ema_primary_bos_actions(
            "BULLISH", "BEARISH", "BOS", True, False,
            bos_status="CONFIRMED",
            current_final_direction="BULLISH",
            bos_event_is_latest=False,
            ema_event_is_latest=True,
        )
        not_confirmed = resolve_ema_primary_bos_actions(
            "BULLISH", "BEARISH", "BOS", True, False,
            bos_status="ACTIVE",
            current_final_direction="BULLISH",
            bos_event_is_latest=True,
        )
        self.assertFalse(no_baseline["bos_exit_only"])
        self.assertFalse(stale["bos_exit_only"])
        self.assertFalse(not_confirmed["bos_exit_only"])

    def test_opposite_bos_context_from_event_snapshot_needs_active_direction_match(self):
        result = resolve_ema_primary_bos_actions(
            "BEARISH", "BEARISH", "BOS", True, False,
            bos_status="CONFIRMED",
            bos_ema_reference_direction="BULLISH",
            current_final_direction="BEARISH",
            bos_event_is_latest=True,
        )
        self.assertTrue(result["countertrend_structure_observation"])
        self.assertFalse(result["bos_exit_only"])

    def test_neutral_ema_never_creates_action_from_bos(self):
        result = resolve_ema_primary_bos_actions(
            "NEUTRAL", "BULLISH", "BOS", True, False,
            bos_prior_direction="BEARISH",
            bos_status="CONFIRMED",
            bos_structure_bias="BULLISH",
            current_final_direction="NEUTRAL",
            bos_event_is_latest=True,
        )
        self.assertFalse(result["ema_entry"])
        self.assertFalse(result["bos_exit_only"])
        self.assertFalse(result["choch_exit"])
        self.assertFalse(result["bos_add_entry"])

    def test_ema_entry_is_allowed_when_ema_cross_is_the_newest_event(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "BEARISH", "CHOCH", True, True,
            bos_prior_direction="BEARISH",
            current_final_direction="BEARISH",
            ema_event_is_latest=True,
            bos_event_is_latest=False,
        )
        self.assertTrue(result["ema_entry"])
        self.assertFalse(result["bos_exit_only"])
        self.assertFalse(result["choch_exit"])

    def test_same_direction_choch_does_not_exit_current_final(self):
        result = resolve_ema_primary_bos_actions(
            "BEARISH", "BEARISH", "CHOCH", True, False,
            bos_prior_direction="BULLISH",
            current_final_direction="BEARISH",
            bos_event_is_latest=True,
        )
        self.assertFalse(result["bos_exit_only"])
        self.assertFalse(result["choch_exit"])

class TestFinalDirectionEventState(unittest.TestCase):

    def test_choch_does_not_override_ema_direction_and_ema_cross_remains_authoritative(self):
        state = update_final_direction_event_state(
            {},
            session_date="20261111",
            initial_direction="BULLISH",
            ema_direction="BULLISH",
            ema_direction_changed=False,
            ema_bar_key="202611110900",
            bos_direction="BEARISH",
            bos_event_type="CHOCH",
            bos_new_event=True,
            bos_event_key="choch-0904",
            bos_bar_key="202611110900",
        )
        self.assertEqual(state["direction"], "BULLISH")
        self.assertEqual(state["direction_source"], "EMA_BASELINE")
        self.assertEqual(state["applied_event_source"], "")
        self.assertTrue(state["bos_event_applied"])
        self.assertEqual(state["bos_observation_direction"], "BEARISH")

        held = update_final_direction_event_state(
            state,
            session_date="20261111",
            initial_direction="BULLISH",
            ema_direction="BULLISH",
            ema_direction_changed=False,
            ema_bar_key="202611110905",
            bos_direction="BEARISH",
            bos_event_type="NONE",
            bos_new_event=False,
            bos_event_key="",
            bos_bar_key="",
        )
        self.assertEqual(held["direction"], "BULLISH")
        self.assertEqual(held["applied_event_source"], "")

        ema_flip = update_final_direction_event_state(
            held,
            session_date="20261111",
            initial_direction="BULLISH",
            ema_direction="BEARISH",
            ema_direction_changed=True,
            ema_bar_key="202611110906",
            bos_direction="BEARISH",
            bos_event_type="NONE",
            bos_new_event=False,
            bos_event_key="",
            bos_bar_key="",
        )
        self.assertEqual(ema_flip["direction"], "BEARISH")
        self.assertEqual(ema_flip["applied_event_source"], "SESSION_EMA")


    def test_swing20_structure_event_is_persisted_as_final_direction_source(self):
        state = update_final_direction_event_state(
            {
                "session_date": "20261119",
                "direction": "BULLISH",
                "last_event_time_zone": "KST",
                "last_event_priority": 0,
            },
            session_date="20261119",
            initial_direction="BULLISH",
            ema_direction="BEARISH",
            ema_direction_changed=True,
            ema_bar_key="202611190915",
            bos_direction="NEUTRAL",
            bos_event_type="NONE",
            bos_new_event=False,
            bos_event_key="",
            bos_bar_key="",
            direction_event_source="SWING20_STRUCTURE_20",
        )
        self.assertEqual(state["direction"], "BEARISH")
        self.assertEqual(state["applied_event_source"], "SWING20_STRUCTURE_20")
        self.assertEqual(state["direction_policy"], "SWING20_STRUCTURE_20_ONLY")
        self.assertTrue(state["ema_event_applied"])
        self.assertTrue(state["direction_changed"])

        held = update_final_direction_event_state(
            state,
            session_date="20261119",
            initial_direction="BEARISH",
            ema_direction="BEARISH",
            ema_direction_changed=False,
            ema_bar_key="202611190916",
            bos_direction="NEUTRAL",
            bos_event_type="NONE",
            bos_new_event=False,
            bos_event_key="",
            bos_bar_key="",
            direction_event_source="SWING20_STRUCTURE_20",
        )
        self.assertEqual(held["direction"], "BEARISH")
        self.assertEqual(held["applied_event_source"], "")
        self.assertEqual(held["direction_policy"], "SWING20_STRUCTURE_20_ONLY")

    def test_five_minute_choch_does_not_override_simultaneous_ema_cross(self):
        state = update_final_direction_event_state(
            {},
            session_date="20261111",
            initial_direction="BEARISH",
            ema_direction="BULLISH",
            ema_direction_changed=True,
            ema_bar_key="202611110902",
            bos_direction="BEARISH",
            bos_event_type="CHOCH",
            bos_new_event=True,
            bos_event_key="choch-0904",
            bos_bar_key="202611110900",
        )
        self.assertEqual(state["direction"], "BULLISH")
        self.assertEqual(state["applied_event_source"], "SESSION_EMA")
        self.assertTrue(state["bos_event_applied"])
    def test_newer_ema_cross_wins_over_older_structure_event(self):
        state = update_final_direction_event_state(
            {},
            session_date="20261111",
            initial_direction="BEARISH",
            ema_direction="BULLISH",
            ema_direction_changed=True,
            ema_bar_key="202611110905",
            bos_direction="BEARISH",
            bos_event_type="CHOCH",
            bos_new_event=True,
            bos_event_key="choch-0904",
            bos_bar_key="202611110900",
        )
        self.assertEqual(state["direction"], "BULLISH")
        self.assertEqual(state["applied_event_source"], "SESSION_EMA")


    def test_same_direction_bos_is_recorded_as_observation_only(self):
        state = update_final_direction_event_state(
            {},
            session_date="20261111",
            initial_direction="BULLISH",
            ema_direction="BULLISH",
            ema_direction_changed=False,
            ema_bar_key="202611110900",
            bos_direction="BULLISH",
            bos_event_type="BOS",
            bos_new_event=True,
            bos_event_key="bos-0904",
            bos_bar_key="202611110900",
        )
        self.assertEqual(state["direction"], "BULLISH")
        self.assertEqual(state["applied_event_source"], "")
        self.assertTrue(state["bos_event_applied"])
        self.assertFalse(state["direction_changed"])

    def test_opposite_bos_never_reverses_final_ema_direction(self):
        state = update_final_direction_event_state(
            {},
            session_date="20261111",
            initial_direction="BULLISH",
            ema_direction="BULLISH",
            ema_direction_changed=False,
            ema_bar_key="202611110900",
            bos_direction="BEARISH",
            bos_event_type="BOS",
            bos_new_event=True,
            bos_event_key="bos-bear-0904",
            bos_bar_key="202611110900",
        )
        self.assertEqual(state["direction"], "BULLISH")
        self.assertFalse(state["direction_changed"])
        self.assertTrue(state["bos_event_applied"])

    def test_old_structure_event_cannot_override_later_ema_cross(self):
        state = update_final_direction_event_state(
            {},
            session_date="20261111",
            initial_direction="BULLISH",
            ema_direction="BULLISH",
            ema_direction_changed=False,
            ema_bar_key="202611110900",
            bos_direction="BEARISH",
            bos_event_type="CHOCH",
            bos_new_event=True,
            bos_event_key="choch-old",
            bos_bar_key="202611110900",
        )
        state = update_final_direction_event_state(
            state,
            session_date="20261111",
            initial_direction="BULLISH",
            ema_direction="BEARISH",
            ema_direction_changed=True,
            ema_bar_key="202611110906",
            bos_direction="BEARISH",
            bos_event_type="NONE",
            bos_new_event=False,
            bos_event_key="",
            bos_bar_key="",
        )
        replay = update_final_direction_event_state(
            state,
            session_date="20261111",
            initial_direction="BEARISH",
            ema_direction="BEARISH",
            ema_direction_changed=False,
            ema_bar_key="202611110907",
            bos_direction="BEARISH",
            bos_event_type="CHOCH",
            bos_new_event=True,
            bos_event_key="choch-old",
            bos_bar_key="202611110900",
        )
        self.assertEqual(replay["direction"], "BEARISH")
        self.assertEqual(replay["applied_event_source"], "")

    def test_persisted_choch_final_state_is_migrated_back_to_ema_baseline(self):
        old_state = {
            "session_date": "20261113",
            "direction": "BEARISH",
            "direction_source": "BOS_CHOCH",
            "last_event_source": "BOS_CHOCH",
            "last_event_type": "CHOCH",
            "last_event_key": "old-choch",
            "last_event_time_key": "202611131000",
            "last_event_priority": 2,
            "last_event_direction": "BEARISH",
            "last_ema_event_key": "",
            "last_bos_event_key": "old-choch",
            "last_event_time_zone": "KST",
        }
        state = update_final_direction_event_state(
            old_state,
            session_date="20261113",
            initial_direction="BULLISH",
            ema_direction="BULLISH",
            ema_direction_changed=False,
            ema_bar_key="202611131005",
            bos_direction="BEARISH",
            bos_event_type="NONE",
            bos_new_event=False,
            bos_event_key="",
            bos_bar_key="",
        )
        self.assertEqual(state["direction"], "BULLISH")
        self.assertEqual(state["direction_source"], "EMA_BASELINE")
        self.assertEqual(state["direction_policy"], "SESSION_EMA_ONLY")
        self.assertNotEqual(state["last_event_source"], "BOS_CHOCH")

    def test_legacy_new_york_event_time_is_migrated_to_kst_before_comparison(self):
        old_state = {
            "session_date": "20261113",
            "direction": "BEARISH",
            "last_event_source": "EMA520_CROSS",
            "last_event_type": "EMA_CROSS",
            "last_event_key": "EMA520_CROSS:202611131030:BEARISH",
            "last_event_time_key": "202611131030",
            "last_event_priority": 1,
            "last_event_direction": "BEARISH",
            "last_ema_event_key": "EMA520_CROSS:202611131030:BEARISH",
            "last_bos_event_key": "",
        }
        state = update_final_direction_event_state(
            old_state,
            session_date="20261113",
            initial_direction="BEARISH",
            ema_direction="BULLISH",
            ema_direction_changed=True,
            ema_bar_key="202611131031",
            bos_direction="NEUTRAL",
            bos_event_type="NONE",
            bos_new_event=False,
            bos_event_key="",
            bos_bar_key="",
            source_timezone="America/New_York",
        )
        self.assertEqual(state["direction"], "BULLISH")
        self.assertEqual(state["last_event_time_key"], "202611140031")
        self.assertEqual(state["last_event_time_zone"], "KST")

    def test_session_rollover_resets_direction_state_to_new_ema_baseline(self):
        old = {
            "session_date": "20261110",
            "direction": "BEARISH",
            "last_event_time_key": "202611101500",
            "last_bos_event_key": "old-choch",
        }
        state = update_final_direction_event_state(
            old,
            session_date="20261111",
            initial_direction="BULLISH",
            ema_direction="BULLISH",
            ema_direction_changed=False,
            ema_bar_key="202611110900",
            bos_direction="NEUTRAL",
            bos_event_type="NONE",
            bos_new_event=False,
            bos_event_key="",
            bos_bar_key="",
        )
        self.assertEqual(state["direction"], "BULLISH")
        self.assertEqual(state["last_bos_event_key"], "")


class TestEma520GapFilter(unittest.TestCase):
    def test_gap_below_minimum_is_blocked(self):
        self.assertFalse(is_ema520_gap_actionable(0.0499, 0.05))
        self.assertFalse(is_ema520_gap_actionable(-0.0499, 0.05))

    def test_gap_at_or_above_minimum_is_allowed(self):
        self.assertTrue(is_ema520_gap_actionable(0.05, 0.05))
        self.assertTrue(is_ema520_gap_actionable(-0.06, 0.05))


    def test_fast_one_bar_reversal_requires_stronger_gap(self):
        self.assertTrue(is_ema520_gap_actionable(0.05, 0.05))
        self.assertFalse(is_ema520_gap_actionable(0.05, 0.08))
        self.assertFalse(is_ema520_gap_actionable(0.0799, 0.08))
        self.assertTrue(is_ema520_gap_actionable(0.08, 0.08))

    def test_default_minimum_gap_is_five_basis_points(self):
        self.assertFalse(is_ema520_gap_actionable(0.0499))
        self.assertTrue(is_ema520_gap_actionable(0.05))

    def test_invalid_gap_is_blocked(self):
        self.assertFalse(is_ema520_gap_actionable("bad", 0.05))


class TestEmaWhipsawGuard(unittest.TestCase):
    def _flip(self, state, previous, direction, bar_key, *, session_date="20261110", **kwargs):
        return update_ema_whipsaw_state(
            state, session_date, previous, direction, True, bar_key, 10, **kwargs
        )

    def _round_trip(self, state, start_minute, **kwargs):
        minute = int(start_minute)
        first_key = f"2026111009{minute:02d}"
        second_key = f"2026111009{minute + 1:02d}"
        state = self._flip(state, "BULLISH", "BEARISH", first_key, **kwargs)
        return self._flip(state, "BEARISH", "BULLISH", second_key, **kwargs)

    def _round_trip_at(self, state, first_key, second_key, *, session_date="20261110", **kwargs):
        state = self._flip(
            state, "BULLISH", "BEARISH", first_key,
            session_date=session_date, **kwargs,
        )
        return self._flip(
            state, "BEARISH", "BULLISH", second_key,
            session_date=session_date, **kwargs,
        )

    def test_default_daily_whipsaw_limit_is_six(self):
        state = self._round_trip({}, 0)
        self.assertEqual(state["daily_whipsaw_count"], 1)
        self.assertEqual(state["daily_whipsaw_limit"], 6)
        self.assertFalse(state["shutdown"])

    def test_one_quick_round_trip_starts_first_stage_ten_minute_wait(self):
        state = self._round_trip({}, 0, max_daily_trades=6)
        self.assertTrue(state["quick_recovery_seen"])
        self.assertEqual(state["flip_count_10m"], 2)
        self.assertEqual(state["whipsaw_count_10m"], 1)
        self.assertEqual(state["daily_whipsaw_count"], 1)
        self.assertEqual(state["cooldown_stage"], 1)
        self.assertEqual(state["cooldown_duration_minutes"], 10)
        self.assertGreater(state["cooldown_until_ts"], 0)
        self.assertFalse(state["shutdown"])

    def test_first_and_second_consecutive_round_trips_both_wait_ten_minutes(self):
        state = self._round_trip({}, 0, max_daily_trades=6)
        state = self._flip(state, "BULLISH", "BEARISH", "202611100902", max_daily_trades=6)
        state = self._flip(state, "BEARISH", "BULLISH", "202611100903", max_daily_trades=6)
        self.assertEqual(state["whipsaw_count_10m"], 2)
        self.assertEqual(state["daily_whipsaw_count"], 2)
        self.assertEqual(state["cooldown_stage"], 2)
        self.assertEqual(state["cooldown_duration_minutes"], 10)
        self.assertFalse(state["shutdown"])

    def test_third_and_fourth_consecutive_round_trips_escalate_exponentially(self):
        state = self._round_trip({}, 0, max_daily_trades=6)
        state = self._flip(state, "BULLISH", "BEARISH", "202611100902", max_daily_trades=6)
        state = self._flip(state, "BEARISH", "BULLISH", "202611100903", max_daily_trades=6)
        state = self._flip(state, "BULLISH", "BEARISH", "202611100904", max_daily_trades=6)
        state = self._flip(state, "BEARISH", "BULLISH", "202611100905", max_daily_trades=6)
        self.assertEqual(state["cooldown_stage"], 3)
        self.assertEqual(state["cooldown_duration_minutes"], 20)

        state = self._flip(state, "BULLISH", "BEARISH", "202611100906", max_daily_trades=6)
        state = self._flip(state, "BEARISH", "BULLISH", "202611100907", max_daily_trades=6)
        self.assertEqual(state["cooldown_stage"], 4)
        self.assertEqual(state["cooldown_duration_minutes"], 40)

    def test_gap_longer_than_recovery_window_resets_only_consecutive_stage(self):
        state = self._round_trip({}, 0, max_daily_trades=6)
        state = self._flip(state, "BULLISH", "BEARISH", "202611100912", max_daily_trades=6)
        state = self._flip(state, "BEARISH", "BULLISH", "202611100913", max_daily_trades=6)
        self.assertEqual(state["whipsaw_count_10m"], 1)
        self.assertEqual(state["daily_whipsaw_count"], 2)
        self.assertEqual(state["cooldown_stage"], 1)
        self.assertEqual(state["cooldown_duration_minutes"], 10)

    def test_max_daily_trades_caps_stage_and_also_shuts_down_at_same_daily_count(self):
        state = self._round_trip({}, 0, max_daily_trades=4)
        for minute in (2, 4, 6):
            state = self._flip(
                state, "BULLISH", "BEARISH",
                f"2026111009{minute:02d}", max_daily_trades=4,
            )
            state = self._flip(
                state, "BEARISH", "BULLISH",
                f"2026111009{minute + 1:02d}", max_daily_trades=4,
            )
        self.assertEqual(state["cooldown_stage"], 4)
        self.assertEqual(state["cooldown_duration_minutes"], 40)
        self.assertEqual(state["daily_whipsaw_count"], 4)
        self.assertTrue(state["shutdown"])
        self.assertEqual(state["shutdown_reason"], "DAILY_WHIPSAW_LIMIT:4/4")

        state = self._flip(state, "BULLISH", "BEARISH", "202611100908", max_daily_trades=4)
        state = self._flip(state, "BEARISH", "BULLISH", "202611100909", max_daily_trades=4)
        self.assertEqual(state["cooldown_stage"], 4)
        self.assertEqual(state["cooldown_duration_minutes"], 40)
        self.assertEqual(state["daily_whipsaw_count"], 5)
        self.assertTrue(state["shutdown"])

    def test_stable_market_clears_recent_window_but_not_daily_count(self):
        state = self._round_trip({}, 0, max_daily_trades=6)
        state = self._flip(state, "BULLISH", "BEARISH", "202611100902", max_daily_trades=6)
        state = self._flip(state, "BEARISH", "BULLISH", "202611100903", max_daily_trades=6)
        self.assertEqual(state["daily_whipsaw_count"], 2)
        self.assertEqual(state["cooldown_stage"], 2)

        state = update_ema_whipsaw_state(
            state, "20261110", "BULLISH", "BULLISH", False,
            "202611100914", 10, max_daily_trades=6,
        )
        self.assertEqual(state["consecutive_whipsaw_cycles"], 0)
        self.assertEqual(state["flip_count_10m"], 0)
        self.assertEqual(state["whipsaw_count_10m"], 0)
        self.assertFalse(state["quick_recovery_seen"])
        self.assertEqual(state["daily_whipsaw_count"], 2)
        self.assertFalse(state["shutdown"])

        state = self._round_trip(state, 15, max_daily_trades=6)
        self.assertEqual(state["cooldown_stage"], 1)
        self.assertEqual(state["cooldown_duration_minutes"], 10)
        self.assertEqual(state["daily_whipsaw_count"], 3)

    def test_six_whipsaws_across_separate_stable_periods_shutdown_for_the_day(self):
        state = {}
        cycles = [
            ("202611100900", "202611100901"),
            ("202611100915", "202611100916"),
            ("202611100930", "202611100931"),
            ("202611100945", "202611100946"),
            ("202611101000", "202611101001"),
            ("202611101015", "202611101016"),
        ]
        for expected_count, (first_key, second_key) in enumerate(cycles, start=1):
            state = self._round_trip_at(
                state, first_key, second_key, max_daily_trades=6
            )
            self.assertEqual(state["daily_whipsaw_count"], expected_count)
            if expected_count < 6:
                self.assertFalse(state["shutdown"])
        self.assertTrue(state["shutdown"])
        self.assertEqual(state["shutdown_reason"], "DAILY_WHIPSAW_LIMIT:6/6")
        self.assertEqual(state["cooldown_stage"], 1)

        # A stable completed bar cannot clear today's latched shutdown.
        state = update_ema_whipsaw_state(
            state, "20261110", "BULLISH", "BULLISH", False,
            "202611101030", 10, max_daily_trades=6,
        )
        self.assertTrue(state["shutdown"])
        self.assertEqual(state["daily_whipsaw_count"], 6)

    def test_an_unpaired_flip_expiring_before_the_return_does_not_count(self):
        state = self._flip({}, "BULLISH", "BEARISH", "202611100900", max_daily_trades=6)
        state = self._flip(state, "BEARISH", "BULLISH", "202611100911", max_daily_trades=6)
        self.assertEqual(state["flip_count_10m"], 1)
        self.assertEqual(state["whipsaw_count_10m"], 0)
        self.assertEqual(state["daily_whipsaw_count"], 0)
        self.assertEqual(state["cooldown_stage"], 0)
        self.assertFalse(state["quick_recovery_seen"])

    def test_new_york_whipsaw_window_uses_kst_across_midnight(self):
        state = update_ema_whipsaw_state(
            {}, "20261113", "BULLISH", "BEARISH", True, "202611131059", 10,
            source_timezone="America/New_York", max_daily_trades=6,
        )
        state = update_ema_whipsaw_state(
            state, "20261113", "BEARISH", "BULLISH", True, "202611131105", 10,
            source_timezone="America/New_York", max_daily_trades=6,
        )
        self.assertTrue(state["quick_recovery_seen"])
        self.assertEqual(state["daily_whipsaw_count"], 1)
        self.assertEqual(state["recovery_elapsed_minutes"], 6)
        self.assertEqual(state["recent_flip_events"][0]["time_key_kst"], "202611140059")
        self.assertEqual(state["recent_flip_events"][1]["time_key_kst"], "202611140105")
        self.assertEqual(state["cooldown_duration_minutes"], 10)

    def test_session_rollover_clears_daily_shutdown_and_counter(self):
        state = {
            "session_date": "20261110",
            "recent_flip_events": [{"bar_key": "202611100900", "from": "BULLISH", "to": "BEARISH"}],
            "recent_whipsaw_cycles": [],
            "pending_flip_time_key_kst": "",
            "daily_whipsaw_count": 6,
            "daily_whipsaw_limit": 6,
            "shutdown": True,
        }
        reset = update_ema_whipsaw_state(
            state, "20261111", "BEARISH", "BULLISH", False, "202611110900", 10
        )
        self.assertFalse(reset["shutdown"])
        self.assertEqual(reset["daily_whipsaw_count"], 0)
        self.assertEqual(reset["daily_whipsaw_limit"], 6)
        self.assertEqual(reset["recent_flip_events"], [])
        self.assertEqual(reset["cooldown_stage"], 0)
        self.assertEqual(reset["cooldown_until_ts"], 0.0)

    def test_duplicate_bar_is_not_counted_twice(self):
        state = self._round_trip({}, 0, max_daily_trades=6)
        replay = self._flip(
            state, "BULLISH", "BEARISH", "202611100901", max_daily_trades=6
        )
        self.assertEqual(replay["daily_whipsaw_count"], 1)
        self.assertEqual(replay["whipsaw_count_10m"], 1)

class TestBullishDeadCrossWatch(unittest.TestCase):
    def _start(self, **overrides):
        values = {
            "state": {"direction": "BULLISH"},
            "bar_key": "202611130900",
            "new_bar": True,
            "dead_cross": True,
            "golden_cross": False,
            "previous_direction": "BULLISH",
            "direction": "BULLISH",
            "ema20_trend_direction": "BULLISH",
            "ema20_trend_slope_pct": 0.42,
            "ema20_short_slope_pct": -0.08,
            "gap_pct": -0.12,
            "bos_status": "CONFIRMED",
            "bos_direction": "BULLISH",
            "bos_structure_bias": "BULLISH",
            "enabled": True,
            "window_bars": 5,
        }
        values.update(overrides)
        state = values.pop("state")
        return state, update_bullish_dead_cross_watch(state, **values)

    def _step(self, state, bar_key, **overrides):
        values = {
            "bar_key": bar_key,
            "new_bar": True,
            "dead_cross": False,
            "golden_cross": False,
            "previous_direction": "BULLISH",
            "direction": "BULLISH",
            "ema20_trend_direction": "BULLISH",
            "ema20_trend_slope_pct": 0.40,
            "ema20_short_slope_pct": 0.02,
            "gap_pct": -0.08,
            "bos_status": "CONFIRMED",
            "bos_direction": "BULLISH",
            "bos_structure_bias": "BULLISH",
            "enabled": True,
            "window_bars": 5,
        }
        values.update(overrides)
        return update_bullish_dead_cross_watch(state, **values)

    def test_starts_only_when_bullish_ema20_and_5m_structure_are_confirmed(self):
        state, result = self._start()
        self.assertTrue(result["active"])
        self.assertEqual(result["event"], "STARTED")
        self.assertEqual(result["age_bars"], 0)
        self.assertEqual(state["direction"], "BULLISH")

        _, no_bos = self._start(bos_status="WAIT")
        _, no_long_trend = self._start(ema20_trend_direction="BEARISH")
        _, no_prior_bull = self._start(previous_direction="BEARISH")
        self.assertFalse(no_bos["active"])
        self.assertFalse(no_long_trend["active"])
        self.assertFalse(no_prior_bull["active"])

    def test_counts_distinct_completed_bars_and_tracks_gap_recovery(self):
        state, _ = self._start()
        progress = self._step(state, "202611130901", gap_pct=-0.08)
        self.assertEqual(progress["age_bars"], 1)
        self.assertEqual(progress["gap_trend"], "RECOVERING")
        self.assertAlmostEqual(progress["gap_change_pct"], 0.04)

        duplicate = self._step(state, "202611130901", gap_pct=-0.06)
        self.assertEqual(duplicate["age_bars"], 1)
        self.assertEqual(duplicate["event"], "")

        progress_2 = self._step(state, "202611130902", gap_pct=-0.10)
        self.assertEqual(progress_2["age_bars"], 2)
        self.assertEqual(progress_2["gap_trend"], "WIDENING")

    def test_golden_cross_ends_watch_and_is_recorded(self):
        state, _ = self._start()
        result = self._step(
            state, "202611130901", golden_cross=True, gap_pct=0.03
        )
        self.assertFalse(result["active"])
        self.assertEqual(result["status"], "GOLDEN_CROSS_RETURNED")
        self.assertEqual(result["event"], "GOLDEN_CROSS_RETURNED")
        self.assertEqual(result["age_bars"], 1)

    def test_watch_expires_after_five_completed_bars_without_golden_cross(self):
        state, _ = self._start()
        result = None
        for minute in range(1, 6):
            result = self._step(
                state, f"2026111309{minute:02d}",
                gap_pct=-0.12 - (minute * 0.01),
            )
        self.assertFalse(result["active"])
        self.assertEqual(result["age_bars"], 5)
        self.assertEqual(result["status"], "EXPIRED")
        self.assertEqual(result["event"], "NO_GOLDEN_WITHIN_WINDOW")

    def test_confirmed_bearish_direction_ends_observer_without_overriding_it(self):
        state, _ = self._start()
        result = self._step(
            state, "202611130901", direction="BEARISH"
        )
        self.assertEqual(result["status"], "BEARISH_CONFIRMED")
        self.assertEqual(result["event"], "BEARISH_DIRECTION_CONFIRMED")
        self.assertEqual(state["direction"], "BULLISH")

    def test_confirmed_bearish_five_minute_structure_ends_observer(self):
        state, _ = self._start()
        result = self._step(
            state, "202611130901",
            bos_direction="BEARISH",
            bos_structure_bias="BEARISH",
        )
        self.assertEqual(result["event"], "BOS_TURNED_BEARISH")
        self.assertFalse(result["active"])


class TestTradeAlertPreviousDirection(unittest.TestCase):
    def test_new_ema_transition_uses_actual_pre_cross_direction(self):
        result = resolve_trade_alert_previous_direction(
            "BEARISH",
            {
                "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "EMA520_CROSS",
                "EMA520_DIRECTION_CHANGED": True,
                "EMA520_PREVIOUS_DIRECTION": "BULLISH",
            },
            "BEARISH",
        )
        self.assertEqual(result, "BULLISH")


    def test_new_swing_structure_transition_uses_actual_pre_change_direction(self):
        result = resolve_trade_alert_previous_direction(
            "BULLISH",
            {
                "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "SWING20_STRUCTURE_20",
                "EMA520_ACTIONABLE_DIRECTION_CHANGED": True,
                "EMA520_PREVIOUS_DIRECTION": "BULLISH",
            },
            "BEARISH",
        )
        self.assertEqual(result, "BULLISH")

    def test_persisted_ema_source_without_fresh_change_keeps_previous_final(self):
        result = resolve_trade_alert_previous_direction(
            "BULLISH",
            {
                "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "EMA520_CROSS",
                "EMA520_DIRECTION_CHANGED": False,
                "EMA520_PREVIOUS_DIRECTION": "BEARISH",
            },
            "BEARISH",
        )
        self.assertEqual(result, "BULLISH")

    def test_structural_event_keeps_previous_final_direction(self):
        result = resolve_trade_alert_previous_direction(
            "BULLISH",
            {
                "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "BOS_CHOCH",
                "EMA520_DIRECTION_CHANGED": True,
                "EMA520_PREVIOUS_DIRECTION": "BEARISH",
            },
            "BEARISH",
        )
        self.assertEqual(result, "BULLISH")

    def test_invalid_ema_previous_direction_falls_back_to_previous_final(self):
        result = resolve_trade_alert_previous_direction(
            "BULLISH",
            {
                "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "EMA520_CROSS",
                "EMA520_DIRECTION_CHANGED": True,
                "EMA520_PREVIOUS_DIRECTION": "UNKNOWN",
            },
            "BEARISH",
        )
        self.assertEqual(result, "BULLISH")




class TestBosChoChPriorityLatch(unittest.TestCase):
    def _step(self, state, *, ema_direction, ema_changed, ema_bar_key,
              bos_direction, bos_type, bos_new, bos_key, bos_bar_key):
        return update_final_direction_event_state(
            state,
            session_date="20261125",
            initial_direction="BULLISH",
            ema_direction=ema_direction,
            ema_direction_changed=ema_changed,
            ema_bar_key=ema_bar_key,
            bos_direction=bos_direction,
            bos_event_type=bos_type,
            bos_new_event=bos_new,
            bos_event_key=bos_key,
            bos_bar_key=bos_bar_key,
            allow_structural_direction=True,
            direction_event_source="SESSION_EMA",
        )

    def test_previous_market_date_bos_event_cannot_override_today_direction(self):
        state = update_final_direction_event_state(
            {},
            session_date="20261127",
            initial_direction="BEARISH",
            ema_direction="BEARISH",
            ema_direction_changed=False,
            ema_bar_key="202611270915",
            bos_direction="BULLISH",
            bos_event_type="BOS",
            bos_new_event=True,
            bos_event_key="USA:202611251840:202611251825:202611251855",
            bos_bar_key="202611251855",
            source_timezone="America/New_York",
            allow_structural_direction=True,
        )
        self.assertEqual(state["direction"], "BEARISH")
        self.assertEqual(state["direction_source"], "EMA_BASELINE")
        self.assertFalse(state["bos_event_applied"])
        self.assertTrue(state["stale_bos_event_ignored"])
        self.assertEqual(
            state["stale_bos_event_session_date"], "20261127"
        )

    def test_bullish_bos_overrides_a_later_bearish_ema_event(self):
        state = self._step(
            {}, ema_direction="BEARISH", ema_changed=True,
            ema_bar_key="202611250910", bos_direction="BULLISH",
            bos_type="BOS", bos_new=True, bos_key="bos-bull-0905",
            bos_bar_key="202611250905",
        )
        self.assertEqual(state["direction"], "BULLISH")
        self.assertEqual(state["direction_source"], "BOS_CHOCH")
        self.assertEqual(state["applied_event_source"], "BOS_CHOCH")

    def test_ema_cannot_flip_direction_while_bos_latch_is_active(self):
        state = self._step(
            {}, ema_direction="BULLISH", ema_changed=False,
            ema_bar_key="202611250905", bos_direction="BULLISH",
            bos_type="BOS", bos_new=True, bos_key="bos-bull-0905",
            bos_bar_key="202611250905",
        )
        held = self._step(
            state, ema_direction="BEARISH", ema_changed=True,
            ema_bar_key="202611250915", bos_direction="BULLISH",
            bos_type="NONE", bos_new=False, bos_key="bos-bull-0905",
            bos_bar_key="202611250910",
        )
        self.assertEqual(held["direction"], "BULLISH")
        self.assertEqual(held["direction_source"], "BOS_CHOCH")
        self.assertEqual(held["applied_event_source"], "")

    def test_only_a_new_opposite_choch_can_release_the_bos_latch(self):
        state = self._step(
            {}, ema_direction="BEARISH", ema_changed=True,
            ema_bar_key="202611250910", bos_direction="BULLISH",
            bos_type="BOS", bos_new=True, bos_key="bos-bull-0905",
            bos_bar_key="202611250905",
        )
        flipped = self._step(
            state, ema_direction="BULLISH", ema_changed=False,
            ema_bar_key="202611250915", bos_direction="BEARISH",
            bos_type="CHOCH", bos_new=True, bos_key="choch-bear-0915",
            bos_bar_key="202611250915",
        )
        self.assertEqual(flipped["direction"], "BEARISH")
        self.assertEqual(flipped["direction_source"], "BOS_CHOCH")
        self.assertEqual(flipped["applied_event_source"], "BOS_CHOCH")


if __name__ == "__main__":
    unittest.main()



class TestOneMinutePrimaryFiveMinuteBackup(unittest.TestCase):
    def test_opposite_one_minute_signal_is_held_by_existing_five_minute_bos(self):
        result = apply_5m_direction_backup(
            "BEARISH", "BULLISH", "BULLISH", backup_ready=True
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["blocked"])
        self.assertEqual(result["reason"], "WAITING_FOR_5M_BOS_CONFIRMATION")

    def test_five_minute_bos_confirmation_releases_one_minute_reversal(self):
        result = apply_5m_direction_backup(
            "BEARISH", "BULLISH", "BEARISH", backup_ready=True
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["blocked"])

    def test_missing_or_neutral_five_minute_context_never_vetoes_primary_signal(self):
        missing = apply_5m_direction_backup(
            "BEARISH", "BULLISH", "BULLISH", backup_ready=False
        )
        neutral = apply_5m_direction_backup(
            "BEARISH", "BULLISH", "NEUTRAL", backup_ready=True
        )
        self.assertEqual(missing["direction"], "BEARISH")
        self.assertEqual(neutral["direction"], "BEARISH")
        self.assertFalse(missing["blocked"])
        self.assertFalse(neutral["blocked"])

    def test_initial_direction_and_same_direction_signal_use_one_minute_primary(self):
        initial = apply_5m_direction_backup(
            "BULLISH", "NEUTRAL", "BEARISH", backup_ready=True
        )
        same = apply_5m_direction_backup(
            "BULLISH", "BULLISH", "BEARISH", backup_ready=True
        )
        self.assertEqual(initial["direction"], "BULLISH")
        self.assertEqual(same["direction"], "BULLISH")
        self.assertFalse(initial["blocked"])
        self.assertFalse(same["blocked"])
