import unittest,tempfile
from pathlib import Path
from stabilization import connect
class Stabilization(unittest.TestCase):
    def test_missing(self):
        with tempfile.TemporaryDirectory() as d:
            r=connect(Path(d),{})
            self.assertTrue(all(x["status"]=="unavailable" and not x["authorized"] for x in r.values()))
