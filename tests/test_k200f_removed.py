import unittest
from pathlib import Path


class K200FFeatureRemovalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source_path = Path(__file__).resolve().parents[1] / "server.py"
        cls.source = source_path.read_text(encoding="utf-8")

    def test_k200f_api_and_live_cache_are_removed(self):
        self.assertNotIn("def fetch_k200_futures_quote(", self.source)
        self.assertNotIn("fetch_k200_futures_quote(", self.source)
        self.assertNotIn("K200F_CACHE", self.source)
        self.assertNotIn("K200F_LIVE_HISTORY", self.source)
        self.assertNotIn("def kospi200_front_fut_codes(", self.source)

    def test_kor_futures_divergence_monitor_is_removed(self):
        self.assertNotIn("def monitor_kor_futures_etf_divergence(", self.source)
        self.assertNotIn("KOR_DIVERGENCE", self.source)

    def test_premarket_and_manual_ai_no_longer_request_k200f(self):
        self.assertNotIn('snapshot["data"]["K200F"]', self.source)
        self.assertNotIn('context.get("k200_futures")', self.source)
        self.assertNotIn("_kor_k200_momentum_windows(", self.source)

    def test_source_version_header_matches_runtime_version(self):
        version_line = next(line for line in self.source.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])


if __name__ == "__main__":
    unittest.main()
