import importlib.util
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import types
import unittest


SERVER_PATH = Path(__file__).with_name("server.py")


class DummyScheduler:
    def add_job(self, *args, **kwargs):
        pass

    def start(self):
        pass


def install_import_stubs():
    sys.modules.setdefault("numpy", types.ModuleType("numpy"))

    yfinance = types.ModuleType("yfinance")
    yfinance.Ticker = lambda *args, **kwargs: None
    sys.modules.setdefault("yfinance", yfinance)

    apscheduler = types.ModuleType("apscheduler")
    schedulers = types.ModuleType("apscheduler.schedulers")
    background = types.ModuleType("apscheduler.schedulers.background")
    background.BackgroundScheduler = DummyScheduler
    sys.modules.setdefault("apscheduler", apscheduler)
    sys.modules.setdefault("apscheduler.schedulers", schedulers)
    sys.modules.setdefault("apscheduler.schedulers.background", background)


def load_server_module(db_path):
    install_import_stubs()
    os.environ["TRADING_DB_PATH"] = str(db_path)

    spec = importlib.util.spec_from_file_location("server_under_test", SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["server_under_test"] = module
    spec.loader.exec_module(module)
    return module


class NewsSignalFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db_path = Path(cls.tmpdir.name) / "trading_state.db"
        cls.server = load_server_module(cls.db_path)
        cls.client = cls.server.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.tmpdir.cleanup()

    def setUp(self):
        self.sent_telegrams = []
        self.sell_orders = []
        self.buy_orders = []

        self.server.send_telegram = self.sent_telegrams.append
        self.server.get_current_price = lambda code, market, exchange=None: 110.0
        self.server.get_volatility_breakout_target = lambda code, market, current_price, k=0.5: 100.0
        self.server.get_hantu_krw_balance = lambda: 1_000_000.0
        self.server.get_hantu_holding_quantity = lambda code: 0
        self.server.is_market_open = lambda market: True
        self.server.is_trading_enabled = lambda: True
        self.server.ACCOUNT_SYNC_ENABLED = False
        self.server.hantu_buy_market = self.record_buy
        self.server.hantu_sell_market = self.record_sell

        for info in self.server.portfolio.values():
            info["sentiment"] = "NEUTRAL"
            info["confidence"] = "0%"

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM states")
            conn.execute("DELETE FROM news_signals")
            conn.commit()

    def record_buy(self, code, qty):
        self.buy_orders.append((code, qty))
        return {"rt_cd": "0"}

    def record_sell(self, code, qty):
        self.sell_orders.append((code, qty))
        return {"rt_cd": "0"}

    def test_news_signal_stores_sentiment_and_confidence(self):
        response = self.client.post(
            "/news_signal",
            json={"ticker": "NVDA", "sentiment": "POSITIVE", "confidence": "91%"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["matched"], True)
        self.assertEqual(response.json["stock_name"], "NVDA")
        self.assertEqual(self.server.portfolio["NVDA"]["sentiment"], "POSITIVE")
        self.assertEqual(self.server.portfolio["NVDA"]["confidence"], "91%")

    def test_positive_news_allows_display_name_predict_to_enter_tracking(self):
        self.client.post(
            "/news_signal",
            json={"ticker": "NVDA", "sentiment": "POSITIVE", "confidence": "91%"},
        )

        response = self.client.get(
            "/predict",
            query_string={
                "name": "엔비디아(NVDA)",
                "code": "NVDA",
                "market": "US",
                "exchange": "NAS",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "success")
        self.assertEqual(response.json["position"], "AI_TRACKING")

    def test_negative_news_cancels_tracking_before_buy(self):
        self.server.update_stock_state("엔비디아(NVDA)", "AI_TRACKING", lstm_target=110.0)
        self.client.post(
            "/news_signal",
            json={"ticker": "NVDA", "sentiment": "NEGATIVE", "confidence": "85%"},
        )

        response = self.client.get(
            "/predict",
            query_string={
                "name": "엔비디아(NVDA)",
                "code": "NVDA",
                "market": "US",
                "exchange": "NAS",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "reset")
        self.assertEqual(response.json["position"], "CASH")
        self.assertEqual(self.buy_orders, [])

    def test_negative_news_triggers_holding_exit(self):
        self.server.update_stock_state(
            "엔비디아(NVDA)",
            "HOLDING",
            buy_price=100.0,
            lstm_target=120.0,
            peak_price=112.0,
            quantity=7,
        )
        self.client.post(
            "/news_signal",
            json={"ticker": "NVDA", "sentiment": "NEGATIVE", "confidence": "90%"},
        )

        response = self.client.get(
            "/predict",
            query_string={
                "name": "엔비디아(NVDA)",
                "code": "NVDA",
                "market": "US",
                "exchange": "NAS",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "triggered")
        self.assertEqual(response.json["position"], "CASH")
        self.assertEqual(self.sell_orders, [("NVDA", 7)])

    def test_buy_failure_does_not_enter_holding(self):
        self.server.hantu_buy_market = lambda code, qty: {"rt_cd": "1", "msg1": "mock buy failed"}
        self.server.update_stock_state("엔비디아(NVDA)", "AI_TRACKING", lstm_target=110.0)
        self.client.post(
            "/news_signal",
            json={"ticker": "NVDA", "sentiment": "POSITIVE", "confidence": "91%"},
        )

        response = self.client.get(
            "/predict",
            query_string={
                "name": "엔비디아(NVDA)",
                "code": "NVDA",
                "market": "US",
                "exchange": "NAS",
            },
        )

        state = self.server.get_stock_state("엔비디아(NVDA)")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "order_failed")
        self.assertEqual(response.json["position"], "CASH")
        self.assertEqual(state["position"], "CASH")

    def test_expired_positive_news_does_not_allow_tracking(self):
        self.client.post(
            "/news_signal",
            json={"ticker": "NVDA", "sentiment": "POSITIVE", "confidence": "91%"},
        )

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE news_signals SET expires_at=? WHERE code=?",
                (time.time() - 1, "NVDA"),
            )
            conn.commit()

        response = self.client.get(
            "/predict",
            query_string={
                "name": "엔비디아(NVDA)",
                "code": "NVDA",
                "market": "US",
                "exchange": "NAS",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "wait")

    def test_low_confidence_positive_news_does_not_allow_tracking(self):
        self.client.post(
            "/news_signal",
            json={"ticker": "NVDA", "sentiment": "POSITIVE", "confidence": "50%"},
        )

        response = self.client.get(
            "/predict",
            query_string={
                "name": "엔비디아(NVDA)",
                "code": "NVDA",
                "market": "US",
                "exchange": "NAS",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "wait")

    def test_kill_switch_blocks_buy_order(self):
        self.server.is_trading_enabled = lambda: False
        self.server.update_stock_state("엔비디아(NVDA)", "AI_TRACKING", lstm_target=110.0)
        self.client.post(
            "/news_signal",
            json={"ticker": "NVDA", "sentiment": "POSITIVE", "confidence": "91%"},
        )

        response = self.client.get(
            "/predict",
            query_string={
                "name": "엔비디아(NVDA)",
                "code": "NVDA",
                "market": "US",
                "exchange": "NAS",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "blocked")
        self.assertEqual(self.buy_orders, [])

    def test_duplicate_buy_order_is_blocked_by_cooldown(self):
        self.server.record_order_event("엔비디아(NVDA)", "NVDA", "BUY", 1, 100.0)
        self.server.update_stock_state("엔비디아(NVDA)", "AI_TRACKING", lstm_target=110.0)
        self.client.post(
            "/news_signal",
            json={"ticker": "NVDA", "sentiment": "POSITIVE", "confidence": "91%"},
        )

        response = self.client.get(
            "/predict",
            query_string={
                "name": "엔비디아(NVDA)",
                "code": "NVDA",
                "market": "US",
                "exchange": "NAS",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "blocked")
        self.assertEqual(self.buy_orders, [])

    def test_account_sync_cash_to_holding(self):
        self.server.ACCOUNT_SYNC_ENABLED = True
        self.server.get_hantu_holding_quantity = lambda code: 3

        response = self.client.get(
            "/predict",
            query_string={
                "name": "엔비디아(NVDA)",
                "code": "NVDA",
                "market": "US",
                "exchange": "NAS",
            },
        )

        state = self.server.get_stock_state("엔비디아(NVDA)")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["position"], "HOLDING")
        self.assertEqual(state["position"], "HOLDING")
        self.assertEqual(state["quantity"], 3)


if __name__ == "__main__":
    unittest.main()
