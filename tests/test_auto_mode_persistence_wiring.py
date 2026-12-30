"""Wiring tests for one fail-closed AUTO switch and USA STR+PROB."""
from pathlib import Path
from server_runtime_source import load_server_runtime_source
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = load_server_runtime_source()
TELEGRAM = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")
RUNTIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")


def _block(source, start, end):
    start_at = source.index(start)
    end_at = source.index(end, start_at)
    return source[start_at:end_at]


class AutoModePersistenceWiringTests(unittest.TestCase):
    def test_single_auto_switch_defaults_off_and_startup_never_restores_live_auth(self):
        self.assertIn('"AUTO_ENABLED": False', SERVER)
        self.assertNotIn('"AUTO1_ENABLED"', SERVER)
        self.assertNotIn('"AUTO2_ENABLED"', SERVER)
        self.assertIn("OBSERVATION_MODE = True", SERVER)
        self.assertNotIn("load_auto_mode_state(", SERVER)
        self.assertNotIn("_auto_restore_arm_until", SERVER)

    def test_shared_kis_gate_uses_only_auto_enabled(self):
        gate = _block(SERVER, "def is_observation_mode()", "def _manual_kis_access_active()")
        self.assertIn('config.get("AUTO_ENABLED", False)', gate)
        self.assertNotIn("AUTO1_ENABLED", gate)
        self.assertNotIn("AUTO2_ENABLED", gate)
        self.assertIn("return False", gate)
        self.assertIn("return bool(OBSERVATION_MODE)", gate)

    def test_only_auto_command_changes_the_switch(self):
        command = _block(
            TELEGRAM,
            'elif cmd == "/auto":',
            'elif cmd in ["/st","/status"]:',
        )
        self.assertIn("save_auto_mode_state(AUTO_MODE_STATE_PATH, True)", command)
        self.assertIn("save_auto_mode_state(AUTO_MODE_STATE_PATH, False)", command)
        self.assertIn('cmd in {"/auto1", "/auto2"}', TELEGRAM)
        self.assertIn("제거된 AUTO 별칭 거부", TELEGRAM)
        self.assertNotIn("save_auto_strategy_state", TELEGRAM)
        self.assertNotIn('target_key = "AUTO2_ENABLED"', TELEGRAM)

    def test_enable_stays_order_blocked_until_every_selected_kis_snapshot_is_verified(self):
        command = _block(
            TELEGRAM,
            'elif cmd == "/auto":',
            'elif cmd in ["/st","/status"]:',
        )
        persist_at = command.index("save_auto_mode_state(AUTO_MODE_STATE_PATH, True)")
        pending_at = command.index('LIVE_CONFIG["AUTO_ON_ACCOUNT_SYNC_PENDING"] = True')
        gate_enable_at = command.index('OBSERVATION_MODE = False', pending_at)
        verify_at = command.index("account_snapshot_is_verified(", gate_enable_at)
        pending_clear_at = command.index('LIVE_CONFIG["AUTO_ON_ACCOUNT_SYNC_PENDING"] = False', verify_at)
        self.assertLess(persist_at, pending_at)
        self.assertLess(pending_at, gate_enable_at)
        self.assertLess(gate_enable_at, verify_at)
        self.assertLess(verify_at, pending_clear_at)
        self.assertIn("KIS 계좌 스냅샷 검증 실패", command)
        self.assertIn("save_auto_mode_state(AUTO_MODE_STATE_PATH, False)", command)

    def test_auto_on_requires_account_snapshots_for_cash_only_or_stock_plus_cash_accounts(self):
        command = _block(
            TELEGRAM,
            'elif cmd == "/auto":',
            'elif cmd in ["/st","/status"]:',
        )
        self.assertIn('if not account_snapshot_is_verified(_candidate, max_age_sec=45.0):', command)
        self.assertIn('account_balance(mode=_candidate, force=True)', command)
        self.assertIn('holdings={_holding_text}', command)
        self.assertIn('보유주식 없음', command)
        self.assertIn('AUTO_ON_ACCOUNT_SYNC_PENDING', command)

    def test_auto_off_persists_false_and_closes_the_shared_kis_gate(self):
        command = _block(
            TELEGRAM,
            'elif cmd == "/auto":',
            'elif cmd in ["/st","/status"]:',
        )
        save_at = command.index("save_auto_mode_state(AUTO_MODE_STATE_PATH, False)")
        close_at = command.index('LIVE_CONFIG["AUTO_ENABLED"] = False', save_at)
        lock_at = command.index("# Wait for any in-flight order, balance query, and KIS request", close_at)
        self.assertLess(save_at, close_at)
        self.assertLess(close_at, lock_at)
        self.assertIn('clearer("STR")', command)
        self.assertNotIn("다른 전략이 ON", command)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_usa_tick_routes_only_the_canonical_abcd_signal(self):
        tick = _block(
            RUNTIME,
            "def _market_regime_usa_tick(",
            "\ndef usa_market_regime_thread(",
        )
        self.assertIn("_market_regime_abcd_direction_result(result)", tick)
        self.assertIn('result["usa_strategy_signal"] = None', tick)
        self.assertIn("allow_trade_signals=False", tick)
        self.assertIn("MARKET_REGIME_ABCD", tick)
        self.assertIn('session in {"DAY", "PREMARKET", "REGULAR", "AFTER"}', tick)
        self.assertIn('_market_regime_apply_direction("USA", result', tick)
        self.assertNotIn("_market_regime_apply_usa_strategy_signal(active_strategy_signal", tick)
        self.assertNotIn("_market_regime_usa_steady_trend_reversal_direction_result(result)", tick)

    def test_trade_adapter_has_one_strategy_switch_and_probability_entry_gate(self):
        adapter = _block(
            RUNTIME,
            "def _market_regime_apply_usa_strategy_signal(",
            "\ndef _market_regime_apply_usa_vertex_detection(",
        )
        self.assertIn('USA_STEADY_TREND_REVERSAL_V1_ID: "AUTO_ENABLED"', adapter)
        self.assertNotIn("AUTO1_ENABLED", adapter)
        self.assertNotIn("AUTO2_ENABLED", adapter)
        self.assertIn("if not strategy_enabled:", adapter)
        self.assertIn("probability_gate = (", adapter)
        self.assertIn("if not bool(probability_gate.get(\"allowed\")):", adapter)
        self.assertLess(adapter.index('if isinstance(position, dict):'), adapter.index("probability_gate = ("))

    def test_version_declarations_are_aligned(self):
        version_line = next(line for line in SERVER.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        for name in ("decision_engine.py", "forecast_engine.py", "market_regime_runtime.py", "market_regime_sheet_runtime.py", "telegram_notification_runtime.py"):
            self.assertIn(f'VERSION = "{version}"', (ROOT / name).read_text(encoding="utf-8"))

    def test_trade_command_audit_accepts_only_auto(self):
        command_filter = _block(
            SERVER,
            "def _is_telegram_trade_command_sheet_row(",
            "def _is_system_version_sheet_row(",
        )
        self.assertIn("auto", command_filter)
        self.assertNotIn("auto1", command_filter)
        self.assertNotIn("auto2", command_filter)


if __name__ == "__main__":
    unittest.main()