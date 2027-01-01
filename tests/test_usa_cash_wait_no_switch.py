"""Regression tests for USA BOS entries, verified-flat CASH_WAIT, and pair-side safety."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class UsaCashWaitNoSwitchIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.strategy = (ROOT / "trading_strategy.py").read_text(encoding="utf-8")

    def test_buy_entry_path_requires_explicit_usa_context_and_allow_risk(self):
        start = self.runtime.index("def _market_regime_try_buy(")
        end = self.runtime.index("\ndef _market_regime_usa_transition_action(", start)
        source = self.runtime[start:end]
        self.assertIn("usa_active_entry_context", source)
        self.assertIn('risk.get("status") or "").upper() != "ALLOW"', source)
        self.assertIn("usa_can_enter_after_exit", source)

    def test_bos_is_the_only_direction_authority_and_entry_risk_is_separate(self):
        self.assertIn('"official_direction_confirmation": "BOS_ONLY"', self.strategy)
        self.assertIn("bos_reference = _bos_snapshot(bars_3m)", self.strategy)
        self.assertIn("direction = bos_direction", self.strategy)
        self.assertNotIn("direction = ema_direction", self.strategy)
        self.assertNotIn("direction = etf_direction", self.strategy)
        self.assertIn("evaluate_usa_entry_risk", self.runtime)
        self.assertIn("_market_regime_strategy_entry_allowed(", self.runtime)
        self.assertIn("_market_regime_try_buy(", self.runtime)

    def test_usa_flash_and_reversal_paths_do_not_buy_the_other_etf(self):
        start = self.runtime.index("def _market_regime_flash_flip_action(")
        end = self.runtime.index("\ndef _market_regime_usa_flash_crash_snapshot(", start)
        source = self.runtime[start:end]
        usa_start = source.index('if mode == "USA":')
        kor_start = source.index("# An old adverse KOR ETF")
        usa_path = source[usa_start:kor_start]
        self.assertIn("CASH_WAIT", usa_path)
        self.assertNotIn("_market_regime_try_buy(", usa_path)
        self.assertIn("usa_prepare_exit(", usa_path)
        self.assertIn("신규 진입 보류", usa_path)
        self.assertIn("새로운 완료 3분봉 BOS 신호 대기", usa_path)

    def test_direction_router_does_not_infer_cash_from_missing_internal_position(self):
        start = self.runtime.index("def _market_regime_apply_direction(")
        end = self.runtime.index("\ndef ", start + 10)
        adapter = self.runtime[start:end]
        self.assertIn("_decision_engine_trade_state_load()", adapter)
        self.assertIn("_account_adopt_startup_strategy_holding", adapter)
        self.assertIn("pending_orders", adapter)
        self.assertIn("_market_regime_usa_reconcile_position_state(", adapter)
        self.assertIn("_decision_engine_market_holdings", self.runtime)

    def test_actual_flat_state_is_reconciled_each_usa_tick(self):
        helper = self.runtime.index("def _market_regime_usa_reconcile_position_state(")
        tick = self.runtime.index("def _market_regime_usa_tick(")
        tick_end = self.runtime.index("\ndef usa_market_regime_thread(", tick)
        self.assertLess(helper, tick)
        self.assertIn("_market_regime_usa_reconcile_position_state(", self.runtime[tick:tick_end])
        self.assertIn('market_state["usa_position_state"]', self.runtime[helper:tick])

    def test_cash_wait_requires_fresh_kis_verification_of_both_etfs(self):
        start = self.runtime.index("def _market_regime_usa_reconcile_position_state(")
        end = self.runtime.index("\ndef _market_regime_usa_tick(", start)
        reconciler = self.runtime[start:end]
        self.assertIn('_decision_engine_market_holdings("USA")', reconciler)
        self.assertIn('_decision_engine_holding_qty("USA", holdings, "SOXL")', reconciler)
        self.assertIn('_decision_engine_holding_qty("USA", holdings, "SOXS")', reconciler)
        self.assertIn("broker_flat_verified_at", reconciler)
        self.assertIn("age_sec", (ROOT / "account_runtime.py").read_text(encoding="utf-8"))

    def test_usa_buy_still_checks_broker_holdings_for_both_pair_sides(self):
        start = self.server.index("def _daily_single_trade_submit_buy(")
        end = self.server.index("\ndef ", start + 10)
        source = self.server[start:end]
        self.assertIn("_decision_engine_market_holdings", source)
        self.assertIn("opposite_ticker", source)
        self.assertIn("DAILY_SINGLE_TRADE_OPPOSITE_HOLDING_BLOCK", source)


if __name__ == "__main__":
    unittest.main()
