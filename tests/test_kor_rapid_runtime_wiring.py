"""Regression checks for KOR live common-pattern runtime parameters."""
from pathlib import Path
import unittest


class KorRapidRuntimeWiringTests(unittest.TestCase):
    def test_kor_regular_session_and_configured_close_are_forwarded(self):
        source = (
            Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        ).read_text(encoding="utf-8")
        kor_start = source.index('    common_evaluation = _market_regime_common_pattern_snapshot(\n        "KOR"')
        kor_end = source.index('    common_evaluation["bar_source"]', kor_start)
        call = source[kor_start:kor_end]
        self.assertIn("regular_session=is_kor_regular", call)

        snapshot_start = source.index("def _market_regime_common_pattern_snapshot(")
        snapshot_end = source.index("\ndef ", snapshot_start + 5)
        snapshot = source[snapshot_start:snapshot_end]
        self.assertIn('get_trade_allowed_windows(LIVE_CONFIG).get("KOR", {})', snapshot)
        self.assertIn('kor_entry_start_minutes=_clock_minutes(kor_windows.get("start"), 9 * 60)', snapshot)
        self.assertIn('kor_entry_end_minutes=_clock_minutes(kor_windows.get("end"), 15 * 60 + 20)', snapshot)
        self.assertIn("regular_session=bool(regular_session)", snapshot)


if __name__ == "__main__":
    unittest.main()