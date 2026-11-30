"""Regression tests for USA constituent scoring and KOR US-market context."""
import unittest
from unittest.mock import patch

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

    def test_usa_80_20_profile_uses_nq_as_reference_only(self):
        snap = self.snapshot()
        macro = {
            "US10Y": {**snap, "last": 4.1, "previous_close": 4.0},
            "VIX": {**snap, "day_change_pct": -6.0, "change_15m_pct": -1.0},
            "NQ": snap,
        }
        result = strategy.score_usa_market_regime({
            "weights": {"AAA": 100.0},
            "components": {"AAA": snap},
            "macro": macro,
            "errors": {},
        }, params={
            "constituent_weight": 80.0,
            "macro_weights": {"US10Y": 10.0, "VIX": 5.0, "DXY": 3.0, "WTI": 2.0},
            "min_component_coverage": 0.80,
            "min_macro_weight_coverage": 15.0,
            "required_macro_keys": ("US10Y", "VIX"),
            "max_data_age_sec": 180.0,
        })
        self.assertEqual(result["status"], "READY")
        self.assertIn("NQ", result["reference_macro_scores"])
        self.assertNotIn("NQ", result["macro_scores"])
        self.assertEqual(result["macro_coverage_points"], 15.0)
        expected_macro = (
            10.0 * strategy._macro_score("US10Y", macro["US10Y"])
            + 5.0 * strategy._macro_score("VIX", macro["VIX"])
        ) / 20.0 * 100.0
        self.assertAlmostEqual(result["macro_score"], expected_macro, places=2)

    def test_new_dynamic_soxx_holding_is_classified_as_a_constituent(self):
        snap = self.snapshot()
        with patch.object(
            strategy, "fetch_soxx_constituents",
            return_value=({"NEW_TICKER": 100.0}, "2026-11-30")
        ), patch.object(strategy, "fetch_yahoo_intraday_snapshot", return_value=snap):
            result = strategy.fetch_usa_market_snapshot(now_ts=1_795_000_100)
        self.assertIn("NEW_TICKER", result["components"])
        self.assertNotIn("NEW_TICKER", result["macro"])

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



if __name__ == "__main__":
    unittest.main()
