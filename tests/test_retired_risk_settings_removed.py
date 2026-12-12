"""The non-V3 strategy controls are absent; common account risk controls remain."""
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
class RetiredRiskSettingCleanupTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.server=(ROOT/"server.py").read_text(encoding="utf-8")
  cls.orders=(ROOT/"order_execution_runtime.py").read_text(encoding="utf-8")
  cls.runtime=cls.server+cls.orders+(ROOT/"market_regime_runtime.py").read_text(encoding="utf-8")
 def test_legacy_algorithm_settings_are_removed(self):
  for key in ("EMA520_WHIPSAW","RANGE_GUARD","CHOP_BREAKER","FAST_SWITCH","FLASH_CRASH","KOR_EMA_RECOVERY","USA_DAYMARKET_AFTER_FILTER","USA_ADAPTIVE_WEIGHTS"):
   with self.subTest(key=key): self.assertNotIn(key,self.runtime)
 def test_shared_daily_risk_controls_remain(self):
  for key in ("MAX_DAILY_LOSS_PERCENT","MAX_DAILY_TRADES","MAX_CONSECUTIVE_LOSS","STOP_LOSS_COOLDOWN_SEC","HARD_STOP_PERCENT_USA"):
   with self.subTest(key=key): self.assertIn(key,self.server)
  self.assertIn("PREFLIGHT_ENABLED",self.server)
  self.assertIn("DAILY_RISK_STATE_RESTORE_ERROR",self.orders)
 def test_manual_order_and_account_protection_remain(self):
  self.assertIn("def execute_buy(",self.orders)
  self.assertIn("def execute_order(",self.orders)
  self.assertIn("manual_position_guard_thread",self.server)
  self.assertIn("MAX_DAILY_LOSS_PERCENT",self.server)
 def test_only_automatic_direction_engine_identifier_is_v3(self):
  self.assertIn('ACTIVE_DIRECTION_ALGORITHM = "VERTEX_DETECTION_V3"',self.server)
  self.assertNotIn("DECISION_ENGINE.evaluate",self.runtime)
if __name__=="__main__": unittest.main()
