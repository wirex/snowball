"""USA STR V1.1 direction persistence and startup restoration."""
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


STR_ID = "STEADY_TREND_REVERSAL_V1"


class UsaStrDirectionPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 10, 17, 50, tzinfo=ZoneInfo("Asia/Seoul"))
        self.state = {
            "markets": {"KOR": {}, "USA": {}},
            "notifications": {"KOR": {}, "USA": {}},
            "last_status_messages": {},
            "state_load_error": False,
        }
        self.messages = []
        self.logs = []
        self.namespace = {
            "LIVE_CONFIG": {
                "_STARTUP_DIRECTION_NOTICE_PENDING": {"USA"},
                "SHEET_CURRENT_MODE": "USA",
                "CURRENT_MODE": "USA",
                "DUAL_MARKET_MONITOR_ENABLED": False,
            },
            "_as_kst_datetime": lambda value=None: value or self.now,
            "_safe_float": safe_float,
            "_market_regime_state_load": lambda: self.state,
            "_market_regime_state_save": lambda: True,
            "_market_regime_mode_selected": lambda mode: mode == "USA",
            "get_usa_session": lambda _now=None: "DAY",
            "send_telegram_message": lambda message, **_kwargs: (
                self.messages.append(message) or True
            ),
            "log_to_file": lambda message: self.logs.append(str(message)),
            "log_event_keepalive": lambda *_args, **_kwargs: None,
            "KOR_HOLIDAYS": set(),
        }
        self.namespace["MARKET_REGIME_STATE"] = self.state
        self.namespace["MARKET_REGIME_STATE_LOCK"] = __import__("threading").RLock()
        self.installed = install_market_regime_runtime(self.namespace)
        self.namespace.update(self.installed)
        # Rebind test state callbacks after installation of production functions.
        self.namespace["MARKET_REGIME_STATE"] = self.state
        self.namespace["_market_regime_state_load"] = lambda: self.state
        self.namespace["_market_regime_state_save"] = lambda: True
        self.record = self.installed["_market_regime_record_confirmed_direction"]
        self.startup_notice = self.installed["_market_regime_startup_direction_notice"]

    def usa_result(self, direction="BEARISH", source=STR_ID):
        return {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": direction,
            "direction_source": source,
            "score": -100.0 if direction == "BEARISH" else 100.0,
            "confidence": 100.0,
            "data_key": "SOXL:1m:1800000000",
        }

    def test_str_confirmed_direction_persists_without_extra_two_sample_gate(self):
        result = self.usa_result("BEARISH")
        self.assertTrue(self.record("USA", result, self.now))
        saved = self.state["markets"]["USA"]
        self.assertEqual(saved["last_confirmed_direction"], "BEARISH")
        self.assertEqual(saved["last_confirmed_direction_source"], STR_ID)
        self.assertEqual(saved["last_confirmed_source_key"], "SOXL:1m:1800000000")
        self.assertNotIn("last_confirmed_sample_count", saved)
        self.assertTrue(result["usa_direction_confirmed"])

    def test_retired_vertex_or_unrecognized_source_cannot_be_persisted(self):
        for source in ("VERTEX_DETECTION_V3", "SOXX_STRUCTURE", ""):
            with self.subTest(source=source):
                result = self.usa_result("BULLISH", source=source)
                self.assertFalse(self.record("USA", result, self.now))
        self.assertNotIn("last_confirmed_direction", self.state["markets"]["USA"])

    def test_usa_rollover_drops_legacy_vertex_trade_cycle_guard(self):
        self.state["markets"]["USA"] = {
            "session_date": "20261209",
            "last_vertex_entry_direction": "BULLISH",
            "last_confirmed_direction": "BULLISH",
            "last_confirmed_direction_source": "VERTEX_DETECTION_V3",
            "usa_vertex_coordinator_state": {"last_signal_direction": "BULLISH"},
            "last_vertex_entry_alert_direction": "BULLISH",
        }
        market_state = self.installed["_market_regime_market_state"]
        rolled = market_state("USA", "20261210")
        self.assertEqual(rolled["last_vertex_entry_direction"], "")
        self.assertNotIn("usa_vertex_coordinator_state", rolled)
        self.assertNotIn("last_vertex_entry_alert_direction", rolled)

    def test_startup_restores_only_a_saved_str_full_status_message(self):
        saved_message = (
            "🟢 [USA] [DIRECTION] [DECISION ENGINE] [STR V1.1] 최종 방향: BULLISH\n"
            "• 알고리즘: STEADY_TREND_REVERSAL_V1\n"
            "• 공식 기준: SOXL 완료 5분봉 상승 추세 + 1분봉 눌림·돌파"
        )
        self.state["last_status_messages"] = {
            "USA": {
                "message": saved_message,
                "created_at": "2026-12-10T17:40:00+09:00",
                "direction": "BULLISH",
                "status": "READY",
                "direction_source": STR_ID,
            }
        }
        result = {
            "evaluated": False,
            "duplicate_bar": True,
            "status": "DATA_WAIT",
            "direction": "WAIT",
        }
        self.assertTrue(self.startup_notice("USA", result, self.now))
        self.assertEqual(len(self.messages), 1)
        self.assertIn("이전 STR V1.1 최종 상태 복원", self.messages[0])
        self.assertIn("원본 평가 시각: 2026-12-10T17:40:00+09:00 KST", self.messages[0])
        self.assertIn(saved_message, self.messages[0])
        self.assertIn("신규 매수·매도 주문 지시가 아닙니다.", self.messages[0])

    def test_startup_does_not_restore_a_saved_vertex_direction(self):
        saved_message = (
            "🟢 [USA] [DIRECTION] [DECISION ENGINE] [VERTEX DETECTION] 최종 방향: BULLISH\n"
            "• 공식 기준: SOXL VERTEX_DETECTION_V3"
        )
        self.state["last_status_messages"] = {
            "USA": {
                "message": saved_message,
                "created_at": "2026-12-10T17:40:00+09:00",
                "direction": "BULLISH",
                "status": "READY",
                "direction_source": "VERTEX_DETECTION_V3",
            }
        }
        result = {
            "evaluated": False,
            "duplicate_bar": True,
            "status": "DATA_WAIT",
            "direction": "WAIT",
        }
        self.assertTrue(self.startup_notice("USA", result, self.now))
        self.assertIn("재시작 후 방향 확인 대기", self.messages[0])
        self.assertIn("STR V1.1", self.messages[0])
        self.assertNotIn("이전 STR V1.1 최종 상태 복원", self.messages[0])
        self.assertNotIn("현재 방향: BULLISH", self.messages[0])

    def test_current_direction_startup_message_uses_str_rules(self):
        result = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BULLISH",
            "direction_source": STR_ID,
            "score": 100.0,
            "confidence": 100.0,
            "data_key": "SOXL:1m:1800000000",
            "usa_strategy_signal": {
                "observed_direction": "BULLISH",
                "entry_direction": "BULLISH",
                "reason": "완료 5분봉 상승 추세 + 1분봉 눌림·돌파",
                "session": "DAY",
                "soxl_completed_1m_count": 300,
                "soxl_completed_1m_age_sec": 4.0,
            },
            "composite_reference": {"score": 18.5, "direction": "BULLISH"},
        }
        self.assertTrue(self.startup_notice("USA", result, self.now))
        self.assertEqual(len(self.messages), 1)
        self.assertIn("공식 기준: STR V1.1", self.messages[0])
        self.assertIn("현재 방향: BULLISH", self.messages[0])
        self.assertIn("BULLISH는 SOXL, BEARISH는 SOXS 방향", self.messages[0])
        self.assertIn("완료 5분봉", self.messages[0])
        self.assertIn("실제 주문은 별도 AUTO·잔고·위험 게이트", self.messages[0])
        self.assertNotIn("역피봇", self.messages[0])


if __name__ == "__main__":
    unittest.main()
