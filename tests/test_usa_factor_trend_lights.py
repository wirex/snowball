"""Regression tests for USA ETF factor score traffic lights."""
from datetime import datetime, timedelta, timezone
import unittest

from market_regime_runtime import install_market_regime_runtime


def _safe_float(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


class USAFactorScoreTrafficLightTests(unittest.TestCase):
    def test_second_etf_light_uses_displayed_component_score_sign(self):
        namespace = {
            "_safe_float": _safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "PREMARKET",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY"),
            "dtime": __import__("datetime").time,
            "KOR_HOLIDAYS": set(),
            "_market_regime_confirmation_progress": lambda *_args, **_kwargs: "• 진입 확인: 테스트",
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        builder = installed["_market_regime_status_message"]
        # Raw trend_direction deliberately disagrees with some score signs:
        # traffic lights must follow the displayed component score only.
        rows = {
            "QQQ": {
                "trend_direction": "BULLISH", "trend_ready": True,
                "trend_bars": 20, "trend_required_bars": 10,
                "source_exchange": "NAS", "source": "KIS OpenAPI per-symbol SQLite",
                "proxy_symbol": "QQQ",
            },
            "SOXX": {
                "trend_direction": "BULLISH", "trend_ready": True,
                "trend_bars": 20, "trend_required_bars": 10,
                "source_exchange": "NAS", "source": "KIS OpenAPI per-symbol SQLite",
                "proxy_symbol": "SOXX",
            },
            "VIXY": {
                "trend_direction": "BEARISH", "trend_ready": True,
                "trend_bars": 20, "trend_required_bars": 10,
                "source_exchange": "AMS", "source": "KIS OpenAPI per-symbol SQLite",
                "proxy_symbol": "VIXY",
            },
        }
        result = {
            "direction": "NEUTRAL",
            "status": "READY",
            "score": 6.68,
            "confidence": 65.0,
            "reason": "test",
            "details": {
                "component_scores": {
                    "QQQ": -5.8, "SOXX": -5.3, "VIXY": 47.3,
                },
                "factor_weights": {
                    "QQQ": 33.3333333333,
                    "SOXX": 46.6666666667,
                    "VIXY": 20.0,
                },
                "effective_factor_weights": {},
                "factor_rows": rows,
                "source_errors": {
                    "QQQ": "QQQ_ERR",
                    "SOXX": "SOXX_ERR",
                    "VIXY": "VIXY_ERR",
                },
            },
        }
        now_kst = datetime(
            2026, 12, 3, 22, 37, tzinfo=timezone(timedelta(hours=9))
        )
        message = builder("USA", result, now_kst, include_quality_diagnostics=True)

        expected = (
            "SOXX 반도체 ETF: 🔴 ",
            "VIXY 변동성 ETF: 🟢 ",
            "QQQ 나스닥 ETF: 🔴 ",
        )
        positions = [message.index(line) for line in expected]
        self.assertEqual(positions, sorted(positions), "USA factor rows must follow the configured display order")
        for line in expected:
            with self.subTest(line=line):
                self.assertIn(line, message)

        # Current diagnostic order places SOXX first, followed by VIXY and QQQ.
        soxx_row = message.index("SOXX 반도체 ETF:")
        vixy_row = message.index("VIXY 변동성 ETF:")
        qqq_row = message.index("QQQ 나스닥 ETF:")
        self.assertLess(soxx_row, vixy_row)
        self.assertLess(vixy_row, qqq_row)

        # The same USA display order is used by quality, provenance, and errors.
        quality_line = message.split("• 추세 품질 진단: ", 1)[1].splitlines()[0]
        quality_positions = [
            quality_line.index("SOXX:"),
            quality_line.index("VIXY:"),
            quality_line.index("QQQ:"),
        ]
        self.assertEqual(quality_positions, sorted(quality_positions))

        self.assertNotIn("• 데이터 출처:", message)
        source_line = installed["_market_regime_data_source_log_message"]("USA", result)
        self.assertIn("[USA DATA SOURCE]", source_line)
        source_positions = [
            source_line.index("반도체 ETF(SOXX)"),
            source_line.index("변동성 ETF(VIXY)"),
            source_line.index("NASDAQ ETF(QQQ)"),
        ]
        self.assertEqual(source_positions, sorted(source_positions))

        score_diagnostic = installed["_market_regime_score_diagnostic_log_message"](
            "USA",
            {
                "direction_source": "PATTERN_DETECT_V1",
                "direction": "WAIT",
                "final_trade_signal": "WAIT",
                "status": "DATA_WAIT",
                "pattern_state": "WAIT",
                "pattern_detect_v1": {"state": "WAIT", "reason": "SOXL pivot confirmation pending"},
                "usa_etf_score_reference_status": "READY",
                "usa_etf_score_reference_direction": "WAIT",
                "usa_etf_score_reference_score": -9.0,
                "score": -9.0,
                "details": {
                    "component_values": {
                        "SOXX": -0.2, "VIXY": -0.1, "QQQ": -0.3,
                        "USO": 0.1, "IEF": 0.0, "UUP": 0.0,
                    },
                    "unrounded_effective_factor_weights": {
                        "SOXX": 40.0, "VIXY": 25.0, "QQQ": 20.0,
                        "USO": 5.0, "IEF": 5.0, "UUP": 5.0,
                    },
                },
            },
        )
        self.assertIn("공식 점수=-9.00/100", score_diagnostic)
        self.assertIn("+10 BULLISH까지=19.00점", score_diagnostic)
        self.assertIn("-10 BEARISH까지=1.00점", score_diagnostic)
        self.assertIn("BULLISH 합의도=5.00%", score_diagnostic)
        self.assertIn("BEARISH 합의도=85.00%", score_diagnostic)
        self.assertIn("공식 WAIT 사유=BEARISH 공식 점수 기준까지 1.00점 부족", score_diagnostic)
        self.assertIn("USA_ETF_CONSENSUS_V1 최종=WAIT", score_diagnostic)
        self.assertIn("공식 판정 근거=USA_ETF_CONSENSUS_V1 상태=WAIT: SOXL pivot confirmation pending", score_diagnostic)

        decorated_wait_diagnostic = installed[
            "_market_regime_score_diagnostic_log_message"
        ](
            "USA",
            {
                "direction_source": "PATTERN_DETECT_V1",
                "direction": "🟡WAIT",
                "final_trade_signal": "WAIT",
                "status": "DATA_WAIT",
                "pattern_state": "WAIT",
                "pattern_detect_v1": {"state": "WAIT", "reason": "SOXL pattern still forming"},
                "usa_etf_score_reference_status": "READY",
                "usa_etf_score_reference_direction": "WAIT",
                "usa_etf_score_reference_score": -9.0,
                "score": -9.0,
                "details": {
                    "component_values": {
                        "SOXX": -0.2, "VIXY": -0.1, "QQQ": -0.3,
                        "USO": 0.1, "IEF": 0.0, "UUP": 0.0,
                    },
                    "unrounded_effective_factor_weights": {
                        "SOXX": 40.0, "VIXY": 25.0, "QQQ": 20.0,
                        "USO": 5.0, "IEF": 5.0, "UUP": 5.0,
                    },
                },
            },
        )
        self.assertIn("USA_ETF_CONSENSUS_V1 최종=WAIT", decorated_wait_diagnostic)
        self.assertIn("공식 판정 근거=USA_ETF_CONSENSUS_V1 상태=WAIT: SOXL pattern still forming", decorated_wait_diagnostic)

        error_line = message.split("• 수집 진단: ", 1)[1].splitlines()[0]
        error_positions = [
            error_line.index("SOXX: SOXX_ERR"),
            error_line.index("VIXY: VIXY_ERR"),
            error_line.index("QQQ: QQQ_ERR"),
        ]
        self.assertEqual(error_positions, sorted(error_positions))

    def test_zero_and_missing_scores_use_yellow(self):
        namespace = {
            "_safe_float": _safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "PREMARKET",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY"),
            "dtime": __import__("datetime").time,
            "KOR_HOLIDAYS": set(),
            "_market_regime_confirmation_progress": lambda *_args, **_kwargs: "• 진입 확인: 테스트",
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        builder = installed["_market_regime_status_message"]
        result = {
            "direction": "NEUTRAL",
            "status": "PARTIAL",
            "score": 0.0,
            "confidence": 60.0,
            "reason": "test",
            "details": {
                "component_scores": {
                    "QQQ": 0.0, "SOXX": None, "VIXY": None,
                },
                "factor_weights": {
                    "QQQ": 33.3333333333,
                    "SOXX": 46.6666666667,
                    "VIXY": 20.0,
                },
                "factor_rows": {},
            },
        }
        now_kst = datetime(
            2026, 12, 3, 22, 37, tzinfo=timezone(timedelta(hours=9))
        )
        message = builder("USA", result, now_kst, include_quality_diagnostics=False)
        self.assertIn("QQQ 나스닥 ETF: 🟡 ", message)
        self.assertIn("SOXX 반도체 ETF: 🟡 ", message)
        self.assertIn("VIXY 변동성 ETF: 🟡 ", message)


    def test_rounded_near_zero_contributions_use_yellow(self):
        namespace = {
            "_safe_float": _safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "PREMARKET",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY"),
            "dtime": __import__("datetime").time,
            "KOR_HOLIDAYS": set(),
            "_market_regime_confirmation_progress": lambda *_args, **_kwargs: "• 진입 확인: 테스트",
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        builder = installed["_market_regime_status_message"]
        result = {
            "direction": "NEUTRAL",
            "status": "READY",
            "score": 0.0,
            "confidence": 60.0,
            "reason": "test",
            "details": {
                "component_scores": {
                    "QQQ": -0.04, "SOXX": 0.04, "VIXY": -0.16,
                },
                "factor_weights": {
                    "QQQ": 33.3333333333,
                    "SOXX": 46.6666666667,
                    "VIXY": 20.0,
                },
                "factor_rows": {},
            },
        }
        now_kst = datetime(
            2026, 12, 4, 22, 37, tzinfo=timezone(timedelta(hours=9))
        )
        message = builder("USA", result, now_kst, include_quality_diagnostics=False)

        self.assertIn("🟡 QQQ 나스닥 ETF: 🟡 -0.0→-0.0", message)
        self.assertIn("🟡 SOXX 반도체 ETF: 🟡 +0.0→+0.0", message)
        self.assertIn("🟡 VIXY 변동성 ETF: 🔴 -0.2→-0.2", message)
        self.assertIn("🟡 USO 원유 ETF: 🟡 N/A | 0%", message)

    def test_price_light_is_independent_and_equal_price_is_yellow(self):
        namespace = {
            "_safe_float": _safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "PREMARKET",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY"),
            "dtime": __import__("datetime").time,
            "KOR_HOLIDAYS": set(),
            "_market_regime_confirmation_progress": lambda *_args, **_kwargs: "• 진입 확인: 테스트",
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        builder = installed["_market_regime_status_message"]
        result = {
            "direction": "NEUTRAL", "status": "READY", "score": -1.0,
            "confidence": 75.0, "reason": "test",
            "details": {
                "component_scores": {"SOXX": 6.0, "VIXY": -20.0},
                "factor_weights": {"SOXX": 50.0, "VIXY": 50.0},
                "factor_rows": {
                    "SOXX": {"raw_signal_score": 6.0, "last_value": 100.0, "previous_close": 100.0},
                    "VIXY": {"raw_signal_score": 20.0, "last_value": 9.0, "previous_close": 10.0},
                },
            },
        }
        now_kst = datetime(2026, 12, 4, 22, 37, tzinfo=timezone(timedelta(hours=9)))
        message = builder("USA", result, now_kst, include_quality_diagnostics=False)
        self.assertIn("🟡 🟡 SOXX 반도체 ETF: 🟢 +6.0→+6.0", message)
        self.assertIn("🟢 🟡 VIXY 변동성 ETF: 🔴 +20.0→-20.0", message)
        self.assertIn("첫째=전일 종가 대비 시장방향 환산 | 둘째=직전 로그 가격 대비 상승·하락", message)

    def test_kor_component_and_us_context_rows_show_matching_traffic_lights(self):
        namespace = {
            "_safe_float": _safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "PREMARKET",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY"),
            "KOR_US_CONTEXT_KEYS": ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"),
            "KOR_US_CONTEXT_DISPLAY_ORDER": ("VIXY", "SOXX", "QQQ", "USO", "IEF", "UUP"),
            "dtime": __import__("datetime").time,
            "KOR_HOLIDAYS": set(),
            "_market_regime_confirmation_progress": lambda *_args, **_kwargs: "• 진입 확인: 테스트",
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        builder = installed["_market_regime_status_message"]
        result = {
            "direction": "NEUTRAL",
            "status": "READY",
            "score": 9.01,
            "confidence": 82.0,
            "reason": "test",
            "details": {
                "component_scores": {
                    "K200F": 24.1, "SAMSUNG": 1.6,
                    "SK_HYNIX": 7.8, "US_MARKET": -12.6,
                    "FOREIGN_FLOW": 6.2, "USDKRW": -3.2,
                },
                "factor_weights": {
                    "K200F": 30.0, "SAMSUNG": 10.0,
                    "SK_HYNIX": 10.0, "US_MARKET": 35.0,
                    "FOREIGN_FLOW": 5.0, "USDKRW": 10.0,
                },
                "factor_rows": {
                    "FOREIGN_FLOW": {"raw_signal_score": 6.2},
                    "USDKRW": {"raw_signal_score": 3.2, "inverse_adjustment": True},
                },
                "us_market_scores": {
                    "QQQ": -5.9, "SOXX": -20.1, "VIXY": -38.0,
                    "USO": 10.7, "IEF": -0.04, "UUP": -0.5,
                },
                "us_market_weights": {
                    "QQQ": 25.0, "SOXX": 35.0, "VIXY": 15.0,
                    "USO": 5.0, "IEF": 10.0, "UUP": 10.0,
                },
                "us_market_effective_weights": {
                    "QQQ": 25.0, "SOXX": 35.0, "VIXY": 15.0,
                    "USO": 5.0, "IEF": 0.4, "UUP": 3.6,
                },
                "effective_factor_weights": {
                    "K200F": 30.0, "SAMSUNG": 6.0, "SK_HYNIX": 10.0,
                    "US_MARKET": 29.4, "FOREIGN_FLOW": 5.0, "USDKRW": 10.0,
                },
                "us_market_rows": {
                    "QQQ": {
                        "proxy_symbol": "QQQ", "raw_signal_score": -5.9,
                        "last_value": 661.17, "previous_close": 672.01,
                        "previous_close_cycle_key": "2026-12-03",
                    },
                    "SOXX": {
                        "proxy_symbol": "SOXX", "raw_signal_score": -20.1,
                        "last_value": 140.34, "previous_close": 147.28,
                        "previous_close_cycle_key": "2026-12-03",
                    },
                    "VIXY": {
                        "proxy_symbol": "VIXY", "raw_signal_score": 38.0,
                        "last_value": 18.73, "previous_close": 18.28,
                        "previous_close_cycle_key": "2026-12-03",
                    },
                    "USO": {
                        "proxy_symbol": "USO", "raw_signal_score": -10.7,
                        "last_value": 137.09, "previous_close": 140.26,
                        "previous_close_cycle_key": "2026-12-03",
                    },
                    "IEF": {
                        "proxy_symbol": "IEF", "raw_signal_score": -0.04,
                        "last_value": 90.39, "previous_close": 90.38,
                        "previous_close_cycle_key": "2026-12-03",
                    },
                    "UUP": {
                        "proxy_symbol": "UUP", "raw_signal_score": 0.5,
                        "last_value": 30.07, "previous_close": 30.04,
                        "previous_close_cycle_key": "2026-12-03",
                    },
                },
            },
        }
        now_kst = datetime(
            2026, 12, 4, 21, 31, tzinfo=timezone(timedelta(hours=9))
        )
        message = builder("KOR", result, now_kst, include_quality_diagnostics=False)

        self.assertNotIn("🟢 유리 / 🔴 불리 / 🟡 중립·미산출", message)

        for expected in (
            "  - 🟢 KOSPI200 선물: +24.1→+24.1 | 30% 반영 +7.23점",
            "  - 🟢 삼성전자: +1.6→+1.6 | 10%(합의 6.0%) 반영 +0.16점",
            "  - 🟢 SK하이닉스: +7.8→+7.8 | 10% 반영 +0.78점",
            "  - 🔴 미국시장 종합: -12.6→-12.6 | 35%(합의 29.4%) 반영 -4.41점",
            "  - 🟢 외국인 선물·현물 수급: +6.2→+6.2 | 5% 반영 +0.31점",
            "  - 🔴 원/달러 환율: +3.2→-3.2 | 10% 반영 -0.32점",
            "  - 🔴 VIXY 변동성 ETF: 🔴 +38.0→-38.0 | 15% 반영 -5.70점 | $18.73 (+2.46%, +$0.45 vs 12/03 $18.28)",
            "  - 🔴 SOXX 반도체 ETF: 🔴 -20.1→-20.1 | 35% 반영 -7.04점 | $140.34 (-4.71%, -$6.94 vs 12/03 $147.28)",
            "  - 🔴 QQQ 나스닥 ETF: 🔴 -5.9→-5.9 | 25% 반영 -1.48점 | $661.17 (-1.61%, -$10.84 vs 12/03 $672.01)",
            "  - 🟢 USO 원유 ETF: 🟢 -10.7→+10.7 | 5% 반영 +0.54점 | $137.09 (-2.26%, -$3.17 vs 12/03 $140.26)",
            "  - 🟢 IEF 미국채 ETF: 🟡 -0.0→-0.0 | 10%(합의 0.4%) 반영 -0.00점 | $90.39 (+0.01%, +$0.01 vs 12/03 $90.38)",
            "  - 🔴 UUP 달러 ETF: 🔴 +0.5→-0.5 | 10%(합의 3.6%) 반영 -0.05점 | $30.07 (+0.10%, +$0.03 vs 12/03 $30.04)",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, message)

        us_detail_markers = (
            "VIXY 변동성 ETF:",
            "SOXX 반도체 ETF:",
            "QQQ 나스닥 ETF:",
            "USO 원유 ETF:",
            "IEF 미국채 ETF:",
            "UUP 달러 ETF:",
        )
        positions = [message.index(marker) for marker in us_detail_markers]
        self.assertEqual(
            positions, sorted(positions),
            "KOR embedded U.S. ETF rows must match USA display order",
        )
        self.assertNotIn("🟢 유리 / 🔴 불리 / 🟡 중립·미산출", message)
        self.assertIn("  - 시장방향 역방향 보정: VIXY·USO·UUP (IEF는 정방향)", message)

    def test_vixy_rising_raw_risk_signal_becomes_negative_market_contribution(self):
        from forecast_engine import _factor_signal

        now_ts = 1_800_000_000.0

        def snapshot(trend_score, change):
            return {
                "last": 18.32,
                "timestamp": now_ts - 60.0,
                "age_sec": 60.0,
                "source": "KIS OpenAPI",
                "source_frequency": "1m",
                "trend": {
                    "ready": True,
                    "trend_score": trend_score,
                    "five_minute_bars": 12,
                    "required_bars": 10,
                },
                "trend_score": trend_score,
                "change_1m_pct": change * 0.5,
                "change_5m_pct": change,
                "change_15m_pct": change * 1.5,
            }

        rising_signal, rising_row, rising_reason = _factor_signal(
            "VIXY",
            snapshot(30.0, 0.25),
            now_ts=now_ts,
            max_age_sec=None,
            enforce_freshness=False,
            allow_trend_only=True,
        )
        falling_signal, falling_row, falling_reason = _factor_signal(
            "VIXY",
            snapshot(-30.0, -0.25),
            now_ts=now_ts,
            max_age_sec=None,
            enforce_freshness=False,
            allow_trend_only=True,
        )

        self.assertEqual(rising_reason, "")
        self.assertEqual(falling_reason, "")
        self.assertGreater(rising_row["raw_signal_score"], 0.0)
        self.assertLess(rising_signal, 0.0)
        self.assertLess(rising_row["score"], 0.0)
        self.assertTrue(rising_row["inverse_adjustment"])
        self.assertLess(falling_row["raw_signal_score"], 0.0)
        self.assertGreater(falling_signal, 0.0)
        self.assertGreater(falling_row["score"], 0.0)
        self.assertTrue(falling_row["inverse_adjustment"])

    def test_adverse_vixy_contribution_is_red_even_when_raw_quote_is_up(self):
        namespace = {
            "_safe_float": _safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "DAY",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY"),
            "dtime": __import__("datetime").time,
            "KOR_HOLIDAYS": set(),
            "_market_regime_confirmation_progress": lambda *_args, **_kwargs: "• 진입 확인: 테스트",
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        builder = installed["_market_regime_status_message"]
        result = {
            "direction": "NEUTRAL",
            "status": "PARTIAL",
            "score": -4.0,
            "confidence": 77.0,
            "reason": "test",
            "details": {
                "component_scores": {"VIXY": -47.3},
                "factor_weights": {"VIXY": 20.0},
                "factor_rows": {
                    "VIXY": {
                        "raw_signal_score": 47.3,
                        "inverse_adjustment": True,
                        "last_value": 18.32,
                        "previous_close": 18.28,
                        "previous_close_cycle_key": "2026-12-03",
                    }
                },
            },
        }
        now_kst = datetime(
            2026, 12, 4, 10, 12, tzinfo=timezone(timedelta(hours=9))
        )
        message = builder("USA", result, now_kst, include_quality_diagnostics=False)

        self.assertNotIn("🟢 유리 / 🔴 불리 / 🟡 중립·미산출", message)
        self.assertIn("🔴 🟡 VIXY 변동성 ETF: 🔴 +47.3→-47.3 | 20% 반영", message)
        self.assertIn("$18.32 (+0.22%, +$0.04 vs 12/03 $18.28)", message)


if __name__ == "__main__":
    unittest.main()

[executed on device: Minion-2.local (d1dbae32-33e0-4961-956a-171b60460776)]