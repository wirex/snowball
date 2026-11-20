import ast
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
HELPER = ROOT / "ema_primary_bos_manager.py"


def _tree_functions(source):
    tree = ast.parse(source)
    return {
        node.name: ast.get_source_segment(source, node)
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


class TestEMA20PrimarySafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.helper_source = HELPER.read_text(encoding="utf-8")
        cls.functions = _tree_functions(cls.source)
        cls.helper_functions = _tree_functions(cls.helper_source)

    def test_ema20_angle_confirm_engine_is_the_only_direction_authority(self):
        self.assertIn('MAIN_SIGNAL_SOURCE = "EMA20"', self.source)
        self.assertIn("EMA20_1M_5M_CONFIRM", self.source)
        self.assertNotIn("def _calculate_ema520_cross_1m(", self.source)
        calculate = self.functions["_calculate_ema20_1m_5m_confirm"]
        self.assertIn("classify_ema20_angle_direction(", calculate)
        self.assertIn('ewm(span=20', calculate)
        self.assertIn('"EMA20_1M_ANGLE_DEG"', calculate)
        self.assertIn('"EMA20_5M_ANGLE_DEG"', calculate)
        self.assertNotIn("EMA5_VALUE", calculate)
        self.assertNotIn("EMA10_VALUE", calculate)
        self.assertNotIn("EMA510_", calculate)
        self.assertNotIn("EMA520_CROSS_DIRECTION", calculate)
        self.assertNotIn("EMA10", calculate)
        self.assertNotIn("apply_5m_direction_backup(", calculate)

    def test_five_minute_ema20_is_built_without_bos_dependency(self):
        calculate = self.functions["_calculate_ema20_1m_5m_confirm"]
        start = calculate.index("# Build 5m candles directly")
        end = calculate.index("# A trade direction exists only", start)
        confirmation_builder = calculate[start:end]
        self.assertIn('groupby("_bucket", sort=True)', confirmation_builder)
        self.assertIn('grouped_5m["count"].ge(5)', confirmation_builder)
        self.assertIn('grouped_5m["last_ts"].dt.minute.mod(5).eq(4)', confirmation_builder)
        self.assertNotIn("_evaluate_5m_swing_bos(", confirmation_builder)
        self.assertIn("_evaluate_5m_swing_bos(", calculate[end:])

    def test_bos_choch_manager_is_exit_only_and_never_selects_opposite_side(self):
        actions = self.helper_functions["resolve_ema_primary_bos_actions"]
        self.assertIn("countertrend_structure_observation", actions)
        self.assertIn("choch_observation", actions)
        self.assertIn("bos_exit_only", actions)
        self.assertIn("ema_entry = bool(", actions)
        self.assertIn("not bos_exit_only", actions)
        self.assertIn('"BOS_EXIT_ONLY"', self.source)
        execute = self.functions["execute_decision"]
        self.assertIn("if exit_only:", execute)
        self.assertIn("opposite BUY skipped", self.source)

    def test_direction_event_state_is_keyed_to_ema20_confirm_engine(self):
        updater = self.helper_functions["update_final_direction_event_state"]
        self.assertIn('"EMA20_1M_5M_CONFIRM"', updater)
        self.assertIn("EMA20_1M_5M_CONFIRM_ONLY", updater)
        self.assertIn("EMA20_ANGLE_CONFIRM", updater)
        self.assertIn("allow_structural_direction=False", self.source)
        self.assertIn(
            'direction_event_source=str(quant_result.get("DIRECTION_EVENT_SOURCE") or "EMA20_1M_5M_CONFIRM")',
            self.source,
        )

    def test_neutral_result_cannot_be_replaced_by_old_saved_final_direction(self):
        fallback_start = self.source.index("if not _gainz_new_signal_event:")
        fallback_end = self.source.index("\n            # ", fallback_start)
        fallback = self.source[fallback_start:fallback_end]
        self.assertIn('new_signal = "NEUTRAL"', fallback)
        self.assertNotIn("prev_signal", fallback)
        final_start = self.source.index("_ema_final_direction = normalize_bos_direction(")
        final_end = self.source.index("_bos_observer_direction = normalize_bos_direction(", final_start)
        final_selection = self.source[final_start:final_end]
        self.assertIn('_ema_final_direction = "NEUTRAL"', final_selection)
        self.assertNotIn("prev_signal", final_selection)

    def test_stop_loss_and_single_position_verified_switch_remain(self):
        self.assertIn("def stop_loss_thread(", self.source)
        execute = self.functions["execute_decision"]
        self.assertIn("MANUAL_PROTECTED_TICKERS", execute)
        self.assertIn('if _sell_verify_status != "SOLD":', execute)
        self.assertIn("buy_ok = execute_buy(", execute)
        sell_index = execute.index('if _sell_verify_status != "SOLD":')
        buy_index = execute.index("buy_ok = execute_buy(", sell_index)
        self.assertLess(sell_index, buy_index)

    def test_whipsaw_protection_respects_max_daily_trades_and_auto_off(self):
        self.assertIn("update_ema_whipsaw_state(", self.source)
        self.assertIn('max_daily_trades=int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 10) or 10)', self.source)
        liquidation = self.functions["_force_ema_whipsaw_auto_off_and_liquidate"]
        self.assertIn("is_observation_mode()", liquidation)
        calls = [
            node for node in ast.walk(_function_ast(self.source, "_force_ema_whipsaw_auto_off_and_liquidate"))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "execute_order"
        ]
        self.assertTrue(calls)
        for call in calls:
            kwargs = {kw.arg: kw.value for kw in call.keywords}
            self.assertIsInstance(kwargs.get("is_manual"), ast.Constant)
            self.assertIs(kwargs["is_manual"].value, False)
            self.assertIsInstance(kwargs.get("is_market_close"), ast.Constant)
            self.assertIs(kwargs["is_market_close"].value, False)

    def test_legacy_external_ai_pipeline_remains_removed(self):
        self.assertNotRegex(self.source, re.compile(r"vertex|gemini", re.IGNORECASE))
        self.assertNotIn("def run_local_ai_brain(", self.source)
        self.assertNotIn('elif cmd in ["/ai"]:', self.source)


def _function_ast(source, name):
    tree = ast.parse(source)
    return next(
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    )


if __name__ == "__main__":
    unittest.main()
