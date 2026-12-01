"""Regression tests for USA constituent scoring and KOR US-market context."""
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from unittest.mock import Mock, patch

import market_regime_strategy as strategy


class MarketRegimeScoringTests(unittest.TestCase):
    @staticmethod
    def snapshot(day=1.0, intraday=0.4, age=30.0, timestamp=1_795_000_000):
        return {
            "last": 100.0,
            "previous_close": 99.0,
            "day_change_pct": day,
            "change_5m_pct": intraday,
            "change_15m_pct": intraday,
            "volume_ratio_20": 1.0,
            "trend_score": 65.0 if day >= 0 else -65.0,
            "trend_direction": "BULLISH" if day >= 0 else "BEARISH",
            "timestamp": timestamp,
            "age_sec": age,
        }

    def test_usa_50_30_20_profile_uses_nq_as_reference_only(self):
        snap = self.snapshot()
        macro = {
            "US10Y": {**snap, "last": 4.1, "previous_close": 4.0},
            "VIX": {**snap, "day_change_pct": -6.0, "change_15m_pct": -1.0},
            "NQ": snap,
        }
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 100.0},
            "components": {"AAA": snap},
            "reference": {"SOXX": snap},
            "macro": macro,
            "errors": {},
        }, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_component_coverage": 0.80,
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })
        self.assertEqual(result["status"], "READY")
        self.assertIn("NQ", result["reference_macro_scores"])
        self.assertNotIn("NQ", result["macro_scores"])
        effective_macro_weights = result["macro_effective_weights"]
        expected_coverage = effective_macro_weights["US10Y"] + effective_macro_weights["VIX"]
        self.assertAlmostEqual(result["macro_coverage_points"], expected_coverage, places=1)
        expected_macro = sum(
            effective_macro_weights[key] * result["macro_scores"][key]
            for key in effective_macro_weights
        ) / sum(effective_macro_weights.values()) * 100.0
        self.assertAlmostEqual(result["macro_score"], expected_macro, places=1)
        self.assertAlmostEqual(effective_macro_weights["VIX"],
                               effective_macro_weights["US10Y"], places=2)
        self.assertIn("DXY", result["macro_scores"])
        self.assertIn("WTI", result["macro_scores"])
        self.assertEqual(
            set(result["data_diagnostics"]["macro"]["imputed_keys"]),
            {"DXY", "WTI"},
        )


    def test_v18_relative_weights_tilt_usa_constituents_and_macro_without_changing_group_budgets(self):
        base = self.snapshot()
        components = {
            "AAA": {**base, "trend_score": 10.0},
            "NVDA": {**base, "trend_score": 80.0},
            "MU": {**base, "trend_score": -40.0},
        }
        macro = {
            "US10Y": {**base, "trend_score": 20.0, "proxy_symbol": "IEF"},
            "VIX": {**base, "trend_score": -30.0, "proxy_symbol": "VIXY"},
        }
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 50.0, "NVDA": 25.0, "MU": 25.0},
            "components": components,
            "reference": {"SOXX": base},
            "macro": macro,
            "errors": {},
        }, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_component_coverage": 0.80,
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })

        self.assertAlmostEqual(result["soxx_weight"], 50.0, places=2)
        self.assertAlmostEqual(result["constituent_weight"], 30.0, places=2)
        rows = {row["ticker"]: row for row in result["component_scores_by_ticker"]}
        self.assertAlmostEqual(sum(row["weight_pct"] for row in rows.values()), 100.0, places=1)
        self.assertGreater(rows["NVDA"]["weight_pct"], rows["NVDA"]["issuer_weight_pct"])
        self.assertEqual(rows["NVDA"]["v18_multiplier"], 2.0)
        self.assertEqual(rows["MU"]["v18_multiplier"], 1.5)
        self.assertAlmostEqual(result["macro_effective_weights"]["VIX"],
                               result["macro_effective_weights"]["US10Y"], places=2)
        self.assertAlmostEqual(sum(result["macro_effective_weights"].values()), 20.0, places=2)

    def test_partial_component_coverage_is_filled_with_available_weighted_mean(self):
        snap = self.snapshot()
        macro = {
            "US10Y": {**snap, "last": 4.1, "previous_close": 4.0},
            "VIX": {**snap, "day_change_pct": -6.0, "change_15m_pct": -1.0},
        }
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 40.0, "BBB": 30.0, "CCC": 30.0},
            "components": {"AAA": snap},
            "reference": {"SOXX": snap},
            "macro": macro,
            "errors": {"BBB": "timeout", "CCC": "chart empty"},
        }, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_component_coverage": 0.80,
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })

        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertIsNone(result["score"])
        self.assertIsNotNone(result["provisional_score"])
        self.assertEqual(result["component_coverage_pct"], 40.0)
        self.assertIn("방향 판정은 보류", result["reason"])
        component_diag = result["data_diagnostics"]["component"]
        self.assertEqual(component_diag["imputed_count"], 2)
        self.assertEqual(component_diag["imputed_tickers"], ["BBB", "CCC"])
        self.assertAlmostEqual(component_diag["imputed_mean_score"], 65.0, places=2)
        imputed_rows = {
            row["ticker"]: row
            for row in result["component_scores_by_ticker"]
            if row["imputed"]
        }
        self.assertEqual(set(imputed_rows), {"BBB", "CCC"})
        self.assertIn("참고용 가용 종목 가중평균", result["reason"])
        self.assertEqual(
            result["data_diagnostics"]["component"]["missing_details"][0]["fetch_error"],
            "timeout",
        )


    def test_v18_constituent_tilts_do_not_change_original_data_coverage_gate(self):
        snap = self.snapshot()
        base = {
            "weights": {"AAA": 50.0, "NVDA": 25.0, "MU": 25.0},
            "components": {"NVDA": snap, "MU": snap},
            "reference": {"SOXX": snap},
            "macro": {
                "US10Y": {**snap, "proxy_symbol": "IEF"},
                "VIX": {**snap, "proxy_symbol": "VIXY"},
            },
            "errors": {},
        }
        result = strategy.score_usa_market_regime(base, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "min_component_count": 2,
            "min_component_coverage": 0.80,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["component_coverage_pct"], 50.0)
        self.assertEqual(result["data_diagnostics"]["component"]["coverage_pct"], 50.0)
        self.assertGreater(
            result["data_diagnostics"]["component"]["effective_weight_coverage_pct"],
            50.0,
        )

    def test_component_imputation_requires_at_least_configured_real_sample_count(self):
        snap = self.snapshot()
        macro = {
            "US10Y": {**snap, "trend_score": 25.0},
            "VIX": {**snap, "trend_score": -30.0},
        }
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 20.0, "BBB": 20.0, "CCC": 20.0, "DDD": 20.0, "EEE": 20.0},
            "components": {"AAA": snap, "BBB": snap},
            "reference": {"SOXX": snap},
            "macro": macro,
            "errors": {"CCC": "timeout", "DDD": "timeout", "EEE": "timeout"},
            "off_session": True,
        }, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "min_component_count": 5,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["data_diagnostics"]["component"]["available_count"], 2)
        self.assertEqual(result["data_diagnostics"]["component"]["min_required_count"], 5)
        self.assertIn("실제 수집 2/5개", result["reason"])

    def test_required_macro_absence_stays_wait_and_exposes_diagnostics(self):
        snap = self.snapshot()
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 100.0},
            "components": {"AAA": snap},
            "reference": {"SOXX": snap},
            "macro": {"VIX": snap},
            "errors": {"US10Y": "Yahoo HTTP 503"},
        }, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })

        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertFalse(result["required_macro_ready"])
        self.assertEqual(result["data_diagnostics"]["macro"]["required_missing"], ["US10Y"])
        self.assertIn("US10Y", result["reason"])
        self.assertIn("Yahoo HTTP 503", result["data_diagnostics"]["fetch_errors"]["US10Y"])

    def test_fred_vix_fallback_builds_daily_close_trend_snapshot(self):
        first_date = datetime(2026, 1, 1)
        rows = ["observation_date,VIXCLS"]
        for index in range(80):
            observation_date = (first_date + timedelta(days=index)).strftime("%Y-%m-%d")
            rows.append(f"{observation_date},{18.0 + index * 0.12:.2f}")
        response = Mock()
        response.text = "\n".join(rows)
        response.raise_for_status.return_value = None
        now_ts = datetime(2026, 3, 25, 22, 0, tzinfo=timezone.utc).timestamp()

        with patch.object(strategy.requests, "get", return_value=response):
            snapshot = strategy._fetch_fred_daily_snapshot(
                "VIXCLS", now_ts=now_ts, lookback_days=220
            )

        self.assertEqual(snapshot["source"], "FRED/VIXCLS")
        self.assertEqual(snapshot["source_frequency"], "1d")
        self.assertEqual(snapshot["completed_bars"], 80)
        self.assertEqual(snapshot["last"], 27.48)
        self.assertIsNotNone(snapshot["trend_score"])
        self.assertGreater(snapshot["age_sec"], 0)

    def test_critical_vix_falls_back_to_fred_after_both_yahoo_hosts_fail(self):
        fred_snapshot = {
            "last": 22.4, "trend_score": 35.0, "source": "FRED/VIXCLS",
            "source_frequency": "1d", "data_date": "2026-11-27",
        }
        with patch.object(
            strategy, "fetch_yahoo_intraday_snapshot",
            side_effect=ConnectionError("primary unavailable"),
        ), patch.object(
            strategy, "_fetch_yahoo_backup_intraday_snapshot",
            side_effect=TimeoutError("backup unavailable"),
        ), patch.object(
            strategy, "_fetch_fred_daily_snapshot",
            return_value=dict(fred_snapshot),
        ):
            result = strategy._fetch_critical_macro_snapshot(
                "VIX", "^VIX", now_ts=1_795_000_100, range_period="1d"
            )

        self.assertEqual(result["source"], "FRED/VIXCLS")
        self.assertEqual(result["source_frequency"], "1d")
        self.assertIn("primary unavailable", result["fallback_reason"])
        self.assertIn("backup unavailable", result["fallback_reason"])

    def test_stockdata_vix_intraday_is_used_before_fred_when_key_is_available(self):
        stockdata_snapshot = {
            "last": 21.7, "trend_score": -32.0, "source": "StockData/API",
            "source_frequency": "1m", "source_delay_minutes": 15,
            "age_sec": 60.0,
            "trend": {"ready": True, "trend_score": -32.0, "five_minute_bars": 60, "required_bars": 10},
        }
        with patch.object(
            strategy, "fetch_yahoo_intraday_snapshot",
        ) as yahoo, patch.object(
            strategy, "_fetch_yahoo_backup_intraday_snapshot",
        ) as yahoo_backup, patch.object(
            strategy, "_fetch_stockdata_intraday_snapshot",
            return_value=dict(stockdata_snapshot),
        ) as stockdata, patch.object(
            strategy, "_fetch_fred_daily_snapshot",
        ) as fred:
            result = strategy._fetch_critical_macro_snapshot(
                "VIX", "^VIX", now_ts=1_795_000_100,
                range_period="1d", provider_api_key="test-api-key",
            )

        stockdata.assert_called_once()
        yahoo.assert_not_called()
        yahoo_backup.assert_not_called()
        fred.assert_not_called()
        self.assertEqual(result["source"], "StockData/API")
        self.assertEqual(result["source_delay_minutes"], 15)
        self.assertFalse(result.get("fallback_reason"))

    def test_critical_vix_reports_all_provider_failures(self):
        with patch.object(
            strategy, "fetch_yahoo_intraday_snapshot",
            side_effect=ConnectionError("primary unavailable"),
        ), patch.object(
            strategy, "_fetch_yahoo_backup_intraday_snapshot",
            side_effect=TimeoutError("backup unavailable"),
        ), patch.object(
            strategy, "_fetch_fred_daily_snapshot",
            side_effect=ValueError("FRED unavailable"),
        ):
            with self.assertRaisesRegex(RuntimeError, "VIX 모든 데이터 공급자 실패"):
                strategy._fetch_critical_macro_snapshot(
                    "VIX", "^VIX", now_ts=1_795_000_100, range_period="1d"
                )



    def test_ief_proxy_reverses_the_raw_ten_year_yield_sign(self):
        self.assertGreater(
            strategy._macro_score("US10Y", {"trend_score": 40.0, "proxy_symbol": "IEF"}),
            0.0,
        )
        self.assertLess(
            strategy._macro_score("US10Y", {"trend_score": 40.0}),
            0.0,
        )

    def test_vixy_proxy_is_trend_only_and_never_uses_spot_vix_term_override(self):
        risk = strategy.analyze_vix_risk(
            {
                "last": 35.0, "trend_score": 75.0, "age_sec": 15.0,
                "day_change_pct": 35.0, "change_60m_pct": 30.0,
                "distance_from_session_high_pct": -1.0,
                "symbol": "VIXY", "proxy_symbol": "VIXY",
            },
            {"last": 20.0, "age_sec": 15.0},
        )
        self.assertTrue(risk["available"])
        self.assertEqual(risk["level"], "PROXY_ONLY")
        self.assertFalse(risk["warning"])
        self.assertFalse(risk["confirmed"])
        self.assertFalse(risk["risk_off"])
        self.assertIn("VIXY", risk["reason"])



    def test_usa_ief_and_vixy_macro_proxies_are_accepted_from_kis_without_external_fetch(self):
        snap = self.snapshot()
        snap["source"] = "KIS OpenAPI"
        snap["source_frequency"] = "5m"
        snap["trend"] = {
            "ready": True, "trend_score": 20.0,
            "five_minute_bars": 60, "required_bars": 10,
        }
        kis_payload = {
            "components": {},
            "reference": {"SOXX": dict(snap), "SOX": dict(snap)},
            "macro": {
                "US10Y": {**snap, "symbol": "IEF", "proxy_symbol": "IEF", "proxy_for": "US10Y"},
                "VIX": {**snap, "symbol": "VIXY", "proxy_symbol": "VIXY", "proxy_for": "VIX"},
            },
            "errors": {},
        }
        with patch.object(
            strategy, "fetch_soxx_constituents",
            return_value=({"AAA": 100.0}, "2026-12-01"),
        ), patch.object(
            strategy, "_fetch_intraday_snapshot_with_fallbacks",
            return_value={**snap, "source": "Yahoo Finance"},
        ) as fallback, patch.object(
            strategy, "fetch_yahoo_daily_closes",
        ) as daily:
            result = strategy.fetch_usa_market_snapshot(
                now_ts=1_795_000_100.0,
                range_period="5d",
                kis_snapshot_fetcher=lambda **kwargs: kis_payload,
                provider_keys={
                    "databento_api_key": "db-test",
                    "alpaca_api_key": "alpaca-test",
                    "alpaca_api_secret": "secret-test",
                    "twelve_data_api_key": "twelve-test",
                },
            )
        called_symbols = {call.args[0] for call in fallback.call_args_list}
        self.assertNotIn("IEF", called_symbols)
        self.assertNotIn("VIXY", called_symbols)
        self.assertEqual(result["macro"]["US10Y"]["source"], "KIS OpenAPI")
        self.assertEqual(result["macro"]["US10Y"]["proxy_symbol"], "IEF")
        self.assertEqual(result["macro"]["VIX"]["source"], "KIS OpenAPI")
        self.assertEqual(result["macro"]["VIX"]["proxy_symbol"], "VIXY")
        daily.assert_not_called()

    def test_stock_and_etf_fallback_apis_skip_index_future_and_fx_symbols(self):
        yahoo_snapshot = {
            **self.snapshot(),
            "source": "Yahoo Finance",
            "trend": {"ready": True, "trend_score": 20.0,
                      "five_minute_bars": 60, "required_bars": 10},
        }
        for symbol, key in (("^SOX", "SOX"), ("NQ=F", "NQ"), ("CL=F", "WTI"), ("DX-Y.NYB", "DXY")):
            with self.subTest(symbol=symbol), patch.object(
                strategy, "_fetch_alpaca_intraday_snapshot",
            ) as alpaca, patch.object(
                strategy, "_fetch_twelvedata_intraday_snapshot",
            ) as twelve, patch.object(
                strategy, "fetch_yahoo_intraday_snapshot",
                return_value=dict(yahoo_snapshot),
            ):
                strategy._fetch_intraday_snapshot_with_fallbacks(
                    symbol, key, now_ts=1_795_000_100.0,
                    range_period="5d",
                    provider_keys={
                        "alpaca_api_key": "alpaca-test",
                        "alpaca_api_secret": "secret-test",
                        "twelve_data_api_key": "twelve-test",
                    },
                )
                alpaca.assert_not_called()
                twelve.assert_not_called()

    def test_ief_vixy_use_same_symbol_external_fallback_when_kis_history_is_incomplete(self):
        kis_partial = {
            "source": "KIS OpenAPI",
            "source_frequency": "5m",
            "age_sec": 30.0,
            "trend_score": None,
            "trend": {
                "ready": False, "trend_score": None,
                "five_minute_bars": 6, "required_bars": 10,
                "reason": "5분 추세 분석 데이터 부족(6/10)",
            },
        }
        for symbol, key in (("IEF", "US10Y"), ("VIXY", "VIX")):
            yahoo_snapshot = {
                "last": 100.0,
                "age_sec": 15.0,
                "trend_score": 32.0,
                "source": "Yahoo Finance",
                "source_frequency": "1m",
                "trend": {
                    "ready": True, "trend_score": 32.0,
                    "five_minute_bars": 60, "required_bars": 10,
                },
            }
            with self.subTest(symbol=symbol), patch.object(
                strategy, "fetch_yahoo_intraday_snapshot",
                return_value=dict(yahoo_snapshot),
            ) as yahoo, patch.object(
                strategy, "_fetch_yahoo_backup_intraday_snapshot",
            ) as yahoo_backup:
                result = strategy._fetch_intraday_snapshot_with_fallbacks(
                    symbol, key, now_ts=1_795_000_100.0,
                    range_period="5d", prior_snapshot=dict(kis_partial),
                )
            yahoo.assert_called_once()
            yahoo_backup.assert_not_called()
            self.assertEqual(result["source"], "Yahoo Finance")
            self.assertEqual(result["symbol"], symbol)
            self.assertEqual(result["proxy_symbol"], symbol)
            self.assertEqual(result["proxy_for"], key)
            self.assertIn("KIS OpenAPI", result["fallback_reason"])
            self.assertIn("6/10", result["fallback_reason"])

    def test_usa_snapshot_schedules_same_symbol_fallback_for_missing_ief_vixy(self):
        kis_partial = {
            "source": "KIS OpenAPI",
            "source_frequency": "5m",
            "age_sec": 30.0,
            "trend_score": None,
            "trend": {
                "ready": False, "trend_score": None,
                "five_minute_bars": 6, "required_bars": 10,
                "reason": "5분 추세 분석 데이터 부족(6/10)",
            },
        }
        kis_payload = {
            "components": {},
            "reference": {},
            "macro": {
                "US10Y": {**kis_partial, "symbol": "IEF", "proxy_symbol": "IEF"},
                "VIX": {**kis_partial, "symbol": "VIXY", "proxy_symbol": "VIXY"},
            },
            "errors": {},
        }
        calls = []

        def fallback(symbol, key, **kwargs):
            calls.append((symbol, key, kwargs))
            if (symbol, key) not in {("IEF", "US10Y"), ("VIXY", "VIX")}:
                raise RuntimeError("non-proxy fallback intentionally omitted in this test")
            return {
                "last": 100.0,
                "age_sec": 15.0,
                "trend_score": 32.0,
                "source": "Yahoo Finance",
                "source_frequency": "1m",
                "symbol": symbol,
                "source_symbol": symbol,
                "proxy_symbol": symbol,
                "proxy_for": key,
                "trend": {
                    "ready": True, "trend_score": 32.0,
                    "five_minute_bars": 60, "required_bars": 10,
                },
            }

        with patch.object(
            strategy, "fetch_soxx_constituents",
            return_value=({}, "2026-12-01"),
        ), patch.object(
            strategy, "_fetch_intraday_snapshot_with_fallbacks",
            side_effect=fallback,
        ):
            result = strategy.fetch_usa_market_snapshot(
                now_ts=1_795_000_100.0,
                max_workers=1,
                kis_snapshot_fetcher=lambda **kwargs: kis_payload,
            )

        scheduled = {(symbol, key) for symbol, key, _ in calls}
        self.assertIn(("IEF", "US10Y"), scheduled)
        self.assertIn(("VIXY", "VIX"), scheduled)
        self.assertEqual(result["macro"]["US10Y"]["source"], "Yahoo Finance")
        self.assertEqual(result["macro"]["US10Y"]["proxy_symbol"], "IEF")
        self.assertEqual(result["macro"]["VIX"]["source"], "Yahoo Finance")
        self.assertEqual(result["macro"]["VIX"]["proxy_symbol"], "VIXY")
        self.assertIn("FALLBACK:US10Y", result["kis_errors"])
        self.assertIn("FALLBACK:VIX", result["kis_errors"])
        self.assertFalse(result["source_health"]["kis_ief"])
        self.assertFalse(result["source_health"]["kis_vix"])

    def test_kor_us_market_context_uses_kis_for_ief_vixy_only(self):
        kis_macro = {
            "macro": {
                "US10Y": {**self.snapshot(), "symbol": "IEF",
                           "proxy_symbol": "IEF", "source": "KIS OpenAPI"},
                "VIX": {**self.snapshot(), "symbol": "VIXY",
                        "proxy_symbol": "VIXY", "source": "KIS OpenAPI"},
            },
            "errors": {},
        }
        with patch.object(
            strategy, "_fetch_intraday_snapshot_with_fallbacks",
            return_value={**self.snapshot(), "source": "Yahoo Finance"},
        ) as fallback:
            result = strategy.fetch_kor_us_market_snapshot(
                now_ts=1_795_000_100.0,
                kis_macro_snapshot_fetcher=lambda **kwargs: kis_macro,
            )
        called_symbols = {call.args[0] for call in fallback.call_args_list}
        self.assertNotIn("IEF", called_symbols)
        self.assertNotIn("VIXY", called_symbols)
        self.assertEqual(result["US10Y"]["source"], "KIS OpenAPI")
        self.assertEqual(result["VIX"]["source"], "KIS OpenAPI")

    def test_sndk_substitution_replaces_skhy_and_keeps_official_sndk_weight(self):
        replaced = strategy._apply_sndk_substitution({"AMD": 9.1, "SKHY": 2.80})
        self.assertNotIn("SKHY", replaced)
        self.assertEqual(replaced["SNDK"], 2.80)

        existing_sndk = strategy._apply_sndk_substitution({
            "AMD": 9.1, "SKHY": 2.80, "SNDK": 3.10,
        })
        self.assertNotIn("SKHY", existing_sndk)
        self.assertEqual(existing_sndk["SNDK"], 3.10)

        fallback = strategy._apply_sndk_substitution({"AMD": 9.1})
        self.assertEqual(fallback["SNDK"], 2.80)

    def test_fred_daily_macro_is_reference_only_during_regular_session(self):
        snap = self.snapshot()
        daily_macro = {
            "US10Y": {**snap, "trend_score": 35.0, "last": 4.2, "age_sec": 10_000,
                      "source": "FRED/DGS10", "source_frequency": "1d"},
            "VIX": {**snap, "trend_score": -42.0, "last": 19.8, "age_sec": 10_000,
                    "source": "FRED/VIXCLS", "source_frequency": "1d"},
        }
        base = {
            "weights": {"AAA": 100.0},
            "components": {"AAA": snap},
            "reference": {"SOXX": snap},
            "macro": daily_macro,
            "errors": {},
        }
        params = {
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        }

        regular_result = strategy.score_usa_market_regime(
            {**base, "off_session": False}, params=params
        )
        self.assertEqual(regular_result["status"], "DATA_WAIT")
        self.assertFalse(regular_result["required_macro_ready"])
        self.assertIn("정규장 실시간 자료 필요", regular_result["reason"])

        off_session_result = strategy.score_usa_market_regime(
            {**base, "off_session": True}, params=params
        )
        self.assertEqual(off_session_result["status"], "READY")
        self.assertTrue(off_session_result["required_macro_ready"])

    def test_off_session_intraday_quotes_older_than_fifteen_minutes_are_rejected(self):
        stale = self.snapshot(age=3600.0)
        result = strategy.score_usa_market_regime({
            "off_session": True,
            "weights": {"AAA": 100.0},
            "components": {"AAA": stale},
            "reference": {"SOXX": stale},
            "macro": {
                "US10Y": stale, "VIX": stale, "DXY": stale, "WTI": stale,
            },
            "errors": {},
        })
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["soxx_data"]["ready"])
        self.assertEqual(result["data_diagnostics"]["component"]["available_count"], 0)
        self.assertEqual(
            result["data_diagnostics"]["freshness"]["intraday_max_age_sec"], 900.0
        )
        self.assertFalse(result["vix_risk"]["available"])


    def test_stockdata_inadequate_history_switches_to_yahoo_until_usable(self):
        insufficient = {
            "source": "StockData/API",
            "source_frequency": "1m",
            "age_sec": 30.0,
            "trend_score": None,
            "trend": {
                "ready": False, "trend_score": None,
                "five_minute_bars": 8, "required_bars": 10,
                "reason": "5m 추세 분석 데이터 부족(8/10)",
            },
        }
        usable = {
            "source": "Yahoo Finance",
            "source_frequency": "1m",
            "age_sec": 20.0,
            "trend_score": 48.0,
            "trend": {
                "ready": True, "trend_score": 48.0,
                "five_minute_bars": 55, "required_bars": 10,
            },
        }
        with patch.object(
            strategy, "_fetch_stockdata_intraday_snapshot",
            return_value=dict(insufficient),
        ) as stockdata, patch.object(
            strategy, "fetch_yahoo_intraday_snapshot",
            return_value=dict(usable),
        ) as yahoo, patch.object(
            strategy, "_fetch_yahoo_backup_intraday_snapshot",
        ) as yahoo_backup:
            result = strategy._fetch_intraday_snapshot_with_fallbacks(
                "TXN", "TXN", now_ts=1_795_000_100.0,
                range_period="5d", provider_api_key="test-api-key",
                trend_analyzer=strategy.analyze_usa_trend,
            )

        stockdata.assert_called_once()
        yahoo.assert_called_once()
        yahoo_backup.assert_not_called()
        self.assertEqual(result["source"], "Yahoo Finance")
        self.assertIn("StockData/API", result["fallback_reason"])
        self.assertIn("8/10", result["fallback_reason"])


    def test_fallback_keeps_kis_partial_when_yahoo_has_fewer_completed_bars(self):
        kis_partial = {
            "source": "KIS OpenAPI",
            "source_frequency": "5m",
            "age_sec": 240.0,
            "trend_score": None,
            "trend": {
                "ready": False, "trend_score": None,
                "five_minute_bars": 8, "required_bars": 10,
                "reason": "5m 추세 분석 데이터 부족(8/10)",
            },
        }
        yahoo_partial = {
            "source": "Yahoo Finance",
            "source_frequency": "1m",
            "age_sec": 30.0,
            "trend_score": None,
            "trend": {
                "ready": False, "trend_score": None,
                "five_minute_bars": 7, "required_bars": 10,
                "reason": "5m 추세 분석 데이터 부족(7/10)",
            },
        }
        backup_partial = {**yahoo_partial, "source": "Yahoo Finance backup"}
        with patch.object(
            strategy, "_fetch_stockdata_intraday_snapshot",
            side_effect=ConnectionError("StockData/API unavailable"),
        ), patch.object(
            strategy, "fetch_yahoo_intraday_snapshot",
            return_value=dict(yahoo_partial),
        ), patch.object(
            strategy, "_fetch_yahoo_backup_intraday_snapshot",
            return_value=dict(backup_partial),
        ):
            result = strategy._fetch_intraday_snapshot_with_fallbacks(
                "TXN", "TXN", now_ts=1_795_000_100.0,
                range_period="5d", provider_api_key="test-api-key",
                trend_analyzer=strategy.analyze_usa_trend,
                prior_snapshot=kis_partial,
            )

        self.assertEqual(result["source"], "KIS OpenAPI (partial)")
        self.assertEqual(result["trend"]["five_minute_bars"], 8)
        self.assertFalse(result["trend"]["ready"])
        self.assertIn("Yahoo Finance", result["fallback_reason"])
        self.assertIn("7/10", result["fallback_reason"])

    def test_fallback_prefers_fresh_kis_soxx_price_over_stale_longer_history(self):
        kis_partial = {
            "last": 123.45,
            "timestamp": 1_795_000_055.0,
            "age_sec": 45.0,
            "source": "KIS OpenAPI",
            "source_frequency": "5m",
            "trend_score": None,
            "trend": {
                "ready": False, "trend_score": None,
                "five_minute_bars": 3, "required_bars": 10,
                "reason": "5분 추세 분석 데이터 부족(3/10)",
            },
        }
        stale_alpaca = {
            "last": 120.10,
            "age_sec": 37297.0,
            "source": "Alpaca/IEX",
            "source_frequency": "1m",
            "trend_score": 35.0,
            "trend": {
                "ready": True, "trend_score": 35.0,
                "five_minute_bars": 60, "required_bars": 10,
            },
        }
        stale_yahoo = {
            **stale_alpaca,
            "source": "Yahoo Finance",
            "age_sec": 38000.0,
        }
        with patch.object(
            strategy, "_fetch_alpaca_intraday_snapshot",
            return_value=dict(stale_alpaca),
        ), patch.object(
            strategy, "_fetch_twelvedata_intraday_snapshot",
            side_effect=ConnectionError("Twelve Data 403"),
        ), patch.object(
            strategy, "fetch_yahoo_intraday_snapshot",
            return_value=dict(stale_yahoo),
        ), patch.object(
            strategy, "_fetch_yahoo_backup_intraday_snapshot",
            return_value={**stale_yahoo, "source": "Yahoo Finance backup"},
        ):
            result = strategy._fetch_intraday_snapshot_with_fallbacks(
                "SOXX", "SOXX", now_ts=1_795_000_100.0,
                range_period="5d", max_age_sec=180.0,
                prior_snapshot=kis_partial,
                provider_keys={
                    "alpaca_api_key": "alpaca-test",
                    "alpaca_api_secret": "secret-test",
                    "twelve_data_api_key": "twelve-test",
                },
            )

        self.assertEqual(result["source"], "KIS OpenAPI (partial)")
        self.assertEqual(result["last"], 123.45)
        self.assertEqual(result["trend"]["five_minute_bars"], 3)
        self.assertFalse(result["trend"]["ready"])
        self.assertIn("Alpaca", result["fallback_reason"])
        self.assertIn("37297s", result["fallback_reason"])

    def test_stockdata_vix_15_minute_delay_is_accounted_for_in_regular_session(self):
        snap = self.snapshot()
        macro = {
            "US10Y": {
                **snap, "trend_score": 20.0, "last": 4.2, "age_sec": 60.0,
                "source": "StockData/API", "source_frequency": "1m",
                "source_delay_minutes": 0,
            },
            "VIX": {
                **snap, "trend_score": -40.0, "last": 21.7, "age_sec": 960.0,
                "source": "StockData/API", "source_frequency": "1m",
                "source_delay_minutes": 15,
            },
        }
        result = strategy.score_usa_market_regime({
            "off_session": False,
            "weights": {"AAA": 100.0},
            "components": {"AAA": snap},
            "reference": {"SOXX": snap},
            "macro": macro,
            "errors": {},
        }, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["required_macro_ready"])
        self.assertEqual(result["macro"]["VIX"]["source"], "StockData/API")
        self.assertEqual(result["macro"]["VIX"]["source_delay_minutes"], 15)

    def test_new_dynamic_soxx_holding_is_classified_as_a_constituent(self):
        snap = self.snapshot()
        with patch.object(
            strategy, "fetch_soxx_constituents",
            return_value=({"NEW_TICKER": 100.0}, "2026-11-30")
        ), patch.object(
            strategy, "fetch_yahoo_intraday_snapshot", return_value=snap
        ) as yahoo_fetch, patch.object(
            strategy, "fetch_yahoo_daily_closes"
        ) as daily_fetch:
            result = strategy.fetch_usa_market_snapshot(now_ts=1_795_000_100)
        self.assertIn("NEW_TICKER", result["components"])
        self.assertTrue(yahoo_fetch.call_args_list)
        for call in yahoo_fetch.call_args_list:
            range_value = call.kwargs.get(
                "range_period", call.args[3] if len(call.args) > 3 else None
            )
            analyzer = call.kwargs.get(
                "trend_analyzer", call.args[4] if len(call.args) > 4 else None
            )
            self.assertEqual(range_value, "5d")
            self.assertIs(analyzer, strategy.analyze_usa_trend)
        self.assertNotIn("NEW_TICKER", result["macro"])
        # VIXY is trend-only: do not synthesize spot-VIX daily/term structure data.
        self.assertNotIn("VIX3M", result["macro"])
        daily_fetch.assert_not_called()

    def test_kor_uses_us_sector_and_nasdaq_futures_context(self):
        stock = self.snapshot()
        us = {
            "SOX": self.snapshot(day=1.8, intraday=0.5, age=20_000),
            "SOXX": self.snapshot(day=1.5, intraday=0.4, age=20_000),
            "NQ": self.snapshot(day=0.7, intraday=0.3, age=25),
            "US10Y": self.snapshot(day=0.1, intraday=0.0, age=20_000),
            "VIX": self.snapshot(day=-3.0, intraday=-0.5, age=20_000),
        }
        result = strategy.score_kor_market_regime(
            market={
                "ready": True, "last_close": 101.0, "vwap": 100.0,
                "opening_range_high": 100.5, "opening_range_low": 99.5,
                "last_three_minute_bar_key": "kbar",
            },
            current_flow={
                "timestamp": 1_795_000_100, "futures_ok": True, "spot_ok": True,
                "futures_foreign_net_qty": 20, "futures_institution_net_qty": 4,
                "spot_foreign_net_qty": 8, "spot_institution_net_qty": 3,
                "program_net_buy_amt": 10,
            },
            previous_flow={
                "timestamp": 1_795_000_040, "futures_foreign_net_qty": 10,
                "futures_institution_net_qty": 2, "spot_foreign_net_qty": 4,
                "spot_institution_net_qty": 1, "program_net_buy_amt": 5,
            },
            fx={
                "status": "READY", "down_stable": True,
                "points": [{"timestamp": 1_795_000_100}],
            },
            bluechips={
                "components": {"SAMSUNG": stock, "SK_HYNIX": stock},
                "us_market": us,
            },
            params={
                "flow_context_weight": 40.0, "samsung_weight": 20.0,
                "hynix_weight": 20.0, "us_market_weight": 20.0,
                "us_market_weights": {"SOX": 8.0, "SOXX": 4.0, "NQ": 4.0, "US10Y": 2.0, "VIX": 2.0},
                "us_market_max_age_sec": 259200.0,
                "us_futures_max_age_sec": 180.0,
                "min_us_market_weight_coverage": 6.0,
                "max_data_age_sec": 180.0,
            },
        )
        self.assertEqual(result["status"], "READY")
        self.assertIn("US_MARKET", result["component_scores"])
        self.assertEqual(result["us_market_coverage_points"], 20.0)
        self.assertIn("SOX", result["us_market_scores"])
        self.assertIn("NQ", result["us_market_scores"])
        self.assertIn("US10Y", result["us_market_scores"])
        self.assertIn("VIX", result["us_market_scores"])

        effective_factors = result["effective_factor_weights"]
        self.assertAlmostEqual(effective_factors["SAMSUNG"], 40.0 * 1.5 / 3.5, places=2)
        self.assertAlmostEqual(effective_factors["SK_HYNIX"], 40.0 * 2.0 / 3.5, places=2)
        self.assertAlmostEqual(sum(result["effective_us_market_weights"].values()), 20.0, places=2)
        self.assertGreater(result["effective_us_market_weights"]["SOXX"],
                           result["effective_us_market_weights"]["SOX"])
        self.assertEqual(result["v18_weighting"]["usdkrw_multiplier"], 1.5)


    def test_kor_us_market_coverage_gate_uses_original_configured_points_after_v18_tilts(self):
        stock = self.snapshot()
        common = {
            "market": {"ready": True},
            "current_flow": {
                "timestamp": 1_795_000_100, "futures_ok": True, "spot_ok": True,
                "futures_foreign_net_qty": 20, "futures_institution_net_qty": 4,
                "spot_foreign_net_qty": 8, "spot_institution_net_qty": 3,
                "program_net_buy_amt": 10,
            },
            "previous_flow": {"timestamp": 1_795_000_040},
            "fx": {"status": "READY"},
            "bluechips": {
                "components": {"SAMSUNG": stock, "SK_HYNIX": stock},
                "us_market": {"SOXX": stock},
            },
            "params": {
                "min_us_market_weight_coverage": 6.0,
                "us_market_weights": {"SOX": 8.0, "SOXX": 4.0, "NQ": 4.0, "US10Y": 2.0, "VIX": 2.0},
            },
        }
        result = strategy.score_kor_market_regime(**common)
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["us_market_coverage_points"], 4.0)
        self.assertGreater(result["effective_us_market_coverage_points"], 6.0)

    def test_kor_waits_when_us_semiconductor_context_is_missing(self):
        stock = self.snapshot()
        result = strategy.score_kor_market_regime(
            market={"ready": True},
            current_flow={"timestamp": 1000, "futures_ok": True, "spot_ok": True},
            previous_flow={"timestamp": 940},
            fx={"status": "READY"},
            bluechips={"components": {"SAMSUNG": stock, "SK_HYNIX": stock}, "us_market": {}},
            params={"max_data_age_sec": 180.0},
        )
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertIn("미국 시장자료 부족", result["reason"])


    def test_component_score_ignores_raw_day_and_intraday_price_changes(self):
        self.assertIsNone(strategy._component_score({
            "day_change_pct": 5.0, "change_15m_pct": 2.0, "age_sec": 10.0,
        }))

    def test_analyze_trend_detects_uptrend_downtrend_and_fast_turn(self):
        rising = [100.0 + index * 0.15 for index in range(100)]
        falling = [120.0 - index * 0.15 for index in range(100)]
        reversal = rising + [rising[-1] - index * 0.55 for index in range(14)]
        self.assertEqual(strategy.analyze_trend(rising)["trend_direction"], "BULLISH")
        self.assertEqual(strategy.analyze_trend(falling)["trend_direction"], "BEARISH")
        self.assertLess(strategy.analyze_trend(reversal)["trend_score"], 0.0)


    def test_five_minute_aggregator_discards_any_bucket_missing_a_one_minute_candle(self):
        base_ts = (1_795_000_000 // 300) * 300
        bars = [
            {
                "timestamp": base_ts + index * 60,
                "close": 100.0 + index * 0.01,
                "high": 100.1 + index * 0.01,
                "low": 99.9 + index * 0.01,
            }
            for index in range(9)
        ]
        candles = strategy._aggregate_usa_five_minute_bars(bars)
        self.assertEqual(len(candles), 1)
        self.assertEqual(candles[0]["minute_count"], 5)
        self.assertEqual(candles[0]["bucket"], base_ts // 300)

    def test_usa_trend_does_not_join_bars_across_a_no_trade_gap(self):
        base_ts = (1_795_000_000 // 300) * 300
        bars = []
        for index in range(60 * 5):
            price = 100.0 + index * 0.01
            bars.append({
                "timestamp": base_ts + index * 60,
                "close": price, "high": price + 0.02, "low": price - 0.02,
            })
        # Only two complete 5m bars exist after a one-hour source gap.
        after_gap = base_ts + 60 * 5 * 60 + 3600
        for index in range(10):
            price = 110.0 + index * 0.01
            bars.append({
                "timestamp": after_gap + index * 60,
                "close": price, "high": price + 0.02, "low": price - 0.02,
            })
        result = strategy.analyze_usa_trend(bars)
        self.assertFalse(result["ready"])
        self.assertEqual(result["five_minute_bars"], 2)
        self.assertEqual(result["required_bars"], 10)


    def test_usa_trend_is_ready_after_ten_completed_five_minute_bars(self):
        base_ts = (1_795_000_000 // 300) * 300
        bars = []
        for index in range(50):
            price = 100.0 + index * 0.03
            bars.append({
                "timestamp": base_ts + index * 60,
                "close": price,
                "high": price + 0.02,
                "low": price - 0.02,
            })

        result = strategy.analyze_usa_trend(bars)

        self.assertTrue(result["ready"])
        self.assertEqual(result["five_minute_bars"], 10)
        self.assertEqual(result["required_bars"], 10)
        self.assertIn("45m", result["horizon_returns_pct"])

    def test_usa_daymarket_premarket_regular_history_is_one_trade_cycle(self):
        kst = ZoneInfo("Asia/Seoul")
        current = datetime(2026, 11, 30, 10, 0, tzinfo=kst)
        end = datetime(2026, 12, 1, 0, 35, tzinfo=kst)
        full_history = []
        index = 0
        while current <= end:
            price = 100.0 + index * 0.01
            full_history.append({
                "timestamp": current.timestamp(),
                "open": price - 0.005,
                "high": price + 0.02,
                "low": price - 0.02,
                "close": price,
                "volume": 1000.0 + index,
            })
            current += timedelta(minutes=5)
            index += 1

        # Simulate BAA DAYMARKET history collected before the exchange handoff.
        daymarket = [
            row for row in full_history
            if datetime.fromtimestamp(row["timestamp"], timezone.utc)
            .astimezone(kst).strftime("%H%M") < "1800"
        ]
        # Simulate NAS/AMS PREMARKET + REGULAR candles collected afterwards.
        premarket_regular = [
            row for row in full_history
            if datetime.fromtimestamp(row["timestamp"], timezone.utc)
            .astimezone(kst).strftime("%H%M") >= "1800"
        ]
        now_ts = datetime(2026, 12, 1, 0, 40, tzinfo=kst).timestamp()

        merged = strategy.merge_usa_market_session_bars(
            daymarket, premarket_regular, now_ts=now_ts
        )

        self.assertEqual(strategy.usa_market_cycle_key(now_ts), "2026-11-30")
        after_market_ts = datetime(2026, 12, 1, 6, 10, tzinfo=kst).timestamp()
        self.assertEqual(strategy.usa_market_cycle_key(after_market_ts), "2026-11-30")
        self.assertEqual(len(merged), len(full_history))
        trend = strategy.analyze_usa_trend(
            merged, input_interval_minutes=5
        )
        self.assertTrue(trend["ready"])
        self.assertEqual(trend["required_bars"], 10)

        # Snapshot quote metadata may contain only the live exchange response;
        # the trend still uses the merged same-cycle candles.
        snapshot = strategy.build_usa_intraday_snapshot_from_bars(
            [full_history[-1]],
            now_ts=now_ts,
            bar_interval_minutes=5,
            source="KIS OpenAPI",
            trend_history_bars=merged,
        )
        self.assertTrue(snapshot["trend"]["ready"])
        self.assertEqual(snapshot["trend_history_bars"], 96)
        self.assertIsNone(snapshot["previous_close"])

    def test_multiday_day_change_uses_previous_regular_session_close_not_chart_range_open(self):
        ny = ZoneInfo("America/New_York")
        stamps = [
            datetime(2026, 11, 25, 15, 59, tzinfo=ny).timestamp(),
            datetime(2026, 11, 27, 12, 59, tzinfo=ny).timestamp(),
            datetime(2026, 11, 30, 8, 30, tzinfo=ny).timestamp(),
        ]
        payload = {
            "chart": {
                "result": [{
                    "meta": {"chartPreviousClose": 90.0},
                    "timestamp": stamps,
                    "indicators": {"quote": [{
                        "close": [96.0, 105.0, 110.0],
                        "volume": [1000.0, 1200.0, 300.0],
                        "high": [96.2, 105.2, 110.2],
                        "low": [95.8, 104.8, 109.8],
                    }]},
                }],
            },
        }
        snapshot = strategy._extract_chart_snapshot(
            payload,
            now_ts=stamps[-1] + 60.0,
            trend_analyzer=lambda closes: {
                "ready": True, "trend_score": 0.0, "trend_direction": "WAIT",
            },
        )
        self.assertEqual(snapshot["previous_close"], 105.0)
        self.assertEqual(snapshot["previous_close_source"], "previous_regular_session_close")
        self.assertAlmostEqual(snapshot["day_change_pct"], (110.0 / 105.0 - 1.0) * 100.0, places=4)

    def test_usa_trend_uses_multi_horizon_structure_not_ema_alignment(self):
        rising_bars = []
        falling_bars = []
        base_ts = 1_795_000_000
        for index in range(600):
            rise = 100.0 + index * 0.01
            if index >= 585:
                rise -= (index - 584) * 0.04  # modest late pullback inside a larger uptrend
            falling = 150.0 - index * 0.01
            stamp = base_ts + index * 60
            rising_bars.append({
                "timestamp": stamp, "close": rise,
                "high": rise + 0.025, "low": rise - 0.025,
            })
            falling_bars.append({
                "timestamp": stamp, "close": falling,
                "high": falling + 0.025, "low": falling - 0.025,
            })

        rising = strategy.analyze_usa_trend(rising_bars)
        falling = strategy.analyze_usa_trend(falling_bars)

        self.assertTrue(rising["ready"])
        self.assertEqual(rising["trend_direction"], "BULLISH")
        self.assertGreater(rising["trend_score"], 18.0)
        self.assertGreater(rising["horizon_returns_pct"]["4h"], 0.0)
        self.assertNotIn("ema20", rising)
        self.assertNotIn("ema50", rising)
        self.assertEqual(falling["trend_direction"], "BEARISH")
        self.assertLess(falling["trend_score"], -18.0)
        self.assertIn("HH/HL", strategy.analyze_usa_trend.__doc__)

    def test_usa_trend_waits_when_five_minute_history_is_too_short(self):
        bars = [
            {
                "timestamp": 1_795_000_000 + index * 60,
                "close": 100.0 + index * 0.01,
                "high": 100.1 + index * 0.01,
                "low": 99.9 + index * 0.01,
            }
            for index in range(45)
        ]
        result = strategy.analyze_usa_trend(bars)
        self.assertFalse(result["ready"])
        self.assertLess(result["five_minute_bars"], 10)
        self.assertIsNone(result["trend_score"])
        self.assertEqual(result["trend_direction"], "WAIT")

    def test_vix_daily_reference_uses_10_day_average_and_20_day_two_sigma_band(self):
        values = [20.0 + index * 0.2 for index in range(20)]
        metrics = strategy._vix_daily_reference_metrics(values)
        self.assertTrue(metrics["ready"])
        self.assertEqual(metrics["daily_bars"], 20)
        self.assertAlmostEqual(metrics["sma10"], sum(values[-10:]) / 10.0, places=4)
        self.assertGreater(metrics["bollinger_upper20"], metrics["bollinger_middle20"])
        self.assertFalse(strategy._vix_daily_reference_metrics(values[:19])["ready"])

    def test_vix_daily_spike_and_backwardation_force_risk_off(self):
        vix = {
            "last": 30.0, "day_change_pct": 28.0,
            "change_60m_pct": 8.0, "change_120m_pct": 12.0,
            "distance_from_session_high_pct": -1.0, "age_sec": 20.0,
            "daily_reference": {
                "ready": True, "sma10": 22.0, "bollinger_upper20": 29.0,
            },
        }
        vix3m = {"last": 25.0, "age_sec": 25.0}
        risk = strategy.analyze_vix_risk(vix, vix3m)
        self.assertEqual(risk["level"], "SPIKE_CONFIRMED")
        self.assertTrue(risk["warning"])
        self.assertTrue(risk["confirmed"])

        faded_daily = strategy.analyze_vix_risk(
            {**vix, "distance_from_session_high_pct": -8.0}, vix3m
        )
        self.assertEqual(faded_daily["level"], "WARNING")
        self.assertTrue(faded_daily["daily_faded_hit"])
        self.assertFalse(faded_daily["risk_off"])
        self.assertGreater(risk["vix_vix3m_ratio"], 1.0)
        self.assertTrue(risk["bollinger_break"])

    def test_vix_intraday_spike_requires_high_retention_and_backwardation(self):
        vix = {
            "last": 26.0, "day_change_pct": 12.0,
            "change_60m_pct": 16.0, "change_120m_pct": 18.0,
            "distance_from_session_high_pct": -2.0, "age_sec": 20.0,
            "daily_reference": {"ready": True, "sma10": 25.0, "bollinger_upper20": 40.0},
        }
        contango = strategy.analyze_vix_risk(vix, {"last": 27.0, "age_sec": 20.0})
        backwardation = strategy.analyze_vix_risk(vix, {"last": 24.0, "age_sec": 20.0})
        self.assertEqual(contango["level"], "WARNING")
        self.assertFalse(contango["risk_off"])
        delayed_term = strategy.analyze_vix_risk(
            vix, {"last": 24.0, "age_sec": 900.0}
        )
        self.assertTrue(delayed_term["term_inverted"])
        self.assertEqual(backwardation["level"], "SPIKE_CONFIRMED")
        self.assertTrue(backwardation["risk_off"])

    def test_vix_intraday_spike_fades_to_warning_when_far_below_session_high(self):
        vix = {
            "last": 24.0, "day_change_pct": 12.0,
            "change_60m_pct": 16.0, "change_120m_pct": 18.0,
            "distance_from_session_high_pct": -9.0, "age_sec": 20.0,
            "daily_reference": {"ready": True, "sma10": 22.0, "bollinger_upper20": 40.0},
        }
        risk = strategy.analyze_vix_risk(vix, {"last": 20.0, "age_sec": 20.0})
        self.assertEqual(risk["level"], "WARNING")
        self.assertFalse(risk["risk_off"])
        self.assertFalse(risk["intraday_spike_hit"])

    def test_vix_risk_off_override_is_independent_of_normal_component_score_readiness(self):
        snap = self.snapshot()
        vix = {
            **snap, "last": 30.0, "day_change_pct": 28.0,
            "distance_from_session_high_pct": -1.0,
            "trend_score": 30.0,
            "daily_reference": {"ready": True, "sma10": 22.0, "bollinger_upper20": 29.0},
        }
        vix3m = {"last": 24.0, "age_sec": 20.0}
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 100.0},
            "components": {},
            "reference": {},
            "macro": {"VIX": vix, "VIX3M": vix3m},
            "errors": {"AAA": "no quote", "US10Y": "missing"},
        }, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "min_component_count": 1,
            "min_component_coverage": 0.80,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["vix_spike_override"])
        self.assertTrue(result["vix_risk"]["risk_off"])
        self.assertLessEqual(result["score"], -35.0)

    def test_vix_warning_blocks_new_soxl_but_does_not_force_soxs(self):
        snap = self.snapshot()
        vix = {
            **snap, "last": 23.6, "day_change_pct": 16.0,
            "trend_score": 65.0,
            "daily_reference": {
                "ready": True, "sma10": 20.0, "bollinger_upper20": 30.0,
            },
        }
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 100.0},
            "components": {"AAA": snap},
            "reference": {"SOXX": snap},
            "macro": {
                "US10Y": snap,
                "VIX": vix,
                "VIX3M": {"last": 26.0, "age_sec": 20.0},
                "DXY": snap,
                "WTI": snap,
            },
            "errors": {},
        }, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "min_component_count": 1,
            "min_component_coverage": 0.80,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "WAIT")
        self.assertTrue(result["vix_risk"]["warning"])
        self.assertFalse(result["vix_risk"]["risk_off"])
        self.assertFalse(result["vix_spike_override"])

    def test_usa_score_requires_direct_soxx_snapshot(self):
        snap = self.snapshot()
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 100.0},
            "components": {"AAA": snap},
            "macro": {
                "US10Y": snap,
                "VIX": snap,
                "DXY": snap,
                "WTI": snap,
            },
            "errors": {},
        }, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertIsNone(result["score"])
        self.assertIn("SOXX 직접 추세 데이터 부족", result["reason"])

    def test_partial_kis_ief_vixy_quotes_remain_visible_while_macro_trend_waits(self):
        good = self.snapshot()
        good["source"] = "KIS OpenAPI"
        good["source_frequency"] = "5m"
        good["trend"] = {"ready": True, "trend_score": 70.0,
                         "five_minute_bars": 60, "required_bars": 10}
        ief = {
            **good, "last": 94.12, "symbol": "IEF", "proxy_symbol": "IEF",
            "source_exchange": "NAS",
            "trend": {"ready": False, "trend_score": None,
                      "five_minute_bars": 6, "required_bars": 10},
        }
        vixy = {
            **good, "last": 20.75, "symbol": "VIXY", "proxy_symbol": "VIXY",
            "source_exchange": "AMS",
            "trend": {"ready": False, "trend_score": None,
                      "five_minute_bars": 8, "required_bars": 10},
        }
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 100.0},
            "components": {"AAA": good},
            "reference": {"SOXX": good},
            "macro": {"US10Y": ief, "VIX": vixy},
            "errors": {},
        }, params={
            "soxx_weight": 50.0, "constituent_weight": 30.0,
            "min_component_count": 1, "min_component_coverage": 0.80,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0},
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["macro"]["US10Y"]["last_value"], 94.12)
        self.assertEqual(result["macro"]["US10Y"]["source"], "KIS OpenAPI")
        self.assertEqual(result["macro"]["US10Y"]["five_minute_bars"], 6)
        self.assertEqual(result["macro"]["VIX"]["last_value"], 20.75)
        self.assertEqual(result["macro"]["VIX"]["source"], "KIS OpenAPI")
        self.assertEqual(result["macro"]["VIX"]["five_minute_bars"], 8)
        self.assertFalse(result["macro"]["US10Y"]["scoring_ready"])
        self.assertFalse(result["macro"]["VIX"]["scoring_ready"])
        raw_rows = result["data_diagnostics"]["macro"]["raw_rows"]
        self.assertEqual(raw_rows["US10Y"]["last_value"], 94.12)
        self.assertEqual(raw_rows["US10Y"]["source"], "KIS OpenAPI")
        self.assertEqual(raw_rows["US10Y"]["five_minute_bars"], 6)
        self.assertEqual(raw_rows["VIX"]["last_value"], 20.75)
        self.assertEqual(raw_rows["VIX"]["source_exchange"], "AMS")
        self.assertEqual(raw_rows["VIX"]["five_minute_bars"], 8)

    def test_usa_score_weights_direct_soxx_ahead_of_constituent_basket(self):
        snap = self.snapshot()
        soxx = {**snap, "trend_score": 80.0}
        component = {**snap, "trend_score": 40.0}
        macro = {
            "US10Y": {**snap, "trend_score": 20.0},
            "VIX": {**snap, "trend_score": -20.0},
            "DXY": {**snap, "trend_score": 10.0},
            "WTI": {**snap, "trend_score": 0.0},
        }
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 100.0},
            "components": {"AAA": component},
            "reference": {"SOXX": soxx},
            "macro": macro,
            "errors": {},
        }, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "min_component_count": 1,
            "min_component_coverage": 0.80,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["soxx_score"], 80.0)
        self.assertEqual(result["soxx_weight"], 50.0)
        self.assertEqual(result["constituent_weight"], 30.0)
        self.assertEqual(result["macro_portfolio_weight"], 20.0)
        self.assertAlmostEqual(
            result["score"],
            80.0 * 0.50
            + result["component_score"] * 0.30
            + result["macro_score"] * 0.20,
            places=2,
        )


    def test_native_kis_five_minute_bars_are_scored_without_one_minute_fabrication(self):
        ny = ZoneInfo("America/New_York")
        start = datetime(2026, 11, 30, 9, 30, tzinfo=ny)
        bars = []
        for index in range(60):
            price = 100.0 + index * 0.12
            bars.append({
                "timestamp": (start + timedelta(minutes=index * 5)).timestamp(),
                "open": price - 0.03,
                "high": price + 0.05,
                "low": price - 0.05,
                "close": price,
                "volume": 1000.0 + index,
            })
        result = strategy.analyze_usa_trend(
            bars, input_interval_minutes=5
        )
        self.assertTrue(result["ready"])
        self.assertEqual(result["five_minute_bars"], 60)
        self.assertEqual(result["required_bars"], 10)
        self.assertEqual(result["trend_direction"], "BULLISH")
        self.assertEqual(result["basis"], "USA_MULTI_HORIZON_5M_OHLC_STRUCTURE")

    def test_kis_snapshot_uses_black_friday_early_close_not_after_hours_bar(self):
        ny = ZoneInfo("America/New_York")
        bars = []
        # Friday Nov. 27, 2026 was an early-close session at 13:00 ET.
        bars.append({
            "timestamp": datetime(2026, 11, 27, 12, 55, tzinfo=ny).timestamp(),
            "open": 104.0, "high": 105.2, "low": 103.8,
            "close": 105.0, "volume": 100.0,
        })
        # This 15:55 ET print is after-hours and must not become the session close.
        bars.append({
            "timestamp": datetime(2026, 11, 27, 15, 55, tzinfo=ny).timestamp(),
            "open": 130.0, "high": 131.0, "low": 129.0,
            "close": 130.0, "volume": 50.0,
        })
        bars.append({
            "timestamp": datetime(2026, 11, 30, 8, 25, tzinfo=ny).timestamp(),
            "open": 110.0, "high": 110.2, "low": 109.8,
            "close": 110.0, "volume": 20.0,
        })
        now_ts = datetime(2026, 11, 30, 8, 30, tzinfo=ny).timestamp()
        snapshot = strategy.build_usa_intraday_snapshot_from_bars(
            bars, now_ts=now_ts, bar_interval_minutes=5, source="KIS OpenAPI"
        )
        self.assertEqual(strategy._usa_regular_close_clock(datetime(2026, 11, 27).date()), (13, 0))
        self.assertEqual(snapshot["previous_close"], 105.0)
        self.assertEqual(snapshot["previous_close_source"], "previous_regular_session_close")
        self.assertAlmostEqual(snapshot["day_change_pct"], (110.0 / 105.0 - 1.0) * 100.0, places=4)
        self.assertEqual(snapshot["source"], "KIS OpenAPI")

    def test_vix_stale_vix3m_is_partial_not_normal_or_confirmed(self):
        vix = {
            "last": 24.0,
            "day_change_pct": 0.5,
            "change_60m_pct": 0.2,
            "change_120m_pct": 0.3,
            "distance_from_session_high_pct": -0.5,
            "age_sec": 20.0,
            "daily_reference": {
                "ready": True, "sma10": 23.0, "bollinger_upper20": 28.0,
            },
        }
        stale_vix3m = {"last": 25.0, "age_sec": 4075.0 * 60.0}
        risk = strategy.analyze_vix_risk(vix, stale_vix3m)
        self.assertTrue(risk["available"])
        self.assertFalse(risk["term_data_available"])
        self.assertEqual(risk["level"], "PARTIAL")
        self.assertFalse(risk["risk_off"])
        self.assertIn("VIX NORMAL 판정 보류", risk["reason"])

    def test_fresh_kis_five_minute_bars_use_completed_bar_age_not_one_minute_limit(self):
        snap = self.snapshot(age=240.0)
        kis_component = {
            **snap,
            "age_sec": 240.0,
            "source": "KIS OpenAPI",
            "source_frequency": "5m",
        }
        kis_soxx = dict(kis_component)
        fresh_macro = {
            "US10Y": self.snapshot(),
            "VIX": self.snapshot(),
            "DXY": self.snapshot(),
            "WTI": self.snapshot(),
        }
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 100.0},
            "components": {"AAA": kis_component},
            "reference": {"SOXX": kis_soxx},
            "macro": fresh_macro,
            "errors": {},
        }, params={
            "soxx_weight": 50.0,
            "constituent_weight": 30.0,
            "min_component_count": 1,
            "min_component_coverage": 0.80,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["component_coverage_pct"], 100.0)
        self.assertTrue(result["soxx_data"]["ready"])

    def test_kis_snapshot_fetcher_is_preferred_and_yahoo_fills_only_missing_symbols(self):
        kis_snapshot = {
            "trend": {"ready": True, "trend_score": 55.0, "trend_direction": "BULLISH"},
            "trend_score": 55.0,
            "age_sec": 30.0,
            "source": "KIS OpenAPI",
            "source_frequency": "5m",
        }
        kis_payload = {
            "components": {
                "AAA": dict(kis_snapshot),
                "BBB": {**kis_snapshot, "age_sec": 1200.0},
            },
            "reference": {"SOXX": dict(kis_snapshot), "SOX": dict(kis_snapshot)},
            "macro": {
                "US10Y": {
                    **kis_snapshot, "symbol": "IEF",
                    "proxy_symbol": "IEF", "proxy_for": "US10Y",
                },
                "VIX": {
                    **kis_snapshot, "symbol": "VIXY",
                    "proxy_symbol": "VIXY", "proxy_for": "VIX",
                },
            },
            "errors": {},
        }
        with patch.object(
            strategy, "fetch_soxx_constituents",
            return_value=({"AAA": 60.0, "BBB": 40.0}, "2026-11-30"),
        ), patch.object(
            strategy, "fetch_yahoo_intraday_snapshot",
            return_value={
                **kis_snapshot,
                "source": "Yahoo Finance",
                "source_frequency": "1m",
            },
        ) as yahoo_intraday, patch.object(
            strategy, "_fetch_critical_macro_snapshot",
            return_value={
                **kis_snapshot,
                "source": "Yahoo Finance",
                "source_frequency": "1m",
            },
        ) as critical_macro, patch.object(
            strategy, "fetch_yahoo_daily_closes",
            return_value={"closes": [20.0 + i * 0.1 for i in range(20)]},
        ):
            result = strategy.fetch_usa_market_snapshot(
                now_ts=1_795_000_100.0,
                range_period="5d",
                kis_snapshot_fetcher=lambda **kwargs: kis_payload,
            )
        yahoo_keys = {call.args[0] for call in yahoo_intraday.call_args_list}
        self.assertIn("BBB", yahoo_keys)
        self.assertNotIn("AAA", yahoo_keys)
        self.assertNotIn("SOXX", yahoo_keys)
        self.assertNotIn("^SOX", yahoo_keys)
        self.assertNotIn("^VIX", yahoo_keys)
        self.assertEqual(critical_macro.call_count, 0)
        self.assertEqual(result["source_health"]["kis_component_count"], 1)
        self.assertEqual(result["source_health"]["kis_fallback_count"], 1)
        self.assertIn("FALLBACK:BBB", result["kis_errors"])
        self.assertTrue(result["source_health"]["kis_soxx"])
        self.assertTrue(result["source_health"]["kis_sox"])
        self.assertTrue(result["source_health"]["kis_vix"])


    def test_nested_incomplete_five_minute_trend_overrides_stale_root_score(self):
        incomplete = {
            "trend_score": 75.0,
            "trend": {
                "ready": False,
                "trend_score": None,
                "five_minute_bars": 24,
                "required_bars": 10,
            },
        }
        self.assertIsNone(strategy._component_score(incomplete))
        self.assertIsNone(strategy._macro_score(
            "US10Y", {**incomplete, "symbol": "IEF", "proxy_symbol": "IEF"}
        ))
        self.assertAlmostEqual(strategy._component_score({"trend_score": 75.0}), 0.75)



if __name__ == "__main__":
    unittest.main()
