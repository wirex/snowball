import ast
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
README = ROOT / "README.md"
HELPER = ROOT / "ema_primary_bos_manager.py"
RUNTIME = ROOT / "runtime_loop.py"
ORDER_RUNTIME = ROOT / "order_execution_runtime.py"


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
        cls.runtime_source = RUNTIME.read_text(encoding="utf-8")
        cls.functions.update({
            node.name: ast.get_source_segment(cls.runtime_source, node)
            for node in ast.parse(cls.runtime_source).body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        })
        cls.order_source = ORDER_RUNTIME.read_text(encoding="utf-8")
        cls.functions.update({
            node.name: ast.get_source_segment(cls.order_source, node)
            for node in ast.parse(cls.order_source).body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        })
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
        self.assertEqual(version, "11.30.17")
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])
        readme = README.read_text(encoding="utf-8")
        self.assertIn("Current production architecture — 11.30.17", readme)
        self.assertIn(version, readme)
        self.assertIn("EMA20_5M", readme)
        self.assertNotIn("EMA20_3M", readme)
        self.assertIn("EMA20_5M_1M_HYBRID", readme)
        self.assertNotIn("EMA30_3M", readme)

    def test_quant_result_is_cached_until_a_new_completed_minute_bar(self):
        data_thread = self.functions["data_thread"]
        self.assertIn("_latest_completed_1m_bar_cache_key(df_lev, mode)", data_thread)
        self.assertIn("_quant_cache_key != last_quant_bar_cache_key", data_thread)
        self.assertIn("quant_result = dict(last_quant_result_cache)", data_thread)
        self.assertIn("if _quant_should_log:", data_thread)
        self.assertIn('"SWING_BOS_5M_NEW_EVENT"', data_thread)

    def test_session_ema_is_fallback_until_a_bos_latch_exists(self):
        self.assertIn('MAIN_SIGNAL_SOURCE = "SESSION_EMA"', self.source)
        self.assertIn("def _calculate_session_ema_direction(", self.source)
        self.assertNotIn("def _calculate_ema520_cross_1m(", self.source)
        master = self.functions["master_quant_engine"]
        self.assertIn("_calculate_session_ema_direction(", master)
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn('engine_name = f"EMA{ema_period}_{interval_minutes}M"', calculate)
        self.assertIn('("KOR", "REGULAR"): (20, 5)', calculate)
        self.assertIn('("USA", "REGULAR"): (20, 5)', calculate)
        self.assertIn('("USA", "AFTER"): (20, 5)', calculate)
        self.assertIn('("USA", "DAY"): (20, 5)', calculate)
        self.assertIn('("USA", "PREMARKET"): (20, 5)', calculate)
        self.assertIn('"SESSION_EMA_ANGLE_DEG": angle_degrees', calculate)
        self.assertIn('"EMA20_1M_ANGLE_DEG": entry_angle_degrees', calculate)
        self.assertIn('"SIGNAL_ENGINE": algorithm_name', calculate)
        self.assertIn("span=ema_period", calculate)

    def test_configured_session_interval_uses_only_completed_candles(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn("drop_forming_bar(", calculate)
        self.assertIn('groupby("_bucket", sort=True)', calculate)
        self.assertIn('count=("close", "count")', calculate)
        self.assertIn("interval_minutes - 1", calculate)
        self.assertIn('grouped["count"].eq(interval_minutes)', calculate)
        self.assertIn("span=ema_period", calculate)
        self.assertIn("ema_pct_slope_angle_degrees(", calculate)
        self.assertIn("calculate_atr_percentage_context(", calculate)
        self.assertIn("calculate_adaptive_ema_angle_threshold(", calculate)
        self.assertIn("classify_ema20_angle_direction(", calculate)
        self.assertIn("Keep archived prior dates of this same session as EMA warm-up data.", calculate)
        self.assertIn('normalized_sessions.isin(normalized_aliases)', calculate)
        self.assertIn("required_bars = int(ema_period + lookback_bars)", calculate)
        self.assertIn("_current_session_alias", self.source)
        self.assertIn("_prior_gainz_context_rows >= 125", self.source)
        self.assertIn("day_minute_of_day >= day_start_minute", calculate)

    def test_one_active_session_ema_angle_alone_selects_direction(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn("classify_ema20_angle_direction(", calculate)
        self.assertIn("threshold_degrees=trend_angle_threshold_degrees", calculate)
        self.assertIn('"TREND_DIRECTION": published_direction', calculate)
        self.assertIn('"FINAL_SIGNAL_DIRECTION": published_direction', calculate)
        self.assertIn('"SIGNAL": published_direction', calculate)
        self.assertIn('"SESSION_EMA_PRIMARY_DIRECTION": direction', calculate)
        self.assertIn('direction = "NEUTRAL"', calculate)
        self.assertNotIn("EMA20_5M_CONFIRMED", calculate)
        self.assertNotIn("EMA20_1M_5M_CONFIRM", calculate)

    def test_neutral_is_persisted_without_resetting_last_confirmed_direction(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn('state["direction"] = direction', calculate)
        self.assertIn('state["last_confirmed_direction"] = direction', calculate)
        self.assertIn('direction in ("BULLISH", "BEARISH")', calculate)
        self.assertIn('previous_confirmed_direction = _direction(', calculate)
        self.assertIn('confirmation_state.get("last_confirmed_direction")', calculate)
        self.assertIn('"SESSION_EMA_PREVIOUS_CONFIRMED_DIRECTION": previous_confirmed_direction', calculate)
        self.assertIn('changed = bool(', calculate)
        self.assertIn('"EMA520_ACTIONABLE_DIRECTION_CHANGED": bool(changed)', calculate)
        self.assertIn('"EMA520_REQUIRED_CONFIRM_BARS": 2', calculate)

    def test_old_swing30_final_authority_config_is_not_active(self):
        self.assertNotIn('"SWING30_LOOKBACK_BARS"', self.source)
        self.assertNotIn('"SWING30_STRUCTURE_1M"', self.source)
        self.assertNotIn('quant_result.get("SWING30_FINAL_AUTHORITY", False)', self.source)
        # Old labels remain only in the Google Sheets legacy-input normalizer.
        self.assertIn('"SWING30_STRUCTURE_30"', self.source)
        self.assertIn('return "BOS_CHOCH_WATCH_5M"', self.source)

    def test_bos_choch_is_the_latched_priority_direction_engine(self):
        self.assertIn('"BOS_CHOCH_5M_ALGORITHM_ENABLED": True', self.source)
        self.assertIn('allow_structural_direction=_bos_choch_algorithm_enabled', self.source)
        self.assertIn('quant_result.get("BOS_CHOCH_5M_AUTHORITY_ACTIVE", False)', self.source)
        self.assertIn('"BOS_CHOCH_5M" if _bos_final_authority_enabled else', self.source)
        self.assertIn('quant_result.get("BOS_EMA_ENTRY_ALLOWED", False)', self.functions["execute_decision"])
        self.assertIn('quant_result["BOS_ENTRY_TRIGGER_REQUIRED"] = False', self.source)
        self.assertIn("bos_exit_only", self.helper_functions["resolve_ema_primary_bos_actions"])
        self.assertIn("[5M BOS STRUCTURE EVENT]", self.source)
        self.assertIn("[BOS EMA ENTRY CHECK]", self.source)
        self.assertNotIn('"5M BOS ENTRY" if _is_bos_entry_event', self.source)
        self.assertIn("BOS_CHOCH_5M_AUTHORITY_ACTIVE", self.helper_source)
        self.assertIn("1분 EMA20 진입 방향", self.helper_source)
        self.assertIn("[BOS EMA ENTRY CHECK]", self.source)
        self.assertNotIn('"5M BOS ENTRY" if _is_bos_entry_event', self.source)
        self.assertIn("BOS_CHOCH_5M_AUTHORITY_ACTIVE", self.helper_source)
        self.assertIn("1분 EMA20 진입 방향", self.helper_source)

    def test_main_loop_cannot_replace_neutral_with_previous_direction(self):
        self.assertIn(
            'quant_result.get("SESSION_EMA_DIRECTION")',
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
        self.assertIn('quant_result.get("SESSION_EMA_DIRECTION")', final_selection)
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
        self.assertIn('max_daily_trades=int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 6) or 6)', self.source)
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
