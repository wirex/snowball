import ast
import re
import unittest
from pathlib import Path


class TestTradingSheetHistoryPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.source = (root / "server.py").read_text(encoding="utf-8")
        cls.helper_source = (root / "ema_primary_bos_manager.py").read_text(encoding="utf-8")
        start = cls.source.index("def log_to_sheet_col(")
        end = cls.source.find("\ndef ", start + 1)
        cls.sheet_logger = cls.source[start:end if end >= 0 else None]
        gate_start = cls.sheet_logger.index("    if not (")
        gate_end = cls.sheet_logger.index("        return False", gate_start)
        cls.allow_list = cls.sheet_logger[gate_start:gate_end]

    def test_verified_fills_and_primary_structure_decisions_are_allowed(self):
        for row_type in (
            "is_confirmed_fill_row",
            "is_buy_signal_row",
            "is_trade_signal_row",
            "is_start_direction_row",
        ):
            self.assertIn(row_type, self.allow_list)
        self.assertIn("is_confirmed_fill_row =", self.sheet_logger)
        self.assertIn("is_buy_signal_row =", self.sheet_logger)
        self.assertIn("is_trade_signal_row =", self.sheet_logger)

    def test_direction_rows_use_active_session_ema(self):
        self.assertIn("if is_buy_signal_row:", self.sheet_logger)
        self.assertIn(
            'return str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA")',
            self.sheet_logger,
        )
        direction_start = self.sheet_logger.index(
            "# 확정 방향/시작 방향/매매 신호는 활성 세션의 EMA 주기/분봉 엔진으로 기록한다."
        )
        direction_end = self.sheet_logger.index(
            'if "SOX TREND PULLBACK" in upper', direction_start
        )
        direction_classifier = self.sheet_logger[direction_start:direction_end]
        self.assertIn('return str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA")', direction_classifier)
        self.assertNotIn('return "SWING30_STRUCTURE_30"', direction_classifier)

    def test_legacy_swing30_labels_are_normalized_not_emitted(self):
        legacy_start = self.sheet_logger.index(
            'if entry_label in ("SWING30_STRUCTURE_30"'
        )
        legacy_end = self.sheet_logger.index(
            'if entry_label in ("EMA20_1M", "EMA20_3M", "EMA20_5M", "EMA30_3M", "SESSION_EMA")', legacy_start
        )
        legacy_classifier = self.sheet_logger[legacy_start:legacy_end]
        self.assertIn('return str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA")', legacy_classifier)
        self.assertIn('return "BOS_CHOCH_WATCH_5M"', legacy_classifier)
        self.assertNotIn('return "SWING30_STRUCTURE_30"', legacy_classifier)
        self.assertIn('or is_buy_signal_row', legacy_classifier)

    def test_trading_column_is_renamed_to_direction_algorithm_only(self):
        self.assertIn('sheet.update_cell(1, 3, "DIRECTION_ALGORITHM")', self.sheet_logger)
        self.assertIn('"MARKET_TYPE": "AUTO"', self.source)
        self.assertIn('if "MARKET_TYPE" in row:', self.source)
        self.assertIn('if entry_label in ("SWING30_STRUCTURE_30"', self.sheet_logger)

    def test_order_and_choch_market_types_remain_separate(self):
        self.assertIn('return "ORDER_EXECUTION"', self.sheet_logger)
        self.assertIn('return "BOS_CHOCH_WATCH_5M"', self.sheet_logger)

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

    def test_market_first_trade_alerts_are_logged_even_in_observation_mode(self):
        tree = ast.parse(self.source)
        helper = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_is_trade_signal_sheet_row"
        )
        namespace = {"re": re}
        module = ast.Module(body=[helper], type_ignores=[])
        exec(compile(module, "<trade-sheet-helper>", "exec"), namespace)
        is_trade_row = namespace["_is_trade_signal_sheet_row"]

        messages = (
            "📌 [매매] USA | REGULAR\n• 진입 판정: WAIT",
            "📌 [USA] [매매] | DAY\n• 진입 판정: BLOCKED",
            "<b>[USA] 🔴 📌 [매매]</b>\nDAY\n• 상태: 관망모드(자동매매 OFF)",
            "**[KOR] 🟢 📌 [매매]**\nREGULAR\n• 상태: 관망모드(자동매매 OFF)",
        )
        for message in messages:
            with self.subTest(message=message.splitlines()[0]):
                self.assertTrue(is_trade_row(message))

        self.assertFalse(
            is_trade_row("📊 [USA] [시장 브리핑]\n• 설명: [매매]와는 별도 메시지")
        )
        self.assertIn(
            "is_trade_signal_row = _is_trade_signal_sheet_row(log_msg)",
            self.sheet_logger,
        )
        self.assertNotIn("is_observation_mode()", self.sheet_logger)
        self.assertIn("log_to_all(COL_SUMM, timing_msg, trend_direction=new_signal)", self.source)

    def test_startup_direction_notice_is_saved_as_ema_direction_history(self):
        self.assertIn("is_start_direction_row = bool(", self.sheet_logger)
        self.assertIn("is_start_direction_row", self.allow_list)
        startup_pattern = re.compile(
            r"(?m)^\s*(?:🟢|🔴|🟡|⚪)?\s*🚀\s*\[(?:(?:KOR 국장|USA 미장) )?시작 방향\]\s*$"
        )
        for title in (
            "🚀 [시작 방향]",
            "🟢 🚀 [시작 방향]",
            "🚀 [KOR 국장 시작 방향]",
            "🚀 [USA 미장 시작 방향]",
        ):
            self.assertIsNotNone(startup_pattern.search(title), title)

    def test_startup_direction_notice_identifies_market_and_session(self):
        self.assertIn(
            '"USA 미장" if mode == "USA" else "KOR 국장"',
            self.source,
        )
        self.assertIn('"DAY": "미국 주간거래(DAY)"', self.source)
        self.assertIn('"REGULAR": "미국 정규장(REGULAR)"', self.source)
        self.assertIn('_direction_notice_session_text = "국내 정규장(REGULAR)"', self.source)
        self.assertIn(
            'f"🚀 [{_direction_notice_market_label} 시작 방향]"',
            self.source,
        )
        self.assertIn(
            'f"🧾 [{_direction_notice_market_label} 시작 상태 복원]"',
            self.source,
        )

    def test_operational_order_and_structure_rows_are_allowed(self):
        for row_type in (
            "is_operational_state_row",
            "is_order_request_row",
            "is_buy_attempt_row",
            "is_choch_observation_row",
            "is_order_status_row",
            "is_telegram_trade_command_row",
            "is_direction_row",
            "is_final_direction_row",
        ):
            self.assertIn(row_type, self.allow_list)

        operational_pattern = re.compile(
            r"\[(?:MODE|BOOT|SYSTEM|SESSION)\]",
            re.IGNORECASE,
        )
        version_line = next(line for line in self.source.splitlines() if line.startswith('VERSION = "'))
        current_version = version_line.split('"')[1]
        for message in (
            f"🚀 [BOOT] Snowball Engine 시작 | VERSION={current_version}",
            "🚀 [SYSTEM] SnowBall Engine의 모든 백그라운드 멀티스레드가 정상 가동되었습니다.",
            "🔄 [SYSTEM] 일일 매매 누적 데이터 및 리스크 제어 변수가 초기화되었습니다.",
            "ℹ️ [SESSION] KOR 장중 재시작 — 해당 시장 신호 유지 예정 (KOR:2026-11-18)",
        ):
            self.assertIsNotNone(operational_pattern.search(message))

    def test_normal_direction_output_exposes_only_the_three_states(self):
        self.assertIn('MAIN_SIGNAL_SOURCE = "SESSION_EMA"', self.source)
        self.assertIn(
            'if bool(result.get("SESSION_EMA_ENGINE_ENABLED", False)):',
            self.helper_source,
        )
        self.assertIn('lines.append(f"• 최종 방향(5분 기준 추세): {direction}")', self.helper_source)
        self.assertIn("1분 진입방향", self.helper_source)
        self.assertIn("EMA_TREND_DIRECTION_ALIGNMENT", self.helper_source)
        self.assertNotIn("BOS/CHoCH 위험관리:", self.source)
        self.assertNotIn("구조 상세:", self.source)

    def test_choch_exit_only_sheet_type_is_removed(self):
        self.assertNotIn("risk_exit_only", self.source)
        self.assertNotIn("BOS_CHOCH_EXIT_5M", self.source)
        self.assertIn('return "BOS_CHOCH_WATCH_5M"', self.source)

    def test_external_google_ai_provider_and_manual_ai_code_are_removed(self):
        self.assertNotRegex(self.source, re.compile(r"vertex|gemini", re.IGNORECASE))
        self.assertNotIn("google.generativeai", self.source)
        self.assertNotIn("generativelanguage", self.source)
        self.assertNotIn("def run_local_ai_brain", self.source)
        self.assertNotIn('elif cmd in ["/ai"]:', self.source)
        self.assertRegex(self.source, r'VERSION = "\d{1,2}\.\d{2}\.\d{2}"')

    def test_local_ai_serialization_stack_is_removed(self):
        self.assertNotIn("LOCAL_AI_ANALYSIS_LOCK", self.source)
        self.assertNotIn("def _serialize_local_ai_analysis(func):", self.source)
        self.assertNotIn("@_serialize_local_ai_analysis", self.source)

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
