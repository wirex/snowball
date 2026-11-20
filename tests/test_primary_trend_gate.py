import ast
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
README = ROOT / "README.md"
HELPER = ROOT / "ema_primary_bos_manager.py"


def _function(tree, name):
    return next(
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    )


class EMA20PrimaryDirectionIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)
        cls.functions = {
            node.name: ast.get_source_segment(cls.source, node)
            for node in cls.tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        cls.helper_source = HELPER.read_text(encoding="utf-8")
        cls.helper_functions = {
            node.name: ast.get_source_segment(cls.helper_source, node)
            for node in ast.parse(cls.helper_source).body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

    def test_source_version_and_readme_match(self):
        line = next(
            line for line in self.source.splitlines()
            if line.startswith('VERSION = "')
        )
        version = line.split('"')[1]
        self.assertEqual(version, "11.20.09")
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])
        readme = README.read_text(encoding="utf-8")
        self.assertIn(f"Current version", readme)
        self.assertIn(f"**{version}**", readme)
        self.assertIn("EMA20_1M_5M_CONFIRM", readme)

    def test_only_ema20_1m_5m_engine_is_the_direction_authority(self):
        self.assertIn('MAIN_SIGNAL_SOURCE = "EMA20"', self.source)
        self.assertIn("def _calculate_ema20_1m_5m_confirm(", self.source)
        self.assertNotIn("def _calculate_ema520_cross_1m(", self.source)
        master = self.functions["master_quant_engine"]
        self.assertIn("_calculate_ema20_1m_5m_confirm(", master)
        calculate = self.functions["_calculate_ema20_1m_5m_confirm"]
        self.assertIn('engine_name = "EMA20_1M_5M_CONFIRM"', calculate)
        self.assertIn('"DIRECTION_EVENT_SOURCE": engine_name', calculate)
        self.assertNotIn("EMA5_VALUE", calculate)
        self.assertNotIn("EMA10_VALUE", calculate)
        self.assertNotIn("EMA510_", calculate)
        self.assertNotIn("EMA520_CROSS_DIRECTION", calculate)
        self.assertNotIn("EMA10", calculate)
        self.assertNotIn("golden", calculate.lower())
        self.assertNotIn("dead", calculate.lower())
        self.assertNotIn("apply_5m_direction_backup(", calculate)
        self.assertNotIn("update_30bar_swing_structure_state(", calculate)
        self.assertNotIn("SWING30", calculate)

    def test_both_timeframes_use_ema20_and_completed_candles(self):
        calculate = self.functions["_calculate_ema20_1m_5m_confirm"]
        self.assertGreaterEqual(calculate.count("span=20"), 2)
        self.assertIn("drop_forming_bar(", calculate)
        self.assertIn('groupby("_bucket", sort=True)', calculate)
        self.assertIn('count=("close", "count")', calculate)
        self.assertIn('last_ts=(" _ts", "max")'.replace(" ", ""), calculate.replace(" ", ""))
        self.assertIn('grouped_5m["count"].ge(5)', calculate)
        self.assertIn('grouped_5m["last_ts"].dt.minute.mod(5).eq(4)', calculate)
        self.assertIn('"EMA20_1M_ANGLE_DEG": angle_1m', calculate)
        self.assertIn('"EMA20_5M_ANGLE_DEG": angle_5m', calculate)
        self.assertIn('"EMA20_5M_CONFIRMED": confirmation_status == "CONFIRMED"', calculate)

    def test_direction_requires_both_angles_outside_neutral_band_and_same_side(self):
        calculate = self.functions["_calculate_ema20_1m_5m_confirm"]
        self.assertIn('if one_minute_ready and direction_1m == "NEUTRAL":', calculate)
        self.assertIn('confirmation_status = "NEUTRAL_1M_ANGLE"', calculate)
        self.assertIn('confirmation_status = "WAIT_5M_WARMUP"', calculate)
        self.assertIn('confirmation_status = "WAIT_5M_NEUTRAL"', calculate)
        self.assertIn('confirmation_status = "WAIT_5M_OPPOSITE"', calculate)
        self.assertIn('confirmation_status = "CONFIRMED"', calculate)
        self.assertIn('confirmed_direction = direction_1m', calculate)
        self.assertIn('"TREND_DIRECTION": confirmed_direction', calculate)
        self.assertIn('"FINAL_SIGNAL_DIRECTION": confirmed_direction', calculate)
        self.assertIn('"SIGNAL": confirmed_direction', calculate)

    def test_neutral_is_persisted_and_reentry_from_neutral_is_a_new_event(self):
        calculate = self.functions["_calculate_ema20_1m_5m_confirm"]
        self.assertIn('state["direction"] = confirmed_direction', calculate)
        self.assertIn('state["selected_direction"] = confirmed_direction', calculate)
        self.assertIn("selected_direction_changed = bool(confirmed_direction != previous_direction)", calculate)
        self.assertIn("and selected_direction_changed", calculate)
        self.assertIn("if selected_direction_changed:", calculate)
        self.assertIn('"EMA520_ACTIONABLE_DIRECTION_CHANGED": changed', calculate)

    def test_old_swing30_final_authority_config_is_not_active(self):
        self.assertNotIn('"SWING30_LOOKBACK_BARS"', self.source)
        self.assertNotIn('"SWING30_STRUCTURE_1M"', self.source)
        self.assertNotIn('quant_result.get("SWING30_FINAL_AUTHORITY", False)', self.source)
        # Old labels remain only in the Google Sheets legacy-input normalizer.
        self.assertIn('"SWING30_STRUCTURE_30"', self.source)
        self.assertIn('return "BOS_CHOCH_WATCH_5M"', self.source)

    def test_bos_choch_remain_separate_risk_management_observers(self):
        calculate = self.functions["_calculate_ema20_1m_5m_confirm"]
        self.assertIn("_evaluate_5m_swing_bos(", calculate)
        self.assertIn('"SWING_BOS_5M_DIRECTION": bos_5m.get("direction", "NEUTRAL")', calculate)
        self.assertIn('"SWING_BOS_5M_FILTER_ENABLED": False', calculate)
        manager = self.helper_functions["resolve_ema_primary_bos_actions"]
        self.assertIn("bos_exit_only", manager)
        self.assertIn("ema_entry", manager)
        self.assertNotIn("SWING30", manager)

    def test_main_loop_cannot_replace_neutral_with_previous_direction(self):
        self.assertIn(
            'quant_result.get("EMA20_FINAL_DIRECTION")',
            self.source,
        )
        fallback_start = self.source.index("if not _gainz_new_signal_event:")
        fallback_end = self.source.index("\n            # ", fallback_start)
        fallback = self.source[fallback_start:fallback_end]
        self.assertIn('new_signal = "NEUTRAL"', fallback)
        self.assertNotIn("prev_signal", fallback)
        final_start = self.source.index("_ema_final_direction = normalize_bos_direction(")
        final_end = self.source.index("_bos_observer_direction = normalize_bos_direction(", final_start)
        final_selection = self.source[final_start:final_end]
        self.assertIn('or quant_result.get("FINAL_SIGNAL_DIRECTION")', final_selection)
        self.assertIn('if _ema_final_direction not in ("BULLISH", "BEARISH"):', final_selection)
        self.assertIn('_ema_final_direction = "NEUTRAL"', final_selection)
        self.assertNotIn("prev_signal", final_selection)

    def test_neutral_execution_holds_position_and_never_defaults_to_inverse(self):
        execute = self.functions["execute_decision"]
        self.assertIn('if not exit_only and trigger_signal not in ("BULLISH", "BEARISH"):', execute)
        self.assertIn('"DIRECTION_NEUTRAL_HOLD"', execute)
        self.assertIn('elif trigger_signal not in ("BULLISH", "BEARISH"):', execute)
        self.assertIn('sell_positions = []', execute)
        self.assertIn('entry_signal = "NEUTRAL"', execute)

    def test_single_position_switch_still_verifies_sell_before_buy(self):
        execute = self.functions["execute_decision"]
        self.assertIn("sell_positions = [", execute)
        self.assertIn('if _sell_verify_status != "SOLD":', execute)
        self.assertIn("if opposite_qty > 0:", execute)
        self.assertIn("if target_qty > 0:", execute)
        self.assertIn("buy_ok = execute_buy(", execute)
        sell = execute.index("for sell_ticker, sell_info, sell_qty in sell_positions:")
        verified = execute.index('if _sell_verify_status != "SOLD":')
        buy = execute.index("buy_ok = execute_buy(", verified)
        self.assertLess(sell, verified)
        self.assertLess(verified, buy)

    def test_bos_exit_only_never_creates_opposite_buy(self):
        execute = self.functions["execute_decision"]
        self.assertIn("if exit_only:", execute)
        self.assertIn('"| opposite BUY skipped"', self.source)
        self.assertIn("exit_only=True,", self.source)

    def test_whipsaw_and_auto_off_protections_remain(self):
        self.assertIn("update_ema_whipsaw_state(", self.source)
        self.assertIn('max_daily_trades=int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 10) or 10)', self.source)
        fn = self.functions["_force_ema_whipsaw_auto_off_and_liquidate"]
        self.assertIn("is_observation_mode()", fn)
        order_calls = [
            node for node in ast.walk(_function(self.tree, "_force_ema_whipsaw_auto_off_and_liquidate"))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "execute_order"
        ]
        self.assertTrue(order_calls)
        for call in order_calls:
            kwargs = {item.arg: item.value for item in call.keywords}
            self.assertIsInstance(kwargs.get("is_manual"), ast.Constant)
            self.assertIs(kwargs["is_manual"].value, False)
            self.assertIsInstance(kwargs.get("is_market_close"), ast.Constant)
            self.assertIs(kwargs["is_market_close"].value, False)


if __name__ == "__main__":
    unittest.main()
