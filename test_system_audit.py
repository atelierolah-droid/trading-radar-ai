import unittest
from portfolio import initial
from system_audit import replay
class Audit(unittest.TestCase):
    def test_initial(self):
        self.assertEqual(replay(initial())["cash"],{"Core":"8000","Tactical":"2000"})
    def test_transfer(self):
        s=initial();s["accounts"]={"Core":"7000","Tactical":"3000"}
        with self.assertRaises(ValueError):replay(s)
