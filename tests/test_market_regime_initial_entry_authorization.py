"""Regression tests for an already-confirmed USA EMA direction at first entry."""
import unittest
from pathlib import Path

from market_regime_runtime import install_market_regime_runtime


ROOT = Path(__file__).resolve().parents[1]
REGIME_SOURCE = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
STRATEGY = "USA_EMA12_EMA26_3M_PRIMARY_V1"


class USAInitialEMAEntryAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.authorize = install_market_regime_runtime({})[
            "_market_regime_strategy_entry_allowed"
        ]

    def test_persistent_ready_ema_direction_requires_two_fresh_initial_samples(self):
        self.assertFalse(
            self.authorize("USA", "BEARISH", "READY", STRATEGY, False, False)
        )
        self.assertTrue(
            self.authorize("USA", "BEARISH", "READY", STRATEGY, False, True)
        )
        self.assertTrue(
            self.authorize("USA", "BULLISH", "READY", STRATEGY, False, True)
        )
        self.assertFalse(
            self.authorize(
                "USA", "BEARISH", "READY", STRATEGY,
                False, True, fresh_entry_required=True
            )
        )

    def test_persistent_ready_ema_direction_rebuilds_the_risk_context(self):
        start = REGIME_SOURCE.index("def _market_regime_usa_tick(")
        end = REGIME_SOURCE.index("\ndef usa_market_regime_thread(", start)
        usa_tick = REGIME_SOURCE[start:end]
        self.assertIn("ema_primary_ready_for_initial_entry", usa_tick)
        self.assertIn("or ema_primary_ready_for_initial_entry", usa_tick)
        self.assertIn("if scoreable_direction and score_timestamp > 0.0:", usa_tick)

    def test_existing_plugin_event_authorization_is_preserved(self):
        self.assertTrue(
            self.authorize(
                "USA", "BEARISH", "READY", STRATEGY,
                True, False, fresh_entry_required=True
            )
        )
        self.assertTrue(
            self.authorize("KOR", "BULLISH", "READY", "KOR_ENGINE", True, False)
        )

    def test_fallback_cannot_authorize_wrong_market_algorithm_or_unready_direction(self):
        invalid = (
            ("KOR", "BEARISH", "READY", STRATEGY),
            ("USA", "BEARISH", "WAIT", STRATEGY),
            ("USA", "WAIT", "READY", STRATEGY),
            ("USA", "NEUTRAL", "READY", STRATEGY),
            ("USA", "BULLISH", "READY", "OTHER_ENGINE"),
            ("USA", "BEARISH", "PARTIAL", STRATEGY),
        )
        for mode, direction, status, algorithm in invalid:
            with self.subTest(
                mode=mode, direction=direction, status=status, algorithm=algorithm
            ):
                self.assertFalse(
                    self.authorize(
                        mode, direction, status, algorithm, False, True
                    )
                )


if __name__ == "__main__":
    unittest.main()
