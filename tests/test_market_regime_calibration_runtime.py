import csv
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from market_regime_calibration_runtime import (
    get_market_regime_calibration_bars,
    import_calibration_csv_directory,
    upsert_market_regime_calibration_bars,
)


class MarketRegimeCalibrationRuntimeTests(unittest.TestCase):
    def test_usa_csv_import_keeps_only_completed_regular_session_bars(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            path = source / "USA_SOXL_20261214.csv"
            with path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=["datetime", "ticker", "open", "high", "low", "close", "volume"],
                )
                writer.writeheader()
                for clock, close in (
                    ("09:29:00", 99.0),
                    ("09:30:00", 100.0),
                    ("09:31:00", 101.0),
                    ("15:59:00", 102.0),
                    ("16:00:00", 103.0),
                ):
                    writer.writerow({
                        "datetime": f"2026-12-14 {clock}",
                        "ticker": "SOXL",
                        "open": close,
                        "high": close + 0.1,
                        "low": close - 0.1,
                        "close": close,
                        "volume": 100,
                    })
            now = datetime(2026, 12, 14, 17, 0, tzinfo=ZoneInfo("America/New_York")).timestamp()
            result = import_calibration_csv_directory(
                "USA", source, "ALPACA_IEX",
                db_path=root / "calibration.sqlite3", now_ts=now,
            )
            self.assertEqual(result["files"], 1)
            self.assertEqual(result["rows_upserted"], 3)
            bars = get_market_regime_calibration_bars(
                "SOXL", "USA", db_path=root / "calibration.sqlite3", now_ts=now,
            )
            self.assertEqual([bar["close"] for bar in bars], [100.0, 101.0, 102.0])
            self.assertTrue(all(bar["_calibration_source"] == "ALPACA_IEX" for bar in bars))

    def test_kor_csv_import_excludes_auction_and_out_of_session_prints(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            path = source / "KOR_069500_20261214.csv"
            with path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=["datetime", "ticker", "open", "high", "low", "close", "volume"],
                )
                writer.writeheader()
                for clock, close in (
                    ("08:59:00", 99.0),
                    ("09:00:00", 100.0),
                    ("15:19:00", 101.0),
                    ("15:20:00", 102.0),
                    ("15:29:00", 103.0),
                    ("15:30:00", 104.0),
                ):
                    writer.writerow({
                        "datetime": f"2026-12-14 {clock}",
                        "ticker": "069500",
                        "open": close,
                        "high": close + 0.1,
                        "low": close - 0.1,
                        "close": close,
                        "volume": 100,
                    })
            now = datetime(2026, 12, 14, 16, 0, tzinfo=ZoneInfo("Asia/Seoul")).timestamp()
            import_calibration_csv_directory(
                "KOR", source, "KIS_HISTORICAL",
                db_path=root / "calibration.sqlite3", now_ts=now,
            )
            bars = get_market_regime_calibration_bars(
                "069500", "KOR", db_path=root / "calibration.sqlite3", now_ts=now,
            )
            self.assertEqual([bar["close"] for bar in bars], [100.0, 101.0, 102.0, 103.0])

    def test_higher_priority_live_kis_bar_replaces_historical_quote(self):
        with tempfile.TemporaryDirectory() as temporary:
            database = Path(temporary) / "calibration.sqlite3"
            stamp = datetime(
                2026, 12, 14, 9, 30, tzinfo=ZoneInfo("America/New_York")
            ).timestamp()
            now = stamp + 3600
            alpaca = [{
                "timestamp": stamp, "open": 100, "high": 101,
                "low": 99, "close": 100, "volume": 100,
            }]
            kis = [{
                "timestamp": stamp, "open": 101, "high": 102,
                "low": 100, "close": 101, "volume": 200,
            }]
            upsert_market_regime_calibration_bars(
                "SOXL", "USA", alpaca, source="ALPACA_IEX",
                db_path=database, now_ts=now,
            )
            upsert_market_regime_calibration_bars(
                "SOXL", "USA", kis, source="KIS_LIVE",
                db_path=database, now_ts=now,
            )
            upsert_market_regime_calibration_bars(
                "SOXL", "USA",
                [{**alpaca[0], "close": 99}],
                source="ALPACA_IEX", db_path=database, now_ts=now,
            )
            bars = get_market_regime_calibration_bars(
                "SOXL", "USA", db_path=database, now_ts=now,
            )
            self.assertEqual(len(bars), 1)
            self.assertEqual(bars[0]["close"], 101.0)
            self.assertEqual(bars[0]["_calibration_source"], "KIS_LIVE")

    def test_forming_minute_is_never_returned_as_calibration_data(self):
        with tempfile.TemporaryDirectory() as temporary:
            database = Path(temporary) / "calibration.sqlite3"
            stamp = datetime(
                2026, 12, 14, 9, 30, tzinfo=ZoneInfo("America/New_York")
            ).timestamp()
            rows = [
                {"timestamp": stamp + offset * 60, "open": 100, "high": 101,
                 "low": 99, "close": 100 + offset, "volume": 100}
                for offset in range(3)
            ]
            upsert_market_regime_calibration_bars(
                "SOXL", "USA", rows, source="KIS_LIVE",
                db_path=database, now_ts=stamp + 3 * 60,
            )
            bars = get_market_regime_calibration_bars(
                "SOXL", "USA", db_path=database, now_ts=stamp + 2.5 * 60,
            )
            self.assertEqual(len(bars), 2)
            self.assertEqual([bar["close"] for bar in bars], [100.0, 101.0])


if __name__ == "__main__":
    unittest.main()
