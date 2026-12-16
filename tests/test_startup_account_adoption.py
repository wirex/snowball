"""Startup account-position recovery tests."""
import time
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from account_runtime import install_account_runtime


def _safe_float(value, default=0.0):
    try:
        result = float(value or 0.0)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


class StartupAccountAdoptionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 9, 19, 20, tzinfo=ZoneInfo("Asia/Seoul"))
        self.auto_off = False
        self.holdings = {
            "USA": {"SOXL": {"qty": 7, "avg_price": 31.25, "current_price": 33.10}},
            "KOR": {"114800": {"qty": 12, "avg_price": 4250, "current_price": 4310}},
        }
        self.messages = []
        self.logs = []
        self.saves = []
        self.manual_state = {"positions": {}}
        self.namespace = {
            "time": time, "ZoneInfo": ZoneInfo, "LIVE_CONFIG": {},
            "is_observation_mode": lambda: self.auto_off,
            "BALANCE_CACHE": {
                "KOR": {"timestamp": time.time(), "holdings": self.holdings["KOR"]},
                "USA": {"timestamp": time.time(), "holdings": self.holdings["USA"]},
            },
            "KOR_LEV": "069500", "KOR_INV": "114800",
            "USA_LEV": "SOXL", "USA_INV": "SOXS",
            "MANUAL_PROTECTED_TICKERS": set(), "_safe_float": _safe_float,
            "_as_kst_datetime": lambda value=None: value or self.now,
            "_kor_decision_engine_holdings": lambda force=False: self.holdings["KOR"],
            "_usa_soxx_orb_holdings": lambda force=False: self.holdings["USA"],
            "_kor_decision_engine_holding_qty": lambda holdings, ticker: int(
                ((holdings or {}).get(ticker) or {}).get("qty", 0) or 0
            ),
            "_usa_soxx_orb_qty": lambda holdings, ticker: int(
                ((holdings or {}).get(ticker) or {}).get("qty", 0) or 0
            ),
            "_manual_position_get_state": lambda: self.manual_state,
            "_decision_engine_trade_state_save": lambda: self.saves.append(True) or True,
            "log_event_keepalive": lambda *args, **kwargs: self.logs.append(args),
            "send_telegram_message": lambda message, **kwargs: self.messages.append(message),
        }
        self.namespace.update(install_account_runtime(self.namespace))
        self.state = {
            "state_load_error": False,
            "positions": {"KOR": None, "USA": None},
            "pending_orders": {"KOR": None, "USA": None},
        }

    def test_auto_off_skips_startup_adoption_without_a_verified_balance_snapshot(self):
        self.auto_off = True
        self.namespace["BALANCE_CACHE"]["USA"]["timestamp"] = 0.0
        adopt = self.namespace["_account_adopt_startup_strategy_holding"]
        self.assertFalse(adopt("USA", self.state, self.now))
        self.assertIsNone(self.state["positions"]["USA"])
        self.assertEqual(self.saves, [])
        self.assertEqual(self.logs, [])
        self.assertEqual(self.messages, [])

    def test_existing_usa_position_is_imported_with_exact_quantity_and_average_cost(self):
        adopt = self.namespace["_account_adopt_startup_strategy_holding"]
        self.assertTrue(adopt("USA", self.state, self.now))
        position = self.state["positions"]["USA"]
        self.assertEqual(position["ticker"], "SOXL")
        self.assertEqual(position["direction"], "BULLISH")
        self.assertEqual(position["qty"], 7)
        self.assertEqual(position["entry_price"], 31.25)
        self.assertTrue(position["account_adopted_startup"])
        self.assertEqual(len(self.saves), 1)
        self.assertTrue(any("신규 매수·매도 주문은 제출하지 않았습니다" in item for item in self.messages))

    def test_existing_kor_inverse_is_imported_as_bearish_with_original_cost_basis(self):
        self.assertTrue(self.namespace["_account_adopt_startup_strategy_holding"]("KOR", self.state, self.now))
        position = self.state["positions"]["KOR"]
        self.assertEqual(position["ticker"], "114800")
        self.assertEqual(position["direction"], "BEARISH")
        self.assertEqual(position["qty"], 12)
        self.assertEqual(position["entry_price"], 4250.0)

    def test_existing_ledger_or_pending_order_is_never_overwritten(self):
        self.state["positions"]["USA"] = {"ticker": "SOXS", "qty": 3, "entry_price": 44.0}
        self.assertFalse(self.namespace["_account_adopt_startup_strategy_holding"]("USA", self.state, self.now))
        self.assertEqual(self.state["positions"]["USA"]["ticker"], "SOXS")
        self.assertEqual(self.saves, [])
        self.state["positions"]["USA"] = None
        self.state["pending_orders"]["USA"] = {"side": "BUY", "ticker": "SOXL"}
        self.assertFalse(self.namespace["_account_adopt_startup_strategy_holding"]("USA", self.state, self.now))
        self.assertEqual(self.saves, [])

    def test_both_long_and_inverse_holdings_block_adoption_and_new_entries(self):
        self.holdings["USA"]["SOXS"] = {"qty": 2, "avg_price": 45.0}
        self.assertFalse(self.namespace["_account_adopt_startup_strategy_holding"]("USA", self.state, self.now))
        self.assertIsNone(self.state["positions"]["USA"])
        self.assertEqual(self.namespace["LIVE_CONFIG"]["_ACCOUNT_ADOPTION_BLOCKS"]["USA"]["reason"], "LONG_AND_INVERSE_BOTH_HELD")

    def test_manual_tracked_usa_holding_is_reconciled_by_strategy_direction(self):
        self.manual_state["positions"]["SOXL"] = {"mode": "USA", "qty": 7}
        self.namespace["MANUAL_PROTECTED_TICKERS"].add("SOXL")
        self.assertTrue(self.namespace["_account_adopt_startup_strategy_holding"]("USA", self.state, self.now))
        position = self.state["positions"]["USA"]
        self.assertEqual(position["ticker"], "SOXL")
        self.assertEqual(position["qty"], 7)
        self.assertTrue(position["account_adopted"])
        self.assertNotIn("USA", self.namespace["LIVE_CONFIG"].get("_ACCOUNT_ADOPTION_BLOCKS", {}))

    def test_missing_average_cost_does_not_create_a_fictitious_entry_price(self):
        self.holdings["USA"]["SOXL"]["avg_price"] = 0
        self.assertFalse(self.namespace["_account_adopt_startup_strategy_holding"]("USA", self.state, self.now))
        self.assertEqual(self.namespace["LIVE_CONFIG"]["_ACCOUNT_ADOPTION_BLOCKS"]["USA"]["reason"], "AVERAGE_COST_UNVERIFIED")

    def test_stale_balance_never_adopts(self):
        self.namespace["BALANCE_CACHE"]["USA"]["timestamp"] = time.time() - 120
        self.assertFalse(self.namespace["_account_adopt_startup_strategy_holding"]("USA", self.state, self.now))
        self.assertIsNone(self.state["positions"]["USA"])
        self.assertEqual(self.saves, [])

    def test_poller_and_regime_reconcile_before_new_entry(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        server = (root / "server.py").read_text(encoding="utf-8")
        regime = (root / "market_regime_runtime.py").read_text(encoding="utf-8")
        telegram = (root / "telegram_commands_runtime.py").read_text(encoding="utf-8")
        account = (root / "account_runtime.py").read_text(encoding="utf-8")
        poll_start = server.index("def _decision_engine_poll_positions(")
        poll_end = server.index("def _market_close_liquidation_tick(", poll_start)
        poll = server[poll_start:poll_end]
        self.assertLess(poll.index("_account_adopt_startup_strategy_holding(mode, state, now_kst)"), poll.index('position = (state.get("positions") or {}).get(mode)'))
        apply_start = regime.index("def _market_regime_apply_direction(")
        apply_end = regime.index("def _market_regime_kor_result(", apply_start)
        apply_block = regime[apply_start:apply_end]
        self.assertIn("_account_adopt_startup_strategy_holding", apply_block)
        self.assertIn("_ACCOUNT_ADOPTION_BLOCKS", apply_block)
        self.assertIn("다른 시장 [{other_mode}] 보유", telegram)
        self.assertIn("DECISION_ENGINE_USA_BALANCE_NOT_VERIFIED", account)
        self.assertIn("KIS 잔고 미확인/오래된 스냅샷", account)
        guard_tokens = (
            "is_observation_mode()",
            "not _manual_kis_access_active()",
            "not _readonly_kis_balance_access_active()",
        )
        guard_positions = [account.index(token) for token in guard_tokens]
        self.assertEqual(guard_positions, sorted(guard_positions))
        self.assertIn("현재 선택 모드: {mode} | 대상 종목: {ticker}", telegram)
        self.assertIn("/mode usa 후 /bu", telegram)


if __name__ == "__main__":
    unittest.main()
