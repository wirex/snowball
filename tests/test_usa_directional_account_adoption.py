"""Regression checks for USA strong-regime entries and matching account adoption."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
REGIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
DECISION = (ROOT / "decision_engine.py").read_text(encoding="utf-8")


class USADirectionalAccountAdoptionTests(unittest.TestCase):
    def test_version_is_current(self):
        self.assertIn('VERSION = "11.30.41"', SERVER)
        self.assertIn('# Version: 11.30.41', SERVER.splitlines()[:10])
        self.assertIn('VERSION = "11.30.41"', DECISION)

    def test_usa_strong_direction_thresholds_are_symmetric(self):
        self.assertIn('"strong_bullish_threshold": 35.0', DECISION)
        self.assertIn('"strong_bearish_threshold": -35.0', DECISION)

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

    def test_opposite_existing_etf_is_ignored_not_a_duplicate_buy_blocker(self):
        start = SERVER.index("def _daily_single_trade_submit_buy(")
        end = SERVER.index("# ==============================================================================\n# 11.30.12", start)
        helper = SERVER[start:end]
        self.assertIn('blocking_holdings = (', helper)
        self.assertIn('{ticker: held.get(ticker, 0)}', helper)
        self.assertIn('opposite_ticker = USA_INV if ticker == USA_LEV else USA_LEV', helper)
        self.assertIn('자동 인수·청산하지 않고 무시합니다', helper)

    def test_usa_weak_and_neutral_regimes_cash_out_and_strong_regimes_hold(self):
        self.assertIn('if direction == held_direction and _market_regime_usa_strong_direction(result, held_direction):', REGIME)
        self.assertIn('else "CASH"', REGIME)
        self.assertIn('pending_flip == "CASH"', REGIME)
        self.assertIn('USA_WEAK_REGIME_TO_CASH', REGIME)
        self.assertIn('New USA positions are opened only in a strong regime', REGIME)

    def test_same_direction_holdings_are_adopted_before_new_position_logic(self):
        self.assertIn('_daily_single_trade_adopt_matching_account_holding(', REGIME)
        self.assertIn('ACCOUNT_DIRECTION_MATCH', SERVER)


if __name__ == "__main__":
    unittest.main()
