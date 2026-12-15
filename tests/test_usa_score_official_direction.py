"""Regression tests for USA SOXL pattern authority and six-ETF reference scoring."""
from pathlib import Path
import unittest

from adaptive_weight_runtime import USA_ADAPTIVE_BASE_PROFILE
from decision_engine import VERSION as DECISION_VERSION
from forecast_engine import (
    BULLISH_THRESHOLD,
    BEARISH_THRESHOLD,
    MOMENTUM_WEIGHT,
    SIMPLE_US_WEIGHTS,
    TREND_WEIGHT,
    USA_DIRECTION_WEIGHTS,
)
from market_regime_runtime import VERSION as REGIME_VERSION
from forecast_engine import VERSION as FORECAST_VERSION

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_WEIGHTS = {
    "SOXX": 40.0,
    "VIXY": 25.0,
    "QQQ": 20.0,
    "USO": 5.0,
    "IEF": 5.0,
    "UUP": 5.0,
}


class UsaPatternOfficialDirectionTests(unittest.TestCase):
    def test_six_etf_weights_remain_reference_context_only(self):
        self.assertEqual(SIMPLE_US_WEIGHTS, EXPECTED_WEIGHTS)
        self.assertEqual(USA_DIRECTION_WEIGHTS, EXPECTED_WEIGHTS)
        self.assertEqual(USA_ADAPTIVE_BASE_PROFILE["etf_weights"], EXPECTED_WEIGHTS)
        self.assertAlmostEqual(sum(EXPECTED_WEIGHTS.values()), 100.0)

    def test_six_etf_reference_blend_and_thresholds_remain_unchanged(self):
        self.assertAlmostEqual(TREND_WEIGHT, 0.60)
        self.assertAlmostEqual(MOMENTUM_WEIGHT, 0.40)
        self.assertEqual(BULLISH_THRESHOLD, 10.0)
        self.assertEqual(BEARISH_THRESHOLD, -10.0)

    def test_core_runtime_versions_match_executable_release(self):
        self.assertEqual(
            {DECISION_VERSION, FORECAST_VERSION, REGIME_VERSION},
            {"12.15.25"},
        )
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('VERSION = "12.15.25"', server)
        self.assertIn("# Version: 12.15.25", server)

    def test_usa_tick_uses_soxl_pattern_as_the_only_official_direction(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_tick(")
        end = runtime.index("\ndef usa_market_regime_thread(", start)
        tick = runtime[start:end]
        self.assertIn('DECISION_ENGINE.evaluate_minute(\n        "USA"', tick)
        self.assertIn('_usa_pattern_detect_v1("SOXL"', tick)
        self.assertIn('"direction_source": "PATTERN_DETECT_V1"', tick)
        self.assertIn('"direction": final_direction', tick)
        self.assertIn('"final_trade_signal": final_direction', tick)
        self.assertIn('"etf_score_reference_only": True', tick)
        self.assertIn('_market_regime_apply_direction("USA", result', tick)
        self.assertNotIn('result["direction_source"] = "USA_ETF_SCORE_V1"', tick)
        self.assertNotIn("_market_regime_usa_vertex_detection_snapshot(", tick)
        self.assertNotIn("_market_regime_usa_steady_trend_reversal_direction_result(result)", tick)

    def test_startup_notice_documents_pattern_authority_and_order_targets(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_startup_direction_notice(")
        end = runtime.index("\ndef _market_regime_publish_status(", start)
        startup = runtime[start:end]
        self.assertIn("PATTERN DETECTION ENGINE", startup)
        self.assertIn("SOXL 좌측 시작 피봇 추세", startup)
        self.assertIn("6개 ETF 종합 점수는 참고값", startup)
        self.assertIn("BULLISH=SOXL 매수", startup)
        self.assertIn("BEARISH=SOXS 매수", startup)
        self.assertIn("최종 매매신호: 🟡WAIT", startup)


if __name__ == "__main__":
    unittest.main()
