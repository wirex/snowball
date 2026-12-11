"""AUTO OFF must disconnect all KIS account and trading APIs."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
ACCOUNT = (ROOT / "account_runtime.py").read_text(encoding="utf-8")
ORDER = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
COMMANDS = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")
REGIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
MARKET_DATA = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")


def _function(source, name):
    marker = f"def {name}("
    start = source.index(marker)
    end = source.find("\ndef ", start + len(marker))
    return source[start:] if end < 0 else source[start:end]


class AutoOffKisOrderGateTests(unittest.TestCase):
    def test_central_kis_gate_blocks_every_trading_endpoint_but_keeps_quotes(self):
        request = _function(SERVER, "kis_request")
        guard = request.index('if "/trading/" in request_target.lower() and is_observation_mode():')
        network = request.index("requests.request(method, url, **kwargs)")
        self.assertLess(guard, network)
        self.assertIn("AUTO_OFF: KIS trading/account endpoint is disabled", request)
        self.assertNotIn('"/quotations/"', request)

    def test_account_balance_returns_local_cache_without_a_kis_refresh_when_off(self):
        balance = _function(ACCOUNT, "account_balance")
        first_off_check = balance.index("if is_observation_mode():")
        account_impl = balance.index("_account_balance_impl(mode=mode, force=force)")
        self.assertLess(first_off_check, account_impl)
        off_path = balance[:balance.index("return _account_balance_impl(mode=mode, force=force)")]
        self.assertIn('BALANCE_CACHE.get("KOR", {})', off_path)
        self.assertIn('BALANCE_CACHE.get("USA", {})', off_path)
        self.assertNotIn("_account_balance_impl(", off_path)
        reset = _function(ACCOUNT, "reset_account_balance_cache")
        self.assertIn('for market in ("KOR", "USA")', reset)
        self.assertIn('"timestamp": 0.0', reset)
        self.assertIn('"holdings": {}', reset)

    def test_all_orders_including_manual_are_blocked_before_balance_or_preflight(self):
        order = _function(ORDER, "_execute_order_impl")
        guard = order.index("if is_observation_mode():")
        balance = order.find("account_balance(")
        preflight = order.find("preflight_trade(")
        self.assertGreater(balance, guard)
        self.assertGreater(preflight, guard)
        self.assertIn('"reason": "AUTO_OFF"', order)
        self.assertIn("manual={bool(is_manual)}", order)
        self.assertNotIn("is_observation_mode() and not is_manual", order)

    def test_auto_switch_serializes_broker_access_and_refreshes_balance_on_enable(self):
        handler = _function(COMMANDS, "handle_telegram_command")
        self.assertIn("with ORDER_TRANSACTION_LOCK:", handler)
        self.assertIn("with BALANCE_QUERY_LOCK:", handler)
        self.assertIn("with KIS_API_LOCK:", handler)
        self.assertIn("reset_account_balance_cache()", handler)
        self.assertIn("account_balance(mode=_candidate, force=True)", handler)
        on_start = handler.index('if arg in ("on", "true", "1", "auto", "자동"):')
        off_start = handler.index('elif arg in ("off", "false", "0", "관망"):')
        off_end = handler.index("send_telegram_message(", off_start)
        on_block = handler[on_start:off_start]
        off_block = handler[off_start:off_end]
        self.assertIn("OBSERVATION_MODE = False", on_block)
        self.assertIn("reset_account_balance_cache()", on_block)
        self.assertIn("OBSERVATION_MODE = True", off_block)
        self.assertNotIn("reset_account_balance_cache()", off_block)

    def test_status_does_not_query_or_misreport_zero_balances_when_off(self):
        handler = _function(COMMANDS, "handle_telegram_command")
        status_start = handler.index('elif cmd in ["/st","/status"]:')
        status_end = handler.index('elif cmd in ["/mo","/mode"]:', status_start)
        status = handler[status_start:status_end]
        self.assertIn("if is_observation_mode():", status)
        self.assertIn("KIS 계좌: AUTO OFF — 조회하지 않음", status)
        self.assertLess(status.index("if is_observation_mode():"), status.index("account_balance("))

    def test_broker_monitor_threads_are_paused_when_auto_off(self):
        for name in ("stop_loss_thread", "manual_position_guard_thread", "range_guard_thread",
                     "_market_close_liquidation_tick"):
            block = _function(SERVER, name)
            self.assertIn("is_observation_mode()", block, name)
        close_runner = _function(SERVER, "_market_close_liquidation_tick")
        self.assertLess(close_runner.index("if is_observation_mode():"), close_runner.index("account_balance("))

    def test_manual_telegram_commands_cannot_bypass_auto_off(self):
        handler = _function(COMMANDS, "handle_telegram_command")
        guard = handler.index('if is_observation_mode() and cmd in {')
        order_audit = handler.index("_trade_audit_commands")
        self.assertLess(guard, order_audit)
        self.assertIn('"/b", "/bu", "/buy", "/sell", "/se"', handler)
        self.assertIn('"/clearpending"', handler)
        self.assertIn("KIS 계좌/주문 API가 차단되어 있습니다", handler)

    def test_market_analysis_remains_active_and_is_not_observation_gated(self):
        self.assertNotIn("is_observation_mode()", REGIME)
        self.assertNotIn("is_observation_mode()", MARKET_DATA)
        self.assertIn('if "/trading/" in request_target.lower()', SERVER)
        self.assertIn("AUTO OFF has no KIS account", SERVER)

    def test_code_versions_are_aligned(self):
        for source in (SERVER, (ROOT / "decision_engine.py").read_text(encoding="utf-8"),
                       (ROOT / "forecast_engine.py").read_text(encoding="utf-8")):
            self.assertIn('VERSION = "12.11.16"', source)


if __name__ == "__main__":
    unittest.main()
