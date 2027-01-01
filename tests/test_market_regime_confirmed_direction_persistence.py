"""Official strategy plug-in direction persistence and restart WAIT."""
import re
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


PATTERN_ID = "STRATEGY_PLUGIN_V1"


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
            "log_to_sheet_col": lambda *_args, **kwargs: (
                kwargs.get("on_complete", lambda *_a, **_k: None)(True) or True
            ),
            "COL_SUMM": 14,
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

    def usa_result(self, direction="BEARISH", source=PATTERN_ID):
        pattern_valid = source == PATTERN_ID and direction in {"BULLISH", "BEARISH"}
        return {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY" if pattern_valid else "DATA_WAIT",
            "direction": direction,
            "final_trade_signal": direction if pattern_valid else "WAIT",
            "direction_source": source,
            "direction_algorithm": "USA_BOS_3M_ONLY_V1",
            "pattern_valid": pattern_valid,
            "pattern_state": "DOWN" if direction == "BEARISH" else "UP" if direction == "BULLISH" else "WAIT",
            "pattern_detect_v1": {
                "valid": pattern_valid,
                "direction": direction if pattern_valid else "WAIT",
                "state": "DOWN" if direction == "BEARISH" else "UP" if direction == "BULLISH" else "WAIT",
                "selected_pattern": "TEST_PATTERN",
                "reason": "confirmed SOXL pattern" if pattern_valid else "SOXL pattern confirmation pending",
            },
            "score": -100.0 if direction == "BEARISH" else 100.0,
            "confidence": 100.0 if pattern_valid else 0.0,
            "data_key": "USA:1800000000",
            "market_regime_abcd": {"strategy_switch_confirm_bars": 2, "latest_5m_timestamp": 1800000000},
        }

    def test_status_message_displays_the_same_score_direction_and_target(self):
        builder = self.installed["_market_regime_status_message"]
        for direction, status, expected in (
            ("BULLISH", "READY", "공식 방향: 🟢 BULLISH"),
            ("BEARISH", "READY", "공식 방향: 🔴 BEARISH"),
            ("WAIT", "WAIT", "공식 방향: 🟡WAIT"),
        ):
            with self.subTest(direction=direction):
                result = {
                    "market": "USA",
                    "direction": direction,
                    "market_direction": direction,
                    "final_trade_signal": direction,
                    "direction_source": PATTERN_ID,
                    "pattern_valid": status == "READY" and direction in {"BULLISH", "BEARISH"},
                    "pattern_state": "DOWN" if direction == "BEARISH" else "UP" if direction == "BULLISH" else "WAIT",
                    "pattern_detect_v1": {
                        "valid": status == "READY" and direction in {"BULLISH", "BEARISH"},
                        "direction": direction if status == "READY" else "WAIT",
                        "state": "DOWN" if direction == "BEARISH" else "UP" if direction == "BULLISH" else "WAIT",
                        "selected_pattern": "TEST_PATTERN",
                        "reason": "pattern status test",
                    },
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
                self.assertIn(expected, message)
                if direction == "BULLISH":
                    self.assertIn("SOXL BUY", message)
                elif direction == "BEARISH":
                    self.assertIn("SOXS BUY", message)
                self.assertNotIn("VERTEX", message)
                self.assertNotIn("MARKET REGIME ABCD", message)

    def test_usa_strategy_display_fields_use_completed_5m_price_trend_and_wait_state(self):
        builder = self.installed["_market_regime_usa_strategy_display_fields"]
        fields = builder(
            {
                "status": "READY",
                "direction": "WAIT",
                "candidate_direction": "WAIT",
                "selected_pattern": "PIVOT_BREAKOUT_V2",
                "reason": "구조 확인 대기",
                "diagnostics": {
                    "trend": "BEARISH",
                    "trend_data": {
                        "close": 42.74,
                        "sma5": 42.76406,
                        "sma20": 42.889515,
                    },
                },
            },
            [{"timestamp": 1800000000, "close": 42.70}],
        )
        self.assertEqual(fields["current_price"], 42.74)
        self.assertEqual(fields["trend_bias"], "BEARISH")
        self.assertEqual(fields["coordinator_status"], "WAIT_FOR_CONFIRMATION")

    def test_usa_strategy_display_fields_fallback_to_completed_5m_close(self):
        builder = self.installed["_market_regime_usa_strategy_display_fields"]
        fields = builder(
            {
                "status": "READY",
                "direction": "WAIT",
                "selected_pattern": "USA_BOS_3M_ONLY_V1",
                "diagnostics": {"trend_direction": "WAIT"},
            },
            [
                {"timestamp": 1800000000, "close": 42.70},
                {"timestamp": 1800000300, "close": 42.74},
            ],
        )
        self.assertEqual(fields["current_price"], 42.74)
        self.assertEqual(fields["trend_bias"], "WAIT")
        self.assertEqual(fields["coordinator_status"], "WAIT_FOR_CONFIRMATION")

    def test_usa_strategy_display_fields_distinguish_unregistered_and_error_states(self):
        builder = self.installed["_market_regime_usa_strategy_display_fields"]
        missing = builder(
            {
                "status": "WAIT",
                "direction": "WAIT",
                "selected_pattern": "NO_STRATEGY_REGISTERED",
                "reason": "NO_STRATEGY_REGISTERED",
            },
            [],
        )
        failed = builder(
            {
                "status": "ERROR",
                "direction": "WAIT",
                "selected_pattern": "NO_STRATEGY_REGISTERED",
                "reason": "STRATEGY_EVALUATION_ERROR:ValueError",
            },
            [],
        )
        self.assertEqual(missing["coordinator_status"], "NO_STRATEGY_REGISTERED")
        self.assertEqual(failed["coordinator_status"], "STRATEGY_ERROR")

    def test_usa_wait_status_message_is_compact_and_shows_ema_bos_without_etf_summary(self):
        builder = self.installed["_market_regime_status_message"]
        result = {
            "direction": "WAIT",
            "final_trade_signal": "WAIT",
            "direction_algorithm": "USA_BOS_3M_ONLY_V1",
            "direction_source": "STRATEGY_PLUGIN_V1",
            "status": "WAIT",
            "reason": "구조 확인 대기",
            "common_pattern_engine": {
                "symbol": "SOXL",
                "current_price": 42.74,
                "trend_bias": "BEARISH",
                "selected_pattern": "USA_BOS_3M_ONLY_V1",
                "candidate_direction": "WAIT",
                "coordinator_status": "WAIT_FOR_CONFIRMATION",
                "patterns": [],
                "diagnostics": {
                    "trend_direction": "BEARISH",
                    "trend_candidate_direction": "BULLISH",
                    "trend_fast_ema": 42.70,
                    "trend_slow_ema": 42.80,
                    "trend_ema_spread_pct": -0.23,
                    "trend_slow_ema_slope_pct": -0.08,
                    "trend_confirmation_bars": 1,
                    "completed_3m_bars": 40,
                    "etf_reference_score": 12.50,
                    "etf_reference_score_delta": 0.0,
                    "etf_reference_score_direction": "BULLISH",
                    "etf_reference_change_direction": "BEARISH",
                    "etf_reference_direction": "BULLISH",
                    "bos_confirmation_direction": "WAIT",
                    "etf_reference_reason": "ETF 유니버스 참고 방향=BULLISH",
                },
            },
        }
        message = builder("USA", result, now_kst=self.now)
        self.assertIn("공식 방향: 🟡WAIT", message)
        self.assertIn("📊 EMA = 🔴 BEARISH", message)
        self.assertNotIn("\nEMA = ", message)
        self.assertLess(message.index("\nBOS = "), message.index("\n매매 = "))
        self.assertLess(message.index("\n사유 = "), message.index("\n\n📊 EMA = "))
        self.assertNotIn("\nETF = ", message)
        self.assertIn("BOS = 🟡WAIT", message)
        self.assertIn("매매 = 🟡WAIT | SOXL 42.74", message)
        self.assertIn("사유 = BOS 구조 돌파 신호 대기", message)
        self.assertNotIn("EMA 방향 제안 진단", message)
        self.assertNotIn("ETF 유니버스 방향 확인:", message)
        self.assertNotIn("일반 방향 기준:", message)
        self.assertNotIn("EMA 방향 조건:", message)
        self.assertNotIn("WAIT_FOR_CONFIRMATION", message)

        waiting_result = dict(result)
        waiting_common = dict(result["common_pattern_engine"])
        waiting_diagnostics = dict(waiting_common["diagnostics"])
        waiting_diagnostics["etf_reference_direction"] = "WAIT"
        waiting_diagnostics["bos_confirmation_direction"] = "WAIT"
        waiting_common["diagnostics"] = waiting_diagnostics
        waiting_result["common_pattern_engine"] = waiting_common
        waiting_message = builder("USA", waiting_result, now_kst=self.now)
        self.assertNotIn("\nETF = ", waiting_message)
        self.assertIn("BOS = 🟡WAIT", waiting_message)
        self.assertIn("사유 = BOS 구조 돌파 신호 대기", waiting_message)

    def test_plugin_confirmed_direction_persists_with_one_confirmed_sample(self):
        result = self.usa_result("BEARISH")
        self.assertTrue(self.record("USA", result, self.now))
        saved = self.state["markets"]["USA"]
        self.assertEqual(saved["last_confirmed_direction"], "BEARISH")
        self.assertEqual(saved["last_confirmed_direction_source"], PATTERN_ID)
        self.assertEqual(saved["last_confirmed_source_key"], "USA:1800000000")
        self.assertEqual(saved["last_confirmed_sample_count"], 1)
        self.assertIsNone(saved["last_confirmed_sample_bucket"])
        self.assertEqual(
            saved["strategy_plugin_state"]["last_signal_pattern"],
            "USA_BOS_3M_ONLY_V1",
        )
        self.assertTrue(result["usa_direction_confirmed"])
        self.assertEqual(result["usa_direction_confirmation_count"], 1)

    def test_kor_bos_direction_persists_with_explicit_market_algorithm(self):
        result = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BULLISH",
            "final_trade_signal": "BULLISH",
            "direction_source": PATTERN_ID,
            "direction_algorithm": "KOR_BOS_3M_ONLY_V1",
            "score": None,
            "confidence": 100.0,
            "data_key": "KOR:KOR_BOS_3M_ONLY_V1:3m:1800000000:BULLISH",
            "latest_1m_timestamp": 1800000000,
        }
        self.assertTrue(self.record("KOR", result, self.now))
        saved = self.state["markets"]["KOR"]
        self.assertEqual(saved["last_confirmed_direction"], "BULLISH")
        self.assertEqual(saved["last_confirmed_direction_algorithm"], "KOR_BOS_3M_ONLY_V1")
        self.assertEqual(
            saved["strategy_plugin_state"]["last_signal_pattern"],
            "KOR_BOS_3M_ONLY_V1",
        )

    def test_kor_legacy_vertex_direction_is_not_restored_as_bos(self):
        self.namespace["_market_regime_mode_selected"] = lambda mode: mode in {"KOR", "USA"}
        self.namespace["LIVE_CONFIG"]["_STARTUP_DIRECTION_NOTICE_PENDING"].add("KOR")
        self.state["markets"]["KOR"] = {
            "last_confirmed_direction": "BEARISH",
            "last_confirmed_direction_source": "VERTEX_DETECTION_V3",
            "last_confirmed_status": "READY",
            "strategy_plugin_state": {
                "last_accepted_direction": "BEARISH",
                "last_signal_pattern": "VERTEX_DETECTION_V3",
            },
            "kor_vertex_v3_migration_complete": True,
        }
        self.assertTrue(self.startup_notice("KOR", None, self.now))
        self.assertIn("공식 방향 재계산 대기", self.messages[0])
        self.assertIn("공식 엔진 출처: KOR_BOS_3M_ONLY_V1", self.messages[0])
        self.assertIn("저장 상태: NOT_RESTORED", self.messages[0])

    def test_only_strategy_plugin_can_persist_as_official_direction(self):
        pattern = self.usa_result("BULLISH", source=PATTERN_ID)
        self.assertTrue(self.record("USA", pattern, self.now))
        self.assertEqual(
            self.state["markets"]["USA"]["last_confirmed_direction_source"],
            PATTERN_ID,
        )
        self.state["markets"]["USA"].clear()
        for source in ("USA_ETF_SCORE_V1", "VERTEX_DETECTION_V3", "STEADY_TREND_REVERSAL_V1", "MARKET_REGIME_DETECTOR_V1", "SOXX_STRUCTURE", ""):
            with self.subTest(source=source):
                result = self.usa_result("BULLISH", source=source)
                self.assertFalse(self.record("USA", result, self.now))
        self.assertNotIn("last_confirmed_direction", self.state["markets"]["USA"])

    def test_startup_restores_only_canonical_bos_strategy_identity(self):
        self.state["markets"]["USA"] = {
            "last_confirmed_direction": "BEARISH",
            "last_confirmed_direction_source": PATTERN_ID,
            "last_confirmed_status": "READY",
            "strategy_plugin_state": {
                "last_accepted_direction": "BEARISH",
                "last_signal_pattern": "USA_BOS_3M_ONLY_V1",
            },
        }

        self.assertTrue(self.startup_notice("USA", None, self.now))
        self.assertIn("마지막 공식 방향 복원", self.messages[0])
        self.assertIn("직전 상태: 🔴BEARISH", self.messages[0])
        self.assertIn("공식 엔진 출처: USA_BOS_3M_ONLY_V1", self.messages[0])
        self.assertIn("최종 매매신호: 🟡WAIT", self.messages[0])

    def test_startup_rejects_legacy_ema_primary_strategy_identity(self):
        self.state["markets"]["USA"] = {
            "last_confirmed_direction": "BEARISH",
            "last_confirmed_direction_source": PATTERN_ID,
            "last_confirmed_status": "READY",
            "strategy_plugin_state": {
                "last_accepted_direction": "BEARISH",
                "last_signal_pattern": "USA_EMA12_EMA26_3M_PRIMARY_V1",
            },
        }

        self.assertTrue(self.startup_notice("USA", None, self.now))
        self.assertIn("공식 방향 재계산 대기", self.messages[0])
        self.assertIn("직전 상태: 🟡WAIT", self.messages[0])
        self.assertIn("마지막 확정 방향: 저장된 공식 방향 없음", self.messages[0])
        self.assertIn("공식 엔진 출처: USA_BOS_3M_ONLY_V1", self.messages[0])
        self.assertIn("저장 상태: NOT_RESTORED", self.messages[0])
        self.assertNotIn("EMA12_EMA26_3M_PRIMARY_V1", self.messages[0])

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
        self.assertNotIn("last_vertex_entry_direction", rolled)
        self.assertNotIn("usa_vertex_coordinator_state", rolled)
        self.assertNotIn("last_vertex_entry_alert_direction", rolled)

    def test_startup_telegram_and_sheet_delivery_retry_independently(self):
        delivery = {"telegram_ok": False, "sheet_ok": True}
        telegram_attempts = []
        sheet_attempts = []

        def send_telegram(message, **_kwargs):
            telegram_attempts.append(message)
            return delivery["telegram_ok"]

        def write_sheet(*_args, **kwargs):
            sheet_attempts.append(True)
            callback = kwargs.get("on_complete")
            if callable(callback):
                callback(delivery["sheet_ok"])
            return True

        self.namespace["send_telegram_message"] = send_telegram
        self.namespace["log_to_sheet_col"] = write_sheet
        self.state["markets"]["USA"] = {
            "last_confirmed_direction": "BEARISH",
            "last_confirmed_direction_source": PATTERN_ID,
            "last_confirmed_status": "READY",
        }

        # Telegram failure must not block the independent TRADING sheet write.
        self.assertFalse(self.startup_notice("USA", None, self.now))
        self.assertEqual(len(telegram_attempts), 1)
        self.assertEqual(len(sheet_attempts), 1)
        self.assertNotIn("USA", self.namespace["LIVE_CONFIG"]["_STARTUP_DIRECTION_TELEGRAM_SENT"])
        self.assertIn("USA", self.namespace["LIVE_CONFIG"]["_STARTUP_DIRECTION_SHEET_SENT"])
        self.assertIn("USA", self.namespace["LIVE_CONFIG"]["_STARTUP_DIRECTION_NOTICE_PENDING"])

        # Retry only Telegram; the already-completed sheet write must not duplicate.
        delivery["telegram_ok"] = True
        self.assertTrue(self.startup_notice("USA", None, self.now))
        self.assertEqual(len(telegram_attempts), 2)
        self.assertEqual(len(sheet_attempts), 1)
        self.assertIn("USA", self.namespace["LIVE_CONFIG"]["_STARTUP_DIRECTION_TELEGRAM_SENT"])
        self.assertEqual(self.namespace["LIVE_CONFIG"]["_STARTUP_DIRECTION_NOTICE_PENDING"], set())
        self.assertTrue(any("재시작 방향 안내 전송 완료" in item for item in self.logs))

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
        self.assertIn("USA_BOS_3M_ONLY_V1", self.messages[0])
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
        self.assertIn("공식 방향 재계산 대기", self.messages[0])
        self.assertIn("USA_BOS_3M_ONLY_V1", self.messages[0])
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
        self.assertIn("USA_BOS_3M_ONLY_V1", self.messages[0])
        self.assertIn("최종 매매신호: 🟡WAIT", self.messages[0])
        self.assertNotIn("현재 방향: BULLISH", self.messages[0])
        self.assertNotIn("STR legacy result", self.messages[0])




    def test_flat_etf_delta_does_not_create_ema_only_bypass(self):
        confirmation_snapshot = self.installed[
            "_market_regime_usa_etf_confirmation_snapshot"
        ]
        weights = {
            "SOXX": 40.0, "VIXY": 25.0, "QQQ": 20.0,
            "USO": 5.0, "IEF": 5.0, "UUP": 5.0,
        }
        result = {"usa_etf_reference_details": {
            "status": "READY",
            "direction": "NEUTRAL",
            "confidence": 40.0,
            "component_scores": {key: 0.0 for key in weights},
            "factor_weights": weights,
        }}
        confirmation_snapshot(result, "202612230700")
        flat = confirmation_snapshot(result, "202612230703")

        self.assertEqual(flat["delta"], 0.0)
        self.assertEqual(flat["change_direction"], "FLAT")
        self.assertEqual(flat["direction"], "WAIT")
        self.assertFalse(flat["bypass"])

    def test_usa_etf_direction_is_ready_without_waiting_for_score_delta(self):
        confirmation_snapshot = self.installed[
            "_market_regime_usa_etf_confirmation_snapshot"
        ]
        weights = {
            "SOXX": 40.0, "VIXY": 25.0, "QQQ": 20.0,
            "USO": 5.0, "IEF": 5.0, "UUP": 5.0,
        }

        def make_result(score):
            return {"usa_etf_reference_details": {
                "status": "READY",
                "direction": "BULLISH" if score >= 10 else "BEARISH",
                "confidence": 80.0,
                "component_scores": {key: score for key in weights},
                "factor_weights": weights,
            }}

        first = confirmation_snapshot(make_result(15.0), "202612230800")
        self.assertEqual(first["score_direction"], "BULLISH")
        self.assertEqual(first["change_direction"], "WAIT")
        self.assertEqual(first["direction"], "BULLISH")

        second = confirmation_snapshot(make_result(16.0), "202612230803")
        self.assertEqual(second["recent_deltas"], [1.0])
        self.assertEqual(second["change_direction"], "BULLISH")
        self.assertEqual(second["direction"], "BULLISH")

        third = confirmation_snapshot(make_result(17.0), "202612230806")
        self.assertEqual(third["recent_deltas"], [1.0, 1.0])
        self.assertEqual(third["change_direction"], "BULLISH")
        self.assertEqual(third["direction"], "BULLISH")

        fourth = confirmation_snapshot(make_result(16.5), "202612230809")
        self.assertEqual(fourth["recent_deltas"], [1.0, 1.0, -0.5])
        self.assertEqual(fourth["change_direction"], "BEARISH")
        self.assertEqual(fourth["direction"], "BULLISH")

    def test_usa_direction_message_shows_per_etf_three_minute_price_delta(self):
        scores = {
            "SOXX": -58.6, "VIXY": 0.9, "QQQ": -17.1,
            "USO": -61.1, "IEF": -0.0, "UUP": 0.8,
        }
        weights = {
            "SOXX": 40.0, "VIXY": 25.0, "QQQ": 20.0,
            "USO": 5.0, "IEF": 5.0, "UUP": 5.0,
        }
        base_prices = {
            "SOXX": 100.0, "VIXY": 10.0, "QQQ": 400.0,
            "USO": 80.0, "IEF": 90.0, "UUP": 30.0,
        }
        factor_rows = {
            key: {
                "last_value": price,
                "previous_close": price * 1.02,
                "age_sec": 5.0,
                "freshness_ok": True,
            }
            for key, price in base_prices.items()
        }
        reference = {
            "status": "READY",
            "confidence": 80.0,
            "component_scores": scores,
            "factor_weights": weights,
            "factor_rows": factor_rows,
        }
        result = {
            "direction": "WAIT",
            "final_trade_signal": "WAIT",
            "direction_algorithm": "USA_BOS_3M_ONLY_V1",
            "direction_source": "STRATEGY_PLUGIN_V1",
            "status": "WAIT",
            "usa_etf_reference_details": reference,
            "common_pattern_engine": {
                "symbol": "SOXL",
                "current_price": 42.74,
                "selected_pattern": "USA_BOS_3M_ONLY_V1",
                "candidate_direction": "WAIT",
                "coordinator_status": "WAIT",
                "patterns": [],
                "diagnostics": {
                    "trend_direction": "WAIT",
                    "bos_confirmation_direction": "WAIT",
                },
            },
        }
        message_builder = self.installed["_market_regime_status_message"]

        baseline_message = message_builder("USA", result, now_kst=self.now)
        self.assertIn("⚪ 직전대비=N/A", baseline_message)

        current_prices = {
            "SOXX": 99.75, "VIXY": 10.02, "QQQ": 399.60,
            "USO": 80.40, "IEF": 89.91, "UUP": 30.03,
        }
        reference["factor_rows"] = {
            key: {
                **factor_rows[key],
                "last_value": price,
            }
            for key, price in current_prices.items()
        }
        next_sample_time = self.now.replace(minute=53)
        message = message_builder("USA", result, now_kst=next_sample_time)
        self.assertIn("반도체(SOXX)=USD 99.75", message)
        self.assertIn("🔴 직전대비=-0.25%", message)
        self.assertIn("🟢 직전대비=+0.20%", message)
        self.assertIn("전일대비=", message)
        self.assertNotIn("점수=", message)
        self.assertNotIn("ETF 6종 참고 가중 합산점수:", message)

        # A second call during the same three-minute bucket cannot replace
        # the first recorded sample or change the comparison being displayed.
        reference["factor_rows"]["SOXX"]["last_value"] = 99.50
        repeated_message = message_builder("USA", result, now_kst=next_sample_time)
        self.assertIn("반도체(SOXX)=USD 99.50", repeated_message)
        self.assertIn("🔴 직전대비=-0.50%", repeated_message)

        stale = self.installed["_market_regime_usa_etf_price_change_snapshot"](
            {"SOXX": {
                "last_value": 99.40,
                "age_sec": 601.0,
                "freshness_ok": False,
            }},
            "202612101754",
        )
        self.assertNotIn("SOXX", stale)

    def test_usa_etf_reference_weighted_score_delta_and_three_minute_persistence(self):
        scores = {
            "SOXX": -58.6, "VIXY": 0.9, "QQQ": -17.1,
            "USO": -61.1, "IEF": -0.0, "UUP": 0.8,
        }
        weights = {
            "SOXX": 40.0, "VIXY": 25.0, "QQQ": 20.0,
            "USO": 5.0, "IEF": 5.0, "UUP": 5.0,
        }
        result = {"usa_etf_reference_details": {
            "component_scores": scores, "factor_weights": weights,
        }}
        calculate = self.installed["_market_regime_usa_etf_weighted_score"]
        format_line = self.installed["_market_regime_usa_etf_weighted_score_line"]
        trend_line = self.installed["_market_regime_usa_etf_weighted_score_trend_line"]

        self.assertEqual(calculate(result), -29.65)
        self.assertIn("🟡 직전 대비: 비교 기준 저장", format_line(-29.65, None))
        self.assertIn("🟢 상승", format_line(-25.65, -29.65))
        self.assertIn("🔴 하락", format_line(-30.0, -25.65))
        self.assertIn("🟡 보합", format_line(-25.65, -25.65))

        baseline = trend_line(result, "202612222120")
        self.assertIn("🟡 직전 대비: 비교 기준 저장", baseline)
        self.assertEqual(
            self.state["usa_etf_universe_weighted_score"]["score"], -29.65
        )

        rising_result = {"usa_etf_reference_details": {
            "component_scores": {**scores, "SOXX": -48.6},
            "factor_weights": weights,
        }}
        rising = trend_line(rising_result, "202612222123")
        self.assertIn("+4.00점 🟢 상승", rising)
        self.assertEqual(
            self.state["usa_etf_universe_weighted_score"]["previous_score"], -29.65
        )

        # Replaying a sample in the same three-minute bucket keeps its original
        # comparison rather than comparing the repeated sample with itself.
        repeated = trend_line(
            {"usa_etf_reference_details": {
                "component_scores": {**scores, "SOXX": -10.0},
                "factor_weights": weights,
            }},
            "202612222123",
        )
        self.assertEqual(repeated, rising)

        falling = trend_line(result, "202612222126")
        self.assertIn("-4.00점 🔴 하락", falling)
        flat = trend_line(result, "202612222129")
        self.assertIn("+0.00점 🟡 보합", flat)

        prior_record = dict(self.state["usa_etf_universe_weighted_score"])
        invalid = {"usa_etf_reference_details": {
            "component_scores": {key: None for key in scores},
            "factor_weights": weights,
        }}
        waiting = trend_line(invalid, "202612222132")
        self.assertIn("점수 계산 대기", waiting)
        self.assertEqual(self.state["usa_etf_universe_weighted_score"], prior_record)


if __name__ == "__main__":
    unittest.main()

