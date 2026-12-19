"""Regression tests for rapid-first official USA direction publication."""
import unittest
from pathlib import Path

import market_regime_runtime
from market_regime_runtime import _market_regime_usa_direction_priority
from usa_rapid_move import evaluate_usa_rapid_move


class UsaRapidFirstOfficialDirectionTests(unittest.TestCase):
    @staticmethod
    def rapid(direction="BULLISH", timestamp=1_800_000_240, age=5.0):
        return {
            "ready": True,
            "confirmed": True,
            "direction": direction,
            "timestamp": float(timestamp),
            "source_key": str(int(timestamp)),
            "age_sec": age,
            "reason": "3분 +1.50% 급등 확정" if direction == "BULLISH" else "3분 -1.50% 급락 확정",
        }

    def test_rapid_up_overrides_a_qualified_bearish_etf_consensus(self):
        result = _market_regime_usa_direction_priority(
            -25.0, "READY", 8.0, 88.0,
            self.rapid("BULLISH"), 1_800_000_240, {},
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertTrue(result["rapid_override"])
        self.assertTrue(result["event"])
        self.assertEqual(result["selected_pattern"], "USA_RAPID_MOVE_V1")

    def test_rapid_down_overrides_a_qualified_bullish_etf_consensus(self):
        result = _market_regime_usa_direction_priority(
            28.0, "READY", 91.0, 4.0,
            self.rapid("BEARISH"), 1_800_000_240, {},
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["rapid_override"])
        self.assertTrue(result["event"])

    def test_historical_2026_12_19_0025_rebound_is_bullish_before_10m_bar_close(self):
        # 00:25 KST: the 10-minute candle that began at 00:20 was still forming.
        # Completed SOXL 1m closes show +1.5025% across three minutes.
        start = 1_797_607_260
        closes = [41.0250, 41.2300, 41.3450, 41.6414]
        bars = [
            {"timestamp": start + index * 60, "close": close}
            for index, close in enumerate(closes)
        ]
        rapid = evaluate_usa_rapid_move(
            bars, now_ts=bars[-1]["timestamp"] + 60.48
        )
        self.assertTrue(rapid["confirmed"])
        self.assertEqual(rapid["direction"], "BULLISH")
        self.assertEqual(rapid["horizon_minutes"], 3)
        self.assertAlmostEqual(rapid["move_pct"], 1.5025, places=3)

        result = _market_regime_usa_direction_priority(
            34.83, "READY", 85.66, 7.66,
            rapid, bars[-1]["timestamp"], {},
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["rapid_override"])
        self.assertTrue(result["event"])

    def test_unconfirmed_rapid_move_does_not_override_etf_fallback(self):
        rapid = self.rapid("BULLISH")
        rapid["confirmed"] = False
        result = _market_regime_usa_direction_priority(
            -18.0, "READY", 10.0, 80.0,
            rapid, 1_800_000_240, {},
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["rapid_override"])
        self.assertEqual(result["selected_pattern"], "USA_ETF_CONSENSUS_FALLBACK_V1")

    def test_stale_or_mismatched_rapid_bar_is_rejected(self):
        stale = self.rapid("BULLISH", age=181.0)
        result = _market_regime_usa_direction_priority(
            -18.0, "READY", 10.0, 80.0,
            stale, 1_800_000_240, {},
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["rapid_override"])

        mismatched = self.rapid("BULLISH")
        mismatched["source_key"] = str(1_800_000_180)
        result = _market_regime_usa_direction_priority(
            -18.0, "READY", 10.0, 80.0,
            mismatched, 1_800_000_240, {},
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["rapid_override"])

    def test_etf_fallback_keeps_the_existing_score_and_consensus_thresholds(self):
        bullish = _market_regime_usa_direction_priority(
            10.0, "READY", 60.0, 20.0, {}, 1_800_000_240, {},
        )
        bearish = _market_regime_usa_direction_priority(
            -10.0, "READY", 20.0, 60.0, {}, 1_800_000_240, {},
        )
        self.assertEqual(bullish["direction"], "BULLISH")
        self.assertEqual(bearish["direction"], "BEARISH")
        self.assertFalse(bullish["rapid_override"])
        self.assertFalse(bearish["rapid_override"])

    def test_unqualified_valid_score_holds_last_confirmed_direction_without_reentry(self):
        result = _market_regime_usa_direction_priority(
            3.0, "READY", 48.0, 44.0, {}, 1_800_000_240,
            {"last_accepted_direction": "BULLISH"},
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["status"], "READY")
        self.assertFalse(result["event"])
        self.assertEqual(result["coordinator_status"], "LAST_CONFIRMED_DIRECTION_HOLD")

    def test_data_wait_does_not_reuse_a_stale_accepted_direction(self):
        result = _market_regime_usa_direction_priority(
            None, "DATA_WAIT", 0.0, 0.0, {},
            1_800_000_240, {"last_accepted_direction": "BULLISH"},
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertFalse(result["event"])

    def test_same_direction_rapid_bars_do_not_emit_duplicate_entry_events(self):
        first = _market_regime_usa_direction_priority(
            0.0, "READY", 40.0, 40.0, self.rapid("BULLISH"),
            1_800_000_240, {},
        )
        second = _market_regime_usa_direction_priority(
            0.0, "READY", 40.0, 40.0, self.rapid("BULLISH", 1_800_000_300),
            1_800_000_300, first["state"],
        )
        self.assertTrue(first["event"])
        self.assertEqual(second["direction"], "BULLISH")
        self.assertFalse(second["event"])

    def test_opposite_rapid_move_is_not_blocked_by_legacy_daily_change_caps(self):
        state = {
            "last_accepted_direction": "BEARISH",
            "direction_change_count": 2,
            "exception_flip_used": True,
        }
        result = _market_regime_usa_direction_priority(
            -5.0, "READY", 48.0, 45.0,
            self.rapid("BULLISH"), 1_800_000_240, state,
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["event"])

    def test_rebound_is_wired_to_the_live_tick_and_one_official_publication_path(self):
        source = Path(market_regime_runtime.__file__).read_text(encoding="utf-8")
        start = source.index("def _market_regime_usa_tick(")
        end = source.index("\ndef usa_market_regime_thread(", start)
        tick = source[start:end]
        self.assertIn("_market_regime_usa_direction_priority(", tick)
        self.assertIn('common_evaluation.get("rapid_move")', tick)
        self.assertIn('common_fields["direction_source"] = official_engine_id', tick)
        self.assertIn('common_fields["direction_algorithm"] = official_engine_id', tick)
        self.assertIn('"rapid_override": bool(official_decision.get("rapid_override"))', tick)
        self.assertIn("_market_regime_apply_direction(\"USA\", result", tick)
        installer = source[source.index("def install_market_regime_runtime("):]
        self.assertIn('"_market_regime_usa_direction_priority"', installer)

    def test_status_message_exposes_rapid_priority_and_score_fallback(self):
        source = Path(market_regime_runtime.__file__).read_text(encoding="utf-8")
        start = source.index("def _market_regime_status_message(")
        end = source.index("\n    def _price_direction_light(", start)
        status = source[start:end]
        self.assertIn("[USA_RAPID_FIRST_CONSENSUS_V1]", status)
        self.assertIn("공식 우선순위: 확정 RAPID_MOVE", status)
        self.assertIn("ETF 합의 점수(급등락 미확정 시 대체 기준)", status)


if __name__ == "__main__":
    unittest.main()

