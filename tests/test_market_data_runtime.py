"""Regression tests for shared KOR/USA market-data runtime state."""
import ast
import json
import re
import time
import threading
import tempfile
import os
import sqlite3
import unittest
from unittest.mock import patch
from pathlib import Path
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from market_data_runtime import install_market_data_runtime


ROOT = Path(__file__).resolve().parents[1]


EXPECTED = {
    "_market_data_cached_snapshot",
    "_symbol_market_db_number",
    "_symbol_market_db_connection",
    "_symbol_market_db_upsert_snapshot",
    "_symbol_market_db_upsert_bars",
    "_symbol_market_db_get_bars",
    "_symbol_market_db_get_slow_5m_history",
    "_symbol_market_db_upsert_trend_context",
    "_symbol_market_db_get_trend_context",
    "_symbol_market_db_latest_cycle_key",
    "_symbol_market_db_get_fetch_state",
    "_symbol_market_db_should_fetch",
    "_symbol_market_db_record_fetch",
    "_symbol_market_db_get_snapshot",
    "_symbol_market_db_get_snapshots",
    "_refresh_usa_symbol_market_db",
    "_fetch_kis_usa_kor_context_history",
    "_market_regime_read_kor_us_context_snapshot",
    "_market_regime_fetch_shared_usa_snapshot",
    "_market_regime_read_usa_symbol_db_snapshot",
    "_kis_market_regime_pick",
    "_kis_market_regime_float",
    "_kis_market_regime_parse_bars",
    "_kis_market_regime_api_get",
    "_kis_market_data_request_with_timeout_retry",
    "_usa_market_regime_history_default",
    "_usa_market_regime_history_load",
    "_usa_market_regime_history_save",
    "_usa_market_regime_history_merge",
    "_usa_kis_pinc_for_session",
    "_usa_kis_exchange_routes_for_symbol",
    "_fetch_kis_kor_previous_close",
    "_fetch_kis_kor_decision_snapshot",
    "_fetch_kis_usa_instrument_snapshot",
    "_fetch_kis_usa_macro_etf_snapshots",
    "_fetch_kis_usa_simple_snapshot",
    "_market_regime_fetch_kor_bluechips",
    "_market_regime_fetch_kor_us_context",
    "_market_regime_fetch_usa_snapshot",
    "fetch_usa_kis_minute_dataframe",
    "fetch_market_dataframe",
}


class MarketDataRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.db_tempdir = tempfile.TemporaryDirectory(prefix="snowball-symbol-db-test-")
        self.addCleanup(self.db_tempdir.cleanup)
        self.namespace = {
            "time": time,
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
            "threading": threading,
            "LIVE_CONFIG": {},
            "usa_session_from_kst": lambda _value: "REGULAR",
            "SYMBOL_MARKET_DB_DIR": os.path.join(self.db_tempdir.name, "symbols"),
        }
        self.installed = install_market_data_runtime(self.namespace)
        self.namespace.update(self.installed)

    def test_installer_exports_all_market_data_adapters(self):
        self.assertEqual(set(self.installed), EXPECTED)
        self.assertTrue(all(callable(function) for function in self.installed.values()))
        self.assertTrue(
            all(function.__globals__ is self.namespace for function in self.installed.values())
        )

    def test_kor_previous_close_adapter_reads_stock_and_futures_fields(self):
        calls = []
        self.namespace.update({
            "CONFIG": {"URL_BASE": "https://kis.example"},
            "build_headers": lambda tr_id: {"tr_id": tr_id},
        })

        def fake_kis_request(method, url, headers=None, params=None, timeout=None):
            calls.append((method, url, headers, dict(params or {}), timeout))
            if "domestic-futureoption" in url:
                body = {"rt_cd": "0", "output1": {"futs_prdy_clpr": "842.40"}}
            else:
                body = {"rt_cd": "0", "output": {"stck_prdy_clpr": "100760"}}
            return SimpleNamespace(json=lambda: body)

        self.namespace["kis_request"] = fake_kis_request
        helper = self.installed["_fetch_kis_kor_previous_close"]

        self.assertEqual(helper("005930", instrument="STOCK"), 100760.0)
        self.assertEqual(helper("A01612", instrument="FUTURES"), 842.4)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][2]["tr_id"], "FHKST01010100")
        self.assertEqual(calls[0][3]["FID_INPUT_ISCD"], "005930")
        self.assertTrue(calls[0][1].endswith("/uapi/domestic-stock/v1/quotations/inquire-price"))
        self.assertEqual(calls[1][2]["tr_id"], "FHMIF10000000")
        self.assertEqual(calls[1][3]["FID_INPUT_ISCD"], "A01612")
        self.assertTrue(calls[1][1].endswith("/uapi/domestic-futureoption/v1/quotations/inquire-price"))

    def test_kor_previous_close_adapter_fails_closed_for_bad_quote(self):
        self.namespace.update({
            "CONFIG": {"URL_BASE": "https://kis.example"},
            "build_headers": lambda tr_id: {"tr_id": tr_id},
            "kis_request": lambda *_args, **_kwargs: SimpleNamespace(
                json=lambda: {"rt_cd": "1", "msg1": "no quote"}
            ),
        })
        self.assertIsNone(
            self.installed["_fetch_kis_kor_previous_close"]("005930", "STOCK")
        )

    def test_bound_usa_instrument_collector_has_timezone_in_server_namespace(self):
        server_source = (ROOT / "server.py").read_text(encoding="utf-8")
        server_tree = ast.parse(server_source)
        imports_timezone = any(
            isinstance(node, ast.ImportFrom)
            and node.module == "datetime"
            and any(alias.name == "timezone" for alias in node.names)
            for node in ast.walk(server_tree)
        )
        self.assertTrue(
            imports_timezone,
            "server.py must import timezone because rebound market-data functions use its globals",
        )

        # The collector is rebound to server.py's namespace, not its defining
        # module namespace. Exercise the exact timezone-dependent preflight
        # with an empty exchange list so no live KIS request is made.
        namespace = {
            "SYMBOL_MARKET_DB_DIR": os.path.join(
                self.db_tempdir.name, "empty-exchange-check"
            ),
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
            "threading": threading,
            "usa_session_from_kst": lambda _value: "AFTER",
            "LIVE_CONFIG": {},
            "SYMBOL_MARKET_DB_DIR": os.path.join(os.getcwd(), ".test_symbol_market_db"),
        }
        installed = install_market_data_runtime(namespace)
        namespace.update(installed)
        collector = installed["_fetch_kis_usa_instrument_snapshot"]

        for ticker in ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"):
            snapshot, errors = collector(
                ticker, (), 1_800_000_000.0,
                "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
            )
            self.assertIsNone(snapshot, ticker)
            self.assertEqual(errors, [], ticker)

    def test_shared_state_has_market_specific_slots_and_locks(self):
        state = self.namespace["MARKET_DATA_RUNTIME"]
        locks = self.namespace["MARKET_DATA_FETCH_LOCKS"]
        self.assertEqual(set(state), {"KOR", "USA"})
        self.assertEqual(set(state["KOR"]), {"snapshot", "fetched_at"})
        self.assertEqual(set(state["USA"]), {"snapshot", "fetched_at"})
        self.assertIsNot(locks["KOR"], locks["USA"])
        self.assertIn("KOR_DECISION_FETCH_LOCK", self.namespace)

    def test_cache_ttl_force_refresh_and_market_isolation(self):
        fetch = self.installed["_market_data_cached_snapshot"]
        calls = []

        def fetcher(now_ts):
            calls.append(now_ts)
            return {"generated_at": now_ts, "call": len(calls)}

        first = fetch(
            "KOR", "snapshot", "fetched_at", 45.0, fetcher, now_ts=1000.0
        )
        cached = fetch(
            "KOR", "snapshot", "fetched_at", 45.0, fetcher, now_ts=1010.0
        )
        self.assertIs(first, cached)
        self.assertEqual(len(calls), 1)

        refreshed = fetch(
            "KOR", "snapshot", "fetched_at", 45.0, fetcher,
            force=True, now_ts=1011.0,
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(refreshed["generated_at"], 1011.0)

        usa = fetch(
            "USA", "snapshot", "fetched_at", 45.0, fetcher, now_ts=1012.0
        )
        self.assertEqual(len(calls), 3)
        self.assertEqual(usa["generated_at"], 1012.0)
        self.assertIsNot(
            self.namespace["MARKET_DATA_RUNTIME"]["KOR"],
            self.namespace["MARKET_DATA_RUNTIME"]["USA"],
        )

    def test_cache_never_fetches_when_fetch_is_disallowed_even_without_cache(self):
        fetch = self.installed["_market_data_cached_snapshot"]
        calls = []

        def fetcher(now_ts):
            calls.append(now_ts)
            return {"generated_at": now_ts}

        missing = fetch(
            "USA", "snapshot", "fetched_at", 55.0, fetcher,
            force=True, allow_fetch=False, now_ts=1000.0,
        )
        self.assertIsNone(missing)
        self.assertEqual(calls, [])

        cached = fetch(
            "USA", "snapshot", "fetched_at", 55.0, fetcher,
            now_ts=1000.0,
        )
        paused = fetch(
            "USA", "snapshot", "fetched_at", 55.0, fetcher,
            force=True, allow_fetch=False, now_ts=2000.0,
        )
        self.assertIs(paused, cached)
        self.assertEqual(calls, [1000.0])

    def test_symbol_db_upgrades_early_preview_schema_before_creating_cycle_index(self):
        db_path = os.path.join(
            self.db_tempdir.name, "symbols", "QQQ.sqlite3"
        )
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        connection = sqlite3.connect(db_path)
        try:
            connection.execute(
                """
                CREATE TABLE symbol_bars (
                    interval_minutes INTEGER NOT NULL,
                    bar_timestamp REAL NOT NULL,
                    source_exchange TEXT NOT NULL DEFAULT '',
                    source_timezone TEXT NOT NULL DEFAULT '',
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL NOT NULL,
                    volume REAL NOT NULL DEFAULT 0,
                    fetched_at REAL NOT NULL,
                    PRIMARY KEY(interval_minutes, bar_timestamp, source_exchange)
                )
                """
            )
            connection.commit()
        finally:
            connection.close()
        connection = self.installed["_symbol_market_db_connection"]("QQQ")
        try:
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(symbol_bars)")
            }
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            self.assertTrue({
                "source_session", "cycle_key", "raw_local_date",
                "raw_local_time", "raw_kst_date", "raw_kst_time",
            }.issubset(columns))
            self.assertEqual(version, 2)
            indexes = {
                row[1] for row in connection.execute("PRAGMA index_list(symbol_bars)")
            }
            self.assertIn("idx_symbol_bars_cycle_lookup", indexes)
        finally:
            connection.close()

    def test_per_symbol_databases_isolate_snapshots_and_completed_bars(self):
        now_ts = 2_000.0
        upsert = self.installed["_symbol_market_db_upsert_snapshot"]
        get_one = self.installed["_symbol_market_db_get_snapshot"]
        upsert_bars = self.installed["_symbol_market_db_upsert_bars"]
        get_bars = self.installed["_symbol_market_db_get_bars"]

        qqq = {
            "symbol": "QQQ", "last": 510.25, "timestamp": 1_800.0,
            "source": "KIS OpenAPI", "source_frequency": "1m",
            "trend_source_timestamp": 1_500.0,
            "trend_source_received_at": 1_950.0,
        }
        soxx = {
            "symbol": "SOXX", "last": 250.50, "timestamp": 1_740.0,
            "source": "KIS OpenAPI", "source_frequency": "1m",
        }
        upsert("QQQ", qqq, now_ts=now_ts)
        upsert("SOXX", soxx, now_ts=now_ts)

        self.assertEqual(get_one("QQQ", now_ts=2_100.0)["last"], 510.25)
        self.assertEqual(get_one("SOXX", now_ts=2_100.0)["last"], 250.50)
        self.assertEqual(get_one("QQQ", now_ts=2_100.0)["age_sec"], 100.0)
        self.assertEqual(get_one("QQQ", now_ts=2_100.0)["trend_age_sec"], 150.0)
        self.assertEqual(get_one("QQQ", now_ts=2_100.0)["trend_age_basis"], "successful_5m_data_received_at")
        upsert(
            "QQQ", None, fetch_status="NO_DATA",
            last_error="KIS returned an empty candle list", now_ts=2_100.0,
        )
        preserved = get_one("QQQ", now_ts=2_200.0)
        self.assertEqual(preserved["last"], 510.25)
        self.assertEqual(preserved["symbol_db"]["fetch_status"], "NO_DATA")
        self.assertIn("empty candle", preserved["symbol_db"]["last_error"])
        self.assertEqual(preserved["age_sec"], 200.0)

        bars = [
            {"timestamp": 1_500.0, "open": 10, "high": 11, "low": 9, "close": 10.5, "volume": 100},
            {"timestamp": 1_800.0, "open": 10.5, "high": 12, "low": 10, "close": 11.5, "volume": 150},
            {"timestamp": 1_950.0, "open": 11.5, "high": 12, "low": 11, "close": 11.8, "volume": 80},
        ]
        inserted = upsert_bars(
            "QQQ", 1, bars, source_exchange="BAQ",
            source_timezone="America/New_York", fetched_at=2_000.0,
            source_session="REGULAR", cycle_key="2026-12-02",
        )
        self.assertEqual(inserted, 2)  # The 1,950 bar is still forming.
        self.assertEqual(len(get_bars("QQQ", 1, now_ts=2_000.0)), 2)
        self.assertEqual(
            len(get_bars("QQQ", 1, now_ts=2_000.0, cycle_key="2026-12-02")),
            2,
        )
        self.assertEqual(
            get_bars("QQQ", 1, now_ts=2_000.0, cycle_key="2026-12-01"),
            [],
        )
        self.assertEqual(get_bars("SOXX", 1, now_ts=2_000.0), [])

        db_dir = self.namespace["SYMBOL_MARKET_DB_DIR"]
        self.assertTrue(os.path.exists(os.path.join(db_dir, "QQQ.sqlite3")))
        self.assertTrue(os.path.exists(os.path.join(db_dir, "SOXX.sqlite3")))

    def test_day_core_collector_attaches_previous_regular_trend_anchor(self):
        now_kst = datetime(
            2026, 12, 3, 10, 21, tzinfo=ZoneInfo("Asia/Seoul")
        )
        now_ts = now_kst.timestamp()
        regular_open = datetime(
            2026, 12, 2, 9, 30, tzinfo=ZoneInfo("America/New_York")
        ).timestamp()
        day_open = datetime(
            2026, 12, 3, 10, 0, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        upsert_bars = self.installed["_symbol_market_db_upsert_bars"]

        previous_regular_bars = [{
            "timestamp": regular_open + index * 300.0,
            "open": 100.0 + index * 0.10,
            "high": 100.2 + index * 0.10,
            "low": 99.8 + index * 0.10,
            "close": 100.0 + index * 0.10,
            "volume": 500.0,
            "_cycle_key": "2026-12-02",
            "_source_session": "REGULAR",
        } for index in range(78)]
        current_day_five_minute_bars = [{
            "timestamp": day_open + index * 300.0,
            "open": 110.0 + index * 0.10,
            "high": 110.2 + index * 0.10,
            "low": 109.8 + index * 0.10,
            "close": 110.0 + index * 0.10,
            "volume": 50.0,
            "_cycle_key": "2026-12-03",
            "_source_session": "DAY",
        } for index in range(4)]
        current_day_minute_bars = [{
            "timestamp": day_open + index * 60.0,
            "open": 110.0 + index * 0.01,
            "high": 110.02 + index * 0.01,
            "low": 109.98 + index * 0.01,
            "close": 110.0 + index * 0.01,
            "volume": 10.0,
            "_cycle_key": "2026-12-03",
            "_source_session": "DAY",
        } for index in range(20)]

        upsert_bars(
            "QQQ", 5, previous_regular_bars, source_exchange="NAS",
            source_timezone="America/New_York", fetched_at=now_ts,
            source_session="REGULAR", cycle_key="2026-12-02",
        )
        upsert_bars(
            "QQQ", 5, current_day_five_minute_bars, source_exchange="BAQ",
            source_timezone="Asia/Seoul", fetched_at=now_ts,
            source_session="DAY", cycle_key="2026-12-03",
        )
        upsert_bars(
            "QQQ", 1, current_day_minute_bars, source_exchange="BAQ",
            source_timezone="Asia/Seoul", fetched_at=now_ts,
            source_session="DAY", cycle_key="2026-12-03",
        )

        self.namespace["usa_session_from_kst"] = lambda _value: "DAY"
        self.namespace["_kis_market_regime_api_get"] = lambda *args, **kwargs: {
            "rt_cd": "0",
            "msg_cd": "MCA00000",
            "msg1": "정상처리 되었습니다.",
            "output1": {"ektm": "", "etim": "", "more": "", "n": ""},
            "output2": [],
        }
        collector = self.installed["_fetch_kis_usa_instrument_snapshot"]
        snapshot, errors = collector(
            "QQQ",
            ("BAQ",),
            now_ts,
            "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
        )

        self.assertIsInstance(snapshot, dict)
        self.assertEqual(snapshot["session"], "DAY")
        self.assertEqual(snapshot["source_frequency"], "1m")
        self.assertFalse(snapshot["trend"]["ready"])
        self.assertTrue(snapshot["usa_day_anchor_trend"]["ready"])
        self.assertEqual(snapshot["usa_day_anchor_cycle_key"], "2026-12-02")
        self.assertEqual(snapshot["usa_day_anchor_exchange"], "NAS")
        self.assertEqual(snapshot["usa_day_anchor_trend"]["five_minute_bars"], 78)
        self.assertAlmostEqual(
            snapshot["last"], current_day_minute_bars[-1]["close"], places=4
        )

    def test_kor_us_context_reads_latest_regular_session_not_thin_day_rows(self):
        now_ts = datetime(
            2026, 12, 2, 14, 56, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        regular_open = datetime(
            2026, 12, 1, 9, 30, tzinfo=ZoneInfo("America/New_York")
        ).timestamp()
        upsert = self.installed["_symbol_market_db_upsert_bars"]

        for ticker in ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"):
            minute_bars = [
                {
                    "timestamp": regular_open + index * 60.0,
                    "open": 100.0 + index * 0.01,
                    "high": 100.2 + index * 0.01,
                    "low": 99.8 + index * 0.01,
                    "close": 100.0 + index * 0.01,
                    "volume": 100.0,
                    "_cycle_key": "2026-12-01",
                    "_source_session": "REGULAR",
                }
                for index in range(70)
            ]
            five_minute_bars = [
                {
                    "timestamp": regular_open + index * 300.0,
                    "open": 100.0 + index * 0.05,
                    "high": 100.3 + index * 0.05,
                    "low": 99.8 + index * 0.05,
                    "close": 100.0 + index * 0.05,
                    "volume": 500.0,
                    "_cycle_key": "2026-12-01",
                    "_source_session": "REGULAR",
                }
                for index in range(12)
            ]
            # Later DAY-market rows must not displace the latest standard
            # U.S. REGULAR session selected for the Korean market context.
            day_stamp = datetime(
                2026, 12, 2, 10, 0, tzinfo=ZoneInfo("Asia/Seoul")
            ).timestamp()
            day_bars = [{
                "timestamp": day_stamp,
                "open": 120.0,
                "high": 121.0,
                "low": 119.0,
                "close": 120.5,
                "volume": 1.0,
                "_cycle_key": "2026-12-02",
                "_source_session": "DAY",
            }]
            upsert(
                ticker, 1, minute_bars, source_exchange="NAS",
                source_timezone="America/New_York", fetched_at=now_ts,
                source_session="REGULAR", cycle_key="2026-12-01",
            )
            upsert(
                ticker, 5, five_minute_bars, source_exchange="NAS",
                source_timezone="America/New_York", fetched_at=now_ts,
                source_session="REGULAR", cycle_key="2026-12-01",
            )
            upsert(
                ticker, 1, day_bars, source_exchange="BAA",
                source_timezone="Asia/Seoul", fetched_at=now_ts,
                source_session="DAY", cycle_key="2026-12-02",
            )

        snapshot = self.installed["_market_regime_read_kor_us_context_snapshot"](
            now_ts=now_ts
        )
        for ticker in ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"):
            with self.subTest(ticker=ticker):
                row = snapshot[ticker]
                self.assertEqual(row["source_session"], "REGULAR")
                self.assertEqual(row["symbol_db"]["cycle_key"], "2026-12-01")
                self.assertEqual(row["source_frequency"], "1m")
                self.assertEqual(row["trend_source_frequency"], "5m")
                self.assertTrue(row["trend"]["ready"])
                self.assertIsNotNone(row["change_15m_pct"])
                self.assertLess(row["age_sec"], 259200.0)
        self.assertEqual(snapshot["errors"], {})

    def test_kor_context_uses_quality_complete_day_bars_when_regular_history_is_missing(self):
        now_ts = datetime(
            2026, 12, 2, 16, 0, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        day_open = datetime(
            2026, 12, 2, 10, 0, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        upsert = self.installed["_symbol_market_db_upsert_bars"]

        minute_bars = [{
            "timestamp": day_open + index * 60.0,
            "open": 100.0 + index * 0.01,
            "high": 100.2 + index * 0.01,
            "low": 99.8 + index * 0.01,
            "close": 100.0 + index * 0.01,
            "volume": 100.0,
            "_cycle_key": "2026-12-02",
            "_source_session": "DAY",
        } for index in range(70)]
        five_minute_bars = [{
            "timestamp": day_open + index * 300.0,
            "open": 100.0 + index * 0.05,
            "high": 100.3 + index * 0.05,
            "low": 99.8 + index * 0.05,
            "close": 100.0 + index * 0.05,
            "volume": 500.0,
            "_cycle_key": "2026-12-02",
            "_source_session": "DAY",
        } for index in range(12)]

        upsert(
            "QQQ", 1, minute_bars, source_exchange="BAQ",
            source_timezone="Asia/Seoul", fetched_at=now_ts,
            source_session="DAY", cycle_key="2026-12-02",
        )
        upsert(
            "QQQ", 5, five_minute_bars, source_exchange="BAQ",
            source_timezone="Asia/Seoul", fetched_at=now_ts,
            source_session="DAY", cycle_key="2026-12-02",
        )

        snapshot = self.installed["_market_regime_read_kor_us_context_snapshot"](
            now_ts=now_ts
        )
        row = snapshot["QQQ"]
        self.assertEqual(row["source_session"], "DAY")
        self.assertEqual(row["symbol_db"]["cycle_key"], "2026-12-02")
        self.assertEqual(row["symbol_db"]["one_minute_rows"], 70)
        self.assertEqual(row["symbol_db"]["five_minute_rows"], 12)
        self.assertTrue(row["trend"]["ready"])
        self.assertEqual(row["source_frequency"], "1m")
        self.assertIsNotNone(row["change_15m_pct"])
        self.assertIsNone(snapshot["errors"].get("QQQ"))

    def test_kor_and_usa_share_the_exact_same_usa_snapshot(self):
        calls = []
        symbols = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
        sample_ts = datetime(
            2026, 12, 2, 14, 56, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()

        def fake_collector(now_ts):
            calls.append(now_ts)
            result = {"errors": {}, "source": "KIS OpenAPI"}
            for index, ticker in enumerate(symbols):
                result[ticker] = {
                    "symbol": ticker,
                    "source_symbol": ticker,
                    "proxy_symbol": ticker,
                    "session": "DAY",
                    "source_session": "DAY",
                    "last": 120.0 + index,
                    "timestamp": now_ts - 120.0,
                    "age_sec": 59.0,
                    "source": "KIS OpenAPI",
                    "source_frequency": "1m",
                    "source_exchange": "BAQ",
                    "trend_source_timestamp": now_ts - 420.0,
                    "trend": {
                        "ready": True, "trend_score": float(index),
                        "five_minute_bars": 10, "required_bars": 10,
                    },
                    "change_1m_pct": 0.05,
                    "change_5m_pct": 0.10,
                    "change_15m_pct": 0.15,
                }
            return result

        self.namespace["_fetch_kis_usa_simple_snapshot"] = fake_collector
        kor_snapshot = self.installed["_market_regime_fetch_kor_us_context"](
            force=True, now_ts=sample_ts
        )
        usa_snapshot = self.installed["_market_regime_fetch_usa_snapshot"](
            now_ts=sample_ts + 20.0
        )

        self.assertEqual(len(calls), 1)
        for ticker in symbols:
            for field in (
                "last", "timestamp", "session", "trend",
                "change_1m_pct", "change_5m_pct", "change_15m_pct",
            ):
                self.assertEqual(
                    kor_snapshot[ticker].get(field),
                    usa_snapshot[ticker].get(field),
                    f"{ticker}.{field} must be shared by KOR and USA",
                )
        self.assertNotIn(
            "us_market_snapshot",
            self.namespace["MARKET_DATA_RUNTIME"]["KOR"],
        )

    def test_slow_ief_uup_history_merges_native_and_complete_1m_aggregates(self):
        now_ts = 1_800_000_000.0
        base = (int(now_ts) // 300 - 100) * 300.0
        upsert = self.installed["_symbol_market_db_upsert_bars"]

        native_bars = [{
            "timestamp": base + index * 300.0,
            "open": 100.0 + index,
            "high": 101.0 + index,
            "low": 99.0 + index,
            "close": 100.5 + index,
            "volume": 500.0,
        } for index in range(8)]
        upsert(
            "IEF", 5, native_bars, source_exchange="NAS",
            source_timezone="America/New_York", fetched_at=now_ts,
            source_session="REGULAR", cycle_key="2026-12-01",
        )

        minute_bars = []
        for bucket_index in (8, 9):
            for minute_offset in range(5):
                stamp = base + bucket_index * 300.0 + minute_offset * 60.0
                minute_bars.append({
                    "timestamp": stamp,
                    "open": 110.0 + bucket_index + minute_offset * 0.1,
                    "high": 111.0 + bucket_index + minute_offset * 0.1,
                    "low": 109.0 + bucket_index + minute_offset * 0.1,
                    "close": 110.0 + bucket_index + minute_offset * 0.1,
                    "volume": 100.0,
                })
        # This final bucket is intentionally incomplete: minute offset 3 is
        # missing, so it must not be turned into a synthetic 5m candle.
        for minute_offset in (0, 1, 2, 4):
            stamp = base + 10 * 300.0 + minute_offset * 60.0
            minute_bars.append({
                "timestamp": stamp,
                "open": 120.0,
                "high": 121.0,
                "low": 119.0,
                "close": 120.5,
                "volume": 100.0,
            })
        upsert(
            "IEF", 1, minute_bars, source_exchange="NAS",
            source_timezone="America/New_York", fetched_at=now_ts,
            source_session="REGULAR", cycle_key="2026-12-01",
        )

        # Legacy rows saved under the old, incorrect AMEX route must not leak
        # into IEF's NASDAQ slow-context history.
        upsert(
            "IEF", 5, [{
                "timestamp": base - 300.0,
                "open": 80.0, "high": 81.0, "low": 79.0,
                "close": 80.5, "volume": 100.0,
            }],
            source_exchange="AMS", source_timezone="America/New_York",
            fetched_at=now_ts, source_session="REGULAR",
            cycle_key="2026-12-01",
        )
        old_venue_minutes = [{
            "timestamp": base - 600.0 + offset * 60.0,
            "open": 70.0, "high": 71.0, "low": 69.0,
            "close": 70.5, "volume": 50.0,
        } for offset in range(5)]
        upsert(
            "IEF", 1, old_venue_minutes, source_exchange="AMS",
            source_timezone="America/New_York", fetched_at=now_ts,
            source_session="REGULAR", cycle_key="2026-12-01",
        )

        history = self.installed["_symbol_market_db_get_slow_5m_history"](
            "IEF", now_ts=now_ts, max_bars=720
        )
        self.assertEqual(len(history), 10)
        self.assertEqual(
            [int(row["timestamp"] // 300.0) for row in history],
            [int((base + index * 300.0) // 300.0) for index in range(10)],
        )
        # Real native 5m candles are retained, while the two later buckets
        # come from complete 1m sets. The incomplete eleventh bucket is absent.
        self.assertEqual(history[0]["close"], native_bars[0]["close"])
        self.assertEqual(history[8]["close"], 118.4)
        self.assertEqual(history[9]["close"], 119.4)

    def test_symbol_db_fetch_state_prevents_duplicate_bucket_and_keeps_raw_diagnostics(self):
        record = self.installed["_symbol_market_db_record_fetch"]
        should_fetch = self.installed["_symbol_market_db_should_fetch"]
        get_state = self.installed["_symbol_market_db_get_fetch_state"]
        args = {
            "symbol": "UUP",
            "interval_minutes": 5,
            "source_exchange": "BAY",
            "source_session": "DAY",
            "cycle_key": "2026-12-02",
        }
        self.assertTrue(should_fetch(**args, bucket_key="DAY:100"))
        record(
            **args,
            bucket_key="DAY:100",
            attempted_at=2_000.0,
            success=False,
            raw_rows=0,
            parsed_rows=0,
            output1_fields=("rsym", "zdiv"),
            output2_fields=(),
            message_code="0",
            message="정상처리 되었습니다. | stored_rows=4",
        )
        self.assertFalse(should_fetch(**args, bucket_key="DAY:100"))
        self.assertTrue(should_fetch(**args, bucket_key="DAY:101"))
        stored = get_state(**args)
        self.assertEqual(stored["message_code"], "0")
        self.assertEqual(stored["message"], "정상처리 되었습니다. | stored_rows=4")
        self.assertIn("stored_rows=4", stored["message"])
        self.assertEqual(stored["raw_rows"], 0)
        self.assertEqual(json.loads(stored["output1_fields"]), ["rsym", "zdiv"])
        self.assertEqual(json.loads(stored["output2_fields"]), [])

    def test_soxl_feed_diagnostics_capture_raw_parsed_stored_and_completed_bar_counts(self):
        runtime = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        regime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("stored_rows={stored_count}", runtime)
        self.assertIn("[SOXL KIS FEED]", runtime)
        self.assertIn('"_diagnostic_only": True', runtime)
        self.assertIn("not bool(soxl_snapshot.get(\"_diagnostic_only\"))", runtime)
        self.assertIn("latest_completed_1m_timestamp", runtime)
        self.assertNotIn("VERTEX_DETECTION_V3", regime)
        self.assertIn("soxl_completed_1m_count", regime)
        self.assertNotIn("soxl_completed_15m_count", regime)
        self.assertIn("_market_regime_common_pattern_snapshot(", regime)
        self.assertNotIn("VERTEX_DETECTION_V3", regime)
        self.assertIn("SOXL 데이터: 완료 1분봉", regime)

    def test_kis_day_parser_prefers_korean_time_fields_and_preserves_both_clocks(self):
        self.namespace.update({
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
        })
        parse = self.installed["_kis_market_regime_parse_bars"]
        kst_bar = datetime(
            2026, 12, 2, 12, 40, tzinfo=ZoneInfo("Asia/Seoul")
        )
        now_ts = datetime(
            2026, 12, 2, 12, 45, 1, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        payload = {
            "rt_cd": "0",
            "output2": [{
                # Exchange-local clock intentionally shows the NY previous-day
                # time; a DAYMARKET candle must use KIS's Korea clock instead.
                "xymd": "20261201",
                "xhms": "224000",
                "kymd": "20261202",
                "khms": "124000",
                "open": "100.0",
                "high": "101.0",
                "low": "99.0",
                "last": "100.5",
                "evol": "200",
            }],
        }
        rows = parse(payload, now_ts=now_ts, session="DAY")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["timestamp"], kst_bar.timestamp())
        self.assertEqual(rows[0]["_source_timezone"], "Asia/Seoul")
        self.assertEqual(rows[0]["_raw_local_date"], "20261201")
        self.assertEqual(rows[0]["_raw_local_time"], "224000")
        self.assertEqual(rows[0]["_raw_kst_date"], "20261202")
        self.assertEqual(rows[0]["_raw_kst_time"], "124000")

    def test_daytime_exchange_clock_auto_resolves_one_hour_offset_without_kst_fields(self):
        self.namespace.update({
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
        })
        parse = self.installed["_kis_market_regime_parse_bars"]
        now_kst = datetime(
            2026, 12, 2, 12, 45, 1, tzinfo=ZoneInfo("Asia/Seoul")
        )
        payload = {
            "rt_cd": "0",
            "output2": [{
                # The daytime route clock is Chicago-local (one hour behind NY).
                # No KST clock is supplied, so AUTO must infer from receipt time.
                "xymd": "20261201",
                "xhms": "214400",
                "open": "142.50",
                "high": "142.70",
                "low": "142.40",
                "last": "142.65",
                "evol": "200",
            }],
        }
        rows = parse(
            payload,
            now_ts=now_kst.timestamp(),
            session="DAY",
            source_timezone="AUTO",
        )
        expected = datetime(
            2026, 12, 1, 21, 44, tzinfo=ZoneInfo("America/Chicago")
        ).timestamp()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["timestamp"], expected)
        self.assertEqual(rows[0]["_source_timezone"], "America/Chicago")
        self.assertEqual(rows[0]["close"], 142.65)

    def test_usa_kis_pinc_uses_current_day_only_for_live_sessions(self):
        pinc = self.installed["_usa_kis_pinc_for_session"]
        for session in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
            with self.subTest(session=session):
                self.assertEqual(pinc(session), "0")
        for session in ("GAP", "CLOSED", "", None):
            with self.subTest(session=session):
                self.assertEqual(pinc(session), "1")

    def test_kor_context_history_follows_official_kis_pagination_contract(self):
        now_ts = datetime(
            2026, 12, 2, 14, 56, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        base = datetime(
            2026, 12, 1, 10, 0, tzinfo=ZoneInfo("America/New_York")
        ).timestamp()
        calls = []

        def fake_api_get(_path, _tr_id, params, timeout=7, tr_cont=""):
            del timeout
            copied = dict(params)
            copied["tr_cont"] = tr_cont
            calls.append(copied)
            interval = int(params["NMIN"])
            page = 1 if params["NEXT"] == "" else 2
            page_count = 6 if interval == 5 else 11
            first_offset = 20 if page == 1 else 20 - page_count
            bars = [{
                "timestamp": base + (first_offset - index) * interval * 60.0,
                "open": 100.0,
                "high": 101.0,
                "low": 99.0,
                "close": 100.5,
                "volume": 100.0,
            } for index in range(page_count)]
            return {
                "output2": [{"xymd": "20261201", "xhms": "100000"}],
                "parsed": bars,
                "_kis_tr_cont": "M" if page == 1 else "",
                "msg_cd": "MCA00000",
                "msg1": "정상처리 되었습니다.",
            }

        self.namespace.update({
            "_kis_market_regime_api_get": fake_api_get,
            "_kis_market_regime_parse_bars": (
                lambda payload, **_kwargs: payload.get("parsed") or []
            ),
        })
        errors = self.installed["_fetch_kis_usa_kor_context_history"](
            now_ts=now_ts, symbols=("QQQ",)
        )

        self.assertEqual(errors, {})
        self.assertEqual(len(calls), 4)  # 2 intervals × 2 pages.
        for interval in (5, 1):
            interval_calls = [row for row in calls if row["NMIN"] == str(interval)]
            self.assertEqual(len(interval_calls), 2)
            first, second = interval_calls
            self.assertEqual(first["PINC"], "1")
            self.assertEqual(first["NEXT"], "")
            self.assertEqual(first["KEYB"], "")
            self.assertEqual(first["NREC"], "120")
            self.assertEqual(second["PINC"], "1")
            self.assertEqual(second["NEXT"], "1")
            self.assertTrue(second["KEYB"])
        stored_1m = self.installed["_symbol_market_db_get_bars"](
            "QQQ", 1, now_ts=now_ts
        )
        stored_5m = self.installed["_symbol_market_db_get_bars"](
            "QQQ", 5, now_ts=now_ts
        )
        self.assertEqual(len(stored_1m), 22)
        self.assertEqual(len(stored_5m), 12)
        self.assertTrue(all(row["_source_session"] == "REGULAR" for row in stored_1m))
        self.assertEqual(
            [
                row["tr_cont"]
                for row in calls
                if row["NMIN"] == "5"
            ],
            ["", "N"],
        )
        self.assertEqual(
            [
                row["tr_cont"]
                for row in calls
                if row["NMIN"] == "1"
            ],
            ["", "N"],
        )
        request_cycle = "KOR_CONTEXT:2026-12-02"
        for interval in (1, 5):
            state = self.installed["_symbol_market_db_get_fetch_state"](
                "QQQ", interval, "NAS", "KOR_CONTEXT_V2", request_cycle
            )
            self.assertTrue(state["success"])


    def test_kor_context_paginates_full_120_row_page_without_tr_cont_header(self):
        now_ts = datetime(
            2026, 12, 2, 16, 0, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        regular_open = datetime(
            2026, 12, 1, 9, 30, tzinfo=ZoneInfo("America/New_York")
        ).timestamp()
        day_open = datetime(
            2026, 12, 2, 11, 0, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        calls = []

        def classify_session(value):
            local = value.astimezone(ZoneInfo("Asia/Seoul"))
            if local.hour >= 23 or local.hour < 6:
                return "REGULAR"
            if 11 <= local.hour < 18:
                return "DAY"
            return "GAP"

        def make_bars(start, count, interval):
            return [{
                "timestamp": start + index * interval * 60.0,
                "open": 100.0 + index * 0.01,
                "high": 100.2 + index * 0.01,
                "low": 99.8 + index * 0.01,
                "close": 100.0 + index * 0.01,
                "volume": 100.0,
            } for index in range(count)]

        def fake_api_get(_path, _tr_id, params, timeout=7, tr_cont=""):
            del timeout
            copied = dict(params)
            copied["tr_cont"] = tr_cont
            calls.append(copied)
            interval = int(params["NMIN"])
            if interval == 5:
                parsed = make_bars(regular_open, 10, 5)
            elif params["NEXT"] == "":
                # A full 120-row current DAY page has no tr_cont response
                # header. The collector must still request the older page.
                parsed = make_bars(day_open, 120, 1)
            else:
                parsed = make_bars(regular_open, 21, 1)
            return {
                "output2": [
                    {"xymd": "20261202", "xhms": "110000"}
                    for _ in parsed
                ],
                "parsed": parsed,
                "_kis_tr_cont": "",
                "msg_cd": "MCA00000",
                "msg1": "정상처리 되었습니다.",
            }

        self.namespace.update({
            "usa_session_from_kst": classify_session,
            "_kis_market_regime_api_get": fake_api_get,
            "_kis_market_regime_parse_bars": (
                lambda payload, **_kwargs: payload.get("parsed") or []
            ),
        })
        errors = self.installed["_fetch_kis_usa_kor_context_history"](
            now_ts=now_ts, symbols=("QQQ",)
        )

        self.assertEqual(errors, {})
        self.assertEqual(len(calls), 3)  # 5m once; 1m full page + older page.
        minute_calls = [row for row in calls if row["NMIN"] == "1"]
        self.assertEqual(len(minute_calls), 2)
        first, second = minute_calls
        self.assertEqual(first["NEXT"], "")
        self.assertEqual(first["PINC"], "1")
        self.assertEqual(second["NEXT"], "1")
        self.assertEqual(second["PINC"], "1")
        self.assertEqual(second["tr_cont"], "N")
        self.assertTrue(second["KEYB"])

        stored_1m = self.installed["_symbol_market_db_get_bars"](
            "QQQ", 1, now_ts=now_ts
        )
        session_counts = {}
        for row in stored_1m:
            session = row["_source_session"]
            session_counts[session] = session_counts.get(session, 0) + 1
        self.assertEqual(session_counts.get("DAY"), 120)
        self.assertEqual(session_counts.get("REGULAR"), 21)

        request_cycle = "KOR_CONTEXT:2026-12-02"
        for interval in (1, 5):
            state = self.installed["_symbol_market_db_get_fetch_state"](
                "QQQ", interval, "NAS", "KOR_CONTEXT_V2", request_cycle
            )
            self.assertTrue(state["success"])


    def test_kor_context_partial_history_is_not_cached_as_success(self):
        now_ts = datetime(
            2026, 12, 2, 14, 56, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        base = datetime(
            2026, 12, 1, 10, 0, tzinfo=ZoneInfo("America/New_York")
        ).timestamp()
        calls = []

        def fake_api_get(_path, _tr_id, params, timeout=7, tr_cont=""):
            del timeout
            calls.append((dict(params), tr_cont))
            interval = int(params["NMIN"])
            return {
                "output2": [{"xymd": "20261201", "xhms": "100000"}],
                "parsed": [{
                    "timestamp": base + interval * 60.0,
                    "open": 100.0,
                    "high": 101.0,
                    "low": 99.0,
                    "close": 100.5,
                    "volume": 100.0,
                }],
                "_kis_tr_cont": "",
                "msg_cd": "MCA00000",
                "msg1": "정상처리 되었습니다.",
            }

        self.namespace.update({
            "_kis_market_regime_api_get": fake_api_get,
            "_kis_market_regime_parse_bars": (
                lambda payload, **_kwargs: payload.get("parsed") or []
            ),
        })
        errors = self.installed["_fetch_kis_usa_kor_context_history"](
            now_ts=now_ts, symbols=("QQQ",)
        )
        self.assertIn("QQQ", errors)
        self.assertEqual(len(calls), 2)
        request_cycle = "KOR_CONTEXT:2026-12-02"
        for interval in (1, 5):
            state = self.installed["_symbol_market_db_get_fetch_state"](
                "QQQ", interval, "NAS", "KOR_CONTEXT_V2", request_cycle
            )
            self.assertFalse(state["success"])

        # An incomplete response can be retried after the five-minute cooldown.
        self.installed["_fetch_kis_usa_kor_context_history"](
            now_ts=now_ts + 301.0, symbols=("QQQ",)
        )
        self.assertEqual(len(calls), 4)

    def test_market_data_runtime_release_version(self):
        source = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        self.assertIn('VERSION = "12.30.01"', source)

    def test_kis_etf_exchange_routes_are_session_specific(self):
        routes = self.installed["_usa_kis_exchange_routes_for_symbol"]
        self.assertEqual(routes("QQQ", "DAY"), ("BAQ",))
        self.assertEqual(routes("SOXX", "DAY"), ("BAQ",))
        self.assertEqual(routes("QQQ", "PREMARKET"), ("NAS",))
        expected_after_routes = {
            "QQQ": ("NAS", "BAQ"),
            "SOXX": ("NAS", "BAQ"),
            "IEF": ("NAS", "BAQ"),
            "VIXY": ("AMS", "NAS", "BAA"),
            "USO": ("AMS", "BAA"),
            "UUP": ("AMS", "BAA"),
            "SOXL": ("AMS", "BAA"),
            "SOXS": ("AMS", "BAA"),
        }
        for ticker, expected in expected_after_routes.items():
            self.assertEqual(routes(ticker, "AFTER"), expected, ticker)
        self.assertEqual(routes("IEF", "DAY"), ("BAQ",))
        self.assertEqual(routes("IEF", "PREMARKET"), ("NAS",))
        self.assertEqual(routes("VIXY", "DAY"), ("BAA",))
        self.assertEqual(routes("VIXY", "REGULAR"), ("AMS", "NAS"))
        self.assertEqual(routes("USO", "DAY"), ("BAA",))
        self.assertEqual(routes("UUP", "DAY"), ("BAA",))
        self.assertEqual(routes("UUP", "PREMARKET"), ("AMS",))
        self.assertEqual(routes("UUP", "REGULAR"), ("AMS",))
        self.assertEqual(routes("SOXL", "DAY"), ("BAA",))
        self.assertEqual(routes("SOXL", "REGULAR"), ("AMS",))
        self.assertEqual(routes("UNKNOWN", "DAY"), ())
        self.assertEqual(routes("UNKNOWN", "REGULAR"), ("NAS",))

        winter_before_open = datetime(
            2026, 12, 7, 10, 59, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        winter_open = datetime(
            2026, 12, 7, 11, 0, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        self.assertEqual(
            routes("QQQ", "DAY", now_ts=winter_before_open), ("BAQ",)
        )
        self.assertEqual(
            routes("SOXL", "DAY", now_ts=winter_before_open), ("BAA",)
        )
        self.assertEqual(
            routes("QQQ", "DAY", now_ts=winter_open), ("NAS", "BAQ")
        )
        self.assertEqual(
            routes("SOXX", "DAY", now_ts=winter_open), ("NAS", "BAQ")
        )
        self.assertEqual(
            routes("USO", "DAY", now_ts=winter_open), ("AMS", "BAA")
        )

        summer_open = datetime(
            2026, 7, 15, 10, 0, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        self.assertEqual(
            routes("QQQ", "DAY", now_ts=summer_open), ("NAS", "BAQ")
        )

    def test_usa_minute_dataframe_ignores_stale_session_setting_and_rejects_old_response(self):
        try:
            import pandas as pd
        except ImportError:
            self.skipTest("pandas is not installed in this test environment")
        import re

        now_kst = datetime(2026, 12, 2, 11, 30, tzinfo=ZoneInfo("Asia/Seoul"))
        now_ts = now_kst.timestamp()
        old_ny = datetime.fromtimestamp(
            now_ts - 3600.0, ZoneInfo("America/New_York")
        )
        old_cache_frame = pd.DataFrame([{
            "minute_key": old_ny.strftime("%Y%m%d%H%M"),
            "stck_prpr": 100.0,
        }])
        old_cache_frame.attrs["bar_timezone"] = "America/New_York"
        cache_key = "SOXX:NAS:America/New_York:DAY"
        request_calls = []
        events = []

        class FakeResponse:
            def json(self):
                return {
                    "rt_cd": "0",
                    "output2": [{
                        "xymd": old_ny.strftime("%Y%m%d"),
                        "xhms": old_ny.strftime("%H%M%S"),
                        "last": "123.45",
                        "open": "123.00",
                        "high": "123.50",
                        "low": "122.95",
                        "evol": "100",
                    }],
                }

        def fake_request(method, url, headers=None, params=None, timeout=5):
            request_calls.append(dict(params or {}))
            return FakeResponse()

        namespace = {
            "time": SimpleNamespace(time=lambda: now_ts),
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
            "pd": pd,
            "re": re,
            "usa_session_from_kst": lambda value: "DAY",
            "usa_kis_bar_timezone": lambda session: "America/New_York",
            "minute_key_to_kst": lambda key, zone: (
                datetime.strptime(key, "%Y%m%d%H%M")
                .replace(tzinfo=ZoneInfo(zone))
                .astimezone(ZoneInfo("Asia/Seoul"))
            ),
            "_as_kst_datetime": lambda value=None: (
                value.astimezone(ZoneInfo("Asia/Seoul")) if value is not None else now_kst
            ),
            "LIVE_CONFIG": {
                # Deliberately stale: current time and the common session resolver say DAY.
                "USA_SESSION": "REGULAR",
                "USA_KIS_MINUTE_CACHE_TTL_SEC": 15.0,
                "_USA_KIS_MINUTE_DATA_CACHE": {
                    cache_key: {
                        "fetched_at": now_ts - 120.0,
                        "frame": old_cache_frame,
                    }
                },
            },
            "CONFIG": {"URL_BASE": "https://kis.example"},
            "build_headers": lambda tr_id: {"authorization": "Bearer test"},
            "kis_request": fake_request,
            "log_event_keepalive": lambda *args, **kwargs: events.append(args),
        }
        installed = install_market_data_runtime(namespace)
        namespace.update(installed)
        namespace["usa_session_from_kst"] = lambda value: "DAY"
        namespace["usa_kis_bar_timezone"] = lambda session: "America/New_York"
        namespace["minute_key_to_kst"] = lambda key, zone: (
            datetime.strptime(key, "%Y%m%d%H%M")
            .replace(tzinfo=ZoneInfo(zone))
            .astimezone(ZoneInfo("Asia/Seoul"))
        )
        namespace["_as_kst_datetime"] = lambda value=None: (
            value.astimezone(ZoneInfo("Asia/Seoul")) if value is not None else now_kst
        )
        namespace["build_headers"] = lambda tr_id: {"authorization": "Bearer test"}
        namespace["kis_request"] = fake_request
        namespace["log_event_keepalive"] = lambda *args, **kwargs: events.append(args)

        result = installed["fetch_usa_kis_minute_dataframe"]("SOXX")

        self.assertTrue(result.empty)
        self.assertEqual(len(request_calls), 1)
        self.assertEqual(request_calls[0]["EXCD"], "NAS")
        self.assertEqual(request_calls[0]["PINC"], "0")
        self.assertTrue(any("오래된 분봉 거부" in str(item) for item in events))

    def test_pure_kis_row_helpers(self):
        pick = self.installed["_kis_market_regime_pick"]
        to_float = self.installed["_kis_market_regime_float"]
        self.assertEqual(pick({"SYMB": "SOXX"}, ["symb"]), "SOXX")
        self.assertEqual(to_float({"close": "1,234.50"}, ["close"]), 1234.5)
        self.assertIsNone(to_float({"close": "N/A"}, ["close"]))

    def test_usa_simple_snapshot_uses_qqq_and_soxx_etfs_without_futures(self):
        calls = []
        self.namespace.update({
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
            "usa_session_from_kst": lambda _value: "DAY",
            "_fetch_kis_usa_instrument_snapshot": (
                lambda ticker, exchanges, now_ts, path: (
                    calls.append(("stock", ticker, tuple(exchanges), path)) or (None, [])
                )
            ),
            "_fetch_kis_usa_macro_etf_snapshots": (
                lambda now_ts: {
                    "macro": {
                        "UUP": {
                            "last": 28.0, "timestamp": now_ts - 60.0,
                            "age_sec": 60.0, "trend": {"ready": True, "trend_score": 22.0},
                        },
                    },
                    "errors": {},
                }
            ),
        })

        result = self.installed["_fetch_kis_usa_simple_snapshot"](
            now_ts=1_800_000_000.0
        )

        self.assertIsNone(result["QQQ"])
        self.assertIsNone(result["SOXX"])
        self.assertIsNone(result["VIXY"])
        self.assertIsNone(result["USO"])
        self.assertIsNone(result["IEF"])
        self.assertEqual(result["UUP"]["proxy_symbol"], "UUP")
        self.assertEqual(result["UUP"]["symbol"], "UUP")
        self.assertEqual(set(("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")).issubset(result), True)
        self.assertNotIn("NQ", result)
        self.assertFalse(any(call[0] == "futures" for call in calls))
        stock_calls = [call for call in calls if call[0] == "stock"]
        self.assertEqual([call[1] for call in stock_calls], ["QQQ", "SOXX"])
        self.assertEqual([call[2] for call in stock_calls], [("NAS", "BAQ"), ("NAS", "BAQ")])

    def test_uup_kis_routes_use_configured_amex_route(self):
        calls = []
        self.namespace.update({
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
            "usa_session_from_kst": lambda _value: "PREMARKET",
            "_fetch_kis_usa_instrument_snapshot": (
                lambda ticker, exchanges, now_ts, path: (
                    calls.append((ticker, tuple(exchanges))) or (
                        {
                            "last": 29.0, "timestamp": now_ts - 60.0,
                            "age_sec": 60.0,
                            "trend": {"ready": True, "trend_score": 0.2,
                                      "five_minute_bars": 10, "required_bars": 10},
                        },
                        [],
                    )
                )
            ),
        })
        self.installed["_fetch_kis_usa_macro_etf_snapshots"](
            now_ts=1_800_000_000.0
        )
        uup_call = next(call for call in calls if call[0] == "UUP")
        self.assertEqual(uup_call[1], ("AMS",))

    def test_uup_daymarket_uses_both_routes_during_overnight_exchange(self):
        calls = []
        self.namespace.update({
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
            "usa_session_from_kst": lambda _value: "DAY",
            "_fetch_kis_usa_instrument_snapshot": (
                lambda ticker, exchanges, now_ts, path: (
                    calls.append((ticker, tuple(exchanges))) or (
                        {
                            "last": 29.0, "timestamp": now_ts - 60.0,
                            "age_sec": 60.0,
                            "trend": {"ready": True, "trend_score": 0.2,
                                      "five_minute_bars": 10, "required_bars": 10},
                        },
                        [],
                    )
                )
            ),
        })
        self.installed["_fetch_kis_usa_macro_etf_snapshots"](
            now_ts=1_800_000_000.0
        )
        uup_call = next(call for call in calls if call[0] == "UUP")
        self.assertEqual(uup_call[1], ("AMS", "BAA"))


    def test_usa_history_merge_imports_strategy_helpers_after_server_rebinding(self):
        # The production installer rebinds this function into server.py's
        # namespace. Its strategy helpers must therefore be imported locally,
        # not referenced as unregistered module globals.
        now_kst = datetime(2026, 12, 2, 12, 42, 14, tzinfo=ZoneInfo("Asia/Seoul"))
        now_ts = now_kst.timestamp()
        history_state = {
            "version": 1,
            "trade_date": "",
            "bars": {},
            "last_save_ts": 0.0,
        }
        namespace = {
            "threading": threading,
            "SYMBOL_MARKET_DB_DIR": os.path.join(self.db_tempdir.name, "history"),
            "USA_MARKET_REGIME_HISTORY": history_state,
            "USA_MARKET_REGIME_HISTORY_LOCK": threading.RLock(),
        }
        installed = install_market_data_runtime(namespace)
        namespace.update(installed)

        def bar(seconds_ago, close):
            return {
                "timestamp": now_ts - seconds_ago,
                "open": close - 0.1,
                "high": close + 0.1,
                "low": close - 0.2,
                "close": close,
                "volume": 100.0,
            }

        merge_history = installed["_usa_market_regime_history_merge"]
        first = merge_history("VIXY", [bar(900, 20.0), bar(600, 20.1)], now_ts)
        combined = merge_history("VIXY", [bar(300, 20.2)], now_ts)

        self.assertEqual(len(first), 2)
        self.assertEqual(len(combined), 3)
        self.assertEqual(history_state["trade_date"], "2026-12-02")
        self.assertEqual(len(history_state["bars"]["VIXY"]), 3)
        self.assertEqual(combined[-1]["close"], 20.2)

    def test_all_usa_etfs_fall_back_to_latest_persisted_completed_cycle(self):
        from forecast_engine import score_usa_decision
        from market_regime_strategy import usa_market_cycle_key

        now_kst = datetime(2026, 12, 3, 11, 54, tzinfo=ZoneInfo("Asia/Seoul"))
        now_ts = now_kst.timestamp()
        current_cycle = usa_market_cycle_key(now_ts)
        regular_open = datetime(
            2026, 12, 2, 9, 30, tzinfo=ZoneInfo("America/New_York")
        ).timestamp()
        day_partial_open = datetime(
            2026, 12, 3, 11, 45, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        upsert_bars = self.installed["_symbol_market_db_upsert_bars"]

        routes = {
            "QQQ": ("BAQ", "NAS"),
            "SOXX": ("BAQ", "NAS"),
            "VIXY": ("BAA", "AMS"),
            "USO": ("BAA", "AMS"),
            "IEF": ("BAQ", "NAS"),
            "UUP": ("BAA", "AMS"),
        }
        snapshots = {}

        def history_bars(start, count, interval, base, cycle, session):
            rows = []
            for index in range(count):
                stamp = start + index * interval * 60.0
                close = base + index * 0.015
                rows.append({
                    "timestamp": stamp,
                    "open": close - 0.005,
                    "high": close + 0.02,
                    "low": close - 0.02,
                    "close": close,
                    "volume": 100.0,
                    "_cycle_key": cycle,
                    "_source_session": session,
                })
            return rows

        self.namespace["usa_session_from_kst"] = lambda _value: "DAY"
        self.namespace["_kis_market_regime_api_get"] = lambda *args, **kwargs: {
            "rt_cd": "0",
            "msg_cd": "MCA00000",
            "msg1": "정상처리 되었습니다.",
            "output1": {"ektm": "", "etim": "", "more": "", "n": ""},
            "output2": [],
        }

        for index, (ticker, (day_exchange, regular_exchange)) in enumerate(routes.items()):
            base_price = 100.0 + index * 10.0
            prior_5m = history_bars(
                regular_open, 78, 5, base_price, "2026-12-02", "REGULAR"
            )
            prior_1m = history_bars(
                regular_open, 390, 1, base_price, "2026-12-02", "REGULAR"
            )
            partial_5m = history_bars(
                day_partial_open, 1, 5, base_price + 2.0, current_cycle, "DAY"
            )
            partial_1m = history_bars(
                day_partial_open + 3 * 60.0, 5, 1,
                base_price + 2.1, current_cycle, "DAY"
            )
            # UUP deliberately has no stored 5m history either; verify
            # its previous 1m candles can still rebuild a valid trend.
            if ticker != "UUP":
                upsert_bars(
                    ticker, 5, prior_5m, source_exchange=regular_exchange,
                    source_timezone="America/New_York", fetched_at=now_ts,
                    source_session="REGULAR", cycle_key="2026-12-02",
                )
            upsert_bars(
                ticker, 1, prior_1m, source_exchange=regular_exchange,
                source_timezone="America/New_York", fetched_at=now_ts,
                source_session="REGULAR", cycle_key="2026-12-02",
            )
            # UUP deliberately has no current DAY bars; its snapshot must
            # be reconstructed entirely from the latest persisted REGULAR cycle.
            if ticker != "UUP":
                upsert_bars(
                    ticker, 5, partial_5m, source_exchange=day_exchange,
                    source_timezone="Asia/Seoul", fetched_at=now_ts,
                    source_session="DAY", cycle_key=current_cycle,
                )
                upsert_bars(
                    ticker, 1, partial_1m, source_exchange=day_exchange,
                    source_timezone="Asia/Seoul", fetched_at=now_ts,
                    source_session="DAY", cycle_key=current_cycle,
                )

            snapshot, _errors = self.installed["_fetch_kis_usa_instrument_snapshot"](
                ticker, (day_exchange,), now_ts,
                "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
            )
            self.assertIsInstance(snapshot, dict, ticker)
            self.assertIn("usa_latest_history_fallback", snapshot, ticker)
            if ticker in {"QQQ", "SOXX"}:
                # These two core ETFs already have the previous REGULAR-trend
                # DAY anchor; keep that behavior while applying the shared
                # database fallback to the remaining USA ETF factors.
                self.assertTrue(snapshot["usa_day_anchor_trend"]["ready"], ticker)
                self.assertEqual(
                    snapshot["usa_day_anchor_exchange"], regular_exchange, ticker
                )
            else:
                self.assertIn("usa_latest_history_fallback", snapshot, ticker)
                self.assertEqual(
                    snapshot["usa_latest_history_fallback"]["source_session"],
                    "REGULAR",
                    ticker,
                )
                self.assertEqual(
                    snapshot["usa_latest_history_fallback"]["source_exchange"],
                    regular_exchange,
                    ticker,
                )
                self.assertGreaterEqual(
                    snapshot["usa_latest_history_fallback"]["five_minute_bars"],
                    4,
                    ticker,
                )
                support_trend = snapshot.get("usa_support_trend") or snapshot.get("trend")
                self.assertTrue(support_trend.get("ready"), ticker)
            if ticker == "UUP":
                self.assertEqual(snapshot["source_session"], "REGULAR")
                self.assertAlmostEqual(snapshot["last"], prior_1m[-1]["close"])
            self.assertEqual(snapshot["session"], "DAY", ticker)
            self.assertAlmostEqual(
                snapshot["previous_regular_close"], prior_1m[-1]["close"], places=6
            )
            self.assertEqual(
                snapshot["previous_regular_close_cycle_key"], "2026-12-02", ticker
            )
            self.assertEqual(
                snapshot["previous_regular_close_interval_minutes"], 1, ticker
            )
            self.assertTrue(snapshot["trend_ready"], ticker)
            self.assertEqual(snapshot["source"], "KIS OpenAPI per-symbol SQLite", ticker)
            snapshots[ticker] = snapshot

        result = score_usa_decision(snapshots, now_ts=now_ts)
        self.assertNotEqual(result["status"], "DATA_WAIT")
        self.assertIsNotNone(result["score"])
        self.assertNotIn("VIXY", result["missing"])

    def test_usa_kis_instrument_uses_only_per_symbol_db_rows_for_trend_and_momentum(self):
        source = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        collector_start = source.index("def _fetch_kis_usa_instrument_snapshot(")
        collector_end = source.index("\ndef _fetch_kis_usa_macro_etf_snapshots(", collector_start)
        collector = source[collector_start:collector_end]
        self.assertIn(
            'history_5m = _symbol_market_db_get_bars(',
            collector,
        )
        self.assertIn(
            'minute_bars = _symbol_market_db_get_bars(',
            collector,
        )
        self.assertIn('source="KIS OpenAPI per-symbol SQLite"', collector)
        self.assertIn('"symbol_db_completed_1m_aggregated_5m"', collector)
        self.assertIn("source_exchange_filter = (", collector)
        self.assertIn("source_exchange=source_exchange_filter", collector)
        self.assertIn("analyze_support_sparse_intraday_trend", collector)
        self.assertIn('ticker in {"VIXY", "USO", "IEF", "UUP"}', collector)
        self.assertIn('selected_snapshot["usa_support_trend"]', collector)
        self.assertNotIn('selected_snapshot["trend"] = dict(fallback_trend)', collector)
        self.assertNotIn("_USA_KIS_5M_TREND_CACHE", collector)
        self.assertNotIn("_USA_KIS_1M_BAR_CACHE", collector)


    def test_usa_instrument_checks_all_routes_and_selects_freshest_minute_bars_without_age_gate(self):
        from market_regime_strategy import build_usa_intraday_snapshot_from_bars as _unused
        del _unused

        now_ts = datetime(2026, 12, 2, 12, 30, tzinfo=ZoneInfo("Asia/Seoul")).timestamp()
        api_calls = []

        def fake_api_get(path, tr_id, params, timeout=7):
            exchange = params["EXCD"]
            interval = int(params["NMIN"])
            age = 4300.0 if exchange == "BAY" else 12.0
            stamp = now_ts - age - interval * 60.0
            api_calls.append((exchange, interval, params["PINC"]))
            return {"bars": [{
                "timestamp": stamp,
                "open": 100.0, "high": 101.0,
                "low": 99.0, "close": 100.5, "volume": 10.0,
            }]}

        def fake_build(bars, now_ts=None, bar_interval_minutes=1,
                       source="KIS", trend_history_bars=None):
            interval = int(bar_interval_minutes)
            latest = bars[-1]
            age = max(0.0, float(now_ts) - (
                float(latest["timestamp"]) + interval * 60.0
            ))
            trend = {
                "ready": interval == 5,
                "trend_score": 25.0 if interval == 5 else None,
                "five_minute_bars": 12 if interval == 5 else 0,
                "required_bars": 10,
            }
            return {
                "last": float(latest["close"]),
                "timestamp": float(latest["timestamp"]),
                "age_sec": age,
                "completed_bars": len(bars),
                "trend": trend,
                "trend_score": trend["trend_score"],
                "source": "KIS OpenAPI",
                "source_frequency": f"{interval}m",
            }

        namespace = {
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
            "threading": threading,
            "usa_session_from_kst": lambda _value: "DAY",
            "LIVE_CONFIG": {},
            "USA_MARKET_REGIME_HISTORY": {
                "version": 1, "trade_date": "", "bars": {}, "last_save_ts": 0.0,
            },
            "USA_MARKET_REGIME_HISTORY_LOCK": threading.RLock(),
            "SYMBOL_MARKET_DB_DIR": os.path.join(self.db_tempdir.name, "collector"),
            "_safe_float": lambda value, default=None: (
                float(value) if value is not None else default
            ),
            "_kis_market_regime_api_get": fake_api_get,
            "_kis_market_regime_parse_bars": lambda payload, **kwargs: payload["bars"],
            "_usa_market_regime_history_merge": lambda symbol, bars, now_ts: list(bars),
        }
        installed = install_market_data_runtime(namespace)
        namespace.update(installed)
        # The installer deliberately rebinds production adapters into the shared
        # namespace; replace those bindings after installation for this isolated test.
        namespace["_safe_float"] = lambda value, default=None: (
            float(value) if value is not None else default
        )
        namespace["_kis_market_regime_api_get"] = fake_api_get
        namespace["_kis_market_regime_parse_bars"] = (
            lambda payload, **kwargs: payload["bars"]
        )
        namespace["_usa_market_regime_history_merge"] = (
            lambda symbol, bars, now_ts: list(bars)
        )

        with patch("market_regime_strategy.build_usa_intraday_snapshot_from_bars",
                   side_effect=fake_build):
            snapshot, errors = installed["_fetch_kis_usa_instrument_snapshot"](
                "UUP", ("BAY", "BAA"), now_ts,
                "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
            )

        self.assertEqual(errors, [])
        self.assertEqual(
            api_calls,
            [("BAY", 5, "0"), ("BAY", 1, "0"), ("BAA", 5, "0"), ("BAA", 1, "0")],
        )
        self.assertEqual(snapshot["source_exchange"], "BAA")
        self.assertEqual(snapshot["age_sec"], 12.0)
        self.assertEqual(
            [row["exchange"] for row in snapshot["exchange_diagnostics"]],
            ["BAY", "BAA"],
        )
        # Route diagnostics describe fetch/trend readiness; age is not a
        # scoring gate. The selected snapshot still reports its quote age.
        self.assertEqual(
            [row["completed_bars"] for row in snapshot["exchange_diagnostics"]],
            [1, 1],
        )
        self.assertEqual(
            [row["minute_pinc"] for row in snapshot["exchange_diagnostics"]],
            ["0", "0"],
        )
        self.assertEqual(
            [row["status"] for row in snapshot["exchange_diagnostics"]],
            ["READY", "READY"],
        )
        self.assertTrue(all(
            row["trend_pinc"] == "0"
            and row["requested_intervals"] == ["5m", "1m"]
            for row in snapshot["exchange_diagnostics"]
        ))
        self.assertEqual(snapshot["symbol_db"]["one_minute_rows"], 2)
        self.assertEqual(snapshot["symbol_db"]["five_minute_rows"], 2)
        db_bars = installed["_symbol_market_db_get_bars"](
            "UUP", 1, now_ts=now_ts, cycle_key=snapshot["symbol_db"]["cycle_key"]
        )
        self.assertEqual(len(db_bars), 2)
        self.assertEqual(
            {row["_source_exchange"] for row in db_bars}, {"BAY", "BAA"}
        )

    def test_usa_support_trend_freshness_uses_valid_response_when_5m_bar_is_still_forming(self):
        from market_regime_strategy import usa_market_cycle_key

        now_ts = datetime(
            2026, 12, 2, 12, 14, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        cycle_key = usa_market_cycle_key(now_ts)
        namespace = {
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
            "threading": threading,
            "usa_session_from_kst": lambda _value: "DAY",
            "LIVE_CONFIG": {},
            "SYMBOL_MARKET_DB_DIR": os.path.join(
                self.db_tempdir.name, "forming-five-minute-bar"
            ),
            "_safe_float": lambda value, default=None: (
                float(value) if value is not None else default
            ),
        }
        installed = install_market_data_runtime(namespace)
        namespace.update(installed)

        # Existing completed trend bars were received 37m41s ago.
        last_completed_stamp = now_ts - 2261.0 - 300.0
        history = [
            {
                "timestamp": last_completed_stamp - (11 - index) * 300.0,
                "open": 100.0 + index,
                "high": 101.0 + index,
                "low": 99.0 + index,
                "close": 100.5 + index,
                "volume": 100.0,
            }
            for index in range(12)
        ]
        inserted = installed["_symbol_market_db_upsert_bars"](
            "USO",
            5,
            history,
            source_exchange="BAA",
            source_session="DAY",
            cycle_key=cycle_key,
            fetched_at=now_ts - 2261.0,
        )
        self.assertEqual(inserted, 12)

        api_calls = []

        def fake_api_get(_path, _tr_id, params, timeout=7):
            interval = int(params["NMIN"])
            api_calls.append((params["EXCD"], interval))
            # The latest 5m candle is still forming, so it is parsed but
            # intentionally not inserted into the completed-candle database.
            stamp = now_ts - 120.0 if interval == 5 else now_ts - 65.0
            bar = {
                "timestamp": stamp,
                "open": 112.0,
                "high": 113.0,
                "low": 111.0,
                "close": 112.5,
                "volume": 25.0,
            }
            return {"output2": [{"close": "112.5"}], "bars": [bar]}

        def fake_build(
            bars, now_ts=None, bar_interval_minutes=1,
            source="KIS", trend_history_bars=None,
        ):
            interval = int(bar_interval_minutes)
            latest = bars[-1]
            trend = {
                "ready": False,
                "trend_score": None,
                "five_minute_bars": len(bars),
                "required_bars": 10,
            }
            return {
                "last": float(latest["close"]),
                "timestamp": float(latest["timestamp"]),
                "age_sec": max(
                    0.0,
                    float(now_ts) - (
                        float(latest["timestamp"]) + interval * 60.0
                    ),
                ),
                "completed_bars": len(bars),
                "trend": trend,
                "trend_score": None,
                "source": "KIS OpenAPI",
                "source_frequency": f"{interval}m",
            }

        namespace["_kis_market_regime_api_get"] = fake_api_get
        namespace["_kis_market_regime_parse_bars"] = (
            lambda payload, **_kwargs: payload["bars"]
        )

        def fake_sparse_trend(bars, interval_minutes=5, **_kwargs):
            return {
                "ready": True,
                "trend_score": 20.0,
                "five_minute_bars": len(bars),
                "required_bars": 4,
                "time_span_minutes": 55.0,
                "last_bar_timestamp": bars[-1]["timestamp"],
                "basis": "SUPPORT_SPARSE_5M_REGRESSION",
            }

        with (
            patch(
                "market_regime_strategy.build_usa_intraday_snapshot_from_bars",
                side_effect=fake_build,
            ),
            patch(
                "forecast_engine.analyze_support_sparse_intraday_trend",
                side_effect=fake_sparse_trend,
            ),
        ):
            snapshot, errors = installed["_fetch_kis_usa_instrument_snapshot"](
                "USO",
                ("BAA",),
                now_ts,
                "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
            )

        self.assertEqual(errors, [])
        self.assertEqual(api_calls, [("BAA", 5), ("BAA", 1)])
        self.assertIsInstance(snapshot.get("usa_support_trend"), dict)
        self.assertTrue(snapshot["usa_support_trend"]["ready"])
        self.assertEqual(
            snapshot["trend_age_basis"],
            "successful_5m_route_response_received_at",
        )
        self.assertEqual(snapshot["trend_age_sec"], 0.0)
        self.assertEqual(
            snapshot["usa_support_trend_age_basis"],
            "successful_5m_route_response_received_at",
        )
        self.assertEqual(snapshot["usa_support_trend_age_sec"], 0.0)

        fetch_state = installed["_symbol_market_db_get_fetch_state"](
            "USO", 5, "BAA", "DAY", cycle_key
        )
        self.assertTrue(fetch_state["success"])
        self.assertEqual(fetch_state["attempted_at"], now_ts)
        self.assertEqual(fetch_state["parsed_rows"], 1)

    def test_kis_market_data_request_retries_once_after_timeout(self):
        calls = []
        delays = []

        class ReadTimeout(Exception):
            pass

        expected_response = object()

        def fake_request(method, url, **kwargs):
            calls.append((method, url, dict(kwargs)))
            if len(calls) == 1:
                raise ReadTimeout("Read timed out (read timeout=8)")
            return expected_response

        self.namespace.update({
            "kis_request": fake_request,
            "log_to_file": lambda _message: None,
            "time": SimpleNamespace(sleep=lambda delay: delays.append(delay)),
        })
        response = self.installed["_kis_market_data_request_with_timeout_retry"](
            "GET", "https://kis.invalid/minute", timeout=8, attempts=2,
        )
        self.assertIs(response, expected_response)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][2]["timeout"], 8)
        self.assertEqual(delays, [0.35])

    def test_kis_market_data_request_does_not_retry_non_timeout_errors(self):
        calls = []

        def fake_request(method, url, **kwargs):
            calls.append((method, url))
            raise RuntimeError("KIS HTTP 403 permission denied")

        self.namespace.update({
            "kis_request": fake_request,
            "log_to_file": lambda _message: None,
            "time": SimpleNamespace(sleep=lambda _delay: self.fail("unexpected retry")),
        })
        with self.assertRaisesRegex(RuntimeError, "403"):
            self.installed["_kis_market_data_request_with_timeout_retry"](
                "GET", "https://kis.invalid/minute", timeout=8, attempts=2,
            )
        self.assertEqual(len(calls), 1)

    def test_kis_market_regime_api_refreshes_expired_access_token_once(self):
        class FakeResponse:
            def __init__(self, payload, status_code):
                self._payload = payload
                self.status_code = status_code
                self.text = json.dumps(payload)
                self.headers = {}

            def json(self):
                return dict(self._payload)

        expired = FakeResponse({
            "rt_cd": "1", "msg_cd": "EGW00123",
            "msg1": "기간이 만료된 token 입니다.",
        }, 500)
        success = FakeResponse({
            "rt_cd": "0", "msg_cd": "MCA00000",
            "msg1": "정상처리 되었습니다.", "output2": [],
        }, 200)
        request_calls = []
        refresh_calls = []
        logs = []

        def fake_request(method, url, **kwargs):
            captured_kwargs = dict(kwargs)
            captured_kwargs["headers"] = dict(kwargs.get("headers") or {})
            request_calls.append((method, url, captured_kwargs))
            return expired if len(request_calls) == 1 else success

        def fake_refresh(force=False, rejected_token=None):
            refresh_calls.append((force, rejected_token))
            return "fresh-token"

        self.namespace.update({
            "ast": ast,
            "json": json,
            "re": re,
            "CONFIG": {"URL_BASE": "https://openapi.koreainvestment.com:9443"},
            "build_headers": lambda _tr_id: {
                "authorization": "Bearer expired-token",
                "tr_id": "HHDFS76950200",
            },
            "get_access_token": fake_refresh,
            "kis_request": fake_request,
            "log_to_file": logs.append,
        })

        payload = self.installed["_kis_market_regime_api_get"](
            "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
            "HHDFS76950200",
            {"EXCD": "NAS", "SYMB": "QQQ"},
        )

        self.assertEqual(payload["rt_cd"], "0")
        self.assertEqual(len(request_calls), 2)
        self.assertEqual(refresh_calls, [(True, "expired-token")])
        self.assertEqual(
            request_calls[0][2]["headers"]["authorization"],
            "Bearer expired-token",
        )
        self.assertEqual(
            request_calls[1][2]["headers"]["authorization"],
            "Bearer fresh-token",
        )
        self.assertTrue(any("EGW00123 확인" in item for item in logs))

    def test_kis_market_regime_api_does_not_refresh_non_expiry_errors(self):
        class FakeResponse:
            status_code = 500
            headers = {}
            text = '{"rt_cd":"1","msg_cd":"EGW00121","msg1":"유효하지 않은 token"}'

            def json(self):
                return {
                    "rt_cd": "1",
                    "msg_cd": "EGW00121",
                    "msg1": "유효하지 않은 token",
                }

        calls = []
        self.namespace.update({
            "ast": ast,
            "json": json,
            "re": re,
            "CONFIG": {"URL_BASE": "https://openapi.koreainvestment.com:9443"},
            "build_headers": lambda _tr_id: {
                "authorization": "Bearer existing-token",
            },
            "get_access_token": lambda **_kwargs: self.fail(
                "non-expiry errors must not force a token refresh"
            ),
            "kis_request": lambda *args, **kwargs: (calls.append(args) or FakeResponse()),
            "log_to_file": lambda _message: None,
        })

        with self.assertRaisesRegex(RuntimeError, "EGW00121"):
            self.installed["_kis_market_regime_api_get"](
                "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
                "HHDFS76950200",
                {"EXCD": "NAS", "SYMB": "QQQ"},
            )
        self.assertEqual(len(calls), 1)

    def test_kis_market_regime_api_does_not_retry_when_token_refresh_fails(self):
        class FakeResponse:
            status_code = 500
            headers = {}
            text = '{"rt_cd":"1","msg_cd":"EGW00123","msg1":"기간이 만료된 token 입니다."}'

            def json(self):
                return {
                    "rt_cd": "1",
                    "msg_cd": "EGW00123",
                    "msg1": "기간이 만료된 token 입니다.",
                }

        calls = []
        refresh_calls = []
        self.namespace.update({
            "ast": ast,
            "json": json,
            "re": re,
            "CONFIG": {"URL_BASE": "https://openapi.koreainvestment.com:9443"},
            "build_headers": lambda _tr_id: {
                "authorization": "Bearer expired-token",
            },
            "get_access_token": lambda **kwargs: (
                refresh_calls.append(kwargs) or None
            ),
            "kis_request": lambda *args, **kwargs: (calls.append(args) or FakeResponse()),
            "log_to_file": lambda _message: None,
        })

        with self.assertRaisesRegex(RuntimeError, "EGW00123"):
            self.installed["_kis_market_regime_api_get"](
                "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
                "HHDFS76950200",
                {"EXCD": "NAS", "SYMB": "QQQ"},
            )
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            refresh_calls,
            [{"force": True, "rejected_token": "expired-token"}],
        )

    def test_kis_header_failure_reports_token_retry_cooldown_and_last_error(self):
        self.namespace.update({
            "datetime": datetime,
            "timezone": timezone,
            "ZoneInfo": ZoneInfo,
            "CONFIG": {
                "URL_BASE": "https://openapi.koreainvestment.com:9443",
                "APP_KEY": "configured",
                "APP_SECRET": "configured",
            },
            "build_headers": lambda _tr_id: None,
            "KIS_TOKEN_RETRY_AFTER": time.time() + 45.0,
            "KIS_TOKEN_LAST_ERROR": "HTTP 403 EGW00123 token issuance temporarily denied",
        })
        with self.assertRaisesRegex(
            RuntimeError,
            r"AccessToken 재발급 대기 .*직전 발급 결과: HTTP 403",
        ):
            self.installed["_kis_market_regime_api_get"](
                "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
                "HHDFS76950200",
                {},
            )

    def test_kis_header_failure_names_missing_local_auth_settings(self):
        self.namespace.update({
            "CONFIG": {
                "URL_BASE": "https://openapi.koreainvestment.com:9443",
                "APP_KEY": "",
                "APP_SECRET": "configured",
            },
            "build_headers": lambda _tr_id: None,
            "KIS_TOKEN_RETRY_AFTER": 0.0,
            "KIS_TOKEN_LAST_ERROR": "CONFIG_MISSING:APP_KEY",
        })
        with self.assertRaisesRegex(RuntimeError, r"인증 설정 누락: APP_KEY"):
            self.installed["_kis_market_regime_api_get"](
                "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
                "HHDFS76950200",
                {},
            )

    def test_kis_market_data_api_preserves_official_continuation_header(self):
        class FakeResponse:
            headers = {"tr_cont": "M"}
            status_code = 200
            text = '{"rt_cd":"0","msg_cd":"MCA00000","msg1":"정상처리 되었습니다.","output2":[]}'

            def json(self):
                return {
                    "rt_cd": "0",
                    "msg_cd": "MCA00000",
                    "msg1": "정상처리 되었습니다.",
                    "output2": [],
                }

        request_headers = {}

        def fake_request(_method, _url, **kwargs):
            request_headers.update(kwargs.get("headers") or {})
            return FakeResponse()

        self.namespace.update({
            "CONFIG": {"URL_BASE": "https://openapi.koreainvestment.com:9443"},
            "build_headers": lambda _tr_id: {"authorization": "Bearer test"},
            "kis_request": fake_request,
        })
        payload = self.installed["_kis_market_regime_api_get"](
            "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
            "HHDFS76950200",
            {"EXCD": "NAS", "SYMB": "QQQ"},
            tr_cont="N",
        )
        self.assertEqual(payload["_kis_tr_cont"], "M")
        self.assertEqual(request_headers["tr_cont"], "N")

    def test_kis_nonstandard_permission_error_body_is_parsed(self):
        class FakeResponse:
            text = '{rt_cd:""1"",""msg1"":""CME SUB거래소 신청 계좌가 아닙니다."",""msg_cd"":""EGW00550""}'
            headers = {"Content-Type": "application/json"}
            status_code = 500

            def json(self):
                raise ValueError("Expecting property name enclosed in double quotes")

        self.namespace.update({
            "ast": ast,
            "json": json,
            "re": re,
            "CONFIG": {"URL_BASE": "https://openapi.koreainvestment.com:9443"},
            "build_headers": lambda tr_id: {"authorization": "Bearer test"},
            "kis_request": lambda *args, **kwargs: FakeResponse(),
        })

        with self.assertRaisesRegex(
            RuntimeError,
            r"EGW00550: CME SUB거래소 신청 계좌가 아닙니다\.",
        ):
            self.installed["_kis_market_regime_api_get"](
                "/uapi/overseas-futureoption/v1/quotations/inquire-time-futurechartprice",
                "HHDFC55020400",
                {},
            )


    def test_after_session_uses_standard_and_daytime_routes_for_all_etfs(self):
        routes = self.installed["_usa_kis_exchange_routes_for_symbol"]
        expected = {
            "QQQ": ("NAS", "BAQ"),
            "SOXX": ("NAS", "BAQ"),
            "IEF": ("NAS", "BAQ"),
            "VIXY": ("AMS", "NAS", "BAA"),
            "USO": ("AMS", "BAA"),
            "UUP": ("AMS", "BAA"),
            "SOXL": ("AMS", "BAA"),
            "SOXS": ("AMS", "BAA"),
        }
        for ticker, expected_routes in expected.items():
            self.assertEqual(routes(ticker, "AFTER"), expected_routes, ticker)

    def test_refresh_usa_symbol_market_db_collects_soxl_separately_for_vertex(self):
        now_ts = datetime(
            2026, 12, 10, 23, 10, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        six_factor_rows = {
            ticker: {"symbol": ticker, "last": 100.0}
            for ticker in ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
        }
        calls = []

        self.namespace.update({
            "_fetch_kis_usa_simple_snapshot": lambda now_ts=None: {
                **six_factor_rows, "errors": {}, "source": "test",
            },
            "_usa_kis_exchange_routes_for_symbol": (
                lambda symbol, session, now_ts=None: (
                    calls.append(("route", symbol, session)) or ("AMS",)
                ) if symbol == "SOXL" else ()
            ),
            "_fetch_kis_usa_instrument_snapshot": (
                lambda symbol, exchanges, timestamp, stock_path: (
                    calls.append(("fetch", symbol, tuple(exchanges))) or
                    ({"symbol": symbol, "last": 42.5}, [])
                )
            ),
        })

        result = self.installed["_refresh_usa_symbol_market_db"](
            now_ts=now_ts
        )

        self.assertEqual(
            calls,
            [("route", "SOXL", "REGULAR"), ("fetch", "SOXL", ("AMS",))],
        )
        self.assertNotIn("SOXL", result)
        soxl_row = self.installed["_symbol_market_db_get_snapshot"](
            "SOXL", now_ts=now_ts
        )
        self.assertEqual(soxl_row["last"], 42.5)
        self.assertEqual(soxl_row["symbol_db"]["fetch_status"], "READY")


    def test_shared_usa_snapshot_gates_kis_fetch_by_live_session(self):
        now_ts = datetime(
            2026, 12, 14, 9, 20, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        cache_calls = []
        db_reads = []
        refresh_calls = []
        pause_logs = []

        def fake_cached_snapshot(
            mode, snapshot_key, fetched_at_key, ttl_sec, fetcher,
            force=False, allow_fetch=True, now_ts=None,
        ):
            cache_calls.append({
                "mode": mode,
                "force": force,
                "allow_fetch": allow_fetch,
                "now_ts": now_ts,
            })
            return {"cached": True}

        def fake_db_reader(now_ts=None):
            db_reads.append(now_ts)
            return {"source": "existing SQLite DB", "read_at": now_ts}

        self.namespace.update({
            "_market_data_cached_snapshot": fake_cached_snapshot,
            "_market_regime_read_usa_symbol_db_snapshot": fake_db_reader,
            "_refresh_usa_symbol_market_db": (
                lambda now_ts=None: refresh_calls.append(now_ts)
            ),
            "log_event_keepalive": (
                lambda key, message, interval_sec=60: pause_logs.append(
                    (key, message, interval_sec)
                )
            ),
        })

        for session, expected_fetch in (
            ("CLOSED", False),
            ("GAP", False),
            ("REGULAR", True),
            ("DAY", True),
            ("PREMARKET", True),
            ("AFTER", True),
        ):
            with self.subTest(session=session):
                self.namespace["usa_session_from_kst"] = (
                    lambda _now, value=session: value
                )
                cache_calls.clear()
                db_reads.clear()
                pause_logs.clear()

                result = self.installed[
                    "_market_regime_fetch_shared_usa_snapshot"
                ](
                    force=True,
                    allow_fetch=True,
                    now_ts=now_ts,
                )

                self.assertEqual(len(cache_calls), 1)
                self.assertEqual(
                    cache_calls[0]["allow_fetch"],
                    expected_fetch,
                )
                self.assertEqual(db_reads, [now_ts])
                self.assertEqual(result["source"], "existing SQLite DB")
                if expected_fetch:
                    self.assertEqual(pause_logs, [])
                else:
                    self.assertEqual(len(pause_logs), 1)
                    self.assertIn(session, pause_logs[0][0])

        self.assertEqual(refresh_calls, [])

    def test_shared_usa_snapshot_unknown_session_fails_closed(self):
        now_ts = datetime(
            2026, 12, 14, 9, 20, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        cache_calls = []
        self.namespace.update({
            "usa_session_from_kst": lambda _now: "UNRECOGNIZED",
            "_market_data_cached_snapshot": (
                lambda *args, **kwargs: cache_calls.append(
                    kwargs.get("allow_fetch")
                )
            ),
            "_market_regime_read_usa_symbol_db_snapshot": (
                lambda now_ts=None: {"source": "existing SQLite DB"}
            ),
        })

        result = self.installed[
            "_market_regime_fetch_shared_usa_snapshot"
        ](
            force=True,
            allow_fetch=True,
            now_ts=now_ts,
        )

        self.assertEqual(cache_calls, [False])
        self.assertEqual(result["source"], "existing SQLite DB")


if __name__ == "__main__":
    unittest.main()
