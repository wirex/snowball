import unittest

from ema_cross_alert import build_ema_candidate_story_message


class TestEmaCandidateTradeAdvice(unittest.TestCase):
    def message(self, direction="BULLISH", **overrides):
        snapshot = {
            "candidate_direction": direction,
            "time_kst": "2026-11-12 21:12:04",
            "bar_key": "202611120711",
            "ema5": 101.0 if direction == "BULLISH" else 99.0,
            "ema10": 100.5 if direction == "BULLISH" else 99.5,
            "ema20": 100.0,
            "gap_510_pct": 0.50 if direction == "BULLISH" else -0.50,
            "gap_520_pct": 1.00 if direction == "BULLISH" else -1.00,
            "ema20_slope_pct": 0.05 if direction == "BULLISH" else -0.05,
            "ema20_trend_slope_pct": 0.20 if direction == "BULLISH" else -0.20,
            "ema20_trend_direction": direction,
            "structure_blocked": False,
            "final_direction": direction,
            "entry_filter_allowed": True,
            "entry_filter_reason": "",
            "ema520_warmup_active": False,
            "nq_risk_blocked": False,
            "macro_block_all": False,
            "macro_block_bullish": False,
            "nq_change_5m_pct": 0.10 if direction == "BULLISH" else -0.10,
            "nq_change_15m_pct": 0.20 if direction == "BULLISH" else -0.20,
            "soxx_change_15m_pct": 0.30 if direction == "BULLISH" else -0.30,
        }
        snapshot.update(overrides)
        return build_ema_candidate_story_message(
            "USA",
            [{"type": "CONFIRMED", "direction": direction, "confirmed_by": "EMA520_CROSS"}],
            snapshot,
        )

    def test_aligned_bullish_confirmation_reports_soxl_buy_bias(self):
        message = self.message()
        self.assertIn("🟢 매수 의견: SOXL 매수 우위", message)
        self.assertIn("주문 실행: 위 의견과 별도", message)

    def test_countertrend_and_opposing_nasdaq_report_wait(self):
        message = self.message(
            ema20_trend_slope_pct=-0.321,
            ema20_trend_direction="BEARISH",
            nq_change_5m_pct=-0.035,
            nq_change_15m_pct=-0.123,
            soxx_change_15m_pct=0.521,
        )
        self.assertIn("🟡 매수 의견: SOXL 매수 대기", message)
        self.assertIn("장기 EMA20 추세가 BEARISH", message)
        self.assertIn("나스닥 선물 5분·15분 흐름", message)

    def test_candidate_titles_use_candidate_direction_color(self):
        cases = (
            ("BULLISH", "BULLISH", "STARTED", "🟢 [USA EMA5/EMA20 골든크로스 감지 — 상승 검증 중]"),
            ("BEARISH", "BEARISH", "STARTED", "🔴 [USA EMA5/EMA20 데드크로스 감지 — 하락 검증 중]"),
            ("BULLISH", "BEARISH", "STRENGTHENED", "🔴 [USA 하락 후보 강화]"),
            ("BEARISH", "BULLISH", "WEAKENED", "🟢 [USA 상승 후보 약화]"),
        )
        for current_direction, candidate_direction, event_type, expected_title in cases:
            with self.subTest(current=current_direction, candidate=candidate_direction, event=event_type):
                message = build_ema_candidate_story_message(
                    "USA",
                    [{"type": event_type, "direction": candidate_direction, "reason": "EMA 조건 변화"}],
                    {
                        "candidate_direction": candidate_direction,
                        "final_direction": current_direction,
                        "time_kst": "2026-11-16 15:00:00",
                        "bar_key": "202611160600",
                    },
                )
                self.assertEqual(message.splitlines()[0], f"{second_light} [USA 상승 후보 {end_word}]")

    def test_cancelled_candidate_uses_current_direction_as_second_light(self):
        for event_type, end_word, second_light in (("EXPIRED", "만료", "⚪"), ("INVALIDATED", "무효화", "🔴")):
            with self.subTest(event=event_type):
                message = build_ema_candidate_story_message(
                    "USA",
                    [{"type": event_type, "direction": "BULLISH", "reason": "후보 종료"}],
                    {
                        "candidate_direction": "BULLISH",
                        "final_direction": "BEARISH",
                        "time_kst": "2026-11-16 15:00:00",
                        "bar_key": "202611160600",
                    },
                )
                self.assertEqual(message.splitlines()[0], f"⚪ [USA 상승 후보 {end_word}]")

    def test_aligned_bearish_confirmation_reports_soxs_buy_bias(self):
        message = self.message(direction="BEARISH")
        self.assertIn("🔴 [USA 하락 후보 확정]", message)
        self.assertIn("🟢 매수 의견: SOXS 매수 우위", message)

    def test_existing_quant_entry_filter_block_is_reflected_as_wait(self):
        message = self.message(
            entry_filter_allowed=False,
            entry_filter_reason="EMA520_WARMUP",
        )
        self.assertIn("🟡 매수 의견: SOXL 매수 대기", message)
        self.assertIn("기존 Quant 진입 필터 미충족: EMA520_WARMUP", message)

    def test_non_confirmed_candidate_does_not_show_buy_opinion(self):
        message = build_ema_candidate_story_message(
            "USA",
            [{"type": "STARTED", "direction": "BULLISH", "reason": "cross"}],
            {
                "candidate_direction": "BULLISH",
                "ema5": 101.0, "ema10": 100.5, "ema20": 100.0,
                "ema20_slope_pct": 0.05,
                "ema20_trend_direction": "BULLISH",
                "final_direction": "NEUTRAL",
            },
        )
        self.assertNotIn("매수 의견:", message)


if __name__ == "__main__":
    unittest.main()
