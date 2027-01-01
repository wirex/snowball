"""USA BOS-only automatic reversal must SELL, verify flat, then BUY target ETF."""
from pathlib import Path
import unittest

from market_regime_runtime import _market_regime_cancel_stale_usa_pending_flip


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
POSITION_STATE = (ROOT / "usa_position_state.py").read_text(encoding="utf-8")


class USAReversalSellThenBuyTests(unittest.TestCase):
    def test_reverse_target_is_latched_from_the_confirmed_bos_signal(self):
        start = RUNTIME.index("def _market_regime_apply_direction(")
        end = RUNTIME.index("\ndef _market_regime_common_pattern_snapshot(", start)
        apply = RUNTIME[start:end]
        latch = apply.index('market_state["pending_flip_direction"] = target')
        self.assertIn('market_state["pending_flip_signal_key"]', apply[latch:latch + 1200])
        self.assertIn('market_state["pending_flip_confirmed"] = True', apply[latch:latch + 1200])

    def test_sell_and_fresh_kis_flat_verification_precede_target_buy(self):
        start = RUNTIME.index("def _market_regime_apply_direction(")
        end = RUNTIME.index("\ndef _market_regime_common_pattern_snapshot(", start)
        apply = RUNTIME[start:end]
        switch = apply.index("# A confirmed USA reversal is a two-leg switch")
        switch_end = apply.index("    # A persistent BOS direction is status context", switch)
        branch = apply[switch:switch_end]
        self.assertLess(branch.index("_decision_engine_process_exit("), branch.index("_market_regime_try_buy("))
        self.assertIn('position_state.get("state") != CASH_WAIT', branch)
        self.assertIn("usa_can_enter_after_exit", RUNTIME)
        self.assertIn('risk.get("status") or "").upper() != "ALLOW"', RUNTIME)

    def test_pending_target_survives_unverified_flat_and_cash_wait(self):
        start = RUNTIME.index("# A confirmed USA reversal is a two-leg switch")
        switch_end = RUNTIME.index("    # A persistent BOS direction is status context", start)
        branch = RUNTIME[start:switch_end]
        wait_block_start = branch.index('if position_state.get("state") != CASH_WAIT:')
        wait_block_end = branch.index("if not scoreable_status:", wait_block_start)
        unverified = branch[wait_block_start:wait_block_end]
        self.assertIn("KIS 잔고 0주 확인 대기", unverified)
        self.assertNotIn('market_state["pending_flip_direction"] = ""', unverified)

        reconciler_start = RUNTIME.index("def _market_regime_usa_reconcile_position_state(")
        reconciler_end = RUNTIME.index("\ndef _market_regime_usa_direction_priority(", reconciler_start)
        reconciler = RUNTIME[reconciler_start:reconciler_end]
        self.assertIn("preserve_confirmed_flip", reconciler)
        self.assertIn("확정 반전 목표=", reconciler)

    def test_pending_reversal_reuses_confirmed_direction_but_requires_a_later_source_sample(self):
        start = RUNTIME.index("# A confirmed USA reversal is a two-leg switch")
        switch_end = RUNTIME.index("    # A persistent BOS direction is status context", start)
        branch = RUNTIME[start:switch_end]
        self.assertIn("confirmed_reversal_after_exit=True", branch)
        self.assertIn("source_key", branch)
        self.assertIn("usa_can_enter_after_exit", RUNTIME)
        self.assertIn("WAITING_FOR_INDEPENDENT_POST_EXIT_SIGNAL", POSITION_STATE)

    def test_successful_target_buy_consumes_latch_to_block_duplicate_orders(self):
        start = RUNTIME.index("def _market_regime_try_buy(")
        end = RUNTIME.index("\ndef _market_regime_usa_transition_action(", start)
        buy = RUNTIME[start:end]
        self.assertIn('market_state["pending_flip_direction"] = ""', buy)
        self.assertIn('market_state["pending_flip_confirmed"] = False', buy)
        self.assertIn("accepted_or_pending", buy)

    def test_ordinary_exit_without_confirmed_reversal_still_does_not_auto_switch(self):
        start = RUNTIME.index("def _market_regime_usa_reconcile_position_state(")
        end = RUNTIME.index("\ndef _market_regime_usa_direction_priority(", start)
        reconciler = RUNTIME[start:end]
        self.assertIn("if not preserve_confirmed_flip:", reconciler)
        self.assertIn("일반 청산 후 새 독립 진입 신호 대기", reconciler)

    def test_stale_reversal_target_is_cancelled_before_sell_when_live_direction_changes(self):
        market_state = {
            "pending_flip_direction": "BEARISH",
            "pending_flip_reason": "AUTO_ON_ACCOUNT_DIRECTION_RECONCILE",
            "pending_flip_signal_key": "old-bearish-signal",
            "pending_flip_source_key": "old-source",
            "pending_flip_source_timestamp": 123.0,
            "pending_flip_confirmed": True,
            "candidate_direction": "BEARISH",
            "candidate_count": 2,
            "usa_position_state": {
                "state": "HOLD_SOXL",
                "held_ticker": "SOXL",
                "exit_pending": True,
                "exit_reason": "AUTO_ON_ACCOUNT_DIRECTION_RECONCILE",
                "exit_signal_key": "old-bearish-signal",
                "exit_source_key": "old-source",
                "exit_source_timestamp": 123.0,
            },
        }
        state = {
            "positions": {
                "USA": {
                    "ticker": "SOXL",
                    "exit_requested": True,
                    "exit_reason": "AUTO_ON_ACCOUNT_DIRECTION_RECONCILE",
                    "exit_source": "DECISION_ENGINE",
                    "last_order_attempt_ts": 999.0,
                }
            },
            "pending_orders": {"USA": None},
        }

        self.assertTrue(_market_regime_cancel_stale_usa_pending_flip(
            "USA", "BULLISH", market_state, state
        ))
        self.assertEqual(market_state["pending_flip_direction"], "")
        self.assertFalse(market_state["pending_flip_confirmed"])
        self.assertFalse(market_state["usa_position_state"]["exit_pending"])
        self.assertEqual(market_state["usa_position_state"]["state"], "HOLD_SOXL")
        self.assertFalse(state["positions"]["USA"]["exit_requested"])
        self.assertEqual(state["positions"]["USA"]["ticker"], "SOXL")

    def test_stale_reversal_cancellation_preserves_in_flight_order(self):
        market_state = {
            "pending_flip_direction": "BEARISH",
            "pending_flip_reason": "OLD_REVERSAL",
            "pending_flip_confirmed": True,
        }
        state = {
            "positions": {
                "USA": {
                    "ticker": "SOXL",
                    "exit_requested": True,
                    "exit_reason": "OLD_REVERSAL",
                }
            },
            "pending_orders": {"USA": {"side": "SELL", "status": "SUBMITTING"}},
        }

        self.assertTrue(_market_regime_cancel_stale_usa_pending_flip(
            "USA", "BULLISH", market_state, state
        ))
        self.assertEqual(market_state["pending_flip_direction"], "BEARISH")
        self.assertTrue(state["positions"]["USA"]["exit_requested"])

    def test_stale_reversal_cancellation_does_not_clear_independent_stop_exit(self):
        market_state = {
            "pending_flip_direction": "BEARISH",
            "pending_flip_reason": "OLD_REVERSAL",
            "pending_flip_confirmed": True,
        }
        state = {
            "positions": {
                "USA": {
                    "ticker": "SOXL",
                    "exit_requested": True,
                    "exit_reason": "STOP_LOSS",
                    "exit_source": "RISK",
                }
            },
            "pending_orders": {"USA": None},
        }

        self.assertTrue(_market_regime_cancel_stale_usa_pending_flip(
            "USA", "BULLISH", market_state, state
        ))
        self.assertEqual(market_state["pending_flip_direction"], "")
        self.assertTrue(state["positions"]["USA"]["exit_requested"])
        self.assertEqual(state["positions"]["USA"]["exit_reason"], "STOP_LOSS")


if __name__ == "__main__":
    unittest.main()
