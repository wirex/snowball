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
                lambda direction, mode=None: (
                    "BUY SOXL" if mode == "USA" and direction == "BULLISH"
                    else "BUY SOXS" if mode == "USA" and direction == "BEARISH"
                    else "BUY" if direction == "BULLISH"
                    else "SELL" if direction == "BEARISH" else "WAIT"
                )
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
        namespace.update(installed)
        self.builder = installed["_market_regime_status_message"]
        self.etf_log_builder = installed["_market_regime_etf_universe_log_message"]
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
            "direction_algorithm": "USA_BOS_3M_ONLY_V1",
            "reason": "EMA와 ETF 방향 불일치",
            "common_pattern_engine": {
                "diagnostics": diagnostics,
                "selected_pattern": "USA_BOS_3M_ONLY_V1",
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

    def test_wait_is_yellow_even_when_ema_and_etf_diagnostics_disagree(self):
        result, message = self._message("BEARISH", "BULLISH", "BEARISH")
        self.assertTrue(message.startswith(
            "🟡 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1]"
        ))
        self.assertIn("공식 방향: 🟡WAIT", message)
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["final_trade_signal"], "WAIT")
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("매매 = 🟡WAIT", message)
        self.assertIn("BOS = 🟡WAIT", message)
        self.assertNotIn("🔵WAIT", message)
    def test_yellow_when_previous_and_ema_agree_against_etf(self):
        result, message = self._message("BULLISH", "BULLISH", "BEARISH")
        self.assertTrue(message.startswith(
            "🟡 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1]"
        ))
        self.assertIn("공식 방향: 🟡WAIT", message)
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["final_trade_signal"], "WAIT")
        self.assertEqual(result["status"], "WAIT")
        self.assertNotIn("\nETF = ", message)

    def test_official_direction_includes_detailed_etf_universe(self):
        result, _message = self._message("BEARISH", "BEARISH", "BULLISH")
        result["usa_etf_reference_details"] = {
            "status": "READY",
            "direction": "BULLISH",
            "factor_rows": {
                "SOXX": {
                    "last_value": 143.22, "previous_regular_close": 142.76,
                    "age_sec": 61.0, "freshness_ok": True,
                },
                "VIXY": {
                    "last_value": 16.91, "previous_regular_close": 16.92,
                    "age_sec": 1261.0, "freshness_ok": False,
                    "reason": "오래된 분봉(1261s, 허용 600s)",
                },
                "QQQ": {
                    "last_value": 679.90, "previous_regular_close": 678.68,
                    "age_sec": 61.0, "freshness_ok": True,
                },
                "USO": {
                    "last_value": 136.08, "previous_regular_close": 135.51,
                    "age_sec": 61.0, "freshness_ok": True,
                },
                "IEF": {
                    "last_value": 90.64, "previous_regular_close": 90.71,
                    "age_sec": 1621.0, "freshness_ok": False,
                    "reason": "오래된 분봉(4561s, 허용 900s)",
                },
                "UUP": {
                    "last_value": 29.78, "previous_regular_close": 29.80,
                    "age_sec": 1141.0, "freshness_ok": False,
                    "reason": "오래된 분봉(27361s, 허용 900s)",
                },
            },
            "component_scores": {
                "SOXX": 4.7, "VIXY": None, "QQQ": 9.3,
                "USO": 33.5, "IEF": None, "UUP": None,
            },
            "factor_weights": {
                "SOXX": 62.0, "VIXY": 0.0, "QQQ": 31.0,
                "USO": 7.0, "IEF": 0.0, "UUP": 0.0,
            },
        }
        message = format_direction_labels(
            self.builder("USA", result, self.now, include_quality_diagnostics=False)
        )
        self.assertEqual(
            message.splitlines()[:7],
            [
                "🟡 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: 🟡WAIT",
                "BOS = 🟡WAIT",
                "매매 = 🟡WAIT | SOXL 50.00 | 21:00 KST",
                "사유 = BOS 구조 돌파 신호 대기",
                "",
                "📊 EMA = 🔴 BEARISH",
                "📊 ETF UNIVERSE",
            ],
        )
        self.assertNotIn("📊 [ETF UNIVERSE 상세]", message)
        self.assertIn(
            "USA 공식 방향은 완료 3분봉 BOS 단독으로 결정합니다. "
            "ETF 유니버스는 참고용 진단 데이터이며 방향 불일치·데이터 대기는 "
            "공식 방향을 차단하지 않습니다.",
            message,
        )
        self.assertIn(
            "반도체(SOXX)=USD 143.22 | 🟢 전일대비=+0.32% | ⚪ 직전대비=N/A",
            message,
        )
        self.assertNotIn("점수=", message)
        self.assertIn("변동성(VIXY)=USD 16.91", message)
        self.assertIn("나스닥(QQQ)=USD 679.90", message)
        self.assertIn("원유(USO)=USD 136.08", message)
        self.assertIn("미국채(IEF)=USD 90.64", message)
        self.assertIn("달러(UUP)=USD 29.78", message)
        for verbose_field in ("가중치=", "신선도=", "경과=", "반영=제외", "사유=오래된 분봉"):
            self.assertNotIn(verbose_field, message)

        # The shared diagnostic formatter remains verbose for file logs.
        log_message = self.etf_log_builder("USA", result, now_kst=self.now)
        self.assertIn("가중치=62%", log_message)
        self.assertIn("신선도=FRESH | 경과=61s", log_message)
        self.assertIn("반영=제외 | 사유=오래된 분봉(1261s, 허용 600s)", log_message)

    def test_yellow_when_previous_direction_is_missing_or_etf_is_not_directional(self):
        for previous, ema, etf in (
            ("WAIT", "BULLISH", "BEARISH"),
            ("BEARISH", "BULLISH", "WAIT"),
            ("BEARISH", "WAIT", "BEARISH"),
        ):
            with self.subTest(previous=previous, ema=ema, etf=etf):
                result, message = self._message(previous, ema, etf)
                self.assertTrue(message.startswith(
                    "🟡 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1]"
                ))
                self.assertIn("공식 방향: 🟡WAIT", message)
                self.assertEqual(result["direction"], "WAIT")
                self.assertFalse(result["common_pattern_engine"]["event"])


if __name__ == "__main__":
    unittest.main()
