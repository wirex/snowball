"""Official KOR/USA direction persistence and restart display restoration."""
import unittest
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo

from market_regime_runtime import install_market_regime_runtime


def safe_float(value, default=None):
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


SCORE_ID = "USA_ETF_SCORE_V1"


class UsaScoreDirectionPersistenceTests(unittest.TestCase):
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
        self.sheet_rows = []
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
            "dtime": dtime,
            "COL_SUMM": 14,
            "log_to_sheet_col": self._sheet_writer,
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

    def _sheet_writer(self, column, message, **kwargs):
        self.sheet_rows.append({"column": column, "message": message, **kwargs})
        callback = kwargs.get("on_complete")
        if callable(callback):
            callback(True)
        return True
    def usa_result(self, direction="BEARISH", source=SCORE_ID):
        return {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": direction,
            "direction_source": source,
            "score": -100.0 if direction == "BEARISH" else 100.0,
            "confidence": 100.0,
            "data_key": "USA:1800000000",
            "market_regime_abcd": {"strategy_switch_confirm_bars": 2, "latest_5m_timestamp": 1800000000},
        }

    def test_status_message_displays_the_same_score_direction_and_target(self):
        builder = self.installed["_market_regime_status_message"]
        for direction, status, expected in (
            ("BULLISH", "READY", "최종 방향: BULLISH 🟢"),
            ("BEARISH", "READY", "최종 방향: BEARISH 🔴"),
            ("WAIT", "WAIT", "최종 방향: WAIT ⏳"),
        ):
            with self.subTest(direction=direction):
                result = {
                    "market": "USA",
                    "direction": direction,
                    "market_direction": direction,
                    "final_trade_signal": direction,
                    "direction_source": "USA_ETF_SCORE_V1",
                    "status": status,
                    "confidence": 100.0 if status == "READY" else 0.0,
                    "score": 100.0 if direction == "BULLISH" else -100.0 if direction == "BEARISH" else None,
                    "data_key": "SOXL:1m:1800000000",
                    "composite_reference": {
                        "direction": "NEUTRAL", "status": "DATA_WAIT",
                        "score": None, "confidence": 0.0,
                    },
                    "vertex_detection": {
                        "market_direction": direction,
                        "last_confirmed_direction": direction,
                        "entry_direction": "",
                        "vertex": {
                            "direction": direction,
                            "last_confirmed_direction": direction,
                            "previous_direction": direction,
                            "reason": "완료 1분봉 구조 확인 대기",
                            "minimum_direction_change_pct": 0.15,
                            "min_pivot_reversal_pct": 0.18,
                        },
                        "soxl_completed_1m_count": 50,
                        "soxl_completed_bar_timestamp": 1800000000,
                        "reason": "SOXL Vertex test",
                    },
                }
                message = builder("USA", result, now_kst=self.now)
                self.assertIn("BULLISH 🟢" if direction == "BULLISH" else "BEARISH 🔴" if direction == "BEARISH" else "WAIT", message)
                if direction == "BULLISH":
                    self.assertIn("SOXL BUY", message)
                elif direction == "BEARISH":
                    self.assertIn("SOXS BUY", message)
                self.assertNotIn("VERTEX", message)
                self.assertNotIn("MARKET REGIME ABCD", message)

    def test_score_confirmed_direction_persists_with_one_scored_sample(self):
        result = self.usa_result("BEARISH")
        self.assertTrue(self.record("USA", result, self.now))
        saved = self.state["markets"]["USA"]
        self.assertEqual(saved["last_confirmed_direction"], "BEARISH")
        self.assertEqual(saved["last_confirmed_direction_source"], SCORE_ID)
        self.assertEqual(saved["last_confirmed_source_key"], "USA:1800000000")
        self.assertEqual(saved["last_confirmed_sample_count"], 1)
        self.assertIsNone(saved["last_confirmed_sample_bucket"])
        self.assertEqual(saved["restart_display_direction"], "BEARISH")
        self.assertEqual(saved["restart_display_direction_source"], SCORE_ID)
        self.assertTrue(result["usa_direction_confirmed"])
        self.assertEqual(result["usa_direction_confirmation_count"], 1)

    def test_only_usa_score_can_persist_as_official_direction(self):
        score = self.usa_result("BULLISH", source=SCORE_ID)
        self.assertTrue(self.record("USA", score, self.now))
        self.assertEqual(
            self.state["markets"]["USA"]["last_confirmed_direction_source"],
            SCORE_ID,
        )
        self.state["markets"]["USA"].clear()
        for source in ("VERTEX_DETECTION_V3", "STEADY_TREND_REVERSAL_V1", "MARKET_REGIME_DETECTOR_V1", "SOXX_STRUCTURE", ""):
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

    def test_usa_rollover_preserves_official_score_direction_for_display_but_keeps_live_wait(self):
        self.state["markets"]["USA"] = {
            "session_date": "20261209",
            "last_confirmed_direction": "BULLISH",
            "last_confirmed_status": "PARTIAL",
            "last_confirmed_score": 14.83,
            "last_confirmed_confidence": 65.84,
            "last_confirmed_at": "2026-12-09T17:30:00+09:00",
            "last_confirmed_direction_source": SCORE_ID,
            "last_confirmed_source_key": "USA:confirmed",
        }
        rolled = self.installed["_market_regime_market_state"]("USA", "20261210")
        self.assertEqual(rolled["last_confirmed_direction"], "BULLISH")
        self.assertEqual(rolled["last_confirmed_direction_source"], SCORE_ID)
        self.assertEqual(rolled["restart_display_direction"], "BULLISH")
        self.assertEqual(rolled["last_direction"], "WAIT")

    def test_kor_vertex_process_reset_keeps_display_direction_but_clears_old_pivot_working_sets(self):
        market = {
            "session_date": "20261208",
            "kor_vertex_v3_migration_complete": True,
            "last_direction": "BULLISH",
            "last_result_direction": "BULLISH",
            "kor_vertex_bullish_state": {"old": "pivot"},
            "kor_vertex_bearish_state": {"old": "pivot"},
            "kor_vertex_last_source_key": "old-bar",
        }
        reset = self.installed["_market_regime_kor_vertex_reset_for_process_start"]
        reset(market, process_start_ts=1800000000.0)
        self.assertEqual(market["restart_display_direction"], "BULLISH")
        self.assertEqual(market["restart_display_direction_source"], "VERTEX_DETECTION_V3")
        self.assertEqual(market["last_direction"], "WAIT")
        self.assertNotIn("kor_vertex_bullish_state", market)
        self.assertNotIn("kor_vertex_bearish_state", market)
        self.assertNotIn("kor_vertex_last_source_key", market)

    def test_startup_restores_official_usa_score_to_telegram_and_sheet_but_holds_trade_decision_wait(self):
        self.state["markets"]["USA"] = {
            "last_confirmed_direction": "BULLISH",
            "last_confirmed_status": "PARTIAL",
            "last_confirmed_score": 14.83,
            "last_confirmed_confidence": 65.84,
            "last_confirmed_at": "2026-12-15T08:59:00+09:00",
            "last_confirmed_direction_source": SCORE_ID,
            "last_confirmed_source_key": "USA:08:59",
        }
        self.assertTrue(self.startup_notice("USA", None, self.now))
        message = self.messages[0]
        self.assertIn("마지막 공식 방향 복원", message)
        self.assertIn("복원 표시 방향: 🟢BULLISH", message)
        self.assertIn("마지막 확정 방향: 🟢BULLISH", message)
        self.assertIn("저장 점수: +14.83/100", message)
        self.assertIn("매매 결정: WAIT", message)
        self.assertIn("표시 전용", message)
        self.assertEqual(len(self.sheet_rows), 1)
        self.assertIs(self.sheet_rows[0]["message"], message)
        self.assertEqual(self.sheet_rows[0]["trend_direction"], "BULLISH")
        self.assertNotIn("BUY", message.split("매매 결정:", 1)[1])

    def test_startup_restores_kor_v3_direction_from_migrated_last_direction(self):
        self.namespace["LIVE_CONFIG"]["_STARTUP_DIRECTION_NOTICE_PENDING"] = {"KOR"}
        self.namespace["_market_regime_mode_selected"] = lambda mode: mode == "KOR"
        self.state["markets"]["KOR"] = {
            "session_date": "20261208",
            "kor_vertex_v3_migration_complete": True,
            "last_direction": "BULLISH",
        }
        self.assertTrue(self.startup_notice("KOR", None, self.now))
        self.assertIn("공식 방향 엔진: VERTEX_DETECTION_V3", self.messages[0])
        self.assertIn("복원 표시 방향: 🟢BULLISH", self.messages[0])
        self.assertIn("매매 결정: WAIT", self.messages[0])
        self.assertEqual(self.sheet_rows[-1]["trend_direction"], "BULLISH")
    def test_startup_never_restores_a_saved_str_full_status_message(self):
        saved_message = "STR V1.1 BULLISH saved status"
        self.state["last_status_messages"] = {
            "USA": {
                "message": saved_message,
                "created_at": "2026-12-10T17:40:00+09:00",
                "direction": "BULLISH",
                "status": "READY",
                "direction_source": "STEADY_TREND_REVERSAL_V1",
            }
        }
        self.assertTrue(self.startup_notice("USA", self.usa_result("BULLISH"), self.now))
        self.assertEqual(len(self.messages), 1)
        self.assertIn("USA_ETF_SCORE_V1", self.messages[0])
        self.assertIn("최종 매매신호: 🟡WAIT", self.messages[0])
        self.assertNotIn(saved_message, self.messages[0])

    def test_startup_does_not_restore_a_saved_vertex_direction(self):
        saved_message = "VERTEX_DETECTION_V3 BULLISH saved status"
        self.state["last_status_messages"] = {
            "USA": {
                "message": saved_message,
                "created_at": "2026-12-10T17:40:00+09:00",
                "direction": "BULLISH",
                "status": "READY",
                "direction_source": "VERTEX_DETECTION_V3",
            }
        }
        self.assertTrue(self.startup_notice("USA", self.usa_result("BULLISH"), self.now))
        self.assertIn("재시작 후 공식 방향 재계산 대기", self.messages[0])
        self.assertIn("USA_ETF_SCORE_V1", self.messages[0])
        self.assertIn("최종 매매신호: 🟡WAIT", self.messages[0])
        self.assertNotIn(saved_message, self.messages[0])

    def test_startup_message_ignores_legacy_ready_result_until_fresh_score_evaluation(self):
        result = self.usa_result("BULLISH", source="STEADY_TREND_REVERSAL_V1")
        result["usa_strategy_signal"] = {
            "observed_direction": "BULLISH",
            "entry_direction": "BULLISH",
            "reason": "STR legacy result",
        }
        self.assertTrue(self.startup_notice("USA", result, self.now))
        self.assertEqual(len(self.messages), 1)
        self.assertIn("USA_ETF_SCORE_V1", self.messages[0])
        self.assertIn("최종 매매신호: 🟡WAIT", self.messages[0])
        self.assertNotIn("현재 방향: BULLISH", self.messages[0])
        self.assertNotIn("STR legacy result", self.messages[0])


if __name__ == "__main__":
    unittest.main()
