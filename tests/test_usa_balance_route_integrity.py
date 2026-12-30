import threading
import unittest

from account_runtime import install_account_runtime


class FakeTime:
    def __init__(self, value=1000.0):
        self.value = float(value)
        self.sleeps = []

    def time(self):
        return self.value

    def sleep(self, seconds):
        seconds = max(0.0, float(seconds))
        self.sleeps.append(seconds)
        self.value += seconds


class FakeResponse:
    def __init__(self, payload, headers=None):
        self.payload = payload
        self.headers = headers or {}

    def json(self):
        return self.payload


def _present_balance(cash="100", quantity=None, *, ticker="SOXL"):
    output1 = []
    if quantity is not None:
        output1.append({
            "pdno": ticker,
            "cblc_qty13": str(quantity),
            "avg_unpr3": "30",
            "ovrs_now_pric1": "31",
            "ovrs_excg_cd": "NASD",
        })
    return {
        "rt_cd": "0",
        "output1": output1,
        "output2": [{
            "crcy_cd": "USD",
            "frcr_dncl_amt_2": str(cash),
        }],
    }


class UsaBalanceRouteIntegrityTests(unittest.TestCase):
    def _namespace(self, response=None, *, mock=False):
        fake_time = FakeTime()
        cache_before = {
            "timestamp": 900.0,
            "total_eval": 100.0,
            "cash": 100.0,
            "holdings": {},
        }
        calls = []
        header_ids = []

        def kis_request(method, url, headers=None, params=None, timeout=None):
            calls.append((method, url, dict(params or {}), fake_time.time()))
            return FakeResponse(
                response if response is not None else _present_balance()
            )

        namespace = {
            "BALANCE_QUERY_LOCK": threading.RLock(),
            "BALANCE_CACHE": {
                "USA": dict(cache_before),
                "KOR": {
                    "timestamp": 0.0,
                    "total_eval": 0.0,
                    "cash": 0.0,
                    "holdings": {},
                },
            },
            "BALANCE_LAST_REQUEST_TS": {"USA": 0.0, "KOR": 0.0},
            "BALANCE_MIN_REQUEST_INTERVAL_SEC": 10.0,
            "LIVE_CONFIG": {
                # A KOR throttle must not block a fresh USA verification read.
                "_BALANCE_BACKOFF_UNTIL_BY_MODE": {"KOR": fake_time.time() + 60.0},
            },
            "CONFIG": {
                "URL_BASE": (
                    "https://openapivts.koreainvestment.com:29443"
                    if mock else "https://openapi.koreainvestment.com:9443"
                ),
                "CANO": "00000000",
                "ACNT_CD": "01",
            },
            "time": fake_time,
            "get_access_token": lambda: "test-token",
            "build_headers": lambda tr_id: (header_ids.append(tr_id) or {}),
            "kis_request": kis_request,
            "_safe_float": lambda value, default=0.0: (
                float(str(value).replace(",", ""))
                if value not in (None, "") else float(default)
            ),
            "_safe_int": lambda value: int(float(value or 0)),
            "log_to_file": lambda *_args, **_kwargs: None,
            "is_observation_mode": lambda: False,
            "_manual_kis_access_active": lambda: True,
            "_readonly_kis_balance_access_active": lambda: False,
        }
        namespace.update(install_account_runtime(namespace))
        return namespace, fake_time, calls, header_ids, cache_before

    def test_usa_uses_official_present_balance_endpoint_and_usd_cash_fields(self):
        namespace, _fake_time, calls, header_ids, _ = self._namespace(
            _present_balance(cash="80", quantity=2)
        )
        result = namespace["_account_balance_impl"](mode="USA", force=True)

        self.assertEqual(len(calls), 1)
        method, url, params, _ = calls[0]
        self.assertEqual(method, "GET")
        self.assertTrue(url.endswith("/uapi/overseas-stock/v1/trading/inquire-present-balance"))
        self.assertEqual(params["WCRC_FRCR_DVSN_CD"], "02")
        self.assertEqual(params["NATN_CD"], "840")
        self.assertEqual(params["TR_MKET_CD"], "00")
        self.assertEqual(params["INQR_DVSN_CD"], "00")
        self.assertEqual(header_ids, ["CTRP6504R"])
        self.assertEqual(result[0], 142.0)
        self.assertEqual(result[1], 80.0)
        self.assertEqual(result[2]["SOXL"]["qty"], 2.0)
        self.assertEqual(result[2]["SOXL"]["exchange"], "NASD")
        self.assertTrue(namespace["account_snapshot_is_verified"]("USA", 90.0))

    def test_present_balance_continuation_pages_are_combined_before_verification(self):
        namespace, _fake_time, _calls, _header_ids, _ = self._namespace()
        page1 = FakeResponse({
            "rt_cd": "0",
            "output1": [{
                "pdno": "SOXL",
                "cblc_qty13": "2",
                "avg_unpr3": "30",
                "ovrs_now_pric1": "31",
                "ovrs_excg_cd": "NASD",
            }],
            "output2": [{"crcy_cd": "USD", "frcr_dncl_amt_2": "100"}],
            "ctx_area_fk200": "NEXT-FK",
            "ctx_area_nk200": "NEXT-NK",
        }, headers={"tr_cont": "M"})
        page2 = FakeResponse({
            "rt_cd": "0",
            "output1": [{
                "pdno": "SOXS",
                "cblc_qty13": "3",
                "avg_unpr3": "20",
                "ovrs_now_pric1": "21",
                "ovrs_excg_cd": "AMEX",
            }],
            "output2": [{"crcy_cd": "USD", "frcr_dncl_amt_2": "100"}],
        }, headers={"tr_cont": ""})
        calls = []

        def paged_request(method, url, headers=None, params=None, timeout=None):
            calls.append((dict(headers or {}), dict(params or {})))
            return page1 if len(calls) == 1 else page2

        namespace["kis_request"] = paged_request
        result = namespace["_account_balance_impl"](mode="USA", force=True)

        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][0].get("tr_cont"), "N")
        self.assertEqual(calls[1][1]["CTX_AREA_FK200"], "NEXT-FK")
        self.assertEqual(calls[1][1]["CTX_AREA_NK200"], "NEXT-NK")
        self.assertEqual(set(result[2]), {"SOXL", "SOXS"})
        self.assertEqual(result[2]["SOXL"]["qty"], 2.0)
        self.assertEqual(result[2]["SOXS"]["qty"], 3.0)
        self.assertTrue(namespace["account_snapshot_is_verified"]("USA", 90.0))

    def test_repeated_present_balance_continuation_key_keeps_previous_snapshot(self):
        namespace, _fake_time, _calls, _header_ids, cache_before = self._namespace()
        response = FakeResponse({
            "rt_cd": "0",
            "output1": [],
            "output2": [{"crcy_cd": "USD", "frcr_dncl_amt_2": "381.79"}],
            "ctx_area_fk200": "SAME-FK",
            "ctx_area_nk200": "SAME-NK",
        }, headers={"tr_cont": "M"})
        calls = []

        def repeated_request(method, url, headers=None, params=None, timeout=None):
            calls.append(dict(params or {}))
            return response

        namespace["kis_request"] = repeated_request
        result = namespace["_account_balance_impl"](mode="USA", force=True)

        self.assertEqual(len(calls), 2)
        self.assertEqual(result[1], cache_before["cash"])
        self.assertEqual(namespace["BALANCE_CACHE"]["USA"]["timestamp"], 900.0)
        self.assertFalse(namespace["account_snapshot_is_verified"]("USA", 90.0))

    def test_cash_only_account_is_verified_from_usd_foreign_currency_deposit(self):
        namespace, _fake_time, calls, header_ids, _ = self._namespace(
            _present_balance(cash="381.79", quantity=None), mock=True
        )
        result = namespace["_account_balance_impl"](mode="USA", force=True)

        self.assertEqual(len(calls), 1)
        self.assertEqual(header_ids, ["VTRP6504R"])
        self.assertEqual(result, (381.79, 381.79, {}))
        self.assertTrue(namespace["account_snapshot_is_verified"]("USA", 90.0))

    def test_missing_usd_cash_field_does_not_publish_a_false_zero_snapshot(self):
        malformed = {
            "rt_cd": "0",
            "output1": [],
            "output2": [{"crcy_cd": "USD", "unknown_cash_field": "381.79"}],
        }
        namespace, _fake_time, _calls, _header_ids, cache_before = self._namespace(malformed)
        result = namespace["_account_balance_impl"](mode="USA", force=True)

        self.assertEqual(result[1], cache_before["cash"])
        self.assertEqual(result[2], cache_before["holdings"])
        self.assertEqual(namespace["BALANCE_CACHE"]["USA"]["timestamp"], 900.0)
        self.assertFalse(namespace["account_snapshot_is_verified"]("USA", 90.0))

    def test_non_usd_currency_summary_is_not_misread_as_usd_cash(self):
        malformed = {
            "rt_cd": "0",
            "output1": [],
            "output2": [{"crcy_cd": "HKD", "frcr_dncl_amt_2": "10000"}],
        }
        namespace, _fake_time, _calls, _header_ids, cache_before = self._namespace(malformed)
        namespace["_account_balance_impl"](mode="USA", force=True)

        self.assertEqual(namespace["BALANCE_CACHE"]["USA"]["timestamp"], 900.0)
        self.assertEqual(namespace["BALANCE_CACHE"]["USA"]["cash"], cache_before["cash"])

    def test_api_rate_limit_preserves_last_good_snapshot_and_sets_usa_backoff(self):
        namespace, fake_time, calls, _header_ids, cache_before = self._namespace({
            "rt_cd": "1",
            "msg_cd": "EGW00215",
            "msg1": "per-second transaction limit exceeded",
        })
        result = namespace["_account_balance_impl"](mode="USA", force=True)

        self.assertEqual(len(calls), 1)
        self.assertEqual(result[1], cache_before["cash"])
        self.assertEqual(namespace["BALANCE_CACHE"]["USA"]["timestamp"], 900.0)
        self.assertGreater(
            namespace["LIVE_CONFIG"]["_BALANCE_BACKOFF_UNTIL_BY_MODE"]["USA"],
            fake_time.time(),
        )

    def test_lagging_post_sell_kis_quantity_cannot_clear_snapshot_reconciliation(self):
        namespace, fake_time, _calls, _header_ids, _ = self._namespace(
            _present_balance(cash="100", quantity=4)
        )
        cache = namespace["BALANCE_CACHE"]["USA"]
        cache.update({
            "timestamp": 900.0,
            "total_eval": 220.0,
            "cash": 100.0,
            "holdings": {
                "SOXL": {"ticker": "SOXL", "qty": 4, "avg_price": 30.0, "current_price": 30.0},
            },
            "verified": True,
            "source": "KIS",
            "provisional": False,
            "reconcile_required": False,
        })
        namespace["account_snapshot_apply_order_result"](
            "USA", "SOXL", "SELL", filled_qty=1, avg_fill_price=30.0,
            status="FILLED", order_no="SELL-1",
        )

        stale_result = namespace["_account_balance_impl"](mode="USA", force=True)
        self.assertEqual(stale_result[2]["SOXL"]["qty"], 3.0)
        self.assertEqual(namespace["BALANCE_CACHE"]["USA"]["timestamp"], 0.0)
        self.assertFalse(namespace["account_snapshot_is_verified"]("USA", 90.0))

        fake_time.value += 11.0
        namespace["kis_request"] = (
            lambda method, url, headers=None, params=None, timeout=None:
            FakeResponse(_present_balance(cash="130", quantity=3))
        )
        fresh_result = namespace["_account_balance_impl"](mode="USA", force=True)
        self.assertEqual(fresh_result[2]["SOXL"]["qty"], 3.0)
        self.assertTrue(namespace["account_snapshot_is_verified"]("USA", 90.0))
        self.assertNotIn(
            "USA",
            namespace["LIVE_CONFIG"].get("_ACCOUNT_BALANCE_RECONCILE_REQUIRED", {}),
        )

    def test_pending_order_blocks_until_order_is_closed_and_fill_qty_matches_account(self):
        namespace, fake_time, _calls, _header_ids, _ = self._namespace(
            _present_balance(cash="40", quantity=5)
        )
        cache = namespace["BALANCE_CACHE"]["USA"]
        cache.update({
            "timestamp": 900.0,
            "total_eval": 190.0,
            "cash": 100.0,
            "holdings": {
                "SOXL": {"ticker": "SOXL", "qty": 3, "avg_price": 30.0, "current_price": 30.0},
            },
            "verified": True,
            "source": "KIS",
            "provisional": False,
            "reconcile_required": False,
        })
        pre_order = {
            **cache,
            "holdings": {key: dict(value) for key, value in cache["holdings"].items()},
        }
        namespace["account_snapshot_apply_order_result"](
            "USA", "SOXL", "BUY", filled_qty=0, avg_fill_price=0,
            status="PENDING", order_no="BUY-OPEN",
            pre_order_snapshot=pre_order,
            requested_qty=2,
            pending_order_requested_qty=2,
        )
        presence = {"status": "OPEN"}
        namespace["query_working_order_presence"] = (
            lambda ticker, side, mode, order_no: dict(presence)
        )
        namespace["_query_order_fill"] = (
            lambda ticker, side, mode, order_no, requested_qty: {
                "status": "FILLED",
                "filled_qty": 2,
                "avg_fill_price": 31.0,
                "order_no": order_no,
            }
        )

        namespace["kis_request"] = (
            lambda method, url, headers=None, params=None, timeout=None:
            FakeResponse(_present_balance(cash="40", quantity=5))
        )
        first = namespace["_account_balance_impl"](mode="USA", force=True)
        self.assertEqual(first[2]["SOXL"]["qty"], 3.0)
        self.assertEqual(namespace["BALANCE_CACHE"]["USA"]["timestamp"], 0.0)
        self.assertFalse(namespace["account_snapshot_is_verified"]("USA", 90.0))

        fake_time.value += 11.0
        presence["status"] = "CLOSED"
        second = namespace["_account_balance_impl"](mode="USA", force=True)
        self.assertEqual(second[2]["SOXL"]["qty"], 5.0)
        self.assertTrue(namespace["account_snapshot_is_verified"]("USA", 90.0))
        self.assertNotIn(
            "USA",
            namespace["LIVE_CONFIG"].get("_ACCOUNT_BALANCE_RECONCILE_REQUIRED", {}),
        )


if __name__ == "__main__":
    unittest.main()
