"""Regression tests for precise USA ETF confirmation WAIT reasons."""
import threading
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from market_regime_runtime import install_market_regime_runtime


def safe_float(value, default=None):
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


class UsaEtfConfirmationDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 24, 19, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        self.state = {
            "markets": {"KOR": {}, "USA": {}},
            "notifications": {"KOR": {}, "USA": {}},
            "last_status_messages": {},
            "state_load_error": False,
        }
        self.namespace = {
            "LIVE_CONFIG": {
                "_STARTUP_DIRECTION_NOTICE_PENDING": set(),
                "SHEET_CURRENT_MODE": "USA",
                "CURRENT_MODE": "USA",
                "DUAL_MARKET_MONITOR_ENABLED": False,
            },
            "_as_kst_datetime": lambda value=None: value or self.now,
            "_safe_float": safe_float,
            "_market_regime_state_load": lambda: self.state,
            "_market_regime_state_save": lambda: True,
            "_market_regime_mode_selected": lambda mode: mode == "USA",
            "get_usa_session": lambda _now=None: "REGULAR",
            "send_telegram_message": lambda *_args, **_kwargs: True,
            "log_to_sheet_col": lambda *_args, **_kwargs: True,
            "COL_SUMM": 14,
            "log_to_file": lambda *_args, **_kwargs: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
            "KOR_HOLIDAYS": set(),
        }
        self.namespace["MARKET_REGIME_STATE"] = self.state
        self.namespace["MARKET_REGIME_STATE_LOCK"] = threading.RLock()
        self.installed = install_market_regime_runtime(self.namespace)
        self.namespace.update(self.installed)
        self.namespace["MARKET_REGIME_STATE"] = self.state
        self.namespace["_market_regime_state_load"] = lambda: self.state
        self.namespace["_market_regime_state_save"] = lambda: True
        self.confirm = self.installed["_market_regime_usa_etf_confirmation_snapshot"]

    def reference(
        self,
        *,
        scores=None,
        direction="WAIT",
        confidence=60.0,
        core_ready=True,
        core_aligned=True,
        core_direction="BULLISH",
        core_directions=None,
    ):
        return {
            "status": "READY",
            "direction": direction,
            "confidence": confidence,
            "core_etf_ready": core_ready,
            "core_etf_aligned": core_aligned,
            "core_etf_direction": core_direction,
            "core_etf_directions": core_directions or {
                "QQQ": "BULLISH",
                "SOXX": "BULLISH",
            },
            "component_scores": scores or {
                "SOXX": 10.0,
                "VIXY": 0.0,
                "QQQ": 10.0,
                "USO": 0.0,
                "IEF": 0.0,
                "UUP": 0.0,
            },
            "factor_weights": {
                "SOXX": 40.0,
                "VIXY": 25.0,
                "QQQ": 20.0,
                "USO": 5.0,
                "IEF": 5.0,
                "UUP": 5.0,
            },
        }

    def evaluate(self, reference):
        return self.confirm(
            {"usa_etf_reference_details": reference, "data_key": "USA:TEST"},
            "202612241900",
        )

    def test_aligned_bullish_core_with_low_total_score_is_reported_as_score_wait(self):
        result = self.evaluate(self.reference())

        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["core_etf_direction"], "BULLISH")
        self.assertEqual(
            result["core_etf_directions"],
            {"QQQ": "BULLISH", "SOXX": "BULLISH"},
        )
        self.assertIn("핵심 QQQ/SOXX 방향 일치(BULLISH", result["reason"])
        self.assertIn("ETF 전체 확정 조건 미충족", result["reason"])
        self.assertIn("종합점수=+6.00", result["reason"])
        self.assertIn("합의도=60.0%", result["reason"])
        self.assertNotIn("QQQ/SOXX 방향 불일치", result["reason"])

    def test_opposing_qqq_and_soxx_are_reported_as_core_direction_conflict(self):
        reference = self.reference(
            core_aligned=False,
            core_direction="WAIT",
            core_directions={"QQQ": "BULLISH", "SOXX": "BEARISH"},
        )
        result = self.evaluate(reference)

        self.assertEqual(result["direction"], "WAIT")
        self.assertIn("ETF 확인 핵심 QQQ/SOXX 방향 불일치", result["reason"])
        self.assertIn("QQQ=BULLISH", result["reason"])
        self.assertIn("SOXX=BEARISH", result["reason"])

    def test_aligned_core_opposing_full_universe_is_reported_separately(self):
        reference = self.reference(
            scores={
                "SOXX": -20.0,
                "VIXY": -20.0,
                "QQQ": -20.0,
                "USO": -20.0,
                "IEF": -20.0,
                "UUP": -20.0,
            },
            direction="BEARISH",
            confidence=100.0,
            core_direction="BULLISH",
            core_directions={"QQQ": "BULLISH", "SOXX": "BULLISH"},
        )
        result = self.evaluate(reference)

        self.assertEqual(result["direction"], "WAIT")
        self.assertIn("핵심 QQQ/SOXX 방향과 ETF 전체 유니버스 방향 불일치", result["reason"])
        self.assertIn("핵심=BULLISH", result["reason"])
        self.assertIn("전체 ETF=BEARISH", result["reason"])

    def test_unready_core_inputs_are_reported_as_data_wait_reason(self):
        reference = self.reference(
            core_ready=False,
            core_aligned=False,
            core_direction="WAIT",
            core_directions={"QQQ": "BULLISH", "SOXX": "N/A"},
        )
        result = self.evaluate(reference)

        self.assertEqual(result["direction"], "WAIT")
        self.assertIn("ETF 확인 핵심 QQQ/SOXX 데이터 미준비", result["reason"])
        self.assertIn("QQQ=BULLISH", result["reason"])
        self.assertIn("SOXX=N/A", result["reason"])


if __name__ == "__main__":
    unittest.main()
