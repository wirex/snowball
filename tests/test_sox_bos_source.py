import unittest

import pandas as pd

from sox_bos_source import prepare_sox_bos_minute_frame


class TestSoxBosSourceAdapter(unittest.TestCase):
    def test_converts_utc_timestamps_to_new_york_minute_keys(self):
        raw = pd.DataFrame({
            "Timestamp": pd.to_datetime([
                "2026-11-10T15:33:00Z",
                "2026-11-10T15:34:00Z",
                "2026-11-10T15:35:00Z",
            ], utc=True),
            "Open": [100.0, 101.0, 102.0],
            "High": [101.0, 102.0, 103.0],
            "Low": [99.0, 100.0, 101.0],
            "Close": [100.5, 101.5, 102.5],
            "Volume": [None, None, None],
        })
        frame, meta = prepare_sox_bos_minute_frame(
            raw, now=pd.Timestamp("2026-11-10T15:35:30Z")
        )
        self.assertEqual(frame["minute_key"].tolist(), ["202611101033", "202611101034"])
        self.assertEqual(float(frame["stck_prpr"].iloc[-1]), 101.5)
        self.assertEqual(meta["source_symbol"], "^SOX")
        self.assertEqual(meta["latest_bar_key"], "202611101034")
        self.assertAlmostEqual(meta["data_age_minutes"], 1.5)
        self.assertTrue(meta["available"])

    def test_excludes_the_current_forming_minute(self):
        raw = pd.DataFrame({
            "Timestamp": pd.to_datetime([
                "2026-11-10T15:34:00Z",
                "2026-11-10T15:35:00Z",
            ], utc=True),
            "Open": [100.0, 101.0],
            "High": [101.0, 102.0],
            "Low": [99.0, 100.0],
            "Close": [100.5, 101.5],
        })
        frame, _ = prepare_sox_bos_minute_frame(
            raw, now=pd.Timestamp("2026-11-10T15:35:59Z")
        )
        self.assertEqual(frame["minute_key"].tolist(), ["202611101034"])

    def test_forming_bar_filter_accepts_kst_aware_current_time(self):
        raw = pd.DataFrame({
            "Timestamp": pd.to_datetime([
                "2026-11-10T15:34:00Z",
                "2026-11-10T15:35:00Z",
            ], utc=True),
            "Open": [100.0, 101.0],
            "High": [101.0, 102.0],
            "Low": [99.0, 100.0],
            "Close": [100.5, 101.5],
        })
        # 15:35:30 UTC == 2026-11-11 00:35:30 KST.
        frame, meta = prepare_sox_bos_minute_frame(
            raw, now=pd.Timestamp("2026-11-11T00:35:30+09:00")
        )
        self.assertEqual(frame["minute_key"].tolist(), ["202611101034"])
        self.assertAlmostEqual(meta["data_age_minutes"], 1.5)

    def test_missing_volume_does_not_discard_price_structure_rows(self):
        raw = pd.DataFrame({
            "Timestamp": pd.to_datetime([
                "2026-11-10T15:33:00Z",
                "2026-11-10T15:34:00Z",
            ], utc=True),
            "Open": [100.0, 101.0],
            "High": [101.0, 102.0],
            "Low": [99.0, 100.0],
            "Close": [100.5, 101.5],
        })
        frame, _ = prepare_sox_bos_minute_frame(
            raw, now=pd.Timestamp("2026-11-10T15:36:00Z")
        )
        self.assertEqual(len(frame), 2)
        self.assertTrue(frame["cntg_vol"].isna().all())

    def test_empty_or_invalid_input_returns_unavailable(self):
        frame, meta = prepare_sox_bos_minute_frame(pd.DataFrame())
        self.assertTrue(frame.empty)
        self.assertFalse(meta["available"])

        raw = pd.DataFrame({"Timestamp": ["bad"], "Close": [100.0]})
        frame, meta = prepare_sox_bos_minute_frame(
            raw, now=pd.Timestamp("2026-11-10T15:36:00Z")
        )
        self.assertTrue(frame.empty)
        self.assertFalse(meta["available"])


if __name__ == "__main__":
    unittest.main()
