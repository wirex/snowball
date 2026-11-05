import unittest

import pandas as pd

from snowball_gainz_context import build_completed_5m_context


class TestGainzSessionContext(unittest.TestCase):
    def _bars(self):
        rows = []
        old_start = pd.Timestamp("2026-11-04 18:00:00")
        for i in range(100):
            price = 100.0
            rows.append({
                "ts": old_start + pd.Timedelta(minutes=i),
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "volume": 1000.0,
                "session_key": "20261104|DAY",
            })

        pre_start = pd.Timestamp("2026-11-05 04:00:00")
        for i in range(10):
            price = 110.0 if i < 5 else 120.0
            rows.append({
                "ts": pre_start + pd.Timedelta(minutes=i),
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "volume": 100.0,
                "session_key": "20261105|PRE",
            })
        return pd.DataFrame(rows)

    def test_first_completed_premarket_five_minute_bar_uses_previous_ema_context(self):
        bars = self._bars()
        result = build_completed_5m_context(
            bars,
            signal_ts=pd.Timestamp("2026-11-05 04:05:00"),
            current_session_key="20261105|PRE",
        )

        self.assertFalse(result.empty)
        self.assertEqual(result.iloc[-1]["session_key"], "20261105|PRE")
        self.assertGreaterEqual(len(result), 20)
        self.assertFalse(pd.isna(result.iloc[-1]["ema20"]))
        self.assertAlmostEqual(float(result.iloc[-1]["vwap"]), 110.0, places=6)

    def test_previous_session_vwap_is_not_reused_before_current_session_has_a_closed_five_minute_bar(self):
        bars = self._bars()
        result = build_completed_5m_context(
            bars,
            signal_ts=pd.Timestamp("2026-11-05 04:04:00"),
            current_session_key="20261105|PRE",
        )

        self.assertTrue(result.empty)

    def test_premarket_vwap_resets_and_uses_only_current_session_volume(self):
        bars = self._bars()
        result = build_completed_5m_context(
            bars,
            signal_ts=pd.Timestamp("2026-11-05 04:10:00"),
            current_session_key="20261105|PRE",
        )

        self.assertFalse(result.empty)
        self.assertEqual(result.iloc[-1]["session_key"], "20261105|PRE")
        # Two equal-volume current-session candles at 110 and 120; prior DAY
        # candles at 100 must not contribute to the new PREMARKET VWAP.
        self.assertAlmostEqual(float(result.iloc[-1]["vwap"]), 115.0, places=6)


if __name__ == "__main__":
    unittest.main()
