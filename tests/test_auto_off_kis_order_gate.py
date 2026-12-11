"""AUTO OFF must disable only automatic KIS order submission."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
ORDER = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
REGIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
EXIT = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")


def _function(source, name):
    marker = f"def {name}("
    start = source.index(marker)
    end = source.find("\ndef ", start + len(marker))
    return source[start:] if end < 0 else source[start:end]


class AutoOffKisOrderGateTests(unittest.TestCase):
    def test_auto_off_is_checked_at_the_kis_order_boundary(self):
        # Check once after every validation, and again immediately before KIS POST.
        self.assertGreaterEqual(ORDER.count("_auto_off_blocks_kis_submit("), 3)
        self.assertIn('_auto_off_blocks_kis_submit("after-preflight")', ORDER)
        self.assertIn('_auto_off_blocks_kis_submit("before-kis-post")', ORDER)
        self.assertIn('"reason": "AUTO_OFF"', ORDER)
        self.assertIn("if is_observation_mode() and is_manual:", ORDER)
        preflight = ORDER.index("pf = preflight_trade(")
        gate = ORDER.index('_auto_off_blocks_kis_submit("before-kis-post")')
        sheet_request = ORDER.index("_order_request_message =")
        kis_post = ORDER.index('kis_request("POST", url')
        self.assertLess(preflight, gate)
        self.assertLess(gate, sheet_request)
        self.assertLess(sheet_request, kis_post)

    def test_auto_off_does_not_skip_decision_preflight_or_read_only_queries(self):
        self.assertIn("preflight_trade(", ORDER)
        self.assertIn("account_balance(mode=mode,force=True)", ORDER)
        self.assertIn("execute_order(", ORDER)
        self.assertNotIn("record_usa_observation_virtual_signal(", ORDER)
        self.assertNotIn('update_trading_status(state="OBSERVATION"', ORDER)

    def test_market_session_and_direction_analysis_are_not_auto_gated(self):
        session = _function(SERVER, "is_regular_auto_trade_session")
        self.assertNotIn("is_observation_mode()", session)
        self.assertNotIn("is_observation_mode()", REGIME)
        self.assertNotIn("is_observation_mode()", EXIT)
        self.assertIn("_daily_single_trade_submit_buy(", REGIME)

    def test_stops_and_market_close_supervision_continue_when_auto_is_off(self):
        stop_thread = _function(SERVER, "stop_loss_thread")
        stop_executor = _function(SERVER, "_execute_stop_loss_order")
        close_runner = _function(SERVER, "_market_close_liquidation_tick")
        self.assertNotIn("if is_observation_mode():", stop_thread)
        self.assertNotIn("if is_observation_mode():", stop_executor)
        self.assertNotIn("if is_observation_mode():", close_runner)
        self.assertIn("execute_order(", stop_executor)
        self.assertIn("AUTO_OFF", stop_executor)
        self.assertIn("execute_order(", close_runner)
        self.assertIn("AUTO_OFF", close_runner)

    def test_auto_off_close_supervisor_monitors_strategy_holding_without_ordering(self):
        close_runner = _function(SERVER, "_market_close_liquidation_tick")
        guard = close_runner.index("if not is_manual and is_observation_mode():")
        order = close_runner.index('execute_order(\n                ticker, "SELL", order_qty')
        self.assertLess(guard, order)
        self.assertIn("AUTO OFF — 전략 자동청산 주문 미실행", close_runner)
        self.assertIn("continue", close_runner[guard:order])
        self.assertIn("pending_orders.get(ticker)", close_runner[:guard])

    def test_market_close_balance_refresh_is_throttled(self):
        close_runner = _function(SERVER, "_market_close_liquidation_tick")
        self.assertIn('"_MARKET_CLOSE_BALANCE_REFRESH_TS"', close_runner)
        self.assertIn("cached_balance_age >= 10.0", close_runner)
        self.assertIn("time.time() - last_close_refresh >= 10.0", close_runner)

    def test_account_adoption_and_daily_buy_validation_continue_when_auto_is_off(self):
        adoption = _function(SERVER, "_daily_single_trade_adopt_opposite_account_holding")
        daily_buy_start = SERVER.index("def _daily_single_trade_submit_buy(")
        daily_buy_end = SERVER.index(
            "# ==============================================================================\n# 11.30.12",
            daily_buy_start,
        )
        daily_buy = SERVER[daily_buy_start:daily_buy_end]
        self.assertNotIn("is_observation_mode()", adoption)
        self.assertNotIn(
            'if is_observation_mode():\n        log_event_keepalive(', daily_buy
        )
        self.assertIn("_decision_engine_market_holdings(mode)", daily_buy)
        self.assertIn("AUTO_OFF", daily_buy)


if __name__ == "__main__":
    unittest.main()
