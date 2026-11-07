import unittest

from usa_direction_state import resolve_usa_quant_direction


class TestUsaQuantDirection(unittest.TestCase):
    def test_persisted_final_quant_direction_is_primary(self):
        self.assertEqual(
            resolve_usa_quant_direction("BEARISH", "BULLISH", "BULLISH"),
            "BEARISH",
        )

    def test_neutral_current_poll_keeps_last_confirmed_quant_direction(self):
        self.assertEqual(
            resolve_usa_quant_direction("NEUTRAL", "BEARISH"),
            "BEARISH",
        )

    def test_direction_is_normalized(self):
        self.assertEqual(resolve_usa_quant_direction(" bullish "), "BULLISH")
        self.assertEqual(resolve_usa_quant_direction(" bearish "), "BEARISH")

    def test_no_quant_direction_does_not_invent_a_fallback(self):
        self.assertEqual(
            resolve_usa_quant_direction("NEUTRAL", "MIXED", "UNAVAILABLE", None, ""),
            "UNCONFIRMED",
        )

    def test_invalid_candidates_are_skipped(self):
        self.assertEqual(
            resolve_usa_quant_direction(None, "RISK_ON", "BULLISH", "BEARISH"),
            "BULLISH",
        )


if __name__ == "__main__":
    unittest.main()
