import unittest

from kor_rapid_move import ENGINE_ID, evaluate_kor_rapid_move


class KorRapidMoveTests(unittest.TestCase):
    def test_first_shock_is_priority_candidate_not_entry(self):
        base = 1_800_000_000
        closes = [100.0, 100.1, 100.2, 101.3]
        bars = [
            {"timestamp": base + index * 60, "close": close}
            for index, close in enumerate(closes)
        ]

        result = evaluate_kor_rapid_move(
            bars, now_ts=base + 4 * 60
        )

        self.assertEqual(result["engine"], ENGINE_ID)
        self.assertEqual(result["status"], "CANDIDATE")
        self.assertTrue(result["priority_hold"])
        self.assertFalse(result["entry_confirmed"])
        self.assertIsNone(result["event"])

    def test_next_completed_bar_followthrough_confirms_entry(self):
        base = 1_800_000_000
        closes = [100.0, 100.1, 100.2, 101.3]
        bars = [
            {"timestamp": base + index * 60, "close": close}
            for index, close in enumerate(closes)
        ]
        first = evaluate_kor_rapid_move(bars, now_ts=base + 4 * 60)
        bars.append({"timestamp": base + 4 * 60, "close": 101.6})

        confirmed = evaluate_kor_rapid_move(
            bars, state=first["state"], now_ts=base + 5 * 60
        )

        self.assertEqual(confirmed["status"], "CONFIRMED")
        self.assertEqual(confirmed["direction"], "BULLISH")
        self.assertTrue(confirmed["entry_confirmed"])
        self.assertEqual(confirmed["event"]["entry_ticker"], "069500")
        self.assertGreaterEqual(confirmed["event"]["follow_through_pct"], 0.10)

    def test_failed_followthrough_cancels_candidate(self):
        base = 1_800_000_000
        closes = [100.0, 100.1, 100.2, 101.3]
        bars = [
            {"timestamp": base + index * 60, "close": close}
            for index, close in enumerate(closes)
        ]
        first = evaluate_kor_rapid_move(bars, now_ts=base + 4 * 60)
        bars.append({"timestamp": base + 4 * 60, "close": 101.25})
        cancelled = evaluate_kor_rapid_move(
            bars, state=first["state"], now_ts=base + 5 * 60
        )

        self.assertEqual(cancelled["status"], "CANCELLED")
        self.assertFalse(cancelled["entry_confirmed"])
        self.assertFalse(cancelled["priority_hold"])
        self.assertIsNone(cancelled["state"].get("candidate"))


if __name__ == "__main__":
    unittest.main()
