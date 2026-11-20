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

    def test_actual_source_version_is_consistent(self):
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith('VERSION = "')
        )
        version = version_line.split('"')[1]
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])

    def test_180_bar_primary_trend_is_context_only(self):
        self.assertIn('"PRIMARY_TREND_LOOKBACK_BARS": 180', self.source)
        self.assertIn('"PRIMARY_TREND_MIN_SLOPE_PCT": 0.30', self.source)
        self.assertIn('"PRIMARY_TREND_BREAK_CONFIRM_BARS": 3', self.source)
        calculate = self.functions["_calculate_ema520_cross_1m"]
        self.assertIn("update_primary_trend_state(", calculate)
        self.assertIn("list(closes.iloc[-(_primary_lookback + 1):])", calculate)
        self.assertIn("list(ema20.iloc[-(_primary_lookback + 1):])", calculate)
        self.assertIn('"PRIMARY_TREND_DIRECTION":_primary_direction', calculate)
        self.assertIn('"PRIMARY_TREND_READY":bool(_primary_result.get("ready", False))', calculate)

    def test_confirmed_one_minute_ema_is_primary_and_5m_context_only_holds_conflict(self):
        calculate = self.functions["_calculate_ema520_cross_1m"]
        self.assertIn('_raw_ema_direction = _dir(direction)', calculate)
        self.assertIn('apply_5m_direction_backup(', calculate)
        self.assertIn('_five_minute_backup_direction = _dir(bos_5m.get("direction"))', calculate)
        self.assertIn('_five_minute_backup_status == "CONFIRMED"', calculate)
        self.assertIn('state.get("ema520_primary_direction") or state.get("direction")', calculate)
        self.assertIn('_five_minute_backup_blocked = bool(_five_minute_backup_result.get("blocked", False))', calculate)
        self.assertIn('"SWING30_FINAL_AUTHORITY":False', calculate)
        self.assertIn('"DIRECTION_EVENT_SOURCE":"EMA520_CROSS"', calculate)
        self.assertIn('update_30bar_swing_structure_state(', calculate)

    def test_restored_same_completed_bar_starts_opposite_ema_reconciliation_once(self):
        calculate = self.functions["_calculate_ema520_cross_1m"]
        self.assertIn("not new_bar", calculate)
        self.assertIn("EMA520_RECONCILE_RESTORED_", calculate)
        self.assertIn(
            'str(state.get("pending_bar_key") or "") != str(bar_key)',
            calculate,
        )
        self.assertIn(
            'state["pending_count"] = 1',
            calculate,
        )
        self.assertIn(
            "same restored bar counted once; final direction held pending confirmation",
            calculate,
        )


    def test_final_direction_comes_from_one_minute_ema_and_5m_is_backup(self):
        calculate = self.functions["_calculate_ema520_cross_1m"]
        self.assertIn('apply_5m_direction_backup(', calculate)
        self.assertIn('"SWING30_LOOKBACK_BARS": 30', self.source)
        self.assertIn('"SWING30_FINAL_AUTHORITY":False', calculate)
        self.assertIn('"DIRECTION_EVENT_SOURCE":"EMA520_CROSS"', calculate)
        self.assertIn('"EMA520_5M_BACKUP_ENABLED":True', calculate)
        self.assertIn('"EMA520_5M_BACKUP_BLOCKED":_five_minute_backup_blocked', calculate)
        self.assertIn('state["ema520_primary_direction"]', calculate)
        self.assertIn('state["selected_direction"] = direction', calculate)

    def test_order_path_and_whipsaw_use_selected_one_minute_direction(self):
        self.assertIn(
            'quant_result.get("EMA520_ACTIONABLE_DIRECTION_CHANGED", quant_result.get("EMA520_DIRECTION_CHANGED", False))',
            self.source,
        )
        self.assertIn(
            'direction=quant_result.get("EMA520_CANDIDATE_DIRECTION", _ema_primary_direction)',
            self.source,
        )
        self.assertIn(
            'direction_changed=bool(quant_result.get("EMA520_ACTIONABLE_DIRECTION_CHANGED", False))',
            self.source,
        )
        self.assertIn(
            'direction_event_source=str(quant_result.get("DIRECTION_EVENT_SOURCE") or "EMA520_CROSS")',
            self.source,
        )
        self.assertIn(
            'and not bool(quant_result.get("SWING30_FINAL_AUTHORITY", False))',
            self.source,
        )
        self.assertIn(
            'bos_ema_reference_direction=_ema_primary_direction',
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

    def test_whipsaw_cooldown_blocks_automatic_buy_and_survives_restart(self):
        execute = self.functions["execute_order"]
        save = self.functions["save_engine_state"]
        restore = self.functions["apply_saved_engine_state"]
        self.assertIn('_EMA520_WHIPSAW_GUARD_STATE', execute)
        self.assertIn('cooldown_until_ts', execute)
        self.assertIn('side == "BUY" and not is_manual', execute)
        self.assertIn('"EMA520_WHIPSAW_GUARD_STATE": dict(', save)
        self.assertIn('saved.get("EMA520_WHIPSAW_GUARD_STATE")', restore)
        self.assertIn('str(_saved_whipsaw_state.get("session_date") or "").strip() == today', restore)

    def test_whipsaw_state_uses_max_daily_trades_for_exponential_cap(self):
        self.assertIn('max_daily_trades=int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 10) or 10)', self.source)
        self.assertIn('EMA520_WHIPSAW_COOLDOWN_REMAINING_MINUTES', self.source)

    def test_previous_30_minute_raw_ema_hold_is_disabled(self):
        self.assertIn('"EMA520_MIN_DIRECTION_HOLD_MINUTES": 0', self.source)

    def test_readme_matches_current_version_and_policy(self):
        readme = README.read_text(encoding="utf-8")
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith("VERSION = ")
        )
        source_version = version_line.split('"')[1]
        self.assertIn(f"Current source version is **{source_version}**", readme)
        self.assertIn("20-bar swing", readme.lower())
        self.assertIn("30 completed 5-minute", readme.lower())
        self.assertIn("180-bar primary trend is diagnostic context only", readme.lower())
        self.assertIn("1-minute ema5/ema20", readme.lower())
        self.assertIn("5-minute bos backup", readme.lower())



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
        self.assertIn('"| opposite BUY skipped"', self.source)
        self.assertIn('exit_only=True,', self.source)

if __name__ == "__main__":
    unittest.main()
