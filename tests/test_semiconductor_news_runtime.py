"""Tests for the read-only Gemini Google Search SOXX news observer."""
import json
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


    def test_manual_ai_reuses_google_search_based_news_analysis(self):
        snapshot_time = datetime(2026, 12, 23, 22, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        sent = []
        analysis = []
        def analyze(now):
            analysis.append(now)
            return "BEARISH", "gemini-test"
        def sender(message, **kwargs):
            sent.append((message, kwargs))
            return True
        with (
            patch.object(runtime, "_semiconductor_news_kst", return_value=snapshot_time),
            patch.object(runtime, "_semiconductor_news_analyze", side_effect=analyze),
            patch.object(runtime, "_semiconductor_news_log"),
            patch.dict(runtime.__dict__, {"send_telegram_message": sender}),
        ):
            self.assertTrue(runtime._semiconductor_news_run_manual())
        self.assertEqual(analysis, [snapshot_time])
        self.assertEqual(sent, [("BEARISH", {"apply_direction_light": False})])

    def test_manual_ai_does_not_send_fake_neutral_on_search_quota_error(self):
        sent = []
        with (
            patch.object(runtime, "_semiconductor_news_analyze",
                         side_effect=RuntimeError("All Gemini keys returned authentication/quota errors")),
            patch.object(runtime, "_semiconductor_news_log"),
            patch.dict(runtime.__dict__, {"send_telegram_message": lambda message, **kwargs: sent.append(message)}),
        ):
            self.assertFalse(runtime._semiconductor_news_run_manual())
        self.assertEqual(sent, [])

    def test_telegram_ai_command_calls_manual_analyzer_directly(self):
        calls = []
        logs = []
        namespace = {
            "log_to_file": logs.append,
            "_semiconductor_news_run_manual": lambda: calls.append("called"),
        }
        handler = install_telegram_commands(namespace)["handle_telegram_command"]
        handler("/ai", "test-chat")
        self.assertEqual(calls, ["called"])
        self.assertTrue(any("명령 수신: /ai" in item for item in logs))

    def test_gemini_prompt_asks_for_direct_current_google_search_and_one_label(self):
        now = datetime(2026, 12, 23, 10, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        prompt = runtime._semiconductor_news_prompt(now)
        self.assertIn("Use Google Search", prompt)
        self.assertIn("2026-12-23 10:00", prompt)
        self.assertIn("exactly one uppercase word", prompt)
        self.assertIn("BULLISH, BEARISH, or NEUTRAL", prompt)

    def test_label_parser_accepts_only_three_labels(self):
        for label in ("BULLISH", "BEARISH", "NEUTRAL"):
            self.assertEqual(runtime._semiconductor_news_parse_label(label), label)
        for invalid in ("WAIT", "BULLISH because news is positive", "neutral/bearish", ""):
            with self.assertRaises(ValueError):
                runtime._semiconductor_news_parse_label(invalid)

    def test_extract_text_reads_interactions_model_output_only(self):
        payload = {
            "steps": [
                {"type": "google_search_call", "arguments": {"queries": ["SOXX news"]}},
                {"type": "google_search_result", "result": [{"title": "Article"}]},
                {"type": "model_output", "content": [{"type": "text", "text": "BULLISH"}]},
            ]
        }
        self.assertEqual(runtime._semiconductor_news_extract_model_text(payload), "BULLISH")

    def test_call_uses_interactions_google_search_and_requires_search_call(self):
        now = datetime(2026, 12, 23, 17, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        payload = {
            "status": "completed",
            "steps": [
                {"type": "google_search_call", "arguments": {"queries": ["SOXX semiconductor news"]}},
                {"type": "google_search_result", "result": [{"title": "Semiconductor news"}]},
                {"type": "model_output", "content": [{"type": "text", "text": "BEARISH"}]},
            ],
        }
        with patch.object(runtime.urllib.request, "urlopen", return_value=FakeResponse(payload)) as urlopen:
            result = runtime._semiconductor_news_call_gemini("test-key", "gemini-test", now)
        self.assertEqual(result, "BEARISH")
        request = urlopen.call_args.args[0]
        self.assertTrue(request.full_url.endswith("/v1beta/interactions"))
        self.assertEqual(request.get_header("X-goog-api-key"), "test-key")
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(body["tools"], [{"type": "google_search"}])
        self.assertEqual(body["model"], "gemini-test")

    def test_call_rejects_response_without_actual_google_search_call(self):
        payload = {
            "status": "completed",
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": "NEUTRAL"}]}],
        }
        with patch.object(runtime.urllib.request, "urlopen", return_value=FakeResponse(payload)):
            with self.assertRaisesRegex(ValueError, "did not confirm a Google Search"):
                runtime._semiconductor_news_call_gemini("test-key", "gemini-test")

    def test_telegram_receives_only_the_one_word_sentiment_label(self):
        scheduled = datetime(2026, 12, 23, 22, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        sent_messages = []
        saved = []
        def sender(message, **kwargs):
            sent_messages.append((message, kwargs))
            return True

        with (
            patch.object(runtime, "_semiconductor_news_claim_slot", return_value=(True, "slot")),
            patch.object(runtime, "_semiconductor_news_analyze", return_value=("BULLISH", "gemini-test")),
            patch.object(runtime, "_semiconductor_news_save_run", side_effect=lambda *a, **k: saved.append((a, k))),
            patch.object(runtime, "_semiconductor_news_log"),
            patch.dict(runtime.__dict__, {"send_telegram_message": sender}),
        ):
            self.assertTrue(runtime._semiconductor_news_run_slot(scheduled))

        self.assertEqual(sent_messages, [("BULLISH", {"apply_direction_light": False})])
        self.assertEqual(saved[0][1]["result"], "BULLISH")
        self.assertEqual(saved[0][1]["status"], "SENT")

    def test_gemini_quota_error_does_not_send_a_fake_neutral_result(self):
        scheduled = datetime(2026, 12, 23, 22, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        sent_messages = []
        saved = []
        def sender(message, **kwargs):
            sent_messages.append(message)
            return True

        with (
            patch.object(runtime, "_semiconductor_news_claim_slot", return_value=(True, "slot")),
            patch.object(runtime, "_semiconductor_news_analyze", side_effect=RuntimeError("Gemini HTTP 429")),
            patch.object(runtime, "_semiconductor_news_save_run", side_effect=lambda *a, **k: saved.append((a, k))),
            patch.object(runtime, "_semiconductor_news_log"),
            patch.dict(runtime.__dict__, {"send_telegram_message": sender}),
        ):
            self.assertFalse(runtime._semiconductor_news_run_slot(scheduled))

        self.assertEqual(sent_messages, [])
        self.assertEqual(saved[0][1]["result"], "")
        self.assertEqual(saved[0][1]["status"], "ERROR")

    def test_no_news_feed_scraper_is_installed(self):
        self.assertFalse(hasattr(runtime, "SEMICONDUCTOR_NEWS_FEEDS"))
        self.assertFalse(hasattr(runtime, "_semiconductor_news_collect_articles"))


if __name__ == "__main__":
    unittest.main()
