"""Regression checks for USA direction transitions and matching account adoption."""
from pathlib import Path
import unittest

from market_regime_runtime import (
    _market_regime_exit_request_matches,
    _market_regime_usa_neutral_confirmation,
    _market_regime_usa_transition_action,
)

ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
REGIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
DECISION = (ROOT / "decision_engine.py").read_text(encoding="utf-8")


class USADirectionalAccountAdoptionTests(unittest.TestCase):
    def test_version_is_current(self):
        server_version_line = next(
            line for line in SERVER.splitlines() if line.startswith('VERSION = "')
        )
        version = server_version_line.split('"')[1]
        version_parts = version.split(".")
        self.assertEqual(len(version_parts), 3)
        self.assertTrue(all(part.isdigit() for part in version_parts))
        self.assertIn(f'VERSION = "{version}"', DECISION)
        self.assertIn(f'VERSION = "{version}"', SERVER)
        self.assertIn(f"# Version: {version}", SERVER.splitlines()[:10])

    def test_usa_transition_actions_match_neutral_wait_and_directional_flip(self):
        cases = (
            ("", "NEUTRAL", "WAIT"),
            ("", "BULLISH", "OPEN"),
            ("", "BEARISH", "OPEN"),
            ("BULLISH", "BULLISH", "HOLD"),
            ("BULLISH", "NEUTRAL", "WAIT"),
            ("BULLISH", "BEARISH", "FLIP"),
            ("BEARISH", "BEARISH", "HOLD"),
            ("BEARISH", "NEUTRAL", "WAIT"),
            ("BEARISH", "BULLISH", "FLIP"),
        )
        for held, current, expected in cases:
            with self.subTest(held=held, current=current):
                self.assertEqual(
                    _market_regime_usa_transition_action(held, current),
                    expected,
                )

    def test_neutral_exit_alert_can_be_deduplicated_after_request_is_saved(self):
        reason = "MARKET_REGIME_NEUTRAL_SCORE_DETERIORATION"
        self.assertFalse(_market_regime_exit_request_matches(None, reason))
        self.assertFalse(_market_regime_exit_request_matches(
            {"exit_requested": False, "exit_reason": reason}, reason
        ))
        self.assertTrue(_market_regime_exit_request_matches(
            {"exit_requested": True, "exit_reason": reason}, reason
        ))
        self.assertFalse(_market_regime_exit_request_matches(
            {"exit_requested": True, "exit_reason": "OTHER_EXIT"}, reason
        ))

        self.assertIn("_market_regime_exit_request_matches(", REGIME)
        self.assertIn('neutral_exit_reason = "MARKET_REGIME_NEUTRAL_SCORE_DETERIORATION"', REGIME)

    def test_pending_flip_neutral_requires_two_consecutive_fresh_samples(self):
        state = {"candidate_direction": "", "candidate_count": 0}
        self.assertFalse(_market_regime_usa_neutral_confirmation(state, 2))
        self.assertEqual(state["candidate_direction"], "NEUTRAL")
        self.assertEqual(state["candidate_count"], 1)

        self.assertTrue(_market_regime_usa_neutral_confirmation(state, 2))
        self.assertEqual(state["candidate_count"], 2)

        # A different candidate breaks the pending-flip neutral sequence and starts at 1.
        state["candidate_direction"] = "BEARISH"
        state["candidate_count"] = 1
        self.assertFalse(_market_regime_usa_neutral_confirmation(state, 2))
        self.assertEqual(state["candidate_count"], 1)

    def test_account_adoption_uses_only_same_direction_etf_and_real_average_cost(self):
        start = SERVER.index("def _daily_single_trade_adopt_matching_account_holding(")
        end = SERVER.index("def _daily_single_trade_adopt_legacy_position(", start)
        helper = SERVER[start:end]
        self.assertIn('ticker = USA_LEV if direction == "BULLISH" else USA_INV', helper)
        self.assertIn('_decision_engine_holding_qty("USA", holdings, ticker)', helper)
        self.assertIn('info.get("avg_price")', helper)
        self.assertIn('"account_adopted": True', helper)
        self.assertIn("opposite-direction ETF", helper)

    def test_legacy_usa_holding_migration_checks_current_regime_direction(self):
        start = SERVER.index("def _daily_single_trade_adopt_legacy_position(")
        end = SERVER.index("def _decision_engine_poll_positions(", start)
        helper = SERVER[start:end]
        self.assertIn('last_result_direction', helper)
        self.assertIn('ticker != expected_ticker', helper)

    def test_auto_adopts_opposite_account_holding_and_keeps_manual_protection(self):
        start = SERVER.index("def _daily_single_trade_adopt_opposite_account_holding(")
        end = SERVER.index("def _daily_single_trade_adopt_legacy_position(", start)
        helper = SERVER[start:end]
        self.assertNotIn("is_observation_mode()", helper)
        self.assertIn('opposite_ticker = USA_INV if direction == "BULLISH" else USA_LEV', helper)
        self.assertIn('_decision_engine_holding_qty("USA", holdings, opposite_ticker)', helper)
        self.assertIn('opposite_ticker in manual_tickers or opposite_ticker in protected_tickers', helper)
        self.assertIn('"account_adopted_opposite": True', helper)
        self.assertIn('state["positions"]["USA"] = position', helper)

    def test_opposite_existing_etf_blocks_reverse_buy_until_exit_is_reconciled(self):
        start = SERVER.index("def _daily_single_trade_submit_buy(")
        end = SERVER.index("# ==============================================================================\n# 11.30.12", start)
        helper = SERVER[start:end]
        self.assertIn('opposite_ticker = USA_INV if ticker == USA_LEV else USA_LEV', helper)
        self.assertIn('청산/잔고 확인 전', helper)
        self.assertIn("return False", helper)
        self.assertNotIn('자동 인수·청산하지 않고 무시합니다', helper)

    def test_auto_on_mismatch_exit_preempts_normal_two_sample_flip(self):
        start = REGIME.index("def _market_regime_auto_on_mismatch_exit(")
        end = REGIME.index("def _market_regime_usa_neutral_confirmation(", start)
        helper = REGIME[start:end]
        self.assertIn('"_AUTO_ON_POSITION_RECONCILE_PENDING"', helper)
        self.assertNotIn("is_observation_mode()", helper)
        self.assertIn('status in {"READY", "PARTIAL"}', helper)
        self.assertIn("_daily_single_trade_adopt_opposite_account_holding(", helper)
        self.assertIn("_daily_single_trade_adopt_matching_account_holding(", helper)
        self.assertIn("if target_qty > 0:", helper)
        self.assertIn("_decision_engine_process_exit(mode, ticker, reason, now_kst)", helper)
        self.assertIn("AUTO_ON_OPPOSITE_HOLDING_EXIT", helper)
        self.assertIn("grace_remaining > 0.0", helper)
        self.assertIn("180.0 - grace_elapsed", helper)
        self.assertIn('"pending_flip_reason"', helper)
        self.assertIn('"AUTO_ON_ACCOUNT_DIRECTION_RECONCILE"', helper)
        self.assertIn("pending_orders", helper)

        apply_start = REGIME.index("def _market_regime_apply_direction(")
        apply_end = REGIME.index("def _market_regime_kor_result(", apply_start)
        apply_block = REGIME[apply_start:apply_end]
        check_at = apply_block.index("_market_regime_auto_on_mismatch_exit(")
        normal_flip_at = apply_block.index("transition_action = _market_regime_usa_transition_action(")
        self.assertLess(check_at, normal_flip_at)

        strategy_apply_start = REGIME.index("def _market_regime_apply_usa_strategy_signal(")
        strategy_apply_end = REGIME.index("def _market_regime_apply_usa_vertex_detection(", strategy_apply_start)
        strategy_adapter = REGIME[strategy_apply_start:strategy_apply_end]
        grace_at = strategy_adapter.index("_market_regime_auto_on_mismatch_exit(")
        reversal_at = strategy_adapter.index("direction_reversal = bool(")
        reversal_gate = strategy_adapter[reversal_at:strategy_adapter.index("should_exit =", reversal_at)]
        self.assertIn("is_rapid_move_signal", reversal_gate)
        self.assertIn("_market_regime_usa_vertex_is_direction_reversal(vertex)", reversal_gate)
        self.assertLess(grace_at, reversal_at)
        self.assertIn('auto_reconcile_pending.get("USA")', strategy_adapter)
        no_entry_start = strategy_adapter.index("if not entry_direction:")
        no_entry_end = strategy_adapter.index("    trade_result = {", no_entry_start)
        no_entry_branch = strategy_adapter[no_entry_start:no_entry_end]
        self.assertIn("AUTO_ON_ACCOUNT_DIRECTION_RECONCILE", no_entry_branch)
        self.assertIn("_market_regime_apply_direction(", no_entry_branch)
        self.assertIn('"USA", auto_flip_result', no_entry_branch)
        self.assertIn("now_kst=now_kst", no_entry_branch)
        self.assertIn("verified flat", no_entry_branch)

    def test_regime_adopts_opposite_account_holding_before_same_direction_adoption(self):
        opposite = REGIME.index("_daily_single_trade_adopt_opposite_account_holding(")
        matching = REGIME.index("_daily_single_trade_adopt_matching_account_holding(", opposite)
        self.assertLess(opposite, matching)
        self.assertNotIn("and not is_observation_mode()", REGIME)

    def test_usa_neutral_waits_and_only_opposite_direction_starts_a_flip(self):
        self.assertIn('transition_action = _market_regime_usa_transition_action(', REGIME)
        self.assertIn('if transition_action == "HOLD":', REGIME)
        self.assertIn('_market_regime_usa_neutral_confirmation(', REGIME)
        self.assertIn('MARKET_REGIME_NEUTRAL_SCORE_DETERIORATION', REGIME)
        self.assertIn('_market_regime_usa_neutral_score_exit_confirmation(', REGIME)
        self.assertIn('target = direction', REGIME)
        self.assertIn('if direction == "NEUTRAL":', REGIME)
        self.assertIn('if direction != pending_flip:', REGIME)
        self.assertNotIn('_market_regime_usa_strong_direction', REGIME)
        self.assertNotIn('USA_WEAK_REGIME_TO_CASH', REGIME)
        self.assertNotIn('else "CASH"', REGIME)

    def test_same_direction_holdings_are_adopted_before_new_position_logic(self):
        self.assertIn('_daily_single_trade_adopt_matching_account_holding(', REGIME)
        self.assertIn('ACCOUNT_DIRECTION_MATCH', SERVER)


if __name__ == "__main__":
    unittest.main()
