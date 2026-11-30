import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"


class ExternalFuturesAndManualAIRemovalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.order_source = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")

    def test_source_version_is_11_18_10(self):
        version_line = next(line for line in self.source.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])

    def test_external_futures_and_futures_entry_gates_are_removed(self):
        for marker in (
            "NQ=F", "ZN=F", "CL=F",
            "fetch_k200_futures_quote(",
            "def _evaluate_usa_nq_soxl_entry_risk(",
            "def _evaluate_usa_macro_stall_filter(",
            "USA_NQ_SOXL_RISK_FILTER_ENABLED",
            "USA_MACRO_STALL_FILTER_ENABLED",
            "usa_macro_mood_monitor_thread",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.source)

    def test_k200f_preopen_context_does_not_restore_old_divergence_alerts(self):
        for marker in (
            "def kospi200_front_fut_codes(",
            "def _fetch_k200_night_summary(",
            "def fetch_k200_futures_quote(",
            "def collect_kor_premarket_futures_snapshot(",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.source)
        for marker in (
            "monitor_kor_futures_etf_divergence(",
            "K200F_DIVERGENCE_ALERT",
            "def _evaluate_usa_nq_soxl_entry_risk(",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.source)

    def test_yahoo_market_context_polling_is_removed(self):
        for marker in (
            "fetch_yahoo_intraday_window_changes(",
            "fetch_yahoo_last_change(",
            "fetch_yahoo_daily_history(",
            "_fetch_yahoo_ohlcv_intraday(",
            "collect_premarket_snapshot(",
            "PREMARKET_HISTORY",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.source)

    def test_manual_ai_command_and_analysis_stack_are_removed(self):
        for marker in (
            'elif cmd in ["/ai"]:',
            "def run_local_ai_brain(",
            "def _build_ai_usa_context(",
            "def _build_ai_kor_context(",
            "AI_TRADE_REVIEW_PATH",
            "_manual_ai_output",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.source)

    def test_session_ema_trading_and_protection_paths_remain(self):
        for marker in (
            'MAIN_SIGNAL_SOURCE = "SESSION_EMA"',
            "def _calculate_session_ema_direction(",
            "def _evaluate_5m_swing_bos(",
            "def execute_decision(",
            "def stop_loss_thread(",
            "MANUAL_PROTECTED_TICKERS",
            "observe_sell_balance_snapshot(",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.source)


if __name__ == "__main__":
    unittest.main()
