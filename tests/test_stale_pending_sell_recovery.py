"""Safety tests for operator-confirmed stale sell recovery."""
import unittest

from position_exit_runtime import _decision_engine_clear_stale_sell_pending


class StalePendingSellRecoveryTests(unittest.TestCase):
    def make_state(self, side="SELL", ticker="SOXL"):
        return {
            "pending_orders": {"KOR": None, "USA": {
                "side": side, "ticker": ticker, "before_qty": 5,
                "order_no": "OLD-ORDER", "created_at": 1,
            }},
            "positions": {"KOR": None, "USA": {
                "ticker": "SOXL", "qty": 5, "avg_price": 30.0,
                "exit_requested": True, "exit_reason": "VERTEX_BEARISH",
                "exit_source": "DECISION_ENGINE", "last_order_attempt_ts": 123,
            }},
        }

    def test_clears_only_stale_sell_latch_and_preserves_verified_holding(self):
        state = self.make_state()
        result = _decision_engine_clear_stale_sell_pending("USA", "SOXL", state, 7)
        self.assertEqual(result, "CLEARED")
        self.assertIsNone(state["pending_orders"]["USA"])
        position = state["positions"]["USA"]
        self.assertEqual(position["ticker"], "SOXL")
        self.assertEqual(position["qty"], 7)
        self.assertEqual(position["avg_price"], 30.0)
        self.assertFalse(position["exit_requested"])
        self.assertEqual(position["exit_reason"], "")
        self.assertNotIn("exit_source", position)
        self.assertEqual(position["last_order_attempt_ts"], 0.0)

    def test_refuses_buy_pending_without_mutation(self):
        state = self.make_state(side="BUY")
        before = repr(state)
        self.assertEqual(
            _decision_engine_clear_stale_sell_pending("USA", "SOXL", state, 5),
            "NOT_SELL",
        )
        self.assertEqual(repr(state), before)

    def test_refuses_other_ticker_market_or_missing_holding(self):
        for mode, ticker, qty, expected in (
            ("KOR", "SOXL", 5, "UNSUPPORTED"),
            ("USA", "SOXS", 5, "UNSUPPORTED"),
            ("USA", "SOXL", 0, "NO_HOLDING"),
        ):
            state = self.make_state()
            before = repr(state)
            self.assertEqual(
                _decision_engine_clear_stale_sell_pending(mode, ticker, state, qty),
                expected,
            )
            self.assertEqual(repr(state), before)

    def test_refuses_mismatched_pending_ticker_and_position(self):
        state = self.make_state(ticker="SOXS")
        self.assertEqual(
            _decision_engine_clear_stale_sell_pending("USA", "SOXL", state, 5),
            "TICKER_MISMATCH",
        )
        state = self.make_state()
        state["positions"]["USA"]["ticker"] = "SOXS"
        self.assertEqual(
            _decision_engine_clear_stale_sell_pending("USA", "SOXL", state, 5),
            "POSITION_MISMATCH",
        )


if __name__ == "__main__":
    unittest.main()
