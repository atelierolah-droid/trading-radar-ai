import unittest
from unittest.mock import patch,Mock
import pandas as pd
from macro_regime import align,fred_get
class MacroRegression(unittest.TestCase):
    def test_missing_month(self):
        dates=pd.to_datetime(["2024-01-01","2024-03-01","2025-01-01","2025-02-01","2025-03-01"])
        f=pd.DataFrame({"observation":dates,"release":dates+pd.Timedelta(days=20),"value":[100.,100.,110.,115.,120.]})
        g=pd.DataFrame(index=pd.to_datetime(["2025-01-21","2025-01-22","2025-03-22"]))
        x=align(g,f,"INDPRO")
        self.assertTrue(pd.isna(x.change.iloc[0]))
        self.assertAlmostEqual(x.change.iloc[1],10)
        self.assertAlmostEqual(x.change.iloc[2],20)
    @patch("time.sleep")
    @patch("macro_regime.requests.get")
    def test_retry(self,get,sleep):
        get.side_effect=[Mock(ok=False,status_code=429,headers={"Retry-After":"75"}),Mock(ok=True)]
        fred_get({"series_id":"INDPRO","output_type":4,"realtime_start":"2025-01-01","realtime_end":"9999-12-31"})
        self.assertEqual(get.call_count,2)
        self.assertIn(unittest.mock.call(75.0),sleep.call_args_list)
