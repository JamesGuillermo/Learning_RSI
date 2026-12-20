import unittest
from worker import carryover

class TestOracle(unittest.TestCase):
    def test_rate_and_cap(self):
        self.assertEqual(carryover(40.0), 10.0)
        self.assertEqual(carryover(200.0), 20.0)
        self.assertEqual(carryover(-5.0), 0.0)

if __name__ == "__main__":
    unittest.main()
