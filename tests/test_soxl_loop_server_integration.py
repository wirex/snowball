import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestSOXLLoopServerIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.watcher = (ROOT / "soxl_accumulation_watcher.py").read_text(encoding="utf-8")

    def test_auto_off_blocks_general_strategy_orders_but_manual_b_guard_is_independent(self):
        self.assertIn("OBSERVATION_MODE = True", self.server)
        self.assertIn("if is_observation_mode() and not is_manual:", self.server)
        self.assertIn("if is_observation_mode():", self.server)
        self.assertIn("if current_return <= -stop_loss_pct:", self.server)
        self.assertIn('elif current_return >= profit_pct:', self.server)
        self.assertIn('order_price=round(current_bid, price_digits)', self.server)
        self.assertIn('STOP_ARM_TS"] = time.time() + 180', self.server)
        self.assertIn('LIVE_CONFIG["MANUAL_TRADING_ENABLED"] = manual_arg == "on"', self.server)
        self.assertIn("자동매매=OFF (서버 시작 관망)", self.server)
        self.assertNotIn("LOOP ONLY — 일반 알고리즘 자동주문 차단", self.server)

    def test_loop_uses_total_account_equity_and_not_cash_only(self):
        start = self.server.index("def _soxl_loop_total_equity_krw")
        end = self.server.index("\ndef ", start + 5)
        block = self.server[start:end]
        self.assertIn('account_balance(mode="KOR"', block)
        self.assertIn('account_balance(mode="USA"', block)
        self.assertIn("total =", block)
        self.assertIn("total_eval", block)


    def test_loop_wait_status_shows_each_entry_gate_with_signal_lights(self):
        start = self.server.index("def _soxl_loop_notify_wait_status(")
        end = self.server.index("\ndef soxl_loop_trading_thread(", start + 5)
        block = self.server[start:end]
        for label in (
            "USA 정규장:",
            "QUANT 방향 확정:",
            "방향 일치:",
            "감시 데이터 준비:",
            "감시 단계:",
            "진입 위험 차단:",
            "구조 유효성:",
            "재진입 초기화:",
            "쿨다운:",
            "계좌/예산:",
        ):
            self.assertIn(label, block)
        self.assertIn("🟢", block)
        self.assertIn("🔴", block)
        self.assertIn("🟡", block)
        self.assertIn('"entry_gates": entry_gates', block)
        self.assertIn('VERSION = "11.26.12"', self.server)
        self.assertGreaterEqual(
            self.server.count("account_gate_ok=False"),
            3,
        )
        self.assertIn("🟢 정규장 | 🟢 방향 일치 | 🟢 BUY1_READY", self.server)

    def test_loop_controls_are_read_from_unified_vertical_setting(self):
        self.assertIn('setting_ws = doc.worksheet("SETTING")', self.server)
        self.assertIn("def read_setting_sheet_mapping(setting_ws):", self.server)
        self.assertIn("sync_loop_sheet_settings(row)", self.server)
        self.assertNotIn('doc.worksheet("SETTING_LOOP")', self.server)
        self.assertIn('"SOXL_LOOP_MAX_ALLOC_PCT"', self.server)
        self.assertIn('"SOXL_LOOP_BUY1_PCT"', self.server)
        self.assertIn('return mapping, "VERTICAL"', self.server)

    def test_live_loop_is_off_by_default_and_owns_usa_strategy_tickers(self):
        self.assertIn('"SOXL_LOOP_ENABLED": False', self.server)
        self.assertIn('"SOXL_LOOP_PAPER_MODE": True', self.server)
        self.assertIn("SOXL_LOOP_OWNS_USA_ORDERS", self.server)
        self.assertIn("soxl_loop_trading_thread", self.server)

    def test_general_auto_execution_is_available_but_starts_in_observation_mode(self):
        self.assertIn("SOXL_LOOP_ONLY_MODE = False", self.server)
        self.assertIn("OBSERVATION_MODE = True", self.server)
        self.assertIn('elif cmd in ["/auto", "/at"]:', self.server)
        self.assertIn("is_soxl_loop=False", self.server)
        execute_start = self.server.index("def execute_order(")
        execute_end = self.server.index("\ndef ", execute_start + 5)
        execute_block = self.server[execute_start:execute_end]
        self.assertIn("if SOXL_LOOP_ONLY_MODE and not is_manual and not is_soxl_loop:", execute_block)
        self.assertIn("LOOP_ONLY_MODE", execute_block)

        loop_start = self.server.index("def soxl_loop_trading_thread(")
        loop_end = self.server.index("\ndef ", loop_start + 5)
        loop_block = self.server[loop_start:loop_end]
        self.assertEqual(loop_block.count("is_soxl_loop=True"), 2)

        kor_virtual_start = self.server.index("def record_kor_observation_virtual_signal(")
        kor_virtual_end = self.server.index("\ndef ", kor_virtual_start + 5)
        self.assertIn("if SOXL_LOOP_ONLY_MODE:", self.server[kor_virtual_start:kor_virtual_end])
        usa_virtual_start = self.server.index("def record_usa_observation_virtual_signal(")
        usa_virtual_end = self.server.index("\ndef ", usa_virtual_start + 5)
        self.assertIn("if SOXL_LOOP_ONLY_MODE:", self.server[usa_virtual_start:usa_virtual_end])

    def test_both_daily_watchers_are_directional(self):
        self.assertIn('target_direction="BULLISH"', self.server)
        self.assertIn('target_direction="BEARISH"', self.server)
        self.assertIn('ticker = "SOXL" if direction == "BULLISH" else "SOXS"', self.watcher)

    def test_usa_premarket_first_signal_checks_startup_direction_notice(self):
        self.assertIn("_LAST_DIRECTION_STATUS_NOTICE", self.server)
        self.assertIn("_usa_premarket_notice_record", self.server)
        helper = (ROOT / "snowball_gainz_context.py").read_text(encoding="utf-8")
        self.assertIn("last_direction_notice_record=None", helper)

    def test_soxl_macro_fred_fetch_is_parallel_and_uses_freshness_limited_cache(self):
        self.assertIn("from concurrent.futures import ThreadPoolExecutor, as_completed", self.server)
        self.assertIn('SOXL_DCA_FRED_CACHE_PATH = os.path.join(SYS_DIR, "soxl_dca_fred_cache.json")', self.server)
        self.assertIn("SOXL_DCA_FRED_CACHE_MAX_AGE_DAYS = 10", self.server)
        self.assertIn("timeout=(4, 18)", self.server)
        self.assertIn("ThreadPoolExecutor(max_workers=len(series_map))", self.server)
        self.assertIn("SOXL_DCA_FRED_CACHE_FALLBACK_", self.server)
        self.assertIn("age_days <= SOXL_DCA_FRED_CACHE_MAX_AGE_DAYS", self.server)
        self.assertIn("21개 유효 관측치 미확보", self.server)

    def test_loop_telegram_status_reports_position_pnl_and_next_tranche(self):
        self.assertIn('SOXL_LOOP_TELEGRAM_STATUS_INTERVAL_SEC = 1800', self.server)
        self.assertIn('def _soxl_loop_send_status', self.server)
        self.assertIn('def _soxl_loop_notify_cycle_status', self.server)
        self.assertIn('def _soxl_loop_notify_wait_status', self.server)
        self.assertIn('• 평가 수익률:', self.server)
        self.assertIn('• 미실현 손익:', self.server)
        self.assertIn('• 사이클 합산 손익:', self.server)
        self.assertIn('• 다음 분할매수:', self.server)
        self.assertIn('current_price=price, fx_krw_per_usd=fx', self.server)

    def test_loop_five_stage_exit_plan_uses_vertical_setting_values(self):
        for stage in range(1, 6):
            self.assertIn(f'"SOXL_LOOP_TP{stage}_PCT"', self.server)
            self.assertIn(f'"SOXL_LOOP_TP{stage}_SELL_PCT"', self.server)
            self.assertIn(f'tp{stage}_done', self.server)
        self.assertIn('"SOXL_LOOP_TP5_SELL_PCT"', self.server)
        self.assertIn('tp5_pct=LIVE_CONFIG.get("SOXL_LOOP_TP5_PCT", 22.0)', self.server)
        self.assertIn('staged=action.startswith("TP")', self.server)

    def test_loop_config_logs_effective_values_and_setting_sources(self):
        self.assertIn('LIVE_CONFIG["_SOXL_LOOP_SETTING_SYNCED"] = True', self.server)
        self.assertIn('LIVE_CONFIG["_SOXL_LOOP_SETTING_SOURCES"] = sources', self.server)
        self.assertIn('LIVE_CONFIG["_SOXL_LOOP_SETTING_LAYOUT"] = setting_layout', self.server)
        self.assertIn("[SOXL LOOP CONFIG]", self.server)
        self.assertIn("첫 시트 동기화 대기", self.server)
        self.assertIn("PAPER_MODE=", self.server)


if __name__ == "__main__":
    unittest.main()
