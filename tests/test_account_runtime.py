"""Regression tests for the extracted KIS account and live-holdings runtime."""
import threading
import time as time_module
import unittest

from account_runtime import (
    _account_usa_empty_snapshot_is_suspicious,
    _account_usa_parse_present_balance_payload,
    install_account_runtime,
)


EXPECTED = {
    "_account_usa_empty_snapshot_is_suspicious",
    "_account_usa_parse_present_balance_payload",
    "account_snapshot_is_verified",
    "account_snapshot_apply_order_result",
    "_account_balance_impl",
    "account_balance",
    "_wait_for_fresh_account_balance",
    "reset_account_balance_cache",
    "_get_position_snapshot",
    "_decision_engine_market_holdings",
    "_decision_engine_holding_qty",
    "_account_adopt_startup_strategy_holding",
}


class AccountRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.balance_timestamp = time_module.time()
        self.namespace = {
            "BALANCE_QUERY_LOCK": threading.RLock(),
            "time": time_module,
            "LIVE_CONFIG": {},
            "is_observation_mode": lambda: False,
            "log_event_keepalive": lambda *args, **kwargs: None,
            "BALANCE_CACHE": {
                "USA": {
                    "timestamp": self.balance_timestamp,
                    "total_eval": 500.0,
                    "cash": 120.0,
                    "holdings": {
                        "SOXL": {
                            "qty": 4,
                            "avg_price": 90.5,
                            "current_price": 95.0,
                        }
                    },
                }
            },
            "_kor_decision_engine_holdings": lambda force=False: {"005930": {"qty": 3}},
            "_usa_soxx_orb_holdings": lambda force=False: {"SOXL": {"qty": 4}},
            "_kor_decision_engine_holding_qty": lambda holdings, ticker: (holdings.get(ticker) or {}).get("qty", 0),
            "_usa_soxx_orb_qty": lambda holdings, ticker: (holdings.get(str(ticker).upper()) or {}).get("qty", 0),
        }
        self.installed = install_account_runtime(self.namespace)
        self.namespace.update(self.installed)

    def test_present_balance_parser_reads_usd_cash_and_positions_from_official_fields(self):
        parsed = _account_usa_parse_present_balance_payload({
            "rt_cd": "0",
            "output1": [{
                "pdno": "SOXL",
                "cblc_qty13": "11",
                "avg_unpr3": "37.10",
                "ovrs_now_pric1": "37.95",
                "ovrs_excg_cd": "NASD",
            }],
            "output2": [{
                "crcy_cd": "USD",
                "frcr_dncl_amt_2": "381.79",
            }],
        })
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["cash"], 381.79)
        self.assertEqual(parsed["cash_source"], "frcr_dncl_amt_2")
        self.assertEqual(parsed["holdings"]["SOXL"]["qty"], 11.0)
        self.assertAlmostEqual(parsed["total_eval"], 799.24)

    def test_present_balance_parser_keeps_balance_and_orderable_quantities_separate(self):
        parsed = _account_usa_parse_present_balance_payload({
            "rt_cd": "0",
            "output1": [{
                "pdno": "SOXL",
                "cblc_qty13": "10",
                "ord_psbl_qty1": "9",
                "avg_unpr3": "38.25",
                "ovrs_now_pric1": "40.00",
                "ovrs_excg_cd": "NASD",
            }],
            "output2": [{
                "crcy_cd": "USD",
                "frcr_dncl_amt_2": "100.00",
            }],
        })
        self.assertTrue(parsed["ok"])
        holding = parsed["holdings"]["SOXL"]
        self.assertEqual(holding["qty"], 10.0)
        self.assertEqual(holding["orderable_qty"], 9.0)
        self.assertEqual(holding["restricted_qty"], 1.0)

    def test_present_balance_parser_marks_missing_orderable_quantity_unknown(self):
        parsed = _account_usa_parse_present_balance_payload({
            "rt_cd": "0",
            "output1": [{
                "pdno": "SOXL",
                "cblc_qty13": "9",
                "avg_unpr3": "38.25",
                "ovrs_now_pric1": "40.00",
            }],
            "output2": [{
                "crcy_cd": "USD",
                "frcr_dncl_amt_2": "100.00",
            }],
        })
        self.assertTrue(parsed["ok"])
        holding = parsed["holdings"]["SOXL"]
        self.assertEqual(holding["qty"], 9.0)
        self.assertIsNone(holding["orderable_qty"])
        self.assertIsNone(holding["restricted_qty"])

    def test_present_balance_parser_keeps_balance_and_orderable_quantities_separate(self):
        parsed = _account_usa_parse_present_balance_payload({
            "rt_cd": "0",
            "output1": [{
                "pdno": "SOXL",
                "cblc_qty13": "10",
                "ord_psbl_qty1": "9",
                "avg_unpr3": "38.25",
                "ovrs_now_pric1": "40.00",
                "ovrs_excg_cd": "NASD",
            }],
            "output2": [{
                "crcy_cd": "USD",
                "frcr_dncl_amt_2": "100.00",
            }],
        })
        self.assertTrue(parsed["ok"])
        holding = parsed["holdings"]["SOXL"]
        self.assertEqual(holding["qty"], 10.0)
        self.assertEqual(holding["orderable_qty"], 9.0)
        self.assertEqual(holding["restricted_qty"], 1.0)

    def test_present_balance_parser_marks_missing_orderable_quantity_unknown(self):
        parsed = _account_usa_parse_present_balance_payload({
            "rt_cd": "0",
            "output1": [{
                "pdno": "SOXL",
                "cblc_qty13": "9",
                "avg_unpr3": "38.25",
                "ovrs_now_pric1": "40.00",
            }],
            "output2": [{
                "crcy_cd": "USD",
                "frcr_dncl_amt_2": "100.00",
            }],
        })
        self.assertTrue(parsed["ok"])
        holding = parsed["holdings"]["SOXL"]
        self.assertEqual(holding["qty"], 9.0)
        self.assertIsNone(holding["orderable_qty"])
        self.assertIsNone(holding["restricted_qty"])

    def test_present_balance_parser_rejects_missing_cash_and_non_usd_cash(self):
        for summary in (
            [{"crcy_cd": "USD", "unknown_cash_field": "381.79"}],
            [{"crcy_cd": "HKD", "frcr_dncl_amt_2": "10000"}],
        ):
            parsed = _account_usa_parse_present_balance_payload({
                "rt_cd": "0", "output1": [], "output2": summary,
            })
            self.assertFalse(parsed["ok"])
            self.assertEqual(parsed["reason"], "USD_CASH_FIELD_MISSING")

    def test_present_balance_parser_rejects_positive_holding_without_ticker(self):
        parsed = _account_usa_parse_present_balance_payload({
            "rt_cd": "0",
            "output1": [{"cblc_qty13": "2", "ovrs_now_pric1": "30"}],
            "output2": [{"crcy_cd": "USD", "frcr_dncl_amt_2": "100"}],
        })
        self.assertFalse(parsed["ok"])
        self.assertEqual(parsed["reason"], "PRESENT_BALANCE_HOLDING_ROW_WITHOUT_TICKER")

    def test_empty_usa_snapshot_cannot_erase_a_material_prior_position(self):
        previous = {
            "total_eval": 500.0,
            "cash": 120.0,
            "holdings": {"SOXL": {"qty": 4, "current_price": 95.0}},
        }
        self.assertTrue(
            _account_usa_empty_snapshot_is_suspicious(previous, 0.0, 30.36, {})
        )

    def test_empty_usa_snapshot_with_equity_preserved_as_cash_is_valid(self):
        previous = {
            "total_eval": 500.0,
            "cash": 120.0,
            "holdings": {"SOXL": {"qty": 4, "current_price": 95.0}},
        }
        self.assertFalse(
            _account_usa_empty_snapshot_is_suspicious(previous, 500.0, 500.0, {})
        )

    def test_empty_usa_snapshot_is_rejected_when_equity_is_not_reflected_as_cash(self):
        previous = {
            "total_eval": 500.0,
            "cash": 120.0,
            "holdings": {"SOXL": {"qty": 4, "current_price": 95.0}},
        }
        self.assertTrue(
            _account_usa_empty_snapshot_is_suspicious(previous, 500.0, 120.0, {})
        )

    def test_missing_prior_ticker_is_rejected_when_cash_does_not_reflect_sale(self):
        previous = {
            "total_eval": 500.0,
            "cash": 120.0,
            "holdings": {"SOXL": {"qty": 4, "current_price": 95.0}},
        }
        self.assertTrue(
            _account_usa_empty_snapshot_is_suspicious(
                previous, 500.0, 120.0, {"QQQ": {"qty": 1, "current_price": 50.0}}
            )
        )

    def test_cold_start_empty_snapshot_is_rejected_when_equity_exceeds_cash(self):
        self.assertTrue(
            _account_usa_empty_snapshot_is_suspicious(
                {"total_eval": 0.0, "cash": 0.0, "holdings": {}},
                500.0, 120.0, {},
            )
        )

    def test_cold_start_snapshot_with_actual_holdings_is_accepted(self):
        self.assertFalse(
            _account_usa_empty_snapshot_is_suspicious(
                {"total_eval": 0.0, "cash": 0.0, "holdings": {}},
                500.0,
                120.0,
                {"SOXL": {"qty": 4, "current_price": 95.0}},
            )
        )

    def test_cold_start_snapshot_with_zero_quantity_is_still_suspicious(self):
        self.assertTrue(
            _account_usa_empty_snapshot_is_suspicious(
                {"total_eval": 0.0, "cash": 0.0, "holdings": {}},
                500.0,
                120.0,
                {"SOXL": {"qty": 0, "current_price": 95.0}},
            )
        )

    def test_empty_usa_snapshot_is_not_rejected_without_prior_holdings(self):
        self.assertFalse(
            _account_usa_empty_snapshot_is_suspicious(
                {"total_eval": 100.0, "cash": 100.0, "holdings": {}},
                100.0, 100.0, {},
            )
        )

    def test_empty_usa_guard_is_exported_into_shared_server_namespace(self):
        guard = self.namespace["_account_usa_empty_snapshot_is_suspicious"]
        self.assertTrue(callable(guard))
        self.assertIs(guard.__globals__, self.namespace)
        self.assertTrue(
            guard(
                {
                    "total_eval": 500.0,
                    "cash": 120.0,
                    "holdings": {"SOXL": {"qty": 4, "current_price": 95.0}},
                },
                0.0,
                30.36,
                {},
            )
        )

    def test_installer_exports_shared_namespace_functions(self):
        self.assertEqual(set(self.installed), EXPECTED)
        self.assertTrue(
            all(function.__globals__ is self.namespace for function in self.installed.values())
        )

    def test_serialized_account_balance_wrapper_calls_shared_implementation(self):
        calls = []
        self.namespace["_account_balance_impl"] = (
            lambda mode=None, force=False: (
                calls.append((mode, force)) or (500.0, 120.0, {"SOXL": {"qty": 4}})
            )
        )
        result = self.namespace["account_balance"](mode="USA", force=True)
        self.assertEqual(result, (500.0, 120.0, {"SOXL": {"qty": 4}}))
        self.assertEqual(calls, [("USA", True)])

    def test_cash_only_kis_snapshot_is_a_valid_verified_starting_state(self):
        cache = self.namespace["BALANCE_CACHE"]["USA"]
        cache.update({
            "timestamp": time_module.time(),
            "total_eval": 250.0,
            "cash": 250.0,
            "holdings": {},
            "verified": True,
            "source": "KIS",
            "provisional": False,
            "reconcile_required": False,
        })
        self.assertTrue(self.namespace["account_snapshot_is_verified"]("USA", 45.0))

    def test_zero_cash_and_no_holdings_is_not_a_verified_auto_baseline(self):
        cache = self.namespace["BALANCE_CACHE"]["USA"]
        cache.update({
            "timestamp": time_module.time(),
            "total_eval": 0.0,
            "cash": 0.0,
            "holdings": {},
            "verified": True,
            "source": "KIS",
            "provisional": False,
            "reconcile_required": False,
        })
        self.assertFalse(self.namespace["account_snapshot_is_verified"]("USA", 45.0))
    def test_confirmed_buy_updates_cash_quantity_and_weighted_average_cost_provisionally(self):
        cache = self.namespace["BALANCE_CACHE"]["USA"]
        cache.update({
            "timestamp": time_module.time(),
            "total_eval": 500.0,
            "cash": 120.0,
            "holdings": {
                "SOXL": {"qty": 4, "avg_price": 90.0, "current_price": 95.0},
                "QQQ": {"qty": 2, "avg_price": 300.0, "current_price": 310.0},
            },
            "verified": True,
            "source": "KIS",
            "provisional": False,
            "reconcile_required": False,
        })
        result = self.namespace["account_snapshot_apply_order_result"](
            "USA", "SOXL", "BUY", filled_qty=2, avg_fill_price=100.0,
            status="FILLED", order_no="B001",
        )
        self.assertTrue(result["updated"])
        self.assertEqual(cache["holdings"]["SOXL"]["qty"], 6.0)
        self.assertAlmostEqual(cache["holdings"]["SOXL"]["avg_price"], (4 * 90 + 2 * 100) / 6)
        self.assertEqual(cache["holdings"]["QQQ"]["qty"], 2)
        self.assertEqual(cache["cash"], 0.0)
        self.assertTrue(cache["provisional"])
        self.assertFalse(self.namespace["account_snapshot_is_verified"]("USA", 90.0))

    def test_confirmed_sell_updates_remaining_shares_and_provisional_cash(self):
        cache = self.namespace["BALANCE_CACHE"]["USA"]
        cache.update({
            "timestamp": time_module.time(),
            "total_eval": 500.0,
            "cash": 100.0,
            "holdings": {"SOXL": {"qty": 5, "avg_price": 20.0, "current_price": 22.0}},
            "verified": True,
            "source": "KIS",
            "provisional": False,
            "reconcile_required": False,
        })
        result = self.namespace["account_snapshot_apply_order_result"](
            "USA", "SOXL", "SELL", filled_qty=2, avg_fill_price=25.0,
            status="PARTIAL", order_no="S001",
        )
        self.assertTrue(result["updated"])
        self.assertEqual(cache["holdings"]["SOXL"]["qty"], 3.0)
        self.assertEqual(cache["cash"], 150.0)
        self.assertTrue(cache["reconcile_required"])
        self.assertEqual(
            self.namespace["LIVE_CONFIG"]["_ACCOUNT_BALANCE_RECONCILE_REQUIRED"]["USA"]["order_no"],
            "S001",
        )

    def test_known_fill_quantity_is_validated_even_when_fill_price_is_missing(self):
        cache = self.namespace["BALANCE_CACHE"]["USA"]
        cache.update({
            "timestamp": time_module.time(),
            "total_eval": 200.0,
            "cash": 100.0,
            "holdings": {"SOXL": {"qty": 5, "avg_price": 20.0, "current_price": 20.0}},
            "verified": True,
            "source": "KIS",
            "provisional": False,
            "reconcile_required": False,
        })
        self.namespace["account_snapshot_apply_order_result"](
            "USA", "SOXL", "SELL", filled_qty=2, avg_fill_price=0,
            status="PARTIAL", order_no="S003",
            order_terminal_confirmed=True,
        )
        pending = self.namespace["LIVE_CONFIG"]["_ACCOUNT_BALANCE_RECONCILE_REQUIRED"]["USA"]
        self.assertEqual(pending["expected_qty"], 3.0)
        self.assertFalse(cache["verified"])
        self.assertFalse(self.namespace["account_snapshot_is_verified"]("USA", 90.0))

    def test_full_sell_removes_only_the_sold_symbol_from_all_account_holdings(self):
        cache = self.namespace["BALANCE_CACHE"]["USA"]
        cache.update({
            "timestamp": time_module.time(),
            "total_eval": 500.0,
            "cash": 100.0,
            "holdings": {
                "SOXL": {"qty": 5, "avg_price": 20.0, "current_price": 22.0},
                "QQQ": {"qty": 2, "avg_price": 300.0, "current_price": 310.0},
            },
            "verified": True,
            "source": "KIS",
            "provisional": False,
            "reconcile_required": False,
        })
        result = self.namespace["account_snapshot_apply_order_result"](
            "USA", "SOXL", "SELL", filled_qty=5, avg_fill_price=25.0,
            status="FILLED", order_no="S002",
        )
        self.assertTrue(result["updated"])
        self.assertNotIn("SOXL", cache["holdings"])
        self.assertIn("QQQ", cache["holdings"])
        self.assertEqual(cache["holdings"]["QQQ"]["qty"], 2)

    def test_unverified_pre_order_snapshot_never_invents_post_fill_holdings(self):
        cache = self.namespace["BALANCE_CACHE"]["USA"]
        cache.update({
            "timestamp": 0.0,
            "total_eval": 0.0,
            "cash": 0.0,
            "holdings": {},
            "verified": False,
            "source": "",
            "provisional": False,
            "reconcile_required": False,
        })
        result = self.namespace["account_snapshot_apply_order_result"](
            "USA", "SOXL", "BUY", filled_qty=2, avg_fill_price=20.0,
            status="FILLED", order_no="B002",
        )
        self.assertFalse(result["updated"])
        self.assertEqual(cache["holdings"], {})
        self.assertEqual(result["conflict"], "PRE_ORDER_ACCOUNT_SNAPSHOT_UNVERIFIED")
        self.assertFalse(self.namespace["account_snapshot_is_verified"]("USA", 90.0))

    def test_position_snapshot_reads_shared_balance_cache(self):
        result = self.namespace["_get_position_snapshot"]("USA", "SOXL")
        self.assertEqual(result, {
            "qty": 4.0,
            "avg_price": 90.5,
            "current_price": 95.0,
            "cash": 120.0,
            "total_eval": 500.0,
            "timestamp": self.balance_timestamp,
        })

    def test_market_holdings_adapter_preserves_market_specific_sources(self):
        self.assertEqual(
            self.namespace["_decision_engine_market_holdings"]("KOR"),
            {"005930": {"qty": 3}},
        )
        self.assertEqual(
            self.namespace["_decision_engine_market_holdings"]("USA"),
            {"SOXL": {"qty": 4}},
        )
        self.assertIsNone(self.namespace["_decision_engine_market_holdings"]("OTHER"))

    def test_market_holdings_adapter_blocks_stale_usa_balance_cache(self):
        self.namespace["BALANCE_CACHE"]["USA"]["timestamp"] = time_module.time() - 120.0
        self.assertIsNone(self.namespace["_decision_engine_market_holdings"]("USA"))

    def test_market_holdings_adapter_blocks_missing_usa_balance_cache(self):
        self.namespace["BALANCE_CACHE"]["USA"]["timestamp"] = 0.0
        self.assertIsNone(self.namespace["_decision_engine_market_holdings"]("USA"))

    def test_holding_quantity_adapter_uses_market_specific_helpers(self):
        self.assertEqual(
            self.namespace["_decision_engine_holding_qty"](
                "KOR", {"005930": {"qty": 3}}, "005930"
            ),
            3,
        )
        self.assertEqual(
            self.namespace["_decision_engine_holding_qty"](
                "USA", {"SOXL": {"qty": 4}}, "SOXL"
            ),
            4,
        )
        self.assertEqual(
            self.namespace["_decision_engine_holding_qty"]("USA", None, "SOXL"),
            0,
        )


if __name__ == "__main__":
    unittest.main()
