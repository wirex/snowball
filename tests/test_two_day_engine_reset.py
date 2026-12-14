import ast
import unittest
from pathlib import Path
from server_runtime_source import load_server_runtime_source


ROOT = Path(__file__).resolve().parents[1]
SERVER_SOURCE = load_server_runtime_source()
ENGINE_STATE_RUNTIME = ROOT / "engine_state_runtime.py"


class TwoDayEngineResetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER_SOURCE
        cls.tree = ast.parse(cls.source)
        cls.functions = {
            node.name: ast.get_source_segment(cls.source, node)
            for node in cls.tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        cls.engine_state_source = ENGINE_STATE_RUNTIME.read_text(encoding="utf-8")
        cls.engine_state_tree = ast.parse(cls.engine_state_source)
        cls.engine_state_functions = {
            node.name: ast.get_source_segment(cls.engine_state_source, node)
            for node in cls.engine_state_tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

    def test_engine_reset_interval_is_two_calendar_dates(self):
        self.assertIn("ENGINE_SESSION_RESET_INTERVAL_DAYS = 2", self.source)
        helper = self.functions["_engine_reset_interval_due"]
        self.assertIn("age_days >= ENGINE_SESSION_RESET_INTERVAL_DAYS", helper)

    def test_market_rollover_keeps_daily_risk_reset_separate(self):
        rollover = self.functions["maybe_rollover_engine_session"]
        self.assertIn("_engine_reset_interval_due(mode, saved_reset_date, today)", rollover)
        self.assertIn("reset_daily_variables(mode=mode)", rollover)
        self.assertIn("DAILY_EQUITY_BASELINE", rollover)
        self.assertIn("ENGINE STATE KEEP", rollover)

    def test_kor_session_notice_does_not_reset_engine_every_day(self):
        notice = self.functions["notify_market_session_boundaries"]
        rollover = self.functions["maybe_rollover_engine_session"]
        self.assertNotIn("reset_engine_session(", notice)
        self.assertNotIn("reset_daily_variables(", notice)
        self.assertIn("_engine_reset_interval_due(mode, saved_reset_date, today)", rollover)
        self.assertIn("if reset_due:", rollover)
        self.assertRegex(rollover, r"reset_engine_session\(\s*mode,")
        self.assertIn("ENGINE STATE KEEP", rollover)

    def test_reset_date_is_persisted_per_market(self):
        reset = self.functions["_reset_engine_session_for_mode"]
        saver = self.engine_state_functions["save_engine_state"]
        self.assertIn('"_ENGINE_RESET_DATE"', reset)
        self.assertIn('"ENGINE_RESET_DATE": engine_reset_date', saver)


    def test_decision_engine_direction_memory_is_saved_and_restored_per_market(self):
        restore = self.engine_state_functions["apply_saved_engine_state"]
        saver = self.engine_state_functions["save_engine_state"]
        remember = self.functions["_remember_last_directional_target"]
        self.assertIn('"LAST_DIRECTIONAL_TARGET": _saved_directional_target', saver)
        self.assertIn('saved.get("LAST_DIRECTIONAL_TARGET")', restore)
        self.assertIn("_LAST_DIRECTIONAL_TARGET_BY_MODE", remember)
        self.assertIn("ENGINE_SESSION_RESET_INTERVAL_DAYS", self.source)
        self.assertNotIn("def _calculate_session_ema_direction(", self.source)

    def test_same_date_restart_does_not_clear_market_close_state(self):
        rollover = self.functions["maybe_rollover_engine_session"]
        self.assertIn("_sync_current_market_session_key", rollover)
        self.assertIn("if saved_date == today or saved_sess == key:", rollover)
        self.assertIn("if reset_due:", rollover)
        self.assertNotIn('LIVE_CONFIG["_TIMING_ALERT_LAST_TS"] = 0.0', rollover)

    def test_versioned_engine_state_uses_shared_io_without_changing_restore_schema(self):
        loader = self.engine_state_functions["_load_engine_state_document"]
        saver = self.engine_state_functions["save_engine_state"]
        self.assertIn("read_json_state_file(STATE_PATH)", loader)
        self.assertIn('sessions = data.get("sessions")', loader)
        self.assertIn('legacy_mode = str(data.get("CURRENT_MODE")', loader)
        self.assertIn('"version": 2', loader)
        self.assertIn("write_json_state_file_atomic(", saver)
        self.assertIn('"sessions"] = sessions', saver)
        self.assertIn("with STATE_SAVE_LOCK:", saver)
        self.assertIn("preserve_last_direction", saver)

    def test_restart_skips_duplicate_daily_reset_when_same_day_risk_snapshot_exists(self):
        rollover = self.functions["maybe_rollover_engine_session"]
        self.assertIn("has_current_daily_risk_state(mode)", rollover)
        self.assertIn("if risk_snapshot_current:", rollover)
        self.assertIn("RESTART_RECOVERY", rollover)
        self.assertIn("_run_in_market_runtime_mode(mode, _save_engine_marker)", rollover)
        self.assertIn("save_daily_risk_state(mode=mode, reason=\"SESSION_ROLLOVER\")", rollover)

    def test_startup_restores_daily_risk_before_trading_workers_start(self):
        main_start = self.source.index('if __name__ == "__main__":')
        startup = self.source[main_start:]
        self.assertIn("restore_daily_risk_state(_daily_risk_start_mode)", startup)
        self.assertIn("maybe_rollover_engine_session(_daily_risk_start_mode)", startup)
        self.assertLess(startup.index("restore_daily_risk_state"), startup.index("t_kor_decision.start()"))
        self.assertLess(startup.index("maybe_rollover_engine_session"), startup.index("t_kor_decision.start()"))

    def test_manual_reset_still_uses_explicit_reset_path(self):
        reset = self.functions["reset_market_signal_state"]
        self.assertIn("reset_engine_session(mode, reason)", reset)


if __name__ == "__main__":
    unittest.main()
