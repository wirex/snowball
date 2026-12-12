"""The public repository must not ship the private log uploader."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class LogUploaderRetiredTests(unittest.TestCase):
    def test_uploader_code_launch_agent_and_private_token_docs_are_absent(self):
        retired_paths = (
            "scripts/log_uploader.py",
            "scripts/run_log_uploader.sh",
            "deploy/com.wirex.snowball-log-uploader.plist",
            "docs/LOG_UPLOADER.md",
        )
        for relative in retired_paths:
            with self.subTest(path=relative):
                self.assertFalse((ROOT / relative).exists(), relative)


if __name__ == "__main__":
    unittest.main()
