"""Visual-only USA EMA/ETF disagreement traffic-light regression tests."""
from datetime import datetime, timedelta, timezone
import re
import unittest

from market_regime_runtime import install_market_regime_runtime
from telegram_direction_light import format_direction_labels


def _safe_float(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


class USAEMAConfirmationLightTests(unittest.TestCase):
    def setUp(self):
        namespace = {
            "_safe_float": _safe_float,
            "_market_regime_direction_action": (
                lambda direction: "BUY" if direction == "BULLISH"
                else "SELL" if direction == "BEARISH" else "WAIT"
            ),
            "_market_regime_direction_ticker": (
                lambda mode, direction: "SOXL" if direction == "BULLISH"
                else "SOXS" if direction == "BEARISH" else "WAIT"
            ),
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "PREMARKET",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY"),
            "dtime": __import__("datetime").time,
            "KOR_HOLIDAYS": set(),
            "_market_regime_confirmation_progress": (
                lambda *_args, **_kwargs: "• 진입 확인: 테스트"
            ),
        }
        installed = install_market_regime_runtime(namespace)
        self.builder = installed["_market_regime_status_message"]
        self.now = datetime(
            2026, 12, 24, 21, 0,
            tzinfo=timezone(timedelta(hours=9)),
        )

    def _message(self, previous, ema, etf):
        diagnostics = {
            "last_confirmed_direction": previous,
            "ema_candidate_direction": ema,
            "etf_confirmation_direction": etf,
            "trend_direction": ema,
            "trend_fast_ema": 50.1,
            "trend_slow_ema": 50.0,
            "trend_ema_spread_pct": 0.20,
            "trend_slow_ema_slope_pct": 0.10,
            "trend_confirmation_bars": 1,
            "completed_3m_bars": 60,
            "etf_reference_score": -25.0 if etf == "BEARISH" else 25.0,
            "etf_reference_score_direction": etf,
            "etf_reference_score_delta": -2.0 if etf == "BEARISH" else 2.0,
            "etf_reference_change_direction": etf,
            "etf_reference_direction": etf,
        }
        result = {
            "direction": "WAIT",
            "final_trade_signal": "WAIT",
            "status": "WAIT",
            "direction_source": "STRATEGY_PLUGIN_V1",
            "direction_algorithm": "USA_EMA12_EMA26_3M_PRIMARY_V1",
            "reason": "EMA와 ETF 방향 불일치",
            "common_pattern_engine": {
                "diagnostics": diagnostics,
                "selected_pattern": "USA_EMA12_EMA26_3M_PRIMARY_V1",
                "candidate_direction": "WAIT",
                "event": False,
                "trade_cycle_event": False,
                "trade_cycle_kind": "",
                "trade_cycle_slot": None,
                "current_price": 50.0,
                "symbol": "SOXL",
                "patterns": [],
                "rapid_move": {},
                "coordinator_status": "WAIT",
            },
        }
        message = self.builder(
            "USA", result, self.now, include_quality_diagnostics=False
        )
        return result, format_direction_labels(message)

    def test_blue_when_previous_and_etf_agree_against_ema(self):
        result, message = self._message("BEARISH", "BULLISH", "BEARISH")
        self.assertTrue(message.startswith(
            "🔵 [USA] [DIRECTION] [USA_EMA12_EMA26_3M_PRIMARY_V1]"
        ))
        self.assertIn("공식 방향: 🔵WAIT", message)
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["final_trade_signal"], "WAIT")
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("• 매매 결정: 🟡WAIT | 상태=🟡WAIT", message)
        self.assertIn("공식방향=🟡WAIT", message)
        self.assertIn("제어=WAIT_FOR_CONFIRMATION", message)
        for match in re.finditer(r"(?<![A-Z0-9_])WAIT(?![A-Z0-9_])", message):
            self.assertGreater(match.start(), 0)
            self.assertIn(message[match.start() - 1], {"🟡", "🔵"})

    def test_yellow_when_previous_and_ema_agree_against_etf(self):
        result, message = self._message("BULLISH", "BULLISH", "BEARISH")
        self.assertTrue(message.startswith(
            "🟡 [USA] [DIRECTION] [USA_EMA12_EMA26_3M_PRIMARY_V1]"
        ))
        self.assertIn("공식 방향: 🟡WAIT", message)
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["final_trade_signal"], "WAIT")
        self.assertEqual(result["status"], "WAIT")

    def test_yellow_when_previous_direction_is_missing_or_etf_is_not_directional(self):
        for previous, ema, etf in (
            ("WAIT", "BULLISH", "BEARISH"),
            ("BEARISH", "BULLISH", "WAIT"),
            ("BEARISH", "WAIT", "BEARISH"),
        ):
            with self.subTest(previous=previous, ema=ema, etf=etf):
                result, message = self._message(previous, ema, etf)
                self.assertTrue(message.startswith(
                    "🟡 [USA] [DIRECTION] [USA_EMA12_EMA26_3M_PRIMARY_V1]"
                ))
                self.assertIn("공식 방향: 🟡WAIT", message)
                self.assertEqual(result["direction"], "WAIT")
                self.assertFalse(result["common_pattern_engine"]["event"])


if __name__ == "__main__":
    unittest.main()
