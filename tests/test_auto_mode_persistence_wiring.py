"""Wiring tests for independent USA AUTO1/RAPID and AUTO2/STR selectors."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
TELEGRAM = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")
RUNTIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")


def _block(source, start, end):
    start_at = source.index(start)
    end_at = source.index(end, start_at)
    return source[start_at:end_at]


class AutoModePersistenceWiringTests(unittest.TestCase):
    def test_both_strategy_switches_default_off_and_startup_does_not_restore_live_auth(self):
        self.assertIn('"AUTO1_ENABLED": False', SERVER)
        self.assertIn('"AUTO2_ENABLED": False', SERVER)
        self.assertIn("OBSERVATION_MODE = True", SERVER)
        self.assertNotIn("load_auto_mode_state(", SERVER)
        self.assertNotIn("_auto_restore_arm_until", SERVER)

    def test_shared_kis_gate_is_the_logical_or_of_auto1_and_auto2(self):
        gate = _block(
            SERVER,
            "def is_observation_mode()",
            "def _manual_kis_access_active()",
        )
        self.assertIn('config.get("AUTO1_ENABLED", False)', gate)
        self.assertIn('config.get("AUTO2_ENABLED", False)', gate)
        self.assertIn("or", gate)
        self.assertIn("return False", gate)
        self.assertIn("return bool(OBSERVATION_MODE)", gate)

    def test_auto_and_auto1_are_aliases_and_auto2_is_independent(self):
        command = _block(
            TELEGRAM,
            'elif cmd in ["/auto", "/at", "/auto1", "/auto2"]:',
            'elif cmd in ["/st","/status"]:',
        )
        self.assertIn('target_key = "AUTO2_ENABLED" if cmd == "/auto2" else "AUTO1_ENABLED"', command)
        self.assertIn('cmd in ("/auto", "/at", "/auto1", "/auto2")', TELEGRAM)
        self.assertIn("save_auto_strategy_state(AUTO_MODE_STATE_PATH, next_auto1, next_auto2)", command)
        self.assertIn("(명령: /auto 또는 /auto1)", command)
        self.assertIn("(명령: /auto2)", command)

    def test_enable_persists_before_opening_the_shared_kis_gate(self):
        command = _block(
            TELEGRAM,
            'elif cmd in ["/auto", "/at", "/auto1", "/auto2"]:',
            'elif cmd in ["/st","/status"]:',
        )
        persist_at = command.index("save_auto_strategy_state(AUTO_MODE_STATE_PATH, next_auto1, next_auto2)")
        common_start = command.index("# Serialize the switch with any in-flight broker order")
        gate_enable_at = command.index('OBSERVATION_MODE = False', common_start)
        self.assertLess(persist_at, common_start)
        self.assertLess(common_start, gate_enable_at)
        self.assertIn("reset_account_balance_cache()", command[common_start:gate_enable_at])

    def test_turning_off_one_strategy_keeps_common_gate_when_the_other_is_on(self):
        command = _block(
            TELEGRAM,
            'elif cmd in ["/auto", "/at", "/auto1", "/auto2"]:',
            'elif cmd in ["/st","/status"]:',
        )
        other_strategy_on = command.index("if auto_on:")
        common_off_lock = command.index("# Wait for any in-flight order, balance query, and KIS request")
        self.assertLess(other_strategy_on, common_off_lock)
        self.assertIn("다른 전략이 ON이므로 공통 KIS 자동 계좌·주문 게이트는 계속 ON입니다.", command)
        self.assertIn('clearer("AUTO1")', command)
        self.assertIn('clearer("AUTO2")', command)

    def test_usa_tick_always_runs_both_observers_but_gates_actionable_signals(self):
        start = RUNTIME.index("def _market_regime_usa_tick(")
        end = RUNTIME.index("\ndef usa_market_regime_thread(", start)
        tick = RUNTIME[start:end]
        rapid_call = tick.index("_market_regime_usa_rapid_move_snapshot(")
        rapid_contract = tick.index("_market_regime_usa_rapid_move_strategy_signal(")
        str_call = tick.index("_market_regime_usa_steady_trend_reversal_snapshot(")
        self.assertLess(rapid_call, rapid_contract)
        self.assertLess(rapid_contract, str_call)
        self.assertIn("allow_trade_signals=auto1_enabled", tick)
        self.assertIn("allow_trade_signals=auto2_enabled", tick)
        self.assertIn("suppress_signals=bool(rapid_priority)", tick)
        self.assertIn("_market_regime_apply_usa_strategy_signal(active_strategy_signal", tick)
        self.assertIn('result["usa_rapid_observation"]', tick)
        self.assertIn('result["usa_str_observation"]', tick)
        self.assertIn("[STRATEGY OBSERVERS]", tick)

    def test_trade_adapter_requires_the_matching_strategy_switch(self):
        start = RUNTIME.index("def _market_regime_apply_usa_strategy_signal(")
        end = RUNTIME.index("\ndef _market_regime_apply_usa_vertex_detection(", start)
        adapter = RUNTIME[start:end]
        self.assertIn("USA_RAPID_MOVE_V1_ID: \"AUTO1_ENABLED\"", adapter)
        self.assertIn("USA_STEADY_TREND_REVERSAL_V1_ID: \"AUTO2_ENABLED\"", adapter)
        self.assertIn("if not strategy_enabled:", adapter)

    def test_version_declarations_are_aligned(self):
        version_line = next(line for line in SERVER.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertEqual(version, "12.13.03")
        self.assertIn(f'VERSION = "{version}"', (ROOT / "decision_engine.py").read_text(encoding="utf-8"))
        self.assertIn(f'VERSION = "{version}"', (ROOT / "forecast_engine.py").read_text(encoding="utf-8"))

    def test_rapid_trade_and_auto1_auto2_commands_are_allowed_by_audit_filters(self):
        self.assertIn("RAPID MOVE", SERVER)
        command_filter = _block(
            SERVER,
            "def _is_telegram_trade_command_sheet_row(",
            "def _is_system_version_sheet_row(",
        )
        self.assertIn("auto1", command_filter)
        self.assertIn("auto2", command_filter)


if __name__ == "__main__":
    unittest.main()
