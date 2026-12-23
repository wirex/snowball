import re
import unittest
from pathlib import Path
from server_runtime_source import load_server_runtime_source


ROOT = Path(__file__).resolve().parents[1]


class TestTradeSignalOnlyTradingSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_runtime_source()
        cls.decision_engine = (ROOT / "decision_engine.py").read_text(encoding="utf-8")
        cls.forecast_engine = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
        cls.trade_contract = (ROOT / "trade_signal_contract.py").read_text(encoding="utf-8")
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.telegram_commands = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")

        start = cls.server.index("def log_to_sheet_col(")
        end = cls.server.find("\ndef ", start + 1)
        cls.sheet_logger = cls.server[start:end if end >= 0 else None]

        helper_start = cls.server.index("def _is_trade_signal_sheet_row(")
        helper_end = cls.server.find("\ndef ", helper_start + 1)
        helper_source = cls.server[helper_start:helper_end if helper_end >= 0 else None]
        helper_namespace = {"re": re}
        exec(compile(helper_source, "server.py::_is_trade_signal_sheet_row", "exec"), helper_namespace)
        cls.is_trade_signal_row = staticmethod(helper_namespace["_is_trade_signal_sheet_row"])
        command_helper_start = cls.server.index("def _is_telegram_trade_command_sheet_row(")
        command_helper_end = cls.server.find("\ndef ", command_helper_start + 1)
        command_helper_source = cls.server[command_helper_start:command_helper_end if command_helper_end >= 0 else None]
        command_namespace = {"re": re}
        exec(compile(command_helper_source, "server.py::_is_telegram_trade_command_sheet_row", "exec"), command_namespace)
        cls.is_telegram_trade_command_row = staticmethod(command_namespace["_is_telegram_trade_command_sheet_row"])
        structure_helper_start = cls.server.index("def _is_telegram_usa_vertex_notice(")
        structure_helper_end = cls.server.find("\ndef ", structure_helper_start + 1)
        structure_helper_source = cls.server[structure_helper_start:structure_helper_end if structure_helper_end >= 0 else None]
        structure_namespace = {"re": re}
        exec(compile(structure_helper_source, "server.py::_is_telegram_usa_vertex_notice", "exec"), structure_namespace)
        cls.is_telegram_structure_notice = staticmethod(structure_namespace["_is_telegram_usa_vertex_notice"])
        telegram_helper_start = cls.server.index("def _is_telegram_strategy_trade_signal(")
        telegram_helper_end = cls.server.find("\ndef ", telegram_helper_start + 1)
        telegram_helper_source = cls.server[telegram_helper_start:telegram_helper_end if telegram_helper_end >= 0 else None]
        telegram_namespace = {"re": re}
        exec(compile(telegram_helper_source, "server.py::_is_telegram_strategy_trade_signal", "exec"), telegram_namespace)
        cls.is_telegram_trade_signal = staticmethod(telegram_namespace["_is_telegram_strategy_trade_signal"])


        system_helper_start = cls.server.index("def _is_system_version_sheet_row(")
        system_helper_end = cls.server.find(chr(10) + "def ", system_helper_start + 1)
        system_helper_source = cls.server[system_helper_start:system_helper_end if system_helper_end >= 0 else None]
        system_namespace = {"re": re}
        exec(compile(system_helper_source, "server.py::_is_system_version_sheet_row", "exec"), system_namespace)
        cls.is_system_version_row = staticmethod(system_namespace["_is_system_version_sheet_row"])

        for helper_name in (
            "_is_telegram_official_direction_status",
            "_is_official_direction_sheet_row",
        ):
            helper_start = cls.server.index(f"def {helper_name}(")
            helper_end = cls.server.find("\ndef ", helper_start + 1)
            helper_source = cls.server[helper_start:helper_end if helper_end >= 0 else None]
            helper_namespace = {"re": re}
            exec(
                compile(helper_source, f"server.py::{helper_name}", "exec"),
                helper_namespace,
            )
            setattr(cls, helper_name, staticmethod(helper_namespace[helper_name]))

    def test_usa_ema_primary_direction_passes_telegram_and_sheet_filters(self):
        message = (
            "🔴 [USA] [DIRECTION] [USA_EMA12_EMA26_3M_PRIMARY_V1] 공식 방향: BEARISH\n"
            "• 매매 결정: SOXS BUY | 상태=READY\n"
            "• 기준 종목: SOXL | 최신 완료 3분봉 종가=37.25"
        )
        self.assertTrue(self._is_telegram_official_direction_status(message))
        self.assertTrue(self._is_official_direction_sheet_row(message))
        self.assertIn("[USA_EMA12_EMA26_3M_PRIMARY_V1]", self.server)
        self.assertIn("title_match = re.search(", self.sheet_logger)
        self.assertIn("return title_match.group(1).upper()", self.sheet_logger)

    def test_usa_ema_startup_row_keeps_engine_identity_and_soxl_quote_on_wait(self):
        message = (
            "[USA] ✅ [SYSTEM RESTART] [STARTUP DIRECTION] 재시작 완료\n"
            "• 최종 매매신호: WAIT\n"
            "• 공식 엔진 출처: USA_EMA12_EMA26_3M_PRIMARY_V1 | 저장 상태: RESTORED"
        )
        self.assertIn("source_match = re.search(", self.sheet_logger)
        self.assertIn("return source_match.group(1).upper()", self.sheet_logger)
        self.assertIn(
            "elif sheet_price_market_mode == \"USA\":",
            self.sheet_logger,
        )
        self.assertIn("sheet_price_ticker = USA_LEV", self.sheet_logger)
        self.assertIn("even for WAIT and", self.sheet_logger)
        self.assertIn("USA_EMA12_EMA26_3M_PRIMARY_V1", message)

    def test_only_confirmed_buy_sell_trade_event_titles_are_accepted(self):
        accepted = (
            "🟢 [USA] [STR V1.1 SIGNAL] BULLISH\n• 알고리즘: STEADY_TREND_REVERSAL_V1\n• SOXL STR 방향: 🟢 매수 방향 (BULLISH)",
            "🔴 [USA] [VERTEX DETECTION SIGNAL] BEARISH\n• 알고리즘: VERTEX_DETECTION_V3\n• 구조 확정: SOXL 정피봇 저점 하락",
            "🟢 [USA] [SOXL SIGNAL] BULLISH\n• 알고리즘: VERTEX_DETECTION_V3",
            "🟢 [KOR] [매매] BUY 069500\n• 알고리즘: VERTEX_DETECTION_V3",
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
            "🟢 [USA] [SOXL SIGNAL] BULLISH",
            "🟢 [USA] [VERTEX DETECTION] BULLISH\n• 알고리즘: VERTEX_DETECTION_V3\n• 구조 확정: SOXL 역피봇 고점 상승",
            "🟢 [USA] [SOXL SIGNAL] WAIT\n• 알고리즘: VERTEX_DETECTION_V3",
        )
        for message in accepted:
            with self.subTest(message=message):
                self.assertTrue(self.is_trade_signal_row(message))
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.is_trade_signal_row(message))

    def test_only_confirmed_usa_vertex_strategy_events_pass_telegram_filter(self):
        accepted = (
            "🟢 [USA] [SOXL SIGNAL] BULLISH\n"
            "• 알고리즘: VERTEX_DETECTION_V3\n"
            "• SOXL 순방향: 🟢 매수 방향 (BULLISH)\n"
            "• 이벤트: 보유 BEARISH 포지션 청산 (SELL)\n"
            "• 전환 방향: BULLISH",
            "🔴 [USA] [SOXL SIGNAL] BEARISH\n"
            "• 알고리즘: VERTEX_DETECTION_V3\n"
            "• 이벤트: 신규 진입 신호 (BUY)",
            "🟢 [USA] [STR V1.1 SIGNAL] BULLISH\n"
            "• 알고리즘: STEADY_TREND_REVERSAL_V1\n"
            "• SOXL STR 방향: 🟢 매수 방향 (BULLISH)",
            "🔴 [USA] [VERTEX DETECTION SIGNAL] BEARISH\n"
            "• 알고리즘: VERTEX_DETECTION_V3\n"
            "• 이벤트: 신규 매수 신호 (BUY)",
            "🟢 [USA] [매매] BUY SOXL\n"
            "• 알고리즘: VERTEX_DETECTION_V3",
        )
        rejected = (
            "🟡 [USA] [SOXL SIGNAL] WAIT\n• 알고리즘: VERTEX_DETECTION_V3",
            "🟢 [USA] [SOXL SIGNAL] BULLISH",
            "🟢 [USA] [SOXL SIGNAL] NEUTRAL\n• 알고리즘: VERTEX_DETECTION_V3",
            "🟢 [USA] [DIRECTION] BULLISH\n• 알고리즘: VERTEX_DETECTION_V3",
        )
        for message in accepted:
            with self.subTest(message=message):
                self.assertTrue(self.is_telegram_trade_signal(message))
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.is_telegram_trade_signal(message))

    def test_confirmed_structure_notice_is_telegram_only_not_a_trade_sheet_row(self):
        message = (
            "🔴 [USA] [VERTEX DETECTION] BEARISH\n"
            "• 알고리즘: VERTEX_DETECTION_V3\n"
            "• 구조 확정: SOXL 역피봇 고점 하락"
        )
        self.assertTrue(self.is_telegram_structure_notice(message))
        self.assertFalse(self.is_trade_signal_row(message))
        self.assertIn("_telegram_usa_vertex_notice", self.server)

    def test_usa_vertex_signal_is_a_sheet_trade_row_and_keeps_soxl_reference_price(self):
        message = (
            "🟢 [USA] [VERTEX DETECTION SIGNAL] BULLISH\n"
            "• 알고리즘: VERTEX_DETECTION_V3\n"
            "• SOXL Vertex Detection 방향: 🟢 매수 방향 (BULLISH)\n"
            "• SOXL 현재가: $45.67 | 전일 대비 +1.23%\n"
            "• 주문 종목: SOXL — 매수 (BUY)\n"
            "• 이벤트: 신규 매수 신호 — SOXL 매수 (BUY)"
        )
        self.assertTrue(self.is_trade_signal_row(message))
        self.assertIn("SOXL 현재가: $45.67", message)
        self.assertIn('is_usa_vertex_trade_row', self.server)
        self.assertIn("is_trade_signal_row = _is_trade_signal_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("sheet_direction_algorithm = _sheet_direction_algorithm_for_message(log_msg)", self.sheet_logger)
        self.assertIn('trend_direction=event.get("direction")', self.trade_contract)

    def test_sheet_writer_allows_trade_signals_commands_and_version_banner_only(self):
        self.assertIn("is_trade_signal_row = _is_trade_signal_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("is_system_version_row = _is_system_version_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("is_telegram_trade_command_row = _is_telegram_trade_command_sheet_row(log_msg)", self.sheet_logger)
        self.assertIn("is_start_direction_row = bool(", self.sheet_logger)
        expected_gate = (
            "if not (\n"
            "        is_trade_signal_row\n"
            "        or is_system_version_row\n"
            "        or is_telegram_trade_command_row\n"
            "        or is_direction_row\n"
            "        or is_start_direction_row\n"
            "        or is_final_direction_row\n"
            "    ):\n"
            "        return False"
        )
        self.assertIn(expected_gate, self.sheet_logger)
        gate_start = self.sheet_logger.index(expected_gate)
        gate_end = self.sheet_logger.index("# Resolve the event market before choosing B열.", gate_start)
        self.assertEqual(self.sheet_logger[gate_start:gate_end].strip(), expected_gate)
        self.assertNotIn("_is_startup_direction_sheet_row", self.server)

    def test_system_version_banner_records_selected_market(self):
        message = "🚀 [SYSTEM] [MARKET=USA] Starting SnowBall Engine Control System (12.23.15)..."
        self.assertTrue(self.is_system_version_row(message))
        self.assertIn("_sheet_explicit_market_match", self.sheet_logger)
        self.assertIn("MARKET", self.sheet_logger)

    def test_startup_direction_notice_is_not_a_trade_sheet_row(self):
        messages = (
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인\n"
            "• 현재 방향: 🔴 BEARISH (하락)\n• 구조 판정: READY",
            "🟢 [KOR] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 재시작 후 현재 방향 확인\n"
            "• 현재 방향: 🟢 BULLISH (상승)\n• 구조 판정: READY",
        )
        for message in messages:
            with self.subTest(message=message):
                self.assertFalse(self.is_trade_signal_row(message))
        self.assertNotIn("_is_startup_direction_sheet_row", self.server)
        self.assertIn("is_start_direction_row = bool(", self.sheet_logger)
        self.assertIn("or is_start_direction_row", self.sheet_logger)

    def test_observation_mode_keeps_confirmed_trade_decisions_in_the_sheet(self):
        dispatch_start = self.trade_contract.index("def dispatch_trade_event(")
        dispatch_end = self.trade_contract.find("\ndef ", dispatch_start + 1)
        dispatch = self.trade_contract[dispatch_start:dispatch_end]
        self.assertIn("if callable(sheet_writer) and sheet_column is not None:", dispatch)
        self.assertNotIn("is_observation_mode", dispatch)
        self.assertIn('globals().get("log_to_sheet_col")', self.runtime)

        apply_start = self.runtime.index("def _market_regime_apply_usa_strategy_signal(")
        apply_end = self.runtime.index("\ndef _market_regime_apply_usa_vertex_detection(", apply_start + 1)
        apply_source = self.runtime[apply_start:apply_end]
        self.assertNotIn("pending_initial_direction", apply_source)
        self.assertIn("if not entry_direction:", apply_source)
        self.assertIn('usa_active_entry_context', apply_source)
        self.assertIn("dispatch_trade_event(", apply_source)
        self.assertIn('globals().get("send_telegram_message")', apply_source)
        self.assertIn("last_vertex_entry_alert_key", apply_source)
        self.assertIn("last_vertex_unheld_sell_telegram_key", apply_source)
        self.assertIn("last_vertex_unheld_sell_sheet_key", apply_source)
        self.assertIn('telegram_sender=(globals().get("send_telegram_message") if', apply_source)
        self.assertIn("else None)", apply_source)
        self.assertIn("last_vertex_entry_sheet_key", apply_source)
        self.assertNotIn("# Audit confirmed strategy actions before any KIS balance", apply_source)
        risk_gate_at = apply_source.index("risk_allowed = (")
        order_context_at = apply_source.index('market_state["usa_active_entry_context"] = {')
        buy_action_at = apply_source.index('action="BUY"')
        self.assertLess(risk_gate_at, order_context_at)
        self.assertLess(order_context_at, buy_action_at)
        accepted_check_at = apply_source.index("confirmed = bool(")
        self.assertLess(accepted_check_at, buy_action_at)
        self.assertIn('sheet_column=(\n                    globals().get("COL_DECI")\n                    if not sheet_already_written else None\n                )', apply_source)
        self.assertIn('action="SELL"', apply_source)
        self.assertIn("last_vertex_exit_sheet_key", apply_source)
        self.assertIn("exit_sheet_written", apply_source)
        self.assertIn("sheet-only", apply_source)

        buy_start = self.runtime.index("def _market_regime_try_buy(")
        buy_end = self.runtime.find("\ndef ", buy_start + 1)
        buy_source = self.runtime[buy_start:buy_end]
        self.assertNotIn("is_observation_mode()", buy_source)
        self.assertIn("_daily_single_trade_submit_buy(", buy_source)
        self.assertIn('if not is_regular_auto_trade_session(mode, "BUY", now_kst):', buy_source)

    def test_auto_toggle_commands_are_audited_but_status_queries_are_not(self):
        self.assertIn("_auto_toggle_command = (", self.telegram_commands)
        self.assertIn('cmd != "/auto" or _auto_toggle_command', self.telegram_commands)
        self.assertIn('cmd in {"/auto1", "/auto2"}', self.telegram_commands)
        self.assertIn("AUTO / KIS GATE", self.telegram_commands)
        self.assertIn('f"• 동작: {_trade_target} ON 요청"', self.telegram_commands)
        self.assertIn('f"• 동작: {_trade_target} OFF 요청"', self.telegram_commands)

    def test_explicit_telegram_trading_commands_are_allowed_as_sheet_rows(self):
        accepted = (
            "🕹️ [USA] [TRADE COMMAND] /auto on\n• 동작: AUTO / KIS GATE ON 요청",
            "🕹️ [KOR] [TRADE COMMAND] /auto off\n• 동작: AUTO / KIS GATE OFF 요청",
            "🕹️ [KOR] [TRADE COMMAND] /buy lev",
        )
        rejected = (
            "🕹️ [USA] [TRADE COMMAND] /auto2 on",
            "🕹️ [USA] [TRADE COMMAND] /auto1 on",
            "🕹️ [USA] [TRADE COMMAND] /auto",
            "🕹️ [USA] [TRADE COMMAND] /status",
            "🕹️ [AUTO] [TRADE COMMAND] /auto on",
        )
        for message in accepted:
            with self.subTest(message=message):
                self.assertTrue(self.is_telegram_trade_command_row(message))
        for message in rejected:
            with self.subTest(message=message):
                self.assertFalse(self.is_telegram_trade_command_row(message))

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
            '_system_start_sheet_row = f"🚀 [SYSTEM] [MARKET={_startup_sheet_market_label}] Starting SnowBall Engine Control System ({VERSION})..."',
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
        self.assertIn('globals().get("log_to_sheet_col")', self.runtime)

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
