import re
import unittest
from pathlib import Path


class TestTradingSheetHistoryPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (
            Path(__file__).resolve().parents[1] / "server.py"
        ).read_text(encoding="utf-8")

    def test_sheet_allow_list_includes_decision_events(self):
        for name in (
            "is_buy_signal_row",
            "is_buy_attempt_row",
            "is_order_request_row",
            "is_telegram_trade_command_row",
        ):
            self.assertIn(name, self.source)
        self.assertIn("or is_buy_signal_row", self.source)
        self.assertIn("or is_buy_attempt_row", self.source)
        self.assertIn("or is_order_request_row", self.source)
        self.assertIn("or is_telegram_trade_command_row", self.source)

    def test_manual_trade_controls_are_written_to_decision_column(self):
        self.assertIn('"/buy", "/bu", "/sell", "/se", "/sw", "/switch", "/swich"', self.source)
        self.assertIn("log_to_sheet_col(COL_DECI, _trade_command_message, dedup_sec=0)", self.source)

    def test_actual_order_request_is_logged_before_kis_post(self):
        marker = 'f"📤 [ORDER REQUEST] {mode}'
        self.assertIn(marker, self.source)
        log_pos = self.source.index("log_to_sheet_col(COL_DECI, _order_request_message, dedup_sec=0)")
        post_pos = self.source.index('res = kis_request("POST", url, headers=headers, json=data, timeout=10).json()', log_pos)
        self.assertLess(log_pos, post_pos)

    def test_buy_signal_is_still_observation_only_and_logged(self):
        self.assertIn("log_to_all(COL_DECI, signal_msg)", self.source)
        self.assertIn(r"\[BUY SIGNAL\]", self.source)

    def test_choch_rows_are_observation_only_not_exit_attempts(self):
        self.assertIn("[CHoCH 구조 관찰]", self.source)
        self.assertIn('return "BOS_CHOCH_WATCH_5M"', self.source)
        self.assertIn("자동 매도/매수 주문 없음", self.source)
        self.assertIn("or is_choch_observation_row", self.source)


    def test_choch_exit_only_path_and_exit_sheet_type_are_removed(self):
        self.assertNotIn("risk_exit_only", self.source)
        self.assertNotIn("BOS_CHOCH_EXIT_5M", self.source)
        self.assertIn('return "BOS_CHOCH_WATCH_5M"', self.source)

    def test_external_google_ai_provider_code_is_removed(self):
        self.assertNotRegex(self.source, re.compile(r"vertex|gemini", re.IGNORECASE))
        self.assertNotIn("google.generativeai", self.source)
        self.assertNotIn("generativelanguage", self.source)
        self.assertIn("def run_local_ai_brain", self.source)
        self.assertIn('VERSION = "11.14.17"', self.source)

    def test_local_ai_serialization_decorator_is_defined_and_backed_by_lock(self):
        self.assertIn("LOCAL_AI_ANALYSIS_LOCK = threading.RLock()", self.source)
        self.assertIn("def _serialize_local_ai_analysis(func):", self.source)
        self.assertIn("@wraps(func)", self.source)
        self.assertEqual(self.source.count("@_serialize_local_ai_analysis"), 2)


if __name__ == "__main__":
    unittest.main()
