import ast
import unittest
from pathlib import Path
from server_runtime_source import load_server_runtime_source


SERVER_SOURCE = load_server_runtime_source()


def _function(tree, name):
    return next(
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    )


class MarketStateIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER_SOURCE
        cls.tree = ast.parse(cls.source)
        cls.functions = {
            node.name: ast.get_source_segment(cls.source, node)
            for node in cls.tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

    def test_runtime_wrapper_restores_active_market_scalars(self):
        wrapper = self.functions["_run_in_market_runtime_mode"]
        self.assertIn("_MARKET_RUNTIME_SHARED_KEYS", wrapper)
        self.assertIn('LIVE_CONFIG["CURRENT_MODE"] = mode', wrapper)
        self.assertIn("try:", wrapper)
        self.assertIn("finally:", wrapper)
        self.assertIn("LIVE_CONFIG[key] = value", wrapper)
        self.assertIn("LIVE_CONFIG.pop(key, None)", wrapper)
        self.assertNotIn("_USA_ST_CANDIDATE", wrapper)


    def test_session_reset_runs_inside_target_market_context(self):
        reset = self.functions["reset_engine_session"]
        self.assertIn("_run_in_market_runtime_mode(", reset)
        self.assertIn("_reset_engine_session_for_mode(mode, reason)", reset)

    def test_session_notices_are_separate_from_market_scoped_engine_rollover(self):
        notice = self.functions["notify_market_session_boundaries"]
        rollover = self.functions["maybe_rollover_engine_session"]
        reset = self.functions["reset_engine_session"]
        self.assertIn('"KOR": kor_snapshot', notice)
        self.assertIn('"USA": usa_snapshot', notice)
        self.assertNotIn("reset_engine_session(", notice)
        self.assertIn("_engine_reset_interval_due(mode, saved_reset_date, today)", rollover)
        self.assertRegex(rollover, r"reset_engine_session\(\s*mode,")
        self.assertIn("_run_in_market_runtime_mode(", reset)

    def test_market_scoped_daily_reset_cannot_clear_other_market_risk_state(self):
        reset = self.functions["reset_daily_variables"]
        guard = reset.index("if target_mode and target_mode != active_mode:")
        clear = reset.index("TODAY_TRADE_COUNT = 0")
        self.assertLess(guard, clear)
        self.assertIn('reset_modes = (target_mode,) if target_mode else ("KOR", "USA")', reset)
        self.assertIn("for _mode in reset_modes:", reset)

    def test_engine_rollover_passes_explicit_market_to_daily_reset(self):
        rollover = self.functions["maybe_rollover_engine_session"]
        self.assertIn('reset_daily_variables(mode=mode)', rollover)
        self.assertNotIn("reset_daily_variables()", rollover)

    def test_explicit_reset_snapshot_includes_final_direction(self):
        reset = self.functions["reset_market_signal_state"]
        self.assertIn('"FINAL_SIGNAL_DIRECTION"', reset)
        self.assertIn('"TREND_DIRECTION"', reset)
        keys_start = reset.index("    keys = (")
        keys_end = reset.index("\n    )", keys_start)
        snapshot_keys = reset[keys_start:keys_end]
        self.assertNotIn('"_USA_ST_CANDIDATE"', snapshot_keys)


    def test_session_reset_uses_shared_market_bucket_helpers(self):
        reset = self.functions["_reset_engine_session_for_mode"]
        rollover = self.functions["maybe_rollover_engine_session"]
        self.assertIn("set_market_state_bucket", reset)
        self.assertIn("remove_market_state_bucket", reset)
        self.assertIn("set_market_state_bucket", rollover)
        self.assertIn("remove_market_state_bucket", rollover)

    def test_manual_reset_does_not_roll_back_market_scoped_state_maps(self):
        reset = self.functions["reset_market_signal_state"]
        keys_start = reset.index("    keys = (")
        keys_end = reset.index("\n    )", keys_start)
        snapshot_keys = reset[keys_start:keys_end]
        self.assertNotIn('"_PRICE_PATTERN_STATE"', snapshot_keys)
        self.assertNotIn('"_LAST_BUY_SIGNAL_NOTICE"', snapshot_keys)

    def test_kor_restore_does_not_reference_removed_legacy_guard_map(self):
        self.assertNotIn("_kor_guards", self.source)

    def test_sheet_sync_preserves_explicit_market_selection_and_auto_routing(self):
        sync = self.functions["sync_sheet_settings"]
        self.assertIn("normalize_sheet_current_mode", sync)
        self.assertIn("DUAL_MARKET_MONITOR_ENABLED", sync)
        self.assertIn('LIVE_CONFIG["RAW_CURRENT_MODE"] = runtime_mode', sync)
        self.assertIn('active_mode = (', sync)

    def test_source_version_matches_current_release(self):
        version_line = next(line for line in self.source.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^[0-9]{1,2}[.][0-9]{2}[.][0-9]{2}$")
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])

