"""USA direction persistence and startup restoration for SOXL Vertex Detection V3."""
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


class VertexDirectionPersistenceTests(unittest.TestCase):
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
        self.config = {"_STARTUP_DIRECTION_NOTICE_PENDING": {"USA"}}
        self.namespace = {
            "LIVE_CONFIG": {
                **self.config,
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
        self.installed = install_market_regime_runtime(self.namespace)
        self.record = self.installed["_market_regime_record_confirmed_direction"]
        self.startup_notice = self.installed["_market_regime_startup_direction_notice"]
        self.market_state = self.installed["_market_regime_market_state"]

    def usa_result(self, bucket, direction="BEARISH", confidence=100.0, source="VERTEX_DETECTION_V3"):
        return {
            "evaluated": True, "duplicate_bar": False, "status": "READY",
            "direction": direction, "direction_source": source,
            "confidence": confidence, "data_key": f"SOXL:1m:{bucket}",
            "bar_key": f"SOXL:1m:{bucket}",
            "vertex_detection": {"data_status": "READY", "source_key": f"SOXL:1m:{bucket}"},
        }


    def test_one_confirmed_v3_pivot_source_persists_without_secondary_5m_gate(self):
        result = self.usa_result(100)
        self.assertTrue(self.record("USA", result, self.now))
        saved = self.state["markets"]["USA"]
        self.assertEqual(saved["last_confirmed_direction"], "BEARISH")
        self.assertEqual(saved["last_confirmed_direction_source"], "VERTEX_DETECTION_V3")
        self.assertEqual(saved["last_confirmed_source_key"], "SOXL:1m:100")

        repeated = self.usa_result(100)
        self.assertFalse(self.record("USA", repeated, self.now))
        self.assertEqual(saved["last_confirmed_source_key"], "SOXL:1m:100")


    def test_kor_confirmed_v3_pivot_persists_only_in_the_kor_state(self):
        source_key = "069500:KRX:1m:1796963400"
        result = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BULLISH",
            "direction_source": "VERTEX_DETECTION_V3",
            "confidence": 100.0,
            "data_key": source_key,
            "bar_key": source_key,
            "vertex_detection": {
                "symbol": "069500",
                "data_status": "READY",
                "source_key": source_key,
            },
        }
        self.assertTrue(self.record("KOR", result, self.now))
        self.assertEqual(
            self.state["markets"]["KOR"]["last_confirmed_direction"],
            "BULLISH",
        )
        self.assertEqual(
            self.state["markets"]["KOR"]["last_confirmed_source_key"],
            source_key,
        )
        self.assertNotIn("last_confirmed_direction", self.state["markets"]["USA"])
        self.assertFalse(self.record("KOR", result, self.now))

    def test_kor_startup_restores_only_saved_kodex_200_v3_status(self):
        saved_message = (
            "🟢 [KOR] [VERTEX DETECTION V3] 공식 방향: BULLISH\\n"
            "• 공식 기준: 069500 완료 1분봉 피봇 비교"
        )
        self.state["last_status_messages"] = {
            "KOR": {
                "message": saved_message,
                "created_at": "2026-12-10T17:40:00+09:00",
                "direction": "BULLISH",
                "status": "READY",
                "direction_source": "VERTEX_DETECTION_V3",
            }
        }
        self.namespace["LIVE_CONFIG"]["_STARTUP_DIRECTION_NOTICE_PENDING"] = {"KOR"}
        self.namespace["LIVE_CONFIG"]["SHEET_CURRENT_MODE"] = "KOR"
        self.namespace["LIVE_CONFIG"]["CURRENT_MODE"] = "KOR"
        self.namespace["_market_regime_mode_selected"] = lambda mode: mode == "KOR"
        result = {"evaluated": False, "duplicate_bar": True, "status": "DATA_WAIT", "direction": "WAIT"}
        self.assertTrue(self.startup_notice("KOR", result, self.now))
        self.assertEqual(len(self.messages), 1)
        self.assertIn("069500 완료 1분봉", self.messages[0])
        self.assertIn("마지막 공식 방향 복원", self.messages[0])
        self.assertFalse(self.namespace["LIVE_CONFIG"]["_STARTUP_DIRECTION_NOTICE_PENDING"])

    def test_retired_soxx_structure_source_cannot_be_persisted(self):
        old = self.usa_result(100, source="SOXX_STRUCTURE")
        self.assertFalse(self.record("USA", old, self.now))
        self.assertNotIn("last_confirmed_direction", self.state["markets"]["USA"])

    def test_usa_startup_does_not_restore_retired_structure_direction_or_pivots(self):
        self.state["markets"]["USA"] = {
            "last_confirmed_direction": "BEARISH",
            "last_confirmed_status": "READY",
            "last_confirmed_score": -11.2,
            "last_confirmed_confidence": 90.0,
            "last_confirmed_direction_source": "SOXX_STRUCTURE",
            "last_swing_structure_snapshot": {
                "direction": "BEARISH",
                "pattern": "LH_LL",
                "high": {"price": 100.0, "timestamp": 1_800_000_000},
                "low": {"price": 95.0, "timestamp": 1_800_000_060},
            },
            "last_swing_structure_notice_direction": "BEARISH",
        }
        result = {
            "evaluated": False,
            "duplicate_bar": True,
            "status": "DATA_WAIT",
            "direction": "WAIT",
        }
        self.assertTrue(self.startup_notice("USA", result, self.now))
        self.assertEqual(len(self.messages), 1)
        self.assertIn("재시작 후 방향 확인 대기", self.messages[0])
        self.assertIn("현재 방향: WAIT", self.messages[0])
        self.assertIn("SOXL 완료 1분봉", self.messages[0])
        self.assertNotIn("현재 방향: BEARISH", self.messages[0])
        self.assertFalse(self.config["_STARTUP_DIRECTION_NOTICE_PENDING"])

    def test_usa_startup_restores_only_a_saved_vertex_full_status_message(self):
        saved_message = (
            "🟢 [USA] [DIRECTION] [DECISION ENGINE] [VERTEX DETECTION] 최종 방향: BULLISH\n"
            "• 역피봇 고점 비교: 이전 100.00 → 최신 101.00\n"
            "• 공식 기준: SOXL Vertex Detection V3"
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
        self.assertEqual(len(self.messages), 1)
        self.assertIn("마지막 공식 방향 복원", self.messages[0])
        self.assertIn("원본 평가 시각: 2026-12-10T17:40:00+09:00 KST", self.messages[0])
        self.assertIn(saved_message, self.messages[0])
        self.assertIn("신규 주문 지시가 아닙니다.", self.messages[0])
        self.assertFalse(self.config["_STARTUP_DIRECTION_NOTICE_PENDING"])

    def test_usa_startup_does_not_restore_legacy_soxx_vertex_status(self):
        saved_message = (
            "🟢 [USA] [DIRECTION] [DECISION ENGINE] [VERTEX DETECTION] 최종 방향: BULLISH\\n"
            "• 공식 기준: SOXX Vertex Detection V1"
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
        self.assertNotIn("마지막 공식 방향 복원", self.messages[0])
        self.assertNotIn("현재 방향: BULLISH", self.messages[0])

    def test_new_live_vertex_direction_is_reported_but_not_as_an_order(self):
        result = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BULLISH",
            "direction_source": "VERTEX_DETECTION_V3",
            "score": 29.98,
            "confidence": 100.0,
            "data_key": "SOXL:1800000000",
        }
        self.assertTrue(self.startup_notice("USA", result, self.now))
        self.assertEqual(len(self.messages), 1)
        self.assertIn("현재 공식 방향 확인: BULLISH", self.messages[0])
        self.assertIn("SOXL 완료 1분봉", self.messages[0])
        self.assertIn("신규 주문 지시가 아닙니다.", self.messages[0])

    def test_old_status_title_is_not_restored_even_when_message_is_saved(self):
        self.state["last_status_messages"] = {
            "USA": {
                "message": (
                    "🔴 [USA] [DIRECTION] [DECISION ENGINE] [SOXX STRUCTURE] 최종 방향: BEARISH\n"
                    "• SOXX LH/LL"
                ),
                "created_at": "2026-12-10T17:40:00+09:00",
                "direction": "BEARISH",
                "status": "READY",
                "direction_source": "SOXX_STRUCTURE",
            }
        }
        result = {"evaluated": False, "duplicate_bar": True, "status": "DATA_WAIT", "direction": "WAIT"}
        self.assertTrue(self.startup_notice("USA", result, self.now))
        self.assertIn("현재 방향: WAIT", self.messages[0])
        self.assertNotIn("마지막 공식 방향 복원", self.messages[0])


if __name__ == "__main__":
    unittest.main()
