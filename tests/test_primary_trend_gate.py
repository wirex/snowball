import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
README = ROOT / "README.md"


class PrimaryTrendGateIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)
        cls.functions = {
            node.name: ast.get_source_segment(cls.source, node)
            for node in cls.tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

    def test_actual_source_version_matches_runtime_banner(self):
        version_line = next(line for line in self.source.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])

    def test_primary_trend_uses_180_completed_minute_bars(self):
        self.assertIn('"PRIMARY_TREND_LOOKBACK_BARS": 180', self.source)
        self.assertIn('"PRIMARY_TREND_MIN_SLOPE_PCT": 0.30', self.source)
        self.assertIn('"PRIMARY_TREND_BREAK_CONFIRM_BARS": 3', self.source)
        calculate = self.functions["_calculate_ema520_cross_1m"]
        self.assertIn("update_primary_trend_state(", calculate)
        self.assertIn("list(closes.iloc[-(_primary_lookback + 1):])", calculate)
        self.assertIn("list(ema20.iloc[-(_primary_lookback + 1):])", calculate)

    def test_qualified_60bar_fast_reversal_is_wired_to_fresh_5m_bos(self):
        self.assertIn('"PRIMARY_TREND_FAST_REVERSAL_ENABLED": True', self.source)
        self.assertIn('"PRIMARY_TREND_FAST_SCORE_THRESHOLD": 8', self.source)
        self.assertIn('"PRIMARY_TREND_FAST_LOOKBACK_BARS": 60', self.source)
        self.assertIn('"PRIMARY_TREND_FAST_BREAK_BUFFER_PCT": 0.05', self.source)
        self.assertIn('"PRIMARY_TREND_FAST_CANDIDATE_MAX_AGE_BARS": 15', self.source)
        calculate = self.functions["_calculate_ema520_cross_1m"]
        self.assertIn("evaluate_primary_fast_reversal_60bar(", calculate)
        self.assertIn('bos_status=bos_5m.get("status", "WAIT")', calculate)
        self.assertIn('bos_new_event=bool(bos_5m.get("new_event", False))', calculate)
        self.assertIn('bos_price_action_override=bool(bos_5m.get("price_action_override", False))', calculate)
        self.assertIn("if _primary_fast_60bar_confirmed:", calculate)

    def test_short_countertrend_ema_is_not_the_selected_direction(self):
        calculate = self.functions["_calculate_ema520_cross_1m"]
        self.assertIn('_raw_ema_direction = _dir(direction)', calculate)
        self.assertIn('direction = _primary_direction', calculate)
        self.assertIn('"EMA520_RAW_DIRECTION":_raw_ema_direction', calculate)
        self.assertIn('"EMA520_CANDIDATE_DIRECTION":direction', calculate)
        self.assertIn('"EMA520_ACTIONABLE_DIRECTION_CHANGED":_actionable_direction_changed', calculate)

    def test_order_path_uses_actionable_direction_but_whipsaw_uses_raw_ema(self):
        self.assertIn(
            'quant_result.get("EMA520_ACTIONABLE_DIRECTION_CHANGED", quant_result.get("EMA520_DIRECTION_CHANGED", False))',
            self.source,
        )
        self.assertIn(
            'direction=quant_result.get("EMA520_RAW_DIRECTION", _ema_primary_direction)',
            self.source,
        )
        self.assertIn(
            'direction_changed=bool(quant_result.get("EMA520_DIRECTION_CHANGED", False))',
            self.source,
        )

    def test_primary_trend_state_is_saved_restored_and_market_scoped(self):
        save = self.functions["save_engine_state"]
        restore = self.functions["apply_saved_engine_state"]
        reset = self.functions["_reset_engine_session_for_mode"]
        self.assertIn('"PRIMARY_TREND_STATE": dict(', save)
        self.assertIn('saved.get("PRIMARY_TREND_STATE")', restore)
        self.assertIn('_primary_trend_states.pop(mode, None)', reset)
        self.assertIn('_primary_trend_map[mode] = dict(_saved_primary_trend)', restore)

    def test_previous_30_minute_raw_ema_hold_is_disabled(self):
        self.assertIn('"EMA520_MIN_DIRECTION_HOLD_MINUTES": 0', self.source)

    def test_readme_matches_current_version_and_policy(self):
        readme = README.read_text(encoding="utf-8")
        version_line = next(line for line in self.source.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertIn(f"Current source version is **{version}**", readme)
        self.assertIn("180-bar primary trend", readme)
        self.assertIn("same-side re-entry", readme)



    def test_execute_decision_uses_verified_single_position_switch(self):
        execute = self.functions["execute_decision"]
        self.assertIn('desired_ticker = (', execute)
        self.assertIn('sell_positions = [', execute)
        self.assertIn('if _sell_verify_status != "SOLD":', execute)
        self.assertIn('if opposite_qty > 0:', execute)
        self.assertIn('if target_qty > 0:', execute)
        self.assertIn('buy_ok = execute_buy(', execute)
        sell = execute.index('for sell_ticker, sell_info, sell_qty in sell_positions:')
        verification = execute.index('if _sell_verify_status != "SOLD":')
        buy = execute.index('buy_ok = execute_buy(', verification)
        self.assertLess(sell, verification)
        self.assertLess(verification, buy)

    def test_neutral_direction_holds_existing_position_and_cannot_default_to_inverse(self):
        execute = self.functions["execute_decision"]
        self.assertIn(
            'if not exit_only and trigger_signal not in ("BULLISH", "BEARISH"):',
            execute,
        )
        self.assertIn('"DIRECTION_NEUTRAL_HOLD"', execute)
        self.assertIn('elif trigger_signal not in ("BULLISH", "BEARISH"):', execute)
        self.assertIn('sell_positions = []', execute)
        self.assertIn('entry_signal = "NEUTRAL"', execute)

    def test_five_minute_bos_risk_exit_does_not_select_opposite_etf(self):
        execute = self.functions["execute_decision"]
        self.assertIn('if exit_only:', execute)
        self.assertIn("opposite BUY skipped", execute)
        self.assertIn('exit_only=True,', self.source)

if __name__ == "__main__":
    unittest.main()
