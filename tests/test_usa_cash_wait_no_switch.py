import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class UsaCashWaitNoSwitchIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")

    def test_buy_entry_path_requires_explicit_usa_context_and_allow_risk(self):
        start = self.runtime.index("def _market_regime_try_buy(")
        end = self.runtime.index("\ndef _market_regime_usa_transition_action(", start)
        source = self.runtime[start:end]
        self.assertIn("usa_active_entry_context", source)
        self.assertIn('risk.get("status") or "").upper() != "ALLOW"', source)
        self.assertIn("usa_can_enter_after_exit", source)

    def test_usa_strategy_candidates_share_the_loss_prevention_gate(self):
        str_start = self.runtime.index("def _market_regime_usa_steady_trend_reversal_snapshot(")
        str_end = self.runtime.index("\ndef _market_regime_usa_rapid_move_snapshot(", str_start)
        rapid_start = self.runtime.index("def _market_regime_usa_rapid_move_snapshot(")
        rapid_end = self.runtime.index("\ndef _market_regime_usa_rapid_move_strategy_signal(", rapid_start)
        adapter_start = self.runtime.index("def _market_regime_usa_rapid_move_strategy_signal(")
        adapter_end = self.runtime.index("\ndef _market_regime_usa_rapid_clear_pending_if_accepted(", adapter_start)
        self.assertIn("evaluate_usa_entry_risk", self.runtime[str_start:str_end])
        self.assertIn("evaluate_usa_entry_risk", self.runtime[rapid_start:rapid_end])
        self.assertIn('"entry_risk":', self.runtime[adapter_start:adapter_end])

    def test_usa_flash_and_reversal_paths_do_not_buy_the_other_etf(self):
        start = self.runtime.index("def _market_regime_flash_flip_action(")
        end = self.runtime.index("\ndef _market_regime_usa_flash_crash_snapshot(", start)
        source = self.runtime[start:end]
        usa_start = source.index('if mode == "USA":')
        kor_start = source.index("# An old adverse KOR ETF")
        usa_path = source[usa_start:kor_start]
        self.assertIn("CASH_WAIT", usa_path)
        self.assertNotIn("_market_regime_try_buy(", usa_path)

        adapter_start = self.runtime.index("def _market_regime_apply_usa_strategy_signal(")
        adapter_end = self.runtime.index("\ndef _market_regime_apply_usa_vertex_detection(", adapter_start)
        adapter = self.runtime[adapter_start:adapter_end]
        self.assertIn("usa_prepare_exit(", adapter)
        self.assertIn('market_state["pending_flip_direction"] = ""', adapter)
        self.assertIn("WAITING_FOR_INDEPENDENT_POST_EXIT_SIGNAL", (ROOT / "usa_position_state.py").read_text(encoding="utf-8"))

    def test_strategy_adapter_does_not_infer_cash_from_ledger_absence_alone(self):
        start = self.runtime.index("def _market_regime_apply_usa_strategy_signal(")
        end = self.runtime.index("\ndef _market_regime_apply_usa_vertex_detection(", start)
        adapter = self.runtime[start:end]
        self.assertIn("if reconciled_ticker:", adapter)
        self.assertIn("else:\n        # A missing ledger position alone is NOT proof of CASH_WAIT.", adapter)
        self.assertIn("_market_regime_usa_reconcile_position_state(", self.runtime)

    def test_actual_flat_state_is_reconciled_each_usa_tick(self):
        helper = self.runtime.index("def _market_regime_usa_reconcile_position_state(")
        tick = self.runtime.index("def _market_regime_usa_tick(")
        tick_end = self.runtime.index("\ndef usa_market_regime_thread(", tick)
        self.assertLess(helper, tick)
        self.assertIn("_market_regime_usa_reconcile_position_state(", self.runtime[tick:tick_end])
        self.assertIn('market_state["last_vertex_entry_direction"] = ""', self.runtime)

    def test_cash_wait_requires_fresh_kis_verification_of_both_etfs(self):
        start = self.runtime.index("def _market_regime_usa_reconcile_position_state(")
        end = self.runtime.index("\ndef _market_regime_usa_tick(", start)
        reconciler = self.runtime[start:end]
        self.assertIn('_decision_engine_market_holdings("USA")', reconciler)
        self.assertIn('_decision_engine_holding_qty("USA", holdings, "SOXL")', reconciler)
        self.assertIn('_decision_engine_holding_qty("USA", holdings, "SOXS")', reconciler)
        self.assertIn('broker_flat_verified_at', reconciler)
        self.assertIn('age_sec > 90.0', (ROOT / "account_runtime.py").read_text(encoding="utf-8"))

    def test_usa_buy_still_checks_broker_holdings_for_both_pair_sides(self):
        start = self.server.index("def _daily_single_trade_submit_buy(")
        end = self.server.index("\ndef ", start + 10)
        source = self.server[start:end]
        self.assertIn("_decision_engine_market_holdings", source)
        self.assertIn("opposite_ticker", source)
        self.assertIn("DAILY_SINGLE_TRADE_OPPOSITE_HOLDING_BLOCK", source)


if __name__ == "__main__":
    unittest.main()
