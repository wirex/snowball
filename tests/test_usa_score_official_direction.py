"""Regression tests for the shared KOR/USA engine and USA reference scoring."""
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
from common_pattern_engine import ENGINE_ID, PROFILES, PRIORITY, VERSION as COMMON_VERSION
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


class CommonPatternOfficialDirectionTests(unittest.TestCase):
    def test_official_usa_direction_uses_six_weighted_etf_inputs(self):
        self.assertEqual(SIMPLE_US_WEIGHTS, EXPECTED_WEIGHTS)
        self.assertEqual(USA_DIRECTION_WEIGHTS, EXPECTED_WEIGHTS)
        self.assertEqual(USA_ADAPTIVE_BASE_PROFILE["etf_weights"], EXPECTED_WEIGHTS)
        self.assertAlmostEqual(sum(EXPECTED_WEIGHTS.values()), 100.0)

    def test_official_usa_score_blend_and_direction_thresholds_remain_unchanged(self):
        self.assertAlmostEqual(TREND_WEIGHT, 0.60)
        self.assertAlmostEqual(MOMENTUM_WEIGHT, 0.40)
        self.assertEqual(BULLISH_THRESHOLD, 10.0)
        self.assertEqual(BEARISH_THRESHOLD, -10.0)

    def test_core_runtime_versions_match_executable_release(self):
        self.assertEqual(
            {DECISION_VERSION, FORECAST_VERSION, REGIME_VERSION, COMMON_VERSION},
            {"12.19.02"},
        )
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('VERSION = "12.19.02"', server)
        self.assertIn("# Version: 12.19.02", server)
        self.assertEqual(ENGINE_ID, "COMMON_PATTERN_ENGINE_V1")
        self.assertEqual(PROFILES["KOR"]["symbol"], "069500")
        self.assertEqual(PROFILES["USA"]["symbol"], "SOXL")
        self.assertEqual(PRIORITY["RAPID_MOVE"], 100)

    def test_kor_uses_common_engine_while_usa_uses_consensus_with_structure_diagnostics(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        kor_start = runtime.index("def _market_regime_kor_result(")
        kor_end = runtime.index("def _market_regime_kor_tick(", kor_start)
        kor_result = runtime[kor_start:kor_end]
        usa_start = runtime.index("def _market_regime_usa_tick(")
        usa_end = runtime.index("\ndef usa_market_regime_thread(", usa_start)
        usa_tick = runtime[usa_start:usa_end]
        self.assertIn('_market_regime_common_pattern_snapshot(\n        "KOR"', kor_result)
        self.assertIn('_market_regime_common_pattern_snapshot(\n        "USA"', usa_tick)
        self.assertIn('_market_regime_common_pattern_direction_fields(', usa_tick)
        self.assertIn('"etf_score_reference_only": False', usa_tick)
        self.assertIn("evaluate_usa_entry_risk(", usa_tick)
        self.assertIn('_market_regime_apply_direction("USA", result', usa_tick)
        self.assertNotIn('_usa_pattern_detect_v1("SOXL"', usa_tick)
        self.assertNotIn('result["direction_source"] = "USA_ETF_SCORE_V1"', usa_tick)


    def test_startup_notice_documents_usa_consensus_authority_and_market_targets(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_startup_direction_notice(")
        end = runtime.index("\ndef _market_regime_publish_status(", start)
        startup = runtime[start:end]
        self.assertIn("COMMON_PATTERN_ENGINE_V1", startup)
        self.assertIn("KODEX 200 069500 완료 1분봉", startup)
        self.assertIn("BULLISH=SOXL 매수", startup)
        self.assertIn("BEARISH=SOXS 매수", startup)
        self.assertIn("최종 매매신호: 🟡WAIT", startup)


if __name__ == "__main__":
    unittest.main()

[executed on device: Minion-2.local (d1dbae32-33e0-4961-956a-171b60460776)]