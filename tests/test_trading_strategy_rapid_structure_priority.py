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
        self.assertEqual(result["direction"], "WAIT")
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
        self.assertEqual(result["direction"], "WAIT")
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
        self.assertEqual(result["direction"], "WAIT")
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
        self.assertEqual(result["direction"], "WAIT")
        self.assertTrue(result["diagnostics"]["direction_wait_override"])
        self.assertFalse(result["diagnostics"]["rapid_structure_exception_pending"])


PRE_BOS_LH_LL_CANDLES = [
    (10.2, 9.8, 10.0), (10.6, 9.9, 10.2), (12.0, 10.0, 11.5),
    (11.0, 9.5, 10.0), (10.8, 9.0, 9.5), (11.3, 9.4, 10.2),
    (11.5, 9.3, 10.5), (10.9, 8.8, 9.7), (10.5, 9.1, 9.6),
    (10.2, 9.2, 9.5), (10.1, 9.0, 9.8), (10.0, 9.0, 9.45),
]


def make_pre_bos_lh_ll_rows(last_closes=(9.65, 9.55, 9.45)):
    rows = []
    for index, (high, low, close) in enumerate(PRE_BOS_LH_LL_CANDLES):
        bucket = START + index * 180
        minute_closes = list(last_closes) if index == len(PRE_BOS_LH_LL_CANDLES) - 1 else [close] * 3
        for minute, minute_close in enumerate(minute_closes):
            rows.append({
                "timestamp": bucket + minute * 60,
                "open": minute_close,
                "high": max(high, minute_close),
                "low": min(low, minute_close),
                "close": minute_close,
                "volume": 100,
            })
    return rows


def make_wait_5m():
    return [
        {"timestamp": START + index * 300, "close": 100.0}
        for index in range(20)
    ]


class PreBosStructurePriorityTests(unittest.TestCase):
    def _first_candidate(self, rows=None):
        rows = rows or make_pre_bos_lh_ll_rows()
        result = evaluate_strategy(
            "USA", rows, make_wait_5m(), {
                "now_ts": rows[-1]["timestamp"] + 61,
                "state": {"last_accepted_direction": "BULLISH"},
            }
        )
        return rows, result

    def test_lh_ll_pre_bos_candidate_publishes_wait_not_previous_bullish_buy(self):
        _rows, result = self._first_candidate()
        diagnostics = result["diagnostics"]

        self.assertEqual(diagnostics["swing_structure"], "LH+LL")
        self.assertEqual(diagnostics["structural_candidate_direction"], "BEARISH")
        self.assertEqual(diagnostics["structure"], "WAIT")
        self.assertEqual(diagnostics["structure_trigger"], "WAIT")
        self.assertEqual(diagnostics["trend"], "WAIT")
        self.assertEqual(diagnostics["one_minute_momentum_direction"], "BEARISH")
        self.assertTrue(diagnostics["pre_bos_structure_pending"])
        self.assertTrue(diagnostics["structural_candidate_active"])
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["previous_direction"], "BULLISH")
        self.assertIn("마지막 확정 방향 BULLISH", result["reason"])
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])

    def test_lh_ll_pre_bos_confirms_after_next_completed_minute_without_bos_or_5m_trend(self):
        rows, first = self._first_candidate()
        continued = next_minute(rows, 9.30)
        result = evaluate_strategy(
            "USA", continued, make_wait_5m(), {
                "now_ts": continued[-1]["timestamp"] + 61,
                "state": first["state"],
            }
        )
        diagnostics = result["diagnostics"]

        self.assertEqual(diagnostics["swing_structure"], "LH+LL")
        self.assertEqual(diagnostics["structure"], "WAIT")
        self.assertEqual(diagnostics["trend"], "WAIT")
        self.assertTrue(diagnostics["pre_bos_structure_confirmed"])
        self.assertLessEqual(
            diagnostics["pre_bos_structure_continuation_pct"], -0.10
        )
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["state"]["last_accepted_direction"], "BEARISH")
        self.assertNotIn("rapid_structure_candidate", result["state"])

    def test_failed_followthrough_cannot_flip_and_wait_remains_while_lh_ll_persists(self):
        rows, first = self._first_candidate()
        bounced = next_minute(rows, 9.55)
        result = evaluate_strategy(
            "USA", bounced, make_wait_5m(), {
                "now_ts": bounced[-1]["timestamp"] + 61,
                "state": first["state"],
            }
        )
        diagnostics = result["diagnostics"]

        self.assertFalse(diagnostics["pre_bos_structure_confirmed"])
        self.assertTrue(diagnostics["structural_candidate_active"])
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["previous_direction"], "BULLISH")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])
        self.assertNotIn("rapid_structure_candidate", result["state"])

    def test_lh_ll_without_aligned_one_minute_momentum_still_suppresses_buy(self):
        rows = make_pre_bos_lh_ll_rows(last_closes=(9.65, 9.55, 9.60))
        _rows, result = self._first_candidate(rows)
        diagnostics = result["diagnostics"]

        self.assertEqual(diagnostics["swing_structure"], "LH+LL")
        self.assertEqual(diagnostics["one_minute_momentum_direction"], "WAIT")
        self.assertFalse(diagnostics["pre_bos_structure_pending"])
        self.assertTrue(diagnostics["structural_candidate_active"])
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_rapid_direction_conflict_with_pre_bos_lh_ll_forces_wait(self):
        rows = make_pre_bos_lh_ll_rows()
        rapid_up = {
            "ready": True,
            "confirmed": True,
            "category": "RAPID_UP",
            "direction": "BULLISH",
            "reason": "테스트 급등 신호",
        }
        with patch("trading_strategy.evaluate_usa_rapid_move", return_value=rapid_up):
            result = evaluate_strategy(
                "USA", rows, make_wait_5m(), {
                    "now_ts": rows[-1]["timestamp"] + 61,
                    "state": {"last_accepted_direction": "BULLISH"},
                }
            )

        self.assertEqual(result["diagnostics"]["swing_structure"], "LH+LL")
        self.assertTrue(result["diagnostics"]["rapid_move_confirmed"])
        self.assertTrue(result["diagnostics"]["direction_wait_override"])
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])
        self.assertNotIn("rapid_structure_candidate", result["state"])


if __name__ == "__main__":
    unittest.main()