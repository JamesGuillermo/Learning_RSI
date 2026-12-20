import unittest
from worker import rollup_mean

class TestOracle(unittest.TestCase):
    def test_none_and_nan_poison(self):
        self.assertIsNone(rollup_mean([1.0, None]))
        self.assertIsNone(rollup_mean([1.0, float("nan")]))
        self.assertEqual(rollup_mean([1.0, 3.0]), 2.0)

if __name__ == "__main__":
    unittest.main()
