import unittest
from pathlib import Path
from server_runtime_source import load_server_runtime_source

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    load_server_runtime_source()
    + (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")
    + (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
    + (ROOT / "account_runtime.py").read_text(encoding="utf-8")
)


class TestManualPositionGuard(unittest.TestCase):
    def test_manual_and_man_are_identical_aliases_and_default_off(self):
        self.assertIn('elif cmd in ("/manual", "/man"):', SOURCE)
        self.assertIn('"MANUAL_TRADING_ENABLED": False', SOURCE)
        self.assertIn('LIVE_CONFIG["MANUAL_TRADING_ENABLED"] = manual_arg == "on"', SOURCE)

    def test_b_bu_buy_are_identical_aliases(self):
        self.assertIn('elif cmd in ("/b", "/bu", "/buy"):', SOURCE)
        self.assertNotIn('elif cmd in ["/bu", "/buy"]:', SOURCE)
        self.assertIn('elif len(parts) == 2 and parts[1].lower() in ("lev", "inv"):', SOURCE)

    def test_b_without_side_uses_confirmed_final_direction_and_blocks_neutral(self):
        start = SOURCE.index('elif cmd in ("/b", "/bu", "/buy"):')
        end = SOURCE.index('elif cmd in ["/range", "/rg"]:', start)
        block = SOURCE[start:end]
        self.assertIn("if len(parts) == 1:", block)
        self.assertIn('LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")', block)
        self.assertIn('if current_direction == "BULLISH":', block)
        self.assertIn('manual_side = "lev"', block)
        self.assertIn('elif current_direction == "BEARISH":', block)
        self.assertIn('manual_side = "inv"', block)
        self.assertIn("현재 최종 방향이 확정되지 않아 /b 자동 선택을 중단", block)
        self.assertIn('elif len(parts) == 2 and parts[1].lower() in ("lev", "inv"):', block)
        self.assertIn('ticker = target_lev if manual_side == "lev" else target_inv', block)

    def test_b_aliases_are_independent_of_auto_and_manual_toggles(self):
        start = SOURCE.index('elif cmd in ("/b", "/bu", "/buy"):')
        end = SOURCE.index('elif cmd in ["/range", "/rg"]:', start)
        block = SOURCE[start:end]
        self.assertNotIn('MANUAL_TRADING_ENABLED', block)
        self.assertNotIn('MANUAL BUY BLOCKED', block)
        self.assertNotIn('is_observation_mode()', block)
        self.assertNotIn('auto_enabled', block)
        self.assertIn('Explicit Telegram BUY commands are user authorization themselves.', block)
        self.assertIn('reserve_cash=0.0', block)
        self.assertIn('is_manual=True', block)
        self.assertIn('execute_buy(', block)

    def test_manual_status_explains_legacy_flag_does_not_control_direct_buys(self):
        self.assertIn('[MANUAL LEGACY SETTING]', SOURCE)
        self.assertIn('직접 주문 허가와 무관', SOURCE)
        self.assertIn('구버전 호환 설정이며 직접 주문 권한을 바꾸지 않습니다.', SOURCE)

    def test_profit_pct_is_sheet_controlled_and_usa_stop_default_is_three(self):
        self.assertIn('"PROFIT_PCT": 0.0', SOURCE)
        self.assertIn('if "PROFIT_PCT" in row', SOURCE)
        self.assertIn('"HARD_STOP_PERCENT_USA": 3.00', SOURCE)
        self.assertIn('parse_num(row["HARD_STOP_PERCENT_USA"], 3.00)', SOURCE)

    def test_manual_positions_have_both_stop_and_profit_exit_rules(self):
        self.assertIn("def manual_position_guard_thread():", SOURCE)
        self.assertIn('if stop_loss_pct > 0.0 and current_return <= -stop_loss_pct:', SOURCE)
        self.assertIn('elif current_return >= profit_pct:', SOURCE)
        self.assertIn('stop_loss_pct == 0.0 or 0.1 <= stop_loss_pct <= 50.0', SOURCE)
        self.assertIn('is_manual=True,', SOURCE)
        self.assertIn('pending_side": "SELL_SUBMITTING"', SOURCE)

    def test_zero_usa_hard_stop_disables_only_the_emergency_percentage_guard(self):
        self.assertIn('hard_stop_enabled = hard_stop_pct < 0.0', SOURCE)
        self.assertIn('if hard_stop_enabled and current_ret <= hard_stop_pct:', SOURCE)
        self.assertIn('hard={hard_stop_text}', SOURCE)
        self.assertIn('stop_loss_value = LIVE_CONFIG.get(stop_key, stop_default)', SOURCE)
        self.assertIn('stop_loss_pct > 0.0 and current_return <= -stop_loss_pct', SOURCE)
        self.assertIn('"stop_price": (', SOURCE)

    def test_guard_runs_independently_and_global_stop_skips_manual_tickers(self):
        self.assertIn('if mode == "USA" and bool(LIVE_CONFIG.get("AUTO_ENABLED", False)):', SOURCE)
        self.assertIn('계좌 방향 대조 및 3분 전환 정책에 맡깁니다', SOURCE)
        self.assertIn('t_manual_guard.start()', SOURCE)
        self.assertIn('if ticker in _manual_guard_tickers:', SOURCE)
        self.assertIn('MANUAL_PROTECTED_TICKERS.add(ticker)', SOURCE)

    def test_removed_loop_does_not_gate_general_auto_execution(self):
        self.assertNotIn("SOXL_LOOP_ENABLED", SOURCE)
        self.assertNotIn("SOXL_LOOP_ONLY_MODE", SOURCE)
        self.assertNotIn("soxl_loop_trading_thread", SOURCE)
        self.assertIn("def execute_decision(", SOURCE)
        self.assertNotIn("def soxl_accumulation_watcher_thread():", SOURCE)

    def test_manual_buy_and_guard_exits_are_allowed_when_auto_is_off(self):
        self.assertIn("if is_observation_mode() and not _manual_kis_access_active():", SOURCE)
        self.assertIn("def _manual_kis_access_active(", SOURCE)
        self.assertIn("def execute_buy(", SOURCE)
        self.assertIn("is_manual=False", SOURCE)
        self.assertIn("if is_manual:", SOURCE)
        self.assertIn("execute_buy(", SOURCE)
        self.assertIn("is_manual=True,", SOURCE)
        self.assertIn("def manual_position_guard_thread():", SOURCE)

    def test_manual_buy_waits_for_a_fresh_post_sell_balance(self):
        start = SOURCE.index('elif cmd in ("/b", "/bu", "/buy"):')
        end = SOURCE.index('elif cmd in ["/range", "/rg"]:', start)
        block = SOURCE[start:end]
        self.assertIn("_wait_for_fresh_account_balance(", block)
        self.assertIn("MANUAL_BUY_BALANCE_WAIT_SEC", block)
        self.assertIn("잔고 조회 제한에 걸린 이전 캐시로는 매수하지 않습니다.", block)
        wait_position = block.index("_wait_for_fresh_account_balance(")
        cache_guard_position = block.index("if pre_ts <= 0 or time.time() - pre_ts > 15.0:")
        self.assertLess(wait_position, cache_guard_position)

    def test_sell_fill_marks_balance_snapshot_as_invalid_until_refreshed(self):
        self.assertIn('LIVE_CONFIG.setdefault("_LAST_SELL_FILL_TS", {})', SOURCE)
        self.assertIn('BALANCE_CACHE[_sell_mode]["timestamp"] = 0', SOURCE)

    def test_manual_buy_waits_for_a_fresh_post_sell_balance(self):
        start = SOURCE.index('elif cmd in ("/b", "/bu", "/buy"):')
        end = SOURCE.index('elif cmd in ["/range", "/rg"]:', start)
        block = SOURCE[start:end]
        self.assertIn("_wait_for_fresh_account_balance(", block)
        self.assertIn("MANUAL_BUY_BALANCE_WAIT_SEC", block)
        self.assertIn("잔고 조회 제한에 걸린 이전 캐시로는 매수하지 않습니다.", block)
        self.assertNotIn(
            "if pre_ts <= 0 or time.time() - pre_ts > 15.0:",
            block,
        )

    def test_sell_fill_marks_balance_snapshot_as_invalid_until_refreshed(self):
        self.assertIn('LIVE_CONFIG.setdefault("_LAST_SELL_FILL_TS", {})', SOURCE)
        self.assertIn('BALANCE_CACHE[_sell_mode]["timestamp"] = 0', SOURCE)

    def test_manual_positions_are_not_scheduled_for_market_close_liquidation(self):
        self.assertNotIn("def _close_manual_positions_at_market_close(", SOURCE)
        self.assertNotIn("_close_manual_positions_at_market_close(", SOURCE)
        self.assertNotIn("close_all_positions_at_market_close(", SOURCE)
        # Independent manual stop-loss and take-profit monitoring remains active.
        self.assertIn("def manual_position_guard_thread():", SOURCE)
        self.assertIn("if stop_loss_pct > 0.0 and current_return <= -stop_loss_pct:", SOURCE)
        self.assertIn("elif current_return >= profit_pct:", SOURCE)


    def test_version_matches_current_source(self):
        version_line = next(line for line in SOURCE.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^[0-9]{1,2}[.][0-9]{2}[.][0-9]{2}$")
        self.assertIn(f"# Version: {version}", SOURCE.splitlines()[:10])


if __name__ == "__main__":
    unittest.main()
