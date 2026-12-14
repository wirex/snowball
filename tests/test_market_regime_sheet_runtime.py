"""Tests for writing Market Regime ABCD observations into TRADING."""
import threading
import unittest
from datetime import datetime, timezone

from market_regime_sheet_runtime import (
    REGIME_SHEET_HEADERS,
    build_market_regime_abcd_sheet_row,
    install_market_regime_sheet_runtime,
    log_market_regime_abcd_to_sheet,
    market_regime_abcd_block_reason,
    market_regime_abcd_signal_state,
)


class _InlineThread:
    def __init__(self, target=None, daemon=None):
        self._target = target
        self.daemon = daemon

    def start(self):
        self._target()


class _FakeWorksheet:
    def __init__(self):
        self.col_count = 15
        self.header = [
            "Date", "TREND_DIRECTION", "DIRECTION_ALGORITHM", "SYMBOL", "PRICE",
            "MARKET", "", "", "MAX_DAILY_TRADES", "MAX_CONSECUTIVE_LOSS",
            "STOP_LOSS_COOLDOWN_SEC", "MAX_DAILY_LOSS_PERCENT", "DECISION",
            "SUMMARY", "AI_MARKET_STATE",
        ]
        self.rows = []

    def row_values(self, row_number):
        return list(self.header)

    def update(self, range_name, values, value_input_option=None):
        if range_name != "G1:H1":
            raise AssertionError(range_name)
        self.header[6:8] = list(values[0])

    def insert_row(self, values, index, value_input_option=None):
        self.rows.insert(index - 2, list(values))


class _FakeSpreadsheet:
    def __init__(self, worksheet):
        self._worksheet = worksheet

    def worksheet(self, title):
        if title != "TRADING":
            raise AssertionError(title)
        return self._worksheet


class _FakeClient:
    def __init__(self, spreadsheet):
        self._spreadsheet = spreadsheet
        self.opened_key = None

    def open_by_key(self, key):
        self.opened_key = key
        return self._spreadsheet


def sample_result(**overrides):
    result = {
        "market": "USA",
        "detector_id": "MARKET_REGIME_DETECTOR_V1",
        "market_data_symbol": "SOXX",
        "latest_close": 65.42,
        "selected_strategy": "A",
        "candidate_strategy": "A",
        "candidate_direction": "BULLISH",
        "regime": "TRENDING",
        "regime_direction": "BULLISH",
        "direction": "BULLISH",
        "final_trade_signal": "BULLISH",
        "ready": True,
        "entry_signal_ready": True,
        "entry_signal_confirmed": True,
        "entry_allowed": True,
        "calibration_ready": True,
        "calibration": {"status": "FULL"},
        "rapid": {"active": False},
        "sideways": {"active": False},
        "risk_type": "",
        "reason": "완료 5분봉 진입 조건 확인",
        "source_key": "202612131955",
        "observation_only": False,
        "signal_authority": "OFFICIAL",
    }
    result.update(overrides)
    return result


class MarketRegimeSheetRuntimeTests(unittest.TestCase):
    def test_official_row_preserves_existing_columns_and_uses_canonical_signal(self):
        row = build_market_regime_abcd_sheet_row(
            sample_result(),
            "2026-12-13 19:55:00",
            "ABCD summary",
        )
        self.assertEqual(len(row), 15)
        self.assertEqual(row[0], "2026-12-13 19:55:00")
        self.assertEqual(row[1], "BULLISH")
        self.assertEqual(row[2], "MARKET_REGIME_DETECTOR_V1")
        self.assertEqual(row[3], "SOXX")
        self.assertEqual(row[4], 65.42)
        self.assertEqual(row[5], "USA")
        self.assertEqual(row[6:8], ["TRENDING", "A_TREND_FOLLOWING_V1"])
        self.assertEqual(row[8:12], ["", "", "", ""])
        self.assertEqual(row[12], "READY")
        self.assertEqual(row[13], "ABCD summary")
        self.assertEqual(row[14], "")

    def test_provisional_observed_regime_does_not_override_final_signal(self):
        result = sample_result(
            direction="WAIT", final_trade_signal="WAIT",
            regime_direction="BULLISH", entry_allowed=False,
            calibration_ready=False, calibration={"status": "PROVISIONAL"},
        )
        row = build_market_regime_abcd_sheet_row(result, "2026-12-14 17:16:45")
        self.assertEqual(row[1], "WAIT")
        self.assertIn("observed_direction=🟢 BULLISH", row[13])
        self.assertIn("entry_allowed=False", row[13])

    def test_observer_row_uses_final_trade_signal_not_observed_regime(self):
        result = sample_result(
            direction="BULLISH",
            regime_direction="BULLISH",
            final_trade_signal="BEARISH",
        )
        row = build_market_regime_abcd_sheet_row(result, "2026-12-14 18:00:00")
        self.assertEqual(row[1], "BEARISH")
        self.assertIn("final_signal=🔴 BEARISH", row[13])
        self.assertIn("observed_direction=🟢 BULLISH", row[13])

    def test_rapid_d_is_marked_blocked_and_not_as_a_trade(self):
        result = sample_result(
            selected_strategy="D",
            candidate_strategy="A",
            direction="WAIT",
            final_trade_signal="WAIT",
            regime="RAPID_RISK",
            regime_direction="",
            calibration_ready=False,
            calibration={"status": "PROVISIONAL"},
            entry_signal_ready=False,
            entry_signal_confirmed=False,
            entry_allowed=False,
            rapid={"active": True},
            sideways={"active": False},
            risk_type="RAPID_MOVE",
        )
        self.assertEqual(market_regime_abcd_signal_state(result), "BLOCKED")
        self.assertEqual(market_regime_abcd_block_reason(result), "RAPID_MOVE")
        row = build_market_regime_abcd_sheet_row(result, "2026-12-13 19:55:00")
        self.assertEqual(row[1], "WAIT")
        self.assertEqual(row[12], "WAIT")
        self.assertIn("final_signal=🟡WAIT", row[13])
        self.assertEqual(row[6], "RAPID_RISK")
        self.assertEqual(row[7], "D_NO_TRADE_V1")
        self.assertIn("signal=BLOCKED", row[13])
        self.assertIn("block=RAPID_MOVE", row[13])
        self.assertIn("calibration=PROVISIONAL", row[13])

    def test_sheet_writer_uses_g_and_h_headers_and_deduplicates_same_state(self):
        worksheet = _FakeWorksheet()
        spreadsheet = _FakeSpreadsheet(worksheet)
        client = _FakeClient(spreadsheet)
        logs = []
        now = datetime(2026, 12, 13, 10, 55, tzinfo=timezone.utc)
        namespace = {
            "_market_regime_sheet_Thread": _InlineThread,
            "_as_kst_datetime": lambda value=None: value or now,
            "get_gspread_client": lambda: client,
            "CONFIG": {"SPREADSHEET_ID": "sheet-key"},
            "SHEET_LOG_INSERT_LOCK": threading.Lock(),
            "log_to_file": logs.append,
            "format_market_regime_abcd": lambda value: "formatted ABCD observer",
            "_sheet_quota_is_blocked": lambda: False,
        }
        namespace.update(install_market_regime_sheet_runtime(namespace))

        self.assertTrue(namespace["log_market_regime_abcd_to_sheet"](sample_result(), now))
        self.assertFalse(namespace["log_market_regime_abcd_to_sheet"](sample_result(), now))
        self.assertEqual(client.opened_key, "sheet-key")
        self.assertEqual(worksheet.col_count, 15)
        self.assertEqual(worksheet.header[6:8], list(REGIME_SHEET_HEADERS))
        self.assertEqual(len(worksheet.rows), 1)
        self.assertEqual(worksheet.rows[0][12], "READY")
        self.assertIn("signal=READY", worksheet.rows[0][13])
        self.assertIn("AUTHORITY=OFFICIAL", worksheet.rows[0][13])
        self.assertEqual(worksheet.rows[0][2], "MARKET_REGIME_DETECTOR_V1")
        self.assertEqual(logs, [])


if __name__ == "__main__":
    unittest.main()
