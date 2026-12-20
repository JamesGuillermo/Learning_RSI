import unittest
from worker import classify_arrival

class TestOracle(unittest.TestCase):
    def test_lag_boundary(self):
        self.assertEqual(classify_arrival(85, 100), "HODDP_KEPT_OK")
        self.assertEqual(classify_arrival(84, 100), "HODDP_LATE_DRP")

if __name__ == "__main__":
    unittest.main()
