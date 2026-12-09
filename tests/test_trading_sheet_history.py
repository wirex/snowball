import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestTradeSignalOnlyTradingSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.decision_engine = (ROOT / "decision_engine.py").read_text(encoding="utf-8")
        cls.forecast_engine = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
        cls.trade_contract = (ROOT / "trade_signal_contract.py").read_text(encoding="utf-8")
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")

        start = cls.server.index("def log_to_sheet_col(")
        end = cls.server.find("\ndef ", start + 1)
        cls.sheet_logger = cls.server[start:end if end >= 0 else None]

        helper_start = cls.server.index("def _is_trade_signal_sheet_row(")
        helper_end = cls.server.find("\ndef ", helper_start + 1)
        helper_source = cls.server[helper_start:helper_end if helper_end >= 0 else None]
        helper_namespace = {"re": re}
        exec(compile(helper_source, "server.py::_is_trade_signal_sheet_row", "exec"), helper_namespace)
        cls.is_trade_signal_row = staticmethod(helper_namespace["_is_trade_signal_sheet_row"])

    def test_only_confirmed_buy_sell_trade_event_titles_are_accepted(self):
        accepted = (
            "🟢 [USA] [매매] BUY SOXL",
            "🔴 [USA] [매매] SELL SOXS",
            "🟢 [KOR] [매매] BUY 069500",
            "🔴 [KOR] [매매] SELL 114800",
        )
        rejected = (
            "🟡 [USA] [DIRECTION] [DECISION ENGINE] 최종 방향: WAIT",
            "🟡 [USA] [DIRECTION] [DECISION ENGINE] 총점 -8.68/100",
            "🟢 [USA] [DIRECTION] [매매 타이밍] 매수 타이밍 확정",
            "🚀 [USA 미장 시작 방향]",
            "[SYSTEM] SnowBall Engine 시작",
            "[SESSION] USA ACTIVE",
            "📌 [CHoCH 구조 관찰] USA",
            "🎯 [BUY SIGNAL] USA BULLISH",
            "📤 [ORDER REQUEST] USA AUTO BUY SOXL 1주",
            "❌ [ORDER_FAIL] USA BUY SOXL",
            "매수 전량체결 | 체결시각=12:00:00",
            "🟡 [USA] [매매] WAIT SOXL",
            "🟢 [USA] [매매] BUY",
        )
        for message in accepted:
            with self.subTest(message=message):
                self.assertTrue(self.is_trade_signal_row(message))
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.is_trade_signal_row(message))

    def test_sheet_writer_has_a_single_trade_signal_allow_condition(self):
        self.assertIn("is_trade_signal_row = _is_trade_signal_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("if not is_trade_signal_row:\n        return False", self.sheet_logger)

        gate_start = self.sheet_logger.index("if not is_trade_signal_row:")
        gate_end = self.sheet_logger.index("# Resolve the event market before choosing B열.", gate_start)
        gate_region = self.sheet_logger[gate_start:gate_end].strip()
        self.assertEqual(gate_region, "if not is_trade_signal_row:\n        return False")

    def test_standard_trade_event_is_the_confirmed_sheet_signal_format(self):
        self.assertIn('f"{icon} [{market}] [매매] {action} {ticker}"', self.trade_contract)
        self.assertIn("if callable(sheet_writer) and sheet_column is not None:", self.trade_contract)
        self.assertIn("dedup_sec=0", self.trade_contract)
        self.assertIn('trend_direction=event.get("direction")', self.trade_contract)
        self.assertIn("dispatch_trade_event", self.runtime)
        self.assertIn('sheet_writer=globals().get("log_to_sheet_col")', self.runtime)

    def test_direction_and_timing_statuses_remain_non_trade_messages(self):
        status_examples = (
            "🟡 [USA] [DIRECTION] [DECISION ENGINE] 최종 방향: WAIT",
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] 총점 -15.60/100",
            "🟢 [USA] [DIRECTION] [매매 타이밍] 매수 타이밍 확정",
        )
        for message in status_examples:
            with self.subTest(message=message):
                self.assertFalse(self.is_trade_signal_row(message))

    def test_source_version_matches_release_header(self):
        version_line = next(
            line for line in self.server.splitlines()
            if line.startswith('VERSION = "')
        )
        version = version_line.split('"')[1]
        self.assertEqual(version, "12.09.18")
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f"# Version: {version}", self.server.splitlines()[:10])

        for source in (self.decision_engine, self.forecast_engine):
            source_version_line = next(
                line for line in source.splitlines()
                if line.startswith('VERSION = "')
            )
            self.assertEqual(source_version_line.split('"')[1], version)


if __name__ == "__main__":
    unittest.main()
