"""Regression coverage for the independent /rg USA account range guard."""

from pathlib import Path
from server_runtime_source import load_server_runtime_source
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    load_server_runtime_source()
    + (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")
)


def _block(start_marker, end_marker):
    start = SOURCE.index(start_marker)
    end = SOURCE.index(end_marker, start + len(start_marker))
    return SOURCE[start:end]


class USARangeGuardTests(unittest.TestCase):
    def test_version_matches_current_source(self):
        version_line = next(line for line in SOURCE.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f"# Version: {version}", SOURCE.splitlines()[:10])

    def test_rg_command_reads_the_live_usa_account_and_reports_positions(self):
        command = _block(
            '    elif cmd in ["/range", "/rg"]:',
            '    elif cmd in ["/exit", "/ex"]:',
        )
        self.assertIn('account_balance(mode="USA", force=True)', command)
        self.assertIn("_rg_display_lines", command)
        self.assertIn("_rg_tickers", command)
        self.assertIn("현재 미국 계좌 보유 종목", command)
        self.assertIn('RANGE_GUARD_STATE_PATH', SOURCE)

    def test_rg_is_not_gated_by_auto_or_exit(self):
        command = _block(
            '    elif cmd in ["/range", "/rg"]:',
            '    elif cmd in ["/exit", "/ex"]:',
        )
        self.assertNotIn('LIVE_CONFIG["EXIT_CONTROL_ACTIVE"] =', command)
        self.assertNotIn("if is_observation_mode():", command)
        self.assertIn("계좌조회와 매도 감시는 /auto on 상태에서만 수행한다", command)
        monitor = _block("def range_guard_thread():", "def manual_position_guard_thread():")
        self.assertIn('account_balance(mode="USA", force=True)', monitor)
        self.assertNotIn("EXIT_CONTROL_ACTIVE", monitor)

    def test_trigger_uses_strict_absolute_price_bounds(self):
        monitor = _block("def range_guard_thread():", "def manual_position_guard_thread():")
        self.assertIn('current_price < low', monitor)
        self.assertIn('current_price > high', monitor)
        self.assertIn('trigger_price < low', monitor)
        self.assertIn('trigger_price > high', monitor)
        self.assertIn('fetch_current_price(ticker, mode="USA")', monitor)

    def test_range_guard_sells_full_refreshed_account_quantity(self):
        monitor = _block("def range_guard_thread():", "def manual_position_guard_thread():")
        self.assertIn('account_balance(mode="USA", force=True)', monitor)
        self.assertIn('sell_qty = max(0.0, float(trigger_info.get("qty", 0) or 0))', monitor)
        self.assertIn('ticker,\n                    "SELL",\n                    sell_qty,', monitor)
        self.assertIn("is_manual=True", monitor)
        self.assertIn("is_range_guard=True", monitor)

    def test_duplicate_sells_are_locked_until_order_reconciliation(self):
        monitor = _block("def range_guard_thread():", "def manual_position_guard_thread():")
        self.assertIn('current_state.setdefault("pending_orders", {})[ticker]', monitor)
        self.assertIn("RANGE_GUARD_PENDING_TICKERS.add(ticker)", monitor)
        self.assertIn("RANGE_GUARD_PENDING_TICKERS", SOURCE)
        self.assertIn("def _query_order_fill(", SOURCE)
        self.assertIn('if side == "SELL" and ticker in RANGE_GUARD_PENDING_TICKERS and not is_range_guard:', SOURCE)

    def test_monitor_starts_on_boot_and_restores_saved_state(self):
        monitor = _block("def range_guard_thread():", "def manual_position_guard_thread():")
        self.assertIn("_range_guard_load_state()", monitor)
        self.assertIn('t_range_guard.start()', SOURCE)
        self.assertIn('range_guard_state.json', SOURCE)

    def test_off_only_stops_new_triggers_and_preserves_pending_orders(self):
        command = _block(
            '    elif cmd in ["/range", "/rg"]:',
            '    elif cmd in ["/exit", "/ex"]:',
        )
        off = command[command.index('if len(parts) == 2 and parts[1].lower() == "off":'):]
        self.assertIn('_rg_state["active"] = False', off)
        self.assertIn('_rg_state["tickers"] = list((_rg_state.get("pending_orders") or {}).keys())', off)
        self.assertIn("pending_orders", off)
        self.assertIn("RANGE_GUARD_PENDING_TICKERS.update(", off)
        self.assertIn("AUTO OFF에서는 KIS 미체결 조회/잔고 대조가 중단", off)


if __name__ == "__main__":
    unittest.main()
