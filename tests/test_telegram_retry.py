import ast
import unittest
from pathlib import Path
from types import SimpleNamespace


class FakeRequestException(Exception):
    pass


class FakeTimeout(FakeRequestException):
    pass


class FakeConnectionError(FakeRequestException):
    pass


class FakeResponse:
    def __init__(self, status_code, body=None, text=""):
        self.status_code = status_code
        self.ok = 200 <= status_code < 400
        self.body = body or {}
        self.text = text

    def json(self):
        return self.body


class TestTelegramRetry(unittest.TestCase):
    def _load_helper(self, outcomes):
        server_path = Path(__file__).resolve().parents[1] / "server.py"
        tree = ast.parse(server_path.read_text(encoding="utf-8"))
        helper_node = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_telegram_post_with_retry"
        )

        calls = []
        delays = []
        logs = []

        def fake_post(*args, **kwargs):
            calls.append((args, kwargs))
            outcome = outcomes.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome

        namespace = {
            "requests": SimpleNamespace(
                post=fake_post,
                exceptions=SimpleNamespace(
                    Timeout=FakeTimeout,
                    ConnectionError=FakeConnectionError,
                    RequestException=FakeRequestException,
                ),
            ),
            "time": SimpleNamespace(sleep=delays.append),
            "log_to_file": logs.append,
        }
        module = ast.Module(body=[helper_node], type_ignores=[])
        exec(compile(ast.fix_missing_locations(module), str(server_path), "exec"), namespace)
        return namespace["_telegram_post_with_retry"], calls, delays, logs

    def test_connection_reset_retries_and_succeeds(self):
        expected = FakeResponse(200)
        helper, calls, delays, _ = self._load_helper([
            FakeConnectionError("connection reset"),
            expected,
        ])

        result = helper("https://example.invalid/sendMessage", {"text": "alert"})

        self.assertIs(result, expected)
        self.assertEqual(len(calls), 2)
        self.assertEqual(delays, [1.0])

    def test_http_502_retries_and_succeeds(self):
        expected = FakeResponse(200)
        helper, calls, delays, _ = self._load_helper([
            FakeResponse(502),
            expected,
        ])

        result = helper("https://example.invalid/sendMessage", {"text": "alert"})

        self.assertIs(result, expected)
        self.assertEqual(len(calls), 2)
        self.assertEqual(delays, [1.0])

    def test_http_429_uses_retry_after(self):
        expected = FakeResponse(200)
        helper, calls, delays, _ = self._load_helper([
            FakeResponse(429, body={"parameters": {"retry_after": 5}}),
            expected,
        ])

        result = helper("https://example.invalid/sendMessage", {"text": "alert"})

        self.assertIs(result, expected)
        self.assertEqual(len(calls), 2)
        self.assertEqual(delays, [5.0])

    def test_non_retryable_http_400_is_returned_without_retry(self):
        bad_request = FakeResponse(400, text="Bad Request")
        helper, calls, delays, _ = self._load_helper([bad_request])

        result = helper("https://example.invalid/sendMessage", {"text": "alert"})

        self.assertIs(result, bad_request)
        self.assertEqual(len(calls), 1)
        self.assertEqual(delays, [])

    def test_exhausted_network_errors_return_none_after_three_attempts(self):
        helper, calls, delays, logs = self._load_helper([
            FakeTimeout("timeout"),
            FakeConnectionError("connection reset"),
            FakeTimeout("timeout"),
        ])

        result = helper("https://example.invalid/sendMessage", {"text": "alert"})

        self.assertIsNone(result)
        self.assertEqual(len(calls), 3)
        self.assertEqual(delays, [1.0, 2.0])
        self.assertTrue(any("전달 여부 불명확" in line for line in logs))


if __name__ == "__main__":
    unittest.main()
