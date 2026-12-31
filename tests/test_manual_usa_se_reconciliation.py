from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ManualUsaSeReconciliationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.decision = (ROOT / "decision_engine.py").read_text(encoding="utf-8")
        cls.regime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.telegram = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")

    def test_main_source_version_is_12_31_05(self):
        self.assertIn('VERSION = "12.31.05"', self.server)
        self.assertIn('VERSION = "12.31.05"', self.decision)
        self.assertIn("# Version: 12.31.05", self.server.splitlines()[:10])

    def test_market_order_se_routes_sold_usa_strategy_tickers_to_reconciler(self):
        start = self.telegram.index('elif cmd in ["/se", "/sell"]:')
        end = self.telegram.index("# 🔄 스위칭: 전량 매도 후 lev/inv 매수", start)
        market_sell = self.telegram[start:end]
        self.assertIn("usa_strategy_sold_tickers.append", market_sell)
        self.assertIn("_market_regime_usa_reconcile_manual_sell", market_sell)
        self.assertIn("manual_exit_reconciler(usa_strategy_sold_tickers)", market_sell)

    def test_limit_se_routes_confirmed_usa_strategy_sell_to_reconciler(self):
        start = self.telegram.index('elif cmd in ["/se", "/sell"]:')
        end = self.telegram.index("# 🔄 스위칭: 전량 매도 후 lev/inv 매수", start)
        manual_sell = self.telegram[start:end]
        self.assertIn("manual_exit_reconciler([ticker])", manual_sell)
        self.assertIn('order_status == "PENDING"', manual_sell)

    def test_manual_sell_requires_fresh_verified_both_sides_flat(self):
        start = self.regime.index("def _market_regime_usa_reconcile_manual_sell(")
        end = self.regime.index(
            "\ndef _market_regime_usa_reconcile_position_state(", start
        )
        helper = self.regime[start:end]
        self.assertIn("_wait_for_fresh_account_balance", helper)
        self.assertIn('_decision_engine_market_holdings("USA")', helper)
        self.assertIn('_decision_engine_holding_qty("USA", holdings, "SOXL")', helper)
        self.assertIn('_decision_engine_holding_qty("USA", holdings, "SOXS")', helper)
        self.assertIn("if soxl_qty > 0 or soxs_qty > 0:", helper)
        self.assertIn('positions["USA"] = None', helper)
        self.assertIn("usa_prepare_exit(", helper)
        self.assertIn("usa_reconcile_position(", helper)
        self.assertIn('"last_trade_direction": ""', helper)
        self.assertIn('"pending_flip_direction": ""', helper)

    def test_manual_flat_reconciliation_does_not_submit_orders_and_is_exported(self):
        start = self.regime.index("def _market_regime_usa_reconcile_manual_sell(")
        end = self.regime.index(
            "\ndef _market_regime_usa_reconcile_position_state(", start
        )
        helper = self.regime[start:end]
        self.assertNotIn("execute_buy(", helper)
        self.assertNotIn("_market_regime_try_buy(", helper)
        installer = self.regime[self.regime.rindex("def install_market_regime_runtime("):]
        self.assertIn('"_market_regime_usa_reconcile_manual_sell"', installer)


if __name__ == "__main__":
    unittest.main()
