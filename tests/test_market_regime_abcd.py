import math
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from market_regime_abcd import (
    STRATEGY_A_ID,
    STRATEGY_B_ID,
    STRATEGY_C_ID,
    STRATEGY_D_ID,
    evaluate_market_regime_abcd,
    format_market_regime_abcd,
    evaluate_strategy_a_trend_following,
    evaluate_strategy_b_volatility_expansion,
    evaluate_strategy_c_volume_breakout,
    evaluate_strategy_d_no_trade,
    _aggregate_completed_5m,
    _normalize_bars,
)
from market_regime_runtime import install_market_regime_runtime


ROOT = Path(__file__).resolve().parents[1]


def make_trend_bars(count=2400, start=1760000400.0, volume=1000.0):
    bars = []
    previous = 100.0
    for index in range(count):
        close = 100.0 + index * 0.002
        bars.append({
            "timestamp": start + index * 60.0,
            "open": previous,
            "high": close + 0.001,
            "low": previous - 0.001,
            "close": close,
            "volume": volume,
        })
        previous = close
    return bars


def isolated_calibration_database(test_case):
    temporary = tempfile.TemporaryDirectory(prefix="snowball-calibration-test-")
    test_case.addCleanup(temporary.cleanup)
    return str(Path(temporary.name) / "calibration.sqlite3")


def make_regular_session_history(session_count=60, bars_per_session=380):
    from zoneinfo import ZoneInfo

    ny = ZoneInfo("America/New_York")
    current_date = datetime(2026, 9, 16).date()
    sessions = []
    while len(sessions) < session_count:
        if current_date.weekday() < 5:
            sessions.append(current_date)
        current_date += timedelta(days=1)

    bars = []
    previous = 100.0
    index = 0
    for session_date in sessions:
        start = datetime(
            session_date.year, session_date.month, session_date.day,
            9, 30, tzinfo=ny,
        ).timestamp()
        for minute in range(bars_per_session):
            close = 100.0 + index * 0.002
            bars.append({
                "timestamp": start + minute * 60.0,
                "open": previous,
                "high": max(previous, close) + 0.001,
                "low": min(previous, close) - 0.001,
                "close": close,
                "volume": 1000.0,
            })
            previous = close
            index += 1
    return bars


class MarketRegimeABCDTests(unittest.TestCase):
    def test_file_log_shows_regime_direction_separately_from_entry_direction(self):
        result = {
            "market": "USA",
            "regime": "VOLUME_CONFIRMED_BREAKOUT",
            "selected_strategy": "C",
            "candidate_strategy": "C",
            "candidate_direction": "BULLISH",
            "regime_direction": "BULLISH",
            "direction": "",
            "entry_signal_ready": True,
            "entry_signal_confirmed": False,
            "entry_allowed": False,
            "rapid": {"active": False},
            "sideways": {"active": False},
            "calibration": {"status": "PROVISIONAL"},
            "reason": "60거래일 기준 보정 데이터 대기",
        }
        line = format_market_regime_abcd(result)
        self.assertIn("| observed_direction=BULLISH", line)
        self.assertNotIn("| regime_direction=BULLISH", line)
        self.assertIn("| candidate=C:BULLISH", line)
        self.assertIn("| entry_allowed=False", line)
        self.assertIn("| final_signal=WAIT", line)
        self.assertIn("| authority=OFFICIAL", line)
        self.assertNotIn("| entry_direction=WAIT", line)

    def test_a_trend_following_detects_confirmed_trend(self):
        bars = make_trend_bars()
        result = evaluate_market_regime_abcd(
            bars, "USA", now_ts=bars[-1]["timestamp"] + 60.0,
            confirm_bars=1, minimum_full_calibration_bars=600, minimum_full_calibration_gaps=100, minimum_full_calibration_sessions=1,
        )
        self.assertEqual(result["candidate_strategy"], "A")
        self.assertEqual(result["selected_strategy"], "A")
        self.assertEqual(result["strategy_id"], STRATEGY_A_ID)
        self.assertEqual(result["regime_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["final_trade_signal"], "BULLISH")
        self.assertTrue(result["entry_allowed"])
        self.assertFalse(result["observation_only"])
        self.assertEqual(result["signal_authority"], "OFFICIAL")

    def test_a_publishes_regime_direction_while_ema_slope_waits_for_entry(self):
        bars = make_trend_bars()
        ema_fast = [99.0] * len(bars)
        ema_slow = [100.0] * len(bars)
        adx = [18.0] * len(bars)

        # Bearish EMA alignment with a short-term upward pullback.
        ema_fast[-4:] = [98.0, 98.25, 98.55, 98.9]
        bearish = evaluate_strategy_a_trend_following(
            bars, ema_fast=ema_fast, ema_slow=ema_slow, adx=adx,
        )
        self.assertTrue(bearish["regime_active"])
        self.assertEqual(bearish["direction"], "BEARISH")
        self.assertFalse(bearish["ready"])

        # Bullish EMA alignment with a short-term downward pullback.
        ema_fast = [101.0] * len(bars)
        ema_slow = [100.0] * len(bars)
        ema_fast[-4:] = [102.0, 101.6, 101.3, 101.0]
        bullish = evaluate_strategy_a_trend_following(
            bars, ema_fast=ema_fast, ema_slow=ema_slow, adx=adx,
        )
        self.assertTrue(bullish["regime_active"])
        self.assertEqual(bullish["direction"], "BULLISH")
        self.assertFalse(bullish["ready"])

    def test_b_volatility_expansion_is_distinct_from_volume_breakout(self):
        bars = make_trend_bars()
        # Widen the last complete five-minute candle without increasing volume.
        for item in bars[-5:]:
            item["high"] = item["close"] * 1.001
            item["low"] = item["open"] * 0.999
        bars_5m = _aggregate_completed_5m(bars)
        result = evaluate_strategy_b_volatility_expansion(bars_5m)
        self.assertTrue(result["ready"], result)
        self.assertEqual(result["direction"], "BULLISH")
        self.assertGreaterEqual(result["atr_expansion_ratio"], 1.20)
        self.assertFalse(evaluate_strategy_c_volume_breakout(bars_5m)["ready"])

    def test_c_requires_breakout_and_relative_volume(self):
        bars = make_trend_bars()
        # A distinct volume spike on the latest completed 5m group.
        for item in bars[-5:]:
            item["volume"] = 5000.0
        result = evaluate_market_regime_abcd(
            bars, "USA", now_ts=bars[-1]["timestamp"] + 60.0,
            confirm_bars=1, minimum_full_calibration_bars=600, minimum_full_calibration_gaps=100, minimum_full_calibration_sessions=1,
        )
        self.assertEqual(result["candidate_strategy"], "C")
        self.assertEqual(result["selected_strategy"], "C")
        self.assertEqual(result["strategy_id"], STRATEGY_C_ID)
        self.assertEqual(result["direction"], "BULLISH")
        self.assertGreaterEqual(result["strategies"]["C"]["volume_ratio"], 1.20)

    def test_c_uses_three_bar_range_and_twenty_bar_volume_baseline(self):
        bars = make_trend_bars()
        # 1.19x prior-20 average must fail, even though it breaks the 3-bar range.
        for item in bars[-5:]:
            item["volume"] = 1190.0
        below = evaluate_strategy_c_volume_breakout(_aggregate_completed_5m(bars))
        self.assertFalse(below["ready"])
        self.assertAlmostEqual(below["volume_ratio"], 1.19, places=6)

        # Exactly 1.20x prior-20 average is accepted.
        for item in bars[-5:]:
            item["volume"] = 1200.0
        at_threshold = evaluate_strategy_c_volume_breakout(_aggregate_completed_5m(bars))
        self.assertTrue(at_threshold["ready"], at_threshold)
        self.assertAlmostEqual(at_threshold["volume_ratio"], 1.20, places=6)
        self.assertEqual(at_threshold["range_lookback_bars"], 3)

    def test_c_has_priority_over_b_and_a_when_volume_breakout_is_confirmed(self):
        bars = make_trend_bars()
        for item in bars[-5:]:
            item["high"] = item["close"] * 1.001
            item["low"] = item["open"] * 0.999
            item["volume"] = 5000.0
        result = evaluate_market_regime_abcd(
            bars, "USA", now_ts=bars[-1]["timestamp"] + 60.0,
            confirm_bars=1, minimum_full_calibration_bars=600, minimum_full_calibration_gaps=100, minimum_full_calibration_sessions=1,
        )
        self.assertTrue(result["strategies"]["A"]["ready"])
        self.assertTrue(result["strategies"]["B"]["ready"])
        self.assertTrue(result["strategies"]["C"]["ready"])
        self.assertEqual(result["selected_strategy"], "C")

    def test_rapid_d_is_immediate_and_blocks_a_b_c(self):
        bars = make_trend_bars()
        last = bars[-1]
        spike = last["close"] * 1.01
        bars.append({
            "timestamp": last["timestamp"] + 60.0,
            "open": last["close"], "high": spike * 1.0001,
            "low": last["close"], "close": spike, "volume": 1000.0,
        })
        result = evaluate_market_regime_abcd(
            bars, "USA", now_ts=bars[-1]["timestamp"] + 60.0,
            confirm_bars=1, minimum_full_calibration_bars=600, minimum_full_calibration_gaps=100, minimum_full_calibration_sessions=1,
        )
        self.assertTrue(result["rapid"]["active"])
        self.assertTrue(result["risk_block"])
        self.assertEqual(result["selected_strategy"], "D")
        self.assertEqual(result["strategy_id"], STRATEGY_D_ID)
        self.assertFalse(result["entry_allowed"])
        self.assertEqual(result["regime"], "RAPID_RISK")

    def test_strict_sideways_d_uses_adx15_and_training_gap_p10(self):
        import math
        bars = make_trend_bars(2400)
        previous = float(bars[-1]["close"])
        base = previous
        for index in range(600):
            close = base * (1.0 + 0.0001 * math.sin(index * 2.0 * math.pi / 30.0))
            bars.append({
                "timestamp": bars[-1]["timestamp"] + 60.0,
                "open": previous, "high": max(previous, close) + 0.001,
                "low": min(previous, close) - 0.001,
                "close": close, "volume": 1000.0,
            })
            previous = close
        result = evaluate_market_regime_abcd(
            bars, "USA", now_ts=bars[-1]["timestamp"] + 60.0,
            confirm_bars=1, minimum_full_calibration_bars=600, minimum_full_calibration_gaps=100, minimum_full_calibration_sessions=1,
        )
        self.assertTrue(result["sideways"]["active"])
        self.assertLess(result["sideways"]["adx14"], 15.0)
        self.assertLess(
            result["sideways"]["ema_gap_pct"],
            result["sideways"]["ema_gap_p10_pct"],
        )
        self.assertEqual(result["selected_strategy"], "D")
        self.assertTrue(result["risk_block"])
        self.assertFalse(result["entry_allowed"])

    def test_d_no_trade_preserves_existing_position_risk_management(self):
        result = evaluate_strategy_d_no_trade("조건 미충족", risk_block=False)
        self.assertFalse(result["new_entries_allowed"])
        self.assertTrue(result["existing_position_risk_management"])

    def test_regime_switch_requires_two_distinct_completed_5m_bars(self):
        bars = make_trend_bars()
        first = evaluate_market_regime_abcd(
            bars, "USA", now_ts=bars[-1]["timestamp"] + 60.0,
            confirm_bars=2, minimum_full_calibration_bars=600,
            minimum_full_calibration_gaps=100, minimum_full_calibration_sessions=1,
        )
        self.assertEqual(first["candidate_strategy"], "A")
        self.assertEqual(first["selected_strategy"], "A")
        self.assertTrue(first["entry_signal_ready"])
        self.assertFalse(first["entry_signal_confirmed"])
        self.assertFalse(first["entry_allowed"])
        previous = float(bars[-1]["close"])
        for offset in range(1, 6):
            close = previous + 0.002
            bars.append({
                "timestamp": bars[-1]["timestamp"] + 60.0,
                "open": previous, "high": close + 0.001,
                "low": previous - 0.001, "close": close, "volume": 1000.0,
            })
            previous = close
        second = evaluate_market_regime_abcd(
            bars, "USA", now_ts=bars[-1]["timestamp"] + 60.0,
            previous_state=first["state"], confirm_bars=2,
            minimum_full_calibration_bars=600, minimum_full_calibration_gaps=100, minimum_full_calibration_sessions=1,
        )
        self.assertEqual(second["selected_strategy"], "A")
        self.assertEqual(second["direction"], "BULLISH")
        self.assertTrue(second["entry_allowed"])

    def test_precalibration_signals_cannot_be_reused_after_calibration_opens(self):
        bars = make_trend_bars()
        provisional = evaluate_market_regime_abcd(
            bars, "USA", now_ts=bars[-1]["timestamp"] + 60.0,
            confirm_bars=2, minimum_full_calibration_bars=30000,
            minimum_full_calibration_gaps=100, minimum_full_calibration_sessions=1,
        )
        self.assertEqual(provisional["selected_strategy"], "A")
        self.assertFalse(provisional["calibration_ready"])
        self.assertFalse(provisional["entry_allowed"])
        self.assertEqual(provisional["state"]["confirmed_strategy"], "D")
        self.assertEqual(provisional["state"]["pending_count"], 0)

        # Once calibrated, the first eligible 5m sample must start at 1/2.
        calibrated_first = evaluate_market_regime_abcd(
            bars, "USA", now_ts=bars[-1]["timestamp"] + 60.0,
            previous_state=provisional["state"], confirm_bars=2,
            minimum_full_calibration_bars=600,
            minimum_full_calibration_gaps=100, minimum_full_calibration_sessions=1,
        )
        self.assertTrue(calibrated_first["calibration_ready"])
        self.assertTrue(calibrated_first["entry_signal_ready"])
        self.assertFalse(calibrated_first["entry_signal_confirmed"])
        self.assertFalse(calibrated_first["entry_allowed"])

        previous = float(bars[-1]["close"])
        for _ in range(5):
            close = previous + 0.002
            bars.append({
                "timestamp": bars[-1]["timestamp"] + 60.0,
                "open": previous, "high": close + 0.001,
                "low": previous - 0.001, "close": close, "volume": 1000.0,
            })
            previous = close
        calibrated_second = evaluate_market_regime_abcd(
            bars, "USA", now_ts=bars[-1]["timestamp"] + 60.0,
            previous_state=calibrated_first["state"], confirm_bars=2,
            minimum_full_calibration_bars=600,
            minimum_full_calibration_gaps=100, minimum_full_calibration_sessions=1,
        )
        self.assertFalse(calibrated_second["entry_signal_confirmed"])
        self.assertFalse(calibrated_second["entry_allowed"])

        previous = float(bars[-1]["close"])
        for _ in range(5):
            close = previous + 0.002
            bars.append({
                "timestamp": bars[-1]["timestamp"] + 60.0,
                "open": previous, "high": close + 0.001,
                "low": previous - 0.001, "close": close, "volume": 1000.0,
            })
            previous = close
        calibrated_third = evaluate_market_regime_abcd(
            bars, "USA", now_ts=bars[-1]["timestamp"] + 60.0,
            previous_state=calibrated_second["state"], confirm_bars=2,
            minimum_full_calibration_bars=600,
            minimum_full_calibration_gaps=100, minimum_full_calibration_sessions=1,
        )
        self.assertTrue(calibrated_third["entry_signal_confirmed"])
        self.assertTrue(calibrated_third["entry_allowed"])

    def test_historical_calibration_is_separate_from_live_signal_bars(self):
        history = make_regular_session_history()
        live_bars = history[-380:]
        now_ts = live_bars[-1]["timestamp"] + 60.0
        result = evaluate_market_regime_abcd(
            live_bars, "USA", now_ts=now_ts, confirm_bars=1,
            calibration_bars=history,
        )
        self.assertTrue(result["calibration_ready"], result["calibration"])
        self.assertEqual(result["calibration"]["session_count"], 60)
        self.assertGreaterEqual(result["calibration"]["rapid_1m_samples"], 22500)
        self.assertGreaterEqual(result["calibration"]["rapid_3m_samples"], 22500)
        self.assertGreaterEqual(result["calibration"]["ema_gap_samples"], 3500)
        # The A/B/C decision receives the 380 live bars, never the 60-session history.
        self.assertEqual(result["completed_1m_bars"], len(live_bars))
        self.assertEqual(result["candidate_strategy"], "A")
        self.assertEqual(result["candidate_direction"], "BULLISH")

    def test_stale_historical_calibration_cannot_open_the_entry_gate(self):
        history = make_regular_session_history()
        live_start = history[-1]["timestamp"] + 8 * 24 * 60 * 60
        live_bars = [
            {**bar, "timestamp": live_start + offset * 60.0}
            for offset, bar in enumerate(history[-380:])
        ]
        now_ts = live_bars[-1]["timestamp"] + 60.0
        result = evaluate_market_regime_abcd(
            live_bars, "USA", now_ts=now_ts, confirm_bars=1,
            calibration_bars=history,
        )
        self.assertFalse(result["calibration_ready"])
        self.assertFalse(result["entry_allowed"])
        self.assertEqual(result["direction"], "WAIT")
        self.assertIn("최신 보정봉 지연", result["reason"])

    def test_kor_1530_auction_print_is_excluded(self):
        from zoneinfo import ZoneInfo
        start = datetime(2026, 12, 11, 15, 18, tzinfo=ZoneInfo("Asia/Seoul")).timestamp()
        # KST 15:18 is retained; the second row is KST 15:30.
        rows = [
            {"timestamp": start, "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1},
            {"timestamp": start + 12 * 60, "open": 100, "high": 110, "low": 90, "close": 105, "volume": 1},
        ]
        normalized = _normalize_bars(rows, "KOR", now_ts=start + 20 * 60)
        self.assertEqual(len(normalized), 1)
        self.assertEqual(normalized[0]["close"], 100.0)

    def test_only_complete_five_minute_buckets_are_aggregated(self):
        bars = make_trend_bars(12)
        # Remove one minute from the second five-minute group.
        bars.pop(7)
        aggregate = _aggregate_completed_5m(bars)
        self.assertEqual(len(aggregate), 1)

    def test_runtime_evaluator_is_official_and_maps_market_tickers(self):
        bars = make_trend_bars()
        now = datetime.fromtimestamp(bars[-1]["timestamp"] + 60.0, timezone.utc)
        logs = []
        sheet_rows = []
        namespace = {
            "MARKET_REGIME_CALIBRATION_DB_PATH": isolated_calibration_database(self),
            "_as_kst_datetime": lambda value=None: value or now,
            "_safe_float": lambda value, default=0.0: float(value) if value is not None else default,
            "_symbol_market_db_get_bars": lambda symbol, interval, **kwargs: bars if symbol == "SOXL" else [],
            "log_to_file": logs.append,
            "log_market_regime_abcd_to_sheet": lambda result, now_kst=None: sheet_rows.append((result, now_kst)) or True,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        official = namespace["_market_regime_abcd_observe"]("USA", now_kst=now)
        self.assertEqual(official["market_data_symbol"], "SOXL")
        self.assertEqual(official["entry_ticker_by_direction"]["BULLISH"], "SOXL")
        self.assertEqual(official["signal_authority"], "OFFICIAL")
        self.assertFalse(official["observation_only"])
        self.assertFalse(official["calibration_ready"])
        self.assertTrue(official["calibration_block"])
        self.assertFalse(official["entry_allowed"])
        self.assertEqual(official["direction"], "WAIT")
        self.assertEqual(official["final_trade_signal"], "WAIT")
        self.assertEqual(official["regime_direction"], "BULLISH")
        self.assertEqual(len(logs), 1)
        self.assertEqual(len(sheet_rows), 1)
        self.assertFalse(sheet_rows[0][0]["observation_only"])
        self.assertEqual(sheet_rows[0][0]["final_trade_signal"], "WAIT")
        self.assertFalse(any("order" in line.lower() and "submit" in line.lower() for line in logs))

    def test_sheet_and_official_signal_both_fail_closed_without_source_bar(self):
        bars = make_trend_bars()
        now = datetime.fromtimestamp(bars[-1]["timestamp"] + 60.0, timezone.utc)
        sheet_rows = []
        fake_result = {
            "market": "KOR",
            "ready": True,
            "status": "READY",
            "selected_strategy": "A",
            "strategy_id": STRATEGY_A_ID,
            "regime": "TRENDING",
            "candidate_strategy": "A",
            "candidate_direction": "BULLISH",
            "regime_direction": "BULLISH",
            "direction": "BULLISH",
            "final_trade_signal": "BULLISH",
            "entry_signal_ready": True,
            "entry_signal_confirmed": True,
            "entry_allowed": True,
            "calibration_ready": True,
            "calibration_block": False,
            "source_key": "",
            "state": {},
            "rapid": {"active": False},
            "sideways": {"active": False},
            "calibration": {"status": "FULL"},
            "reason": "A trend candidate",
        }
        namespace = {
            "MARKET_REGIME_CALIBRATION_DB_PATH": isolated_calibration_database(self),
            "_as_kst_datetime": lambda value=None: value or now,
            "_safe_float": lambda value, default=0.0: float(value) if value is not None else default,
            "_symbol_market_db_get_bars": lambda symbol, interval, **kwargs: bars if symbol == "069500" else [],
            "evaluate_market_regime_abcd": lambda *args, **kwargs: dict(fake_result),
            "log_market_regime_abcd_to_sheet": lambda result, now_kst=None: sheet_rows.append(dict(result)) or True,
            "log_to_file": lambda _message: None,
        }
        namespace.update(install_market_regime_runtime(namespace))
        official = namespace["_market_regime_abcd_observe"]("KOR", now_kst=now)

        self.assertFalse(official["entry_allowed"])
        self.assertEqual(official["direction"], "WAIT")
        self.assertEqual(official["final_trade_signal"], "WAIT")
        self.assertEqual(len(sheet_rows), 1)
        self.assertEqual(sheet_rows[0]["final_trade_signal"], "WAIT")
        self.assertFalse(sheet_rows[0]["entry_allowed"])

    def test_official_adapter_unifies_all_direction_fields(self):
        namespace = {"LIVE_CONFIG": {}}
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        result = {
            "market": "USA",
            "market_regime_abcd": {
                "market": "USA",
                "ready": True,
                "entry_allowed": True,
                "direction": "BULLISH",
                "final_trade_signal": "BULLISH",
                "regime_direction": "BULLISH",
                "source_key": "USA:1760000400",
                "reason": "A trend confirmed",
            },
        }
        final = namespace["_market_regime_abcd_direction_result"](result)
        self.assertEqual(final["direction_source"], "MARKET_REGIME_DETECTOR_V1")
        self.assertEqual(final["direction"], "BULLISH")
        self.assertEqual(final["market_direction"], "BULLISH")
        self.assertEqual(final["final_trade_signal"], "BULLISH")
        self.assertEqual(final["entry_direction"], "BULLISH")
        self.assertEqual(final["status"], "READY")
        self.assertEqual(namespace["LIVE_CONFIG"]["TREND_DIRECTION"], "BULLISH")
        self.assertEqual(namespace["LIVE_CONFIG"]["FINAL_SIGNAL_DIRECTION"], "BULLISH")

        result["market_regime_abcd"]["entry_allowed"] = False
        final = namespace["_market_regime_abcd_direction_result"](result)
        self.assertEqual(final["direction"], "WAIT")
        self.assertEqual(final["final_trade_signal"], "WAIT")
        self.assertEqual(final["entry_direction"], "WAIT")
        self.assertEqual(final["status"], "WAIT")
        self.assertEqual(namespace["LIVE_CONFIG"]["TREND_DIRECTION"], "WAIT")

    def test_usa_abcd_confirmed_direction_is_blocked_by_entry_loss_prevention(self):
        bars = make_trend_bars()
        now = datetime.fromtimestamp(bars[-1]["timestamp"] + 60.0, timezone.utc)
        namespace = {
            "MARKET_REGIME_CALIBRATION_DB_PATH": isolated_calibration_database(self),
            "_as_kst_datetime": lambda value=None: value or now,
            "_safe_float": lambda value, default=0.0: float(value) if value is not None else default,
            "_symbol_market_db_get_bars": lambda symbol, interval, **kwargs: bars if symbol == "SOXL" else [],
            "log_to_file": lambda message: None,
            "evaluate_market_regime_abcd": lambda *args, **kwargs: {
                "market": "USA", "ready": True, "status": "READY",
                "selected_strategy": "A", "strategy_id": STRATEGY_A_ID,
                "regime": "TRENDING", "candidate_strategy": "A",
                "candidate_direction": "BULLISH", "regime_direction": "BULLISH",
                "direction": "BULLISH", "final_trade_signal": "BULLISH",
                "entry_signal_ready": True, "entry_signal_confirmed": True,
                "entry_allowed": True, "calibration_ready": True,
                "calibration_block": False, "source_key": "USA:1760000400",
                "state": {},
                "rapid": {"active": False}, "sideways": {"active": False},
                "calibration": {"status": "FULL"},
                "reason": "A trend confirmed",
            },
            "evaluate_usa_entry_risk": lambda *args, **kwargs: {
                "status": "BLOCK", "allowed": False,
                "reasons": ["LOSS_PREVENTION"],
            },
        }
        namespace.update(install_market_regime_runtime(namespace))
        namespace["evaluate_usa_entry_risk"] = lambda *args, **kwargs: {
            "status": "BLOCK", "allowed": False,
            "reasons": ["LOSS_PREVENTION"],
        }
        official = namespace["_market_regime_abcd_observe"]("USA", now_kst=now)
        self.assertFalse(official["entry_allowed"])
        self.assertEqual(official["entry_risk"]["status"], "BLOCK")
        self.assertEqual(official["direction"], "WAIT")
        self.assertEqual(official["final_trade_signal"], "WAIT")
        self.assertEqual(official["regime_direction"], "BULLISH")

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_both_market_workers_route_official_direction_to_common_engine(self):
        source = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        kor_tick = source[source.index("def _market_regime_kor_tick("):source.index("def _market_regime_usa_flash_crash_snapshot(")]
        usa_tick = source[source.index("def _market_regime_usa_tick("):source.index("def usa_market_regime_thread(")]
        self.assertIn('abcd_observer(', kor_tick)
        self.assertIn('_market_regime_abcd_direction_result(result)', kor_tick)
        self.assertIn('_market_regime_apply_direction("KOR", result', kor_tick)
        self.assertIn('abcd_evaluator(', usa_tick)
        self.assertIn('_market_regime_abcd_direction_result(result)', usa_tick)
        self.assertIn('_market_regime_apply_direction("USA", result', usa_tick)
        self.assertIn('result["usa_strategy_signal"] = None', usa_tick)
        self.assertNotIn('_market_regime_apply_usa_strategy_signal(active_strategy_signal', usa_tick)


if __name__ == "__main__":
    unittest.main()