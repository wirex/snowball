import re
import unittest
from pathlib import Path


class TestTradingSheetHistoryPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (
            Path(__file__).resolve().parents[1] / "server.py"
        ).read_text(encoding="utf-8")
        start = cls.source.index("def log_to_sheet_col(")
        end = cls.source.find("\ndef ", start + 1)
        cls.sheet_logger = cls.source[start:end if end >= 0 else None]

    def test_verified_fills_and_primary_ema_decisions_are_allowed(self):
        self.assertIn(
            "if not (is_confirmed_fill_row or is_buy_signal_row or is_trade_signal_row or is_start_direction_row):",
            self.sheet_logger,
        )
        self.assertIn("is_confirmed_fill_row =", self.sheet_logger)
        self.assertIn("is_buy_signal_row =", self.sheet_logger)
        self.assertIn("is_trade_signal_row =", self.sheet_logger)

    def test_buy_signal_and_telegram_timing_signal_reach_sheet_logger(self):
        self.assertIn("log_to_all(COL_DECI, signal_msg)", self.source)
        self.assertIn(
            "log_to_all(COL_SUMM, timing_msg, trend_direction=new_signal)",
            self.source,
        )
        self.assertIn("send_telegram_message(timing_msg)", self.source)

        buy_pattern = re.compile(
            r"(?m)^\s*🎯\s*\[BUY SIGNAL\]\s+(?:KOR|USA)\s+(?:BULLISH|BEARISH)\b"
        )
        timing_pattern = re.compile(
            r"(?m)^\s*📌\s*\[매매\]\s+(?:KOR|USA)\s*\|"
        )
        self.assertIsNotNone(
            buy_pattern.search("🎯 [BUY SIGNAL] USA BULLISH → SOXL 매수 판단")
        )
        self.assertIsNotNone(
            timing_pattern.search("📌 [매매] USA | REGULAR")
        )


    def test_startup_direction_notice_is_saved_as_ema_direction_history(self):
        self.assertIn("is_start_direction_row = bool(", self.sheet_logger)
        self.assertIn(
            "if not (is_confirmed_fill_row or is_buy_signal_row or is_trade_signal_row or is_start_direction_row):",
            self.sheet_logger,
        )
        self.assertIn(
            "or is_start_direction_row",
            self.sheet_logger,
        )
        self.assertIn(
            "or is_final_direction_row",
            self.sheet_logger,
        )

        startup_pattern = re.compile(
            r"(?m)^\s*(?:🟢|🔴|🟡|⚪)?\s*🚀\s*\[시작 방향\]\s*$"
        )
        self.assertIsNotNone(startup_pattern.search("🚀 [시작 방향]"))
        self.assertIsNotNone(startup_pattern.search("🟢 🚀 [시작 방향]"))

    def test_signal_market_type_is_primary_ema(self):
        self.assertIn(
            'if is_buy_signal_row:\n            return "EMA520_CROSS_1M"',
            self.source,
        )
        self.assertIn(
            'if is_trade_signal_row and MAIN_SIGNAL_SOURCE == "EMA520":',
            self.source,
        )

    def test_order_requests_and_structure_observations_are_not_trade_history_rows(self):
        gate = (
            "if not (is_confirmed_fill_row or is_buy_signal_row or is_trade_signal_row or is_start_direction_row):"
        )
        self.assertIn(gate, self.sheet_logger)
        allowed_prefix = (
            "if not (is_confirmed_fill_row or is_buy_signal_row or is_trade_signal_row or is_start_direction_row"
        )
        for excluded_row in (
            "is_order_request_row",
            "is_buy_attempt_row",
            "is_choch_observation_row",
            "is_order_status_row",
        ):
            self.assertNotIn(
                allowed_prefix + " or " + excluded_row,
                self.sheet_logger,
            )

    def test_choch_rows_remain_observation_only_not_exit_attempts(self):
        self.assertIn("[CHoCH 구조 관찰]", self.source)
        self.assertIn('return "BOS_CHOCH_WATCH_5M"', self.source)
        self.assertIn("자동 매도/매수 주문 없음", self.source)

    def test_choch_exit_only_path_and_exit_sheet_type_are_removed(self):
        self.assertNotIn("risk_exit_only", self.source)
        self.assertNotIn("BOS_CHOCH_EXIT_5M", self.source)
        self.assertIn('return "BOS_CHOCH_WATCH_5M"', self.source)

    def test_external_google_ai_provider_code_is_removed(self):
        self.assertNotRegex(self.source, re.compile(r"vertex|gemini", re.IGNORECASE))
        self.assertNotIn("google.generativeai", self.source)
        self.assertNotIn("generativelanguage", self.source)
        self.assertIn("def run_local_ai_brain", self.source)
        self.assertIn('VERSION = "11.16.02"', self.source)

    def test_local_ai_serialization_decorator_is_defined_and_backed_by_lock(self):
        self.assertIn("LOCAL_AI_ANALYSIS_LOCK = threading.RLock()", self.source)
        self.assertIn("def _serialize_local_ai_analysis(func):", self.source)
        self.assertIn("@wraps(func)", self.source)
        self.assertEqual(self.source.count("@_serialize_local_ai_analysis"), 2)

    def test_sheet_row_classifier_has_no_undefined_is_row_variables(self):
        referenced = set(
            re.findall(r"\b(is_[A-Za-z0-9_]*_row)\b", self.sheet_logger)
        )
        defined = set(
            re.findall(
                r"^\s*(is_[A-Za-z0-9_]*_row)\s*=",
                self.sheet_logger,
                re.MULTILINE,
            )
        )
        self.assertEqual(referenced - defined, set())


if __name__ == "__main__":
    unittest.main()
