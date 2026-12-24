"""Regression checks for automatic USA Decision Engine exit pricing."""
from pathlib import Path
import unittest

from position_exit_runtime import (
    _decision_engine_clear_retired_usa_vertex_exit,
    install_position_exit_runtime,
)


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")


class UsaDecisionExitQuoteFallbackTests(unittest.TestCase):
    def test_retired_vertex_exit_latch_is_cleared_without_touching_position(self):
        position = {
            "ticker": "SOXL", "qty": 10, "direction": "BULLISH",
            "exit_requested": True,
            "exit_reason": "USA_VERTEX_DETECTION:OPPOSITE_ENTRY_SIGNAL:OLD_KEY",
            "exit_source": "DECISION_ENGINE", "last_order_attempt_ts": 123.0,
        }
        self.assertTrue(_decision_engine_clear_retired_usa_vertex_exit("USA", position))
        self.assertEqual(position["ticker"], "SOXL")
        self.assertEqual(position["qty"], 10)
        self.assertFalse(position["exit_requested"])
        self.assertEqual(position["exit_reason"], "")
        self.assertNotIn("exit_source", position)
        self.assertEqual(position["last_order_attempt_ts"], 0.0)

    def test_retired_vertex_guard_runs_before_any_sell_submission(self):
        start = SOURCE.index("def _decision_engine_process_exit(")
        end = SOURCE.index("def _decision_engine_clear_stale_sell_pending(", start)
        process_exit = SOURCE[start:end]
        guard_at = process_exit.index("_decision_engine_clear_retired_usa_vertex_exit(")
        order_at = process_exit.index("execute_order(")
        self.assertLess(guard_at, order_at)
        self.assertIn("_decision_engine_trade_state_save()", process_exit[guard_at:order_at])
        self.assertIn("새 STR V1.1 완료봉 반전 신호 대기", process_exit[guard_at:order_at])

    def test_runtime_installer_registers_retired_vertex_exit_guard(self):
        namespace = {}
        installed = install_position_exit_runtime(namespace)
        self.assertIn("_decision_engine_clear_retired_usa_vertex_exit", installed)
        guard = installed["_decision_engine_clear_retired_usa_vertex_exit"]
        self.assertIs(guard.__globals__, namespace)

        position = {
            "ticker": "SOXL",
            "qty": 10,
            "exit_requested": True,
            "exit_reason": "USA_VERTEX_DETECTION:OLD_KEY",
        }
        self.assertTrue(guard("USA", position))
        self.assertFalse(position["exit_requested"])

    def test_current_str_exit_and_non_usa_exit_are_not_cleared(self):
        for mode, reason in (
            ("USA", "USA_STRATEGY:STRUCTURE_EXIT:NEW_KEY"),
            ("KOR", "USA_VERTEX_DETECTION:OLD_KEY"),
        ):
            position = {"ticker": "SOXL", "exit_requested": True, "exit_reason": reason}
            before = dict(position)
            self.assertFalse(_decision_engine_clear_retired_usa_vertex_exit(mode, position))
            self.assertEqual(position, before)

    def test_normal_usa_exit_uses_bid1_then_last_fallback(self):
        start = SOURCE.index('        if mode == "USA":', SOURCE.index("def _decision_engine_process_exit"))
        end = SOURCE.index('        else:\n            execute_order(', start)
        block = SOURCE[start:end]
        self.assertIn('best_bid, _best_ask = fetch_usa_bid_ask(ticker)', block)
        normalized_block = " ".join(block.split())
        self.assertIn('latest_price = float( fetch_current_price(ticker, mode="USA") or 0.0 )', normalized_block)
        self.assertIn('sell_price_source = "LAST_FALLBACK"', block)
        self.assertNotIn('if not bid or float(bid) <= 0:', block)
        self.assertIn('유효한 매도 가격 확인 후 재시도', block)

    def test_flash_crash_exit_keeps_bid1_based_aggressive_price(self):
        self.assertIn('usa_sell_price = float(usa_flash_crash_limit_price)', SOURCE)
        self.assertIn('FLASH_CRASH_BID1_MINUS_TICK', SOURCE)

    def test_failed_exit_logs_broker_status_and_reason(self):
        self.assertIn('[DECISION EXIT ORDER NOT CONFIRMED]', SOURCE)
        self.assertIn('order_reason[:180]', SOURCE)
        self.assertIn('주문상태=', SOURCE)


if __name__ == "__main__":
    unittest.main()
