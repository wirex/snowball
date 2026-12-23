"""Tests for the simplified, order-free Decision Engine."""
import unittest

from decision_engine import DecisionEngine
from market_regime_strategy import (
    SIMPLE_KOR_WEIGHTS,
    SIMPLE_US_WEIGHTS,
    score_kor_decision,
    score_usa_decision,
)
from forecast_engine import analyze_support_sparse_intraday_trend, _usa_fast_timing_signal


NOW = 1_800_000_000.0


def snap(score, symbol="TEST", proxy="", age=10.0):
    return {
        "timestamp": NOW - age,
        "age_sec": age,
        "last": 100.0,
        "trend_score": float(score),
        "source": "KIS OpenAPI",
        "symbol": symbol,
        "proxy_symbol": proxy,
        "source_frequency": "1m",
        "change_1m_pct": 0.0,
        "change_5m_pct": 0.0,
        "change_15m_pct": 0.0,
    }


class SimpleDecisionEngineTests(unittest.TestCase):
    def test_usa_fast_timing_requires_fresh_agreeing_qqq_and_soxx_momentum(self):
        def fast_snapshot(qqq, soxx, *, age=30.0):
            return {
                "QQQ": {
                    "source": "KIS OpenAPI per-symbol SQLite",
                    "source_frequency": "1m",
                    "timestamp": NOW - age,
                    "age_sec": age,
                    "change_1m_pct": qqq[0],
                    "change_5m_pct": qqq[1],
                },
                "SOXX": {
                    "source": "KIS OpenAPI per-symbol SQLite",
                    "source_frequency": "1m",
                    "timestamp": NOW - age,
                    "age_sec": age,
                    "change_1m_pct": soxx[0],
                    "change_5m_pct": soxx[1],
                },
            }

        bearish = _usa_fast_timing_signal(
            fast_snapshot((-0.12, -0.35), (-0.16, -0.42)), now_ts=NOW
        )
        self.assertTrue(bearish["ready"])
        self.assertEqual(bearish["direction"], "BEARISH")

        bullish = _usa_fast_timing_signal(
            fast_snapshot((0.12, 0.35), (0.16, 0.42)), now_ts=NOW
        )
        self.assertTrue(bullish["ready"])
        self.assertEqual(bullish["direction"], "BULLISH")

        mixed = _usa_fast_timing_signal(
            fast_snapshot((-0.12, -0.35), (0.16, 0.42)), now_ts=NOW
        )
        self.assertFalse(mixed["ready"])
        self.assertEqual(mixed["direction"], "NEUTRAL")

        stale = _usa_fast_timing_signal(
            fast_snapshot((-0.12, -0.35), (-0.16, -0.42), age=240.0),
            now_ts=NOW,
        )
        self.assertFalse(stale["ready"])
        self.assertEqual(stale["direction"], "NEUTRAL")


    def test_default_decision_engine_uses_one_shared_forecast_scorer(self):
        from forecast_engine import score_market_forecast

        engine = DecisionEngine()
        self.assertIs(engine._forecast_scorer, score_market_forecast)
        self.assertIsNone(engine._kor_scorer)
        self.assertIsNone(engine._usa_scorer)
        kor = engine.evaluate_kor(snapshot={})
        usa = engine.evaluate_usa(snapshot={})
        self.assertEqual(kor["status"], "DATA_WAIT")
        self.assertEqual(usa["status"], "DATA_WAIT")
        self.assertEqual(kor["market"], "KOR")
        self.assertEqual(usa["market"], "USA")

    def test_fixed_weights_are_simple_and_sum_to_100(self):
        self.assertEqual(SIMPLE_KOR_WEIGHTS, {
            "K200F": 35.0, "SAMSUNG": 15.0,
            "SK_HYNIX": 15.0, "US_MARKET": 20.0,
            "FOREIGN_FLOW": 5.0, "USDKRW": 10.0,
        })
        self.assertEqual(sum(SIMPLE_US_WEIGHTS.values()), 100.0)
        self.assertEqual(SIMPLE_US_WEIGHTS, {
            "SOXX": 40.0, "VIXY": 25.0, "QQQ": 20.0,
            "USO": 5.0, "IEF": 5.0, "UUP": 5.0,
        })


    def test_kor_weights_follow_kor_and_usa_sessions(self):
        def ready_snapshot(off_session=False, usa_session="CLOSED", stock_age=60.0):
            return {
                "off_session": off_session,
                "usa_session": usa_session,
                "futures": snap(20, "KOSPI200 FUTURES", age=60.0),
                "stocks": {
                    "SAMSUNG": snap(20, "005930", age=stock_age),
                    "SK_HYNIX": snap(20, "000660", age=stock_age),
                },
                "us_market": {
                    "QQQ": snap(20, "QQQ"),
                    "SOXX": snap(20, "SOXX"),
                    "VIXY": snap(-20, "VIXY", "VIXY"),
                    "USO": snap(-10, "USO", "USO"),
                    "IEF": snap(5, "IEF", "IEF"),
                    "UUP": snap(-5, "UUP", "UUP"),
                },
            }

        kor_regular = score_kor_decision(
            ready_snapshot(off_session=False, usa_session="REGULAR"), now_ts=NOW
        )
        self.assertEqual(kor_regular["factor_weights"], {
            "K200F": 35.0, "SAMSUNG": 15.0,
            "SK_HYNIX": 15.0, "US_MARKET": 20.0,
            "FOREIGN_FLOW": 5.0, "USDKRW": 10.0,
        })
        self.assertEqual(kor_regular["kor_weight_profile"], "KOR_REGULAR")

        usa_premarket = score_kor_decision(
            ready_snapshot(off_session=True, usa_session="PREMARKET"), now_ts=NOW
        )
        self.assertEqual(usa_premarket["factor_weights"], {
            "K200F": 30.0, "SAMSUNG": 10.0,
            "SK_HYNIX": 10.0, "US_MARKET": 35.0,
            "FOREIGN_FLOW": 5.0, "USDKRW": 10.0,
        })
        self.assertEqual(usa_premarket["kor_weight_profile"], "KOR_OFF_US_ACTIVE")

        usa_regular = score_kor_decision(
            ready_snapshot(off_session=True, usa_session="REGULAR"), now_ts=NOW
        )
        self.assertEqual(usa_regular["factor_weights"], {
            "K200F": 25.0, "SAMSUNG": 10.0,
            "SK_HYNIX": 10.0, "US_MARKET": 40.0,
            "FOREIGN_FLOW": 5.0, "USDKRW": 10.0,
        })
        self.assertEqual(usa_regular["kor_weight_profile"], "KOR_OFF_US_REGULAR")

        usa_closed = score_kor_decision(
            ready_snapshot(off_session=True, usa_session="CLOSED"), now_ts=NOW
        )
        self.assertEqual(usa_closed["factor_weights"], {
            "K200F": 35.0, "SAMSUNG": 15.0,
            "SK_HYNIX": 15.0, "US_MARKET": 20.0,
            "FOREIGN_FLOW": 5.0, "USDKRW": 10.0,
        })
        self.assertEqual(usa_closed["kor_weight_profile"], "KOR_OFF_US_INACTIVE")

    def test_kor_stale_domestic_inputs_shift_weight_to_live_us_context(self):
        snapshot = {
            "off_session": True,
            "usa_session": "REGULAR",
            "futures": snap(25, "KOSPI200 FUTURES", age=60.0),
            "stocks": {
                "SAMSUNG": snap(20, "005930", age=43200.0),
                "SK_HYNIX": snap(15, "000660", age=43200.0),
            },
            "us_market": {
                "QQQ": snap(20, "QQQ"),
                "SOXX": snap(20, "SOXX"),
                "VIXY": snap(-20, "VIXY", "VIXY"),
                "USO": snap(-10, "USO", "USO"),
                "IEF": snap(5, "IEF", "IEF"),
                "UUP": snap(-5, "UUP", "UUP"),
            },
        }
        result = score_kor_decision(snapshot, now_ts=NOW)
        weights = result["factor_weights"]

        self.assertAlmostEqual(weights["K200F"], 25.0, places=2)
        self.assertLess(weights["SAMSUNG"], 10.0)
        self.assertLess(weights["SK_HYNIX"], 10.0)
        self.assertGreater(weights["US_MARKET"], 40.0)
        self.assertAlmostEqual(sum(weights.values()), 100.0, places=6)
        self.assertGreater(
            result["kor_domestic_weight_reallocated_to_us_pct"], 0.0
        )
        self.assertIn("국내 입력 경과시간 보정으로 미국시장에", result["reason"])
    def test_kor_scores_partial_when_optional_inputs_are_missing(self):
        result = score_kor_decision({
            "futures": snap(80, "KOSPI200 FUTURES"),
            "stocks": {},
            "us_market": {},
        }, now_ts=NOW)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertAlmostEqual(result["score"], 16.8, places=2)
        self.assertTrue(result["missing"])

        engine = DecisionEngine(
            kor_scorer=lambda snapshot: result,
            usa_scorer=lambda snapshot: {"status": "READY", "score": 0.0},
        )
        normalized = engine.evaluate_kor(snapshot={})
        self.assertEqual(normalized["direction"], "NEUTRAL")
        self.assertEqual(normalized["status"], "PARTIAL")
        self.assertAlmostEqual(normalized["score"], 16.8, places=2)


    def test_kor_uses_the_same_momentum_only_fallback_and_quality_consensus_as_usa(self):
        def factor(symbol, trend_score=None, *, momentum=True):
            item = {
                "timestamp": NOW - 30.0,
                "age_sec": 30.0,
                "last": 100.0,
                "source": "KIS OpenAPI",
                "symbol": symbol,
                "source_frequency": "1m",
            }
            if trend_score is None:
                item["trend"] = {
                    "ready": False,
                    "trend_score": None,
                    "five_minute_bars": 0,
                    "required_bars": 10,
                }
            else:
                item["trend"] = {
                    "ready": True,
                    "trend_score": float(trend_score),
                    "five_minute_bars": 12,
                    "required_bars": 10,
                }
                item["trend_score"] = float(trend_score)
            if momentum:
                item.update({
                    "change_1m_pct": 0.12,
                    "change_5m_pct": 0.35,
                    "change_15m_pct": 0.75,
                })
            return item

        snapshot = {
            "off_session": False,
            "usa_session": "CLOSED",
            "futures": factor("KOSPI200 FUTURES", trend_score=None),
            "stocks": {
                "SAMSUNG": factor("005930", trend_score=50.0, momentum=False),
                "SK_HYNIX": factor("000660", trend_score=25.0, momentum=True),
            },
            "us_market": {},
        }

        result = score_kor_decision(snapshot, now_ts=NOW)

        self.assertEqual(result["status"], "PARTIAL")
        self.assertIsNotNone(result["component_scores"]["K200F"])
        self.assertIsNotNone(result["component_scores"]["SAMSUNG"])
        self.assertIsNotNone(result["component_scores"]["SK_HYNIX"])
        self.assertEqual(
            result["factor_rows"]["K200F"]["momentum_fallback"],
            "MOMENTUM_ONLY",
        )
        self.assertEqual(
            result["factor_rows"]["SAMSUNG"]["momentum_fallback"],
            "TREND_ONLY",
        )
        self.assertAlmostEqual(
            result["factor_rows"]["K200F"]["signal_quality_factor"], 0.40
        )
        self.assertAlmostEqual(
            result["factor_rows"]["SAMSUNG"]["signal_quality_factor"], 0.60
        )
        self.assertAlmostEqual(
            result["factor_rows"]["SK_HYNIX"]["signal_quality_factor"], 1.00
        )
        self.assertAlmostEqual(
            result["effective_factor_weights"]["K200F"], 14.0
        )
        self.assertAlmostEqual(
            result["effective_factor_weights"]["SAMSUNG"], 9.0
        )
        self.assertAlmostEqual(
            result["effective_factor_weights"]["SK_HYNIX"], 15.0
        )
        self.assertAlmostEqual(result["confidence"], 38.0, places=2)


    def test_usa_uses_60_40_blend_and_soxx_priority_weights(self):
        from forecast_engine import MOMENTUM_WEIGHT, TREND_WEIGHT

        self.assertAlmostEqual(TREND_WEIGHT, 0.60)
        self.assertAlmostEqual(MOMENTUM_WEIGHT, 0.40)
        self.assertEqual(SIMPLE_US_WEIGHTS["SOXX"], 40.0)
        self.assertEqual(sum(SIMPLE_US_WEIGHTS.values()), 100.0)

    def test_live_usa_direction_uses_all_six_etfs_without_structure_score_gate(self):
        from forecast_engine import USA_DIRECTION_WEIGHTS, score_market_forecast

        self.assertEqual(USA_DIRECTION_WEIGHTS, {
            "SOXX": 40.0, "VIXY": 25.0, "QQQ": 20.0,
            "USO": 5.0, "IEF": 5.0, "UUP": 5.0,
        })
        self.assertAlmostEqual(sum(USA_DIRECTION_WEIGHTS.values()), 100.0)

        def factor(ticker, trend_score, structure_pattern):
            item = snap(
                trend_score, ticker, "VIXY" if ticker == "VIXY" else ""
            )
            item.update({
                "trend": {
                    "ready": True,
                    "trend_score": float(trend_score),
                    "trend_direction": (
                        "BULLISH" if trend_score > 0
                        else "BEARISH" if trend_score < 0 else "WAIT"
                    ),
                    "structure_pattern": structure_pattern,
                    "five_minute_bars": 12,
                    "required_bars": 10,
                },
                "change_1m_pct": 0.0,
                "change_5m_pct": 0.0,
                "change_15m_pct": 0.0,
            })
            return item

        bullish_snapshot = {
            "QQQ": factor("QQQ", 70.0, "HH_HL"),
            "SOXX": factor("SOXX", 70.0, "HH_HL"),
            # VIXY price making LH+LL is positive for risk assets after inversion.
            "VIXY": factor("VIXY", -70.0, "LH_LL"),
            # The supporting ETFs now contribute at their original fixed weights.
            "USO": factor("USO", -100.0, "LH_LL"),
            "IEF": factor("IEF", -100.0, "LH_LL"),
            "UUP": factor("UUP", -100.0, "LH_LL"),
        }
        bullish = score_market_forecast("USA", bullish_snapshot, now_ts=NOW)
        self.assertEqual(bullish["status"], "READY")
        self.assertEqual(bullish["direction"], "BULLISH")
        self.assertEqual(set(bullish["factor_weights"]), set(USA_DIRECTION_WEIGHTS))
        self.assertEqual(set(bullish["component_scores"]), set(USA_DIRECTION_WEIGHTS))
        self.assertFalse(bullish["structure_required"])
        self.assertNotIn("structure_gate", bullish["factor_rows"]["QQQ"])
        self.assertNotIn("structure_gate", bullish["factor_rows"]["SOXX"])
        self.assertGreater(bullish["component_scores"]["VIXY"], 0.0)

        bearish_snapshot = {
            "QQQ": factor("QQQ", -70.0, "LH_LL"),
            "SOXX": factor("SOXX", -70.0, "LH_LL"),
            # VIXY, USO and UUP rising with HH+HL are adverse after inversion.
            "VIXY": factor("VIXY", 70.0, "HH_HL"),
            "USO": factor("USO", 70.0, "HH_HL"),
            "IEF": factor("IEF", -70.0, "LH_LL"),
            "UUP": factor("UUP", 70.0, "HH_HL"),
        }
        bearish = score_market_forecast("USA", bearish_snapshot, now_ts=NOW)
        self.assertEqual(bearish["status"], "READY")
        self.assertEqual(bearish["direction"], "BEARISH")
        self.assertNotIn("structure_gate", bearish["factor_rows"]["QQQ"])
        self.assertNotIn("structure_gate", bearish["factor_rows"]["SOXX"])
        self.assertLess(bearish["component_scores"]["VIXY"], 0.0)

        unconfirmed_snapshot = {
            "QQQ": factor("QQQ", 70.0, "MIXED"),
            "SOXX": factor("SOXX", 70.0, "MIXED"),
            "VIXY": factor("VIXY", -70.0, "MIXED"),
            "USO": factor("USO", -10.0, "MIXED"),
            "IEF": factor("IEF", 5.0, "MIXED"),
            "UUP": factor("UUP", -5.0, "MIXED"),
        }
        # 12.07.01 behavior: MIXED swing structure does not suppress a
        # valid completed-trend + momentum score for either core ETF.
        unconfirmed = score_market_forecast(
            "USA", unconfirmed_snapshot, now_ts=NOW
        )
        self.assertEqual(unconfirmed["status"], "READY")
        self.assertEqual(unconfirmed["direction"], "BULLISH")
        self.assertFalse(unconfirmed["structure_required"])
        self.assertNotIn("structure_gate", unconfirmed["factor_rows"]["QQQ"])
        self.assertNotIn("structure_gate", unconfirmed["factor_rows"]["SOXX"])
        self.assertAlmostEqual(unconfirmed["component_scores"]["QQQ"], 42.0)
        self.assertAlmostEqual(unconfirmed["component_scores"]["SOXX"], 42.0)
        self.assertGreater(unconfirmed["component_scores"]["VIXY"], 0.0)

        bearish_mixed_snapshot = {
            "QQQ": factor("QQQ", -70.0, "MIXED"),
            "SOXX": factor("SOXX", -70.0, "MIXED"),
            "VIXY": factor("VIXY", 70.0, "MIXED"),
            "USO": factor("USO", 10.0, "MIXED"),
            "IEF": factor("IEF", -5.0, "MIXED"),
            "UUP": factor("UUP", 5.0, "MIXED"),
        }
        bearish_mixed = score_market_forecast(
            "USA", bearish_mixed_snapshot, now_ts=NOW
        )
        self.assertEqual(bearish_mixed["status"], "READY")
        self.assertEqual(bearish_mixed["direction"], "BEARISH")
        self.assertAlmostEqual(bearish_mixed["component_scores"]["QQQ"], -42.0)
        self.assertAlmostEqual(bearish_mixed["component_scores"]["SOXX"], -42.0)

    def test_usa_adaptive_profile_changes_only_the_shadow_scorer_inputs(self):
        from forecast_engine import score_usa_decision

        trends = {
            "QQQ": 28.0, "SOXX": 62.0, "VIXY": -24.0,
            "USO": 18.0, "IEF": -8.0, "UUP": 12.0,
        }
        snapshot = {}
        for ticker, trend in trends.items():
            item = snap(trend, ticker, ticker if ticker in {"VIXY", "USO", "IEF", "UUP"} else "")
            item.update({
                "change_1m_pct": 0.18,
                "change_5m_pct": 0.28,
                "change_15m_pct": 0.42,
            })
            snapshot[ticker] = item

        adaptive_profile = {
            "etf_weights": {
                "SOXX": 42.0, "VIXY": 24.0, "QQQ": 21.0,
                "USO": 4.0, "IEF": 4.0, "UUP": 5.0,
            },
            "trend_momentum_weights": {"trend": 55.0, "momentum": 45.0},
            "momentum_horizon_weights": {"1m": 25.0, "5m": 45.0, "15m": 30.0},
        }

        baseline = score_usa_decision(snapshot, now_ts=NOW)
        shadow = score_usa_decision(
            snapshot, now_ts=NOW, adaptive_profile=adaptive_profile
        )
        baseline_again = score_usa_decision(snapshot, now_ts=NOW)

        self.assertEqual(baseline["factor_weights"], SIMPLE_US_WEIGHTS)
        self.assertEqual(baseline_again["factor_weights"], SIMPLE_US_WEIGHTS)
        self.assertEqual(shadow["factor_weights"], adaptive_profile["etf_weights"])
        self.assertEqual(shadow["adaptive_profile"]["trend_momentum_weights"], {
            "trend": 55.0, "momentum": 45.0,
        })
        self.assertEqual(shadow["adaptive_profile"]["momentum_horizon_weights"], {
            "1m": 25.0, "5m": 45.0, "15m": 30.0,
        })
        self.assertTrue(shadow["adaptive_profile_used"])
        self.assertFalse(baseline.get("adaptive_profile_used", False))

    def test_kor_foreign_flow_and_usdkrw_context_signs(self):
        from forecast_engine import score_kor_decision

        def factor(score, symbol):
            return {
                "timestamp": NOW - 30.0, "last": 100.0,
                "trend_score": score, "source": "KIS OpenAPI",
                "symbol": symbol, "source_frequency": "1m",
                "change_1m_pct": 0.0, "change_5m_pct": 0.0,
                "change_15m_pct": 0.0,
            }

        base = {
            "off_session": False,
            "futures": factor(35.0, "KOSPI200"),
            "stocks": {
                "SAMSUNG": factor(20.0, "005930"),
                "SK_HYNIX": factor(25.0, "000660"),
            },
            "us_market": {},
            "foreign_flow": {
                "timestamp": NOW - 30.0,
                "futures_foreign_net_qty": 1500.0,
                "spot_foreign_net_qty": 12000.0,
            },
            "usdkrw": {
                "status": "READY", "age_sec": 30.0,
                "trend_score": -35.0, "last": 1450.0,
                "previous_close": 1451.2,
                "previous_close_cycle_key": "2026-12-07",
                "change_15m_pct": -0.05,
            },
        }
        positive = score_kor_decision(base, now_ts=NOW)
        self.assertGreater(positive["component_scores"]["FOREIGN_FLOW"], 0.0)
        self.assertGreater(positive["component_scores"]["USDKRW"], 0.0)
        self.assertEqual(positive["factor_weights"]["FOREIGN_FLOW"], 5.0)
        self.assertEqual(positive["factor_weights"]["USDKRW"], 10.0)
        self.assertEqual(positive["factor_rows"]["USDKRW"]["last_value"], 1450.0)
        self.assertEqual(positive["factor_rows"]["USDKRW"]["previous_close"], 1451.2)
        self.assertEqual(
            positive["factor_rows"]["USDKRW"]["previous_close_cycle_key"],
            "2026-12-07",
        )

        adverse = dict(base)
        adverse["foreign_flow"] = {
            "timestamp": NOW - 30.0,
            "futures_foreign_net_qty": -1500.0,
            "spot_foreign_net_qty": -12000.0,
        }
        adverse["usdkrw"] = {
            "status": "READY", "age_sec": 30.0,
            "trend_score": 35.0, "last": 1460.0,
            "change_15m_pct": 0.05,
        }
        negative = score_kor_decision(adverse, now_ts=NOW)
        self.assertLess(negative["component_scores"]["FOREIGN_FLOW"], 0.0)
        self.assertLess(negative["component_scores"]["USDKRW"], 0.0)

    def test_kor_scores_all_supporting_factors_when_futures_anchor_is_missing(self):
        snapshot = {
            "off_session": False,
            "usa_session": "CLOSED",
            "futures": snap(35, "KOSPI200 FUTURES", age=181.0),
            "stocks": {
                "SAMSUNG": snap(25, "005930", age=30.0),
                "SK_HYNIX": snap(30, "000660", age=30.0),
            },
            "us_market": {
                "QQQ": snap(25, "QQQ"),
                "SOXX": snap(30, "SOXX"),
                "VIXY": snap(-20, "VIXY", "VIXY"),
                "USO": snap(-10, "USO", "USO"),
                "IEF": snap(5, "IEF", "IEF"),
                "UUP": snap(-5, "UUP", "UUP"),
            },
            "foreign_flow": {
                "timestamp": NOW - 30.0,
                "futures_foreign_net_qty": 1500.0,
                "spot_foreign_net_qty": 12000.0,
            },
            "usdkrw": {
                "status": "READY",
                "age_sec": 30.0,
                "trend_score": -35.0,
                "last": 1450.0,
                "change_15m_pct": -0.05,
            },
        }

        result = score_kor_decision(snapshot, now_ts=NOW)

        # The futures anchor still blocks a final direction, but it must not
        # prevent the other five KOR factors and all six U.S. ETF context inputs
        # from being scored and exposed for diagnostics.
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertIsNone(result["score"])
        self.assertIn("KOSPI200 선물", result["reason"])
        self.assertEqual(set(result["component_scores"]), set(SIMPLE_KOR_WEIGHTS))
        self.assertIsNone(result["component_scores"]["K200F"])
        for key in ("SAMSUNG", "SK_HYNIX", "US_MARKET", "FOREIGN_FLOW", "USDKRW"):
            self.assertIsNotNone(result["component_scores"][key], key)

        self.assertGreater(result["component_scores"]["FOREIGN_FLOW"], 0.0)
        self.assertGreater(result["component_scores"]["USDKRW"], 0.0)
        self.assertEqual(result["factor_rows"]["US_MARKET"]["available_inputs"], 6)
        self.assertEqual(set(result["us_market_scores"]), set(SIMPLE_US_WEIGHTS))
        self.assertTrue(all(
            value is not None for value in result["us_market_scores"].values()
        ))
        self.assertEqual(result["factor_weights"], SIMPLE_KOR_WEIGHTS)
        self.assertTrue(any(item.startswith("K200F ") for item in result["missing"]))

    def test_kor_scores_all_six_primary_factor_groups_with_macro_trend_fallbacks(self):
        result = score_kor_decision({
            "futures": snap(70, "KOSPI200"),
            "stocks": {
                "SAMSUNG": snap(50, "005930"),
                "SK_HYNIX": snap(40, "000660"),
            },
            "us_market": {
                "QQQ": snap(40, "QQQ"),
                "SOXX": snap(50, "SOXX"),
                "VIXY": snap(-30, "VIXY", "VIXY"),
                "USO": snap(-20, "USO", "USO"),
                "IEF": snap(-20, "IEF", "IEF"),
                "UUP": snap(-10, "UUP", "UUP"),
            },
            "foreign_flow": {
                "timestamp": NOW - 30.0,
                "futures_foreign_net_qty": 1500.0,
                "spot_foreign_net_qty": 12000.0,
            },
            "usdkrw": {
                "status": "READY",
                "timestamp": NOW - 30.0,
                "age_sec": 30.0,
                "trend_score": -10.0,
                "last": 1450.0,
                "change_15m_pct": -0.05,
            },
        }, now_ts=NOW)
        # KOR's six top-level factor groups are all scored. IEF/UUP are
        # intentionally trend-only slow macro context, so the overall result
        # remains PARTIAL and must disclose those two momentum fallbacks.
        self.assertEqual(result["status"], "PARTIAL")
        self.assertGreater(result["score"], 18.0)
        self.assertEqual(set(result["component_scores"]), set(SIMPLE_KOR_WEIGHTS))
        self.assertTrue(all(
            value is not None for value in result["component_scores"].values()
        ))
        self.assertTrue(any(
            item.startswith("US_IEF:") for item in result["momentum_fallbacks"]
        ))
        self.assertTrue(any(
            item.startswith("US_UUP:") for item in result["momentum_fallbacks"]
        ))

    def test_usa_risk_factor_directions_are_inverted_and_proxies_are_supported(self):
        result = score_usa_decision({
            "QQQ": snap(60, "QQQ"),
            "SOXX": snap(60, "SOXX"),
            "VIXY": snap(-40, "VIXY", "VIXY"),
            "USO": snap(-30, "USO", "USO"),
            "IEF": snap(30, "IEF", "IEF"),
            "UUP": snap(-20, "UUP", "UUP"),
        }, now_ts=NOW)
        self.assertEqual(result["status"], "READY")
        self.assertGreater(result["score"], 18.0)
        self.assertGreater(result["component_scores"]["VIXY"], 0.0)
        self.assertGreater(result["component_scores"]["USO"], 0.0)
        self.assertGreater(result["component_scores"]["IEF"], 0.0)
        self.assertGreater(result["component_scores"]["UUP"], 0.0)

    def test_usa_minute_momentum_updates_score_without_changing_5m_trend(self):
        stable = {
            key: snap(30.0, key, key if key not in {"QQQ", "SOXX"} else "")
            for key in SIMPLE_US_WEIGHTS
        }
        baseline = score_usa_decision(stable, now_ts=NOW)

        accelerating_down = {
            key: dict(value) for key, value in stable.items()
        }
        for key in ("QQQ", "SOXX"):
            accelerating_down[key].update({
                "change_1m_pct": -0.60,
                "change_5m_pct": -1.40,
                "change_15m_pct": -2.00,
            })

        updated = score_usa_decision(accelerating_down, now_ts=NOW)
        self.assertEqual(baseline["status"], "READY")
        self.assertEqual(updated["status"], "READY")
        self.assertEqual(
            accelerating_down["QQQ"]["trend_score"],
            stable["QQQ"]["trend_score"],
        )
        self.assertLess(
            updated["component_scores"]["QQQ"],
            baseline["component_scores"]["QQQ"],
        )
        self.assertLess(updated["score"], baseline["score"])

    def test_factor_rows_preserve_previous_regular_close_for_reporting(self):
        snapshot = {
            key: snap(
                20.0 if key not in {"VIXY", "USO", "UUP"} else -20.0,
                key, key if key not in {"QQQ", "SOXX"} else "",
            )
            for key in SIMPLE_US_WEIGHTS
        }
        baseline = score_usa_decision(snapshot, now_ts=NOW)
        snapshot["QQQ"].update({
            "previous_regular_close": 666.50,
            "previous_regular_close_cycle_key": "2026-12-02",
        })

        result = score_usa_decision(snapshot, now_ts=NOW)

        self.assertAlmostEqual(result["score"], baseline["score"], places=8)
        self.assertEqual(result["direction"], baseline["direction"])
        self.assertEqual(result["factor_rows"]["QQQ"]["previous_close"], 666.50)
        self.assertEqual(
            result["factor_rows"]["QQQ"]["previous_close_cycle_key"], "2026-12-02"
        )

    def test_kor_factor_rows_preserve_previous_regular_close_for_reporting(self):
        snapshot = {
            "off_session": False,
            "usa_session": "CLOSED",
            "futures": snap(25.0, "KOSPI200 FUTURES"),
            "stocks": {
                "SAMSUNG": snap(20.0, "005930"),
                "SK_HYNIX": snap(15.0, "000660"),
            },
            "us_market": {
                "QQQ": snap(20.0, "QQQ"),
                "SOXX": snap(15.0, "SOXX"),
                "VIXY": snap(-10.0, "VIXY", "VIXY"),
                "USO": snap(-5.0, "USO", "USO"),
                "IEF": snap(5.0, "IEF", "IEF"),
                "UUP": snap(-5.0, "UUP", "UUP"),
            },
        }
        baseline = score_kor_decision(snapshot, now_ts=NOW)
        snapshot["futures"].update({
            "previous_regular_close": 842.4,
            "previous_regular_close_cycle_key": "2026-12-07",
        })
        snapshot["stocks"]["SAMSUNG"].update({
            "previous_regular_close": 100760.0,
            "previous_regular_close_cycle_key": "2026-12-07",
        })
        snapshot["stocks"]["SK_HYNIX"].update({
            "previous_regular_close": 175000.0,
            "previous_regular_close_cycle_key": "2026-12-07",
        })

        result = score_kor_decision(snapshot, now_ts=NOW)

        self.assertAlmostEqual(result["score"], baseline["score"], places=8)
        self.assertEqual(result["direction"], baseline["direction"])
        self.assertEqual(result["factor_rows"]["K200F"]["previous_close"], 842.4)
        self.assertEqual(result["factor_rows"]["SAMSUNG"]["previous_close"], 100760.0)
        self.assertEqual(result["factor_rows"]["SK_HYNIX"]["previous_close"], 175000.0)

    def test_usa_previous_session_keeps_non_vixy_inputs_and_excludes_stale_vixy(self):
        snapshot = {
            key: snap(
                -25.0 if key in {"VIXY", "USO", "UUP"} else 15.0,
                key, key if key not in {"QQQ", "SOXX"} else "",
                age=24 * 3600.0,
            )
            for key in SIMPLE_US_WEIGHTS
        }
        result = score_usa_decision(snapshot, now_ts=NOW)

        self.assertEqual(result["status"], "PARTIAL")
        for key in SIMPLE_US_WEIGHTS:
            if key == "VIXY":
                self.assertIsNone(result["component_scores"][key])
                self.assertFalse(result["factor_rows"][key]["freshness_ok"])
                self.assertEqual(result["factor_rows"][key]["freshness_limit_sec"], 600.0)
                self.assertIn("stale", result["factor_rows"][key]["missing_fields"])
            else:
                self.assertIsNotNone(result["component_scores"][key])
                self.assertNotIn("freshness_ok", result["factor_rows"][key])
                self.assertNotIn("freshness_limit_sec", result["factor_rows"][key])

    def test_stale_vixy_is_excluded_and_its_reference_weight_is_redistributed(self):
        snapshot = {
            key: snap(
                10.0, key, key if key not in {"QQQ", "SOXX"} else "",
                age=(7 * 24 * 3600.0 if key in {"QQQ", "SOXX", "VIXY", "USO"} else 4 * 24 * 3600.0),
            )
            for key in SIMPLE_US_WEIGHTS
        }
        result = score_usa_decision(snapshot, now_ts=NOW)

        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["factor_weights"]["SOXX"], SIMPLE_US_WEIGHTS["SOXX"])
        self.assertEqual(result["factor_weights"]["VIXY"], 0.0)
        self.assertEqual(result["factor_weights"]["QQQ"], 45.0)
        self.assertEqual(result["effective_factor_weights"]["SOXX"], 40.0)
        self.assertEqual(result["effective_factor_weights"]["QQQ"], 45.0)
        self.assertIsNone(result["component_scores"]["VIXY"])
        self.assertFalse(result["factor_rows"]["VIXY"]["freshness_ok"])

    def test_vixy_quote_age_excludes_only_stale_reference_input(self):
        fresh_snapshot = {
            key: snap(
                -40.0 if key in {"VIXY", "USO", "UUP"} else 40.0,
                key, key if key not in {"QQQ", "SOXX"} else "",
                age=10.0,
            )
            for key in SIMPLE_US_WEIGHTS
        }
        old_snapshot = {
            key: dict(value) for key, value in fresh_snapshot.items()
        }
        for key, value in old_snapshot.items():
            value["age_sec"] = 10 * 24 * 3600.0
            value["timestamp"] = NOW - 10 * 24 * 3600.0
            value["trend_age_sec"] = 12 * 24 * 3600.0
            value["usa_support_trend_age_sec"] = 12 * 24 * 3600.0

        fresh = score_usa_decision(fresh_snapshot, now_ts=NOW)
        old = score_usa_decision(old_snapshot, now_ts=NOW)

        self.assertEqual(fresh["status"], "READY")
        self.assertEqual(old["status"], "PARTIAL")
        self.assertAlmostEqual(old["score"], fresh["score"], places=6)
        self.assertAlmostEqual(old["confidence"], fresh["confidence"], places=6)
        self.assertIsNotNone(fresh["component_scores"]["VIXY"])
        self.assertIsNone(old["component_scores"]["VIXY"])
        for key in ("QQQ", "SOXX", "USO", "IEF", "UUP"):
            self.assertEqual(old["component_scores"][key], fresh["component_scores"][key])
        self.assertEqual(old["factor_weights"]["VIXY"], 0.0)
        self.assertGreater(old["factor_weights"]["QQQ"], fresh["factor_weights"]["QQQ"])
        self.assertFalse(old["factor_rows"]["VIXY"]["freshness_ok"])

    def test_vixy_sparse_trend_is_excluded_when_its_completed_bar_is_stale(self):
        snapshot = {
            key: snap(
                40.0 if key not in {"VIXY", "USO", "UUP"} else -40.0,
                key, key if key in {"VIXY", "USO", "IEF", "UUP"} else "",
                age=8 * 24 * 3600.0,
            )
            for key in SIMPLE_US_WEIGHTS
        }
        snapshot["VIXY"]["trend_age_sec"] = 20 * 24 * 3600.0
        snapshot["VIXY"]["usa_support_trend"] = {
            "ready": True,
            "trend_score": -40.0,
            "trend_direction": "BEARISH",
            "basis": "SUPPORT_SPARSE_5M_REGRESSION",
            "five_minute_bars": 4,
            "required_bars": 4,
            "regression_r2": 1.0,
        }
        snapshot["VIXY"]["usa_support_trend_age_sec"] = 20 * 24 * 3600.0

        result = score_usa_decision(snapshot, now_ts=NOW)
        row = result["factor_rows"]["VIXY"]
        self.assertIsNone(result["component_scores"]["VIXY"])
        self.assertAlmostEqual(row["trend_quality_factor"], 1.0)
        self.assertFalse(row["freshness_ok"])
        self.assertIn("stale", row["missing_fields"])
        self.assertEqual(result["effective_factor_weights"]["VIXY"], 0.0)
        self.assertEqual(result["factor_weights"]["VIXY"], 0.0)
        self.assertNotIn("trend_freshness_factor", row)

    def test_vixy_sparse_r2_is_diagnostic_but_stale_price_is_not_scored(self):
        snapshot = {
            key: snap(
                40.0 if key not in {"VIXY", "USO", "UUP"} else -40.0,
                key, key if key in {"VIXY", "USO", "IEF", "UUP"} else "",
                age=15 * 24 * 3600.0,
            )
            for key in SIMPLE_US_WEIGHTS
        }
        snapshot["VIXY"]["trend_age_sec"] = 18 * 24 * 3600.0
        snapshot["VIXY"]["usa_support_trend"] = {
            "ready": True,
            "trend_score": -40.0,
            "trend_direction": "BEARISH",
            "basis": "SUPPORT_SPARSE_5M_REGRESSION",
            "five_minute_bars": 4,
            "required_bars": 4,
            "regression_r2": 0.01,
        }
        snapshot["VIXY"]["usa_support_trend_age_sec"] = 18 * 24 * 3600.0

        result = score_usa_decision(snapshot, now_ts=NOW)
        row = result["factor_rows"]["VIXY"]
        self.assertAlmostEqual(row["trend_quality_factor"], 0.1)
        self.assertFalse(row["freshness_ok"])
        self.assertEqual(row["signal_quality_factor"], 1.0)
        self.assertIsNone(result["component_scores"]["VIXY"])
        self.assertEqual(result["effective_factor_weights"]["VIXY"], 0.0)
        self.assertEqual(result["factor_weights"]["VIXY"], 0.0)

    def test_vixy_old_trend_without_current_momentum_is_excluded_as_stale(self):
        snapshot = {
            key: snap(
                40.0 if key not in {"VIXY", "USO", "UUP"} else -40.0,
                key, key if key not in {"QQQ", "SOXX"} else "",
                age=10 * 24 * 3600.0,
            )
            for key in SIMPLE_US_WEIGHTS
        }
        snapshot["VIXY"]["source_frequency"] = "5m"
        snapshot["VIXY"]["usa_support_trend"] = {
            "ready": True,
            "trend_score": -40.0,
            "trend_direction": "BEARISH",
            "basis": "SUPPORT_SPARSE_5M_REGRESSION",
            "five_minute_bars": 4,
            "required_bars": 4,
            "regression_r2": 1.0,
        }
        snapshot["VIXY"]["usa_support_trend_age_sec"] = 14 * 24 * 3600.0

        result = score_usa_decision(snapshot, now_ts=NOW)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertIsNotNone(result["score"])
        self.assertIsNone(result["component_scores"]["VIXY"])
        self.assertFalse(result["factor_rows"]["VIXY"]["freshness_ok"])
        self.assertIn("stale", result["factor_rows"]["VIXY"]["missing_fields"])

    def test_vixy_latest_momentum_can_contribute_while_sparse_trend_is_waiting(self):
        snapshot = {
            key: snap(
                40.0 if key not in {"VIXY", "USO", "UUP"} else -40.0,
                key, key if key in {"VIXY", "USO", "IEF", "UUP"} else "",
                age=5.0,
            )
            for key in SIMPLE_US_WEIGHTS
        }
        snapshot["VIXY"]["trend_score"] = None
        snapshot["VIXY"]["trend"] = {
            "ready": False,
            "five_minute_bars": 7,
            "required_bars": 10,
            "reason": "희소 5m 완료봉 부족(7/10)",
        }
        snapshot["VIXY"]["trend_age_sec"] = 600.0
        snapshot["VIXY"].update({
            "change_1m_pct": 0.2,
            "change_5m_pct": 0.7,
            "change_15m_pct": 1.2,
        })

        result = score_usa_decision(snapshot, now_ts=NOW)
        row = result["factor_rows"]["VIXY"]
        expected = -0.40 * (row["momentum_score"] / 100.0) * 100.0
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(row["momentum_fallback"], "MOMENTUM_ONLY")
        self.assertAlmostEqual(result["component_scores"]["VIXY"], expected, places=2)
        self.assertAlmostEqual(row["signal_quality_factor"], 0.40)
        self.assertAlmostEqual(
            result["effective_factor_weights"]["VIXY"], 25.0 * 0.40, places=2
        )

    def test_all_directional_usa_etfs_use_latest_momentum_when_trend_is_unavailable(self):
        snapshot = {}
        for key, weight in SIMPLE_US_WEIGHTS.items():
            age = 3 * 3600.0
            row = snap(
                25.0 if key in {"IEF", "UUP"} else 0.0,
                key,
                key if key not in {"QQQ", "SOXX"} else "",
                age=age,
            )
            row["source_frequency"] = "5m" if key in {"IEF", "UUP"} else "1m"
            row["timestamp"] = NOW - age
            row["trend_score"] = 25.0 if key in {"IEF", "UUP"} else None
            row["trend"] = {
                "ready": key in {"IEF", "UUP"},
                "trend_score": 25.0 if key in {"IEF", "UUP"} else None,
                "five_minute_bars": 10 if key in {"IEF", "UUP"} else 3,
                "required_bars": 10,
            }
            row.update({
                "change_1m_pct": 0.2,
                "change_5m_pct": 0.7,
                "change_15m_pct": 1.2,
            })
            snapshot[key] = row

        result = score_usa_decision(snapshot, now_ts=NOW)

        self.assertEqual(result["status"], "PARTIAL")
        for key in ("QQQ", "SOXX", "USO"):
            with self.subTest(symbol=key):
                row = result["factor_rows"][key]
                self.assertIsNotNone(result["component_scores"][key])
                self.assertEqual(row["momentum_fallback"], "MOMENTUM_ONLY")
                self.assertAlmostEqual(row["signal_quality_factor"], 0.40)
                self.assertAlmostEqual(
                    result["effective_factor_weights"][key],
                    result["factor_weights"][key] * 0.40,
                )
        self.assertIsNone(result["component_scores"]["VIXY"])
        self.assertFalse(result["factor_rows"]["VIXY"]["freshness_ok"])

        # IEF/UUP intentionally remain slow-context trend inputs. Their latest
        # completed trend is retained; intraday quote momentum is not replayed.
        for key in ("IEF", "UUP"):
            with self.subTest(symbol=key):
                row = result["factor_rows"][key]
                self.assertIsNotNone(result["component_scores"][key])
                self.assertEqual(row["momentum_fallback"], "TREND_ONLY")
                self.assertAlmostEqual(row["signal_quality_factor"], 0.60)
                self.assertAlmostEqual(
                    result["effective_factor_weights"][key],
                    SIMPLE_US_WEIGHTS[key] * 0.60,
                )


    def test_all_stale_support_etfs_are_excluded_and_core_weights_rebalanced(self):
        snapshot = {
            key: snap(
                35.0,
                key, key if key not in {"QQQ", "SOXX"} else "",
                age=30.0 if key in {"QQQ", "SOXX"} else 2 * 24 * 3600.0,
            )
            for key in SIMPLE_US_WEIGHTS
        }
        result = score_usa_decision(snapshot, now_ts=NOW)

        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["core_etf_aligned"])
        self.assertEqual(result["core_etf_direction"], "BULLISH")
        for key in ("VIXY", "USO", "IEF", "UUP"):
            with self.subTest(symbol=key):
                self.assertIsNone(result["component_scores"][key])
                self.assertEqual(result["factor_weights"][key], 0.0)
                self.assertFalse(result["factor_rows"][key]["freshness_ok"])
        self.assertAlmostEqual(sum(result["factor_weights"].values()), 100.0, places=5)
        self.assertAlmostEqual(result["factor_weights"]["QQQ"], 33.333333, places=4)
        self.assertAlmostEqual(result["factor_weights"]["SOXX"], 66.666667, places=4)
        self.assertEqual(set(result["support_etf_excluded"]), {"VIXY", "USO", "IEF", "UUP"})

    def test_usa_slow_context_sparse_trend_uses_multi_session_window(self):
        # IEF/UUP may have long gaps between completed candles across sessions.
        # Slow-context regression uses real bars and tolerates those gaps.
        stamps = [NOW - 2 * 3600.0, NOW - 3600.0, NOW - 1200.0, NOW - 900.0]
        bars = [
            {
                "timestamp": stamp,
                "open": 100.0 + index * 0.25,
                "high": 100.1 + index * 0.25,
                "low": 99.9 + index * 0.25,
                "close": 100.0 + index * 0.25,
                "volume": 100.0,
            }
            for index, stamp in enumerate(stamps)
        ]
        result = analyze_support_sparse_intraday_trend(
            bars,
            interval_minutes=5,
            window_minutes=72.0 * 60.0,
            max_gap_minutes=72.0 * 60.0,
        )
        self.assertTrue(result["ready"], result["reason"])
        self.assertEqual(result["five_minute_bars"], 4)
        self.assertGreater(result["trend_score"], 0.0)
        self.assertEqual(result["last_bar_timestamp"], stamps[-1])

    def test_usa_support_sparse_trend_fallback_uses_real_completed_bars(self):
        bars = [
            {
                "timestamp": NOW - 1800.0 + index * 300.0,
                "open": 100.0 + index * 0.15,
                "high": 100.1 + index * 0.15,
                "low": 99.9 + index * 0.15,
                "close": 100.0 + index * 0.15,
                "volume": 100.0,
            }
            for index in range(6)
        ]
        result = analyze_support_sparse_intraday_trend(bars, interval_minutes=5)
        self.assertTrue(result["ready"])
        self.assertEqual(result["basis"], "SUPPORT_SPARSE_5M_REGRESSION")
        self.assertEqual(result["five_minute_bars"], 6)
        self.assertEqual(result["required_bars"], 4)
        self.assertGreater(result["trend_score"], 0.0)
        self.assertAlmostEqual(result["regression_r2"], 1.0, places=4)


    def test_usa_sparse_regression_r2_reduces_support_weight_but_keeps_vixy_momentum(self):
        snapshot = {
            key: snap(
                -40.0 if key in {"VIXY", "USO", "UUP"} else 40.0,
                key, key if key not in {"QQQ", "SOXX"} else "",
            )
            for key in SIMPLE_US_WEIGHTS
        }
        snapshot["VIXY"]["usa_support_trend"] = {
            "ready": True,
            "trend_score": -40.0,
            "trend_direction": "BEARISH",
            "basis": "SUPPORT_SPARSE_5M_REGRESSION",
            "five_minute_bars": 4,
            "required_bars": 4,
            "regression_r2": 0.01,
        }
        snapshot["VIXY"]["usa_support_trend_age_sec"] = 10.0
        snapshot["VIXY"].update({
            "change_1m_pct": 0.20,
            "change_5m_pct": 0.70,
            "change_15m_pct": 1.20,
        })

        result = score_usa_decision(snapshot, now_ts=NOW)
        row = result["factor_rows"]["VIXY"]
        self.assertEqual(result["status"], "READY")
        self.assertAlmostEqual(row["trend_quality_r2"], 0.01, places=4)
        self.assertAlmostEqual(row["trend_quality_factor"], 0.10, places=4)
        self.assertAlmostEqual(row["trend_quality_adjusted_score"], -4.0, places=2)
        self.assertLess(result["component_scores"]["VIXY"], 0.0)
        self.assertGreater(row["momentum_score"], 0.0)
        self.assertAlmostEqual(row["signal_quality_factor"], 0.46, places=4)
        self.assertLess(result["factor_weights"]["VIXY"], SIMPLE_US_WEIGHTS["VIXY"])
        self.assertAlmostEqual(sum(result["factor_weights"].values()), 100.0, places=5)
        self.assertTrue(any(
            "VIXY" in item and "R²=0.01" in item
            for item in result["signal_quality_fallbacks"]
        ))

    def test_sparse_support_regression_does_not_claim_structure_from_four_candles(self):
        bars = []
        for index, minutes in enumerate((0, 10, 20, 35)):
            close = 100.0 - index * 0.4
            bars.append({
                "timestamp": NOW - (35 - minutes) * 60.0,
                "open": close + 0.05,
                "high": close + 0.10,
                "low": close - 0.10,
                "close": close,
                "volume": 20.0,
            })

        result = analyze_support_sparse_intraday_trend(
            bars, interval_minutes=5
        )

        self.assertTrue(result["ready"], result["reason"])
        self.assertEqual(result["five_minute_bars"], 4)
        self.assertEqual(result["structure_method"], "CONFIRMED_SWING_PIVOTS")
        self.assertEqual(result["structure_pattern"], "UNCONFIRMED")
        self.assertEqual(result["structure_pivot_counts"], {"high": 0, "low": 0})

    def test_usa_support_sparse_trend_fallback_rejects_one_bar(self):
        result = analyze_support_sparse_intraday_trend(
            [{"timestamp": NOW - 300.0, "close": 100.0}],
            interval_minutes=5,
        )
        self.assertFalse(result["ready"])
        self.assertEqual(result["trend_score"], None)


    def test_stale_soxx_core_input_blocks_direction_confirmation(self):
        result = score_usa_decision({
            "off_session": False,
            "QQQ": snap(40, "QQQ"),
            "SOXX": snap(40, "SOXX", age=37297.0),
            "VIXY": snap(30, "VIXY", "VIXY"),
            "USO": snap(25, "USO", "USO"),
            "IEF": snap(10, "IEF", "IEF"),
            "UUP": snap(10, "UUP", "UUP"),
        }, now_ts=NOW)

        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertIsNone(result["component_scores"]["SOXX"])
        self.assertFalse(result["core_etf_ready"])
        self.assertIn("SOXX", result["core_etf_missing"])
        self.assertFalse(result["factor_rows"]["SOXX"]["freshness_ok"])


    def test_stale_one_minute_soxx_core_is_rejected(self):
        soxx = snap(40, "SOXX", age=250.0)
        soxx["source_frequency"] = "1m"
        soxx["trend_source_frequency"] = "5m"
        result = score_usa_decision({
            "off_session": False,
            "QQQ": snap(40, "QQQ"),
            "SOXX": soxx,
            "VIXY": snap(30, "VIXY", "VIXY"),
            "USO": snap(25, "USO", "USO"),
            "IEF": snap(10, "IEF", "IEF"),
            "UUP": snap(10, "UUP", "UUP"),
        }, now_ts=NOW)

        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertIsNone(result["component_scores"]["SOXX"])
        self.assertEqual(result["factor_rows"]["SOXX"]["freshness_limit_sec"], 180.0)


    def test_fresh_native_five_minute_soxx_uses_trend_only(self):
        soxx = snap(20, "SOXX", age=250.0)
        soxx["source_frequency"] = "5m"
        result = score_usa_decision({
            "off_session": False,
            "QQQ": snap(10, "QQQ"),
            "SOXX": soxx,
            "VIXY": snap(30, "VIXY", "VIXY"),
            "USO": snap(-25, "USO", "USO"),
            "IEF": snap(10, "IEF", "IEF"),
            "UUP": snap(10, "UUP", "UUP"),
        }, now_ts=NOW)

        self.assertEqual(result["status"], "READY")
        self.assertIsNotNone(result["score"])
        self.assertEqual(result["factor_rows"]["SOXX"]["freshness_limit_sec"], 300.0)
        self.assertEqual(result["factor_rows"]["SOXX"]["momentum_fallback"], "TREND_ONLY")


    def test_usa_day_core_uses_previous_regular_trend_or_observed_momentum(self):
        snapshot = {
            key: snap(
                -30.0 if key in {"VIXY", "USO", "UUP"} else 30.0,
                key, key if key not in {"QQQ", "SOXX"} else "",
            )
            for key in SIMPLE_US_WEIGHTS
        }
        for key, bars in (("QQQ", 4), ("SOXX", 3)):
            snapshot[key]["session"] = "DAY"
            snapshot[key]["trend_score"] = None
            snapshot[key]["trend"] = {
                "ready": False,
                "trend_score": None,
                "five_minute_bars": bars,
                "required_bars": 10,
                "reason": f"희소 5m 완료봉 부족({bars}/10)",
            }
        snapshot["QQQ"]["usa_day_anchor_trend"] = {
            "ready": True,
            "trend_score": 40.0,
            "trend_direction": "BULLISH",
            "five_minute_bars": 78,
            "required_bars": 10,
            "basis": "COMPLETED_5M_TREND",
        }

        result = score_usa_decision(snapshot, now_ts=NOW)

        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["core_etf_aligned"])
        self.assertIsNotNone(result["component_scores"]["QQQ"])
        self.assertIsNotNone(result["component_scores"]["SOXX"])
        self.assertAlmostEqual(result["factor_rows"]["QQQ"]["trend_score"], 40.0)
        self.assertAlmostEqual(result["factor_weights"]["QQQ"], 33.333333, places=4)
        self.assertAlmostEqual(result["factor_weights"]["SOXX"], 66.666667, places=4)
        self.assertEqual(result["factor_rows"]["SOXX"]["momentum_fallback"], "MOMENTUM_ONLY")
        self.assertIn("직전 REGULAR", result["reason"])
        self.assertIn("DAY 초기 추세 미확정", result["reason"])


    def test_usa_regular_uses_momentum_without_day_core_warmup_fallback(self):
        snapshot = {
            key: snap(
                -30.0 if key in {"VIXY", "USO", "UUP"} else 30.0,
                key, key if key not in {"QQQ", "SOXX"} else "",
            )
            for key in SIMPLE_US_WEIGHTS
        }
        for key, bars in (("QQQ", 4), ("SOXX", 3)):
            snapshot[key]["session"] = "REGULAR"
            snapshot[key]["trend_score"] = None
            snapshot[key]["trend"] = {
                "ready": False,
                "trend_score": None,
                "five_minute_bars": bars,
                "required_bars": 10,
                "reason": f"희소 5m 완료봉 부족({bars}/10)",
            }
            snapshot[key]["usa_day_anchor_trend"] = {
                "ready": True,
                "trend_score": 40.0,
                "trend_direction": "BULLISH",
                "five_minute_bars": 78,
                "required_bars": 10,
            }

        result = score_usa_decision(snapshot, now_ts=NOW)
        self.assertEqual(result["status"], "READY")
        for key in ("QQQ", "SOXX"):
            self.assertIsNotNone(result["component_scores"][key])
            row = result["factor_rows"][key]
            self.assertEqual(row["momentum_fallback"], "MOMENTUM_ONLY")
            self.assertIsNone(row["trend_score"])
        self.assertFalse(any(
            "직전 REGULAR 완료" in item
            for item in result.get("trend_fallbacks", [])
        ))


    def test_usa_old_uso_support_is_excluded_without_blocking_core(self):
        result = score_usa_decision({
            "off_session": False,
            "QQQ": snap(40, "QQQ"),
            "SOXX": snap(20, "SOXX"),
            "VIXY": snap(30, "VIXY", "VIXY"),
            "USO": snap(-25, "USO", "USO", age=24862.0),
            "IEF": snap(10, "IEF", "IEF"),
            "UUP": snap(10, "UUP", "UUP"),
        }, now_ts=NOW)

        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["core_etf_aligned"])
        self.assertIsNotNone(result["score"])
        self.assertIsNone(result["component_scores"]["USO"])
        self.assertFalse(result["factor_rows"]["USO"]["freshness_ok"])
        self.assertEqual(result["factor_weights"]["USO"], 0.0)

    def test_usa_bearish_risk_factors_reduce_score(self):
        result = score_usa_decision({
            "QQQ": snap(-60, "QQQ"),
            "SOXX": snap(-50, "SOXX"),
            "VIXY": snap(70, "VIXY", "VIXY"),
            "USO": snap(50, "USO", "USO"),
            "IEF": snap(-60, "IEF", "IEF"),
            "UUP": snap(60, "UUP", "UUP"),
        }, now_ts=NOW)
        self.assertEqual(result["status"], "READY")
        self.assertLess(result["score"], -18.0)
        self.assertEqual(result["direction"], "BEARISH")


    def test_missing_primary_usa_core_anchor_fails_closed(self):
        result = score_usa_decision({
            "QQQ": None, "SOXX": snap(50), "VIXY": snap(20),
        }, now_ts=NOW)
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertIsNone(result["score"])
        self.assertFalse(result["core_etf_ready"])
        self.assertIn("QQQ", result["core_etf_missing"])

    def test_partial_result_keeps_score_but_requires_directional_consensus(self):
        engine = DecisionEngine(
            kor_scorer=lambda snapshot: {
                "status": "PARTIAL", "score": 35.0, "confidence": 80.0,
                "direction": "BULLISH", "reason": "one supporting input missing"
            },
            usa_scorer=lambda snapshot: {
                "status": "PARTIAL", "score": -35.0, "confidence": 45.0,
                "direction": "BEARISH", "reason": "low available consensus"
            },
        )
        kor = engine.evaluate_kor(snapshot={})
        usa = engine.evaluate_usa(snapshot={})
        self.assertEqual(kor["status"], "PARTIAL")
        self.assertEqual(kor["direction"], "BULLISH")
        self.assertEqual(kor["score"], 35.0)
        self.assertEqual(usa["status"], "PARTIAL")
        self.assertEqual(usa["direction"], "NEUTRAL")
        self.assertEqual(usa["decision"], "WAIT")
        self.assertEqual(usa["score"], -35.0)




    def test_native_5m_input_uses_trend_only_without_fabricating_momentum(self):
        snapshot = {
            key: snap(40.0, key, key if key not in {"QQQ", "SOXX"} else "")
            for key in SIMPLE_US_WEIGHTS
        }
        for row in snapshot.values():
            row["source_frequency"] = "5m"
        result = score_usa_decision(snapshot, now_ts=NOW)
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["core_etf_aligned"])
        self.assertIsNotNone(result["score"])
        self.assertTrue(all(
            result["factor_rows"][key]["momentum_fallback"] == "TREND_ONLY"
            for key in SIMPLE_US_WEIGHTS
        ))
        self.assertTrue(all(
            "completed 1m/5m/15m momentum"
            not in result["factor_rows"][key]["missing_fields"]
            for key in SIMPLE_US_WEIGHTS
        ))

    def test_kor_momentum_uses_real_elapsed_time_not_row_positions(self):
        from forecast_engine import momentum_features_from_bars

        bars = [
            {
                "timestamp": NOW - (24 - index) * 60.0,
                "close": 100.0 + index * 0.1,
            }
            for index in range(25)
        ]
        complete = momentum_features_from_bars(bars)
        self.assertTrue(all(value is not None for value in complete.values()))

        # Remove the 15m reference candle and its preceding minute. The engine
        # must not pretend the earlier print is exactly 15 minutes old.
        missing = {NOW - 900.0, NOW - 960.0}
        gapped = [
            row for row in bars if row["timestamp"] not in missing
        ]
        partial = momentum_features_from_bars(gapped)
        self.assertIsNotNone(partial["change_1m_pct"])
        self.assertIsNotNone(partial["change_5m_pct"])
        self.assertIsNone(partial["change_15m_pct"])

    def test_available_momentum_horizons_are_normalized_without_missing_horizon(self):
        snapshot = {
            key: snap(40.0, key, key if key not in {"QQQ", "SOXX"} else "")
            for key in SIMPLE_US_WEIGHTS
        }
        snapshot["QQQ"].pop("change_15m_pct")
        result = score_usa_decision(snapshot, now_ts=NOW)
        self.assertEqual(result["status"], "READY")
        self.assertIsNotNone(result["factor_rows"]["QQQ"]["momentum_score"])
        self.assertFalse(result["factor_rows"]["QQQ"]["momentum_fallback"])




    def test_usa_requires_fresh_aligned_qqq_soxx_and_treats_other_etfs_as_optional(self):
        complete = {
            key: snap(35.0, key, key if key not in {"QQQ", "SOXX"} else "")
            for key in SIMPLE_US_WEIGHTS
        }
        for missing_key in SIMPLE_US_WEIGHTS:
            with self.subTest(missing=missing_key):
                incomplete = {key: dict(value) for key, value in complete.items()}
                incomplete[missing_key] = None
                result = score_usa_decision(incomplete, now_ts=NOW)
                if missing_key in {"QQQ", "SOXX"}:
                    self.assertEqual(result["status"], "DATA_WAIT")
                    self.assertFalse(result["core_etf_ready"])
                else:
                    self.assertEqual(result["status"], "READY")
                    self.assertTrue(result["core_etf_aligned"])
                    self.assertIn(missing_key, result["support_etf_excluded"])
                self.assertIsNone(result["component_scores"][missing_key])
                self.assertEqual(result["factor_weights"][missing_key], 0.0)

        core_only = {key: dict(value) for key, value in complete.items()}
        for key in ("VIXY", "USO", "IEF", "UUP"):
            core_only[key] = None
        core_result = score_usa_decision(core_only, now_ts=NOW)
        self.assertEqual(core_result["status"], "READY")
        self.assertTrue(core_result["core_etf_aligned"])
        self.assertAlmostEqual(core_result["factor_weights"]["QQQ"], 33.333333, places=4)
        self.assertAlmostEqual(core_result["factor_weights"]["SOXX"], 66.666667, places=4)
        self.assertAlmostEqual(sum(core_result["factor_weights"].values()), 100.0, places=5)


    def test_usa_ief_uup_old_context_is_excluded_as_stale_support(self):
        snapshot = {
            key: snap(
                -40.0 if key in {"VIXY", "USO", "UUP"} else 40.0,
                key, key if key in {"VIXY", "USO", "IEF", "UUP"} else "",
                age=4 * 3600.0 if key in {"IEF", "UUP"} else 10.0,
            )
            for key in SIMPLE_US_WEIGHTS
        }
        result = score_usa_decision(snapshot, now_ts=NOW)
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["core_etf_aligned"])
        for key in ("IEF", "UUP"):
            self.assertIsNone(result["component_scores"][key])
            self.assertFalse(result["factor_rows"][key]["freshness_ok"])
            self.assertEqual(result["factor_weights"][key], 0.0)


    def test_usa_old_persisted_ief_uup_trend_is_excluded_as_stale_support(self):
        snapshot = {
            key: snap(
                -35.0 if key in {"VIXY", "USO", "UUP"} else 35.0,
                key, key if key in {"VIXY", "USO", "IEF", "UUP"} else "",
            )
            for key in SIMPLE_US_WEIGHTS
        }
        for key in ("IEF", "UUP"):
            snapshot[key]["trend"] = {
                "ready": False,
                "trend_score": None,
                "five_minute_bars": 2,
                "required_bars": 10,
                "reason": "sparse current candles",
            }
            snapshot[key]["usa_support_trend"] = {
                "ready": True,
                "trend_score": 28.0,
                "trend_direction": "BULLISH",
                "basis": "SUPPORT_SPARSE_5M_REGRESSION",
                "regression_r2": 0.81,
                "five_minute_bars": 4,
                "last_bar_timestamp": NOW - 6 * 3600.0,
            }
            snapshot[key]["usa_support_trend_age_sec"] = 6 * 3600.0
            snapshot[key]["change_1m_pct"] = 99.0
            snapshot[key]["change_5m_pct"] = 99.0
            snapshot[key]["change_15m_pct"] = 99.0

        result = score_usa_decision(snapshot, now_ts=NOW)
        self.assertEqual(result["status"], "READY")
        for key in ("IEF", "UUP"):
            self.assertIsNone(result["component_scores"][key])
            self.assertFalse(result["factor_rows"][key]["freshness_ok"])
            self.assertEqual(result["factor_weights"][key], 0.0)


    def test_usa_day_session_excludes_old_optional_macro_context(self):
        result = score_usa_decision({
            "off_session": True,
            "QQQ": snap(20, "QQQ", age=30.0),
            "SOXX": snap(25, "SOXX", age=30.0),
            "VIXY": snap(30, "VIXY", "VIXY", age=30.0),
            "USO": snap(-25, "USO", "USO", age=30.0),
            "IEF": snap(25, "IEF", "IEF", age=14_400.0),
            "UUP": None,
        }, now_ts=NOW)
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["core_etf_aligned"])
        self.assertIsNotNone(result["score"])
        self.assertIsNone(result["component_scores"]["IEF"])
        self.assertFalse(result["factor_rows"]["IEF"]["freshness_ok"])
        self.assertEqual(result["factor_weights"]["IEF"], 0.0)


    def test_qqq_soxx_core_disagreement_keeps_direction_wait(self):
        inputs = {
            key: snap(-7.14, key, key if key not in {"QQQ", "SOXX"} else "")
            for key in SIMPLE_US_WEIGHTS
        }
        inputs["QQQ"]["trend_score"] = 100.0
        for key in ("VIXY", "USO", "UUP"):
            inputs[key]["trend_score"] = -100.0
        result = score_usa_decision(inputs, now_ts=NOW)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertFalse(result["core_etf_aligned"])
        self.assertEqual(result["core_etf_direction"], "WAIT")
        self.assertNotEqual(result["direction"], "BULLISH")

    def test_direction_thresholds_are_inclusive_plus_minus_ten(self):
        cases = (
            (10.0, "BULLISH"),
            (9.99, "NEUTRAL"),
            (0.0, "NEUTRAL"),
            (-9.99, "NEUTRAL"),
            (-10.0, "BEARISH"),
        )
        for score, expected in cases:
            with self.subTest(score=score):
                engine = DecisionEngine(
                    kor_scorer=lambda snapshot, value=score: {
                        "status": "READY", "score": value,
                    },
                    usa_scorer=lambda snapshot, value=score: {
                        "status": "READY", "score": value,
                    },
                )
                self.assertEqual(engine.evaluate_kor(snapshot={})["direction"], expected)
                self.assertEqual(engine.evaluate_usa(snapshot={})["direction"], expected)

    def test_duplicate_completed_bar_refreshes_result_without_new_sample(self):
        calls = {"kor": 0, "usa": 0}

        def kor_scorer(snapshot):
            calls["kor"] += 1
            return {"status": "READY", "score": 25.0}

        def usa_scorer(snapshot):
            calls["usa"] += 1
            return {"status": "READY", "score": -25.0}

        engine = DecisionEngine(kor_scorer=kor_scorer, usa_scorer=usa_scorer)
        first = engine.evaluate_minute("USA", "20261201-1000", snapshot={})
        duplicate = engine.evaluate_minute("USA", "20261201-1000", snapshot={})
        kor = engine.evaluate_minute("KOR", "20261201-1000", snapshot={})
        kor_duplicate = engine.evaluate_minute("KOR", "20261201-1000", snapshot={})
        self.assertTrue(first["evaluated"])
        self.assertFalse(duplicate["evaluated"])
        self.assertTrue(duplicate["duplicate_bar"])
        self.assertFalse(kor_duplicate["evaluated"])
        self.assertTrue(kor_duplicate["duplicate_bar"])
        self.assertEqual(calls, {"kor": 2, "usa": 2})
        self.assertEqual(kor["direction"], "BULLISH")


    def test_duplicate_usa_bar_refresh_rechecks_stale_core_and_support_inputs(self):
        snapshot = {
            key: snap(20.0, key, key if key not in {"QQQ", "SOXX"} else "")
            for key in SIMPLE_US_WEIGHTS
        }
        engine = DecisionEngine(
            usa_scorer=lambda value: score_usa_decision(value, now_ts=NOW)
        )
        first = engine.evaluate_minute("USA", "same-completed-key", snapshot=snapshot)
        self.assertEqual(first["status"], "READY")

        for value in snapshot.values():
            value["age_sec"] = 10 * 24 * 3600.0
            value["timestamp"] = NOW - 10 * 24 * 3600.0

        expected_reference = score_usa_decision(snapshot, now_ts=NOW)
        refreshed = engine.evaluate_minute("USA", "same-completed-key", snapshot=snapshot)
        self.assertEqual(expected_reference["status"], "DATA_WAIT")
        self.assertEqual(refreshed["status"], "DATA_WAIT")
        self.assertFalse(refreshed["evaluated"])
        self.assertTrue(refreshed["duplicate_bar"])
        details = refreshed["details"]
        self.assertFalse(details["core_etf_ready"])
        self.assertIsNone(details["component_scores"]["VIXY"])
        self.assertFalse(details["factor_rows"]["VIXY"]["freshness_ok"])
        self.assertEqual(details["factor_weights"]["VIXY"], 0.0)


if __name__ == "__main__":
    unittest.main()
