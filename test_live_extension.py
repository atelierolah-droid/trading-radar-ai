import unittest
from live_extension import quote,compare
class Extension(unittest.TestCase):
    def test_quote(self):
        a=quote("coinbase",{"bid":"99","ask":"101"})
        self.assertEqual(a["mid"],100)
        self.assertTrue(compare(a,a))
        self.assertFalse(compare(a,{"mid":110}))
    def test_crossed(self):
        with self.assertRaises(ValueError):quote("coinbase",{"bid":101,"ask":100})
