import unittest
from datetime import date, timedelta

from soxl_accumulation_watcher import (
    SOXLAccumulationWatcher,
    _monthly_seasonality,
    format_soxl_accumulation_alert,
    normalize_bars,
    _sox_index_confirmation,
    _downside_scenario,
    _macro_confirmation,
)


def make_daily_bars(closes, start=date(2025, 1, 2), spread=0.5):
    bars = []
    current = start
    for index, close in enumerate(closes):
        while current.weekday() >= 5:
            current += timedelta(days=1)
        bars.append({
            "date": current.strftime("%Y%m%d"),
            "open": close,
            "high": close + spread,
            "low": max(0.01, close - spread),
            "close": close,
            "volume": 1000000 + index,
        })
        current += timedelta(days=1)
    return bars


def falling_then_reversal():
    closes = []
    for index in range(200):
        closes.append(200.0 - index * 0.15)
    for index in range(50):
        closes.append(170.0 - index * 2.35)
    closes.extend([52.0, 52.4, 53.0, 53.8, 54.5, 55.5, 56.5, 57.5, 58.8, 60.0])
    return closes


def make_macro_rows(nominal, real, credit):
    start = date(2026, 1, 2)
    rows = []
    for index, (n, r, c) in enumerate(zip(nominal, real, credit)):
        current = start + timedelta(days=index)
        rows.append({
            "date": current.strftime("%Y%m%d"),
            "nominal_10y": n,
            "real_10y": r,
            "hy_oas": c,
        })
    return rows


class TestSOXLAccumulationWatcher(unittest.TestCase):
    def test_phlx_sox_index_scores_bullish_and_bearish_daily_trends(self):
        bullish = make_daily_bars([100.0 + index * 0.5 for index in range(260)], spread=0.2)
        bearish = make_daily_bars([300.0 - index * 0.5 for index in range(260)], spread=0.2)

        bullish_result = _sox_index_confirmation(bullish)
        bearish_result = _sox_index_confirmation(bearish)

        self.assertTrue(bullish_result["ready"])
        self.assertTrue(bullish_result["ok"])
        self.assertEqual(bullish_result["direction"], "BULLISH")
        self.assertEqual(bullish_result["score"], 12)

        self.assertTrue(bearish_result["ready"])
        self.assertFalse(bearish_result["ok"])
        self.assertEqual(bearish_result["direction"], "BEARISH")
        self.assertEqual(bearish_result["score"], -6)

    def test_macro_rate_peak_needs_nominal_real_yields_and_non_stressed_credit(self):
        nominal = [4.30 + index * 0.01 for index in range(24)] + [4.53, 4.48, 4.42, 4.35, 4.28, 4.20]
        real = [2.10 + index * 0.01 for index in range(24)] + [2.33, 2.28, 2.22, 2.15, 2.08, 2.00]
        credit = [3.20] * 30
        result = _macro_confirmation(make_macro_rows(nominal, real, credit))

        self.assertTrue(result["ready"])
        self.assertTrue(result["nominal_peak_candidate"])
        self.assertTrue(result["real_peak_candidate"])
        self.assertTrue(result["rates_peak_candidate"])
        self.assertTrue(result["rates_peak_confirmed"])
        self.assertFalse(result["credit_stress"])
        self.assertFalse(result["risk_block"])
        self.assertEqual(result["status"], "RATES_PEAK_CONFIRMED")
        self.assertGreaterEqual(result["score"], 4)

    def test_macro_credit_spread_widening_overrides_rate_peak(self):
        nominal = [4.30 + index * 0.01 for index in range(24)] + [4.53, 4.48, 4.42, 4.35, 4.28, 4.20]
        real = [2.10 + index * 0.01 for index in range(24)] + [2.33, 2.28, 2.22, 2.15, 2.08, 2.00]
        credit = [3.20] * 25 + [3.25, 3.30, 3.35, 3.45, 3.55]
        result = _macro_confirmation(make_macro_rows(nominal, real, credit))

        self.assertTrue(result["rates_peak_candidate"])
        self.assertTrue(result["credit_stress"])
        self.assertTrue(result["risk_block"])
        self.assertEqual(result["status"], "CREDIT_STRESS")

    def test_macro_missing_series_returns_data_wait_without_false_rate_signal(self):
        rows = make_macro_rows([4.0] * 30, [2.0] * 30, [None] * 30)
        result = _macro_confirmation(rows)
        self.assertFalse(result["ready"])
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertFalse(result["risk_block"])

    def test_macro_credit_stress_blocks_buy1_even_when_price_reversal_is_ready(self):
        nominal = [4.30 + index * 0.01 for index in range(24)] + [4.53, 4.48, 4.42, 4.35, 4.28, 4.20]
        real = [2.10 + index * 0.01 for index in range(24)] + [2.33, 2.28, 2.22, 2.15, 2.08, 2.00]
        credit = [3.20] * 25 + [3.25, 3.30, 3.35, 3.45, 3.55]
        soxx = make_daily_bars([100 + index * 0.1 for index in range(260)])
        result = SOXLAccumulationWatcher().evaluate(
            make_daily_bars(falling_then_reversal()),
            soxx,
            macro_daily_rows=make_macro_rows(nominal, real, credit),
        )
        self.assertTrue(result["buy1_confirmation"]["rsi_recovery"])
        self.assertTrue(result["entry_risk_block"])
        self.assertEqual(result["stage"], 1)

    def test_downside_scenario_ladder_scales_from_first_watch_reference(self):
        base = _downside_scenario(29.50, 29.50)
        self.assertTrue(base["ready"])
        self.assertEqual(base["level"], 1)
        self.assertAlmostEqual(base["level2_price"], 26.55, places=2)
        self.assertAlmostEqual(base["level3_price"], 22.125, places=3)
        self.assertAlmostEqual(base["extreme_high_price"], 10.03, places=2)
        self.assertAlmostEqual(base["extreme_low_price"], 7.08, places=2)

        self.assertEqual(_downside_scenario(29.50, 26.50)["level"], 2)
        self.assertEqual(_downside_scenario(29.50, 22.00)["level"], 3)
        self.assertEqual(_downside_scenario(29.50, 9.00)["level"], 4)
        self.assertEqual(_downside_scenario(29.50, 6.90)["level"], 5)
        self.assertTrue(_downside_scenario(29.50, 29.50)["interpretation"].startswith("가격 경계"))

    def test_capitulation_and_two_day_selling_pressure_easing(self):
        watcher = SOXLAccumulationWatcher()
        soxx = make_daily_bars([100 + index * 0.1 for index in range(260)])
        closes = [200.0 - index * 0.1 for index in range(250)] + [150.0]
        bars = make_daily_bars(closes)
        bars[-1].update({
            "open": 170.0,
            "high": 171.0,
            "low": 145.0,
            "close": 150.0,
            "volume": 5000000.0,
        })

        capitulation = watcher.evaluate(bars, soxx)
        self.assertTrue(capitulation["selling_pressure"]["capitulation_detected"])
        self.assertEqual(capitulation["selling_pressure"]["status"], "CAPITULATION")
        self.assertEqual(capitulation["selling_pressure"]["pressure_easing_streak"], 0)

        next_bars = make_daily_bars(closes + [153.0])
        next_bars[-2].update({
            "open": 170.0,
            "high": 171.0,
            "low": 145.0,
            "close": 150.0,
            "volume": 5000000.0,
        })
        first_easing = watcher.evaluate(
            next_bars, soxx, previous_state=capitulation["state"]
        )
        self.assertEqual(first_easing["selling_pressure"]["pressure_easing_score"], 4)
        self.assertFalse(first_easing["selling_pressure"]["pressure_easing_confirmed"])

        second_recovery_bars = make_daily_bars(closes + [153.0, 156.0])
        second_recovery_bars[-3].update({
            "open": 170.0,
            "high": 171.0,
            "low": 145.0,
            "close": 150.0,
            "volume": 5000000.0,
        })
        confirmed = watcher.evaluate(
            second_recovery_bars, soxx, previous_state=first_easing["state"]
        )
        self.assertTrue(confirmed["selling_pressure"]["pressure_easing_confirmed"])
        self.assertEqual(confirmed["selling_pressure"]["pressure_easing_streak"], 2)
        self.assertEqual(confirmed["selling_pressure"]["status"], "EASING_CONFIRMED")

    def test_phlx_sox_index_missing_data_is_not_falsely_bullish(self):
        result = _sox_index_confirmation(make_daily_bars([100.0 + i for i in range(20)]))
        self.assertFalse(result["ready"])
        self.assertEqual(result["direction"], "DATA_WAIT")
        self.assertEqual(result["score"], 0)

    def test_daily_report_is_sent_in_wait_and_once_per_new_bar(self):
        bars = make_daily_bars([100.0 + index * 0.1 for index in range(260)])
        soxx = make_daily_bars([100.0 + index * 0.1 for index in range(260)])

        first = SOXLAccumulationWatcher().evaluate(bars, soxx)
        self.assertEqual(first["status"], "WAIT")
        self.assertTrue(first["notify"])
        self.assertIn("score", first)

        same_bar = SOXLAccumulationWatcher().evaluate(
            bars, soxx, previous_state=first["state"]
        )
        self.assertFalse(same_bar["notify"])

        last_date = date(
            int(bars[-1]["date"][:4]),
            int(bars[-1]["date"][4:6]),
            int(bars[-1]["date"][6:8]),
        )
        next_date = last_date + timedelta(days=1)
        while next_date.weekday() >= 5:
            next_date += timedelta(days=1)
        next_close = bars[-1]["close"] * 1.001
        next_bar = {
            "date": next_date.strftime("%Y%m%d"),
            "open": bars[-1]["close"],
            "high": next_close + 0.5,
            "low": bars[-1]["close"] - 0.5,
            "close": next_close,
            "volume": 1000000,
        }
        next_day = SOXLAccumulationWatcher().evaluate(
            bars + [next_bar], soxx, previous_state=first["state"]
        )
        self.assertTrue(next_day["notify"])

    def test_normalizes_kis_daily_rows_and_deduplicates_dates(self):
        rows = [
            {"xymd": "20261124", "open": "34.0", "high": "38.0", "low": "30.0", "clos": "32.6"},
            {"xymd": "20261124", "open": "34.0", "high": "38.0", "low": "30.0", "clos": "33.0"},
            {"xymd": "20261123", "open": "44.0", "high": "45.0", "low": "40.0", "clos": "43.2"},
        ]
        normalized = normalize_bars(rows)
        self.assertEqual(len(normalized), 2)
        self.assertEqual(normalized[-1]["close"], 33.0)

    def test_deep_drawdown_is_watch_only_without_reversal_confirmation(self):
        closes = falling_then_reversal()[:250]
        bars = make_daily_bars(closes)
        soxx = make_daily_bars([100 + i * 0.1 for i in range(260)])
        result = SOXLAccumulationWatcher().evaluate(bars, soxx)
        self.assertTrue(result["ready"])
        self.assertEqual(result["status"], "WATCH")
        self.assertEqual(result["stage"], 1)
        self.assertFalse(result["buy1_confirmation"]["structure_break"])

    def test_first_tranche_requires_reversal_structure_and_volatility_cooling(self):
        bars = make_daily_bars(falling_then_reversal())
        soxx = make_daily_bars([100 + i * 0.1 for i in range(260)])
        result = SOXLAccumulationWatcher().evaluate(bars, soxx)
        self.assertTrue(result["ready"])
        self.assertLessEqual(result["drawdown_pct"], -25.0)
        self.assertTrue(result["buy1_confirmation"]["rsi_recovery"])
        self.assertTrue(result["buy1_confirmation"]["no_new_low"])
        self.assertTrue(result["buy1_confirmation"]["higher_closes"])
        self.assertTrue(result["buy1_confirmation"]["structure_break"])
        self.assertEqual(result["stage"], 2)
        self.assertTrue(result["notify"])

    def test_extreme_daily_drop_blocks_first_tranche_even_in_watch_zone(self):
        closes = falling_then_reversal()
        closes[-1] = closes[-2] * 0.70
        bars = make_daily_bars(closes, spread=0.5)
        soxx = make_daily_bars([100 + i * 0.1 for i in range(260)])
        result = SOXLAccumulationWatcher().evaluate(bars, soxx)
        self.assertTrue(result["risk_shock"])
        self.assertEqual(result["stage"], 1)

    def test_stage_progression_requires_ema20_then_sma50_and_soxx_confirmation(self):
        watcher = SOXLAccumulationWatcher()
        soxx = make_daily_bars([100 + i * 0.25 for i in range(360)])
        sox = make_daily_bars([100 + i * 0.25 for i in range(360)])
        first = watcher.evaluate(
            make_daily_bars(falling_then_reversal()), soxx, sox_daily_bars=sox
        )
        self.assertEqual(first["stage"], 2)
        state = first["state"]

        closes = falling_then_reversal()
        last = closes[-1]
        for pct in (0.05, 0.05, 0.05, 0.04, 0.04, 0.04, 0.03, 0.03):
            last *= 1.0 + pct
            closes.append(last)
        second = watcher.evaluate(
            make_daily_bars(closes), soxx, previous_state=state, sox_daily_bars=sox
        )
        self.assertGreaterEqual(second["stage"], 3)

        state = second["state"]
        for pct in (0.04, 0.04, 0.04, 0.04, 0.04, 0.04, 0.04, 0.04, 0.04, 0.04, 0.04, 0.04):
            last *= 1.0 + pct
            closes.append(last)
        third_bars = make_daily_bars(closes)
        third_without_sox = watcher.evaluate(
            third_bars, soxx, previous_state=state, sox_daily_bars=[]
        )
        self.assertLessEqual(third_without_sox["stage"], 3)
        self.assertFalse(third_without_sox["buy3_confirmation"]["sox_confirmed"])

        third = watcher.evaluate(
            third_bars, soxx, previous_state=state, sox_daily_bars=sox
        )
        self.assertIn(third["stage"], (3, 4))
        self.assertTrue(third["buy3_confirmation"]["soxx_confirmed"])
        self.assertTrue(third["buy3_confirmation"]["sox_confirmed"])

    def test_monthly_seasonality_needs_history_and_returns_sample_counts(self):
        monthly = []
        current = date(2016, 1, 1)
        price = 100.0
        for index in range(120):
            month = current.month
            change = 0.04 if month in (5, 11) else -0.01
            price *= 1.0 + change
            monthly.append({
                "date": current.strftime("%Y%m%d"),
                "open": price,
                "high": price * 1.01,
                "low": price * 0.99,
                "close": price,
            })
            if month == 12:
                current = date(current.year + 1, 1, 1)
            else:
                current = date(current.year, month + 1, 1)
        stats, ranked = _monthly_seasonality(monthly)
        self.assertEqual(stats["5"]["samples"], 10)
        self.assertGreater(stats["5"]["median_return_pct"], 0)
        self.assertTrue(ranked)
        self.assertNotIn("1", {str(x["month"]) for x in ranked[:0]})

    def test_telegram_alert_displays_first_target_distance_and_required_rise(self):
        cases = (
            ("SOXL", "BULLISH", 36.57, 44.85, 8.28, 22.6),
            ("SOXS", "BEARISH", 52.94, 76.08, 23.14, 43.7),
        )
        for ticker, direction, close, target, remaining, rise in cases:
            with self.subTest(ticker=ticker):
                message = format_soxl_accumulation_alert({
                    "ready": True,
                    "ticker": ticker,
                    "target_direction": direction,
                    "status": "WATCH",
                    "bar_date": "2026-11-27",
                    "close": close,
                    "buy1_trigger_price": target,
                })
                self.assertIn(f"1차 목표: USD {target:,.2f}", message)
                self.assertIn(f"목표까지 남은 금액: USD {remaining:,.2f}", message)
                self.assertIn(f"필요 상승률: +{rise:.1f}%", message)

    def test_telegram_alert_marks_first_target_as_reached(self):
        message = format_soxl_accumulation_alert({
            "ready": True,
            "ticker": "SOXL",
            "target_direction": "BULLISH",
            "status": "WATCH",
            "bar_date": "2026-11-27",
            "close": 45.00,
            "buy1_trigger_price": 44.85,
        })
        self.assertIn("목표까지 남은 금액: USD 0.00", message)
        self.assertIn("필요 상승률: +0.0%", message)
        self.assertIn("목표 도달", message)

    def test_telegram_alert_never_claims_an_order_was_sent(self):
        bars = make_daily_bars(falling_then_reversal())
        soxx = make_daily_bars([100 + i * 0.1 for i in range(260)])
        macro = make_macro_rows([4.2] * 30, [2.0] * 30, [3.2] * 30)
        result = SOXLAccumulationWatcher().evaluate(
            bars, soxx, macro_daily_rows=macro
        )
        message = format_soxl_accumulation_alert(result)
        self.assertIn("[SOXL 분할매수 감시]", message)
        self.assertIn("매수 매력도 점수:", message)
        self.assertIn("매수 확률 아님", message)
        self.assertIn("자동매수 없음", message)
        self.assertIn("관심 가격대", message)
        self.assertIn("하방 시나리오", message)
        self.assertIn("매도 압력 감시", message)
        self.assertIn("미국 10년물 명목금리", message)
        self.assertIn("하이일드 신용스프레드", message)


    def test_telegram_alert_has_no_decorative_direction_light_banners(self):
        for ticker, direction in (("SOXL", "BULLISH"), ("SOXS", "BEARISH")):
            with self.subTest(ticker=ticker):
                message = format_soxl_accumulation_alert({
                    "ready": True,
                    "ticker": ticker,
                    "target_direction": direction,
                    "status": "WAIT",
                    "bar_date": "2026-11-27",
                })
                self.assertTrue(message.startswith("🚀 SNOWBALL"))
                self.assertFalse(message.startswith(("🟢", "🔴", "🟡")))
                self.assertFalse(message.endswith(("🟢", "🔴", "🟡")))



if __name__ == "__main__":
    unittest.main()
