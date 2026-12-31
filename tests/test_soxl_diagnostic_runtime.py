"""Tests for observer-only SOXL diagnostics and delayed outcome labels."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from soxl_diagnostic_runtime import (
    ENGINE_ID,
    VERSION,
    _reset_diagnostic_state_for_tests,
    observe_soxl_diagnostic,
)
from market_regime_runtime import install_market_regime_runtime

ROOT = Path(__file__).resolve().parents[1]
REGIME_RUNTIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
DIAGNOSTIC_RUNTIME = (ROOT / "soxl_diagnostic_runtime.py").read_text(encoding="utf-8")


def make_bars(count=30, start=1_800_000_000, change_pct=0.02, initial=100.0):
    rows = []
    price = initial
    for index in range(count):
        previous = price
        price *= 1.0 + change_pct / 100.0
        rows.append({
            "timestamp": float(start + index * 60),
            "open": previous,
            "high": max(previous, price) * 1.0002,
            "low": min(previous, price) * 0.9998,
            "close": price,
            "volume": 1000.0 + index,
        })
    return rows


def official_result(direction="BULLISH", status="READY", event=False):
    return {
        "direction_algorithm": "COMMON_PATTERN_ENGINE_V1",
        "final_trade_signal": direction,
        "direction": direction,
        "status": status,
        "signal_event": event,
        "entry_allowed": event,
        "reason": "test official direction",
        "data_key": "test-source",
    }


def evaluation(direction="BULLISH", selected="TREND_30M", patterns=None):
    return {
        "engine_id": "COMMON_PATTERN_ENGINE_V1",
        "status": "READY",
        "direction": direction,
        "candidate_direction": direction,
        "selected_pattern": selected,
        "coordinator_status": "SIGNAL_ACCEPTED",
        "event": True,
        "reason": "test engine reason",
        "patterns": patterns if patterns is not None else [
            {
                "pattern_id": "RAPID_MOVE", "direction": "WAIT",
                "valid": True, "confirmed": False, "reason": "급등락 기준 미도달",
                "moves": {1: 0.02, 2: 0.04, 3: 0.06},
            },
            {
                "pattern_id": "CLASSIC_PATTERN", "direction": "WAIT",
                "valid": True, "reason": "확정 패턴 없음",
            },
            {
                "pattern_id": "PIVOT_STRUCTURE", "direction": "BULLISH",
                "valid": True, "high_trend": "BULLISH", "low_trend": "BULLISH",
                "trend_bias": "BULLISH", "high_pivots": [], "low_pivots": [],
                "reason": "피봇 상승",
            },
            {
                "pattern_id": "TREND_30M", "direction": "BULLISH",
                "valid": True, "slope_30m_pct": 0.08, "reason": "30분 기울기 상승",
            },
            {
                "pattern_id": "COUNTERTREND_15M", "direction": "WAIT",
                "valid": True, "change_15m_pct": 0.10, "reason": "15분 관찰",
            },
        ],
    }


class SoxlDiagnosticRuntimeTests(unittest.TestCase):
    def setUp(self):
        _reset_diagnostic_state_for_tests()
        self.temp_dir = TemporaryDirectory()

    def tearDown(self):
        _reset_diagnostic_state_for_tests()
        self.temp_dir.cleanup()

    def read_records(self, folder):
        files = list(Path(folder).rglob("soxl_*.jsonl"))
        self.assertEqual(len(files), 1)
        return [json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines()]

    def test_installer_exports_observer_into_rebound_server_namespace(self):
        namespace = {}
        bindings = install_market_regime_runtime(namespace)
        self.assertIs(namespace["observe_soxl_diagnostic"], observe_soxl_diagnostic)
        self.assertEqual(namespace["SOXL_DIAGNOSTIC_VERSION"], VERSION)
        self.assertIs(bindings["_market_regime_usa_tick"].__globals__, namespace)

    def test_installer_exports_stale_usa_flip_canceller_into_rebound_namespace(self):
        namespace = {}
        bindings = install_market_regime_runtime(namespace)
        helper = bindings.get("_market_regime_cancel_stale_usa_pending_flip")
        self.assertTrue(callable(helper))
        self.assertIs(helper.__globals__, namespace)

    def test_usa_timing_diagnostics_use_bos_only_labels(self):
        self.assertNotIn("ETF_PRIMARY_ENGINE", REGIME_RUNTIME)
        self.assertIn('"NOT_USED_BY_BOS_ONLY_ENGINE"', REGIME_RUNTIME)
        self.assertIn("or 'BOS_ONLY'", REGIME_RUNTIME)
        self.assertIn("ema_diagnostic=3m", REGIME_RUNTIME)

    def test_runtime_observer_is_inside_usa_path_and_not_a_signal_publisher(self):
        usa_start = REGIME_RUNTIME.index("def _market_regime_usa_tick(")
        observer_at = REGIME_RUNTIME.index("observe_soxl_diagnostic(", usa_start)
        publisher_at = REGIME_RUNTIME.index("publish_started = time.perf_counter()", observer_at)
        self.assertLess(usa_start, observer_at)
        self.assertLess(observer_at, publisher_at)
        observer_block = REGIME_RUNTIME[observer_at:publisher_at]
        self.assertIn("common_bars_1m", observer_block)
        self.assertIn("common_evaluation", observer_block)
        self.assertIn("log_dir=globals().get(\"LOG_DIR\")", observer_block)
        installer = REGIME_RUNTIME[REGIME_RUNTIME.index("def install_market_regime_runtime("):]
        self.assertIn("namespace.setdefault(\"SOXL_DIAGNOSTIC_VERSION\", SOXL_DIAGNOSTIC_VERSION)", installer)
        self.assertIn("namespace.setdefault(\"observe_soxl_diagnostic\", observe_soxl_diagnostic)", installer)
        self.assertNotIn("send_telegram_message(", observer_block)
        self.assertNotIn("sheet_writer(", observer_block)
        self.assertNotIn("submit_order(", observer_block)
        self.assertNotIn("run_kis_order(", observer_block)
        for forbidden in (
            "send_telegram_message(",
            "sheet_writer(",
            "submit_order(",
            "run_kis_order(",
        ):
            self.assertNotIn(forbidden, DIAGNOSTIC_RUNTIME)
        self.assertIn('"observer_only": True', DIAGNOSTIC_RUNTIME)
        self.assertIn('"orders_allowed": False', DIAGNOSTIC_RUNTIME)

    def test_records_market_structure_components_and_conflicts(self):
        bars = make_bars(count=40, change_pct=-0.20)
        latest_ts = bars[-1]["timestamp"]
        patterns = [
            {
                "pattern_id": "RAPID_MOVE", "direction": "WAIT",
                "valid": True, "confirmed": False,
                "reason": "급등락 기준 미도달",
            },
            {
                "pattern_id": "PIVOT_STRUCTURE", "direction": "BEARISH",
                "valid": True, "high_trend": "BEARISH", "low_trend": "BEARISH",
                "high_pivots": [
                    {"price": 105.0}, {"price": 104.0}, {"price": 103.0},
                ],
                "low_pivots": [
                    {"price": 100.0}, {"price": 99.0}, {"price": 98.0},
                ],
                "reason": "피봇 하락",
            },
            {
                "pattern_id": "TREND_30M", "direction": "BULLISH",
                "valid": True, "reason": "30분 상승",
            },
            {
                "pattern_id": "COUNTERTREND_15M", "direction": "BEARISH",
                "valid": True, "reason": "15분 하락",
            },
        ]
        result = observe_soxl_diagnostic(
            bars,
            evaluation(patterns=patterns),
            official_result("BULLISH"),
            now_ts=latest_ts + 60,
            log_dir=self.temp_dir.name,
        )
        self.assertTrue(result["written"])
        self.assertTrue(result["should_alert"])
        codes = {item["code"] for item in result["issues"]}
        self.assertIn("OFFICIAL_VS_PIVOT_STRUCTURE", codes)
        self.assertIn("OFFICIAL_VS_15M_COUNTERTREND", codes)
        self.assertIn("SHORT_TERM_PRICE_CONTRADICTION", codes)

        records = self.read_records(self.temp_dir.name)
        snapshot = records[0]
        self.assertEqual(snapshot["diagnostic_engine"], ENGINE_ID)
        self.assertEqual(snapshot["version"], VERSION)
        self.assertEqual(VERSION, "12.30.01")
        self.assertEqual(snapshot["market_structure"]["high_sequence"], "LH")
        self.assertEqual(snapshot["market_structure"]["low_sequence"], "LL")
        self.assertEqual(snapshot["official"]["direction"], "BULLISH")
        self.assertTrue(snapshot["observer_only"])
        self.assertFalse(snapshot["orders_allowed"])

    def test_rapid_threshold_crossing_without_confirmation_is_flagged(self):
        bars = make_bars(count=8, change_pct=0.0)
        bars[-1]["close"] = bars[-2]["close"] * 1.011
        bars[-1]["high"] = bars[-1]["close"]
        bars[-1]["low"] = bars[-2]["close"]
        latest_ts = bars[-1]["timestamp"]
        result = observe_soxl_diagnostic(
            bars,
            evaluation(direction="WAIT", patterns=[
                {
                    "pattern_id": "RAPID_MOVE", "direction": "WAIT",
                    "valid": True, "confirmed": False,
                    "reason": "엔진 미확정",
                },
            ]),
            official_result("WAIT", status="WAIT"),
            now_ts=latest_ts + 60,
            log_dir=self.temp_dir.name,
        )
        codes = {item["code"] for item in result["issues"]}
        self.assertIn("RAPID_THRESHOLD_NOT_CONFIRMED", codes)

    def test_delayed_forward_outcomes_for_all_horizons_are_recorded(self):
        baseline = make_bars(count=20, change_pct=0.02)
        base_ts = baseline[-1]["timestamp"]
        first = observe_soxl_diagnostic(
            baseline,
            evaluation(),
            official_result("BULLISH", event=True),
            now_ts=base_ts + 60,
            log_dir=self.temp_dir.name,
        )
        self.assertTrue(first["written"])

        future = []
        price = baseline[-1]["close"]
        for index in range(1, 11):
            next_price = price * 1.001
            future.append({
                "timestamp": float(base_ts + index * 60),
                "open": price,
                "high": next_price * 1.0002,
                "low": price * 0.9998,
                "close": next_price,
                "volume": 2000.0,
            })
            price = next_price
        second = observe_soxl_diagnostic(
            baseline + future,
            evaluation(),
            official_result("BULLISH"),
            now_ts=future[-1]["timestamp"] + 60,
            log_dir=self.temp_dir.name,
        )
        records = self.read_records(self.temp_dir.name)
        outcomes = [
            item for item in records
            if item.get("record_type") == "forward_outcome"
            and item.get("source_key") == "test-source"
        ]
        self.assertEqual({item["horizon_minutes"] for item in outcomes}, {1, 3, 5, 10})
        self.assertTrue(all(item["outcome"] == "ALIGNED" for item in outcomes))

    def test_duplicate_snapshot_is_suppressed(self):
        bars = make_bars(count=20)
        latest_ts = bars[-1]["timestamp"]
        first = observe_soxl_diagnostic(
            bars, evaluation(), official_result(),
            now_ts=latest_ts + 60, log_dir=self.temp_dir.name,
        )
        second = observe_soxl_diagnostic(
            bars, evaluation(), official_result(),
            now_ts=latest_ts + 60, log_dir=self.temp_dir.name,
        )
        self.assertTrue(first["written"])
        self.assertFalse(second["written"])
        self.assertEqual(second["reason"], "DUPLICATE_DIAGNOSTIC_SNAPSHOT")

    def test_incomplete_current_minute_is_excluded(self):
        bars = make_bars(count=20)
        latest_ts = bars[-1]["timestamp"]
        result = observe_soxl_diagnostic(
            bars, evaluation(), official_result(),
            now_ts=latest_ts + 30, log_dir=self.temp_dir.name,
        )
        self.assertEqual(result["snapshot"]["latest_completed_1m_timestamp"], bars[-2]["timestamp"])
        self.assertEqual(result["snapshot"]["completed_1m_bar_count"], 19)


if __name__ == "__main__":
    unittest.main()