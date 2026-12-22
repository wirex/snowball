import unittest
from unittest.mock import patch

from trading_strategy import evaluate_strategy


START = 1_800_000_000


LH_HL_BULLISH_CANDLES = [
    (10.3, 9.7, 10.0), (10.4, 9.8, 10.2), (12.0, 10.0, 11.5),
    (11.2, 10.1, 10.6), (10.6, 9.0, 9.5), (11.0, 9.5, 10.5),
    (11.8, 10.0, 11.4), (11.2, 10.5, 11.0), (10.8, 10.2, 10.6),
    (11.2, 10.4, 11.0), (11.0, 9.5, 10.0), (10.9, 10.0, 10.5),
    (11.2, 10.4, 11.0), (12.0, 10.8, 11.95),
]


def make_lh_hl_bos_rows():
    rows = []
    for index, (high, low, close) in enumerate(LH_HL_BULLISH_CANDLES):
        bucket = START + index * 180
        closes = (
            [11.85, 11.85, 11.85] if index == 12
            else [11.90, 11.93, 11.95] if index == 13
            else [close, close, close]
        )
        for minute, minute_close in enumerate(closes):
            rows.append({
                "timestamp": bucket + minute * 60,
                "open": minute_close,
                "high": max(high, minute_close),
                "low": min(low, minute_close),
                "close": minute_close,
                "volume": 100,
            })
    return rows


def make_bearish_5m():
    return [
        {"timestamp": START + index * 300, "close": 120.0 - index}
        for index in range(20)
    ]


def next_minute(rows, close):
    last = rows[-1]
    return rows + [{
        "timestamp": last["timestamp"] + 60,
        "open": close,
        "high": close + 0.05,
        "low": close - 0.05,
        "close": close,
        "volume": 100,
    }]


class RapidStructurePriorityTests(unittest.TestCase):
    def _first_evaluation(self):
        rows = make_lh_hl_bos_rows()
        now_ts = rows[-1]["timestamp"] + 61
        result = evaluate_strategy(
            "USA", rows, make_bearish_5m(), {
                "now_ts": now_ts,
                "state": {"last_accepted_direction": "BEARISH"},
            }
        )
        return rows, now_ts, result

    def test_lh_hl_bos_waits_for_one_minute_followthrough_when_5m_is_bearish(self):
        _rows, _now_ts, result = self._first_evaluation()
        diagnostics = result["diagnostics"]

        self.assertEqual(diagnostics["swing_structure"], "LH+HL")
        self.assertEqual(diagnostics["structure_trigger"], "BOS_UP")
        self.assertEqual(diagnostics["structure"], "BULLISH")
        self.assertEqual(diagnostics["trend"], "BEARISH")
        self.assertAlmostEqual(diagnostics["one_minute_change_pct"], 0.84, delta=0.02)
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(diagnostics["rapid_structure_exception_pending"])
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])

    def test_next_completed_one_minute_up_move_confirms_bullish_over_5m_bearish(self):
        rows, now_ts, first = self._first_evaluation()
        continued = next_minute(rows, 12.0)
        next_ts = continued[-1]["timestamp"] + 61

        result = evaluate_strategy(
            "USA", continued, make_bearish_5m(), {
                "now_ts": next_ts,
                "state": first["state"],
            }
        )
        diagnostics = result["diagnostics"]

        self.assertEqual(diagnostics["trend"], "BEARISH")
        self.assertTrue(diagnostics["rapid_structure_exception_confirmed"])
        self.assertGreaterEqual(
            diagnostics["rapid_structure_continuation_pct"], 0.10
        )
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertNotIn("rapid_structure_candidate", result["state"])

    def test_insufficient_next_minute_continuation_cancels_candidate(self):
        rows, _now_ts, first = self._first_evaluation()
        continued = next_minute(rows, 11.96)
        result = evaluate_strategy(
            "USA", continued, make_bearish_5m(), {
                "now_ts": continued[-1]["timestamp"] + 61,
                "state": first["state"],
            }
        )

        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])
        self.assertFalse(result["diagnostics"]["rapid_structure_exception_pending"])
        self.assertTrue(result["diagnostics"]["rapid_structure_exception_resolved"])
        self.assertNotIn("rapid_structure_candidate", result["state"])

    def test_rapid_direction_conflicting_with_three_minute_bos_forces_wait(self):
        rows = make_lh_hl_bos_rows()
        rapid_down = {
            "ready": True,
            "confirmed": True,
            "category": "RAPID_DOWN",
            "direction": "BEARISH",
            "reason": "테스트 급락 신호",
        }
        with patch("trading_strategy.evaluate_usa_rapid_move", return_value=rapid_down):
            result = evaluate_strategy(
                "USA", rows, make_bearish_5m(), {
                    "now_ts": rows[-1]["timestamp"] + 61,
                    "state": {"last_accepted_direction": "BEARISH"},
                }
            )

        self.assertEqual(result["diagnostics"]["structure"], "BULLISH")
        self.assertEqual(result["diagnostics"]["rapid_move_direction"], "BEARISH")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertIn("불일치", result["reason"])
        self.assertFalse(result["entry_allowed"])
        self.assertNotIn("rapid_structure_candidate", result["state"])

    def test_stale_one_minute_bars_cannot_activate_the_exception(self):
        rows = make_lh_hl_bos_rows()
        result = evaluate_strategy(
            "USA", rows, make_bearish_5m(), {
                "now_ts": rows[-1]["timestamp"] + 400,
                "state": {"last_accepted_direction": "BEARISH"},
            }
        )

        self.assertEqual(result["diagnostics"]["structure"], "BULLISH")
        self.assertEqual(result["diagnostics"]["one_minute_momentum_direction"], "WAIT")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["diagnostics"]["rapid_structure_exception_pending"])


if __name__ == "__main__":
    unittest.main()