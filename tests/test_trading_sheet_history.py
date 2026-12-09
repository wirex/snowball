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

    def test_colored_decision_engine_status_headings_are_excluded(self):
        self.assertIn("is_direction_row = False", self.sheet_logger)
        self.assertIn("is_start_direction_row = False", self.sheet_logger)
        self.assertIn("is_final_direction_row = False", self.sheet_logger)
        self.assertNotIn("(?:(?:🟢|🔴|🟡|⚪|🧭)", self.sheet_logger)
        for heading in (
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] 총점 -15.60/100",
            "🟡 [KOR] [DIRECTION] [DECISION ENGINE] 총점 +0.00/100",
            "🟢 [USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION]",
        ):
            self.assertTrue(
                "[DIRECTION]" in heading and "[매매]" not in heading
            )

    def test_only_trade_and_order_lifecycle_rows_are_allowed(self):
        gate_start = self.sheet_logger.index("    if not (")
        gate_end = self.sheet_logger.index("    ):\n        return False", gate_start)
        gate = self.sheet_logger[gate_start:gate_end]
        for marker in (
            "is_trade_signal_row",
            "is_confirmed_fill_row",
            "is_order_status_row",
            "is_buy_signal_row",
            "is_buy_attempt_row",
            "is_order_request_row",
            "is_telegram_trade_command_row",
        ):
            self.assertIn(marker, gate)
        for marker in (
            "is_direction_row",
            "is_start_direction_row",
            "is_final_direction_row",
            "is_market_timing_row",
            "is_operational_state_row",
            "is_choch_observation_row",
            "is_ai_api_error_row",
            "is_quant_fallback_row",
        ):
            self.assertNotIn(marker, gate)

    def test_confirmed_timing_alerts_are_not_written_to_trading_sheet(self):
        self.assertIn("is_market_timing_row = False", self.sheet_logger)
        gate_start = self.sheet_logger.index("    if not (")
        gate_end = self.sheet_logger.index("    ):\n        return False", gate_start)
        gate = self.sheet_logger[gate_start:gate_end]
        self.assertNotIn("is_market_timing_row", gate)
        self.assertNotIn("_market_regime_log_confirmed_timing_sheet", self.runtime)

    def test_decision_engine_status_is_logged_but_not_written_to_trading_sheet(self):
        start = self.runtime.index("def _market_regime_publish_status(")
        end = self.runtime.index("\ndef _market_regime_try_buy(", start)
        publisher = self.runtime[start:end]
        self.assertIn("log_to_file(message)", publisher)
        self.assertNotIn("log_to_all(", publisher)
        self.assertIn("_market_regime_notify_direction_change(", publisher)
        self.assertIn("_market_regime_startup_direction_notice(", publisher)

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

    def test_confirmed_strategy_events_share_delivery_and_sheet_algorithm_id(self):
        self.assertIn("from trade_signal_contract import (", self.runtime)
        self.assertIn("dispatch_trade_event", self.runtime)
        self.assertIn("telegram_sender=globals().get(\"send_telegram_message\")", self.runtime)
        self.assertIn("sheet_writer=globals().get(\"log_to_sheet_col\")", self.runtime)
        self.assertIn('r"(?m)^\\s*•\\s*알고리즘\\s*:\\s*([A-Z0-9_.-]{3,80})\\s*$"', self.sheet_logger)
        self.assertIn("if is_trade_signal_row:", self.sheet_logger)
        self.assertIn('return strategy_match.group(1).upper()', self.sheet_logger)
        self.assertIn('return "ORDER_EXECUTION"', self.sheet_logger)
        self.assertIn('• 알고리즘: {strategy_id}', (ROOT / "trade_signal_contract.py").read_text(encoding="utf-8"))
        self.assertIn('f"{icon} [{market}] [매매] {action} {ticker}"', (ROOT / "trade_signal_contract.py").read_text(encoding="utf-8"))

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
