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

    def test_two_usa_exchange_routes_are_spaced_to_avoid_same_second_burst(self):
        namespace, fake_time, calls, _ = self._namespace()
        namespace["_account_balance_impl"](mode="USA", force=True)

        self.assertEqual(len(calls), 2)
        self.assertGreaterEqual(calls[1][1] - calls[0][1], 1.05)
        self.assertTrue(any(seconds >= 1.05 for seconds in fake_time.sleeps))


if __name__ == "__main__":
    unittest.main()
