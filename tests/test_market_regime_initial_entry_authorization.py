"""Regression tests for an already-confirmed USA EMA direction at first entry."""
import unittest

from market_regime_runtime import install_market_regime_runtime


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
