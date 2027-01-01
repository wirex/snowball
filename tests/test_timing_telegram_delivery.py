import ast
import unittest
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from server_runtime_source import load_server_runtime_source

from market_regime_runtime import install_market_regime_runtime
from trading_time_policy import get_trade_allowed_windows


class TestDecisionEngineTelegramDelivery(unittest.TestCase):
    def test_publisher_sends_one_bos_status_to_sheet_and_telegram(self):
        runtime = (Path(__file__).resolve().parents[1] / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_publish_status(")
        end = runtime.index("\\ndef _market_regime_try_buy(", start)
        publisher = runtime[start:end]

        self.assertNotIn("def _market_regime_notify_direction_change(", runtime)
        self.assertNotIn("_market_regime_notify_direction_change(", publisher)
        self.assertIn("_market_regime_status_message(", publisher)
        self.assertIn("sheet_writer(", publisher)
        self.assertIn("telegram_sender(message, apply_direction_light=False)", publisher)

        # Direction publication is exactly one completed-3m BOS message path.
        self.assertIn('"USA_BOS_3M_ONLY_V1"', runtime)
        self.assertIn('"KOR_BOS_3M_ONLY_V1"', runtime)
    def test_telegram_gate_does_not_allow_session_or_full_status_messages(self):
        source = (Path(__file__).resolve().parents[1] / "telegram_notification_runtime.py").read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        gate_start = source.index("    if not (", start)
        gate_end = source.index("    # 11.30.02:", gate_start)
        gate = source[gate_start:gate_end]
        self.assertIn("_manual_command_output", gate)
        self.assertIn("_verified_trade_fill", gate)
        self.assertIn("_telegram_market_timing", gate)
        self.assertIn("_telegram_startup_direction", gate)
        self.assertNotIn("_telegram_session_boundary", gate)
        self.assertNotIn("_telegram_startup_notice", gate)
        self.assertIn("_telegram_decision_status", gate)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_usa_full_startup_restore_is_allowed_through_telegram_inverse_filter(self):
        regime_path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = load_server_runtime_source()
        regime = regime_path.read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        end = source.index("def kis_request(", start)
        sender = source[start:end]
        inverse_start = sender.index("if (\n        not _manual_command_output")
        inverse_end = sender.index("# USA NY 20:00", inverse_start)
        inverse_filter = sender[inverse_start:inverse_end]
        self.assertIn("_telegram_usa_startup_restore = bool(", sender)
        self.assertIn("MARKET_REGIME_DETECTOR_V1", regime)
        self.assertIn("and not _telegram_usa_startup_restore", inverse_filter)
        self.assertIn("과거 상태 복원 전용이며 신규 매수·매도 주문 지시가 아닙니다.", sender)

    def test_usa_final_status_message_is_persisted_for_process_restart(self):
        path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def _market_regime_publish_status(")
        end = source.index("def _market_regime_try_buy(", start)
        publisher = source[start:end]
        self.assertIn('saved_messages["USA"]', publisher)
        self.assertIn('"message": str(message or "")', publisher)
        self.assertIn('"created_at": now_kst.isoformat(timespec="seconds")', publisher)

    def test_standard_strategy_trade_event_passes_telegram_and_inverse_etf_filters(self):
        source = load_server_runtime_source()
        start = source.index("def send_telegram_message(")
        end = source.index("def kis_request(", start)
        sender = source[start:end]
        self.assertIn("_telegram_strategy_trade_signal = _is_telegram_strategy_trade_signal(msg)", sender)
        self.assertIn("or _telegram_strategy_trade_signal", sender)
        self.assertIn("and not _telegram_strategy_trade_signal", sender)
        self.assertIn("[매매]", sender)
        self.assertIn(r"•\s*알고리즘", sender)
        self.assertIn("_filter_inverse_etf_telegram_message(msg)", sender)

    def test_timing_bypasses_regular_open_warmup_and_usa_gap_quiet(self):
        source = load_server_runtime_source()
        start = source.index("def send_telegram_message(")
        warmup_start = source.index(
            "if (\n        is_market_opening_warmup_active(_opening_warmup_mode)",
            start,
        )
        token_start = source.index("    token = CONFIG.get(\"TELEGRAM_TOKEN\")", warmup_start)
        warmup = source[warmup_start:token_start]
        self.assertIn("and not _telegram_market_timing", warmup)
        self.assertIn("and not _telegram_startup_direction", warmup)
        gap_start = source.index("    if (\n        _telegram_usa_gap", start)
        gap_end = source.index("    # 10.21.02:", gap_start)
        gap = source[gap_start:gap_end]
        self.assertIn("and not _telegram_market_timing", gap)
        self.assertIn("and not _telegram_startup_direction", gap)
        background_start = source.index("    if (\n        _background_only", start)
        background_end = source.index("    if (\n        is_market_opening_warmup_active", background_start)
        background_gate = source[background_start:background_end]
        self.assertIn("and not _telegram_startup_direction", background_gate)

    def test_startup_direction_wait_notice_is_one_shot_until_live_timing_alert(self):
        messages = []
        pending = {"USA"}
        fixed_now = datetime(
            2026, 12, 4, 15, 31, 33, tzinfo=timezone(timedelta(hours=9))
        )
        persisted = {
            "state_load_error": False,
            "markets": {"KOR": {}, "USA": {}},
            "notifications": {"KOR": {}, "USA": {}},
        }
        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {
                "SHEET_CURRENT_MODE": "USA",
                "RAW_CURRENT_MODE": "USA",
                "CURRENT_MODE": "USA",
                "DUAL_MARKET_MONITOR_ENABLED": False,
                "_STARTUP_DIRECTION_NOTICE_PENDING": pending,
                "_STARTUP_DIRECTION_WAIT_NOTICE_SENT": set(),
            },
            "CURRENT_MODE": "USA",
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_safe_float": lambda value, default=0.0: (
                float(value) if value is not None else default
            ),
            "_market_regime_mode_selected": lambda mode: mode == "USA",
            "_market_regime_state_load": lambda: persisted,
            "_market_regime_state_save": lambda: True,
            "get_usa_session": lambda _now=None: "DAY",
            "send_telegram_message": lambda message, **kwargs: (
                messages.append(message) or True
            ),
            "log_to_sheet_col": lambda *_args, **kwargs: (
                kwargs.get("on_complete", lambda *_a, **_k: None)(True) or True
            ),
            "COL_SUMM": 14,
            "log_event_keepalive": lambda *args, **kwargs: None,
            "log_to_file": lambda *args, **kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        namespace["_market_regime_state_load"] = lambda: persisted
        namespace["_market_regime_state_save"] = lambda: True
        notice = installed["_market_regime_startup_direction_notice"]

        self.assertTrue(notice("USA", None, now_kst=fixed_now))
        self.assertIn("✅ [USA] [SYSTEM RESTART] [STARTUP DIRECTION]", messages[0])
        self.assertIn("USA_BOS_3M_ONLY_V1", messages[0])
        self.assertIn("최종 매매신호: 🟡WAIT", messages[0])
        self.assertNotIn("NEUTRAL", messages[0])
        self.assertEqual(pending, set())

        live_bullish = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BULLISH",
            "direction_source": "STRATEGY_PLUGIN_V1",
            "composite_reference": {"score": -13.95, "confidence": 45.0},
            "usa_timing_5m_bucket": 401,
        }
        self.assertFalse(notice("USA", live_bullish, now_kst=fixed_now))
        self.assertEqual(len(messages), 1)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_startup_direction_uses_live_soxx_direction_not_saved_direction(self):
        messages = []
        sheet_rows = []
        pending = {"KOR", "USA"}
        fixed_now = datetime(
            2026, 12, 9, 20, 5, 0, tzinfo=timezone(timedelta(hours=9))
        )
        persisted = {
            "state_load_error": False,
            "markets": {
                "KOR": {
                    "last_confirmed_direction": "BEARISH",
                    "last_confirmed_status": "READY",
                    "last_confirmed_score": -42.76,
                    "last_confirmed_confidence": 90.0,
                    "last_confirmed_at": "2026-12-09T15:16:00+09:00",
                    "last_confirmed_direction_source": "KOR_DECISION_ENGINE",
                },
                "USA": {
                    "last_confirmed_direction": "BEARISH",
                    "last_confirmed_status": "READY",
                    "last_confirmed_score": -13.95,
                    "last_confirmed_confidence": 77.0,
                    "last_confirmed_at": "2026-12-09T19:35:00+09:00",
                    "last_confirmed_direction_source": "VERTEX_DETECTION_V3",
                    "last_confirmed_sample_count": 2,
                    "last_confirmed_sample_bucket": 401,
                },
            },
            "notifications": {"KOR": {}, "USA": {}},
        }

        def safe_float(value, default=0.0):
            try:
                return float(value) if value is not None else default
            except (TypeError, ValueError, OverflowError):
                return default

        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {
                "SHEET_CURRENT_MODE": "AUTO",
                "RAW_CURRENT_MODE": "AUTO",
                "CURRENT_MODE": "AUTO",
                "DUAL_MARKET_MONITOR_ENABLED": True,
                "_STARTUP_DIRECTION_NOTICE_PENDING": pending,
                "_STARTUP_DIRECTION_WAIT_NOTICE_SENT": set(),
            },
            "CURRENT_MODE": "AUTO",
            "MARKET_REGIME_REVERSAL_CONFIRM_MINUTES": 2,
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_safe_float": safe_float,
            "_market_regime_state_load": lambda: persisted,
            "_market_regime_state_save": lambda: True,
            "datetime": datetime,
            "dtime": dtime,
            "KOR_HOLIDAYS": set(),
            "get_usa_session": lambda _now=None: "DAY",
            "send_telegram_message": (
                lambda message, **kwargs: messages.append(message) or True
            ),
            "COL_SUMM": 14,
            "log_to_sheet_col": lambda column, message, dedup_sec=None, trend_direction=None: (
                sheet_rows.append((column, message, dedup_sec, trend_direction)) or True
            ),
            "log_event_keepalive": lambda *args, **kwargs: None,
            "log_to_file": lambda *args, **kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        namespace["_market_regime_state_load"] = lambda: persisted
        namespace["_market_regime_state_save"] = lambda: True
        notice = installed["_market_regime_startup_direction_notice"]

        # KOR retains its existing persisted restart snapshot behavior.
        self.assertTrue(notice("KOR", None, now_kst=fixed_now))
        self.assertIn("최종 매매신호: 🟡WAIT", messages[0])
        self.assertIn("MARKET_REGIME_DETECTOR_V1", messages[0])
        self.assertNotIn("2026-12-09T15:16:00+09:00", messages[0])
        self.assertNotIn("-42.76/100", messages[0])
        self.assertEqual(sheet_rows, [])  # KOR startup notices are also excluded.
        self.assertEqual(pending, {"USA"})

        # USA must not present a saved BEARISH snapshot as the current direction.
        self.assertTrue(notice("USA", None, now_kst=fixed_now))
        self.assertIn("최종 매매신호: 🟡WAIT", messages[1])
        self.assertNotIn("현재 방향: BEARISH", messages[1])
        self.assertNotIn("저장된 마지막 확정 방향", messages[1])
        # The one-shot WAIT startup notice consumes the startup slot. Later
        # live direction changes are handled by timing/trade events, not replayed
        # as another startup notification.
        self.assertEqual(pending, set())
        self.assertEqual(sheet_rows, [])

        live_bullish = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BULLISH",
            "direction_source": "STEADY_TREND_REVERSAL_V1",
            "composite_reference": {"score": -13.95, "confidence": 45.0},
            "usa_direction_confirmation_count": 0,
            "usa_direction_confirmed": True,
            "data_key": "SOXL:1m:1796846400",
        }
        self.assertFalse(notice("USA", live_bullish, now_kst=fixed_now))
        self.assertEqual(len(messages), 2)
        self.assertEqual(sheet_rows, [])

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_confirmed_direction_snapshot_is_saved_and_survives_market_date_rollover(self):
        fixed_now = datetime(
            2026, 12, 9, 20, 6, 0, tzinfo=timezone(timedelta(hours=9))
        )
        persisted = {
            "state_load_error": False,
            "markets": {
                "USA": {
                    "session_date": "20261208",
                    "last_direction": "WAIT",
                    "last_confirmed_direction": "",
                    "last_vertex_pivot_snapshot": {
                        "algorithm": "VERTEX_DETECTION_V3",
                        "symbol": "SOXL",
                        "direction": "BEARISH",
                        "high": {"timestamp": 1796846400.0, "price": 32.5},
                    },
                }
            },
            "notifications": {"USA": {}},
        }

        def safe_float(value, default=0.0):
            try:
                return float(value) if value is not None else default
            except (TypeError, ValueError, OverflowError):
                return default

        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {},
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_safe_float": safe_float,
            "_market_regime_state_load": lambda: persisted,
            "_market_regime_state_save": lambda: True,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        namespace["_market_regime_state_load"] = lambda: persisted
        namespace["_market_regime_state_save"] = lambda: True
        record = installed["_market_regime_record_confirmed_direction"]
        result = {
            "evaluated": True,
            "status": "READY",
            "direction": "BEARISH",
            "direction_source": "MARKET_REGIME_DETECTOR_V1",
            "score": -100.0,
            "confidence": 100.0,
            "bar_key": "USA:1796846400",
            "duplicate_bar": False,
            "market_regime_abcd": {"strategy_switch_confirm_bars": 2, "latest_5m_timestamp": 1796846400},
            "composite_reference": {"score": -9.43, "confidence": 77.0},
        }

        self.assertTrue(record("USA", result, now_kst=fixed_now))
        self.assertEqual(result["usa_direction_confirmation_count"], 2)
        self.assertTrue(result["usa_direction_confirmed"])
        saved = persisted["markets"]["USA"]
        self.assertEqual(saved["last_confirmed_direction"], "BEARISH")
        self.assertEqual(saved["last_confirmed_score"], -100.0)
        self.assertEqual(saved["last_confirmed_direction_source"], "MARKET_REGIME_DETECTOR_V1")
        self.assertEqual(saved["last_confirmed_at"], "2026-12-09T20:06:00+09:00")
        self.assertEqual(saved["last_confirmed_sample_count"], 2)
        self.assertEqual(saved["last_confirmed_sample_bucket"], 1796846400.0)

        rolled = installed["_market_regime_market_state"]("USA", "20261209")
        self.assertEqual(rolled["last_direction"], "WAIT")
        self.assertEqual(rolled["last_confirmed_direction"], "BEARISH")
        self.assertEqual(rolled["last_confirmed_score"], -100.0)
        self.assertEqual(rolled["last_confirmed_direction_source"], "MARKET_REGIME_DETECTOR_V1")
        self.assertEqual(rolled["last_confirmed_sample_count"], 2)
        self.assertEqual(rolled["last_confirmed_sample_bucket"], 1796846400.0)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_startup_direction_is_attempted_before_duplicate_usa_status_return(self):
        fixed_now = datetime(
            2026, 12, 9, 20, 7, 0, tzinfo=timezone(timedelta(hours=9))
        )
        startup_calls = []
        persisted = {
            "state_load_error": False,
            "markets": {"USA": {}},
            "notifications": {"USA": {"usa_abcd_status_key": "same-structure-key"}},
        }
        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {"_STARTUP_DIRECTION_NOTICE_PENDING": {"USA"}},
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_market_regime_state_load": lambda: persisted,
            "_market_regime_state_save": lambda: True,
            "_market_regime_notify_direction_change": lambda *args, **kwargs: False,
            "_market_regime_record_confirmed_direction": (
                lambda mode, result, now_kst=None: False
            ),
            "_market_regime_startup_direction_notice": (
                lambda mode, result, now_kst=None: startup_calls.append(
                    (mode, result.get("direction"))
                ) or True
            ),
            "_market_regime_notify_structure_break": lambda *args, **kwargs: False,
            "_market_regime_status_message": lambda *args, **kwargs: "status",
            "log_to_all": lambda *args, **kwargs: True,
            "log_to_file": lambda *args, **kwargs: None,
            "get_usa_session": lambda _now=None: "DAY",
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        namespace["_market_regime_notify_direction_change"] = lambda *args, **kwargs: False
        namespace["_market_regime_state_load"] = lambda: persisted
        namespace["_market_regime_state_save"] = lambda: True
        namespace["_market_regime_record_confirmed_direction"] = (
            lambda mode, result, now_kst=None: False
        )
        namespace["_market_regime_startup_direction_notice"] = (
            lambda mode, result, now_kst=None: startup_calls.append(
                (mode, result.get("direction"))
            ) or True
        )
        publish = installed["_market_regime_publish_status"]
        result = {
            "evaluated": True,
            "status": "READY",
            "direction": "BULLISH",
            "direction_source": "MARKET_REGIME_DETECTOR_V1",
            "data_key": "same-structure-key",
            "market_regime_abcd": {"source_key": "same-structure-key"},
            "usa_strategy_signal": {
                "source_key": "same-structure-key",
                "session": "DAY",
                "reason": "STR V1.1 confirmed direction",
            },
        }

        self.assertFalse(publish("USA", result, now_kst=fixed_now))
        self.assertEqual(startup_calls, [("USA", "BULLISH")])

    def test_startup_direction_notice_does_not_send_unselected_market(self):
        messages = []
        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {
                "SHEET_CURRENT_MODE": "USA",
                "RAW_CURRENT_MODE": "USA",
                "CURRENT_MODE": "USA",
                "DUAL_MARKET_MONITOR_ENABLED": True,
                "_STARTUP_DIRECTION_NOTICE_PENDING": {"KOR"},
            },
            "CURRENT_MODE": "USA",
            "_as_kst_datetime": lambda value=None: value,
            "_safe_float": lambda value, default=0.0: float(value) if value is not None else default,
            "send_telegram_message": lambda message, **kwargs: messages.append(message) or True,
            "log_event_keepalive": lambda *args, **kwargs: None,
            "log_to_file": lambda *args, **kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        notice = installed["_market_regime_startup_direction_notice"]
        self.assertFalse(notice("KOR", {
            "evaluated": True, "status": "READY", "direction": "BEARISH",
            "score": -20.0, "confidence": 80.0,
        }))
        self.assertEqual(messages, [])
        self.assertEqual(namespace["LIVE_CONFIG"]["_STARTUP_DIRECTION_NOTICE_PENDING"], {"KOR"})

    def test_session_notices_are_file_logged_only(self):
        source = load_server_runtime_source()
        start = source.index("def notify_market_session_boundaries():")
        end = source.index("def is_usa_open_warmup_active", start)
        notice = source[start:end]
        self.assertIn("log_to_file(message)", notice)
        self.assertNotIn("log_to_sheet_col(", notice)
        self.assertNotIn('for channel in ("SHEET",):', notice)
        self.assertIn("channels=FILE", notice)
        self.assertNotIn("send_telegram_message(", notice)


if __name__ == "__main__":
    unittest.main()

