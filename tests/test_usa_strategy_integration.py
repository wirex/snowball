import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestUSAStrategyIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.watcher = (ROOT / "soxl_accumulation_watcher.py").read_text(encoding="utf-8")

    def test_general_auto_strategy_is_available_but_starts_in_observation_mode(self):
        self.assertIn('VERSION = "11.27.01"', self.server)
        self.assertIn("OBSERVATION_MODE = True", self.server)
        self.assertIn("def execute_decision(", self.server)
        self.assertIn("def execute_order(", self.server)
        self.assertNotIn("SOXL_LOOP_ENABLED", self.server)
        self.assertNotIn("soxl_loop_trading_thread", self.server)
        self.assertNotIn("is_soxl_loop", self.server)

    def test_daily_watchers_are_directional_and_observation_only(self):
        self.assertIn('target_direction="BULLISH"', self.server)
        self.assertIn('target_direction="BEARISH"', self.server)
        self.assertIn('ticker = "SOXL" if direction == "BULLISH" else "SOXS"', self.watcher)
        self.assertIn("주문 권한 없음", self.server)

    def test_accumulation_observer_state_is_independent_of_trade_engine(self):
        self.assertIn('SOXL_ACCUMULATION_STATE_PATH = os.path.join(SYS_DIR, "soxl_accumulation_state.json")', self.server)
        self.assertIn("def _soxl_accumulation_state_load():", self.server)
        self.assertIn("def _soxl_accumulation_state_save(state=None):", self.server)
        self.assertIn("_soxl_accumulation_state_save(observer_state)", self.server)
        self.assertIn("t_soxl_dca.start()", self.server)
        self.assertIn('legacy_path = os.path.join(SYS_DIR, "soxl_loop_state.json")', self.server)
        self.assertIn('legacy.get("watch_states")', self.server)
        self.assertNotIn('legacy.get("active_cycle")', self.server)

    def test_kor_session_uses_two_50_percent_tranches_and_1115_review(self):
        self.assertIn('"KOR_VWAP_ALLOCATION_PCT": 50.0', self.server)
        self.assertIn('1.0 <= _kor_alloc <= 50.0', self.server)
        self.assertIn('tranche_budget = session_equity * allocation_pct / 100.0', self.server)
        self.assertIn('now.time() >= dtime(11, 15)', self.server)
        self.assertIn('AFTERNOON_DIRECTION_REVERSAL', self.server)
        self.assertIn('pending_reversal_entry', self.server)
        self.assertIn('KOR_VWAP_REVERSAL_WAIT_FLAT', self.server)
        self.assertIn('def _kor_vwap_register_filled_position(', self.server)

    def test_usa_regular_session_uses_soxx_orb_only(self):
        self.assertIn('USA_SOXX_ORB_ENABLED": True', self.server)
        self.assertIn('USA_SOXX_ORB_MAX_ALLOC_PCT": 50.0', self.server)
        self.assertIn('1.0 <= _usa_orb_alloc <= 50.0', self.server)
        self.assertIn('account_equity_usd', self.server)
        self.assertIn('phase2_budget_usd', self.server)
        self.assertIn('trailing_active', self.server)
        self.assertIn('NY 11:30', self.server)
        self.assertIn("def _run_usa_soxx_opening_range_strategy(", self.server)
        self.assertIn('fetch_market_dataframe("SOXX", mode="USA")', self.server)
        self.assertIn('get_usa_session(_as_kst_datetime()) == "REGULAR"', self.server)
        self.assertIn('USA_SOXX_ORB_STATE_PATH = os.path.join(SYS_DIR, "usa_soxx_orb_state.json")', self.server)
        self.assertIn("def _usa_soxx_orb_reconcile_pending(state):", self.server)
        self.assertIn("tp1_target_sold_qty", self.server)
        self.assertIn("tp1_sold_qty", self.server)
        self.assertIn('"SUBMISSION_UNKNOWN"', self.server)
        self.assertIn('"PENDING_CANCEL_UNCERTAIN"', self.server)
        self.assertIn("Keep exit signals visible while AUTO is OFF", self.server)
        self.assertIn('datetime.strptime("15:15", "%H:%M").time()', self.server)
        self.assertIn("USA_SOXX_ORB_ADD_CUTOFF", self.server)
        self.assertIn("def evaluate(", (ROOT / "usa_soxx_opening_range_strategy.py").read_text(encoding="utf-8"))

    def test_usa_premarket_first_signal_checks_startup_direction_notice(self):
        self.assertIn("_LAST_DIRECTION_STATUS_NOTICE", self.server)
        self.assertIn("_usa_premarket_notice_record", self.server)
        helper = (ROOT / "snowball_gainz_context.py").read_text(encoding="utf-8")
        self.assertIn("last_direction_notice_record=None", helper)

    def test_soxl_macro_fred_fetch_is_parallel_and_uses_freshness_limited_cache(self):
        self.assertIn("from concurrent.futures import ThreadPoolExecutor, as_completed", self.server)
        self.assertIn('SOXL_DCA_FRED_CACHE_PATH = os.path.join(SYS_DIR, "soxl_dca_fred_cache.json")', self.server)
        self.assertIn("SOXL_DCA_FRED_CACHE_MAX_AGE_DAYS = 10", self.server)
        self.assertIn("ThreadPoolExecutor(max_workers=len(series_map))", self.server)
        self.assertIn("SOXL_DCA_FRED_CACHE_FALLBACK_", self.server)
        self.assertIn("age_days <= SOXL_DCA_FRED_CACHE_MAX_AGE_DAYS", self.server)


if __name__ == "__main__":
    unittest.main()
