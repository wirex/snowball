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
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


class UsaBalanceRouteIntegrityTests(unittest.TestCase):
    def _namespace(self, amex_response=None):
        fake_time = FakeTime()
        cache_before = {
            "timestamp": 900.0,
            "total_eval": 100.0,
            "cash": 100.0,
            "holdings": {},
        }
        calls = []

        def kis_request(method, url, headers=None, params=None, timeout=None):
            exchange = params["OVRS_EXCG_CD"]
            calls.append((exchange, fake_time.time()))
            if exchange == "AMEX" and amex_response is not None:
                return FakeResponse(amex_response)
            return FakeResponse({
                "rt_cd": "0",
                "output2": [{
                    "frcr_evlu_amt_smtl": "100",
                    "frcr_dnca_amt_smtl": "100",
                }],
                "output1": [],
            })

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
                "URL_BASE": "https://openapi.koreainvestment.com:9443",
                "CANO": "00000000",
                "ACNT_CD": "01",
            },
            "time": fake_time,
            "get_access_token": lambda: "test-token",
            "build_headers": lambda _tr_id: {},
            "kis_request": kis_request,
            "_safe_float": lambda value, default=0.0: (
                float(value) if value not in (None, "") else float(default)
            ),
            "_safe_int": lambda value: int(float(value or 0)),
            "log_to_file": lambda *_args, **_kwargs: None,
            "is_observation_mode": lambda: False,
            "_manual_kis_access_active": lambda: True,
            "_readonly_kis_balance_access_active": lambda: False,
        }
        namespace.update(install_account_runtime(namespace))
        return namespace, fake_time, calls, cache_before

    def test_kor_rate_limit_does_not_block_usa_balance_refresh(self):
        namespace, fake_time, calls, _ = self._namespace()
        result = namespace["_account_balance_impl"](mode="USA", force=True)

        self.assertEqual({call[0] for call in calls}, {"NASD", "AMEX"})
        self.assertGreaterEqual(fake_time.value, 1001.05)
        self.assertEqual(result[2], {})
        self.assertGreater(namespace["BALANCE_CACHE"]["USA"]["timestamp"], 900.0)

    def test_incomplete_amex_route_does_not_publish_a_fresh_empty_holdings_snapshot(self):
        namespace, _fake_time, calls, cache_before = self._namespace({
            "rt_cd": "1",
            "msg_cd": "EGW00215",
            "msg1": "per-second transaction limit exceeded",
        })
        result = namespace["_account_balance_impl"](mode="USA", force=True)

        self.assertEqual([call[0] for call in calls], ["NASD", "AMEX"])
        self.assertEqual(result[2], cache_before["holdings"])
        self.assertEqual(namespace["BALANCE_CACHE"]["USA"]["timestamp"], 900.0)
        self.assertGreater(
            namespace["LIVE_CONFIG"]["_BALANCE_BACKOFF_UNTIL_BY_MODE"]["USA"],
            1000.0,
        )

    def test_lagging_post_sell_kis_quantity_cannot_clear_snapshot_reconciliation(self):
        namespace, fake_time, calls, _ = self._namespace()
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

        def balance_response(quantity):
            return FakeResponse({
                "rt_cd": "0",
                "output2": [{
                    "frcr_evlu_amt_smtl": "220",
                    "frcr_dnca_amt_smtl": "100",
                }],
                "output1": [{
                    "ovrs_pdno": "SOXL",
                    "ovrs_cblc_qty": str(quantity),
                    "pchs_avg_pric": "30",
                    "now_pric2": "30",
                }],
            })

        namespace["kis_request"] = (
            lambda method, url, headers=None, params=None, timeout=None:
            balance_response(4)  # stale pre-sale KIS quantity
        )
        stale_result = namespace["_account_balance_impl"](mode="USA", force=True)
        self.assertEqual(stale_result[2]["SOXL"]["qty"], 3.0)
        self.assertEqual(namespace["BALANCE_CACHE"]["USA"]["timestamp"], 0.0)
        self.assertFalse(namespace["account_snapshot_is_verified"]("USA", 90.0))

        fake_time.value += 11.0
        namespace["kis_request"] = (
            lambda method, url, headers=None, params=None, timeout=None:
            balance_response(3)  # quantity now reflects the confirmed sale
        )
        fresh_result = namespace["_account_balance_impl"](mode="USA", force=True)
        self.assertEqual(fresh_result[2]["SOXL"]["qty"], 3)
        self.assertTrue(
            namespace["account_snapshot_is_verified"]("USA", 90.0),
            msg=repr({
                "cache": namespace["BALANCE_CACHE"]["USA"],
                "pending": namespace["LIVE_CONFIG"].get("_ACCOUNT_BALANCE_RECONCILE_REQUIRED"),
                "now": fake_time.time(),
            }),
        )
        self.assertNotIn(
            "USA",
            namespace["LIVE_CONFIG"].get("_ACCOUNT_BALANCE_RECONCILE_REQUIRED", {}),
        )

    def test_pending_order_blocks_until_order_is_closed_and_fill_qty_matches_account(self):
        namespace, fake_time, _calls, _ = self._namespace()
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

        def balance_response():
            return FakeResponse({
                "rt_cd": "0",
                "output2": [{
                    "frcr_evlu_amt_smtl": "195",
                    "frcr_dnca_amt_smtl": "40",
                }],
                "output1": [{
                    "ovrs_pdno": "SOXL",
                    "ovrs_cblc_qty": "5",
                    "pchs_avg_pric": "30.40",
                    "now_pric2": "31",
                }],
            })

        namespace["kis_request"] = (
            lambda method, url, headers=None, params=None, timeout=None: balance_response()
        )
        first = namespace["_account_balance_impl"](mode="USA", force=True)
        self.assertEqual(first[2]["SOXL"]["qty"], 3.0)
        self.assertEqual(namespace["BALANCE_CACHE"]["USA"]["timestamp"], 0.0)
        self.assertFalse(namespace["account_snapshot_is_verified"]("USA", 90.0))

        fake_time.value += 11.0
        presence["status"] = "CLOSED"
        second = namespace["_account_balance_impl"](mode="USA", force=True)
        self.assertEqual(second[2]["SOXL"]["qty"], 5)
        self.assertTrue(namespace["account_snapshot_is_verified"]("USA", 90.0))
        self.assertNotIn(
            "USA",
            namespace["LIVE_CONFIG"].get("_ACCOUNT_BALANCE_RECONCILE_REQUIRED", {}),
        )

    def test_two_usa_exchange_routes_are_spaced_to_avoid_same_second_burst(self):
        namespace, fake_time, calls, _ = self._namespace()
        namespace["_account_balance_impl"](mode="USA", force=True)

        self.assertEqual(len(calls), 2)
        self.assertGreaterEqual(calls[1][1] - calls[0][1], 1.05)
        self.assertTrue(any(seconds >= 1.05 for seconds in fake_time.sleeps))


if __name__ == "__main__":
    unittest.main()
