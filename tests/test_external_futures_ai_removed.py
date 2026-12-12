"""External macro feeds and secondary scoring strategies are not V3 inputs."""
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
class ExternalMacroInputsAndRetiredWorkersTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.server=(ROOT/"server.py").read_text(encoding="utf-8")
  cls.market_data=(ROOT/"market_data_runtime.py").read_text(encoding="utf-8")
  cls.runtime=(ROOT/"market_regime_runtime.py").read_text(encoding="utf-8")
  cls.orders=(ROOT/"order_execution_runtime.py").read_text(encoding="utf-8")
 def test_source_version_is_date_based_and_aligned(self):
  line=next(x for x in self.server.splitlines() if x.startswith('VERSION = "'))
  version=line.split('"')[1]
  self.assertRegex(version,r"^\d{1,2}\.\d{2}\.\d{2}$")
  self.assertIn(f"# Version: {version}",self.server.splitlines()[:10])
 def test_v3_input_is_soxl_completed_one_minute_bars_only(self):
  self.assertIn('_usa_kis_exchange_routes_for_symbol("SOXL", session',self.market_data)
  self.assertIn('for interval_minutes in (1,):',self.market_data)
  for symbol in ('"QQQ"','"SOXX"','"VIXY"','"USO"','"IEF"','"UUP"'):
   self.assertNotIn(symbol,self.market_data)
  for raw in ('^VIX','^TNX','^SOX','NQ=F','CL=F','DX-Y.NYB'):
   self.assertNotIn(raw,self.market_data+self.runtime)
 def test_external_ai_and_macro_algorithms_are_not_loaded(self):
  for marker in ('google.generativeai','generativelanguage','adaptive_weight_runtime','run_local_ai_brain','usa_macro_mood_monitor_thread'):
   self.assertNotIn(marker,self.server+self.runtime)
 def test_broker_bridge_is_separate_from_direction_algorithm(self):
  self.assertIn('def execute_order(',self.orders)
  self.assertIn('def execute_buy(',self.orders)
  self.assertIn('analyze_usa_vertex_detection(',self.runtime)
if __name__=="__main__": unittest.main()
