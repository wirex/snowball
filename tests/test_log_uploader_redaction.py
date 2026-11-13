import unittest
from unittest.mock import patch

from scripts.log_uploader import redact, upload_chunk


class UploadChunkTests(unittest.TestCase):
    @patch("scripts.log_uploader.api_request")
    def test_upload_commit_message_uses_source_log_date(self, api_request_mock):
        api_request_mock.side_effect = [None, {}]

        destination = upload_chunk(
            "test-token",
            "wirex/snowball",
            "main",
            "server_20261113.log",
            0,
            b"safe log line\\n",
        )

        self.assertTrue(destination.startswith("logs/2026/11/13/"))
        put_call = api_request_mock.call_args_list[1]
        payload = put_call.args[3]
        self.assertIn("20261113", payload["message"])
        self.assertEqual(payload["branch"], "main")

class RedactionTests(unittest.TestCase):
    def test_json_credentials_and_account_fields(self):
        sample = '{"appkey": "SUPER_SECRET_KEY", "appsecret": "VERY_SECRET_VALUE", "CANO": "1234567890"}'
        result = redact(sample)
        self.assertNotIn("SUPER_SECRET_KEY", result)
        self.assertNotIn("VERY_SECRET_VALUE", result)
        self.assertNotIn("1234567890", result)
        self.assertIn("[REDACTED]", result)

    def test_bearer_and_query_tokens(self):
        sample = 'Authorization: Bearer abcdefghijklmnop https://example.test/?access_token=secret-value'
        result = redact(sample)
        self.assertNotIn("abcdefghijklmnop", result)
        self.assertNotIn("secret-value", result)

    def test_contact_and_common_token_formats(self):
        sample = "contact test@example.com 010-1234-5678 token ghp_abcdefghijklmnopqrstuvwxyz0123456789"
        result = redact(sample)
        for value in ("test@example.com", "010-1234-5678", "ghp_abcdefghijklmnopqrstuvwxyz0123456789"):
            self.assertNotIn(value, result)

    def test_non_sensitive_market_data_is_preserved(self):
        sample = "2026-10-15 10:18:11 SOXL=$106.42 direction=BULLISH"
        self.assertEqual(redact(sample), sample)


if __name__ == "__main__":
    unittest.main()
