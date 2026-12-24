"""Regression tests for recovery of stale Decision Engine SELL latches."""
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
POSITION_EXIT = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")


def _function(source, name):
    start = source.index(f"def {name}(")
    end = source.find("\ndef ", start + 5)
    return source[start:] if end < 0 else source[start:end]


class DecisionEnginePendingSellRecoveryTests(unittest.TestCase):
    def _run_pending_reconcile(
        self,
        *,
        order_no="ORDER-1",
        current_qty=11,
        broker_result=None,
        registry_record=None,
        age_sec=120,
        status="PENDING",
        cancel_confirmed=False,
        fully_filled=False,
        filled_qty=0.0,
    ):
        now = time.time()
        position = {
            "ticker": "SOXL",
            "qty": 11,
            "exit_requested": True,
            "exit_reason": "USA_STRATEGY:BEARISH",
            "last_order_attempt_ts": now - 120,
        }
        pending = {
            "side": "SELL",
            "ticker": "SOXL",
            "before_qty": 11,
            "requested_qty": 11,
            "order_no": order_no,
            "order_orgno": "ORG-1",
            "status": status,
            "cancel_confirmed": cancel_confirmed,
            "fully_filled": fully_filled,
            "filled_qty": filled_qty,
            "created_at": now - age_sec,
        }
        state = {
            "pending_orders": {"KOR": None, "USA": pending},
            "positions": {"KOR": None, "USA": position},
        }
        registry = {"orders": {}}
        if registry_record:
            registry["orders"]["USA:SOXL"] = dict(registry_record)
        calls = []
        cache = {"USA": {"timestamp": 0.0, "holdings": {}}}

        def market_holdings(mode):
            calls.append(("balance", mode))
            cache["USA"] = {
                "timestamp": time.time() + 0.001,
                "holdings": {"SOXL": {"qty": current_qty}},
            }
            return {"SOXL": {"qty": current_qty}}

        def record(mode, ticker, order_no, order_orgno, requested_qty, filled_qty, reason):
            calls.append(("record", order_no, requested_qty, reason))
            registry["orders"][f"{mode}:{ticker}"] = {
                "order_no": order_no,
                "order_orgno": order_orgno,
                "requested_qty": requested_qty,
                "known_filled_qty": filled_qty,
            }

        def broker_reconcile(mode, ticker):
            calls.append(("broker_reconcile", mode, ticker))
            return dict(broker_result or {
                "pending": True,
                "resolved": True,
                "status": "CANCELLED",
                "filled_qty": 0.0,
                "order_no": order_no,
            })

        namespace = {
            "time": time,
            "LIVE_CONFIG": {"ORDER_SELL_ENGINE_PENDING_RECONCILE_AFTER_SEC": 15.0},
            "BALANCE_CACHE": cache,
            "COL_SUMM": 1,
            "_safe_int": lambda value: int(float(value or 0)),
            "_decision_engine_market_holdings": market_holdings,
            "_decision_engine_holding_qty": lambda mode, holdings, ticker: int(
                float((holdings.get(ticker) or {}).get("qty", 0) or 0)
            ),
            "_auto_sell_cancel_pending_state": lambda: registry,
            "_auto_sell_cancel_pending_record": record,
            "_auto_sell_cancel_pending_reconcile": broker_reconcile,
            "_decision_engine_trade_state_save": lambda: calls.append(("save",)),
            "log_event_keepalive": lambda *args, **kwargs: calls.append(("event", args[0])),
            "log_to_file": lambda *args, **kwargs: calls.append(("file", args[0])),
            "log_to_all": lambda *args, **kwargs: calls.append(("all", args[1])),
        }
        exec(_function(SERVER, "_decision_engine_reconcile_pending"), namespace)
        result = namespace["_decision_engine_reconcile_pending"](
            "USA", state, {"SOXL": {"qty": 11}}
        )
        return result, state, calls, cache, registry

    def test_engine_reconciler_uses_existing_kis_cancel_and_fill_protection(self):
        reconcile = _function(SERVER, "_decision_engine_reconcile_pending")
        self.assertIn("_auto_sell_cancel_pending_state()", reconcile)
        self.assertIn("_auto_sell_cancel_pending_record(", reconcile)
        self.assertIn("_auto_sell_cancel_pending_reconcile(mode, ticker)", reconcile)
        self.assertIn('"broker_order_resolved"', reconcile)
        self.assertIn('terminal_confirmed', reconcile)
        self.assertIn('balance_timestamp < reconciled_at', reconcile)
        self.assertIn('return "RETRY"', reconcile)

    def test_process_exit_persists_order_ids_and_waits_before_balance_partial_reconcile(self):
        process_exit = _function(POSITION_EXIT, "_decision_engine_process_exit")
        self.assertIn('"requested_qty": qty', process_exit)
        self.assertIn('"order_no": ""', process_exit)
        self.assertIn('"order_orgno": ""', process_exit)
        self.assertIn('"order_orgno": str(order.get("order_orgno")', process_exit)
        self.assertIn('"CANCELLED"', process_exit)
        broker_status_at = process_exit.index('status in ("PENDING", "PARTIAL", "FILLED"')
        remaining_qty_at = process_exit.index(
            "remaining = _decision_engine_holding_qty(mode, after_holdings, ticker)"
        )
        self.assertLess(broker_status_at, remaining_qty_at)

    def test_engine_confirmed_partial_order_uses_aggregate_fills_without_recancelling(self):
        result, state, calls, _cache, _registry = self._run_pending_reconcile(
            current_qty=7,
            status="PARTIAL",
            cancel_confirmed=True,
            filled_qty=4.0,
        )
        self.assertEqual(result, "RETRY")
        self.assertIsNone(state["pending_orders"]["USA"])
        self.assertEqual(state["positions"]["USA"]["qty"], 7)
        self.assertFalse(any(call[0] == "broker_reconcile" for call in calls))

    def test_cancelled_order_reconciles_then_allows_remaining_quantity_retry(self):
        result, state, calls, cache, _registry = self._run_pending_reconcile(
            current_qty=11,
            broker_result={
                "pending": True, "resolved": True, "status": "CANCELLED",
                "filled_qty": 0.0, "order_no": "ORDER-1",
            },
        )
        self.assertEqual(result, "RETRY")
        self.assertIsNone(state["pending_orders"]["USA"])
        self.assertEqual(state["positions"]["USA"]["qty"], 11)
        self.assertTrue(state["positions"]["USA"]["exit_requested"])
        self.assertEqual(state["positions"]["USA"]["last_order_attempt_ts"], 0.0)
        self.assertGreater(cache["USA"]["timestamp"], 0.0)
        self.assertIn(("broker_reconcile", "USA", "SOXL"), calls)

    def test_partial_fill_retries_only_the_post_cancel_remaining_balance(self):
        result, state, _calls, _cache, _registry = self._run_pending_reconcile(
            current_qty=7,
            broker_result={
                "pending": True, "resolved": True, "status": "PARTIAL",
                "filled_qty": 4.0, "order_no": "ORDER-1",
            },
        )
        self.assertEqual(result, "RETRY")
        self.assertIsNone(state["pending_orders"]["USA"])
        self.assertEqual(state["positions"]["USA"]["qty"], 7)
        self.assertTrue(state["positions"]["USA"]["exit_requested"])

    def test_filled_order_with_stale_unchanged_balance_does_not_resubmit(self):
        result, state, _calls, _cache, _registry = self._run_pending_reconcile(
            current_qty=11,
            broker_result={
                "pending": True, "resolved": True, "status": "FILLED",
                "filled_qty": 11.0, "order_no": "ORDER-1",
            },
        )
        self.assertEqual(result, "WAIT")
        self.assertIsInstance(state["pending_orders"]["USA"], dict)
        self.assertTrue(state["pending_orders"]["USA"]["broker_order_resolved"])

    def test_incomplete_registry_record_is_repaired_from_engine_order_id(self):
        result, _state, calls, _cache, registry = self._run_pending_reconcile(
            registry_record={"order_no": ""},
            current_qty=11,
            broker_result={
                "pending": True, "resolved": True, "status": "CANCELLED",
                "filled_qty": 0.0, "order_no": "ORDER-1",
            },
        )
        self.assertEqual(result, "RETRY")
        self.assertEqual(registry["orders"]["USA:SOXL"]["order_no"], "ORDER-1")
        self.assertTrue(any(call[0] == "record" for call in calls))

    def test_missing_order_id_remains_fail_closed(self):
        result, state, calls, _cache, registry = self._run_pending_reconcile(
            order_no="",
            current_qty=11,
        )
        self.assertEqual(result, "WAIT")
        self.assertIsInstance(state["pending_orders"]["USA"], dict)
        self.assertFalse(any(call[0] == "broker_reconcile" for call in calls))
        self.assertEqual(registry["orders"], {})

    def test_unresolved_broker_order_never_clears_engine_latch(self):
        result, state, _calls, _cache, _registry = self._run_pending_reconcile(
            broker_result={
                "pending": True, "resolved": False,
                "status": "PENDING_CANCEL_UNCERTAIN",
                "filled_qty": 0.0, "order_no": "ORDER-1",
            }
        )
        self.assertEqual(result, "WAIT")
        self.assertIsInstance(state["pending_orders"]["USA"], dict)

    def test_young_sell_latch_waits_for_initial_fill_verification_grace(self):
        result, state, calls, _cache, _registry = self._run_pending_reconcile(
            age_sec=3,
        )
        self.assertEqual(result, "WAIT")
        self.assertIsInstance(state["pending_orders"]["USA"], dict)
        self.assertFalse(any(call[0] == "broker_reconcile" for call in calls))


if __name__ == "__main__":
    unittest.main()
