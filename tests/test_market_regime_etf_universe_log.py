"""File-log-only ETF universe diagnostics for KOR and USA."""
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

import market_regime_runtime as runtime


class MarketRegimeEtfUniverseLogTests(unittest.TestCase):
    def _namespace(self, logs=None):
        return {
            "log_to_file": (logs if logs is not None else []).append,
            "LIVE_CONFIG": {},
            "_as_kst_datetime": lambda value=None: value or datetime(
                2026, 12, 21, 12, 1, tzinfo=ZoneInfo("Asia/Seoul")
            ),
        }

    def test_usa_log_lists_all_six_etf_inputs_and_trade_pair(self):
        namespace = self._namespace()
        installed = runtime.install_market_regime_runtime(namespace)
        namespace.update(installed)
        rows = {
            key: {
                "last_value": 100.0, "previous_close": 99.0,
                "freshness_ok": True, "source": "KIS OpenAPI",
                "source_exchange": "NASD", "age_sec": 15.0,
            }
            for key in ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
        }
        result = {
            "status": "READY", "direction": "BULLISH",
            "common_pattern_engine": {"current_price": 35.25},
            "details": {
                "factor_rows": rows,
                "component_scores": {key: 10.0 for key in rows},
                "factor_weights": {
                    "SOXX": 40.0, "VIXY": 25.0, "QQQ": 20.0,
                    "USO": 5.0, "IEF": 5.0, "UUP": 5.0,
                },
            },
        }
        message = installed["_market_regime_etf_universe_log_message"]("USA", result)
        self.assertIn("[USA ETF UNIVERSE]", message)
        for symbol in ("SOXX", "VIXY", "QQQ", "USO", "IEF", "UUP"):
            self.assertIn(symbol, message)
        self.assertIn("USD 100.00", message)
        self.assertIn("+1.01%", message)
        self.assertIn("10.0점", message)
        self.assertIn("40%", message)
        self.assertNotIn("KIS OpenAPI", message)
        self.assertIn("SOXL", message)
        self.assertIn("SOXS", message)

    def test_usa_reference_details_use_kis_last_price_prior_regular_close_and_age(self):
        namespace = self._namespace()
        installed = runtime.install_market_regime_runtime(namespace)
        namespace.update(installed)
        result = {
            "status": "READY",
            "direction": "BEARISH",
            "usa_etf_reference_details": {
                "factor_rows": {
                    "SOXX": {
                        "last": 100.0,
                        "previous_regular_close": 99.0,
                        "age_sec": 30.0,
                    },
                    "VIXY": {
                        "last": 18.5,
                        "previous_regular_close": 19.0,
                        "age_sec": 1200.0,
                    },
                },
                "component_scores": {"SOXX": 12.5, "VIXY": None},
                "factor_weights": {"SOXX": 40.0, "VIXY": 0.0},
            },
            "soxl_reference_price": 35.25,
        }
        message = installed["_market_regime_etf_universe_log_message"]("USA", result)
        self.assertIn("반도체(SOXX)=USD 100.00", message)
        self.assertIn("+1.01%", message)
        self.assertIn("점수=+12.5점", message)
        self.assertIn("가중치=40%", message)
        self.assertIn("신선도=FRESH", message)
        self.assertIn("변동성(VIXY)=USD 18.50", message)
        self.assertIn("신선도=STALE", message)
        self.assertIn("기준 시세=USD 35.25", message)

    def test_usa_quote_freshness_uses_bar_timestamp_not_receive_age(self):
        namespace = self._namespace()
        runtime.install_market_regime_runtime(namespace)
        helper = namespace["_market_regime_usa_etf_quote_age"]
        now = datetime(2026, 12, 21, 12, 1, tzinfo=ZoneInfo("Asia/Seoul"))
        stale_quote = {
            "timestamp": now.timestamp() - 366.0,
            "age_sec": 1.0,  # KIS response was just received, but its quote is old.
        }
        self.assertEqual(helper(stale_quote, now.timestamp()), 366.0)
        self.assertIsNone(helper({"age_sec": 1.0}, now.timestamp()))

    def test_kor_log_restores_original_market_factor_universe(self):
        namespace = self._namespace()
        installed = runtime.install_market_regime_runtime(namespace)
        namespace.update(installed)
        us_rows = {
            key: {
                "last_value": 100.0, "previous_close": 101.0,
                "freshness_ok": False, "source": "KIS OpenAPI",
            }
            for key in ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
        }
        factor_rows = {
            "K200F": {
                "last_value": 520.25, "previous_close": 518.0,
                "freshness_ok": True, "age_sec": 30.0, "source": "KIS OpenAPI",
            },
            "SAMSUNG": {
                "last_value": 121000.0, "previous_close": 120000.0,
                "freshness_ok": True, "age_sec": 30.0, "source": "KIS OpenAPI",
            },
            "SK_HYNIX": {
                "last_value": 580000.0, "previous_close": 575000.0,
                "freshness_ok": True, "age_sec": 30.0, "source": "KIS OpenAPI",
            },
            "FOREIGN_FLOW": {
                "score": 8.0, "age_sec": 60.0,
                "futures_foreign_net_qty": 1200,
                "spot_foreign_net_qty": -3000,
            },
            "USDKRW": {
                "last_value": 1450.0, "previous_close": 1448.0,
                "score": -4.0, "age_sec": 30.0,
                "inverse_adjustment": True, "change_15m_pct": 0.12,
            },
        }
        result = {
            "status": "READY", "direction": "BEARISH",
            "common_pattern_engine": {
                "symbol": "069500", "current_price": 51200.0,
                "bar_source": "069500_SQLITE",
            },
            "details": {
                "factor_rows": factor_rows,
                "component_scores": {
                    "K200F": 12.0, "SAMSUNG": 5.0, "SK_HYNIX": -3.0,
                    "FOREIGN_FLOW": 8.0, "USDKRW": -4.0,
                },
                "factor_weights": {
                    "K200F": 25.0, "SAMSUNG": 10.0, "SK_HYNIX": 10.0,
                    "US_MARKET": 40.0, "FOREIGN_FLOW": 5.0, "USDKRW": 10.0,
                },
                "us_market_rows": us_rows,
                "us_market_scores": {key: -5.0 for key in us_rows},
                "us_market_weights": {
                    "SOXX": 40.0, "VIXY": 25.0, "QQQ": 20.0,
                    "USO": 5.0, "IEF": 5.0, "UUP": 5.0,
                },
            },
        }
        message = installed["_market_regime_etf_universe_log_message"]("KOR", result)
        self.assertIn("[KOR MARKET UNIVERSE]", message)
        self.assertIn("KOSPI200 선물(K200F)=KRW 520.25", message)
        self.assertIn("삼성전자(SAMSUNG)=KRW 121,000", message)
        self.assertIn("SK하이닉스(SK_HYNIX)=KRW 580,000", message)
        self.assertIn("미국시장 참고 ETF 6종 (국장 종합 가중치=40.0%", message)
        self.assertIn("미국시장 내 비중=40.0%", message)
        self.assertIn("외국인 선물·현물 수급(FOREIGN_FLOW)", message)
        self.assertIn("선물순매수=+1,200계약", message)
        self.assertIn("현물순매수=-3,000주", message)
        self.assertIn("원/달러 환율(USDKRW)=KRW/USD 1,450.00", message)
        self.assertIn("15분변화=+0.120%", message)
        self.assertIn("KODEX 200(069500) BUY", message)
        self.assertIn("KODEX 인버스(114800) BUY", message)
        for symbol in ("VIXY", "SOXX", "QQQ", "USO", "IEF", "UUP"):
            self.assertIn(symbol, message)
        self.assertNotIn("국장 방향 기준 ETF", message)
        self.assertNotIn("KIS OpenAPI", message)
        self.assertNotIn("출처=", message)

    def test_change_lights_and_source_is_omitted(self):
        namespace = self._namespace()
        installed = runtime.install_market_regime_runtime(namespace)
        namespace.update(installed)
        rows = {
            "VIXY": {"last_value": 18.54, "previous_close": 19.48, "freshness_ok": False, "source": "KIS OpenAPI per-symbol SQLite"},
            "SOXX": {"last_value": 148.49, "previous_close": 148.74, "freshness_ok": True, "source": "KIS OpenAPI per-symbol SQLite"},
            "QQQ": {"last_value": 678.60, "previous_close": 667.52, "freshness_ok": True, "source": "KIS OpenAPI per-symbol SQLite"},
            "USO": {"last_value": 137.00, "previous_close": 135.97, "freshness_ok": True, "source": "KIS OpenAPI per-symbol SQLite"},
            "IEF": {"last_value": 90.96, "previous_close": 91.14, "freshness_ok": True, "source": "KIS OpenAPI per-symbol SQLite"},
            "UUP": {"last_value": 30.56, "previous_close": 30.34, "freshness_ok": True, "source": "KIS OpenAPI per-symbol SQLite"},
        }
        result = {"status": "READY", "direction": "WAIT", "details": {
            "us_market_rows": rows,
            "us_market_scores": {
                "VIXY": 4.0, "SOXX": -4.0, "QQQ": 4.0,
                "USO": -4.0, "IEF": -4.0, "UUP": -4.0,
            },
            "us_market_weights": {},
        }}
        message = installed["_market_regime_etf_universe_log_message"]("KOR", result)
        self.assertIn("🟢 전일대비=-4.83% | 🟢 점수=+4.0점", message)
        self.assertIn("🔴 전일대비=-0.17% | 🔴 점수=-4.0점", message)
        self.assertIn("🟢 전일대비=+1.66% | 🟢 점수=+4.0점", message)
        self.assertIn("🔴 전일대비=+0.76% | 🔴 점수=-4.0점", message)
        self.assertIn("🔴 전일대비=-0.20% | 🔴 점수=-4.0점", message)
        self.assertIn("🔴 전일대비=+0.73% | 🔴 점수=-4.0점", message)
        self.assertNotIn("출처=", message)
        self.assertNotIn("KIS OpenAPI", message)

    def test_snapshot_logger_is_throttled_per_market_to_three_minute_buckets(self):
        logs = []
        namespace = self._namespace(logs)
        namespace["log_to_file"] = logs.append
        installed = runtime.install_market_regime_runtime(namespace)
        namespace.update(installed)
        logger = installed["_market_regime_log_etf_universe_snapshot"]
        result = {"status": "DATA_WAIT", "direction": "WAIT"}
        first = datetime(2026, 12, 21, 12, 1, tzinfo=ZoneInfo("Asia/Seoul"))
        same_bucket = datetime(2026, 12, 21, 12, 2, tzinfo=ZoneInfo("Asia/Seoul"))
        next_bucket = datetime(2026, 12, 21, 12, 3, tzinfo=ZoneInfo("Asia/Seoul"))
        self.assertTrue(logger("USA", result, first))
        self.assertFalse(logger("USA", result, same_bucket))
        self.assertTrue(logger("USA", result, next_bucket))
        self.assertTrue(logger("KOR", result, same_bucket))
        self.assertEqual(len(logs), 3)
        self.assertEqual(sum("[USA ETF UNIVERSE]" in item for item in logs), 2)
        self.assertEqual(sum("[KOR MARKET UNIVERSE]" in item for item in logs), 1)


if __name__ == "__main__":
    unittest.main()
