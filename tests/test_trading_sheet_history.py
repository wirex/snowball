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
        telegram_helper_start = cls.server.index("def _is_telegram_strategy_trade_signal(")
        telegram_helper_end = cls.server.find("\ndef ", telegram_helper_start + 1)
        telegram_helper_source = cls.server[telegram_helper_start:telegram_helper_end if telegram_helper_end >= 0 else None]
        telegram_namespace = {"re": re}
        exec(compile(telegram_helper_source, "server.py::_is_telegram_strategy_trade_signal", "exec"), telegram_namespace)
        cls.is_telegram_trade_signal = staticmethod(telegram_namespace["_is_telegram_strategy_trade_signal"])

        startup_helper_start = cls.server.index("def _is_startup_direction_sheet_row(")
        startup_helper_end = cls.server.find(chr(10) + "def ", startup_helper_start + 1)
        startup_helper_source = cls.server[startup_helper_start:startup_helper_end if startup_helper_end >= 0 else None]
        startup_namespace = {"re": re}
        exec(compile(startup_helper_source, "server.py::_is_startup_direction_sheet_row", "exec"), startup_namespace)
        cls.is_startup_direction_row = staticmethod(startup_namespace["_is_startup_direction_sheet_row"])

        system_helper_start = cls.server.index("def _is_system_version_sheet_row(")
        system_helper_end = cls.server.find(chr(10) + "def ", system_helper_start + 1)
        system_helper_source = cls.server[system_helper_start:system_helper_end if system_helper_end >= 0 else None]
        system_namespace = {"re": re}
        exec(compile(system_helper_source, "server.py::_is_system_version_sheet_row", "exec"), system_namespace)
        cls.is_system_version_row = staticmethod(system_namespace["_is_system_version_sheet_row"])

    def test_only_confirmed_buy_sell_trade_event_titles_are_accepted(self):
        accepted = (
            "🟢 [USA] [매매] BUY SOXL",
            "🔴 [USA] [매매] SELL SOXS",
            "🟢 [USA] [SOXX SIGNAL] BULLISH\\n• 알고리즘: SOXX_HH_HL_LH_LL_V1\\n• 이벤트: 신규 진입 신호 (BUY)",
            "🔴 [USA] [SOXX SIGNAL] BEARISH\\n• 알고리즘: SOXX_HH_HL_LH_LL_V1\\n• 이벤트: 보유 BULLISH 포지션 청산 (SELL)",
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
            "🟢 [USA] [SOXX SIGNAL] BULLISH",
            "🟢 [USA] [SOXX SIGNAL] WAIT\\n• 알고리즘: SOXX_HH_HL_LH_LL_V1",
        )
        for message in accepted:
            with self.subTest(message=message):
                self.assertTrue(self.is_trade_signal_row(message))
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.is_trade_signal_row(message))

    def test_only_confirmed_usa_soxx_strategy_events_pass_telegram_filter(self):
        accepted = (
            "🟢 [USA] [SOXX SIGNAL] BULLISH\n"
            "• 알고리즘: SOXX_HH_HL_LH_LL_V1\n"
            "• SOXX 순방향: 🟢 매수 방향 (BULLISH)\n"
            "• 이벤트: 보유 BEARISH 포지션 청산 (SELL)\n"
            "• 전환 방향: BULLISH",
            "🔴 [USA] [SOXX SIGNAL] BEARISH\n"
            "• 알고리즘: SOXX_HH_HL_LH_LL_V1\n"
            "• 이벤트: 신규 진입 신호 (BUY)",
            "🟢 [USA] [매매] BUY SOXL\n"
            "• 알고리즘: SOXX_HH_HL_LH_LL_V1",
        )
        rejected = (
            "🟡 [USA] [SOXX SIGNAL] WAIT\n• 알고리즘: SOXX_HH_HL_LH_LL_V1",
            "🟢 [USA] [SOXX SIGNAL] BULLISH",
            "🟢 [USA] [SOXX SIGNAL] NEUTRAL\n• 알고리즘: SOXX_HH_HL_LH_LL_V1",
            "🟢 [USA] [DIRECTION] BULLISH\n• 알고리즘: SOXX_HH_HL_LH_LL_V1",
        )
        for message in accepted:
            with self.subTest(message=message):
                self.assertTrue(self.is_telegram_trade_signal(message))
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.is_telegram_trade_signal(message))

    def test_usa_soxx_signal_is_a_sheet_trade_row_and_keeps_strategy_id(self):
        message = (
            "🟢 [USA] [SOXX SIGNAL] BULLISH\n"
            "• 알고리즘: SOXX_HH_HL_LH_LL_V1\n"
            "• SOXX 순방향: 🟢 매수 방향 (BULLISH)\n"
            "• 이벤트: 보유 BEARISH 포지션 청산 (SELL)\n"
            "• 전환 방향: BULLISH"
        )
        self.assertTrue(self.is_trade_signal_row(message))
        self.assertIn("is_trade_signal_row = _is_trade_signal_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("sheet_direction_algorithm = _sheet_direction_algorithm_for_message(log_msg)", self.sheet_logger)
        self.assertIn('trend_direction=event.get("direction")', self.trade_contract)

    def test_sheet_writer_allows_trade_signals_version_banner_and_one_startup_direction(self):
        self.assertIn("is_trade_signal_row = _is_trade_signal_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("is_system_version_row = _is_system_version_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("is_startup_direction_row = _is_startup_direction_sheet_row(log_msg)", self.sheet_logger)
        expected_gate = "if not (is_trade_signal_row or is_system_version_row or is_startup_direction_row):\n        return False"
        self.assertIn(expected_gate, self.sheet_logger)

        gate_start = self.sheet_logger.index("if not (is_trade_signal_row or is_system_version_row or is_startup_direction_row):")
        gate_end = self.sheet_logger.index("# Resolve the event market before choosing B열.", gate_start)
        gate_region = self.sheet_logger[gate_start:gate_end].strip()
        self.assertEqual(gate_region, expected_gate)

    def test_only_confirmed_restart_direction_is_allowed_as_a_direction_exception(self):
        accepted = (
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인\n"
            "• 현재 방향: 🔴 BEARISH (하락)\n"
            "• 6개 ETF 참고 점수: -9.43/100 | 구조 판정: READY",
            "🟢 [KOR] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인\n"
            "• 현재 방향: 🟢 BULLISH (상승)\n"
            "• 종합 점수: +22.10/100 | 구조 판정: READY",
        )
        rejected = (
            "🟡 [USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인 대기\n"
            "• 현재 방향: 최신 완료봉 데이터 확인 중",
            "🟡 [USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인\n"
            "• 현재 방향: 🟡 NEUTRAL",
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] 총점 -9.43/100",
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인\n"
            "• 현재 방향: 🔴 BEARISH (하락)",
        )
        for message in accepted:
            with self.subTest(message=message):
                self.assertTrue(self.is_startup_direction_row(message))
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.is_startup_direction_row(message))
        self.assertIn("trend_direction=direction", self.runtime)
        self.assertIn("log_to_sheet_col(", self.runtime)

    def test_only_exact_startup_banner_is_allowed_as_a_system_row(self):
        accepted = "🚀 [SYSTEM] Starting SnowBall Engine Control System (12.09.25)..."
        self.assertTrue(self.is_system_version_row(accepted))
        rejected = (
            "[SYSTEM] SnowBall Engine 시작 | VERSION=12.09.20",
            "🚀 [SYSTEM] Starting SnowBall Engine Control System...",
            "🚀 [SYSTEM] Starting SnowBall Engine Control System (12.09.21)",
            "[SESSION] USA ACTIVE",
            "[SYSTEM] unrelated operational status",
        )
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.is_system_version_row(message))

        self.assertIn(
            '_system_start_sheet_row = f"🚀 [SYSTEM] Starting SnowBall Engine Control System ({VERSION})..."',
            self.server,
        )
        self.assertIn(
            "log_to_sheet_col(COL_SUMM, _system_start_sheet_row, dedup_sec=5)",
            self.server,
        )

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
        self.assertEqual(version, "12.09.37")
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f"# Version: {version}", self.server.splitlines()[:10])

        for source in (self.decision_engine, self.forecast_engine):
            source_version_line = next(
                line for line in source.splitlines()
                if line.startswith('VERSION = "')
            )
            self.assertEqual(source_version_line.split('"')[1], version)


if __name__ == "__main__":
    unittest.main()    def test_only_confirmed_usa_soxx_strategy_events_pass_telegram_filter(self):
        accepted = (
            "🟢 [USA] [SOXX SIGNAL] BULLISH\n"
            "• 알고리즘: SOXX_HH_HL_LH_LL_V1\n"
            "• SOXX 순방향: 🟢 매수 방향 (BULLISH)\n"
            "• 이벤트: 보유 BEARISH 포지션 청산 (SELL)\n"
            "• 전환 방향: BULLISH",
            "🔴 [USA] [SOXX SIGNAL] BEARISH\n"
            "• 알고리즘: SOXX_HH_HL_LH_LL_V1\n"
            "• 이벤트: 신규 진입 신호 (BUY)",
            "🟢 [USA] [매매] BUY SOXL\n"
            "• 알고리즘: SOXX_HH_HL_LH_LL_V1",
        )
        rejected = (
            "🟡 [USA] [SOXX SIGNAL] WAIT\n• 알고리즘: SOXX_HH_HL_LH_LL_V1",
            "🟢 [USA] [SOXX SIGNAL] BULLISH",
            "🟢 [USA] [SOXX SIGNAL] NEUTRAL\n• 알고리즘: SOXX_HH_HL_LH_LL_V1",
            "🟢 [USA] [DIRECTION] BULLISH\n• 알고리즘: SOXX_HH_HL_LH_LL_V1",
        )
        for message in accepted:
            with self.subTest(message=message):
                self.assertTrue(self.is_telegram_trade_signal(message))
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.is_telegram_trade_signal(message))

    def test_usa_soxx_signal_is_a_sheet_trade_row_and_keeps_strategy_id(self):
        message = (
            "🟢 [USA] [SOXX SIGNAL] BULLISH\n"
            "• 알고리즘: SOXX_HH_HL_LH_LL_V1\n"
            "• SOXX 순방향: 🟢 매수 방향 (BULLISH)\n"
            "• 이벤트: 보유 BEARISH 포지션 청산 (SELL)\n"
            "• 전환 방향: BULLISH"
        )
        self.assertTrue(self.is_trade_signal_row(message))
        self.assertIn("is_trade_signal_row = _is_trade_signal_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("sheet_direction_algorithm = _sheet_direction_algorithm_for_message(log_msg)", self.sheet_logger)
        self.assertIn('trend_direction=event.get("direction")', self.trade_contract)

    def test_sheet_writer_allows_trade_signals_version_banner_and_one_startup_direction(self):
        self.assertIn("is_trade_signal_row = _is_trade_signal_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("is_system_version_row = _is_system_version_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("is_startup_direction_row = _is_startup_direction_sheet_row(log_msg)", self.sheet_logger)
        expected_gate = "if not (is_trade_signal_row or is_system_version_row or is_startup_direction_row):\n        return False"
        self.assertIn(expected_gate, self.sheet_logger)

        gate_start = self.sheet_logger.index("if not (is_trade_signal_row or is_system_version_row or is_startup_direction_row):")
        gate_end = self.sheet_logger.index("# Resolve the event market before choosing B열.", gate_start)
        gate_region = self.sheet_logger[gate_start:gate_end].strip()
        self.assertEqual(gate_region, expected_gate)

    def test_only_confirmed_restart_direction_is_allowed_as_a_direction_exception(self):
        accepted = (
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인\n"
            "• 현재 방향: 🔴 BEARISH (하락)\n"
            "• 6개 ETF 참고 점수: -9.43/100 | 구조 판정: READY",
            "🟢 [KOR] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인\n"
            "• 현재 방향: 🟢 BULLISH (상승)\n"
            "• 종합 점수: +22.10/100 | 구조 판정: READY",
        )
        rejected = (
            "🟡 [USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인 대기\n"
            "• 현재 방향: 최신 완료봉 데이터 확인 중",
            "🟡 [USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인\n"
            "• 현재 방향: 🟡 NEUTRAL",
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] 총점 -9.43/100",
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인\n"
            "• 현재 방향: 🔴 BEARISH (하락)",
        )
        for message in accepted:
            with self.subTest(message=message):
                self.assertTrue(self.is_startup_direction_row(message))
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.is_startup_direction_row(message))
        self.assertIn("trend_direction=direction", self.runtime)
        self.assertIn("log_to_sheet_col(", self.runtime)

    def test_only_exact_startup_banner_is_allowed_as_a_system_row(self):
        accepted = "🚀 [SYSTEM] Starting SnowBall Engine Control System (12.09.25)..."
        self.assertTrue(self.is_system_version_row(accepted))
        rejected = (
            "[SYSTEM] SnowBall Engine 시작 | VERSION=12.09.20",
            "🚀 [SYSTEM] Starting SnowBall Engine Control System...",
            "🚀 [SYSTEM] Starting SnowBall Engine Control System (12.09.21)",
            "[SESSION] USA ACTIVE",
            "[SYSTEM] unrelated operational status",
        )
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.is_system_version_row(message))

        self.assertIn(
            '_system_start_sheet_row = f"🚀 [SYSTEM] Starting SnowBall Engine Control System ({VERSION})..."',
            self.server,
        )
        self.assertIn(
            "log_to_sheet_col(COL_SUMM, _system_start_sheet_row, dedup_sec=5)",
            self.server,
        )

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
        self.assertEqual(version, "12.09.37")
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
