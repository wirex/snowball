import io
import unittest
import zipfile
from unittest.mock import patch

from market_regime_strategy import fetch_simple_us_market_snapshot

from kis_usa_futures import (
    KIS_FUTURE_CHART_PATH,
    KIS_FUTURE_CHART_TR_ID,
    fetch_kis_usa_futures_snapshots,
    parse_kis_future_master,
)


def _master_row(
    contract,
    product,
    *,
    exchange="CME",
    most_active="0",
    nearest_month="0",
):
    prefix = (
        str(contract).ljust(32)
        + "000"
        + (" " * 47)
        + (str(product) + " futures").ljust(25)
    )
    suffix = (
        str(exchange).ljust(10)
        + str(product).ljust(10)
        + "001"
        + "00000"
        + "00000"
        + ("0" * 14)
        + ("0" * 14)
        + ("0" * 10)
        + ("0" * 4)
        + ("0" * 10)
        + str(most_active)
        + str(nearest_month)
        + "0"
        + "N"
        + "   "
    )
    row = prefix + suffix
    if len(row) != 199:
        raise AssertionError(f"Invalid synthetic KIS master row length: {len(row)}")
    return row


def _master_zip(*rows):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("ffcode.mst", "\n".join(rows).encode("cp949"))
    return buffer.getvalue()


class KISUSAFuturesTests(unittest.TestCase):
    def test_master_selects_most_active_contract_without_hardcoded_expiry(self):
        payload = _master_zip(
            _master_row("NQH27", "NQ", nearest_month="1"),
            _master_row("NQZ26", "NQ", most_active="1"),
            _master_row("CLG27", "CL", nearest_month="1"),
            _master_row("CLF27", "CL", most_active="1"),
        )

        contracts = parse_kis_future_master(payload)

        self.assertEqual(contracts["NQ"]["contract"], "NQZ26")
        self.assertEqual(contracts["NQ"]["exchange"], "CME")
        self.assertEqual(contracts["CL"]["contract"], "CLF27")
        self.assertEqual(contracts["CL"]["exchange"], "CME")

    def test_kis_futures_snapshot_uses_official_chart_endpoint_and_contracts(self):
        payload = _master_zip(
            _master_row("NQZ26", "NQ", most_active="1"),
            _master_row("CLF27", "CL", most_active="1"),
        )
        api_calls = []

        def api_get(path, tr_id, params, timeout=7):
            api_calls.append((path, tr_id, dict(params), timeout))
            return {"rt_cd": "0", "output2": []}

        bars = [
            {
                "timestamp": 1_798_000_000.0 + (index * 300),
                "open": 100.0 + index,
                "high": 101.0 + index,
                "low": 99.0 + index,
                "close": 100.5 + index,
                "volume": 10,
            }
            for index in range(55)
        ]

        def parse_bars(_payload, **kwargs):
            self.assertEqual(kwargs["is_index"], False)
            self.assertEqual(kwargs["source_timezone"], "AUTO")
            self.assertGreater(kwargs["now_ts"], 0)
            return bars

        def history_merge(symbol, incoming, now_ts):
            self.assertTrue(symbol.startswith("USA_"))
            self.assertEqual(len(incoming), 55)
            self.assertGreater(now_ts, 0)
            return incoming

        def snapshot_builder(incoming, **kwargs):
            self.assertEqual(len(incoming), 55)
            self.assertEqual(kwargs["bar_interval_minutes"], 5)
            return {
                "trend_score": 45.0,
                "trend": {"ready": True, "five_minute_bars": 55},
                "age_sec": 30.0,
            }

        result = fetch_kis_usa_futures_snapshots(
            now_ts=1_798_100_000.0,
            api_get=api_get,
            parse_bars=parse_bars,
            history_merge=history_merge,
            snapshot_builder=snapshot_builder,
            master_zip_bytes=payload,
        )

        self.assertEqual(result["NQ"]["contract_symbol"], "NQZ26")
        self.assertEqual(result["OIL"]["contract_symbol"], "CLF27")
        self.assertEqual(result["NQ"]["source"], "KIS OpenAPI (CME Futures)")
        self.assertEqual(result["OIL"]["source_frequency"], "5m")
        self.assertEqual(len(api_calls), 2)
        self.assertTrue(all(call[0] == KIS_FUTURE_CHART_PATH for call in api_calls))
        self.assertTrue(all(call[1] == KIS_FUTURE_CHART_TR_ID for call in api_calls))
        self.assertEqual({call[2]["SRS_CD"] for call in api_calls}, {"NQZ26", "CLF27"})
        self.assertTrue(all(call[2]["QRY_GAP"] == "5" for call in api_calls))
        self.assertEqual(result["errors"], {})


    def test_live_collector_can_request_nq_only_without_calling_cl_futures(self):
        payload = _master_zip(
            _master_row("NQZ26", "NQ", most_active="1"),
            _master_row("CLF27", "CL", most_active="1"),
        )
        api_calls = []
        bars = [{
            "timestamp": 1_798_000_000.0 + index * 300,
            "open": 100.0 + index, "high": 101.0 + index,
            "low": 99.0 + index, "close": 100.5 + index, "volume": 10,
        } for index in range(55)]
        result = fetch_kis_usa_futures_snapshots(
            now_ts=1_798_100_000.0,
            api_get=lambda path, tr_id, params, **kwargs: (
                api_calls.append((path, tr_id, dict(params))) or {"rt_cd": "0"}
            ),
            parse_bars=lambda *args, **kwargs: bars,
            history_merge=lambda symbol, incoming, now_ts: incoming,
            snapshot_builder=lambda incoming, **kwargs: {
                "trend_score": 42.0,
                "trend": {"ready": True, "trend_score": 42.0,
                          "five_minute_bars": 55, "required_bars": 10},
                "age_sec": 15.0,
            },
            master_zip_bytes=payload,
            products=("NQ",),
        )
        self.assertIsNotNone(result["NQ"])
        self.assertIsNone(result["OIL"])
        self.assertEqual(len(api_calls), 1)
        self.assertEqual(api_calls[0][2]["SRS_CD"], "NQZ26")

    def test_decision_snapshot_prefers_healthy_kis_inputs_without_external_calls(self):
        now_ts = 1_798_100_000.0

        def kis_snapshot(symbol):
            return {
                "last": 100.0,
                "timestamp": now_ts - 30.0,
                "age_sec": 30.0,
                "trend_score": 42.0,
                "trend": {
                    "ready": True,
                    "trend_score": 42.0,
                    "five_minute_bars": 60,
                    "required_bars": 49,
                },
                "source": "KIS OpenAPI",
                "source_frequency": "5m",
                "symbol": symbol,
            }

        result = fetch_simple_us_market_snapshot(
            now_ts=now_ts,
            provider_keys={},
            kis_snapshot_fetcher=lambda **kwargs: {
                "NQ": kis_snapshot("NQZ26"),
                "SOXX": kis_snapshot("SOXX"),
                "OIL": {**kis_snapshot("USO"), "proxy_symbol": "USO", "proxy_for": "OIL"},
                "VIXY": kis_snapshot("VIXY"),
                "IEF": kis_snapshot("IEF"),
                "errors": {},
            },
        )

        self.assertEqual(result["NQ"]["source"], "KIS OpenAPI")
        self.assertEqual(result["SOXX"]["source"], "KIS OpenAPI")
        self.assertEqual(result["OIL"]["source"], "KIS OpenAPI")
        self.assertEqual(result["OIL"]["symbol"], "USO")
        self.assertEqual(result["OIL"]["proxy_symbol"], "USO")
        self.assertEqual(result["VIX"]["proxy_symbol"], "VIXY")
        self.assertEqual(result["TNX"]["proxy_symbol"], "IEF")
        self.assertTrue(all(
            result[key]["source"] == "KIS OpenAPI"
            for key in ("NQ", "SOXX", "VIX", "OIL", "TNX")
        ))
        self.assertEqual(result["errors"], {})

    def test_simple_decision_requests_uso_etf_not_cl_future_for_oil(self):
        now_ts = 1_798_100_000.0
        calls = []

        def fallback(symbol, key, **kwargs):
            calls.append((symbol, key))
            return {
                "last": 100.0, "timestamp": now_ts - 15.0, "age_sec": 15.0,
                "trend_score": 35.0, "source": "Yahoo Finance",
                "source_frequency": "1m", "symbol": symbol, "proxy_symbol": symbol,
                "trend": {"ready": True, "trend_score": 35.0,
                          "five_minute_bars": 10, "required_bars": 10},
            }

        with patch("market_regime_strategy._fetch_intraday_snapshot_with_fallbacks", side_effect=fallback):
            result = fetch_simple_us_market_snapshot(
                now_ts=now_ts, provider_keys={},
                kis_snapshot_fetcher=lambda **kwargs: {"errors": {}},
            )

        self.assertIn(("USO", "OIL"), calls)
        self.assertNotIn(("CL=F", "OIL"), calls)
        self.assertEqual(result["OIL"]["symbol"], "USO")
        self.assertEqual(result["OIL"]["proxy_symbol"], "USO")

    def test_invalid_master_reports_error_instead_of_guessing_contract(self):
        payload = _master_zip(_master_row("NQZ26", "NQ", most_active="1"))
        result = fetch_kis_usa_futures_snapshots(
            now_ts=1_798_100_000.0,
            api_get=lambda *args, **kwargs: {},
            parse_bars=lambda *args, **kwargs: [],
            history_merge=lambda *args, **kwargs: [],
            snapshot_builder=lambda *args, **kwargs: {},
            master_zip_bytes=payload,
        )

        self.assertIsNone(result["NQ"])
        self.assertIsNone(result["OIL"])
        self.assertIn("FUTURES_MASTER", result["errors"])


if __name__ == "__main__":
    unittest.main()
