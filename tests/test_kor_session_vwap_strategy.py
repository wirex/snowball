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
    should_send_1130_position_review,
    build_1130_position_review_message,
    _aggregate_completed_3m_bars,
    _classify_3m_structure_trend,
    _detect_3m_bos,
    build_entry_diagnostic,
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
    for minute in range(3, 35):
        dt = datetime(2026, 11, 26, 11, minute, tzinfo=KST)
        if 3 <= minute < 6:
            # The completed 11:03-11:05 candle retests VWAP from below.
            rows.append(make_row(dt, 99.0, 103.0, 98.0, volume=100))
        elif 6 <= minute < 9:
            rows.append(make_row(dt, 98.7, 99.1, 98.4, volume=100))
        else:
            rows.append(make_row(dt, 99.0, 100.0, 98.0, volume=100))
    return rows


class KorSessionVwapStrategyTests(unittest.TestCase):
    def test_default_state_starts_without_a_confirmed_3m_bos_direction(self):
        state = default_state(TRADE_DATE)
        self.assertEqual(state["three_minute_bos_latched_direction"], "NEUTRAL")
        self.assertEqual(state["three_minute_bos_latched_bar_key"], "")


    def test_preopen_context_combines_futures_horizons_into_directional_bias(self):
        state = default_state(TRADE_DATE)
        state["preopen_context"] = {
            "session_date": TRADE_DATE,
            "index_gap_pct": 0.10,
            "futures_pct": -0.42,
            "futures_overnight_pct": -0.31,
            "futures_preopen_change_5m_pct": -0.03,
            "futures_preopen_change_10m_pct": -0.04,
        }
        snapshot = market_snapshot(state, datetime(2026, 11, 26, 10, 0, tzinfo=KST))
        self.assertEqual(snapshot["preopen_futures_direction"], "BEARISH")
        self.assertEqual(snapshot["preopen_bias_direction"], "BEARISH")
        self.assertEqual(snapshot["preopen_bias_strength"], "MODERATE")
        self.assertEqual(snapshot["market_direction"], "BEARISH")
        self.assertEqual(snapshot["market_direction_source"], "PREOPEN_CONTEXT")
        self.assertFalse(snapshot["market_direction_actionable"])
        self.assertTrue(snapshot["preopen_countertrend_long_block"])
        self.assertFalse(snapshot["preopen_countertrend_inverse_block"])

        # Prefer a material 10m move when the latest 5m move is too small.
        state["preopen_context"] = {
            "session_date": TRADE_DATE,
            "index_gap_pct": 0.05,
            "futures_pct": 0.04,
            "futures_overnight_pct": 0.03,
            "futures_preopen_change_5m_pct": -0.02,
            "futures_preopen_change_10m_pct": -0.24,
        }
        snapshot = market_snapshot(state, datetime(2026, 11, 26, 10, 0, tzinfo=KST))
        self.assertEqual(snapshot["preopen_futures_source"], "10M_MOMENTUM")
        self.assertEqual(snapshot["preopen_futures_direction"], "BEARISH")
        self.assertTrue(snapshot["preopen_countertrend_long_block"])

        state["preopen_context"] = {
            "session_date": TRADE_DATE,
            "index_gap_pct": -0.10,
            "futures_pct": 0.48,
            "futures_overnight_pct": 0.36,
            "futures_preopen_change_5m_pct": 0.02,
            "futures_preopen_change_10m_pct": 0.03,
        }
        snapshot = market_snapshot(state, datetime(2026, 11, 26, 10, 0, tzinfo=KST))
        self.assertEqual(snapshot["preopen_futures_direction"], "BULLISH")
        self.assertTrue(snapshot["preopen_countertrend_inverse_block"])
        self.assertFalse(snapshot["preopen_countertrend_long_block"])


    def test_preopen_all_futures_horizons_are_voted_instead_of_short_sample_override(self):
        state = default_state(TRADE_DATE)
        state["preopen_context"] = {
            "session_date": TRADE_DATE,
            "index_gap_pct": -0.05,
            "futures_pct": -0.42,
            "futures_overnight_pct": -0.35,
            "futures_preopen_change_5m_pct": 0.16,
            "futures_preopen_change_10m_pct": -0.22,
        }
        snapshot = market_snapshot(state, datetime(2026, 11, 26, 8, 59, tzinfo=KST))
        self.assertEqual(snapshot["preopen_futures_direction"], "BEARISH")
        self.assertEqual(snapshot["preopen_bias_direction"], "BEARISH")
        self.assertEqual(snapshot["preopen_bias_status"], "SINGLE_SOURCE")
        self.assertEqual(snapshot["preopen_futures_source"], "5M_MOMENTUM")
        self.assertGreater(len(snapshot["preopen_futures_votes"]), 2)

    def test_preopen_auction_and_futures_conflict_stays_neutral_until_regular_breakout(self):
        state = default_state(TRADE_DATE)
        state["preopen_context"] = {
            "session_date": TRADE_DATE,
            "index_gap_pct": 0.42,
            "futures_pct": -0.48,
            "futures_overnight_pct": -0.36,
            "futures_preopen_change_5m_pct": -0.02,
            "futures_preopen_change_10m_pct": -0.03,
        }
        snapshot = market_snapshot(state, datetime(2026, 11, 26, 8, 59, tzinfo=KST))
        self.assertEqual(snapshot["preopen_bias_direction"], "NEUTRAL")
        self.assertEqual(snapshot["preopen_bias_strength"], "CONFLICT")
        self.assertEqual(snapshot["market_direction"], "NEUTRAL")
        self.assertEqual(snapshot["market_direction_status"], "PREOPEN_CONTEXT_CONFLICT")
        self.assertTrue(snapshot["preopen_countertrend_long_block"])
        self.assertTrue(snapshot["preopen_countertrend_inverse_block"])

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

    def test_three_minute_structure_and_bos_use_only_completed_bars(self):
        # Confirmed higher highs and higher lows on completed 3m candles.
        rising_closes = [
            100, 102, 104, 103, 101,
            102, 104, 106, 105, 103,
            104, 106, 108, 107, 105,
            106, 108, 110, 109, 107,
        ]
        three_minute_bars = [
            {
                "bar_key": (datetime(2026, 11, 26, 9, 0) + timedelta(minutes=3 * i + 2)).strftime("%Y%m%d%H%M"),
                "open": close, "high": close + 0.5, "low": close - 0.5, "close": close,
            }
            for i, close in enumerate(rising_closes)
        ]
        self.assertEqual(_classify_3m_structure_trend(three_minute_bars), "BULLISH")

        # A completed 3m close breaks the latest confirmed swing high.
        three_minute_closes = [
            100, 101, 100, 102, 101, 103, 102, 104, 103, 105,
            104, 106, 105, 107, 106, 108, 107, 109, 108, 110,
            112, 110, 109, 108, 108.5, 109, 109.5, 110, 111, 113,
        ]
        bos_bars = []
        start = datetime(2026, 11, 26, 9, 0)
        for i, close in enumerate(three_minute_closes):
            dt = start + timedelta(minutes=3 * i + 2)
            bos_bars.append({
                "bar_key": dt.strftime("%Y%m%d%H%M"),
                "open": close, "high": close + 0.2,
                "low": close - 0.2, "close": close,
            })
        bos = _detect_3m_bos(bos_bars, lookback_bars=30)
        self.assertTrue(bos["ready"])
        self.assertTrue(bos["event"])
        self.assertEqual(bos["direction"], "BULLISH")
        self.assertEqual(bos["bar_key"], "202611261029")

        # Aggregate raw 1m candles only when all 3 source bars are present.
        minute_bars = []
        raw_start = datetime(2026, 11, 26, 9, 30)
        for i in range(30):
            dt = raw_start + timedelta(minutes=i)
            close = 100.0 + i
            minute_bars.append({
                "bar_key": dt.strftime("%Y%m%d%H%M"),
                "open": close, "high": close + 0.2,
                "low": close - 0.2, "close": close, "volume": 10,
            })
        aggregate = _aggregate_completed_3m_bars(minute_bars)
        self.assertEqual(len(aggregate), 10)
        self.assertEqual(aggregate[0]["bar_key"], "202611260932")
        self.assertEqual(aggregate[-1]["bar_key"], "202611260959")
        self.assertEqual(len(_aggregate_completed_3m_bars(minute_bars[:-1])), 9)

        # A missing source minute invalidates only its affected 3m bucket.
        with_gap = minute_bars[:4] + minute_bars[5:]
        self.assertEqual(len(_aggregate_completed_3m_bars(with_gap)), 9)

    def test_morning_entry_waits_first_hour_and_requires_3m_bos_with_3m_trend(self):
        now = datetime(2026, 11, 26, 10, 5, tzinfo=KST)
        state = default_state(TRADE_DATE)
        # Legacy per-phase flags must not block another clean setup this session.
        state["morning_used"] = True
        flow = {
            "timestamp": now.timestamp(),
            "futures_ok": True,
            "futures_foreign_net_qty": 1200,
            "spot_ok": True,
            "spot_foreign_net_qty": 250000,
            "program_ok": False,
            "program_net_buy_amt": None,
        }
        market = {
            "ready": True,
            "vwap": 104.0,
            "last": {"close": 106.0},
            "last_bar_key": "202611261004",
            "last_three_minute_bar": {"bar_key": "202611261002", "close": 106.0},
            "last_three_minute_bar_key": "202611261002",
            "three_minute_trend_direction": "BULLISH",
            "three_minute_bos": {
                "ready": True, "event": True, "direction": "BULLISH",
                "bar_key": "202611261002", "level": 105.0,
            },
        }

        # The whole first hour is observation-only, even when the setup is ready.
        before_open = datetime(2026, 11, 26, 9, 59, tzinfo=KST)
        self.assertIsNone(
            evaluate_morning_entry(state, market, flow, before_open, 1.2)
        )

        pre_hour_bos = dict(
            market,
            last_three_minute_bar_key="202611260959",
            last_three_minute_bar={"bar_key": "202611260959", "close": 106.0},
            three_minute_bos=dict(
                market["three_minute_bos"], bar_key="202611260959"
            ),
        )
        self.assertIsNone(
            evaluate_morning_entry(state, pre_hour_bos, flow, now, 1.2)
        )

        signal = evaluate_morning_entry(state, market, flow, now, 1.2)
        self.assertIsNotNone(signal)
        self.assertEqual(signal["ticker"], KOR_200)
        self.assertEqual(signal["phase"], "MORNING_LONG")
        self.assertIn("3분봉 신규 Bullish BOS", signal["reason"])
        self.assertIn("3분봉 HH/HL", signal["reason"])

        # A bearish KODEX200/K200F pre-open context blocks a countertrend
        # morning long until the first-10m opening high is reclaimed.
        blocked_preopen = dict(
            market,
            preopen_countertrend_long_block=True,
            opening_range_high=106.1,
        )
        self.assertIsNone(
            evaluate_morning_entry(state, blocked_preopen, flow, now, 1.2)
        )
        reclaimed_preopen = dict(
            blocked_preopen,
            opening_range_high=105.9,
        )
        self.assertIsNotNone(
            evaluate_morning_entry(state, reclaimed_preopen, flow, now, 1.2)
        )

        # Once the prior position is closed, a distinct later 3m BOS may
        # start another morning cycle even when the legacy one-shot flag is set.
        repeat_state = default_state(TRADE_DATE)
        repeat_state["morning_used"] = True
        repeat_state["last_signal_key"] = signal["bar_key"]
        repeat_key = "202611261005"
        repeat_market = dict(
            market,
            last_three_minute_bar_key=repeat_key,
            last_three_minute_bar={"bar_key": repeat_key, "close": 106.2},
            three_minute_bos=dict(
                market["three_minute_bos"], bar_key=repeat_key
            ),
        )
        repeated = evaluate_morning_entry(
            repeat_state, repeat_market, flow, now, 1.2
        )
        self.assertIsNotNone(repeated)
        self.assertEqual(repeated["bar_key"], repeat_key)

        neutral_market = dict(market, three_minute_trend_direction="NEUTRAL")
        self.assertIsNone(
            evaluate_morning_entry(state, neutral_market, flow, now, 1.2)
        )
        no_bos_market = dict(
            market,
            three_minute_bos=dict(market["three_minute_bos"], event=False),
        )
        self.assertIsNone(
            evaluate_morning_entry(state, no_bos_market, flow, now, 1.2)
        )

        stale_flow = dict(flow, timestamp=now.timestamp() - 900)
        self.assertIsNone(
            evaluate_morning_entry(state, market, stale_flow, now, 1.2)
        )
        self.assertIsNone(
            evaluate_morning_entry(state, market, flow, now, 0.45)
        )

    def test_afternoon_inverse_requires_vwap_retest_failure(self):
        now = datetime(2026, 11, 26, 11, 35, tzinfo=KST)
        state = update_minute_bars(default_state(TRADE_DATE), make_afternoon_rows(), now)
        # Legacy one-afternoon-entry flag must not block fresh retest sequences.
        state["afternoon_used"] = True
        snapshot = market_snapshot(state, now)
        self.assertTrue(snapshot["ready"])
        # A VWAP rejection is not enough by itself: first require a latched
        # bearish 3m BOS that agrees with the confirmed LH+LL structure.
        self.assertIsNone(
            evaluate_afternoon_entry(
                state,
                dict(snapshot, three_minute_trade_direction="NEUTRAL"),
                now,
                1.1,
            )
        )
        bearish_snapshot = dict(
            snapshot,
            three_minute_trend_direction="BEARISH",
            three_minute_bos_latched_direction="BEARISH",
            three_minute_trade_direction="BEARISH",
        )
        signal = evaluate_afternoon_entry(state, bearish_snapshot, now, 1.1)
        self.assertIsNotNone(signal)
        self.assertEqual(signal["ticker"], KOR_INVERSE)
        self.assertEqual(signal["phase"], "AFTERNOON_INVERSE")
        self.assertEqual(
            state["afternoon_signal_consumed_key"], signal["bar_key"]
        )

        # A bullish KODEX200/K200F pre-open context blocks a countertrend
        # inverse entry until the first-10m opening low is broken.
        last_three_close = bearish_snapshot["last_three_minute_bar"]["close"]
        blocked_inverse_state = update_minute_bars(
            default_state(TRADE_DATE), make_afternoon_rows(), now
        )
        blocked_inverse_market = dict(
            bearish_snapshot,
            preopen_countertrend_inverse_block=True,
            opening_range_low=last_three_close - 0.1,
        )
        self.assertIsNone(
            evaluate_afternoon_entry(
                blocked_inverse_state, blocked_inverse_market, now, 1.1
            )
        )
        allowed_inverse_state = update_minute_bars(
            default_state(TRADE_DATE), make_afternoon_rows(), now
        )
        allowed_inverse_market = dict(
            bearish_snapshot,
            preopen_countertrend_inverse_block=True,
            opening_range_low=last_three_close + 0.1,
        )
        allowed_inverse = evaluate_afternoon_entry(
            allowed_inverse_state, allowed_inverse_market, now, 1.1
        )
        self.assertIsNotNone(allowed_inverse)

        # The exact same breakdown/retest/failure sequence cannot re-fire.
        self.assertIsNone(
            evaluate_afternoon_entry(state, snapshot, now, 1.1)
        )

    def test_morning_1130_review_holds_unless_exit_rule_fires_and_eod_exits(self):
        position = {
            "ticker": KOR_200,
            "entry_price": 100.0,
            "phase": "MORNING_LONG",
        }
        morning_review = datetime(2026, 11, 26, 11, 15, tzinfo=KST)

        # At 11:15, a profitable position above VWAP remains open.
        market = {"vwap": 99.0, "last_close": 101.0, "ready": True}
        plan = evaluate_exit(position, market, 100.2, morning_review)
        self.assertIsNone(plan)

        # A VWAP breakdown still triggers a sale at the review checkpoint.
        weak_market = {"vwap": 101.0, "last_close": 100.0, "ready": True}
        plan = evaluate_exit(position, weak_market, 100.2, morning_review)
        self.assertEqual(plan["reason"], "VWAP_LOSS")

        # The end-of-day liquidation remains mandatory.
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

    def test_1130_review_schedule_is_once_daily_and_independent_of_auto(self):
        before = datetime(2026, 11, 26, 11, 14, 59, tzinfo=KST)
        due = datetime(2026, 11, 26, 11, 15, tzinfo=KST)
        self.assertFalse(should_send_1130_position_review(before, ""))
        self.assertTrue(should_send_1130_position_review(due, ""))
        self.assertFalse(should_send_1130_position_review(due, "2026-11-26"))
        self.assertTrue(should_send_1130_position_review(
            due, "2026-11-25", "2026-11-26"
        ))
        # A legacy marker could have been written even when Telegram delivery failed.
        # The new delivery marker must therefore be checked independently.
        state = default_state("2026-11-26")
        state["morning_review_date"] = "2026-11-26"
        self.assertTrue(should_send_1130_position_review(
            due, state.get("morning_review_report_date"), "2026-11-26"
        ))

    def test_1130_report_is_sent_when_no_position_and_auto_is_off(self):
        message = build_1130_position_review_message(
            None,
            {},
            holdings={},
            auto_enabled=False,
        )
        self.assertIn("[KOR 11:15 오전 포지션 점검]", message)
        self.assertIn("자동매매: OFF", message)
        self.assertIn("자동매매 설정과 무관하게 발송", message)
        self.assertIn("오전 전략 포지션: 없음", message)
        self.assertIn("KODEX 200·인버스 보유 없음", message)

    def test_1130_report_reviews_morning_position_when_auto_is_on_or_off(self):
        position = {
            "ticker": KOR_200,
            "qty": 12,
            "entry_price": 100.0,
            "phase": "MORNING_LONG",
        }
        market = {"ready": True, "vwap": 99.0, "last_close": 101.0}
        for auto_enabled in (False, True):
            with self.subTest(auto_enabled=auto_enabled):
                message = build_1130_position_review_message(
                    position,
                    market,
                    live_price=102.0,
                    holdings={"069500": {"qty": 12, "avg_price": 100.0}},
                    auto_enabled=auto_enabled,
                )
                self.assertIn("오전 보유 포지션: KODEX 200(069500) 12주", message)
                self.assertIn("평가 수익률: +2.000%", message)
                self.assertIn("조건 미충족 — 계속 보유", message)
                self.assertIn("KODEX 200 VWAP 상단", message)
                self.assertIn(f"자동매매: {'ON' if auto_enabled else 'OFF'}", message)

    def test_1130_report_discloses_exit_signal_but_respects_auto_off(self):
        position = {
            "ticker": KOR_200,
            "qty": 5,
            "entry_price": 100.0,
            "phase": "MORNING_LONG",
        }
        message = build_1130_position_review_message(
            position,
            {"ready": False},
            live_price=99.4,
            holdings={"069500": {"qty": 5, "avg_price": 100.0}},
            auto_enabled=False,
            exit_reason="HARD_STOP",
        )
        self.assertIn("손절 청산 신호 발생", message)
        self.assertIn("AUTO OFF, 실제 매도 주문 미실행", message)

    def test_1130_report_shows_manual_holdings_when_no_managed_position(self):
        message = build_1130_position_review_message(
            None,
            {},
            holdings={
                "069500": {"qty": 7, "avg_price": 35000},
                "114800": {"qty": 3, "avg_price": 4200},
            },
            auto_enabled=False,
        )
        self.assertIn("KODEX 200(069500) 7주", message)
        self.assertIn("KODEX 인버스(114800) 3주", message)
        self.assertIn("유지/청산 판단 대상 없음", message)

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


    def test_afternoon_diagnostic_reports_waiting_for_fresh_vwap_breakdown(self):
        now = datetime(2026, 11, 27, 14, 2, tzinfo=KST)
        state = default_state("2026-11-27")
        market = {
            "ready": True,
            "bars": [{} for _ in range(180)],
            "three_minute_bars": [{} for _ in range(30)],
            "last_three_minute_bar_key": "202611271401",
            "last_three_minute_bar": {"bar_key": "202611271401", "close": 100.2},
            "last_three_minute_vwap": 100.5,
            "three_minute_trend_direction": "NEUTRAL",
            "three_minute_bos": {"ready": True, "event": False, "direction": "NEUTRAL"},
            "three_minute_bos_latched_direction": "NEUTRAL",
            "three_minute_trade_direction": "NEUTRAL",
        }
        diagnostic = build_entry_diagnostic(state, market, None, now, 0.9)
        self.assertEqual(diagnostic["bar_key"], "202611271401")
        self.assertEqual(diagnostic["bars_3m"], 30)
        self.assertEqual(diagnostic["status"], "WAIT")
        self.assertIn("LH+LL 하락 구조 미확정", diagnostic["reason"])

    def test_afternoon_diagnostic_reports_waiting_for_rejection_after_retest(self):
        now = datetime(2026, 11, 27, 14, 5, tzinfo=KST)
        state = default_state("2026-11-27")
        state["afternoon_breakdown_key"] = "202611271350"
        state["afternoon_retest_key"] = "202611271353"
        market = {
            "ready": True,
            "bars": [{} for _ in range(180)],
            "three_minute_bars": [{} for _ in range(30)],
            "last_three_minute_bar_key": "202611271404",
            "last_three_minute_bar": {"bar_key": "202611271404", "close": 100.2},
            "last_three_minute_vwap": 100.5,
            "three_minute_trend_direction": "BEARISH",
            "three_minute_bos": {"ready": True, "event": False, "direction": "NEUTRAL"},
            "three_minute_bos_latched_direction": "BEARISH",
            "three_minute_trade_direction": "BEARISH",
        }
        diagnostic = build_entry_diagnostic(state, market, None, now, 0.9)
        self.assertEqual(diagnostic["status"], "WAIT")
        self.assertIn("재시험 후 3분봉 재하락 종가 대기", diagnostic["reason"])

    def test_first_hour_diagnostic_explains_observation_only_window(self):
        now = datetime(2026, 11, 27, 9, 30, tzinfo=KST)
        market = {
            "ready": True, "bars": [{} for _ in range(30)],
            "three_minute_bars": [{} for _ in range(10)],
            "last_three_minute_bar_key": "202611270929",
            "last_three_minute_bar": {"bar_key": "202611270929", "close": 100.0},
            "last_three_minute_vwap": 99.5,
            "three_minute_trend_direction": "BULLISH",
            "three_minute_bos": {"ready": True, "event": True, "direction": "BULLISH"},
        }
        diagnostic = build_entry_diagnostic(
            default_state("2026-11-27"), market, None, now, 0.9,
            allow_new_entries=True,
        )
        self.assertIn("개장 첫 1시간 관찰", diagnostic["reason"])


if __name__ == "__main__":
    unittest.main()
