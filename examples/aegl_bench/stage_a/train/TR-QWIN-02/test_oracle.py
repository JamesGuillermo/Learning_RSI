import unittest
from worker import remaining_quota

class TestOracle(unittest.TestCase):
    def test_burst_and_floor(self):
        self.assertEqual(remaining_quota(10, 12), 3)
        self.assertEqual(remaining_quota(10, 99), 0)

if __name__ == "__main__":
    unittest.main()
