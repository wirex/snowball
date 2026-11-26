import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "server.py").read_text(encoding="utf-8")


class TestManualPositionGuard(unittest.TestCase):
    def test_manual_and_man_are_identical_aliases_and_default_off(self):
        self.assertIn('elif cmd in ("/manual", "/man"):', SOURCE)
        self.assertIn('"MANUAL_TRADING_ENABLED": False', SOURCE)
        self.assertIn('LIVE_CONFIG["MANUAL_TRADING_ENABLED"] = manual_arg == "on"', SOURCE)

    def test_b_lev_and_inv_are_separate_from_legacy_buy_aliases(self):
        self.assertIn('elif cmd == "/b":', SOURCE)
        self.assertIn('elif cmd in ["/bu", "/buy"]:', SOURCE)
        self.assertIn('parts[1].lower() not in ("lev", "inv")', SOURCE)

    def test_b_uses_maximum_orderable_amount_and_requires_manual_on(self):
        start = SOURCE.index('elif cmd == "/b":')
        end = SOURCE.index('elif cmd in ["/bu", "/buy"]:', start)
        block = SOURCE[start:end]
        self.assertIn('MANUAL_TRADING_ENABLED', block)
        self.assertIn('reserve_cash=0.0', block)
        self.assertIn('is_manual=True', block)
        self.assertIn('execute_buy(', block)

    def test_profit_pct_is_sheet_controlled_and_usa_stop_default_is_three(self):
        self.assertIn('"PROFIT_PCT": 0.0', SOURCE)
        self.assertIn('if "PROFIT_PCT" in row', SOURCE)
        self.assertIn('"HARD_STOP_PERCENT_USA": 3.00', SOURCE)
        self.assertIn('parse_num(row["HARD_STOP_PERCENT_USA"], 3.00)', SOURCE)

    def test_manual_positions_have_both_stop_and_profit_exit_rules(self):
        self.assertIn("def manual_position_guard_thread():", SOURCE)
        self.assertIn('if current_return <= -stop_loss_pct:', SOURCE)
        self.assertIn('elif current_return >= profit_pct:', SOURCE)
        self.assertIn('is_manual=True,', SOURCE)
        self.assertIn('pending_side": "SELL_SUBMITTING"', SOURCE)

    def test_guard_runs_independently_and_global_stop_skips_manual_tickers(self):
        self.assertIn('t_manual_guard.start()', SOURCE)
        self.assertIn('if ticker in _manual_guard_tickers:', SOURCE)
        self.assertIn('MANUAL_PROTECTED_TICKERS.add(ticker)', SOURCE)

    def test_loop_new_entries_are_temporarily_paused(self):
        self.assertIn('SOXL_LOOP_TEMP_DISABLED = True', SOURCE)
        self.assertIn('SOXL_LOOP_TEMP_DISABLED and not _has_active_cycle', SOURCE)
        self.assertIn('and not SOXL_LOOP_TEMP_DISABLED', SOURCE)

    def test_version_is_11_26_07(self):
        self.assertRegex(SOURCE, r'VERSION = "11\\.26\\.07"')


if __name__ == "__main__":
    unittest.main()
