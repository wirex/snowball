import os
import stat
import tempfile
import unittest

from kis_token_store import (
    describe_http_error,
    load_access_token,
    save_access_token,
    token_cache_path,
)


class FakeResponse:
    def __init__(self, status_code=403, payload=None, text="", headers=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self.headers = headers or {}

    def json(self):
        if self._payload is None:
            raise ValueError("not JSON")
        return self._payload


class KisTokenStoreTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.base_dir = self.tempdir.name
        self.url_base = "https://openapi.koreainvestment.com:9443"
        self.app_key = "APP_KEY_SECRET_TEST"
        self.app_secret = "APP_SECRET_VALUE_TEST"

    def tearDown(self):
        self.tempdir.cleanup()

    def test_token_is_persisted_atomically_with_owner_only_permissions(self):
        path = token_cache_path(self.base_dir, self.url_base, self.app_key, self.app_secret)
        saved_path = save_access_token(
            path,
            self.url_base,
            self.app_key,
            self.app_secret,
            "opaque-access-token",
            20_000.0,
            now_ts=1_000.0,
        )

        self.assertEqual(saved_path, path)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(os.path.dirname(path)).st_mode & 0o777, 0o700)
        loaded = load_access_token(
            path, self.url_base, self.app_key, self.app_secret,
            now_ts=1_100.0, min_remaining_sec=600.0,
        )
        self.assertEqual(
            loaded,
            {"access_token": "opaque-access-token", "expires_at": 20_000.0},
        )

    def test_cache_is_scoped_to_url_and_app_key(self):
        prod_path = token_cache_path(
            self.base_dir, self.url_base, self.app_key
        )
        paper_path = token_cache_path(
            self.base_dir,
            "https://openapivts.koreainvestment.com:29443",
            self.app_key,
            self.app_secret,
        )
        other_key_path = token_cache_path(
            self.base_dir, self.url_base, "ANOTHER_APP_KEY"
        )
        self.assertNotEqual(prod_path, paper_path)
        self.assertNotEqual(prod_path, other_key_path)
        save_access_token(
            prod_path, self.url_base, self.app_key, self.app_secret,
            "production-token", 20_000.0, now_ts=1_000.0,
        )
        # Reusing the same file path with a different app key fails closed.
        self.assertIsNone(
            load_access_token(
                prod_path, self.url_base, "ANOTHER_APP_KEY", self.app_secret,
                now_ts=1_100.0,
            )
        )

    def test_expired_or_near_expiry_tokens_are_not_restored(self):
        path = token_cache_path(self.base_dir, self.url_base, self.app_key)
        save_access_token(
            path, self.url_base, self.app_key,
            "soon-expired-token", 1_500.0, now_ts=1_000.0,
        )
        self.assertIsNone(
            load_access_token(
                path, self.url_base, self.app_key, self.app_secret,
                now_ts=1_000.0, min_remaining_sec=600.0,
            )
        )
        self.assertIsNone(
            load_access_token(
                path, self.url_base, self.app_key,
                now_ts=1_600.0, min_remaining_sec=0.0,
            )
        )

    def test_corrupt_cache_fails_closed(self):
        path = token_cache_path(self.base_dir, self.url_base, self.app_key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{broken")
        self.assertIsNone(
            load_access_token(
                path, self.url_base, self.app_key,
                now_ts=1_000.0,
            )
        )

    def test_http_403_diagnostic_includes_code_message_request_id_and_retry_after(self):
        response = FakeResponse(
            payload={
                "msg_cd": "EGW00123",
                "msg1": "APP_KEY_SECRET_TEST access denied",
            },
            headers={
                "Retry-After": "120",
                "X-Request-Id": "request-abc-123",
            },
        )
        detail, retry_after = describe_http_error(
            response,
            secrets=(self.app_key, "APP_SECRET_TEST", "opaque-token"),
        )
        self.assertIn("HTTP 403", detail)
        self.assertIn("EGW00123", detail)
        self.assertIn("access denied", detail)
        self.assertIn("request_id=request-abc-123", detail)
        self.assertNotIn(self.app_key, detail)
        self.assertIn("[REDACTED]", detail)
        self.assertEqual(retry_after, 120.0)

    def test_non_json_http_error_body_is_preserved_without_credentials(self):
        response = FakeResponse(
            text="Access refused for APP_SECRET_TEST",
            headers={"Content-Type": "text/html"},
        )
        detail, retry_after = describe_http_error(
            response, secrets=("APP_SECRET_TEST",)
        )
        self.assertIn("Access refused", detail)
        self.assertNotIn("APP_SECRET_TEST", detail)
        self.assertIsNone(retry_after)


if __name__ == "__main__":
    unittest.main()
