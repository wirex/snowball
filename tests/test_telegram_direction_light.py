import unittest

from telegram_direction_light import (
    format_direction_labels,
    infer_telegram_market,
    prepend_telegram_direction_light,
    resolve_telegram_final_direction,
)


class TelegramDirectionLightTests(unittest.TestCase):
    def test_current_bearish_light_precedes_bullish_candidate_message(self):
        message = (
            "🟢 [USA EMA5/EMA20 골든크로스 감지 — 상승 검증 중]\\n"
            "• 감지 시각: 2026-11-09 15:48:01 KST\\n"
            "..."
        )
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertTrue(result.startswith("🔴 🟢 [USA EMA5/EMA20 골든크로스"))

    def test_same_direction_expired_candidate_keeps_two_lights(self):
        message = "🔴 [USA 상승 후보 만료]"
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertEqual(result, "🔴 🔴 [USA 상승 후보 만료]")

    def test_candidate_header_prefix_is_idempotent(self):
        message = "🔴 🔴 [USA 하락 후보 강화]"
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertEqual(result, message)

    def test_choch_observation_uses_yellow_second_light(self):
        message = "🟡 📌 [CHoCH 구조 관찰] USA"
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertEqual(result, "🔴 🟡 📌 [CHoCH 구조 관찰] USA")

    def test_rapid_move_guard_down_uses_red_second_light(self):
        message = "🔴 [RAPID MOVE GUARD] USA"
        self.assertEqual(
            prepend_telegram_direction_light(message, "BULLISH"),
            "🟢 🔴 [RAPID MOVE GUARD] USA",
        )

    def test_rapid_move_guard_up_uses_green_second_light(self):
        message = "🟢 [RAPID MOVE GUARD] USA"
        self.assertEqual(
            prepend_telegram_direction_light(message, "BEARISH"),
            "🔴 🟢 [RAPID MOVE GUARD] USA",
        )

    def test_rapid_move_guard_recovery_uses_fixed_blue_first_light(self):
        message = "✅ [RAPID MOVE GUARD] USA 정상화"
        expected = "🔵 ✅ [RAPID MOVE GUARD] USA 정상화"
        self.assertEqual(prepend_telegram_direction_light(message, "BEARISH"), expected)
        self.assertEqual(prepend_telegram_direction_light(expected, "BULLISH"), expected)

    def test_session_active_header_is_blue_then_white(self):
        message = "⚪ 🔵 [USA] [SESSION] ACTIVE — USA PREMARKET"
        self.assertEqual(
            prepend_telegram_direction_light(message, "BEARISH"),
            "🔵 ⚪ [USA] [SESSION] ACTIVE — USA PREMARKET",
        )

    def test_session_start_and_end_headers_are_blue_then_white(self):
        message = (
            "🔵 [USA] [SESSION] END — USA REGULAR 종료\n"
            "🔵 [USA] [SESSION] START — USA AFTER 시작"
        )
        expected = (
            "🔵 ⚪ [USA] [SESSION] END — USA REGULAR 종료\n"
            "🔵 ⚪ [USA] [SESSION] START — USA AFTER 시작"
        )
        self.assertEqual(prepend_telegram_direction_light(message, "BULLISH"), expected)

    def test_session_header_colors_ignore_current_market_direction(self):
        for direction in ("BULLISH", "BEARISH", "NEUTRAL", "UNKNOWN"):
            with self.subTest(direction=direction):
                self.assertEqual(
                    prepend_telegram_direction_light(
                        "🔴 🟡 [KOR] [SESSION] START — KOR 정규장 시작",
                        direction,
                    ),
                    "🔵 ⚪ [KOR] [SESSION] START — KOR 정규장 시작",
                )

    def test_trade_alert_uses_second_light_for_transition_direction(self):
        title = "🔴 [매매] USA — 🔴 [BEARISH]"
        self.assertEqual(
            prepend_telegram_direction_light(title, "BEARISH"),
            "🔴 🔴 [매매] USA — 🔴 [BEARISH]",
        )
        self.assertEqual(
            prepend_telegram_direction_light(title, "BULLISH"),
            "🟢 🔴 [매매] USA — 🔴 [BEARISH]",
        )

    def test_message_specific_leading_light_is_preserved(self):
        message = "🟢 [USA EMA CROSS] bullish candidate"
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertTrue(result.startswith("🔴 🟢 [USA EMA CROSS]"))

    def test_matching_leading_light_is_not_duplicated(self):
        message = "🔴 [USA FINAL DIRECTION] BEARISH"
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertEqual(result, message)

    def test_unknown_direction_uses_white_light(self):
        self.assertTrue(
            prepend_telegram_direction_light("[SYSTEM] ready", "PENDING").startswith(
                "⚪ [SYSTEM]"
            )
        )


    def test_direction_labels_get_correct_lights(self):
        message = "BULLISH → BEARISH → NEUTRAL"
        self.assertEqual(
            format_direction_labels(message),
            "🟢 BULLISH → 🔴 BEARISH → 🟡 NEUTRAL",
        )

    def test_wrong_existing_direction_lights_are_repaired(self):
        message = "🔴 BULLISH / 🟢 BEARISH / 🔴 NEUTRAL"
        self.assertEqual(
            format_direction_labels(message),
            "🟢 BULLISH / 🔴 BEARISH / 🟡 NEUTRAL",
        )

    def test_active_market_ema_direction_is_authoritative(self):
        self.assertEqual(
            resolve_telegram_final_direction(
                market="USA",
                current_mode="USA",
                final_direction="BULLISH",
                usa_last_direction="BEARISH",
            ),
            "BULLISH",
        )

    def test_other_market_uses_its_own_ema_direction(self):
        self.assertEqual(
            resolve_telegram_final_direction(
                market="USA",
                current_mode="KOR",
                final_direction="BULLISH",
                usa_last_direction="BEARISH",
            ),
            "BEARISH",
        )

    def test_market_direction_does_not_borrow_another_market_state(self):
        self.assertEqual(
            resolve_telegram_final_direction(
                market="KOR",
                current_mode="USA",
                final_direction="BULLISH",
                usa_last_direction="BEARISH",
            ),
            "UNKNOWN",
        )

    def test_market_is_inferred_from_header_before_active_mode(self):
        self.assertEqual(
            infer_telegram_market("[USA FINAL DIRECTION] 🔴BEARISH", "KOR"),
            "USA",
        )
        self.assertEqual(infer_telegram_market("[SYSTEM] ready", "KOR"), "KOR")
        self.assertEqual(infer_telegram_market("🚨 [RAPID MOVE GUARD] USA", "KOR"), "USA")


if __name__ == "__main__":
    unittest.main()
