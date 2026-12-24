"""Regression tests for the retired USA rapid-first direction path."""
import unittest
from pathlib import Path

import market_regime_runtime
from market_regime_runtime import _market_regime_usa_direction_priority


class UsaRapidFirstOfficialDirectionTests(unittest.TestCase):
    @staticmethod
    def rapid(direction="BULLISH", timestamp=1_800_000_240, age=5.0):
        return {
            "ready": True,
            "confirmed": True,
            "symbol": "SOXX",
            "direction": direction,
            "timestamp": float(timestamp),
            "source_key": str(int(timestamp)),
            "age_sec": age,
            "reason": "SOXX rapid risk observation",
        }

    def test_rapid_up_cannot_override_a_bearish_etf_consensus(self):
        latest = 1_800_000_240
        result = _market_regime_usa_direction_priority(
            -25.0, "READY", 8.0, 88.0,
            self.rapid("BULLISH", latest), latest, {},
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertFalse(result["event"])
        self.assertFalse(result["rapid_override"])
        self.assertEqual(result["risk_observation"]["direction"], "BULLISH")

    def test_rapid_down_cannot_override_a_bullish_etf_consensus(self):
        latest = 1_800_000_240
        result = _market_regime_usa_direction_priority(
            28.0, "READY", 91.0, 4.0,
            self.rapid("BEARISH", latest), latest, {},
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["event"])
        self.assertFalse(result["rapid_override"])
        self.assertEqual(result["risk_observation"]["direction"], "BEARISH")

    def test_etf_only_candidate_cannot_create_an_official_direction(self):
        result = _market_regime_usa_direction_priority(
            30.0, "READY", 90.0, 5.0, {}, 1_800_000_240, {},
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertFalse(result["event"])
        self.assertEqual(result["coordinator_status"], "LEGACY_DIRECTION_PATH_DISABLED")

    def test_stale_rapid_observation_is_not_propagated(self):
        latest = 1_800_000_240
        result = _market_regime_usa_direction_priority(
            -25.0, "READY", 8.0, 88.0,
            self.rapid("BULLISH", latest, age=181.0), latest, {},
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["event"])
        self.assertEqual(result["risk_observation"], {})

    def test_live_tick_uses_ema_plus_etf_strategy_and_not_legacy_helper(self):
        source = Path(market_regime_runtime.__file__).read_text(encoding="utf-8")
        start = source.index("def _market_regime_usa_tick(")
        end = source.index("\ndef usa_market_regime_thread(", start)
        tick = source[start:end]
        self.assertIn("_market_regime_common_pattern_snapshot(", tick)
        self.assertIn("usa_soxx_rapid_risk_alert=soxx_rapid_risk_alert", tick)
        self.assertNotIn("_market_regime_usa_direction_priority(", tick)
        self.assertNotIn("USA_SOXX_RAPID_SHOCK_V1", tick)


if __name__ == "__main__":
    unittest.main()
