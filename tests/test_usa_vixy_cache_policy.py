"""USA VIXY last-good completed-bar cache policy tests."""
import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import market_regime_runtime as runtime
from market_regime_strategy import usa_market_cycle_key


def _bars(closes, end_stamp):
    start = float(end_stamp) - (len(closes) - 1) * 60.0
    return [
        {
            "timestamp": start + index * 60.0,
            "open": close,
            "high": close + 0.10,
            "low": close - 0.10,
            "close": close,
            "volume": 1000.0,
        }
        for index, close in enumerate(closes)
    ]


class UsaVixyCachePolicyTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(
            2026, 12, 9, 2, 0, tzinfo=ZoneInfo("Asia/Seoul")
        )
        self.now_ts = self.now.timestamp()
        self.soxx_bars = _bars(
            [100, 101, 103, 101, 100, 101, 102, 105, 102, 101, 102, 101, 100],
            self.now_ts - 120.0,
        )

    def _evaluate(self, *, vixy_end_age=240.0, soxx_price=105.20):
        vixy_bars = []
        if vixy_end_age is not None:
            vixy_end = self.now_ts - 60.0 - float(vixy_end_age)
            vixy_bars = _bars(
                [
                    30, 32, 33, 31, 30, 29, 30, 31, 32, 30, 29,
                    28, 27, 28, 29, 28.5, 28, 27.5, 27, 26, 25,
                ],
                vixy_end,
            )
        calls = {}

        def reader(symbol, interval, **kwargs):
            calls[symbol] = dict(kwargs)
            if symbol == "SOXX":
                return self.soxx_bars
            return vixy_bars

        snapshot = {"SOXX": {"last": soxx_price}}
        with (
            patch.object(runtime, "_as_kst_datetime", side_effect=lambda value: value, create=True),
            patch.object(runtime, "get_usa_session", return_value="REGULAR", create=True),
            patch.object(runtime, "_safe_float", side_effect=lambda value, default=0.0: (
                float(value) if value is not None else default
            ), create=True),
            patch.object(runtime, "_symbol_market_db_get_bars", side_effect=reader, create=True),
        ):
            signal = runtime._market_regime_usa_swing_structure_snapshot(
                snapshot, now_kst=self.now
            )
        return signal, calls

    def test_last_good_vixy_bar_between_three_and_five_minutes_is_reused(self):
        signal, calls = self._evaluate(vixy_end_age=240.0)
        self.assertEqual(signal["vixy_data_mode"], "CACHED")
        self.assertEqual(signal["vixy_cache_age_sec"], 240.0)
        self.assertEqual(signal["market_direction"], "BULLISH")
        self.assertEqual(signal["entry_direction"], "BULLISH")
        self.assertFalse(signal["vixy_price_is_fresh"])
        self.assertEqual(signal["trade_signal"]["status"], "READY")
        expected_cycle = usa_market_cycle_key(self.now_ts)
        self.assertEqual(calls["VIXY"]["cycle_key"], expected_cycle)
        self.assertEqual(calls["SOXX"]["cycle_key"], expected_cycle)

    def test_vixy_cache_accepts_exact_five_minute_boundary(self):
        signal, _calls = self._evaluate(vixy_end_age=300.0)
        self.assertEqual(signal["vixy_data_mode"], "CACHED")
        self.assertEqual(signal["vixy_cache_age_sec"], 300.0)
        self.assertTrue(signal["source_key"].startswith("SOXX:"))
        self.assertNotIn("VIXY", signal["source_key"])
    def test_vixy_older_than_five_minutes_does_not_affect_soxx_direction(self):
        signal, _calls = self._evaluate(
            vixy_end_age=301.0, soxx_price=100.70
        )
        self.assertEqual(signal["vixy_data_mode"], "MISSING")
        self.assertEqual(signal["market_direction"], "BULLISH")
        self.assertEqual(signal["entry_direction"], "")
        self.assertTrue(signal["exit_bullish_position"])
        self.assertTrue(
            signal["trade_signal"]["exit_by_direction"]["BULLISH"]["triggered"]
        )
        self.assertEqual(signal["trade_signal"]["status"], "READY")
        self.assertTrue(signal["source_key"].startswith("SOXX:"))
        self.assertNotIn("VIXY", signal["source_key"])

    def test_missing_vixy_does_not_suppress_soxx_only_protective_exit(self):
        signal, _calls = self._evaluate(
            vixy_end_age=None, soxx_price=100.70
        )
        self.assertEqual(signal["vixy_data_mode"], "MISSING")
        self.assertEqual(signal["market_direction"], "BULLISH")
        self.assertEqual(signal["entry_direction"], "")
        self.assertTrue(signal["exit_bullish_position"])
        self.assertEqual(signal["trade_signal"]["status"], "READY")

    def test_vixy_cache_status_is_visible_in_direction_basis_line(self):
        line = runtime._market_regime_usa_swing_trade_basis_line({
            "ready": True,
            "market_direction": "BULLISH",
            "vixy_data_mode": "CACHED",
            "vixy_cache_age_sec": 240.0,
            "soxx": {
                "structure_pattern": "HH_HL", "bullish_setup": True,
                "bullish_breakout": False, "latest_hh": {"price": 105.0},
            },
            "vixy": {"structure_pattern": "LH_LL", "bearish_setup": True},
            "trade_signal": {"entry": {}, "exit_by_direction": {}},
        })
        self.assertIn("참고 데이터 캐시 240s", line)


if __name__ == "__main__":
    unittest.main()
