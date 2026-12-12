"""Regression tests for KOR/USA Vertex V3 KIS market-data collection."""
import ast
import json
import re
import time
import threading
import tempfile
import os
import importlib.util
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
    "_market_data_cached_snapshot", "_symbol_market_db_number",
    "_symbol_market_db_connection", "_symbol_market_db_upsert_snapshot",
    "_symbol_market_db_upsert_bars", "_symbol_market_db_get_bars",
    "_symbol_market_db_latest_cycle_key", "_symbol_market_db_get_fetch_state",
    "_symbol_market_db_should_fetch", "_symbol_market_db_record_fetch",
    "_symbol_market_db_get_snapshot", "_symbol_market_db_get_snapshots",
    "_refresh_usa_symbol_market_db", "_refresh_kor_symbol_market_db",
    "_market_regime_fetch_kor_snapshot", "_market_regime_fetch_shared_usa_snapshot",
    "_market_regime_read_usa_symbol_db_snapshot", "_kis_market_regime_pick",
    "_kis_market_regime_float", "_kis_market_regime_parse_bars",
    "_kis_market_regime_api_get", "_kis_market_data_request_with_timeout_retry",
    "_usa_kis_pinc_for_session", "_usa_kis_exchange_routes_for_symbol",
    "_fetch_kis_usa_instrument_snapshot", "_market_regime_fetch_usa_snapshot",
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
            "log_event_keepalive": lambda *args, **kwargs: None,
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

    def test_kor_collector_fetches_and_stores_only_completed_same_day_krx_bars(self):
        collector = self.installed["_refresh_kor_symbol_market_db"]
        now = datetime(2026, 12, 11, 10, 45, 15, tzinfo=ZoneInfo("Asia/Seoul"))
        now_ts = now.timestamp()
        completed_stamp = datetime(
            2026, 12, 11, 10, 44, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        forming_stamp = datetime(
            2026, 12, 11, 10, 45, tzinfo=ZoneInfo("Asia/Seoul")
        ).timestamp()
        api = unittest.mock.Mock(return_value={
            "rt_cd": "0", "msg_cd": "MCA00000", "msg1": "정상처리",
            "output1": {}, "output2": [{"stck_bsop_date": "20261211"}],
        })
        parsed = [
            {"timestamp": completed_stamp, "open": 35000, "high": 35020,
             "low": 34980, "close": 35010, "volume": 1000,
             "_raw_local_date": "20261211", "_raw_local_time": "104400"},
            {"timestamp": forming_stamp, "open": 35010, "high": 35030,
             "low": 35000, "close": 35020, "volume": 500,
             "_raw_local_date": "20261211", "_raw_local_time": "104500"},
        ]
        parser = unittest.mock.Mock(return_value=parsed)
        self.namespace["_kis_market_regime_api_get"] = api
        self.namespace["_kis_market_regime_parse_bars"] = parser

        result = collector(now_ts=now_ts)
        api.assert_called_once()
        args = api.call_args.args
        self.assertEqual(args[0], "/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice")
        self.assertEqual(args[1], "FHKST03010200")
        self.assertEqual(args[2]["FID_COND_MRKT_DIV_CODE"], "J")
        self.assertEqual(args[2]["FID_INPUT_ISCD"], "069500")
        self.assertEqual(args[2]["FID_INPUT_HOUR_1"], "104515")
        self.assertEqual(parser.call_args.kwargs["source_timezone"], "Asia/Seoul")
        self.assertIn("069500", result)
        self.assertEqual(result["069500"]["last"], 35010.0)
        bars = self.namespace["_symbol_market_db_get_bars"](
            "069500", 1, max_bars=10, now_ts=now_ts,
            cycle_key="20261211", source_exchange="KRX",
            source_session="REGULAR",
        )
        self.assertEqual([row["timestamp"] for row in bars], [completed_stamp])

    def test_kor_minute_chart_vts_guard_does_not_reject_domestic_krx_endpoint(self):
        source = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        self.assertIn(
            'if is_mock and "/overseas-price/" in path_text and path_text.endswith("/inquire-time-itemchartprice"):',
            source,
        )
        self.assertIn('"/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice"', source)

    def test_shared_state_has_market_specific_slots_and_locks(self):
        state = self.namespace["MARKET_DATA_RUNTIME"]
        locks = self.namespace["MARKET_DATA_FETCH_LOCKS"]
        self.assertEqual(set(state), {"KOR", "USA"})
        self.assertEqual(set(state["KOR"]), {"snapshot", "fetched_at"})
        self.assertEqual(set(state["USA"]), {"snapshot", "fetched_at"})
        self.assertIsNot(locks["KOR"], locks["USA"])
        self.assertNotIn("KOR_DECISION_FETCH_LOCK", self.namespace)
        self.assertEqual(set(locks), {"KOR", "USA"})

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

    def test_soxl_feed_diagnostics_capture_completed_one_minute_and_vertex_counts(self):
        runtime = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        regime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("[SOXL KIS FEED]", runtime)
        self.assertIn("one_minute_fetch", runtime)
        self.assertIn("latest_completed_1m_timestamp", runtime)
        self.assertIn("soxl_completed_1m_count", regime)
        self.assertIn("[USA VERTEX V3]", regime)
        self.assertNotIn("five_minute_fetch", runtime)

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

    def test_usa_kis_pinc_uses_current_day_only_for_live_sessions(self):
        pinc = self.installed["_usa_kis_pinc_for_session"]
        for session in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
            with self.subTest(session=session):
                self.assertEqual(pinc(session), "0")
        for session in ("GAP", "CLOSED", "", None):
            with self.subTest(session=session):
                self.assertEqual(pinc(session), "1")












    def test_v3_collector_uses_only_soxl_while_manual_quote_routes_remain_available(self):
        routes = self.installed["_usa_kis_exchange_routes_for_symbol"]
        self.assertIn("BAA", routes("SOXL", "DAY"))
        self.assertIn("AMS", routes("SOXL", "REGULAR"))
        self.assertIn("BAA", routes("SOXS", "DAY"))
        self.assertIn("AMS", routes("SOXS", "AFTER"))
        # Other symbols may remain routable for manual order/account quotations;
        # V3's actual data refresh above asserts that only SOXL is requested.
        self.assertIn("NAS", routes("SOXX", "REGULAR"))



    @unittest.skipUnless(importlib.util.find_spec("pandas"), "requires pandas")


    def test_pure_kis_row_helpers(self):
        pick = self.installed["_kis_market_regime_pick"]
        to_float = self.installed["_kis_market_regime_float"]
        self.assertEqual(pick({"SYMB": "SOXX"}, ["symb"]), "SOXX")
        self.assertEqual(to_float({"close": "1,234.50"}, ["close"]), 1234.5)
        self.assertIsNone(to_float({"close": "N/A"}, ["close"]))

















    def test_usa_kis_instrument_is_a_raw_one_minute_data_adapter_only(self):
        source = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        collector_start = source.index("def _fetch_kis_usa_instrument_snapshot(")
        collector_end = source.find("\ndef ", collector_start + 1)
        collector = source[collector_start:collector_end]
        self.assertIn("for interval_minutes in (1,):", collector)
        self.assertIn('source="KIS OpenAPI per-symbol SQLite"', collector)
        self.assertNotIn("score_usa_decision", collector)
        self.assertNotIn("analyze_completed_trend", collector)
        self.assertNotIn("analyze_support_sparse_intraday_trend", collector)
        self.assertNotIn("history_5m", collector)
        self.assertIn('"trend": {}', collector)
        self.assertIn('"trend_score": None', collector)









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


    def test_soxl_after_session_uses_standard_and_daytime_routes(self):
        routes = self.installed["_usa_kis_exchange_routes_for_symbol"]

        self.assertEqual(
            routes("SOXL", "AFTER"),
            ("AMS", "BAA"),
        )
        self.assertEqual(
            routes("SOXS", "AFTER"),
            ("AMS", "BAA"),
        )
        # The additional feed is deliberately limited to leveraged
        # semiconductor trading symbols; other listings keep their route.
        self.assertEqual(
            routes("QQQ", "AFTER"),
            ("NAS",),
        )

    def test_refresh_usa_symbol_market_db_collects_soxl_separately_for_vertex(self):
        now_ts = datetime(2026, 12, 10, 23, 10, tzinfo=ZoneInfo("Asia/Seoul")).timestamp()
        calls = []
        self.namespace.update({
            "_usa_kis_exchange_routes_for_symbol": lambda symbol, session, now_ts=None: (
                calls.append(("route", symbol, session)) or (("AMS",) if symbol == "SOXL" else ())
            ),
            "_fetch_kis_usa_instrument_snapshot": lambda symbol, exchanges, timestamp, stock_path: (
                calls.append(("fetch", symbol, tuple(exchanges))) or
                ({"symbol": symbol, "last": 42.5, "session": "REGULAR"}, [])
            ),
        })
        result = self.installed["_refresh_usa_symbol_market_db"](now_ts=now_ts)
        self.assertEqual(calls, [("route", "SOXL", "REGULAR"), ("fetch", "SOXL", ("AMS",))])
        self.assertIn("SOXL", result)
        self.assertEqual(result["SOXL"]["last"], 42.5)
        self.assertNotIn("QQQ", result)
        self.assertNotIn("SOXX", result)
        self.assertNotIn("VIXY", result)



if __name__ == "__main__":
    unittest.main()
