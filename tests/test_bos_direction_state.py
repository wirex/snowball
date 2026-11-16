import unittest

from bos_direction_state import (
    apply_bos_final_direction,
    completed_5m_bar_close_key,
    evaluate_bos_secondary_entry_filter,
    evaluate_bos_structure,
    evaluate_three_vote_swing_direction,
    is_5m_bar_close_after_minute,
    is_minute_key_after,
    minute_key_to_kst,
    minute_key_elapsed_minutes,
    is_bos_entry_allowed,
    is_bos_entry_trigger,
    evaluate_price_action_shock,
    resolve_effective_bos_direction,
)


class TestBosDirectionAuthority(unittest.TestCase):
    def test_5m_bar_close_key_accounts_for_all_five_minutes(self):
        self.assertEqual(
            completed_5m_bar_close_key("202611090255"),
            "202611090259",
        )

    def test_5m_bar_completed_before_price_shock_cannot_override_it(self):
        # 16:55-16:59 5m candle is older than the 17:01 shock confirmation.
        self.assertFalse(
            is_5m_bar_close_after_minute("202611090255", "202611090301")
        )
        self.assertEqual(
            resolve_effective_bos_direction(
                "BEARISH", "202611090255", "BULLISH", "202611090301"
            ),
            "BULLISH",
        )

    def test_later_5m_bar_alone_does_not_release_price_shock_override(self):
        # A newer 5m candle must still prove a fresh close crossing before the caller clears the 1m override.
        self.assertTrue(
            is_5m_bar_close_after_minute("202611090300", "202611090301")
        )
        self.assertEqual(
            resolve_effective_bos_direction(
                "BEARISH", "202611090300", "BULLISH", "202611090301"
            ),
            "BULLISH",
        )
        self.assertEqual(
            resolve_effective_bos_direction(
                "BEARISH", "202611090300", "NEUTRAL", "202611090301"
            ),
            "BEARISH",
        )

    def test_new_york_bar_keys_are_converted_to_kst_before_event_order_comparison(self):
        # NY 10:30 on Nov 13 is KST 00:30 on Nov 14 (standard time).
        self.assertTrue(
            is_5m_bar_close_after_minute(
                "202611131030",
                "202611131033",
                source_timezone="America/New_York",
            )
        )
        self.assertTrue(
            is_minute_key_after(
                "202611131035",
                "202611131034",
                source_timezone="America/New_York",
            )
        )
        self.assertFalse(
            is_minute_key_after(
                "202611131034",
                "202611131035",
                source_timezone="America/New_York",
            )
        )

    def test_minute_key_conversion_and_elapsed_minutes_return_kst_wall_time(self):
        stamp = minute_key_to_kst(
            "202611131030",
            source_timezone="America/New_York",
        )
        self.assertEqual(stamp.strftime("%Y-%m-%d %H:%M"), "2026-11-14 00:30")
        self.assertEqual(stamp.tzinfo.key, "Asia/Seoul")
        self.assertEqual(
            minute_key_elapsed_minutes(
                "202611131059",
                "202611131105",
                source_timezone="America/New_York",
            ),
            6,
        )

    def test_price_shock_accepts_new_york_source_bar_keys_with_kst_time_math(self):
        result = evaluate_price_action_shock(
            self._shock_bars(),
            prior_direction="BEARISH",
            min_1m_pct=0.80,
            min_3m_pct=0.90,
            min_relative_volume=1.20,
            source_timezone="America/New_York",
        )
        self.assertTrue(result["confirmed"])
        self.assertEqual(result["trigger_bar_key"], "202611091005")
        self.assertEqual(result["confirm_bar_key"], "202611091006")

    def test_ordered_lower_high_then_support_break_confirms_bearish(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=104.2,
            latest_close=103.8,
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["event"], "BEARISH_BOS")
        self.assertEqual(result["break_level"], 104.0)

    def test_ordered_higher_low_then_resistance_break_confirms_bullish(self):
        result = evaluate_bos_structure(
            pivots_high=[(3, 101.0), (7, 103.0)],
            pivots_low=[(1, 95.0), (5, 97.0)],
            previous_close=100.8,
            latest_close=101.2,
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["event"], "BULLISH_BOS")
        self.assertEqual(result["break_level"], 101.0)

    def test_bearish_break_requires_lower_high_and_lower_low(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 105.0)],
            previous_close=104.2,
            latest_close=103.8,
            prior_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "NEUTRAL")

    def test_lower_high_reclaim_is_choch_not_a_bullish_bos_entry(self):
        result = evaluate_bos_structure(
            pivots_high=[(3, 101.0), (7, 100.0)],
            pivots_low=[(1, 95.0), (5, 97.0)],
            previous_close=100.8,
            latest_close=101.2,
            prior_direction="BULLISH",
        )
        # The reclaim may be a CHoCH risk/exit event, but without HH+HL it is not a bullish BOS.
        self.assertEqual(result["direction"], "NEUTRAL")

    def test_lower_high_without_intervening_support_does_not_confirm(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(0, 104.0), (7, 102.0)],
            previous_close=104.2,
            latest_close=103.8,
        )
        self.assertEqual(result["direction"], "NEUTRAL")

    def test_higher_low_without_intervening_resistance_does_not_confirm(self):
        result = evaluate_bos_structure(
            pivots_high=[(0, 101.0), (7, 103.0)],
            pivots_low=[(1, 95.0), (5, 97.0)],
            previous_close=100.8,
            latest_close=101.2,
        )
        self.assertEqual(result["direction"], "NEUTRAL")

    def test_break_buffer_requires_close_beyond_buffered_level(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=104.2,
            latest_close=104.01,
            buffer_pct=0.05,
        )
        self.assertEqual(result["direction"], "NEUTRAL")

    def test_final_direction_comes_from_bos_not_quant_candidate(self):
        result = apply_bos_final_direction({
            "TREND_DIRECTION": "BULLISH",
            "FINAL_SIGNAL_DIRECTION": "BULLISH",
            "SWING_BOS_5M_DIRECTION": "BEARISH",
            "SWING_BOS_5M_STATUS": "CONFIRMED",
        })
        self.assertEqual(result["TREND_DIRECTION"], "BEARISH")
        self.assertEqual(result["FINAL_SIGNAL_DIRECTION"], "BEARISH")
        self.assertEqual(result["EMA520_CANDIDATE_DIRECTION"], "BULLISH")
        self.assertEqual(result["BOS_DIRECTION_AUTHORITY"], "SWING_BOS_5M")

    def test_missing_bos_does_not_fall_back_to_quant_when_enabled(self):
        result = apply_bos_final_direction({
            "TREND_DIRECTION": "BULLISH",
            "SWING_BOS_5M_DIRECTION": "NEUTRAL",
            "SWING_BOS_5M_STATUS": "WAIT",
        })
        self.assertEqual(result["TREND_DIRECTION"], "NEUTRAL")
        self.assertEqual(result["BOS_FINAL_DIRECTION"], "NEUTRAL")

    def test_bearish_structure_bias_blocks_ema_bullish_candidate_before_bos_break(self):
        result = apply_bos_final_direction({
            "TREND_DIRECTION": "BULLISH",
            "EMA520_CANDIDATE_DIRECTION": "BULLISH",
            "SWING_BOS_5M_DIRECTION": "NEUTRAL",
            "SWING_BOS_5M_STRUCTURE_BIAS": "BEARISH",
            "SWING_BOS_5M_STATUS": "WATCH",
        })
        self.assertEqual(result["TREND_DIRECTION"], "BEARISH")
        self.assertEqual(result["FINAL_SIGNAL_DIRECTION"], "BEARISH")
        self.assertEqual(result["EMA520_CANDIDATE_DIRECTION"], "BULLISH")
        self.assertEqual(result["BOS_DIRECTION_AUTHORITY"], "SWING_BOS_5M_STRUCTURE")
        self.assertFalse(result["BOS_ENTRY_ALLOWED"])

    def test_stale_bos_data_keeps_direction_but_blocks_new_entries(self):
        result = apply_bos_final_direction({
            "TREND_DIRECTION": "BEARISH",
            "EMA520_CANDIDATE_DIRECTION": "BEARISH",
            "SWING_BOS_5M_DIRECTION": "BULLISH",
            "SWING_BOS_5M_STATUS": "DATA_WAIT",
        })
        self.assertEqual(result["TREND_DIRECTION"], "BULLISH")
        self.assertFalse(result["BOS_ENTRY_ALLOWED"])

    def test_rollback_flag_keeps_quant_candidate(self):
        result = apply_bos_final_direction({
            "TREND_DIRECTION": "BULLISH",
            "SWING_BOS_5M_DIRECTION": "BEARISH",
            "SWING_BOS_5M_STATUS": "CONFIRMED",
        }, enabled=False)
        self.assertEqual(result["TREND_DIRECTION"], "BULLISH")
        self.assertEqual(result["BOS_DIRECTION_AUTHORITY"], "EMA520_QUANT_ROLLBACK")

    def test_entry_only_on_matching_confirmed_or_active_bos(self):
        self.assertTrue(is_bos_entry_allowed("CONFIRMED", "BULLISH", "BULLISH"))
        self.assertTrue(is_bos_entry_allowed("ACTIVE", "BEARISH", "BEARISH"))
        self.assertFalse(is_bos_entry_allowed("HOLD", "BULLISH", "BULLISH"))
        self.assertFalse(is_bos_entry_allowed("WATCH", "BULLISH", "BULLISH"))
        self.assertFalse(is_bos_entry_allowed("ACTIVE", "BEARISH", "BULLISH"))


    def test_fresh_bos_event_is_required_to_trigger_an_entry(self):
        self.assertTrue(is_bos_entry_trigger("CONFIRMED", "BULLISH", "BULLISH", True))
        self.assertFalse(is_bos_entry_trigger("CONFIRMED", "BULLISH", "BULLISH", False))
        self.assertFalse(is_bos_entry_trigger("CONFIRMED", "BEARISH", "BULLISH", True))
        self.assertFalse(is_bos_entry_trigger("WATCH", "BULLISH", "BULLISH", True))

    def test_kor_secondary_filter_scores_in_the_bos_direction(self):
        result = evaluate_bos_secondary_entry_filter(
            "BULLISH",
            close=102.0,
            ema20=101.0,
            ema50=100.0,
            rsi2=58.0,
            rsi2_previous=52.0,
            minimum_score=2,
        )
        self.assertTrue(result["allowed"])
        self.assertEqual(result["score"], 3)

        bearish = evaluate_bos_secondary_entry_filter(
            "BEARISH",
            close=99.0,
            ema20=100.0,
            ema50=101.0,
            rsi2=42.0,
            rsi2_previous=48.0,
            minimum_score=2,
        )
        self.assertTrue(bearish["allowed"])
        self.assertEqual(bearish["score"], 3)

    def test_kor_secondary_filter_blocks_when_fewer_than_two_checks_align(self):
        result = evaluate_bos_secondary_entry_filter(
            "BULLISH",
            close=99.0,
            ema20=101.0,
            ema50=100.0,
            rsi2=45.0,
            rsi2_previous=48.0,
            minimum_score=2,
        )
        self.assertFalse(result["allowed"])
        self.assertEqual(result["score"], 1)


    def test_bearish_trend_flips_on_completed_close_reclaiming_last_lower_high(self):
        # The last LH and the preceding high are before the two post-drop lows.
        # There is no pivot-high between the lows, so the legacy HL+intermediate-
        # resistance rule cannot fire even though price has reclaimed the LH.
        result = evaluate_bos_structure(
            pivots_high=[(1, 46.4298), (3, 46.3800)],
            pivots_low=[(2, 46.0700), (4, 42.1400), (6, 42.3400)],
            previous_close=46.2000,
            latest_close=46.6900,
            buffer_pct=0.10,
            prior_direction="BEARISH",
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["event"], "BULLISH_CHOCH")
        self.assertEqual(result["event_type"], "CHOCH")
        self.assertAlmostEqual(result["break_level"], 46.3800)
        self.assertIn("완료 5분봉 종가", result["reason"])

    def test_lower_high_wick_or_unconfirmed_close_does_not_release_bearish_direction(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 46.4298), (3, 46.3800)],
            pivots_low=[(2, 46.0700), (4, 42.1400), (6, 42.3400)],
            previous_close=46.2000,
            latest_close=46.4000,
            buffer_pct=0.10,
            prior_direction="BEARISH",
        )
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["event"], "NONE")

    def test_reclaimed_lower_high_does_not_repeat_when_bullish_is_already_active(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 46.4298), (3, 46.3800)],
            pivots_low=[(2, 46.0700), (4, 42.1400), (6, 42.3400)],
            previous_close=46.6900,
            latest_close=46.7500,
            buffer_pct=0.10,
            prior_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["event"], "NONE")


    @staticmethod
    def _shock_bars(event_close=101.0, event_volume=130.0, follow_close=100.8):
        bars = []
        for minute in range(5):
            bars.append({
                "minute_key": f"2026110910{minute:02d}",
                "high": 100.20, "low": 99.80,
                "close": 100.00, "volume": 100.0,
            })
        bars.append({
            "minute_key": "202611091005",
            "high": event_close + 0.05, "low": 99.95,
            "close": event_close, "volume": event_volume,
        })
        bars.append({
            "minute_key": "202611091006",
            "high": max(event_close, follow_close) + 0.03,
            "low": min(event_close, follow_close) - 0.03,
            "close": follow_close, "volume": 120.0,
        })
        return bars

    def test_price_shock_flips_direction_after_next_completed_minute_holds_breakout(self):
        result = evaluate_price_action_shock(
            self._shock_bars(), prior_direction="BEARISH",
            min_1m_pct=0.80, min_3m_pct=0.90,
            min_relative_volume=1.20,
        )
        self.assertTrue(result["confirmed"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["confirmation"], "NEXT_COMPLETED_1M")
        self.assertEqual(result["trigger_bar_key"], "202611091005")
        self.assertEqual(result["confirm_bar_key"], "202611091006")

    def test_exceptional_high_volume_price_shock_confirms_on_its_completed_bar(self):
        # The latest row is the just-completed exceptional shock candle;
        # the next minute has not arrived yet, so immediate confirmation is expected.
        bars = self._shock_bars(event_close=102.0, event_volume=300.0, follow_close=101.8)[:-1]
        result = evaluate_price_action_shock(
            bars, prior_direction="BEARISH",
            min_1m_pct=0.80, min_3m_pct=0.90,
            strong_1m_pct=1.50, strong_3m_pct=1.50,
            min_relative_volume=1.20, strong_relative_volume=2.00,
        )
        self.assertTrue(result["confirmed"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["confirmation"], "IMMEDIATE")

    def test_price_shock_without_local_range_break_is_rejected(self):
        bars = self._shock_bars(event_close=100.10, event_volume=300.0, follow_close=100.05)
        result = evaluate_price_action_shock(
            bars, prior_direction="BEARISH",
            min_1m_pct=0.05, min_3m_pct=0.05, min_relative_volume=0.0,
        )
        self.assertFalse(result["confirmed"])

    def test_price_shock_is_rejected_when_next_completed_close_loses_breakout(self):
        bars = self._shock_bars(event_close=101.0, event_volume=130.0, follow_close=100.10)
        result = evaluate_price_action_shock(
            bars, prior_direction="BEARISH",
            min_1m_pct=0.80, min_3m_pct=0.90, min_relative_volume=1.20,
        )
        self.assertFalse(result["confirmed"])

    def test_price_shock_does_not_reissue_when_direction_is_already_active(self):
        result = evaluate_price_action_shock(
            self._shock_bars(), prior_direction="BULLISH",
            min_1m_pct=0.80, min_3m_pct=0.90, min_relative_volume=1.20,
        )
        self.assertFalse(result["confirmed"])

    def test_price_shock_event_key_prevents_replay(self):
        expected = evaluate_price_action_shock(
            self._shock_bars(), prior_direction="BEARISH",
            min_1m_pct=0.80, min_3m_pct=0.90, min_relative_volume=1.20,
        )
        replay = evaluate_price_action_shock(
            self._shock_bars(), prior_direction="BEARISH",
            last_event_key=expected["event_key"],
            min_1m_pct=0.80, min_3m_pct=0.90, min_relative_volume=1.20,
        )
        self.assertFalse(replay["confirmed"])

    def test_opposite_break_is_classified_as_choch(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=104.2,
            latest_close=103.8,
            prior_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["event"], "BEARISH_CHOCH")
        self.assertEqual(result["event_type"], "CHOCH")

    def test_same_direction_break_remains_bos(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=104.2,
            latest_close=103.8,
            prior_direction="BEARISH",
        )
        self.assertEqual(result["event"], "BEARISH_BOS")
        self.assertEqual(result["event_type"], "BOS")

    def test_price_action_override_blocks_old_bearish_level_without_a_new_5m_cross(self):
        # The latest 5m closes are already below old support. A new 1m shock
        # must not make this old close look like a fresh 5m bearish reversal.
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=103.9,
            latest_close=103.7,
            prior_direction="BULLISH",
            allow_missed_cross=False,
        )
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["event"], "NONE")

    def test_fresh_5m_cross_can_reverse_price_action_override(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=104.2,
            latest_close=103.8,
            prior_direction="BULLISH",
            allow_missed_cross=False,
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["event"], "BEARISH_CHOCH")
        self.assertEqual(result["event_type"], "CHOCH")

    def test_missed_crossing_bar_can_confirm_opposite_direction_once(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=103.8,
            latest_close=103.7,
            prior_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["event"], "BEARISH_CHOCH")

    def test_already_active_same_direction_does_not_repeat_event(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=103.8,
            latest_close=103.7,
            prior_direction="BEARISH",
        )
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["event"], "NONE")


    def test_three_vote_swing_structure_confirms_bearish_with_two_lower_highs_and_falling_price(self):
        result = evaluate_three_vote_swing_direction(
            pivots_high=[(1, 52.6), (3, 52.2), (5, 51.7)],
            pivots_low=[(2, 51.0), (4, 50.7), (6, 50.2)],
            latest_close=50.9,
        )
        self.assertTrue(result["ready"])
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["bullish_votes"], 0)
        self.assertEqual(result["bearish_votes"], 3)

    def test_three_vote_swing_structure_confirms_bullish_with_two_higher_highs_and_rising_price(self):
        result = evaluate_three_vote_swing_direction(
            pivots_high=[(1, 50.0), (3, 50.4), (5, 50.8)],
            pivots_low=[(2, 49.2), (4, 49.6), (6, 50.0)],
            latest_close=50.6,
        )
        self.assertTrue(result["ready"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["bullish_votes"], 3)
        self.assertEqual(result["bearish_votes"], 0)

    def test_three_vote_swing_structure_uses_majority_for_mixed_peak_comparisons(self):
        result = evaluate_three_vote_swing_direction(
            pivots_high=[(1, 52.0), (3, 51.0), (5, 51.5)],
            pivots_low=[(2, 50.0), (4, 50.4), (6, 50.8)],
            latest_close=51.2,
        )
        self.assertTrue(result["ready"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["bullish_votes"], 2)
        self.assertEqual(result["bearish_votes"], 1)

    def test_three_vote_swing_structure_waits_until_three_confirmed_highs_exist(self):
        result = evaluate_three_vote_swing_direction(
            pivots_high=[(1, 52.0), (3, 51.0)],
            pivots_low=[(2, 50.0), (4, 50.4)],
            latest_close=51.2,
        )
        self.assertFalse(result["ready"])
        self.assertEqual(result["direction"], "NEUTRAL")

if __name__ == "__main__":
    unittest.main()
