"""Regression coverage for safe BUY/SELL cancel-and-retry execution."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
ORDER = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
RISK = (ROOT / "trade_risk_runtime.py").read_text(encoding="utf-8")
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
POSITION_EXIT = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")


class OrderCancelAndRetryTests(unittest.TestCase):
    def _function(self, source, name):
        start = source.index(f"def {name}(")
        next_def = source.find("\ndef ", start + 5)
        return source[start:] if next_def < 0 else source[start:next_def]

    def test_release_version_and_retry_configuration(self):
        version_line = next(
            line for line in SERVER.splitlines()
            if line.startswith("# Version:")
        )
        version = version_line.split(":", 1)[1].strip()
        self.assertIn(f"# Version: {version}", SERVER)
        self.assertIn(f'VERSION = "{version}"', SERVER)
        self.assertIn('"ORDER_RETRY_TIMEOUT_SEC": 30.0', SERVER)
        self.assertIn('"ORDER_CANCEL_VERIFY_TIMEOUT_SEC": 8.0', SERVER)
        self.assertIn('"ORDER_MAX_ATTEMPTS": 3', SERVER)
        self.assertIn('"ORDER_SELL_ENGINE_PENDING_RECONCILE_AFTER_SEC": 15.0', SERVER)
        self.assertIn('"ORDER_SELL_CANCEL_VERIFY_INTERVAL_SEC": 0.75', SERVER)
        self.assertIn('"ORDER_SELL_MAX_ATTEMPTS": 3', SERVER)

    def test_buy_and_sell_cancel_then_verify_the_same_order_before_retry(self):
        execute = self._function(ORDER, "_execute_order_impl")
        cancel_at = execute.index("cancel_working_order(")
        verify_at = execute.index("_query_order_fill(", cancel_at)
        self.assertLess(cancel_at, verify_at)
        self.assertIn('ticker, side, mode, order_no, qty', execute[verify_at:verify_at + 400])
        self.assertIn('query_working_order_presence(', execute)
        self.assertIn('ticker, side, mode, order_no', execute)
        self.assertIn('open_order_status', execute)
        self.assertIn('== "CLOSED"', execute)
        self.assertIn('ORDER_CANCEL_NOT_CONFIRMED', execute)
        self.assertIn('uapi/domestic-stock/v1/trading/inquire-psbl-rvsecncl', RISK)
        self.assertIn('uapi/overseas-stock/v1/trading/inquire-nccs', RISK)

    def test_uncertain_cancel_never_allows_another_automatic_sell(self):
        execute = self._function(ORDER, "execute_order")
        self.assertIn('status == "PENDING_CANCEL_UNCERTAIN"', execute)
        self.assertIn('pending_cancel_uncertain', execute)
        self.assertIn('not bool(last_result.get("cancel_confirmed", False))', execute)
        self.assertIn('"PENDING_CANCEL_UNCERTAIN"', execute)

    def test_retry_uses_only_remaining_quantity_and_refreshes_automatic_quote(self):
        execute = self._function(ORDER, "execute_order")
        self.assertIn("attempt_qty = max(0.0, requested_qty - total_filled)", execute)
        self.assertIn("order_price if (is_manual or attempts_used == 1) else None", execute)
        self.assertIn("attempts_used >= max_attempts", execute)
        self.assertIn("min(3, max(1, configured_attempts))", execute)
        self.assertIn('side_key in {"BUY", "SELL"}', execute)

    def test_fill_verification_waits_thirty_seconds_and_tracks_partial_fill(self):
        verifier = self._function(RISK, "verify_order_fill")
        self.assertIn('ORDER_RETRY_TIMEOUT_SEC", 30.0', verifier)
        self.assertIn('query_status == "FILLED"', verifier)
        self.assertIn('query_filled > float(last.get("filled_qty", 0) or 0)', verifier)
        self.assertIn('last["status"] = "PARTIAL"', verifier)
        self.assertNotIn('if q.get("status") in ("FILLED","PARTIAL"): return q', verifier)

    def test_usa_automatic_strategy_exit_uses_shared_sell_retry_policy(self):
        start = POSITION_EXIT.index('        if mode == "USA":')
        end = POSITION_EXIT.index('        else:\n            execute_order(', start)
        usa_exit = POSITION_EXIT[start:end]
        self.assertIn('is_manual=False', usa_exit)
        self.assertNotIn('single_attempt=True', usa_exit)

    def test_retry_runs_for_both_sides_unless_single_attempt_is_explicit(self):
        execute = self._function(ORDER, "execute_order")
        gate = execute[execute.index("order_retry_enabled = side_key"):execute.index("attempt_qty = requested_qty")]
        self.assertIn('side_key in {"BUY", "SELL"}', gate)
        self.assertIn("if order_retry_enabled and not single_attempt", gate)
        self.assertNotIn("not is_manual", gate)

    def test_uncertain_buy_or_sell_is_persisted_and_reconciled_before_next_order(self):
        execute = self._function(ORDER, "execute_order")
        state = self._function(ORDER, "_auto_sell_cancel_pending_state")
        self.assertIn("AUTO_SELL_CANCEL_UNCERTAIN_STATE_PATH", SERVER)
        self.assertIn("AUTO_SELL_CANCEL_UNCERTAIN_STATE_LOCK", SERVER)
        self.assertIn("write_json_state_file_atomic(", ORDER)
        self.assertIn("_auto_sell_cancel_pending_record(", execute)
        self.assertIn("_auto_sell_cancel_pending_reconcile(", execute)
        self.assertIn("mode_key, ticker_key, side_key", execute)
        self.assertIn("PREVIOUS_ORDER_STILL_UNCERTAIN", execute)
        self.assertIn('registry_side != "SELL"', SERVER)
        self.assertIn("PENDING_BUY_", SERVER)
        pending = self._function(ORDER, "_auto_sell_cancel_pending_reconcile")
        self.assertIn('record.get("side") or "SELL"', pending)
        self.assertIn("state_file_unreadable", state)
        self.assertIn("AUTO_SELL_CANCEL_STATE_UNREADABLE", ORDER)

    def test_failure_to_persist_uncertain_order_turns_auto_off(self):
        execute = self._function(ORDER, "execute_order")
        self.assertIn('LIVE_CONFIG["AUTO_ENABLED"] = False', execute)
        self.assertIn("global OBSERVATION_MODE", execute)
        self.assertIn("OBSERVATION_MODE = True", execute)

    def test_open_order_verifier_is_exported_by_trade_risk_runtime(self):
        install = self._function(RISK, "install_trade_risk_runtime")
        self.assertIn('"query_working_order_presence"', install)
        verifier = self._function(RISK, "query_working_order_presence")
        self.assertIn('"INQR_DVSN_1": "0"', verifier)
        self.assertIn('"INQR_DVSN_2": "1" if side == "SELL" else "2"', verifier)
        self.assertIn('"OVRS_EXCG_CD": _usa_exchange_for_ticker(ticker)', verifier)
        self.assertIn("inquire-psbl-rvsecncl", verifier)
        self.assertIn("inquire-nccs", verifier)

    def test_cancel_helper_routes_to_supported_kis_cancel_apis(self):
        cancel = self._function(RISK, "cancel_working_order")
        self.assertIn("_cancel_passive_entry_order(ticker, mode, order_no, order_orgno)", cancel)
        self.assertIn("uapi/domestic-stock/v1/trading/order-rvsecncl", cancel)
        self.assertIn('"RVSE_CNCL_DVSN_CD": "02"', cancel)


if __name__ == "__main__":
    unittest.main()
