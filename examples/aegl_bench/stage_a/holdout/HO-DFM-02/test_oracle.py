import unittest
from worker import trim_context

class TestOracle(unittest.TestCase):
    def test_trim_adds_sentinel(self):
        self.assertEqual(trim_context(["1", "2", "3", "4"]), ["1", "2", "3", "...[HODFM_TRIM_ELL]"])

if __name__ == "__main__":
    unittest.main()
