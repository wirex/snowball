import copy
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from adaptive_weight_runtime import (
    USA_ADAPTIVE_BASE_PROFILE,
    install_adaptive_weight_runtime,
)


class AdaptiveWeightRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "adaptive_weights.sqlite3")
        self.namespace = {"USA_ADAPTIVE_WEIGHTS_DB_PATH": self.db_path}
        self.installed = install_adaptive_weight_runtime(self.namespace)
        self.namespace.update(self.installed)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_api_key_pool_reads_all_three_config_keys_before_environment_fallback(self):
        self.namespace["CONFIG"] = {
            "GEMINI_API_KEY": "config-key-1",
            "GEMINI_API_KEY2": "config-key-2",
            "GEMINI_API_KEY3": "config-key-3",
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": "env-key"}, clear=True):
            self.assertEqual(
                self.installed["_adaptive_weights_api_keys"](),
                ["config-key-1", "config-key-2", "config-key-3", "env-key"],
            )
            self.assertEqual(
                self.installed["_adaptive_weights_api_key"](),
                "config-key-1",
            )

    def test_api_key_uses_environment_only_as_a_fallback(self):
        with patch.dict(os.environ, {
            "GEMINI_API_KEY": "test-key-from-env",
            "GEMINI_API_KEY2": "test-key-from-env-2",
        }, clear=True):
            self.assertEqual(
                self.installed["_adaptive_weights_api_keys"](),
                ["test-key-from-env", "test-key-from-env-2"],
            )

    def test_gemini_key_fallback_uses_next_key_after_quota_error(self):
        attempted = []

        def fake_call(api_key, model, context, validation):
            attempted.append(api_key)
            if api_key == "key-1":
                raise RuntimeError("Gemini HTTP 429")
            return {"used_key": api_key}

        self.namespace["_adaptive_weights_call_gemini"] = fake_call
        result = self.installed["_adaptive_weights_call_gemini_with_key_fallback"](
            ["key-1", "key-2", "key-3"], "model", {}, {}, start_index=0,
        )
        self.assertEqual(attempted, ["key-1", "key-2"])
        self.assertEqual(result, {"used_key": "key-2"})

    def test_gemini_key_rotation_changes_first_key_for_daily_distribution(self):
        attempted = []

        def fake_call(api_key, model, context, validation):
            attempted.append(api_key)
            return {"used_key": api_key}

        self.namespace["_adaptive_weights_call_gemini"] = fake_call
        result = self.installed["_adaptive_weights_call_gemini_with_key_fallback"](
            ["key-1", "key-2", "key-3"], "model", {}, {}, start_index=1,
        )
        self.assertEqual(attempted, ["key-2"])
        self.assertEqual(result, {"used_key": "key-2"})

    def test_shadow_evidence_gate_requires_minimum_days_and_paired_samples(self):
        ready = self.installed["_adaptive_weights_shadow_evidence_ready"]
        insufficient = {
            "market_days": 4,
            "resolved_samples": 500,
            "baseline": {"directional_samples": 250},
            "adaptive": {"directional_samples": 250},
        }
        sufficient = {
            "market_days": 5,
            "resolved_samples": 100,
            "baseline": {"directional_samples": 30},
            "adaptive": {"directional_samples": 30},
        }
        self.assertFalse(ready(insufficient))
        self.assertFalse(ready({**sufficient, "resolved_samples": 99}))
        self.assertFalse(ready({**sufficient, "adaptive": {"directional_samples": 29}}))
        self.assertTrue(ready(sufficient))

    def test_daily_runner_saves_baseline_shadow_profile_without_gemini_during_warmup(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        saved = {}
        self.namespace["_adaptive_weights_hourly_record"] = lambda run_key: None
        self.namespace["_adaptive_weights_collect_context"] = lambda now_ts: ({"tickers": {}}, "")
        self.namespace["_adaptive_weights_shadow_summary"] = lambda days=20: {
            "market_days": 1,
            "resolved_samples": 12,
            "baseline": {"directional_samples": 10},
            "adaptive": {"directional_samples": 10},
        }
        self.namespace["_adaptive_weights_api_keys"] = lambda: (_ for _ in ()).throw(
            AssertionError("Gemini key lookup must not run during baseline warm-up")
        )
        self.namespace["_adaptive_weights_save_hourly"] = (
            lambda market_date, slot_index, slot_kst, status, **kwargs: saved.update(
                {"market_date": market_date, "slot_index": slot_index,
                 "slot_kst": slot_kst, "status": status, **kwargs}
            ) or True
        )
        self.namespace["log_to_file"] = lambda message: None

        result = self.installed["_adaptive_weights_run_daily"](
            now_kst=datetime(2026, 12, 7, 19, 0, tzinfo=ZoneInfo("Asia/Seoul")),
        )
        self.assertTrue(result)
        self.assertEqual(saved["status"], "SHADOW")
        self.assertEqual(saved["model"], "BASELINE_WARMUP")
        self.assertEqual(saved["profile"], USA_ADAPTIVE_BASE_PROFILE)
        self.assertEqual(saved["slot_kst"], "19:00")
        self.assertEqual(saved["context"]["evaluation_slot"]["slot_number"], 1)
        self.assertEqual(saved["context"]["evaluation_slot"]["total_daily_slots"], 10)

    def test_prompt_has_strict_shadow_evidence_gate_and_baseline_fallback(self):
        validation = {
            "market_days": 2,
            "resolved_samples": 25,
            "baseline": {"directional_samples": 20},
            "adaptive": {"directional_samples": 18},
        }
        prompt = self.installed["_adaptive_weights_build_prompt"](
            {"tickers": {}}, validation,
        )
        gate = prompt["analysis_protocol"]["step_4_evidence_gate"]
        self.assertEqual(gate["minimum_market_days"], 5)
        self.assertEqual(gate["minimum_resolved_samples"], 100)
        self.assertEqual(gate["minimum_directional_samples_per_method"], 30)
        self.assertIn("exact base_profile unchanged", gate["rule"])
        self.assertEqual(prompt["recent_shadow_validation"], validation)

    def test_prompt_allows_a_small_first_experiment_when_baseline_and_adaptive_are_tied(self):
        prompt = self.installed["_adaptive_weights_build_prompt"]({}, {})
        protocol = prompt["analysis_protocol"]
        comparison = " ".join(protocol["step_3_shadow_comparison"])
        decisions = " ".join(protocol["step_5_weight_decision"])
        self.assertIn("untested starting point", comparison)
        self.assertIn("first conservative experiment is allowed", decisions)
        self.assertIn("no more than 1 percentage point", decisions)
        self.assertIn("exploratory shadow candidate", decisions)

    def test_prompt_explains_inverse_and_slow_context_factor_semantics(self):
        prompt = self.installed["_adaptive_weights_build_prompt"]({}, {})
        semantics = prompt["analysis_protocol"]["step_2_factor_semantics"]
        combined = " ".join(semantics)
        self.assertIn("VIXY, USO, and UUP are inverse-scored", combined)
        self.assertIn("IEF and UUP are slow macro context factors", combined)
        self.assertIn("per-factor ablation tests", " ".join(
            prompt["analysis_protocol"]["step_5_weight_decision"]
        ))

    def valid_candidate(self):
        return {
            "etf_weights": {
                "QQQ": 26.0, "SOXX": 36.0, "VIXY": 14.0,
                "USO": 6.0, "IEF": 9.0, "UUP": 9.0,
            },
            "trend_momentum_weights": {"trend": 55.0, "momentum": 45.0},
            "momentum_horizon_weights": {"1m": 25.0, "5m": 45.0, "15m": 30.0},
        }

    def test_default_profile_is_well_formed_and_totals_one_hundred(self):
        profile = copy.deepcopy(USA_ADAPTIVE_BASE_PROFILE)
        self.assertEqual(sum(profile["etf_weights"].values()), 100.0)
        self.assertEqual(sum(profile["trend_momentum_weights"].values()), 100.0)
        self.assertEqual(sum(profile["momentum_horizon_weights"].values()), 100.0)

    def test_candidate_within_daily_limits_is_accepted(self):
        candidate, error = self.installed["_adaptive_weights_validate_profile"](
            self.valid_candidate()
        )
        self.assertEqual(error, "")
        self.assertEqual(candidate["etf_weights"]["SOXX"], 36.0)
        self.assertEqual(candidate["trend_momentum_weights"]["momentum"], 45.0)

    def test_candidate_over_daily_etf_limit_is_rejected(self):
        candidate = self.valid_candidate()
        candidate["etf_weights"]["SOXX"] = 39.0
        candidate["etf_weights"]["QQQ"] = 25.0
        candidate["etf_weights"]["VIXY"] = 15.0
        candidate["etf_weights"]["USO"] = 5.0
        candidate["etf_weights"]["IEF"] = 10.0
        candidate["etf_weights"]["UUP"] = 6.0
        accepted, error = self.installed["_adaptive_weights_validate_profile"](candidate)
        self.assertIsNone(accepted)
        self.assertIn("기준 대비 시간별 후보 변경 한도 초과", error)

    def test_candidate_with_wrong_section_total_is_rejected(self):
        candidate = self.valid_candidate()
        candidate["momentum_horizon_weights"]["1m"] = 24.0
        accepted, error = self.installed["_adaptive_weights_validate_profile"](candidate)
        self.assertIsNone(accepted)
        self.assertIn("합계", error)

    def test_hourly_profile_records_are_saved_independently_and_latest_is_selected(self):
        save = self.installed["_adaptive_weights_save_hourly"]
        record = self.installed["_adaptive_weights_hourly_record"]
        latest = self.installed["_adaptive_weights_latest_hourly_record"]
        profile_for_day = self.installed["_adaptive_weights_profile_for_day"]
        early = self.valid_candidate()
        late = copy.deepcopy(USA_ADAPTIVE_BASE_PROFILE)
        late["etf_weights"]["QQQ"] = 24.0
        late["etf_weights"]["SOXX"] = 36.0

        save("2026-12-07", 0, "19:00", "SHADOW", profile=early, reason="first hour")
        save("2026-12-07", 1, "20:00", "SHADOW", profile=late, reason="second hour")

        self.assertEqual(record("2026-12-07:19:00")["profile"], early)
        self.assertEqual(record("2026-12-07:20:00")["profile"], late)
        self.assertEqual(latest("2026-12-07")["slot_kst"], "20:00")
        self.assertEqual(profile_for_day("2026-12-07"), late)

    def test_hourly_slot_mapping_is_exactly_ten_hours_from_19_to_04(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        slot_info = self.installed["_adaptive_weights_slot_info"]
        tz = ZoneInfo("Asia/Seoul")
        expected = [
            (19, 0, "19:00"), (20, 1, "20:00"), (21, 2, "21:00"),
            (22, 3, "22:00"), (23, 4, "23:00"),
            (0, 5, "00:00"), (1, 6, "01:00"), (2, 7, "02:00"),
            (3, 8, "03:00"), (4, 9, "04:00"),
        ]
        for hour, index, label in expected:
            result = slot_info(datetime(2026, 12, 7 if hour >= 21 else 8, hour, 0, tzinfo=tz))
            self.assertEqual(result["slot_index"], index)
            self.assertEqual(result["slot_kst"], label)
        self.assertIsNone(slot_info(datetime(2026, 12, 8, 7, 0, tzinfo=tz)))
        self.assertIsNone(slot_info(datetime(2026, 12, 8, 18, 0, tzinfo=tz)))

    def test_only_shadow_profiles_are_returned_for_parallel_scoring(self):
        save = self.installed["_adaptive_weights_save_daily"]
        profile_for_day = self.installed["_adaptive_weights_profile_for_day"]
        candidate = self.valid_candidate()
        save("2026-12-07", "SHADOW", profile=candidate, reason="test candidate")
        self.assertEqual(profile_for_day("2026-12-07"), candidate)

        save("2026-12-08", "INVALID_PROPOSAL", profile=candidate)
        self.assertIsNone(profile_for_day("2026-12-08"))

    def test_shadow_outcome_summary_compares_baseline_and_adaptive_predictions(self):
        record = self.installed["_adaptive_weights_record_shadow"]
        resolve = self.installed["_adaptive_weights_resolve_shadow_outcomes"]
        summary = self.installed["_adaptive_weights_shadow_summary"]
        snapshot = {"SOXX": {"timestamp": 1000.0, "last": 100.0}}
        self.assertTrue(record(
            "2026-12-07",
            "bar-1",
            {"score": 15.0, "direction": "BULLISH"},
            {"score": -15.0, "direction": "BEARISH"},
            snapshot,
        ))
        # A different ETF refresh must not duplicate the same SOXX 1m label.
        self.assertTrue(record(
            "2026-12-07",
            "bar-2",
            {"score": 20.0, "direction": "BULLISH"},
            {"score": -10.0, "direction": "BEARISH"},
            snapshot,
        ))
        resolved = resolve([
            {"timestamp": 1000.0, "close": 100.0},
            {"timestamp": 1900.0, "close": 101.0},
        ])
        self.assertEqual(resolved, 1)

        result = summary(days=20)
        self.assertEqual(result["market_days"], 1)
        self.assertEqual(result["resolved_samples"], 1)
        self.assertEqual(result["baseline"]["accuracy_pct"], 100.0)
        self.assertEqual(result["adaptive"]["accuracy_pct"], 0.0)
        self.assertEqual(result["baseline"]["directional_coverage_pct"], 100.0)
        self.assertEqual(result["adaptive"]["directional_coverage_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
