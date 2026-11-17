import unittest

from ema_cross_alert import update_ema_cross_alert_state


class TestEmaCrossAlertState(unittest.TestCase):
    def setUp(self):
        self.state = {}

    def evaluate(
        self, bar_key, ema5, cross_direction="", ema10=100.0, ema20=100.0,
        cross_source=None,
    ):
        if cross_source is None:
            cross_source = "EMA520" if cross_direction else "NONE"
        return update_ema_cross_alert_state(
            self.state,
            bar_key=bar_key,
            cross_direction=cross_direction,
            cross_source=cross_source,
            ema5=ema5,
            ema10=ema10,
            ema20=ema20,
            min_gap_510_pct=0.03,
            min_gap_520_pct=0.05,
            confirm_bars=2,
            candidate_lookback_bars=10,
        )

    def test_no_fresh_cross_means_no_candidate_alert(self):
        first = self.evaluate("202611091800", 100.06)
        second = self.evaluate("202611091801", 100.06)

        self.assertEqual(first["direction"], "NEUTRAL")
        self.assertFalse(first["should_alert"])
        self.assertFalse(second["should_alert"])

    def test_bullish_alert_requires_two_completed_bars_after_cross(self):
        first = self.evaluate("202611091800", 100.06, cross_direction="BULLISH")
        second = self.evaluate("202611091801", 100.06)
        third = self.evaluate("202611091802", 100.06)

        self.assertEqual(first["direction"], "BULLISH")
        self.assertFalse(first["should_alert"])
        self.assertTrue(second["should_alert"])
        self.assertEqual(second["streak_count"], 2)
        self.assertFalse(third["should_alert"])

    def test_both_gap_thresholds_must_be_met(self):
        # EMA5/EMA10 clears 0.03%, but EMA5/EMA20 does not clear 0.05%.
        self.evaluate(
            "202611091800", 100.04, cross_direction="BULLISH",
            ema10=100.0, ema20=100.02,
        )
        second = self.evaluate(
            "202611091801", 100.04, ema10=100.0, ema20=100.02,
        )

        self.assertEqual(second["streak_count"], 0)
        self.assertFalse(second["should_alert"])

    def test_bearish_alert_requires_two_completed_bars_after_cross(self):
        first = self.evaluate("202611091800", 99.94, cross_direction="BEARISH")
        second = self.evaluate("202611091801", 99.94)

        self.assertEqual(first["direction"], "BEARISH")
        self.assertFalse(first["should_alert"])
        self.assertTrue(second["should_alert"])

    def test_failed_bar_resets_consecutive_confirmation(self):
        self.evaluate("202611091800", 100.06, cross_direction="BULLISH")
        neutral = self.evaluate("202611091801", 100.02)
        restart = self.evaluate("202611091802", 100.06)
        confirmed = self.evaluate("202611091803", 100.06)

        self.assertFalse(neutral["should_alert"])
        self.assertFalse(restart["should_alert"])
        self.assertTrue(confirmed["should_alert"])

    def test_duplicate_poll_of_same_completed_bar_is_idempotent(self):
        first = self.evaluate("202611091800", 100.06, cross_direction="BULLISH")
        duplicate = self.evaluate("202611091800", 100.06)
        second = self.evaluate("202611091801", 100.06)

        self.assertFalse(first["should_alert"])
        self.assertFalse(duplicate["should_alert"])
        self.assertEqual(duplicate["streak_count"], 1)
        self.assertTrue(second["should_alert"])

    def test_opposite_cross_starts_a_new_two_bar_candidate(self):
        self.evaluate("202611091800", 100.06, cross_direction="BULLISH")
        self.assertTrue(self.evaluate("202611091801", 100.06)["should_alert"])

        reverse_first = self.evaluate(
            "202611091802", 99.94, cross_direction="BEARISH",
        )
        reverse_second = self.evaluate("202611091803", 99.94)
        self.assertFalse(reverse_first["should_alert"])
        self.assertEqual(reverse_first["streak_count"], 1)
        self.assertTrue(reverse_second["should_alert"])
        self.assertEqual(reverse_second["direction"], "BEARISH")

    def test_secondary_ema510_cross_does_not_rearm_same_bearish_alert(self):
        first = self.evaluate(
            "202611101000", 99.94, cross_direction="BEARISH",
            cross_source="EMA520",
        )
        confirmed = self.evaluate("202611101001", 99.94)
        self.assertFalse(first["should_alert"])
        self.assertTrue(confirmed["should_alert"])

        # A secondary EMA5/EMA10 golden-cross does not replace the active
        # primary EMA5/EMA20 bearish candidate.
        secondary_bullish = self.evaluate(
            "202611101002", 100.06, cross_direction="BULLISH",
            cross_source="EMA510",
        )
        self.assertEqual(secondary_bullish["direction"], "BEARISH")
        self.assertFalse(secondary_bullish["should_alert"])

        # A later EMA5/EMA10 dead-cross is not a second primary dead-cross.
        secondary_bearish = self.evaluate(
            "202611101003", 99.94, cross_direction="BEARISH",
            cross_source="EMA510",
        )
        continued = self.evaluate("202611101004", 99.94)
        self.assertEqual(secondary_bearish["direction"], "BEARISH")
        self.assertFalse(secondary_bearish["should_alert"])
        self.assertFalse(continued["should_alert"])

    def test_candidate_expires_after_lookback(self):
        self.evaluate("202611091800", 100.02, cross_direction="BULLISH")
        for minute in range(1, 12):
            result = self.evaluate(f"2026110918{minute:02d}", 100.02)
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertFalse(result["should_alert"])


if __name__ == "__main__":
    unittest.main()


class TestEmaCandidateStoryState(unittest.TestCase):
    def setUp(self):
        self.state = {}

    def update(
        self, bar_key, *, cross="", ema5=101.0, ema10=100.5, ema20=100.0,
        final="NEUTRAL", changed=False, blocked=False, trend="BULLISH",
        slope=0.05, required=2, lookback=5, cross_source="EMA520",
    ):
        from ema_cross_alert import update_ema_candidate_story_state
        return update_ema_candidate_story_state(
            self.state,
            market="USA",
            session_date="2026-11-12",
            bar_key=bar_key,
            cross_direction=cross,
            cross_source=cross_source,
            ema5=ema5,
            ema10=ema10,
            ema20=ema20,
            ema20_slope_pct=slope,
            ema20_trend_direction=trend,
            structure_blocked=blocked,
            structure_level=105.0 if cross != "BEARISH" else 95.0,
            required_bars=required,
            lookback_bars=lookback,
            final_direction=final,
            direction_changed=changed,
            final_source="EMA520_CROSS",
        )

    def test_primary_cross_starts_candidate_but_not_trade_signal(self):
        result = self.update("202611121000", cross="BULLISH")
        self.assertEqual([x["type"] for x in result["events"]], ["STARTED"])
        self.assertEqual(result["candidate"]["direction"], "BULLISH")

    def test_secondary_cross_cannot_start_candidate(self):
        result = self.update(
            "202611121000", cross="BULLISH", cross_source="EMA510"
        )
        self.assertEqual(result["events"], [])
        self.assertIsNone(result["candidate"])

    def test_duplicate_completed_bar_is_idempotent(self):
        first = self.update("202611121000", cross="BULLISH")
        duplicate = self.update("202611121000", cross="BULLISH")
        self.assertEqual([x["type"] for x in first["events"]], ["STARTED"])
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["events"], [])

    def test_alignment_strengthens_once_after_required_completed_bars(self):
        self.update("202611121000", cross="BULLISH")
        second = self.update("202611121001", required=3)
        third = self.update("202611121002", required=3)
        self.assertEqual(second["events"], [])
        self.assertEqual([x["type"] for x in third["events"]], ["STRENGTHENED"])
        self.assertEqual(third["stage"], "SUPPORTED")

    def test_countertrend_candidate_waits_for_60bar_structure(self):
        self.update("202611121000", cross="BULLISH", blocked=True, trend="BEARISH")
        second = self.update("202611121001", blocked=True, trend="BEARISH")
        self.assertEqual([x["type"] for x in second["events"]], [])
        self.assertEqual(second["stage"], "STRUCTURE_WAIT")

    def test_alignment_loss_emits_single_weakening_event(self):
        self.update("202611121000", cross="BULLISH")
        self.update("202611121001")
        weakened = self.update(
            "202611121002", ema5=99.0, ema10=100.0, ema20=100.5
        )
        repeated = self.update(
            "202611121003", ema5=99.0, ema10=100.0, ema20=100.5
        )
        self.assertEqual([x["type"] for x in weakened["events"]], ["WEAKENED"])
        self.assertEqual(repeated["events"], [])

    def test_opposite_cross_invalidates_old_and_starts_new_candidate(self):
        self.update("202611121000", cross="BULLISH")
        result = self.update(
            "202611121001", cross="BEARISH",
            ema5=99.0, ema10=99.5, ema20=100.0,
        )
        self.assertEqual(
            [x["type"] for x in result["events"]],
            ["INVALIDATED", "STARTED"],
        )
        self.assertEqual(result["candidate"]["direction"], "BEARISH")

    def test_final_direction_change_confirms_candidate(self):
        self.update("202611121000", cross="BULLISH")
        result = self.update(
            "202611121001", final="BULLISH", changed=True
        )
        self.assertEqual([x["type"] for x in result["events"]], ["CONFIRMED"])
        self.assertIsNone(result["candidate"])

    def test_candidate_expires_after_lookback(self):
        self.update("202611121000", cross="BULLISH", lookback=2)
        self.update("202611121001", ema5=99.0, ema10=100.0, ema20=100.5, lookback=2)
        self.update(
            "202611121002", ema5=99.0, ema10=100.0, ema20=100.5, lookback=2
        )
        result = self.update(
            "202611121003", ema5=99.0, ema10=100.0, ema20=100.5, lookback=2
        )
        self.assertEqual([x["type"] for x in result["events"]], ["EXPIRED"])
        self.assertIsNone(result["candidate"])

    def test_expired_bullish_candidate_uses_yellow_second_light(self):
        from ema_cross_alert import build_ema_candidate_story_message
        message = build_ema_candidate_story_message(
            "USA",
            [{"type": "EXPIRED", "direction": "BULLISH"}],
            {
                "candidate_direction": "BULLISH",
                "time_kst": "2026-11-16 17:00:01",
                "bar_key": "202611160259",
                "ema5": 101.0, "ema10": 100.5, "ema20": 100.0,
                "gap_510_pct": 0.188, "gap_520_pct": 0.460,
                "ema20_slope_pct": 0.199,
                "ema20_trend_slope_pct": 0.566,
                "ema20_trend_direction": "BULLISH",
                "structure_blocked": False,
                "final_direction": "BULLISH",
                "bos_direction": "BULLISH",
                "bos_status": "CONFIRMED",
                "candidate": None,
                "required_bars": 2, "lookback_bars": 10,
            },
        )
        self.assertEqual(message.splitlines()[0], "🟡 [USA 상승 후보 만료]")

    def test_bearish_cross_with_bullish_ema510_is_labeled_as_unconfirmed_detection(self):
        from ema_cross_alert import build_ema_candidate_story_message
        message = build_ema_candidate_story_message(
            "USA",
            [
                {"type": "INVALIDATED", "direction": "BULLISH", "reason": "반대 방향 교차"},
                {"type": "STARTED", "direction": "BEARISH", "reason": "데드크로스 감지"},
            ],
            {
                "candidate_direction": "BEARISH",
                "time_kst": "2026-11-12 22:26:00",
                "bar_key": "202611120825",
                "ema5": 99.90, "ema10": 99.80, "ema20": 99.916,
                "gap_510_pct": 0.103, "gap_520_pct": -0.016,
                "ema20_slope_pct": 0.015,
                "ema20_trend_slope_pct": -1.715,
                "ema20_trend_direction": "BEARISH",
                "structure_blocked": False,
                "final_direction": "BEARISH",
                "bos_direction": "BEARISH",
                "bos_status": "CONFIRMED",
                "candidate": {
                    "direction": "BEARISH", "age_bars": 0,
                    "streak_count": 0, "stage": "FORMING",
                },
                "required_bars": 2, "lookback_bars": 10,
            },
        )
        self.assertIn("EMA5/EMA20 데드크로스 감지 — 하락 검증 중", message)
        self.assertIn("이전 상승 후보 종료", message)
        self.assertIn("EMA5/10 상승 배열", message)
        self.assertIn("EMA5/20 하락 배열", message)
        self.assertIn("하락 3중 정렬 미충족", message)
        self.assertIn("교차 감지만으로 방향을 확정하지 않습니다", message)
        self.assertIn("정렬 확인 0/2개 완료봉", message)
        self.assertIn("관찰 후보 보고서", message)
        self.assertNotIn("매수 의견:", message)

    def test_candidate_story_explains_why_and_next_step(self):
        from ema_cross_alert import build_ema_candidate_story_message
        message = build_ema_candidate_story_message(
            "USA",
            [{"type": "STARTED", "direction": "BULLISH", "reason": "cross"}],
            {
                "candidate_direction": "BULLISH",
                "time_kst": "2026-11-12 19:00:00",
                "bar_key": "202611120500",
                "ema5": 101.0, "ema10": 100.5, "ema20": 100.0,
                "gap_510_pct": 0.50, "gap_520_pct": 1.0,
                "ema20_slope_pct": 0.05,
                "ema20_trend_slope_pct": -0.50,
                "ema20_trend_direction": "BEARISH",
                "structure_blocked": True,
                "structure_level": 105.0,
                "final_direction": "BEARISH",
                "bos_direction": "BEARISH",
                "bos_status": "CONFIRMED",
                "bos_event_type": "BOS",
                "bos_reason": "하락 BOS",
                "candidate": {"direction": "BULLISH", "age_bars": 0, "streak_count": 1},
                "required_bars": 3, "lookback_bars": 10,
                "nq_change_5m_pct": -0.10, "nq_change_15m_pct": -0.30,
                "soxx_change_15m_pct": -0.20,
            },
        )
        self.assertIn("EMA5/EMA20 골든크로스 감지 — 상승 검증 중", message)
        self.assertIn("교차/정렬 점검", message)
        self.assertIn("왜 후보인가", message)
        self.assertIn("60봉", message)
        self.assertIn("다음 단계", message)
        self.assertIn("나스닥 선물", message)
        self.assertIn("주문·체결 알림이 아닙니다", message)


