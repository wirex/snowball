"""Regression checks for USA BOS direction transitions and KIS holding adoption."""
from pathlib import Path
import unittest

from market_regime_runtime import _market_regime_usa_transition_action

ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
REGIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
STRATEGY = (ROOT / "trading_strategy.py").read_text(encoding="utf-8")


class USADirectionalAccountAdoptionTests(unittest.TestCase):
    def test_version_is_current(self):
        server_version_line = next(
            line for line in SERVER.splitlines() if line.startswith('VERSION = "')
        )
        version = server_version_line.split('"')[1]
        self.assertEqual(version, "1.01.04")
        self.assertIn(f"# Version: {version}", SERVER.splitlines()[:10])
        self.assertIn(f'VERSION = "{version}"', STRATEGY)

    def test_bos_direction_maps_to_open_hold_flip_and_wait(self):
        cases = (
            ("", "WAIT", "WAIT"),
            ("", "BULLISH", "OPEN"),
            ("", "BEARISH", "OPEN"),
            ("BULLISH", "BULLISH", "HOLD"),
            ("BULLISH", "WAIT", "WAIT"),
            ("BULLISH", "BEARISH", "FLIP"),
            ("BEARISH", "BEARISH", "HOLD"),
            ("BEARISH", "WAIT", "WAIT"),
            ("BEARISH", "BULLISH", "FLIP"),
        )
        for held, current, expected in cases:
            with self.subTest(held=held, current=current):
                self.assertEqual(
                    _market_regime_usa_transition_action(held, current),
                    expected,
                )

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
        self.assertIn("last_result_direction", helper)
        self.assertIn("ticker != expected_ticker", helper)

    def test_auto_adopts_opposite_account_holding_including_manual_positions(self):
        start = SERVER.index("def _daily_single_trade_adopt_opposite_account_holding(")
        end = SERVER.index("def _daily_single_trade_adopt_legacy_position(", start)
        helper = SERVER[start:end]
        self.assertNotIn("is_observation_mode()", helper)
        self.assertIn('opposite_ticker = USA_INV if direction == "BULLISH" else USA_LEV', helper)
        self.assertIn('_decision_engine_holding_qty("USA", holdings, opposite_ticker)', helper)
        self.assertNotIn('opposite_ticker in manual_tickers or opposite_ticker in protected_tickers', helper)
        self.assertIn('"account_adopted_opposite": True', helper)
        self.assertIn('state["positions"]["USA"] = position', helper)

    def test_opposite_existing_etf_blocks_reverse_buy_until_exit_is_reconciled(self):
        start = SERVER.index("def _daily_single_trade_submit_buy(")
        end = SERVER.index("# ==============================================================================\n# 11.30.12", start)
        helper = SERVER[start:end]
        self.assertIn('opposite_ticker = USA_INV if ticker == USA_LEV else USA_LEV', helper)
        self.assertIn("청산/잔고 확인 전", helper)
        self.assertIn("return False", helper)

    def test_account_mismatch_exit_preempts_the_normal_bos_flip_router(self):
        helper_start = REGIME.index("def _market_regime_auto_on_mismatch_exit(")
        helper_end = REGIME.index("\ndef ", helper_start + 10)
        helper = REGIME[helper_start:helper_end]
        self.assertIn('"_AUTO_ON_POSITION_RECONCILE_PENDING"', helper)
        self.assertIn("_daily_single_trade_adopt_opposite_account_holding(", helper)
        self.assertIn("_daily_single_trade_adopt_matching_account_holding(", helper)
        self.assertIn("_decision_engine_process_exit(", helper)
        self.assertIn("pending_orders", helper)

        apply_start = REGIME.index("def _market_regime_apply_direction(")
        apply_end = REGIME.index("\ndef ", apply_start + 10)
        apply = REGIME[apply_start:apply_end]
        self.assertLess(
            apply.index("_market_regime_auto_on_mismatch_exit("),
            apply.index("transition_action = _market_regime_usa_transition_action("),
        )
        self.assertIn('direction_algorithm == "USA_BOS_3M_ONLY_V1"', apply)
        self.assertIn("bos_only_event", apply)

    def test_regime_adopts_opposite_holding_before_same_direction_adoption(self):
        opposite = REGIME.index("_daily_single_trade_adopt_opposite_account_holding(")
        matching = REGIME.index("_daily_single_trade_adopt_matching_account_holding(", opposite)
        self.assertLess(opposite, matching)
        self.assertIn("_market_regime_usa_reconcile_position_state(", REGIME)

    def test_same_direction_holdings_are_adopted_before_new_position_logic(self):
        self.assertIn("_daily_single_trade_adopt_matching_account_holding(", REGIME)
        self.assertIn("ACCOUNT_DIRECTION_MATCH", SERVER)


if __name__ == "__main__":
    unittest.main()
