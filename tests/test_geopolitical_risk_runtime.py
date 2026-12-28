"""Tests for the read-only geopolitical risk alert runtime."""
import json
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import geopolitical_risk_runtime as runtime


class GeopoliticalRiskRuntimeTests(unittest.TestCase):
    def test_version_and_schedule(self):
        self.assertEqual(runtime.VERSION, "12.28.02")
        self.assertEqual(runtime.GEOPOLITICAL_RISK_KST_HOURS, (2, 5, 8, 11, 14, 17, 20, 23))

    def test_prompt_uses_search_and_does_not_make_direction_decisions(self):
        now = datetime(2026, 12, 28, 18, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        prompt = runtime._geopolitical_risk_prompt(now)
        self.assertIn("Google Search", prompt)
        self.assertIn("risk_level", prompt)
        self.assertIn("market_channels", prompt)
        self.assertNotIn("BULLISH", prompt)
        self.assertNotIn("BEARISH", prompt)

    def test_parser_accepts_grounded_risk_json_and_filters_invalid_urls(self):
        result = runtime._geopolitical_risk_parse(json.dumps({
            "risk_level": "HIGH",
            "headline": "Verified escalation",
            "summary": "확인된 사실과 시장 영향.",
            "confidence": 88,
            "market_channels": ["에너지", "위험 회피"],
            "source_urls": ["https://example.com/story", "javascript:bad"],
        }))
        self.assertEqual(result["risk_level"], "HIGH")
        self.assertEqual(result["confidence"], 88)
        self.assertEqual(result["source_urls"], ["https://example.com/story"])

    def test_parser_rejects_unknown_risk_level(self):
        with self.assertRaises(ValueError):
            runtime._geopolitical_risk_parse('{"risk_level":"BUY"}')

    def test_alert_requires_confidence_and_sources_and_deduplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            state_path = os.path.join(directory, "state.json")
            result = {
                "risk_level": "HIGH", "headline": "Test escalation",
                "confidence": 90, "source_urls": ["https://example.com"],
            }
            now = datetime(2026, 12, 28, 18, 0, tzinfo=ZoneInfo("Asia/Seoul"))
            with patch.object(runtime, "_geopolitical_risk_state_path", return_value=state_path):
                self.assertTrue(runtime._geopolitical_risk_claim_alert(result, now))
                self.assertFalse(runtime._geopolitical_risk_claim_alert(result, now))
                weak = dict(result, confidence=40)
                self.assertFalse(runtime._geopolitical_risk_claim_alert(weak, now))
                self.assertTrue(os.path.exists(state_path))

    def test_low_risk_never_claims_alert(self):
        result = {
            "risk_level": "LOW", "headline": "Routine statement",
            "confidence": 99, "source_urls": ["https://example.com"],
        }
        self.assertFalse(runtime._geopolitical_risk_claim_alert(result))


if __name__ == "__main__":
    unittest.main()
