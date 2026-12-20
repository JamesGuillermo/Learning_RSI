import unittest
from worker import safe_base

class TestOracle(unittest.TestCase):
    def test_fallback_empty(self):
        self.assertEqual(safe_base("!!!"), "HOSLG_NA_SLUG")
        self.assertEqual(safe_base("A-B"), "ab")

if __name__ == "__main__":
    unittest.main()
