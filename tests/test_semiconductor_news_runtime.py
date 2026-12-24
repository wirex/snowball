"""Tests for the same Gemini-only SOXX direction path in /ai and scheduled runs."""
import io
import json
import os
import tempfile
import urllib.error
import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import semiconductor_news_runtime as runtime
from telegram_commands_runtime import install_telegram_commands


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


class SemiconductorNewsRuntimeTests(unittest.TestCase):
    def test_schedule_runs_every_three_hours_starting_at_0500_kst(self):
        hours = runtime.SEMICONDUCTOR_NEWS_KST_HOURS
        self.assertEqual(hours, (5, 8, 11, 14, 17, 20, 23, 2))
        self.assertEqual(hours[0], 5)
        self.assertEqual([(hours[(i + 1) % len(hours)] - hour) % 24 for i, hour in enumerate(hours)], [3] * 8)

    def test_soxx_state_prompt_is_short_and_does_not_use_market_data(self):
        now = datetime(2026, 12, 23, 17, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        prompt = runtime._semiconductor_news_state_prompt(now)
        expected = (
            "Classify SOXX's market direction for today (2026-12-23 KST).\n"
            "If you lack reliable current-day information, return NEUTRAL.\n"
            "Reply with exactly one word: BULLISH, BEARISH, or NEUTRAL."
        )
        self.assertEqual(prompt, expected)
        self.assertNotIn("Do not search", prompt)
        self.assertNotIn("external tools", prompt)
        self.assertNotIn("KIS", prompt)
        self.assertNotIn("SNAPSHOT", prompt)

    def test_soxx_analysis_does_not_read_kis_data_or_pass_market_snapshot(self):
        now = datetime(2026, 12, 23, 17, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        def forbidden_kis(*_args, **_kwargs):
            raise AssertionError("KIS data must not be read by /ai")
        with (
            patch.object(runtime, "_semiconductor_news_api_keys", return_value=["test-key"]),
            patch.object(runtime, "_semiconductor_news_model", return_value="gemini-test"),
            patch.object(runtime, "_semiconductor_news_call_gemini_soxx_state", return_value="BULLISH") as call,
            patch.dict(runtime.__dict__, {"_symbol_market_db_get_snapshot": forbidden_kis}),
        ):
            result = runtime._semiconductor_news_analyze_soxx_state(now)
        self.assertEqual(result[0:2], ("BULLISH", "gemini-test"))
        self.assertEqual(result[2]["source"], "GEMINI_ONLY")
        self.assertEqual(result[2]["data_status"], "NOT_USED")
        self.assertNotIn("KIS", call.call_args.args[2])
        self.assertNotIn("SNAPSHOT", call.call_args.args[2])

    def test_installed_runtime_exports_retry_helpers_and_executes_bound_503_retry(self):
        namespace = {}
        namespace.update(runtime.install_semiconductor_news_runtime(namespace))
        for name in (
            "_semiconductor_news_retry_after_seconds",
            "_semiconductor_news_http_error_detail",
            "_semiconductor_news_retry_delay",
            "_semiconductor_news_send_fail_notice",
        ):
            self.assertTrue(callable(namespace[name]))
        payload = {"status": "completed", "steps": [
            {"type": "model_output", "content": [{"type": "text", "text": "BULLISH"}]}
        ]}
        headers = {"Retry-After": "0", "x-guploader-uploadid": "bound-runtime-test"}
        error = urllib.error.HTTPError(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            503, "Service Unavailable", headers,
            io.BytesIO(b'{"error":{"code":503,"status":"UNAVAILABLE","message":"temporarily overloaded"}}'),
        )
        with (
            patch.object(runtime.urllib.request, "urlopen", side_effect=[error, FakeResponse(payload)]) as urlopen,
            patch.object(runtime.time, "sleep"),
        ):
            result = namespace["_semiconductor_news_call_gemini_soxx_state"](
                "test-key", "gemini-test", "Classify supplied SOXX data."
            )
        self.assertEqual(result, "BULLISH")
        self.assertEqual(urlopen.call_count, 2)
        self.assertIs(namespace["timezone"], runtime.timezone)
        self.assertTrue(callable(namespace["parsedate_to_datetime"]))

    def test_soxx_state_gemini_call_does_not_enable_search_tool(self):
        payload = {"status": "completed", "steps": [
            {"type": "model_output", "content": [{"type": "text", "text": "NEUTRAL"}]}
        ]}
        prompt = "Classify SOXX from supplied KIS data. Do not search."
        with patch.object(runtime.urllib.request, "urlopen", return_value=FakeResponse(payload)) as urlopen:
            result = runtime._semiconductor_news_call_gemini_soxx_state("test-key", "gemini-test", prompt)
        self.assertEqual(result, "NEUTRAL")
        body = json.loads(urlopen.call_args.args[0].data.decode("utf-8"))
        self.assertNotIn("tools", body)
        self.assertEqual(body["input"], prompt)

    def test_ai_analysis_does_not_depend_on_market_data_availability(self):
        now = datetime(2026, 12, 23, 17, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        with (
            patch.object(runtime, "_semiconductor_news_api_keys", return_value=["test-key"]),
            patch.object(runtime, "_semiconductor_news_model", return_value="gemini-test"),
            patch.object(runtime, "_semiconductor_news_call_gemini_soxx_state", return_value="NEUTRAL") as call,
            patch.dict(runtime.__dict__, {"_symbol_market_db_get_snapshot": lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("must not call KIS"))}),
        ):
            result = runtime._semiconductor_news_analyze_soxx_state(now)
        self.assertEqual(result[0], "NEUTRAL")
        self.assertEqual(result[2]["source"], "GEMINI_ONLY")
        self.assertTrue(call.called)

    def test_manual_ai_sends_only_one_word_result_without_news_search(self):
        sent = []
        snapshot = {"data_status": "NOT_USED", "symbol": "SOXX", "source": "GEMINI_ONLY"}
        def sender(message, **kwargs):
            sent.append((message, kwargs))
            return True
        with (
            patch.object(runtime, "_semiconductor_news_analyze_soxx_state",
                          return_value=("BEARISH", "gemini-test", snapshot)),
            patch.object(runtime, "_semiconductor_news_log"),
            patch.dict(runtime.__dict__, {"send_telegram_message": sender}),
        ):
            self.assertTrue(runtime._semiconductor_news_run_manual())
        self.assertEqual(sent, [("BEARISH", {"apply_direction_light": False})])

    def test_manual_ai_quota_error_sends_fail_marker_not_fake_neutral(self):
        sent = []
        def sender(message, **kwargs):
            sent.append((message, kwargs))
            return True
        with (
            patch.object(runtime, "_semiconductor_news_analyze_soxx_state",
                          side_effect=RuntimeError("Gemini HTTP 429")),
            patch.object(runtime, "_semiconductor_news_log"),
            patch.dict(runtime.__dict__, {"send_telegram_message": sender}),
        ):
            self.assertFalse(runtime._semiconductor_news_run_manual())
        self.assertEqual(sent, [("SOXX .FAIL", {"apply_direction_light": False})])

    def test_telegram_ai_command_calls_manual_analyzer_directly(self):
        calls = []
        logs = []
        namespace = {"log_to_file": logs.append, "_semiconductor_news_run_manual": lambda: calls.append("called")}
        handler = install_telegram_commands(namespace)["handle_telegram_command"]
        handler("/ai", "test-chat")
        self.assertEqual(calls, ["called"])
        self.assertTrue(any("명령 수신: /ai" in item for item in logs))

    def test_label_parser_accepts_only_three_labels(self):
        for label in ("BULLISH", "BEARISH", "NEUTRAL"):
            self.assertEqual(runtime._semiconductor_news_parse_label(label), label)
        for invalid in ("WAIT", "BULLISH because news is positive", "neutral/bearish", ""):
            with self.assertRaises(ValueError):
                runtime._semiconductor_news_parse_label(invalid)

    def test_extract_text_reads_interactions_model_output_only(self):
        payload = {
            "steps": [
                {"type": "model_output", "content": [{"type": "text", "text": "BULLISH"}]},
            ]
        }
        self.assertEqual(runtime._semiconductor_news_extract_model_text(payload), "BULLISH")

    def test_scheduled_run_uses_exact_same_ai_analyzer_and_sends_one_word(self):
        scheduled = datetime(2026, 12, 23, 22, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        sent_messages = []
        saved = []
        metadata = {"source": "GEMINI_ONLY", "data_status": "NOT_USED"}

        def sender(message, **kwargs):
            sent_messages.append((message, kwargs))
            return True

        with (
            patch.object(runtime, "_semiconductor_news_claim_slot", return_value=(True, "slot")),
            patch.object(
                runtime, "_semiconductor_news_analyze_soxx_state",
                return_value=("BULLISH", "gemini-test", metadata),
            ) as shared_analyzer,
            patch.object(runtime, "_semiconductor_news_analyze", create=True) as retired_news_analyzer,
            patch.object(runtime, "_semiconductor_news_save_run", side_effect=lambda *a, **k: saved.append((a, k))),
            patch.object(runtime, "_semiconductor_news_log"),
            patch.dict(runtime.__dict__, {"send_telegram_message": sender}),
        ):
            self.assertTrue(runtime._semiconductor_news_run_slot(scheduled))

        shared_analyzer.assert_called_once_with(scheduled)
        retired_news_analyzer.assert_not_called()
        self.assertEqual(sent_messages, [("BULLISH", {"apply_direction_light": False})])
        self.assertEqual(saved[0][1]["result"], "BULLISH")
        self.assertEqual(saved[0][1]["status"], "SENT")
        self.assertEqual(saved[0][1]["model"], "gemini-test")

    def test_gemini_quota_error_sends_fail_marker_not_fake_neutral_result(self):
        scheduled = datetime(2026, 12, 23, 22, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        saved = []
        with (
            patch.object(runtime, "_semiconductor_news_claim_slot", return_value=(True, "slot")),
            patch.object(runtime, "_semiconductor_news_analyze_soxx_state", side_effect=RuntimeError("Gemini HTTP 429")),
            patch.object(runtime, "_semiconductor_news_save_run", side_effect=lambda *a, **k: saved.append((a, k))),
            patch.object(runtime, "_semiconductor_news_send_fail_notice", return_value=True) as fail_notice,
            patch.object(runtime, "_semiconductor_news_log"),
        ):
            self.assertFalse(runtime._semiconductor_news_run_slot(scheduled))

        fail_notice.assert_called_once()
        self.assertEqual(fail_notice.call_args.args[0], "slot")
        self.assertEqual(saved[0][1]["result"], "")
        self.assertEqual(saved[0][1]["status"], "ERROR")

    def test_scheduled_failure_notice_is_sent_once_across_retries(self):
        scheduled = datetime(2026, 12, 24, 17, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        sent = []
        def sender(message, **kwargs):
            sent.append((message, kwargs))
            return True
        with tempfile.TemporaryDirectory() as temp_dir:
            database = os.path.join(temp_dir, "scheduled.sqlite3")
            with (
                patch.object(runtime, "_semiconductor_news_database_path", return_value=database),
                patch.object(runtime, "_semiconductor_news_analyze_soxx_state",
                             side_effect=RuntimeError("Gemini HTTP 429")),
                patch.object(runtime, "_semiconductor_news_log"),
                patch.dict(runtime.__dict__, {"send_telegram_message": sender}),
            ):
                self.assertFalse(runtime._semiconductor_news_run_slot(scheduled))
                self.assertFalse(runtime._semiconductor_news_run_slot(scheduled))
        self.assertEqual(sent, [("SOXX .FAIL", {"apply_direction_light": False})])

    def test_scheduled_slot_retries_after_error_and_stops_after_sent(self):
        scheduled = datetime(2026, 12, 24, 11, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        with tempfile.TemporaryDirectory() as temp_dir:
            database = os.path.join(temp_dir, "scheduled.sqlite3")
            with patch.object(runtime, "_semiconductor_news_database_path", return_value=database):
                first_claim, slot_key = runtime._semiconductor_news_claim_slot(scheduled)
                self.assertTrue(first_claim)
                self.assertTrue(slot_key.endswith(":SOXX_AI"))
                runtime._semiconductor_news_save_run(
                    slot_key, result="", status="ERROR", model="gemini-test", error="temporary failure"
                )
                self.assertFalse(runtime._semiconductor_news_failure_notice_sent(slot_key))
                runtime._semiconductor_news_mark_failure_notice_sent(slot_key)
                self.assertTrue(runtime._semiconductor_news_failure_notice_sent(slot_key))
                retry_claim, retry_key = runtime._semiconductor_news_claim_slot(scheduled)
                self.assertTrue(retry_claim)
                self.assertEqual(retry_key, slot_key)
                runtime._semiconductor_news_save_run(
                    slot_key, result="BEARISH", status="SENT", model="gemini-test"
                )
                final_claim, final_key = runtime._semiconductor_news_claim_slot(scheduled)
                self.assertFalse(final_claim)
                self.assertEqual(final_key, slot_key)

    def test_new_ai_schedule_slot_does_not_reuse_legacy_news_search_slot(self):
        scheduled = datetime(2026, 12, 24, 11, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        with tempfile.TemporaryDirectory() as temp_dir:
            database = os.path.join(temp_dir, "scheduled.sqlite3")
            with patch.object(runtime, "_semiconductor_news_database_path", return_value=database):
                connection = runtime._semiconductor_news_connect()
                try:
                    legacy_key = scheduled.strftime("%Y-%m-%dT%H:00+09:00")
                    connection.execute(
                        "INSERT INTO semiconductor_news_runs "
                        "(slot_key, scheduled_at_kst, completed_at, result, status) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (legacy_key, scheduled.isoformat(), 1.0, "BULLISH", "SENT"),
                    )
                    connection.commit()
                finally:
                    connection.close()
                claimed, new_key = runtime._semiconductor_news_claim_slot(scheduled)
                self.assertTrue(claimed)
                self.assertNotEqual(new_key, legacy_key)
                self.assertTrue(new_key.endswith(":SOXX_AI"))

    def test_no_news_feed_scraper_is_installed(self):
        self.assertFalse(hasattr(runtime, "SEMICONDUCTOR_NEWS_FEEDS"))
        self.assertFalse(hasattr(runtime, "_semiconductor_news_collect_articles"))


if __name__ == "__main__":
    unittest.main()
