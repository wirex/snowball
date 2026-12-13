import unittest

from entry_loss_prevention import evaluate_usa_entry_risk


BASE_TS = 1700000000


def calm_bars(count=40):
    rows = []
    for index in range(count):
        close = 100.0 + index * 0.01
        rows.append({
            "timestamp": BASE_TS + index * 60,
            "open": close - 0.002,
            "high": close + 0.04,
            "low": close - 0.04,
            "close": close,
        })
    return rows


class EntryLossPreventionTests(unittest.TestCase):
    def test_clean_completed_bar_trend_can_pass(self):
        bars = calm_bars()
        result = evaluate_usa_entry_risk(
            bars, "BULLISH", now_ts=BASE_TS + 40 * 60
        )
        self.assertEqual(result["status"], "ALLOW")
        self.assertTrue(result["allowed"])
        self.assertEqual(result["risk_score"], 0)

    def test_rejection_candle_and_volatility_spike_are_blocked(self):
        bars = calm_bars()
        for index, extra in ((37, 0.3), (38, 0.6), (39, 0.9)):
            close = 100.0 + index * 0.01 + extra
            bars[index] = {
                "timestamp": BASE_TS + index * 60,
                "open": close - 0.15,
                "high": close + 1.4,
                "low": close - 0.25,
                "close": close,
            }
        result = evaluate_usa_entry_risk(
            bars, "BULLISH", now_ts=BASE_TS + 40 * 60
        )
        self.assertEqual(result["status"], "BLOCK")
        self.assertFalse(result["allowed"])
        self.assertIn("ENTRY_CANDLE_REJECTION", result["reasons"])
        self.assertTrue(result["volatility_ratio"] > 2.6)

    def test_insufficient_or_stale_data_fails_closed(self):
        result = evaluate_usa_entry_risk(calm_bars(10), "BULLISH")
        self.assertEqual(result["status"], "WAIT")
        self.assertFalse(result["allowed"])

        bars = calm_bars()
        stale = evaluate_usa_entry_risk(
            bars, "BULLISH", now_ts=BASE_TS + 40 * 60 + 600
        )
        self.assertEqual(stale["status"], "WAIT")
        self.assertFalse(stale["allowed"])
        self.assertTrue(any("STALE_COMPLETED_BAR" in item for item in stale["reasons"]))

    def test_invalid_direction_fails_closed(self):
        result = evaluate_usa_entry_risk(calm_bars(), "NEUTRAL")
        self.assertEqual(result["status"], "BLOCK")
        self.assertFalse(result["allowed"])


if __name__ == "__main__":
    unittest.main()
