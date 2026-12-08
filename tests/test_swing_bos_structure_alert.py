"""Regression tests for completed-bar swing BOS/CHoCH observation alerts."""
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from forecast_engine import _confirmed_swing_structure, score_usa_decision


def _rising_structure(last_close=14.5):
    values = [
        (10, 8, 9), (11, 9, 10), (13, 10, 12), (11, 9, 10),
        (10, 7, 8), (11, 9, 10), (12, 10, 11), (14, 11, 13),
        (12, 10, 11), (11, 9, 10), (12, 10, 11), (13, 11, 12),
        (15, 10, last_close),
    ]
    return [
        {
            "timestamp": 1_800_000_000.0 + index * 300.0,
            "high": high,
            "low": low,
            "close": close,
        }
        for index, (high, low, close) in enumerate(values)
    ]


def _inverse_structure(candles):
    return [
        {
            "timestamp": row["timestamp"],
            "high": 100.0 - row["low"],
            "low": 100.0 - row["high"],
            "close": 100.0 - row["close"],
        }
        for row in candles
    ]


class ConfirmedSwingBosTests(unittest.TestCase):
    def test_higher_high_higher_low_close_break_is_bullish_bos(self):
        result = _confirmed_swing_structure(_rising_structure())
        self.assertEqual(result["structure_pattern"], "HH_HL")
        self.assertEqual(result["structure_event"]["type"], "BOS")
        self.assertEqual(result["structure_event"]["direction"], "BULLISH")
        self.assertEqual(result["structure_event"]["level"], 14.0)
        self.assertEqual(result["structure_event"]["close"], 14.5)

    def test_higher_low_break_is_bearish_choch_not_bos(self):
        result = _confirmed_swing_structure(_rising_structure(last_close=8.0))
        self.assertEqual(result["structure_pattern"], "HH_HL")
        self.assertEqual(result["structure_event"]["type"], "CHoCH")
        self.assertEqual(result["structure_event"]["direction"], "BEARISH")
        self.assertEqual(result["structure_event"]["level"], 9.0)

    def test_lower_high_lower_low_close_break_is_bearish_bos(self):
        result = _confirmed_swing_structure(_inverse_structure(_rising_structure()))
        self.assertEqual(result["structure_pattern"], "LH_LL")
        self.assertEqual(result["structure_event"]["type"], "BOS")
        self.assertEqual(result["structure_event"]["direction"], "BEARISH")

    def test_lower_high_reclaim_is_bullish_choch_not_bos(self):
        result = _confirmed_swing_structure(
            _inverse_structure(_rising_structure(last_close=8.0))
        )
        self.assertEqual(result["structure_pattern"], "LH_LL")
        self.assertEqual(result["structure_event"]["type"], "CHoCH")
        self.assertEqual(result["structure_event"]["direction"], "BULLISH")

    def test_wick_only_cross_does_not_create_structure_event(self):
        candles = _rising_structure(last_close=13.5)
        candles[-1]["high"] = 15.0
        result = _confirmed_swing_structure(candles)
        self.assertEqual(result["structure_pattern"], "HH_HL")
        self.assertIsNone(result["structure_event"])

    def test_repeated_close_beyond_level_does_not_emit_a_second_cross_event(self):
        candles = _rising_structure()
        candles[-2]["close"] = 14.5
        candles[-1]["close"] = 14.6
        result = _confirmed_swing_structure(candles)
        self.assertIsNone(result["structure_event"])

    def test_factor_rows_preserve_the_confirmed_structure_event(self):
        now_ts = 1_800_000_000.0
        event = {
            "type": "BOS",
            "direction": "BULLISH",
            "level": 14.0,
            "close": 14.5,
            "timestamp": now_ts - 300.0,
            "key": "test-bos",
            "structure_pattern": "HH_HL",
        }
        snapshot = {}
        for ticker in ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"):
            snapshot[ticker] = {
                "last": 100.0,
                "timestamp": now_ts - 60.0,
                "source": "KIS OpenAPI",
                "source_frequency": "1m",
                "trend": {
                    "ready": True,
                    "trend_score": 25.0,
                    "five_minute_bars": 12,
                    "required_bars": 10,
                    "structure_pattern": "HH_HL",
                    "structure_event": event if ticker == "QQQ" else None,
                },
                "trend_score": 25.0,
                "change_1m_pct": 0.10,
                "change_5m_pct": 0.30,
                "change_15m_pct": 0.50,
            }
        result = score_usa_decision(snapshot, now_ts=now_ts)
        self.assertIn(result["status"], {"READY", "PARTIAL"})
        self.assertEqual(
            result["factor_rows"]["QQQ"]["structure_event"]["key"], "test-bos"
        )


class StructureBreakTelegramTests(unittest.TestCase):
    def test_alert_is_sent_once_and_remains_observation_only(self):
        import market_regime_runtime as runtime

        now = datetime(2026, 12, 8, 23, 30, tzinfo=ZoneInfo("Asia/Seoul"))
        event = {
            "type": "BOS",
            "direction": "BULLISH",
            "level": 100.0,
            "close": 101.0,
            "timestamp": now.timestamp() - 360.0,
            "key": "202612082325:BOS:BULLISH:100",
            "structure_pattern": "HH_HL",
        }
        state = {
            "markets": {"KOR": {}, "USA": {}},
            "notifications": {"KOR": None, "USA": {}},
            "state_load_error": False,
        }
        messages = []
        logs = []
        namespace = {
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
            "_as_kst_datetime": lambda value=None: value or now,
            "_safe_float": lambda value, default=0.0: (
                float(value) if value is not None else default
            ),
            "_market_regime_state_load": lambda: state,
            "_market_regime_state_save": lambda: True,
            "send_telegram_message": lambda message, **_kwargs: (
                messages.append(message) or True
            ),
            "log_to_file": lambda message, **_kwargs: logs.append(str(message)),
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        installed = runtime.install_market_regime_runtime(namespace)
        result = {
            "evaluated": True,
            "duplicate_bar": False,
            "details": {
                "factor_rows": {
                    "QQQ": {"structure_event": event},
                    "SOXX": {"structure_event": None},
                }
            },
        }

        self.assertTrue(
            installed["_market_regime_notify_structure_break"]("USA", result, now)
        )
        self.assertFalse(
            installed["_market_regime_notify_structure_break"]("USA", result, now)
        )
        self.assertEqual(messages, [])
        diagnostic = "\\n".join(logs)
        self.assertIn("BOS 상향 돌파", diagnostic)
        self.assertIn("완료 5분봉", diagnostic)
        self.assertIn("관찰 전용", diagnostic)
        self.assertIn("파일 로그 기록", diagnostic)
        self.assertIn("structure_break_event_keys", state["notifications"]["USA"])

    def test_stale_or_unconfirmed_structure_event_is_not_sent(self):
        import market_regime_runtime as runtime

        now = datetime(2026, 12, 8, 23, 30, tzinfo=ZoneInfo("Asia/Seoul"))
        state = {
            "markets": {"KOR": {}, "USA": {}},
            "notifications": {"KOR": None, "USA": {}},
            "state_load_error": False,
        }
        messages = []
        namespace = {
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
            "_as_kst_datetime": lambda value=None: value or now,
            "_safe_float": lambda value, default=0.0: (
                float(value) if value is not None else default
            ),
            "_market_regime_state_load": lambda: state,
            "_market_regime_state_save": lambda: True,
            "send_telegram_message": lambda message, **_kwargs: (
                messages.append(message) or True
            ),
            "log_to_file": lambda *_args, **_kwargs: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        installed = runtime.install_market_regime_runtime(namespace)
        stale_event = {
            "type": "CHoCH",
            "direction": "BEARISH",
            "level": 100.0,
            "close": 99.0,
            "timestamp": now.timestamp() - 1800.0,
            "key": "stale-choch",
            "structure_pattern": "HH_HL",
        }
        result = {
            "evaluated": True,
            "details": {
                "factor_rows": {"QQQ": {"structure_event": stale_event}}
            },
        }
        self.assertFalse(
            installed["_market_regime_notify_structure_break"]("USA", result, now)
        )
        self.assertEqual(messages, [])


if __name__ == "__main__":
    unittest.main()
