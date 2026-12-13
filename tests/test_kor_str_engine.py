import unittest

from kor_str_engine import (
    ENGINE_ID,
    INVERSE_TICKER,
    LONG_TICKER,
    analyze_kor_steady_trend_reversal_v1,
)


class KorSteadyTrendReversalTests(unittest.TestCase):
    def _rising_bars(self, count=70):
        rows = []
        price = 100.0
        start = 1_800_000_000
        for index in range(count):
            open_price = price
            close = price + 0.05
            rows.append({
                "timestamp": start + index * 60,
                "open": open_price,
                "high": close + 0.02,
                "low": open_price - 0.01,
                "close": close,
            })
            price = close
        return rows, price

    def test_bootstrap_keeps_kor_state_separate(self):
        bars, _ = self._rising_bars()
        result = analyze_kor_steady_trend_reversal_v1(bars, bootstrap=True)

        self.assertEqual(result["engine_id"], ENGINE_ID)
        self.assertEqual(result["status"], "INITIALIZING")
        self.assertEqual(result["state"]["engine_id"], ENGINE_ID)
        self.assertEqual(result["direction"], "WAIT")

    def test_bullish_breakout_maps_to_kodex_200(self):
        bars, price = self._rising_bars()
        initial = analyze_kor_steady_trend_reversal_v1(bars, bootstrap=True)
        state = initial["state"]
        start = int(bars[-1]["timestamp"]) + 60

        for offset in range(3):
            open_price = price
            close = price + 0.05
            bars.append({
                "timestamp": start + offset * 60,
                "open": open_price,
                "high": close + 0.02,
                "low": open_price - 0.01,
                "close": close,
            })
            price = close

        open_price = price
        close = price - 0.50
        bars.append({
            "timestamp": start + 3 * 60,
            "open": open_price,
            "high": open_price + 0.02,
            "low": close - 0.03,
            "close": close,
        })
        price = close

        open_price = price
        close = price + 0.90
        bars.append({
            "timestamp": start + 4 * 60,
            "open": open_price,
            "high": close + 0.02,
            "low": open_price - 0.01,
            "close": close,
        })

        result = analyze_kor_steady_trend_reversal_v1(bars, state=state)
        event = result["event"]

        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(event["engine_id"], ENGINE_ID)
        self.assertEqual(event["entry_ticker"], LONG_TICKER)
        self.assertEqual(event["exit_ticker"], INVERSE_TICKER)
        self.assertTrue(event["signal_key"].startswith(ENGINE_ID + ":"))

    def test_usa_state_is_not_mutated(self):
        bars, _ = self._rising_bars()
        from steady_trend_reversal_v1 import analyze_steady_trend_reversal_v1

        usa = analyze_steady_trend_reversal_v1(bars, bootstrap=True)
        kor = analyze_kor_steady_trend_reversal_v1(bars, bootstrap=True)

        self.assertEqual(usa["state"]["engine_id"], "STEADY_TREND_REVERSAL_V1")
        self.assertEqual(kor["state"]["engine_id"], ENGINE_ID)


if __name__ == "__main__":
    unittest.main()
