"""Tests for the observation-only SOXX live HH/HL/LH/LL monitor."""
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from market_regime_runtime import install_market_regime_runtime


def _safe_float(value, default=None):
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


class SwingLevelCrossingTests(unittest.TestCase):
    def test_all_four_levels_and_reverse_crosses_are_bidirectional(self):
        namespace = {"_safe_float": _safe_float}
        namespace.update(install_market_regime_runtime(namespace))
        crossing = namespace["_market_regime_swing_level_crossings"]
        levels = {
            "HH": {"price": 100.0, "timestamp": 1.0},
            "HL": {"price": 90.0, "timestamp": 2.0},
            "LH": {"price": 110.0, "timestamp": 3.0},
            "LL": {"price": 80.0, "timestamp": 4.0},
        }
        self.assertEqual(
            [(item["level_name"], item["cross"]) for item in crossing(99.0, 101.0, levels)],
            [("HH", "UP")],
        )
        self.assertEqual(
            [(item["level_name"], item["cross"]) for item in crossing(91.0, 89.0, levels)],
            [("HL", "DOWN")],
        )
        self.assertEqual(
            [(item["level_name"], item["cross"]) for item in crossing(109.0, 111.0, levels)],
            [("LH", "UP")],
        )
        self.assertEqual(
            [(item["level_name"], item["cross"]) for item in crossing(81.0, 79.0, levels)],
            [("LL", "DOWN")],
        )
        self.assertEqual(
            [(item["level_name"], item["cross"]) for item in crossing(101.0, 99.0, levels)],
            [("HH", "DOWN")],
        )
        self.assertEqual(
            [(item["level_name"], item["cross"]) for item in crossing(89.0, 91.0, levels)],
            [("HL", "UP")],
        )

    def test_live_cross_and_completed_bar_confirmation_are_separate(self):
        now = datetime(2026, 12, 9, 23, 30, tzinfo=ZoneInfo("Asia/Seoul"))
        clock = {"now": now}
        quote = {"SOXX": {"price": 99.0, "ts": now.timestamp()}}
        messages = []
        logs = []
        namespace = {
            "_as_kst_datetime": lambda value=None: value or clock["now"],
            "_safe_float": _safe_float,
            "USA_LIVE_QUOTE": {
                **quote,
                "SOXL": {
                    "price": 45.67,
                    "prior_close": 44.55,
                    "day_change_pct": 2.51,
                    "ts": now.timestamp(),
                },
            },
            "time": __import__("time"),
            "fetch_current_price": lambda ticker, mode=None: (
                45.67 if ticker == "SOXL" and mode == "USA" else 0.0
            ),
            "LIVE_CONFIG": {},
            "get_usa_session": lambda _now=None: "REGULAR",
            "send_telegram_message": lambda message, **_kwargs: messages.append(message) or True,
            "log_to_file": lambda message, **_kwargs: logs.append(str(message)),
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        namespace.update(install_market_regime_runtime(namespace))
        notify = namespace["_market_regime_notify_live_swing_levels"]
        signal = {
            "session": "REGULAR",
            "soxx_source_timestamp": now.timestamp() - 60.0,
            "soxx_age_sec": 0.0,
            "soxx_completed_bar_timestamp": now.timestamp() - 60.0,
            "soxx_completed_bar_close": 98.0,
            "soxx": {
                "ready": True,
                "structure_pattern": "HH_HL",
                "latest_hh": {"price": 100.0, "timestamp": now.timestamp() - 900.0},
                "latest_hl": {"price": 90.0, "timestamp": now.timestamp() - 600.0},
            },
        }

        # Initial sample establishes a baseline without a false startup alert.
        self.assertFalse(notify("USA", signal, now_kst=now))
        clock["now"] = now + timedelta(seconds=2)
        quote["SOXX"] = {"price": 100.2, "ts": clock["now"].timestamp()}
        self.assertTrue(notify("USA", signal, now_kst=clock["now"]))
        self.assertEqual(len(messages), 1)
        self.assertIn("HH 상향 통과", messages[0])
        self.assertIn("실시간 통과 감지", messages[0])
        self.assertIn("SOXX 구조 확인 가격: USD 100.2000", messages[0])
        self.assertIn("SOXL 현재가: $45.67 | 전일 대비 +2.51%", messages[0])
        self.assertNotIn("• SOXX 가격:", messages[0])
        self.assertIn("관찰 전용", messages[0])

        # Same quote timestamp cannot duplicate the immediate crossing.
        self.assertFalse(notify("USA", signal, now_kst=clock["now"]))
        self.assertEqual(len(messages), 1)

        # A new completed 1-minute close beyond HH produces a separate confirmation.
        clock["now"] = now + timedelta(seconds=65)
        quote["SOXX"] = {"price": 100.4, "ts": clock["now"].timestamp()}
        signal["soxx_completed_bar_timestamp"] = now.timestamp()
        signal["soxx_completed_bar_close"] = 100.1
        signal["soxx_source_timestamp"] = now.timestamp()
        self.assertTrue(notify("USA", signal, now_kst=clock["now"]))
        self.assertEqual(len(messages), 2)
        self.assertIn("완료 1분봉 확정", messages[1])
        self.assertIn("SOXX 구조 확인 가격: USD 100.4000", messages[1])
        self.assertIn("SOXL 현재가: $45.67 | 전일 대비 +2.51%", messages[1])
        self.assertIn("종가 기준 통과 확정", messages[1])
        self.assertEqual(len(logs), 2)

    def test_live_breakout_failure_is_confirmed_on_the_next_minute_close(self):
        now = datetime(2026, 12, 9, 23, 30, tzinfo=ZoneInfo("Asia/Seoul"))
        clock = {"now": now}
        quote = {"SOXX": {"price": 99.0, "ts": now.timestamp()}}
        messages = []
        namespace = {
            "_as_kst_datetime": lambda value=None: value or clock["now"],
            "_safe_float": _safe_float,
            "USA_LIVE_QUOTE": {
                **quote,
                "SOXL": {
                    "price": 45.67,
                    "prior_close": 44.55,
                    "day_change_pct": 2.51,
                    "ts": now.timestamp(),
                },
            },
            "time": __import__("time"),
            "fetch_current_price": lambda ticker, mode=None: (
                45.67 if ticker == "SOXL" and mode == "USA" else 0.0
            ),
            "LIVE_CONFIG": {},
            "get_usa_session": lambda _now=None: "REGULAR",
            "send_telegram_message": lambda message, **_kwargs: messages.append(message) or True,
            "log_to_file": lambda *_args, **_kwargs: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        namespace.update(install_market_regime_runtime(namespace))
        notify = namespace["_market_regime_notify_live_swing_levels"]
        signal = {
            "session": "REGULAR",
            "soxx_source_timestamp": now.timestamp() - 60.0,
            "soxx_age_sec": 0.0,
            "soxx_completed_bar_timestamp": now.timestamp() - 60.0,
            "soxx_completed_bar_close": 98.0,
            "soxx": {
                "ready": True,
                "structure_pattern": "HH_HL",
                "latest_hh": {"price": 100.0, "timestamp": now.timestamp() - 900.0},
                "latest_hl": {"price": 90.0, "timestamp": now.timestamp() - 600.0},
            },
        }
        self.assertFalse(notify("USA", signal, now_kst=now))
        clock["now"] = now + timedelta(seconds=2)
        quote["SOXX"] = {"price": 100.2, "ts": clock["now"].timestamp()}
        self.assertTrue(notify("USA", signal, now_kst=clock["now"]))
        self.assertIn("실시간 기준선 통과", messages[0])

        # The next completed bar returns under HH, so the prior attempt fails.
        clock["now"] = now + timedelta(seconds=65)
        quote["SOXX"] = {"price": 99.8, "ts": clock["now"].timestamp()}
        signal["soxx_source_timestamp"] = now.timestamp()
        signal["soxx_completed_bar_timestamp"] = now.timestamp()
        signal["soxx_completed_bar_close"] = 99.7
        self.assertTrue(notify("USA", signal, now_kst=clock["now"]))
        self.assertTrue(any("돌파 실패 확정" in message for message in messages))
        self.assertIn("SOXL 현재가: $45.67 | 전일 대비 +2.51%", messages[-1])
        self.assertNotIn("• SOXX 가격:", messages[-1])

    def test_stale_quote_is_ignored(self):
        now = datetime(2026, 12, 9, 23, 30, tzinfo=ZoneInfo("Asia/Seoul"))
        messages = []
        namespace = {
            "_as_kst_datetime": lambda value=None: value or now,
            "_safe_float": _safe_float,
            "USA_LIVE_QUOTE": {"SOXX": {"price": 100.2, "ts": now.timestamp() - 30.0}},
            "LIVE_CONFIG": {},
            "get_usa_session": lambda _now=None: "REGULAR",
            "send_telegram_message": lambda message, **_kwargs: messages.append(message) or True,
            "log_to_file": lambda *_args, **_kwargs: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        namespace.update(install_market_regime_runtime(namespace))
        signal = {
            "session": "REGULAR",
            "soxx_source_timestamp": now.timestamp() - 60.0,
            "soxx_age_sec": 0.0,
            "soxx_completed_bar_timestamp": now.timestamp() - 60.0,
            "soxx_completed_bar_close": 99.0,
            "soxx": {
                "ready": True,
                "structure_pattern": "HH_HL",
                "latest_hh": {"price": 100.0, "timestamp": now.timestamp() - 900.0},
                "latest_hl": {"price": 90.0, "timestamp": now.timestamp() - 600.0},
            },
        }
        self.assertFalse(
            namespace["_market_regime_notify_live_swing_levels"]("USA", signal, now_kst=now)
        )
        self.assertEqual(messages, [])


if __name__ == "__main__":
    unittest.main()
