"""USA ETF quote and component-score lights are reference-only BOS diagnostics."""
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from market_regime_runtime import install_market_regime_runtime


class USAFactorTrendLightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixed_now = datetime(2027, 1, 1, 23, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        namespace = {"_as_kst_datetime": lambda value=None: value or fixed_now}
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        cls.build_reference_message = staticmethod(installed["_market_regime_etf_universe_log_message"])

    def _message(self):
        return self.build_reference_message(
            "USA",
            {
                "status": "READY",
                "direction": "WAIT",
                "common_pattern_engine": {
                    "symbol": "SOXL",
                    "current_price": 50.0,
                },
                "usa_etf_reference_details": {
                    "factor_rows": {
                        "SOXX": {
                            "last_value": 101.0,
                            "previous_regular_close": 100.0,
                            "age_sec": 20.0,
                            "freshness_ok": True,
                        },
                        "VIXY": {
                            "last_value": 21.0,
                            "previous_regular_close": 20.0,
                            "age_sec": 25.0,
                            "freshness_ok": True,
                        },
                    },
                    "component_scores": {
                        "SOXX": -2.0,
                        "VIXY": 3.0,
                    },
                    "factor_weights": {
                        "SOXX": 40.0,
                        "VIXY": 25.0,
                    },
                },
            },
            now_kst=datetime(2027, 1, 1, 23, 0, tzinfo=ZoneInfo("Asia/Seoul")),
        )

    def test_quote_move_and_reference_score_use_independent_lights(self):
        message = self._message()
        self.assertIn("반도체(SOXX)=USD 101.00", message)
        self.assertIn("🟢 전일대비=+1.00%", message)
        self.assertIn("🔴 점수=-2.0점", message)
        self.assertIn("변동성(VIXY)=USD 21.00", message)
        self.assertIn("🟢 전일대비=+5.00%", message)
        self.assertIn("🟢 점수=+3.0점", message)

    def test_etf_universe_message_never_changes_official_bos_direction(self):
        message = self._message()
        self.assertIn("공식방향=WAIT", message)
        self.assertIn("공식 방향은 완료 3분봉 BOS 단독으로 결정합니다", message)
        self.assertNotIn("공식 방향 변경", message)
        self.assertIn("SOXL", message)
        self.assertIn("SOXS", message)


if __name__ == "__main__":
    unittest.main()
