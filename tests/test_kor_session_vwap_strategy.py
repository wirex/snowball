import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from kor_session_vwap_strategy import (
    KOR_200,
    KOR_INVERSE,
    default_state,
    update_minute_bars,
    market_snapshot,
    evaluate_morning_entry,
    evaluate_afternoon_entry,
    evaluate_exit,
    analyze_usdkrw_series,
    score_1030_recommendation,
)

KST = ZoneInfo("Asia/Seoul")
TRADE_DATE = "2026-11-26"


def make_row(dt, close, high=None, low=None, volume=100):
    return {
        "stck_bsop_date": dt.strftime("%Y%m%d"),
        "stck_cntg_hour": dt.strftime("%H%M%S"),
        "stck_oprc": close,
        "stck_hgpr": high if high is not None else close + 0.1,
        "stck_lwpr": low if low is not None else close - 0.1,
        "stck_prpr": close,
        "cntg_vol": volume,
    }


def make_morning_rows():
    rows = []
    start = datetime(2026, 11, 26, 9, 0, tzinfo=KST)
    for minute in range(90):
        dt = start + timedelta(minutes=minute)
        if minute < 10:
            close = 100.0
            high, low = 100.5, 99.5
        elif minute < 88:
            close = 105.0
            high, low = 105.2, 104.8
        else:
            close = 106.0
            high, low = 106.2, 105.8
        rows.append(make_row(dt, close, high, low))
    # Current, still-forming minute must be discarded.
    rows.append(make_row(datetime(2026, 11, 26, 10, 30, tzinfo=KST), 120.0))
    return rows


def make_afternoon_rows():
    rows = []
    start = datetime(2026, 11, 26, 9, 0, tzinfo=KST)
    # 120 minutes of strong morning trading establish a higher VWAP.
    for minute in range(120):
        dt = start + timedelta(minutes=minute)
        rows.append(make_row(dt, 110.0, 110.2, 109.8, volume=100))
    rows.append(make_row(
        datetime(2026, 11, 26, 11, 0, tzinfo=KST),
        100.0, 101.0, 99.0, volume=100000,
    ))
    rows.append(make_row(
        datetime(2026, 11, 26, 11, 1, tzinfo=KST),
        101.0, 103.0, 100.0, volume=100,
    ))
    rows.append(make_row(
        datetime(2026, 11, 26, 11, 2, tzinfo=KST),
        99.0, 102.0, 98.0, volume=100,
    ))
    for minute in range(3, 32):
        dt = datetime(2026, 11, 26, 11, minute, tzinfo=KST)
        close = 99.0 if minute == 3 else 98.8
        high = 100.2 if minute == 3 else 100.0
        rows.append(make_row(dt, close, high, 98.0, volume=100))
    return rows


def make_afternoon_bullish_rows():
    rows = []
    start = datetime(2026, 11, 26, 9, 0, tzinfo=KST)
    for minute in range(120):
        dt = start + timedelta(minutes=minute)
        rows.append(make_row(dt, 110.0, 110.2, 109.8, volume=100))
    rows.append(make_row(
        datetime(2026, 11, 26, 11, 0, tzinfo=KST),
        100.0, 101.0, 99.0, volume=100000,
    ))
    rows.append(make_row(
        datetime(2026, 11, 26, 11, 1, tzinfo=KST),
        101.5, 102.0, 101.0, volume=100,
    ))
    rows.append(make_row(
        datetime(2026, 11, 26, 11, 2, tzinfo=KST),
        101.1, 103.0, 100.0, volume=100,
    ))
    rows.append(make_row(
        datetime(2026, 11, 26, 11, 3, tzinfo=KST),
        104.0, 104.5, 103.5, volume=100,
    ))
    for minute in range(4, 32):
        dt = datetime(2026, 11, 26, 11, minute, tzinfo=KST)
        rows.append(make_row(dt, 104.0, 104.5, 103.5, volume=100))
    return rows


class KorSessionVwapStrategyTests(unittest.TestCase):
    def test_completed_minute_bars_and_opening_range(self):
        now = datetime(2026, 11, 26, 10, 30, tzinfo=KST)
        state = update_minute_bars(default_state(TRADE_DATE), make_morning_rows(), now)
        self.assertFalse(any(
            bar["bar_key"] == "202611261030" for bar in state["minute_bars"]
        ))
        snapshot = market_snapshot(state, now)
        self.assertTrue(snapshot["ready"])
        self.assertEqual(snapshot["opening_bar_count"], 10)
        self.assertAlmostEqual(snapshot["opening_range_high"], 100.5)
        self.assertAlmostEqual(snapshot["opening_range_low"], 99.5)

    def test_morning_long_requires_breakout_vwap_and_fresh_foreign_flow(self):
        now = datetime(2026, 11, 26, 10, 30, tzinfo=KST)
        state = update_minute_bars(default_state(TRADE_DATE), make_morning_rows(), now)
        snapshot = market_snapshot(state, now)
        flow = {
            "timestamp": now.timestamp(),
            "futures_ok": True,
            "futures_foreign_net_qty": 1200,
            "spot_ok": True,
            "spot_foreign_net_qty": 250000,
            "program_ok": False,
            "program_net_buy_amt": None,
        }
        signal = evaluate_morning_entry(state, snapshot, flow, now, 1.2)
        self.assertIsNotNone(signal)
        self.assertEqual(signal["ticker"], KOR_200)
        self.assertEqual(signal["phase"], "MORNING_LONG")

        stale_flow = dict(flow, timestamp=now.timestamp() - 900)
        self.assertIsNone(
            evaluate_morning_entry(state, snapshot, stale_flow, now, 1.2)
        )
        self.assertIsNone(
            evaluate_morning_entry(state, snapshot, flow, now, 0.45)
        )

    def test_afternoon_inverse_requires_vwap_retest_failure(self):
        now = datetime(2026, 11, 26, 11, 32, tzinfo=KST)
        state = update_minute_bars(default_state(TRADE_DATE), make_afternoon_rows(), now)
        snapshot = market_snapshot(state, now)
        self.assertTrue(snapshot["ready"])
        signal = evaluate_afternoon_entry(state, snapshot, now, 1.1)
        self.assertIsNotNone(signal)
        self.assertEqual(signal["ticker"], KOR_INVERSE)
        self.assertEqual(signal["phase"], "AFTERNOON_INVERSE")

    def test_afternoon_long_requires_vwap_reclaim_retest_and_continuation(self):
        now = datetime(2026, 11, 26, 11, 32, tzinfo=KST)
        state = update_minute_bars(
            default_state(TRADE_DATE), make_afternoon_bullish_rows(), now
        )
        snapshot = market_snapshot(state, now)
        self.assertTrue(snapshot["ready"])
        # The morning tranche can still be open; an independent afternoon long remains valid.
        state["position"] = {
            "ticker": KOR_200, "qty": 100, "entry_price": 100.0,
            "phase": "MORNING_LONG",
        }
        signal = evaluate_afternoon_entry(state, snapshot, now, 1.1)
        self.assertIsNotNone(signal)
        self.assertEqual(signal["ticker"], KOR_200)
        self.assertEqual(signal["phase"], "AFTERNOON_LONG")
        self.assertEqual(signal["direction"], "BULLISH")

    def test_1115_is_review_not_forced_exit_and_eod_still_exits(self):
        position = {
            "ticker": KOR_200,
            "entry_price": 100.0,
            "phase": "MORNING_LONG",
        }
        market = {"vwap": 99.0, "last_close": 101.0}
        review_time = datetime(2026, 11, 26, 11, 15, tzinfo=KST)
        plan = evaluate_exit(position, market, 100.2, review_time)
        self.assertIsNone(plan)

        eod = datetime(2026, 11, 26, 15, 15, tzinfo=KST)
        plan = evaluate_exit(position, market, 100.2, eod)
        self.assertEqual(plan["reason"], "EOD_15_15")

    def test_hard_stop_and_inverse_vwap_reclaim(self):
        morning_position = {
            "ticker": KOR_200,
            "entry_price": 100.0,
            "phase": "MORNING_LONG",
        }
        now = datetime(2026, 11, 26, 10, 40, tzinfo=KST)
        plan = evaluate_exit(
            morning_position, {"vwap": 99.0, "last_close": 101.0}, 99.5, now
        )
        self.assertEqual(plan["reason"], "HARD_STOP")

        inverse_position = {
            "ticker": KOR_INVERSE,
            "entry_price": 100.0,
            "phase": "AFTERNOON_INVERSE",
        }
        plan = evaluate_exit(
            inverse_position, {"vwap": 100.0, "last_close": 100.2}, 100.1, now
        )
        self.assertEqual(plan["reason"], "VWAP_RECLAIM")

    def test_usdkrw_stability_requires_fresh_intraday_samples(self):
        now = datetime(2026, 11, 26, 10, 30, tzinfo=KST).timestamp()
        points = [
            {"timestamp": now - 900 + i * 60, "close": 1350.0 - i * 0.04}
            for i in range(15)
        ]
        result = analyze_usdkrw_series(points, now)
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["down_stable"])

        stale = analyze_usdkrw_series(points, now + 600)
        self.assertNotEqual(stale["status"], "READY")
        self.assertFalse(stale["down_stable"])

    def test_1030_recommendation_explains_actor_and_returns_wait_if_unconfirmed(self):
        now = datetime(2026, 11, 26, 10, 30, tzinfo=KST)
        market = {
            "ready": True,
            "last_close": 102.0,
            "vwap": 101.0,
            "opening_range_high": 100.5,
        }
        previous = {"futures_foreign_net_qty": -300}
        current = {
            "futures_ok": True,
            "futures_foreign_net_qty": 500,
            "futures_institution_net_qty": 200,
            "futures_individual_net_qty": -700,
            "spot_foreign_net_qty": 10000,
            "spot_institution_net_qty": 5000,
            "program_net_buy_amt": 2000000,
        }
        fx = {"status": "READY", "down_stable": True, "up_stable": False}
        result = score_1030_recommendation(market, current, previous, fx)
        self.assertEqual(result["direction"], "KODEX200")
        self.assertIn("외국인 선물 매수 전환", result["actors"])
        self.assertIn("특정할 수 없음", result["fx_actor_note"])

        wait = score_1030_recommendation(
            {"ready": False}, None, None, {"status": "DATA_WAIT"}
        )
        self.assertEqual(wait["direction"], "WAIT")


if __name__ == "__main__":
    unittest.main()
