"""Market Regime ABCD canonical direction persistence and restart WAIT."""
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


ABCD_ID = "MARKET_REGIME_DETECTOR_V1"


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

    def usa_result(self, direction="BEARISH", source=ABCD_ID):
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

    def test_official_status_message_formats_only_confirmed_abcd_entries(self):
        builder = self.installed["_market_regime_status_message"]
        cases = (
            ("A", "BULLISH", "READY", True, "A-🟢 BULLISH"),
            ("B", "BEARISH", "READY", True, "B-🔴 BEARISH"),
            ("D", "WAIT", "WAIT", False, "🟡WAIT"),
            # A directional-looking but unapproved D result must remain WAIT.
            ("D", "BULLISH", "READY", False, "🟡WAIT"),
        )
        for strategy, direction, status, entry_allowed, expected in cases:
            with self.subTest(strategy=strategy, direction=direction):
                result = {
                    "direction": direction,
                    "final_trade_signal": direction,
                    "direction_source": ABCD_ID,
                    "status": status,
                    "market_regime_abcd": {
                        "selected_strategy": strategy,
                        "regime": "TREND" if strategy != "D" else "SIDEWAYS",
                        "entry_allowed": entry_allowed,
                    },
                }
                message = builder(
                    "USA", result, now_kst=self.now,
                    include_quality_diagnostics=False,
                )
                self.assertIn(f"최종 매매신호: {expected}", message)
                self.assertIn(f"공식 방향: {expected}", message)

    def test_abcd_confirmed_direction_persists_with_its_two_sample_proof(self):
        result = self.usa_result("BEARISH")
        self.assertTrue(self.record("USA", result, self.now))
        saved = self.state["markets"]["USA"]
        self.assertEqual(saved["last_confirmed_direction"], "BEARISH")
        self.assertEqual(saved["last_confirmed_direction_source"], ABCD_ID)
        self.assertEqual(saved["last_confirmed_source_key"], "USA:1800000000")
        self.assertEqual(saved["last_confirmed_sample_count"], 2)
        self.assertTrue(result["usa_direction_confirmed"])
        self.assertEqual(result["usa_direction_confirmation_count"], 2)

    def test_legacy_str_vertex_or_unrecognized_direction_cannot_be_persisted(self):
        for source in ("VERTEX_DETECTION_V3", "STEADY_TREND_REVERSAL_V1", "SOXX_STRUCTURE", ""):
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
        self.assertIn("MARKET_REGIME_DETECTOR_V1", self.messages[0])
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
        self.assertIn("재시작 후 ABCD 방향 재계산 대기", self.messages[0])
        self.assertIn("MARKET_REGIME_DETECTOR_V1", self.messages[0])
        self.assertIn("최종 매매신호: 🟡WAIT", self.messages[0])
        self.assertNotIn(saved_message, self.messages[0])

    def test_startup_message_ignores_legacy_ready_result_until_fresh_abcd_evaluation(self):
        result = self.usa_result("BULLISH", source="STEADY_TREND_REVERSAL_V1")
        result["usa_strategy_signal"] = {
            "observed_direction": "BULLISH",
            "entry_direction": "BULLISH",
            "reason": "STR legacy result",
        }
        self.assertTrue(self.startup_notice("USA", result, self.now))
        self.assertEqual(len(self.messages), 1)
        self.assertIn("MARKET_REGIME_DETECTOR_V1", self.messages[0])
        self.assertIn("최종 매매신호: 🟡WAIT", self.messages[0])
        self.assertNotIn("현재 방향: BULLISH", self.messages[0])
        self.assertNotIn("STR legacy result", self.messages[0])


if __name__ == "__main__":
    unittest.main()