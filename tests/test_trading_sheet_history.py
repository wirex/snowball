import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestDecisionEngineTradingSheetHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.decision_engine = (ROOT / "decision_engine.py").read_text(encoding="utf-8")
        cls.forecast_engine = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = cls.server.index("def log_to_sheet_col(")
        end = cls.server.find("\ndef ", start + 1)
        cls.sheet_logger = cls.server[start:end if end >= 0 else None]

    def test_current_colored_decision_engine_heading_is_allowed_in_trading_sheet(self):
        pattern_text = (
            r"(?m)^\\s*(?:(?:🟢|🔴|🟡|⚪)\\s+)?"
            r"\\[(?:KOR|USA)\\]\\s+\\[DIRECTION\\]\\s+"
            r"\\[DECISION ENGINE\\](?:\\s|$)"
        )
        self.assertIn(
            r"(?m)^\\s*(?:(?:🟢|🔴|🟡|⚪)\\s+)?\\[(?:KOR|USA)\\]\\s+\\[DIRECTION\\]\\s+\\[DECISION ENGINE\\](?:\\s|$)",
            self.sheet_logger,
        )
        pattern = re.compile(pattern_text, flags=re.IGNORECASE)
        for heading in (
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] 총점 -35.52/100",
            "🟡 [KOR] [DIRECTION] [DECISION ENGINE] 총점 +0.00/100",
            "[USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION]",
        ):
            with self.subTest(heading=heading):
                self.assertIsNotNone(pattern.search(heading))

    def test_direction_and_operational_rows_are_allowed_in_trading_sheet(self):
        for marker in (
            "is_direction_row = bool(",
            "is_start_direction_row = bool(",
            "is_operational_state_row = bool(",
            "or is_direction_row",
            "or is_start_direction_row",
            "or is_operational_state_row",
        ):
            self.assertIn(marker, self.sheet_logger)

    def test_confirmed_timing_rows_are_allowed_and_capture_action_and_long_reference(self):
        self.assertIn("is_market_timing_row = bool(", self.sheet_logger)
        self.assertIn("or is_market_timing_row", self.sheet_logger)
        self.assertIn("sheet_price_ticker = (", self.sheet_logger)
        self.assertIn('USA_LEV if sheet_price_market_mode == "USA" else KOR_LEV', self.sheet_logger)
        self.assertIn("sheet_event_price_snapshot", self.sheet_logger)
        self.assertIn("new_row_data[12] = timing_decision", self.sheet_logger)
        self.assertIn("or is_market_timing_row", self.sheet_logger)

    def test_decision_engine_direction_change_reaches_telegram_and_sheet(self):
        self.assertIn(
            "sent = bool(send_telegram_message(message, apply_direction_light=False))",
            self.runtime,
        )
        self.assertIn("def _market_regime_publish_status(", self.runtime)
        self.assertIn("log_to_all(\n        COL_SUMM,\n        message,", self.runtime)
        self.assertIn("trend_direction=str(result.get", self.runtime)

    def test_direction_status_has_market_session_and_evaluation_time(self):
        self.assertIn('f"{direction_light} [{mode}] [DIRECTION] [DECISION ENGINE]', self.runtime)
        self.assertIn("세션:", self.runtime)
        self.assertIn("평가 시각:", self.runtime)

    def test_trading_sheet_direction_is_three_state(self):
        self.assertIn('"BULLISH","BEARISH","NEUTRAL"', self.server)
        self.assertIn('LIVE_CONFIG.get("TREND_DIRECTION"', self.sheet_logger)
        self.assertNotIn('MAIN_SIGNAL_SOURCE = "SESSION_EMA"', self.server)

    def test_trading_column_f_is_market_code_not_hard_stop_setting(self):
        self.assertIn('sheet.update_cell(1, 6, "MARKET")', self.sheet_logger)
        self.assertIn("new_row_data[5] = event_market_code", self.sheet_logger)
        self.assertNotIn("new_row_data[5] = actual_hard_stop", self.sheet_logger)
        self.assertIn('"HARD_STOP_PERCENT"', self.sheet_logger)
        self.assertIn('"HARD_STOP_PERCENT_USA"', self.server)
        self.assertIn('"HARD_STOP_PERCENT"', self.server)
        self.assertIn('event_market_mode in ("KOR", "USA")', self.sheet_logger)
        self.assertIn(r"\[\s*(KOR|USA)\b[^\]]*\]", self.sheet_logger)

    def test_trade_sheet_market_uses_traded_ticker_before_active_mode(self):
        self.assertIn("_sheet_event_ticker_market = \"\"", self.sheet_logger)
        self.assertIn("((USA_LEV, USA_INV), \"USA\")", self.sheet_logger)
        self.assertIn("((KOR_LEV, KOR_INV), \"KOR\")", self.sheet_logger)
        self.assertIn("else _sheet_event_ticker_market", self.sheet_logger)
        self.assertIn("the traded ticker, not CURRENT_MODE, outranks the active global mode", self.sheet_logger)

    def test_trade_lifecycle_direction_uses_market_specific_cached_result(self):
        self.assertIn("_sheet_event_market_code", self.sheet_logger)
        self.assertIn("DECISION_ENGINE.last_result(_sheet_event_market_code)", self.sheet_logger)
        self.assertIn("market result unavailable; recorded NEUTRAL", self.sheet_logger)
        self.assertIn("not write the other", self.sheet_logger)
        self.assertIn("else _sheet_event_ticker_market", self.sheet_logger)
        self.assertIn('or str(LIVE_CONFIG.get("CURRENT_MODE")', self.sheet_logger)

    def test_source_version_matches_release_header(self):
        version_line = next(
            line for line in self.server.splitlines()
            if line.startswith('VERSION = "')
        )
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f"# Version: {version}", self.server.splitlines()[:10])
        decision_version_line = next(
            line for line in self.decision_engine.splitlines()
            if line.startswith('VERSION = "')
        )
        self.assertEqual(decision_version_line.split('"')[1], version)
        forecast_version_line = next(
            line for line in self.forecast_engine.splitlines()
            if line.startswith('VERSION = "')
        )
        self.assertEqual(forecast_version_line.split('"')[1], version)


if __name__ == "__main__":
    unittest.main()
