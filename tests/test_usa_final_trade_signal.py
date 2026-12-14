"""One canonical USA trade signal must feed status and shared direction fields."""
import unittest

from market_regime_runtime import install_market_regime_runtime


def _resolver(live_config=None):
    namespace = {}
    namespace.update(install_market_regime_runtime(namespace))
    if live_config is not None:
        namespace["LIVE_CONFIG"] = live_config
    return namespace["_market_regime_usa_steady_trend_reversal_direction_result"]


def _result(
    observed="BULLISH",
    candidate="",
    probability_allowed=False,
    risk_allowed=False,
):
    entry = {"direction": candidate, "ticker": "SOXL" if candidate == "BULLISH" else "SOXS"}
    contract = {
        "status": "READY" if candidate else "WAIT",
        "entry": entry,
        "evidence": {
            "probability_gate": {
                "allowed": probability_allowed,
                "status": "ALLOW" if probability_allowed else "WAIT",
                "reason": "probability gate",
            }
        },
        "reason": "candidate",
    }
    return {
        "direction": "BULLISH",
        "status": "READY",
        "usa_strategy_signal": {
            "observed_direction": observed,
            "data_status": "READY",
            "source_key": "SOXL:1m:123",
            "evaluated": True,
            "duplicate_bar": False,
            "trade_signal": contract,
            "entry_risk": {
                "status": "ALLOW" if risk_allowed else "BLOCK",
                "allowed": risk_allowed,
                "reasons": ["risk gate"],
            },
            "reason": "STR observation",
        },
    }


class UsaFinalTradeSignalTests(unittest.TestCase):
    def test_observed_bullish_without_entry_event_is_wait(self):
        result = _resolver()(_result(observed="BULLISH"))
        self.assertEqual(result["observed_market_direction"], "BULLISH")
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["final_trade_signal"], "WAIT")
        self.assertEqual(result["last_confirmed_direction"], "WAIT")
        self.assertEqual(result["status"], "WAIT")

    def test_probability_block_keeps_final_signal_wait(self):
        result = _resolver()(_result(candidate="BULLISH", probability_allowed=False, risk_allowed=True))
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_risk_block_keeps_final_signal_wait(self):
        result = _resolver()(_result(candidate="BULLISH", probability_allowed=True, risk_allowed=False))
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_fully_qualified_bullish_entry_is_the_single_signal(self):
        live_config = {}
        result = _resolver(live_config)(
            _result(candidate="BULLISH", probability_allowed=True, risk_allowed=True)
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["final_trade_signal"], "BULLISH")
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(live_config["TREND_DIRECTION"], "BULLISH")
        self.assertEqual(live_config["FINAL_SIGNAL_DIRECTION"], "BULLISH")

    def test_fully_qualified_bearish_entry_is_the_single_signal(self):
        result = _resolver()(
            _result(observed="BEARISH", candidate="BEARISH", probability_allowed=True, risk_allowed=True)
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["final_trade_signal"], "BEARISH")


if __name__ == "__main__":
    unittest.main()
