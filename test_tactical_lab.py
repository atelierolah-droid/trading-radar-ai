import unittest
from tactical_lab import choose
class Lab(unittest.TestCase):
    def test_selection(self):
        self.assertEqual(choose([dict(name="bad",score=100,eligible=False)]),"NO TRADE")
        self.assertEqual(choose([dict(name="bad",score=100,eligible=False),dict(name="good",score=1,eligible=True)]),"good")
