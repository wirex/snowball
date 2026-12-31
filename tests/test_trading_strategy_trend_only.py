import unittest
from pathlib import Path

from trading_strategy import (
    STRATEGY_ID,
    TREND_FAST_EMA_PERIOD,
    TREND_MIN_EMA_SPREAD_PCT,
    TREND_MIN_SLOW_EMA_SLOPE_PCT,
    TREND_SLOW_EMA_PERIOD,
    TREND_TIMEFRAME_MINUTES,
    TREND_CONFIRMATION_BARS,
    TREND_MAX_BAR_AGE_SECONDS,
    VERSION,
    _completed_3m_bars,
    _trend_snapshot,
    evaluate_strategy,
)


START = 1_800_000_000


def make_1m_bars(three_minute_closes):
    """Create three consecutive one-minute candles for each 3m close."""
    bars = []
    for index, close in enumerate(three_minute_closes):
        for offset in range(3):
            candle_open = close - 0.02 if offset == 0 else close
            candle_close = close - 0.01 if offset == 0 else close
            bars.append({
                "timestamp": START + index * 180 + offset * 60,
                "open": candle_open,
                "high": close + 0.12,
                "low": close - 0.12,
                "close": candle_close,
                "volume": 1000,
                "_source_exchange": "NAS",
                "_source_session": "REGULAR",
                "_cycle_key": "USA:20261223:REGULAR",
            })
    return bars


def etf_reference(direction="WAIT", *, status="READY", score=0.0, confidence=0.0):
    return {
        "status": status,
        "score": score,
        "confidence": confidence,
        "delta": -5.0,
        "recent_deltas": [-2.0, -3.0],
        "score_direction": direction,
        "change_direction": "BEARISH",
        "direction": direction,
        "bucket": "202612231500",
        "source_key": "QQQ:1800000000|SOXX:1800000000",
    }


def evaluate(closes, *, state=None, one_minute_bars=None, etf=None, rapid=None, now_offset=61):
    rows = one_minute_bars if one_minute_bars is not None else make_1m_bars(closes)
    now_ts = rows[-1]["timestamp"] + now_offset if rows else START + now_offset
    return evaluate_strategy(
        "USA",
        rows,
        [],
        {
            "now_ts": now_ts,
            "state": state or {},
            "usa_etf_confirmation": etf if etf is not None else etf_reference(),
            "usa_soxx_rapid_risk_alert": rapid if rapid is not None else {},
        },
    )


class TrendOnlyStrategyTests(unittest.TestCase):
    def test_release_version_and_primary_engine_identity(self):
        server = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf-8")
        version_line = next(line for line in server.splitlines() if line.startswith('VERSION = "'))
        self.assertEqual(VERSION, version_line.split('"')[1])
        self.assertEqual(STRATEGY_ID, "USA_BOS_3M_ONLY_V1")
        self.assertEqual(TREND_TIMEFRAME_MINUTES, 3)
        self.assertEqual(TREND_FAST_EMA_PERIOD, 12)
        self.assertEqual(TREND_SLOW_EMA_PERIOD, 26)
        self.assertEqual(TREND_CONFIRMATION_BARS, 2)
        self.assertEqual(TREND_MIN_EMA_SPREAD_PCT, 0.10)
        self.assertEqual(TREND_MIN_SLOW_EMA_SLOPE_PCT, 0.05)

    def test_ema_freshness_uses_kis_receipt_time_when_source_clock_is_offset(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        rows = make_1m_bars(closes)
        now_ts = rows[-1]["timestamp"] + 3600.0 + 61.0
        for row in rows:
            row["_fetched_at"] = now_ts - 12.0

        bars_3m = _completed_3m_bars(rows, now_ts)
        snapshot = _trend_snapshot(bars_3m, now_ts)

        self.assertTrue(snapshot["ready"], snapshot["reason"])
        diagnostics = snapshot["diagnostics"]
        self.assertEqual(
            diagnostics["trend_freshness_basis"],
            "KIS_RESPONSE_RECEIVED_AT",
        )
        self.assertGreater(
            diagnostics["trend_source_timestamp_age_sec"], 3500.0
        )
        self.assertLessEqual(
            diagnostics["trend_data_received_age_sec"], 12.0
        )

    def test_ema_freshness_still_waits_for_old_kis_receipt(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        rows = make_1m_bars(closes)
        now_ts = rows[-1]["timestamp"] + 61.0
        for row in rows:
            row["_fetched_at"] = now_ts - TREND_MAX_BAR_AGE_SECONDS - 1.0

        bars_3m = _completed_3m_bars(rows, now_ts)
        snapshot = _trend_snapshot(bars_3m, now_ts)

        self.assertFalse(snapshot["ready"])
        self.assertIn("KIS 수신 데이터 지연", snapshot["reason"])
        self.assertEqual(
            snapshot["diagnostics"]["trend_freshness_basis"],
            "KIS_RESPONSE_RECEIVED_AT",
        )

    def test_rising_ema_and_bos_confirm_direction_etf_is_reference_only(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(
            closes,
            etf=etf_reference("BULLISH", score=30.0, confidence=95.0),
        )
        diagnostics = result["diagnostics"]
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(diagnostics["official_direction_basis"], STRATEGY_ID)
        self.assertFalse(diagnostics["ema_is_primary_engine"])
        self.assertTrue(diagnostics["ema_is_supplementary_only"])
        self.assertEqual(diagnostics["ema_role"], "DIAGNOSTIC_ONLY")
        self.assertEqual(diagnostics["etf_reference_direction"], "BULLISH")
        self.assertFalse(diagnostics["etf_can_block_official_direction"])
        self.assertFalse(diagnostics["etf_confirmation_filter_enabled"])
        self.assertTrue(diagnostics["etf_reference_only"])
        self.assertTrue(diagnostics["etf_confirmation_bypassed"])
        self.assertTrue(diagnostics["etf_direction_agreement_is_diagnostic_only"])
        self.assertTrue(diagnostics["ema_etf_direction_agreement"])
        self.assertTrue(diagnostics["bos_confirmation_enabled"])
        self.assertEqual(diagnostics["bos_confirmation_direction"], "BULLISH")
        self.assertTrue(diagnostics["ema_bos_direction_agreement"])
        self.assertEqual(diagnostics["official_direction_confirmation"], "BOS_ONLY")
        self.assertGreater(diagnostics["trend_ema_spread_pct"], 0.03)
        self.assertGreater(diagnostics["trend_slow_ema_slope_pct"], 0.02)

    def test_single_completed_three_minute_bos_confirms_even_when_ema_waits(self):
        closes = [100.0] * 59 + [102.0]
        result = evaluate(
            closes,
            state={
                "last_accepted_direction": "BEARISH",
                "last_signal_pattern": STRATEGY_ID,
            },
            etf=etf_reference("BEARISH", score=-30.0, confidence=95.0),
        )
        diagnostics = result["diagnostics"]
        # A completed BOS is authoritative even while the EMA diagnostic has
        # only one confirmation sample and still reports WAIT.
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(diagnostics["bos_confirmation_direction"], "BULLISH")
        self.assertEqual(diagnostics["ema_direction"], "WAIT")
        self.assertEqual(diagnostics["trend_candidate_direction"], "BULLISH")
        self.assertEqual(diagnostics["ema_candidate_direction"], "BULLISH")
        self.assertEqual(diagnostics["ema_confirmed_direction"], "WAIT")
        self.assertEqual(diagnostics["last_confirmed_direction"], "BEARISH")
        self.assertEqual(diagnostics["trend_confirmation_passed_bars"], 1)
        self.assertEqual(diagnostics["trend_confirmation_required_bars"], 2)

    def test_falling_ema_and_bos_confirm_bearish_direction(self):
        closes = [130.0 - index * 0.18 for index in range(60)]
        result = evaluate(
            closes,
            etf=etf_reference("BEARISH", score=-30.0, confidence=95.0),
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["trend_direction"], "BEARISH")
        self.assertEqual(result["diagnostics"]["etf_reference_direction"], "BEARISH")

    def test_etf_wait_or_low_score_does_not_block_bullish_ema_and_bos(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(
            closes,
            etf=etf_reference("WAIT", score=0.0, confidence=0.0),
        )
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["ema_candidate_direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["etf_reference_direction"], "WAIT")
        self.assertFalse(result["diagnostics"]["ema_etf_direction_agreement"])
        self.assertTrue(result["diagnostics"]["ema_bos_direction_agreement"])

    def test_opposite_etf_direction_does_not_block_bullish_ema_and_bos(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(closes, etf=etf_reference("BEARISH", score=-30.0, confidence=95.0))
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["ema_candidate_direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["etf_confirmation_direction"], "BEARISH")
        self.assertFalse(result["diagnostics"]["etf_can_block_official_direction"])
        self.assertTrue(result["diagnostics"]["ema_bos_direction_agreement"])

    def test_opposite_etf_direction_does_not_block_bearish_ema_and_bos(self):
        closes = [130.0 - index * 0.18 for index in range(60)]
        result = evaluate(closes, etf=etf_reference("BULLISH", score=30.0, confidence=95.0))
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["ema_candidate_direction"], "BEARISH")
        self.assertEqual(result["diagnostics"]["etf_confirmation_direction"], "BULLISH")
        self.assertFalse(result["diagnostics"]["etf_can_block_official_direction"])
        self.assertTrue(result["diagnostics"]["ema_bos_direction_agreement"])

    def test_missing_etf_confirmation_data_does_not_block_ema_and_bos(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(closes, etf=etf_reference("BULLISH", status="DATA_WAIT", score=30.0, confidence=95.0))
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])


    def test_soxx_rapid_bullish_does_not_override_bearish_ema_and_etf(self):
        closes = [130.0 - index * 0.18 for index in range(60)]
        rows = make_1m_bars(closes)
        stamp = rows[-1]["timestamp"]
        rapid = {
            "ready": True, "confirmed": True, "symbol": "SOXX",
            "category": "RAPID_UP", "direction": "BULLISH",
            "timestamp": stamp, "source_key": str(stamp), "age_sec": 1.0,
            "price": 251.25, "move_pct": 1.0, "horizon_minutes": 1,
            "threshold_pct": 1.0, "reason": "SOXX 1분 변화 +1.00% 급등 감지",
        }
        result = evaluate(
            [], one_minute_bars=rows,
            etf=etf_reference("BEARISH", score=-30.0, confidence=95.0),
            rapid=rapid,
        )
        diagnostics = result["diagnostics"]
        self.assertEqual(diagnostics["ema_direction"], "BEARISH")
        self.assertEqual(diagnostics["etf_reference_direction"], "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["selected_pattern"], STRATEGY_ID)
        self.assertTrue(diagnostics["soxx_rapid_risk_alert"])
        self.assertTrue(diagnostics["ema_confirmation_bypassed"])
        self.assertTrue(diagnostics["etf_confirmation_bypassed"])
        self.assertEqual(result["symbol"], "SOXL")
        self.assertNotEqual(result["current_price"], 251.25)

    def test_soxx_rapid_bearish_does_not_override_bullish_ema_and_etf(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        rows = make_1m_bars(closes)
        stamp = rows[-1]["timestamp"]
        rapid = {
            "ready": True, "confirmed": True, "symbol": "SOXX",
            "category": "RAPID_DOWN", "direction": "BEARISH",
            "timestamp": stamp, "source_key": str(stamp), "age_sec": 2.0,
            "price": 248.75, "move_pct": -1.0, "horizon_minutes": 1,
            "threshold_pct": 1.0, "reason": "SOXX 1분 변화 -1.00% 급락 감지",
        }
        result = evaluate(
            closes,
            etf=etf_reference("BULLISH", score=30.0, confidence=95.0),
            rapid=rapid,
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["selected_pattern"], STRATEGY_ID)
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["diagnostics"]["soxx_rapid_risk_alert"])
        self.assertTrue(result["diagnostics"]["ema_confirmation_bypassed"])
        self.assertTrue(result["diagnostics"]["etf_confirmation_bypassed"])

    def test_soxx_rapid_cannot_override_ema_bos_when_etf_is_opposite(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        rows = make_1m_bars(closes)
        stamp = rows[-1]["timestamp"]
        rapid = {
            "ready": True, "confirmed": True, "symbol": "SOXX",
            "category": "RAPID_UP", "direction": "BULLISH",
            "timestamp": stamp, "source_key": str(stamp), "age_sec": 1.0,
            "price": 251.25, "move_pct": 1.0, "horizon_minutes": 1,
            "threshold_pct": 1.0,
        }
        result = evaluate(
            closes,
            etf=etf_reference("BEARISH", score=-30.0, confidence=95.0),
            rapid=rapid,
        )
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertTrue(result["diagnostics"]["soxx_rapid_risk_alert"])
        self.assertTrue(result["diagnostics"]["ema_confirmation_bypassed"])
        self.assertTrue(result["diagnostics"]["etf_confirmation_bypassed"])

    def test_stale_or_non_soxx_rapid_data_is_ignored_as_risk_alert(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        rows = make_1m_bars(closes)
        stamp = rows[-1]["timestamp"]
        stale = {
            "ready": True, "confirmed": True, "symbol": "SOXX",
            "category": "RAPID_UP", "direction": "BULLISH",
            "timestamp": stamp, "source_key": str(stamp), "age_sec": 181.0,
            "price": 150.0,
        }
        result = evaluate(
            closes, etf=etf_reference("WAIT", score=0.0, confidence=0.0),
            rapid=stale,
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["diagnostics"]["soxx_rapid_risk_alert"])
        wrong_symbol = dict(stale, symbol="SOXL", age_sec=1.0)
        rejected = evaluate(
            closes, etf=etf_reference("WAIT", score=0.0, confidence=0.0),
            rapid=wrong_symbol,
        )
        self.assertEqual(rejected["direction"], "BULLISH")
        self.assertFalse(rejected["diagnostics"]["soxx_rapid_risk_alert"])

    def test_soxx_rapid_does_not_duplicate_a_same_direction_entry(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        rows = make_1m_bars(closes)
        stamp = rows[-1]["timestamp"]
        rapid = {
            "ready": True, "confirmed": True, "symbol": "SOXX",
            "category": "RAPID_DOWN", "direction": "BEARISH",
            "timestamp": stamp, "source_key": str(stamp), "age_sec": 1.0,
            "price": 250.0, "move_pct": -1.0, "horizon_minutes": 1,
            "threshold_pct": 1.0,
        }
        result = evaluate(
            closes,
            state={
                "last_accepted_direction": "BULLISH",
                "last_signal_pattern": STRATEGY_ID,
            },
            etf=etf_reference("BULLISH", score=30.0, confidence=95.0),
            rapid=rapid,
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["selected_pattern"], STRATEGY_ID)
        self.assertTrue(result["diagnostics"]["soxx_rapid_risk_alert"])
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])

    def test_missing_or_stale_ema_data_is_data_wait_even_when_etf_is_bullish(self):
        rows = make_1m_bars([100.0 + index * 0.18 for index in range(60)])
        stale = evaluate(
            [], one_minute_bars=rows,
            etf=etf_reference("BULLISH", score=30.0, confidence=95.0),
            now_offset=61 + 361,
        )
        missing = evaluate(
            [], one_minute_bars=[],
            etf=etf_reference("BULLISH", score=30.0, confidence=95.0),
        )
        self.assertEqual(stale["status"], "DATA_WAIT")
        self.assertEqual(stale["direction"], "WAIT")
        self.assertFalse(stale["entry_allowed"])
        self.assertEqual(missing["status"], "DATA_WAIT")
        self.assertEqual(missing["direction"], "WAIT")
        self.assertFalse(missing["entry_allowed"])

    def test_flat_or_unaligned_ema_is_wait_even_when_etf_is_directional(self):
        closes = [100.0 + (0.015 if index % 2 else -0.015) for index in range(60)]
        result = evaluate(
            closes,
            etf=etf_reference("BULLISH", score=30.0, confidence=95.0),
        )
        self.assertEqual(result["status"], "WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])

    def test_old_etf_primary_latch_is_not_reused_after_engine_switch(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(
            closes,
            state={
                "last_accepted_direction": "BEARISH",
                "last_signal_pattern": "USA_ETF_UNIVERSE_PRIMARY_V1",
            },
            etf=etf_reference("BULLISH", score=30.0, confidence=95.0),
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertEqual(result["state"]["last_accepted_direction"], "BULLISH")
        self.assertEqual(result["state"]["last_signal_pattern"], STRATEGY_ID)

    def test_same_ema_direction_does_not_emit_duplicate_entry_event(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        result = evaluate(
            closes,
            state={
                "last_accepted_direction": "BULLISH",
                "last_signal_pattern": STRATEGY_ID,
            },
            etf=etf_reference("BULLISH", score=30.0, confidence=95.0),
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])

    def test_one_minute_gaps_do_not_create_synthetic_three_minute_bars(self):
        rows = make_1m_bars([100.0 + index * 0.18 for index in range(12)])
        del rows[3 * 5 + 1]
        bars_3m = _completed_3m_bars(rows, rows[-1]["timestamp"] + 61)
        self.assertEqual(len(bars_3m), 11)

    def test_non_usa_strategy_never_uses_usa_ema_engine(self):
        result = evaluate_strategy(
            "KOR", [], [], {"now_ts": START + 1000, "state": {}}
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])


    def test_ema_signal_event_is_immediate_at_the_order_handoff(self):
        source = (Path(__file__).resolve().parents[1] / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = source.index("def _market_regime_apply_direction(")
        end = source.find("\ndef ", start + 1)
        apply_direction = source[start:end]
        self.assertIn('direction_algorithm == "USA_BOS_3M_ONLY_V1"', apply_direction)
        self.assertIn("bos_only_event", apply_direction)
        self.assertIn("or bos_only_event", apply_direction)
        self.assertIn("structure_immediate", apply_direction)



    def test_ema_without_bos_break_stays_wait_even_when_etf_aligns(self):
        closes = [100.0 + index * 0.18 for index in range(60)]
        rows = make_1m_bars(closes)
        # Broad overlapping ranges prevent any completed 3m close from
        # breaking the previous 10-bar high/low, while EMA remains bullish.
        for row in rows:
            row["high"] = row["close"] + 5.0
            row["low"] = row["close"] - 5.0
        result = evaluate(
            [], one_minute_bars=rows,
            etf=etf_reference("BULLISH", score=30.0, confidence=95.0),
        )
        self.assertEqual(result["status"], "WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["ema_direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["etf_reference_direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["bos_confirmation_direction"], "WAIT")
        self.assertEqual(result["diagnostics"]["bos_confirmation_state"], "NO_BREAK")



if __name__ == "__main__":
    unittest.main()
