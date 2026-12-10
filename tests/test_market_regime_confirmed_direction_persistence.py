"""Persist USA directions only after consecutive SOXX 5m samples."""
import unittest
import tempfile
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from market_regime_runtime import install_market_regime_runtime


def _safe_float(value, default=None):
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


class ConfirmedUsaDirectionPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 9, 17, 50, tzinfo=ZoneInfo("Asia/Seoul"))
        self.state = {
            "markets": {"KOR": {}, "USA": {}},
            "notifications": {"KOR": None, "USA": None},
            "state_load_error": False,
        }
        self.messages = []
        self.logs = []
        self.config = {"_STARTUP_DIRECTION_NOTICE_PENDING": {"USA"}}
        self.namespace = {
            "LIVE_CONFIG": {**self.config, "SHEET_CURRENT_MODE": "USA", "DUAL_MARKET_MONITOR_ENABLED": True},
            "_as_kst_datetime": lambda value=None: value or self.now,
            "_safe_float": _safe_float,
            "_market_regime_state_load": lambda: self.state,
            "_market_regime_state_save": lambda: True,
            "get_usa_session": lambda _now=None: "DAY",
            "send_telegram_message": lambda message, **_kwargs: (
                self.messages.append(message) or True
            ),
            "log_to_file": lambda message: self.logs.append(str(message)),
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        self.installed = install_market_regime_runtime(self.namespace)
        self.record = self.installed["_market_regime_record_confirmed_direction"]
        self.startup_notice = self.installed["_market_regime_startup_direction_notice"]

    def _usa_result(self, bucket, direction="BEARISH", confidence=70.0):
        score = -11.2 if direction == "BEARISH" else 18.5
        return {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": direction,
            "direction_source": "SOXX_STRUCTURE",
            "composite_reference": {
                "score": score,
                "confidence": confidence,
            },
            "usa_timing_5m_bucket": bucket,
            "bar_key": f"minute-{bucket}",
        }

    def test_low_consensus_bearish_is_not_saved_even_when_status_is_ready(self):
        result = self._usa_result(100, confidence=51.0)
        self.assertFalse(self.record("USA", result, self.now))
        market = self.state["markets"]["USA"]
        self.assertNotIn("last_confirmed_direction", market)
        self.assertEqual(market["direction_candidate_count"], 0)
        self.assertFalse(result["usa_direction_confirmed"])

    def test_requires_two_distinct_consecutive_five_minute_buckets(self):
        first = self._usa_result(100, confidence=72.0)
        self.assertFalse(self.record("USA", first, self.now))
        self.assertEqual(first["usa_direction_confirmation_count"], 1)
        self.assertFalse(first["usa_direction_confirmed"])
        self.assertNotIn("last_confirmed_direction", self.state["markets"]["USA"])

        # Re-reading the same 5m bucket is not a second confirmation.
        repeated = self._usa_result(100, confidence=72.0)
        self.assertFalse(self.record("USA", repeated, self.now))
        self.assertEqual(repeated["usa_direction_confirmation_count"], 1)
        self.assertFalse(repeated["usa_direction_confirmed"])

        second = self._usa_result(101, confidence=72.0)
        self.assertTrue(self.record("USA", second, self.now))
        self.assertEqual(second["usa_direction_confirmation_count"], 2)
        self.assertTrue(second["usa_direction_confirmed"])
        market = self.state["markets"]["USA"]
        self.assertEqual(market["last_confirmed_direction"], "BEARISH")
        self.assertEqual(market["last_confirmed_sample_count"], 2)
        self.assertEqual(market["last_confirmed_sample_bucket"], 101)

    def test_direction_change_needs_two_new_consecutive_buckets(self):
        self.assertFalse(self.record("USA", self._usa_result(100, "BULLISH"), self.now))
        self.assertTrue(self.record("USA", self._usa_result(101, "BULLISH"), self.now))
        market = self.state["markets"]["USA"]
        self.assertEqual(market["last_confirmed_direction"], "BULLISH")

        # A one-bucket reversal candidate must not replace the saved direction.
        self.assertFalse(self.record("USA", self._usa_result(102, "BEARISH"), self.now))
        self.assertEqual(market["last_confirmed_direction"], "BULLISH")
        self.assertEqual(market["direction_candidate_count"], 1)

        self.assertTrue(self.record("USA", self._usa_result(103, "BEARISH"), self.now))
        self.assertEqual(market["last_confirmed_direction"], "BEARISH")

    def test_low_consensus_bearish_cannot_overwrite_previous_confirmed_bullish(self):
        first = self._usa_result(100, direction="BULLISH", confidence=68.0)
        second = self._usa_result(101, direction="BULLISH", confidence=68.0)
        self.assertFalse(self.record("USA", first, self.now))
        self.assertTrue(self.record("USA", second, self.now))
        market = self.state["markets"]["USA"]
        self.assertEqual(market["last_confirmed_direction"], "BULLISH")

        # A bearish structure candidate with 51% diagnostic consensus is not
        # qualified and must not replace the last confirmed BULLISH snapshot.
        weak_bearish = self._usa_result(102, direction="BEARISH", confidence=51.0)
        self.assertFalse(self.record("USA", weak_bearish, self.now))
        self.assertEqual(market["last_confirmed_direction"], "BULLISH")
        self.assertEqual(market["last_confirmed_confidence"], 68.0)
        self.assertEqual(market["direction_candidate_count"], 0)

    def test_old_low_confidence_saved_bearish_is_not_replayed_on_restart(self):
        self.state["markets"]["USA"] = {
            "last_confirmed_direction": "BEARISH",
            "last_confirmed_status": "READY",
            "last_confirmed_score": -11.2,
            "last_confirmed_confidence": 51.0,
            "last_confirmed_at": "2026-12-09T17:12:00+09:00",
            "last_confirmed_direction_source": "SOXX_STRUCTURE",
        }
        result = {
            "evaluated": False,
            "duplicate_bar": True,
            "status": "DATA_WAIT",
            "direction": "WAIT",
        }
        self.assertTrue(self.startup_notice("USA", result, self.now))
        self.assertEqual(len(self.messages), 1)
        self.assertIn("현재 방향 확인 대기", self.messages[0])
        self.assertNotIn("BEARISH", self.messages[0])
        self.assertNotIn("하락", self.messages[0])
        self.assertEqual(
            self.config["_STARTUP_DIRECTION_NOTICE_PENDING"], set()
        )

    def test_valid_saved_direction_is_not_reported_as_current_without_live_soxx_data(self):
        self.state["markets"]["USA"] = {
            "last_confirmed_direction": "BULLISH",
            "last_confirmed_status": "READY",
            "last_confirmed_score": 18.5,
            "last_confirmed_confidence": 72.0,
            "last_confirmed_at": "2026-12-09T16:23:00+09:00",
            "last_confirmed_direction_source": "SOXX_STRUCTURE",
            "last_confirmed_sample_count": 2,
            "last_confirmed_sample_bucket": 101,
        }
        result = {
            "evaluated": False,
            "duplicate_bar": True,
            "status": "DATA_WAIT",
            "direction": "WAIT",
        }
        self.assertTrue(self.startup_notice("USA", result, self.now))
        message = self.messages[0]
        # The prior SOXX-confirmed direction is restored as historical status,
        # never as a new live direction or order instruction.
        self.assertIn("이전 마지막 확정 방향: BULLISH (상승)", message)
        self.assertIn("이전 마지막 SOXX 구조: HH/HL 상승 구조", message)
        self.assertIn(
            "피벗 가격: 이전 버전에서 상세 피벗은 저장되지 않았습니다.",
            message,
        )
        self.assertNotIn("현재 방향: BULLISH", message)
        self.assertIn("신규 매매 신호나 주문 지시가 아닙니다.", message)
        self.assertEqual(
            self.config["_STARTUP_DIRECTION_NOTICE_PENDING"], set()
        )

    def test_legacy_startup_recovers_last_full_status_from_server_log(self):
        earlier = (
            "🟢 [USA] [DIRECTION] [DECISION ENGINE] [SOXX STRUCTURE] 최종 방향: BULLISH 🟢\\n"
            "• 구조 판정: READY | 평가 시각: 2026-12-10 14:00:00 KST\\n"
            "• 최종 방향: BULLISH (SOXX HH/HL)"
        )
        latest = (
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] [SOXX STRUCTURE] 최종 방향: BEARISH 🔴\\n"
            "• 구조 판정: READY | 평가 시각: 2026-12-10 14:10:00 KST\\n"
            "• 최종 방향: BEARISH (SOXX LH/LL)\\n"
            "• 추세 품질 진단: SOXX trend_ready=Y"
        )
        with tempfile.TemporaryDirectory() as folder:
            log_path = Path(folder) / "server.log"
            log_path.write_text(
                "[2026-12-10 14:00:01] previous status\\n"
                + earlier
                + "\\n[2026-12-10 14:10:01] latest status\\n"
                + latest
                + "\\n[2026-12-10 14:11:00] process stopping\\n",
                encoding="utf-8",
            )
            self.namespace["LOG_ACTIVE_FILE"] = str(log_path)
            self.namespace["LOG_DIR"] = folder
            self.namespace["_market_regime_read_last_usa_status_message_from_log"] = (
                self.installed["_market_regime_read_last_usa_status_message_from_log"]
            )
            self.state["markets"]["USA"] = {
                "last_swing_structure_notice_direction": "BULLISH",
                "last_swing_structure_notice_key": "HH_HL:old",
            }

            result = {
                "evaluated": False,
                "duplicate_bar": True,
                "status": "DATA_WAIT",
                "direction": "WAIT",
            }
            self.assertTrue(self.startup_notice("USA", result, self.now))

        self.assertEqual(len(self.messages), 1)
        message = self.messages[0]
        self.assertIn("[STARTUP DIRECTION] 이전 최종 상태 복원", message)
        self.assertIn("원본 평가 시각: 2026-12-10T14:10:00+09:00 KST", message)
        self.assertIn("• 최종 방향: BEARISH (SOXX LH/LL)", message)
        self.assertIn("• 추세 품질 진단: SOXX trend_ready=Y", message)
        self.assertNotIn("BULLISH (상승)", message)
        self.assertIn("USA", self.state["last_status_messages"])
        self.assertFalse(self.config["_STARTUP_DIRECTION_NOTICE_PENDING"])

    def test_full_last_usa_status_message_is_restored_before_compact_structure_snapshot(self):
        self.state["last_status_messages"] = {
            "USA": {
                "message": (
                    "🟢 [USA] [DIRECTION] [DECISION ENGINE] [SOXX STRUCTURE] 최종 방향: BULLISH 🟢\n"
                    "• 구조 판정: READY | 세션: REGULAR | 평가 시각: 2026-12-10 15:55:00 KST\n"
                    "• 6개 ETF 통합 점수(참고용): +28.50/100\n"
                    "• 추세 품질 진단: SOXX trend_ready=Y\n"
                    "• 최종 방향: BULLISH (SOXX HH/HL)\n"
                    "• 실제 주문: /auto ON 및 독립적인 주문·리스크 조건 통과 시에만 허용"
                ),
                "created_at": "2026-12-10T15:55:00+09:00",
                "direction": "BULLISH",
                "status": "READY",
                "source_key": "SOXX:1796885700",
                "direction_source": "SOXX_STRUCTURE",
            }
        }
        # A compact pivot snapshot also exists; the complete previous message wins.
        self.state["markets"]["USA"] = {
            "last_swing_structure_snapshot": {
                "direction": "BEARISH",
                "pattern": "LH_LL",
                "high": {"label": "LH", "index": 20, "timestamp": 1796885500, "price": 47.0},
                "low": {"label": "LL", "index": 21, "timestamp": 1796885560, "price": 46.5},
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
        message = self.messages[0]
        self.assertIn("[STARTUP DIRECTION] 이전 최종 상태 복원", message)
        self.assertIn("원본 평가 시각: 2026-12-10T15:55:00+09:00 KST", message)
        self.assertIn("• 6개 ETF 통합 점수(참고용): +28.50/100", message)
        self.assertIn("• 추세 품질 진단: SOXX trend_ready=Y", message)
        self.assertIn("• 최종 방향: BULLISH (SOXX HH/HL)", message)
        self.assertIn("저장된 이전 평가 메시지 복원입니다.", message)
        self.assertNotIn("이전 마지막 확정 방향: BEARISH", message)
        self.assertNotIn("[STARTUP STRUCTURE]", message)
        self.assertFalse(self.config["_STARTUP_DIRECTION_NOTICE_PENDING"])

    def test_saved_soxx_structure_snapshot_is_restored_first_on_restart(self):
        self.state["markets"]["USA"] = {
            "session_date": "2026-12-10",
            "last_swing_structure_notice_direction": "BULLISH",
            "last_swing_structure_notice_key": "HH_HL:21:1796877900:47.25:19:1796877780:45.10",
            "last_swing_structure_snapshot": {
                "version": 1,
                "direction": "BULLISH",
                "pattern": "HH_HL",
                "high": {
                    "label": "HH",
                    "index": 21,
                    "timestamp": 1796877900,
                    "price": 47.25,
                },
                "low": {
                    "label": "HL",
                    "index": 19,
                    "timestamp": 1796877780,
                    "price": 45.10,
                },
                "structure_key": "HH_HL:21:1796877900:47.25:19:1796877780:45.10",
                "confirmed_at": "2026-12-10T13:45:00+09:00",
            },
        }
        self.namespace["_market_regime_usa_soxl_reference_quote"] = (
            lambda: {"symbol": "SOXL", "price": 45.67}
        )
        self.namespace["_market_regime_usa_soxl_quote_text"] = (
            lambda _quote: "$45.67 | 전일 대비 +2.51%"
        )
        result = {
            "evaluated": False,
            "duplicate_bar": True,
            "status": "DATA_WAIT",
            "direction": "WAIT",
        }

        self.assertTrue(self.startup_notice("USA", result, self.now))
        self.assertEqual(len(self.messages), 1)
        message = self.messages[0]
        self.assertIn("재시작 후 마지막 구조 상태 복원", message)
        self.assertIn("이전 마지막 확정 방향: BULLISH (상승)", message)
        self.assertIn("이전 마지막 SOXX 구조: HH/HL 상승 구조", message)
        self.assertIn("HH #21 $47.2500", message)
        self.assertIn("HL #19 $45.1000", message)
        self.assertIn("마지막 구조 확정 시각: 2026-12-10T13:45:00+09:00 KST", message)
        self.assertIn("SOXL 현재가: $45.67 | 전일 대비 +2.51%", message)
        self.assertIn("과거 구조의 매매 방향: SOXL 매수(BUY) / SOXS 보유 시 매도(SELL)", message)
        self.assertIn("신규 매매 신호나 주문 지시가 아닙니다.", message)
        self.assertNotIn("현재 방향: BULLISH", message)
        self.assertFalse(self.config["_STARTUP_DIRECTION_NOTICE_PENDING"])

    def test_legacy_saved_structure_direction_is_restored_without_score_direction(self):
        self.state["markets"]["USA"] = {
            "last_confirmed_direction": "BULLISH",
            "last_confirmed_direction_source": "SOXX_STRUCTURE",
            "last_confirmed_confidence": 90.0,
            "last_swing_structure_notice_direction": "BEARISH",
            "last_swing_structure_notice_key": "LH_LL:22:1796877900:44.0:20:1796877780:40.0",
        }
        result = {
            "evaluated": False,
            "duplicate_bar": True,
            "status": "DATA_WAIT",
            "direction": "WAIT",
        }

        self.assertTrue(self.startup_notice("USA", result, self.now))
        message = self.messages[0]
        self.assertIn("이전 마지막 확정 방향: BEARISH (하락)", message)
        self.assertIn("이전 마지막 SOXX 구조: LH/LL 하락 구조", message)
        self.assertIn("피벗 가격: 이전 버전에서 상세 피벗은 저장되지 않았습니다.", message)
        self.assertIn("과거 구조의 매매 방향: SOXS 매수(BUY) / SOXL 보유 시 매도(SELL)", message)
        self.assertNotIn("BULLISH", message)
        self.assertFalse(self.config["_STARTUP_DIRECTION_NOTICE_PENDING"])

    def test_live_soxx_bullish_is_sent_even_if_saved_and_reference_are_bearish(self):
        self.state["markets"]["USA"] = {
            "last_confirmed_direction": "BEARISH",
            "last_confirmed_status": "READY",
            "last_confirmed_score": -13.95,
            "last_confirmed_confidence": 77.0,
            "last_confirmed_at": "2026-12-09T17:12:00+09:00",
            "last_confirmed_direction_source": "SOXX_STRUCTURE",
            "last_confirmed_sample_count": 2,
            "last_confirmed_sample_bucket": 101,
        }
        result = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BULLISH",
            "direction_source": "SOXX_STRUCTURE",
            "composite_reference": {"score": -13.95, "confidence": 45.0},
            "usa_direction_confirmation_count": 1,
            "usa_direction_confirmed": False,
            "data_key": "SOXX-live-BULLISH-1",
        }

        self.assertTrue(self.startup_notice("USA", result, self.now))
        self.assertEqual(len(self.messages), 1)
        self.assertIn("BULLISH (상승)", self.messages[0])
        self.assertIn("현재 방향: BULLISH (상승)", self.messages[0])
        self.assertNotIn("BEARISH", self.messages[0])
        self.assertNotIn("저장된 마지막 확정 방향", self.messages[0])
        self.assertIn("6개 ETF 참고 점수: -13.95/100", self.messages[0])
        self.assertIn("BOS", self.messages[0])
        self.assertFalse(self.config["_STARTUP_DIRECTION_NOTICE_PENDING"])


if __name__ == "__main__":
    unittest.main()
