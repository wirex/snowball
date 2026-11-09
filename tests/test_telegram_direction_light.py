import unittest

from telegram_direction_light import (
    infer_telegram_market,
    prepend_telegram_direction_light,
)


class TelegramDirectionLightTests(unittest.TestCase):
    def test_current_bearish_light_precedes_bullish_candidate_message(self):
        message = (
            "[USA EMA 골든크로스] 🟢상승 후보 감지\n"
            "• 감지 시각: 2026-11-09 15:48:01 KST\n"
            "..."
        )
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertTrue(result.startswith("🔴 [USA EMA 골든크로스]"))
        self.assertIn("🟢상승 후보 감지", result)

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

    def test_market_is_inferred_from_header_before_active_mode(self):
        self.assertEqual(
            infer_telegram_market("[USA FINAL DIRECTION] 🔴BEARISH", "KOR"),
            "USA",
        )
        self.assertEqual(infer_telegram_market("[SYSTEM] ready", "KOR"), "KOR")
        self.assertEqual(infer_telegram_market("🚨 [RAPID MOVE GUARD] USA", "KOR"), "USA")


if __name__ == "__main__":
    unittest.main()
