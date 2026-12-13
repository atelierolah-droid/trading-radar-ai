import unittest
from prospective import initial,trade,verify
class Prospective(unittest.TestCase):
    def test_roundtrip(self):
        s=initial();trade(s,"GLD",1,100,"2026-12-14","test");verify(s)
        trade(s,"GLD",-1,100,"2026-12-15","test");verify(s)
        self.assertLess(s["cash"],8000)
        self.assertEqual(s["positions"],{})
    def test_tamper(self):
        s=initial();s["cash"]+=1
        with self.assertRaises(ValueError):verify(s)
    def test_short(self):
        s=initial()
        with self.assertRaises((ValueError,KeyError)):trade(s,"GLD",-1,100,"2026-12-14","test")
