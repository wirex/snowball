"""AUTO OFF blocks background KIS work while preserving explicit manual orders."""
import unittest
from pathlib import Path
from server_runtime_source import load_server_runtime_source

ROOT = Path(__file__).resolve().parents[1]
SERVER = load_server_runtime_source()
ACCOUNT = (ROOT / "account_runtime.py").read_text(encoding="utf-8")
ORDER = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
COMMANDS = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")
REGIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
MARKET_DATA = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
TRANSPORT = (ROOT / "kis_transport_runtime.py").read_text(encoding="utf-8")


def _function(source, name):
    marker = f"def {name}("
    start = source.index(marker)
    end = source.find("\ndef ", start + len(marker))
    return source[start:] if end < 0 else source[start:end]


class AutoOffKisOrderGateTests(unittest.TestCase):
    def test_central_kis_gate_blocks_background_trading_endpoints_but_allows_scoped_manual(self):
        request = _function(SERVER, "kis_request")
        guard = request.index('"/trading/" in request_target.lower()')
        manual_exception = request.index("not _manual_kis_access_active()", guard)
        network = request.index("requests.request(method, url, **kwargs)")
        self.assertLess(guard, network)
        self.assertLess(manual_exception, network)
        self.assertIn("AUTO_OFF: KIS trading/account endpoint is disabled", request)
        self.assertNotIn('"/quotations/"', request)

    def test_readonly_balance_scope_allows_present_balance_endpoint(self):
        request = _function(TRANSPORT, "kis_request")
        self.assertIn('"/trading/inquire-balance"', request)
        self.assertIn('"/trading/inquire-present-balance"', request)
        self.assertIn("_readonly_kis_balance_access_active()", request)

    def test_balance_reads_are_cache_only_unless_manual_command_scope_is_active(self):
        balance = _function(ACCOUNT, "account_balance")
        guard_tokens = (
            "is_observation_mode()",
            "not _manual_kis_access_active()",
            "not _readonly_kis_balance_access_active()",
        )
        guard_positions = [balance.index(token) for token in guard_tokens]
        self.assertEqual(guard_positions, sorted(guard_positions))
        gate = guard_positions[0]
        cache_return = balance.index('BALANCE_CACHE.get("KOR", {})', gate)
        account_impl = balance.index("_account_balance_impl(mode=mode, force=force)")
        self.assertLess(gate, cache_return)
        self.assertLess(cache_return, account_impl)
        reset = _function(ACCOUNT, "reset_account_balance_cache")
        self.assertIn('for market in ("KOR", "USA")', reset)
        self.assertIn('"timestamp": 0.0', reset)

    def test_orders_wait_for_initial_and_post_fill_account_snapshot_reconciliation(self):
        order = _function(ORDER, "_execute_order_impl")
        self.assertIn("AUTO_ON_ACCOUNT_SYNC_PENDING", order)
        self.assertIn("account_snapshot_is_verified", order)
        self.assertIn("ACCOUNT_SNAPSHOT_NOT_VERIFIED", order)
        self.assertIn("account_snapshot_apply_order_result", ORDER)

    def test_automatic_order_gate_requires_manual_scope_exception_not_is_manual_flag_alone(self):
        order = _function(ORDER, "_execute_order_impl")
        expected = "if is_observation_mode() and not _manual_kis_access_active():"
        self.assertEqual(order.count(expected), 2)
        self.assertIn('"reason": "AUTO_OFF"', order)
        self.assertNotIn("if is_observation_mode() and not is_manual:", order)

    def test_manual_telegram_orders_use_serialized_temporary_scope(self):
        manual_commands = SERVER[SERVER.index("_MANUAL_KIS_ORDER_COMMANDS"):SERVER.index("def telegram_command_thread():")]
        for command in ('"/b"', '"/bu"', '"/buy"', '"/sell"', '"/se"', '"/sw"', '"/switch"'):
            self.assertIn(command, manual_commands)
        self.assertIn("with ORDER_TRANSACTION_LOCK:", manual_commands)
        self.assertIn("ORDER_RESULT_LOCAL.manual_kis_access = True", manual_commands)
        self.assertIn("ORDER_RESULT_LOCAL.manual_kis_access = previous", manual_commands)
        self.assertIn("finally:", manual_commands)

        handler = _function(COMMANDS, "handle_telegram_command")
        gate = handler[handler.index("# AUTO OFF blocks background reconciliation"):handler.index("# 11.12.19: Persist")]
        self.assertNotIn('cmd in {"/clearpending"}', gate)
        self.assertNotIn('"/b", "/bu", "/buy"', gate)
        self.assertIn('"/range", "/rg"', gate)

        readonly_commands = SERVER[
            SERVER.index("_READONLY_KIS_BALANCE_COMMANDS"):
            SERVER.index("def handle_telegram_command")
        ]
        self.assertIn('"/clearpending"', readonly_commands)
        self.assertIn("ORDER_RESULT_LOCAL.readonly_kis_balance_access = True", manual_commands)

        clear_start = handler.index('if cmd == "/clearpending":')
        clear_end = handler.index('if cmd in ["/help"]:', clear_start)
        clear_pending = handler[clear_start:clear_end]
        self.assertIn('_decision_engine_market_holdings("USA")', clear_pending)
        self.assertIn("_decision_engine_clear_stale_sell_pending", clear_pending)
        self.assertNotIn("kis_request(", clear_pending)

    def test_auto_on_off_transition_serializes_and_fails_closed_on_unverified_account(self):
        handler = _function(COMMANDS, "handle_telegram_command")
        self.assertIn("with ORDER_TRANSACTION_LOCK:", handler)
        self.assertIn("with BALANCE_QUERY_LOCK:", handler)
        self.assertIn("with KIS_API_LOCK:", handler)
        self.assertNotIn("reset_account_balance_cache()", handler)
        self.assertIn("account_balance(mode=_candidate, force=True)", handler)
        on_start = handler.index('if arg in ("on", "true", "1", "auto", "자동"):')
        off_start = handler.index('elif arg in ("off", "false", "0", "관망"):')
        on_block = handler[on_start:off_start]
        self.assertIn("AUTO_ON_ACCOUNT_SYNC_PENDING", on_block)
        self.assertIn("account_snapshot_is_verified", on_block)
        self.assertIn("계좌 스냅샷 검증 실패", on_block)
        self.assertIn('LIVE_CONFIG["AUTO_ENABLED"] = False', on_block)
        self.assertIn("OBSERVATION_MODE = False", on_block)
        self.assertNotIn("reset_account_balance_cache()", on_block)
        self.assertIn("OBSERVATION_MODE = True", handler[off_start:])

    def test_status_never_refreshes_account_in_auto_off(self):
        handler = _function(COMMANDS, "handle_telegram_command")
        status_start = handler.index('elif cmd in ["/st","/status"]:')
        status_end = handler.index('elif cmd in ["/mo","/mode"]:', status_start)
        status = handler[status_start:status_end]
        self.assertIn("if is_observation_mode():", status)
        self.assertIn("KIS 계좌: AUTO OFF — 조회하지 않음", status)
        self.assertLess(status.index("if is_observation_mode():"), status.index("account_balance("))

    def test_background_broker_guards_remain_paused_when_auto_off(self):
        for name in ("stop_loss_thread", "manual_position_guard_thread", "range_guard_thread",
                     "_market_close_liquidation_tick"):
            block = _function(SERVER, name)
            self.assertIn("is_observation_mode()", block, name)
        close_runner = _function(SERVER, "_market_close_liquidation_tick")
        self.assertLess(close_runner.index("if is_observation_mode():"), close_runner.index("account_balance("))

    def test_market_close_supervision_is_silent_when_auto_off(self):
        close_runner = _function(SERVER, "_market_close_liquidation_tick")
        first_guard = close_runner.index("if is_observation_mode():")
        early_return = close_runner.index("return False", first_guard)
        market_state = close_runner.index("now_kst = _as_kst_datetime", first_guard)
        self.assertLess(first_guard, early_return)
        self.assertLess(early_return, market_state)
        self.assertNotIn("log_event_keepalive", close_runner[first_guard:market_state])
        self.assertNotIn("MARKET_CLOSE_AUTO_OFF", close_runner)
        self.assertNotIn("AUTO OFF로 KIS 주문만 차단", close_runner)

        mid_cycle_marker = close_runner.index("# If AUTO is turned off during this cycle")
        mid_cycle_guard = close_runner.index("if is_observation_mode():", mid_cycle_marker)
        mid_cycle_continue = close_runner.index("continue", mid_cycle_guard)
        self.assertNotIn("log_event_keepalive", close_runner[mid_cycle_guard:mid_cycle_continue])

    def test_auto_off_skips_equity_baselines_and_startup_account_reconciliation(self):
        ensure_equity = _function(SERVER, "ensure_session_equity_baseline")
        self.assertIn("if is_observation_mode():", ensure_equity)
        self.assertLess(ensure_equity.index("if is_observation_mode():"), ensure_equity.index("capture_daily_equity_baseline("))

        capture_equity = _function(SERVER, "capture_daily_equity_baseline")
        self.assertLess(capture_equity.index("if is_observation_mode():"), capture_equity.index("account_balance("))

        equity_risk = _function(SERVER, "update_daily_equity_risk")
        self.assertLess(equity_risk.index("if is_observation_mode():"), equity_risk.index("account_balance("))

        self.assertIn("UNKNOWN(timestamp=0)", ACCOUNT)
        legacy_adoption = _function(SERVER, "_daily_single_trade_adopt_legacy_position")
        self.assertLess(legacy_adoption.index("if is_observation_mode():"), legacy_adoption.index("_decision_engine_market_holdings("))

        position_poll = _function(SERVER, "_decision_engine_poll_positions")
        self.assertLess(position_poll.index("if is_observation_mode():"), position_poll.index("_decision_engine_reconcile_pending("))

        startup_adoption = _function(ACCOUNT, "_account_adopt_startup_strategy_holding")
        self.assertLess(startup_adoption.index("if is_observation_mode():"), startup_adoption.index("_decision_engine_market_holdings("))

    def test_market_analysis_remains_active(self):
        self.assertNotIn("is_observation_mode()", REGIME)
        self.assertNotIn("is_observation_mode()", MARKET_DATA)

    def test_code_versions_are_aligned(self):
        version_line = next(line for line in SERVER.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        for source in (SERVER, (ROOT / "decision_engine.py").read_text(encoding="utf-8"),
                       (ROOT / "forecast_engine.py").read_text(encoding="utf-8")):
            self.assertIn(f'VERSION = "{version}"', source)


if __name__ == "__main__":
    unittest.main()
