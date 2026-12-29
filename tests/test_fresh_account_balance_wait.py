import time
import unittest

from account_runtime import install_account_runtime


class TestFreshAccountBalanceWait(unittest.TestCase):
    def test_waits_for_a_balance_request_started_after_sell_fill(self):
        sell_fill_ts = time.time() + 0.02
        namespace = {
            "LIVE_CONFIG": {"_LAST_SELL_FILL_TS": {"USA": sell_fill_ts}},
            "BALANCE_CACHE": {
                "USA": {
                    "timestamp": sell_fill_ts - 10.0,
                    "total_eval": 100.0,
                    "cash": 50.0,
                    "holdings": {"SOXL": {"qty": 10}},
                }
            },
            "BALANCE_LAST_REQUEST_TS": {"USA": sell_fill_ts - 10.0},
            "BALANCE_MIN_REQUEST_INTERVAL_SEC": 0.0,
            "time": time,
            "log_to_file": lambda *_args, **_kwargs: None,
        }
        namespace.update(install_account_runtime(namespace))

        calls = []

        def fake_account_balance(mode=None, force=False):
            calls.append((mode, force))
            request_ts = time.time()
            namespace["BALANCE_LAST_REQUEST_TS"][mode] = request_ts
            if request_ts > sell_fill_ts:
                namespace["BALANCE_CACHE"][mode] = {
                    "timestamp": request_ts + 0.001,
                    "total_eval": 100.0,
                    "cash": 50.0,
                    "holdings": {"SOXL": {"qty": 1}},
                }
            return 100.0, 50.0, namespace["BALANCE_CACHE"][mode]["holdings"]

        # Replace the shared account reader after binding the helper.
        namespace["account_balance"] = fake_account_balance
        result = namespace["_wait_for_fresh_account_balance"](
            "USA",
            timeout_sec=1.0,
            max_age_sec=15.0,
            poll_interval_sec=0.001,
        )

        self.assertTrue(result["ok"])
        self.assertGreater(result["request_ts"], sell_fill_ts)
        self.assertGreater(result["timestamp"], sell_fill_ts)
        self.assertEqual(result["holdings"]["SOXL"]["qty"], 1)
        self.assertGreaterEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
